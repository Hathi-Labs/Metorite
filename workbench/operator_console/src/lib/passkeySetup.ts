// The set-up of a passkey, from the button of the sign-in page to the session.

import { post } from "./signinPost";
import { type CreateJson, makePasskey, promptWords } from "./webauthn";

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
  const asked = await post<{ options: CreateJson }>("/api/operator/signin/passkey/register/options");
  if (!asked.ok) return asked;
  const plain = (address: unknown) => (typeof address === "string" ? address.trim().toLowerCase() : "");
  if (plain(shown) === "" || plain(asked.body.options.user?.name) !== plain(shown)) return { next: "/login" };
  let credential: object;
  try {
    credential = await makePasskey(asked.body.options);
  } catch (e) {
    return { error: promptWords(e, "make"), again: false };
  }
  const said = await post("/api/operator/signin/passkey/register/verify", { credential });
  return said.ok ? { next: "/" } : said;
}
