/**
 * The join of a person by the mail domain: the two calls of the gateway
 * (SGN-4d-1, task 7269, `signin_and_joining.md` §3.2 and §4.3). Server only.
 *
 * ⚠️ **The one file that may name these two gateway paths.** The gateway trusts
 * the proof of the address, because it trusts the internal bearer. So the proof
 * must come from the signed session token, and never from a browser. The browser
 * sends one thing, the company that it picked, and the gateway takes that only
 * from its own list (contract R11).
 *
 * ⚠️ The address and the proof come from ONE decoded token. `auth()` and a
 * second read of the cookie could name two accounts of the account switcher, and
 * one of them would then carry the proof of the other.
 *
 * Fences: `signinJoin.test.ts`, and the path rule in `signinClaims.test.ts`.
 */
import type { NextRequest } from "next/server";
import { SESSION_SECRET } from "@/auth";
import { activeSessionCookie, decodeSession, isChunkedSession } from "@/lib/accountSlots";
import { GATEWAY_URL, gatewayFetch, headersActingAs } from "@/lib/gateway";
import { landingIsOn, proofOfToken, type SignInProof } from "@/lib/signinClaims";

/** One company of the list. Twin of `acb_auth.access.OpenCompany`. */
export interface OpenCompany {
  id: string;
  name: string;
  owner: string;
  members: number;
}

/** `off` means that this deployment has no join by a domain. */
export const JOIN_OFF = "off";
/** A fault. The caller must never read it as "no company". */
export const COULD_NOT_CHECK = "could-not-check";
/** This session holds no proof of its address. */
export const SIGN_IN_AGAIN = "sign-in-again";

export type CompaniesAnswer =
  | { answer: "choose"; companies: OpenCompany[] }
  | { answer: "none" | typeof SIGN_IN_AGAIN | typeof JOIN_OFF | typeof COULD_NOT_CHECK };

/** The words of the gateway (`signin_join.JoinWord`), and the two of this file. */
const JOIN_WORDS = [
  "open", "seat-waiting", "requested", "ask-admin", "try-again", "not-ready", "not-open",
  SIGN_IN_AGAIN,
] as const;
export type JoinWord = (typeof JOIN_WORDS)[number];
export interface JoinAnswer {
  join: JoinWord | typeof JOIN_OFF | typeof COULD_NOT_CHECK;
}

/** The person of one session token. */
export interface JoinSession {
  email: string;
  name: string;
  proof: SignInProof | null;
}

/**
 * The person who asks, from the active session cookie, or null when nobody is signed in.
 *
 * A session in chunks is a person with no proof, and never "nobody". A new sign-in
 * makes a small token, so "sign in again" is the true answer. `ask` sends nothing
 * for such a person, so the empty address reaches no gateway. ⚠️ So such a person
 * reads that word also where nobody can join by a domain.
 */
export async function joinSession(req: NextRequest): Promise<JoinSession | null> {
  if (isChunkedSession(req.cookies)) return { email: "", name: "", proof: null };
  const active = activeSessionCookie(req.cookies);
  const session = active && (await decodeSession(active.value, active.name, SESSION_SECRET, Date.now()));
  if (!session) return null;
  const { account, token } = session;
  return { email: account.email, name: account.name ?? "", proof: proofOfToken(token) };
}

/** The claims that the gateway takes, and never the time or another field of the token. */
function claimsOf({ provider, email_verified, xms_edov }: SignInProof) {
  return { provider, email_verified, xms_edov };
}

type Asked = { word: typeof JOIN_OFF | typeof COULD_NOT_CHECK | typeof SIGN_IN_AGAIN } | { body: Record<string, unknown> };

/**
 * One call of the gateway. A 404 is a flag that is off. Each other answer that is
 * not a 200, a network fault and a body that we cannot read are one word, "could
 * not check". It asks nothing with the flag off here.
 *
 * With no proof the press asks nothing. The list asks with empty claims, when the
 * session has an address (SGN-4d-2). This side does not know `DOMAIN_JOIN_ORGS`,
 * and the gateway answers 404 before it reads the claims. So "sign in again" shows
 * only where a new sign-in can help. Empty claims are no proof: the gateway then
 * says `sign-in-again` and names nobody (`landing.proof_refusal`).
 */
async function ask(
  who: JoinSession,
  send: (headers: Record<string, string>, landing: Partial<ReturnType<typeof claimsOf>>) => Promise<Response>,
  { withNoProof = false }: { withNoProof?: boolean } = {},
): Promise<Asked> {
  if (!landingIsOn(process.env)) return { word: JOIN_OFF };
  if (!who.proof && !(withNoProof && who.email)) return { word: SIGN_IN_AGAIN };
  try {
    const res = await send(
      headersActingAs(who.email, { "Content-Type": "application/json" }), who.proof ? claimsOf(who.proof) : {});
    if (res.status === 404) return { word: JOIN_OFF };
    const body: unknown = res.ok ? await res.json() : null;
    return body && typeof body === "object"
      ? { body: body as Record<string, unknown> }
      : { word: COULD_NOT_CHECK };
  } catch {
    return { word: COULD_NOT_CHECK };
  }
}

/** The four fields of a company, or null for a row that we cannot read. */
function companyOf(row: unknown): OpenCompany | null {
  const c = (row && typeof row === "object" ? row : {}) as Record<string, unknown>;
  const { id, name, owner, members } = c;
  return typeof id === "string" && typeof name === "string" && typeof owner === "string" &&
    typeof members === "number"
    ? { id, name, owner, members }
    : null;
}

/** The companies that this person can join by the mail domain. */
export async function companiesToJoin(who: JoinSession): Promise<CompaniesAnswer> {
  const asked = await ask(who, (headers, landing) =>
    gatewayFetch(`${GATEWAY_URL}/signin/companies`, {
      method: "POST",
      headers,
      body: JSON.stringify({ landing }),
      cache: "no-store",
      signal: AbortSignal.timeout(15_000),
    }), { withNoProof: true });
  if ("word" in asked) return { answer: asked.word };
  const { answer, companies } = asked.body;
  // With no proof the gateway has one word. This side never passes another one on.
  if (!who.proof && answer !== SIGN_IN_AGAIN) return { answer: COULD_NOT_CHECK };
  if (answer === "none" || answer === SIGN_IN_AGAIN) return { answer };
  const rows = Array.isArray(companies) ? companies.map(companyOf) : [];
  const read = rows.filter((c) => c !== null);
  // A row that we cannot read is a fault too: a short list would hide a company.
  if (answer !== "choose" || !read.length || read.length !== rows.length) {
    return { answer: COULD_NOT_CHECK };
  }
  return { answer, companies: read };
}

/**
 * The press on **Join**. The gateway may have written the join when the answer
 * is lost, and a second press then ends well. So nothing here tries again.
 */
export async function joinCompany(who: JoinSession, company: string): Promise<JoinAnswer> {
  const asked = await ask(who, (headers, landing) =>
    gatewayFetch(`${GATEWAY_URL}/signin/join`, {
      method: "POST",
      headers,
      body: JSON.stringify({ company, display_name: who.name.slice(0, 200), landing }),
      cache: "no-store",
      signal: AbortSignal.timeout(60_000),
    }));
  if ("word" in asked) return { join: asked.word };
  return { join: JOIN_WORDS.find((w) => w === asked.body.join) ?? COULD_NOT_CHECK };
}
