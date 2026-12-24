"use client";

/**
 * The bulk bar of a table workspace (`specs/studio_layouts.md` §4 L2, STU-LY-2b, task 3356).
 *
 * The store is `lib/studio/bulkAction.ts`. This file draws it.
 * - With no selection there is no bar. The slot keeps the height of one line of the bar.
 * - The bar shows the count, one button for each action and "Clear selection".
 * - A button only opens `ConfirmDialog`, which names the action and the count. The dialog stays
 *   open while the run is in flight, and then it closes.
 * - A run with a record that failed or waits lists each one by name, with the words of the door.
 *   A run with none says so in one toast (`DESIGN_SYSTEM.md` §12).
 * - When the member leaves the table during a run (browser Back), the run goes on and a toast
 *   names each row that failed or waits.
 *
 * Fence: `StudioBulkBar.test.ts`.
 */
import { useSyncExternalStore } from "react";

import Button from "@/components/ui/Button";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { useToast } from "@/components/ui/Toast";
import {
  type BulkAction, type BulkResult, type BulkState, type BulkStore, type BulkTarget,
  bulkCopy, bulkCountLine, bulkLeftNote, bulkSummary,
} from "@/lib/studio/bulkAction";

export interface StudioBulkBarProps {
  store: BulkStore;
  actions: readonly BulkAction[];
  /** The rows of the read, with the words that name each one. */
  rows: readonly BulkTarget[];
  /** The ids that the grid shows now. The "Filter rows" box may hide a selected row. */
  shown: ReadonlySet<string>;
}

/** The selected ids that the grid does not show now. */
export function hiddenCount(ids: Iterable<string>, shown: ReadonlySet<string>): number {
  return [...ids].filter((id) => !shown.has(id)).length;
}

/** The records of a run that did not finish, each by name with the words of the door. */
export function BulkReport({ result, onDismiss }: { result: BulkResult; onDismiss: () => void }) {
  const failed = result.problems.some((p) => !p.waiting);
  return (
    <div data-bulk-result="" role={failed ? "alert" : "status"}
      className={`space-y-1 rounded-md border px-2 py-1 text-xs ${failed ? "border-destructive/30 bg-destructive/10" : "border-border bg-secondary/50"}`}>
      <div className="flex items-center justify-between gap-2">
        <p className="font-medium text-foreground">{bulkSummary(result)}</p>
        <Button variant="ghost" size="icon-sm" icon="X" aria-label="Close the result" onClick={onDismiss} />
      </div>
      <ul className="max-h-32 space-y-0.5 overflow-y-auto">
        {result.problems.map((p) => (
          <li key={p.id} data-bulk-problem={p.waiting ? "waiting" : "failed"} className="break-words text-foreground [overflow-wrap:anywhere]">
            <span className="font-medium">{p.name}</span>
            <span className={p.waiting ? "text-muted-foreground" : "text-destructive"}>{`: ${p.message}`}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** The bar itself, drawn from one state of the store. */
export function BulkBarRow({ state, actions, shown, onAsk, onClear }: {
  state: Pick<BulkState, "selected" | "running">;
  actions: readonly BulkAction[];
  shown: ReadonlySet<string>;
  onAsk: (action: BulkAction) => void;
  onClear: () => void;
}) {
  const count = state.selected.size;
  return (
    // The slot keeps the height of one line of the bar, so on a wide screen the first tick moves no row.
    <div data-bulk-slot="" className="min-h-10">
      {count > 0 ? (
        <div role="group" aria-label="Selected records" data-bulk-bar="" className="flex flex-wrap items-center gap-2 py-0.5">
          <p role="status" className="mr-1 text-xs font-medium text-foreground">
            {bulkCountLine(count, hiddenCount(state.selected, shown))}
          </p>
          {actions.map((a) => (
            <Button key={a.action} type="button" size="sm" variant={a.remove ? "destructive" : "secondary"}
              icon={a.remove ? "Trash2" : undefined} data-bulk-action={a.action} disabled={state.running}
              className="pointer-coarse:min-h-11" onClick={() => onAsk(a)}>
              {a.label}
            </Button>
          ))}
          <Button type="button" size="sm" variant="text" disabled={state.running}
            className="pointer-coarse:min-h-11" onClick={onClear}>
            Clear selection
          </Button>
        </div>
      ) : null}
    </div>
  );
}

export default function StudioBulkBar({ store, actions, rows, shown }: StudioBulkBarProps) {
  const st = useSyncExternalStore(store.subscribe, store.getState, store.getState);
  const toast = useToast();
  const asked = st.asking;
  // The dialog holds its last words while it closes, so a closed dialog may take empty ones.
  const copy = asked
    ? bulkCopy(asked.action, asked.targets.length, hiddenCount(asked.targets.map((t) => t.id), shown))
    : { heading: "", body: "", note: null, confirmLabel: "" };
  const confirm = () => {
    // The toast channel sits at the root of the app, so it still speaks after this bar is gone.
    void store.confirm().then((r) => {
      if (!r) return;
      if (r.problems.length === 0) toast.show({ variant: "success", title: bulkSummary(r) });
      else if (!store.watched()) {
        toast.show({
          variant: r.problems.some((p) => !p.waiting) ? "error" : "success",
          title: bulkSummary(r), description: bulkLeftNote(r),
        });
      }
    });
  };
  return (
    // A table workspace keeps 40rem and scrolls in its own strip. On a phone the bar takes the width that
    // shows and stays at the left edge, so no action sits off the screen.
    <div className="sticky left-0 mb-1 max-w-[min(100%,calc(100vw-4rem))] space-y-1">
      <BulkBarRow state={st} actions={actions} shown={shown} onAsk={(a) => store.ask(a, rows)} onClear={store.clear} />
      {st.result && st.result.problems.length > 0 ? <BulkReport result={st.result} onDismiss={store.dismiss} /> : null}
      <ConfirmDialog
        open={asked !== null}
        title={copy.heading}
        body={copy.body}
        note={copy.note}
        confirmLabel={copy.confirmLabel}
        confirmVariant={asked?.action.remove ? "destructive" : "primary"}
        icon={asked?.action.remove ? "Trash2" : "Play"}
        busy={st.running}
        onCancel={store.cancel}
        onConfirm={confirm}
      >
        {st.running && asked ? (
          <p role="status" className="text-xs text-muted-foreground">{`Working: ${st.answered} of ${asked.targets.length} finished`}</p>
        ) : null}
      </ConfirmDialog>
    </div>
  );
}
