/**
 * THEME-1h (task 5440): under the design refresh, the buttons of the Tasks
 * capture row keep the 12 px floor. The THEME-1f rule skips an element with a
 * `:text-` class, and the list chip and the "Add many at once" button both carry
 * `hover:text-foreground`. R7 fence of the rule in `globals.css`.
 *
 * 1. The rule exists, starts with `html[data-refresh]`, and reaches only a
 *    `text-xs` button that carries `data-capture-btn`.
 * 2. The Mind sweep button and the chip carry that mark and are `text-xs`.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

const SRC = fileURLToPath(new URL("../../..", import.meta.url));
const CSS = readFileSync(join(SRC, "app", "globals.css"), "utf8");
const INBOX = readFileSync(join(SRC, "app", "tasks", "components", "InboxView.tsx"), "utf8");
const CHIP = readFileSync(join(SRC, "app", "tasks", "components", "CaptureProjectChip.tsx"), "utf8");

const AT = CSS.indexOf("THEME-1h (task 5440)");
const RULE = CSS.slice(CSS.indexOf("*/", AT) + 2, CSS.indexOf("/* The Ask bar is plain under the refresh", AT));

describe("THEME-1h: the Tasks capture row under the refresh", () => {
  it("the rule exists, starts with html[data-refresh], and is scoped to the two marked buttons", () => {
    expect(AT).toBeGreaterThan(-1);
    const head = RULE.split("{")[0].trim();
    expect(head).toBe("html[data-refresh] button[data-capture-btn].text-xs");
    expect(RULE).toContain("font-size: max(12px, var(--text-caption));");
  });

  it("the row carries the mark, and the "Add many at once" button and the chip are text-xs buttons in it", () => {
    expect(INBOX).toMatch(/hover:text-foreground"\s+data-capture-btn/);
    expect(CHIP).toMatch(/\]\.join\(" "\)\}\s+data-capture-btn/);
    expect(INBOX).toMatch(/title=\{`\$\{TASK_WORDS\.addMany\}[^`]*`\}\s+className="[^"]*\btext-xs\b/);
    expect(CHIP).toMatch(/inline-flex max-w-\[12rem\][^"]*\btext-xs\b/);
    // The chip is drawn inside the row.
    expect(INBOX).toContain("<CaptureProjectChip");
  });
});
