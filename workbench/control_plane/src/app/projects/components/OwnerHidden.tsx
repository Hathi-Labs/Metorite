"use client";

/**
 * Projects · a type, a tag or a field of a space or project that the member
 * cannot see (task 6484). The three managers draw the same mark on the row
 * and the same line under the list. The line is there because a tooltip does
 * not reach a touch screen or a disabled control.
 */

import Badge from "@/components/ui/Badge";

import { OWNER_HIDDEN_NOTE, type VocabOwner, ownerHidden } from "../lib/vocabOwner";

/** The mark on one row, or nothing. */
export function OwnerHiddenBadge({ row }: { row: VocabOwner }) {
  return ownerHidden(row) ? <Badge title={OWNER_HIDDEN_NOTE}>Locked</Badge> : null;
}

/** The line under a list that holds at least one such row, or nothing. */
export function OwnerHiddenNote({ rows }: { rows: readonly VocabOwner[] }) {
  if (!rows.some(ownerHidden)) return null;
  return (
    <p className="mt-2 text-[11px] text-muted-foreground">
      Locked: {OWNER_HIDDEN_NOTE.charAt(0).toLowerCase() + OWNER_HIDDEN_NOTE.slice(1)}
    </p>
  );
}
