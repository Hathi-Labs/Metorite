// `/api/studio/[…path]` (STU-F2b): a copy of the workflows proxy for the
// gateway prefix `/studio`, with PATCH added. It adds no header, no identity
// and no path rule. STU-B2c-1 adds the direct proof for a POST to the action
// route only, and forwards Retry-After.
//
// Mutations: drop `refuseUnsafePath` and the 400 test fails. Drop the PATCH
// export and the PATCH test fails. Add an `x-user-email` header and the
// source check fails. Sign every POST and the "signs only the action route"
// test fails. Drop the Retry-After copy and the 503 test fails. Drop the
// `sameOrigin` check and the "signs only a POST from a page of this origin"
// test fails (run 2026-11-03, before the fix). J7-UI: drop `ifMatchOf` and the
// "forwards If-Match of the PUT to settings/code" test fails.
import { createHmac } from "node:crypto";
import { readFileSync } from "node:fs";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { NextRequest, NextResponse } from "next/server";

const state: { identity: unknown } = { identity: { email: "a@example.com" } };
const seen: { url: string; init: RequestInit }[] = [];
let reply: () => Response = () => new Response("{}", { status: 200 });

// The real `studioDirectHeaders` runs, so the test proves what the proxy signs.
vi.mock("@/auth", () => ({ auth: async () => null, isAuthEnabled: false }));
vi.mock("@/lib/gateway", async (importActual) => ({
  ...(await importActual<typeof import("@/lib/gateway")>()),
  GATEWAY_URL: "http://gw.test",
  requireIdentity: async () =>
    state.identity ?? NextResponse.json({ error: "Sign in to continue" }, { status: 401 }),
  gatewayHeaders: async (extra: Record<string, string> = {}) => ({
    Authorization: "Bearer internal",
    ...extra,
  }),
  gatewayFetch: async (url: string, init: unknown) => {
    seen.push({ url, init: init as RequestInit });
    return reply();
  },
}));

import { DELETE, GET, PATCH, POST, PUT } from "./route";
import { LOGO_PENDING, LOGO_PENDING_CODE } from "@/lib/studio/logoApi";

const ctx = (path?: string[]) => ({ params: Promise.resolve({ path }) });
const req = (url: string, init?: ConstructorParameters<typeof NextRequest>[1]) => new NextRequest(url, init);

const KEY = "k".repeat(40);
const APP = "6f1f7a3e-2b0f-4f43-a3a5-0d3f8f6f9c11";
// The header that the browser sets on a fetch from a page of this origin.
const SAME_ORIGIN = { "sec-fetch-site": "same-origin" };

beforeEach(() => {
  process.env.STUDIO_DIRECT_KEY = KEY;
  seen.length = 0;
  state.identity = { email: "a@example.com" };
  reply = () => new Response("{}", { status: 200 });
});

describe("/api/studio proxy", () => {
  it("sends a GET to /studio/skills and forwards the query", async () => {
    reply = () => new Response(JSON.stringify({ skills: [] }), { status: 200 });
    const res = await GET(req("http://x/api/studio/skills?limit=5"), ctx(["skills"]));
    expect(res.status).toBe(200);
    expect(await res.json()).toEqual({ skills: [] });
    expect(seen[0].url).toBe("http://gw.test/studio/skills?limit=5");
    expect(seen[0].init.method).toBe("GET");
    expect(seen[0].init.body).toBeUndefined();
  });

  it("sends a POST with its JSON body", async () => {
    reply = () => new Response("{}", { status: 201 });
    const res = await POST(
      req("http://x/api/studio/skills", { method: "POST", body: JSON.stringify({ name: "A" }) }),
      ctx(["skills"]),
    );
    expect(res.status).toBe(201);
    expect(seen[0].init.method).toBe("POST");
    expect(seen[0].init.body).toBe(JSON.stringify({ name: "A" }));
    expect((seen[0].init.headers as Record<string, string>)["Content-Type"]).toBe("application/json");
  });

  it("sends a PATCH to the state route with its body and the same headers as POST", async () => {
    await PATCH(
      req("http://x/api/studio/skills/s1/state", { method: "PATCH", body: JSON.stringify({ state: "paused" }) }),
      ctx(["skills", "s1", "state"]),
    );
    await POST(
      req("http://x/api/studio/skills/s1/versions", { method: "POST", body: "{}" }),
      ctx(["skills", "s1", "versions"]),
    );
    expect(seen[0].url).toBe("http://gw.test/studio/skills/s1/state");
    expect(seen[0].init.method).toBe("PATCH");
    expect(seen[0].init.body).toBe(JSON.stringify({ state: "paused" }));
    expect(seen[0].init.headers).toEqual(seen[1].init.headers);
  });

  it("forwards no header of the browser: the gateway call holds only the gatewayHeaders keys", async () => {
    const hostile = {
      "x-user-email": "evil@example.com",
      "x-org-id": "other-org",
      authorization: "Bearer evil",
      cookie: "session=stolen",
      "x-forwarded-for": "10.0.0.1",
    };
    await GET(req("http://x/api/studio/skills", { headers: hostile }), ctx(["skills"]));
    await PATCH(
      req("http://x/api/studio/skills/s1/state", { method: "PATCH", headers: hostile, body: "{}" }),
      ctx(["skills", "s1", "state"]),
    );
    expect(seen).toHaveLength(2);
    for (const call of seen) {
      const headers = call.init.headers as Record<string, string>;
      expect(Object.keys(headers).every((k) => k === "Authorization" || k === "Content-Type")).toBe(true);
      expect(headers.Authorization).toBe("Bearer internal");
    }
  });

  it("signs the direct proof for a POST to the action route, and for no other call", async () => {
    const action = ["apps", APP, "actions", "add"];
    const sign = vi.spyOn(Date, "now").mockReturnValue(1_790_000_000_000);
    // Each call comes from a page of this origin, so only the path and the
    // method decide here.
    const req = (url: string, init: ConstructorParameters<typeof NextRequest>[1] = {}) =>
      new NextRequest(url, { ...init, headers: { ...SAME_ORIGIN, ...(init.headers ?? {}) } });
    try {
      await POST(req("http://x/api/studio/a", { method: "POST", body: "{}" }), ctx(action));
      const proof = (seen[0].init.headers as Record<string, string>)["X-Studio-Direct"];
      const mac = createHmac("sha256", KEY)
        .update(`v1
1790000000
a@example.com
POST
/studio/apps/${APP}/actions/add`)
        .digest("hex");
      expect(proof).toBe(`v1.1790000000.${mac}`);
      seen.length = 0;
      // Another method on the action route, and other POST paths: no proof.
      await GET(req("http://x/api/studio/a"), ctx(action));
      await PATCH(req("http://x/api/studio/a", { method: "PATCH", body: "{}" }), ctx(action));
      await DELETE(req("http://x/api/studio/a", { method: "DELETE" }), ctx(action));
      await POST(req("http://x/api/studio/a", { method: "POST", body: "{}" }), ctx(["skills"]));
      await POST(req("http://x/api/studio/a", { method: "POST", body: "{}" }),
        ctx(["apps", APP, "actions"]));
      await POST(req("http://x/api/studio/a", { method: "POST", body: "{}" }),
        ctx(["apps", "not-an-id", "actions", "add"]));
      await POST(req("http://x/api/studio/a", { method: "POST", body: "{}" }),
        ctx(["apps", APP, "actions", "Add"]));
      await POST(req("http://x/api/studio/a", { method: "POST", body: "{}" }),
        ctx(["apps", APP, "actions", "add", "more"]));
      expect(seen).toHaveLength(8);
      for (const call of seen) {
        expect(Object.keys(call.init.headers as Record<string, string>)).not.toContain(
          "X-Studio-Direct");
      }
    } finally {
      sign.mockRestore();
    }
  });

  it("signs nothing when the key is unset, short or equal to the gateway token", async () => {
    const action = ["apps", APP, "actions", "add"];
    for (const key of [undefined, "short", "t".repeat(40)]) {
      if (key === undefined) delete process.env.STUDIO_DIRECT_KEY;
      else process.env.STUDIO_DIRECT_KEY = key;
      process.env.LITELLM_MASTER_KEY = "t".repeat(40);
      await POST(req("http://x/api/studio/a", { method: "POST", body: "{}", headers: SAME_ORIGIN }),
        ctx(action));
    }
    delete process.env.LITELLM_MASTER_KEY;
    expect(seen).toHaveLength(3);
    for (const call of seen) {
      expect(Object.keys(call.init.headers as Record<string, string>)).not.toContain(
        "X-Studio-Direct");
    }
  });

  it("forwards no browser header on the action route, with the proof and nothing else added", async () => {
    await POST(
      req("http://x/api/studio/a", {
        method: "POST",
        body: "{}",
        headers: { ...SAME_ORIGIN, "x-studio-direct": "v1.1.forged",
                   "x-user-email": "evil@example.com", authorization: "Bearer evil", cookie: "s=1" },
      }),
      ctx(["apps", APP, "actions", "add"]),
    );
    const headers = seen[0].init.headers as Record<string, string>;
    expect(Object.keys(headers).sort()).toEqual(
      ["Authorization", "Content-Type", "X-Studio-Direct"]);
    expect(headers["X-Studio-Direct"]).not.toContain("forged");
    expect(headers.Authorization).toBe("Bearer internal");
  });

  it("signs only a POST from a page of this origin, and forwards the others unsigned", async () => {
    // The session cookie is SameSite=Lax, so a page of another host of the
    // same site can make the browser send this POST. Unsigned, the gateway
    // answers 403 approval_required, so no write runs.
    const post = (headers: Record<string, string>) =>
      POST(req("http://x/api/studio/a", { method: "POST", body: "{}", headers }),
        ctx(["apps", APP, "actions", "add"]));
    await post(SAME_ORIGIN);
    expect(Object.keys(seen[0].init.headers as Record<string, string>)).toContain(
      "X-Studio-Direct");
    seen.length = 0;
    const others: Record<string, string>[] = [
      { origin: "https://evil.example" },
      { origin: "https://evil.example", "sec-fetch-site": "cross-site" },
      { origin: "https://ops.metorite.com", "sec-fetch-site": "same-site" },
      { "sec-fetch-site": "same-site" },
      { "sec-fetch-site": "cross-site" },
      { "sec-fetch-site": "none" },
      {},
    ];
    for (const headers of others) {
      await post(headers);
    }
    expect(seen).toHaveLength(7);
    for (const call of seen) {
      expect(call.init.method).toBe("POST");
      expect(Object.keys(call.init.headers as Record<string, string>)).not.toContain(
        "X-Studio-Direct");
    }
  });

  // STU-E3-2a. Mutation: pass the view header for each origin, and the cross-origin case turns red.
  // Mutation: forward the browser's view header as it came, and the bad value case turns red.
  it("signs v2 and sends X-Studio-View only for a same-origin POST to an action path with a good view", async () => {
    const action = ["apps", APP, "actions", "add"];
    const sign = vi.spyOn(Date, "now").mockReturnValue(1_790_000_000_000);
    const post = (headers: Record<string, string>, path = action) =>
      POST(req("http://x/api/studio/a", { method: "POST", body: "{}", headers }), ctx(path));
    try {
      await post({ ...SAME_ORIGIN, "x-studio-view": "new_order" });
      const headers = seen[0].init.headers as Record<string, string>;
      const mac = createHmac("sha256", KEY)
        .update(`v2\n1790000000\na@example.com\nPOST\n/studio/apps/${APP}/actions/add\nnew_order`)
        .digest("hex");
      expect(headers["X-Studio-Direct"]).toBe(`v2.1790000000.${mac}`);
      expect(headers["X-Studio-View"]).toBe("new_order");
      expect(Object.keys(headers).sort()).toEqual(["Authorization", "Content-Type", "X-Studio-Direct", "X-Studio-View"]);
      seen.length = 0;
      // A cross-origin POST: no proof and no view.
      await post({ origin: "https://evil.example", "sec-fetch-site": "cross-site", "x-studio-view": "new_order" });
      // A bad view value: a v1 proof and no view.
      for (const bad of ["New", "a b", "a.b", "a".repeat(49), "new_order;x"]) {
        await post({ ...SAME_ORIGIN, "x-studio-view": bad });
      }
      // The CSV import of an object: a v1 proof and no view.
      await post({ ...SAME_ORIGIN, "x-studio-view": "new_order" }, ["packages", APP, "objects", "ledger", "import"]);
      // A GET of the action path: no proof and no view.
      await GET(req("http://x/api/studio/a", { headers: { ...SAME_ORIGIN, "x-studio-view": "new_order" } }), ctx(action));
      expect(seen).toHaveLength(8);
      for (const call of seen) {
        const h = call.init.headers as Record<string, string>;
        expect(Object.keys(h)).not.toContain("X-Studio-View");
        if (h["X-Studio-Direct"]) expect(h["X-Studio-Direct"].startsWith("v1.")).toBe(true);
      }
      expect((seen[0].init.headers as Record<string, string>)["X-Studio-Direct"]).toBeUndefined();
      expect((seen.at(-1)!.init.headers as Record<string, string>)["X-Studio-Direct"]).toBeUndefined();
    } finally {
      sign.mockRestore();
    }
  });

  // STU-L1c D1. Mutation: drop `!askedCall(req)` and each asked case turns red, because the
  // proxy signs it. Mutation: test `ask=1` only, and the `request_id`, `ask=0` and `a%73k` cases turn red.
  it("signs no POST whose query holds ask or request_id, and still forwards the query (L1c D1)", async () => {
    const action = ["apps", APP, "actions", "add"];
    const post = (qs: string, headers: Record<string, string> = {}) =>
      POST(req(`http://x/api/studio/a${qs}`, { method: "POST", body: "{}", headers: { ...SAME_ORIGIN, ...headers } }), ctx(action));
    const asked = ["?ask=1", "?ask=0", "?ask=", "?ask", "?request_id=r-1", "?request_id=",
      "?a%73k=1", "?x=1&request_id=r-2", "?ask=1&request_id=r-3"];
    for (const qs of asked) await post(qs, { "x-studio-view": "new_order" });
    expect(seen).toHaveLength(asked.length);
    seen.forEach((call, i) => {
      const h = call.init.headers as Record<string, string>;
      expect(Object.keys(h)).not.toContain("X-Studio-Direct");
      expect(Object.keys(h)).not.toContain("X-Studio-View");
      const qs = new URLSearchParams(asked[i].slice(1)).toString();
      expect(call.url).toBe(`http://gw.test/studio/apps/${APP}/actions/add?${qs}`);
    });
    seen.length = 0;
    // A member's own Save holds neither key, so it keeps the proof. So does a key that only looks like one.
    for (const qs of ["", "?asked=1", "?requestid=1", "?preview=1"]) await post(qs);
    expect(seen).toHaveLength(4);
    for (const call of seen) {
      expect(Object.keys(call.init.headers as Record<string, string>)).toContain("X-Studio-Direct");
    }
  });

  // STU-L1e (task 6191). A click write of a screen is a member's own Save: the query holds `click=<uuid>` and
  // no `ask` or `request_id`, so the proxy signs the proof and forwards the key. The case fails if
  // `askedCall` counts `click`.
  it("signs a POST whose query holds a click key, and forwards the key (STU-L1e)", async () => {
    const key = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
    await POST(req(`http://x/api/studio/a?click=${key}`, { method: "POST", body: "{}", headers: SAME_ORIGIN }),
      ctx(["apps", APP, "actions", "add"]));
    expect(seen).toHaveLength(1);
    expect(Object.keys(seen[0].init.headers as Record<string, string>)).toContain("X-Studio-Direct");
    expect(seen[0].url).toBe(`http://gw.test/studio/apps/${APP}/actions/add?click=${key}`);
    seen.length = 0;
    // A click key beside an ask is still an asked call: no proof.
    await POST(req(`http://x/api/studio/a?click=${key}&ask=1`, { method: "POST", body: "{}", headers: SAME_ORIGIN }),
      ctx(["apps", APP, "actions", "add"]));
    expect(Object.keys(seen[0].init.headers as Record<string, string>)).not.toContain("X-Studio-Direct");
  });

  // CONN-1 (task 7421). A read of a connected server needs the proof, and the gateway reads the mark in the query.
  it("signs a read of a connected server, and forwards its mark (CONN-1)", async () => {
    await POST(req("http://x/api/studio/a?connection=1", { method: "POST", body: "{}", headers: SAME_ORIGIN }),
      ctx(["apps", APP, "actions", "peek"]));
    expect(Object.keys(seen[0].init.headers as Record<string, string>)).toContain("X-Studio-Direct");
    expect(seen[0].url).toBe(`http://gw.test/studio/apps/${APP}/actions/peek?connection=1`);
  });

  it("forwards Retry-After on a 503", async () => {
    reply = () =>
      new Response(JSON.stringify({ detail: { code: "store_busy" } }), {
        status: 503,
        headers: { "Retry-After": "1" },
      });
    const res = await POST(
      req("http://x/api/studio/a", { method: "POST", body: "{}" }),
      ctx(["apps", APP, "actions", "add"]),
    );
    expect(res.status).toBe(503);
    expect(res.headers.get("Retry-After")).toBe("1");
    expect(await res.json()).toEqual({ detail: { code: "store_busy" } });
  });

  it("maps the ready-app routes: paths, codes and Retry-After (STU-K1b)", async () => {
    reply = () => new Response(JSON.stringify({ templates: [] }), { status: 200 });
    await GET(req("http://x/api/studio/templates"), ctx(["templates"]));
    expect(seen[0].url).toBe("http://gw.test/studio/templates");
    reply = () => new Response(JSON.stringify({ detail: "Not found" }), { status: 404 });
    expect((await GET(req("http://x/api/studio/templates"), ctx(["templates"]))).status).toBe(404);
    const make = (status: number, headers?: Record<string, string>) => {
      reply = () => new Response(JSON.stringify({ detail: { code: "x" } }), { status, headers });
      return POST(
        req("http://x/api/studio/packages/from-template", { method: "POST", body: JSON.stringify({ template: "t" }) }),
        ctx(["packages", "from-template"]),
      );
    };
    const created = await make(201);
    expect(created.status).toBe(201);
    expect(seen.at(-1)!.url).toBe("http://gw.test/studio/packages/from-template");
    expect(seen.at(-1)!.init.body).toBe(JSON.stringify({ template: "t" }));
    expect((await make(409)).status).toBe(409);
    expect((await make(422)).status).toBe(422);
    const busy = await make(503, { "Retry-After": "2" });
    expect(busy.status).toBe(503);
    expect(busy.headers.get("Retry-After")).toBe("2");
  });

  it("relays the draft files of a package: the path, based_on, the map and the codes (G8c)", async () => {
    const parts = ["packages", APP, "files"];
    reply = () => new Response(JSON.stringify({ files: {}, draft_files_sha256: null, writable: true, refusal: null }), { status: 200 });
    await GET(req(`http://x/api/studio/packages/${APP}/files`), ctx(parts));
    expect(seen.at(-1)!.url).toBe(`http://gw.test/studio/packages/${APP}/files`);
    const files = { "screens/App.tsx": "export default function App() { return null; }" };
    const put = (status: number) => {
      reply = () => new Response(JSON.stringify({ detail: { code: "x" } }), { status });
      return PUT(
        req(`http://x/api/studio/packages/${APP}/files?based_on=abc`, { method: "PUT", body: JSON.stringify(files) }),
        ctx(parts),
      );
    };
    expect((await put(200)).status).toBe(200);
    expect(seen.at(-1)!.url).toBe(`http://gw.test/studio/packages/${APP}/files?based_on=abc`);
    expect(seen.at(-1)!.init.method).toBe("PUT");
    expect(seen.at(-1)!.init.body).toBe(JSON.stringify(files));
    for (const status of [403, 409, 413, 422]) expect((await put(status)).status).toBe(status);
  });

  it("sends no Retry-After when the gateway sends none", async () => {
    const res = await GET(req("http://x/api/studio/skills"), ctx(["skills"]));
    expect(res.headers.get("Retry-After")).toBeNull();
  });

  it("sends a PUT and a DELETE (DELETE with no body)", async () => {
    await PUT(req("http://x/api/studio/a", { method: "PUT", body: "{}" }), ctx(["a"]));
    await DELETE(req("http://x/api/studio/a", { method: "DELETE" }), ctx(["a"]));
    expect(seen.map((s) => s.init.method)).toEqual(["PUT", "DELETE"]);
    expect(seen[1].init.body).toBeUndefined();
  });

  it("forwards the JSON body of a DELETE, with its content type (the confirm token of a package)", async () => {
    await DELETE(
      req("http://x/api/studio/packages/p", { method: "DELETE", body: JSON.stringify({ confirm: "t0" }), headers: { "content-type": "application/json" } }),
      ctx(["packages", "p"]),
    );
    expect(seen[0].init.method).toBe("DELETE");
    expect(seen[0].init.body).toBe('{"confirm":"t0"}');
    expect((seen[0].init.headers as Record<string, string>)["Content-Type"]).toBe("application/json");
  });

  it("drops a DELETE body that is not JSON", async () => {
    await DELETE(req("http://x/api/studio/a", { method: "DELETE", body: "not json" }), ctx(["a"]));
    expect(seen[0].init.body).toBeUndefined();
  });

  it("answers 401 with no identity and calls no gateway", async () => {
    state.identity = null;
    const res = await GET(req("http://x/api/studio/skills"), ctx(["skills"]));
    expect(res.status).toBe(401);
    expect(seen).toHaveLength(0);
  });

  it("answers 400 for an unsafe path and calls no gateway", async () => {
    const res = await GET(req("http://x/api/studio/x"), ctx(["..", "internal", "drain"]));
    expect(res.status).toBe(400);
    expect(seen).toHaveLength(0);
  });

  it("passes a 409 and a 422 body through unchanged", async () => {
    const d409 = { detail: "You already have a skill with this name. Choose another name." };
    reply = () => new Response(JSON.stringify(d409), { status: 409 });
    const a = await POST(req("http://x/api/studio/skills", { method: "POST", body: "{}" }), ctx(["skills"]));
    expect(a.status).toBe(409);
    expect(await a.json()).toEqual(d409);
    const d422 = { detail: "$.actions[2]: the catalog serves no action 'x'" };
    reply = () => new Response(JSON.stringify(d422), { status: 422 });
    const b = await POST(req("http://x/api/studio/skills", { method: "POST", body: "{}" }), ctx(["skills"]));
    expect(b.status).toBe(422);
    expect(await b.json()).toEqual(d422);
  });

  it("passes a 204 through", async () => {
    reply = () => new Response(null, { status: 204 });
    const res = await DELETE(req("http://x/api/studio/a", { method: "DELETE" }), ctx(["a"]));
    expect(res.status).toBe(204);
  });

  it("answers 502 when the gateway fails", async () => {
    reply = () => {
      throw new TypeError("fetch failed");
    };
    const res = await GET(req("http://x/api/studio/skills"), ctx(["skills"]));
    expect(res.status).toBe(502);
  });

  it("forwards If-Match of the PUT to settings/code, and of no other call (J7-UI)", async () => {
    // Mutation: drop `ifMatchOf` from the headers and the first expect fails.
    const token = "2026-12-01T10:00:00+00:00";
    const put = (path: string[], method: "PUT" | "POST" | "GET" = "PUT") =>
      (method === "PUT" ? PUT : method === "POST" ? POST : GET)(
        req(`http://x/api/studio/${path.join("/")}`, {
          method, headers: { "if-match": token, "x-user-email": "evil@example.com" },
          ...(method === "GET" ? {} : { body: JSON.stringify({ writers: [] }) }),
        }),
        ctx(path),
      );
    await put(["settings", "code"]);
    expect(seen[0].url).toBe("http://gw.test/studio/settings/code");
    expect(seen[0].init.headers as Record<string, string>).toMatchObject({ "If-Match": token });
    expect(Object.keys(seen[0].init.headers as Record<string, string>).sort()).toEqual(
      ["Authorization", "Content-Type", "If-Match"]);
    seen.length = 0;
    await put(["settings", "code", "pause"], "POST");
    await put(["settings", "code"], "GET");
    await put(["skills"]);
    await put(["settings", "code", "mine"]);
    await put(["x", "settings", "code"]);
    expect(seen).toHaveLength(5);
    for (const call of seen) {
      expect(Object.keys(call.init.headers as Record<string, string>)).not.toContain("If-Match");
    }
  });

  it("sends no If-Match when the browser sent none", async () => {
    await PUT(req("http://x/api/studio/settings/code", { method: "PUT", body: "{}" }), ctx(["settings", "code"]));
    expect(Object.keys(seen[0].init.headers as Record<string, string>)).not.toContain("If-Match");
  });

  it("adds no identity, no tenant and no header beyond gatewayHeaders and the proof (source check)", () => {
    const src = readFileSync(new URL("./route.ts", import.meta.url), "utf8");
    expect(src.toLowerCase()).not.toContain("x-user-email");
    expect(src.toLowerCase()).not.toContain("x-studio-direct");
    // STU-E3-2a: the view header is named once, in lib/gateway.ts, and only that helper sends it on.
    expect(src.toLowerCase()).not.toContain("x-studio-view");
    expect(src).not.toContain("organization_id");
    expect(src).not.toContain("STUDIO_DIRECT_KEY");
    expect(src).toContain("refuseUnsafePath(path)");
    // STU-FILE Q6: the upload branch is the second caller of gatewayHeaders. It adds the octet-stream type and
    // no proof ("posts the bytes to the exact path ... no proof" holds its keys).
    expect(src.match(/gatewayHeaders\(/g)).toHaveLength(2);
    expect(src.match(/studioDirectHeaders\(/g)).toHaveLength(1);
  });

  // STU-D13d fence: the file of a record is bytes. Mutation: parse each answer as JSON again,
  // and the PDF case fails, because the body turns into `{}`.
  it("passes a PDF answer through byte for byte, with its type, disposition, length, nosniff and cache rule only", async () => {
    const bytes = new Uint8Array([0x25, 0x50, 0x44, 0x46, 0x2d, 0x31, 0x2e, 0x37, 0x0a, 0x00, 0xff, 0xfe, 0x0d]);
    reply = () => new Response(bytes, {
      status: 200,
      headers: {
        "Content-Type": "application/pdf",
        "Content-Disposition": "inline; filename=\"a.pdf\"",
        "Content-Length": String(bytes.length),
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store",
        "Set-Cookie": "s=1",
        "X-Other": "no",
      },
    });
    const path = ["packages", APP, "objects", "report", "records", APP, "files", APP];
    const res = await GET(req(`http://x/api/studio/${path.join("/")}`), ctx(path));
    expect(res.status).toBe(200);
    expect(new Uint8Array(await res.arrayBuffer())).toEqual(bytes);
    expect(res.headers.get("content-type")).toBe("application/pdf");
    expect(res.headers.get("content-disposition")).toBe("inline; filename=\"a.pdf\"");
    expect(res.headers.get("content-length")).toBe(String(bytes.length));
    expect(res.headers.get("x-content-type-options")).toBe("nosniff");
    expect(res.headers.get("cache-control")).toBe("private, no-store");
    expect(res.headers.get("set-cookie")).toBeNull();
    expect(res.headers.get("x-other")).toBeNull();
    expect(seen[0].url).toBe(`http://gw.test/studio/${path.join("/")}`);
  });

  // STU-FILE slice 4 fence: an upload answers `Content-Security-Policy: sandbox`, and the BFF
  // passes it through, so the browser never runs the bytes. Mutation: drop the name from the
  // list of the file answer, and this goes red.
  it("passes the Content-Security-Policy of an upload answer through with the bytes", async () => {
    const bytes = new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0x00, 0xff]);
    reply = () => new Response(bytes, {
      status: 200,
      headers: {
        "Content-Type": "image/png",
        "Content-Disposition": "attachment; filename=\"a.png\"",
        "Content-Length": String(bytes.length),
        "Content-Security-Policy": "sandbox",
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store",
      },
    });
    const path = ["packages", APP, "objects", "report", "records", APP, "files", APP];
    const res = await GET(req(`http://x/api/studio/${path.join("/")}`), ctx(path));
    expect(res.status).toBe(200);
    expect(new Uint8Array(await res.arrayBuffer())).toEqual(bytes);
    expect(res.headers.get("content-security-policy")).toBe("sandbox");
    expect(res.headers.get("content-disposition")).toBe("attachment; filename=\"a.png\"");
    expect(res.headers.get("x-content-type-options")).toBe("nosniff");
  });

  it("keeps the JSON path for a JSON answer: the parsed body, the status and Retry-After", async () => {
    reply = () => new Response(JSON.stringify({ detail: { code: "not_found" } }), {
      status: 404, headers: { "Content-Type": "application/json", "Retry-After": "3", "X-Other": "no" },
    });
    const res = await GET(req("http://x/api/studio/packages"), ctx(["packages"]));
    expect(res.status).toBe(404);
    expect(await res.json()).toEqual({ detail: { code: "not_found" } });
    expect(res.headers.get("content-type")).toContain("application/json");
    expect(res.headers.get("retry-after")).toBe("3");
    expect(res.headers.get("x-other")).toBeNull();
  });
});

describe("the logo of an app (STU-LOGO)", () => {
  it("sends the bytes of a PUT to packages/<id>/logo as they are", async () => {
    const bytes = new Uint8Array([137, 80, 78, 71, 1, 2, 3]);
    await PUT(req("http://x/api/studio/packages/p/logo", { method: "PUT", body: bytes }), ctx(["packages", "p", "logo"]));
    const sent = seen[0].init;
    expect(new Uint8Array(sent.body as ArrayBuffer)).toEqual(bytes);
    expect((sent.headers as Record<string, string>)["Content-Type"]).toBe("application/octet-stream");
  });
  it("keeps a PUT to another path JSON", async () => {
    await PUT(req("http://x/api/studio/packages/p/draft", { method: "PUT", body: "{\"a\":1}" }), ctx(["packages", "p", "draft"]));
    expect(seen[0].init.body).toBe('{"a":1}');
  });
  it("passes a PNG answer through as bytes, with a short private cache", async () => {
    reply = () => new Response(new Uint8Array([137, 80, 78, 71]), { status: 200, headers: { "Content-Type": "image/png", "Set-Cookie": "x=1" } });
    const res = await GET(req("http://x/api/studio/packages/p/logo?size=64"), ctx(["packages", "p", "logo"]));
    expect(res.headers.get("Content-Type")).toBe("image/png");
    expect(res.headers.get("Cache-Control")).toBe("private, max-age=300");
    expect(res.headers.get("Set-Cookie")).toBeNull();
    expect(new Uint8Array(await res.arrayBuffer())).toEqual(new Uint8Array([137, 80, 78, 71]));
  });
  it("lets a PNG from any other path fall to the JSON path", async () => {
    reply = () => new Response(new Uint8Array([1]), { status: 200, headers: { "Content-Type": "image/png" } });
    const res = await GET(req("http://x/api/studio/skills"), ctx(["skills"]));
    expect(res.headers.get("Content-Type")).toMatch(/json/);
  });
  // PR 4187 re-review: Node's fetch stops at 300 s with no headers, and the gateway still makes the logo.
  it("answers logo_pending when the fetch of a logo POST gives up after it was sent", async () => {
    reply = () => { throw new TypeError("fetch failed", { cause: { code: "UND_ERR_HEADERS_TIMEOUT" } }); };
    const res = await POST(req("http://x/api/studio/packages/p/logo", { method: "POST", body: "{}" }), ctx(["packages", "p", "logo"]));
    expect(res.status).toBe(504);
    expect(await res.json()).toEqual({ detail: { code: LOGO_PENDING_CODE, message: LOGO_PENDING } });
  });
  it("keeps the plain failure for a logo POST that never reached the gateway, and for any other call", async () => {
    reply = () => { throw new TypeError("fetch failed", { cause: { code: "ECONNREFUSED" } }); };
    const refused = await POST(req("http://x/api/studio/packages/p/logo", { method: "POST", body: "{}" }), ctx(["packages", "p", "logo"]));
    expect(refused.status).toBe(502);
    expect(await refused.json()).not.toHaveProperty("detail");
    reply = () => { throw new TypeError("fetch failed", { cause: { code: "UND_ERR_HEADERS_TIMEOUT" } }); };
    const other = await POST(req("http://x/api/studio/packages/p/draft", { method: "POST", body: "{}" }), ctx(["packages", "p", "draft"]));
    expect(other.status).toBe(502);
  });
  it("waits longer for the picture of a logo than for any other call", () => {
    const src = readFileSync(new URL("./route.ts", import.meta.url), "utf8");
    expect(src).toMatch(/method === "POST" && isPicturePost\(path\) \? 780_000 : 60_000/);
  });
});

describe("the graphics of an app (STU-ART)", () => {
  const PATH = ["packages", "p", "assets", "urgent"];
  const URL_ = "http://x/api/studio/packages/p/assets/urgent";
  it("sends the bytes of a PUT as they are", async () => {
    const bytes = new Uint8Array([137, 80, 78, 71, 1, 2, 3]);
    await PUT(req(`${URL_}?kind=icon`, { method: "PUT", body: bytes }), ctx(PATH));
    expect(new Uint8Array(seen[0].init.body as ArrayBuffer)).toEqual(bytes);
  });
  it("passes a WebP answer through with the cache rule of the gateway", async () => {
    reply = () => new Response(new Uint8Array([1, 2]), { status: 200, headers: { "Content-Type": "image/webp", "Cache-Control": "private, no-cache", "Set-Cookie": "x=1" } });
    const res = await GET(req(URL_), ctx(PATH));
    expect(res.headers.get("Content-Type")).toBe("image/webp");
    expect(res.headers.get("Cache-Control")).toBe("private, no-cache");
    expect(res.headers.get("Set-Cookie")).toBeNull();
  });
  it("answers art_pending when the fetch of a generate gives up after it was sent", async () => {
    reply = () => { throw new TypeError("fetch failed", { cause: { code: "UND_ERR_HEADERS_TIMEOUT" } }); };
    const res = await POST(req(URL_, { method: "POST", body: "{}" }), ctx(PATH));
    expect(res.status).toBe(504);
    expect((await res.json()).detail.code).toBe("art_pending");
  });
});

describe("the upload of a file (STU-FILE Q6, slice 6, task 5774)", () => {
  // Mutations, each run once (2026-12-09): drop the `sameOrigin` check of `forwardUpload` and "refuses a
  // request from another origin" turns red. Drop the length check and "a big Content-Length" turns red. Drop
  // `takeUploadSlot` and "a third upload of one member" turns red.
  const PKG = "6f1f7a3e-2b0f-4f43-a3a5-0d3f8f6f9c11";
  const PATH = ["packages", PKG, "objects", "expense", "files"];
  const URL_ = `http://x/api/studio/packages/${PKG}/objects/expense/files?field=receipt&name=a%20b.png`;
  const PNG = new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10, 1, 2]);
  const upload = (headers: Record<string, string> = {}, body: Uint8Array = PNG) => {
    const r = req(URL_, {
      method: "POST",
      body: body as unknown as BodyInit,
      headers: { ...SAME_ORIGIN, "content-length": String(body.byteLength), "content-type": "application/octet-stream", ...headers },
    });
    const read = vi.spyOn(r, "arrayBuffer");
    return { r, read };
  };

  beforeEach(async () => {
    (await import("@/lib/studio/uploadSlots")).resetUploadSlots();
  });

  it("posts the bytes to the exact path as application/octet-stream, with the query and no proof", async () => {
    reply = () => new Response(JSON.stringify({ id: "f1", name: "a b.png", mime: "image/png", size_bytes: 10 }), { status: 201 });
    const { r } = upload();
    const res = await POST(r, ctx(PATH));
    expect(res.status).toBe(201);
    expect(await res.json()).toEqual({ id: "f1", name: "a b.png", mime: "image/png", size_bytes: 10 });
    expect(seen).toHaveLength(1);
    expect(seen[0].url).toBe(`http://gw.test/studio/packages/${PKG}/objects/expense/files?field=receipt&name=a+b.png`);
    const headers = seen[0].init.headers as Record<string, string>;
    expect(headers["Content-Type"]).toBe("application/octet-stream");
    expect(Object.keys(headers).sort()).toEqual(["Authorization", "Content-Type"]);
    expect(headers["X-Studio-Direct"]).toBeUndefined();
    expect(new Uint8Array(seen[0].init.body as ArrayBuffer)).toEqual(PNG);
  });

  it("waits 120 s for the gateway", () => {
    const src = readFileSync(new URL("./route.ts", import.meta.url), "utf8");
    expect(src).toMatch(/signal: AbortSignal\.timeout\(120_000\)/);
  });

  it("refuses a request from another origin with 403, and reads no body", async () => {
    const { r, read } = upload({ "sec-fetch-site": "same-site" });
    const res = await POST(r, ctx(PATH));
    expect(res.status).toBe(403);
    expect(read).not.toHaveBeenCalled();
    expect(seen).toEqual([]);
  });

  it("refuses a big Content-Length, or none, with 413 before the body read", async () => {
    const big = upload({ "content-length": String(15 * 1024 * 1024 + 1) });
    const res = await POST(big.r, ctx(PATH));
    expect(res.status).toBe(413);
    expect((await res.json()).detail.code).toBe("file_too_large");
    expect(big.read).not.toHaveBeenCalled();
    const none = upload({ "content-length": "" });
    expect((await POST(none.r, ctx(PATH))).status).toBe(413);
    expect(none.read).not.toHaveBeenCalled();
    expect(seen).toEqual([]);
  });

  it("refuses a body longer than its Content-Length, and forwards nothing", async () => {
    const { r } = upload({ "content-length": "4" });
    const res = await POST(r, ctx(PATH));
    expect(res.status).toBe(413);
    expect(seen).toEqual([]);
  });

  it("refuses a third upload of one member in flight with 503 and Retry-After, before the read", async () => {
    let open: (r: Response) => void = () => undefined;
    const gate = new Promise<Response>((resolve) => { open = resolve; });
    reply = () => gate as unknown as Response;
    const first = POST(upload().r, ctx(PATH));
    const second = POST(upload().r, ctx(PATH));
    await vi.waitFor(() => expect(seen).toHaveLength(2));
    const third = upload();
    const res = await POST(third.r, ctx(PATH));
    expect(res.status).toBe(503);
    expect(res.headers.get("Retry-After")).toBe("2");
    expect((await res.json()).detail.code).toBe("store_busy");
    expect(third.read).not.toHaveBeenCalled();
    // Another member still has slots of their own.
    state.identity = { email: "b@example.com" };
    const other = POST(upload().r, ctx(PATH));
    await vi.waitFor(() => expect(seen).toHaveLength(3));
    open(new Response(JSON.stringify({ id: "f" }), { status: 201 }));
    expect((await first).status).toBe(201);
    expect((await second).status).toBe(201);
    expect((await other).status).toBe(201);
    // The slots went back when the requests ended.
    const { uploadSlotsInUse } = await import("@/lib/studio/uploadSlots");
    expect(uploadSlotsInUse()).toEqual({ total: 0, members: 0 });
  });

  it("bounds the process at 8 uploads in flight", async () => {
    const { takeUploadSlot, UPLOADS_TOTAL, UPLOADS_PER_MEMBER } = await import("@/lib/studio/uploadSlots");
    expect([UPLOADS_PER_MEMBER, UPLOADS_TOTAL]).toEqual([2, 8]);
    const held = Array.from({ length: 8 }, (_, i) => takeUploadSlot(`m${i}@example.com`));
    expect(held.every(Boolean)).toBe(true);
    const { r, read } = upload();
    expect((await POST(r, ctx(PATH))).status).toBe(503);
    expect(read).not.toHaveBeenCalled();
    held.forEach((s) => s?.release());
  });

  it("gives the slot back when the gateway fails", async () => {
    reply = () => { throw new Error("down"); };
    expect((await POST(upload().r, ctx(PATH))).status).toBe(502);
    const { uploadSlotsInUse } = await import("@/lib/studio/uploadSlots");
    expect(uploadSlotsInUse().total).toBe(0);
  });

  it("keeps the JSON path for a POST to any other files path", async () => {
    await POST(req(`http://x/api/studio/packages/${PKG}/objects/expense/files/x`, { method: "POST", body: "{}", headers: SAME_ORIGIN }),
      ctx([...PATH, "x"]));
    expect((seen[0].init.headers as Record<string, string>)["Content-Type"]).toBe("application/json");
    await POST(req(`http://x/api/studio/packages/nope/objects/expense/files`, { method: "POST", body: "{}", headers: SAME_ORIGIN }),
      ctx(["packages", "nope", "objects", "expense", "files"]));
    expect((seen[1].init.headers as Record<string, string>)["Content-Type"]).toBe("application/json");
  });
});
