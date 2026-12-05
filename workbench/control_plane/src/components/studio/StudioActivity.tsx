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
 * shows only when the app declares that create. A posted comment stays at the end of the list
 * until the list shows it in its place (`pendingToShow`, `feedLines`), so a frontier hold or a
 * later page never hides a post that the tab called added.
 *
 * Each read is oldest first. `mergeFeed` shows each item up to the frontier, and "Load more" reads
 * the next page of the stream that sets it. An app may declare some of the reads. Then the tab
 * shows those streams, and its empty words name them only. When one read fails, the tab shows the
 * others and says which one is missing, with Retry.
 * Fence: `StudioActivity.test.ts`.
 */
import { type FormEvent, useCallback, useEffect, useId, useMemo, useRef, useState } from "react";

import FlowChip from "@/components/studio/FlowChip";
import StudioBlockState from "@/components/studio/StudioBlockState";
import Button from "@/components/ui/Button";
import { Textarea } from "@/components/ui/Input";
import { type Row, type StudioDataDoor, type StudioSource, rowsMeta, sourceKey } from "@/lib/studio/dataDoor";
import { WAITING_SENTENCE } from "@/lib/studio/doorWords";
import { fieldSpecs } from "@/lib/studio/packagePreview";
import {
  type FeedStream, type HistoryEntry, type HistoryPage, type NoteEntry, type NotePage, type PendingNote, type RunEntry, type RunPage,
  historySource, joinNotePages, joinPages, joinRunPages, mergeFeed, noteCreateArgs, notesSource, parseHistory,
  feedLines, parseNotes, parseRuns, pendingToShow, postedNote, runsSource,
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

/** What the tab knows when "Load more" runs: the loaded streams and their cursors. */
export interface MoreContext {
  object: string;
  recordId: string;
  notesObject: string | null;
  changes: HistoryPage | null;
  runs: RunPage | null;
  notes: NotePage | null;
}

/**
 * The door source of the next page of `stream`, with the cursor of that stream: the `next` of the
 * changes, of the runs, or the `offset` of the comments. Null when that stream has no next page.
 */
export function moreSource(stream: FeedStream, c: MoreContext): StudioSource | null {
  if (stream === "changes") return c.changes && c.changes.next !== null ? historySource(c.object, c.recordId, c.changes.next) : null;
  if (stream === "runs") return c.runs && c.runs.next !== null ? runsSource(c.object, c.recordId, c.runs.next) : null;
  return c.notesObject && c.notes && c.notes.next !== null ? notesSource(c.notesObject, c.recordId, c.notes.next) : null;
}

/**
 * The alert lines of the streams that did not load while another stream shows. A stream with rows
 * in the cache says that the list can be out of date. Else the line names the streams still shown.
 * When every stream failed, the block state speaks, so this gives no line.
 */
export function partAlerts(
  failed: Readonly<Record<FeedStream, boolean>>, shown: Readonly<Record<FeedStream, boolean>>,
  hasRows: Readonly<Record<FeedStream, boolean>>, allFailed: boolean,
): Array<{ stream: FeedStream; words: string }> {
  if (allFailed) return [];
  const order = ["changes", "runs", "notes"] as const;
  const shownParts = order.filter((s) => shown[s]);
  return order.filter((s) => failed[s]).map((s) => ({ stream: s, words: partFailedWords(s, hasRows[s], shownParts) }));
}

/** The answer of a post, as `postNote` gives it. */
export type PostResult =
  | { ok: true; data?: unknown }
  | { ok: false; message: string }
  | { ok: "waiting"; message: string };

/** What the post box does after a post. */
export interface PostOutcome {
  /** The text that stays in the box. */
  draft: string;
  /** The error under the box, or null. */
  error: string | null;
  /** The quiet words beside the button, or "". */
  notice: string;
  /** Read the comments again. */
  refresh: boolean;
  /** The comment to show until a read returns it, or null. */
  pending: NoteEntry | null;
  /** True when the create answer gave no record id, so `pending` has the local id. */
  local: boolean;
}

/**
 * The post box after a post. A post that the door took clears the box, reads the comments again,
 * and keeps the comment on screen. A refusal keeps the text and shows the words of the server. A
 * post that waits for an approval clears the box, because the approval card holds the post, and
 * shows the words as a note, not as an error.
 */
export function postOutcome(result: PostResult, draft: string, body: string, local: string, now: string): PostOutcome {
  if (result.ok === true) {
    const note = postedNote(result.data, body, local, now);
    return { draft: "", error: null, notice: POSTED, refresh: true, pending: note, local: note.id === local };
  }
  if (result.ok === "waiting") return { draft: "", error: null, notice: result.message, refresh: false, pending: null, local: false };
  return { draft, error: result.message, notice: "", refresh: false, pending: null, local: false };
}

/** The pages that a "Load more" read can give. */
export type MorePage =
  | { stream: "changes"; page: HistoryPage }
  | { stream: "runs"; page: RunPage }
  | { stream: "notes"; page: NotePage };

/**
 * The page of the rows that a "Load more" read of `stream` gave, or null when the answer is no page.
 * A comment page takes its `offset` from `source.args.offset`, the offset that the read sent, so
 * its `next` is that offset plus the rows read.
 */
export function parseMore(
  stream: FeedStream, rows: readonly Row[], source: StudioSource, fields: ReturnType<typeof fieldSpecs>, recordId: string,
): MorePage | null {
  if (stream === "changes") {
    const page = rows[0] ? parseHistory(rows[0], fields) : null;
    return page ? { stream, page } : null;
  }
  if (stream === "runs") {
    const page = rows[0] ? parseRuns(rows[0]) : null;
    return page ? { stream, page } : null;
  }
  const offset = typeof source.args?.offset === "number" ? source.args.offset : 0;
  const page = parseNotes(rows, recordId, offset, rowsMeta(rows)?.total);
  return page ? { stream, page } : null;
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
  const [pending, setPending] = useState<PendingNote[]>([]);
  const [busy, setBusy] = useState(false);
  const [moreError, setMoreError] = useState<FeedStream | null>(null);

  // A new read of a first page (a write, a refresh) makes the later pages of that stream stale.
  useEffect(() => { setLaterChanges([]); setMoreError(null); }, [changesRead.data, recordId]);
  useEffect(() => { setLaterRuns([]); setMoreError(null); }, [runsRead.data, recordId]);
  useEffect(() => { setLaterNotes([]); setMoreError(null); }, [notesRead.data, recordId]);
  useEffect(() => { setPending([]); }, [recordId]);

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
  // A posted comment shows at the end until the list shows it in its place (review P2-2).
  const posted = useMemo(() => pendingToShow(feed.items, pending, notesRead.data), [feed.items, pending, notesRead.data]);
  const lines = useMemo(() => feedLines(feed.items, posted), [feed.items, posted]);

  const retry = useCallback(() => {
    if (changesFailed) changesRead.refresh();
    if (runsFailed) runsRead.refresh();
    if (notesFailed) notesRead.refresh();
  }, [changesFailed, runsFailed, notesFailed, changesRead, runsRead, notesRead]);

  const onPosted = useCallback((note: NoteEntry, local: boolean) => {
    setPending((p) => [...p, { note, local, readAtPost: notesRead.data }]);
    notesRead.refresh();
  }, [notesRead]);

  const loadMore = useCallback(async () => {
    const stream = feed.more;
    if (stream === null || busy) return;
    const source = moreSource(stream, { object: object.name, recordId, notesObject, changes, runs, notes });
    if (!source) return;
    setBusy(true);
    setMoreError(null);
    try {
      const more = parseMore(stream, await door.read(source), source, fields, recordId);
      if (more === null) setMoreError(stream);
      else if (more.stream === "changes") setLaterChanges((p) => [...p, more.page]);
      else if (more.stream === "runs") setLaterRuns((p) => [...p, more.page]);
      else setLaterNotes((p) => [...p, more.page]);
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
  const alerts = partAlerts(failedOf, shownOf, { changes: changes !== null, runs: runs !== null, notes: notes !== null }, allFailed);
  const shown = allFailed ? declared : { history: shownOf.changes, runs: shownOf.runs, notes: shownOf.notes };
  const error = allFailed ? changesRead.error ?? runsRead.error ?? notesRead.error ?? "bad answer" : null;
  const count = lines.length;
  return (
    <section aria-label="Activity" className="min-w-0 space-y-2" data-activity={recordId}>
      <StudioBlockState
        loading={loading && !allFailed} error={error}
        forbidden={false} rows={loading ? 0 : count} filtersActive={false}
        noun={activityNoun(shown, allFailed)} onRetry={retry} />
      {alerts.length && !loading ? (
        <div role="alert" className="flex flex-wrap items-center gap-2">
          {alerts.map((a) => <p key={a.stream} className="text-xs text-destructive">{a.words}</p>)}
          <Button variant="secondary" size="sm" onClick={retry}>Retry</Button>
        </div>
      ) : null}
      {!loading && count ? (
        <>
          <p className={NOTE}>Oldest first</p>
          <ol aria-label="Activity of this record" className="space-y-2">
            {lines.map((it) => (it.kind === "change"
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
        <NoteComposer notes={notesObject} recordId={recordId} door={door} onPosted={onPosted} />
      ) : null}
    </section>
  );
}

/**
 * Post one comment: `door.run` of the declared `object:<notes>.create`, with `on` and `body` only.
 * It never throws. A post that waits for an approval gives `ok: "waiting"`. A refusal gives the
 * words of the server, or `POST_FAILED` when it has none. An empty text posts nothing.
 */
export async function postNote(door: StudioDataDoor, notes: string, recordId: string, text: string): Promise<PostResult> {
  const body = text.trim();
  if (!body) return { ok: false, message: POST_FAILED };
  try {
    const result = await door.run(`object:${notes}.create`, noteCreateArgs(recordId, body));
    if (result.ok) return { ok: true, data: result.data };
    if (result.message === WAITING_SENTENCE) return { ok: "waiting", message: WAITING_SENTENCE };
    return { ok: false, message: result.message?.trim() || POST_FAILED };
  } catch {
    return { ok: false, message: POST_FAILED };
  }
}

/** The state of the post box. */
export interface BoxState {
  draft: string;
  error: string | null;
  notice: string;
}

/**
 * One post of the box, from its state: `postNote`, then `postOutcome`. It gives the next state of
 * the box and the comment to hand to the tab, or null. An empty text posts nothing.
 */
export async function runPost(
  box: BoxState, door: StudioDataDoor, notes: string, recordId: string, local: string, now: string,
): Promise<{ box: BoxState; posted: { note: NoteEntry; local: boolean } | null }> {
  const body = box.draft.trim();
  if (!body) return { box, posted: null };
  const next = postOutcome(await postNote(door, notes, recordId, body), box.draft, body, local, now);
  return {
    box: { draft: next.draft, error: next.error, notice: next.notice },
    posted: next.refresh && next.pending ? { note: next.pending, local: next.local } : null,
  };
}

/**
 * The post box: a text area and "Add comment". It posts with `runPost`, and takes the next state
 * of the box from it. A second click while a post runs does nothing.
 */
export function NoteComposer({ notes, recordId, door, onPosted }: {
  notes: string; recordId: string; door: StudioDataDoor; onPosted: (note: NoteEntry, local: boolean) => void;
}) {
  const id = useId();
  const [box, setBox] = useState<BoxState>({ draft: "", error: null, notice: "" });
  const [posting, setPosting] = useState(false);
  const seq = useRef(0);
  const body = box.draft.trim();

  const post = useCallback(async (e: FormEvent) => {
    e.preventDefault();
    if (posting || !body) return;
    setPosting(true);
    seq.current += 1;
    const out = await runPost(box, door, notes, recordId, `posted:${id}:${seq.current}`, new Date().toISOString());
    setPosting(false);
    setBox(out.box);
    if (out.posted) onPosted(out.posted.note, out.posted.local);
  }, [posting, body, box, door, notes, recordId, onPosted, id]);

  return (
    <form aria-label="Add a comment" className="space-y-2 pt-1" onSubmit={post} data-note-composer={notes}>
      <label htmlFor={`${id}-body`} className="block text-xs font-medium text-muted-foreground">Comment</label>
      <Textarea id={`${id}-body`} rows={3} className="w-full" value={box.draft} readOnly={posting}
        aria-invalid={box.error ? true : undefined} aria-describedby={box.error ? `${id}-error` : undefined}
        onChange={(e) => setBox({ draft: e.target.value, error: box.error, notice: "" })} />
      {box.error ? <p id={`${id}-error`} role="alert" className="text-xs text-destructive">{box.error}</p> : null}
      <div className="flex flex-wrap items-center gap-2">
        <Button type="submit" variant="primary" size="sm" loading={posting} disabled={!body}>
          {posting ? "Posting…" : "Add comment"}
        </Button>
        <p role="status" className={NOTE}>{box.notice}</p>
      </div>
    </form>
  );
}
