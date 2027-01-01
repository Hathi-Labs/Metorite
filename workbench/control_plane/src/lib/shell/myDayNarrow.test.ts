/**
 * Task 7137: the refreshed My Day in a narrow page area, on both brands. The
 * rules are CSS, and vitest lays nothing out, so each rule is held by its text.
 * The captures of the task are the proof of the layout.
 *
 * Mutation: delete any one of the rules in `globals.css` -> red.
 */
import { readFileSync } from "node:fs";

import { describe, expect, it } from "vitest";

const css = readFileSync(new URL("../../app/globals.css", import.meta.url), "utf8")
  .replace(/\r\n/g, "\n")
  .replace(/\/\*[\s\S]*?\*\//g, "");

/** The body of the at-rule or rule that starts with `head`, braces balanced. */
function block(head: string, from = css): string {
  const start = from.indexOf(`${head} {`);
  if (start < 0) return "";
  let depth = 0;
  for (let i = from.indexOf("{", start); i < from.length; i++) {
    if (from[i] === "{") depth++;
    if (from[i] === "}" && --depth === 0) return from.slice(from.indexOf("{", start) + 1, i);
  }
  return "";
}

const ROW = ".rf-home [data-feed-group] [data-feed-row]";

describe("the narrow feed row", () => {
  const narrow = block("@container rf-feed (max-width: 39.99rem)");

  it("measures the feed group, and applies from 640px of window only", () => {
    expect(block(".rf-home [data-feed-group]")).toContain("container: rf-feed / inline-size;");
    expect(css).toMatch(/@media \(min-width: 640px\) \{\s+@container rf-feed \(max-width: 39\.99rem\) \{/);
  });

  it("puts the acts under the title, shown and wrapped", () => {
    const acts = block(`${ROW} > div:has(> [data-feed-act])`, narrow);
    for (const line of ["order: 1;", "flex-basis: 100%;", "flex-wrap: wrap;", "width: auto;", "margin-left: 0;", "padding-left: 2.875rem;", "overflow: visible;", "opacity: 1;", "pointer-events: auto;"]) {
      expect(acts, line).toContain(line);
    }
    expect(block(`${ROW} > span:has(> [data-feed-menu])`, narrow)).toContain("opacity: 1;");
    expect(block(`${ROW} > .basis-full`, narrow)).toContain("order: 2;");
  });

  it("gives the title two lines", () => {
    const title = block(`${ROW} h2 > :first-child`, narrow);
    expect(title).toContain("-webkit-line-clamp: 2;");
    expect(title).toContain("white-space: normal;");
    expect(title).toContain("overflow-wrap: anywhere;");
  });

  it("moves the time to the source line, so it takes no width from the title", () => {
    expect(block(`${ROW} > span.tabular-nums`, narrow)).toContain("display: none;");
    expect(block(`${ROW} [data-feed-phone-time]`, narrow)).toContain("display: inline;");
  });

  it("comes after the hover rule, which has the same specificity", () => {
    expect(css.indexOf("@container rf-feed")).toBeGreaterThan(css.indexOf("@media (hover: hover) and (min-width: 640px)"));
  });
});

describe("the narrow head", () => {
  it("measures the head, and keeps three tiles in one row", () => {
    expect(block(".rf-home-head")).toContain("container: rf-head / inline-size;");
    const narrow = block("@container rf-head (max-width: 37.99rem)");
    expect(block(".rf-tiles", narrow)).toContain("grid-template-columns: repeat(3, minmax(0, 1fr));");
    // 12px is the floor, also at compact density (UX_RUBRIC.md U15).
    expect(block(".rf-tile-label", narrow)).toContain("font-size: max(12px, 0.8125rem);");
    expect(block(".rf-tile-note", narrow)).toContain("display: none;");
    expect(block(".rf-tile-act", narrow)).toContain("position: absolute;");
  });

  it("sets the picture beside the greeting only in a wide head", () => {
    const wide = block("@container rf-head (min-width: 38rem)");
    expect(block(".rf-hero", wide)).toContain("grid-template-columns: minmax(0, 1.2fr) minmax(0, 1fr);");
    // The window decides neither form, so one phone block holds no tile rule.
    expect(block("@media (max-width: 639px)", css.slice(css.indexOf(".rf-hero-head p::before")))).not.toContain("rf-tile");
  });
});
