/**
 * The Aroh shell (AROH-10d, task 6048, `project-docs/specs/aroh_look.md`
 * §8.1 and §8.5): the header of an Aroh build, and the skin of its sidebar.
 * AROH-11b (task 6220) made the sidebar and the phone drawer the Metorite
 * ones: Aroh is Metorite with a skin.
 *
 * What this file fences:
 *
 * 1. **One switch.** Each skin difference reads `arohLook()` of
 *    `lib/brand.ts`. No shell file checks the brand a second way.
 * 2. **A Metorite build is unchanged.** Without the switch, a row, a group
 *    and the bell draw the marks they drew before.
 * 3. **The look turns on no flag.** The header's search and bell still need
 *    `NEXT_PUBLIC_SHELL_BAR` and `NEXT_PUBLIC_SHELL_DOCK`
 *    (`navigation_shell.md` §13.1, task 6052).
 * 4. **The shell stays one seam.** The Aroh header adds no key handler and no
 *    palette.
 * 5. **The nav is Metorite's (AROH-11b).** An Aroh build draws the Metorite
 *    sidebar, phone drawer and account foot. The only brand read in the nav
 *    is the tone of the open row.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { AROH_ACTIVE_ICON, AROH_ACTIVE_ROW, AROH_ACTIVE_WEIGHT, NavLink, NavSectionBlock } from "@/components/Sidebar";
import { arohLook, brandFor } from "@/lib/brand";
import type { NavPane, NavSection } from "@/lib/nav";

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

/**
 * One sidebar row, drawn as the build `brand` draws it. The brand is read at
 * build time from `NEXT_PUBLIC_BRAND`, so the case sets it for the render.
 */
const row = (props: { brand?: string; pathname: string; collapsed?: boolean }) => {
  vi.stubEnv("NEXT_PUBLIC_BRAND", props.brand ?? "");
  try {
    return renderToStaticMarkup(
      createElement(NavLink, {
        pane: projects,
        pathname: props.pathname,
        collapsed: props.collapsed,
        onNavigate: () => {},
        shellNav: true,
      }),
    );
  } finally {
    vi.unstubAllEnvs();
  }
};

describe("one switch: the look", () => {
  it("is the Aroh brand's, and no other build's", () => {
    expect(arohLook(brandFor("aroh"))).toBe(true);
    for (const raw of ["metorite", "", "arroh", undefined]) expect(arohLook(brandFor(raw))).toBe(false);
  });

  it("is the one way a shell file reads the brand", () => {
    for (const src of [SIDEBAR, SHELL_BAR]) {
      expect(src).toContain('import { arohLook } from "@/lib/brand";');
      expect(src).not.toMatch(/\bbrand\(\)|key === "aroh"|NEXT_PUBLIC_BRAND|BRAND_ATTRIBUTE/);
    }
    // AROH-11b: the frame and the phone drawer read no look. Their one read
    // of the brand is the product name in text, which is skin.
    expect(APP_SHELL).not.toMatch(/arohLook|\bbrand\(\)|key === "aroh"|NEXT_PUBLIC_BRAND/);
    expect(APP_SHELL).toContain('import { productName } from "@/lib/brand";');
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

describe("a Metorite build is unchanged", () => {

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

// AROH-11b (task 6220): an Aroh build draws the Metorite nav. The open row
// takes the Aroh active tone, and that is the one difference.
describe("the nav of an Aroh build is the Metorite nav, with a skin (AROH-11b)", () => {
  it("the open row: a soft fill of the accent, a 3 px bar, the active ink and weight", () => {
    for (const collapsed of [false, true]) {
      const html = row({ brand: "aroh", pathname: "/projects", collapsed });
      expect(html).toContain('aria-current="page"');
      expect(html).toContain("bg-gradient-to-r from-primary/25 to-primary/10");
      expect(html).toContain("before:w-[3px]");
      expect(html).toMatch(/<svg[^>]*class="[^"]*text-\[color:var\(--aroh-active-ink\)\]/);
      expect(html).toContain("[font-weight:var(--aroh-active-weight)]");
      // The Metorite open tone gives way: no neutral glass fill.
      expect(html).not.toContain("glass:bg-sidebar-accent");
    }
  });

  it("every other row is the Metorite row, byte for byte", () => {
    for (const collapsed of [false, true]) {
      expect(row({ brand: "aroh", pathname: "/crm", collapsed })).toBe(row({ pathname: "/crm", collapsed }));
    }
  });

  it("the open row has the Metorite geometry: no Aroh icon size, stroke or radius", () => {
    for (const collapsed of [false, true]) {
      const aroh = row({ brand: "aroh", pathname: "/projects", collapsed });
      const metorite = row({ pathname: "/projects", collapsed });
      const size = (html: string) => html.match(/<svg[^>]*width="(\d+)"/)?.[1];
      const stroke = (html: string) => html.match(/<svg[^>]*stroke-width="([\d.]+)"/)?.[1];
      expect(size(aroh)).toBe(size(metorite));
      expect(stroke(aroh)).toBe(stroke(metorite));
      expect(aroh).not.toContain("rounded-xl");
    }
  });

  it("the skin is tokens only, with no outline in the accent (§6)", () => {
    for (const tone of [AROH_ACTIVE_ROW, AROH_ACTIVE_ICON, AROH_ACTIVE_WEIGHT]) {
      expect(tone).not.toMatch(/#[0-9a-fA-F]{3,8}\b|rgb\(|emerald|green/);
      expect(tone).not.toMatch(/\b(border|ring|outline)-primary\b/);
    }
    expect(SIDEBAR).not.toMatch(/#[0-9a-f]{6}\b/i);
  });

  it("a group is the Metorite group in both builds: its fold button and its cap", () => {
    const block = (brand: string) => {
      vi.stubEnv("NEXT_PUBLIC_BRAND", brand);
      try {
        return renderToStaticMarkup(
          createElement(NavSectionBlock, {
            section: group,
            pathname: "/email",
            collapsed: false,
            folded: false,
            onToggle: () => {},
            onNavigate: () => {},
            shellNav: true,
          }),
        );
      } finally {
        vi.unstubAllEnvs();
      }
    };
    expect(block("aroh")).toBe(block(""));
    expect(block("aroh")).toMatch(/<button[^>]*data-nav-heading=""/);
    expect(block("aroh")).not.toContain("data-aroh-cap");
  });

  it("the sidebar reads the brand for the open row's tone only", () => {
    // Three rows draw the open tone: an app row, My Day and Chat.
    expect(SIDEBAR.match(/arohLook\(\)/g) ?? []).toHaveLength(3);
    expect(SIDEBAR.match(/const arohOpen = !?!?active && arohLook\(\);/g) ?? []).toHaveLength(3);
    // No Aroh part is left: no member row at the head, no Settings foot, no
    // Aroh groups, no landmark name and no roving list of its own.
    expect(SIDEBAR).not.toMatch(/MemberRow|ArohSettingsFoot|arohSidebar|data-sidebar-look|data-aroh-cap|useRovingRows|AROH_NAV/);
    expect(SIDEBAR).toMatch(/const navOn = shellNav;/);
    // My Day and Chat drop the glass ink on the open row, or it would win
    // over the active ink of the skin (review of AROH-11b).
    expect(
      SIDEBAR.match(/arohOpen \? "flex items-center gap-2\.5 px-3 py-2 text-sm" : "flex items-center gap-2\.5 px-3 py-2 text-sm glass:text-sidebar-foreground\/85"/g) ?? [],
    ).toHaveLength(2);
    expect(SIDEBAR).toMatch(/folded=\{isFolded\(foldedSections, section\.id, holdsCurrent\)\}/);
  });

  it("the phone drawer is the Metorite drawer: a sheet, with the account header and foot", () => {
    expect(APP_SHELL).not.toMatch(/arohMenu|sideDrawer|ArohSettingsFoot|MemberRow|arohSidebar|AROH_FOOT_DOOR|SkipToContent|mainMark/);
    expect(APP_SHELL).toContain('data-drawer="sheet"');
    expect(APP_SHELL).toMatch(/const menuContent = \(\s*<>\s*<DrawerAccountHeader onClose=\{close\} \/>/);
    expect(APP_SHELL).toMatch(/<DrawerAccountFoot\b/);
  });

  it("the account control is the Metorite foot: no head placement and no Aroh menu", () => {
    expect(SWITCHER).not.toMatch(/MemberRow|placement="head"|arohAccountMenu|headBox|brand=\{/);
    expect(code(read("lib/shell/shellNav.ts"))).not.toMatch(/arohSidebar|arohAccountMenu|AROH_GROUPS/);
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
});

describe("the frame", () => {
  it("an Aroh build takes the frame that Metorite takes, from the same flags (AROH-11b)", () => {
    expect(APP_SHELL).toMatch(/const \[navOn\] = useState\(\(\) => shellNavOn\(\)\);/);
  });

  // AROH-10j (task 6216, `aroh_look.md` §8.1): an Aroh build reads the chat
  // flag as Metorite does. It has the ⌘J key, and no one field.
  it("an Aroh frame reads the chat flag itself, and keeps the palette search", () => {
    expect(SHELL_BAR).toMatch(/const \[chatOn\] = useState\(\(\) => shellChatOn\(\)\);/);
    expect(SHELL_BAR).toContain("const unified = chatOn && bar && !aroh;");
    expect(SHELL_BAR).not.toMatch(/shellChatOn\(\) && !arohLook\(\)/);
  });

  // One answer on the desktop and on the phone: both frames read the flag
  // with no mask. The one dock sits in the `full` frame, in both builds
  // (AROH-11b removed the Aroh dock of the `column` frame).
  it("the phone frame and the desktop frame read the chat flag the same way", () => {
    expect(APP_SHELL.match(/const \[chatOn\] = useState\(\(\) => shellChatOn\(\)\);/g) ?? []).toHaveLength(2);
    expect(APP_SHELL).not.toMatch(/shellChatOn\(\) && !arohLook\(\)/);
    const column = APP_SHELL.slice(APP_SHELL.indexOf('frame === "column" ?'), APP_SHELL.indexOf('frame === "classic" ?'));
    expect(column).not.toContain("AssistantWorkArea");
    expect(APP_SHELL.match(/<AssistantWorkArea\b/g) ?? []).toHaveLength(1);
  });

  // `navNeeds.test.ts` pins the two calls. This case pins that both read the
  // flag itself, so an Aroh desktop and an Aroh phone show the same counts.
  it("the needs counts read the same nav flag on the desktop and on the phone", () => {
    expect(SIDEBAR).toMatch(/const navOn = shellNav;/);
    expect(APP_SHELL).toMatch(/const \[shellNav\] = useState\(\(\) => shellNavOn\(\)\);\s*const navOn = shellNav;/);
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

describe("the Aroh bell (§8.1)", () => {

  it("draws the Aroh bell as a plain ring, and leaves the Metorite bell its chrome", () => {
    const bell = code(read("lib/shell/ShellBell.tsx"));
    expect(bell).toContain(
      "className={dot ? `relative ${className}` : `relative glass:glass-chrome glass:glass-press glass:rounded-full ${className}`}",
    );
  });
});

describe("the accessibility rules of the Aroh shell (§6a, decisions 21 to 23)", () => {
  it("shows the open row by weight too, not by colour alone", () => {
    expect(AROH_ACTIVE_WEIGHT).toBe("[font-weight:var(--aroh-active-weight)]");
    // Each open row of the sidebar reads the one constant: an app row open
    // and folded, My Day and Chat open and folded.
    expect(SIDEBAR.match(/arohOpen \? AROH_ACTIVE_WEIGHT/g) ?? []).toHaveLength(6);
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

  it("leaves the weight of each icon to the icon seam (decision 17, Fill everywhere)", () => {
    // Every Aroh icon is Fill, so the icon does not mark the open row. The
    // bar, the tint, the active ink and the weight 600 mark it.
    expect(SIDEBAR).not.toMatch(/<Icon\b[^>]*\sweight=/);
    expect(SIDEBAR).not.toMatch(/phosphor/i);
    expect(AROH_ACTIVE_ROW).toContain("before:w-[3px]");
    expect(AROH_ACTIVE_ROW).toContain("from-primary/25");
    expect(AROH_ACTIVE_ROW).toContain("text-[color:var(--aroh-active-ink)]");
  });

  it("keeps the roving helper free of the brand, and out of the nav", () => {
    const rove = code(read("lib/shell/rovingFocus.ts"));
    // The DOM form calls the two pure parts of the helper. It has no key logic of its own.
    const dom = rove.slice(rove.indexOf("export function useRovingRows"));
    expect(dom).toContain("roveKey(event,");
    expect(dom).toContain("roveMoved(");
    expect(dom).toContain("roveStop(rows.length, preferred, last)");
    expect(dom).not.toMatch(/Arrow|"Home"|"End"|altKey|roveStep/);
    expect(rove).not.toMatch(/arohLook|brand/i);
    // AROH-11b: the sidebar and the drawer are the Metorite ones, and keep
    // the tab order of the document.
    for (const src of [SIDEBAR, APP_SHELL]) expect(src).not.toContain("useRovingRows");
  });
});
