/**
 * Task 6484 (`project_management_app.md` §14.9, row HP-3a, A7) — a type, a tag
 * or a field of a root that the member cannot see. Each manager shows its
 * name, locks each edit control, and never calls it organization-wide.
 *
 * Vitest here runs in Node, so no effect runs. The mock gives the first two
 * states of a manager their loaded values: its rows, and `loading` false.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

const loaded = vi.hoisted(() => ({ queue: [] as unknown[] }));

vi.mock("react", async (original) => {
  const real = await original<typeof import("react")>();
  return {
    ...real,
    useState: (init: unknown) =>
      real.useState(loaded.queue.length > 0 ? loaded.queue.shift() : init),
  };
});

import { FieldManager } from "./FieldManager";
import { TagManager } from "./TagManager";
import { TypeManager } from "./TypeManager";

const HIDDEN = { id: "h", name: "Hidden row", project_id: null, owner_hidden: true };
const ORG = { id: "o", name: "Shared row", project_id: null, owner_hidden: false };
const OURS = { id: "m", name: "Our row", project_id: "p", owner_hidden: false };
const EXTRA = {
  color: "gray",
  icon: "Bug",
  field_key: "k",
  field_type: "text",
  options: [],
  position: 1,
  task_count: 2,
};

const MANAGERS = [
  { name: "types", Manager: TypeManager, controls: 4 },
  { name: "tags", Manager: TagManager, controls: 4 },
  { name: "fields", Manager: FieldManager, controls: 1 },
] as const;

function draw(Manager: (typeof MANAGERS)[number]["Manager"], rows: object[]): string {
  loaded.queue = [rows.map((r) => ({ ...EXTRA, ...r })), false];
  const noop = () => undefined;
  return renderToStaticMarkup(
    createElement(Manager as never, {
      projectId: "p",
      projectName: "P",
      onClose: noop,
      onChanged: noop,
      onTasksTouched: noop,
      inline: true,
    })
  );
}

/** The one `<li>` that draws `name`. */
function rowOf(html: string, name: string): string {
  const row = (html.match(/<li[\s\S]*?<\/li>/g) ?? []).find((li) => li.includes(name));
  if (!row) throw new Error(`no row draws ${name}`);
  return row;
}

const buttons = (row: string) => row.match(/<button[^>]*>/g) ?? [];
const off = (tag: string) => /\sdisabled(=|\s|>)/.test(tag);

describe.each(MANAGERS)("the $name manager", ({ Manager, controls }) => {
  beforeEach(() => {
    loaded.queue = [];
  });

  it("locks each control of a row of a hidden root, and shows its name", () => {
    const row = rowOf(draw(Manager, [HIDDEN, ORG, OURS]), "Hidden row");
    expect(buttons(row)).toHaveLength(controls);
    expect(buttons(row).filter((b) => !off(b))).toEqual([]);
    expect(row).toContain("Locked");
    expect(row).not.toMatch(/organization/i);
  });

  it("says why under the list, only when such a row is there", () => {
    const why = "It belongs to a space or project that you cannot open".slice(3);
    const note = (rows: object[]) =>
      draw(Manager, rows).replace(/<ul[\s\S]*<\/ul>/, "").includes(why);
    expect(note([HIDDEN, OURS])).toBe(true);
    expect(note([ORG, OURS])).toBe(false);
  });

  it("leaves an organization row and our own row as they were", () => {
    const html = draw(Manager, [HIDDEN, ORG, OURS, { ...OURS, id: "m2", name: "Second row" }]);
    expect(rowOf(html, "Shared row")).toContain("Organization");
    expect(rowOf(html, "Shared row")).not.toContain("Locked");
    expect(buttons(rowOf(html, "Our row")).filter(off)).toEqual([]);
  });
});

describe("the merge of a tag", () => {
  it("is off when the only other tag is locked", () => {
    const row = rowOf(draw(TagManager, [HIDDEN, OURS]), "Our row");
    const merge = buttons(row).find((b) => b.includes('aria-label="Merge Our row"'));
    expect(merge && off(merge)).toBe(true);
  });

  // Task 6656. The list of targets opens from a state, so the mock gives it:
  // `mergeSource` is the eighth `useState` of the manager.
  it("does not offer a locked tag as the target", () => {
    const rows = [HIDDEN, ORG, OURS, { ...OURS, id: "m2", name: "Second row" }]
      .map((r) => ({ ...EXTRA, ...r }));
    loaded.queue = [rows, false, null, null, "", null, "", rows[2]];
    const noop = () => undefined;
    const html = renderToStaticMarkup(
      createElement(TagManager as never, {
        projectId: "p", projectName: "P", onClose: noop, onChanged: noop,
        onTasksTouched: noop, inline: true,
      })
    );
    const list = html.slice(html.indexOf("into which tag?"), html.indexOf("Cancel"));
    expect(list).toContain("Second row");
    expect(list).toContain("Shared row");
    expect(list).not.toContain("Hidden row");
  });
});
