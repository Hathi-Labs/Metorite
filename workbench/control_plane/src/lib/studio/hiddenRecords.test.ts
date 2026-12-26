/**
 * SHARE-1g-2 fence (task 6601): a member who does not read an object never reads that it is empty. Each block of the
 * object says that the member cannot see the records. The owner, and each member while the flag is off (no `can`), get
 * the block of before.
 *
 * Mutation 1: drop the `hidesRecords` line of `mapView`. "each block" turns red.
 * Mutation 2: ask it with no `can` too. "the owner and the flag off" turns red.
 * Mutation 3: answer the old sentence for each member of `can` in `readOnlyWords`. "the sentence of the bar" turns red.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import real from "./__fixtures__/appAccess.json";
import { APP_UPDATE_SENTENCE, HIDDEN_RECORDS_SENTENCE, NO_RECORDS_SENTENCE, NO_ROLE_SENTENCE, READ_ONLY_SENTENCE, ROLE_AND_UPDATE_SENTENCE, UNKNOWN_HIDDEN_SENTENCE, UNKNOWN_RECORDS_SENTENCE, readSomeSentence } from "./doorWords";
import { type Rights, ROLE_SENTENCE, hiddenWords, hidesRecords, noRecordsWords, parseCan, readOnlyWords, seesNothing } from "./memberCan";
import { NO_PICK_SENTENCE, noPickWords, pickTarget, relationTargets } from "./relationPick";
import type { ObjectRow } from "./realDoor";
import { type ViewMapContext, mapView } from "./viewBlocks";

const f = (key: string, type: string, more: object = {}) => ({ key, type, label: null, required: false, many: false, options: null, to: null, hot: false, ...more });
const FIELDS = [f("title", "text"), f("status", "select", { options: ["open", "done"] }), f("day", "date"), f("price", "number"), f("parent", "relation", { to: "job" }), f("pdf", "file")];
const JOB = { id: "o1", name: "job", label: "Job", rules: [{ kind: "hierarchy", field: "parent" }], fields: FIELDS } as unknown as ObjectRow;
const MAT = { id: "o2", name: "material", label: "Material", rules: [], fields: [f("title", "text")] } as unknown as ObjectRow;
const ACTIONS = ["list", "get", "tree", "aggregate"].flatMap((v) => ["job", "material"].map((o) => ({ id: `${o}_${v}`, uses: `object:${o}.${v}` })));
const READS = { verbs: ["list", "get"], closed: [], unread: [], no_new: [], changed: null };
const NOTHING = { verbs: [], closed: [], unread: FIELDS.map((x) => x.key), no_new: [], changed: null };
const MIXED: Rights = { owner: false, can: parseCan({ job: NOTHING, material: READS }) };
const NONE: Rights = { owner: false, can: parseCan({ job: NOTHING, material: { ...NOTHING, unread: ["title"] } }) };
const CHANGED: Rights = { owner: false, can: parseCan({ job: { ...NOTHING, changed: "read" }, material: READS }) };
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
    // `can` does not name the object, so the reason is not known.
    expect(draw(kind, { owner: false, can: {} })).toEqual({ kind: "problem", reason: UNKNOWN_HIDDEN_SENTENCE });
    // A newer publish changed the access. The sentence is the one of the door, and it asks for no role.
    expect(draw(kind, CHANGED)).toEqual({ kind: "problem", reason: APP_UPDATE_SENTENCE });
    // An older gateway gives no mark, so the words are true for both reasons.
    const { changed: _mark, ...old } = NOTHING;
    expect(draw(kind, { owner: false, can: parseCan({ job: old }) })).toEqual({ kind: "problem", reason: UNKNOWN_HIDDEN_SENTENCE });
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
    const say = (who: Rights) => readOnlyWords({ ...who, objects: [JOB, MAT] });
    expect([NONE, MIXED, READER, { owner: false }].map(say)).toEqual([NO_RECORDS_SENTENCE, NO_ROLE_SENTENCE, NO_ROLE_SENTENCE, READ_ONLY_SENTENCE]);
    const adds: Rights = { owner: false, can: parseCan({ job: { ...NOTHING, verbs: ["create"] }, material: NOTHING }) };
    expect(say(adds)).toBe(ROLE_SENTENCE);
    expect(seesNothing(adds, [JOB, MAT])).toBe(false);
    expect(seesNothing(NONE, [])).toBe(false);
  });
});

describe("an app that needs an update (real answers of the gateway)", () => {
  const of = (key: "memberChanged" | "memberChangedNoRole" | "memberAllChanged" | "memberNoRole"): Rights =>
    ({ owner: false, can: parseCan(real[key].body.can), objects: [JOB, MAT] });
  it("the mark goes through `parseCan`, and a wrong one is no mark", () => {
    expect(of("memberChanged").can!.job.changed).toBe("read");
    expect(of("memberNoRole").can!.job.changed).toBeNull();
    for (const changed of [undefined, true, "x"]) expect("changed" in parseCan({ job: { ...READS, changed } })!.job).toBe(false);
  });
  it("no member with a role, and none without one, is told to ask for a role", () => {
    for (const key of ["memberChanged", "memberChangedNoRole"] as const) {
      expect(hiddenWords(of(key), "job")).toBe(APP_UPDATE_SENTENCE);
      expect(readOnlyWords(of(key), "job")).toBe(APP_UPDATE_SENTENCE);
      // `material` did not change, so an update does not help there. The bar of the app names both ways.
      expect([readOnlyWords(of(key), "material"), readOnlyWords(of(key))]).toEqual([NO_ROLE_SENTENCE, readSomeSentence(true)]);
    }
    expect(noRecordsWords(of("memberAllChanged"))).toBe(APP_UPDATE_SENTENCE);
    expect(readOnlyWords(of("memberAllChanged"))).toBe(APP_UPDATE_SENTENCE);
    expect([hiddenWords(of("memberNoRole"), "job"), readOnlyWords(of("memberNoRole"))]).toEqual([HIDDEN_RECORDS_SENTENCE, NO_ROLE_SENTENCE]);
    expect(noRecordsWords({ owner: false, can: parseCan({ job: { verbs: [], closed: [], unread: ["title"] } }) })).toBe(UNKNOWN_RECORDS_SENTENCE);
  });
  it("only `books` changed: the form of `note` asks for a role, and not for an update", () => {
    const raw = real.memberBooksChanged.body.can;
    expect([raw.books.changed, raw.note.changed]).toEqual(["read", null]);
    const objects = [{ ...JOB, name: "note" }, { ...JOB, name: "books" }] as ObjectRow[];
    const who = { owner: false, can: parseCan(raw), actions: [{ id: "note_create", uses: "object:note.create" }], objects, email: null };
    const form = (object: string) => mapView({ id: "v", block: "form", object } as never, who);
    expect(form("note")).toEqual({ kind: "problem", reason: NO_ROLE_SENTENCE });
    expect(form("books")).toEqual({ kind: "problem", reason: APP_UPDATE_SENTENCE });
    expect(readOnlyWords(who)).toBe("You can read a part of this app. Ask its owner to update the app, or for a role to change more.");
    expect(readSomeSentence(false)).toBe("You can read this app. Ask its owner to update the app, or for a role to change more.");
  });
  it("an app where some objects need a role and some an update names both, and never an update for one that did not change", () => {
    const who: Rights = { owner: false, can: parseCan({ job: { ...NOTHING, changed: "read" }, material: { ...NOTHING, unread: ["title"] } }), objects: [JOB, MAT] };
    expect(noRecordsWords(who)).toBe(ROLE_AND_UPDATE_SENTENCE);
    expect([readOnlyWords(who), readOnlyWords(who, "job"), readOnlyWords(who, "material")]).toEqual([ROLE_AND_UPDATE_SENTENCE, APP_UPDATE_SENTENCE, NO_RECORDS_SENTENCE]);
    // Each object changed, and the member reads them: a role helps for none.
    const reads: Rights = { owner: false, can: parseCan({ job: { ...READS, changed: "write" } }), objects: [JOB] };
    expect(readOnlyWords(reads)).toBe(APP_UPDATE_SENTENCE);
  });
  it("a write that a newer publish stops says so, also for a member who writes another object", () => {
    const who: Rights = { owner: false, can: parseCan({ job: { ...READS, changed: "write" }, material: { ...READS, verbs: ["list", "create"] } }) };
    expect(readOnlyWords(who, "job")).toBe(APP_UPDATE_SENTENCE);
    expect(readOnlyWords(who, "material")).toBe(ROLE_SENTENCE);
    expect(mapView({ id: "v", block: "form", object: "job" } as never, ctx(who))).toEqual({ kind: "problem", reason: APP_UPDATE_SENTENCE });
    expect(draw("table", who)?.kind).toBe("node");
  });
  it("the sentence is the one of the door", () => {
    const door = readFileSync(resolve(__dirname, "../../../../../apps/services/gateway/gateway/routes/studio/invoke.py"), "utf8");
    const text = /ACCESS_CHANGED_TEXT = \(\s*((?:"[^"]*"\s*)+)\)/.exec(door)![1];
    expect([...text.matchAll(/"([^"]*)"/g)].map((m) => m[1]).join("")).toBe(APP_UPDATE_SENTENCE);
  });
});

describe("the picker of a relation", () => {
  const link = (to: string) => ({ key: "x", type: "relation", to } as never);
  const say = (who: Rights | undefined, to: string, objects = [JOB, MAT]) => noPickWords(pickTarget(link(to), relationTargets(objects, ACTIONS, who), ["job", "material"]));
  it("offers no object that the member does not read, and says why", () => {
    expect(say(MIXED, "job")).toBe("You cannot see Jobs, so you cannot pick one here. Ask the owner of the app for a role.");
    expect(say(CHANGED, "job")).toBe("You cannot see Jobs, so you cannot pick one here. Ask the owner of the app to update it.");
    // A label that is plural already gets no second ending.
    const word = (label: string) => /cannot see (\S+),/.exec(say(MIXED, "job", [{ ...JOB, label }, MAT])!)![1];
    const PLURAL = ["Customers", "Jobs", "Invoices", "Companies", "Records", "Inspections", "Days", "NDAs", "Series"];
    expect(PLURAL.map(word)).toEqual(PLURAL);
    expect(["Class", "Status", "Box", "Lens", "Gas", "Canvas", "Alias", "GPS", "Address"].map(word))
      .toEqual(["Classes", "Statuses", "Boxes", "Lenses", "Gases", "Canvases", "Aliases", "GPSes", "Addresses"]);
    const { changed: _mark, ...old } = NOTHING;
    expect(say({ owner: false, can: parseCan({ job: old }) }, "job")).toBe("You cannot see Jobs, so you cannot pick one here. Ask the owner of the app.");
    const named = (label: string) => say(MIXED, "job", [{ ...JOB, label } as ObjectRow, MAT]);
    expect([named("Company"), named("NDA")].map((x) => x!.slice(0, 26))).toEqual(["You cannot see Companies, s", "You cannot see NDAs, so yo"].map((x) => x.slice(0, 26)));
  });
  it("gives a member words for each relation with no picker, and a picker for each object that they read", () => {
    for (const to of ["gone", "crm.product"]) expect(say(READER, to)).toBe(NO_PICK_SENTENCE);
    expect([say(READER, "job"), say(MIXED, "material")]).toEqual([null, null]);
  });
  it("stays for the owner, the flag off and a caller with no rights", () => {
    for (const who of [undefined, { owner: true }, { owner: false }]) {
      expect(Object.keys(relationTargets([JOB, MAT], ACTIONS, who))).toEqual(["job", "material"]);
      expect(pickTarget(link("gone"), relationTargets([JOB, MAT], ACTIONS, who), [])).toBeNull();
      expect(pickTarget(link("crm.product"), relationTargets([JOB, MAT], ACTIONS, who), [])).toBeNull();
    }
  });
});
