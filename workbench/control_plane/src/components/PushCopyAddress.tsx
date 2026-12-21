"use client";

/**
 * The Copy button under a push failure that names a browser address
 * (`lib/push.ts`, `EnableResult.copy`). A page cannot link to `brave://`, so
 * the member copies the address and pastes it in the address bar.
 */

import { useState } from "react";

import Button from "@/components/ui/Button";

export function CopyAddressView({ state, onCopy }: { state: "idle" | "copied" | "failed"; onCopy: () => void }) {
  return (
    <Button type="button" size="sm" variant="secondary" icon={state === "copied" ? "Check" : "Copy"} onClick={onCopy}>
      {state === "copied" ? "Copied" : state === "failed" ? "Select the address and copy it" : "Copy address"}
    </Button>
  );
}

/** Put `value` on the clipboard. False when the browser refuses. */
export async function copyAddress(value: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(value);
    return true;
  } catch {
    return false;
  }
}

export default function PushCopyAddress({ value }: { value: string }) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");
  return (
    <CopyAddressView
      state={state}
      onCopy={() => void copyAddress(value).then((ok) => setState(ok ? "copied" : "failed"))}
    />
  );
}
