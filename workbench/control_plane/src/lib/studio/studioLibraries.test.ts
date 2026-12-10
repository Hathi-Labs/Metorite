/**
 * STU-CHAT D4 (task 5842): the Libraries row says which curated library a save added, and only
 * when the arguments prove that the import is new.
 *
 * Mutation: count a rewrite of an existing file as new, or match `three/addons` as `three`. A case
 * turns red.
 */
import { describe, expect, it } from "vitest";

import type { ToolEvent } from "@/components/MarkdownMessage";
import { SAVE_CUT, SAVE_NEW, SAVE_PATCH, SAVE_STOPPED } from "@/components/__fixtures__/trailEvents";
import { SCREEN_VENDOR_IMPORTS } from "@/lib/studio/screenCompile";
import { fileChanges } from "@/lib/studio/studioSteps";
import {
  LIBRARY_USE,
  importedSpecs,
  librariesAdded,
  librariesByStep,
  librariesLabel,
} from "@/lib/studio/studioLibraries";

const save = (changes: unknown[], changed: unknown[], extra: Partial<ToolEvent> = {}): ToolEvent => ({
  id: `s-${Math.random()}`,
  name: "studio_file_save",
  args: { package_id: "p", based_on: "x", changes },
  result: JSON.stringify({ ok: true, errors: [], changed }),
  status: "done",
  ...extra,
});

describe("the words of each curated library", () => {
  it("every library of the one list has words, and no word names a library off the list", () => {
    const specs = SCREEN_VENDOR_IMPORTS.map((v) => v.spec).sort();
    expect(Object.keys(LIBRARY_USE).sort()).toEqual(specs);
    for (const w of Object.values(LIBRARY_USE)) expect(w.trim().length).toBeGreaterThan(0);
  });
});

describe("the imports of a text", () => {
  it("reads each import form, and keeps a subpath as written", () => {
    const text = [
      'import { LineChart } from "recharts";',
      "import 'date-fns';",
      'export * from "zod";',
      'const t = await import("three/addons/controls.js");',
      'const p = require("papaparse");',
    ].join("\n");
    expect([...importedSpecs(text)].sort()).toEqual(["date-fns", "papaparse", "recharts", "three/addons/controls.js", "zod"]);
  });
});

describe("the libraries that a save added", () => {
  it("a new file adds each curated library it imports, with the version of the list", () => {
    const libs = librariesAdded(SAVE_NEW);
    expect(libs.map((l) => l.spec)).toEqual(["recharts", "date-fns"]);
    const recharts = SCREEN_VENDOR_IMPORTS.find((v) => v.spec === "recharts")!;
    expect(libs[0]).toEqual({ spec: "recharts", version: recharts.version, use: "charts" });
    expect(librariesLabel(libs)).toBe("Added 2 libraries");
    expect(librariesLabel(libs.slice(0, 1))).toBe("Added recharts (charts)");
  });

  it("a rewrite of an existing file proves nothing, so it adds nothing", () => {
    const e = save(
      [{ op: "write", path: "a.tsx", text: 'import { LineChart } from "recharts";\n' }],
      [{ path: "a.tsx", op: "write", lines_before: 40, lines_after: 1 }],
    );
    expect(librariesAdded(e)).toEqual([]);
  });

  it("a cut result that does not name the path proves nothing", () => {
    const e: ToolEvent = { ...save([{ op: "write", path: "a.tsx", text: 'import "recharts";' }], []), result: '{"ok": true, "errors": [], "chan' };
    expect(librariesAdded(e)).toEqual([]);
  });

  it("a patch adds an import that its new text has and its old text has not", () => {
    const e = save(
      [{ op: "patch", path: "a.tsx", find: 'import { a } from "date-fns";', replace: 'import { a } from "date-fns";\nimport { z } from "zod";' }],
      [{ path: "a.tsx", op: "patch", lines_before: 3, lines_after: 4 }],
    );
    expect(librariesAdded(e).map((l) => l.spec)).toEqual(["zod"]);
    expect(librariesAdded(SAVE_PATCH)).toEqual([]);
  });

  it("a subpath and a library off the list are no match", () => {
    const e = save(
      [{ op: "write", path: "b.tsx", text: 'import { OrbitControls } from "three/examples/jsm/controls/OrbitControls";\nimport x from "lodash";' }],
      [{ path: "b.tsx", op: "write", lines_before: null, lines_after: 2 }],
    );
    expect(librariesAdded(e)).toEqual([]);
  });

  it("a save that runs, that failed, or that the member stopped adds nothing", () => {
    expect(librariesAdded({ ...SAVE_NEW, status: "running" })).toEqual([]);
    expect(librariesAdded({ ...SAVE_NEW, status: "error" })).toEqual([]);
    expect(librariesAdded({ ...SAVE_NEW, result: JSON.stringify({ ok: false, errors: ["409"] }) })).toEqual([]);
    expect(librariesAdded(SAVE_STOPPED)).toEqual([]);
  });

  it("another tool adds nothing", () => {
    expect(librariesAdded({ ...SAVE_NEW, name: "studio_files" })).toEqual([]);
  });
});

describe("a library shows once in a trail", () => {
  it("at the first save that adds it", () => {
    const again = { ...SAVE_NEW, id: "save-again" };
    const patch = save(
      [{ op: "patch", path: "c.tsx", find: "", replace: 'import { a } from "date-fns";\nimport { z } from "zod";' }],
      [{ path: "c.tsx", op: "patch", lines_before: 0, lines_after: 2 }],
      { id: "patch-zod" },
    );
    const byStep = librariesByStep([SAVE_NEW, again, patch]);
    expect([...byStep.keys()]).toEqual(["save-new", "patch-zod"]);
    expect(byStep.get("patch-zod")!.map((l) => l.spec)).toEqual(["zod"]);
  });
});

describe("a save of a long new file, with the result cut by the stream", () => {
  it("is cut, and is no JSON", () => {
    expect(SAVE_CUT.result!.length).toBe(2000);
    expect(() => JSON.parse(SAVE_CUT.result!)).toThrow();
  });

  it("still finds the library, from the whole rows before the cut diff", () => {
    expect(librariesAdded(SAVE_CUT).map((l) => l.spec)).toEqual(["recharts"]);
  });

  it("the coding trail reads the file as new; main's reading stays as it was", () => {
    expect(fileChanges(SAVE_CUT.args, SAVE_CUT.result, true)[0]).toMatchObject({ added: 60, removed: 0 });
    expect(fileChanges(SAVE_CUT.args, SAVE_CUT.result)[0].removed).toBeNull();
  });
});

describe("the import reader is linear (review of PR 4185)", () => {
  it.each(["import", "import(", "from", "require("])("reads %s with 100,000 spaces and no quote in under 50 ms", (lead) => {
    const text = `${lead}${" ".repeat(100_000)}x`;
    const start = performance.now();
    expect(importedSpecs(text).size).toBe(0);
    expect(performance.now() - start).toBeLessThan(50);
  });
});
