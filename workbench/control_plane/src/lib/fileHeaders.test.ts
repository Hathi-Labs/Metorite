// The guard on file bytes that a proxy route sends (task 7262).
//
// Mutation: make `mayRun` return false, and the type tests and the route tests
// fail. Take `fileHeaders(` out of one route, and the fence at the end fails.
import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
import { NextRequest } from "next/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import { FILE_SANDBOX, fileHeaders, mayRun, pickedFileUrl } from "@/lib/fileHeaders";

vi.mock("@/lib/gateway", () => ({
  GATEWAY_URL: "http://gw.test",
  requireIdentity: async () => ({ email: "a@example.com" }),
  gatewayHeaders: async () => ({ "X-User-Email": "a@example.com" }),
  gatewayFetch: (input: RequestInfo | URL, init?: RequestInit) => fetch(input, init),
}));

afterEach(() => vi.unstubAllGlobals());

const RUNS = [
  "text/html", "TEXT/HTML; charset=utf-8", "application/xhtml+xml", "image/svg+xml", "text/xml",
  "application/xml", "application/atom+xml", "text/xsl", "text/rdf", "multipart/x-mixed-replace; boundary=a",
  "image/png, text/html", "image/png;a=b, text/html", "", "nonsense", null, undefined,
];
const RESTS = [
  "application/pdf", "image/png", "image/jpeg; q=1", "text/plain; charset=utf-8", "text/csv",
  "application/json", "application/zip", "application/octet-stream", "audio/ogg", "video/mp4",
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
];

describe("the guard", () => {
  it.each(RUNS)("sandboxes %s", (type) => {
    expect(mayRun(type)).toBe(true);
    const h = fileHeaders(type ? { "Content-Type": type } : {});
    expect(h.get("content-security-policy")).toBe(FILE_SANDBOX);
    expect(h.get("x-content-type-options")).toBe("nosniff");
  });
  it.each(RESTS)("leaves %s to open as before", (type) => {
    const h = fileHeaders({ "Content-Type": type });
    expect(h.get("content-security-policy")).toBeNull();
    expect(h.get("x-content-type-options")).toBe("nosniff");
  });
  it("keeps a policy with a sandbox, and adds ours beside one with none", () => {
    const own = "default-src 'none'; sandbox";
    const html = { "Content-Type": "text/html" };
    expect(fileHeaders({ ...html, "Content-Security-Policy": own }).get("content-security-policy")).toBe(own);
    expect(fileHeaders({ ...html, "Content-Security-Policy": "default-src 'none'" }).get("content-security-policy"))
      .toBe(`default-src 'none', ${FILE_SANDBOX}`);
  });
  it("never gives the page our origin", () => {
    expect(FILE_SANDBOX).not.toContain("allow-same-origin");
  });
});

// A blob address has our origin and no policy, so a picked file that runs gets
// none (task 7268). Mutation: drop `mayRun` from `pickedFileUrl`.
describe("the address of a picked file", () => {
  it.each(["text/html", "image/svg+xml", "application/xhtml+xml", "text/xml", ""])("%s has none", (type) => {
    expect(pickedFileUrl(new File(["<script>1</script>"], "a.png", { type }))).toBeUndefined();
  });
  it.each(["image/png", "application/pdf", "text/plain"])("%s opens as before", (type) => {
    const url = pickedFileUrl(new File(["x"], "a", { type }));
    expect(url).toMatch(/^blob:/);
    URL.revokeObjectURL(url as string);
  });
});

/** Each file that names `createObjectURL`, how many times, and why no script runs on our origin. */
const BLOB_ADDRESSES: Record<string, [number, string]> = {
  "app/build/apps/lib/ccBridge.ts": [1, "a download, as octet-stream"],
  "app/email/components/EmailDetail.tsx": [1, "a download, as message/rfc822"],
  "app/people/components/AvatarPicker.tsx": [1, "JPEG, PNG or WebP only (`rejectReason`)"],
  "app/team-chats/lib/files.ts": [1, "only a picture is held: PNG, JPEG, GIF or WebP (`PICTURES`)"],
  "components/ArtifactViewerModal.tsx": [2, "`mayRun`, or a type that we write"],
  "components/studio/StudioFileControl.tsx": [2, "PNG and JPEG only"],
  "lib/archiveDownload.ts": [1, "a download"],
  "lib/export.ts": [1, "a download"],
  "lib/fileHeaders.ts": [2, "`mayRun`"],
  "lib/logoCanvas.ts": [1, "an image in memory, dropped at once and never in the page"],
  "lib/studio/ReplaceAppPart.tsx": [1, "a download, as application/zip"],
  "lib/studio/fileThumb.ts": [2, "our own worker"],
  "lib/studio/frameBuild.ts": [1, "our own worker, in the sandboxed frame"],
  "lib/studio/kit/app.tsx": [2, "in the sandboxed frame"],
};

it("knows each place that makes a blob address", () => {
  const made = (readdirSync(SRC, { recursive: true }) as string[])
    .filter((f) => /\.(?:tsx?|m?js)$/.test(f) && !/\.test\.tsx?$/.test(f))
    .map((f) => [f.replace(/\\/g, "/"), code(readFileSync(join(SRC, f), "utf8")).match(/\bcreateObjectURL\b/g)?.length ?? 0] as const)
    .filter(([, count]) => count > 0);
  // A new place: use `pickedFileUrl` for a file of a person. Else add it here with its reason.
  expect(Object.fromEntries(made)).toEqual(Object.fromEntries(Object.entries(BLOB_ADDRESSES).map(([f, [count]]) => [f, count])));
  expect(readFileSync(join(SRC, "components/studio/StudioFileControl.tsx"), "utf8"))
    .toContain("/^image\\/(?:png|jpeg)$/.test(picture.type)");
});

// ── The routes that pass a file on ─────────────────────────────────────────

type Handler = (req: NextRequest, ctx: { params: Promise<never> }) => Promise<Response>;
const ROUTES: [string, () => Promise<{ GET: unknown }>, string, Record<string, unknown>][] = [
  ["a chat file", () => import("@/app/api/agent/workspace/[sessionId]/file/route"), "/api/x?path=a.html", { sessionId: "s1" }],
  ["an agent file", () => import("@/app/api/agent/artifacts/file/route"), "/api/x?agent=a&path=a.html", {}],
  ["a library file", () => import("@/app/api/artifacts/[id]/content/route"), "/api/x", { id: "a1" }],
  ["a mail picture", () => import("@/app/api/email/[...path]/route"), "/api/x?url=u", { path: ["image-proxy"] }],
  ["an app bundle", () => import("@/app/api/apps/[[...path]]/route"), "/api/x", { path: ["demo", "bundle"] }],
  ["a task file", () => import("@/app/api/tasks/[...path]/route"), "/api/x", { path: ["attachments", "a1"] }],
  ["a project file", () => import("@/app/api/projects/[...path]/route"), "/api/x", { path: ["attachments", "a1", "a"] }],
  ["a recording", () => import("@/app/api/notes/[...path]/route"), "/api/x", { path: ["r1", "audio"] }],
];

async function ask(load: () => Promise<{ GET: unknown }>, url: string, params: Record<string, unknown>, type: string, policy?: string) {
  vi.stubGlobal("fetch", vi.fn(async () => new Response("<script>1</script>", {
    status: 200, headers: { "Content-Type": type, "Content-Disposition": 'inline; filename="a"', ...(policy ? { "Content-Security-Policy": policy } : {}) },
  })));
  const { GET } = await load();
  return (GET as Handler)(new NextRequest(`http://app.test${url}`), { params: Promise.resolve(params as never) });
}

it("keeps the policy that the gateway sends with an app bundle and a mail picture", async () => {
  const own = "default-src 'none'; sandbox";
  for (const [name, load, url, params] of ROUTES.filter(([n]) => /bundle|picture/.test(n))) {
    const res = await ask(load, url, params, "text/html", own);
    expect(res.headers.get("content-security-policy"), name).toBe(own);
  }
});

describe.each(ROUTES)("%s", (_name, load, url, params) => {
  it("runs no script on our origin", async () => {
    for (const type of ["text/html; charset=utf-8", "image/svg+xml"]) {
      const res = await ask(load, url, params, type);
      expect(res.status).toBe(200);
      expect(await res.text()).toContain("<script>");
      expect(res.headers.get("content-type")).toBe(type);
      expect(res.headers.get("content-security-policy")).toBe(FILE_SANDBOX);
      expect(res.headers.get("x-content-type-options")).toBe("nosniff");
    }
  });
  it("still opens a PDF", async () => {
    const res = await ask(load, url, params, "application/pdf");
    expect(res.headers.get("content-security-policy")).toBeNull();
    expect(res.headers.get("content-disposition")).toContain("inline");
  });
});

// ── The fence: every route.ts ──────────────────────────────────────────────

const SRC = join(process.cwd(), "src");

/** The arguments of each `new Response(` or `new NextResponse(` in *source*. */
function answers(source: string): string[] {
  const out: string[] = [];
  for (const m of source.matchAll(/new (?:Next)?Response\(/g)) {
    let depth = 1;
    let i = m.index + m[0].length;
    const start = i;
    for (; depth > 0 && i < source.length; i += 1) {
      if ("([{".includes(source[i])) depth += 1;
      else if (")]}".includes(source[i])) depth -= 1;
    }
    out.push(source.slice(start, i - 1).trim());
  }
  return out;
}

/** True when the answer has no body, a type that the route writes itself, or the guard. */
function guarded(args: string): boolean {
  return /^null\b/.test(args)
    || /\bfileHeaders\(/.test(args)
    || /\bsseHeaders\(\)/.test(args)
    // JSON, a zip and a stream: no browser reads one of them as a page.
    || /["']Content-Type["']:\s*["'](?:application\/(?:json|zip)|text\/event-stream)[^"']*["']/i.test(args)
    || /^(?:"[^"]*"|'[^']*'|`[^`$]*`)\s*,/.test(args); // our own words, never a file
}

/** *source* with no comment, so a comment cannot name the guard. */
const code = (source: string): string => source.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");

/** True when one function returns the answer of the gateway as it is. */
function passesOn(source: string): boolean {
  return code(source).split(/^(?=(?:export )?(?:async )?function |(?:export )?const \w+ = )/m).some((part) =>
    /return (?:await )?gatewayFetch\(/.test(part)
    || [...part.matchAll(/(?:const|let) (\w+)(?:: \w+)? = await gatewayFetch\(/g)]
      .some((m) => new RegExp(`\\breturn ${m[1]}\\s*[;\\n}]`).test(part)));
}

describe("each route.ts", () => {
  const files = (readdirSync(SRC, { recursive: true }) as string[])
    .filter((f) => /\.tsx?$/.test(f) && !/\.test\.tsx?$/.test(f)).map((f) => join(SRC, f))
    // A helper that asks the gateway can build the answer of a route too.
    .filter((f) => /[\\/]route\.ts$/.test(f) || /\bgatewayFetch\(/.test(readFileSync(f, "utf8")));

  it("passes a body on only through fileHeaders", () => {
    expect(files.length).toBeGreaterThan(100);
    const bad = files.flatMap((f) => answers(code(readFileSync(f, "utf8"))).filter((a) => !guarded(a))
      .map((a) => `${relative(SRC, f)}: ${a.slice(0, 90)}`));
    expect(bad).toEqual([]);
  });
  it("returns no answer of the gateway as it is", () => {
    const bad = files.filter((f) => relative(SRC, f).startsWith("app")
      && /[\\/](?:route|relay)\.ts$/.test(f) && passesOn(readFileSync(f, "utf8")));
    expect(bad.map((f) => relative(SRC, f))).toEqual([]);
  });
  it("draws an SVG of the viewer from its own address, and never from a blob", () => {
    const viewer = readFileSync(join(SRC, "components/ArtifactViewerModal.tsx"), "utf8");
    expect(viewer).toContain("mayRun(blob.type) ? fileUrl : URL.createObjectURL(blob)");
  });
  it("sees a route that forgets the guard", () => {
    for (const line of [
      "return new NextResponse(res.body, { status: 200, headers });",
      "return new Response(res.body /* no fileHeaders(x) */, { headers: res.headers });",
      'return new Response(res.body, { headers: { "Content-Type": "text/plain" } });',
      'return new Response(res.body, { headers: { "Content-Type": "text/html" } });',
      "return new Response(`${await res.text()}`, { headers: { a: b } });",
    ]) expect(answers(code(line)).map(guarded), line).toEqual([false]);
    for (const body of [
      "return gatewayFetch(url);", "return await gatewayFetch(url);",
      "const res = await gatewayFetch(url);\n  if (!res.ok) return no();\n  return res;",
    ]) expect(passesOn(`export async function GET() {\n  ${body}\n}`), body).toBe(true);
    expect(passesOn("export async function GET() {\n  const res = await gatewayFetch(url);\n  return NextResponse.json(res.ok);\n}")).toBe(false);
  });
});
