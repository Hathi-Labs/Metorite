"use client";

/**
 * Projects · the members read of one project, held by the page (WS-64 PJM-2).
 *
 * The Share button and the Members dialog read this one answer. A write in the
 * dialog puts the new answer back with `put`, so the faces change at once.
 *
 * It reads again when the project changes, when `version` changes (the page read
 * its tree again, or the dialog opened), and on `reload` after a failed write. The
 * answer of before stays on screen meanwhile. A read that fails gives `error`,
 * and the dialog then offers Try again.
 */

import { useCallback, useEffect, useState } from "react";

import { projectsApi } from "../lib/api";
import type { MembersRead } from "../lib/projectMembers";

export interface ProjectMembersState {
  /** The answer for the project on screen, or null until it lands. */
  read: MembersRead | null;
  /** Why the last read failed, or null. */
  error: string | null;
  put: (projectId: string, next: MembersRead) => void;
  reload: () => void;
}

interface Held {
  id: string;
  read: MembersRead | null;
  error: string | null;
}

export function useProjectMembers(projectId: string | null, version = ""): ProjectMembersState {
  const [held, setHeld] = useState<Held | null>(null);
  const [again, setAgain] = useState(0);
  const put = useCallback(
    (id: string, read: MembersRead) => setHeld({ id, read, error: null }),
    [],
  );
  const reload = useCallback(() => {
    // The error goes at once, so Try again shows the wait.
    setHeld((old) => (old?.error ? { ...old, error: null } : old));
    setAgain((n) => n + 1);
  }, []);

  useEffect(() => {
    if (!projectId) return;
    let live = true;
    projectsApi
      .members(projectId)
      .then((read) => live && put(projectId, read))
      .catch(
        (e: unknown) =>
          live &&
          // A good answer stays: a dialog in use must not go blank.
          setHeld((old) => ({
            id: projectId,
            read: old?.id === projectId ? old.read : null,
            error: e instanceof Error ? e.message : String(e),
          })),
      );
    return () => {
      live = false;
    };
  }, [projectId, version, again, put]);

  const mine = held && held.id === projectId ? held : null;
  return { read: mine?.read ?? null, error: mine?.error ?? null, put, reload };
}
