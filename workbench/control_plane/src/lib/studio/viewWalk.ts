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
 * **Junk words (task 6605).** A view that shows "undefined", "NaN" or "[object Object]" fails too. Round 5 of the
 * Studio build eval: every view of two apps that Mira built read "No undefined yet.", the check passed them, and Mira
 * told the member "built and live". The first view counts, so a screen with no tabs is checked as well. The walk
 * writes one line for each word at its end, with every view that showed it, and the line names both causes: a wrong
 * prop or key, or the text of a sample row.
 *
 * **One opened record (task 6667).** A record panel draws only after a click, so a crash in it passed the check. Round
 * 5: purchase-requests passed, and in Live every open of a request ended on "The screen did not load". After the views,
 * the walk now opens one record of each kind that a view offers: a DataTable row with `onRowClick` and a board card
 * with `onItemClick`. The kit marks both with `data-cc-open`. The walk goes back to the view that showed it, clicks it,
 * opens each tab of the panel, collects the console errors and the junk words, and closes the panel with Escape. It runs
 * after the views, so a click that changes the screen hides no view.
 *
 * Fence: `viewWalk.test.ts`.
 */
import { collectLayoutFindings } from "@/lib/studio/layoutLint";
import { rootPainted } from "@/lib/studio/rootPainted";

/**
 * The whole walk stops here. The poll (3 s), the settle of the pair (3 s), the first paint, the walk and the quiet
 * window (2.5 s) must fit in the 20 s that `studio_check_screen` waits.
 */
export const WALK_CAP_MS = 8_000;

/** How long a view settles after the click, besides two animation frames. */
export const WALK_SETTLE_MS = 350;

/**
 * The parts of a screen that stay while the view changes: the sidebar and the bar of an AppShell, a PageHeader, a
 * FilterBar and the tab rows. Their words do not count as a painted view.
 */
export const VIEW_CHROME = '[data-cc-chrome], [role="tablist"]';

/** The most views that one walk opens. A screen with more tabs than this is not a screen. */
export const WALK_MAX_VIEWS = 40;

/** The most records that one walk opens: one of each kind, a row and a card (task 6667). */
export const WALK_MAX_RECORDS = 2;

/**
 * The time that the walk keeps for one opened record once a view offers one: the way back, the click, a tab of the
 * panel and the close. The views stop this much before the cap, so a big app still opens its record (task 6667).
 */
export const WALK_RECORD_RESERVE_MS = 2_500;

/** The most tabs of an opened panel that the walk opens, besides the first. */
export const WALK_MAX_PANEL_TABS = 3;

/** A part that opens a record on a click (task 6667). The kit marks it with `data-cc-open="<kind>"`. */
export interface WalkOpener {
  /** `row` for a DataTable row, `card` for a board card. The walk opens one of each kind. */
  kind: string;
  open(): void;
}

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
  /** What the open view shows: is it blank, the findings of the layout lint, and the junk words in its text. */
  inspect(): { blank: boolean; findings: string[]; junk: string[] };
  /** Write one error line. */
  report(line: string): void;
  /** Write a line that is no fault of the screen. It does not fail the check. */
  note?(line: string): void;
  /**
   * Tell the page that the walk is alive, so the quiet window of the check starts again. `n` grows with each call: the
   * SDK drops a message that repeats the one before it, so two beats must never read the same.
   */
  beat?(n: number): void;
  /** The parts of the open view that open a record, one of each kind (task 6667). Leave it out and no record opens. */
  openers?(): WalkOpener[];
  /** The tabs of the opened panel, after a click opened one. */
  panelTabs?(): WalkTab[];
  /** The junk words in the text of the opened panel. */
  panelJunk?(): string[];
  /** Close the opened panel. False when it stays open. */
  closePanel?(): Promise<boolean>;
}

/** The words that only a missing value prints. "NaN" and "undefined" as whole words, and "[object Object]". */
const JUNK = /\bundefined\b|\bNaN\b|\[object Object\]/g;

/** The junk words in a text, each once, in the order that they first show. Pure. */
export function junkWords(text: string): string[] {
  return Array.from(new Set(text.match(JUNK) ?? []));
}

/** The junk words of the visible text of a root. `innerText` skips a hidden panel, so it wins even when it is "". */
export function rootJunk(root: { innerText?: string; textContent?: string | null } | null): string[] {
  if (!root) return [];
  const text = typeof root.innerText === "string" ? root.innerText : (root.textContent ?? "");
  return junkWords(text);
}

/** The most view names that one junk line lists. The check cuts a line at 300 characters (CHECK_ERROR_CHARS). */
export const JUNK_VIEWS_SHOWN = 3;

/**
 * The most characters of one view name in a junk line. 48 keeps the name of an opened record whole, such as
 * "Leave balances / Table (opened row) / Activity" (review of PR 4954). The word and the causes come first, so a cut
 * of the line at 300 characters takes only names.
 */
export const JUNK_VIEW_CHARS = 48;

/** The characters that the names of one junk line may take: 300, less the file prefix, the word, the causes and the count. */
export const JUNK_NAMES_CHARS = 90;

/**
 * The line for one junk word and the views that show it. The word and both causes come first, and the list of views
 * last, cut to {@link JUNK_VIEWS_SHOWN} names inside {@link JUNK_NAMES_CHARS}: the check cuts a long line, and the cut
 * must never take the causes (review of PR 4865).
 */
export function junkLine(views: readonly string[], word: string): string {
  // At most JUNK_VIEWS_SHOWN names inside JUNK_NAMES_CHARS, and always the first.
  const names: string[] = [];
  let used = 0;
  for (const v of views) {
    const q = `"${v.slice(0, JUNK_VIEW_CHARS)}"`;
    const add = (names.length ? 2 : 0) + q.length;
    if (names.length >= JUNK_VIEWS_SHOWN || (names.length > 0 && used + add > JUNK_NAMES_CHARS)) break;
    names.push(q);
    used += add;
  }
  const shown = names.join(", ") + (views.length > names.length ? `, and ${views.length - names.length} more` : "");
  return `A view shows "${word}": a value is missing. Check the prop names of the kit parts and the field keys, `
    + `or change the sample row that holds it. ${views.length === 1 ? "View" : "Views"}: ${shown}.`;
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

/** The name of an opened record in a report: the view and the kind of the part. Pure. */
export function recordName(view: string, kind: string): string {
  return `${view} (opened ${kind === "card" ? "card" : "row"})`;
}

/** The note when a panel stays open. It is no fault of the screen, so the check does not fail on it. */
export const PANEL_STUCK_NOTE = "The view check could not close the panel that a click opened, so it opened no more records.";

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
  const first = driver.inspect();
  const known = new Set<string>(first.findings);
  // Each junk word and the views that show it, in the order of the walk. One line for each word at the end, which
  // names every view, so a repair of one view does not hide the next (review of PR 4865).
  const junk = new Map<string, string[]>();
  const note = (view: string, words: readonly string[]) => {
    for (const w of words) {
      const views = junk.get(w) ?? [];
      if (!views.includes(view)) views.push(view);
      junk.set(w, views);
    }
  };
  // The first view has no tab to open. Its name is the innermost selected tab, which holds its page, or the page.
  const selected = driver.tabs().filter((t) => t.selected);
  const tabs = selected.filter((t) => !t.key.startsWith("page:"));
  const firstName = tabs.length ? tabs[tabs.length - 1].name : selected.length ? selected[0].name : "the first view";
  note(firstName, first.junk);
  driver.takeErrors();
  let beats = 0;
  // Task 6667. The first view that offers each kind of record, and the keys of the tabs that were selected in it, pages
  // first. A key finds its tab again after the walk moved on: a node of a page that went away cannot take a click.
  const offers = new Map<string, { view: string; path: string[] }>();
  const offer = (view: string) => {
    const kinds = (driver.openers?.() ?? []).map((o) => o.kind).filter((k) => !offers.has(k));
    if (kinds.length === 0) return;
    const on = driver.tabs().filter((t) => t.selected).map((t) => t.key);
    const path = [...on.filter((k) => k.startsWith("page:")), ...on.filter((k) => !k.startsWith("page:"))];
    for (const k of kinds) offers.set(k, { view, path });
  };
  offer(firstName);
  for (;;) {
    const tabs = driver.tabs();
    for (const t of tabs) if (t.selected) seen.add(t.key);
    const todo = tabs.filter((t) => !seen.has(t.key) && !t.disabled);
    if (todo.length === 0) break;
    const viewCap = offers.size ? capMs - WALK_RECORD_RESERVE_MS : capMs;
    if (now() - start >= viewCap || opened.length >= WALK_MAX_VIEWS) {
      // Not an error: the author cannot repair a big app or a slow tab, so the cap must not fail a healthy screen.
      driver.note?.(skippedLine(todo.map((t) => t.name), capMs));
      break;
    }
    const tab = todo[0];
    driver.beat?.((beats += 1));
    seen.add(tab.key);
    opened.push(tab.name);
    tab.open();
    await driver.settle();
    const got = driver.inspect();
    driver.beat?.((beats += 1));
    for (const line of viewLines(tab.name, { errors: driver.takeErrors(), blank: got.blank, findings: got.findings }, known)) driver.report(line);
    note(tab.name, got.junk);
    offer(tab.name);
  }
  // Task 6667. One record of each kind, after the views: go back to the view, click the part, open each tab of the panel.
  let records = 0;
  for (const [kind, at] of offers) {
    if (records >= WALK_MAX_RECORDS) break;
    if (now() - start >= capMs) {
      driver.note?.(`The view check stopped at its time cap before it opened a ${kind === "card" ? "card" : "row"}.`);
      break;
    }
    records += 1;
    driver.beat?.((beats += 1));
    // A beat after each settle: the check stores its first quiet result after 2.5 s with no beat, and a record takes
    // up to 7 settles (review of PR 4954).
    const settled = async () => {
      await driver.settle();
      driver.beat?.((beats += 1));
    };
    for (const key of at.path) {
      const back = driver.tabs().find((x) => x.key === key);
      if (!back || back.selected) continue;
      back.open();
      await settled();
    }
    driver.takeErrors();
    const part = (driver.openers?.() ?? []).find((o) => o.kind === kind);
    if (!part) continue;
    const name = recordName(at.view, kind);
    // A slot of the panel logs on each render, so one fault repeats. Each text counts once for the record.
    const said = new Set<string>();
    const report = (where: string = name) => {
      for (const e of driver.takeErrors()) {
        if (said.has(e)) continue;
        said.add(e);
        driver.report(`View "${where}": ${e}`);
      }
    };
    part.open();
    await settled();
    report();
    note(name, driver.panelJunk?.() ?? []);
    const inner = (driver.panelTabs?.() ?? []).filter((t) => !t.selected && !t.disabled).slice(0, WALK_MAX_PANEL_TABS);
    for (const t of inner) {
      if (now() - start >= capMs) break;
      t.open();
      await settled();
      report(`${name} / ${t.name}`);
      note(`${name} / ${t.name}`, driver.panelJunk?.() ?? []);
    }
    const closed = driver.closePanel ? await driver.closePanel() : true;
    report();
    driver.beat?.((beats += 1));
    if (!closed) {
      driver.note?.(PANEL_STUCK_NOTE);
      break;
    }
  }
  for (const [word, views] of junk) driver.report(junkLine(views, word));
  return opened;
}

/** A field, or a drawing of this size, is a view with no words: a map, a chart on a canvas or an image. */
const DRAWN_MIN_PX = 80;

/** True when the open view shows nothing besides the parts that stay ({@link VIEW_CHROME}). */
export function viewBlank(root: HTMLElement | null): boolean {
  if (!root) return true;
  const copy = root.cloneNode(true) as HTMLElement;
  copy.querySelectorAll(VIEW_CHROME).forEach((n) => n.remove());
  if (rootPainted(copy)) return false;
  return !Array.from(root.querySelectorAll("input, textarea, select, canvas, img, svg, video")).some((el) => {
    if (el.closest(VIEW_CHROME)) return false;
    if (/^(input|textarea|select)$/i.test(el.tagName)) return true;
    const r = el.getBoundingClientRect();
    return r.width >= DRAWN_MIN_PX && r.height >= DRAWN_MIN_PX;
  });
}

/** The text of a tab for a report. */
function tabName(el: Element): string {
  const text = ((el as HTMLElement).innerText || el.textContent || el.getAttribute("aria-label") || "").replace(/\s+/g, " ").trim();
  return text.slice(0, 40) || "(no name)";
}

/** The driver of the real frame. It holds the console errors of a view, and `report` writes through the saved console. */
export function domDriver(doc: Document, win: Window & typeof globalThis, beat?: (n: number) => void): WalkDriver {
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
  const settle = async () => {
    await frame();
    await frame();
    await wait(WALK_SETTLE_MS);
  };
  // The open panel or dialog. A closing one keeps its node until its animation ends, so only `open` counts.
  const openPanel = (): HTMLElement | null =>
    doc.querySelector<HTMLElement>('[role="dialog"][data-state="open"], [role="dialog"]:not([data-state])');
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
        // The tabs of a panel are not views of the screen. The walk opens them with the record (task 6667).
        if (list.closest('[role="dialog"]')) return;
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
    settle,
    beat,
    takeErrors() {
      return held.splice(0, held.length);
    },
    inspect() {
      const root = doc.getElementById("root");
      return { blank: viewBlank(root), findings: collectLayoutFindings(doc), junk: rootJunk(root) };
    },
    openers() {
      const out: WalkOpener[] = [];
      const root = doc.getElementById("root");
      root?.querySelectorAll<HTMLElement>("[data-cc-open]").forEach((el) => {
        const kind = el.getAttribute("data-cc-open") || "row";
        if (out.some((o) => o.kind === kind) || el.closest('[hidden], [aria-hidden="true"]')) return;
        out.push({ kind, open: () => el.click() });
      });
      return out;
    },
    panelTabs() {
      const panel = openPanel();
      if (!panel) return [];
      return Array.from(panel.querySelectorAll<HTMLElement>('[role="tab"]')).map((el, i) => ({
        key: `panel:${i}:${tabName(el)}`,
        name: tabName(el),
        selected: el.getAttribute("aria-selected") === "true",
        disabled: el.hasAttribute("disabled") || el.getAttribute("aria-disabled") === "true",
        open: () => el.click(),
      }));
    },
    panelJunk() {
      return rootJunk(openPanel());
    },
    async closePanel() {
      if (!openPanel()) return true;
      const at = (doc.activeElement as HTMLElement | null) ?? doc.body;
      at.dispatchEvent(new win.KeyboardEvent("keydown", { key: "Escape", code: "Escape", bubbles: true, cancelable: true }));
      await settle();
      const still = openPanel();
      if (!still) return true;
      still.querySelector<HTMLElement>('button[aria-label="Close"]')?.click();
      await settle();
      return !openPanel();
    },
    note(line) {
      win.console.warn(line);
    },
    report(line) {
      // The saved console of the frame. The SDK mirrors it to the page, so the check sees the line.
      original.call(win.console, line);
    },
  };
}

/** Run the walk in the frame, then give the console back. Never throws. */
export async function runViewWalk(beat?: (n: number) => void, doc: Document = document, win: Window & typeof globalThis = window): Promise<void> {
  const original = win.console.error;
  try {
    await walkViews(domDriver(doc, win, beat), () => Date.now());
  } catch (err) {
    original.call(win.console, `The view check failed: ${err instanceof Error ? err.message : String(err)}`);
  } finally {
    win.console.error = original;
  }
}
