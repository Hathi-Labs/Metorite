// Google sign-in for operators, with no Supabase — SERVER-SIDE ONLY. AROH-5.
//
// Board: task 4242 (AROH-5), epic 4236. AROH-0 point 4 chose plain Google
// OpenID Connect. Spec: `operator_identity_and_access.md` §4.1a.
//
// ⚠️ **Ships dark.** `OPERATOR_TOKEN_SOURCE` picks where the sign-in token comes
// from, and it defaults to `supabase`. Unset, the login page builds the
// Supabase authorize link exactly as before, and nothing here runs. Aroh has
// no Supabase, so it sets `google`.
//
// **The flow, with `google`.** The OAuth authorization-code flow, done by
// THIS server:
//
//   1. `/api/operator/google/start` makes a random `state` and a PKCE pair,
//      keeps both in a short httpOnly cookie, and sends the browser to Google.
//   2. Google sends the browser back to `/api/operator/google/callback` with a
//      `code` and the `state`.
//   3. The callback checks the `state` against the cookie, and swaps the code
//      for the ID token at Google's token endpoint, with the client secret and
//      the PKCE verifier. That call goes from this server to Google over TLS.
//   4. The callback posts the ID token to the Console (`exchangeSession`). The
//      Console checks it against Google's keys and mints a `cc_sess_` session.
//
// ⚠️ **The ID token never reaches browser JavaScript.** The Supabase path hands
// its token to a client page through the URL fragment. This path has no
// fragment and no client page: the code is useless without the client secret
// and the verifier, and both stay on this server.
//
// ⚠️ **The variable lives in TWO containers**, as `OPERATOR_SIGNIN_PROVIDER`
// does. The Console reads `OPERATOR_TOKEN_SOURCE` to pick its token check, and
// this module reads it to pick the button. Set it in one only and every
// sign-in fails.

import { createHash, randomBytes, timingSafeEqual } from "node:crypto";

export const TOKEN_SOURCE_FLAG = "OPERATOR_TOKEN_SOURCE";

export type TokenSource = "supabase" | "google";

export const DEFAULT_TOKEN_SOURCE: TokenSource = "supabase";

export const GOOGLE_AUTHORIZE_URL =
  "https://accounts.google.com/o/oauth2/v2/auth";
export const GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token";

export const START_PATH = "/api/operator/google/start";
export const CALLBACK_PATH = "/api/operator/google/callback";

//: The cookie that carries `state` and the PKCE verifier between step 1 and
//: step 3. Scoped to the two routes, and gone after ten minutes.
export const FLOW_COOKIE = "operator_google_flow";
export const FLOW_COOKIE_PATH = "/api/operator/google";
export const FLOW_MAX_AGE_S = 600;

//: ⚠️ `sameSite: lax`, not `strict`. Google returns the browser with a
//: top-level GET from another site, and a `strict` cookie is not sent on it.
export const FLOW_COOKIE_OPTIONS = {
  httpOnly: true,
  secure: true,
  sameSite: "lax",
  path: FLOW_COOKIE_PATH,
  maxAge: FLOW_MAX_AGE_S,
} as const;

type Env = Record<string, string | undefined>;

// Which token source this deployment uses. `null` for a value we do not
// know, so the page shows "not configured" instead of guessing a door. The
// Console answers the same value with a 503.
export function tokenSource(env: Env = process.env): TokenSource | null {
  const raw = (env[TOKEN_SOURCE_FLAG] ?? "").trim().toLowerCase();
  if (!raw) return DEFAULT_TOKEN_SOURCE;
  if (raw === "supabase" || raw === "google") return raw;
  return null;
}

export type GoogleConfig = {
  clientId: string;
  clientSecret: string;
  origin: string;
  //: The Workspace domain, sent to Google as the `hd` HINT only. A hint
  //: narrows the account chooser and proves nothing. The Console checks the
  //: `hd` claim of the signed token against the same value.
  hd: string | null;
};

// Everything the flow needs, or `null` when any part is missing.
//
// ⚠️ **`OPERATOR_CONSOLE_ORIGIN` builds the redirect address, never a request
// header.** A forwarded host header is caller-controlled, and a redirect
// target built from one is an open redirect (the login page says the same).
export function googleConfig(env: Env = process.env): GoogleConfig | null {
  if (tokenSource(env) !== "google") return null;
  const clientId = (env.OPERATOR_GOOGLE_CLIENT_ID ?? "").trim();
  const clientSecret = (env.OPERATOR_GOOGLE_CLIENT_SECRET ?? "").trim();
  const origin = (env.OPERATOR_CONSOLE_ORIGIN ?? "").trim().replace(/\/+$/, "");
  if (!clientId || !clientSecret || !origin) return null;
  if (!/^https?:\/\/[^/?#\s]+$/.test(origin)) return null;
  const hd = (env.OPERATOR_GOOGLE_HD ?? "").trim() || null;
  return { clientId, clientSecret, origin, hd };
}

export function redirectUri(cfg: GoogleConfig): string {
  return `${cfg.origin}${CALLBACK_PATH}`;
}

function b64url(buf: Buffer): string {
  return buf.toString("base64url");
}

export type Flow = { state: string; verifier: string; challenge: string };

// A fresh `state` and PKCE pair (RFC 7636, method S256). 32 random bytes each.
export function newFlow(): Flow {
  const state = b64url(randomBytes(32));
  const verifier = b64url(randomBytes(32));
  const challenge = b64url(createHash("sha256").update(verifier).digest());
  return { state, verifier, challenge };
}

export function flowCookieValue(flow: Flow): string {
  return `${flow.state}.${flow.verifier}`;
}

//: 32 bytes in base64url, with no padding, is 43 characters.
const FLOW_PART = /^[A-Za-z0-9_-]{43}$/;

export function readFlowCookie(
  value: string | null | undefined,
): { state: string; verifier: string } | null {
  const parts = (value ?? "").split(".");
  if (parts.length !== 2) return null;
  const [state, verifier] = parts;
  if (!FLOW_PART.test(state) || !FLOW_PART.test(verifier)) return null;
  return { state, verifier };
}

export function authorizeUrl(cfg: GoogleConfig, flow: Flow): string {
  const params = new URLSearchParams({
    client_id: cfg.clientId,
    redirect_uri: redirectUri(cfg),
    response_type: "code",
    scope: "openid email",
    state: flow.state,
    code_challenge: flow.challenge,
    code_challenge_method: "S256",
    prompt: "select_account",
  });
  if (cfg.hd) params.set("hd", cfg.hd);
  return `${GOOGLE_AUTHORIZE_URL}?${params.toString()}`;
}

// A constant-time compare, so the time of a refusal says nothing about the
// state value.
export function stateMatches(expected: string, got: string | null): boolean {
  if (!got) return false;
  const a = Buffer.from(expected);
  const b = Buffer.from(got);
  return a.length === b.length && timingSafeEqual(a, b);
}

export type TokenFetch = (
  url: string,
  init: { method: string; headers: Record<string, string>; body: string },
) => Promise<{ ok: boolean; json: () => Promise<unknown> }>;

// Swap the code for Google's ID token. `null` on any failure: the callback
// then sends the operator back to the login page, and admits nobody.
export async function exchangeCode(
  cfg: GoogleConfig,
  code: string,
  verifier: string,
  fetchImpl: TokenFetch = fetch as unknown as TokenFetch,
): Promise<string | null> {
  let res;
  try {
    res = await fetchImpl(GOOGLE_TOKEN_URL, {
      method: "POST",
      headers: { "content-type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams({
        grant_type: "authorization_code",
        code,
        code_verifier: verifier,
        client_id: cfg.clientId,
        client_secret: cfg.clientSecret,
        redirect_uri: redirectUri(cfg),
      }).toString(),
    });
  } catch {
    return null;
  }
  if (!res.ok) return null;
  const body = (await res.json().catch(() => null)) as {
    id_token?: unknown;
  } | null;
  const token = body?.id_token;
  return typeof token === "string" && token ? token : null;
}
