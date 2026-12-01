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
  BOX_CONNECTED_ROTATE_NOTE,
  BOX_CONNECTED_TEXT,
  BOX_STOPPED_TEXT,
  BOX_TIMEOUT_TEXT,
  BOX_WAITING_TEXT,
  watchBoxSeen,
  type BoxSeenState,
} from "../lib/boxSeen";

/**
 * The state of the poll. It stops when the panel unmounts or the box connects.
 * The state carries the id it belongs to, so a panel that gets another
 * connection starts at "waiting" and never shows the last answer.
 */
export function useBoxSeen(connectionId: string, rotate: boolean): BoxSeenState {
  const [seen, setSeen] = useState<{ id: string; state: BoxSeenState } | null>(null);
  useEffect(
    () => watchBoxSeen({ connectionId, rotate, onState: (state) => setSeen({ id: connectionId, state }) }),
    [connectionId, rotate],
  );
  return seen && seen.id === connectionId ? seen.state : "waiting";
}

/** One `role="status"` region, so a screen reader hears the change (M9). */
export function BoxSeenStatus({ state, rotate = false }: { state: BoxSeenState; rotate?: boolean }) {
  const connected = state === "connected";
  const accent = connected ? statusAccent({ color: "green" }) : null;
  const text =
    state === "connected"
      ? BOX_CONNECTED_TEXT
      : state === "timeout"
        ? BOX_TIMEOUT_TEXT
        : state === "stopped"
          ? BOX_STOPPED_TEXT
          : BOX_WAITING_TEXT;
  const icon = connected ? "CircleCheck" : state === "waiting" ? "Loader2" : "Info";
  return (
    <div
      data-testid="box-seen"
      data-state={state}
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
        {connected ? (
          <span data-testid="box-seen-note" className="text-xs">
            {BOX_CONNECTED_NOTE}
            {rotate ? ` ${BOX_CONNECTED_ROTATE_NOTE}` : ""}
          </span>
        ) : null}
      </div>
    </div>
  );
}
