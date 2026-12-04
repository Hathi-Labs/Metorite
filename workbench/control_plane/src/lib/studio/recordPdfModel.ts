/**
 * The pure model of the recordPdf block (STU-D13d, `project-docs/specs/ai_studio_rows/D13d.md`).
 *
 * The block makes the PDF of the picked record (`selected` of the page) with one button, and opens
 * it with one link. The door runs `object:<name>.render` with `{id, field}`, and a 200 answers
 * `{file: {id, name, size_bytes}, record: {id}}`. The block then reads the record again, so the
 * field names the new file.
 *
 * The block shows no value of a field, so this file holds no copy of the layout of the PDF. The
 * sentence of each refusal is the `message` of the door (`realDoor.mapAnswer`), and this file keeps
 * no copy of a server sentence. A refusal that `refusalOf` calls `forbidden` is the "not open" state.
 * Each other refusal shows its sentence, and the button works again.
 *
 * Pure: no React and no I/O. Fence: `recordPdfModel.test.ts`, one case for each state of the table.
 */
import { formatBytes } from "@/lib/orgBranding";
import type { Row } from "./dataDoor";
import { NOT_DECLARED_SENTENCE, refusalOf } from "./realDoor";
import { fileLabel } from "./recordPageModel";

/** The empty state: no record is picked. The block never takes the first record. */
export const PICK_SENTENCE = "Pick a record to make its PDF.";
/** The words of a field with no file. */
export const NO_PDF_SENTENCE = "No PDF yet";
export const MAKE_LABEL = "Make PDF";
export const MAKE_AGAIN_LABEL = "Make PDF again";
export const OPEN_LABEL = "Open PDF";
/** The problem of a view that `mapView` cannot draw: no single file field that holds one file. */
export const RECORD_PDF_FIELD_SENTENCE = "This PDF block needs one file field that holds one file.";

/** The file of the last render that worked, for one record. */
export interface RenderedFile {
  record: string;
  id: string;
  name: string;
  size: number;
}

/** The record read of the block, as `useCachedResource` gives it. */
export interface RecordRead {
  /** The read runs and has no record to show yet. */
  loading: boolean;
  /** A read runs behind a record that shows. */
  refreshing?: boolean;
  record: Row | undefined;
  error: string | null;
}

export interface RecordPdfInput {
  /** The picked record of the page, or null. */
  selected: string | null;
  /** The member owns the app. A viewer reads only. */
  owner: boolean;
  /** The render verb that the app declares (`object:<name>.render`), or null. */
  render: string | null;
  /** The file field of the view. */
  field: string;
  read: RecordRead;
  /** True while the render call runs. */
  working: boolean;
  /** The sentence of the last refusal for the picked record, or null. */
  refusal: string | null;
  /** The file of the last render that worked, or null. */
  rendered: RenderedFile | null;
}

export type RecordPdfKind =
  | "loading" | "readError" | "empty" | "viewer" | "notOpen" | "working" | "failed" | "file" | "noFile";

export interface RecordPdfView {
  kind: RecordPdfKind;
  /** The sentence of the state, or null. A refusal is the sentence of the door. */
  message: string | null;
  /** The words of the file in the field, or null when the field holds no file. */
  fileWords: string | null;
  /** The id of the file that the link opens, or null for no link. */
  fileId: string | null;
  /** The button, or null for no button. `busy` disables it and shows that it works. */
  button: { label: string; busy: boolean } | null;
}

const isObject = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);

/** The id of the one file that a field value holds, or null. */
export function fileIdOf(value: unknown): string | null {
  const one = Array.isArray(value) ? (value.length === 1 ? value[0] : null) : value;
  return isObject(one) && typeof one.id === "string" && one.id ? one.id : null;
}

/** The file of a render answer `{file: {id, name, size_bytes}, record: {id}}`, or null. */
export function renderedFile(answer: unknown, record: string): RenderedFile | null {
  const f = isObject(answer) ? answer.file : null;
  if (!isObject(f) || typeof f.id !== "string" || !f.id) return null;
  return {
    record,
    id: f.id,
    name: typeof f.name === "string" && f.name.trim() ? f.name : "",
    size: typeof f.size_bytes === "number" && Number.isFinite(f.size_bytes) && f.size_bytes >= 0 ? f.size_bytes : -1,
  };
}

/** The link of one stored file: the serve route of D13b, through the BFF proxy. */
export function recordFileUrl(pkg: string, object: string, record: string, file: string): string {
  const e = encodeURIComponent;
  return `/api/studio/packages/${e(pkg)}/objects/${e(object)}/records/${e(record)}/files/${e(file)}`;
}

/** The words of the file in the field: the name and the size after a render, else `fileLabel`. */
function fileOf(input: RecordPdfInput, record: Row): { id: string; words: string } | null {
  const id = fileIdOf(record[input.field]);
  const r = input.rendered && input.rendered.record === input.selected ? input.rendered : null;
  // A read that has not caught up still names the old file, or none. The render that worked wins.
  if (r && (id === null || id === r.id || input.read.refreshing === true)) {
    const parts = [r.name, r.size >= 0 ? formatBytes(r.size) : ""].filter(Boolean);
    return { id: r.id, words: parts.length ? parts.join(" · ") : fileLabel({ id: r.id }) };
  }
  return id ? { id, words: fileLabel(record[input.field]) } : null;
}

/** What the block draws. Never throws. */
export function recordPdfView(input: RecordPdfInput): RecordPdfView {
  const none = { message: null, fileWords: null, fileId: null, button: null };
  if (!input.selected) return { ...none, kind: "empty", message: PICK_SENTENCE };
  const record = input.read.record;
  if (!record) return { ...none, kind: input.read.error ? "readError" : "loading" };
  const file = fileOf(input, record);
  const shown = { fileWords: file?.words ?? null, fileId: file?.id ?? null };
  const label = file ? MAKE_AGAIN_LABEL : MAKE_LABEL;
  const idle = file ? null : NO_PDF_SENTENCE;
  if (!input.owner) return { ...shown, kind: "viewer", message: idle, button: null };
  if (!input.render) return { ...shown, kind: "notOpen", message: NOT_DECLARED_SENTENCE, button: null };
  if (input.working) return { ...shown, kind: "working", message: null, button: { label, busy: true } };
  if (input.refusal && refusalOf(input.refusal) === "forbidden") {
    return { ...shown, kind: "notOpen", message: input.refusal, button: null };
  }
  if (input.refusal) return { ...shown, kind: "failed", message: input.refusal, button: { label, busy: false } };
  return { ...shown, kind: file ? "file" : "noFile", message: idle, button: { label, busy: false } };
}
