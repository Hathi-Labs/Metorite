/**
 * Who an assign from My tasks added to a project (WS-64 PJM-4, rule 10).
 *
 * A write of the assignees can make a person a member of a members-only
 * project. The answer then holds `members_added`. The lens has no hook, so it
 * says so here, and `JoinedToast` shows it. These surfaces have no Undo of an
 * assign, so the text names where the member takes the person out again.
 */
import { type JoinedPerson, joinedNotice } from "@/lib/joinedNotice";

type Listener = (message: string) => void;
const listeners = new Set<Listener>();

export function onJoined(listener: Listener): () => void {
  listeners.add(listener);
  return () => void listeners.delete(listener);
}

/** Say who `answer` added. Silent when nobody was added. */
export function announceJoined(answer: unknown): void {
  const added = (answer as { members_added?: JoinedPerson[] } | null)?.members_added;
  const message = joinedNotice(added);
  if (message) for (const tell of listeners) tell(message);
}
