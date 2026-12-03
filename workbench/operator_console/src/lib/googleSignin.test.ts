// AROH-5 (task 4242): the pure parts of the Google door.
import { createHash } from "node:crypto";
import { describe, expect, it, vi } from "vitest";

import {
  CALLBACK_PATH,
  GOOGLE_AUTHORIZE_URL,
  GOOGLE_TOKEN_URL,
  authorizeUrl,
  exchangeCode,
  flowCookieValue,
  googleConfig,
  newFlow,
  readFlowCookie,
  stateMatches,
  tokenSource,
} from "./googleSignin";

const ENV = {
  OPERATOR_TOKEN_SOURCE: "google",
  OPERATOR_GOOGLE_CLIENT_ID: "client.apps.googleusercontent.com",
  OPERATOR_GOOGLE_CLIENT_SECRET: "secret",
  OPERATOR_CONSOLE_ORIGIN: "https://console.aroh.test/",
  OPERATOR_GOOGLE_HD: "dewin.in",
};

describe("tokenSource", () => {
  it("defaults to supabase, so Metorite is unchanged", () => {
    expect(tokenSource({})).toBe("supabase");
    expect(tokenSource({ OPERATOR_TOKEN_SOURCE: "  " })).toBe("supabase");
  });
  it("reads google in any case", () => {
    expect(tokenSource({ OPERATOR_TOKEN_SOURCE: " Google " })).toBe("google");
  });
  it("answers null for a value it does not know", () => {
    expect(tokenSource({ OPERATOR_TOKEN_SOURCE: "auth0" })).toBeNull();
  });
});

describe("googleConfig", () => {
  it("is null unless the source is google", () => {
    expect(googleConfig({ ...ENV, OPERATOR_TOKEN_SOURCE: "" })).toBeNull();
  });
  it("needs the client id, the secret and the origin", () => {
    for (const name of [
      "OPERATOR_GOOGLE_CLIENT_ID",
      "OPERATOR_GOOGLE_CLIENT_SECRET",
      "OPERATOR_CONSOLE_ORIGIN",
    ]) {
      expect(googleConfig({ ...ENV, [name]: "" })).toBeNull();
    }
  });
  it("refuses an origin with a path, a query or no scheme", () => {
    for (const origin of [
      "console.aroh.test",
      "https://console.aroh.test/x",
      "https://console.aroh.test?x=1",
      "javascript:alert(1)",
    ]) {
      expect(googleConfig({ ...ENV, OPERATOR_CONSOLE_ORIGIN: origin })).toBeNull();
    }
  });
  it("trims the trailing slash of the origin", () => {
    expect(googleConfig(ENV)?.origin).toBe("https://console.aroh.test");
  });
  it("keeps hd optional", () => {
    expect(googleConfig({ ...ENV, OPERATOR_GOOGLE_HD: "" })?.hd).toBeNull();
  });
});

describe("the flow values", () => {
  it("makes a fresh state and an S256 PKCE pair", () => {
    const a = newFlow();
    const b = newFlow();
    expect(a.state).not.toBe(b.state);
    expect(a.verifier).not.toBe(b.verifier);
    expect(a.challenge).toBe(
      createHash("sha256").update(a.verifier).digest("base64url"),
    );
  });
  it("round-trips through the cookie", () => {
    const flow = newFlow();
    expect(readFlowCookie(flowCookieValue(flow))).toEqual({
      state: flow.state,
      verifier: flow.verifier,
    });
  });
  it("refuses a cookie of any other shape", () => {
    for (const v of [undefined, null, "", "a.b", "x", `${"a".repeat(43)}.`]) {
      expect(readFlowCookie(v)).toBeNull();
    }
  });
  it("compares the state exactly", () => {
    const { state } = newFlow();
    expect(stateMatches(state, state)).toBe(true);
    expect(stateMatches(state, `${state}x`)).toBe(false);
    // ⚠️ A wrong state of the SAME length. Without it, a compare of the
    // lengths alone passes every case here (verifier finding, 2026-11-28).
    expect(stateMatches(state, newFlow().state)).toBe(false);
    const flipped = (state[0] === "A" ? "B" : "A") + state.slice(1);
    expect(stateMatches(state, flipped)).toBe(false);
    expect(stateMatches(state, null)).toBe(false);
    expect(stateMatches(state, "")).toBe(false);
  });
});

describe("authorizeUrl", () => {
  it("asks Google for a code, with state, PKCE and the hd hint", () => {
    const cfg = googleConfig(ENV)!;
    const flow = newFlow();
    const url = new URL(authorizeUrl(cfg, flow));
    expect(`${url.origin}${url.pathname}`).toBe(GOOGLE_AUTHORIZE_URL);
    const q = url.searchParams;
    expect(q.get("response_type")).toBe("code");
    expect(q.get("client_id")).toBe(ENV.OPERATOR_GOOGLE_CLIENT_ID);
    expect(q.get("redirect_uri")).toBe(`https://console.aroh.test${CALLBACK_PATH}`);
    expect(q.get("state")).toBe(flow.state);
    expect(q.get("code_challenge")).toBe(flow.challenge);
    expect(q.get("code_challenge_method")).toBe("S256");
    expect(q.get("scope")).toBe("openid email");
    expect(q.get("hd")).toBe("dewin.in");
  });
  it("never sends the secret or the verifier to the browser", () => {
    const cfg = googleConfig(ENV)!;
    const flow = newFlow();
    const url = authorizeUrl(cfg, flow);
    expect(url).not.toContain("secret");
    expect(url).not.toContain(flow.verifier);
  });
});

describe("exchangeCode", () => {
  const cfg = googleConfig(ENV)!;

  it("posts the code, the verifier and the secret to Google's token endpoint", async () => {
    const fetchImpl = vi.fn(async () => ({
      ok: true,
      json: async () => ({ id_token: "header.body.sig", access_token: "x" }),
    }));
    expect(await exchangeCode(cfg, "the-code", "the-verifier", fetchImpl)).toBe(
      "header.body.sig",
    );
    const [url, init] = fetchImpl.mock.calls[0] as unknown as [
      string,
      { body: string },
    ];
    expect(url).toBe(GOOGLE_TOKEN_URL);
    const sent = new URLSearchParams(init.body);
    expect(sent.get("grant_type")).toBe("authorization_code");
    expect(sent.get("code")).toBe("the-code");
    expect(sent.get("code_verifier")).toBe("the-verifier");
    expect(sent.get("client_secret")).toBe("secret");
    expect(sent.get("redirect_uri")).toBe(`https://console.aroh.test${CALLBACK_PATH}`);
  });

  it("answers null on every failure", async () => {
    const cases = [
      async () => {
        throw new Error("network");
      },
      async () => ({ ok: false, json: async () => ({ id_token: "t" }) }),
      async () => ({ ok: true, json: async () => ({}) }),
      async () => ({ ok: true, json: async () => ({ id_token: 7 }) }),
      async () => ({
        ok: true,
        json: async () => {
          throw new Error("not json");
        },
      }),
    ];
    for (const fetchImpl of cases) {
      expect(await exchangeCode(cfg, "c", "v", fetchImpl)).toBeNull();
    }
  });
});
