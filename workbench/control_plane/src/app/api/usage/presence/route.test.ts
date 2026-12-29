// USG-2: `POST /api/usage/presence` relays the body as it came. The gateway owns
// the closed list, and the session names the member and the org (R11).
import { beforeEach, expect, it, vi } from "vitest";

const seam = vi.hoisted(() => ({
  calls: [] as { path: string; init: RequestInit }[],
  fail: false,
}));
vi.mock("@/lib/gateway", () => ({
  proxyToGateway: async (path: string, init: RequestInit) => {
    seam.calls.push({ path, init });
    if (seam.fail) throw new Error("zz-detail");
    return new Response('{"on":true}');
  },
}));

import { POST } from "./route";

const request = (body: string) =>
  new Request("https://app.example/api/usage/presence?org=other", { method: "POST", body }) as never;

beforeEach(() => {
  seam.calls.length = 0;
  seam.fail = false;
});

it("sends the body on, with a limit and with no query", async () => {
  const res = await POST(request('{"module":"crm"}'));
  expect(await res.json()).toEqual({ on: true });
  expect(seam.calls).toHaveLength(1);
  expect(seam.calls[0].path).toBe("/usage/presence");
  expect(seam.calls[0].init.method).toBe("POST");
  expect(seam.calls[0].init.body).toBe('{"module":"crm"}');
  expect(seam.calls[0].init.signal).toBeInstanceOf(AbortSignal);
});

it("answers 502 with no detail when the gateway does not answer, and logs nothing", async () => {
  const log = vi.spyOn(console, "error");
  seam.fail = true;
  const res = await POST(request("{}"));
  expect(res.status).toBe(502);
  expect(await res.json()).toEqual({ detail: "Gateway unreachable." });
  expect(log).not.toHaveBeenCalled();
});
