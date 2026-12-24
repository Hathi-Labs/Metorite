/**
 * What an assign says on a surface with no Undo of it, such as My tasks and the
 * People dashboard, or null when nobody came into a project (PJM-4).
 */
export function joinedNotice(added?: readonly { subject: string }[] | null): string | null {
  if (!added?.length) return null;
  const who = [...new Set(added.map((a) => a.subject))].join(", ");
  return `Added ${who} to the project. Remove them in Share.`;
}
