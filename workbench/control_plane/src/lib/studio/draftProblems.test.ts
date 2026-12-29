/**
 * STU-G3a fence (Problems): the panel runs structural checks in the browser and counts them.
 *
 * Mutation 1: make `checkDraft` return `[]` for a non-object. "gives one error for a draft that is no manifest" turns red.
 * Mutation 2: drop the unknown-object check of a view. "errors on a view of an unknown object" turns red.
 * Mutation 3: count a warning as an error in `countProblems`. "counts errors and warnings apart" turns red.
 * Mutation 4: change the header words in `problemsLine`. "writes the header" turns red.
 * Mutation 7: drop the `checkHeaderCounts` call. "warns on a header count with no list action" turns red.
 * Mutation 8: test `uses` with no `verbMap`. "warns when the only list action sets a value" turns red.
 * Mutation 9 (REL-R4a): take each dotted target again. Six cases of the shared table turn red.
 * Mutation 10 (REL-R4a): drop the held target. Two cases of the shared table turn red.
 * Mutation 11 (REL-R4a): add a target to `CORE_RELATION_TARGETS`. "holds the lists of the shared table" turns red.
 * Mutation 12 (REL-R4c-3): `coreKindOf` takes a declared `task` as the core target. Three cases of the
 * `core_kind_of` table turn red.
 */
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

import {
  CHAT_CAP, CORE_RELATION_TARGETS, CORE_TARGET_ALIASES, OTHER_APP_TARGET_RE, SYSTEM_OBJECT_TARGETS,
  checkDraft, countProblems, problemsLine,
} from "./draftProblems";
import { CORE_BARE_TARGETS, coreKindOf } from "./coreTargets";

interface TargetCase { name: string; to: string; objects: string[]; held?: string; held_key?: string; ok: boolean }
/** The shared table of the target rule (REL-R4a). `test_studio_core_names.py` reads it too. */
interface KindCase { name: string; to: unknown; objects: string[] | null; kind: string | null }
const TARGETS: {
  targets: { core: string[]; aliases: Record<string, string>; system: string[]; bare: string[] };
  cases: TargetCase[];
  core_kind_cases: KindCase[];
} = JSON.parse(readFileSync(new URL("../../../../../tests/fixtures/studio_relation_target_cases.json", import.meta.url), "utf8"));

const ok = {
  studio: 1, id: "train", name: "Train", purpose: "p",
  objects: [{ name: "m", fields: [{ key: "t", type: "text" }, { key: "s", type: "select", options: ["A"] }] }],
  actions: [{ id: "l", uses: "object:m.list" }],
  views: [{ id: "v", block: "table", object: "m" }],
};
const only = (m: unknown, sev: "error" | "warning") => checkDraft(m).filter((p) => p.severity === sev).map((p) => p.path);

describe("checkDraft", () => {
  it("finds nothing in a sound draft", () => {
    expect(checkDraft(ok)).toEqual([]);
  });

  it("gives one error for a draft that is no manifest, and never throws", () => {
    for (const bad of [null, undefined, 3, "x", [], [1]]) {
      const p = checkDraft(bad);
      expect(p).toHaveLength(1);
      expect(p[0]).toMatchObject({ severity: "error", path: "$" });
    }
    expect(() => checkDraft({ objects: [null, 4, { fields: [null] }], views: "x", actions: [3] })).not.toThrow();
  });

  it("does not warn that a form of a logic action shows nothing (STU task 4848)", () => {
    const logic = {
      ...ok, actions: [...ok.actions, { id: "post", uses: "logic:ops_post_stock" }],
      views: [...ok.views, { id: "move", block: "form", submit: "post", inputs: [{ key: "n", type: "text" }] }],
    };
    expect(only(logic, "warning")).not.toContain("$.views[1].object");
    const plain = { ...logic, views: [...ok.views, { id: "move", block: "form", submit: "l" }] };
    expect(only(plain, "warning")).toContain("$.views[1].object");
  });

  it("errors on a missing id, name and purpose, and a wrong version", () => {
    expect(only({}, "error")).toEqual(expect.arrayContaining(["$.studio", "$.id", "$.name", "$.purpose"]));
    expect(only({ ...ok, id: "Bad Id" }, "error")).toEqual(["$.id"]);
  });

  it("errors on a duplicate object, a duplicate field and an unknown field type", () => {
    const m = { ...ok, objects: [
      { name: "m", fields: [{ key: "t", type: "text" }, { key: "t", type: "wat" }] },
      { name: "m", fields: [{ key: "a", type: "text" }] },
    ] };
    expect(only(m, "error")).toEqual(
      expect.arrayContaining(["$.objects[1].name", "$.objects[0].fields[1].key", "$.objects[0].fields[1].type"]),
    );
  });

  it("errors on a relation with no target or an unknown target", () => {
    const m = { ...ok, objects: [{ name: "m", fields: [{ key: "a", type: "relation" }, { key: "b", type: "relation", to: "zz" }] }] };
    expect(only(m, "error")).toEqual(["$.objects[0].fields[0].to", "$.objects[0].fields[1].to"]);
  });

  it("errors on a view of an unknown object, an unknown block and an action of an unknown object", () => {
    expect(only({ ...ok, views: [{ id: "v", block: "table", object: "zz" }] }, "error")).toEqual(["$.views[0].object"]);
    expect(only({ ...ok, actions: [{ id: "a", uses: "object:zz.list" }] }, "error")).toEqual(["$.actions[0].uses"]);
    expect(only({ ...ok, views: [{ id: "v", block: "nope", object: "m" }] }, "error")).toEqual(["$.views[0].block"]);
  });

  it("warns, and does not error, on an empty app, a select with no options and a missing list action", () => {
    expect(only({ ...ok, objects: [], actions: [], views: [] }, "warning")).toEqual(["$.objects"]);
    const m = { ...ok, objects: [{ name: "m", fields: [{ key: "s", type: "select" }] }], actions: [] };
    expect(only(m, "warning")).toEqual(["$.objects[0].fields[0].options", "$.actions"]);
    expect(only(m, "error")).toEqual([]);
  });

  const counted = (actions: unknown[], count: unknown = { object: "m" }) => ({
    ...ok, actions, pages: [{ id: "home", cells: [{ view: "v" }], header: { text: "Hi.", count } }],
  });
  const AT = "$.pages[0].header.count.object";

  it("warns on a header count with no list action, and names the fix", () => {
    const p = checkDraft(counted([{ id: "g", uses: "object:m.get" }])).filter((x) => x.path === AT);
    expect(p).toEqual([{
      severity: "warning", path: AT,
      message: "The header count of the home page does not show. Add an action that uses object:m.list.",
    }]);
  });

  it("warns when the only list action sets a value, because the door leaves it out", () => {
    const m = counted([{ id: "l", uses: "object:m.list", set: {} }]);
    expect(only(m, "warning")).toContain(AT);
  });

  it("does not warn with a list action, with no count, or for an object that the app does not have", () => {
    expect(checkDraft(counted(ok.actions))).toEqual([]);
    expect(only(counted([], null), "warning")).not.toContain(AT);
    expect(only(counted([], { object: "zz" }), "warning")).not.toContain(AT);
    expect(() => checkDraft({ ...ok, pages: [null, 3, { header: 4 }, { header: { count: "x" } }] })).not.toThrow();
  });

  it("warns on a draft over what a chat holds", () => {
    const big = { ...ok, purpose: "x".repeat(CHAT_CAP) };
    const w = checkDraft(big).find((p) => p.severity === "warning" && p.path === "$");
    expect(w).toBeTruthy();
    expect(w!.message).toMatch(/new, smaller app/);
  });
});

/**
 * STU-D13d fence: the draft check takes the `recordPdf` block, and gives the five problems of
 * `_check_record_pdf` in `studio_manifest.py` at the same paths.
 */
describe("checkDraft, the recordPdf block (D13d)", () => {
  const pdf = (view: Record<string, unknown> = {}, actions = [{ id: "l", uses: "object:m.list" }, { id: "r", uses: "object:m.render" }]) => ({
    ...ok,
    objects: [{ name: "m", fields: [{ key: "t", type: "text" }, { key: "f", type: "file" }, { key: "fs", type: "file", many: true }] }],
    actions,
    views: [{ id: "doc", block: "recordPdf", object: "m", fields: ["f"], ...view }],
  });

  it("takes a sound recordPdf view", () => {
    expect(checkDraft(pdf())).toEqual([]);
  });

  it("gives one error for each bad view, at the path of the server", () => {
    expect(only(pdf({ object: undefined }), "error")).toEqual(["$.views[0].object"]);
    expect(only(pdf({ fields: [] }), "error")).toEqual(["$.views[0].fields"]);
    expect(only(pdf({ fields: ["t"] }), "error")).toEqual(["$.views[0].fields[0]"]);
    expect(only(pdf({ fields: ["f", "fs"] }), "error")).toEqual(["$.views[0].fields"]);
    expect(only(pdf({ fields: ["fs"] }), "error")).toEqual(["$.views[0].fields[0]"]);
    expect(only(pdf({}, [{ id: "l", uses: "object:m.list" }]), "error")).toEqual(["$.views[0]"]);
  });

  it("gives no warning of a view with no object, because the error says it", () => {
    expect(only(pdf({ object: undefined }), "warning")).toEqual([]);
  });
});

/**
 * STU-LOOK-2c fence: the card list keys. The draft check gives the problems of `_check_card` in
 * `studio_manifest.py` at the same paths.
 */
describe("checkDraft, the card list (LOOK-2c)", () => {
  const cards = (view: Record<string, unknown> = {}) => ({
    ...ok,
    objects: [{ name: "m", fields: [{ key: "t", type: "text" }, { key: "f", type: "file" }] }],
    actions: [{ id: "l", uses: "object:m.list" }],
    views: [{ id: "c", block: "table", object: "m", emphasis: "card", cover: "f", ...view }],
  });

  it("takes a table view with emphasis card and a file cover, and one with neither key", () => {
    expect(checkDraft(cards())).toEqual([]);
    expect(checkDraft(cards({ cover: undefined }))).toEqual([]);
    expect(checkDraft(cards({ emphasis: undefined, cover: undefined }))).toEqual([]);
  });

  it("gives one error for each bad view, at the path of the server", () => {
    expect(only(cards({ block: "board", cover: undefined }), "error")).toEqual(["$.views[0].emphasis"]);
    expect(only(cards({ emphasis: undefined }), "error")).toEqual(["$.views[0].cover"]);
    expect(only(cards({ cover: "t" }), "error")).toEqual(["$.views[0].cover"]);
    expect(only(cards({ cover: "nope" }), "error")).toEqual(["$.views[0].cover"]);
    expect(only(cards({ object: undefined }), "error")).toEqual(["$.views[0].object"]);
    expect(only(cards({ emphasis: "hero", cover: undefined }), "error")).toEqual(["$.views[0].emphasis"]);
    expect(only(cards({ emphasis: 1, cover: undefined }), "error")).toEqual(["$.views[0].emphasis"]);
  });
});

/**
 * C8a fence (row rules): the browser check refuses a `where` on a field that is not a hot person
 * field, as `studio_access.check_access_fit` does on the server.
 * Mutation 5: drop the hot test of `checkAccess`. "refuses a where on a cold person field" turns red.
 * Mutation 6: drop the type test. "refuses a where on a field that is not a person" turns red.
 */
describe("checkDraft, the copy mark of an export (BRAIN-9c)", () => {
  // The twin of `test_a_copy_mark_is_the_value_true_or_no_key`. Mutation: drop the check of `copy` -> red.
  const give = (entry: Record<string, unknown>) => ({ ...ok, exports: [{ object: "m", fields: ["t"], ...entry }] });

  it("takes true or no key", () => {
    expect(checkDraft(give({}))).toEqual([]);
    expect(checkDraft(give({ copy: true }))).toEqual([]);
  });

  it.each([false, 1, "true", null, 0, []])("refuses %j", (copy) => {
    expect(only(give({ copy }), "error")).toEqual(["$.exports[0].copy"]);
  });
});

describe("checkDraft, the row rules of C8a", () => {
  const slip = (access: unknown[], fields?: unknown[]) => ({
    ...ok,
    roles: ["hr", "employee"],
    objects: [{
      name: "m",
      fields: fields ?? [{ key: "employee", type: "person", hot: true }, { key: "pay", type: "number" }],
      access,
    }],
  });
  const readsMe = { where: "employee = $me" };

  it("finds nothing in a sound access list", () => {
    expect(only(slip([{ role: "hr", read: "all", write: "all" }, { role: "employee", read: readsMe, hide: ["pay"] }]),
      "error")).toEqual([]);
  });

  it("refuses a where on a cold person field", () => {
    const cold = [{ key: "employee", type: "person" }, { key: "pay", type: "number" }];
    const p = checkDraft(slip([{ role: "employee", read: readsMe }], cold)).filter((x) => x.severity === "error");
    expect(p.map((x) => x.path)).toEqual(["$.objects[0].access[0].read"]);
    expect(p[0].message).toMatch(/must be hot/);
  });

  it("refuses a where on a field that is not a person", () => {
    const p = checkDraft(slip([{ role: "employee", read: { where: "pay = $me" } }])).filter((x) => x.severity === "error");
    expect(p.map((x) => x.path)).toEqual(["$.objects[0].access[0].read"]);
    expect(p[0].message).toMatch(/not a person field/);
  });

  it("refuses a read of another shape and a role that the app does not declare", () => {
    expect(only(slip([{ role: "boss", read: "some" }]), "error")).toEqual([
      "$.objects[0].access[0].role", "$.objects[0].access[0].read",
    ]);
  });

  it("asks for access on the lines of a table with access (fix round 1)", () => {
    const withLines = (lineAccess: unknown[] | undefined): unknown => ({
      ...ok,
      roles: ["hr"],
      objects: [
        { name: "m", fields: [{ key: "rows", type: "relation", to: "row", lines: "m" }],
          access: [{ role: "hr", read: "all" }] },
        { name: "row", fields: [{ key: "m", type: "relation", to: "m" }], access: lineAccess },
      ],
    });
    expect(only(withLines(undefined), "error")).toEqual(["$.objects[1]"]);
    expect(only(withLines([{ role: "hr", read: "all" }]), "error")).toEqual([]);
    // Fix round 4 (rule 19): a grant cannot hide the field that links a line to its record.
    expect(only(withLines([{ role: "hr", read: "all", hide: ["m"] }]), "error")).toEqual([
      "$.objects[1].access[0].hide",
    ]);
  });
});

describe("the count", () => {
  it("counts errors and warnings apart", () => {
    const p = [
      { severity: "error" as const, path: "a", message: "" }, { severity: "warning" as const, path: "b", message: "" },
      { severity: "warning" as const, path: "c", message: "" },
    ];
    expect(countProblems(p)).toEqual({ errors: 1, warnings: 2 });
  });
  it("writes the header", () => {
    expect(problemsLine([])).toBe("0 errors · 0 warnings");
    expect(problemsLine([{ severity: "warning", path: "x", message: "" }])).toBe("0 errors · 1 warning");
    expect(problemsLine([{ severity: "error", path: "x", message: "" }])).toBe("1 error · 0 warnings");
  });
});

describe("the target rule of a relation (REL-R4a, the shared table)", () => {
  const draftOf = (c: TargetCase, link: Record<string, unknown> | null) => ({
    studio: 1, id: "visits", name: "Visits", purpose: "Visits.",
    objects: c.objects.map((name, i) => ({
      name, fields: [{ key: "title", type: "text" }, ...(i === 0 && link ? [link] : [])],
    })),
    actions: [{ id: "find", uses: "object:visit.list" }],
  });

  it("holds the lists of the shared table", () => {
    expect(TARGETS.cases.length).toBeGreaterThanOrEqual(20);
    expect([...CORE_RELATION_TARGETS]).toEqual(TARGETS.targets.core);
    expect({ ...CORE_TARGET_ALIASES }).toEqual(TARGETS.targets.aliases);
    expect([...SYSTEM_OBJECT_TARGETS]).toEqual(TARGETS.targets.system);
    expect([...CORE_BARE_TARGETS]).toEqual(TARGETS.targets.bare);
  });

  it.each(TARGETS.cases)("gives the answer of the server: $name", (c) => {
    const draft = draftOf(c, { key: "link", type: "relation", to: c.to });
    const stored = c.held === undefined ? undefined
      : draftOf(c, { key: c.held_key ?? "link", type: "relation", to: c.held });
    const errors = checkDraft(draft, stored).filter((p) => p.severity === "error").map((p) => p.path);
    expect(errors).toEqual(c.ok ? [] : ["$.objects[0].fields[1].to"]);
  });

  it("takes a held target that only the stored objects hold, at its own field only", () => {
    // REL-R4a repair round 2: the draft dropped the field, and the live objects still hold it.
    const c = { name: "x", to: "crm.organization", objects: ["visit"], ok: true };
    const draft = draftOf(c, { key: "link", type: "relation", to: c.to });
    const dropped = draftOf(c, null);
    const rows = { objects: [{ name: "visit", fields: [{ key: "link", type: "relation", to: c.to }] }] };
    const errors = (stored: unknown) => checkDraft(draft, stored).filter((p) => p.severity === "error").map((p) => p.path);
    expect(errors([dropped, rows])).toEqual([]);
    expect(errors(dropped)).toEqual(["$.objects[0].fields[1].to"]);
    const moved = { objects: [{ name: "visit", fields: [{ key: "other", type: "relation", to: c.to }] }] };
    expect(errors([dropped, moved])).toEqual(["$.objects[0].fields[1].to"]);
  });

  it("names the targets that the server takes in the refusal of a dotted target", () => {
    const c = { name: "x", to: "crm.widget", objects: ["visit"], ok: false };
    const [problem] = checkDraft(draftOf(c, { key: "link", type: "relation", to: c.to }));
    for (const t of [...CORE_RELATION_TARGETS, "crm.account", "crm.product"]) expect(problem.message).toContain(t);
  });

  it("keeps the dotted shape of the server", () => {
    const read = (p: string) => readFileSync(new URL(`../../../../../packages/acb_common/acb_common/${p}`, import.meta.url), "utf8");
    const pattern = (src: string, name: string) => new RegExp(`^${name} = r"([^"]+)"`, "m").exec(src)![1];
    const app = pattern(read("app_manifests/base.py"), "APP_ID_PATTERN");
    const name = pattern(read("studio_fields.py"), "NAME_PATTERN");
    expect(read("studio_fields.py")).toContain('RELATION_TO_PATTERN = rf"{APP_ID_PATTERN}\\.{NAME_PATTERN}"');
    expect(OTHER_APP_TARGET_RE.source).toBe(`^${app}\\.${name}$`);
  });
});

describe("the core kind of a relation target (REL-R4c-3, the shared table)", () => {
  it("holds a table with each core target and the null answer", () => {
    expect(TARGETS.core_kind_cases.length).toBeGreaterThanOrEqual(20);
    const kinds = new Set(TARGETS.core_kind_cases.map((c) => c.kind));
    for (const k of [...CORE_RELATION_TARGETS, null]) expect(kinds.has(k), String(k)).toBe(true);
  });

  it.each(TARGETS.core_kind_cases)("gives the answer of core_kind_of: $name", (c) => {
    expect(coreKindOf(c.to, c.objects)).toBe(c.kind);
  });
});

/**
 * D22b-1: the quick checks of a notes object, the twin of `studio_manifest._check_notes` and
 * `_check_notes_actions`. Mutation: drop the `checkNotes` call, and each refusal case turns red.
 */
describe("a notes object (D22b-1)", () => {
  const notes = () => ({
    studio: 1, id: "desk", name: "Desk", purpose: "p",
    objects: [
      { name: "ticket", fields: [{ key: "title", type: "text" }] },
      {
        name: "comment", notes_of: "ticket", append_only: true as boolean,
        fields: [
          { key: "on", type: "relation", to: "ticket", hot: true, required: true } as Record<string, unknown>,
          { key: "body", type: "longText", required: true },
          { key: "author", type: "person", hot: true, fill: "author" },
          { key: "at", type: "datetime", hot: true, fill: "created" },
        ],
      } as Record<string, unknown>,
    ],
    actions: [
      { id: "lt", uses: "object:ticket.list" }, { id: "lc", uses: "object:comment.list" },
      { id: "post", uses: "object:comment.create" },
    ] as Record<string, unknown>[],
  });
  const errs = (m: unknown) => only(m, "error");

  it("takes the one shape", () => {
    expect(errs(notes())).toEqual([]);
  });

  it.each([
    ["names no object", (m: ReturnType<typeof notes>) => { m.objects[1].notes_of = "visit"; }, "$.objects[1].notes_of"],
    ["names itself", (m: ReturnType<typeof notes>) => { m.objects[1].notes_of = "comment"; }, "$.objects[1].notes_of"],
    ["has access", (m: ReturnType<typeof notes>) => { m.objects[1].access = [{ role: "r", read: "all" }]; }, "$.objects[1].notes_of"],
    ["has a parent with access", (m: ReturnType<typeof notes>) => { (m.objects[0] as Record<string, unknown>).access = [{ role: "r", read: "all" }]; }, "$.objects[1].notes_of"],
    ["is not append-only", (m: ReturnType<typeof notes>) => { m.objects[1].append_only = false; }, "$.objects[1].append_only"],
    ["has rules", (m: ReturnType<typeof notes>) => { m.objects[1].rules = [{ name: "u", kind: "unique", keys: ["body"] }]; }, "$.objects[1].rules"],
    ["has a fifth field", (m: ReturnType<typeof notes>) => { (m.objects[1].fields as unknown[]).push({ key: "mood", type: "text" }); }, "$.objects[1].fields"],
    ["has an author with no fill", (m: ReturnType<typeof notes>) => { delete (m.objects[1].fields as Record<string, unknown>[])[2].fill; }, "$.objects[1].fields"],
    ["has an on to another object", (m: ReturnType<typeof notes>) => { (m.objects[1].fields as Record<string, unknown>[])[0].to = "comment"; }, "$.objects[1].fields"],
    ["has a fill outside a notes object", (m: ReturnType<typeof notes>) => { (m.objects[0].fields as unknown[]).push({ key: "by", type: "person", fill: "author" }); }, "$.objects[0].fields[1].fill"],
    ["has an update action", (m: ReturnType<typeof notes>) => { m.actions.push({ id: "e", uses: "object:comment.update" }); }, "$.actions[3].uses"],
    ["has a delete action", (m: ReturnType<typeof notes>) => { m.actions.push({ id: "d", uses: "object:comment.delete" }); }, "$.actions[3].uses"],
    ["has an author that is required", (m: ReturnType<typeof notes>) => { (m.objects[1].fields as Record<string, unknown>[])[2].required = true; }, "$.objects[1].fields[2].required"],
    ["has an author that is a list", (m: ReturnType<typeof notes>) => { (m.objects[1].fields as Record<string, unknown>[])[2].many = true; }, "$.objects[1].fields[2].many"],
    ["has a fill on the body", (m: ReturnType<typeof notes>) => { (m.objects[1].fields as Record<string, unknown>[])[1].fill = "author"; }, "$.objects[1].fields[1].fill"],
    ["has a fill on on", (m: ReturnType<typeof notes>) => { (m.objects[1].fields as Record<string, unknown>[])[0].fill = "created"; }, "$.objects[1].fields[0].fill"],
    ["has a fill of the other type", (m: ReturnType<typeof notes>) => { (m.objects[1].fields as Record<string, unknown>[])[3].fill = "author"; }, "$.objects[1].fields[3].fill"],
    ["has a set of a filled field", (m: ReturnType<typeof notes>) => { m.actions.push({ id: "p2", uses: "object:comment.create", set: { at: "x" } }); }, "$.actions[3].set.at"],
  ])("refuses a notes object that %s", (_name, change, path) => {
    const m = notes();
    change(m);
    expect(errs(m)).toContain(path);
  });
});

describe("the sensitivity table that both twins read (SHARE-2a)", () => {
  // Mutation: drop the `checkSensitivity` call in `checkDraft`. Each case with a path turns red.
  const table = JSON.parse(readFileSync(new URL("../../../../../tests/fixtures/studio_sensitivity_cases.json", import.meta.url), "utf8")) as {
    cases: { name: string; at: string[]; objects: Record<string, unknown>[]; actions?: unknown[]; views?: unknown[]; exports?: unknown[] }[];
  };
  const head = { studio: 1, id: "pay_app", name: "Pay", purpose: "Pay runs.", roles: ["hr"], actions: [], views: [] };

  it.each(table.cases.map((c) => [c.name, c] as const))("%s", (_name, c) => {
    const found = checkDraft({ ...head, ...c }).filter((p) => p.severity === "error").map((p) => p.path);
    expect([...new Set(found)].sort()).toEqual(c.at);
  });
});

describe("the table of the search by meaning that both twins read (BRAIN-10a)", () => {
  // Mutation: drop the `checkSearch` call in `checkDraft`. Each case with a path turns red.
  const table = JSON.parse(readFileSync(new URL("../../../../../tests/fixtures/studio_search_meaning_cases.json", import.meta.url), "utf8")) as {
    cases: { name: string; at: string[]; objects: Record<string, unknown>[] }[];
  };
  const head = { studio: 1, id: "note_app", name: "Notes", purpose: "Notes.", roles: ["hr"], actions: [], views: [] };

  it.each(table.cases.map((c) => [c.name, c] as const))("%s", (_name, c) => {
    const found = checkDraft({ ...head, ...c }).filter((p) => p.severity === "error").map((p) => p.path);
    expect([...new Set(found)].sort()).toEqual(c.at);
  });
});
