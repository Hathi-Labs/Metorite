/**
 * GET /api/auth/me
 *
 * The caller's identity and effective access, proxied from the gateway's
 * /auth/me. Every signed-in member calls this; it is what the sidebar filters
 * and the route guard checks against.
 *
 * A gateway that is down, or that answers a 5xx, returns 503. `resolveAccess`
 * reads that as "nobody answered", so the shell keeps what it last knew, and a
 * first load still renders with no access. It used to be a 200 of NO_ACCESS,
 * which reads as an ANSWER: a restart emptied every sidebar, and it drew the
 * whole app around a person who is in no company (task 6025).
 *
 * A caller with NO session gets the same NO_ACCESS, and this is the one route
 * where that matters more than the 401 the others return. It previously
 * forwarded the bearer alone, so the gateway answered as the service principal
 * and an anonymous request received `email: "system:internal"` with `*` — the
 * shell then rendered every nav pane to a signed-out visitor. Answering
 * "nobody, and nothing" is both truthful and what the shell wants: this route
 * is asked *whether* to render a signed-in UI, so it must be able to say no.
 */
import { NextResponse } from "next/server";
import { GATEWAY_URL, currentIdentity, headersActingAs, gatewayFetch } from "@/lib/gateway";
import { NO_ACCESS, type Access } from "@/lib/access";

export const dynamic = "force-dynamic";

export async function GET(): Promise<NextResponse> {
  const me = await currentIdentity();
  if (!me) return NextResponse.json(NO_ACCESS, { status: 200 });
  try {
    const res = await gatewayFetch(`${GATEWAY_URL}/auth/me`, {
      headers: headersActingAs(me.email),
      cache: "no-store",
      signal: AbortSignal.timeout(8000),
    });
    // A 5xx is "try again", never "nobody" (2026-10-07). The gateway answers
    // 503 when the identity read timed out waiting for a database connection,
    // and a proxy answers 502 while the gateway restarts.
    // A 200 of NO_ACCESS here is authoritative to `resolveAccess`, so a live
    // member lost every pane. Passed on, it reads as `unavailable`, and the
    // shell keeps what it last knew.
    if (res.status >= 500) return unavailable(res.headers.get("Retry-After"));
    if (!res.ok) return NextResponse.json(NO_ACCESS, { status: 200 });
    const body = (await res.json()) as Record<string, unknown>;
    const notice = trialNoticeHidden() ? ({ trial_notice_hidden: true } satisfies Partial<Access>) : {};
    return NextResponse.json({ ...body, ...notice });
  } catch {
    // No connection, a timeout, or a body that does not parse.
    return unavailable(null);
  }
}

/**
 * Task 6959: a deployment that everybody uses for free hides the trial notice.
 * Read at request time, so a change needs a restart of the workbench and no
 * build. Only the exact value `true` hides it.
 */
function trialNoticeHidden(): boolean {
  return process.env.TRIAL_NOTICE_HIDDEN?.trim() === "true";
}

function unavailable(retryAfter: string | null): NextResponse {
  return NextResponse.json(
    { detail: "unavailable" },
    { status: 503, headers: { "Retry-After": retryAfter ?? "2" } },
  );
}
