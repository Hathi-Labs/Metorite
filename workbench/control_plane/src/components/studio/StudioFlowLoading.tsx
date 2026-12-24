"use client";

import { Skeleton } from "@/components/ui/Skeleton";

/**
 * The loading state of the Process flow block (STU-D8).
 *
 * A light module on purpose: `GenerativeUINode` shows it while the graph code loads, so the chat
 * bundle never carries `@xyflow/react` or its style sheet. `FlowStatus` draws the same markup.
 */
export default function StudioFlowLoading() {
  return (
    <div className="space-y-2" aria-busy="true" data-flow-state="loading">
      <Skeleton className="h-6 w-full" />
      <Skeleton className="h-24 w-full" />
    </div>
  );
}
