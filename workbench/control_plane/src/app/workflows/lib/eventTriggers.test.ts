import { clearAll, put } from "@/lib/dataCache";
import { getLivePackage, listSeenApps } from "@/lib/studio/realDoor";
import { describe, expect, it } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import TriggerPanel from "../components/TriggerPanel";
import {
  addEvent,
  cleanTriggers,
  CRM_EVENT_TYPES,
  crmEventHelp,
  crmEventOptions,
  crmRecordEventsOffered,
  catalogOffersCrmEvents,
  eventIndexes,
  eventSourceOptions,
  catalogOffersWhatsapp,
  patchAt,
  removeAt,
  setEventType,
  setFilterKey,
  setSource,
  idleTimeout,
  setIdleTimeout,
  setStudioApp,
  EVERY_KIND_NOTE,
  pickerProblem,
  pickerRead,
  studioAppOptions,
  studioRecordOptions,
} from "./eventTriggers";
import type { TriggerSpec } from "./types";

const zoho: TriggerSpec = { kind: "event", enabled: true, config: { source: "zoho", event_type: "Contacts.edit" } };
const studio: TriggerSpec = { kind: "event", enabled: true, config: { source: "studio" } };
const sched: TriggerSpec = { kind: "schedule", enabled: true, config: { cron: "0 9 * * *" } };

describe("several event triggers", () => {
  const list = [zoho, sched, studio];

  it("lists every event trigger by place", () => {
    expect(eventIndexes(list)).toEqual([0, 2]);
  });

  it("edits one event and keeps every other trigger", () => {
    const next = setEventType(list, 2, "studio.record.created");
    expect(next).toHaveLength(3);
    expect(next[0]).toEqual(zoho);
    expect(next[1]).toEqual(sched);
    expect(next[2].config.event_type).toBe("studio.record.created");
  });

  it("adds a second event and removes one without touching the rest", () => {
    const added = addEvent(list);
    expect(eventIndexes(added)).toEqual([0, 2, 3]);
    expect(removeAt(added, 0)).toEqual([sched, studio, added[3]]);
    expect(patchAt(list, 0, { enabled: false })[2]).toEqual(studio);
  });
});

describe("Studio filter", () => {
  it("saves only the keys that have a value", () => {
    let l: TriggerSpec[] = [studio];
    l = setFilterKey(l, 0, "package_id", "pkg_1");
    l = setFilterKey(l, 0, "object", "");
    l = setFilterKey(l, 0, "op", "create");
    expect(l[0].config.filter).toEqual({ package_id: "pkg_1", op: "create" });
  });

  it("leaves out an empty filter", () => {
    let l: TriggerSpec[] = [studio];
    l = setFilterKey(l, 0, "op", "update");
    l = setFilterKey(l, 0, "op", "  ");
    expect("filter" in l[0].config).toBe(false);
  });

  it("trims each value on save and drops a blank one", () => {
    const l: TriggerSpec[] = [
      { ...studio, config: { source: "studio", filter: { package_id: " pkg ", object: "   " } } },
      { ...studio, config: { source: "studio", filter: { object: " " } } },
    ];
    const out = cleanTriggers(l);
    expect(out[0].config.filter).toEqual({ package_id: "pkg" });
    expect("filter" in out[1].config).toBe(false);
  });

  it("drops the filter when the source leaves Studio", () => {
    const l: TriggerSpec[] = [
      { ...studio, config: { source: "studio", event_type: "studio.record.created", filter: { op: "create" } } },
    ];
    const out = setSource(l, 0, "zoho");
    expect(out[0].config).toEqual({ source: "zoho" });
  });

  it("leaves a blank Studio event type out", () => {
    const l = setEventType([{ ...studio, config: { source: "studio", event_type: "studio.record.created" } }], 0, "");
    expect("event_type" in l[0].config).toBe(false);
  });
});

describe("TriggerPanel", () => {
  const html = (triggers: TriggerSpec[], error?: string) =>
    renderToStaticMarkup(
      createElement(TriggerPanel, { triggers, published: true, onChange: () => {}, onClose: () => {}, error }),
    );

  it("offers Studio records and does not call it retired", () => {
    const out = html([studio]);
    expect(out).toContain("Studio records");
    expect(out).not.toContain("(retired)");
    expect(out).toContain("Any record event");
  });

  it("draws one row for each event trigger", () => {
    const out = html([zoho, studio, { ...zoho }]);
    expect(out.match(/data-testid="event-trigger"/g)).toHaveLength(3);
  });

  it("still shows a retired source as retired", () => {
    const out = html([{ kind: "event", enabled: true, config: { source: "clickup" } }]);
    expect(out).toContain("(retired) clickup");
  });

  it("shows the refusal of a save in full", () => {
    const msg = "Only the author of this workflow can add or change a Studio trigger.";
    expect(html([studio], msg)).toContain(msg);
  });
});

describe("CRM source (CRM-FORMS S3b, CRX 4b)", () => {
  const crm: TriggerSpec = {
    kind: "event", enabled: true, config: { source: "crm", event_type: "crm.form.submitted" },
  };
  const won: TriggerSpec = {
    kind: "event", enabled: true, config: { source: "crm", event_type: "crm.deal.won" },
  };
  const labels = (source: string, on: boolean) => eventSourceOptions(source, on).map((o) => o.label);
  const html = (triggers: TriggerSpec[], error: string | undefined, crmForms: boolean) =>
    renderToStaticMarkup(
      createElement(TriggerPanel, {
        triggers, published: true, onChange: () => {}, onClose: () => {}, error, crmForms,
      }),
    );

  it("offers CRM only when the org has a CRM", () => {
    expect(labels("zoho", true)).toContain("CRM");
    expect(labels("zoho", false)).not.toContain("CRM");
  });

  it("always shows a stored CRM row, and never as retired", () => {
    expect(labels("crm", false)).toContain("CRM");
    expect(labels("crm", false).some((l) => l.includes("retired"))).toBe(false);
    expect(labels("crm", true).filter((l) => l === "CRM")).toHaveLength(1);
  });

  it("lists the five record events in plain words, then the form", () => {
    expect(CRM_EVENT_TYPES.map((t) => t.value)).toEqual([
      "crm.lead.created", "crm.deal.created", "crm.deal.stage_changed",
      "crm.deal.won", "crm.deal.lost", "crm.form.submitted",
    ]);
    expect(CRM_EVENT_TYPES.map((t) => t.label)).toEqual([
      "Lead made", "Deal made", "Deal changed stage", "Deal won", "Deal lost", "Form submitted",
    ]);
  });

  it("hides Form submitted from an org with no forms, unless the row holds it", () => {
    const off = crmEventOptions(false, "crm.deal.won").map((o) => o.label);
    expect(off).toHaveLength(5);
    expect(off).not.toContain("Form submitted");
    expect(crmEventOptions(true, "crm.deal.won")).toHaveLength(6);
    expect(crmEventOptions(false, "crm.form.submitted")).toHaveLength(6);
  });

  it("offers the five only when the catalog serves them and the org is not a Mirror org", () => {
    expect(catalogOffersCrmEvents([{ source: "crm", event_type: "crm.form.submitted" }])).toBe(false);
    expect(catalogOffersCrmEvents([{ source: "crm", event_type: "crm.lead.created" }])).toBe(true);
    expect(catalogOffersCrmEvents(undefined)).toBe(false);
    expect(crmRecordEventsOffered(true, "native")).toBe(true);
    expect(crmRecordEventsOffered(true, "mirror")).toBe(false);
    expect(crmRecordEventsOffered(false, "native")).toBe(false);
    const off = crmEventOptions(true, "crm.form.submitted", false).map((o) => o.label);
    expect(off).toEqual(["Form submitted"]);
    // the source stays visible when only the forms flag shows it, and not when nothing does
    expect(eventSourceOptions("zoho", false).map((o) => o.label)).not.toContain("CRM");
  });

  it("still shows a stored record event when the org is not offered the five", () => {
    const labels = crmEventOptions(false, "crm.deal.won", false).map((o) => o.label);
    expect(labels).toEqual(["Deal won"]);
    expect(eventSourceOptions("crm", false).map((o) => o.label)).toContain("CRM");
    expect(html([won], undefined, false)).toContain("Deal won");
  });

  it("says in the help that a deal made in a Won stage starts only Deal made", () => {
    expect(crmEventHelp("crm.deal.won").text).toContain("starts only Deal made");
    expect(crmEventHelp("crm.deal.lost").text).toContain("lead convert");
    expect(crmEventHelp("crm.deal.stage_changed").text).not.toContain("only Deal made");
  });

  it("takes the type that the caller gives when the source moves to CRM", () => {
    expect(setSource([zoho], 0, "crm")[0].config).toEqual({
      source: "crm", event_type: "crm.form.submitted",
    });
    expect(setSource([zoho], 0, "crm", "crm.lead.created")[0].config).toEqual({
      source: "crm", event_type: "crm.lead.created",
    });
    const s = setSource([{ ...studio, config: { source: "studio", event_type: "studio.record.created", filter: { op: "create" } } }], 0, "crm");
    expect(s[0].config).toEqual({ source: "crm", event_type: "crm.form.submitted" });
  });

  it("changes the type of a CRM row to each of the five", () => {
    for (const t of CRM_EVENT_TYPES) {
      expect(setEventType([crm], 0, t.value)[0].config).toEqual({
        source: "crm", event_type: t.value,
      });
    }
  });

  it("drops the CRM type when the source leaves CRM", () => {
    expect(setSource([won], 0, "studio")[0].config).toEqual({ source: "studio" });
    expect(setSource([crm], 0, "zoho")[0].config).toEqual({ source: "zoho" });
  });

  it("keeps a provider type between two provider sources", () => {
    expect(setSource([zoho], 0, "gmail")[0].config).toEqual({ source: "gmail", event_type: "Contacts.edit" });
  });

  it("draws the form row with its type and help line, with the flag off too", () => {
    for (const on of [true, false]) {
      const out = html([crm], undefined, on);
      expect(out).toContain("CRM");
      expect(out).toContain("Form submitted");
      expect(out).toContain("{{trigger.form_id}}");
      expect(out).not.toContain("(retired)");
    }
  });

  it("draws a deal row with its own help line and ids", () => {
    const out = html([won], undefined, false);
    expect(out).toContain("Deal won");
    expect(out).toContain("moves into a Won stage");
    expect(out).toContain("{{trigger.record_id}}");
    expect(out).toContain("{{trigger.to_stage_id}}");
    expect(out).not.toContain("{{trigger.form_id}}");
  });

  it("names each type in its help line", () => {
    expect(crmEventHelp("crm.lead.created").text).toContain("new lead");
    expect(crmEventHelp("crm.deal.created").text).toContain("new deal");
    expect(crmEventHelp("crm.deal.lost").text).toContain("Lost stage");
    expect(crmEventHelp("crm.deal.stage_changed").vars).toContain("from_stage_id");
  });

  it("draws a stored CRM row with no type as Form submitted", () => {
    const out = html([{ ...crm, config: { source: "crm" } }], undefined, false);
    expect(out).toContain("Form submitted");
  });
});

describe("WhatsApp channel source (task 5515)", () => {
  const wa: TriggerSpec = {
    kind: "event", enabled: true, config: { source: "whatsapp", event_type: "channel.message" },
  };
  const labels = (source: string, on: boolean) =>
    eventSourceOptions(source, false, on).map((o) => o.label);
  const html = (triggers: TriggerSpec[], whatsappEvents: boolean) =>
    renderToStaticMarkup(
      createElement(TriggerPanel, {
        triggers, published: true, onChange: () => {}, onClose: () => {},
        crmForms: false, whatsappEvents,
      }),
    );

  it("offers WhatsApp only when the catalog serves the topic", () => {
    expect(labels("zoho", true)).toContain("WhatsApp");
    expect(labels("zoho", false)).not.toContain("WhatsApp");
  });

  it("an org off the flag sees the same list as before", () => {
    expect(eventSourceOptions("zoho", false).map((o) => o.value)).toEqual([
      "zoho", "gmail", "custom", "studio",
    ]);
  });

  it("always shows a stored WhatsApp row, and never as retired", () => {
    expect(labels("whatsapp", false)).toContain("WhatsApp");
    expect(labels("whatsapp", false).some((l) => l.includes("retired"))).toBe(false);
    expect(labels("whatsapp", true).filter((l) => l === "WhatsApp")).toHaveLength(1);
    expect(html([wa], false)).not.toContain("(retired)");
  });

  it("takes the one type when the source moves to WhatsApp, and drops a Studio filter", () => {
    expect(setSource([zoho], 0, "whatsapp")[0].config).toEqual({
      source: "whatsapp", event_type: "channel.message",
    });
    const studioRow: TriggerSpec = {
      kind: "event", enabled: true,
      config: { source: "studio", event_type: "studio.record.created", filter: { op: "create" } },
    };
    expect(setSource([studioRow], 0, "whatsapp")[0].config).toEqual({
      source: "whatsapp", event_type: "channel.message",
    });
    expect(setSource([wa], 0, "zoho")[0].config).toEqual({ source: "zoho" });
  });

  it("reads the catalog topics", () => {
    const topic = { source: "whatsapp", event_type: "channel.message" };
    expect(catalogOffersWhatsapp([{ source: "projects", event_type: "pm.task.created" }, topic])).toBe(true);
    expect(catalogOffersWhatsapp([{ source: "projects", event_type: "pm.task.created" }])).toBe(false);
    expect(catalogOffersWhatsapp(undefined)).toBe(false);
  });
});

describe("the idle time of a WhatsApp conversation (WB-46b-1)", () => {
  const row = {
    kind: "event" as const,
    enabled: true,
    config: { source: "whatsapp", event_type: "channel.message" },
  };

  it("writes a number, and a blank text removes it", () => {
    const set = setIdleTimeout([row], 0, "45");
    expect(set[0].config.idle_timeout_minutes).toBe(45);
    expect(idleTimeout(set[0])).toBe("45");
    const cleared = setIdleTimeout(set, 0, "");
    expect("idle_timeout_minutes" in cleared[0].config).toBe(false);
    expect(idleTimeout(cleared[0])).toBe("");
  });

  it("leaves with the WhatsApp source, because the gateway refuses it elsewhere", () => {
    const set = setIdleTimeout([row], 0, "45");
    expect("idle_timeout_minutes" in setSource(set, 0, "zoho")[0].config).toBe(false);
    expect(setSource(set, 0, "whatsapp")[0].config.idle_timeout_minutes).toBe(45);
  });
});

/**
 * BRAIN-5c. The owner picks the app and the kind of record by name.
 * Mutation: draw the pickers with no `studioPicker`. "keeps the text fields" turns red.
 */
describe("the pickers of a Studio trigger (BRAIN-5c)", () => {
  const PID = "11111111-1111-4111-8111-111111111111";
  const row: TriggerSpec = {
    kind: "event", enabled: true,
    config: { source: "studio", event_type: "studio.record.created", filter: { package_id: PID, object: "visit" } },
  };
  const html = (t: TriggerSpec, studioPicker?: boolean) =>
    renderToStaticMarkup(
      createElement(TriggerPanel, { triggers: [t], published: true, onChange: () => {}, onClose: () => {}, studioPicker }),
    );

  it("keeps the text fields without the prop", () => {
    expect(html(row)).toBe(html(row, false));
    expect(html(row)).toContain("App (blank = any app)");
    expect(html(row)).toContain("Any operation");
  });

  it("draws the pickers for the owner, and no typed id", () => {
    const out = html(row, true);
    expect(out).toContain("App whose records start the workflow");
    expect(out).toContain("Kind of record that starts the workflow");
    expect(out).not.toContain("App (blank = any app)");
    expect(out).not.toContain("Studio operation");
    const stored = { ...row, config: { ...row.config, filter: { op: "update" } } };
    expect(html(stored, true)).toContain("Studio operation");
  });

  it("names each app, and keeps a stored value that the list lacks", () => {
    const apps = [{ id: PID, name: "Site visits" }];
    expect(studioAppOptions(apps, PID).map((o) => o.label)).toEqual(["Any app", "Site visits"]);
    expect(studioAppOptions(apps, "gone").at(-1)).toEqual({ value: "gone", label: "Your app" });
    expect(studioAppOptions(apps, "gone", "App that you cannot open").at(-1)?.label).toBe("App that you cannot open");
    // An installed app starts the workflow too (`_author_may_hear`), and it says so.
    expect(studioAppOptions([{ id: "x", name: "Stock", mine: false }], "").at(-1)).toEqual({ value: "x", label: "Stock", hint: "Installed" });
    expect(studioAppOptions(undefined, PID).map((o) => o.value)).toEqual(["", PID]);
    const objects = [{ name: "visit", label: "Visit" }, { name: "part", label: null }];
    expect(studioRecordOptions(objects, "visit").map((o) => o.label)).toEqual(["Any kind of record", "Visit", "part"]);
    expect(studioRecordOptions(undefined, "visit").map((o) => o.value)).toEqual(["", "visit"]);
  });

  it("drops the kind of record with its app", () => {
    expect(setStudioApp([row], 0, "other")[0].config.filter).toEqual({ package_id: "other" });
    expect("filter" in setStudioApp([row], 0, "")[0].config).toBe(false);
  });

  // `SelectButton` fires for the current value too. Mutation: drop the test of the same app.
  it("keeps the kind of record when the owner picks the same app again", () => {
    const list = [row];
    expect(setStudioApp(list, 0, PID)).toBe(list);
  });

  // Mutations: drop the note, or drop `!object` from its test.
  it("says that each kind starts the workflow while no kind is chosen", () => {
    const [other] = setStudioApp([row], 0, "22222222-2222-4222-8222-222222222222");
    expect(html(other, true)).toContain(EVERY_KIND_NOTE);
    expect(html(row, true)).not.toContain(EVERY_KIND_NOTE);
    expect(html({ ...row, config: { source: "studio" } }, true)).not.toContain(EVERY_KIND_NOTE);
    expect(html(other)).not.toContain(EVERY_KIND_NOTE);
  });

  // The hook keeps only the message of an error, so each case goes through the
  // real read. Mutations: drop the 403 of `pickerRead`, or the test of STUDIO_OFF.
  it("tells an app that is gone or closed from a lost connection", async () => {
    const said = async (what: "app" | "list", answer: () => Promise<Response>) => {
      const get = answer as unknown as typeof fetch;
      const read: Promise<unknown> = what === "app" ? getLivePackage(PID, get) : listSeenApps(get);
      return pickerProblem(what, await pickerRead(read).then(() => "no error", (e: Error) => e.message));
    };
    for (const status of [404, 403]) {
      const closed = async () => new Response("{}", { status });
      expect(await said("app", closed)).toMatchObject({ retry: false, text: expect.stringContaining("gone, or you cannot open it") });
      expect(await said("list", closed)).toMatchObject({ retry: false, text: expect.stringContaining("administrator") });
    }
    for (const lost of [async () => { throw new TypeError("Failed to fetch"); }, async () => new Response("{}", { status: 502 })]) {
      expect(await said("app", lost)).toMatchObject({ retry: true, text: expect.stringContaining("Check the connection") });
    }
  });

  // Mutation: read `installed` never. The installed app leaves the list.
  it("lists the owned and the installed apps by the read that exists", async () => {
    const asked: string[] = [];
    const answer = { packages: [{ id: "a", name: "Mine" }], installed: [{ id: "a", name: "Mine" }, { id: "b", name: "Stock" }] };
    const get = (body: unknown) => (async (url: string) => {
      asked.push(url);
      return new Response(JSON.stringify(body));
    }) as unknown as typeof fetch;
    expect(await listSeenApps(get(answer))).toEqual([{ id: "a", name: "Mine", mine: true }, { id: "b", name: "Stock", mine: false }]);
    expect(await listSeenApps(get({ packages: [] }))).toEqual([]);
    expect(asked).toEqual(Array(2).fill("/api/studio/packages?scope=seen"));
  });

  it("draws each app of that read in the panel", () => {
    put("/api/studio/packages?scope=seen", [{ id: PID, name: "Stock", mine: false }]);
    expect(html(row, true)).toContain("Stock");
    clearAll();
  });
});
