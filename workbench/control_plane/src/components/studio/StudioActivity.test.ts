/**
 * STU-C4b fence: the Activity tab draws the model, reads through the door only, and builds no control.
 *
 * Mutation 3: read the record directly (a `fetch`, or the change table) instead of the door op.
 *   "reads through the door op only" turns red.
 * Mutation 2: drop the `next` cursor of Load more. "sends the cursor" turns red.
 * Mutation 4 (STU-D22c-2): draw the run line with a link. "draws a run line" turns red.
 * Mutation 5: drop the Load more of the stream that sets the frontier. "shows Load more" turns red.
 * Mutation 6: say "No changes or runs yet" when one read failed. "says which read failed" turns red.
 * Mutation 7 (STU-D22b-2): draw the body of a comment as HTML. "draws a comment as plain text" turns red.
 * Mutation 8: send `author` or `at` in a post. "sends only on and body" turns red.
 * Mutation 9: show the post box with no declared create. "hides the post box" turns red.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it } from "vitest";

import StudioActivity, {
  ActivityEntry, NoteComposer, NoteLine, POSTED, POST_FAILED, RunLine, activityNoun, moreSource, parseMore, partAlerts,
  partFailedWords, postNote, postOutcome, runPost,
} from "@/components/studio/StudioActivity";
import { WAITING_SENTENCE } from "@/lib/studio/doorWords";
import { clearAll, put } from "@/lib/dataCache";
import { type StudioDataDoor, sourceKey, withMeta } from "@/lib/studio/dataDoor";
import {
  POSTED_AUTHOR, feedLines, historySource, mergeFeed, notesSource, parseHistory, parseNotes, parseRuns, pendingToShow, postedNote, runsSource,
} from "@/lib/studio/historyFeed";
import type { ActivityReads } from "@/lib/studio/recordPageModel";
import type { ObjectRow } from "@/lib/studio/realDoor";

const read = (p: string) => readFileSync(resolve(__dirname, p), "utf-8").replace(/\r\n/g, "\n");
const src = read("./StudioActivity.tsx");
const record = read("./StudioRecord.tsx");

const OBJECT: ObjectRow = {
  id: "o1", name: "visit", label: "Visit", rules: [],
  fields: [{ key: "title", type: "text", label: "Title", required: false, many: false, options: null, to: null, hot: false }],
};
const door: StudioDataDoor = { scope: "p:live", read: async () => [], run: async () => ({ ok: true }) };
const BOTH: ActivityReads = { history: true, runs: true };
const draw = (reads: ActivityReads = BOTH) =>
  renderToStaticMarkup(createElement(StudioActivity, { object: OBJECT, recordId: "r1", door, reads }));
/** Put the first page of a stream in the read cache, so the first render draws it. */
const seed = (stream: "history" | "runs", answer: unknown) => {
  const source = stream === "history" ? historySource("visit", "r1", null) : runsSource("visit", "r1", null);
  put(sourceKey(door, source), [answer]);
};
/** Put the first page of the comments in the read cache: the rows of a list, with their total. */
const seedNotes = (rows: Record<string, unknown>[], total = rows.length) =>
  put(sourceKey(door, notesSource("comment", "r1", 0)), withMeta(rows, { total }));
const NOTES: ActivityReads = { history: true, runs: true, notes: { object: "comment", create: true } };
const NOTE_ROW = { id: "n1", on: { id: "R1" }, body: "<b>Hi</b>\nsecond line", author: "bo@acme.test", at: "2026-11-15T10:00:10Z" };
const CHANGE = { id: 1, op: "update", actor: "ann@acme.test", via_kind: null, via_id: null, changes: { title: { old: "A", new: "B" } }, at: "2026-11-15T10:00:00Z" };
const RUN = { id: "run-1", workflow_name: "Notify", status: "running", trigger: "updated", started_at: "2026-11-15T10:00:05Z", finished_at: null };

beforeEach(() => clearAll());

describe("StudioActivity", () => {
  it("reads through the door op only, never the record or the change table", () => {
    expect(src).toContain("door.read(");
    expect(src).toContain("historySource(");
    expect(src).toContain("runsSource(");
    expect(src).toContain("notesSource(");
    expect(src).not.toMatch(/fetch\(|XMLHttpRequest|studio_record_changes|workflow_runs|\.get"|\.list"/);
    // The one write is the post of a comment, through the declared create of the notes object.
    expect(src.match(/door\.run\(/g)).toHaveLength(1);
    expect(src).toContain("door.run(`object:${notes}.create`, noteCreateArgs(recordId, body))");
  });
  it("sends the cursor of the stream that sets the frontier when it loads more", () => {
    const changes = parseHistory({ history: [CHANGE], next: 7 }, [])!;
    const runs = parseRuns({ runs: [RUN], next: "run-1" })!;
    const notes = parseNotes([NOTE_ROW], "r1", 20, 60)!;
    const c = { object: "visit", recordId: "r1", notesObject: "comment", changes, runs, notes };
    expect(moreSource("changes", c)).toEqual(historySource("visit", "r1", 7));
    expect(moreSource("runs", c)).toEqual(runsSource("visit", "r1", "run-1"));
    // The comments page by offset: the next page starts at notes.next (21), never at 0.
    expect(notes.next).toBe(21);
    expect(moreSource("notes", c)).toEqual(notesSource("comment", "r1", 21));
    expect(moreSource("notes", c)?.args?.offset).toBe(21);
    expect(moreSource("notes", { ...c, notes: { ...notes, next: null } })).toBeNull();
    expect(src).toContain("const stream = feed.more;");
    expect(src).toContain("moreSource(stream, { object: object.name, recordId, notesObject, changes, runs, notes })");
    expect(src).toContain("feed.more !== null");
  });
  it("draws the loading state first, with no control", () => {
    const html = draw();
    expect(html).toContain('aria-label="Loading changes or runs"');
    expect(html).not.toContain("Load more");
  });
  it("says that the app declares no history and no runs when it declares neither", () => {
    expect(draw({ history: false, runs: false })).toContain("does not declare the history or the runs of Visit");
  });
  it("draws a run line: the sentence, the Running chip, the start time, and no link", () => {
    const [r] = parseRuns({ runs: [RUN], next: null })!.entries;
    const html = renderToStaticMarkup(createElement(RunLine, { run: r }));
    expect(html).toContain("Workflow “Notify” ran when the record changed");
    expect(html).toContain('data-flow-chip="running"');
    expect(html).toContain("Running");
    expect(html).toContain('<time dateTime="2026-11-15T10:00:05Z"');
    expect(html).not.toMatch(/<a[\s>]|href=/);
  });
  it("merges the changes and the runs in time order, with one list", () => {
    seed("history", { history: [CHANGE], next: null });
    seed("runs", { runs: [RUN], next: null });
    const html = draw();
    expect(html.indexOf('data-change="1"')).toBeGreaterThan(-1);
    expect(html.indexOf('data-change="1"')).toBeLessThan(html.indexOf('data-run="run-1"'));
    expect(html).toContain("Oldest first");
    expect(html).not.toContain("Load more");
  });
  it("shows Load more while a stream has a next page, and holds back the item after the frontier", () => {
    seed("history", { history: [CHANGE], next: 1 });
    seed("runs", { runs: [RUN], next: null });
    const html = draw();
    expect(html).toContain("Load more");
    expect(html).toContain('data-change="1"');
    // The run starts after the last change that is read, so it waits for the next page of the changes.
    expect(html).not.toContain('data-run="run-1"');
  });
  it("reads only the declared stream, and the empty words name that stream", () => {
    seed("runs", { runs: [], next: null });
    expect(draw({ history: false, runs: true })).toContain("No runs yet.");
    seed("history", { history: [], next: null });
    expect(draw({ history: true, runs: false })).toContain("No changes yet.");
    expect(draw(BOTH)).toContain("No changes or runs yet.");
  });
  it("says which read failed and keeps the other one, with Retry", () => {
    seed("history", { records: [] }); // an answer that is no history: the changes failed
    seed("runs", { runs: [RUN], next: null });
    const html = draw();
    expect(html).toContain("The changes of this record did not load, so the list shows only the workflow runs.");
    expect(html).toContain('data-run="run-1"');
    expect(html).toContain("Retry");
    seed("runs", { runs: [], next: null });
    const empty = draw();
    expect(empty).toContain("No runs yet.");
    expect(empty).not.toContain("No changes or runs yet.");
  });
  it("does not say that the list hides a stream when the cache still holds its rows", () => {
    expect(partFailedWords("changes", false)).toContain("shows only the workflow runs");
    expect(partFailedWords("runs", false)).toContain("shows only the changes");
    for (const stream of ["changes", "runs"] as const) {
      expect(partFailedWords(stream, true)).toContain("can be out of date");
      expect(partFailedWords(stream, true)).not.toContain("only");
    }
    expect(src).toContain("partAlerts(failedOf, shownOf, { changes: changes !== null, runs: runs !== null, notes: notes !== null }, allFailed)");
  });
  it("starts a read for a declared stream only", () => {
    expect(src).toContain("reads.history ? sourceKey(door, firstChanges) : null");
    expect(src).toContain("reads.runs ? sourceKey(door, firstRuns) : null");
  });
  it("names both reads when both fail", () => {
    seed("history", { records: [] });
    seed("runs", { records: [] });
    expect(draw()).toContain("The changes and runs did not load.");
    expect(activityNoun({ history: true, runs: false })).toBe("changes");
  });
  it("draws a change as a list item with a time element, and no from for a boundary change", () => {
    const page = parseHistory({
      history: [
        { id: 1, op: "create", actor: "ann@acme.test", via_kind: null, via_id: null, changes: { title: { new: "A" } }, at: "2026-11-15T10:05:00Z" },
        { id: 2, op: "update", actor: null, via_kind: "workflow_run", via_id: "w", changes: { title: { old: "A", new: "B" } }, at: "2026-11-15T11:00:00Z" },
      ], next: 2,
    }, [{ key: "title", type: "text", label: "Title" }])!;
    const one = renderToStaticMarkup(createElement(ActivityEntry, { entry: page.entries[0] }));
    expect(one).toContain('<time dateTime="2026-11-15T10:05:00Z"');
    expect(one).toContain("Created");
    expect(one).toContain("ann@acme.test");
    expect(one).not.toContain("→");
    const two = renderToStaticMarkup(createElement(ActivityEntry, { entry: page.entries[1] }));
    expect(two).toContain("a workflow run");
    expect(two).toContain("→");
    expect(two).toContain('data-key="title"');
  });
  it("is a tab of the record page, when the history or the runs are declared", () => {
    expect(record).toContain('from "@/components/studio/StudioActivity"');
    expect(record).toContain("activityReads(verbMap(actions), object.name, objects)");
    expect(record).toContain("const activityDeclared = activityShown(reads);");
    expect(record).toContain("recordTabs(object, objects, activityDeclared)");
    expect(record).toContain('active === "activity"');
  });
  it("uses the shared states and button, a list, and no hand-rolled control or colour", () => {
    expect(src).toContain('from "@/components/studio/StudioBlockState"');
    expect(src).toContain('from "@/components/ui/Button"');
    expect(src).toContain('from "@/components/studio/FlowChip"');
    expect(src).toContain("<ol");
    expect(src).toContain('from "@/components/ui/Input"');
    expect(src).not.toMatch(/<(button|select|input|textarea)[\s>]/);
    expect(src).not.toContain("dangerouslySetInnerHTML");
    expect(src).not.toMatch(/#[0-9a-fA-F]{3,8}\b|bg-(sky|red|green|blue)-|text-white/);
  });

  it("draws a comment as plain text: the author, the time, and the line breaks kept with CSS", () => {
    const [n] = parseNotes([NOTE_ROW], "r1", 0)!.entries;
    const html = renderToStaticMarkup(createElement(NoteLine, { note: n }));
    expect(html).toContain("Comment by");
    expect(html).toContain("bo@acme.test");
    expect(html).toContain('<time dateTime="2026-11-15T10:00:10Z"');
    expect(html).toContain("&lt;b&gt;Hi&lt;/b&gt;\nsecond line");
    expect(html).not.toContain("<b>");
    expect(html).toContain("whitespace-pre-wrap");
  });
  it("merges the comments with the changes and the runs in time order", () => {
    seed("history", { history: [CHANGE], next: null });
    seed("runs", { runs: [RUN], next: null });
    seedNotes([NOTE_ROW, { ...NOTE_ROW, id: "n0", at: "2026-11-15T09:00:00Z", body: "first" }]);
    const html = draw(NOTES);
    const at = (s: string) => html.indexOf(s);
    expect(at('data-note="n0"')).toBeGreaterThan(-1);
    expect(at('data-note="n0"')).toBeLessThan(at('data-change="1"'));
    expect(at('data-change="1"')).toBeLessThan(at('data-run="run-1"'));
    expect(at('data-run="run-1"')).toBeLessThan(at('data-note="n1"'));
  });
  it("holds back the items after the last comment while the comments have a next page", () => {
    seed("history", { history: [CHANGE], next: null });
    seed("runs", { runs: [], next: null });
    seedNotes([{ ...NOTE_ROW, at: "2026-11-15T09:00:00Z" }], 30);
    const html = draw(NOTES);
    expect(html).toContain('data-note="n1"');
    expect(html).not.toContain('data-change="1"');
    expect(html).toContain("Load more");
  });
  it("shows the post box only when the app declares the create of the notes object", () => {
    seedNotes([]);
    const withBox = draw(NOTES);
    expect(withBox).toContain("Add comment");
    expect(withBox).toContain('data-note-composer="comment"');
    const readOnly = draw({ ...NOTES, notes: { object: "comment", create: false } });
    expect(readOnly).not.toContain("Add comment");
    expect(readOnly).not.toContain("<textarea");
  });
  it("names the comments in the empty words, and shows the tab for comments alone", () => {
    seedNotes([]);
    expect(draw({ history: false, runs: false, notes: { object: "comment", create: false } })).toContain("No comments yet.");
    expect(activityNoun({ history: true, runs: true, notes: true })).toBe("changes, runs or comments");
    expect(activityNoun({ history: true, runs: true, notes: true }, true)).toBe("changes, runs and comments");
  });
  it("says that the comments did not load and keeps the other streams", () => {
    put(sourceKey(door, notesSource("comment", "r1", 0)), { records: [] } as never);
    seed("history", { history: [CHANGE], next: null });
    seed("runs", { runs: [RUN], next: null });
    const html = draw(NOTES);
    expect(html).toContain("The comments of this record did not load, so the list shows only the changes and the workflow runs.");
    expect(partFailedWords("notes", true)).toContain("can be out of date");
  });
  it("draws the post box with a label, a text area and the Add comment button", () => {
    const html = renderToStaticMarkup(createElement(NoteComposer, { notes: "comment", recordId: "r1", door, onPosted: () => {} }));
    expect(html).toMatch(/<label[^>]*for="[^"]+-body"[^>]*>Comment<\/label>/);
    expect(html).toContain("<textarea");
    expect(html).toContain('type="submit"');
    expect(html).toContain("Add comment");
  });
  it("sends only on and body to the declared create, and never author or at", async () => {
    const calls: Array<{ action: string; args: unknown }> = [];
    const spy: StudioDataDoor = { ...door, run: async (action, args) => { calls.push({ action, args }); return { ok: true }; } };
    await expect(postNote(spy, "comment", "r1", "  Looks good\n  ")).resolves.toMatchObject({ ok: true });
    expect(calls).toEqual([{ action: "object:comment.create", args: { data: { on: { id: "r1" }, body: "Looks good" } } }]);
    expect(await postNote(spy, "comment", "r1", "   ")).toEqual({ ok: false, message: POST_FAILED });
    expect(calls).toHaveLength(1);
  });
  it("gives the words of the server when a post fails, and its own words when there are none", async () => {
    const refused: StudioDataDoor = { ...door, run: async () => ({ ok: false, message: "Field `on` names no record of ticket." }) };
    expect(await postNote(refused, "comment", "r1", "x")).toEqual({ ok: false, message: "Field `on` names no record of ticket." });
    const silent: StudioDataDoor = { ...door, run: async () => ({ ok: false }) };
    expect(await postNote(silent, "comment", "r1", "x")).toEqual({ ok: false, message: POST_FAILED });
    const broken: StudioDataDoor = { ...door, run: async () => { throw new Error("net"); } };
    expect(await postNote(broken, "comment", "r1", "x")).toEqual({ ok: false, message: POST_FAILED });
  });

  it("counts the comments in the loading state: the tab loads while the comments are not read", () => {
    seed("history", { history: [CHANGE], next: null });
    seed("runs", { runs: [RUN], next: null });
    const html = draw(NOTES);
    expect(html).toContain('aria-label="Loading changes, runs or comments"');
    expect(html).not.toContain('data-change="1"');
  });
  it("says that the newest comments did not load when the cache still holds them", () => {
    const off = { changes: false, runs: false, notes: false };
    const lines = partAlerts({ ...off, notes: true }, { changes: true, runs: true, notes: false }, { ...off, notes: true }, false);
    expect(lines).toEqual([{ stream: "notes", words: "The newest comments did not load, so the list can be out of date." }]);
    const cold = partAlerts({ ...off, notes: true }, { changes: true, runs: false, notes: false }, off, false);
    expect(cold[0].words).toBe("The comments of this record did not load, so the list shows only the changes.");
    expect(partAlerts({ changes: true, runs: true, notes: true }, off, off, true)).toEqual([]);
  });
  it("a good post clears the box, reads the comments again and keeps the comment on screen", () => {
    const answer = { record: { id: "n9", data: { on: { id: "r1" }, body: "Done", author: "ann@acme.test", at: "2026-11-15T13:00:00Z" } } };
    const next = postOutcome({ ok: true, data: answer }, "Done ", "Done", "posted:1", "2026-11-15T13:00:01Z");
    expect(next).toMatchObject({ draft: "", error: null, notice: POSTED, refresh: true, local: false });
    expect(next.pending).toMatchObject({ id: "n9", author: "ann@acme.test", body: "Done", at: "2026-11-15T13:00:00Z" });
    // The box hands the comment to the tab, and the tab reads the comments again.
    expect(src).toContain("if (out.posted) onPosted(out.posted.note, out.posted.local);");
    expect(src).toContain("setPending((p) => [...p, { note, local, readAtPost: notesRead.data }]);\n    notesRead.refresh();");
    expect(src).toContain("onPosted={onPosted}");
  });
  it("a failed post keeps the text, shows the words of the server, and reads nothing", () => {
    const next = postOutcome({ ok: false, message: "Field `on` names no record of ticket." }, "My text", "My text", "posted:1", "now");
    expect(next).toEqual({ draft: "My text", error: "Field `on` names no record of ticket.", notice: "", refresh: false, pending: null, local: false });
  });
  it("a post that waits for an approval clears the box and shows the words as a note, not an error", async () => {
    const waits: StudioDataDoor = { ...door, run: async () => ({ ok: false, message: WAITING_SENTENCE }) };
    const result = await postNote(waits, "comment", "r1", "x");
    expect(result).toEqual({ ok: "waiting", message: WAITING_SENTENCE });
    expect(postOutcome(result, "x", "x", "posted:1", "now")).toEqual({
      draft: "", error: null, notice: WAITING_SENTENCE, refresh: false, pending: null, local: false,
    });
  });
  it("the post box takes its next state from the post: cleared on a good post, kept on a refusal", async () => {
    const box = { draft: "  Ship it\n", error: "old error", notice: "" };
    const good: StudioDataDoor = { ...door, run: async () => ({ ok: true, data: { record: { id: "n5", data: { body: "Ship it" } } } }) };
    const ok = await runPost(box, good, "comment", "r1", "posted:x", "2026-11-15T12:00:00Z");
    expect(ok.box).toEqual({ draft: "", error: null, notice: POSTED });
    expect(ok.posted).toMatchObject({ local: false, note: { id: "n5", body: "Ship it" } });
    const bad: StudioDataDoor = { ...door, run: async () => ({ ok: false, message: "Too long." }) };
    const no = await runPost(box, bad, "comment", "r1", "posted:x", "now");
    expect(no).toEqual({ box: { draft: "  Ship it\n", error: "Too long.", notice: "" }, posted: null });
    const empty = await runPost({ draft: "  ", error: null, notice: "" }, good, "comment", "r1", "posted:x", "now");
    expect(empty).toEqual({ box: { draft: "  ", error: null, notice: "" }, posted: null });
    // The box draws the state that `runPost` gives.
    expect(src).toContain("setBox(out.box);");
    expect(src).toContain("value={box.draft}");
  });
  it("reads a Load more page of comments at the offset that the read sent", () => {
    const rows = Array.from({ length: 20 }, (_, i) => ({ id: `m${i}`, on: { id: "r1" }, body: "x", at: "2026-11-15T10:00:00Z" }));
    const more = parseMore("notes", withMeta(rows, { total: 70 }), notesSource("comment", "r1", 40), [], "r1");
    expect(more).toMatchObject({ stream: "notes", page: { next: 60 } });
    const last = parseMore("notes", withMeta(rows.slice(0, 5), { total: 65 }), notesSource("comment", "r1", 60), [], "r1");
    expect(last).toMatchObject({ stream: "notes", page: { next: null } });
    expect(parseMore("changes", [{ history: [CHANGE], next: 3 }], historySource("visit", "r1", 1), [], "r1"))
      .toMatchObject({ stream: "changes", page: { next: 3 } });
    expect(parseMore("runs", [{ records: [] }], runsSource("visit", "r1", "x"), [], "r1")).toBeNull();
    expect(src).toContain("parseMore(stream, await door.read(source), source, fields, recordId)");
  });
  it("draws the posted comments after the feed, in the order of feedLines", () => {
    const changes = parseHistory({ history: [CHANGE], next: 9 }, [])!;
    const feed = mergeFeed(changes, null, parseNotes([], "r1", 0)!);
    const mine = postedNote({ record: { id: "n9" } }, "Hello", "posted:a", "2026-11-15T12:00:00Z");
    const lines = feedLines(feed.items, [mine]);
    expect(lines.map((l) => l.key)).toEqual(["change:1", "posted:n9"]);
    const html = renderToStaticMarkup(createElement("ol", null, lines.map((it) => (it.kind === "note"
      ? createElement(NoteLine, { key: it.key, note: it.note }) : null))));
    expect(html).toContain('data-note="n9"');
    expect(src).toContain("const lines = useMemo(() => feedLines(feed.items, posted), [feed.items, posted]);");
    expect(src).toContain("{lines.map((it) =>");
  });
  it("keeps a posted comment while an open history holds the frontier, and drops it when the list shows it", () => {
    const changes = parseHistory({ history: [CHANGE], next: 9 }, [])!;
    const read0 = [] as unknown[];
    const mine = { note: postedNote({ record: { id: "n9" } }, "Hello", "posted:a", "2026-11-15T12:00:00Z"), local: false, readAtPost: read0 };
    expect(pendingToShow(mergeFeed(changes, null, parseNotes([], "r1", 0)!).items, [mine], read0)).toEqual([mine.note]);
    // The read returns it, but the open history still holds it back: it stays.
    const row = { id: "N9", on: { id: "r1" }, body: "Hello", at: "2026-11-15T12:00:00Z" };
    const held = mergeFeed(changes, null, parseNotes([row], "r1", 0)!);
    expect(held.items.some((it) => it.kind === "note")).toBe(false);
    expect(pendingToShow(held.items, [mine], [row])).toEqual([mine.note]);
    // Once the list shows it in its place (the id compared without case), the posted copy goes.
    const done = mergeFeed(parseHistory({ history: [CHANGE], next: null }, [])!, null, parseNotes([row], "r1", 0)!);
    expect(pendingToShow(done.items, [mine], [row])).toEqual([]);
  });
  it("keeps a posted comment while the comments have a later page", () => {
    const rows = Array.from({ length: 20 }, (_, i) => ({ id: `n${i}`, on: { id: "r1" }, body: `c${i}`, at: `2026-11-15T10:${String(i).padStart(2, "0")}:00Z` }));
    const feed = mergeFeed(null, null, parseNotes(rows, "r1", 0, 25)!);
    expect(feed.more).toBe("notes");
    const mine = { note: postedNote({ record: { id: "n24", data: { body: "Last" } } }, "Last", "posted:b", "x"), local: false, readAtPost: rows };
    expect(pendingToShow(feed.items, [mine], rows)).toEqual([mine.note]);
  });
  it("keeps a comment with no record id until the first read after the post, and never matches its text", () => {
    const before = [] as unknown[];
    const note = postedNote({}, "c3", "posted:a", "2026-11-15T12:00:00Z");
    expect(note).toMatchObject({ id: "posted:a", author: POSTED_AUTHOR, body: "c3" });
    expect(postOutcome({ ok: true, data: {} }, "c3", "c3", "posted:a", "now").local).toBe(true);
    const mine = { note, local: true, readAtPost: before };
    // A shown comment with the same text does not drop it: only a new read does.
    const same = mergeFeed(null, null, parseNotes([{ id: "n3", on: { id: "r1" }, body: "c3", at: "2026-11-15T10:00:00Z" }], "r1", 0)!);
    expect(pendingToShow(same.items, [mine], before)).toEqual([note]);
    expect(pendingToShow(same.items, [mine], [])).toEqual([]);
  });
});
