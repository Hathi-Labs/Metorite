/**
 * The link under a write receipt (WS-39 EM-5). On a phone the assistant is a
 * full-screen sheet, so a link that only navigates loads its page behind the
 * sheet. The link tells the dock first, through the seam of the task pills.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { click, type RenderedLink } from "@/lib/nextLinkMock.fixture";

const push = vi.fn();
const links = vi.hoisted(() => [] as unknown[]) as RenderedLink[];

vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));
vi.mock("next/link", async () => (await import("@/lib/nextLinkMock.fixture")).nextLinkModule(links));

import { PillNavigateContext } from "@/components/ui/EntityPill";
import ProjectToolCards from "./ProjectToolCards";

const ID = "0f8fad5b-d9cb-469f-a165-70867728950e";
const CASES = [
  {
    label: "Open the plan", href: `/projects?project=${ID}&view=plan`, name: "propose_plan",
    result: `unknown: row 1 x\nstopped: Metorite did not confirm the save.\n  link: /projects?project=${ID}&view=plan`,
  },
  { label: "Open in Projects", href: `/projects?task=${ID}`, name: "update_task", result: `Updated.\n  full_id: ${ID}` },
];

beforeEach(() => {
  push.mockClear();
  links.length = 0;
});

describe.each(CASES)("$label", ({ label, href, name, result }) => {
  const draw = (before: ((href: string) => void) | null) =>
    renderToStaticMarkup(createElement(
      PillNavigateContext.Provider, { value: before },
      createElement(ProjectToolCards, { toolEvents: [{ id: "t-1", name, status: "done", result } as never] }),
    ));

  // Mutation: drop `before?.(href)` of `ReceiptLink`.
  it("tells the surface before it navigates", () => {
    const before = vi.fn();
    const html = draw(before);
    expect(html).toContain(`href="${href.replace("&", "&amp;")}"`);
    expect(html).toContain(label);
    expect(links).toHaveLength(1);
    expect(click(links[0], push)).toMatchObject({ leftToBrowser: false });
    expect(before.mock.calls).toEqual([[href]]);
    expect(push).toHaveBeenCalledWith(href);
    expect(before.mock.invocationCallOrder[0]).toBeLessThan(push.mock.invocationCallOrder[0]);
  });

  // Mutation: drop `shouldIntercept`.
  it("leaves the surface as it is for a new tab", () => {
    const before = vi.fn();
    draw(before);
    for (const how of [{ metaKey: true }, { ctrlKey: true }, { shiftKey: true }, { button: 1 }]) {
      expect(click(links[0], push, how).leftToBrowser).toBe(true);
    }
    expect(before).not.toHaveBeenCalled();
    expect(push).not.toHaveBeenCalled();
  });

  it("navigates with no provider", () => {
    draw(null);
    click(links[0], push);
    expect(push).toHaveBeenCalledWith(href);
  });
});
