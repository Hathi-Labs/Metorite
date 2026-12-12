/**
 * CRX 10b (task 6195, crm_complete.md §16): who gets a new lead. The flag off draws
 * no section. The draft and its words are pure. Nothing here picks an owner: the
 * server does (`routes/crm/assign.py`, `test_crm_assign_r8.py`).
 */

import { createElement, type ComponentProps } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import {
  draftChanged,
  draftOf,
  draftProblem,
  matchWords,
  moveRule,
  newRule,
  ruleBody,
  type AssignRule,
  type DraftRule,
} from "../lib/leadAssign";
import { visibleSections } from "../lib/settingsSections";
import { LeadAssignView } from "./LeadAssignCard";

const none = vi.fn();
const PRIYA = "priya@x.test";
const RAJ = "raj@x.test";
const SAVED: AssignRule[] = [
  { id: "r1", field: "lead_source", value: "Expo", kind: "member", emails: [PRIYA], next: PRIYA, reason: "Rule 1: source Expo" },
  { id: "r2", field: null, value: null, kind: "turn", emails: [PRIYA, RAJ], next: RAJ, reason: "Rule 2: the rest, in turn" },
];
const MEMBERS = [
  { email: PRIYA, name: "Priya", member: true },
  { email: RAJ, name: "Raj", member: true },
];

function view(over: Partial<ComponentProps<typeof LeadAssignView>> = {}): string {
  return renderToStaticMarkup(
    createElement(LeadAssignView, {
      lists: [{ value: "", label: "Default list" }],
      list: "",
      onList: none,
      saved: SAVED,
      draft: draftOf(SAVED),
      members: MEMBERS,
      busy: false,
      error: null,
      done: null,
      onRetry: none,
      onDraft: none,
      onSave: none,
      ...over,
    }),
  );
}

describe("the section", () => {
  const base = { isAdmin: true, mode: "native" as const };
  const ids = (ctx: Parameters<typeof visibleSections>[0]) => visibleSections(ctx).map((s) => s.id);

  it("shows to an admin of a Native CRM with the flag on only", () => {
    expect(ids({ ...base, leadAssign: true })).toContain("lead-assign");
    expect(ids(base)).not.toContain("lead-assign");
    expect(ids({ ...base, isAdmin: false, leadAssign: true })).not.toContain("lead-assign");
    expect(ids({ ...base, mode: "mirror", leadAssign: true })).not.toContain("lead-assign");
  });
});

describe("the draft", () => {
  it("sends what the server reads, and one member for a member rule", () => {
    const rule: DraftRule = { key: "k", id: null, field: "lead_source", value: " Expo ", kind: "member", emails: [PRIYA, RAJ] };
    expect(ruleBody(rule)).toEqual({ id: null, field: "lead_source", value: "Expo", kind: "member", emails: [PRIYA] });
    expect(ruleBody({ ...rule, field: null })).toMatchObject({ field: null, value: null });
  });

  it("knows a change, and a rule for the rest that is not last", () => {
    const draft = draftOf(SAVED);
    expect(draftChanged(SAVED, draft)).toBe(false);
    const moved = moveRule(draft, 1, -1);
    expect(draftChanged(SAVED, moved)).toBe(true);
    expect(draftProblem(moved)).toMatch(/^Rule 1 is for all other leads/);
    expect(draftProblem(draft)).toBeNull();
    expect(draftProblem([{ ...draft[0], value: " " }])).toBe("Rule 1: type the lead source.");
    expect(moveRule(draft, 0, -1)).toBe(draft);
  });

  it("starts a new rule in turn, for the rest, with two members", () => {
    expect(newRule([PRIYA, RAJ, "c@x.test"])).toMatchObject({ id: null, field: null, kind: "turn", emails: [PRIYA, RAJ] });
  });

  it("says which leads a rule fits", () => {
    expect(matchWords({ field: "lead_source", value: "Expo" })).toBe("Leads with the source Expo");
    expect(matchWords({ field: "source", value: "agent" })).toBe("Leads that came from the chat");
    expect(matchWords({ field: null, value: "" })).toBe("All other leads");
  });
});

describe("the card", () => {
  it("draws each rule in order, and the next member of a turn", () => {
    const html = view();
    expect(html).toContain("Who gets new leads");
    expect(html.indexOf("Rule 1 · Leads with the source Expo")).toBeLessThan(html.indexOf("Rule 2 · All other leads"));
    expect(html).toContain("Next lead goes to Raj.");
    expect(html).toContain("Save rules");
  });

  it("says what to do with no rules, and while it loads", () => {
    expect(view({ saved: [], draft: [] })).toContain("No rules yet.");
    expect(view({ saved: null, draft: [] })).toContain("Loading…");
  });

  it("shows the error with Retry when the read failed", () => {
    const html = view({ saved: null, draft: [], error: "That did not work. Try again." });
    expect(html).toContain("That did not work. Try again.");
    expect(html).toContain("Retry");
  });
});
