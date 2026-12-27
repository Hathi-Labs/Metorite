/**
 * The frame runtime and the kit entry of a custom screen (L4a, task 4784).
 *
 * Each `describe` holds one done-when of the row `ai_studio_rows/L4.md` L4a:
 *  1. each export of `@cc/ui/blocks` re-exports a file that app code imports, and
 *     the entry declares no component;
 *  2. the kit closure holds no `next/navigation`, no `fetch(` and no `useCachedResource`,
 *     and the build refuses a closure that does;
 *  3. the React of the frame is the `react` of package.json, and `createRoot` from
 *     `react-dom/client` compiles;
 *  6. tsc emits declaration files for the entry.
 * And the pins of the frame stylesheet (pin 3) and of the fixture screen.
 *
 * The browser half is `e2e/studio-kit-frame.spec.ts`.
 */
import { readFileSync, readdirSync, statSync } from "node:fs";
import path from "node:path";
import vm from "node:vm";

import ts from "typescript";
import { describe, expect, it, vi } from "vitest";

import * as blocks from "@cc/ui/blocks";
import * as AppIcon from "@/components/Icon";
import { Tabs as KitTabs } from "./kit/tabs";
import { KIT_PART_NAMES } from "./kit/partNames";
import * as AppBlockState from "@/components/studio/StudioBlockState";
import * as AppDetail from "@/components/studio/StudioDetail";
import * as AppForm from "@/components/studio/StudioForm";
import * as AppBoard from "@/components/studio/StudioBoard";
import * as AppTable from "@/components/studio/StudioTable";
import * as AppStat from "@/components/studio/StudioStat";
import * as AppButton from "@/components/ui/Button";
import * as KitCheckbox from "./kit/checkbox";
import * as AppInput from "@/components/ui/Input";
import * as KitToast from "./kit/toast";
import { arrowFor } from "@/components/ui/SelectButton";
import { ENTITY_ICONS } from "@/components/ui/EntityPill";

import { FRAME_CSP, SCREEN_MAP_CSP, buildSrcDoc } from "@/lib/theme/sandbox-frame";
import { SCREEN_ICON_CAP } from "@/components/SandboxedHtml";
import { THEME } from "@/lib/theme/themes";

import { buildFrameBundle, buildFrameCss, buildScreenRuntime, kitClosure } from "./frameBuild";
import {
  COLOUR_LITERAL,
  FRAME_COLOUR_ALIASES,
  KIT_BLOCKS_ENTRY,
  KIT_ICON_NAMES,
  KIT_ICON_SHIM,
  KIT_LINK_SHIM,
  KIT_MARKDOWN_SHIM,
  KIT_PICKER_SHIM,
  KIT_WRITES_SHIM,
  MAP_KIT_ICON_NAMES,
  frameAliasCss,
  frameMarkup,
  refusedIn,
  refusedSpecifier,
  screenIconNames,
} from "./frameRuntime";
import { openThroughParent } from "./kitLink";

const ROOT = path.resolve(__dirname, "../../..");
const SRC = path.join(ROOT, "src");
const ENTRY = path.join(ROOT, KIT_BLOCKS_ENTRY);
const FIXTURE = path.join(SRC, "lib", "studio", "kitScreenFixture.tsx");
const PKG = JSON.parse(readFileSync(path.join(ROOT, "package.json"), "utf8")) as { dependencies: Record<string, string> };

/** Every .ts/.tsx under src/ that is not a test. */
function sourceFiles(dir = SRC): string[] {
  const out: string[] = [];
  for (const name of readdirSync(dir)) {
    const full = path.join(dir, name);
    if (statSync(full).isDirectory()) out.push(...sourceFiles(full));
    else if (/\.tsx?$/.test(name) && !/\.test\.tsx?$/.test(name)) out.push(full);
  }
  return out;
}

/** The file that a specifier names, with no extension, or null for a package. */
function target(spec: string, from: string): string | null {
  if (spec.startsWith("@/")) return path.join(SRC, spec.slice(2));
  if (spec.startsWith(".")) return path.resolve(path.dirname(from), spec).replace(/\.tsx?$/, "");
  return null;
}

function parse(file: string): ts.SourceFile {
  return ts.createSourceFile(file, readFileSync(file, "utf8"), ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
}

/** The module specifiers that a file imports or re-exports. */
function specifiers(file: string): string[] {
  return parse(file).statements.flatMap((s) =>
    (ts.isImportDeclaration(s) || ts.isExportDeclaration(s)) && s.moduleSpecifier && ts.isStringLiteral(s.moduleSpecifier)
      ? [s.moduleSpecifier.text]
      : [],
  );
}

/** The text of one `@layer <name> { … }` block of a stylesheet. */
function layerBody(css: string, name: string): string {
  const at = css.indexOf(`@layer ${name} {`);
  if (at < 0) return "";
  let depth = 0;
  for (let i = css.indexOf("{", at); i < css.length; i++) {
    if (css[i] === "{") depth++;
    else if (css[i] === "}" && --depth === 0) return css.slice(at, i + 1);
  }
  return css.slice(at);
}

describe("1. @cc/ui/blocks only re-exports files that the app imports", () => {
  const entry = parse(ENTRY);

  it("declares nothing: each statement is an `export … from`", () => {
    const own = entry.statements.filter((s) => !(ts.isExportDeclaration(s) && s.moduleSpecifier));
    expect(own.map((s) => s.getText().slice(0, 60))).toEqual([]);
    expect(readFileSync(ENTRY, "utf8")).not.toMatch(/<[A-Za-z]|=>|\bfunction\b|\bclass\b|\bconst\b/);
  });

  it("re-exports only files that a file of the app imports", () => {
    const own = new Set([ENTRY, FIXTURE].map((f) => f.replace(/\.tsx?$/, "")));
    const app = sourceFiles().filter((f) => !own.has(f.replace(/\.tsx?$/, "")) && !f.includes(`${path.sep}lib${path.sep}studio${path.sep}frame`));
    const imported = new Set(app.flatMap((f) => specifiers(f).map((s) => target(s, f)).filter((t): t is string => t !== null)));
    // STU-CF-R1 (task 5547): the folder `lib/studio/kit/` holds the shadcn-named parts of the kit.
    // They are built on parts of the app and only the entry imports them. `kit/kit.test.tsx` holds
    // that each of them imports parts of the app and nothing else.
    const reexported = specifiers(ENTRY)
      .map((s) => target(s, ENTRY))
      .filter((t) => t === null || !t.split(path.sep).join("/").includes("/lib/studio/kit/"));
    expect(reexported.length).toBeGreaterThan(0);
    for (const t of reexported) {
      expect(t, "a kit export must come from a file of the app").not.toBeNull();
      expect(imported.has(t as string), `${t} is not imported by any app file`).toBe(true);
    }
  });

  it("each value export is the same object that the app draws", () => {
    expect(blocks.StudioStat).toBe(AppStat.StudioStat);
    expect(blocks.StudioBlockState).toBe(AppBlockState.default);
    expect(blocks.StudioDetail).toBe(AppDetail.default);
    expect(blocks.StudioForm).toBe(AppForm.default);
    expect(blocks.StudioTable).toBe(AppTable.default);
    expect(blocks.StudioBoard).toBe(AppBoard.default);
    expect(blocks.Tabs).toBe(KitTabs);
    expect(blocks.Button).toBe(AppButton.default);
    expect(blocks.Icon).toBe(AppIcon.default);
    expect(blocks.Input).toBe(AppInput.Input);
    expect(blocks.Textarea).toBe(AppInput.Textarea);
    // The kit checkbox wraps the app checkbox and adds `onCheckedChange` (task 6673).
    expect(blocks.Checkbox).toBe(KitCheckbox.Checkbox);
    // The kit hook wraps the app hook and adds `toast()` (STU-CF-R3, task 5554).
    expect(blocks.useToast).toBe(KitToast.useToast);
    // The first 13 names are the app parts. The rest are the shadcn-named parts of
    // `lib/studio/kit/` (STU-CF-R1), listed in `kit/kit.test.tsx`.
    const own = [
      "Button", "Checkbox", "Icon", "Input", "StudioBlockState", "StudioBoard", "StudioDetail", "StudioForm",
      "StudioStat", "StudioTable", "Tabs", "Textarea", "useToast",
    ];
    expect(Object.keys(blocks).sort().filter((k) => !KIT_PART_NAMES.includes(k))).toEqual(own);
  });
});

describe("2. the kit closure stays inside the frame", () => {
  it("holds the blocks, the controls and the link shim, and no file of Next", async () => {
    const closure = await kitClosure(ROOT);
    for (const f of [
      KIT_BLOCKS_ENTRY,
      "src/components/studio/StudioStat.tsx",
      "src/components/studio/StudioBlockState.tsx",
      "src/components/studio/StudioDetail.tsx",
      "src/components/studio/StudioForm.tsx",
      KIT_PICKER_SHIM,
      "src/components/studio/StudioTable.tsx",
      "src/components/studio/StudioBoard.tsx",
      KIT_WRITES_SHIM,
      "src/components/Tabs.tsx",
      "src/components/ui/Button.tsx",
      "src/components/ui/Input.tsx",
      "src/components/ui/Checkbox.tsx",
      "src/components/ui/Toast.tsx",
      "src/components/Icon.tsx",
      KIT_LINK_SHIM,
    ]) expect(closure).toContain(f);
    for (const f of closure) {
      const text = readFileSync(path.join(ROOT, f), "utf8");
      expect(text, f).not.toMatch(/["']next\/navigation["']/);
      expect(refusedIn(text), f).toEqual([]);
    }
  });

  it("refuses next/navigation, fetch( and useCachedResource", async () => {
    expect(refusedSpecifier("next/navigation")).toMatch(/next\/navigation/);
    expect(refusedSpecifier("next/image")).toMatch(/next\/image/);
    expect(refusedSpecifier("next/link")).toBeNull();
    expect(refusedSpecifier("react")).toBeNull();
    expect(refusedIn("const r = await fetch(url)")).toHaveLength(1);
    expect(refusedIn("useCachedResource(key)")).toHaveLength(1);
    // The build itself refuses: a bad specifier and a bad file in the closure.
    await expect(buildFrameBundle('import { useRouter } from "next/navigation"; console.log(useRouter);', ROOT, ROOT))
      .rejects.toThrow(/next\/navigation/);
    await expect(buildFrameBundle('import { getPackage } from "./src/lib/studio/realDoor"; console.log(getPackage);', ROOT, ROOT))
      .rejects.toThrow(/refuses src\/lib\/studio\/realDoor\.ts: `fetch\(`/);
  });

  it("draws `next/link` as a plain anchor", async () => {
    const { js, inputs } = await buildFrameBundle('import Link from "next/link"; console.log(Link);', ROOT, ROOT);
    expect(inputs).toContain(KIT_LINK_SHIM);
    expect(inputs.some((p) => p.includes("node_modules/next/"))).toBe(false);
    expect(js).toContain('"a"');
  });
});

describe("3. the frame runs the React of the app", () => {
  it("bundles react and react-dom/client at the version of package.json, never preact", async () => {
    const entry = [
      'import { version } from "react";',
      'import { createRoot } from "react-dom/client";',
      "globalThis.__frame = { version, createRoot: typeof createRoot };",
    ].join("\n");
    const { js, inputs } = await buildFrameBundle(entry, ROOT, ROOT);
    expect(inputs.some((p) => p.startsWith("node_modules/react-dom/"))).toBe(true);
    expect(inputs.some((p) => p.includes("preact"))).toBe(false);
    const box: Record<string, unknown> = {};
    box.globalThis = box;
    box.window = box;
    vm.runInNewContext(js, box);
    const frame = box.__frame as { version: string; createRoot: string };
    expect(frame.version).toBe(PKG.dependencies.react);
    expect(PKG.dependencies["react-dom"]).toBe(PKG.dependencies.react);
    expect(frame.createRoot).toBe("function");
  });
});

describe("6. tsc emits declaration files for the entry", () => {
  it("writes artifactUiBlocks.d.ts with each export", () => {
    const config = ts.getParsedCommandLineOfConfigFile(path.join(ROOT, "tsconfig.json"), {}, {
      ...ts.sys,
      onUnRecoverableConfigFileDiagnostic: (d) => { throw new Error(String(d.messageText)); },
    });
    if (!config) throw new Error("tsconfig.json did not parse");
    const options: ts.CompilerOptions = {
      ...config.options,
      noEmit: false,
      declaration: true,
      emitDeclarationOnly: true,
      incremental: false,
      tsBuildInfoFile: undefined,
      outDir: path.join(ROOT, ".kit-dts"),
      rootDir: ROOT,
    };
    const written = new Map<string, string>();
    const program = ts.createProgram([ENTRY], options);
    const result = program.emit(undefined, (name, text) => { written.set(name, text); });
    expect(result.emitSkipped).toBe(false);
    const dts = [...written.entries()].find(([name]) => name.endsWith("artifactUiBlocks.d.ts"));
    expect(dts, [...written.keys()].join("\n")).toBeDefined();
    for (const name of [
      "StudioStat", "StudioBlockState", "Tabs", "Button", "Icon", "StudioDataDoor",
      "Input", "Textarea", "Checkbox", "useToast", "ToastApi",
      "StudioDetail", "StudioDetailProps", "FieldSpec",
      "StudioForm", "StudioFormProps",
      "StudioTable", "StudioTableProps", "StudioBoard", "StudioBoardProps",
    ]) {
      expect(dts?.[1]).toContain(name);
    }
    expect([...written.keys()].some((n) => n.endsWith("StudioStat.d.ts"))).toBe(true);
    const errors = ts.getPreEmitDiagnostics(program, program.getSourceFile(ENTRY));
    expect(errors.map((d) => ts.flattenDiagnosticMessageText(d.messageText, "\n"))).toEqual([]);
  }, 60_000);
});

describe("the frame stylesheet (L4 pin 3)", () => {
  it("builds utilities from the kit closure only, and aliases each colour token to --cc-*", async () => {
    const css = await buildFrameCss(await kitClosure(ROOT), ROOT);
    // From the closure: StudioStat writes `bg-card` and `rounded-xl`.
    expect(css).toMatch(/\.bg-card\s*\{/);
    expect(css).toMatch(/\.rounded-xl\s*\{/);
    // Not from the closure: a class that no part of the kit writes.
    expect(css).not.toMatch(/\.grid-cols-11\s*\{/);
    // app-tokens.ts is the only writer of --cc-*.
    expect(css).not.toMatch(/(^|[\s;{])--cc-[a-z0-9-]+\s*:/);
    // Each colour token of the app that the CSS reads is an alias of a --cc-* value.
    const globals = readFileSync(path.join(SRC, "app", "globals.css"), "utf8");
    const appColours = new Set([...globals.matchAll(/--color-[a-z0-9-]+:\s*var\((--[a-z0-9-]+)\)/g)].map((m) => m[1]));
    const read = new Set([...css.matchAll(/var\((--[a-z0-9-]+)/g)].map((m) => m[1]));
    const unaliased = [...read].filter((v) => appColours.has(v) && !(v in FRAME_COLOUR_ALIASES));
    // These are read only by the rules of the app shell, never by a kit block (checked below).
    const utilities = layerBody(css, "utilities");
    expect(utilities).toContain(".bg-card");
    const kitUnaliased = unaliased.filter((v) => utilities.includes(`var(${v})`));
    expect(kitUnaliased).toEqual([]);
    expect(css).toContain(frameAliasCss());
  }, 60_000);

  it("leaves no colour value in a token block of the frame", async () => {
    const css = await buildFrameCss(await kitClosure(ROOT), ROOT);
    const postcss = (await import("postcss")).default;
    const bad: string[] = [];
    postcss.parse(css).walkRules((rule) => {
      if (!rule.selectors.every((s) => [":root", ":host", ".light"].includes(s.trim()))) return;
      rule.walkDecls((d) => {
        if (d.prop.startsWith("--") && COLOUR_LITERAL.test(d.value)) bad.push(`${d.prop}: ${d.value}`);
      });
    });
    expect(bad).toEqual([]);
  }, 60_000);

  it("the one frame of buildSrcDoc gives a screen the tokens, the CSP and the bridge, and no artifact styles", () => {
    const screen = buildSrcDoc("<div></div>", THEME, "light", {}, "classic", "screen");
    const artifact = buildSrcDoc("<div></div>", THEME, "light", {});
    for (const doc of [screen, artifact]) {
      expect(doc).toContain(`content="${FRAME_CSP}"`);
      expect(doc).toMatch(/--cc-card:/);
      expect(doc).toContain("window.ccAction");
    }
    // Unlayered native control styles would beat each utility of a kit block.
    expect(artifact).toContain("button, .cc-btn {");
    expect(screen).not.toContain("button, .cc-btn {");
    expect(screen).not.toContain(".cc-card {");
    // STU-MAPS MAPS-1a done-when 2: a screen with the map fact gets FRAME_CSP plus `worker-src blob:` and nothing
    // more. The artifact frame keeps FRAME_CSP with the fact too. Mutation: drop `maps &&` or `kind === "screen" &&`
    // from the CSP pick of buildSrcDoc -> red.
    const mapScreen = buildSrcDoc("<div></div>", THEME, "light", {}, "classic", "screen", true);
    expect(mapScreen).toContain(`content="${SCREEN_MAP_CSP}"`);
    expect(SCREEN_MAP_CSP.slice(FRAME_CSP.length)).toBe("; worker-src blob:");
    expect(buildSrcDoc("<div></div>", THEME, "light", {}, "classic", "artifact", true)).toContain(`content="${FRAME_CSP}"`);
    expect(screen).not.toContain("worker-src");
  });

  it("puts the stylesheet before the root, and escapes a closing tag", () => {
    const html = frameMarkup('x("</script>")', "a{content:'</style>'}");
    expect(html.indexOf("<style")).toBeLessThan(html.indexOf('id="root"'));
    expect(html).not.toMatch(/<\/script>"\)/);
    expect(html).toContain("<\\/style>");
    expect(html).toContain('addEventListener("load"');
  });
});

// L1a S1 (task 4785). Mutation: put the old text form back
// (`<script>…${js.replace(/<\/(script)/gi, …)}…</script>`), and this case fails on `<!--`.
describe("S1: the code of a screen crosses as JSON text", () => {
  const HOSTILE = [
    'const a = "<!--<script>";',
    "const b = `</script><!--<script>`;",
    "const c = /<!--<script>/u;",
    "/* <!--<script> </script> */",
    "// <!--<script>",
  ].join("\n");

  it("leaves no `<` in the script element, so the parser never leaves script data", () => {
    const html = frameMarkup([HOSTILE, "window.__second = 1;"], "a{}");
    const open = html.indexOf("<script>");
    const close = html.indexOf("</script>", open);
    expect(open).toBeGreaterThan(0);
    expect(close).toBe(html.lastIndexOf("</script>"));
    const body = html.slice(open + "<script>".length, close);
    expect(body).not.toContain("<");
    expect(body).toContain("new Function(s[i])");
  });

  it("runs each script in order, with the text the member wrote", () => {
    const html = frameMarkup([HOSTILE + "\nwindow.__first = [a, b, String(c)];", "window.__second = window.__first.length;"], "a{}");
    const body = html.slice(html.indexOf("<script>") + 8, html.lastIndexOf("</script>"));
    const box: Record<string, unknown> = {};
    let onLoad: (() => void) | null = null;
    const removed: unknown[] = [];
    const el = { parentNode: { removeChild: (x: unknown) => removed.push(x) } };
    box.document = { currentScript: el };
    box.window = { addEventListener: (_: string, fn: () => void) => { onLoad = fn; } };
    box.Function = function (src: string) { return () => vm.runInNewContext(src, { window: box.window, String }); };
    vm.runInNewContext(body, box);
    expect(onLoad).not.toBeNull();
    // L1a fix round, P1-1: the script left the DOM before the load, so screen code reads no script of the frame.
    // Mutation: drop the removeChild from frameMarkup, and this line fails.
    expect(removed).toEqual([el]);
    (onLoad as unknown as () => void)();
    const w = box.window as Record<string, unknown>;
    expect(w.__first).toEqual(["<!--<script>", "</script><!--<script>", "/<!--<script>/u"]);
    expect(w.__second).toBe(3);
  });
});

/**
 * Files of the closure whose icon names no kit block draws. `statusAccent.ts`
 * holds the glyphs of a task status and a pull request for `TaskMeta`, and the
 * kit reads only its hues. `taskCard.ts` holds the glyphs of the chips of a task
 * card. Only the chip row of `TaskMeta` draws them, and the kit takes only
 * `ParentCrumb` from that file (through `TaskCardShell`).
 */
const ICON_TABLES_NOT_DRAWN = new Set(["src/lib/statusAccent.ts", "src/lib/taskCard.ts"]);

/** The icon names that the files of the kit closure draw by themselves. */
function kitIconLiterals(files: readonly string[]): Set<string> {
  const out = new Set<string>();
  for (const f of files) {
    if (ICON_TABLES_NOT_DRAWN.has(f)) continue;
    const text = readFileSync(path.join(ROOT, f), "utf8").replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:"'`\\])\/\/[^\n]*/g, "$1");
    for (const m of text.matchAll(/<Icon\b[^>]*?\bname="([A-Za-z0-9]+)"/g)) out.add(m[1]);
    for (const m of text.matchAll(/<Icon\b[^>]*?\bname=\{([^}]*)\}/g)) {
      for (const q of m[1].matchAll(/"([A-Z][A-Za-z0-9]+)"/g)) out.add(q[1]);
    }
    for (const m of text.matchAll(/\bicon:\s*"([A-Z][A-Za-z0-9]+)"/g)) out.add(m[1]);
    // `<Button icon="X">`, and a glyph table as the `ICONS` of `Toast.tsx`.
    for (const m of text.matchAll(/\bicon="([A-Z][A-Za-z0-9]*)"/g)) out.add(m[1]);
    for (const m of text.matchAll(/\bICONS\b[^=;]*=\s*\{([^}]*)\}/g)) {
      for (const q of m[1].matchAll(/"([A-Z][A-Za-z0-9]*)"/g)) out.add(q[1]);
    }
  }
  return out;
}

describe("the runtime asset of a screen (L1a D3)", () => {
  // The size limit holds for the whole `runtime.js`, as `build-screen-runtime.mjs` writes it. A new
  // kit block that takes it to 400 KB or more with brotli fails here (L4d, tasks 4884 and 5158).
  it("holds React 19.2.4, the kit and the shims, and no copy of lucide-react, under 400 KB with brotli", async () => {
    const { js, css, version, inputs } = await buildScreenRuntime(ROOT);
    expect(inputs).toContain(KIT_ICON_SHIM);
    expect(inputs).toContain(KIT_LINK_SHIM);
    expect(inputs).toContain(KIT_MARKDOWN_SHIM);
    expect(inputs).toContain("src/components/studio/StudioDetail.tsx");
    expect(inputs).toContain("src/components/studio/StudioForm.tsx");
    expect(inputs).toContain(KIT_PICKER_SHIM);
    expect(inputs).toContain("src/components/studio/StudioTable.tsx");
    expect(inputs).toContain("src/components/studio/StudioBoard.tsx");
    expect(inputs).toContain(KIT_WRITES_SHIM);
    expect(inputs).not.toContain("src/components/studio/gridWrites.ts");
    expect(inputs).toContain("src/lib/studio/screenRuntime.ts");
    expect(inputs.some((p) => p.includes("lucide-react"))).toBe(false);
    expect(inputs).not.toContain("src/lib/icons.tsx");
    expect(inputs.some((p) => p.includes("preact"))).toBe(false);
    const { brotliCompressSync, constants } = await import("node:zlib");
    const br = brotliCompressSync(Buffer.from(js), { params: { [constants.BROTLI_PARAM_QUALITY]: 11 } }).length;
    expect(br, `runtime.js is ${br} bytes with brotli`).toBeLessThan(400_000);
    expect(css).toContain(frameAliasCss());
    expect(version).toMatch(/^[0-9a-f]{16}$/);
    const box: Record<string, unknown> = {};
    box.globalThis = box;
    // The frame has a document, and this box has none. The browser build of the
    // entity decoder of `react-markdown` makes one element when it loads. So the
    // box gives that one call. `window.document` stays absent, so `react-dom`
    // does not probe a DOM.
    box.window = {};
    box.document = { createElement: () => ({}) };
    vm.runInNewContext(js, box);
    const rt = box.__ccScreen as { react: string; modules: Record<string, unknown>; mount: unknown };
    expect(rt.react).toBe(PKG.dependencies.react);
    expect(Object.keys(rt.modules).sort()).toEqual(["@cc/ui/blocks", "react", "react-dom", "react-dom/client", "react/jsx-runtime"]);
    expect(typeof rt.mount).toBe("function");
  }, 120_000);

  it("names each icon that the kit draws by itself, so the parent sends its SVG", async () => {
    const literal = kitIconLiterals(await kitClosure(ROOT));
    // `StudioDetail` draws tag and person pills. `EntityPill` names their icons in
    // a table by kind, which the scan does not read. An agent is a kind of person.
    const pills = [ENTITY_ICONS.tag, ENTITY_ICONS.agent] as string[];
    // A select of `StudioForm` picks its arrow with `arrowFor`, which the scan does not read.
    const arrows = [arrowFor("", ""), arrowFor("a", "")];
    // The grid of `StudioTable` names two icons as kebab text (`<TemplateHead icon=` and
    // `<TIcon name=`), which the scan does not read.
    const grid = readFileSync(path.join(ROOT, "src/components/genui/DataGrid.tsx"), "utf8");
    const templated = [...grid.matchAll(/<(?:TemplateHead icon|TIcon name)="([a-z0-9-]+)"/g)]
      .map((m) => m[1].replace(/(^|-)([a-z0-9])/g, (_, _dash, c: string) => c.toUpperCase()));
    expect(templated).toEqual(["Table2", "ArrowRight"]);
    expect([...new Set([...literal, ...pills, ...arrows, ...templated])].sort()).toEqual([...KIT_ICON_NAMES].sort());
    // STU-FILE slice 8: the map of a screen holds each kit name and room for the names of the screen.
    // Mutation (2026-12-09): set the screen cap back to 40 -> red, and the Download icon of FileView goes.
    expect(SCREEN_ICON_CAP - KIT_ICON_NAMES.length).toBeGreaterThanOrEqual(30);
  }, 60_000);

  // STU-MAPS MAPS-1a D3. Mutation: drop "RotateCw" from MAP_KIT_ICON_NAMES -> red, and Try again loses its icon.
  it("names each icon that the map part draws, and sends them only to a screen that imports the map", () => {
    const part = "src/components/ui/MapView.tsx";
    const literal = kitIconLiterals([part]);
    const text = readFileSync(path.join(ROOT, part), "utf8");
    for (const m of text.matchAll(/\bicon=\{([^}]*)\}/g)) for (const q of m[1].matchAll(/"([A-Z][A-Za-z0-9]+)"/g)) literal.add(q[1]);
    expect([...literal].sort()).toEqual([...MAP_KIT_ICON_NAMES].sort());
    const files = { "index.tsx": '<Icon name="Truck" />' };
    expect(screenIconNames(files, true)).not.toContain("RotateCw");
    const withMap = screenIconNames(files, true, true);
    // The names of the screen, then the names of the map, then the kit: the cap never drops a zoom button.
    expect(withMap.slice(0, 1 + MAP_KIT_ICON_NAMES.length)).toEqual(["Truck", ...MAP_KIT_ICON_NAMES]);
  });
});

// L1a D5 and L1b D7. Mutations: drop the preventDefault of `openThroughParent`, or
// call `cc.nav.open` from it again -> the first case fails.
describe("a kit link never moves the frame", () => {
  it("stops the click and calls no nav method, unless a listener stopped it first", () => {
    const opened: string[] = [];
    const g = globalThis as unknown as { window?: unknown };
    const before = g.window;
    g.window = { cc: { nav: { open: async (h: string) => { opened.push(h); } } } };
    try {
      let stopped = false;
      openThroughParent({ defaultPrevented: false, preventDefault: () => { stopped = true; } }, "/crm");
      expect(stopped).toBe(true);
      expect(opened).toEqual([]);
      openThroughParent({ defaultPrevented: true, preventDefault: () => { throw new Error("not again"); } }, "/x");
      expect(opened).toEqual([]);
    } finally {
      g.window = before;
    }
  });
});

// STU-L1c D2 (done-when 2). The door of the frame writes through `cc.door.run` only, and the
// frame names no request id. Mutation: let `run` refuse again (the L1a READS_ONLY) -> this case fails.
describe("the door of the frame writes through cc.door.run (STU-L1c D2)", () => {
  it("maps run to cc.door.run with the action and the args, and a refusal to its reason", async () => {
    const { frameDoor } = await import("./screenRuntime");
    const runs: unknown[][] = [];
    let answer: () => Promise<unknown> = async () => ({ ok: true, data: { record: { id: "r1" } }, status: 200, extra: 1 });
    const g = globalThis as unknown as { window?: unknown };
    const before = g.window;
    g.window = { cc: { door: { read: async () => [], run: (...a: unknown[]) => { runs.push(a); return answer(); } } } };
    try {
      const door = frameDoor();
      expect(await door.run("object:visit.create", { data: { site: "A" } })).toEqual({ ok: true, data: { record: { id: "r1" } } });
      expect(runs).toEqual([["object:visit.create", { data: { site: "A" } }]]);
      answer = async () => { throw Object.assign(new Error("The door refused the call."), { code: "door_refused", reason: "The member declined this change." }); };
      expect(await door.run("object:visit.delete", { id: "a" })).toEqual({ ok: false, message: "The member declined this change." });
      answer = async () => { throw Object.assign(new Error("Try again in a few seconds."), { code: "runtime_busy" }); };
      expect(await door.run("object:visit.delete", { id: "a" })).toEqual({ ok: false, message: "Try again in a few seconds." });
    } finally {
      g.window = before;
    }
    const src = readFileSync(path.join(__dirname, "screenRuntime.ts"), "utf8");
    expect(src).not.toMatch(/request_id|ask=1/);
  });

  // Task 6499. Mutation: drop `unsure` in `screenRuntime.ts` -> the first check fails.
  it("marks a lost answer as unsure on a code-first org, and a refusal never", async () => {
    const { frameDoor } = await import("./screenRuntime");
    const { UNSURE_SENTENCE } = await import("./screenMemberWords");
    const fact = await import("./frameFact");
    const on = vi.spyOn(fact, "codeFirstFrame").mockReturnValue(true);
    const g = globalThis as unknown as { window?: unknown };
    const before = g.window;
    let reason = UNSURE_SENTENCE;
    g.window = { cc: { door: { read: async () => [], run: async () => { throw Object.assign(new Error("x"), { code: "door_refused", reason }); } } } };
    try {
      expect(await frameDoor().run("object:visit.create", {})).toEqual({ ok: false, unsure: true, message: UNSURE_SENTENCE });
      reason = "The member declined this change.";
      expect(await frameDoor().run("object:visit.create", {})).toEqual({ ok: false, message: reason });
    } finally {
      g.window = before;
      on.mockRestore();
    }
  });
});

describe("the changes of a page (task 6459)", () => {
  // Mutation: give each frame door `changes` -> the second and the third check fail.
  it("the frame door asks the page, only on a code-first org and only when the SDK can", async () => {
    const { frameDoor } = await import("./screenRuntime");
    const fact = await import("./frameFact");
    const on = vi.spyOn(fact, "codeFirstFrame").mockReturnValue(true);
    const g = globalThis as unknown as { window?: unknown };
    const before = g.window;
    const base = { read: async () => [], run: async () => ({ ok: true }) };
    g.window = { cc: { door: { ...base, changes: async () => ({ left: 3, card: true, more: "x" }) } } };
    try {
      expect(await frameDoor().changes?.()).toEqual({ left: 3, card: true });
      on.mockReturnValue(false);
      expect(frameDoor().changes).toBeUndefined();
      on.mockReturnValue(true);
      g.window = { cc: { door: base } };
      expect(frameDoor().changes).toBeUndefined();
    } finally {
      g.window = before;
      on.mockRestore();
    }
  });
});

describe("the fixture screen uses the kit only", () => {
  it("imports react and @cc/ui/blocks, and nothing else", () => {
    expect(specifiers(FIXTURE).sort()).toEqual(["@cc/ui/blocks", "react"]);
  });

  it("bundles for the frame with the sample door", async () => {
    const entry = [
      'import { createRoot } from "react-dom/client";',
      'import Screen from "./src/lib/studio/kitScreenFixture";',
      'import { makeSampleDoor } from "./src/lib/studio/sampleDoor";',
      'createRoot(document.getElementById("root")!).render(<Screen door={makeSampleDoor()} />);',
    ].join("\n");
    const { js, inputs } = await buildFrameBundle(entry, ROOT, ROOT);
    expect(js.length).toBeGreaterThan(0);
    expect(inputs).toContain("src/lib/studio/kitScreenFixture.tsx");
    expect(inputs.some((p) => p.includes("lucide-react"))).toBe(true);
  });
});

// STU-CF-R3 (task 5554). The frame writes the refusal of an unknown action with console.error, so the render check of
// the draft fails the screen. Any other refusal stays quiet.
// Mutation: drop `logUnknownAction` from `frameDoor` -> "logs a read ... with console.error" turns red.
describe("the door of the frame logs an unknown action (STU-CF-R3)", () => {
  it("logs a refused read and a refused write that start with Unknown action, and nothing else", async () => {
    const { frameDoor } = await import("./screenRuntime");
    const g = globalThis as unknown as { window?: unknown };
    const before = g.window;
    const refuse = (reason: string) => Object.assign(new Error("The door refused the call."), { code: "door_refused", reason });
    let fail: Error = refuse('Unknown action "ticket_list". Read rows with door.read({action: "object:ticket.list"}).');
    // STU-LAND (task 5554): the SDK of a code-first org holds `cc.me`, so this is the arm on the fact.
    g.window = { cc: { me: { email: "", name: "" }, door: { read: async () => { throw fail; }, run: async () => { throw fail; } } } };
    const logged: unknown[][] = [];
    const real = console.error;
    console.error = (...a: unknown[]) => { logged.push(a); };
    try {
      const door = frameDoor();
      await expect(door.read({ action: "ticket_list" })).rejects.toBe(fail);
      // A reason that names the action is a note for the author, so the member gets the words of the error (STU-CF-R3).
      expect(await door.run("quote_create", {})).toEqual({ ok: false, message: fail.message });
      expect(logged).toEqual([[(fail as unknown as { reason: string }).reason], [(fail as unknown as { reason: string }).reason]]);
      logged.length = 0;
      fail = refuse("The member declined this change.");
      await expect(door.read({ action: "object:visit.list" })).rejects.toBe(fail);
      await door.run("object:visit.delete", { id: "a" });
      expect(logged).toEqual([]);
    } finally {
      console.error = real;
      g.window = before;
    }
  });

  it("off the code-first fact keeps main's contract: no log, main's words, the rows as given and no door.me (STU-LAND)", async () => {
    // Mutation: read the fact from anything but `cc.me`, or log, wrap the rows or set `door.me` with it off -> red.
    const { frameDoor } = await import("./screenRuntime");
    const g = globalThis as unknown as { window?: unknown };
    const before = g.window;
    const fail = Object.assign(new Error("The door refused the call."), {
      code: "door_refused", reason: 'Unknown action "ticket_list". Read rows with door.read({action: "object:ticket.list"}).',
    });
    const rows = [{ id: "a" }];
    let read: () => Promise<unknown> = async () => { throw fail; };
    g.window = { cc: { door: { read: () => read(), run: async () => { throw fail; } } } };
    const logged: unknown[][] = [];
    const real = console.error;
    console.error = (...a: unknown[]) => { logged.push(a); };
    try {
      const door = frameDoor();
      expect("me" in door).toBe(false);
      await expect(door.read({ action: "ticket_list" })).rejects.toBe(fail);
      // Main's refusedWords: the reason of the door first.
      expect(await door.run("quote_create", {})).toEqual({ ok: false, message: fail.reason });
      expect(logged).toEqual([]);
      read = async () => rows;
      const got = await door.read({ action: "object:visit.list" });
      expect(got).toBe(rows);
      expect(Object.keys(got)).toEqual(["0"]);
    } finally {
      console.error = real;
      g.window = before;
    }
  });
});

// STU-FILE Q6 (slice 7, task 5775). The door of the frame asks the parent for a file through cc.door, and refuses a
// write that holds bytes before any post, with console.error. Mutation (2026-12-09): drop the `holdsBytes` check
// of `frameDoor().run` -> "refuses a run with a File" turns red.
describe("the door of the frame and a file (STU-FILE Q6)", () => {
  it("maps pickFile, file and download to cc.door, and refuses a run with a File before any post", async () => {
    const { frameDoor } = await import("./screenRuntime");
    const calls: unknown[][] = [];
    const preview = new ArrayBuffer(2);
    const bytes = new ArrayBuffer(3);
    const g = globalThis as unknown as { window?: unknown };
    const before = g.window;
    g.window = { cc: { door: {
      read: async () => [],
      run: async (...a: unknown[]) => { calls.push(["run", ...a]); return { ok: true }; },
      pickFile: async (o: unknown) => { calls.push(["pickFile", o]); return { id: "f1", name: "r.jpg", mime: "image/jpeg", size: 9, preview }; },
      file: async (r: unknown) => { calls.push(["file", r]); return { name: "a.pdf", mime: "application/pdf", size: 3, bytes }; },
      download: async (r: unknown) => { calls.push(["download", r]); return true; },
    } } };
    const logged: unknown[][] = [];
    const real = console.error;
    console.error = (...a: unknown[]) => { logged.push(a); };
    try {
      const door = frameDoor();
      const ref = { object: "expense", record: "r", field: "receipt", id: "f1" };
      expect(await door.pickFile!({ object: "expense", field: "receipt" })).toEqual({ id: "f1", name: "r.jpg", mime: "image/jpeg", size: 9, preview });
      expect(await door.file!(ref)).toEqual({ name: "a.pdf", mime: "application/pdf", size: 3, bytes });
      expect(await door.download!(ref)).toBe(true);
      const refused = await door.run("object:expense.create", { data: { receipt: new File([new Uint8Array([1])], "r.png") } });
      expect(refused).toEqual({ ok: false, message: "Pick the file with door.pickFile first, then save its {id}." });
      expect(logged).toEqual([["Pick the file with door.pickFile first, then save its {id}."]]);
      expect(calls.map((c) => c[0])).toEqual(["pickFile", "file", "download"]);
    } finally {
      console.error = real;
      g.window = before;
    }
  });

  // Dark: off STUDIO_FILE_UPLOAD_ORGS the SDK has no file method, so the door has none and `FileField` says so.
  // Mutation (2026-12-10): give `frameDoor` a pickFile that throws, whatever the SDK holds -> red.
  it("has no file method when the SDK has none, and a run goes on as before", async () => {
    const { frameDoor } = await import("./screenRuntime");
    const { canPick } = await import("./kit/fileFieldModel");
    const g = globalThis as unknown as { window?: unknown };
    const before = g.window;
    const ran: unknown[][] = [];
    g.window = { cc: { door: { read: async () => [], run: async (...a: unknown[]) => { ran.push(a); return { ok: true }; } } } };
    try {
      const door = frameDoor();
      expect([door.pickFile, door.file, door.download]).toEqual([undefined, undefined, undefined]);
      expect(canPick(door)).toBe(false);
      await door.run("object:expense.create", { data: { receipt: new File([new Uint8Array([1])], "r.png") } });
      expect(ran).toHaveLength(1);
    } finally {
      g.window = before;
    }
  });
});
