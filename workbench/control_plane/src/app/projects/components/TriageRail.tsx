"use client";

/**
 * TriageRail — the front door's queue, above the board (WS-27u).
 *
 * Spec: `ai-company-brain/specs/project_management_app.md` §9.1 (WS-27u).
 *
 * Lists the selected project's pending captures (plus snoozes whose time has
 * come — the server decides that by reading `snoozed_until`, nothing here
 * polls) with the four rulings: accept → pick a lane, decline, mark duplicate
 * → task picker, snooze → a day. Every ruling is a POST to the intake
 * endpoints; the rail never edits a task directly, so the gateway's guards —
 * in-place flip, permanent wrapper, R5 — are the only implementation.
 *
 * Renders nothing when the queue is empty: a rail announcing an empty queue
 * on every project would be noise, and the badge on the collapsed bar is the
 * count that matters.
 *
 * WS-SF SF-4 (`software_factory.md` §3.4): an item with a triage verdict gets
 * one more line, with the verdict, its reason and its candidate. Accept runs
 * the one-click act of the verdict, and Dismiss hides the line. The four
 * rulings stay. The verdicts come through `readVerdicts`
 * (`lib/triageVerdict.ts`), which reads `GET /projects/intake/verdicts`
 * (SF-4d). That route is dark behind `TRIAGE_VERDICT_ORGS`. With no rows, or
 * a failed read, the rail draws what it drew before.
 */

import { displayRowProject } from "../lib/personalTree";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import Icon from "@/components/Icon";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import Input from "@/components/ui/Input";

import { intakeApi, projectsApi, type StatusRow } from "../lib/api";
import {
  acceptTargets,
  describeSource,
  duplicateTargets,
  snoozeInstant,
  sortQueue,
  type IntakeItem,
} from "../lib/intake";
import { isSearchableQuery, type Hit } from "../lib/search";
import {
  primaryAct,
  readVerdicts as readRouteVerdicts,
  rememberUndone,
  candidateLabel,
  reportedLine,
  reportsLine,
  rungChip,
  shownVerdicts,
  suggestedPlace,
  verdictLabel,
  verdictsOrNone,
  type ReadVerdicts,
  type TriageVerdict,
} from "../lib/triageVerdict";

type Ruling = "accept" | "duplicate" | "snooze";

interface Props {
  projectId: string;
  /** The selected root's statuses — the accept picker's lanes. */
  statuses: StatusRow[];
  /** Open the capture in the task panel. */
  onOpenTask?: (taskId: string) => void;
  /** A ruling landed — the board may now be stale (an accept adds a card). */
  onResolved?: () => void;
  /**
   * SF-4: the one read of the verdicts. The default reads the route of
   * SF-4d. A test or a capture rig passes its own rows.
   */
  readVerdicts?: ReadVerdicts;
}

/** What the rail reads of a candidate or an epic. */
export interface TaskBrief {
  title: string;
  number: number | null;
}

/** The note after an attach, with its Undo. */
interface Attached {
  taskId: string;
  targetId: string;
  targetTitle: string | null;
  count: number | null;
}

export function TriageRail({
  projectId,
  statuses,
  onOpenTask,
  onResolved,
  readVerdicts = readRouteVerdicts,
}: Props) {
  const [items, setItems] = useState<IntakeItem[]>([]);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  // Which item has which picker open. One at a time, because two open pickers
  // is two half-made rulings.
  const [picking, setPicking] = useState<{ taskId: string; ruling: Ruling } | null>(
    null
  );
  const [duplicateQuery, setDuplicateQuery] = useState("");
  const [hits, setHits] = useState<Hit[]>([]);
  const [snoozeDay, setSnoozeDay] = useState("");
  // SF-4. The verdict rows, the items whose line the member dismissed in this
  // view, the reads behind each line (null: the member cannot read it), and
  // the last attach, which keeps its Undo until the next ruling.
  const [verdicts, setVerdicts] = useState<TriageVerdict[]>([]);
  const [dismissed, setDismissed] = useState<ReadonlySet<string>>(new Set());
  const [tasks, setTasks] = useState<Record<string, TaskBrief | null>>({});
  const [counts, setCounts] = useState<Record<string, number | null>>({});
  const [projectNames, setProjectNames] = useState<Record<string, string | null>>({});
  const [attached, setAttached] = useState<Attached | null>(null);
  const [undoneTick, setUndoneTick] = useState(0);

  const load = useCallback(async () => {
    try {
      const res = await intakeApi.queue({ project_id: projectId });
      setItems(sortQueue(res.rows));
    } catch {
      // A board that works without its rail beats a board that refuses to
      // load because the queue did not.
      setItems([]);
    }
    // A failed read (SF-4d) gives no verdicts: the state before SF-4. The
    // rulings still work.
    setVerdicts(await verdictsOrNone(readVerdicts, projectId));
  }, [projectId, readVerdicts]);

  useEffect(() => {
    setPicking(null);
    setError(null);
    setDismissed(new Set());
    setAttached(null);
    void load();
  }, [load]);

  const shown = useMemo(
    () =>
      shownVerdicts(
        projectId,
        items.map((item) => item.id),
        verdicts,
        dismissed
      ),
    // `undoneTick` re-reads the undone pairs after an Undo.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [projectId, items, verdicts, dismissed, undoneTick]
  );

  // Each read is asked once per id, keyed "<kind>:<id>".
  const asked = useRef(new Set<string>());
  useEffect(() => {
    // The reads behind the lines, each the way the app already reads it. A
    // task or project the member cannot read answers 404, and the line hides
    // that part (D12): the rail never names, or ids, what the reader cannot see.
    const once = (key: string) => {
      if (asked.current.has(key)) return false;
      asked.current.add(key);
      return true;
    };
    const readTask = (id: string) => {
      if (!once(`task:${id}`)) return;
      void projectsApi
        .task(id)
        .then((row) =>
          setTasks((t) => ({ ...t, [id]: { title: row.title, number: row.task_number ?? null } }))
        )
        .catch(() => setTasks((t) => ({ ...t, [id]: null })));
    };
    for (const verdict of shown.values()) {
      const target = verdict.target_task_id;
      if (target) readTask(target);
      if (verdict.verdict === "duplicate_of" && target && once(`count:${target}`)) {
        // The relations read serves `report_count`. With no number, no count shows.
        void projectsApi
          .relations(target)
          .then((rel) =>
            setCounts((c) => ({
              ...c,
              [target]: typeof rel.report_count === "number" ? rel.report_count : null,
            }))
          )
          .catch(() => setCounts((c) => ({ ...c, [target]: null })));
      }
      if (verdict.verdict === "new") {
        const pid = verdict.suggested?.project_id;
        if (pid && once(`project:${pid}`)) {
          void projectsApi
            .node(pid)
            .then((row) => setProjectNames((n) => ({ ...n, [pid]: row.name })))
            .catch(() => setProjectNames((n) => ({ ...n, [pid]: null })));
        }
        const epic = verdict.suggested?.epic_id;
        if (epic) readTask(epic);
      }
    }
  }, [shown]);

  function forgetCount(targetId: string) {
    // An attach or an Undo moves the count of this bug, so read it again.
    asked.current.delete(`count:${targetId}`);
    setCounts((c) => {
      const next = { ...c };
      delete next[targetId];
      return next;
    });
  }

  useEffect(() => {
    // The duplicate picker rides the existing search surface — same ranking,
    // same visibility, same escaping as ⌘K.
    const term = duplicateQuery.trim();
    if (!isSearchableQuery(term)) {
      setHits([]);
      return;
    }
    let live = true;
    void projectsApi
      .search(term)
      .then((res) => {
        if (live) setHits(res.rows);
      })
      .catch(() => {
        if (live) setHits([]);
      });
    return () => {
      live = false;
    };
  }, [duplicateQuery]);

  async function rule(taskId: string, action: () => Promise<unknown>) {
    setBusy(taskId);
    setError(null);
    try {
      await action();
      setAttached(null);
      setPicking(null);
      setDuplicateQuery("");
      setSnoozeDay("");
      await load();
      onResolved?.();
    } catch (err) {
      // The gateway's own message — a 422 names the real refusal (a triage
      // destination, a past snooze) better than anything invented here.
      setError(String((err as Error).message));
    } finally {
      setBusy(null);
    }
  }

  function togglePicker(taskId: string, ruling: Ruling) {
    setError(null);
    setPicking((current) =>
      current?.taskId === taskId && current.ruling === ruling
        ? null
        : { taskId, ruling }
    );
  }

  async function attach(item: IntakeItem, targetId: string) {
    setBusy(item.id);
    setError(null);
    try {
      const res = await intakeApi.duplicate(item.id, targetId, true);
      setPicking(null);
      setAttached({
        taskId: item.id,
        targetId,
        targetTitle: tasks[targetId]?.title ?? null,
        count: res.report_count ?? null,
      });
      forgetCount(targetId);
      await load();
      onResolved?.();
    } catch (err) {
      setError(String((err as Error).message));
    } finally {
      setBusy(null);
    }
  }

  async function undoAttach(note: Attached) {
    setBusy(note.taskId);
    setError(null);
    try {
      await intakeApi.undoDuplicate(note.taskId);
      // An undone attach is remembered, so the same pair is never offered again.
      rememberUndone({ projectId, taskId: note.taskId, targetId: note.targetId });
      setUndoneTick((n) => n + 1);
      forgetCount(note.targetId);
      setAttached(null);
      await load();
      onResolved?.();
    } catch (err) {
      setError(String((err as Error).message));
    } finally {
      setBusy(null);
    }
  }

  function dismiss(taskId: string) {
    // Dismiss changes nothing on the server. It hides the verdict line in
    // this view only, and the item stays in the queue as it was.
    setDismissed((current) => new Set(current).add(taskId));
  }

  if (items.length === 0 && !attached) return null;

  return (
    <section className="border-b border-border">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm text-foreground hover:bg-muted"
        aria-expanded={open}
      >
        <Icon name="Inbox" size={16} className="text-primary" />
        <span className="font-medium">Triage</span>
        <Badge tone="primary">{items.length}</Badge>
        <span className="text-xs text-muted-foreground">
          captured, awaiting a ruling
        </span>
        <Icon
          name={open ? "ChevronUp" : "ChevronDown"}
          size={14}
          className="ml-auto text-muted-foreground"
        />
      </button>

      {open ? (
        <ul className="divide-y divide-border">
          {error ? (
            <li className="px-3 py-1.5 text-xs text-destructive">{error}</li>
          ) : null}
          {attached ? (
            <li className="px-3 py-2">
              <AttachedNote
                targetTitle={attached.targetTitle}
                count={attached.count}
                busy={busy === attached.taskId}
                onUndo={() => void undoAttach(attached)}
              />
            </li>
          ) : null}
          {items.map((item) => {
            const picker = picking?.taskId === item.id ? picking.ruling : null;
            const from = describeSource(item.intake);
            const acting = busy === item.id;
            return (
              <li key={item.id} className="px-3 py-2 max-sm:px-2">
                {/* TRG-1: on a phone the acts wrap below the title. A group that cannot
                    wrap leaves the title no width. */}
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                  <button
                    type="button"
                    onClick={() => onOpenTask?.(item.id)}
                    className="min-w-0 grow basis-40 text-left"
                  >
                    <span className="block truncate text-sm text-foreground">
                      {item.title}
                    </span>
                    {from ? (
                      <span className="block truncate text-xs text-muted-foreground">
                        {from}
                      </span>
                    ) : null}
                  </button>
                  {item.intake.status === "snoozed" ? (
                    <Badge tone="warning" icon="AlarmClock">
                      snoozed
                    </Badge>
                  ) : null}
                  {/* No gap on a phone, so the four acts stay on one line at 390 px. */}
                  <div className="flex max-w-full shrink-0 flex-wrap items-center gap-1 max-sm:gap-0">
                    <Button
                      variant="ghost"
                      size="sm"
                      icon="Check"
                      loading={acting}
                      onClick={() => togglePicker(item.id, "accept")}
                    >
                      Accept
                    </Button>
                    <Button
                      variant="ghost"
                      size="sm"
                      icon="X"
                      loading={acting}
                      onClick={() => void rule(item.id, () => intakeApi.decline(item.id))}
                    >
                      Decline
                    </Button>
                    <Button
                      variant="ghost"
                      size="sm"
                      icon="Copy"
                      loading={acting}
                      onClick={() => togglePicker(item.id, "duplicate")}
                    >
                      Duplicate
                    </Button>
                    <Button
                      variant="ghost"
                      size="sm"
                      icon="AlarmClock"
                      loading={acting}
                      onClick={() => togglePicker(item.id, "snooze")}
                    >
                      Snooze
                    </Button>
                  </div>
                </div>

                {(() => {
                  const verdict = shown.get(item.id);
                  const target = verdict?.target_task_id;
                  // D12: a candidate the reader cannot open hides the line.
                  if (!verdict || (target && tasks[target] === null)) return null;
                  const pid = verdict.suggested?.project_id;
                  const epic = verdict.suggested?.epic_id;
                  return (
                    <TriageVerdictLine
                      verdict={verdict}
                      candidate={target ? (tasks[target] ?? undefined) : undefined}
                      reportCount={target ? (counts[target] ?? undefined) : undefined}
                      suggestedProject={pid ? (projectNames[pid] ?? undefined) : undefined}
                      suggestedEpic={epic ? (tasks[epic]?.title ?? undefined) : undefined}
                      busy={acting}
                      onOpenCandidate={target ? () => onOpenTask?.(target) : undefined}
                      onAccept={() => {
                        const act = primaryAct(verdict);
                        if (act.kind === "attach") void attach(item, act.targetId);
                        if (act.kind === "accept_new") {
                          void rule(item.id, () => intakeApi.accept(item.id));
                        }
                      }}
                      onDismiss={() => dismiss(item.id)}
                    />
                  );
                })()}

                {picker === "accept" ? (
                  <div className="mt-2 flex flex-wrap items-center gap-1">
                    <span className="text-xs text-muted-foreground">Into:</span>
                    {acceptTargets(statuses).map((status) => (
                      <Button
                        key={status.id}
                        variant="secondary"
                        size="sm"
                        loading={acting}
                        onClick={() =>
                          void rule(item.id, () => intakeApi.accept(item.id, status.id))
                        }
                      >
                        {status.name}
                      </Button>
                    ))}
                  </div>
                ) : null}

                {picker === "duplicate" ? (
                  <div className="mt-2 space-y-1">
                    <Input
                      inputSize="sm"
                      icon="Search"
                      autoFocus
                      value={duplicateQuery}
                      onChange={(e) => setDuplicateQuery(e.target.value)}
                      placeholder="Find the task this duplicates…"
                      aria-label="Find the original task"
                    />
                    {duplicateTargets(hits, item.id).map((hit) => (
                      <button
                        key={hit.id}
                        type="button"
                        onClick={() =>
                          void rule(item.id, () => intakeApi.duplicate(item.id, hit.id))
                        }
                        className="flex w-full items-center gap-2 rounded-md px-2 py-1 text-left text-xs text-foreground hover:bg-muted"
                      >
                        <span className="min-w-0 truncate">{hit.title}</span>
                        {hit.project_name ? (
                          <span className="ml-auto max-w-1/2 shrink-0 truncate text-muted-foreground">
                            {displayRowProject(hit)}
                          </span>
                        ) : null}
                      </button>
                    ))}
                  </div>
                ) : null}

                {picker === "snooze" ? (
                  <div className="mt-2 flex items-center gap-2">
                    <Input
                      inputSize="sm"
                      type="date"
                      autoFocus
                      value={snoozeDay}
                      onChange={(e) => setSnoozeDay(e.target.value)}
                      aria-label="Snooze until"
                    />
                    <Button
                      variant="secondary"
                      size="sm"
                      loading={acting}
                      disabled={!snoozeInstant(snoozeDay)}
                      onClick={() => {
                        const until = snoozeInstant(snoozeDay);
                        if (until) {
                          void rule(item.id, () => intakeApi.snooze(item.id, until));
                        }
                      }}
                    >
                      Snooze
                    </Button>
                  </div>
                ) : null}
              </li>
            );
          })}
        </ul>
      ) : null}
    </section>
  );
}

interface VerdictLineProps {
  verdict: TriageVerdict | undefined;
  /** The candidate's number and title. Undefined while it loads. */
  candidate?: TaskBrief;
  /** The CURRENT report count of a known bug. Undefined: no count shows. */
  reportCount?: number;
  /** The names of the suggested project and epic, when the member can read them. */
  suggestedProject?: string;
  suggestedEpic?: string;
  busy?: boolean;
  onOpenCandidate?: () => void;
  onAccept: () => void;
  onDismiss: () => void;
}

/**
 * SF-4: the verdict line of one item.
 *
 * - A duplicate reads "Same as #N title, 2 reports", with Accept duplicate.
 * - A related task shows its title as a link and a sentence, with no Accept.
 * - A new bug shows "Suggested: Project > Epic" and a rung chip, with Accept as new.
 *
 * Each has "Dismiss suggestion". It wraps on a narrow screen, so the buttons
 * stay in reach. No verdict draws nothing.
 */
export function TriageVerdictLine({
  verdict,
  candidate,
  reportCount,
  suggestedProject,
  suggestedEpic,
  busy = false,
  onOpenCandidate,
  onAccept,
  onDismiss,
}: VerdictLineProps) {
  if (!verdict) return null;
  const label = verdictLabel(verdict.verdict);
  const act = primaryAct(verdict);
  const place = verdict.verdict === "new" ? suggestedPlace(suggestedProject, suggestedEpic) : null;
  const rung = rungChip(verdict);
  const target = verdict.target_task_id;
  return (
    <div
      className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs"
      data-triage-verdict={verdict.verdict}
    >
      <Badge tone={label.tone} icon="Sparkles">
        {label.word}
      </Badge>
      <span className="min-w-0 break-words text-muted-foreground">{verdict.reason}</span>
      {target ? (
        <span className="flex min-w-0 max-w-full items-center gap-1">
          {verdict.verdict === "duplicate_of" ? (
            <span className="shrink-0 text-muted-foreground">Same as</span>
          ) : null}
          <button
            type="button"
            onClick={onOpenCandidate}
            className="min-w-0 truncate rounded-md text-left text-primary underline underline-offset-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            data-triage-candidate={target}
            aria-label={candidate ? `Open ${candidateLabel(candidate.number, candidate.title)}` : undefined}
          >
            {candidate ? candidateLabel(candidate.number, candidate.title) : "Loading the task…"}
          </button>
          {verdict.verdict === "duplicate_of" && reportCount !== undefined ? (
            <span className="shrink-0 text-muted-foreground" data-triage-reports>
              {`, ${reportsLine(reportCount)}`}
            </span>
          ) : null}
        </span>
      ) : null}
      {place ? <span className="min-w-0 break-words text-foreground">{place}</span> : null}
      {rung ? (
        <span data-triage-rung={rung.tone}>
          <Badge tone={rung.tone}>{rung.word}</Badge>
        </span>
      ) : null}
      <div className="ml-auto flex shrink-0 items-center gap-1">
        {act.kind === "none" ? null : (
          <Button variant="primary" size="sm" icon="Check" loading={busy} onClick={onAccept}>
            {act.kind === "attach" ? "Accept duplicate" : "Accept as new"}
          </Button>
        )}
        <Button
          variant="secondary"
          size="sm"
          onClick={onDismiss}
          aria-label="Dismiss suggestion"
        >
          Dismiss suggestion
        </Button>
      </div>
      {act.kind === "none" ? (
        <span className="basis-full text-muted-foreground">{act.why}</span>
      ) : null}
    </div>
  );
}

interface AttachedNoteProps {
  targetTitle: string | null;
  count: number | null;
  busy?: boolean;
  onUndo: () => void;
}

/** SF-4: the result of an attach, where the eye is, with its Undo. */
export function AttachedNote({ targetTitle, count, busy = false, onUndo }: AttachedNoteProps) {
  return (
    <div
      className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs"
      role="status"
      data-triage-attached
    >
      <Icon name="Check" size={14} className="text-success" />
      <span className="min-w-0 break-words text-foreground">
        {targetTitle ? `Attached to ${targetTitle}.` : "Attached to the known bug."}
      </span>
      {count !== null ? <span className="text-muted-foreground">{reportedLine(count)}</span> : null}
      <Button variant="ghost" size="sm" icon="Undo2" loading={busy} onClick={onUndo} className="ml-auto">
        Undo
      </Button>
    </div>
  );
}
