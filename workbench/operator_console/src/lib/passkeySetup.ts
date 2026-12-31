// A passkey, from the button to the answer of the server: the first one, one more,
// and a sign-in with one.

import { post, type Said } from "./signinPost";
import { type CreateJson, deviceName, type GetJson, makePasskey, promptWords, usePasskey } from "./webauthn";

export type SetupEnd = { next: string } | { error: string; again: boolean };

/**
 * Make a passkey for the person that the page names.
 *
 * 🔴 The ticket is in a cookie that all tabs of the browser share. A second
 * person can put their own ticket there after this page was drawn. So the address
 * that the Console names must be the address on the page. If it is not, no passkey
 * is made, and the page loads again with the address of now.
 */
export async function setUpPasskey(shown: string): Promise<SetupEnd> {
  const end = await make(
    "make",
    shown,
    () => post("/api/operator/signin/passkey/register/options"),
    (body) => post("/api/operator/signin/passkey/register/verify", body),
  );
  return typeof end === "string" ? { next: end === "made" ? "/" : "/login" } : end;
}

/** One more passkey for the person who is signed in. The cookie of the session is
 *  common to all tabs too, so the same rule holds: `other` is another person. */
export const addPasskey = (shown: string) =>
  make(
    "more",
    shown,
    () => post("/api/operator/passkeys/register/options"),
    (body) => post("/api/operator/passkeys/register/verify", body),
  );

async function make(
  act: "make" | "more",
  shown: string,
  ask: () => Promise<Said<{ options: CreateJson }>>,
  save: (body: { credential: object; label: string }) => Promise<Said<unknown>>,
): Promise<"made" | "other" | { error: string; again: boolean }> {
  const asked = await ask();
  if (!asked.ok) return asked;
  const plain = (address: unknown) => (typeof address === "string" ? address.trim().toLowerCase() : "");
  if (plain(shown) === "" || plain(asked.body.options.user?.name) !== plain(shown)) return "other";
  let credential: object;
  try {
    credential = await makePasskey(asked.body.options);
  } catch (e) {
    return { error: promptWords(e, act), again: false };
  }
  const said = await save({ credential, label: deviceName(credential, navigator.userAgent ?? "", navigator.maxTouchPoints) });
  return said.ok ? "made" : said;
}

/** The words of a refusal, or null when the person is in. */
export async function signInWithPasskey(): Promise<string | null> {
  const asked = await post<{ options: GetJson }>("/api/operator/signin/passkey/options");
  if (!asked.ok) return asked.error;
  let credential: object;
  try {
    credential = await usePasskey(asked.body.options);
  } catch (e) {
    return promptWords(e, "use");
  }
  const said = await post("/api/operator/signin/passkey/verify", { credential });
  return said.ok ? null : said.error;
}
