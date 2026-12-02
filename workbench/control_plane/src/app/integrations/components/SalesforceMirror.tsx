"use client";

/**
 * The Salesforce copy on the connection sheet of `api:salesforce` (MIR-2a,
 * `project-docs/specs/crm_connectors.md` §7.6).
 *
 * An admin opens the sheet and reads the last run, the count of each object,
 * each skipped object with its code, and the API calls of 24 hours. Sync
 * starts a run. Delete asks first, then deletes the copy in Metorite only.
 * After each act the section reads the state again. Both buttons are off
 * while a run is active, and the section reads again every 5 seconds then.
 *
 * The section shows nothing until the first read answers, and nothing when
 * that read answers 404 or 403: the flag is off, or the member may not manage
 * (S1). `../lib/salesforceMirror.ts` holds every rule and every word. Fence:
 * `SalesforceMirror.test.tsx`.
 */

import { useCallback, useEffect, useRef, useState } from "react";

import Button from "@/components/ui/Button";
import Checkbox from "@/components/ui/Checkbox";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { productName } from "@/lib/brand";
import { flowStateChip } from "@/lib/statusAccent";
import { relativeTime } from "@/lib/taskCard";

import {
  actionsLocked,
  deleteConfirmCopy,
  deleteFlow,
  deleteMirror,
  getMirrorState,
  includeBody,
  includeFlow,
  initialPicked,
  NO_DISCOVERED,
  OLD_RUN_NO_DISCOVERED,
  oldRunWithoutList,
  READ_FAILED,
  runVisual,
  saveInclude,
  saveLocked,
  startMirrorSync,
  syncFlow,
  type MirrorMessage,
  type MirrorState,
} from "../lib/salesforceMirror";

/** How often the section reads the state again while a run is active. */
export const POLL_MS = 5_000;

const MESSAGE_CLASS: Record<MirrorMessage["tone"], string> = {
  success: "border-success/30 bg-success/10 text-success",
  warning: "border-warning/30 bg-warning/10 text-warning",
  destructive: "border-destructive/30 bg-destructive/10 text-destructive",
};

function when(iso: string | null, now?: number): string {
  return iso ? relativeTime(iso, now) || "Now" : "Not yet";
}

export interface MirrorPanelProps {
  state: MirrorState;
  /** Which act is on its way, if any. */
  busy: "sync" | "delete" | "include" | null;
  message: MirrorMessage | null;
  now?: number;
  /** MIR-2c: the boxes of the include list. Absent, the list does not draw. */
  include?: { picked: string[]; onToggle: (name: string) => void; onSave: () => void };
  onSync: () => void;
  /** Opens the confirm. It sends no request. */
  onAskDelete: () => void;
}

/** The section as a pure view of one state (S2). */
export function MirrorPanel({ state, busy, message, now, include, onSync, onAskDelete }: MirrorPanelProps) {
  const locked = actionsLocked(state, busy !== null);
  const run = state.run;
  const visual = run ? runVisual(run.status) : null;
  const runFields = run
    ? [
        { label: "Started", value: when(run.started_at, now), title: run.started_at ?? undefined },
        { label: "Finished", value: when(run.finished_at, now), title: run.finished_at ?? undefined },
        { label: "Written", value: run.written.toLocaleString("en-US") },
        { label: "Failed", value: run.failed.toLocaleString("en-US") },
        ...(run.code ? [{ label: "Code", value: run.code }] : []),
      ]
    : [];
  return (
    <section className="flex flex-col gap-3 border-t border-border pt-4" data-salesforce-mirror="">
      <div className="flex flex-col gap-1">
        <h3 className="text-sm font-medium text-foreground">Salesforce copy</h3>
        <p className="text-xs text-muted-foreground">
          {`${productName()} keeps a read-only copy of your Salesforce data. Delete removes the copy in ${productName()} only.`}
        </p>
      </div>

      <div className="flex flex-col gap-2" data-mirror-run="">
        <div className="flex items-center gap-2">
          <span className="text-xs text-muted-foreground">Last run</span>
          {visual ? (
            <span
              className={`inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-medium ${flowStateChip(visual.state)}`}
              data-run-status={run?.status}
            >
              {visual.word}
            </span>
          ) : (
            <span className="text-xs text-foreground">No sync has run yet.</span>
          )}
        </div>
        {runFields.length ? (
          <dl className="grid grid-cols-[7rem_1fr] gap-x-3 gap-y-1 text-sm">
            {runFields.map((f) => (
              <div key={f.label} className="contents">
                <dt className="text-xs text-muted-foreground">{f.label}</dt>
                <dd className="min-w-0 break-words text-foreground" title={f.title}>
                  {f.value}
                </dd>
              </div>
            ))}
          </dl>
        ) : null}
      </div>

      <dl className="grid grid-cols-[7rem_1fr] gap-x-3 text-sm" data-mirror-budget="">
        <dt className="text-xs text-muted-foreground">API calls, 24 h</dt>
        <dd className="min-w-0 text-foreground">
          {`${state.budget.spent.toLocaleString("en-US")} used, ${state.budget.left.toLocaleString("en-US")} left of ${state.budget.allowance.toLocaleString("en-US")}`}
        </dd>
      </dl>

      {state.objects.length ? (
        <table className="w-full table-fixed text-sm" data-mirror-objects="">
          <thead>
            <tr className="text-left text-xs text-muted-foreground">
              <th className="py-1 pr-2 font-normal">Object</th>
              <th className="w-20 py-1 pr-2 text-right font-normal">Records</th>
              <th className="w-28 py-1 font-normal">State</th>
            </tr>
          </thead>
          <tbody>
            {state.objects.map((o) => (
              <tr key={o.name} className="border-t border-border" data-mirror-object={o.name}>
                <td className="min-w-0 break-words py-1 pr-2 text-foreground [overflow-wrap:anywhere]">{o.name}</td>
                <td className="py-1 pr-2 text-right tabular-nums text-foreground">{o.count.toLocaleString("en-US")}</td>
                <td className="break-words py-1 text-xs text-muted-foreground [overflow-wrap:anywhere]">
                  {o.skipped ? `Skipped: ${o.skipped}` : o.done ? "Done" : "Reading"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p className="text-xs text-muted-foreground" data-mirror-empty="">
          No object is in the copy yet. Press Sync to start.
        </p>
      )}

      {state.skipped.length ? (
        <div className="flex flex-col gap-1" data-mirror-skipped="">
          <span className="text-xs text-muted-foreground">Skipped objects</span>
          <ul className="flex flex-col gap-0.5 text-sm">
            {state.skipped.map((s) => (
              <li key={s.name} className="flex flex-wrap gap-x-2 break-words [overflow-wrap:anywhere]" data-mirror-skip={s.name}>
                <span className="text-foreground">{s.name}</span>
                <span className="text-xs text-muted-foreground">{s.code}</span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {include ? (
        <div className="flex flex-col gap-2" data-mirror-include="">
          <span className="text-xs text-muted-foreground">Objects to include</span>
          {state.discovered === null ? (
            <p className="text-xs text-muted-foreground" data-mirror-include-empty="">
              {oldRunWithoutList(state) ? OLD_RUN_NO_DISCOVERED : NO_DISCOVERED}
            </p>
          ) : state.discovered.length === 0 ? (
            <p className="text-xs text-muted-foreground" data-mirror-include-empty="">
              The last sync found no object to include.
            </p>
          ) : (
            <>
              <ul className="flex flex-col gap-1 text-sm">
                {state.discovered.map((name) => {
                  const label = Object.hasOwn(state.labels, name) ? state.labels[name] : undefined;
                  const shown = label && label !== name ? label : name;
                  return (
                  <li key={name} data-mirror-include-object={name}>
                    <label className="flex min-w-0 cursor-pointer items-center gap-2">
                      <Checkbox
                        size="sm"
                        checked={include.picked.includes(name)}
                        disabled={busy !== null}
                        onChange={() => include.onToggle(name)}
                        aria-label={`Include ${shown}`}
                      />
                      <span className="min-w-0 break-words text-foreground [overflow-wrap:anywhere]">
                        {shown}
                        {shown !== name ? (
                          <span className="ml-2 text-xs text-muted-foreground">{name}</span>
                        ) : null}
                      </span>
                    </label>
                  </li>
                  );
                })}
              </ul>
              <p className="text-xs text-muted-foreground">
                {include.picked.length === 0
                  ? "Choose at least one object."
                  : "A sync reads only the objects with a check. When all objects have a check, a sync also reads each new object that Salesforce adds later."}
              </p>
              <div>
                <Button
                  variant="secondary"
                  size="sm"
                  loading={busy === "include"}
                  disabled={saveLocked(include.picked, state, busy !== null)}
                  onClick={include.onSave}
                  data-mirror-include-save=""
                >
                  Save
                </Button>
              </div>
            </>
          )}
        </div>
      ) : null}

      <div role="status" aria-live="polite">
        {message ? (
          <p
            className={`rounded-lg border px-3 py-2 text-xs ${MESSAGE_CLASS[message.tone]}`}
            data-mirror-message={message.tone}
          >
            {message.text}
          </p>
        ) : null}
      </div>

      {state.active ? (
        <p className="text-xs text-muted-foreground" data-mirror-active="">
          A sync runs now. Sync and Delete open again when it ends.
        </p>
      ) : null}

      <div className="flex flex-wrap gap-2">
        <Button
          variant="secondary"
          size="sm"
          icon="RefreshCw"
          loading={busy === "sync"}
          disabled={locked}
          onClick={onSync}
          data-mirror-sync=""
        >
          Sync
        </Button>
        <Button
          variant="destructive"
          size="sm"
          icon="Trash2"
          loading={busy === "delete"}
          disabled={locked}
          onClick={onAskDelete}
          data-mirror-delete=""
        >
          Delete copy
        </Button>
      </div>
    </section>
  );
}

/** The section with its reads and acts. */
export default function SalesforceMirror({ now }: { now?: number }) {
  const [state, setState] = useState<MirrorState | null>(null);
  const [hidden, setHidden] = useState(false);
  const [busy, setBusy] = useState<"sync" | "delete" | "include" | null>(null);
  const [picked, setPicked] = useState<string[]>([]);
  const [message, setMessage] = useState<MirrorMessage | null>(null);
  const [confirming, setConfirming] = useState(false);
  const live = useRef(true);
  const acting = useRef(false);
  const saved = useRef<string | null>(null);

  const applyState = useCallback((next: MirrorState | null) => {
    if (!live.current) return;
    setHidden(next === null);
    setState(next);
    // Reset the boxes only when the saved list moves, so a poll keeps an edit.
    if (next) {
      const key = JSON.stringify([next.include, next.discovered]);
      if (key !== saved.current) {
        saved.current = key;
        setPicked(initialPicked(next));
      }
    }
  }, []);
  // Never the raw error: one plain sentence for each failed read.
  const applyError = useCallback(() => {
    if (live.current) setMessage({ tone: "destructive", text: READ_FAILED });
  }, []);
  const reread = useCallback(
    () => getMirrorState().then(applyState, applyError),
    [applyState, applyError],
  );

  useEffect(() => {
    live.current = true;
    getMirrorState().then(applyState, applyError);
    return () => {
      live.current = false;
    };
  }, [applyState, applyError]);

  // While a run is active, read again on a timer, so the counts move.
  useEffect(() => {
    if (!state?.active) return;
    const timer = setTimeout(() => void reread(), POLL_MS);
    return () => clearTimeout(timer);
  }, [state, reread]);

  async function act(kind: "sync" | "delete" | "include", run: () => Promise<MirrorMessage>) {
    if (acting.current) return; // M3: one request for each press.
    acting.current = true;
    setBusy(kind);
    setMessage(null);
    try {
      const said = await run();
      if (live.current) setMessage(said);
    } finally {
      acting.current = false;
      if (live.current) setBusy(null);
    }
  }

  if (hidden || !state) return null;
  const copy = deleteConfirmCopy(state);
  return (
    <>
      <MirrorPanel
        state={state}
        busy={busy}
        message={message}
        now={now}
        include={{
          picked,
          onToggle: (name) => setPicked((p) => (p.includes(name) ? p.filter((n) => n !== name) : [...p, name])),
          onSave: () =>
            void act("include", () =>
              includeFlow({ save: () => saveInclude(includeBody(picked, state).objects), reread }),
            ),
        }}
        onSync={() => void act("sync", () => syncFlow({ start: startMirrorSync, reread }))}
        onAskDelete={() => setConfirming(true)}
      />
      <ConfirmDialog
        open={confirming}
        title={copy.title}
        body={copy.body}
        note={copy.note}
        confirmLabel="Delete copy"
        busy={busy === "delete"}
        onCancel={() => setConfirming(false)}
        onConfirm={() => {
          setConfirming(false);
          void act("delete", () => deleteFlow({ remove: deleteMirror, reread }));
        }}
      />
    </>
  );
}
