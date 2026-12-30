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
 * STU-L1c D1: it signs NO call whose query holds the key `ask` or the key
 * `request_id`, with any value (`askedCall`). It still forwards the query. So the
 * gateway treats the call as delegated (a card, B2c-2a), or refuses it with
 * `approval_required`. A member's own Save holds neither key, so it keeps the proof.
 *
 * ⚠️ It signs only a request from a page of this ORIGIN (`sameOrigin`). The
 * session cookie is `SameSite=Lax`, so a page of another host of the same site
 * can make the browser send this POST. Such a POST goes on unsigned, and the
 * gateway answers 403 `approval_required`.
 *
 * STU-FILE Q6 (task 5774): the upload of a file. ONE exact path takes bytes, a `POST` to
 * `packages/<uuid>/objects/<name>/files` ({@link isUploadPath}). Its branch runs these steps in order, and
 * each refusal comes before the body read:
 *  1. A request that is not from a page of this origin gets 403.
 *  2. No `Content-Length`, or one past `upload_bytes` (15 MiB), gets 413 `file_too_large`.
 *  3. A member with 2 uploads in flight, or a process with 8, gets 503 `store_busy` with `Retry-After`
 *     (`uploadSlots.ts`). The slot goes back when the request ends.
 * Then it reads the body (`req.arrayBuffer()`) and forwards it as `application/octet-stream`, with a
 * timeout of 120 s. It signs NO proof: an upload changes no record, and `studioActionPath` does not list the
 * path. It does not stream the body, because Next already buffers each body for `src/proxy.ts`, and a
 * stream would stop the retry of `gatewayFetch`.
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
import { STUDIO_LIMITS } from "@/lib/studio/limits";
import { LOGO_PENDING, LOGO_PENDING_CODE } from "@/lib/studio/logoApi";
import { takeUploadSlot } from "@/lib/studio/uploadSlots";
import { fileHeaders } from "@/lib/fileHeaders";

export const dynamic = "force-dynamic";

function buildUpstreamUrl(path: string[], req: NextRequest): string {
  const base =
    path.length > 0
      ? `${GATEWAY_URL}/studio/${path.join("/")}`
      : `${GATEWAY_URL}/studio`;
  const qs = req.nextUrl.searchParams.toString();
  return qs ? `${base}?${qs}` : base;
}

/** STU-FILE Q6. A package id, and an object name of `NAME_PATTERN` (`acb_common/studio_fields.py`). */
const UPLOAD_PACKAGE = /^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$/;
const UPLOAD_OBJECT = /^[a-z][a-z0-9_]{0,47}$/;
/** STU-FILE Q5. The bytes of one upload, in: `MAX_CAPTURE_UPLOAD_BYTES` of D24a. */
const UPLOAD_BYTES = STUDIO_LIMITS.browser.upload_bytes;
/** The wait of a busy upload, in seconds. */
const UPLOAD_RETRY_AFTER = "2";

/**
 * STU-FILE Q6. True for `packages/<uuid>/objects/<name>/files`, the one path whose POST body is the bytes of a
 * file. Any other shape, such as a fourth part after `files`, takes the JSON path.
 */
function isUploadPath(path: string[]): boolean {
  return path.length === 5 && path[0] === "packages" && UPLOAD_PACKAGE.test(path[1]) && path[2] === "objects"
    && UPLOAD_OBJECT.test(path[3]) && path[4] === "files";
}

function refusal(status: number, code: string, message: string, headers?: Record<string, string>): NextResponse {
  const res = NextResponse.json({ detail: { code, message } }, { status });
  for (const [k, v] of Object.entries(headers ?? {})) res.headers.set(k, v);
  return res;
}

/**
 * STU-FILE Q6. The upload branch: the origin, the size and the slots, each before the body read. Then the
 * bytes go on whole, with no proof. The gateway runs the door order of Q2.
 */
async function forwardUpload(
  req: NextRequest, path: string[], member: string, headers: () => Promise<Record<string, string>>,
): Promise<NextResponse> {
  if (!sameOrigin(req)) {
    return refusal(403, "cross_origin", "Upload the file from a page of this app.");
  }
  const raw = req.headers.get("content-length");
  const length = raw === null || raw.trim() === "" ? NaN : Number(raw);
  if (!Number.isFinite(length) || length < 0 || length > UPLOAD_BYTES) {
    return refusal(413, "file_too_large", "A file is at most 15 MB. Pick a smaller file.");
  }
  const slot = takeUploadSlot(member);
  if (!slot) {
    return refusal(503, "store_busy", "Other uploads are still running. Try again in a moment.",
      { "Retry-After": UPLOAD_RETRY_AFTER });
  }
  try {
    const body = await req.arrayBuffer();
    // A body longer than its Content-Length never goes on.
    if (body.byteLength > UPLOAD_BYTES || body.byteLength !== length) {
      return refusal(413, "file_too_large", "A file is at most 15 MB. Pick a smaller file.");
    }
    const res = await gatewayFetch(buildUpstreamUrl(path, req), {
      method: "POST",
      headers: await headers(),
      body,
      signal: AbortSignal.timeout(120_000),
    });
    const answer = NextResponse.json(await res.json().catch(() => ({})), { status: res.status });
    const wait = res.headers.get("Retry-After");
    if (wait) answer.headers.set("Retry-After", wait);
    return answer;
  } catch (err) {
    return NextResponse.json({ error: String(err) }, { status: 502 });
  } finally {
    slot.release();
  }
}

/**
 * STU-LOGO (task 5588). True for `packages/<id>/logo`, the one path whose PUT
 * body is the bytes of an image and no JSON, and whose GET answer is a PNG.
 */
function isLogoPath(path: string[]): boolean {
  return path.length === 3 && path[0] === "packages" && path[2] === "logo";
}

/** STU-ART (task 6523). True for `packages/<id>/assets/<name>`: a picture of an app. A PUT takes bytes. */
function isAssetPath(path: string[]): boolean {
  return path.length === 4 && path[0] === "packages" && path[2] === "assets";
}

/** A path whose POST buys a picture, so it gets the long bound and the pending answer. */
function isPicturePost(path: string[]): boolean {
  return isLogoPath(path) || isAssetPath(path);
}

/** The words of a picture that the gateway may still make (STU-ART). */
const ART_PENDING = "Still making the picture. It shows here when it is ready.";
const ART_PENDING_CODE = "art_pending";

/** The codes of a fetch that never reached the gateway, so no picture can be on its way. */
const NOT_SENT = new Set(["ECONNREFUSED", "ENOTFOUND", "EAI_AGAIN"]);

/**
 * STU-LOGO (PR 4187 re-review). True when a failed logo POST can still run on the gateway. The
 * fetch of Node stops at 300 s with no headers (undici), and the gateway goes on to make, bill and
 * keep the logo. Only a fetch that never reached the gateway is a plain failure.
 */
function logoMayStillRun(err: unknown): boolean {
  const cause = (err as { cause?: { code?: unknown } } | null)?.cause;
  const code = cause?.code ?? (err as { code?: unknown } | null)?.code;
  return !(typeof code === "string" && NOT_SENT.has(code));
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
  // The identity is resolved above. The upload builds its gateway headers only after its own checks.
  if (method === "POST" && isUploadPath(path)) {
    return forwardUpload(req, path, me.email, () => gatewayHeaders({ "Content-Type": "application/octet-stream" }));
  }
  const upstream = buildUpstreamUrl(path, req);
  let sent = false;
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
      // The picture of a logo can take up to 750 s: the gateway waits longer than the worst case of the
      // Console (`console_resolve.IMAGES_TIMEOUT_SECONDS`). A shorter abort here would show a failure for
      // a logo that the gateway then bills and keeps. `test_studio_logo.py` holds the order of the bounds.
      // ⚠️ The fetch of Node also stops at 300 s with no headers (the undici default). Past that, the
      // catch below answers `logo_pending`, the menu says that the logo is still on its way, and the
      // draft poll shows it. The busy slot of the gateway refuses a second generate meanwhile.
      signal: AbortSignal.timeout(method === "POST" && isPicturePost(path) ? 780_000 : 60_000),
    };
    if (method === "PUT" && isPicturePost(path)) {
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
    sent = true;
    const res = await gatewayFetch(upstream, init);
    if (res.status === 204) {
      return new NextResponse(null, { status: 204 });
    }
    // STU-D13d: the file of a record (`routes/studio/files.py`) answers bytes, such as a PDF, with a
    // Content-Disposition. A JSON parse would turn them into `{}`. So a file answer that is not JSON
    // passes through as bytes, with six headers only: its type, its disposition, its length, nosniff,
    // its cache rule (`private, no-store`) and its Content-Security-Policy. STU-FILE Q5: an upload
    // answers `Content-Security-Policy: sandbox`, so the browser never runs it. No other upstream
    // header passes, and no cookie. Each other answer keeps the JSON path below.
    const type = res.headers.get("Content-Type");
    const disposition = res.headers.get("Content-Disposition");
    if (type && disposition && !/json/i.test(type)) {
      const headers = new Headers({ "Content-Type": type, "Content-Disposition": disposition });
      for (const name of ["Content-Length", "X-Content-Type-Options", "Cache-Control",
                          "Content-Security-Policy"]) {
        const value = res.headers.get(name);
        if (value) headers.set(name, value);
      }
      return new NextResponse(res.body, { status: res.status, headers: fileHeaders(headers) });
    }
    // STU-LOGO: the logo of an app is a PNG with no disposition. It passes as bytes, with its type, its
    // length, nosniff and one short private cache rule. The stamp in the URL busts the cache.
    if (type && /^image\/png(?:;|$)/i.test(type) && res.ok && isLogoPath(path)) {
      const headers = new Headers({ "Content-Type": type, "Cache-Control": "private, max-age=300" });
      for (const name of ["Content-Length", "X-Content-Type-Options"]) {
        const value = res.headers.get(name);
        if (value) headers.set(name, value);
      }
      return new NextResponse(res.body, { status: 200, headers: fileHeaders(headers) });
    }
    // STU-ART: a graphic is a WebP with no disposition. The gateway's own cache rule passes, because
    // a name can move to another picture.
    if (type && /^image\/webp(?:;|$)/i.test(type) && res.ok && isAssetPath(path)) {
      const headers = new Headers({ "Content-Type": type });
      for (const name of ["Content-Length", "X-Content-Type-Options", "Cache-Control", "ETag"]) {
        const value = res.headers.get(name);
        if (value) headers.set(name, value);
      }
      return new NextResponse(res.body, { status: 200, headers: fileHeaders(headers) });
    }
    const resBody = await res.json().catch(() => ({}));
    const answer = NextResponse.json(resBody, { status: res.status });
    const wait = res.headers.get("Retry-After");
    if (wait) answer.headers.set("Retry-After", wait);
    return answer;
  } catch (err) {
    if (sent && method === "POST" && isPicturePost(path) && logoMayStillRun(err)) {
      const [code, message] = isLogoPath(path) ? [LOGO_PENDING_CODE, LOGO_PENDING] : [ART_PENDING_CODE, ART_PENDING];
      return NextResponse.json({ detail: { code, message } }, { status: 504 });
    }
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
