// ── The question before a chat goes (WS-60 AM-10 item 8, D162.8) ────────────
//
// With the artifact registry on, deleting a chat keeps its files: the gateway
// moves them to the member's library. So the dialog says so, with the count
// from the registry. With it off the gateway answers 404, the delete removes
// the files, and the dialog asks what it asked before.
//
// A chat that the registry knows no file of can still hold one (a zip is
// registered by the delete itself), so a count of 0 gives no number.

/** The most rows one read of the registry gives. */
const PAGE = 200;
/** How long the dialog waits for the count. A slow answer asks as before. */
const WAIT_MS = 2_000;

/** How many files of this chat the registry holds. `null` when it is off, or
 *  when there is no answer: then the dialog must not promise anything. */
export async function chatFileCount(chatId: string): Promise<number | null> {
  try {
    const res = await fetch(`/api/artifacts?session_id=${encodeURIComponent(chatId)}&limit=${PAGE}`, {
      cache: "no-store",
      signal: AbortSignal.timeout(WAIT_MS),
    });
    if (!res.ok) return null;
    const body = (await res.json()) as { rows?: unknown };
    return Array.isArray(body.rows) ? body.rows.length : null;
  } catch {
    return null;
  }
}

/** The words of the dialog. *asBefore* is what it says with the registry off. */
export function deleteWords(count: number | null, asBefore: string): string {
  if (count === null) return asBefore;
  if (count === 1) return "Delete this chat? Its 1 file stays in Files.";
  const files = count === 0 ? "files" : `${count >= PAGE ? `${PAGE}+` : count} files`;
  return `Delete this chat? Its ${files} stay in Files.`;
}

/** Ask the member, and answer true when they say yes. */
export async function confirmDeleteChat(chatId: string, asBefore: string): Promise<boolean> {
  return window.confirm(deleteWords(await chatFileCount(chatId), asBefore));
}
