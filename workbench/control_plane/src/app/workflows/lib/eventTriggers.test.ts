import { describe, expect, it } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import TriggerPanel from "../components/TriggerPanel";
import {
  addEvent,
  cleanTriggers,
  eventIndexes,
  eventSourceOptions,
  catalogOffersWhatsapp,
  patchAt,
  removeAt,
  setEventType,
  setFilterKey,
  setSource,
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

describe("CRM forms source (CRM-FORMS S3b)", () => {
  const crm: TriggerSpec = {
    kind: "event", enabled: true, config: { source: "crm", event_type: "crm.form.submitted" },
  };
  const labels = (source: string, on: boolean) => eventSourceOptions(source, on).map((o) => o.label);
  const html = (triggers: TriggerSpec[], error: string | undefined, crmForms: boolean) =>
    renderToStaticMarkup(
      createElement(TriggerPanel, {
        triggers, published: true, onChange: () => {}, onClose: () => {}, error, crmForms,
      }),
    );

  it("offers CRM forms only when the org takes forms", () => {
    expect(labels("zoho", true)).toContain("CRM forms");
    expect(labels("zoho", false)).not.toContain("CRM forms");
  });

  it("always shows a stored CRM row, and never as retired", () => {
    expect(labels("crm", false)).toContain("CRM forms");
    expect(labels("crm", false).some((l) => l.includes("retired"))).toBe(false);
    expect(labels("crm", true).filter((l) => l === "CRM forms")).toHaveLength(1);
  });

  it("takes the one CRM type when the source moves to CRM", () => {
    expect(setSource([zoho], 0, "crm")[0].config).toEqual({
      source: "crm", event_type: "crm.form.submitted",
    });
    const s = setSource([{ ...studio, config: { source: "studio", event_type: "studio.record.created", filter: { op: "create" } } }], 0, "crm");
    expect(s[0].config).toEqual({ source: "crm", event_type: "crm.form.submitted" });
  });

  it("drops the CRM type when the source leaves CRM", () => {
    expect(setSource([crm], 0, "studio")[0].config).toEqual({ source: "studio" });
    expect(setSource([crm], 0, "zoho")[0].config).toEqual({ source: "zoho" });
  });

  it("keeps a provider type between two provider sources", () => {
    expect(setSource([zoho], 0, "gmail")[0].config).toEqual({ source: "gmail", event_type: "Contacts.edit" });
  });

  it("draws the CRM row with its type and help line, with the flag off too", () => {
    for (const on of [true, false]) {
      const out = html([crm], undefined, on);
      expect(out).toContain("CRM forms");
      expect(out).toContain("Form submitted");
      expect(out).toContain("{{trigger.form_id}}");
      expect(out).not.toContain("(retired)");
    }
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
