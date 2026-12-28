// The rows of the Activity log: the icon, the time and the detail of an act.
// The words of an act are in `activityWords.ts`.

import { SHARED_TOKEN_WORDS, describeDetail } from "./activityWords";
import type { IconName } from "./icons";
import { todayIst } from "./range";
import { refusalTitle } from "./refusal";
import { type Target, KIND_WORDS, targetFrom, targetKey } from "./stamp";

export type ActivityRow = {
  id: string;
  actor: string;
  action: string;
  detail: Record<string, unknown>;
  created_at: string | null;
  org_slug: string | null;
  org_name: string | null;
  /** The thing that the act changed. Null on a row from before the record of it. */
  target_kind?: string | null;
  target_id?: string | null;
};

// ── The time, in India ──────────────────────────────────────────────────────

const IST = new Intl.DateTimeFormat("en-US", {
  timeZone: "Asia/Kolkata",
  day: "numeric",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
});

/** "27 Dec, 14:00". An act of another year also says the year. */
export function istTime(iso: string | null, now: Date): string {
  if (!iso) return "—";
  const at = new Date(iso);
  // Not a time that we can read? Show it as it is, and do not guess.
  if (Number.isNaN(at.getTime())) return iso;
  const part = (d: Date) => Object.fromEntries(IST.formatToParts(d).map((p) => [p.type, p.value]));
  const p = part(at);
  const year = p.year === part(now).year ? "" : ` ${p.year}`;
  return `${p.day} ${p.month}${year}, ${p.hour}:${p.minute}`;
}

// ── The icon ────────────────────────────────────────────────────────────────

const ICON: Record<string, IconName> = {
  "org.provision": "add",
  "org.rename": "edit",
  "org.purge": "delete",
  "subscription.activate_manual": "plan",
  "seat.assign": "giveSeat",
  "seat.release": "releaseSeat",
  "seat.count": "edit",
  "seat.tier_change": "edit",
  "seat.tier_schedule": "edit",
  "seat.tier_cancel": "cancel",
  "member.add": "add",
  "member.remove": "removePerson",
  "member.make_owner": "owner",
  "key.issue": "key",
  "key.revoke": "cancel",
  "provider.credential.install": "key",
  "provider.credential.revoke": "delete",
  "provider.health.check": "refresh",
  "catalog.feed_sync": "refresh",
  "catalog.capability": "add",
  "catalog.capability_removed": "delete",
  "catalog.unbind": "cancel",
  "catalog.binding": "edit",
  "catalog.profile": "edit",
  "catalog.tier_rate": "edit",
  "catalog.tier_margin": "edit",
  "catalog.credit_price": "edit",
  "operator.add": "add",
  "operator.update": "edit",
  "operator.elevate": "unlock",
  "operator.signout": "signOut",
  "operator.bootstrap": "add",
  "operator.first_super_admin": "owner",
  "operator.breakglass": "key",
  "operator.key_limited": "key",
};

/** A code that is not in the list takes the icon of its family. */
const FAMILY: [RegExp, IconName][] = [
  [/_try$/, "test"],
  [/^org\.form_/, "form"],
  [/^credits?\./, "credits"],
  [/^seat\./, "seat"],
  [/^(payments?|order|discount|subscription)\./, "money"],
  [/^(catalog|router|provider)\./, "ai"],
  [/^operator\./, "team"],
];

const LIFECYCLE: Record<string, IconName> = {
  active: "resume",
  suspended: "suspend",
  cancelled: "cancel",
  deleted: "delete",
};

export function actIcon(action: string, detail: unknown): IconName {
  if (action === "org.lifecycle") {
    const to = (detail as { to?: unknown } | null)?.to;
    return (typeof to === "string" && LIFECYCLE[to]) || "edit";
  }
  if (Object.hasOwn(ICON, action)) return ICON[action];
  return FAMILY.find(([re]) => re.test(action))?.[1] ?? "customers";
}

// ── The person and the detail ───────────────────────────────────────────────

/** The shared token. It passes each role and names nobody, so a person must
 *  see that row at once. */
export const SHARED_TOKEN = "breakglass";

export const actorWords = (actor: string): string => (actor === SHARED_TOKEN ? SHARED_TOKEN_WORDS : actor);

/** The red line above the log, or null for no line.
 *
 *  🔴 Only a person who signed in by name sees it. A box with no named sign-in
 *  uses the shared key for each call, so there the line would always be on and
 *  would name the reader's own work. The Console counts at most one use of a
 *  route in a minute. */
export function emergencyKeyWarning(named: boolean, uses: number | null): string | null {
  if (!named || !uses) return null;
  return `The emergency key was used ${uses} ${uses === 1 ? "time" : "times"} in the last 7 days.`;
}

const INSTANT = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}.*(Z|[+-]\d{2}:?\d{2})$/;

/** The detail of a row, in words. A refusal is the row that a person came to
 *  find, so it reads as a sentence and is never cut. Each time in a detail is
 *  also in IST. */
export function detailWords(action: string, detail: unknown, now: Date): string {
  if (action === "refused") return refusalTitle(detail);
  if (!detail || typeof detail !== "object" || Array.isArray(detail)) return describeDetail(detail);
  return describeDetail(
    Object.fromEntries(
      Object.entries(detail).map(([k, v]) => [k, typeof v === "string" && INSTANT.test(v) ? istTime(v, now) : v]),
    ),
  );
}

// ── The filters ─────────────────────────────────────────────────────────────

/** The people of the person filter: our staff, the shared token, and each name
 *  that the loaded rows hold. A customer can also write a row, and the staff
 *  list does not hold that name. */
export function actorChoices(staff: string[], rows: Pick<ActivityRow, "actor">[], now: string): string[] {
  const names = new Set([...staff, ...rows.map((r) => r.actor), ...(now ? [now] : [])]);
  names.delete(SHARED_TOKEN);
  return [...[...names].sort((a, b) => a.localeCompare(b)), SHARED_TOKEN];
}

/** The targets of the target filter: the ones that the loaded rows hold, and
 *  the chosen one. A stamp opens the log on one target, and its rows can be
 *  gone after another filter. */
export function targetChoices(
  rows: Pick<ActivityRow, "target_kind" | "target_id" | "org_name">[],
  now: string,
): { value: string; label: string }[] {
  const found = new Map<string, string>();
  const add = (t: Target, org: string | null) => found.set(targetKey(t), `${KIND_WORDS[t.kind]}: ${targetWords(t, org)}`);
  const chosen = targetFrom(now);
  if (chosen?.id) add(chosen as Target, null);
  for (const r of rows) {
    const t = targetFrom(`${r.target_kind}:${r.target_id ?? ""}`);
    if (t?.id) add(t as Target, r.org_name);
  }
  return [...found].map(([value, label]) => ({ value, label })).sort((a, b) => a.label.localeCompare(b.label));
}

/** A customer has a long id, so its name stands there when a row holds it. */
const targetWords = (t: Target, org: string | null): string =>
  t.kind === "org" ? (org ?? t.id.slice(0, 8)) : t.kind === "credit_price" ? "all" : t.id;

// ── The dates ───────────────────────────────────────────────────────────────

export const WHEN = { "": "Any time", today: "Today", "7d": "Last 7 days", "30d": "Last 30 days", custom: "Dates" } as const;
export type When = { key: keyof typeof WHEN; from: string; to: string };

const nextDay = (iso: string, days: number): string =>
  new Date(Date.parse(`${iso}T00:00:00Z`) + days * 86_400_000).toISOString().slice(0, 10);

/** The start of an India day. A half-typed year, such as 0002, is no day. */
const starts = (day: string): string => (/^20\d{2}-\d{2}-\d{2}$/.test(day) ? `${day}T00:00:00+05:30` : "");

/** The window that the Console takes: from the start of the first India day to
 *  the start of the day AFTER the last one, because `until` is not included. */
export function whenWindow(w: When, now: Date): { since: string; until: string } {
  if (w.key === "") return { since: "", until: "" };
  if (w.key === "custom") {
    return { since: starts(w.from), until: starts(w.to) && starts(nextDay(w.to, 1)) };
  }
  const back = { today: 0, "7d": 6, "30d": 29 }[w.key];
  return { since: starts(nextDay(todayIst(now), -back)), until: "" };
}

/** One end of the dates moved. The other end follows, so the first day is
 *  never after the last one and a wrong pair never reads as "No acts". */
export function moveDate(w: When, end: "from" | "to", day: string): When {
  const next = { ...w, [end]: day };
  if (starts(next.from) && starts(next.to) && next.from > next.to) return { ...next, from: day, to: day };
  return next;
}

export type Filters = { actor: string; action: string; org: string; target: string; when: When };

/** The query of one page. ⚠️ The Console matches each filter exactly, and it
 *  answers an unknown name with no rows, not with an error. */
export function activityQuery(f: Filters, cursor: string | null, now: Date): string {
  const target = targetFrom(f.target);
  const { since, until } = whenWindow(f.when, now);
  const q = new URLSearchParams();
  const set = (name: string, value: string | null | undefined) => value && q.set(name, value);
  set("actor", f.actor);
  set("action", f.action);
  set("org_slug", f.org);
  set("target_kind", target?.kind);
  set("target_id", target?.id);
  set("since", since);
  set("until", until);
  set("cursor", cursor);
  const s = q.toString();
  return s ? `/api/operator/activity?${s}` : "/api/operator/activity";
}
