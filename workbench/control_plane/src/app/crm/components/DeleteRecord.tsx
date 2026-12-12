"use client";

/**
 * The delete of a lead, a deal, a contact or a company, with its Undo (CRX 6d,
 * task 6114, crm_complete.md §12).
 *
 * The page mounts it while `CRM_RECYCLE_BIN_ORGS` gives the company a Recycle
 * bin. It asks once, deletes, and shows a toast. "Undo" puts the record back.
 */

import { useEffect, useRef, useState } from "react";

import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { useToast } from "@/components/ui/Toast";
import { failureWords } from "@/lib/failureWords";

import { deleteRecord, TRY_AGAIN } from "../lib/api";
import { deleteCopy, putBack, wakeCrm } from "../lib/recycle";
import type { EntitySlug } from "../lib/types";
import { ENTITY_NOUN } from "../lib/views";

export type DeleteAsk = { entity: EntitySlug; id: string; title: string };

export default function DeleteRecord({
  ask,
  onCancel,
  onDeleted,
  onChanged,
}: {
  /** The record to delete, or null while the dialog is closed. */
  ask: DeleteAsk | null;
  onCancel: () => void;
  /** It is gone: close its page. */
  onDeleted: () => void;
  /** A record went or came back: read the list again. */
  onChanged: () => void;
}) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  // The Undo runs later, so it calls the reload of that moment.
  const changed = useRef(onChanged);
  useEffect(() => {
    changed.current = onChanged;
  });
  const copy = deleteCopy(ask?.entity ?? "leads");

  const wake = () => {
    wakeCrm();
    changed.current();
  };
  const undo = async (entry: string, key: string) => {
    toast.show({ key, variant: "loading", title: "Putting it back…" });
    try {
      const done = await putBack(entry);
      wake();
      toast.show({
        key,
        variant: "success",
        title: `${done.title} is back.`,
        description: done.said.join(" ") || undefined,
      });
    } catch (error) {
      toast.show({
        key,
        variant: "error",
        title: failureWords(error, TRY_AGAIN),
        action: { label: "Try again", onClick: () => void undo(entry, key) },
      });
    }
  };
  const run = async () => {
    if (!ask || busy) return;
    const key = `crm-delete:${ask.id}`;
    const { entity, title } = ask;
    setBusy(true);
    try {
      const done = await deleteRecord(entity, ask.id);
      const entry = done.recycle_id;
      onDeleted();
      wake();
      toast.show({
        key,
        variant: "success",
        title: `${ENTITY_NOUN[entity]} deleted: ${title}`,
        description: entry ? undefined : "It was too large for the Recycle bin.",
        timeout: 10_000,
        action: entry ? { label: "Undo", onClick: () => void undo(entry, key) } : undefined,
      });
    } catch (error) {
      onCancel();
      toast.show({ key, variant: "error", title: failureWords(error, TRY_AGAIN) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <ConfirmDialog
      open={ask !== null}
      title={copy.title}
      subject={ask?.title}
      body={copy.body}
      confirmLabel={copy.confirm}
      busy={busy}
      onConfirm={() => void run()}
      onCancel={() => {
        if (!busy) onCancel();
      }}
    />
  );
}
