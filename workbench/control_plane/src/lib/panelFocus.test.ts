/**
 * Task 4909: a portalled panel that holds the focus. The CRM's Board options
 * panel sat at the end of `<body>`, so Tab went from its button to "Export"
 * and never reached a toggle. These tests drive the rules of
 * `lib/panelFocus.ts` as a keyboard member would, on a fake page (the runner
 * has no DOM). `AnchoredPanel.test.ts` pins the wiring and the callers.
 */
import { describe, expect, it } from "vitest";

import {
  TAB_STOP_SELECTOR,
  closeFocus,
  nextTabStop,
  openFocus,
  tabStops,
  trapTab,
  type FocusRoot,
  type FocusTarget,
} from "./panelFocus";

/** A page with one focused element, as `document.activeElement`. */
class Page {
  active: unknown = null;
}

class El implements FocusTarget {
  isConnected = true;
  constructor(
    readonly page: Page,
    readonly name: string,
    public tabIndex = 0,
    public visible = true,
  ) {}
  focus() {
    this.page.active = this;
  }
  getClientRects() {
    return { length: this.visible ? 1 : 0 };
  }
}

class Panel extends El implements FocusRoot {
  constructor(
    page: Page,
    readonly items: El[],
  ) {
    super(page, "panel", -1);
  }
  querySelectorAll(selector: string) {
    expect(selector).toBe(TAB_STOP_SELECTOR);
    return this.items;
  }
  contains(node: unknown) {
    return node === this || this.items.includes(node as El);
  }
}

const tab = (shiftKey = false) => ({ key: "Tab", shiftKey });

/** The CRM's Board options panel, as a deals board draws it. */
function boardOptions() {
  const page = new Page();
  const trigger = new El(page, "Board options");
  const names = [
    "Empty stages",
    "Keep Won and Lost in the saved order",
    "Card fields",
    "Next activity first",
    "Newest first",
  ];
  const panel = new Panel(
    page,
    names.map((n) => new El(page, n)),
  );
  return { page, trigger, panel };
}

describe("panelFocus: a keyboard member in the Board options panel", () => {
  it("opens with Enter, Tabs through every toggle, and Escape gives the focus back", () => {
    const { page, trigger, panel } = boardOptions();
    trigger.focus();
    const opener = page.active as El;

    // Open: the focus moves to the first toggle.
    openFocus(panel, page.active)?.focus();
    expect((page.active as El).name).toBe("Empty stages");

    // Tab walks every toggle, in order, and wraps to the first.
    const seen: string[] = [(page.active as El).name];
    for (let i = 0; i < 5; i++) {
      expect(trapTab(tab(), panel, page.active)).toBe(true);
      seen.push((page.active as El).name);
    }
    expect(seen).toEqual([
      "Empty stages",
      "Keep Won and Lost in the saved order",
      "Card fields",
      "Next activity first",
      "Newest first",
      "Empty stages",
    ]);
    // The focus never left the panel. Without the rule it went to "Export".
    expect(panel.contains(page.active)).toBe(true);

    // Shift+Tab from the first wraps to the last.
    trapTab(tab(true), panel, page.active);
    expect((page.active as El).name).toBe("Newest first");

    // Escape: the caller closes the panel, and the focus goes back.
    closeFocus(opener, panel.contains(page.active))?.focus();
    expect(page.active).toBe(trigger);
  });

  it("gives the focus back when the closing panel left it on <body>", () => {
    const { trigger } = boardOptions();
    expect(closeFocus(trigger, true)).toBe(trigger);
  });

  it("leaves the focus where a click outside put it", () => {
    const { page, trigger, panel } = boardOptions();
    const other = new El(page, "Export");
    other.focus();
    expect(closeFocus(trigger, panel.contains(page.active))).toBeNull();
  });

  it("gives nothing back to a trigger that left the page", () => {
    const { trigger } = boardOptions();
    trigger.isConnected = false;
    expect(closeFocus(trigger, true)).toBeNull();
    expect(closeFocus(null, true)).toBeNull();
  });

  it("keeps the focus that the caller put in the panel (an autoFocus field)", () => {
    const { page, panel } = boardOptions();
    panel.items[2].focus();
    expect(openFocus(panel, page.active)).toBeNull();
  });

  it("focuses the panel itself when it has no tab stop, and Tab stays there", () => {
    const page = new Page();
    const panel = new Panel(page, [new El(page, "hidden", 0, false), new El(page, "skip", -1)]);
    expect(tabStops(panel)).toEqual([]);
    openFocus(panel, null)?.focus();
    expect(page.active).toBe(panel);
    expect(trapTab(tab(), panel, page.active)).toBe(true);
    expect(page.active).toBe(panel);
  });

  it("skips a hidden or a tabindex -1 element", () => {
    const page = new Page();
    const a = new El(page, "a");
    const b = new El(page, "b", 0, false);
    const c = new El(page, "c", -1);
    const d = new El(page, "d");
    expect(tabStops(new Panel(page, [a, b, c, d]))).toEqual([a, d]);
  });

  it("leaves every key but a plain Tab to the caller", () => {
    const { page, panel } = boardOptions();
    panel.items[0].focus();
    for (const key of [
      { key: "Escape", shiftKey: false },
      { key: "ArrowDown", shiftKey: false },
      { key: "Tab", shiftKey: false, ctrlKey: true },
      { key: "Tab", shiftKey: false, altKey: true },
    ]) {
      expect(trapTab(key, panel, page.active)).toBe(false);
    }
    expect(page.active).toBe(panel.items[0]);
  });
});

describe("nextTabStop", () => {
  it("wraps at both ends, and starts from the panel at either end", () => {
    expect(nextTabStop(3, 0, false)).toBe(1);
    expect(nextTabStop(3, 2, false)).toBe(0);
    expect(nextTabStop(3, 0, true)).toBe(2);
    expect(nextTabStop(3, -1, false)).toBe(0);
    expect(nextTabStop(3, -1, true)).toBe(2);
    expect(nextTabStop(0, -1, false)).toBe(-1);
  });
});
