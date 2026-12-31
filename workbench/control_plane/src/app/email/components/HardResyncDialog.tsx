"use client";

/**
 * The confirm of a Hard resync (EM-T6h, `email_app_master_plan.md` §10.4.7).
 *
 * The gateway owns the words (`hard_resync.confirm_lines`), so this dialog and
 * the chat card say the same. A mailbox that cannot have one now shows its
 * reason, and the confirm button stays off. A refusal of the act itself (a 409)
 * shows its reason here too. A refusal deleted nothing. A lost answer is no
 * refusal: the gateway can still run the act, so the dialog says so, turns the
 * button off, and the page reads the mailbox again.
 */

import { useEffect, useState } from "react";

import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { getHardResyncPlan, hardResyncAccount, type HardResyncPlan } from "../lib/api";

/** What the dialog knows of one mailbox. `plan` null means that it still reads. */
interface Asked {
  accountId: string;
  plan: HardResyncPlan | null;
  failure: string | null;
  /** The act went out, and no clear answer came back. */
  unclear?: boolean;
}

/** The words of a failed act. The gateway goes on after a 5xx of the proxy or
 *  a lost connection, so only a 4xx says that the act did not run. */
export function hardResyncFailure(e: unknown): { message: string; unclear: boolean } {
  const err = e as Error & { status?: number };
  if (!err.status || err.status >= 500) {
    return { message: "It can still run. Look at the mailbox before you try again.", unclear: true };
  }
  return { message: err.message || "The Hard resync did not start. Try again.", unclear: false };
}

/** The words of the dialog, and whether the member can say yes. It says yes
 *  only on the lines of the gateway, never on words of its own. */
export function hardResyncWords(
  plan: HardResyncPlan | null,
  failure: string | null,
  unclear = false,
): { body: string; canConfirm: boolean } {
  if (unclear) return { body: "The Hard resync gave no clear answer.", canConfirm: false };
  if (plan?.allowed && plan.lines.length > 0) return { body: plan.lines.join("\n\n"), canConfirm: true };
  if (plan) return { body: "This mailbox cannot have a Hard resync now.", canConfirm: false };
  if (failure) return { body: "Could not read what a Hard resync does to this mailbox.", canConfirm: false };
  return { body: "Reading what a Hard resync does to this mailbox…", canConfirm: false };
}

export function HardResyncDialog({
  accountId,
  onStarted,
  onUnclear,
  onClose,
}: {
  /** The mailbox to ask about. `null` closes the dialog. */
  accountId: string | null;
  onStarted: () => void;
  /** The act went out, and nobody knows whether it ran. */
  onUnclear: () => void;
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
  const { body, canConfirm } = hardResyncWords(plan, failure, mine?.unclear);

  const confirm = async () => {
    if (!accountId || busy) return;
    setBusy(true);
    try {
      await hardResyncAccount(accountId);
      onStarted();
    } catch (e) {
      const failed = hardResyncFailure(e);
      setAsked({ accountId, plan, failure: failed.message, unclear: failed.unclear });
      if (failed.unclear) onUnclear();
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
      confirmDisabled={!canConfirm}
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
