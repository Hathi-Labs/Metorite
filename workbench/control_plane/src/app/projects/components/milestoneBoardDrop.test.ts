/**
 * A drag between milestone columns on the real Board (WS-39 EM-7). The order of
 * the cards is saved only after the server took the milestone.
 */
import { miniDocument, MiniElement } from "@/lib/testing/miniDom";

import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { describe, expect, it, vi } from "vitest";

import type { StatusRow, TaskRow } from "../lib/api";
import { EMPTY_FILTERS } from "../lib/grouping";
import { MilestoneViewProvider, type MilestoneView } from "./milestoneView";
import { TaskBoard } from "./TaskBoard";

const card = {
  id: "t1",
  project_id: "p1",
  root_project_id: "p1",
  status_id: "s1",
  title: "Paint",
  milestone: null,
} as unknown as TaskRow;

// The flash of a dropped card asks for `classList`, which miniDom does not hold.
Object.assign(MiniElement.prototype, { classList: { add() {}, remove() {} } });

type Props = Record<string, (event?: unknown) => void>;

/** The React props of each element that has the handler *name*. */
function handlers(node: MiniElement, name: string, out: Props[] = []): Props[] {
  const key = Object.keys(node).find((k) => k.startsWith("__reactProps$"));
  const props = key ? (node as unknown as Record<string, Props>)[key] : undefined;
  if (props?.[name]) out.push(props);
  for (const child of node.childNodes) {
    if (child instanceof MiniElement) handlers(child, name, out);
  }
  return out;
}

async function drag(taken: boolean) {
  const onDrop = vi.fn();
  const move = vi.fn(async () => taken);
  const view: MilestoneView = {
    on: true,
    heads: [{
      id: "m1", title: "Handover", due_at: null, state: null, closed: false, project_id: "p1",
    }] as never,
    ids: new Set(["m1"]),
    isMilestone: () => false,
    error: null,
    retry: () => {},
    open: () => {},
    move,
  };
  const box = miniDocument.createElement("div");
  miniDocument.body.appendChild(box);
  const root = createRoot(box as unknown as Element);
  const noop = () => {};
  await act(async () => {
    root.render(
      createElement(
        MilestoneViewProvider,
        { value: view },
        createElement(TaskBoard, {
          groups: [
            { key: "m1", label: "Handover", tasks: [] },
            { key: "__unset__", label: "No milestone", tasks: [card] },
          ],
          groupBy: "milestone",
          subtasks: "separate",
          filters: EMPTY_FILTERS,
          onClearFilters: noop,
          lanes: { subGroupBy: "none", collapsedLanes: [], showEmptyLanes: false },
          onToggleLane: noop,
          onShowEmptyLanes: noop,
          statuses: [{ id: "s1", name: "To do", category: "not_started" } as StatusRow],
          projectId: "p1",
          shownFields: [],
          onCreated: noop,
          onSelect: noop,
          onDrop,
        } as never),
      ),
    );
  });
  const lift = handlers(box, "onDragStart")[0];
  await act(async () => {
    lift.onDragStart({ dataTransfer: { setData: noop } });
  });
  const column = handlers(box, "onDragOver").filter((p) => p.onDrop)[0];
  await act(async () => {
    column.onDrop({ preventDefault: noop });
  });
  await act(async () => root.unmount());
  return { onDrop, move };
}

describe("the order of the cards after a drag between milestones", () => {
  it("is not saved when the server refuses the milestone", async () => {
    const { onDrop, move } = await drag(false);
    expect(move).toHaveBeenCalledWith(expect.anything(), "m1", null);
    expect(onDrop).not.toHaveBeenCalled();
  });

  it("is saved when the server takes it", async () => {
    const { onDrop } = await drag(true);
    expect(onDrop).toHaveBeenCalledTimes(1);
  });
});
