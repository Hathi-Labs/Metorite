import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import { cleanName, diffLines, diffManifests, NO_ROLE_LOSES, shownCount, type Change } from "./manifestDiff";
import { packageLevels } from "./packageLevels";

const base = () => ({
  studio: 1, id: "visits", name: "Visits", purpose: "Track visits.",
  objects: [
    { name: "units", label: "Units", fields: [{ key: "site", type: "text" }, { key: "phone", type: "phone", label: "Phone" }] },
    { name: "visits", fields: [{ key: "when", type: "date" }] },
  ],
  views: [{ id: "board", block: "board", title: "Board", object: "visits" }],
  actions: [{ id: "peek", uses: "object:visits.get", title: "Peek" }],
});
const lines = (b: unknown, a: unknown) => diffLines(diffManifests(b, a), 50);
const edit = (fn: (m: ReturnType<typeof base>) => void) => { const m = base(); fn(m); return m; };

// Mutations: `diffExports` gives no line, it reads only a version that has a `before`, or it stands after `diffObjects`.
describe("what other apps read (BRAIN-9d)", () => {
  const give = (...exports: unknown[]) => ({ ...base(), exports });
  const units = (...fields: string[]) => ({ object: "units", fields });
  const LETS = "lets other apps read «site», «Phone» in «Units»";
  it("names each field of a new export, on a first version too, and before every other line", () => {
    expect(lines(base(), give(units("site", "phone")))).toEqual([LETS]);
    expect(diffLines(diffManifests(null, give(units("site", "phone"))), 1, true)[0]).toBe(LETS);
    const more = { ...give(units("site", "phone")), objects: [...base().objects, { name: "a", fields: [] }], name: "Other" };
    expect(lines(base(), more)[0]).toBe(LETS);
  });
  it("names only the field that is new, and says when one goes", () => {
    expect(lines(give(units("site")), give(units("site", "phone")))).toEqual(["lets other apps read «Phone» in «Units»"]);
    expect(lines(give(units("site", "phone")), give(units("site")))).toEqual(["stops other apps from reading «Phone» in «Units»"]);
    expect(lines(give(units("site", "phone")), base())).toEqual(["stops other apps from reading «site», «Phone» in «Units»"]);
    expect(lines(give(units("site")), give(units("phone")))).toEqual([
      "lets other apps read «Phone» in «Units»", "stops other apps from reading «site» in «Units»"]);
  });
  it("says nothing for the same export, and one line for another property of it", () => {
    expect(lines(give(units("site")), give(units("site")))).toEqual([]);
    expect(lines(give(units("site")), give({ ...units("site"), later: true }))).toEqual(["changes the list of what other apps can read"]);
    expect(lines(give(units("site", "phone")), give(units("phone", "site")))).toEqual(["changes other parts of the app"]);
  });
  // BRAIN-9c. Mutations: no `copy-add`, no `copy-remove`, `ends` holds each field of `kept`, or `copy-add` leaves `OPENS`.
  it("names what other apps can keep a copy of, and when that ends", () => {
    const mark = (...fields: string[]) => give({ ...units(...fields), copy: true });
    const KEEP = "lets other apps keep a copy of «site» in «Units»";
    expect(lines(null, mark("site")).slice(0, 2)).toEqual(["lets other apps read «site» in «Units»", KEEP]);
    expect(lines(give(units("site")), mark("site"))).toEqual([KEEP]);
    expect(lines(mark("site"), mark("site"))).toEqual([]);
    expect(lines(mark("site"), mark("site", "phone"))).toEqual(["lets other apps read «Phone» in «Units»", "lets other apps keep a copy of «Phone» in «Units»"]);
    expect(lines(mark("site"), give(units("site")))).toEqual(["stops new copies of «site» in «Units» by other apps"]);
    expect(lines(mark("site"), base())).toEqual(["stops other apps from reading «site» in «Units»"]);
    expect(lines(give(units("site")), give({ ...units("site"), copy: "yes" }))).toEqual(["changes the list of what other apps can read"]);
  });
  // Review of PR 5104. Mutations: `shown` reads the raw label, or `told` answers `shown`.
  const phones = (...fields: Record<string, string>[]) => ({ ...base(), objects: [{ name: "pay", label: "Pay", fields }], exports: [{ object: "pay", fields: fields.map((f) => f.key) }] });
  it("names the key for a label that shows nothing, and both for a label that two fields share", () => {
    expect(lines(null, phones({ key: "salary", label: "\u200b\uFE0F" }, { key: "iban", label: "«»" }))[0]).toBe("lets other apps read «salary», «iban» in «Pay»");
    expect(lines(null, phones({ key: "home", label: "Phone" }, { key: "work", label: "phone" }))[0]).toBe("lets other apps read «Phone (home)», «phone (work)» in «Pay»");
    expect(lines(null, phones({ key: "salary", label: "iban" }, { key: "iban", label: "Bank" }))[0]).toBe("lets other apps read «iban (salary)», «Bank» in «Pay»");
    const two = phones({ key: "a" });
    expect(lines(null, { ...two, objects: [...two.objects, { name: "pay2", label: "Pay", fields: [] }] })[0]).toBe("lets other apps read «a» in «Pay (pay)»");
  });
  it("shows each new export past the cut, and counts only what it hides", () => {
    const objects = Array.from({ length: 14 }, (_, i) => ({ name: `o${i}`, fields: [{ key: "a" }] }));
    const doc = { ...base(), objects, views: [], actions: [], exports: objects.map((o) => ({ object: o.name, fields: ["a"] })) };
    const said = diffLines(diffManifests(null, doc), 12, true);
    expect(said.filter((l) => l.startsWith("lets other apps read"))).toHaveLength(14);
    expect(said.slice(14)).toEqual(["and 14 more changes"]);
  });
  it.each(["reveal-add", "chat-add", "more-roles", "level-down", "object-access", "export-add", "copy-add", "send-add", "object-writer", "object-final", "object-not-final", "write-add", "write-remove", "write-other"] as const)("never cuts a %s line, which can open data", (kind) => {
    const plain = (n: number): Change[] => Array.from({ length: n }, (_, i) => ({ kind: "view-add", name: `v${i}` }));
    const opens: Change = { kind, name: "Pay", in: "Pay", from: "restricted", to: "personal", fields: ["IBAN"] };
    const changes = [...plain(12), opens, ...plain(3)];
    const said = diffLines(changes, 12);
    // Task 6867. A plain change between two that open data stays hidden. Mutation: show all up to the last one.
    const late = [...changes, opens];
    expect(shownCount(late, 12)).toBe(14);
    expect(diffLines(late, 12).slice(12)).toEqual([said[12], said[12], "and 3 more changes"]);
    expect(shownCount(changes, 12)).toBe(13);
    expect(said).toHaveLength(14);
    expect(said[12]).toBe(diffLines([opens], 1)[0]);
    expect(said[13]).toBe("and 3 more changes");
  });
  it("takes a record type that goes from the version that had it, and survives a broken export", () => {
    const gone = edit((m) => { m.objects = m.objects.filter((o) => o.name !== "units"); });
    expect(lines(give(units("phone")), gone)[0]).toBe("stops other apps from reading «Phone» in «Units»");
    expect(lines(base(), give(units("site"), 7, { object: 3 }, { object: "ghost", fields: ["x»y"] }))).toEqual([
      "lets other apps read «site» in «Units»", "lets other apps read «xy» in «ghost»"]);
  });
});

// BRAIN-10f. Mutations: no `diffSent`, no read of `shell.search`, `semantic` read as any true value, or `send-add` leaves `OPENS`.
describe("the text that a version sends to an outside AI service (BRAIN-10f)", () => {
  it("a label that draws nothing is no label, so the line names the key (BRAIN-10i)", () => {
    for (const label of ["\uE000", "\u17B5", "\u180B", "\uFFFC", "\u{E0000}", "\u2800"]) expect(cleanName(label)).toBe("");
  });
  const VENDOR = "to an outside AI service";
  const meaning = (fields: unknown, { semantic = true, listed = ["units"] }: { semantic?: unknown; listed?: unknown } = {}) => ({
    ...base(), shell: { search: listed }, objects: base().objects.map((o) => (o.name === "units" ? { ...o, search: { fields, semantic } } : o)),
  });
  /** The same app, found by its words only. */
  const words = () => ({ ...base(), shell: { search: ["units"] } });
  const SITE = `sends the text of «site» in each record of «Units» ${VENDOR}, so that search finds it by meaning`;
  const said = (b: unknown, a: unknown) => lines(b, a).filter((l) => l.includes(VENDOR));

  it("names the record type and each field that starts, on a first version too, before the other lines", () => {
    expect(lines(words(), meaning(["site"]))).toEqual([SITE]);
    expect(diffLines(diffManifests(null, meaning(["site"])), 1, true)[0]).toBe(SITE);
    expect(lines(words(), { ...meaning(["site"]), name: "Other" })[0]).toBe(SITE);
    expect(lines(words(), meaning(["site", "phone"]))[0]).toContain("«site», «Phone» in each record of «Units»");
  });
  it("names only the new field, and says when one stops", () => {
    expect(said(meaning(["site"]), meaning(["site", "phone"]))).toEqual([SITE.replace("«site»", "«Phone»")]);
    expect(said(meaning(["site", "phone"]), meaning(["site"]))).toEqual([`stops sending the text of «Phone» in «Units» ${VENDOR}`]);
    expect(said(meaning(["site"]), words())).toEqual([`stops sending the text of «site» in «Units» ${VENDOR}`]);
    expect(said(meaning(["site"]), { ...base(), objects: [] })).toEqual([`stops sending the text of «site» in «Units» ${VENDOR}`]);
  });
  it("says nothing for the same opt-in, for an order, or for a change of another part", () => {
    expect(lines(meaning(["site"]), meaning(["site"]))).toEqual([]);
    expect(said(meaning(["site", "phone"]), meaning(["phone", "site"]))).toEqual([]);
    expect(said(meaning(["site"]), { ...meaning(["site"]), name: "Other" })).toEqual([]);
  });
  it("follows the rule of the server: `true` only, and a record type that `shell.search` names", () => {
    for (const semantic of [false, 1, "true", undefined, null]) expect(said(words(), { ...meaning(["site"]), objects: meaning(["site"]).objects.map((o) => ("search" in o ? { ...o, search: { fields: ["site"], semantic } } : o)) })).toEqual([]);
    for (const listed of [[], ["other"], "units", undefined]) expect(said(base(), { ...meaning(["site"]), shell: { search: listed } })).toEqual([]);
    expect(said(meaning(["site"]), { ...meaning(["site"]), shell: { search: [] } })).toEqual([`stops sending the text of «site» in «Units» ${VENDOR}`]);
    for (const broken of ["site", 7, null, [3, null]]) expect(said(words(), meaning(broken))).toEqual([]);
  });
});

describe("what a publish opens (SHARE-2c-2)", () => {
  const pay = (level: string | undefined, reveal: string[] = [], role = "hr") => ({
    ...base(), objects: [{ name: "pay", label: "Pay", access: [{ role, read: "all", reveal }], fields: [{ key: "iban", label: "Bank account", type: "text", sensitivity: level }] }],
  });
  const LETS = "lets the role «hr» read the sensitive field «Bank account» in «Pay»";
  const SEES = "changes who can see «Pay»";
  it("names each new reveal, on a first version too, and before every other line", () => {
    expect(lines(pay("restricted"), pay("restricted", ["iban"]))).toEqual([LETS, SEES]);
    expect(diffLines(diffManifests(null, pay("restricted", ["iban"])), 1, true)[0]).toBe(LETS);
    expect(lines(pay("restricted", ["iban"]), pay("restricted", ["iban"]))).toEqual([]);
    expect(lines(pay("restricted", ["iban"], "boss"), pay("restricted", ["iban"]))[0]).toBe(LETS);
  });
  it("names a level that goes down, and not one that goes up or that the draft leaves out", () => {
    expect(lines(pay("restricted"), pay("personal"))[0]).toBe("protects «Bank account» in «Pay» less: it goes from restricted to personal");
    for (const [from, to] of [["personal", "restricted"], ["restricted", undefined], [undefined, "personal"]]) {
      expect(lines(pay(from), pay(to)).join()).not.toContain("less");
    }
  });

  // The twin of `test_a_field_opens_with_no_new_reveal_too`. Mutations: no `EVERY` in `readersOf`, or no read of `hide`.
  const EACH = "lets every member who reaches the app read the sensitive field «Bank account» in «Pay»";
  const open = (level: string | undefined) => { const m = pay(level); return { ...m, objects: m.objects.map(({ access, ...o }) => (void access, o)) }; };
  const hidden = () => { const m = pay("personal", ["iban"]); return { ...m, objects: m.objects.map((o) => ({ ...o, access: o.access.map((g) => ({ ...g, hide: ["iban"] })) })) }; };
  it("names a record type that turns open, and a hide that goes", () => {
    expect(lines(pay("personal"), open("personal"))).toEqual([EACH, "lets the role «App editor» write to «Pay»", SEES]);
    expect(diffLines(diffManifests(null, open("personal")), 1, true)[0]).toBe(EACH);
    expect(lines(hidden(), pay("personal", ["iban"]))).toEqual([LETS, SEES]);
    expect(lines(pay("personal"), hidden())).toEqual([SEES]);
    // Round 2 of SHARE-2c-2c: the record type closes, so the dialog also says who loses the records.
    // Task 6886: the AI chat of an open record type gave no sensitive value, and the chat of the role now does.
    const CHATS = "lets the role «hr» read the sensitive field «Bank account» in «Pay» in the AI chat too";
    expect(lines(open("personal"), pay("personal", ["iban"]))).toEqual([CHATS, `closes «Pay»: ${NO_ROLE_LOSES}`, "stops the role «App editor» from writing to «Pay»", SEES]);
  });
  it("names no reveal of a normal field, and a change of access with no level gets one line", () => {
    expect(lines(pay(undefined), pay(undefined, ["iban"]))).toEqual([SEES]);
    expect(lines(pay(undefined), open(undefined))).toEqual(["lets the role «App editor» write to «Pay»", SEES]);
  });
  it("gives a roll-up the level of the relation, the field and the condition that it reads", () => {
    const slip = (key: string) => ({ name: "slip", fields: ["run", "net", "kind"].map((k) => ({ key: k, ...(k === key ? { sensitivity: "personal" } : {}) })) });
    const run = { name: "run", fields: [{ key: "sum" }], rules: [{ kind: "rollup", target: "sum", source: "slip", via: "run", agg: "sum", field: "net", where: [{ field: "kind" }] }] };
    for (const key of ["run", "net", "kind"]) expect(packageLevels([run, slip(key)]).run).toEqual({ sum: "personal" });
    expect(packageLevels([run, slip("")]).run).toEqual({ sum: "normal" });
    expect(packageLevels([3, { name: "x", fields: 3, rules: [{ kind: "lookup" }] }])).toEqual({ x: {} });
  });
  it("compares with the stored level that the live version left out", () => {
    const stored = { pay: { iban: "restricted" } };
    const got = (b: unknown, a: unknown) => diffLines(diffManifests(b, a, stored), 50);
    expect(got(pay(undefined), pay("personal"))[0]).toBe("protects «Bank account» in «Pay» less: it goes from restricted to personal");
    expect(got(pay(undefined), pay(undefined, ["iban"]))[0]).toBe(LETS);
    expect(got(pay(undefined), pay(undefined))).toEqual([]);
  });
});

describe("diffManifests", () => {
  it("finds nothing when nothing changed", () => {
    expect(diffManifests(base(), base())).toEqual([]);
  });
  it("says a change of the rail in words, with one article", () => {
    const withNav = { ...base(), pages: [{ id: "a" }], nav: [{ title: "Main", rows: [{ page: "a" }] }] };
    expect(lines(withNav, { ...withNav, nav: [{ title: "Main", rows: [] }] })).toEqual(["changes the rail"]);
  });
  it("says an order change, because the app draws these lists in order", () => {
    expect(lines(base(), edit((m) => { m.objects.reverse(); }))).toEqual(["changes the order of the record types"]);
    expect(lines(base(), edit((m) => { m.objects[0].fields.reverse(); }))).toEqual(["changes the order of the fields of «Units»"]);
    const two = edit((m) => { m.views.push({ id: "t", block: "table", title: "All", object: "visits" }); });
    const flipped = JSON.parse(JSON.stringify(two)); flipped.views.reverse();
    expect(lines(two, flipped)).toEqual(["changes the order of the views"]);
    const pg = { ...base(), pages: [{ id: "a" }, { id: "b" }] };
    expect(lines(pg, { ...base(), pages: [{ id: "b" }, { id: "a" }] })).toEqual(["changes the order of the pages"]);
    const ac = edit((m) => { m.actions.push({ id: "z", uses: "x", title: "Z" }); m.actions.push({ id: "y", uses: "x", title: "Y" }); });
    const acr = JSON.parse(JSON.stringify(ac)); acr.actions.reverse();
    expect(lines(ac, acr)).toEqual(["changes the order of the actions"]);
  });
  it("says no order change for an add, and no change for the same order", () => {
    expect(lines(base(), edit((m) => { m.objects.unshift({ name: "new", fields: [] } as never); }))).toEqual(["adds the record type «new»"]);
    expect(diffManifests(base(), base())).toEqual([]);
  });
  it("backstops a difference that no rule reads", () => {
    expect(lines(base(), { ...base(), id: "other" })).toEqual(["changes other parts of the app"]);
    expect(lines(base(), { ...base(), studio: 2 })).toEqual(["changes other parts of the app"]);
  });
  it("names the app and its purpose", () => {
    expect(lines(base(), edit((m) => { m.name = "Trips"; }))).toEqual(["renames the app from «Visits» to «Trips»"]);
    expect(lines(base(), edit((m) => { m.purpose = "Other."; }))).toEqual(["changes the purpose of the app"]);
  });
  it("adds, removes and relabels a record type", () => {
    expect(lines(base(), edit((m) => { m.objects.push({ name: "sites", fields: [] } as never); }))).toEqual(["adds the record type «sites»"]);
    expect(lines(base(), edit((m) => { m.objects.pop(); }))).toEqual(["removes the record type «visits»"]);
    expect(lines(base(), edit((m) => { (m.objects[0] as { label: string }).label = "Homes"; }))).toEqual(["renames the record type «Units» to «Homes»"]);
  });
  it("adds and removes a field", () => {
    expect(lines(base(), edit((m) => { m.objects[0].fields.push({ key: "site2", type: "text" } as never); }))).toEqual(["adds the field «site2» to «Units»"]);
    expect(lines(base(), edit((m) => { m.objects[0].fields.pop(); }))).toEqual(["removes the field «Phone» from «Units»"]);
  });
  it("relabels, retypes and flips required on a field", () => {
    expect(lines(base(), edit((m) => { (m.objects[0].fields[1] as { label: string }).label = "Mobile"; })))
      .toEqual(["renames the field «Phone» to «Mobile» in «Units»"]);
    expect(lines(base(), edit((m) => { m.objects[0].fields[0].type = "email"; })))
      .toEqual(["changes the type of «site» in «Units» from «text» to «email»"]);
    const req = edit((m) => { (m.objects[0].fields[0] as { required?: boolean }).required = true; });
    expect(lines(base(), req)).toEqual(["makes the field «site» in «Units» required"]);
    expect(lines(req, base())).toEqual(["makes the field «site» in «Units» optional"]);
  });
  it("sees a change of options and of another property", () => {
    const sel = edit((m) => { m.objects[0].fields.push({ key: "s", type: "select", options: ["a"] } as never); });
    const sel2 = JSON.parse(JSON.stringify(sel));
    sel2.objects[0].fields[2].options = ["a", "b"];
    expect(lines(sel, sel2)).toEqual(["changes the options of «s» in «Units»"]);
    const hot = JSON.parse(JSON.stringify(sel));
    hot.objects[0].fields[2].hot = true;
    expect(lines(sel, hot)).toEqual(["changes the field «s» in «Units»"]);
  });
  it("adds, removes and changes a view", () => {
    expect(lines(base(), edit((m) => { m.views.push({ id: "t", block: "table", title: "All", object: "visits" }); }))).toEqual(["adds the view «All»"]);
    expect(lines(base(), edit((m) => { m.views.pop(); }))).toEqual(["removes the view «Board»"]);
    expect(lines(base(), edit((m) => { m.views[0].title = "Flow"; }))).toEqual(["renames the view «Board» to «Flow»"]);
    expect(lines(base(), edit((m) => { m.views[0].object = "units"; }))).toEqual(["moves the view «Board» to the record type «units»"]);
    expect(lines(base(), edit((m) => { m.views[0].block = "table"; }))).toEqual(["changes the view «Board» from «board» to «table»"]);
  });
  const rec = (verbs: string[], obj = "units") => verbs.map((v) => ({ id: `${obj}_${v}`, uses: `object:${obj}.${v}` }));
  const ALL = ["list", "get", "create", "update", "delete"];
  it("folds the five record actions of one record type into one line", () => {
    const withAll = edit((m) => { m.actions.push(...(rec(ALL) as never[])); });
    expect(lines(base(), withAll)).toEqual(["adds the record actions of «Units» (list, open, create, change, delete)"]);
  });
  it("lists only the record actions that are there", () => {
    const some = edit((m) => { m.actions.push(...(rec(["get", "list"]) as never[])); });
    expect(lines(base(), some)).toEqual(["adds the record actions of «Units» (list, open)"]);
  });
  it("keeps a custom action on its own line beside a full set", () => {
    const mix = edit((m) => { m.actions.push(...(rec(ALL) as never[]), { id: "ship", uses: "x.y", title: "Ship" } as never); });
    expect(lines(base(), mix)).toEqual(["adds the record actions of «Units» (list, open, create, change, delete)", "adds the action «Ship»"]);
  });
  it("folds a removal, and each record type on its own", () => {
    const withAll = edit((m) => { m.actions.push(...(rec(ALL) as never[]), ...(rec(["list"], "visits") as never[])); });
    expect(lines(withAll, base())).toEqual(["removes the record actions of «Units» (list, open, create, change, delete)", "removes the record actions of «visits» (list)"]);
  });
  it("reads the rule from uses and not from the id", () => {
    const odd = edit((m) => { m.actions.push({ id: "units_list", uses: "custom.thing" } as never); });
    expect(lines(base(), odd)).toEqual(["adds the action «units_list»"]);
    const renamed = edit((m) => { m.actions.push({ id: "see_all", uses: "object:units.list" } as never); });
    expect(lines(base(), renamed)).toEqual(["adds the record actions of «Units» (list)"]);
  });
  it("says makes for a first version, and counts the cap on folded lines", () => {
    const withAll = edit((m) => { m.actions.push(...(rec(ALL) as never[])); });
    expect(diffLines(diffManifests(null, withAll), 12, true)).toContain("makes the record actions of «Units» (list, open, create, change, delete)");
    const many = edit((m) => { for (let i = 0; i < 3; i++) m.objects.push({ name: `o${i}`, fields: [] } as never); m.actions.push(...(rec(ALL) as never[])); });
    const out = diffLines(diffManifests(base(), many), 3);
    expect(out).toHaveLength(4);
    expect(out[3]).toBe("and 1 more change");
  });
  it("adds and removes an action", () => {
    expect(lines(base(), edit((m) => { m.actions.push({ id: "n", uses: "x", title: "New" }); }))).toEqual(["adds the action «New»"]);
    const custom = edit((m) => { m.actions.push({ id: "n", uses: "x", title: "New" }); });
    expect(lines(custom, base())).toEqual(["removes the action «New»"]);
    expect(lines(base(), edit((m) => { m.actions.pop(); }))).toEqual(["removes the record actions of «visits» (open)"]);
  });
  it("says a generic line for any other part", () => {
    const withSkill = { ...base(), skill: { description: "x" } };
    expect(lines(base(), withSkill)).toEqual(["changes the skill of the app"]);
    expect(lines(base(), { ...base(), custom: 1 })).toEqual(["changes the custom"]);
  });
  it("lists what a first version makes", () => {
    const out = diffLines(diffManifests(null, base()), 12, true);
    expect(out).toEqual(["makes the record type «Units»", "makes the record type «visits»", "makes the view «Board»", "makes the record actions of «visits» (open)"]);
  });
  it("caps the list and counts the rest", () => {
    const big = edit((m) => { for (let i = 0; i < 15; i++) m.objects.push({ name: `o${i}`, fields: [] } as never); });
    const out = diffLines(diffManifests(base(), big), 12);
    expect(out).toHaveLength(13);
    expect(out[12]).toBe("and 3 more changes");
    expect(diffLines(diffManifests(base(), edit((m) => { m.objects.push({ name: "a", fields: [] } as never); m.objects.push({ name: "b", fields: [] } as never); })), 1)[1]).toBe("and 1 more change");
  });
  it("cuts a hostile name and drops its hidden characters", () => {
    expect(cleanName("A‮b​c\u0000d")).toBe("Abcd");
    expect(cleanName("x".repeat(80))).toHaveLength(36);
    expect(cleanName("«evil» and »more«")).not.toMatch(/[«»]/);
    const bad = edit((m) => { m.views.push({ id: "z", block: "table", title: `«x»‮${"y".repeat(60)}`, object: "visits" }); });
    const [line] = lines(base(), bad);
    expect(line).not.toContain("‮");
    expect(line.match(/«/g)).toHaveLength(1);
    expect(line.length).toBeLessThan(70);
  });
});

// Task 6867. Mutations: drop a line of `diffWrites` or of `diffObjects`, or stand `diffWrites` after `diffObjects`.
describe("who writes the records, and the other settings of a record type", () => {
  const pay = (more: object, app: object = {}) => ({
    ...base(), ...app, objects: [{ name: "pay", label: "Pay", fields: [{ key: "sum", type: "number" }], ...more }, { name: "claims", label: "Claims", fields: [] }, { name: "trips", fields: [] }],
  });
  const OTHER = { name: "Trips" };
  const RENAME = "renames the app from «Visits» to «Trips»";
  it("says who can write, first, also beside another change", () => {
    expect(lines(pay({ writer: "pay.post" }), pay({}, OTHER))).toEqual(["changes who can write to «Pay»: no longer only the module «pay.post»", RENAME]);
    expect(lines(pay({}), pay({ writer: "pay.post" }, OTHER))).toEqual(["changes who can write to «Pay»: only the module «pay.post» from now on", RENAME]);
    expect(lines(pay({ writer: "a" }), pay({ writer: "b" }, OTHER))).toEqual(["changes who can write to «Pay»: the module «b», and no longer «a»", RENAME]);
  });
  it("says when a saved record becomes final, and when that ends", () => {
    expect(lines(pay({}), pay({ append_only: true }, OTHER))).toEqual(["makes each saved record of «Pay» final: nobody can change or delete it", RENAME]);
    expect(lines(pay({ append_only: true }), pay({}, OTHER))).toEqual(["stops keeping the saved records of «Pay» final", RENAME]);
  });
  it("says it for a new record type and for a first version too", () => {
    const doc = pay({ writer: "pay.post", append_only: true });
    const TWO = ["changes who can write to «Pay»: only the module «pay.post» from now on", "makes each saved record of «Pay» final: nobody can change or delete it"];
    expect(lines({ ...doc, objects: doc.objects.slice(1) }, doc)).toEqual([...TWO, "adds the record type «Pay»"]);
    expect(diffLines(diffManifests(null, doc), 2, true).slice(0, 2)).toEqual(TWO);
  });
  // Review of task 6867, finding 1. Mutations: no `diffWriteGrants`, `seers` keeps the write right, or no `write-other`.
  it("says who gets and who loses the write right in the access of a record type", () => {
    const may = (...grants: [string, unknown, boolean][]) => pay({ access: grants.map(([role, read, write]) => ({ role, read, ...(write ? { write: "all" } : {}) })) });
    const mine = { where: "by = $me" };
    expect(lines(may(["clerk", "all", false]), may(["clerk", "all", true]))).toEqual(["lets the role «clerk» write to «Pay»"]);
    expect(lines(may(["clerk", "all", true]), may(["clerk", "all", false]))).toEqual(["stops the role «clerk» from writing to «Pay»"]);
    expect(lines(may(["clerk", mine, true]), may(["clerk", "all", true]))).toEqual(["changes what the role «clerk» can write in «Pay»", "changes who can see «Pay»"]);
    const hides = (hide: string[]) => pay({ access: [{ role: "clerk", read: "all", write: "all", hide }] });
    expect(lines(hides(["sum"]), hides([]))[0]).toBe("changes what the role «clerk» can write in «Pay»");
    const shows = (reveal: unknown[]) => pay({ access: [{ role: "clerk", read: "all", write: "all", reveal }] });
    expect(lines(shows([]), shows(["sum"]))).toContain("changes what the role «clerk» can write in «Pay»");
    expect(lines(shows([{ toString: 1 }]), shows([{ toString: 2 }]))).not.toEqual([]);
    // Only the role App editor writes a record type with no `access`. Mutation: `writersOf` gives no EDITOR.
    expect(lines(may(["clerk", "all", true]), pay({}))).toEqual(["lets the role «App editor» write to «Pay»", "stops the role «clerk» from writing to «Pay»", "changes who can see «Pay»"]);
    expect(lines(pay({}), may(["clerk", "all", true])).slice(0, 2)).toEqual(["lets the role «clerk» write to «Pay»", "stops the role «App editor» from writing to «Pay»"]);
    const post = (write?: string) => pay({ writer: "pay.post", access: [{ role: "clerk", read: "all", write }] });
    expect(lines(post(), post("all"))).toEqual(["lets the role «clerk» write to «Pay» through the module «pay.post»"]);
    expect(lines(may(["clerk", "all", true]), may(["clerk", "all", true]))).toEqual([]);
  });
  it("says nothing about access for another order or another form of the same grants", () => {
    const a = { role: "clerk", read: { where: "by = $me" }, write: "all", hide: ["x", "y"] };
    const b = { role: "boss", read: "all" };
    const c = { role: "clerk", read: { where: "by=$me" }, write: "all", hide: ["y", "x"] };
    expect(lines(pay({ access: [a, b] }), pay({ access: [{ ...b, write: null, hide: [] }, c] }, OTHER))).toEqual([RENAME]);
  });
  it("says something for a broken grant that gains the write right", () => {
    for (const role of [5, "", undefined]) {
      expect(lines(pay({ access: [{ role, read: "all" }] }), pay({ access: [{ role, read: "all", write: "all" }] }, OTHER))).toContain("changes who can see «Pay»");
    }
    const two = (first: boolean) => pay({ access: [first, !first].map((w) => ({ role: "c", read: "all", ...(w ? { write: "all" } : {}) })) });
    expect(lines(two(true), two(false))).toEqual(["changes who can see «Pay»"]);
    expect(lines(pay({}), pay({ access: 7 }, OTHER))).toContain("changes who can see «Pay»");
  });
  it("says a new key that goes to false", () => {
    expect(lines(pay({}), pay({ later: false }, OTHER))).toEqual([RENAME, "changes other settings of «Pay»"]);
  });
  it("says something for a broken value, and never an empty name", () => {
    for (const broken of [{ writer: "" }, { writer: {} }, { append_only: "yes" }, { notes_of: 7 }]) {
      expect(lines(pay({}), pay(broken, OTHER))).toEqual([RENAME, "changes other settings of «Pay»"]);
    }
    expect(lines(pay({ writer: "x" }), pay({ writer: { a: 1 } }))[0]).toBe("changes who can write to «Pay»: no longer only the module «x»");
  });
  it("says whose comments a record type holds", () => {
    expect(lines(pay({}), pay({ notes_of: "claims" }, OTHER))).toEqual([RENAME, "makes «Pay» hold the comments of «Claims»"]);
    expect(lines(pay({ notes_of: "claims" }), pay({ notes_of: "trips" }))).toEqual(["makes «Pay» hold the comments of «trips», and no longer of «Claims»"]);
    expect(lines(pay({ notes_of: "claims" }), pay({}))).toEqual(["stops «Pay» from holding the comments of «Claims»"]);
  });
  it("gives no line for a default that a version writes out", () => {
    const full = { writer: null, append_only: false, notes_of: null, record: null, samples: [], search: null, rules: [], access: null };
    expect(lines(pay({}), pay(full, OTHER))).toEqual([RENAME]);
    expect(lines(pay(full), pay({}, OTHER))).toEqual([RENAME]);
  });
  it("names both the label and the key when two record types share the label", () => {
    const two = (writer?: string) => ({ ...base(), objects: [{ name: "pay", label: "Pay", fields: [], writer }, { name: "pay2", label: "Pay", fields: [] }] });
    expect(lines(two("x"), two())[0]).toBe("changes who can write to «Pay (pay)»: no longer only the module «x»");
    const notes = (of?: string) => ({ ...base(), objects: [{ name: "n", label: "N", fields: [], notes_of: of }, ...two().objects] });
    expect(lines(notes(), notes("pay2"))).toEqual(["makes «N» hold the comments of «Pay (pay2)»"]);
  });
  it("says a change of the search once", () => {
    const find = (fields: string[] | null, listed = true) => pay(fields ? { search: { fields, semantic: true } } : {}, listed ? { shell: { search: ["pay"] } } : {});
    expect(lines(find(null), find(["sum"])).filter((l) => l.includes("«Pay»"))).toHaveLength(1);
    expect(lines(find(["a", "b"]), find(["b", "a"]))).toEqual(["changes other settings of «Pay»"]);
    expect(lines(find(null, false), find(["sum"], false))).toEqual(["changes other settings of «Pay»"]);
  });
  // A key that the server adds to a record type needs a value here, so nobody forgets its line.
  const VALUES: Record<string, unknown> = {
    label: "Payments", fields: [], rules: [{ kind: "unique" }], access: [{ role: "clerk", read: "all" }], record: { tabs: ["files"] },
    append_only: true, writer: "pay.post", notes_of: "claims", samples: [{ sum: 1 }], search: { fields: ["sum"], semantic: true },
  };
  const file = resolve(__dirname, "../../../../../packages/acb_common/acb_common/studio_manifest.schema.json");
  const keys = Object.keys(JSON.parse(readFileSync(file, "utf-8")).$defs.ObjectDef.properties).filter((k) => k !== "name");
  it("knows each key of a record type of the manifest", () => {
    expect(Object.keys(VALUES).sort()).toEqual([...keys].sort());
  });
  it.each([...keys, "a_new_key"])("says something about a change of %s beside another change", (key) => {
    const said = lines(pay({}), pay({ [key]: VALUES[key] ?? 1 }, OTHER));
    expect(said).toContain(RENAME);
    expect(said.filter((l) => l !== RENAME && /«Pay(ments)?»/.test(l))).not.toEqual([]);
  });
});
