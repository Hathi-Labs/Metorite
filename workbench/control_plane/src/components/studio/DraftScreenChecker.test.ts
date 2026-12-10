// @vitest-environment node
import { readFileSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

const here = __dirname;
const read = (p: string) => readFileSync(path.join(here, p), "utf8");

describe("the end-of-build check opens every view (task 5761)", () => {
  it("the probe asks the frame to walk the views, and no member screen does", () => {
    expect(read("DraftScreenChecker.tsx")).toMatch(/author\s+walkViews\s+onResult/);
    // The cell of a member and the page of the draft preview never set it.
    expect(read("CodeScreenCell.tsx")).not.toContain("walkViews");
    expect(read("../../app/studio/screen-preview/page.tsx")).not.toContain("walkViews");
  });

  it("the runtime walks only when the page set the flag, after the first paint", () => {
    const rt = read("../../lib/studio/screenRuntime.ts");
    expect(rt).toMatch(/cc\?\.walk === true\) setTimeout\(\(\) => void runViewWalk\(/);
  });
});
