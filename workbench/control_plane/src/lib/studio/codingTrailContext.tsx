"use client";

/**
 * The React half of the coding trail gate (STU-CHAT, task 5842): the context and the live hook.
 *
 * `codingTrail.ts` holds the pure rules, and a server module may reach it. A server module may not
 * import `createContext`, so the context lives here, in a client file (`fieldCheck.test.ts`, "no
 * createContext outside a client file").
 *
 * Fence: `codingTrail.test.ts`.
 */

import { createContext, useMemo, useSyncExternalStore } from "react";

import { buildThreadPkg, subscribeBuildThreads } from "@/lib/sessions";
import { useStudioCodeFirstOn } from "@/lib/shell/shellPrefs";
import { codingTrailOf, type CodingTrailValue } from "@/lib/studio/codingTrail";

/** Null: a chat that is no build thread, or the fact is off. Main's trail draws. */
export const CodingTrailContext = createContext<CodingTrailValue | null>(null);

/** Live: the coding trail of a chat, or null. Both halves of the gate are live. */
export function useCodingTrail(sessionId: string | null | undefined): CodingTrailValue | null {
  const codeFirst = useStudioCodeFirstOn();
  // Off the fact, the build map is not read: a chat of a member with no code-first org parses no storage.
  const pkg = useSyncExternalStore(
    subscribeBuildThreads,
    () => (codeFirst ? buildThreadPkg(sessionId) : null),
    () => null,
  );
  return useMemo(() => codingTrailOf(codeFirst, pkg), [codeFirst, pkg]);
}
