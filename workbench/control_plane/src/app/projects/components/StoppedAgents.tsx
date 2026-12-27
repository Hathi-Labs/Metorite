"use client";

/**
 * The agents of one own machine that stopped before they finished, and the one
 * press that starts them again (FORGE-10b, `metorite_forge.md` §14.2).
 *
 * Two places draw it: the row of the machine in the Machines panel, and the
 * agent block of a task (`runId`), which names its own agent only: the head of
 * the block says that it stopped, so this part is the button. The rules
 * and the words are in `lib/stoppedAgents.ts`.
 *
 * ⚠️ The press sends the ids of the agents on the screen, so nobody starts an
 * agent that they did not see. Each one has its name in the list, and "Show all"
 * opens a long list. One that stopped later shows after the press.
 *
 * Nothing draws while the first read runs, when no agent stopped, and when the
 * route answers 404 (the flag is off) or 403 (the machine takes no start).
 */
import { useCallback, useEffect, useRef, useState } from "react";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import ShowMore from "@/components/ui/ShowMore";
import { failureWords } from "@/lib/failureWords";

import { agentRunsApi } from "../lib/api";
import {
  type StartAgainResult,
  type StoppedRead,
  STOPPED_COPY,
  STOPPED_REREAD_MS,
  afterStoppedRead,
  agentTask,
  pressText,
  shownAgents,
  stoppedTitle,
} from "../lib/stoppedAgents";

export interface StoppedAgentsViewProps {
  read: StoppedRead;
  /** The agent of the open task. Absent: each agent of the machine. */
  runId?: string;
  /** The machine is off, so no agent can start on it now. */
  machineOff?: boolean;
  busy: boolean;
  /** The line of the last press, or null. */
  said: string | null;
  error: string | null;
  onStart: (runIds: string[]) => void;
  onReload: () => void;
}

/** The height of the names before "Show all", in px: about eight lines. */
const NAMES_CAP = 144;

/** The look, with no read of its own, so a test draws each state. */
export function StoppedAgentsView({
  read,
  runId,
  machineOff = false,
  busy,
  said,
  error,
  onStart,
  onReload,
}: StoppedAgentsViewProps) {
  if (read.kind === "loading" || read.kind === "off") return null;
  const agents = read.kind === "ready" ? shownAgents(read.agents, runId) : [];
  const row = runId === undefined;
  // The task card stays quiet on a failed read. Its own block says how the agent does.
  const failed = read.kind === "error" && row;
  if (!failed && agents.length === 0 && said === null && error === null) return null;
  return (
    <div data-stopped-agents={agents.length} className="flex min-w-0 flex-col gap-2 text-xs">
      {said !== null ? (
        <p role="status" data-stopped-said="" className="break-words text-muted-foreground">
          {said}
        </p>
      ) : null}
      {failed ? (
        <div className="flex flex-wrap items-center gap-2 text-muted-foreground" data-stopped-read-failed="">
          <span>{STOPPED_COPY.readFailed}</span>
          <Button variant="ghost" size="sm" onClick={onReload}>
            {STOPPED_COPY.tryAgain}
          </Button>
        </div>
      ) : null}
      {agents.length > 0 ? (
        <div className={`flex min-w-0 flex-col items-start gap-2 ${row ? "rounded-lg border border-warning/50 bg-card p-2" : ""}`}>
          {row ? (
            <>
              <p className="flex min-w-0 items-start gap-1.5 font-medium text-foreground">
                <Icon name="CircleAlert" size={14} className="mt-px shrink-0 text-warning" aria-hidden />
                <span className="min-w-0 break-words">{stoppedTitle(agents.length)}</span>
              </p>
              <div className="w-full min-w-0">
                <ShowMore cap={NAMES_CAP}>
                  <ul className="flex min-w-0 flex-col gap-0.5 text-muted-foreground">
                    {agents.map((a) => (
                      <li key={a.runId} data-stopped-name={a.runId} className="min-w-0 break-words">
                        {agentTask(a)}
                      </li>
                    ))}
                  </ul>
                </ShowMore>
              </div>
            </>
          ) : null}
          <Button
            size="sm"
            icon="RotateCw"
            loading={busy}
            disabled={machineOff}
            data-stopped-start=""
            onClick={() => onStart(agents.map((a) => a.runId))}
          >
            {STOPPED_COPY.again(agents.length)}
          </Button>
          {machineOff ? <p className="text-muted-foreground">{STOPPED_COPY.machineOff}</p> : null}
        </div>
      ) : null}
      {error !== null ? (
        <p role="alert" className="break-words text-destructive">
          {error}
        </p>
      ) : null}
    </div>
  );
}

/** The facts of one screen: the read, and what the last press did. */
interface Facts {
  /** The machine and the task of these facts. Another one starts from nothing. */
  scope: string;
  read: StoppedRead;
  busy: boolean;
  said: string | null;
  error: string | null;
}
const nothing = (scope: string): Facts => ({ scope, read: { kind: "loading" }, busy: false, said: null, error: null });

/**
 * The read and the press. It reads at once and each `STOPPED_REREAD_MS` while the
 * tab shows, until the route answers "off". `connectionId` null reads nothing.
 * `onStarted` ends before the notice changes, so a task card shows no old agent.
 * `onReread` runs with each repeated read while an agent waits, so the host reads
 * again if the machine is on.
 * `actAt` is the newest act of the agent of `runId`. The host reads it each 5
 * seconds. A new act of an agent in the list reads the list again at once, so a
 * session that a person resumed by hand gets its controls back (FORGE-10c).
 */
export function useStoppedAgents({
  connectionId,
  runId,
  actAt,
  onStarted,
  onReread,
}: {
  connectionId: string | null;
  runId?: string;
  actAt?: string | null;
  onStarted?: (result: StartAgainResult) => void | Promise<void>;
  onReread?: () => void;
}) {
  const scope = `${connectionId ?? ""}|${runId ?? ""}`;
  const [held, setHeld] = useState<Facts>(() => nothing(scope));
  const facts = held.scope === scope ? held : nothing(scope);
  const [tick, setTick] = useState(0);
  const scopeRef = useRef(scope);
  const rereadRef = useRef(onReread);
  const actRef = useRef(actAt);
  /** The act that the newest read already knew. */
  const readActRef = useRef(actAt);
  useEffect(() => {
    scopeRef.current = scope;
    actRef.current = actAt;
    rereadRef.current = onReread;
  });
  /** A late answer of another machine or task changes nothing. */
  const change = useCallback(
    (next: (f: Facts) => Partial<Facts>) => {
      if (scopeRef.current !== scope) return;
      setHeld((h) => {
        const base = h.scope === scope ? h : nothing(scope);
        return { ...base, ...next(base) };
      });
    },
    [scope],
  );

  useEffect(() => {
    if (connectionId === null) return undefined;
    let live = true;
    readActRef.current = actRef.current;
    void readStopped(connectionId).then((next) => {
      if (live) change((f) => ({ read: afterStoppedRead(f.read, next) }));
    });
    return () => {
      live = false;
    };
  }, [connectionId, tick, change]);

  const reload = useCallback(() => setTick((n) => n + 1), []);

  const repeats = connectionId !== null && facts.read.kind !== "off" && !facts.busy;
  const waits = facts.read.kind === "ready" && shownAgents(facts.read.agents, runId).length > 0;
  useEffect(() => {
    if (repeats && waits && readActRef.current !== actAt) reload();
  }, [repeats, waits, actAt, reload]);
  useEffect(() => {
    if (!repeats) return undefined;
    const timer = window.setInterval(() => {
      if (document.visibilityState === "hidden") return;
      // The error too: a press whose answer got lost can have worked.
      change(() => ({ said: null, error: null }));
      reload();
      if (waits) rereadRef.current?.();
    }, STOPPED_REREAD_MS);
    return () => window.clearInterval(timer);
  }, [repeats, waits, reload, change]);

  async function start(runIds: string[]) {
    if (connectionId === null || facts.busy) return;
    change(() => ({ busy: true, error: null, said: null }));
    let result: StartAgainResult | null = null;
    let error: string | null = null;
    try {
      result = await agentRunsApi.startAgain(connectionId, runIds);
      if (result.started > 0) await onStarted?.(result);
    } catch (err) {
      error = failureWords(err, STOPPED_COPY.startFailed);
    }
    // Also after a failure: a press whose answer got lost can have worked.
    const next = await readStopped(connectionId);
    const said = result ? pressText(result.started, next.kind === "ready" ? next.agents : null, runId) : null;
    change((f) => ({ busy: false, error, said, read: afterStoppedRead(f.read, next) }));
  }

  return { ...facts, start, reload };
}

async function readStopped(connectionId: string): Promise<StoppedRead> {
  try {
    const agents = await agentRunsApi.stoppedAgents(connectionId);
    return agents === null ? { kind: "off" } : { kind: "ready", agents };
  } catch {
    return { kind: "error" };
  }
}

/** The notice of the row of an own machine. The task card holds the hook itself. */
export function StoppedAgents({
  connectionId,
  machineOff,
  onReread,
}: {
  connectionId: string;
  machineOff?: boolean;
  onReread?: () => void;
}) {
  const stopped = useStoppedAgents({ connectionId, onReread });
  return (
    <StoppedAgentsView
      read={stopped.read}
      machineOff={machineOff}
      busy={stopped.busy}
      said={stopped.said}
      error={stopped.error}
      onStart={(ids) => void stopped.start(ids)}
      onReload={stopped.reload}
    />
  );
}

export default StoppedAgents;
