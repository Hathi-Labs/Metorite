"use client";

/**
 * The setup check of the stages (CRM tidy 3a, task 6057): "N things to tidy",
 * in CRM settings, for an admin of a Native CRM.
 *
 * The card writes nothing by itself and nothing on open. It reads the stages,
 * and the count of records in the few stages that a proposal names. Each
 * button runs one stage write, through `PATCH /crm/statuses/{kind}/{id}`, with
 * the change log and an Undo (`lib/stageCheckSaves.ts`). "Not now" hides a
 * proposal for a week. The rules are in `lib/stageCheck.ts`.
 */

import { useEffect, useMemo, useState } from "react";

import Button from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";
import { useAction } from "@/lib/useAction";

import * as api from "../lib/api";
import { settingsWrite } from "../lib/pipelineSaves";
import {
  allProposals,
  doneLine,
  idsToCount,
  isDone,
  MAX_PROPOSALS,
  readLater,
  shownProposals,
  wordsOf,
  writeLater,
  type Tidy,
} from "../lib/stageCheck";
import { renameStageSpec, tidySpec } from "../lib/stageCheckSaves";
import type { Status, StatusKind } from "../lib/types";
import MarkLine from "./MarkLine";

export default function StageTidyCard({
  dealStatuses,
  leadStatuses,
  kinds,
  scope,
  saving,
}: {
  dealStatuses: readonly Status[];
  leadStatuses: readonly Status[];
  /** The lists that the section on screen holds. */
  kinds: readonly StatusKind[];
  /** The member and the organization, for "Not now". */
  scope: string | null;
  saving: boolean;
}) {
  // The arrays of the caller are new on each render, so the memo reads their words.
  const kindsKey = kinds.join(",");
  const all = useMemo(
    () =>
      allProposals({
        deal: dealStatuses,
        lead: leadStatuses,
        kinds: kindsKey.split(",").filter(Boolean) as StatusKind[],
      }),
    [dealStatuses, leadStatuses, kindsKey]
  );
  // The postponed proposals of this member. A change of member reads the store again.
  const [laterOf, setLaterOf] = useState(() => ({ scope, ids: readLater(scope) }));
  const later = laterOf.scope === scope ? laterOf.ids : readLater(scope);
  const setLater = (ids: Set<string>) => setLaterOf({ scope, ids });
  const open = shownProposals(all, later);
  const shown = open.slice(0, MAX_PROPOSALS);

  // The counts of the stages that a shown proposal names. Reads only.
  const wanted = idsToCount(shown).join(",");
  const [counts, setCounts] = useState<Record<string, number | undefined>>({});
  useEffect(() => {
    let alive = true;
    for (const t of shown) {
      for (const id of idsToCount([t])) {
        const entity = t.entity === "deal" ? "deals" : "leads";
        api
          .listRecords(entity, { status_id: id, page_size: 1 })
          .then((res) => alive && setCounts((c) => ({ ...c, [id]: res.total })))
          .catch(() => undefined);
      }
    }
    return () => {
      alive = false;
    };
    // `wanted` is the list of ids: a new stage list that names the same ids reads nothing again.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [wanted]);

  // A proposal that a click settled leaves the list, so its row stays until the
  // page closes. Its mark then keeps the Undo in reach.
  const [applied, setApplied] = useState<Record<string, Tidy>>({});
  const rows = [...shown, ...Object.values(applied).filter((a) => !shown.some((t) => t.id === a.id))];

  if (rows.length === 0) return null;
  return (
    <section
      className="rounded-xl border border-border bg-card/40"
      aria-label="Things to tidy"
      data-stage-tidy=""
    >
      <header className="space-y-0.5 border-b border-border px-4 py-3">
        <h2 className="text-sm font-semibold text-foreground">
          {open.length === 0
            ? "Nothing left to tidy"
            : `${open.length} ${open.length === 1 ? "thing" : "things"} to tidy`}
        </h2>
        <p className="text-xs text-muted-foreground">
          Nothing changes until you press a button. Each change goes to Change history, and you can undo it.
          {open.length > MAX_PROPOSALS ? ` Showing the first ${MAX_PROPOSALS}.` : ""}
        </p>
      </header>
      <ul className="divide-y divide-border">
        {rows.map((tidy) => (
          <TidyRow
            key={tidy.id}
            tidy={tidy}
            // Done only when the stage on screen shows the write. A postponed
            // proposal and an undone one are not done.
            inOpen={open.some((t) => t.id === tidy.id)}
            done={isDone(tidy, dealStatuses, leadStatuses)}
            counts={counts}
            busy={saving}
            onKeep={() => setApplied((a) => ({ ...a, [tidy.id]: tidy }))}
            onDrop={() =>
              setApplied((a) => Object.fromEntries(Object.entries(a).filter(([id]) => id !== tidy.id)))
            }
            onLater={() => {
              writeLater(scope, tidy.id);
              setLater(readLater(scope));
            }}
          />
        ))}
      </ul>
    </section>
  );
}

function TidyRow({
  tidy,
  inOpen,
  done,
  counts,
  busy,
  onKeep,
  onDrop,
  onLater,
}: {
  tidy: Tidy;
  /** The proposal still stands in the list. */
  inOpen: boolean;
  /** The stage on screen shows the write, so the row says it is done. */
  done: boolean;
  counts: Record<string, number | undefined>;
  busy: boolean;
  /**
   * A write starts: keep the row. The re-read after the write drops the
   * proposal from the list, and a row that goes would take its Undo with it.
   */
  onKeep: () => void;
  /** The write failed, so the proposal stands and the row is not "done". */
  onDrop: () => void;
  onLater: () => void;
}) {
  const save = useAction();
  const [renaming, setRenaming] = useState(false);
  const words = wordsOf(tidy, counts);
  const resolved = !inOpen && done;
  const running = busy || save.phase === "running";
  async function apply() {
    if (tidy.kind === "alike") return setRenaming(true);
    onKeep();
    const done = await save.run(tidySpec({ tidy, write: settingsWrite }));
    if (done.status === "failed") onDrop();
  }
  // A row that is no longer a proposal and is not done (postponed, or undone)
  // draws nothing. It stays mounted while a mark shows, for the error and the Undo.
  if (!inOpen && !done && save.phase === "idle") return null;
  return (
    <li className="space-y-2 px-4 py-3" data-tidy={tidy.kind} data-resolved={resolved ? "" : undefined}>
      <div className="min-w-0">
        <p className="break-words text-sm text-foreground">{resolved ? doneLine(tidy) : words.title}</p>
        {resolved ? null : <p className="mt-0.5 break-words text-xs text-muted-foreground">{words.effect}</p>}
      </div>
      {resolved ? null : (
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="secondary" size="sm" disabled={running} onClick={() => void apply()}>
            {words.action}
          </Button>
          <Button variant="ghost" size="sm" disabled={running} onClick={onLater}>
            Not now
          </Button>
        </div>
      )}
      <MarkLine action={save} at="bare" />
      {tidy.kind === "alike" ? (
        <RenameDialog
          tidy={renaming ? tidy : null}
          save={save}
          onClose={() => setRenaming(false)}
          onKeep={onKeep}
          onDrop={onDrop}
        />
      ) : null}
    </li>
  );
}

function RenameDialog({
  tidy,
  save,
  onClose,
  onKeep,
  onDrop,
}: {
  tidy: Extract<Tidy, { kind: "alike" }> | null;
  save: ReturnType<typeof useAction>;
  onClose: () => void;
  onKeep: () => void;
  onDrop: () => void;
}) {
  return (
    <Modal open={tidy !== null} onClose={onClose} title="Rename the stage" size="md">
      {tidy ? (
        <RenameForm key={tidy.id} tidy={tidy} save={save} onClose={onClose} onKeep={onKeep} onDrop={onDrop} />
      ) : null}
    </Modal>
  );
}

function RenameForm({
  tidy,
  save,
  onClose,
  onKeep,
  onDrop,
}: {
  tidy: Extract<Tidy, { kind: "alike" }>;
  save: ReturnType<typeof useAction>;
  onClose: () => void;
  onKeep: () => void;
  onDrop: () => void;
}) {
  const [name, setName] = useState(tidy.status.name);
  // A refusal (a taken name) shows here, in front of the member, and not behind the dialog.
  const [error, setError] = useState<string | null>(null);
  const next = name.trim();
  const ok = next.length > 0 && next !== tidy.status.name;
  return (
    <div className="space-y-3">
      <Input aria-label="Stage name" value={name} onChange={(e) => {
          setName(e.target.value);
          setError(null);
        }}
        autoFocus
      />
      {error ? (
        <p role="alert" className="text-xs text-destructive" data-rename-error="">
          {error}
        </p>
      ) : null}
      <p className="text-xs text-muted-foreground">Give it a name that differs from “{tidy.other.name}”.</p>
      <div className="flex items-center gap-2">
        <Button
          size="sm"
          disabled={!ok || save.phase === "running"}
          onClick={async () => {
            onKeep();
            setError(null);
            const done = await save.run(
              renameStageSpec({
                kind: tidy.entity,
                id: tidy.status.id,
                before: tidy.status.name,
                after: next,
                write: settingsWrite,
              })
            );
            if (done.status === "done") onClose();
            else if (done.status === "failed") {
              setError(done.error);
              onDrop();
            }
          }}
        >
          Save name
        </Button>
        <Button variant="ghost" size="sm" onClick={onClose}>
          Cancel
        </Button>
      </div>
    </div>
  );
}
