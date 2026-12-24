// Where a lead or a deal came from, on its card (CRX rung 2a, task 6055,
// `crm_complete.md` section 5, 2a). The runner has no DOM, so the record page
// is rendered to a string.
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { keepTouch, touchLines } from "../lib/touch";
import type { EntitySlug } from "../lib/types";
import { RecordPage } from "./RecordSheet";
import RecordTouch from "./RecordTouch";

const noop = () => undefined;

const page = (entity: EntitySlug, record: Record<string, unknown>) =>
  renderToStaticMarkup(
    createElement(RecordPage, {
      entity,
      record: { id: "1", name: "Pump", lead_name: "Asha", owner_email: "a@b.test", ...record },
      statuses: [],
      timeline: [],
      dealContacts: [],
      saving: false,
      fieldDefs: null,
      tab: "overview",
      onTab: noop,
      companyName: null,
      onPatch: noop,
      onMoveStatus: noop,
      onLog: noop,
      onToggleTask: noop,
      onConvert: noop,
      onSetPrimary: noop,
      onDetach: noop,
      onOpenContact: noop,
      now: new Date("2026-12-11T10:00:00Z"),
    }),
  );

const CAME = "Contact us form, google-ads, /printers/pro";

describe("the touch on the card (CRX 2a)", () => {
  it.each(["leads", "deals"] as const)("is the first line of the card of %s", (entity) => {
    const html = page(entity, { touch: { came_from: CAME, came_at: "2026-12-01T10:00:00+00:00" } });
    expect(html).toContain("Came from: ");
    expect(html).toContain(CAME);
    expect(html.indexOf(CAME)).toBeLessThan(html.indexOf("Owner"));
    expect(html).not.toContain("Latest web form");
  });

  it("says a later post, with its day", () => {
    const html = page("leads", { touch: { came_from: CAME, latest: "Demo form", latest_at: "2026-12-09T10:00:00+00:00" } });
    expect(html).toMatch(/Latest web form: <\/span>Demo form \(9 Dec/);
  });

  it("draws nothing with no touch, as with the flag off", () => {
    for (const touch of [undefined, null, {}, [], "x", { came_from: "  " }, { came_from: 7 }]) {
      expect(page("leads", { touch })).toBe(page("leads", {}));
      expect(touchLines({ touch })).toEqual([]);
    }
    expect(page("leads", {})).not.toContain("data-record-touch");
  });

  it("draws the words of a visitor as text, never as a link", () => {
    const evil = '<a href="javascript:alert(1)">x</a> https://evil.test';
    const html = page("leads", { touch: { came_from: evil } });
    expect(html).toContain("&lt;a href=");
    const block = html.slice(html.indexOf("data-record-touch"), html.indexOf("</div>"));
    expect(block).not.toContain("<a ");
    expect(block).not.toContain("href=\"");
  });

  it("a long line opens with a button, and a short one has none", () => {
    const long = `Contact us form, ${"a-long-tag-".repeat(7)}, campaign spring, /printers/pro`;
    const draw = (came_from: string, startOpen = false) =>
      renderToStaticMarkup(createElement(RecordTouch, { record: { touch: { came_from } }, startOpen }));
    expect(draw(CAME)).not.toContain("<button");
    expect(draw(CAME)).not.toContain("line-clamp");
    const shut = draw(long);
    expect(shut).toMatch(/<button[^>]*aria-expanded="false"/);
    expect(shut).toContain("Show all");
    expect(shut).toContain("line-clamp-2");
    const open = draw(long, true);
    expect(open).toMatch(/<button[^>]*aria-expanded="true"/);
    expect(open).not.toContain("line-clamp");
    expect(open).toContain("campaign spring, /printers/pro");
    const target = /aria-controls="([^"]+)"/.exec(shut)![1];
    expect(shut).toContain(`id="${target}"`);
  });

  it("stays on the card after a save, for the same record only", () => {
    const touch = { came_from: CAME };
    expect(keepTouch({ id: "1", touch }, { id: "1", name: "B" })).toEqual({ id: "1", name: "B", touch });
    expect(keepTouch({ id: "2", touch }, { id: "1" })).toEqual({ id: "1" });
    expect(keepTouch(null, { id: "1" })).toEqual({ id: "1" });
    expect(keepTouch({ id: "1" }, { id: "1" })).toEqual({ id: "1" });
  });
});
