// `/api/chat/suggestions` and the flag CHAT_HELPER_VIA_GATEWAY (task 6408).
//
// Off or unset: the request is the one the route sent before the flag, byte
// for byte. The test builds that request from a literal copy of the old code.
// On: the route calls the gateway door `/chat/helper-completion` with the
// member's `gatewayHeaders`, and the LLM master key never leaves the server.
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

const USER = "Deals?";
const ASSISTANT = "Acme is at stage 3.";

const ask = async (agentName?: string) => {
  vi.resetModules();
  const { POST } = await import("./route");
  return POST(
    new NextRequest("http://app.test/api/chat/suggestions", {
      method: "POST",
      body: JSON.stringify({ userMessage: USER, assistantMessage: ASSISTANT, agentName }),
    }),
  );
};

/** The messages, as the route built them before task 6408. */
const oldMessages = (agentName?: string) => [
  {
    role: "system",
    content:
      "You generate follow-up prompts for a business chat with an AI " +
      `agent${agentName ? ` named "${agentName}"` : ""}. ` +
      "Given the last exchange, propose exactly 3 short follow-up " +
      "messages the USER would plausibly send next. Make them " +
      "SPECIFIC to entities, numbers, and open threads in the " +
      "conversation — never generic filler like 'Tell me more'. " +
      "Each under 60 characters, actionable, no numbering. " +
      'Reply ONLY with a JSON array of 3 strings, e.g. ' +
      '["Draft a follow-up email to CMET", "Which deals slip this quarter?", "Update the PO forecast"]',
  },
  {
    role: "user",
    content: `User asked:\n${USER}\n\nAgent replied:\n${ASSISTANT}`,
  },
];

/** The body string, as the route built it before task 6408. */
const oldBody = (agentName?: string) =>
  JSON.stringify({
    model: "tier-fast",
    thinking: { type: "disabled" },
    max_tokens: 150,
    temperature: 0.7,
    messages: oldMessages(agentName),
  });

describe("/api/chat/suggestions with CHAT_HELPER_VIA_GATEWAY", () => {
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
      for (const agentName of [undefined, "Ava"]) {
        seam.calls.length = 0;
        seam.reply = () =>
          new Response(JSON.stringify({ choices: [{ message: { content: '["a", "b", "c"]' } }] }));
        const res = await ask(agentName);
        expect(await res.json()).toEqual({ suggestions: ["a", "b", "c"] });
        expect(seam.calls).toHaveLength(1);
        const { url, init } = seam.calls[0];
        expect(url).toBe("http://llm.test/v1/chat/completions");
        expect(Object.keys(init)).toEqual(["method", "headers", "body", "signal"]);
        expect(init.method).toBe("POST");
        expect(init.headers).toEqual({
          "Content-Type": "application/json",
          Authorization: `Bearer ${MASTER_KEY}`,
        });
        expect(Object.keys(init.headers as object)).toEqual(["Content-Type", "Authorization"]);
        expect(init.body).toBe(oldBody(agentName));
        expect(init.signal).toBeInstanceOf(AbortSignal);
      }
      expect(seam.headerArgs).toEqual([]);
    },
  );

  it.each([["1"], ["true"], ["TRUE"]])(
    "on (%j): calls the gateway door as the member, never with the master key",
    async (flag) => {
      vi.stubEnv("CHAT_HELPER_VIA_GATEWAY", flag);
      seam.reply = () => new Response(JSON.stringify({ content: '["x", "y", "z"]' }));
      const res = await ask("Ava");
      expect(await res.json()).toEqual({ suggestions: ["x", "y", "z"] });
      expect(seam.calls).toHaveLength(1);
      const { url, init } = seam.calls[0];
      expect(url).toBe("http://gw.test/chat/helper-completion");
      expect(init.method).toBe("POST");
      expect(seam.headerArgs).toEqual([{ "Content-Type": "application/json" }]);
      expect(init.headers).toEqual(IDENTITY);
      expect(JSON.parse(String(init.body))).toEqual({
        kind: "suggestions",
        model: "tier-fast",
        max_tokens: 150,
        temperature: 0.7,
        messages: oldMessages("Ava"),
      });
      expect(init.signal).toBeInstanceOf(AbortSignal);
      const sent = JSON.stringify({ url, headers: init.headers, body: init.body });
      expect(sent).not.toContain(MASTER_KEY);
    },
  );

  it("on: a refusal of the door (402) gives no suggestions", async () => {
    vi.stubEnv("CHAT_HELPER_VIA_GATEWAY", "1");
    seam.reply = () => new Response(JSON.stringify({ detail: { code: "no_credits" } }), { status: 402 });
    expect(await (await ask()).json()).toEqual({ suggestions: [] });
  });
});
