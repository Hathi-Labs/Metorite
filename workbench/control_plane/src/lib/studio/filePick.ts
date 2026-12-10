/**
 * The picker of the parent page for one screen frame (STU-FILE Q6, slice 7, task 5775).
 *
 * `CustomScreen` owns a hidden `<input type="file">` and this picker. `door.pickFile` of the screen reaches
 * {@link createFramePicker}, which opens the picker AT ONCE: a click in the frame gives the parent transient
 * activation (the HTML Standard, the activation notification steps, step 3). So the picker is always the
 * picker of the parent, and the name and the bytes that the parent uploads come from the file that the
 * member picked.
 *
 * When the browser refuses (`NotAllowedError`, no activation), the parent shows its own button under the
 * screen. The button names the app and the field: "Choose a file for Receipt in Expense claims". Its click
 * opens the picker from the click of the member. That button belongs to the parent too.
 *
 * THE FIELD RULE (verifier P2-4). The parent opens the picker only for a field that the manifest declares as a
 * `file` field of the object (`PickWords.isFile`). So the screen never chooses the words of the button: they
 * name a real file field of the app. A host with no words refuses each pick.
 *
 * THE QUIET RULE. The `cancel` event answers null. After a cancel, the parent shows no button until a pick
 * opens the picker again, which needs a new click in the frame. So a screen cannot show the button in a loop:
 * a pick with no activation while it is quiet answers null at once.
 *
 * Fence: `filePick.test.ts`, and `e2e/studio-pick-file.spec.ts` in a real Chromium.
 */
import { BridgeCallError, type ScreenFilePicker } from "@/app/build/apps/lib/ccBridge";
import type { PickRequest } from "./fileRef";

/** The words of the fallback button: the name of the app, and the label of a field of an object. */
export interface PickWords {
  app: string;
  field: (object: string, field: string) => string | null | undefined;
  /** True when the manifest declares `field` as a `file` field of `object`. */
  isFile: (object: string, field: string) => boolean;
}

/** STU-FILE Q6 (verifier P2-4). The reason of a pick for a field that is not a file field of the app. */
export const NOT_A_FILE_FIELD = "This screen picks a file only for a file field of the app.";

/**
 * The words of the button from the parent's own read: the app name, and the fields of each object, as the
 * package answer (`ObjectRow`) or the draft manifest (`frameDoorFields`) holds them.
 */
export function pickWordsOf(
  app: string, objects: Iterable<{ name: string; fields: readonly { key: string; label?: string | null; type?: string }[] }>,
): PickWords {
  const labels = new Map<string, string>();
  const files = new Set<string>();
  for (const o of objects) {
    for (const f of o.fields ?? []) {
      if (f.type !== "file") continue;
      files.add(`${o.name}\u0000${f.key}`);
      if (typeof f.label === "string" && f.label.trim()) labels.set(`${o.name}\u0000${f.key}`, f.label.trim());
    }
  }
  return {
    app,
    field: (object, field) => labels.get(`${object}\u0000${field}`) ?? null,
    isFile: (object, field) => files.has(`${object}\u0000${field}`),
  };
}

/** A field key as words, for a field with no label: `receipt_photo` reads "Receipt photo". */
function keyWords(key: string): string {
  const words = key.replace(/_+/g, " ").trim();
  return words ? words.charAt(0).toUpperCase() + words.slice(1) : key;
}

/** The words of the fallback button. Each part comes from the parent: the manifest, never the screen. */
export function chooseLabel(words: PickWords | undefined, object: string, field: string): string {
  const label = (words?.field(object, field) ?? "").trim() || keyWords(field);
  const app = (words?.app ?? "").trim() || "this app";
  return `Choose a file for ${label} in ${app}`;
}

/** The fallback button that the parent shows: its words, and the action of its click. */
export interface PickOffer {
  label: string;
  /** Run it in the click handler of the button, so the picker opens from that click. */
  choose(): void;
}

/** What the picker opens: the hidden input of the parent. */
export type PickInput = Pick<HTMLInputElement, "accept" | "value" | "files" | "addEventListener" | "removeEventListener">;

export interface FramePickerEnv {
  /** The hidden input of the parent, or null before it mounts. */
  input: () => PickInput | null;
  /** Open the picker of `input`: "opened", or "refused" when the browser needs a click first. */
  open: (input: PickInput) => "opened" | "refused";
  /** Show the fallback button, or hide it with null. */
  offer: (offer: PickOffer | null) => void;
  /** The words of the button. */
  words?: () => PickWords | undefined;
}

/**
 * Open the picker of a file input. `showPicker()` throws `NotAllowedError` with no transient activation, and
 * that is how the parent knows to show its button. A browser with no `showPicker` falls back to `click()`,
 * after a check of `navigator.userActivation`.
 */
export function openPicker(input: PickInput): "opened" | "refused" {
  const el = input as unknown as { showPicker?: () => void; click?: () => void };
  if (typeof el.showPicker === "function") {
    try {
      el.showPicker();
      return "opened";
    } catch {
      return "refused";
    }
  }
  const ua = typeof navigator !== "undefined" ? (navigator as { userActivation?: { isActive: boolean } }).userActivation : undefined;
  if (ua && !ua.isActive) return "refused";
  el.click?.();
  return "opened";
}

/** The picker of one frame, with the quiet rule. `quiet()` is for a test. */
export function createFramePicker(env: FramePickerEnv): ScreenFilePicker & { quiet(): boolean } {
  let quiet = false;
  return {
    quiet: () => quiet,
    pick(req: PickRequest, gone: AbortSignal): Promise<File | null> {
      // The field rule comes first: no picker and no button for a field that is not a file field.
      const words = env.words?.();
      if (!words || !words.isFile(req.object, req.field)) throw new BridgeCallError("door_refused", NOT_A_FILE_FIELD);
      const input = env.input();
      if (!input) return Promise.resolve(null);
      return new Promise<File | null>((resolve) => {
        let settled = false;
        let offering = false;
        const finish = (file: File | null) => {
          if (settled) return;
          settled = true;
          input.removeEventListener("change", onChange);
          input.removeEventListener("cancel", onCancel);
          gone.removeEventListener("abort", onGone);
          if (offering) env.offer(null);
          offering = false;
          resolve(file);
        };
        const onChange = () => {
          quiet = false;
          finish(input.files?.[0] ?? null);
        };
        const onCancel = () => {
          quiet = true;
          finish(null);
        };
        const onGone = () => finish(null);
        input.accept = req.accept ?? "";
        // A pick of the same file again still gives a change.
        input.value = "";
        input.addEventListener("change", onChange);
        input.addEventListener("cancel", onCancel);
        gone.addEventListener("abort", onGone, { once: true });
        if (env.open(input) === "opened") {
          quiet = false;
          return;
        }
        // The browser wants a click. While quiet, no button: the screen cannot loop it.
        if (quiet) {
          finish(null);
          return;
        }
        offering = true;
        env.offer({
          label: chooseLabel(env.words?.(), req.object, req.field),
          choose: () => {
            if (settled) return;
            offering = false;
            env.offer(null);
            if (env.open(input) !== "opened") finish(null);
          },
        });
      });
    },
  };
}
