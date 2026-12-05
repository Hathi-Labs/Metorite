/**
 * STU-C4b fence: the model of the Activity tab.
 *
 * Mutation 1: draw a key that is not in `changes` (fill a key from the fields). "draws only the
 *   keys that are in changes" turns red.
 * Mutation 2: drop the `next` cursor in `parseHistory` or `historySource`. "keeps paging on next"
 *   turns red.
 * Mutation 4 (STU-D22c-2): show every loaded item in `mergeFeed` (no frontier). "holds back an item
 *   after the frontier" turns red.
 * Mutation 5: let "Load more" read the stream with the LATEST last time. "Load more moves the stream
 *   that sets the frontier" turns red.
 * Mutation 6: word a breach as a change. "words a breach run with a sentence of its own" turns red.
 */
import { describe, expect, it } from "vitest";

import type { FieldSpec } from "./fieldCheck";
import {
  EMPTY_VALUE, MAX_NAME_CHARS, MAX_VALUE_CHARS, TRIGGER_WORDS, changeLines, historySource, itemTime, joinPages,
  joinRunPages, mergeFeed, parseHistory, parseRuns, runsSource, valueWords, whoWords,
} from "./historyFeed";

const FIELDS: FieldSpec[] = [
  { key: "title", type: "text", label: "Title" },
  { key: "status", type: "select", label: "Status", options: ["planned", "done"] },
  { key: "fee", type: "money", label: "Fee" },
  { key: "notes", type: "longText", label: "Notes" },
  { key: "salary", type: "money", label: "Salary" },
];

const row = (over: Record<string, unknown> = {}) => ({
  id: 1, op: "update", actor: "ann@acme.test", via_kind: null, via_id: null,
  changes: { title: { old: "A", new: "B" } }, at: "2026-11-15T10:05:00Z", ...over,
});

describe("parseHistory", () => {
  it("reads an empty history as no entry and no next", () => {
    expect(parseHistory({ history: [], next: null }, FIELDS)).toEqual({ entries: [], next: null });
  });
  it("fails on an answer with no history list", () => {
    expect(parseHistory({ records: [] }, FIELDS)).toBeNull();
    expect(parseHistory(null, FIELDS)).toBeNull();
  });
  it("reads one create as Created, with the address of the actor", () => {
    const page = parseHistory({ history: [row({ op: "create", changes: { title: { new: "A" } } })], next: null }, FIELDS)!;
    expect(page.entries).toHaveLength(1);
    expect(page.entries[0]).toMatchObject({ opWord: "Created", who: "ann@acme.test" });
    expect(page.entries[0].lines).toEqual([{ key: "title", label: "Title", old: null, next: "A" }]);
  });
  it("reads an update with old and new", () => {
    const [e] = parseHistory({ history: [row()], next: null }, FIELDS)!.entries;
    expect(e.opWord).toBe("Changed");
    expect(e.lines).toEqual([{ key: "title", label: "Title", old: "A", next: "B" }]);
  });
  it("accepts a boundary change with no old key: no from, no crash", () => {
    const [e] = parseHistory({ history: [row({ changes: { status: { new: "done" } } })], next: null }, FIELDS)!.entries;
    expect(e.lines).toEqual([{ key: "status", label: "Status", old: null, next: "done" }]);
  });
  it("keeps an old key whose value is null as empty, and not as no old key", () => {
    const [e] = parseHistory({ history: [row({ changes: { title: { old: null, new: "B" } } })], next: null }, FIELDS)!.entries;
    expect(e.lines[0].old).toBe(EMPTY_VALUE);
  });
  it("keeps paging on next: the cursor is the next of the answer", () => {
    expect(parseHistory({ history: [row({ id: 4 })], next: 4 }, FIELDS)!.next).toBe(4);
    expect(parseHistory({ history: [row({ id: 4 })], next: null }, FIELDS)!.next).toBeNull();
    expect(historySource("visit", "r1", null)).toEqual({ action: "object:visit.history", args: { id: "r1" } });
    expect(historySource("visit", "r1", 4)).toEqual({ action: "object:visit.history", args: { id: "r1", after: 4 } });
  });
  it("joins the pages in order, with the next of the last, and shows no id twice", () => {
    const a = parseHistory({ history: [row({ id: 1 }), row({ id: 2 })], next: 2 }, FIELDS)!;
    const b = parseHistory({ history: [row({ id: 2 }), row({ id: 3 })], next: null }, FIELDS)!;
    const all = joinPages(a, [b]);
    expect(all.entries.map((e) => e.id)).toEqual([1, 2, 3]);
    expect(all.next).toBeNull();
    expect(joinPages(a, []).next).toBe(2);
  });
  it("leaves out a row with no numeric id", () => {
    expect(parseHistory({ history: [{ op: "update", changes: {} }], next: null }, FIELDS)!.entries).toEqual([]);
  });
});

describe("the keys", () => {
  it("draws only the keys that are in changes (a field that C8 hides shows no line)", () => {
    // `salary` is a field of the object, and the door dropped its key from this change.
    const lines = changeLines({ title: { old: "A", new: "B" } }, FIELDS);
    expect(lines.map((l) => l.key)).toEqual(["title"]);
    const none = changeLines({}, FIELDS);
    expect(none).toEqual([]);
  });
  it("orders the lines by the fields of the object, then the keys with no field", () => {
    const lines = changeLines({ gone: { new: "x" }, fee: { new: { minor: 100, currency: "INR" } }, title: { new: "T" } }, FIELDS);
    expect(lines.map((l) => l.key)).toEqual(["title", "fee", "gone"]);
    expect(lines[2].label).toBe("gone");
  });
  it("takes a bare value as the new value", () => {
    expect(changeLines({ title: "B" }, FIELDS)).toEqual([{ key: "title", label: "Title", old: null, next: "B" }]);
  });
});

describe("the words of a value", () => {
  it("words money in minor units with its currency", () => {
    const words = valueWords(FIELDS[2], { minor: 125050, currency: "INR" });
    expect(words).toContain("1,250.50");
    expect(words).toMatch(/₹|INR/);
  });
  it("words a money change from old to new", () => {
    const [l] = changeLines({ fee: { old: { minor: 100, currency: "INR" }, new: { minor: 250, currency: "INR" } } }, FIELDS);
    expect(l.old).toContain("1.00");
    expect(l.next).toContain("2.50");
  });
  it("words a date and a select as the Table does", () => {
    expect(valueWords({ key: "d", type: "date" }, "2026-10-07")).toBe("7 Oct 2026");
    expect(valueWords(FIELDS[1], "done")).toBe("done");
  });
  it("cuts a long text value", () => {
    const words = valueWords(FIELDS[3], "x".repeat(MAX_VALUE_CHARS * 3));
    expect(words.length).toBe(MAX_VALUE_CHARS);
    expect(words.endsWith("…")).toBe(true);
  });
  it("shows an empty value as the word empty", () => {
    expect(valueWords(FIELDS[0], null)).toBe(EMPTY_VALUE);
    expect(valueWords(FIELDS[0], "")).toBe(EMPTY_VALUE);
  });
  it("never shows raw JSON", () => {
    for (const v of [{ a: 1 }, [{ b: 2 }], { minor: "x" }]) {
      expect(valueWords(undefined, v)).not.toMatch(/[{}[\]"]/);
    }
    expect(valueWords(FIELDS[2], { nope: true })).toBe("a value");
  });
});

describe("the writer", () => {
  it("shows the address, else the via, else Someone", () => {
    expect(whoWords("ann@acme.test", "agent")).toBe("ann@acme.test, through an agent");
    expect(whoWords("ann@acme.test", "workflow_run")).toBe("ann@acme.test, through a workflow run");
    expect(whoWords("ann@acme.test", null)).toBe("ann@acme.test");
    expect(whoWords("ann@acme.test", "toString")).toBe("ann@acme.test");
    expect(whoWords(null, "workflow_run")).toBe("a workflow run");
    expect(whoWords(null, "agent")).toBe("an agent");
    expect(whoWords(null, null)).toBe("Someone");
    expect(whoWords("", "bogus")).toBe("Someone");
  });
});

const run = (over: Record<string, unknown> = {}) => ({
  id: "r-1", workflow_name: "Notify the owner", status: "succeeded", trigger: "updated",
  started_at: "2026-11-15T10:06:00Z", finished_at: "2026-11-15T10:06:02Z", ...over,
});

describe("parseRuns (STU-D22c-2)", () => {
  it("reads an empty answer as no entry and no next, and fails on no runs list", () => {
    expect(parseRuns({ runs: [], next: null })).toEqual({ entries: [], next: null });
    expect(parseRuns({ history: [] })).toBeNull();
    expect(parseRuns(null)).toBeNull();
  });
  it("words a run of a change: Workflow <name> ran when the record changed", () => {
    const [e] = parseRuns({ runs: [run()], next: null })!.entries;
    expect(e.sentence).toBe("Workflow “Notify the owner” ran when the record changed");
    expect(e).toMatchObject({ state: "ok", stateWord: "Done", at: "2026-11-15T10:06:00Z", trigger: "updated" });
  });
  it("words a breach run with a sentence of its own, and never as a change", () => {
    const [e] = parseRuns({ runs: [run({ trigger: "breach" })], next: null })!.entries;
    expect(e.sentence).toBe("Workflow “Notify the owner” ran when a due time of the record passed");
    expect(e.sentence).not.toContain("changed");
  });
  it("words each trigger of the door, and an unknown trigger as other", () => {
    for (const t of ["created", "updated", "deleted", "breach", "other"]) {
      expect(parseRuns({ runs: [run({ trigger: t })], next: null })!.entries[0].sentence).toContain(TRIGGER_WORDS[t]);
    }
    const [odd] = parseRuns({ runs: [run({ trigger: "toString" })], next: null })!.entries;
    expect(odd.trigger).toBe("other");
    expect(odd.sentence).toBe("Workflow “Notify the owner” ran for this record");
  });
  it("shows Running for a run with no finish, and maps each status through the flow states", () => {
    const [live] = parseRuns({ runs: [run({ status: "running", finished_at: null })], next: null })!.entries;
    expect(live).toMatchObject({ state: "running", stateWord: "Running" });
    const words = ["queued", "failed", "paused", "cancelled"].map(
      (status) => parseRuns({ runs: [run({ status })], next: null })!.entries[0].stateWord);
    expect(words).toEqual(["Queued", "Failed", "Waiting", "Skipped"]);
  });
  it("cuts a long name and words a run with no name", () => {
    const [long] = parseRuns({ runs: [run({ workflow_name: "w".repeat(300) })], next: null })!.entries;
    expect(long.sentence.length).toBeLessThan(MAX_NAME_CHARS + 60);
    expect(long.sentence).toContain("…");
    const [none] = parseRuns({ runs: [run({ workflow_name: null })], next: null })!.entries;
    expect(none.sentence).toBe("A workflow ran when the record changed");
  });
  it("keeps paging on next, a run id, and leaves out a row with no id", () => {
    expect(parseRuns({ runs: [run()], next: "r-1" })!.next).toBe("r-1");
    expect(parseRuns({ runs: [{ status: "running" }], next: 4 })).toEqual({ entries: [], next: null });
    expect(runsSource("visit", "x", null)).toEqual({ action: "object:visit.runs", args: { id: "x" } });
    expect(runsSource("visit", "x", "r-1")).toEqual({ action: "object:visit.runs", args: { id: "x", after: "r-1" } });
  });
  it("joins the run pages with no id twice", () => {
    const a = parseRuns({ runs: [run({ id: "a" }), run({ id: "b" })], next: "b" })!;
    const b = parseRuns({ runs: [run({ id: "b" }), run({ id: "c" })], next: null })!;
    expect(joinRunPages(a, [b]).entries.map((e) => e.id)).toEqual(["a", "b", "c"]);
    expect(joinRunPages(a, [b]).next).toBeNull();
  });
});

describe("mergeFeed: the two streams and the frontier (STU-D22c-2)", () => {
  const changes = (ids: Array<[number, string]>, next: number | null) =>
    parseHistory({ history: ids.map(([id, at]) => row({ id, at })), next }, FIELDS)!;
  const runs = (ids: Array<[string, string]>, next: string | null) =>
    parseRuns({ runs: ids.map(([id, at]) => run({ id, started_at: at })), next })!;

  it("merges two finished streams in time order", () => {
    const feed = mergeFeed(
      changes([[1, "2026-11-15T10:00:00Z"], [2, "2026-11-15T12:00:00Z"]], null),
      runs([["a", "2026-11-15T11:00:00Z"]], null));
    expect(feed.items.map((i) => i.key)).toEqual(["change:1", "run:a", "change:2"]);
    expect(feed.more).toBeNull();
    expect(feed.waiting).toBe(0);
  });
  it("puts a change before the run that it started at the same time", () => {
    const feed = mergeFeed(changes([[1, "2026-11-15T10:00:00Z"]], null), runs([["a", "2026-11-15T10:00:00Z"]], null));
    expect(feed.items.map((i) => i.key)).toEqual(["change:1", "run:a"]);
  });
  it("holds back an item after the frontier, and Load more moves the stream that sets the frontier", () => {
    // The changes have a next page that ends at 11:00. A run at 12:00 waits, because an unread change can be before it.
    const feed = mergeFeed(
      changes([[1, "2026-11-15T10:00:00Z"], [2, "2026-11-15T11:00:00Z"]], 2),
      runs([["a", "2026-11-15T10:30:00Z"], ["b", "2026-11-15T12:00:00Z"]], null));
    expect(feed.items.map((i) => i.key)).toEqual(["change:1", "run:a", "change:2"]);
    expect(feed.waiting).toBe(1);
    expect(feed.more).toBe("changes");
  });
  it("Load more moves the stream that sets the frontier when both have a next", () => {
    const feed = mergeFeed(
      changes([[1, "2026-11-15T10:00:00Z"], [2, "2026-11-15T13:00:00Z"]], 2),
      runs([["a", "2026-11-15T11:00:00Z"]], "a"));
    expect(feed.more).toBe("runs");
    expect(feed.items.map((i) => i.key)).toEqual(["change:1", "run:a"]);
    expect(feed.waiting).toBe(1);
  });
  it("reads one stream alone when the app declares only one, or the other failed", () => {
    expect(mergeFeed(changes([[1, "2026-11-15T10:00:00Z"]], 1), null)).toMatchObject({ more: "changes", waiting: 0 });
    const onlyRuns = mergeFeed(null, runs([["a", "2026-11-15T10:00:00Z"]], null));
    expect(onlyRuns.items.map((i) => i.key)).toEqual(["run:a"]);
    expect(mergeFeed(null, null)).toEqual({ items: [], more: null, waiting: 0 });
  });
  it("holds back every item while an open stream has no item yet", () => {
    const feed = mergeFeed(changes([], 5), runs([["a", "2026-11-15T10:00:00Z"]], null));
    expect(feed.items).toEqual([]);
    expect(feed).toMatchObject({ more: "changes", waiting: 1 });
  });
  it("sorts a run with no start time last, as the door does", () => {
    expect(itemTime("")).toBe(Number.POSITIVE_INFINITY);
    expect(itemTime("not a time")).toBe(Number.POSITIVE_INFINITY);
    const feed = mergeFeed(changes([[1, "2026-11-15T10:00:00Z"]], null), runs([["a", ""]], null));
    expect(feed.items.map((i) => i.key)).toEqual(["change:1", "run:a"]);
  });
});
