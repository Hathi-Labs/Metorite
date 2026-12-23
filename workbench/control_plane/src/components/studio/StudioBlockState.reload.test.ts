/**
 * Task 6603, review of PR 4848: a wrapper that drew its children once keeps them through a reload.
 * A screen that sets loading after each write would else unmount its view, and a table in it would
 * lose its sort, search and page. The node vitest has no stateful renderer, so this file gives the
 * component one ref that lives across calls, and reads what each call returns.
 * Mutation: drop the drewChildren check -> the second call returns the skeleton.
 */
import { isValidElement, type ReactElement } from "react";
import { describe, expect, it, vi } from "vitest";

const ref = { current: false };
vi.mock("react", async (orig) => ({ ...(await orig<typeof import("react")>()), useRef: () => ref }));

const { default: StudioBlockState } = await import("@/components/studio/StudioBlockState");

const childrenOf = (el: unknown) => (isValidElement(el) ? (el as ReactElement<{ children?: unknown }>).props.children : undefined);

describe("a wrapper through a reload", () => {
  it("keeps its children when loading turns on again after the first draw", () => {
    ref.current = false;
    const first = StudioBlockState({ loading: true, error: null, children: "the claims" });
    expect(childrenOf(first)).not.toBe("the claims");
    const drawn = StudioBlockState({ loading: false, error: null, children: "the claims" });
    expect(childrenOf(drawn)).toBe("the claims");
    const reload = StudioBlockState({ loading: true, error: null, children: "the claims" });
    expect(childrenOf(reload)).toBe("the claims");
  });
  it("still draws the error over its children", () => {
    ref.current = true;
    const failed = StudioBlockState({ loading: false, error: "boom", children: "the claims" });
    expect(childrenOf(failed)).not.toBe("the claims");
  });
});
