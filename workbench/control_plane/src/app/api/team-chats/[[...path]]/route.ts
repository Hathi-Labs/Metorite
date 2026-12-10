/**
 * /api/team-chats/[[...path]]: Team chats (team_chats.md §7.2, TC-2b).
 *
 * Proxies the seven calls of Team chats to the gateway's /team-chats API, as
 * the signed-in member. An OPTIONAL catch-all, because the list and a new
 * group are the bare path.
 *
 * - GET    /api/team-chats                 the groups that the member sees
 * - POST   /api/team-chats                 add a group from a file (multipart)
 * - GET    /api/team-chats/search          search the messages
 * - GET    /api/team-chats/{id}/messages   one page of a group
 * - POST   /api/team-chats/{id}/import     add a later file (multipart)
 * - PATCH  /api/team-chats/{id}            the title, the readers, the period
 * - DELETE /api/team-chats/{id}            remove the group
 *
 * The gateway decides every rule: the flag, the right, who reads and the size.
 * A refusal is `{ detail: { code, message } }`, and this route passes it on.
 * An error of this route holds no URL, because a URL can hold the words of a
 * search.
 */
import { NextRequest, NextResponse } from "next/server";
import { GATEWAY_URL, gatewayFetch, gatewayHeaders, requireIdentity } from "@/lib/gateway";
import { refuseUnsafePath } from "@/lib/gatewayPath";

export const dynamic = "force-dynamic";

/** The gateway reads a whole file in the request (team_chats.md §5). */
const UPLOAD_MS = 180_000;
const CALL_MS = 30_000;

/** `MAX_BODY_BYTES` of the gateway's `routes/team_chats/upload.py`. */
const MAX_UPLOAD_BYTES = 30 * 1024 * 1024 + 512 * 1024;

type Ctx = { params: Promise<{ path?: string[] }> };
type Method = "GET" | "POST" | "PATCH" | "DELETE";

function refusal(status: number, code: string, message: string): NextResponse {
  return NextResponse.json({ detail: { code, message } }, { status });
}

function upstreamUrl(path: string[], req: NextRequest): string {
  // The bare path has NO slash at its end. With one the gateway answers a
  // redirect, and `gatewayFetch` follows none.
  const base = path.length
    ? `${GATEWAY_URL}/team-chats/${path.map(encodeURIComponent).join("/")}`
    : `${GATEWAY_URL}/team-chats`;
  const qs = req.nextUrl.searchParams.toString();
  return qs ? `${base}?${qs}` : base;
}

/** The bytes of an upload, with its boundary, or a refusal. */
async function upload(req: NextRequest): Promise<ArrayBuffer | NextResponse> {
  // With no Content-Length, `arrayBuffer()` would buffer a body of any size.
  const length = req.headers.get("content-length");
  if (length === null || !/^\d+$/.test(length)) {
    return refusal(411, "bad_form", "The upload did not arrive. Try again.");
  }
  if (Number(length) > MAX_UPLOAD_BYTES) {
    return refusal(413, "too_large", "The file is too large. Export the group without media.");
  }
  try {
    return await req.arrayBuffer();
  } catch {
    return refusal(400, "bad_form", "The upload did not arrive. Try again.");
  }
}

async function forward(method: Method, req: NextRequest, ctx: Ctx): Promise<NextResponse> {
  const me = await requireIdentity();
  if (me instanceof NextResponse) return me;
  const { path = [] } = await ctx.params;
  const refused = refuseUnsafePath(path);
  if (refused) return refused;

  const extra: Record<string, string> = {};
  let body: BodyInit | undefined;
  if (method === "POST") {
    const bytes = await upload(req);
    if (bytes instanceof NextResponse) return bytes;
    // Byte-exact, with the boundary of the browser.
    extra["Content-Type"] = req.headers.get("content-type") ?? "";
    body = Buffer.from(bytes);
  } else if (method === "PATCH") {
    extra["Content-Type"] = "application/json";
    body = await req.text();
  }

  try {
    const res = await gatewayFetch(upstreamUrl(path, req), {
      method,
      headers: await gatewayHeaders(extra),
      body,
      cache: "no-store",
      signal: AbortSignal.timeout(method === "POST" ? UPLOAD_MS : CALL_MS),
    });
    const answer = await res.json().catch(() => null);
    if (answer === null) {
      return refusal(res.ok ? 502 : res.status, "no_answer", "The server did not answer. Try again.");
    }
    return NextResponse.json(answer, { status: res.status });
  } catch (err) {
    if (method === "POST" && err instanceof Error && err.name === "TimeoutError") {
      // The import can still finish, so a retry gets the gateway's 409.
      return refusal(504, "timeout", "The import takes a long time. Look at the list in a minute.");
    }
    return refusal(502, "no_answer", "The server did not answer. Try again.");
  }
}

export async function GET(req: NextRequest, ctx: Ctx): Promise<NextResponse> {
  return forward("GET", req, ctx);
}

export async function POST(req: NextRequest, ctx: Ctx): Promise<NextResponse> {
  return forward("POST", req, ctx);
}

export async function PATCH(req: NextRequest, ctx: Ctx): Promise<NextResponse> {
  return forward("PATCH", req, ctx);
}

export async function DELETE(req: NextRequest, ctx: Ctx): Promise<NextResponse> {
  return forward("DELETE", req, ctx);
}
