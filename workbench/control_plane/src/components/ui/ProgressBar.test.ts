import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import ProgressBar from "./ProgressBar";

const draw = (props: Record<string, unknown>) =>
  renderToStaticMarkup(createElement(ProgressBar, { percent: 40, label: "Import", ...props } as never));

describe("ProgressBar", () => {
  it("keeps the default look: the caption, the h-2 track and the primary fill", () => {
    const out = draw({ detail: "40 of 100" });
    expect(out).toContain("h-2");
    expect(out).toContain("bg-primary");
    expect(out).toContain("40 of 100");
    expect(out).toContain("40%");
  });
  it("draws the bar only with caption false, and keeps the role and the aria values", () => {
    const out = draw({ caption: false, size: "sm", tone: "critical" });
    expect(out).toContain('role="progressbar"');
    expect(out).toContain('aria-label="Import"');
    expect(out).toContain('aria-valuenow="40"');
    expect(out).toContain("h-1");
    expect(out).toContain("bg-destructive");
    expect(out).not.toContain(">40%<");
  });
  it("draws an empty track with no aria-valuenow for null", () => {
    const out = draw({ percent: null, caption: false });
    expect(out).not.toContain("aria-valuenow");
    expect(out).toContain("width:0%");
  });
});
