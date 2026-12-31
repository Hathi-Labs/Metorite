// `/api/team-chats/[[...path]]` (TC-2b): the calls reach the gateway, an
// upload passes byte-exact, and an error of the proxy holds no URL.
import { NextRequest } from "next/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

const gateway = vi.hoisted(() => ({
  calls: [] as { url: string; init: RequestInit; opts?: { retry?: boolean } }[],
  answer: () => new Response("{}", { status: 200 }) as Response | Promise<Response>,
  signedIn: true,
}));

vi.mock("@/lib/gateway", async () => {
  const { NextResponse } = await import("next/server");
  return {
    GATEWAY_URL: "http://gw.test",
    requireIdentity: async () =>
      gateway.signedIn ? { email: "a@x.test" } : NextResponse.json({}, { status: 401 }),
    gatewayHeaders: async (extra: Record<string, string> = {}) => ({
      ...extra,
      "X-User-Email": "a@x.test",
    }),
    gatewayFetch: async (url: string, init: RequestInit, opts?: { retry?: boolean }) => {
      gateway.calls.push({ url, init, opts });
      return gateway.answer();
    },
  };
});

import { DELETE, GET, PATCH, POST } from "./route";

const ID = "3f2a9c1e-0000-4000-8000-000000000000";
const handlers = { GET, POST, PATCH, DELETE };

function call(method: keyof typeof handlers, path: string[], query = "", init: RequestInit = {}) {
  const req = new NextRequest(`http://app.test/api/team-chats/${path.join("/")}${query}`, {
    method,
    ...(init as object),
  });
  return handlers[method](req, { params: Promise.resolve(path.length ? { path } : {}) });
}

const BOUNDARY = { "content-type": "multipart/form-data; boundary=x" };

beforeEach(() => {
  gateway.calls = [];
  gateway.signedIn = true;
  gateway.answer = () => new Response(JSON.stringify({ ok: 1 }), { status: 200 });
});

describe("/api/team-chats", () => {
  it.each([
    ["GET", [], "", "/team-chats"],
    ["GET", [ID, "messages"], "?limit=5", `/team-chats/${ID}/messages?limit=5`],
    ["GET", ["my-day"], "", "/team-chats/my-day"],
    ["GET", [ID, "insights"], "", `/team-chats/${ID}/insights`],
    ["PATCH", [ID], "", `/team-chats/${ID}`],
    ["DELETE", [ID], "", `/team-chats/${ID}`],
    ["POST", [], "", "/team-chats"],
    ["POST", [ID, "import"], "", `/team-chats/${ID}/import`],
  ] as const)("%s %j goes to the gateway as the member", async (method, path, query, want) => {
    const upload = { body: "abc", headers: { ...BOUNDARY, "content-length": "3" } };
    const change = { body: '{"keep_days":null}' };
    const init = method === "POST" ? upload : method === "PATCH" ? change : {};
    const res = await call(method, [...path], query, init);
    expect([res.status, await res.json()]).toEqual([200, { ok: 1 }]);
    expect(res.headers.get("cache-control")).toBe("no-store");
    expect(gateway.calls.map((c) => c.url)).toEqual([`http://gw.test${want}`]);
    const sent = gateway.calls[0].init;
    expect(sent.method).toBe(method);
    const headers = sent.headers as Record<string, string>;
    expect(headers["X-User-Email"]).toBe("a@x.test");
    if (method === "POST") {
      expect(headers["Content-Type"]).toBe(BOUNDARY["content-type"]);
      expect(Buffer.from(sent.body as Buffer).toString()).toBe("abc");
    }
    if (method === "PATCH") expect(sent.body).toBe('{"keep_days":null}');
  });

  it("sends a search as JSON in the body, and no word of it in the URL", async () => {
    const body = JSON.stringify({ q: "secret order", sender: "Arun" });
    const res = await call("POST", ["search"], "", { body });
    expect([res.status, await res.json()]).toEqual([200, { ok: 1 }]);
    const [sent] = gateway.calls;
    expect(sent.url).toBe("http://gw.test/team-chats/search");
    expect(sent.init.method).toBe("POST");
    expect(sent.init.body).toBe(body);
    const headers = sent.init.headers as Record<string, string>;
    expect(headers["Content-Type"]).toBe("application/json");
    expect(headers["X-User-Email"]).toBe("a@x.test");
  });

  it("sends the two acts of My Day as JSON, with or without a body, and never twice", async () => {
    const body = '{"title":"Call the courier"}';
    expect((await call("POST", ["insights", ID, "task"], "", { body })).status).toBe(200);
    expect((await call("POST", ["insights", ID, "not-needed"])).status).toBe(200);
    expect(gateway.calls.map((c) => [c.url, c.init.body, c.opts?.retry ?? false])).toEqual([
      [`http://gw.test/team-chats/insights/${ID}/task`, body, false],
      [`http://gw.test/team-chats/insights/${ID}/not-needed`, "", false],
    ]);
  });

  it("treats a search as a read: it waits 30 seconds and tries a refused connection again", async () => {
    const wait = vi.spyOn(AbortSignal, "timeout");
    const form = { body: "a", headers: { ...BOUNDARY, "content-length": "1" } };
    await call("POST", [], "", form);
    await call("POST", [ID, "import"], "", form);
    await call("POST", ["search"], "", { body: "{}" });
    await call("PATCH", [ID], "", { body: "{}" });
    await call("GET", []);
    await call("DELETE", [ID]);
    expect(wait.mock.calls.map((c) => c[0])).toEqual([
      180_000, 180_000, 30_000, 30_000, 30_000, 30_000,
    ]);
    expect(gateway.calls.map((c) => c.opts?.retry ?? false)).toEqual([
      false, false, true, false, false, false,
    ]);
    wait.mockRestore();
  });

  it("refuses a big JSON body before it reads it", async () => {
    const big = { body: "{}", headers: { "content-length": String(128 * 1024 + 1) } };
    for (const [method, path] of [["POST", ["search"]], ["PATCH", [ID]]] as const) {
      const res = await call(method, [...path], "", big);
      expect([res.status, (await res.json()).detail.code]).toEqual([413, "too_large"]);
    }
    expect(gateway.calls).toEqual([]);
  });

  it("passes the status and the words of a refusal", async () => {
    const body = { detail: { code: "date_order_unknown", message: "Which?" } };
    gateway.answer = () => new Response(JSON.stringify(body), { status: 409 });
    const res = await call("GET", []);
    expect([res.status, await res.json()]).toEqual([409, body]);
  });

  it("refuses a signed-out caller, a path that leaves the prefix, and a body with no size", async () => {
    gateway.signedIn = false;
    expect((await call("GET", [])).status).toBe(401);
    gateway.signedIn = true;
    expect((await call("GET", ["..", "internal", "drain"])).status).toBe(400);
    expect((await call("POST", [], "", { body: "a", headers: BOUNDARY })).status).toBe(411);
    const big = { ...BOUNDARY, "content-length": String(31 * 1024 * 1024) };
    const res = await call("POST", [], "", { body: "a", headers: big });
    expect([res.status, (await res.json()).detail.code]).toEqual([413, "too_large"]);
    expect(gateway.calls).toEqual([]);
  });

  it("passes a file byte for byte, with the headers of the list and no other", async () => {
    const wait = vi.spyOn(AbortSignal, "timeout");
    const photo = new Uint8Array([0xff, 0xd8, 0xff, 0x00, 0x80, 0x0a]);
    const kept = {
      "content-type": "image/jpeg",
      "content-disposition": "inline; filename=\"file.jpg\"; filename*=UTF-8''file.jpg",
      "content-length": "6",
      "x-content-type-options": "nosniff",
      "content-security-policy": "default-src 'none'; sandbox",
    };
    gateway.answer = () =>
      new Response(photo, { status: 200, headers: { ...kept, "x-secret": "1", "set-cookie": "a=b" } });
    const res = await call("GET", [ID, "files", ID, "content"]);
    expect(res.status).toBe(200);
    expect(new Uint8Array(await res.arrayBuffer())).toEqual(photo);
    expect(Object.fromEntries(res.headers)).toEqual({
      ...kept,
      "cache-control": "private, no-store",
    });
    expect(wait.mock.calls.map((c) => c[0])).toEqual([180_000]);
    wait.mockRestore();
  });

  it("gives a refusal of a file as JSON, and bytes on no other path", async () => {
    const body = { detail: { code: "no_bytes", message: "No.", state: "org_full" } };
    gateway.answer = () => new Response(JSON.stringify(body), { status: 409 });
    const res = await call("GET", [ID, "files", ID, "content"]);
    expect([res.status, await res.json()]).toEqual([409, body]);
    gateway.answer = () =>
      new Response("<b>", { status: 200, headers: { "content-disposition": "inline" } });
    const other = await call("GET", [ID, "files"]);
    expect(await other.text()).not.toContain("<b>");
  });

  it("a tab that opens a file shows our words, and never the ones of the gateway", async () => {
    const inTab = { headers: { "sec-fetch-dest": "document" } };
    const path = [ID, "files", ID, "content"];
    for (const [status, code, words] of [
      [503, "busy", "Many files open right now."],
      [404, "no_file", "This file is not here any more."],
      [404, "no_chat", "This file is not here any more."],
      [500, "other", "This file did not open."],
    ] as const) {
      gateway.answer = () => new Response(JSON.stringify({ detail: { code, message: "SECRET" } }), { status });
      const res = await call("GET", path, "", inTab);
      const text = await res.text();
      expect([res.status, res.headers.get("content-type")]).toEqual([status, "text/plain; charset=utf-8"]);
      expect(text).toContain(words);
      expect(text).not.toMatch(/SECRET|[{}]/);
    }
    gateway.answer = () => Promise.reject(new Error("http://gw.test/secret"));
    const res = await call("GET", path, "", inTab);
    expect([res.status, await res.text()]).toEqual([502, "This file did not open. Try again in a minute."]);
  });

  it("a photo that the page stops also stops the call to the gateway, and no other call does", async () => {
    const page = new AbortController();
    await call("GET", [ID, "files", ID, "content"], "", { signal: page.signal });
    await call("PATCH", [ID], "", { signal: page.signal });
    expect(gateway.calls.map((c) => c.init.signal!.aborted)).toEqual([false, false]);
    page.abort();
    expect(gateway.calls.map((c) => c.init.signal!.aborted)).toEqual([true, false]);
  });

  it("gives an error that holds no URL and no word of the search", async () => {
    gateway.answer = () => Promise.reject(new Error("connect http://gw.test/?q=secret"));
    const res = await call("POST", ["search"], "", { body: '{"q":"secret"}' });
    expect(res.status).toBe(502);
    const text = await res.text();
    expect(text).not.toContain("secret");
    expect(text).not.toContain("gw.test");
    gateway.answer = () => new Response("Internal Server Error", { status: 500 });
    expect((await call("GET", [])).status).toBe(500);
  });

  it("says that a slow import did not finish, and to look at the list first", async () => {
    gateway.answer = () => Promise.reject(new DOMException("timed out", "TimeoutError"));
    const res = await call("POST", [], "", {
      body: "a",
      headers: { ...BOUNDARY, "content-length": "1" },
    });
    const { code, message } = (await res.json()).detail;
    expect([res.status, code]).toEqual([504, "timeout"]);
    expect(message).toMatch(/did not finish.*Look at the list/);
    expect((await call("GET", [])).status).toBe(502);
    expect((await call("POST", ["search"], "", { body: "{}" })).status).toBe(502);
  });
});

describe("one file of an export (FILES-6b, team_chats.md §7.15.9)", () => {
  const path = [ID, "files", ID];
  const form = (body: BodyInit, length: number) => ({ body, headers: { ...BOUNDARY, "content-length": String(length) } });

  it("passes 16 MB that is not UTF-8 byte for byte, one time, with no name in the URL", async () => {
    const wait = vi.spyOn(AbortSignal, "timeout");
    const bytes = new Uint8Array(16 * 1024 * 1024 + 300).map((_, i) => (i * 167 + (i >> 8)) & 0xff);
    bytes.set([0xff, 0xfe, 0x00, 0x80, 0xc3, 0x28, 0x0d, 0x0a]);
    gateway.answer = () => new Response('{"stored":true}', { status: 201 });
    const res = await call("POST", path, "", form(bytes as BodyInit, bytes.length));
    expect([res.status, await res.json()]).toEqual([201, { stored: true }]);
    const [sent] = gateway.calls;
    expect(gateway.calls).toHaveLength(1);
    expect(Buffer.compare(Buffer.from(sent.init.body as Buffer), Buffer.from(bytes))).toBe(0);
    expect((sent.init.headers as Record<string, string>)["Content-Type"]).toBe(BOUNDARY["content-type"]);
    expect([sent.url, sent.opts?.retry ?? false]).toEqual([`http://gw.test/team-chats/${ID}/files/${ID}`, false]);
    expect(wait.mock.calls.map((c) => c[0])).toEqual([180_000]);
    wait.mockRestore();
  });

  it("refuses more than one file and its form, in its own words, and an unknown length", async () => {
    const res = await call("POST", path, "", form("a", 16 * 1024 * 1024 + 512 * 1024 + 1));
    expect([res.status, (await res.json()).detail]).toEqual([
      413, { code: "too_large", message: "This file is over 16 MB, so it does not come in." },
    ]);
    expect((await call("POST", path, "", { body: "a", headers: BOUNDARY })).status).toBe(411);
    expect(gateway.calls).toEqual([]);
  });

  it("a POST with four parts under files goes the old way, as JSON with the small cap", async () => {
    const four = [ID, "files", ID, "content"];
    const big = { body: "{}", headers: { "content-length": String(128 * 1024 + 1) } };
    expect((await call("POST", four, "", big)).status).toBe(413);
    expect(gateway.calls).toEqual([]);
    expect((await call("POST", four, "", { body: "{}" })).status).toBe(200);
    const [{ init }] = gateway.calls;
    expect([init.body, (init.headers as Record<string, string>)["Content-Type"]]).toEqual(["{}", "application/json"]);
  });

  it("a Stop of the page ends its call to the gateway, and never the one of an import", async () => {
    const page = new AbortController();
    await call("POST", path, "", { ...form("a", 1), signal: page.signal });
    await call("POST", [ID, "import"], "", { ...form("a", 1), signal: page.signal });
    page.abort();
    expect(gateway.calls.map((c) => c.init.signal!.aborted)).toEqual([true, false]);
  });

  it("says that the file did not arrive, and nothing of the messages", async () => {
    gateway.answer = () => Promise.reject(new DOMException("timed out", "TimeoutError"));
    const res = await call("POST", path, "", form("a", 1));
    expect([res.status, (await res.json()).detail]).toEqual([
      504, { code: "timeout", message: "The file did not arrive in time. Try again." },
    ]);
  });
});
