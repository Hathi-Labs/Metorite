"use client";

/**
 * "Ask an agent" (WS-55 EA-12d, `external_agent_access.md` §12.1).
 *
 * A member picks one of their own live agent connections and writes the
 * instruction. Send starts a `created` run with that `prompt`, and the run
 * panel then shows "Queued for <client>". The rules are in
 * `lib/askAgent.ts`. This file only draws them.
 *
 * The member's connections come from the Integrations client
 * (`listMyAgents`, EA-4b). There is one reader of that list, not a second one here.
 *
 * **One task or many (WS-55 EA-13e, EA3-43).** The run panel gives one
 * `taskId` and reads `onStarted`, as before. The board's menu and its bulk bar
 * give `tasks`, at most `MAX_BULK_ASK`. Then Send starts one run for each task,
 * each with its own idempotency key, and the dialog shows the result of each
 * task on its own row. A 409 shows the server's text on that row, and the
 * other tasks still go. No new route: it is the one start of EA-12d.
 *
 * **The short dialog (FORGE-9a, `metorite_forge.md` §11.1).** For ONE task,
 * while the gateway says `quick_start` (`FORGE_ORGS`), the text is optional
 * and the button says Start. `lib/quickAsk.ts` holds those rules. Off, with
 * two tasks, or while the member may have an open run on the task, this dialog
 * does what it did before: a prompt on an open run answers its question.
 *
 * **Claude cloud (CLD-3b, §19.4).** Only the short dialog offers it. Start then
 * copies a prompt, opens claude.ai and starts no run here. Two or more tasks,
 * and the long dialog, never offer it.
 *
 * **Ready places (FORGE-READY, `metorite_forge.md` §21.6).** The read names the
 * tasks of the ask. While the server sends `ready`, the list holds only places
 * that take a start now, and one folded line holds the other computers. With no
 * place at all, the dialog says why, and it has no Start. A refusal reads the
 * list again and keeps the words. While a computer is not ready, the open dialog
 * reads the list each minute, because a person can repair it.
 */

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";

import { listMyAgents, type AgentConnection, type CloudPlaceRow, type MyAgents } from "@/app/integrations/lib/agents";
import { useAccess } from "@/components/AccessProvider";
import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import { Textarea } from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";
import SelectButton from "@/components/ui/SelectButton";

import { agentRunsApi } from "../lib/api";
import type { AgentStartResult } from "../lib/agentRuns";
import { isCloudPlace, pickerPlaces, waitsForMember } from "../lib/agentBlock";
import { BLOCK_COPY } from "../lib/agentBlockCopy";
import { type Handoff, cloudPrompt, handOff } from "../lib/cloudHandoff";
import { leftText, notReadyPlaces, pickableRows, placeLine, placeOf, readyMode, splitByProject } from "../lib/agentPlaces";
import {
  ASK_COPY,
  type AskOutcome,
  type AskTarget,
  BULK_STARTS,
  CONNECT_AGENT_HREF,
  MAX_BULK_ASK,
  MAX_INSTRUCTION,
  SPLIT_PROJECTS,
  askableConnections,
  bulkDescription,
  bulkLimitText,
  failureOf,
  notReadyOf,
  outcomeLine,
  startFailure,
  startMany,
  startPayload,
} from "../lib/askAgent";
import {
  type StartAttempt,
  canSend,
  isQuickAsk,
  keepPlaceOf,
  keepQuickStart,
  keepReady,
  knownQuickStart,
  knownReady,
  lastPlaceOf,
  opensShort,
  quickPlace,
  startQuick,
} from "../lib/quickAsk";
import { CloudHandoff } from "./CloudHandoff";
import { useReread } from "./AgentStarting";
import { StartNote } from "./AgentWhere";
import { NoneReady, NotReadyFold } from "./NotReadyPlaces";
import { QuickAskFields } from "./QuickAskFields";
import { forgetPlaces } from "./useAgentPlaces";

interface Props {
  open: boolean;
  /** One task, from the run panel. Give this or `tasks`. */
  taskId?: string;
  /** One or more tasks, from the board (EA-13e). At most `MAX_BULK_ASK`. */
  tasks?: readonly AskTarget[];
  /** The member, for the key of the last machine (FORGE-9a). */
  email?: string;
  onClose: () => void;
  /** The run started, for `taskId`. The panel shows it. */
  onStarted?: (result: AgentStartResult) => void;
  /** Every task of `tasks` was tried. The board reads its tasks again. */
  onFinished?: (outcomes: AskOutcome[]) => void;
}

export function AskAgentDialog({ open, taskId, tasks, email = "", onClose, onStarted, onFinished }: Props) {
  const targets: readonly AskTarget[] = tasks ?? (taskId ? [{ id: taskId }] : []);
  const overLimit = targets.length > MAX_BULK_ASK;
  /** The result of each task after a bulk Send. */
  const [outcomes, setOutcomes] = useState<AskOutcome[] | null>(null);
  /** The connections, or `null` while the list loads. */
  const [found, setRows] = useState<AgentConnection[] | null>(null);
  /** The ones that a member may pick. In the ready mode, only the ready ones. */
  const rows = found && pickableRows(found);
  /** A press was refused in this open dialog, so the typed words stay on the screen. */
  const [refused, setRefused] = useState(false);
  const [listFailed, setListFailed] = useState(false);
  /** CLD-3b: the cloud places, or `undefined` while the server sends no such key. */
  const [cloud, setCloud] = useState<CloudPlaceRow[] | undefined>(undefined);
  const [handoff, setHandoff] = useState<Handoff | null>(null);
  const org = useAccess().access.organization?.id ?? null;
  const [connectionId, setConnectionId] = useState("");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  /** Something to know, where nothing failed (FORGE-9a). */
  const [notice, setNotice] = useState<string | null>(null);
  /**
   * May the dialog be the short one (FORGE-9a)? While the reads run, the last
   * word of the gateway on this page, so a second open does not jump.
   */
  const [quickStart, setQuickStart] = useState(knownQuickStart);
  /** Held from the open, because a refresh of the board can drop the row. */
  const [projectId] = useState(() => targets[0]?.projectId ?? "");
  const [projectIds] = useState(() => targets.map((t) => t.projectId));
  /** The machine that the member picked in the short dialog. */
  const [picked, setPicked] = useState<string | null>(null);
  const [picking, setPicking] = useState(false);
  const attempt = useRef<StartAttempt | null>(null);

  const taskIds = targets.map((t) => t.id).join(",");
  const me = useRef(email);
  /** Is the dialog on the screen? A start asks it after its read. */
  const shown = useRef(false);
  /** The number of the newest read, so an older answer never replaces a newer one. */
  const reads = useRef(0);
  useEffect(() => {
    shown.current = open;
    return () => {
      shown.current = false;
    };
  }, [open]);
  useEffect(() => {
    me.current = email;
  }, [email]);

  useEffect(() => {
    if (!open) return;
    let live = true;
    const nr = ++reads.current;
    // Each open reads the list again: the member may have connected an agent
    // in another tab since the last open.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setRows(null);
    setListFailed(false);
    setError(null);
    setNotice(null);
    setOutcomes(null);
    setHandoff(null);
    setRefused(false);
    void listMyAgents({ taskIds: taskIds.split(",").filter(Boolean) })
      .then(async (found) => {
        const on = found?.quickStart === true;
        keepQuickStart(on);
        keepReady(readyMode(found?.connections));
        const short = await opensShort({
          quickStart: on,
          taskIds: taskIds.split(","),
          me: me.current,
          list: (id) => agentRunsApi.list(id, true),
        });
        if (!live) return;
        setQuickStart(short);
        if (nr === reads.current) show(found);
      })
      .catch(() => {
        if (live) {
          setRows([]);
          setQuickStart(false);
          setListFailed(true);
        }
      });
    return () => {
      live = false;
    };
  }, [open, taskIds]);

  function show(list: MyAgents | null) {
    const usable = askableConnections(list?.connections);
    const may = pickableRows(usable);
    setRows(usable);
    setCloud(list?.cloudPlaces);
    setConnectionId((current) => (may.some((row) => row.id === current) ? current : (may[0]?.id ?? "")));
  }

  /** FORGE-READY. The open dialog reads the list again. A failed read keeps the list. */
  const reread = useCallback(async () => {
    const nr = ++reads.current;
    try {
      const list = await listMyAgents({ taskIds: taskIds.split(",").filter(Boolean) });
      if (shown.current && nr === reads.current) show(list);
    } catch {
      // The words of a refusal are on the screen, and the next read comes in a minute.
    }
  }, [taskIds]);

  /** FORGE-READY (§21.7). A refusal of the place: the list is old, on this dialog and on each card. */
  function readAgain() {
    forgetPlaces();
    setRefused(true);
    void reread();
  }

  const payload = startPayload(connectionId, text);
  const quick = isQuickAsk(quickStart, targets.length);
  const places = quick ? pickerPlaces(rows, cloud) : [];
  const place = quick ? quickPlace(places, picked, () => lastPlaceOf(email, projectId)) : null;
  /** Task 7309: a press here starts nothing by itself, so nothing says Start. */
  const waits = waitsForMember(place);
  const ready = canSend({ quick, place, payload, overLimit });

  async function send() {
    if (!ready || busy) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    if (place && isCloudPlace(place)) {
      const { id, number } = targets[0];
      setHandoff(await handOff(cloudPrompt({ id, number, org }, text, window.location.origin)));
      setBusy(false);
      return;
    }
    if (place) {
      const target = targets[0];
      const done = await startQuick({
        taskId: target.id,
        placeId: place.id,
        text,
        attempt: attempt.current,
        me: email,
        list: (id) => agentRunsApi.list(id, true),
        stillOpen: () => shown.current,
        start: agentRunsApi.start,
        remember: (id) => keepPlaceOf(email, projectId, id),
      });
      attempt.current = done.attempt;
      setBusy(false);
      if (!done.ok && done.why === "closed") return;
      if (!done.ok && done.why === "needsText") {
        // The long dialog, with the text and the machine of the member.
        setQuickStart(false);
        setConnectionId(place.id);
        setNotice(done.maybeArrived ? ASK_COPY.maybeArrived : ASK_COPY.maybeWorking);
        // The last press may have made a run: the board reads its tasks again.
        if (done.maybeArrived) onFinished?.([]);
        return;
      }
      if (!done.ok) {
        if (done.notReady) readAgain();
        // The dialog keeps the text and the button, for a retry with the same key.
        setError(done.error);
        return;
      }
      setText("");
      if (tasks) {
        const sent: AskOutcome[] = [{ taskId: target.id, ok: true, result: done.result }];
        setOutcomes(sent);
        onFinished?.(sent);
      } else {
        onStarted?.(done.result);
      }
      return;
    }
    if (!payload) return;
    if (tasks) {
      try {
        const done = await startMany(tasks, connectionId, text, agentRunsApi.start);
        setOutcomes(done);
        if (done.every((o) => o.ok)) setText("");
        // FORGE-READY: a refusal can say that a place is not ready any more.
        else if (readyOn) forgetPlaces();
        onFinished?.(done);
      } finally {
        setBusy(false);
      }
      return;
    }
    try {
      const result = await agentRunsApi.start(targets[0].id, payload);
      setText("");
      onStarted?.(result);
    } catch (err) {
      if (notReadyOf(err)) readAgain();
      setError(startFailure(...failureOf(err)));
    } finally {
      setBusy(false);
    }
  }

  const loading = rows === null;
  /** FORGE-READY: the ready mode, and its known computers that take no start now. */
  const readyOn = loading ? knownReady() : readyMode(found);
  const notReady = notReadyPlaces(found);
  const empty = !loading && rows.length === 0 && places.length === 0;
  const stuck = empty && notReady.length > 0;
  const none = empty && !stuck;
  /**
   * A press that starts an agent says "Start" (task 7417). The long dialog of ONE
   * task is for an agent that can already work there, and a press then only writes to it.
   */
  const starts = !waits && (quick || (readyOn && targets.length > 1));
  /** In the ready mode a press starts an agent, so no line says that the request waits. */
  const startsNow: { description?: string } =
    readyOn && !quick ? { description: targets.length > 1 && !stuck && !none && !outcomes ? BULK_STARTS : undefined } : {};
  useReread(
    open && notReady.length > 0 && !outcomes && !handoff && !busy,
    useCallback(() => void reread(), [reread]),
  );

  const instructionBox = (
    <label className="block space-y-1">
      <span className="text-muted-foreground">{ASK_COPY.instructionLabel}</span>
      <Textarea
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder={ASK_COPY.instructionPlaceholder}
        rows={5}
        inputSize="sm"
        maxLength={MAX_INSTRUCTION}
        required
        disabled={busy}
      />
    </label>
  );

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={handoff ? BLOCK_COPY.handoffTitle : ASK_COPY.title}
      icon="Bot"
      size="md"
      description={quick ? undefined : tasks ? bulkDescription(targets.length) : ASK_COPY.description}
      {...startsNow}
    >
      <div className="space-y-3 p-3 text-xs" data-ask-agent-dialog="">
        {handoff ? (
          <CloudHandoff handoff={handoff} />
        ) : outcomes && readyOn ? (
          /* The list is of before the press, so it goes. After a refusal, the person keeps the words. */
          quick || outcomes.every((o) => o.ok) ? null : instructionBox
        ) : loading ? (
          <p className="text-muted-foreground">{ASK_COPY.loading}</p>
        ) : listFailed ? (
          <p role="alert" className="text-destructive">
            {ASK_COPY.listFailed}
          </p>
        ) : none ? (
          <div className="space-y-1" data-ask-agent-empty="">
            <p className="text-sm text-foreground">{ASK_COPY.empty}</p>
            <p className="text-muted-foreground">
              {ASK_COPY.emptyHint}{" "}
              <Link href={CONNECT_AGENT_HREF} className="text-primary hover:underline">
                {ASK_COPY.connect}
              </Link>
            </p>
          </div>
        ) : quick ? (
          outcomes ? null : (
            <>
              {stuck ? (
                <NoneReady places={notReady} hint={splitByProject(found, projectIds) ? SPLIT_PROJECTS : null} />
              ) : null}
              {/* ONE box in both states, so a person who types keeps the words, the focus and the caret. */}
              {place || refused || text ? (
                <QuickAskFields
                  places={places}
                  place={place}
                  text={text}
                  onText={setText}
                  picking={picking}
                  onPicking={setPicking}
                  onPick={setPicked}
                  addPlace={cloud !== undefined}
                  notReady={place ? notReady : []}
                  busy={busy}
                />
              ) : null}
            </>
          )
        ) : (
          <>
            {stuck ? (
              <NoneReady places={notReady} hint={splitByProject(found, projectIds) ? SPLIT_PROJECTS : null} />
            ) : (
              <div className="space-y-1">
                <span className="block text-muted-foreground">{ASK_COPY.agentLabel}</span>
                <SelectButton
                  label={ASK_COPY.agentLabel}
                  value={connectionId}
                  onChange={setConnectionId}
                  options={rows.map((row) => ({
                    value: row.id,
                    label: placeLine(placeOf(row)),
                  }))}
                  widthClass="max-w-full"
                  disabled={busy}
                />
                <NotReadyFold places={notReady} />
              </div>
            )}
            {!stuck || refused || text ? instructionBox : null}
          </>
        )}

        {place && !outcomes && !handoff ? <StartNote place={place} places={places} /> : null}

        {overLimit ? (
          <p role="alert" data-ask-agent-limit="" className="text-destructive">
            {bulkLimitText(targets.length)}
          </p>
        ) : null}

        {notice ? (
          <p
            role="status"
            data-ask-agent-notice=""
            className="rounded-md border border-border bg-muted px-2 py-1.5 text-foreground"
          >
            {notice}
          </p>
        ) : null}

        {/* With no place left, the list above can hold the same sentence. */}
        {error && !(stuck && notReady.some((p) => leftText(p) === error)) ? (
          <p
            role="alert"
            className="rounded border border-destructive/40 bg-destructive/10 p-2 text-destructive"
          >
            {error}
          </p>
        ) : null}

        {outcomes ? (
          <div className="space-y-1" data-ask-agent-results="">
            <p className="text-muted-foreground">{outcomeLine(outcomes)}</p>
            <ul className="space-y-1">
              {outcomes.map((outcome) => {
                const target = targets.find((t) => t.id === outcome.taskId);
                return (
                  <li
                    key={outcome.taskId}
                    data-ask-agent-result={outcome.ok ? "sent" : "refused"}
                    className="flex items-start gap-1.5"
                  >
                    <Icon
                      name={outcome.ok ? "Check" : "CircleAlert"}
                      size={12}
                      className={`mt-0.5 shrink-0 ${outcome.ok ? "text-success" : "text-destructive"}`}
                      aria-hidden
                    />
                    <span className="min-w-0">
                      <span className="block truncate text-foreground">
                        {target?.title?.trim() || "Task"}
                      </span>
                      <span className={outcome.ok ? "text-muted-foreground" : "text-destructive"}>
                        {outcome.ok ? ASK_COPY.sentOne : outcome.error}
                      </span>
                    </span>
                  </li>
                );
              })}
            </ul>
          </div>
        ) : null}

        <div className="flex justify-end gap-2">
          <Button variant="ghost" size="sm" onClick={onClose} disabled={busy}>
            {outcomes || handoff ? ASK_COPY.done : "Cancel"}
          </Button>
          {none || stuck || listFailed || outcomes || handoff ? null : (
            <Button
              size="sm"
              icon={starts ? "Play" : "Send"}
              disabled={!ready || busy}
              onClick={() => void send()}
            >
              {quick
                ? busy
                  ? BLOCK_COPY.starting
                  : waits
                    ? BLOCK_COPY.sendRequest
                    : BLOCK_COPY.start
                : starts
                  ? busy
                    ? BLOCK_COPY.starting
                    : BLOCK_COPY.start
                  : busy
                    ? ASK_COPY.sending
                    : ASK_COPY.send}
            </Button>
          )}
        </div>
      </div>
    </Modal>
  );
}
