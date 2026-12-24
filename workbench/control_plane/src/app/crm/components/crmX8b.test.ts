/**
 * CRM-X8b (task 4602): a member shapes the board. The member chooses the
 * fields of a card, folds a lane, and sees the won and the lost deals in one
 * lane. The browser keeps the choices.
 *
 * The runner has no DOM. So the rules are tested as pure functions, and the
 * board is rendered to markup. `BoardColumn` is wrapped, so a test can call
 * the drop handlers that a lane got.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

const columns = vi.hoisted(() => [] as Array<Record<string, any>>);
vi.mock("@/components/board/BoardColumn", async (original) => {
  const real = await original<typeof import("@/components/board/BoardColumn")>();
  const React = await import("react");
  return {
    ...real,
    BoardColumn: (props: Record<string, any>) => {
      columns.push(props);
      return React.createElement(real.BoardColumn as any, props);
    },
  };
});

import KanbanBoard, { CLOSED_LANE_TITLE } from "./KanbanBoard";
import { CardFieldList } from "./CardFieldsDialog";
import { planMove, type BoardLane } from "../lib/board";
import {
  BOARD_SHAPE_PREFIX,
  CARD_FIELDS,
  DEFAULT_SHAPE,
  MAX_CARD_CUSTOM,
  boardShapeKey,
  cardFacts,
  cardNextChip,
  customCardKey,
  readBoardShape,
  shownCardFields,
  shownLanes,
  splitClosed,
  toggleCardField,
  toggleId,
  writeBoardShape,
  type BoardShape,
} from "../lib/boardShape";
import type { FieldDef } from "../lib/fields";
import type { BoardShapeControl } from "../lib/useBoardShape";

function memStore(seed: Record<string, string> = {}) {
  const m = { ...seed };
  return {
    m,
    getItem: (k: string) => (k in m ? m[k] : null),
    setItem: (k: string, v: string) => void (m[k] = v),
  };
}

const def = (key: string, label: string, more: Partial<FieldDef> = {}): FieldDef => ({
  key,
  label,
  type: "text",
  options: null,
  position: 0,
  visible: true,
  source: "native",
  api_name: null,
  ...more,
});

const lane = (
  id: string,
  name: string,
  type: string,
  count: number,
  more: Record<string, unknown> = {},
): BoardLane =>
  ({
    status: { id, name, type, color: "gray", position: 0, probability: 50 },
    rows: Array.from({ length: Math.min(count, 2) }, (_, i) => ({
      id: `${id}-${i}`,
      name: `${name} deal ${i}`,
      organization_name: "Kite & Co.",
      status_id: id,
      amount: 1000,
      currency: "INR",
      owner_email: "asha@kite.co",
      expected_close_date: "2026-12-15",
      next_step: "Send the quote",
      next_activity: null,
      custom: { region: "South" },
    })),
    count,
    amount: 0,
    weighted: 0,
    currency: "INR",
    others: [],
    ...more,
  }) as unknown as BoardLane;

const LANES = [
  lane("q", "Qualification", "open", 2, { amount: 4000 }),
  lane("w", "Closed Won", "won", 3, {
    amount: 111111,
    others: [{ currency: "USD", amount: 222, weighted: 0 }],
  }),
  lane("h", "Parked", "on_hold", 1),
  lane("l", "Closed Lost", "lost", 1, { amount: 333333 }),
];

function control(shape: Partial<BoardShape> = {}, entity: "deals" | "leads" = "deals") {
  const changes: Array<Partial<BoardShape>> = [];
  const value: BoardShapeControl = {
    entity,
    shape: { ...DEFAULT_SHAPE, ...shape },
    change: (patch) => void changes.push(patch),
  };
  return { value, changes };
}

function draw(shape: BoardShapeControl | null, more: Record<string, unknown> = {}): string {
  columns.length = 0;
  return renderToStaticMarkup(
    createElement(KanbanBoard, {
      lanes: LANES,
      loading: false,
      onMove: () => {},
      onOpen: () => {},
      shape,
      ...more,
    }),
  );
}

beforeEach(() => {
  columns.length = 0;
});

describe("CRM-X8b the choices stay in this browser", () => {
  it("reads back what it wrote, for one member, organization and board", () => {
    const s = memStore();
    const shape = { cardFields: ["owner"], folded: ["q"], closedAtEnd: true, openClosed: ["w"], conversionStrip: false };
    writeBoardShape("a@x.io|org1", "deals", shape, s);
    expect(Object.keys(s.m)).toEqual([`${BOARD_SHAPE_PREFIX}deals:a@x.io|org1`]);
    expect(readBoardShape("a@x.io|org1", "deals", s)).toEqual(shape);
    expect(readBoardShape("a@x.io|org2", "deals", s)).toEqual(DEFAULT_SHAPE);
    expect(readBoardShape("b@x.io|org1", "deals", s)).toEqual(DEFAULT_SHAPE);
    expect(readBoardShape("a@x.io|org1", "leads", s)).toEqual(DEFAULT_SHAPE);
  });

  it("names no key, and keeps nothing, with no member scope", () => {
    const s = memStore();
    expect(boardShapeKey(null, "deals")).toBeNull();
    expect(boardShapeKey("nobar", "deals")).toBeNull();
    writeBoardShape(null, "deals", { ...DEFAULT_SHAPE, closedAtEnd: true }, s);
    expect(s.m).toEqual({});
  });

  it("reads a bad value as the default", () => {
    for (const raw of ["{", "null", "7", '"x"']) {
      const s = memStore({ [`${BOARD_SHAPE_PREFIX}deals:a@x.io|o`]: raw });
      expect(readBoardShape("a@x.io|o", "deals", s), raw).toEqual(DEFAULT_SHAPE);
    }
    const s = memStore({
      [`${BOARD_SHAPE_PREFIX}deals:a@x.io|o`]: '{"folded":[1,"q"],"closedAtEnd":"yes"}',
    });
    expect(readBoardShape("a@x.io|o", "deals", s)).toEqual({ ...DEFAULT_SHAPE, folded: ["q"] });
  });

  it("never throws when the store throws", () => {
    const bad = {
      getItem: () => {
        throw new Error("blocked");
      },
      setItem: () => {
        throw new Error("blocked");
      },
    };
    expect(readBoardShape("a@x.io|o", "deals", bad)).toEqual(DEFAULT_SHAPE);
    expect(() => writeBoardShape("a@x.io|o", "deals", DEFAULT_SHAPE, bad)).not.toThrow();
  });
});

describe("CRM-X8b the fields of a card", () => {
  it("starts with the card that the board drew before", () => {
    expect([...shownCardFields("deals", null)]).toEqual([
      "company",
      "next",
      "amount",
      "stage_age",
      "owner",
    ]);
    expect([...shownCardFields("leads", null)]).toEqual(["company", "next", "source", "owner"]);
  });

  it("adds and takes off one field, and keeps an empty choice empty", () => {
    expect(toggleCardField("deals", null, "owner")).not.toContain("owner");
    expect(toggleCardField("deals", null, "close_date")).toContain("close_date");
    expect(shownCardFields("deals", []).size).toBe(0);
    expect(toggleId(["a"], "a")).toEqual([]);
  });

  it("stops at the limit of custom fields, and a retired field takes no place", () => {
    const defs = Array.from({ length: 6 }, (_, i) => def(`f${i}`, `F${i}`));
    const full = defs.slice(0, MAX_CARD_CUSTOM).map((d) => customCardKey(d.key));
    expect(toggleCardField("deals", full, customCardKey("f5"), defs)).toEqual(full);
    expect(toggleCardField("deals", full, customCardKey("f0"), defs)).toHaveLength(
      MAX_CARD_CUSTOM - 1,
    );
    const retired = defs.map((d) => (d.key === "f0" ? { ...d, retired: true } : d));
    expect(toggleCardField("deals", full, customCardKey("f5"), retired)).toContain(
      customCardKey("f5"),
    );
  });

  it("never shows more than the limit of live custom fields, when a retired one returns", () => {
    const defs = Array.from({ length: 6 }, (_, i) => def(`f${i}`, `F${i}`));
    const keys = defs.map((d) => customCardKey(d.key));
    const stored = ["company", ...keys.slice(0, MAX_CARD_CUSTOM + 1)];
    const shown = [...shownCardFields("deals", stored, defs)];
    expect(shown.filter((k) => k.startsWith("custom:"))).toEqual(keys.slice(0, MAX_CARD_CUSTOM));
    // A retired field takes no place, so the fifth key stays when one is retired.
    const retired = defs.map((d) => (d.key === "f0" ? { ...d, retired: true } : d));
    expect(
      [...shownCardFields("deals", stored, retired)].filter((k) => k.startsWith("custom:")),
    ).toHaveLength(MAX_CARD_CUSTOM + 1);
  });

  it("writes a line only for a chosen field that has a value", () => {
    const row = {
      expected_close_date: null,
      next_step: "Call",
      email: "a@x.io",
      custom: { region: "South", blank: "", gone: "x" },
    };
    const defs = [
      def("region", "Region"),
      def("blank", "Blank"),
      def("gone", "Gone", { retired: true }),
    ];
    const fields = new Set([
      "close_date",
      "next_step",
      "email",
      ...["region", "blank", "gone"].map(customCardKey),
    ]);
    expect(cardFacts(row, fields, defs).map((f) => f.text)).toEqual([
      "Next step: Call",
      "a@x.io",
      "Region: South",
    ]);
    // The company line already holds the email of a lead with no company.
    expect(cardFacts(row, new Set(["email"]), defs, "a@x.io")).toEqual([]);
    expect(cardFacts(row, new Set(), defs)).toEqual([]);
  });

  it("keeps an overdue activity on a card that has the activity off", () => {
    const late = { key: "next", label: "Overdue 2d", title: "Late", tone: "danger" } as const;
    const later = { key: "next", label: "15 Dec", title: "Later", tone: "muted" } as const;
    expect(cardNextChip(late, new Set())).toBe(late);
    expect(cardNextChip(later, new Set())).toBeNull();
    expect(cardNextChip(later, new Set(["next"]))).toBe(later);
  });

  it("draws the chosen fields on the card and in its spoken name", () => {
    const { value } = control({ cardFields: ["close_date", customCardKey("region")] });
    const markup = draw(value, { fieldDefs: [def("region", "Region")] });
    expect(markup).toContain("Region: South");
    expect(markup).toContain('data-card-fact="close_date"');
    expect(markup).not.toContain("Kite &amp; Co.");
    expect(markup).not.toContain("No next step");
    expect(markup).not.toContain("₹1,000");
    expect(markup).not.toContain(">asha<");
    const names = [...markup.matchAll(/aria-label="(Qualification deal 0[^"]*)"/g)];
    expect(names[0][1]).toContain("Region: South");
    expect(names[0][1]).not.toContain("₹1,000");
  });

  it("draws the standard card with no choice", () => {
    const markup = draw(control().value, { fieldDefs: [def("region", "Region")] });
    expect(markup).toContain("Kite &amp; Co.");
    expect(markup).toContain("No next step");
    expect(markup).toContain("₹1,000");
    expect(markup).not.toContain("Region: South");
    expect(markup).not.toContain("data-card-fact");
  });

  it("lists each built-in field and each custom field in the dialog", () => {
    const markup = renderToStaticMarkup(
      createElement(CardFieldList, {
        control: control().value,
        defs: [def("region", "Region")],
      }),
    );
    for (const field of CARD_FIELDS.deals) expect(markup).toContain(`aria-label="${field.label}"`);
    expect(markup).toContain('aria-label="Region"');
    expect(markup).toContain("Use the standard fields");
  });
});

describe("CRM-X8b a folded lane", () => {
  it("draws a strip with the name and the count, and no card or money", () => {
    const markup = draw(control({ folded: ["q"] }).value);
    expect(markup).toContain('aria-label="Qualification, folded"');
    expect(markup).toContain('aria-label="Unfold Qualification"');
    expect(markup).not.toContain("Qualification deal 0");
    expect(markup).not.toContain("₹4K");
    expect(draw(control().value)).toContain("₹4K");
    // The other lanes keep their cards.
    expect(markup).toContain("Parked deal 0");
  });

  it("keeps the three drop handlers of a lane", () => {
    draw(control({ folded: ["q"] }).value);
    const folded = columns.find((c) => c.folded);
    expect(folded?.header.title).toBe("Qualification");
    for (const name of ["onDragOver", "onDragLeave", "onDrop"]) {
      expect(typeof folded?.[name], name).toBe("function");
    }
  });

  it("folds no lane, and offers no fold, with no shape", () => {
    const markup = draw(null);
    expect(markup).not.toContain("data-lane-fold");
    expect(markup).toContain("Qualification deal 0");
  });

  it("offers a fold on each lane of the Leads board too", () => {
    const markup = draw(control({}, "leads").value, { entity: "leads" });
    expect(markup).toContain('aria-label="Fold Qualification"');
  });
});

describe("CRM-X8b the won and lost lane", () => {
  it("splits the closed stages out, won first, and leaves on hold in place", () => {
    const shuffled = [LANES[3], LANES[0], LANES[1], LANES[2]];
    const { open, closed } = splitClosed(shuffled);
    expect(open.map((l) => l.status.id)).toEqual(["q", "h"]);
    expect(closed.map((l) => l.status.id)).toEqual(["w", "l"]);
  });

  it("keeps an empty won or lost stage as a place to drop, but not a retired one", () => {
    const lanes = [
      lane("q", "Q", "open", 0),
      lane("w", "W", "won", 0),
      lane("l", "L", "lost", 0),
      { ...lane("old", "Old", "lost", 0), status: { id: "old", type: "lost", hidden: true } },
    ] as BoardLane[];
    // No deal anywhere: the merge adds nothing, so the board keeps its hint.
    expect(shownLanes(lanes, false, true)).toEqual([]);
    const withDeal = [{ ...lanes[0], count: 1 }, ...lanes.slice(1)] as BoardLane[];
    expect(shownLanes(withDeal, false, true).map((l) => l.status.id)).toEqual(["q", "w", "l"]);
    expect(shownLanes(lanes, false, false)).toEqual([]);
    expect(shownLanes(lanes, true, false).map((l) => l.status.id)).toEqual(["q", "w", "l"]);
  });

  it("draws one lane, with the figures of each stage and no sum of two", () => {
    const markup = draw(control({ closedAtEnd: true }).value);
    expect(markup).toContain(`aria-label="${CLOSED_LANE_TITLE}"`);
    expect(markup).toContain('data-closed-stage="w"');
    expect(markup).toContain('data-closed-stage="l"');
    // 3 won and 1 lost: the head counts the deals.
    const head = columns.find((c) => c.header.title === CLOSED_LANE_TITLE);
    expect(head?.header.count).toBe(4);
    expect(head?.totals).toBeUndefined();
    // Each stage keeps its own figure, and the other currency stands apart.
    expect(markup).toMatch(/₹1\.11\sL total/);
    expect(markup).toMatch(/₹3\.33\sL total/);
    expect(markup).toContain("plus $222");
    expect(markup).not.toMatch(/₹4\.44\sL/);
    // A closed stage draws no card until the member asks.
    expect(markup).not.toContain("Closed Won deal 0");
    expect(markup).toContain('aria-label="Show the Closed Won deals"');
    expect(markup).not.toContain("showing 2");
    expect(columns.map((c) => c.header.title)).toEqual([
      "Qualification",
      "Parked",
      CLOSED_LANE_TITLE,
    ]);
  });

  it("shows the deals of an open stage, with the rest behind Show more", () => {
    const markup = draw(control({ closedAtEnd: true, openClosed: ["w"] }).value, {
      onMore: () => {},
    });
    expect(markup).toContain("Closed Won deal 0");
    expect(markup).not.toContain("Closed Lost deal 0");
    expect(markup).toContain("Show more (1 more)");
    expect(markup).toContain("showing 2");
    expect(markup).toContain('aria-label="Hide the Closed Won deals"');
  });

  it("keeps the saved order by default (D137), and with no shape", () => {
    for (const markup of [draw(control().value), draw(null)]) {
      expect(markup).not.toContain("data-closed-stage");
      expect(markup).toContain('aria-label="Closed Won"');
    }
    draw(control().value);
    expect(columns.map((c) => c.header.title)).toEqual([
      "Qualification",
      "Closed Won",
      "Parked",
      "Closed Lost",
    ]);
    expect(columns.some((c) => "data-quiet-lane" in c)).toBe(false);
  });

  it("draws the closed lane on the Leads board too, with the word lead", () => {
    const markup = draw(control({ closedAtEnd: true }, "leads").value, { entity: "leads" });
    expect(markup).toContain('data-closed-stage="w"');
    expect(markup).toContain('aria-label="Show the Closed Won leads"');
    expect(markup).not.toContain("deals</");
    const closed = columns.find((c) => c.header.title === CLOSED_LANE_TITLE);
    expect(closed?.["data-quiet-lane"]).toBe("");
  });

  it("draws the closed lane narrow and quiet, and no open lane that way", () => {
    draw(control({ closedAtEnd: true }).value);
    expect(columns.filter((c) => "data-quiet-lane" in c).map((c) => c.header.title)).toEqual([CLOSED_LANE_TITLE]);
  });
});

describe("CRM-X8b a drop on a lane or a closed stage", () => {
  const read = async (path: string) =>
    (await import("node:fs")).readFileSync(new URL(path, import.meta.url), "utf-8");

  it("plans no move for a drop into the lane the card came from", () => {
    expect(planMove({ id: "d1", status_id: "q" }, "q")).toBeNull();
    expect(planMove({ id: "d1", status_id: "q" }, "w")).toEqual({
      dealId: "d1",
      fromStatusId: "q",
      toStatusId: "w",
    });
  });

  it("gives each closed stage row the drop handlers, and sends the move through planMove", async () => {
    const board = await read("./KanbanBoard.tsx");
    // The row of the closed lane is a drop target, as a lane is.
    expect(board).toMatch(/data-closed-stage=\{status\.id\}[^]*?\{\.\.\.dropProps\(status\)\}/);
    // A read-only board moves nothing, and a same-lane drop is not a move.
    expect(board).toContain("if (!dragging || readOnly) return;");
    expect(board).toContain("const move = planMove(dragging, status.id);");
    expect(board).toContain("if (move) onMove(move, status);");
    expect(board).toMatch(/import \{[^}]*\bplanMove\b[^}]*\} from "\.\.\/lib\/board"/);
  });

  it("gives the Card fields dialog a way back to the Board options button", async () => {
    const bar = await read("./CrmViewBar.tsx");
    expect(bar).toContain("optionsButton.current = e.currentTarget;");
    expect(bar).toContain("returnFocusTo={optionsButton}");
    const dialog = await read("./CardFieldsDialog.tsx");
    expect(dialog).toContain("finalFocus={returnFocusTo}");
  });
});

describe("CRM-X8b the page and the toolbar are wired", () => {
  const read = async (path: string) =>
    (await import("node:fs")).readFileSync(new URL(path, import.meta.url), "utf-8");

  it("passes one shape to the toolbar and to the board", async () => {
    const page = await read("../page.tsx");
    expect(page).toMatch(/useBoardShape\(memberScope, view\.tab === "leads" \? "leads" : "deals"\)/);
    expect(page).toMatch(/shape=\{boardOn \? boardShape : null\}/);
    expect(page).toMatch(/shape=\{boardShape\}/);
    expect(page).toMatch(/groupsClosed\(boardShape\.shape\) && ctx\.mode !== "mirror"/);
  });

  it("offers the two choices in Board options, from the shared controls", async () => {
    const bar = await read("./CrmViewBar.tsx");
    expect(bar).toContain("Won and Lost at the end");
    expect(bar).toContain("Card fields");
    expect(bar).toContain("<CardFieldsDialog");
    const dialog = await read("./CardFieldsDialog.tsx");
    expect(dialog).toContain('from "@/components/ui/Checkbox"');
    expect(dialog).not.toMatch(/<input\b/);
  });
});
