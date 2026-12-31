// The sign-in with a code by mail and a passkey: the server half of the app.
//
// Spec: `project-docs/specs/operator_passkey_signin.md` §4.4, §5 (OPC-PK-2b).
//
// The Console decides everything. This file carries a call to it and keeps
// three values away from the page script, each in an `httpOnly` cookie: the
// set-up ticket, the flow of a code and the flow of a passkey.
//
// 🔴 SERVER ONLY. No answer to the browser holds a ticket, a flow id or a
// session token, and no log line holds a code. Fence: `passkeySignin.test.ts`.

import { randomBytes } from "node:crypto";
import { isIP } from "node:net";

import { ConsoleUnconfigured, type ConsoleResult, callConsole, revokeSession } from "./console";
import { IDENTITY_FLAG, SESSION_COOKIE, usesSessions } from "./identity";
import { COOKIE_OPTIONS, type IssuedSession, writeOperatorSession } from "./sessionCookie";
import { STAFF_COOKIE } from "./staff";

export const PASSKEY_FLAG = "OPERATOR_PASSKEY_SIGNIN";
export const ORIGIN_FLAG = "OPERATOR_CONSOLE_ORIGIN";

type Env = Record<string, string | undefined>;

/** The word of the setting, by the rule of the Console. A typing error is
 *  `wrong` and never `off`: it must not open the old sign-in. */
export function passkeyWord(env: Env = process.env): "off" | "on" | "wrong" {
  const word = (env[PASSKEY_FLAG] ?? "").trim().toLowerCase();
  if (word === "" || word === "off") return "off";
  return word === "on" ? "on" : "wrong";
}

/** The origin of this console, or null. The Console is stricter about the name of
 *  the host, and its refusal names the setting. */
export function consoleOrigin(env: Env = process.env): string | null {
  const said = (env[ORIGIN_FLAG] ?? "").trim();
  if (!/^(https:\/\/[a-z0-9.-]+|http:\/\/localhost)(:\d{1,5})?$/.test(said)) return null;
  // What a browser sends has no default port. With one, no request would match.
  return !said.includes("..") && URL.canParse(said) && new URL(said).origin === said ? said : null;
}

/** The settings of this app that are missing or wrong, by name. */
export function passkeyMissing(env: Env = process.env): string[] {
  return [
    passkeyWord(env) === "on" ? null : PASSKEY_FLAG,
    usesSessions(env) ? null : IDENTITY_FLAG,
    consoleOrigin(env) ? null : ORIGIN_FLAG,
  ].filter((name): name is string => name !== null);
}

// ── The cookies ────────────────────────────────────────────────────────────

/** The set-up ticket. The sign-in page reads that it is there, so its path is
 *  the whole app. It is no session: `gate` and `staffSession` never read it. */
export const SETUP_COOKIE = "__Host-operator_setup";
/** Whose account it is. The step shows it, so that a second person at the same
 *  desk does not put a passkey on the account of the first. */
export const SETUP_FOR_COOKIE = "__Host-operator_setup_for";
export const CODE_FLOW_COOKIE = "__Host-operator_code_flow";
export const PASSKEY_FLOW_COOKIE = "__Host-operator_passkey_flow";

export type Jar = {
  get: (name: string) => { value: string } | undefined;
  set: (name: string, value: string, options: Record<string, unknown>) => unknown;
  delete: (name: string) => unknown;
};

// 🔴 `__Host-`: the browser takes such a cookie from this exact host only, so no
// other host of the domain can plant one. It then refuses each answer that is
// not `Secure`, and `delete` of Next sends none. So clear one with a full set.
const drop = (jar: Pick<Jar, "set">, name: string) => jar.set(name, "", { ...COOKIE_OPTIONS, maxAge: 0 });

/** The flow id of the code step. 🔴 An old one stays for the next send: the live
 *  code belongs to the flow of its send, and a refused send makes no new code. */
export function codeFlow(jar: Jar): string {
  const old = jar.get(CODE_FLOW_COOKIE)?.value ?? "";
  const flow = /^[\w-]{43}$/.test(old) ? old : randomBytes(32).toString("base64url");
  jar.set(CODE_FLOW_COOKIE, flow, { ...COOKIE_OPTIONS, maxAge: 3600 });
  return flow;
}

export const setupTicket = (jar: Jar): string | null => {
  const ticket = (jar.get(SETUP_COOKIE)?.value ?? "").trim();
  return ticket.startsWith("cc_setup_") ? ticket : null;
};
export const setupFor = (jar: Jar): string => jar.get(SETUP_FOR_COOKIE)?.value ?? "";

/** The session of before ends on the Console too, as on a sign-out. A failure
 *  stops nobody: its cookie goes, and the session ends on its own. */
async function endOldSession(jar: Jar): Promise<void> {
  const old = jar.get(SESSION_COOKIE)?.value ?? "";
  if (old.startsWith("cc_sess_")) await revokeSession({ authToken: old }).catch(() => null);
}

/** The code was correct. The ticket goes in its cookie, and each older way in
 *  goes away: an old cookie would open a page past the passkey step. */
export async function keepTicket(jar: Jar, ticket: string, expiresAt: string, email: string): Promise<void> {
  const options = { ...COOKIE_OPTIONS, expires: new Date(expiresAt) };
  jar.set(SETUP_COOKIE, ticket, options);
  jar.set(SETUP_FOR_COOKIE, email, options);
  drop(jar, CODE_FLOW_COOKIE);
  await endOldSession(jar);
  jar.delete(SESSION_COOKIE);
  jar.delete(STAFF_COOKIE);
}

export function keepPasskeyFlow(jar: Jar, flow: string): void {
  jar.set(PASSKEY_FLOW_COOKIE, flow, { ...COOKIE_OPTIONS, maxAge: 300 });
}

/** Read it one time. The Console spends the challenge on each answer. */
export function takePasskeyFlow(jar: Jar): string | null {
  const flow = (jar.get(PASSKEY_FLOW_COOKIE)?.value ?? "").trim();
  drop(jar, PASSKEY_FLOW_COOKIE);
  return flow || null;
}

export function dropTicket(jar: Pick<Jar, "set">): void {
  // With the setting off no ticket exists, and the answer stays as it was.
  if (passkeyWord() === "off") return;
  drop(jar, SETUP_COOKIE);
  drop(jar, SETUP_FOR_COOKIE);
}

/** The person is in, and a session of before in this browser is not. */
export async function openSession(jar: Jar, issued: IssuedSession): Promise<void> {
  await endOldSession(jar);
  writeOperatorSession(jar, issued);
  for (const name of [SETUP_COOKIE, SETUP_FOR_COOKIE, CODE_FLOW_COOKIE, PASSKEY_FLOW_COOKIE]) drop(jar, name);
}

// ── What the page may read ─────────────────────────────────────────────────

/** `again`: start from the code step. `setup`: nothing is broken for the person,
 *  and a person of the box must set a value. */
export type RefusalKind = "try" | "wait" | "again" | "setup";

export function say(status: number, body: object): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json", "cache-control": "no-store" },
  });
}
const refuse = (status: number, kind: RefusalKind, error: string) => say(status, { kind, error });

export const WORDS = {
  form: "Type a full email address.",
  digits: "Type the 6 digits of the code.",
  code: "That code did not work. Check it, or ask for a new one.",
  signin: "That passkey did not work. Try again.",
  setup: "The passkey was not saved. Try again.",
  ended: "The time for this step ended. Ask for a new code.",
  slow: "That took too long. Try again.",
  full: "You have 5 passkeys, and that is the limit.",
  broken: "The sign-in does not work now. Try again in a minute.",
  moved: "Sign-in changed. Load this page again.",
  elsewhere: "This request came from another site.",
  fresh: "Confirm that it is you. Your last sign-in is more than 10 minutes old.",
  out: "You are signed out. Sign in again.",
  person: "Sign in with your own passkey first.",
} as const;

/** "Try again in 12 minutes." The Console gives the seconds. */
export function waitWords(seconds: string | null | undefined): string {
  const n = /^\d{1,6}$/.test(seconds ?? "") ? Math.max(1, Math.ceil(Number(seconds) / 60)) : null;
  return n === null ? "Too many tries. Wait, then try again." : `Too many tries. Try again in ${n} ${n === 1 ? "minute" : "minutes"}.`;
}

const notSet = (name?: string) =>
  refuse(503, "setup", `Sign-in is not configured on this deployment.${name ? ` Set ${name}.` : ""}`);

function detailOf(body: string): string {
  try {
    const said = (JSON.parse(body) as { detail?: unknown } | null)?.detail;
    return typeof said === "string" ? said : "";
  } catch {
    return "";
  }
}

/** The old sign-in route of a Console with the setting on. */
export const isMoved = (res: ConsoleResult): boolean => res.status === 403 && detailOf(res.body) === "signin_moved";

/** Each refusal of the Console, in words. 🔴 The status decides, and never the
 *  address: a person who is not staff reads the same line. */
export function refusal(res: ConsoleResult, on401: string): Response {
  if (res.status === 401) return refuse(401, "try", on401);
  if (res.status === 409) return refuse(409, "try", WORDS.full);
  if (res.status === 422) return refuse(422, "try", on401);
  if (res.status === 429) return refuse(429, "wait", waitWords(res.retryAfter));
  // The Console has no such route while its own setting is off.
  if (res.status === 404) return notSet(PASSKEY_FLAG);
  if (res.status === 503) {
    const detail = detailOf(res.body);
    // It names a setting and never a value.
    if (detail.includes("not configured")) return notSet(/^OPERATOR_[A-Z_]+/.exec(detail)?.[0]);
  }
  return refuse(503, "try", WORDS.broken);
}

/** The body of a 200, or null when it is not what the contract says. A parse
 *  error can repeat the body, so it goes nowhere. */
export function readAnswer<T>(res: ConsoleResult, ok: (x: Record<string, unknown>) => boolean): T | null {
  try {
    const body = JSON.parse(res.body) as Record<string, unknown> | null;
    return body && typeof body === "object" && ok(body) ? (body as T) : null;
  } catch {
    return null;
  }
}
export const isSession = (x: Record<string, unknown>): boolean =>
  typeof x.token === "string" && x.token.startsWith("cc_sess_");
export const broken = (): Response => refuse(503, "try", WORDS.broken);
export const refuseForm = (error: string): Response => refuse(400, "try", error);
export const startAgain = (jar: Jar): Response => {
  dropTicket(jar);
  return refuse(401, "again", WORDS.ended);
};
export const tooSlow = (): Response => refuse(401, "try", WORDS.slow);

// ── The call ───────────────────────────────────────────────────────────────

/** Null: go on. With the setting off, the routes do not exist. */
export function signinDoor(request: Request): Response | null {
  if (passkeyWord() === "off") return say(404, { error: "not found" });
  const missing = passkeyMissing();
  if (missing.length > 0) return notSet(missing[0]);
  // A browser sends its origin with each POST. Another site must not start a
  // sign-in, or spend a try, in the browser of a staff person.
  const from = request.headers.get("origin");
  const site = request.headers.get("sec-fetch-site");
  if ((from !== null && from !== consoleOrigin()) || (site !== null && site !== "same-origin")) {
    return refuse(403, "try", WORDS.elsewhere);
  }
  return null;
}

/** 🔴 The one header that names the client. It comes from `X-Real-IP` only, and
 *  the list starts empty: what the browser sent never goes on. The Console runs
 *  behind loopback, so an `X-Forwarded-For` would replace its peer. */
export function clientHeaders(request: Request): Record<string, string> {
  const ip = (request.headers.get("x-real-ip") ?? "").trim();
  return isIP(ip) ? { "X-Operator-Client-IP": ip } : {};
}

/** POST to a sign-in route of the Console. With a ticket, the ticket is the
 *  credential. Without one, no credential of ours goes with it. */
export async function callSignin(
  request: Request,
  path: string,
  body: unknown,
  ticket?: string,
): Promise<ConsoleResult> {
  if (ticket === "") throw new Error("an empty ticket is no ticket");
  try {
    return await callConsole(
      `/operators/signin/${path}`,
      { method: "POST", body },
      { headers: clientHeaders(request), ...(ticket ? { authToken: ticket } : { bare: true }) },
    );
  } catch (e) {
    if (e instanceof ConsoleUnconfigured) return { status: 503, body: '{"detail":"CUSTOMER_CONSOLE_URL is not configured"}' };
    return { status: 502, body: "" };
  }
}

/** A set-up call for a person who is signed in already. A Response is a refusal.
 *
 * 🔴 The shared key is no person, and it must not go to a sign-in route. A 401 of
 * the Console here means an old session, and the answer to it is the same as to an
 * ended one: use the passkey again. So it is `again`. */
export async function callAsPerson(
  request: Request,
  me: { ok: true; authToken?: string } | { ok: false; refusal: Response },
  path: string,
  body?: unknown,
): Promise<ConsoleResult | Response> {
  const shut = signinDoor(request);
  if (shut) return shut;
  if (!me.ok) return refuse(401, "try", WORDS.out);
  if (!me.authToken) return refuse(403, "try", WORDS.person);
  const res = await callSignin(request, path, body, me.authToken);
  return res.status === 401 ? refuse(401, "again", WORDS.fresh) : res;
}

/** What the Console gets of a new passkey. Its name is for a person to read, so a bad
 *  one goes away and never stops the set-up. */
export function newPasskey(body: Record<string, unknown>) {
  const label = typeof body.label === "string" ? body.label.trim().slice(0, 60) : "";
  // The Console refuses a name with a sign that does not print, and with it the passkey.
  const bad = /[\p{C}\p{Z}]/u.test(label.replaceAll(" ", ""));
  return { credential: body.credential, ...(label && !bad ? { label } : {}) };
}

/** The JSON body, or an empty one. Anybody can post here, so it stops at the
 *  limit of the Console and never fills the memory. */
export async function readSmall(request: Request, limit = 16_384): Promise<Record<string, unknown>> {
  if (!request.body) return {};
  const parts: Uint8Array[] = [];
  let size = 0;
  const reader = request.body.getReader();
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      size += value.byteLength;
      if (size > limit) {
        await reader.cancel();
        return {};
      }
      parts.push(value);
    }
    const body: unknown = JSON.parse(Buffer.concat(parts).toString("utf8"));
    return body && typeof body === "object" && !Array.isArray(body) ? (body as Record<string, unknown>) : {};
  } catch {
    return {};
  }
}
