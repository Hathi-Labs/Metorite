/**
 * The steps of "Add a group" and of "Bring in a newer file" (TC-4).
 *
 * One pure reducer, so `node` tests each step. The component keeps the file
 * and the requests, and it draws what this says.
 *
 *   file, then details, then sending, then done.
 *   A refusal goes back to the step that can repair it.
 *   A file that does not say its date order asks, and the answer sends again.
 */

import { browserZone, type ChatReader, type TeamChat } from "./api";
import { groupNameFromFile } from "./fileName";
import { errorWords, type CameIn, type Keep, type Person } from "./words";

export type Step = "file" | "details" | "sending" | "date" | "done";

/** Where an error stands: beside the thing that repairs it. */
export type ErrorPlace = "file" | "title" | "people" | "form";

export interface DialogState {
  step: Step;
  fileName: string | null;
  title: string;
  /** The person typed in the name, so a new file does not change it. */
  titleTouched: boolean;
  people: Person[];
  keep: Keep;
  /** The time zone of the phone, for a new group only. */
  zone: string;
  error: { place: ErrorPlace; words: string } | null;
  /** The send ran out of time, and it can have worked. Do not send it again. */
  mayFinish: boolean;
  result: { counts: CameIn; readers: ChatReader[]; chatId: string | null } | null;
}

export type DialogAction =
  | { type: "picked"; fileName: string }
  | { type: "refused"; code: string; names?: string[] }
  | { type: "title"; value: string }
  | { type: "people"; value: Person[] }
  /** The name of a person on the list arrived. It changes the label only. */
  | { type: "named"; person: Person }
  | { type: "keep"; value: Keep }
  | { type: "zone"; value: string }
  | { type: "back" }
  | { type: "send" }
  | { type: "sent"; counts: CameIn; chat?: TeamChat };

export function startDialog(me: Person | null): DialogState {
  return {
    step: "file",
    fileName: null,
    title: "",
    titleTouched: false,
    people: me ? [me] : [],
    keep: "365",
    zone: browserZone(),
    error: null,
    mayFinish: false,
    result: null,
  };
}

/**
 * The dialog of a file that the share sheet gave (TC-L7). `code` is the reason
 * why the file cannot be sent, or null. The person still presses the button.
 */
export function startShared(adding: boolean, me: Person | null, fileName: string, code: string | null): DialogState {
  const step = dialogStep(adding);
  return step(startDialog(me), code ? { type: "refused", code } : { type: "picked", fileName });
}

/**
 * The one group that a shared file belongs to, by its name, or null. Two groups
 * with that name give null, so the admin decides.
 */
export function groupOfFile(chats: readonly TeamChat[], fileName: string): TeamChat | null {
  const name = groupNameFromFile(fileName).toLowerCase();
  if (!name) return null;
  const same = chats.filter((c) => c.title.trim().toLowerCase() === name);
  return same.length === 1 && same[0].can_read ? same[0] : null;
}

const PLACES: ReadonlyMap<string, ErrorPlace> = new Map([
  ...[
    "not_a_chat_file", "share_lost", "no_file", "no_messages", "too_large", "too_many_messages",
    "zip_bad", "zip_encrypted", "zip_no_chat", "zip_many_chats", "zip_format", "zip_gone",
  ].map((code): [string, ErrorPlace] => [code, "file"]),
  ["title_taken", "title"],
  ["bad_title", "title"],
  ["no_readers", "people"],
  ["unknown_reader", "people"],
  ["inactive_reader", "people"],
]);

/** A file that ran out of time can have worked. It is not sent again, and the list is read again. */
const OUT_OF_TIME: ReadonlySet<string> = new Set(["timeout", "import_timeout"]);

export function ranOutOfTime(code: string): boolean {
  return OUT_OF_TIME.has(code);
}

export function placeOf(code: string): ErrorPlace {
  return PLACES.get(code) ?? "form";
}

/** The error that stops a send before the server sees it, or null. */
export function missing(state: DialogState): DialogState["error"] {
  if (!state.fileName) return { place: "file", words: errorWords("no_file") };
  if (!state.title.trim()) return { place: "title", words: errorWords("bad_title") };
  if (state.people.length === 0) return { place: "people", words: errorWords("no_readers") };
  return null;
}

/** While a file is held or sent, a stray click must not close the dialog. */
export function mayClose(state: Pick<DialogState, "step" | "mayFinish">): boolean {
  return state.step === "file" || state.step === "done" || state.mayFinish;
}

/** The number of the step that the person sees, from 1 to 3. */
export function stepNumber(step: Step): number {
  if (step === "file") return 1;
  return step === "done" ? 3 : 2;
}

/**
 * The reducer. `adding` is true for a new group. It is false for a newer file
 * of a group that is here, which has no name and no people to ask for.
 */
export function dialogStep(adding: boolean) {
  return function step(state: DialogState, action: DialogAction): DialogState {
    switch (action.type) {
      case "picked":
        return {
          ...state,
          step: "details",
          fileName: action.fileName,
          title: state.titleTouched ? state.title : groupNameFromFile(action.fileName),
          error: null,
          mayFinish: false,
        };
      case "title":
        return { ...state, title: action.value, titleTouched: true, error: null };
      case "people":
        return { ...state, people: action.value, error: null };
      case "named":
        return {
          ...state,
          people: state.people.map((p) => (p.email === action.person.email ? action.person : p)),
        };
      case "keep":
        return { ...state, keep: action.value, error: null };
      case "zone":
        return { ...state, zone: action.value, error: null };
      case "back":
        return { ...state, step: "file", error: null };
      case "send": {
        // A second click does nothing (M3), and a send that can still finish is not sent again.
        if (state.step === "sending" || state.mayFinish) return state;
        const error = adding ? missing(state) : null;
        return error ? { ...state, error } : { ...state, step: "sending", error: null };
      }
      case "refused": {
        if (action.code === "date_order_unknown") return { ...state, step: "date", error: null };
        const place = placeOf(action.code);
        const noFile = place === "file";
        return {
          ...state,
          step: noFile ? "file" : "details",
          fileName: noFile ? null : state.fileName,
          error: {
            place,
            words: errorWords(action.code === "db_busy" ? "file_busy" : action.code, action.names),
          },
          mayFinish: ranOutOfTime(action.code),
        };
      }
      case "sent":
        return {
          ...state,
          step: "done",
          error: null,
          result: {
            counts: action.counts,
            readers: action.chat?.readers ?? [],
            chatId: action.chat?.id ?? null,
          },
        };
    }
  };
}
