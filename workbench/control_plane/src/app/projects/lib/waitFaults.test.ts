/**
 * WS-AP AP-9c (task 4658): the four P1 faults of "Wait on someone" that the
 * owner asked to fix before the flag flip (`waiting_on_me.md` §8, AP-9c).
 * Each block names the fault, and the mutation that turns it red.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import { type Focusable, focusAfterClose, openerOf } from "./askPerson";
import {
  DECISION_COPY,
  answerBox,
  answerFailure,
  answerProblem,
  askedLine,
  closesText,
  readTaskDecisions,
} from "./decisions";

const here = join(__dirname, "..");
const source = (...p: string[]) => readFileSync(join(here, ...p), "utf8");

const ASK = {
  id: "d-1",
  subject_id: "t-1",
  decider: "me@x.test",
  options: [
    { key: "reply", label: "Reply" },
    { key: "not_me", label: "Not me" },
  ],
  question: "Can you confirm the budget?",
  asked_by: "priya@x.test",
  source: "person",
  state: "open",
  created_at: "2026-12-01T08:00:00Z",
  expires_at: "2026-12-11T18:29:00Z",
  due_at: "2026-12-04T18:29:00Z",
  answered_by: null,
  answer_key: null,
  answer_reason: null,
  answered_at: null,
};

describe("P1-1: an empty Reply is not a dead end", () => {
  const row = readTaskDecisions({ decisions: [ASK], waiting_on: [] }).decisions[0];

  // Mutation caught: `source` not read from the wire, so `reply` reads as a
  // decision option and the box stays "Reason (optional)".
  it("labels the box 'Your reply' and requires it for a reply to a person ask", () => {
    expect(row.source).toBe("person");
    expect(answerBox(row, "reply")).toEqual({
      label: "Your reply",
      placeholder: DECISION_COPY.replyPlaceholder,
      required: true,
    });
    expect(answerProblem(row, "reply", "   ")).toBe(DECISION_COPY.replyMissing);
    expect(answerProblem(row, "reply", "Yes, 4 lakh")).toBeNull();
  });

  it("keeps the reason optional for Not me, a choice and an ALN decision", () => {
    expect(answerBox(row, "not_me").required).toBe(false);
    expect(answerProblem(row, "not_me", "")).toBeNull();
    const aln = { ...row, source: "align" };
    expect(answerBox(aln, "reply")).toMatchObject({ label: "Reason (optional)", required: false });
    expect(answerProblem(aln, "reply", "")).toBeNull();
  });

  // Mutation caught: no 422 case, so the card said "Try again" to a refusal
  // that no retry can pass.
  it("shows the server's own text on a 422", () => {
    const f = answerFailure(422, "A reply needs the words of the reply.");
    expect(f).toEqual({ text: "A reply needs the words of the reply.", reload: false });
    expect(f.text).not.toMatch(/Try again/);
  });

  // Mutation caught: Send not held while the reply is empty.
  it("holds Send until the reply has words, in the one panel that every host draws", () => {
    const panel = source("components", "DecisionPanel.tsx");
    expect(panel).toContain("answerProblem(row, picked, reason)");
    expect(panel).toMatch(/disabled=\{busy \|\| problem !== null\}/);
    expect(panel).toContain("if (!picked || problem) return;");
    // Projects and My Tasks both draw `TaskBody`, which draws the panel.
    expect(source("components", "TaskBody.tsx")).toContain("<DecisionPanel");
  });
});

describe("P1-3: the person asked reads the date that the asker set", () => {
  const name = (e: string) => (e === "priya@x.test" ? "Priya Nair" : e);

  // Mutation caught: `due_at` dropped by `readTaskDecisions`.
  it("reads due_at on the decider's row", () => {
    const row = readTaskDecisions({ decisions: [ASK], waiting_on: [] }).decisions[0];
    expect(row.due_at).toBe(ASK.due_at);
  });

  // Mutation caught: the line built without the date (the old line).
  it("says 'By <day>' through the same seam that the asker reads", () => {
    const row = readTaskDecisions({ decisions: [ASK], waiting_on: [] }).decisions[0];
    const by = closesText(ASK.due_at, "By");
    expect(by).toMatch(/^By .*Dec/);
    const line = askedLine(row, name);
    expect(line).toContain(`${by}.`);
    expect(line.startsWith("Priya Nair asks you to decide.")).toBe(true);
    expect(line).toContain(closesText(ASK.expires_at));
    const panel = source("components", "DecisionPanel.tsx");
    expect(panel).toContain("askedLine(row, nameOf)");
  });

  it("says no date when the asker set none", () => {
    const row = readTaskDecisions({ decisions: [{ ...ASK, due_at: null }], waiting_on: [] }).decisions[0];
    expect(askedLine(row, name)).not.toContain("By ");
  });
});

describe("P1-4: the focus goes into the form and comes back", () => {
  const fake = (over: Partial<Focusable> = {}) => {
    const el = { isConnected: true, tagName: "BUTTON", focused: 0, focus() { el.focused += 1; }, ...over };
    return el;
  };

  // Mutation caught: the body kept as the opener, so Cancel left the focus
  // on the page body.
  it("never takes the page body as the opener", () => {
    expect(openerOf(fake({ tagName: "BODY" }))).toBeNull();
    expect(openerOf(null)).toBeNull();
    expect(openerOf({})).toBeNull();
    const card = fake({ tagName: "DIV" });
    expect(openerOf(card)).toBe(card);
  });

  // Mutation caught: no focus call after Cancel or Send.
  it("gives the focus back to the opener, or to the button when the opener is gone", () => {
    const card = fake();
    const button = fake();
    expect(focusAfterClose(card, button)).toBe(card);
    expect(card.focused).toBe(1);
    const gone = fake({ isConnected: false });
    expect(focusAfterClose(gone, button)).toBe(button);
    expect(button.focused).toBe(1);
    expect(focusAfterClose(null, null)).toBeNull();
  });

  // Mutation caught: Cancel or Send set `asking` false without `closeForm`,
  // or the form opened without the focus in "Who".
  it("wires the rules into the panel and the form, through the shell's command seam", () => {
    const panel = source("components", "DecisionPanel.tsx");
    expect(panel).toContain("onCancel={closeForm}");
    expect(panel).toMatch(/onSent=\{\(\) => \{\s*closeForm\(\);/);
    expect(panel).toContain("openForm(e.currentTarget)");
    expect(panel).toContain("openForm(typeof document === \"undefined\" ? null : document.activeElement)");
    expect(panel).not.toMatch(/setAsking\(false\)\}/);
    expect(source("components", "WaitOnSomeone.tsx")).toMatch(/peopleOnly\s+focusOnMount/);
    const picker = source("components", "AssigneePicker.tsx");
    expect(picker).toMatch(/if \(!focusOnMount \|\| !field \|\| focused\.current\) return;[\s\S]{0,80}field\.focus\(\);/);
    // D89: the key W stays a command of the shell. No new key listener.
    for (const f of ["DecisionPanel.tsx", "WaitOnSomeone.tsx", "AssigneePicker.tsx"]) {
      expect(source("components", f)).not.toMatch(/addEventListener\(\s*["']key/);
    }
    expect(source("lib", "commands.ts")).toMatch(/id: "panel\.waitOnSomeone"[\s\S]{0,300}sequence: \["w"\]/);
  });
});
