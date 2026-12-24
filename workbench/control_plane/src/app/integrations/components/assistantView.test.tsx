// INT-SHAPE (task 6557): the page of the one assistant (D99) names no internal
// agent, no tool id and no token count.
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import AssistantView, { ASSISTANT_AREAS } from "./AssistantView";

const html = renderToStaticMarkup(createElement(AssistantView));
const text = html.replace(/<[^>]*>/g, " ");

describe("what the assistant can do", () => {
  it("draws each area, and speaks of one assistant", () => {
    for (const a of ASSISTANT_AREAS) expect(text).toContain(a.title);
    expect(text).toContain("one assistant");
  });

  it("links to Connected only for a member who can open it", () => {
    expect(html).toContain("/integrations?view=connections");
    expect(renderToStaticMarkup(createElement(AssistantView, { canOpenConnected: false }))).not.toContain("view=connections");
  });

  it("holds no table of agents and no word of the machine", () => {
    expect(html).not.toContain("<table");
    expect(text).not.toMatch(/\b[a-z]+_[a-z_]+\b/);
    expect(text).not.toMatch(/token|inject|famil|scope|core floor|-assistant|orchestrator|task-manager|app-builder/i);
  });
});
