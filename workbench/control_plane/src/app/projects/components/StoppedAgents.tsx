"use client";

/**
 * The agents of one own machine that stopped before they finished, and the one
 * press that starts them again (FORGE-10b, `metorite_forge.md` §14.2).
 *
 * Two places draw it: the row of the machine in the Machines panel, and the
 * agent block of a task (`runId`), which names its own agent only. The rules
 * and the words are in `lib/stoppedAgents.ts`.
 *
 * ⚠️ The press sends the ids of the agents on the screen, so nobody starts an
 * agent that they did not see. One that stopped later shows after the press.
 *
 * Nothing draws while the first read runs, when no agent stopped, and when the
 * route answers 404 (the flag is off) or 403 (the machine takes no start).
 */
import { useCallback, useEffect, useState } from "react";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import { failureWords } from "@/lib/failureWords";

import { agentRunsApi } from "../lib/api";
import {
  type StartAgainResult,
  type StoppedRead,
  STOPPED_COPY,
  STOPPED_NAMED,
  agentTask,
  shownAgents,
  startedText,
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
  const named = runId === undefined ? agents.slice(0, STOPPED_NAMED) : [];
  const more = agents.length - named.length;
  // The task card stays quiet on a failed read. Its own block says how the agent does.
  const failed = read.kind === "error" && runId === undefined;
  if (!failed && agents.length === 0 && said === null) return null;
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
        <div className="flex min-w-0 flex-col items-start gap-2 rounded-lg border border-warning/50 bg-card p-2">
          <p className="flex min-w-0 items-start gap-1.5 font-medium text-foreground">
            <Icon name="CircleAlert" size={14} className="mt-px shrink-0 text-warning" aria-hidden />
            <span className="min-w-0 break-words">
              {runId === undefined ? stoppedTitle(agents.length) : STOPPED_COPY.one}
            </span>
          </p>
          {named.length > 0 ? (
            <ul className="flex w-full min-w-0 flex-col gap-0.5 text-muted-foreground">
              {named.map((a) => (
                <li key={a.runId} className="min-w-0 break-words">
                  {agentTask(a)}
                </li>
              ))}
              {more > 0 ? <li>{`and ${more} more`}</li> : null}
            </ul>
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

export function StoppedAgents({
  connectionId,
  runId,
  machineOff,
  onStarted,
}: {
  connectionId: string;
  runId?: string;
  machineOff?: boolean;
  onStarted?: (result: StartAgainResult) => void;
}) {
  const [read, setRead] = useState<StoppedRead>({ kind: "loading" });
  const [tick, setTick] = useState(0);
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    agentRunsApi
      .stoppedAgents(connectionId)
      .then((agents) => {
        if (live) setRead(agents === null ? { kind: "off" } : { kind: "ready", agents });
      })
      .catch(() => {
        if (live) setRead({ kind: "error" });
      });
    return () => {
      live = false;
    };
  }, [connectionId, tick]);

  const reload = useCallback(() => setTick((n) => n + 1), []);

  async function start(runIds: string[]) {
    if (busy) return;
    setBusy(true);
    setError(null);
    setSaid(null);
    try {
      const result = await agentRunsApi.startAgain(connectionId, runIds);
      setSaid(startedText(result));
      // The started ones leave at once. The new read brings the ones that are left.
      setRead((held) =>
        held.kind === "ready"
          ? { kind: "ready", agents: held.agents.filter((a) => !runIds.includes(a.runId)) }
          : held,
      );
      onStarted?.(result);
    } catch (err) {
      setError(failureWords(err, STOPPED_COPY.startFailed));
    } finally {
      setBusy(false);
      // Also after a failure: a press whose answer got lost can have worked.
      reload();
    }
  }

  return (
    <StoppedAgentsView
      read={read}
      runId={runId}
      machineOff={machineOff}
      busy={busy}
      said={said}
      error={error}
      onStart={(ids) => void start(ids)}
      onReload={reload}
    />
  );
}

export default StoppedAgents;
