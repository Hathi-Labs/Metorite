"use client";

/**
 * The agent of a task whose machine is silent while a saved answer waits, and
 * the one press that starts a new one with that answer (FORGE-4c-2,
 * `metorite_forge.md` §14.2, K12). The rules and the words are in
 * `lib/stoppedAgents.ts`, and the read is the one of `StoppedAgents.tsx`.
 *
 * ⚠️ One press, with the machine above it, and no second dialog. So the text
 * above the button says what the press gives up. Silence proves nothing: the
 * old agent can still work, and the text says so.
 *
 * FORGE-READY (§21.6): in the ready mode the list holds the ready machines
 * only. So the silent machine is no choice until it answers again.
 */
import { useEffect, useState } from "react";

import { Command } from "@/app/integrations/components/RunAgentsHere";
import { type StepLeft, WATCH_ON_COMMAND, allowCommand } from "@/app/integrations/lib/runAgents";
import Button from "@/components/ui/Button";
import { failureWords } from "@/lib/failureWords";

import { type BlockPlace, type ReadyPlaces, pickKey } from "../lib/agentBlock";
import { type NotReadyPlace, leftText } from "../lib/agentPlaces";
import { ProjectsApiError, agentRunsApi } from "../lib/api";
import { notReadyOf } from "../lib/askAgent";
import {
  SILENT_COPY,
  type SilentAgent,
  silentMachine,
  silentOf,
  silentTarget,
  silentTargets,
  targetStepLeft,
} from "../lib/stoppedAgents";
import { PlaceLine, PlaceList } from "./AgentPlacePick";
import { NoneReady, NotReadyFold } from "./NotReadyPlaces";
import { useAgentNotice } from "./StoppedAgents";

export interface SilentAgentViewProps {
  /** The name of the silent machine, or null. */
  machine: string | null;
  targets: readonly BlockPlace[];
  /** The machine of the new agent, or null when none can take it. */
  target: BlockPlace | null;
  /** What is missing on that machine, or null. */
  left: StepLeft | null;
  /** The project of the task, for the command that gives the machine a folder. */
  projectId: string;
  /** FORGE-READY: the known machines that take no start now. */
  notReady?: readonly NotReadyPlace[];
  picking: boolean;
  busy: boolean;
  onPicking: (on: boolean) => void;
  onPick: (placeId: string) => void;
  onStart: (placeId: string) => void;
}

/** The look, with no read and no state of its own, so a test draws each state. */
export function SilentAgentView({
  machine, targets, target, left, projectId, notReady = [], picking, busy, onPicking, onPick, onStart,
}: SilentAgentViewProps) {
  return (
    <div data-silent-agent="" className="flex min-w-0 flex-col gap-2 text-xs text-muted-foreground">
      <p className="break-words">{SILENT_COPY.risk(machine)}</p>
      {target ? (
        <>
          <div className="flex min-w-0 flex-wrap items-center gap-2">
            <PlaceLine
              // The line below says what is left, so the row says nothing of it.
              place={left ? { ...target, startsText: "" } : target}
              places={targets}
              picking={picking}
              disabled={busy}
              onToggle={() => onPicking(!picking)}
            />
          </div>
          {target.starts === "now" ? null : <p className="break-words">{SILENT_COPY.waits(target.name)}</p>}
          {left ? <p className="break-words text-warning" data-silent-left={left}>{SILENT_COPY.left(target.name, left)} {left === "folder" ? SILENT_COPY.folderFirst : SILENT_COPY.afterStep}</p> : null}
          {left === "folder" ? (
            <>
              <Command options text={allowCommand(projectId)} label="Copy the folder command" />
              <p className="break-words">{SILENT_COPY.folderNote}{targets.length > 1 ? ` ${SILENT_COPY.orOther}` : null}</p>
              <p className="break-words">{SILENT_COPY.folderThere}</p>
              <Command text={WATCH_ON_COMMAND} label="Copy the command that allows new agents" />
            </>
          ) : null}
          {picking && targets.length > 1 ? (
            <PlaceList places={targets} placeId={pickKey(target)} onPick={onPick} />
          ) : null}
          {picking || targets.length === 1 ? <NotReadyFold places={notReady} /> : null}
          <Button
            size="sm"
            icon="RotateCw"
            className="self-start"
            loading={busy}
            // The server takes the press for a step of the CLI, and the agent waits. With no folder, it refuses.
            disabled={left === "folder"}
            data-silent-start={target.id}
            onClick={() => onStart(target.id)}
          >
            {SILENT_COPY.again}
          </Button>
          <p className="break-words">{SILENT_COPY.once}</p>
        </>
      ) : notReady.length > 0 ? (
        <NoneReady places={notReady} />
      ) : (
        <p className="break-words" data-silent-no-machine="">{SILENT_COPY.noMachine}</p>
      )}
    </div>
  );
}

/** The reason of a press that failed. The server names a program that a member never sees. */
export function silentFailure(err: unknown): string {
  const left = notReadyOf(err);
  if (left) return leftText(left);
  const code = err instanceof ProjectsApiError ? (err.detail as { error?: unknown } | undefined)?.error : undefined;
  return code === "no_foreman" ? SILENT_COPY.cannotStart : failureWords(err, SILENT_COPY.startFailed);
}

/**
 * The silent agent of `runId`, and the press. `runId` null reads nothing.
 * `silent` is null while no machine is silent, and then nothing draws.
 */
export function useSilentAgent({
  runId,
  projectId,
  places,
  ready = null,
  actAt,
  onStarted,
  onReread,
}: {
  runId: string | null;
  /** FORGE-READY: the machines of the ready mode, or null while it is off. */
  ready?: ReadyPlaces | null;
  /** The project of the task. A machine needs a folder for it. */
  projectId: string;
  places: readonly BlockPlace[] | null;
  actAt?: string | null;
  /** The new session. It ends before the notice changes. */
  onStarted: (newRunId: string) => void | Promise<void>;
  onReread?: () => void;
}) {
  const notice = useAgentNotice<SilentAgent>({
    source: runId === null ? null : "silent",
    load: agentRunsApi.silentAgents,
    runId: runId ?? "",
    actAt,
    onReread,
  });
  /** What the person picked, for this run only. */
  const [choice, setChoice] = useState<{ runId: string | null; place: string | null; picking: boolean }>({
    runId: null, place: null, picking: false,
  });
  const mine = choice.runId === runId ? choice : { runId, place: null, picking: false };

  const silent = silentOf(notice.read, runId);
  const targets = !silent ? [] : ready ? ready.places : silentTargets(places, silent.seatId, projectId);
  const target = silent ? silentTarget(targets, silent.seatId, projectId, mine.place) : null;

  // The places are older than this news: the silent machine can still read
  // "Starts right away" there. So the host reads them again, once for each agent.
  const silentRun = silent?.runId;
  useEffect(() => {
    if (silentRun) onReread?.();
  }, [silentRun, onReread]);

  async function start(placeId: string) {
    if (runId === null) return;
    await notice.press(
      async () => {
        let next: string | null;
        try {
          next = await agentRunsApi.restartSilent(runId, placeId);
        } catch (err) {
          // The machines changed since the read, so the card reads them again.
          if (notReadyOf(err)) onReread?.();
          throw err;
        }
        if (next) await onStarted(next);
      },
      { failed: silentFailure, said: () => null },
    );
  }

  const view: SilentAgentViewProps = {
    machine: silent ? silentMachine(silent, places) : null,
    targets,
    target,
    left: targetStepLeft(target, projectId),
    projectId,
    notReady: ready?.notReady,
    picking: mine.picking,
    busy: notice.busy,
    onPicking: (picking) => setChoice({ ...mine, picking }),
    onPick: (place) => setChoice({ runId, place, picking: false }),
    onStart: (place) => void start(place),
  };
  return { silent, checking: notice.read.kind === "loading", view, error: notice.error, reload: notice.reload };
}
