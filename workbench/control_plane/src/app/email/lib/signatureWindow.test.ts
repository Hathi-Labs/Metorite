// WS-17 SG-3b, fix round 1: the steps of the signature window. Each test names
// a loss that the first build had.
import { readFileSync } from "node:fs";

import { describe, expect, it } from "vitest";

import { hiddenUploads } from "../components/SignatureForm";
import type { SignatureFields, SignatureSettings } from "./signatureForm";
import {
  changeFields, draftOf, dropChanges, editDraft, editorLine, goBack, goTo, hasOpenChanges,
  htmlHalfSaved, htmlSaved, htmlSource, keepRow, openDrawing, openOwnText, openWindow, pickLayout,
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
/** "Edit as HTML" on the view of now. `title` names the drawing. */
const draw = (w: ReturnType<typeof openWindow>, title: string, html: string) =>
  openDrawing(w, viewOf(w), { layout: "classic", fields: { title } }, html);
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
    const html = type(draw(form, "a", "<table>drawn</table>"), "<table>edited</table>");
    expect(draftOf(html).html).toBe("<table>edited</table>");
    const back = goBack(goBack(goBack(html)));
    expect(viewOf(back)).toBe("html");
    // Back to the first view: the editor shows the own text again.
    // So Save sends the own text, and never the drawing over it.
    expect(draftOf(back).html).toBe("<p>Ravi, my edit</p>");
  });
  it("gives the own text to Write my own, also after a drawing", () => {
    const written = type(openOwnText(openWindow(NO_ROW, { signature: "" })), "<p>Mine</p>");
    const drawn = goBack(draw(goBack(written), "a", "<table></table>"));
    expect(draftOf(openOwnText(drawn)).html).toBe("<p>Mine</p>");
  });
  it("keeps an edit of the same drawing, and says when a changed detail replaces it", () => {
    const edited = goBack(type(draw(own, "a", "<i>1</i>"), "<i>edit</i>"));
    const same = draw(edited, "a", "<i>1</i>");
    expect([draftOf(same).html, same.redrawn]).toEqual(["<i>edit</i>", false]);
    const other = draw(edited, "b", "<i>2</i>");
    expect([draftOf(other).html, other.redrawn]).toEqual(["<i>2</i>", true]);
    expect(goBack(other).redrawn).toBe(false);
  });
  it("takes a change of the editor only after the member acts in it", () => {
    const w = openWindow(NO_ROW, { signature: "<p>Ravi</p>" });
    expect(draftOf(editDraft(w, "<p>rewritten</p>")).html).toBe("<p>Ravi</p>");
    expect(draftOf(type(w, "<p>typed</p>")).html).toBe("<p>typed</p>");
  });
  it("puts the own text in the drawing when the member asks, with its edit", () => {
    const w = draw(own, "a", "<table></table>");
    expect(replacesOwnText(w)).toBe(true);
    expect([draftOf(withOwnText(w)).html, replacesOwnText(withOwnText(w))]).toEqual(["<p>Ravi, my edit</p>", false]);
  });
  it("does not open over a view that the member moved to (round 2)", () => {
    const saved = openWindow(SAVED, { signature: "" });
    const moved = changeFields(goTo(saved, "form"), START, { title: "Director" });
    expect(openDrawing(moved, "saved", { layout: "classic", fields: START }, "<i>1</i>")).toBe(moved);
  });
  it("stores the fields of the drawing, and not the open changes (round 2, P3-B)", () => {
    const left = goBack(changeFields(goTo(openWindow(SAVED, { signature: "<p>Old</p>" }), "form"), START, { title: "Director" }));
    const w = openDrawing(left, "saved", { layout: "classic", fields: START }, "<i>1</i>");
    const form = { layout: left.layout, fields: left.edited! };
    const stored = { layout: "classic", fields: START };
    expect(htmlSource(w, form)).toEqual(stored);
    expect(htmlSource(type(w, "<i>2</i>"), form)).toEqual(stored);
    expect(htmlSource(withOwnText(w), form)).toEqual(stored);
    expect(htmlSource(htmlHalfSaved(w, "<i>1</i>"), form)).toEqual(stored);
    expect(htmlSource(openOwnText(left), form)).toEqual(form);
  });
  it("says that an edit is gone only when the text changed (round 2, P3-C)", () => {
    const first = draw(own, "a", "<i>1</i>");
    const again = (w: typeof own) => draw(goBack(w), "b", "<i>2</i>").redrawn;
    expect(again(touchDraft(first))).toBe(false); // a click
    // The editor wrote its own form of the HTML at the load, then a click, a
    // letter, and an undo.
    const undone = type(type(editDraft(first, "<i>1 </i>"), "<i>1x</i>"), "<i>1 </i>");
    expect(again(undone)).toBe(false);
    expect(again(type(first, "<i>1x</i>"))).toBe(true);
  });
  it("goes to the own text after a save, with no layout view to go back to", () => {
    const w = htmlSaved(draw(openWindow(SAVED, { signature: "" }), "a", "<i>1</i>"), "<i>1</i>",
      { ...SAVED, mode: "custom" });
    expect([w.views, w.row.mode, draftOf(w).html, w.editing]).toEqual([["html"], "custom", "<i>1</i>", "own"]);
  });
  it("keeps the way back when only the HTML went in", () => {
    const w = htmlHalfSaved(draw(openWindow(SAVED, { signature: "" }), "a", "<i>1</i>"), "<i>clean</i>");
    expect([w.views, w.row.mode, draftOf(w).html]).toEqual([["saved", "html"], "template", "<i>clean</i>"]);
    // The store holds that text, so it is the own text now (P3-H).
    expect([w.own.html, draftOf(openOwnText(goBack(w))).html]).toEqual(["<i>clean</i>", "<i>clean</i>"]);
  });
});

// Round 3: each state of the text, against each way back to the editor. A text
// that the member typed comes back, or the window says why it is gone.
describe("each state of the HTML text against each way back in", () => {
  const LAYOUT = { layout: "classic", fields: { title: "a" } } as const;
  const WAYS = {
    "same details": LAYOUT,
    "changed details": { layout: "classic", fields: { title: "b" } },
    "changed layout": { layout: "stacked", fields: { title: "a" } },
  } as const;
  const enter = (w: ReturnType<typeof openWindow>, to: (typeof WAYS)[keyof typeof WAYS]) =>
    openDrawing(w, viewOf(w), to, `<i>${to.layout} ${to.fields.title}</i>`);
  const drawing = enter(openWindow(SAVED, { signature: "<p>Mine</p>" }), LAYOUT);
  // The editor reports its own form of the HTML at the load, and then a click.
  const click = (w: typeof drawing) => touchDraft(editDraft(w, `${draftOf(w).html} `));
  const STATES = {
    "drawing untouched": drawing,
    "drawing clicked": click(drawing),
    "drawing typed": type(click(drawing), "<i>typed</i>"),
    "own text untouched": withOwnText(drawing),
    "own text clicked": click(withOwnText(drawing)),
    "own text typed": type(click(withOwnText(drawing)), "<p>typed</p>"),
  } as const;
  const TYPED: Record<string, string> = { "drawing typed": "<i>typed</i>", "own text typed": "<p>typed</p>" };

  for (const [state, w] of Object.entries(STATES)) {
    for (const [way, to] of Object.entries(WAYS)) {
      const drawn = `<i>${to.layout} ${to.fields.title}</i>`;
      const typed = TYPED[state];
      it(`${state}, ${way}`, () => {
        const next = enter(goBack(w), to);
        const kept = !!typed && way === "same details";
        expect(draftOf(next).html).toBe(kept ? typed : drawn);
        expect(next.redrawn).toBe(!!typed && !kept);
        expect(htmlSource(next, { layout: null, fields: {} })).toEqual(to);
        expect(next.own.html).toBe("<p>Mine</p>");
      });
      // The store holds the text of the editor. So it is the own text, no way
      // back loses it, and the notice has nothing to say.
      it(`${state}, a half save, ${way}`, () => {
        const saved = draftOf(w).html;
        const next = enter(goBack(htmlHalfSaved(w, saved)), to);
        expect([draftOf(next).html, next.redrawn, next.own.html]).toEqual([drawn, false, saved]);
        expect(draftOf(withOwnText(next)).html).toBe(saved);
      });
      it(`${state}, a half save, more words, ${way}`, () => {
        const more = type(htmlHalfSaved(w, draftOf(w).html), "<p>more</p>");
        const next = enter(goBack(more), to);
        const same = way === "same details";
        expect([draftOf(next).html, next.redrawn]).toEqual([same ? "<p>more</p>" : drawn, !same]);
      });
    }
  }
});

describe("the line above the editor follows the stored mode (P2-2)", () => {
  const drawing = (row: SignatureSettings, signature: string) =>
    draw(openWindow(row, { signature }), "a", "<i>1</i>");
  it("names the signature that the mail carries now", () => {
    expect(editorLine(drawing(SAVED, ""), "")).toBe(
      "Your mail keeps the layout until you save here. An edit can change its spacing and colours.");
    expect(editorLine(drawing(SAVED, "<p>Old</p>"), "<p>Old</p>")).toBe(
      "Your mail keeps the layout until you save here. Save replaces the earlier signature that you wrote.");
    expect(editorLine(drawing(NO_ROW, "<p>Ravi</p>"), "<p>Ravi</p>")).toMatch(/^Your mail keeps your own signature until/);
    expect(editorLine(drawing(NO_ROW, ""), "")).toMatch(/^Your mail has no signature until/);
  });
  it("speaks of an earlier signature only when one is stored (round 2, P3-D)", () => {
    const written = goBack(type(openOwnText(openWindow(NO_ROW, { signature: "" })), "<p>Mine</p>"));
    const w = draw(written, "a", "<i>1</i>");
    expect(editorLine(w, "")).toBe(
      "Your mail has no signature until you save here. An edit can change its spacing and colours.");
    expect(replacesOwnText(w)).toBe(true); // the button still brings the text back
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
    expect(setup).toContain("<SaveButton save={saveLayout} busy={busy} disabled={uploads.busy} />");
  });
  it("draws the store in the saved view, and saves the store there", () => {
    expect(setup).toContain('useSignaturePreview(view === "saved" ? row.layout : null, row.fields)');
    expect(setup).toContain("<PreviewPanel drawn={savedDrawn} />");
    expect(setup).toContain("<SaveButton save={saveReply} busy={busy} disabled={uploads.busy || reply === row.reply_mode} />");
  });
  it("asks for the name before a save and before Edit as HTML (V2)", () => {
    expect(setup).toMatch(/const saveLayout = async \(\) => \{\s*if \(!layout \|\| busy \|\| uploads\.busy\) return;\s*if \(needsName\(\)\) return;/);
    expect(setup).toContain('if (view === "form" && needsName()) return;');
  });
  it("tells a screen reader which layout is chosen (P3-c)", () => {
    expect(form).toContain("aria-current={picked || undefined}");
  });
  it("marks the HTML save before the second save, and merges the signature only", () => {
    expect(tab).toMatch(/refreshSignatureForms\(accountId, \(next\) =>\s*setSettings\(\(now\) => \(now \? withSignatureOf\(now, next\)/);
    expect(tab).toMatch(/if \(result\.ok\) dropSignatureForms\(accountId\);/);
    expect(tab).toContain("onSaveHtml={persistFormHtml}");
  });
});

// Round 2: a wait is a hole. The member acts during it, and code after it that
// holds the state of the click writes over that. These rules see each such line.
describe("no code after a wait uses the state of the click", () => {
  const setup = readFileSync(new URL("../components/SignatureSetup.tsx", import.meta.url), "utf8");
  const body = setup.slice(setup.indexOf("function Setup("));

  it("writes the window only as a step from the state of now", () => {
    const writes = [...body.matchAll(/\bsetW\(([^\n]*)/g)].map((m) => m[1]);
    expect(writes.length).toBeGreaterThan(10);
    const steps = /^(\(now\) =>|(goBack|openOwnText|dropChanges|withOwnText|touchDraft)\))/;
    expect(writes.filter((w) => !steps.test(w))).toEqual([]);
  });

  it("reads no value of the click after an await", () => {
    const calls = [...body.matchAll(/\n  const (\w+) = async \(\) => \{\n([\s\S]*?)\n  \};/g)];
    expect(calls.map((c) => c[1])).toEqual(["saveReply", "saveLayout", "editAsHtml", "saveHtml"]);
    for (const [, name, code] of calls) {
      const after = code.split(/await [\s\S]*?\);\n/).slice(1).join("\n");
      expect(after, name).not.toBe("");
      const words = after.replace(/"[^"]*"|\/\/[^\n]*/g, "").replace(/\??\.\w+/g, "");
      expect(words.match(/\b(w|row|views|view|layout|fields|reply|draft|openChanges|start|onClose)\b/g), name).toBeNull();
    }
  });

  it("closes after the reply save only when no change is open (P3-G)", () => {
    expect(body).toMatch(/onChanged\(\);\n\s*if \(!hasOpenChanges\(latest\.current\)\) return close\(\);\n\s*setW\(\(now\) => keepRow\(now, saved\)\);/);
    expect(body).toMatch(/customBody\(row, \{ \.\.\.htmlSource\(w,/);
  });

  it("takes no act of the member during a wait", () => {
    expect(body).toContain("inert={busy}");
    for (const label of ["Edit", "Change layout", "Back", "Edit as HTML"]) {
      const button = new RegExp(`<Button(?:(?!<Button)[\\s\\S])*?>\\s*${label}\\s*</Button>`, "g");
      const found = body.match(button) ?? [];
      expect(found.length, label).toBeGreaterThan(0);
      for (const b of found) expect(b, label).toMatch(/disabled=\{busy/);
    }
  });

  it("holds each save for an upload, and says why", () => {
    for (const save of ["saveLayout", "saveReply", "saveHtml"]) {
      expect(body).toMatch(new RegExp(`<SaveButton save=\\{${save}\\} busy=\\{busy\\} disabled=\\{uploads\\.busy`));
    }
    expect(body).toContain("Your picture is still uploading.");
    const of = (busy: string) => ({ of: (k: string) => ({ busy: k === busy, error: null }) });
    expect(hiddenUploads(of("logo"), "classic").busy).toBe(false);
    expect(hiddenUploads(of("logo"), "minimal").busy).toBe(true);
    expect(hiddenUploads(of("logo"), "photo").busy).toBe(true);
    expect(hiddenUploads(of("logo"), null).busy).toBe(true);
    expect(hiddenUploads(of(""), null).busy).toBe(false);
  });

  it("shows the error of an upload whose row is not on screen (round 3)", () => {
    const failed = { of: (k: string) => ({ busy: false, error: k === "logo" ? "Too large." : null }) };
    expect(hiddenUploads(failed, "classic").errors).toEqual([]);
    const logo = [{ kind: "logo", words: "Your logo did not upload. Too large." }];
    expect(hiddenUploads(failed, "minimal").errors).toEqual(logo);
    expect(hiddenUploads(failed, null).errors).toEqual(logo);
    expect(body).toContain("hidden.errors.map(");
  });
});
