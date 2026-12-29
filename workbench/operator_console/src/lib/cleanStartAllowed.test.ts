import { beforeEach, describe, expect, it, vi } from "vitest";

const read = vi.hoisted(() => vi.fn());
vi.mock("./console", () => ({ readOperatorSession: read }));

import { cleanStartAllowed } from "./cleanStartAllowed";

const says = (body: unknown, status = 200) => read.mockResolvedValue({ status, body: JSON.stringify(body) });
const person = (role: string) => ({ method: "session", actor: "sam@example.com", role });

beforeEach(() => {
  read.mockReset();
});

describe("who sees the clean start", () => {
  it.each([["viewer", false], ["editor", false], ["admin", true], ["super_admin", true], ["owner", false]])(
    "🔴 %s: %s", async (role, want) => {
      says(person(role));
      expect(await cleanStartAllowed({ authToken: "t" })).toBe(want);
      expect(read).toHaveBeenCalledWith({ authToken: "t" });
    });
  it("the shared token, as on the server", async () => {
    says({ method: "breakglass" });
    expect(await cleanStartAllowed({})).toBe(true);
  });
  it("🔴 nobody when the Console does not say who this is", async () => {
    says(person("admin"), 503);
    expect(await cleanStartAllowed({})).toBe(false);
    says({});
    expect(await cleanStartAllowed({})).toBe(false);
    read.mockRejectedValue(new Error("down"));
    expect(await cleanStartAllowed({})).toBe(false);
  });
});
