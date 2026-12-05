/**
 * STU-ONE-4 fence: each form and its code switch give the same file text, and the same saved draft.
 *
 * A visual edit calls the function of `draftEdit.ts` or `frameEdit.ts` that the form calls. A code
 * edit changes the JSON text of the part, as a member types it, and goes through `partCode`. Both go
 * through the one reducer (`draftEditor.ts`) and the one save (`commitSave`). The PUT bodies match.
 *
 * Mutation 1: make `replaceItem` append the item, not replace it. "a code edit of an object" turns red.
 * Mutation 2: let `partCode` accept a new name. "refuses a code edit that changes the name" turns red.
 * Mutation 3: send a text that does not parse to the draft. "holds a text that does not parse" turns red.
 * Mutation 4: let `tabForm` read a file tab. "opens a TSX file in code only" turns red.
 * Mutation 5: draw a copy of a form in `FileFormTab.tsx`, not DataTab, ViewsTab or PagesTab. "reuses the three forms" turns red.
 * Mutation 6: add a second save or a fetch to the form tab. "writes only through the one save" turns red.
 */
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { stableJson } from "@/lib/studio/dataDoor";
import { removeObject, updateField, updateView } from "@/lib/studio/draftEdit";
import { CLEAN, commitSave, editLocked, isDirty, reduce, shownManifest, type EditState } from "@/lib/studio/draftEditor";
import { partCode, partItem, partKeys, partText, type FormPart } from "@/lib/studio/fileForms";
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

  it("holds a text that does not parse, with the line of the member's own text, and saves nothing", async () => {
    const part: FormPart = { kind: "view", name: "stations" };
    const text = (partText(m0, part) as string).replace('"title": "All stations",', '"title": "All stations"');
    const r = partCode(m0, part, text);
    expect(r).toEqual({ kind: "broken", text });
    const s = reduce(CLEAN, { type: "code", text: r.kind === "broken" ? r.text : "", draft: draft() });
    // The forms lock and the page counts an edit.
    expect(editLocked(s)).toBe(true);
    expect(isDirty(s, draft())).toBe(true);
    // The line is the line of the part text, not of the whole manifest.
    const lineOfFault = text.split("\n").findIndex((l) => l.includes('"fields"')) + 1;
    expect(s.fault?.line).toBe(lineOfFault);
    const fetchImpl = vi.fn();
    const out = await commitSave("p1", s, draft(), fetchImpl as unknown as typeof fetch);
    expect(fetchImpl).not.toHaveBeenCalled();
    expect(out.action).toMatchObject({ type: "settled", notice: { kind: "json" } });
    // A fixed text clears the fault and gives the edit.
    const fixed = partCode(m0, part, text.replace('"All stations"', '"All stations",'));
    expect(fixed.kind).toBe("draft");
    const s2 = reduce(s, { type: "code", text: fixed.kind === "draft" ? fixed.text : "", draft: draft() });
    expect(s2.fault).toBeNull();
  });

  it("refuses a code edit that changes the name, or that is not one object", () => {
    const part: FormPart = { kind: "object", name: "station" };
    const renamed = (partText(m0, part) as string).replace('"name": "station"', '"name": "stop"');
    expect(partCode(m0, part, renamed)).toMatchObject({ kind: "refused" });
    expect(partCode(m0, part, "[1, 2]")).toMatchObject({ kind: "refused" });
    expect(partCode(m0, part, "5")).toMatchObject({ kind: "refused" });
    // A part that the draft no longer holds takes no code edit.
    expect(partCode(removeObject(m0, "train"), { kind: "object", name: "train" }, '{"name": "train"}')).toMatchObject({ kind: "refused" });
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

  it("draws the switch and the form of each kind", () => {
    const props = { side: "visual" as const, onSide: () => {}, manifest: m0, onChange: () => {}, onCode: () => {}, onSave: () => {},
      locked: false, saving: false, fault: null, live: [], onObject: () => {} };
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

  it("draws the form tab only in the one IDE", () => {
    expect(page).toContain('const tab = ONE_IDE ? (ideForm !== null ? "form" :');
    expect(page).toContain("else if (p.part) { const part = p.part; setIdeTabs((s) => openForm(s, part)); }");
  });
});
