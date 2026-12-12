/**
 * GET /api/signup/status (task 6206): it answers `open` only for a signed-in
 * person, and only `"true"` opens it.
 */
import { afterEach, describe, expect, it, vi } from "vitest";

const h = vi.hoisted(() => ({ identity: null as null | { email: string } }));
vi.mock("@/lib/gateway", () => ({ currentIdentity: async () => h.identity }));

import { GET, dynamic } from "./route";

afterEach(() => {
  vi.unstubAllEnvs();
  h.identity = null;
});

describe("GET /api/signup/status", () => {
  it("reads the flag at request time, never at build", () => {
    expect(dynamic).toBe("force-dynamic");
  });

  it("refuses a signed-out visitor, and says nothing about the flag", async () => {
    vi.stubEnv("SELF_SERVE_SIGNUP_ENABLED", "true");
    const res = await GET();
    expect(res.status).toBe(401);
    expect(await res.json()).not.toHaveProperty("open");
  });

  it("is open only when the flag is exactly \"true\"", async () => {
    h.identity = { email: "dana@example.com" };
    for (const [value, open] of [["true", true], ["", false], ["false", false], ["TRUE", false], ["1", false]] as const) {
      vi.stubEnv("SELF_SERVE_SIGNUP_ENABLED", value);
      const res = await GET();
      expect(res.status, value).toBe(200);
      expect(await res.json(), value).toEqual({ open });
      expect(res.headers.get("Cache-Control"), value).toBe("no-store");
    }
  });
});
