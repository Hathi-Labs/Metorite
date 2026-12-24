// @vitest-environment node
/**
 * STU-LAND review P0b of PR 4156. Every org shares one runtime, so an org off the code-first fact gets
 * main's frame sheet (`kit-main.css`), not the sheet of the grown kit (`kit.css`). The kit of the fact adds
 * classes such as `grid-cols-3`, `gap-4` and `md:hidden`, and each would change the layout of a live screen.
 *
 * The off sheet comes from the class closure of main's kit names (`mainKitClosure`): the files that main's
 * blocks draw with, and no file of a new kit part. So a class that a later PR adds to a shared block reaches
 * it (STU-LAND review P1 of PR 4156), and the grown kit does not.
 *
 * `__fixtures__/mainKitClasses.json` is the fence of today: the classes of main's sheet at origin/main
 * 8a0cedcf7e. A change of a shared block turns that case red, and the same change refreshes the list.
 *
 * Mutations, each turns a named case red:
 *   - build the off sheet from `kitClosure` -> "today's off sheet holds the classes of main's sheet".
 *   - build the off sheet from a frozen class list -> "a class added to a shared block reaches kit-main.css".
 *   - re-export a main name through the barrel in `mainKitEntry` -> "draws from the files of main's 13 kit names".
 *   - make `runtimeSheet` return `css` for both arms -> "off the fact, the frame reads main's sheet".
 *   - drop `codeFirst` from the `loadScreenRuntime` call of `CustomScreen.tsx` -> "CustomScreen passes the fact".
 */
import { copyFileSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import path from "node:path";

import { afterEach, describe, expect, it } from "vitest";

import { buildFrameCss, buildMainFrameCss, kitClassNames, kitClosure, mainKitClosure, mainKitNames } from "./frameBuild";
import { KIT_BLOCKS_ENTRY } from "./frameRuntime";
import { __resetScreenRuntimeForTests, loadScreenRuntime, runtimeSheet } from "./screenCompile";

const ROOT = path.resolve(__dirname, "../../..");

/** The fence of today: the classes of main's sheet at origin/main 8a0cedcf7e, and the theme variables in it. */
const MAIN_SHEET = JSON.parse(readFileSync(path.join(__dirname, "__fixtures__", "mainKitClasses.json"), "utf8")) as {
  classes: string[];
  variables: string[];
};

/** The value exports of `@cc/ui/blocks` on main, in source order. */
const MAIN_KIT = ["StudioStat", "StudioBlockState", "StudioDetail", "StudioForm", "StudioTable", "StudioBoard",
  "Tabs", "Button", "Input", "Textarea", "Checkbox", "useToast", "Icon"];

/** The classes that the kit of the code-first fact adds, and that a live screen of main must not get. */
const GROWN = ["grid-cols-3", "gap-4", "md:hidden", "md:grid-cols-3", "space-y-4", "self-start"];

describe("kitClassNames", () => {
  it("keeps a class with an escaped comma whole, and splits a selector list only at its top level", () => {
    const css = String.raw`@layer utilities {
  .max-w-\[min\(100\%\,calc\(100vw-4rem\)\)\] { max-width: 1px; }
  .dark\:bg-card:where(.dark, .dark *) { background: red; }
  .a, .b:hover { color: red; }
}`;
    expect(kitClassNames(css)).toEqual(["a", "b", "dark:bg-card", "max-w-[min(100%,calc(100vw-4rem))]"]);
  });
});

describe("main's frame sheet", () => {
  it("draws from the files of main's 13 kit names, and from no file of a new kit part", async () => {
    expect(mainKitNames(ROOT)).toEqual(MAIN_KIT);
    const files = await mainKitClosure(ROOT);
    for (const f of ["src/components/ui/Button.tsx", "src/components/ui/Input.tsx", "src/components/studio/StudioTable.tsx", "src/lib/studio/kit/tabs.tsx"]) {
      expect(files, f).toContain(f);
    }
    for (const f of ["src/lib/studio/kit/tabsParts.tsx", "src/lib/studio/kit/app.tsx", "src/lib/studio/kit/utilities.ts", KIT_BLOCKS_ENTRY]) {
      expect(files, f).not.toContain(f);
    }
  }, 120_000);

  it("today's off sheet holds the classes of main's sheet at 8a0cedcf7e, and only them", async () => {
    const { classes, variables } = MAIN_SHEET;
    expect(classes.length).toBeGreaterThan(600);
    const css = await buildMainFrameCss(ROOT);
    expect(kitClassNames(css)).toEqual(classes);
    for (const v of variables) expect(css, v).toMatch(new RegExp(`^\\s*${v}:`, "m"));
    for (const c of GROWN) expect(classes, c).not.toContain(c);
  }, 120_000);

  // The case of the re-review: a later PR adds `tracking-widest` to Button. The off sheet must get it.
  it("a class added to a shared block reaches kit-main.css", async () => {
    const files = await mainKitClosure(ROOT);
    const tmp = mkdtempSync(path.join(ROOT, ".cc-main-kit-case-"));
    try {
      const copy = ["tsconfig.json", KIT_BLOCKS_ENTRY, "src/app/globals.css", "src/lib/studio/__fixtures__/mainKitClasses.json", ...files];
      for (const f of copy) {
        mkdirSync(path.dirname(path.join(tmp, f)), { recursive: true });
        copyFileSync(path.join(ROOT, f), path.join(tmp, f));
      }
      const button = path.join(tmp, "src", "components", "ui", "Button.tsx");
      writeFileSync(button, `${readFileSync(button, "utf8")}\nexport const REVIEW_CASE_CLASS = "tracking-widest";\n`);
      expect(MAIN_SHEET.classes).not.toContain("tracking-widest");
      expect(kitClassNames(await buildMainFrameCss(tmp))).toContain("tracking-widest");
    } finally {
      rmSync(tmp, { recursive: true, force: true });
    }
  }, 120_000);

  it("the sheet of the code-first fact keeps each class of main, and adds the grown kit", async () => {
    const on = new Set(kitClassNames(await buildFrameCss(await kitClosure(ROOT), ROOT)));
    const { classes } = MAIN_SHEET;
    expect(classes.filter((c) => !on.has(c))).toEqual([]);
    for (const c of GROWN) expect(on.has(c), c).toBe(true);
  }, 120_000);
});

describe("the sheet of each arm", () => {
  afterEach(() => __resetScreenRuntimeForTests());

  const files: Record<string, string> = {
    "manifest.json": JSON.stringify({ version: "v1", runtime: "runtime.js", css: "kit.css", mainCss: "kit-main.css" }),
    "runtime.js": "RUNTIME",
    "kit.css": "ON-SHEET",
    "kit-main.css": "MAIN-SHEET",
  };
  const fakeFetch = (served: Record<string, string>, seen: string[]) =>
    (async (url: string) => {
      const name = String(url).replace(/^\/studio\/screen\//, "").replace(/\?.*$/, "");
      seen.push(name);
      const body = served[name];
      return { ok: body !== undefined, status: body === undefined ? 404 : 200, text: async () => body ?? "" };
    }) as unknown as typeof fetch;

  it("off the fact, the frame reads main's sheet, and on it the sheet of the kit", async () => {
    const seen: string[] = [];
    const off = await loadScreenRuntime(fakeFetch(files, seen), false);
    expect(off).toEqual({ version: "v1", js: "RUNTIME", css: "MAIN-SHEET" });
    expect(seen).not.toContain("kit.css");
    const on = await loadScreenRuntime(fakeFetch(files, seen), true);
    expect(on).toEqual({ version: "v1", js: "RUNTIME", css: "ON-SHEET" });
    // Each file is read once for the page.
    expect(seen.sort()).toEqual(["kit-main.css", "kit.css", "manifest.json", "runtime.js"]);
  });

  it("with no arm named, the frame reads main's sheet", async () => {
    expect((await loadScreenRuntime(fakeFetch(files, []))).css).toBe("MAIN-SHEET");
  });

  it("a manifest from before kit-main.css gives its one sheet to both arms", () => {
    const old = { version: "v0", runtime: "runtime.js", css: "kit.css" };
    expect(runtimeSheet(old, false)).toBe("kit.css");
    expect(runtimeSheet(old, true)).toBe("kit.css");
    expect(runtimeSheet({ ...old, mainCss: "kit-main.css" }, false)).toBe("kit-main.css");
    expect(runtimeSheet({ ...old, mainCss: "kit-main.css" }, true)).toBe("kit.css");
  });

  it("CustomScreen passes the fact of its job", () => {
    const src = readFileSync(path.join(ROOT, "src", "components", "studio", "CustomScreen.tsx"), "utf8");
    expect(src).toContain("mod.loadScreenRuntime(undefined, job.codeFirst)");
  });
});
