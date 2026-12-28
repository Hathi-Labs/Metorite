/**
 * The door — WS-31 CP-12g. The one ungated route, and what each path does.
 *
 * ⚠️ The properties that matter here are about a CREDENTIAL, so they are
 * asserted rather than assumed:
 *
 *  1. The `cc_sess_` token goes into an httpOnly cookie and NOT into the
 *     response body. It is a bearer credential for a cross-customer console.
 *  2. The Console's refusal is relayed VERBATIM. 401 ("we could not verify
 *     that token") and 403 ("you are not an operator") are different problems
 *     and the person in front of it must be told which.
 *  3. Signing out REVOKES the row before it clears the cookie.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const jar = new Map<string, string>();
const setCalls: { name: string; value: string; options: unknown }[] = [];
const deleted: string[] = [];

vi.mock("next/headers", () => ({
  cookies: async () => ({
    get: (name: string) =>
      jar.has(name) ? { name, value: jar.get(name) } : undefined,
    set: (name: string, value: string, options: unknown) => {
      setCalls.push({ name, value, options });
      jar.set(name, value);
    },
    delete: (name: string) => {
      deleted.push(name);
      jar.delete(name);
    },
  }),
}));

const exchangeSession = vi.fn();
const revokeSession = vi.fn();

vi.mock("@/lib/console", async (importOriginal) => {
  const real = await importOriginal<typeof import("@/lib/console")>();
  return {
    ...real,
    exchangeSession: (...a: unknown[]) => exchangeSession(...a),
    revokeSession: (...a: unknown[]) => revokeSession(...a),
  };
});

import { DELETE, POST } from "./route";
import { gate } from "@/lib/route";
import { staffSession } from "@/lib/session";
import {
  IDENTITY_FLAG,
  PASSPHRASE_FALLBACK_FLAG,
  SESSION_COOKIE,
} from "@/lib/identity";
import { STAFF_COOKIE } from "@/lib/staff";
import { resetStaffLimit } from "@/lib/staffLimit";

const SESSION = "cc_sess_deadbeef_thesecret";
const SECRET = "interim-passphrase";

const post = (body: unknown) =>
  POST(
    new Request("https://console.local/api/operator/session", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  );

beforeEach(() => {
  jar.clear();
  setCalls.length = 0;
  deleted.length = 0;
  exchangeSession.mockReset();
  revokeSession.mockReset();
  vi.unstubAllEnvs();
  resetStaffLimit();
});

describe("POST on the session path", () => {
  beforeEach(() => vi.stubEnv(IDENTITY_FLAG, "true"));

  it("refuses an empty body with 400, without calling the Console", async () => {
    const res = await post({});
    expect(res.status).toBe(400);
    expect(exchangeSession).not.toHaveBeenCalled();
  });

  it("exchanges the access token and stores the session in a cookie", async () => {
    exchangeSession.mockResolvedValue({
      status: 200,
      body: JSON.stringify({
        token: SESSION,
        expires_at: "2026-08-28T00:00:00Z",
        operator: { email: "ann@fracktal.in", role: "admin" },
      }),
    });

    const res = await post({ access_token: "supabase-token" });
    expect(res.status).toBe(200);
    expect(exchangeSession).toHaveBeenCalledWith("supabase-token");

    const cookie = setCalls.find((c) => c.name === SESSION_COOKIE);
    expect(cookie?.value).toBe(SESSION);
    expect(cookie?.options).toMatchObject({
      httpOnly: true,
      secure: true,
      sameSite: "lax",
    });
  });

  it("⚠️ never returns the session token to the browser", async () => {
    exchangeSession.mockResolvedValue({
      status: 200,
      body: JSON.stringify({
        token: SESSION,
        expires_at: null,
        operator: { email: "ann@fracktal.in", role: "viewer" },
      }),
    });
    const res = await post({ access_token: "t" });
    const text = await res.text();
    expect(text).not.toContain(SESSION);
    expect(text).not.toContain("cc_sess_");
    expect(JSON.parse(text).operator.email).toBe("ann@fracktal.in");
  });

  it("⚠️ drops a stale interim cookie so there is only one way in", async () => {
    jar.set(STAFF_COOKIE, SECRET);
    exchangeSession.mockResolvedValue({
      status: 200,
      body: JSON.stringify({
        token: SESSION,
        expires_at: null,
        operator: { email: "a@b.c", role: "viewer" },
      }),
    });
    await post({ access_token: "t" });
    expect(deleted).toContain(STAFF_COOKIE);
  });

  it.each([
    [401, "we could not verify that token"],
    [403, "not a platform operator"],
    [503, "not configured"],
  ])("relays the Console's %s verbatim", async (status, detail) => {
    exchangeSession.mockResolvedValue({
      status,
      body: JSON.stringify({ detail }),
    });
    const res = await post({ access_token: "t" });
    expect(res.status).toBe(status);
    expect(JSON.parse(await res.text()).detail).toBe(detail);
    // Nothing was stored on a refusal.
    expect(setCalls.find((c) => c.name === SESSION_COOKIE)).toBeUndefined();
  });
});

describe("POST on the interim path", () => {
  beforeEach(() => {
    vi.stubEnv("OPERATOR_CONSOLE_STAFF_SECRET", SECRET);
  });

  it("still works, because the console is live on it today", async () => {
    const res = await post({ secret: SECRET });
    expect(res.status).toBe(200);
    expect(setCalls.find((c) => c.name === STAFF_COOKIE)?.value).toBe(SECRET);
    expect(exchangeSession).not.toHaveBeenCalled();
  });

  it("refuses a wrong passphrase", async () => {
    const res = await post({ secret: "nope" });
    expect(res.status).toBe(401);
  });

  it("⚠️ ignores an access_token while the flag is off", async () => {
    // Otherwise flipping the flag would be reversible only in one direction,
    // and a half-configured box would have two doors at once.
    const res = await post({ access_token: "supabase-token" });
    expect(res.status).toBe(401);
    expect(exchangeSession).not.toHaveBeenCalled();
  });

  // OPC-ID-2b (task 7021). The Console never sees a guess at this door.
  describe("the limit on wrong secrets", () => {
    let now = 0;
    let lines: string[] = [];

    beforeEach(() => {
      now = 1_000;
      lines = [];
      vi.spyOn(performance, "now").mockImplementation(() => now);
      vi.spyOn(console, "warn").mockImplementation((...a) => void lines.push(a.join(" ")));
    });
    afterEach(() => vi.restoreAllMocks());

    const guess = async (secret: string) => (await post({ secret })).status;

    it("🔴 the sixth in a minute answers 429, and a correct secret still passes", async () => {
      const codes = [];
      for (let i = 0; i < 8; i++) codes.push(await guess(`nope-${i}`));
      expect(codes).toEqual([401, 401, 401, 401, 401, 429, 429, 429]);

      const late = await post({ secret: "nope" });
      expect(late.headers.get("retry-after")).toBe("60");
      expect(await late.json()).toEqual({
        error: "Too many wrong passphrases. Wait one minute.",
      });
      expect(jar.size).toBe(0);

      expect(await guess(SECRET)).toBe(200);
      expect(jar.get(STAFF_COOKIE)).toBe(SECRET);
    });

    it("writes one line for each refusal, and no line holds a secret", async () => {
      for (let i = 0; i < 6; i++) await guess(`nope-${i}`);
      await guess(SECRET);
      expect(lines).toEqual([
        ...Array(5).fill("operator.staff_secret_refused"),
        "operator.staff_secret_limited",
      ]);
    });

    it("opens a place one minute after the secret that took it", async () => {
      for (let i = 0; i < 5; i++) await guess("nope");
      now += 30_000;
      // Over the limit does not count, so a loop cannot hold it shut.
      for (let i = 0; i < 6; i++) expect(await guess("nope")).toBe(429);
      now += 29_999;
      expect(await guess("nope")).toBe(429);
      now += 1;
      expect(await guess("nope")).toBe(401);
    });

    it("a wrong cookie leaves its line on the back door too", async () => {
      vi.stubEnv(IDENTITY_FLAG, "1");
      vi.stubEnv(PASSPHRASE_FALLBACK_FLAG, "1");
      jar.set(STAFF_COOKIE, "nope");
      expect((await staffSession()).ok).toBe(false);
      expect(lines).toEqual(["operator.staff_cookie_refused count=1"]);
    });

    it("a sign-in token that is not a string is a 400, and reaches nobody", async () => {
      vi.stubEnv(IDENTITY_FLAG, "1");
      for (const access_token of [5, ["t"], {}, null]) {
        expect((await post({ access_token })).status).toBe(400);
      }
      expect(exchangeSession).not.toHaveBeenCalled();
    });

    it("a value that is not a string is a 401, and not a 500", async () => {
      for (const body of [null, 5, [], { secret: 5 }, { secret: [SECRET] }, { secret: {} }]) {
        expect((await post(body)).status).toBe(401);
      }
      expect(lines).toEqual([]);
    });

    it("an empty secret is not a guess", async () => {
      for (const body of [{}, { secret: "" }, { secret: "  " }]) {
        for (let i = 0; i < 6; i++) expect((await post(body)).status).toBe(401);
      }
      expect(lines).toEqual([]);
      expect(await guess("nope")).toBe(401);
    });

    it("binds the back door too, with the same bucket", async () => {
      vi.stubEnv(IDENTITY_FLAG, "1");
      vi.stubEnv(PASSPHRASE_FALLBACK_FLAG, "1");
      for (let i = 0; i < 5; i++) expect(await guess("nope")).toBe(401);
      expect(await guess("nope")).toBe(429);
      expect(await guess(SECRET)).toBe(200);
    });

    it("a guess in the staff cookie leaves few lines with the number, and takes no place", async () => {
      jar.set(STAFF_COOKIE, "nope");
      for (let i = 0; i < 6; i++) await gate();
      for (let i = 0; i < 5; i++) expect(await guess("nope")).toBe(401);
      expect(await guess("nope")).toBe(429);
      resetStaffLimit();
      lines = [];
      for (let i = 0; i < 9; i++) {
        expect(await gate()).toMatchObject({ ok: false });
        expect((await staffSession()).ok).toBe(false);
      }
      expect(lines).toEqual([
        "operator.staff_cookie_refused count=1",
        "operator.staff_cookie_refused count=10",
      ]);
      for (let i = 0; i < 82; i++) await gate();
      expect(lines.at(-1)).toBe("operator.staff_cookie_refused count=100");
      now += 60_000;
      await gate();
      expect(lines).toHaveLength(4);
      expect(lines.at(-1)).toBe("operator.staff_cookie_refused count=1");
      expect(await guess("nope")).toBe(401);

      // No cookie and the correct cookie leave nothing.
      now += 60_000;
      jar.clear();
      await gate();
      jar.set(STAFF_COOKIE, SECRET);
      expect(await gate()).toEqual({ ok: true });
      // The fourth came from the wrong secret at the door.
      expect(lines).toHaveLength(5);
    });
  });

  // OPC-ID-1, gap M15: the gate reads the session cookie first, so an old one
  // refused a person who gave the correct secret.
  describe("beside an old session cookie, with the fallback on", () => {
    beforeEach(() => {
      vi.stubEnv(IDENTITY_FLAG, "1");
      vi.stubEnv(PASSPHRASE_FALLBACK_FLAG, "1");
      jar.set(SESSION_COOKIE, SESSION);
    });

    it("🔴 a correct secret clears it, and the gate opens on the shared key", async () => {
      expect(await gate()).toEqual({ ok: true, authToken: SESSION });
      expect((await post({ secret: SECRET })).status).toBe(200);
      expect(jar.has(SESSION_COOKIE)).toBe(false);
      expect(jar.get(STAFF_COOKIE)).toBe(SECRET);
      expect(await gate()).toEqual({ ok: true });
    });

    it("🔴 a wrong secret clears nothing", async () => {
      expect((await post({ secret: "nope" })).status).toBe(401);
      expect(deleted).toEqual([]);
      expect(jar.get(SESSION_COOKIE)).toBe(SESSION);
      expect(jar.has(STAFF_COOKIE)).toBe(false);
    });
  });
});

describe("DELETE", () => {
  it("revokes the row server-side before clearing the cookie", async () => {
    vi.stubEnv(IDENTITY_FLAG, "true");
    jar.set(SESSION_COOKIE, SESSION);
    revokeSession.mockResolvedValue({ status: 200, body: "{}" });

    const res = await DELETE();
    expect(res.status).toBe(200);
    // With the caller's OWN token — the Console revokes the session that made
    // the request, not every session that operator holds.
    expect(revokeSession).toHaveBeenCalledWith({ authToken: SESSION });
    expect(deleted).toContain(SESSION_COOKIE);
  });

  it("clears both cookies even with nothing to revoke", async () => {
    const res = await DELETE();
    expect(res.status).toBe(200);
    expect(deleted).toContain(SESSION_COOKIE);
    expect(deleted).toContain(STAFF_COOKIE);
  });

  it("⚠️ the interim path can only ask the browser to forget — that is F5", async () => {
    vi.stubEnv("OPERATOR_CONSOLE_STAFF_SECRET", SECRET);
    jar.set(STAFF_COOKIE, SECRET);
    await DELETE();
    expect(revokeSession).not.toHaveBeenCalled();
    // The passphrase is still valid for everybody, including this browser if
    // it is typed again. Nothing here can change that, and that is the point.
  });
});

// AROH-5 (task 4242), review finding P3. On a Google box the browser never
// holds a sign-in token, so a token posted here is refused before the Console.
describe("POST on a Google box", () => {
  beforeEach(() => {
    vi.stubEnv(IDENTITY_FLAG, "true");
    vi.stubEnv("OPERATOR_TOKEN_SOURCE", "google");
  });

  it("refuses a browser token without calling the Console", async () => {
    const res = await post({ access_token: "a.google.idtoken" });
    expect(res.status).toBe(400);
    expect(exchangeSession).not.toHaveBeenCalled();
    expect(setCalls).toHaveLength(0);
  });

  it("refuses on an unknown token source too", async () => {
    vi.stubEnv("OPERATOR_TOKEN_SOURCE", "auth0");
    const res = await post({ access_token: "t" });
    expect(res.status).toBe(400);
    expect(exchangeSession).not.toHaveBeenCalled();
  });

  it("still exchanges the token when the source is unset", async () => {
    vi.stubEnv("OPERATOR_TOKEN_SOURCE", "");
    exchangeSession.mockResolvedValue({
      status: 200,
      body: JSON.stringify({
        token: "cc_sess_x_y",
        expires_at: null,
        operator: { email: "a@b.c", role: "viewer" },
      }),
    });
    const res = await post({ access_token: "supabase-token" });
    expect(res.status).toBe(200);
    expect(exchangeSession).toHaveBeenCalledWith("supabase-token");
  });
});
