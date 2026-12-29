/**
 * RUNG 0 (task 3382): a Save must not drop the fields the save answer lacks.
 * `PUT /workflows/{id}` answers with no `versions`, `hook_url` or `hook_path`, and the
 * page reads `detail.versions.length`, so `setDetail(<the save answer>)` crashed the page
 * ("This page did not load") on every Save, Validate, Test and Publish.
 * Fence: the save path merges the answer into the detail it already holds.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import { addEvent, triggersSaved, triggersToSave } from "./eventTriggers";
import type { TriggerSpec } from "./types";

const PAGE = readFileSync(join(__dirname, "../../studio/workflows/[id]/page.tsx"), "utf-8");

describe("the editor save keeps the detail it already holds", () => {
  it("merges the answer of updateWorkflow, and never sets it raw", () => {
    const at = PAGE.indexOf("await updateWorkflow(id");
    expect(at).toBeGreaterThan(0);
    const block = PAGE.slice(at, at + 600);
    expect(block).toMatch(/setDetail\(\(d\) => \(d \? \{ \.\.\.d, \.\.\.wf \} : wf\)\)/);
    expect(block).not.toMatch(/setDetail\(wf\)/);
  });
});

/**
 * BRAIN-5f-2: a save sends the triggers only when they changed in this tab. The gateway replaces them as a whole.
 * Mutation: send them each time, in `triggersToSave` or in the page. Let a draft save, or a change during a save, clear the mark.
 */
describe("a save leaves the stored triggers when none changed", () => {
  const stored: TriggerSpec[] = [{ id: "t", kind: "event", enabled: true, config: { source: "studio" } }];

  it("sends no triggers, and not an empty list, for a change of the name or the steps", () => {
    expect(triggersToSave(false, stored)).toEqual({});
    expect(triggersToSave(false, [])).toEqual({});
    expect(triggersToSave(true, stored)).toEqual({ triggers: stored });
    // The last trigger went: the empty list is the change.
    expect(triggersToSave(true, [])).toEqual({ triggers: [] });
    expect(JSON.stringify(triggersToSave(true, addEvent([])))).toBe('{"triggers":[{"kind":"event","enabled":true,"config":{"source":"zoho"}}]}');
  });

  it("keeps a change that the save did not send", () => {
    const next = addEvent(stored);
    expect(triggersSaved(true, stored, stored)).toBe(true);
    expect(triggersSaved(true, stored, null)).toBe(true);
    // A draft save sends no triggers.
    expect(triggersSaved(false, stored, stored)).toBe(false);
    // A trigger changed while the save ran.
    expect(triggersSaved(true, stored, next)).toBe(false);
    // The page clears the mark in this one place, and it notes each change for the check.
    expect(PAGE).toContain("if (triggersSaved(withTriggers, triggers, triggersNow.current)) setTriggersDirty(false);");
    expect(PAGE.match(/setTriggersDirty\(false\)/g)).toHaveLength(1);
    expect(PAGE).toMatch(/setTriggers\(next\);\s+triggersNow\.current = next;\s+setTriggersDirty\(true\);/);
  });

  it("asks the page if a trigger changed", () => {
    expect(PAGE).toContain('const withTriggers = parts === "all" && triggersDirty;');
    expect(PAGE).toContain("...triggersToSave(withTriggers, triggers),");
    expect(PAGE).toContain("[id, name, nodes, toGraph, triggers, triggersDirty]");
    expect(PAGE).not.toContain("triggers: cleanTriggers");
    expect(PAGE.match(/setTriggersDirty\(true\)/g)).toHaveLength(1);
  });
});
