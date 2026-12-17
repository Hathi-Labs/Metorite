"use client";

/**
 * Team chats (TC-4, `project-docs/specs/team_chats.md` §7.5 and §8).
 *
 * The layout draws the list and the open group, and the two pages under it
 * draw nothing. So the list keeps its place when the person opens another
 * group. `useSearchParams` needs the `Suspense`, or the build fails.
 */

import { Suspense, type ReactNode } from "react";

import TeamChats from "./components/TeamChats";

export default function TeamChatsLayout({ children }: { children: ReactNode }) {
  return (
    <Suspense fallback={null}>
      <TeamChats />
      {children}
    </Suspense>
  );
}
