"use client";

/**
 * The Activity tab of a Studio record (STU-C4b, STU-D22c-2, STU-D22b-2, `ai_studio.md` §14): the
 * changes of one record, the workflow runs that it started and its comments, in time order. It
 * draws what the model (`lib/studio/historyFeed.ts`) gives, and it holds no rule of its own.
 *
 * ⚠️ THE READ. The page reads through the door only: `door.read` with `object:<name>.history`
 * (C4a-2), `object:<name>.runs` (D22c-1) and the list of the notes object (D22b-1, `notesSource`).
 * The door applies the checks of a get or a list, the row rules of the viewer and the hide of C8.
 * This file never reads the record, the change table or the run table. A line exists only for an
 * item that the door sent.
 *
 * ⚠️ THE WRITE. The one write is a post: `door.run` of the declared `object:<notes>.create`, with
 * `on` and `body` only (`noteCreateArgs`). The store fills the author and the time. The post box
 * shows only when the app declares that create.
 *
 * Each read is oldest first. `mergeFeed` shows each item up to the frontier, and "Load more" reads
 * the next page of the stream that sets it. An app may declare some of the reads. Then the tab
 * shows those streams, and its empty words name them only. When one read fails, the tab shows the
 * others and says which one is missing, with Retry.
 * Fence: `StudioActivity.test.ts`.
 */
import { type FormEvent, useCallback, useEffect, useId, useMemo, useState } from "react";

import FlowChip from "@/components/studio/FlowChip";
import StudioBlockState from "@/components/studio/StudioBlockState";
import Button from "@/components/ui/Button";
import { Textarea } from "@/components/ui/Input";
import { type Row, type StudioDataDoor, rowsMeta, sourceKey } from "@/lib/studio/dataDoor";
import { fieldSpecs } from "@/lib/studio/packagePreview";
import {
  type FeedStream, type HistoryEntry, type HistoryPage, type NoteEntry, type NotePage, type RunEntry, type RunPage,
  historySource, joinNotePages, joinPages, joinRunPages, mergeFeed, noteCreateArgs, notesSource, parseHistory,
  parseNotes, parseRuns, runsSource,
} from "@/lib/studio/historyFeed";
import { type ActivityReads, activityShown } from "@/lib/studio/recordPageModel";
import type { ObjectRow } from "@/lib/studio/realDoor";
import { useCachedResource } from "@/lib/useCachedResource";

export interface StudioActivityProps {
  object: ObjectRow;
  recordId: string;
  door: StudioDataDoor;
  /** The reads that the app declares (`activityReads`). With none, the tab is not drawn. */
  reads: ActivityReads;
}

const NOTE = "text-xs text-muted-foreground";
const ITEM = "rounded-lg border border-border bg-card px-3 py-2";

/** The noun of each stream, in the words of the tab. */
const STREAM_NOUN: Readonly<Record<FeedStream, string>> = { changes: "changes", runs: "runs", notes: "comments" };

/** "a", "a or b", "a, b or c". */
function joinWords(words: readonly string[], last: "or" | "and"): string {
  if (words.length <= 1) return words[0] ?? "";
  return `${words.slice(0, -1).join(", ")} ${last} ${words[words.length - 1]}`;
}

/**
 * The noun of the states: what the tab holds. `shown` is the reads that the tab can show now: the
 * declared reads, less a read that failed while another one loaded. When every read failed,
 * `allFailed` makes the noun name each declared read.
 */
export function activityNoun(shown: { history: boolean; runs: boolean; notes?: boolean }, allFailed = false): string {
  const words = [
    ...(shown.history ? [STREAM_NOUN.changes] : []),
    ...(shown.runs ? [STREAM_NOUN.runs] : []),
    ...(shown.notes ? [STREAM_NOUN.notes] : []),
  ];
  return words.length ? joinWords(words, allFailed ? "and" : "or") : "changes";
}

/** The words of a stream in a sentence about the list. */
const STREAM_LIST_WORDS: Readonly<Record<FeedStream, string>> = {
  changes: "the changes", runs: "the workflow runs", notes: "the comments",
};

/** The words of a stream that did not load, while the other streams show. */
export const PART_FAILED: Readonly<Record<FeedStream, string>> = {
  changes: "The changes of this record did not load",
  runs: "The workflow runs of this record did not load",
  notes: "The comments of this record did not load",
};

/** The words when a later read of a stream fails and the cache still holds its rows. */
export const PART_STALE: Readonly<Record<FeedStream, string>> = {
  changes: "The newest changes did not load, so the list can be out of date.",
  runs: "The newest workflow runs did not load, so the list can be out of date.",
  notes: "The newest comments did not load, so the list can be out of date.",
};

/**
 * The words of one stream that did not load. With rows in the cache, the list can be out of date.
 * Else the words name the streams that the list still shows (`others`). With no `others`, the
 * other stream of the two first streams.
 */
export function partFailedWords(stream: FeedStream, hasRows: boolean, others?: readonly FeedStream[]): string {
  if (hasRows) return PART_STALE[stream];
  const rest = others ?? [stream === "changes" ? "runs" : "changes"];
  return `${PART_FAILED[stream]}, so the list shows only ${joinWords(rest.map((s) => STREAM_LIST_WORDS[s]), "and")}.`;
}

/** The words of a "Load more" that failed, by the stream that it read. */
export const MORE_FAILED: Readonly<Record<FeedStream, string>> = {
  changes: "The next changes did not load. Try again.",
  runs: "The next runs did not load. Try again.",
  notes: "The next comments did not load. Try again.",
};

/** The words of a post that failed when the door gave no words of its own. */
export const POST_FAILED = "The comment did not post. Try again.";

/** The words after a post that the door took. */
export const POSTED = "Comment added.";

/** One change: who, what, when, and a line for each key. */
export function ActivityEntry({ entry }: { entry: HistoryEntry }) {
  return (
    <li data-change={entry.id} data-op={entry.op} className={ITEM}>
      <p className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5 text-xs">
        <span className="min-w-0 break-words font-medium text-foreground">
          {entry.opWord} <span className="font-normal text-muted-foreground">by</span> {entry.who}
        </span>
        {entry.at ? (
          <time dateTime={entry.at} className="text-muted-foreground">{entry.atText}</time>
        ) : null}
      </p>
      {entry.lines.length ? (
        <dl className="mt-1.5 space-y-1 text-xs">
          {entry.lines.map((l) => (
            <div key={l.key} data-key={l.key} className="grid grid-cols-1 gap-x-3 sm:grid-cols-[max-content_1fr]">
              <dt className="font-medium text-muted-foreground">{l.label}</dt>
              <dd className="min-w-0 break-words text-foreground">
                {l.old !== null ? (
                  <>
                    <span className="text-muted-foreground">{l.old}</span>
                    <span aria-hidden="true"> → </span>
                    <span className="sr-only"> to </span>
                  </>
                ) : null}
                {l.next}
              </dd>
            </div>
          ))}
        </dl>
      ) : null}
    </li>
  );
}

/** One run: the sentence, the state chip and the start time. It has no link and no data of the run. */
export function RunLine({ run }: { run: RunEntry }) {
  return (
    <li data-run={run.id} data-trigger={run.trigger} className={ITEM}>
      <p className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 text-xs">
        <span className="min-w-0 break-words font-medium text-foreground">{run.sentence}</span>
        <span className="flex flex-wrap items-center gap-2">
          <FlowChip state={run.state} />
          {run.at ? <time dateTime={run.at} className="text-muted-foreground">{run.atText}</time> : null}
        </span>
      </p>
    </li>
  );
}

/**
 * One comment: who posted, when, and the text. The text is plain text: React writes it as text,
 * never as HTML, and `whitespace-pre-wrap` keeps its line breaks. The list answer holds no `via`,
 * so the line names no origin of the post.
 */
export function NoteLine({ note }: { note: NoteEntry }) {
  return (
    <li data-note={note.id} className={ITEM}>
      <p className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5 text-xs">
        <span className="min-w-0 break-words font-medium text-foreground">
          <span className="font-normal text-muted-foreground">Comment by</span> {note.author}
        </span>
        {note.at ? <time dateTime={note.at} className="text-muted-foreground">{note.atText}</time> : null}
      </p>
      <p className="mt-1.5 min-w-0 whitespace-pre-wrap break-words text-sm text-foreground">{note.body}</p>
    </li>
  );
}

export default function StudioActivity({ object, recordId, door, reads }: StudioActivityProps) {
  const fields = useMemo(() => fieldSpecs(object), [object]);
  const notesObject = reads.notes?.object ?? null;
  const canPost = reads.notes?.create === true;
  const firstChanges = useMemo(() => historySource(object.name, recordId, null), [object.name, recordId]);
  const firstRuns = useMemo(() => runsSource(object.name, recordId, null), [object.name, recordId]);
  const firstNotes = useMemo(
    () => (notesObject ? notesSource(notesObject, recordId, 0) : null), [notesObject, recordId]);
  const changesRead = useCachedResource<Row[]>(
    reads.history ? sourceKey(door, firstChanges) : null, () => door.read(firstChanges));
  const runsRead = useCachedResource<Row[]>(
    reads.runs ? sourceKey(door, firstRuns) : null, () => door.read(firstRuns));
  const notesRead = useCachedResource<Row[]>(
    firstNotes ? sourceKey(door, firstNotes) : null, () => (firstNotes ? door.read(firstNotes) : Promise.resolve([])));
  const [laterChanges, setLaterChanges] = useState<HistoryPage[]>([]);
  const [laterRuns, setLaterRuns] = useState<RunPage[]>([]);
  const [laterNotes, setLaterNotes] = useState<NotePage[]>([]);
  const [busy, setBusy] = useState(false);
  const [moreError, setMoreError] = useState<FeedStream | null>(null);

  // A new read of a first page (a write, a refresh) makes the later pages of that stream stale.
  useEffect(() => { setLaterChanges([]); setMoreError(null); }, [changesRead.data, recordId]);
  useEffect(() => { setLaterRuns([]); setMoreError(null); }, [runsRead.data, recordId]);
  useEffect(() => { setLaterNotes([]); setMoreError(null); }, [notesRead.data, recordId]);

  const changesFirst = useMemo(
    () => (changesRead.data?.[0] ? parseHistory(changesRead.data[0], fields) : null), [changesRead.data, fields]);
  const runsFirst = useMemo(() => (runsRead.data?.[0] ? parseRuns(runsRead.data[0]) : null), [runsRead.data]);
  const notesFirst = useMemo(
    () => (notesRead.data !== undefined ? parseNotes(notesRead.data, recordId, 0, rowsMeta(notesRead.data)?.total) : null),
    [notesRead.data, recordId]);
  const changes = useMemo(() => (changesFirst ? joinPages(changesFirst, laterChanges) : null), [changesFirst, laterChanges]);
  const runs = useMemo(() => (runsFirst ? joinRunPages(runsFirst, laterRuns) : null), [runsFirst, laterRuns]);
  const notes = useMemo(() => (notesFirst ? joinNotePages(notesFirst, laterNotes) : null), [notesFirst, laterNotes]);

  const declared = { history: reads.history, runs: reads.runs, notes: notesObject !== null };
  const changesFailed = reads.history && (changesRead.error !== null || (changesRead.data !== undefined && changesFirst === null));
  const runsFailed = reads.runs && (runsRead.error !== null || (runsRead.data !== undefined && runsFirst === null));
  const notesFailed = declared.notes && (notesRead.error !== null || (notesRead.data !== undefined && notesFirst === null));
  const loading = (reads.history && !changes && !changesFailed) || (reads.runs && !runs && !runsFailed)
    || (declared.notes && !notes && !notesFailed);
  const allFailed = (!reads.history || changesFailed) && (!reads.runs || runsFailed) && (!declared.notes || notesFailed);
  const feed = useMemo(() => mergeFeed(changes, runs, notes), [changes, runs, notes]);

  const retry = useCallback(() => {
    if (changesFailed) changesRead.refresh();
    if (runsFailed) runsRead.refresh();
    if (notesFailed) notesRead.refresh();
  }, [changesFailed, runsFailed, notesFailed, changesRead, runsRead, notesRead]);

  const loadMore = useCallback(async () => {
    const stream = feed.more;
    if (stream === null || busy) return;
    setBusy(true);
    setMoreError(null);
    try {
      if (stream === "changes" && changes && changes.next !== null) {
        const rows = await door.read(historySource(object.name, recordId, changes.next));
        const more = rows[0] ? parseHistory(rows[0], fields) : null;
        if (more) setLaterChanges((p) => [...p, more]); else setMoreError(stream);
      } else if (stream === "runs" && runs && runs.next !== null) {
        const rows = await door.read(runsSource(object.name, recordId, runs.next));
        const more = rows[0] ? parseRuns(rows[0]) : null;
        if (more) setLaterRuns((p) => [...p, more]); else setMoreError(stream);
      } else if (stream === "notes" && notesObject && notes && notes.next !== null) {
        const rows = await door.read(notesSource(notesObject, recordId, notes.next));
        const more = parseNotes(rows, recordId, notes.next, rowsMeta(rows)?.total);
        if (more) setLaterNotes((p) => [...p, more]); else setMoreError(stream);
      }
    } catch {
      setMoreError(stream);
    } finally {
      setBusy(false);
    }
  }, [feed.more, busy, changes, runs, notes, notesObject, door, object.name, recordId, fields]);

  const label = object.label ?? object.name;
  if (!activityShown(reads)) {
    return <p role="status" className={NOTE}>This app does not declare the history or the runs of {label}, so it cannot show the activity.</p>;
  }
  const failedOf: Record<FeedStream, boolean> = { changes: changesFailed, runs: runsFailed, notes: notesFailed };
  const shownOf: Record<FeedStream, boolean> = {
    changes: reads.history && !changesFailed, runs: reads.runs && !runsFailed, notes: declared.notes && !notesFailed,
  };
  const failedParts = allFailed ? [] : (["changes", "runs", "notes"] as const).filter((s) => failedOf[s]);
  const shownParts = (["changes", "runs", "notes"] as const).filter((s) => shownOf[s]);
  const rowsOf: Record<FeedStream, unknown> = { changes, runs, notes };
  const shown = allFailed ? declared : { history: shownOf.changes, runs: shownOf.runs, notes: shownOf.notes };
  const error = allFailed ? changesRead.error ?? runsRead.error ?? notesRead.error ?? "bad answer" : null;
  return (
    <section aria-label="Activity" className="min-w-0 space-y-2" data-activity={recordId}>
      <StudioBlockState
        loading={loading && !allFailed} error={error}
        forbidden={false} rows={loading ? 0 : feed.items.length} filtersActive={false}
        noun={activityNoun(shown, allFailed)} onRetry={retry} />
      {failedParts.length && !loading ? (
        <div role="alert" className="flex flex-wrap items-center gap-2">
          {failedParts.map((part) => (
            <p key={part} className="text-xs text-destructive">{partFailedWords(part, rowsOf[part] !== null, shownParts)}</p>
          ))}
          <Button variant="secondary" size="sm" onClick={retry}>Retry</Button>
        </div>
      ) : null}
      {!loading && feed.items.length ? (
        <>
          <p className={NOTE}>Oldest first</p>
          <ol aria-label="Activity of this record" className="space-y-2">
            {feed.items.map((it) => (it.kind === "change"
              ? <ActivityEntry key={it.key} entry={it.change} />
              : it.kind === "run" ? <RunLine key={it.key} run={it.run} /> : <NoteLine key={it.key} note={it.note} />))}
          </ol>
        </>
      ) : null}
      {!loading && moreError ? <p role="alert" className="text-xs text-destructive">{MORE_FAILED[moreError]}</p> : null}
      {!loading && feed.more !== null ? (
        <Button variant="secondary" size="sm" loading={busy} onClick={loadMore}>Load more</Button>
      ) : null}
      {canPost && notesObject ? (
        <NoteComposer notes={notesObject} recordId={recordId} door={door} onPosted={notesRead.refresh} />
      ) : null}
    </section>
  );
}

/**
 * Post one comment: `door.run` of the declared `object:<notes>.create`, with `on` and `body` only.
 * It never throws. A refusal gives the words of the server, or `POST_FAILED` when it has none. An
 * empty text posts nothing.
 */
export async function postNote(
  door: StudioDataDoor, notes: string, recordId: string, text: string,
): Promise<{ ok: true } | { ok: false; message: string }> {
  const body = text.trim();
  if (!body) return { ok: false, message: POST_FAILED };
  try {
    const result = await door.run(`object:${notes}.create`, noteCreateArgs(recordId, body));
    return result.ok ? { ok: true } : { ok: false, message: result.message?.trim() || POST_FAILED };
  } catch {
    return { ok: false, message: POST_FAILED };
  }
}

/**
 * The post box: a text area and "Add comment". It posts through `door.run` of the declared
 * `object:<notes>.create`, with `on` and `body` only. A second click while a post runs does
 * nothing. A failed post keeps the text and shows the words of the server under the box.
 */
export function NoteComposer({ notes, recordId, door, onPosted }: {
  notes: string; recordId: string; door: StudioDataDoor; onPosted: () => void;
}) {
  const id = useId();
  const [draft, setDraft] = useState("");
  const [posting, setPosting] = useState(false);
  const [postError, setPostError] = useState<string | null>(null);
  const [posted, setPosted] = useState(false);
  const body = draft.trim();

  const post = useCallback(async (e: FormEvent) => {
    e.preventDefault();
    if (posting || !body) return;
    setPosting(true);
    setPostError(null);
    setPosted(false);
    const result = await postNote(door, notes, recordId, body);
    setPosting(false);
    if (result.ok) {
      setDraft("");
      setPosted(true);
      onPosted();
    } else {
      setPostError(result.message);
    }
  }, [posting, body, door, notes, recordId, onPosted]);

  return (
    <form aria-label="Add a comment" className="space-y-2 pt-1" onSubmit={post} data-note-composer={notes}>
      <label htmlFor={`${id}-body`} className="block text-xs font-medium text-muted-foreground">Comment</label>
      <Textarea id={`${id}-body`} rows={3} className="w-full" value={draft} readOnly={posting}
        aria-invalid={postError ? true : undefined} aria-describedby={postError ? `${id}-error` : undefined}
        onChange={(e) => { setDraft(e.target.value); setPosted(false); }} />
      {postError ? <p id={`${id}-error`} role="alert" className="text-xs text-destructive">{postError}</p> : null}
      <div className="flex flex-wrap items-center gap-2">
        <Button type="submit" variant="primary" size="sm" loading={posting} disabled={!body}>
          {posting ? "Posting…" : "Add comment"}
        </Button>
        <p role="status" className={NOTE}>{posted ? POSTED : ""}</p>
      </div>
    </form>
  );
}
