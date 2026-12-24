/**
 * STU-D13d fence: the states of the recordPdf block (`ai_studio_rows/D13d.md`, the state table).
 * Each row of the table has one case. A refusal goes through `mapAnswer` of the real door with the
 * status and the code of the render door, so each case reads the sentence that an app shows.
 * Mutation: let the block take the first record with no pick, and the "Empty" case fails.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it } from "vitest";

import StudioRecordPdf from "@/components/studio/StudioRecordPdf";
import { clearAll, put } from "@/lib/dataCache";
import { sourceKey } from "./dataDoor";
import {
  busySentence, mapAnswer, NOT_DECLARED_SENTENCE, NOT_OPEN_SENTENCE,
} from "./realDoor";
import {
  fileIdOf, MAKE_AGAIN_LABEL, MAKE_LABEL, NO_PDF_SENTENCE, OPEN_LABEL, PICK_SENTENCE, recordFileUrl, recordPdfView,
  renderedFile, type RecordPdfInput,
} from "./recordPdfModel";
import { makeSampleRecordPdfDoor, sampleRecordPdfModel } from "./sampleRecordPdf";
import { ACTION_FAILED } from "./TypedActionButton";

const RENDER = "object:report.render";
/** The literal sentences of the render door (`invoke.py` and `record_document.py`). Each one is a constant with no record value. */
const TOO_MANY_LINES = "A PDF holds at most 500 lines, and this record has more. Make the PDF from a record with fewer lines.";
const NO_LIVE_VERSION = "This app has no published version, so publish it first, then make the PDF again.";
const RECORD_CHANGED = "This record changed while its PDF was made, so make the PDF again.";
const APP_CHANGED = "This app was published while the PDF was made, so make the PDF again.";
const base = (over: Partial<RecordPdfInput> = {}): RecordPdfInput => ({
  selected: "r1", owner: true, render: RENDER, field: "pdf",
  read: { loading: false, record: { id: "r1", title: "Pump service" }, error: null },
  working: false, refusal: null, rendered: null, ...over,
});
const withFile = (over: Partial<RecordPdfInput> = {}) =>
  base({ read: { loading: false, record: { id: "r1", pdf: { id: "f1" } }, error: null }, ...over });
/** The sentence that the door gives for one answer of the render door. */
const said = (status: number, code: string, message = "The words of the server.") =>
  mapAnswer(status, { detail: { code, message } }).message ?? null;

describe("the states of the recordPdf block", () => {
  it("Loading: the record read runs, so the block draws the loading line and no button", () => {
    const v = recordPdfView(base({ read: { loading: true, record: undefined, error: null } }));
    expect(v.kind).toBe("loading");
    expect(v.button).toBeNull();
  });

  it("Empty: no picked record, and the block never takes the first record", () => {
    const v = recordPdfView(base({ selected: null }));
    expect(v).toMatchObject({ kind: "empty", message: PICK_SENTENCE, button: null, fileId: null });
    expect(PICK_SENTENCE).toBe("Pick a record to make its PDF.");
  });

  it("Not open: no declared render action gives NOT_DECLARED_SENTENCE, a 403 source_not_open gives NOT_OPEN_SENTENCE", () => {
    expect(recordPdfView(base({ render: null }))).toMatchObject({ kind: "notOpen", message: NOT_DECLARED_SENTENCE, button: null });
    const refusal = said(403, "source_not_open");
    expect(refusal).toBe(NOT_OPEN_SENTENCE);
    expect(recordPdfView(base({ refusal }))).toMatchObject({ kind: "notOpen", message: NOT_OPEN_SENTENCE, button: null });
  });

  it("No file: the field is empty, so the block says No PDF yet and offers Make PDF", () => {
    const v = recordPdfView(base());
    expect(v).toMatchObject({ kind: "noFile", message: NO_PDF_SENTENCE, fileId: null, button: { label: MAKE_LABEL, busy: false } });
  });

  it("Working: the button shows that it works and takes no second click", () => {
    const v = recordPdfView(base({ working: true }));
    expect(v.kind).toBe("working");
    expect(v.button).toEqual({ label: MAKE_LABEL, busy: true });
  });

  it("File: the name and the size after a render, else the words of fileLabel, with the link and Make PDF again", () => {
    const after = recordPdfView(base({ rendered: { record: "r1", id: "f9", name: "Pump service.pdf", size: 48_213 } }));
    expect(after).toMatchObject({ kind: "file", fileId: "f9", fileWords: "Pump service.pdf · 47 KB", button: { label: MAKE_AGAIN_LABEL } });
    const read = recordPdfView(withFile());
    expect(read).toMatchObject({ kind: "file", fileId: "f1", fileWords: "File attached", button: { label: MAKE_AGAIN_LABEL } });
    // A later read that names another file wins over an old render, unless the read is still behind.
    const later = withFile({ rendered: { record: "r1", id: "f0", name: "old.pdf", size: 10 } });
    expect(recordPdfView(later).fileId).toBe("f1");
    expect(recordPdfView({ ...later, read: { ...later.read, refreshing: true } }).fileId).toBe("f0");
    // A render of another record never shows here.
    expect(recordPdfView(base({ rendered: { record: "r2", id: "f9", name: "x.pdf", size: 1 } })).kind).toBe("noFile");
  });

  it("Viewer: the link only, with no button", () => {
    expect(recordPdfView(withFile({ owner: false, render: null }))).toMatchObject({ kind: "viewer", fileId: "f1", button: null });
    expect(recordPdfView(base({ owner: false, render: RENDER }))).toMatchObject({ kind: "viewer", message: NO_PDF_SENTENCE, button: null });
  });

  it("Too large: a 413 render_too_large shows the sentence of the door, and the button works again", () => {
    const refusal = said(413, "render_too_large", TOO_MANY_LINES);
    expect(refusal).toBe(TOO_MANY_LINES);
    expect(recordPdfView(base({ refusal }))).toMatchObject({ kind: "failed", message: TOO_MANY_LINES, button: { busy: false } });
  });

  it("Render error: a 422, a 429 or a 503 shows the sentence of the door, and the button works again", () => {
    for (const code of ["logo_type", "render_failed", "file_refused", "access_denied"]) {
      const refusal = said(422, code, `The words of ${code}.`);
      expect(refusal).toBe(`The words of ${code}.`);
      expect(recordPdfView(withFile({ refusal }))).toMatchObject({ kind: "failed", message: refusal, fileId: "f1", button: { label: MAKE_AGAIN_LABEL, busy: false } });
    }
    const limited = mapAnswer(429, { detail: { code: "rate_limited", message: "x" } }, "7").message ?? null;
    expect(limited).toBe("This app is busy now. Try again in 7 seconds.");
    expect(recordPdfView(base({ refusal: limited }))).toMatchObject({ kind: "failed", message: limited, button: { busy: false } });
    const busy = mapAnswer(503, {}, "5").message ?? null;
    expect(busy).toBe(busySentence("5"));
    expect(recordPdfView(base({ refusal: busy }))).toMatchObject({ kind: "failed", message: busy, button: { busy: false } });
  });

  it("Not published: a 409 not_published shows the sentence of the door", () => {
    const refusal = said(409, "not_published", NO_LIVE_VERSION);
    expect(refusal).toBe(NO_LIVE_VERSION);
    expect(recordPdfView(base({ refusal }))).toMatchObject({ kind: "failed", message: NO_LIVE_VERSION, button: { busy: false } });
  });

  it("Record changed: a 409 record_changed or app_changed shows the sentence of the door", () => {
    for (const [code, sentence] of [["record_changed", RECORD_CHANGED], ["app_changed", APP_CHANGED]] as const) {
      const refusal = said(409, code, sentence);
      expect(refusal).toBe(sentence);
      expect(recordPdfView(base({ refusal }))).toMatchObject({ kind: "failed", message: sentence, button: { busy: false } });
    }
  });
});

describe("the parts of the block", () => {
  it("reads the one file of a field value, and no list of many", () => {
    expect(fileIdOf({ id: "f1" })).toBe("f1");
    expect(fileIdOf([{ id: "f1" }])).toBe("f1");
    expect(fileIdOf([{ id: "f1" }, { id: "f2" }])).toBeNull();
    expect(fileIdOf(null)).toBeNull();
    expect(fileIdOf({ id: "" })).toBeNull();
  });

  it("reads the file of a render answer, and nothing from a bad answer", () => {
    expect(renderedFile({ file: { id: "f1", name: "a.pdf", size_bytes: 2048 }, record: { id: "r1" } }, "r1"))
      .toEqual({ record: "r1", id: "f1", name: "a.pdf", size: 2048 });
    expect(renderedFile({ file: { id: "f1" } }, "r1")).toEqual({ record: "r1", id: "f1", name: "", size: -1 });
    expect(renderedFile({}, "r1")).toBeNull();
    expect(renderedFile(null, "r1")).toBeNull();
  });

  it("builds the link of the serve route through the proxy, with each part encoded", () => {
    expect(recordFileUrl("p1", "report", "r 1", "f/1"))
      .toBe("/api/studio/packages/p1/objects/report/records/r%201/files/f%2F1");
  });
});

describe("the block draws the states", () => {
  afterEach(() => clearAll());
  const door = makeSampleRecordPdfDoor();
  const draw = (owner: boolean, selected: string | null, record?: Record<string, unknown>) => {
    const model = sampleRecordPdfModel(owner, true);
    if (record && selected) put(sourceKey(door, { action: model.get, args: { id: selected } }), [record]);
    return renderToStaticMarkup(createElement(StudioRecordPdf, {
      model, door, selected, fileHref: (r: string, f: string) => `/files/${r}/${f}`,
    }));
  };

  it("draws the empty state with no picked record", () => {
    expect(draw(true, null)).toContain(PICK_SENTENCE);
  });

  it("draws Make PDF for the owner, and the link only for a viewer", () => {
    const owner = draw(true, "r1", { id: "r1", pdf: { id: "f1" } });
    expect(owner).toContain(OPEN_LABEL);
    expect(owner).toContain(MAKE_AGAIN_LABEL);
    expect(owner).toContain('href="/files/r1/f1"');
    expect(owner).toContain('target="_blank"');
    clearAll();
    const viewer = draw(false, "r1", { id: "r1", pdf: { id: "f1" } });
    expect(viewer).toContain(OPEN_LABEL);
    expect(viewer).not.toContain("data-record-pdf-make");
  });

  it("shows no value of a field", () => {
    expect(draw(true, "r1", { id: "r1", title: "A secret title", pdf: { id: "f1" } })).not.toContain("A secret title");
  });
});
