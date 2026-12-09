/**
 * The view walk of the end-of-build check (task 5761, STU-R4-FIX).
 *
 * The render check used to look at the first view only. A ViewSwitcher or a Tabs row hides the other views, so a
 * crash, a blank view or a layout fault in them reached the member. In the author check the frame now clicks each tab
 * in turn. For each view it waits for a paint, collects the console errors, tests for a blank view and runs the layout
 * lint. A page of an AppShell counts as a view too (`data-cc-view`). It writes each fault with `console.error` as `View "<name>": <text>`, so the check fails and names the view.
 *
 * `walkViews` holds the loop and talks to a `WalkDriver`, so a test needs no browser. `domDriver` is the driver of the
 * real frame. Only the frame of the author check walks (`cc.walk`). The frame of a member never does, because a walk
 * would move the member's own view.
 *
 * Fence: `viewWalk.test.ts`.
 */
import { collectLayoutFindings } from "@/lib/studio/layoutLint";
import { rootPainted } from "@/lib/studio/rootPainted";

/** The whole walk stops here. The views that are left are named in one error. */
export const WALK_CAP_MS = 10_000;

/** How long a view settles after the click, besides two animation frames. */
export const WALK_SETTLE_MS = 350;

/** The most views that one walk opens. A screen with more tabs than this is not a screen. */
export const WALK_MAX_VIEWS = 40;

export interface WalkTab {
  /** One id for the tab, for the walk. Two tablists may both hold "All", so the key holds the place of the list. */
  key: string;
  /** The words of the tab, for the report. */
  name: string;
  selected: boolean;
  disabled?: boolean;
  open(): void;
}

export interface WalkDriver {
  /** The tabs on screen now, in order. A view that opens new tabs shows them in the next call. */
  tabs(): WalkTab[];
  /** Wait for a paint after a click. */
  settle(): Promise<void>;
  /** The console errors since the last call. */
  takeErrors(): string[];
  /** What the open view shows: is it blank, and the findings of the layout lint. */
  inspect(): { blank: boolean; findings: string[] };
  /** Write one error line. */
  report(line: string): void;
  /** Tell the page that the walk is alive, so the quiet window of the check starts again. Called before each click. */
  beat?(): void;
}

/** The error lines for one view. Pure. `known` holds the findings that an earlier view reported already. */
export function viewLines(name: string, got: { errors: readonly string[]; blank: boolean; findings: readonly string[] }, known: Set<string>): string[] {
  const out: string[] = [];
  for (const e of got.errors) out.push(`View "${name}": ${e}`);
  if (got.blank) out.push(`View "${name}" drew nothing. Show a list, a table or an empty state in it.`);
  for (const f of got.findings) {
    if (known.has(f)) continue;
    known.add(f);
    out.push(`View "${name}": ${f}`);
  }
  return out;
}

/** The one line for views that the cap left unopened. Pure. */
export function skippedLine(names: readonly string[], capMs: number): string {
  const shown = names.slice(0, 8).join(", ") + (names.length > 8 ? `, and ${names.length - 8} more` : "");
  return `The view check stopped at its time cap (${Math.round(capMs / 1000)} s). Views not checked: ${shown}.`;
}

/**
 * Open each view once, and report. Returns the names that it opened. `now` is a clock in ms. The loop asks the driver
 * for the tabs again after each click, because a view can show tabs of its own.
 */
export async function walkViews(driver: WalkDriver, now: () => number, capMs: number = WALK_CAP_MS): Promise<string[]> {
  const start = now();
  const seen = new Set<string>();
  const opened: string[] = [];
  const known = new Set<string>(driver.inspect().findings);
  driver.takeErrors();
  for (;;) {
    const tabs = driver.tabs();
    for (const t of tabs) if (t.selected) seen.add(t.key);
    const todo = tabs.filter((t) => !seen.has(t.key) && !t.disabled);
    if (todo.length === 0) break;
    if (now() - start >= capMs || opened.length >= WALK_MAX_VIEWS) {
      driver.report(skippedLine(todo.map((t) => t.name), capMs));
      break;
    }
    const tab = todo[0];
    driver.beat?.();
    seen.add(tab.key);
    opened.push(tab.name);
    tab.open();
    await driver.settle();
    const got = driver.inspect();
    driver.beat?.();
    for (const line of viewLines(tab.name, { errors: driver.takeErrors(), blank: got.blank, findings: got.findings }, known)) driver.report(line);
  }
  return opened;
}

/** The text of a tab for a report. */
function tabName(el: Element): string {
  const text = ((el as HTMLElement).innerText || el.textContent || el.getAttribute("aria-label") || "").replace(/\s+/g, " ").trim();
  return text.slice(0, 40) || "(no name)";
}

/** The driver of the real frame. It holds the console errors of a view, and `report` writes through the saved console. */
export function domDriver(doc: Document, win: Window & typeof globalThis, beat?: () => void): WalkDriver {
  const original = win.console.error;
  const held: string[] = [];
  // The walk holds the console errors of a view, so each one carries its view name. It writes them again after the view.
  win.console.error = (...args: unknown[]) => {
    held.push(args.map((a) => (a instanceof Error ? a.message : String(a))).join(" "));
  };
  const wait = (ms: number) => new Promise<void>((r) => win.setTimeout(r, ms));
  const frame = () => new Promise<void>((r) => {
    let done = false;
    const go = () => { if (!done) { done = true; r(); } };
    win.requestAnimationFrame(go);
    win.setTimeout(go, 120);
  });
  return {
    tabs() {
      const out: WalkTab[] = [];
      const pages: WalkTab[] = [];
      // The pages of an AppShell. Each nav item carries `data-cc-view`, and a click only switches the page.
      let page = "";
      doc.querySelectorAll<HTMLElement>("[data-cc-view]").forEach((el) => {
        const name = (el.getAttribute("data-cc-view") ?? "").trim().slice(0, 40) || "(no name)";
        const selected = el.getAttribute("data-cc-selected") === "true";
        if (selected) page = name;
        pages.push({ key: `page:${name}`, name, selected, disabled: el.hasAttribute("disabled"), open: () => el.click() });
      });
      doc.querySelectorAll('[role="tablist"]').forEach((list, li) => {
        list.querySelectorAll<HTMLElement>('[role="tab"]').forEach((el, ti) => {
          const name = tabName(el);
          out.push({
            // The place of the list and the open page, so the same words on two pages are two views.
            key: `${page}|${li}:${ti}:${name}`,
            name: page ? `${page} / ${name}` : name,
            selected: el.getAttribute("aria-selected") === "true",
            disabled: el.hasAttribute("disabled") || el.getAttribute("aria-disabled") === "true",
            open: () => el.click(),
          });
        });
      });
      // The tabs of the open page go first, so the walk leaves a page only after its own views.
      return [...out, ...pages];
    },
    async settle() {
      await frame();
      await frame();
      await wait(WALK_SETTLE_MS);
    },
    beat,
    takeErrors() {
      return held.splice(0, held.length);
    },
    inspect() {
      const root = doc.getElementById("root");
      // The tab rows stay on screen in every view, so they do not count as a painted view.
      const copy = root ? (root.cloneNode(true) as HTMLElement) : null;
      copy?.querySelectorAll('[role="tablist"]').forEach((n) => n.remove());
      return { blank: !copy || !rootPainted(copy), findings: collectLayoutFindings(doc) };
    },
    report(line) {
      // The saved console of the frame. The SDK mirrors it to the page, so the check sees the line.
      original.call(win.console, line);
    },
  };
}

/** Run the walk in the frame, then give the console back. Never throws. */
export async function runViewWalk(beat?: () => void, doc: Document = document, win: Window & typeof globalThis = window): Promise<void> {
  const original = win.console.error;
  try {
    await walkViews(domDriver(doc, win, beat), () => Date.now());
  } catch (err) {
    original.call(win.console, `The view check failed: ${err instanceof Error ? err.message : String(err)}`);
  } finally {
    win.console.error = original;
  }
}
