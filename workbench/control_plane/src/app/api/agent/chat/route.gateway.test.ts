// The direct mode of `/api/agent/chat` and the flag CHAT_DIRECT_VIA_GATEWAY
// (task 6800, PLN-6b).
//
// Off or unset: the request is the one the route sent before the flag, field
// for field, with the LLM bearer. On: the route calls the gateway door
// `/chat/helper-stream` with the member's `gatewayHeaders`, and the LLM master
// key never leaves the server.
//
// Mutations: send the master key on the door call, and an "on" test fails.
// Change a field or its order in the old body, and the "off" test fails.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { NextRequest } from "next/server";

const MASTER_KEY = "mk-" + "q".repeat(24);
const IDENTITY = {
  "Content-Type": "application/json",
  Authorization: `Bearer it-${"z".repeat(24)}`,
  "X-User-Email": "a@example.com",
  "X-User-Role": "employee",
};

const seam = vi.hoisted(() => ({
  calls: [] as { url: string; init: RequestInit }[],
  headerArgs: [] as Record<string, string>[],
  reply: (): Response => new Response("", { status: 200 }),
}));

vi.mock("@/auth", () => ({
  isAuthEnabled: true,
  auth: async () => ({ user: { email: "a@example.com" } }),
}));
vi.mock("@/lib/gateway", () => ({
  GATEWAY_URL: "http://gw.test",
  requireIdentity: async () => ({ email: "a@example.com" }),
  gatewayHeaders: async (extra: Record<string, string> = {}) => {
    seam.headerArgs.push(extra);
    return { ...extra, ...IDENTITY };
  },
  gatewayFetch: async (url: string, init: RequestInit) => {
    seam.calls.push({ url, init });
    return seam.reply();
  },
}));

const HISTORY = [
  { role: "system", content: "dropped" },
  { role: "user", content: "Hi" },
  { role: "assistant", content: "Hello" },
];
const MESSAGES = [
  { role: "system", content: "Be brief." },
  { role: "user", content: "Hi" },
  { role: "assistant", content: "Hello" },
  { role: "user", content: "Deals?" },
];

const ask = async (over: Record<string, unknown> = {}) => {
  vi.resetModules();
  const { POST } = await import("./route");
  return POST(
    new NextRequest("http://app.test/api/agent/chat", {
      method: "POST",
      headers: { "X-User-Email": "eve@other.test", "X-CC-Member": "eve@other.test" },
      body: JSON.stringify({
        agentName: "Ava", message: "Deals?", messages: HISTORY, threadId: "t1",
        mode: "litellm", context: " Be brief. ", member: "eve@other.test", ...over,
      }),
    }),
  );
};

const frame = (v: unknown) => `data: ${JSON.stringify(v)}\n\n`;
const piece = (delta: Record<string, string>) => frame({ choices: [{ index: 0, delta }] });
const events = async (res: Response) =>
  (await res.text()).split("\n\n").filter(Boolean).map((l) => JSON.parse(l.slice(6)));

async function expectTheOldRequest() {
  expect(await events(await ask())).toEqual([
    { type: "reasoning", content: "hm" },
    { type: "delta", content: "Two." },
    { type: "done" },
  ]);
  expect(seam.calls).toHaveLength(1);
  const { url, init } = seam.calls[0];
  expect(url).toBe("http://llm.test/v1/chat/completions");
  expect(Object.keys(init)).toEqual(["method", "headers", "body", "signal"]);
  expect(init.headers).toEqual({
    "Content-Type": "application/json",
    Authorization: `Bearer ${MASTER_KEY}`,
  });
  expect(init.body).toBe(
    JSON.stringify({ model: "tier2-sonnet", messages: MESSAGES, stream: true }),
  );
  expect(seam.headerArgs).toEqual([]);
}

describe("/api/agent/chat, the direct mode, with CHAT_DIRECT_VIA_GATEWAY", () => {
  beforeEach(() => {
    seam.calls.length = 0;
    seam.headerArgs.length = 0;
    seam.reply = () =>
      new Response(piece({ reasoning_content: "hm" }) + piece({ content: "Two." }) + "data: [DONE]\n\n");
    vi.stubEnv("COPILOT_LLM_BASE_URL", "http://llm.test/v1");
    vi.stubEnv("LITELLM_MASTER_KEY", MASTER_KEY);
  });
  afterEach(() => {
    vi.unstubAllEnvs();
  });

  it.each([[undefined], [""], ["0"], ["false"], ["yes"]])(
    "off (%j): sends the old request, byte for byte",
    async (flag) => {
      if (flag !== undefined) vi.stubEnv("CHAT_DIRECT_VIA_GATEWAY", flag);
      else delete process.env.CHAT_DIRECT_VIA_GATEWAY;
      await expectTheOldRequest();
    },
  );

  // Aroh runs with this flag on for the suggestions and the compaction. It must
  // not move the direct mode.
  it("CHAT_HELPER_VIA_GATEWAY alone: still the old request, byte for byte", async () => {
    delete process.env.CHAT_DIRECT_VIA_GATEWAY;
    vi.stubEnv("CHAT_HELPER_VIA_GATEWAY", "1");
    await expectTheOldRequest();
  });

  it("off: a refusal keeps the old words", async () => {
    seam.reply = () => new Response("no", { status: 402 });
    expect(await events(await ask())).toEqual([
      { type: "error", content: "LiteLLM error: no", code: "credits" },
    ]);
  });

  it.each([["1"], ["true"]])(
    "on (%j): calls the gateway door as the member, never with the master key",
    async (flag) => {
      vi.stubEnv("CHAT_DIRECT_VIA_GATEWAY", flag);
      expect(await events(await ask({ model: "tier3-opus" }))).toEqual([
        { type: "reasoning", content: "hm" },
        { type: "delta", content: "Two." },
        { type: "done" },
      ]);
      expect(seam.calls).toHaveLength(1);
      const { url, init } = seam.calls[0];
      expect(url).toBe("http://gw.test/chat/helper-stream");
      expect(init.method).toBe("POST");
      expect(init.headers).toEqual(IDENTITY);
      expect(JSON.parse(String(init.body))).toEqual({ model: "tier3-opus", messages: MESSAGES });
      const sent = JSON.stringify({ url, headers: init.headers, body: init.body });
      expect(sent).not.toContain(MASTER_KEY);
      expect(sent).not.toContain("eve@other.test");
    },
  );

  it.each([
    [402, { detail: { code: "credits", message: "Out of credits." } }, "credits", "Out of credits."],
    [403, { detail: { code: "no_seat", message: "Refused." } }, "no_seat", "Refused."],
    [502, { detail: { code: "ai_unavailable", message: "Down." } }, "ai_unavailable", "Down."],
    // The gate of the gateway, whose detail is a plain string.
    [401, { detail: "Authentication required" }, "signed_out", "status 401"],
    [422, "not json", "model_refused", "status 422"],
  ])("on: a %d keeps its meaning", async (status, body, code, content) => {
    vi.stubEnv("CHAT_DIRECT_VIA_GATEWAY", "1");
    seam.reply = () =>
      new Response(typeof body === "string" ? body : JSON.stringify(body), { status });
    expect(await events(await ask())).toEqual([{ type: "error", code, content }]);
  });

  it("on: a fault after the first piece ends in an error, and never in done", async () => {
    vi.stubEnv("CHAT_DIRECT_VIA_GATEWAY", "1");
    seam.reply = () =>
      new Response(piece({ content: "Tw" }) + frame({ error: { code: "timeout", message: "Slow." } }));
    expect(await events(await ask())).toEqual([
      { type: "delta", content: "Tw" },
      { type: "error", code: "timeout", content: "Slow." },
    ]);
  });

  it("on: a member who leaves ends the call to the door", async () => {
    vi.stubEnv("CHAT_DIRECT_VIA_GATEWAY", "1");
    seam.reply = () => new Response(new ReadableStream({
      start: (c) => c.enqueue(new TextEncoder().encode(piece({ content: "Tw" }))),
    }));
    const reader = (await ask()).body!.getReader();
    await reader.read();
    const signal = seam.calls[0].init.signal!;
    expect(signal.aborted).toBe(false);
    await reader.cancel();
    expect(signal.aborted).toBe(true);
  });
});
