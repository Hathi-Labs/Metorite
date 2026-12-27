// What a Fix did NOT do, in the words of the dialog (WS-17 EM-T4a-3 PR 3).
// The thread status can be saved while a later step fails, so the dialog shows
// this beside its success line, and it keeps the text that the member typed.

/** The part of the answer of `POST /email/rules/feedback` that this reads. */
export interface FixAnswer {
  /** Only sent as `false`: the rest of the correction was not saved. */
  lesson_saved?: boolean;
  status_correction?: {
    /** Only sent as `false`: the thread still has its old label. */
    label_changed?: boolean;
    /** Why it did not change. Absent when the gateway does not know. */
    label_problem?: "sign_in" | "busy";
    /** Only sent as `true`, with `busy`: the gateway sets the label later. */
    label_later?: boolean;
  } | null;
}

/** Why the label did not change, and the next step. The words for a refused
 *  sign-in are the ones of the reconnect banner (`reconnectBanner.ts`): a second
 *  send would fail in the same way. *later* promises no success, because the
 *  late step can fail too. */
function labelProblem(
  why: "sign_in" | "busy" | undefined,
  later: boolean,
): string {
  if (why === "sign_in")
    return "The label did not change. This mailbox needs a new sign-in. Reconnect to sign in again.";
  if (why === "busy" && later)
    return "The status is saved. Other work was using this thread, so the label follows in about a minute. If the old label stays, send the correction again.";
  if (why === "busy")
    return "The label did not change, because other work was using this thread. Send the correction again.";
  return "The label did not change. Send the correction again.";
}

/** One sentence for each part that failed, with the next step. Empty when
 *  the whole Fix worked. */
export function fixProblems(res: FixAnswer, typed: string): string[] {
  const out: string[] = [];
  if (res.status_correction?.label_changed === false)
    out.push(
      labelProblem(
        res.status_correction.label_problem,
        res.status_correction.label_later === true,
      ),
    );
  if (res.lesson_saved === false)
    out.push(
      typed.trim()
        ? "Your explanation was not saved. Send it again."
        : "The rest of your correction was not saved. Send it again.",
    );
  return out;
}
