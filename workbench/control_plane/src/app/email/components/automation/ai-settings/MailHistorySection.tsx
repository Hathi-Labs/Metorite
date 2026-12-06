"use client";

/**
 * "What your AI can read": the door of the mail history in AI settings
 * (WS-17 HIST-3, task 5264, §14.4.5b "Two doors, one dialog").
 *
 * One row for each mailbox of the member whose extend act is on, with the
 * line "Mail history: …" and "Import older mail". Beside them, the two acts
 * that reach older mail: Process past emails and Clean older mail. The
 * section draws nothing while the extend act is off for each mailbox
 * (`useMailHistory`).
 *
 * "Import older mail" opens the same dialog as the mailbox menu of the left
 * rail (`ImportOlderMailDialog`). No second dialog exists.
 */

import { useState } from "react";

import Button from "@/components/ui/Button";
import { extendMailHistory } from "../../../lib/api";
import { useEmailStore } from "../../../lib/emailStore";
import { historyLine } from "../../../lib/mailHistory";
import type { EmailAccount } from "../../../lib/types";
import { ImportOlderMailDialog } from "../../ImportOlderMailDialog";
import { mailboxLabel } from "../../MailboxChip";
import { useMailHistory } from "../../useMailHistory";
import { SectionHeader, SettingCard } from "../ui";

export const MAIL_HISTORY_SECTION = "What your AI can read";

export const MAIL_HISTORY_SECTION_COPY = {
  processPast: "Process past emails",
  processPastBody: "Run your rules over mail that is already here, older mail too.",
  cleanOlder: "Clean older mail",
  cleanOlderBody: "Unsubscribe from old bulk mail and archive it in the Cleaner.",
  importOlder: "Import older mail",
} as const;

export function MailHistorySection({
  accountId,
  onProcessPast,
  onCleanOlder,
}: {
  /** The mailbox in view. Process past emails acts on it. */
  accountId: string | null;
  /** Opens Process past emails for a mailbox. */
  onProcessPast: (account: EmailAccount) => void;
  /** Opens the Cleaner, which holds Clean older mail. */
  onCleanOlder?: () => void;
}) {
  const accounts = useEmailStore((s) => s.accounts);
  const refreshAccounts = useEmailStore((s) => s.refreshAccounts);
  const gate = useMailHistory(accounts);
  const [opened, setOpened] = useState<EmailAccount | null>(null);

  if (!gate.any) return null;
  const now = new Date();
  const shown = accounts.filter((a) => gate.on(a.id));
  const inView = accounts.find((a) => a.id === accountId) ?? null;

  return (
    <div className="space-y-2" data-mail-history-section>
      <SectionHeader>{MAIL_HISTORY_SECTION}</SectionHeader>
      {shown.map((a) => (
        <SettingCard
          key={a.id}
          title={mailboxLabel(a)}
          description={historyLine(a, gate.stats(a.id), now)}
          right={
            <Button variant="secondary" size="sm" icon="History" onClick={() => setOpened(a)}>
              {MAIL_HISTORY_SECTION_COPY.importOlder}
            </Button>
          }
        />
      ))}
      {inView ? (
        <SettingCard
          title={MAIL_HISTORY_SECTION_COPY.processPast}
          description={MAIL_HISTORY_SECTION_COPY.processPastBody}
          right={
            <Button variant="secondary" size="sm" onClick={() => onProcessPast(inView)}>
              {MAIL_HISTORY_SECTION_COPY.processPast}
            </Button>
          }
        />
      ) : null}
      {onCleanOlder ? (
        <SettingCard
          title={MAIL_HISTORY_SECTION_COPY.cleanOlder}
          description={MAIL_HISTORY_SECTION_COPY.cleanOlderBody}
          right={
            <Button variant="secondary" size="sm" onClick={onCleanOlder}>
              {MAIL_HISTORY_SECTION_COPY.cleanOlder}
            </Button>
          }
        />
      ) : null}

      <ImportOlderMailDialog
        account={opened}
        onImport={async () => null}
        onClose={() => setOpened(null)}
        history={
          opened
            ? {
                stats: gate.stats(opened.id),
                onExtend: async (id, body) => {
                  try {
                    await extendMailHistory(id, body);
                  } catch (e) {
                    return e instanceof Error && e.message ? e.message : "The import could not start. Try again.";
                  }
                  await refreshAccounts();
                  return null;
                },
                onProcessPast: (account) => {
                  setOpened(null);
                  onProcessPast(account);
                },
              }
            : null
        }
      />
    </div>
  );
}
