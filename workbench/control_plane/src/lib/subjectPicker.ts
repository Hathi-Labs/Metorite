// ── The subject picker, pure (KB-2r1, task 836) ─────────────────────────────
//
// The rules of the one picker of teams and people. Integrations "Who can use"
// (ACC-2) built it, and Knowledge "Who can see" (KB-2r1) uses it too. The
// component is `components/SubjectPicker.tsx`. Do not add a second picker of
// teams and people: extend this one.

/** One row of the picker. `value` is what a save sends. */
export interface PickOption {
  value: string;
  label: string;
  hint: string;
}

/** The rows whose label, value or hint holds the typed words. */
export function filterChoices(options: readonly PickOption[], query: string): PickOption[] {
  const q = query.trim().toLowerCase();
  if (!q) return [...options];
  return options.filter((o) => `${o.label} ${o.value} ${o.hint}`.toLowerCase().includes(q));
}
