// The plan card in the chat (WS-39 EM-5). The rules are in `lib/planEditCard.test.ts`.
//
// R7 fences. Each test names the mutation that turns it red.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import ConfirmationCard from "@/components/ConfirmationCard";
import { NO_EDITS, asPlanEdits, asTaskEdits, cardFromEvent, formEditsReducer, receiptLabel } from "@/lib/confirmationQueue";
import { PLAN_CARD_TITLE } from "@/lib/planEditCard";

const read = (rel: string) => readFileSync(fileURLToPath(new URL(`../${rel}`, import.meta.url)), "utf8").replace(/\r\n/g, "\n");
const own = { owner: "", after: [] as string[], description: "" };
const LONG = `First line\n${"word ".repeat(300)}THE END`;
const EDIT = {
  kind: "plan", project: "Website", contract: true,
  milestones: [{
    key: "milestone-1", name: "Online booking works", date: "2027-03-01", outcome: "A customer books.",
    checks: ["It books"], fixed: false,
    tasks: [
      { key: "a", title: "Build the page", fixed: false, facts: "Asha", ...own, owner: "dan@acme.test", description: LONG },
      { key: "old-2", title: "Pick <b>colours</b>", fixed: true, facts: "already here", ...own },
    ],
  }],
  tasks: [],
};
const VALUE = {
  request_id: "r1", title: "Save this plan?", detail: "1 new milestone in «Website»", fenced: true,
  context: ["project: «Website»", "milestone 1: «Online booking works» · by 2027-03-01", "milestone 1 task 1: «Build the page»",
    "joins the project: «dan@acme.test»"].join("\n"),
};
const noop = () => {};
const draw = (extra: Record<string, unknown> = {}) => {
  const card = cardFromEvent({ ...VALUE, edit: EDIT })!;
  return renderToStaticMarkup(createElement(ConfirmationCard, {
    title: card.title, detail: card.detail, context: card.context, fenced: true, planEdit: card.planEdit,
    onApprove: noop, onReject: noop, onEditAnswer: noop, ...extra,
  }));
};

describe("the plan card", () => {
  // Mutation: draw the card with no form → red.
  it("shows the plan as fields, folded by milestone, with Create all and Not now", () => {
    const html = draw();
    expect(html).toContain(PLAN_CARD_TITLE);
    for (const text of ["Milestone", "Date (optional)", "Outcome", "Tasks", "Done when", "Add a task", "Add a check", "Create all", "Not now"]) {
      expect(html).toContain(`${text}<`);
    }
    for (const value of ["Online booking works", "2027-03-01", "A customer books.", "Build the page", "It books"]) {
      expect(html).toContain(`value="${value}"`);
    }
    expect(html).not.toContain(">Approve<");
  });

  // Mutation: draw no line of the project → the member cannot see where the press writes → red.
  it("names the project that it writes to, in text and before the plan", () => {
    const html = draw();
    const text = html.replace(/<[^>]+>/g, "|");
    expect(text).toMatch(/In the project \|+Website\|/);
    expect(html.indexOf("data-plan-project")).toBeLessThan(html.indexOf("data-plan-milestone"));
    expect(html.indexOf("data-plan-project")).toBeGreaterThan(html.indexOf(PLAN_CARD_TITLE));
    expect(html).not.toContain('data-card-field="project"');
  });

  // Mutation: cut the description, or leave it out → the press saves words that nobody saw → red.
  it("holds each word of a description, and folds it with Show all", () => {
    expect(draw()).toContain(LONG);
    expect(read("components/PlanCardForm.tsx")).toMatch(/<ShowMore cap=\{DESCRIPTION_CAP\}>\s*<p [^>]*data-plan-description="">\{row\.description\}/);
  });

  // Mutation: draw the fields always → the press of an org with no contract gets a 404 → red.
  it("has no Outcome and no Done when for an organization without them", () => {
    const off = { ...EDIT, contract: false, milestones: [{ ...EDIT.milestones[0], outcome: "", checks: [] }] };
    const html = draw({ planEdit: cardFromEvent({ ...VALUE, edit: off })!.planEdit });
    expect(html).toContain("Date (optional)");
    for (const gone of ["Outcome", "Done when", "Add a check"]) expect(html).not.toContain(gone);
  });

  // Mutation: let the field take each year → red.
  it("offers the years that the plan door takes", () => {
    expect(draw()).toMatch(/type="date"[^>]*min="1900-01-01"[^>]*max="2999-12-31"/);
  });

  // Mutation: draw a fixed row as an input → the server refuses the change after the press → red.
  it("shows work that exists as text that no one edits, and as text only", () => {
    const html = draw();
    expect(html).toContain("Pick &lt;b&gt;colours&lt;/b&gt;");
    expect(html).not.toContain('value="Pick');
    expect(html).toContain("already here");
  });

  // Mutation: hide every row of the card → the member does not see who joins → red.
  it("keeps the line of who joins the project, and draws no plan row twice", () => {
    const html = draw();
    expect(html).toContain("dan@acme.test");
    expect(html).not.toContain('data-card-field="milestone N');
  });

  // Mutation: draw the form with no answer path → red.
  it("is the plain card with no answer path, and with an unknown form", () => {
    expect(draw({ onEditAnswer: undefined })).toContain(">Approve<");
    expect(cardFromEvent({ ...VALUE, edit: { ...EDIT, kind: "other" } })?.planEdit).toBeUndefined();
    expect(cardFromEvent({ ...VALUE, edit: EDIT })?.edit).toBeUndefined();
  });

  it("keeps the edits by kind, and names the plan on the receipt", () => {
    const card = cardFromEvent({ ...VALUE, edit: EDIT })!;
    const edits = formEditsReducer(NO_EDITS, { key: card.key, value: card.planEdit!.values });
    expect(asPlanEdits(edits.get(card.key))).toBe(card.planEdit!.values);
    expect(asTaskEdits(edits.get(card.key))).toBeUndefined();
    expect(receiptLabel(card)).toBe("Plan for Website");
  });

  // Mutation: call onApprove for a changed plan → the model's values are saved, not the member's → red.
  it("sends the plan of the form on the press, and uses shared controls only", () => {
    const src = read("components/ConfirmationCard.tsx");
    expect(src).toContain("if (planForm && draft.edits && onEditAnswer) { onEditAnswer(planApproval(planForm, draft.edits)); return; }");
    expect(read("components/PlanCardForm.tsx")).not.toMatch(/<(input|button|textarea|select)\b/);
  });
});
