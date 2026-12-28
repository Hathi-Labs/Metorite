/**
 * One icon pack for both brands (Metorite task 7015).
 *
 * Ishaan, 2026-12-28: "can we use the same icon packs Metorite uses on Aroh?"
 * An Aroh build drew filled Phosphor glyphs (AROH-10h, task 6080), and its
 * icons were emerald. Now each brand draws the same Lucide glyph through
 * `lib/icons.tsx`, in the colour that Metorite gives it in the same place
 * (`project-docs/specs/aroh_look.md` §6). This file is the R7 fence:
 *
 * 1. The glyph, the stroke and the size are the same bytes in each brand.
 * 2. No second pack comes back: not in the seam, and not in `package.json`.
 * 3. No rule of `globals.css` paints the icons of the shell in the accent, and
 *    none gives the sidebar icons their own size.
 * 4. A bundle for a frame holds no read of the brand. A frame has no
 *    `process`, so a read would stop it at its first line.
 */
import path from "node:path";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import { compileArtifact } from "./compileArtifact";
import { buildFrameBundle, buildScreenCompileWorker, buildScreenRuntime, buildScreenVendors, mainKitEntry } from "./studio/frameBuild";

const ROOT = path.resolve(fileURLToPath(new URL("../..", import.meta.url)));
const read = (rel: string) => readFileSync(path.join(ROOT, rel), "utf8");

/** Load the seam under one brand, as a build reads it. */
async function load(brand: string) {
  vi.resetModules();
  vi.stubEnv("NEXT_PUBLIC_BRAND", brand);
  const { default: Icon } = await import("@/components/Icon");
  const { arohLook } = await import("./brand");
  const draw = (props: Record<string, unknown>) => renderToStaticMarkup(createElement(Icon, props as never));
  return { draw, aroh: arohLook() };
}

/** The app icons of the navigation, and glyphs that Phosphor drew in a second shape. */
const NAMES = [
  ...new Set([
    ...[...read("src/lib/nav.ts").matchAll(/\bicon:\s*"([A-Za-z0-9]+)"/g)].map((m) => m[1]),
    "Bell", "CalendarDays", "CalendarCheck", "Star", "StarOff", "Flag", "X", "Check", "CheckSquare", "Search", "PanelRight", "no-such-icon",
  ]),
];

afterEach(() => {
  vi.unstubAllEnvs();
  vi.resetModules();
});

describe("each brand draws the same Lucide glyph", { timeout: 30_000 }, () => {
  it("gives the same markup in an Aroh build and in a Metorite build", async () => {
    expect(NAMES.length).toBeGreaterThan(25);
    const props = (name: string) => [{ name }, { name, size: 20, strokeWidth: 2.5, className: "text-primary" }, { name, fill: "currentColor" }];
    const metorite = await load("");
    expect(metorite.aroh).toBe(false);
    const want = NAMES.flatMap((n) => props(n).map(metorite.draw));
    const aroh = await load("aroh");
    expect(aroh.aroh).toBe(true);
    expect(NAMES.flatMap((n) => props(n).map(aroh.draw))).toEqual(want);
    for (const svg of want) {
      expect(svg).toContain('viewBox="0 0 24 24"');
      expect(svg).toContain('stroke="currentColor"');
    }
  });

  it("has one pack: the seam reads no brand, and no package brings a second one", () => {
    for (const f of ["src/lib/icons.tsx", "src/components/Icon.tsx"]) {
      expect(read(f), f).not.toMatch(/NEXT_PUBLIC_BRAND|arohLook|lib\/brand|phosphor/i);
    }
    const { dependencies, devDependencies } = JSON.parse(read("package.json"));
    const packs = Object.keys({ ...dependencies, ...devDependencies }).filter((p) => /icon|lucide|phosphor|tabler/i.test(p));
    expect(packs).toEqual(["lucide-react"]);
  });
});

describe("an icon takes the colour that Metorite gives it", () => {
  const css = read("src/app/globals.css").replace(/\/\*[\s\S]*?\*\//g, "");
  /** Each `head { body }` with no nested block. */
  const rules = [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)].map((m) => ({ head: m[1].trim(), body: m[2] }));

  it("draws the icon of a My Day tile and of an empty card neutral, never in the accent", () => {
    for (const cls of [".rf-tile-icon", ".rf-empty-icon"]) {
      const own = rules.filter((r) => r.head.includes(cls));
      expect(own.some((r) => /(^|[;\s])color:\s*var\(--muted-foreground\);/.test(r.body)), cls).toBe(true);
      for (const r of own) expect(r.body, r.head).not.toMatch(/--primary|--success|--rf-amber|--aroh/);
    }
  });

  it("keeps the app hue of a feed row and of a feed tab, with the refresh on too", () => {
    expect(css).not.toContain("data-feed-icon");
    const feed = read("src/lib/shell/FeedCard.tsx");
    expect(feed).toContain("iconClass: t.ai ?");
    expect(feed).toContain("${appHue(card.app).soft} ${appHue(card.app).text}");
  });

  it("lets the active tone of a control win over the muted ink of the refresh", () => {
    // The open view tab and the done tick of Projects drew grey, and Metorite draws them in their tone.
    const muted = rules.filter((r) => /\[data-design-refresh\](:not\(\.rf-frame\))? \.text-muted-foreground\b(?!\\)/.test(r.head));
    expect(muted).toHaveLength(1);
    for (const sel of muted[0].head.split(/,\s*(?=(?:div|aside)\[)/)) {
      expect(sel).toContain(".text-muted-foreground:where(:not(.text-primary, .text-success, .text-warning, [class*=\"glass:text-\"], [class*=\"hover:text-\"]:hover))");
    }
  });

  it("gives the sidebar icons no size and no accent of their own", () => {
    const svg = rules.filter((r) => /aside\[data-design-refresh\][^,{]*\bsvg\b/.test(r.head));
    // The one rule left: the icon of the open row takes the ink of its row.
    expect(svg.map((r) => r.body.trim())).toEqual(["color: inherit;"]);
  });

  it("has no rule of the brand layer that names an icon", () => {
    const all = read("src/app/globals.css");
    const layer = all.slice(all.indexOf("/* BRAND-LAYER-START"), all.indexOf("/* BRAND-LAYER-END"));
    expect(layer.length).toBeGreaterThan(1000);
    const heads = [...layer.replace(/\/\*[\s\S]*?\*\//g, "").matchAll(/([^{}]+)\{/g)].map((m) => m[1]);
    for (const head of heads) expect(head).not.toMatch(/\bsvg\b|icon|lucide/i);
  });
});

// Each case starts a real esbuild build (see `compileArtifact.test.ts`).
describe("a frame bundle holds no read of the brand", { timeout: 60_000 }, () => {
  it("the whole kit, the runtime, the compile worker, the map part and an artifact", async () => {
    vi.stubEnv("NEXT_PUBLIC_BRAND", "aroh");
    const [kit, runtime, worker, maps] = await Promise.all([
      buildFrameBundle(mainKitEntry(ROOT), ROOT, ROOT),
      buildScreenRuntime(ROOT),
      buildScreenCompileWorker(ROOT),
      buildScreenVendors(ROOT, ["@cc/ui/maps"]),
    ]);
    expect(maps).toHaveLength(1);
    for (const js of [runtime.js, worker, maps[0].js]) expect(js).not.toContain("NEXT_PUBLIC_BRAND");
    expect(kit.inputs).toContain("src/lib/icons.tsx");
    expect(kit.js).not.toContain("NEXT_PUBLIC_BRAND");
    const res = await compileArtifact(
      'import { Card, Icon } from "@cc/ui";\nexport default function A() {\n  return <Card title="Icons"><Icon name="rocket" /></Card>;\n}\n',
    );
    expect(res.ok, res.ok ? "" : res.error).toBe(true);
    if (res.ok) expect(res.js).not.toContain("NEXT_PUBLIC_BRAND");
  });
});
