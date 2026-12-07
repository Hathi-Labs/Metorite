/**
 * The build threads of the assistant dock (STU-CF-R2, owner 2026-12-07: "The AI Studio chat should
 * be only for building that app, and separate from the regular chat").
 *
 * Pure rules, so a test reaches them with no DOM. The dock (`AssistantDock.tsx`) applies them:
 * which chats its list shows, which thread it opens for an app, and what its header reads. The
 * store half is `setAssistantBuild` in `assistant.ts`, and the link of an app to its threads is
 * `buildThreadsOf` in `lib/sessions.ts`.
 *
 * Fence: `buildThreads.test.ts`.
 */

import type { ChatSession } from "@/lib/sessions";
import type { StudioBuild } from "@/lib/shell/assistant";

/** The header of the dock while it builds an app. */
export function buildTitle(name: string): string {
  const clean = name.replace(/[«»]/g, "").replace(/\s+/g, " ").trim();
  return clean ? `Building · ${clean}` : "Building";
}

/**
 * The chats that the dock lists. While it builds an app, only the build threads of that app. Any
 * other time, every chat EXCEPT the build threads of any app, so a build never shows in the regular chat.
 */
export function visibleSessions(
  sessions: readonly ChatSession[],
  build: StudioBuild | null | undefined,
  threads: { of: readonly string[]; all: ReadonlySet<string> },
): ChatSession[] {
  if (build) {
    const mine = new Set(threads.of);
    return sessions.filter((s) => mine.has(s.id));
  }
  return sessions.filter((s) => !threads.all.has(s.id));
}

/**
 * The build thread to reopen for an app: the newest of the member's own threads that is not
 * archived. No age rule: a build thread is the app's own history, so it is never "stale". Null
 * means none, and the dock starts the first one.
 */
export function pickBuildThread(sessions: readonly ChatSession[], ids: readonly string[]): ChatSession | null {
  const mine = new Set(ids);
  const found = sessions
    .filter((s) => mine.has(s.id) && !s.archivedAt && s.isOwner !== false)
    .sort((a, b) => (Date.parse(b.updatedAt) || 0) - (Date.parse(a.updatedAt) || 0));
  return found[0] ?? null;
}
