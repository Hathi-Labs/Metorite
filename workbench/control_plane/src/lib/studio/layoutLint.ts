/**
 * The layout lint of the frame (STU-CF-R3, task 5554). After the first paint, the frame runtime
 * measures a few shapes that a screen can get wrong while its code looks right, and it writes
 * each finding with `console.error`. The render check of a draft fails on a console error, so the
 * fault stops at the build and never reaches a member.
 *
 * The rules are pure functions over numbers (rects and computed paddings), so a test needs no
 * browser. `collectLayoutFindings` reads the DOM and calls them. Rules:
 *
 *  (a) the icon of a search field must not cover its text;
 *  (b) a button or tab must not cut its text with no title and no `truncate`;
 *  (c) the app sidebar must sit beside the page when the shell is wide enough;
 *  (d) one view must not draw a kit title twice (task 5761). A kit title is the name or the page label of an AppShell,
 *      or the title of a PageHeader. Two headings that come from data, or two "Total" headings, are no fault;
 *  (e) one view must not draw two search boxes (task 5761): the box of a FilterBar or a DataTable, or an input of the
 *      type search. The words of a plain field ("Find a customer by name") do not make it a search box.
 *
 * Fence: `layoutLint.test.ts`.
 */

/** The most lines that one run writes. */
export const LAYOUT_LINT_CAP = 5;

/** The container width, in rem, where the kit AppShell puts the sidebar beside the page (`kit/app.tsx`). */
export const APP_SHELL_BREAKPOINT_REM = 40;

/** The class that marks the row of the AppShell. The lint finds the shell by it. */
export const APP_SHELL_ROW_CLASS = `@[${APP_SHELL_BREAKPOINT_REM}rem]:flex-row`;

/** Rule (a). `iconRight` and `fieldLeft` are in px, and `paddingLeft` is the computed one of the field. */
export function iconCoversText(f: { label: string; fieldLeft: number; fieldWidth: number; paddingLeft: number; iconLeft: number; iconRight: number }): string | null {
  // An icon at the right of the field is out of this rule.
  const atLeft = (f.iconLeft + f.iconRight) / 2 < f.fieldLeft + f.fieldWidth / 2;
  if (!atLeft) return null;
  if (f.iconRight <= f.fieldLeft + f.paddingLeft + 1) return null;
  return `Layout: the icon covers the text of the field "${f.label}". Give the field room for the icon (the kit Input with icon does this).`;
}

/** Rule (b). */
export function clippedControlText(c: { name: string; scrollWidth: number; clientWidth: number; hasTitle: boolean; truncates: boolean }): string | null {
  if (c.scrollWidth <= c.clientWidth + 1 || c.hasTitle || c.truncates) return null;
  return `Layout: the text of the control "${c.name}" is cut. Give it room, or add truncate and a title.`;
}

/** Rule (c). `navBottom <= mainTop` means the sidebar sits above the page. */
export function sidebarStacked(s: { shellWidth: number; breakpointPx: number; navBottom: number; mainTop: number }): string | null {
  if (s.shellWidth < s.breakpointPx) return null;
  if (s.navBottom > s.mainTop) return null;
  return `Layout: the app sidebar is stacked above the page at ${Math.round(s.shellWidth)} px. A screen class overrides the kit layout.`;
}

/**
 * Rule (d). `texts` holds the visible headings and kit titles of ONE view, and `titles` the kit titles among them. Only
 * a kit title that shows twice is a fault. Case and spaces do not count.
 */
export function repeatedHeadings(texts: readonly string[], titles: readonly string[]): string[] {
  const own = new Set(titles.map((t) => t.replace(/\s+/g, " ").trim().toLowerCase()));
  const seen = new Map<string, { text: string; n: number }>();
  for (const raw of texts) {
    const text = raw.replace(/\s+/g, " ").trim();
    if (!text) continue;
    const key = text.toLowerCase();
    if (!own.has(key)) continue;
    const at = seen.get(key);
    if (at) at.n += 1;
    else seen.set(key, { text, n: 1 });
  }
  return [...seen.values()]
    .filter((h) => h.n > 1)
    .map((h) => `Layout: the heading "${h.text.slice(0, 60)}" shows ${h.n} times in one view. Show a title once: AppShell title is the app name, and the page label shows once.`);
}

/** Rule (e). The names of the visible search boxes of ONE view. */
export function twoSearchBoxes(names: readonly string[]): string | null {
  if (names.length < 2) return null;
  const list = names.slice(0, 3).map((n) => `"${n.slice(0, 30)}"`).join(", ");
  return `Layout: the view has ${names.length} search boxes (${list}). Keep one: the FilterBar search, with no filterable or searchPlaceholder on the DataTable.`;
}

function visible(el: Element): boolean {
  const r = el.getBoundingClientRect();
  return r.width > 0 && r.height > 0;
}

function nameOf(el: Element): string {
  const h = el as HTMLElement;
  return (el.getAttribute("aria-label") || el.getAttribute("placeholder") || h.innerText || el.textContent || el.tagName.toLowerCase()).trim().slice(0, 60);
}

/** Read the document, run the five rules, and return the findings (without the cap). */
export function collectLayoutFindings(doc: Document): string[] {
  const win = doc.defaultView;
  if (!win) return [];
  const out: string[] = [];

  for (const field of Array.from(doc.querySelectorAll("input, textarea"))) {
    if (!visible(field) || !field.parentElement) continue;
    const fr = field.getBoundingClientRect();
    const pad = parseFloat(win.getComputedStyle(field).paddingLeft) || 0;
    for (const svg of Array.from(field.parentElement.querySelectorAll("svg"))) {
      if (field.contains(svg) || !visible(svg)) continue;
      let abs = false;
      for (let n: Element | null = svg; n && n !== field.parentElement.parentElement; n = n.parentElement) {
        if (win.getComputedStyle(n).position === "absolute") abs = true;
        if (n === field.parentElement) break;
      }
      if (!abs) continue;
      const ir = svg.getBoundingClientRect();
      // An icon of a neighbour, above or below the field, covers no text of it.
      if (ir.bottom <= fr.top || ir.top >= fr.bottom) continue;
      const f = iconCoversText({ label: nameOf(field), fieldLeft: fr.left, fieldWidth: fr.width, paddingLeft: pad, iconLeft: ir.left, iconRight: ir.right });
      if (f) out.push(f);
    }
  }

  for (const c of Array.from(doc.querySelectorAll("button, [role=tab]"))) {
    if (!visible(c)) continue;
    const el = c as HTMLElement;
    const f = clippedControlText({
      name: nameOf(c),
      scrollWidth: el.scrollWidth,
      clientWidth: el.clientWidth,
      hasTitle: !!c.getAttribute("title"),
      truncates: /(^|\s)truncate(\s|$)/.test(c.className?.toString() ?? "") || !!c.querySelector(".truncate"),
    });
    if (f) out.push(f);
  }

  const words = (h: Element) => (h as HTMLElement).innerText || h.textContent || "";
  out.push(...repeatedHeadings(
    Array.from(doc.querySelectorAll("h1, h2, h3, h4, h5, h6, [role=heading], [data-cc-title]")).filter(visible).map(words),
    Array.from(doc.querySelectorAll("[data-cc-title]")).filter(visible).map(words),
  ));
  const searches = Array.from(doc.querySelectorAll("[data-cc-search], input[type=search], [role=searchbox]")).filter(visible);
  const two = twoSearchBoxes(searches.map(nameOf));
  if (two) out.push(two);

  const rem = parseFloat(win.getComputedStyle(doc.documentElement).fontSize) || 16;
  for (const shell of Array.from(doc.querySelectorAll("div")).filter((d) => d.classList.contains(APP_SHELL_ROW_CLASS))) {
    const nav = Array.from(shell.children).find((k) => k.tagName === "NAV");
    const main = shell.querySelector("main");
    if (!nav || !main || !visible(shell) || !visible(nav) || !visible(main)) continue;
    const f = sidebarStacked({
      shellWidth: shell.getBoundingClientRect().width,
      breakpointPx: APP_SHELL_BREAKPOINT_REM * rem,
      navBottom: nav.getBoundingClientRect().bottom,
      mainTop: main.getBoundingClientRect().top,
    });
    if (f) out.push(f);
  }
  return out;
}

let ran = false;

/** Run the lint once for the screen, and write each finding (at most {@link LAYOUT_LINT_CAP}) with `console.error`. */
export function runLayoutLint(doc: Document = document): void {
  if (ran) return;
  ran = true;
  try {
    for (const line of [...new Set(collectLayoutFindings(doc))].slice(0, LAYOUT_LINT_CAP)) console.error(line);
  } catch {
    /* the lint is best effort */
  }
}

/** For a test: let the lint run again. */
export function resetLayoutLint(): void {
  ran = false;
}
