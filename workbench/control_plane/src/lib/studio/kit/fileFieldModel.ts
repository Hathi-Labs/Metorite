/**
 * The rules of `FileField` and `FileView` (STU-FILE Q10, slice 8, task 5776). Pure, so a node test reads them.
 *
 * A file field holds `{id}`. `FileField` asks the door to pick a file: in a screen frame, the PARENT opens its
 * picker, reads the file and uploads it, and the frame gets `{id, name, mime, size, preview}`. In the draft
 * preview the door uploads nothing and the id is null, so the field shows the file from memory only.
 */
import type { StudioDataDoor } from "@/lib/studio/dataDoor";
import type { FileRef, PickedFile } from "@/lib/studio/fileRef";

/** The line of a file that the preview keeps in memory only. */
export const PREVIEW_FILE_LINE = "The preview keeps this file on this screen only. It is not saved.";
/** The line of a door that picks no file, such as a block page. */
export const NO_PICK_LINE = "This page cannot take a file here.";
/** The line of a door that reads no file. */
export const NO_READ_LINE = "This page cannot show a file here.";
/** The line of a pick that failed with no words of its own. */
export const PICK_FAILED_LINE = "The file did not upload. Try again.";

/** What `FileField` shows. */
export type FileFieldState =
  | { kind: "idle" }
  | { kind: "busy" }
  | { kind: "picked"; file: PickedFile }
  | { kind: "error"; message: string };

/** Where a `FileField` sits: the object, the field and the record, and the id that the screen gives it. */
export interface FieldPlace {
  at: string;
  given: string | null;
}

/** The place of a `FileField`, from its props. */
export function placeOf(object: string, field: string, record: string | null | undefined, given: string | null): FieldPlace {
  return { at: JSON.stringify([object, field, record ?? null]), given };
}

/**
 * The state of a `FileField` after its props went from `was` to `now` (review P2-3). A file that the member picked
 * belongs to one place and one value. So another object, field or record clears it. A new value clears it too, unless
 * the new value IS the picked file: that is the screen that keeps what `onChange` gave it. A pick that still runs goes
 * on when only the value changed.
 */
export function stateAfter(state: FileFieldState, was: FieldPlace, now: FieldPlace): FileFieldState {
  if (was.at !== now.at) return { kind: "idle" };
  if (was.given === now.given || state.kind === "busy") return state;
  if (state.kind === "picked" && state.file.id !== null && state.file.id === now.given) return state;
  return { kind: "idle" };
}

/**
 * The size as a member reads it: "512 B", "48 KB", "2.1 MB". A KB is 1,000 bytes and a MB is 1,000,000, as
 * the card of the gateway counts them (`app_requests._files_line`).
 */
export function sizeText(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) return "";
  if (bytes < 1000) return `${Math.round(bytes)} B`;
  if (bytes < 1_000_000) return `${Math.max(1, Math.round(bytes / 1000))} KB`;
  return `${(bytes / 1_000_000).toFixed(1)} MB`;
}

/** The short name of a type: PNG, JPEG, PDF, or the subtype in capitals. */
export function typeText(mime: string): string {
  const t = (mime || "").split(";")[0].trim().toLowerCase();
  if (t === "image/png") return "PNG";
  if (t === "image/jpeg" || t === "image/jpg") return "JPEG";
  if (t === "application/pdf") return "PDF";
  const sub = t.split("/")[1] ?? "";
  return sub ? sub.toUpperCase().slice(0, 12) : "File";
}

/** How `FileView` draws a file: an image in the frame, or a name with a Download button. */
export function viewKind(mime: string): "image" | "document" {
  const t = (mime || "").split(";")[0].trim().toLowerCase();
  return t === "image/png" || t === "image/jpeg" ? "image" : "document";
}

/** True when the door can pick a file: the door of a screen frame. */
export function canPick(door: StudioDataDoor | null | undefined): boolean {
  return !!door && typeof door.pickFile === "function";
}

/**
 * Pick one file through the door, and give the next state. It calls `door.pickFile` AT ONCE, with no wait
 * before it, so the click that called it still counts as the click of the member. A cancel gives `idle`.
 */
export function pickInto(
  door: StudioDataDoor, req: { object: string; field: string; accept?: string },
): Promise<FileFieldState> {
  let asked: Promise<PickedFile | null>;
  try {
    asked = (door.pickFile as NonNullable<StudioDataDoor["pickFile"]>)(req);
  } catch (err) {
    return Promise.resolve({ kind: "error", message: messageOf(err) });
  }
  return asked.then(
    (file): FileFieldState => (file ? { kind: "picked", file } : { kind: "idle" }),
    (err: unknown): FileFieldState => ({ kind: "error", message: messageOf(err) }),
  );
}

function messageOf(err: unknown): string {
  const m = err && typeof err === "object" ? (err as { message?: unknown }).message : undefined;
  return typeof m === "string" && m.trim() ? m : PICK_FAILED_LINE;
}

/** The ref of a file of a record, or null when a part is missing. */
export function refOf(object: string, record: string | null | undefined, field: string, id: string | null): FileRef | null {
  return object && record && field && id ? { object, record, field, id } : null;
}
