"use client";

/**
 * Settings → Billing — the customer admin's credit monitor and bill archive.
 *
 * Spec: `project-docs/specs/subscription_console.md` SC-1b · SC-4 · SC-5 ·
 * decisions D37 (the credit product) and D38 (billing documents are ours).
 *
 * This is the *customer's* billing surface: one organization, admin-gated. The
 * operator's cross-organization view is a **separate deployable app** (D35) and
 * must never become a route in here — they share tables and never routes.
 *
 * Every figure is served by the Control Plane and rendered here. Nothing on
 * this page recomputes a balance: `SUM(credit_ledger)` has exactly one
 * implementation (WS-31 §3.4), and a second one in the browser is how two
 * surfaces come to disagree about a customer's money.
 */

import { useCallback, useEffect, useState } from "react";

import Icon from "@/components/Icon";
import { useAccess } from "@/components/AccessProvider";
import { hasCapability } from "@/lib/access";
import Badge, { type BadgeTone } from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import { Select } from "@/components/ui/Input";

import Checkout from "./Checkout";
import SpendBreakdown from "./SpendBreakdown";
import {
  type CreditSummary,
  type InvoiceRow,
  balanceTone,
  headline,
  creditsToRupees,
  formatCredits,
  formatRupees,
  shownRate,
  invoiceKindLabel,
  runway,
  sortInvoices,
} from "./lib/billing";
import {
  type SeatPlan,
  type SeatsPayload,
  SEAT_COUNTS,
  isOversubscribed,
} from "./lib/seats";
import {
  type Member,
  type MembersPayload,
  type SeatActionResult,
  assignBody,
  buyMoreMessage,
  canAssign,
  interpretSeatAction,
  offeredPlans,
  readMembers,
  releaseBody,
} from "./lib/manage";
import AddCredits, { NeedHelp } from "@/components/AddCredits";
import { AppTopBar } from "@/components/AppTopBar";
import { CREDITS_CHANGED, limitOn, type CreditState } from "@/lib/creditAsk";

/** The fields of `CreditState` are absent on Metorite. */
interface BillingPayload extends CreditState {
  credits: CreditSummary;
  invoices: InvoiceRow[];
  /** Absent until CP-8/SC-4a ships checkout; the page must not assume it. */
  purchaseEnabled: boolean;
}

const TONE_CLASS = {
  ok: "text-success",
  warning: "text-warning",
  danger: "text-destructive",
} as const;

const TONE_WRAP = {
  ok: "border-border",
  warning: "border-warning/40 bg-warning/10",
  danger: "border-destructive/40 bg-destructive/10",
} as const;

const STATUS_CLASS: Record<InvoiceRow["status"], string> = {
  paid: "text-success",
  due: "text-warning",
  failed: "text-destructive",
  credit_note: "text-muted-foreground",
};

const STATUS_LABEL: Record<InvoiceRow["status"], string> = {
  paid: "Paid",
  due: "Due",
  failed: "Failed",
  credit_note: "Credit note",
};

export default function BillingPage() {
  const { access } = useAccess();
  const [data, setData] = useState<BillingPayload | null>(null);
  const [seats, setSeats] = useState<SeatsPayload | null>(null);
  const [members, setMembers] = useState<MembersPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const r = await fetch("/api/billing/summary", { cache: "no-store" });
      setError("");
      if (!r.ok) {
        const body = await r.json().catch(() => ({}));
        throw new Error(body.detail ?? `Could not load billing (${r.status})`);
      }
      setData(await r.json());
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load billing.");
    } finally {
      setLoading(false);
    }
  }, []);

  // The seats block is driven ENTIRELY by `GET /me/seats` (SC-1a) and is
  // independent of the credit summary: a seats read that fails or is
  // unconfigured simply leaves the block absent rather than erroring the whole
  // page. It ships dark like the rest of billing — the Console is deployed
  // nowhere, so this 503s and the block does not render, exactly as intended.
  const loadSeats = useCallback(async () => {
    try {
      const r = await fetch("/api/billing/seats", { cache: "no-store" });
      setSeats(r.ok ? await r.json() : null);
    } catch {
      setSeats(null);
    }
  }, []);

  // The roster (SC-2b) is driven by `GET /me/members` and, like the seats
  // block, degrades to absent rather than erroring the page: a 503 (the Console
  // is deployed nowhere) leaves `members` null and the panel does not render.
  const loadMembers = useCallback(async () => {
    try {
      const r = await fetch("/api/billing/members", { cache: "no-store" });
      setMembers(r.ok ? await r.json() : null);
    } catch {
      setMembers(null);
    }
  }, []);

  useEffect(() => {
    // Wrapped rather than called directly: the effect must not reach a
    // setState synchronously, and `load` is also used by the retry button.
    const run = async () => {
      await load();
      await loadSeats();
      await loadMembers();
    };
    void run();
    window.addEventListener(CREDITS_CHANGED, load);
    return () => window.removeEventListener(CREDITS_CHANGED, load);
  }, [load, loadSeats, loadMembers]);

  if (!access?.is_admin) {
    return (
      <div className="flex h-full items-center justify-center p-8">
        <p className="text-sm text-muted-foreground">Billing is admin-only.</p>
      </div>
    );
  }

  // The seat WRITE controls are gated on `billing:purchase` here, ON TOP of the
  // page's admin arm. ⚠️ This surface gate is a COURTESY, not a security
  // boundary: the real authorization for a seat write is Console-side
  // (`_seat_admin_for_deployment`, reached through the SC-2a transport). Hiding
  // the control keeps a non-purchaser from a button they cannot use; it does
  // not — and must not be relied on to — stop the request.
  const canManage = !!access && hasCapability(access, "billing:purchase");
  const roster = readMembers(members);

  return (
    <div className="flex h-full flex-col">
      {/* The page's title bar (owner, 2026-10-10). Its way back leads to
          Organisation, where an admin manages seats. `/settings` only
          redirects to a page that no longer exists (round 3). */}
      <AppTopBar
        back={{ href: "/settings/organization", label: "Back to Organisation" }}
        title="Billing"
        subtitle="AI credits, subscription and bills"
      />

      <div className="flex-1 overflow-y-auto p-4 sm:p-6">
        {loading ? (
          <p className="text-sm text-muted-foreground">Loading…</p>
        ) : error ? (
          <div className="flex flex-col items-start gap-3 rounded-xl border border-destructive/40 bg-destructive/10 p-4">
            <p className="text-sm text-destructive">{error}</p>
            <Button variant="secondary" size="sm" onClick={() => void load()}>
              Try again
            </Button>
          </div>
        ) : data ? (
          <div className="flex flex-col gap-6">
            <CreditPanel data={data} canBuy={canManage} />
            {Array.isArray(seats?.plans) && seats.plans.length > 0 ? (
              <SeatsPanel payload={seats} />
            ) : null}
            {roster.length > 0 ? (
              <ManagePanel
                members={roster}
                plans={Array.isArray(seats?.plans) ? seats.plans : []}
                canManage={canManage}
                onChanged={loadSeats}
              />
            ) : null}
            {/* 🔴 H-134 — between the balance and the bills, because that is
                where the question sits: the credits went somewhere, and the
                bill is what arrives afterwards. It renders nothing when both
                reads are empty or refused. */}
            <SpendBreakdown />
            <InvoiceTable rows={data.invoices} />
          </div>
        ) : null}
      </div>
    </div>
  );
}

function CreditPanel({ data, canBuy }: { data: BillingPayload; canBuy: boolean }) {
  const { credits } = data;
  const tone = balanceTone(credits);
  const left = runway(credits);
  const rate = shownRate(data.inrPerCredit);
  const limited = limitOn(data);
  const { shown, owed } = headline(credits.balanceCredits, limited);

  return (
    <section className={`rounded-xl border p-4 sm:p-5 ${TONE_WRAP[tone]}`}>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-xs text-muted-foreground">AI credit balance</p>
          <p className={`mt-1 text-2xl font-bold ${TONE_CLASS[tone]}`}>
            {formatCredits(shown)}
            {rate !== null ? (
              <span className="ml-2 text-sm font-normal text-muted-foreground">
                ≈ {formatRupees(creditsToRupees(shown, rate))}
              </span>
            ) : null}
          </p>

          {/* SC-4c: the figure that actually prompts a purchase. A balance
              alone does not. "Unknown" is printed as such rather than as a
              reassuring large number. */}
          <p className="mt-1 text-xs text-muted-foreground">
            {left.kind === "days"
              ? `About ${left.days} ${left.days === 1 ? "day" : "days"} left at your recent rate`
              : left.kind === "empty"
                ? limited
                  ? canBuy ? "Add credits to use AI again" : "Ask an admin to add credits"
                  : "Out of credits — top up to resume AI features"
                : left.reason === "no usage yet"
                  ? "No usage yet — we cannot estimate how long this will last"
                  : "More than 90 days at your recent rate"}
          </p>
          {owed > 0 ? (
            <p className="mt-1 text-xs text-muted-foreground">
              You used {formatCredits(owed)} credits more than you had. Your next top-up pays them back.
            </p>
          ) : null}
        </div>

        <div className="text-right">
          <p className="text-xs text-muted-foreground">
            Used in the last {credits.windowDays} days
          </p>
          <p className="mt-1 text-lg font-semibold text-foreground">
            {formatCredits(credits.burnThisCycle)}
          </p>
        </div>
      </div>

      {/* §3.4 — a BYOK organization is metered but not charged for tokens, and
          must never be shown a figure that reads like a bill. */}
      {credits.isByok ? (
        <p className="mt-4 rounded-lg bg-secondary p-3 text-xs text-muted-foreground">
          Your organization uses its own provider key. Usage above is shown for
          visibility and is <span className="font-medium">not billed</span>.
        </p>
      ) : null}

      <div className="mt-4 flex flex-wrap items-center gap-2">
        {/* SC-4a done-when 6 — THE flip point. `purchaseEnabled` comes from
            `GET /me/billing` (`customer_console/main.py:1438`) and flipping it
            is the OWNER's act, so the whole checkout ships dark behind this
            one conditional. The entire purchase flow lives inside `<Checkout>`
            and `<Checkout>` is mounted here and nowhere else — which is what
            `lib/checkout.test.ts`'s source fence over this file asserts, since
            "it ships dark" is exactly the kind of claim that quietly stops
            being true. */}
        {data.purchaseEnabled ? (
          <Checkout />
        ) : limited ? (
          <>
            <AddCredits state={data} canBuy={canBuy} />
            <NeedHelp contact={data.creditContact} />
          </>
        ) : (
          // Honest placeholder rather than a dead button. Self-serve checkout
          // is SC-4a and is deliberately sequenced after metering (D37.1);
          // until then top-ups are arranged with us (D19.4's manage-only
          // launch posture).
          <p className="text-xs text-muted-foreground">
            To add credits, contact us — self-serve top-up is coming.
          </p>
        )}
      </div>
    </section>
  );
}

function SeatsPanel({ payload }: { payload: SeatsPayload }) {
  // SC-1a's seats block. Every number here is the read's — `SEAT_COUNTS` pulls
  // each count off the plan by key and `isOversubscribed` returns the server's
  // flag, so nothing on this surface recomputes a seat count. `oversubscribed`
  // is surfaced as its own badge rather than hidden behind a clamped
  // `available == 0`, which is the state SC-1a names.
  return (
    <section>
      <div className="mb-3 flex items-baseline justify-between">
        <h2 className="text-sm font-semibold text-foreground">Seats</h2>
        <p className="text-xs text-muted-foreground">
          Per plan, purchased and assigned
        </p>
      </div>

      <div className="flex flex-col gap-3">
        {payload.plans.map((plan) => (
          <div
            key={plan.plan_slug}
            className="rounded-xl border border-border bg-card p-4 sm:p-5"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="font-mono text-xs text-foreground">
                {plan.plan_slug}
              </p>
              {isOversubscribed(plan) ? (
                <Badge tone="warning" icon="AlertTriangle">
                  Oversubscribed
                </Badge>
              ) : null}
            </div>

            <div className="mt-3 grid grid-cols-3 gap-3">
              {SEAT_COUNTS.map((count) => (
                <div key={count.key}>
                  <p className="text-xs text-muted-foreground">{count.label}</p>
                  <p className="mt-0.5 text-lg font-semibold text-foreground">
                    {plan[count.key]}
                  </p>
                </div>
              ))}
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}

// The membership status vocabulary → a semantic Badge tone. Membership status
// (`001_customer_console.sql`) is a different concept from a task/lane status,
// so it maps to Badge's own house tones rather than `statusAccent`'s hues (which
// own tags/lanes). Unknown statuses fall back to neutral rather than crashing.
const MEMBER_STATUS_TONE: Record<string, BadgeTone> = {
  active: "success",
  invited: "warning",
  pending: "warning",
  suspended: "destructive",
  removed: "neutral",
  cancelled: "neutral",
};

function statusTone(status: string): BadgeTone {
  return MEMBER_STATUS_TONE[status] ?? "neutral";
}

/**
 * SC-2b's manage-seats roster. The rows are `GET /me/members`'s (email · role ·
 * status), rendered verbatim; the assign/release controls drive SC-2a's Next
 * hops and, on success, refetch `GET /me/seats` so the SeatsPanel counts update.
 * NOTHING here computes a seat count — every number the customer sees is the
 * read's (`onChanged` re-runs it).
 */
function ManagePanel({
  members,
  plans,
  canManage,
  onChanged,
}: {
  members: Member[];
  plans: SeatPlan[];
  canManage: boolean;
  onChanged: () => void | Promise<void>;
}) {
  // The Core seat has no assign and no release (task 4255).
  const offered = offeredPlans(plans);
  const coreOnly = plans.length > 0 && offered.length === 0;

  return (
    <section>
      <div className="mb-3 flex items-baseline justify-between">
        <h2 className="text-sm font-semibold text-foreground">Members</h2>
        <p className="text-xs text-muted-foreground">
          {coreOnly
            ? "Membership includes the Core seat"
            : canManage
              ? "Assign or release a seat, per member"
              : "Roster only — seat changes need the billing capability"}
        </p>
      </div>

      <div className="flex flex-col gap-3">
        {members.map((member) => (
          <MemberRow
            key={member.email}
            member={member}
            plans={offered}
            canManage={canManage && offered.length > 0}
            onChanged={onChanged}
          />
        ))}
      </div>
    </section>
  );
}

function MemberRow({
  member,
  plans,
  canManage,
  onChanged,
}: {
  member: Member;
  plans: SeatPlan[];
  canManage: boolean;
  onChanged: () => void | Promise<void>;
}) {
  const [planSlug, setPlanSlug] = useState(plans[0]?.plan_slug ?? "");
  const [busy, setBusy] = useState<null | "assign" | "release">(null);
  const [feedback, setFeedback] = useState<
    { tone: "cap" | "error"; message: string } | null
  >(null);

  const selected = plans.find((p) => p.plan_slug === planSlug) ?? null;

  const act = async (
    kind: "assign" | "release",
    hop: string,
    body: Record<string, unknown>,
  ) => {
    setBusy(kind);
    setFeedback(null);
    try {
      const r = await fetch(hop, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const payload = await r.json().catch(() => null);
      const result: SeatActionResult = interpretSeatAction(r.status, payload);
      if (result.kind === "ok") {
        // The counts are the read's — refetch SC-1a rather than adjust locally.
        await onChanged();
      } else if (result.kind === "cap") {
        // The cap's `buy_more` copy, from the server's own numbers, verbatim.
        setFeedback({ tone: "cap", message: buyMoreMessage(result.buyMore) });
      } else {
        setFeedback({ tone: "error", message: result.message });
      }
    } catch {
      setFeedback({ tone: "error", message: "Could not reach billing." });
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="rounded-xl border border-border bg-card p-4 sm:p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0">
          <p className="truncate text-sm text-foreground">{member.email}</p>
          <p className="mt-0.5 text-xs text-muted-foreground">{member.role}</p>
        </div>
        <Badge tone={statusTone(member.status)}>{member.status}</Badge>
      </div>

      {canManage ? (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <div className="w-44">
            <Select
              inputSize="sm"
              value={planSlug}
              onChange={(e) => setPlanSlug(e.target.value)}
              aria-label={`Seat plan for ${member.email}`}
            >
              {plans.map((plan) => (
                <option key={plan.plan_slug} value={plan.plan_slug}>
                  {plan.plan_slug}
                </option>
              ))}
            </Select>
          </div>
          <Button
            size="sm"
            icon="UserPlus"
            loading={busy === "assign"}
            disabled={busy !== null || !selected || !canAssign(selected)}
            onClick={() =>
              void act(
                "assign",
                "/api/billing/seats/assign",
                assignBody(member.email, planSlug),
              )
            }
          >
            Assign
          </Button>
          <Button
            variant="secondary"
            size="sm"
            icon="UserMinus"
            loading={busy === "release"}
            disabled={busy !== null || !selected}
            onClick={() =>
              void act(
                "release",
                "/api/billing/seats/release",
                releaseBody(member.email, planSlug),
              )
            }
          >
            Release
          </Button>
        </div>
      ) : null}

      {feedback ? (
        <p
          className={`mt-3 rounded-lg p-3 text-xs ${
            feedback.tone === "cap"
              ? "bg-warning/10 text-warning"
              : "bg-destructive/10 text-destructive"
          }`}
        >
          {feedback.message}
        </p>
      ) : null}
    </div>
  );
}

function InvoiceTable({ rows }: { rows: InvoiceRow[] }) {
  const sorted = sortInvoices(rows);

  return (
    <section>
      <div className="mb-3 flex items-baseline justify-between">
        <h2 className="text-sm font-semibold text-foreground">Bills</h2>
        <p className="text-xs text-muted-foreground">
          Subscription and AI credits, newest first
        </p>
      </div>

      {sorted.length === 0 ? (
        <p className="rounded-xl border border-border p-4 text-sm text-muted-foreground">
          No bills yet. They appear here as soon as the first one is issued.
        </p>
      ) : (
        // Wide content scrolls inside its own container — the page body must
        // never scroll horizontally.
        <div className="overflow-x-auto rounded-xl border border-border">
          <table className="w-full min-w-[40rem] text-left text-sm">
            <thead className="border-b border-border bg-secondary">
              <tr className="text-xs text-muted-foreground">
                <th className="px-4 py-2 font-medium">Invoice</th>
                <th className="px-4 py-2 font-medium">Type</th>
                <th className="px-4 py-2 font-medium">Period</th>
                <th className="px-4 py-2 font-medium">Issued</th>
                <th className="px-4 py-2 text-right font-medium">Amount</th>
                <th className="px-4 py-2 font-medium">Status</th>
                <th className="px-4 py-2" />
              </tr>
            </thead>
            <tbody>
              {sorted.map((row) => (
                <tr key={row.id} className="border-b border-border last:border-0">
                  <td className="px-4 py-2 font-mono text-xs text-foreground">
                    {row.serial}
                  </td>
                  <td className="px-4 py-2 text-foreground">
                    {invoiceKindLabel(row.kind)}
                  </td>
                  <td className="px-4 py-2 text-muted-foreground">
                    {row.periodLabel ?? "—"}
                  </td>
                  <td className="px-4 py-2 text-muted-foreground">{row.issuedOn}</td>
                  <td className="px-4 py-2 text-right text-foreground">
                    {formatRupees(row.amountInr)}
                  </td>
                  <td className={`px-4 py-2 ${STATUS_CLASS[row.status]}`}>
                    {STATUS_LABEL[row.status]}
                  </td>
                  <td className="px-4 py-2 text-right">
                    {row.downloadUrl ? (
                      // A real navigation, not a script-driven save: the bill
                      // is served by our own route so it keeps working without
                      // a processor round-trip (D38.4).
                      <a
                        href={row.downloadUrl}
                        className="inline-flex items-center gap-1 rounded-lg border border-border px-2 py-1 text-xs text-muted-foreground tech-transition hover:bg-secondary"
                      >
                        <Icon name="Download" size={13} />
                        PDF
                      </a>
                    ) : (
                      <span className="text-xs text-muted-foreground">—</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
