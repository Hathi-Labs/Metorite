"use client";

// The elevation window control (CP-12g, closes H-67).
//
// ⚠️ **CP-12g slice 1 shipped `/api/operator/elevate` and NOTHING CALLED IT.**
// The Console's §5 matrix binds NINE actions to a live window AND the `admin`
// role — `POST /orgs/purge`, `/keys`, `/keys/revoke`, `/discounts`,
// `/orgs/lifecycle`, `/providers/credentials` (+ revoke) and, as of CP-10
// slice 3, `/catalog/bindings` and `/catalog/rates`. Without a surface to open
// a window, the first signed-in operator could READ everything and change
// almost nothing.
//
// ⚠️ **It does not bite yet, and that is why it was easy to miss.** The interim
// path calls the Console with the shared `breakglass` token, which bypasses
// the matrix and the window, so all nine work today. They begin answering 403
// the moment somebody flips `OPERATOR_IDENTITY_ENABLED`.
//
// ⚠️ **This component renders NOTHING on the break-glass path**, and that is
// deliberate rather than a gap. `usesSessions()` reads server env, so a client
// component cannot see the mode — the sanctioned answer (H-67) is to accept
// the Console's own answer. `GET /operators/elevate` returns
// `{elevated:false}` for break-glass and 403 for nobody, and neither is a
// state worth a button that cannot work.

import { useCallback, useEffect, useState } from "react";

import {
  MIN_REASON,
  type ElevationWindow,
  elevationVisible,
  reasonIsUsable,
  remaining,
} from "@/lib/elevation";
import { Button, IconButton } from "./Button";
import { Dialog } from "./Dialog";
import { Field } from "./Form";
import s from "./ui.module.css";

export default function Elevation() {
  const [win, setWin] = useState<ElevationWindow | null>(null);
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [reference, setReference] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [now, setNow] = useState(() => Date.now());

  const load = useCallback(async () => {
    try {
      const res = await fetch("/api/operator/elevate");
      if (!res.ok) {
        // 403 is the break-glass path or a signed-out browser. Render nothing
        // rather than a control that cannot work.
        setWin(null);
        return;
      }
      setWin((await res.json()) as ElevationWindow);
    } catch {
      setWin(null);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  // A window whose end nobody can see is one people re-open out of habit, so
  // the countdown ticks rather than showing a timestamp.
  useEffect(() => {
    if (!win?.elevated) return;
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, [win?.elevated]);

  const left = remaining(win?.expires_at, now);

  // Expired on the client. Re-read rather than guessing: the Console decides
  // when a window is over, and a clock skew must not leave a dead countdown
  // on screen claiming a privilege the operator no longer has.
  useEffect(() => {
    if (win?.elevated && left === null) void load();
  }, [win?.elevated, left, load]);

  async function elevate(): Promise<string | null> {
    try {
      const res = await fetch("/api/operator/elevate", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          reason: reason.trim(),
          reference: reference.trim() || null,
        }),
      });
      // Relayed VERBATIM. The Console is the authority on a refusal, and
      // paraphrasing it here would invent a second vocabulary.
      if (!res.ok) return await res.text();
      setReason("");
      setReference("");
      await load();
      return null;
    } catch {
      return "The Console did not answer. No window opened.";
    }
  }

  async function close() {
    setBusy(true);
    setError(null);
    try {
      const res = await fetch("/api/operator/elevate", { method: "DELETE" });
      if (!res.ok) setError(await res.text());
      await load();
    } catch {
      setError("No answer. The window may still be open. Reload to see.");
    } finally {
      setBusy(false);
    }
  }

  // 🔴 The Console decides, and it now answers the right question.
  //
  // This used to be `win === null`, which relied on a 403 to hide the control.
  // Break-glass gets a 200, so the owner saw an "Elevate" button whose only
  // outcome was a refusal — and with D72 elevation off, no route demands a
  // window anyway. `elevationVisible` holds all three conditions and has its
  // own test.
  if (!elevationVisible(win)) return null;

  if (win.elevated) {
    return (
      <div className={s.elevated}>
        <span data-tip={win.reason}>Elevated{left ? ` · ${left}` : ""}</span>
        <IconButton icon="cancel" label="End elevation" onClick={close} busy={busy} />
        {error && <span className={s["text-danger"]}>{error}</span>}
      </div>
    );
  }

  return (
    <>
      <Button icon="unlock" onClick={() => setOpen(true)}>
        Elevate
      </Button>
      {open && (
        <Dialog
          title="Elevate"
          line="Opens a short admin window. The reason is logged."
          act={{
            label: "Elevate",
            icon: "unlock",
            run: elevate,
            blocked: reasonIsUsable(reason) ? null : `Reason: ${MIN_REASON} characters`,
          }}
          onClose={() => setOpen(false)}
        >
          <Field label="Reason" value={reason} onChange={(e) => setReason(e.target.value)} />
          <Field label="Reference" value={reference} onChange={(e) => setReference(e.target.value)} />
        </Dialog>
      )}
    </>
  );
}
