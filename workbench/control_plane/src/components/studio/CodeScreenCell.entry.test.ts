// The cell hands the entry of the read to the one code block (L1b-2 D9, task 5543).
//
// Mutation, red here: drop `entry={source.entry}` from `CodeScreenCell`. Then `CustomScreen`
// takes its default `index.tsx`, and the Mira shape `screens/App.tsx` has no entry.
// STU-RUN-2, red here: send each link to `router.push`. "inside the editor a link stays" fails.
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import type { StudioDataDoor } from "@/lib/studio/dataDoor";
import type { ScreenLoad } from "@/lib/studio/screenFiles";

import CodeScreenCell from "./CodeScreenCell";

const current: { load: ScreenLoad | undefined } = { load: undefined };

const moves = vi.hoisted(() => ({ list: [] as string[], go: null as ((href: string) => void) | null }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: (href: string) => { moves.list.push(href); } }) }));
vi.mock("@/lib/useCachedResource", () => ({
  useCachedResource: () => ({ data: current.load, error: null, refresh: () => undefined }),
}));
// A stand-in for the one code block: it draws the entry and the paths that it gets.
vi.mock("@/components/studio/CustomScreen", async (importActual) => {
  const actual = await importActual<typeof import("./CustomScreen")>();
  const { createElement: h } = await import("react");
  return {
    ...actual,
    default: (p: { entry?: string; files: Record<string, string>; onNavigate: (href: string) => void }) => {
      moves.go = p.onNavigate;
      return h("div", { "data-entry": p.entry ?? "none", "data-paths": Object.keys(p.files).sort().join(",") });
    },
  };
});

describe("the cell of a code view", () => {
  it("gives CustomScreen the entry screens/App.tsx and the whole map of the Mira shape", () => {
    current.load = {
      kind: "ok", entry: "screens/App.tsx",
      files: { "screens/App.tsx": "export default () => null", "lib/helpers.ts": "export const a = 1" },
    };
    const html = renderToStaticMarkup(createElement(CodeScreenCell, { pkg: "p1", access: "viewer", from: "live", screen: "app", door: {} as StudioDataDoor }));
    expect(html).toContain('data-entry="screens/App.tsx"');
    expect(html).toContain('data-paths="lib/helpers.ts,screens/App.tsx"');
  });

  it("inside the editor a link stays, and on the page of the app it opens (STU-RUN-2)", () => {
    current.load = { kind: "ok", entry: "screens/App.tsx", files: { "screens/App.tsx": "export default () => null" } };
    const draw = (stay?: boolean) => renderToStaticMarkup(createElement(CodeScreenCell,
      { pkg: "p1", access: "owner", from: "live", screen: "app", door: {} as StudioDataDoor, stay }));
    moves.list = [];
    draw(true);
    moves.go?.("/tasks");
    expect(moves.list).toEqual([]);
    draw();
    moves.go?.("/tasks");
    expect(moves.list).toEqual(["/tasks"]);
  });
});
