/**
 * THEME-1m (task 5451): under the design refresh, a tab or pill count keeps
 * the ink of its control. Before, `opacity-60` and `opacity-50` put the
 * counts at 2.62 to 3.70 : 1 in Aroh light.
 *
 * The fix is a CSS variant, `[html[data-refresh]_&]:opacity-100`. It applies
 * only when `<html>` carries `data-refresh`, so with the flag off Metorite
 * keeps today's dim. These two components are in the Studio screen kit, whose
 * runtime has no `process`, so they must not read `DESIGN_REFRESH`
 * (`frameRuntime.test.ts` fails if they do).
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

import { INACTIVE_COUNT_CLASS } from "./FilterPills";
import { SEGMENTED_COUNT_CLASS, UNDERLINE_COUNT_CLASS } from "./Tabs";

const HERE = fileURLToPath(new URL(".", import.meta.url));
const VARIANT = "[html[data-refresh]_&]:opacity-100";
const COUNTS = { INACTIVE_COUNT_CLASS, UNDERLINE_COUNT_CLASS, SEGMENTED_COUNT_CLASS };

describe("THEME-1m: tab and pill counts keep their ink under the refresh", () => {
  it("each count lifts its dim to full opacity under html[data-refresh]", () => {
    for (const [name, cls] of Object.entries(COUNTS)) expect(cls.split(" "), name).toContain(VARIANT);
  });

  it("each count keeps today's dim without the flag, so Metorite does not change", () => {
    expect(INACTIVE_COUNT_CLASS.split(" ")).toContain("opacity-60");
    expect(UNDERLINE_COUNT_CLASS.split(" ")).toContain("opacity-60");
    expect(SEGMENTED_COUNT_CLASS.split(" ")).toContain("opacity-50");
  });

  it("the underline count keeps its size and tabular figures", () => {
    expect(UNDERLINE_COUNT_CLASS).toContain("text-[10px]");
    expect(UNDERLINE_COUNT_CLASS).toContain("tabular-nums");
  });

  it("each count span uses its constant, and no file of the kit reads DESIGN_REFRESH", () => {
    for (const [file, names] of [
      ["FilterPills.tsx", ["INACTIVE_COUNT_CLASS"]],
      ["Tabs.tsx", ["UNDERLINE_COUNT_CLASS", "SEGMENTED_COUNT_CLASS"]],
    ] as const) {
      const src = readFileSync(join(HERE, file), "utf8");
      expect(src, file).not.toMatch(/from "@\/lib\/designRefresh"/);
      expect(src, file).not.toMatch(/className="[^"]*opacity-[56]0[^"]*">\{(t|item)\.count\}/);
      for (const name of names) expect(src, `${file} ${name}`).toMatch(new RegExp(`className=\\{[^}]*${name}[^}]*\\}>\\{(t|item)\\.count\\}`));
    }
  });
});
