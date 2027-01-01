// Task 4965: the one send of an IMAP mail with files.
//
// An IMAP draft holds no file, so the composer is the only place that has the
// files. The send with the undo window (`emailStore.sendEmail`) closes the
// composer first, so a failure or a closed tab lost the mail. This send waits
// for the server, and the composer keeps everything until the answer. The
// three composers call it. Fence: `sendWithFiles.test.ts`.
import { create } from "zustand";
import { sendEmail, type SendEmailParams } from "./api";
import { draftsToDiscard, sendFailureText, type Autosave, type SavedDraft } from "./draftAutosave";
import { useEmailStore } from "./emailStore";

/** The words of a send with no answer. The mail can have left. */
export const SEND_UNCONFIRMED = "Couldn't confirm the send. Check Sent before you send again";

/**
 * Run each save that waits, and wait for the end. A direct send saves no draft
 * of its own, so after a failure the draft holds the last text and Bcc. No
 * save has the session -1, so the drain drops none.
 */
export async function settleSaves(autosave: Autosave): Promise<void> {
  autosave.flush();
  await autosave.drain(-1);
}

/** The drafts that each running send holds. No reply continues them. The thread
 *  shows only the one of a draft card (`card`), because that card sends it. */
export const useSendingDrafts = create<{
  held: readonly { press: object; id: string; card: boolean }[];
}>(() => ({ held: [] }));

/** Record the drafts that the send of `press` holds. An empty list ends it. */
export function holdDrafts(press: object, ids: readonly (string | null)[], card = false): void {
  useSendingDrafts.setState((s) => ({
    held: [
      ...s.held.filter((d) => d.press !== press),
      ...ids.flatMap((id) => (id ? [{ press, id, card }] : [])),
    ],
  }));
}

let failureShown: string | null = null;

/**
 * Show the words of a send that did not go, in one place. A composer on the
 * screen shows its own words, so the banner of the page ends. Else the banner
 * shows them. The store can set that banner before this call.
 */
export function showSendFailure(text: string, onScreen: boolean): void {
  if (onScreen) {
    if (useEmailStore.getState().error === text) useEmailStore.setState({ error: null });
    return;
  }
  failureShown = text;
  useEmailStore.setState({ error: text });
}

/** A new press ends the banner of the press before. */
export function clearSendFailure(): void {
  if (failureShown && useEmailStore.getState().error === failureShown) {
    useEmailStore.setState({ error: null });
  }
  failureShown = null;
}

/** The drafts of the composer that sends. */
export interface SendingComposer {
  autosave: Autosave;
  /** The composer session of the Send press. */
  session: number;
  /** The session and the draft of the composer now. */
  live: () => { session: number; draftId: string | null };
  /** The draft that the last save of the composer wrote. */
  last: () => SavedDraft | null;
  /** The drafts of an old mailbox. It empties only after a send that worked. */
  stale: string[];
}

/**
 * Send the mail now. Resolve after the server took it and each draft of the
 * session went to `discard`.
 *
 * A failure discards nothing and throws the words for the composer. The store
 * shows them too, as `sendDraft` does, because the member can leave the
 * composer while the send runs. An error with no status is a request with no
 * answer, so it never says that nothing was sent.
 */
export async function sendWithFiles(
  params: SendEmailParams,
  composer: SendingComposer,
  discard: (draftId: string) => unknown,
): Promise<void> {
  const at = composer.live();
  const held = at.session === composer.session ? at.draftId : null;
  try {
    await sendEmail(params);
  } catch (err) {
    const status = (err as { status?: unknown } | null)?.status;
    const failure = typeof status === "number" ? err : new Error(SEND_UNCONFIRMED);
    useEmailStore.setState({ error: sendFailureText(failure) });
    throw failure;
  }
  // An edit during the send can have scheduled a save. It goes, and a save
  // that runs settles first, so its draft id is known.
  await composer.autosave.drain(composer.session);
  const stale = composer.stale.splice(0);
  const ids = draftsToDiscard(
    composer.session, composer.live(), composer.last(), held ? [held, ...stale] : stale);
  for (const id of ids) void discard(id);
}
