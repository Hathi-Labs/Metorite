// R7 fence `studio-plan-card-draws-sections`: the plan card draws sections in words. No « » mark, no id and no
// "(N)" blob reaches the member, and a card with a plan hides the raw text body.

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import ConfirmationCard from "@/components/ConfirmationCard";
import { StudioPlanBody } from "@/components/studio/StudioPlanBody";
import { planFromEvent } from "@/lib/studio/planCard";

const plan = planFromEvent({
  name: "STL Cost Calculator", icon: "Calculator", purpose: "Price a print job.",
  screens: [{ name: "Home", line: "Shows All estimates" }],
  data: [{ name: "Estimate", fields: ["Weight (number)", "Customer name"], more: 0 }],
  actions: ["Estimate aggregate", "Send the quote"], connections: ["Gmail"], audience: "The print shop",
  custom: [{ kind: "screen", need: "A price screen", gap: "No ready-made screen prices a print job by weight and time, with a margin." }],
  files: [{ path: "screens/price.tsx", lines: 3 }],
  runtime: "It runs in the browser.", cost: "Build cost: not priced yet.",
  approve: "Approve saves and publishes this app now.", held: false,
})!;

describe("StudioPlanBody", () => {
  const html = renderToStaticMarkup(createElement(StudioPlanBody, { plan }));
  it("draws each section", () => {
    for (const id of ["screens", "data", "actions", "connections", "audience", "custom"]) {
      expect(html).toContain(`data-plan-section="${id}"`);
    }
    expect(html).toContain("STL Cost Calculator");
    expect(html).toContain("Estimate aggregate");
    expect(html).toContain("Approve saves and publishes this app now.");
  });
  it("shows the whole gap of a custom piece", () => {
    expect(html).toContain("with a margin.");
  });
  it("shows no mark, no id and no count blob", () => {
    expect(html).not.toMatch(/[«»]/);
    expect(html).not.toMatch(/Actions \(\d+\)|Nav:|estimate_aggregate/);
  });
});

describe("ConfirmationCard with a plan", () => {
  const card = renderToStaticMarkup(createElement(ConfirmationCard, {
    title: "Build «STL Cost Calculator»?", detail: "8 parts. Build cost: not priced yet.",
    context: "App «stl-cost-calculator-2»: «STL Cost Calculator»\nActions (6): «estimate_aggregate»",
    fenced: true, plan, onApprove: () => {}, onReject: () => {},
  }));
  it("draws the plan, not the text of the context", () => {
    expect(card).toContain("data-plan-card");
    expect(card).not.toContain("stl-cost-calculator-2");
    expect(card).not.toMatch(/[«»]/);
    expect(card).toContain("Approve");
    expect(card).toContain("Reject");
  });
  it("is the card of before with no plan", () => {
    const old = renderToStaticMarkup(createElement(ConfirmationCard, {
      title: "Send?", context: "To: a@b.c\nSubject: Hi", onApprove: () => {}, onReject: () => {},
    }));
    expect(old).not.toContain("data-plan-card");
    expect(old).toContain("data-card-field");
  });
});
