/**
 * GET /api/admin/usage/members.csv → gateway `GET /admin/usage/members.csv`.
 *
 * ORG-USAGE-2c (task 6260, `launch_surface.md` §12.8, ORG-USAGE-2 item 2).
 * The CSV of the usage report. The browser never goes to the gateway
 * (`user_management_contract.md` R1), so this route relays the file.
 *
 * Why a route file, when `/api/admin/[...path]` forwards `/admin/*`: that
 * catch-all goes through `proxyToGateway`, which decodes the body as text and
 * keeps only `Content-Type`. A decode strips the BOM, and the file name is in
 * `Content-Disposition`. Next resolves this static segment first, so the
 * catch-all does not change.
 *
 * What it does:
 *
 * - It forwards `start` and `end` only. No other parameter reaches the
 *   gateway, so no request input names an org or a person (R5).
 * - It relays the gateway's status, `Content-Type`, `Content-Disposition` and
 *   `X-Export-Rows`, and the bytes as they are (`src/lib/export.test.ts`).
 *   A 422 or a 403 stays JSON, so the page can show the reason.
 * - It sets `Cache-Control: no-store`. The file holds the counts of people.
 * - It adds no authorization of its own. The gateway holds the gates: the
 *   flag, the admin floor and `admin:audit:read`. This route only needs a
 *   signed-in member, through the session idiom of `@/lib/gateway`.
 *
 * Chat parity: EXEMPT, kind `download` (`acb_skills/chat_parity.py`).
 * Fences: `route.test.ts` beside this file, and `src/lib/export.test.ts`.
 */
import { NextResponse, type NextRequest } from "next/server";
import { GATEWAY_URL, gatewayFetch, gatewayHeaders, requireIdentity } from "@/lib/gateway";
import { fileHeaders } from "@/lib/fileHeaders";

export const dynamic = "force-dynamic";

/** The only query parameters that reach the gateway. */
const FORWARDED = ["start", "end"] as const;

function upstreamQuery(req: NextRequest): string {
  const out = new URLSearchParams();
  for (const key of FORWARDED) {
    const value = req.nextUrl.searchParams.get(key);
    if (value !== null) out.set(key, value);
  }
  const qs = out.toString();
  return qs ? `?${qs}` : "";
}

export async function GET(req: NextRequest): Promise<NextResponse> {
  const me = await requireIdentity();
  if (me instanceof NextResponse) return me;
  try {
    const res = await gatewayFetch(`${GATEWAY_URL}/admin/usage/members.csv${upstreamQuery(req)}`, {
      headers: await gatewayHeaders(),
      cache: "no-store",
      signal: AbortSignal.any([req.signal, AbortSignal.timeout(60_000)]),
    });
    // Bytes, never a string: a UTF-8 decode strips the BOM (AGENTS.md).
    const buf = await res.arrayBuffer();
    const headers: Record<string, string> = { "Cache-Control": "no-store" };
    if (buf.byteLength === 0) return new NextResponse(null, { status: res.status, headers });
    headers["Content-Type"] = res.headers.get("content-type") ?? "application/json";
    const disposition = res.headers.get("content-disposition");
    if (disposition) headers["Content-Disposition"] = disposition;
    const exportRows = res.headers.get("x-export-rows");
    if (exportRows) headers["X-Export-Rows"] = exportRows;
    const noSniff = res.headers.get("x-content-type-options");
    if (noSniff) headers["X-Content-Type-Options"] = noSniff;
    return new NextResponse(buf, { status: res.status, headers: fileHeaders(headers) });
  } catch {
    return NextResponse.json(
      { detail: "Gateway unreachable." },
      { status: 502, headers: { "Cache-Control": "no-store" } },
    );
  }
}
