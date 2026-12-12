/**
 * The Aroh shell (AROH-10d, task 6048, `project-docs/specs/aroh_look.md`
 * §8.1 and §8.5): the skin of the Aroh sidebar. AROH-11b (task 6220) made
 * the sidebar and the phone drawer the Metorite ones, and AROH-11c (task
 * 6221) made the shell bar the Metorite one: Aroh is Metorite with a skin.
 *
 * What this file fences:
 *
 * 1. **One switch.** Each skin difference reads `arohLook()` of
 *    `lib/brand.ts`. No shell file checks the brand a second way.
 * 2. **A Metorite build is unchanged.** Without the switch, a row, a group
 *    and the bell draw the marks they drew before.
 * 3. **The look turns on no flag.** The shell bar and its bell still need
 *    `NEXT_PUBLIC_SHELL_BAR` and `NEXT_PUBLIC_SHELL_DOCK`
 *    (`navigation_shell.md` §13.1, task 6052).
 * 4. **The shell bar is Metorite's (AROH-11c).** It reads no brand. The bell,
 *    the mode switch and the dialogs have no Aroh form.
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
    expect(SIDEBAR).toContain('import { arohLook } from "@/lib/brand";');
    expect(SIDEBAR).not.toMatch(/\bbrand\(\)|key === "aroh"|NEXT_PUBLIC_BRAND|BRAND_ATTRIBUTE/);
    // AROH-11c (task 6221): the shell bar reads no brand at all. An Aroh
    // build draws the Metorite row, with the Aroh tokens only.
    expect(SHELL_BAR).not.toMatch(/arohLook|@\/lib\/brand|\bbrand\(\)|key === "aroh"|NEXT_PUBLIC_BRAND|BRAND_ATTRIBUTE/);
    // AROH-11b: the frame and the phone drawer read no look. Their one read
    // of the brand is the product name in text, which is skin.
    expect(APP_SHELL).not.toMatch(/arohLook|\bbrand\(\)|key === "aroh"|NEXT_PUBLIC_BRAND/);
    expect(APP_SHELL).toContain('import { productName } from "@/lib/brand";');
    // The account file reads no brand at all. AROH-11c (task 6221) gave the
    // phone drawer the Metorite indent under the mark: only a customer's logo
    // drops it.
    expect(SWITCHER).not.toMatch(/\bbrand\(\)|key === "aroh"|NEXT_PUBLIC_BRAND|arohLook/);
    expect(SWITCHER).toMatch(/\$\{branding\?\.logo \? "" : "pl-\[38px\]"\}/);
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
    expect(SHELL_BAR).toMatch(/bell=\{dockOn \? <ShellBell \/> : null\}/);
  });
});

describe("a Metorite build is unchanged", () => {

  it("the bell keeps its count badge", () => {
    const html = renderToStaticMarkup(createElement(BellButton, { count: 3, open: false, onOpen: () => {} }));
    expect(html).not.toContain("data-shell-bell-dot");
    expect(html).toContain(">3<");
  });

  // AROH-11c (task 6221): every build draws `ShellBarRow`, behind the same
  // flags, and nothing else draws a header row.
  it("the header row of every build is `ShellBarRow`, behind the same flags as before", () => {
    expect(SHELL_BAR).toMatch(/\{bar && row \? \(\s*<ShellBarRow/);
    expect(SHELL_BAR.match(/<ShellBarRow\b/g) ?? []).toHaveLength(1);
    expect(SHELL_BAR).not.toMatch(/ArohBarRow|data-shell-bar-look|arohShortcut|AROH_ROUND|AROH_STROKE/);
    expect(SHELL_BAR).toMatch(/export function ShellAssistantButton\(\) \{/);
  });

  it("the bell, the mode switch and a dialog at the end place carry no Aroh form", () => {
    expect(code(read("lib/shell/ShellBell.tsx"))).not.toMatch(/\bdot\b|data-shell-bell-dot|aroh/i);
    expect(code(read("components/ThemeToggle.tsx"))).toMatch(/export default function ThemeToggle\(\) \{/);
    expect(code(read("components/ui/Modal.tsx"))).not.toMatch(/END_LOW|endLow/);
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

describe("the frame", () => {
  it("an Aroh build takes the frame that Metorite takes, from the same flags (AROH-11b)", () => {
    expect(APP_SHELL).toMatch(/const \[navOn\] = useState\(\(\) => shellNavOn\(\)\);/);
  });

  // AROH-10j (task 6216): an Aroh build reads the chat flag as Metorite
  // does. AROH-11c (task 6221): it has the one field too (D102).
  it("an Aroh frame reads the chat flag itself, and has the one field", () => {
    expect(SHELL_BAR).toMatch(/const \[chatOn\] = useState\(\(\) => shellChatOn\(\)\);/);
    expect(SHELL_BAR).toContain("const unified = chatOn && bar;");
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
});

describe("the accessibility rules of the Aroh shell (§6a, decisions 21 to 23)", () => {
  it("shows the open row by weight too, not by colour alone", () => {
    expect(AROH_ACTIVE_WEIGHT).toBe("[font-weight:var(--aroh-active-weight)]");
    // Each open row of the sidebar reads the one constant: an app row open
    // and folded, My Day and Chat open and folded.
    expect(SIDEBAR.match(/arohOpen \? AROH_ACTIVE_WEIGHT/g) ?? []).toHaveLength(6);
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

  // AROH-11c (task 6221) retired the roving helper with the Settings area:
  // the sidebar and the drawer are the Metorite ones, and keep the tab order
  // of the document.
  it("the nav keeps the tab order of the document, with no roving helper", () => {
    for (const src of [SIDEBAR, APP_SHELL]) expect(src).not.toMatch(/useRovingRows|rovingFocus/);
  });
});
