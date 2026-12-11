// The "Connected" mark on the Share tab and in the list (CRM-M10-UX-5, task 5015).
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { createFormsStub, seedForms, TARGETS } from "../../lib/forms/__fixtures__/formsStub";
import { modelOf, toInput } from "../../lib/forms/editorState";
import { cspLine, HELP_QUESTION } from "../../lib/forms/embedDiagnose";
import { NOT_CONNECTED, seenText } from "../../lib/forms/listModel";
import type { FormEmbed, SeenOn } from "../../lib/forms/types";
import ConnectedMark, { ConnectedView, EmbedHelp } from "./ConnectedMark";
import FormsList from "./FormsList";
import SharePicker from "./SharePicker";

const html = (el: React.ReactElement) => renderToStaticMarkup(el);
const noop = () => {};
const NOW = Date.parse("2026-12-10T12:00:00Z");
const DAY = 86_400_000;
const seen = (host = "www.acme.com", days = 0): SeenOn => {
  const at = new Date(NOW - days * DAY - 5 * 60_000).toISOString();
  return { host, via: "script", first_at: at, last_at: at };
};
const form = seedForms().find((f) => f.id === "form-live")!;
const embed: FormEmbed = JSON.parse(createFormsStub().handle("GET", "/api/crm/forms/form-live/embed").body);
const view = (list: SeenOn[], watching = true, failed = false) =>
  html(createElement(ConnectedView, { seen: list, nowMs: NOW, watching, failed, onCheck: noop }));

describe("ConnectedView", () => {
  it("waits, and announces the change by itself", () => {
    const out = view([]);
    expect(out).toContain('data-forms-connection="waiting"');
    expect(out).toContain("Waiting for your website");
    expect(out).toContain('role="status"');
    expect(out).not.toContain("Check again");
  });
  it("offers Check again only when the reads ended", () => {
    expect(view([], false)).toContain("Check again");
    expect(view([seen("a.com", 20)], false)).toContain("Check again");
    expect(view([seen()], false)).toContain("Check again");
    expect(view([seen()])).not.toContain("Check again");
  });
  it("says that it could not check, and not that it waits", () => {
    const out = view([], true, true);
    for (const w of ['data-forms-connection="unknown"', "Not checked", "We could not check"]) expect(out).toContain(w);
    expect(out).not.toContain("Waiting");
    expect(view([seen()], true, true)).toContain('data-forms-connection="connected"');
  });
  it("is connected with the website and the time, and no list for one website", () => {
    const out = view([seen()]);
    for (const w of ['data-forms-connection="connected"', "Connected", "www.acme.com", "5 min ago"]) expect(out).toContain(w);
    expect(out).not.toContain("Seen on");
  });
  it("counts the websites when there are more", () => {
    expect(view([seen(), seen("shop.acme.com"), seen("acme.org", 3)])).toContain("Seen on 3 websites");
  });
  it("says when no website loaded it for 14 days", () => {
    const out = view([seen("old.com", 20)]);
    for (const w of ['data-forms-connection="stale"', "Not seen for a while", "old.com, 20 days ago"]) expect(out).toContain(w);
  });
  it("draws a website as text, and never as a link or as HTML", () => {
    const out = view([{ ...seen(), host: '<img src=x onerror="a()">' }]);
    expect(out).not.toContain("<img");
    expect(out).not.toContain("<a ");
  });
});

describe("the help", () => {
  it("sits behind one line", () => {
    const out = html(createElement(EmbedHelp, { embed, allowed: [] }));
    expect(out).toContain(HELP_QUESTION);
    expect(out).not.toContain("ad blocker");
  });
  it("opens to the reasons, with the line for a web person and the allowed websites", () => {
    const out = html(createElement(EmbedHelp, { embed, allowed: ["https://a.com"], defaultOpen: true }));
    expect(out).toContain(cspLine(embed));
    expect(out).toContain("Copy this line");
    expect(out).toContain("Only https://a.com may show this form.");
  });
});

describe("the Share tab and the list", () => {
  it("puts the mark first in the website card", () => {
    const top = createElement(ConnectedMark, { form: { ...form, seen_on: [seen()] }, embed });
    const out = html(createElement(SharePicker, { formName: form.name, embed, top }));
    expect(out.indexOf("data-forms-connection")).toBeGreaterThan(-1);
    expect(out.indexOf("data-forms-connection")).toBeLessThan(out.indexOf("forms-share-platform"));
  });
  it("never sends what the server saw in a save", () => {
    expect(JSON.stringify(toInput(modelOf({ ...form, seen_on: [seen()] })))).not.toContain("acme.com");
  });
  it("shows the website of a live form, and Not connected yet only for one with no answer", () => {
    const row = { status: "live", seen_host: null, submissions_total: 0 } as const;
    expect(seenText({ ...row, seen_host: "acme.com", submissions_total: 9 })).toBe("acme.com");
    expect(seenText(row)).toBe(NOT_CONNECTED);
    // The answers of a link or of a QR code come with no website.
    expect(seenText({ ...row, submissions_total: 3 })).toBe("");
    for (const status of ["draft", "paused", "closed"] as const) expect(seenText({ ...row, status, seen_host: "acme.com" })).toBe("");
    const out = html(
      createElement(FormsList, {
        forms: [{ id: "a", name: "One", target: "lead", submissions_7d: 0, updated_at: "2026-12-01T00:00:00Z", ...row, seen_host: "acme.com" }],
        targets: TARGETS, loading: false, error: null, onRetry: noop, onNew: noop, onAction: noop,
      }),
    );
    expect(out).toContain("acme.com");
  });
});
