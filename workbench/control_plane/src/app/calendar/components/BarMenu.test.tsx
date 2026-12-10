// CAL-UX-2 (task 6015): the menu rows and the date button of the bar.
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { BarMenuList } from "./BarMenu";
import { MiniMonth } from "./DateMenu";

describe("a bar menu", () => {
  const html = renderToStaticMarkup(
    <BarMenuList
      label="Plan my day"
      onPick={() => {}}
      rows={[
        { id: "a", label: "Start my day", hint: "Pick the one thing" },
        { id: "b", label: "Fit what is left", hint: "Use the time", offReason: "Nothing left to move today" },
      ]}
    />,
  );
  it("shows a label and a line for each row", () => {
    expect(html).toContain("Start my day");
    expect(html).toContain("Pick the one thing");
  });
  it("turns a row off and gives the reason in place of the line", () => {
    expect(html.match(/disabled=""/g)).toHaveLength(1);
    expect(html).toContain("Nothing left to move today");
    expect(html).not.toContain("Use the time");
  });
});

describe("the small month", () => {
  it("marks a day that has events with a dot", () => {
    const html = renderToStaticMarkup(
      <MiniMonth month={new Date(2026, 11, 1)} selected={new Date(2026, 11, 10)} marked={new Set(["2026-12-10"])} onPick={() => {}} onStep={() => {}} />,
    );
    expect(html.match(/data-has-events/g)).toHaveLength(1);
    expect(html).toContain("December 2026");
  });
});
