/**
 * `/` in an Aroh build is the Aroh Home (AROH-10e, task 6049, `aroh_look.md`
 * §8.2). In a Metorite build it is what it was.
 *
 * The runner is `environment: "node"`, so the page renders to a string, as
 * `myDayPage.test.ts` does. The reads have not answered, so each card shows
 * its skeleton, and the tests assert the frame and the order.
 *
 * Mutation: make `Home` return `<ArohHome />` always, and "a Metorite build"
 * fails. Take the brand branch out of `app/page.tsx`, and the Aroh tests
 * fail. Draw the Admin section, and "holds no Admin section" fails.
 */
import { readFileSync } from "node:fs";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import { NO_ACCESS } from "@/lib/access";
import { NAV_SECTIONS } from "@/lib/nav";

const EVERY_FEATURE = [...new Set(NAV_SECTIONS.flatMap((s) => s.items.map((p) => p.feature ?? "")).filter(Boolean))];

const access = { features: EVERY_FEATURE as string[], is_admin: true, loading: false };
const session = { name: "Asha Rao" as string | null, status: "authenticated" as "authenticated" | "loading" };

/**
 * The word of the reference pictures, which is not the name of this product.
 * Built from parts, so this file does not hold it either.
 */
const WRONG_WORD = new RegExp(["de", "vin"].join(""), "i");

vi.mock("@/components/AccessProvider", () => ({
  useAccess: () => ({
    access: { ...NO_ACCESS, authenticated: true, features: access.features, is_admin: access.is_admin },
    loading: access.loading,
    stale: false,
    refresh: async () => {},
  }),
}));

vi.mock("next-auth/react", () => ({
  useSession: () => ({
    data: session.status === "loading" ? undefined : { user: { name: session.name, email: "asha@example.com" } },
    status: session.status,
  }),
}));

async function renderHome(brand: string | undefined): Promise<string> {
  vi.resetModules();
  vi.stubEnv("NEXT_PUBLIC_BRAND", brand ?? "");
  const { default: Home } = await import("@/app/page");
  return renderToStaticMarkup(createElement(Home));
}

const read = (rel: string) => readFileSync(new URL(rel, import.meta.url), "utf8");

// The page's import graph is large (`myDayPage.test.ts` has the numbers).
vi.setConfig({ testTimeout: 30_000 });

beforeAll(async () => {
  await import("@/app/page");
}, 60_000);

afterEach(() => {
  vi.unstubAllEnvs();
  access.features = EVERY_FEATURE;
  access.is_admin = true;
  access.loading = false;
  session.name = "Asha Rao";
  session.status = "authenticated";
});

describe("/ in an Aroh build", () => {
  it("draws the banner: Welcome back, the first name, the line and one h1", async () => {
    const html = await renderHome("aroh");
    expect(html).toContain('data-testid="aroh-home"');
    // One space parts the two lines, so a screen reader says two words.
    expect(html).toMatch(/<h1 class="ah-banner-title"><span class="ah-banner-hello">Welcome back,<\/span> <span class="ah-banner-name">Asha<\/span><\/h1>/);
    expect(html).toContain("Your personal apps, your team&#x27;s work, and the agents doing it.");
    expect(html).toContain('class="ah-banner-rule"');
    expect(html.match(/<h1[\s>]/g)?.length).toBe(1);
    // The waves are the picture of the one banner class of the look (AROH-10b).
    expect(html).toMatch(/<section class="ah-banner aroh-banner" data-testid="aroh-banner">/);
  });

  it("says Welcome back with no comma when the session has no name", async () => {
    session.name = null;
    const html = await renderHome("aroh");
    expect(html).toContain('<span class="ah-banner-hello">Welcome back</span></h1>');
  });

  it("keeps the line of the name while the session loads, so the banner does not grow", async () => {
    session.status = "loading";
    const html = await renderHome("aroh");
    // The same two lines as the loaded banner: the comma, and an empty name line.
    expect(html).toContain('<span class="ah-banner-hello">Welcome back,</span>');
    expect(html).toMatch(/<span class="ah-banner-name" aria-hidden="true" data-pending="">\u00a0<\/span><\/h1>/);
  });

  it("nests the outline: one h1, a section title of level 2, a card title of level 3", async () => {
    const html = await renderHome("aroh");
    expect(html).toMatch(/<h2 id="ah-needs-title" class="ah-section-title">Needs you<\/h2>/);
    for (const id of ["home-card-needs-you", "home-card-today", "home-card-aroh-agents"]) {
      expect(html, id).toMatch(new RegExp(`<h3 id="${id}" tabindex="-1" data-leave-focus=""`));
    }
    // Two landmarks, each a section with a real heading of level 2 (decision
    // 23): Needs you, and Your apps. No card title is a level 2.
    expect(html).toMatch(/<section class="ah-section" aria-labelledby="ah-needs-title"/);
    expect(html).toMatch(
      /<section class="ah-apps" aria-labelledby="ah-apps-title" data-testid="aroh-apps"><h2 id="ah-apps-title" class="sr-only">Your apps<\/h2>/,
    );
    expect(html.match(/<h2[\s>]/g)?.length).toBe(2);
    // The three groups of the launcher sit inside Your apps, each a named
    // group with a title of level 3. They are not three more landmarks.
    const apps = html.slice(html.indexOf('data-testid="aroh-apps"'), html.indexOf("</section>", html.indexOf('data-testid="aroh-apps"')));
    for (const id of ["personal", "apps", "ai-studio"]) {
      expect(apps, id).toMatch(
        new RegExp(`<div class="ah-section" role="group" aria-labelledby="ah-launch-${id}" data-launcher="${id}">`),
      );
      expect(apps, id).toMatch(new RegExp(`<h3 id="ah-launch-${id}" class="ah-section-title">`));
    }
    // Every aria-labelledby names an id that the page holds.
    for (const [, id] of html.matchAll(/aria-labelledby="([^"]+)"/g)) {
      expect(html, id).toContain(`id="${id}"`);
    }
    // The page adds these two landmarks and no other. The banner has no
    // name, so it is none. A shared card is a named section of its own, as on
    // My Day, and each one sits inside Needs you.
    expect(html.match(/<section class="ah-[^>]*aria-labelledby/g)?.length).toBe(2);
    expect(html.match(/<section[^>]*aria-labelledby/g)?.length).toBe(5);
  });

  it("keeps Your apps as a landmark for a member with no grant", async () => {
    access.features = [];
    access.is_admin = false;
    const html = await renderHome("aroh");
    expect(html).not.toContain('data-testid="aroh-needs"');
    expect(html).toContain('<h2 id="ah-apps-title" class="sr-only">Your apps</h2>');
    // The group stays inside the landmark in this state too.
    const from = html.indexOf('data-testid="aroh-apps"');
    const group = html.indexOf('data-launcher="personal"');
    expect(group).toBeGreaterThan(from);
    expect(html.indexOf("</section>", from)).toBeGreaterThan(group);
  });

  it("parts the name from the note in the accessible name of an app card", async () => {
    const html = await renderHome("aroh");
    expect(html).toMatch(/<span class="ah-app-title">Calendar<\/span> <span class="ah-app-note">/);
  });

  it("shows a skeleton and no card while access loads", async () => {
    access.loading = true;
    const html = await renderHome("aroh");
    expect(html).toContain('data-testid="aroh-banner"');
    expect(html).not.toContain('data-testid="aroh-needs"');
    expect(html).not.toContain("data-launcher=");
    expect(html).not.toContain("Nothing is enabled");
  });

  it("explains itself to a member with no grant, and draws no work section that can only be empty", async () => {
    access.features = [];
    access.is_admin = false;
    const html = await renderHome("aroh");
    expect(html).toContain("Nothing is enabled for your account yet");
    expect(html).toContain('href="/people/access"');
    expect(html).not.toContain('data-testid="aroh-needs"');
    expect(html).not.toContain('data-testid="aroh-agents"');
    // My Profile is open to every member, so its card stays, under the explanation.
    expect(html).toContain('data-app-card="/people/me"');
    expect(html.indexOf("Nothing is enabled")).toBeLessThan(html.indexOf('data-app-card="/people/me"'));
  });

  it("keeps the needs card for a member with no Approvals grant, and gives no door to Chat without Chat", async () => {
    access.features = ["projects"];
    access.is_admin = false;
    const html = await renderHome("aroh");
    expect(html).toContain('data-testid="needs-you"');
    // The agent card stays: a Projects agent run is the member's too. It has no link to Chat.
    expect(html).toContain('data-testid="aroh-agents"');
    expect(html).not.toContain("Open Chat");
  });

  it("puts Needs you first, then Personal Center, Apps and AI Studio", async () => {
    const html = await renderHome("aroh");
    const at = (mark: string) => {
      const i = html.indexOf(mark);
      expect(i, mark).toBeGreaterThan(-1);
      return i;
    };
    const order = [
      at('data-testid="aroh-banner"'),
      at('data-testid="aroh-needs"'),
      at('data-launcher="personal"'),
      at('data-launcher="apps"'),
      at('data-launcher="ai-studio"'),
    ];
    expect(order).toEqual([...order].sort((a, b) => a - b));
    // The work cards: what waits, today, and the agents.
    expect(html).toContain('data-testid="needs-you"');
    expect(html).toContain('data-testid="today"');
    expect(html).toContain('data-testid="aroh-agents"');
  });

  it("holds no Admin section, for an org admin too (decision 4)", async () => {
    const html = await renderHome("aroh");
    expect(html).not.toContain('data-launcher="admin"');
    for (const pane of NAV_SECTIONS.find((s) => s.id === "admin")!.items) {
      expect(html, pane.label).not.toContain(`data-app-card="${pane.href}"`);
    }
  });

  it("draws one card for each app the member holds, and none for the rest", async () => {
    access.features = ["email"];
    access.is_admin = false;
    const html = await renderHome("aroh");
    expect(html).toContain('data-app-card="/email"');
    expect(html).not.toContain('data-app-card="/projects"');
    // No lens, so no Today card. The mail source keeps the needs card.
    expect(html).not.toContain('data-testid="today"');
    expect(html).toContain('data-testid="needs-you"');
  });

  it("never says the word of the reference pictures", async () => {
    const html = await renderHome("aroh");
    expect(html).not.toMatch(WRONG_WORD);
    for (const rel of ["./ArohHome.tsx", "./arohHome.ts", "./arohHome.test.ts", "./arohHomePage.test.ts", "./useMinute.ts"]) {
      expect(read(rel), rel).not.toMatch(WRONG_WORD);
    }
  });
});

describe("/ in a Metorite build", () => {
  it.each([undefined, "", "metorite", "dewin"])("is not the Aroh Home with BRAND=%j", async (raw) => {
    const html = await renderHome(raw);
    expect(html).not.toContain("ah-home");
    expect(html).not.toContain("ah-banner");
    expect(html).toContain("Welcome back");
    // The grid of the Metorite page still lists Admin for an org admin.
    expect(html).toContain("Organisation");
  });
});

describe("the seams of the Aroh Home", () => {
  const page = read("../../app/page.tsx");
  const home = read("./ArohHome.tsx");
  const css = read("../../app/globals.css");
  const start = css.indexOf("THE AROH HOME (AROH-10e");
  const end = css.indexOf("/* The capture box keeps its field and buttons.");
  const section = css.slice(start, end);

  it("reads the brand once, from the one helper", () => {
    expect(page).toContain('import { arohLook } from "@/lib/brand";');
    expect(page).toContain("const AROH_HOME = arohLook();");
    // No second check of the brand: the page compares no brand key itself.
    expect(page).not.toMatch(/\.key\s*===|NEXT_PUBLIC_BRAND/);
    // The Home itself makes no second brand check: it imports no brand helper.
    expect(home).not.toMatch(/NEXT_PUBLIC_BRAND|from "@\/lib\/brand/);
  });

  it("adds no fetch and no store: every read is a shared hook", () => {
    expect(home).not.toMatch(/\bfetch\(|localStorage|sessionStorage/);
    for (const hook of ["useNeedsYou", "useTodayItems", "useActivityRows", "visibleSections"]) {
      expect(home, hook).toContain(hook);
    }
  });

  it("holds layout only in its CSS section: the look is the classes of the brand layer", () => {
    expect(start).toBeGreaterThan(-1);
    expect(end).toBeGreaterThan(start);
    const rules = section.replace(/\/\*[\s\S]*?\*\//g, "");
    // No colour, and no mix of one: a paint is a token, whole.
    expect(rules.match(/#[0-9a-f]{3,8}\b|\b(?:rgba?|hsla?|oklch|oklab|color-mix)\(/gi)).toBeNull();
    // No gradient, no shadow and no mask: AROH-10b owns each of them.
    // One shadow line is legal, in one rule: the shared card reads the shadow
    // TOKEN of the look again, because a utility on it wins over `aroh-card`.
    const noTokenShadow = rules.replace(
      /(\.ah-home \[data-home-card\] \{[^}]*?)box-shadow: var\(--aroh-shadow-card\);/,
      "$1",
    );
    expect(noTokenShadow).not.toBe(rules);
    expect(noTokenShadow).not.toMatch(/gradient\(|box-shadow|(?<![\w-])mask/);
    // No motion of its own: the drift, the lift and the fade are classes of the layer.
    expect(rules).not.toMatch(/@keyframes|(?<![\w-])(?:animation|transition)\s*:/);
    // No brand selector, and no class of the layer defined a second time.
    expect(rules).not.toMatch(/data-brand|\.aroh-/);
  });

  it("draws the look with the classes of the brand layer, and each one exists there", () => {
    const layer = css.slice(css.indexOf("BRAND-LAYER-START"), css.indexOf("BRAND-LAYER-END"));
    const used = ["aroh-banner", "aroh-card", "aroh-card-glow", "aroh-card-wave", "aroh-icon-tile", "aroh-lift", "aroh-page-in"];
    for (const name of used) {
      expect(home, name).toMatch(new RegExp(`(?<![\\w-])${name}(?![\\w-])`));
      // Each rule of the layer names the brand (`brandLayer.test.ts`, 2b).
      expect(layer, name).toMatch(new RegExp(` \\.${name}(?![\\w-])`));
    }
    // The one token that the section reads from the layer exists there too.
    expect(section).toContain("var(--aroh-tile)");
    expect(layer).toMatch(/--aroh-tile:/);
    // A glyph in a tile reads the glyph token of the tile (decision 20).
    // The whole tile rule, so a move of the two lines to another rule fails here.
    expect(section).toMatch(
      /\.ah-home \[data-activity-row\] > span:first-child,\s*\.ah-home \[data-needs-list\] li a > span\.bg-secondary \{\s*background-color: var\(--aroh-tile\);\s*color: var\(--aroh-tile-ink\);\s*\}/,
    );
    expect(layer).toMatch(/--aroh-tile-ink:/);
  });

  it("reaches into a shared card only where the shared markup still has the mark", () => {
    const strip = (text: string) => text.replace(/\/\*[\s\S]*?\*\//g, "");
    const rules = strip(section);
    const needsCard = read("./NeedsYouCard.tsx");
    const activity = read("./ActivityControl.tsx");
    const homeCard = read("./HomeCard.tsx");
    // Each selector of the section that names shared markup, with the source that must still hold it.
    const reach: Array<[selector: string, source: string, marks: string[]]> = [
      [".ah-home [data-needs-list] li a > span.bg-secondary", needsCard, ['data-needs-list=""', '"bg-secondary text-muted-foreground"']],
      [".ah-home [data-activity-row] > span:first-child", activity, ["data-activity-row={row.state}", "rounded-lg bg-secondary text-muted-foreground"]],
      [".ah-home [data-home-card] > header > svg", homeCard, ['data-home-card=""', "<header className=", "{icon ? <Icon name={icon}"]],
      [".ah-home [data-home-card] > header :is(h2, h3)", homeCard, ["<h2 id={headingId} tabIndex={-1} className={headingClass}>", '<h3 id={headingId} tabIndex={-1} data-leave-focus="" className={headingClass}>']],
    ];
    for (const [selector, source, marks] of reach) {
      expect(rules, selector).toContain(selector);
      for (const mark of marks) expect(source, `${selector} needs ${mark}`).toContain(mark);
    }
    // No other attribute selector reaches out of the page: a new one needs a row above.
    const attrs = [...new Set(rules.match(/\[data-[a-z-]+/g) ?? [])].sort();
    expect(attrs).toEqual(["[data-activity-row", "[data-home-card", "[data-needs-list", "[data-solo"]);
  });

  it("does not tell a member with only an Admin app that nothing is enabled", async () => {
    access.features = ["approvals"];
    access.is_admin = false;
    const html = await renderHome("aroh");
    expect(html).not.toContain("Nothing is enabled");
    // Home holds no Admin card. The sidebar is the door to Approvals.
    expect(html).not.toContain('data-app-card="/approvals"');
    expect(html).toContain('data-testid="aroh-agents"');
  });

  it("gives the three work cards the card surface, not the raised one, so all cards are one tone", () => {
    // The section is unlayered: every brace before it is closed, so it stands in
    // no `@layer` and no at-rule. A layered rule would lose to `glass-raised`.
    const before = css.slice(0, start).replace(/\/\*[\s\S]*?\*\//g, "").replace(/"[^"\n]*"|'[^'\n]*'/g, "");
    expect(before.split("{").length).toBe(before.split("}").length);
    const rules = section.replace(/\/\*[\s\S]*?\*\//g, "");
    expect(rules).toMatch(/\.ah-home \{[^}]*--ah-surface: var\(--card\);/);
    // The shared card holds utilities of the glass look, and a utility wins
    // over a class of the `components` layer. The rule sets each value again.
    const card = /\.ah-home \[data-home-card\] \{([^}]*)\}/.exec(rules)?.[1] ?? "";
    for (const line of [
      "--card: var(--ah-surface);",
      "border-color: var(--border);",
      "border-radius: var(--aroh-radius-card);",
      "background-color: var(--ah-surface);",
      "box-shadow: var(--aroh-shadow-card);",
    ]) {
      expect(card, line).toContain(line);
    }
    // The rule repeats the values of `aroh-card`. When AROH-10b changes that
    // class, this fails: then change the rule above to match it.
    const look = / \.aroh-card \{([^}]*)\}/.exec(css.replace(/\/\*[\s\S]*?\*\//g, ""))?.[1] ?? "";
    for (const line of [
      "border: 1px solid var(--border);",
      "border-radius: var(--aroh-radius-card);",
      "background-color: var(--card);",
      "box-shadow: var(--aroh-shadow-card);",
    ]) {
      expect(look, line).toContain(line);
    }
    expect(look.match(/[\w-]+\s*:/g)?.length).toBe(4);
  });

  it("gives a shared card its level 2 title by default, so a Metorite page keeps its markup", () => {
    const homeCard = read("./HomeCard.tsx");
    expect(homeCard).toContain("headingLevel = 2,");
    // A level 3 title is still where focus lands when the last row of a card leaves.
    expect(homeCard).toContain('card.querySelector<HTMLElement>("h2, [data-leave-focus]")');
    expect(read("../../app/calendar/components/TodayCard.tsx")).toContain("headingLevel={headingLevel}");
  });

  it("rests for a member who asked for less motion: the layer holds each motion behind no-preference", async () => {
    const layer = css.slice(css.indexOf("BRAND-LAYER-START"), css.indexOf("BRAND-LAYER-END"));
    const calm = layer.slice(layer.indexOf("@media (prefers-reduced-motion: no-preference)"));
    for (const rule of [".aroh-banner::before", ".aroh-lift", ".aroh-page-in"]) expect(calm, rule).toContain(rule);
    // The Home draws no inline motion and no SVG animation.
    const html = await renderHome("aroh");
    expect(html).not.toMatch(/<animate|style="[^"]*(?:animation|transition)/);
  });
});
