"use client";

/**
 * Settings → Duplicates (CRX 6b, task 6131, crm_complete.md §12).
 *
 * A CRM admin of a Native CRM, while `CRM_MERGE_ORGS` holds the company, picks
 * leads, people or companies, and sees the pairs that look the same. "Compare"
 * shows the two side by side: which one stays, the value of each field that
 * differs, what moves, and what to know first. "Merge" makes them one, and the
 * line above the list has the Undo. `DuplicatesView` takes props only, so a test
 * reads its markup.
 */

import { useEffect, useRef, useState } from "react";

import Icon from "@/components/Icon";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import SelectButton from "@/components/ui/SelectButton";
import { failureWords } from "@/lib/failureWords";
import { useCachedResource } from "@/lib/useCachedResource";

import { CrmError, TRY_AGAIN } from "../lib/api";
import {
  DUP_CAPPED,
  DUP_CAPPED_EMPTY,
  DUP_NOTE,
  DUP_TITLE,
  ENTITY_CHOICES,
  compare,
  differing,
  dupEmpty,
  firstPicks,
  listPairs,
  mergeCopy,
  mergeTwo,
  mergedLine,
  recordLine,
  undoMerge,
  type Comparison,
  type MergeEntity,
  type MergeField,
  type MergeRecord,
  type Merged,
  type Pair,
  type PairPage,
} from "../lib/merge";
import { wakeCrm } from "../lib/recycle";
import { Card, STATE_ROW } from "./SettingsCards";

export type DuplicatesHandlers = {
  onEntity: (entity: MergeEntity) => void;
  onRetry: () => void;
  onMore: () => void;
  onCompare: (pair: Pair) => void;
  onBack: () => void;
  onSwap: () => void;
  onPick: (key: string, other: boolean) => void;
  onMerge: () => void;
  onUndo: (done: Merged) => void;
  onOpenRecord?: (id: string) => void;
};

function RecordWords({ record }: { record: MergeRecord }) {
  return (
    <div className="min-w-0 flex-1">
      <p className="text-sm break-words text-foreground">{record.title}</p>
      <p className="mt-0.5 text-xs break-words text-muted-foreground">{recordLine(record)}</p>
    </div>
  );
}

function PairItem({ pair, busy, onCompare }: {
  pair: Pair;
  busy: boolean;
  onCompare: (pair: Pair) => void;
}) {
  return (
    <li className="flex flex-col gap-2 px-4 py-3 sm:flex-row sm:items-center sm:gap-4">
      <RecordWords record={pair.a} />
      <RecordWords record={pair.b} />
      <div className="flex shrink-0 items-center gap-2">
        <Badge tone="neutral">{pair.why}</Badge>
        <Button
          size="sm"
          variant="secondary"
          disabled={busy}
          aria-label={`Compare ${pair.a.title} and ${pair.b.title}`}
          onClick={() => onCompare(pair)}
        >
          Compare
        </Button>
      </div>
    </li>
  );
}

/** One value of one field: a radio. */
function Choice({ field, value, checked, from, busy, onPick }: {
  field: MergeField;
  value: string;
  checked: boolean;
  from: string;
  busy: boolean;
  onPick: () => void;
}) {
  return (
    <Button
      variant="secondary"
      size="none"
      role="radio"
      aria-checked={checked}
      aria-label={`${field.label}: ${value || "empty"}, from ${from}`}
      selected={checked}
      disabled={busy}
      radius="keep"
      layout="flex items-start"
      className="w-full min-w-0 gap-2 rounded-lg px-2.5 py-1.5 text-left text-sm"
      onClick={onPick}
    >
      <Icon name={checked ? "CircleCheck" : "Circle"} size={16} className="mt-0.5 shrink-0" aria-hidden />
      <span className="min-w-0 flex-1">
        <span className="block text-xs text-muted-foreground sm:hidden">{from}</span>
        <span className={`break-words whitespace-pre-wrap ${value ? "" : "text-muted-foreground"}`}>
          {value || "Empty"}
        </span>
      </span>
    </Button>
  );
}

const PART = "border-t border-border/60 px-4 py-3";
const PART_TITLE = "text-xs font-medium text-foreground";
const GRID = "grid gap-x-4 gap-y-1 sm:grid-cols-[10rem_minmax(0,1fr)_minmax(0,1fr)]";

function CompareView({ two, picks, busy, handlers }: {
  two: Comparison;
  picks: ReadonlySet<string>;
  busy: boolean;
  handlers: DuplicatesHandlers;
}) {
  const open = differing(two.fields);
  const same = two.fields.length - open.length;
  return (
    <>
      <div className="flex flex-wrap items-center gap-2 px-4 py-3">
        <Button size="sm" variant="ghost" icon="ArrowLeft" disabled={busy} onClick={handlers.onBack}>
          All duplicates
        </Button>
      </div>
      <div className={`${GRID} ${PART}`}>
        <span className="hidden sm:block" />
        {[two.keep, two.other].map((record, i) => (
          <div key={record.id} className="flex min-w-0 flex-col items-start gap-1 py-1">
            <Badge tone={i === 0 ? "success" : "neutral"}>{i === 0 ? "Stays" : "Goes"}</Badge>
            <RecordWords record={record} />
          </div>
        ))}
        <span className="hidden sm:block" />
        <div>
          <Button size="sm" variant="secondary" icon="ArrowLeftRight" disabled={busy} onClick={handlers.onSwap}>
            Keep the other one
          </Button>
        </div>
      </div>
      <section className={PART} aria-label="The values">
        <h3 className={PART_TITLE}>
          {open.length === 0 ? "The two hold the same values" : "Pick the value to keep"}
        </h3>
        <div className="mt-1 divide-y divide-border/60">
          {open.map((f) => (
            <div key={f.key} role="radiogroup" aria-label={f.label} className={`${GRID} py-2`}>
              <span className="text-xs text-muted-foreground sm:pt-0.5">{f.label}</span>
              <Choice field={f} value={f.keep} checked={!picks.has(f.key)} busy={busy}
                from={two.keep.title} onPick={() => handlers.onPick(f.key, false)} />
              <Choice field={f} value={f.other} checked={picks.has(f.key)} busy={busy}
                from={two.other.title} onPick={() => handlers.onPick(f.key, true)} />
            </div>
          ))}
        </div>
        {same > 0 && open.length > 0 && (
          <p className="mt-1 text-xs text-muted-foreground">
            {same === 1 ? "1 more field is" : `${same} more fields are`} the same.
          </p>
        )}
      </section>
      <section className={`${PART} space-y-1 text-xs text-muted-foreground`} aria-label="What moves">
        <h3 className={PART_TITLE}>What moves to {two.keep.title}</h3>
        <p>{two.moves.length > 0 ? two.moves.join(" · ") : "Nothing moves."}</p>
        {two.notes.map((note) => (
          <p key={note}>{note}</p>
        ))}
        {two.refusal && (
          <p role="alert" className="text-destructive">
            {two.refusal}
          </p>
        )}
      </section>
      <div className={`${PART} flex flex-wrap gap-2`}>
        <Button size="sm" icon="Combine" loading={busy} disabled={busy || two.refusal !== null}
          onClick={handlers.onMerge}>
          Merge
        </Button>
        <Button size="sm" variant="ghost" disabled={busy} onClick={handlers.onBack}>
          Cancel
        </Button>
      </div>
    </>
  );
}

/** The card, drawn from what the caller holds. A test renders it. */
export function DuplicatesView({
  entity,
  data,
  error,
  extra = [],
  busy = false,
  two = null,
  picks = new Set(),
  done = null,
  undone = null,
  actionError = null,
  handlers,
}: {
  entity: MergeEntity;
  data?: PairPage;
  error: string | null;
  /** The pairs of the pages after the first, in order. */
  extra?: Pair[];
  busy?: boolean;
  two?: Comparison | null;
  /** The fields whose value comes from the record that goes. */
  picks?: ReadonlySet<string>;
  done?: Merged | null;
  /** What an Undo brought back, in one sentence. */
  undone?: string | null;
  actionError?: string | null;
  handlers: DuplicatesHandlers;
}) {
  const rows = [...(data?.rows ?? []), ...extra];
  return (
    <Card
      title={DUP_TITLE}
      note={DUP_NOTE}
      stack
      action={
        two ? undefined : (
          <SelectButton
            label="Which records"
            value={entity}
            options={ENTITY_CHOICES}
            disabled={busy}
            onChange={(value) => handlers.onEntity(value as MergeEntity)}
          />
        )
      }
    >
      {(done || undone) && (
        <div
          role="status"
          className="flex flex-wrap items-center gap-2 border-b border-border/60 px-4 py-3 text-xs"
        >
          {done ? (
            <>
              <span className="font-medium text-success">{mergedLine(done)}</span>
              {handlers.onOpenRecord && (
                <Button size="sm" variant="ghost" onClick={() => handlers.onOpenRecord?.(done.id)}>
                  Open
                </Button>
              )}
              <Button size="sm" variant="secondary" icon="Undo2" disabled={busy}
                onClick={() => handlers.onUndo(done)}>
                Undo
              </Button>
            </>
          ) : (
            <span className="min-w-0 break-words text-muted-foreground">{undone}</span>
          )}
        </div>
      )}
      {actionError && (
        <p role="alert" className="border-b border-border/60 px-4 py-3 text-xs text-destructive">
          {actionError}
        </p>
      )}
      {two ? (
        <CompareView two={two} picks={picks} busy={busy} handlers={handlers} />
      ) : !data && error ? (
        <div className={STATE_ROW} role="alert">
          <span className="text-destructive">{error}</span>
          <Button size="sm" variant="secondary" onClick={handlers.onRetry}>
            Retry
          </Button>
        </div>
      ) : !data ? (
        <p className={STATE_ROW} role="status">
          Looking for duplicates…
        </p>
      ) : rows.length === 0 ? (
        <p className={STATE_ROW}>{data.capped ? DUP_CAPPED_EMPTY : dupEmpty(entity)}</p>
      ) : (
        <>
          <ul className="divide-y divide-border/60" aria-label="Records that look the same">
            {rows.map((pair) => (
              <PairItem key={`${pair.a.id}${pair.b.id}`} pair={pair} busy={busy}
                onCompare={handlers.onCompare} />
            ))}
          </ul>
          {(rows.length < data.total || data.capped) && (
            <div className="flex flex-wrap items-center gap-2 border-t border-border/60 px-4 py-3 text-xs text-muted-foreground">
              {rows.length < data.total && (
                <>
                  <span>
                    {rows.length} of {data.total}
                  </span>
                  <Button size="sm" variant="secondary" disabled={busy} onClick={handlers.onMore}>
                    Show more
                  </Button>
                </>
              )}
              {data.capped && <span>{DUP_CAPPED}</span>}
            </div>
          )}
        </>
      )}
    </Card>
  );
}

export default function DuplicatesCard({ onOpen }: {
  onOpen?: (entity: MergeEntity, id: string) => void;
}) {
  const [entity, setEntity] = useState<MergeEntity>("leads");
  const res = useCachedResource<PairPage>(`crm:duplicates:${entity}`, () => listPairs(entity));
  const [extra, setExtra] = useState<Pair[]>([]);
  const [busy, setBusy] = useState(false);
  const [two, setTwo] = useState<Comparison | null>(null);
  const [picks, setPicks] = useState<ReadonlySet<string>>(new Set());
  const [asking, setAsking] = useState(false);
  const [done, setDone] = useState<Merged | null>(null);
  const [undone, setUndone] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const show = async (keep: string, other: string) => {
    const read = await compare(entity, keep, other);
    setTwo(read);
    setPicks(new Set(firstPicks(read.fields)));
  };
  const act = async (run: () => Promise<void>) => {
    setBusy(true);
    setActionError(null);
    try {
      await run();
    } catch (error) {
      setActionError(failureWords(error, TRY_AGAIN));
      // Another person was first, so what is on the screen is old.
      if (error instanceof CrmError && (error.status === 404 || error.status === 409)) {
        setTwo(null);
        setExtra([]);
        res.refresh();
      }
    } finally {
      setBusy(false);
    }
  };
  const changed = () => {
    setTwo(null);
    setExtra([]);
    wakeCrm();
  };
  const ask = two ? mergeCopy(entity, two) : null;
  // The result, the Undo and the two records are at the top of the card.
  const page = useRef<HTMLDivElement>(null);
  useEffect(() => {
    page.current?.scrollTo?.({ top: 0 });
  }, [two, done, undone, actionError]);

  return (
    <div ref={page} className="flex-1 space-y-6 overflow-y-auto p-4 sm:p-6">
      <DuplicatesView
        entity={entity}
        data={res.data}
        error={res.error}
        extra={extra}
        busy={busy}
        two={two}
        picks={picks}
        done={done}
        undone={undone}
        actionError={actionError}
        handlers={{
          onEntity: (next) => {
            setExtra([]);
            setDone(null);
            setUndone(null);
            setActionError(null);
            setEntity(next);
          },
          onRetry: res.refresh,
          onMore: () =>
            void act(async () => {
              const held = [...(res.data?.rows ?? []), ...extra];
              const size = res.data?.page_size ?? 25;
              const next = await listPairs(entity, Math.floor(held.length / size) + 1);
              const seen = new Set(held.map((p) => p.a.id + p.b.id));
              setExtra([...extra, ...next.rows.filter((p) => !seen.has(p.a.id + p.b.id))]);
            }),
          onCompare: (pair) =>
            void act(async () => {
              setDone(null);
              setUndone(null);
              await show(pair.a.id, pair.b.id);
            }),
          onBack: () => {
            setTwo(null);
            setActionError(null);
          },
          onSwap: () => two && void act(() => show(two.other.id, two.keep.id)),
          onPick: (key, other) =>
            setPicks((was) => {
              const next = new Set(was);
              if (other) next.add(key);
              else next.delete(key);
              return next;
            }),
          onMerge: () => setAsking(true),
          onUndo: (merged) =>
            void act(async () => {
              const said = await undoMerge(merged.change_id);
              setDone(null);
              setUndone(said);
              changed();
            }),
          onOpenRecord: onOpen ? (id) => onOpen(entity, id) : undefined,
        }}
      />
      <ConfirmDialog
        open={asking && ask !== null}
        title={ask?.title ?? ""}
        subject={ask?.subject}
        body={ask?.body ?? ""}
        confirmLabel={ask?.confirm ?? "Merge"}
        confirmVariant="primary"
        icon="Combine"
        busy={busy}
        onCancel={() => setAsking(false)}
        onConfirm={() => {
          setAsking(false);
          if (two)
            void act(async () => {
              setDone(await mergeTwo(entity, two, [...picks]));
              changed();
            });
        }}
      />
    </div>
  );
}
