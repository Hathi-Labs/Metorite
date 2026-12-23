"use client";

/**
 * Projects · the members read of one project, held by the page (WS-64 PJM-2).
 *
 * The Share button and the Members dialog read this one answer. A write in the
 * dialog puts the new answer back with `put`, so the faces change at once. A
 * read that fails gives null, and the page then draws no Share button.
 */

import { useCallback, useEffect, useState } from "react";

import { projectsApi } from "../lib/api";
import type { MembersRead } from "../lib/projectMembers";

export interface ProjectMembersState {
  /** The answer for the project on screen, or null until it lands. */
  read: MembersRead | null;
  put: (projectId: string, next: MembersRead) => void;
}

export function useProjectMembers(projectId: string | null): ProjectMembersState {
  const [held, setHeld] = useState<{ id: string; read: MembersRead } | null>(null);
  const put = useCallback((id: string, read: MembersRead) => setHeld({ id, read }), []);

  useEffect(() => {
    if (!projectId) return;
    let live = true;
    projectsApi
      .members(projectId)
      .then((read) => live && put(projectId, read))
      .catch(() => live && setHeld(null));
    return () => {
      live = false;
    };
  }, [projectId, put]);

  return { read: held && held.id === projectId ? held.read : null, put };
}
