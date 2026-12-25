/**
 * SHARE-1g-2 fence (task 6601): a member who does not read an object never reads that it is empty. Each block of the
 * object says that the member cannot see the records. The owner, and each member while the flag is off (no `can`), get
 * the block of before.
 *
 * Mutation 1: drop the `hidesRecords` line of `mapView`. "each block" turns red.
 * Mutation 2: ask it with no `can` too. "the owner and the flag off" turns red.
 * Mutation 3: answer the old sentence for each member of `can` in `readOnlyWords`. "the sentence of the bar" turns red.
 */
import { describe, expect, it } from "vitest";

import { HIDDEN_RECORDS_SENTENCE, NO_RECORDS_SENTENCE, NO_ROLE_SENTENCE, READ_ONLY_SENTENCE } from "./doorWords";
import { type Rights, ROLE_SENTENCE, hidesRecords, parseCan, readOnlyWords, seesNothing } from "./memberCan";
import type { ObjectRow } from "./realDoor";
import { type ViewMapContext, mapView } from "./viewBlocks";

const f = (key: string, type: string, more: object = {}) => ({ key, type, label: null, required: false, many: false, options: null, to: null, hot: false, ...more });
const FIELDS = [f("title", "text"), f("status", "select", { options: ["open", "done"] }), f("day", "date"), f("price", "number"), f("parent", "relation", { to: "job" }), f("pdf", "file")];
const JOB = { id: "o1", name: "job", label: "Job", rules: [{ kind: "hierarchy", field: "parent" }], fields: FIELDS } as unknown as ObjectRow;
const MAT = { id: "o2", name: "material", label: "Material", rules: [], fields: [f("title", "text")] } as unknown as ObjectRow;
const ACTIONS = ["list", "get", "tree", "aggregate"].flatMap((v) => ["job", "material"].map((o) => ({ id: `${o}_${v}`, uses: `object:${o}.${v}` })));
const READS = { verbs: ["list", "get"], closed: [], unread: [], no_new: [] };
const NOTHING = { verbs: [], closed: [], unread: FIELDS.map((x) => x.key), no_new: [] };
const MIXED: Rights = { owner: false, can: parseCan({ job: NOTHING, material: READS }) };
const NONE: Rights = { owner: false, can: parseCan({ job: NOTHING, material: { ...NOTHING, unread: ["title"] } }) };
const READER: Rights = { owner: false, can: parseCan({ job: READS, material: READS }) };
const ctx = (who: Rights): ViewMapContext => ({ ...who, actions: ACTIONS, objects: [JOB, MAT], email: "a@x.test" });
const VIEWS: Record<string, object> = {
  table: { block: "table" }, cards: { block: "table", emphasis: "card" }, board: { block: "board", group_by: "status" }, detail: { block: "detail" },
  calendar: { block: "calendar", start: "day" }, tree: { block: "tree" }, recordPdf: { block: "recordPdf", fields: ["pdf"] },
  stat: { block: "stat", source: { object: "job", args: { measures: [{ op: "count" }] } } },
  chart: { block: "chart", source: { object: "job", args: { kind: "bar", measures: [{ op: "count" }], group_by: "status" } } },
};
const draw = (kind: string, who: Rights) => mapView({ id: "v", object: "job", ...VIEWS[kind] } as never, ctx(who));

describe("each block of an object that the member does not read", () => {
  it.each(Object.keys(VIEWS))("%s says that the member cannot see the records, and makes no read", (kind) => {
    for (const who of [MIXED, NONE]) expect(draw(kind, who)).toEqual({ kind: "problem", reason: HIDDEN_RECORDS_SENTENCE });
    // `can` does not name the object, such as an object of a newer version.
    expect(draw(kind, { owner: false, can: {} })).toEqual({ kind: "problem", reason: HIDDEN_RECORDS_SENTENCE });
  });
  it.each(Object.keys(VIEWS))("%s stays for the owner, the flag off and a reader", (kind) => {
    const off = draw(kind, { owner: false });
    expect(off?.kind).not.toBe("problem");
    // A reader of `can` with no write gets the block of the flag off.
    expect(draw(kind, READER)).toEqual(off);
    expect(draw(kind, { owner: true })?.kind).toBe(off?.kind);
  });
  it("a block of an object that the member reads stays, beside one that is hidden", () => {
    expect(mapView({ id: "v", block: "table", object: "material" } as never, ctx(MIXED))?.kind).toBe("node");
  });
  it("an app that declares only a sum of the object still shows the sum", () => {
    const who: Rights = { owner: false, can: parseCan({ job: { ...NOTHING, unread: ["price"] } }) };
    expect(draw("stat", who)?.kind).toBe("node");
  });
});

describe("the question and the sentence of the bar", () => {
  it("the owner and the flag off hide nothing", () => {
    for (const who of [{ owner: true }, { owner: false }]) {
      expect(hidesRecords(who, "job", [JOB])).toBe(false);
      expect(seesNothing(who, [JOB, MAT])).toBe(false);
    }
    expect(hidesRecords(MIXED, null, [JOB])).toBe(false);
  });
  it("the sentence of the bar never says `you can read` to a member who reads nothing", () => {
    const say = (who: Rights) => readOnlyWords(who, [JOB, MAT]);
    expect([NONE, MIXED, READER, { owner: false }].map(say)).toEqual([NO_RECORDS_SENTENCE, NO_ROLE_SENTENCE, NO_ROLE_SENTENCE, READ_ONLY_SENTENCE]);
    const adds: Rights = { owner: false, can: parseCan({ job: { ...NOTHING, verbs: ["create"] }, material: NOTHING }) };
    expect(say(adds)).toBe(ROLE_SENTENCE);
    expect(seesNothing(adds, [JOB, MAT])).toBe(false);
    expect(seesNothing(NONE, [])).toBe(false);
  });
});
