/**
 * WFC-4a-2a and WFC-4a-2b-1 fence: the inspector of a Studio write step.
 *
 * The owner of the workflow sees the form: a package picker, an action picker,
 * and then the data form of a create, or the record picker and the added
 * fields of a change. Any other member, and the owner while access loads, sees
 * a note and the stored values, with the record by its id only, and starts no
 * read. A viewer package, a delete, a `set` and an update with no list show no
 * form. The step shows no `{{ref}}` hint, and it shows the three notes and the
 * shape check.
 *
 * Mutations (each was run, and each turned this file red):
 * M1. Draw the form for every role (drop the `isOwner` test): "shows no form to another member".
 * M2. Call `onConfig({ [key]: value })` from a form: "writes only through the rules".
 * M3. Build the door from `owned.actions` and not `readActions(...)`: "reads through a door of reads".
 * M4. Put the title in the record patch: "writes only through the rules".
 */
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it } from "vitest";

import { clearAll, put } from "@/lib/dataCache";
import { sourceKey, withMeta } from "@/lib/studio/dataDoor";
import { createRealDoor, readActions, type PackageDetail } from "@/lib/studio/realDoor";

import NodeInspector, { type StudioWriteContext } from "./NodeInspector";
import { recordGetSource, recordListSource, type WriterRole } from "../lib/studioWrite";
import type { Catalog, TriggerSpec, WorkflowGraphNode } from "../lib/types";

beforeEach(() => clearAll());

const PID = "11111111-1111-4111-8111-111111111111";
const RID = "22222222-2222-4222-8222-222222222222";
const FAR = "33333333-3333-4333-8333-333333333333";

const write = (config: Record<string, unknown>): WorkflowGraphNode => ({
  id: "w",
  type: "studio_write",
  position: { x: 0, y: 0 },
  data: { label: "Add a record", config },
});

const ctx = (role: WriterRole, withApproval = true): StudioWriteContext => ({
  role,
  ownerEmail: "ravi@acme.test",
  nodes: [
    { id: "a", type: "approval" },
    { id: "w", type: "studio_write" },
    ...(withApproval ? [] : [{ id: "x", type: "output" }]),
  ],
  edges: withApproval ? [{ source: "a", target: "w" }] : [{ source: "x", target: "w" }],
});

const draw = (n: WorkflowGraphNode, studioWrite?: StudioWriteContext, catalog: Catalog | null = null) =>
  renderToStaticMarkup(
    createElement(NodeInspector, {
      node: n,
      catalog,
      upstreamIds: [],
      issues: [],
      triggerKinds: [],
      onConfig: () => {},
      onLabel: () => {},
      onDelete: () => {},
      studioWrite,
    }),
  );

const ACTIONS = [
  { id: "add_ticket", uses: "object:ticket.create" },
  { id: "edit_ticket", uses: "object:ticket.update" },
  { id: "list_tickets", uses: "object:ticket.list" },
  { id: "get_ticket", uses: "object:ticket.get" },
  { id: "drop_ticket", uses: "object:ticket.delete" },
  { id: "close_ticket", uses: "object:ticket.update", set: { status: "closed" } },
  { id: "edit_visit", uses: "object:visit.update" },
];

const detail = (over: Partial<PackageDetail> = {}): PackageDetail => ({
  id: PID,
  name: "Tickets",
  access: "owner",
  actions: ACTIONS,
  objects: [
    {
      id: "o1",
      name: "ticket",
      label: "Ticket",
      fields: [
        { key: "title", type: "text", label: "Title", required: true, many: false, options: null, to: null, hot: false },
        { key: "done", type: "checkbox", label: "Done", required: false, many: false, options: null, to: null, hot: false },
      ],
      rules: [],
    },
    {
      id: "o2",
      name: "visit",
      label: "Visit",
      fields: [
        { key: "place", type: "text", label: "Place", required: false, many: false, options: null, to: null, hot: false },
      ],
      rules: [],
    },
  ],
  views: [],
  pages: [],
  nav: [],
  ...over,
});

const seed = (over: Partial<PackageDetail> = {}) => {
  put("/api/studio/packages", [
    { id: PID, name: "Tickets", status: "draft", live_version: null, updated_at: null },
  ]);
  put(`/api/studio/packages/${PID}`, detail(over));
};

/** The reads of the picker, as the read door keys them. */
const door = createRealDoor({ packageId: PID, actions: readActions(ACTIONS) });
const seedRecords = () => {
  put(
    sourceKey(door, recordListSource("ticket", 0)),
    withMeta([{ id: RID, title: "Fix the door" }, { id: "r2", title: "Order paper" }], { total: 2 }),
  );
  put(sourceKey(door, recordGetSource("ticket", FAR)), [{ id: FAR, title: "Replace the lock" }]);
};

const stored = { package_id: PID, action: "add_ticket", data: { title: "Fix the door" } };
const change = { package_id: PID, action: "edit_ticket", record_id: RID, data: { done: true } };

describe("the Studio write inspector: create", () => {
  it("shows the owner the pickers and the data form", () => {
    seed();
    const html = draw(write(stored), ctx("owner"));
    expect(html).toContain("Package that gets the record");
    expect(html).toContain("Action that writes the record");
    expect(html).toContain("Values for the new Ticket");
    expect(html).toContain("Use these values");
    expect(html).toContain("Fix the door");
    expect(html).not.toContain("Record that this step changes");
  });

  it("shows a blank step the package picker and nothing below it", () => {
    seed();
    const html = draw(write({ package_id: "", action: "", data: {} }), ctx("owner"));
    expect(html).toContain("Package that gets the record");
    expect(html).not.toContain("Use these values");
  });

  it("shows no form to another member, and names the owner", () => {
    seed();
    const html = draw(write(stored), ctx("other"));
    expect(html).not.toContain("Package that gets the record");
    expect(html).not.toContain("Use these values");
    expect(html).toContain("Only the owner of this workflow can set this step");
    expect(html).toContain("ravi@acme.test");
    expect(html).toContain("Fix the door");
  });

  it("shows no form while access loads", () => {
    seed();
    const html = draw(write(stored), ctx("loading"));
    expect(html).not.toContain("Use these values");
    expect(html).toContain("Checking who owns this workflow");
  });

  it("shows no form when the editor gives no context", () => {
    seed();
    expect(draw(write(stored))).not.toContain("Use these values");
  });

  it("shows no form for a viewer package", () => {
    seed({ access: "viewer" });
    const html = draw(write(stored), ctx("owner"));
    expect(html).not.toContain("Use these values");
    expect(html).toContain("you do not own it");
  });

  it("shows a read-only summary for a package that the owner does not own", () => {
    put("/api/studio/packages", []);
    const html = draw(write(stored), ctx("owner"));
    expect(html).not.toContain("Use these values");
    expect(html).toContain("not one that you own");
  });

  it("shows the three notes, and no {{ref}} hint", () => {
    seed();
    const html = draw(write(stored), ctx("owner"));
    expect(html).toContain("only when a schedule starts the workflow");
    expect(html).toContain("A Test run stops at this step.");
    expect(html).toContain("Each member who can open this workflow can read these values.");
    expect(html).not.toContain("Available data");
  });

  it("names the shape issue of a write with no approval above it", () => {
    seed();
    const html = draw(write(stored), ctx("owner", false));
    expect(html).toContain("must follow a Human approval step directly");
  });

  it("says that the owner approves each record when the shape is right", () => {
    seed();
    expect(draw(write(stored), ctx("owner"))).toContain("the owner approves each record");
  });

  it("names the update that has no list in one plain line", () => {
    seed();
    expect(draw(write(stored), ctx("owner"))).toContain("The editor cannot change a record of Visit");
  });
});

describe("the Studio write inspector: change (WFC-4a-2b-1)", () => {
  it("shows the owner the record picker with the title, and the added fields", () => {
    seed();
    seedRecords();
    const html = draw(write(change), ctx("owner"));
    expect(html).toContain("Record that this step changes");
    expect(html).toContain("Fix the door");
    expect(html).toContain("Fields to change");
    expect(html).toContain("New values for the Ticket");
    expect(html).toContain("Remove Done from this step");
    expect(html).not.toContain("Remove Title from this step");
    expect(html).not.toContain("Values for the new Ticket");
  });

  it("labels the action of a change by its verb", () => {
    seed();
    seedRecords();
    const html = draw(write(change), ctx("owner"));
    expect(html).toContain("Change a Ticket");
    expect(html).not.toContain("drop_ticket");
    expect(html).not.toContain("close_ticket");
  });

  it("starts an update with no field, and says that it changes none yet", () => {
    seed();
    seedRecords();
    const html = draw(write({ ...change, data: {} }), ctx("owner"));
    expect(html).toContain("This step changes no field yet.");
    expect(html).toContain("Add a field to change");
    expect(html).not.toContain("Remove Done from this step");
  });

  it("names a saved record that the page lacks by its title from the get read", () => {
    seed();
    seedRecords();
    const html = draw(write({ ...change, record_id: FAR }), ctx("owner"));
    expect(html).toContain("Replace the lock");
  });

  it("asks for a record when the update has none", () => {
    seed();
    seedRecords();
    const { record_id: _drop, ...noRecord } = change;
    void _drop;
    const html = draw(write(noRecord), ctx("owner"));
    expect(html).toContain("Pick the record that this step changes.");
    expect(html).toContain("Pick a record");
  });

  it("shows another member the record id only, and no title", () => {
    seed();
    seedRecords();
    const html = draw(write({ ...change, record_id: FAR }), ctx("other"));
    expect(html).toContain(FAR);
    expect(html).not.toContain("Replace the lock");
    expect(html).not.toContain("Record that this step changes");
    const near = draw(write(change), ctx("other"));
    expect(near).toContain(RID);
    expect(near).not.toContain("Fix the door");
  });

  it("shows the owner the record id only while access loads", () => {
    seed();
    seedRecords();
    const html = draw(write(change), ctx("loading"));
    expect(html).toContain(RID);
    expect(html).not.toContain("Fix the door");
  });

  it("shows a read-only summary for an update of an object with no list", () => {
    seed();
    const html = draw(write({ package_id: PID, action: "edit_visit", record_id: RID, data: {} }), ctx("owner"));
    expect(html).not.toContain("Use these values");
    expect(html).toContain("no list action");
  });

  it("shows a read-only summary for a stored delete and a stored set", () => {
    seed();
    for (const action of ["drop_ticket", "close_ticket"]) {
      const html = draw(write({ package_id: PID, action, record_id: RID, data: {} }), ctx("owner"));
      expect(html, action).not.toContain("Use these values");
      expect(html, action).toContain("does not offer");
    }
  });
});

describe("the source of the form", () => {
  const src = readFileSync(new URL("./StudioWriteForm.tsx", import.meta.url), "utf8");

  it("writes only through the rules", () => {
    expect(src.match(/onConfig\(/g) ?? []).toHaveLength(3);
    expect(src).toContain("const patch = pickPatch(config, key, value);");
    expect(src).toContain('pickValue("package_id", value)');
    expect(src).toContain('pickValue("action", value)');
    expect(src).toContain("onConfig(recordPatch(value))");
    expect(src).toContain("const apply = (patch: Record<string, unknown>) => onConfig(patch);");
    expect(src.match(/onApply\(result\.patch\)/g) ?? []).toHaveLength(2);
  });

  it("reads the package through the studio client, and asks the owner only", () => {
    expect(src).toContain("listPackages");
    // STU-RUN-2: the step runs on the published version, so the form reads that version.
    expect(src).toContain("getLivePackage(packageId)");
    expect(src).toContain("isOwner ? PACKAGES_KEY : null");
    expect(src).not.toMatch(/fetch\(\s*["'`]/);
    expect(src).not.toContain("/studio/actions");
  });

  it("reads the records through a door of reads, and never runs an action", () => {
    expect(src).toContain("keeper(packageId, readActions(owned.actions))");
    expect(src).not.toMatch(/\.run\(/);
    expect(src.match(/recordReadKey\(role, door, /g) ?? []).toHaveLength(2);
  });

  it("takes no free text and no JSON", () => {
    expect(src).not.toMatch(/<(input|select|textarea|button)\b/);
    expect(src).not.toContain("JSON.parse");
  });
});

/**
 * BRAIN-5c. With `record_write` in the catalog, the form says that a record
 * change starts the step, why it cannot run yet, and that a value is fixed.
 *
 * Mutations (each was run, and each turned this block red):
 * M5. Draw `STUDIO_WRITE_NOTES` in each case: "says what starts the step".
 * M6. Drop `refErrors` from the first state: "names a stored reference at its field".
 */
describe("a record change can start the step (BRAIN-5c)", () => {
  const on = (blocked: string | null = null): Catalog => ({
    node_types: [], condition_ops: [], agents: [], integrations: [], tools: [], modules: [],
    record_write: { open_cards_max: 5, blocked },
  });
  const off: Catalog = { ...on(), record_write: undefined };
  const CARDS = "Approval cards of workflows are off for this organization, so the owner of the workflow cannot approve the write.";

  it("changes nothing without the key", () => {
    seed();
    const context = { ...ctx("owner"), started: false };
    expect(draw(write(stored), context, off)).toBe(draw(write(stored), ctx("owner")));
    const ref = { ...stored, data: { title: "Fix {{trigger.door}}" } };
    expect(draw(write(ref), context, off)).not.toContain("remove the {{ marks");
  });

  it("says what starts the step, who approves, and the five cards", () => {
    seed();
    const html = draw(write(stored), { ...ctx("owner"), started: true }, on());
    expect(html).toContain("A record change or a schedule can start this step. You approve each write on a card.");
    expect(html).toContain("For record changes, at most 5 cards wait at a time.");
    expect(html).toContain("The step cannot copy a value from the record that changed.");
    expect(html).not.toContain("only when a schedule");
    expect(html).not.toContain("cannot run yet");
    expect(html).not.toContain("Nothing starts this step yet");
  });

  it("says why it cannot run yet, and that no trigger starts it", () => {
    seed();
    const html = draw(write(stored), { ...ctx("owner"), started: false }, on(CARDS));
    expect(html).toContain(`This step cannot run yet. ${CARDS}`);
    expect(html).toContain("Nothing starts this step yet.");
    expect(html).toContain("Use these values");
  });

  it("names a stored reference at its field", () => {
    seed();
    const ref = { ...stored, data: { title: "Fix {{trigger.door}}" } };
    const html = draw(write(ref), ctx("owner"), on());
    expect(html).toContain("remove the {{ marks");
    expect(html).toContain('aria-invalid="true"');
    seedRecords();
    const edit = { ...change, data: { title: "Fix {{trigger.door}}" } };
    expect(draw(write(edit), ctx("owner"), on())).toContain("remove the {{ marks");
  });

  // Mutation: drop `pick` from `relations`. The id box of before comes back.
  it("picks a linked record by name, and shows no id", () => {
    const objects = [
      { ...detail().objects[0], fields: [
        ...detail().objects[0].fields,
        { key: "at", type: "relation", label: "Visit", required: false, many: false, options: null, to: "visit", hot: false },
      ] },
      detail().objects[1],
    ];
    const actions = [...ACTIONS, { id: "visits", uses: "object:visit.list" }, { id: "visit", uses: "object:visit.get" }];
    seed({ objects, actions, objectNames: ["ticket", "visit"] } as Partial<PackageDetail>);
    put(`studio-write-links:${PID}:visit/${RID}`, { [RID]: "Plant 4" });
    const linked = write({ ...stored, data: { title: "Fix", at: { id: RID } } });
    const html = draw(linked, ctx("owner"), on());
    expect(html).toContain("Plant 4");
    expect(html).toContain("Change Visit");
    expect(html).not.toContain(RID);
    expect(html).not.toContain("The id of the linked record");
    // Without the flag, the box of before.
    expect(draw(linked, ctx("owner"), off)).toContain("The id of the linked record");
    expect(draw(write(stored), ctx("owner"), on())).toContain("Search by name");
  });

  // Mutation: drop `hiddenErrors` from either form.
  it("warns at a field that a card never shows, before the publish", () => {
    const base = detail().objects[0];
    const field = (key: string, more: object) => ({ ...base.fields[0], key, label: key, required: false, ...more });
    seed({ objects: [{ ...base, fields: [...base.fields, field("door_pin", {}), field("salary", { sensitivity: "personal" })] }, detail().objects[1]] });
    seedRecords();
    const names = { parts: ["pin"], pairs: [] };
    const cat = { ...on(), record_write: { open_cards_max: 5, blocked: null, secret_names: names } } as Catalog;
    const said = (n: WorkflowGraphNode, c: Catalog | null = cat) => draw(n, ctx("owner"), c).split("never shows this one").length - 1;
    expect(said(write(stored))).toBe(0);
    const both = { door_pin: "1234", salary: "10" };
    expect(said(write({ ...stored, data: { title: "Fix", ...both } }))).toBe(2);
    expect(draw(write({ ...stored, data: { title: "Fix", ...both } }), ctx("owner"), cat)).toContain("Leave the field empty.");
    expect(said(write({ ...change, data: both }))).toBe(2);
    expect(draw(write({ ...change, data: both }), ctx("owner"), cat)).toContain("Remove the field from this step.");
    expect(said(write({ ...stored, data: { title: "Fix", ...both } }), off)).toBe(0);
  });

  it("gives another member the reason and no form", () => {
    seed();
    const html = draw(write(stored), ctx("other"), on());
    expect(html).toContain("Only the owner of this workflow can set this step");
    expect(html).toContain("The owner approves each write on a card.");
    expect(html).not.toContain("Use these values");
  });

  // Mutation: draw the text of the owner for each reader.
  it("speaks to the reader: you for the owner, the owner for another member", () => {
    seed();
    const read = (role: WriterRole) => draw(write(stored), { ...ctx(role), started: false }, on(CARDS));
    for (const role of ["other", "loading"] as const) {
      const html = read(role);
      expect(html).toContain("The owner approves each write");
      expect(html).toContain("so the owner approves each record");
      expect(html).toContain("The owner of the workflow can add a schedule");
      expect(html).not.toMatch(/[Yy]ou approve|You can still build|Open the trigger/);
    }
    const mine = read("owner");
    expect(mine).toContain("You approve each write");
    expect(mine).toContain("so you approve each record");
    expect(mine).toContain("You can still build and save it");
    expect(mine).not.toMatch(/[Tt]he owner approves/);
    expect(draw(write(stored), ctx("owner"), off)).toContain("so the owner approves each record");
  });

  it("tells the owner where the card of the approval is", () => {
    const gate: WorkflowGraphNode = {
      id: "a", type: "approval", position: { x: 0, y: 0 }, data: { label: "Approve", config: { message: "OK?" } },
    };
    const html = draw(gate, ctx("owner"), on());
    expect(html).toContain("you get a card in My Tasks");
    expect(html).not.toContain("Approvals inbox");
    // An approval that clears no write, and an org with the flag off, keep the old text.
    expect(draw(gate, ctx("owner", false), on())).toContain("appears in the Approvals inbox");
    expect(draw(gate, ctx("owner"), off)).toBe(draw(gate, ctx("owner")));
  });
});

/**
 * BRAIN-5d-2. The owner takes a value of the record that starts the workflow.
 *
 * Mutations (each was run, and each turned this block red):
 * M7. Give `useValueContext` empty rules when the gateway sends none: "changes nothing without the flag".
 * M8. Drop `record?.problems` from the errors of either form: "says at the field why".
 * M9. Drop the refresh of the "Try again" button: "reads the package again".
 * M11. Draw the button in each case, or in none: "has one way back to a fixed value".
 * M10. Drop the owner test of `useValueContext`: "reads the source app for the owner only".
 */
describe("a value of the record (BRAIN-5d-2)", () => {
  const SRC = "44444444-4444-4444-8444-444444444444";
  const { values } = JSON.parse(readFileSync(new URL("../lib/recordValues.json", import.meta.url), "utf8"));
  const cat = (record_write?: Catalog["record_write"]): Catalog => ({
    node_types: [], condition_ops: [], agents: [], integrations: [], tools: [], modules: [], record_write,
  });
  const on = cat({ open_cards_max: 5, blocked: null, values });
  const trigger = (object = "request", package_id = SRC): TriggerSpec => ({
    kind: "event", enabled: true, config: { source: "studio", event_type: "studio.record.created", filter: { package_id, object } },
  });
  const started = (role: WriterRole = "owner", triggers = [trigger()]) => ({ ...ctx(role), started: true, triggers });
  const seedSource = (more: Record<string, PackageDetail | null> = {}) => {
    const base = detail().objects[0];
    const source = detail({
      id: SRC, name: "Purchases", objects: [{
        ...base, name: "request", label: "Request", fields: [
          { ...base.fields[0], key: "need", label: "Need", required: false },
          { ...base.fields[1], key: "urgent", label: "Urgent" },
          { ...base.fields[0], key: "salary", label: "Salary", sensitivity: "personal" },
        ],
      }],
    });
    put(`studio:workflow-value-sources:${[SRC, ...Object.keys(more)].sort().join(",")}`, { [SRC]: source, ...more });
  };
  const source = { package_id: SRC, object: "request" };
  const taken = (data: Record<string, unknown>, more = {}) => write({ ...stored, data, source, ...more });
  const REF = "{{trigger.record.need}}";

  it("offers the picker by the label, and says where the value comes from", () => {
    seed();
    seedSource();
    const html = draw(write(stored), started(), on);
    expect(html).toContain("Where Title comes from");
    expect(html).toContain("Type a fixed value, or take it from the Request in Purchases that starts the workflow.");
    expect(html).not.toContain("The step cannot copy a value");
    expect(html).not.toContain("People who can read");
  });

  it("shows a chosen value in words, who can read it, and no id", () => {
    seed();
    seedSource();
    const html = draw(taken({ title: REF }), started(), on);
    expect(html).toContain("From the Request in Purchases that starts the workflow");
    // The list beside the label holds "Fixed value", so no button says it twice.
    expect(html).toContain("Where Title comes from");
    expect(html).not.toContain("Use a fixed value for Title");
    expect(html).toContain("People who can read Tickets can then read these values");
    expect(html).toContain("a record with no value here stops the run");
    expect(html).not.toContain("trigger.record");
    expect(html).not.toContain(SRC);
    expect(html).not.toContain('aria-invalid="true"');
  });

  it("says at the field why the gateway refuses a stored value", () => {
    seed();
    seedRecords();
    seedSource();
    const said = (n: WorkflowGraphNode, triggers = [trigger()]) => draw(n, started("owner", triggers), on);
    expect(said(taken({ title: "{{trigger.record.salary}}" }))).toContain("Salary is a sensitive field.");
    expect(said(taken({ title: "{{trigger.record.gone}}" }))).toContain("The Request has no field &quot;gone&quot; now.");
    expect(said(taken({ title: "{{trigger.record.urgent}}" }))).toContain("Urgent does not hold the same kind of value");
    expect(said(taken({ title: "For {{trigger.record.need}}" }))).toContain("in a form that the step cannot read");
    expect(said(taken({ title: "A", done: "{{x}}" }))).toContain("A value that the step cannot read");
    expect(said(taken({ title: REF }, { source: undefined }))).toContain("does not name the app that this value comes from");
    expect(said(taken({ title: REF }, { source: { package_id: PID, object: "request" } }))).toContain("another app than the one");
    expect(said(taken({ title: REF }, { source: { package_id: SRC, object: "visit" } }))).toContain("another kind of record");
    const edit = write({ ...change, data: { title: "{{trigger.record.salary}}" }, source });
    expect(said(edit)).toContain("Salary is a sensitive field.");
  });

  it("has one way back to a fixed value: the list, or a button where there is no list", () => {
    seed();
    seedSource();
    const ways = (n: WorkflowGraphNode, triggers = [trigger()]) => {
      const html = draw(n, started("owner", triggers), on);
      expect(html).toContain("data-taken-value");
      return [html.includes("Where Title comes from"), html.includes("Use a fixed value for Title")];
    };
    const [LIST, BUTTON] = [[true, false], [false, true]];
    // "Pick again": the stored field is refused, and the list still offers others.
    expect(ways(taken({ title: "{{trigger.record.gone}}" }))).toEqual(LIST);
    expect(draw(taken({ title: "{{trigger.record.gone}}" }), started(), on)).toContain("Pick again");
    expect(ways(taken({ title: REF }, { source: undefined }))).toEqual(LIST);
    expect(ways(taken({ title: REF }), [{ kind: "schedule", enabled: true, config: {} }])).toEqual(BUTTON);
    const gone = trigger();
    expect(ways(taken({ title: REF }), [{ ...gone, config: { ...gone.config, event_type: "studio.record.deleted" } }])).toEqual(BUTTON);
    // A keyboard reaches both lists. The browser run showed that Tab skips a list without this.
    const src = readFileSync(new URL("./RecordValues.tsx", import.meta.url), "utf8");
    expect(src.match(/^\s+containFocus$/gm) ?? []).toHaveLength(src.match(/<SelectButton\b/g)!.length);
    // The app of the source is not read yet.
    clearAll();
    seed();
    expect(ways(taken({ title: REF }))).toEqual(BUTTON);
  });

  it("offers no list for a field that the app fills, and says why at a stored value", () => {
    const base = detail().objects[0];
    const [title] = base.fields;
    const copy = { ...title, key: "copy", label: "Copy", required: false };
    const more = [copy, { ...copy, key: "at", label: "Made at", type: "datetime", fill: "created" }, { ...copy, key: "total", label: "Total" },
      { ...copy, key: "api_key", label: "Door code" }];
    seed(detail({ objects: [{ ...base, fields: [...base.fields, ...more],
      rules: [{ kind: "lookup", target: "copy" }, { kind: "formula", target: "total" }] }] }));
    seedRecords();
    seedSource();
    const said = (n: WorkflowGraphNode, c = on) => draw(n, started(), c);
    const plainStep = said(write(stored));
    expect(plainStep).toContain("The app computes Copy, so a step cannot set it.");
    expect(plainStep).toContain("The app fills Made at by itself, so a step cannot set it.");
    for (const label of ["Copy", "Made at", "Total"]) expect(plainStep, label).not.toContain(`Where ${label} comes from`);
    expect(plainStep.match(/data-closed-field/g)).toHaveLength(2);
    // A stored fixed value there stops each run, so the form says how to take it out.
    expect(plainStep).not.toContain("still holds a value");
    expect(said(write({ ...stored, data: { title: "A", at: "2026-01-01" } })).match(/still holds a value for it/g)).toHaveLength(1);
    // The formula field has no row until a stored value needs a reason. It was a step that nobody could edit.
    expect(plainStep).not.toContain("computes Total");
    for (const key of ["copy", "at", "total"]) {
      const html = said(taken({ title: "A", [key]: REF }));
      expect(html, key).toContain("so a step cannot set it. Leave it out.");
      expect(html, key).toContain(">Leave it out</button>");
      const edit = said(write({ ...change, data: { [key]: REF }, source }));
      expect(edit, key).toContain("so a step cannot set it. Remove the field from this step.");
      expect(edit, key).not.toContain("Leave it out");
      const old = said(write({ ...change, data: { [key]: "A" } }));
      expect(old, key).toContain("Remove the field from this step.");
      expect(old, key).not.toContain("still holds a value");
    }
    // The form of 5c keeps its input, without the rules in the catalog.
    expect(said(write(stored), cat({ open_cards_max: 5, blocked: null }))).not.toContain("data-closed-field");
    // The owner cannot add such a field to a change.
    clearAll();
    seed(detail({ objects: [{ ...base, fields: [title, copy], rules: [{ kind: "lookup", target: "copy" }] }] }));
    seedRecords();
    seedSource();
    expect(said(write({ ...change, data: {} }))).toContain("Add a field to change");
    expect(said(write({ ...change, data: { title: "A" } }))).not.toContain("Add a field to change");
    clearAll();
    seed(detail({ objects: [{ ...base, fields: [...base.fields, ...more], rules: [] }] }));
    seedSource();
    // A field that a card hides.
    const named = cat({ open_cards_max: 5, blocked: null, values, secret_names: { parts: [], pairs: ["api_key"] } });
    expect(said(taken({ title: "A", api_key: REF }), named)).toContain("Use a fixed value, then leave the field empty.");
  });

  it("names no list in the reason where no list is", () => {
    seed();
    seedSource();
    const html = (triggers: TriggerSpec[]) => draw(taken({ title: "For {{trigger.record.need}}" }), started("owner", triggers), on);
    expect(html([trigger()])).toContain("Take the whole value of one field from the list");
    const alone = html([{ kind: "schedule", enabled: true, config: {} }]);
    expect(alone).toContain("in a form that the step cannot read. Type a fixed value");
    expect(alone).not.toContain("from the list");
  });

  it("saves a field of the draft only, and reads the source apps again", () => {
    const form = readFileSync(new URL("./StudioWriteForm.tsx", import.meta.url), "utf8");
    expect(form).toContain("added.filter(record.fixed)");
    expect(form).toContain("fields.filter((f) => record.fixed(f.key))");
    const src = readFileSync(new URL("./RecordValues.tsx", import.meta.url), "utf8");
    expect(src).toContain("fixed: (key) => !taken[key] && !closed(key),");
    // The hook seats an error only after a real read, so the source holds the button.
    expect(src).toContain("retry: read.refresh,");
    expect(src).toMatch(/\{ctx\.state === "failed" && \([\s\S]*?<Button variant="secondary" size="sm" onClick=\{ctx\.retry\}>Try again<\/Button>/);
    expect(src).toContain('read.error && !read.loading ? "failed" : "loading"');
  });

  it("offers no picker without one app and one kind of record, and says why", () => {
    seed();
    const none = (triggers: TriggerSpec[]) => {
      const html = draw(write(stored), started("owner", triggers), on);
      expect(html).not.toContain("Where Title comes from");
      return html;
    };
    expect(none([{ kind: "schedule", enabled: true, config: {} }])).toContain("Only a schedule starts this workflow");
    expect(none([trigger("")])).toContain("one app and one kind of record");
    const deleted = trigger();
    expect(none([{ ...deleted, config: { ...deleted.config, event_type: "studio.record.deleted" } }])).toContain("Only a deleted record");
  });

  it("takes the values from one source, and says it", () => {
    seed();
    seedSource({ [FAR]: null });
    const two = [trigger(), trigger("order", FAR)];
    expect(draw(write(stored), started("owner", two), on)).toContain("Record that gives the values");
    const html = draw(taken({ title: REF }), started("owner", two), on);
    expect(html).not.toContain("Record that gives the values");
    expect(html).toContain("a step takes values from one of them: Request in Purchases");
    expect(html).toContain("A run that another kind of record starts stops at this step");
    expect(html).not.toContain(FAR);
  });

  it("gives another member the choice as text, and no control and no id", () => {
    seed();
    const html = draw(taken({ title: REF }), started("other"), on);
    expect(html).toContain("Taken from the field &quot;need&quot; of the record that starts the workflow");
    expect(html).toContain("can then read these values");
    for (const absent of [PID, SRC, "Use a fixed value", "Where Title comes from", "trigger.record"]) expect(html).not.toContain(absent);
  });

  it("keeps the record of a change fixed", () => {
    seed();
    seedRecords();
    seedSource();
    const html = draw(write(change), started(), on);
    expect(html).toContain("Record that this step changes");
    expect(html).not.toContain("Where Record");
    const bad = draw(write({ ...change, record_id: "{{trigger.record.need}}" }), started(), on);
    expect(bad).toContain("The record cannot come from the trigger, so pick it here.");
    expect(bad).not.toContain("trigger.record");
  });

  it("changes nothing without the flag, and nothing without the rules", () => {
    seed();
    seedSource();
    for (const node of [write(stored), write(change), taken({ title: REF }), write({ ...stored, data: { title: REF } })]) {
      for (const role of ["owner", "other", "loading"] as const) {
        const old = draw(node, ctx(role));
        expect(draw(node, started(role), cat(undefined))).toBe(old);
        expect(old).not.toMatch(/Where Title|Use a fixed value|Try again|data-taken-value/);
      }
    }
    // An older gateway sends no `values`: the text of BRAIN-5c.
    const older = cat({ open_cards_max: 5, blocked: null });
    expect(draw(write(stored), started(), older)).toContain("The step cannot copy a value");
    expect(draw(write(stored), started(), older)).not.toContain("Where Title comes from");
  });

  it("reads the source app for the owner only, and runs no action", () => {
    const src = readFileSync(new URL("./RecordValues.tsx", import.meta.url), "utf8");
    expect(src).toContain("const rules = isOwner ? recordWrite?.values : undefined;");
    expect(src.match(/useCachedResource\(/g) ?? []).toHaveLength(1);
    expect(src).not.toMatch(/fetch\(|\.run\(|\.read\(|<(input|select|textarea|button)\b/);
  });

  // The hook seats an error only after a real read, so the source holds this one. The capture shows it.
  it("reads the package again after a failed read, with no pick", () => {
    const src = readFileSync(new URL("./StudioWriteForm.tsx", import.meta.url), "utf8");
    expect(src).not.toContain("Could not read this package. Pick it again");
    expect(src).toContain("onClick={detailRead.refresh}");
    expect(src).toContain("isOwner && recordWrite && detailKey && known !== false && detailRead.error && !detailRead.data");
  });
});
