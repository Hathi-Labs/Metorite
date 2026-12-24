/**
 * AROH-8 stage 8c (task 4947): the warm-earth Chat page. A source fence,
 * because jsdom has no cascade and the page needs a full app to render.
 *
 * 1. Each refresh mark in the page, in AgentChat and in MessageBubble sits in
 *    a `DESIGN_REFRESH ? { … } : {}` spread. With the flag off, no element
 *    carries one, so the markup stays as it was.
 * 2. Each 8c rule in globals.css starts with `html[data-refresh]` and one of
 *    the two page marks. So the Ask rail and the other users of AgentChat
 *    keep their look, also with the flag on.
 * 3. The 8c rules spell no colour and set no accent token. They read the
 *    `--rf-*` palette and the accent only.
 *
 * Mutation: drop a `DESIGN_REFRESH ?` gate, or a mark from a selector -> red.
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import { DESIGN_REFRESH } from "@/lib/designRefresh";

const read = (rel: string) => readFileSync(fileURLToPath(new URL(rel, import.meta.url)), "utf8");

/** The marks of 8c, and the file that sets each one. */
const MARKS: Record<string, string[]> = {
  "./page.tsx": [
    "data-design-refresh",
    "data-chat-sessions",
    "data-chat-agent-group",
    "data-chat-session-rows",
    "data-chat-session",
    "data-chat-empty",
    "data-chat-greeting",
  ],
  "../../components/AgentChat.tsx": ["data-chat-surface", "data-chat-empty", "data-chat-greeting"],
  "../../components/MessageBubble.tsx": ["data-chat-turn"],
};

const HEAD = "/* ── DESIGN REFRESH, stage 8c: the Chat page";

/** The 8c block of globals.css: from its head to the next refresh head, or the end. */
function chatBlock(): string {
  const css = read("../globals.css");
  const a = css.indexOf(HEAD);
  if (a === -1) throw new Error("no stage 8c block in globals.css");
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

describe("the Chat page refresh (AROH-8 stage 8c)", () => {
  it("is off in tests, so the classic markup is what renders", () => {
    expect(DESIGN_REFRESH).toBe(false);
  });

  it("sets each mark only through a DESIGN_REFRESH spread", () => {
    for (const [file, marks] of Object.entries(MARKS)) {
      const src = read(file);
      for (const mark of marks) {
        // A spread key (`"mark": `) and a JSX attribute (`mark=`) both count.
        const all = src.match(new RegExp(`(?<![\\w-])"?${mark}"?(?:=|: )`, "g"))?.length ?? 0;
        const gated = src.match(new RegExp(`DESIGN_REFRESH \\? \\{ "${mark}": `, "g"))?.length ?? 0;
        expect(all, `${file} ${mark}`).toBeGreaterThan(0);
        expect(gated, `${file} ${mark}`).toBe(all);
      }
    }
  });

  it("puts the page mark on the page root, as the value chat", () => {
    expect(read("./page.tsx")).toMatch(
      /<div className="relative flex h-full flex-col overflow-hidden" \{\.\.\.\(DESIGN_REFRESH \? \{ "data-design-refresh": "chat" \} : \{\}\)\}>/,
    );
  });

  it("hangs every rule on the flag and on a mark of the Chat page", () => {
    const sel = selectors(chatBlock());
    expect(sel.length).toBeGreaterThan(10);
    for (const s of sel) {
      expect(s, s).toMatch(/^html\[data-refresh\]/);
      expect(s, s).toMatch(/\[data-design-refresh="chat"\]|\[data-chat-sessions\]/);
    }
  });

  it("spells no colour and sets no accent token", () => {
    const body = chatBlock().replace(/\/\*[\s\S]*?\*\//g, "");
    expect(body).not.toMatch(/#[0-9a-f]{3,8}\b/i);
    expect(body).not.toMatch(/\b(rgba?|hsla?|oklch|oklab)\(/i);
    for (const t of ["--primary", "--ring", "--primary-foreground", "--sidebar-primary"]) {
      expect(body).not.toMatch(new RegExp(`${t}\\s*:`));
    }
  });
});
