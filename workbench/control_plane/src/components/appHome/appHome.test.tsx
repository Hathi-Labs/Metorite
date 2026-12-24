/**
 * The App Home frame (AH-1, `navigation_shell.md` §4.6.2, §4.6.3 and §4.6.9).
 *
 * The fence of §4.6.9: it fails when a region draws past its limit, or when
 * the page derives a number. It also holds the states of each region and the
 * spec order.
 *
 * Mutations, seen to fail first: drop the `slice` of `regionView`, and "no
 * region draws past its limit" fails. Draw `{view.shown.length}` beside a
 * region title, and "the frame draws no number that the reads did not send"
 * fails. Swap the Places and Numbers regions, and "draws the regions in the
 * spec order" fails.
 */
import { readFileSync } from "node:fs";
import path from "node:path";

import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { AppHomeFrame, type AppHomeFrameProps } from "./AppHomeFrame";
import { HOME_LIMITS, REGION_ORDER, regionView, type HomeNumber, type HomePlace, type HomeRow } from "./model";

const nums = (n: number): HomeNumber[] =>
  Array.from({ length: n }, (_, i) => ({ key: `n${i}`, label: `Tile ${String.fromCharCode(65 + i)}`, value: 900 + i, href: `/projects/n${i}` }));
const places = (n: number): HomePlace[] =>
  Array.from({ length: n }, (_, i) => ({ key: `p${i}`, title: `Space ${String.fromCharCode(65 + i)}`, line: "On track", href: `/projects/s${i}` }));
const rows = (n: number, kind: string): HomeRow[] =>
  Array.from({ length: n }, (_, i) => ({ key: `${kind}${i}`, title: `${kind} ${String.fromCharCode(65 + i)}`, href: `/projects/${kind}${i}` }));

const ready = <T,>(data: T[], hasMore?: boolean) => ({ data, loading: false, error: null, hasMore });
const LOADING = { loading: true, error: null };
const FAILED = { loading: false, error: "Could not load this. Try again." };

const noop = () => {};

function frame(over: Partial<AppHomeFrameProps> = {}): AppHomeFrameProps {
  return {
    header: { app: "Projects", sentence: "Twelve active projects.", job: { label: "New project", onClick: noop } },
    numbers: { read: ready(nums(3)), empty: { message: "No numbers yet." } },
    places: { read: ready(places(2)), title: "Spaces", all: { label: "All spaces", href: "/projects" }, empty: { message: "No spaces yet." } },
    needs: { read: ready(rows(2, "need")), all: "/tasks" },
    recent: { read: ready(rows(2, "recent")), all: "/projects/updates", empty: { message: "Nothing changed lately." } },
    ...over,
  };
}

const html = (p: AppHomeFrameProps) => renderToStaticMarkup(<AppHomeFrame {...p} />);
const count = (s: string, re: RegExp) => s.match(re)?.length ?? 0;
/** The markup of one region, up to the next region. */
function region(markup: string, id: string): string {
  const start = markup.indexOf(`data-home-region="${id}"`);
  if (start < 0) return "";
  const next = markup.indexOf("data-home-region=", start + 20);
  return markup.slice(start, next < 0 ? undefined : next);
}

describe("no region draws past its limit (§4.6.2)", () => {
  it("the limits are the spec's", () => {
    expect(HOME_LIMITS).toEqual({ numbers: 4, places: 12, needs: 5, recent: 6 });
  });

  it("a long read draws the limit of each region, and a link to all of it", () => {
    const m = html(
      frame({
        numbers: { read: ready(nums(9)), empty: { message: "x" } },
        places: { read: ready(places(20)), title: "Spaces", all: { label: "All spaces", href: "/projects" }, empty: { message: "x" } },
        needs: { read: ready(rows(9, "need")), all: "/tasks" },
        recent: { read: ready(rows(9, "recent")), all: "/projects/updates", empty: { message: "x" } },
      }),
    );
    expect(count(m, /data-stat-tile=/g)).toBe(4);
    expect(count(m, /data-card-tile=/g)).toBe(12);
    expect(count(region(m, "needs"), /<li/g)).toBe(5);
    expect(count(region(m, "recent"), /<li/g)).toBe(6);
    expect(region(m, "places")).toContain(">All spaces</a>");
    expect(region(m, "needs")).toContain('href="/tasks"');
    expect(region(m, "needs")).toContain(">See all</a>");
    expect(region(m, "recent")).toContain(">See all</a>");
  });

  it("a read at its limit shows no link, unless the read says it holds more", () => {
    const at = html(frame({ needs: { read: ready(rows(5, "need")), all: "/tasks" } }));
    expect(region(at, "needs")).not.toContain("See all");
    const more = html(frame({ needs: { read: ready(rows(5, "need"), true), all: "/tasks" } }));
    expect(region(more, "needs")).toContain(">See all</a>");
  });
});

describe("the frame draws no number that the reads did not send (§4.6.3 rule 1)", () => {
  it("each number in the markup is a number of the reads", () => {
    const p = frame({
      header: { app: "Projects", sentence: "7 active projects. 2 need attention.", job: { label: "New project", onClick: noop } },
      numbers: {
        read: ready([
          { key: "a", label: "Active projects", value: 7, href: "/projects?state=active" },
          { key: "b", label: "Overdue tasks", value: 1234, href: "/tasks?due=overdue" },
          { key: "c", label: "Done", value: "41%", href: "/projects" },
        ]),
        empty: { message: "x" },
      },
      places: { read: ready(places(20)), title: "Spaces", all: { label: "All spaces", href: "/projects" }, empty: { message: "x" } },
      needs: { read: ready(rows(9, "need")), all: "/tasks" },
      recent: { read: ready(rows(9, "recent")), all: "/projects/updates", empty: { message: "x" } },
    });
    const text = html(p)
      .replace(/<[^>]+>/g, " ")
      .replace(/&[a-z#0-9]+;/g, " ");
    // The words and values the reads sent. A link or a key is no number on the screen.
    const sent = JSON.stringify(p, (k, v) => (k === "href" || k === "key" || k === "all" ? undefined : v));
    const tokens = (t: string) => [...t.matchAll(/\d[\d,.]*/g)].map((m) => m[0].replace(/,/g, "").replace(/\.$/, ""));
    const sentTokens = new Set(tokens(sent));
    const drawn = tokens(text);
    expect(drawn.length).toBeGreaterThan(0);
    for (const n of drawn) expect(sentTokens.has(n), `the frame drew ${n}, which no read sent`).toBe(true);
  });

  it("a number tile draws its value at once, never a count from zero", () => {
    const m = html(frame({ numbers: { read: ready([{ key: "a", label: "Overdue", value: 37, href: "/tasks" }]), empty: { message: "x" } } }));
    expect(region(m, "numbers")).toContain(">37<");
    expect(region(m, "numbers")).toContain('href="/tasks"');
  });

  it("the frame's source sums and counts nothing", () => {
    for (const file of ["AppHomeFrame.tsx", "OpenOnControl.tsx"]) {
      const src = readFileSync(path.join(__dirname, file), "utf8");
      expect(src, file).not.toMatch(/\.reduce\(|Math\.round|\.length\s*\}|\{[^}]*\.length\s*\}/);
    }
  });
});

describe("each region has its own state, and fails alone (§4.6.3 rules 4 and 7)", () => {
  it("rows win over a read that runs again or fails again, so a return never blanks", () => {
    expect(regionView({ data: [1, 2], loading: true, error: null }, 4)).toEqual({ kind: "ready", shown: [1, 2], more: false });
    expect(regionView({ data: [1], loading: false, error: "x" }, 4).kind).toBe("ready");
    expect(regionView({ loading: true, error: null }, 4).kind).toBe("loading");
    expect(regionView({ loading: false, error: null }, 4).kind).toBe("loading");
    expect(regionView({ loading: false, error: "Down" }, 4)).toEqual({ kind: "error", message: "Down" });
    expect(regionView({ data: [], loading: false, error: null }, 4).kind).toBe("empty");
  });

  it("a loading region draws a skeleton and the others draw their rows", () => {
    const m = html(frame({ places: { read: LOADING, title: "Spaces", all: { label: "All spaces", href: "/projects" }, empty: { message: "x" } } }));
    expect(region(m, "places")).toContain('aria-busy="true"');
    expect(count(m, /data-stat-tile=/g)).toBe(3);
    expect(count(region(m, "needs"), /<li/g)).toBe(2);
  });

  it("a failed region says so, and the others still draw", () => {
    const m = html(frame({ numbers: { read: FAILED, empty: { message: "x" } } }));
    expect(region(m, "numbers")).toContain("data-home-error");
    expect(count(m, /data-home-error/g)).toBe(1);
    expect(count(m, /data-card-tile=/g)).toBe(2);
  });

  it("an empty region teaches, and an empty Needs me says All clear", () => {
    const m = html(
      frame({
        numbers: { read: ready([]), empty: { message: "No numbers yet.", hint: "Add a project to see its numbers." } },
        places: { read: ready([]), title: "Spaces", all: { label: "All spaces", href: "/projects" }, empty: { message: "No spaces yet." } },
        needs: { read: ready([]), all: "/tasks" },
        recent: { read: ready([]), all: "/projects/updates", empty: { message: "Nothing changed lately." } },
      }),
    );
    expect(region(m, "numbers")).toContain("No numbers yet.");
    expect(region(m, "numbers")).not.toContain("data-stat-tile");
    expect(region(m, "places")).toContain("No spaces yet.");
    expect(region(m, "needs")).toContain("All clear");
    // §4.6.2 names this region "Needs me". "Needs you" is the shell's bell.
    expect(region(m, "needs")).toContain(">Needs me<");
    expect(region(m, "recent")).toContain("Nothing changed lately.");
  });

  it("the header keeps the name and the job while its sentence loads or fails", () => {
    for (const header of [
      { app: "Projects", loading: true, job: { label: "New project", onClick: noop } },
      { app: "Projects", error: "Down", job: { label: "New project", onClick: noop } },
    ]) {
      const m = region(html(frame({ header })), "header");
      expect(m).toContain(">Projects dashboard</h2>");
      expect(m).toContain("New project");
    }
  });
});

describe("the layout (§4.6.2 and §4.6.3 rule 9)", () => {
  it("draws the regions in the spec order", () => {
    const m = html(frame());
    const at = ["header", ...REGION_ORDER].map((id) => m.indexOf(`data-home-region="${id}"`));
    expect(at.every((i) => i >= 0)).toBe(true);
    expect([...at].sort((a, b) => a - b)).toEqual(at);
  });

  it("the numbers scroll in one row on a phone, and the title is an h2 under the app bar", () => {
    const m = html(frame());
    expect(region(m, "numbers")).toMatch(/class="flex[^"]*overflow-x-auto/);
    // A tile takes less than half of a narrow row and never shrinks, so a
    // phone shows a part of the next tile, and the member sees the row scroll.
    const cells = region(m, "numbers").match(/class="[^"]*basis-\[(\d+)%\][^"]*"/g) ?? [];
    expect(cells.length).toBe(count(region(m, "numbers"), /data-stat-tile=/g));
    expect(cells.length).toBeGreaterThan(1);
    for (const c of cells) {
      expect(c).toContain("shrink-0");
      expect(Number(/basis-\[(\d+)%\]/.exec(c)?.[1])).toBeLessThan(50);
    }
    expect(count(m, /<h1/g)).toBe(0);
    expect(count(m, /<h2/g)).toBe(1);
  });

  it("each tile, row and link opens the page that owns it (§4.6.3 rule 3)", () => {
    const m = html(frame());
    expect(region(m, "numbers")).toContain('href="/projects/n0"');
    expect(region(m, "places")).toContain('href="/projects/s0"');
    expect(region(m, "needs")).toContain('href="/projects/need0"');
  });
});
