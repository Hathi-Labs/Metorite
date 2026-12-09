/**
 * The toast hook of the studio kit (STU-CF-R3, task 5554). The hook of the app returns
 * `{ show, promise, dismiss, dismissAll }`. A screen of Mira writes the shadcn form instead,
 * `const { toast } = useToast()`, and calls `toast({ title, description, variant })` or
 * `toast("Saved")`. Eight of nine reference apps did, and each call threw. This hook keeps every
 * method of the app hook and adds `toast`.
 */
import { useMemo } from "react";

import { useToast as useAppToast } from "@/components/ui/Toast";
import type { ToastApi } from "@/components/ui/Toast";

/** What `toast()` takes: a text, or `{ title, description, variant }`. `"destructive"` and `"error"` raise an error toast. */
export type ToastCall = string | { title?: string; description?: string; variant?: string; key?: string };

export interface KitToastApi extends ToastApi {
  /**
   * Show a toast. `toast("Saved")` or `toast({ title: "Saved", description: "…", variant: "destructive" })`.
   * `variant: "destructive"` (or "error") draws an error toast. Any other variant draws a success toast.
   */
  toast: (call: ToastCall) => string;
}

/** The toast API of the app plus `toast()`. */
export function useToast(): KitToastApi {
  const api = useAppToast();
  return useMemo(
    () => ({
      ...api,
      toast: (call: ToastCall): string => {
        const spec = typeof call === "string" ? { title: call } : call ?? {};
        const failed = spec.variant === "destructive" || spec.variant === "error";
        const title = spec.title ?? spec.description ?? "";
        return api.show({
          key: spec.key,
          variant: failed ? "error" : "success",
          title,
          description: spec.title !== undefined ? spec.description : undefined,
        });
      },
    }),
    [api],
  );
}
