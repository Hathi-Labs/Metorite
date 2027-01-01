"use client";

/**
 * The controls of the pause (WS-59 NDG-6, `proactive_reach.md` §19.4).
 *
 * - `usePauseMenu`: the one menu, as items of `ContextMenu`. The chat header,
 *   the chat's "…" control and the Chat row of the sidebar all open it.
 * - `PausedRow`: "Paused until 15:30 · Resume", a slim row under the chat
 *   header, as `ContinuedMark` is. So it never takes the room of the title.
 *
 * The rules and the requests are in `pauseRules.ts`.
 */

import { useEffect, useState } from "react";
import { createPortal } from "react-dom";

import { ContextMenu, type CtxItem } from "@/components/ContextMenu";
import Icon, { themedIcon } from "@/components/Icon";
import Button from "@/components/ui/Button";
import { useToast } from "@/components/ui/Toast";
import { useCachedResource } from "@/lib/useCachedResource";

import {
  PAUSE_FAILED,
  PAUSE_HEADING,
  PAUSE_LENGTHS,
  PAUSE_PATH,
  RESUME_LABEL,
  fetchPause,
  nextChange,
  runningUntil,
  savePause,
  untilWords,
  type PauseLength,
} from "./pauseRules";

export interface PauseMenuAt {
  x: number;
  y: number;
  keyboard: boolean;
  /** Gets the focus back when the menu closes. */
  trigger: HTMLElement | null;
}

export interface PauseMenu {
  /** False until the server says that the org has the pause. */
  available: boolean;
  /** "15:30" or "09:00 tomorrow" while a pause runs, else null. */
  until: string | null;
  resume: () => void;
  open: (at: PauseMenuAt) => void;
  /** Draw it once, beside the trigger. */
  menu: React.ReactNode;
}

export function usePauseMenu(enabled = true): PauseMenu {
  const { data } = useCachedResource(enabled ? PAUSE_PATH : null, fetchPause);
  const toast = useToast();
  const [at, setAt] = useState<PauseMenuAt | null>(null);
  const [now, setNow] = useState(() => Date.now());
  const end = data?.paused_until ?? null;

  // A new pause reads the clock. With no pause no timer runs, so `now` can be
  // from the day that the page opened.
  useEffect(() => {
    const read = setTimeout(() => setNow(Date.now()), 0);
    return () => clearTimeout(read);
  }, [end]);

  // The words follow the clock with no reload: "tomorrow" goes at midnight, and
  // the row goes at the end. A sleeping tab runs its timer late, so the return
  // of the page reads the clock too.
  useEffect(() => {
    if (!end || Date.parse(end) <= now) return;
    const tick = () => setNow(Date.now());
    const timer = setTimeout(tick, nextChange(end, Date.now()) + 50);
    const seen = () => {
      if (document.visibilityState === "visible") tick();
    };
    document.addEventListener("visibilitychange", seen);
    window.addEventListener("focus", seen);
    return () => {
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", seen);
      window.removeEventListener("focus", seen);
    };
  }, [end, now]);

  const save = (length: PauseLength | null) => {
    void savePause(length).then((ok) => {
      if (!ok) toast.show({ key: "nudge-pause", variant: "error", title: PAUSE_FAILED });
    });
  };
  const running = runningUntil(data, now);
  const items: CtxItem[] = [
    { kind: "label", label: PAUSE_HEADING },
    ...PAUSE_LENGTHS.map((l): CtxItem => ({
      kind: "item", label: l.label, icon: themedIcon("BellOff"), onSelect: () => save(l.length),
    })),
    ...(running
      ? [{ kind: "sep" } as CtxItem,
         { kind: "item", label: RESUME_LABEL, icon: themedIcon("Bell"), onSelect: () => save(null) } as CtxItem]
      : []),
  ];
  const close = () => {
    const back = at?.trigger;
    setAt(null);
    back?.focus();
  };
  return {
    available: data?.available === true,
    until: running ? untilWords(running, now) : null,
    resume: () => save(null),
    open: setAt,
    // On the page itself: the sidebar and the chat panel clip what they hold.
    menu: at ? createPortal(
      <ContextMenu x={at.x} y={at.y} autoFocus={at.keyboard} items={items} onClose={close} />,
      document.body,
    ) : null,
  };
}

/** Where a menu opens for a press on `el`: under it. */
export function under(el: HTMLElement, keyboard: boolean): PauseMenuAt {
  const r = el.getBoundingClientRect();
  return { x: r.left, y: r.bottom + 4, keyboard, trigger: el };
}

export function PausedRow({
  until,
  onResume,
  phone = false,
}: {
  until: string | null;
  onResume: () => void;
  phone?: boolean;
}) {
  if (!until) return null;
  return (
    <p
      role="status"
      data-nudges-paused=""
      className="flex min-w-0 shrink-0 items-center gap-1 px-3 py-1 text-xs text-muted-foreground"
    >
      <Icon name="BellOff" size={12} className="shrink-0" />
      <span className="min-w-0 truncate">Paused until {until}</span>
      <span aria-hidden>·</span>
      <Button
        variant="text"
        size="none"
        layout="inline-flex shrink-0 items-center"
        aria-label={RESUME_LABEL}
        onClick={onResume}
        className={`text-xs text-primary underline-offset-2 hover:underline ${phone ? "min-h-11 px-2" : ""}`}
      >
        Resume
      </Button>
    </p>
  );
}
