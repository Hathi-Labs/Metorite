"use client";

/**
 * The saved-view strip above a Studio list (STU-AF-10b-2, `ai_studio.md` AF-10b row).
 *
 * It draws no strip of its own. It wires the shared `ViewChips` to the Studio views door
 * (`lib/studio/savedViewsDoor.ts`) through the shared read `useScopedViews`, as `CrmViewBar` does
 * for the CRM. The cache prefix is `studio-views:`. A chat write of a view raises the `studio`
 * event, and `useLiveRefresh` reads the list again.
 *
 * - A private view shows to its owner. A shared view shows to every member who opens the app.
 * - Only the package owner sees Share, and a share shows `SHARE_NOTE` first.
 * - A viewer whose roles hide a field of a shared view sees "n conditions do not apply to you".
 * - The owner reads a note too when a filter of the view is on a field that is sensitive or gone (SHARE-2c-2).
 * - A filter on a sensitive field is never in a saved view, and the strip says so before a save.
 * - A view with a part that this list cannot show says so, and "Update view" refuses to drop it.
 *
 * The URL keeps the list state. A view writes its filter, search, sort and layout into the page
 * state (`withSavedView`). The chip in effect is the view that the member picked here, or else the
 * view that the screen equals by the strict rule of `autoViewId`, so a reload marks the same chip.
 * The parent keys the strip by `studioStripKey`, so a pick never outlives its page or tab.
 */
import { useMemo, useState } from "react";

import ViewChips from "@/components/ViewChips";
import { useToast } from "@/components/ui/Toast";
import { useLiveRefresh } from "@/lib/liveRefresh";
import { viewById } from "@/lib/savedViews";
import { invalidateViews, useScopedViews } from "@/lib/savedViews/useScopedViews";
import type { PageState } from "@/lib/studio/pageState";
import {
  SHARE_NOTE, autoViewId, defaultListState, droppedNote, listDirty, stateToSpec, studioDeleteCopy,
  unsavedNote, unshownNote, unshownParts, updateRefusal, withSavedView, type FieldLike, type StudioSavedView,
} from "@/lib/studio/savedViewRows";
import {
  STUDIO_VIEWS_PREFIX, ViewDoorError, createStudioView, deleteStudioView, listFailed, listStudioViewsOrFailed,
  patchStudioView, studioViewScope,
} from "@/lib/studio/savedViewsDoor";

/** The sentence when the list did not load. Save hides, because a save could not be shown. */
export const LIST_FAILED_SENTENCE = "Saved views did not load, so you cannot save one now. Reload the page.";

/** The React key of the strip: a new page, tab or object starts with no pick. */
export function studioStripKey(pkg: string, object: string, page: string, tab: string | null | undefined): string {
  return `${pkg}:${object}:${page}:${tab ?? ""}`;
}

export interface StudioSavedViewsProps {
  pkg: string;
  /** The object of the list. A view is stored per object. */
  object: string;
  fields: readonly FieldLike[];
  /** "All orders". */
  allLabel: string;
  state: PageState;
  /** True for the package owner. Only the owner shares. */
  owner: boolean;
  /** Change the page state at once (`usePageState().update`). */
  update: (change: (s: PageState) => PageState) => void;
}

export default function StudioSavedViews(p: StudioSavedViewsProps) {
  const views = useScopedViews<StudioSavedView>(STUDIO_VIEWS_PREFIX, studioViewScope(p.pkg, p.object),
    () => listStudioViewsOrFailed(p.pkg, p.object));
  useLiveRefresh(() => invalidateViews(STUDIO_VIEWS_PREFIX), "studio");
  return <StudioSavedViewsStrip {...p} views={views} failed={listFailed(views)} />;
}

/** The strip over a list that is already read. Exported for the markup test. */
export function StudioSavedViewsStrip({ pkg, object, fields, allLabel, state, owner, update, views, failed, initialPick = null }:
  StudioSavedViewsProps & {
    views: readonly StudioSavedView[]; failed: boolean;
    /** The chip picked at mount. A test draws a picked view with it. */
    initialPick?: string | null;
  }) {
  const toast = useToast();
  const [picked, setPicked] = useState<string | null>(initialPick);
  const [busy, setBusy] = useState(false);

  // A list that a dashboard tile opened (STU-LY-7c) holds the tile filter, which no chip shows. So no chip is in
  // effect by match, and "All" is not active. A pick of any chip clears the tile (`defaultListState`).
  const activeId = viewById(views, picked)?.id ?? (state.tile ? null : autoViewId(state, views, fields));
  const active = viewById(views, activeId);
  const computed = useMemo(() => listDirty(state, active, fields), [state, active, fields]);
  // A failed list hides "Save view": the new chip could not show.
  const dirty = failed && computed === "unsaved" ? "blank" : computed;
  const notes = [
    failed ? LIST_FAILED_SENTENCE : null,
    active ? droppedNote(active.dropped, !owner) : null,
    active ? unshownNote(unshownParts(active.spec, fields)) : null,
    unsavedNote(state, fields),
  ].filter((n): n is string => n !== null);

  async function run(act: () => Promise<void>, fallback: string) {
    setBusy(true);
    try {
      await act();
    } catch (err) {
      toast.show({ variant: "error", title: err instanceof ViewDoorError ? err.message : fallback });
    } finally {
      setBusy(false);
    }
  }
  const reread = () => invalidateViews(STUDIO_VIEWS_PREFIX);

  return (
    <div data-studio-views={object}>
      <ViewChips<StudioSavedView>
        allLabel={allLabel}
        views={views}
        activeId={activeId}
        allActive={!state.tile}
        dirty={dirty}
        isAdmin={owner}
        busy={busy}
        stripLabel={`Saved views of ${allLabel.toLowerCase()}`}
        shareNote={SHARE_NOTE}
        onSelect={(view) => {
          setPicked(view?.id ?? null);
          update((s) => (view ? withSavedView(s, view.spec, fields) : defaultListState(s)));
        }}
        onSave={(name, shared) => run(async () => {
          const made = await createStudioView(pkg, { object, name, shared: owner && shared, spec: stateToSpec(state, fields) });
          reread();
          if (made.id) setPicked(made.id);
        }, "The view was not saved. Try again.")}
        onUpdate={async () => {
          if (!active) return;
          // An Update writes the screen. It never drops a stored part in silence.
          const refusal = updateRefusal(active, state, fields);
          if (refusal) {
            toast.show({ variant: "error", title: refusal });
            return;
          }
          await run(async () => {
            await patchStudioView(pkg, active.id, { spec: stateToSpec(state, fields) });
            reread();
          }, "The view did not change. Try again.");
        }}
        onReset={() => {
          if (active) update((s) => withSavedView(s, active.spec, fields));
        }}
        onRename={(view, name) => run(async () => {
          await patchStudioView(pkg, view.id, { name });
          reread();
        }, "The view was not renamed. Try again.")}
        onShare={(view) => run(async () => {
          await patchStudioView(pkg, view.id, { shared: !view.shared });
          reread();
        }, "The view did not change. Try again.")}
        onDelete={(view) => run(async () => {
          await deleteStudioView(pkg, view.id);
          reread();
          // The filters stay on screen, and no chip names them now.
          if (picked === view.id) setPicked(null);
        }, "The view was not deleted. Try again.")}
        deleteCopy={studioDeleteCopy}
      />
      {notes.map((n) => (
        <p key={n} role="status" data-views-note className="px-3 pt-1 text-xs last:pb-2 text-muted-foreground sm:px-4">
          {n}
        </p>
      ))}
    </div>
  );
}
