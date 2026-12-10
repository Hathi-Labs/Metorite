/**
 * The shell nav (NS-2): the sidebar, the account menu and All apps, read
 * from the manifest. Each case names the member it is about, because what a
 * member sees is the thing under test.
 */
import { describe, expect, it } from "vitest";

import { brandFor } from "@/lib/brand";
import { PANES, visibleSections, type NavPane, type NavSection } from "@/lib/nav";
import {
  AGENTS_LINK,
  ASSISTANT_LINK,
  CHANGE_LAYOUT_ITEM,
  MY_ACCESS,
  TAKE_TOUR_ITEM,
  TEAM_GROUPS,
  HOME_PANE,
  AROH_GROUPS,
  AROH_SETTINGS_HREF,
  accountLinks,
  accountMenu,
  arohShell,
  arohSidebar,
  desktopFrame,
  homePane,
  isActive,
  launcherGroups,
  settingsLinks,
  shellSidebar,
} from "./shellNav";

const ALL = PANES.map((p) => p.feature).filter((f): f is string => !!f);
const shape = (sections: NavSection[]) => sections.map((s) => [s.id, s.items.map((p) => p.href)]);

describe("the sidebar holds places to work, by team", () => {
  it("for a fully granted admin: four groups, Organisation in Admin, and no page about the member", () => {
    expect(shape(shellSidebar(visibleSections(ALL, true)))).toEqual([
      ["personal", ["/calendar", "/email", "/artifacts"]],
      // Knowledge since 2026-10-18 (WS-61 KB-12), when its pane went live.
      ["across", ["/projects", "/crm", "/people", "/knowledge"]],
      ["studio", ["/chat", "/studio"]],
      ["admin", ["/approvals", "/settings/organization", "/settings/appearance", "/integrations"]],
    ]);
  });

  // Owner, 2026-10-09: "organization should be an app under admin if I have
  // access to organization". A member who is not an admin never sees it.
  it("for a member who is not an admin: no Organisation anywhere in the sidebar", () => {
    const hrefs = shellSidebar(visibleSections(ALL, false)).flatMap((s) => s.items.map((p) => p.href));
    expect(hrefs).not.toContain("/settings/organization");
    expect(hrefs).toContain("/approvals");
  });

  it("keeps Chat and Approvals in the sidebar until NS-6 builds the dock and the bell", () => {
    const hrefs = shellSidebar(visibleSections(ALL, true)).flatMap((s) => s.items.map((p) => p.href));
    expect(hrefs).toContain("/chat");
    expect(hrefs).toContain("/approvals");
  });

  it("for a member with tasks and email only: no empty heading", () => {
    // Integrations is open to every member since D-EA-9 (2026-10-14), for
    // the AI agents view, so Admin holds it and nothing else.
    expect(shape(shellSidebar(visibleSections(["tasks", "email"], false)))).toEqual([
      ["personal", ["/calendar", "/email"]],
      ["admin", ["/settings/appearance", "/integrations"]],
    ]);
  });

  it("for a member who holds nothing: Integrations only (D-EA-9)", () => {
    // Appearance is an ungated app since 2026-11-01 (owner).
    expect(shape(shellSidebar(visibleSections([], false)))).toEqual([["admin", ["/settings/appearance", "/integrations"]]]);
  });

  it("for an unresolved viewer: nothing, never everything (§8.1)", () => {
    expect(shellSidebar(visibleSections(null, true))).toEqual([]);
  });

  it("orders the groups as TEAM_GROUPS names them", () => {
    expect(TEAM_GROUPS.map((g) => g.label)).toEqual([
      "Personal Center",
      "Across teams",
      "Apps",
      "AI Studio",
      "Admin",
    ]);
  });

  it("puts a pane with a team the list does not name under Across teams", () => {
    const odd: NavPane = { href: "/invoices", label: "Invoices", icon: "Receipt", note: "", launch: "live", team: "finance" };
    expect(shape(shellSidebar([{ id: "x", label: "x", items: [odd] }]))).toEqual([["across", ["/invoices"]]]);
  });
});

describe("the account menu holds pages about the member", () => {
  it("for an admin: My Profile, My access and Appearance, and NOT Organisation", () => {
    const links = accountLinks(visibleSections(ALL, true));
    expect(links.map((l) => l.label)).toEqual(["My Profile", "My access", "Appearance"]);
    // Organisation is an app in Admin now (owner, 2026-10-09), so it has one
    // door, the sidebar. A second door here would be two places for one page.
    expect(links.map((l) => l.href)).not.toContain("/settings/organization");
  });

  it("for a member who is not an admin: the same three rows", () => {
    expect(accountLinks(visibleSections(ALL, false)).map((l) => l.href)).toEqual([
      "/people/me",
      MY_ACCESS.href,
      "/settings/appearance",
    ]);
  });

  it("for an unresolved viewer: no row at all, not My access alone (§8.1)", () => {
    expect(accountLinks(visibleSections(null, true))).toEqual([]);
  });

  it("for a member who holds nothing: still their own pages, which no grant gates", () => {
    expect(accountLinks(visibleSections([], false)).map((l) => l.href)).toEqual([
      "/people/me",
      MY_ACCESS.href,
      "/settings/appearance",
    ]);
  });
});

// WS-63 PZ-25 and PZ-28 (`personalization.md` §14.2): "Assistant settings" is
// a static account link in the Settings group, and never a pane. Mutation: add it always, and the
// "absent when off" test fails. Drop it, and the "shown when on" test fails.
describe("the Assistant settings row of the account menu (PZ-25, PZ-28)", () => {
  const member = visibleSections(ALL, false);

  it("is absent with the profile off, and by default", () => {
    for (const links of [accountLinks(member), accountLinks(member, { assistant: false })]) {
      expect(links.map((l) => l.href)).not.toContain("/settings/assistant");
    }
  });

  it("shows once, after Appearance, with the profile on", () => {
    expect(accountLinks(member, { assistant: true }).map((l) => l.href)).toEqual([
      "/people/me",
      MY_ACCESS.href,
      "/settings/appearance",
      "/settings/assistant",
    ]);
    expect(ASSISTANT_LINK).toEqual({
      href: "/settings/assistant",
      label: "Assistant settings",
      icon: "SlidersHorizontal",
    });
  });

  it("an unresolved viewer gets no row, also with the profile on", () => {
    expect(accountLinks(visibleSections(null, true), { assistant: true })).toEqual([]);
  });

  it("sits in Settings, not in You, in the foot menu", () => {
    const groups = accountMenu(member, { layout: true, switcher: false, others: 0, assistant: true });
    const hrefs = (id: string) =>
      (groups.find((g) => g.id === id)?.items ?? []).flatMap((i) => (i.kind === "link" ? [i.href] : []));
    expect(hrefs("you")).toEqual(["/people/me", "/people/access"]);
    expect(hrefs("settings")).toEqual(["/settings/appearance", "/settings/assistant"]);
    const all = groups.flatMap((g) => g.items).filter((i) => i.kind === "link" && i.href === "/settings/assistant");
    expect(all).toHaveLength(1);
    const off = accountMenu(member, { layout: true, switcher: false, others: 0 });
    expect(off.flatMap((g) => g.items).some((i) => i.kind === "link" && i.href === "/settings/assistant")).toBe(false);
  });

  it("is not a pane, so the live set does not change", () => {
    expect(PANES.some((p) => p.href === "/settings/assistant")).toBe(false);
  });
});

// WS-MCP SW-31b. Settings → Agents is the door for every member, because a
// project lead who is not an admin writes guidance too, and the Organisation
// bar is admin-only. It shows only while guidance is on for the org.
// Mutation: show the row with `agents` off, and the first test fails. Put it
// in You, and the last test fails.
describe("the Agents row of the account menu (SW-31b)", () => {
  const member = visibleSections(ALL, false);

  it("is absent with guidance off, and by default", () => {
    for (const links of [accountLinks(member), accountLinks(member, { agents: false })]) {
      expect(links.map((l) => l.href)).not.toContain("/settings/agents");
    }
  });

  it("shows once, after Appearance and Assistant settings, with guidance on", () => {
    expect(accountLinks(member, { assistant: true, agents: true }).map((l) => l.href)).toEqual([
      "/people/me",
      MY_ACCESS.href,
      "/settings/appearance",
      "/settings/assistant",
      "/settings/agents",
    ]);
    expect(AGENTS_LINK).toEqual({ href: "/settings/agents", label: "Agents", icon: "Bot" });
  });

  it("sits in Settings, not in You", () => {
    const groups = accountMenu(member, { layout: true, switcher: false, others: 0, agents: true });
    const hrefs = (id: string) =>
      (groups.find((g) => g.id === id)?.items ?? []).flatMap((i) => (i.kind === "link" ? [i.href] : []));
    expect(hrefs("you")).toEqual(["/people/me", "/people/access"]);
    expect(hrefs("settings")).toEqual(["/settings/appearance", "/settings/agents"]);
  });
});


/**
 * The sidebar foot's one menu (owner, 2026-10-14): the accounts, then You,
 * then Settings, then sign-out, then our signature, from ONE list. These fail
 * on the wrong builds that look right: Settings missing, the order changed,
 * an account act shown with the switcher off, "Sign out of all accounts" with
 * one account, or a signature that is a control or is out of place.
 */
describe("accountMenu: the account, You, Settings and sign-out, from one list", () => {
  const rows = (g: ReturnType<typeof accountMenu>) =>
    g.map((x) => [x.id, x.items.map((i) => (i.kind === "link" ? i.href : i.kind === "action" ? i.id : i.kind))]);
  const member = visibleSections(ALL, false);

  it("with three accounts: the current one, the others and Add, You, Settings, then both sign-outs", () => {
    expect(rows(accountMenu(member, { layout: true, switcher: true, others: 2 }))).toEqual([
      ["current", ["current"]],
      ["accounts", ["others", "add-account"]],
      ["you", ["/people/me", "/people/access"]],
      ["settings", ["/settings/appearance", "colour-mode", "change-layout"]],
      ["sign-out", ["sign-out", "sign-out-all"]],
      ["brand", ["brand"]],
    ]);
  });

  it("with one account: Add, and one Sign out", () => {
    const g = accountMenu(member, { layout: true, switcher: true, others: 0 });
    expect(rows(g).find(([id]) => id === "accounts")).toEqual(["accounts", ["add-account"]]);
    expect(rows(g).at(-2)).toEqual(["sign-out", ["sign-out"]]);
  });

  it("with the switcher flag off: the header, You, Settings and one Sign out, whatever the count", () => {
    expect(rows(accountMenu(member, { layout: true, switcher: false, others: 3 }))).toEqual([
      ["current", ["current"]],
      ["you", ["/people/me", "/people/access"]],
      ["settings", ["/settings/appearance", "colour-mode", "change-layout"]],
      ["sign-out", ["sign-out"]],
      ["brand", ["brand"]],
    ]);
  });

  it("drops Change my layout with the shell nav off", () => {
    const g = accountMenu(member, { layout: false, switcher: true, others: 0 });
    expect(g.flatMap((x) => x.items)).not.toContainEqual(CHANGE_LAYOUT_ITEM);
  });

  it("GD-5a: Take the tour follows Change my layout only with the guide's switch on", () => {
    const on = rows(accountMenu(member, { layout: true, switcher: false, others: 0, tour: true }));
    expect(on.find(([id]) => id === "settings")).toEqual([
      "settings",
      ["/settings/appearance", "colour-mode", "change-layout", "take-tour"],
    ]);
    expect(TAKE_TOUR_ITEM).toMatchObject({ kind: "action", id: "take-tour", label: "Take the tour" });
    // Off, or not said: no row.
    for (const tour of [false, undefined]) {
      const g = accountMenu(member, { layout: true, switcher: false, others: 0, tour });
      expect(g.flatMap((x) => x.items)).not.toContainEqual(TAKE_TOUR_ITEM);
    }
    // An admin gets the same row as a member: it is for every member.
    const admin = accountMenu(visibleSections(ALL, true), { layout: true, switcher: false, others: 0, tour: true });
    expect(admin.flatMap((x) => x.items)).toContainEqual(TAKE_TOUR_ITEM);
  });

  it("with no sections (the shell nav off, or an unresolved viewer): no You, and Settings is the colour mode", () => {
    expect(rows(accountMenu([], { layout: false, switcher: true, others: 1 }))).toEqual([
      ["current", ["current"]],
      ["accounts", ["others", "add-account"]],
      ["settings", ["colour-mode"]],
      ["sign-out", ["sign-out", "sign-out-all"]],
      ["brand", ["brand"]],
    ]);
    expect(rows(accountMenu(visibleSections(null, false), { layout: false, switcher: false, others: 0 }))).toEqual([
      ["current", ["current"]],
      ["settings", ["colour-mode"]],
      ["sign-out", ["sign-out"]],
      ["brand", ["brand"]],
    ]);
  });

  it("pages: false (no organization) keeps the account acts and drops You, Settings and the signature", () => {
    expect(rows(accountMenu(member, { layout: true, switcher: true, others: 2, pages: false }))).toEqual([
      ["current", ["current"]],
      ["accounts", ["others", "add-account"]],
      ["sign-out", ["sign-out", "sign-out-all"]],
    ]);
  });

  it("captions You and Settings, and no other group", () => {
    const g = accountMenu(member, { layout: true, switcher: true, others: 2 });
    expect(g.map((x) => x.label)).toEqual([null, null, "You", "Settings", null, null]);
  });

  // Owner, 2026-10-14: our comet and "Metorite" sign the foot of the menu.
  describe("the signature", () => {
    const shapes = [
      { layout: true, switcher: true, others: 2 },
      { layout: true, switcher: true, others: 0 },
      { layout: false, switcher: false, others: 0 },
    ];

    it("is the last group, after sign-out, in every shape", () => {
      for (const o of shapes) {
        for (const sections of [member, []]) {
          const ids = accountMenu(sections, o).map((x) => x.id);
          expect(ids.at(-1)).toBe("brand");
          expect(ids.at(-2)).toBe("sign-out");
          expect(ids.filter((id) => id === "brand")).toHaveLength(1);
        }
      }
    });

    it("holds the brand row, with no caption, and no item with an href or an action", () => {
      const brand = accountMenu(member, shapes[0]).find((x) => x.id === "brand");
      expect(brand).toEqual({ id: "brand", label: null, items: [{ kind: "brand" }] });
      for (const item of brand?.items ?? []) {
        expect(item).not.toHaveProperty("href");
        expect(item.kind).not.toMatch(/^(link|action|sign-out|sign-out-all|add-account|colour-mode|others)$/);
      }
    });

    it("is absent with pages: false, and nowhere else in the list", () => {
      for (const o of shapes) {
        const g = accountMenu(member, { ...o, pages: false });
        expect(g.map((x) => x.id)).not.toContain("brand");
        expect(g.flatMap((x) => x.items).map((i) => i.kind)).not.toContain("brand");
      }
      const full = accountMenu(member, shapes[0]);
      expect(full.slice(0, -1).flatMap((x) => x.items).map((i) => i.kind)).not.toContain("brand");
    });
  });
});

describe("All apps lists every app the member holds, never a preference", () => {
  it("for an admin: every held app, Organisation too, and no setting", () => {
    expect(shape(launcherGroups(visibleSections(ALL, true)))).toEqual([
      ["personal", ["/calendar", "/email", "/artifacts"]],
      // Knowledge since 2026-10-18 (WS-61 KB-12), when its pane went live.
      ["across", ["/projects", "/crm", "/people", "/knowledge"]],
      ["studio", ["/chat", "/studio"]],
      ["admin", ["/approvals", "/settings/organization", "/settings/appearance", "/integrations"]],
    ]);
  });

  it("for a member who holds nothing: Integrations only (D-EA-9)", () => {
    const groups = launcherGroups(visibleSections([], false));
    expect(groups.flatMap((g) => g.items.map((p) => p.href))).toEqual(["/settings/appearance", "/integrations"]);
  });

  it("gives every app it shows a purpose to print", () => {
    const shown = launcherGroups(visibleSections(ALL, true)).flatMap((g) => g.items);
    expect(shown.filter((p) => !p.blurb).map((p) => p.href)).toEqual([]);
  });
});

describe("the first item is Home, or My Day with that flag on (NS-3)", () => {
  it("keeps the name Home while My Day is off", () => {
    expect(homePane(false)).toBe(HOME_PANE);
    expect(homePane(false).label).toBe("Home");
  });

  it("names it My Day, at the same place, with the flag on", () => {
    const pane = homePane(true);
    expect(pane.label).toBe("My Day");
    expect(pane.href).toBe("/");
    expect(pane.icon).toBe(HOME_PANE.icon);
  });

  it("reads the flag itself when no answer is given, and it is off by default", () => {
    expect(homePane().label).toBe("Home");
  });
});

describe("which item is the current one", () => {
  it("matches Home on Home only", () => {
    expect(isActive("/", "/")).toBe(true);
    expect(isActive("/tasks", "/")).toBe(false);
  });

  it("matches a segment, never a prefix of another route", () => {
    expect(isActive("/people/access", "/people")).toBe(true);
    expect(isActive("/peoplex", "/people")).toBe(false);
    expect(isActive(null, "/people")).toBe(false);
  });
});

describe("the desktop frame (owner, 2026-10-09: one bar across the top)", () => {
  it("with no shell bar: the classic frame, whatever the nav flag says", () => {
    expect(desktopFrame(false, false)).toBe("classic");
    expect(desktopFrame(false, true)).toBe("classic");
  });

  it("with the bar and no shell nav: the bar over the page column, as NS-1 built it", () => {
    expect(desktopFrame(true, false)).toBe("column");
  });

  it("with both flags: one bar across the whole width, which carries the logo", () => {
    expect(desktopFrame(true, true)).toBe("full");
  });
});

describe("the star model: each category lists only its starred apps (owner, 2026-10-11)", () => {
  const all = visibleSections(ALL, true);
  // Every pane known, as after a star-model save, so the stars filter.
  const KNOWN = PANES.map((p) => p.href);
  const starred = (pins: string[]) => ({ pins, known: KNOWN });

  it("draws only the starred apps, in nav.ts order and never in star order", () => {
    const groups = shellSidebar(all, starred(["/chat", "/projects", "/email"]));
    expect(shape(groups)).toEqual([
      ["personal", ["/email"]],
      ["across", ["/projects"]],
      ["studio", ["/chat"]],
    ]);
  });

  it("puts Personal Center first, and has no separate group of pins", () => {
    const groups = shellSidebar(all, starred(["/approvals", "/chat", "/calendar"]));
    expect(groups.map((g) => g.id)).toEqual(["personal", "studio", "admin"]);
    expect(groups.map((g) => g.label)).not.toContain("My apps");
  });

  it("hides a category with no starred app, and keeps every other one", () => {
    const groups = shellSidebar(all, starred(["/calendar", "/approvals"]));
    expect(groups.map((g) => g.id)).toEqual(["personal", "admin"]);
  });

  it("keeps My Email in Personal Center: nothing moves between categories", () => {
    const groups = shellSidebar(all, starred(["/email", "/projects"]));
    expect(groups.find((g) => g.id === "personal")!.items.map((p) => p.href)).toEqual(["/email"]);
  });

  it("draws no star the member does not hold", () => {
    const groups = shellSidebar(visibleSections(["tasks"], false), starred(["/projects", "/crm", "/calendar"]));
    expect(shape(groups)).toEqual([["personal", ["/calendar"]]]);
  });

  it("with nothing starred, draws no category at all (Home stays, apart from the groups)", () => {
    const allKnown = { pins: [], known: [...new Set(all.flatMap((s) => s.items.map((p) => p.href)))] };
    expect(shellSidebar(all, allKnown)).toEqual([]);
    expect(homePane(false).href).toBe("/");
  });

  it("without stars, or with no stored list, keeps the shape it had", () => {
    expect(shellSidebar(all, undefined)).toEqual(shellSidebar(all));
    expect(shellSidebar(all, null)).toEqual(shellSidebar(all));
    expect(shellSidebar(all, { pins: null, known: null })).toEqual(shellSidebar(all));
  });
});


// AROH-10d (task 6048, `aroh_look.md` §8.1): the Aroh shell's sidebar, its
// member menu and its Settings. The brand is the one switch.
describe("the Aroh shell is the Aroh brand's, and no other build's", () => {
  it("is on for the Aroh brand only", () => {
    expect(arohShell(brandFor("aroh"))).toBe(true);
    expect(arohShell(brandFor("metorite"))).toBe(false);
    // An empty or unknown value is Metorite, so a typo never changes the shell.
    expect(arohShell(brandFor(""))).toBe(false);
    expect(arohShell(brandFor("arroh"))).toBe(false);
  });
});

describe("the Aroh sidebar groups and orders what the member holds", () => {
  const home = homePane(false);

  it("for a fully granted admin: Personal, Apps and AI Studio, in the order of the spec, and no Admin group", () => {
    expect(shape(arohSidebar(visibleSections(ALL, true), home))).toEqual([
      ["personal", ["/", "/email", "/calendar", "/artifacts"]],
      ["apps", ["/projects", "/crm", "/people", "/knowledge"]],
      ["ai-studio", ["/chat", "/studio"]],
    ]);
  });

  it("names the groups as the mockups do", () => {
    expect(arohSidebar(visibleSections(ALL, true), home).map((g) => g.label)).toEqual(["Personal", "Apps", "AI Studio"]);
  });

  it("holds no page about the member and no Admin app: those open from the member menu and from Settings", () => {
    const hrefs = arohSidebar(visibleSections(ALL, true), home).flatMap((g) => g.items.map((p) => p.href));
    for (const gone of ["/people/me", "/approvals", "/settings/organization", "/settings/appearance", "/integrations"]) {
      expect(hrefs).not.toContain(gone);
    }
  });

  it("never shows an app that visibleSections did not give: Home is the one item from outside", () => {
    for (const [features, admin] of [[ALL, true], [ALL, false], [["tasks", "email"], false], [[], false]] as const) {
      const sections = visibleSections([...features], admin);
      const heldHrefs = new Set(sections.flatMap((s) => s.items.map((p) => p.href)));
      const shown = arohSidebar(sections, home).flatMap((g) => g.items.map((p) => p.href));
      expect(shown.filter((h) => h !== "/" && !heldHrefs.has(h))).toEqual([]);
    }
  });

  it("for a member with Tasks and Email only: Home, My Email and Calendar, and no empty group", () => {
    expect(shape(arohSidebar(visibleSections(["tasks", "email"], false), home))).toEqual([
      ["personal", ["/", "/email", "/calendar"]],
    ]);
  });

  it("for a member with no grant: Home alone", () => {
    expect(shape(arohSidebar(visibleSections([], false), home))).toEqual([["personal", ["/"]]]);
  });

  it("for an unresolved viewer: nothing, so the skeleton holds the place", () => {
    expect(arohSidebar(visibleSections(null, true), home)).toEqual([]);
  });

  it("keeps a held pane that the list does not name, after the named ones", () => {
    // The preview flag restores every pane. None may vanish from the sidebar.
    const sections = visibleSections(ALL, true, true);
    const groups = arohSidebar(sections, home);
    const personal = groups.find((g) => g.id === "personal")!.items.map((p) => p.href);
    expect(personal.slice(0, 4)).toEqual(["/", "/email", "/calendar", "/artifacts"]);
    expect(personal).toContain("/tasks");
    // A Center's landing page has team `across`, so it follows Knowledge in Apps.
    const apps = groups.find((g) => g.id === "apps")!.items.map((p) => p.href);
    expect(apps.slice(0, 4)).toEqual(["/projects", "/crm", "/people", "/knowledge"]);
    expect(apps.some((h) => h.startsWith("/centers/"))).toBe(true);
    // Each sidebar door that is not an Admin pane shows once.
    const doors = sections
      .flatMap((s) => s.items)
      .filter((p) => (p.door ?? "sidebar") === "sidebar" && p.team !== "admin")
      .map((p) => p.href);
    const shown = groups.flatMap((g) => g.items.map((p) => p.href)).filter((h) => h !== "/");
    expect([...shown].sort()).toEqual([...doors].sort());
  });

  it("puts a pane of an unknown team in Apps, so it still renders", () => {
    const odd: NavPane = { href: "/odd", label: "Odd", icon: "Box", note: "", team: "finance", launch: "live" };
    const groups = arohSidebar([{ id: "x", label: "X", items: [odd] }], home);
    expect(shape(groups)).toEqual([["personal", ["/"]], ["apps", ["/odd"]]]);
  });

  it("names Home as the page names it", () => {
    expect(arohSidebar(visibleSections(ALL, true), homePane(true))[0].items[0].label).toBe("My Day");
    expect(arohSidebar(visibleSections(ALL, true), homePane(false))[0].items[0]).toBe(HOME_PANE);
  });

  it("orders only hrefs that are panes, or Home", () => {
    const paneHrefs = new Set(PANES.map((p) => p.href));
    for (const href of AROH_GROUPS.flatMap((g) => g.order)) {
      expect(href === "/" || paneHrefs.has(href)).toBe(true);
    }
  });
});

describe("the Aroh Settings holds the Admin apps the member holds", () => {
  it("for an admin: the four Admin apps, in nav.ts order", () => {
    expect(settingsLinks(visibleSections(ALL, true)).map((l) => l.href)).toEqual([
      "/approvals",
      "/settings/organization",
      "/settings/appearance",
      "/integrations",
    ]);
  });

  it("for a member: no Organisation, because hiding follows the grant", () => {
    expect(settingsLinks(visibleSections(ALL, false)).map((l) => l.href)).not.toContain("/settings/organization");
  });

  it("for a member with no grant: Appearance and Integrations, which no grant gates", () => {
    expect(settingsLinks(visibleSections([], false)).map((l) => l.href)).toEqual(["/settings/appearance", "/integrations"]);
  });

  it("adds Assistant settings and Agents only when their switch is on", () => {
    const all = visibleSections(ALL, true);
    expect(settingsLinks(all, { assistant: true, agents: true }).slice(-2)).toEqual([ASSISTANT_LINK, AGENTS_LINK]);
    expect(settingsLinks(all).map((l) => l.href)).not.toContain(ASSISTANT_LINK.href);
  });

  it("for an unresolved viewer: nothing", () => {
    expect(settingsLinks(visibleSections(null, true), { assistant: true })).toEqual([]);
  });

  it("points at the route of the Settings area", () => {
    expect(AROH_SETTINGS_HREF).toBe("/settings");
  });

  it("with the sidebar, gives every sidebar door one place: no app is lost", () => {
    const sections = visibleSections(ALL, true);
    const doors = sections.flatMap((s) => s.items).filter((p) => (p.door ?? "sidebar") === "sidebar").map((p) => p.href);
    const placed = [
      ...arohSidebar(sections, homePane(false)).flatMap((g) => g.items.map((p) => p.href)).filter((h) => h !== "/"),
      ...settingsLinks(sections).map((l) => l.href),
    ];
    expect([...placed].sort()).toEqual([...doors].sort());
  });
});

describe("the Aroh member menu", () => {
  const all = visibleSections(ALL, true);
  const kinds = (groups: ReturnType<typeof accountMenu>) =>
    groups.map((g) => [g.id, g.items.map((i) => (i.kind === "link" ? i.href : i.kind))]);

  it("holds My Profile, the colour mode and Sign Out", () => {
    expect(kinds(accountMenu(all, { layout: false, switcher: false, others: 0, aroh: true }))).toEqual([
      ["current", ["current"]],
      ["you", ["/people/me", "colour-mode"]],
      ["sign-out", ["sign-out"]],
    ]);
  });

  it("holds no settings page and no signature, with every switch on", () => {
    const menu = accountMenu(all, { layout: true, switcher: false, others: 0, assistant: true, agents: true, aroh: true });
    const items = menu.flatMap((g) => g.items);
    expect(items.some((i) => i.kind === "link" && i.href !== "/people/me")).toBe(false);
    expect(items.some((i) => i.kind === "brand")).toBe(false);
    expect(items).not.toContainEqual(CHANGE_LAYOUT_ITEM);
  });

  it("keeps the accounts, because the switcher has no other door", () => {
    expect(kinds(accountMenu(all, { layout: false, switcher: true, others: 2, aroh: true }))).toEqual([
      ["current", ["current"]],
      ["accounts", ["others", "add-account"]],
      ["you", ["/people/me", "colour-mode"]],
      ["sign-out", ["sign-out", "sign-out-all"]],
    ]);
  });

  it("keeps the tour while the guide is on for the organization", () => {
    const menu = accountMenu(all, { layout: false, switcher: false, others: 0, tour: true, aroh: true });
    expect(menu.find((g) => g.id === "you")!.items).toContainEqual(TAKE_TOUR_ITEM);
  });

  it("for a member with no organization: the account and sign-out only", () => {
    expect(kinds(accountMenu([], { layout: false, switcher: false, others: 0, pages: false, aroh: true }))).toEqual([
      ["current", ["current"]],
      ["sign-out", ["sign-out"]],
    ]);
  });

  it("without the Aroh shell, the menu is the menu it was", () => {
    const opts = { layout: true, switcher: true, others: 1, assistant: true, agents: true, tour: true };
    expect(accountMenu(all, { ...opts, aroh: false })).toEqual(accountMenu(all, opts));
  });
});
