/**
 * `SaveMark` (`DESIGN_SYSTEM.md` §12 and M7, CRM-U17b-1): the three states,
 * the live region, one width, and no raw colour.
 *
 * The rules live in the pure `saveMarkView`. `renderToStaticMarkup` draws
 * the markup of each state, because the suite runs in `node` with no DOM.
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import SaveMark, {
  SAVE_MARK_WIDTH,
  SAVED_WORDS,
  SAVING_WORDS,
  TRY_AGAIN_LABEL,
  UNDO_LABEL,
  keepsFocus,
  type SaveMarkInput,
  saveMarkView,
} from "./SaveMark";

const BASE: SaveMarkInput = { phase: "idle", pending: false, error: null, saved: false, canUndo: false };
const STATES: Record<string, SaveMarkInput> = {
  idle: BASE,
  quiet: { ...BASE, phase: "running" },
  saving: { ...BASE, phase: "running", pending: true },
  saved: { ...BASE, phase: "done", saved: true },
  savedUndo: { ...BASE, phase: "done", saved: true, canUndo: true },
  fading: { ...BASE, phase: "idle", saved: true },
  failed: { ...BASE, phase: "failed", error: "The name is taken." },
};

const draw = (s: SaveMarkInput, className?: string) =>
  renderToStaticMarkup(createElement(SaveMark, { action: { ...s, undoLabel: "hid Won" }, className }));

describe("the states", () => {
  it("shows nothing when idle, and nothing in the first 300 ms of a write", () => {
    expect(saveMarkView(STATES.idle)).toMatchObject({ kind: "none", visible: false, button: null });
    expect(saveMarkView(STATES.quiet)).toMatchObject({ kind: "none", visible: false, button: null });
  });

  it("Saving… after 300 ms", () => {
    expect(saveMarkView(STATES.saving)).toMatchObject({ kind: "saving", text: SAVING_WORDS, visible: true });
    expect(draw(STATES.saving)).toContain("Saving…");
  });

  it("Saved ✓, with Undo only for a reversible write", () => {
    expect(saveMarkView(STATES.saved)).toMatchObject({ kind: "saved", text: SAVED_WORDS, button: null, tone: "success" });
    expect(saveMarkView(STATES.savedUndo).button).toBe("undo");
    const html = draw(STATES.savedUndo);
    expect(html).toContain("Saved ✓");
    expect(html).toContain(`>${UNDO_LABEL}</button>`);
    expect(html).toContain('title="Undo hid Won"');
    expect(draw(STATES.saved)).not.toContain("<button");
  });

  it("the Saved words fade out in place, hidden from a screen reader, with no button", () => {
    const view = saveMarkView(STATES.fading);
    expect(view).toMatchObject({ text: SAVED_WORDS, visible: false, button: null });
    const html = draw(STATES.fading);
    expect(html).toContain("opacity-0");
    expect(html).toContain('aria-hidden="true"');
    expect(html).not.toContain("<button");
  });

  it("a failure shows its reason and the one Try again label", () => {
    expect(saveMarkView(STATES.failed)).toMatchObject({ kind: "failed", text: "The name is taken.", button: "retry", tone: "danger" });
    const html = draw(STATES.failed);
    expect(html).toContain("The name is taken.");
    expect(html).toContain(`>${TRY_AGAIN_LABEL}</button>`);
    expect(html).not.toContain(">Retry<");
  });
});

describe("the live region and the focus", () => {
  it.each(Object.keys(STATES))("%s draws one polite status region", (name) => {
    const html = draw(STATES[name]);
    expect(html.match(/role="status"/g)).toHaveLength(1);
    expect(html).toContain('aria-live="polite"');
    // The mark takes no focus by itself: it is out of the Tab order, and
    // nothing in it has autofocus. tabindex -1 lets a click put focus back.
    expect(html.match(/tabindex="[^"]*"/gi) ?? []).toEqual(['tabindex="-1"']);
    expect(html).not.toMatch(/autofocus/i);
  });

  it("each button is the shared Button, so it carries the focus ring (G5)", () => {
    for (const s of [STATES.savedUndo, STATES.failed]) {
      expect(draw(s)).toMatch(/<button[^>]*class="[^"]*cc-control/);
    }
  });
});

describe("the focus after a click on Undo or Try again", () => {
  it("moves to the mark only when the pressed button had the focus", () => {
    const button = { id: "undo" };
    expect(keepsFocus(button, button)).toBe(true);
    expect(keepsFocus(button, { id: "search box" })).toBe(false);
    expect(keepsFocus(button, null)).toBe(false);
    expect(keepsFocus(null, null)).toBe(false);
  });

  const source = readFileSync(fileURLToPath(new URL("./SaveMark.tsx", import.meta.url)), "utf-8");

  it("focuses the mark in one place, the click handler of its own buttons", () => {
    expect(source.match(/\.focus\(/g)).toHaveLength(1);
    expect(source).toMatch(/if \(hadFocus\) markRef\.current\?\.focus\(\);/);
    expect(source).toMatch(/const hadFocus = keepsFocus\(button, button\.ownerDocument\.activeElement\);/);
    expect(source.match(/onClick=\{\(event\) => press\(event, action\.(?:undo|retry)\)\}/g)).toHaveLength(2);
    expect(source).not.toMatch(/useEffect|autoFocus/);
  });
});

describe("the target size and the type size", () => {
  it.each(["savedUndo", "failed"])("%s: each button is at least 24 px tall, and so is the mark", (name) => {
    const html = draw(STATES[name]);
    const root = html.match(/^<span[^>]*class="([^"]*)"/)?.[1] ?? "";
    expect(root.split(/\s+/)).toContain("min-h-6");
    for (const cls of html.matchAll(/<button[^>]*class="([^"]*)"/g)) {
      expect(cls[1].split(/\s+/)).toContain("min-h-6");
    }
  });

  it.each(Object.keys(STATES))("%s has a floor of 24 px (min-h-6). The failed state may grow with its reason", (name) => {
    const root = draw(STATES[name]).match(/^<span[^>]*class="([^"]*)"/)?.[1] ?? "";
    expect(root.split(/\s+/)).toContain("min-h-6");
  });

  it("uses text-xs, a rem step that follows density, and no px size", () => {
    const html = draw(STATES.failed);
    expect(html).toContain("text-xs");
    expect(html).not.toMatch(/text-\[\d+px\]/);
  });
});

describe("the mark draws no focus ring, and its buttons keep theirs", () => {
  it.each(["savedUndo", "failed"])("%s", (name) => {
    const html = draw(STATES[name]);
    const root = (html.match(/^<span[^>]*class="([^"]*)"/)?.[1] ?? "").split(/\s+/);
    expect(root).toContain("outline-none");
    expect(root.some((c) => /(?:^|:)ring(?:-|$)/.test(c))).toBe(false);
    for (const cls of html.matchAll(/<button[^>]*class="([^"]*)"/g)) {
      const parts = cls[1].split(/\s+/);
      expect(parts).toContain("cc-control");
      expect(parts).not.toContain("outline-none");
    }
  });
});

describe("a long reason", () => {
  const long = "Another member changed this stage. Reload the page, then try again. ".repeat(4).trim();

  it("shows at most four lines, and keeps the full words in the title and the live region", () => {
    const html = draw({ ...STATES.failed, error: long });
    const region = html.match(/<span role="status"[^>]*>([\s\S]*?)<\/span><\/span>/)?.[1] ?? "";
    expect(region).toContain(`title="${long}"`);
    expect(region).toContain('class="line-clamp-4"');
    expect(region.endsWith(`>${long}`)).toBe(true);
  });

  it("clamps only the failed state", () => {
    for (const name of ["saving", "saved", "savedUndo", "fading"]) {
      expect(draw(STATES[name])).not.toContain("line-clamp");
    }
  });
});

describe("one width (M1)", () => {
  it.each(Object.keys(STATES))("%s keeps the same width class", (name) => {
    const root = draw(STATES[name]).match(/^<span[^>]*class="([^"]*)"/)?.[1] ?? "";
    expect(root.split(/\s+/)).toContain(SAVE_MARK_WIDTH);
  });

  it("a caller's width replaces the default and is the same in every state", () => {
    const roots = Object.values(STATES).map((s) => draw(s, "w-32").match(/^<span[^>]*class="([^"]*)"/)?.[1] ?? "");
    for (const root of roots) {
      expect(root.split(/\s+/)).toContain("w-32");
      expect(root.split(/\s+/)).not.toContain(SAVE_MARK_WIDTH);
    }
  });
});

describe("the look", () => {
  const source = readFileSync(fileURLToPath(new URL("./SaveMark.tsx", import.meta.url)), "utf-8");

  it("writes no raw colour, no palette class and no raw button", () => {
    expect(source).not.toMatch(/#[0-9a-f]{3,8}\b|\b(?:rgb|hsl)a?\(/i);
    expect(source).not.toMatch(/\b(?:text|bg|border)-(?:red|green|emerald|sky|amber|gray|slate|zinc)-\d/);
    expect(source).not.toMatch(/<button\b/);
  });

  it("fades with the §4 motion tokens, only when motion is welcome", () => {
    expect(source).toContain("motion-safe:transition-opacity");
    expect(source).toContain("var(--motion-duration)");
    expect(source).not.toMatch(/transition-all|duration-\[\d/);
  });
});
