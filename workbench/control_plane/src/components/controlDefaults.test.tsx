/**
 * STU-LAND (task 5554): the shared Tabs and Switch draw the same markup as on origin/main.
 *
 * cc29f5743e (STU-CF-R1, task 5547) moved the class strings of the segmented bar into
 * `SEGMENT_TRACK` and `segmentClass`, so the studio kit draws the same bar, and gave `Switch` an
 * optional `id`. Every app draws both controls. `__fixtures__/mainControlMarkup.json` holds the
 * server markup of each case below, rendered from `Tabs.tsx` and `ui/Switch.tsx` of origin/main
 * at 548b8403fa. With the defaults, the markup of today must be the same text.
 *
 * STU-RUN-2 (task 6019): a `disabled` segment carries `aria-disabled` and is dim, as the Draft / Live switch needs.
 * The two segmented cases of the fixture hold that. No tab bar of main set `disabled` on a segment.
 *
 * Task 6747: each tab carries `type="button"`, so Enter in a form does not press a tab. The three tab cases hold that.
 *
 * Mutation: change a class of `segmentClass`, or always write the `id` of a Switch. A case turns red.
 */
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import Tabs from "@/components/Tabs";
import { Switch } from "@/components/ui/Switch";

const MAIN = JSON.parse(
  readFileSync(new URL("./__fixtures__/mainControlMarkup.json", import.meta.url), "utf8"),
) as { markup: Record<string, string> };

const TABS = [
  { id: "a", label: "Alpha", icon: "Inbox", count: 3, note: "First" },
  { id: "b", label: "Beta" },
  { id: "c", label: "Gamma", count: 0, disabled: true },
];
const none = () => {};

describe("the shared controls draw as on origin/main", () => {
  it("Tabs, segmented by default and underline", () => {
    const draw = (props: Record<string, unknown>) =>
      renderToStaticMarkup(createElement(Tabs, { tabs: TABS, onTabChange: none, ...props } as never));
    expect(draw({ activeTab: "a" })).toBe(MAIN.markup["tabs:segmented"]);
    expect(draw({ activeTab: "b", variant: "segmented" })).toBe(MAIN.markup["tabs:segmented-b"]);
    expect(draw({ activeTab: "a", variant: "underline" })).toBe(MAIN.markup["tabs:underline"]);
  });

  it("Switch with no id, on, off, disabled and with no label", () => {
    const draw = (props: Record<string, unknown>) =>
      renderToStaticMarkup(createElement(Switch, { onChange: none, ...props } as never));
    expect(draw({ checked: false, label: "Sync" })).toBe(MAIN.markup["switch:off"]);
    expect(draw({ checked: true, label: "Sync" })).toBe(MAIN.markup["switch:on"]);
    expect(draw({ checked: true, label: "Sync", disabled: true, title: "Off" })).toBe(MAIN.markup["switch:disabled"]);
    expect(draw({ checked: false })).toBe(MAIN.markup["switch:nolabel"]);
  });

  it("a Switch writes its id only when the caller names one", () => {
    const html = renderToStaticMarkup(createElement(Switch, { checked: false, onChange: none, label: "Sync", id: "s1" }));
    expect(html).toContain('id="s1"');
    expect(html.replace(' id="s1"', "")).toBe(MAIN.markup["switch:off"]);
  });
});
