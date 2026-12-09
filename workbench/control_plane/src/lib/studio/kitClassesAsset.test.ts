// @vitest-environment node
/**
 * STU-CF-R3 (task 5554). The build step writes `kit-classes.json` beside `kit.css`, lists it in the
 * manifest, and the compile worker reads it. It runs the step in a child node, over an in-memory build.
 */
import { spawnSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";

import { describe, expect, it } from "vitest";

import { kitClassNames } from "./frameBuild";
import { screenCandidates, tailwindCandidates } from "./screenCompile";

const ROOT = path.resolve(__dirname, "../../..");

const fwd = (p: string) => p.split(path.sep).join("/");

describe("kit-classes.json", () => {
  it("is written, sorted as given, and listed in the manifest", () => {
    const dir = mkdtempSync(path.join(tmpdir(), "cc-kit-classes-"));
    try {
      writeFileSync(path.join(dir, "fake.wasm"), "w");
      const script = `
        import { writeScreenAssets } from ${JSON.stringify(pathToFileURL(path.join(ROOT, "scripts", "build-screen-runtime.mjs")).href)};
        const build = async () => ({ runtime: { js: "x", css: ".cc{}", version: "v1" }, worker: "w", kitClasses: ["flex-col", "px-2.5"] });
        const m = await writeScreenAssets(${JSON.stringify(fwd(ROOT))}, ${JSON.stringify(fwd(dir))}, { build, wasm: ${JSON.stringify(fwd(path.join(dir, "fake.wasm")))} });
        console.log(JSON.stringify(m));`;
      const run = spawnSync(process.execPath, ["--input-type=module", "-e", script], { cwd: ROOT, encoding: "utf8", timeout: 60_000 });
      expect(run.status, run.stderr).toBe(0);
      expect(JSON.parse(readFileSync(path.join(dir, "kit-classes.json"), "utf8"))).toEqual(["flex-col", "px-2.5"]);
      const manifest = JSON.parse(readFileSync(path.join(dir, "manifest.json"), "utf8"));
      expect(manifest).toMatchObject({ kitClasses: "kit-classes.json", kitClassCount: 2 });
      expect(manifest.sizes["kit-classes.json"].bytes).toBeGreaterThan(0);
    } finally {
      rmSync(dir, { recursive: true, force: true });
    }
  });

  it("the worker fetches it with screen-tailwind.css and warns once when it fails", () => {
    const worker = readFileSync(path.join(ROOT, "src", "lib", "studio", "screenCompile.worker.ts"), "utf8");
    expect(worker).toContain("/kit-classes.json");
    expect(worker).toContain("console.warn");
  });
});

// Moved from layoutLint.test.ts (STU-LAND review P1 of PR 4156): the layout lint left this PR, and these
// cases test the class list of the kit sheet, not the lint.
describe("the screen CSS never redefines a kit class", () => {
  const kitCss = String.raw`@layer utilities {
  .px-2\.5 { padding-inline: 10px; }
  .pl-8 { padding-left: 32px; }
  .flex-col { flex-direction: column; }
  .hover\:bg-muted:hover { background: x; }
  .\@\[40rem\]\:flex-row { @container (min-width: 40rem) { flex-direction: row; } }
}
@layer base { .not-a-utility { color: red; } }`;

  it("kitClassNames undoes the escapes and keeps the utilities layer only", () => {
    expect(kitClassNames(kitCss)).toEqual(["@[40rem]:flex-row", "flex-col", "hover:bg-muted", "pl-8", "px-2.5"]);
  });

  it("a screen with px-2.5 and flex-col keeps both out of its CSS, and keeps its own classes", () => {
    const kit = new Set(kitClassNames(kitCss));
    const files = { "index.tsx": 'export default () => <div className="px-2.5 flex-col hover:bg-muted mt-3 w-[13px]" />' };
    expect(tailwindCandidates(files)).toEqual(expect.arrayContaining(["px-2.5", "flex-col"]));
    const kept = screenCandidates(files, kit);
    expect(kept).not.toContain("px-2.5");
    expect(kept).not.toContain("flex-col");
    expect(kept).not.toContain("hover:bg-muted");
    expect(kept).toEqual(expect.arrayContaining(["mt-3", "w-[13px]"]));
  });

  it("with no list, the candidates stay as they were", () => {
    const files = { "index.tsx": 'const a = "px-2.5 flex-col";' };
    expect(screenCandidates(files)).toEqual(tailwindCandidates(files));
  });
});

describe("the real kit: AppShell and Input classes stay out of the screen CSS", () => {
  it("a screen that uses flex-col, px-2.5 and the AppShell row class draws none of them", async () => {
    const { buildFrameCss, kitClosure } = await import("./frameBuild");
    const kit = new Set(kitClassNames(await buildFrameCss(await kitClosure())));
    for (const c of ["flex-col", "px-2.5", "pl-8", "@[40rem]:flex-row", "@[40rem]:w-56", "min-h-dvh"]) expect(kit.has(c), c).toBe(true);
    const files = { "index.tsx": 'export default () => <div className="flex min-h-dvh flex-col px-2.5 @[40rem]:flex-row mt-[7px]" />' };
    const kept = screenCandidates(files, kit);
    expect(kept).toContain("mt-[7px]");
    for (const c of ["flex-col", "px-2.5", "@[40rem]:flex-row", "min-h-dvh"]) expect(kept, c).not.toContain(c);
  }, 120_000);
});
