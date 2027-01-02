import { namesNoReason } from "./failure";

/** The words under the Transcribe button when a voice note got no text.
 *
 *  The gateway names the reason and the next step in `detail`. With no reason, the
 *  words of `failure.ts` are for each call, so this says what failed (task 6836). */
export const NOT_TRANSCRIBED = "The voice note was not transcribed. Try again in a few minutes.";

export function transcribeRefusal(error: string | undefined): string {
  const words = error?.trim() ?? "";
  return namesNoReason(words) ? NOT_TRANSCRIBED : words;
}
