// What the head of a customer page shows, and which acts its state allows.
//
// The Console decides each move (`assert_transition`). This file only decides
// which icon to draw and what its dialog says. Pure functions, and
// `lifecycle.test.ts` is the fence.

import {
  formatDay,
  formatWhen,
  lifecycleActions,
  statusHelp,
  subscriptionWords,
  TOMBSTONE_RE,
  type OrgRow,
} from "./format";
import type { IconName } from "./icons";
import { formatCr, formatInr, hasSeatPayment, type DaysLeft } from "./money";
import { attentionFlags, nextDate } from "./roster";
import type { StatusTone } from "./tone";
import { isOwing, isWalled, type OrgUsageRow } from "./usage";

export type TabKey = "overview" | "billing" | "people" | "usage" | "calls";

export const TABS: { key: TabKey; label: string }[] = [
  { key: "overview", label: "Overview" },
  { key: "billing", label: "Billing" },
  { key: "people", label: "People" },
  // The page leaves it out while the Console does not serve it.
  { key: "usage", label: "Usage" },
  { key: "calls", label: "Calls" },
];

/** A `?tab=` value from the URL. An old address (`?tab=access`) and a word that
 *  is no tab give the overview, which holds the keys now. */
export function tabFrom(raw: string | string[] | undefined): TabKey {
  const v = Array.isArray(raw) ? raw[0] : raw;
  return TABS.some((t) => t.key === v) ? (v as TabKey) : "overview";
}

type Params = Record<string, string | string[] | undefined>;

/** The address of a tab. It keeps the period, so a person who goes to People
 *  and comes back still reads the month that they chose. */
export function tabHref(slug: string, tab: TabKey, params: Params = {}): string {
  const q = new URLSearchParams(tab === "overview" ? {} : { tab });
  for (const k of ["range", "from", "to", "older"]) {
    const v = params[k];
    if (typeof v === "string" && v) q.set(k, v);
  }
  const s = q.toString();
  return `/customers/${encodeURIComponent(slug)}${s ? `?${s}` : ""}`;
}

export type HeadAct = {
  /** The target of `POST /lifecycle`, or the purge. */
  target: string;
  /** The word on the icon and on the button. */
  label: string;
  icon: IconName;
  /** What happens, in at most ten words. */
  line: string;
  /** It takes something away, so it lives in the Danger zone. */
  danger: boolean;
  /** How to go back, for an act of the Danger zone. */
  undo?: string;
  /** The person types the short ID first. */
  typed: boolean;
};

/** The words and the icon of one move, by its target and the state it leaves. */
function detail(from: string, target: string): Pick<HeadAct, "icon" | "line" | "danger" | "typed" | "undo"> {
  if (target === "suspended") {
    // 🔴 Sign-in stays, so they can pay. "Blocks sign-in" was the misread that
    // three surfaces once had. `lifecycle.py` holds the truth.
    return { icon: "suspend", line: "AI and seats stop now. Sign-in and payment stay.", undo: "Resume makes the account active.", danger: true, typed: false };
  }
  if (target === "cancelled") {
    // A cancel opens the export window. It deletes nothing.
    return { icon: "cancel", line: "They can still export. No data is deleted.", undo: "Reinstate makes the account active.", danger: true, typed: false };
  }
  if (target === "deleted") {
    return { icon: "delete", line: "Sign-in stops. Data stays until the purge.", undo: "You cannot undo it.", danger: true, typed: true };
  }
  if (from === "trial" || from === "past_due") {
    return { icon: "confirm", line: "The account is active. It records no payment.", danger: false, typed: false };
  }
  return { icon: "resume", line: "Full access comes back now.", danger: false, typed: false };
}

/** The acts on the whole account that this state allows, in order. */
export function headActs(org: { slug: string; status: string }): HeadAct[] {
  if (TOMBSTONE_RE.test(org.slug)) return [];
  if (org.status === "deleted") {
    // The one act that destroys data. The path to it goes through the export
    // window, and a tombstone never gets it.
    return [{
      target: "purge",
      label: "Purge data",
      icon: "delete",
      // What the purge does not reach yet, as the old panel said it. The
      // receipt says what the books keep.
      line: "Permanent. Chat, email, WhatsApp, meetings, My Tasks and CRM stay.",
      danger: true,
      typed: true,
    }];
  }
  return lifecycleActions(org.status).map((a) => ({ ...a, ...detail(org.status, a.target) }));
}

export type Need = { tone: StatusTone; text: string };

/**
 * What a person must do or know now, worst first. It is the one line under the
 * facts, and it is empty for a healthy customer.
 */
export function needs(org: OrgRow, now: Date, use: OrgUsageRow | null = null): Need[] {
  const out: Need[] = [];
  if (org.status === "suspended") out.push({ tone: "warn", text: statusHelp("suspended") });
  if (org.status === "cancelled") {
    const until = org.export_until ? ` until ${formatDay(org.export_until, now)}` : "";
    out.push({ tone: "warn", text: `They can sign in to export${until}. Data is kept.` });
  }
  if (org.status === "deleted") {
    return [{
      tone: "off",
      text: TOMBSTONE_RE.test(org.slug) ? "Purged. The record stays for billing." : statusHelp("deleted"),
    }];
  }
  // 🔴 The account and the subscription move apart. A paid plan under a trial
  // account is nearly always a job that somebody left half done.
  if (org.status === "trial" && org.subscription_status === "active") {
    out.push({ tone: "warn", text: "Paid, but still on trial. End the trial." });
  }
  if (org.status === "past_due" && org.subscription_status !== "past_due") {
    out.push({ tone: "danger", text: "Payment failed" });
  }
  for (const f of attentionFlags(org, now)) {
    if (f.kind === "request" && org.credit_request) {
      const { credits, by, at } = org.credit_request;
      out.push({ tone: f.tone, text: `Asked for ${credits.toLocaleString("en-IN")} credits: ${by}, ${formatWhen(at, now)}` });
      continue;
    }
    // The use of the customer says it with one more fact, below.
    if (f.kind === "owing" && use && isOwing(use)) continue;
    if (f.kind === "credits" && use && isWalled(use) && Number(use.balance) <= 0) continue;
    out.push({ tone: f.tone, text: f.label });
  }
  if (use) {
    // The balance reads the same with the limit on and off. Off, we still serve
    // them, so each call adds to what they owe.
    if (isOwing(use)) {
      out.push({ tone: "danger", text: use.aiStopsAtZero ? "Below zero, AI stopped" : "Below zero, still served" });
    }
    if (isWalled(use)) {
      out.push({ tone: "danger", text: Number(use.balance) <= 0 ? "Blocked at zero" : "Every AI call refused" });
    }
    if (use.silent) out.push({ tone: "warn", text: "No AI use lately" });
  }
  return out;
}

/** Why a figure is an estimate, in a few words, from the notes of `money.ts`. */
export function estimateWhy(notes: readonly string[]): string {
  const why = notes.map((n) =>
    /recorded vendor cost/.test(n)
      ? "No cost on some calls"
      : /no rupee amount/.test(n)
        ? "No price on some credits"
        : "No source for older credits",
  );
  return why.length ? why.join(". ") : "Not exact";
}

/** The use of a day, for the tip of the credits. */
export function perDayTip(money: { daysLeft: DaysLeft } | null): string | undefined {
  const n = money?.daysLeft.perDay;
  return n === null || n === undefined ? undefined : `Uses ${formatCr(n)} a day, over 7 days`;
}

/** The plan of a customer: what they pay a month, or the state in a word. */
export function planFact(org: OrgRow): { value: string; small: string | null; tone: "warn" | "danger" | null } {
  const sub = org.subscription_status;
  const words = org.status === "trial" && !sub ? "Trial" : subscriptionWords(sub);
  if (!org.mrr_paise) return { value: words, small: null, tone: null };
  const value = `${formatInr(org.mrr_paise / 100)} / month`;
  // The price of the plan is not money that we got. Say so, or Profit reads wrong.
  if (sub === "active") return { value, small: hasSeatPayment(org) ? null : "Not paid", tone: null };
  return { value, small: words, tone: sub === "past_due" || sub === "unpaid" ? "danger" : "warn" };
}

/** "Ends 30 Dec", "Export ends 5 Jan" or "Renews 15 Jan". */
export function dateFact(org: OrgRow, now: Date): { label: string; value: string; small: string | null } {
  const d = nextDate(org);
  // A paid period can run under a trial, and both dates matter then.
  const paid = d.iso !== org.current_period_end && org.current_period_end && org.status !== "deleted";
  return {
    label: d.label,
    value: formatDay(d.iso, now),
    small: paid ? `paid to ${formatDay(org.current_period_end, now)}` : null,
  };
}

/** How the customer pays. The Console calls an offline payment `manual`. */
export function paysBy(provider: string | null): string {
  if (!provider) return "Nothing yet";
  const known: Record<string, string> = { manual: "Bank", bank: "Bank", razorpay: "Razorpay" };
  return known[provider] ?? provider;
}

/** "Active", from `past_due` and the like. */
export function statusWords(org: { slug: string; status: string }): string {
  if (TOMBSTONE_RE.test(org.slug)) return "Purged";
  const w = org.status.replace(/_/g, " ");
  return w.charAt(0).toUpperCase() + w.slice(1);
}
