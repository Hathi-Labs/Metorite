"use client";

/**
 * Settings → Recycle bin (CRX 6d, task 6114, crm_complete.md §12).
 *
 * A CRM admin of a Native CRM, while `CRM_RECYCLE_BIN_ORGS` holds the company,
 * sees the records that a person deleted in the last 30 days. "Put back" brings
 * one back with its timeline and its links, and the row above the list names
 * what is not as it was. "Delete for good" removes one now.
 */

import { useState } from "react";

import Button from "@/components/ui/Button";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { failureWords } from "@/lib/failureWords";
import { useCachedResource } from "@/lib/useCachedResource";

import { CrmError, TRY_AGAIN } from "../lib/api";
import {
  BIN_EMPTY,
  BIN_NOTE,
  BIN_OFF_NOTE,
  BIN_TITLE,
  FOR_GOOD,
  binLine,
  binTimeline,
  listBin,
  putBack,
  removeForGood,
  unmerge,
  wakeCrm,
  type BinPage,
  type BinRow,
  type Restored,
} from "../lib/recycle";
import { SearchBox } from "./FilterBar";
import { Card, STATE_ROW } from "./SettingsCards";

function BinItem({
  row,
  busy,
  canRestore,
  onPutBack,
  onRemove,
}: {
  row: BinRow;
  busy: boolean;
  canRestore: boolean;
  onPutBack: (row: BinRow) => void;
  onRemove: (row: BinRow) => void;
}) {
  const timeline = binTimeline(row);
  return (
    <li className="flex flex-col gap-2 px-4 py-3 sm:flex-row sm:items-center">
      <div className="min-w-0 flex-1">
        <p className="text-sm break-words text-foreground">{row.title}</p>
        <p className="mt-0.5 text-xs break-words text-muted-foreground">
          {binLine(row)}
          {timeline ? ` · ${timeline}` : ""}
        </p>
      </div>
      <div className="flex shrink-0 flex-wrap gap-2">
        {canRestore && (
          <Button
            size="sm"
            variant="secondary"
            icon="Undo2"
            disabled={busy}
            aria-label={`${row.merge_id ? "Undo the merge of" : "Put back"} ${row.title}`}
            onClick={() => onPutBack(row)}
          >
            {row.merge_id ? "Undo merge" : "Put back"}
          </Button>
        )}
        <Button
          size="sm"
          variant="ghost"
          icon="Trash2"
          disabled={busy}
          aria-label={`Delete ${row.title} for good`}
          onClick={() => onRemove(row)}
        >
          Delete for good
        </Button>
      </div>
    </li>
  );
}

/** The card, drawn from what the caller holds. A test renders it. */
export function RecycleBinView({
  data,
  error,
  extra = [],
  q = "",
  busy = false,
  restored = null,
  actionError = null,
  onSearch,
  onRetry,
  onMore,
  onPutBack,
  onRemove,
  onOpen,
}: {
  data?: BinPage;
  error: string | null;
  /** The rows of the pages after the first, in order. */
  extra?: BinRow[];
  q?: string;
  busy?: boolean;
  restored?: Restored | null;
  actionError?: string | null;
  onSearch: (q: string) => void;
  onRetry: () => void;
  onMore: () => void;
  onPutBack: (row: BinRow) => void;
  onRemove: (row: BinRow) => void;
  /** Open a record that is back. */
  onOpen?: (record: Restored) => void;
}) {
  const rows = [...(data?.rows ?? []), ...extra];
  return (
    <Card
      title={BIN_TITLE}
      note={data && !data.can_restore ? BIN_OFF_NOTE : BIN_NOTE}
      stack
      action={
        q || (data && data.total > 0) ? (
          <SearchBox label="Recycle bin" value={q} onCommit={onSearch} />
        ) : undefined
      }
    >
      {restored && (
        <div role="status" className="border-b border-border/60 px-4 py-3 text-xs">
          <p className="flex flex-wrap items-center gap-2 font-medium text-success">
            {restored.title} is back.
            {onOpen && (
              <Button size="sm" variant="ghost" onClick={() => onOpen(restored)}>
                Open
              </Button>
            )}
          </p>
          {restored.said.map((line) => (
            <p key={line} className="mt-0.5 text-muted-foreground">
              {line}
            </p>
          ))}
        </div>
      )}
      {actionError && (
        <p role="alert" className="border-b border-border/60 px-4 py-3 text-xs text-destructive">
          {actionError}
        </p>
      )}
      {!data && error ? (
        <div className={STATE_ROW} role="alert">
          <span className="text-destructive">{error}</span>
          <Button size="sm" variant="secondary" onClick={onRetry}>
            Retry
          </Button>
        </div>
      ) : !data ? (
        <p className={STATE_ROW} role="status">
          Loading the Recycle bin…
        </p>
      ) : rows.length === 0 ? (
        <p className={STATE_ROW}>{q ? `No deleted record matches “${q}”.` : BIN_EMPTY}</p>
      ) : (
        <>
          <ul className="divide-y divide-border/60" aria-label="Deleted records, newest first">
            {rows.map((row) => (
              <BinItem key={row.id} row={row}
                busy={busy}
                canRestore={data.can_restore}
                onPutBack={onPutBack} onRemove={onRemove} />
            ))}
          </ul>
          {rows.length < data.total && (
            <div className="flex flex-wrap items-center gap-2 border-t border-border/60 px-4 py-3 text-xs text-muted-foreground">
              <span>
                {rows.length} of {data.total}
              </span>
              <Button size="sm" variant="secondary" disabled={busy} onClick={onMore}>
                Show more
              </Button>
            </div>
          )}
        </>
      )}
    </Card>
  );
}

export default function RecycleBinCard({ onOpen }: { onOpen?: (record: Restored) => void }) {
  const [q, setQ] = useState("");
  const res = useCachedResource<BinPage>(`crm:recycle:${q}`, () => listBin(q));
  const [extra, setExtra] = useState<BinRow[]>([]);
  const [busy, setBusy] = useState(false);
  const [restored, setRestored] = useState<Restored | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [removing, setRemoving] = useState<BinRow | null>(null);

  const act = async (run: () => Promise<void>) => {
    setBusy(true);
    setActionError(null);
    try {
      await run();
    } catch (error) {
      setActionError(failureWords(error, TRY_AGAIN));
      // Another person was first, so the list on the screen is old.
      if (error instanceof CrmError && (error.status === 404 || error.status === 409)) {
        setExtra([]);
        res.refresh();
      }
    } finally {
      setBusy(false);
    }
  };
  /** The bin changed: the first page reads again, and "Show more" starts over. */
  const changed = () => {
    setExtra([]);
    wakeCrm();
  };

  return (
    <div className="flex-1 space-y-6 overflow-y-auto p-4 sm:p-6">
      <RecycleBinView
        data={res.data}
        error={res.error}
        extra={extra}
        q={q}
        busy={busy}
        restored={restored}
        actionError={actionError}
        onSearch={(next) => {
          setExtra([]);
          setRestored(null);
          setActionError(null);
          setQ(next.trim());
        }}
        onRetry={res.refresh}
        onMore={() =>
          void act(async () => {
            const held = [...(res.data?.rows ?? []), ...extra];
            const size = res.data?.page_size ?? 50;
            const next = await listBin(q, Math.floor(held.length / size) + 1);
            const seen = new Set(held.map((row) => row.id));
            setExtra([...extra, ...next.rows.filter((row) => !seen.has(row.id))]);
          })
        }
        onPutBack={(row) =>
          void act(async () => {
            setRestored(null);
            setRestored(row.merge_id ? await unmerge(row) : await putBack(row.id));
            changed();
          })
        }
        onRemove={setRemoving}
        onOpen={onOpen}
      />
      <ConfirmDialog
        open={removing !== null}
        title={FOR_GOOD.title}
        subject={removing?.title}
        body={FOR_GOOD.body}
        confirmLabel={FOR_GOOD.confirm}
        busy={busy}
        onCancel={() => setRemoving(null)}
        onConfirm={() => {
          const row = removing;
          setRemoving(null);
          if (row)
            void act(async () => {
              await removeForGood(row.id);
              setRestored(null);
              changed();
            });
        }}
      />
    </div>
  );
}
