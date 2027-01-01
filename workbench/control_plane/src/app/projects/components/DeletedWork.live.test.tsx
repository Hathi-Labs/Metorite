/**
 * WS-39 LOG-7: the focus after "Show more" in the list of deleted work. It goes
 * to the button of the first older row, as in the History dialog.
 * Mutation: drop `ref={list}` or `ref={bar}` of `DeletedListView`.
 */
import { miniDocument } from "@/lib/testing/miniDom";

import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { expect, it } from "vitest";

import type { DeletedRow } from "../lib/deletedWork";
import { DeletedListView } from "./DeletedWork";

const row = (id: string): DeletedRow => ({
  kind: "task", id, name: `Task ${id}`, ref: null, project_name: null, deleted_at: "2026-12-30T09:05:00+00:00",
  deleted_by: null, on_behalf_of: null, channel: "app", deleted_with: null,
});
type View = Parameters<typeof DeletedListView>[0];

it("goes to the first older row, or back to the button after a failure", async () => {
  const box = miniDocument.createElement("div");
  miniDocument.body.appendChild(box);
  const root = createRoot(box as unknown as Element);
  const draw = (props: Partial<View>) =>
    act(async () =>
      root.render(createElement(DeletedListView, {
        rows: [row("a")], filtered: false, error: null, onRetry: () => {}, onOpen: () => {}, ...props,
      })),
    );
  const more = () => box.querySelectorAll("button").find((b) => /Show more|Try again/.test(b.textContent))!;

  await draw({ onMore: () => {} });
  act(() => more().press());
  await draw({ onMore: () => {}, loadingMore: true });
  miniDocument.activeElement.blur(); // a browser drops the focus of a disabled button
  await draw({ onMore: () => {}, moreFailed: true });
  expect(miniDocument.activeElement).toBe(more());

  await draw({ onMore: () => {}, loadingMore: true });
  await draw({ rows: [row("a"), row("b")] });
  expect(more()).toBeUndefined();
  expect(miniDocument.activeElement).toBe(box.querySelectorAll("li")[1].querySelectorAll("button")[0]);
  act(() => root.unmount());
});
