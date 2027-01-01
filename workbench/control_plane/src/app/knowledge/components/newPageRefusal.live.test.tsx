/**
 * MT-1k: the New page form after a 409 `other_organization`. The sentence shows,
 * and the typed title stays. The real form and the real client run here.
 *
 * Mutations. Each one turns this file red: `detailOf` drops
 * `otherOrganizationText`, or the form clears the title after an error.
 */
import { MiniEvent, miniDocument } from "@/lib/testing/miniDom";

import { act, createElement, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, expect, it, vi } from "vitest";

// The small DOM has no focus trap and no portal, and Base UI measures its panel.
vi.mock("@/components/ui/Modal", () => ({
  default: ({ open, children }: { open: boolean; children: ReactNode }) => (open ? createElement("div", null, children) : null),
}));
vi.mock("@/components/ui/SelectButton", () => ({ default: () => null, SelectButton: () => null }));

import NewPageDialog from "./NewPageDialog";

const SENTENCE =
  "Your account changed since you opened this page, so nothing was saved. Copy your text, then load the page again.";
let root: Root;
afterEach(() => {
  act(() => root.unmount());
  vi.unstubAllGlobals();
});

it("shows the sentence and keeps the title", async () => {
  const fetchMock = vi.fn(async () =>
    new Response(JSON.stringify({ detail: { code: "other_organization", message: SENTENCE } }), { status: 409 }));
  vi.stubGlobal("fetch", fetchMock);
  const created = vi.fn();
  const box = miniDocument.createElement("div");
  miniDocument.body.appendChild(box);
  root = createRoot(box as unknown as Element);
  await act(async () =>
    root.render(createElement(NewPageDialog, { ask: {}, spaces: [], onClose: () => {}, onCreated: created })));

  const title = box.querySelector("input")!;
  // A browser gives an input with no type the type "text", and React asks for it.
  title.type = "text";
  await act(async () => title.enter("Refund policy"));
  await act(async () => void box.querySelector("form")!.dispatchEvent(new MiniEvent("submit")));
  await act(async () => { for (let i = 0; i < 5; i++) await new Promise((r) => setTimeout(r, 0)); });

  expect(fetchMock).toHaveBeenCalledTimes(1);
  expect(box.querySelector('[role="alert"]')!.textContent).toContain(SENTENCE);
  expect(box.querySelector("input")!.value).toBe("Refund policy");
  expect(created).not.toHaveBeenCalled();
});
