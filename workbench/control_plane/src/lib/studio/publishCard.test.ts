// The browser reads the publish card of a card event with no trust (`plan` with `kind: "publish"`).
//
// Mutations, each one red here:
//   - keep the « » marks in `text` -> "loses its marks";
//   - draw a card with a group that it cannot read -> "a group that cannot be read";
//   - read the event as a plan card -> "is the publish card of the event, and no plan card".
import { readFileSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import { cardFromEvent } from "@/lib/confirmationQueue";
import { publishFromEvent, rowNote, rowSize } from "@/lib/studio/publishCard";

/** The payload that `test_studio_publish_card.py` builds with the real builder. */
const SHARED = JSON.parse(
  readFileSync(path.resolve(__dirname, "../../../../../tests/fixtures/studio_publish_card.json"), "utf8"),
) as { card: Record<string, unknown> };
const event = (plan: unknown) => ({
  title: "Publish version 3 of STL cost calculator?", detail: "This replaces version 2.", context: "Screens and code:\n- «x»",
  fenced: true, request_id: "r1", plan,
});

describe("publishFromEvent", () => {
  it("reads the payload of the server", () => {
    const card = publishFromEvent(SHARED.card)!;
    expect(card.app).toBe("STL cost calculator");
    expect([card.version, card.replaces]).toEqual([3, 2]);
    expect(card.groups.map((g) => g.id)).toEqual(["code", "pages", "data", "actions", "access", "libraries"]);
    expect(card.since.length).toBeGreaterThan(0);
    expect(card.effect).toMatch(/^This replaces version 2\./);
    // Each row of the server is a row here. None is dropped.
    const sent = (SHARED.card.groups as { rows: unknown[] }[]).map((g) => g.rows.length);
    expect(card.groups.map((g) => g.rows.length)).toEqual(sent);
  });

  it("is the publish card of the event, and no plan card", () => {
    const card = cardFromEvent(event(SHARED.card))!;
    expect(card.publish?.version).toBe(3);
    expect(card.plan).toBeUndefined();
  });

  it("loses its marks", () => {
    const card = publishFromEvent({ ...SHARED.card, app: "«Mine»", groups: [{ id: "a", title: "T", rows: [{ text: "«a» b" }] }] })!;
    expect(card.app).toBe("Mine");
    expect(card.groups[0].rows[0].text).toBe("a b");
  });

  it("a group that cannot be read gives the text card, so no change hides", () => {
    for (const groups of [undefined, "x", [{ id: "a" }], [{ id: "a", title: "T", rows: "x" }]]) {
      expect(publishFromEvent({ ...SHARED.card, groups }), String(groups)).toBeUndefined();
    }
    for (const bad of [{}, { kind: "publish" }, { ...SHARED.card, kind: "x" }, { ...SHARED.card, version: 0 }, { ...SHARED.card, app: "" }]) {
      expect(publishFromEvent(bad)).toBeUndefined();
    }
    const card = cardFromEvent(event({ ...SHARED.card, groups: null }))!;
    expect(card.publish).toBeUndefined();
    expect(card.plan).toBeUndefined();
    expect(card.context).toContain("Screens and code");
  });

  // Review of PR 4257: a row of "New access" must never hide. Mutation: cut or drop a row in `rowOf` -> red.
  it("shows every row whole, or it draws the text card", () => {
    const groups = (rows: unknown[]) => [{ id: "access", title: "New access", rows }];
    const rows = Array.from({ length: 900 }, (_, i) => ({ text: `${"s".repeat(210)} ${i}` }));
    const [g] = publishFromEvent({ ...SHARED.card, groups: groups(rows) })!.groups;
    expect(g.rows.map((r) => r.text)).toEqual(rows.map((r) => r.text));
    for (const bad of [{ text: "s".repeat(481) }, { text: "" }, { nope: 1 }, "x"]) {
      expect(publishFromEvent({ ...SHARED.card, groups: groups([{ text: "a" }, bad]) })).toBeUndefined();
    }
    expect(publishFromEvent({ ...SHARED.card, since: ["s".repeat(481)] })).toBeUndefined();
    expect(publishFromEvent({ ...SHARED.card, since: "x" })).toBeUndefined();
  });
});

it("shows a row of 220 emoji, the longest row that the server sends", () => {
  // An emoji is one character in Python and two units here. A refused row drops the whole card.
  const rows = [{ text: "\u{1F4E7}".repeat(220) }, { text: "Connects to Gmail" }];
  const card = publishFromEvent({ ...SHARED.card, groups: [{ id: "access", title: "New access", rows }] })!;
  expect(card.groups[0].rows.map((r) => r.text)).toEqual(rows.map((r) => r.text));
});

describe("a row of code", () => {
  const row = (kind: "screen" | "server" | "shared" | null, state: "new" | "changed" | "removed" | null, added = 0, removed = 0) =>
    ({ text: "x", kind, state, added, removed });
  it("says what it is", () => {
    expect(rowNote(row("screen", "changed"))).toBe("");
    expect(rowNote(row("screen", "new"))).toBe("new screen");
    expect(rowNote(row("server", "changed"))).toBe("runs on the server");
    expect(rowNote(row("shared", "removed"))).toBe("removed, shared code");
    expect(rowNote(row(null, null))).toBe("");
  });
  it("says how many lines changed", () => {
    expect(rowSize(row("screen", "changed", 40, 12))).toBe("40 lines added, 12 removed");
    expect(rowSize(row("screen", "new", 1))).toBe("1 line added");
    expect(rowSize(row("screen", "changed", 0, 3))).toBe("3 lines removed");
    expect(rowSize(row("screen", "removed", 0, 3))).toBe("");
    expect(rowSize(row("screen", "changed"))).toBe("changed");
    expect(rowSize(row(null, null, 5))).toBe("");
  });
});
