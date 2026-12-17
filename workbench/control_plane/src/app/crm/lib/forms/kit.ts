// ── Choose many, a rating, and "show only if" (CRM-FORMS WF-3d, task 6093) ─
//
// The rules of `routes/crm/form_kit.py`, for the editor and the test. The server
// decides what a visitor's answer keeps. `serverParity.test.ts` reads that file.

import type { FormModel } from "./editorState";
import type { FormField, FormFieldType, ShowIf } from "./types";

/** The types of `form_kit.TYPES`. The editor offers them only with `form_kit` of `GET /crm/mode`. */
export const KIT_TYPES: readonly FormFieldType[] = ["multiselect", "rating"];
/** The types of a question that a rule can wait for (`form_kit.SOURCES`). */
export const SOURCE_TYPES: readonly FormFieldType[] = ["select", "multiselect"];
export const SCALE = ["1", "2", "3", "4", "5"] as const;
export const RATING_HINT = "From 1 to 5, where 5 is best.";
export const ALWAYS = "Always";

export const isKit = (type: FormFieldType): boolean => KIT_TYPES.includes(type);
/** Does a question of this type have a list of choices? */
export const hasChoices = (type: FormFieldType): boolean => SOURCE_TYPES.includes(type);

export const choicesOf = (f: Pick<FormField, "options"> | undefined): string[] => [
  ...new Set((f?.options ?? []).map((o) => o.trim()).filter(Boolean)),
];

const nameOf = (f: Pick<FormField, "label">) => f.label.trim() || "a question with no words";

/** The questions that the rule of `key` can wait for: each one before it that has choices. */
export function sourcesFor(fields: readonly FormField[], key: string): FormField[] {
  const at = fields.findIndex((f) => f.key === key);
  return fields.slice(0, Math.max(at, 0)).filter((f) => hasChoices(f.type) && choicesOf(f).length > 0);
}

/** A rule on a question: it starts with the first choice. Null when the question has none. */
export function ruleOn(source: FormField | undefined): ShowIf | null {
  const first = choicesOf(source)[0];
  return source && first ? { key: source.key, is: first } : null;
}

/** What is wrong with the rule of a question, or null (`form_kit.problem`). */
export function ruleProblem(m: Pick<FormModel, "fields" | "routing">, index: number): string | null {
  const field = m.fields[index];
  const rule = field?.show_if;
  if (!rule) return null;
  const name = `"${nameOf(field)}"`;
  const at = m.fields.findIndex((f) => f.key === rule.key);
  const source = m.fields[at];
  if (!source) return `${name} waits for a question that is gone. Pick another one, or show it always.`;
  const said = `"${nameOf(source)}"`;
  if (at >= index) return `${name} waits for ${said}, which comes after it. Move it down, or show it always.`;
  if (!hasChoices(source.type)) return `${name} waits for ${said}, which has no choices now. Pick another one, or show it always.`;
  if (!choicesOf(source).includes(rule.is)) return `${name} waits for the answer "${rule.is}", which ${said} does not offer. Pick another answer.`;
  if (m.routing?.field_key === field.key) return `${name} picks the pipeline, so it must always show.`;
  return null;
}

/** The line under a question that does not always show. */
export function ruleWords(f: FormField, fields: readonly FormField[]): string | null {
  if (!f.show_if) return null;
  const source = fields.find((x) => x.key === f.show_if?.key);
  return `Only if ${source ? `"${nameOf(source)}"` : "a question that is gone"} is "${f.show_if.is}"`;
}

/** The questions that these answers hide. A rule that does not work hides nothing. */
export function hiddenKeys(fields: readonly FormField[], answers: Record<string, unknown>): Set<string> {
  const out = new Set<string>();
  fields.forEach((f, i) => {
    if (!f.show_if || ruleProblem({ fields: fields as FormField[], routing: null }, i)) return;
    const answer = answers[f.show_if.key];
    const shows = Array.isArray(answer) ? answer.includes(f.show_if.is) : answer === f.show_if.is;
    if (!shows || out.has(f.show_if.key)) out.add(f.key);
  });
  return out;
}

/** A change of one word of a choice takes each rule that waits for it along, as `followChoices` of `routing.ts` does. */
export function followRules(before: FormModel, after: FormModel): FormModel {
  let next = after;
  for (const f of after.fields) {
    const was = choicesOf(before.fields.find((x) => x.key === f.key));
    const now = choicesOf(f);
    if (was.length !== now.length) continue;
    const at = was.flatMap((w, i) => (w === now[i] ? [] : [i]));
    if (at.length !== 1 || was.includes(now[at[0]])) continue;
    next = {
      ...next,
      fields: next.fields.map((x) => (x.show_if?.key === f.key && x.show_if.is === was[at[0]] ? { ...x, show_if: { key: f.key, is: now[at[0]] } } : x)),
    };
  }
  return next;
}
