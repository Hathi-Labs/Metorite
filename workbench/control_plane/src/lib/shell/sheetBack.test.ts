/**
 * ONE-1d (task 5273): the back row of the phone sheet. The rule is pure, the
 * tap is a handler, and the dock wires both behind the flag.
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { afterEach, describe, expect, it, vi } from "vitest";

import { sheetBackLabel, sheetBackTap } from "./sheetBack";
import { sheetBackOn } from "./sheetBackFlag";

const src = (rel: string) =>
  readFileSync(fileURLToPath(new URL(rel, import.meta.url)), "utf8").replace(/\r\n/g, "\n");

const FACTS = { label: "Field visits", facts: ["The member edits the app Field visits."] };
const ON = { on: true, open: true, phone: true, chatFirst: true, form: "full" as const, facts: FACTS };

describe("sheetBackLabel", () => {
  it("names the page on an open phone sheet in its full form", () => {
    expect(sheetBackLabel(ON)).toBe("Field visits");
  });
  it("is null with the flag off", () => {
    expect(sheetBackLabel({ ...ON, on: false })).toBeNull();
  });
  it("is null on a desktop, in either form", () => {
    expect(sheetBackLabel({ ...ON, phone: false })).toBeNull();
    expect(sheetBackLabel({ ...ON, phone: false, form: "dock" })).toBeNull();
  });
  it("is null on the strip, and when the sheet is closed", () => {
    expect(sheetBackLabel({ ...ON, form: "peek" })).toBeNull();
    expect(sheetBackLabel({ ...ON, open: false })).toBeNull();
  });
  it("is null with no page name", () => {
    expect(sheetBackLabel({ ...ON, facts: null })).toBeNull();
    expect(sheetBackLabel({ ...ON, facts: { facts: ["x"] } })).toBeNull();
    expect(sheetBackLabel({ ...ON, facts: { label: "   ", facts: [] } })).toBeNull();
  });
  it("is null without the chat-first strip to drop to", () => {
    expect(sheetBackLabel({ ...ON, chatFirst: false })).toBeNull();
  });
  it("folds the white space of a name", () => {
    expect(sheetBackLabel({ ...ON, facts: { label: "  Field \n visits ", facts: [] } })).toBe("Field visits");
  });
});

describe("sheetBackTap", () => {
  it("drops the sheet to the strip", () => {
    const set = vi.fn();
    sheetBackTap(set);
    expect(set).toHaveBeenCalledTimes(1);
    expect(set).toHaveBeenCalledWith("peek");
  });
  it("never closes the assistant", () => {
    const code = src("./sheetBack.ts").replace(/\/\*[\s\S]*?\*\//g, "").replace(/\/\/.*/g, "");
    expect(code).not.toMatch(/closeAssistant/);
  });
});

describe("the dock wires the back row", () => {
  const dock = src("./AssistantDock.tsx");
  it("reads the flag once and draws the row only from the rule", () => {
    expect(dock).toContain("useState(() => sheetBackOn())");
    expect(dock).toMatch(/const backLabel = sheetBackLabel\(\{ on: sheetBack, open: st\.open, phone, chatFirst, form, facts \}\)/);
    expect(dock).toMatch(/\{backLabel \? \(/);
  });
  it("taps through sheetBackTap, a design-system Button", () => {
    const row = dock.slice(dock.indexOf('data-sheet-back=""'), dock.indexOf("</Button>", dock.indexOf('data-sheet-back=""')));
    expect(row).toContain("<Button");
    expect(row).toContain('icon="ArrowLeft"');
    expect(row).toContain("sheetBackTap()");
    expect(row).not.toContain("closeAssistant");
    expect(row).not.toContain("<button");
  });
});

describe("sheetBackOn", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
  });
  it("is off by default", () => {
    vi.stubEnv("NEXT_PUBLIC_SHELL_SHEET_BACK", "");
    expect(sheetBackOn()).toBe(false);
  });
  it("is on with the build flag", () => {
    vi.stubEnv("NEXT_PUBLIC_SHELL_SHEET_BACK", "1");
    expect(sheetBackOn()).toBe(true);
  });
  it("takes the dev key only outside production", () => {
    vi.stubEnv("NEXT_PUBLIC_SHELL_SHEET_BACK", "");
    vi.stubGlobal("localStorage", { getItem: (k: string) => (k === "cc-shell-sheet-back" ? "1" : null) });
    expect(sheetBackOn()).toBe(true);
    vi.stubEnv("NODE_ENV", "production");
    expect(sheetBackOn()).toBe(false);
  });
});
