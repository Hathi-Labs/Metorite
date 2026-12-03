/**
 * My answer to a synced Outlook meeting (WS-CAL CE-19,
 * `calendar_events_reminders.md` §8.4 rule 7, dark behind `CALENDAR_RSVP_ORGS`).
 *
 * ⚠️ A reply reaches a real person. So a request whose result is not known is
 * never sent a second time by this file, and the words say to check Outlook.
 *
 * Fence (R7): `components/ExternalSheet.test.tsx`.
 */
export type Answer = "accepted" | "tentative" | "declined";

export const ANSWERS: ReadonlyArray<{ value: Answer; label: string }> = [
  { value: "accepted", label: "Accept" },
  { value: "tentative", label: "Maybe" },
  { value: "declined", label: "Decline" },
];

export const UNKNOWN_LINE = "We cannot tell if your answer went. Check Outlook before you answer again.";
export const FAILED_LINE = "Your answer did not go. Try again in a minute.";

const LINES: Record<string, string> = {
  needs_reconnect: "Connect your Outlook calendar again, then answer.",
  organizer: "You organize this meeting, so it takes no answer.",
  cancelled: "This meeting is cancelled.",
  series: "Answer one date of this series in Outlook.",
  gone: "This meeting is no longer in Outlook.",
  in_progress: "Your answer is on its way.",
  busy: "Outlook is busy. Try again in a minute.",
  unknown: UNKNOWN_LINE,
  // The gateway has no Microsoft app, so nothing left.
  outlook_not_configured: FAILED_LINE,
};

export type AnswerOutcome = { kind: "ok" } | { kind: "error"; message: string };

export async function answerMeeting(
  id: string,
  answer: Answer,
  fetchImpl: typeof fetch = fetch,
): Promise<AnswerOutcome> {
  try {
    const res = await fetchImpl(`/api/tasks/calendar/entries/${encodeURIComponent(id)}/rsvp`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ answer }),
    });
    if (res.ok) return { kind: "ok" };
    const body = (await res.json().catch(() => null)) as { detail?: unknown } | null;
    const code = typeof body?.detail === "string" ? body.detail : "";
    if (Object.hasOwn(LINES, code)) return { kind: "error", message: LINES[code] };
    // A gateway or proxy error with no word of ours: the answer may have gone.
    return { kind: "error", message: res.status >= 500 && code !== "refused" ? UNKNOWN_LINE : FAILED_LINE };
  } catch {
    return { kind: "error", message: UNKNOWN_LINE };
  }
}
