"use client";

/**
 * The guide runner (WS-OB GD-4, D167, `assistant_guide.md` §3 G1, G5, G7, G10,
 * §4.1, §4.3, §9 F4).
 *
 * ONE small external store holds the tour. It knows the guide, the step and
 * the phase, and nothing about the page. The host (`GuideHost.tsx`) reads it,
 * pushes the route of an `open` step, rings the anchor of a `point` step, and
 * moves the assistant to the phone strip. This file is pure on purpose, so
 * `guide.test.ts` drives each state with a fake storage and no DOM.
 *
 * ## Phases
 *
 * - `idle`: no tour. This is the state of every mount, until a member acts.
 * - `opening`: an `open` step waits for its route.
 * - `pointing`: the step is up. A `point` step rings its anchor. A `say` step
 *   (and a `fill` step until GD-8) shows its words only.
 * - `missing`: the anchor did not appear, or the path of an `open` step is not
 *   an app path. The words still show, and Next still works (G7).
 * - `ended`: the member ended it, or the last step passed.
 *
 * ## Starts (G1, F4)
 *
 * A guide starts only on a member act: `startGuide()` from a button, the link
 * `?guide=<id>` that the member follows, or a "Show me" chip that the member
 * taps. Nothing here starts one on mount. A reload resumes from
 * `sessionStorage`, which a member act wrote earlier. An id that is not in
 * the generated table is ignored, with a warning.
 *
 * ## The switch (GD-5a, `assistant_guide.md` §7)
 *
 * `GUIDE_ORGS` on the gateway decides, per organization, and
 * `GET /auth/me/shell` says it as `guide`. `shellPrefs.ts` passes the answer
 * here (`setGuideAllowed`). This store is the ONE place that checks it. Until
 * the read answers, a start or a resume waits. With `guide` false, every
 * start, resume and offer is refused, so no entry and no AG-UI event can
 * run a tour. A missing field reads as off.
 *
 * ## The hold (GD-4 repair 2, `assistant_guide.md` §4.1)
 *
 * The first sign-in dialog (the welcome picker) covers the page. A start or a
 * resume that comes while it is open waits, like one that waits for the
 * switch, and runs when the dialog closes. The dialog sets the hold through
 * `setWelcomeOpen` (`welcomeSteps.ts`), and the shell read sets it ahead of
 * the dialog (`shellPrefs.ts`), so the switch cannot answer first. No code
 * looks for the dialog in the page.
 */

import { useSyncExternalStore } from "react";

import { isInAppPath, inAppPathname } from "@/lib/inAppLink";
import { GENERATED_GUIDES, type Guide, type GuideStep } from "@/lib/shell/guides.generated";

/** The sessionStorage key. It holds `{ guideId, step }`. */
export const GUIDE_STORAGE_KEY = "metorite.guide.v1";
/** The window event that opens or closes the phone's Menu drawer: detail "open" or "close". */
export const GUIDE_MENU_EVENT = "cc-guide-menu";
/** The URL parameter a link carries. */
export const GUIDE_PARAM = "guide";
/** The first-run tour (GD-3, GD-5a). */
export const TOUR_GUIDE_ID = "home.tour";
/**
 * Where an entry that is not on `/` sends the member to take the tour. Stop 4
 * rings My Day, which lives on `/` only, so the entry navigates here and the
 * host starts the guide from the address (F4). It never starts in place.
 */
export const TOUR_HREF = `/?${GUIDE_PARAM}=${TOUR_GUIDE_ID}`;
/** The most app chips the tour's last stop offers (GD-5a). */
export const TOUR_CHIP_MAX = 6;

export type GuidePhase = "idle" | "opening" | "pointing" | "missing" | "ended";
export type GuideSource = "button" | "url" | "agent" | "resume" | "welcome" | "account-menu";
export type GuideEndReason = "done" | "escape" | "end";

export type GuideState = {
  phase: GuidePhase;
  guideId: string | null;
  /** 0-based. */
  step: number;
  total: number;
  source: GuideSource | null;
  reason: GuideEndReason | null;
  /** The path the host must push, once. Null when nothing waits. */
  push: string | null;
  /** A "Show me" chip that waits for a tap (a run named a guide where it may not move the page). */
  offer: { guideId: string; title: string } | null;
};

export const IDLE: GuideState = {
  phase: "idle",
  guideId: null,
  step: 0,
  total: 0,
  source: null,
  reason: null,
  push: null,
  offer: null,
};

export const ANCHOR_MISSING_NOTE = "I can't point at it on this screen.";

type Store = Pick<Storage, "getItem" | "setItem" | "removeItem">;

export type GuideRunnerOptions = {
  guides: readonly Guide[];
  /** The tab's storage. Undefined on the server. */
  storage: () => Store | undefined;
  warn: (message: string) => void;
  /** The telemetry line (`guide_anchor_missing`). */
  log: (event: string, data: Record<string, unknown>) => void;
  isPath: (href: string) => boolean;
  /**
   * The switch at mount (GD-5a). `null`: not known yet, so a start waits.
   * Omitted, it is `null`. A test that is not about the switch passes `true`.
   */
  allowed?: boolean | null;
};

/** A stored value, or null when it is broken or names no guide. */
export function parseStored(raw: string | null, guides: readonly Guide[]): { guideId: string; step: number } | null {
  if (!raw) return null;
  let v: unknown;
  try {
    v = JSON.parse(raw);
  } catch {
    return null;
  }
  if (!v || typeof v !== "object") return null;
  const { guideId, step } = v as { guideId?: unknown; step?: unknown };
  if (typeof guideId !== "string" || typeof step !== "number" || !Number.isInteger(step)) return null;
  const guide = guides.find((g) => g.id === guideId);
  if (!guide || step < 0 || step >= guide.steps.length) return null;
  return { guideId, step };
}

/** The guide id in a query string, or null. */
export function guideFromSearch(search: string): string | null {
  const id = new URLSearchParams(search).get(GUIDE_PARAM);
  return id && id.trim() ? id.trim() : null;
}

/** The URL without the guide parameter, so a reload resumes and does not restart. */
export function withoutGuideParam(pathname: string, search: string, hash: string): string {
  const p = new URLSearchParams(search);
  p.delete(GUIDE_PARAM);
  const q = p.toString();
  return `${pathname}${q ? `?${q}` : ""}${hash}`;
}

/** Whether the path of an `open` step names a shell job (`?do=<id>`, `doJob.tsx`). */
export function namesJob(path: string): boolean {
  const q = path.indexOf("?");
  if (q < 0) return false;
  const id = new URLSearchParams(path.slice(q + 1).split("#")[0]).get("do");
  return !!id && id.trim() !== "";
}

/**
 * Whether the address already holds the keys that a path names. An `open`
 * step names `?tab=leads`, and the pathname alone cannot tell Leads from
 * Deals. Only the keys that the path names count, and the page may add
 * others. `guide` and `do` never count: the host removes the first, and the
 * second runs a job (`namesJob`). A `null` search means the caller did not
 * say, so it holds.
 */
export function queryHeld(path: string, search: string | null): boolean {
  if (search === null) return true;
  const q = path.indexOf("?");
  if (q < 0) return true;
  const want = new URLSearchParams(path.slice(q + 1).split("#")[0]);
  const have = new URLSearchParams(search);
  for (const [key, value] of want) {
    if (key === GUIDE_PARAM || key === "do") continue;
    if (have.get(key) !== value) return false;
  }
  return true;
}

/** Whether a step wants a ring on the page. */
export function stepAnchor(step: GuideStep | undefined): string | null {
  return step && step.kind === "point" ? step.anchor : null;
}

/** The part inside the ringed one that the step names while it is on the page, or null (GD-5b). */
export function stepAlso(step: GuideStep | undefined): { anchor: string; say: string } | null {
  return step && step.kind === "point" ? (step.also ?? null) : null;
}

/** The label of the primary button: "Done" on the last stop, where it ends the tour, else "Next". */
export function nextLabel(last: boolean | undefined): string {
  return last ? "Done" : "Next";
}

/** Whether a phase has a tour on screen. */
export function isActive(s: Pick<GuideState, "phase">): boolean {
  return s.phase === "opening" || s.phase === "pointing" || s.phase === "missing";
}

export type GuideView = {
  guide: Guide;
  step: GuideStep;
  say: string;
  /** 1-based, with the total: "2 of 5". */
  index: number;
  total: number;
  isLast: boolean;
  anchor: string | null;
  missing: boolean;
};

export function createGuideRunner(opts: GuideRunnerOptions) {
  let state: GuideState = IDLE;
  const listeners = new Set<() => void>();
  let here: string | null = null;
  /** The query of the address, or null when the host did not say. */
  let hereSearch: string | null = null;
  /** The switch: `true` on, `false` off, `null` not known yet. */
  let allowed: boolean | null = opts.allowed ?? null;
  /** The welcome dialog is open, or is about to open: a start or a resume waits. */
  let held = false;
  /** A start or a resume that came before the switch was known, or while held. One at most. */
  let pending: { kind: "start"; id: string; source: GuideSource } | { kind: "resume" } | null = null;
  const notify = () => {
    for (const l of [...listeners]) l();
  };

  const guideOf = (id: string | null): Guide | undefined => (id ? opts.guides.find((g) => g.id === id) : undefined);
  const set = (next: GuideState) => {
    state = next;
    persist();
    for (const l of [...listeners]) l();
  };
  const persist = () => {
    const store = opts.storage();
    if (!store) return;
    try {
      if (isActive(state) && state.guideId) {
        store.setItem(GUIDE_STORAGE_KEY, JSON.stringify({ guideId: state.guideId, step: state.step }));
      } else {
        store.removeItem(GUIDE_STORAGE_KEY);
      }
    } catch {
      // A full or blocked storage loses the resume, never the tour.
    }
  };

  /** Enter step `i`. An `open` step pushes its route, only when the path is an app path (the audit's rule 4). */
  const enter = (guide: Guide, i: number, source: GuideSource | null, keep: Partial<GuideState> = {}): void => {
    const step = guide.steps[i];
    const base: GuideState = {
      ...state,
      ...keep,
      guideId: guide.id,
      step: i,
      total: guide.steps.length,
      source: source ?? state.source,
      reason: null,
      push: null,
      offer: null,
    };
    if (step.kind !== "open") return set({ ...base, phase: "pointing" });
    if (!opts.isPath(step.path)) {
      opts.log("guide_anchor_missing", { guide: guide.id, step: i, anchor: null, path: step.path });
      return set({ ...base, phase: "missing" });
    }
    // Already there: nothing to push. LCJ-1e: a path that names a job
    // (`?do=`, `doJob.tsx`) is pushed in place, because the page runs the job
    // from the address. The pathname does not change, so the step points now.
    // The same pathname with other keys (`/crm?tab=leads` to `/crm?tab=deals`)
    // is pushed in place the same way. The step points at once and never waits
    // for the key, because the page may rewrite the address.
    if (here !== null && inAppPathname(step.path) === here) {
      const inPlace = namesJob(step.path) || !queryHeld(step.path, hereSearch);
      return set({ ...base, phase: "pointing", push: inPlace ? step.path : null });
    }
    set({ ...base, phase: "opening", push: step.path });
  };

  const api = {
    get: (): GuideState => state,
    subscribe(l: () => void): () => void {
      listeners.add(l);
      return () => {
        listeners.delete(l);
      };
    },

    /**
     * A member act starts a guide. Returns true when it started now. An id
     * that is not in the table is refused, with a warning. With the switch
     * off it is refused. Before the switch is known it waits, and the answer
     * starts it or drops it (`setAllowed`).
     */
    start(id: string, source: GuideSource): boolean {
      const guide = guideOf(id);
      if (!guide || guide.steps.length === 0) {
        opts.warn(`[guide] unknown guide id ignored: ${JSON.stringify(id)}`);
        return false;
      }
      if (allowed === false) return false;
      if (allowed === null || held) {
        pending = { kind: "start", id: guide.id, source };
        return false;
      }
      enter(guide, 0, source);
      return true;
    },

    /**
     * The welcome dialog is open (or about to open) or it closed. Open: a
     * start or a resume waits. Closed: the one that waited runs now, if the
     * switch is on.
     */
    setHeld(next: boolean): void {
      if (next === held) return;
      held = next;
      if (held || allowed !== true) return;
      const waiting = pending;
      pending = null;
      if (waiting?.kind === "start") api.start(waiting.id, waiting.source);
      else if (waiting?.kind === "resume") api.resume();
    },
    /** Whether a start waits for the welcome dialog. */
    held: (): boolean => held,

    /** Whether the switch is on. `null` until the read answers. */
    allowed: (): boolean | null => allowed,

    /**
     * The read of `GET /auth/me/shell` answered (GD-5a). On: a start or a
     * resume that waited runs now. Off: it is dropped, and a tour or an
     * offer on screen ends. `null` (a change of member) waits for the next
     * read, and keeps what waits.
     */
    setAllowed(next: boolean | null): void {
      if (next === allowed) return;
      allowed = next;
      if (next === null) return notify();
      const waiting = pending;
      pending = null;
      if (next === false) {
        if (isActive(state)) return api.end("end");
        if (state.offer) return set({ ...state, offer: null });
        return notify();
      }
      // While held, `start` and `resume` park it again for the close.
      if (waiting?.kind === "start") api.start(waiting.id, waiting.source);
      else if (waiting?.kind === "resume") api.resume();
      notify();
    },

    /** Read the tab's storage after a reload. It starts nothing without a stored mark. */
    resume(): boolean {
      if (isActive(state)) return false;
      if (allowed === false) return false;
      if (allowed === null || held) {
        pending = pending ?? { kind: "resume" };
        return false;
      }
      const store = opts.storage();
      if (!store) return false;
      let raw: string | null = null;
      try {
        raw = store.getItem(GUIDE_STORAGE_KEY);
      } catch {
        return false;
      }
      if (raw === null) return false;
      const stored = parseStored(raw, opts.guides);
      if (!stored) {
        try {
          store.removeItem(GUIDE_STORAGE_KEY);
        } catch {
          /* ignore */
        }
        return false;
      }
      const guide = guideOf(stored.guideId)!;
      // The route of an `open` step was pushed before the reload: do not push again.
      set({
        ...IDLE,
        phase: "pointing",
        guideId: guide.id,
        step: stored.step,
        total: guide.steps.length,
        source: "resume",
      });
      return true;
    },

    next(): void {
      const guide = guideOf(state.guideId);
      if (!guide || !isActive(state)) return;
      if (state.step >= guide.steps.length - 1) return api.end("done");
      enter(guide, state.step + 1, null);
    },

    back(): void {
      const guide = guideOf(state.guideId);
      if (!guide || !isActive(state) || state.step === 0) return;
      enter(guide, state.step - 1, null);
    },

    /** The ring leaves in this call. The page stays where it is. Storage is cleared. */
    end(reason: GuideEndReason): void {
      if (!isActive(state)) return;
      set({ ...IDLE, phase: "ended", reason, guideId: state.guideId, total: state.total, step: state.step });
    },

    /** The host pushed the route: it asks for it once. */
    pushed(): void {
      if (state.push === null) return;
      state = { ...state, push: null };
      for (const l of [...listeners]) l();
    },

    /** The anchor of the current `point` step did not appear in time (G7). Never silent. */
    anchorMissing(anchor: string): void {
      const guide = guideOf(state.guideId);
      if (!guide || state.phase !== "pointing" || stepAnchor(guide.steps[state.step]) !== anchor) return;
      // GD-14: the telemetry sink. Until it lands, the line goes to the console.
      opts.log("guide_anchor_missing", { guide: guide.id, step: state.step, anchor });
      set({ ...state, phase: "missing" });
    },

    /** The route changed. It ends an `opening` wait, and follows a member who opens the next step's page. */
    routeChanged(pathname: string, search: string | null = null): void {
      here = pathname;
      hereSearch = search;
      const guide = guideOf(state.guideId);
      if (!guide || !isActive(state)) return;
      const cur = guide.steps[state.step];
      if (state.phase === "opening" && cur.kind === "open" && inAppPathname(cur.path) === pathname) {
        return set({ ...state, phase: "pointing", push: null });
      }
      const nxt = guide.steps[state.step + 1];
      if (nxt && nxt.kind === "open" && state.phase !== "opening" && inAppPathname(nxt.path) === pathname && queryHeld(nxt.path, hereSearch)) {
        // The member is already there, so `enter` pushes nothing.
        enter(guide, state.step + 1, null);
      }
    },

    /** A run named a guide where it may not move the page: show the chip. */
    offer(id: string): boolean {
      const guide = guideOf(id);
      if (!guide) {
        opts.warn(`[guide] unknown guide id ignored: ${JSON.stringify(id)}`);
        return false;
      }
      if (allowed !== true) return false;
      if (isActive(state)) return false;
      set({ ...state, offer: { guideId: guide.id, title: guide.title } });
      return true;
    },
    /** The member tapped "Show me". */
    acceptOffer(): void {
      const o = state.offer;
      if (o) api.start(o.guideId, "agent");
    },
    dismissOffer(): void {
      if (state.offer) set({ ...state, offer: null });
    },

    view(): GuideView | null {
      const guide = guideOf(state.guideId);
      if (!guide || !isActive(state)) return null;
      const step = guide.steps[state.step];
      if (!step) return null;
      return {
        guide,
        step,
        say: step.say,
        index: state.step + 1,
        total: guide.steps.length,
        isLast: state.step === guide.steps.length - 1,
        anchor: stepAnchor(step),
        missing: state.phase === "missing",
      };
    },
  };
  return api;
}

export type GuideRunner = ReturnType<typeof createGuideRunner>;

// ------------------------------------------------------------- singleton ---

const runner: GuideRunner = createGuideRunner({
  guides: GENERATED_GUIDES,
  storage: () => (typeof window === "undefined" ? undefined : window.sessionStorage),
  warn: (m) => console.warn(m),
  // GD-14: the telemetry sink replaces this line.
  log: (event, data) => console.info(`[guide] ${event}`, data),
  isPath: isInAppPath,
});

export const startGuide = (id: string, source: GuideSource = "button") => runner.start(id, source);
export const resumeGuide = () => runner.resume();
export const nextStep = () => runner.next();
export const backStep = () => runner.back();
export const endGuide = (reason: GuideEndReason = "end") => runner.end(reason);
export const guideAnchorMissing = (anchor: string) => runner.anchorMissing(anchor);
export const guideRouteChanged = (pathname: string, search: string | null = null) =>
  runner.routeChanged(pathname, search);
export const guidePushed = () => runner.pushed();
export const offerGuide = (id: string) => runner.offer(id);
export const acceptGuideOffer = () => runner.acceptOffer();
export const dismissGuideOffer = () => runner.dismissOffer();
export const guideView = () => runner.view();
export const guideState = () => runner.get();
/** `shellPrefs.ts` passes `guide` from `GET /auth/me/shell` here (GD-5a). */
export const setGuideAllowed = (on: boolean | null) => runner.setAllowed(on);
/** `welcomeSteps.ts` and `shellPrefs.ts` hold a start while the welcome dialog is open. */
export const setGuideHold = (on: boolean) => runner.setHeld(on);
export const __guideRunner = runner;

/** The tour, live. */
export function useGuide(): GuideState {
  return useSyncExternalStore(runner.subscribe, runner.get, () => IDLE);
}

const getAllowed = () => runner.allowed() === true;
const getServerAllowed = () => false;

/** Whether an entry of the tour may show (GD-5a). False until the read says on. */
export function useGuideAllowed(): boolean {
  return useSyncExternalStore(runner.subscribe, getAllowed, getServerAllowed);
}

/** One app chip of the tour's last stop (GD-5a, `assistant_guide.md` §4.1). */
export type TourChip = { href: string; label: string; icon: string };

/**
 * The chips of the tour's last stop: the live apps the member holds, in nav
 * order, at most `TOUR_CHIP_MAX`. `held` is what `starrableHeld` returns over
 * the member's `visibleSections` with the preview flag off, the sidebar's own
 * filter. So no chip names a preview pane or a pane the member does not hold.
 */
export function tourChips(
  held: readonly { href: string; label: string; icon: string }[],
  max: number = TOUR_CHIP_MAX,
): TourChip[] {
  return held.slice(0, Math.max(0, max)).map(({ href, label, icon }) => ({ href, label, icon }));
}
