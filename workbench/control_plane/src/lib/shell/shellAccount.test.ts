/**
 * The account at the sidebar's foot, with one menu for the accounts, the
 * member's pages and the settings (owner, 2026-10-14).
 *
 * The owner moved the account back from the bar's top right to the bottom
 * left, folded the Metorite menu into it, and removed the Metorite logo. Our
 * comet and the word "Metorite" then came back as the menu's last row, a
 * quiet signature (owner, 2026-10-14). These checks fail on the wrong builds
 * that look right:
 *   1. An account control came back to the bar.
 *   2. Our comet came back to the bar, to the sidebar or to the foot's
 *      trigger, or the menu's signature is a control, is not last, or shows
 *      twice.
 *   3. The foot lost its name, its tip, its avatar or its quiet email.
 *   4. The menu lost the current account's mark, the switch list, "Add
 *      another account", You, Settings, or the sign-out that fits the count.
 *   5. Sign-out failed open, or the cover moved inside the menu.
 *   6. The classic frame (shell bar off) lost the foot it had.
 *   7. The menu grew a second list beside `accountMenu`.
 * The geometry in a browser is `e2e/shell-account.spec.ts`. The list's own
 * order is `shellNav.test.ts`.
 */

import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { NO_ACCESS } from "@/lib/access";

vi.mock("@/components/AccessProvider", () => ({
  useAccess: () => ({
    access: {
      ...NO_ACCESS,
      authenticated: true,
      email: "asha@example.com",
      organization: { id: "org1", slug: "acme", display_name: "Acme" },
    },
    loading: false,
    stale: false,
    refresh: async () => {},
  }),
}));

// "Take the tour" goes to `/?guide=home.tour` with the router (WS-OB GD-5a).
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));

vi.mock("next-auth/react", () => ({
  useSession: () => ({ data: { user: { name: "Asha Rao", email: "asha@example.com" } } }),
  signOut: vi.fn(async () => undefined),
}));

import {
  AccountFoot,
  AccountFootMenu,
  BLOCKED_STEP,
  OrglessAccounts,
  PushTurnOn,
  footBox,
  pushViewRow,
  type AccountPushView,
} from "@/components/AccountSwitcher";
import { PANES, visibleSections } from "@/lib/nav";
import type { Accounts } from "@/lib/accountSwitch";
import { ShellBarRow } from "./ShellBar";

const SRC = fileURLToPath(new URL("../..", import.meta.url));
const read = (rel: string) => readFileSync(join(SRC, rel), "utf8");
/** Source without comments, so a comment cannot satisfy or break a check. */
const code = (t: string) => t.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:])\/\/[^\n]*/g, "$1");
const text = (html: string) => html.replace(/<[^>]*>/g, " ").replace(/\s+/g, " ").trim();
const SWITCHER = () => code(read("components/AccountSwitcher.tsx"));
/** The source of the foot and its menu, and nothing of the phone's. */
const footSource = () => {
  const src = SWITCHER();
  return src.slice(src.indexOf("export function AccountFoot("), src.indexOf("export function DrawerAccountHeader"));
};
const SECTIONS = visibleSections(PANES.map((p) => p.feature).filter((f): f is string => !!f), false);

describe("the bar holds no account", () => {
  it("ShellBar names no account control", () => {
    expect(code(read("lib/shell/ShellBar.tsx"))).not.toMatch(
      /AccountSwitcher|AccountFoot|BarAccount|useAccounts|data-shell-account|account=\{/,
    );
  });

  it("the row ends with the activity control", () => {
    const html = renderToStaticMarkup(
      createElement(ShellBarRow, { here: null, onOpen: () => {}, activity: createElement("i", { "data-zone": "activity" }) }),
    );
    expect(html.endsWith('<i data-zone="activity"></i></div></header>')).toBe(true);
  });

  it("never spills over the command bar: the right group keeps its content's width", () => {
    // With `min-w-0` the group is a `basis-0` share that its content can
    // overflow, and a wide control put the bell over the command bar at 1024px.
    const row = renderToStaticMarkup(createElement(ShellBarRow, { here: null, onOpen: () => {} }));
    const group = /<div class="([^"]*justify-end[^"]*)">/.exec(row)?.[1] ?? "";
    expect(group.split(" ")).toEqual(expect.arrayContaining(["flex-1", "basis-0", "justify-end"]));
    expect(group.split(" ")).not.toContain("min-w-0");
  });

  it("our comet signs neither the bar nor the foot", () => {
    for (const rel of ["lib/shell/ShellBar.tsx", "components/Sidebar.tsx", "lib/orgBranding.ts"]) {
      expect(code(read(rel)), rel).not.toMatch(/BarSignature|data-shell-signature|MetoriteMark|MetoriteFoot|data-metorite|ourMarkLeads/);
    }
    // The switcher draws the comet once, in the menu's signature row, and
    // nowhere else: not in the trigger, the classic foot or the phone.
    const src = SWITCHER();
    expect(src).not.toMatch(/BarSignature|data-shell-signature|MetoriteFoot|data-metorite|ourMarkLeads/);
    // AROH-3: the row draws the brand's mark and word (`ProductMark`,
    // `productName()`). With the default brand they are the comet and
    // "Metorite" (`src/lib/brand.test.ts`).
    expect(src.match(/<(?:MetoriteMark|ProductMark)\b/g) ?? []).toHaveLength(1);
    expect(src).toMatch(/case "brand":\s*return \(\s*<div data-account-brand=""[^>]*>\s*(?:\{\/\*[^*]*\*\/\}\s*)?<ProductMark size=\{14\} \/>\s*<span>\{productName\(\)\}<\/span>\s*<\/div>\s*\);/);
    // The trigger, the classic foot and the phone draw no comet.
    const foot = src.slice(src.indexOf("export function AccountFoot("), src.indexOf("export function AccountFootMenu"));
    const rest = src.slice(src.indexOf("export function OrglessAccounts"));
    for (const part of [foot, rest, src.slice(0, src.indexOf("export function AccountFoot("))]) for (const mark of ["MetoriteMark size", "ProductMark size"]) expect(part).not.toContain(mark);
    // The Metorite foot is gone, and its file with it.
    expect(existsSync(join(SRC, "components/MetoriteFoot.tsx"))).toBe(false);
  });
});

describe("the foot is the account row", () => {
  const open = renderToStaticMarkup(createElement(AccountFoot, { collapsed: false, sections: SECTIONS, layout: true }));
  const folded = renderToStaticMarkup(createElement(AccountFoot, { collapsed: true, sections: SECTIONS, layout: true }));

  it("is one button, named by the email, with the name, email and organization as its tip", () => {
    for (const html of [open, folded]) {
      expect(html.match(/<button\b/g) ?? []).toHaveLength(1);
      expect(html).toContain('aria-label="Account and settings: asha@example.com"');
      expect(html).toContain('title="Asha Rao\nasha@example.com\nAcme"');
      expect(html).toContain('aria-haspopup="dialog"');
      // The house focus ring, as All apps wears it.
      expect(html).toMatch(/<button[^>]*class="cc-link /);
      // The avatar, never our comet.
      expect(html).toMatch(/rounded-full[^"]*">A<\/span>/);
      expect(html).not.toMatch(/<svg[^>]*data-metorite-mark/);
    }
    expect(read("app/globals.css")).toMatch(/\.cc-control:focus-visible,\s*\.cc-link:focus-visible\s*\{/);
  });

  it("open: the avatar, the name, and the email muted under it, both truncated", () => {
    expect(text(open)).toBe("A Asha Rao asha@example.com");
    expect(open).toMatch(/<span class="[^"]*\btruncate\b[^"]*text-\[13px\] font-medium[^"]*">Asha Rao<\/span>/);
    const email = /<span data-account-email="" class="([^"]*)">asha@example.com<\/span>/.exec(open)?.[1] ?? "";
    expect(email.split(" ")).toEqual(expect.arrayContaining(["block", "truncate", "text-muted-foreground"]));
    // On hover the muted grey drops to 4.23:1 on `sidebar-accent` in light
    // mode, so it lifts there (measured 2026-10-14, 7.4:1 after).
    expect(email.split(" ")).toContain("group-hover:text-foreground/70");
    expect(open).toMatch(/<button[^>]*class="cc-link group /);
  });

  it("folded: the avatar alone, in the geometry of a folded nav row", () => {
    // The avatar shows. The name waits, hidden from sight and from assistive
    // tech, for the rail to peek (hover to expand, owner 2026-11-01).
    expect(text(folded).startsWith("A")).toBe(true);
    expect(folded).toMatch(/<span data-rail-label="" aria-hidden="true"/);
    expect(folded).toMatch(/data-account-foot="" class="[^"]*\bp-2\b/);
    expect(folded).toMatch(/<button[^>]*class="[^"]*w-full justify-center p-1\.5/);
  });
});

describe("the foot's menu: the accounts, You, Settings, then sign-out", () => {
  const menu = (accounts: Accounts, sections = SECTIONS, layout = true) =>
    renderToStaticMarkup(createElement(AccountFootMenu, { accounts, orgName: "Acme", sections, layout, onChanged: () => {} }));
  const ACTIVE = { email: "asha@example.com", name: "Asha Rao" };
  const MANY: Accounts = {
    enabled: true,
    active: ACTIVE,
    others: [
      { slot: 2, email: "asha@fracktal.in", name: "Asha R", organization: "Fracktal Works" },
      { slot: 0, email: "ops@acme.com", name: null, organization: null },
    ],
  };
  const groups = (html: string) => [...html.matchAll(/data-account-group="([^"]+)"/g)].map((m) => m[1]);

  it("marks the current account, with its organization", () => {
    const html = menu(MANY);
    expect(html).toMatch(/data-current-account="" aria-current="true"/);
    const head = html.slice(html.indexOf("data-current-account"), html.indexOf("Switch account"));
    expect(text(head)).toContain("Asha Rao asha@example.com Acme Signed in");
  });

  it("with three accounts: every group, in order, and both sign-outs last", () => {
    const html = menu(MANY);
    expect(groups(html)).toEqual(["current", "accounts", "you", "settings", "help", "sign-out", "brand"]);
    expect(html.match(/role="listitem"/g) ?? []).toHaveLength(2);
    expect(text(html)).toContain("Fracktal Works · asha@fracktal.in");
    // Each other account keeps its own Remove.
    expect(html.match(/aria-label="Remove [^"]+ from this browser"/g) ?? []).toHaveLength(2);
    expect(text(html)).toMatch(
      /ops@acme\.com Add another account You My Profile My access Settings Appearance Colour mode Change my layout Help Contact us vjvarada@hathilabs\.com Sign out Sign out of all accounts Metorite$/,
    );
    expect(html).toMatch(/role="group" aria-label="You"/);
    expect(html).toMatch(/role="group" aria-label="Settings"/);
  });

  it("with one account: Add, You, Settings and one Sign out", () => {
    const t = text(menu({ enabled: true, active: ACTIVE, others: [] }));
    expect(t).not.toContain("Switch account");
    expect(t).toMatch(/Add another account You My Profile My access Settings .* Sign out Metorite$/);
    expect(t).not.toContain("Sign out of all accounts");
  });

  it("with the switcher flag off: the account, You, Settings and Sign out, and no account act", () => {
    const html = menu({ enabled: false, active: ACTIVE, others: [] });
    expect(groups(html)).toEqual(["current", "you", "settings", "help", "sign-out", "brand"]);
    expect(text(html)).toBe(
      "A Asha Rao asha@example.com Acme Signed in You My Profile My access Settings Appearance Colour mode Change my layout Help Contact us vjvarada@hathilabs.com Sign out Metorite",
    );
  });

  it("with the shell nav off: no You row, and Settings is the colour mode alone", () => {
    // The classic rail lists My Profile and Appearance itself, so the foot
    // gets no sections then (#918's rule, kept).
    const html = menu(MANY, [], false);
    expect(groups(html)).toEqual(["current", "accounts", "settings", "help", "sign-out", "brand"]);
    // The one link is "Contact us" (HLP-1), which needs no app.
    expect(html.split("<a ").length - 1).toBe(1);
    expect(text(html)).toMatch(/Settings Colour mode Help Contact us vjvarada@hathilabs\.com Sign out Sign out of all accounts Metorite$/);
    const sidebar = code(read("components/Sidebar.tsx"));
    expect(sidebar).toMatch(/<AccountFoot [^>]*sections=\{shellNav \? sections : \[\]\}[^>]*layout=\{shellNav\}/);
  });

  it("draws its rows from accountMenu alone", () => {
    const foot = footSource();
    // ORG-USAGE-3a: `usage` adds "Your usage" to You, from the same list.
    expect(foot).toMatch(/accountMenu\(sections, \{ layout, switcher: accounts\.enabled, others: others\.length, pages, assistant, agents, usage, notifications, tour, getStarted, contact: supportMail\(\) \}\)/);
    // GD-5a: "Take the tour" is a row of the list (`TAKE_TOUR_ITEM`), never one drawn here.
    expect(foot).not.toMatch(/accountLinks|MY_ACCESS|"\/people\/me"|"\/settings\/appearance"|Change my layout|Take the tour|Get started/);
  });

  it("HLP-1: Contact us opens a mail to the address of the brand, and a brand with none gets no row", () => {
    const draw = () => menu(MANY);
    expect(draw()).toContain('href="mailto:vjvarada@hathilabs.com"');
    vi.stubEnv("NEXT_PUBLIC_BRAND", "aroh");
    try {
      expect(draw()).not.toContain("mailto:");
      expect(text(draw())).not.toContain("Contact us");
    } finally {
      vi.unstubAllEnvs();
    }
    // The phone drawer draws the same row, under the same rule.
    expect(SWITCHER()).toMatch(/\{you && supportMail\(\) && \(\s*<a href=\{`mailto:\$\{supportMail\(\)\}`\} className=/);
  });

  // ⚠️ Fails CLOSED (review of 2026-10-12, P1). Moved, not rewritten.
  it("signs this account out with signOutThis, and all of them with signOutAll", () => {
    const body = footSource();
    expect(body).toMatch(/if \(others\.length === 0\) await signOutAll\(\);/);
    // The cover goes up as the sign-out starts (review of 2026-10-12, P2).
    expect(body).toMatch(/setLeaving\(true\);\s*setCover\(\{ email: null, message: "Signing out…" \}\);/);
    expect(body).toMatch(/else if \(\(await signOutThis\(active\.email, others\[0\]\)\) === "all"\) onChanged\(\);/);
    expect(body).toMatch(/case "sign-out":[\s\S]*?onClick=\{\(\) => void signOut\(\)\}/);
    // CRX 10g-2: `leaveAll` asks an unsaved form first, then it signs every account out.
    expect(body).toMatch(/case "sign-out-all":[\s\S]*?onClick=\{leaveAll\}/);
    expect(SWITCHER()).toMatch(/function leaveAll\(\): void \{\s*if \(mayLeaveAccount\(\)\) void signOutAll\(\);\s*\}/);
    expect(body).toMatch(/onClick=\{\(\) => void pick\(o\)\}/);
  });

  // Review of 2026-10-12, P2: Escape closed the menu, and the cover was its
  // child, so the cover came down mid-sign-out.
  it("the cover lives in AccountFoot, outside the menu, and the menu stays open under it", () => {
    const src = SWITCHER();
    const foot = src.slice(src.indexOf("export function AccountFoot("), src.indexOf("export function AccountFootMenu"));
    expect(foot).toMatch(/useDismiss\(open && !cover, close, rootRef, escape\);/);
    expect(foot).toMatch(/onCover=\{setCover\}/);
    // After the menu's closing `)}`, so the menu's unmount cannot take it.
    expect(foot).toMatch(/\)\}\s*\{cover && <SwitchingCover email=\{cover\.email\} message=\{cover\.message\} \/>\}\s*<\/div>/);
    // Escape gives the focus back to the trigger.
    expect(foot).toMatch(/setOpen\(false\);\s*rootRef\.current\?\.querySelector<HTMLButtonElement>\("button\[data-account-trigger\]"\)\?\.focus\(\);/);
  });

  it("the cover is a Modal that nothing dismisses, and every menu leaves it alone", () => {
    const src = SWITCHER();
    const cover = src.slice(src.indexOf("export function SwitchingCover"), src.indexOf("const NO_DISMISS"));
    // `Modal` traps and takes the focus, and marks the page under it.
    expect(cover).toMatch(/<Modal open onClose=\{NO_DISMISS\} label=\{text\} showClose=\{false\}/);
    expect(cover).toContain('data-switching-cover=""');
    expect(src).toMatch(/const NO_DISMISS = \(\) => \{\};/);
    expect(cover).not.toMatch(/fixed inset-0/);
    const dismiss = code(read("hooks/useDismiss.ts"));
    expect(dismiss).toMatch(/if \(coverUp\(\)\) return;/);
    expect(dismiss).toMatch(/e\.key === "Escape" && !coverUp\(\)/);
  });
});

// Owner, 2026-10-14: our comet and "Metorite" sign the foot of the menu, as
// Notion, Slack and Linear sign theirs. A quiet row, never a control.
describe("the menu's signature", () => {
  const ACTIVE = { email: "asha@example.com", name: "Asha Rao" };
  const render = (accounts: Accounts, pages = true) =>
    renderToStaticMarkup(createElement(AccountFootMenu, { accounts, orgName: "Acme", sections: SECTIONS, layout: true, pages, onChanged: () => {} }));
  const ONE: Accounts = { enabled: true, active: ACTIVE, others: [] };
  const MANY: Accounts = { ...ONE, others: [{ slot: 2, email: "asha@fracktal.in", name: "Asha R", organization: "Fracktal Works" }] };
  /** The signature group's own markup, from its open tag to the menu's end. */
  const brandOf = (html: string) => html.slice(html.lastIndexOf("<", html.indexOf('data-account-group="brand"')));

  it("is the last group, with exactly one comet in the whole menu, and the word once", () => {
    for (const html of [render(ONE), render(MANY), render({ enabled: false, active: ACTIVE, others: [] })]) {
      expect([...html.matchAll(/data-account-group="([^"]+)"/g)].map((m) => m[1]).at(-1)).toBe("brand");
      expect(html.match(/data-metorite-mark=""/g) ?? []).toHaveLength(1);
      const brand = brandOf(html);
      expect(brand).toMatch(/data-metorite-mark=""/);
      expect(text(brand)).toBe("Metorite");
      expect(text(html).match(/Metorite/g) ?? []).toHaveLength(1);
    }
  });

  it("is not focusable and not a control: no button, link, tab stop, role or menu item", () => {
    const brand = brandOf(render(MANY));
    expect(brand).not.toMatch(/<(button|a|input|select|textarea)\b/);
    expect(brand).not.toMatch(/tabindex|role="(button|link|menuitem|img)"|href=|onclick/i);
    // No hover fill: the row is quiet text.
    expect(brand).not.toMatch(/hover:/);
    // The comet is decorative, so a screen reader reads the word alone.
    expect(brand).toMatch(/<svg[^>]*aria-hidden="true"[^>]*focusable="false"/);
    // Muted text at the caption size, from tokens only.
    expect(brand).toMatch(/data-account-brand="" class="[^"]*\btext-\[11px\] text-muted-foreground\b/);
    // Set off from sign-out by the menu's own divider token.
    expect(brand).toMatch(/^<div data-account-group="brand" class="border-t border-border /);
  });

  it("is absent from the org-less card", () => {
    for (const html of [render(ONE, false), render(MANY, false), renderToStaticMarkup(createElement(OrglessAccounts))]) {
      expect(html).not.toContain('data-account-group="brand"');
      expect(html).not.toContain("data-metorite-mark");
      expect(text(html)).not.toContain("Metorite");
    }
  });
});

// Review of 2026-10-14, P1: a cap of the whole window ignored `bottom`, and
// with three accounts at 1280x600 the menu's top sat at y=-36.
describe("the menu never leaves the top of the window", () => {
  it("caps its height by the room above the trigger, less 8px", () => {
    const b = footBox({ left: 4, top: 540 }, 600);
    expect(b).toEqual({ left: 8, bottom: 66, maxHeight: 526 });
    // Its top is 8px below the window's top.
    expect(600 - b.bottom - b.maxHeight).toBe(8);
    expect(footBox({ left: 20, top: 2 }, 600).maxHeight).toBe(0);
  });

  it("the foot puts the cap in the style, scrolls inside, and measures again on resize", () => {
    const foot = footSource();
    expect(foot).toMatch(/style=\{\{ left: box\.left, bottom: box\.bottom, maxHeight: box\.maxHeight \}\}/);
    expect(foot).toMatch(/className="fixed z-\[60\] [^"]*\boverflow-y-auto\b/);
    expect(foot).not.toContain("max-h-[calc(100vh");
    expect(foot).toMatch(/window\.addEventListener\("resize", onResize\)/);
    expect(foot.match(/setBox\(footBox\(r, window\.innerHeight\)\)/g) ?? []).toHaveLength(2);
  });
});

// Review of 2026-10-14, P1: no sidebar mounts for a member with no
// organization, so the foot cannot carry the account acts there.
describe("a member with no organization keeps the account acts", () => {
  it("the org-less screen draws OrglessAccounts", () => {
    const gate = code(read("components/AccessGate.tsx"));
    const arm = gate.slice(gate.indexOf("if (isOrgless(access))"), gate.indexOf("if (canSeePath(access, pathname))"));
    expect(arm).toMatch(/<NoMembership\b/);
    // Behind a press, because it names the other accounts of this browser (task 6025).
    expect(code(read("components/onboarding/NoMembership.tsx"))).toMatch(/\{showHeld && <OrglessAccounts \/>\}/);
    // Task 6341: the Aroh chooser wraps the list in a centred box, so the press guards a block.
    expect(code(read("components/onboarding/NoMembership.tsx"))).toMatch(/\{showHeld && \(\s*<div[^}]*<OrglessAccounts \/>/);
  });

  it("draws the account and Sign out, and no page that needs an org", () => {
    const html = renderToStaticMarkup(createElement(OrglessAccounts));
    expect(text(html)).toBe("A Asha Rao asha@example.com Signed in Sign out");
    expect(html).not.toContain("<a ");
  });

  it("with three accounts: the current one, the others, Add and both sign-outs, and no You or Settings", () => {
    const html = renderToStaticMarkup(
      createElement(AccountFootMenu, {
        accounts: {
          enabled: true,
          active: { email: "asha@example.com", name: "Asha Rao" },
          others: [{ slot: 2, email: "asha@fracktal.in", name: "Asha R", organization: "Fracktal Works" }],
        },
        orgName: "",
        sections: SECTIONS,
        layout: true,
        pages: false,
        onChanged: () => {},
      }),
    );
    expect([...html.matchAll(/data-account-group="([^"]+)"/g)].map((m) => m[1])).toEqual(["current", "accounts", "sign-out"]);
    expect(text(html)).toMatch(/Add another account Sign out Sign out of all accounts$/);
  });

  it("holds the cover outside the menu, as the foot does", () => {
    const src = SWITCHER();
    const block = src.slice(src.indexOf("export function OrglessAccounts"), src.indexOf("export function DrawerAccountHeader"));
    expect(block).toMatch(/onCover=\{setCover\}/);
    expect(block).toMatch(/pages=\{false\}/);
    expect(block).toMatch(/\/>\s*\{cover && <SwitchingCover email=\{cover\.email\} message=\{cover\.message\} \/>\}\s*<\/section>/);
  });
});

describe("the frames", () => {
  const sidebar = code(read("components/Sidebar.tsx"));

  it("draws AccountFoot with the bar on, and the classic account foot only with it off", () => {
    expect(sidebar).toMatch(/\{barOn \? \(\s*<AccountFoot [^>]*\/>\s*\) : \(\s*<SidebarAccountFooter/);
    expect(sidebar.match(/<SidebarAccountFooter/g) ?? []).toHaveLength(1);
    expect(sidebar.match(/<AccountFoot\b/g) ?? []).toHaveLength(1);
    // The old session footer, with its own Sign out, is classic-only too.
    expect(sidebar).toMatch(/\{!barOn && !shellNav && !accounts\.enabled && !collapsed && \(/);
  });

  it("the phone drawer keeps its own account surfaces", () => {
    const shell = code(read("components/AppShell.tsx"));
    expect(shell).toMatch(/<DrawerAccountHeader onClose=\{close\} \/>/);
    expect(shell).toMatch(/<DrawerAccountFoot /);
    expect(shell).not.toMatch(/(?<!Drawer)AccountFoot\b/);
  });
});

describe("the push column of the foot menu (PUSH-ASK, task 4960)", () => {
  const ACTIVE = { email: "asha@example.com", name: "Asha Rao" };
  const ACCOUNTS: Accounts = {
    enabled: true,
    active: ACTIVE,
    others: [
      { slot: 2, email: "asha@fracktal.in", name: "Asha R", organization: "Fracktal Works" },
      { slot: 0, email: "ops@acme.com", name: null, organization: null },
    ],
  };
  const view = (rows: Record<string, ReturnType<AccountPushView["rowOf"]>>, over: Partial<AccountPushView> = {}): AccountPushView => ({
    rowOf: (email) => rows[email] ?? "hidden",
    busy: null,
    error: null,
    turnOn: vi.fn(),
    ...over,
  });
  const menu = (push?: AccountPushView) =>
    renderToStaticMarkup(createElement(AccountFootMenu, { accounts: ACCOUNTS, orgName: "Acme", sections: SECTIONS, layout: true, onChanged: () => {}, push }));
  const turnOns = (html: string) => [...html.matchAll(/data-account-turn-on="([^"]+)"/g)].map((m) => m[1]);

  it("shows each account's state, with Turn on beside each account that does not get its pushes", () => {
    const html = menu(view({ "asha@example.com": "on", "asha@fracktal.in": "off", "ops@acme.com": "blocked" }));
    expect(text(html)).toContain("Notifications on this browser");
    expect(text(html)).toContain("No notifications on this browser");
    expect(text(html)).toContain("Notifications blocked in this browser");
    // Turn on only beside the account that is off, and it saves for that account's slot.
    expect(turnOns(html)).toEqual(["2"]);
    expect(html).toContain('aria-label="Turn on notifications for asha@fracktal.in on this browser"');
  });

  it("the active account that is off saves as itself", () => {
    const html = menu(view({ "asha@example.com": "off" }));
    expect(turnOns(html)).toEqual(["active"]);
    const head = html.slice(html.indexOf("data-current-account"), html.indexOf("Switch account"));
    expect(head).toContain('data-account-push="off"');
  });

  it("an account that gets its pushes, or is blocked, has no Turn on", () => {
    expect(turnOns(menu(view({ "asha@example.com": "on", "asha@fracktal.in": "on", "ops@acme.com": "blocked" })))).toEqual([]);
  });

  it("the flag off draws no column at all, and no push view draws none", () => {
    for (const html of [menu(view({})), menu()]) {
      expect(html).not.toContain("data-account-push");
      expect(html).not.toContain("notifications");
      expect(turnOns(html)).toEqual([]);
    }
  });

  it("a failed Turn on says so", () => {
    const html = menu(view({ "asha@example.com": "off" }, { error: "This browser blocks notifications." }));
    expect(html).toMatch(/role="alert"[^>]*>This browser blocks notifications\.</);
  });

  it("a failed Turn on that names an address offers a Copy button (task 6379)", () => {
    const rows = { "asha@example.com": "off" } as const;
    const html = menu(view(rows, { error: "Open brave://settings/privacy.", errorCopy: "brave://settings/privacy" }));
    expect(html).toContain("Copy address");
    expect(menu(view(rows, { error: "No address here." }))).not.toContain("Copy address");
  });

  it("a tap calls turnOn with the account and its slot, and the busy row shows loading", () => {
    const push = view({});
    const slot = PushTurnOn({ email: "asha@fracktal.in", slot: 2, push }) as unknown as { props: { onClick: () => void } };
    slot.props.onClick();
    expect(push.turnOn).toHaveBeenCalledWith("asha@fracktal.in", 2);
    const mine = PushTurnOn({ email: ACTIVE.email, slot: null, push }) as unknown as { props: { onClick: () => void } };
    mine.props.onClick();
    expect(push.turnOn).toHaveBeenLastCalledWith(ACTIVE.email, null);
    const busy = renderToStaticMarkup(createElement(PushTurnOn, { email: "ops@acme.com", slot: 0, push: { ...push, busy: "ops@acme.com" } }));
    const idle = renderToStaticMarkup(createElement(PushTurnOn, { email: "ops@acme.com", slot: 0, push }));
    expect(busy).not.toBe(idle);
  });

  it("AccountFoot passes the push view to its menu", () => {
    const src = footSource();
    expect(src).toMatch(/const push = useAccountPush\(open, accounts\.enabled\);/);
    // The one element that `AccountFoot` mounts, up to its own close.
    const mount = /<AccountFootMenu\b[\s\S]*?\/>/.exec(src)?.[0] ?? "";
    expect(mount).toContain("push={push}");
  });

  it("the state words never cut, and sit outside the switch button", () => {
    const html = menu(view({ "asha@fracktal.in": "off" }));
    const line = html.slice(html.indexOf('data-account-push="off"'));
    expect(line.slice(0, line.indexOf("data-account-turn-on"))).not.toContain("truncate");
    expect(html).not.toMatch(/<button(?:(?!<\/button>)[\s\S])*data-account-push=/);
  });

  it("a blocked browser gets one line of steps, and no other state does", () => {
    const html = menu(view({ "asha@example.com": "blocked", "asha@fracktal.in": "blocked" }));
    expect(html.split("data-account-push-help").length - 1).toBe(1);
    expect(text(html)).toContain(BLOCKED_STEP.replace("'", "&#x27;"));
    expect(menu(view({ "asha@example.com": "off", "asha@fracktal.in": "on" }))).not.toContain("data-account-push-help");
  });

  it("keeps the line's space while the read runs, only when a column is expected", () => {
    const at = (expected: boolean, permission: NotificationPermission = "default") =>
      pushViewRow(undefined, expected, ACTIVE.email, "supported", permission);
    expect(at(true)).toBe("loading");
    expect(at(true, "denied")).toBe("blocked");
    expect(at(false)).toBe("hidden");
    expect(pushViewRow(null, true, ACTIVE.email, "supported", "default")).toBe("hidden");
    const loading = menu(view({ "asha@example.com": "loading" }));
    const on = menu(view({ "asha@example.com": "on" }));
    const classes = (html: string) => /data-account-push="[a-z]+" class="([^"]+)"/.exec(html)?.[1];
    expect(classes(loading)).toContain("min-h-9");
    expect(classes(loading)).toBe(classes(on));
    expect(turnOns(loading)).toEqual([]);
  });
});
