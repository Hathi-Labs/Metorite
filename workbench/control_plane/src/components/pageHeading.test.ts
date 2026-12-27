/**
 * A heading comes from a component, not from whatever classes were to hand.
 *
 * Spec: `DESIGN_SYSTEM.md` · `AGENTS.md` rule 1 — every app is a projection of
 * one product, never a surface with its own look.
 *
 * **The product has three heading shapes, and this fence keeps each of them
 * in ONE place. They differ in CHROME, never in the title's size:**
 *
 * 1. The APP BAR — `AppTopBar`, the slim `h-10` title bar every app opens
 *    with (owner, 2026-10-10). It holds the app's name, and **that is the
 *    app's one `<h1>`.** The name is small there on purpose
 *    (`DESIGN_SYSTEM.md` §6a), so it does not take `HEADING_TITLE`.
 * 2. `PageHeader` — the DOCUMENT header. No rule under it, at the top of a
 *    page that flows. The People app. Its title is an `<h2>`.
 * 3. `SettingsHeader` — the PANE header. Carries the back link out of a pane
 *    you navigated into, inside the bordered bar. Settings. Its title is an
 *    `<h2>`.
 *
 * One `<h1>` per app: the bar's. Each page or pane under it is an `<h2>`.
 * `lib/shell/appBar.test.ts` holds every live pane to rendering the bar.
 *
 * Both components take their title from `headingScale.ts`, so shape 1 and
 * shape 2 are the same size. Tab from Workload to Organisation and only the
 * chrome changes.
 *
 * **What was measured, and when.** On 2026-09-21 the `<h1>` across People,
 * Projects and Settings came in eight spellings, and `PageHeader` closed the
 * People app. On 2026-09-22 Settings still hand-rolled shape 2 in seven
 * files with four spellings — and `settings/appearance/page.tsx` had gone
 * further and declared a LOCAL component called `PageHeader`, a different
 * component wearing the shared one's name. `SettingsHeader` closed those,
 * and a visual pass then found the two components still disagreed about the
 * title's size. `headingScale.ts` closed that.
 *
 * ## Why a RATCHET and not a ban
 *
 * Forty-four files still carry a raw `<h1>`, across apps nobody has swept.
 * CLAUDE.md §5 says not to refactor the tree to conform, so a hard ban would
 * be wrong and would simply be deleted by whoever hit it first.
 *
 * So: the two swept apps are held at ZERO, and the rest is a budget that may
 * fall and never rise. Sweep an app, lower the number, and it cannot come
 * back.
 */

import fs from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

const SRC = path.join(__dirname, "..");

/**
 * The count of files outside the swept apps that still write their own
 * `<h1>`. **Measured 2026-10-10, down from 39, when every live app moved its
 * title into `AppTopBar`. This may only ever go DOWN.**
 *
 * To lower it: convert a file's heading to `PageHeader` or `SettingsHeader`,
 * then set this to the new count. Never raise it — a new surface takes a
 * heading component, which is the whole point.
 */
const RAW_HEADING_BUDGET = 26;

/** The two heading components. Each holds one `<h2>`, under the app bar. */
const HEADING_COMPONENTS = ["PageHeader.tsx", "SettingsHeader.tsx"];

/**
 * The app bar. Since round 2 (2026-10-10) its desktop and phone bars draw ONE
 * spelling of the name, so the file holds exactly one `<h1>`.
 */
const APP_BAR = "AppTopBar.tsx";

function walk(dir: string, out: string[] = []): string[] {
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) walk(full, out);
    else if (entry.name.endsWith(".tsx")) out.push(full);
  }
  return out;
}

const RAW_H1 = /<h1[\s>]/;

/** Block and line comments, so prose about a heading is not a heading. */
function stripComments(source: string): string {
  return source.replace(/\/\*[\s\S]*?\*\//g, "").replace(/\/\/.*/g, "");
}

function filesWithARawHeading(): string[] {
  return walk(SRC)
    .filter((f) => ![...HEADING_COMPONENTS, APP_BAR].includes(path.basename(f)))
    .filter((f) => RAW_H1.test(fs.readFileSync(f, "utf8")))
    .map((f) => path.relative(SRC, f).split(path.sep).join("/"));
}

describe("the heading comes from a component", () => {
  it("finds the source at all", () => {
    // A walk that finds nothing makes every assertion below vacuous.
    expect(walk(SRC).length).toBeGreaterThan(100);
  });

  it("both heading components take the title scale from ONE constant", () => {
    // The residual cohesion gap the 2026-09-22 visual pass found: People's
    // title was `text-sm font-medium`, the same size as the tab label above
    // it, while Settings' was `text-base font-bold sm:text-lg`. One product,
    // two title sizes. `headingScale.ts` is now the only place either size
    // is written down.
    for (const name of HEADING_COMPONENTS) {
      const source = stripComments(
        fs.readFileSync(path.join(SRC, "components", name), "utf8"),
      );
      expect(source).toContain("HEADING_TITLE");
      expect(source).toContain("HEADING_SUBTITLE");
      // No component spells a text size of its own.
      expect(source).not.toMatch(/text-(xs|sm|base|lg|xl)/);
    }
  });

  it("both heading components exist, each holds one <h2>, and neither an <h1>", () => {
    for (const name of HEADING_COMPONENTS) {
      // Comments stripped FIRST: both docstrings say `<h1>` while explaining
      // themselves, and a fence that counts prose measures the wrong thing.
      // The same correction the migration no-op assertion needed.
      const source = stripComments(
        fs.readFileSync(path.join(SRC, "components", name), "utf8"),
      );
      // The app's one h1 is its title bar's (owner, 2026-10-10). A page
      // header under the bar is a second level, so a second h1 is the
      // defect this catches.
      expect(source.match(/<h2[\s>]/g) ?? []).toHaveLength(1);
      expect(source).not.toMatch(/<h1[\s>]/);
    }
  });

  it("Projects and My Tasks write no <h1> of their own: the app bar holds it", () => {
    // Swept 2026-09-24. Each view under the bar titles itself with an <h2>.
    // `FocusMode.tsx` is the one exception: a full-screen scene with its own
    // timer, drawn over the whole app, not a pane under the bar.
    const offenders = filesWithARawHeading()
      .filter((f) => f.startsWith("app/tasks") || f.startsWith("app/projects"))
      .filter((f) => f !== "app/tasks/components/FocusMode.tsx");
    expect(offenders).toEqual([]);
    const bar = stripComments(fs.readFileSync(path.join(SRC, "components", APP_BAR), "utf8"));
    expect(bar.match(/<h1[\s>]/g) ?? []).toHaveLength(1);
  });

  it.each(["app/tasks/page.tsx", "app/projects/page.tsx"])(
    "%s renders exactly one app bar, so one h1, in its phone AND its desktop layout",
    (rel) => {
      const src = stripComments(fs.readFileSync(path.join(SRC, rel), "utf8")).replace(/\r\n/g, "\n");
      // The phone layout is the `if (isMobile) { … }` block; the desktop
      // layout is everything after it. Both pages are shaped this way.
      const start = src.indexOf("  if (isMobile) {\n");
      expect(start, "the phone branch moved").toBeGreaterThan(-1);
      const end = src.indexOf("\n  }\n", start);
      expect(end).toBeGreaterThan(start);
      const phone = src.slice(start, end);
      const desktop = src.slice(end);
      expect(phone.match(/<AppTopBar\b/g) ?? []).toHaveLength(1);
      expect(phone).toMatch(/<AppTopBar\s+compact\b/);
      expect(desktop.match(/<AppTopBar\b/g) ?? []).toHaveLength(1);
      expect(desktop).not.toMatch(/<AppTopBar\s+compact\b/);
    },
  );

  it("the People app writes no heading of its own", () => {
    const offenders = filesWithARawHeading().filter((f) =>
      f.startsWith("app/people"),
    );
    expect(offenders).toEqual([]);
  });

  it("Settings writes no PANE heading of its own", () => {
    // The two that remain are the same access-denied card, inside a centred
    // `rounded-xl border` panel. That is a THIRD thing — an empty state, not
    // the header of a pane — and the two agree with each other. Named here so
    // the exception is a decision rather than a leftover.
    const DENIED_CARD = [
      "app/settings/members/[email]/page.tsx",
      "app/settings/organization/OrganizationAdmin.tsx",
    ];
    const offenders = filesWithARawHeading()
      .filter((f) => f.startsWith("app/settings"))
      .filter((f) => !DENIED_CARD.includes(f));
    expect(offenders).toEqual([]);
  });

  it("the two access-denied cards still agree with each other", () => {
    const spellings = new Set<string>();
    for (const f of [
      "app/settings/members/[email]/page.tsx",
      "app/settings/organization/OrganizationAdmin.tsx",
    ]) {
      const source = fs.readFileSync(path.join(SRC, f), "utf8");
      for (const m of source.matchAll(/<h1 className="([^"]*)"/g)) {
        spellings.add(m[1]);
      }
    }
    expect([...spellings]).toEqual(["text-base font-semibold text-foreground"]);
  });

  it("the rest of the tree does not grow a new hand-rolled heading", () => {
    const offenders = filesWithARawHeading();
    expect(
      offenders.length,
      `${offenders.length} files write their own <h1>; the budget is ` +
        `${RAW_HEADING_BUDGET} and it may only fall. If you swept one, lower ` +
        `RAW_HEADING_BUDGET. If you added one, use PageHeader or ` +
        `SettingsHeader instead.\n${offenders.join("\n")}`,
    ).toBeLessThanOrEqual(RAW_HEADING_BUDGET);
  });

  it("nobody declares a SECOND component called PageHeader", () => {
    // `settings/appearance/page.tsx` did, until 2026-09-22. A local component
    // with the shared one's name is invisible at the call site — you have to
    // read the imports to find out which one you are looking at.
    const offenders = walk(SRC)
      .filter((f) => path.basename(f) !== "PageHeader.tsx")
      .filter((f) => /function\s+PageHeader\s*\(/.test(fs.readFileSync(f, "utf8")))
      .map((f) => path.relative(SRC, f).split(path.sep).join("/"));
    expect(offenders).toEqual([]);
  });
});

describe("AppHeading writes the heading element, for the bar only", () => {
  // Task 6143. `AppTopBar.tsx` exports `AppHeading`, and the `<h1>` scan
  // above cannot see a file that uses it. So this list names each file that
  // may. It is empty since AROH-11a (task 6219): the Aroh Home is gone, and
  // every page takes a bar. A new page takes a bar or a heading component.
  const MAY_USE_APP_HEADING: string[] = [];
  // The chat over the page. It is no page file, so it has its own test below.
  const FULL_CHAT = "lib/shell/AssistantDock.tsx";
  const USES = /<AppHeading[\s>]/g;
  const code = (rel: string) => stripComments(fs.readFileSync(path.join(SRC, rel), "utf8"));
  function sourceFiles(dir: string, out: string[] = []): string[] {
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
      const full = path.join(dir, entry.name);
      if (entry.isDirectory()) sourceFiles(full, out);
      else if (/\.tsx?$/.test(entry.name) && !/\.test\.tsx?$/.test(entry.name)) out.push(full);
    }
    return out;
  }

  it("only the named page uses it outside the bar's own file", () => {
    // `.ts` files too: a re-export under another name from a `.ts` file
    // hides the name from every page that takes it. Test files only quote it.
    const users = sourceFiles(SRC)
      .filter((f) => path.basename(f) !== APP_BAR)
      .filter((f) => /\bAppHeading\b/.test(stripComments(fs.readFileSync(f, "utf8"))))
      .map((f) => path.relative(SRC, f).split(path.sep).join("/"));
    expect(users.filter((f) => f !== FULL_CHAT)).toEqual(MAY_USE_APP_HEADING);
  });

  it("the full view of the chat uses it once, only where the view covers the page (QA-1)", () => {
    const dock = code(FULL_CHAT);
    expect(dock.match(USES) ?? []).toHaveLength(1);
    expect(dock.match(/<ChatTitle\b/g) ?? []).toHaveLength(1);
    expect(dock).toMatch(/\{columnForm \? \(\s*<ChatTitle\b/);
    expect(dock).toContain('const columnForm = form === "full" && !phone;');
    // The page under it is inert, so its own heading is not in the page for a reader.
    expect(code("lib/shell/ChatBar.tsx")).toContain("inert={covered}");
  });

  it("the bar's file uses it once, for the name, and writes the element once, in AppHeading", () => {
    const bar = code(`components/${APP_BAR}`);
    expect(bar.match(USES) ?? []).toHaveLength(1);
    expect(bar).toMatch(/export function AppHeading\([^)]*\)[^{]*\{\s*return <h1 className=\{className\}>\{children\}<\/h1>;\s*\}/);
  });

  it.each(MAY_USE_APP_HEADING)("%s uses it once and draws no bar, so the page has one heading of level 1", (rel) => {
    const page = code(rel);
    expect(page.match(USES) ?? []).toHaveLength(1);
    expect(page).not.toMatch(/<AppTopBar\b/);
    // One export, the page itself. An exported part that wraps the heading
    // gives it to a file that this list does not name.
    expect(page.match(/^export\b.*$/gm) ?? []).toHaveLength(1);
    expect(page).toMatch(/^export default function \w+\(/m);
  });
});
