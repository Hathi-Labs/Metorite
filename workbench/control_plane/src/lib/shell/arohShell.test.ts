/**
 * The Aroh shell (AROH-10d, task 6048, `project-docs/specs/aroh_look.md`
 * §8.1 and §8.5): the sidebar, the member row, the header and the phone
 * drawer of an Aroh build.
 *
 * What this file fences:
 *
 * 1. **One switch.** Each layout difference reads `arohLook()` of
 *    `lib/brand.ts`. No shell file checks the brand a second way.
 * 2. **A Metorite build is unchanged.** Without the switch, a row, a group
 *    and the bell draw the marks they drew before.
 * 3. **The look turns on no flag.** The header's search and bell still need
 *    `NEXT_PUBLIC_SHELL_BAR` and `NEXT_PUBLIC_SHELL_DOCK`
 *    (`navigation_shell.md` §13.1, task 6052).
 * 4. **The shell stays one seam.** The Aroh header adds no key handler and no
 *    palette. The member row is `AccountFoot`, and the Settings row opens the
 *    Settings area of `settingsArea.ts` (AROH-10g).
 *
 * The model of the sidebar's groups and of the member menu is fenced in
 * `shellNav.test.ts`.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { headBox } from "@/components/AccountSwitcher";
import { AROH_ICON_STROKE, AROH_NAV_LABEL, NavLink, NavSectionBlock, arohIconTone, arohLabelWeight, arohRowTone } from "@/components/Sidebar";
import { MAIN_CONTENT_ID, SkipToContent } from "@/lib/shell/skipLink";
import { arohLook, brandFor } from "@/lib/brand";
import { PANES, visibleSections, type NavPane, type NavSection } from "@/lib/nav";
import { settingsAreaGroups } from "@/lib/shell/settingsArea";
import { AGENTS_LINK, ASSISTANT_LINK, arohAccountMenu } from "@/lib/shell/shellNav";
import { settingsAreaLinks } from "@/lib/shell/useSettingsArea";

import { ArohBarRow, arohShortcut } from "./ShellBar";
import { BellButton } from "./ShellBell";

const SRC = fileURLToPath(new URL("../..", import.meta.url));
const read = (rel: string) => readFileSync(join(SRC, rel), "utf8");
/** The source with its comments removed, so a comment cannot satisfy a fence. */
const code = (text: string) =>
  text
    .replace(/\{\/\*[\s\S]*?\*\/\}/g, "")
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/^\s*\/\/.*$/gm, "");

const SIDEBAR = code(read("components/Sidebar.tsx"));
const APP_SHELL = code(read("components/AppShell.tsx"));
const SHELL_BAR = code(read("lib/shell/ShellBar.tsx"));
const SWITCHER = code(read("components/AccountSwitcher.tsx"));

const projects: NavPane = {
  href: "/projects",
  label: "Projects",
  icon: "FolderKanban",
  note: "The company board",
  team: "across",
} as NavPane;
const crm: NavPane = { href: "/crm", label: "CRM", icon: "BarChart3", note: "Pipeline", team: "across" } as NavPane;
const group: NavSection = { id: "apps", label: "Apps", items: [projects, crm] };

const row = (props: { aroh?: boolean; pathname: string; collapsed?: boolean }) =>
  renderToStaticMarkup(
    createElement(NavLink, {
      pane: projects,
      pathname: props.pathname,
      collapsed: props.collapsed,
      onNavigate: () => {},
      shellNav: true,
      aroh: props.aroh,
    }),
  );

describe("one switch: the look", () => {
  it("is the Aroh brand's, and no other build's", () => {
    expect(arohLook(brandFor("aroh"))).toBe(true);
    for (const raw of ["metorite", "", "arroh", undefined]) expect(arohLook(brandFor(raw))).toBe(false);
  });

  it("is the one way a shell file reads the brand", () => {
    for (const src of [SIDEBAR, APP_SHELL, SHELL_BAR]) {
      expect(src).toContain('import { arohLook } from "@/lib/brand";');
      expect(src).not.toMatch(/\bbrand\(\)|key === "aroh"|NEXT_PUBLIC_BRAND|BRAND_ATTRIBUTE/);
    }
    // The account file takes the placement from its caller. Its one read of
    // the brand is the indent under the lockup of the phone drawer (AROH-10c),
    // and that read goes through the same helper.
    expect(SWITCHER).not.toMatch(/\bbrand\(\)|key === "aroh"|NEXT_PUBLIC_BRAND/);
    expect(SWITCHER.match(/arohLook\(\)/g) ?? []).toHaveLength(1);
    expect(SWITCHER).toMatch(/branding\?\.logo \|\| arohLook\(\) \? "" : "pl-\[38px\]"/);
  });

  it("turns on no flag: the shell flags read no brand", () => {
    for (const rel of ["lib/shell/registry.ts", "lib/shell/dockFlag.ts", "lib/shell/chatFlag.ts"]) {
      expect(code(read(rel)), rel).not.toMatch(/arohLook|@\/lib\/brand|key === "aroh"/);
    }
    const nav = code(read("lib/shell/shellNav.ts"));
    const navOn = nav.slice(nav.indexOf("export function shellNavOn"), nav.indexOf("export function desktopFrame"));
    expect(navOn.length).toBeGreaterThan(0);
    expect(navOn).not.toMatch(/arohLook|brand/);
    // The header is still behind the bar flag, and the bell behind the dock flag.
    expect(APP_SHELL).toMatch(/const frame = desktopFrame\(shellBarOn\(\), navOn\);/);
    expect(SHELL_BAR).toMatch(/bell=\{dockOn \? <ShellBell dot className=\{AROH_ROUND\} \/> : null\}/);
  });
});

describe("the Aroh row (§8.1)", () => {
  it("the open app: a soft fill of the accent, a 3 px bar and an icon in the accent", () => {
    const html = row({ aroh: true, pathname: "/projects" });
    expect(html).toContain('aria-current="page"');
    // The fill is a gradient of the accent token, strong at the bar.
    expect(html).toContain("bg-gradient-to-r from-primary/25 to-primary/10");
    expect(html).toContain("before:w-[3px]");
    expect(html).toContain("before:bg-primary");
    // The icon and the label take the active ink of the brand layer
    // (AROH-10b, decision 18), and the label its active weight (decision 21).
    expect(html).toMatch(/<svg[^>]*class="[^"]*text-\[color:var\(--aroh-active-ink\)\]/);
    expect(html).toMatch(/<a[^>]*class="[^"]*text-\[color:var\(--aroh-active-ink\)\]/);
    expect(html).toContain("[font-weight:var(--aroh-active-weight)]");
    // This slice writes no colour value of its own.
    expect(SIDEBAR).not.toMatch(/#[0-9a-f]{6}\b/i);
  });

  it("every other app: no fill, no bar, and an icon in the row's own ink", () => {
    const html = row({ aroh: true, pathname: "/crm" });
    expect(html).not.toContain("aria-current");
    expect(html).not.toContain("from-primary/25");
    expect(html).not.toContain("before:w-[3px]");
    expect(html).toMatch(/<svg[^>]*class="[^"]*\btext-sidebar-foreground\/80/);
  });

  it("draws a 20 px icon at the one stroke, open or folded", () => {
    expect(AROH_ICON_STROKE).toBe(1.75);
    for (const collapsed of [false, true]) {
      const html = row({ aroh: true, pathname: "/projects", collapsed });
      expect(html).toMatch(/<svg[^>]*width="20"[^>]*height="20"/);
      expect(html).toMatch(/<svg[^>]*stroke-width="1.75"/);
    }
  });

  it("has one line: the note is the hover text, never a line under the name", () => {
    const html = row({ aroh: true, pathname: "/crm" });
    expect(html).toContain('title="The company board"');
    expect(html).not.toContain(">The company board<");
  });

  it("has no outline in the accent (§6)", () => {
    for (const tone of [arohRowTone(true), arohRowTone(false), arohIconTone(true), arohIconTone(false)]) {
      expect(tone).not.toMatch(/\b(border|ring|outline)-primary\b/);
    }
  });

  it("uses tokens only, so a member's accent recolours it", () => {
    for (const tone of [arohRowTone(true), arohRowTone(false)]) expect(tone).not.toMatch(/#[0-9a-fA-F]{3,8}\b|rgb\(|emerald|green/);
  });
});

describe("the Aroh group (§8.1)", () => {
  const block = (aroh: boolean) =>
    renderToStaticMarkup(
      createElement(NavSectionBlock, {
        section: group,
        pathname: "/projects",
        collapsed: false,
        folded: false,
        onToggle: () => {},
        onNavigate: () => {},
        shellNav: true,
        aroh,
      }),
    );

  it("has a plain cap in small capitals, and never folds", () => {
    const html = block(true);
    expect(html).toMatch(/<div data-aroh-cap="" class="[^"]*\buppercase\b[^"]*">Apps<\/div>/);
    expect(html).not.toContain("<button");
    expect(html).not.toContain("data-nav-heading");
    expect(html).toContain('data-nav-section="apps"');
  });

  it("the sidebar never folds an Aroh group", () => {
    expect(SIDEBAR).toMatch(/folded=\{aroh \? false : isFolded\(foldedSections, section\.id, holdsCurrent\)\}/);
  });
});

describe("a Metorite build is unchanged", () => {
  it("a row keeps its own marks, and takes none of the Aroh ones", () => {
    for (const collapsed of [false, true]) {
      const html = row({ pathname: "/projects", collapsed });
      expect(html).toContain("glass:bg-sidebar-accent");
      expect(html).not.toMatch(/aria-current|before:w-\[3px\]|stroke-width="1\.75"|rounded-xl/);
    }
    expect(row({ aroh: false, pathname: "/projects" })).toBe(row({ pathname: "/projects" }));
  });

  it("a group keeps its fold button", () => {
    const html = renderToStaticMarkup(
      createElement(NavSectionBlock, {
        section: group,
        pathname: "/projects",
        collapsed: false,
        folded: false,
        onToggle: () => {},
        onNavigate: () => {},
        shellNav: true,
      }),
    );
    expect(html).toMatch(/<button[^>]*data-nav-heading=""/);
    expect(html).not.toContain("data-aroh-cap");
  });

  it("the sidebar draws each Aroh part only behind the switch", () => {
    expect(SIDEBAR).toMatch(/const aroh = arohLook\(\);\s*const navOn = shellNav && !aroh;/);
    expect(SIDEBAR).toMatch(/\{aroh \? <MemberRow collapsed=\{collapsed\} sections=\{sections\} \/> : null\}/);
    expect(SIDEBAR).toMatch(/\{aroh \? \(\s*<ArohSettingsFoot /);
    expect(SIDEBAR.match(/<MemberRow\b/g) ?? []).toHaveLength(1);
    expect(SIDEBAR.match(/<ArohSettingsFoot\b/g) ?? []).toHaveLength(1);
    expect(SIDEBAR).toMatch(/data-sidebar-look=\{aroh \? "aroh" : undefined\}/);
  });

  it("the bell keeps its count badge", () => {
    const html = renderToStaticMarkup(createElement(BellButton, { count: 3, open: false, onOpen: () => {} }));
    expect(html).not.toContain("data-shell-bell-dot");
    expect(html).toContain(">3<");
  });

  it("the header row of a Metorite build is `ShellBarRow`, behind the same flags as before", () => {
    expect(SHELL_BAR).toMatch(/\{bar && row && !aroh \? \(\s*<ShellBarRow/);
    expect(SHELL_BAR.match(/<ShellBarRow\b/g) ?? []).toHaveLength(1);
  });
});

describe("the Aroh header (§8.1)", () => {
  const zone = (name: string) => createElement("i", { "data-zone": name });

  it("holds the wide search, the bell and the colour mode switch, and nothing else", () => {
    const html = renderToStaticMarkup(
      createElement(ArohBarRow, { onOpen: () => {}, bell: zone("bell"), mode: zone("mode") }),
    );
    expect(html).toMatch(/^<header data-shell-bar="true" data-shell-bar-look="aroh"/);
    expect(html).toContain("Search anything…");
    // The badge is a separate mark. The server draws "Ctrl+K", and the
    // browser corrects it from the platform (decision 22).
    expect(html).toMatch(/<kbd data-shell-search-keys="" aria-hidden="true"[^>]*>Ctrl\+K<\/kbd>/);
    expect(html).toContain('aria-keyshortcuts="Control+K"');
    expect(html).toMatch(/<button[^>]*aria-haspopup="dialog"[^>]*data-shell-search=""/);
    expect(html).toMatch(/<i data-zone="bell"><\/i><i data-zone="mode"><\/i><\/div><\/header>$/);
    // One button (the search) and the two zones. No chip, no other control.
    expect(html.match(/<button\b/g) ?? []).toHaveLength(1);
    expect(html.match(/data-zone=/g) ?? []).toHaveLength(2);
  });

  it("takes only the shell's own parts: no app can fill it", () => {
    const props = SHELL_BAR.match(/export function ArohBarRow\(\{([^}]*)\}/)?.[1] ?? "";
    expect(props.split(",").map((p) => p.trim()).filter(Boolean).sort()).toEqual([
      "assistant", "bell", "lead", "mode", "onOpen", "phone = false",
    ]);
  });

  it("opens the one palette: no key handler and no palette of its own", () => {
    const rowSrc = SHELL_BAR.slice(SHELL_BAR.indexOf("export function ArohBarRow"));
    expect(rowSrc).not.toMatch(/addEventListener|<CommandBar|onKeyDown|metaKey|ctrlKey/);
    // The one listener and the one palette stay in `ShellFrame`.
    expect(SHELL_BAR.match(/window\.addEventListener\("keydown"/g) ?? []).toHaveLength(1);
    expect(SHELL_BAR.match(/<CommandBar\b/g) ?? []).toHaveLength(1);
    expect(SHELL_BAR).toMatch(/<ArohBarRow\s+onOpen=\{\(\) => openWith\(""\)\}/);
    expect(SHELL_BAR.match(/<ArohBarRow\b/g) ?? []).toHaveLength(1);
    // No other file mounts the row.
    for (const src of [SIDEBAR, APP_SHELL]) expect(src).not.toContain("ArohBarRow");
  });

  // AROH-10j (task 6216): the one assistant's button, with the chat flag on.
  // Still no activity control and no one field: the search opens the palette.
  it("draws the assistant button with the chat on, and no activity control or field", () => {
    const mount = SHELL_BAR.slice(SHELL_BAR.indexOf("<ArohBarRow"), SHELL_BAR.indexOf("{children}"));
    expect(mount).toMatch(/assistant=\{chatOn \? <ShellAssistantButton aroh \/> : null\}/);
    expect(mount).not.toMatch(/ActivityControl|AskField/);
    const row = SHELL_BAR.slice(SHELL_BAR.indexOf("export function ArohBarRow"));
    expect(row).toMatch(/\{assistant\}\s*\{bell\}\s*\{mode\}/);
  });

  it("the bell shows a live dot in the accent, and its name still says the count", () => {
    const html = renderToStaticMarkup(createElement(BellButton, { count: 3, open: false, onOpen: () => {}, dot: true }));
    expect(html).toMatch(/<span aria-hidden="true" data-shell-bell-dot="" class="[^"]*\bbg-primary\b/);
    expect(html).not.toContain(">3<");
    expect(html).toMatch(/aria-label="[^"]*3[^"]*"/);
    expect(html).toMatch(/<svg[^>]*stroke-width="1.75"/);
  });

  it("the bell shows no dot when nothing waits", () => {
    for (const count of [0, undefined]) {
      const html = renderToStaticMarkup(createElement(BellButton, { count, open: false, onOpen: () => {}, dot: true }));
      expect(html).not.toContain("data-shell-bell-dot");
    }
  });
});

describe("the phone (§8.5)", () => {
  it("the header is the lockup, a search icon, the bell and the switch", () => {
    const html = renderToStaticMarkup(
      createElement(ArohBarRow, {
        onOpen: () => {},
        phone: true,
        lead: createElement("i", { "data-zone": "lockup" }),
        bell: createElement("i", { "data-zone": "bell" }),
        mode: createElement("i", { "data-zone": "mode" }),
      }),
    );
    expect(html).toMatch(/^<header data-shell-bar="true" data-shell-bar-look="aroh-phone"/);
    expect(html).toMatch(/<button[^>]*aria-label="Search anything"[^>]*data-shell-search=""/);
    expect(html).not.toContain("Ctrl + K");
    expect(html.indexOf('data-zone="lockup"')).toBeLessThan(html.indexOf("data-shell-search"));
    expect(html).toMatch(/<i data-zone="bell"><\/i><i data-zone="mode"><\/i><\/header>$/);
  });

  it("the Menu drawer is the sidebar, at the left edge, in an Aroh build only", () => {
    expect(APP_SHELL).toMatch(/const sideDrawer = aroh && drawerKind === "menu";/);
    expect(APP_SHELL).toMatch(/data-drawer=\{sideDrawer \? "side" : "sheet"\}/);
    expect(APP_SHELL).toMatch(/const menuContent = aroh \? arohMenu : \(/);
  });

  it("the drawer draws the sidebar's own parts, never a copy", () => {
    const drawer = APP_SHELL.slice(APP_SHELL.indexOf("const arohMenu = ("), APP_SHELL.indexOf("const menuContent = "));
    expect(drawer).toMatch(/<MemberRow collapsed=\{false\} sections=\{navSections\} \/>/);
    expect(drawer).toMatch(/<NavSectionBlock\b[\s\S]*?\baroh\b/);
    expect(drawer).toMatch(/<ArohSettingsFoot\s+collapsed=\{false\}\s+active=\{inSettingsArea\(pathname\)\}/);
    expect(APP_SHELL).toMatch(/aroh\s*\? arohSidebar\(navSections, home\)/);
  });

  // Review of AROH-10d: `activityControl.test.ts` rule 7 reads the Metorite
  // drawer only. The Aroh drawer keeps the same door to the run panel.
  // Task 6144 (Vijay, 2026-12-12): the door sits flat beside Settings in the
  // foot, so the head row keeps its width for the organization name.
  it("the drawer keeps the activity control in the foot, and the bell when the phone has no header", () => {
    const drawer = APP_SHELL.slice(APP_SHELL.indexOf("const arohMenu = ("), APP_SHELL.indexOf("const menuContent = "));
    expect(drawer.split("<ActivityControl").length - 1).toBe(1);
    expect(drawer).toMatch(/<ActivityControl onBeforeOpen=\{close\} className=\{AROH_FOOT_DOOR\} \/>\s*<\/>\s*\}/);
    expect(drawer.indexOf("<ActivityControl")).toBeGreaterThan(drawer.indexOf("<ArohSettingsFoot"));
    expect(drawer.indexOf("<ActivityControl")).toBeGreaterThan(drawer.indexOf("</nav>"));
    expect(drawer).toMatch(/\{dockOn && !shellBarOn\(\) \? <ShellBell onBeforeOpen=\{close\}/);
    // The door is flat: no raised disc of the glass chrome.
    expect(APP_SHELL).toMatch(/const AROH_FOOT_DOOR =\s*"h-10 w-10 shrink-0 glass:bg-transparent! glass:shadow-none! glass:backdrop-blur-none!";/);
  });

  // Task 6144: the desktop sidebar draws the foot with no aside, so its
  // Settings row keeps the markup it had.
  it("the foot draws the aside only when a caller passes one", () => {
    const foot = SIDEBAR.slice(SIDEBAR.indexOf("export function ArohSettingsFoot"), SIDEBAR.indexOf("function AddAppsRow"));
    expect(foot).toMatch(/\{aside \? \(\s*<div className="flex items-center gap-2">\s*<div className="min-w-0 flex-1">\{settings\}<\/div>\s*\{aside\}\s*<\/div>\s*\) : \(\s*settings\s*\)\}/);
    expect(SIDEBAR).toMatch(/<ArohSettingsFoot collapsed=\{collapsed\} active=\{inSettingsArea\(pathname\)\} onNavigate=\{armFold\} \/>/);
  });

  it("the page change closes the Menu drawer with no ref write in render", () => {
    expect(APP_SHELL).toMatch(/if \(aroh && drawerKind === "menu"\) setDrawerOpen\(false\);/);
    expect(APP_SHELL).not.toMatch(/drawerKindRef/);
  });
});

describe("the frame", () => {
  it("an Aroh build never takes the `full` frame, with the nav flag on or off", () => {
    expect(APP_SHELL).toMatch(/const \[navOn\] = useState\(\(\) => shellNavOn\(\) && !arohLook\(\)\);/);
  });

  // AROH-10j (task 6216, `aroh_look.md` §8.1): an Aroh build reads the chat
  // flag as Metorite does. It has the ⌘J key, and no one field.
  it("an Aroh frame reads the chat flag itself, and keeps the palette search", () => {
    expect(SHELL_BAR).toMatch(/const \[chatOn\] = useState\(\(\) => shellChatOn\(\)\);/);
    expect(SHELL_BAR).toContain("const unified = chatOn && bar && !aroh;");
    expect(SHELL_BAR).not.toMatch(/shellChatOn\(\) && !arohLook\(\)/);
  });

  // One answer on the desktop and on the phone: both frames read the flag
  // with no mask, and the Aroh `column` frame mounts the one dock.
  it("the phone frame and the desktop frame read the chat flag the same way", () => {
    expect(APP_SHELL.match(/const \[chatOn\] = useState\(\(\) => shellChatOn\(\)\);/g) ?? []).toHaveLength(2);
    expect(APP_SHELL).not.toMatch(/shellChatOn\(\) && !arohLook\(\)/);
    const column = APP_SHELL.slice(APP_SHELL.indexOf('frame === "column" ?'), APP_SHELL.indexOf('frame === "classic" ?'));
    expect(column).toMatch(/\{chatOn && aroh \? \(\s*<div className="flex min-h-0 min-w-0 flex-1">\s*<AssistantWorkArea assistant=\{<AssistantDock \/>\}>/);
    expect(APP_SHELL.match(/<AssistantWorkArea\b/g) ?? []).toHaveLength(2);
  });

  it("the Aroh drawer foot has the assistant's door, beside the run panel's", () => {
    const drawer = APP_SHELL.slice(APP_SHELL.indexOf("const arohMenu = ("), APP_SHELL.indexOf("const menuContent = "));
    expect(drawer).toMatch(/\{chatOn \? \(\s*<Button[\s\S]*?openAssistant\(\{ mode: "full" \}\)[\s\S]*?data-aroh-assistant-door=""\s*className=\{AROH_FOOT_DOOR\}/);
    expect(drawer.indexOf("data-aroh-assistant-door")).toBeLessThan(drawer.indexOf("<ActivityControl"));
  });

  // `navNeeds.test.ts` pins the two calls. This case pins that both read the
  // flag itself, so an Aroh desktop and an Aroh phone show the same counts.
  it("the needs counts read the same nav flag on the desktop and on the phone", () => {
    expect(SIDEBAR).toMatch(/const navOn = shellNav && !aroh;/);
    expect(APP_SHELL).toMatch(/const \[shellNav\] = useState\(\(\) => shellNavOn\(\)\);\s*const navOn = shellNav && !aroh;/);
    expect(APP_SHELL).toMatch(/useShellPending\(navOn && shell\.loading\)/);
  });

  // The Aroh header is 64px high. The `end` panels hang under it. The Modal
  // reads a mark that the header sets, and no brand and no shell flag.
  it("a panel at the end placement hangs under the Aroh header, and under the shell bar elsewhere", () => {
    const modal = code(read("components/ui/Modal.tsx"));
    expect(SHELL_BAR).toMatch(/data-shell-bar-look="aroh" className="flex h-16 /);
    expect(modal).toMatch(/const END_LOW = "items-start justify-end p-2 pt-16";/);
    expect(modal).toMatch(/end: "items-start justify-end p-2 pt-12",/);
    expect(modal).toMatch(/placement === "end" && endLow\(\) \? END_LOW : PLACEMENT\[placement\]/);
    expect(modal).not.toMatch(/arohLook|shellBarOn/);
    // Only the desktop row of the Aroh header sets the mark, while it is mounted.
    const row = SHELL_BAR.slice(SHELL_BAR.indexOf("export function ArohBarRow("));
    expect(row).toMatch(/if \(phone\) return;\s*const root = document\.documentElement;\s*root\.setAttribute\(END_LOW_ATTRIBUTE, ""\);\s*return \(\) => root\.removeAttribute\(END_LOW_ATTRIBUTE\);/);
    expect(SHELL_BAR.match(/END_LOW_ATTRIBUTE/g) ?? []).toHaveLength(3);
    // The effect comes before the early return of the phone form, so the
    // order of the hooks is the same in both forms.
    expect(row.indexOf("useEffect(")).toBeGreaterThan(-1);
    expect(row.indexOf("useEffect(")).toBeLessThan(row.indexOf("if (phone) {"));
  });

  it("the mode switch holds its size before it mounts, so the bell does not move", () => {
    const toggle = code(read("components/ThemeToggle.tsx"));
    expect(toggle).toMatch(/className=\{className \? `rounded-lg p-1\.5 text-muted-foreground \$\{centre\} \$\{className\}` : "rounded-lg p-1\.5 text-muted-foreground"\}/);
    expect(toggle).toMatch(/<div style=\{\{ width: iconSize, height: iconSize \}\} \/>/);
  });
});

describe("the glyph of the mode switch (task 6048, review of 2026-12-11)", () => {
  const toggle = code(read("components/ThemeToggle.tsx"));

  it("is centred in a shaped control, and only there", () => {
    // `layout=""` made the button inline-block, so the 20 px glyph sat at the
    // top left of the 40 px circle of the Aroh header.
    expect(toggle).toMatch(/const CENTRE = "inline-flex items-center justify-center";/);
    expect(toggle).toMatch(/const centre = className \? CENTRE : "";/);
    expect(toggle).toMatch(/<Button variant="ghost" size="icon-sm" layout=\{centre\}/);
    expect(toggle).not.toMatch(/size="icon-sm" layout=""/);
  });

  it("keeps the layout of the caller that passes no class (a Metorite build)", () => {
    // With no `className`, `centre` is "", which is the old `layout=""`.
    expect(toggle).toMatch(/: "rounded-lg p-1\.5 text-muted-foreground"\}/);
    for (const src of [SIDEBAR, SWITCHER]) expect(src).toMatch(/<ThemeToggle \/>/);
  });
});

describe("the member row (§8.1)", () => {
  it("is `AccountFoot` at its head placement, with one caller", () => {
    expect(SWITCHER).toMatch(
      /export function MemberRow\([^)]*\) \{\s*return <AccountFoot collapsed=\{collapsed\} sections=\{sections\} layout=\{false\} placement="head" \/>;\s*\}/,
    );
    expect(SWITCHER.match(/placement="head"/g) ?? []).toHaveLength(1);
    for (const src of [SIDEBAR, APP_SHELL]) expect(src).not.toMatch(/placement="head"/);
  });

  it("draws its menu from `arohAccountMenu`, and the foot's from `accountMenu`", () => {
    expect(SWITCHER).toMatch(/const groups = aroh\s*\? arohAccountMenu\(sections, \{ switcher: accounts\.enabled, others: others\.length, pages, tour \}\)\s*: accountMenu\(/);
  });

  it("says Online beside a dot in the accent", () => {
    const head = SWITCHER.slice(SWITCHER.indexOf("export function AccountFoot("), SWITCHER.indexOf("function AccountFootMenu"));
    expect(head).toMatch(/data-account-online=""[\s\S]*?bg-primary[\s\S]*?Online/);
  });

  it("opens its menu under the trigger, capped by the room below it, less 8px", () => {
    const b = headBox({ left: 12, bottom: 140 }, 600);
    expect(b).toEqual({ left: 12, top: 146, maxHeight: 446 });
    // Its bottom edge is 8px above the window's bottom.
    expect(b.top + b.maxHeight).toBe(592);
    expect(headBox({ left: 2, bottom: 598 }, 600)).toEqual({ left: 8, top: 604, maxHeight: 0 });
    expect(SWITCHER).toMatch(/style=\{\{ left: below\.left, top: below\.top, maxHeight: below\.maxHeight \}\}/);
    expect(SWITCHER.match(/setBelow\(headBox\(r, roomBelow\(\)\)\)/g) ?? []).toHaveLength(2);
  });

  // Review of AROH-10d. The phone's bottom bar paints above the Menu drawer.
  it("on a phone the room below ends at the bottom bar, so Sign Out stays in reach", () => {
    const room = SWITCHER.slice(SWITCHER.indexOf("function roomBelow()"), SWITCHER.indexOf("export function headBox"));
    // The one read of the bar, `phoneBarTop` of `ui/AnchoredPanel.tsx`.
    expect(room).toMatch(/return phoneBarTop\(\) \?\? window\.innerHeight;/);
    expect(SWITCHER).not.toMatch(/data-phone-nav-bar/);
    expect(APP_SHELL).toMatch(/<div data-phone-nav-bar=""/);
  });

  // The verifier measured 1.71 : 1 in dark mode with the mark on. The design
  // refresh sets the heading ink on `[data-account-avatar]`.
  it("the avatar keeps the text colour of the primary fill: it carries no refresh mark", () => {
    const avatar = SWITCHER.slice(SWITCHER.indexOf("function Avatar("), SWITCHER.indexOf("{...(DESIGN_REFRESH ?"));
    const brandForm = avatar.slice(avatar.indexOf("if (brand) {"));
    expect(brandForm).toMatch(/bg-primary font-semibold text-primary-foreground/);
    // The second verifier: the 44px size is the brand form's own. The `lg`
    // box of the Metorite account panel and menu stays 40px.
    expect(avatar).toMatch(/size === "lg"\s*\? "h-10 w-10 text-base"/);
    expect(brandForm).toMatch(/\$\{size === "lg" \? "h-11 w-11 text-base" : box\}/);
    // Two callers ask for the brand form: the member row at the head
    // placement, and the current account in the menu of that row.
    expect(SWITCHER.match(/\sbrand=/g) ?? []).toHaveLength(2);
    expect(SWITCHER).toMatch(/brand=\{head\}/);
    expect(SWITCHER).toMatch(/size="lg" brand=\{aroh\}/);
    expect(brandForm.slice(0, brandForm.indexOf("return (", brandForm.indexOf("return (") + 1))).not.toMatch(/data-account-avatar/);
  });

  it("its name starts with the text that the member sees", () => {
    expect(SWITCHER).toMatch(/aria-label=\{head \? `\$\{name \?\? active\.email\}, Online\. Account menu` : `Account and settings: \$\{active\.email\}`\}/);
  });
});

describe("Settings in the foot (§8.1, §8.4)", () => {
  it("opens the Settings area of AROH-10g, and is the open row on each of its pages", () => {
    const foot = SIDEBAR.slice(SIDEBAR.indexOf("export function ArohSettingsFoot"), SIDEBAR.indexOf("function AddAppsRow"));
    expect(foot).toMatch(/href=\{SETTINGS_AREA_HREF\}/);
    expect(foot).toMatch(/aria-current=\{active \? "page" : undefined\}/);
    expect(SIDEBAR).toMatch(/active=\{inSettingsArea\(pathname\)\}/);
    expect(SIDEBAR).toContain('import { SETTINGS_AREA_HREF, SETTINGS_AREA_LABEL, inSettingsArea } from "@/lib/shell/settingsArea";');
  });

  // Review of AROH-10d. The Aroh member menu holds My Profile, the mode and
  // Sign Out only. "Agents" is under an admin-only page, so a member who is
  // not an admin needs its door in the area (AROH-10g, the More group).
  it("gives a member who is not an admin a door to each page that left the member menu", () => {
    const held = PANES.map((p) => p.feature).filter((f): f is string => !!f);
    const member = visibleSections(held, false);
    const menu = arohAccountMenu(member, { switcher: false, others: 0 });
    const inMenu = menu.flatMap((g) => g.items.map((i) => (i.kind === "link" ? i.href : null)));
    const area = settingsAreaGroups(member, settingsAreaLinks({ assistant: true, agents: true }));
    const inArea = area.flatMap((g) => g.rows.map((r) => r.href));
    for (const link of [ASSISTANT_LINK, AGENTS_LINK]) {
      expect(inMenu).not.toContain(link.href);
      expect(inArea).toContain(link.href);
    }
  });

  it("makes the lockup larger only in the open Aroh sidebar", () => {
    // The folded rail clips the head to 24px (`[data-head-brand]` in
    // globals.css), so a larger mark there loses its right edge. A Metorite
    // build keeps 24px in both states.
    expect(SIDEBAR).toContain("height={aroh && !collapsed ? 28 : 24}");
    expect(SIDEBAR).not.toMatch(/height=\{aroh \? /);
  });

  it("draws the Aroh bell as a plain ring, and leaves the Metorite bell its chrome", () => {
    const bell = code(read("lib/shell/ShellBell.tsx"));
    expect(bell).toContain(
      "className={dot ? `relative ${className}` : `relative glass:glass-chrome glass:glass-press glass:rounded-full ${className}`}",
    );
  });

  it("sits above the hill of the brand layer, and draws no account", () => {
    const foot = SIDEBAR.slice(SIDEBAR.indexOf("export function ArohSettingsFoot"), SIDEBAR.indexOf("function AddAppsRow"));
    expect(foot).toContain("aroh-sidebar-hill");
    // Only the open sidebar draws the hill. In the 56px rail it is a spike.
    expect(foot).toContain('collapsed ? "flex flex-col p-2" : "aroh-sidebar-hill px-3 pt-3 pb-14"');
    expect(foot).not.toMatch(/AccountFoot|SidebarAccountFooter|signOut/);
    // The class is the brand layer's (AROH-10b), and `brandLayer.test.ts`
    // holds its rule. This slice defines no colour of its own.
  });
});

describe("the accessibility rules of the Aroh shell (§6a, decisions 21 to 23)", () => {
  it("shows the open row by weight too, not by colour alone", () => {
    expect(arohLabelWeight(true)).toBe("[font-weight:var(--aroh-active-weight)]");
    expect(arohLabelWeight(false)).toBe("font-medium");
    // The sidebar rows and Settings in the foot both read the one helper.
    expect(SIDEBAR.match(/arohLabelWeight\(/g) ?? []).toHaveLength(5);
  });

  it("says Online with the word, and the dot is a decoration", () => {
    const row = SWITCHER.slice(SWITCHER.indexOf('data-account-online=""'));
    expect(row.slice(0, 260)).toMatch(/<span aria-hidden className="[^"]*rounded-full bg-primary" \/>\s*Online/);
  });

  it("reads the search shortcut from the platform", () => {
    const desk = { touchPoints: 0, touchOnly: false };
    expect(arohShortcut({ platform: "macOS", ...desk })).toBe("⌘K");
    expect(arohShortcut({ platform: "MacIntel", ...desk })).toBe("⌘K");
    // An iPad says it is a Mac with touch points, or it says iPad.
    expect(arohShortcut({ platform: "MacIntel", touchPoints: 5, touchOnly: true })).toBe("⌘K");
    expect(arohShortcut({ platform: "iPad", touchPoints: 5, touchOnly: true })).toBe("⌘K");
    expect(arohShortcut({ platform: "Windows", ...desk })).toBe("Ctrl+K");
    expect(arohShortcut({ platform: "Linux x86_64", ...desk })).toBe("Ctrl+K");
    // A laptop with a touch screen still has keys.
    expect(arohShortcut({ platform: "Win32", touchPoints: 10, touchOnly: false })).toBe("Ctrl+K");
    // A phone with only a touch screen shows no badge.
    expect(arohShortcut({ platform: "iPhone", touchPoints: 5, touchOnly: true })).toBeNull();
    // With no platform, the user agent of an iPhone also says "Mac OS X".
    expect(arohShortcut({ platform: "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)", touchPoints: 5, touchOnly: true })).toBeNull();
    expect(arohShortcut({ platform: "Android", touchPoints: 5, touchOnly: true })).toBeNull();
    expect(arohShortcut({ platform: "Linux armv81", touchPoints: 5, touchOnly: true })).toBeNull();
    expect(SHELL_BAR).toMatch(/userAgentData\?\.platform \|\| nav\.platform/);
  });

  it("starts each Aroh frame with a skip link to the page region", () => {
    const html = renderToStaticMarkup(createElement(SkipToContent));
    expect(html).toMatch(/^<a href="#main-content" data-skip-link=""[^>]*>Skip to content<\/a>$/);
    expect(html).toContain("sr-only");
    expect(html).toContain("focus:not-sr-only");
    expect(MAIN_CONTENT_ID).toBe("main-content");
    // The link is the first child of both frames, and only in an Aroh build.
    expect(APP_SHELL.match(/<div data-app-shell=""[^>]*>\s*\{aroh \? <SkipToContent \/> : null\}/g) ?? []).toHaveLength(2);
    // Each frame that an Aroh build draws marks its page region.
    // No lasting tabindex on the page region: a click on the page must leave
    // the focus on the body. The link lends one for the jump.
    expect(APP_SHELL).toContain("const mainMark = aroh ? { id: MAIN_CONTENT_ID } : undefined;");
    expect(code(read("lib/shell/skipLink.tsx"))).toContain("focusLandmark(main)");
    expect(APP_SHELL.match(/<main ref=\{holdPage\} className="[^"]*" \{\.\.\.mainMark\}>/g) ?? []).toHaveLength(5);
  });

  it("leaves the weight of each icon to the icon seam (decision 17, Fill everywhere)", () => {
    // Every Aroh icon is Fill, so the icon does not mark the open row. The
    // bar, the tint, the active ink and the weight 600 mark it.
    expect(SIDEBAR).not.toMatch(/<Icon\b[^>]*\sweight=/);
    expect(SIDEBAR).not.toMatch(/phosphor/i);
    const open = arohRowTone(true);
    expect(open).toContain("before:w-[3px]");
    expect(open).toContain("from-primary/25");
    expect(open).toContain("text-[color:var(--aroh-active-ink)]");
    expect(arohLabelWeight(true)).not.toBe(arohLabelWeight(false));
  });

  it("names the sidebar and the phone drawer as one nav landmark", () => {
    expect(AROH_NAV_LABEL).toBe("Main");
    expect(SIDEBAR).toContain("aria-label={aroh ? AROH_NAV_LABEL : undefined}");
    expect(APP_SHELL).toContain('<nav data-guide="home.app-list" aria-label={AROH_NAV_LABEL}');
  });

  it("makes the sidebar and the drawer one roving-tabindex list, on the one helper", () => {
    const rove = code(read("lib/shell/rovingFocus.ts"));
    // The DOM form calls the two pure parts of the helper. It has no key logic of its own.
    const dom = rove.slice(rove.indexOf("export function useRovingRows"));
    expect(dom).toContain("roveKey(event,");
    expect(dom).toContain("roveMoved(");
    expect(dom).toContain("roveStop(rows.length, preferred, last)");
    expect(dom).not.toMatch(/Arrow|"Home"|"End"|altKey|roveStep/);
    expect(rove).not.toMatch(/arohLook|brand/i);
    // Only an Aroh build turns it on.
    expect(SIDEBAR).toContain("useRovingRows(AROH_NAV_ROWS, aroh)");
    expect(SIDEBAR).toContain("ref={holdNav}");
    expect(APP_SHELL).toContain("useRovingRows(AROH_NAV_ROWS, aroh)");
    expect(APP_SHELL).toContain("ref={roveDrawer}");
  });
});
