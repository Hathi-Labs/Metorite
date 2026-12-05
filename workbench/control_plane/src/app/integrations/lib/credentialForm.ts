/**
 * The key form: what a save with nothing typed tells the member.
 *
 * A save with every field empty used to post an empty list, refresh the
 * panel and drop to the info view. Now the form stays open and names the
 * fields that wait for a value.
 */
export function emptyFieldNote(
  fields: { key: string; label: string }[],
  values: Record<string, string>,
): string | null {
  if (fields.some((f) => (values[f.key] ?? "").trim())) return null;
  const names = fields.map((f) => f.label).join(", ");
  return names ? `Enter a value first. Missing: ${names}.` : "Enter a value first.";
}
