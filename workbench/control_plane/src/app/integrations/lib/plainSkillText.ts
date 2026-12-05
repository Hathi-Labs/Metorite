/**
 * Built-in skills: show the words of a skill and hide the work-item ids.
 *
 * The gateway writes each family description for engineers. It may name a
 * board item ("WS-31 CP-13d", "H-229", "task 3112"). A member cannot use an
 * id, so the view removes it and keeps the sentence whole.
 */
const ID_TOKENS: RegExp[] = [
  /\bWS-[A-Za-z0-9]+\b/g,
  /\b[A-Z]{1,6}-\d+[a-z]*\b/g,
  /\b[Tt]ask \d+\b/g,
];

export function plainSkillText(text: string): string {
  let out = text;
  for (const re of ID_TOKENS) out = out.replace(re, "");
  return out
    .replace(/(?:,\s*)+\)/g, ")")
    .replace(/\s*\(\s*[,\s]*\)/g, "")
    .replace(/[ \t]{2,}/g, " ")
    .replace(/\s+([:,.;)])/g, "$1");
}
