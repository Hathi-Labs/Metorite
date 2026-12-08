/**
 * REL-R3 fence: a Studio relation to an object of this app picks its record by name.
 *
 * The picker reads `object:<to>.list` with `contains` on the target's title field, through the
 * door. "Change" opens the picker, a pick sends `{id}`, a field of many links adds and removes
 * through it, and no relation control asks for an id. REL-R4b-2: a CRM core target and its alias
 * `crm.account` use the same control, and search the CRM list. `crm.product` and a held target keep
 * the REL-R2 control.
 *
 * The runner has no DOM, so the shared `SearchPicker` is a spy here: the test reads its props and
 * calls its `onChange` and `search`, as `relationNames.test.ts` presses the `Button` spy.
 *
 * Mutations (each was run, and each turned this file red):
 * M0. StudioForm.tsx of REL-R2: the five form cases fail.
 * M1. `Control` never routes to `PickedControl`: the five form cases fail.
 * M5. `pickSource` drops the contains filter: "asks the list with contains".
 * M6. The picker of many links offers the held links again: "adds a link of many".
 * M7 (REL-R4b-2). `pickTarget` gives null for a CRM core target: the four CRM form cases fail.
 * M8 (REL-R4b-2). `pickerOf` gives a CRM target the failure words of the door: "searches the CRM list".
 * M9 (REL-R4c-3). `pickTarget` gives null for a bare task, person or project: the related form cases fail.
 * M10 (REL-R4c-3). `pickTarget` reads `targets` in place of the declared names: "reads ALL the declared objects".
 */
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const pickers = vi.hoisted(() => [] as Record<string, unknown>[]);
const buttons = vi.hoisted(() => [] as Record<string, unknown>[]);

vi.mock("@/components/ui/SearchPicker", async (original) => {
  const real = await original<typeof import("@/components/ui/SearchPicker")>();
  const react = await import("react");
  const Spy = (props: Record<string, unknown>) => {
    pickers.push(props);
    return react.createElement(real.default as never, props);
  };
  return { ...real, default: Spy };
});
vi.mock("@/components/ui/Button", async (original) => {
  const real = await original<typeof import("@/components/ui/Button")>();
  const react = await import("react");
  const Spy = (props: Record<string, unknown>) => {
    buttons.push(props);
    return react.createElement(real.default as never, props);
  };
  return { ...real, default: Spy };
});

import { CrmError, TRY_AGAIN } from "@/app/crm/lib/api";
import { LINKED_RECORD } from "@/lib/studio/blocks";
import { CRM_SEARCH_REFUSED, corePickTarget } from "@/lib/studio/corePick";
import { ProjectsApiError } from "@/app/projects/lib/api";
import { ShortTaskQuery, TASK_QUERY_SHORT, relatedPickTarget } from "@/lib/studio/relatedPick";
import { type Row, type StudioDataDoor, type StudioSource, withMeta } from "@/lib/studio/dataDoor";
import type { FieldSpec } from "@/lib/studio/fieldCheck";
import { checkForm, initialDrafts, storedLinks } from "@/lib/studio/formModel";
import { DoorReadError } from "@/lib/studio/realDoor";
import { relationTargets,
  PICK_FAILED, PICK_PAGE, PICK_SCAN, type RelationTargets, pickFailed, pickSource, pickTarget, searchRecords,
} from "@/lib/studio/relationPick";

import StudioForm, { FormView, MORE_LINKS_HINT, PICK_PLACEHOLDER, UNLINK_WARNING } from "./StudioForm";

const NAMED = "11111111-aaaa-4aaa-8aaa-111111111111";
const HIDDEN = "22222222-bbbb-4bbb-8bbb-222222222222";
const BARE = "33333333-cccc-4ccc-8ccc-333333333333";
const FRESH = "55555555-eeee-4eee-8eee-555555555555";
const IDS = [NAMED, HIDDEN, BARE, FRESH];
const NAMES = { [NAMED]: "Acme Plant", [HIDDEN]: null, [BARE]: BARE };

const CUSTOMER: FieldSpec = { key: "customer", type: "relation", label: "Customer", to: "customer" };
const SITES: FieldSpec = { key: "sites", type: "relation", label: "Sites", to: "site", many: true };
const OWNER: FieldSpec = { key: "account", type: "relation", label: "Account", to: "crm.company" };
const TARGETS: RelationTargets = {
  customer: { label: "Customer", fields: [{ key: "code", type: "number" }, { key: "name", type: "text" }] },
  site: { label: "Site", fields: [{ key: "zone", type: "select", options: ["North", "South"] }] },
};
const ROW: Row = { id: "r1", customer: { id: NAMED }, sites: [{ id: HIDDEN }, { id: BARE }], account: { id: NAMED } };

const reads: StudioSource[] = [];
const door: StudioDataDoor = {
  scope: "pick:live",
  read: async (source) => {
    reads.push(source);
    if (source.action === "object:site.list") {
      return [{ id: HIDDEN, zone: "North" }, { id: FRESH, zone: "North" }, { id: "s3", zone: "South" }];
    }
    return withMeta([{ id: FRESH, code: 7, name: "Bharat Forge" }, { id: "c2", code: 8, name: "  " }], { names: {} });
  },
  run: async () => ({ ok: true }),
};

const noId = (html: string) => {
  for (const id of IDS) expect(html).not.toContain(id);
  expect(html).not.toMatch(/the id of/i);
  expect(html).not.toMatch(/One id on each line/);
};

// REL-R4b-2. The CRM list answers through the CRM client, so the test stubs `fetch`.
const crmCalls: string[] = [];
let crmAnswer: { status: number; body: unknown } = { status: 200, body: { rows: [], total: 0 } };

beforeEach(() => {
  pickers.length = 0;
  buttons.length = 0;
  reads.length = 0;
  crmCalls.length = 0;
  crmAnswer = { status: 200, body: { rows: [], total: 0 } };
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    crmCalls.push(url);
    return new Response(JSON.stringify(crmAnswer.body), { status: crmAnswer.status });
  }));
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("the targets of an app", () => {
  const objects = [
    { name: "site", label: "Site", fields: [{ key: "name", type: "text" }] },
    { name: "note", label: "Note", fields: [{ key: "body", type: "text" }] },
  ] as never;
  it("keeps only an object whose list the app declares, so another relation keeps its id box", () => {
    const t = relationTargets(objects, [
      { id: "list_sites", uses: "object:site.list" },
      { id: "add_note", uses: "object:note.create" },
    ]);
    expect(Object.keys(t)).toEqual(["site"]);
    expect(relationTargets(objects, undefined)).toEqual({});
    expect(relationTargets(objects, [{ id: "fill", uses: "object:site.list", set: { a: 1 } }])).toEqual({});
  });
});

describe("the read of a pick", () => {
  it("picks from an object of this app only", () => {
    expect(pickTarget(CUSTOMER, TARGETS)).toBe(TARGETS.customer);
    // REL-R4b-2. A CRM core target searches the CRM list, and the alias picks a company.
    expect(pickTarget(OWNER, TARGETS)).toEqual(corePickTarget("crm.company"));
    expect(pickTarget({ ...OWNER, to: "crm.account" }, TARGETS)).toEqual(corePickTarget("crm.company"));
    expect(pickTarget({ ...OWNER, to: "crm.lead" }, {})).toEqual(corePickTarget("crm.lead"));
    // Each other dotted target keeps the REL-R2 control, and so does a form with no targets.
    expect(pickTarget({ ...OWNER, to: "crm.product" }, TARGETS)).toBeNull();
    expect(pickTarget({ ...OWNER, to: "crm.organization" }, TARGETS)).toBeNull();
    expect(pickTarget(OWNER)).toBeNull();
    expect(pickTarget(CUSTOMER)).toBeNull();
    expect(pickTarget({ ...CUSTOMER, to: "visit" }, TARGETS)).toBeNull();
    expect(pickTarget({ key: "n", type: "text" }, TARGETS)).toBeNull();
  });

  it("asks the list with contains on the title field, and the first records with no words", () => {
    expect(pickSource("customer", TARGETS.customer, " forge ")).toEqual({
      action: "object:customer.list", args: { filter: [{ field: "name", op: "contains", value: "forge" }], limit: PICK_PAGE },
    });
    expect(pickSource("customer", TARGETS.customer, "")).toEqual({ action: "object:customer.list", args: { limit: PICK_PAGE } });
    // A select title takes no contains, so the picker reads a page and keeps the names that match.
    expect(pickSource("site", TARGETS.site, "nor")).toEqual({ action: "object:site.list", args: { limit: PICK_SCAN } });
  });

  it("names each hit by its title, never by its id, and leaves out the links the field holds", async () => {
    expect(await searchRecords(door, "customer", TARGETS.customer, "a")).toEqual([
      { id: FRESH, name: "Bharat Forge" }, { id: "c2", name: LINKED_RECORD },
    ]);
    expect(await searchRecords(door, "site", TARGETS.site, "nor", [HIDDEN])).toEqual([{ id: FRESH, name: "North" }]);
    expect(await searchRecords(door, "site", TARGETS.site, "", [])).toHaveLength(3);
  });

  it("says the sentence of the door when the read fails, and never raw error text", () => {
    expect(pickFailed(new DoorReadError("This app does not declare that action.", 403))).toBe("This app does not declare that action.");
    expect(pickFailed(new Error("TypeError: fetch failed at x.js:1"))).toBe(PICK_FAILED);
  });
});

describe("the relation control of the form", () => {
  const view = (drafts: Record<string, string>, onDraft: (k: string, d: unknown) => void, fields: FieldSpec[], initial?: Row) =>
    renderToStaticMarkup(createElement(FormView, {
      fields, drafts, errors: {}, formId: "f", names: NAMES, links: storedLinks(fields, initial),
      pick: { door, targets: TARGETS }, onDraft, onBlur: () => {}, onSubmit: () => {},
    }));
  const picker = () => pickers.at(-1)!;
  const press = (match: (p: Record<string, unknown>) => boolean) => (buttons.find(match)!.onClick as () => void)();

  it("gives a new record the picker, and a pick sends the id", () => {
    const onDraft = vi.fn();
    const html = view({ customer: "" }, onDraft, [CUSTOMER]);
    expect(html).toContain('role="combobox"');
    expect(html).toContain(`placeholder="${PICK_PLACEHOLDER}"`);
    noId(html);
    expect(picker().id).toBe("f-customer"); // the label of the field names the box
    (picker().onChange as (h: unknown) => void)({ id: FRESH, name: "Bharat Forge" });
    expect(onDraft).toHaveBeenLastCalledWith("customer", FRESH);
    const out = checkForm([CUSTOMER], { customer: FRESH });
    expect(out.ok && out.value).toEqual({ customer: { id: FRESH } });
  });

  it("searches the target through the door", async () => {
    view({ customer: "" }, () => {}, [CUSTOMER]);
    expect(picker().searchEmpty).toBe(true);
    const hits = await (picker().search as (q: string) => Promise<unknown>)("forge");
    expect(reads.at(-1)).toEqual(pickSource("customer", TARGETS.customer, "forge"));
    expect(hits).toEqual([{ id: FRESH, name: "Bharat Forge" }, { id: "c2", name: LINKED_RECORD }]);
  });

  it("opens the picker on Change, never an id box, and Keep the current link puts the link back", () => {
    const onDraft = vi.fn();
    const named = view({ customer: NAMED }, onDraft, [CUSTOMER], ROW);
    expect(named).toContain(">Acme Plant</div>");
    expect(pickers).toHaveLength(0);
    press((p) => p["aria-label"] === "Change Customer");
    expect(onDraft).toHaveBeenLastCalledWith("customer", "");
    buttons.length = 0;
    const html = view({ customer: "" }, onDraft, [CUSTOMER], ROW);
    expect(html).toContain('role="combobox"');
    expect(html).toContain("Keep the current link");
    expect(html).toContain(UNLINK_WARNING);
    expect(picker().describedBy).toBe("f-customer-unlink");
    noId(html);
    press((p) => p.children === "Keep the current link");
    expect(onDraft).toHaveBeenLastCalledWith("customer", NAMED);
    // A required link refuses the empty save, so it needs no warning.
    expect(view({ customer: "" }, onDraft, [{ ...CUSTOMER, required: true }], ROW)).not.toContain(UNLINK_WARNING);
  });

  it("adds a link of many through the picker, removes one, and puts the stored links back", async () => {
    const onDraft = vi.fn();
    const html = view({ sites: `${HIDDEN}\n${BARE}` }, onDraft, [SITES], ROW);
    expect(html).toContain("Restricted");
    expect(html).toContain('role="combobox"');
    noId(html);
    (picker().onChange as (h: unknown) => void)({ id: FRESH, name: "North" });
    expect(onDraft).toHaveBeenLastCalledWith("sites", `${HIDDEN}\n${BARE}\n${FRESH}`);
    // The picker offers no record that the field holds already.
    expect(await (picker().search as (q: string) => Promise<unknown>)("")).toEqual([
      { id: FRESH, name: "North" }, { id: "s3", name: "South" },
    ]);
    press((p) => p["aria-label"] === "Remove link 1, Restricted");
    expect(onDraft).toHaveBeenLastCalledWith("sites", BARE);
    buttons.length = 0;
    view({ sites: FRESH }, onDraft, [SITES], ROW);
    press((p) => p.children === "Keep the current links");
    expect(onDraft).toHaveBeenLastCalledWith("sites", `${HIDDEN}\n${BARE}\n${FRESH}`);
    const out = checkForm([SITES], { sites: `${BARE}\n${FRESH}` }, ROW);
    expect(out.ok && out.value).toEqual({ sites: [{ id: BARE }, { id: FRESH }] });
  });

  it("saves the stored ids unchanged when nothing changed", () => {
    const fields = [CUSTOMER, SITES];
    const out = checkForm(fields, initialDrafts(fields, ROW), ROW);
    expect(out.ok && out.value).toEqual({ customer: ROW.customer, sites: ROW.sites });
  });

  it.each([
    ["crm.lead", "Lead"], ["crm.contact", "Contact"], ["crm.company", "Company"],
    ["crm.deal", "Deal"], ["crm.account", "Company"],
  ])("gives a new record of %s the one picker, and a pick sends the CRM id", (to, label) => {
    const onDraft = vi.fn();
    const f: FieldSpec = { ...OWNER, to };
    const html = view({ account: "" }, onDraft, [f]);
    expect(html).toContain('role="combobox"');
    expect(html).toContain(`placeholder="${PICK_PLACEHOLDER}"`);
    expect(pickers).toHaveLength(1);
    expect(picker().label).toBe(label);
    noId(html);
    (picker().onChange as (h: unknown) => void)({ id: FRESH, name: "Tata Steel" });
    expect(onDraft).toHaveBeenLastCalledWith("account", FRESH);
    const out = checkForm([f], { account: FRESH });
    expect(out.ok && out.value).toEqual({ account: { id: FRESH } });
  });

  it("searches the CRM list through the CRM client, and a refusal shows the fixed words", async () => {
    view({ account: "" }, () => {}, [OWNER]);
    crmAnswer.body = { rows: [{ id: FRESH, name: "Tata Steel" }, { id: BARE, name: "" }], total: 2 };
    const hits = await (picker().search as (q: string) => Promise<unknown>)("tata");
    expect(crmCalls).toEqual(["/api/crm/organizations?q=tata&page_size=10"]);
    expect(reads).toHaveLength(0); // the door reads nothing for a CRM target
    expect(hits).toEqual([{ id: FRESH, name: "Tata Steel" }, { id: BARE, name: "(untitled)" }]);
    const failed = picker().errorText as (e: unknown) => string;
    expect(failed(new CrmError("crm_access_denied", 403))).toBe(CRM_SEARCH_REFUSED);
    expect(failed(new CrmError("not found", 404))).toBe(CRM_SEARCH_REFUSED);
    expect(failed(new CrmError("db down", 500))).toBe(TRY_AGAIN);
  });

  it("opens the CRM picker on Change, never an id box, and Keep the current link puts the link back", () => {
    const onDraft = vi.fn();
    const named = view({ account: NAMED }, onDraft, [OWNER], ROW);
    expect(named).toContain(">Acme Plant</div>"); // the CRM name of REL-R4b
    expect(pickers).toHaveLength(0);
    press((p) => p["aria-label"] === "Change Account");
    expect(onDraft).toHaveBeenLastCalledWith("account", "");
    buttons.length = 0;
    const html = view({ account: "" }, onDraft, [OWNER], ROW);
    expect(html).toContain('role="combobox"');
    expect(pickers).toHaveLength(1);
    expect(picker().id).toBe("f-account"); // Change moves the focus to this box
    expect(html).toContain("Keep the current link");
    expect(html).toContain(UNLINK_WARNING);
    // The warning sits above the box, so the open list never covers it.
    expect(html.indexOf(UNLINK_WARNING)).toBeLessThan(html.indexOf('role="combobox"'));
    noId(html);
    press((p) => p.children === "Keep the current link");
    expect(onDraft).toHaveBeenLastCalledWith("account", NAMED);
  });

  it("adds a CRM link of many through the picker, and saves a list of ids", async () => {
    const CONTACTS: FieldSpec = { key: "contacts", type: "relation", label: "Contacts", to: "crm.contact", many: true };
    const row: Row = { id: "r1", contacts: [{ id: NAMED }] };
    const onDraft = vi.fn();
    const html = view({ contacts: NAMED }, onDraft, [CONTACTS], row);
    expect(html).toContain("Acme Plant");
    expect(html).toContain('role="combobox"');
    noId(html);
    // The picker offers no record that the field holds already.
    crmAnswer.body = { rows: [{ id: NAMED, first_name: "Acme" }, { id: FRESH, first_name: "Asha", last_name: "Rao" }], total: 2 };
    expect(await (picker().search as (q: string) => Promise<unknown>)("a")).toEqual([{ id: FRESH, name: "Asha Rao" }]);
    (picker().onChange as (h: unknown) => void)({ id: FRESH, name: "Asha Rao" });
    expect(onDraft).toHaveBeenLastCalledWith("contacts", `${NAMED}\n${FRESH}`);
    const out = checkForm([CONTACTS], { contacts: `${NAMED}\n${FRESH}` }, row);
    expect(out.ok && out.value).toEqual({ contacts: [{ id: NAMED }, { id: FRESH }] });
  });

  it("keeps the REL-R2 control for crm.product and a held target, which no picker serves", () => {
    for (const to of ["crm.product", "crm.organization"]) {
      pickers.length = 0;
      const html = view({ account: "" }, () => {}, [{ ...OWNER, to }]);
      expect(html).toContain("The id of the linked record");
      expect(pickers).toHaveLength(0);
    }
  });

  it("gives StudioForm the picker when the page passes the objects of the app", () => {
    const html = renderToStaticMarkup(createElement(StudioForm, {
      fields: [CUSTOMER, SITES], door, action: "object:visit.update", initial: ROW, names: NAMES, targets: TARGETS,
    }));
    expect(html).toContain('aria-label="Customer: Acme Plant"');
    expect(pickers).toHaveLength(1); // the field of many links
    noId(html);
    const plain = renderToStaticMarkup(createElement(StudioForm, { fields: [CUSTOMER], door, action: "object:visit.create" }));
    expect(plain).toContain("The id of the linked record");
  });

  it("gives the create form of StudioForm the CRM picker, also for an app with no listed object", () => {
    for (const targets of [TARGETS, {}]) {
      pickers.length = 0;
      const html = renderToStaticMarkup(createElement(StudioForm, {
        fields: [OWNER], door, action: "object:visit.create", targets,
      }));
      expect(html).toContain('role="combobox"');
      expect(pickers).toHaveLength(1);
      noId(html);
    }
    // A form with no targets keeps the REL-R2 control: the workflow write form (a known gap).
    const plain = renderToStaticMarkup(createElement(StudioForm, { fields: [OWNER], door, action: "object:visit.create" }));
    expect(plain).toContain("The id of the linked record");
  });
});

describe("the related pick of a bare task, person or project (REL-R4c-3)", () => {
  const TASK: FieldSpec = { key: "job", type: "relation", label: "Job", to: "task" };
  const LEAD: FieldSpec = { key: "lead", type: "relation", label: "Lead person", to: "person" };
  const PLANT: FieldSpec = { key: "plant", type: "relation", label: "Plant", to: "project" };
  const CREW: FieldSpec = { key: "crew", type: "relation", label: "Crew", to: "person", many: true };
  // The app declares `visit` and `site`. `site` has a list verb, so it is in TARGETS too.
  const DECLARED = ["visit", "customer", "site"];
  const view = (drafts: Record<string, string>, onDraft: (k: string, d: unknown) => void, fields: FieldSpec[],
    initial?: Row, declared: readonly string[] | null = DECLARED) =>
    renderToStaticMarkup(createElement(FormView, {
      fields, drafts, errors: {}, formId: "f", names: NAMES, links: storedLinks(fields, initial),
      pick: { door, targets: TARGETS, declared: declared ?? undefined }, onDraft, onBlur: () => {}, onSubmit: () => {},
    }));
  const picker = () => pickers.at(-1)!;
  const press = (match: (p: Record<string, unknown>) => boolean) => (buttons.find(match)!.onClick as () => void)();

  it("picks a bare core name that the app declares as no object, and keeps the id box with no declared names", () => {
    expect(pickTarget(TASK, TARGETS, DECLARED)).toBe(relatedPickTarget("task"));
    expect(pickTarget(LEAD, TARGETS, DECLARED)).toBe(relatedPickTarget("person"));
    expect(pickTarget(PLANT, {}, [])).toBe(relatedPickTarget("project"));
    // No declared names: the form does not guess, so the id box stays.
    expect(pickTarget(TASK, TARGETS)).toBeNull();
    // No targets: the workflow write form and the step player keep the id box (a known gap).
    expect(pickTarget(TASK, undefined, DECLARED)).toBeNull();
  });

  it("reads ALL the declared objects, and not only the objects with a list verb", () => {
    // A declared `task` with no list verb is that object: no picker, and no Projects search.
    expect(pickTarget(TASK, TARGETS, [...DECLARED, "task"])).toBeNull();
    // A declared `task` with a list verb keeps the REL-R3 picker of the door.
    const own = { ...TARGETS, task: { label: "Job card", fields: [{ key: "name", type: "text" as const }] } };
    expect(pickTarget(TASK, own, [...DECLARED, "task"])).toBe(own.task);
    // A published `task` row that the manifest dropped is no declared object: the core task, as on the server.
    expect(pickTarget(TASK, own, DECLARED)).toBe(relatedPickTarget("task"));
  });

  it.each([
    ["task", "Task"], ["person", "Person"], ["project", "Project"],
  ])("gives a new record of %s the one picker, no id box and no id hint, and a pick sends the id", (to, label) => {
    const onDraft = vi.fn();
    const f: FieldSpec = { ...TASK, to };
    const html = view({ job: "" }, onDraft, [f]);
    expect(html).toContain('role="combobox"');
    expect(html).toContain(`placeholder="${PICK_PLACEHOLDER}"`);
    expect(pickers).toHaveLength(1);
    expect(picker().label).toBe(label);
    expect(picker().id).toBe("f-job");
    noId(html);
    (picker().onChange as (h: unknown) => void)({ id: FRESH, name: "Pump repair" });
    expect(onDraft).toHaveBeenLastCalledWith("job", FRESH);
    const out = checkForm([f], { job: FRESH });
    expect(out.ok && out.value).toEqual({ job: { id: FRESH } });
  });

  it("searches tasks through the Projects client, sends no short query, and a refusal shows the fixed words", async () => {
    view({ job: "" }, () => {}, [TASK]);
    const search = picker().search as (q: string) => Promise<unknown>;
    await expect(search("ab")).rejects.toBeInstanceOf(ShortTaskQuery);
    expect(crmCalls).toEqual([]);
    crmAnswer.body = { rows: [{ id: FRESH, title: "Fix the pump" }, { id: BARE, title: "" }], total: 2, truncated: false, query: "pump" };
    expect(await search("pump")).toEqual([{ id: FRESH, name: "Fix the pump" }, { id: BARE, name: "(untitled)" }]);
    expect(crmCalls).toEqual(["/api/projects/search?q=pump"]);
    expect(reads).toHaveLength(0); // the door reads nothing for a core target
    const failed = picker().errorText as (e: unknown) => string;
    expect(failed(new ShortTaskQuery())).toBe(TASK_QUERY_SHORT);
    expect(failed(new ProjectsApiError("projects_access_denied: ops only", 403))).toBe("You cannot search tasks.");
    expect(failed(new ProjectsApiError("not found", 404))).toBe("You cannot search tasks.");
  });

  it("opens the picker on Change, never an id box, and Keep the current link puts the link back", () => {
    const onDraft = vi.fn();
    const row: Row = { id: "r1", plant: { id: NAMED } };
    const named = view({ plant: NAMED }, onDraft, [PLANT], row);
    expect(named).toContain(">Acme Plant</div>"); // the name of REL-R4c from `names`
    expect(pickers).toHaveLength(0);
    press((p) => p["aria-label"] === "Change Plant");
    expect(onDraft).toHaveBeenLastCalledWith("plant", "");
    buttons.length = 0;
    const html = view({ plant: "" }, onDraft, [PLANT], row);
    expect(html).toContain('role="combobox"');
    expect(picker().id).toBe("f-plant"); // Change moves the focus to this box
    expect(picker().label).toBe("Project");
    expect(html).toContain("Keep the current link");
    noId(html);
    press((p) => p.children === "Keep the current link");
    expect(onDraft).toHaveBeenLastCalledWith("plant", NAMED);
  });

  it("adds a person to a field of many links, offers no person it holds, and shows no hint of ids", async () => {
    const row: Row = { id: "r1", crew: [{ id: NAMED }] };
    const onDraft = vi.fn();
    const html = view({ crew: NAMED }, onDraft, [CREW], row);
    expect(html).toContain("Acme Plant");
    expect(html).not.toContain(MORE_LINKS_HINT);
    noId(html);
    crmAnswer.body = { rows: [{ id: NAMED, name: "Held" }, { id: FRESH, name: "Asha Rao", preferred_name: "Ash" }], total: 2 };
    expect(await (picker().search as (q: string) => Promise<unknown>)("a")).toEqual([{ id: FRESH, name: "Ash" }]);
    expect(crmCalls).toEqual(["/api/people?q=a&status=active"]);
    (picker().onChange as (h: unknown) => void)({ id: FRESH, name: "Ash" });
    expect(onDraft).toHaveBeenLastCalledWith("crew", `${NAMED}\n${FRESH}`);
    const out = checkForm([CREW], { crew: `${NAMED}\n${FRESH}` }, row);
    expect(out.ok && out.value).toEqual({ crew: [{ id: NAMED }, { id: FRESH }] });
  });

  it("keeps the id box of a bare core name when the form gets no declared names", () => {
    const html = view({ job: "" }, () => {}, [TASK], undefined, null);
    expect(html).toContain("The id of the linked record");
    expect(pickers).toHaveLength(0);
  });

  it("gives the create form and the edit of StudioForm the picker when the page passes the declared names", () => {
    const html = renderToStaticMarkup(createElement(StudioForm, {
      fields: [TASK, CREW], door, action: "object:visit.create", targets: {}, declared: [],
    }));
    expect(pickers).toHaveLength(2);
    noId(html);
    pickers.length = 0;
    const edit = renderToStaticMarkup(createElement(StudioForm, {
      fields: [PLANT], door, action: "object:visit.update", initial: { id: "r1", plant: { id: NAMED } }, names: NAMES,
      targets: TARGETS, declared: DECLARED,
    }));
    expect(edit).toContain('aria-label="Plant: Acme Plant"');
    noId(edit);
    // A form with targets and no declared names keeps the id box.
    const plain = renderToStaticMarkup(createElement(StudioForm, { fields: [TASK], door, action: "object:visit.create", targets: TARGETS }));
    expect(plain).toContain("The id of the linked record");
  });

  it("each surface that passes targets passes the declared names too", () => {
    const files = [
      "../../app/studio/package-preview/page.tsx", "../../app/studio/package-preview/AppFrame.tsx",
      "./StudioRecord.tsx", "./StudioNewButton.tsx",
    ];
    let n = 0;
    for (const f of files) {
      const src = readFileSync(new URL(f, import.meta.url), "utf8");
      for (const m of src.matchAll(/<[A-Z]\w*\b[^<]*?targets=\{targets\}[\s\S]*?\/>/g)) {
        n += 1;
        expect(m[0], f).toMatch(/\bdeclared=\{/);
      }
    }
    // STU task 4848: the logic form of AppFrame is the tenth surface.
    expect(n).toBe(10);
    const frame = readFileSync(new URL(files[1], import.meta.url), "utf8");
    expect(frame).toMatch(/<StudioRecord [^>]*declared=\{detail\.objectNames\}/);
  });
});
