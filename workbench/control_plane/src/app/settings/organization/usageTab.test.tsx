// ORG-USAGE-1 fix round 2: the load error of the Usage tab, the sort label of a
// phone, and the counts of the chip and the muted group.
import { isValidElement, type ReactElement, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { readFileSync } from "node:fs";
import { describe, expect, it, vi } from "vitest";

import FilterPills from "@/components/FilterPills";

import { UsageLoadError, othersLabel } from "./UsageTab";

/** Each React element under *node*, depth first. */
function elements(node: ReactNode): ReactElement[] {
  if (!isValidElement(node)) return [];
  const el = node as ReactElement<{ children?: ReactNode }>;
  const kids = ([] as ReactNode[]).concat(el.props.children ?? []);
  return [el, ...kids.flatMap(elements)];
}

describe("a failed first read keeps the tab (fix round 2)", () => {
  const message = "Could not load the usage counts. The server answered 502, so it may be busy or restarting. Try again.";

  it("says what happened and offers Try again", () => {
    const html = renderToStaticMarkup(<UsageLoadError message={message} onRetry={() => {}} />);
    expect(html).toContain("502");
    expect(html).toContain("Try again");
    expect(html).toContain('role="alert"');
  });

  it("Try again reads the report again", () => {
    const retry = vi.fn();
    const tree = UsageLoadError({ message, onRetry: retry });
    const button = elements(tree).find(
      (el) => (el.props as { children?: ReactNode }).children === "Try again",
    );
    expect(button).toBeDefined();
    (button!.props as { onClick: () => void }).onClick();
    expect(retry).toHaveBeenCalledTimes(1);
  });
});

describe("the sort pills of a phone", () => {
  it("tell a screen reader that they sort", () => {
    const html = renderToStaticMarkup(
      <FilterPills label="Sort by" items={[{ id: "name", label: "Name" }]} activeId="name" onChange={() => {}} />,
    );
    expect(html).toContain('aria-label="Sort by"');
    expect(html).not.toContain('aria-label="Filters"');
  });

  it("the Usage tab names its sort pills Sort by", () => {
    const tab = readFileSync(`${__dirname}/UsageTab.tsx`, "utf8");
    // Mutation: the strip back to "Filters" -> red.
    expect(tab).toMatch(/<FilterPills\s+label="Sort by"/);
  });

  it("keep the old name for a filter strip", () => {
    const html = renderToStaticMarkup(
      <FilterPills items={[{ id: "all", label: "All" }]} activeId="all" onChange={() => {}} />,
    );
    expect(html).toContain('aria-label="Filters"');
  });
});

describe("the chip and the muted group count apart", () => {
  it("the muted group names its own count", () => {
    expect(othersLabel(2)).toBe("Invited or suspended · 2. Not counted in the line above.");
  });
});
