import { personDisplayName } from "@/lib/personName";

/** A person that an assign added to a project, as the server names them. */
export interface JoinedPerson {
  subject: string;
  name?: string | null;
}

/** The added people for a message, each once and by name (PJM-8). */
export function joinedNames(added: readonly JoinedPerson[]): string {
  const bySubject = new Map(added.map((a) => [a.subject, personDisplayName(a.name, a.subject)]));
  return [...bySubject.values()].join(", ");
}

/**
 * What an assign says on a surface with no Undo of it, such as My tasks and the
 * People dashboard, or null when nobody came into a project (PJM-4).
 */
export function joinedNotice(added?: readonly JoinedPerson[] | null): string | null {
  if (!added?.length) return null;
  return `Added ${joinedNames(added)} to the project. Remove them in Share.`;
}
