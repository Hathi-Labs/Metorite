"use client";

/**
 * The line of the form editor when the form changed elsewhere, such as by the
 * chat, and the member has edits that are not saved (CRM-M10 WF-6a). Nothing
 * is lost until the member picks. `lib/forms/followServer.ts` decides when.
 */

import Button from "@/components/ui/Button";

export const NEWER_WORDS = "This form changed while you were editing it. Your edits are still here.";

export default function NewerVersionNotice({ onShow, onKeep }: { onShow: () => void; onKeep: () => void }) {
  return (
    <div role="status" data-forms-newer="" className="flex flex-wrap items-center gap-2 border-b border-border px-4 py-1.5">
      <p className="min-w-0 flex-1 basis-48 text-xs text-foreground">{NEWER_WORDS}</p>
      <Button variant="secondary" size="sm" onClick={onShow}>
        Show the new version
      </Button>
      <Button variant="ghost" size="sm" onClick={onKeep}>
        Keep mine
      </Button>
    </div>
  );
}
