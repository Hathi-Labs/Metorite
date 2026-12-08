/**
 * AROH-8 stage 8c (task 4947): the warm-earth My Email page. A source fence,
 * because jsdom has no cascade and the page needs a full app.
 *
 * 1. Each refresh mark in the page, the list, the reading pane, the thread,
 *    the rail, the toolbar and the filters sits in a
 *    `DESIGN_REFRESH ? { … } : {}` spread. With the flag off, no element
 *    carries one, so the markup stays as it was.
 * 2. Each My Email rule in globals.css starts with `html[data-refresh]` and
 *    the My Email page mark. So the other apps keep their look, also with the
 *    flag on.
 * 3. The rules spell no colour and set no accent token. They read the
 *    `--rf-*` palette and the accent only.
 * 4. No rule reaches the mail body or the composer. The body is the HTML of
 *    the sender in a sandboxed iframe, and the iframe sets its own height.
 * 5. The block sits after the THEME-1f floor, so a size rule of equal
 *    specificity wins. Each size is 12 px or more at compact density (0.92).
 *
 * Mutation: drop a `DESIGN_REFRESH ?` gate, or the page mark from a selector -> red.
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import { DESIGN_REFRESH } from "@/lib/designRefresh";

const read = (rel: string) => readFileSync(fileURLToPath(new URL(rel, import.meta.url)), "utf8");

/** The gated sites of each mark, per file. A dropped site goes red. */
const SITES: Record<string, Record<string, number>> = {
  "./page.tsx": { "data-design-refresh": 1, "data-rf-mail-panes": 1, "data-rf-mail-pane": 2 },
  "./components/EmailList.tsx": {
    "data-rf-mail-list": 1,
    "data-rf-mail-row": 1,
    "data-rf-mail-open": 1,
    "data-rf-mail-sender": 1,
    "data-rf-mail-time": 1,
    "data-rf-mail-subject": 1,
    "data-rf-mail-snippet": 2,
  },
  "./components/EmailDetail.tsx": { "data-rf-mail-subject": 1, "data-rf-mail-from": 1, "data-rf-mail-time": 1 },
  "./components/ConversationView.tsx": {
    "data-rf-mail-message": 1,
    "data-rf-mail-sender": 1,
    "data-rf-mail-snippet": 1,
    "data-rf-mail-time": 1,
  },
  "./components/AccountSidebar.tsx": { "data-rf-mail-rail": 1 },
  "./components/EmailToolbar.tsx": { "data-rf-mail-toolbar": 2 },
  "./components/QuickFilters.tsx": { "data-rf-mail-filters": 1 },
};

const HEAD = "/* ── DESIGN REFRESH, stage 8c: the My Email page";

/** The My Email block of globals.css: from its head to the next refresh head, or the end. */
function emailBlock(): string {
  const css = read("../globals.css");
  const a = css.indexOf(HEAD);
  if (a === -1) throw new Error("no stage 8c My Email block in globals.css");
  const b = css.indexOf("/* ── DESIGN REFRESH", a + HEAD.length);
  return css.slice(a, b === -1 ? undefined : b);
}

/** Every selector of every rule in `css`, comments and at-rule heads taken out. */
function selectors(css: string): string[] {
  const out: string[] = [];
  const bare = css.replace(/\/\*[\s\S]*?\*\//g, "");
  for (const m of bare.matchAll(/([^{}]+)\{/g)) {
    const head = m[1].trim();
    if (!head || head.startsWith("@")) continue;
    for (const s of head.split(",")) out.push(s.trim());
  }
  return out;
}

const gatedCount = (src: string, mark: string) =>
  src.match(new RegExp(`DESIGN_REFRESH \\? \\{ "${mark}": `, "g"))?.length ?? 0;

describe("the My Email page refresh (AROH-8 stage 8c)", () => {
  it("is off in tests, so the classic markup is what renders", () => {
    expect(DESIGN_REFRESH).toBe(false);
  });

  it("sets each mark only through a DESIGN_REFRESH spread", () => {
    for (const [file, marks] of Object.entries(SITES)) {
      const src = read(file);
      for (const mark of Object.keys(marks)) {
        // A spread key (`"mark": `) and a JSX attribute (`mark=`) both count.
        const all = src.match(new RegExp(`(?<![\\w-])"?${mark}"?(?:=|: )`, "g"))?.length ?? 0;
        expect(all, `${file} ${mark}`).toBeGreaterThan(0);
        expect(gatedCount(src, mark), `${file} ${mark}`).toBe(all);
      }
    }
  });

  it("sets each mark at every site", () => {
    for (const [file, marks] of Object.entries(SITES)) {
      const src = read(file);
      for (const [mark, n] of Object.entries(marks)) {
        expect(gatedCount(src, mark), `${file} ${mark}`).toBe(n);
      }
    }
  });

  it("puts the page mark on the one page root, as the value email", () => {
    const roots = read("./page.tsx").match(
      /<div className="flex h-full w-full flex-col bg-background overflow-clip select-none" \{\.\.\.\(DESIGN_REFRESH \? \{ "data-design-refresh": "email" \} : \{\}\)\}>/g,
    );
    expect(roots?.length).toBe(1);
  });

  it("hangs every rule on the flag and on the My Email page mark", () => {
    const sel = selectors(emailBlock());
    expect(sel.length).toBeGreaterThan(20);
    for (const s of sel) {
      expect(s, s).toMatch(/^html\[data-refresh\]/);
      // The rail opens outside the page on a phone, so its head rule uses the rail mark (task 5618).
      expect(s, s).toMatch(/\[data-design-refresh="email"\]|^html\[data-refresh\] \[data-rf-mail-rail\] \.tracking-widest/);
    }
  });

  it("spells no colour and sets no accent token", () => {
    const body = emailBlock().replace(/\/\*[\s\S]*?\*\//g, "");
    expect(body).not.toMatch(/#[0-9a-f]{3,8}\b/i);
    expect(body).not.toMatch(/\b(rgba?|hsla?|oklch|oklab)\(/i);
    for (const t of ["--primary", "--ring", "--primary-foreground", "--sidebar-primary"]) {
      expect(body).not.toMatch(new RegExp(`${t}\\s*:`));
    }
  });

  it("reaches neither the mail body nor the composer", () => {
    // The body is the sender's HTML in an iframe that sets its own height.
    for (const s of selectors(emailBlock())) {
      expect(s, s).not.toMatch(/iframe|data-email-body|data-email-composer|data-rf-mail-body/);
    }
  });

  it("sits after the THEME-1f floor, so its sizes win over the floor", () => {
    const css = read("../globals.css");
    const floor = css.indexOf("font-size: max(12px, var(--text-caption))");
    expect(floor).toBeGreaterThan(-1);
    expect(css.indexOf(HEAD)).toBeGreaterThan(floor);
  });

  it("keeps each size at 12 px or more at compact density", () => {
    const body = emailBlock().replace(/\/\*[\s\S]*?\*\//g, "");
    const sizes = [...body.matchAll(/font-size:\s*([^;]+);/g)].map((m) => m[1].trim());
    expect(sizes.length).toBeGreaterThan(5);
    for (const v of sizes) {
      if (v.startsWith("max(12px,")) continue;
      const rem = v.match(/^([\d.]+)rem$/);
      expect(rem, v).not.toBeNull();
      expect(Number(rem![1]) * 16 * 0.92, v).toBeGreaterThanOrEqual(12);
    }
  });

  it("floors the small texts that task 5618 measured", () => {
    // A dropped rule goes red. Each one drew under 12 px at compact density.
    const css = emailBlock();
    expect(css).toContain(`.tracking-widest.text-\\[10px\\] {\n  font-size: max(12px, 0.75rem);`);
  });
});
