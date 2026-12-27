"use client";

import { useEffect } from "react";
import { useToast } from "@/components/ui/Toast";
import { onJoined } from "../lib/joined";

/**
 * Says who an assign or a hand-over added to a project (WS-64 PJM-4). The
 * bridge from the lens to THE toast, as `SyncFailureToast` is for a failure.
 */
export function JoinedToast() {
  const toast = useToast();
  useEffect(
    () => onJoined((title) => void toast.show({ key: "tasks-joined", variant: "success", title })),
    [toast],
  );
  return null;
}
