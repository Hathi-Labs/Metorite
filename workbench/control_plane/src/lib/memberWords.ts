/**
 * The word a member reads for a group of tasks (WS-39 EM-3,
 * `project_management_app.md` §13.10.4 rule 5).
 *
 * The store, the wire and the code keep the word "epic". A person reads
 * "Milestone" where `PROJECTS_PLAN_VIEW_ORGS` is on, and "epic" as before
 * where it is off. This file is the ONE place that decides it. No other file
 * writes either word in a string that a person reads.
 *
 * Fence: `memberWords.test.ts`.
 */

export interface MemberWord {
  /** "milestone" or "epic". */
  noun: string;
  /** "Milestone" or "Epic". */
  Noun: string;
  /** "milestones" or "epics". */
  nouns: string;
  /** "a milestone" or "an epic". */
  a: string;
}

const ON: MemberWord = { noun: "milestone", Noun: "Milestone", nouns: "milestones", a: "a milestone" };
const OFF: MemberWord = { noun: "epic", Noun: "Epic", nouns: "epics", a: "an epic" };

export function milestoneWord(on: boolean): MemberWord {
  return on ? ON : OFF;
}

/**
 * A fixed text of the code that says "epic", in the word of the flag. The
 * gateway has the same rule (`core.epic_words`). Give it text of the code
 * only, never text that a person wrote. With the flag off it returns the text
 * unchanged.
 */
export function memberText(text: string, on: boolean): string {
  if (!on) return text;
  return text.replace(/\b(?:(an) )?(epic)(s?)\b/gi, (_m, article: string, noun: string, s: string) => {
    const capital = noun[0] === "E";
    const word = `${capital ? "Milestone" : "milestone"}${s}`;
    if (!article) return word;
    return `${article[0] === "A" ? "A" : "a"} ${word}`;
  });
}
