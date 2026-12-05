"use client";

/**
 * "Import older mail" of a connected IMAP mailbox (task 5225, §10.4.18 of
 * `project-docs/specs/email_app_master_plan.md`).
 *
 * Reached from the mailbox menu in the left rail. It draws the same range step
 * as the connect flow (`ImportRangeStep`), with 1 to 6 months. The gateway
 * keeps the mail that is here, runs the first import again to the new range,
 * and the sync banner draws its progress.
 */

import { useState } from "react";

import Modal from "@/components/ui/Modal";
import {
  IMPORT_OLDER_CHOICES,
  IMPORT_OLDER_DEFAULT_MONTHS,
  IMPORT_OLDER_LABEL,
  importOlderCopy,
} from "../lib/connect";
import type { EmailAccount } from "../lib/types";
import { ImportRangeStep } from "./ImportRangeStep";

interface ImportOlderMailProps {
  /** The IMAP mailbox. `null` closes the dialog. */
  account: EmailAccount | null;
  /** Starts the import and resolves to null, or to the reason of a refusal. */
  onImport: (id: string, months: number) => Promise<string | null>;
  onClose: () => void;
}

export function ImportOlderMailDialog({ account, onImport, onClose }: ImportOlderMailProps) {
  if (!account) return null;
  // Keyed on the id: another mailbox mounts a fresh form.
  return <ImportOlderMailForm key={account.id} account={account} onImport={onImport} onClose={onClose} />;
}

function ImportOlderMailForm({
  account,
  onImport,
  onClose,
}: ImportOlderMailProps & { account: EmailAccount }) {
  const [months, setMonths] = useState(IMPORT_OLDER_DEFAULT_MONTHS);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);

  const start = async () => {
    if (busy) return;
    setBusy(true);
    setFailure(null);
    const refused = await onImport(account.id, months);
    setBusy(false);
    if (refused) setFailure(refused);
    else onClose();
  };

  return (
    <Modal
      open
      onClose={() => (busy ? undefined : onClose())}
      title={IMPORT_OLDER_LABEL}
      description={account.emailAddress}
      icon="Mail"
      size="sm"
    >
      <div className="space-y-3 p-4">
        <ImportRangeStep
          provider="imap"
          months={months}
          onChange={setMonths}
          onBack={onClose}
          onContinue={() => void start()}
          copy={importOlderCopy()}
          choices={IMPORT_OLDER_CHOICES}
          busy={busy}
        />
        {failure ? (
          <p role="alert" className="text-xs text-destructive">
            {failure}
          </p>
        ) : null}
      </div>
    </Modal>
  );
}
