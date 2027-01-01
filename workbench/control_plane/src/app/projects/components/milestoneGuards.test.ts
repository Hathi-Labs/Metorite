/**
 * WS-39 EM-7: three rules of the Board that no other test draws.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { join } from "node:path";

import type { StatusRow, TaskRow } from "../lib/api";
import { EMPTY_FILTERS } from "../lib/grouping";
import { HIDDEN_MILESTONE, drawsAsRow } from "../lib/milestoneGroups";
import { MilestoneGroupTitle } from "./MilestoneHeading";
import { MilestoneViewProvider, type MilestoneView } from "./milestoneView";
import { TableView } from "./TableView";
import { TaskBoard } from "./TaskBoard";
import { TaskList } from "./TaskList";
import { TimelineView } from "./TimelineView";

const STATUS = {
  id: "s1",
  project_id: "p1",
  name: "To do",
  color: "#888888",
  position: 1,
  category: "todo",
  is_default: true,
} as StatusRow;

const card = {
  id: "t1",
  project_id: "p1",
  root_project_id: "p1",
  status_id: "s1",
  title: "Paint",
  milestone: { hidden: true, direct: true },
} as unknown as TaskRow;

const view: MilestoneView = {
  on: true,
  heads: [],
  ids: new Set(),
  isMilestone: () => false,
  error: null,
  retry: () => {},
  open: () => {},
  move: async () => true,
};

function board(groupBy: "status" | "milestone", key: string, lanes: "none" | "milestone", more = false) {
  const noop = () => {};
  return renderToStaticMarkup(
    createElement(
      MilestoneViewProvider,
      { value: { ...view, more } },
      createElement(TaskBoard, {
        groups: [{ key, label: "Group", tasks: [card] }],
        groupBy,
        subtasks: "separate",
        filters: EMPTY_FILTERS,
        onClearFilters: noop,
        lanes: { subGroupBy: lanes, collapsedLanes: [], showEmptyLanes: false },
        onToggleLane: noop,
        onShowEmptyLanes: noop,
        statuses: [STATUS],
        projectId: "p1",
        shownFields: [],
        onCreated: noop,
        onSelect: noop,
        onDrop: noop,
      }),
    ),
  );
}

/** The quick add of a column or a cell, by the words of its button. */
const adds = (html: string) => html.match(/Add to [^"<]+/g) ?? [];

describe("no quick add under a milestone that the reader cannot see", () => {
  it("offers one in a normal column", () => {
    expect(adds(board("status", "s1", "none")).length).toBeGreaterThan(0);
  });

  it("offers none in its column", () => {
    expect(adds(board("milestone", HIDDEN_MILESTONE, "none"))).toEqual([]);
  });

  it("offers none in its lane, and one in the lane of no milestone", () => {
    const found = adds(board("status", "s1", "milestone"));
    expect(found).toContain("Add to Group · No milestone");
    expect(found.filter((label) => label.includes("cannot see"))).toEqual([]);
  });
});

describe("the Board draws no card for a milestone", () => {
  const isMilestone = (t: string) => t === "m";

  it("keeps it out of the Board only", () => {
    expect(drawsAsRow("m", "board", isMilestone)).toBe(false);
    expect(drawsAsRow("t", "board", isMilestone)).toBe(true);
    expect(drawsAsRow("m", "list", isMilestone)).toBe(true);
  });

  it("is the rule that the page applies to its rows", () => {
    expect(readFileSync(join(__dirname, "..", "page.tsx"), "utf8")).toContain(
      "drawsAsRow(t, mode, milestoneRead.isMilestone)",
    );
  });
});

describe("a group count while more tasks can load", () => {
  const draw = (more: boolean, nameOnly = false) =>
    renderToStaticMarkup(
      createElement(
        MilestoneViewProvider,
        { value: { ...view, more } },
        createElement(MilestoneGroupTitle, {
          head: {
            id: "m", title: "Handover", due_at: null, state: { code: "at_risk", word: "At risk" }, closed: false, project_id: "p1",
          } as never,
          count: 80,
          nameOnly,
          onOpen: () => {},
        }),
      ),
    );

  it("says that the number is short", () => {
    expect(draw(true)).toContain("80 loaded in Handover. More tasks can load.");
    expect(draw(true)).toContain("80+");
  });

  it("is a plain count when every task is loaded", () => {
    expect(draw(false)).not.toContain("80+");
    expect(draw(false)).toContain("80 tasks in Handover");
  });

  it("gives all the room to the name in a narrow column", () => {
    expect(draw(false, true)).toContain("Handover");
    expect(draw(false, true)).not.toContain("80 tasks");
    expect(draw(false, true)).toContain('<span class="sr-only">At risk</span>');
  });
});

describe("the count of a milestone column while more tasks can load", () => {
  it("is short, and says so with a plus", () => {
    expect(board("milestone", "m", "none", true)).toContain(">1+<");
    expect(board("milestone", "m", "none")).not.toContain(">1+<");
    expect(board("status", "s1", "none", true)).not.toContain(">1+<");
  });
});

// The timeline draws its own read, with its own cap. The page's "more" is about
// other rows.
describe("the count of a milestone band in the timeline", () => {
  const head = {
    id: "m", title: "Handover", due_at: null, state: null, closed: false, project_id: "p1",
  };
  const draw = (pageMore: boolean, truncated: boolean) =>
    renderToStaticMarkup(
      createElement(
        MilestoneViewProvider,
        { value: { ...view, heads: [head] as never, ids: new Set(["m"]), more: pageMore } },
        createElement(TimelineView, {
          tasks: [card],
          links: [],
          undated: 0,
          truncated,
          today: "2026-08-15",
          shownFields: [],
          onSelect: () => {},
          onMove: () => {},
          onLink: () => {},
          onRefuse: () => {},
          groupBy: "milestone",
          groups: [{ key: "m", label: "Handover", tasks: [card] }],
        } as never),
      ),
    );

  it("has no + when the timeline read is whole, also if the list has more", () => {
    expect(draw(true, false)).toContain("1 task in Handover");
    expect(draw(true, false)).not.toContain("1+");
  });

  it("says that the number is short when the timeline read is cut", () => {
    expect(draw(false, true)).toContain("1 loaded in Handover. More tasks can load.");
    expect(draw(false, true)).toContain("1+");
  });
});

describe("a number that can be short, on the phone Board and in a lane", () => {
  const many = { ...card, id: "t2", milestone: null } as unknown as TaskRow;
  const render = (over: Record<string, unknown>, more: boolean) => {
    const noop = () => {};
    return renderToStaticMarkup(
      createElement(
        MilestoneViewProvider,
        { value: { ...view, more } },
        createElement(TaskBoard, {
          groups: [{ key: "m", label: "Group", tasks: [many] }],
          groupBy: "milestone",
          subtasks: "separate",
          filters: EMPTY_FILTERS,
          onClearFilters: noop,
          lanes: { subGroupBy: "none", collapsedLanes: [], showEmptyLanes: false },
          onToggleLane: noop,
          onShowEmptyLanes: noop,
          statuses: [STATUS],
          projectId: "p1",
          shownFields: [],
          onCreated: noop,
          onSelect: noop,
          onDrop: noop,
          ...over,
        } as never),
      ),
    );
  };
  // The strip only: the column below it has its own count.
  const tabs = (html: string) =>
    html.slice(
      html.indexOf("data-status-tabs-board"),
      html.indexOf('class="p-3', html.indexOf("data-status-tabs-board")),
    );

  it("puts + on a phone tab while more can load", () => {
    expect(tabs(render({ phone: true }, true))).toContain(">1+</span>");
    expect(tabs(render({ phone: true }, false))).toContain(">1</span>");
  });

  it("says loaded, not a whole count, in the column header", () => {
    expect(render({}, true)).toContain('title="1 loaded in Group. More tasks can load."');
    expect(render({}, false)).not.toContain("loaded in Group");
  });

  it("does not say that an empty column has none while more can load", () => {
    const empty = { groups: [{ key: "m", label: "Group", tasks: [] }] };
    expect(render(empty, true)).toContain('title="0 loaded in Group. More tasks can load."');
    expect(render(empty, true)).not.toContain(">0+<");
  });

  it("does not call an empty phone column empty while more can load", () => {
    const empty = { phone: true, groups: [{ key: "m", label: "Group", tasks: [] }] };
    expect(render(empty, true)).not.toContain("Nothing here");
    expect(render(empty, true)).toContain("More tasks can load");
    expect(render(empty, false)).toContain("Nothing here");
  });

  it("puts + on the lane with no milestone", () => {
    const lanes = {
      groupBy: "status",
      groups: [{ key: "s1", label: "To do", tasks: [many] }],
      lanes: { subGroupBy: "milestone", collapsedLanes: [], showEmptyLanes: false },
    };
    expect(render(lanes, true)).toMatch(/>1(<!-- -->)?\+<\/span>/);
    expect(render(lanes, false)).not.toMatch(/>1(<!-- -->)?\+<\/span>/);
  });
});

describe("a milestone with no loaded row", () => {
  const head = (code: string) => ({
    id: "m", title: "Handover", due_at: null, closed: false, project_id: "p1",
    state: { code, word: code === "no_tasks" ? "No tasks yet" : "On track", line: null },
  });
  const draw = (code: string) =>
    renderToStaticMarkup(
      createElement(
        MilestoneViewProvider,
        { value: { ...view, more: true } },
        createElement(MilestoneGroupTitle, {
          head: head(code) as never,
          count: 0,
          onOpen: () => {},
        }),
      ),
    );

  it("never says 0+", () => {
    expect(draw("no_tasks")).not.toContain("0+");
    expect(draw("no_tasks")).toContain("0 tasks in Handover");
  });

  it("does not say that there are none when the server did not", () => {
    expect(draw("on_track")).not.toContain("0 tasks in Handover");
    expect(draw("on_track")).toContain("0 loaded in Handover. More tasks can load.");
  });
});

// The number says "N+", so its tooltip must not say "N tasks in X".
describe("the tooltip of a short group count in List and Table", () => {
  const rows = [{ ...card, id: "t9", milestone: null }] as unknown as TaskRow[];
  const noop = () => {};
  const shared = {
    groups: [{ key: "__unset__", label: "No milestone", tasks: rows }],
    groupBy: "milestone",
    subtasks: "separate",
    statuses: [STATUS],
    projectId: "p1",
    shownFields: [],
    onCreated: noop,
    onSelect: noop,
    filters: EMPTY_FILTERS,
    onClearFilters: noop,
    fields: [],
    sort: null,
    onSort: noop,
    onSaved: noop,
  };
  const draw = (component: unknown, more: boolean, over: object = {}) =>
    renderToStaticMarkup(
      createElement(
        MilestoneViewProvider,
        { value: { ...view, more } },
        createElement(component as never, { ...shared, ...over } as never),
      ),
    );

  for (const [name, component, over] of [
    ["List", TaskList, {}],
    ["List on a phone", TaskList, { phone: true }],
    ["Table", TableView, {}],
  ] as const) {
    it(`says loaded in ${name}`, () => {
      expect(draw(component, true, over)).toContain('title="1 loaded, more tasks can load"');
      expect(draw(component, true, over)).not.toContain("1 task in No milestone");
      expect(draw(component, false, over)).toContain('title="1 task in No milestone"');
    });
  }
});
