import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

import { ACTS, tapKeeps } from "./tip";

const plain = { closest: () => null };
const control = { closest: (selector: string) => (selector === ACTS ? {} : null) };

describe("the tooltip after a click", () => {
  it("🔴 stays for a finger on a thing with no act of its own", () => {
    expect(tapKeeps("touch", plain)).toBe(true);
  });
  it("goes for a mouse, for a control and with no words open", () => {
    expect(tapKeeps("mouse", plain)).toBe(false);
    expect(tapKeeps("pen", plain)).toBe(false);
    expect(tapKeeps("touch", control)).toBe(false);
    expect(tapKeeps("touch", null)).toBe(false);
    for (const tag of ["a", "button", "summary", "[data-opens]"]) expect(ACTS.split(", ")).toContain(tag);
  });
  it("is the rule that the tooltip uses, and it hears the finger first", () => {
    const tip = readFileSync(new URL("../app/ui/Tip.tsx", import.meta.url), "utf-8");
    expect(tip).toContain("if (!tapKeeps(pointer, on)) hide();");
    expect(tip).toMatch(/addEventListener\("pointerdown", point, true\)/);
    expect(tip).toMatch(/addEventListener\("click", click\)/);
    expect(tip).not.toMatch(/addEventListener\("click", hide\)/);
    const table = readFileSync(new URL("../app/ui/Table.tsx", import.meta.url), "utf-8");
    expect(table).toContain("data-opens={opens || undefined}");
  });
});
