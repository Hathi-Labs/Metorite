/**
 * STU-LY-7c-2 fence: a chart tile opens the list of one group (`studio_layouts.md` LY-7, task 5113).
 *
 * With a `ChartPickContext`, the chart gives `LiveChart` a pick, and a menu under the chart lists the groups that
 * link. The "Other" mark, a group that `bucketOf` refuses and a kind with no link take no click and are not in the
 * menu. With no context (chat), the chart has no pick and no menu.
 *
 * Mutation 1: list the Other mark in the menu. "Other is not in the menu" turns red.
 * Mutation 2: drop the `LINK_KINDS` check. "scatter" turns red.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

const live = vi.hoisted(() => ({ picks: [] as boolean[] }));
vi.mock("@/components/LiveChart", async () => {
  const react = await import("react");
  return {
    default: (props: { onPick?: unknown }) => {
      live.picks.push(typeof props.onPick === "function");
      return react.createElement("i", { "data-stub-live": props.onPick ? "pick" : "none" });
    },
  };
});
vi.mock("@/components/ui/SelectButton", async () => {
  const react = await import("react");
  return {
    default: (props: { label: string; options: { value: string; label: string }[] }) =>
      react.createElement("i", { "data-stub-menu": props.label, "data-options": JSON.stringify(props.options) }),
  };
});

import StudioChart from "./StudioChart";
import type { AggGroup } from "@/lib/studio/aggregateModel";
import { type ChartPick, ChartPickContext } from "@/lib/studio/chartPickContext";
import type { Row } from "@/lib/studio/dataDoor";

const g = (key: unknown, count: number) => ({ key, count, values: [count] });
const AGG: Row = {
  measures: [{ op: "count" }], currencies: [null], folded: 2,
  groups: [g("open", 10), g("won", 15), g("gone", 3), g(null, 1)], other: g(null, 4), total: g(null, 33),
};

const PICK: ChartPick = {
  title: "Visits by status",
  bucketOf: (x: AggGroup) => (x.key === "gone" ? null : x.key === null ? "e" : `v.${String(x.key)}`),
  open: () => {},
};

function draw(kind: string, pick: ChartPick | null): string {
  const chart = createElement(StudioChart, { data: { type: kind, title: "Visits by status" }, rows: [AGG] });
  return renderToStaticMarkup(pick ? createElement(ChartPickContext.Provider, { value: pick }, chart) : chart);
}
const options = (html: string) => {
  const m = /data-options="([^"]*)"/.exec(html);
  return m ? (JSON.parse(m[1].replace(/&quot;/g, '"')) as { value: string; label: string }[]) : null;
};

describe("a chart with a pick", () => {
  it("gives LiveChart a pick, and a menu of the groups that link", () => {
    const html = draw("bar", PICK);
    expect(html).toContain('data-stub-live="pick"');
    expect(html).toContain('data-stub-menu="Open the list of one group: Visits by status"');
    expect(options(html)).toEqual([
      { value: "v.open", label: "open" }, { value: "v.won", label: "won" }, { value: "e", label: "(none)" }]);
  });
  it("Other is not in the menu, and a group that bucketOf refuses is not either", () => {
    const labels = options(draw("donut", PICK))!.map((o) => o.label);
    expect(labels).not.toContain("Other");
    expect(labels).not.toContain("gone");
  });
  it("scatter, box, heatmap, radar and waterfall take no pick and draw no menu", () => {
    for (const kind of ["scatter", "box", "heatmap", "radar", "waterfall"]) {
      const html = draw(kind, PICK);
      expect(html).not.toContain('data-stub-live="pick"');
      expect(html).not.toContain("data-stub-menu");
    }
  });
  it("no group that links: no pick and no menu", () => {
    const html = draw("bar", { ...PICK, bucketOf: () => null });
    expect(html).toContain('data-stub-live="none"');
    expect(html).not.toContain("data-stub-menu");
  });
});

describe("a chart with no context, as in chat", () => {
  it("has no pick and no menu", () => {
    const html = draw("bar", null);
    expect(html).toContain('data-stub-live="none"');
    expect(html).not.toContain("data-stub-menu");
  });
});
