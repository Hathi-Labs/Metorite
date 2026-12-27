"use client";

/**
 * Organisation → Seat assignments.
 *
 * Owning spec: `project-docs/specs/launch_surface.md` §6.2 · LS-7. D49.
 * The plumbing is `customer_console.md` §6 **CP-2h slice 1 — D-SEAT-4**.
 *
 * One row per member of the organization, each **Seated** or **Unassigned**,
 * with Assign / Release. Above them, the seat counts — `purchased`,
 * `assigned`, `available` — read verbatim from the Console's seat grid.
 *
 * ## Three rules this surface exists to keep
 *
 * 1. **Nothing here computes a seat count.** Every number is the Console's,
 *    computed once by `seat_counts` (D32.5) and clamped there. After a write
 *    the surface REFETCHES rather than adjusting a number locally, because a
 *    locally-adjusted count is a second implementation that drifts the first
 *    time a write partially succeeds.
 * 2. **Unassigned is a state, not an absence.** The roster comes from the
 *    GATEWAY (every member), and seat state from the Console (only members who
 *    have held one). Releasing somebody must leave them on this screen with an
 *    enabled Assign — see `lib/seatRoster.ts` for the join and why it is that
 *    way round.
 * 3. **The refusals are the Console's, relayed — and a refusal is not an
 *    outage.** A cap 409 on a WRITE shows the Console's own `buy_more`
 *    sentence. On the READ, `interpretOverviewRead` (in `lib/seatRoster.ts`,
 *    where a test can reach it — inline here it was not, which is how it stayed
 *    wrong) maps the status onto five states: **403 is the founder-only state**,
 *    calm and non-red, because the Console ANSWERED and said this account is not
 *    an active `owner|admin` in its registry — which today is every admin except
 *    the founder, no Console code path ever writing `role='admin'` (§6 CP-2f);
 *    **409 is the multi-org state**, its own sentence, fixed by CP-2h slice 2;
 *    503 alone means this deployment is unwired; and only an unrecognised status
 *    is an error. This surface still pre-judges nothing — the authorization is
 *    `_admin_scheme_context`'s and the capacity check is `decide_assignment`'s;
 *    it just stops relabelling their verdicts as an incident.
 *
 * ## Where the data comes from — CP-2h slice 1 (2026-08-24)
 *
 * The READ is `/api/org/seats`: browser → Next hop → **gateway** → Console's
 * deployment-key `seat_admin` door. It used to come from
 * `/api/billing/{seats,members}`, which present a per-org
 * `CUSTOMER_CONSOLE_ORG_KEY` — and on a shared multi-tenant deployment there is
 * no single correct org key, so the variable is unset and the tab read
 * "not configured for this deployment" **forever**. That was structural, not a
 * missing flag. One read now returns both halves, so the counts and the roster
 * are one consistent snapshot rather than two races.
 *
 * The WRITES stay on `/api/billing/seats/{assign,release}` — which despite the
 * path are **already** the gateway hops, holding no Console credential and
 * reaching the same deployment-key door. A duplicate pair under `/api/org/`
 * shipped with this slice and was deleted in the same review: the seam is the
 * gateway route, and a second BFF file in front of it is a second way to say one
 * thing (CLAUDE.md §5). Retiring the `/api/billing/` NAME for these two is a
 * later slice's rename, not a reason to keep two implementations.
 *
 * ## Seat tiers (PLN-5a, `seat_plans.md` §5)
 *
 * With more than one tier, a row names its tier and offers a move to another
 * one. `lib/seatTiers.ts` holds the rules and the words. The Console decides
 * whether a move applies now or waits, and the tab shows its answer. With one
 * tier the tab looks as it did before.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import SelectButton, { type SelectOption } from "@/components/ui/SelectButton";
import { useAccess } from "@/components/AccessProvider";
import { hasCapability } from "@/lib/access";
import { updateDay } from "@/app/projects/lib/projectUpdateLine";
import { useMemberZone } from "@/lib/shell/memberZone";
import { snoozeZone } from "@/lib/shell/reminderBand";
import { statusAccent } from "@/lib/statusAccent";
import type { Member } from "@/app/settings/members/types";
import { assignBody, releaseBody } from "@/app/settings/billing/lib/manage";
import { SEAT_COUNTS, type SeatPlan } from "@/app/settings/billing/lib/seats";

import SeatWaitingNotice from "./SeatWaitingNotice";
import {
  buildSeatRows,
  canOfferSeat,
  interpretOverviewRead,
  isSeated,
  tally,
  type SeatRow,
} from "./lib/seatRoster";
import {
  FIRST_LOAD,
  afterRead,
  controlAfterWrite,
  seatData,
  type SeatPlane,
  type SeatRead,
} from "./lib/seatPlane";
import {
  assignWriteWords,
  cancelTierBody,
  cancelWriteWords,
  changeFor,
  isTiered,
  planName,
  releaseLabel,
  releaseWriteWords,
  seatBadge,
  tierBody,
  tierRow,
  tierOptions,
  tierWriteWords,
  waitingLine,
  type SeatWords,
} from "./lib/seatTiers";
import { NOBODY_WAITS, waitsFor, type SeatWaiting } from "./lib/seatWaiting";

/** The read, in one place. Any failure to answer is `error`, never a throw. */
export async function readSeats(fetchImpl: typeof fetch = fetch): Promise<SeatRead> {
  try {
    // ONE read for both halves (CP-2h slice 1): the Console composes the seat
    // grid and the roster in a single transaction, so the counts and the rows
    // cannot disagree the way two independent fetches could.
    const r = await fetchImpl("/api/org/seats", { cache: "no-store" });
    const payload: unknown = await r.json().catch(() => null);
    // Status → state in ONE place, `lib/seatRoster.ts`, because "which
    // non-2xx is an outage" is a judgement. 503 is this deployment's missing
    // configuration; 403 and 409 are the Console ANSWERING; only the remainder
    // is an incident.
    const state = interpretOverviewRead(r.status, payload);
    return { state, data: state === "ready" ? seatData(payload, Date.now()) : null };
  } catch {
    return { state: "error", data: null };
  }
}

/** The four seat writes, each one a gateway hop under `/api/billing/seats/`. */
type SeatWrite = "assign" | "release" | "tier" | "tier/cancel";

/** Post one write and say what the Console answered. It never throws. */
export async function postSeat(
  kind: SeatWrite,
  body: unknown,
  words: (status: number, payload: unknown) => SeatWords,
  fetchImpl: typeof fetch = fetch,
): Promise<SeatWords> {
  try {
    // The gateway-backed pairs — no Console credential, same deployment-key
    // door as the read. The `/api/billing/` prefix is a name this surface
    // deliberately did not duplicate under `/api/org/`.
    const res = await fetchImpl(`/api/billing/seats/${kind}`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(body),
    });
    return words(res.status, await res.json().catch(() => null));
  } catch {
    // The connection dropped, so the write may have happened or not.
    return words(502, null);
  }
}

/** Which control started a write, so the focus can go back to it. */
type RowAct = "assign" | "release" | "move" | "cancel";

export default function SeatsTab({
  members,
  loading,
  onChanged,
  waiting = NOBODY_WAITS,
  onOpenMembers = () => {},
}: {
  /** The gateway roster the parent already loaded. One read, two tabs. */
  members: Member[];
  loading: boolean;
  /** Refetch the parent's roster after a write. */
  onChanged: () => Promise<void> | void;
  /** SGN-7: who waits for a seat. It comes from the tenant plane. */
  waiting?: SeatWaiting;
  /** Open the Members tab, where Remove frees a seat. */
  onOpenMembers?: () => void;
}) {
  const { access } = useAccess();
  const [plane, setPlane] = useState<SeatPlane>(FIRST_LOAD);
  /** The member whose write runs. One write at a time, for the whole tab. */
  const [busy, setBusy] = useState("");
  const [said, setSaid] = useState<SeatWords | null>(null);
  /** The write that just ended, for the focus. */
  const [ended, setEnded] = useState<{ email: string; act: RowAct } | null>(null);
  const list = useRef<HTMLDivElement | null>(null);

  /** The number of the newest read. The answer of an older one is dropped. */
  const newest = useRef(0);

  const load = useCallback(async () => {
    const mine = (newest.current += 1);
    const read = await readSeats();
    if (mine === newest.current) setPlane((now) => afterRead(now, read));
  }, []);

  useEffect(() => {
    const run = async () => {
      await load();
    };
    void run();
  }, [load]);

  // The write control is disabled while the write runs, so the browser drops the
  // focus to the page. Give it back to the row, unless the member moved it.
  useEffect(() => {
    if (!ended || (document.activeElement && document.activeElement !== document.body)) return;
    const row = [...(list.current?.querySelectorAll<HTMLElement>("[data-seat-row]") ?? [])].find(
      (el) => el.dataset.seatRow === ended.email,
    );
    if (!row) return;
    const controls = [...row.querySelectorAll<HTMLButtonElement>("button")];
    const at = controlAfterWrite(
      controls.map((el) => ({
        act: el.closest<HTMLElement>("[data-seat-act]")?.dataset.seatAct,
        disabled: el.disabled,
      })),
      ended.act,
    );
    (controls[at] ?? row).focus({ preventScroll: true });
  }, [ended]);

  // The member's saved zone, else the browser's: the zone of every date below.
  const zone = snoozeZone(useMemberZone());

  const write = async (
    row: SeatRow,
    act: RowAct,
    kind: SeatWrite,
    body: unknown,
    words: (status: number, payload: unknown) => SeatWords,
  ) => {
    setBusy(row.email);
    setSaid(null);
    setEnded(null);
    setSaid(await postSeat(kind, body, words));
    // Refetch whatever the outcome — including after a failure, because a
    // write that failed halfway is exactly when a stale count misleads.
    await load();
    setBusy("");
    setEnded({ email: row.email, act });
    await onChanged();
  };

  return (
    <SeatsView
      plane={plane}
      said={said}
      members={members}
      loading={loading}
      busy={busy}
      zone={zone}
      listRef={list}
      /*
       * `billing:purchase` on top of the page's admin gate, mirroring
       * `/settings/billing`. Neither is the boundary: the real authorization is
       * Console-side, and hiding a control the caller cannot use is a courtesy —
       * offering one whose only outcome is a 403 is worse.
       */
      canManage={hasCapability(access, "billing:purchase")}
      onRetry={() => {
        // With no rows to keep, the retry shows that it runs.
        setPlane((now) => (now.data ? now : FIRST_LOAD));
        void load();
      }}
      onDismiss={() => setSaid(null)}
      onWrite={(...args) => void write(...args)}
      waiting={waiting}
      onOpenMembers={onOpenMembers}
    />
  );
}

/** The tab for one state. It fetches nothing, so a test can draw each state. */
export function SeatsView({
  plane,
  said,
  members,
  loading,
  busy,
  zone,
  listRef,
  canManage,
  onRetry,
  onDismiss,
  onWrite,
  waiting = NOBODY_WAITS,
  onOpenMembers = () => {},
}: {
  plane: SeatPlane;
  said: SeatWords | null;
  members: Member[];
  loading: boolean;
  busy: string;
  zone: string;
  listRef?: React.Ref<HTMLDivElement>;
  canManage: boolean;
  onRetry: () => void;
  onDismiss: () => void;
  onWrite: (
    row: SeatRow,
    act: RowAct,
    kind: SeatWrite,
    body: unknown,
    words: (status: number, payload: unknown) => SeatWords,
  ) => void;
  waiting?: SeatWaiting;
  onOpenMembers?: () => void;
}) {
  return (
    <div className="flex flex-col gap-4">
      {/* SGN-7: above each state of the seat plane. Most admins read the 403. */}
      <SeatWaitingNotice
        count={waiting.count}
        seatsHidden={plane.view === "restricted"}
        onOpenMembers={onOpenMembers}
      />
      <SeatsBody
        view={plane.view}
        data={plane.data}
        members={members}
        loading={loading}
        busy={busy}
        zone={zone}
        listRef={listRef}
        canManage={canManage}
        onRetry={onRetry}
        onWrite={onWrite}
        waiting={waiting}
      />
      {/* Under the rows, so a result never moves them (M1). It sticks to the
          foot of the page, so a member far down the list still reads it. The two
          regions are always there: a screen reader does not say a region that
          comes with its text. */}
      <div className="sticky bottom-0 z-10 flex flex-col gap-2">
        <div role="status">
          {said?.kind === "done" ? <Said text={said.text} onDismiss={onDismiss} /> : null}
          {plane.stale ? (
            <div className="mt-2 flex items-center gap-2 rounded-lg border border-border bg-card px-3 py-2 text-xs text-foreground first:mt-0">
              <Icon
                name="AlertTriangle"
                size={13}
                aria-hidden
                className={`shrink-0 ${statusAccent({ color: "amber" }).text}`}
              />
              <span className="flex-1">Could not refresh. This list can be out of date.</span>
              <Button size="sm" variant="secondary" onClick={onRetry}>
                Try again
              </Button>
            </div>
          ) : null}
        </div>
        <div role="alert">
          {said?.kind === "problem" ? <Said text={said.text} onDismiss={onDismiss} problem /> : null}
        </div>
      </div>
    </div>
  );
}

/** What the last write answered. The fill is solid, because the rows scroll behind it. */
function Said({ text, onDismiss, problem = false }: { text: string; onDismiss: () => void; problem?: boolean }) {
  return (
    <div
      className={`flex items-start gap-2 rounded-lg border bg-card px-3 py-2 text-xs ${
        problem ? "border-destructive/30 text-destructive" : "border-border text-foreground"
      }`}
    >
      <span className="min-w-0 flex-1 break-words">{text}</span>
      <button type="button" onClick={onDismiss} aria-label="Dismiss">
        <Icon name="X" size={13} />
      </button>
    </div>
  );
}

function SeatsBody({
  view: plane,
  data,
  members,
  loading,
  busy,
  zone,
  listRef,
  canManage,
  onRetry,
  onWrite,
  waiting,
}: {
  view: SeatPlane["view"];
  data: SeatPlane["data"];
  waiting: SeatWaiting;
} & Pick<
  React.ComponentProps<typeof SeatsView>,
  "members" | "loading" | "busy" | "zone" | "listRef" | "canManage" | "onRetry" | "onWrite"
>) {
  const rows = useMemo(() => buildSeatRows(members, data?.billing ?? null), [members, data]);
  const grid: SeatPlan[] = data?.plans ?? [];
  const tiers = data?.tiers ?? [];
  const counts = tally(rows.map((row) => tierRow(row, tiers)));
  /**
   * The plan a seat is assigned ON: the first row of the grid.
   *
   * The grid comes in catalog order, so Standard stays first. A member takes a
   * seat tier at the first sign-in, so the tier control moves only a member who
   * holds one (PLN-5a).
   */
  const plan = grid[0]?.plan_slug ?? "core";
  const day = (iso: string) => updateDay(iso, zone);

  if (plane === "unconfigured") {
    return (
      <Notice
        icon="PlugZap"
        title="Seat management is not configured for this deployment"
        body="Seats are held by the Customer Console, which this deployment cannot reach yet. Members and roles are unaffected — everyone on the Members tab still signs in normally."
      />
    );
  }

  // 403 — the Console answered. It is not an outage and it must not look like
  // one: the registry role it gates on is only ever `owner` for the founder (no
  // Console door writes `role='admin'`), so this is the state MOST admins see.
  if (plane === "restricted") {
    return (
      <Notice
        icon="Info"
        title="Seats are managed by this organization's founder"
        body="Seat management is limited to the organization's founder for now — you can manage members on the Members tab. Nothing is wrong: the seat plane answered, it just does not recognise this account as the one that holds the subscription."
      />
    );
  }

  // 409 — the acting email is a member of more than one organization on this
  // deployment and the seat plane will not guess between them. Slice 2 threads
  // the signed-in organization through, which removes this state entirely.
  if (plane === "ambiguous") {
    return (
      <Notice
        icon="Layers"
        title="This email belongs to more than one organization here"
        body="Seat management cannot yet tell which organization's seats to show for an account that is a member of several on this deployment, so it is showing none rather than guessing. Members and roles are unaffected — the Members tab works normally."
      />
    );
  }

  if (plane === "error") {
    return (
      <Notice
        icon="AlertTriangle"
        tone="warning"
        title="Could not read seats"
        body="The seat plane did not answer. The Members tab is unaffected."
        action={
          <Button size="sm" variant="secondary" onClick={onRetry}>
            Try again
          </Button>
        }
      />
    );
  }

  return (
    <div className="flex flex-col gap-4">
      {/* ── The counts, verbatim from the Console's seat grid ─────────────── */}
      <div className="rounded-xl border border-border bg-card/40 p-4">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold text-foreground">Seats</h2>
          <span className="text-[11px] text-muted-foreground">
            {counts.seated} of {counts.total} people seated ·{" "}
            {counts.unassigned} unassigned
          </span>
        </div>
        {grid.length === 0 ? (
          <p className="mt-2 text-xs text-muted-foreground">
            No seats have been bought yet. Assigning one will report how many
            more you need.
          </p>
        ) : (
          // One line for each tier, so the counts of two tiers never run together.
          <div className={`mt-3 flex gap-6 ${isTiered(tiers) ? "flex-col gap-y-3" : "flex-wrap"}`}>
            {grid.map((p) => (
              <div key={p.plan_slug} className="flex gap-6">
                {/* Two tiers would give two unnamed sets of counts. */}
                {grid.length > 1 ? (
                  <div
                    className={`self-center text-xs font-medium text-foreground ${
                      isTiered(tiers) ? "min-w-16 shrink-0" : ""
                    }`}
                  >
                    {planName(p.plan_slug, tiers)}
                  </div>
                ) : null}
                {SEAT_COUNTS.map((c) => (
                  <div key={c.key}>
                    <div className="text-lg font-semibold text-foreground">
                      {p[c.key]}
                    </div>
                    <div className="text-[10px] uppercase tracking-wider text-muted-foreground">
                      {c.label}
                    </div>
                  </div>
                ))}
                {/* The server's FLAG, never derived from `available === 0` —
                    a plan can be oversubscribed with available clamped to zero,
                    and can have zero available without being oversubscribed. */}
                {p.oversubscribed ? (
                  <div className="self-center rounded-md border border-warning/40 bg-warning/10 px-2 py-1 text-[10px] text-warning">
                    More seats are assigned than were bought
                  </div>
                ) : null}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Reaching this list at all means the Console admitted the caller as an
          `owner|admin` of the org, so the old "you can look but not touch"
          reader — a plain member — cannot get here any more; they are the 403
          above. What remains is the genuine, narrow case: the two gates live on
          two different planes (registry role vs tenant capability) and can
          disagree, so the copy names both instead of implying a read-only
          viewer role that does not exist. */}
      {!canManage ? (
        <p className="text-xs text-muted-foreground">
          Reading seats needs your registry role and changing them needs the{" "}
          <code className="font-mono">billing:purchase</code> capability — two
          different planes. This account has the first and not the second, so
          the roster is visible and Assign / Release are not.
        </p>
      ) : null}

      {/* ── One row per member of the organization ────────────────────────── */}
      {loading || plane === "loading" ? (
        <div className="flex items-center gap-2 text-xs text-muted-foreground">
          <Icon name="Loader2" size={14} className="animate-spin" /> Loading
          seats…
        </div>
      ) : rows.length === 0 ? (
        <p className="text-xs text-muted-foreground">
          Nobody is in the organization yet. Invite someone from the Members
          tab.
        </p>
      ) : (
        // `scroll-mb` keeps a focused control clear of the result below (M4).
        <div ref={listRef} className="flex flex-col gap-2 [&_button]:scroll-mb-24">
          {rows.map((all) => {
            const row = tierRow(all, tiers);
            const change = changeFor(row, data?.changes ?? []);
            const who = row.displayName;
            const waits = waitsFor(waiting, row.email);
            return (
              <SeatRowCard
                key={row.email}
                row={row}
                canManage={canManage}
                plan={plan}
                busy={busy === row.email}
                locked={busy !== ""}
                onAssign={() =>
                  onWrite(row, "assign", "assign", assignBody(row.email, plan), (s, p) =>
                    assignWriteWords(s, p, who),
                  )
                }
                onRelease={() => {
                  const slug = row.seats[0] ?? plan;
                  onWrite(row, "release", "release", releaseBody(row.email, slug), (s, p) =>
                    releaseWriteWords(s, p, who, slug, plan, tiers, change),
                  );
                }}
                badge={seatBadge(all, tiers, waits)}
                waitsForSeat={waits}
                waiting={change ? waitingLine(change, tiers, day, data?.readAt ?? 0) : null}
                blocked={change?.blocked ?? false}
                moves={tierOptions(row, tiers, change, canManage, grid)}
                onMove={(tier) =>
                  onWrite(row, "move", "tier", tierBody(row.email, tier), (s, p) =>
                    tierWriteWords(s, p, who, tiers, day, change),
                  )
                }
                onCancelMove={() =>
                  onWrite(row, "cancel", "tier/cancel", cancelTierBody(row.email), (s, p) =>
                    cancelWriteWords(s, p, who),
                  )
                }
              />
            );
          })}
        </div>
      )}
    </div>
  );
}

/** Exported so that a test can draw a row in each state (`seatTiers.test.tsx`). */
export function SeatRowCard({
  row,
  canManage,
  plan,
  busy,
  locked,
  onAssign,
  onRelease,
  badge,
  waitsForSeat = false,
  waiting,
  blocked,
  moves,
  onMove,
  onCancelMove,
}: {
  row: SeatRow;
  canManage: boolean;
  plan: string;
  /** The write of THIS row runs. */
  busy: boolean;
  /** A write runs somewhere on the tab, so no row starts another one. */
  locked: boolean;
  onAssign: () => void;
  onRelease: () => void;
  /** "Unassigned", "Waits for a seat", "Seated" or the name of the tier. */
  badge: string;
  /** SGN-7: this member signed in, and no seat was free for them. */
  waitsForSeat?: boolean;
  /** The line of the tier change that waits, or null. */
  waiting: string | null;
  /** The change is due and the lower tier is full. */
  blocked: boolean;
  /** The tiers that this member may move to. Empty draws no control. */
  moves: SelectOption[];
  onMove: (tier: string) => void;
  onCancelMove: () => void;
}) {
  const seated = isSeated(row);
  const canCancel = canManage && waiting !== null;
  const offers = canManage && canOfferSeat(row, plan);
  const release = releaseLabel(row.seats[0]);
  // A long label cuts the name on a phone, so the button takes its own line there.
  const longLabel = offers && seated && release !== releaseLabel(undefined);
  // With a plain label and no tier control, the row keeps the one-line layout.
  const wraps = moves.length > 0 || waiting !== null || longLabel;
  const seatButton = offers ? (
    <Button
      size="sm"
      variant={seated ? "secondary" : "primary"}
      disabled={locked}
      data-seat-act={seated ? "release" : "assign"}
      onClick={seated ? onRelease : onAssign}
    >
      {busy ? "…" : seated ? release : "Assign seat"}
    </Button>
  ) : null;
  return (
    <div
      data-seat-row={row.email}
      tabIndex={-1}
      className={`flex items-center gap-3 rounded-lg border border-border bg-card/40 px-3 py-2.5 ${
        wraps ? "flex-wrap sm:flex-nowrap" : ""
      }`}
    >
      <span
        className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-lg ${
          seated ? "bg-primary/10 text-primary" : "bg-secondary text-muted-foreground"
        }`}
      >
        <Icon name={seated ? "UserCheck" : "UserPlus"} size={15} />
      </span>

      <div className="min-w-0 flex-1">
        <div className="truncate text-sm font-medium text-foreground">
          {row.displayName}
        </div>
        <div className="truncate text-[11px] text-muted-foreground">
          {row.email}
          {row.status !== "active" ? ` · ${row.status}` : ""}
        </div>
        {waiting ? (
          <div
            className={`mt-1 flex items-start gap-1 text-xs ${
              blocked ? statusAccent({ color: "amber" }).text : "text-muted-foreground"
            }`}
          >
            <Icon
              name={blocked ? "AlertTriangle" : "Clock"}
              size={12}
              aria-hidden
              className="mt-0.5 shrink-0"
            />
            <span className="min-w-0 break-words">{waiting}</span>
          </div>
        ) : null}
      </div>

      <span
        className={`shrink-0 rounded border px-1.5 py-0.5 text-[10px] ${
          seated
            ? "border-primary/40 text-primary"
            : waitsForSeat
              ? "border-warning/40 text-warning"
              : "border-border text-muted-foreground"
        }`}
        title={seated && badge === "Seated" ? row.seats.join(", ") : undefined}
      >
        {badge}
      </span>

      {moves.length > 0 || canCancel || longLabel ? (
        <div className="flex w-full shrink-0 items-center justify-end gap-2 sm:w-auto">
          {canCancel ? (
            <Button
              size="sm"
              variant="secondary"
              disabled={locked}
              data-seat-act="cancel"
              aria-label={`Cancel change for ${row.displayName}`}
              onClick={onCancelMove}
            >
              Cancel change
            </Button>
          ) : null}
          {moves.length > 0 ? (
            <div data-seat-act="move">
              <SelectButton
                label={`Change tier of ${row.displayName}`}
                prompt={busy ? "Saving…" : "Change tier"}
                value=""
                options={moves}
                onChange={onMove}
                disabled={locked}
                align="end"
                containFocus
                widthClass="w-[7.5rem]"
              />
            </div>
          ) : null}
          {seatButton}
        </div>
      ) : (
        seatButton
      )}

    </div>
  );
}

function Notice({
  icon,
  title,
  body,
  action,
  tone = "muted",
}: {
  icon: string;
  title: string;
  body: string;
  action?: React.ReactNode;
  tone?: "muted" | "warning";
}) {
  return (
    <div
      className={`flex items-start gap-3 rounded-xl border p-4 ${
        tone === "warning"
          ? "border-warning/30 bg-warning/10"
          : "border-border bg-card/40"
      }`}
    >
      <Icon
        name={icon}
        size={16}
        className={`mt-0.5 shrink-0 ${
          tone === "warning" ? "text-warning" : "text-muted-foreground"
        }`}
      />
      <div className="min-w-0 flex-1">
        <div className="text-sm font-semibold text-foreground">{title}</div>
        <p className="mt-1 text-xs text-muted-foreground">{body}</p>
        {action ? <div className="mt-3">{action}</div> : null}
      </div>
    </div>
  );
}
