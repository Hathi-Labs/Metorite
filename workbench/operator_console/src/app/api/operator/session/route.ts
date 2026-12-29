import { cookies } from "next/headers";
import { isStaff, STAFF_COOKIE, StaffUnconfigured } from "@/lib/staff";
import {
  SESSION_COOKIE,
  passphraseFallbackEnabled,
  usesSessions,
} from "@/lib/identity";
import { json, readJsonBody } from "@/lib/route";
import { WINDOW_MS, wrongStaffSecret } from "@/lib/staffLimit";
import {
  ConsoleUnconfigured,
  exchangeSession,
  readOperatorSession,
  revokeSession,
} from "@/lib/console";
import { proxyToConsole } from "@/lib/route";
import { tokenSource } from "@/lib/googleSignin";
import { dropTicket, isMoved, passkeyWord, WORDS } from "@/lib/passkeySignin";
import {
  COOKIE_OPTIONS,
  type IssuedSession,
  writeOperatorSession,
} from "@/lib/sessionCookie";

export const dynamic = "force-dynamic";

// A tab of before the flip runs the old script. That script writes its own words
// over each 403, and it prints the `detail` of each other status. So this is 409.
const moved = () => json(409, { detail: WORDS.moved });

// ⚠️ **The one route in this app that is deliberately ungated.** It is the
// door, so it cannot require what it issues. Its own body is the proof:
// either the shared passphrase (interim) or a Supabase access token the
// Console verifies with the issuer (CP-12f2).
//
// `identity.ts` chooses which. Both are here at once because the console has
// been live on the passphrase since 2026-08-22, and removing it before the
// owner has finished H-54 would lock the team out of a running console.

//: The cookie options and the session write live in `lib/sessionCookie.ts`,
//: so this door and the Google door (AROH-5) write one cookie the same way.

type Body = { secret?: string; access_token?: string };

// Anybody can post here, so a value that is not a string is no value. A number
// in `secret` was a 500 (task 7021).
async function readBody(request: Request): Promise<Body> {
  const raw = ((await readJsonBody(request)) ?? {}) as Record<string, unknown>;
  const words = (v: unknown) => (typeof v === "string" ? v : undefined);
  return { secret: words(raw.secret), access_token: words(raw.access_token) };
}

// GET → who am I, per the Console (method, actor, role). Always for the
// CALLER: the Console reads the operator from the session it was handed.
export async function GET(): Promise<Response> {
  return proxyToConsole((d) => readOperatorSession(d));
}

export async function POST(request: Request): Promise<Response> {
  const body = await readBody(request);
  const jar = await cookies();

  if (usesSessions()) {
    const accessToken = (body.access_token ?? "").trim();
    if (!accessToken) {
      // ⛔ **The back door — CP-12k**, OFF by default. A `secret` posted here
      // used to be a flat 400, and that is still the answer unless the owner
      // turned the fallback on. When they have, fall through to the interim
      // handler below, which is the SAME code the pre-identity path runs —
      // never a second copy of it.
      if (passphraseFallbackEnabled() && (body.secret ?? "").trim()) {
        return interimSignIn(body, jar);
      }
      return json(400, { error: "access_token is required" });
    }

    if (passkeyWord() !== "off") return moved();

    // ⚠️ **AROH-5: on a box that is not on Supabase, the browser never holds
    // a sign-in token** (review finding P3, 2026-11-28). The Google door swaps
    // its code for the ID token on this server (`api/operator/google`). So a
    // token posted here by a browser is a replay or a mistake, and the Console
    // must never see it.
    if (tokenSource() !== "supabase") {
      return json(400, { error: "this deployment signs in with Google" });
    }

    let result;
    try {
      result = await exchangeSession(accessToken);
    } catch (e) {
      if (e instanceof ConsoleUnconfigured) {
        return json(503, { error: "customer console is not configured" });
      }
      throw e;
    }

    // ⚠️ Relay the Console's refusal VERBATIM. It answers 401 for a token it
    // does not trust, 403 for somebody who is not an operator, and 503 for an
    // unconfigured box. Flattening those to one status would hide the only
    // signal that tells "sign in again" apart from "you are not staff".
    if (isMoved(result)) return moved();
    if (result.status !== 200) {
      return new Response(result.body, {
        status: result.status,
        headers: { "content-type": "application/json" },
      });
    }

    const issued = JSON.parse(result.body) as IssuedSession;
    writeOperatorSession(jar, issued);

    return json(200, { ok: true, operator: issued.operator });
  }

  // ── The interim path (F1, F2, F5 — all of them still true here) ──────────
  return interimSignIn(body, jar);
}

// The passphrase exchange, in ONE place.
//
// ⚠️ **Extracted rather than copied, and that is the point.** CP-12k lets this
// run while identity sign-in is on (the back door), so it now has two callers.
// A second copy would be a second passphrase rule, and the day one of them
// gained a rate limit or a length check the other would not have it.
async function interimSignIn(
  body: Body,
  jar: Awaited<ReturnType<typeof cookies>>,
): Promise<Response> {
  let ok: boolean;
  try {
    ok = isStaff(body.secret ?? null);
  } catch (e) {
    if (e instanceof StaffUnconfigured) {
      return json(503, {
        error: "operator console staff gate is not configured",
      });
    }
    throw e;
  }
  if (!ok) {
    // An empty field is not a guess, so it does not count.
    if (!(body.secret ?? "").trim() || !wrongStaffSecret()) {
      return json(401, { error: "invalid staff secret" });
    }
    const refusal = json(429, {
      error: "Too many wrong passphrases. Wait one minute.",
    });
    refusal.headers.set("Retry-After", String(WINDOW_MS / 1000));
    return refusal;
  }

  // ⚠️ The gate reads the session cookie FIRST (`lib/route.ts`). So an old one
  // beside a correct secret refused every page (OPC-ID-1, gap M15). A wrong
  // secret returned above, so it clears nothing.
  jar.delete(SESSION_COOKIE);
  dropTicket(jar);
  jar.set(STAFF_COOKIE, (body.secret ?? "").trim(), COOKIE_OPTIONS);
  return json(200, { ok: true });
}

// Sign out.
//
// ⚠️ On the session path this REVOKES the row before it clears the cookie,
// which is what makes sign-out mean something. The interim path can only ask
// the browser to forget a passphrase that stays valid for everybody — that is
// **F5**, and it is the difference the whole slice is for.
export async function DELETE(): Promise<Response> {
  const jar = await cookies();

  if (usesSessions()) {
    const token = jar.get(SESSION_COOKIE)?.value;
    if (token) {
      try {
        await revokeSession({ authToken: token });
      } catch (e) {
        if (!(e instanceof ConsoleUnconfigured)) throw e;
        // An unconfigured Console cannot revoke. Clearing the cookie is still
        // right, and the session expires on its own.
      }
    }
  }

  jar.delete(SESSION_COOKIE);
  jar.delete(STAFF_COOKIE);
  dropTicket(jar);
  return json(200, { ok: true });
}
