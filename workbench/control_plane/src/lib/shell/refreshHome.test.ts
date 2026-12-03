import { describe, expect, it } from "vitest";

import { REFRESH_TOP, countKind, summaryTiles, topGroups, withOverdueGroup } from "./refreshHome";

const card = (id: string, kind = "due_today") => ({ id, kind });

describe("withOverdueGroup", () => {
  it("puts every overdue card in one first group, in order", () => {
    const out = withOverdueGroup([
      { id: "now", label: "Now", cards: [card("a"), card("b", "overdue")] },
      { id: "needs_you", label: "Needs you", cards: [card("c", "overdue"), card("d")] },
    ]);
    expect(out.map((g) => g.id)).toEqual(["overdue", "now", "needs_you"]);
    expect(out[0].label).toBe("Overdue");
    expect(out[0].cards.map((c) => c.id)).toEqual(["b", "c"]);
    expect(out[1].cards.map((c) => c.id)).toEqual(["a"]);
    expect(out[2].cards.map((c) => c.id)).toEqual(["d"]);
  });

  it("drops a group that held only overdue cards", () => {
    const out = withOverdueGroup([{ id: "needs_you", label: "Needs you", cards: [card("a", "overdue")] }]);
    expect(out.map((g) => g.id)).toEqual(["overdue"]);
  });

  it("adds no group when nothing is overdue, and keeps Later whole", () => {
    const groups = [
      { id: "now", label: "Now", cards: [card("a")] },
      { id: "later", label: "Later", cards: [card("z", "overdue")] },
    ];
    const out = withOverdueGroup(groups);
    expect(out).toEqual(groups);
  });
});

describe("topGroups", () => {
  it("keeps the first five cards across the groups and counts the rest", () => {
    const groups = [
      { id: "overdue", label: "Overdue", cards: [card("a"), card("b"), card("c")] },
      { id: "now", label: "Now", cards: [card("d"), card("e"), card("f"), card("g")] },
      { id: "fyi", label: "FYI", cards: [card("h")] },
    ];
    const { groups: out, hidden } = topGroups(groups);
    expect(REFRESH_TOP).toBe(5);
    expect(out.map((g) => g.cards.map((c) => c.id))).toEqual([["a", "b", "c"], ["d", "e"]]);
    expect(hidden).toBe(3);
  });

  it("hides nothing when the list is short", () => {
    const groups = [{ id: "now", label: "Now", cards: [card("a")] }];
    expect(topGroups(groups)).toEqual({ groups, hidden: 0 });
  });
});

describe("summaryTiles", () => {
  const base = { needs: 7, overdue: 3, today: 2, approvals: 1, hasNeeds: true, hasToday: true, seesApprovals: false };

  it("gives Needs you, Today and Overdue to a member with no approvals", () => {
    const tiles = summaryTiles(base);
    expect(tiles.map((t) => [t.id, t.count])).toEqual([["needs", 7], ["today", 2], ["overdue", 3]]);
    expect(tiles[0].act.href).toBe("#my-day-list");
    expect(tiles[1].act.href).toBe("/calendar");
  });

  it("gives Approvals to a member who sees approvals", () => {
    const tiles = summaryTiles({ ...base, seesApprovals: true });
    expect(tiles.map((t) => t.id)).toEqual(["needs", "today", "approvals"]);
    expect(tiles[2].act.href).toBe("/approvals");
  });

  it("leaves out the tiles of a card the member does not hold", () => {
    expect(summaryTiles({ ...base, hasNeeds: false }).map((t) => t.id)).toEqual(["today"]);
    expect(summaryTiles({ ...base, hasToday: false }).map((t) => t.id)).toEqual(["needs", "overdue"]);
  });
});

describe("countKind", () => {
  it("counts one kind, and is null while the rows are out", () => {
    expect(countKind([card("a", "overdue"), card("b"), card("c", "overdue")], "overdue")).toBe(2);
    expect(countKind(undefined, "overdue")).toBeNull();
  });
});

describe("topGroups keeps the full count of a cut group", () => {
  it("a cut group says its total, and a whole group has none", () => {
    const g = (id: string, n: number) => ({ id, label: id, cards: Array.from({ length: n }, (_, i) => i) });
    const { groups } = topGroups([g("overdue", 20), g("today", 3)], 5);
    expect(groups).toHaveLength(1);
    expect(groups[0].cards).toHaveLength(5);
    expect(groups[0].total).toBe(20);
    expect(topGroups([g("a", 2)], 5).groups[0].total).toBeUndefined();
  });
});

describe("the empty state of each tile", () => {
  it("says what the card is for and gives one next act", () => {
    const tiles = summaryTiles({ needs: 0, overdue: 0, today: 0, approvals: 0, hasNeeds: true, hasToday: true, seesApprovals: true });
    expect(tiles.length).toBeGreaterThanOrEqual(3);
    for (const t of tiles) {
      expect(t.empty.line.length).toBeGreaterThan(10);
      expect(t.empty.act.label).not.toBe("");
      expect(t.empty.act.href).toMatch(/^\//);
    }
  });
});
