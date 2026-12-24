/**
 * The one relay of the pairing routes (LNK-4). `lookup/route.ts` and
 * `approve/route.ts` call it.
 *
 * 1. The body goes to the gateway as the browser sent it. The org and the
 *    member come from the session at the gateway (R5). The browser names none.
 * 2. A refusal carries only the short fields that the console draws: the
 *    code, the domains, the notice version and the permission. Never a
 *    gateway text, so no echo of a typed code can leave.
 * 3. `Retry-After` of a 429 passes on, so the form can name the wait.
 */
import { NextRequest, NextResponse } from "next/server";
import { sameOrigin } from "@/lib/accountsServer";
import { GATEWAY_URL, gatewayFetch, gatewayHeaders, requireIdentity } from "@/lib/gateway";

const NO_STORE = { "Cache-Control": "no-store" };
const SAFE_KEYS = ["code", "domain", "org_domain", "notice_version", "permission"] as const;

/** The short fields of an object `detail`, or an empty object. */
export function safeDetail(body: unknown): Record<string, string> {
  const detail = (body as { detail?: unknown } | null)?.detail;
  const out: Record<string, string> = {};
  if (detail && typeof detail === "object") {
    for (const key of SAFE_KEYS) {
      const value = (detail as Record<string, unknown>)[key];
      if (typeof value === "string" && value.length <= 253) out[key] = value;
    }
  }
  return out;
}

export async function relayPair(req: NextRequest, path: "lookup" | "approve"): Promise<NextResponse> {
  const me = await requireIdentity();
  if (me instanceof NextResponse) return me;
  if (!sameOrigin(req)) return NextResponse.json({ detail: { code: "cross_origin" } }, { status: 403, headers: NO_STORE });
  const text = await req.text();
  if (text.length > 8192) return NextResponse.json({ detail: { code: "too_large" } }, { status: 413, headers: NO_STORE });
  let res: Response;
  try {
    res = await gatewayFetch(`${GATEWAY_URL}/integrations/connectors/pair/${path}`, {
      method: "POST",
      headers: await gatewayHeaders({ "Content-Type": "application/json" }),
      body: text,
      redirect: "manual",
      cache: "no-store",
      signal: AbortSignal.timeout(15_000),
    });
  } catch {
    return NextResponse.json({ detail: { code: "unreachable" } }, { status: 502, headers: NO_STORE });
  }
  if (res.status === 0 || (res.status >= 300 && res.status < 400)) {
    return NextResponse.json({ detail: { code: "failed" } }, { status: 502, headers: NO_STORE });
  }
  const body: unknown = await res.json().catch(() => null);
  if (!res.ok) {
    const headers: Record<string, string> = { ...NO_STORE };
    const wait = res.headers.get("Retry-After");
    if (wait && /^\d{1,6}$/.test(wait)) headers["Retry-After"] = wait;
    return NextResponse.json({ detail: safeDetail(body) }, { status: res.status, headers });
  }
  return NextResponse.json(body ?? {}, { status: res.status, headers: NO_STORE });
}
