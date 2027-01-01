/**
 * The curated libraries and the CSS of a screen's own classes (STU-CF-R1, task 5547).
 *
 * Mutations, each turns a named case red:
 *   - drop `SCREEN_VENDOR_SPECS.includes` from `resolveScreenImport` -> "a listed library resolves".
 *   - allow every bare import -> "an unlisted library is refused, and the sentence names the list".
 *   - drop the `needs` walk of `vendorLoadOrder` -> "the vendor list holds each library after the ones it needs".
 *   - change a `version` of the list -> "each version of the list is the pin in package.json".
 *   - build the Tailwind input with the default palette -> "a colour class reads a token, never a raw colour".
 *   - register a library into a frozen table -> "a library file registers into the frame table".
 *   - drop the `dark` check of `vendorSpecsFor` -> "the two map imports are dark behind the studio_maps fact".
 *   - drop the worker or the sheet of the maplibre-gl vendor file -> "the engine file holds its worker and its sheet".
 *   - bundle the engine into the kit file -> "the kit file of the map reads the engine from the frame".
 */
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import path from "node:path";
import vm from "node:vm";

import * as esbuild from "esbuild";
import { compile } from "tailwindcss";
import { describe, expect, it } from "vitest";

import MAIN_SDK from "@/app/build/apps/lib/__fixtures__/mainScreenSdk.json";
import { buildScreenSdk } from "@/app/build/apps/lib/ccBridge";
import { buildScreenVendors, kitSourceVersion, packageOfSpec, screenTailwindInput } from "./frameBuild";
import { LIBRARY_HINT } from "./libraryHints";
import { STUDIO_KIT_ICON_NAMES, frameMarkup, screenIconNames } from "./frameRuntime";
import {
  SCREEN_VENDOR_IMPORTS,
  SCREEN_VENDOR_SPECS,
  compileWithEsbuild,
  loadScreenVendors,
  resolveScreenImport,
  tailwindCandidates,
  vendorLoadOrder,
  vendorSpecsFor,
  type ScreenFiles,
} from "./screenCompile";

const ROOT = path.resolve(__dirname, "../../..");
const PKG = JSON.parse(readFileSync(path.join(ROOT, "package.json"), "utf8")) as {
  dependencies: Record<string, string>;
  devDependencies: Record<string, string>;
};
/** The 12 libraries of STU-CF-R1, open to each code-first org. */
const OPEN = [
  "recharts", "date-fns", "zod", "react-hook-form", "@tanstack/react-table", "papaparse", "three",
  "@react-three/fiber", "@react-three/drei", "mathjs", "@dnd-kit/core", "@dnd-kit/sortable", "@dnd-kit/utilities",
  "@xyflow/react", "@dagrejs/dagre", "motion/react", "@fullcalendar/core", "@fullcalendar/react",
  "@fullcalendar/daygrid", "@fullcalendar/timegrid", "@fullcalendar/list", "@fullcalendar/interaction",
  "react-day-picker", "react-grid-layout", "react-resizable-panels", "echarts", "konva", "react-konva",
  "@tanstack/react-virtual", "cmdk", "embla-carousel-react", "react-markdown", "remark-gfm", "fuse.js", "qrcode",
  "jsbarcode", "signature_pad", "zustand", "@tiptap/react", "@tiptap/starter-kit",
];
const node = esbuild as unknown as Parameters<typeof compileWithEsbuild>[0];
const screen = (index: string): ScreenFiles => ({ "index.tsx": index });
const OK = "export default function S() { return null; }\n";

describe("the curated libraries", () => {
  it("lists the open libraries and the 2 dark map entries, and each package version is the pin in package.json", () => {
    // STU-LAND (task 5554): `xlsx` 0.18.5 left the list (CVE-2023-30533, CVE-2024-22363).
    // STU-MAPS MAPS-1a D3 (task 6291): the engine and the map part, dark behind the `studio_maps` fact.
    expect(SCREEN_VENDOR_SPECS).toEqual([...OPEN, "maplibre-gl", "@cc/ui/maps"]);
    expect(vendorSpecsFor(false)).toEqual(OPEN);
    // An alias pins `npm:<spec>@<version>` under its own name (`zod4`). The app itself draws with `maplibre-gl`, so
    // its pin is in `dependencies`. A kit source has no package: its version is the sha256 of its files (below).
    for (const v of SCREEN_VENDOR_IMPORTS) {
      if (v.source === "kit") continue;
      const name = packageOfSpec(v.pkg ?? v.spec);
      const pin = PKG.devDependencies[name] ?? PKG.dependencies[name];
      expect(pin, v.spec).toBe(v.pkg ? `npm:${v.spec}@${v.version}` : v.version);
    }
    expect(SCREEN_VENDOR_IMPORTS.filter((v) => v.dark).map((v) => v.spec)).toEqual(["maplibre-gl", "@cc/ui/maps"]);
  });

  it("a listed library resolves", () => {
    for (const spec of OPEN) expect(resolveScreenImport(spec, "index.tsx", {}), spec).toEqual({ kind: "vendor", spec });
    for (const spec of SCREEN_VENDOR_SPECS) expect(resolveScreenImport(spec, "index.tsx", {}, true, true), spec).toEqual({ kind: "vendor", spec });
  });

  // MAPS-1a done-when 1 and 11. Off the fact, the words name only the libraries that the org may import, so they are
  // the words of the server port, which reads the same split from `screen_imports.json`
  // (`vendors` and `dark_vendors`).
  it("the two map imports are dark behind the studio_maps fact", () => {
    for (const spec of ["maplibre-gl", "@cc/ui/maps"]) {
      const off = resolveScreenImport(spec, "index.tsx", {}, true, false);
      expect(off.kind, spec).toBe("refused");
      if (off.kind === "refused") {
        expect(off.why).toBe(
          `A screen may not import "${spec}". A screen imports a file of its own, react, react/jsx-runtime, react-dom/client, @cc/ui/blocks, ` +
            `or a library of the list. Mira reads the list with studio_describe(part="libraries"), and the outside kit has it in AGENTS.md.`,
        );
      }
      // The fact needs the code-first fact: off it, main's words.
      expect(resolveScreenImport(spec, "index.tsx", {}, false, true)).toEqual({
        kind: "refused",
        why: `A screen may not import "${spec}". A screen imports a file of its own, react, react/jsx-runtime, react-dom/client or @cc/ui/blocks.`,
      });
      expect(resolveScreenImport(spec, "index.tsx", {}, true, true)).toEqual({ kind: "vendor", spec });
    }
    const on = resolveScreenImport("lodash", "index.tsx", {}, true, true);
    expect(on.kind === "refused" && on.why).toContain("The map imports are maplibre-gl and @cc/ui/maps.");
  });

  it("the compile refuses a map import off the fact, and lists the engine before the part with it", async () => {
    const src = screen('import { MapView } from "@cc/ui/maps";\nvoid MapView;\n' + OK);
    const off = await compileWithEsbuild(node, src, "index.tsx", undefined, true, false);
    expect(off.ok).toBe(false);
    if (!off.ok) expect(off.error.problems?.[0]?.text).toMatch(/may not import "@cc\/ui\/maps"/);
    const on = await compileWithEsbuild(node, src, "index.tsx", undefined, true, true);
    expect(on.ok, JSON.stringify(on)).toBe(true);
    if (on.ok) {
      expect(on.vendors).toEqual(["maplibre-gl", "@cc/ui/maps"]);
      expect(on.js).toContain('__ccScreen.modules["@cc/ui/maps"]');
    }
  });

  it("an unlisted library is refused, and the sentence names the list", async () => {
    const why = resolveScreenImport("lodash", "index.tsx", {});
    expect(why.kind).toBe("refused");
    if (why.kind === "refused") {
      expect(why.why).toMatch(/may not import "lodash"/);
      // STU-LIB-2: the list is long, so the words name the way to read it, not each library.
      expect(why.why).toContain('studio_describe(part="libraries")');
      expect(why.why).not.toContain("maplibre-gl");
      expect(why.why.length).toBeLessThan(400);
    }
    // A subpath is not on the list.
    expect(resolveScreenImport("three/examples/jsm/controls/OrbitControls.js", "index.tsx", {}).kind).toBe("refused");
    expect(resolveScreenImport("recharts/lib/x", "index.tsx", {}).kind).toBe("refused");
    const r = await compileWithEsbuild(node, screen('import _ from "lodash";\n' + OK));
    expect(r.ok).toBe(false);
  });

  it("the compile result lists the libraries that the screen imports", async () => {
    const r = await compileWithEsbuild(
      node,
      screen('import { BarChart } from "recharts";\nimport { format } from "date-fns";\nimport { Canvas } from "@react-three/fiber";\nvoid [BarChart, format, Canvas];\n' + OK),
    );
    expect(r.ok, JSON.stringify(r)).toBe(true);
    if (!r.ok) return;
    // The fiber file needs three, so three comes first.
    expect(r.vendors).toEqual(["recharts", "date-fns", "three", "@react-three/fiber"]);
    expect(r.js).toContain('__ccScreen.modules["recharts"]');
    // A screen with no library lists none.
    const plain = await compileWithEsbuild(node, screen(OK));
    expect(plain.ok && plain.vendors).toEqual([]);
  });

  it("the vendor list holds each library after the ones it needs", () => {
    expect(vendorLoadOrder(["@react-three/drei"])).toEqual(["three", "@react-three/fiber", "zustand", "@react-three/drei"]);
    expect(vendorLoadOrder(["@dnd-kit/sortable", "@dnd-kit/core"])).toEqual(["@dnd-kit/utilities", "@dnd-kit/core", "@dnd-kit/sortable"]);
    expect(vendorLoadOrder(["@xyflow/react", "@dagrejs/dagre"])).toEqual(["@xyflow/react", "@dagrejs/dagre"]);
    expect(vendorLoadOrder(["nope"])).toEqual([]);
  });

  it("the loader reads each file once, in order, and checks the checksum", async () => {
    const crypto = await import("node:crypto");
    const files: Record<string, string> = { "a.js": "var a=1;", "b.js": "var b=2;" };
    const sha = (t: string) => crypto.createHash("sha256").update(t).digest("hex");
    const manifest = { vendors: { recharts: { file: "a.js", version: "1", sha256: sha(files["a.js"]), bytes: 8 }, zod: { file: "b.js", version: "1", sha256: "0".repeat(64), bytes: 8 } } };
    const calls: string[] = [];
    const fake = (async (url: string) => {
      calls.push(url);
      const name = url.split("/vendor/")[1].split("?")[0];
      return name === "manifest.json" ? new Response(JSON.stringify(manifest)) : new Response(files[name]);
    }) as unknown as typeof fetch;
    expect(await loadScreenVendors(["recharts"], fake)).toEqual(["var a=1;"]);
    expect(calls.every((c) => c.startsWith("/studio/screen/vendor/"))).toBe(true);
    await expect(loadScreenVendors(["zod"], fake)).rejects.toThrow(/checksum/);
  });

  it("a library file registers into the frame table, and reads React from the frame", async () => {
    const built = await buildScreenVendors(ROOT, ["papaparse", "date-fns"]);
    expect(built.map((b) => b.spec)).toEqual(["date-fns", "papaparse"]);
    const modules: Record<string, unknown> = {};
    const box: Record<string, unknown> = { process: undefined };
    box.globalThis = box;
    box.__ccScreen = { modules, register: (s: string, m: unknown) => { modules[s] = m; } };
    for (const b of built) {
      expect(b.js).not.toMatch(/\brequire\(/);
      vm.runInNewContext(b.js, box);
    }
    expect(typeof (modules.papaparse as { parse: unknown }).parse).toBe("function");
    expect(typeof (modules["date-fns"] as { format: unknown }).format).toBe("function");
    // A screen that imports a default export of a CommonJS library gets it.
    const r = await compileWithEsbuild(node, screen('import Papa from "papaparse";\nglobalThis.out = Papa.parse("a,b\\n1,2").data;\n' + OK));
    expect(r.ok).toBe(true);
    if (r.ok) {
      vm.runInNewContext(r.js.replace(/globalThis\.__ccScreen\.mount\([^)]*\);?/, ""), box);
      expect(box.out).toEqual([["a", "b"], ["1", "2"]]);
    }
  }, 120_000);

  // STU-LAND review of PR 4156: GHSA-mrhx-c7xc-m3w5 affects zod 3. A saved screen locks to the major of its
  // library, so the `zod` of a screen is zod 4, from the alias `zod4`. The server's openai keeps its own zod 3.
  // Mutation: build the vendor from "zod", not from "zod4" -> red.
  it("the zod of a screen is zod 4, and no file of zod 3 goes into it", async () => {
    const zod = SCREEN_VENDOR_IMPORTS.find((v) => v.spec === "zod");
    expect(zod?.version.split(".")[0]).toBe("4");
    expect(PKG.devDependencies.zod).toBeUndefined();
    const [built] = await buildScreenVendors(ROOT, ["zod"]);
    const fromPackages = built.inputs.filter((p) => p.includes("node_modules/"));
    expect(fromPackages.length).toBeGreaterThan(0);
    expect(fromPackages.filter((p) => !p.startsWith("node_modules/zod4/"))).toEqual([]);
    const modules: Record<string, unknown> = {};
    const box: Record<string, unknown> = { process: undefined };
    box.globalThis = box;
    box.__ccScreen = { modules, register: (s: string, m: unknown) => { modules[s] = m; } };
    vm.runInNewContext(built.js, box);
    const z = modules.zod as { toJSONSchema?: unknown; z?: { string(): { safeParse(v: unknown): { success: boolean } } } };
    // `toJSONSchema` is in the root export of zod 4 only.
    expect(typeof z.toJSONSchema).toBe("function");
    expect(z.z?.string().safeParse("a").success).toBe(true);
  }, 120_000);
});

// STU-LIB-1 (task 7366). A vendor file reads every other library of the list from the frame. So a library that the
// list gains changes the files that import it, and a missing `needs` breaks a saved screen only at run time.
// Mutation: drop "@dnd-kit/utilities" from the `needs` of `@dnd-kit/core` -> red.
describe("each vendor file", () => {
  it("reads from the frame only React and the libraries that it needs, and holds no second React", async () => {
    const built = await buildScreenVendors(ROOT);
    const listed = new Set(SCREEN_VENDOR_SPECS);
    for (const b of built) {
      const needed = new Set(vendorLoadOrder([b.spec]));
      // A subpath that another file provides counts as that file.
      const owner = new Map(SCREEN_VENDOR_IMPORTS.flatMap((v) => (v.provides ?? []).map((p) => [p, v.spec] as const)));
      const read = [...b.js.matchAll(/__ccScreen\.modules\[("(?:[^"\\]|\\.)*")\]/g)].map((m) => JSON.parse(m[1]) as string);
      const reads = read.map((s) => owner.get(s) ?? s);
      expect(reads.filter((s) => s !== b.spec && listed.has(s) && !needed.has(s)), b.spec).toEqual([]);
      expect(b.inputs.filter((p) => /^node_modules\/(.*\/node_modules\/)?(react|react-dom)\//.test(p)), b.spec).toEqual([]);
    }
  }, 300_000);

  it("the React Flow file holds its sheet and the token bridge, in the components layer", async () => {
    const [flow] = await buildScreenVendors(ROOT, ["@xyflow/react"]);
    const has = (text: string) => flow.js.includes(text);
    expect(has('data-cc-vendor","@xyflow/react"')).toBe(true);
    expect(has("@layer properties, theme, base, components, utilities;")).toBe(true);
    expect(has("@layer components {")).toBe(true);
    expect(has("--xy-node-background-color-default: var(--card);")).toBe(true);
    expect(has("url(http")).toBe(false);
    // The bridge holds token reads only.
    const bridge = readFileSync(path.join(ROOT, "src/lib/studio/kit/xyflow-bridge.css"), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
    expect(bridge).not.toMatch(/#[0-9a-f]{3,8}\b|rgba?\(|hsl\(|oklch\(/i);
  }, 120_000);
});

// STU-LIB-2 (task 7367). `studio_describe(part="libraries")` and the outside kit show one line for each library.
describe("the lines of use", () => {
  it("each open library has one line, and no other name has one", () => {
    expect(Object.keys(LIBRARY_HINT).sort()).toEqual([...OPEN].sort());
    for (const [spec, line] of Object.entries(LIBRARY_HINT)) expect(line.length, spec).toBeLessThan(160);
  });
});

describe("the CSS of a screen's own classes", () => {
  const themeCss = screenTailwindInput(ROOT);
  const tw = { api: { compile: (css: string, o?: Record<string, unknown>) => compile(css, o as never) } as never, themeCss };

  it("takes the candidates from the quoted text of the source", () => {
    const c = tailwindCandidates({ "index.tsx": 'const a = <div className="grid grid-cols-3 gap-4 text-muted-foreground" />;\nconst b = `p-2 ${x} md:flex`;' });
    for (const k of ["grid", "grid-cols-3", "gap-4", "text-muted-foreground", "p-2", "md:flex"]) expect(c).toContain(k);
    expect(c).not.toContain("${x}");
  });

  it("takes a class that holds a comma or a > inside its brackets, and no word of prose", () => {
    const c = tailwindCandidates({ "index.tsx": 'const a = <div className="lg:grid-cols-[272px_minmax(0,1fr)_320px] [&>svg]:size-4 w-[min(100%,40rem)]" />;\nconst b = "Load an STL, check it, then save";\n' });
    for (const k of ["lg:grid-cols-[272px_minmax(0,1fr)_320px]", "[&>svg]:size-4", "w-[min(100%,40rem)]"]) expect(c).toContain(k);
    for (const k of ["STL,", "it,"]) expect(c).not.toContain(k);
  });

  it("takes no class with a backslash, a semicolon or a brace: each one can end a rule early", () => {
    const c = tailwindCandidates({ "index.tsx": 'const a = <div className="w-[a\\] h-[a\\b] p-[1px;x] m-[1px}] gap-2" />;\n' });
    expect(c).toContain("gap-2");
    expect(c.filter((k) => /[\\;{}]/.test(k))).toEqual([]);
  });

  it("draws the columns of a layout with minmax: the three columns of the owner's app (2026-12-10)", async () => {
    const r = await compileWithEsbuild(node, screen('export default function S() { return <div className="grid grid-cols-1 lg:grid-cols-[272px_minmax(0,1fr)_320px] [&>svg]:size-4" />; }\n'), "index.tsx", tw);
    expect(r.ok, JSON.stringify(r)).toBe(true);
    if (!r.ok) return;
    expect(r.css).toMatch(/grid-template-columns:\s*272px minmax\(0,\s*1fr\) 320px/);
    expect(r.css).toMatch(/>\s*svg/);
  });

  it("builds the CSS of the classes of a screen", async () => {
    const r = await compileWithEsbuild(node, screen('export default function S() { return <div className="grid grid-cols-3 gap-4 text-muted-foreground bg-card" />; }\n'), "index.tsx", tw);
    expect(r.ok, JSON.stringify(r)).toBe(true);
    if (!r.ok) return;
    expect(r.css).toMatch(/\.grid-cols-3\s*{[^}]*repeat\(3/);
    expect(r.css).toMatch(/\.gap-4\s*{/);
    expect(r.css).toMatch(/\.text-muted-foreground\s*{[^}]*var\(--muted-foreground\)/);
    expect(r.css).toMatch(/\.bg-card\s*{[^}]*var\(--card\)/);
  });

  it("a colour class reads a token, never a raw colour", async () => {
    const r = await compileWithEsbuild(node, screen('export default function S() { return <div className="bg-red-500 text-white border-blue-300 bg-primary" />; }\n'), "index.tsx", tw);
    expect(r.ok).toBe(true);
    if (!r.ok) return;
    expect(r.css).not.toMatch(/\.bg-red-500|\.text-white|\.border-blue-300/);
    expect(r.css).not.toMatch(/oklch\(|#[0-9a-f]{3,8}\b|rgb\(/i);
    expect(r.css).toMatch(/\.bg-primary/);
  });
});

// ── STU-LAND (task 5554), item 4 of the verifier: off the code-first fact, a live screen's frame is main's ────
describe("the frame of a live screen off STUDIO_CODE_FIRST_ORGS", () => {
  const themeCss = screenTailwindInput(ROOT);
  const tw = { api: { compile: (css: string, o?: Record<string, unknown>) => compile(css, o as never) } as never, themeCss };

  it("loads no library and holds no CSS of its own classes, so the frame is main's assembly", async () => {
    // A screen as a member wrote it before the kit: it imports no curated library, and it names a class that kit.css
    // does not hold. The compile of today gives it CSS of its own classes, and on the fact that CSS joins the frame.
    const src = 'import { useState } from "react";\nexport default function S() { const [n] = useState(1); return <div className="grid grid-cols-3 gap-4">{n}</div>; }\n';
    const r = await compileWithEsbuild(node, screen(src), "index.tsx", tw);
    expect(r.ok, JSON.stringify(r)).toBe(true);
    if (!r.ok) return;
    // Lazy: a screen that imports no curated library gets no library file, so no library reaches its frame.
    expect(r.vendors).toEqual([]);
    expect(await loadScreenVendors(r.vendors)).toEqual([]);
    expect(r.css).toMatch(/\.grid-cols-3/);
    // The frame as CustomScreen builds it with the fact off: main's SDK, then the runtime and the screen code, and the
    // kit CSS only. The runtime asset is the one file of every org, so it is held fixed here.
    const RUNTIME = { js: "/* runtime */", css: "/* kit */" };
    const codeFirst = false as boolean; // the expression of CustomScreen, with the fact off
    const css = codeFirst && r.css ? `${RUNTIME.css}\n${r.css}` : RUNTIME.css;
    const off = buildScreenSdk({ slug: MAIN_SDK.slug, nonce: MAIN_SDK.nonce, codeFirst: false })
      + frameMarkup([RUNTIME.js, ...(await loadScreenVendors(r.vendors)), r.js], css);
    const main = MAIN_SDK.script + frameMarkup([RUNTIME.js, r.js], RUNTIME.css);
    expect(off).toBe(main);
    expect(off).not.toContain("grid-cols-3 {");
    // And main's icon list: no icon of the studio kit reaches the frame of a screen that names none.
    const icons = screenIconNames(screen(src), false);
    for (const n of STUDIO_KIT_ICON_NAMES) expect(icons).not.toContain(n);
    expect(screenIconNames(screen(src), true)).toEqual(expect.arrayContaining([...STUDIO_KIT_ICON_NAMES]));
  }, 120_000);
});

describe("the compile off STUDIO_CODE_FIRST_ORGS keeps main's import rule (STU-LAND)", () => {
  it("refuses a curated library with main's words, and reads no CSS asset in the worker", async () => {
    // Mutation: resolve a vendor with the fact off, or read the Tailwind asset with it off -> red.
    const on = resolveScreenImport("date-fns", "index.tsx", {}, true);
    expect(on).toEqual({ kind: "vendor", spec: "date-fns" });
    const off = resolveScreenImport("date-fns", "index.tsx", {}, false);
    expect(off).toEqual({
      kind: "refused",
      why: 'A screen may not import "date-fns". A screen imports a file of its own, react, react/jsx-runtime, react-dom/client or @cc/ui/blocks.',
    });
    const r = await compileWithEsbuild(node, screen('import { format } from "date-fns";\nexport default function S() { return format(new Date(0), "yyyy"); }\n'), "index.tsx", undefined, false);
    expect(r.ok).toBe(false);
    if (r.ok) return;
    expect(r.error.code).toBe("compile_failed");
    const worker = readFileSync(path.join(ROOT, "src/lib/studio/screenCompile.worker.ts"), "utf8").replace(/\r\n/g, "\n");
    expect(worker).toContain("const tw = codeFirst ? await loadTailwind() : undefined;");
    expect(worker).toContain("const codeFirst = req.codeFirst === true;");
    const client = readFileSync(path.join(ROOT, "src/lib/studio/screenCompile.ts"), "utf8").replace(/\r\n/g, "\n");
    // MAPS-1a: the message off the map fact is main's message, and the fact is part of the cache key.
    expect(client).toContain("w.postMessage((maps ? { id, files, entry, codeFirst, maps } : { id, files, entry, codeFirst }) satisfies WorkerRequest);");
    expect(client).toContain('const key = await compileKey(files, runtimeVersion, entry) + (codeFirst ? ":cf" : "") + (maps ? ":maps" : "");');
    expect(client).toContain("const maps = codeFirst && mapsFact;");
    expect(worker).toContain("const maps = codeFirst && req.maps === true;");
  }, 120_000);
});

// ── STU-MAPS MAPS-1a D3 and done-when 9 (task 6291): the two vendor files of the map ──────────────────────────
describe("the vendor files of the map", () => {
  it("the engine file holds its worker and its sheet, and has the version of package.json", async () => {
    const [engine] = await buildScreenVendors(ROOT, ["maplibre-gl"]);
    // A file of 1.7 MB: each check reads a boolean, so a failure prints no file.
    const has = (text: string) => engine.js.includes(text);
    expect(engine.version).toBe(PKG.dependencies["maplibre-gl"]);
    expect(has(`"${PKG.dependencies["maplibre-gl"]}"`)).toBe(true);
    // The worker crosses as a blob: URL with the suffix of a classic worker (the spike of task 6235). Its last
    // `export` came off, so it runs as a classic script.
    expect(has("URL.createObjectURL(new Blob([")).toBe(true);
    expect(has('"#.cjs"')).toBe(true);
    expect(has("self.worker=new")).toBe(true);
    expect(/export\s*\{[^}]*as default\}/.test(engine.js)).toBe(false);
    // The sheet of the engine goes first in the head.
    expect(has('data-cc-vendor","maplibre-gl"')).toBe(true);
    expect(has(".maplibregl-map")).toBe(true);
    expect(has("h.insertBefore(s,h.firstChild)")).toBe(true);
    expect(engine.inputs.some((p) => p.startsWith("node_modules/maplibre-gl/"))).toBe(true);
  }, 120_000);

  it("the kit file of the map reads the engine from the frame, and its version is the sha256 of its files", async () => {
    const [kit] = await buildScreenVendors(ROOT, ["@cc/ui/maps"]);
    // One map part: MapView, through the kit source, and no second copy of the engine.
    expect(kit.inputs).toEqual(expect.arrayContaining(["src/components/ui/MapView.tsx", "src/lib/studio/kit/maps.tsx", "src/lib/maps/requests.ts"]));
    expect(kit.inputs.filter((p) => p.startsWith("node_modules/maplibre-gl/"))).toEqual([]);
    expect(kit.inputs).not.toContain("src/lib/maps/host.ts");
    expect(kit.js.includes('__ccScreen.modules["maplibre-gl"]')).toBe(true);
    // The icon shim, never a copy of lucide-react.
    expect(kit.inputs.filter((p) => p.includes("lucide-react"))).toEqual([]);
    // Its sheet: the frame CSS of its own files, first in the head. It holds the classes of MapView.
    expect(kit.js.includes('data-cc-vendor","@cc/ui/maps"')).toBe(true);
    expect(/\.w-72\b/.test(kit.js)).toBe(true);
    // The pin of a kit source, in place of a pin of package.json: the sha256 of the repo files that went in, in path
    // order, each as its path, a zero byte, its bytes and a zero byte. The test hashes them itself.
    const own = kit.inputs.filter((p) => !p.includes("node_modules/") && !p.includes(":") && p.startsWith("src/")).sort();
    const hash = createHash("sha256");
    for (const f of own) hash.update(f).update("\u0000").update(readFileSync(path.join(ROOT, f))).update("\u0000");
    expect(kit.version).toBe(`kit-${hash.digest("hex").slice(0, 12)}`);
    // A change of one file of the part is a new version.
    expect(kitSourceVersion(ROOT, own.filter((f) => f !== "src/components/ui/MapView.tsx"))).not.toBe(kit.version);
    expect(kit.sha256).toBe(createHash("sha256").update(kit.js).digest("hex"));
  }, 120_000);
});

// Task 7378. The rich text editor of a screen: one core for the frame, and the paste guard in the same file.
describe("the text editor of a screen", () => {
  it("puts the paste guard and the one Tiptap core in the file of @tiptap/react", async () => {
    const built = await buildScreenVendors(ROOT, ["@tiptap/react", "@tiptap/starter-kit"]);
    const [react, kit] = built.map((v) => v.inputs);
    expect(react).toContain("src/lib/studio/kit/tiptap-guard.ts");
    expect(react).toContain("src/lib/editor/pasteGuard.ts");
    const core = /node_modules\/(@tiptap\/core|prosemirror-(state|model|view))\//;
    expect(react.some((f) => core.test(f))).toBe(true);
    // A second copy makes two plugin keys and two schemas, and the guard would miss the editor.
    expect(kit.filter((f) => core.test(f))).toEqual([]);
  }, 60_000);
});
