"use client";

/**
 * Projects · Questions for me (WS-55 EA-18b, `external_agent_access.md` §12.8).
 *
 * Reading this as: the one list of the agent questions that wait on a person,
 * grouped under the project path of their task. Its neighbour in the sidebar is
 * Reports, so it keeps that pane's header grammar: a bar with the title, then
 * the controls, then the body.
 *
 * ⚠️ **Draws the server's rows and decides nothing.** The rows, the counts,
 * `why`, `can_answer` and `question.kind` are `agent_questions.py`'s. The
 * answer part is `AgentQuestionCard`, the same component the run panel uses.
 * The words and the pure rules are in `lib/agentQuestions.ts`.
 *
 * ⚠️ **A typed archive request** goes to `archive-approval`, never to
 * `/activities` (`answerRoute`).
 *
 * The list reads again after each answer and every 60 seconds while the page
 * is open. The "Everyone" tab shows only when the server sent its count.
 *
 * Task 5284. On the Everyone tab, a question that names nobody says "No one
 * named" and offers "Send to me". The reader presses it, the button shows
 * that it works, and the row then says "To you". The question is in the
 * reader's For me from then on. A refusal shows the server's one line.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { useAccess } from "@/components/AccessProvider";
import { ControlLink } from "@/components/ControlLink";
import { EmptyState } from "@/components/EmptyState";
import Icon from "@/components/Icon";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import { Skeleton } from "@/components/ui/Skeleton";
import SidePanelMotion from "@/components/ui/SidePanelMotion";
import SelectButton from "@/components/ui/SelectButton";
import type { ElicitationAnswers } from "@/lib/elicitationAnswer";

import {
  type AgentActivity,
  type ArchiveDecision,
  answerPayload,
  archiveApprovalPayload,
  writeFailure,
} from "../lib/agentRuns";
import {
  ANSWERED_HOLD_MS,
  QUESTIONS_COPY,
  QUESTIONS_POLL_MS,
  type QuestionRow,
  type QuestionScope,
  type QuestionSort,
  type QuestionsPage,
  answerRoute,
  askedLine,
  cappedLine,
  emptyCopy,
  everyoneTabShown,
  groupByProject,
  keepRowsAfterFailedRead,
  queryKey,
  rowsAreStale,
  pathLabel,
  sendToMeFailure,
  sendToMeShown,
  projectHref,
  questionActivity,
  questionsCount,
  runLine,
  tabLabel,
  taskHref,
  asksLine,
  whyTag,
  agentName,
} from "../lib/agentQuestions";
import {
  STAND_INS_COPY,
  STAND_INS_DOCK_MIN_PX,
  type StandInVia,
  type StandInsPage,
  cardActionShown,
  panelOpenFrom,
  standInsApi,
} from "../lib/answerStandIns";
import { ProjectsApiError, agentRunsApi, questionsApi } from "../lib/api";
import { AgentQuestionCard } from "./AgentQuestionCard";
import { SendToMeLine } from "./SendToMeLine";
import { StandInsPanel } from "./StandInsPanel";

/** One option of the project picker. `depth` indents a subproject. */
export interface QuestionProjectOption {
  id: string;
  label: string;
  depth: number;
}

export interface QuestionsViewProps {
  projects: readonly QuestionProjectOption[];
  personLabels?: ReadonlyMap<string, string>;
  onOpenTask: (taskId: string) => void;
  onOpenProject: (projectId: string) => void;
  /** An answer landed. The sidebar badge reads again. */
  onChanged?: () => void;
  /**
   * EA-18c. The list inside another page (the Approvals tab): "For me" only,
   * so no title, no scope tabs and no project filter. The sort stays. The rows,
   * the card and the writes are the same.
   */
  embedded?: boolean;
  /**
   * EA-18e, D101 point 4: class C never runs in a card. With this on, a typed
   * archive request is read-only here ("Decide in Projects"), and only
   * Projects and Approvals take the decision.
   */
  noArchiveDecision?: boolean;
  /**
   * AMR-3, the phone view of Agents. The list sits in a page that scrolls: no
   * toolbar, oldest first, and one project with its subprojects when
   * `fixedProject` names it. `initialShown` draws that many rows and then
   * "Show all N questions". The rows, the card and the writes are the same.
   */
  fixedProject?: string;
  initialShown?: number;
  /**
   * AMR-4, the phone view of Agents at scale: one card at a time, with
   * "N of M" and previous and next. The oldest comes first. The row, the card
   * and the writes are the same.
   */
  pager?: boolean;
}

export function QuestionsView({
  projects,
  personLabels,
  onOpenTask,
  onOpenProject,
  onChanged,
  embedded = false,
  noArchiveDecision = false,
  fixedProject,
  initialShown,
  pager = false,
}: QuestionsViewProps) {
  const { access } = useAccess();
  const me = access.email;
  const [scope, setScope] = useState<QuestionScope>("mine");
  const [project, setProject] = useState(fixedProject ?? "");
  const [showAll, setShowAll] = useState(false);
  const limited = initialShown !== undefined || pager;
  /** AMR-4: the card of the pager, by its place in the list. */
  const [at, setAt] = useState(0);
  const [sort, setSort] = useState<QuestionSort>("oldest");
  const [page, setPage] = useState<QuestionsPage | null>(null);
  /** The counts outlive a tab switch, so both tabs keep their numbers. */
  const [counts, setCounts] = useState<QuestionsPage["counts"] | null>(null);
  const [off, setOff] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  /** Failed sends of each row. A bump gives that row's card a new exit gate. The input stays. */
  const [attempts, setAttempts] = useState<Record<string, number>>({});
  const [failed, setFailed] = useState<Record<string, string>>({});
  /** The answer sent from here, by activity id, until the list reads again. */
  const [sent, setSent] = useState<Record<string, AgentActivity>>({});
  /** Task 5284. The questions sent to the reader from here, until the list reads again. */
  const [taken, setTaken] = useState<Record<string, boolean>>({});
  /** The query the rows of `page` were read for. */
  const [pageKey, setPageKey] = useState<string | null>(null);
  const pageKeyRef = useRef<string | null>(null);
  const [now, setNow] = useState(() => Date.now());

  /** SW-121b. `on` is null until the first read, then false for a 404 (the flag is off). */
  const [standIns, setStandIns] = useState<{ on: boolean | null; page: StandInsPage | null; error: string | null }>({
    on: null,
    page: null,
    error: null,
  });
  const [panelOpen, setPanelOpen] = useState(false);
  const [panelVia, setPanelVia] = useState<StandInVia>("settings");

  const loadStandIns = useCallback(async () => {
    try {
      const got = await standInsApi.list();
      setStandIns({ on: got !== null, page: got, error: null });
    } catch {
      // A failed read says so with Retry. It never draws an empty list.
      setStandIns((held) => ({ on: true, page: held.page, error: STAND_INS_COPY.readFailed }));
    }
  }, []);
  useEffect(() => {
    void loadStandIns();
    // The link `?app=questions&panel=stand-ins` opens the panel.
    if (panelOpenFrom(new URLSearchParams(window.location.search).get("panel"))) setPanelOpen(true);
  }, [loadStandIns]);
  const standInsOn = standIns.on === true;
  // The card action needs a read that succeeded: a failed read does not show
  // that the flag is on. The door stays, so the error and Retry have a place.
  const standInsRead = standInsOn && standIns.page !== null;
  // A docked column needs room beside the list. The test reads the width of
  // this view, not of the window: the shell rails and the assistant take room
  // too. With less room, and inside a card, the panel stands over the page.
  const [root, setRoot] = useState<HTMLElement | null>(null);
  const [roomy, setRoomy] = useState(false);
  useEffect(() => {
    if (!root || typeof ResizeObserver === "undefined") return;
    const watch = new ResizeObserver(([entry]) => setRoomy(entry.contentRect.width >= STAND_INS_DOCK_MIN_PX));
    watch.observe(root);
    return () => watch.disconnect();
  }, [root]);
  const dockStandIns = roomy && !embedded;
  // Over the page, the panel ends at the right edge of the page column, so a
  // docked assistant beside the page stays in view.
  const [columnInset, setColumnInset] = useState(0);
  useEffect(() => {
    const column = root?.closest("main");
    if (!column || typeof ResizeObserver === "undefined") return;
    const watch = new ResizeObserver(() =>
      setColumnInset(Math.max(0, window.innerWidth - column.getBoundingClientRect().right)),
    );
    watch.observe(column);
    return () => watch.disconnect();
  }, [root]);
  /** Grows with each ask to open the panel, so an open panel takes the keyboard again. */
  const [panelAsks, setPanelAsks] = useState(0);
  const openStandIns = (via: StandInVia) => {
    setPanelVia(via);
    setPanelAsks((n) => n + 1);
    setPanelOpen(true);
  };

  const query = useRef({ scope, project, sort });
  useEffect(() => {
    query.current = { scope, project, sort };
  }, [scope, project, sort]);
  const timers = useRef<number[]>([]);

  const load = useCallback(async () => {
    const q = query.current;
    try {
      const got = await questionsApi.list({
        scope: q.scope,
        project: q.project || null,
        sort: q.sort,
      });
      // A slow read of an old tab must not draw over the new one.
      if (q.scope !== query.current.scope || q.project !== query.current.project || q.sort !== query.current.sort) {
        return;
      }
      if (got === null) {
        setOff(true);
        return;
      }
      setOff(false);
      setPage(got);
      setPageKey(queryKey(q));
      pageKeyRef.current = queryKey(q);
      setCounts(got.counts);
      setNow(Date.now());
      setError(null);
      setSent({});
      setTaken({});
    } catch (err) {
      // A slow failure of an old tab must not touch the new one.
      if (queryKey(q) !== queryKey(query.current)) return;
      const status = err instanceof ProjectsApiError ? err.status : undefined;
      if (status === 403 && q.scope === "everyone") {
        setScope("mine");
        return;
      }
      // A failed read of a changed query: the old rows must not stay.
      if (!keepRowsAfterFailedRead(pageKeyRef.current, queryKey(q))) {
        setPage(null);
        setPageKey(null);
        pageKeyRef.current = null;
      }
      setError(
        err instanceof Error && err.message
          ? `${QUESTIONS_COPY.readFailed} ${err.message}`
          : QUESTIONS_COPY.readFailed,
      );
    }
  }, []);

  // A new tab, project or sort reads at once.
  useEffect(() => {
    // The last rows stay (marked busy) while the new read runs.
    void load();
  }, [scope, project, sort, load]);

  // Every 60 seconds while the page is open.
  useEffect(() => {
    const timer = window.setInterval(() => {
      if (typeof document !== "undefined" && document.hidden) return;
      void load();
    }, QUESTIONS_POLL_MS);
    return () => window.clearInterval(timer);
  }, [load]);

  useEffect(() => {
    const held = timers.current;
    return () => held.forEach((t) => window.clearTimeout(t));
  }, []);

  /** After a write: show "Answered by <name>" for a moment, then read again. */
  function afterWrite(row: QuestionRow, prompt: AgentActivity) {
    setSent((held) => ({ ...held, [row.activity_id]: prompt }));
    onChanged?.();
    timers.current.push(window.setTimeout(() => void load(), ANSWERED_HOLD_MS));
  }

  async function run(row: QuestionRow, send: () => Promise<void>, failure: string) {
    setBusy(row.activity_id);
    setFailed((held) => ({ ...held, [row.activity_id]: "" }));
    try {
      await send();
      return true;
    } catch (err) {
      const status = err instanceof ProjectsApiError ? err.status : undefined;
      const message = err instanceof Error ? err.message : undefined;
      const said = writeFailure(status, message, failure);
      setFailed((held) => ({ ...held, [row.activity_id]: said.text }));
      setAttempts((held) => ({ ...held, [row.activity_id]: (held[row.activity_id] ?? 0) + 1 }));
      // A 409: another member answered first. Read the list again.
      if (said.reload) void load();
      return false;
    } finally {
      setBusy(null);
    }
  }

  async function answer(row: QuestionRow, answers: ElicitationAnswers) {
    const elicitation = questionActivity(row);
    const body = answerPayload(elicitation, answers);
    const ok = await run(
      row,
      async () => {
        await agentRunsApi.post(row.run_id, body);
      },
      "Could not send the answer.",
    );
    if (!ok) return;
    afterWrite(row, {
      id: `local:${body.idempotency_key}`,
      seq: Number.MAX_SAFE_INTEGER,
      type: "prompt",
      content: { body: body.body ?? null, selected: body.selected ?? [] },
      actor: me || null,
      in_reply_to: row.activity_id,
    });
  }

  async function decide(row: QuestionRow, decision: ArchiveDecision) {
    const body = archiveApprovalPayload(decision);
    const ok = await run(
      row,
      async () => {
        await agentRunsApi.archiveApproval(row.run_id, body);
      },
      "Could not send the decision.",
    );
    if (!ok) return;
    afterWrite(row, {
      id: `local:${body.idempotency_key}`,
      seq: Number.MAX_SAFE_INTEGER,
      type: "prompt",
      content: { selected: [decision], archived: decision === "approve" },
      actor: me || null,
      in_reply_to: row.activity_id,
    });
  }

  /** Task 5284. "Send to me": the reader takes a question that names nobody. */
  async function sendToMe(row: QuestionRow) {
    setBusy(row.activity_id);
    setFailed((held) => ({ ...held, [row.activity_id]: "" }));
    try {
      await agentRunsApi.takeQuestion(row.run_id, row.activity_id);
      setTaken((held) => ({ ...held, [row.activity_id]: true }));
      onChanged?.();
      timers.current.push(window.setTimeout(() => void load(), ANSWERED_HOLD_MS));
    } catch (err) {
      const status = err instanceof ProjectsApiError ? err.status : undefined;
      const message = err instanceof Error ? err.message : null;
      setFailed((held) => ({ ...held, [row.activity_id]: sendToMeFailure(message) }));
      // A 409: the question closed, or another person took it. Read the list again.
      if (status === 409) void load();
    } finally {
      setBusy(null);
    }
  }

  const stale = rowsAreStale(pageKey, queryKey({ scope, project, sort }));
  const total = page?.rows.length ?? 0;
  // A list that got shorter keeps the pager inside it.
  const shownAt = Math.min(at, Math.max(total - 1, 0));
  const cut = initialShown !== undefined && !showAll && total > initialShown;
  const groups = useMemo(() => {
    if (!page) return [];
    if (pager) return groupByProject(page.rows.slice(shownAt, shownAt + 1));
    return groupByProject(cut ? page.rows.slice(0, initialShown) : page.rows);
  }, [page, pager, shownAt, cut, initialShown]);
  const capped = page ? cappedLine(page, sort) : null;
  const empty = emptyCopy(scope);
  const showEveryone = everyoneTabShown(counts);

  if (off) {
    return (
      <section aria-label={QUESTIONS_COPY.title} className="flex min-h-0 flex-1 flex-col" data-questions="off">
        <EmptyState icon="MessageCircleQuestion" message={QUESTIONS_COPY.off} hint={QUESTIONS_COPY.offHint} />
      </section>
    );
  }

  return (
    <section ref={setRoot} aria-label={QUESTIONS_COPY.title} className="flex min-h-0 flex-1" data-questions="">
      <div className="flex min-h-0 min-w-0 flex-1 flex-col">
      <div
        className={limited ? "hidden" : "flex min-w-0 flex-wrap items-center gap-2 border-b border-border px-3 py-2"}
      >
        {embedded ? null : (
          <Icon name="MessageCircleQuestion" className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden />
        )}
        {embedded ? null : <h3 className="text-sm font-medium text-foreground">{QUESTIONS_COPY.title}</h3>}
        <div
          role="tablist"
          aria-label="Which questions"
          className="flex items-center gap-1"
          hidden={embedded}
        >
          <Button
            role="tab"
            aria-selected={scope === "mine"}
            size="sm"
            variant={scope === "mine" ? "secondary" : "ghost"}
            data-questions-tab="mine"
            onClick={() => setScope("mine")}
          >
            {tabLabel("mine", counts?.mine)}
          </Button>
          {showEveryone ? (
            <Button
              role="tab"
              aria-selected={scope === "everyone"}
              size="sm"
              variant={scope === "everyone" ? "secondary" : "ghost"}
              data-questions-tab="everyone"
              onClick={() => setScope("everyone")}
            >
              {tabLabel("everyone", counts?.everyone)}
            </Button>
          ) : null}
        </div>
        <div className="ml-auto flex min-w-0 flex-wrap items-center gap-2">
          {standInsOn && !embedded ? (
            <Button
              size="sm"
              variant="secondary"
              icon="UserCheck"
              data-stand-ins-door=""
              onClick={() => openStandIns("settings")}
            >
              {STAND_INS_COPY.door}
            </Button>
          ) : null}
          {embedded ? null : (
          <SelectButton
            label={QUESTIONS_COPY.projectFilter}
            value={project}
            defaultValue=""
            onChange={setProject}
            widthClass="max-w-[14rem]"
            options={[
              { value: "", label: QUESTIONS_COPY.allProjects },
              ...projects.map((p) => ({ value: p.id, label: p.label, depth: p.depth })),
            ]}
          />
          )}
          <SelectButton
            label={QUESTIONS_COPY.sortLabel}
            value={sort}
            defaultValue="oldest"
            onChange={(v) => setSort(v === "newest" ? "newest" : "oldest")}
            options={[
              { value: "oldest", label: QUESTIONS_COPY.sortOldest },
              { value: "newest", label: QUESTIONS_COPY.sortNewest },
            ]}
          />
        </div>
      </div>

      <div className={limited ? "min-w-0" : "min-h-0 flex-1 overflow-auto px-3 py-3"}>
        {error ? (
          <div className="mb-2 flex flex-wrap items-center gap-2" data-questions-error="">
            <p role="alert" className="text-xs text-destructive">
              {error}
            </p>
            <Button size="sm" variant="secondary" icon="RefreshCw" onClick={() => void load()}>
              Retry
            </Button>
          </div>
        ) : null}

        {page === null && !error ? (
          <div className="space-y-2" aria-label={QUESTIONS_COPY.loading}>
            <Skeleton className="h-4 w-48" />
            <Skeleton className="h-24 w-full" />
            <Skeleton className="h-24 w-full" />
          </div>
        ) : null}

        {page && groups.length === 0 ? (
          <EmptyState icon="CircleCheck" message={empty.message} hint={empty.hint} />
        ) : null}

        {pager && total > 0 ? (
          <div className="mb-2 flex items-center gap-1" data-questions-pager="">
            <span role="status" className="mr-auto text-xs text-muted-foreground">
              {QUESTIONS_COPY.pagerWord} {shownAt + 1} of {total}
            </span>
            <Button
              variant="secondary"
              size="icon"
              icon="ChevronLeft"
              aria-label={QUESTIONS_COPY.previous}
              disabled={total < 2}
              onClick={() => setAt((shownAt - 1 + total) % total)}
            />
            <Button
              variant="secondary"
              size="icon"
              icon="ChevronRight"
              aria-label={QUESTIONS_COPY.next}
              disabled={total < 2}
              onClick={() => setAt((shownAt + 1) % total)}
            />
          </div>
        ) : null}

        {groups.map((group) => (
          <div
            key={group.key}
            className={`mb-5 ${stale ? "pointer-events-none opacity-60" : ""}`}
            aria-busy={stale || undefined}
            data-questions-group={group.key}
          >
            <p className="mb-2 flex min-w-0 flex-wrap items-center gap-x-1 text-xs text-muted-foreground">
              {group.path.map((step, i) => (
                <span key={step.id} className="inline-flex min-w-0 items-center gap-1">
                  {i > 0 ? <span aria-hidden>›</span> : null}
                  <ControlLink
                    href={projectHref(step.id)}
                    onActivate={() => onOpenProject(step.id)}
                    className="truncate font-medium text-foreground hover:underline"
                    title={`Open ${step.name}`}
                    data-questions-project=""
                  >
                    {step.name}
                  </ControlLink>
                </span>
              ))}
              {/* A cut list would count the drawn rows only, so it says no count. */}
              {cut || pager ? null : (
                <span className="tabular-nums" title={pathLabel(group.path)}>
                  · {questionsCount(group.rows.length)}
                </span>
              )}
            </p>
            <ul className="divide-y divide-border rounded-md border border-border bg-card">
              {group.rows.map((row) => {
                const done = sent[row.activity_id] ?? null;
                const tag = whyTag(row.why);
                const second = runLine(row, now);
                return (
                  <li
                    key={row.activity_id}
                    className="space-y-2 px-3 py-2.5"
                    data-question-row={row.question.kind}
                  >
                    <div className="flex min-w-0 flex-wrap items-start gap-x-3 gap-y-1">
                      <div className="min-w-0 flex-1 basis-56">
                        <p className="truncate text-sm font-medium text-foreground">
                          {typeof row.task_number === "number" ? `#${row.task_number} ` : ""}
                          {row.task_title}
                        </p>
                        <p className="text-xs text-muted-foreground">{askedLine(row, now)}</p>
                        {taken[row.activity_id] || sendToMeShown(scope, row) ? (
                          <SendToMeLine
                            sent={Boolean(taken[row.activity_id])}
                            busy={busy === row.activity_id}
                            disabled={busy !== null}
                            onSend={() => void sendToMe(row)}
                          />
                        ) : asksLine(row) ? (
                          <p className="text-[11px] text-muted-foreground" data-question-to="">
                            {asksLine(row)}
                          </p>
                        ) : null}
                        {second ? <p className="text-[11px] text-muted-foreground">{second}</p> : null}
                      </div>
                      <div className="flex shrink-0 items-center gap-2">
                        {tag ? (
                          <Badge size="sm" title={row.why ?? undefined}>
                            {tag}
                          </Badge>
                        ) : null}
                        <ControlLink
                          href={taskHref(row.task_id)}
                          onActivate={() => onOpenTask(row.task_id)}
                          className="inline-flex items-center gap-1 text-xs text-primary hover:underline"
                          title={`Open ${row.task_title}`}
                        >
                          <Icon name="ArrowUpRight" size={12} aria-hidden />
                          {QUESTIONS_COPY.openTask}
                        </ControlLink>
                      </div>
                    </div>
                    <AgentQuestionCard
                      retryToken={attempts[row.activity_id] ?? 0}
                      elicitation={questionActivity(row)}
                      run={{ member_email: "" }}
                      clientLabel={agentName(row) || "The agent"}
                      answer={done}
                      open
                      canAnswer={row.can_answer}
                      archiveMine={answerRoute(row) === "archive-approval" && !noArchiveDecision}
                      kind={row.question.kind}
                      busy={busy === row.activity_id}
                      personLabels={personLabels}
                      onAnswer={(answers) => void answer(row, answers)}
                      onDecision={(decision) => void decide(row, decision)}
                      onStandIn={
                        cardActionShown(row.why, standInsRead)
                          ? () => openStandIns("card")
                          : undefined
                      }
                    />
                    {noArchiveDecision && answerRoute(row) === "archive-approval" ? (
                      <Button variant="text" size="none" data-questions-decide-in-app="" onClick={() => onOpenTask(row.task_id)}>
                        Decide in Projects
                      </Button>
                    ) : null}
                    {failed[row.activity_id] ? (
                      <p role="alert" className="text-xs text-destructive">
                        {failed[row.activity_id]}
                      </p>
                    ) : null}
                  </li>
                );
              })}
            </ul>
          </div>
        ))}

        {cut && page ? (
          <Button variant="secondary" layout="flex w-full justify-center" data-questions-show-all="" onClick={() => setShowAll(true)}>
            Show all {questionsCount(page.rows.length)}
          </Button>
        ) : null}

        {capped && !cut && !pager ? (
          <p className="text-xs text-muted-foreground" data-questions-capped="">
            {capped}
          </p>
        ) : null}
      </div>
      </div>
      {standInsOn ? (
        <SidePanelMotion docked={dockStandIns}>
          {panelOpen ? (
            <StandInsPanel
              docked={dockStandIns}
              rightInset={columnInset}
              asks={panelAsks}
              page={standIns.page}
              error={standIns.error}
              via={panelVia}
              onReload={() => void loadStandIns()}
              onClose={() => setPanelOpen(false)}
            />
          ) : null}
        </SidePanelMotion>
      ) : null}
    </section>
  );
}
