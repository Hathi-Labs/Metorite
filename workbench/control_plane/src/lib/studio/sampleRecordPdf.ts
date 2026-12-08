/**
 * The sample door of the recordPdf block on `/studio/blocks-preview` (STU-D13d).
 *
 * Nothing is read and nothing is stored. Each sample record shows one state of the block. The
 * door answers a refusal through `mapAnswer` of the real door, with the status and the code of the
 * render door (D13c), so the preview shows the same sentence as an app. A render that works stores a
 * sample file id in the record, and a reload restores the first rows.
 */
import type { ActionResult, Row, StudioDataDoor } from "./dataDoor";
import { mapAnswer } from "./realDoor";
import type { ViewRecordPdf } from "./viewBlocks";

export const SAMPLE_PDF_OBJECT = "report";
export const SAMPLE_PDF_FIELD = "pdf";

/** The answer of the door for each sample record that the render refuses: a status and a body, with the sentences of the gateway. */
const REFUSALS: Record<string, { status: number; body: unknown }> = {
  r3: { status: 413, body: { detail: { code: "render_too_large",
    message: "A PDF holds at most 500 lines, and this record has more. Make the PDF from a record with fewer lines." } } },
  r4: { status: 422, body: { detail: { code: "logo_type",
    message: "The logo of the organization is a GIF or a WebP image. Upload a PNG or a JPEG logo in Settings." } } },
  r5: { status: 409, body: { detail: { code: "not_published",
    message: "This app has no published version, so publish it first, then make the PDF again." } } },
  r6: { status: 409, body: { detail: { code: "record_changed",
    message: "This record changed while its PDF was made, so make the PDF again." } } },
  r7: { status: 403, body: { detail: { code: "source_not_open", message: "Documents are not open." } } },
};

/** The sample records. The title says which state each one shows. */
export function sampleReportRows(): Row[] {
  return [
    { id: "r1", title: "Pump service: no PDF yet" },
    { id: "r2", title: "Boiler check: has a PDF", [SAMPLE_PDF_FIELD]: { id: "sample-pdf-2" } },
    { id: "r3", title: "Plant survey: too large" },
    { id: "r4", title: "Logo upload: render error" },
    { id: "r5", title: "Draft app: not published" },
    { id: "r6", title: "Edited record: record changed" },
    { id: "r7", title: "Closed workspace: not open" },
  ];
}

/** The model of the sample view. `owner` false is a viewer. `declared` false is an app with no render action. */
export function sampleRecordPdfModel(owner: boolean, declared: boolean): ViewRecordPdf {
  return {
    kind: "recordPdf", title: "Visit report", object: SAMPLE_PDF_OBJECT, field: SAMPLE_PDF_FIELD,
    get: `object:${SAMPLE_PDF_OBJECT}.get`, render: owner && declared ? `object:${SAMPLE_PDF_OBJECT}.render` : null, owner,
  };
}

/** A fake door over the sample records. `delayMs` shows the loading and the working states. */
export function makeSampleRecordPdfDoor(rows: Row[] = sampleReportRows(), delayMs = 600): StudioDataDoor {
  const store = rows.map((r) => ({ ...r }));
  const wait = () => new Promise<void>((r) => setTimeout(r, delayMs));
  let next = 1;
  return {
    scope: "sample:record-pdf",
    async read(source) {
      await wait();
      const id = source?.args?.id;
      const row = store.find((r) => r.id === id);
      if (!row) throw new Error("That record is gone. Reload the list.");
      return [{ ...row }];
    },
    async run(action, args): Promise<ActionResult> {
      await wait();
      const id = typeof args?.id === "string" ? args.id : "";
      const at = store.findIndex((r) => r.id === id);
      if (!action.endsWith(".render") || at < 0) return mapAnswer(404, {});
      const refused = REFUSALS[id];
      if (refused) return mapAnswer(refused.status, refused.body);
      const file = { id: `sample-pdf-new-${next++}`, name: `${String(store[at].title).split(":")[0]}.pdf`, size_bytes: 48_213 };
      store[at] = { ...store[at], [SAMPLE_PDF_FIELD]: { id: file.id } };
      return mapAnswer(200, { file, record: { id } });
    },
  };
}
