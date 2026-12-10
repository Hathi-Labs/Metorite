"use client";

/**
 * The agent run panel, at the top of a task's discussion (WS-55 EA-12c,
 * `external_agent_access.md` §12.1).
 *
 * An outside agent (Claude Code, through our MCP server) works on a task in a
 * RUN. This panel shows the open run: the client, its state as the shared
 * agent pill, the newest thought or action, and the link to the session.
 *
 * - An `elicitation` draws as the chat's question card (`ElicitationCard`),
 *   the same component the assistant's questions use. Submit writes a
 *   `prompt` with the picked option ids and the typed text. After the answer
 *   the card collapses to "Answered by <name>: <labels>".
 * - A reply box writes a free `prompt`.
 * - Stop writes a `prompt` with the signal `stop`, after a confirm.
 *
 * CIV-14b: the line of the newest thought or action draws the images that the
 * agent put on it (`AgentImageStrip`), and a click opens one at full size.
 *
 * The panel reads the run again every 5 seconds while the run is open and
 * the panel is mounted. It asks only for the activities after the newest
 * `seq` it holds.
 *
 * **Gated on the API.** While the flag `agent_runs_enabled` is off, every
 * route answers 404, and this panel draws nothing at all.
 *
 * It lives in `TaskBody`, so both hosts (Projects and My Tasks) show it.
 *
 * **Ask an agent (EA-12d).** While the routes are on and the caller has no
 * open run on the task, the panel offers "Ask an agent". It opens
 * `AskAgentDialog`, and the run that the dialog starts shows here as
 * "Queued for <client>".
 *
 * **An archive request (EA-6g, EA3-40).** The agent asks to archive the task.
 * Only the run's member answers: the same question card, with the server's
 * two options and no free text, writes through the approval route. Every
 * other member reads the question and "Waiting for <name>", with no button.
 * The reply box stays away while the request waits, because the server
 * refuses a reply. A request past its expiry reads as expired, and it is no
 * dead end (fix round 1): the member may Decline it, and the reply box comes
 * back for everyone, because the server takes a reply then.
 */

import { useCallback, useEffect, useRef, useState } from "react";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { Textarea } from "@/components/ui/Input";
import { useAccess } from "@/components/AccessProvider";
import { hasCapability } from "@/lib/access";
import ElicitationCard from "@/components/ElicitationCard";
import type { ElicitationAnswers } from "@/lib/elicitationAnswer";

import { ProjectsApiError, type TaskRow, agentRunsApi } from "../lib/api";
import {
  cardQuestion,
  type AgentActivity,
  type AgentRun,
  mergeRun,
  pausedLimitOf,
  type AgentStartResult,
  type AgentState,
  ARE_YOU_SURE,
  answerPayload,
  answerHeldLine,
  confirmLabels,
  replacePayload,
  answerTo,
  archiveApprovalPayload,
  archiveExpired,
  archiveRequestOf,
  canReleaseRun,
  strandedLine,
  STEER_NOT_READ_TEXT,
  steerNotRead,
  steerNotReadTitle,
  clientName,
  firstName,
  heldByLine,
  RELEASE_ADMIN_PERMISSION,
  RELEASE_COPY,
  releaseBody,
  STALE_HOLD_TEXT,
  runHolderFree,
  runIdentity,
  isOpenRun,
  isRunMember,
  lastSeq,
  latestElicitation,
  mergeActivities,
  activityImages,
  newestEphemeral,
  newestEphemeralActivity,
  panelState,
  replyPayload,
  runToShow,
  stopPayload,
  withdrawPayload,
  withdrawShown,
  withdrawTarget,
  writeFailure,
} from "../lib/agentRuns";
import { goneAddressee } from "../lib/agentQuestions";
import { newestHandoff } from "../lib/agentHandoff";
import { agentPlaceLine } from "../lib/agentCardLook";
import { hostSourceWord } from "../lib/agentPlace";
import { type VerifiedBy, keepVerifiedBy, verifiedByOf, verifiedByText } from "../lib/runRole";
import { ASK_COPY, hasOpenRunOf } from "../lib/askAgent";
import { AgentImageStrip } from "./AgentImageStrip";
import { AgentPill } from "./AgentPill";
import { PausedLimitChip } from "./AgentSessionCard";
import { AGENT_SUBMIT_HINT, AgentQuestionCard } from "./AgentQuestionCard";
import AgentRunPlan from "./AgentRunPlan";
import { AskAgentDialog } from "./AskAgentDialog";
import { HandoffCard } from "./HandoffCard";
import { MarkdownBody } from "@/components/MarkdownMessage";

/** How often the open run is read again. */
export const AGENT_RUN_POLL_MS = 5_000;

/** The line beside the card's Submit now lives with the card (EA-18b). */
export { AGENT_SUBMIT_HINT };

/** The statuses that take a member's Stop (§12.1, the status machine). */
const STOPPABLE = new Set(["created", "in_progress", "awaiting"]);
/** The statuses that take a member's reply. */
const REPLYABLE = new Set(["in_progress", "awaiting", "completed", "stale"]);

/** The host of an `https` link, or null for any other link. */
function httpsHost(link?: string | null): string | null {
  if (!link) return null;
  try {
    const url = new URL(link);
    return url.protocol === "https:" ? url.host : null;
  } catch {
    return null;
  }
}

interface Props {
  task: TaskRow;
  personLabels?: ReadonlyMap<string, string>;
  /** Merge the run's state into the task, so each pill agrees with the panel. */
  onTaskChanged?: (task: TaskRow) => void;
  /** A write added a comment row. The host reads its discussion again. */
  onActivity?: () => void;
}


/**
 * SW-64b (task 5620). "Steer not read" on the run panel: the agent did not
 * read a steer or a pause of a person in 10 minutes. A count of 0, a bad
 * value or no key draws nothing. The line holds no body and no sender.
 */
export function SteerNotReadLine({ value }: { value: unknown }) {
  return steerNotRead(value) ? (
    <p className="min-w-0 break-words text-xs text-warning" data-agent-steer-unread="" title={steerNotReadTitle(value)}>
      {STEER_NOT_READ_TEXT}
    </p>
  ) : null;
}

export function AgentRunPanel({ task, personLabels, onTaskChanged, onActivity }: Props) {
  const { access } = useAccess();
  const me = access.email;
  /** `null` until the first read. `false` when the routes are off. */
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [run, setRun] = useState<AgentRun | null>(null);
  /** SW-59b. The newest verifier run of the task, kept across a reopen that clears its role. */
  const [verifiedBy, setVerifiedBy] = useState<VerifiedBy | null>(null);
  const [activities, setActivities] = useState<AgentActivity[]>([]);
  /** The state the panel shows between a write and the re-read. */
  const [optimistic, setOptimistic] = useState<AgentState | null>(null);
  /** An answer sent from here, until the re-read carries it. */
  const [sent, setSent] = useState<AgentActivity | null>(null);
  const [reply, setReply] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [confirmStop, setConfirmStop] = useState(false);
  // SW-43b. The member changes the answer, or has picked a costly option and
  // is asked "Are you sure?" before it goes out.
  const [changing, setChanging] = useState(false);
  // The card fires Submit once for each mount, so a new number remounts it.
  const [cardNonce, setCardNonce] = useState(0);
  const [pendingAnswer, setPendingAnswer] = useState<{
    answers: ElicitationAnswers;
    labels: string[];
    change: boolean;
  } | null>(null);
  const [confirmRelease, setConfirmRelease] = useState(false);
  /** The caller has an open run on this task that the panel does not show. */
  const [otherOpenMine, setOtherOpenMine] = useState(false);
  const [asking, setAsking] = useState(false);
  /** Failed sends of the question card's own answer. A bump gives the card a new exit gate. */
  const [retryToken, setRetryToken] = useState(0);
  /** SW-24. The newest handoff note of a task that has no open run. */
  const [idleNote, setIdleNote] = useState<AgentActivity | null>(null);

  // The newest values, for the poll's closure.
  const runRef = useRef<AgentRun | null>(null);
  const activitiesRef = useRef<AgentActivity[]>([]);
  const meRef = useRef(me);
  useEffect(() => {
    runRef.current = run;
    activitiesRef.current = activities;
    meRef.current = me;
  }, [run, activities, me]);

  /** Read the run again: the activities after the newest `seq` held. */
  const refresh = useCallback(async (runId: string) => {
    const detail = await agentRunsApi.get(runId, lastSeq(activitiesRef.current));
    if (runRef.current?.id !== runId) return;
    setRun((current) => mergeRun(current ?? detail.run, detail.run));
    setActivities((held) => mergeActivities(held, detail.activities));
    setOptimistic(null);
  }, []);

  // The first read, for each task.
  useEffect(() => {
    let live = true;
    // Reset FIRST, so the next task never shows the last task's run.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setRun(null);
    setVerifiedBy(null);
    setActivities([]);
    setOptimistic(null);
    setSent(null);
    setReply("");
    setError(null);
    setChanging(false);
    setPendingAnswer(null);
    setOtherOpenMine(false);
    setAsking(false);
    setIdleNote(null);
    void (async () => {
      try {
        const runs = await agentRunsApi.list(task.id);
        if (!live) return;
        if (runs === null) {
          setEnabled(false);
          return;
        }
        setEnabled(true);
        const verifier = verifiedByOf(runs);
        setVerifiedBy((held) => keepVerifiedBy(held, verifier));
        const shown = runToShow(runs);
        setOtherOpenMine(hasOpenRunOf(runs.filter((r) => r.id !== shown?.id), meRef.current));
        if (!shown) {
          // SW-24. No open run: the newest finished run may hold a note.
          const last = runs[0];
          if (last && !isOpenRun(last)) {
            const past = await agentRunsApi.get(last.id);
            if (live) setIdleNote(newestHandoff(past.activities));
          }
          return;
        }
        runRef.current = shown;
        setRun(shown);
        const detail = await agentRunsApi.get(shown.id);
        if (!live) return;
        setRun(mergeRun(shown, detail.run));
        setActivities(mergeActivities([], detail.activities));
      } catch {
        // A failed read must not blank the task. The panel stays away.
        if (live) setEnabled(false);
      }
    })();
    return () => {
      live = false;
    };
  }, [task.id]);

  // Poll while the run is open.
  const runId = run?.id ?? null;
  const open = run ? isOpenRun(run) : false;
  useEffect(() => {
    if (!runId || !open) return;
    const timer = window.setInterval(() => {
      if (typeof document !== "undefined" && document.hidden) return;
      void refresh(runId).catch(() => undefined);
    }, AGENT_RUN_POLL_MS);
    return () => window.clearInterval(timer);
  }, [runId, open, refresh]);

  const state = run ? panelState(run, optimistic) : null;

  // Each pill reads the task row. Merge the panel's facts into it.
  useEffect(() => {
    if (!enabled || !onTaskChanged) return;
    const next = {
      agent_state: state,
      agent_client_via: run?.client_via ?? null,
      agent_member_email: run?.member_email ?? null,
      // SW-7b: the card line names the session too.
      agent_label: run?.agent_label ?? null,
      // Task 1045c: the card drops or gains the strand with the panel. The
      // polled run is newer than the row, so its strand wins.
      agent_stranded: run?.stranded ?? null,
      // FLEET-4: the card gains or drops the limit chip with the panel. A
      // wire and a row with no key (the flag is off) stay with no key.
      ...((run && "paused_limit" in run) || "paused_limit" in task
        ? { paused_limit: run?.paused_limit ?? null, paused_resets_at: run?.paused_resets_at ?? null }
        : {}),
    };
    if (
      (task.agent_state ?? null) === next.agent_state &&
      (task.agent_client_via ?? null) === next.agent_client_via &&
      (task.agent_member_email ?? null) === next.agent_member_email &&
      (task.agent_label ?? null) === next.agent_label &&
      // The words, not the object: each poll gives a new stamp.
      strandedLine(task.agent_stranded) === strandedLine(next.agent_stranded) &&
      (task.paused_limit ?? null) === (next.paused_limit ?? null) &&
      (task.paused_resets_at ?? null) === (next.paused_resets_at ?? null)
    ) {
      return;
    }
    onTaskChanged({ ...task, ...next });
    // Only a change of the run's facts reports. The task object changes on
    // every merge, and listing it would report again for each one.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [enabled, state, run?.stranded, run?.paused_limit, run?.paused_resets_at, run?.client_via, run?.member_email, run?.agent_label]);

  // M1 (ORC-3): the panel sits above the task card's tabs, so its first read
  // must not move the Add row and the tab bar. Until the read answers, keep
  // the space of the "Ask an agent" row, the most common result. A run card
  // is taller and still moves them, and it is the thing to see. Routes that
  // are off (`false`) draw nothing.
  if (enabled === null) {
    return (
      <div className="invisible mb-3 flex items-center" aria-hidden data-ask-agent-placeholder="">
        <Button variant="ghost" size="sm" icon="Bot" tabIndex={-1} disabled>
          {ASK_COPY.open}
        </Button>
      </div>
    );
  }
  if (!enabled) return null;

  // EA-12d: the caller may ask an agent while they have no open run here.
  const canAsk = !otherOpenMine && !(run && isOpenRun(run) && hasOpenRunOf([run], me));

  function started(result: AgentStartResult) {
    setAsking(false);
    setActivities([]);
    setOptimistic(null);
    setSent(null);
    setError(null);
    runRef.current = result.run;
    activitiesRef.current = [];
    setRun(result.run);
    onActivity?.();
    void refresh(result.run.id).catch(() => undefined);
  }

  const askDialog = (
    <AskAgentDialog
      open={asking}
      taskId={task.id}
      onClose={() => setAsking(false)}
      onStarted={started}
    />
  );
  const askButton = canAsk ? (
    <Button
      variant="ghost"
      size="sm"
      icon="Bot"
      data-ask-agent=""
      onClick={() => setAsking(true)}
    >
      {ASK_COPY.open}
    </Button>
  ) : null;

  // SW-24. The newest handoff note, above the run card and the comments.
  const noteActivity = run ? newestHandoff(activities) : idleNote;
  const noteCard = noteActivity ? (
    <HandoffCard activity={noteActivity} labels={personLabels} />
  ) : null;

  // SW-59b. The verifier run is another run than the one that shows.
  const verifiedLine =
    verifiedBy && verifiedBy.runId !== run?.id ? (
      <p
        className="mb-3 flex min-w-0 items-center gap-1.5 text-xs text-muted-foreground"
        data-agent-verified-by=""
        title="The agent chose its own role. It is evidence for a reviewer and no gate."
      >
        <Icon name="ShieldCheck" size={12} className="shrink-0" aria-hidden />
        <span className="min-w-0 truncate">{verifiedByText(verifiedBy)}</span>
      </p>
    ) : null;

  if (!run) {
    if (!canAsk && !noteCard && !verifiedLine) return null;
    return (
      <>
        {verifiedLine}
        {noteCard}
        {canAsk ? (
          <div className="mb-3 flex items-center" data-ask-agent-row="">
            {askButton}
            {askDialog}
          </div>
        ) : null}
      </>
    );
  }

  const client = clientName(run.client_via);
  const placeLook = agentPlaceLine(run);
  // The closures below cannot see the narrowing of `run` above.
  const shownRunId = run.id;
  const host = httpsHost(run.external_link);
  const ephemeral = newestEphemeral(activities);
  // CIV-14b: the images that the agent put on the line that shows.
  const lineImages = activityImages(newestEphemeralActivity(activities));
  const elicitation = latestElicitation(activities, run);
  const answer =
    elicitation &&
    (answerTo(activities, elicitation) ??
      (sent && sent.in_reply_to === elicitation.id ? sent : null));
  const cardOpen = Boolean(elicitation && !answer && run.status === "awaiting");
  // SW-121e2: the server says nobody can answer the open question. The card
  // reads the key only, and decides no rule.
  const gone = elicitation ? goneAddressee(run.open_elicitation, elicitation, activities) : null;
  // EA-6g: a typed archive request. Only the run's member may answer it.
  const archiveRequest = cardOpen ? archiveRequestOf(elicitation) : null;
  const archiveMine = isRunMember(run, me);
  // An expired request is stale: the server takes a reply, and a decline.
  const archiveStale = archiveRequest !== null && archiveExpired(archiveRequest);
  const canStop = STOPPABLE.has(run.status);
  // EA-14a: one AI for each task. The card says who holds the task, and the
  // run's member, an assignee or an admin may release it. H-409 item 2: the
  // admin is a holder of the gateway's release permission, not `is_admin`.
  const holding = isOpenRun(run);
  const canRelease = canReleaseRun(run, {
    me,
    isAdmin: hasCapability(access, RELEASE_ADMIN_PERMISSION),
    assignees: task.assignees,
  });
  const canReply = REPLYABLE.has(run.status) && (!cardOpen || archiveStale);
  // One control for both holder layouts. It ends the row that holds it.
  const releaseControl = canRelease ? (
    <Button
      className="ml-auto shrink-0"
      variant="ghost"
      size="sm"
      icon="LogOut"
      data-agent-release=""
      disabled={busy}
      onClick={() => setConfirmRelease(true)}
    >
      {RELEASE_COPY.button}
    </Button>
  ) : null;

  /** One member write: `send` posts it. The panel guesses the state first. */
  async function write(
    send: () => Promise<unknown>,
    guess: AgentState,
    failure: string,
  ) {
    if (!run) return false;
    setBusy(true);
    setError(null);
    setOptimistic(guess);
    try {
      await send();
      onActivity?.();
      void refresh(run.id).catch(() => undefined);
      return true;
    } catch (err) {
      setOptimistic(null);
      const status = err instanceof ProjectsApiError ? err.status : undefined;
      const message = err instanceof Error ? err.message : undefined;
      const failed = writeFailure(status, message, failure);
      setError(failed.text);
      // A 409: the run moved under the member. Show its newest state.
      if (failed.reload) void refresh(run.id).catch(() => undefined);
      return false;
    } finally {
      setBusy(false);
    }
  }

  /** SW-43b. A costly option asks "Are you sure?" first. Nothing is sent yet. */
  function askBeforeSending(answers: ElicitationAnswers, change: boolean) {
    if (!elicitation) return;
    const labels = confirmLabels(elicitation, answers);
    if (labels.length) {
      setPendingAnswer({ answers, labels, change });
      setCardNonce((n) => n + 1);
      return;
    }
    void (change ? submitChange(answers) : submitAnswer(answers));
  }

  /** SW-43b. Swap an answer that no agent has read, in one write. */
  async function submitChange(answers: ElicitationAnswers) {
    if (!elicitation) return;
    const target = run ? withdrawTarget(run) : null;
    const body = target ? replacePayload(target, elicitation, answers) : null;
    if (!body) {
      setError("Pick an option or type an answer.");
      setCardNonce((n) => n + 1);
      return;
    }
    const ok = await write(
      () => agentRunsApi.replaceAnswer(shownRunId, body),
      "answered",
      "Could not change the answer.",
    );
    if (!ok) return;
    setChanging(false);
    setSent({
      id: `local:${body.idempotency_key}`,
      seq: Number.MAX_SAFE_INTEGER,
      type: "prompt",
      content: { body: body.body ?? null, selected: body.selected ?? [] },
      actor: me || null,
      in_reply_to: elicitation.id,
    });
  }

  async function submitAnswer(answers: ElicitationAnswers) {
    if (!elicitation) return;
    const body = answerPayload(elicitation, answers);
    const ok = await write(
      () => agentRunsApi.post(shownRunId, body),
      "answered",
      "Could not send the answer.",
    );
    if (!ok) setRetryToken((n) => n + 1);
    if (ok) {
      setSent({
        id: `local:${body.idempotency_key}`,
        seq: Number.MAX_SAFE_INTEGER,
        type: "prompt",
        content: { body: body.body ?? null, selected: body.selected ?? [] },
        actor: me || null,
        in_reply_to: elicitation.id,
      });
    }
  }

  async function sendDecision(decision: "approve" | "decline") {
    if (!elicitation) return;
    const body = archiveApprovalPayload(decision);
    let archivedAt: string | null | undefined;
    const ok = await write(
      async () => {
        const result = await agentRunsApi.archiveApproval(shownRunId, body);
        archivedAt = result.task?.archived_at;
      },
      "answered",
      "Could not send the decision.",
    );
    if (!ok) {
      setRetryToken((n) => n + 1);
      return;
    }
    setSent({
      id: `local:${body.idempotency_key}`,
      seq: Number.MAX_SAFE_INTEGER,
      type: "prompt",
      content: { selected: [decision], archived: decision === "approve" },
      actor: me || null,
      in_reply_to: elicitation.id,
    });
    // The task is on the shelf now. The host learns it from the row.
    if (archivedAt) onTaskChanged?.({ ...task, archived_at: archivedAt });
  }

  /** SW-43. The member takes back an answer that no agent has read. */
  async function withdraw() {
    // The server names the live answer. The local copy may be a guess.
    const target = run ? withdrawTarget(run) : null;
    if (!target) return;
    const body = withdrawPayload(target);
    const ok = await write(
      () => agentRunsApi.withdrawAnswer(shownRunId, body),
      "awaiting",
      "Could not withdraw the answer.",
    );
    // The question card is open again, so the member answers with it.
    if (ok) setSent(null);
  }

  async function sendReply() {
    const text = reply.trim();
    if (!text) return;
    const ok = await write(
      () => agentRunsApi.post(shownRunId, replyPayload(text)),
      "answered",
      "Could not send the reply.",
    );
    if (ok) setReply("");
  }

  async function release() {
    const ok = await write(
      () => agentRunsApi.release(shownRunId),
      "stale",
      RELEASE_COPY.failure,
    );
    if (ok) setConfirmRelease(false);
  }

  async function stop() {
    const ok = await write(
      () => agentRunsApi.post(shownRunId, stopPayload()),
      "stopping",
      "Could not stop the agent.",
    );
    if (ok) setConfirmStop(false);
  }

  return (
    <>
    {noteCard}
    <section
      aria-label={`Agent run of ${client}`}
      data-agent-run-panel={run.status}
      className="@container mb-3 space-y-2 rounded-lg border border-border bg-card p-3"
    >
      {/* One row that never wraps: the name and the pill give way, and the
          Stop control keeps its place at the end. The docked panel is about
          340 px wide, and a wrapped Stop read as a second control row. */}
      <div className="flex min-w-0 items-center gap-2" data-agent-run-header="">
        <Icon name="Bot" size={14} className="shrink-0 text-muted-foreground" aria-hidden />
        <span
          className="min-w-0 truncate text-sm font-medium text-foreground"
          // EA-13d: "Claude Code · claude.ai". The host is the one that the
          // gateway verified, so a client cannot name its own.
          data-agent-run-client=""
        >
          {runIdentity(run)}
        </span>
        <span className="flex min-w-0">
          <AgentPill
            state={state}
            size="sm"
            clientVia={run.client_via}
            memberEmail={run.member_email}
            thought={ephemeral}
            labels={personLabels}
          />
        </span>
        {canStop ? (
          // In the docked panel the control is its icon, with its name as
          // the label and the tip. A wider panel shows the words too.
          <Button
            className="ml-auto shrink-0"
            variant="ghost"
            size="sm"
            icon="CircleStop"
            aria-label="Stop agent"
            title="Stop agent"
            disabled={busy}
            onClick={() => setConfirmStop(true)}
          >
            <span className="hidden @md:inline">Stop agent</span>
          </Button>
        ) : null}
      </div>

      {/* LIMIT-1c: a run that waits on the Claude limit of its machine. Its
          own row, so the narrow panel clips neither the name nor the pill. */}
      {pausedLimitOf(run.paused_limit) ? (
        <div className="flex" data-agent-run-paused="">
          <PausedLimitChip limit={pausedLimitOf(run.paused_limit)} onTask resetsAt={run.paused_resets_at} />
        </div>
      ) : null}

      {/* SW-64b: the agent did not read a steer in 10 minutes. */}
      <SteerNotReadLine value={run.steer_unread} />

      {/* EA-14a: who holds the task, and the Release control. The holder
          wraps and never truncates. A strand takes a second row, and Release
          sits at its end, so the narrow panel clips nothing (task 1045c). */}
      {holding ? (
        <div className="flex min-w-0 flex-col gap-1 text-xs" data-agent-held-by="">
          <div className="flex min-w-0 items-center gap-1.5">
            <p className="min-w-0 break-words text-muted-foreground" data-agent-holder="">
              {heldByLine(run, personLabels)}
            </p>
            {runHolderFree(run) ? (
              <span
                className="shrink-0 rounded border border-border px-1 text-[10px] uppercase tracking-wide text-muted-foreground"
                data-agent-held-stale=""
                title="No activity for a long time. The next claim can take this task."
              >
                {STALE_HOLD_TEXT}
              </span>
            ) : null}
            {run.stranded ? null : releaseControl}
          </div>
          {run.stranded ? (
            <div className="flex min-w-0 items-center gap-2">
              <p
                className="min-w-0 break-words text-warning"
                data-agent-stranded=""
                title="The run went quiet. Release it to give the task back."
              >
                {strandedLine(run.stranded)}
              </p>
              {releaseControl}
            </div>
          ) : null}
        </div>
      ) : null}

      {verifiedLine}

      {/* SW-106: where the session runs, and on which model. It shows only when
          the session reported a machine, a kind or a model, so a run with none
          adds no line. Task 3887: the mark of the machine follows its name, as
          on the Map, and it does not truncate. */}
      {placeLook.none ? null : (
        <p
          className="flex min-w-0 items-center gap-1.5 text-xs text-muted-foreground"
          data-agent-place=""
          title={placeLook.line}
        >
          <Icon name={placeLook.icon} size={12} className="shrink-0" aria-hidden />
          <span className="min-w-0 truncate">{`Machine: ${placeLook.machine}`}</span>
          {placeLook.source ? (
            <span data-agent-place-source={placeLook.source} className="shrink-0">
              {hostSourceWord(placeLook.source)}
            </span>
          ) : null}
          <span className="min-w-0 truncate">{`\u00b7 Model: ${placeLook.model}`}</span>
        </p>
      )}

      {/* The second line: the newest thought, and the session link. */}
      {(ephemeral && run.status !== "failed") || host ? (
        <div className="flex min-w-0 items-center gap-2 text-xs">
          {ephemeral && run.status !== "failed" ? (
            <p
              className="min-w-0 flex-1 truncate text-muted-foreground"
              title={ephemeral}
              data-agent-ephemeral=""
            >
              <MarkdownBody content={ephemeral} inline />
            </p>
          ) : null}
          {host ? (
            <a
              href={run.external_link ?? undefined}
              target="_blank"
              rel="noopener noreferrer"
              className="ml-auto inline-flex min-w-0 shrink-0 items-center gap-1 text-primary hover:underline"
              title={`Open the session on ${host}`}
            >
              <Icon name="ExternalLink" size={12} className="shrink-0" aria-hidden />
              <span className="truncate">{host}</span>
            </a>
          ) : null}
        </div>
      ) : null}
      {ephemeral && run.status !== "failed" && lineImages.length > 0 ? (
        <div data-agent-ephemeral-images="">
          <AgentImageStrip images={lineImages} agentLabel={client} />
        </div>
      ) : null}

      <AgentRunPlan plan={run.plan} />

      {elicitation ? (
        // EA-18b: the answer part is ONE component, shared with the Questions list.
        <AgentQuestionCard
          key={`${elicitation.id}:${cardNonce}`}
          retryToken={retryToken}
          elicitation={elicitation}
          run={run}
          clientLabel={client}
          answer={answer}
          open={cardOpen}
          canAnswer={run.can_answer !== false}
          archiveMine={archiveMine}
          busy={busy}
          personLabels={personLabels}
          onAnswer={(answers) => askBeforeSending(answers, false)}
          onDecision={(decision) => void sendDecision(decision)}
          addresseeGone={gone === null ? null : firstName(gone, personLabels)}
        />
      ) : null}

      {pendingAnswer ? (
        <div
          data-agent-confirm=""
          className="space-y-1.5 rounded-md border border-border p-2 text-xs"
        >
          <p className="text-foreground">
            <strong>{ARE_YOU_SURE}</strong> You picked: {pendingAnswer.labels.join(", ")}
          </p>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              size="sm"
              icon="Check"
              disabled={busy}
              data-agent-confirm-yes=""
              onClick={() => {
                const next = pendingAnswer;
                setPendingAnswer(null);
                void (next.change ? submitChange(next.answers) : submitAnswer(next.answers));
              }}
            >
              Yes, send it
            </Button>
            <Button
              size="sm"
              variant="secondary"
              icon="X"
              disabled={busy}
              onClick={() => setPendingAnswer(null)}
            >
              Go back
            </Button>
          </div>
        </div>
      ) : null}

      {withdrawShown(run, answer, archiveMine, canReply) ? (
        run.answer?.changeable ? (
          <div className="space-y-1.5" data-agent-withdraw="">
            <div className="flex flex-wrap items-center gap-2">
              <Button
                size="sm"
                variant="secondary"
                icon="Pencil"
                disabled={busy}
                data-agent-change=""
                onClick={() => setChanging((open) => !open)}
              >
                {changing ? "Keep my answer" : "Change"}
              </Button>
              <Button
                size="sm"
                variant="secondary"
                icon="Undo2"
                disabled={busy}
                onClick={() => void withdraw()}
              >
                Withdraw my answer
              </Button>
            </div>
            {changing && elicitation ? (
              <ElicitationCard
                key={`change-${cardNonce}`}
                id={`agent-run-change:${elicitation.id}`}
                questions={[cardQuestion(elicitation)]}
                onSubmit={(answers) => askBeforeSending(answers, true)}
                disabled={busy}
                hint={AGENT_SUBMIT_HINT}
              />
            ) : null}
          </div>
        ) : (
          <p className="text-xs text-muted-foreground" data-agent-held="">
            {answerHeldLine(client)}
          </p>
        )
      ) : null}

      {canReply ? (
        <div className="space-y-1.5">
          <Textarea
            value={reply}
            onChange={(e) => setReply(e.target.value)}
            aria-label={`Reply to ${client}`}
            placeholder={`Reply to ${client}…`}
            rows={2}
            inputSize="sm"
            className="resize-none"
            disabled={busy}
          />
          <Button
            size="sm"
            variant="secondary"
            icon="Send"
            disabled={busy || !reply.trim()}
            onClick={() => void sendReply()}
          >
            Send reply
          </Button>
        </div>
      ) : null}

      {error ? (
        <p role="alert" className="text-xs text-destructive">
          {error}
        </p>
      ) : null}

      {askButton ? <div className="flex items-center">{askButton}</div> : null}
      {askDialog}

      <ConfirmDialog
        open={confirmRelease}
        title={RELEASE_COPY.title}
        body={releaseBody(client)}
        confirmLabel={RELEASE_COPY.confirm}
        icon="LogOut"
        busy={busy}
        onConfirm={() => void release()}
        onCancel={() => setConfirmRelease(false)}
      />

      <ConfirmDialog
        open={confirmStop}
        title="Stop the agent?"
        body={`${client} stops at its next step. After that, it cannot continue this run.`}
        confirmLabel="Stop agent"
        confirmVariant="destructive"
        icon="CircleStop"
        busy={busy}
        onConfirm={() => void stop()}
        onCancel={() => setConfirmStop(false)}
      />
    </section>
    </>
  );
}
