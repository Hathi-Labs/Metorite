"use client";

/**
 * A machine that went down with work on it (MCAP-6b, task 7142,
 * `agent_coordination.md` §3.12.19): the line above the map, the words on its
 * node, and the button that sets a machine aside. The rules and the words are
 * in `lib/machineStates.ts`. No act runs alone: each one is a press.
 */
import { useState } from "react";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";

import { type MachineState, SEE, SET_ASIDE, USE_AGAIN, downLine, downWord, machineDownWords, machineStateName, setMachineInUse } from "../lib/machineStates";

/** The one line above the map. It draws nothing when no machine is down. */
export function MachineDownLine({
  down,
  nowMs,
  phone = false,
  onSee,
}: {
  down: readonly MachineState[];
  nowMs: number;
  /** The row of buttons above it has no border on the phone, so the line keeps a gap. */
  phone?: boolean;
  onSee?: () => void;
}) {
  const line = downLine(down, nowMs);
  return (
    // The live region stays in the page, so a screen reader says a new outage.
    <div role="status" data-machine-down-line={line ? down.length : undefined} className="shrink-0">
      {line ? (
        <div className={`flex items-center gap-2 border-b border-border bg-destructive/10 px-3 py-1.5 text-sm text-foreground ${phone ? "mt-2" : ""}`}>
          <Icon name="ServerOff" size={15} className="shrink-0 text-destructive" aria-hidden />
          <span className="min-w-0 [overflow-wrap:anywhere]">{line}</span>
          {onSee ? (
            <Button variant="secondary" size="sm" className="ml-auto shrink-0" onClick={onSee}>
              {SEE}
            </Button>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

/** The words on a node, a row or a card. Spans only, because a node and a row are buttons. *large*: a node under 60 % zoom, which has room for one word. */
export function MachineDownWords({ down, nowMs, large = false }: { down: MachineState; nowMs: number; large?: boolean }) {
  const text = machineDownWords(down, nowMs);
  return (
    <span
      data-machine-down={down.source}
      title={text}
      className={`flex min-w-0 items-start gap-1 text-destructive ${large ? "text-lg font-semibold leading-tight" : "text-xs leading-4"}`}
    >
      <Icon name="ServerOff" size={large ? 18 : 13} className="mt-px shrink-0" aria-hidden />
      <span className="min-w-0 text-left">{large ? downWord(down) : text}</span>
    </span>
  );
}

/** "Mark as not in use", or "Use again" for a machine that a person set aside. */
export function MachineUseButton({ machine, onChanged }: { machine: MachineState; onChanged: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const back = machine.state === "not_in_use";
  const press = async () => {
    setBusy(true);
    setError(null);
    const failed = await setMachineInUse(machine, back);
    setBusy(false);
    setError(failed);
    if (failed === null) onChanged();
  };
  const word = back ? USE_AGAIN : SET_ASIDE;
  return (
    <span className="flex flex-col items-start gap-1">
      <Button variant="secondary" size="sm" disabled={busy} aria-label={`${word}: ${machineStateName(machine)}`} data-machine-use={back ? "again" : "aside"} onClick={() => void press()}>
        {word}
      </Button>
      {error ? (
        <span role="alert" className="text-xs text-destructive">
          {error}
        </span>
      ) : null}
    </span>
  );
}
