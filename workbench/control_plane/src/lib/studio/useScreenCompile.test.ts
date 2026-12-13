/**
 * The compile line of the strip under the app (STU-CF-R2), with the map fact (STU-MAPS MAPS-1a review P1, task 6291).
 *
 * The strip and the Stage share one compiler and one cache. So the strip must compile with the facts of the frame:
 * the code-first fact and the `studio_maps` fact, as `CustomScreen` passes them.
 *
 * Mutations, each turns a named case red:
 *   - drop `maps` from the compile call of `compileStrip` -> "a map screen compiles in the strip with the fact on".
 *   - drop `useStudioMapsOn()`, or `maps` from the deps of the effect -> "the hook reads the map fact".
 */
import { readFileSync } from "node:fs";
import path from "node:path";

import * as esbuild from "esbuild";
import { describe, expect, it } from "vitest";

import type { IdeScreen } from "./ideShell";
import { compileWithEsbuild, createScreenCompiler, type ScreenFiles, type WorkerLike } from "./screenCompile";
import { compileStrip } from "./useScreenCompile";

const node = esbuild as unknown as Parameters<typeof compileWithEsbuild>[0];

/** A worker in memory over node esbuild. It compiles with the facts of each message, as the real worker does. */
function factWorker(): WorkerLike {
  const w: WorkerLike = {
    onmessage: null,
    onerror: null,
    postMessage(msg) {
      queueMicrotask(() => w.onmessage?.({ data: { ready: true } }));
      const req = msg as { id: number; files: ScreenFiles; entry: string; codeFirst?: boolean; maps?: boolean };
      void compileWithEsbuild(node, req.files, req.entry, undefined, req.codeFirst === true, req.maps === true)
        .then((r) => w.onmessage?.({ data: { id: req.id, ...r } }));
    },
    terminate() {},
  };
  return w;
}

const MAP_SCREEN: IdeScreen = {
  name: "Sites",
  entry: "screens/Sites.tsx",
  path: "screens/Sites.tsx",
  files: {
    "screens/Sites.tsx":
      'import { MapView } from "@cc/ui/maps";\n' +
      'export default function Sites() { return <MapView markers={[]} label="Our sites" />; }\n',
  },
};

describe("the compile line of the strip", () => {
  it("a map screen compiles in the strip with the fact on, as it draws on the Stage", async () => {
    const compiler = createScreenCompiler({ workerFactory: factWorker });
    const state = await compileStrip([MAP_SCREEN], compiler, "v1", true, true);
    expect(state.errors).toEqual([]);
    expect(state.phase).toBe("ok");
  }, 60_000);

  it("off the fact, the strip refuses the import, and its words name only the libraries that the org may import", async () => {
    const compiler = createScreenCompiler({ workerFactory: factWorker });
    const state = await compileStrip([MAP_SCREEN], compiler, "v1", true, false);
    expect(state.phase).toBe("failed");
    expect(state.errors).toHaveLength(1);
    expect(state.errors[0]).toMatch(/^screens\/Sites\.tsx:1:\d+ A screen may not import "@cc\/ui\/maps"\. /);
    expect(state.errors[0]).toContain("or one of these libraries: recharts,");
    expect(state.errors[0]).not.toContain("maplibre-gl");
  }, 60_000);

  it("the hook reads the map fact, with the code-first fact, and compiles again when it changes", () => {
    const src = readFileSync(path.join(__dirname, "useScreenCompile.ts"), "utf8").replace(/\r\n/g, "\n");
    expect(src).toContain("const mapsFact = useStudioMapsOn();");
    expect(src).toContain("const maps = codeFirst && mapsFact;");
    expect(src).toContain("compileStrip(screens, mod.screenCompiler(), runtime.version, codeFirst, maps)");
    expect(src).toContain("}, [screens, enabled, codeFirst, maps]);");
    expect(src).toContain("await compiler.compile(s.files, runtimeVersion, s.entry, codeFirst, maps);");
  });
});
