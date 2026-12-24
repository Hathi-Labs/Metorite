// `/api/chat/sessions/[id]/compact` and the flag CHAT_HELPER_VIA_GATEWAY
// (task 6408).
//
// Off or unset: the request is the one the route sent before the flag, byte
// for byte. The test builds that request from a literal copy of the old code.
// On: the route calls the gateway door `/chat/helper-completion` with the
// member's `gatewayHeaders`, and the LLM master key never leaves the server.
// A failed or blank summary keeps every message, as before (task 1128).
//
// Mutations: send the master key on the door call, and the "on" test fails.
// Change a field or its order in the old body, and the "off" test fails.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { NextRequest } from "next/server";

const MASTER_KEY = "mk-" + "q".repeat(24);
const INTERNAL = "it-" + "z".repeat(24);
const IDENTITY = {
  "Content-Type": "application/json",
  Authorization: `Bearer ${INTERNAL}`,
  "X-User-Email": "a@example.com",
  "X-User-Role": "employee",
};

const seam = vi.hoisted(() => ({
  calls: [] as { url: string; init: RequestInit }[],
  headerArgs: [] as Record<string, string>[],
  reply: (): Response => new Response("{}", { status: 200 }),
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

const MESSAGES = Array.from({ length: 10 }, (_, i) => ({
  id: `m${i}`,
  role: i % 2 ? "assistant" : "user",
  content: `turn ${i}`,
  timestamp: i,
}));

const TRANSCRIPT = "User: turn 0\n\nAssistant: turn 1\n\nUser: turn 2\n\nAssistant: turn 3";

/** The messages, as the route built them before task 6408. */
const OLD_MESSAGES = [
  {
    role: "system",
    content:
      "You are a conversation summariser. Create a dense, structured summary of the " +
      "conversation excerpt below. Preserve ALL important facts, decisions, context, " +
      "entities (names, IDs, dollar values, dates), open action items, and key conclusions. " +
      "Format as tightly grouped bullet points under short headings. " +
      "This summary will be injected as context at the start of an ongoing AI-agent chat — " +
      "it must be comprehensive enough that the agent can continue seamlessly without the " +
      "original messages. Do NOT include filler or meta-commentary.",
  },
  { role: "user", content: TRANSCRIPT },
];

/** The body string, as the route built it before task 6408. */
const OLD_BODY = JSON.stringify({
  model: "tier-fast",
  thinking: { type: "disabled" },
  max_tokens: 1_200,
  temperature: 0.2,
  messages: OLD_MESSAGES,
});

const compact = async () => {
  vi.resetModules();
  const { POST } = await import("./route");
  const req = new NextRequest("http://app.test/api/chat/sessions/s1/compact", {
    method: "POST",
    body: JSON.stringify({ messages: MESSAGES, keepLast: 6 }),
  });
  return POST(req, { params: Promise.resolve({ sessionId: "s1" }) });
};

describe("/api/chat/sessions/[id]/compact with CHAT_HELPER_VIA_GATEWAY", () => {
  beforeEach(() => {
    seam.calls.length = 0;
    seam.headerArgs.length = 0;
    vi.stubEnv("COPILOT_LLM_BASE_URL", "http://llm.test");
    vi.stubEnv("LITELLM_MASTER_KEY", MASTER_KEY);
    vi.stubEnv("SUGGESTION_MODEL", "");
  });
  afterEach(() => {
    vi.unstubAllEnvs();
  });

  it.each([[undefined], [""], ["0"], ["false"], ["yes"]])(
    "off (%j): sends the old request, byte for byte",
    async (flag) => {
      if (flag !== undefined) vi.stubEnv("CHAT_HELPER_VIA_GATEWAY", flag);
      else delete process.env.CHAT_HELPER_VIA_GATEWAY;
      seam.reply = () =>
        new Response(JSON.stringify({ choices: [{ message: { content: "- Acme at stage 3" } }] }));
      const res = await compact();
      expect(res.status).toBe(200);
      const data = await res.json();
      expect(data.compacted).toBe(true);
      expect(data.messages[0].content).toContain("Acme at stage 3");
      expect(seam.calls).toHaveLength(1);
      const { url, init } = seam.calls[0];
      expect(url).toBe("http://llm.test/v1/chat/completions");
      expect(Object.keys(init)).toEqual(["method", "headers", "body"]);
      expect(init.method).toBe("POST");
      expect(init.headers).toEqual({
        "Content-Type": "application/json",
        Authorization: `Bearer ${MASTER_KEY}`,
      });
      expect(Object.keys(init.headers as object)).toEqual(["Content-Type", "Authorization"]);
      expect(init.body).toBe(OLD_BODY);
      expect(seam.headerArgs).toEqual([]);
    },
  );

  it.each([["1"], ["true"]])(
    "on (%j): calls the gateway door as the member, never with the master key",
    async (flag) => {
      vi.stubEnv("CHAT_HELPER_VIA_GATEWAY", flag);
      seam.reply = () => new Response(JSON.stringify({ content: "- Acme at stage 3" }));
      const res = await compact();
      expect(res.status).toBe(200);
      const data = await res.json();
      expect(data).toMatchObject({ compacted: true, removedCount: 4 });
      expect(data.messages).toHaveLength(7);
      expect(data.messages[0].content).toContain("Acme at stage 3");
      expect(seam.calls).toHaveLength(1);
      const { url, init } = seam.calls[0];
      expect(url).toBe("http://gw.test/chat/helper-completion");
      expect(init.method).toBe("POST");
      expect(seam.headerArgs).toEqual([{ "Content-Type": "application/json" }]);
      expect(init.headers).toEqual(IDENTITY);
      expect(JSON.parse(String(init.body))).toEqual({
        kind: "compact",
        model: "tier-fast",
        max_tokens: 1_200,
        temperature: 0.2,
        messages: OLD_MESSAGES,
      });
      const sent = JSON.stringify({ url, headers: init.headers, body: init.body });
      expect(sent).not.toContain(MASTER_KEY);
    },
  );

  it("on: a refusal of the door (402) keeps every message", async () => {
    vi.stubEnv("CHAT_HELPER_VIA_GATEWAY", "1");
    seam.reply = () => new Response(JSON.stringify({ detail: { code: "no_credits" } }), { status: 402 });
    const res = await compact();
    expect(res.status).toBe(502);
    const data = await res.json();
    expect(data).toMatchObject({ compacted: false, removedCount: 0, error: "summary_failed" });
    expect(data.messages).toEqual(MESSAGES);
  });

  // Review P2: the door refuses one message over 500,000 characters, so the
  // ON path keeps the NEWEST 480,000. The OFF path is not clipped.
  const LONG = Array.from({ length: 76 }, (_, i) => ({
    id: `l${i}`,
    role: i % 2 ? "assistant" : "user",
    content: `${i}:` + "x".repeat(8_000),
    timestamp: i,
  }));
  const compactLong = async () => {
    vi.resetModules();
    const { POST } = await import("./route");
    const req = new NextRequest("http://app.test/api/chat/sessions/s1/compact", {
      method: "POST",
      body: JSON.stringify({ messages: LONG, keepLast: 6 }),
    });
    return POST(req, { params: Promise.resolve({ sessionId: "s1" }) });
  };
  it.each([["1", true], ["0", false]])(
    "a long chat (flag %j): the door gets the newest 480,000 characters",
    async (flag, clipped) => {
      vi.stubEnv("CHAT_HELPER_VIA_GATEWAY", flag);
      seam.reply = () =>
        new Response(JSON.stringify({ content: "- s", choices: [{ message: { content: "- s" } }] }));
      const res = await compactLong();
      expect(res.status).toBe(200);
      const body = JSON.parse(String(seam.calls[0].init.body));
      const sent: string = body.messages[1].content;
      const full = LONG.slice(0, 70)
        .map((m) => `${m.role === "user" ? "User" : "Assistant"}: ${m.content.slice(0, 8_000)}`)
        .join("\n\n");
      expect(full.length).toBeGreaterThan(500_000);
      if (clipped) {
        expect(sent.length).toBe(480_000);
        expect(full.endsWith(sent)).toBe(true);
      } else {
        expect(sent).toBe(full);
      }
    },
  );

  it("on: a blank door answer keeps every message", async () => {
    vi.stubEnv("CHAT_HELPER_VIA_GATEWAY", "1");
    seam.reply = () => new Response(JSON.stringify({ content: "  " }));
    const res = await compact();
    expect(res.status).toBe(502);
    expect(await res.json()).toMatchObject({ compacted: false, error: "summary_empty" });
  });
});
