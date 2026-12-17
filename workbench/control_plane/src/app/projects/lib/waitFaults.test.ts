/**
 * WS-AP AP-9c (task 4658): the four P1 faults of "Wait on someone" that the
 * owner asked to fix before the flag flip (`waiting_on_me.md` §8, AP-9c).
 * Each block names the fault, and the mutation that turns it red.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import { pickerTakesEscape } from "./assignees";
import {
  type Focusable,
  focusAfterClose,
  keepOpener,
  nextWaitRequest,
  openerOf,
  openerReachable,
  takenWait,
} from "./askPerson";
import {
  DECISION_COPY,
  answerBox,
  answerFailure,
  answerProblem,
  answerSlot,
  answerText,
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
    // `TaskBody` draws the panel. Projects draws `TaskBody` in `TaskPanel`,
    // and My Tasks draws it in `ItemDetail`. My Day opens `TaskPanel`.
    expect(source("components", "TaskBody.tsx")).toContain("<DecisionPanel");
    expect(source("components", "TaskPanel.tsx")).toContain("<TaskBody");
    expect(readFileSync(join(here, "..", "tasks", "components", "ItemDetail.tsx"), "utf8")).toContain("<TaskBody");
  });

  // Mutation caught (F1): `answerBox(row, null)`, so the box never reads
  // "Your reply".
  it("labels the box from the pick", () => {
    expect(source("components", "DecisionPanel.tsx")).toContain("const box = answerBox(row, picked);");
  });

  // Mutation caught (F1): `answerFailure(status, undefined)`, so a 422 lost
  // the server's text.
  it("passes the server's text to the failure copy", () => {
    const panel = source("components", "DecisionPanel.tsx");
    expect(panel).toContain("const message = err instanceof Error ? err.message : undefined;");
    expect(panel).toContain("const failed = answerFailure(status, message);");
  });

  // Mutation caught (repair 3): one text for both slots, so a reply typed
  // before a switch to Not me went out as the reason.
  it("keeps the reply apart from the reason", () => {
    const texts = { reply: "Yes, 4 lakh", reason: "" };
    expect(answerSlot(row, "reply")).toBe("reply");
    expect(answerSlot(row, "not_me")).toBe("reason");
    expect(answerText(row, "reply", texts)).toBe("Yes, 4 lakh");
    expect(answerText(row, "not_me", texts)).toBe("");
    expect(answerText(row, "not_me", { reply: "Yes", reason: "Try Raj" })).toBe("Try Raj");
    const panel = source("components", "DecisionPanel.tsx");
    expect(panel).toContain("const reason = answerText(row, picked, texts);");
    // Mutation caught (delta verify): the box drew `texts.reply` for every pick.
    expect(panel).toMatch(/<Textarea[\s\S]{0,200}value=\{reason\}/);
    expect(panel).not.toContain("value={texts.");
    expect(panel).toContain("setTexts((t) => ({ ...t, [slot]: next }));");
    expect(panel).toContain("decisionsApi.answer(row.id, picked, reason)");
    expect(panel).not.toContain("setReason(");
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

  // Mutation caught (repair 2): the reach test ignored, so at 390 px the
  // focus went to the list row behind the full-screen panel.
  it("gives the button the focus when the panel covers the opener", () => {
    const card = fake();
    const button = fake();
    expect(focusAfterClose(card, button, () => false)).toBe(button);
    expect(card.focused).toBe(0);
    const placed = (hit: unknown, w = 100) => {
      const el = {
        getBoundingClientRect: () => ({ left: 0, top: 0, width: w, height: 20 }),
        contains: (o: unknown) => o === inner,
      };
      const inner = {};
      return { el, at: (x: number, y: number) => (x === 50 && y === 10 ? (hit === "self" ? el : hit === "inner" ? inner : hit) : null) };
    };
    let p = placed("self");
    expect(openerReachable(p.el, p.at)).toBe(true);
    p = placed("inner");
    expect(openerReachable(p.el, p.at)).toBe(true);
    p = placed({ panel: true });
    expect(openerReachable(p.el, p.at)).toBe(false);
    p = placed("self", 0);
    expect(openerReachable(p.el, p.at)).toBe(false);
  });

  // Mutation caught (F2): a second W replaced the first opener.
  it("keeps the first opener while the form is open", () => {
    const card = fake({ tagName: "DIV" });
    const field = fake({ tagName: "INPUT" });
    expect(keepOpener(true, card, field)).toBe(card);
    expect(keepOpener(false, card, field)).toBe(field);
    expect(keepOpener(true, null, field)).toBe(field);
  });

  // Mutation caught (repair 1): Escape with the list open went on to the
  // panel, and closed the panel and the form.
  it("lets Escape close the open list only", () => {
    expect(pickerTakesEscape({ key: "Escape" }, true)).toBe(true);
    expect(pickerTakesEscape({ key: "Escape" }, false)).toBe(false);
    expect(pickerTakesEscape({ key: "Escape", metaKey: true }, true)).toBe(false);
    expect(pickerTakesEscape({ key: "Enter" }, true)).toBe(false);
    const picker = source("components", "AssigneePicker.tsx");
    expect(picker).toMatch(
      /if \(escapeClosesListOnly && pickerTakesEscape\(e, open\)\) \{\s*e\.preventDefault\(\);\s*e\.stopPropagation\(\);\s*setOpen\(false\);/,
    );
  });

  // Mutation caught (delta verify): the stop at the list for every host, so
  // TaskCardForm never saw the first Escape and kept the typed text. Also a
  // default of true, or TaskCardForm opting in.
  it("stops Escape at the list in 'Wait on someone' only, so TaskCardForm still clears", () => {
    const picker = source("components", "AssigneePicker.tsx");
    expect(picker).toContain("escapeClosesListOnly = false,");
    expect(picker).toMatch(
      /if \(escapeClosesListOnly && pickerTakesEscape\(e, open\)\) \{[\s\S]{0,120}\} else if \(e\.key === "Escape"\) setOpen\(false\);/,
    );
    expect(source("components", "WaitOnSomeone.tsx")).toMatch(/focusRequest=\{focusRequest\}\s+escapeClosesListOnly/);
    const card = readFileSync(join(here, "..", "..", "components", "TaskCardForm.tsx"), "utf8");
    // The card's own key handler clears the typed text on the first Escape.
    expect(card).toContain('if (e.key === "Escape" && typed) { onTyped(""); setLine(""); }');
    const use = /<AssigneePicker[\s\S]*?\/>/.exec(card)?.[0] ?? "";
    expect(use).not.toBe("");
    expect(use).not.toContain("escapeClosesListOnly");
    // No other host opts in.
    for (const f of ["TaskBody.tsx", "PromoteFields.tsx", "BulkBar.tsx"]) {
      expect(source("components", f)).not.toContain("escapeClosesListOnly");
    }
  });

  // Mutation caught (delta verify): `formOpen` not set in `openForm` or not
  // cleared in `closeForm`, so a second W took a new opener, or a W after
  // Cancel kept the old one.
  it("keeps the open state of the form in step with open and close", () => {
    const panel = source("components", "DecisionPanel.tsx");
    expect(panel).toMatch(
      /const openForm = useCallback\(\(from: Element \| null\) => \{\s*opener\.current = keepOpener\(formOpen\.current, opener\.current, from\);\s*formOpen\.current = true;/,
    );
    expect(panel).toMatch(/const closeForm = useCallback\(\(\) => \{\s*formOpen\.current = false;/);
  });

  // Mutation caught (F4): the page kept the request, so a new card for the
  // same task (side to full) opened a cancelled form again.
  it("takes a request once", () => {
    const seq = { current: 0 };
    const a = nextWaitRequest(seq, "t1");
    expect(a).toEqual({ taskId: "t1", n: 1 });
    expect(takenWait(a, 1)).toBeNull();
    const b = nextWaitRequest(seq, "t1");
    expect(b.n).toBe(2);
    expect(takenWait(b, 1)).toBe(b);
    const page = readFileSync(join(here, "page.tsx"), "utf8");
    expect(page).toContain("onWaitTaken={takeWait}");
    expect(page).toContain("setWaitFor((cur) => takenWait(cur, n))");
    expect(page).not.toMatch(/n: \(cur\?\.n \?\? 0\) \+ 1/);
    expect(source("components", "TaskPanel.tsx")).toContain("onWaitTaken={onWaitTaken}");
    expect(source("components", "TaskBody.tsx")).toContain("onWaitTaken={onWaitTaken}");
    expect(source("components", "DecisionPanel.tsx")).toContain("onWaitTaken?.(waitRequest ?? 0);");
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
  // or the form opened without the focus in "Who". F1: the give-back call
  // removed, or the button box with no ref, so the fallback is never there.
  it("wires the rules into the panel and the form, through the shell's command seam", () => {
    const panel = source("components", "DecisionPanel.tsx");
    expect(panel).toMatch(
      /if \(giveBack === 0\) return;[\s\S]{0,200}focusAfterClose\(opener\.current, waitBox\.current\?\.querySelector\("button"\) \?\? document\.querySelector<HTMLElement>\("\[data-wait-open\]"\), \(el\) =>\s*openerReachable\(el as unknown as Placed, \(x, y\) => document\.elementFromPoint\(x, y\)\)/,
    );
    expect(panel).toContain("<div ref={waitBox}>");
    // F2: each open, and each W while open, focuses "Who"; the opener stays.
    expect(panel).toContain("opener.current = keepOpener(formOpen.current, opener.current, from);");
    expect(panel).toContain("setWhoFocus((n) => n + 1);");
    expect(panel).toContain("focusRequest={whoFocus}");
    expect(panel).toContain("onCancel={closeForm}");
    expect(panel).toMatch(/onSent=\{\(\) => \{\s*closeForm\(\);/);
    expect(panel).toContain("openForm(e.currentTarget)");
    expect(panel).toContain("openForm(typeof document === \"undefined\" ? null : document.activeElement)");
    expect(panel).not.toMatch(/setAsking\(false\)\}/);
    expect(source("components", "WaitOnSomeone.tsx")).toMatch(/peopleOnly\s+focusRequest=\{focusRequest\}/);
    const picker = source("components", "AssigneePicker.tsx");
    expect(picker).toMatch(
      /if \(focusRequest <= focused\.current \|\| !field\) return;\s*focused\.current = focusRequest;\s*field\.focus\(\);/,
    );
    // D89: the key W stays a command of the shell. No new key listener.
    for (const f of ["DecisionPanel.tsx", "WaitOnSomeone.tsx", "AssigneePicker.tsx"]) {
      expect(source("components", f)).not.toMatch(/addEventListener\(\s*["']key/);
    }
    expect(source("lib", "commands.ts")).toMatch(/id: "panel\.waitOnSomeone"[\s\S]{0,300}sequence: \["w"\]/);
  });
});
