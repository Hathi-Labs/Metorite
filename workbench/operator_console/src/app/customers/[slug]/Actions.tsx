"use client";

import { Fragment, useEffect, useRef, useState } from "react";
import { formatInr, type Price } from "@/lib/money";
import {
  canActivate,
  isSeated,
  seatControl,
  lifecycleActions,
  formatPaise,
  memberTally,
  TOMBSTONE_RE,
  liveKeys,
  formatDate,
  type CatalogPlan,
  type MemberRow,
  type KeyRow,
  type SeatRow,
} from "@/lib/format";
import {
  isSoleOwner,
  ownerCandidates,
  refusedBy,
  removeLabel,
  removePrompt,
  type MemberRemoveMode,
} from "@/lib/memberRemove";
import {
  isSplitAnswer,
  makeOwnerPrompt,
  makeOwnerSummary,
  rowOffersMakeOwner,
} from "@/lib/makeOwner";
import { renameBlocked } from "@/lib/orgRename";
import { brand, productName } from "@/lib/brand";
import { firstPlan, seatAnswer, seatPlans, type SeatAnswer } from "@/lib/seatAssign";
import {
  afterRead,
  brandTiers,
  changeFor,
  controlAfterWrite,
  emailReleaseWords,
  countPlans,
  isTiered,
  planText,
  readSeatPicture,
  seatRequest,
  seatText,
  seatWords,
  tierMember,
  STALE,
  tierOptions,
  waitingLine,
  type SeatAct,
  type SeatPicture,
  type SeatPlane,
  type SeatTier,
  type CountPlan,
} from "@/lib/seatTiers";
import { ChangeTier, SeatCounts, WaitingLine } from "./SeatTiers";

// The management ACTIONS for one customer. Every action POSTs to a server-side
// `/api/operator/*` BFF route that holds the operator token; NOTHING here holds
// a credential. The Console is the authority on every refusal (the seat cap
// 409, the double-grant 409, an illegal lifecycle transition 409) — this UI
// relays whatever it answers rather than pre-judging it.

export type Result = { ok: boolean; text: string; status?: number } | null;

export async function post(path: string, body: unknown): Promise<Result> {
  // ⚠️ This helper must not THROW. Every caller sets a busy flag before the
  // await and clears it after — a rejected fetch used to skip the clear and
  // leave the button on "…ing…" forever, with no message. A network drop is
  // an answer like any other: ok false, and the operator reads why.
  try {
    const res = await fetch(path, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(body),
    });
    const text = await res.text();
    return { ok: res.ok, text, status: res.status };
  } catch {
    return {
      ok: false,
      text: "no answer — the network dropped before the Console replied. Nothing was changed for certain; reload and check before retrying.",
    };
  }
}

/** A read of the seats that takes longer counts as a failed read. */
const READ_LIMIT_MS = 15_000;

/** Read the seats of the organization again, or null when no good answer came. */
export async function readSeats(slug: string): Promise<SeatPicture | null> {
  try {
    const res = await fetch(
      `/api/operator/seats/summary?org_slug=${encodeURIComponent(slug)}`,
      // The tab is locked while it reads, so a read that hangs must end.
      { cache: "no-store", signal: AbortSignal.timeout(READ_LIMIT_MS) },
    );
    return res.ok ? readSeatPicture(await res.json(), Date.now()) : null;
  } catch {
    return null;
  }
}

// A refusal is relayed VERBATIM (the Console is the authority); the framing
// line just tells the operator whose voice the raw text is in. `who` is for
// the member remove and delete only, where the gateway can refuse too.
export function ResultLine({
  result,
  who = "The Console",
}: {
  result: Result;
  who?: string;
}) {
  if (!result) return null;
  if (result.ok) return <div className="result ok">✓ Done</div>;
  return (
    <div className="result err">
      {who} refused:
      {"\n"}
      {result.text}
    </div>
  );
}

// WS-50 slice 3: the management acts, split by the customer page's tabs. One
// section per tab, so each act sits beside the figures it changes: the paid
// plan and the credits beside the money, the seats beside the people, and
// access, keys and the purge together at the end.

/** "Billing & credits": start the paid plan, add credits. */
export function BillingActions({
  slug,
  status,
  subscriptionStatus,
  plans,
  price,
}: {
  slug: string;
  status: string;
  subscriptionStatus: string | null;
  plans: CatalogPlan[];
  /** The saved credit price, for the rupee value of a grant. */
  price: Price | null;
}) {
  return (
    <div className="row">
      {canActivate(subscriptionStatus) && (
        <StartPaidPlanPanel slug={slug} plans={plans} status={status} />
      )}
      <CreditsPanel slug={slug} price={price} />
    </div>
  );
}

/**
 * "People & seats": who is seated, how many seats they hold.
 *
 * With more than one seat tier (PLN-5b), a seat write reads the seats again and
 * keeps the page. So this component holds the seats of the newest good read,
 * and the counts and the rows below always come from one read. With one tier, a
 * write reloads the page, as before.
 */
export function PeopleActions({
  slug,
  plans,
  members,
  membersError,
  seats = [],
  picture = null,
}: {
  slug: string;
  plans: CatalogPlan[];
  /** The customer's roster with seat state (LS-9). Empty = none arrived. */
  members: MemberRow[];
  /** Why the roster is empty, or null when it arrived. */
  membersError: string | null;
  /** Purchased and assigned seats per plan, from the org row. */
  seats?: SeatRow[];
  /** The seats, the roster and the tiers of one summary read, or null. */
  picture?: SeatPicture | null;
}) {
  // Null for good with one tier. An org that drops to one tier while the page is
  // open keeps the plane, so its rows and the last result stay.
  const [live, setLive] = useState<SeatPlane | null>(
    picture && isTiered(picture.tiers) ? { picture, stale: false } : null,
  );
  // The one write that runs on this tab: the email of a row, or the name of a
  // form. While it is set, no control of the tab starts another one.
  const [busy, setBusy] = useState("");
  // The same lock, for a press that comes before the page drew again.
  const lock = useRef(false);
  /** Run one write. False means that another one runs, and `work` did not start.
   *  So only the write that took the lock can clear it. */
  const run: RunWrite = async (who, work) => {
    if (lock.current) return false;
    lock.current = true;
    setBusy(who);
    try {
      await work();
    } finally {
      lock.current = false;
      setBusy("");
    }
    return true;
  };
  const tiers = brandTiers(live?.picture.tiers ?? [], brand().key, productName());
  const grid = live?.picture.seats ?? seats;

  async function refresh() {
    const read = await readSeats(slug);
    setLive((now) => (now ? afterRead(now, read) : now));
    return read;
  }

  return (
    <>
      <SeatCounts seats={grid} tiers={tiers} />
      {/* The roster comes before the forms. An operator should see who is
          unseated and click, rather than type an address (launch_surface.md §7). */}
      <MembersPanel
        slug={slug}
        plans={plans}
        members={live?.picture.members ?? members}
        membersError={membersError}
        tiers={tiers}
        live={live}
        busy={busy}
        run={run}
        refresh={refresh}
      />
      <div className="row">
        <SeatCountPanel
          slug={slug}
          plans={countPlans(plans, picture?.offers ?? [], tiers, productName())}
          seats={grid}
          writing={busy}
          run={run}
        />
        <SeatsPanel
          slug={slug}
          plans={plans}
          seats={grid}
          tiers={tiers}
          members={live?.picture.members ?? members}
          refresh={live ? refresh : null}
          writing={busy}
          run={run}
        />
      </div>
    </>
  );
}

/** Take the lock of the tab, do one write, and free it. False when it is taken. */
type RunWrite = (who: string, work: () => Promise<void>) => Promise<boolean>;

/** "Access & keys": the name, account state, API keys, and the purge. */
export function AccessActions({
  slug,
  name,
  status,
  keys,
  keysError,
}: {
  slug: string;
  /** The organization's name on the Console (`organization.name`). */
  name: string;
  status: string;
  /** The org's `cc_live_` keys, metadata only (CP-11 s1). */
  keys: KeyRow[];
  /** Why the key list is empty, or null when it arrived. */
  keysError: string | null;
}) {
  return (
    <>
      {/* A deleted org's tenant plane is gone or about to go, so there is
          nothing left to rename. */}
      {status !== "deleted" && <RenamePanel slug={slug} name={name} />}
      <LifecyclePanel slug={slug} status={status} />
      <KeysPanel slug={slug} keys={keys} keysError={keysError} />
      {status === "deleted" && !TOMBSTONE_RE.test(slug) && <DangerPanel slug={slug} />}
    </>
  );
}

/**
 * The customer's members, with seat state and both controls (LS-9 · §7).
 *
 * The gap this closes: the console could already assign and release a seat, but
 * only for an address an operator had typed — so "who in this org has no seat"
 * was a question we could not answer for a customer who asked it. The roster
 * and its seat state come from `GET /billing/summary`, i.e. from the SAME pair
 * of store reads the customer's own Organisation surface uses, so the two
 * cannot disagree.
 *
 * ⚠️ **Inviting a member stays customer-side on Metorite, deliberately.** We
 * are not adding a door that creates people inside a Metorite customer's
 * directory with no customer in the loop. **Aroh is the exception (task
 * 6348, Ishaan, 2026-12-15):** there "Assign seat" on the Core plan also
 * makes the person an active member of the app, because an Aroh company is
 * set up by the operator and a seat with no membership let nobody in.
 *
 * **Removing a member is an operator act (owner request, 2026-10-15).** Each
 * row offers "Remove" ("Revoke invite" for an invited person) and "Delete
 * permanently". Both go to `/api/operator/members/remove`, which takes access
 * away on the tenant plane first and then updates the registry. A removed row
 * keeps only "Delete permanently". The delete arms only when the operator
 * types the address, the same protocol as the purge's typed slug. On the row
 * of the only active owner, both confirm steps also need a new billing owner.
 *
 * **Make owner is an Aroh operator act (task 6438).** Each active or invited
 * row that is not an owner offers "Make owner". A confirm names the person
 * and the org. `/api/operator/members/make-owner` writes the Console, then
 * the app, and the line under the table names both results. The act adds an
 * owner and demotes nobody. The row reads `owner` at once, with no reload,
 * so the line stays on the screen.
 *
 * **Seat tiers (PLN-5b, `seat_plans.md` §5).** With more than one tier, a row
 * names its tier and any change that waits, and "Change tier" opens a step of
 * its own that says when each move applies. `lib/seatTiers.ts` holds the rules
 * and the words. `live` is null with one tier, and the panel then looks and
 * acts as it did before.
 */
function MembersPanel({
  slug,
  plans,
  members,
  membersError,
  tiers,
  live,
  busy,
  run,
  refresh,
}: {
  slug: string;
  plans: CatalogPlan[];
  members: MemberRow[];
  membersError: string | null;
  tiers: SeatTier[];
  /** The newest seats when the org had more than one tier, else null. */
  live: SeatPlane | null;
  /** The write that runs on the tab: the email of a row, or a form. */
  busy: string;
  run: RunWrite;
  /** Read the seats again. It never throws, and a failed read keeps the rows. */
  refresh: () => Promise<unknown>;
}) {
  const [result, setResult] = useState<Result>(null);
  // What the last seat write said, and the row whose tier step is open.
  const [said, setSaid] = useState<SeatAnswer | null>(null);
  const [moving, setMoving] = useState<{ email: string; tier: string } | null>(null);
  // Where the focus goes next: a row whose write or step just ended, or the tier
  // step that just opened. A new object asks once.
  const [aim, setAim] = useState<{ email: string; step?: boolean } | null>(null);
  const list = useRef<HTMLTableSectionElement | null>(null);
  // Each control is off while the write runs, so the browser drops the focus to
  // the page. Give it back to the row, unless the operator moved it.
  useEffect(() => {
    if (aim?.step) {
      list.current?.querySelectorAll<HTMLElement>("[data-seat-step]")[0]?.focus();
      return;
    }
    if (!aim || (document.activeElement && document.activeElement !== document.body)) return;
    const row = [...(list.current?.querySelectorAll<HTMLElement>("[data-seat-row]") ?? [])].find(
      (el) => el.dataset.seatRow === aim.email,
    );
    if (!row) return;
    const controls = [...row.querySelectorAll<HTMLButtonElement>("[data-seat-act]")];
    const at = controlAfterWrite(
      controls.map((el) => ({ act: el.dataset.seatAct, disabled: el.disabled })),
    );
    (controls[at] ?? row).focus({ preventScroll: true });
  }, [aim]);
  // The one sellable plan under D49; read from the catalog rather than
  // hardcoded, so this follows the catalog if a second plan ever returns.
  const plan = plans[0]?.slug ?? "core";
  const counts = memberTally(members.map((m) => tierMember(m, tiers)));
  // The one row whose remove or delete waits for a confirmation.
  const [confirming, setConfirming] = useState<{
    email: string;
    mode: MemberRemoveMode;
  } | null>(null);
  const [typed, setTyped] = useState("");
  // The new billing owner, when the person removed is the only active owner.
  const [newOwner, setNewOwner] = useState("");
  // The one row whose "Make owner" waits for a confirmation (task 6438).
  const [owning, setOwning] = useState<string | null>(null);
  // The rows made owner on this screen, and the line that names both results.
  const [madeOwner, setMadeOwner] = useState<string[]>([]);
  const [ownerLine, setOwnerLine] = useState<string | null>(null);
  // The rows that a failed press left split: the Console wrote, the app did
  // not. Their button stays until a press succeeds (review P1).
  const [splitOwner, setSplitOwner] = useState<string[]>([]);
  const brandKey = brand().key;

  function act(email: string, path: string) {
    return run(email, async () => {
      clearLines();
      const r = await post(path, { org_slug: slug, plan_slug: plan, email });
      setResult(r);
      if (r?.ok) reload();
    });
  }

  /** One seat write of a tiered org: post, say what came back, read again. */
  async function seatAct(m: MemberRow, act: SeatAct) {
    const before = changeFor(m, live?.picture.changes ?? []);
    const { path, body } = seatRequest(act, slug, m, tiers, plan);
    const ran = await run(m.email, async () => {
      clearLines();
      setMoving(null);
      setSaid(seatWords(act, m, await post(path, body), tiers, before));
      // Also after a refusal: a write that failed is when an old row misleads.
      await refresh();
    });
    if (ran) setAim({ email: m.email });
  }

  // The names of the two writes that a confirm step starts. A step says that it
  // works only for its own write, and never for a seat write of the same row.
  const removing = (email: string) => `remove ${email}`;
  const owningWrite = (email: string) => `make owner ${email}`;

  function clearLines() {
    setResult(null);
    setOwnerLine(null);
    setSaid(null);
  }

  function askMove(email: string) {
    clearLines();
    setConfirming(null);
    setOwning(null);
    setMoving({ email, tier: "" });
    setAim({ email, step: true });
  }

  function removeMember(email: string, mode: MemberRemoveMode) {
    return run(removing(email), async () => {
      clearLines();
      const r = await post("/api/operator/members/remove", {
        org_slug: slug,
        email,
        mode,
        confirm: email,
        ...(newOwner ? { new_owner_email: newOwner } : {}),
      });
      setResult(r);
      setConfirming(null);
      setTyped("");
      setNewOwner("");
      if (r?.ok) reload();
    });
  }

  function ask(email: string, mode: MemberRemoveMode) {
    clearLines();
    setMoving(null);
    setOwning(null);
    setTyped("");
    setNewOwner("");
    setConfirming({ email, mode });
  }

  function askOwner(email: string) {
    clearLines();
    setMoving(null);
    setConfirming(null);
    setOwning(email);
  }

  function makeOwner(email: string) {
    return run(owningWrite(email), async () => {
      clearLines();
      const r = await post("/api/operator/members/make-owner", {
        org_slug: slug,
        email,
        confirm: email,
      });
      setOwning(null);
      if (r?.ok) {
        // No reload: a reload would drop the line that names both results.
        setMadeOwner((done) => [...done, email]);
        setSplitOwner((split) => split.filter((e) => e !== email));
        setOwnerLine(makeOwnerSummary(email, r.text));
      } else {
        setResult(r);
        if (r !== null && isSplitAnswer(r.text)) {
          setSplitOwner((split) => (split.includes(email) ? split : [...split, email]));
        }
      }
    });
  }

  return (
    <form className="panel" onSubmit={(e) => e.preventDefault()}>
      <h2 style={{ marginTop: 0 }}>Members &amp; seats</h2>
      {membersError ? (
        <p className="muted">
          <strong>Roster unavailable.</strong> {membersError} Seat assignment by
          email still works below.
        </p>
      ) : members.length === 0 ? (
        <p className="muted">This organization has no members yet.</p>
      ) : (
        <>
          <p className="muted">
            {counts.seated} of {counts.total} people seated ·{" "}
            {counts.unassigned} unassigned. Releasing a seat leaves the person on
            the roster so they can be reassigned.
          </p>
          <div className="tablewrap">
            {/* ⚠️ A wide table must scroll INSIDE its own box. Without this the
            table widens the document and the whole page scrolls
            sideways, which moves the nav and every other panel with
            it. Measured at 390px on 2026-09-20. */}
            <table>
              <tbody ref={list}>
                {members.map((m) => {
                  const holds = tierMember(m, tiers);
                  const seated = isSeated(holds);
                  const seat = seatControl(holds);
                  const working = [m.email, removing(m.email), owningWrite(m.email)].includes(busy);
                  const label = removeLabel(m.status);
                  const open = confirming?.email === m.email ? confirming : null;
                  const role = madeOwner.includes(m.email) ? "owner" : m.role;
                  const canOwn = rowOffersMakeOwner(m, brandKey, madeOwner, splitOwner);
                  const state = seatText(m, tiers);
                  const change = live ? changeFor(m, live.picture.changes) : null;
                  const moves = live
                    ? tierOptions(m, tiers, change, live.picture.seats)
                    : [];
                  return (
                    <Fragment key={m.email}>
                      <tr data-seat-row={m.email} tabIndex={-1}>
                        <td>
                          {m.email}
                          {m.status !== "active" ? ` (${m.status})` : ""}
                        </td>
                        <td>{role}</td>
                        <td>
                          <strong>{state.main}</strong>
                          {state.more ? ` · ${state.more}` : ""}
                          {live && change && (
                            <>
                              <WaitingLine
                                text={waitingLine(change, tiers, live.picture.readAt)}
                                blocked={change.blocked === true}
                              />
                              <button
                                type="button"
                                className="linklike"
                                data-seat-act="cancel"
                                title="Drop the change that waits. The person keeps the present tier."
                                disabled={busy !== ""}
                                onClick={() => seatAct(m, { kind: "cancel" })}
                              >
                                Cancel change
                              </button>
                            </>
                          )}
                        </td>
                        <td>
                          {/* Buttons keep their words on one line, and each
                              group wraps as a whole (round 3). The seat
                              button is full size and the remove pair is
                              `.linklike`, so they are two groups: one row of
                              mixed sizes is what `actionrow.test.ts` refuses. */}
                          <div className="rowactions">
                            {seat !== null && (
                              <button
                                type="button"
                                className={seated ? "secondary" : undefined}
                                data-seat-act={seat}
                                title={
                                  working
                                    ? "Working on this person now."
                                    : seated
                                      ? "Take this person's seat back. They " +
                                        "keep their account and lose the paid plan."
                                      : "Give this person a seat from the " +
                                        "purchased pool."
                                }
                                disabled={busy !== ""}
                                onClick={() =>
                                  live
                                    ? seatAct(m, { kind: seat })
                                    : act(
                                        m.email,
                                        seated
                                          ? "/api/operator/seats/release"
                                          : "/api/operator/seats",
                                      )
                                }
                              >
                                {working
                                  ? "…"
                                  : seated
                                    ? "Release"
                                    : "Assign seat"}
                              </button>
                            )}
                            {moves.length > 0 && (
                              <button
                                type="button"
                                className="secondary"
                                data-seat-act="move"
                                title={
                                  "Move this person to another seat tier. " +
                                  "The next step says when it applies."
                                }
                                disabled={busy !== ""}
                                onClick={() => askMove(m.email)}
                              >
                                Change tier
                              </button>
                            )}
                          </div>
                        </td>
                        <td>
                          {/* `nowrap`: the pair stays on one line (round 4). */}
                          <div className="rowactions nowrap">
                            {canOwn && (
                              <button
                                type="button"
                                className="linklike"
                                title={
                                  "Make this person an owner of the company, " +
                                  "in the Console and in the app. The owners " +
                                  "it has now stay owners."
                                }
                                disabled={busy !== "" || open !== null || owning !== null}
                                onClick={() => askOwner(m.email)}
                              >
                                Make owner
                              </button>
                            )}
                            {label !== null && (
                              <button
                                type="button"
                                className="linklike"
                                title={
                                  m.status === "invited"
                                    ? "Cancel this invitation. The person " +
                                      "cannot accept it after this."
                                    : "Take this person's access away at " +
                                      "once. Their work stays."
                                }
                                disabled={busy !== "" || open !== null || owning !== null}
                                onClick={() => ask(m.email, "remove")}
                              >
                                {label}
                              </button>
                            )}
                            <button
                              type="button"
                              className="linklike danger"
                              title={
                                "Remove this person and delete their own " +
                                "data. This cannot be undone."
                              }
                              disabled={busy !== "" || open !== null || owning !== null}
                              onClick={() => ask(m.email, "purge")}
                            >
                              Delete permanently
                            </button>
                          </div>
                        </td>
                      </tr>
                      {moving?.email === m.email && moves.length > 0 && (
                        <tr className="confirmrow">
                          <td colSpan={5}>
                            <ChangeTier
                              email={m.email}
                              present={state.main}
                              replaces={change !== null}
                              options={moves}
                              picked={moving.tier}
                              busy={busy !== ""}
                              onPick={(tier) => setMoving({ email: m.email, tier })}
                              onConfirm={(tier) => seatAct(m, { kind: "move", tier })}
                              onCancel={() => {
                                setMoving(null);
                                setAim({ email: m.email });
                              }}
                            />
                          </td>
                        </tr>
                      )}
                      {owning === m.email && canOwn && (
                        <tr className="confirmrow">
                          <td colSpan={5}>
                            <ConfirmMakeOwner
                              prompt={makeOwnerPrompt(m.email, slug)}
                              busy={busy !== ""}
                              running={busy === owningWrite(m.email)}
                              onConfirm={() => makeOwner(m.email)}
                              onCancel={() => setOwning(null)}
                            />
                          </td>
                        </tr>
                      )}
                      {open && (
                        // The confirm step gets a row of its own under the
                        // person, so its warning has the full width to wrap
                        // in (round 3, the cut-off text at 390px).
                        <tr className="confirmrow">
                          <td colSpan={5}>
                            <ConfirmRemove
                              email={m.email}
                              mode={open.mode}
                              label={label ?? "Remove"}
                              prompt={removePrompt(m.status, m.email, slug)}
                              typed={typed}
                              setTyped={setTyped}
                              candidates={
                                isSoleOwner(members, m.email)
                                  ? ownerCandidates(members, m.email)
                                  : null
                              }
                              newOwner={newOwner}
                              setNewOwner={setNewOwner}
                              busy={busy !== ""}
                              running={busy === removing(m.email)}
                              onConfirm={() => removeMember(m.email, open.mode)}
                              onCancel={() => setConfirming(null)}
                            />
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        </>
      )}
      {ownerLine !== null && <div className="result ok">✓ {ownerLine}</div>}
      {live && (
        // The two regions are always there. A screen reader does not say a
        // region that comes with its text.
        <>
          <div role="status">
            {said?.ok && <div className="result ok">✓ {said.text}</div>}
            {live.stale && (
              <div className="banner">
                {STALE}{" "}
                <button
                  type="button"
                  className="linklike"
                  title="Read the seats of this organization again."
                  disabled={busy !== ""}
                  onClick={() => run("read", async () => void (await refresh()))}
                >
                  Try again
                </button>
              </div>
            )}
          </div>
          <div role="alert">
            {said && !said.ok && <div className="result err">{said.text}</div>}
          </div>
        </>
      )}
      {/* `refusedBy` reads the BFF's mark: the tenant plane, the operator
          console itself, or else the Console. A seat answer carries no mark,
          so it keeps "The Console refused". */}
      <ResultLine
        result={result}
        who={result ? refusedBy(result.text) : undefined}
      />
    </form>
  );
}

/**
 * The confirmation for one row's "Make owner" (task 6438). It asks once and
 * names the person and the org. Nothing needs typing, because the act adds
 * a role and takes nothing away.
 */
function ConfirmMakeOwner({
  prompt,
  busy,
  running,
  onConfirm,
  onCancel,
}: {
  prompt: string;
  /** A write runs somewhere on the tab. */
  busy: boolean;
  /** The write of THIS step runs. */
  running: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  return (
    <div className="confirmblock">
      <div className="field-hint">{prompt}</div>
      <div className="rowactions">
        <button type="button" disabled={busy} onClick={onConfirm}>
          {running ? "…" : "Make owner now"}
        </button>
        <button type="button" className="secondary" disabled={busy} onClick={onCancel}>
          Cancel
        </button>
      </div>
    </div>
  );
}

/**
 * The confirmation for one row's remove or delete. A remove asks once. A
 * delete arms only when the operator types the address, because it destroys
 * the person's data and nothing brings it back. The BFF and the gateway door
 * check the same address again.
 *
 * **The only active owner** (owner decision, 2026-10-15: "the acting admin
 * inherits"). `candidates` is non-null for that row. The operator must pick
 * the new billing owner from the other active members before the button
 * arms. With nobody to pick, the block says why and offers only Cancel. The
 * BFF checks the same rule on the registry roster before any write.
 */
function ConfirmRemove({
  email,
  mode,
  label,
  prompt,
  typed,
  setTyped,
  candidates,
  newOwner,
  setNewOwner,
  busy,
  running,
  onConfirm,
  onCancel,
}: {
  email: string;
  mode: MemberRemoveMode;
  label: string;
  /** The remove or revoke question, which names the person (`removePrompt`). */
  prompt: string;
  typed: string;
  setTyped: (v: string) => void;
  /** Who may take over billing, or null when this is not the only owner. */
  candidates: string[] | null;
  newOwner: string;
  setNewOwner: (v: string) => void;
  /** A write runs somewhere on the tab. */
  busy: boolean;
  /** The write of THIS step runs. */
  running: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  const cancel = (
    <button type="button" className="linklike" disabled={busy} onClick={onCancel}>
      Cancel
    </button>
  );
  if (candidates !== null && candidates.length === 0) {
    return (
      <div className="confirmblock">
        <div className="field-hint warn">
          {email} is the only active owner, and no other active member can
          take over billing. Activate or invite another member first.
        </div>
        <div className="rowactions">{cancel}</div>
      </div>
    );
  }
  const ownerPicked = candidates === null || newOwner !== "";
  const typedOk = mode === "remove" || typed === email;
  return (
    <div className="confirmblock">
      {mode === "remove" && <div className="field-hint">{prompt}</div>}
      {candidates !== null && (
        <>
          <label htmlFor={`new-owner-${email}`}>New billing owner</label>
          <select
            id={`new-owner-${email}`}
            required
            value={newOwner}
            onChange={(e) => setNewOwner(e.target.value)}
          >
            <option value="">Choose an active member…</option>
            {candidates.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
          <div className="field-hint">
            {email} is the only active owner. The person you choose becomes
            the billing owner.
          </div>
        </>
      )}
      {mode === "purge" && (
        <>
          <div className="field-hint">
            This deletes {email} and their own data. There is no undo. Type the
            address to arm the button.
          </div>
          <input
            value={typed}
            placeholder={email}
            aria-label={`Type ${email} to confirm`}
            onChange={(e) => setTyped(e.target.value)}
          />
        </>
      )}
      <div className="rowactions">
        <button
          type="button"
          className="danger"
          disabled={busy || !ownerPicked || !typedOk}
          title={
            !ownerPicked
              ? "Choose the new billing owner first."
              : !typedOk
                ? "Type the exact address above to unlock this."
                : mode === "purge"
                  ? "Delete this person permanently."
                  : undefined
          }
          onClick={onConfirm}
        >
          {running
            ? mode === "purge"
              ? "Deleting…"
              : "…"
            : mode === "purge"
              ? "Delete for good"
              : `${label} now`}
        </button>
        {cancel}
      </div>
    </div>
  );
}

// The Plan picker, or — when the catalog did not arrive — a line saying so
// instead of an empty dropdown. The BANNER above carries the reason; this says
// only that the control is unusable, so the two cannot contradict each other.
function PlanPicker({
  plans,
  value,
  onChange,
  showPrice = false,
  label = (p: CatalogPlan) => p.name,
}: {
  plans: CatalogPlan[];
  value: string;
  onChange: (v: string) => void;
  /** The name of each option. The seat form names the Core plan after the
   *  product (task 6348). */
  label?: (p: CatalogPlan) => string;
  // Only the ACTIVATE form prices the ladder. Assigning a seat spends capacity
  // that is already bought, so quoting a monthly price there would read as a
  // charge this action does not make.
  showPrice?: boolean;
}) {
  if (plans.length === 0) {
    return (
      <div className="field-hint">
        No plans loaded — see “Plans unavailable” above.
      </div>
    );
  }
  return (
    <select value={value} onChange={(e) => onChange(e.target.value)}>
      {plans.map((p) => (
        <option key={p.slug} value={p.slug}>
          {label(p)}
          {showPrice ? ` (${formatPaise(p.price_paise)}/seat/month)` : ""}
        </option>
      ))}
    </select>
  );
}

function reload() {
  // Re-read the server-rendered numbers after a successful write.
  window.location.reload();
}

/**
 * Start the paid plan — WS-50 slice 3. It replaced "Activate subscription".
 *
 * 🔴 **One act, not two.** Recording the payment used to leave the account
 * marked "trial", and a second button with almost the same name ("Activate
 * account") ended the trial. Operators did the first and not the second. Now,
 * when the account is on trial, a successful start also ends the trial.
 */
function StartPaidPlanPanel({
  slug,
  plans,
  status,
}: {
  slug: string;
  plans: CatalogPlan[];
  status: string;
}) {
  const [plan, setPlan] = useState(plans[0]?.slug ?? "");
  const [seats, setSeats] = useState("5");
  const [credits, setCredits] = useState("");
  const [reference, setReference] = useState("");
  const [result, setResult] = useState<Result>(null);
  const [busy, setBusy] = useState(false);
  // Set once the plan has started, so a second press cannot send a second
  // start (the Console would answer 409 already_active).
  const [started, setStarted] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    const body: Record<string, unknown> = {
      org_slug: slug,
      plan_slug: plan,
      seats: Number(seats),
    };
    if (credits.trim()) body.credits = credits.trim();
    if (reference.trim()) body.reference = reference.trim();
    const r = await post("/api/operator/activate", body);
    if (r?.ok) setStarted(true);
    if (r?.ok && status === "trial") {
      // The second half of the same act: end the trial on the account.
      const life = await post("/api/operator/lifecycle", {
        org_slug: slug,
        target: "active",
        reason: "paid plan started",
      });
      if (!life?.ok) {
        // Ending the trial needs an ADMIN, and starting a plan needs only an
        // editor, so an editor can stop half way. Say who can finish it.
        setResult({
          ok: false,
          text:
            "The paid plan started, but the account is still marked trial. " +
            "Ending the trial needs an admin: ask one to press End the trial " +
            "on the Access & keys tab. Reload to see the plan.\n" + (life?.text ?? ""),
        });
        setBusy(false);
        return;
      }
    }
    setResult(r);
    setBusy(false);
    if (r?.ok) reload();
  }

  return (
    <form className="panel" onSubmit={submit}>
      <h2 style={{ marginTop: 0 }}>Start paid plan</h2>
      <p className="muted">
        The customer has paid you, for example by bank transfer. Record the
        payment and their seats here.{status === "trial" ? " This also ends the trial." : ""}
      </p>
      <label>Plan</label>
      <PlanPicker plans={plans} value={plan} onChange={setPlan} showPrice />
      <label>Seats</label>
      <input
        type="number"
        min={1}
        value={seats}
        onChange={(e) => setSeats(e.target.value)}
      />
      <div className="field-hint">How many people they are paying for.</div>
      <label>AI credits to include (optional)</label>
      <input
        value={credits}
        placeholder="e.g. 250"
        onChange={(e) => setCredits(e.target.value)}
      />
      <label>Payment reference (optional)</label>
      <input
        value={reference}
        placeholder="bank ref / invoice no."
        onChange={(e) => setReference(e.target.value)}
      />
      <button
        type="submit"
        title={
          !plan
            ? "Choose a plan first."
            : "Record the payment, set the seats and end the trial."
        }
        disabled={busy || !plan || started}
      >
        {busy ? "Starting…" : started ? "Started" : "Start paid plan"}
      </button>
      <ResultLine result={result} />
    </form>
  );
}

/**
 * Set how many seats the organization holds (owner request, 2026-09-26).
 *
 * The Seats panel below assigns a seat to a PERSON. Until this panel, nothing
 * changed the COUNT except "Activate subscription", which records a payment.
 * The Console writes the difference as a signed grant, refuses a count below
 * the seats in use, and requires a reason for the audit trail.
 */
function SeatCountPanel({
  slug,
  plans,
  seats,
  writing,
  run,
}: {
  slug: string;
  /** The catalog, and each seat tier that it does not sell yet. */
  plans: CountPlan[];
  seats: SeatRow[];
  /** The one write that runs on this tab, or "". */
  writing: string;
  run: RunWrite;
}) {
  const [plan, setPlan] = useState(plans[0]?.slug ?? "core");
  const picked = plans.find((p) => p.slug === plan);
  const line = seats.find((s) => s.plan_slug === plan);
  const [count, setCount] = useState(line ? String(line.purchased) : "");
  const [reason, setReason] = useState("");
  const [result, setResult] = useState<Result>(null);
  const busy = writing !== "";

  const n = Number(count);
  const valid = count.trim() !== "" && Number.isInteger(n) && n >= 0;
  const belowInUse = valid && line !== undefined && n < line.assigned;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    await run("seat count", async () => {
      setResult(null);
      const r = await post("/api/operator/seats/count", {
        org_slug: slug,
        plan_slug: plan,
        seats: n,
        reason: reason.trim(),
      });
      setResult(r);
      if (r?.ok) reload();
    });
  }

  return (
    <form className="panel" onSubmit={submit}>
      <h2 style={{ marginTop: 0 }}>Seat count</h2>
      <p className="muted">
        Set how many seats this organization holds. No payment is recorded,
        so the reason is kept in the audit log. The count cannot go below
        the seats in use.
      </p>
      <label>Plan</label>
      {plans.length === 0 ? (
        <div className="field-hint">No plans loaded — see “Plans unavailable” above.</div>
      ) : (
        <select
          value={plan}
          onChange={(e) => {
            const p = e.target.value;
            setPlan(p);
            const l = seats.find((s) => s.plan_slug === p);
            setCount(l ? String(l.purchased) : "");
          }}
        >
          {plans.map((p) => (
            <option key={p.slug} value={p.slug}>
              {p.label}
            </option>
          ))}
        </select>
      )}
      {picked?.offSale && (
        <p className="field-hint">
          This tier is not on sale yet. The count gives the seats, for example for a
          pilot. It records no payment.
        </p>
      )}
      <p className="muted small">
        {line
          ? `Now: ${line.purchased} seats, ${line.assigned} in use.`
          : "Now: no seats on this plan."}
      </p>
      <label>Seats</label>
      <input
        inputMode="numeric"
        value={count}
        placeholder="e.g. 10"
        onChange={(e) => setCount(e.target.value)}
      />
      <label>Reason</label>
      <input
        value={reason}
        placeholder="e.g. pilot extended to 10 people"
        onChange={(e) => setReason(e.target.value)}
      />
      <p className="muted small">Needs an admin.</p>
      <button
        type="submit"
        title={
          !valid
            ? "Type a whole number of seats."
            : belowInUse
              ? `${line?.assigned} seats are in use. Release a seat first.`
              : reason.trim().length < 3
                ? "Say why the count changes. It goes in the audit log."
                : "Set the seat count. The change is logged, never edited."
        }
        disabled={busy || !valid || belowInUse || reason.trim().length < 3}
      >
        {writing === "seat count" ? "Saving…" : "Set seat count"}
      </button>
      <ResultLine result={result} />
    </form>
  );
}

/**
 * "Seat a person by email" (task 6348). The Plan list holds only the plans
 * this org holds seats on, and the Core plan reads as the product. With one
 * plan, the form names it and shows no select. On the Aroh brand the route
 * also makes the person a member of the app (`api/operator/seats/route.ts`).
 * Every answer becomes one sentence (`seatAnswer`), so a refusal is never
 * silent and a success says what changed.
 */
function SeatsPanel({
  slug,
  plans,
  seats,
  tiers,
  members,
  refresh,
  writing,
  run,
}: {
  slug: string;
  plans: CatalogPlan[];
  seats: SeatRow[];
  /** The seat tiers of the org. They name the plans when there is more than one. */
  tiers: SeatTier[];
  /** The roster, to say which seat a person holds. */
  members: MemberRow[];
  /** Read the seats of a tiered org again. Null with one tier: the page reloads. */
  refresh: (() => Promise<SeatPicture | null>) | null;
  /** The one write that runs on this tab, or "". */
  writing: string;
  run: RunWrite;
}) {
  const offered = seatPlans(plans, seats);
  const [plan, setPlan] = useState(firstPlan(offered));
  const [email, setEmail] = useState("");
  const [answer, setAnswer] = useState<SeatAnswer | null>(null);
  const busy = writing !== "";
  const product = productName();

  function act(path: string) {
    return run("seat by email", async () => {
      setAnswer(null);
      const typed = email.trim();
      const r = await post(path, { org_slug: slug, plan_slug: plan, email: typed });
      const release = path.endsWith("/release");
      const picked = offered.find((p) => p.slug === plan);
      const name = picked ? planText(picked, tiers, product) : plan;
      const released = (m: MemberRow | null) =>
        emailReleaseWords(typed, { slug: plan, name }, r, m, tiers);
      // The answer shows before the read, which can be slow or fail.
      if (r !== null) {
        if (release) setAnswer(released(null));
        // `post` answered for a dropped network, with its own sentence.
        else if (r.status === undefined) setAnswer({ ok: false, text: r.text });
        else setAnswer(seatAnswer(typed, r.status, r.text));
      }
      // Also after a refusal, as a row does. The rows and the counts above follow.
      const now = refresh ? await refresh() : null;
      if (r === null || !release) return;
      // The roster now says which seat the person holds.
      const person = (now?.members ?? members).find(
        (m) => m.email.toLowerCase() === typed.toLowerCase(),
      );
      if (person) setAnswer(released(person));
    });
  }

  return (
    <form className="panel" onSubmit={(e) => e.preventDefault()}>
      <h2 style={{ marginTop: 0 }}>Seat a person by email</h2>
      <p className="muted">
        For a member who is not in the list above. Assign a seat so they can
        sign in, or release it to free the seat. The customer&apos;s own admin
        can also do this in the app.
      </p>
      {offered.length === 1 ? (
        <p className="muted" data-testid="seat-plan">
          Plan: <strong>{planText(offered[0], tiers, product)}</strong>
        </p>
      ) : (
        <>
          <label>Plan</label>
          <PlanPicker
            plans={offered}
            value={plan}
            onChange={setPlan}
            label={(p) => planText(p, tiers, product)}
          />
        </>
      )}
      <label>Person&apos;s email</label>
      <input
        type="email"
        value={email}
        placeholder="person@customer.com"
        onChange={(e) => setEmail(e.target.value)}
      />
      <div style={{ display: "flex", gap: 8 }}>
        <button
          type="button"
          title={
            !email
              ? "Type the person's email address first."
              : "Give this person one of the purchased seats."
          }
          disabled={busy || !email}
          onClick={() => act("/api/operator/seats")}
        >
          {writing === "seat by email" ? "Working…" : "Assign seat"}
        </button>
        <button
          type="button"
          className="secondary"
          title={
            !email
              ? "Type the person's email address first."
              : "Return this person's seat to the pool. Their account stays."
          }
          disabled={busy || !email}
          onClick={() => act("/api/operator/seats/release")}
        >
          Release seat
        </button>
      </div>
      {answer && (
        <div className={answer.ok ? "result ok" : "result err"} role={answer.ok ? "status" : "alert"}>
          {answer.ok ? "✓ " : ""}
          {answer.text}
          {answer.ok && !refresh && (
            <>
              {" "}
              {/* No reload on its own: the sentence may carry a warning, and
                  a reload would erase it before the operator reads it. */}
              <button type="button" className="linklike" disabled={busy} onClick={reload}>
                Reload the counts
              </button>
            </>
          )}
        </div>
      )}
    </form>
  );
}

function CreditsPanel({ slug, price }: { slug: string; price: Price | null }) {
  const [credits, setCredits] = useState("");
  const [reason, setReason] = useState("grant");
  const [ref, setRef] = useState("");
  // WS-50 slice 3: what the customer paid, so the lot records it. Without it
  // the console can only guess what those credits earned.
  const [paid, setPaid] = useState("");
  const n = Number(credits);
  const worth = price && Number.isFinite(n) && n > 0 ? n * price.inrPerCredit : null;
  const paidValid =
    reason !== "manual" ||
    paid.trim() === "" ||
    (/^\d+(\.\d{1,2})?$/.test(paid.trim()) && Number.isFinite(n) && n > 0);
  const [result, setResult] = useState<Result>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    const body: Record<string, unknown> = {
      org_slug: slug,
      credits: credits.trim(),
      reason,
    };
    if (ref.trim()) body.ref = ref.trim();
    if (reason === "manual" && paid.trim()) body.price_paid_inr = paid.trim();
    const r = await post("/api/operator/credits", body);
    setResult(r);
    setBusy(false);
    if (r?.ok) reload();
  }

  return (
    <form className="panel" onSubmit={submit}>
      <h2 style={{ marginTop: 0 }}>Add AI credits</h2>
      <p className="muted">
        Top up the balance the customer&apos;s AI calls spend. Every addition
        is logged. A correction is another entry, never an edit.
      </p>
      <label>Credits to add</label>
      <input
        value={credits}
        placeholder="e.g. 100"
        onChange={(e) => setCredits(e.target.value)}
      />
      <div className="field-hint">
        {worth !== null
          ? `Worth ${formatInr(worth)} at the current price of ${formatInr(price!.inrPerCredit)} a credit.`
          : price
            ? "Type a number of credits to see what they are worth."
            : "No credit price is saved, so their rupee value is unknown."}
      </div>
      <label>Is this paid or free?</label>
      <select value={reason} onChange={(e) => setReason(e.target.value)}>
        <option value="grant">Free: included with their plan, or a goodwill top-up</option>
        <option value="manual">Paid: they paid us (bank transfer or offline)</option>
        <option value="adjustment">Correction: fixing an earlier mistake</option>
      </select>
      <div className="field-hint">
        {reason === "grant"
          ? "Free credits earn nothing. Their AI cost shows as Given away on the Money page."
          : reason === "manual"
            ? "Paid credits count toward We charged when the customer uses them."
            : "A correction adds or removes credits. Credits it adds count as free, so they earn nothing."}
      </div>
      {reason === "manual" && (
        <>
          <label>Amount they paid (₹)</label>
          <input
            inputMode="decimal"
            value={paid}
            placeholder={worth !== null ? `e.g. ${Math.round(worth)}` : "e.g. 5000"}
            onChange={(e) => setPaid(e.target.value)}
          />
          <div className="field-hint">
            Recorded on the credits, so the Money page shows what they really
            earned. Leave it empty only if you do not know.
          </div>
        </>
      )}
      <label>
        {reason === "manual"
          ? "Payment reference (required)"
          : "Reference (optional)"}
      </label>
      <input
        value={ref}
        placeholder={reason === "manual" ? "UTR / bank reference" : "invoice / note"}
        onChange={(e) => setRef(e.target.value)}
      />
      {/* ⚠️ The reference is the dedupe key: the Console refuses the same
          (reason, reference) twice, naming the first row. A manual payment
          WITHOUT a reference cannot be verified later, so the form will not
          send one. */}
      {reason === "manual" && (
        <p className="muted small">
          The Console refuses a reference it has already credited, so the
          same transfer cannot be entered twice. Check the credit ledger
          above if unsure. A correction is an{" "}
          <i>adjustment</i> citing the same reference.
        </p>
      )}
      {/* 📌 **This said "need an elevated admin session" until 2026-09-22,
          and by then no such session existed.** D72 turned elevation
          enforcement off four days earlier, and the Elevate control came off
          the surface with it. The sentence sent the reader hunting for a
          button that was gone, to satisfy a rule that was not running.

          What `check_credit_amount` actually enforces is RANK, and only
          rank: above the threshold an editor is refused and an admin is not.
          That half never depended on a window. */}
      <p className="muted small">
        Grants above 15,000 credits need an admin. An editor is refused.
      </p>
      <button
        type="submit"
        title={
          !credits.trim()
            ? "Type how many credits to add."
            : !paidValid
              ? "Type the amount they paid in rupees, with at most two decimals, for a positive number of credits."
            : reason === "manual" && !ref.trim()
              ? "A manual payment needs its bank reference. It is what stops " +
                "the same transfer being credited twice."
              : "Add these credits to the balance. Additions are logged, and " +
                "a correction is another entry rather than an edit."
        }
        disabled={
          busy || !credits.trim() || (reason === "manual" && !ref.trim()) || !paidValid
        }
      >
        {busy ? "Adding…" : "Add credits"}
      </button>
      <ResultLine result={result} />
    </form>
  );
}

/**
 * Rename the organization — CP-8 "Rename an organization" (2026-10-27).
 *
 * One rename changes the display name on both planes: the tenant plane
 * first, then the Console. The slug never changes. The gateway is the one
 * judge of the name, so a name it refuses comes back here as its 422, named
 * as the tenant plane's refusal. If the Console half fails after the tenant
 * half, the result line says so and says whether a retry is safe.
 */
function RenamePanel({ slug, name }: { slug: string; name: string }) {
  const [typed, setTyped] = useState(name);
  const [result, setResult] = useState<Result>(null);
  const [busy, setBusy] = useState(false);
  const blocked = renameBlocked(typed, name);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (blocked !== null) return;
    setBusy(true);
    const r = await post("/api/operator/orgs/rename", {
      org_slug: slug,
      name: typed,
    });
    setResult(r);
    setBusy(false);
    if (r?.ok) reload();
  }

  return (
    <form className="panel" onSubmit={submit}>
      <h2 style={{ marginTop: 0 }}>Organization name</h2>
      <p className="muted">
        The name the customer and our staff see. The change shows in the
        customer&apos;s app and in this console. The short ID{" "}
        <strong>{slug}</strong> does not change.
      </p>
      <label>Name</label>
      <input value={typed} onChange={(e) => setTyped(e.target.value)} />
      <p className="muted small">Needs an editor.</p>
      <button
        type="submit"
        title={blocked ?? "Rename the organization on both planes."}
        disabled={busy || blocked !== null}
      >
        {busy ? "Renaming…" : "Rename"}
      </button>
      <ResultLine result={result} who={result ? refusedBy(result.text) : undefined} />
    </form>
  );
}

function LifecyclePanel({ slug, status }: { slug: string; status: string }) {
  const [reason, setReason] = useState("");
  const [result, setResult] = useState<Result>(null);
  const [busy, setBusy] = useState(false);
  const actions = lifecycleActions(status);

  // The two offboarding edges get their own confirm copy — each states what
  // the move does and does NOT do, because "cancel" destroying data is the
  // misread the export window exists to prevent.
  const CONFIRMS: Record<string, string> = {
    suspended:
      `Suspend ${slug}?\n\nSign-in KEEPS working so they can pay. AI and ` +
      `seat changes are locked until you resume them. Their data is ` +
      `untouched.`,
    cancelled:
      `Cancel ${slug}?\n\nThis opens their export window: sign-in keeps ` +
      `working so they can export, features are locked, and NO data is ` +
      `deleted. You can reinstate them at any time inside the window.`,
    deleted:
      `Mark ${slug} deleted?\n\nThis ends the export window and refuses ` +
      `every sign-in. Their data still exists until you run the purge — ` +
      `which becomes available after this step and is IRREVERSIBLE.`,
  };

  async function move(target: string) {
    if (CONFIRMS[target] && !window.confirm(CONFIRMS[target])) {
      return;
    }
    setBusy(true);
    const r = await post("/api/operator/lifecycle", {
      org_slug: slug,
      target,
      reason: reason.trim() || undefined,
    });
    setResult(r);
    setBusy(false);
    if (r?.ok) reload();
  }

  return (
    <form className="panel" onSubmit={(e) => e.preventDefault()}>
      <h2 style={{ marginTop: 0 }}>Account access</h2>
      <p className="muted">
        Whether this customer can use {productName()}. Suspending (for example, for
        non-payment) locks AI and seat changes, and sign-in keeps working so
        they can still pay. Their data is kept either way, and resuming
        restores access at once.
      </p>
      <label>Reason (optional, kept in the log)</label>
      <input
        value={reason}
        placeholder="e.g. invoice 42 unpaid"
        onChange={(e) => setReason(e.target.value)}
      />
      {actions.length === 0 && (
        <p className="muted">No change available from this state.</p>
      )}
      <div style={{ display: "flex", gap: 8 }}>
        {actions.map((a) => (
          <button
            key={a.target}
            type="button"
            className={
              ["suspended", "cancelled", "deleted"].includes(a.target)
                ? "danger"
                : undefined
            }
            disabled={busy}
            onClick={() => move(a.target)}
          >
            {a.label}
          </button>
        ))}
      </div>
      <ResultLine result={result} />
    </form>
  );
}

/**
 * The purge — the one control in this console that destroys data. (CP-2g)
 *
 * Rendered ONLY in the `deleted` state, which the lifecycle graph makes
 * reachable only through `cancelled` (the export window) — so by the time
 * this panel exists, the doctrine's steps have all been walked — and NEVER
 * for a tombstone row (a purged org stays listed at `status=deleted`; the
 * Console door also refuses tombstones server-side). The typed slug is
 * carried to the server as `confirm` and re-checked at every layer (BFF,
 * gateway door, Console door): the confirmation is a protocol, not a UI
 * nicety.
 *
 * The receipt is RENDERED, not collapsed to "✓ Done" — the deleted/scrubbed/
 * kept counts are the operator's only record of what happened, and the two
 * silent-no-op failure modes review round 1 found (wrong box, case-mismatched
 * slug) are visible only in that receipt.
 */
function DangerPanel({ slug }: { slug: string }) {
  const [typed, setTyped] = useState("");
  const [result, setResult] = useState<Result>(null);
  const [receipt, setReceipt] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function run(acceptAbsent: boolean) {
    setBusy(true);
    const r = await post("/api/operator/purge", {
      org_slug: slug,
      confirm: typed,
      ...(acceptAbsent ? { accept_absent: true } : {}),
    });
    setBusy(false);
    if (r?.ok) {
      setResult(null);
      try {
        setReceipt(JSON.stringify(JSON.parse(r.text), null, 2));
      } catch {
        setReceipt(r.text);
      }
      return;
    }
    // The wrong-box / already-purged fork: the server refuses to finish the
    // registry half until a human decides which case this is.
    if (!acceptAbsent && r && r.text.includes('"needs_accept_absent"')) {
      if (
        window.confirm(
          `The tenant plane reports NO organization "${slug}".\n\n` +
            `If a previous purge already destroyed it, OK finishes the ` +
            `registry half.\n\nIf you are not CERTAIN of that, Cancel and ` +
            `check which deployment this organization lives on first — ` +
            `continuing would erase the record of where its data is.`,
        )
      ) {
        await run(true);
        return;
      }
    }
    setResult(r);
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (typed !== slug) return;
    if (
      !window.confirm(
        `Purge ${slug} permanently?\n\nThis destroys the customer's ` +
          `organization data: memberships and people, projects and tasks, ` +
          `roles, settings and integrations — and strips their people from ` +
          `the registry. Billing history is kept. There is NO undo and NO ` +
          `backup restore for this.\n\nNot yet covered (apps that predate ` +
          `per-organization scoping): chat, email, WhatsApp, meetings, My Tasks ` +
          `and CRM data.`,
      )
    ) {
      return;
    }
    await run(false);
  }

  if (receipt !== null) {
    return (
      <div className="panel">
        <h2 style={{ marginTop: 0 }}>Purged</h2>
        <p className="muted">
          Keep this receipt — it is the record of what was destroyed, what was
          scrubbed and what the books kept. <strong>{slug}</strong> is free
          for reuse.
        </p>
        <pre style={{ whiteSpace: "pre-wrap", fontSize: 12 }}>{receipt}</pre>
      </div>
    );
  }

  return (
    <form className="panel" onSubmit={submit}>
      <h2 style={{ marginTop: 0 }}>Purge data permanently</h2>
      <p className="muted">
        The export window is over and sign-in is refused. This last step
        destroys the customer&apos;s organization data and frees{" "}
        <strong>{slug}</strong> for reuse. Billing history is kept.
      </p>
      <label>Type the organization slug to arm the button</label>
      <input
        value={typed}
        placeholder={slug}
        onChange={(e) => setTyped(e.target.value)}
      />
      <button
        type="submit"
        className="danger"
        title={
          typed !== slug
            ? "Type the customer's exact short ID above to unlock this."
            : "Destroy this customer's personal data and live secrets. " +
              "This cannot be undone."
        }
        disabled={busy || typed !== slug}
      >
        {busy ? "Purging…" : "Purge data permanently"}
      </button>
      <ResultLine result={result} />
    </form>
  );
}

/**
 * The customer's API keys to OUR AI Router — CP-11 slice 1.
 *
 * ⚠️ **These are the customer's `cc_live_` keys, not our provider secrets.**
 * `customer_console.md` §6B.2 tabulates the pair. A leak here costs one
 * organization's AI spend; a leak of the other costs our whole vendor bill.
 *
 * ⚠️ **THE TOKEN IS SHOWN EXACTLY ONCE, AND THAT SHAPES THIS COMPONENT.**
 * The Console stores only a hash, so the mint response is the only moment the
 * secret exists anywhere. Two consequences, both deliberate:
 *
 *  1. **Minting does NOT call `reload()`.** Every other panel here reloads on
 *     success. Doing that here would destroy the only copy of the key while the
 *     operator was still reading it. The reload is deferred behind an explicit
 *     "I have saved it" acknowledgement instead.
 *  2. **The warning sits beside the secret**, not in a tooltip or a heading the
 *     operator has already scrolled past. The spec is explicit that it must be
 *     visible at the moment the token is.
 */
function KeysPanel({
  slug,
  keys,
  keysError,
}: {
  slug: string;
  keys: KeyRow[];
  keysError: string | null;
}) {
  const [label, setLabel] = useState("");
  const [minted, setMinted] = useState<{ prefix: string; token: string } | null>(
    null,
  );
  const [result, setResult] = useState<Result>(null);
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState<string | null>(null);

  async function mint(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setResult(null);
    const body: Record<string, unknown> = { org_slug: slug };
    if (label.trim()) body.label = label.trim();
    const r = await post("/api/operator/keys", body);
    setBusy(false);
    if (!r?.ok) {
      // Relayed verbatim — a missing elevation window arrives here as the
      // Console's own 403, and the operator needs to read WHY, not a paraphrase.
      setResult(r);
      return;
    }
    try {
      const parsed = JSON.parse(r.text) as { prefix?: string; token?: string };
      if (!parsed.token || !parsed.prefix) throw new Error("no token");
      setMinted({ prefix: parsed.prefix, token: parsed.token });
      setLabel("");
    } catch {
      // ⚠️ The key EXISTS on the Console even though we cannot show it. Say so:
      // treating this as a plain failure would invite a second mint and leave a
      // live credential nobody knows about.
      setResult({
        ok: false,
        text:
          "The key was created, but this console could not read the token out " +
          "of the response. It is NOT recoverable. Revoke the newest key below " +
          "and mint again.",
      });
    }
  }

  async function revoke(prefix: string) {
    setBusy(true);
    const r = await post("/api/operator/keys/revoke", {
      org_slug: slug,
      prefix,
    });
    setResult(r);
    setBusy(false);
    setConfirming(null);
    if (r?.ok) reload();
  }

  const live = liveKeys(keys);

  return (
    <div className="panel">
      <h2 style={{ marginTop: 0 }}>API keys</h2>
      <p className="muted">
        The keys this customer&apos;s deployment presents to our AI Router. Each
        one identifies the organization and draws on its credit balance.
      </p>

      {minted && (
        <div className="banner danger">
          <strong>Copy this key now. It is shown once and never again.</strong>
          <p>
            We store only a hash, so nobody — including us — can look it up
            later. If it is lost, revoke it and mint another.
          </p>
          <pre className="token">{minted.token}</pre>
          <button
            type="button"
            onClick={() => {
              setMinted(null);
              reload();
            }}
          >
            I have saved it
          </button>
        </div>
      )}

      {!minted && (
        <form onSubmit={mint}>
          <label>Label (optional)</label>
          <input
            value={label}
            placeholder="e.g. production box"
            onChange={(e) => setLabel(e.target.value)}
          />
          <button type="submit" disabled={busy}>
            {busy ? "Minting…" : "Mint a new key"}
          </button>
        </form>
      )}

      {keysError ? (
        <p className="muted">{keysError}</p>
      ) : live.length === 0 ? (
        <p className="muted">No live keys. This customer cannot use AI.</p>
      ) : (
        <div className="tablewrap">
          {/* ⚠️ A wide table must scroll INSIDE its own box. Without this the
            table widens the document and the whole page scrolls
            sideways, which moves the nav and every other panel with
            it. Measured at 390px on 2026-09-20. */}
          <table>
            <thead>
              <tr>
                <th>Prefix</th>
                <th>Label</th>
                <th>Created</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {live.map((k) => (
                <tr key={k.prefix}>
                  <td>
                    <code>{k.prefix}…</code>
                  </td>
                  <td>{k.label ?? "—"}</td>
                  <td>{formatDate(k.created_at)}</td>
                  <td>
                    {confirming === k.prefix ? (
                      <>
                        <button
                          type="button"
                          className="danger"
                          disabled={busy}
                          onClick={() => revoke(k.prefix)}
                        >
                          Revoke for good
                        </button>{" "}
                        <button
                          type="button"
                          className="linklike"
                          onClick={() => setConfirming(null)}
                        >
                          Cancel
                        </button>
                      </>
                    ) : (
                      <button
                        type="button"
                        className="linklike"
                        onClick={() => setConfirming(k.prefix)}
                      >
                        Revoke
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {keys.length > live.length && (
        <p className="muted">
          {keys.length - live.length} revoked key
          {keys.length - live.length === 1 ? "" : "s"} not shown. A revoked key
          stays in the record and can never be restored.
        </p>
      )}

      <ResultLine result={result} />
    </div>
  );
}
