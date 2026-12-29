/**
 * The three seat-tier routes of the operator console (PLN-5b): each one is
 * behind the gate, each one calls its own Console door as the signed-in
 * operator, and each one relays a refusal unchanged.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

const jar = vi.hoisted(() => ({ value: undefined as string | undefined }));
vi.mock("next/headers", () => ({
  cookies: async () => ({
    get: (name: string) => (name === "operator_session" && jar.value ? { value: jar.value } : undefined),
  }),
}));

import { SESSION_COOKIE } from "@/lib/identity";
import { GET as summary } from "./summary/route";
import { POST as move } from "./tier/route";
import { POST as cancel } from "./tier/cancel/route";

const SESSION = `cc_sess_${"a".repeat(12)}_${"b".repeat(43)}`;
const sent = vi.fn();
let answer = { status: 200, body: "{}" };

beforeEach(() => {
  expect(SESSION_COOKIE).toBe("operator_session");
  jar.value = SESSION;
  sent.mockReset();
  answer = { status: 200, body: "{}" };
  vi.stubEnv("OPERATOR_IDENTITY_ENABLED", "true");
  vi.stubEnv("CUSTOMER_CONSOLE_URL", "http://console.test");
  vi.stubEnv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", "shared-token");
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    sent(init.method, url, (init.headers as Record<string, string>).Authorization, init.body);
    return new Response(answer.body, { status: answer.status });
  });
});

const post = (body: unknown) =>
  new Request("http://operator.test/x", { method: "POST", body: JSON.stringify(body) });
const read = (query: string) => new Request(`http://operator.test/x${query}`);

const BODY = { org_slug: "kite", member_email: "ana@kite.example", seat_tier: "pro" };
const CALLS = [
  ["tier", () => move(post(BODY)), "POST", "/registry/seats/tier"],
  ["tier/cancel", () => cancel(post(BODY)), "POST", "/registry/seats/tier/cancel"],
  ["summary", () => summary(read("?org_slug=kite")), "GET", "/billing/summary?org_slug=kite"],
] as const;

it("the summary route reads the org of the request, and no other", async () => {
  await summary(read("?org_slug=other%26co"));
  await summary(read(""));
  expect(sent.mock.calls.map((c) => c[1])).toEqual([
    "http://console.test/billing/summary?org_slug=other%26co",
    "http://console.test/billing/summary?org_slug=",
  ]);
});

describe.each(CALLS)("%s", (_name, call, method, path) => {
  it("calls its own door with the session of the operator", async () => {
    expect((await call()).status).toBe(200);
    expect(sent.mock.calls).toEqual([
      [method, `http://console.test${path}`, `Bearer ${SESSION}`,
        method === "POST" ? JSON.stringify(BODY) : undefined],
    ]);
  });
  it("refuses with no session, and calls nothing", async () => {
    jar.value = undefined;
    expect((await call()).status).toBe(401);
    expect(sent).not.toHaveBeenCalled();
  });
  it("relays a refusal unchanged", async () => {
    answer = { status: 409, body: '{"detail":{"reason":"no_seat","message":"m"}}' };
    const res = await call();
    expect(res.status).toBe(409);
    expect(await res.text()).toBe(answer.body);
  });
});
