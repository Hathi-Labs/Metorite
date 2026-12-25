/**
 * The rules of a `file` field in a form (task 6781). Pure of React, so a node test drives them.
 *
 * The draft of a file field is its id, or one id on each line (`relationDraft.ts`). A member never types an id:
 * `StudioFileControl.tsx` takes a file, sends it, and puts the id of the answer in the draft. There are two ways:
 *  - the app page sends the file with `door.upload`, the upload route of `routes/studio/files.py`;
 *  - the frame of a custom screen asks the parent with `door.pickFile`, and the parent sends it.
 * The route holds each limit. Its sentence shows as it is, so this file copies no limit.
 *
 * Fence: `formFile.test.ts`.
 */
import type { StudioDataDoor } from "./dataDoor";

/** The types that the upload route takes (`files.py` `_sniff`). The picker offers them, and the route decides. */
export const FORM_FILE_ACCEPT = "image/png,image/jpeg,application/pdf";
/** The hint of the picker: the same types, in words. */
export const FILE_TYPES_LINE = "A PNG or JPEG image, or a PDF";
/** The line of a form in the preview, where a file has no place to go. */
export const SAMPLE_FILE_LINE = "You can add a file in the published app.";
/** The line of a form that takes no file. */
export const NO_FILE_LINE = "This page cannot take a file here.";
/** The line of a file that failed with no words of its own. */
export const FILE_FAILED_LINE = "The file did not upload. Try again.";
/** The line of a save while a file is on its way. The save would leave that file out. */
export const STILL_UPLOADING = "A file is still uploading. Save again when it is done.";

/** A file that the member added in this form. */
export interface AddedFile {
  id: string;
  name: string;
}

/** The object that a typed create or update writes, or null for another action. */
export function objectOfAction(action: string): string | null {
  return /^object:([a-z][a-z0-9_]*)\.(?:create|update)$/.exec(action)?.[1] ?? null;
}

/** How this form takes a file: the page sends it, the parent of the frame sends it, or none. */
export function fileWay(door: StudioDataDoor, uploads: boolean): "upload" | "pick" | null {
  if (!uploads || door.sample) return null;
  if (typeof door.upload === "function") return "upload";
  return typeof door.pickFile === "function" ? "pick" : null;
}

/** The words of an error of the door, or the general line. */
export function fileFault(err: unknown): string {
  const m = err && typeof err === "object" ? (err as { message?: unknown }).message : undefined;
  return typeof m === "string" && m.trim() ? m : FILE_FAILED_LINE;
}

export interface SentFiles {
  added: AddedFile[];
  /** One line for each file that failed. A line names its file when the member picked more than one. */
  faults: string[];
}

/**
 * Send the files one at a time, in the order of the pick, because the route takes two of one member at once.
 * `onAdded` runs for each file that arrived. A file that fails does not stop the next one.
 */
export async function sendFiles<F extends Blob & { name: string }>(
  door: StudioDataDoor, object: string, field: string, files: readonly F[], onAdded: (file: AddedFile, source: F) => void,
): Promise<SentFiles> {
  const out: SentFiles = { added: [], faults: [] };
  for (const file of files) {
    try {
      const got = await (door.upload as NonNullable<StudioDataDoor["upload"]>)(object, field, file);
      const added = { id: got.id, name: got.name };
      out.added.push(added);
      onAdded(added, file);
    } catch (err) {
      out.faults.push(files.length > 1 ? `${file.name}: ${fileFault(err)}` : fileFault(err));
    }
  }
  return out;
}

/** The words of one file of a form. A stored file with no known name gets a number when there are more. Never an id. */
export function fileWords(ids: readonly string[], index: number, names: Readonly<Record<string, string | null>>): string {
  return names[ids[index]] || (ids.length > 1 ? `File ${index + 1}` : "File attached");
}
