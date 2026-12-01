"use client";

/**
 * The saved-view strip above a Studio list (STU-AF-10b-2, `ai_studio.md` AF-10b row).
 *
 * It draws no strip of its own. It wires the shared `ViewChips` to the Studio views door
 * (`lib/studio/savedViewsDoor.ts`) through the shared read `useScopedViews`, as `CrmViewBar` does
 * for the CRM. The cache prefix is `studio-views:`.
 *
 * - A private view shows to its owner. A shared view shows to every member who opens the app.
 * - Only the package owner sees Share, and a share shows `SHARE_NOTE` first.
 * - A viewer whose roles hide a field of a shared view sees "n conditions do not apply to you".
 *
 * The URL keeps the list state. A view writes its filter, search, sort and layout into the page
 * state (`withSavedView`). The chip in effect is the view that the member picked here, or else the
 * view whose spec equals the screen (`activeViewId`), so a reload marks the same chip.
 */
import { useMemo, useState } from "react";

import ViewChips from "@/components/ViewChips";
import { useToast } from "@/components/ui/Toast";
import { viewById } from "@/lib/savedViews";
import { invalidateViews, useScopedViews } from "@/lib/savedViews/useScopedViews";
import type { PageState } from "@/lib/studio/pageState";
import {
  SHARE_NOTE, activeViewId, defaultListState, droppedNote, listDirty, stateToSpec, studioDeleteCopy,
  withSavedView, type FieldLike, type StudioSavedView,
} from "@/lib/studio/savedViewRows";
import {
  STUDIO_VIEWS_PREFIX, ViewDoorError, createStudioView, deleteStudioView, listStudioViews, patchStudioView,
  studioViewScope,
} from "@/lib/studio/savedViewsDoor";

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

export default function StudioSavedViews({ pkg, object, fields, allLabel, state, owner, update }: StudioSavedViewsProps) {
  const toast = useToast();
  const views = useScopedViews<StudioSavedView>(STUDIO_VIEWS_PREFIX, studioViewScope(pkg, object),
    () => listStudioViews(pkg, object));
  const [picked, setPicked] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const activeId = viewById(views, picked)?.id ?? activeViewId(state, views, fields);
  const active = viewById(views, activeId);
  const dirty = useMemo(() => listDirty(state, active, fields), [state, active, fields]);
  const note = active ? droppedNote(active.dropped, !owner) : null;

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
        onUpdate={() => run(async () => {
          if (!active) return;
          await patchStudioView(pkg, active.id, { spec: stateToSpec(state, fields) });
          reread();
        }, "The view did not change. Try again.")}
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
      {note ? (
        <p role="status" data-views-dropped className="px-3 pt-1 text-xs text-muted-foreground sm:px-4">
          {note}
        </p>
      ) : null}
    </div>
  );
}
