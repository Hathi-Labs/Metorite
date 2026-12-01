/**
 * The tasks a chat reply used (task 1595, `lib/turnTasks.ts`). The behaviour
 * on the screen is held by `components/chatTaskPills.test.ts`.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import { PROJECT_CARD_TOOLS } from "@/components/projects/ProjectToolCards";
import { OTHER_PROJECT_TOOLS, turnIndex } from "@/lib/turnTasks";

const ID = "11111111-1111-4111-8111-111111111111";
const ROW = [`- #7 «Fix the extruder» · status «To do»`, `  full_id: ${ID}`].join("\n");
const event = (name: string, result = ROW) =>
  ({ id: name, name, args: {}, status: "done" as const, result });
const numbers = (events: Parameters<typeof turnIndex>[0]) =>
  turnIndex(events, PROJECT_CARD_TOOLS).tasks.map((t) => t.number);

describe("turnIndex", () => {
  it("reads a list row and a write receipt of a Projects tool", () => {
    expect(numbers([event("list_tasks")])).toEqual(["#7"]);
    expect(numbers([event("comment", `Commented on #8 «Eight» (comment id 1).\n  full_id: ${ID}`)])).toEqual(["#8"]);
    expect(numbers([event("find_similar_tasks")])).toEqual(["#7"]);
  });

  it("reads nothing from another tool, and nothing from no events", () => {
    for (const name of ["read_email", "search_crm", "my_tasks_list", "web_fetch", "mcp__x__list_tasks"]) {
      expect(numbers([event(name)])).toEqual([]);
    }
    expect(numbers(undefined)).toEqual([]);
  });

  it("holds the statuses of the used rows, and none of another tool", () => {
    const names = (name: string) => [...turnIndex([event(name)], PROJECT_CARD_TOOLS).statuses.keys()];
    expect(names("list_tasks")).toEqual(["to do"]);
    expect(names("read_email")).toEqual([]);
  });

  it("names every Projects tool the skill exports", () => {
    // `__init__.py` is the tool surface, as `chatPlacement.test.ts` reads it.
    const init = readFileSync(
      join(__dirname, "../../../../apps/skills/skill-projects/skill_projects/__init__.py"),
      "utf-8",
    );
    const all = init.slice(init.indexOf("__all__ = ["));
    const exported = [...all.slice(0, all.indexOf("\n]")).matchAll(/^\s*"([a-z_]+)",/gm)].map((m) => m[1]);
    expect(exported.length).toBeGreaterThan(80);
    const known = new Set([...PROJECT_CARD_TOOLS, ...OTHER_PROJECT_TOOLS]);
    expect(exported.filter((n) => !known.has(n))).toEqual([]);
  });
});
