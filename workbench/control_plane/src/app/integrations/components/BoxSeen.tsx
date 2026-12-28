"use client";

/**
 * The status line of the Connect a box panel (BOX-ON-1, task 4779): "Waiting for
 * the box...", then "Connected, seen just now". The decisions and the one timer
 * are in `../lib/boxSeen.ts`. This file holds no timer.
 *
 * ⚠️ It gets the `connection_id` and never the token. The token stays in the
 * state of `BoxTokenPanel`.
 */

import { useEffect, useState } from "react";

import Icon from "@/components/Icon";
import { statusAccent } from "@/lib/statusAccent";

import {
  BOX_CONNECTED_NOTE,
  BOX_CONNECTED_TEXT,
  BOX_KEEP_NOTE,
  BOX_KEEP_TEXT,
  BOX_NOW_NOTE,
  BOX_STOPPED_TEXT,
  BOX_TIMEOUT_TEXT,
  BOX_WAITING_TEXT,
  watchBoxSeen,
  type BoxSeenState,
} from "../lib/boxSeen";
import type { AgentConnection } from "../lib/agents";

/**
 * The state of the poll. It stops when the panel unmounts or the box connects.
 * The state carries the id it belongs to, so a panel that gets another
 * connection starts at "waiting" and never shows the last answer. `isSeen` and
 * `onRow` keep one identity, so they never start the poll again.
 */
export function useBoxSeen(
  connectionId: string,
  rotate: boolean,
  isSeen?: (row: AgentConnection) => boolean,
  onRow?: (row: AgentConnection | null) => void,
): BoxSeenState {
  const [seen, setSeen] = useState<{ id: string; state: BoxSeenState } | null>(null);
  useEffect(
    () => watchBoxSeen({ connectionId, rotate, onState: (state) => setSeen({ id: connectionId, state }), isSeen, onRow }),
    [connectionId, rotate, isSeen, onRow],
  );
  return seen && seen.id === connectionId ? seen.state : "waiting";
}

/**
 * One `role="status"` region, so a screen reader hears the change (M9).
 *
 * Three cases of "connected". A new box and Rotate now (`now`) say "Connected":
 * no old token lives. A plain Rotate keeps the old token for 24 hours, and that
 * token moves the stamp too, so it says only "The box called the server", in the
 * quiet style and not the green one.
 */
export function BoxSeenStatus({
  state,
  rotate = false,
  now = false,
  words,
}: {
  state: BoxSeenState;
  rotate?: boolean;
  /** Rotate now: the old token is dead. */
  now?: boolean;
  /** FORGE-8d-1: the words of another dialog. `note` shows with "connected". Absent: the words of a box. */
  words?: Record<BoxSeenState | "note", string>;
}) {
  const connected = state === "connected";
  const keep = connected && rotate && !now;
  const accent = connected && !keep ? statusAccent({ color: "green" }) : null;
  const text = words
    ? words[state]
    : state === "connected"
      ? keep
        ? BOX_KEEP_TEXT
        : BOX_CONNECTED_TEXT
      : state === "timeout"
        ? BOX_TIMEOUT_TEXT
        : state === "stopped"
          ? BOX_STOPPED_TEXT
          : BOX_WAITING_TEXT;
  const note = !connected ? null : words ? words.note : keep ? BOX_KEEP_NOTE : rotate ? BOX_NOW_NOTE : BOX_CONNECTED_NOTE;
  const icon = connected && !keep ? "CircleCheck" : state === "waiting" ? "Loader2" : "Info";
  return (
    <div
      data-testid="box-seen"
      data-state={state}
      data-kind={!rotate ? "new" : now ? "rotate-now" : "rotate-keep"}
      role="status"
      aria-live="polite"
      className={`flex min-h-12 items-start gap-2 rounded-md px-3 py-2 text-sm ${
        accent ? accent.chip : "border border-border bg-muted text-foreground"
      }`}
    >
      <Icon
        name={icon}
        size={16}
        className={`mt-0.5 shrink-0 ${state === "waiting" ? "motion-safe:animate-spin text-muted-foreground" : ""}`}
        aria-hidden
      />
      <div className="flex min-w-0 flex-col gap-0.5">
        <span data-testid="box-seen-text" className="font-medium">
          {text}
        </span>
        {note ? (
          <span data-testid="box-seen-note" className="text-xs">
            {note}
          </span>
        ) : null}
      </div>
    </div>
  );
}
