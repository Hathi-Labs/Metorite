"use client";

/**
 * The Starting state of the agent block (FORGE-W5, `metorite_forge.md` §11.6).
 *
 * The session is `created` and no agent has taken it. The block says "Starting
 * on <machine>" with Cancel (the stop of the panel). After 90 seconds with no
 * agent it says "<machine> did not start it", with Try again and Change. A
 * machine that starts when the member opens it says "Not started yet. Open
 * <program> to start it", with the prompt to copy and no clock. A machine that is off gets 24 hours to come back,
 * and Change sends the same words to another machine.
 */

import { type ReactNode, useEffect, useState } from "react";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";

import { OFFLINE_LIMIT_MS, STARTING_LIMIT_MS, type StartingView, openNameOf } from "../lib/agentBlock";
import { BLOCK_COPY } from "../lib/agentBlockCopy";
import { AgentBlockFrame } from "./AgentBlockFrame";

interface Props {
  view: StartingView;
  busy: boolean;
  onCancel: () => void;
  /** Cancel, then ask again on the same machine. */
  onTryAgain: () => void;
  /** Cancel, then open the Ask state with the list of machines. */
  onChange: () => void;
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
}

export function AgentStarting({ view, busy, onCancel, onTryAgain, onChange, canChange, status, help = null, strand = null, details = null }: Props) {
  const stalled = view.kind === "stalled";
  const change = canChange ? (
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
        stalled ? (
          <>
            <Button size="sm" icon="RotateCw" disabled={busy} data-agent-try-again="" onClick={onTryAgain}>
              {BLOCK_COPY.tryAgain}
            </Button>
            {change}
            <Button className="ml-auto" variant="ghost" size="sm" disabled={busy} onClick={onCancel}>
              {BLOCK_COPY.cancel}
            </Button>
          </>
        ) : view.kind === "offline" ? change : null
      }
    >
      <div className="flex min-w-0 items-center gap-2 text-sm" data-agent-starting="">
        <Icon
          name={stalled ? "CircleAlert" : view.kind === "waits" || view.kind === "offline" ? "Hourglass" : "Loader"}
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
                : BLOCK_COPY.startingOn(view.name)}
        </span>
        {stalled ? null : (
          <Button className="shrink-0" variant="ghost" size="sm" disabled={busy} data-agent-cancel="" onClick={onCancel}>
            {BLOCK_COPY.cancel}
          </Button>
        )}
      </div>
      {view.kind === "waits" ? help : null}
      {strand}
      {details}
    </AgentBlockFrame>
  );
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
