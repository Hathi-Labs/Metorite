/**
 * `__ccScreen.mount` puts a screen under the toast provider (L4b, task 4882).
 *
 * `useToast()` never throws. With no provider it gives a stub that draws nothing,
 * and its `show` returns "". So "no throw" alone proves nothing, and the test
 * reads the id that the real provider returns. vitest has no DOM here, so
 * `createRoot` is replaced, and the tree that `mount` gives it draws on the server.
 *
 * Mutation: drop `ToastProvider` from `mount` -> the id is "" and the case fails.
 */
import { createElement, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { useToast } from "@cc/ui/blocks";

const drawn: ReactNode[] = [];
vi.mock("react-dom/client", () => ({
  createRoot: () => ({ render: (node: ReactNode) => drawn.push(node) }),
}));

describe("__ccScreen.mount", () => {
  it("mounts a screen that calls useToast() under the provider of the toasts", async () => {
    await import("./screenRuntime");
    const runtime = (globalThis as unknown as { __ccScreen: { mount: (s: () => ReactNode) => void } }).__ccScreen;
    const ids: string[] = [];
    function Screen() {
      const toast = useToast();
      ids.push(toast.show({ key: "saved", title: "Saved" }));
      return createElement("p", { "data-screen": "" }, "drawn");
    }
    vi.stubGlobal("document", { getElementById: () => ({}) });
    try {
      expect(() => runtime.mount(Screen)).not.toThrow();
    } finally {
      vi.unstubAllGlobals();
    }
    expect(drawn).toHaveLength(1);
    expect(renderToStaticMarkup(drawn[0])).toContain('data-screen=""');
    expect(ids[0]).toBeTruthy();
  });
});
