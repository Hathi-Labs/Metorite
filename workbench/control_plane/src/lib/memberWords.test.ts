/**
 * WS-39 EM-3, `project_management_app.md` §13.10.4 rule 5: one place gives the
 * word that a member reads. Off, each word is today's, byte for byte.
 */
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";

import { describe, expect, it } from "vitest";

import { typeFacts } from "@/app/projects/lib/card";
import { typeSelectOptions, typeWord, SUBTASK_EPIC_REASON, subtaskEpicReason } from "@/app/projects/lib/taskEpic";
import { taskMenuItems, type TaskMenuContext } from "@/app/projects/lib/taskMenu";
import type { TaskRow, TaskTypeRow } from "@/app/projects/lib/api";

import { fieldSpec } from "./cardFields";
import { memberText, milestoneWord } from "./memberWords";
import { setMilestoneFlag } from "./planFlag";
import { describeToolStep } from "./toolSteps";

const SRC = join(__dirname, "..");

describe("the one word", () => {
  it("is milestone on and epic off", () => {
    expect(milestoneWord(true)).toEqual({ noun: "milestone", Noun: "Milestone", nouns: "milestones", a: "a milestone" });
    expect(milestoneWord(false)).toEqual({ noun: "epic", Noun: "Epic", nouns: "epics", a: "an epic" });
  });

  it("rewrites a fixed text, and leaves it unchanged when off", () => {
    expect(memberText("an epic contract", true)).toBe("a milestone contract");
    expect(memberText("Epic is built in. Epics stay.", true)).toBe("Milestone is built in. Milestones stay.");
    expect(memberText("An epic contract saved", true)).toBe("A milestone contract saved");
    expect(memberText("Epic contract saved", false)).toBe("Epic contract saved");
    expect(memberText("epicenter", true)).toBe("epicenter");
  });

  it("keeps today's strings with the flag off", () => {
    expect(subtaskEpicReason(false)).toBe("A subtask cannot be an epic. Move it to the top level first.");
    expect(subtaskEpicReason(false)).toBe(SUBTASK_EPIC_REASON);
    expect(subtaskEpicReason(true)).toBe("A subtask cannot be a milestone. Move it to the top level first.");
  });

  it("names the menu entry, and offers no milestone picker with the flag off", () => {
    const ctx = {
      task: { id: "t1", title: "T", status_id: null } as unknown as TaskRow,
      statuses: [],
      canSelect: false,
      selected: false,
      epicTypeId: "e1",
    } as TaskMenuContext;
    const labels = (c: TaskMenuContext) => taskMenuItems(c).flatMap((e) => (e.kind === "item" ? [e.label] : []));
    expect(labels(ctx)).toContain("Make it an epic");
    expect(labels(ctx).join()).not.toMatch(/milestone/i);
    const on = labels({ ...ctx, milestones: true, canPutInMilestone: true });
    expect(on).toContain("Make it a milestone");
    expect(on).toContain("Put in a milestone\u2026");
    // A milestone cannot go in a milestone.
    expect(labels({ ...ctx, canPutInMilestone: true, isEpic: true })).not.toContain("Put in a milestone\u2026");
  });

  it("shows the server's word of a system type in the type control", () => {
    const types = [{ id: "e", name: "Epic", label: "Milestone", is_epic: true }] as unknown as TaskTypeRow[];
    expect(typeSelectOptions(types)[1].label).toBe("Milestone");
    const off = [{ id: "e", name: "Epic", is_epic: true }] as unknown as TaskTypeRow[];
    expect(typeSelectOptions(off)[1].label).toBe("Epic");
  });
});

describe("each place that draws the name of a type", () => {
  it("shows the server's label, else the stored name", () => {
    expect(typeWord({ name: "Epic", label: "Milestone" })).toBe("Milestone");
    expect(typeWord({ name: "Epic" })).toBe("Epic");
    expect(typeWord({ name: "Initiative", label: null })).toBe("Initiative");
  });

  it.each([
    "app/projects/components/TypeManager.tsx",
    "app/projects/components/TableView.tsx",
    "app/projects/components/PromoteFields.tsx",
    "app/projects/lib/card.ts",
  ])("%s draws it through typeWord", (file) => {
    expect(readFileSync(join(SRC, file), "utf-8")).toContain("typeWord(");
  });

  it("draws no stored name of a type in the settings of types", () => {
    const code = readFileSync(join(SRC, "app/projects/components/TypeManager.tsx"), "utf-8");
    expect(code).not.toMatch(/\{t\.name\}|\$\{t\.name\}/);
  });
});

describe("the chat step, the card label and the card flag", () => {
  const event = { id: "1", name: "set_epic_contract", args: {}, status: "done" } as never;

  it("says epic with the flag off and milestone with it on", () => {
    try {
      expect(describeToolStep(event).label).toContain("an epic contract");
      expect(fieldSpec("is_epic").label).toBe("Epic");
      setMilestoneFlag(true);
      expect(describeToolStep(event).label).toContain("a milestone contract");
      expect(fieldSpec("is_epic").label).toBe("Milestone");
    } finally {
      setMilestoneFlag(false);
    }
  });

  it("draws the server's word on the card flag of a type", () => {
    const type = { id: "e", name: "Epic", label: "Milestone", icon: null, color: null };
    expect(typeFacts([type as never]).get("e")?.name).toBe("Milestone");
    expect(typeFacts([{ ...type, label: undefined } as never]).get("e")?.name).toBe("Epic");
  });
});

/**
 * No file beside `memberWords.ts` writes "epic" in a text a person reads. The
 * entries below are the fixed texts that go through `memberText` at the read,
 * or that are not text for a person.
 */
const READ_THROUGH: Record<string, readonly string[]> = {
  "app/projects/components/ProjectsSettings.tsx": ["The kinds of work a task can be"],
  "app/projects/components/TypeManager.tsx": ["const EPIC_NOTE ="],
  "app/projects/components/TaskBody.tsx": ['data-testid="epic-rollup"'],
  "app/projects/components/CompactFilterBar.tsx": ['chip.clear.kind === "epic"'],
  "app/projects/lib/compactChrome.ts": ['{ kind: "epic" }', 'key: "epic"'],
  "app/projects/lib/taskEpic.ts": ['"A subtask cannot be an epic.'],
  "components/projects/ProjectToolCards.tsx": ['label: "Epic contract saved"'],
  // A tool name that the code reads, not a text.
  "components/ThinkingContainer.tsx": ['name.includes("epic")'],
  "lib/cardFields.ts": ['"is_epic": { label: "Epic"'],
  "lib/toolSteps.ts": ['object: "an epic contract"'],
};

function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return sources(path);
    return /\.tsx?$/.test(name) && !name.includes(".test.") ? [path] : [];
  });
}

describe("no other file writes the word", () => {
  it("has no 'epic' in a string outside the list", () => {
    const found: string[] = [];
    for (const path of sources(SRC)) {
      const file = relative(SRC, path).replace(/\\/g, "/");
      if (file === "lib/memberWords.ts") continue;
      const code = readFileSync(path, "utf-8").replace(/\/\*[\s\S]*?\*\//g, "");
      for (const line of code.split(/\r?\n/)) {
        if (/^\s*\/\//.test(line)) continue;
        // A quoted string, a template or JSX text that holds the word.
        if (!/(["'`>])[^"'`<>{}]*\bepics?\b[^"'`<>{}]*(["'`<])/i.test(line)) continue;
        if ((READ_THROUGH[file] ?? []).some((mark) => line.includes(mark))) continue;
        found.push(`${file}: ${line.trim()}`);
      }
    }
    expect(found).toEqual([]);
  });
});

describe("the flag state on the server", () => {
  // `toolSteps` and `cardFields` run in route handlers too, and both read
  // `planFlag`. A React hook in it fails `next build`, which pr-check does not run.
  it("reaches server code with no React hook in the shared files", () => {
    for (const file of ["planFlag.ts", "dataCache.ts", "memberWords.ts"]) {
      const code = readFileSync(join(__dirname, file), "utf-8");
      expect(code, file).not.toMatch(/from\s+["']react["']/);
      expect(code, file).not.toMatch(/^["']use client["']/m);
      expect(code, file).not.toContain("useMilestoneFlag\"");
    }
  });
});
