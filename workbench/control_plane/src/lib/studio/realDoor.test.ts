/**
 * STU-D2b-1 fence: the real data door.
 *
 * Four things bind here.
 * 1. THE READ GUARD. `door.read` sends only `object:<name>.list` and `.get`.
 *    The BFF signs EVERY same-origin POST to the action route, so it cannot
 *    tell a read from a write. This guard is the only line.
 *    Mutation: make `isReadSource` accept any `object:` source. The test
 *    "refuses every source that is not a list or a get" turns red.
 * 2. Mount, focus and refresh read only. They go through `door.read` and
 *    reach the network as a list or a get, never a create, update or delete.
 *    Mutation: let `read` fall back to `run` for a write verb. The test
 *    "a mount, a focus and a refresh send no write" turns red.
 * 3. The flat rows: `{records:[{id, data}]}` becomes `{id, ...data}`.
 *    Mutation: return `rec.data` without the id. "flattens" turns red.
 * 4. The refusal map. A 422 keeps `fieldErrors`, `rule` and `message`.
 *    Mutation: drop `fieldErrors` in `mapAnswer`. "a 422 keeps" turns red.
 * 5. A 202 is not a save (STU-B2c-2a fix round 1). The door answers 202 when a
 *    write waits for an approval card, and nothing is written yet. So the
 *    blocks must not show it as saved.
 *    Mutation: drop the 202 branch of `mapAnswer`. "a 202 waits" turns red.
 * 6. The aggregate (STU-D4b). `door.read` sends `object:<name>.aggregate` with only
 *    the keys of `AGGREGATE_KEYS`, and answers the one row of the C2b result.
 *    Mutation: post `source.args` whole for an aggregate. "an aggregate body holds
 *    only" turns red. Mutation: drop `aggregate` from `READ_SOURCE`. "an aggregate
 *    reads one row" turns red.
 * 7. No file address (STU-D19a). The real door has no `fileAddress` until D24 serves a file.
 *    Mutation: give the door one. "the real door gives no file address" turns red.
 * 8. The history (STU-C4b). `door.read` sends `object:<name>.history` with only `id`, `after` and
 *    `limit`, always with a `limit`, so the body is never the `{id}` of a delete.
 *    Mutation: drop `history` from `READ_SOURCE`. "a history reads" turns red.
 *    Mutation: post `source.args` whole for a history. "a history body holds only" turns red.
 * 9. The runs (STU-D22c-2). `door.read` sends `object:<name>.runs` with only `id`, `after` and
 *    `limit`, always with a `limit`, as the history does.
 *    Mutation: drop `runs` from `READ_SOURCE`. "a runs read reads one row" turns red.
 *    Mutation: post `source.args` whole for the runs. "a runs body holds only" turns red.
 * 10. The live preview door (STU-I11b). It sends ONE kind of call: a declared `mcp:` read, always
 *    with `?preview=1`. Every run and every other source goes to the refusing door.
 *    Mutation: drop `?preview=1` from the URL. "posts a declared mcp read with preview=1" turns red.
 *    Mutation: send `run` to the network. "sends no run and no other source" turns red.
 *    Mutation: drop the `live_from` check. "a 200 with no live_from gives no row" turns red.
 */
import { readFileSync } from "node:fs";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { clearAll, invalidate, read as cacheRead } from "@/lib/dataCache";
import { recordTabs } from "./recordPageModel";
import {
  AGGREGATE_KEYS, HISTORY_KEYS, HISTORY_LIMIT, historyBody, RUNS_KEYS, RUNS_LIMIT, runsBody, TREE_KEYS, TREE_LEVEL, TREE_PARENT, treeBody, flattenTree, aggregateBody, APPROVAL_SENTENCE, WAITING_SENTENCE, DoorReadError, STUDIO_OFF, createRealDoor, flattenRecords, getPackage, isReadSource, answerNames,
  listOrgPackages, listPackages, mapAnswer, ownMessage, createDoorKeeper, createLivePreviewDoor, verbMap,
  NOT_OPEN_SENTENCE, READ_ONLY_SENTENCE, packageAccess, readActions, BATCH_SIZE_SENTENCE, SCREEN_BATCH_MAX, screenWritesUrl,
  GONE_SENTENCE, NEEDS_CONNECTION_SENTENCE, NOT_DECLARED_SENTENCE, SIGN_IN_SENTENCE, UNPUBLISHED_SENTENCE, busySentence, refusalOf,
  CORE_ARGS_SENTENCE, CORE_REFUSED_SENTENCE, CORE_UNKNOWN_SENTENCE, coreMap, coreWriteRefusal,
  AI_BUDGET_SENTENCE, AI_BUSY_SENTENCE, AI_CREDITS_SENTENCE, AI_DOWN_SENTENCE, AI_OFF_SENTENCE, AI_REFUSED_SENTENCE, aiRefusal, screenAiUrl,
  FILE_UNKNOWN_SENTENCE, fileRefusal, screenFilesUrl,
  type ObjectRow,
} from "./realDoor";
import { ACTION_FAILED } from "./TypedActionButton";
import { canRetryRead, recordMeta, rowsMeta, sourceKey } from "./dataDoor";
import { signedLine } from "./stepPlayerModel";
import { readRefusal } from "./formModel";
import { FILE_TOO_LARGE_SENTENCE, SCREEN_FILE_MAX_BYTES } from "./screenUpload";
import { mapView } from "./viewBlocks";

beforeEach(() => clearAll());

const PKG = "123e4567-e89b-12d3-a456-426614174000";
/** One object with one text field, for the form view of a test. */
const VISIT_OBJECT = {
  name: "visit", label: "Visit",
  fields: [{ key: "site", type: "text", label: "Site", required: true, many: false, options: null, to: null }],
} as unknown as ObjectRow;
const ACTIONS = [
  { id: "find", uses: "object:visit.list" },
  { id: "peek", uses: "object:visit.get" },
  { id: "add", uses: "object:visit.create" },
  { id: "change", uses: "object:visit.update" },
  { id: "remove", uses: "object:visit.delete" },
  { id: "close_visit", uses: "object:visit.update", set: { status: "done" } },
  { id: "tally", uses: "object:visit.aggregate" },
];

interface Call { url: string; body: unknown }
function fakeFetch(status = 200, body: unknown = { records: [], total: 0 }, headers: Record<string, string> = {}) {
  const calls: Call[] = [];
  const impl = vi.fn(async (url: RequestInfo | URL, init?: RequestInit) => {
    calls.push({ url: String(url), body: init?.body ? JSON.parse(String(init.body)) : undefined });
    return new Response(JSON.stringify(body), { status, headers });
  });
  return { impl: impl as unknown as typeof fetch, calls, spy: impl };
}

describe("the read guard", () => {
  const FORBIDDEN = [
    "object:visit.create", "object:visit.update", "object:visit.delete",
    "find", "add", "close_visit", "knowledge.list_pages", "integration:zoho.push",
    "workflow:123e4567-e89b-12d3-a456-426614174000", "object:visit.list/../x",
    "object:Visit.list", "object:visit.list ", "", "object:visit.", "object:.list",
  ];
  it.each(FORBIDDEN)("refuses every source that is not a list or a get: %j", async (action) => {
    const { impl, spy } = fakeFetch();
    const door = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: impl });
    await expect(door.read({ action })).rejects.toBeInstanceOf(DoorReadError);
    expect(spy).not.toHaveBeenCalled();
  });
  it("refuses a source with no action, with no fetch", async () => {
    const { impl, spy } = fakeFetch();
    const door = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: impl });
    await expect(door.read(undefined as never)).rejects.toBeInstanceOf(DoorReadError);
    await expect(door.read({ action: 7 as never })).rejects.toBeInstanceOf(DoorReadError);
    expect(spy).not.toHaveBeenCalled();
  });
  it("accepts a list and a get, and posts the declared id of each", async () => {
    const { impl, calls } = fakeFetch(200, { records: [], record: { id: "x", data: { a: 1 } } });
    const door = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: impl });
    await door.read({ action: "object:visit.list", args: { limit: 5 } });
    await expect(door.read({ action: "object:visit.get", args: { id: "x" } })).resolves.toEqual([{ id: "x", a: 1 }]);
    expect(calls[0]).toEqual({ url: `/api/studio/apps/${PKG}/actions/find`, body: { limit: 5 } });
    expect(calls[1].url).toBe(`/api/studio/apps/${PKG}/actions/peek`);
  });
  it("refuses a read whose verb the package does not declare, with no fetch", async () => {
    const { impl, spy } = fakeFetch();
    const door = createRealDoor({ packageId: PKG, actions: [], fetchImpl: impl });
    await expect(door.read({ action: "object:visit.list" })).rejects.toThrow(/does not declare/);
    expect(spy).not.toHaveBeenCalled();
  });
  it("tests the shape alone", () => {
    expect(isReadSource("object:visit.list")).toBe(true);
    expect(isReadSource("object:visit.get")).toBe(true);
    expect(isReadSource("object:visit.aggregate")).toBe(true);
    expect(isReadSource("object:visit.aggregates")).toBe(false);
    expect(isReadSource("object:visit.update")).toBe(false);
    expect(isReadSource(null)).toBe(false);
  });
  it("never picks an action that carries a set for a verb", () => {
    expect(verbMap(ACTIONS)["object:visit.update"]).toBe("change");
    expect(verbMap([ACTIONS[5]])).toEqual({});
  });
});

describe("a mount, a focus and a refresh send no write", () => {
  it("reach the network as a list only", async () => {
    const { impl, calls } = fakeFetch(200, { records: [{ id: "a", data: { title: "A" } }] });
    const door = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: impl });
    const src = { action: "object:visit.list" };
    const key = sourceKey(door, src);
    // The three paths of `useCachedResource`: the mount read, the focus
    // read (stale entry) and `refresh` (forced). Each runs `door.read`.
    await cacheRead(key, () => door.read(src));
    invalidate(key);
    await cacheRead(key, () => door.read(src));
    await cacheRead(key, () => door.read(src), { force: true });
    expect(calls.length).toBeGreaterThanOrEqual(2);
    for (const c of calls) expect(c.url).toBe(`/api/studio/apps/${PKG}/actions/find`);
  });
  it("hold no write in the bound reader: BoundSource calls door.read and never door.run", () => {
    const src = readFileSync(new URL("../../components/GenerativeUINode.tsx", import.meta.url), "utf8").replace(/\r\n/g, "\n");
    const start = src.indexOf("function BoundSource(");
    const end = src.indexOf("function Node(", start);
    const body = src.slice(start, end);
    expect(body).toContain("door.read(");
    expect(body).not.toMatch(/\.run\(/);
  });
  it("hold no write in the Table component: only the edit store writes", () => {
    const src = readFileSync(new URL("../../components/studio/StudioTable.tsx", import.meta.url), "utf8").replace(/\r\n/g, "\n");
    expect(src).not.toMatch(/door\.run\(/);
  });
});

describe("the rows", () => {
  it("flattens a list answer to flat rows, and the record id wins", () => {
    const rows = flattenRecords({
      records: [
        { id: "r1", object_id: "o", data: { title: "A", qty: 2, id: "spoof" }, created_by: "x" },
        { id: "r2", data: {} },
        { nope: true },
      ],
      total: 2,
    });
    expect(rows).toEqual([{ id: "r1", title: "A", qty: 2 }, { id: "r2" }]);
  });
  it("gives null for an answer with no records list", () => {
    expect(flattenRecords({})).toBeNull();
    expect(flattenRecords("x")).toBeNull();
  });
  it("REL-R1: a list and a get carry the names of the answer through unchanged", async () => {
    const names = { "id-1": "Plant 4", "id-2": null };
    const list = fakeFetch(200, { records: [{ id: "r1", data: { team: { id: "id-1" } } }], total: 1, names });
    const door = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: list.impl });
    const rows = await door.read({ action: "object:visit.list" });
    expect(rowsMeta(rows)?.names).toEqual(names);
    expect(rows).toEqual([{ id: "r1", team: { id: "id-1" } }]);
    const get = fakeFetch(200, { record: { id: "r1", data: {} }, names });
    const one = await createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: get.impl })
      .read({ action: "object:visit.get", args: { id: "r1" } });
    expect(rowsMeta(one)?.names).toEqual(names);
  });
  it("REL-R1: an answer with no names, or a wrong type, gives no names", async () => {
    expect(answerNames({ records: [] })).toBeUndefined();
    expect(answerNames({ names: ["a"] })).toBeUndefined();
    expect(answerNames({ names: { a: 3, b: "ok", c: null, d: { x: 1 } } })).toEqual({ b: "ok", c: null });
    const plain = fakeFetch(200, { records: [], total: 0 });
    const rows = await createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: plain.impl })
      .read({ action: "object:visit.list" });
    expect(rowsMeta(rows)?.names).toBeUndefined();
  });
  it("a read of a bad answer fails with a plain sentence", async () => {
    const { impl } = fakeFetch(200, { oops: 1 });
    const door = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: impl });
    await expect(door.read({ action: "object:visit.list" })).rejects.toThrow("That did not work. Try again.");
  });
});

describe("the refusal map", () => {
  it("a 422 keeps fieldErrors, rule and message, and fieldErrors becomes a map", () => {
    const res = mapAnswer(422, { detail: {
      code: "rule_refused", message: "A day holds at most 2 visits.", rule: "visit_limit",
      fieldErrors: [{ field: "title", message: "Taken." }],
    } });
    expect(res.ok).toBe(false);
    expect(res.message).toBe("A day holds at most 2 visits.");
    expect(readRefusal(res.data)).toEqual({
      fieldErrors: { title: "Taken." }, rule: "visit_limit", message: "A day holds at most 2 visits.",
    });
  });
  it("a 422 of a query names its field", () => {
    const res = mapAnswer(422, { detail: { code: "query_value_invalid", message: "Bad.", field: "qty" } });
    expect(readRefusal(res.data).fieldErrors).toEqual({ qty: "Bad." });
  });
  it("a 422 whose detail is a plain string still gives a sentence", () => {
    const res = mapAnswer(422, { detail: "Send the record id as a UUID in the key id of a JSON object." });
    expect(res.ok).toBe(false);
    expect(res.message).toContain("record id");
  });
  it("a 503 with Retry-After becomes a busy sentence with the wait", async () => {
    const { impl } = fakeFetch(503, { detail: { code: "store_busy", message: "raw text" } }, { "Retry-After": "1" });
    const door = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: impl });
    const res = await door.run("object:visit.create", { data: { title: "x" } });
    expect(res.ok).toBe(false);
    expect(res.message).toBe("This app is busy now. Try again in 1 second.");
    expect(res.message).not.toContain("raw text");
  });
  it("a 503 with no wait says in a moment", () => {
    expect(mapAnswer(503, {}).message).toBe("This app is busy now. Try again in a moment.");
  });
  it("a 403 approval_required becomes a plain sentence", () => {
    const res = mapAnswer(403, { detail: { code: "approval_required", message: "raw text" } });
    expect(res).toEqual({ ok: false, message: APPROVAL_SENTENCE });
  });
  it("a 403 of another code and a 500 never show the raw text", () => {
    expect(mapAnswer(403, { detail: { code: "class_x", message: "raw" } }).message).not.toContain("raw");
    expect(mapAnswer(500, { error: "Error: boom at line 4" }).message).toBe("That did not work. Try again.");
  });
  it("a 404 for an object that is not published says to publish", () => {
    expect(mapAnswer(404, { detail: { code: "object_missing", message: "raw" } }).message).toMatch(/Publish the package/);
  });
  it("a 2xx is ok and keeps the body", () => {
    expect(mapAnswer(200, { record: { id: "a" } })).toEqual({ ok: true, data: { record: { id: "a" } } });
  });
  it("a 202 waits for an approval, so it is not ok and is not a save", () => {
    const res = mapAnswer(202, { state: "awaiting", request_id: "r1", expires_at: "x" });
    expect(res).toEqual({ ok: false, message: WAITING_SENTENCE });
    expect(WAITING_SENTENCE).toMatch(/approv/);
    expect(WAITING_SENTENCE).toMatch(/not saved/);
  });
  it("a write that gets 202 reads as not saved through the door", async () => {
    const { impl } = fakeFetch(202, { state: "awaiting", request_id: "r1", expires_at: "x" });
    const door = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: impl });
    expect(await door.run("object:visit.create", { data: { title: "A" } })).toEqual(
      { ok: false, message: WAITING_SENTENCE });
  });
});

describe("a write", () => {
  it("posts the declared id with the body, and refuses a verb that is not declared", async () => {
    const { impl, calls } = fakeFetch(200, { record: { id: "a", data: {} } });
    const door = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: impl });
    expect((await door.run("object:visit.update", { id: "a", data: { title: "B" } })).ok).toBe(true);
    expect(calls).toEqual([{ url: `/api/studio/apps/${PKG}/actions/change`, body: { id: "a", data: { title: "B" } } }]);
    const none = createRealDoor({ packageId: PKG, actions: [], fetchImpl: impl });
    const res = await none.run("object:visit.delete", { id: "a" });
    expect(res.ok).toBe(false);
    expect(calls.length).toBe(1);
  });
  // STU-E3-2a. A form view sends its id in `X-Studio-View`. Mutation: drop the header in `post`, and
  // the first case turns red. Mutation: send it with each write, and the second case turns red.
  it("sends the view id of a form view as X-Studio-View, and only on the grammar", async () => {
    const { impl, spy } = fakeFetch(200, { record: { id: "a", data: {} } });
    const door = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: impl });
    await door.run("object:visit.create", { data: { site: "A" } }, { view: "new_visit" });
    const sent = spy.mock.calls[0][1]?.headers as Record<string, string>;
    expect(sent).toEqual({ "Content-Type": "application/json", "X-Studio-View": "new_visit" });
    for (const bad of ["New", "a b", "", "a".repeat(49)]) {
      await door.run("object:visit.create", { data: {} }, { view: bad });
      expect(spy.mock.calls.at(-1)?.[1]?.headers).toEqual({ "Content-Type": "application/json" });
    }
  });
  // STU-E3-2a fix. A form view with a declared submit posts THAT id. The verb map would pick the
  // first plain create (`add`) and skip an action with a `set`. Mutation: map the form action back
  // through the verb (`uses`) in `mapView`, and both cases post to `add` and turn red.
  it("posts the declared submit of a form view, not the first create of its verb", async () => {
    const actions = [
      ...ACTIONS,
      { id: "quick_add", uses: "object:visit.create" },
      { id: "open_add", uses: "object:visit.create", set: { status: "open" } },
    ];
    for (const submit of ["quick_add", "open_add"]) {
      const { impl, calls, spy } = fakeFetch(200, { record: { id: "a", data: {} } });
      const door = createRealDoor({ packageId: PKG, actions, fetchImpl: impl });
      const form = mapView({ id: "new_visit", block: "form", object: "visit", submit }, { actions, objects: [VISIT_OBJECT], owner: true });
      if (form?.kind !== "form") throw new Error("expected a form");
      expect((await door.run(form.action, { data: { site: "A" } }, { view: form.view })).ok).toBe(true);
      expect(calls).toEqual([{ url: `/api/studio/apps/${PKG}/actions/${submit}`, body: { data: { site: "A" } } }]);
      expect(spy.mock.calls[0][1]?.headers).toEqual({ "Content-Type": "application/json", "X-Studio-View": "new_visit" });
    }
  });
  it("sends no view id for a row action, a board move or a dialog", async () => {
    const { impl, spy } = fakeFetch(200, { record: { id: "a", data: {} } });
    const door = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: impl });
    await door.run("close_visit", { id: "a" });
    await door.run("object:visit.update", { id: "a", data: { status: "done" } });
    await door.run("object:visit.create", { data: { site: "A" } }, {});
    expect(spy).toHaveBeenCalledTimes(3);
    for (const call of spy.mock.calls) {
      expect(call[1]?.headers).toEqual({ "Content-Type": "application/json" });
    }
  });
  it("answers a network failure with a plain sentence", async () => {
    const impl = (async () => { throw new TypeError("fetch failed: ECONNRESET"); }) as unknown as typeof fetch;
    const door = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: impl });
    const res = await door.run("object:visit.create", { data: {} });
    expect(res).toEqual({ ok: false, message: "That did not work. Try again." });
  });
  // STU-D13d: the render refusals that the member can act on keep the door's own sentence.
  // Mutation: drop the code allowlist of `mapAnswer`, and each case below reads ACTION_FAILED.
  it.each([
    [413, "render_too_large", "A PDF holds at most 500 lines, and this record has more. Make the PDF from a record with fewer lines."],
    [409, "not_published", "This app has no published version, so publish it first, then make the PDF again."],
    [409, "record_changed", "This record changed while its PDF was made, so make the PDF again."],
    [409, "app_changed", "This app was published while the PDF was made, so make the PDF again."],
  ])("keeps the sentence of a %i %s", (status, code, message) => {
    expect(mapAnswer(status, { detail: { code, message } })).toEqual({ ok: false, message });
    // No sentence, or an empty one: the plain words.
    expect(mapAnswer(status, { detail: { code, message: " " } })).toEqual({ ok: false, message: ACTION_FAILED });
    expect(mapAnswer(status, { detail: { code } })).toEqual({ ok: false, message: ACTION_FAILED });
  });
  it("answers a 429 with the busy sentence and its wait", () => {
    expect(mapAnswer(429, { detail: { code: "mcp_rate_limited", message: "x" } }, "4")).toEqual({ ok: false, message: busySentence("4") });
    expect(mapAnswer(429, {})).toEqual({ ok: false, message: busySentence(null) });
  });
  it("keeps the plain words for each other 409 and 413 code", () => {
    expect(mapAnswer(409, { detail: { code: "conflict", message: "Raw text" } })).toEqual({ ok: false, message: ACTION_FAILED });
    expect(mapAnswer(413, { detail: { code: "body_too_large", message: "Raw text" } })).toEqual({ ok: false, message: ACTION_FAILED });
    expect(mapAnswer(409, { detail: { code: "needs_connection" } })).toEqual({ ok: false, message: NEEDS_CONNECTION_SENTENCE });
  });
  it("lets a click name object:<name>.render (STU-D13d), and posts the declared id with {id, field}", async () => {
    const answer = { file: { id: "f1", name: "a.pdf", size_bytes: 10 }, record: { id: "a" } };
    const { impl, calls } = fakeFetch(200, answer);
    const actions = [...ACTIONS, { id: "make_pdf", uses: "object:visit.render" }];
    expect(verbMap(actions)["object:visit.render"]).toBe("make_pdf");
    const door = createRealDoor({ packageId: PKG, actions, fetchImpl: impl });
    expect(await door.run("object:visit.render", { id: "a", field: "pdf" })).toEqual({ ok: true, data: answer });
    expect(calls).toEqual([{ url: `/api/studio/apps/${PKG}/actions/make_pdf`, body: { id: "a", field: "pdf" } }]);
    // An app with no render action: the door says so, and sends nothing.
    const none = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: impl });
    expect(await none.run("object:visit.render", { id: "a", field: "pdf" })).toEqual({ ok: false, message: NOT_DECLARED_SENTENCE });
    expect(calls.length).toBe(1);
    // A render is never a read, and a viewer never holds it.
    expect(isReadSource("object:visit.render")).toBe(false);
    expect(readActions(actions).some((a) => a.uses === "object:visit.render")).toBe(false);
  });
  it("scopes its cache keys by the package id and ':live'", () => {
    expect(createRealDoor({ packageId: PKG, actions: ACTIONS }).scope).toBe(`${PKG}:live`);
  });
});

describe("the admin list of packages (J4)", () => {
  it("asks for the org scope and reads the gateway's admin flag", async () => {
    const row = { id: PKG, name: "Visits", status: "published", live_version: 2, owner_email: "ben@x.in", mine: false,
      action_calls: 4, action_calls_capped: false, last_error: { action: "close", outcome: "failed", at: "2026-11-11T10:00:00Z", reason: "x" } };
    const f = fakeFetch(200, { admin: true, truncated: true, packages: [row] });
    const got = await listOrgPackages(f.impl);
    expect(f.calls[0].url).toBe("/api/studio/packages?scope=org");
    expect(got.admin).toBe(true);
    expect(got.truncated).toBe(true);
    expect(got.packages[0].owner_email).toBe("ben@x.in");
    expect(got.packages[0].last_error).toEqual({ action: "close", outcome: "failed", at: "2026-11-11T10:00:00Z" });
  });
  it("a member answer holds no admin flag, so the view has no rows", async () => {
    const f = fakeFetch(200, { admin: false, packages: [{ id: PKG, name: "Mine", status: "draft", live_version: null }] });
    await expect(listOrgPackages(f.impl)).resolves.toEqual({ admin: false, packages: [], truncated: false });
    const none = fakeFetch(200, { packages: [] });
    expect((await listOrgPackages(none.impl)).admin).toBe(false);
  });
});

describe("the package routes", () => {
  it("an org outside STUDIO_ORGS gets 404, and the page reads it as off, not as an error", async () => {
    const { impl } = fakeFetch(404, { detail: "Not found" });
    await expect(listPackages(impl)).rejects.toThrow(STUDIO_OFF);
    await expect(getPackage(PKG, impl)).rejects.toThrow(STUDIO_OFF);
  });
  it("lists the packages and reads one with its declared actions and objects", async () => {
    const list = fakeFetch(200, { packages: [{ id: PKG, name: "Visits", status: "published", live_version: 2 }] });
    await expect(listPackages(list.impl)).resolves.toEqual([{ id: PKG, name: "Visits", status: "published", live_version: 2, updated_at: null, description: "", logo: "" }]);
    expect(list.calls[0].url).toBe("/api/studio/packages");
    const one = fakeFetch(200, {
      package: { id: PKG, name: "Visits", manifest: { actions: ACTIONS } },
      objects: [{ id: "o", name: "visit", label: "Visit", fields: [], rules: [] }],
    });
    const got = await getPackage(PKG, one.impl);
    expect(got.actions).toEqual(ACTIONS);
    expect(got.objects.map((o) => o.name)).toEqual(["visit"]);
    expect(one.calls[0].url).toBe(`/api/studio/packages/${PKG}`);
  });
  it("getPackage keeps the views and the pages of the manifest, and gives empty lists when it has none (AF-1)", async () => {
    const views = [{ id: "all", block: "table", object: "visit" }];
    const pages = [{ id: "main", cells: [{ view: "all" }] }];
    const full = fakeFetch(200, { package: { id: PKG, name: "Visits", manifest: { actions: ACTIONS, views, pages } }, objects: [] });
    const got = await getPackage(PKG, full.impl);
    expect(got.views).toEqual(views);
    expect(got.pages).toEqual(pages);
    const bare = fakeFetch(200, { package: { id: PKG, name: "Visits", manifest: { actions: ACTIONS } }, objects: [] });
    const none = await getPackage(PKG, bare.impl);
    expect(none.views).toEqual([]);
    expect(none.pages).toEqual([]);
  });
  it("getPackage gives the access of each manifest object, by name, and null for an open object (AF-3b)", async () => {
    const access = [{ role: "hr", read: "all" }];
    const manifest = { actions: ACTIONS, objects: [{ name: "pay", access }, { name: "note" }] };
    const got = await getPackage(PKG, fakeFetch(200, { package: { id: PKG, name: "Visits", manifest }, objects: [] }).impl);
    expect(got.objectAccess).toEqual({ pay: access, note: null });
  });
  it("getPackage puts the notes_of of the manifest on the row of the notes object (STU-D22b-2)", async () => {
    const manifest = { actions: ACTIONS, objects: [{ name: "ticket" }, { name: "comment", notes_of: "ticket" }, { name: "odd", notes_of: 3 }] };
    const rows = ["ticket", "comment", "odd"].map((name) => ({ id: name, name, label: null, fields: [], rules: [] }));
    const got = await getPackage(PKG, fakeFetch(200, { package: { id: PKG, name: "Desk", manifest }, objects: rows }).impl);
    expect(got.objects.map((o) => o.notes_of ?? null)).toEqual([null, "ticket", null]);
  });
  it("getPackage names ALL the objects of the manifest, not the published rows (REL-R4c-3)", async () => {
    // The twin of `_declared_objects` in invoke.py: each object entry of the manifest with a text name.
    // A `task` with no list verb still counts, and a published row that the manifest dropped does not.
    const manifest = { actions: ACTIONS, objects: [{ name: "visit" }, { name: "task" }, { label: "No name" }, "x", ["y"]] };
    const rows = [{ id: "o", name: "project", label: "Project", fields: [], rules: [] }];
    const got = await getPackage(PKG, fakeFetch(200, { package: { id: PKG, name: "Visits", access: "viewer", manifest }, objects: rows }).impl);
    expect(got.objectNames).toEqual(["visit", "task"]);
    const none = await getPackage(PKG, fakeFetch(200, { package: { id: PKG, name: "Visits", manifest: {} }, objects: rows }).impl);
    expect(none.objectNames).toEqual([]);
  });
  it("getPackage keeps the nav of the manifest, and gives an empty list when it has none (AF-2a)", async () => {
    const nav = [{ title: "Work", rows: [{ page: "main", icon: "Home" }] }];
    const full = fakeFetch(200, { package: { id: PKG, name: "Visits", manifest: { actions: ACTIONS, nav } }, objects: [] });
    expect((await getPackage(PKG, full.impl)).nav).toEqual(nav);
    const bare = fakeFetch(200, { package: { id: PKG, name: "Visits", manifest: { actions: ACTIONS } }, objects: [] });
    expect((await getPackage(PKG, bare.impl)).nav).toEqual([]);
    const counted = [{ title: "Work", rows: [{ page: "main", count: true }] }];
    const withCount = fakeFetch(200, { package: { id: PKG, name: "Visits", manifest: { actions: ACTIONS, nav: counted } }, objects: [] });
    expect((await getPackage(PKG, withCount.impl)).nav).toEqual(counted);
  });
  it("getPackage copies the record of a manifest object onto its row, by name (AF-5c)", async () => {
    const manifest = { actions: ACTIONS, objects: [{ name: "visit", record: { tabs: ["files", "details"] } }, { name: "note" }, { name: "odd", record: "tabs" }] };
    const objects = ["visit", "note", "odd"].map((name) => ({ id: name, name, label: name, fields: [], rules: [] }));
    const got = await getPackage(PKG, fakeFetch(200, { package: { id: PKG, name: "Visits", manifest }, objects }).impl);
    expect(got.objects.map((o) => o.record)).toEqual([{ tabs: ["files", "details"] }, undefined, undefined]);
    // The record page then draws the declared tabs, and a row with no record keeps the defaults.
    expect(recordTabs(got.objects[0], got.objects).map((t) => t.id)).toEqual(["files", "details"]);
    expect(recordTabs(got.objects[1], got.objects).map((t) => t.id)).toEqual(["details"]);
  });
  it("a package id that is no uuid makes no call", async () => {
    const { impl, spy } = fakeFetch();
    await expect(getPackage("../x", impl)).rejects.toThrow(STUDIO_OFF);
    expect(spy).not.toHaveBeenCalled();
  });
});

describe("fix round 1: the body marker, the generic 500, the rule words, the kept door", () => {
  it("a .get body carries read: true, the second guard against a re-pointed action id", async () => {
    const { impl, calls } = fakeFetch(200, { record: { id: "x", data: {} } });
    const door = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: impl });
    await door.read({ action: "object:visit.get", args: { id: "x" } });
    expect(calls[0].body).toEqual({ id: "x", read: true });
  });
  it("a .get body never loses the marker, even when the page sends a read key itself", async () => {
    const { impl, calls } = fakeFetch(200, { record: { id: "x", data: {} } });
    const door = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: impl });
    await door.read({ action: "object:visit.get", args: { id: "x", read: false } });
    expect(calls[0].body).toEqual({ id: "x", read: true });
  });
  it("a list body carries no marker, because the list takes only its own keys", async () => {
    const { impl, calls } = fakeFetch();
    const door = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: impl });
    await door.read({ action: "object:visit.list", args: { limit: 5 } });
    expect(calls[0].body).toEqual({ limit: 5 });
  });
  it("a write body never carries the marker", async () => {
    const { impl, calls } = fakeFetch();
    const door = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: impl });
    await door.run("object:visit.delete", { id: "a" });
    expect(calls[0].body).toEqual({ id: "a" });
  });
  it("a 500 with a detail.message string maps to the generic text, never the raw one", () => {
    const res = mapAnswer(500, { detail: { message: "Traceback: boom at db.py:44" } });
    expect(res).toEqual({ ok: false, message: "That did not work. Try again." });
    expect(mapAnswer(500, { detail: "raw" }).message).not.toContain("raw");
  });
  it("a rule refusal keeps only the message of the rule after the rule name", () => {
    const res = mapAnswer(422, { detail: {
      code: "rule_refused", rule: "qty_range",
      message: "Rule `qty_range` of object `visit`: Pallets must be between 0 and 500.",
    } });
    expect(res.message).toBe("Pallets must be between 0 and 500.");
    expect(readRefusal(res.data).message).toBe("Pallets must be between 0 and 500.");
    expect(ownMessage("A plain sentence.")).toBe("A plain sentence.");
    expect(ownMessage(null)).toBeNull();
  });
  it("a roll-up refusal of the parent keeps its Line 1 place in the message (STU-D17a, recorded 422)", () => {
    // The shape of `test_r8_a_rollup_range_that_breaks_refuses_the_whole_save`: the batch names Line 1.
    const res = mapAnswer(422, { detail: {
      code: "rule_refused", rule: "total_ok",
      message: "Line 1 of `ingredients`: Rule `total_ok` of object `formulation`: The lines must sum to 100 %.",
      fieldErrors: [{ field: "ingredients", message: "Line 1 of `ingredients`: Rule `total_ok` of object `formulation`: The lines must sum to 100 %." }],
    } });
    expect(res.ok).toBe(false);
    // `ownMessage` starts at ^Rule, so it cannot strip the place. The sheet does it (`sheetModel.parentRuleMessage`).
    expect(res.message).toBe("Line 1 of `ingredients`: Rule `total_ok` of object `formulation`: The lines must sum to 100 %.");
    expect(readRefusal(res.data).rule).toBe("total_ok");
    expect(ownMessage("Rule `a` of object `b`: Plain.")).toBe("Plain.");
  });
  it("keeps one door while the actions stay the same, and makes a new one when they change", () => {
    let made = 0;
    const keep = createDoorKeeper(() => { made += 1; return { scope: `d${made}`, read: async () => [], run: async () => ({ ok: true }) }; });
    const first = keep(PKG, ACTIONS);
    expect(keep(PKG, JSON.parse(JSON.stringify(ACTIONS)))).toBe(first);
    expect(made).toBe(1);
    expect(keep(PKG, [...ACTIONS].reverse())).not.toBe(first);
    expect(keep("123e4567-e89b-12d3-a456-426614174111", ACTIONS)).not.toBe(first);
  });
  it("words a wait or a network fault as a retry, and a refusal as no retry", () => {
    expect(canRetryRead(mapAnswer(503, {}).message)).toBe(true);
    expect(canRetryRead(mapAnswer(500, {}).message)).toBe(true);
    expect(canRetryRead(mapAnswer(404, { detail: "x" }).message)).toBe(false);
    expect(canRetryRead(mapAnswer(403, { detail: { code: "not_declared" } }).message)).toBe(false);
    expect(canRetryRead(mapAnswer(401, {}).message)).toBe(false);
    expect(canRetryRead(null)).toBe(true);
  });
  it("retries a request that did not arrive, in the words of each browser", () => {
    for (const s of ["Failed to fetch", "Load failed", "NetworkError when attempting to fetch resource.",
      "The network connection was lost.", "The request timed out.", busySentence(null), ACTION_FAILED]) {
      expect(canRetryRead(s), s).toBe(true);
    }
  });
  it("reads a 401 as sign-in and a 403 as forbidden, with no Retry for either", () => {
    const m = (status: number, body: unknown = {}) => mapAnswer(status, body).message;
    expect(refusalOf(m(401))).toBe("sign-in");
    for (const s of [m(403), m(403, { detail: { code: "not_declared" } }), m(403, { detail: { code: "read_only" } })]) {
      expect(refusalOf(s), String(s)).toBe("forbidden");
    }
    for (const s of [m(401), m(403)]) expect(canRetryRead(s)).toBe(false);
    for (const s of [m(404), m(422, { detail: { message: "The filter field is not known." } }), m(500), m(503), null]) {
      expect(refusalOf(s), String(s)).toBeNull();
    }
  });
  it("offers no Retry on a refusal that would fail the same way", () => {
    for (const s of [GONE_SENTENCE, NOT_DECLARED_SENTENCE, NOT_OPEN_SENTENCE, SIGN_IN_SENTENCE,
      UNPUBLISHED_SENTENCE, "The filter field is not known.", "Refused by max_len.",
      "Rule `r`: The upload failed to fetch a price."]) {
      expect(canRetryRead(s), s).toBe(false);
    }
  });
});

describe("the aggregate (STU-D4b)", () => {
  const RESULT = {
    measures: [{ op: "count", field: null }, { op: "sum", field: "fee" }],
    currencies: [null, "INR"],
    groups: [{ key: "planned", count: 2, values: [2, 12550] }],
    other: null, folded: 0,
    total: { key: null, count: 2, values: [2, 12550] },
  };

  it("an aggregate reads one row, the C2b result, from the declared id", async () => {
    const { impl, calls } = fakeFetch(200, RESULT);
    const door = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: impl });
    const rows = await door.read({ action: "object:visit.aggregate", args: { measures: [{ op: "count" }] } });
    expect(rows).toEqual([RESULT]);
    expect(calls[0]).toEqual({ url: `/api/studio/apps/${PKG}/actions/tally`, body: { measures: [{ op: "count" }] } });
  });

  it("an aggregate body holds only filter, group_by and measures, so it never matches a write", async () => {
    const { impl, calls } = fakeFetch(200, RESULT);
    const door = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: impl });
    const args = { id: "x", data: { a: 1 }, kind: "bar", group_by: { field: "status" }, filter: [] };
    await door.read({ action: "object:visit.aggregate", args });
    expect(calls[0].body).toEqual({ group_by: { field: "status" }, filter: [] });
    expect(aggregateBody(undefined)).toEqual({});
    expect([...AGGREGATE_KEYS]).toEqual(["filter", "group_by", "measures"]);
  });

  it("the keys equal AGGREGATE_INPUT_KEYS of the gateway door", () => {
    const root = "../../../../../";
    const src = readFileSync(new URL(`${root}apps/services/gateway/gateway/routes/studio/invoke.py`, import.meta.url), "utf8");
    expect(src).toContain('studio_query.aggregate_input_schema()["properties"]');
    const schema = readFileSync(new URL(`${root}packages/acb_common/acb_common/studio_query.py`, import.meta.url), "utf8")
      .replace(/\r\n/g, "\n");
    const block = /_AGGREGATE_INPUT_SCHEMA[\s\S]*?"properties": \{([\s\S]*?)\n {4}\},\n\}/.exec(schema);
    expect(block).not.toBeNull();
    const keys = [...block![1].matchAll(/^ {8}"([a-z_]+)":/gm)].map((m) => m[1]);
    expect(keys).toEqual([...AGGREGATE_KEYS]);
  });

  it("an answer that is no aggregate fails with a plain sentence", async () => {
    const { impl } = fakeFetch(200, { records: [] });
    const door = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: impl });
    await expect(door.read({ action: "object:visit.aggregate" })).rejects.toThrow("That did not work. Try again.");
  });

  it("a refused aggregate shows the sentence of the door, never the raw text", async () => {
    const { impl } = fakeFetch(422, { detail: { code: "query_op_not_allowed", message: "Field `fee` is a money field.", field: "fee" } });
    const door = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: impl });
    await expect(door.read({ action: "object:visit.aggregate" })).rejects.toThrow("Field `fee` is a money field.");
  });

  it("an aggregate the package does not declare makes no call", async () => {
    const { impl, spy } = fakeFetch(200, RESULT);
    const door = createRealDoor({ packageId: PKG, actions: ACTIONS.slice(0, 2), fetchImpl: impl });
    await expect(door.read({ action: "object:visit.aggregate" })).rejects.toThrow(/does not declare/);
    expect(spy).not.toHaveBeenCalled();
  });
});

describe("J2a: a viewer reads and writes nothing", () => {
  it("a 403 read_only has its own plain sentence, and never says the action is not open", () => {
    const res = mapAnswer(403, { detail: { code: "read_only", message: "server words" } });
    expect(res).toEqual({ ok: false, message: READ_ONLY_SENTENCE });
    expect(READ_ONLY_SENTENCE).not.toBe(NOT_OPEN_SENTENCE);
    expect(READ_ONLY_SENTENCE).toMatch(/can read/);
    expect(READ_ONLY_SENTENCE).toMatch(/owner/);
  });
  it("getPackage keeps the access: no key is the owner, viewer is a viewer", async () => {
    const owner = fakeFetch(200, { package: { id: PKG, name: "Visits", manifest: { actions: ACTIONS } }, objects: [] });
    expect((await getPackage(PKG, owner.impl)).access).toBe("owner");
    const viewer = fakeFetch(200, {
      package: { id: PKG, name: "Visits", access: "viewer", version: 1, manifest: { actions: ACTIONS } }, objects: [],
    });
    expect((await getPackage(PKG, viewer.impl)).access).toBe("viewer");
  });
  it("an access value that the page does not know reads as a viewer, so it offers no write", () => {
    expect(packageAccess({})).toBe("owner");
    expect(packageAccess({ access: "owner" })).toBe("owner");
    for (const value of ["viewer", "editor", "", null, 1]) {
      expect(packageAccess({ access: value })).toBe("viewer");
    }
  });
  it("readActions keeps the list, the get and the aggregate, and drops each write", () => {
    expect(readActions(ACTIONS).map((a) => a.id)).toEqual(["find", "peek", "tally"]);
    expect(readActions(undefined)).toEqual([]);
  });
  it("a door built on readActions sends no write to the network", async () => {
    const { impl, spy } = fakeFetch();
    const door = createRealDoor({ packageId: PKG, actions: readActions(ACTIONS), fetchImpl: impl });
    for (const verb of ["create", "update", "delete"]) {
      const res = await door.run(`object:visit.${verb}`, { id: "x", data: {} });
      expect(res.ok).toBe(false);
    }
    expect(await door.run("close_visit", {})).toEqual({ ok: false, message: NOT_OPEN_SENTENCE });
    expect(spy).not.toHaveBeenCalled();
    await door.read({ action: "object:visit.list" });
    expect(spy).toHaveBeenCalledTimes(1);
  });
});

describe("the tree read (STU-D18-2b)", () => {
  const TREE_ACTIONS = [
    { id: "parts_tree", uses: "object:part.tree" },
    { id: "change_part", uses: "object:part.update" },
  ];
  const ANSWER = {
    nodes: [
      { record: { id: "r1", data: { name: "Root", parent: null } }, level: 1, parent_id: null },
      { record: { id: "c1", data: { name: "Child", parent: { id: "r1" } } }, level: 2, parent_id: "r1" },
    ],
    truncated: false,
  };

  it("an action of the tree is a read, and a viewer keeps it", () => {
    expect(isReadSource("object:part.tree")).toBe(true);
    expect(isReadSource("object:part.trees")).toBe(false);
    expect(readActions(TREE_ACTIONS).map((a) => a.id)).toEqual(["parts_tree"]);
    expect(verbMap(TREE_ACTIONS)["object:part.tree"]).toBe("parts_tree");
  });

  it("posts the declared id with the keys of the tree body only", async () => {
    const { impl, calls } = fakeFetch(200, ANSWER);
    const door = createRealDoor({ packageId: PKG, actions: TREE_ACTIONS, fetchImpl: impl });
    await door.read({ action: "object:part.tree", args: { limit: 2000, id: "x", data: {}, filter: [], read: true } });
    expect(calls[0]).toEqual({ url: `/api/studio/apps/${PKG}/actions/parts_tree`, body: { limit: 2000 } });
    expect(treeBody({ root_id: "u", depth: 3, limit: 5, junk: 1 })).toEqual({ root_id: "u", depth: 3, limit: 5 });
    expect(treeBody(undefined)).toEqual({});
    expect([...TREE_KEYS]).toEqual(["root_id", "depth", "limit"]);
  });

  it("the keys equal TREE_INPUT_KEYS of the gateway door", () => {
    const src = readFileSync(new URL("../../../../../apps/services/gateway/gateway/routes/studio/invoke.py", import.meta.url), "utf8");
    const m = /TREE_INPUT_KEYS: frozenset\[str\] = frozenset\(\{([^}]*)\}\)/.exec(src);
    expect(m).not.toBeNull();
    const keys = [...m![1].matchAll(/"([a-z_]+)"/g)].map((x) => x[1]).sort();
    expect(keys).toEqual([...TREE_KEYS].sort());
  });

  it("maps the nodes to rows with the parent id and the level, and reads truncated", async () => {
    const { impl } = fakeFetch(200, { ...ANSWER, truncated: true });
    const door = createRealDoor({ packageId: PKG, actions: TREE_ACTIONS, fetchImpl: impl });
    const rows = await door.read({ action: "object:part.tree", args: { limit: 2000 } });
    expect(rows).toEqual([
      { name: "Root", parent: null, id: "r1", [TREE_PARENT]: null, [TREE_LEVEL]: 1 },
      { name: "Child", parent: { id: "r1" }, id: "c1", [TREE_PARENT]: "r1", [TREE_LEVEL]: 2 },
    ]);
    expect(rowsMeta(rows)).toEqual({ truncated: true });
  });

  it("an answer of a whole tree has no truncated meta", async () => {
    const { impl } = fakeFetch(200, ANSWER);
    const door = createRealDoor({ packageId: PKG, actions: TREE_ACTIONS, fetchImpl: impl });
    expect(rowsMeta(await door.read({ action: "object:part.tree" }))).toBeNull();
  });

  it("the record id wins over a data key id, and a node with no id is left out", () => {
    const rows = flattenTree({ nodes: [
      { record: { id: "n1", data: { id: "other" } }, level: 1, parent_id: null },
      { record: { data: {} }, level: 1, parent_id: null },
      "junk",
    ] });
    expect(rows?.map((r) => r.id)).toEqual(["n1"]);
  });

  it("an answer that is no tree fails with a plain sentence", async () => {
    const { impl } = fakeFetch(200, { records: [] });
    const door = createRealDoor({ packageId: PKG, actions: TREE_ACTIONS, fetchImpl: impl });
    await expect(door.read({ action: "object:part.tree" })).rejects.toThrow("That did not work. Try again.");
    expect(flattenTree(null)).toBeNull();
  });

  it("a refused tree shows the sentence of the door, and an undeclared tree makes no call", async () => {
    const refused = fakeFetch(422, { detail: { code: "query_op_not_allowed", message: "Object `part` holds no hierarchy, so it has no tree to read." } });
    const door = createRealDoor({ packageId: PKG, actions: TREE_ACTIONS, fetchImpl: refused.impl });
    await expect(door.read({ action: "object:part.tree" })).rejects.toThrow(/holds no hierarchy/);
    const none = fakeFetch();
    const bare = createRealDoor({ packageId: PKG, actions: [], fetchImpl: none.impl });
    await expect(bare.read({ action: "object:part.tree" })).rejects.toThrow(/does not declare/);
    expect(none.spy).not.toHaveBeenCalled();
  });
});

describe("STU-D19a: the real door gives no file address", () => {
  // No Studio route serves the bytes of a file yet (D24). So a live Gallery card draws its
  // placeholder. D19b gives the real door an address, after the serve route, and edits this test.
  // Mutation: give `createRealDoor` a `fileAddress`. Both tests turn red.
  it("names no file address and no file route in its source", () => {
    const src = readFileSync(new URL("./realDoor.ts", import.meta.url), "utf8");
    expect(src).not.toMatch(/fileAddress|FileAddress/);
    expect(src).not.toMatch(/\/files?\/|\/attachments\/|data:image/);
  });
  it("builds a door with no fileAddress, the read door too", () => {
    const { impl } = fakeFetch();
    expect(createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: impl }).fileAddress).toBeUndefined();
    expect(createRealDoor({ packageId: PKG, actions: readActions(ACTIONS), fetchImpl: impl }).fileAddress).toBeUndefined();
  });
});

describe("the history (STU-C4b)", () => {
  const WITH_HISTORY = [...ACTIONS, { id: "past", uses: "object:visit.history" }];
  const ANSWER = { history: [{ id: 7, op: "create", actor: "a@x.test", via_kind: null, via_id: null, changes: { title: { new: "A" } }, at: "2026-11-15T10:00:00Z" }], next: null };

  it("a history reads one row, the answer of the door, from the declared id", async () => {
    const { impl, calls } = fakeFetch(200, ANSWER);
    const door = createRealDoor({ packageId: PKG, actions: WITH_HISTORY, fetchImpl: impl });
    const rows = await door.read({ action: "object:visit.history", args: { id: "r1", after: 3 } });
    expect(rows).toEqual([ANSWER]);
    expect(calls[0]).toEqual({ url: `/api/studio/apps/${PKG}/actions/past`, body: { id: "r1", after: 3, limit: HISTORY_LIMIT } });
  });
  it("a history body holds only id, after and limit, and always a limit", async () => {
    const { impl, calls } = fakeFetch(200, ANSWER);
    const door = createRealDoor({ packageId: PKG, actions: WITH_HISTORY, fetchImpl: impl });
    await door.read({ action: "object:visit.history", args: { id: "r1", data: { a: 1 }, read: true, after: null } });
    expect(calls[0].body).toEqual({ id: "r1", limit: HISTORY_LIMIT });
    expect(historyBody({ id: "r1", limit: 5 })).toEqual({ id: "r1", limit: 5 });
    expect(Object.keys(historyBody(undefined))).toEqual(["limit"]);
    expect([...HISTORY_KEYS]).toEqual(["id", "after", "limit"]);
  });
  it("the keys equal HISTORY_INPUT_KEYS of the gateway door", () => {
    const src = readFileSync(new URL("../../../../../apps/services/gateway/gateway/routes/studio/invoke.py", import.meta.url), "utf8");
    const m = /HISTORY_INPUT_KEYS[^=]*=\s*frozenset\(\{([^}]*)\}\)/.exec(src);
    expect(m).not.toBeNull();
    expect([...m![1].matchAll(/"([a-z_]+)"/g)].map((x) => x[1]).sort()).toEqual([...HISTORY_KEYS].sort());
  });
  it("a history the package does not declare makes no call", async () => {
    const { impl, spy } = fakeFetch();
    const door = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: impl });
    await expect(door.read({ action: "object:visit.history", args: { id: "r1" } })).rejects.toThrow(/does not declare/);
    expect(spy).not.toHaveBeenCalled();
  });
  it("a viewer door keeps the history read and drops each write", () => {
    expect(readActions(WITH_HISTORY).map((a) => a.id)).toContain("past");
    expect(readActions(WITH_HISTORY).map((a) => a.id)).not.toContain("remove");
  });
  it("an answer that is no history fails with a plain sentence", async () => {
    const { impl } = fakeFetch(200, { records: [] });
    const door = createRealDoor({ packageId: PKG, actions: WITH_HISTORY, fetchImpl: impl });
    await expect(door.read({ action: "object:visit.history", args: { id: "r1" } })).rejects.toThrow("That did not work. Try again.");
  });
  it("a 404 shows the gone sentence", async () => {
    const { impl } = fakeFetch(404, { detail: { code: "not_found" } });
    const door = createRealDoor({ packageId: PKG, actions: WITH_HISTORY, fetchImpl: impl });
    await expect(door.read({ action: "object:visit.history", args: { id: "r1" } })).rejects.toThrow(/gone/);
  });
});

describe("the runs (STU-D22c-2)", () => {
  const WITH_RUNS = [...ACTIONS, { id: "ran", uses: "object:visit.runs" }];
  const ANSWER = { runs: [{ id: "run-1", workflow_name: "Notify", status: "succeeded", trigger: "updated", started_at: "2026-11-15T10:00:00Z", finished_at: "2026-11-15T10:00:01Z" }], next: null };

  it("a runs read reads one row, the answer of the door, from the declared id", async () => {
    const { impl, calls } = fakeFetch(200, ANSWER);
    const door = createRealDoor({ packageId: PKG, actions: WITH_RUNS, fetchImpl: impl });
    expect(isReadSource("object:visit.runs")).toBe(true);
    const rows = await door.read({ action: "object:visit.runs", args: { id: "r1", after: "run-0" } });
    expect(rows).toEqual([ANSWER]);
    expect(calls[0]).toEqual({ url: `/api/studio/apps/${PKG}/actions/ran`, body: { id: "r1", after: "run-0", limit: RUNS_LIMIT } });
  });
  it("a runs body holds only id, after and limit, and always a limit", async () => {
    const { impl, calls } = fakeFetch(200, ANSWER);
    const door = createRealDoor({ packageId: PKG, actions: WITH_RUNS, fetchImpl: impl });
    await door.read({ action: "object:visit.runs", args: { id: "r1", data: { a: 1 }, read: true, after: null } });
    expect(calls[0].body).toEqual({ id: "r1", limit: RUNS_LIMIT });
    expect(runsBody({ id: "r1", limit: 5 })).toEqual({ id: "r1", limit: 5 });
    expect(Object.keys(runsBody(undefined))).toEqual(["limit"]);
    expect([...RUNS_KEYS]).toEqual(["id", "after", "limit"]);
    expect(RUNS_LIMIT).toBeLessThanOrEqual(50);
  });
  it("the keys equal RUNS_INPUT_KEYS of the gateway door", () => {
    const src = readFileSync(new URL("../../../../../apps/services/gateway/gateway/routes/studio/invoke.py", import.meta.url), "utf8");
    const m = /RUNS_INPUT_KEYS[^=]*=\s*frozenset\(\{([^}]*)\}\)/.exec(src);
    expect(m).not.toBeNull();
    expect([...m![1].matchAll(/"([a-z_]+)"/g)].map((x) => x[1]).sort()).toEqual([...RUNS_KEYS].sort());
  });
  it("a runs read that the package does not declare makes no call", async () => {
    const { impl, spy } = fakeFetch();
    const door = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: impl });
    await expect(door.read({ action: "object:visit.runs", args: { id: "r1" } })).rejects.toThrow(/does not declare/);
    expect(spy).not.toHaveBeenCalled();
  });
  it("a viewer door keeps the runs read, and the verb map holds it", () => {
    expect(readActions(WITH_RUNS).map((a) => a.id)).toContain("ran");
    expect(verbMap(WITH_RUNS)["object:visit.runs"]).toBe("ran");
  });
  it("an answer that is no runs list fails with a plain sentence", async () => {
    const { impl } = fakeFetch(200, { history: [] });
    const door = createRealDoor({ packageId: PKG, actions: WITH_RUNS, fetchImpl: impl });
    await expect(door.read({ action: "object:visit.runs", args: { id: "r1" } })).rejects.toThrow("That did not work. Try again.");
  });
});

describe("STU-D14b-1: the rows keep who and when as record meta", () => {
  const META_ACTIONS = [
    { id: "find", uses: "object:step.list" },
    { id: "peek", uses: "object:step.get" },
    { id: "steps_tree", uses: "object:step.tree" },
  ];
  const BY = "asha@example.com";
  const AT = "2026-11-15T10:20:00Z";
  // A data key of the same name is a value that a member typed. It must never win.
  const REC = { id: "s1", data: { title: "Fit", done: true, updated_by: "spoof@example.com", updated_at: "1999-01-01T00:00:00Z" }, updated_by: BY, updated_at: AT };
  const door = (body: unknown) => createRealDoor({ packageId: PKG, actions: META_ACTIONS, fetchImpl: fakeFetch(200, body).impl });

  it("a list answer gives rows whose meta holds both values", async () => {
    const rows = await door({ records: [REC], total: 1 }).read({ action: "object:step.list" });
    expect(recordMeta(rows[0])).toEqual({ updated_by: BY, updated_at: AT });
  });

  it("a get answer gives a row whose meta holds both values", async () => {
    const rows = await door({ record: REC }).read({ action: "object:step.get", args: { id: "s1" } });
    expect(recordMeta(rows[0])).toEqual({ updated_by: BY, updated_at: AT });
  });

  it("a tree answer gives rows whose meta holds both values", async () => {
    const rows = await door({ nodes: [{ record: REC, level: 1, parent_id: null }], truncated: false })
      .read({ action: "object:step.tree" });
    expect(recordMeta(rows[0])).toEqual({ updated_by: BY, updated_at: AT });
  });

  it("the data value of the record never wins over the meta", () => {
    for (const row of [flattenRecords({ records: [REC] })![0], flattenTree({ nodes: [{ record: REC }] })![0]]) {
      expect(recordMeta(row)).toEqual({ updated_by: BY, updated_at: AT });
      expect(signedLine(row)).toBe("Signed by asha@example.com at 2026-11-15 10:20 UTC");
    }
  });

  it("a record with no stamp still gets a meta of nulls, so a data key cannot stand in", () => {
    const row = flattenRecords({ records: [{ id: "s2", data: { done: true, updated_by: "spoof@example.com", updated_at: AT } }] })![0];
    expect(recordMeta(row)).toEqual({ updated_by: null, updated_at: null });
    expect(signedLine(row)).toBeNull();
  });

  it("a spread row, Object.keys and JSON hold no meta key", () => {
    const row = flattenRecords({ records: [{ ...REC, data: { title: "Fit" } }] })![0];
    expect(Object.keys(row).sort()).toEqual(["id", "title"]);
    expect(Object.getOwnPropertySymbols({ ...row })).toEqual([]);
    expect(recordMeta({ ...row })).toBeNull();
    expect(JSON.parse(JSON.stringify(row))).toEqual({ id: "s1", title: "Fit" });
    const node = flattenTree({ nodes: [{ record: { ...REC, data: {} }, level: 1, parent_id: null }] })![0];
    expect(Object.keys({ ...node }).sort()).toEqual(["__level", "__parent", "id"]);
  });
});

// STU-L1c D3 (done-when 3). Mutations, each turns a named case red:
//   - let `ask` take a declared id or `render` -> "refuses a declared id, a render and a read".
//   - drop `ask=1` from the query -> "posts ask=1".
//   - send the args in a spend -> "a spend posts no body".
describe("the ask and the spend of a custom screen (STU-L1c D3)", () => {
  const RID = "0b9f1c2e-6a4d-4e8f-9b1a-2c3d4e5f6a7b";
  const ASK_ACTIONS = [
    ...ACTIONS,
    { id: "pdf", uses: "object:visit.render" },
    { id: "ping", uses: "crm.list_deals" },
  ];

  it("posts ask=1 with the body, and maps a 202 to a request that waits", async () => {
    const { impl, spy } = fakeFetch(202, { state: "awaiting", request_id: RID, expires_at: "2026-12-06T00:00:00Z" });
    const door = createRealDoor({ packageId: PKG, actions: ASK_ACTIONS, fetchImpl: impl });
    const got = await door.ask!("object:visit.create", { data: { site: "A" } });
    expect(got).toEqual({ state: "awaiting", requestId: RID, expiresAt: "2026-12-06T00:00:00Z" });
    expect(String(spy.mock.calls[0][0])).toBe(`/api/studio/apps/${PKG}/actions/add?ask=1`);
    expect(spy.mock.calls[0][1]?.body).toBe(JSON.stringify({ data: { site: "A" } }));
    // No view header, so the BFF has no view to sign.
    expect(spy.mock.calls[0][1]?.headers).toEqual({ "Content-Type": "application/json" });
    for (const [verb, id] of [["update", "change"], ["delete", "remove"]]) {
      await door.ask!(`object:visit.${verb}`, { id: "a" });
      expect(String(spy.mock.calls.at(-1)?.[0])).toBe(`/api/studio/apps/${PKG}/actions/${id}?ask=1`);
    }
  });

  it("refuses a declared id, a render, a read and a door op with no network call (H2)", async () => {
    const { impl, spy } = fakeFetch(202, { request_id: RID });
    const door = createRealDoor({ packageId: PKG, actions: ASK_ACTIONS, fetchImpl: impl });
    for (const action of ["add", "ping", "pdf", "object:visit.render", "object:visit.list", "object:visit.get",
      "crm.list_deals", "object:Visit.create", "", 7 as unknown as string]) {
      const got = await door.ask!(action, {});
      expect(got).toMatchObject({ ok: false, message: NOT_OPEN_SENTENCE, status: 0 });
      const spent = await door.spend!(action, RID);
      expect(spent).toMatchObject({ ok: false, status: 0 });
    }
    // A write verb that the package does not declare.
    const none = createRealDoor({ packageId: PKG, actions: [], fetchImpl: impl });
    expect(await none.ask!("object:visit.create", {})).toMatchObject({ ok: false, message: NOT_DECLARED_SENTENCE, status: 0 });
    expect(spy).not.toHaveBeenCalled();
  });

  it("maps each other status through mapAnswer, with the status and the code", async () => {
    const cases: [number, unknown, string][] = [
      [403, { detail: { code: "approval_required", message: "send ask=1" } }, APPROVAL_SENTENCE],
      [403, { detail: { code: "read_only" } }, READ_ONLY_SENTENCE],
      [409, { detail: { code: "request_spent", message: "send ask=1" } }, ACTION_FAILED],
      [401, {}, SIGN_IN_SENTENCE],
    ];
    for (const [status, body, message] of cases) {
      const { impl } = fakeFetch(status, body);
      const door = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: impl });
      const got = await door.ask!("object:visit.create", { data: {} });
      const code = (body as { detail?: { code?: string } }).detail?.code;
      expect(got).toEqual({ ...mapAnswer(status, body), status, ...(code ? { code } : {}) });
      expect(got).toMatchObject({ ok: false, message });
    }
    // A 202 with no request id is a fault, never a card.
    const { impl } = fakeFetch(202, { state: "awaiting" });
    const door = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: impl });
    expect(await door.ask!("object:visit.create", {})).toEqual({ ok: false, message: ACTION_FAILED, status: 202 });
    // A network fault.
    const down = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: (async () => { throw new Error("down"); }) as unknown as typeof fetch });
    expect(await down.ask!("object:visit.create", {})).toEqual({ ok: false, message: ACTION_FAILED, status: 0 });
  });

  it("a spend posts no body with request_id, and answers the write", async () => {
    const { impl, spy } = fakeFetch(200, { record: { id: "r1", data: { site: "A" } } });
    const door = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: impl });
    const got = await door.spend!("object:visit.create", RID);
    expect(got).toEqual({ ok: true, data: { record: { id: "r1", data: { site: "A" } } }, status: 200 });
    expect(String(spy.mock.calls[0][0])).toBe(`/api/studio/apps/${PKG}/actions/add?request_id=${RID}`);
    expect(spy.mock.calls[0][1]?.body).toBeUndefined();
    expect(spy.mock.calls[0][1]?.headers).toEqual({});
    // A request id that is not a UUID makes no call.
    for (const bad of ["x", `${RID}&ask=1`, RID.toUpperCase(), ""]) {
      expect(await door.spend!("object:visit.create", bad)).toMatchObject({ ok: false, status: 0 });
    }
    expect(spy).toHaveBeenCalledTimes(1);
  });
});

describe("the live preview door (STU-I11b)", () => {
  const LIVE_ACTIONS = [
    { id: "issues", uses: "mcp:github.list_issues" },
    { id: "filled", uses: "mcp:github.list_prs", set: { state: "open" } },
    { id: "find", uses: "object:visit.list" },
    { id: "push", uses: "integration:zoho.push" },
  ];
  const LIVE = { preview: true, result: { items: [1, 2] }, truncated: true, live_from: { server: "github", fetched_at: "2026-12-07T00:00:00+00:00" } };
  function make(status = 200, body: unknown = LIVE, headers: Record<string, string> = {}, packageId = PKG) {
    const f = fakeFetch(status, body, headers);
    const base = {
      scope: "sample-frame:p:h", sample: true,
      read: vi.fn(async () => [{ id: "s1" }]),
      run: vi.fn(async () => ({ ok: false, message: "This is a sample. Nothing is saved." })),
    };
    const onLive = vi.fn();
    const onNotLive = vi.fn();
    const door = createLivePreviewDoor({ packageId, actions: LIVE_ACTIONS, base, onLive, onNotLive, fetchImpl: f.impl });
    return { ...f, base, onLive, onNotLive, door };
  }

  it("posts a declared mcp read with preview=1, and gives one row and the line", async () => {
    const { door, spy, calls, onLive, base } = make();
    expect(await door.read({ action: "mcp:github.list_issues", args: { state: "open" } }))
      .toEqual([{ result: { items: [1, 2] }, truncated: true }]);
    expect(calls).toEqual([{ url: `/api/studio/apps/${PKG}/actions/issues?preview=1`, body: { state: "open" } }]);
    expect(spy.mock.calls[0][1]?.method).toBe("POST");
    // No view header, so the BFF signs no view.
    expect(spy.mock.calls[0][1]?.headers).toEqual({ "Content-Type": "application/json" });
    expect(onLive).toHaveBeenCalledTimes(1);
    expect(onLive).toHaveBeenCalledWith("github");
    expect(base.read).not.toHaveBeenCalled();
    await door.read({ action: "mcp:github.list_issues" });
    expect(calls[1].body).toEqual({});
    for (const c of calls) expect(c.url).toMatch(/\?preview=1$/);
  });

  it("is a sample door with its own scope, and has no ask, spend or file address", () => {
    const { door } = make();
    expect(door.scope).toBe("sample-frame:p:h:live");
    expect(door.sample).toBe(true);
    expect(door.ask).toBeUndefined();
    expect(door.spend).toBeUndefined();
    expect(door.fileAddress).toBeUndefined();
  });

  it("sends no run and no other source: each goes to the refusing door", async () => {
    const { door, spy, base, onLive } = make();
    for (const action of ["mcp:github.list_issues", "issues", "object:visit.create", "logic:close"]) {
      expect(await door.run(action, { id: "a" }), action).toEqual({ ok: false, message: "This is a sample. Nothing is saved." });
    }
    for (const action of [
      "object:visit.list", "integration:zoho.push", "issues", "mcp:github.list_prs", "mcp:github.other_tool",
      "mcp:gitlab.list_issues", "logic:close", "workflow:123e4567-e89b-12d3-a456-426614174000", "manifest:x",
      "mcp:github.list_issues ", "mcp:GitHub.list_issues",
    ]) {
      expect(await door.read({ action }), action).toEqual([{ id: "s1" }]);
    }
    expect(base.run).toHaveBeenCalledTimes(4);
    expect(spy).not.toHaveBeenCalled();
    expect(onLive).not.toHaveBeenCalled();
  });

  it("sends nothing for a package id that is not a uuid", async () => {
    const { door, spy } = make(200, LIVE, {}, "shop-jobs");
    expect(await door.read({ action: "mcp:github.list_issues" })).toEqual([{ id: "s1" }]);
    expect(spy).not.toHaveBeenCalled();
  });

  it("a 200 with no live_from gives no row and no line", async () => {
    for (const body of [{ simulated: true, preview: true }, { live_from: { server: 7 } }, { live_from: "github" }, [], "x"]) {
      const { door, onLive } = make(200, body);
      expect(await door.read({ action: "mcp:github.list_issues" }), JSON.stringify(body)).toEqual([]);
      expect(onLive).not.toHaveBeenCalled();
    }
  });

  it("a 403 source_not_open gives no row and no line (the flag off)", async () => {
    const { door, onLive } = make(403, { detail: { code: "source_not_open", message: "x" } });
    expect(await door.read({ action: "mcp:github.list_issues" })).toEqual([]);
    expect(onLive).not.toHaveBeenCalled();
  });

  it("each other refusal throws a plain sentence, and shows no line", async () => {
    const cases: Array<[number, unknown, Record<string, string>, string]> = [
      [409, { detail: { code: "needs_connection", provider: "mcp:github" } }, {}, NEEDS_CONNECTION_SENTENCE],
      [429, { detail: { code: "mcp_rate_limited" } }, { "Retry-After": "7" }, busySentence("7")],
      [503, { detail: { code: "mcp_cache_unavailable" } }, {}, busySentence(null)],
      [502, { detail: { code: "mcp_tool_error", message: "raw server text" } }, {}, ACTION_FAILED],
      [422, { detail: { code: "bad_args", message: "The input is not valid." } }, {}, "The input is not valid."],
      [403, { detail: { code: "not_in_catalog" } }, {}, NOT_OPEN_SENTENCE],
      [500, "not json", {}, ACTION_FAILED],
    ];
    for (const [status, body, headers, sentence] of cases) {
      const { door, onLive } = make(status, body, headers);
      const err = await door.read({ action: "mcp:github.list_issues" }).catch((e: unknown) => e);
      expect(err, String(status)).toBeInstanceOf(DoorReadError);
      expect((err as DoorReadError).message, String(status)).toBe(sentence);
      expect((err as DoorReadError).status).toBe(status);
      expect((err as DoorReadError).message).not.toContain("raw server text");
      expect(onLive).not.toHaveBeenCalled();
    }
  });

  it("a network fault throws the plain sentence with status 0", async () => {
    const base = { scope: "s", read: vi.fn(async () => []), run: vi.fn(async () => ({ ok: false })) };
    const door = createLivePreviewDoor({
      packageId: PKG, actions: LIVE_ACTIONS, base, onLive: () => {},
      fetchImpl: (async () => { throw new TypeError("offline"); }) as unknown as typeof fetch,
    });
    const err = await door.read({ action: "mcp:github.list_issues" }).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(DoorReadError);
    expect((err as DoorReadError).message).toBe(ACTION_FAILED);
    expect((err as DoorReadError).status).toBe(0);
  });

  it("a 200 whose live_from server is not the server of the source gives no row and no line (I11b-1)", async () => {
    const { door, onLive } = make(200, { ...LIVE, live_from: { server: "slack", fetched_at: "x" } });
    expect(await door.read({ action: "mcp:github.list_issues" })).toEqual([]);
    expect(onLive).not.toHaveBeenCalled();
  });

  it("a failed read and an empty read of a declared mcp read call onNotLive (I11b-1)", async () => {
    const m502 = make(502, { detail: { code: "mcp_tool_error" } });
    await m502.door.read({ action: "mcp:github.list_issues" }).catch(() => {});
    expect(m502.onNotLive).toHaveBeenCalledTimes(1);
    expect(m502.onNotLive).toHaveBeenCalledWith("github");
    const m403 = make(403, { detail: { code: "source_not_open", message: "x" } });
    expect(await m403.door.read({ action: "mcp:github.list_issues" })).toEqual([]);
    expect(m403.onNotLive).toHaveBeenCalledTimes(1);
    expect(m403.onNotLive).toHaveBeenCalledWith("github");
    const ok = make();
    await ok.door.read({ action: "mcp:github.list_issues" });
    expect(ok.onNotLive).not.toHaveBeenCalled();
  });

  it("a read that does not go to the network does not call onNotLive (I11b-1)", async () => {
    const { door, onNotLive, spy } = make();
    for (const action of ["object:visit.list", "mcp:gitlab.list_issues", "mcp:github.list_prs", "issues"]) await door.read({ action });
    expect(spy).not.toHaveBeenCalled();
    expect(onNotLive).not.toHaveBeenCalled();
  });

  it("the source of the door holds preview=1 and no PUT, PATCH or DELETE", () => {
    const src = readFileSync(new URL("./realDoor.ts", import.meta.url), "utf8").replace(/\r\n/g, "\n");
    const start = src.indexOf("export function createLivePreviewDoor(");
    const body = src.slice(start, src.indexOf("\n}\n", start));
    expect(start).toBeGreaterThan(0);
    expect(body).toContain('+ "?preview=1"');
    expect(body).not.toMatch(/PUT|PATCH|DELETE/);
    expect(body.match(/fetchImpl\(/g)).toHaveLength(1);
  });
});

// STU-CF-R3 A1 and B1 (task 5549). The host of the screen SDK on the real door.
// Mutation: give `viewerOf` each key of the answer -> "the viewer holds four keys and no id" turns red.
// Mutation: let `core` post an id that the manifest does not declare -> "a core read posts only" turns red.
describe("the screen SDK host (STU-CF-R3)", () => {
  const CORE_ACTIONS = [...ACTIONS, { id: "deals", uses: "core:crm.deals.list" }, { id: "task", uses: "core:projects.tasks.get" }];

  it("the viewer holds four keys and no id, from the session read", async () => {
    const { impl, calls } = fakeFetch(200, { name: "Ana", email: "ana@acme.test", role: "employee", org_name: "Acme", organization_id: "o1", user_id: "u1" });
    const door = createRealDoor({ packageId: PKG, actions: CORE_ACTIONS, fetchImpl: impl });
    expect(await door.sdk?.me()).toEqual({ name: "Ana", email: "ana@acme.test", role: "employee", org_name: "Acme" });
    expect(await door.sdk?.me()).toEqual({ name: "Ana", email: "ana@acme.test", role: "employee", org_name: "Acme" });
    expect(calls.map((c) => c.url)).toEqual(["/api/studio/screen/me"]);
  });

  it("a 404 of the session read means the screen SDK is off", async () => {
    const { impl } = fakeFetch(404, { detail: "Not found" });
    const door = createRealDoor({ packageId: PKG, actions: CORE_ACTIONS, fetchImpl: impl });
    expect(await door.sdk?.me()).toBeNull();
  });

  it("a failed session read throws, and the next call reads again", async () => {
    const { impl, calls } = fakeFetch(503, { detail: "busy" });
    const door = createRealDoor({ packageId: PKG, actions: CORE_ACTIONS, fetchImpl: impl });
    await expect(door.sdk?.me()).rejects.toBeInstanceOf(DoorReadError);
    await expect(door.sdk?.me()).rejects.toBeInstanceOf(DoorReadError);
    expect(calls).toHaveLength(2);
  });

  it("a core read posts only to the declared action of its uses", async () => {
    const { impl, calls } = fakeFetch(200, { result: { rows: [{ id: "d1" }] }, truncated: false });
    const door = createRealDoor({ packageId: PKG, actions: CORE_ACTIONS, fetchImpl: impl });
    expect(await door.sdk?.core("core:crm.deals.list", { owner: "me" })).toEqual({ result: { rows: [{ id: "d1" }] }, truncated: false });
    expect(calls).toEqual([{ url: `/api/studio/apps/${PKG}/actions/deals`, body: { owner: "me" } }]);
    await expect(door.sdk?.core("core:crm.contacts.list", {})).rejects.toMatchObject({ message: NOT_DECLARED_SENTENCE });
    await expect(door.sdk?.core("object:visit.create", {})).rejects.toMatchObject({ message: NOT_OPEN_SENTENCE });
    expect(calls).toHaveLength(1);
  });

  it("a refusal of a core read keeps its status", async () => {
    const { impl } = fakeFetch(403, { detail: { code: "not_in_catalog", message: "no" } });
    const door = createRealDoor({ packageId: PKG, actions: CORE_ACTIONS, fetchImpl: impl });
    await expect(door.sdk?.core("core:projects.tasks.get", { task_id: "t1" })).rejects.toMatchObject({ status: 403 });
  });

  it("a viewer keeps the core reads, and no write", () => {
    expect(readActions(CORE_ACTIONS).map((a) => a.id)).toEqual(["find", "peek", "tally", "deals", "task"]);
  });
});

// STU-CF-R3 A2 (task 5549). The direct writes of a screen on the real door.
// Mutation: post an op whose verb the manifest does not declare -> "a write maps each op" turns red.
// Mutation: drop the index of a refusal -> "a refusal keeps the index of its op" turns red.
describe("the screen writes host (STU-CF-R3 A2)", () => {
  it("a write maps each op to its declared plain action, and posts ONE body to the screen route", async () => {
    const { impl, calls } = fakeFetch(200, { writes: [{ object: "visit", op: "update", id: "v1" }, { object: "visit", op: "create", id: "n1" }] });
    const door = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: impl });
    const out = await door.sdk?.write?.([
      { object: "visit", verb: "update", id: "v1", data: { status: "ok" } },
      { object: "visit", verb: "create", data: { site: "A" } },
      { object: "visit", verb: "delete", id: "v2" },
    ]);
    expect(calls).toEqual([{ url: screenWritesUrl(PKG), body: { ops: [
      { action: "change", id: "v1", data: { status: "ok" } },
      { action: "add", data: { site: "A" } },
      { action: "remove", id: "v2" },
    ] } }]);
    expect(screenWritesUrl(PKG)).toBe(`/api/studio/apps/${PKG}/screen/writes`);
    expect(out?.writes).toEqual([{ object: "visit", op: "update", id: "v1" }, { object: "visit", op: "create", id: "n1" }]);
  });

  it("an op with no declared action, or a batch past the cap, reaches no network", async () => {
    const { impl, calls } = fakeFetch(200, { writes: [] });
    const door = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: impl });
    await expect(door.sdk?.write?.([{ object: "visit", verb: "update", id: "v1" }, { object: "other", verb: "update", id: "x" }]))
      .rejects.toMatchObject({ message: NOT_DECLARED_SENTENCE, index: 1 });
    const many = Array.from({ length: SCREEN_BATCH_MAX + 1 }, () => ({ object: "visit", verb: "delete" as const, id: "v1" }));
    await expect(door.sdk?.write?.(many)).rejects.toMatchObject({ message: BATCH_SIZE_SENTENCE });
    await expect(door.sdk?.write?.([])).rejects.toMatchObject({ message: BATCH_SIZE_SENTENCE });
    expect(SCREEN_BATCH_MAX).toBe(50);
    expect(calls).toEqual([]);
    // A viewer's door holds the reads only, so each write stops here.
    const viewer = createRealDoor({ packageId: PKG, actions: readActions(ACTIONS), fetchImpl: impl });
    await expect(viewer.sdk?.write?.([{ object: "visit", verb: "update", id: "v1" }])).rejects.toMatchObject({ index: 0 });
    expect(calls).toEqual([]);
  });

  it("a refusal keeps the index of its op and the sentence of the door", async () => {
    const { impl } = fakeFetch(422, { detail: { code: "field_invalid", message: "Field `site` is too long.", index: 7 } });
    const door = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: impl });
    await expect(door.sdk?.write?.([{ object: "visit", verb: "update", id: "v1", data: {} }]))
      .rejects.toMatchObject({ name: "DoorReadError", status: 422, index: 7, message: "Field `site` is too long." });
    const ro = fakeFetch(403, { detail: { code: "read_only", message: "no" } });
    const viewer = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: ro.impl });
    await expect(viewer.sdk?.write?.([{ object: "visit", verb: "delete", id: "v1" }]))
      .rejects.toMatchObject({ status: 403, message: READ_ONLY_SENTENCE });
  });
});

// STU-CF-R3 B2 (task 5549). The core writes of a screen on the real door.
// Mutation: let `readActions` keep a core write -> "a viewer's door holds no core write" turns red.
// Mutation: pass the text of the app for a 4xx -> "a refusal of a core write is one fixed sentence" turns red.
// Mutation: map a 504 to the sentence of mapAnswer -> "a refusal of a core write is one fixed sentence" turns red.
describe("the core writes host (STU-CF-R3 B2)", () => {
  const CORE = [...ACTIONS,
    { id: "deals", uses: "core:crm.deals.list" },
    { id: "deal_edit", uses: "core:crm.deals.update" },
    { id: "task_add", uses: "core:projects.tasks.create" },
    { id: "task_set", uses: "core:projects.tasks.update", set: { status: "done" } }];

  it("a core write posts {id, values} to its declared action, with no ask", async () => {
    const { impl, calls } = fakeFetch(200, { result: { id: "d1", next_step: "Call" }, truncated: false });
    const door = createRealDoor({ packageId: PKG, actions: CORE, fetchImpl: impl });
    expect(await door.sdk?.coreWrite?.("core:crm.deals.update", { id: "d1", values: { next_step: "Call" } }))
      .toEqual({ result: { id: "d1", next_step: "Call" }, truncated: false });
    await door.sdk?.coreWrite?.("core:projects.tasks.create", { values: { title: "Ring" } });
    expect(calls).toEqual([
      { url: `/api/studio/apps/${PKG}/actions/deal_edit`, body: { id: "d1", values: { next_step: "Call" } } },
      { url: `/api/studio/apps/${PKG}/actions/task_add`, body: { values: { title: "Ring" } } },
    ]);
    // No ask marker, so the BFF signs the proof of a direct call.
    expect(calls.every((c) => !c.url.includes("?"))).toBe(true);
  });

  it("an undeclared write, an action with a set, and a read reach no network", async () => {
    const { impl, calls } = fakeFetch(200, {});
    const door = createRealDoor({ packageId: PKG, actions: CORE, fetchImpl: impl });
    await expect(door.sdk?.coreWrite?.("core:crm.contacts.update", { id: "c1", values: {} }))
      .rejects.toMatchObject({ message: NOT_DECLARED_SENTENCE });
    await expect(door.sdk?.coreWrite?.("core:projects.tasks.update", { id: "t1", values: {} }))
      .rejects.toMatchObject({ message: NOT_DECLARED_SENTENCE });
    await expect(door.sdk?.coreWrite?.("core:crm.deals.list", { values: {} })).rejects.toMatchObject({ message: NOT_OPEN_SENTENCE });
    await expect(door.sdk?.coreWrite?.("core:crm.deals.delete", { id: "d1", values: {} })).rejects.toMatchObject({ message: NOT_OPEN_SENTENCE });
    // A core read never posts a write action.
    await expect(door.sdk?.core("core:crm.deals.update", {})).rejects.toMatchObject({ message: NOT_OPEN_SENTENCE });
    expect(calls).toEqual([]);
    expect(coreMap(CORE)).toEqual({ "core:crm.deals.list": "deals", "core:crm.deals.update": "deal_edit", "core:projects.tasks.create": "task_add" });
  });

  it("a core write whose fetch throws may have saved", async () => {
    const impl = (async () => { throw new TypeError("network"); }) as unknown as typeof fetch;
    const door = createRealDoor({ packageId: PKG, actions: CORE, fetchImpl: impl });
    await expect(door.sdk?.coreWrite?.("core:projects.tasks.create", { values: { title: "x" } }))
      .rejects.toMatchObject({ status: 0, message: CORE_UNKNOWN_SENTENCE });
    expect(CORE_UNKNOWN_SENTENCE).toBe("The app did not answer in time. The change may have saved. Reload before you try again.");
  });

  it("a viewer's door holds no core write", async () => {
    expect(readActions(CORE).map((a) => a.id)).toEqual(["find", "peek", "tally", "deals"]);
    const { impl, calls } = fakeFetch(200, {});
    const viewer = createRealDoor({ packageId: PKG, actions: readActions(CORE), fetchImpl: impl });
    await expect(viewer.sdk?.coreWrite?.("core:crm.deals.update", { id: "d1", values: {} }))
      .rejects.toMatchObject({ message: NOT_DECLARED_SENTENCE });
    expect(calls).toEqual([]);
  });

  it("a refusal of a core write is one fixed sentence, with no data of the app", async () => {
    const cases: [number, unknown, string][] = [
      [403, { detail: { code: "app_refused", message: "x" } }, CORE_REFUSED_SENTENCE],
      [404, { detail: { code: "app_refused", message: "x" } }, GONE_SENTENCE],
      [412, { detail: { code: "app_refused", current: { name: "Alpha secret" } } }, CORE_REFUSED_SENTENCE],
      [422, { detail: { code: "bad_args", field: "owner_email" } }, CORE_ARGS_SENTENCE],
      [422, { detail: "Alpha secret is too long" }, CORE_REFUSED_SENTENCE],
      [409, { detail: { code: "mirrored_record", message: "Alpha secret" } }, CORE_REFUSED_SENTENCE],
      [403, { detail: { code: "read_only", message: "no" } }, READ_ONLY_SENTENCE],
      [403, { detail: { code: "approval_required", message: "no" } }, APPROVAL_SENTENCE],
      [403, { detail: { code: "source_not_open", message: "no" } }, NOT_OPEN_SENTENCE],
      [503, { detail: { code: "write_unknown", message: "x" } }, CORE_UNKNOWN_SENTENCE],
      [504, { detail: "Alpha secret gateway" }, CORE_UNKNOWN_SENTENCE],
      [502, {}, CORE_UNKNOWN_SENTENCE],
    ];
    for (const [status, body, said] of cases) {
      expect(coreWriteRefusal(status, body)).toBe(said);
      const { impl } = fakeFetch(status, body);
      const door = createRealDoor({ packageId: PKG, actions: CORE, fetchImpl: impl });
      const err = await door.sdk?.coreWrite?.("core:crm.deals.update", { id: "d1", values: {} }).catch((e: unknown) => e);
      expect(err).toMatchObject({ name: "DoorReadError", status, message: said });
      expect(String((err as Error).message)).not.toContain("Alpha");
    }
  });
});

// STU-CF-R3 C (task 5549). `cc.ai.complete` of a screen on the real door.
// Mutation: send a `model` key in the body -> "the AI call posts the prompt, the data and the cap only" turns red.
// Mutation: map a 402 to the sentence of mapAnswer -> "each refusal of the AI is one fixed sentence" turns red.
describe("the AI host (STU-CF-R3 C)", () => {
  it("the AI call posts the prompt, the data and the cap only, to the screen AI route", async () => {
    const { impl, calls } = fakeFetch(200, { text: "Two visits are open.", usage: { tokens_in: 90, tokens_out: 12 } });
    const door = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: impl });
    const out = await door.sdk?.ai?.({ prompt: "Sum up", data: [{ site: "A" }], max_tokens: 100 });
    expect(out).toEqual({ text: "Two visits are open.", usage: { tokens_in: 90, tokens_out: 12 } });
    await door.sdk?.ai?.({ prompt: "Again" });
    expect(screenAiUrl(PKG)).toBe(`/api/studio/apps/${PKG}/screen/ai`);
    expect(calls).toEqual([
      { url: screenAiUrl(PKG), body: { prompt: "Sum up", data: [{ site: "A" }], max_tokens: 100 } },
      { url: screenAiUrl(PKG), body: { prompt: "Again" } },
    ]);
    // A viewer's door holds the AI host too. The gateway refuses a viewer with read_only.
    const viewer = createRealDoor({ packageId: PKG, actions: readActions(ACTIONS), fetchImpl: impl });
    expect(typeof viewer.sdk?.ai).toBe("function");
  });

  it("each refusal of the AI is one fixed sentence", async () => {
    const cases: [number, unknown, string][] = [
      [404, { detail: "Not found" }, AI_OFF_SENTENCE],
      [402, { detail: { code: "no_credits", message: "anything" } }, AI_CREDITS_SENTENCE],
      [429, { detail: { code: "ai_budget_exhausted", message: "anything" } }, AI_BUDGET_SENTENCE],
      // Another call of the viewer is in flight: the month is not full, so no "next month".
      [429, { detail: { code: "ai_busy", message: "anything" } }, AI_BUSY_SENTENCE],
      [503, { detail: { code: "ai_unavailable", message: "vendor down" } }, AI_DOWN_SENTENCE],
      [504, {}, AI_DOWN_SENTENCE],
      // The breaker or an unknown tier: a refusal, and no "try again".
      [403, { detail: { code: "ai_refused", message: "anything" } }, AI_REFUSED_SENTENCE],
      [403, { detail: { code: "read_only", message: "x" } }, READ_ONLY_SENTENCE],
      [403, { detail: { code: "approval_required", message: "x" } }, APPROVAL_SENTENCE],
      [422, { detail: { code: "bad_input", message: "A screen cannot choose the model. The app picks it." } },
        "A screen cannot choose the model. The app picks it."],
    ];
    for (const [status, body, said] of cases) {
      expect(aiRefusal(status, body)).toBe(said);
      const { impl } = fakeFetch(status, body);
      const door = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: impl });
      // A 503 keeps its sentence: the error says 502, so the bridge does not read it as a busy door.
      await expect(door.sdk?.ai?.({ prompt: "x" })).rejects.toMatchObject({
        name: "DoorReadError", message: said, status: status === 503 ? 502 : status });
    }
    expect(AI_CREDITS_SENTENCE).toBe("Your organization is out of AI credits. An admin can add credits in Settings, Billing.");
  });

  it("a fetch that throws gives the down sentence", async () => {
    const impl = (async () => { throw new TypeError("network"); }) as unknown as typeof fetch;
    const door = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: impl });
    await expect(door.sdk?.ai?.({ prompt: "x" })).rejects.toMatchObject({ status: 0, message: AI_DOWN_SENTENCE });
  });
});

// STU-CF-R3 D. Mutation: send the bytes as JSON, or send a type of the file -> the first case turns red.
describe("the upload host (STU-CF-R3 D)", () => {
  const ID = "6f1d2c3b-4a59-4e7f-8a1b-2c3d4e5f6a7b";
  const PNG = new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 7]);
  function bytesFetch(status: number, body: unknown) {
    const calls: { url: string; method?: string; headers: Record<string, string>; body: unknown }[] = [];
    const impl = (async (url: string, init?: RequestInit) => {
      calls.push({ url, method: init?.method, headers: { ...(init?.headers as Record<string, string>) }, body: init?.body });
      return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
    }) as unknown as typeof fetch;
    return { impl, calls };
  }
  const ask = (bytes: Uint8Array<ArrayBuffer> = PNG, name = "scan #1.png") =>
    ({ object: "visit", id: ID, field: "photo", name, bytes });

  it("posts the raw bytes, and the query names the object, the record, the field and the name", async () => {
    const answer = { file: { id: "f-9", name: "scan #1.png", mime: "image/png", size_bytes: PNG.length } };
    const { impl, calls } = bytesFetch(200, answer);
    const door = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: impl });
    expect(await door.sdk?.upload?.(ask())).toEqual(answer);
    expect(screenFilesUrl(PKG)).toBe(`/api/studio/apps/${PKG}/screen/files`);
    expect(calls).toHaveLength(1);
    const url = new URL(calls[0].url, "http://x");
    expect(url.pathname).toBe(screenFilesUrl(PKG));
    expect([...url.searchParams.entries()]).toEqual([
      ["object", "visit"], ["id", ID], ["field", "photo"], ["name", "scan #1.png"]]);
    expect(calls[0].method).toBe("POST");
    expect(calls[0].headers).toEqual({ "Content-Type": "application/octet-stream" });
    expect(calls[0].body).toBe(PNG);
  });

  it("a file over the cap is refused before the network", async () => {
    const { impl, calls } = bytesFetch(200, {});
    const door = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: impl });
    await expect(door.sdk?.upload?.(ask(new Uint8Array(SCREEN_FILE_MAX_BYTES + 1))))
      .rejects.toMatchObject({ name: "DoorReadError", status: 413, message: FILE_TOO_LARGE_SENTENCE });
    expect(calls).toEqual([]);
  });

  it("each refusal is one fixed sentence", async () => {
    const cases: [number, unknown, string][] = [
      [413, { detail: { code: "file_too_large", message: "anything" } }, FILE_TOO_LARGE_SENTENCE],
      [504, {}, FILE_UNKNOWN_SENTENCE],
      [502, {}, FILE_UNKNOWN_SENTENCE],
      [403, { detail: { code: "read_only", message: "x" } }, READ_ONLY_SENTENCE],
      [403, { detail: { code: "approval_required", message: "x" } }, APPROVAL_SENTENCE],
      [422, { detail: { code: "file_type", message: "A file is a PDF, a PNG or a JPEG, and the content of this file is not one of them." } },
        "A file is a PDF, a PNG or a JPEG, and the content of this file is not one of them."],
    ];
    for (const [status, body, said] of cases) {
      expect(fileRefusal(status, body)).toBe(said);
      const { impl } = bytesFetch(status, body);
      const door = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: impl });
      await expect(door.sdk?.upload?.(ask())).rejects.toMatchObject({ name: "DoorReadError", message: said, status });
    }
  });

  it("a fetch that throws, or a 200 with no file, gives no false success", async () => {
    const impl = (async () => { throw new TypeError("network"); }) as unknown as typeof fetch;
    const door = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: impl });
    await expect(door.sdk?.upload?.(ask())).rejects.toMatchObject({ status: 0, message: FILE_UNKNOWN_SENTENCE });
    const { impl: empty } = bytesFetch(200, { ok: true });
    const odd = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: empty });
    await expect(odd.sdk?.upload?.(ask())).rejects.toMatchObject({ status: 502, message: FILE_UNKNOWN_SENTENCE });
  });
});

// STU-CF-R3 (task 5554). A screen of Mira passes a bare row. The server takes {data}, {id, data} and {id} only
// (`_write_input`). Mutation: send `args` as they are in `run` or in `ask` -> the next two cases turn red.
describe("STU-CF-R3: the write body that the server takes", () => {
  const RID = "0b9f1c2e-6a4d-4e8f-9b1a-2c3d4e5f6a7b";
  it("run sends a bare row as {data}, {id, ...fields} as {id, data} and a delete as {id}", async () => {
    const { impl, calls } = fakeFetch(200, { record: { id: "a" } });
    const door = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: impl });
    await door.run("object:visit.create", { site: "A" });
    await door.run("object:visit.update", { id: "a", site: "B" });
    await door.run("object:visit.delete", { id: "a", why: "x" });
    expect(calls.map((c) => c.body)).toEqual([{ data: { site: "A" } }, { id: "a", data: { site: "B" } }, { id: "a" }]);
  });
  it("ask sends the same shapes with ask=1, and a body in the right shape is unchanged", async () => {
    const { impl, calls } = fakeFetch(202, { state: "awaiting", request_id: RID });
    const door = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: impl });
    await door.ask!("object:visit.create", { id: "x", site: "A" });
    await door.ask!("object:visit.update", { id: "a", data: { site: "B" } });
    await door.ask!("object:visit.update", { id: "a", site: "C" });
    expect(calls.map((c) => c.body)).toEqual([{ data: { site: "A" } }, { id: "a", data: { site: "B" } }, { id: "a", data: { site: "C" } }]);
  });
  it("a declared action keeps its args, and a read body is not changed", async () => {
    const { impl, calls } = fakeFetch(200, { records: [], total: 0 });
    const door = createRealDoor({ packageId: PKG, actions: [...ACTIONS, { id: "ping", uses: "crm.list_deals" }], fetchImpl: impl });
    await door.run("ping", { deal: "d1", note: "x" });
    await door.read({ action: "object:visit.list", args: { limit: 5 } });
    expect(calls.map((c) => c.body)).toEqual([{ deal: "d1", note: "x" }, { limit: 5 }]);
  });
  it("vet names an invented action and passes the verbs, the other sources and a declared id", () => {
    const door = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: fakeFetch().impl });
    expect(door.vet!("ticket_list")).toMatch(/^Unknown action "ticket_list"\. Read rows with door\.read\(\{action: "object:ticket\.list"\}\)\.$/);
    for (const ok of ["object:visit.list", "object:visit.create", "mcp:x.y", "find", "close_visit"]) expect(door.vet!(ok), ok).toBeNull();
  });
});
