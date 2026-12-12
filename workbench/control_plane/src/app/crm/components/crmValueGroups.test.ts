// The value groups of the lead source (CRX rung 2b, task 6056, crm_complete.md
// §5 2b). The runner has no DOM, so each view is rendered to a string, and a
// wire that only the page holds is read from its source.
import { readFileSync } from "node:fs";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { IDLE_ACTION } from "@/lib/useAction";

import { pruneFilters } from "../lib/filterBar";
import { activeFilterChips, filterFields } from "../lib/filterFields";
import { extraQuery } from "../lib/filters";
import { visibleSections } from "../lib/settingsSections";
import { DEFAULT_VIEW, parseView, serializeView, type CrmView } from "../lib/urlState";
import * as vg from "../lib/valueGroups";
import type { GroupPatch, ValueGroup, ValueGroupsBody } from "../lib/valueGroups";
import { ValueGroupsView, type ValueGroupHandlers } from "./ValueGroupsCard";

const read = (rel: string) => readFileSync(new URL(rel, import.meta.url), "utf8");
const noop = () => undefined;
const textOf = (html: string) => html.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");

const G1 = "0f5b6b52-8a35-4b0b-9a3a-5d2f7a3f9c01";
const G3 = "0f5b6b52-8a35-4b0b-9a3a-5d2f7a3f9c03";
const ONLINE: ValueGroup = {
  id: G1, label: "Online", state: "approved", records: 11,
  values: [{ value: "Web form", records: 8 }, { value: "Landing page", records: 3 }],
};
const SUGGESTED: ValueGroup = {
  id: "g2", label: "Shows", state: "proposed", records: 5,
  values: [{ value: "Expo, hall 2", records: 4 }, { value: "Expo", records: 1 }],
};
const BODY: ValueGroupsBody = {
  entity: "leads", field: "lead_source", label: "Lead source",
  groups: [ONLINE, SUGGESTED],
  values: [{ value: "Referral", records: 2 }, { value: "Old list", records: 0 }],
  more: 0, can_edit: true, can_suggest: true,
};

const handlers: ValueGroupHandlers = {
  onUse: noop, onRemove: noop, onRename: noop, onTakeOut: noop, onAdd: noop, onNew: noop,
};

function view(over: Partial<Parameters<typeof ValueGroupsView>[0]> = {}): string {
  return renderToStaticMarkup(createElement(ValueGroupsView, {
    body: BODY, busy: false, onSuggest: noop, mark: { ...IDLE_ACTION, done: false } as never,
    handlers, ...over,
  }));
}

// ── The settings section ───────────────────────────────────────────────────

describe("the section", () => {
  const ids = (ctx: Parameters<typeof visibleSections>[0]) => visibleSections(ctx).map((s) => s.id);

  it("shows to an admin only, and only while the server says that it is on", () => {
    for (const mode of ["native", "mirror"] as const) {
      const admin = { isAdmin: true, mode };
      expect(ids({ ...admin, valueGroups: true })).toContain("value-groups");
      expect(ids({ isAdmin: false, mode, valueGroups: true })).not.toContain("value-groups");
      // Off, the list of the sections is the one of before.
      expect(ids({ ...admin, valueGroups: false })).toEqual(ids(admin));
      expect(ids(admin)).not.toContain("value-groups");
    }
  });

  it("is drawn by the page, as the Change history is", () => {
    const page = read("../page.tsx");
    expect(page).toMatch(/settingsSection === "value-groups" \? \(\s*(\/\/[^\n]*\s*)?<ValueGroupsCard \/>/);
    expect(page).toContain("valueGroups: valueGroups.on");
  });
});

// ── The card ───────────────────────────────────────────────────────────────

describe("the card", () => {
  it("lists the suggestions, the groups and the other sources with their leads", () => {
    const words = textOf(view());
    for (const part of [
      "Group values", "Suggest groups",
      "Suggestions A suggestion changes no count until you use it. Shows 5 leads Use this group Dismiss",
      "Groups Online 11 leads Rename Delete group",
      "Not in a group Referral 2 leads", "Old list 0 leads",
    ]) {
      expect(words).toContain(part);
    }
    expect(vg.leadsText(1)).toBe("1 lead");
  });

  it("says what is empty and what to do next", () => {
    const empty = textOf(view({ body: { ...BODY, groups: [], values: [] } }));
    expect(empty).toContain(vg.NO_GROUPS);
    expect(empty).toContain(vg.NO_VALUES);
    expect(textOf(view({ body: { ...BODY, values: [] } }))).toContain(vg.ALL_GROUPED);
    // A read that failed offers a retry, and the first read says it loads.
    expect(textOf(view({ body: null, error: "The CRM is busy." }))).toContain("The CRM is busy. Retry");
    expect(textOf(view({ body: null, loading: true }))).toContain("Loading…");
  });

  it("hides the button while no suggestion can run", () => {
    expect(view({ body: { ...BODY, can_suggest: false } })).not.toContain(vg.SUGGEST_LABEL);
    // With fewer than two sources there is nothing to compare.
    const one = view({ body: { ...BODY, values: BODY.values.slice(0, 1) } });
    expect(one).toMatch(/<button[^>]*disabled=""[^>]*>(?:(?!<\/button>).)*Suggest groups/);
  });

  it("takes no click while a write runs", () => {
    const open = (html: string) => (html.match(/<button[^>]*>/g) ?? []).filter((b) => !b.includes('disabled=""'));
    expect(open(view({ busy: true }))).toEqual([]);
    expect(open(view({ asking: true }))).toEqual([]);
    expect(open(view()).length).toBeGreaterThan(5);
  });

  it("shows 30 sources and a way to see each one", () => {
    const values = Array.from({ length: 45 }, (_, i) => ({ value: `Source ${i}`, records: 1 }));
    const words = textOf(view({ body: { ...BODY, values } }));
    expect(words).toContain("Show all 45");
    expect(words).not.toContain("Source 30 ");
  });

  it("draws the words of a stranger as text", () => {
    const nasty = '<img src=x onerror="alert(1)"><script>alert(1)</script>';
    const html = view({
      body: {
        ...BODY,
        groups: [{ ...ONLINE, values: [{ value: nasty, records: 1 }] }],
        values: [{ value: nasty, records: 1 }],
      },
    });
    expect(html).not.toContain("<img");
    expect(html).not.toContain("<script");
    expect(html).toContain("&lt;script&gt;");
    // No file of the screen can put markup on the page.
    for (const file of ["./ValueGroupsCard.tsx", "../lib/valueGroups.ts"]) {
      expect(read(file)).not.toMatch(/dangerouslySetInnerHTML|innerHTML/);
    }
  });
});

describe("what Suggest groups found", () => {
  it("counts the new suggestions, and says when there is none", () => {
    expect(vg.suggestedText(BODY, BODY)).toBe(vg.NO_SUGGESTION);
    expect(vg.suggestedText(undefined, BODY)).toBe("1 new suggestion");
    expect(vg.suggestedText({ ...BODY, groups: [] }, {
      ...BODY, groups: [SUGGESTED, { ...SUGGESTED, id: "g3" }],
    })).toBe("2 new suggestions");
  });
});

// ── Each write and its Undo ────────────────────────────────────────────────

/** A server that keeps groups, with the routes of the card. A group that was
 *  deleted comes back with its id. */
function server(start: ValueGroup[]) {
  let groups = [...start];
  const all = new Map(start.map((g) => [g.id, g]));
  let next = 10;
  const log: string[] = [];
  const answer = () => ({ ...BODY, groups });
  return {
    log,
    get groups() {
      return groups;
    },
    api: {
      createGroup: vi.fn(async (label: string, values: string[]) => {
        log.push(`create ${label} [${values.join("|")}]`);
        const made: ValueGroup = {
          id: `g${next++}`, label, state: "approved", records: 0,
          values: values.map((value) => ({ value, records: 0 })),
        };
        all.set(made.id, made);
        groups = [...groups, made];
        return answer();
      }),
      restoreGroup: vi.fn(async (id: string) => {
        log.push(`restore ${id}`);
        groups = [...groups, all.get(id) as ValueGroup];
        return answer();
      }),
      patchGroup: vi.fn(async (id: string, body: GroupPatch) => {
        log.push(`patch ${id} ${JSON.stringify(body)}`);
        return answer();
      }),
      deleteGroup: vi.fn(async (id: string) => {
        log.push(`delete ${id}`);
        groups = groups.filter((g) => g.id !== id);
        return answer();
      }),
    },
  };
}

type Spec = ReturnType<typeof vg.makeSpec>;
type Entry = { undo: () => Promise<void>; redo: () => Promise<void> };

/** The Undo of a write that landed. */
const entryOf = (spec: Spec): Entry =>
  (typeof spec.undo === "function" ? spec.undo(undefined) : spec.undo) as Entry;

/** Write, then Undo, Redo and Undo, each one twice: an entry is idempotent. */
async function walk(spec: Spec) {
  await spec.write();
  const entry = entryOf(spec);
  for (const step of ["undo", "redo", "undo"] as const) {
    await entry[step]();
    await entry[step]();
  }
}

describe("a write and its Undo", () => {
  it("a new group goes, comes back and goes", async () => {
    const s = server([]);
    await walk(vg.makeSpec(s.api, "Referral", ["Referral"]));
    // One group with one id for life, so a saved view that names it finds it.
    expect(s.log).toEqual([
      "create Referral [Referral]", "delete g10", "restore g10", "delete g10",
    ]);
    expect(s.groups).toEqual([]);
  });

  it("a deleted group comes back with its values, and a suggestion as a suggestion", async () => {
    const s = server([ONLINE]);
    await walk(vg.removeSpec(s.api, ONLINE));
    expect(s.log).toEqual([`delete ${G1}`, `restore ${G1}`, `delete ${G1}`, `restore ${G1}`]);
    expect(s.groups).toEqual([ONLINE]);
    const d = server([SUGGESTED]);
    const spec = vg.removeSpec(d.api, SUGGESTED);
    await spec.write();
    await entryOf(spec).undo();
    expect(d.log).toEqual(["delete g2", "restore g2"]);
    expect(d.groups).toEqual([SUGGESTED]);
  });

  it("a change puts the old value back", async () => {
    for (const [make, forward, back] of [
      [(s) => vg.renameSpec(s.api, ONLINE, "Digital"), { label: "Digital" }, { label: "Online" }],
      [(s) => vg.addSpec(s.api, ONLINE, "Referral"), { add: ["Referral"] }, { remove: ["Referral"] }],
      [(s) => vg.takeOutSpec(s.api, ONLINE, "Web form"), { remove: ["Web form"] }, { add: ["Web form"] }],
      [(s) => vg.approveSpec(s.api, SUGGESTED), { state: "approved" }, { state: "proposed" }],
    ] as Array<[(s: ReturnType<typeof server>) => Spec, GroupPatch, GroupPatch]>) {
      const s = server([ONLINE, SUGGESTED]);
      const spec = make(s);
      await spec.write();
      const entry = entryOf(spec);
      await entry.undo();
      await entry.redo();
      expect(s.api.patchGroup.mock.calls.map((c) => c[1])).toEqual([forward, back, forward]);
    }
  });

  it("a rename that the server refuses fails with its words, and the group stays", async () => {
    const s = server([ONLINE]);
    const words = "\"Referral\" is a lead source of its own. Add it to the group first.";
    s.api.patchGroup.mockRejectedValueOnce(new Error(words));
    const spec = vg.renameSpec(s.api, ONLINE, "Referral");
    await expect(spec.write()).rejects.toThrow(words);
    expect(s.groups).toEqual([ONLINE]);
    // The Undo of a rename that went through sends the old name, and no more.
    const ok = server([ONLINE]);
    const done = vg.renameSpec(ok.api, ONLINE, "Digital");
    await done.write();
    await entryOf(done).undo();
    expect(ok.api.patchGroup.mock.calls.map((c) => c[1])).toEqual([
      { label: "Digital" }, { label: "Online" },
    ]);
  });

  it("offers each group, then a new one with the name of the source", () => {
    expect(vg.groupChoices([ONLINE], "Referral")).toEqual([
      { value: G1, label: "Online", hint: "11 leads" },
      { value: vg.NEW_GROUP, label: "New group", hint: "Referral" },
    ]);
  });
});

// ── The filter of the leads ────────────────────────────────────────────────

describe("the filter of the leads", () => {
  const ON = { on: true, body: BODY };
  const leads = (over: Partial<CrmView> = {}): CrmView => ({ ...DEFAULT_VIEW, tab: "leads", ...over });

  it("offers each group, then each source outside the groups in use", () => {
    const def = vg.leadSourceDef(BODY);
    expect(def.options).toEqual([
      // A group goes by its id, so a rename changes no saved view.
      { value: `group:${G1}:Online`, label: "Online" },
      // A suggestion is no group yet, so its sources stay on their own. A
      // comma in the URL means "or", so it goes as a space.
      { value: "value:Expo hall 2", label: "Expo, hall 2" },
      { value: "value:Referral", label: "Referral" },
      { value: "value:Expo", label: "Expo" },
    ]);
    const fields = filterFields("leads", vg.leadSourceFilters("leads", ON, leads()));
    expect(fields.find((f) => f.id === "custom:lead_source")).toMatchObject({
      label: "Lead source", group: "Choices", kind: "options",
    });
    // The other "Source" is how a lead was made. It stays.
    expect(fields.some((f) => f.id === "source")).toBe(true);
  });

  it("shows on the leads only, and only while the groups are on", () => {
    for (const entity of ["deals", "contacts", "organizations", null] as const) {
      expect(vg.leadSourceFilters(entity, ON, leads())).toEqual([]);
    }
    expect(vg.leadSourceFilters("leads", { on: false, body: BODY }, leads())).toEqual([]);
    // With no choice it hides. A view that filters by it keeps the name of the chip.
    const unread = { on: true, body: null };
    expect(vg.leadSourceFilters("leads", unread, leads())).toEqual([]);
    const asked = leads({ custom: { lead_source: [`group:${G1}:Online`] } });
    const fields = filterFields("leads", vg.leadSourceFilters("leads", unread, asked));
    expect(activeFilterChips(asked, fields).map((c) => c.label)).toEqual(["Lead source: Online"]);
  });

  it("hides when a custom field has the key lead_source", () => {
    expect(vg.leadSourceFilters("leads", ON, leads(), [{ key: "lead_source" }])).toEqual([]);
    expect(vg.leadSourceFilters("leads", ON, leads(), [{ key: "region" }])).toHaveLength(1);
    expect(vg.leadSourceFilters("leads", ON, leads(), null)).toHaveLength(1);
  });

  it("goes to the list, the board and the URL as one value, and names itself", () => {
    const asked = [`group:${G1}:Online`, "value:Expo hall 2"];
    const view = leads({ custom: { lead_source: asked } });
    expect(extraQuery("leads", view)).toEqual({ "custom.lead_source.in": asked.join(",") });
    expect(parseView(serializeView(view)).custom).toEqual(view.custom);
    const fields = filterFields("leads", vg.leadSourceFilters("leads", ON, view));
    expect(activeFilterChips(view, fields).map((c) => c.label)).toEqual([
      "Lead source: Online, Expo, hall 2",
    ]);
  });

  // A saved view holds the filter as it was saved. Each answer below is the
  // one that the server gives later.
  const chipOf = (item: string, body: ValueGroupsBody | null) => {
    const view = leads({ custom: { lead_source: [item] } });
    const filters = vg.leadSourceFilters("leads", { on: true, body }, view);
    const option = filters[0].def.options?.find((o) => (o as { value: string }).value === item);
    expect(option, "the choice of the view is ticked").toBeDefined();
    const [chip, ...rest] = activeFilterChips(view, filterFields("leads", filters));
    expect(rest).toEqual([]);
    return chip.label;
  };
  const withGroups = (...groups: ValueGroup[]): ValueGroupsBody => ({ ...BODY, groups });

  it("keeps a saved view on its group through a rename, and back", () => {
    const item = vg.groupToken(ONLINE);
    expect(chipOf(item, BODY)).toBe("Lead source: Online");
    const renamed = withGroups({ ...ONLINE, label: "Digital" });
    expect(chipOf(item, renamed)).toBe("Lead source: Digital");
    expect(chipOf(item, BODY)).toBe("Lead source: Online");
    // One choice for the group, with the spelling of the view: a tick takes it out.
    const def = vg.leadSourceDef(renamed, [item]);
    expect(def.options?.filter((o) => (o as { label: string }).label === "Digital")).toEqual([
      { value: item, label: "Digital" },
    ]);
    // Two spellings of one group are no group that is gone.
    const labels = vg.leadSourceDef(renamed, [item, vg.groupToken(renamed.groups[0])]).options;
    expect(labels?.map((o) => (o as { label: string }).label)).not.toContain(
      "Digital (no longer a group)",
    );
  });

  it("says in the chip when the group of a saved view is gone, and waits for the first answer", () => {
    const item = vg.groupToken(ONLINE);
    for (const body of [withGroups(), withGroups({ ...ONLINE, state: "proposed" })]) {
      expect(chipOf(item, body)).toBe("Lead source: Online (no longer a group)");
    }
    // A new group with the old name is another group.
    expect(chipOf(item, withGroups({ ...ONLINE, id: G3 }))).toBe(
      "Lead source: Online (no longer a group)",
    );
    expect(chipOf(item, null)).toBe("Lead source: Online");
  });

  it("keeps a saved view on its source when a group of that name comes later", () => {
    const item = vg.valueToken("Referral");
    const later = {
      ...withGroups({ ...ONLINE, label: "Referral", values: [{ value: "Referral", records: 2 }] }),
      values: [],
    };
    const options = vg.leadSourceDef(later, [item]).options;
    expect(options?.map((o) => (o as { value: string }).value)).toEqual([
      `group:${G1}:Referral`, item,
    ]);
    expect(chipOf(item, later)).toBe("Lead source: Referral");
    // A plain word of an old link is the group of that name, then the source.
    expect(chipOf("referral", later)).toBe("Lead source: Referral");
    expect(chipOf("referral", BODY)).toBe("Lead source: Referral");
    expect(chipOf("Billboard", BODY)).toBe("Lead source: Billboard");
  });

  it("is dropped from a link while the groups are off", () => {
    // The link of a colleague, or a saved view from before the flag went off.
    for (const item of [vg.groupToken(ONLINE), vg.valueToken("Referral"), "Online"]) {
      const view = parseView(new URLSearchParams({ tab: "leads", "cf.lead_source": item }));
      expect(view.custom).toEqual({ lead_source: [item] });
      const off = pruneFilters(view, vg.withLeadSource("leads", [], false), false);
      expect(extraQuery("leads", off.view)).toEqual({});
      expect(off.removed).toEqual(["lead_source"]);
      expect(vg.leadSourceFilters("leads", { on: false, body: null }, view)).toEqual([]);
      const fields = filterFields("leads", []);
      expect(activeFilterChips(off.view, fields)).toEqual([]);
    }
  });

  it("is dropped before the request while the groups are off", () => {
    const view = leads({ custom: { lead_source: ["Online"] } });
    const off = pruneFilters(view, vg.withLeadSource("leads", [], false), false);
    expect(off.view.custom).toEqual({});
    expect(off.removed).toEqual(["lead_source"]);
    const on = pruneFilters(view, vg.withLeadSource("leads", [], true), false);
    expect(on.view).toBe(view);
    // Only the leads have it, and a failed read of the fields stays a failure.
    expect(vg.withLeadSource("deals", [], true)).toEqual([]);
    expect(vg.withLeadSource("leads", null, true)).toBeNull();
  });

  it("sends no request while the server does not say that the groups are on", () => {
    const hook = read("../lib/useValueGroups.ts");
    expect(hook).toContain("mode.body?.value_groups === true");
    expect(hook).toContain("on && wanted ? (deals ? VALUE_GROUPS_DEALS_KEY : VALUE_GROUPS_KEY) : null");
  });
});
