/**
 * WS-64 PJM-4 (rule 10): a surface with no Undo of an assign says who joined
 * the project. Mutation: drop one `announceJoined` call from `lens.ts`.
 */
import { afterEach, describe, expect, it, vi } from "vitest";

import { onJoined } from "./joined";
import { lensDelegateItem, lensMoveTask, lensOrganize, lensPatchItem } from "./lens";

const NOTICE = "Added Bea Roy to the project. Remove them in Share.";
const row = { id: "t1", title: "T", project_id: "p1", assignees: [] };

function answers(added: boolean) {
  const extra = added
    ? { members_added: [{ grant_id: "g1", subject: "b@x.io", project_id: "p1", name: "Bea Roy" }] }
    : {};
  vi.stubGlobal("fetch", vi.fn(async (url: string) =>
    new Response(JSON.stringify(
      /\/(assignees|organize|move)$/.test(url) ? { ...row, ...extra } : row,
    ), { status: 200, headers: { "Content-Type": "application/json" } })));
}

const DOORS = {
  delegate: () => lensDelegateItem("t1", { assignee: { name: "B", email: "b@x.io" } }),
  patch: () => lensPatchItem("t1", { assignees: [{ name: "B", email: "b@x.io" }] }),
  move: () => lensMoveTask("t1", { projectId: "p2", assignees: ["b@x.io"] }),
  organize: () => lensOrganize("t1", { kind: "delegate" } as never),
};

afterEach(() => vi.unstubAllGlobals());

describe("PJM-4: who joined the project", () => {
  it.each(Object.keys(DOORS) as (keyof typeof DOORS)[])("%s says it", async (door) => {
    const said: string[] = [];
    const stop = onJoined((m) => void said.push(m));
    answers(true);
    await DOORS[door]();
    expect(said).toEqual([NOTICE]);
    answers(false);
    await DOORS[door]();
    expect(said).toHaveLength(1);
    stop();
  });
});
