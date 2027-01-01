/**
 * /api/team-chats/[[...path]]: Team chats (team_chats.md §7.2, TC-2b).
 *
 * Proxies the calls of Team chats to the gateway's /team-chats API, as
 * the signed-in member. An OPTIONAL catch-all, because the list and a new
 * group are the bare path.
 *
 * - GET    /api/team-chats                 the groups that the member sees
 * - POST   /api/team-chats                 add a group from a file (multipart)
 * - POST   /api/team-chats/search          search the messages (JSON)
 * - GET    /api/team-chats/{id}/messages   one page of a group
 * - GET    /api/team-chats/{id}/insights   what happened in a group
 * - GET    /api/team-chats/{id}/files      the files of a group
 * - GET    /api/team-chats/{id}/files/{file}/content   the bytes of one file
 * - GET    /api/team-chats/my-day          the three items of My Day
 * - POST   /api/team-chats/insights/{id}/not-needed   hide one of them
 * - POST   /api/team-chats/insights/{id}/task         make a task from one (JSON)
 * - POST   /api/team-chats/{id}/import     add a later file (multipart)
 * - POST   /api/team-chats/{id}/files/{message}   one file of an export (multipart)
 * - PATCH  /api/team-chats/{id}            the title, the readers, the period
 * - DELETE /api/team-chats/{id}            remove the group
 * - GET    /api/team-chats/whatsapp                 the state of the number (TC-WA-3)
 * - POST   /api/team-chats/whatsapp/connect         start a pairing (JSON)
 * - POST   /api/team-chats/whatsapp/cancel          end the pairing of this admin
 * - GET    /api/team-chats/whatsapp/groups          the groups of the number
 * - POST   /api/team-chats/whatsapp/link            link one group (JSON)
 * - POST   /api/team-chats/whatsapp/unlink          stop the new messages of one group (JSON)
 * - POST   /api/team-chats/whatsapp/disconnect      log the number out
 * - GET    /api/team-chats/{id}/answers             the settings of Mira's answers (FO-71b)
 * - POST   /api/team-chats/{id}/answers             save them, on or off (JSON)
 * - POST   /api/team-chats/{id}/answers/pause       pause this group or every group (JSON)
 * - GET    /api/team-chats/people                   who is in the linked groups
 * - POST   /api/team-chats/people/refresh           ask WhatsApp again for one group (JSON)
 * - POST   /api/team-chats/people/match             match a person to a member (JSON)
 * - POST   /api/team-chats/people/unmatch           take that match away (JSON)
 * - POST   /api/team-chats/people/guest             approve a guest, or end that (JSON)
 * - POST   /api/team-chats/whatsapp/team            let the number write to the team, or stop it (JSON)
 *
 * The gateway decides every rule: the flag, the right, who reads and the size.
 * A refusal is `{ detail: { code, message } }`, and this route passes it on.
 *
 * The search is a POST, so that its words and the name of a person stand in no
 * URL, no log and no history. It is a read: it waits as a read does, and a
 * connection that the gateway refused is tried again.
 *
 * The bytes of a file pass as a stream, with {@link FILE_HEADERS} only. The
 * gateway picks the type, and it lets a browser show a safe type only (§7.15.6).
 *
 * Each answer is `no-store`: it can hold the words of a group.
 */
import { NextRequest, NextResponse } from "next/server";
import { GATEWAY_URL, gatewayFetch, gatewayHeaders, requireIdentity } from "@/lib/gateway";
import { refuseUnsafePath } from "@/lib/gatewayPath";
import { fileWords } from "@/app/team-chats/lib/files";
import { fileHeaders } from "@/lib/fileHeaders";

export const dynamic = "force-dynamic";

/** An answer holds the words of a group, so no browser keeps a copy. */
const NO_STORE = { "Cache-Control": "no-store" };

/** Longer than `IMPORT_S` (170 s) of the gateway's `routes/team_chats/imports.py`. */
const UPLOAD_MS = 180_000;
const CALL_MS = 30_000;
/** 16 MB on a slow line. The wait ends the stream too. */
const FILE_MS = 180_000;

/** What a file answer keeps of the headers of the gateway. */
const FILE_HEADERS = [
  "Content-Type",
  "Content-Disposition",
  "Content-Length",
  "X-Content-Type-Options",
  "Content-Security-Policy",
];

/** `MAX_BODY_BYTES` of the gateway's `routes/team_chats/upload.py`. */
const MAX_UPLOAD_BYTES = 30 * 1024 * 1024 + 512 * 1024;

/** One file of an export: `MAX_BYTES` of the gateway's `team_channels/files.py`, and its form. */
const MAX_FILE_UPLOAD_BYTES = 16 * 1024 * 1024 + 512 * 1024;

/** `MAX_CHANGE_BYTES` of the gateway's `routes/team_chats/changes.py`. */
const MAX_JSON_BYTES = 128 * 1024;

type Ctx = { params: Promise<{ path?: string[] }> };
type Method = "GET" | "POST" | "PATCH" | "DELETE";

function refusal(status: number, code: string, message: string): NextResponse {
  return NextResponse.json({ detail: { code, message } }, { status, headers: NO_STORE });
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

/** True for `{chat}/files/{file}/content`, the one path that answers bytes. */
function isFilePath(method: Method, path: string[]): boolean {
  return method === "GET" && path.length === 4 && path[1] === "files" && path[3] === "content";
}

/** True for `POST {chat}/files/{message}`, one file of an export (§7.15.9). */
function isFileUpload(method: Method, path: string[]): boolean {
  return method === "POST" && path.length === 3 && path[1] === "files";
}

/** The bytes of a file, not read here. */
function fileAnswer(res: Response): NextResponse {
  const headers = new Headers({ "Cache-Control": "private, no-store" });
  for (const name of FILE_HEADERS) {
    const value = res.headers.get(name);
    if (value) headers.set(name, value);
  }
  return new NextResponse(res.body, { status: 200, headers: fileHeaders(headers) });
}

/**
 * A tab that opens a PDF shows a refusal as our words, and not as JSON. It
 * passes no word of the gateway, so it says nothing of a group.
 */
function fileWordsAnswer(code: unknown, status: number): NextResponse {
  // A person who lost the group gets the words of a file that went: no try helps.
  const known = code === "no_chat" ? "no_file" : typeof code === "string" ? code : "";
  return new NextResponse(fileWords(known), {
    status,
    headers: fileHeaders({ ...NO_STORE, "Content-Type": "text/plain; charset=utf-8" }),
  });
}

/** The bytes of an upload, with its boundary, or a refusal. */
async function upload(req: NextRequest, oneFile: boolean): Promise<ArrayBuffer | NextResponse> {
  // With no Content-Length, `arrayBuffer()` would buffer a body of any size.
  const length = req.headers.get("content-length");
  if (length === null || !/^\d+$/.test(length)) {
    return refusal(411, "bad_form", "The upload did not arrive. Try again.");
  }
  if (oneFile && Number(length) > MAX_FILE_UPLOAD_BYTES) {
    return refusal(413, "too_large", "This file is over 16 MB, so it does not come in.");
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

/** The text of a JSON body, or a refusal. The gateway reads what it says. */
async function jsonBody(req: NextRequest): Promise<string | NextResponse> {
  if (Number(req.headers.get("content-length") ?? "0") > MAX_JSON_BYTES) {
    return refusal(413, "too_large", "The request is too large.");
  }
  return req.text().catch(() => "");
}

async function forward(method: Method, req: NextRequest, ctx: Ctx): Promise<NextResponse> {
  const me = await requireIdentity();
  if (me instanceof NextResponse) return me;
  const { path = [] } = await ctx.params;
  const refused = refuseUnsafePath(path);
  if (refused) return refused;

  const isSearch = method === "POST" && path.length === 1 && path[0] === "search";
  // A new group, or a later file of one. Each other POST is JSON.
  const oneFile = isFileUpload(method, path);
  const isUpload =
    oneFile || (method === "POST" && (path.length === 0 || (path.length === 2 && path[1] === "import")));
  const isFile = isFilePath(method, path);
  const inTab = isFile && req.headers.get("sec-fetch-dest") === "document";
  const extra: Record<string, string> = {};
  let body: BodyInit | undefined;
  if (isUpload) {
    const bytes = await upload(req, oneFile);
    if (bytes instanceof NextResponse) return bytes;
    // Byte-exact, with the boundary of the browser.
    extra["Content-Type"] = req.headers.get("content-type") ?? "";
    body = Buffer.from(bytes);
  } else if (method === "POST" || method === "PATCH") {
    const text = await jsonBody(req);
    if (text instanceof NextResponse) return text;
    extra["Content-Type"] = "application/json";
    body = text;
  }

  const wait = AbortSignal.timeout(isUpload ? UPLOAD_MS : isFile ? FILE_MS : CALL_MS);
  try {
    const init: RequestInit = {
      method,
      headers: await gatewayHeaders(extra),
      body,
      cache: "no-store",
      // The page stops a photo that leaves the screen. The gateway call must
      // stop with it, or it holds a place of the member for two minutes. A Stop
      // of the files of an export ends its call too, for the same reason.
      signal: isFile || oneFile ? AbortSignal.any([req.signal, wait]) : wait,
    };
    // A search changes nothing, so a second try is harmless.
    const res = await gatewayFetch(upstreamUrl(path, req), init, isSearch ? { retry: true } : {});
    // A disposition says that these are the bytes. A refusal has none.
    if (isFile && res.status === 200 && res.headers.has("Content-Disposition")) {
      return fileAnswer(res);
    }
    const answer = await res.json().catch(() => null);
    if (inTab) return fileWordsAnswer(answer?.detail?.code, res.ok ? 502 : res.status);
    if (answer === null) {
      return refusal(res.ok ? 502 : res.status, "no_answer", "The server did not answer. Try again.");
    }
    return NextResponse.json(answer, { status: res.status, headers: NO_STORE });
  } catch (err) {
    if (isUpload && err instanceof Error && err.name === "TimeoutError") {
      if (oneFile) return refusal(504, "timeout", "The file did not arrive in time. Try again.");
      // The gateway stops an import before this wait ends, so nothing runs on.
      return refusal(
        504,
        "timeout",
        "The import did not finish in time. Look at the list before you try again.",
      );
    }
    if (inTab) return fileWordsAnswer("store_failed", 502);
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
