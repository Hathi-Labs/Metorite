import { cookies } from "next/headers";
import { usesSessions } from "@/lib/identity";
import {
  FLOW_COOKIE,
  FLOW_COOKIE_PATH,
  type GoogleConfig,
  exchangeCode,
  googleConfig,
  readFlowCookie,
  stateMatches,
} from "@/lib/googleSignin";
import { ConsoleUnconfigured, exchangeSession } from "@/lib/console";
import { isMoved, passkeyWord, WORDS } from "@/lib/passkeySignin";
import { json } from "@/lib/route";
import { type IssuedSession, writeOperatorSession } from "@/lib/sessionCookie";

export const dynamic = "force-dynamic";

// Steps 2 to 4 of the Google door (AROH-5). `lib/googleSignin.ts` explains
// the flow.
//
// ⚠️ **This route is deliberately ungated.** It is the door: the person has
// no session until it writes one, and only a 200 from the Console does that.
//
// ⚠️ **Every failure goes back to the login page and admits nobody.** A wrong
// or missing `state`, a missing code, a token endpoint that refuses, and a
// Console that refuses all end on `/login?error=…`. Only a 200 from the
// Console writes the session cookie.
//
// ⚠️ **The flow cookie is spent on EVERY answer**, success or not. A `state`
// that verified once must never verify twice.

function back(cfg: GoogleConfig, target: string): Response {
  return new Response(null, {
    status: 303,
    headers: { location: `${cfg.origin}${target}`, "cache-control": "no-store" },
  });
}

function toLogin(cfg: GoogleConfig, message: string): Response {
  return back(cfg, `/login?error=${encodeURIComponent(message)}`);
}

export async function GET(request: Request): Promise<Response> {
  const cfg = googleConfig();
  if (!cfg || !usesSessions()) {
    return json(404, { error: "not found" });
  }

  const jar = await cookies();
  const flow = readFlowCookie(jar.get(FLOW_COOKIE)?.value);
  // Spend it first. `delete` alone would clear the cookie on path `/`, and
  // this one lives on the flow path.
  jar.set(FLOW_COOKIE, "", { path: FLOW_COOKIE_PATH, maxAge: 0 });

  // The new sign-in is on in this app. The Console can still have it off, and
  // then its 200 would open a session with no passkey.
  if (passkeyWord() !== "off") return toLogin(cfg, WORDS.moved);

  const params = new URL(request.url).searchParams;
  if (params.get("error")) {
    return toLogin(cfg, "The Google sign-in was cancelled or refused. Try again.");
  }
  if (!flow || !stateMatches(flow.state, params.get("state"))) {
    return toLogin(cfg, "The sign-in expired or did not start here. Try again.");
  }
  const code = params.get("code");
  if (!code) {
    return toLogin(cfg, "Google did not return a sign-in code. Try again.");
  }

  const idToken = await exchangeCode(cfg, code, flow.verifier);
  if (!idToken) {
    return toLogin(cfg, "Google did not return a token. Try again.");
  }

  let result;
  try {
    result = await exchangeSession(idToken);
  } catch (e) {
    if (e instanceof ConsoleUnconfigured) {
      return toLogin(cfg, "The customer console is not configured.");
    }
    throw e;
  }

  if (isMoved(result)) return toLogin(cfg, WORDS.moved);
  if (result.status !== 200) {
    // The same split as `login/callback/page.tsx`: 403 is "not an operator",
    // and every other status is a sign-in the Console could not trust.
    if (result.status === 403) {
      return toLogin(
        cfg,
        "You are not on the operator registry. Ask an admin to add you.",
      );
    }
    let detail = `Sign-in failed (${result.status}).`;
    try {
      const body = JSON.parse(result.body) as { detail?: unknown };
      if (typeof body.detail === "string" && body.detail) detail = body.detail;
    } catch {
      // Keep the status line.
    }
    return toLogin(cfg, detail);
  }

  writeOperatorSession(jar, JSON.parse(result.body) as IssuedSession);
  return back(cfg, "/");
}
