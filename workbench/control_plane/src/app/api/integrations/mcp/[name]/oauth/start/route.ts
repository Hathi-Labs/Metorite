/**
 * POST /api/integrations/mcp/[name]/oauth/start — start the OAuth consent of
 * one MCP server (WS-54 IN-8c, D98).
 *
 * Spec: `project-docs/specs/integrations_console.md` §3.6.4 and §3.6.9. The
 * gateway route (`POST /integrations/mcp/{name}/oauth/start`, IN-8a) needs
 * `integrations:manage`, signs the state, keeps the PKCE verifier in Redis
 * and answers `{url}`, the consent URL of the provider. With
 * `MCP_OAUTH_ENABLED` off it answers 404, and so does this route.
 *
 * The rules, each with a case in `route.test.ts`:
 *
 * 1. **Only the client goes upstream** (IN-8e, §3.6.12). The org and the
 *    member come from the session at the gateway (R5, R11). The request
 *    names the server in the path only, through `refuseBadSegment`. A body
 *    passes on only its keys `client_id`, `client_secret` and `token_host`,
 *    and a body with none of them sends no body. A body over 4096 bytes, or
 *    one that is not a JSON object, gets 400 `bad_client`. The gateway
 *    checks each value.
 * 2. **Same origin only.** A start that another site sends gets 403
 *    (`sameOrigin`, as the agent-connection DELETE routes do).
 * 3. **The URL comes from the gateway, whole.** This route builds no URL and
 *    takes no redirect target from the browser. It passes on the gateway's
 *    `url` only when it is an absolute `https` URL with no user and no
 *    password. Any other answer is a 502. So the route can never become an
 *    open redirect.
 * 4. **A refusal carries a short code.** The gateway's `detail` passes when it
 *    looks like a code, and a 404 that does not (the flag is off) reads
 *    `not_available`. A gateway 3xx is a 502.
 * 5. **Nothing logs the answer or the body.** The consent URL holds the
 *    state, and the body can hold a client secret.
 */
import { NextRequest, NextResponse } from "next/server";
import { refuseBadSegment } from "@/app/api/integrations/safeSegment";
import { sameOrigin } from "@/lib/accountsServer";
import { GATEWAY_URL, gatewayFetch, gatewayHeaders, requireIdentity } from "@/lib/gateway";

export const dynamic = "force-dynamic";

const START_TIMEOUT_MS = 30_000;
const NO_STORE = { "Cache-Control": "no-store" };
const CODE = /^[a-z0-9_]{1,40}$/;
const MAX_URL_CHARS = 4096;
/** IN-8e: the most bytes of a body, as the gateway reads it. */
const MAX_BODY_BYTES = 4096;
/** IN-8e: the only keys that go upstream. */
const CLIENT_KEYS = ["client_id", "client_secret", "token_host"] as const;

function refuse(detail: string, status: number): NextResponse {
  return NextResponse.json({ detail }, { status, headers: NO_STORE });
}

/** The consent URL when it is safe to send a browser there, else null. */
function safeConsentUrl(raw: unknown): string | null {
  if (typeof raw !== "string" || raw.length > MAX_URL_CHARS) return null;
  let url: URL;
  try {
    url = new URL(raw);
  } catch {
    return null;
  }
  if (url.protocol !== "https:" || !url.hostname || url.username || url.password) return null;
  return url.toString();
}

/**
 * IN-8e: the upstream body, from the three client keys only. `null` sends no
 * body. A string is the refusal code of a body that this route cannot pass.
 */
async function clientBody(req: NextRequest): Promise<string | null | { refused: string }> {
  const declared = Number(req.headers.get("content-length") ?? "0");
  if (declared > MAX_BODY_BYTES) return { refused: "bad_client" };
  const raw = await req.text().catch(() => "");
  if (!raw) return null;
  if (new TextEncoder().encode(raw).length > MAX_BODY_BYTES) return { refused: "bad_client" };
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return { refused: "bad_client" };
  }
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return { refused: "bad_client" };
  const source = parsed as Record<string, unknown>;
  const picked: Record<string, unknown> = {};
  for (const key of CLIENT_KEYS) {
    if (Object.prototype.hasOwnProperty.call(source, key)) picked[key] = source[key];
  }
  return Object.keys(picked).length ? JSON.stringify(picked) : null;
}

/** The short code of a gateway refusal. */
function refusalCode(body: unknown, status: number): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string" && CODE.test(detail)) return detail;
  if (status === 404) return "not_available";
  return "failed";
}

export async function POST(
  req: NextRequest,
  { params }: { params: Promise<{ name: string }> },
): Promise<NextResponse> {
  const me = await requireIdentity();
  if (me instanceof NextResponse) return me;
  if (!sameOrigin(req)) return refuse("cross_origin", 403);
  const { name } = await params;
  const bad = refuseBadSegment(name);
  if (bad) return bad;
  const client = await clientBody(req);
  if (client !== null && typeof client === "object") return refuse(client.refused, 400);

  let res: Response;
  try {
    const headers: Record<string, string> = { ...(await gatewayHeaders()) };
    if (client !== null) headers["Content-Type"] = "application/json";
    res = await gatewayFetch(
      `${GATEWAY_URL}/integrations/mcp/${encodeURIComponent(name)}/oauth/start`,
      {
        method: "POST",
        headers,
        ...(client !== null ? { body: client } : {}),
        redirect: "manual",
        cache: "no-store",
        signal: AbortSignal.timeout(START_TIMEOUT_MS),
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
  const url = safeConsentUrl((body as { url?: unknown } | null)?.url);
  if (url === null) return refuse("failed", 502);
  return NextResponse.json({ url }, { headers: NO_STORE });
}
