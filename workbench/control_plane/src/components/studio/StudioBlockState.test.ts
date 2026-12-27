/**
 * STU-LY-1 fence: the component draws each shared state from the design-system parts, and a layout
 * preset keeps no copy of a state of its own.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it, vi } from "vitest";

import StudioBlockState, { type StudioBlockStateProps } from "@/components/studio/StudioBlockState";
import { SkeletonRows } from "@/components/ui/Skeleton";
import { resetKitPropReports } from "@/lib/studio/kit/kitProps";

const base: StudioBlockStateProps = {
  loading: false, error: null, forbidden: false, rows: 0, filtersActive: false, noun: "visits", create: "visit",
};
const draw = (p: Partial<StudioBlockStateProps>) => renderToStaticMarkup(createElement(StudioBlockState, { ...base, ...p }));

describe("StudioBlockState", () => {
  it("draws nothing when the block has rows", () => {
    expect(draw({ rows: 2 })).toBe("");
  });

  // Task 6603 (round 5 of the Studio build eval): both Mira apps wrapped each view in the block,
  // and every view drew "No undefined yet." in place of its content.
  describe("as a wrapper of a view (no rows given)", () => {
    const wrap = (p: Partial<StudioBlockStateProps>) =>
      renderToStaticMarkup(createElement(StudioBlockState, { loading: false, error: null, ...p }, createElement("p", null, "the claims")));
    it("draws its children when it is not loading and has no error", () => {
      expect(wrap({})).toBe("<p>the claims</p>");
    });
    it("draws the skeleton while it loads, and the error with Retry when the read fails", () => {
      expect(wrap({ loading: true })).toContain('aria-busy="true"');
      expect(wrap({ loading: true })).not.toContain("the claims");
      const failed = wrap({ error: "boom", onRetry: () => undefined });
      expect(failed).toContain("did not load");
      expect(failed).toContain("Retry");
      expect(failed).not.toContain("the claims");
    });
    it("never prints undefined when the screen gives no noun", () => {
      expect(wrap({ loading: true })).toContain('aria-label="Loading items"');
      const empty = renderToStaticMarkup(createElement(StudioBlockState, { loading: false, error: null, rows: 0 }));
      expect(empty).toContain("No items yet.");
      expect(empty).not.toContain("undefined");
    });
    it("keeps the empty state for a block that counts its rows", () => {
      const html = renderToStaticMarkup(createElement(StudioBlockState, { ...base, rows: 0 }, createElement("p", null, "the claims")));
      expect(html).toContain("No visits yet.");
      expect(html).not.toContain("the claims");
    });
    it("draws the no-access and not-found states over its children", () => {
      expect(wrap({ forbidden: true })).toContain("You cannot open the items.");
      expect(wrap({ missing: true })).toContain("was not found");
      expect(wrap({ forbidden: true })).not.toContain("the claims");
    });
    it("draws its children while a filter is on (the view shows its own no-match state)", () => {
      expect(wrap({ filtersActive: true })).toBe("<p>the claims</p>");
    });
    it("keeps the empty state when its children draw nothing, so a page is never blank", () => {
      const html = renderToStaticMarkup(createElement(StudioBlockState, { loading: false, error: null }, []));
      expect(html).toContain("No items yet.");
    });
    it("takes the shadcn names: isLoading for loading, and a row list for rows", () => {
      const aliased = renderToStaticMarkup(createElement(StudioBlockState,
        { isLoading: true, error: null } as Partial<StudioBlockStateProps>, createElement("p", null, "the claims")));
      expect(aliased).toContain('aria-busy="true"');
      const list = (rows: unknown[]) => renderToStaticMarkup(createElement(StudioBlockState,
        { ...base, rows: rows as unknown as number }, createElement("p", null, "the claims")));
      expect(list([{}, {}])).toBe("<p>the claims</p>");
      expect(list([])).toContain("No visits yet.");
    });
    it("draws its children when a block that counts its rows has rows", () => {
      const html = renderToStaticMarkup(createElement(StudioBlockState, { ...base, rows: 3 }, createElement("p", null, "the claims")));
      expect(html).toBe("<p>the claims</p>");
    });
    it("logs one error for a prop that it does not read, so the render check fails", () => {
      resetKitPropReports();
      const spy = vi.spyOn(console, "error").mockImplementation(() => undefined);
      try {
        renderToStaticMarkup(createElement(StudioBlockState, { loading: false, error: null, emptyText: "x" } as Partial<StudioBlockStateProps>));
        expect(spy).toHaveBeenCalledTimes(1);
        expect(String(spy.mock.calls[0][0])).toContain('StudioBlockState: unknown prop "emptyText"');
      } finally {
        spy.mockRestore();
      }
    });
  });
  it("draws the loading skeleton with a busy status", () => {
    const html = draw({ loading: true });
    expect(html).toContain('aria-busy="true"');
    expect(html).toContain("animate-pulse");
  });
  it("draws one skeleton card for a tile of a dashboard", () => {
    const html = draw({ loading: true, shape: "tile" });
    expect(html).toContain("animate-pulse");
    expect(html.match(/animate-pulse/g)).toHaveLength(1);
  });
  it("tells a screen reader what loads, in every shape", () => {
    for (const shape of ["rows", "board", "stats", "tile"] as const) {
      const html = draw({ loading: true, shape });
      expect(html, shape).toContain('aria-label="Loading visits"');
      expect(html, shape).toContain('aria-busy="true"');
      expect(html, shape).toContain('role="status"');
    }
  });
  it("keeps the plain Loading label on a bare skeleton", () => {
    const html = renderToStaticMarkup(createElement(SkeletonRows, {}));
    expect(html).toContain('aria-label="Loading"');
  });
  it("draws the empty state with the create action", () => {
    const html = draw({ onCreate: () => {} });
    expect(html).toContain("No visits yet.");
    expect(html).toMatch(/<button[^>]*>[^<]*New visit/);
  });
  it("draws All clear in the success tone for an empty queue", () => {
    const html = draw({ allClear: true });
    expect(html).toContain("All clear.");
    expect(html).toContain("text-success");
    expect(html).not.toContain("<button");
  });
  it("draws Clear filters on a filtered empty", () => {
    expect(draw({ filtersActive: true, onClearFilters: () => {} })).toMatch(/<button[^>]*>[^<]*Clear filters/);
  });
  it("draws an alert with Retry and never the server text", () => {
    const html = draw({ error: "boom 500", onRetry: () => {} });
    expect(html).toContain('role="alert"');
    expect(html).toMatch(/<button[^>]*>[^<]*Retry/);
    expect(html).not.toContain("boom");
  });
  it("draws an alert with no Retry for an error that a second try cannot change", () => {
    const html = draw({ error: "x", retryable: false, onRetry: () => {} });
    expect(html).toContain('role="alert"');
    expect(html).toContain("cannot be shown");
    expect(html).not.toContain("<button");
  });
  it("tells a member whose session ended to sign in again, with no Retry", () => {
    const html = draw({ error: "x", signedOut: true, retryable: false, onRetry: () => {} });
    expect(html).toContain('role="alert"');
    expect(html).toContain("Your session ended.");
    expect(html).toContain("Sign in again to see the visits.");
    expect(html).not.toContain("<button");
  });
  it("draws no-permission with no button", () => {
    const html = draw({ forbidden: true, askWho: "an admin" });
    expect(html).toContain("You cannot open the visits.");
    expect(html).toContain("Ask an admin for access.");
    expect(html).not.toContain("<button");
  });
  it("adds no colour of its own", () => {
    const src = readFileSync(join(__dirname, "StudioBlockState.tsx"), "utf-8");
    expect(src).not.toMatch(/#[0-9a-fA-F]{3,8}\b|\b(?:bg|text|border)-(?:red|green|blue|amber|yellow|gray|slate)-/);
  });
});

const LOCAL_COPY = /animate-pulse|<Skeleton|SkeletonRows|SkeletonBoard|ui\/Skeleton|EmptyState|Retry/;

describe("the fence regex", () => {
  it("matches each known bad line, so an empty folder is never the only proof", () => {
    for (const bad of ['<div className="animate-pulse" />', "<Skeleton className=\"h-4\" />", "<SkeletonRows />", 'import { SkeletonBoard } from "x"',
      'import { Skeleton } from "@/components/ui/Skeleton"', 'import { EmptyState } from "../../EmptyState"', "<Button>Retry</Button>"]) {
      expect(LOCAL_COPY.test(bad), bad).toBe(true);
    }
    expect(LOCAL_COPY.test('<StudioBlockState loading rows={0} />')).toBe(false);
  });
});

describe("no local copy of a state in a layout preset", () => {
  it("keeps skeletons, retry buttons and empty sentences out of the layout files", () => {
    const dir = join(__dirname, "layouts");
    if (!existsSync(dir)) return;
    for (const f of readdirSync(dir).filter((n) => /\.tsx$/.test(n) && !/\.test\./.test(n))) {
      const src = readFileSync(join(dir, f), "utf-8");
      expect(src, f).not.toMatch(LOCAL_COPY);
    }
  });
});
