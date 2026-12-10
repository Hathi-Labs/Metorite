// The publish card of a Studio app draws what changed, and its buttons say Publish and Not yet.
//
// Mutations, each one red here:
//   - label the buttons Approve and Reject on a publish card -> "the buttons say Publish and Not yet";
//   - draw the text of the context beside the groups -> "no mark, no id and no hash";
//   - drop the "since" block -> "says what changed since the approval".
import { readFileSync } from "node:fs";
import path from "node:path";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import ConfirmationCard from "@/components/ConfirmationCard";
import { cardFromEvent } from "@/lib/confirmationQueue";

const { card: payload } = JSON.parse(
  readFileSync(path.resolve(__dirname, "../../../../../tests/fixtures/studio_publish_card.json"), "utf8"),
) as { card: Record<string, unknown> };

function draw(plan: unknown): string {
  const c = cardFromEvent({
    title: "Publish version 3 of STL cost calculator?", detail: "This replaces version 2.", fenced: true, request_id: "r1",
    context: `Screens and code:\n- «Calculator»\nDraft ${"a".repeat(64)}, files ${"b".repeat(64)}`, plan,
  })!;
  return renderToStaticMarkup(createElement(ConfirmationCard, {
    title: c.title, detail: c.detail, context: c.context, fenced: c.fenced, plan: c.plan, publish: c.publish,
    onApprove: () => undefined, onReject: () => undefined,
  }));
}

describe("the publish card", () => {
  const html = draw(payload);
  const words = html.replace(/<[^>]*>/g, " ").replace(/\s+/g, " ");

  it("asks for this version, and says what it replaces", () => {
    expect(words).toContain("Publish version 3 of STL cost calculator?");
    expect(words).toContain("This replaces version 2.");
  });

  it("draws each group with its rows", () => {
    for (const id of ["code", "pages", "data", "actions", "access", "libraries", "notes"]) {
      expect(html, id).toContain(`data-plan-section="${id}"`);
    }
    expect(words).toContain("Calculator");
    expect(words).toMatch(/\d+ lines added, \d+ removed/);
    expect(words).toContain("Estimates: new field Discount");
    expect(words).toContain("Connects to Gmail with one shared account");
    expect(words).toContain("three");
  });

  it("says what changed since the approval", () => {
    expect(words).toContain("You approved an earlier version. Since then:");
    expect(draw({ ...payload, since: [] })).not.toContain("data-publish-since");
  });

  it("the buttons say Publish and Not yet", () => {
    expect(html).toMatch(/data-confirmation-approve[^>]*>[\s\S]*?Publish/);
    expect(words).toContain("Not yet");
    expect(words).not.toMatch(/\bApprove\b|\bReject\b/);
  });

  it("no mark, no id and no hash", () => {
    expect(words).not.toMatch(/[«»]/);
    expect(words).not.toMatch(/[0-9a-f]{12}/);
  });

  it("a payload that it cannot read draws the text, with Approve and Reject", () => {
    const old = draw({ ...payload, groups: "x" }).replace(/<[^>]*>/g, " ");
    expect(old).toContain("Screens and code");
    expect(old).toMatch(/Approve/);
  });
});
