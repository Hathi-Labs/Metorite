/**
 * Task 7556 fence (`workflows_app.md` §3.3b): the time of a signed webhook.
 *
 * Mutation 1: draw the setting with no secret. "says nothing with no secret" turns red.
 * Mutation 2: the box reads another key. "shows the setting that is stored" turns red.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import TriggerPanel from "./TriggerPanel";

const draw = (config: Record<string, unknown>) =>
  renderToStaticMarkup(
    createElement(TriggerPanel, {
      triggers: [{ kind: "webhook", enabled: true, config }],
      hookUrl: "https://gateway.test/workflows/hooks/t",
      published: true,
      onChange: () => {},
      onClose: () => {},
      crmForms: false,
    }),
  );
const box = (html: string) => html.slice(0, html.indexOf("Refuse a request with no time")).split("<input").pop() ?? "";

describe("the time of a signed webhook", () => {
  it("names the header when the trigger has a secret", () => {
    const html = draw({ secret: "s" });
    expect(html).toContain("X-CC-Timestamp");
    expect(box(html)).not.toContain('checked=""');
  });

  it("shows the setting that is stored", () => {
    expect(box(draw({ secret: "s", needs_time: true }))).toContain('checked=""');
  });

  it("says nothing with no secret", () => {
    expect(draw({})).not.toContain("X-CC-Timestamp");
  });
});
