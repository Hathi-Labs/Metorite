/**
 * GET /api/integrations/mcp/[name]/oauth/client — the form of the company's
 * own OAuth client of one MCP server (WS-54 IN-8e, task 4595).
 *
 * Spec: `project-docs/specs/integrations_console.md` §3.6.12. The gateway
 * route (`GET /integrations/mcp/{name}/oauth/client`) needs
 * `integrations:manage`, runs discovery and answers `{redirect_uri,
 * client_id, has_secret, token_host, error}`. It never answers a secret. With
 * `MCP_OAUTH_ENABLED` or `MCP_OAUTH_OWN_CLIENT_ORGS` off it answers 404, and
 * so does this route. The console then draws the Connect dialog as before.
 *
 * The rules, each with a case in `route.test.ts`:
 *
 * 1. **Nothing goes upstream but the name.** The org and the member come
 *    from the session at the gateway (R5, R11). The name goes through
 *    `refuseBadSegment`. No query and no body go upstream.
 * 2. **Same origin only.** A read that another site sends gets 403.
 * 3. **Only the five fields come back**, each of its own type. Any other key
 *    stays behind, so a gateway fault cannot leak a secret through here. A
 *    `redirect_uri` that is not `https` is a 502.
 * 4. **A refusal carries a short code**, as the start route does. A gateway
 *    3xx is a 502.
 */
import { NextRequest, NextResponse } from "next/server";
import { refuseBadSegment } from "@/app/api/integrations/safeSegment";
import { sameOrigin } from "@/lib/accountsServer";
import { GATEWAY_URL, gatewayFetch, gatewayHeaders, requireIdentity } from "@/lib/gateway";

export const dynamic = "force-dynamic";

const FORM_TIMEOUT_MS = 30_000;
const NO_STORE = { "Cache-Control": "no-store" };
const CODE = /^[a-z0-9_]{1,40}$/;
const MAX_CHARS = 4096;

function refuse(detail: string, status: number): NextResponse {
  return NextResponse.json({ detail }, { status, headers: NO_STORE });
}

function refusalCode(body: unknown, status: number): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string" && CODE.test(detail)) return detail;
  if (status === 404) return "not_available";
  return "failed";
}

/** A short text field, or "" for anything else. */
function text(value: unknown): string {
  return typeof value === "string" && value.length <= MAX_CHARS ? value : "";
}

/** The five fields of the form, or null when the answer is not one. */
function form(raw: unknown): Record<string, string | boolean> | null {
  if (!raw || typeof raw !== "object") return null;
  const r = raw as Record<string, unknown>;
  const uri = text(r.redirect_uri);
  if (!uri.startsWith("https://")) return null;
  const error = text(r.error);
  return {
    redirect_uri: uri,
    client_id: text(r.client_id),
    has_secret: r.has_secret === true,
    token_host: text(r.token_host),
    error: CODE.test(error) ? error : "",
  };
}

export async function GET(
  req: NextRequest,
  { params }: { params: Promise<{ name: string }> },
): Promise<NextResponse> {
  const me = await requireIdentity();
  if (me instanceof NextResponse) return me;
  if (!sameOrigin(req)) return refuse("cross_origin", 403);
  const { name } = await params;
  const bad = refuseBadSegment(name);
  if (bad) return bad;

  let res: Response;
  try {
    res = await gatewayFetch(
      `${GATEWAY_URL}/integrations/mcp/${encodeURIComponent(name)}/oauth/client`,
      {
        method: "GET",
        headers: await gatewayHeaders(),
        redirect: "manual",
        cache: "no-store",
        signal: AbortSignal.timeout(FORM_TIMEOUT_MS),
      },
    );
  } catch {
    return refuse("unreachable", 502);
  }
  if (res.type === "opaqueredirect" || res.status === 0 || (res.status >= 300 && res.status < 400)) {
    return refuse("failed", 502);
  }
  const body: unknown = await res.json().catch(() => null);
  if (!res.ok) return refuse(refusalCode(body, res.status), res.status);
  const out = form(body);
  if (out === null) return refuse("failed", 502);
  return NextResponse.json(out, { headers: NO_STORE });
}
