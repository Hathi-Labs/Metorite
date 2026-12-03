/**
 * The one upstream call of the repository BFF routes (WS-SF SF-7a, task 4380),
 * in the shape of `app/api/integrations/github/app/start/route.ts`.
 *
 * Server only. The member and the org come from the session at the gateway
 * (R5). A refusal carries a short code or one of the known sentences of
 * `githubRepos.ts`, and never other upstream text.
 */
import { NextResponse } from "next/server";
import { GATEWAY_URL, gatewayFetch, gatewayHeaders } from "@/lib/gateway";
import { GATEWAY_DETAILS } from "@/lib/githubRepos";

/** GitHub answers the repository list page by page. */
const TIMEOUT_MS = 30_000;
const NO_STORE = { "Cache-Control": "no-store" };
const CODE = /^[a-z0-9_]{1,40}$/;

export function refuseRepoCall(detail: string, status: number): NextResponse {
  return NextResponse.json({ detail }, { status, headers: NO_STORE });
}

/** Send one call to the gateway. `accept` checks the body of a 2xx. */
export async function relayRepoCall(
  path: string,
  init: { method: "GET" | "PUT"; body?: string },
  accept: (body: unknown) => boolean,
): Promise<NextResponse> {
  let res: Response;
  try {
    res = await gatewayFetch(
      `${GATEWAY_URL}${path}`,
      {
        method: init.method,
        headers: {
          ...(await gatewayHeaders()),
          ...(init.body ? { "Content-Type": "application/json" } : {}),
        },
        body: init.body,
        redirect: "manual",
        cache: "no-store",
        signal: AbortSignal.timeout(TIMEOUT_MS),
      },
      init.method === "GET" ? undefined : { retry: false },
    );
  } catch {
    return refuseRepoCall("unreachable", 502);
  }
  if (res.type === "opaqueredirect" || res.status === 0 || (res.status >= 300 && res.status < 400)) {
    return refuseRepoCall("failed", 502);
  }
  const body: unknown = await res.json().catch(() => null);
  if (!res.ok) {
    const detail = (body as { detail?: unknown } | null)?.detail;
    if (typeof detail === "string" && (CODE.test(detail) || GATEWAY_DETAILS.includes(detail))) {
      return refuseRepoCall(detail, res.status);
    }
    return refuseRepoCall(res.status === 404 ? "not_available" : "failed", res.status);
  }
  if (!accept(body)) return refuseRepoCall("failed", 502);
  return NextResponse.json(body, { headers: NO_STORE });
}
