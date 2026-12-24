/**
 * POST /api/integrations/api/salesforce/connect — connect Salesforce with the
 * org's own External Client App (API-11, `project-docs/specs/api_connections.md`
 * §2.13).
 *
 * The gateway route (`POST /integrations/api/salesforce/connect`) needs
 * `integrations:manage`. It checks the My Domain host, gets a token, runs one
 * test read and saves the row. It answers the status.
 *
 * The rules, each with a case in `../route.test.ts`:
 *
 * 1. **Same origin only.** A connect that another site sends gets 403.
 * 2. **Three keys go upstream, each a short text.** `domain`, `client_id` and
 *    `client_secret`. Any other key is dropped. A missing key or a value of
 *    the wrong shape is 400 `bad_body` here, and the gateway gets no call.
 *    The gateway checks the host rule again.
 * 3. **No value comes back.** A refusal carries a short code only, so no
 *    answer of this route holds the secret. A 404 with no code reads
 *    `not_available`.
 */
import { NextRequest, NextResponse } from "next/server";
import { sameOrigin } from "@/lib/accountsServer";
import { GATEWAY_URL, gatewayFetch, gatewayHeaders, requireIdentity } from "@/lib/gateway";

export const dynamic = "force-dynamic";

const CONNECT_TIMEOUT_MS = 30_000;
const NO_STORE = { "Cache-Control": "no-store" };
const CODE = /^[a-z0-9_]{1,40}$/;
/** A client id or a secret: 8 to 512 printable ASCII characters, no space. */
const CLIENT_TEXT = /^[\x21-\x7e]{8,512}$/;
/** The host as the admin types it. The gateway holds the one rule. */
const DOMAIN = /^[\x20-\x7e]{1,300}$/;

function refuse(detail: string, status: number): NextResponse {
  return NextResponse.json({ detail }, { status, headers: NO_STORE });
}

function refusalCode(body: unknown, status: number): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string" && CODE.test(detail)) return detail;
  if (status === 404) return "not_available";
  return "failed";
}

export async function POST(req: NextRequest): Promise<NextResponse> {
  const me = await requireIdentity();
  if (me instanceof NextResponse) return me;
  if (!sameOrigin(req)) return refuse("cross_origin", 403);
  const sent = (await req.json().catch(() => null)) as Record<string, unknown> | null;
  const domain = sent?.domain;
  const clientId = sent?.client_id;
  const secret = sent?.client_secret;
  if (
    typeof domain !== "string" ||
    !DOMAIN.test(domain) ||
    typeof clientId !== "string" ||
    !CLIENT_TEXT.test(clientId) ||
    typeof secret !== "string" ||
    !CLIENT_TEXT.test(secret)
  ) {
    return refuse("bad_body", 400);
  }
  let res: Response;
  try {
    res = await gatewayFetch(`${GATEWAY_URL}/integrations/api/salesforce/connect`, {
      method: "POST",
      headers: { ...(await gatewayHeaders()), "Content-Type": "application/json" },
      body: JSON.stringify({ domain, client_id: clientId, client_secret: secret }),
      redirect: "manual",
      cache: "no-store",
      signal: AbortSignal.timeout(CONNECT_TIMEOUT_MS),
    });
  } catch {
    return refuse("unreachable", 502);
  }
  if (res.type === "opaqueredirect" || res.status === 0 || (res.status >= 300 && res.status < 400)) {
    return refuse("failed", 502);
  }
  const body: unknown = await res.json().catch(() => null);
  if (!res.ok) return refuse(refusalCode(body, res.status), res.status);
  return NextResponse.json(body ?? {}, { headers: NO_STORE });
}
