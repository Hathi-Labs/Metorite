// `/api/admin/usage/members.csv` relays the CSV of the usage report
// (ORG-USAGE-2c, task 6260, launch_surface.md §12.8).
//
// It forwards `start` and `end` only, relays the status and the two file
// headers of the gateway, and sets no-store. The BOM half is in
// `src/lib/export.test.ts`, which runs this proxy with the other two.
//
// Mutations (R7), run on 2026-12-22, each red here:
// - forward the whole query string: "forwards start and end, and nothing else".
// - drop the Cache-Control line: "relays the file with the gateway's name".
import { beforeEach, describe, expect, it, vi } from "vitest";
import { NextRequest, NextResponse } from "next/server";

const identity = vi.hoisted(() => ({ signedIn: true }));

vi.mock("@/lib/gateway", () => ({
  GATEWAY_URL: "http://gw.test",
  requireIdentity: async () =>
    identity.signedIn
      ? { email: "a@example.com" }
      : NextResponse.json({ detail: "Not signed in" }, { status: 401 }),
  gatewayHeaders: async (extra: Record<string, string> = {}) => ({
    ...extra,
    "X-User-Email": "a@example.com",
  }),
  gatewayFetch: (input: RequestInfo | URL, init?: RequestInit) => fetch(input, init),
}));

const asked: string[] = [];

function stubGateway(reply: () => Response) {
  asked.length = 0;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      asked.push(String(input));
      return reply();
    }),
  );
}

async function get(query: string) {
  const { GET } = await import("./route");
  return GET(new NextRequest(`http://app.test/api/admin/usage/members.csv${query}`));
}

const DISPOSITION = 'attachment; filename="usage-2025-11-01-to-2025-11-30.csv"';

describe("/api/admin/usage/members.csv", () => {
  beforeEach(() => {
    vi.unstubAllGlobals();
    identity.signedIn = true;
  });

  it("relays the file with the gateway's name, its type and no-store", async () => {
    stubGateway(
      () =>
        new Response("\uFEFFMember,Days active\r\n", {
          status: 200,
          headers: {
            "content-type": "text/csv; charset=utf-8",
            "content-disposition": DISPOSITION,
            "x-export-rows": "12",
          },
        }),
    );
    const res = await get("?start=2025-11-01&end=2025-11-30");
    expect(res.status).toBe(200);
    expect(res.headers.get("content-type")).toBe("text/csv; charset=utf-8");
    expect(res.headers.get("content-disposition")).toBe(DISPOSITION);
    expect(res.headers.get("x-export-rows")).toBe("12");
    expect(res.headers.get("cache-control")).toBe("no-store");
  });

  it("forwards start and end, and nothing else", async () => {
    stubGateway(() => new Response("x", { status: 200, headers: { "content-type": "text/csv" } }));
    await get("?start=2025-11-01&end=2025-11-30&org=other&member=b@example.com");
    expect(asked).toEqual([
      "http://gw.test/admin/usage/members.csv?start=2025-11-01&end=2025-11-30",
    ]);
  });

  it("sends no query when the page names no range", async () => {
    stubGateway(() => new Response("x", { status: 200, headers: { "content-type": "text/csv" } }));
    await get("");
    expect(asked).toEqual(["http://gw.test/admin/usage/members.csv"]);
  });

  it.each([
    [422, { detail: "a range is at most 365 days" }],
    [403, { detail: "Missing permission: admin:audit:read" }],
    [404, { detail: "Not Found" }],
  ])("keeps a %i refusal of the gateway as JSON", async (status, body) => {
    stubGateway(
      () =>
        new Response(JSON.stringify(body), {
          status,
          headers: { "content-type": "application/json" },
        }),
    );
    const res = await get("?start=2024-01-01&end=2024-12-31");
    expect(res.status).toBe(status);
    expect(res.headers.get("content-type")).toContain("application/json");
    expect(res.headers.get("content-disposition")).toBeNull();
    expect(res.headers.get("cache-control")).toBe("no-store");
    expect(JSON.parse(new TextDecoder().decode(await res.arrayBuffer()))).toEqual(body);
  });

  it("answers 401 with no gateway call for a caller who is not signed in", async () => {
    identity.signedIn = false;
    stubGateway(() => new Response("never", { status: 200 }));
    const res = await get("?start=2025-11-01&end=2025-11-30");
    expect(res.status).toBe(401);
    expect(asked).toEqual([]);
  });

  it("answers 502 when the gateway does not answer", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        throw new TypeError("fetch failed");
      }),
    );
    const res = await get("?start=2025-11-01&end=2025-11-30");
    expect(res.status).toBe(502);
    expect(res.headers.get("cache-control")).toBe("no-store");
  });
});
