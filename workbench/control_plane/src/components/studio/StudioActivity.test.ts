/**
 * STU-C4b fence: the Activity tab draws the model, reads through the door only, and builds no control.
 *
 * Mutation 3: read the record directly (a `fetch`, or the change table) instead of the door op.
 *   "reads through the door op only" turns red.
 * Mutation 2: drop the `next` cursor of Load more. "sends the cursor" turns red.
 * Mutation 4 (STU-D22c-2): draw the run line with a link. "draws a run line" turns red.
 * Mutation 5: drop the Load more of the stream that sets the frontier. "shows Load more" turns red.
 * Mutation 6: say "No changes or runs yet" when one read failed. "says which read failed" turns red.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it } from "vitest";

import StudioActivity, { ActivityEntry, RunLine, activityNoun, partFailedWords } from "@/components/studio/StudioActivity";
import { clearAll, put } from "@/lib/dataCache";
import { type StudioDataDoor, sourceKey } from "@/lib/studio/dataDoor";
import { historySource, parseHistory, parseRuns, runsSource } from "@/lib/studio/historyFeed";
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
const CHANGE = { id: 1, op: "update", actor: "ann@acme.test", via_kind: null, via_id: null, changes: { title: { old: "A", new: "B" } }, at: "2026-11-15T10:00:00Z" };
const RUN = { id: "run-1", workflow_name: "Notify", status: "running", trigger: "updated", started_at: "2026-11-15T10:00:05Z", finished_at: null };

beforeEach(() => clearAll());

describe("StudioActivity", () => {
  it("reads through the door op only, never the record or the change table", () => {
    expect(src).toContain("door.read(");
    expect(src).toContain("historySource(");
    expect(src).toContain("runsSource(");
    expect(src).not.toMatch(/fetch\(|XMLHttpRequest|studio_record_changes|workflow_runs|\.get"|\.list"/);
    expect(src).not.toContain("door.run(");
  });
  it("sends the cursor of the stream that sets the frontier when it loads more", () => {
    expect(src).toContain("historySource(object.name, recordId, changes.next)");
    expect(src).toContain("runsSource(object.name, recordId, runs.next)");
    expect(src).toContain("const stream = feed.more;");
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
    expect(src).toContain('partFailedWords(partFailed, (partFailed === "changes" ? changes : runs) !== null)');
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
    expect(record).toContain("activityReads(verbMap(actions), object.name)");
    expect(record).toContain("const activityDeclared = reads.history || reads.runs;");
    expect(record).toContain("recordTabs(object, objects, activityDeclared)");
    expect(record).toContain('active === "activity"');
  });
  it("uses the shared states and button, a list, and no hand-rolled control or colour", () => {
    expect(src).toContain('from "@/components/studio/StudioBlockState"');
    expect(src).toContain('from "@/components/ui/Button"');
    expect(src).toContain('from "@/components/studio/FlowChip"');
    expect(src).toContain("<ol");
    expect(src).not.toMatch(/<(button|select|input|textarea)[\s>]/);
    expect(src).not.toMatch(/#[0-9a-fA-F]{3,8}\b|bg-(sky|red|green|blue)-|text-white/);
  });
});
