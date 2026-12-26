/** The words under the Transcribe button when a voice note got no text.
 *
 *  The gateway names the reason and the next step in `detail`. With no detail,
 *  `sendJSON` gives a technical word, such as `HTTP 500` or `network error`. A
 *  member cannot use that word, so this gives a sentence (task 6836). */
export const NOT_TRANSCRIBED = "The voice note was not transcribed. Try again in a few minutes.";

export function transcribeRefusal(error: string | undefined): string {
  const words = error?.trim() ?? "";
  return !words || words === "network error" || /^HTTP \d+$/.test(words) ? NOT_TRANSCRIBED : words;
}
