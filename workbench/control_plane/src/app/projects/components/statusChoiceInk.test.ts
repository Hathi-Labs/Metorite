/**
 * THEME-1i (task 5179): a disabled status choice in the status-set control was
 * dimmed to `text-muted-foreground/50`. Half-alpha muted ink on a white card
 * computes to about 2:1, well under the 4.5:1 of normal text. The label still
 * names the choice, so it keeps the full muted ink. `disabled` and
 * `cursor-not-allowed` still say that it does nothing.
 *
 * R7 fence: the disabled branch of `Choice` must not dim the ink.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

const SRC = readFileSync(
  join(fileURLToPath(new URL(".", import.meta.url)), "StatusSetControl.tsx"),
  "utf8",
);

describe("the disabled status choice keeps a readable ink", () => {
  const at = SRC.indexOf('? "cursor-not-allowed text-muted-foreground');
  const branch = SRC.slice(at, SRC.indexOf("\n", at));

  it("the branch exists, in the Choice button", () => {
    expect(at).toBeGreaterThan(-1);
    expect(SRC.slice(Math.max(0, at - 600), at)).toContain("disabled={disabled || on}");
  });

  it("it uses the full muted ink, not a dimmed one", () => {
    expect(branch).toContain("text-muted-foreground");
    expect(branch).not.toMatch(/text-muted-foreground\/\d+/);
  });
});
