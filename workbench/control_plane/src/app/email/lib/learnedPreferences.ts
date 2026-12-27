import type { LearnedPattern } from "./types";

/**
 * The note of a learned preference that no draft reads, or null (task 6913).
 *
 * The gateway decides: `applies` is false for a DOMAIN memory of a free mail
 * host. A PREFERENCE row of this kind still feeds the learned writing style,
 * so the note never says that nothing uses it.
 */
export function unusedPreferenceNote(
  p: Pick<LearnedPattern, "applies" | "kind" | "scope_value">,
): string | null {
  if (p.applies !== false) return null;
  const host = p.scope_value || "This domain";
  const note = `Drafts do not use this, because ${host} is a free mail service.`;
  return p.kind === "PREFERENCE" ? `${note} It can still shape your learned writing style.` : note;
}
