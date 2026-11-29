/**
 * The Google door of the operator console — AROH-5, task 4242.
 *
 * `start` sets a state and PKCE cookie and sends the browser to Google.
 * `callback` checks the state, swaps the code for the ID token on this
 * server, and hands the token to the Console. These cases pin that every
 * failure lands on the login page with no session, that the flow cookie is
 * spent on every answer, and that both routes are dark unless the token
 * source is `google`.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

const jar = new Map<string, string>();
const setCalls: { name: string; value: string; options: Record<string, unknown> }[] = [];

vi.mock("next/headers", () => ({
  cookies: async () => ({
    get: (name: string) =>
      jar.has(name) ? { name, value: jar.get(name) } : undefined,
    set: (name: string, value: string, options: Record<string, unknown>) => {
      setCalls.push({ name, value, options });
      jar.set(name, value);
    },
    delete: (name: string) => {
      jar.delete(name);
    },
  }),
}));

const exchangeSession = vi.fn();
vi.mock("@/lib/console", async (importOriginal) => {
  const real = await importOriginal<typeof import("@/lib/console")>();
  return {
    ...real,
    exchangeSession: (...a: unknown[]) => exchangeSession(...a),
  };
});

const exchangeCode = vi.fn();
vi.mock("@/lib/googleSignin", async (importOriginal) => {
  const real = await importOriginal<typeof import("@/lib/googleSignin")>();
  return {
    ...real,
    exchangeCode: (...a: unknown[]) => exchangeCode(...a),
  };
});

import { GET as start } from "./start/route";
import { GET as callback } from "./callback/route";
import { IDENTITY_FLAG, SESSION_COOKIE } from "@/lib/identity";
import { FLOW_COOKIE, flowCookieValue, newFlow } from "@/lib/googleSignin";
import { STAFF_COOKIE } from "@/lib/staff";

const ORIGIN = "https://console.aroh.test";

function arm() {
  vi.stubEnv(IDENTITY_FLAG, "true");
  vi.stubEnv("OPERATOR_TOKEN_SOURCE", "google");
  vi.stubEnv("OPERATOR_GOOGLE_CLIENT_ID", "client.apps.googleusercontent.com");
  vi.stubEnv("OPERATOR_GOOGLE_CLIENT_SECRET", "secret");
  vi.stubEnv("OPERATOR_CONSOLE_ORIGIN", ORIGIN);
  vi.stubEnv("OPERATOR_GOOGLE_HD", "dewin.in");
}

function back(query: string) {
  return callback(new Request(`${ORIGIN}/api/operator/google/callback?${query}`));
}

function withFlow() {
  const flow = newFlow();
  jar.set(FLOW_COOKIE, flowCookieValue(flow));
  return flow;
}

function loginError(res: Response): string | null {
  const loc = res.headers.get("location") ?? "";
  if (!loc.startsWith(`${ORIGIN}/login?error=`)) return null;
  return new URL(loc).searchParams.get("error");
}

const ISSUED = {
  token: "cc_sess_abc_def",
  expires_at: "2026-12-01T00:00:00Z",
  operator: { id: "o1", email: "ops@dewin.in", role: "admin" },
};

beforeEach(() => {
  jar.clear();
  setCalls.length = 0;
  exchangeSession.mockReset();
  exchangeCode.mockReset();
  vi.unstubAllEnvs();
  vi.stubEnv("OPERATOR_TOKEN_SOURCE", "");
});

describe("dark unless the token source is google", () => {
  it("both routes answer 404 on a default box", async () => {
    vi.stubEnv(IDENTITY_FLAG, "true");
    expect((await start()).status).toBe(404);
    expect((await back("code=c&state=s")).status).toBe(404);
    expect(exchangeSession).not.toHaveBeenCalled();
  });

  it("both routes answer 404 on the interim path", async () => {
    arm();
    vi.stubEnv(IDENTITY_FLAG, "");
    expect((await start()).status).toBe(404);
    expect((await back("code=c&state=s")).status).toBe(404);
  });
});

describe("start", () => {
  beforeEach(arm);

  it("sets the flow cookie and sends the browser to Google", async () => {
    const res = await start();
    expect(res.status).toBe(303);
    const loc = new URL(res.headers.get("location")!);
    expect(loc.host).toBe("accounts.google.com");
    const set = setCalls.find((c) => c.name === FLOW_COOKIE)!;
    const [state] = set.value.split(".");
    expect(loc.searchParams.get("state")).toBe(state);
    expect(set.options).toMatchObject({
      httpOnly: true,
      secure: true,
      sameSite: "lax",
      path: "/api/operator/google",
      maxAge: 600,
    });
    expect(res.headers.get("location")).not.toContain("secret");
  });
});

describe("callback", () => {
  beforeEach(arm);

  it("signs the operator in and writes the session cookie", async () => {
    const flow = withFlow();
    exchangeCode.mockResolvedValue("google.id.token");
    exchangeSession.mockResolvedValue({ status: 200, body: JSON.stringify(ISSUED) });

    const res = await back(`code=the-code&state=${flow.state}`);
    expect(res.status).toBe(303);
    expect(res.headers.get("location")).toBe(`${ORIGIN}/`);
    expect(exchangeCode.mock.calls[0][1]).toBe("the-code");
    expect(exchangeCode.mock.calls[0][2]).toBe(flow.verifier);
    expect(exchangeSession).toHaveBeenCalledWith("google.id.token");
    const session = setCalls.find((c) => c.name === SESSION_COOKIE)!;
    expect(session.value).toBe(ISSUED.token);
    expect(session.options).toMatchObject({ httpOnly: true, secure: true });
    expect(jar.has(STAFF_COOKIE)).toBe(false);
  });

  it("spends the flow cookie, so a state works once", async () => {
    const flow = withFlow();
    exchangeCode.mockResolvedValue("google.id.token");
    exchangeSession.mockResolvedValue({ status: 200, body: JSON.stringify(ISSUED) });
    await back(`code=c&state=${flow.state}`);
    const spent = setCalls.find((c) => c.name === FLOW_COOKIE)!;
    expect(spent.value).toBe("");
    expect(spent.options).toMatchObject({ path: "/api/operator/google", maxAge: 0 });

    const again = await back(`code=c&state=${flow.state}`);
    expect(loginError(again)).toContain("expired");
    expect(exchangeSession).toHaveBeenCalledTimes(1);
  });

  it.each([
    ["a wrong state", (s: string) => `code=c&state=${s}x`],
    // The same length as the real state, so a compare of lengths alone fails.
    ["a wrong state of the same length", () => `code=c&state=${newFlow().state}`],
    ["no state", () => "code=c"],
  ])("refuses %s before it calls Google", async (_, query) => {
    const flow = withFlow();
    const res = await back(query(flow.state));
    expect(loginError(res)).toBeTruthy();
    expect(exchangeCode).not.toHaveBeenCalled();
    expect(exchangeSession).not.toHaveBeenCalled();
    expect(setCalls.some((c) => c.name === SESSION_COOKIE)).toBe(false);
  });

  it("refuses a callback with no flow cookie", async () => {
    const res = await back("code=c&state=s");
    expect(loginError(res)).toBeTruthy();
    expect(exchangeCode).not.toHaveBeenCalled();
  });

  it("refuses when Google sends an error", async () => {
    const flow = withFlow();
    const res = await back(`error=access_denied&state=${flow.state}`);
    expect(loginError(res)).toContain("cancelled");
    expect(exchangeCode).not.toHaveBeenCalled();
  });

  it("refuses when the code does not swap for a token", async () => {
    const flow = withFlow();
    exchangeCode.mockResolvedValue(null);
    const res = await back(`code=c&state=${flow.state}`);
    expect(loginError(res)).toContain("token");
    expect(exchangeSession).not.toHaveBeenCalled();
  });

  it("names the registry on a 403 from the Console", async () => {
    const flow = withFlow();
    exchangeCode.mockResolvedValue("t");
    exchangeSession.mockResolvedValue({ status: 403, body: '{"detail":"x"}' });
    const res = await back(`code=c&state=${flow.state}`);
    expect(loginError(res)).toContain("operator registry");
    expect(setCalls.some((c) => c.name === SESSION_COOKIE)).toBe(false);
  });

  it("relays the Console's detail on a 401 or 503", async () => {
    for (const status of [401, 503]) {
      const flow = withFlow();
      exchangeCode.mockResolvedValue("t");
      exchangeSession.mockResolvedValue({
        status,
        body: JSON.stringify({ detail: `detail-${status}` }),
      });
      const res = await back(`code=c&state=${flow.state}`);
      expect(loginError(res)).toBe(`detail-${status}`);
    }
    expect(setCalls.some((c) => c.name === SESSION_COOKIE)).toBe(false);
  });

  it("redirects only to the configured origin", async () => {
    const res = await callback(
      new Request("https://evil.example/api/operator/google/callback?code=c"),
    );
    expect(res.headers.get("location")!.startsWith(`${ORIGIN}/`)).toBe(true);
  });
});
