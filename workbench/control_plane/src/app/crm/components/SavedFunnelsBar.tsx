"use client";

/**
 * The saved funnels of the Funnel screen (CRX 5e): the chips, the save controls
 * and "Pin to CRM Home". The chips are the shared `ViewChips`, so a saved funnel
 * is named, shared and deleted as each saved view.
 *
 * Interaction: a member saves the funnel on show with a name, and its chip
 * appears. A press of a chip puts each choice back. A press of "Pin to CRM Home"
 * puts the funnel on the member's CRM Home as a tile.
 */

import { useState } from "react";

import Button from "@/components/ui/Button";
import { useToast } from "@/components/ui/Toast";
import { useViewMode } from "@/components/ViewModeProvider";
import ViewChips from "@/components/ViewChips";
import { useAppHomeOn } from "@/lib/shell/shellPrefs";

import * as api from "../lib/api";
import { CrmError } from "../lib/api";
import { funnelDirty, type FunnelChoices, type SavedFunnel } from "../lib/savedFunnels";
import { invalidateViews } from "../lib/useSavedViews";

export default function SavedFunnelsBar({
  funnels,
  active,
  screen,
  isAdmin,
  me,
  onOpen,
  onSaved,
  onReset,
}: {
  funnels: SavedFunnel[];
  active: SavedFunnel | null;
  /** The choices on the screen. Null while there is no funnel to save. */
  screen: FunnelChoices | null;
  isAdmin: boolean;
  me: string | null;
  /** Open a saved funnel, or the standard one with null. */
  onOpen: (id: string | null) => void;
  /** A funnel that was made or updated, or null for one that was deleted. */
  onSaved: (funnel: SavedFunnel | null) => void;
  onReset: () => void;
}) {
  const { isMobile } = useViewMode();
  const toast = useToast();
  const appHome = useAppHomeOn();
  const [busy, setBusy] = useState(false);

  async function run(act: () => Promise<void>, fallback: string, done?: string) {
    setBusy(true);
    try {
      await act();
      invalidateViews();
      if (done) toast.show({ key: "crm-funnel", variant: "success", title: done });
    } catch (err) {
      toast.show({
        key: "crm-funnel", variant: "error", title: fallback,
        description: err instanceof CrmError ? err.message : undefined,
      });
    } finally {
      setBusy(false);
    }
  }

  const pin = active && appHome ? (
    <Button
      variant="ghost"
      size="sm"
      icon={active.pinned ? "PinOff" : "Pin"}
      title={active.pinned ? "Unpin from CRM Home" : "Pin to CRM Home"}
      aria-label={active.pinned ? "Unpin from CRM Home" : "Pin to CRM Home"}
      loading={busy}
      onClick={() =>
        void run(
          async () => void (await (active.pinned ? api.unpinFunnel(active.id) : api.pinFunnel(active.id))),
          active.pinned ? "The funnel was not unpinned." : "The funnel was not pinned.",
          active.pinned ? `“${active.name}” is off your CRM Home.` : `“${active.name}” is on your CRM Home.`,
        )
      }
    >
      <span className="hidden sm:inline">{active.pinned ? "Unpin" : "Pin"}</span>
    </Button>
  ) : null;

  return (
    <div className="-mx-4 -mt-4 mb-4 sm:-mx-5 sm:-mt-5" data-crm-saved-funnels="">
      <ViewChips<SavedFunnel>
        noun="funnel"
        controlsOutside={!isMobile}
        allLabel="Standard funnel"
        stripLabel="Saved funnels"
        views={funnels}
        activeId={active?.id ?? null}
        dirty={funnelDirty(active, screen)}
        isAdmin={isAdmin}
        me={me}
        busy={busy}
        onSelect={(f) => onOpen(f?.id ?? null)}
        onSave={async (name, shared) => {
          if (!screen) return;
          await run(async () => {
            const made = await api.createFunnel(name, shared, screen);
            onSaved(made);
            onOpen(made.id);
          }, "The funnel was not saved.");
        }}
        onUpdate={async () => {
          if (!active || !screen) return;
          await run(async () => onSaved(await api.patchFunnel(active.id, { filters: screen })), "The funnel was not updated.");
        }}
        onReset={onReset}
        onRename={(f, name) => run(async () => void (await api.patchFunnel(f.id, { name })), "The funnel was not renamed.")}
        onShare={(f) => run(async () => void (await api.patchFunnel(f.id, { shared: !f.shared })), "The funnel was not changed.")}
        onDelete={(f) =>
          run(async () => {
            await api.deleteView(f.id);
            onSaved(null);
            if (active?.id === f.id) onOpen(null);
          }, "The funnel was not deleted.")
        }
        deleteCopy={(f) => ({
          title: `Delete “${f.name}”?`,
          body: f.shared
            ? "It goes for each member, and off each CRM Home that shows it. No lead and no deal changes."
            : "It goes, and off your CRM Home too. No lead and no deal changes.",
        })}
        trailing={pin}
      />
    </div>
  );
}
