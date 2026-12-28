"use client";

import Button from "@/components/ui/Button";
import Icon from "@/components/Icon";
import { useState } from "react";
import { Email } from "../lib/types";
import { useEmailStore, scopeBusy } from "../lib/emailStore";
import { resyncAccount } from "../lib/api";
import { HardResyncDialog } from "./HardResyncDialog";

/**
 * MailboxActions — the sync / mark-as-spam / mailbox-settings cluster.
 *
 * Lives in the email page's desktop top bar (next to the command palette and AI
 * panel toggle). Reads everything it needs from the email store; the caller only
 * has to pass the currently-selected email (for the "mark as spam" action).
 */
export function MailboxActions({ selectedEmail }: { selectedEmail: Email | null }) {
  const store = useEmailStore();
  const { updateEmail, selectedAccountId, syncStatus, viewAll, syncScope } = store;
  // In All inboxes the controls act on each mailbox, never on the hidden
  // selected one (EM-T8d review).
  const status = !viewAll && selectedAccountId ? syncStatus[selectedAccountId] : undefined;
  // "processing" = new mail is in and the server is still applying rules/labels
  // and auto-archiving in the background (H1); keep the button busy, but change
  // the hint so the user knows labels are still landing.
  const processing = status === "processing";
  const syncing = scopeBusy(store);

  // ── Mailbox settings menu (gear) ──
  const [showSettings, setShowSettings] = useState(false);
  const [resyncing, setResyncing] = useState(false);
  const [resyncMsg, setResyncMsg] = useState<string | null>(null);
  // The mailbox that the Hard resync dialog asks about (EM-T6h).
  const [hardFor, setHardFor] = useState<string | null>(null);
  const readAgain = () => {
    // The open mail has a new id when it comes back.
    store.selectEmail(null);
    store.clearEmailSelection();
    void store.refreshAccounts();
    void store.fetchFolders(selectedAccountId ?? undefined);
    void store.fetchEmails();
  };
  const hardStarted = () => {
    setHardFor(null);
    setResyncMsg("Hard resync started. Your mail comes in again, newest first.");
    readAgain();
  };
  const doResync = async () => {
    if (!selectedAccountId || resyncing) return;
    setResyncing(true);
    setResyncMsg(null);
    try {
      const r = await resyncAccount(selectedAccountId);
      setResyncMsg(
        `Resynced — ${r.messages_synced ?? 0} message(s) re-fetched.`
      );
    } catch (e) {
      setResyncMsg((e as Error).message || "Resync failed.");
    } finally {
      setResyncing(false);
    }
  };

  return (
    <div className="flex items-center gap-1">
      <Button variant="ghost" size="icon-sm" radius="keep" layout="" onClick={syncScope} disabled={!selectedAccountId || syncing} title={
          processing
            ? "Processing new mail — applying rules, labels & auto-archive…"
            : "Refresh — sync new mail, drafts & changes from the server"
        } className="rounded">
        <Icon name="RefreshCw" size={15} className={syncing ? "animate-spin" : ""} />
      </Button>

      <Button variant="ghost" size="icon-sm" radius="keep" layout="" onClick={() =>
          selectedEmail && updateEmail(selectedEmail.id, { folder: "junk" })
        } disabled={!selectedEmail} title="Mark as spam" className="rounded">
        <Icon name="AlertTriangle" size={15} />
      </Button>

      {/* Mailbox settings (gear) */}
      <div className="relative">
        <button
          onClick={() => setShowSettings((v) => !v)}
          className={`p-1.5 rounded transition-colors ${
            showSettings
              ? "text-primary bg-primary/10"
              : "text-muted-foreground hover:text-foreground hover:bg-secondary"
          }`}
          title="Mailbox settings"
        >
          <Icon name="Settings2" size={15} />
        </button>
        {showSettings && (
          <>
            <div
              className="fixed inset-0 z-10"
              onClick={() => setShowSettings(false)}
            />
            <div className="absolute right-0 top-full mt-1 z-20 w-64 bg-popover border border-border rounded-lg shadow-xl py-1">
              <div className="px-3 py-1.5 text-[10px] uppercase tracking-wide text-muted-foreground">
                Mailbox
              </div>
              {viewAll ? (
                <div className="px-3 py-1.5 text-[11px] text-muted-foreground">
                  A resync acts on one mailbox. Open that mailbox to resync it.
                </div>
              ) : (<>
              <button
                onClick={doResync}
                disabled={!selectedAccountId || resyncing}
                className="w-full flex items-start gap-2 px-3 py-2 text-left hover:bg-secondary transition-colors disabled:opacity-50"
              >
                {resyncing ? (
                  <Icon name="Loader2" size={13} className="animate-spin mt-0.5 flex-shrink-0" />
                ) : (
                  <Icon name="RotateCw" size={13} className="mt-0.5 flex-shrink-0 text-muted-foreground" />
                )}
                <span>
                  <span className="block text-xs text-foreground">Resync mailbox</span>
                  <span className="block text-[10px] text-muted-foreground">
                    Re-fetch everything from the server (fixes stale data)
                  </span>
                </span>
              </button>
              <button
                onClick={() => {
                  setResyncMsg(null);
                  setHardFor(selectedAccountId);
                }}
                disabled={!selectedAccountId || resyncing}
                className="w-full flex items-start gap-2 px-3 py-2 text-left hover:bg-secondary transition-colors disabled:opacity-50"
              >
                <Icon name="Eraser" size={13} className="mt-0.5 flex-shrink-0 text-muted-foreground" />
                <span>
                  <span className="block text-xs text-foreground">Hard resync</span>
                  <span className="block text-[10px] text-muted-foreground">
                    Delete the stored mail and read it again
                  </span>
                </span>
              </button>
              </>)}
              <button
                onClick={() => {
                  syncScope();
                  setShowSettings(false);
                }}
                disabled={!selectedAccountId || syncing}
                className="w-full flex items-center gap-2 px-3 py-2 text-left hover:bg-secondary transition-colors disabled:opacity-50"
              >
                <Icon name="RefreshCw" size={13} className={`flex-shrink-0 text-muted-foreground ${syncing ? "animate-spin" : ""}`} />
                <span className="text-xs text-foreground">
                  {viewAll ? "Sync new mail of each mailbox now" : "Sync new mail now"}
                </span>
              </button>
              {resyncMsg && (
                <div role="status" className="px-3 py-1.5 text-[10px] text-muted-foreground border-t border-border">
                  {resyncMsg}
                </div>
              )}
            </div>
          </>
        )}
      </div>
      <HardResyncDialog accountId={hardFor} onStarted={hardStarted} onUnclear={readAgain} onClose={() => setHardFor(null)} />
    </div>
  );
}
