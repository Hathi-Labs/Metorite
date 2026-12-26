// WS-17 SG-3b, fix round 1: the steps of the signature window. Each test names
// a loss that the first build had.
import { readFileSync } from "node:fs";

import { describe, expect, it } from "vitest";

import type { SignatureFields, SignatureSettings } from "./signatureForm";
import {
  changeFields, draftOf, dropChanges, editDraft, editorLine, goBack, goTo, hasOpenChanges,
  htmlHalfSaved, htmlSaved, keepRow, openDrawing, openOwnText, openWindow, pickLayout,
  replacesOwnText, savedBody, touchDraft, viewOf, withOwnText,
} from "./signatureWindow";

const NO_ROW: SignatureSettings = {
  account_id: "acc-1", mode: "custom", layout: null, fields: {}, reply_mode: "full",
};
const SAVED: SignatureSettings = {
  account_id: "acc-1", mode: "template", layout: "classic",
  fields: { name: "Ravi Kumar", title: "Head of Sales" }, reply_mode: "short",
};
const START: SignatureFields = { name: "Ravi Kumar", title: "Head of Sales" };
const LOGO = { url: "https://api.example.com/a.png", width: 300, height: 120 };
const type = (w: ReturnType<typeof openWindow>, html: string) => editDraft(touchDraft(w), html);

describe("a change of the form builds on the state of now (P1-1)", () => {
  it("keeps the text that the member typed during an upload", () => {
    let w = pickLayout(openWindow(NO_ROW, { signature: "" }), "classic");
    w = changeFields(w, START, { title: "Director" });
    w = changeFields(w, START, { logo: LOGO }); // the upload ends
    expect(w.edited).toEqual({ name: "Ravi Kumar", title: "Director", logo: LOGO });
  });
  it("keeps the text and the new layout when the layout changed during the upload", () => {
    let w = pickLayout(openWindow(NO_ROW, { signature: "" }), "classic");
    w = changeFields(w, START, { title: "Director" });
    w = changeFields(pickLayout(goTo(w, "gallery"), "stacked"), START, { logo: LOGO });
    expect([w.layout, w.edited?.title, viewOf(w)]).toEqual(["stacked", "Director", "form"]);
  });
});

describe("the saved view tells the truth (P1-2)", () => {
  const left = goBack(changeFields(goTo(openWindow(SAVED, { signature: "" }), "form"), START, { title: "Director" }));

  it("knows that the form holds changes that are not saved", () => {
    expect(viewOf(left)).toBe("saved");
    expect(hasOpenChanges(left)).toBe(true);
    expect(hasOpenChanges(openWindow(SAVED, { signature: "" }))).toBe(false);
    // Typed and typed back: nothing is open.
    expect(hasOpenChanges(changeFields(left, START, { title: " Head of Sales " }))).toBe(false);
    expect(hasOpenChanges(goBack(pickLayout(openWindow(SAVED, { signature: "" }), "photo")))).toBe(true);
  });
  it("saves the reply choice on the stored fields and the stored layout", () => {
    const body = savedBody({ ...left, layout: "photo", reply: "full" });
    expect(body).toEqual({ ...SAVED, reply_mode: "full" });
  });
  it("keeps the changes after that save, for the next Edit", () => {
    const w = keepRow({ ...left, reply: "full" }, { ...SAVED, reply_mode: "full" });
    expect([w.row.reply_mode, w.edited?.title, hasOpenChanges(w)]).toEqual(["full", "Director", true]);
  });
  it("drops the changes only when the member asks", () => {
    const w = dropChanges({ ...left, layout: "photo", reply: "none" });
    expect([w.edited, w.layout, w.reply, hasOpenChanges(w)]).toEqual([null, "classic", "short", false]);
  });
});

describe("the own text and the drawing are two drafts (P2-1)", () => {
  const own = type(openWindow(NO_ROW, { signature: "<p>Ravi</p>" }), "<p>Ravi, my edit</p>");

  it("brings the free edit back after Edit as HTML", () => {
    const form = pickLayout(goTo(own, "gallery"), "minimal");
    const html = type(openDrawing(form, "a", "<table>drawn</table>").next, "<table>edited</table>");
    expect(draftOf(html).html).toBe("<table>edited</table>");
    const back = goBack(goBack(goBack(html)));
    expect(viewOf(back)).toBe("html");
    // Back to the first view: the editor shows the own text again.
    // So Save sends the own text, and never the drawing over it.
    expect(draftOf(back).html).toBe("<p>Ravi, my edit</p>");
  });
  it("gives the own text to Write my own, also after a drawing", () => {
    const written = type(openOwnText(openWindow(NO_ROW, { signature: "" })), "<p>Mine</p>");
    const drawn = goBack(openDrawing(goBack(written), "a", "<table></table>").next);
    expect(draftOf(openOwnText(drawn)).html).toBe("<p>Mine</p>");
  });
  it("keeps an edit of the same drawing, and says when a changed detail replaces it", () => {
    const edited = goBack(type(openDrawing(own, "a", "<i>1</i>").next, "<i>edit</i>"));
    const same = openDrawing(edited, "a", "<i>1</i>");
    expect([draftOf(same.next).html, same.again]).toEqual(["<i>edit</i>", false]);
    const other = openDrawing(edited, "b", "<i>2</i>");
    expect([draftOf(other.next).html, other.again]).toEqual(["<i>2</i>", true]);
  });
  it("takes a change of the editor only after the member acts in it", () => {
    const w = openWindow(NO_ROW, { signature: "<p>Ravi</p>" });
    expect(draftOf(editDraft(w, "<p>rewritten</p>")).html).toBe("<p>Ravi</p>");
    expect(draftOf(type(w, "<p>typed</p>")).html).toBe("<p>typed</p>");
  });
  it("puts the own text in the drawing when the member asks, with its edit", () => {
    const w = openDrawing(own, "a", "<table></table>").next;
    expect(replacesOwnText(w)).toBe(true);
    expect([draftOf(withOwnText(w)).html, replacesOwnText(withOwnText(w))]).toEqual(["<p>Ravi, my edit</p>", false]);
  });
  it("goes to the own text after a save, with no layout view to go back to", () => {
    const w = htmlSaved(openDrawing(openWindow(SAVED, { signature: "" }), "a", "<i>1</i>").next, "<i>1</i>",
      { ...SAVED, mode: "custom" });
    expect([w.views, w.row.mode, draftOf(w).html, w.editing]).toEqual([["html"], "custom", "<i>1</i>", "own"]);
  });
  it("keeps the way back when only the HTML went in", () => {
    const w = htmlHalfSaved(openDrawing(openWindow(SAVED, { signature: "" }), "a", "<i>1</i>").next, "<i>clean</i>");
    expect([w.views, w.row.mode, draftOf(w).html]).toEqual([["saved", "html"], "template", "<i>clean</i>"]);
  });
});

describe("the line above the editor follows the stored mode (P2-2)", () => {
  const drawing = (row: SignatureSettings, signature: string) =>
    openDrawing(openWindow(row, { signature }), "a", "<i>1</i>").next;
  it("names the signature that the mail carries now", () => {
    expect(editorLine(drawing(SAVED, ""), "")).toBe(
      "Your mail keeps the layout until you save here. An edit can change its spacing and colours.");
    expect(editorLine(drawing(SAVED, "<p>Old</p>"), "<p>Old</p>")).toBe(
      "Your mail keeps the layout until you save here. Save replaces the earlier signature that you wrote.");
    expect(editorLine(drawing(NO_ROW, "<p>Ravi</p>"), "<p>Ravi</p>")).toMatch(/^Your mail keeps your own signature until/);
    expect(editorLine(drawing(NO_ROW, ""), "")).toMatch(/^Your mail has no signature until/);
  });
  it("names no layout after a save that set custom", () => {
    const w = htmlSaved(drawing(SAVED, ""), "<i>1</i>", { ...SAVED, mode: "custom" });
    expect(editorLine(w, "<i>1</i>")).not.toMatch(/keeps the layout/);
  });
});

describe("the window is wired to the steps", () => {
  const read = (path: string) => readFileSync(new URL(path, import.meta.url), "utf8");
  const setup = read("../components/SignatureSetup.tsx");
  const form = read("../components/SignatureForm.tsx");
  const tab = read("../components/automation/ai-settings/SettingsTab.tsx");

  it("changes a field on the state of now, and holds the uploads above the form", () => {
    expect(setup).toContain("setW((now) => changeFields(now, startNow.current, patch));");
    expect(setup).toContain("const uploads = usePictureUploads(accountId, change);");
    expect(setup).toContain("saveButton(saveLayout, uploads.busy)");
  });
  it("draws the store in the saved view, and saves the store there", () => {
    expect(setup).toContain('useSignaturePreview(view === "saved" ? row.layout : null, row.fields)');
    expect(setup).toContain("<PreviewPanel drawn={savedDrawn} />");
    expect(setup).toContain("saveButton(saveReply, reply === row.reply_mode)");
  });
  it("asks for the name before a save and before Edit as HTML (V2)", () => {
    expect(setup).toMatch(/const saveLayout = async \(\) => \{\s*if \(!layout \|\| busy\) return;\s*if \(needsName\(\)\) return;/);
    expect(setup).toContain('if (view === "form" && needsName()) return;');
  });
  it("tells a screen reader which layout is chosen (P3-c)", () => {
    expect(form).toContain("aria-current={picked || undefined}");
  });
  it("forgets the old forms before the refresh, and merges the signature only", () => {
    expect(tab).toMatch(/dropSignatureForms\(accountId\);\s*void getAssistantSettings/);
    expect(tab).toContain("withSignatureOf(now, next)");
  });
});
