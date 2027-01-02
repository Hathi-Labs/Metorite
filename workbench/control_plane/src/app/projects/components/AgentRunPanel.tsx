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
 * SRV-5d: it also shows the work log of the run (`AgentWorkLog`), which
 * `useWorkLog` reads. With the flag off, no block shows.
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
import { useToast } from "@/components/ui/Toast";
import { useAccess } from "@/components/AccessProvider";
import { usePhone } from "@/hooks/usePhone";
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
  newIdempotencyKey,
} from "../lib/agentRuns";
import { goneAddressee } from "../lib/agentQuestions";
import {
  canOpenSession,
  canSteer,
  openSessionUrl,
  opensTheSession,
  reachOf,
  sentSteer,
  STEER_MAX,
  steerPayload,
} from "../lib/agentReach";
import { AgentOpenSession } from "./AgentOpenSession";
import { newestHandoff } from "../lib/agentHandoff";
import { agentPlaceLine } from "../lib/agentCardLook";
import { hostSourceWord } from "../lib/agentPlace";
import { type VerifiedBy, keepVerifiedBy, verifiedByOf, verifiedByText } from "../lib/runRole";
import { MAX_INSTRUCTION, failureOf, hasOpenRunOf, startFailure } from "../lib/askAgent";
import {
  type BlockPlace,
  awayStart,
  blockRunOf,
  blockState,
  canStillStart,
  instructionOf,
  machineNameOf,
  machineWaits,
  placeOfConnection,
  resultTiles,
  startKey,
  startingView,
  summaryOf,
  tookText,
  wordsToSend,
  writeLastPlace,
} from "../lib/agentBlock";
import { BLOCK_COPY } from "../lib/agentBlockCopy";
import { SILENT_COPY, STOPPED_COPY, isStopped, silentSince } from "../lib/stoppedAgents";
import { stopNote, waitingPrompt } from "../lib/cloudHandoff";
import { AgentAskLine, type RefusedStart, startOnPlace } from "./AgentAskLine";
import { WaitsHelp, WhereLine } from "./AgentWhere";
import { AgentBlockDetails } from "./AgentBlockDetails";
import { AgentBlockFrame } from "./AgentBlockFrame";
import { AgentBlockHead } from "./AgentBlockHead";
import { AgentFinished } from "./AgentFinished";
import { AgentReplyBox } from "./AgentReplyBox";
import { leftText } from "../lib/agentPlaces";
import { AgentStarting, useReread, useStartFrom, useStartingClock } from "./AgentStarting";
import { SilentAgentView, useSilentAgent } from "./SilentAgent";
import { StoppedAgentsView, useStoppedAgents } from "./StoppedAgents";
import { useAgentPlaces } from "./useAgentPlaces";
import { useHandoffWatch } from "./useHandoffWatch";
import { useRunGone, useRunReport } from "./useRunGone";
import { AgentImageStrip } from "./AgentImageStrip";
import { sendsNoSteps } from "../lib/workLog";
import { AgentWorkLog } from "./AgentWorkLog";
import { useWorkLog } from "./useWorkLog";
import { AgentPill } from "./AgentPill";
import { PausedLimitChip } from "./AgentSessionCard";
import { AGENT_SUBMIT_HINT, AgentQuestionCard } from "./AgentQuestionCard";
import AgentRunPlan from "./AgentRunPlan";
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

const nothing = (): void => undefined;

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
  /**
   * SW-121e3. Nobody can answer the open question of the run (`runIsGone`).
   * It reports on a change only, and false when the panel has no run. The
   * task panel keeps it in its own state, for its pill. Optional.
   */
  onRunGone?: (taskId: string, gone: boolean) => void;
  /** FORGE-10c. The agent of the run stopped before it finished. It reports as `onRunGone` does. */
  onRunStopped?: (taskId: string, stopped: boolean) => void;
  /** FORGE-4c-2. The machine of the agent is silent, and the answer waits. */
  onRunSilent?: (taskId: string, silent: boolean) => void;
  /** Task 7417. An agent took the start, and it wrote nothing yet. It reports as `onRunGone` does. */
  onRunTaken?: (taskId: string, taken: boolean) => void;
  /**
   * FORGE-W5. "Looks good, close the task": the host moves the task to its
   * done status. `null` when the project has none, or the task is done.
   */
  onCloseTask?: (() => void) | null;
  /** The task is in a done status. A finished session then draws nothing. */
  taskDone?: boolean;
  /** The block has its first answer for this task. An open run reads its
   *  detail after that, so the height of the block can still change. */
  onSettled?: (taskId: string) => void;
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

export function AgentRunPanel({ task, personLabels, onTaskChanged, onActivity, onRunGone, onRunStopped, onRunSilent, onRunTaken, onCloseTask = null, taskDone = false, onSettled }: Props) {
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
  const replyInput = useRef<HTMLTextAreaElement | null>(null);
  const steerKey = useRef<{ text: string; key: string } | null>(null);
  const phone = usePhone();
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
  /** FORGE-W5. Sessions before the one that shows. */
  const [earlier, setEarlier] = useState(0);
  /** FORGE-W5. After Try again or Change: the Ask state opens with this. */
  const [seed, setSeed] = useState<{ text: string; picking: boolean; n: number; refused?: RefusedStart } | null>(null);
  /** READY-4: the box of "Ask for a change" under the finished card, with the session that it is of. */
  const [changeBox, setChangeBox] = useState<{ runId: string; text: string; open: boolean } | null>(null);
  /** Failed sends of the question card's own answer. A bump gives the card a new exit gate. */
  const [retryToken, setRetryToken] = useState(0);
  /** FORGE-READY (§21.7): the place of a running "Start on <machine>", or null. */
  const [moving, setMoving] = useState<BlockPlace | null>(null);
  /** The session of that press, so a second press of it does nothing. */
  const movingRun = useRef<string | null>(null);
  /** The task on the screen, or null after the card is closed. */
  const shownTask = useRef<string | null>(null);
  useEffect(() => {
    shownTask.current = task.id;
    return () => {
      shownTask.current = null;
    };
  }, [task.id]);
  const toast = useToast();
  /** SW-24. The newest handoff note of a task that has no open run. */
  const [idleNote, setIdleNote] = useState<AgentActivity | null>(null);
  /** CLD-3b: the member took the prompt to claude.ai, and no session claimed the task yet. */
  // The task of the open hand-off card. A late copy cannot move it to another task.
  const [handedOffFor, setHandedOffFor] = useState<string | null>(null);

  // The newest values, for the poll's closure.
  const runRef = useRef<AgentRun | null>(null);
  const activitiesRef = useRef<AgentActivity[]>([]);
  const meRef = useRef(me);
  const taskDoneRef = useRef(taskDone);
  useEffect(() => {
    taskDoneRef.current = taskDone;
    runRef.current = run;
    activitiesRef.current = activities;
    meRef.current = me;
  }, [run, activities, me, taskDone]);

  /** Read the run again: the activities after the newest `seq` held. */
  const refresh = useCallback(async (runId: string) => {
    const detail = await agentRunsApi.get(runId, lastSeq(activitiesRef.current));
    if (runRef.current?.id !== runId) return;
    setRun((current) => mergeRun(current ?? detail.run, detail.run));
    setActivities((held) => mergeActivities(held, detail.activities));
    setOptimistic(null);
  }, []);

  // The first read, for each task.
  /** The task whose run list has an answer. */
  const [readFor, setReadFor] = useState<string | null>(null);
  // Cleared while it draws, and not in the effect below. So a task that comes
  // back after another one does not count its first visit as an answer.
  const [drawnFor, setDrawnFor] = useState(task.id);
  if (drawnFor !== task.id) {
    setDrawnFor(task.id);
    setReadFor(null);
  }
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
    setSeed(null);
    setMoving(null);
    setEarlier(0);
    setIdleNote(null);
    setHandedOffFor(null);
    void (async () => {
      try {
        const runs = await agentRunsApi.list(task.id);
        if (!live) return;
        if (runs === null) {
          setEnabled(false);
          setReadFor(task.id);
          return;
        }
        setEnabled(true);
        setReadFor(task.id);
        const verifier = verifiedByOf(runs);
        setVerifiedBy((held) => keepVerifiedBy(held, verifier));
        const shown = blockRunOf(runs, runToShow(runs), taskDoneRef.current);
        setEarlier(shown ? Math.max(runs.length - 1, 0) : 0);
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
        // A session that ended is read once, so it takes the NEWEST page: a
        // long one still gives its last response for the summary.
        const detail = await agentRunsApi.get(shown.id, undefined, isOpenRun(shown) ? undefined : "newest");
        if (!live) return;
        setRun(mergeRun(shown, detail.run));
        setActivities(mergeActivities([], detail.activities));
      } catch {
        // A failed read must not blank the task. The panel stays away.
        if (live) {
          setEnabled(false);
          setReadFor(task.id);
        }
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

  // SW-121e3: the pill of the task panel reads this, from its own state.
  useRunGone(run, task.id, enabled === true, onRunGone);

  // FORGE-W5. The places of the member, and the clock of the 90 seconds. Both
  // are hooks, so they stay above each early return.
  const placesState = useAgentPlaces(enabled === true, task.id);
  /** FORGE-READY (§21.6). Null while the mode is off, and then the block is as before. */
  const { ready } = placesState;
  // The places decide whether the Ask line shows, so they are part of the answer.
  const settled =
    readFor === task.id &&
    (enabled !== true || placesState.picker !== null || placesState.none || placesState.failed);
  useEffect(() => {
    if (settled) onSettled?.(task.id);
  }, [settled, task.id, onSettled]);
  // FORGE-10b: the member's own agent on an own machine can stop before it
  // finished, and the run still reads open. With the flag off, the block asks
  // nothing. A question or a stop keeps the run, so only a run at work can be one.
  // FORGE-10d: a claimed run names the token of its agent, and not the machine.
  const seat = placeOfConnection(placesState.places, run?.connection_id);
  const mayStop =
    placesState.forgeOn && seat && seat.starts !== "when_open" && run !== null && isRunMember(run, me) &&
    (run.status === "created" || run.status === "in_progress");
  /** A press made a new session of this task: the block shows it now. */
  async function showNewRun(next: string | undefined) {
    const from = run?.id;
    if (!from || !next) return;
    try {
      const detail = await agentRunsApi.get(next);
      // The member can be on another task now.
      if (runRef.current?.id === from) started({ run: detail.run, created: true });
    } catch {
      void refresh(from).catch(() => undefined);
    }
  }
  const stoppedAgents = useStoppedAgents({
    connectionId: mayStop ? seat.id : null,
    runId: run?.id ?? "",
    actAt: run?.last_agent_activity_at,
    onReread: placesState.reload,
    onStarted: (result) => showNewRun(result.newRunIds[0]),
  });
  // FORGE-4c-2: the machine of the agent is silent, and an answer of the member
  // waits there. The machine of the run can be gone from the list, so this asks
  // for any own machine. With none, no press can start an agent.
  const maySilent =
    placesState.forgeOn && placesState.places?.some((p) => p.starts !== "when_open") && run !== null &&
    isRunMember(run, me) && (run.status === "created" || run.status === "in_progress");
  const silentAgent = useSilentAgent({
    runId: maySilent ? run.id : null,
    projectId: task.project_id,
    places: placesState.places,
    ready,
    actAt: run?.last_agent_activity_at,
    onStarted: showNewRun,
    onReread: placesState.reload,
  });
  /** No agent read the answer, so nothing here may say that the agent works. */
  const silent = silentAgent.silent;
  /** Nobody knows yet if the machine is silent, so the head makes no claim about the agent. */
  const checking =
    (placesState.places === null && run !== null && isRunMember(run, me)) || (Boolean(maySilent) && silentAgent.checking);
  /** The machine said that this agent is gone, so nothing here may say that it works. */
  const lost = isStopped(stoppedAgents.read, run?.id);
  // The pill of the task panel reads these same two facts.
  useRunReport(task.id, lost, onRunStopped);
  useRunReport(task.id, silent !== null, onRunSilent);
  useRunReport(task.id, run?.status === "created" && run.agent_has_it === true, onRunTaken);
  /** The session that the member sent away with Try again, Change or Ask again. */
  const [dismissed, setDismissed] = useState<string | null>(null);
  /** A session that the block draws: an open one, or one that ended and waits to be read. */
  const shownRun =
    run && run.id !== dismissed && (isOpenRun(run) || (run.status === "completed" && !taskDone) || run.status === "failed")
      ? run
      : null;
  // SRV-5d. The work log of the session that shows.
  const workLog = useWorkLog(enabled === true ? (shownRun?.id ?? null) : null, shownRun !== null && isOpenRun(shownRun), AGENT_RUN_POLL_MS, task.id, readFor === task.id);
  const startPlace = placesState.places?.find((p) => p.id === run?.connection_id) ?? null;
  // FORGE-READY (§21.7): the machine of a start can go away after the press. So
  // the card reads the machines each minute while a start waits, and also while
  // the Ask line shows a machine that is not ready, because a person can repair
  // one. A start that an agent claimed is no start any more.
  // An agent that took the start holds it, so the server refuses a move (task 7383).
  const wentAway = run?.status === "created" && !run.agent_has_it ? awayStart(run.connection_id, placesState.leftOf(run.connection_id), ready) : null;
  // With another open session of the member here, the server refuses a new start.
  const away = wentAway && otherOpenMine ? { ...wentAway, other: null } : wentAway;
  /** The Ask line is the box of a change, unless the list says that the ready mode is off (§21.12). */
  const changeNow =
    changeBox?.open && shownRun?.status === "completed" && changeBox.runId === shownRun.id && !placesState.readyOff
      ? changeBox
      : null;
  const asksHere = enabled === true && (shownRun === null || changeNow !== null);
  useReread(
    ready !== null &&
      (run?.status === "created" || (asksHere && (ready.notReady.length > 0 || placesState.picker?.length === 0))),
    placesState.reload,
  );
  const startFrom = useStartFrom(
    run?.status === "created" ? run.id : null,
    run?.created_at,
    ready ? away !== null : machineWaits(startPlace, task.project_id),
    ready ? nothing : placesState.reload,
  );
  const startingNow = useStartingClock(run?.status === "created", startFrom);
  // M1 (ORC-3): the block sits above the task card's tabs, so its first read
  // must not move the Add row and the tab bar. Until the read answers, keep
  // the space of the Ask state, the most common result, with the real frame.
  // A finished session is taller and still moves them, and it is the thing to
  // see. Routes that are off (`false`) draw nothing.
  const placeholder = (
    <div className="invisible" aria-hidden data-ask-agent-placeholder="">
      <AgentBlockFrame
        state="placeholder"
        label={BLOCK_COPY.askLabel}
        foot={
          <Button variant="ghost" size="sm" tabIndex={-1} disabled>
            {BLOCK_COPY.change}
          </Button>
        }
      >
        <Button size="sm" tabIndex={-1} disabled>
          {BLOCK_COPY.start}
        </Button>
      </AgentBlockFrame>
    </div>
  );
  // CLD-3b. No run is here to poll, so the card looks for the one that the
  // cloud session opens with its claim. A new task ends the wait.
  useHandoffWatch(handedOffFor === task.id, task.id, run?.id ?? null, (found) => {
    setHandedOffFor(null);
    started({ run: found, created: false });
  });
  // SRV-5d, M1: the first draw also waits for the first read of the log.
  if (enabled === null || (enabled && workLog.waiting)) return placeholder;
  if (!enabled) return null;

  // EA-12d: the caller may ask an agent while they have no open run here.
  const canAsk = !otherOpenMine && !(run && isOpenRun(run) && hasOpenRunOf([run], me));
  function started(result: AgentStartResult) {
    setSeed(null);
    setChangeBox(null);
    setMoving(null);
    setDismissed(null);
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

  // SW-24. The newest handoff note: it lives in the Details fold now.
  const noteActivity = run ? newestHandoff(activities) : idleNote;
  const noteCard = noteActivity ? (
    <HandoffCard activity={noteActivity} labels={personLabels} />
  ) : null;

  // SW-59b. The verifier run is another run than the one that shows.
  const verifiedLine =
    verifiedBy && verifiedBy.runId !== run?.id ? (
      <p
        className="flex min-w-0 items-center gap-1.5 text-xs text-muted-foreground"
        data-agent-verified-by=""
        title="The agent chose its own role. It is evidence for a reviewer and no gate."
      >
        <Icon name="ShieldCheck" size={12} className="shrink-0" aria-hidden />
        <span className="min-w-0 truncate">{verifiedByText(verifiedBy)}</span>
      </p>
    ) : null;

  /** The Ask line, or why it cannot show. *change* is the box of "Ask for a change" (READY-4). */
  function askLine(change: { runId: string; text: string } | null = null) {
    if (placesState.failed) {
      return (
        <AgentBlockFrame state="places-failed" label={BLOCK_COPY.askLabel}>
          <div className="flex items-center gap-2 text-xs text-muted-foreground" role="alert">
            <span className="min-w-0 flex-1">{BLOCK_COPY.listFailed}</span>
            <Button size="sm" variant="secondary" onClick={placesState.reload}>
              {BLOCK_COPY.tryAgain}
            </Button>
          </div>
        </AgentBlockFrame>
      );
    }
    if (placesState.picker === null) return placeholder;
    return (
      <AgentAskLine
        key={change ? `change:${change.runId}` : `${task.id}:${seed?.n ?? 0}`}
        taskId={task.id}
        projectId={task.project_id}
        email={me}
        places={placesState.picker}
        onStarted={started}
        taskNumber={task.task_number}
        org={access.organization?.id}
        addPlace={placesState.cloudOn}
        onHandoff={(on) => setHandedOffFor(on ? task.id : null)}
        initialText={change ? change.text : seed?.text}
        startOpen={change !== null || Boolean(seed)}
        change={
          change && {
            onText: (text) => setChangeBox((box) => box && { ...box, text }),
            onClose: () => toggleChange(change.runId, false),
          }
        }
        startPicking={change ? false : seed?.picking}
        ready={ready}
        onRefused={placesState.reload}
        refused={change ? null : seed?.refused}
      />
    );
  }
  /** Open or close the box of "Ask for a change". It keeps the words of its session. */
  function toggleChange(runId: string, open: boolean) {
    setChangeBox((box) => ({ runId, text: box?.runId === runId ? box.text : "", open }));
    if (!open) {
      requestAnimationFrame(() => document.querySelector<HTMLElement>("[data-agent-ask-change]")?.focus());
    }
  }

  if (!shownRun && moving) {
    // The start before this one ended, and the new one did not answer yet.
    return (
      <AgentStarting
        view={{ kind: "starting", name: moving.name }}
        busy
        canEnd={false}
        canChange={false}
        onCancel={nothing}
        onTryAgain={nothing}
        onChange={nothing}
      />
    );
  }
  if (!shownRun) {
    const askUi = canAsk && !placesState.none ? askLine() : null;
    const rare = noteCard || verifiedLine;
    if (!askUi && !rare) return null;
    return (
      <>
        {askUi}
        {rare ? (
          <div className="mb-3 rounded-lg border border-border bg-card px-3 py-1.5" data-agent-idle-details="">
            <AgentBlockDetails>
              {verifiedLine}
              {noteCard}
            </AgentBlockDetails>
          </div>
        ) : null}
      </>
    );
  }
  const live = shownRun;

  const client = clientName(live.client_via);
  const who = live.client_name?.trim() || client;
  const placeLook = agentPlaceLine(live);
  // The closures below cannot see the narrowing of `run` above.
  const shownRunId = live.id;
  const host = httpsHost(live.external_link);
  const ephemeral = newestEphemeral(activities);
  // CIV-14b: the images that the agent put on the line that shows.
  const lineImages = activityImages(newestEphemeralActivity(activities));
  const elicitation = latestElicitation(activities, live);
  const answer =
    elicitation &&
    (answerTo(activities, elicitation) ??
      (sent && sent.in_reply_to === elicitation.id ? sent : null));
  const cardOpen = Boolean(elicitation && !answer && live.status === "awaiting");
  // SW-121e2: the server says nobody can answer the open question. The card
  // reads the key only, and decides no rule.
  const gone = elicitation ? goneAddressee(live.open_elicitation, elicitation, activities) : null;
  // EA-6g: a typed archive request. Only the run's member may answer it.
  const archiveRequest = cardOpen ? archiveRequestOf(elicitation) : null;
  const archiveMine = isRunMember(live, me);
  // An expired request is stale: the server takes a reply, and a decline.
  const archiveStale = archiveRequest !== null && archiveExpired(archiveRequest);
  const canStop = STOPPABLE.has(live.status) && state !== "stopping";
  // EA-14a: one AI for each task. The card says who holds the task, and the
  // run's member, an assignee or an admin may release it. H-409 item 2: the
  // admin is a holder of the gateway's release permission, not `is_admin`.
  const holding = isOpenRun(live);
  // The server says it for a start, and it also knows the lead of the project.
  const canRelease = live.may_end ?? canReleaseRun(live, {
    me,
    isAdmin: hasCapability(access, RELEASE_ADMIN_PERMISSION),
    assignees: task.assignees,
  });
  const canReply = REPLYABLE.has(live.status) && (!cardOpen || archiveStale);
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
    say: (why: string) => void = setError,
  ) {
    if (!run) return false;
    // "Start on <machine>" can write after the card shows another task. That card keeps its state.
    const drawn = shownTask.current === task.id;
    if (drawn) {
      setBusy(true);
      setError(null);
      setOptimistic(guess);
    }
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
      say(failed.text);
      // A 409: the run moved under the member. Show its newest state.
      if (failed.reload) void refresh(run.id).catch(() => undefined);
      return false;
    } finally {
      if (drawn) setBusy(false);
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

  /** FORGE-STEER: the same box, but a message to the running agent. A retry
   * of the same words sends the same key, so one message is one row. */
  async function sendSteer() {
    const text = reply.trim();
    if (!text) return;
    const held = steerKey.current;
    const key = held && held.text === text ? held.key : newIdempotencyKey();
    steerKey.current = { text, key };
    const ok = await write(
      () => agentRunsApi.steer(shownRunId, steerPayload(text, key)),
      state ?? "working",
      "Could not send the message.",
    );
    if (ok) {
      steerKey.current = null;
      setReply("");
    }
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


  /**
   * End a start that no agent took. A Stop waits for an act of the agent, and
   * none is there, so the block would read "Stopping" for ever. A release ends
   * it at once, and no machine takes it then. The server ends it only while no
   * agent holds it, and answers 409 otherwise. Then this reads the run again:
   * an agent at work shows, and a start that ended in another way counts as
   * ended. A start that an agent holds with no act yet gives the words of the
   * server. True when the start is over.
   */
  async function giveUpStart(say?: (why: string) => void): Promise<boolean> {
    let working = false;
    const ok = await write(
      async () => {
        try {
          await agentRunsApi.release(shownRunId, { expected_status: "created" });
        } catch (err) {
          if (!(err instanceof ProjectsApiError && err.status === 409)) throw err;
          const now = (await agentRunsApi.get(shownRunId)).run;
          if (now.status === "created") throw err;
          working = isOpenRun(now);
        }
      },
      "stale",
      "Could not stop the agent.",
      say,
    );
    return ok && !working;
  }

  /** Both ends of a session: a long one has its first words and its answer on two pages. */
  async function allOf(id: string) {
    const [first, last] = await Promise.all([agentRunsApi.get(id), agentRunsApi.get(id, undefined, "newest")]);
    return mergeActivities(first.activities, last.activities);
  }

  /** Try again and Change: give up the session that did not start, then ask anew
   * with the words of the member. The words come first, so a failed read ends nothing.
   * FORGE-READY: the list comes before them. With no ready place the start keeps
   * its turn on its machine, because a release would leave the member with nothing. */
  async function startOver(picking: boolean) {
    setBusy(true);
    setError(null);
    let text: string;
    let failed: string = BLOCK_COPY.wordsFailed;
    try {
      if (ready) {
        failed = BLOCK_COPY.listFailed;
        const now = await placesState.reread();
        if (runRef.current?.id !== shownRunId) return;
        if (now.ready && now.picker?.length === 0) {
          const left = now.leftOf(live.connection_id) ?? now.ready.notReady[0];
          // A machine that went away has its own card, with the same sentence.
          if (!left) setError(BLOCK_COPY.noneReady);
          else if (!awayStart(live.connection_id, now.leftOf(live.connection_id), now.ready)) setError(leftText(left));
          return;
        }
        failed = BLOCK_COPY.wordsFailed;
      }
      text = await wordsToSend(activities.length ? activities : await allOf(shownRunId), allOf);
    } catch {
      setError(failed);
      return;
    } finally {
      setBusy(false);
    }
    if (runRef.current?.id !== shownRunId) return;
    if (await giveUpStart()) setSeed({ text, picking, n: (seed?.n ?? 0) + 1 });
  }

  /**
   * FORGE-READY (§21.7). One press: read the list again, give up the start that
   * waits, and start the same words on the machine of the button.
   *
   * ⚠️ The task, the session, the words and the place are those of the press. So
   * the move ends for that task also when the card is closed or shows another
   * one, and it never writes on that other task. A refusal then shows as a
   * notice. On the same task it shows in the Ask line, with the words in the box.
   * Nothing ends when the list or the words cannot be read, when that machine is
   * not ready any more, or when an agent took the start.
   */
  async function startElsewhere(other: BlockPlace) {
    if (movingRun.current === shownRunId) return;
    movingRun.current = shownRunId;
    setMoving(other);
    setError(null);
    const here = () => shownTask.current === task.id;
    const say = (why: string) => {
      if (here()) setError(why);
      else toast.show({ key: `agent-move:${task.id}`, variant: "error", title: BLOCK_COPY.lookAt(task.title), description: why });
    };
    let failed: string = BLOCK_COPY.listFailed;
    try {
      const now = await placesState.reread();
      if (!now.ready?.places.some((p) => p.id === other.id)) {
        const left = now.leftOf(other.id);
        say(left ? leftText(left) : BLOCK_COPY.listFailed);
        return;
      }
      failed = BLOCK_COPY.wordsFailed;
      const text = await wordsToSend(activities.length ? activities : await allOf(shownRunId), allOf);
      if (!(await giveUpStart(say))) return;
      const body = instructionOf(text).slice(0, MAX_INSTRUCTION);
      const attempt = startKey(null, other.id, body, newIdempotencyKey);
      try {
        const result = await startOnPlace(task.id, other.id, body, attempt.key);
        writeLastPlace(me, task.project_id, other.id);
        if (here()) started(result);
        else onActivity?.();
      } catch (err) {
        const error = startFailure(...failureOf(err));
        if (!here()) return say(error);
        // The release above ended this session, also when its re-read did not answer yet.
        setDismissed(shownRunId);
        setRun((held) => (held?.id === shownRunId && isOpenRun(held) ? { ...held, status: "released", state: null } : held));
        setSeed({ text, picking: false, n: (seed?.n ?? 0) + 1, refused: { placeId: other.id, attempt, error } });
        placesState.reload();
      }
    } catch {
      say(failed);
    } finally {
      movingRun.current = null;
      if (here()) setMoving(null);
    }
  }

  /** No agent is there to read a message, or nobody knows if one is. */
  const quiet = lost || silent !== null;
  const blk = blockState(live, cardOpen);
  const asking = blk === "asks";
  const place = startPlace;
  const machine = machineNameOf(live, placesState.places);
  const elapsed = tookText(live.started_at ?? live.created_at, new Date().toISOString());

  // The rare parts, behind ONE fold: who holds the task and Release, a strand,
  // the verify line, the machine and the model, the session link, the note.
  const fold = (
    <AgentBlockDetails>
      {/* The plan waits here while the agent asks: the question comes first. */}
      {asking ? <AgentRunPlan plan={live.plan} /> : null}
      {quiet && !asking ? <AgentRunPlan plan={live.plan} /> : null}
      {/* EA-14a: who holds the task, and the Release control. The holder
          wraps and never truncates. A strand takes a second row, and Release
          sits at its end, so the narrow panel clips nothing (task 1045c). */}
      {holding ? (
        <div className="flex min-w-0 flex-col gap-1 text-xs" data-agent-held-by="">
          <div className="flex min-w-0 items-center gap-1.5">
            <p className="min-w-0 break-words text-muted-foreground" data-agent-holder="">
              {heldByLine(live, personLabels)}
            </p>
            {runHolderFree(live) ? (
              <span
                className="shrink-0 rounded border border-border px-1 text-[10px] uppercase tracking-wide text-muted-foreground"
                data-agent-held-stale=""
                title="No activity for a long time. The next claim can take this task."
              >
                {STALE_HOLD_TEXT}
              </span>
            ) : null}
            {live.stranded ? null : releaseControl}
          </div>
        </div>
      ) : null}
      {verifiedLine}
      {/* SW-106: where the session runs, and on which model. It shows only when
          the session reported a machine, a kind or a model. Task 3887: the
          mark of the machine follows its name, as on the Map. */}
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
      {host ? (
        <a
          href={live.external_link ?? undefined}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex min-w-0 items-center gap-1 text-xs text-primary hover:underline"
          title={`Open the session on ${host}`}
        >
          <Icon name="ExternalLink" size={12} className="shrink-0" aria-hidden />
          <span className="truncate">{host}</span>
        </a>
      ) : null}
      {noteCard}
    </AgentBlockDetails>
  );
  // SRV-5d: the work log shows above the fold, in each state of the block.
  const logNode = <AgentWorkLog key={shownRunId} rows={workLog.rows} failed={workLog.failed} noSteps={sendsNoSteps(workLog.tool)} onRetry={workLog.retry} />;
  const details = (
    <>
      {logNode}
      {fold}
    </>
  );

  // A strand is a warning, so it stays OUTSIDE the fold, in every open state.
  const strandNode =
    holding && live.stranded ? (
      <div className="flex min-w-0 items-center gap-2 text-xs" data-agent-held-by="">
        <p
          className="min-w-0 break-words text-warning"
          data-agent-stranded=""
          title="The session went quiet. Release it to give the task back."
        >
          {strandedLine(live.stranded)}
        </p>
        {releaseControl}
      </div>
    ) : null;

  const stoppedNode = mayStop ? (
    <StoppedAgentsView
      read={stoppedAgents.read}
      runId={live.id}
      machineOff={seat.starts === "offline"}
      busy={stoppedAgents.busy}
      said={stoppedAgents.said}
      error={stoppedAgents.error}
      onStart={(ids) => void stoppedAgents.start(ids)}
      onReload={stoppedAgents.reload}
    />
  ) : null;

  const silentNode = silent ? <SilentAgentView {...silentAgent.view} /> : null;
  // It stays after the row left: "This agent cannot start again from here now."
  const silentError = silentAgent.error ? (
    <p role="alert" className="break-words text-xs text-destructive" data-silent-error="">
      {silentAgent.error}
    </p>
  ) : null;

  const confirms = (
    <>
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
        title={BLOCK_COPY.stopTitle}
        body={BLOCK_COPY.stopBody(client)}
        note={stopNote(live, client, placesState.cloudOn, isRunMember(live, me))}
        confirmLabel={BLOCK_COPY.stopConfirm}
        confirmVariant="destructive"
        icon="CircleStop"
        busy={busy}
        onConfirm={() => void stop()}
        onCancel={() => setConfirmStop(false)}
      />
    </>
  );

  // FORGE-STEER: the two keys come to the run's own member only, with the flag
  // on. A missing key draws nothing new.
  // Task 7309: a link to the session that the agent itself gave opens with no
  // flag, because the member's own run holds it already.
  const mine = isRunMember(live, me);
  const canOpen =
    mine && (canOpenSession(live.reach, client) || opensTheSession(openSessionUrl(null, live.external_link)));
  const steering = canReply && canSteer(live) && isRunMember(live, me);
  const lastSteer = steering ? sentSteer(live.steers, live.steer_unread) : null;
  const openControl = canOpen ? (
    <AgentOpenSession
      phone={phone}
      reach={reachOf(live.reach)}
      externalLink={live.external_link}
      onMessage={canReply ? () => replyInput.current?.focus() : undefined}
    />
  ) : null;

  const stopControl = canStop ? (
    // In the docked panel the control is its icon, with its name as the label
    // and the tip. A wider panel shows the word too.
    <Button
      variant="ghost"
      size="sm"
      icon="CircleStop"
      aria-label="Stop agent"
      title="Stop agent"
      data-agent-stop=""
      disabled={busy}
      onClick={() => setConfirmStop(true)}
    >
      <span className="hidden @md:inline">{BLOCK_COPY.stop}</span>
    </Button>
  ) : null;

  // The refusal of Cancel has the words of the "taken" state, which shows them already.
  const saidAbove = blk === "starting" && !lost && !silent && live.status === "created" && live.agent_has_it === true && error?.startsWith(BLOCK_COPY.taken.split(".")[0]);
  const errorLine = error && !saidAbove ? (
    <p role="alert" className="text-xs text-destructive">
      {error}
    </p>
  ) : null;

  if (blk === "starting" && !lost && !silent) {
    return (
      <>
        <AgentStarting
          view={startingView({ created_at: startFrom, agent_has_it: live.agent_has_it }, place, machine ?? who, startingNow, task.project_id)}
          busy={busy}
          canEnd={canRelease}
          canChange={ready ? ready.places.some((p) => p.id !== live.connection_id) : (placesState.places?.length ?? 0) > 1}
          away={away}
          moving={moving !== null}
          canReturn={away !== null && canStillStart(away.left, live.created_at, startingNow, live.start_refused)}
          onStartOn={() => away?.other && void startElsewhere(away.other)}
          onCancel={() => void giveUpStart()}
          onTryAgain={() => void startOver(false)}
          onChange={() => void startOver(true)}
          status={live.status}
          help={
            mine ? (
              <WaitsHelp
                name={place?.name ?? who}
                promptFor={(origin) =>
                  waitingPrompt(
                    { id: task.id, number: task.task_number, org: access.organization?.id },
                    shownRunId,
                    origin,
                  )
                }
              />
            ) : null
          }
          strand={strandNode}
          details={details}
          error={ready ? errorLine : null}
        />
        {stoppedNode}
        {silentError}
        {ready ? null : errorLine}
        {confirms}
      </>
    );
  }

  if (blk === "finished") {
    const failed = live.status === "failed";
    const ended = live.ended_at ? new Date(live.ended_at) : null;
    const clock = ended
      ? ended.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
      : null;
    const took = tookText(live.started_at ?? live.created_at, live.ended_at);
    return (
      <>
        <AgentFinished
          who={who}
          failed={failed}
          when={[clock, took ? `took ${took}` : null].filter(Boolean).join(", ") || null}
          summary={summaryOf(activities)}
          tiles={resultTiles(live.results)}
          earlier={earlier}
          busy={busy}
          onCloseTask={onCloseTask}
          onSendChange={(text) =>
            write(
              () => agentRunsApi.post(shownRunId, replyPayload(text)),
              "answered",
              "Could not send the request.",
            )
          }
          change={
            failed || placesState.readyOff
              ? null
              : { open: changeNow !== null, onToggle: (open) => toggleChange(shownRunId, open) }
          }
          onAskAgain={() => {
            setDismissed(shownRunId);
            setSeed({ text: "", picking: false, n: (seed?.n ?? 0) + 1 });
          }}
          details={details}
          error={error}
          status={live.status}
        />
        {changeNow ? askLine(changeNow) : null}
        {confirms}
      </>
    );
  }

  return (
    <>
      <AgentBlockFrame
        state={lost ? "stopped" : silent ? "silent" : blk}
        status={live.status}
        tone={asking || quiet ? "warn" : "plain"}
        label={`Agent session of ${client}`}
        foot={
          canReply && !quiet ? (
            <AgentReplyBox
              value={reply}
              onChange={setReply}
              onSend={() => void (steering ? sendSteer() : sendReply())}
              busy={busy}
              inputRef={replyInput}
              label={steering ? BLOCK_COPY.message : `Reply to ${client}`}
              placeholder={steering ? `${BLOCK_COPY.message}\u2026` : BLOCK_COPY.tell}
              sendLabel={BLOCK_COPY.send}
              maxLength={steering ? STEER_MAX : undefined}
            />
          ) : null
        }
      >
        {lost ? (
          // No time, no Stop and no Open: no agent is there.
          <AgentBlockHead
            icon="CircleAlert"
            iconClass="text-warning"
            title={STOPPED_COPY.one(who)}
            wrap
            sub={machine ? BLOCK_COPY.onMachine(machine) : undefined}
          />
        ) : silent ? (
          <AgentBlockHead
            icon="CircleAlert"
            iconClass="text-warning"
            title={SILENT_COPY.title(silentAgent.view.machine, silentSince(silent.lastSeenAt))}
            wrap
            sub={SILENT_COPY.saved}
          />
        ) : (
          <AgentBlockHead
            icon={asking ? "CircleHelp" : state === "stopping" ? "CircleStop" : "Bot"}
            iconClass={asking ? "text-warning" : "text-primary"}
            title={
              asking
                ? gone === null ? BLOCK_COPY.asks(who) : BLOCK_COPY.asksAgain(who)
                : state === "stopping" ? BLOCK_COPY.stopping : checking ? who : BLOCK_COPY.works(who)
            }
            wrap={asking && gone !== null}
            time={elapsed}
            end={
              stopControl ?? undefined
            }
            sub={
              <span className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-0.5">
                <WhereLine machine={machine} />
                {state && state !== "working" && state !== "answered" && !asking ? (
                  <AgentPill
                    state={state}
                    size="sm"
                    clientVia={live.client_via}
                    memberEmail={live.member_email}
                    thought={ephemeral}
                    labels={personLabels}
                  />
                ) : null}
              </span>
            }
          />
        )}

        {/* Task 7309: the way into the session, on its own line with its words.
            With no link, the member reads where to look, once it is known that
            the machine is not silent. Only for their own run:
            nobody else can open it. */}
        {quiet ? null : openControl ? (
          <div className="flex">{openControl}</div>
        ) : mine && machine && !checking ? (
          <p className="break-words text-xs text-muted-foreground" data-agent-see-it="">
            {BLOCK_COPY.seeIt(client, machine)}
          </p>
        ) : null}

        {/* LIMIT-1c: a session that waits on the Claude limit of its machine. */}
        {pausedLimitOf(live.paused_limit) && !quiet ? (
          <div className="flex" data-agent-run-paused="">
            <PausedLimitChip limit={pausedLimitOf(live.paused_limit)} onTask resetsAt={live.paused_resets_at} />
          </div>
        ) : null}

        {strandNode}
        {stoppedNode}
        {silentNode}
        {silentError}

        {/* SW-64b: the agent did not read a steer in 10 minutes. */}
        {quiet ? null : <SteerNotReadLine value={live.steer_unread} />}

        {lastSteer && !quiet ? (
          <p className="text-xs text-muted-foreground" data-agent-steer={lastSteer.read ? "read" : "sent"}>
            {lastSteer.read ? BLOCK_COPY.messageRead : BLOCK_COPY.messageSent}
          </p>
        ) : null}

        {/* The newest thought, and the images that the agent put on it. */}
        {!asking && !quiet && ephemeral && live.status !== "failed" ? (
          <p
            className="min-w-0 truncate text-xs text-muted-foreground"
            title={ephemeral}
            data-agent-ephemeral=""
          >
            <MarkdownBody content={ephemeral} inline />
          </p>
        ) : null}
        {!asking && !quiet && ephemeral && live.status !== "failed" && lineImages.length > 0 ? (
          <div data-agent-ephemeral-images="">
            <AgentImageStrip images={lineImages} agentLabel={client} />
          </div>
        ) : null}

        {asking || quiet ? null : <AgentRunPlan plan={live.plan} />}

        {elicitation ? (
          // EA-18b: the answer part is ONE component, shared with the Questions list.
          <AgentQuestionCard
            key={`${elicitation.id}:${cardNonce}`}
            retryToken={retryToken}
            elicitation={elicitation}
            run={live}
            clientLabel={client}
            answer={answer}
            open={cardOpen}
            plain
            canAnswer={live.can_answer !== false}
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
                {BLOCK_COPY.yesSend}
              </Button>
              <Button
                size="sm"
                variant="secondary"
                icon="X"
                disabled={busy}
                onClick={() => setPendingAnswer(null)}
              >
                {BLOCK_COPY.goBack}
              </Button>
            </div>
          </div>
        ) : null}

        {/* A silent machine has no reply box, and no agent has the answer. */}
        {withdrawShown(live, answer, archiveMine, canReply && !silent) ? (
          live.answer?.changeable ? (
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
                  {changing ? BLOCK_COPY.keepAnswer : BLOCK_COPY.changeAnswer}
                </Button>
                <Button
                  size="sm"
                  variant="secondary"
                  icon="Undo2"
                  disabled={busy}
                  onClick={() => void withdraw()}
                >
                  {BLOCK_COPY.withdrawAnswer}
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

        {errorLine}
        {details}
      </AgentBlockFrame>
      {confirms}
    </>
  );
}
