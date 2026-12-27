/**
 * BRAIN-5d-2 fence: which fields of the record a Studio write step can take,
 * and what the form says at a value that the gateway refuses.
 *
 * `recordValues.json` holds the rules and the forms that
 * `tests/unit/test_workflows_node_offer.py` runs over the gateway, so the two
 * sides read one file.
 *
 * Mutations (each was run, and each turned this file red):
 * M1. Drop `!f.refusal` from `offeredFields`: "offers only the fields that the gateway takes".
 * M2. Drop the `many` test of `fits`: the same case.
 * M3. Let `referenceKey` find the form inside a text: "reads a value as the gateway reads it".
 * M4. Let `valueTriggers` name a source with no kind of record: "offers no picker, and says why".
 * M12. Read no `lookup` in `closedTarget`, or drop `row?.fill` or the `autonumber` of it: "offers a list exactly when".
 * M13. Drop the `cardHides` part of `targetProblem`: the same case, and "blocks the save at a field that a card hides".
 * M5. Keep `source` in the patch with no taken value: "saves the whole value and its source".
 * M14. Drop the test of `activeElement` in `focusLostList`, or its call in `RecordValues.tsx`: "gives a lost focus to the control".
 * BRAIN-5g-2, a link to a CRM record:
 * M30. Drop the test of the kinds from `fits`: "offers a link exactly when".
 * M31. Read `to` in place of the kind of `values.links`: the same case.
 * M32. Drop `isLinesField` or `Object.hasOwn` from `linkKind`: the same case.
 * M33. Offer a link with no `values.links`: "offers no link when the gateway sends no kinds".
 */
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

import { FIELD_TYPE_LIST } from "@/lib/studio/blocks";
import type { FieldSpec } from "@/lib/studio/fieldCheck";
import { fieldSpecs } from "@/lib/studio/packagePreview";
import { PackageReadError, StudioOff, type ObjectRow, type PackageDetail } from "@/lib/studio/realDoor";

import {
  BAD_FORM,
  NOT_READ,
  NO_SOURCE,
  NO_TRIGGER,
  OTHER_APP,
  OTHER_LIST,
  activeSource,
  closedTarget,
  emptyNote,
  fixedData,
  focusLostList,
  gives,
  noPickerReason,
  offeredFields,
  otherStarts,
  readSourceApps,
  recordReference,
  linkKind,
  linkNote,
  sameWords,
  sourceOf,
  sourceView,
  storedTaken,
  takenProblem,
  targetFields,
  takenWords,
  valueTriggers,
  withTaken,
  withoutList,
  type Target,
  type ValueSource,
} from "./recordValues";
import { dataEdit, pickPatch, referenceKey, storedSummary, uneditableReason } from "./studioWrite";
import type { RecordWrite, TriggerSpec } from "./types";

const FILE = JSON.parse(readFileSync(new URL("./recordValues.json", import.meta.url), "utf8"));
const A = "11111111-1111-4111-8111-111111111111";
const B = "22222222-2222-4222-8222-222222222222";
const rw: RecordWrite = {
  open_cards_max: 5, blocked: null, values: FILE.values, secret_names: { parts: ["token"], pairs: ["api_key"] },
};
const rules = FILE.values;
const REQUEST: ValueSource = { package_id: A, object: "request" };

const field = (key: string, type: string, more: object = {}) => ({
  key, type, label: `${key[0].toUpperCase()}${key.slice(1)}`, required: false, many: false, options: null, to: null, hot: false, ...more,
});
const app = (over: Partial<PackageDetail> = {}): PackageDetail => ({
  id: A, name: "Purchases", access: "owner", views: [], pages: [], nav: [],
  actions: [{ id: "list_requests", uses: "object:request.list" }],
  objects: [{
    id: "o1", name: "request", label: "Request",
    fields: [
      field("need", "text"), field("why", "longText"), field("tags", "text", { many: true }), field("due", "date"),
      field("urgent", "checkbox"), field("link", "relation", { to: "request" }), field("scan", "file"),
      field("salary", "text", { sensitivity: "personal" }), field("door_token", "text"),
      field("total", "text"), field("copy", "text"), field("sum", "text"),
    ],
    rules: [{ kind: "formula", target: "total" }, { kind: "lookup", target: "copy" }, { kind: "rollup", target: "sum" }, { kind: "range", target: "need" }],
  }],
  ...over,
});
const event = (package_id = A, object = "request", more: Record<string, unknown> = {}): TriggerSpec => ({
  kind: "event", enabled: true,
  config: { source: "studio", event_type: "studio.record.created", ...more, filter: { package_id, object, ...(more.filter as object) } },
});
const schedule: TriggerSpec = { kind: "schedule", enabled: true, config: {} };
const to = (type: string, more: object = {}): FieldSpec => ({ key: "title", type, label: "Title", ...more }) as FieldSpec;
const view = sourceView(REQUEST, app(), rw);
const one = valueTriggers([event()], rules);
const targetOf = (fields: object[], kinds: object[] = [], verb: Target["verb"] = "create") => ({
  verb, actionId: "add", object: { id: "t", name: "job", label: "Job", fields, rules: kinds } as unknown as ObjectRow,
});
const plain = targetOf([]);
const keys = (f: FieldSpec, v = view) => offeredFields(v, f, plain, rw).map((o) => o.key);

describe("the form of a value", () => {
  it("reads a value as the gateway reads it", () => {
    for (const c of FILE.forms) expect(referenceKey(c.value), JSON.stringify(c.value)).toBe(c.key);
    for (const c of FILE.sources) expect(sourceOf(c.source) !== null, JSON.stringify(c.source)).toBe(c.ok);
    expect(referenceKey(recordReference("need"))).toBe("need");
  });
});

describe("the fields that the picker offers", () => {
  it("offers only the fields that the gateway takes", () => {
    expect(keys(to("text"))).toEqual(["need"]);
    expect(keys(to("text", { many: true }))).toEqual(["tags"]);
    expect(keys(to("longText"))).toEqual(["why"]);
    expect(keys(to("date"))).toEqual(["due"]);
    expect(keys(to("checkbox"))).toEqual(["urgent"]);
    expect(keys(to("number"))).toEqual([]);
    // No type that the gateway does not copy, also when both sides have it.
    for (const type of ["relation", "file"]) expect(keys(to(type)), type).toEqual([]);
  });

  it("offers nothing for a field that the card hides", () => {
    expect(keys(to("text", { sensitivity: "restricted" }))).toEqual([]);
    expect(keys(to("text", { key: "api_key_2" }))).toEqual([]);
  });

  it("reads an installed app as the member: only a list that it shows, and only the fields that it opens", () => {
    const can = { request: { verbs: [], closed: [], unread: ["need"], noNew: [] } } as unknown as PackageDetail["can"];
    expect(keys(to("text"), sourceView(REQUEST, app({ access: "viewer" }), rw))).toEqual(["need"]);
    expect(keys(to("text"), sourceView(REQUEST, app({ access: "viewer", can }), rw))).toEqual([]);
    const shut = sourceView(REQUEST, app({ access: "viewer", actions: [{ id: "add", uses: "object:request.create" }] }), rw);
    expect(shut.problem).toContain("does not show this kind of record");
    expect(keys(to("text"), shut)).toEqual([]);
    // The owner of the app reads the list without such an action.
    expect(sourceView(REQUEST, app({ actions: [] }), rw).problem).toBeNull();
  });
});

describe("what starts the workflow", () => {
  const why = (triggers: TriggerSpec[]) => noPickerReason(valueTriggers(triggers, rules));

  it("offers no picker, and says why", () => {
    expect(why([event()])).toBeNull();
    expect(why([event(A, "request", { event_type: "" })])).toBeNull();
    expect(why([])).toContain("No record change starts this workflow");
    expect(why([schedule])).toContain("Only a schedule starts this workflow");
    expect(why([event(A, "request", { event_type: "studio.record.deleted" })])).toContain("Only a deleted record");
    expect(why([event(A, "request", { event_type: "", filter: { op: "delete" } })])).toContain("Only a deleted record");
    for (const t of [event("", ""), event(A, ""), event("", "request")]) expect(why([t])).toContain("one app and one kind of record");
    expect(why([{ ...event(), enabled: false }])).toContain("No record change");
    // A trigger whose event and whose operation do not agree starts nothing.
    expect(why([event(A, "request", { filter: { op: "update" } })])).toContain("No record change");
  });

  it("takes the values from one source only", () => {
    const two = valueTriggers([event(), event(B, "order"), event(), schedule], rules);
    expect(two.sources).toEqual([REQUEST, { package_id: B, object: "order" }]);
    expect(activeSource({}, two, null)).toEqual(REQUEST);
    expect(activeSource({}, two, two.sources[1])).toEqual(two.sources[1]);
    // A taken value holds the source, whatever the owner chose before.
    expect(activeSource({ title: { key: "need", source: REQUEST } }, two, two.sources[1])).toEqual(REQUEST);
    expect(otherStarts(two, REQUEST)).toBe(
      "A run that a schedule or another kind of record starts stops at this step, because it does not have these values.");
    expect(otherStarts(one, REQUEST)).toBeNull();
  });
});

describe("a stored value that the gateway refuses", () => {
  const says = (key: string | null, f = to("text"), source: ValueSource | null = REQUEST, triggers = one, v = view) =>
    takenProblem(f, { key, source }, triggers, activeSource({}, triggers, null), v, plain, rw, rules);

  it("accepts the good value", () => {
    expect(says("need")).toBeNull();
    // While the app is on its way, the form says nothing at the field.
    expect(takenProblem(to("text"), { key: "zzz", source: REQUEST }, one, REQUEST, undefined, plain, rw, rules)).toBeNull();
  });

  it("says each reason in plain words", () => {
    expect(says(null)).toBe(BAD_FORM);
    expect(says("due")).toContain("does not hold the same kind of value");
    expect(says("tags")).toContain("does not hold the same kind of value");
    expect(says("link", to("relation"))).toContain("A step cannot copy the link of Link to this field.");
    expect(says("link")).toContain("does not hold the same kind of value");
    expect(says("salary")).toContain("sensitive field");
    expect(says("door_token")).toContain("holds a secret");
    for (const key of ["total", "copy", "sum"]) expect(says(key), key).toContain("computes");
    expect(says("gone")).toContain('has no field "gone" now');
    expect(says("need", to("text"), null)).toBe(NO_SOURCE);
    expect(says("need", to("text"), { package_id: B, object: "request" })).toBe(OTHER_APP);
    expect(says("need", to("text"), { package_id: A, object: "order" })).toBe(OTHER_LIST);
    expect(says("need", to("text"), REQUEST, valueTriggers([schedule], rules))).toBe(NO_TRIGGER);
    expect(says("need", to("text"), REQUEST, one, sourceView(REQUEST, null, rw))).toContain("gone, or you cannot open it");
    expect(says("need", to("text"), REQUEST, one, sourceView(REQUEST, app({ objects: [] }), rw))).toContain("does not have this kind of record");
  });

  it("keeps a stored value that a wide trigger can give", () => {
    const wide = valueTriggers([event(A, "")], rules);
    expect(gives(wide, REQUEST)).toBe(true);
    expect(gives(wide, { package_id: B, object: "request" })).toBe(false);
    expect(says("need", to("text"), REQUEST, wide)).toBeNull();
  });

  it("names the app and the field, and never an id", () => {
    const words = takenWords({ key: "need", source: REQUEST }, view, to("text"), rules);
    expect(words).toEqual({ title: "Need", from: "From the Request in Purchases that starts the workflow" });
    expect(JSON.stringify(takenWords({ key: "need", source: REQUEST }, sourceView(REQUEST, null, rw), to("text"), rules))).not.toContain(A);
    expect(emptyNote(to("text", { required: true }), { key: "need", source: REQUEST }, view)).toContain("stops the run");
    expect(emptyNote(to("text"), { key: "need", source: REQUEST }, view)).toBeNull();
  });
});

describe("the field that gets the value", () => {
  interface Mark { why: string; takes: boolean; key?: string; rule?: string; only?: string; not?: string[]; field?: object }

  it("offers a list exactly when the gateway takes the value, for each type", () => {
    let taken = 0;
    for (const type of FIELD_TYPE_LIST) {
      for (const mark of FILE.targets.marks as Mark[]) {
        if ((mark.only && mark.only !== type) || mark.not?.includes(type)) continue;
        const key = mark.key ?? "into";
        const from = sourceView(REQUEST, app({
          objects: [{ id: "o1", name: "request", label: "Request", fields: [field("same", type)], rules: [] }],
        }), rw);
        for (const verb of ["create", "update"] as const) {
          const target = targetOf([field(key, type, mark.field)], mark.rule ? [{ kind: mark.rule, target: key }] : [], verb);
          const spec = fieldSpecs(target.object)[0];
          const wants = mark.takes && FILE.values.types.includes(type);
          const at = `${verb} ${type}: ${mark.why}`;
          expect(offeredFields(from, spec, target, rw).length > 0, at).toBe(wants);
          expect(takenProblem(spec, { key: "same", source: REQUEST }, one, REQUEST, from, target, rw, rules) === null, at).toBe(wants);
          if (wants) taken += 1;
        }
      }
    }
    expect(taken).toBe(FILE.values.types.length * 3 * 2);
    expect(Object.keys(FILE.targets.samples).sort()).toEqual(FILE.values.types);
  });

  it("says why no step sets a field, and what to do", () => {
    const kinds = [{ kind: "lookup", target: "copy" }];
    const rows = [field("copy", "text"), field("at", "datetime", { fill: "created" }), field("no", "autonumber"), field("need", "text")];
    const why = (key: string) => closedTarget(targetOf(rows, kinds), key, rules);
    expect(why("copy")).toBe("The app computes Copy, so a step cannot set it.");
    expect(why("at")).toBe("The app fills At by itself, so a step cannot set it.");
    expect(why("no")).toBe("The app fills No by itself, so a step cannot set it.");
    expect(why("need")).toBeNull();
    const says = (verb: Target["verb"]) => takenProblem(
      to("text", { key: "copy" }), { key: null, source: null }, one, REQUEST, view, targetOf(rows, kinds, verb), rw, rules);
    expect(says("create")).toContain("Leave it out.");
    expect(says("update")).toContain("Remove the field from this step.");
  });

  it("keeps a closed field in the form while the stored step sets it", () => {
    const target = targetOf([field("need", "text"), field("total", "text"), field("no", "autonumber"), field("rows", "relation", { to: "line", lines: "job" })],
      [{ kind: "formula", target: "total" }]);
    const shown = (data: object) => targetFields(target, data, rules).map((f) => f.key);
    expect(shown({})).toEqual(["need"]);
    expect(shown({ total: "x", no: "{{trigger.record.need}}", rows: [] })).toEqual(["need", "total", "no"]);
  });

  it("blocks the save at a field that a card hides", () => {
    const spec = to("text", { key: "api_key" });
    const said = takenProblem(spec, { key: "need", source: REQUEST }, one, REQUEST, view, plain, rw, rules);
    expect(said).toContain("The approval card must show each value");
    expect(withTaken(dataEdit([], {}), { api_key: { key: "need", source: REQUEST } }, { api_key: said! }, REQUEST, true).ok).toBe(false);
  });

  it("names no list where there is none", () => {
    expect(withoutList(BAD_FORM)).toBe("This value is in a form that the step cannot read. Type a fixed value with no {{ marks.");
    for (const text of [NO_SOURCE, OTHER_APP, OTHER_LIST]) {
      expect(withoutList(text)).toMatch(/\. Use a fixed value\.$/);
      expect(withoutList(text)).not.toContain("Pick");
    }
    expect(withoutList(NO_TRIGGER)).toBe(NO_TRIGGER);
  });
});

describe("a link to a CRM record (BRAIN-5g-2)", () => {
  interface Side { type?: string; to?: string; key?: string; rule?: string; many?: boolean }
  interface LinkCase { why: string; from: Side; into: Side; takes: boolean }
  const side = ({ type = "relation", key = "into", rule, ...more }: Side) => ({
    key, row: field(key, type, more), rules: rule ? [{ kind: rule, target: key }] : [],
  });
  const ask = (c: LinkCase, verb: Target["verb"], write = rw) => {
    const [from, into] = [side({ key: "same", ...c.from }), side(c.into)];
    const v = sourceView(REQUEST, app({ objects: [{ id: "o1", name: "request", label: "Request", fields: [from.row], rules: from.rules }] }), write);
    const target = targetOf([into.row], into.rules, verb);
    const spec = fieldSpecs(target.object)[0];
    return {
      offered: offeredFields(v, spec, target, write).map((o) => o.key), key: from.key,
      problem: takenProblem(spec, { key: from.key, source: REQUEST }, one, REQUEST, v, target, write, write.values!),
    };
  };
  const link = (more: object) => fieldSpecs({ fields: [field("customer", "relation", more)] as never })[0];
  const company = link({ to: "crm.company" });

  it("offers a link exactly when the gateway copies it", () => {
    for (const c of FILE.links as LinkCase[]) {
      for (const verb of ["create", "update"] as const) {
        const got = ask(c, verb);
        expect(got.offered, `${verb}: ${c.why}`).toEqual(c.takes ? [got.key] : []);
        expect(got.problem === null, `${verb}: ${c.why}`).toBe(c.takes);
        expect(got.problem ?? "").not.toMatch(/crm\.|relation/);
      }
    }
    expect((FILE.links as LinkCase[]).filter((c) => c.takes)).toHaveLength(9);
  });

  it("offers no link when the gateway sends no kinds", () => {
    const old = { ...FILE.values, links: undefined };
    for (const c of FILE.links as LinkCase[]) {
      const got = ask(c, "create", { ...rw, values: old });
      expect([got.offered, got.problem === null], c.why).toEqual([[], false]);
    }
    expect(ask(FILE.links[0], "create", { ...rw, values: old }).problem).toContain("does not hold the same kind of value");
    // The plain values do not need the key.
    expect(offeredFields(view, to("text"), plain, { ...rw, values: old }).map((o) => o.key)).toEqual(["need"]);
  });

  it("reads each kind and each old name from the gateway", () => {
    const moved = { ...FILE.values, links: { types: ["relation"], kinds: { "crm.firm": "crm.company" } } };
    expect(linkKind(link({ to: "crm.firm" }), moved)).toBe("crm.company");
    expect(linkKind(company, moved)).toBeNull();
  });

  it("says why a stored link does not fit", () => {
    const why = (from: object, into: object) => ask({ why: "", from, into, takes: false } as LinkCase, "create").problem;
    const COMPANY = { to: "crm.company" };
    expect(why({ to: "crm.contact" }, COMPANY)).toBe(
      "Same links to a contact, and this field links to a company. A step cannot change one into the other. Pick another field, or use a fixed value.");
    expect(why({ ...COMPANY, many: true }, COMPANY)).toContain("Same can hold more than one company, and this field holds only one.");
    expect(why(COMPANY, { ...COMPANY, many: true })).toContain("Same holds only one company, and this field can hold more than one.");
    expect(why({ to: "claim" }, COMPANY)).toContain(
      "It copies only a link to a company, a contact, a deal or a lead in the CRM.");
    expect(why({ ...COMPANY, sensitivity: "personal" }, COMPANY)).toContain("Same is a sensitive field.");
  });

  it("says what is copied and that the card shows the name", () => {
    const v = sourceView(REQUEST, app({ objects: [{ id: "o1", name: "request", label: "Request", rules: [], fields: [
      field("customer", "relation", { to: "crm.account" }), field("firms", "relation", { to: "crm.company", many: true })] }] }), rw);
    const title = (key: string, into: FieldSpec) => takenWords({ key, source: REQUEST }, v, into, rules).title;
    expect(title("customer", company)).toBe("Customer (the same company)");
    expect(title("firms", link({ to: "crm.company", many: true }))).toBe("Firms (the same companies)");
    // A link that does not fit is not "the same".
    expect(title("customer", link({ to: "crm.contact" }))).toBe("Customer");
    expect(linkNote(company, rules)).toBe(
      "The approval card shows the name of the company before you say yes. If you cannot open that company in the CRM, the step stops.");
    expect(linkNote(link({ to: "crm.deal", many: true }), rules)).toContain("the names of the deals before you say yes");
    expect([linkNote(to("text"), rules), sameWords(to("text"), rules), sameWords(null, rules)]).toEqual([null, null, null]);
  });

  it("saves the whole value, and shows another member words with no id", () => {
    const edit = withTaken(dataEdit([], {}), { customer: { key: "customer", source: REQUEST } }, {}, REQUEST, true);
    expect(edit.ok && edit.patch).toMatchObject({ data: { customer: "{{trigger.record.customer}}" }, source: REQUEST });
    const text = JSON.stringify(storedSummary({ package_id: A, action: "add", source: REQUEST,
      data: { customer: "{{trigger.record.customer}}", payer: { id: B } } }, "Pay", true));
    expect(text).toContain('Taken from the field \\"customer\\" of the record that starts the workflow');
    expect(text).toContain("Linked item");
    for (const id of [A, B]) expect(text).not.toContain(id);
  });
});

describe("the read of the source apps", () => {
  it("tells an app that is gone from a read that broke", async () => {
    const read = async (id: string) => {
      if (id === B) throw new StudioOff();
      return app();
    };
    expect(await readSourceApps([A, B], read)).toEqual({ [A]: app(), [B]: null });
    await expect(readSourceApps([A], async () => { throw new PackageReadError("broke", 502); })).rejects.toThrow("broke");
  });
});

describe("the stored step and the save", () => {
  const fields = [to("text"), to("checkbox", { key: "urgent" }), to("text", { key: "note" })];
  const config = { data: { title: "{{trigger.record.need}}", urgent: "{{step.x}}", note: "Hi {{x}}" }, source: REQUEST };
  const drafts = { title: "", urgent: false, note: "Hi {{x}}" };

  it("holds each value that no control can show", () => {
    expect(fixedData(fields, config.data)).toEqual({ note: "Hi {{x}}" });
    expect(storedTaken(fields, config, drafts)).toEqual({
      title: { key: "need", source: REQUEST }, urgent: { key: null, source: null },
    });
  });

  it("saves the whole value and its source, and drops the source after the last one", () => {
    const edit = dataEdit([fields[2]], { note: "Hi" });
    const taken = { title: { key: "need", source: REQUEST } };
    expect(withTaken(edit, taken, {}, REQUEST, true)).toEqual({
      ok: true, patch: { data: { note: "Hi", title: "{{trigger.record.need}}" }, record_id: undefined, source: REQUEST },
    });
    const none = withTaken(edit, {}, {}, REQUEST, true);
    expect(none.ok && "source" in none.patch && none.patch.source === undefined).toBe(true);
  });

  it("saves nothing while a value is refused or not checked", () => {
    const edit = dataEdit([fields[2]], { note: "Hi" });
    const taken = { title: { key: "need", source: REQUEST } };
    expect(withTaken(edit, taken, { title: "no" }, REQUEST, true).ok).toBe(false);
    expect(withTaken(edit, taken, {}, REQUEST, false)).toEqual({ ok: false, errors: {}, message: NOT_READ });
    expect(withTaken(dataEdit([fields[2]], drafts), {}, {}, null, true)).toMatchObject({ ok: false, errors: { note: BAD_FORM } });
  });

  it("drops the source with the values, at a pick of another app or action", () => {
    for (const key of ["package_id", "action"] as const) {
      const patch = pickPatch({ package_id: A, action: "add", ...config }, key, B);
      expect(patch && "source" in patch).toBe(true);
      expect(pickPatch({ package_id: A, action: "add", data: {} }, key, B)).not.toHaveProperty("source");
    }
  });

  it("knows the source only when the org can take values", () => {
    const step = { package_id: "", action: "", data: {}, source: REQUEST };
    expect(uneditableReason(step, undefined, undefined, null)).toContain("does not know");
    expect(uneditableReason(step, undefined, undefined, null, true)).toBeNull();
    expect(uneditableReason({ ...step, title: "x" }, undefined, undefined, null, true)).toContain("does not know");
  });

  it("gives another member words, and no id", () => {
    const step = { package_id: A, action: "add", record_id: B, ...config };
    const text = JSON.stringify(storedSummary(step, undefined, true));
    expect(text).toContain('Taken from the field \\"need\\" of the record that starts the workflow');
    expect(text).not.toContain(A);
    expect(text).not.toContain(B);
    expect(JSON.stringify(storedSummary(step))).toContain(A);
  });
});

describe("the focus after a choice", () => {
  it("gives a lost focus to the control of the field, and leaves each other focus", () => {
    const focused: string[] = [];
    const body = {};
    const doc = (activeElement: unknown) => ({
      activeElement, body,
      querySelector: (s: string) => (s === '[data-field="title"] label' ? { htmlFor: "f-title" } : null),
      getElementById: (id: string) => ({ focus: () => { focused.push(id); } }),
    });
    focusLostList(doc({}), "title"); // the list is still there, and it has the focus
    focusLostList(doc(body), "");
    focusLostList(doc(body), "gone");
    expect(focused).toEqual([]);
    focusLostList(doc(body), "title");
    focusLostList(doc(null), "title");
    expect(focused).toEqual(["f-title", "f-title"]);
    const form = readFileSync(new URL("../components/RecordValues.tsx", import.meta.url), "utf8");
    expect(form).toContain("useEffect(() => focusLostList(document, fixed.key), [fixed]);");
    expect(form).toMatch(/if \(from === ""\) \{\s+setFixed\(/);
  });
});
