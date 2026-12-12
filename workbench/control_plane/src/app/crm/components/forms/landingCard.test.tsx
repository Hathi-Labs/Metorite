import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { blankPart, startLanding } from "../../lib/forms/landing";
import type { Landing } from "../../lib/forms/types";
import { OWNERS, PIPELINES, seedForms, TARGETS } from "../../lib/forms/__fixtures__/formsStub";
import FormEditor from "./FormEditor";
import LandingCard, { FULL_LINE, glance, LANDING_OFF_LINE } from "./LandingCard";
import PictureFields, { ALT_NAME, ALT_NEEDED, BESIDE, BESIDE_BUTTON, PICTURE_HINT, pictureOn } from "./PictureFields";

const html = (el: React.ReactElement) => renderToStaticMarkup(el);
const noop = () => {};
const card = (landing: Landing | null) => html(createElement(LandingCard, { landing, onChange: noop, onLate: noop, onSay: noop }));

describe("the Page card", () => {
  it("is one quiet line and a button while off", () => {
    const out = card(null);
    expect(out).toContain(LANDING_OFF_LINE);
    expect(out).toContain("Make a landing page");
    expect(out).not.toContain("Add a part");
  });
  it("lists the parts in order with the controls of each", () => {
    const out = card({ parts: [blankPart("points"), { kind: "form" }] } as Landing);
    expect(out.indexOf("Key points")).toBeLessThan(out.indexOf("The form"));
    for (const w of ["Move Key points down", "Edit Key points", "Remove Key points", "Move The form up", "Edit The form", "Add a part"]) expect(out).toContain(w);
    expect(out).not.toContain("Remove The form");
  });
  it("offers only the kinds that fit", () => {
    const out = card(startLanding());
    expect(out).toContain("Questions");
    expect(card({ parts: Array.from({ length: 8 }, (_, i) => (i === 0 ? { kind: "form" } : blankPart("text"))) } as Landing)).toContain(FULL_LINE);
  });
});

describe("the Page card in the editor", () => {
  const props = { lists: { pipelines: PIPELINES, owners: OWNERS, targets: TARGETS }, tab: "edit" as const, onTab: noop, onSave: async () => seedForms()[0], onStatus: async () => seedForms()[0], onReload: async () => seedForms()[0], onRotate: async () => seedForms()[0], onBack: noop };
  it("is absent when the flag is off, and there when it is on", () => {
    const form = seedForms()[0];
    expect(html(createElement(FormEditor, { ...props, form }))).not.toContain("data-forms-landing");
    expect(html(createElement(FormEditor, { ...props, form, landingOn: true }))).toContain("data-forms-landing");
  });
});

describe("the Page card keeps focus and keys (review of LP-2)", () => {
  const src = readFileSync(new URL("./LandingCard.tsx", import.meta.url), "utf-8");
  it("keys a row by a stable id, never by its place", () => {
    expect(src).toContain("<li key={id}");
    expect(src).not.toMatch(/<li key=\{i\}/);
  });
  it("moves the focus with the part, and to Undo after a remove", () => {
    expect(src).toContain('data-move="up"');
    expect(src).toContain('setFocus({ id: ids[i], dir: by === -1 ? "up" : "down" })');
    expect(src.match(/setFocus\("undo"\)/g)?.length).toBe(2);
  });
});

describe("a picture in the Page card (LP-3)", () => {
  const fields = (part: Record<string, unknown>, first = false, file?: string) =>
    html(createElement(PictureFields, { part: { ...blankPart("picture"), ...part }, uid: "u", first, file, onPatch: noop, onMade: noop, onSay: noop, onFirst: noop }));
  const src = readFileSync(new URL("./PictureFields.tsx", import.meta.url), "utf-8");
  it("offers a picture, and shows its words in the row", () => {
    expect(card(startLanding())).toContain("A picture");
    const out = card({ parts: [{ ...blankPart("picture"), id: "x", alt: "The NL-1200" }, { kind: "form" }] } as Landing);
    for (const w of ["The NL-1200", "Move A picture down", "Edit A picture", "Remove A picture"]) expect(out).toContain(w);
  });
  it("takes a file by a button or a drop, and says what it takes", () => {
    const out = fields({});
    for (const w of ["Choose a picture", PICTURE_HINT, ALT_NAME, "data-picture-drop", 'accept="image/png,image/jpeg"']) expect(out).toContain(w);
    expect(fields({ id: "x" })).toContain(pictureOn(null));
    expect(fields({ id: "x" }, false, "printer.jpg")).toContain("printer.jpg is on the page. See it in the preview.");
    expect(fields({ id: "x" }, false, "<b>.jpg")).toContain("&lt;b&gt;.jpg is on the page.");
    expect(fields({}, false, "printer.jpg")).not.toContain("printer.jpg");
    expect(fields({ id: "x" })).toContain("Choose another picture");
    expect(fields({ id: "x" })).toContain(ALT_NEEDED);
    expect(fields({ id: "x", alt: "The printer" })).not.toContain(ALT_NEEDED);
    expect(out).not.toContain(ALT_NEEDED);
    expect(out).toContain('maxLength="160"');
  });
  it("goes beside the headline in one press", () => {
    expect(fields({})).toContain(BESIDE_BUTTON);
    expect(fields({}, true)).toContain(BESIDE);
    expect(fields({}, true)).not.toContain(BESIDE_BUTTON);
  });
  it("checks a file before it is sent, and draws no picture itself", () => {
    expect(src.indexOf("pictureIssue(file)")).toBeLessThan(src.indexOf("getFormsApi().picture("));
    expect(src).not.toMatch(/<img|createObjectURL/);
  });
  it("names the file in the row of a picture, and not in another row", () => {
    const p = { ...blankPart("picture"), id: "x", alt: "The NL-1200" };
    expect(glance(p, "printer.jpg")).toBe("printer.jpg \u00b7 The NL-1200");
    expect(glance({ ...p, alt: "" }, "printer.jpg")).toBe("printer.jpg");
    expect(glance(p, null)).toBe("The NL-1200");
    expect(glance({ ...blankPart("text"), text: "Hello" }, "printer.jpg")).toBe("Hello");
  });
  it("puts a picture that arrives late into its own part, by the id of the row", () => {
    const list = readFileSync(new URL("./LandingCard.tsx", import.meta.url), "utf-8");
    expect(list).toContain("onPatch={(patch) => patchById(id, patch)}");
    expect(list).toContain("nowIds.indexOf(id)");
  });
  it("never drops a picture that arrives after a save, with no word (review of LP-3)", () => {
    const list = readFileSync(new URL("./LandingCard.tsx", import.meta.url), "utf-8");
    const editor = readFileSync(new URL("./FormEditor.tsx", import.meta.url), "utf-8");
    expect(list).toContain("if (!patchById(id, { id: made.id })) onLate(was, made.id);");
    expect(list).toContain("if (!here.current || !now || at < 0) return false;");
    expect(editor).toContain('if (here.current && (now.picture ?? "") === was && now.look === "picture") set({ design: { ...now, picture: id } });');
    expect(editor).toContain("here.current ? placePicture(latest.current.landing, was, id) : null");
    expect(editor).toContain("else sayLate(LATE_PICTURE);");
    // The first save of a new form mounts another editor, so the section says it.
    expect(editor).toContain("(here.current ? setError(words) : onSayGone?.(words))");
    const section = readFileSync(new URL("./FormsSection.tsx", import.meta.url), "utf-8");
    expect(section).toContain('onSayGone={(words) => say(words, "error")}');
    // A refusal that arrives late is said too.
    expect(src).toContain("else onSay(words);");
  });
});
