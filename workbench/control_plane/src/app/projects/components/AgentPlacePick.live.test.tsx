/**
 * FORGE-4c-2: the focus after a pick in the list of machines. The list closes, so
 * the button with the focus is gone, and a keyboard loses its place.
 * Mutation (it turned this file red): drop the focus in `PlaceList`.
 */
import { miniDocument } from "@/lib/testing/miniDom";

import { act, createElement, useState } from "react";
import { createRoot } from "react-dom/client";
import { expect, it } from "vitest";

import type { BlockPlace } from "../lib/agentBlock";
import { PlaceLine, PlaceList } from "./AgentPlacePick";

const place = (id: string, order: number): BlockPlace =>
  ({ id, name: id, detail: null, starts: "now", startsText: "Starts right away", order });

// The block of the task, and the Ask dialog of a card.
it.each(["data-agent-block", "data-quick-ask"])("gives the focus back to Change machine in %s", (host) => {
  const places = [place("one", 0), place("two", 1)];
  function Host() {
    const [picking, setPicking] = useState(false);
    const [id, setId] = useState("one");
    return createElement("div", { [host]: "" },
      createElement(PlaceLine, { place: places.find((p) => p.id === id)!, places, picking, onToggle: () => setPicking(!picking) }),
      picking ? createElement(PlaceList, { places, placeId: id, onPick: (next) => { setId(next); setPicking(false); } }) : null);
  }
  const box = miniDocument.createElement("div");
  miniDocument.body.appendChild(box);
  const root = createRoot(box as unknown as Element);
  act(() => root.render(createElement(Host)));
  const change = () => miniDocument.querySelectorAll("[data-agent-change-place]")[0];
  act(() => change().press());
  const row = miniDocument.querySelectorAll("button").find((b) => b.textContent.includes("two"))!;
  act(() => row.press());
  expect(miniDocument.querySelectorAll("[data-agent-places]")).toHaveLength(0);
  expect(box.textContent).toContain("two");
  expect(miniDocument.activeElement).toBe(change());
  act(() => root.unmount());
});
