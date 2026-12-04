"use client";

/**
 * The Get started card at the top of My Day (`onboarding.md` §6, OB-1b),
 * behind `NEXT_PUBLIC_GET_STARTED_CARD`. The rules live in
 * `getStartedModel.ts`. This file reads, draws and writes.
 *
 * It reads `GET /api/shell/setup` (the steps, with the member's audience
 * applied by the server) and the `setup` key of the prefs. It draws nothing
 * until BOTH reads answer, and nothing when a read fails, so a fault never
 * shows a card that the member hid.
 *
 * Each way out (Hide this list, Skip, "You're set up") changes the screen at
 * once. The save follows, with `saveFeedPref`. A failed save keeps the screen
 * as it is and throws nothing, so the card never comes back by a fault.
 */
import { useCallback, useEffect, useRef, useState } from "react";

import { ContextMenu, type CtxItem } from "@/components/ContextMenu";
import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import { useToast } from "@/components/ui/Toast";

import { loadFeedPrefs, saveFeedPref } from "./feed";
import {
  EMPTY_PREF,
  HIDE_TOAST,
  SETUP_KEY,
  STEP_COPY,
  cardView,
  countLabel,
  createSaveQueue,
  hide,
  markDoneSeen,
  parsePref,
  parseSteps,
  skip,
  type SetupPref,
  type SetupStep,
} from "./getStartedModel";

const STEPS_URL = "/api/shell/setup";

async function loadSteps(): Promise<SetupStep[] | null> {
  try {
    const res = await fetch(STEPS_URL, { cache: "no-store" });
    if (!res.ok) return null;
    return parseSteps(await res.json());
  } catch {
    return null;
  }
}

/** A "…" button and its menu. The shared `ContextMenu`, as `ToolbarMore` uses it. */
function MenuButton({ label, items }: { label: string; items: CtxItem[] }) {
  const [menu, setMenu] = useState<{ x: number; y: number; keyboard: boolean; button: HTMLElement } | null>(null);
  return (
    <span className="flex shrink-0">
      <Button
        variant="ghost"
        size="icon-sm"
        icon="MoreHorizontal"
        aria-label={label}
        aria-haspopup="menu"
        aria-expanded={menu !== null}
        onClick={(event) => {
          const button = event.currentTarget;
          const rect = button.getBoundingClientRect();
          setMenu({ x: Math.max(4, rect.left - 120), y: rect.bottom + 2, keyboard: event.detail === 0, button });
        }}
      />
      {menu ? (
        <ContextMenu
          x={menu.x}
          y={menu.y}
          items={items}
          autoFocus={menu.keyboard}
          onClose={() => {
            setMenu(null);
            if (menu.keyboard) menu.button.focus();
          }}
        />
      ) : null}
    </span>
  );
}

function OpenRow({ step, onSkip }: { step: SetupStep; onSkip: (id: string) => void }) {
  const copy = STEP_COPY[step.id];
  return (
    <li className="flex min-w-0 items-start gap-3 py-2.5" data-testid={`get-started-step-${step.id}`}>
      <Icon name={copy.icon} size={16} className="mt-0.5 shrink-0 text-muted-foreground" />
      <div className="min-w-0 flex-1">
        <div className="text-sm font-medium text-foreground">{copy.title}</div>
        <p className="text-xs text-muted-foreground">{copy.why}</p>
      </div>
      <Button size="sm" variant="secondary" href={copy.href} data-testid={`get-started-act-${step.id}`}>
        {copy.act}
      </Button>
      <MenuButton
        label={`More for ${copy.title}`}
        items={[{ kind: "item", label: "Skip", onSelect: () => onSkip(step.id) }]}
      />
    </li>
  );
}

function DoneRow({ step }: { step: SetupStep }) {
  const copy = STEP_COPY[step.id];
  return (
    <li
      className="flex min-w-0 items-center gap-3 py-1.5 text-muted-foreground"
      data-testid={`get-started-done-${step.id}`}
    >
      <Icon name="Check" size={16} className="shrink-0" aria-label="Done" role="img" />
      <span className="min-w-0 text-sm">{copy.title}</span>
    </li>
  );
}

export default function GetStartedCard({ className = "" }: { className?: string }) {
  const toast = useToast();
  const [steps, setSteps] = useState<SetupStep[] | null>(null);
  const [pref, setPref] = useState<SetupPref | null>(null);
  const prefRef = useRef<SetupPref | null>(null);
  const [setUp, setSetUp] = useState(false);
  const [moreOpen, setMoreOpen] = useState(false);

  useEffect(() => {
    let live = true;
    void loadFeedPrefs().then((prefs) => {
      if (!live || prefs === null) return;
      const next = parsePref(prefs[SETUP_KEY]);
      prefRef.current = next;
      setPref(next);
    });
    const readSteps = () =>
      void loadSteps().then((next) => {
        if (live && next !== null) setSteps(next);
      });
    readSteps();
    // A step ticks when its real row exists, so read again when the member returns.
    window.addEventListener("focus", readSteps);
    return () => {
      live = false;
      window.removeEventListener("focus", readSteps);
    };
  }, []);

  // One queue for all saves of the key, so an older save never lands last.
  const queue = useRef(createSaveQueue((value) => saveFeedPref(SETUP_KEY, value)));
  const setUpWritten = useRef(false);

  /** The screen first, then the save. A failed save changes nothing on screen. */
  const commit = useCallback((next: SetupPref) => {
    prefRef.current = next;
    setPref(next);
    void queue.current.push(next);
  }, []);

  const view = steps !== null && pref !== null ? cardView(steps, pref) : null;
  const sayingSetUp = view?.mode === "set_up";
  useEffect(() => {
    // The ref stops a second write when React runs this effect twice (StrictMode).
    // A failed save may show the line again after a reload, because the server
    // never learned it. That is fine, so no retry is built.
    if (!sayingSetUp || !prefRef.current || setUpWritten.current) return;
    setUpWritten.current = true;
    // "You're set up" shows once: the pref is written as it shows, and the
    // latch keeps the line on screen until the member closes it.
    setSetUp(true);
    commit(markDoneSeen(prefRef.current, new Date()));
  }, [sayingSetUp, commit]);

  if (setUp) {
    return (
      <div
        role="status"
        data-testid="get-started-set-up"
        className={`flex min-w-0 items-center gap-2 rounded-xl border border-border bg-card px-4 py-2.5 ${className}`}
      >
        <Icon name="Check" size={16} className="shrink-0 text-muted-foreground" />
        <p className="min-w-0 flex-1 text-sm text-foreground">You&apos;re set up</p>
        <Button size="icon-sm" variant="ghost" icon="X" aria-label="Close" onClick={() => setSetUp(false)} />
      </div>
    );
  }
  if (!view || view.mode !== "steps" || !pref) return null;

  const hideList = () => {
    commit(hide(prefRef.current ?? EMPTY_PREF, new Date()));
    toast.show({ key: "get-started-hidden", title: HIDE_TOAST });
  };
  const skipStep = (id: string) => commit(skip(prefRef.current ?? EMPTY_PREF, id, new Date()));

  return (
    <section
      aria-label="Get started"
      data-testid="get-started"
      className={`min-w-0 rounded-xl border border-border bg-card px-4 py-3 ${className}`}
    >
      <header className="flex min-w-0 items-center gap-2">
        <h2 className="text-sm font-semibold text-foreground">Get started</h2>
        <span className="text-xs text-muted-foreground" data-testid="get-started-count">
          {countLabel(view)}
        </span>
        <span className="flex-1" />
        <MenuButton
          label="More for Get started"
          items={[{ kind: "item", label: "Hide this list", onSelect: hideList }]}
        />
      </header>
      <ul className="mt-1 divide-y divide-border">
        {view.shown.map((s) => (
          <OpenRow key={s.id} step={s} onSkip={skipStep} />
        ))}
        {moreOpen ? view.more.map((s) => <OpenRow key={s.id} step={s} onSkip={skipStep} />) : null}
      </ul>
      {view.more.length > 0 && !moreOpen ? (
        <Button
          size="sm"
          variant="ghost"
          icon="ChevronDown"
          className="mt-1"
          onClick={() => setMoreOpen(true)}
          data-testid="get-started-more"
        >
          More steps
        </Button>
      ) : null}
      {view.finished.length > 0 ? (
        <ul className="mt-1 border-t border-border pt-1">
          {view.finished.map((s) => (
            <DoneRow key={s.id} step={s} />
          ))}
        </ul>
      ) : null}
    </section>
  );
}
