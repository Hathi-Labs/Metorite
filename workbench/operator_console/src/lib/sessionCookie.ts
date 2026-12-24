// Write the operator's session cookie — ONE copy, for both doors.
//
// The Supabase path (`api/operator/session`, POST) and the Google path
// (`api/operator/google/callback`, AROH-5) both end the same way: the Console
// minted a `cc_sess_` token, and it goes into an httpOnly cookie. Two copies of
// these options would drift, and the day one lost `secure` the other would not
// show it.
import { SESSION_COOKIE } from "./identity";
import { STAFF_COOKIE } from "./staff";

//: Applied to BOTH cookies. `httpOnly` keeps them out of `document.cookie`,
//: `secure` keeps them off plain HTTP, and `sameSite: lax` stops another site
//: driving a cross-org console with the operator's own cookie.
export const COOKIE_OPTIONS = {
  httpOnly: true,
  sameSite: "lax",
  secure: true,
  path: "/",
} as const;

export type IssuedSession = {
  token: string;
  expires_at: string | null;
  operator: { email: string; role: string };
};

type Jar = {
  set: (name: string, value: string, options: Record<string, unknown>) => unknown;
  delete: (name: string) => unknown;
};

export function writeOperatorSession(jar: Jar, issued: IssuedSession): void {
  // The token is written to the cookie and NOT returned to the browser. It
  // is a bearer credential for a cross-customer console, so the less of it
  // that reaches client JavaScript the better.
  jar.set(SESSION_COOKIE, issued.token, {
    ...COOKIE_OPTIONS,
    ...(issued.expires_at ? { expires: new Date(issued.expires_at) } : {}),
  });
  // A stale interim cookie beside a live session is a second way in. Drop it.
  jar.delete(STAFF_COOKIE);
}
