"use client";

/**
 * The Starting state of the agent block (FORGE-W5, `metorite_forge.md` §11.6).
 *
 * The session is `created` and no agent has taken it. The block says "Starting
 * on <machine>" with Cancel (the stop of the panel). After 90 seconds with no
 * agent it says "<machine> did not start it", with Try again and Change. A
 * machine that starts when the member opens it says "Not started yet. Open
 * <program> to start it", with the prompt to copy and no clock. A machine that is off gets 24 hours to come back,
 * and Change sends the same words to another machine. A machine whose CLI is
 * missing or signed out gets the same 24 hours, and the block names that step.
 * A start that an agent took shows no button: the server refuses Cancel there,
 * and Release in the Details ends it.
 *
 * FORGE-READY (§21.7): with `away`, the machine cannot take the start any more.
 * The block says why, in the words of the server. One press starts the same
 * words on another ready machine. With no other one, only Cancel shows.
 */

import { type ReactNode, useEffect, useRef, useState } from "react";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";

import { type AwayStart, OFFLINE_LIMIT_MS, STARTING_LIMIT_MS, type StartingView, openNameOf } from "../lib/agentBlock";
import { BLOCK_COPY } from "../lib/agentBlockCopy";
import { AgentBlockFrame } from "./AgentBlockFrame";

interface Props {
  view: StartingView;
  busy: boolean;
  onCancel: () => void;
  /** Cancel, then open the Ask state with the same words. `chooseStart` picks the machine there. */
  onTryAgain: () => void;
  /** Cancel, then open the Ask state with the list of machines. */
  onChange: () => void;
  /** This person may end the start (`may_end` of the server, else `canReleaseRun`). Without it, no button shows, and a start that an agent took does not name Release. */
  canEnd: boolean;
  /** The place has more than one machine to pick from. */
  canChange: boolean;
  /** The status of the session, kept on `data-agent-run-panel`. */
  status?: string;
  /** Task 7309: how to start a request that waits for the member, or null. */
  help?: ReactNode;
  /** The strand line, outside the fold, or null. */
  strand?: ReactNode;
  /** The Details fold, or null. */
  details?: ReactNode;
  /** FORGE-READY: why the last press did nothing, or null. */
  error?: ReactNode;
  /** The machine cannot take the start any more, or null. */
  away?: AwayStart | null;
  /** The press "Start on <machine>" runs. */
  moving?: boolean;
  /** With `away`: the machine can still take this start when it is ready again (`canStillStart`). */
  canReturn?: boolean;
  onStartOn?: (placeId: string) => void;
}

export function AgentStarting({
  view, busy, onCancel, onTryAgain, onChange, canEnd, canChange, status, help = null, strand = null, details = null, error = null,
  away = null, moving = false, canReturn = false, onStartOn,
}: Props) {
  if (away) {
    const { left, other } = away;
    return (
      <AgentBlockFrame
        state="away"
        status={status}
        tone="warn"
        label={BLOCK_COPY.askLabel}
        foot={
          canEnd ? (
            <>
              {other ? (
                <Button size="sm" icon="Play" loading={moving} disabled={busy} data-agent-start-other={other.id} onClick={() => onStartOn?.(other.id)}>
                  {BLOCK_COPY.startOn(other.name)}
                </Button>
              ) : null}
              <Button className="ml-auto" variant="ghost" size="sm" disabled={busy || moving} data-agent-cancel="" onClick={onCancel}>
                {BLOCK_COPY.cancel}
              </Button>
            </>
          ) : null
        }
      >
        <div className="flex min-w-0 items-start gap-2 text-sm" role="status" data-agent-away={left.code}>
          <Icon name="CircleAlert" size={14} className="mt-0.5 shrink-0 text-warning" aria-hidden />
          <div className="min-w-0 space-y-1 break-words">
            <p className="text-foreground">{left.text}</p>
            {left.step ? <p className="text-xs text-muted-foreground">{left.step}</p> : null}
            {canReturn ? (
              <p className="text-xs text-muted-foreground" data-agent-can-return="">
                {BLOCK_COPY.startsIfReady}
              </p>
            ) : null}
          </div>
        </div>
        {error}
        {strand}
        {details}
      </AgentBlockFrame>
    );
  }
  const stalled = view.kind === "stalled";
  const waits = view.kind === "waits" || view.kind === "offline" || view.kind === "step" || view.kind === "taken";
  const change = canChange && canEnd ? (
    <Button variant="secondary" size="sm" disabled={busy} data-agent-change-place="" aria-label={BLOCK_COPY.changeMachine} onClick={onChange}>
      {BLOCK_COPY.change}
    </Button>
  ) : null;
  return (
    <AgentBlockFrame
      state={view.kind}
      status={status}
      tone={stalled ? "warn" : "plain"}
      label={BLOCK_COPY.askLabel}
      foot={
        canEnd && (stalled || (view.kind === "step" && view.late)) ? (
          <>
            <Button size="sm" icon="RotateCw" disabled={busy} data-agent-try-again="" onClick={onTryAgain}>
              {BLOCK_COPY.tryAgain}
            </Button>
            {change}
            {stalled ? (
              <Button className="ml-auto" variant="ghost" size="sm" disabled={busy} onClick={onCancel}>
                {BLOCK_COPY.cancel}
              </Button>
            ) : null}
          </>
        ) : view.kind === "offline" || view.kind === "step" ? change : null
      }
    >
      <div className="flex min-w-0 items-center gap-2 text-sm" data-agent-starting="">
        <Icon
          name={stalled ? "CircleAlert" : waits ? "Hourglass" : "Loader"}
          size={14}
          className={`shrink-0 ${stalled ? "text-warning" : "text-primary"} ${view.kind === "starting" ? "animate-spin" : ""}`}
          aria-hidden
        />
        <span className="min-w-0 flex-1 break-words text-foreground">
          {view.kind === "stalled"
            ? BLOCK_COPY.didNotStart(view.name)
            : view.kind === "waits"
              ? BLOCK_COPY.waitsForOpen(openNameOf(view.name))
              : view.kind === "offline"
                ? BLOCK_COPY.waitsForMachine(view.name)
                : view.kind === "taken"
                  ? `${BLOCK_COPY.taken}${canEnd ? ` ${BLOCK_COPY.endTaken}` : ""}`
                  : view.kind === "step"
                    ? `${BLOCK_COPY.stepLeft(view.name, view.step)} ${BLOCK_COPY.canStartAfter}`
                    : BLOCK_COPY.startingOn(view.name)}
        </span>
        {stalled || !canEnd || view.kind === "taken" ? null : (
          <Button className="shrink-0" variant="ghost" size="sm" disabled={busy} data-agent-cancel="" onClick={onCancel}>
            {BLOCK_COPY.cancel}
          </Button>
        )}
      </div>
      {error}
      {view.kind === "waits" ? help : null}
      {strand}
      {details}
    </AgentBlockFrame>
  );
}

/** How often the card reads the machines again while a start waits for one. */
const WAIT_REREAD_MS = 60_000;

/**
 * The moment from which the 90 seconds count: the making of the run, or the
 * moment when its machine stopped to wait (it came back, or the step is done).
 * While it waits, `reread` reads the machines each minute.
 */
export function useStartFrom(
  runId: string | null,
  made: string | null | undefined,
  waiting: boolean,
  reread: () => void,
): string | null | undefined {
  const [ready, setReady] = useState<{ runId: string; at: string } | null>(null);
  const waited = useRef<string | null>(null);
  useEffect(() => {
    if (runId === null) return undefined;
    if (waiting) {
      waited.current = runId;
      const timer = window.setInterval(() => {
        if (!document.hidden) reread();
      }, WAIT_REREAD_MS);
      return () => window.clearInterval(timer);
    }
    if (waited.current === runId) {
      waited.current = null;
      // After 24 hours the server dropped the start, so no machine takes it now.
      if (Date.now() - Date.parse(made ?? "") >= OFFLINE_LIMIT_MS) return undefined;
      setReady({ runId, at: new Date().toISOString() });
    }
    return undefined;
  }, [runId, made, waiting, reread]);
  return !waiting && ready !== null && ready.runId === runId ? ready.at : made;
}

/** FORGE-READY: read the machines again each minute while `on`, also when no start waits. */
export function useReread(on: boolean, reread: () => void): void {
  useEffect(() => {
    if (!on) return undefined;
    const timer = window.setInterval(() => {
      if (!document.hidden) reread();
    }, WAIT_REREAD_MS);
    return () => window.clearInterval(timer);
  }, [on, reread]);
}

/** A clock that ticks at the two limits of the Starting state, only while `active`. */
export function useStartingClock(active: boolean, from: string | null | undefined): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!active) return;
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setNow(Date.now());
    const made = Date.parse(from ?? "");
    const age = Number.isFinite(made) ? Date.now() - made : 0;
    const timers = [STARTING_LIMIT_MS, OFFLINE_LIMIT_MS]
      .filter((limit) => limit > age)
      .map((limit) => window.setTimeout(() => setNow(Date.now()), limit - age + 50));
    return () => timers.forEach((timer) => window.clearTimeout(timer));
  }, [active, from]);
  return now;
}
