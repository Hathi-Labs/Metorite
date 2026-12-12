import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { createFormsStub, OWNERS, PIPELINES, seedForms, TARGETS, wordingOf } from "../../lib/forms/__fixtures__/formsStub";
import type { FormDesign, FormEmbed, FormStatus, FormSummary, FormsLists } from "../../lib/forms/types";
import { BOX_NEEDS_EMAIL, BOX_OFF, NO_NOTICE_YET } from "./ConsentWordingView";
import { FORM_ERROR_WORDS } from "../../lib/forms/formsErrors";
import ChipsInput, { ANY_SITE_WARNING, takeOrigins, takeTags } from "./ChipsInput";
import { embedAs } from "../../lib/forms/platforms";
import EmbedTab, { copyText, EmbedCodes, ShowCard, STATUS_LINES } from "./EmbedTab";
import FormEditor, { CLOSED_NOTE, NAME_HIDDEN, NAME_SHOWS, PRIVACY_HINT } from "./FormEditor";
import FormPreview, { LOCAL_PREVIEW_NOTE, LocalFormPreview, PageFrame, PREVIEW_LOADING } from "./FormPreview";
import FormsList, { FORMS_EMPTY } from "./FormsList";
import LookCard, { ALT_LABEL, NO_HEADLINE, NO_LOGO, PICK_PICTURE, PICTURE_OF_LANDING, PICTURE_ON_PAGE } from "./LookCard";
import { LAYOUTS, LOOKS, looksFor } from "../../lib/forms/design";
import FormsSection, { GATE_LINES } from "./FormsSection";
import NewerVersionNotice, { NEWER_WORDS } from "./NewerVersionNotice";
import { DEFAULT_VIEW } from "../../lib/urlState";

const lists: FormsLists = { pipelines: PIPELINES, owners: OWNERS, targets: TARGETS };
const forms = seedForms();
const of = (status: FormStatus) => forms.find((f) => f.status === status)!;
const rows: FormSummary[] = forms.map((f) => ({
  id: f.id, name: f.name, target: f.target, status: f.status, submissions_7d: 9, updated_at: f.updated_at,
}));
const noop = () => {};
const html = (el: React.ReactElement) => renderToStaticMarkup(el);
const listProps = { targets: TARGETS, loading: false, error: null, onRetry: noop, onNew: noop, onAction: noop };

describe("FormsList", () => {
  it("draws a row for each form with the pill, the target, the count and a menu", () => {
    const out = html(createElement(FormsList, { ...listProps, forms: rows }));
    for (const w of [...rows.map((r) => r.name), "Live", "Draft", "Paused", "Closed", "Leads", "Deals", "Last 7 days", "New form"]) {
      expect(out).toContain(w);
    }
    expect(out).toContain('aria-label="More for Website contact form"');
    expect(out).not.toContain("Show more");
    expect(html(createElement(FormsList, { ...listProps, forms: rows, hasMore: true }))).toContain("Show more");
  });
  it("shows the shared empty state with one primary button", () => {
    const out = html(createElement(FormsList, { ...listProps, forms: [] }));
    expect(out).toContain(FORMS_EMPTY);
    expect(out).toContain("Create form");
  });
  it("says a failure, and offers Try again", () => {
    const out = html(createElement(FormsList, { ...listProps, forms: null, error: "Down." }));
    expect(out).toContain("Down.");
    expect(out).toContain("Try again");
  });
  it("shows a loading state while the rows are unknown", () => {
    expect(html(createElement(FormsList, { ...listProps, forms: null, loading: true }))).toContain("Loading forms");
  });
});

describe("FormEditor start side (narrow pane)", () => {
  const side = (startOn?: "settings" | "preview") =>
    html(createElement(FormEditor, { ...editor, form: of("draft"), startOn }));
  const settingsHidden = (out: string) => out.includes('class="@container hidden @4xl:block"');
  const active = (out: string) => /aria-selected="true"[^>]*>[^<]*<\/button>/.exec(out.slice(out.indexOf("Settings</button>") - 400))?.[0] ?? "";
  it("opens on the Settings by default and on the Preview when asked", () => {
    expect(settingsHidden(side())).toBe(false);
    expect(active(side())).toContain(">Settings<");
    expect(settingsHidden(side("preview"))).toBe(true);
    expect(active(side("preview"))).toContain(">Preview<");
  });
});

const editor = { lists, tab: "edit" as const, onTab: noop, onSave: vi.fn(), onStatus: vi.fn(), onReload: vi.fn(), onRotate: vi.fn(), onBack: noop };
/** The words of the status buttons in the header. */
const moves = (out: string) => {
  const header = out.slice(out.indexOf("data-forms-status"), out.indexOf("</header>"));
  return ["Publish", "Resume", "Pause", "Close"].filter((w) => header.includes(`${w}</`));
};

describe("FormEditor", () => {
  it("draws a new form: every section, the local preview and a Save form button", () => {
    const out = html(createElement(FormEditor, { ...editor, form: null }));
    for (const w of [
      "New form",
      "Form name",
      "Where do submissions go?",
      "Each submission becomes a Lead.",
      "Saves to (CRM field)",
      "Owner of new submissions",
      "Where may the form show up?",
      ANY_SITE_WARNING,
      "Source tags",
      "After the visitor sends it",
      "Show the marketing opt-in box",
      "Daily cap",
      "Privacy contact email",
      "Save form",
      "Discard",
      "Save the form to publish it.",
      "Save the form first. Then the Share and Results tabs open.",
      PREVIEW_LOADING,
      "Desktop",
      "Phone",
      "Headline",
      NAME_SHOWS,
      "Not saved yet",
    ]) {
      expect(out).toContain(w);
    }
    expect(out).not.toContain("All changes saved.");
    expect(moves(out)).toEqual([]);
    expect(out).toMatch(/<button[^>]*role="tab"[^>]*aria-disabled="true"/);
  });
  it("changes a status only through the buttons that the status allows", () => {
    const at = (status: FormStatus) => html(createElement(FormEditor, { ...editor, form: of(status) }));
    expect(moves(at("draft"))).toEqual(["Publish"]);
    expect(moves(at("live"))).toEqual(["Pause", "Close"]);
    expect(moves(at("paused"))).toEqual(["Resume", "Close"]);
    expect(moves(at("closed"))).toEqual([]);
    expect(at("closed")).toContain(CLOSED_NOTE);
  });
  it("waits for the page of the server for a saved form too", () => {
    const out = html(createElement(FormEditor, { ...editor, form: of("live") }));
    expect(out).toContain(PREVIEW_LOADING);
    expect(out).not.toContain(LOCAL_PREVIEW_NOTE);
  });
  it("puts the look first, and says the truth about the name", () => {
    const plain = html(createElement(FormEditor, { ...editor, form: of("live") }));
    expect(plain.indexOf('aria-label="Look"')).toBeGreaterThan(0);
    expect(plain.indexOf('aria-label="Look"')).toBeLessThan(plain.indexOf('aria-label="Name"'));
    expect(plain).toContain(NAME_SHOWS);
    const named = html(createElement(FormEditor, { ...editor, form: { ...of("live"), design: { headline: "Get a quote" } } }));
    expect(named).toContain(NAME_HIDDEN);
    expect(named).not.toContain(NAME_SHOWS);
  });
  it("draws a Deal form with the pipeline, the stage and the sentence", () => {
    const out = html(createElement(FormEditor, { ...editor, form: of("draft") }));
    for (const w of [">Pipeline<", ">Stage<", "opens a Deal in Sales pipeline, New enquiry.", "Options (one on each line)", "1 to 10", ">Type<", "Take turns"]) {
      expect(out).toContain(w);
    }
  });
  it("turns Deal off when the server registers no deal target", () => {
    const out = html(createElement(FormEditor, { ...editor, form: null, lists: { ...lists, targets: [TARGETS[0]] } }));
    expect(out).toContain("Deals are not available for forms yet.");
  });
  it("labels every control that it draws", () => {
    const out = html(createElement(FormEditor, { ...editor, form: of("draft") }));
    const controls = out.match(/<(input|select|textarea)\b[^>]*>/g) ?? [];
    expect(controls.length).toBeGreaterThan(10);
    for (const tag of controls) {
      const id = /\sid="([^"]+)"/.exec(tag)?.[1];
      const named = /aria-label=/.test(tag) || (id && out.includes(`for="${id}"`));
      expect(named, tag).toBeTruthy();
    }
  });
});

describe("the privacy contact and the consent wording (task 5201)", () => {
  const draw = (patch: object, extra: object = {}) => {
    const form = { ...of("live"), consent_wording: wordingOf("privacy@example.com"), ...patch };
    return html(createElement(FormEditor, { ...editor, ...extra, form }));
  };
  it("says that publish needs the contact", () => {
    expect(draw({})).toContain(PRIVACY_HINT);
    expect(draw({})).not.toContain(FORM_ERROR_WORDS.privacy_contact_required);
  });
  it("marks the field after a refused publish from the list", () => {
    const out = draw({ privacy_contact: null }, { contactRefused: true });
    expect(out).toContain(FORM_ERROR_WORDS.privacy_contact_required);
    expect(out).toMatch(/type="email"[^>]*aria-invalid="true"/);
  });
  it("shows the version, the note, the notice and the box of the server", () => {
    const out = draw({});
    for (const w of ["Consent wording v1", "Not read by a lawyer", "write to privacy@example.com", "Send me news and offers from"]) {
      expect(out).toContain(w);
    }
  });
  it("respects the marketing box switch and the Email field", () => {
    const off = draw({ show_marketing_box: false });
    expect(off).toContain(BOX_OFF);
    expect(off).not.toContain("Send me news and offers from");
    const noEmail = draw({ fields: of("live").fields.filter((f) => f.type !== "email") });
    expect(noEmail).toContain(BOX_NEEDS_EMAIL);
    expect(noEmail).not.toContain("Send me news and offers from");
  });
  it("says why there is no notice, and shows no wording when the server sends none", () => {
    expect(draw({ privacy_contact: null, consent_wording: wordingOf(null) })).toContain(NO_NOTICE_YET);
    expect(draw({ consent_wording: undefined })).not.toContain("Consent wording");
  });
});

describe("FormPreview", () => {
  it("draws each type, the box, the notice and Send, and never submits, when the page did not load", () => {
    const email = { key: "f9", label: "Email", type: "email" as const, required: true, maps_to: null };
    const a = html(createElement(LocalFormPreview, { form: { ...of("draft"), fields: [...of("draft").fields, email] } }));
    // No Email field, no box (S4 build notes, B5).
    expect(html(createElement(LocalFormPreview, { form: of("draft") }))).not.toContain("marketing opt-in");
    for (const w of ["Demo request", "Contact name", "Choose one", "Send", "privacy notice", "marketing opt-in", LOCAL_PREVIEW_NOTE]) {
      expect(a).toContain(w);
    }
    expect(a).not.toMatch(/<form[^>]*action=/);
    const b = html(createElement(LocalFormPreview, { form: { ...of("live"), show_marketing_box: false } }));
    expect(b).not.toContain("marketing opt-in");
    expect(b).toContain('type="email"');
  });
  it("draws the words of the look in the local drawing", () => {
    const out = html(createElement(LocalFormPreview, { form: { ...of("live"), design: { headline: "Get a quote", button: "Ask us" } } }));
    expect(out).toContain("Get a quote");
    expect(out).toContain("Ask us");
    expect(out).not.toContain("Website contact form");
  });
  it("shows the page in a frame that has no right at all", () => {
    const out = html(createElement(PageFrame, { html: "<script>alert(1)</script>", kind: "phone" }));
    const frame = /<iframe[^>]*>/.exec(out)?.[0] ?? "";
    expect(frame).toContain('sandbox=""');
    expect(frame).not.toContain("allow-");
    expect(frame).toContain('srcDoc="&lt;script&gt;');
    expect(out).toContain("width:360px");
  });
  it("gives the frame of the editor one right, to be read, and never a script (WF-3b)", () => {
    const pick = { picked: null, onPick: noop };
    const out = html(createElement(PageFrame, { html: "<p>x</p>", kind: "phone", pick }));
    expect(/sandbox="([^"]*)"/.exec(out)?.[1]).toBe("allow-same-origin");
    // It takes no pointer, no focus and no key, so no link of the page can be followed.
    expect(/<iframe[^>]*>/.exec(out)?.[0]).toMatch(/ inert=""/);
    expect(html(createElement(PageFrame, { html: "<p>x</p>", kind: "phone" }))).not.toContain("inert");
    // Each frame in the source takes its rights from one name, and no line of the source adds a right.
    const src = readFileSync(new URL("./FormPreview.tsx", import.meta.url), "utf8");
    expect([...src.matchAll(/^\s+sandbox=.*$/gm)].map((m) => m[0].trim())).toEqual(['sandbox={pick ? PICK_SANDBOX : ""}']);
    expect(src).not.toContain("dangerouslySetInnerHTML");
    // WebKit runs no listener on a page with no script, so the app puts none there.
    expect(src).not.toMatch(/(doc|contentDocument!?|contentWindow!?|win)\??\.addEventListener/);
    expect(src).not.toMatch(/allow-(scripts|forms|popups|top|modals|downloads)/);
  });
  it("loads first, with the two widths and the thank-you switch", () => {
    const out = html(createElement(FormPreview, { form: of("live") }));
    for (const w of [PREVIEW_LOADING, "Desktop", "Phone", "Preview the thank-you"]) expect(out).toContain(w);
    expect(out).not.toContain("<iframe");
  });
});

describe("LookCard (WF-1a)", () => {
  const card = (design: FormDesign, onChange: (p: Partial<FormDesign>) => void = noop) =>
    html(createElement(LookCard, { design, formName: "Q4 internal test", onChange }));
  it("has the picture look and the layouts with the kit on, or on a form that has them (WF-3e)", () => {
    const at = (design: FormDesign, over: object = {}) =>
      html(createElement(LookCard, { design, formName: "Form", onChange: noop, ...over }));
    expect(at({})).not.toContain("<span>Picture</span>");
    expect(at({})).not.toContain("One at a time");
    const on = at({}, { kit: true });
    for (const w of ["<span>Picture</span>", "One column", "Two columns", "One at a time", "One line"]) expect(on).toContain(w);
    expect(on).not.toContain("Choose a picture");
    expect(on.match(/role="radio"/g)).toHaveLength(LOOKS.length + LAYOUTS.length);
    // A form that has them keeps them after a flip back, so a member can take them off.
    expect(at({ layout: "steps" })).toContain("with Next and Back.");
    const photo = at({ look: "picture" });
    expect(photo).toContain("<span>Picture</span>");
    expect(photo).toContain(PICK_PICTURE);
    const held = at({ look: "picture", picture: "x" }, { landing: true });
    for (const w of [PICTURE_ON_PAGE, "Remove the picture", ALT_LABEL, PICTURE_OF_LANDING]) expect(held).toContain(w);
    expect(held).not.toContain(PICK_PICTURE);
    expect(held).not.toContain("<img");
  });
  it("has the words, five looks and one that is picked", () => {
    const out = card({ look: "bold", headline: "Get a quote" });
    for (const w of ["Headline", "Line under it", "Button words", "Pick a look", "Main colour", "Corners", "Columns", "Show your logo", "See-through background"]) {
      expect(out).toContain(w);
    }
    for (const l of looksFor({}, false)) expect(out).toContain(`<span>${l.label}</span>`);
    expect(out.match(/role="radio"/g)).toHaveLength(5);
    expect(out.match(/aria-checked="true" /g)).toHaveLength(1);
    expect(out).toContain('value="Get a quote"');
  });
  it("shows the form name as the headline of a form that has none", () => {
    expect(card({})).toContain('placeholder="Q4 internal test"');
    expect(card({})).toContain(NO_HEADLINE);
  });
  it("hides a choice that does nothing for the look", () => {
    expect(card({ look: "quiet" })).not.toContain("Corners");
    expect(card({ look: "night" })).not.toContain("See-through");
  });
  it("says why a logo does not show", () => {
    const at = (design: FormDesign, noLogo: boolean) =>
      html(createElement(LookCard, { design, formName: "Form", onChange: noop, noLogo }));
    expect(at({ logo: true }, true)).toContain(NO_LOGO);
    expect(at({ logo: true }, false)).not.toContain(NO_LOGO);
    expect(at({}, true)).not.toContain(NO_LOGO);
  });
  it("labels each control", () => {
    const out = card({ color: "red" });
    for (const tag of out.match(new RegExp("<" + "input\\b[^>]*>", "g")) ?? []) {
      const id = /\sid="([^"]+)"/.exec(tag)?.[1];
      expect(/aria-label=/.test(tag) || (id && out.includes(`for="${id}"`)), tag).toBeTruthy();
    }
    expect(out).toContain("Use automatic");
  });
  it("paints a swatch only with a colour that is valid", () => {
    expect(card({ color: "red;x" })).not.toContain("background-color");
    expect(card({ color: "#1a7f5a" })).toContain("background-color:#1a7f5a");
  });
});

describe("EmbedTab", () => {
  const tab = (status: FormStatus) => html(createElement(EmbedTab, { form: of(status), dirty: false, onRotate: async () => {} }));
  it("shows no code for a draft or a closed form", () => {
    for (const status of ["draft", "closed"] as const) {
      const out = tab(status);
      expect(out).toContain(STATUS_LINES[status]);
      expect(out).not.toContain("<" + "textarea");
      expect(out).not.toContain("Make new code");
      expect(out).not.toContain("Loading the code");
    }
  });
  it("loads the code of a live and a paused form", () => {
    for (const status of ["live", "paused"] as const) expect(tab(status)).toContain("Loading the code");
  });
  it("draws the server codes, a link and an SVG download for each tag", () => {
    const stub = createFormsStub();
    const embed = JSON.parse(stub.handle("GET", "/api/crm/forms/form-live/embed").body) as FormEmbed;
    const out = html(createElement(EmbedCodes, { formId: "form-live", name: "Website contact form", embed }));
    expect(out).toContain("/f/embed.js");
    expect(out).toContain("data-form=&quot;demo_form_live&quot;");
    for (const label of ["No tag", "website", "poster"]) expect(out).toContain(`Download SVG: ${label}`);
    expect(out).toContain('href="/api/crm/forms/form-live/qr.svg?tag=poster"');
    expect(out).toContain('download="Website-contact-form-poster-qr.svg"');
    const labels = [...out.matchAll(/aria-label="([^"]+)"/g)].map((m) => m[1]);
    expect(new Set(labels).size).toBe(labels.length);
  });
  it("shows the popup and the side tab only when the server gives their code (WF-3e)", () => {
    const stub = createFormsStub();
    const plain = JSON.parse(stub.handle("GET", "/api/crm/forms/form-live/embed").body) as FormEmbed;
    const draw = (embed: FormEmbed, show: "inline" | "popup" | "tab") => html(createElement(ShowCard, { embed, show, onShow: () => {} }));
    const { popup_snippet: popup, tab_snippet: side, ...off } = plain;
    expect(popup && side).toBeTruthy();
    expect(draw(off as FormEmbed, "popup")).toBe("");
    for (const w of ["Inline", "Popup", "Side tab", "where you paste the line"]) expect(draw(plain, "inline")).toContain(w);
    expect(draw(plain, "inline")).not.toContain("<" + "textarea");
    expect(draw(plain, "popup")).toContain("data-show=&quot;popup&quot;");
    expect(draw(plain, "tab")).toContain("data-show=&quot;tab&quot;");
    expect(embedAs(plain, "tab")).toEqual({ ...plain, script_snippet: side });
    expect(embedAs(off as FormEmbed, "tab")).toEqual(off);
    expect(embedAs(plain, "inline")).toBe(plain);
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

describe("ChipsInput", () => {
  it("makes an https origin from a typed host", () => {
    expect(takeOrigins([], "A.com/x, https://b.org").next).toEqual(["https://a.com", "https://b.org"]);
  });
  it("stops at a bad entry and says it", () => {
    const out = takeOrigins([], "b.org, *.c.org");
    expect(out.error).toContain("*.c.org");
    expect(out.next).toEqual(["https://b.org"]);
  });
  it("takes source tags and refuses a space", () => {
    expect(takeTags(["a"], "a, poster_1").next).toEqual(["a", "poster_1"]);
    expect(takeTags([], "a b").error).toContain("a b");
  });
  it("labels its input and names its list", () => {
    const out = html(createElement(ChipsInput, { label: "Tags", listLabel: "Source tags", values: ["x"], onChange: noop, take: takeTags, placeholder: "", hint: "h" }));
    expect(out).toContain('aria-label="Source tags"');
    expect(out).toContain('aria-label="Remove x"');
  });
});

describe("NewerVersionNotice", () => {
  it("says what happened in plain words and offers both ways", () => {
    const out = html(createElement(NewerVersionNotice, { onShow: noop, onKeep: noop }));
    for (const w of [NEWER_WORDS, "Show the new version", "Keep mine", 'role="status"']) expect(out).toContain(w);
  });
  it("is not on a form that has no newer version", () => {
    expect(html(createElement(FormEditor, { ...editor, form: of("draft") }))).not.toContain("data-forms-newer");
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
  it("opens the form when the click lands on the row, and not on a button or link", () => {
    const onAction = vi.fn();
    const tree = FormsList({ ...listProps, forms: rows, onAction }) as unknown as Node;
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

describe("FormEditor steps (WF-3a, task 6089)", () => {
  const draw = (over: object = {}) => html(createElement(FormEditor, { ...editor, form: of("draft"), ...over }));
  const tabs = (out: string) => [...out.matchAll(/role="tab"[^>]*>([^<]*)</g)].map((m) => m[1].trim()).filter((t) => /^(Edit|Design|Answers|Share|Publish|Results)$/.test(t));
  it("keeps the three tabs and the long column with the flag off, even for the key answers", () => {
    for (const tab of ["edit", "answers"] as const) {
      const out = draw({ tab });
      expect(tabs(out)).toEqual(["Edit", "Share", "Results"]);
      for (const w of ["Form name", "Where do submissions go?", "Fields", "Owner of new submissions", "Consent and limits"]) expect(out).toContain(w);
    }
    expect(draw()).not.toContain("Close on a day");
  });
  it("shows the four steps with the flag on", () => {
    expect(tabs(draw({ studio: true }))).toEqual(["Design", "Answers", "Share", "Results"]);
  });
  it("shows the questions before the look on Design", () => {
    const out = draw({ studio: true, tab: "edit" });
    expect(out.indexOf("What the visitor fills in")).toBeGreaterThan(0);
    expect(out.indexOf("What the visitor fills in")).toBeLessThan(out.indexOf("Pick a look"));
  });
  it("shows the link and the code of Share before the websites, the tags and the closing day", () => {
    const out = draw({ studio: true, tab: "embed", form: of("live") });
    expect(out.indexOf("Where may the form show up?")).toBeGreaterThan(out.indexOf("data-forms-embed"));
    expect(out.indexOf("Close on a day")).toBeGreaterThan(out.indexOf("Source tags"));
  });
  it("calls the tab Share, so only the button says Publish, and says one thing on a new form", () => {
    const out = draw({ studio: true, form: null });
    expect(out).toContain("Publish saves the form. Then Share and Results open.");
    expect(out).not.toContain("Save the form first. Then the Publish");
  });
  it("shows one short row for each question on Design, and no settings of a question (WF-3b)", () => {
    const out = draw({ studio: true, tab: "edit" });
    for (const f of of("draft").fields) expect(out).toContain(`data-forms-question="${f.key}"`);
    expect(out).toContain('aria-label="The questions, in order"');
    expect(out).not.toContain("Saves to (CRM field)");
    // With the flag off, each question shows all of its settings, as before.
    const before = draw({ tab: "edit" });
    expect(before).toContain("Saves to (CRM field)");
    expect(before).toContain("Add field");
    expect(before).not.toContain("data-forms-question");
  });
  it("puts the link before Send a test on Share, and only with the flag on", () => {
    const out = draw({ studio: true, tab: "embed", form: of("live") });
    expect(out).toContain("Your link");
    expect(out.indexOf("Your link")).toBeLessThan(out.indexOf("Send a test"));
    expect(draw({ tab: "embed", form: of("live") })).not.toContain("Your link");
    expect(draw({ studio: true, tab: "embed", form: of("draft") })).not.toContain("Your link");
  });
  it("puts the look, the name and the fields on Design, and only them", () => {
    const out = draw({ studio: true, tab: "edit" });
    for (const w of ["Form name", "Questions", "Add question"]) expect(out).toContain(w);
    for (const w of ["Where do submissions go?", "Owner of new submissions", "After the visitor sends it", "Consent and limits", "Source tags"]) expect(out).not.toContain(w);
  });
  it("puts where the answers go, the owner, the end, the mail and the limits on Answers", () => {
    const out = draw({ studio: true, tab: "answers" });
    for (const w of ["Where do submissions go?", "Owner of new submissions", "After the visitor sends it", "Consent and limits", "Privacy contact email"]) expect(out).toContain(w);
    for (const w of ["Form name", "Source tags"]) expect(out).not.toContain(w);
  });
  it("puts the websites, the tags, the closing day and Share on Publish", () => {
    const out = draw({ studio: true, tab: "embed", form: of("live") });
    for (const w of ["Where may the form show up?", "Source tags", "Close on a day", "Last day"]) expect(out).toContain(w);
    expect(out).not.toContain("Consent and limits");
  });
  it("has one Publish button that works while the form has edits, and a new form has it too", () => {
    const status = (out: string) => out.slice(out.indexOf("data-forms-status"), out.indexOf("</header>"));
    expect(status(draw({ studio: true, form: null }))).toContain("Publish</");
    expect(status(draw({ studio: true }))).toContain("Publish</");
    expect(status(draw({ studio: true, form: of("live") }))).not.toContain("Publish</");
    expect(status(draw({ form: null }))).not.toContain("Publish</");
  });
  it("gives a new form the address of the member, so the publish needs no more typing", () => {
    const out = draw({ studio: true, form: null, tab: "answers", memberEmail: "asha@example.com" });
    expect(out).toMatch(/type="email"[^>]*value="asha@example.com"/);
    expect(draw({ form: null, tab: "answers", memberEmail: "asha@example.com" })).not.toContain('value="asha@example.com"');
  });
  it("opens a refused publish at the privacy field, on the Answers step", () => {
    const out = draw({ studio: true, tab: "answers", form: { ...of("draft"), privacy_contact: null }, contactRefused: true });
    expect(out).toContain(FORM_ERROR_WORDS.privacy_contact_required);
    expect(out).toMatch(/type="email"[^>]*aria-invalid="true"/);
  });
  it("opens only Design for a new form, even if the address says Publish", () => {
    expect(tabs(draw({ studio: true, form: null, tab: "embed" }))).toEqual(["Design", "Answers", "Share", "Results"]);
    expect(draw({ studio: true, form: null, tab: "embed" })).toContain("Form name");
  });
});

describe("FormEditor steps: the source holds the one save, then ask (WF-3a)", () => {
  const src = readFileSync(new URL("./FormEditor.tsx", import.meta.url), "utf8").replace(/\s+/g, " ");
  it("never pulls a member back who pressed Back while a publish ran (review of PR 4393)", () => {
    expect(src).toContain("if (live && studio && here.current) {");
    expect(src).toContain("if (codeOfError(e) !== PRIVACY_CODE || !here.current) return;");
  });
  it("draws as before on Results with the flag off", () => {
    expect(src).toContain('{studio && step === "results" && error ?');
  });
  it("saves first and then shows the question of the publish, with the version that it saved", () => {
    expect(src).toContain("const out = await save(false, base);");
    expect(src).toContain("if (publishAsks(ready, liveAcked())) setAsking({ publish: ready });");
    expect(src).toContain("onTab(stepToShow(found, step));");
  });
});
