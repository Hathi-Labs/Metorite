"use client";

/**
 * "Link a CRM record" on the card of a task (CRX 8a, task 6141).
 *
 * Interaction: a member types a few letters of a customer and picks the deal. The
 * deal shows in the Links of the task, and the task shows on the deal.
 */

import Button from "@/components/ui/Button";
import SearchPicker from "@/components/ui/SearchPicker";
import { corePickFailed } from "@/lib/studio/corePick";

import { hitHref, searchRecords } from "../lib/crmRecordPick";

export function CrmRecordPicker({ onPick, onCancel }: { onPick: (url: string) => void; onCancel: () => void }) {
  return (
    <div className="flex items-start gap-1">
      <div className="min-w-0 flex-1">
        <SearchPicker
          label="CRM record"
          aria-label="Search for a CRM record"
          placeholder="Search leads, deals, contacts and companies…"
          search={searchRecords}
          icon="Handshake"
          value={null}
          onChange={(hit) => hit && onPick(hitHref(hit.id))}
          errorText={corePickFailed}
          autoFocus
        />
      </div>
      <Button variant="ghost" size="sm" onClick={onCancel}>
        Cancel
      </Button>
    </div>
  );
}
