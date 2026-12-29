import { cookies } from "next/headers";
import { usesSessions } from "@/lib/identity";
import {
  FLOW_COOKIE,
  FLOW_COOKIE_OPTIONS,
  authorizeUrl,
  flowCookieValue,
  googleConfig,
  newFlow,
} from "@/lib/googleSignin";
import { passkeyWord, WORDS } from "@/lib/passkeySignin";
import { json } from "@/lib/route";

export const dynamic = "force-dynamic";

// Step 1 of the Google door (AROH-5). `lib/googleSignin.ts` explains the flow.
//
// ⚠️ **This route is deliberately ungated, like the session route**, because
// the person has no session yet. It grants nothing: it sets a random `state` and a PKCE verifier in a
// cookie, and sends the browser to Google. Only the callback can mint a
// session, and only after the Console accepts Google's signed token.
//
// ⚠️ **Dark unless `OPERATOR_TOKEN_SOURCE=google`.** On any other box
// `googleConfig()` is `null`, and this answers 404, the same as before the
// route existed.
export async function GET(): Promise<Response> {
  const cfg = googleConfig();
  if (!cfg || !usesSessions()) {
    return json(404, { error: "not found" });
  }
  if (passkeyWord() !== "off") {
    const location = `${cfg.origin}/login?error=${encodeURIComponent(WORDS.moved)}`;
    return new Response(null, { status: 303, headers: { location, "cache-control": "no-store" } });
  }
  const flow = newFlow();
  const jar = await cookies();
  jar.set(FLOW_COOKIE, flowCookieValue(flow), FLOW_COOKIE_OPTIONS);
  return new Response(null, {
    status: 303,
    headers: { location: authorizeUrl(cfg, flow), "cache-control": "no-store" },
  });
}
