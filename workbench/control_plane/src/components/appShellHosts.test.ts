/**
 * The chrome hosts keep their state across the phone width (task 5205).
 *
 * Task 4807 keeps the PAGE mounted when the window crosses 768 px. The hosts
 * outside the page used to mount twice, once in each layout. A turn of a
 * tablet then mounted a new copy of each, and the old copy took its state away:
 * a running focus timer (`FocusSession`), the guide's step (`GuideHost`) and an
 * open dialog (`ModeQuestion`, `WelcomeDialog`). The command bar of `ShellFrame`
 * had the same fault.
 *
 * The runner has no DOM (D-PM-21), so this reads the source of `AppShell.tsx`.
 * `e2e/shell-hosts-keep-state.spec.ts` proves the focus timer and the command
 * bar in a browser.
 *
 * R7 fence. Red when a host moves back into one layout, or draws twice, or a
 * `ShellFrame` keeps its own command bar state.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

const SRC = readFileSync(join(fileURLToPath(new URL(".", import.meta.url)), "AppShell.tsx"), "utf8");

/** The hosts that hold state. Each draws once, in the shared list. */
const HOSTS = ["GuideHost", "ModeQuestion", "WelcomeDialog", "FocusSession", "PromoteToast", "PromoteHost", "SyncFailureToast", "SubtaskPromptHost", "ConsentPanelHost", "AccountLeaveQuestion", "RecordingDock", "LiveDock"];

const from = SRC.indexOf("const hosts = (");
const to = SRC.indexOf("const shell = (chrome");
const LIST = SRC.slice(from, to);
const OUTSIDE = SRC.slice(0, from) + SRC.slice(to);

describe("the chrome hosts of the shell", () => {
  it("finds the shared list, before the shell wrapper", () => {
    expect(from).toBeGreaterThan(-1);
    expect(to).toBeGreaterThan(from);
  });

  it.each(HOSTS)("%s draws once, in the shared list, and in no layout", (name) => {
    expect(LIST.match(new RegExp(`<${name}[\\s/>]`, "g"))?.length).toBe(1);
    expect(OUTSIDE.match(new RegExp(`<${name}[\\s/>]`, "g"))).toBeNull();
  });

  it("the shell wrapper draws the list once, before the chrome, so the drawer and the pill paint over it", () => {
    const wrapper = SRC.slice(to);
    expect(wrapper.match(/\{hosts\}/g)?.length).toBe(1);
    expect(wrapper.indexOf("{hosts}")).toBeLessThan(wrapper.indexOf("{chrome}"));
  });

  it("the guide's phone form is a prop, not a second mount", () => {
    expect(LIST).toMatch(/<GuideHost phone=\{isMobile\}/);
  });

  it("the command bar's state is held outside ShellFrame, so a swap of frames keeps it", () => {
    const bar = readFileSync(join(fileURLToPath(new URL("../lib/shell/", import.meta.url)), "ShellBar.tsx"), "utf8");
    const frame = bar.slice(bar.indexOf("export function ShellFrame("));
    expect(bar).toMatch(/let commandBar: CommandBarState/);
    expect(frame).toMatch(/useCommandBarState\(\)/);
    // No local copy of the open flag or the seed inside the frame.
    expect(frame.slice(0, frame.indexOf("return (")).match(/useState\(\s*(false|"")\s*\)/g)).toBeNull();
  });

  it("a bar that the phone opened never draws its modal on a desktop with the one field (D102)", () => {
    const bar = readFileSync(join(fileURLToPath(new URL("../lib/shell/", import.meta.url)), "ShellBar.tsx"), "utf8");
    expect(bar).toMatch(/<CommandBar\s+open=\{open && !unified\}/);
    expect(bar).toMatch(/if \(unified && open\) close\(\)/);
  });
});
