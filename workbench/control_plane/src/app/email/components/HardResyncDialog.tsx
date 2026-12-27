"use client";

/**
 * The confirm of a Hard resync (EM-T6h, `email_app_master_plan.md` §10.4.7).
 *
 * The gateway owns the words (`hard_resync.confirm_lines`), so this dialog and
 * the chat card say the same. A mailbox that cannot have one now shows its
 * reason, and the confirm button stays off. A refusal of the act itself (a 409)
 * shows its reason here too. Each refusal deleted nothing.
 */

import { useEffect, useState } from "react";

import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { getHardResyncPlan, hardResyncAccount, type HardResyncPlan } from "../lib/api";

/** What the dialog knows of one mailbox. `plan` null means that it still reads. */
interface Asked {
  accountId: string;
  plan: HardResyncPlan | null;
  failure: string | null;
}

export function HardResyncDialog({
  accountId,
  onStarted,
  onClose,
}: {
  /** The mailbox to ask about. `null` closes the dialog. */
  accountId: string | null;
  onStarted: () => void;
  onClose: () => void;
}) {
  const [asked, setAsked] = useState<Asked | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!accountId) return;
    let stale = false;
    const say = (plan: HardResyncPlan | null, failure: string | null) => {
      if (!stale) setAsked({ accountId, plan, failure });
    };
    say(null, null);
    getHardResyncPlan(accountId).then(
      (plan) => say(plan, plan.allowed ? null : plan.reason),
      (e: Error) => say(null, e.message || "Could not read the mailbox. Try again."),
    );
    return () => {
      stale = true;
    };
  }, [accountId]);

  // An answer for another mailbox never shows here.
  const mine = asked && (accountId === null || asked.accountId === accountId) ? asked : null;
  const plan = mine?.plan ?? null;
  const failure = mine?.failure ?? null;
  const body = plan
    ? plan.allowed
      ? plan.lines.join("\n\n")
      : "This mailbox cannot have a Hard resync now."
    : failure
      ? "Could not read what a Hard resync does to this mailbox."
      : "Reading what a Hard resync does to this mailbox…";

  const confirm = async () => {
    if (!accountId || busy) return;
    setBusy(true);
    try {
      await hardResyncAccount(accountId);
      onStarted();
    } catch (e) {
      setAsked({ accountId, plan, failure: (e as Error).message || "The Hard resync did not start. Try again." });
    } finally {
      setBusy(false);
    }
  };

  return (
    <ConfirmDialog
      open={accountId !== null}
      title="Hard resync this mailbox?"
      body={body}
      confirmLabel="Delete and read again"
      icon="Eraser"
      busy={busy}
      confirmDisabled={!plan?.allowed}
      defaultFocus="cancel"
      onConfirm={() => void confirm()}
      onCancel={() => {
        if (!busy) onClose();
      }}
    >
      {failure ? (
        <p role="alert" className="break-words text-xs text-destructive">
          {failure}
        </p>
      ) : null}
    </ConfirmDialog>
  );
}
