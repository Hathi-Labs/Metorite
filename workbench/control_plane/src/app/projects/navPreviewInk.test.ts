/**
 * THEME-1h (task 5172): the "AI chat · Soon" row of the Projects nav is a
 * `preview` entry. It was dimmed to `text-muted-foreground/50`, which measured
 * 3.97 : 1 on the light rail, below the 4.5 : 1 of normal text. A member still
 * reads "Soon", so the row keeps the full muted ink. The cursor and the
 * `disabled` attribute still say that it does nothing.
 *
 * R7 fence: the preview branch of the nav button must not dim the ink.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

const SRC = readFileSync(join(fileURLToPath(new URL(".", import.meta.url)), "page.tsx"), "utf8");

describe("the preview row of the Projects nav keeps a readable ink", () => {
  const at = SRC.indexOf('? "cursor-not-allowed text-muted-foreground');
  const branch = SRC.slice(at, SRC.indexOf("\n", at));

  it("the branch exists, in the nav button", () => {
    expect(at).toBeGreaterThan(-1);
    expect(SRC.slice(Math.max(0, at - 1500), at)).toContain("disabled={preview}");
  });

  it("it uses the full muted ink, not a dimmed one", () => {
    expect(branch).toContain("text-muted-foreground");
    expect(branch).not.toMatch(/text-muted-foreground\/\d+/);
  });
});
