// CRM-U17b-3: "Remove" of a business rule offers Undo (spec crm_platform.md
// section 20.21). Each rule runs through the real runner of `useAction` and
// the real undo runner, with a fake API that makes a new id on each create.
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { EMPTY_UNDO, createUndoRunner, record } from "@/lib/undo";
import { createActionRunner, type ActionState, IDLE_ACTION } from "@/lib/useAction";

import { CrmError } from "../lib/api";
import { ruleError, type BusinessRule, type RuleScope } from "../lib/rules";
import { REMOVE_FAILED, RESTORE_FAILED, removeRuleSpec } from "../lib/saveUndo";
import { BusinessRulesView, type RuleHandlers } from "./BusinessRules";

type Row = { id: string; body: string; scope: RuleScope };

/** The store of the gateway: a create takes the words and the scope only. */
function fakeApi(...seed: Row[]) {
  let n = 0;
  const rows = new Map(seed.map((r) => [r.id, r]));
  const calls: string[] = [];
  const fail: { add?: unknown; remove?: unknown } = {};
  return {
    rows,
    calls,
    fail,
    words: () => [...rows.values()].map((r) => `${r.scope}:${r.body}`).sort(),
    addRule: async (body: string, scope: RuleScope) => {
      calls.push(`add ${scope} ${body}`);
      await Promise.resolve();
      if (fail.add) throw fail.add;
      const id = `new${++n}`;
      rows.set(id, { id, body, scope });
      return { id };
    },
    removeRule: async (id: string) => {
      calls.push(`remove ${id}`);
      if (fail.remove) throw fail.remove;
      if (!rows.delete(id)) throw new CrmError("There is no such rule.", 404, "no_rule");
    },
  };
}

/** The real stack and gate of `UndoProvider`, with no React. */
function stack() {
  let s = EMPTY_UNDO;
  const undo = createUndoRunner({ read: () => s, write: (next) => void (s = next), busy: () => {} });
  return {
    undo,
    host: { record: (e: Parameters<typeof record>[1]) => void (s = record(s, e)), undoEntry: undo.undoEntry },
  };
}

const A: Row = { id: "a", body: "All amounts net of GST", scope: "org" };
const B: Row = { id: "b", body: "Rent is pass-through", scope: "me" };

describe("Remove then Undo", () => {
  it("gives a rule with the same words and scope, under a new id", async () => {
    const api = fakeApi(A);
    const s = stack();
    const mark = createActionRunner(s.host);
    await mark.run(removeRuleSpec({ api, rule: A }));
    expect(api.words()).toEqual([]);
    expect(mark.get()).toMatchObject({ phase: "done", canUndo: true });
    await mark.undo();
    expect(api.words()).toEqual(["org:All amounts net of GST"]);
    expect([...api.rows.keys()]).toEqual(["new1"]);
    mark.dispose();
  });

  it("redo removes the NEW id, and the cycle repeats", async () => {
    const api = fakeApi(A);
    const s = stack();
    const mark = createActionRunner(s.host);
    await mark.run(removeRuleSpec({ api, rule: A }));
    for (let i = 1; i <= 3; i++) {
      await s.undo.undo();
      expect([...api.rows.keys()]).toEqual([`new${i}`]);
      await s.undo.redo();
      expect(api.calls.at(-1)).toBe(`remove new${i}`);
      expect(api.words()).toEqual([]);
    }
    mark.dispose();
  });

  it("a second Undo creates nothing, even at the same time", async () => {
    const api = fakeApi(A);
    const spec = removeRuleSpec({ api, rule: A });
    await spec.write();
    const entry = spec.undo as { undo: () => Promise<void> };
    await Promise.all([entry.undo(), entry.undo()]);
    await entry.undo();
    expect(api.rows.size).toBe(1);
    expect(api.calls.filter((c) => c.startsWith("add"))).toHaveLength(1);
  });

  it("several removals come back with Ctrl+Z, newest first", async () => {
    const api = fakeApi(A, B);
    const s = stack();
    const mark = createActionRunner(s.host);
    await mark.run(removeRuleSpec({ api, rule: A }));
    await mark.run(removeRuleSpec({ api, rule: B }));
    expect(mark.get().undoLabel).toBe(`removed the rule "${B.body}"`);
    await s.undo.undo();
    expect(api.words()).toEqual(["me:Rent is pass-through"]);
    await s.undo.undo();
    expect(api.words()).toEqual(["me:Rent is pass-through", "org:All amounts net of GST"].sort());
    mark.dispose();
  });

  it("a redo of a new copy that is already gone succeeds", async () => {
    const api = fakeApi(A);
    const s = stack();
    const mark = createActionRunner(s.host);
    await mark.run(removeRuleSpec({ api, rule: A }));
    await s.undo.undo();
    api.rows.clear();
    await s.undo.redo();
    await s.undo.undo();
    expect(api.rows.size).toBe(1);
    mark.dispose();
  });
});

describe("failures", () => {
  it("a failed delete shows words in the mark, keeps the rule, and Try again removes it", async () => {
    const api = fakeApi(A);
    const s = stack();
    const mark = createActionRunner(s.host);
    api.fail.remove = new Error("boom");
    await mark.run(removeRuleSpec({ api, rule: A }));
    expect(mark.get()).toMatchObject({ phase: "failed", error: REMOVE_FAILED, canUndo: false });
    expect(api.rows.size).toBe(1);
    api.fail.remove = undefined;
    await mark.retry();
    expect(api.rows.size).toBe(0);
    expect(mark.get()).toMatchObject({ phase: "done", canUndo: true });
    mark.dispose();
  });

  it("a delete of a rule that was never there is a failure, not a success", async () => {
    const mark = createActionRunner(stack().host);
    await mark.run(removeRuleSpec({ api: fakeApi(), rule: A }));
    expect(mark.get()).toMatchObject({ phase: "failed", error: "There is no such rule." });
  });

  it("a failed re-create shows its reason, keeps the rule data, and Try again writes it", async () => {
    const api = fakeApi(A);
    const s = stack();
    const mark = createActionRunner(s.host);
    await mark.run(removeRuleSpec({ api, rule: A }));
    api.fail.add = new CrmError("A list holds at most 30 rules. Remove one first.", 409, "too_many_rules");
    await mark.undo();
    expect(mark.get()).toMatchObject({ phase: "failed", error: "A list holds at most 30 rules. Remove one first." });
    api.fail.add = new TypeError("x is not a function");
    await mark.retry();
    expect(mark.get().error).toBe(RESTORE_FAILED);
    api.fail.add = undefined;
    await mark.retry();
    expect(api.words()).toEqual(["org:All amounts net of GST"]);
    mark.dispose();
  });

  it("ruleError shows a clean CrmError only, never a raw one", () => {
    expect(ruleError(new CrmError("Only a CRM admin changes this.", 403), "F")).toBe("Only a CRM admin changes this.");
    expect(ruleError(new CrmError("Internal Server Error", 500), "F")).toBe("F");
    expect(ruleError(new Error("plain words"), "F")).toBe("F");
  });
});

describe("the mark on the card", () => {
  const handlers: RuleHandlers = { busy: null, onChange: async () => true, onRemove: () => {} };
  const done: ActionState = { ...IDLE_ACTION, phase: "done", saved: true, canUndo: true };
  const html = (rules: BusinessRule[], removal: { scope: RuleScope; action: ActionState } | null) =>
    renderToStaticMarkup(createElement(BusinessRulesView, {
      read: { off: false, body: { rules, can_admin: true } },
      failed: false, onRetry: () => {}, handlers, onAdd: async () => true,
      choices: [], onClear: () => {}, removal,
    }));

  it("stays when the last rule of a list is gone, beside the empty line", () => {
    const out = html([], { scope: "me", action: done });
    expect(out).toContain("No rule of your own yet.");
    expect(out).toContain("Saved ✓");
    expect(out).toContain(">Undo<");
  });

  it("is one mark, in the list that held the rule", () => {
    const out = html([], { scope: "org", action: done });
    expect(out.match(/>Undo</g)).toHaveLength(1);
    expect(out.indexOf(">Undo<")).toBeLessThan(out.indexOf("For you only"));
    // Each list keeps its live region, so a screen reader hears the change.
    expect(html([], null).match(/data-save-mark="none"/g)).toHaveLength(2);
  });

  it("no toast serves Remove (a source check: absence has no other test)", () => {
    const src = readFileSync(new URL("./BusinessRules.tsx", import.meta.url), "utf-8");
    expect(src).toContain("removal.run(removeRuleSpec({ api, rule }))");
    expect(src).not.toContain("run(rule.id, () => api.removeRule");
  });
});
