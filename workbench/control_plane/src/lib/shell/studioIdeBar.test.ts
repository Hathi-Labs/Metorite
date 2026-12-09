/**
 * STU-CF-R2 fence (verifier finding F8): App and Files of the phone bar show only where they work.
 * The one IDE on a phone needs its flag AND the shell chat.
 *
 * Mutation: drop `shellChatOn()` from the Studio IDE entry.
 */
import { afterEach, describe, expect, it, vi } from "vitest";

import { phoneBarFor, resolvePhoneTabs } from "./phoneBar";

const tabs = () => resolvePhoneTabs(phoneBarFor("/studio/build"), "/studio/build", { ask: true, allowed: () => true }).map((t) => t.label);

const shell = (on: string) => {
  for (const flag of ["NEXT_PUBLIC_SHELL_CHAT", "NEXT_PUBLIC_SHELL_BAR", "NEXT_PUBLIC_SHELL_NAV"]) vi.stubEnv(flag, on);
};

describe("the phone bar of the Studio IDE", () => {
  afterEach(() => { vi.unstubAllEnvs(); });

  it("has App and Files with the one IDE and the shell chat on", () => {
    vi.stubEnv("NEXT_PUBLIC_STUDIO_ONE_IDE", "1");
    shell("1");
    expect(tabs()).toEqual(["App", "Files"]);
  });

  it("has no tab with the shell chat off, because the page as before shows", () => {
    vi.stubEnv("NEXT_PUBLIC_STUDIO_ONE_IDE", "1");
    shell("");
    expect(tabs()).toEqual([]);
  });

  it("has no tab with the one IDE off", () => {
    vi.stubEnv("NEXT_PUBLIC_STUDIO_ONE_IDE", "");
    shell("1");
    expect(tabs()).toEqual([]);
  });
});
