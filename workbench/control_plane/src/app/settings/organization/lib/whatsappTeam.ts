/**
 * WhatsApp for the team (WS-59 WN-6, `proactive_reach.md` §20.7): the one read and
 * the one act of the section on the Members tab.
 *
 * The gateway owns each rule: who may invite, who is linked, and one invite of a
 * member in 7 days. An invite is a row in the app of the member, and it sends no
 * message. The chat tools `whatsapp_team` and `invite_to_whatsapp` use the same
 * routes, and an invite from the chat drops `TEAM_PATH` from the read cache.
 *
 * Fence (R7): `whatsappTeam.test.tsx`.
 */
import { invalidate, put } from "@/lib/dataCache";

/** The route, and the key of the read cache. */
export const TEAM_PATH = "/api/admin/whatsapp-team";

/** The right of both routes. Only the gateway's refusal is the rule. */
export const INVITE_RIGHT = "admin:members:invite";

export interface TeamMember {
  email: string;
  display_name: string;
  linked: boolean;
  invited_at: string | null;
}

export interface WhatsAppTeam {
  /** False while a member cannot link a phone, so an invite would lead nowhere. */
  open: boolean;
  again_days: number;
  members: TeamMember[];
}

/** `null` hides the section: the flag is off, or the reader may not invite. */
export type TeamRead = WhatsAppTeam | null;

export function asTeam(body: unknown): WhatsAppTeam | null {
  const b = body as Partial<WhatsAppTeam> | null;
  if (!b || typeof b !== "object" || typeof b.open !== "boolean" || !Array.isArray(b.members)) return null;
  return { open: b.open, again_days: b.again_days ?? 7, members: b.members };
}

/** Read the team. A fault throws, so the cache keeps the last answer. */
export async function fetchTeam(): Promise<TeamRead> {
  const res = await fetch(TEAM_PATH, { cache: "no-store" });
  if (res.status === 404 || res.status === 403) return null;
  const team = res.ok ? asTeam(await res.json()) : null;
  if (!team) throw new Error("team unavailable");
  return team;
}

export type MemberState = "linked" | "invited" | "free";

/** Where one member is. A linked member is never "invited". */
export function stateOf(m: TeamMember, againDays: number, now: number = Date.now()): MemberState {
  if (m.linked) return "linked";
  const at = m.invited_at ? Date.parse(m.invited_at) : NaN;
  return Number.isFinite(at) && now - at < againDays * 86_400_000 ? "invited" : "free";
}

export function members(n: number): string {
  return `${n} ${n === 1 ? "member" : "members"}`;
}

const FAILED = "Could not send the invite. Check the list, then try again.";

/** Invite these addresses. The sentence says what happened. */
export async function inviteTeam(emails: string[]): Promise<{ done?: string; error?: string }> {
  try {
    const res = await fetch(`${TEAM_PATH}/invites`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ emails }),
    });
    const body = (await res.json().catch(() => null)) as
      | { detail?: unknown; invited?: unknown; team?: unknown }
      | null;
    if (!res.ok) return { error: typeof body?.detail === "string" ? body.detail : FAILED };
    const team = asTeam(body?.team);
    if (team) put(TEAM_PATH, team);
    else invalidate(TEAM_PATH);
    const sent = Array.isArray(body?.invited) ? body.invited.length : 0;
    return { done: sent ? `Invited ${members(sent)}.` : "Nobody was left to invite." };
  } catch {
    invalidate(TEAM_PATH);
    return { error: FAILED };
  }
}

/** The most addresses of one request (`MAX_EMAILS` of the route). */
export const MAX_EMAILS = 200;
