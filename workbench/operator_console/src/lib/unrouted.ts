// The sign-ins that found no customer (task 711): what the page draws.

import { refusalText } from "./send";

export type UnroutedSignin = {
  email: string;
  box: string;
  first_seen_at: string;
  last_seen_at: string;
  attempts: number;
};
export type UnroutedSignins = { recording: boolean; truncated: boolean; signins: UnroutedSignin[] };

/** The three outcomes of the read. `null`: draw nothing, because the Console
 *  does not record and holds no row, or is too old to have the list (404). ⚠️ A failed read is an error in words, and
 *  never an empty list: "none" would read as "nobody had a problem". */
export function unroutedView(status: number, body: string): { read: UnroutedSignins } | { error: string } | null {
  if (status === 404) return null;
  if (status !== 200) return { error: `Sign-ins with no customer: ${refusalText(status, body)}` };
  const read = JSON.parse(body) as UnroutedSignins;
  return read.recording || read.signins.length > 0 ? { read } : null;
}
