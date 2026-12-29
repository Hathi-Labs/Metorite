"use client";

// The People tab: one row for each person, with the seat acts in the Seat cell,
// the owner act in the Role cell. The address opens the person, and remove and
// delete are at the bottom there (task 7049).
//
// After each write the seats are read again, from the same read that drew them.
// So the rows, the counts and the waiting changes always come from ONE answer.
// A read that fails keeps the rows and says that they are old.

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { post, refusalOf, succeeded, type Answer } from "@/lib/answer";
import { brand, productName } from "@/lib/brand";
import type { DangerSight } from "@/lib/dangerActs";
import { isSeated, seatControl, type CatalogPlan, type MemberRow, type SeatRow } from "@/lib/format";
import { isSplitAnswer, makeOwnerLine, makeOwnerSummary, rowOffersMakeOwner } from "@/lib/makeOwner";
import {
  isSoleOwner,
  ownerCandidates,
  refusedBy,
  removeLabel,
  removeLine,
  type MemberRemoveMode,
} from "@/lib/memberRemove";
import { findPeople, peopleFoot, personState, roleWords, STATE_TIP } from "@/lib/people";
import { firstPlan, seatAnswer, seatPlans, type SeatAnswer } from "@/lib/seatAssign";
import {
  afterRead,
  changeFor,
  emailReleaseWords,
  isTiered,
  lostSeats,
  lostWords,
  namedTiers,
  planText,
  readSeatPicture,
  releasePlans,
  seatLines,
  seatRequest,
  seatText,
  seatWords,
  STALE,
  tierMember,
  tierOptions,
  waitingLine,
  type SeatAct,
  type SeatPicture,
  type SeatPlane,
  type SeatTier,
  type TierChange,
} from "@/lib/seatTiers";
import styles from "../../customers.module.css";
import { Button, IconButton } from "../../ui/Button";
import { Danger } from "../../ui/Danger";
import { Dialog } from "../../ui/Dialog";
import { Drawer } from "../../ui/Drawer";
import { Field, Filter, SelectField } from "../../ui/Form";
import { Bar, Notice, Pairs } from "../../ui/Layout";
import { Status, Toned } from "../../ui/Status";
import { Cell, Name, Row, Table } from "../../ui/Table";

/** A read of the seats that takes longer counts as a failed read. */
const READ_LIMIT_MS = 15_000;

/** Read the seats again, or null when no good answer came. */
async function readSeats(slug: string): Promise<SeatPicture | null> {
  try {
    const res = await fetch(`/api/operator/seats/summary?org_slug=${encodeURIComponent(slug)}`, {
      cache: "no-store",
      signal: AbortSignal.timeout(READ_LIMIT_MS),
    });
    return res.ok ? readSeatPicture(await res.json(), Date.now()) : null;
  } catch {
    return null;
  }
}

/** The dialog that is open, and the person it is for. */
type Open =
  | { kind: "give" | "release" | "tier" | "cancel" | "owner"; m: MemberRow }
  | { kind: "person" | MemberRemoveMode; m: MemberRow }
  | { kind: "add" }
  | { kind: "free" };

type Props = {
  slug: string;
  plans: CatalogPlan[];
  members: MemberRow[];
  /** Why the roster is empty, or null when it arrived. */
  membersError: string | null;
  /** Bought and used seats of each plan, from the row of the customer. */
  seats?: SeatRow[];
  /** The seats, the roster and the tiers of one read, or null. */
  picture?: SeatPicture | null;
  /** The acts that this staff role may see. */
  sight: DangerSight;
};

export default function People({ slug, plans, members, membersError, seats = [], picture = null, sight }: Props) {
  const router = useRouter();
  const [read, setRead] = useState<SeatPlane | null>(null);
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState<Open | null>(null);
  const [said, setSaid] = useState<SeatAnswer | null>(null);
  const [reading, setReading] = useState(false);
  // The rows made owner here, and the rows that a press left split: the Console
  // wrote and the app did not. A split row keeps its icon until a press works.
  const [made, setMade] = useState<string[]>([]);
  const [split, setSplit] = useState<string[]>([]);
  const list = useRef<HTMLDivElement | null>(null);
  const [aim, setAim] = useState<{ email: string } | null>(null);

  // The newest good read wins: this component's own, or the one of the page.
  const page: SeatPlane | null = picture && { picture, stale: false };
  const plane = read && (!picture || read.picture.readAt >= picture.readAt) ? read : page;
  const all = plane?.picture.members ?? members;
  const grid = plane?.picture.seats ?? seats;
  // With one tier the page names no tier.
  const tiers = isTiered(plane?.picture.tiers ?? []) ? namedTiers(plane?.picture ?? null) : [];
  /** The person as the page shows them: a new owner shows before the next read. */
  const shown = (m: MemberRow) => (made.includes(m.email) ? { ...m, role: "owner" } : m);
  const rows = findPeople(all, query);
  // Both halves come from one read, or nothing is said.
  const lost = plane ? lostSeats(plane.picture.seats, plane.picture.members) : [];
  const brandKey = brand().key;
  // The plan of a new seat: the first one that the catalog sells.
  const plan = plans[0]?.slug ?? "core";

  /** Read the seats again, and the head of the page with them. Null: no good answer. */
  async function refresh(): Promise<SeatPicture | null> {
    setReading(true);
    const next = await readSeats(slug);
    setRead((now) => {
      const from = now ?? page;
      return from ? afterRead(from, next) : next && { picture: next, stale: false };
    });
    setReading(false);
    router.refresh();
    return next;
  }

  /**
   * The end of one write. The answer shows before the read, which can be slow.
   * After a refusal the rows are read too: that is when an old row misleads.
   */
  async function settle(answer: SeatAnswer): Promise<string | null> {
    if (!answer.ok) {
      void refresh();
      return answer.text;
    }
    setSaid(answer);
    await refresh();
    return null;
  }

  async function seatAct(m: MemberRow, act: SeatAct): Promise<string | null> {
    const before = changeFor(m, plane?.picture.changes ?? []);
    const { path, body } = seatRequest(act, slug, m, tiers, plan);
    const a = await post(path, body);
    return settle(seatWords(act, m, a.status === undefined ? null : a, tiers, before));
  }

  /** Free a seat of an address that is on no row. */
  async function free(typed: string, picked: { slug: string; name: string }): Promise<string | null> {
    const r = await post("/api/operator/seats/release", { org_slug: slug, plan_slug: picked.slug, email: typed });
    const a = r.status === undefined ? null : r;
    const said = (m: MemberRow | null) => emailReleaseWords(typed, picked, a, m, tiers);
    if (said(null).ok || !a || a.status !== 200) return settle(said(null));
    // Nothing was released. A new read says which seat the person holds.
    const now = (await refresh())?.members ?? all;
    return said(now.find((m) => m.email.toLowerCase() === typed.toLowerCase()) ?? null).text;
  }

  const memberWrite = (a: Answer, done: string): SeatAnswer =>
    succeeded(a)
      ? { ok: true, text: done }
      : { ok: false, text: a.status === undefined ? refusalOf(a) : `${refusedBy(a.text)} refused: ${refusalOf(a)}` };

  async function remove(m: MemberRow, mode: MemberRemoveMode, newOwner: string): Promise<string | null> {
    const a = await post("/api/operator/members/remove", {
      org_slug: slug,
      email: m.email,
      mode,
      confirm: m.email,
      ...(newOwner ? { new_owner_email: newOwner } : {}),
    });
    return settle(memberWrite(a, mode === "purge" ? `${m.email} is deleted.` : `${m.email} has no access now.`));
  }

  async function makeOwner(m: MemberRow): Promise<string | null> {
    const a = await post("/api/operator/members/make-owner", { org_slug: slug, email: m.email, confirm: m.email });
    if (succeeded(a)) {
      setMade((d) => [...d, m.email]);
      setSplit((d) => d.filter((e) => e !== m.email));
    } else if (isSplitAnswer(a.text)) {
      setSplit((d) => (d.includes(m.email) ? d : [...d, m.email]));
    }
    return settle(memberWrite(a, makeOwnerSummary(m.email, a.text)));
  }

  function ask(next: Open) {
    setSaid(null);
    setOpen(next);
  }
  function close() {
    if (open && "m" in open) setAim({ email: open.m.email });
    setOpen(null);
  }
  // The dialog gives the focus back to its icon. When that icon is gone, the
  // Seat cell of the row takes it, or a keyboard has no place on the page.
  useEffect(() => {
    if (!aim || (document.activeElement && document.activeElement !== document.body)) return;
    const cell = [...(list.current?.querySelectorAll<HTMLElement>("[data-seat-of]") ?? [])].find(
      (el) => el.dataset.seatOf === aim.email,
    );
    (cell?.querySelector<HTMLElement>("button") ?? cell)?.focus({ preventScroll: true });
  }, [aim]);

  return (
    <div ref={list}>
      <Bar>
        <Filter value={query} onChange={setQuery} label="Filter people" />
        <span className={styles.seats}>
          {seatLines(grid, tiers).map((l) => (
            <span key={l.text} className={l.over ? styles.over : undefined}>
              {l.text}
            </span>
          ))}
          {/* 🔴 The only way to free a live seat that has no membership. No row
              shows it, but the customer pays for it. */}
          <span className={styles.lost}>
            {lostWords(lost)}
            <IconButton icon="releaseSeat" label="Release a seat by email" onClick={() => ask({ kind: "free" })} />
          </span>
        </span>
        {/* 🔴 On Aroh only, until SGN-9. There a seat also makes the person a
            member. On Metorite a person joins by the invite of their admin. */}
        {brandKey === "aroh" && (
          <Button icon="add" end onClick={() => ask({ kind: "add" })}>
            Add a person
          </Button>
        )}
      </Bar>
      {/* Each Notice is its own live region, so nothing wraps them in a second. */}
      <div>
        {said?.ok && <Notice tone="ok">{said.text}</Notice>}
        {plane?.stale && (
          <Notice tone="warn">
            {STALE} <IconButton icon="refresh" label="Read again" busy={reading} onClick={() => void refresh()} />
          </Notice>
        )}
      </div>
      <Table
        label="People"
        cols={[
          { label: "Person" },
          { label: "Role" },
          { label: "State", tip: STATE_TIP },
          { label: "Seat" },
        ]}
        empty={membersError && all.length === 0 ? `Not known. ${membersError}` : rows.length === 0 ? (query ? "No match" : "None") : null}
        foot={rows.length > 0 && peopleFoot(rows.length, all.map((m) => tierMember(m, tiers))).map((t) => <span key={t}>{t}</span>)}
      >
        {rows.map((m) => (
          <Person
            key={m.email}
            m={shown(m)}
            tiers={tiers}
            change={plane && tiers.length ? changeFor(m, plane.picture.changes) : null}
            seats={grid}
            readAt={plane?.picture.readAt ?? 0}
            canOwn={rowOffersMakeOwner(m, brandKey, made, split)}
            ask={(kind) => ask({ kind, m })}
          />
        ))}
      </Table>
      {open?.kind === "person" && (
        <PersonDrawer m={shown(open.m)} tiers={tiers} sight={sight} ask={(kind) => ask({ kind, m: open.m })} onClose={close} />
      )}
      {open?.kind === "give" && (
        <Dialog
          title="Give a seat?"
          target={open.m.email}
          line={freeLine(grid, plan)}
          act={{ label: "Give", icon: "giveSeat", run: () => seatAct(open.m, { kind: "assign" }) }}
          onClose={close}
        />
      )}
      {open?.kind === "release" && (
        <Dialog
          title="Release the seat?"
          target={open.m.email}
          line="They stay a member. To end access, open the person."
          act={{ label: "Release", icon: "releaseSeat", danger: true, run: () => seatAct(open.m, { kind: "release" }) }}
          onClose={close}
        />
      )}
      {open?.kind === "cancel" && (
        <Dialog
          title="Cancel the change?"
          target={open.m.email}
          line="The present tier stays."
          act={{ label: "Cancel change", icon: "cancel", run: () => seatAct(open.m, { kind: "cancel" }) }}
          onClose={close}
        />
      )}
      {open?.kind === "owner" && (
        <Dialog
          title="Make owner?"
          target={open.m.email}
          line={makeOwnerLine(slug)}
          act={{ label: "Make owner", icon: "owner", run: () => makeOwner(open.m) }}
          onClose={close}
        />
      )}
      {open?.kind === "tier" && (
        <TierDialog
          m={open.m}
          tiers={tiers}
          change={changeFor(open.m, plane?.picture.changes ?? [])}
          seats={grid}
          run={(tier) => seatAct(open.m, { kind: "move", tier })}
          onClose={close}
        />
      )}
      {(open?.kind === "remove" || open?.kind === "purge") && (
        <RemoveDialog
          m={open.m}
          mode={open.kind}
          roster={all}
          run={(newOwner) => remove(open.m, open.kind as MemberRemoveMode, newOwner)}
          onClose={close}
        />
      )}
      {open?.kind === "free" && (
        <FreeDialog
          slug={slug}
          plans={releasePlans(seatPlans(plans, grid), lost, tiers, productName())}
          run={free}
          onClose={close}
        />
      )}
      {open?.kind === "add" && (
        <AddDialog slug={slug} plans={seatPlans(plans, grid)} tiers={tiers} settle={settle} onClose={close} />
      )}
    </div>
  );
}

/** "4 free." for the plan of the new seat. The Console has the last word. */
function freeLine(seats: SeatRow[], plan: string): string | undefined {
  const line = seats.find((s) => s.plan_slug === plan);
  return line ? (line.available > 0 ? `${line.available} free.` : "No free seat now.") : undefined;
}

function Person({
  m,
  tiers,
  change,
  seats,
  readAt,
  canOwn,
  ask,
}: {
  m: MemberRow;
  tiers: SeatTier[];
  change: TierChange | null;
  seats: SeatRow[];
  readAt: number;
  canOwn: boolean;
  ask: (kind: "give" | "release" | "tier" | "cancel" | "owner" | "person") => void;
}) {
  const holds = tierMember(m, tiers);
  const seat = seatControl(holds);
  const text = seatText(m, tiers);
  const state = personState(m.status);
  const act = (icon: Parameters<typeof IconButton>[0]["icon"], words: string, kind: Parameters<typeof ask>[0]) => (
    <IconButton icon={icon} label={`${words}, ${m.email}`} onClick={() => ask(kind)} />
  );
  return (
    <Row>
      <Cell>
        <Name onClick={() => ask("person")}>{m.email}</Name>
      </Cell>
      <Cell>
        <span className={styles.seat}>
          {roleWords(m.role)} {canOwn && act("owner", "Make owner", "owner")}
        </span>
      </Cell>
      <Cell>
        <Status tone={state.tone}>{state.text}</Status>
      </Cell>
      <Cell>
        <span className={styles.seat} data-seat-of={m.email} tabIndex={-1}>
          {isSeated(holds) ? text.main : <Toned tone={m.status === "removed" ? "muted" : "warn"}>None</Toned>}
          {text.more && <Toned tone="muted">{text.more}</Toned>}
          {/* The tier act leads, so it takes the focus after a write. */}
          {tierOptions(m, tiers, change, seats).length > 0 && act("edit", "Change tier", "tier")}
          {seat === "release" && act("releaseSeat", "Release seat", "release")}
          {seat === "assign" && act("giveSeat", "Give a seat", "give")}
          {change && act("cancel", "Cancel the tier change", "cancel")}
        </span>
        {change && (
          <span className={change.blocked ? `${styles.wait} ${styles.waitBlocked}` : styles.wait}>
            {waitingLine(change, tiers, readAt)}
          </span>
        )}
      </Cell>
    </Row>
  );
}

/** One person: the facts, then the acts that end their access. */
function PersonDrawer({
  m,
  tiers,
  sight,
  ask,
  onClose,
}: {
  m: MemberRow;
  tiers: SeatTier[];
  sight: DangerSight;
  ask: (kind: MemberRemoveMode) => void;
  onClose: () => void;
}) {
  const state = personState(m.status);
  const text = seatText(m, tiers);
  const label = removeLabel(m.status);
  return (
    <Drawer title={m.email} onClose={onClose}>
      <Pairs
        items={[
          ["Role", roleWords(m.role)],
          ["State", <Status key="state" tone={state.tone}>{state.text}</Status>],
          ["Seat", isSeated(tierMember(m, tiers)) ? [text.main, text.more].filter(Boolean).join(" ") : "None"],
        ]}
      />
      <Danger
        rows={[
          ...(sight.remove && label !== null
            ? [{ name: `${label}, ${m.email}`, label, line: `${removeLine(m.status)} To come back, they need a new invite.`, run: () => ask("remove") }]
            : []),
          ...(sight.purge
            ? [{ name: `Delete for good, ${m.email}`, label: "Delete for good", line: PURGE_LINE, run: () => ask("purge") }]
            : []),
        ]}
      />
    </Drawer>
  );
}

/** What a delete does, in the drawer and in its dialog. */
const PURGE_LINE = "Permanent. Their own data goes too.";

/** Move one person to another tier. Each choice says when it applies, so the
 *  operator reads it before the write. */
function TierDialog({
  m,
  tiers,
  change,
  seats,
  run,
  onClose,
}: {
  m: MemberRow;
  tiers: SeatTier[];
  change: TierChange | null;
  seats: SeatRow[];
  run: (tier: string) => Promise<string | null>;
  onClose: () => void;
}) {
  const [picked, setPicked] = useState("");
  const options = tierOptions(m, tiers, change, seats);
  const pick = options.find((o) => o.value === picked);
  return (
    <Dialog
      title="Change tier"
      target={`${m.email}, ${seatText(m, tiers).main} now`}
      line={change ? "The change that waits is dropped." : undefined}
      act={{
        label: pick ? `Move to ${pick.label}` : "Move",
        icon: "confirm",
        blocked: pick ? null : "Choose a tier",
        run: () => run(picked),
      }}
      onClose={onClose}
    >
      <fieldset className={styles.pick} aria-label="Tier">
        {options.map((o) => (
          <label key={o.value}>
            <input type="radio" name="seat-tier" value={o.value} checked={o.value === picked} onChange={() => setPicked(o.value)} />
            <span>{o.label}</span>
            <small>{o.description}</small>
          </label>
        ))}
      </fieldset>
    </Dialog>
  );
}

/**
 * Remove, revoke an invite, or delete for good. A delete takes the typed
 * address, because nothing brings the data back.
 *
 * 🔴 The only active owner cannot go with no new billing owner (owner decision,
 * 2026-10-15). With nobody to choose, the button stays off and says why.
 */
function RemoveDialog({
  m,
  mode,
  roster,
  run,
  onClose,
}: {
  m: MemberRow;
  mode: MemberRemoveMode;
  roster: MemberRow[];
  run: (newOwner: string) => Promise<string | null>;
  onClose: () => void;
}) {
  const [newOwner, setNewOwner] = useState("");
  const heirs = isSoleOwner(roster, m.email) ? ownerCandidates(roster, m.email) : null;
  const label = mode === "purge" ? "Delete" : (removeLabel(m.status) ?? "Remove");
  return (
    <Dialog
      title={mode === "purge" ? "Delete for good?" : `${label}?`}
      target={m.email}
      line={mode === "purge" ? PURGE_LINE : removeLine(m.status)}
      typed={mode === "purge" ? m.email : undefined}
      act={{
        label,
        icon: mode === "purge" ? "delete" : "removePerson",
        danger: true,
        blocked:
          heirs === null || newOwner
            ? null
            : heirs.length === 0
              ? "The only owner. First add an active member"
              : "Choose the new owner",
        run: () => run(newOwner),
      }}
      onClose={onClose}
    >
      {heirs !== null && heirs.length > 0 && (
        <SelectField label="New billing owner" value={newOwner} onChange={(e) => setNewOwner(e.target.value)}>
          <option value="">Choose</option>
          {heirs.map((h) => (
            <option key={h} value={h}>
              {h}
            </option>
          ))}
        </SelectField>
      )}
    </Dialog>
  );
}

/** Release a seat for an address that is not on the list. */
function FreeDialog({
  slug,
  plans,
  run,
  onClose,
}: {
  slug: string;
  plans: { slug: string; name: string }[];
  run: (email: string, plan: { slug: string; name: string }) => Promise<string | null>;
  onClose: () => void;
}) {
  const [email, setEmail] = useState("");
  const [plan, setPlan] = useState(plans[0]?.slug ?? "");
  const typed = email.trim();
  const picked = plans.find((p) => p.slug === plan);
  return (
    <Dialog
      title="Release a seat?"
      target={typed || slug}
      line="For an address that is not on the list."
      act={{
        label: "Release",
        icon: "releaseSeat",
        danger: true,
        blocked: !typed ? "Type the email" : picked ? null : "No plan to choose",
        run: async () => (picked ? run(typed, picked) : null),
      }}
      onClose={onClose}
    >
      <Field label="Email" type="email" value={email} placeholder="name@company.com" onChange={(e) => setEmail(e.target.value)} />
      {plans.length > 1 && (
        <SelectField label="Plan" value={plan} onChange={(e) => setPlan(e.target.value)}>
          {plans.map((p) => (
            <option key={p.slug} value={p.slug}>
              {p.name}
            </option>
          ))}
        </SelectField>
      )}
    </Dialog>
  );
}

/** A seat for an address that is not on the list. The route makes the person a
 *  member too, and `seatAnswer` says what it did. */
function AddDialog({
  slug,
  plans,
  tiers,
  settle,
  onClose,
}: {
  slug: string;
  plans: CatalogPlan[];
  tiers: SeatTier[];
  settle: (a: SeatAnswer) => Promise<string | null>;
  onClose: () => void;
}) {
  const [email, setEmail] = useState("");
  const [plan, setPlan] = useState(firstPlan(plans));
  return (
    <Dialog
      title="Add a person"
      target={slug}
      line="They get a seat and can sign in."
      act={{
        label: "Add",
        icon: "add",
        blocked: email.trim() ? null : "Type the email",
        run: async () => {
          const typed = email.trim();
          const a = await post("/api/operator/seats", { org_slug: slug, plan_slug: plan, email: typed });
          return settle(a.status === undefined ? { ok: false, text: refusalOf(a) } : seatAnswer(typed, a.status, a.text));
        },
      }}
      onClose={onClose}
    >
      <Field label="Email" type="email" value={email} placeholder="name@company.com" onChange={(e) => setEmail(e.target.value)} />
      {plans.length > 1 && (
        <SelectField label="Plan" value={plan} onChange={(e) => setPlan(e.target.value)}>
          {plans.map((p) => (
            <option key={p.slug} value={p.slug}>
              {planText(p, tiers, productName())}
            </option>
          ))}
        </SelectField>
      )}
    </Dialog>
  );
}
