/**
 * STU-ONE-4 fence: each form and its code switch give the same file text, and the same saved draft.
 *
 * A visual edit calls the function of `draftEdit.ts` or `frameEdit.ts` that the form calls. A code
 * edit changes the JSON text of the part, as a member types it, and goes through `partCode`. Both go
 * through the one reducer (`draftEditor.ts`) and the one save (`commitSave`). The PUT bodies match.
 *
 * Mutation 1: make `replaceItem` append the item, not replace it. "a code edit of an object" turns red.
 * Mutation 2: let `partCode` accept a new name. "holds a code edit that changes the name" turns red.
 * Mutation 3: send a text that does not parse to the draft. "holds a text that does not parse" turns red.
 * Mutation 4: let `tabForm` read a file tab. "opens a TSX file in code only" turns red.
 * Mutation 5: draw a copy of a form in `FileFormTab.tsx`, not DataTab, ViewsTab or PagesTab. "reuses the three forms" turns red.
 * Mutation 6: add a second save or a fetch to the form tab. "writes only through the one save" turns red.
 * Fix round 1 (review of ac036e5061):
 * Mutation 7: drop the fault check at the top of `commitSave`. "holds a code edit that changes the name" turns red.
 * Mutation 8: keep the held text in the tab state again. "takes the held text from the editor" turns red.
 * Mutation 9: drop `only` from the page form. "the form of one page shows that page alone" turns red.
 * Mutation 10: make `editTextOf` give `state.code` for a held part. "copies the whole working manifest" turns red.
 */
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { stableJson } from "@/lib/studio/dataDoor";
import { removeObject, updateField, updateView } from "@/lib/studio/draftEdit";
import { CLEAN, commitSave, editLocked, editTextOf, heldPart, isDirty, reduce, shownManifest, type EditState } from "@/lib/studio/draftEditor";
import { partCode, partItem, partKey, partKeys, partText, type FormPart } from "@/lib/studio/fileForms";
import { renamePage } from "@/lib/studio/frameEdit";
import {
  APP_TAB, closeTab, dropFiles, fileTabId, formSide, formTabId, initialTabs, keepForms, openFile, openForm, setFormSide, tabForm, tabList,
} from "@/lib/studio/oneIdeLayout";
import type { PackageDraft } from "@/lib/studio/packageDraft";

import FileFormTab from "./components/FileFormTab";

type M = Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any

const m0: M = {
  studio: 1, id: "train", name: "Metorite Train", purpose: "Trains and stations",
  objects: [
    { name: "station", label: "Stations", fields: [{ key: "code", type: "text", label: "Station code" }, { key: "name", type: "text", label: "Name" }] },
    { name: "train", label: "Trains", fields: [{ key: "number", type: "text", label: "Number" }] },
  ],
  views: [
    { id: "stations", block: "table", object: "station", title: "All stations", fields: ["code", "name"] },
    { id: "trains", block: "table", object: "train", title: "All trains", fields: ["number"] },
  ],
  pages: [{ id: "home", title: "Home", cells: [{ view: "stations" }] }],
};

const H1 = "h1";
const draft = (manifest: unknown = m0): PackageDraft => ({ id: "p1", name: "Metorite Train", manifest, liveVersion: null, manifestHash: H1, objects: [] });

/** The PUT body of one save of the state, and the URL. */
async function saved(s: EditState): Promise<{ url: string; body: unknown }> {
  const fetchImpl = vi.fn(async () => new Response(JSON.stringify({ package: { manifest_hash: "h2" }, record_actions: { added: [], skipped: [] } }), { status: 200 }));
  const r = await commitSave("p1", s, draft(), fetchImpl as unknown as typeof fetch);
  expect(r.action.type).toBe("saved");
  const [url, init] = fetchImpl.mock.calls[0] as unknown as [string, RequestInit];
  return { url, body: JSON.parse(String(init.body)) };
}

/** A visual edit: the form gives a new manifest to the edit of the one editor. */
const visual = (manifest: unknown): EditState => reduce(CLEAN, { type: "edit", manifest, draft: draft() });

/** A code edit: the member types a new text of the part, and the tab sends what `partCode` gives. */
function code(part: FormPart, edit: (text: string) => string): EditState {
  const before = partText(m0, part);
  expect(before).not.toBeNull();
  const r = partCode(m0, part, edit(before as string));
  expect(r.kind).toBe("draft");
  return reduce(CLEAN, { type: "code", text: r.kind === "draft" ? r.text : "", draft: draft() });
}

/**
 * Both edits give the same part and the same save body. The key order may differ, as `renamePage`
 * puts a new title last. The order is not part of the draft: `manifest_hash` sorts the keys, and the
 * store keeps JSONB, which orders the keys by itself. So the server split of either save gives one file text.
 */
async function same(part: FormPart, a: EditState, b: EditState) {
  expect(isDirty(a, draft())).toBe(true);
  expect(isDirty(b, draft())).toBe(true);
  expect(stableJson(partItem(shownManifest(b, draft()), part))).toBe(stableJson(partItem(shownManifest(a, draft()), part)));
  expect(stableJson(shownManifest(b, draft()))).toBe(stableJson(shownManifest(a, draft())));
  const [sa, sb] = [await saved(a), await saved(b)];
  expect(sb.url).toBe(sa.url);
  expect(sb.url).toBe("/api/studio/packages/p1/draft?based_on=h1");
  expect(sb.body).toEqual(sa.body);
}

describe("ONE-4: a visual edit and a code edit of one file give the same saved draft", () => {
  it("a code edit of an object", async () => {
    const part: FormPart = { kind: "object", name: "station" };
    const a = visual(updateField(m0, "station", "code", { label: "Code" }));
    const b = code(part, (t) => t.replace('"label": "Station code"', '"label": "Code"'));
    await same(part, a, b);
    // The order of the objects stays, so the code edit puts the part back in its place.
    expect((shownManifest(b, draft()) as M).objects.map((o: M) => o.name)).toEqual(["station", "train"]);
  });

  it("a code edit of a view", async () => {
    const part: FormPart = { kind: "view", name: "trains" };
    const a = visual(updateView(m0, "trains", { title: "Every train" }));
    const b = code(part, (t) => t.replace('"title": "All trains"', '"title": "Every train"'));
    await same(part, a, b);
  });

  it("a code edit of a page", async () => {
    const part: FormPart = { kind: "page", name: "home" };
    const a = visual(renamePage(m0, "home", "Start"));
    const b = code(part, (t) => t.replace('"title": "Home"', '"title": "Start"'));
    await same(part, a, b);
  });

  it("the same text in other words is no edit", () => {
    const part: FormPart = { kind: "object", name: "station" };
    const r = partCode(m0, part, JSON.stringify(partItem(m0, part)));
    expect(r.kind).toBe("draft");
    const s = reduce(CLEAN, { type: "code", text: r.kind === "draft" ? r.text : "", draft: draft() });
    expect(isDirty(s, draft())).toBe(false);
  });

  /** Hold a text of a part, as the page does for a `held` answer of `partCode`. */
  const hold = (s0: EditState, part: FormPart, text: string): EditState => {
    const r = partCode(m0, part, text);
    expect(r.kind).toBe("held");
    if (r.kind !== "held") return s0;
    return reduce(s0, { type: "hold", part: partKey(part), text: r.text, fault: r.fault, draft: draft() });
  };

  it("holds a text that does not parse, with the line of the member's own text, and saves nothing", async () => {
    const part: FormPart = { kind: "view", name: "stations" };
    const text = (partText(m0, part) as string).replace('"title": "All stations",', '"title": "All stations"');
    const s = hold(CLEAN, part, text);
    // The forms lock, the page counts an edit, and the editor names the part that holds the text.
    expect(editLocked(s)).toBe(true);
    expect(isDirty(s, draft())).toBe(true);
    expect(heldPart(s)).toBe("view:stations");
    expect(s.code).toBe(text);
    // The line is the line of the part text, not of the whole manifest.
    const lineOfFault = text.split("\n").findIndex((l) => l.includes('"fields"')) + 1;
    expect(s.fault?.line).toBe(lineOfFault);
    const fetchImpl = vi.fn();
    const out = await commitSave("p1", s, draft(), fetchImpl as unknown as typeof fetch);
    expect(fetchImpl).not.toHaveBeenCalled();
    expect(out.action).toMatchObject({ type: "settled", notice: { kind: "json", text: s.fault?.message } });
    // A fixed text clears the fault and gives the edit.
    const fixed = partCode(m0, part, text.replace('"All stations"', '"All stations",'));
    expect(fixed.kind).toBe("draft");
    const s2 = reduce(s, { type: "code", text: fixed.kind === "draft" ? fixed.text : "", draft: draft() });
    expect(s2.fault).toBeNull();
    expect(heldPart(s2)).toBeNull();
  });

  it("holds a code edit that changes the name: Save refuses it with a sentence, and Revert drops it", async () => {
    const part: FormPart = { kind: "object", name: "station" };
    const renamed = (partText(m0, part) as string).replace('"name": "station"', '"name": "stop"');
    const s = hold(CLEAN, part, renamed);
    expect(isDirty(s, draft())).toBe(true);
    expect(editLocked(s)).toBe(true);
    expect(s.fault?.message).toContain('stays "station"');
    expect(s.fault?.line).toBe(renamed.split("\n").findIndex((l) => l.includes('"name": "stop"')) + 1);
    // Save is never a silent no-op: it refuses with the sentence, and sends nothing.
    const fetchImpl = vi.fn();
    const out = await commitSave("p1", s, draft(), fetchImpl as unknown as typeof fetch);
    expect(fetchImpl).not.toHaveBeenCalled();
    expect(out.action).toMatchObject({ type: "settled", notice: { kind: "json", text: s.fault?.message } });
    // Revert drops the held text, the fault and the part.
    const back = reduce(s, { type: "revert" });
    expect(back).toEqual(CLEAN);
    expect(isDirty(back, draft())).toBe(false);
    // A held text after a form edit keeps that edit under it, and Revert drops both.
    const edited = reduce(visual(updateField(m0, "station", "code", { label: "Code" })), { type: "hold", part: "object:station", text: renamed, fault: s.fault!, draft: draft() });
    expect(shownManifest(edited, draft())).not.toBe(m0);
    expect(reduce(edited, { type: "revert" })).toEqual(CLEAN);
  });

  it("holds a text that is not one object, or a part that is gone", () => {
    const part: FormPart = { kind: "object", name: "station" };
    expect(partCode(m0, part, "[1, 2]")).toMatchObject({ kind: "held", fault: { line: 1 } });
    expect(partCode(m0, part, "5")).toMatchObject({ kind: "held" });
    expect(partCode(removeObject(m0, "train"), { kind: "object", name: "train" }, '{"name": "train"}')).toMatchObject({ kind: "held" });
  });

  it("copies the whole working manifest, with the held part as the member typed it", () => {
    const part: FormPart = { kind: "view", name: "stations" };
    const text = (partText(m0, part) as string).replace('"title": "All stations",', '"title": "Typed",');
    const broken = text.replace('"Typed",', '"Typed"');
    const s = hold(CLEAN, part, broken);
    const copy = editTextOf(s, draft());
    expect(copy).toContain('"title": "Typed"');
    expect(copy).toContain('"name": "train"');
    expect(copy).toContain('"id": "trains"');
    expect(copy).not.toContain('"All stations"');
    expect(copy.startsWith("{")).toBe(true);
    // With no held part the copy is the working manifest, as before.
    expect(JSON.parse(editTextOf(visual(updateView(m0, "trains", { title: "X" })), draft())).views[1].title).toBe("X");
  });

  it("lists the parts that the draft holds", () => {
    expect(partKeys(m0)).toEqual(["object:station", "object:train", "view:stations", "view:trains", "page:home"]);
    expect(partKeys(null)).toEqual([]);
  });
});

describe("ONE-4: the form tabs of the one IDE", () => {
  const station: FormPart = { kind: "object", name: "station" };

  it("opens a part as a form tab, after App, and starts on Visual", () => {
    const s = openForm(initialTabs(), station);
    expect(s.active).toBe(formTabId(station));
    expect(tabList(s).map((t) => t.label)).toEqual(["App", "station"]);
    expect(formSide(s, station)).toBe("visual");
    const c = setFormSide(s, station, "code");
    expect(formSide(c, station)).toBe("code");
    expect(formSide(setFormSide(c, station, "visual"), station)).toBe("visual");
    // A second open brings the same tab to the front.
    expect(openForm(c, station).forms).toEqual(["object:station"]);
  });

  it("closes a form tab, and when its part leaves the draft", () => {
    const s = openForm(initialTabs(), station);
    expect(closeTab(s, formTabId(station))).toMatchObject({ forms: [], active: APP_TAB });
    const gone = keepForms(s, partKeys(removeObject(m0, "station")));
    expect(gone).toMatchObject({ forms: [], active: APP_TAB });
    expect(keepForms(s, partKeys(m0))).toBe(s);
  });

  it("keeps the form tabs when the Files branch leaves", () => {
    const s = openForm(openFile(initialTabs(), "screens/Scan.tsx"), station);
    expect(dropFiles(s)).toMatchObject({ files: [], forms: ["object:station"], active: formTabId(station) });
  });

  it("opens a TSX file in code only", () => {
    const s = openFile(initialTabs(), "screens/Scan.tsx");
    expect(tabForm(s.active)).toBeNull();
    expect(tabForm(fileTabId("pages/home.page.json"))).toBeNull();
    expect(tabForm(APP_TAB)).toBeNull();
  });

  const props = { side: "visual" as const, onSide: () => {}, manifest: m0, onChange: () => {}, onCode: () => {}, onSave: () => {},
    onHold: () => {}, held: null, otherHeld: false, locked: false, saving: false, live: [], onObject: () => {} };

  it("draws the switch and the form of each kind", () => {
    const object = renderToStaticMarkup(createElement(FileFormTab, { ...props, part: station }));
    expect(object).toContain(">Visual<");
    expect(object).toContain(">Code<");
    expect(object).toContain('aria-label="Label of the station object"');
    const view = renderToStaticMarkup(createElement(FileFormTab, { ...props, part: { kind: "view", name: "trains" } }));
    expect(view).toContain('aria-label="Title of the trains view"');
    // The form of one view shows that view alone, with no adder.
    expect(view).not.toContain("Title of the stations view");
    expect(view).not.toContain("Add view");
    const page = renderToStaticMarkup(createElement(FileFormTab, { ...props, part: { kind: "page", name: "home" } }));
    expect(page).toContain('id="pages-tab-home"');
    const gone = renderToStaticMarkup(createElement(FileFormTab, { ...props, part: { kind: "object", name: "nope" } }));
    expect(gone).toContain("The draft no longer holds the object");
  });

  it("the form of one page shows that page alone, with no Add page, no move and no rail", () => {
    const two = { ...m0, pages: [...m0.pages, { id: "about", title: "About", cells: [{ view: "trains" }] }] };
    const page = renderToStaticMarkup(createElement(FileFormTab, { ...props, manifest: two, part: { kind: "page", name: "home" } }));
    expect(page).toContain('id="pages-tab-home"');
    expect(page).not.toContain('id="pages-tab-about"');
    expect(page).not.toContain("Delete the about page");
    expect(page).not.toContain("Add page");
    expect(page).not.toContain("Move the home page");
    expect(page).not.toContain('aria-label="Rail"');
  });

  it("shows the held text with its fault line on every return to the Code side", () => {
    const fault = { line: 3, message: "The JSON does not parse. Line 3: unexpected \"}\". Fix it, then press Save again." };
    const code = renderToStaticMarkup(createElement(FileFormTab, { ...props, side: "code", part: station, held: { text: "{", fault } }));
    expect(code).toContain('data-json-fault="3"');
    expect(code).toContain("Line 3: unexpected");
    const plain = renderToStaticMarkup(createElement(FileFormTab, { ...props, side: "code", part: station }));
    expect(plain).not.toContain("data-json-fault");
  });
});

describe("ONE-4: the wiring", () => {
  const here = new URL("./", import.meta.url);
  const read = (rel: string) => readFileSync(new URL(rel, here), "utf8").replace(/\r\n/g, "\n");
  const tab = read("components/FileFormTab.tsx");
  const page = read("page.tsx");

  it("reuses the three forms", () => {
    expect(tab).toContain('import DataTab from "./DataTab";');
    expect(tab).toContain('import ViewsTab from "./ViewsTab";');
    expect(tab).toContain('import PagesTab from "./PagesTab";');
    expect(tab).toContain("partCode(manifest, part, text)");
    expect(tab).toContain("<CodeEditor ");
  });

  it("writes only through the one save", () => {
    expect(tab).not.toMatch(/\bfetch\(|method:\s*["'](?:POST|PUT|PATCH|DELETE)/);
    // The page hands the form the edit, the Code action and the save of the one editor.
    expect(page).toContain("onChange={editor.edit} onCode={editor.typeCode} onSave={editor.save}");
  });

  it("takes the held text from the editor, and locks the Code side of each other part", () => {
    // Major 2: the held text lives in the editor state, never in the tab, so a remount shows it.
    expect(page).toContain("held={heldKey === partKey(ideForm) && editor.state.fault && editor.state.code !== null ? { text: editor.state.code, fault: editor.state.fault } : null}");
    expect(page).toContain("otherHeld={editor.state.fault !== null && heldKey !== partKey(ideForm)}");
    expect(page).toContain("onHold={(text, fault) => editor.hold(partKey(ideForm), text, fault)}");
    expect(tab).toContain("readOnly={saving || otherHeld}");
    expect(tab).toContain("const value = held ? held.text :");
    expect(tab).not.toMatch(/usePendingText|useEffect/);
  });

  it("draws the form tab only in the one IDE", () => {
    expect(page).toContain('const tab = ONE_IDE ? (ideForm !== null ? "form" :');
    expect(page).toContain("else if (p.part) { const part = p.part; setIdeTabs((s) => openForm(s, part)); }");
  });
});
