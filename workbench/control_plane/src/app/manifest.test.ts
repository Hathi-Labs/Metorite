import { afterEach, describe, expect, it, vi } from "vitest";

import manifest from "./manifest";

// Chrome offers to install only when these hold, so a break here silently
// removes the Android install nudge. `proxy.test.ts` fences the public paths.
describe("web manifest installability", () => {
  const m = manifest();
  it("has the fields Chrome requires", () => {
    expect(m.name).toBeTruthy();
    expect(m.start_url).toBe("/");
    expect(m.display).toBe("standalone");
    expect(m.id).toBe("/");
    expect(m.scope).toBe("/");
  });
  it("has a 192 and a 512 icon and a maskable one", () => {
    const sizes = (m.icons ?? []).map((i) => i.sizes);
    expect(sizes).toContain("192x192");
    expect(sizes).toContain("512x512");
    expect((m.icons ?? []).some((i) => i.purpose === "maskable")).toBe(true);
  });
});

// TC-L7 (`team_chats.md` §7.14).
describe("the Android share sheet", () => {
  afterEach(() => vi.unstubAllEnvs());

  it("does not name the app while the flag is off", () => {
    for (const value of ["", "0", "true"]) {
      vi.stubEnv("NEXT_PUBLIC_TEAM_CHATS_SHARE", value);
      expect(manifest(), value).not.toHaveProperty("share_target");
    }
  });
  it("takes a .txt and a .zip on the path of the worker, and no picture", () => {
    vi.stubEnv("NEXT_PUBLIC_TEAM_CHATS_SHARE", "1");
    expect(manifest().share_target).toEqual({
      action: "/team-chats/share",
      method: "POST",
      enctype: "multipart/form-data",
      params: { files: [{ name: "file", accept: ["text/plain", ".txt", "application/zip", ".zip"] }] },
    });
  });
});
