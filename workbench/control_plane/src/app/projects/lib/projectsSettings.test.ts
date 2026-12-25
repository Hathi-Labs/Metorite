/**
 * WS-42 (D81) — Projects settings, one pane in two scopes.
 * Spec: project-docs/specs/projects_settings.md §2, §6.
 */

import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import { SPACE_SECTIONS } from "../components/ProjectsSettings";
import { PROJECT_APP_SECTIONS, type ProjectAppId } from "./projectApps";

const components = join(__dirname, "..", "components");
const read = (file: string) => readFileSync(join(components, file), "utf-8");
const MANAGERS = [
  "StatusManager.tsx",
  "FieldManager.tsx",
  "TagManager.tsx",
  "LifecyclePolicy.tsx",
  "SpaceSettings.tsx",
  "TypeManager.tsx",
];

describe("one body per setting (D81.3)", () => {
  it.each(MANAGERS)("%s draws through ManagerFrame, and never a Modal of its own", (file) => {
    const src = read(file);
    expect(src).toContain('from "./ManagerFrame"');
    expect(src).toMatch(/<ManagerFrame\b/);
    expect(src).not.toMatch(/from "@\/components\/ui\/Modal"/);
    expect(src).not.toMatch(/fixed inset-0/);
  });
  it("the pane renders the same managers, inline", () => {
    const pane = read("ProjectsSettings.tsx");
    for (const name of ["StatusManager", "FieldManager", "TagManager", "TypeManager", "LifecyclePolicy", "SpaceSettings"]) {
      expect(pane).toMatch(new RegExp(`<${name}\\b[\\s\\S]*?\\binline\\b`));
    }
  });
});

describe("a pane inside Projects, never a nav entry (D81.1)", () => {
  it("is a live Projects app", () => {
    const id: ProjectAppId = "settings";
    const item = PROJECT_APP_SECTIONS.flatMap((s) => s.items).find((i) => i.id === id);
    expect(item?.launch).toBe("live");
    expect(item?.label).toBe("Settings");
  });
  it("adds no route and no PANES entry", () => {
    const nav = readFileSync(join(__dirname, "..", "..", "..", "lib", "nav.ts"), "utf-8");
    expect(nav).not.toMatch(/projects\/settings/);
  });
});

describe("the space scope is named, and holds its six sections", () => {
  it("lists the sections in the spec's order", () => {
    expect(SPACE_SECTIONS.map((s) => s.id)).toEqual(["general", "statuses", "fields", "tags", "types", "lifecycle"]);
  });
  it("says how roll-ups read the statuses, since no roll-up setting exists", () => {
    const statuses = SPACE_SECTIONS.find((s) => s.id === "statuses");
    expect(statuses?.hint).toMatch(/roll-ups/);
  });
});

describe("the import lives in settings (D81.5)", () => {
  const page = readFileSync(join(__dirname, "..", "page.tsx"), "utf-8");
  it("has no sidebar row of its own", () => {
    expect(page).not.toContain('<span className="min-w-0 flex-1 truncate">Import from ClickUp</span>');
  });
  it("opens from the settings pane only, not from the empty tree (owner, 2026-09-30)", () => {
    expect(read("ProjectsSettings.tsx")).toContain("Import from ClickUp");
    expect(page).not.toContain("Import from another tool");
    expect(page).not.toContain('openSettings("import")');
  });
  it("the header menu of a space leads to its settings", () => {
    expect(page).toContain("All settings for this space");
  });
});

describe("the review's findings stay fixed", () => {
  const page = readFileSync(join(__dirname, "..", "page.tsx"), "utf-8");
  it("the palette opens it", async () => {
    const { COMMANDS } = await import("./commands");
    const cmd = COMMANDS.find((c) => c.id === "projects.settings");
    expect(cmd?.label).toBe("Projects settings");
  });
  it("a change re-reads the board's fields and tags, not only its lanes", () => {
    const pane = page.slice(page.indexOf("onBoardStale={() => {"), page.indexOf("onBoardStale={() => {") + 200);
    expect(pane).toContain("setTreeKey");
    expect(pane).toContain("reloadBoard()");
  });
  it("the sidebar row starts afresh, at the selected space", () => {
    // AH-6: `navApp` opens the row from the dashboard by its deep link, and
    // calls `chooseApp` everywhere else.
    expect(page).toContain("onApp={navApp}");
    expect(page).toMatch(/const navApp = \(id: ProjectAppId\) => \{[\s\S]{0,200}?else chooseApp\(id\);/);
    expect(page).not.toContain("onApp={setApp}");
  });
});

describe("Space default statuses (PST-1, D185, §9.5)", () => {
  it("names the section in the section list and the heading", () => {
    const statuses = SPACE_SECTIONS.find((s) => s.id === "statuses");
    expect(statuses?.label).toBe("Space default statuses");
    // The heading is `{current.label} · {space}`, so it reads the same label.
    expect(read("ProjectsSettings.tsx")).toContain("{current.label}");
  });
  it("names the palette entry the same, and it opens that section", async () => {
    const { COMMANDS } = await import("./commands");
    const cmd = COMMANDS.find((c) => c.id === "project.statuses");
    expect(cmd?.label).toBe("Space default statuses");
    const calls: unknown[] = [];
    cmd?.run(
      {
        navigate: () => undefined,
        setMode: () => undefined,
        setPanelMode: () => undefined,
        clearFilters: () => undefined,
        toggleRail: () => undefined,
        manage: (what) => calls.push(["manage", what]),
        openSettings: (section) => calls.push(["openSettings", section]),
        showShortcuts: () => undefined,
      },
      {
        mode: "board",
        hasProject: true,
        isRoot: false,
        filtered: false,
        panelOpen: false,
        panelMode: "side",
        canToggleRail: true,
      },
    );
    expect(calls).toEqual([["openSettings", "statuses"]]);
  });
  it("keeps the row menu at Statuses, because it opens that node's own editor", () => {
    const menu = readFileSync(join(__dirname, "projectMenu.ts"), "utf-8");
    expect(menu).toMatch(/label: "Statuses",\s+icon: "Columns3",\s+onSelect: ui\.onManageStatuses/);
  });
  it("lets no status component build a scope sentence itself", () => {
    // Every sentence of §9.5 comes from `lib/statusSetCopy.ts`.
    const words = [
      "use these statuses",
      "uses these statuses",
      "Uses the statuses of",
      "Uses its own statuses",
      "keep their own statuses",
      "keeps its own statuses",
      "that you cannot see",
      "Statuses come from",
      "Space default statuses",
      "'s set",
    ];
    for (const file of ["StatusSetControl.tsx", "StatusManager.tsx", "ProjectsSettings.tsx"]) {
      const src = read(file);
      for (const phrase of words) expect(src, `${file}: ${phrase}`).not.toContain(phrase);
    }
    const control = read("StatusSetControl.tsx");
    expect(control).toContain('from "../lib/statusSetCopy"');
    expect(control).toMatch(/\{scopeLine\(info\)\}/);
  });
});

describe("each run of the palette entry opens the section (PST-1 fix round)", () => {
  it("gives the same place a new key on each open", async () => {
    const { nextSettingsSeed, plainSettingsSeed, settingsSeedKey } = await import("./settingsSeed");
    // The member runs "Space default statuses": the pane opens at Statuses of A.
    const first = nextSettingsSeed({}, "statuses", "space-a");
    // The member clicks General or picks space B inside the pane. The seed does
    // not change. The member runs the entry again.
    const second = nextSettingsSeed(first, "statuses", "space-a");
    expect(settingsSeedKey(second)).not.toBe(settingsSeedKey(first));
    expect(second.section).toBe("statuses");
    expect(second.spaceId).toBe("space-a");
    // A plain open from the sidebar keeps the pane that is there.
    const plain = plainSettingsSeed(second);
    expect(settingsSeedKey(plainSettingsSeed(plain))).toBe(settingsSeedKey(plain));
    expect(plain.section).toBeUndefined();
  });
  it("is how the page keys the pane and opens a place", () => {
    const page = readFileSync(join(__dirname, "..", "page.tsx"), "utf-8");
    expect(page).toContain("key={settingsSeedKey(settingsSeed)}");
    expect(page).toContain("setSettingsSeed((prev) => nextSettingsSeed(prev, section, spaceId ?? null))");
    expect(page).not.toMatch(/key=\{`\$\{settingsSeed\.section/);
  });
});
