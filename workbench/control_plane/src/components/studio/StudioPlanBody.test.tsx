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
  it("counts the custom pieces past the cap of the server (STU-LAND review P2.3)", () => {
    expect(plan.customMore).toBe(0);
    const capped = planFromEvent({ ...plan, name: "STL Cost Calculator", custom_more: 3, custom: [] })!;
    expect(capped.customMore).toBe(3);
    const body = renderToStaticMarkup(createElement(StudioPlanBody, { plan: capped }));
    expect(body).toContain('data-plan-section="custom"');
    expect(body).toContain("and 3 more");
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

// STU-LAND (task 5554), item 1 of the verifier: the card draws each twin, so it hides nothing that Approve publishes.
describe("StudioPlanBody draws each twin of the card text", () => {
  const full = planFromEvent({
    name: "STL Cost Calculator", screens: [{ name: "Home", line: "" }], data: [{ name: "Estimate", fields: ["Weight"], more: 0 }],
    workflows: ["Quote follow-up", "Daily digest"], workflows_more: 1, views: ["All estimates", "Printers"],
    skill: "A skill for the chat, with 1 action.", nav: "1 menu section, 1 menu row", parts: 7,
    tables: "Fields: 3 (1 hot, 1 required). Rules: 1.",
    files: [{ path: "screens/price.tsx", lines: 3 }], files_summary: { count: 1, lines: 3, hash: "ffffffffffff" },
    approve: "Approve saves and publishes this app now.",
  })!;
  const html = renderToStaticMarkup(createElement(StudioPlanBody, { plan: full }));
  it("draws the workflows, the views, the skill, the menu, the tables line, the parts and the file hash", () => {
    // Mutation: drop any of the seven from the body -> red.
    expect(html).toContain('data-plan-section="workflows"');
    expect(html).toContain("Quote follow-up");
    expect(html).toContain("and 1 more");
    expect(html).toContain("Views: All estimates, Printers");
    expect(html).toContain('data-plan-section="skill"');
    expect(html).toContain("Menu: 1 menu section, 1 menu row");
    expect(html).toContain("Fields: 3 (1 hot, 1 required). Rules: 1.");
    expect(html).toContain("7 parts.");
    expect(html).toContain("hash ffffffffffff");
  });
  it("reads a bad hash as no summary, so no text reaches it", () => {
    const bad = planFromEvent({ name: "A", files_summary: { count: 1, lines: 1, hash: "<b>x</b>" } })!;
    expect(bad.filesSummary).toBeNull();
  });
});
