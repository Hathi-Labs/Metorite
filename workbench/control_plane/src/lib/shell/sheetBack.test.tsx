/**
 * ONE-1d (task 5273): the back row of the phone sheet. The rule is pure, the
 * row renders to a string, and the dock wires both behind the flag.
 *
 * Mutation 1: show `facts.label` in the row. "shows the pane, not the open record" turns red.
 * Mutation 2: drop the `here` check. "is null with no pane" turns red.
 * Mutation 3: wire the row to `closeAssistant`. "drops through toPeek" turns red.
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { isValidElement, type ReactElement, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import { sheetBackLabel } from "./sheetBack";
import { sheetBackOn } from "./sheetBackFlag";
import SheetBackRow from "./SheetBackRow";

const src = (rel: string) =>
  readFileSync(fileURLToPath(new URL(rel, import.meta.url)), "utf8").replace(/\r\n/g, "\n");

const EMAIL = { label: "Email" };
const ON = { on: true, open: true, phone: true, chatFirst: true, form: "full" as const, here: EMAIL, facts: null };

describe("sheetBackLabel", () => {
  it("names the pane when the app publishes no facts", () => {
    expect(sheetBackLabel(ON)).toBe("Email");
    expect(sheetBackLabel({ ...ON, here: { label: "People" } })).toBe("People");
  });
  it("shows the pane, not the open record", () => {
    const facts = { label: "Re: invoice 42", facts: ["The member reads one mail."] };
    expect(sheetBackLabel({ ...ON, facts })).toBe("Email");
    expect(sheetBackLabel({ ...ON, here: { label: "Tasks" }, facts: { label: "Call the bank", facts: [] } })).toBe("Tasks");
  });
  it("names the app that the Studio IDE builds", () => {
    const facts = { label: "Field visits", app: "Field visits", facts: ["x"] };
    expect(sheetBackLabel({ ...ON, here: { label: "AI Studio" }, facts })).toBe("Field visits");
  });
  it("falls back to the pane when the app name is blank, and folds white space", () => {
    expect(sheetBackLabel({ ...ON, facts: { app: "   ", facts: [] } })).toBe("Email");
    expect(sheetBackLabel({ ...ON, facts: { app: "  Field \n visits ", facts: [] } })).toBe("Field visits");
  });
  it("is null with no pane", () => {
    expect(sheetBackLabel({ ...ON, here: null })).toBeNull();
    expect(sheetBackLabel({ ...ON, here: null, facts: { app: "Field visits", facts: [] } })).toBeNull();
    expect(sheetBackLabel({ ...ON, here: { label: "  " } })).toBeNull();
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
  it("is null without the chat-first strip to drop to", () => {
    expect(sheetBackLabel({ ...ON, chatFirst: false })).toBeNull();
  });
});

/** The first element in a tree whose props carry an onClick. */
function clickable(node: ReactNode): ReactElement<{ onClick: () => void }> | null {
  if (!isValidElement(node)) return null;
  const props = node.props as { onClick?: unknown; children?: ReactNode };
  if (typeof props.onClick === "function") return node as ReactElement<{ onClick: () => void }>;
  const kids = Array.isArray(props.children) ? props.children : [props.children];
  for (const k of kids) {
    const hit = clickable(k);
    if (hit) return hit;
  }
  return null;
}

describe("SheetBackRow", () => {
  it("draws the app name and says where it goes", () => {
    const html = renderToStaticMarkup(<SheetBackRow label="Field visits" onBack={() => {}} />);
    expect(html).toContain('data-sheet-back=""');
    expect(html).toContain('aria-label="Back to Field visits"');
    expect(html).toContain('title="Back to Field visits"');
    expect(html).toMatch(/<button[^>]*>[\s\S]*Field visits[\s\S]*<\/button>/);
    expect(html).toContain("<svg");
  });
  it("calls onBack on a tap", () => {
    const onBack = vi.fn();
    const hit = clickable(SheetBackRow({ label: "Email", onBack }));
    expect(hit).not.toBeNull();
    hit!.props.onClick();
    expect(onBack).toHaveBeenCalledTimes(1);
  });
  it("uses the design-system Button, not a hand-rolled one", () => {
    const row = src("./SheetBackRow.tsx");
    expect(row).toContain('import Button from "@/components/ui/Button"');
    expect(row).not.toContain("<button");
  });
});

describe("the dock wires the back row", () => {
  const dock = src("./AssistantDock.tsx");
  it("reads the flag once and draws the row only from the rule", () => {
    expect(dock).toContain("useState(() => sheetBackOn())");
    expect(dock).toMatch(/const backLabel = sheetBackLabel\(\{ on: sheetBack, open: st\.open, phone, chatFirst, form, here, facts \}\)/);
    expect(dock).toMatch(/\{backLabel \? \(/);
  });
  it("drops through toPeek, the same drop as the handle, and never closes the chat", () => {
    expect(dock).toMatch(/<SheetBackRow label=\{backLabel\} onBack=\{toPeek\}/);
    const peek = dock.slice(dock.indexOf("const toPeek = useCallback("), dock.indexOf("}, []);", dock.indexOf("const toPeek = useCallback(")));
    expect(peek).toContain('setAssistantMode("peek")');
    expect(peek).toContain("setPickerOpen(false)");
    expect(peek).not.toContain("closeAssistant");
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
