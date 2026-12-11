/**
 * The icon pack of a brand (AROH-10h, Metorite task 6080).
 *
 * `project-docs/specs/aroh_look.md` §6, decision 17: an Aroh build draws
 * Phosphor glyphs through the one icon seam, and a Metorite build keeps
 * Lucide. This file is the R7 fence of that rule. Three groups:
 *
 * 1. **A Metorite build did not change.** `resolveIcon` returns the Lucide
 *    component itself, and `Icon` drops the `weight` prop, so the markup of
 *    each icon is the same bytes as before the pack.
 * 2. **An Aroh build draws Phosphor.** Each icon name that the app uses has a
 *    row in the table of `lib/icons.tsx`. Fill is the default weight, and
 *    Bold is the default of a glyph with no body to fill. A name with no row fails here, with the
 *    name and the place to add it.
 * 3. **The seam stays one file.** Only `lib/icons.tsx` names the library. It
 *    imports each glyph from its own file, and never the whole pack.
 *
 * The brand is read when `lib/icons.tsx` loads, as in a real build. So each
 * group loads the module again under its own `NEXT_PUBLIC_BRAND`.
 */
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative, sep } from "node:path";
import { fileURLToPath } from "node:url";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const SRC = fileURLToPath(new URL("..", import.meta.url));
const SEAM = "lib/icons.tsx";
/** In two parts, so Tailwind does not read a class name from this file. */
const NO_FILL = "fill-" + "none";

const read = (rel: string) => readFileSync(join(SRC, rel), "utf8");

/** Each `.ts` and `.tsx` file of `src`, with no test file. */
function sourceFiles(): string[] {
  const out: string[] = [];
  const walk = (dir: string) => {
    for (const entry of readdirSync(dir)) {
      const full = join(dir, entry);
      if (statSync(full).isDirectory()) walk(full);
      else if (/\.tsx?$/.test(entry) && !/\.test\.tsx?$/.test(entry)) {
        out.push(relative(SRC, full).split(sep).join("/"));
      }
    }
  };
  walk(SRC);
  return out.sort();
}

type Seam = typeof import("./icons");

/** Load the seam, and what reads it, under one brand. */
async function load(brandValue: string) {
  vi.resetModules();
  vi.stubEnv("NEXT_PUBLIC_BRAND", brandValue);
  const icons: Seam = await import("./icons");
  const { default: Icon, themedIcon } = await import("@/components/Icon");
  const { iconToSvg } = await import("./iconSvg");
  const { arohLook } = await import("./brand");
  const draw = (props: Record<string, unknown>) =>
    renderToStaticMarkup(createElement(Icon, props as never));
  return { icons, Icon, themedIcon, iconToSvg, arohLook, draw };
}

/**
 * Exports of `lucide-react` that start with a capital and are not a glyph.
 * `Icon` is the base component of the library. A lower-case `icon` reads as
 * the same export.
 */
const NOT_A_GLYPH = new Set(["Icon", "icon"]);

/** The places where a file names an icon with a literal, in any spelling. */
const NAME_SITES = [
  // `\w*Icon`: a wrapper such as `TIcon` takes a name too.
  /<\w*Icon\b[^>]*?\bname=\{?\s*["']([A-Za-z0-9-]+)["']/g,
  /\bthemedIcon\(\s*["']([A-Za-z0-9-]+)["']/g,
  /\bresolveIcon\(\s*["']([A-Za-z0-9-]+)["']/g,
  /\bicon(?:Name)?\s*[=:]\s*\{?\s*["']([A-Za-z][A-Za-z0-9-]+)["']/gi,
];

/**
 * The icon names that the app uses.
 *
 * ⚠️ Wide on purpose. Many names sit in a table (`icon: "Flame"`), a ternary
 * or a helper, where no narrow pattern sees them. So this also takes EACH
 * string literal that is the exact name of a Lucide icon. It takes a few
 * plain words too ("Text", "Group"). A row for such a word costs one line. A
 * name that the scan does not see would cost a Lucide glyph on an Aroh screen.
 */
function namesInUse(isKnownIcon: (name: string) => boolean): Map<string, string> {
  if (inUse) return inUse;
  const found = new Map<string, string>();
  const add = (name: string, file: string) => {
    if (NOT_A_GLYPH.has(name) || !isKnownIcon(name) || found.has(name)) return;
    found.set(name, file);
  };
  for (const file of sourceFiles()) {
    if (file === SEAM) continue;
    const text = read(file);
    for (const site of NAME_SITES) {
      for (const m of text.matchAll(site)) add(m[1], file);
    }
    for (const m of text.matchAll(/["'`]([A-Z][A-Za-z0-9]+)["'`]/g)) add(m[1], file);
    // A file that draws through `TIcon` holds its names in lower case, and
    // some sit in a data row (`["chef-hat", …]`). So each lower-case literal
    // of such a file counts.
    if (/\bTIcon\b/.test(text)) {
      for (const m of text.matchAll(/["'`]([a-z][a-z0-9]*(?:-[a-z0-9]+)*)["'`]/g)) add(m[1], file);
    }
  }
  inUse = found;
  return found;
}

/** The scan reads each source file. One scan serves each case: the name vocabulary is the same in each brand. */
let inUse: Map<string, string> | null = null;

/**
 * Each case loads `lucide-react` again, and the first one reads each source
 * file. On a loaded CI box that took more than the default 5 s.
 */
const SLOW = { timeout: 30_000 };

afterEach(() => {
  vi.unstubAllEnvs();
  vi.resetModules();
});

describe("a Metorite build keeps Lucide, byte for byte", SLOW, () => {
  for (const value of ["", "metorite", "unknown"]) {
    it(`BRAND="${value}": resolveIcon returns the Lucide component itself`, async () => {
      const { icons } = await load(value);
      expect(icons.iconWeights).toBe(false);
      const names = [...namesInUse(icons.isKnownIcon).keys(), "no-such-icon", ""];
      for (const name of names) {
        expect(icons.resolveIcon(name), name).toBe(icons.resolveLucideIcon(name));
        expect(icons.hasPackGlyph(name), name).toBe(false);
      }
      expect(icons.packGlyphNames()).toEqual([]);
    });
  }

  it("Icon drops the weight, so it never becomes an attribute", async () => {
    const { draw, themedIcon } = await load("");
    const plain = draw({ name: "Home", size: 20, className: "text-primary" });
    for (const weight of ["bold", "fill", "duotone"]) {
      expect(draw({ name: "Home", size: 20, className: "text-primary", weight })).toBe(plain);
    }
    expect(plain).toContain('viewBox="0 0 24 24"');
    expect(plain).toContain("lucide-house");
    expect(plain).not.toContain("weight");
    const bound = renderToStaticMarkup(createElement(themedIcon("Home"), { weight: "fill" }));
    expect(bound).not.toContain("weight");
  });
});

describe("an Aroh build draws Phosphor", SLOW, () => {
  let aroh: Awaited<ReturnType<typeof load>>;
  beforeEach(async () => {
    aroh = await load("aroh");
  });

  it("each icon name in use has a Phosphor glyph", () => {
    const { icons } = aroh;
    const missing = [...namesInUse(icons.isKnownIcon)]
      .filter(([name]) => !icons.hasPackGlyph(name))
      .map(([name, file]) => `${name} (${file})`);
    expect(
      missing,
      "Each name needs a row in PHOSPHOR of lib/icons.tsx: import the glyph from " +
        '"@phosphor-icons/react/dist/ssr/<Glyph>", then add `<LucideName>: <Glyph>Icon`. ' +
        "Find the glyph at phosphoricons.com. Without a row, an Aroh screen draws " +
        "a Lucide glyph beside the Phosphor ones.",
    ).toEqual([]);
  });

  it("each row names a real Lucide icon, in the spelling of its export", () => {
    const { icons } = aroh;
    const rows = icons.packGlyphNames();
    expect(rows.length).toBeGreaterThan(400);
    for (const name of rows) {
      expect(icons.isKnownIcon(name), `${name} is not a Lucide name`).toBe(true);
      expect(name, `${name}: write the row in PascalCase`).toMatch(/^[A-Z][A-Za-z0-9]*$/);
    }
  });

  it("Fill is the default weight", () => {
    const { draw } = aroh;
    const svg = draw({ name: "Home", size: 20, className: "text-primary" });
    expect(svg).toContain('viewBox="0 0 256 256"');
    expect(svg).toContain('width="20"');
    expect(svg).toContain('fill="currentColor"');
    expect(svg).toContain("text-primary");
    expect(svg).not.toContain("stroke");
    expect(svg).not.toContain("lucide");
    expect(svg).toBe(draw({ name: "Home", size: 20, className: "text-primary", weight: "fill" }));
    expect(svg).not.toBe(draw({ name: "Home", size: 20, className: "text-primary", weight: "bold" }));
  });

  it("each app of the navigation draws Fill", () => {
    const { draw } = aroh;
    const names = [...new Set([...read("lib/nav.ts").matchAll(/\bicon:\s*"([A-Za-z0-9]+)"/g)].map((m) => m[1]))];
    expect(names.length).toBeGreaterThan(15);
    // Activity is a pulse line. It has no body, so it stays Bold.
    for (const name of names.filter((n) => n !== "Activity")) expect(draw({ name }), name).toBe(draw({ name, weight: "fill" }));
  });

  it("a glyph with no body draws Bold, because Fill boxes it or thins it", () => {
    const { draw } = aroh;
    for (const name of ["X", "Check", "Plus", "Menu", "MoreHorizontal", "ChevronDown", "ArrowRight", "RefreshCw", "Download", "Loader2", "Bold", "ChevronLeft", "Link", "Search", "AtSign"]) {
      expect(draw({ name }), name).toBe(draw({ name, weight: "bold" }));
      expect(draw({ name }), name).not.toBe(draw({ name, weight: "fill" }));
    }
  });

  it("an empty box, circle or star does not read as a ticked one", () => {
    const { draw } = aroh;
    for (const [off, on] of [["Square", "SquareCheck"], ["Circle", "CircleCheck"], ["Circle", "CircleDot"]]) {
      expect(draw({ name: off }), off).toBe(draw({ name: off, weight: "bold" }));
      expect(draw({ name: on }), on).toBe(draw({ name: on, weight: "fill" }));
    }
    for (const name of ["Star", "Flag"]) expect(draw({ name }), name).toBe(draw({ name, weight: "bold" }));
    // The call site that fills the shape still gets the solid one.
    expect(draw({ name: "Square", fill: "currentColor" })).toBe(draw({ name: "Square", weight: "fill" }));
  });

  it("the toggles of a task card show on and off by shape, not by colour alone", () => {
    const { draw } = aroh;
    expect(read("app/projects/components/TaskCardActions.tsx")).toContain(
      'weight={item.active ? "fill" : item.icon === "CheckSquare" ? "bold" : undefined}',
    );
    for (const name of ["CheckSquare", "Check"]) {
      expect(draw({ name, weight: "fill" }), name).not.toBe(draw({ name, weight: "bold" }));
    }
  });

  it("a caller that asks for no fill gets the outline", () => {
    const { draw } = aroh;
    expect(draw({ name: "Home", fill: "none" })).toBe(draw({ name: "Home", weight: "bold" }));
    expect(draw({ name: "Home", className: NO_FILL })).toBe(
      draw({ name: "Home", weight: "bold", className: NO_FILL }),
    );
  });

  it("the weight is a prop, and each weight draws its own shape", () => {
    const { draw, themedIcon } = aroh;
    const bold = draw({ name: "Home", weight: "bold" });
    const fill = draw({ name: "Home", weight: "fill" });
    const duotone = draw({ name: "Home", weight: "duotone" });
    expect(new Set([bold, fill, duotone]).size).toBe(3);
    for (const svg of [bold, fill, duotone]) expect(svg).not.toContain("weight=");
    expect(renderToStaticMarkup(createElement(themedIcon("Home"), { weight: "bold" }))).toBe(bold);
  });

  it("a caller that fills a Lucide glyph gets the Fill weight", () => {
    const { draw } = aroh;
    const fill = draw({ name: "Star", weight: "fill" });
    expect(draw({ name: "Star", fill: "currentColor" })).toBe(fill);
    expect(draw({ name: "Star", className: "fill-current" })).toBe(
      draw({ name: "Star", weight: "fill", className: "fill-current" }),
    );
    // A colour as the fill becomes the colour of the glyph.
    expect(draw({ name: "Star", fill: "var(--warning)" })).toContain('fill="var(--warning)"');
  });

  it('fill="none" never reaches the svg, because Phosphor paints with fill', () => {
    const { draw } = aroh;
    const svg = draw({ name: "Star", fill: "none" });
    expect(svg).toBe(draw({ name: "Star" }));
    expect(svg).not.toContain('fill="none"');
    expect(draw({ name: "Star", className: NO_FILL })).not.toBe(
      draw({ name: "Star", weight: "fill", className: NO_FILL }),
    );
  });

  it("a stroke width changes nothing: the weight sets the shape", () => {
    const { draw } = aroh;
    expect(draw({ name: "Check", strokeWidth: 3 })).toBe(draw({ name: "Check" }));
  });

  it("a glyph with no name is hidden from a screen reader, and a named one is not", () => {
    const { draw } = aroh;
    expect(draw({ name: "Bell" })).toContain('aria-hidden="true"');
    const named = draw({ name: "Bell", "aria-label": "Notifications", role: "img" });
    expect(named).toContain('aria-label="Notifications"');
    expect(named).toContain('role="img"');
    expect(named).not.toContain("aria-hidden");
    expect(draw({ name: "Bell", "aria-hidden": true })).toContain('aria-hidden="true"');
  });

  it("the right-hand panel glyphs are the mirror image of the left-hand one", () => {
    const { draw } = aroh;
    const left = draw({ name: "PanelLeft" });
    const right = draw({ name: "PanelRight" });
    expect(left).not.toContain("transform");
    expect(right).toContain('transform="scale(-1, 1)"');
    expect(right.replace(' transform="scale(-1, 1)"', "")).toBe(left);
  });

  it("each spelling of a name gives the same glyph", () => {
    const { icons, draw } = aroh;
    expect(icons.hasPackGlyph("layout-dashboard")).toBe(true);
    expect(draw({ name: "layout-dashboard" })).toBe(draw({ name: "LayoutDashboard" }));
    expect(draw({ name: "layout_dashboard" })).toBe(draw({ name: "LayoutDashboard" }));
  });

  it("one name gives one component, so a re-render keeps the icon", () => {
    const { icons } = aroh;
    for (const name of ["Home", "Axe", "no-such-icon"]) {
      expect(icons.resolveIcon(name), name).toBe(icons.resolveIcon(name));
    }
  });

  it("a Lucide name with no row still draws: its Lucide glyph, with a heavier stroke", () => {
    const { icons, draw } = aroh;
    // An agent may name any Lucide icon in generated UI. Axe has no row.
    expect(icons.isKnownIcon("Axe")).toBe(true);
    expect(icons.hasPackGlyph("Axe")).toBe(false);
    const svg = draw({ name: "Axe", weight: "duotone" });
    expect(svg).toContain('viewBox="0 0 24 24"');
    expect(svg).toContain('stroke-width="2.25"');
    expect(svg).toContain('fill="none"');
    expect(svg).not.toContain("weight=");
    expect(draw({ name: "Axe", strokeWidth: 1 })).toContain('stroke-width="1"');
  });

  it("an unknown name draws the fallback of the pack", () => {
    const { icons, draw } = aroh;
    expect(icons.resolveIcon("no-such-icon")).toBe(icons.resolveIcon("Zap"));
    expect(icons.resolveIcon("")).toBe(icons.resolveIcon("Zap"));
    expect(draw({ name: "no-such-icon" })).toContain('viewBox="0 0 256 256"');
  });

  it("a name of Object.prototype draws the fallback, and never throws", () => {
    const { icons, draw } = aroh;
    for (const name of ["constructor", "toString", "valueOf", "hasOwnProperty", "__proto__"]) {
      expect(icons.resolveIcon(name), name).toBe(icons.resolveIcon("Zap"));
      expect(icons.hasPackGlyph(name), name).toBe(false);
      expect(draw({ name }), name).toContain('viewBox="0 0 256 256"');
    }
  });

  it("two apps of the navigation never share a glyph", () => {
    // A collapsed rail shows only the glyph. Projects and CRM had one glyph
    // for two Lucide names (task 6080, verifier finding 1).
    const { draw } = aroh;
    const names = [...new Set([...read("lib/nav.ts").matchAll(/\bicon:\s*"([A-Za-z0-9]+)"/g)].map((m) => m[1]))];
    expect(names.length).toBeGreaterThan(15);
    const byMarkup = new Map<string, string>();
    for (const name of names) {
      const markup = draw({ name });
      expect(byMarkup.get(markup), `${name} draws the glyph of ${byMarkup.get(markup)}`).toBeUndefined();
      byMarkup.set(markup, name);
    }
  });

  it("the snooze choices of one menu never share a glyph", () => {
    // "This evening" and "Tomorrow morning" had one glyph (task 6080, second verifier).
    const { draw } = aroh;
    const table = /CHOICE_ICON = \{([^}]+)\}/.exec(read("lib/shell/ReminderActs.tsx"));
    const names = [...(table?.[1] ?? "").matchAll(/"([A-Za-z0-9]+)"/g)].map((m) => m[1]);
    expect(names.length).toBeGreaterThanOrEqual(3);
    expect(new Set(names.map((name) => draw({ name }))).size).toBe(names.length);
  });

  it("the panel that folds and the panel that stays open differ", () => {
    // Settings, Appearance shows the two side by side as option pills.
    const { draw } = aroh;
    expect(draw({ name: "PanelLeftClose" })).not.toBe(draw({ name: "PanelLeft" }));
    expect(draw({ name: "PanelRightClose" })).toContain('transform="scale(-1, 1)"');
  });

  it("the action that removes a star draws the solid star, not the star again", () => {
    const { draw } = aroh;
    expect(draw({ name: "StarOff" })).not.toBe(draw({ name: "Star" }));
    expect(draw({ name: "StarOff" })).toBe(draw({ name: "Star", weight: "fill" }));
    // A call site that names a weight still wins.
    expect(draw({ name: "StarOff", weight: "bold" })).toBe(draw({ name: "Star" }));
  });

  it("the name vocabulary stays Lucide", () => {
    const { icons } = aroh;
    expect(icons.isKnownIcon("Home")).toBe(true);
    expect(icons.isKnownIcon("no-such-icon")).toBe(false);
    // House is the Phosphor name of Home. It is also a Lucide name. A name
    // that only Phosphor has is not a name of the app.
    expect(icons.isKnownIcon("MagnifyingGlass")).toBe(false);
  });

  it("a sandboxed frame keeps Lucide, because its shim draws Lucide geometry", () => {
    const { iconToSvg } = aroh;
    const svg = iconToSvg("Home");
    expect(svg).toContain('viewBox="0 0 24 24"');
    expect(svg).toContain('stroke-width="1.75"');
  });
});

describe("the pack follows the brand, and the seam stays one file", SLOW, () => {
  for (const value of ["", "metorite", "aroh"]) {
    it(`BRAND="${value}": the pack and the look agree`, async () => {
      const { icons, arohLook } = await load(value);
      expect(icons.iconWeights).toBe(arohLook());
    });
  }

  it("only lib/icons.tsx names the Phosphor package", () => {
    const offenders = sourceFiles().filter(
      (file) => file !== SEAM && /@phosphor-icons/.test(read(file)),
    );
    expect(offenders, 'Draw an icon with <Icon name="…" weight="…" />.').toEqual([]);
  });

  it("the seam imports each glyph from its own file, and never the whole pack", () => {
    const lines = read(SEAM)
      .split("\n")
      .filter((line) => /from ["']@phosphor-icons/.test(line));
    expect(lines.length).toBeGreaterThan(300);
    const glyph = /^import \{ (\w+)Icon \} from "@phosphor-icons\/react\/dist\/ssr\/(\w+)";$/;
    const typeOnly = 'import type { Icon as PhosphorGlyph } from "@phosphor-icons/react";';
    for (const line of lines) {
      if (line === typeOnly) continue;
      const m = glyph.exec(line);
      expect(m, `not a one-glyph import: ${line}`).not.toBeNull();
      expect(m?.[1], line).toBe(m?.[2]);
    }
    expect(lines.filter((line) => line === typeOnly)).toHaveLength(1);
  });

  it("each imported glyph has a row, so no dead glyph ships", () => {
    const text = read(SEAM);
    const imported = [...text.matchAll(/^import \{ (\w+Icon) \} from "@phosphor-icons/gm)].map((m) => m[1]);
    const start = text.indexOf("PHOSPHOR = {");
    const table = text.slice(start, text.indexOf("\n  };", start));
    expect(start).toBeGreaterThan(0);
    const unused = imported.filter((name) => !new RegExp(`[ (]${name}[,)]`).test(table));
    expect(unused).toEqual([]);
  });
});
