/**
 * The "New invites" list (WS-CAL CE-16d, `calendar_events_reminders.md` §8.4
 * rule 8). An invite of a stranger waits here, and never on the grid until I
 * add it. I can add it to my calendar or dismiss it (CE-16f). Neither act sends
 * anything to the sender.
 *
 * Every text of an item is a stranger's text. `readExternal` cleans it, and a
 * call link shows its host before it opens.
 *
 * Fence (R7): `newInvites.test.ts` beside this file.
 */
import { cleanText, readExternal, safeHttps, type ExternalView } from "./externalEntries";

export interface NewInvite {
  entry: ExternalView;
  sender: string | null;
  /** The call link, only when it is an https URL, and the host it goes to. */
  link: string | null;
  host: string | null;
}

export function readNewInvites(body: unknown): NewInvite[] {
  const rows = (body as { invites?: unknown } | null)?.invites;
  if (!Array.isArray(rows)) return [];
  const out: NewInvite[] = [];
  for (const row of rows) {
    const entry = readExternal(row);
    if (!entry || entry.source !== "email" || entry.cancelled) continue;
    const link = safeHttps(entry.conferenceUrl);
    out.push({
      entry,
      sender: cleanText((row as { sender?: unknown }).sender),
      link,
      host: link ? new URL(link).hostname : null,
    });
  }
  return out;
}

/** The words of the button, or null when the list is empty. */
export function newInvitesWords(n: number): string | null {
  return n > 0 ? `New invites (${n})` : null;
}

export async function fetchNewInvites(fetchImpl: typeof fetch = fetch): Promise<unknown> {
  const res = await fetchImpl("/api/tasks/calendar/invites/new");
  if (res.status === 404) return { invites: [] }; // events are off on the server
  if (!res.ok) throw new Error(`New invites: ${res.status}`);
  return res.json();
}

export type InviteChoice = "added" | "dismissed" | "waiting";

export const CHOICE_FAILED_WORDS = "Could not save your choice. Try again.";
export const UNDO_FAILED_WORDS = "Could not undo your choice. Try again.";

/** The words of the toast that carries Undo. */
export const CHOSEN_WORDS = { added: "Added to your calendar", dismissed: "Invite dismissed" } as const;

/** The ids that the server changed (each date of one series), or null on failure. */
export async function chooseInvite(
  id: string,
  choice: InviteChoice,
  fetchImpl: typeof fetch = fetch,
): Promise<string[] | null> {
  try {
    const res = await fetchImpl(`/api/tasks/calendar/invites/${encodeURIComponent(id)}/choice`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ choice }),
    });
    if (!res.ok) return null;
    const body = (await res.json().catch(() => null)) as { ids?: unknown } | null;
    const ids = Array.isArray(body?.ids) ? body.ids.filter((x): x is string => typeof x === "string") : [];
    return ids.length ? ids : [id];
  } catch {
    return null;
  }
}
