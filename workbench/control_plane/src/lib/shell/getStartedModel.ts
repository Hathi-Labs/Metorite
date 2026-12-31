/**
 * The rules of the Get started card (`onboarding.md` §6, OB-1b), as pure
 * functions. `GetStartedCard.tsx` draws what these decide, because vitest
 * here runs in `node` and cannot render a component. Fence:
 * `getStartedModel.test.ts`.
 *
 * The state is the `setup` key of `user_settings.my_day_prefs` (§7.2). The
 * server holds these fields and `snoozed_until`, which the card does not read
 * yet. This file reads them leniently. It writes one change of one item at a
 * time (SH-12a), and the server merges it.
 */

/** The answer of the server for one step (`gateway.setup_status`). */
export type StepStatus = "done" | "open" | "skipped";

export interface SetupStep {
  id: string;
  app: string;
  status: StepStatus;
  done_at: string | null;
}

/** The member's choices: the `setup` pref. */
export interface SetupPref {
  hidden_at: string | null;
  done_seen_at: string | null;
  skipped: Readonly<Record<string, string>>;
}

export const EMPTY_PREF: SetupPref = { hidden_at: null, done_seen_at: null, skipped: {} };

/** The key of the pref, and the most open steps the card draws at once. */
export const SETUP_KEY = "setup";
export const MAX_OPEN = 4;

/** What the card knows of a step: its words and its one act. */
export interface StepCopy {
  title: string;
  why: string;
  /** The label of the one button. */
  act: string;
  /** The real route of the act. */
  href: string;
  /** A Lucide name for the `Icon` component. */
  icon: string;
}

/**
 * The steps whose slice has shipped. A step id that the server sends and this
 * table lacks stays out of the list. The `invite_team` act is the shared
 * `InviteForm` in the card (OB-1c), and the `connect_surfaces` act is its panel
 * (OB-15a). The `href` of the two stays as the fallback place.
 */
export const STEP_COPY: Readonly<Record<string, StepCopy>> = {
  connect_email: {
    title: "Connect your email",
    why: "Your assistant reads your mail to find what needs you.",
    act: "Connect email",
    href: "/email",
    icon: "Mail",
  },
  connect_surfaces: {
    title: "Connect your work",
    why: "Your calendar and your documents, in one place.",
    act: "Choose",
    href: "/integrations",
    icon: "Plug",
  },
  invite_team: {
    title: "Invite your team",
    why: "Work moves faster when the people you work with are here.",
    act: "Invite",
    href: "/settings/organization",
    icon: "UserPlus",
  },
  // Open only while the company has no project, so the row is always a space (task 7399).
  first_project: {
    title: "Make your first space",
    why: "A space holds the projects of one team.",
    act: "New space",
    href: "/projects?do=new-project",
    icon: "FolderPlus",
  },
  ask_assistant: {
    title: "Ask the assistant something",
    why: "Ask in plain words. It answers from your own work.",
    act: "Ask",
    href: "/chat",
    icon: "MessageCircle",
  },
  org_profile: {
    title: "Add your logo and company details",
    why: "Your team sees the name and logo of your company.",
    act: "Add details",
    href: "/settings/organization?tab=branding",
    icon: "Building2",
  },
  phone_push: {
    title: "Get notifications on your phone",
    why: "Hear about what needs you when you are away from your desk.",
    act: "Turn on",
    href: "/people/me#notifications-on-this-device",
    icon: "Smartphone",
  },
  know_me: {
    title: "Tell the assistant how you work",
    why: "It tunes its answers to the way you work.",
    act: "Start",
    href: "/settings/assistant#assistant-interview",
    icon: "Brain",
  },
};

/**
 * The order of the card (D-OB-5, the founder's order). `company_context` is not
 * in the server registry yet. It holds its place for the day it lands, and
 * `STEP_COPY` keeps it out until then. The server sends `connect_surfaces` only
 * to an org that `CONNECT_SURFACES_ORGS` names (OB-15a).
 */
export const STEP_ORDER: readonly string[] = [
  "company_context",
  "connect_email",
  "connect_surfaces",
  "invite_team",
  "first_project",
  "ask_assistant",
  "org_profile",
  "know_me",
  "phone_push",
];

const rank = (id: string) => {
  const i = STEP_ORDER.indexOf(id);
  return i === -1 ? STEP_ORDER.length : i;
};

const isTime = (v: unknown): v is string => typeof v === "string" && v.length > 0 && v.length <= 64;

/** The `setup` pref as the prefs read gave it. Lenient: a wrong shape is the empty pref. */
export function parsePref(raw: unknown): SetupPref {
  if (!raw || typeof raw !== "object") return EMPTY_PREF;
  const r = raw as Record<string, unknown>;
  const skipped: Record<string, string> = {};
  if (r.skipped && typeof r.skipped === "object") {
    for (const [k, v] of Object.entries(r.skipped as Record<string, unknown>)) {
      if (isTime(v)) skipped[k] = v;
    }
  }
  return {
    hidden_at: isTime(r.hidden_at) ? r.hidden_at : null,
    done_seen_at: isTime(r.done_seen_at) ? r.done_seen_at : null,
    skipped,
  };
}

/** The steps as `GET /api/shell/setup` gave them. Lenient: a bad row drops. */
export function parseSteps(raw: unknown): SetupStep[] {
  const rows = raw && typeof raw === "object" ? (raw as { steps?: unknown }).steps : null;
  if (!Array.isArray(rows)) return [];
  const out: SetupStep[] = [];
  for (const row of rows) {
    if (!row || typeof row !== "object") continue;
    const r = row as Record<string, unknown>;
    if (typeof r.id !== "string") continue;
    if (r.status !== "done" && r.status !== "open" && r.status !== "skipped") continue;
    out.push({
      id: r.id,
      app: typeof r.app === "string" ? r.app : "",
      status: r.status,
      done_at: typeof r.done_at === "string" ? r.done_at : null,
    });
  }
  return out;
}

/** What the card draws. `null` means it draws nothing. */
export interface CardView {
  /** `steps`: the list. `set_up`: the one "You're set up" line. */
  mode: "steps" | "set_up";
  /** Steps done, over the steps that count (a skipped step does not count). */
  done: number;
  total: number;
  /** The open steps in order, at most `MAX_OPEN`. */
  shown: SetupStep[];
  /** The open steps beyond `MAX_OPEN`, behind "More steps". */
  more: SetupStep[];
  /** The done steps, in order, for the foot. */
  finished: SetupStep[];
}

/**
 * The card for these steps and this pref, or null. A local skip counts at once,
 * so the card does not wait for the server to confirm it. A step that was done
 * is done, even if it was skipped before (the server rule, `setup_status`).
 */
export function cardView(steps: readonly SetupStep[], pref: SetupPref): CardView | null {
  if (pref.hidden_at || pref.done_seen_at) return null;
  const known = steps
    .filter((s) => s.id in STEP_COPY)
    .map((s) => (s.status === "open" && pref.skipped[s.id] ? { ...s, status: "skipped" as const } : s))
    .sort((a, b) => rank(a.id) - rank(b.id));
  const open = known.filter((s) => s.status === "open");
  const finished = known.filter((s) => s.status === "done");
  const total = open.length + finished.length;
  if (open.length === 0) {
    // Nothing is open. With no done step either, there was nothing to finish.
    if (finished.length === 0) return null;
    return { mode: "set_up", done: finished.length, total, shown: [], more: [], finished };
  }
  return {
    mode: "steps",
    done: finished.length,
    total,
    shown: open.slice(0, MAX_OPEN),
    more: open.slice(MAX_OPEN),
    finished,
  };
}

/** The count in the header: "2 of 4". */
export function countLabel(view: Pick<CardView, "done" | "total">): string {
  return `${view.done} of ${view.total}`;
}

/** The pref after "Hide this list". */
export function hide(pref: SetupPref, now: Date): SetupPref {
  return { ...pref, hidden_at: now.toISOString() };
}

/** The pref after "Skip" on one step. */
export function skip(pref: SetupPref, id: string, now: Date): SetupPref {
  return { ...pref, skipped: { ...pref.skipped, [id]: now.toISOString() } };
}

/** The pref after the card said "You're set up". It never shows again. */
export function markDoneSeen(pref: SetupPref, now: Date): SetupPref {
  return { ...pref, done_seen_at: now.toISOString() };
}

/** One change of one field of the `setup` pref. A null value clears it. */
export type SetupChange =
  | { field: "hidden_at" | "done_seen_at"; value: string | null }
  | { field: "skipped"; item: string; value: string | null };

/** The changes that turn `from` into `next`, one for each field or item. */
export function setupChanges(from: SetupPref, next: SetupPref): SetupChange[] {
  const out: SetupChange[] = [];
  for (const field of ["hidden_at", "done_seen_at"] as const) {
    if (from[field] !== next[field]) out.push({ field, value: next[field] });
  }
  for (const item of new Set([...Object.keys(from.skipped), ...Object.keys(next.skipped)])) {
    if (from.skipped[item] !== next.skipped[item]) out.push({ field: "skipped", item, value: next.skipped[item] ?? null });
  }
  return out;
}

/** The words of the one toast after "Hide this list". */
export const HIDE_TOAST = "Get started list hidden.";
/**
 * Its second line (§6): where the list opens again (HLP-1). It names the row and
 * not the Help group, because the phone menu is one list with no groups.
 */
export const HIDE_TOAST_HELP = "Get started in the account menu opens it again.";
/** The toast when Help asked for the list and a read of it failed (HLP-1). */
export const OPEN_FAILED = "The Get started list did not load. Try again.";
/** The toast when a link asked for "Connect your work" and the read of the steps failed (OB-15b). */
export const CONNECT_FAILED = "Connect your work did not load.";
export const TRY_AGAIN_LABEL = "Try again";
/** The label of the one action of that toast. It brings the card back. */
export const UNDO_LABEL = "Undo";

/** The pref after Undo on the hide toast: the card comes back. */
export function unhide(pref: SetupPref): SetupPref {
  return { ...pref, hidden_at: null };
}

/**
 * What Help → Get started does (HLP-1). It clears `hidden_at`, and a skipped
 * step stays skipped. With a step open, it clears `done_seen_at` too: the member
 * asked, so D-OB-4 (the card does not come back by itself) does not apply. With
 * no step open, `said` is true and the card says "You're set up", so the press
 * always shows something.
 */
export function reopen(steps: readonly SetupStep[], pref: SetupPref): { next: SetupPref; said: boolean } {
  const open = { ...unhide(pref), done_seen_at: null };
  return cardView(steps, open)?.mode === "steps" ? { next: open, said: false } : { next: unhide(pref), said: true };
}

const later = (a: string | null, b: string | null): string | null => {
  if (!a) return b;
  if (!b) return a;
  const ta = Date.parse(a);
  const tb = Date.parse(b);
  if (Number.isNaN(ta)) return b;
  if (Number.isNaN(tb)) return a;
  return tb > ta ? b : a;
};

/** The marks that the member cleared in this tab, with Undo or with Help. */
export type ClearedMarks = Pick<SetupPref, "hidden_at" | "done_seen_at">;

/** Add the marks of `from` that `next` no longer holds. */
export function noteCleared(cleared: ClearedMarks, from: SetupPref, next: SetupPref): ClearedMarks {
  return {
    hidden_at: next.hidden_at ? cleared.hidden_at : later(cleared.hidden_at, from.hidden_at),
    done_seen_at: next.done_seen_at ? cleared.done_seen_at : later(cleared.done_seen_at, from.done_seen_at),
  };
}

/**
 * The server's pref without the marks that this tab cleared. When the save of
 * the clear failed, the server still holds the old mark, and `mergePref` would
 * bring it back. A NEWER mark is the word of another tab or device, so it stays.
 * The skip marks always stay. No clock of this device is compared.
 */
export function withoutCleared(remote: SetupPref, cleared: ClearedMarks): SetupPref {
  const keep = (mark: string | null, old: string | null) => (old && later(old, mark) === old ? null : mark);
  return {
    ...remote,
    hidden_at: keep(remote.hidden_at, cleared.hidden_at),
    done_seen_at: keep(remote.done_seen_at, cleared.done_seen_at),
  };
}

/**
 * Join the state of this tab with a fresh read of the server (two tabs). The
 * newest non-null `hidden_at` and `done_seen_at` win, and the skip marks join.
 * A tab with a stale pref then cannot wipe what another tab saved.
 */
export function mergePref(local: SetupPref, remote: SetupPref): SetupPref {
  const skipped: Record<string, string> = { ...remote.skipped };
  for (const [id, at] of Object.entries(local.skipped)) {
    skipped[id] = later(skipped[id] ?? null, at) as string;
  }
  return {
    hidden_at: later(local.hidden_at, remote.hidden_at),
    done_seen_at: later(local.done_seen_at, remote.done_seen_at),
    skipped,
  };
}

/**
 * One queue for every save of the `setup` key. Each save sends one change, and
 * the queue starts it only when the one before it has ended, so two changes of
 * one field land in order (a Hide, then an Undo). A failed save stays in the
 * queue and goes again with the next push, unless a newer change of the same
 * field or item replaced it. A failed save does not stop the chain and does not
 * throw. `save` answers `null` or throws when it fails.
 * Fence: `getStartedModel.test.ts`, "the save queue".
 */
export function createSaveQueue(save: (change: SetupChange) => Promise<unknown>) {
  const unsent = new Map<string, SetupChange>();
  let tail: Promise<void> = Promise.resolve();
  let pending = 0;
  let started = 0;
  return {
    /** How many saves were queued so far. A read that starts at N is stale if this is not N when it answers. */
    count: () => started,
    /** True when no save waits or runs. A read of the server is safe to merge then. */
    idle: () => pending === 0,
    /** Note the changes and queue their saves. The caller never waits on it. */
    push(changes: readonly SetupChange[]): Promise<void> {
      for (const change of changes) {
        const slot = change.field === "skipped" ? `skipped:${change.item}` : change.field;
        unsent.delete(slot);
        unsent.set(slot, change);
      }
      pending += 1;
      started += 1;
      tail = tail.then(async () => {
        for (const [slot, change] of [...unsent]) {
          // A newer change took the slot while an earlier save ran.
          if (unsent.get(slot) !== change) continue;
          try {
            const answer = await save(change);
            if (answer !== null && unsent.get(slot) === change) unsent.delete(slot);
          } catch {
            // A failed save keeps the screen as it is. The chain goes on.
          }
        }
        pending -= 1;
      });
      return tail;
    },
  };
}

/**
 * Run one read of the server and give its pref to `apply`, only when it is
 * still the newest word. A save that was queued while the read ran makes the
 * read stale, even when that save has ended by the time the read answers. So
 * does a save that still ran when the read started.
 */
export async function readAndMerge(
  queue: Pick<ReturnType<typeof createSaveQueue>, "idle" | "count">,
  read: () => Promise<SetupPref | null>,
  apply: (remote: SetupPref) => void,
): Promise<void> {
  const idle = queue.idle();
  const before = queue.count();
  const remote = await read();
  if (remote === null || !idle || !queue.idle() || queue.count() !== before) return;
  apply(remote);
}
