"use client";

/**
 * The History and Share sheets of the one Studio IDE (STU-CF-R2, task 5548).
 *
 * Interaction: History shows the newest change with its Undo, then each version with Restore. Share
 * says who can open the app now, publishes the saved draft through the dialog that lists what changes,
 * and, for a live app, gives the install for the organization.
 *
 * Both use the shared `Modal`. On a desktop it sits at the right, under the bar. On a phone it is a
 * bottom sheet.
 */
import InstallConsent from "@/components/studio/InstallConsent";
import InstallWords from "@/components/studio/InstallWords";
import Button from "@/components/ui/Button";
import Modal from "@/components/ui/Modal";
import { INSTALL_WORDS_ON } from "@/lib/studio/installWordsFlag";
import { OPEN_LIVE_APP } from "@/lib/studio/draftLive";
import { previewHref } from "@/lib/studio/packagePreview";
import { SHARE_ON } from "@/lib/studio/shareFlag";

/** SHARE-3a-2b. One window shares the app, and the live app has it. */
const SHARE_IN_APP = `To share the app, open it and press "Who can use this app".`;

export function HistorySheet({ open, phone, onClose, change, versions }: {
  open: boolean; phone: boolean; onClose: () => void;
  /** The newest change in the draft, with its one-step Undo (`ChangeBar`). */
  change: React.ReactNode;
  /** The versions of the draft (`RevisionsPanel`). */
  versions: React.ReactNode;
}) {
  return (
    <Modal open={open} onClose={onClose} title="History" icon="History" size="md" placement={phone ? "sheet" : "end"}
      closeLabel="Close the history">
      <div className="max-h-[60vh] overflow-y-auto" data-history-sheet>
        {change}
        {versions}
      </div>
    </Modal>
  );
}

export function ShareSheet({ open, phone, onClose, pkg, liveVersion, block, onPublish }: {
  open: boolean; phone: boolean; onClose: () => void; pkg: string; liveVersion: number | null;
  /** Why the draft cannot publish now, or null. */
  block: string | null;
  onPublish: () => void;
}) {
  const live = liveVersion !== null;
  const publishWords = live ? "Publish the changes" : "Publish this app";
  return (
    <Modal open={open} onClose={onClose} title="Share" icon="Share2" size="md" placement={phone ? "sheet" : "end"}
      closeLabel="Close sharing">
      <div className="max-h-[60vh] space-y-3 overflow-y-auto p-4" data-share-sheet>
        <p className="text-sm text-muted-foreground">
          {live
            ? `Version ${liveVersion} is live. Publish again to send your newest changes.`
            : "Only you can open this app now. Publish it, then your team can use it."}
        </p>
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" icon="Rocket" disabled={block !== null} title={block ?? "Publish the saved draft"} onClick={onPublish}>
            {publishWords}
          </Button>
          <Button size="sm" variant="secondary" icon="ExternalLink" href={previewHref(pkg)}>{live ? OPEN_LIVE_APP : "Open app"}</Button>
        </div>
        {block ? <p role="status" className="text-xs text-warning">{block}</p> : null}
        {/* STU-LAND: the plain-words dialog waits for NEXT_PUBLIC_STUDIO_INSTALL_WORDS. Off, the panel of before. */}
        {live && SHARE_ON ? <p className="text-sm text-muted-foreground">{SHARE_IN_APP}</p> : null}
        {live && !SHARE_ON ? (INSTALL_WORDS_ON ? <InstallWords pkg={pkg} scope="org" /> : <InstallConsent pkg={pkg} scope="org" />) : null}
      </div>
    </Modal>
  );
}
