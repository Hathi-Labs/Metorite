/**
 * WS-39 LOG-1: the focus after "Show more" in the History dialog. The button is
 * disabled while a page loads, and it goes with the last page. A browser drops
 * the focus to the body then, so a keyboard loses its place.
 * Mutation (it turned this file red): drop the `focusLandmark` call.
 */
import { miniDocument } from "@/lib/testing/miniDom";

import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it } from "vitest";

import type { HistoryRow } from "../lib/projectHistory";
import { HistoryView } from "./ProjectHistory";

const row = (id: string): HistoryRow => ({
  id, at: "2026-11-03T10:00:00+00:00", by: { address: "priya@acme.test", name: "Priya Rao" },
  via: null, text: `Did ${id}`, changes: [],
});
type View = Parameters<typeof HistoryView>[0];

let root: ReturnType<typeof createRoot>;
let box: ReturnType<typeof miniDocument.createElement>;
const draw = (props: Partial<View>) =>
  act(async () => root.render(createElement(HistoryView, { rows: [], error: null, onRetry: () => {}, ...props })));
const more = () => box.querySelectorAll("button").find((b) => /Show more|Try again/.test(b.textContent))!;

beforeEach(async () => {
  box = miniDocument.createElement("div");
  miniDocument.body.appendChild(box);
  root = createRoot(box as unknown as Element);
  await draw({ rows: [row("r1")], onMore: () => {} });
  act(() => more().press());
  await draw({ rows: [row("r1")], onMore: () => {}, loadingMore: true });
});
afterEach(() => act(() => root.unmount()));

it("goes to the first older row when the last page takes the button away", async () => {
  await draw({ rows: [row("r1"), row("r2"), row("r3")] });
  expect(more()).toBeUndefined();
  expect(miniDocument.activeElement).toBe(box.querySelectorAll("li")[1]);
});

it("goes to the first older row when more pages follow", async () => {
  miniDocument.activeElement.blur(); // a browser drops the focus of a disabled button
  await draw({ rows: [row("r1"), row("r2")], onMore: () => {} });
  expect(miniDocument.activeElement).toBe(box.querySelectorAll("li")[1]);
});

it("goes back to the button when the page did not load", async () => {
  miniDocument.activeElement.blur();
  await draw({ rows: [row("r1")], onMore: () => {}, moreFailed: true });
  expect(miniDocument.activeElement).toBe(more());
});

it("stays where the reader moved it", async () => {
  const other = miniDocument.createElement("button");
  miniDocument.body.appendChild(other);
  other.focus();
  await draw({ rows: [row("r1"), row("r2")] });
  expect(miniDocument.activeElement).toBe(other);
  miniDocument.body.removeChild(other);
});
