"use client";

/**
 * Ask first, then send one delete (task 5280). The dialog is the shared
 * `ConfirmDialog`. A refusal keeps the dialog open with the words of the server.
 * The words and the request come from `lib/studio/libraryDelete.ts`.
 * A Studio package uses `usePackageDelete`, which reads a preview first.
 */
import { useRef, useState } from "react";

import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { type DeleteCopy, sendDelete } from "@/lib/studio/libraryDelete";

export function useConfirmedDelete(url: string, copy: DeleteCopy, onDeleted: (archived: boolean) => void) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  // A second press in the same frame must not send a second delete. For a
  // Workshop app, the second DELETE removes the app for good.
  const sending = useRef(false);

  const ask = () => { setProblem(null); setOpen(true); };

  async function confirm() {
    if (sending.current) return;
    sending.current = true;
    setBusy(true);
    setProblem(null);
    const end = await sendDelete(url);
    sending.current = false;
    setBusy(false);
    if (end.ok) {
      setOpen(false);
      onDeleted(end.archived);
    } else {
      setProblem(end.message);
    }
  }

  const dialog = (
    <ConfirmDialog
      open={open}
      title={copy.title}
      subject={copy.subject}
      body={copy.body}
      note={copy.note}
      confirmLabel={copy.confirmLabel}
      busy={busy}
      onCancel={() => { if (!busy) { setOpen(false); setProblem(null); } }}
      onConfirm={() => { void confirm(); }}
    >
      {problem ? (
        <p role="alert" className="rounded-md bg-destructive/10 px-2 py-1 text-xs text-destructive">{problem}</p>
      ) : null}
    </ConfirmDialog>
  );
  return { ask, dialog };
}
