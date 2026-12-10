/**
 * GET/POST/PUT/PATCH/DELETE /api/studio and /api/studio/[…path]
 *
 * Proxies the AI Studio requests to the FastAPI gateway /studio/* — the
 * browser talks to the Next.js server, which forwards authenticated requests
 * via the shared gateway helper (internal bearer + user identity).
 *
 * A copy of the workflows proxy for the prefix `/studio`, with PATCH added
 * for the skill state route (STU-F2b). It adds no identity and no path rule:
 * the gateway holds the real checks (the member, the feature, the
 * STUDIO_ORGS switch and the org of the bound session).
 *
 * J7-UI: a PUT to `settings/code` also forwards the `If-Match` header.
 * STU-E3-2a: a same-origin POST to `apps/<id>/actions/<action>` also reads
 * the view header (`STUDIO_VIEW_HEADER`). With a view id of the manifest grammar, the proof is `v2`
 * and signs the view, and the view goes on to the gateway
 * (`studioDirectHeaders`). These two are the only headers of the browser that
 * it forwards.
 *
 * STU-B2c-1: for a POST to `apps/<id>/actions/<action>` ONLY, it adds the
 * direct proof that `studioDirectHeaders` signs for the signed-in member. A
 * member's own Save is the approval of a write, and the gateway door checks the
 * proof. No other browser header reaches the gateway. It forwards `Retry-After`, so
 * a 503 of a busy org keeps its wait.
 *
 * STU-CF-R3 A2: it also signs a POST to `apps/<id>/screen/writes`, the direct writes of a custom
 * screen, with a `v1` proof and no view. The parent page of the screen sends it only after a click of
 * the viewer. The gateway answers 404 while `STUDIO_SCREEN_SDK_ORGS` leaves the org out.
 *
 * STU-CF-R3 C: it signs a POST to `apps/<id>/screen/ai`, the one AI call of a custom screen, in the
 * same way. The gateway answers 404 while `STUDIO_SCREEN_AI_ORGS` or `STUDIO_SCREEN_SDK_ORGS` leaves
 * the org out.
 *
 * STU-CF-R3 D: it signs a POST to `apps/<id>/screen/files`, the file upload of a custom screen, in the
 * same way. That one path passes its body as BYTES, and every other path keeps the JSON parse. The
 * BFF reads at most `SCREEN_FILE_MAX_BYTES` (`readCappedBody`): a `Content-Length` over the cap, or a
 * stream past it, gets 413 `file_too_large`, and the gateway is never called. The gateway caps the
 * size again and decides the type by the magic bytes.
 *
 * STU-L1c D1: it signs NO call whose query holds the key `ask` or the key
 * `request_id`, with any value (`askedCall`). It still forwards the query. So the
 * gateway treats the call as delegated (a card, B2c-2a), or refuses it with
 * `approval_required`. A member's own Save holds neither key, so it keeps the proof.
 *
 * ⚠️ It signs only a request from a page of this ORIGIN (`sameOrigin`). The
 * session cookie is `SameSite=Lax`, so a page of another host of the same site
 * can make the browser send this POST. Such a POST goes on unsigned, and the
 * gateway answers 403 `approval_required`.
 */
import { NextRequest, NextResponse } from "next/server";
import { sameOrigin } from "@/lib/accountsServer";
import {
  GATEWAY_URL,
  gatewayHeaders,
  requireIdentity,
  gatewayFetch,
  studioDirectHeaders,
  STUDIO_VIEW_HEADER,
} from "@/lib/gateway";
import { refuseUnsafePath } from "@/lib/gatewayPath";
import {
  FILE_TOO_LARGE_CODE,
  FILE_TOO_LARGE_SENTENCE,
  SCREEN_FILE_MAX_BYTES,
  readCappedBody,
} from "@/lib/studio/screenUpload";

export const dynamic = "force-dynamic";

function buildUpstreamUrl(path: string[], req: NextRequest): string {
  const base =
    path.length > 0
      ? `${GATEWAY_URL}/studio/${path.join("/")}`
      : `${GATEWAY_URL}/studio`;
  const qs = req.nextUrl.searchParams.toString();
  return qs ? `${base}?${qs}` : base;
}

/**
 * STU-LOGO (task 5588). True for `packages/<id>/logo`, the one path whose PUT
 * body is the bytes of an image and no JSON, and whose GET answer is a PNG.
 */
function isLogoPath(path: string[]): boolean {
  return path.length === 3 && path[0] === "packages" && path[2] === "logo";
}

/**
 * STU-CF-R3 D (task 5549). True for `apps/<id>/screen/files`, the one POST path whose body is the
 * bytes of a file and no JSON. The match is strict, as in `studioActionPath`.
 */
function isScreenFilePath(path: string[]): boolean {
  return path.length === 4 && path[0] === "apps" && path[2] === "screen" && path[3] === "files";
}

/**
 * The `If-Match` of the code setting write (J7-UI). The gateway answers 412
 * when the list moved since the admin read it (J7a). Dropped here, that check
 * could never fire from the browser. The path is exact, so no other Studio call
 * takes this header. The view of a form submit (STU-E3-2a) is the one other
 * header of the browser, and only `studioDirectHeaders` sends it on.
 */
function ifMatchOf(method: string, path: string[], req: NextRequest): Record<string, string> {
  const token = req.headers.get("if-match");
  const code = path.length === 2 && path[0] === "settings" && path[1] === "code";
  return method === "PUT" && code && token ? { "If-Match": token } : {};
}

/**
 * STU-L1c D1. True when the query names the ask marker or a request, with any value.
 * Such a call asks for a card or spends one, so the proxy must not make it direct.
 * `URLSearchParams` decodes each key as the gateway does, so `a%73k` counts too.
 */
function askedCall(req: NextRequest): boolean {
  const q = req.nextUrl.searchParams;
  return q.has("ask") || q.has("request_id");
}

async function forward(
  method: "GET" | "POST" | "PUT" | "PATCH" | "DELETE",
  req: NextRequest,
  params: Promise<{ path?: string[] }>
): Promise<NextResponse> {
  // Guarded here rather than in each verb: all five delegate to this, and
  // `gatewayHeaders` throwing inside the try below would surface as a 502,
  // which tells an unauthenticated caller the gateway is down rather than
  // that they are not signed in.
  const me = await requireIdentity();
  if (me instanceof NextResponse) return me;

  const { path = [] } = await params;
  const refused = refuseUnsafePath(path);
  if (refused) return refused;
  const upstream = buildUpstreamUrl(path, req);
  try {
    const init: RequestInit = {
      method,
      headers: {
        ...(await gatewayHeaders(
          method === "GET" || method === "DELETE"
            ? {}
            : { "Content-Type": "application/json" }
        )),
        ...(sameOrigin(req) && !askedCall(req)
          ? studioDirectHeaders(me.email, method, path, undefined, req.headers.get(STUDIO_VIEW_HEADER))
          : {}),
        ...ifMatchOf(method, path, req),
      },
      // The picture of a logo takes up to 180 s (the gateway waits that long for the Console). A shorter
      // abort here would show a failure for a logo that the gateway then bills and keeps.
      signal: AbortSignal.timeout(method === "POST" && isLogoPath(path) ? 190_000 : 60_000),
    };
    if (method === "POST" && isScreenFilePath(path)) {
      // STU-CF-R3 D: the bytes of one file, read with a cap. Past the cap, the gateway is never called.
      const bytes = await readCappedBody(req, SCREEN_FILE_MAX_BYTES);
      if (bytes === null) {
        return NextResponse.json(
          { detail: { code: FILE_TOO_LARGE_CODE, message: FILE_TOO_LARGE_SENTENCE } },
          { status: 413 }
        );
      }
      init.body = bytes;
      init.headers = { ...(init.headers as Record<string, string>), "Content-Type": "application/octet-stream" };
    } else if (method === "PUT" && isLogoPath(path)) {
      // The bytes of an uploaded image go on whole. The gateway caps the size and decodes it.
      init.body = await req.arrayBuffer();
      init.headers = { ...(init.headers as Record<string, string>), "Content-Type": "application/octet-stream" };
    } else if (method !== "GET" && method !== "DELETE") {
      const body = await req.json().catch(() => ({}));
      init.body = JSON.stringify(body);
    } else if (method === "DELETE") {
      // The delete of a package carries its confirm token in the body (A5c-1,
      // BETA-1). A DELETE with no body, or with a body that is not JSON, goes on with none.
      const raw = await req.text().catch(() => "");
      let body: unknown;
      try { body = raw.trim() ? JSON.parse(raw) : undefined; } catch { body = undefined; }
      if (body !== undefined) {
        init.body = JSON.stringify(body);
        init.headers = { ...(init.headers as Record<string, string>), "Content-Type": "application/json" };
      }
    }
    // A refused connect and a stale keep-alive socket are retried inside
    // `gatewayFetch` (H-194). Do not add a second retry here: it would
    // double the wait and could replay a write.
    const res = await gatewayFetch(upstream, init);
    if (res.status === 204) {
      return new NextResponse(null, { status: 204 });
    }
    // STU-D13d: the file of a record (`routes/studio/files.py`) answers bytes, such as a PDF, with a
    // Content-Disposition. A JSON parse would turn them into `{}`. So a file answer that is not JSON
    // passes through as bytes, with five headers only: its type, its disposition, its length, nosniff
    // and its cache rule (`private, no-store`). No other upstream header passes, and no cookie. Each
    // other answer keeps the JSON path below.
    const type = res.headers.get("Content-Type");
    const disposition = res.headers.get("Content-Disposition");
    if (type && disposition && !/json/i.test(type)) {
      const headers = new Headers({ "Content-Type": type, "Content-Disposition": disposition });
      for (const name of ["Content-Length", "X-Content-Type-Options", "Cache-Control"]) {
        const value = res.headers.get(name);
        if (value) headers.set(name, value);
      }
      return new NextResponse(res.body, { status: res.status, headers });
    }
    // STU-LOGO: the logo of an app is a PNG with no disposition. It passes as bytes, with its type, its
    // length, nosniff and one short private cache rule. The stamp in the URL busts the cache.
    if (type && /^image\/png(?:;|$)/i.test(type) && res.ok && isLogoPath(path)) {
      const headers = new Headers({ "Content-Type": type, "Cache-Control": "private, max-age=300" });
      for (const name of ["Content-Length", "X-Content-Type-Options"]) {
        const value = res.headers.get(name);
        if (value) headers.set(name, value);
      }
      return new NextResponse(res.body, { status: 200, headers });
    }
    const resBody = await res.json().catch(() => ({}));
    const answer = NextResponse.json(resBody, { status: res.status });
    const wait = res.headers.get("Retry-After");
    if (wait) answer.headers.set("Retry-After", wait);
    return answer;
  } catch (err) {
    return NextResponse.json({ error: String(err) }, { status: 502 });
  }
}

export async function GET(
  req: NextRequest,
  ctx: { params: Promise<{ path?: string[] }> }
): Promise<NextResponse> {
  return forward("GET", req, ctx.params);
}

export async function POST(
  req: NextRequest,
  ctx: { params: Promise<{ path?: string[] }> }
): Promise<NextResponse> {
  return forward("POST", req, ctx.params);
}

export async function PUT(
  req: NextRequest,
  ctx: { params: Promise<{ path?: string[] }> }
): Promise<NextResponse> {
  return forward("PUT", req, ctx.params);
}

export async function PATCH(
  req: NextRequest,
  ctx: { params: Promise<{ path?: string[] }> }
): Promise<NextResponse> {
  return forward("PATCH", req, ctx.params);
}

export async function DELETE(
  req: NextRequest,
  ctx: { params: Promise<{ path?: string[] }> }
): Promise<NextResponse> {
  return forward("DELETE", req, ctx.params);
}
