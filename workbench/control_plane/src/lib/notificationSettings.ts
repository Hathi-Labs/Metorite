/**
 * How the product may reach a member first (WS-59 WN-3, `proactive_reach.md`
 * §20.4): the one read and the one save of Settings → Notifications.
 *
 * The gateway owns each rule: the groups, the limits and the defaults. This
 * file names them for the page, and sends only the key that changes. The chat
 * tools `reach_get_preferences` and `reach_set_preferences` use the same
 * routes, and a write from the chat drops `SETTINGS_PATH` from the read cache
 * (`assistantWrites.ts`), so an open page reads again.
 *
 * `useNotificationSettingsEnabled` is the gate of the account menu row. It
 * fails closed: `REACH_SETTINGS_ORGS` without the org answers
 * `available: false`, and a fault gives no row.
 *
 * Fence (R7): `notificationSettings.test.ts`.
 */

import { invalidate, put } from "@/lib/dataCache";
import { useCachedResource } from "@/lib/useCachedResource";

/** The routes. Each path is the key of the read cache too. */
export const SETTINGS_PATH = "/api/me/reach/settings";
export const LINK_PATH = "/api/me/whatsapp-link";

/** The groups of `gateway/reach/settings.py`, in its order. */
export const GROUPS = [
  { id: "email", label: "Email", hint: "Mail that needs your reply, important mail, and promises that are due" },
  { id: "tasks", label: "Tasks", hint: "Due, late, unblocked and mentioned work" },
  { id: "calendar", label: "Calendar", hint: "The next block, overlaps and an overbooked day" },
  { id: "approvals", label: "Approvals and decisions", hint: "Things that wait for your yes" },
  { id: "agents", label: "Assistants", hint: "Questions from an assistant or an agent" },
  { id: "crm", label: "CRM", hint: "Follow-ups, deals and leads" },
  { id: "knowledge", label: "Knowledge", hint: "Shared documents and pages to review" },
  { id: "connections", label: "Connections", hint: "For admins: a connection that needs repair" },
] as const;

export type GroupId = (typeof GROUPS)[number]["id"];
export type Channel = "whatsapp" | "app" | "both" | "none";
/** The most interruptions a day that a member may choose. */
export const MAX_LIMIT = 6;

export interface Quiet {
  from: string;
  to: string;
}

export interface NotificationSettings {
  available: true;
  whatsapp: { linked: boolean; nudges: boolean };
  /** WhatsApp messages go to this member, and the app can send each of them (WN-11). */
  app_ready?: boolean;
  /** What the member chose. Null means the default. */
  chosen: { cap: number | null; quiet: Quiet | null; brief_at: string | null };
  effective: {
    channels: Record<GroupId, Channel>;
    cap: number;
    quiet: Quiet;
    brief: boolean;
    brief_at: string;
    hide: boolean;
  };
}

export type SettingsRead = NotificationSettings | { available: false };

/** One change. Null gives back the default. */
export interface SettingsPatch {
  channels?: Partial<Record<GroupId, Channel>>;
  cap?: number | null;
  quiet?: Quiet | null;
  brief?: boolean;
  brief_at?: string | null;
  hide?: boolean;
}

/** The body of the route, or null for a shape that is not ours. */
export function asSettings(body: unknown): SettingsRead | null {
  if (!body || typeof body !== "object") return null;
  const b = body as Partial<NotificationSettings>;
  if ((b.available as boolean | undefined) === false) return { available: false };
  if (b.available !== true || !b.whatsapp || !b.chosen || !b.effective?.channels || !b.effective.quiet) return null;
  return b as NotificationSettings;
}

/** The channel after one of the two switches of a row moves. */
export function withSwitch(now: Channel, side: "whatsapp" | "app", on: boolean): Channel {
  const wa = side === "whatsapp" ? on : now === "whatsapp" || now === "both";
  const app = side === "app" ? on : now === "app" || now === "both";
  if (wa && app) return "both";
  return wa ? "whatsapp" : app ? "app" : "none";
}

/** The groups that stay on WhatsApp after a yes to the offer of WN-11 (owner, 2026-12-31). */
const URGENT: readonly GroupId[] = ["approvals", "agents"];

/** True when a group goes to WhatsApp now. */
function onWhatsApp(s: NotificationSettings, id: GroupId): boolean {
  const now = s.effective.channels[id];
  return now === "whatsapp" || now === "both";
}

/** The urgent groups that go to WhatsApp now, so a yes keeps them there. */
export function urgentOnWhatsApp(s: NotificationSettings): GroupId[] {
  return URGENT.filter((id) => onWhatsApp(s, id));
}

/**
 * What a yes to "urgent items only" saves: `channels`, and no other key. It moves
 * only a group that goes to WhatsApp now. A group that the member took off
 * WhatsApp stays as it is, or the yes would bring its items into the brief.
 */
export function urgentOnlyPatch(s: NotificationSettings): SettingsPatch {
  const channels: Partial<Record<GroupId, Channel>> = {};
  for (const { id } of GROUPS) {
    const next = URGENT.includes(id) ? "both" : "app";
    if (onWhatsApp(s, id) && s.effective.channels[id] !== next) channels[id] = next;
  }
  return { channels };
}

/**
 * True when the offer makes sense: WhatsApp messages go to the member, the app
 * can send each of them, and WhatsApp carries an urgent group and another group.
 * The phone is the question of `UrgentOnlyOffer`.
 */
export function urgentOnlyIsDue(s: NotificationSettings): boolean {
  if (!s.whatsapp.nudges || s.app_ready !== true) return false;
  return urgentOnWhatsApp(s).length > 0 && GROUPS.some((g) => !URGENT.includes(g.id) && onWhatsApp(s, g.id));
}

/** Where this browser keeps the "No" of one account. Several accounts share a browser. */
export function urgentRestKey(email: string): string {
  return `metorite:urgent-only-dismissed-at:${email.trim().toLowerCase()}`;
}

/** True when `from` and `to` are two different times. The route refuses the rest. */
export function quietOk(q: Quiet): boolean {
  return q.from !== "" && q.to !== "" && q.from !== q.to;
}

/** Read the settings. A fault throws, so the cache keeps the last answer. */
export async function fetchSettings(): Promise<SettingsRead> {
  const res = await fetch(SETTINGS_PATH, { cache: "no-store" });
  const got = res.ok ? asSettings(await res.json()) : null;
  if (!got) throw new Error("settings unavailable");
  return got;
}

const NOT_SAVED = "Not saved. Try again.";

async function refusal(res: Response): Promise<string> {
  try {
    const detail = ((await res.json()) as { detail?: unknown }).detail;
    return typeof detail === "string" ? detail : NOT_SAVED;
  } catch {
    return NOT_SAVED;
  }
}

/**
 * Save one change. Null when it is saved, and else a sentence for the member.
 * `onSaved` gets the settings that bind now, before the cache wakes the page.
 */
export async function saveSettings(
  patch: SettingsPatch,
  onSaved?: (now: NotificationSettings) => void,
): Promise<string | null> {
  try {
    const res = await fetch(SETTINGS_PATH, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    });
    if (!res.ok) return await refusal(res);
    const got = asSettings(await res.json());
    if (got?.available) onSaved?.(got);
    // First drop a read that left before this save: its answer holds the old values.
    invalidate(SETTINGS_PATH);
    if (got) put(SETTINGS_PATH, got);
    return null;
  } catch {
    return NOT_SAVED;
  }
}

/** The member's own yes or no to WhatsApp messages (§20.3). */
export async function saveNudges(nudges: boolean): Promise<string | null> {
  try {
    const res = await fetch(`${LINK_PATH}/nudges`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ nudges }),
    });
    if (!res.ok) return await refusal(res);
    invalidate(SETTINGS_PATH);
    return null;
  } catch {
    return NOT_SAVED;
  }
}

/** Remove one linked phone of the member. */
export async function removeLink(id: string): Promise<string | null> {
  try {
    const res = await fetch(`${LINK_PATH}/${encodeURIComponent(id)}`, { method: "DELETE" });
    if (!res.ok) return await refusal(res);
    linkChanged();
    return null;
  } catch {
    return NOT_SAVED;
  }
}

/** The links or the settings changed, here or in the chat. Each open read runs again. */
export function linkChanged(): void {
  invalidate(LINK_PATH);
  invalidate(SETTINGS_PATH);
}

/** True only when the gateway answered that the settings are on for this org. */
export function useNotificationSettingsEnabled(): boolean {
  const read = useCachedResource<SettingsRead>(SETTINGS_PATH, fetchSettings);
  return !read.error && read.data?.available === true;
}
