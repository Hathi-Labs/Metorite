import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { createFormsMock, MAPPABLE, OWNERS, PIPELINES } from "../../lib/forms/formsMock";
import type { FormDef, FormsLists } from "../../lib/forms/types";
import { ANY_SITE_WARNING, takeDomains } from "./DomainsInput";
import EmbedTab, { copyText, sourceState, SOURCE_RULE } from "./EmbedTab";
import FormEditor, { LIVE_WORDS } from "./FormEditor";
import FormPreview from "./FormPreview";
import FormsList, { FORMS_EMPTY } from "./FormsList";
import { GATE_LINES } from "./FormsSection";
import FormsSection from "./FormsSection";
import { DEFAULT_VIEW } from "../../lib/urlState";

const lists: FormsLists = { pipelines: PIPELINES, owners: OWNERS, mappable: MAPPABLE };
const forms = async (): Promise<FormDef[]> => createFormsMock({ delayMs: 0 }).list();
const noop = () => {};
const html = (el: React.ReactElement) => renderToStaticMarkup(el);

describe("FormsList", () => {
  it("draws a row for each form with the pill, the target, the count and a menu", async () => {
    const rows = await forms();
    const out = html(
      createElement(FormsList, { forms: rows, lists, loading: false, error: null, onRetry: noop, onNew: noop, onAction: noop }),
    );
    for (const r of rows) expect(out).toContain(r.name);
    expect(out).toContain("Live");
    expect(out).toContain("Draft");
    expect(out).toContain("Closed");
    expect(out).toContain("Deals · Sales pipeline · New enquiry");
    expect(out).toContain("Leads");
    expect(out).toContain("128");
    expect(out).toContain("New form");
    expect(out).toContain('aria-label="More for Website contact form"');
  });
  it("shows the shared empty state with one primary button", () => {
    const out = html(createElement(FormsList, { forms: [], lists, loading: false, error: null, onRetry: noop, onNew: noop, onAction: noop }));
    expect(out).toContain(FORMS_EMPTY);
    expect(out).toContain("Create form");
  });
  it("says a failure, and offers Try again", () => {
    const out = html(createElement(FormsList, { forms: null, lists: null, loading: false, error: "Down.", onRetry: noop, onNew: noop, onAction: noop }));
    expect(out).toContain("Down.");
    expect(out).toContain("Try again");
  });
  it("shows a loading state while the rows are unknown", () => {
    const out = html(createElement(FormsList, { forms: null, lists: null, loading: true, error: null, onRetry: noop, onNew: noop, onAction: noop }));
    expect(out).toContain("Loading forms");
  });
});

describe("FormEditor", () => {
  const props = { lists, tab: "edit" as const, onTab: noop, onSave: vi.fn(), onStatus: vi.fn(), onBack: noop };
  it("draws a new form: every section, the preview and a Save form button", () => {
    const out = html(createElement(FormEditor, { ...props, form: null }));
    for (const w of [
      "New form",
      "Form name",
      "Where do submissions go?",
      "Each submission becomes a Lead.",
      "Fields",
      "Saves to (CRM field)",
      "Owner of new submissions",
      "Where may the form show up?",
      ANY_SITE_WARNING,
      "After the visitor sends it",
      "Show the marketing opt-in box",
      "Daily cap",
      "Save form",
      "Discard",
      "Preview",
      "Save the form to take it live.",
      "Save the form first. Then the Embed tab opens.",
    ]) {
      expect(out).toContain(w);
    }
    expect(out).toContain("Thank you. We will be in touch.");
  });
  it("draws a Deal form with the pipeline, the stage and the sentence", async () => {
    const deal = (await forms()).find((f) => f.target.kind === "deal")!;
    const out = html(createElement(FormEditor, { ...props, form: deal }));
    expect(out).toContain(">Pipeline<");
    expect(out).toContain(">Stage<");
    expect(out).toContain("opens a Deal in Sales pipeline, New enquiry.");
    expect(out).toContain("Options (one on each line)");
    expect(out).toContain("1 to 10");
    expect(out).toContain("No CRM field (keep on the submission only)");
    expect(out).toContain("Draft");
    expect(out).toContain("Live");
    expect(out).toContain("Closed");
  });
  it("labels every control that it draws", async () => {
    const deal = (await forms()).find((f) => f.target.kind === "deal")!;
    const out = html(createElement(FormEditor, { ...props, form: deal }));
    const controls = out.match(/<(input|select|textarea)\b[^>]*>/g) ?? [];
    expect(controls.length).toBeGreaterThan(15);
    for (const tag of controls) {
      const id = /\sid="([^"]+)"/.exec(tag)?.[1];
      const named = /aria-label=/.test(tag) || (id && out.includes(`for="${id}"`));
      expect(named, tag).toBeTruthy();
    }
  });
  it("says Not saved yet for a new form, and never All changes saved", () => {
    const out = html(createElement(FormEditor, { ...props, form: null }));
    expect(out).toContain("Not saved yet");
    expect(out).not.toContain("All changes saved.");
    const save = [...out.matchAll(/<button[^>]*>/g)].map((m) => m[0]).filter((t) => t.includes("cc-button")).find((_, i, all) => i === all.length - 1)!;
    expect(out.slice(out.lastIndexOf("<button")).startsWith(save)).toBe(true);
    expect(save).not.toContain(' disabled=""');
  });
  it("disables the Embed tab of a new form with aria-disabled and a hint", () => {
    const out = html(createElement(FormEditor, { ...props, form: null }));
    expect(out).toMatch(/<button[^>]*role="tab"[^>]*aria-disabled="true"/);
    expect(out).toContain("Save the form first");
  });
  it("uses plain words: Saves to, Type, Dropdown list, Take turns", async () => {
    const deal = (await forms()).find((f) => f.target.kind === "deal")!;
    const out = html(createElement(FormEditor, { ...props, form: deal }));
    expect(out).toContain(">Type<");
    expect(out).toContain("Saves to (CRM field)");
    expect(out).toContain("Take turns");
    expect(out).not.toContain("Round robin");
    expect(out).not.toContain(">Kind<");
    expect(out).not.toContain("Maps to");
    const rr = (await forms()).find((f) => f.owner_rule.kind === "round_robin")!;
    const out2 = html(createElement(FormEditor, { ...props, form: rr }));
    expect(out2).toContain("Each new lead goes to the next member in turn.");
  });
  it("draws the Embed tab for a saved form", async () => {
    const live = (await forms()).find((f) => f.status === "live")!;
    const out = html(createElement(FormEditor, { ...props, form: live, tab: "embed" }));
    expect(out).toContain("Script");
    expect(out).toContain("data-form=");
    expect(out).not.toContain("Save form");
  });
  it("keeps the live words in one place", () => {
    expect(LIVE_WORDS).toBe("Anyone with the link can send you a submission.");
  });
});

describe("FormPreview", () => {
  it("draws each kind, the stars, the unticked box, the notice and Send", async () => {
    const rows = await forms();
    const deal = rows.find((f) => f.target.kind === "deal")!;
    const lead = rows.find((f) => f.status === "live")!;
    const a = html(createElement(FormPreview, { form: { ...deal, show_marketing_box: true } }));
    expect(a).toContain("Demo request");
    expect(a).toContain("Contact name");
    expect(a).toContain("Choose one");
    expect(a).toContain("Send");
    expect(a).toContain("privacy notice");
    expect(a).toContain("marketing opt-in");
    expect(a).toContain('aria-hidden="true"> *');
    const b = html(createElement(FormPreview, { form: { ...lead, show_marketing_box: false } }));
    expect(b).not.toContain("marketing opt-in");
    expect(b).toContain('type="email"');
    expect(b).toContain('type="tel"');
    expect(b).toContain("<" + "textarea");
    expect(b).toContain("Preview the thank-you");
  });
  it("is inert: no action, and the form swallows a submit", async () => {
    const lead = (await forms())[0];
    const out = html(createElement(FormPreview, { form: lead }));
    expect(out).not.toMatch(/<form[^>]*action=/);
    expect(out).toContain("<form");
  });
  it("shows a tick box and a date and a number input", () => {
    const form = {
      name: "X",
      show_marketing_box: false,
      thank_you: { kind: "message" as const, text: "t" },
      fields: [
        { id: "a", label: "Tick", kind: "checkbox" as const, required: false, maps_to: null },
        { id: "b", label: "When", kind: "date" as const, required: true, maps_to: null },
        { id: "c", label: "How many", kind: "number" as const, required: false, maps_to: null },
      ],
    };
    const out = html(createElement(FormPreview, { form }));
    expect(out).toContain('type="checkbox"');
    expect(out).toContain('type="date"');
    expect(out).toContain('type="number"');
  });
});

describe("EmbedTab", () => {
  it("draws the four cards, the code, Copy and the draft line", async () => {
    const draft = (await forms()).find((f) => f.status === "draft")!;
    const out = html(createElement(EmbedTab, { form: draft }));
    for (const w of ["Script", "iframe", "Link", "QR code", "Where will you share it?", "Source tag", "Draft forms do not take submissions."]) {
      expect(out).toContain(w);
    }
    expect(out).toContain(`data-form=&quot;${draft.token}&quot;`);
    expect(out.match(/>Copy</g)?.length).toBe(3);
    expect(out).toContain('aria-live="polite"');
    expect(out).toContain("readOnly");
  });
  it("gives no two elements the same aria-label", async () => {
    const live = (await forms()).find((f) => f.status === "live")!;
    const out = html(createElement(EmbedTab, { form: live }));
    const labels = [...out.matchAll(/aria-label="([^"]+)"/g)].map((m) => m[1]);
    expect(new Set(labels).size).toBe(labels.length);
  });
  it("says a live form takes submissions", async () => {
    const live = (await forms()).find((f) => f.status === "live")!;
    expect(html(createElement(EmbedTab, { form: live }))).toContain("Anyone with the link can send you a submission.");
  });
  it("shows a plain line when a snippet cannot be made", async () => {
    const live = (await forms()).find((f) => f.status === "live")!;
    const out = html(createElement(EmbedTab, { form: { ...live, token: "x" } }));
    expect(out).toContain('role="alert"');
  });
  it("checks the source tag", () => {
    expect(sourceState("")).toEqual({ source: undefined, error: null });
    expect(sourceState(" poster_1 ")).toEqual({ source: "poster_1", error: null });
    expect(sourceState("a b").error).toBe(SOURCE_RULE);
    expect(sourceState("x".repeat(41)).error).toBe(SOURCE_RULE);
  });
  it("copies, and says a failure plainly", async () => {
    const write = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("navigator", { clipboard: { writeText: write } });
    expect(await copyText("abc")).toBeNull();
    expect(write).toHaveBeenCalledWith("abc");
    vi.stubGlobal("navigator", { clipboard: { writeText: vi.fn().mockRejectedValue(new Error("no")) } });
    expect(await copyText("abc")).toBe("Could not copy. Select the text and copy it by hand.");
    vi.unstubAllGlobals();
  });
});

describe("DomainsInput", () => {
  it("adds many at once and cleans each", () => {
    expect(takeDomains([], "HTTPS://A.com/x, b.org").next).toEqual(["a.com", "b.org"]);
  });
  it("stops at a bad entry and says it", () => {
    const out = takeDomains(["a.com"], "b.org, nope!");
    expect(out.error).toContain("nope!");
    expect(out.next).toEqual(["a.com", "b.org"]);
  });
  it("shows a bad entry whole and does not split it at the space", () => {
    const out = takeDomains([], "bad domain!");
    expect(out.error).toContain("bad domain!");
    expect(out.next).toEqual([]);
  });
  it("does not add one twice", () => {
    expect(takeDomains(["a.com"], "a.com").next).toEqual(["a.com"]);
  });
});

describe("FormsSection", () => {
  const sec = (gate: "unknown" | "on" | "mirror" | "off") =>
    html(createElement(FormsSection, { gate, view: { ...DEFAULT_VIEW, tab: "forms" }, onNavigate: noop }));
  it("says why for a Mirror org and for the flag off, and draws no editor", () => {
    expect(sec("mirror")).toContain(GATE_LINES.mirror.message);
    expect(sec("off")).toContain(GATE_LINES.off.message);
    expect(sec("mirror")).not.toContain("Form name");
  });
  it("shows a loading state while the gate is unknown", () => {
    expect(sec("unknown")).toContain("Loading forms");
  });
});

describe("a click on a row of FormsList (P3d)", () => {
  // FormsList has no hook, so calling it returns its element tree. The test walks the tree to the row.
  type Node = { props?: Record<string, unknown> } | string | null | undefined | Node[];
  const find = (node: Node, pred: (p: Record<string, unknown>) => boolean): Record<string, unknown> | null => {
    if (!node || typeof node === "string") return null;
    if (Array.isArray(node)) {
      for (const n of node) {
        const hit = find(n, pred);
        if (hit) return hit;
      }
      return null;
    }
    const p = node.props ?? {};
    if (pred(p)) return p;
    return find(p.children as Node, pred);
  };
  it("opens the form when the click lands on the row, and not on a button or link", async () => {
    const rows = await forms();
    const onAction = vi.fn();
    const tree = FormsList({ forms: rows, lists, loading: false, error: null, onRetry: noop, onNew: noop, onAction }) as unknown as Node;
    const row = find(tree, (p) => p["data-forms-row"] === rows[0].id);
    expect(row).not.toBeNull();
    const onClick = row!.onClick as ((e: { target: unknown }) => void) | undefined;
    expect(typeof onClick).toBe("function");
    onClick!({ target: { closest: () => null } });
    expect(onAction).toHaveBeenCalledWith(rows[0].id, "edit");
    onAction.mockClear();
    onClick!({ target: { closest: () => ({}) } });
    expect(onAction).not.toHaveBeenCalled();
  });
});
