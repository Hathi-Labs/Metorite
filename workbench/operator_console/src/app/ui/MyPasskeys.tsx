"use client";

// The passkeys of the person who is signed in: see them, add one, remove one
// (`operator_passkey_signin.md` §3, OPC-PK-2b).
//
// 🔴 The Console adds and removes only for a sign-in of at most 10 minutes. An older
// one is still good, so nobody is signed out: the person uses the passkey again, and
// then the act goes on.

import { useEffect, useState } from "react";

import { formatDay } from "@/lib/format";
import { addPasskey, signInWithPasskey } from "@/lib/passkeySetup";
import { endOfRemoval, type MyPasskey, readMyPasskeys } from "@/lib/myPasskeys";
import { refusalText, send } from "@/lib/send";
import { readWhoami } from "@/lib/whoami";
import { hasPasskeys } from "@/lib/webauthn";
import { Button, IconButton } from "./Button";
import { Dialog } from "./Dialog";
import { Drawer } from "./Drawer";
import { Notice } from "./Layout";
import { Cell, Row, Table } from "./Table";
import s from "./ui.module.css";

const COLS = [{ label: "Passkey" }, { label: "Added" }, { label: "Last used" }, { label: "Acts", quiet: true, num: true }];

/** What waits until the person used the passkey again. */
type Waits = { act: "add" } | { act: "remove"; row: MyPasskey };

/** Two passkeys can have one name, so the day goes with it. */
const named = (r: MyPasskey) => `${r.label}, added ${formatDay(r.created_at, new Date())}`;

const leave = (to: string) => void window.location.assign(to);

/** Who this browser is signed in as now. Null: no clear answer. */
const actorNow = () =>
  fetch("/api/operator/session").then((r) => r.json()).then((raw) => readWhoami(raw)?.actor ?? null, () => null);

export default function MyPasskeys({ email, onClose }: { email: string; onClose: () => void }) {
  const [rows, setRows] = useState<MyPasskey[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [waits, setWaits] = useState<Waits | null>(null);
  const [gone, setGone] = useState<MyPasskey | null>(null);
  const [has, setHas] = useState(true);
  useEffect(() => setHas(hasPasskeys()), []);

  const load = async () => {
    try {
      const res = await fetch("/api/operator/passkeys");
      const raw = await res.text();
      // The removed passkey made this session, or it ended in another way.
      if (res.status === 401) return leave("/login");
      const read = res.ok ? readMyPasskeys(raw) : null;
      if (!read) return setError(res.ok ? "The list was not readable." : refusalText(res.status, raw));
      // 🔴 After the list, and not before it. Another tab can sign another person in, and
      // the list is then of that person, under the name of this one.
      const actor = await actorNow();
      if (actor === null) return setError("No answer. Close this and open it again.");
      if (actor !== email) return leave("/");
      setRows(read);
    } catch {
      setError("No answer. Close this and open it again.");
    }
  };
  // One read when it opens. Each later one follows an act.
  useEffect(() => void load(), []);

  async function add() {
    const end = await addPasskey(email);
    if (end === "other") return leave("/");
    if (end === "made") return load();
    if (end.again) return setWaits({ act: "add" });
    // The answer can be lost after the Console saved it, so the list says what is true.
    await load();
    setError(end.error);
  }

  /** The words of a refusal for the dialog, or null. */
  async function remove(row: MyPasskey): Promise<string | null> {
    setError(null);
    const end = endOfRemoval(await send(`/api/operator/passkeys/${row.id}`, "DELETE"));
    if (end === "out") leave("/login");
    else if (end === "again") setWaits({ act: "remove", row });
    else if (end === "removed") await load();
    else return end.error;
    return null;
  }

  async function run(work: () => Promise<void>) {
    setBusy(true);
    setError(null);
    await work();
    setBusy(false);
  }

  /** Use the passkey again, then do the act that waited. */
  async function askAgain(next: Waits) {
    const refused = await signInWithPasskey();
    if (refused) return setError(refused);
    // 🔴 The browser offers each passkey of this device, also one of a colleague. That
    // person is then signed in, so this page and its list are no longer true.
    if ((await actorNow()) !== email) return leave("/");
    setWaits(null);
    if (next.act === "add") return add();
    const said = await remove(next.row);
    if (said) setError(said);
  }

  return (
    <Drawer
      title="Your passkeys"
      sub={email}
      busy={busy}
      onClose={onClose}
      foot={
        waits ? (
          <>
            <Button disabled={busy} onClick={() => setWaits(null)}>
              Cancel
            </Button>
            <span className={s.end} />
            <Button kind="main" icon="key" disabled={busy} onClick={() => void run(() => askAgain(waits))}>
              {busy ? "Waiting for your passkey…" : "Use your passkey"}
            </Button>
          </>
        ) : (
          <>
            <span className={s.end} />
            <Button
              kind="main"
              icon="add"
              disabled={busy || !has || rows === null}
              title={!has ? "This browser cannot use passkeys" : rows === null ? "The list is not here yet" : undefined}
              onClick={() => void run(add)}
            >
              {busy ? "Waiting for your passkey…" : "Add a passkey"}
            </Button>
          </>
        )
      }
    >
      {error && <Notice tone="danger">{error}</Notice>}
      {waits && (
        <Notice>
          Confirm that it is you. Then {waits.act === "add" ? "you add the new passkey" : `we remove ${named(waits.row)}`}.
        </Notice>
      )}
      <Table label="Your passkeys" cols={COLS} empty={rows === null ? (error ? "Not known" : "Loading…") : rows.length === 0 ? "No passkey yet" : null}>
        {(rows ?? []).map((r) => (
          <Row key={r.id}>
            <Cell>{r.label}</Cell>
            <Cell>{formatDay(r.created_at, new Date())}</Cell>
            <Cell>{r.last_used_at ? formatDay(r.last_used_at, new Date()) : "Not yet"}</Cell>
            <Cell num>
              <IconButton
                icon="cancel"
                danger
                label={`Remove ${r.label}`}
                refused={rows?.length === 1 ? "Your last passkey stays. Add another one first" : null}
                busy={busy || waits !== null}
                onClick={() => setGone(r)}
              />
            </Cell>
          </Row>
        ))}
      </Table>
      <p className={s["text-muted"]}>Add one on each device that you use. Then a lost device does not lock you out.</p>
      {gone && (
        <Dialog
          title="Remove passkey?"
          target={named(gone)}
          line="Each device that signed in with it is signed out."
          act={{ label: "Remove", icon: "cancel", danger: true, run: () => remove(gone) }}
          onClose={() => setGone(null)}
        />
      )}
    </Drawer>
  );
}
