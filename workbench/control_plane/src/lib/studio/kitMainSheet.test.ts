// @vitest-environment node
/**
 * STU-LAND review P0b of PR 4156. Every org shares one runtime, so an org off the code-first fact gets
 * main's frame sheet (`kit-main.css`), not the sheet of the grown kit (`kit.css`). The kit of the fact adds
 * classes such as `grid-cols-3`, `gap-4` and `md:hidden`, and each would change the layout of a live screen.
 *
 * The off sheet comes from the frozen class list of main's kit (`__fixtures__/mainKitClasses.json`), so a
 * new class in a file of the kit closure never reaches it.
 *
 * Mutations, each turns a named case red:
 *   - build the off sheet from `kitClosure` -> "holds main's classes, and only them".
 *   - drop `variables` from `buildMainFrameCss` -> "holds main's classes, and only them" (the theme variable).
 *   - make `runtimeSheet` return `css` for both arms -> "off the fact, the frame reads main's sheet".
 *   - drop `codeFirst` from the `loadScreenRuntime` call of `CustomScreen.tsx` -> "CustomScreen passes the fact".
 */
import { readFileSync } from "node:fs";
import path from "node:path";

import { afterEach, describe, expect, it } from "vitest";

import { buildFrameCss, buildMainFrameCss, kitClassNames, kitClosure, mainKitClasses } from "./frameBuild";
import { __resetScreenRuntimeForTests, loadScreenRuntime, runtimeSheet } from "./screenCompile";

const ROOT = path.resolve(__dirname, "../../..");

/** The classes that the kit of the code-first fact adds, and that a live screen of main must not get. */
const GROWN = ["grid-cols-3", "gap-4", "md:hidden", "md:grid-cols-3", "space-y-4"];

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
  it("holds main's classes, and only them", async () => {
    const { classes, variables } = mainKitClasses(ROOT);
    expect(classes.length).toBeGreaterThan(600);
    const css = await buildMainFrameCss(ROOT);
    expect(kitClassNames(css)).toEqual(classes);
    for (const v of variables) expect(css, v).toMatch(new RegExp(`^\\s*${v}:`, "m"));
    for (const c of GROWN) expect(classes, c).not.toContain(c);
  }, 120_000);

  it("the sheet of the code-first fact keeps each class of main, and adds the grown kit", async () => {
    const on = new Set(kitClassNames(await buildFrameCss(await kitClosure(ROOT), ROOT)));
    const { classes } = mainKitClasses(ROOT);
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
