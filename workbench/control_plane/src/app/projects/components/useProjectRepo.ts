"use client";

/**
 * Projects · the repository read of one project, held by the page (SF-7a, task
 * 4380). The Manage menu, the command and the Issues filter read this one
 * answer. `lib/githubRepo.ts` holds each rule.
 */

import { useEffect, useRef, useState } from "react";

import type { ProjectRepoRead } from "../lib/githubRepo";
import { readProjectRepo } from "../lib/githubRepoCalls";

export interface ProjectRepoState {
  /** The answer for `targetId`. "loading" until its own answer lands. */
  read: ProjectRepoRead;
  /** The feature is on: a read of this page gave an answer. */
  on: boolean;
}

/**
 * Read the link of `targetId`. A change of `nonce` reads the same project
 * again, and the held answer stays until the new one lands. A first answer
 * that is dark stops the reads, so a dark org asks once.
 */
export function useProjectRepo(targetId: string | null, nonce: number): ProjectRepoState {
  const [held, setHeld] = useState<{ id: string; read: ProjectRepoRead } | null>(null);
  const [on, setOn] = useState(false);
  const everOn = useRef(false);
  const dark = useRef(false);

  useEffect(() => {
    if (!targetId || dark.current) return;
    let cancelled = false;
    void readProjectRepo(targetId).then((read) => {
      if (cancelled) return;
      if (read.state === "ready") {
        everOn.current = true;
        setOn(true);
      } else if (read.state === "dark") {
        if (!everOn.current) dark.current = true;
        setOn(false);
      }
      setHeld({ id: targetId, read });
    });
    return () => {
      cancelled = true;
    };
  }, [targetId, nonce]);

  const read: ProjectRepoRead =
    held && held.id === targetId ? held.read : { state: dark.current ? "dark" : "loading" };
  return { read, on };
}
