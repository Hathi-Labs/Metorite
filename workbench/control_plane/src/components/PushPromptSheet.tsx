"use client";

/**
 * PushPromptSheet — the chat asks a phone member to turn on notifications
 * (WS-OB OB-8, `calendar_events_reminders.md` §10.4).
 *
 * One inline sheet, docked above the composer. It is not a modal: it never
 * covers the messages and never blocks the composer. `PushPromptPanel` draws
 * it and holds no hook, so a test calls it as a function. `PushPromptSheet`
 * gathers the facts, asks `shouldShowPushPrompt` (`lib/pushPrompt.ts`, the
 * ONE show rule), and holds the state.
 *
 * The flag is the server's answer: `GET /push/public-key` says `prompt`.
 * With it off, this component draws nothing and writes nothing.
 *
 * ⚠️ **Turn on calls `enablePush` as the FIRST thing the tap does.** A browser
 * refuses a permission request that no tap started, and any `await` before the
 * call can end the tap's standing (`lib/push.ts` module note).
 *
 * **The desktop card** (PUSH-ASK, task 4960, §10.5). On a desktop, the same
 * mount draws a small card (`kind: "desk"`) with ONE button, Turn on, and the
 * close button. `shouldShowDeskCard` is its one rule: the server's
 * `interrupts` flag, push off for THIS account on THIS browser, and no ask yet
 * in this local day for this account on this browser (`markDeskAsked`). The
 * tap runs the same `onTurnOn` as the phone sheet.
 *
 * Fence: `PushPromptSheet.test.ts` and `lib/pushPrompt.test.ts`.
 */

import { useCallback, useEffect, useRef, useState } from "react";

import { useAccess } from "@/components/AccessProvider";
import Icon from "@/components/Icon";
import PushCopyAddress from "@/components/PushCopyAddress";
import Button from "@/components/ui/Button";
import { useToast } from "@/components/ui/Toast";
import { otherAccountsStay } from "@/lib/accountSwitch";
import {
  enablePush,
  fetchPublicKey,
  isPhoneNow,
  permissionState,
  pushSupport,
  registeredHere,
  thisDeviceEndpoint,
  type KeyAnswer,
  type PushSupport,
} from "@/lib/push";
import {
  DESK_BODY,
  DESK_TITLE,
  PROMPT_BODY,
  PROMPT_TITLE,
  SETTINGS_PATH,
  deskAskedOn,
  markDeskAsked,
  mergePromptState,
  promptStateOf,
  shouldShowDeskCard,
  shouldShowPushPrompt,
  snoozeUntil,
  type DeskStore,
  type PromptKind,
  type PromptState,
} from "@/lib/pushPrompt";
import { loadFeedPrefs, saveFeedPref } from "@/lib/shell/feed";
import { productName } from "@/lib/brand";

/** How long "Notifications are on" stays before the sheet closes. */
export const ON_SHOWN_MS = 2500;

/** `desk` is the desktop card of PUSH-ASK: one button, Turn on. */
export type SheetKind = Exclude<PromptKind, "none"> | "desk";
export type SheetPhase = "ask" | "working" | "on";

export interface PushPromptPanelProps {
  kind: SheetKind;
  phase: SheetPhase;
  /** A line under the body: why Turn on did not finish. */
  note?: string | null;
  /** An address in the note that the member copies. */
  copy?: string | null;
  onTurnOn: () => void;
  onLater: () => void;
  onNever: () => void;
  onClose: () => void;
}

/** What a member does in the phone's settings after a refusal. */
export const DENIED_STEPS: readonly string[] = [
  "Open your phone's Settings.",
  `Find your browser or the ${productName()} app, and open Notifications.`,
  "Allow notifications, then come back here.",
];

export function PushPromptPanel({ kind, phase, note, copy, onTurnOn, onLater, onNever, onClose }: PushPromptPanelProps) {
  const desk = kind === "desk";
  const title = desk ? DESK_TITLE : PROMPT_TITLE;
  return (
    <section
      role="region"
      aria-label={title}
      data-push-prompt={kind}
      onKeyDown={(e) => {
        if (e.key === "Escape") {
          e.stopPropagation();
          onClose();
        }
      }}
      className="mb-2 rounded-2xl border border-border bg-secondary/30 px-3 py-3 text-xs"
    >
      {phase === "on" ? (
        <p role="status" className="flex items-center gap-1.5 font-medium text-foreground">
          <Icon name="Check" size={14} className="shrink-0 text-success" />
          Notifications are on
        </p>
      ) : (
        <>
          <div className="flex items-start gap-2">
            <Icon name="BellRing" size={14} className="mt-0.5 shrink-0 text-primary" />
            <div className="min-w-0 flex-1">
              <p className="text-sm font-medium text-foreground">{title}</p>
              <p className="mt-0.5 text-muted-foreground">{desk ? DESK_BODY : PROMPT_BODY}</p>
            </div>
            <Button
              type="button"
              variant="ghost"
              size="icon-xs"
              icon="X"
              onClick={onClose}
              aria-label="Close"
              title="Close"
              className="shrink-0"
            />
          </div>

          {kind === "denied" && (
            <>
              <p className="mt-2 pl-6 text-muted-foreground">
                This phone blocks notifications from {productName()}. To turn them on:
              </p>
              <ol className="mt-1 list-decimal space-y-1 pl-9 text-muted-foreground">
                {DENIED_STEPS.map((s) => (
                  <li key={s}>{s}</li>
                ))}
              </ol>
            </>
          )}

          {note && (
            <p role="alert" className="mt-2 pl-6 text-destructive">
              {note}
            </p>
          )}
          {note && copy && (
            <div className="mt-2 pl-6">
              <PushCopyAddress value={copy} />
            </div>
          )}

          <div className="mt-3 flex flex-wrap items-center gap-2 pl-6">
            {(kind === "turn-on" || desk) && (
              <Button type="button" size="sm" onClick={onTurnOn} loading={phase === "working"}>
                Turn on
              </Button>
            )}
            {desk ? null : kind === "denied" ? (
              <Button type="button" size="sm" variant="secondary" onClick={onClose}>
                Got it
              </Button>
            ) : (
              <>
                <Button type="button" size="sm" variant="secondary" onClick={onLater} disabled={phase === "working"}>
                  Remind me later
                </Button>
                <Button type="button" size="sm" variant="text" onClick={onNever} disabled={phase === "working"}>
                  Don&apos;t ask again
                </Button>
              </>
            )}
          </div>
        </>
      )}
    </section>
  );
}

/** Should the sheet start its check now. A hidden chat makes no request and no write. */
export function mayCheck(f: { ownChat: boolean; visible: boolean; hasMessages: boolean; streaming: boolean; decided: boolean }): boolean {
  return f.ownChat && f.visible && f.hasMessages && !f.streaming && !f.decided;
}

/**
 * Save a choice, then act. `onSaved` runs only after a stored result. On a
 * failure `onFailed` runs and the sheet stays open.
 */
export async function saveChoice(
  write: (patch: PromptState) => Promise<boolean>,
  patch: PromptState,
  then: { onSaved: () => void; onFailed: () => void },
): Promise<void> {
  if (await write(patch).catch(() => false)) then.onSaved();
  else then.onFailed();
}

/** Close the sheet, then tell the caller so it can move the focus. */
export function closeAndNotify(hide: () => void, onClosed?: () => void): void {
  hide();
  onClosed?.();
}

/** The reads of `checkDesk`. The sheet passes the real ones, and a test passes fakes. */
export interface DeskCheck {
  /** The signed-in address, or null while the session loads. */
  email: string | null;
  ownChat: boolean;
  messageCount: number;
  support: PushSupport;
  store: DeskStore | null;
  permission: () => NotificationPermission | "unsupported";
  fetchKey: () => Promise<KeyAnswer>;
  /** The member's `push_prompt` state, or null when the read failed. */
  loadState: () => Promise<PromptState | null>;
  endpoint: () => Promise<string | null>;
  registered: (endpoint: string) => Promise<boolean>;
  now: () => Date;
}

/** `show` the card, `hide` it for this mount, or `wait` and check again later. */
export type DeskVerdict = "show" | "hide" | "wait";

/**
 * The desktop card's check (PUSH-ASK, §10.5 item 2). The local reads come
 * first, so a browser that asked today, or that refused the permission,
 * makes no request. Then the flag (`interrupts`), the stored state and the
 * row of THIS account on THIS browser. `shouldShowDeskCard` decides.
 */
export async function checkDesk(c: DeskCheck): Promise<DeskVerdict> {
  if (!c.email) return "wait";
  const base = {
    flag: true, phone: false, ownChat: c.ownChat, support: c.support, messageCount: c.messageCount,
    streaming: false,
  };
  const early = shouldShowDeskCard(
    { ...base, permission: c.permission(), registered: false, never: false, askedOn: deskAskedOn(c.store, c.email) },
    c.now(),
  );
  if (!early) return "hide";
  const key = await c.fetchKey();
  if (key.kind !== "key" || !key.interrupts) return "hide";
  const state = await c.loadState();
  if (!state) return "wait";
  const permission = c.permission();
  let registered = false;
  if (permission === "granted") {
    const endpoint = await c.endpoint();
    registered = endpoint ? await c.registered(endpoint) : false;
  }
  const show = shouldShowDeskCard(
    { ...base, permission, registered, never: state.never === true, askedOn: deskAskedOn(c.store, c.email) },
    c.now(),
  );
  return show ? "show" : "hide";
}

/**
 * Act on the desktop card's verdict. A card that shows marks today's ask for
 * this account first (`markDeskAsked`), then draws the `desk` kind.
 */
export function applyDeskVerdict(
  verdict: DeskVerdict,
  f: { email: string | null; store: DeskStore | null; now: Date; show: (kind: SheetKind) => void },
): void {
  if (verdict !== "show" || !f.email) return;
  markDeskAsked(f.store, f.email, f.now);
  f.show("desk");
}

export interface PushPromptSheetProps {
  /** The member's own assistant: `isOrchestrator && !isRoom`. */
  ownChat: boolean;
  messageCount: number;
  /** A run streams now. */
  streaming: boolean;
  /** The chat is on screen. The dock keeps a closed chat mounted. */
  visible?: boolean;
  /** Runs after the sheet closes, so the caller can move the focus. */
  onClosed?: () => void;
}

/** The note when a choice did not save. */
export const SAVE_FAILED = "Could not save your choice. Try again.";

export default function PushPromptSheet({ ownChat, messageCount, streaming, visible = true, onClosed }: PushPromptSheetProps) {
  const toast = useToast();
  const [kind, setKind] = useState<SheetKind | "none">("none");
  // PUSH-ASK: the desktop card asks once a day for EACH account of this
  // browser, so it needs the signed-in address. `useAccess` has a default
  // context, so a render with no provider reads null and the card waits.
  const email = useAccess().access.email || null;
  const [phase, setPhase] = useState<SheetPhase>("ask");
  const [note, setNote] = useState<string | null>(null);
  const [copy, setCopy] = useState<string | null>(null);
  // The check ran to its end. Without it, a re-render would check again.
  const decided = useRef(false);
  const stored = useRef<PromptState>({});
  const closeTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => () => {
    if (closeTimer.current) clearTimeout(closeTimer.current);
  }, []);

  /** Read, merge, then write: a PUT replaces the whole value of the key. */
  const write = useCallback(async (patch: PromptState): Promise<boolean> => {
    const prefs = await loadFeedPrefs();
    const base = prefs ? promptStateOf(prefs) : stored.current;
    const next = mergePromptState(base, patch);
    const saved = await saveFeedPref("push_prompt", next);
    if (!saved) return false;
    stored.current = promptStateOf(saved);
    return true;
  }, []);

  const hasMessages = messageCount > 0;
  useEffect(() => {
    if (!mayCheck({ ownChat, visible, hasMessages, streaming, decided: decided.current })) return;
    let cancelled = false;
    void (async () => {
      // The cheap local reads come first, so an unsupported browser makes no
      // request.
      const support = pushSupport();
      if (support === "unsupported") {
        decided.current = true;
        return;
      }
      if (!isPhoneNow()) {
        // PUSH-ASK: the desktop card. `checkDesk` holds every step.
        const store = typeof localStorage === "undefined" ? null : localStorage;
        const verdict = await checkDesk({
          email, ownChat, messageCount, support, store,
          permission: permissionState,
          fetchKey: fetchPublicKey,
          loadState: async () => {
            const prefs = await loadFeedPrefs();
            return prefs ? promptStateOf(prefs) : null;
          },
          endpoint: () => thisDeviceEndpoint(),
          registered: registeredHere,
          now: () => new Date(),
        });
        // "wait": the session or the prefs did not answer. The next run asks again.
        if (cancelled || verdict === "wait") return;
        decided.current = true;
        applyDeskVerdict(verdict, { email, store, now: new Date(), show: setKind });
        return;
      }
      const key = await fetchPublicKey();
      if (cancelled) return;
      if (key.kind !== "key" || !key.prompt) {
        decided.current = true;
        return;
      }
      const prefs = await loadFeedPrefs();
      // A failed read draws no guess. The next mount tries again.
      if (cancelled || !prefs) return;
      const state = promptStateOf(prefs);
      const permission = permissionState();
      let registered = false;
      if (support === "supported" && permission === "granted") {
        const endpoint = await thisDeviceEndpoint();
        registered = endpoint ? await registeredHere(endpoint) : false;
        if (cancelled) return;
      }
      const now = new Date();
      const verdict = shouldShowPushPrompt(
        { flag: true, phone: true, ownChat, support, permission, registered, messageCount, streaming: false, state },
        now,
      );
      decided.current = true;
      if (verdict === "none") return;
      stored.current = state;
      setKind(verdict);
      // The sheet shows once for each 24 hours. A refusal's steps show once.
      void write({
        last_shown_at: now.toISOString(),
        ...(verdict === "denied" ? { denied_seen_at: now.toISOString() } : {}),
      });
    })().catch(() => undefined);
    return () => {
      cancelled = true;
    };
    // `messageCount` is read when the effect runs. Only the edges re-run it.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ownChat, visible, hasMessages, streaming, write, email]);

  const onClosedRef = useRef(onClosed);
  onClosedRef.current = onClosed;
  const close = useCallback(() => {
    closeAndNotify(() => setKind("none"), onClosedRef.current);
  }, []);

  function onTurnOn() {
    // FIRST: the tap must still count when the browser asks.
    const run = enablePush(otherAccountsStay);
    setPhase("working");
    setNote(null);
    setCopy(null);
    void run.then(
      (res) => {
        if (res.ok) {
          setPhase("on");
          closeTimer.current = setTimeout(close, ON_SHOWN_MS);
          return;
        }
        setPhase("ask");
        if (res.reason === "denied" && kind === "desk") {
          // A desktop has no phone steps: the message names the site settings.
          setNote(res.message);
        } else if (res.reason === "denied") {
          setKind("denied");
          void write({ denied_seen_at: new Date().toISOString() });
        } else if (res.reason !== "dismissed") {
          setNote(res.message);
          setCopy(res.copy ?? null);
        }
      },
      () => {
        setPhase("ask");
        setNote(`${productName()} could not turn on notifications. Reload the page, then turn them on again.`);
      },
    );
  }

  async function onLater() {
    setNote(null);
    setCopy(null);
    await saveChoice(write, { snoozed_until: snoozeUntil(new Date()) }, {
      onSaved: close,
      onFailed: () => setNote(SAVE_FAILED),
    });
  }

  async function onNever() {
    setNote(null);
    setCopy(null);
    await saveChoice(write, { never: true }, {
      onFailed: () => setNote(SAVE_FAILED),
      onSaved: () => {
        close();
        toast.show({
          key: "push-prompt-never",
          variant: "success",
          title: "We will not ask again",
          description: `To turn on notifications later, open ${SETTINGS_PATH}.`,
          action: {
            label: "Undo",
            onClick: () => {
              void saveChoice(write, { never: false }, {
                onSaved: () => undefined,
                onFailed: () => toast.show({ key: "push-prompt-undo", variant: "error", title: SAVE_FAILED }),
              });
            },
          },
        });
      },
    });
  }

  if (kind === "none") return null;
  return (
    <PushPromptPanel
      kind={kind}
      phase={phase}
      note={note}
      copy={copy}
      onTurnOn={onTurnOn}
      onLater={onLater}
      onNever={onNever}
      onClose={close}
    />
  );
}
