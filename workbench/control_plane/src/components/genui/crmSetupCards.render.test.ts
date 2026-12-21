/**
 * The setup cards draw, wait, lock and stay inert (SET-1b, task 6264).
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { TEMPLATE_REGISTRY } from "@/components/genUITemplates";
import { pathAnswer, pipelinesFrom, understoodAnswer } from "@/lib/crmSetupCards";
import { DECLINED_ANSWER } from "@/lib/declineAnswer";
import { ASK_TEMPLATES } from "@/lib/chatPlacement";

export const UNDERSTOOD = {
  facts: [
    { text: "You sell borewell pumps to farms in Gujarat", source: "from your message" },
    { text: "A sale takes about 3 weeks", source: "from your message" },
  ],
};
export const PATH = {
  question: "One path, or two?",
  pipelines: [
    { name: "Pump sales", stages: [
      { name: "Enquiry", win_chance: 10 }, { name: "Site visit", win_chance: 30 },
      { name: "Quote sent", win_chance: 55 }, { name: "Won (won)" }, { name: "Lost (lost)" },
    ] },
    { name: "AMC renewals", stages: [{ name: "Due", win_chance: 70 }, { name: "Renewed (won)" }] },
  ],
};
const draw = (name: string, data: object, ctx?: object) =>
  renderToStaticMarkup(createElement(() => TEMPLATE_REGISTRY[name](data as never, ctx as never)));
const live = { onAction: () => {}, onDecline: () => {} };

describe("What I understood", () => {
  it("shows one line per fact with its source, a pencil and That's right", () => {
    const html = draw("crmSetupUnderstood", UNDERSTOOD, live);
    expect(html.match(/data-setup-fact/g)).toHaveLength(2);
    expect(html).toContain("from your message");
    expect(html).toContain("That&#x27;s right");
    expect(html.match(/aria-label="Edit line/g)).toHaveLength(2);
  });
  it("shows the file and page of a fact from an upload (SET-3)", () => {
    const html = draw("crmSetupUnderstood",
      { facts: [{ text: "Sells pumps to farms", source: "brochure.pdf, page 2" }] }, live);
    expect(html).toContain("brochure.pdf, page 2");
  });
  it("is an ask, and locks with no pencil once answered", () => {
    expect(ASK_TEMPLATES.has("crmSetupUnderstood")).toBe(true);
    const html = draw("crmSetupUnderstood", UNDERSTOOD,
      { ...live, answered: understoodAnswer([{ text: "Edited line", source: "" }]) });
    expect(html).toContain("Edited line");
    expect(html).not.toContain("Edit line");
    expect(html).toContain("Confirmed");
  });
  it("says so when there is no live chat", () => {
    expect(draw("crmSetupUnderstood", UNDERSTOOD)).toContain("needs the live chat");
  });
});

describe("Your sales path", () => {
  it("shows each pipeline as chips with the win chance, and Apply", () => {
    const html = draw("crmSetupPath", PATH, live);
    expect(html.match(/data-setup-pipeline/g)).toHaveLength(2);
    expect(html.match(/data-setup-chip/g)).toHaveLength(7);
    expect(html).toContain("55%");
    expect(html).toContain("100%");
    expect(html).toContain("Apply");
    expect(html).toContain("2 pipelines · 7 stages");
    expect(html).toContain("One path, or two?");
  });
  it("draws the sent plan, locked, after a reload", () => {
    const plan = pipelinesFrom(PATH.pipelines).slice(0, 1);
    plan[0].stages[1].name = "Visit";
    const html = draw("crmSetupPath", PATH, { ...live, answered: pathAnswer(plan) });
    expect(html).toContain("Visit");
    expect(html).not.toContain("AMC renewals");
    expect(html).not.toContain(">Apply<");
    expect(html).toContain("Plan sent");
  });
  it("is no success when the member answered in the chat", () => {
    const html = draw("crmSetupPath", PATH, { ...live, answered: "Answered in the chat" });
    expect(html).not.toContain("Plan sent");
    expect(html).not.toContain(">Apply<");
    expect(html).toContain("Nothing was made");
  });
  it("shows the decline note", () => {
    expect(draw("crmSetupPath", PATH, { ...live, answered: DECLINED_ANSWER })).toContain("Not answered");
  });
});
