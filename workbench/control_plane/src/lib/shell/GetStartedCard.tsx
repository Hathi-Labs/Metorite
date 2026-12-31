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
 * The `invite_team` act is the shared `InviteForm`, opened under its row. The
 * form sends, then the card reads the steps again, so the step ticks.
 *
 * The link `/?do=connect-work` opens "Connect your work" (OB-15b). The chat gives
 * it. The panel also opens from its done step. With no card on screen it stands
 * alone, so a hidden or finished card does not come back (D-OB-4).
 *
 * Each way out (Hide this list, Skip, "You're set up") changes the screen at
 * once. The save follows, with `saveFeedPref`. A failed save keeps the screen
 * as it is and throws nothing, so the card never comes back by a fault.
 */
import { useCallback, useEffect, useRef, useState } from "react";

import { ContextMenu, type CtxItem } from "@/components/ContextMenu";
import Icon from "@/components/Icon";
import InviteForm from "@/components/InviteForm";
import Button from "@/components/ui/Button";
import { useToast } from "@/components/ui/Toast";

import ConnectWorkPanel from "./ConnectWorkPanel";
import { ShellJob } from "./doJob";
import { loadFeedPrefs, saveSetupChange } from "./feed";
import {
  CONNECT_FAILED,
  EMPTY_PREF,
  HIDE_TOAST,
  HIDE_TOAST_HELP,
  OPEN_FAILED,
  SETUP_KEY,
  STEP_COPY,
  cardView,
  countLabel,
  createSaveQueue,
  hide,
  markDoneSeen,
  mergePref,
  parsePref,
  readAndMerge,
  parseSteps,
  noteCleared,
  reopen,
  setupChanges,
  withoutCleared,
  type ClearedMarks,
  skip,
  unhide,
  TRY_AGAIN_LABEL,
  UNDO_LABEL,
  type SetupPref,
  type SetupStep,
} from "./getStartedModel";
import { OPEN_GET_STARTED, getStartedRowDrawn, takeGetStartedAsk } from "./getStartedOpen";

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

/** The steps whose act opens in the card (OB-1c, OB-15a). Every other act is a link. */
const INVITE_STEP = "invite_team";
const CONNECT_STEP = "connect_surfaces";
/** The id of what each one opens, for `aria-controls`. */
const OPENS: Readonly<Record<string, string>> = {
  [INVITE_STEP]: "get-started-invite",
  [CONNECT_STEP]: "get-started-connect",
};

function OpenRow({
  step,
  onSkip,
  openHere,
  onToggle,
}: {
  step: SetupStep;
  onSkip: (id: string) => void;
  /** The steps whose form or panel is open now. */
  openHere: Readonly<Record<string, boolean>>;
  onToggle: (id: string, open: boolean) => void;
}) {
  const copy = STEP_COPY[step.id];
  const opens = OPENS[step.id];
  return (
    <li className="min-w-0 py-2.5" data-testid={`get-started-step-${step.id}`}>
      <div className="flex min-w-0 items-start gap-3">
        <Icon name={copy.icon} size={16} className="mt-0.5 shrink-0 text-muted-foreground" />
        <div className="min-w-0 flex-1">
          <div className="text-sm font-medium text-foreground">{copy.title}</div>
          <p className="text-xs text-muted-foreground">{copy.why}</p>
        </div>
        {opens ? (
          <Button
            size="sm"
            variant="secondary"
            aria-expanded={Boolean(openHere[step.id])}
            aria-controls={opens}
            data-testid={`get-started-act-${step.id}`}
            onClick={() => onToggle(step.id, !openHere[step.id])}
          >
            {copy.act}
          </Button>
        ) : (
          <Button size="sm" variant="secondary" href={copy.href} data-testid={`get-started-act-${step.id}`}>
            {copy.act}
          </Button>
        )}
        <MenuButton
          label={`More for ${copy.title}`}
          items={[{ kind: "item", label: "Skip", onSelect: () => onSkip(step.id) }]}
        />
      </div>
    </li>
  );
}

function DoneRow({ step, open, onToggle }: { step: SetupStep; open: boolean; onToggle: (id: string, open: boolean) => void }) {
  const copy = STEP_COPY[step.id];
  return (
    <li
      className="flex min-w-0 items-center gap-3 py-1.5 text-muted-foreground"
      data-testid={`get-started-done-${step.id}`}
    >
      <Icon name="Check" size={16} className="shrink-0" aria-label="Done" role="img" />
      <span className="min-w-0 flex-1 text-sm">{copy.title}</span>
      {/* One surface ticks the step, and more can be left to connect (OB-15b). */}
      {step.id === CONNECT_STEP ? (
        <Button
          size="sm"
          variant="ghost"
          aria-expanded={open}
          aria-controls={OPENS[step.id]}
          data-testid={`get-started-act-${step.id}`}
          onClick={() => onToggle(step.id, !open)}
        >
          Connect more
        </Button>
      ) : null}
    </li>
  );
}

/**
 * The state of the "Connect your work" panel. `asked` counts the links that opened
 * it. `shown` counts each open, by a link or a press, and `pressed` says which.
 */
interface ConnectState {
  open: boolean;
  asked: number;
  shown: number;
  pressed: boolean;
}
const CONNECT_TOAST = "connect-work-failed";
/** The one confirmation after a clean invite send (task 7135). */
const INVITED_TOAST = "Added to your team.";
/** The panel moves between the card and its own place, so what it scrolled to lives outside it. */
type Scrolled = { current: number };

/**
 * The card and the listener of its link. The listener stands outside the card,
 * because the card draws nothing when it is hidden or done. `ungated`: the link
 * comes from the chat, and it opens a list that saves nothing.
 */
export default function GetStartedCard({ className = "" }: { className?: string }) {
  const [connect, setConnect] = useState<ConnectState>({ open: false, asked: 0, shown: 0, pressed: false });
  const setConnectOpen = useCallback(
    (open: boolean) =>
      setConnect((was) => (open ? { ...was, open, shown: was.shown + 1, pressed: true } : { ...was, open })),
    [],
  );
  const askConnect = useCallback(
    () => setConnect((was) => ({ open: true, asked: was.asked + 1, shown: was.shown + 1, pressed: false })),
    [],
  );
  const scrolled = useRef(0);
  return (
    <>
      <ShellJob id="connect-work" ungated onOpen={askConnect} />
      <Card className={className} connect={connect} setConnectOpen={setConnectOpen} askConnect={askConnect} scrolled={scrolled} />
    </>
  );
}

function Card({
  className,
  connect,
  setConnectOpen,
  askConnect,
  scrolled,
}: {
  className: string;
  connect: ConnectState;
  setConnectOpen: (open: boolean) => void;
  askConnect: () => void;
  scrolled: Scrolled;
}) {
  const toast = useToast();
  const [steps, setSteps] = useState<SetupStep[] | null>(null);
  const [pref, setPref] = useState<SetupPref | null>(null);
  const prefRef = useRef<SetupPref | null>(null);
  const [setUp, setSetUp] = useState(false);
  const [moreOpen, setMoreOpen] = useState(false);
  const [inviteOpen, setInviteOpen] = useState(false);
  // The first pref read ended, with a pref or with a fault.
  const [prefRead, setPrefRead] = useState(false);
  const alive = useRef(true);
  // Where focus goes after the next render. A menu pick drops its own row or
  // the whole card, and the menu would hand focus to a button that is gone.
  const focusNext = useRef<{ kind: "act"; id: string } | { kind: "heading" } | { kind: "capture" } | null>(null);
  const headingRef = useRef<HTMLHeadingElement | null>(null);
  // One queue for all saves of the key, so an older change never lands last.
  const queue = useRef<ReturnType<typeof createSaveQueue> | null>(null);
  if (queue.current === null) queue.current = createSaveQueue(saveSetupChange);
  const setUpWritten = useRef(false);
  // The marks that Undo and Help cleared here. A failed save leaves them on the server.
  const cleared = useRef<ClearedMarks>({ hidden_at: null, done_seen_at: null });

  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  /** Read the steps again, and give them back so the caller may see what ticked. */
  const refreshSteps = useCallback(async (): Promise<SetupStep[] | null> => {
    const next = await loadSteps();
    if (next !== null && alive.current) setSteps(next);
    return next;
  }, []);

  useEffect(() => {
    let live = true;
    const readSteps = () =>
      void loadSteps().then((next) => {
        if (live && next !== null) setSteps(next);
      });
    readSteps();
    // A step ticks when its real row exists, so read again when the member returns.
    // The pref is read again too, and joined with this tab's state, so a tab with
    // a stale pref never wipes what another tab saved. A read that comes while a
    // save is in flight is not joined: the save is the newer word. The first read
    // takes the same path, because Help may open the card before it answers.
    const readPref = () =>
      void readAndMerge(
        queue.current!,
        async () => {
          const prefs = await loadFeedPrefs();
          return prefs === null ? null : parsePref(prefs[SETUP_KEY]);
        },
        (remote) => {
          if (!live) return;
          const known = withoutCleared(remote, cleared.current);
          const merged = prefRef.current ? mergePref(prefRef.current, known) : known;
          prefRef.current = merged;
          setPref(merged);
        },
      ).then(() => {
        if (live) setPrefRead(true);
      });
    readPref();
    const onFocus = () => {
      readSteps();
      readPref();
    };
    window.addEventListener("focus", onFocus);
    return () => {
      live = false;
      window.removeEventListener("focus", onFocus);
    };
  }, []);

  /** The screen first, then the save of what changed from `from`. A failed save changes nothing on screen. */
  const commit = useCallback((from: SetupPref, next: SetupPref) => {
    prefRef.current = next;
    setPref(next);
    void queue.current?.push(setupChanges(from, next));
  }, []);

  // HLP-1: Help → Get started. The menu asks, and the card answers with fresh
  // reads, in its own save queue. It answers on mount (the member came from
  // another page) and on the event (My Day was on screen).
  const { show, dismiss } = toast;
  useEffect(() => {
    const answer = async () => {
      if (!takeGetStartedAsk()) return;
      const [nextSteps, prefs] = await Promise.all([loadSteps(), loadFeedPrefs()]);
      if (!alive.current) return;
      if (nextSteps === null || prefs === null) {
        show({ key: "get-started-hidden", title: OPEN_FAILED, variant: "error" });
        return;
      }
      const remote = parsePref(prefs[SETUP_KEY]);
      const from = prefRef.current ? mergePref(prefRef.current, remote) : remote;
      const { next, said } = reopen(nextSteps, from);
      cleared.current = noteCleared(cleared.current, from, next);
      dismiss("get-started-hidden");
      setSteps(nextSteps);
      // A slow read never takes focus from a member who types.
      if (!document.activeElement?.matches("input, textarea, [contenteditable='true']")) focusNext.current = { kind: "heading" };
      if (!said) setUpWritten.current = false;
      setSetUp(said);
      commit(from, next);
    };
    void answer();
    const onAsk = () => void answer();
    window.addEventListener(OPEN_GET_STARTED, onAsk);
    return () => window.removeEventListener(OPEN_GET_STARTED, onAsk);
  }, [commit, show, dismiss]);

  // OB-15b: a link asked for the panel. The steps say whether the org has it, so a
  // failed read tells the member, and never opens the panel at some later time.
  // Steps that an earlier read gave stay good, so then the panel stays open.
  const offered = useRef(false);
  useEffect(() => {
    offered.current = steps?.some((s) => s.id === CONNECT_STEP) ?? false;
  }, [steps]);
  useEffect(() => {
    if (connect.asked === 0) return;
    let live = true;
    void loadSteps().then((next) => {
      if (!live) return;
      if (next !== null) setSteps(next);
      if (next === null ? offered.current : next.some((s) => s.id === CONNECT_STEP)) {
        dismiss(CONNECT_TOAST);
        return;
      }
      setConnectOpen(false);
      if (next === null) {
        show({
          key: CONNECT_TOAST,
          title: CONNECT_FAILED,
          variant: "error",
          action: { label: TRY_AGAIN_LABEL, onClick: askConnect },
        });
      }
    });
    return () => {
      live = false;
    };
  }, [connect.asked, setConnectOpen, askConnect, show, dismiss]);
  // Its act needs this card, so the toast leaves with the page.
  useEffect(() => () => dismiss(CONNECT_TOAST), [dismiss]);

  const view = steps !== null && pref !== null ? cardView(steps, pref) : null;
  const sayingSetUp = view?.mode === "set_up";
  useEffect(() => {
    // The ref stops a second write when React runs this effect twice (StrictMode).
    // A failed save may show the line again after a reload, because the server
    // never learned it. That is fine, so no retry is built.
    if (!sayingSetUp || inviteOpen || !prefRef.current || setUpWritten.current) return;
    setUpWritten.current = true;
    // "You're set up" shows once: the pref is written as it shows, and the
    // latch keeps the line on screen until the member closes it.
    setSetUp(true);
    commit(prefRef.current, markDoneSeen(prefRef.current, new Date()));
  }, [sayingSetUp, inviteOpen, commit]);

  // Runs after each render. It moves focus once, after a menu pick has changed the DOM.
  useEffect(() => {
    const want = focusNext.current;
    if (!want) return;
    let target: HTMLElement | null | undefined;
    if (want.kind === "act") {
      target = document.querySelector<HTMLElement>(`[data-testid="get-started-act-${want.id}"]`);
    } else if (want.kind === "heading") {
      // The last open step may leave the "You're set up" line, which has no heading.
      // That line draws one render later, so the want stays until a target exists.
      target = headingRef.current ?? document.querySelector<HTMLElement>('[data-testid="get-started-set-up-close"]');
    } else {
      target = document.querySelector<HTMLElement>(
        '[data-testid="my-day-capture"] input, [data-testid="my-day-capture"] textarea',
      );
    }
    if (!target) {
      // A member with no Projects has no capture box. The want never waits for one.
      if (want.kind === "capture") focusNext.current = null;
      return;
    }
    focusNext.current = null;
    target.focus();
  });

  const stepsView = view?.mode === "steps" ? view : null;
  const saysSetUp = setUp && !inviteOpen;
  const toggleConnect = (open: boolean) => {
    setConnectOpen(open);
    if (open) return;
    // Focus goes back to the act of the step. A panel that a link opened may have
    // no act on screen: then the heading or the "You're set up" line, else the capture box.
    const act = document.querySelector(`[data-testid="get-started-act-${CONNECT_STEP}"]`);
    focusNext.current = act ? { kind: "act", id: CONNECT_STEP } : { kind: stepsView || saysSetUp ? "heading" : "capture" };
  };
  // The server sends the step only to an org with the panel, so no step means no panel.
  // The step may be open, done or skipped. It waits for the first pref read, so it
  // opens once, in the place where it stays.
  const connectPanel =
    connect.open && prefRead && steps?.some((s) => s.id === CONNECT_STEP) ? (
      <ConnectWorkPanel
        asked={connect.shown}
        takeFocus={connect.pressed}
        scrolled={scrolled}
        onClose={() => toggleConnect(false)}
      />
    ) : null;
  const connectAlone = connectPanel ? (
    <div
      data-testid="connect-work-alone"
      className={`get-started-in min-w-0 rounded-xl border border-border bg-card px-4 py-3 ${className}`}
    >
      {connectPanel}
    </div>
  ) : null;

  if (saysSetUp) {
    return (
      <>
        <div
          role="status"
          data-testid="get-started-set-up"
          className={`get-started-in flex min-w-0 items-center gap-2 rounded-xl border border-border bg-card px-4 py-2.5 ${className}`}
        >
          <Icon name="Check" size={16} className="shrink-0 text-muted-foreground" />
          <p className="min-w-0 flex-1 text-sm text-foreground">You&apos;re set up</p>
          <Button size="icon-sm" variant="ghost" icon="X" aria-label="Close" data-testid="get-started-set-up-close" onClick={() => setSetUp(false)} />
        </div>
        {connectAlone}
      </>
    );
  }
  // A form with a result to read keeps the card on screen, even with no open step.
  // A hidden list shows nothing, even with the form open. Hide acts at once.
  if (!pref || pref.hidden_at || (!stepsView && !inviteOpen)) return connectAlone;

  const undoHide = () => {
    const from = prefRef.current ?? EMPTY_PREF;
    const next = unhide(from);
    cleared.current = noteCleared(cleared.current, from, next);
    commit(from, next);
  };
  const hideList = () => {
    focusNext.current = { kind: "capture" };
    // The form goes with the card. A send in flight may end after this: its
    // late result changes nothing on screen, and Undo brings the card back with no form.
    setInviteOpen(false);
    setConnectOpen(false);
    const from = prefRef.current ?? EMPTY_PREF;
    commit(from, hide(from, new Date()));
    // Undo brings the card back through the same queue. Help does too (HLP-1).
    toast.show({
      key: "get-started-hidden",
      title: HIDE_TOAST,
      description: getStartedRowDrawn() ? HIDE_TOAST_HELP : undefined,
      action: { label: UNDO_LABEL, onClick: undoHide },
    });
  };
  const toggleInvite = (open: boolean) => {
    setInviteOpen(open);
    if (open) return;
    // Close hands focus back to the act that opened the form. When the step
    // ticked, that act is gone, and focus goes to the heading.
    const stillOpen = [...(stepsView?.shown ?? []), ...(stepsView?.more ?? [])].some((s) => s.id === INVITE_STEP);
    focusNext.current = stillOpen ? { kind: "act", id: INVITE_STEP } : stepsView || sayingSetUp ? { kind: "heading" } : null;
  };
  const openHere = { [INVITE_STEP]: inviteOpen, [CONNECT_STEP]: connect.open };
  const toggle = (id: string, open: boolean) => (id === INVITE_STEP ? toggleInvite(open) : toggleConnect(open));
  /**
   * A send made a member. Read the steps. A clean send closes the form. A send
   * with a refusal or a failed mail keeps the form, so the member reads the
   * result. The form is drawn at the card level, so the step may tick and its
   * row may leave with the form still on screen.
   */
  const inviteSent = async ({ clean }: { clean: boolean }) => {
    // A send with a refusal or a failed mail keeps its own result lines, so no toast.
    if (clean) toast.show({ key: "get-started-invited", title: INVITED_TOAST });
    const next = await refreshSteps();
    // The member hid the list while the send ran. Focus is the capture box's now.
    if (prefRef.current?.hidden_at) return;
    if (clean && next !== null && !next.some((s) => s.id === INVITE_STEP && s.status === "open")) {
      focusNext.current = { kind: "heading" };
      setInviteOpen(false);
    }
  };
  const skipStep = (id: string) => {
    if (id === INVITE_STEP) setInviteOpen(false);
    if (id === CONNECT_STEP) setConnectOpen(false);
    // Focus goes to the act of the next open row, else the one before it, else the heading.
    const open = [...(stepsView?.shown ?? []), ...(stepsView?.more ?? [])].map((s) => s.id);
    const at = open.indexOf(id);
    const target = open[at + 1] ?? open[at - 1];
    // With no row left, focus has a target only when a done step keeps the card
    // on screen ("You're set up"). With none, the card goes, and no want is set.
    focusNext.current = target
      ? { kind: "act", id: target }
      : view && view.finished.length > 0
        ? { kind: "heading" }
        : null;
    const from = prefRef.current ?? EMPTY_PREF;
    commit(from, skip(from, id, new Date()));
  };

  return (
    <section
      aria-label="Get started"
      data-testid="get-started"
      className={`get-started-in min-w-0 rounded-xl border border-border bg-card px-4 py-3 ${className}`}
    >
      <header className="flex min-w-0 items-center gap-2">
        <h2 ref={headingRef} tabIndex={-1} className="text-sm font-semibold text-foreground outline-none focus-visible:ring-2 focus-visible:ring-ring">
          Get started
        </h2>
        {stepsView ? (
          <span className="text-xs text-muted-foreground" data-testid="get-started-count">
            {countLabel(stepsView)}
          </span>
        ) : null}
        <span className="flex-1" />
        <MenuButton
          label="More for Get started"
          items={[{ kind: "item", label: "Hide this list", onSelect: hideList }]}
        />
      </header>
      {stepsView ? (
        <>
      {/* The tour names this list of open steps while it is on the page (GD-5b). "You're set up" and a form with a result draw no list. */}
      <ul data-guide="home.get-started" className="mt-1 divide-y divide-border">
        {stepsView.shown.map((s) => (
          <OpenRow key={s.id} step={s} onSkip={skipStep} openHere={openHere} onToggle={toggle} />
        ))}
        {moreOpen
          ? stepsView.more.map((s) => (
              <OpenRow key={s.id} step={s} onSkip={skipStep} openHere={openHere} onToggle={toggle} />
            ))
          : null}
      </ul>
      {stepsView.more.length > 0 && !moreOpen ? (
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
      {stepsView.finished.length > 0 ? (
        <ul className="mt-1 border-t border-border pt-1">
          {stepsView.finished.map((s) => (
            <DoneRow key={s.id} step={s} open={connect.open} onToggle={toggle} />
          ))}
        </ul>
      ) : null}
        </>
      ) : null}
      {connectPanel ? (
        <div id="get-started-connect" className="mt-3 border-t border-border pt-3">
          {connectPanel}
        </div>
      ) : null}
      {/* The form sits at the card level, so a step that ticks never unmounts a result that is on screen. */}
      {inviteOpen ? (
        <div
          id="get-started-invite"
          className="mt-3 border-t border-border pt-3"
          data-testid="get-started-invite-form"
        >
          <InviteForm
            multi
            stayOpen
            closeOnEscape
            submitLabel="Send"
            closeLabel="Close"
            onSent={inviteSent}
            onClose={() => toggleInvite(false)}
          />
        </div>
      ) : null}
    </section>
  );
}
