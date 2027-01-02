"use client";

/**
 * `?project=<id>` selects a node, and `&view=plan` opens its Plan view (WS-39
 * EM-4). The link is used ONE time: the page takes both keys out of the address.
 * So a reload or Back never fights a view that the member picked after it.
 */
import { useEffect } from "react";

import { useCachedResource } from "@/lib/useCachedResource";

import { FLAG_KEY, askPlanFlag } from "../lib/milestoneProbe";
import { flatten } from "../lib/tree";

type Roots = Parameters<typeof flatten>[0];

export function useProjectLink(
  projectId: string | null,
  view: string | null,
  roots: Roots,
  onOpen: (node: Roots[number], canvas: "plan" | null) => void,
  onConsume: () => void,
): void {
  // The one read of the flag (`useMilestoneProbe`). It asks only for a Plan link.
  const flag = useCachedResource(projectId && view === "plan" ? FLAG_KEY : null, askPlanFlag);
  useEffect(() => {
    if (!projectId) return;
    const row = flatten(roots).find((e) => e.node.id === projectId);
    if (!row) return; // the tree is still loading; the effect runs again when it lands
    // A Plan link waits for the flag. A failed read opens the project alone.
    if (view === "plan" && !flag.data && !flag.error) return;
    onOpen(row.node, view === "plan" && flag.data?.on ? "plan" : null);
    onConsume();
    // The two calls are the ones of that moment.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId, roots, flag.data, flag.error]);
}
