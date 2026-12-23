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
  } | null;
}

/** One sentence for each part that failed, with the next step. Empty when
 *  the whole Fix worked. */
export function fixProblems(res: FixAnswer, typed: string): string[] {
  const out: string[] = [];
  if (res.status_correction?.label_changed === false)
    out.push("The label did not change. Send the correction again.");
  if (res.lesson_saved === false)
    out.push(
      typed.trim()
        ? "Your explanation was not saved. Send it again."
        : "The rest of your correction was not saved. Send it again.",
    );
  return out;
}
