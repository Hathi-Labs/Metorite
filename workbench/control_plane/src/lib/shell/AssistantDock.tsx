"use client";

/**
 * THE one assistant (D99, `navigation_shell.md` §7.1, NS-6 slice 6b, flag
 * `NEXT_PUBLIC_SHELL_CHAT`). This is "the one dock" of `seams.test.ts`: the
 * only file in `src/lib/shell/` that mounts `AgentChat`.
 *
 * **One element, two forms.** `dock` is a panel at the right of the page.
 * `full` covers the page column, with the session list at the left and the
 * chat's files at the right. The element changes its classes, not its
 * place in the tree, so `AgentChat` never remounts on a switch: a running
 * reply, the draft and the scroll stay. On a phone it is a full-height sheet
 * that ends at the bottom bar's top edge (MOB-9), so the tabs stay in reach.
 *
 * **The peek strip** (CF-1, `chat_first_surface.md` §4.1, flag
 * `NEXT_PUBLIC_CHAT_FIRST`). On a phone the sheet can drop to a 56 px strip
 * above the bottom nav: the chevron, a drag down on the handle, a pill link,
 * or a delegation that moves the page. A tap on the strip opens the sheet.
 * The strip is the same element, and the chat stays laid out under it,
 * hidden and inert, so the scroll and the draft stay.
 *
 * **The motion** (owner, 2026-10-14). The panel opens and closes as the left
 * sidebar folds: the same tokens, from the right, and the page reflows
 * beside it (`lib/panelMotion.ts`). The switch to the full view and back is a
 * view transition: the panel's edge glides, and the two forms cross-fade. A
 * closed panel stays mounted, so a close never cuts a live run. Focus goes to
 * the composer on an open, and back to the opener or the toggle on a close.
 *
 * **Sessions, as Claude Code keeps them** (owner, 2026-10-12). One list:
 * start a new chat, reopen one, rename it, archive it. The side panel and
 * the phone open the list on demand. The full view shows it as a column.
 * An archived chat keeps its files, and it waits under "Archived chats".
 *
 * **One agent.** A new chat goes to `orchestrator`. An old chat opens with
 * the agent it recorded, so a specialist chat from before D99 still opens.
 *
 * **The context.** Each turn carries `ASSISTANT_PERSONA` and the page's
 * context (`surfaceContext`): the app in view and its facts. The member sets
 * nothing (owner, 2026-10-12).
 *
 * **The app switch** (owner, 2026-10-12). When the live run of the open chat
 * calls the specialist of another app the member holds, the page moves to
 * that app, once per run and per app. Only beside the side panel, and with
 * no toast (owner, 2026-11-01, `runMovesPage`): the full view and a phone
 * keep the chat as it is, since the chat reaches the whole app from there.
 *
 * Fences (R7): `assistant.test.ts`, `chatHistory.test.ts`, `seams.test.ts`.
 */

import { usePathname, useRouter } from "next/navigation";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { useSession } from "next-auth/react";

import { AppHeading } from "@/components/AppTopBar";
import { useAccess } from "@/components/AccessProvider";
import AgentChat from "@/components/AgentChat";
import ArtifactSidebar, { type FileEntry } from "@/components/ArtifactSidebar";
import ArtifactViewerModal from "@/components/ArtifactViewerModal";
import Icon from "@/components/Icon";
import { useSteadyRunView } from "@/components/RunStatusRow";
import Button from "@/components/ui/Button";
import { PillNavigateContext } from "@/components/ui/EntityPill";
import { Input } from "@/components/ui/Input";
import type { ArtifactEntry } from "@/hooks/useAgentChat";
import { useThreadNeedsInput } from "@/hooks/useActiveSessions";
import { useChatMemories } from "@/hooks/useChatMemories";
import { useChatScope, useRestoredSessionGuard } from "@/hooks/useChatSessions";
import { useAgentEvents } from "@/lib/agentEvents";
import { getSessionState, subscribeSession } from "@/lib/chatStore";
import { visibleSections } from "@/lib/nav";
import {
  formDurationMs,
  isMoving,
  isShown,
  morphAskBox,
  pickFocusReturn,
  swapPanelForm,
  usePanelPhase,
  type PanelForm,
} from "@/lib/panelMotion";
import { SidePanelFitContext } from "@/lib/sidePanelFit";
import { GenUiPanelHostContext } from "@/lib/genUiPanel";
import SidePanelEditor, { TIGHT_MIN_WIDTH } from "@/components/SidePanelEditor";
import { subscribe as subscribeSidePanel, hostSignature } from "@/lib/sidePanelStore";
import {
  MadeChats,
  NO_PICK,
  carriedText,
  chatToShow,
  findSession,
  recoverRefused,
  recoveredNotice,
  startFresh,
  type RailPick,
} from "@/lib/railSessions";
import { CHAT_GONE_NOTICE } from "@/lib/runActivity";
import { IDLE_RUN, runViewText, type RunStatus } from "@/lib/runStatus";
import { requestContinue, type ContinueOpened } from "@/lib/chatContinue";
import { MOVE_COPY, moveCopy, type MoveVia } from "@/lib/chatMove";
import {
  boundChatScope,
  addBuildThread,
  buildThreadIds,
  buildThreadsOf,
  createSession,
  deleteSession,
  enrichSession,
  fetchAndMergeSessionsFromDb,
  getSessions,
  renameSession,
  setSessionArchived,
  setSessionPinned,
  setSessionTopic,
  upsertSession,
  type ChatSession,
  type SessionTopic,
} from "@/lib/sessions";

import { requestBrief } from "./briefTurn";
import { claimHello, opensHello, requestHello, takeBeforeHello } from "./buddyHello";
import GuideOffer from "./GuideOffer";
import { offerGuide, startGuide, useGuideAllowed } from "./guide";
import { chatFirstOn } from "./chatFlag";
import { sheetBackLabel } from "./sheetBack";
import SheetBackRow from "./SheetBackRow";
import { sheetBackOn } from "./sheetBackFlag";
import {
  REMINDER_HOLD_MS,
  claimReminderOpen,
  isOpenFailure,
  noteReminder,
  openFailureWords,
  opensReminder,
  reminderFactsShown,
  requestReminderOpen,
  useKnownReminder,
} from "./reminderOpen";
import {
  markBuddyHello,
  markChatFirstMessage,
  setHelloPending,
  useChatMoveOfferOn,
  useChatMoveOn,
  useChatPinOn,
  useChatTopicsOn,
} from "./shellPrefs";
import TopicChip from "./TopicChip";
import { chipLabel, topicMenuIsOpen, topicMoveFailed } from "./chatTopics";
import {
  dockFloats,
  dockFoldsNav,
  ASSISTANT_AGENT,
  ASSISTANT_NAME,
  ASSISTANT_PERSONA,
  CHAT_FIRST_PERSONA_LINE,
  GUIDE_PERSONA_LINE,
  BRIEF_HOLD_MS,
  DOCK_MAX,
  DOCK_MIN,
  briefAskedToday,
  assistantState,
  closeAssistant,
  holdsForBrief,
  consumeAsk,
  consumeDraft,
  consumeHello,
  draftFor,
  consumeReminder,
  assistantCovers,
  effectiveMode,
  focusAssistant,
  markBriefAsked,
  guideAct,
  navigateAct,
  onChatLink,
  runMovesPage,
  onPageChange,
  openAssistant,
  paneAt,
  publishAssistantFacts,
  raiseOnNeed,
  setAssistantMode,
  setAssistantSession,
  setDockWidth,
  barMayJoin,
  joinOnlyTakes,
  stripText,
  surfaceContext,
  switchTarget,
  useAssistant,
  useCurrentFacts,
  useViewportWidth,
  wantsBrief,
  type AssistantFacts,
  type AssistantMode,
} from "./assistant";
import { surfaceOfTurn } from "./surface";
import { chatFilesHref, isPinned, isQuietItemChat, mergeFileEntry, sessionTitle } from "./chatHistory";
import { SessionPicker } from "./SessionPicker";
import { buildTitle, pickBuildThread, visibleSessions } from "./buildThreads";
import { ContinuedMark } from "./ContinuedMark";
import { PausedRow, under, usePauseMenu } from "./NudgePause";
import { PAUSE_HEADING } from "./pauseRules";
import { useDocumentLook } from "@/lib/theme/glassTokens";
import { useOptionalSidebarFold } from "@/components/SidebarFold";
import { LAYER_CLASS } from "@/lib/layers";

/** The gap round a glass card on the grouped frame: `FULL_MAIN`'s 8 px margins. */
const GLASS_CARD_INSET = 8;

/** How long a first visit waits for the server's list before it starts a chat. */
const MERGE_WAIT_MS = 3_000;
/** How many times, 50 ms apart, an open tries to put the cursor in the composer. */
const COMPOSER_FOCUS_TRIES = 40;

// ── The chat to show ─────────────────────────────────────────────────────────

/**
 * Which chat the assistant shows, and the recovery when the server refuses a
 * restored one. The store's `sessionId` is the one answer. This hook fills it
 * when it is empty: the newest chat of the one agent while it is recent, else
 * a new chat (`startsFresh`). `freshSeq` asks for a new chat.
 *
 * With the chat-first flag on, a phone's fresh chat asks the server for the
 * day's brief as its first turn (WS-62 CF-5, §4.6). `briefHold` names the
 * chat whose ask is out, and the dock mounts that chat only after the
 * answer, so the chat's first load reads the brief row.
 */
/**
 * CO-19a: the seq of a moved message counts up from here, so it never meets
 * the seq of an ask of the store (`AssistantAsk.seq` counts up from 1).
 */
const MOVED_SEQ_BASE = 1_000_000_000;

/** CO-19a: a message that moves to a new chat, sent there once through `autoSend`. */
interface MovedSend {
  seq: number;
  sessionId: string;
  text: string;
  typed: boolean;
  files: readonly File[];
}

function useAssistantChat(open: boolean, surface: { phone: boolean; chatFirst: boolean }) {
  const st = useAssistant();
  const scope = useChatScope();
  const [sessions, setSessions] = useState<ChatSession[]>([]);
  const [restoredId, setRestoredId] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [recoveredInput, setRecoveredInput] = useState<string | undefined>();
  // A list: a second move before the first one sent must not drop its words.
  const [movedList, setMoved] = useState<readonly MovedSend[]>([]);
  const movedSeq = useRef(MOVED_SEQ_BASE);
  const [briefHold, setBriefHold] = useState<string | null>(null);
  // From 0, not from the store: a `/chat?do=new-chat` that asked for a new
  // chat before this mounted must still be honoured (review of 2026-10-12).
  const handledFresh = useRef(0);
  // The chats this page made. A second tab of the member shares the stored
  // list and can drop one in a racing save, so this page puts it back
  // (`MadeChats.keep`). Without it the chat has no row, and the panel waits.
  const madeHere = useRef(new MadeChats());
  // Each look also keeps the newest stored copy of this page's chats, so a
  // put-back has their latest title and count (task 2459).
  const refresh = useCallback(() => {
    const list = getSessions();
    madeHere.current.note(list);
    setSessions(list);
  }, []);
  // The newest chat this page made, for the render. A full storage can refuse
  // the list write, and then `sessions` never holds the chat. The dock shows
  // this object and never waits for storage (production bug, 2026-11-06).
  const [lastMade, setLastMade] = useState<ChatSession | null>(null);
  const makeFresh = useCallback(() => {
    const pick = startFresh(ASSISTANT_AGENT);
    madeHere.current.set(pick.session.id, { ...pick.session });
    setLastMade({ ...pick.session });
    return pick;
  }, []);
  const keepMine = useCallback((id: string) => madeHere.current.keep(id), []);

  /* eslint-disable react-hooks/set-state-in-effect */
  // A new member or org: nothing carries over. Only a real change counts. In
  // development React runs this effect two times on a mount, and a reset on
  // the second run forgot the chat that the effect below made (task 2459).
  useEffect(() => {
    if (madeHere.current.bind(scope)) {
      setRestoredId(null);
      setNotice(null);
      setLastMade(null);
    }
    refresh();
  }, [scope, refresh]);

  // The server's list, each time the assistant opens.
  useEffect(() => {
    if (!scope || !open) return;
    let cancelled = false;
    fetchAndMergeSessionsFromDb()
      .then((merged) => {
        if (cancelled) return;
        madeHere.current.note(merged);
        setSessions(merged);
      })
      .catch(() => {});
    return () => { cancelled = true; };
  }, [scope, open]);

  // Fill an empty choice, or honour a request for a new chat.
  useEffect(() => {
    if (!scope || !open) return;
    if (st.freshSeq !== handledFresh.current) {
      handledFresh.current = st.freshSeq;
      const pick = makeFresh();
      // STU-CF-R2: a new chat while the IDE builds an app is another build thread of that app.
      if (st.build) addBuildThread(st.build.pkg, pick.activeId);
      setRestoredId(null);
      setNotice(null);
      setAssistantSession(pick.activeId);
      refresh();
      return;
    }
    if (st.sessionId) return;
    let cancelled = false;
    const choose = () => {
      if (cancelled) return;
      // STU-CF-R2: while the IDE builds an app, the dock shows ONE build thread of that app, the
      // newest, with no age rule. The first open makes it. A regular chat is never chosen.
      if (st.build) {
        const mine = pickBuildThread(getSessions(), buildThreadsOf(st.build.pkg));
        if (mine) {
          setRestoredId(null);
          setAssistantSession(mine.id);
        } else {
          const made = makeFresh();
          addBuildThread(st.build.pkg, made.activeId);
          setRestoredId(null);
          setAssistantSession(made.activeId);
        }
        refresh();
        return;
      }
      // The newest of the member's own private chats with the one agent. A
      // room or an archived chat is never chosen for them (`barMayJoin`).
      // A build thread of a Studio app is never chosen here (STU-CF-R2), and
      // neither is an item chat that the member did not write in (NDG-3).
      const buildIds = buildThreadIds();
      const last = getSessions()
        .filter((s) => s.agentName === ASSISTANT_AGENT && !s.archivedAt && s.isOwner !== false && (s.participantCount ?? 0) <= 1 && !buildIds.has(s.id) && !isQuietItemChat(s))
        .sort((a, b) => (Date.parse(b.updatedAt) || 0) - (Date.parse(a.updatedAt) || 0))[0];
      if (last && barMayJoin(last, Date.now())) {
        setRestoredId(last.id);
        setAssistantSession(last.id);
      } else {
        setRestoredId(null);
        setAssistantSession(makeFresh().activeId);
      }
      refresh();
    };
    if (getSessions().length > 0) {
      choose();
    } else {
      // A first visit on this browser waits a little for the server's list,
      // so it does not start an empty chat while the member has chats.
      const timer = setTimeout(choose, MERGE_WAIT_MS);
      fetchAndMergeSessionsFromDb().then(choose, choose).finally(() => clearTimeout(timer));
    }
    return () => { cancelled = true; };
  }, [scope, open, st.sessionId, st.freshSeq, st.build, refresh]);

  // Keep this page's own chat in the stored list (see `madeHere`). A save
  // from another tab can drop it at any time, so the storage event asks for
  // a fresh look, and every look puts the chat back.
  useEffect(() => {
    if (!scope || !open) return;
    const onStorage = (e: StorageEvent) => {
      if (e.key === null || e.key.endsWith("::sessions")) refresh();
    };
    window.addEventListener("storage", onStorage);
    return () => window.removeEventListener("storage", onStorage);
  }, [scope, open, refresh]);
  useEffect(() => {
    if (!scope || !open || !st.sessionId || sessions.some((s) => s.id === st.sessionId)) return;
    if (keepMine(st.sessionId)) refresh();
  }, [scope, open, st.sessionId, sessions, keepMine, refresh]);

  // The bar's words join the open chat only while it is recent. Each ask is
  // decided once, and `AgentChat` gets the words only for the chat the
  // decision named, so an old chat never sends them before the switch.
  const [decided, setDecided] = useState<{ seq: number; sessionId: string } | null>(null);
  useEffect(() => {
    const ask = st.ask;
    if (!open || !ask || !st.sessionId || decided?.seq === ask.seq) return;
    // A fresh open with words ("Yes, start" in the empty chat) changes the
    // chat in the effect above, in this same pass. This render still names
    // the old chat. A decision for it is lost when the new chat mounts, so
    // the next render decides (owner report, 2026-10-26).
    if (assistantState().sessionId !== st.sessionId) return;
    // A chat this page made counts, also when a full storage lost its row.
    const cur = getSessions().find((s) => s.id === st.sessionId) ?? madeHere.current.get(st.sessionId);
    // STU-B2c-2c fix round 1: the answer of an approval card goes into the
    // card's own chat or into no chat. It never opens a fresh chat, because a
    // new chat lacks the turn that asked. The card then says that the words
    // did not reach the chat.
    if (ask.joinOnly) {
      if (joinOnlyTakes(cur)) setDecided({ seq: ask.seq, sessionId: st.sessionId });
      else consumeAsk(ask.seq, "lost");
      return;
    }
    // An empty chat of the member's own takes the words. Any other chat
    // takes them only if the bar may join it: never a room, never an
    // archived chat, never a stale one.
    const ownEmpty = cur && !cur.messageCount && !cur.archivedAt && cur.isOwner !== false;
    // Asked while the member watched this chat: it goes in, however old the
    // chat is. Never into a room or an archived chat, for the reason above.
    const onScreen = Boolean(
      ask.join && cur && !cur.archivedAt && cur.isOwner !== false && (cur.participantCount ?? 0) <= 1,
    );
    if (!ownEmpty && !onScreen && !barMayJoin(cur, Date.now())) {
      openAssistant({ fresh: true });
      return;
    }
    setDecided({ seq: ask.seq, sessionId: st.sessionId });
  }, [open, st.ask, st.sessionId, decided]);

  // A link named a chat this browser has not seen: look for it once.
  useEffect(() => {
    const id = st.sessionId;
    if (!scope || !open || !id || getSessions().some((s) => s.id === id)) return;
    // This page made the chat. The server may not list it yet, and a full
    // storage may not hold it, so a look would only find "gone" by mistake.
    if (madeHere.current.has(id)) return;
    let cancelled = false;
    void findSession(id).then((found) => {
      if (cancelled) return;
      if (found) {
        refresh();
        return;
      }
      setNotice(CHAT_GONE_NOTICE);
      setAssistantSession(null);
    });
    return () => { cancelled = true; };
  }, [scope, open, st.sessionId, refresh]);

  const activeIdForBrief = st.sessionId ?? "";
  const activeCount = chatToShow(sessions, activeIdForBrief, lastMade)?.messageCount;

  // A reminder link (WS-66 RM-4, §5.7). `/chat?reminder=<id>` asked for a
  // fresh chat AND the reminder, so the open waits until the effect above
  // made that chat: the two fresh counts agree. Then it asks the server
  // once (`claimReminderOpen`). The server opens the reminder and writes
  // the first row (D-PM-39). The chat holds as for the brief, with the same
  // cap, so its first load reads the row. This effect comes before the
  // brief's, so the brief never lands in a reminder's chat.
  const [reminderChat, setReminderChat] = useState<{ sessionId: string; reminderId: string; facts: AssistantFacts } | null>(null);
  useLayoutEffect(() => {
    const reminderId = st.reminder;
    if (!scope || !open || !reminderId || !activeIdForBrief || activeCount === undefined) return;
    // A build thread opens with no reminder, no hello and no brief (STU-CF-R2).
    if (st.build) return;
    if (handledFresh.current !== st.freshSeq) return;
    const id = activeIdForBrief;
    consumeReminder();
    if (!claimReminderOpen(id, reminderId)) return;
    setBriefHold(id);
    let released = false;
    const release = () => {
      if (released) return;
      released = true;
      setBriefHold((held) => (held === id ? null : held));
      refresh();
    };
    // The hold lasts until the open settles. The BFF stops at 15 s, so this
    // backstop never ends the hold before the answer: a late first row still
    // shows, because the chat reads its thread once per chat.
    const timer = setTimeout(release, REMINDER_HOLD_MS);
    void requestReminderOpen(id, reminderId)
      .then((opened) => {
        if (!opened) return;
        if (isOpenFailure(opened)) {
          setNotice(openFailureWords(opened));
          return;
        }
        noteReminder(opened.reminder, "open");
        // The chat takes the reminder's name: "Reminder · Get a haircut".
        enrichSession(id, {
          title: opened.context.label || undefined,
          messageCount: 1,
          lastPreview: opened.preview,
        });
        setReminderChat({ sessionId: id, reminderId: opened.reminder.id, facts: opened.context });
      })
      .finally(() => {
        clearTimeout(timer);
        release();
      });
  }, [scope, open, st.build, st.reminder, st.freshSeq, activeIdForBrief, activeCount, refresh]);

  // The hello (WS-BUD BUD-1, D177). The landing asked for a fresh chat AND
  // the hello, so the open waits until that chat exists: the two fresh counts
  // agree. Then it asks the server once (`claimHello`). The server claims the
  // stamp first and writes the row only when it won, so a second tab gets a
  // 204 and an ordinary empty chat. The hold works as for the reminder, so
  // the chat's first load reads the row. This effect comes before the
  // brief's: the brief never lands in the hello's chat.
  useLayoutEffect(() => {
    if (!scope || !open || !st.hello || !activeIdForBrief || activeCount === undefined) return;
    if (st.build) return;
    if (handledFresh.current !== st.freshSeq) return;
    const id = activeIdForBrief;
    consumeHello();
    if (!claimHello(id)) {
      setHelloPending(false);
      return;
    }
    setBriefHold(id);
    let released = false;
    const release = () => {
      if (released) return;
      released = true;
      setBriefHold((held) => (held === id ? null : held));
      refresh();
    };
    const timer = setTimeout(release, REMINDER_HOLD_MS);
    // A hello that leaves no row puts the panel back as the landing found it
    // (BUD-1): closed, on the chat it showed before, and with no empty chat
    // of its own left in the list.
    const undoHello = (helloId: string) => {
      const prior = takeBeforeHello();
      const own = getSessions().find((s) => s.id === helloId);
      closeAssistant();
      madeHere.current.delete(helloId);
      setLastMade((made) => (made?.id === helloId ? null : made));
      if (assistantState().sessionId === helloId) setAssistantSession(prior);
      if (own && !own.messageCount && !own.hasUserMessage) deleteSession(helloId);
      refresh();
    };
    void requestHello(id)
      .then((posted) => {
        if (!posted) {
          // The hello left no row: no open panel and no empty chat stays.
          // A late answer, after the hold ended, leaves a panel the member
          // may already use, so it is left as it is.
          if (!released) undoHello(id);
          return;
        }
        markBuddyHello();
        keepMine(id);
        enrichSession(id, { title: posted.title, messageCount: 1, lastPreview: posted.preview });
      })
      .finally(() => {
        clearTimeout(timer);
        setHelloPending(false);
        release();
      });
  }, [scope, open, st.build, st.hello, st.freshSeq, activeIdForBrief, activeCount, refresh, keepMine]);

  // The brief as the first turn (CF-5). Asked once per page per day, and
  // only through the rule. The server decides whether a brief exists and
  // writes the row (D-PM-39); a 204 or a fault opens the chat empty.
  // A layout effect, so the hold is set before the paint that would mount
  // the chat, and the chat's first load reads the row. The hold ends when
  // the route answers, or after BRIEF_HOLD_MS, whichever comes first
  // (review of #1216): a slow feed never holds the composer.
  // A chat that a reminder opens, or will open, gets no brief (RM-4).
  useLayoutEffect(() => {
    if (!scope || !open || !activeIdForBrief || activeCount === undefined) return;
    if (st.build) return;
    if (st.reminder || opensReminder(activeIdForBrief)) return;
    // CO-19a: a moved message is the first turn of its new chat, not a brief.
    if (movedList.some((m) => m.sessionId === activeIdForBrief)) return;
    // The hello takes the brief's place on its visit (BUD-1).
    if (st.hello || opensHello(activeIdForBrief)) return;
    if (!wantsBrief({
      chatFirst: surface.chatFirst, phone: surface.phone,
      messageCount: activeCount, askedFor: briefAskedToday(),
    })) return;
    markBriefAsked();
    const id = activeIdForBrief;
    setBriefHold(id);
    let released = false;
    const release = () => {
      if (released) return;
      released = true;
      setBriefHold((held) => (held === id ? null : held));
      refresh();
    };
    const timer = setTimeout(release, BRIEF_HOLD_MS);
    void requestBrief(id)
      .then((posted) => {
        // The brief names the chat: "Your day, Thu 22 Oct", the lead's first
        // sentence. Without it, the first pill tapped became the title.
        if (posted) {
          enrichSession(id, {
            title: posted.preview.split(". ")[0].trim() || undefined,
            messageCount: 1,
            lastPreview: posted.preview,
          });
        }
      })
      .finally(() => {
        clearTimeout(timer);
        release();
      });
  }, [scope, open, st.build, st.reminder, st.hello, activeIdForBrief, activeCount, surface.chatFirst, surface.phone, refresh, movedList]);
  /* eslint-enable react-hooks/set-state-in-effect */

  // The reminder's context block (RM-4, §5.7 item 4). While its chat is on
  // screen, the dock publishes the facts that the server built, so a typed
  // answer reaches the model with the reminder. They leave when the member
  // opens another chat or closes the assistant, and when a chip closes the
  // reminder (`reminderFactsShown`). Undo brings them back.
  const knownForFacts = useKnownReminder(reminderChat?.reminderId ?? "");
  const factsOn = reminderFactsShown(knownForFacts);
  const activeIdForFacts = st.sessionId ?? "";
  useEffect(() => {
    if (!open || !reminderChat || reminderChat.sessionId !== activeIdForFacts || !factsOn) return;
    return publishAssistantFacts(reminderChat.facts);
  }, [open, reminderChat, activeIdForFacts, factsOn]);

  const activeId = st.sessionId ?? "";
  const recover = useCallback(
    (refusedId: string, pendingText?: string): boolean => {
      const pick: RailPick = activeId ? { activeId, restoredId } : NO_PICK;
      const next = recoverRefused(pick, refusedId, ASSISTANT_AGENT);
      if (!next) return false;
      const carried = carriedText(refusedId, pendingText);
      setRestoredId(null);
      setAssistantSession(next.activeId);
      setRecoveredInput(carried);
      setNotice(recoveredNotice(carried));
      refresh();
      return true;
    },
    [activeId, restoredId, refresh],
  );
  const onSessionRefused = useRestoredSessionGuard(activeId, restoredId, recover);

  // The stored row, or the chat this page made when storage lost it.
  const active = useMemo(
    () => chatToShow(sessions, activeId, lastMade),
    [sessions, activeId, lastMade],
  );

  const sendable =
    st.ask && decided?.seq === st.ask.seq && decided.sessionId === activeId ? st.ask : null;

  // CO-19a (`chat_organization.md` §7.4): move the member's words and files to
  // a new chat. The ONE continue route makes the chat in move mode and carries
  // nothing. The dock opens it, as WT-2 does, and the new chat sends the words
  // once through `autoSend`. The old chat is not touched, so a reply that runs
  // there runs on: its stream writes to `chatStore`, which outlives the mount.
  const moveToNewChat = useCallback(
    async ({ via, ...move }: { text: string; files: File[]; typed: boolean; via?: MoveVia }): Promise<string | undefined> => {
      if (!activeId) return MOVE_COPY.retry;
      // CO-19b: `via` is a code only (`MOVE_VIA`), for the `chat.moved` log line.
      const opened = await requestContinue(activeId, fetch, { mode: "move", via });
      if (!opened.ok) return moveCopy(opened.status);
      upsertSession({ ...createSession(ASSISTANT_AGENT), id: opened.sessionId });
      setRestoredId(null);
      setNotice(null);
      movedSeq.current += 1;
      const next: MovedSend = { seq: movedSeq.current, sessionId: opened.sessionId, ...move };
      setMoved((list) => [...list, next]);
      setAssistantSession(opened.sessionId);
      refresh();
      // CO-13: the server's list holds the link, so the mark shows at once.
      void fetchAndMergeSessionsFromDb()
        .then((merged) => {
          madeHere.current.note(merged);
          setSessions(merged);
        })
        .catch(() => {});
      return undefined;
    },
    [activeId, refresh],
  );

  // STU-CF-R2: the list that the picker shows. A build lists the threads of its app only, and the
  // regular list holds no build thread.
  const shownSessions = useMemo(
    () => visibleSessions(sessions, st.build, {
      of: st.build ? buildThreadsOf(st.build.pkg) : [],
      all: buildThreadIds(),
    }),
    // `sessions` changes with each look at storage, and a new thread lands in the same write.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [sessions, st.build],
  );

  return {
    sessions: shownSessions,
    build: st.build ?? null,
    active,
    activeId,
    /**
     * Whether the chat waits for the brief (CF-5): only while its ask is
     * out. The dock mounts it after the answer, so its first load reads the
     * brief row. Never a rule read at render time (review of #1216): a
     * clock read there could hold a chat that no effect would release.
     */
    briefPending: (s: ChatSession) => holdsForBrief(briefHold, s.id),
    sendable,
    /** CO-19a: the moved message, for its new chat only. */
    moved: movedList.find((m) => m.sessionId === activeId) ?? null,
    consumeMoved: (seq: number) => setMoved((list) => list.filter((m) => m.seq !== seq)),
    moveToNewChat,
    refresh,
    onSessionRefused,
    notice: notice ? { text: notice, onDismiss: () => setNotice(null) } : null,
    recoveredInput,
    consumeRecoveredInput: () => setRecoveredInput(undefined),
    /**
     * WT-2: open the fresh chat that the pill made. The server made the chat
     * and chose the words. They go into the composer through the same slot as
     * a recovered message, so nothing is sent: the member presses Send.
     */
    openContinued: (opened: ContinueOpened) => {
      upsertSession({ ...createSession(ASSISTANT_AGENT), id: opened.sessionId });
      setRestoredId(null);
      setNotice(null);
      setRecoveredInput(opened.text);
      setAssistantSession(opened.sessionId);
      refresh();
      // CO-13: the row made above holds no link. The server's list does, so
      // merge it now and the "Continued from" line shows at once. A failed
      // fetch stays silent, as in the effect above.
      void fetchAndMergeSessionsFromDb()
        .then((merged) => {
          madeHere.current.note(merged);
          setSessions(merged);
        })
        .catch(() => {});
    },
    /** Open a chat the member chose: a refusal of it is an error they see. */
    select: (id: string) => {
      setRestoredId(null);
      setNotice(null);
      setAssistantSession(id);
    },
    remove: (id: string) => {
      deleteSession(id);
      madeHere.current.delete(id);
      setLastMade((made) => (made?.id === id ? null : made));
      if (id === activeId) setAssistantSession(null);
      refresh();
    },
    rename: (id: string, title: string) => {
      if (renameSession(id, title)) refresh();
    },
    /**
     * Archive a chat, or restore it. Archiving the chat on screen opens a
     * new one, as Claude Code does, so the member never types into a chat
     * they just put away.
     */
    archive: (id: string, archived: boolean) => {
      if (!setSessionArchived(id, archived)) return;
      if (archived && id === activeId) openAssistant({ fresh: true });
      refresh();
    },
    /**
     * CO-11: pin a chat for this member, or unpin it. The list draws the
     * mark at once. A refusal of the server puts it back and draws again.
     */
    pin: (id: string, pinned: boolean) => {
      if (setSessionPinned(id, pinned, refresh)) refresh();
    },
    /**
     * CO-2b: move a chat into a topic for this member, or to "No topic". The
     * list draws the move at once. A refusal of the server, or a lost
     * connection, puts it back, and reads the topics again
     * (`topicMoveFailed`). The words go in the notice line of the chat, never
     * in a toast (owner, 2026-11-01), and only while that chat is on screen.
     */
    move: (id: string, topic: SessionTopic | null) => {
      const failed = () => {
        refresh();
        topicMoveFailed((words) => {
          if (assistantState().sessionId === id) setNotice(words);
        });
      };
      if (setSessionTopic(id, topic, failed)) refresh();
    },
    activity: (info: { firstUserMessage?: string; lastPreview?: string; messageCount: number }) => {
      if (!activeId) return;
      enrichSession(activeId, info);
      refresh();
      // CF-2: the member's first message retires the nudge, on the server,
      // for every device. Only a MEMBER turn counts (CF-5, review of #1216):
      // the day's brief is an agent turn that lands before they type.
      if (info.firstUserMessage && chatFirstOn()) void markChatFirstMessage(boundChatScope());
    },
  };
}

// ── The title ────────────────────────────────────────────────────────────────

function ChatTitle({ session, build }: { session: ChatSession | null; build?: string | null }) {
  const title = build ? buildTitle(build) : session ? sessionTitle(session) : ASSISTANT_NAME;
  return (
    // The full view covers the page, so its title is the heading of the page (QA-1).
    <AppHeading className="min-w-0 flex-1 truncate px-1 text-sm font-semibold text-foreground">
      <span title={title}>{title}</span>
    </AppHeading>
  );
}

/** A label of the chat's head row. It shows in a side panel of the default width (400 px), and hides below about 385 px. */
const WIDE_ROW_LABEL = "hidden @[22.5rem]:inline";
/** The same button with no label in the row: the padding of an icon button. */
const NARROW_ROW_BUTTON = "@max-[22.5rem]:px-1.5 glass:@max-[22.5rem]:px-1.5";

/**
 * The title as the chat switcher (owner, 2026-11-01): the chat's name with a
 * chevron, as ChatGPT and Claude draw it. A press opens the list of chats.
 * It says what it does, where a clock icon did not.
 */
function ChatSwitcher({
  session,
  open,
  onToggle,
  className = "",
  build,
}: {
  session: ChatSession | null;
  open: boolean;
  onToggle: () => void;
  className?: string;
  /** STU-CF-R2: the app that the dock builds. The header then reads "Building · name". */
  build?: string | null;
}) {
  const title = build ? buildTitle(build) : session ? sessionTitle(session) : ASSISTANT_NAME;
  return (
    <h2 className="min-w-0 flex-1">
      <Button
        variant="ghost"
        size="sm"
        layout="flex items-center"
        aria-label={open ? "Hide your chats" : `Your chats. This one: ${title}`}
        aria-expanded={open}
        title="Switch chat"
        data-chat-switcher=""
        onClick={onToggle}
        className={`max-w-full min-w-0 gap-1 px-2 text-sm font-semibold text-foreground ${className}`}
      >
        <span className="min-w-0 truncate text-foreground">{title}</span>
        <Icon
          name="ChevronDown"
          size={14}
          className={`shrink-0 text-muted-foreground tech-transition ${open ? "rotate-180" : ""}`}
        />
      </Button>
    </h2>
  );
}

// ── The panel's drag edge ────────────────────────────────────────────────────

function ResizeEdge({ width }: { width: number }) {
  const start = useRef<{ x: number; w: number } | null>(null);
  return (
    <div
      role="separator"
      aria-orientation="vertical"
      aria-label="Resize the assistant"
      aria-valuemin={DOCK_MIN}
      aria-valuemax={DOCK_MAX}
      aria-valuenow={width}
      tabIndex={0}
      onKeyDown={(e) => {
        if (e.key === "ArrowLeft") { e.preventDefault(); setDockWidth(width + 16); }
        if (e.key === "ArrowRight") { e.preventDefault(); setDockWidth(width - 16); }
      }}
      onPointerDown={(e) => {
        start.current = { x: e.clientX, w: width };
        (e.target as HTMLElement).setPointerCapture(e.pointerId);
      }}
      onPointerMove={(e) => {
        if (!start.current) return;
        // The panel is on the right, so a drag to the left widens it.
        setDockWidth(start.current.w + (start.current.x - e.clientX), false);
      }}
      onPointerUp={(e) => {
        if (!start.current) return;
        setDockWidth(start.current.w + (start.current.x - e.clientX), true);
        start.current = null;
      }}
      className="absolute inset-y-0 left-0 z-10 w-1 cursor-col-resize bg-transparent tech-transition hover:bg-primary/40 focus-visible:bg-primary/40 focus-visible:outline-none"
    />
  );
}

// ── The peek strip (CF-1) ────────────────────────────────────────────────────

/** The attribute on <html> that lifts the page and the toasts above the strip (globals.css). */
export const PEEK_ATTR = "data-assistant-peek";
/** A drag down on the sheet's handle longer than this drops it to the strip. */
export const PEEK_DRAG_PX = 48;

/** The run state of one chat, live. An empty id reads the idle state. */
function useChatRun(threadId: string): RunStatus {
  return useSyncExternalStore(
    (l) => (threadId ? subscribeSession(threadId, l) : () => {}),
    () => (threadId ? getSessionState(threadId).run ?? IDLE_RUN : IDLE_RUN),
    () => IDLE_RUN,
  );
}

/**
 * The strip's row: the mark, one line, the way up and the X. A tap anywhere
 * but the X opens the sheet. It mounts only while the strip shows, so its
 * clock and its watch on the card run only then.
 */
function PeekStrip({
  threadId,
  lastPreview,
  onOpen,
  onRaise,
}: {
  threadId: string;
  lastPreview: string | undefined;
  onOpen: () => void;
  onRaise: () => void;
}) {
  const run = useChatRun(threadId);
  // The status row's own view, with its no-flash rule, so the strip and the
  // chat say the same thing at the same moment.
  const view = useSteadyRunView(run);
  const line = stripText({ phase: run.phase, statusText: view ? runViewText(view) : null, lastPreview });

  // A card that waits for the member raises the sheet (WS-51 S2). The run
  // state of this tab and the server's shared list are the two existing
  // sources. Only a wait that BEGINS while the strip shows raises it.
  const serverNeeds = useThreadNeedsInput(threadId || null);
  const needsInput = serverNeeds || run.phase === "waiting_for_you" || run.phase === "parked";
  const wasNeeding = useRef(needsInput);
  useEffect(() => {
    const began = needsInput && !wasNeeding.current;
    wasNeeding.current = needsInput;
    if (began && raiseOnNeed({ phone: true, form: "peek", needsInput }) === "full") onRaise();
  }, [needsInput, onRaise]);

  const rowRef = useRef<HTMLDivElement>(null);
  // Focus was in the sheet, which is inert now. It goes to the way back up.
  useEffect(() => {
    const at = document.activeElement;
    if (!at || at === document.body || !at.isConnected || at.closest("[inert]")) {
      rowRef.current?.querySelector<HTMLElement>("[data-assistant-unpeek]")?.focus({ preventScroll: true });
    }
  }, []);

  return (
    <div
      ref={rowRef}
      data-assistant-strip=""
      onClick={onOpen}
      className="flex h-14 w-full cursor-pointer items-center gap-2 px-3"
    >
      <Icon name="Sparkles" size={18} className="shrink-0 text-primary" />
      <span data-assistant-strip-text="" className="min-w-0 flex-1 truncate text-sm text-foreground" title={line}>
        {line}
      </span>
      <Button
        data-assistant-unpeek=""
        variant="ghost"
        size="icon-sm"
        icon="ChevronUp"
        aria-label="Open the chat"
        title="Open"
        onClick={(e) => {
          e.stopPropagation();
          onOpen();
        }}
      />
      <Button
        variant="ghost"
        size="icon-sm"
        icon="X"
        aria-label={`Close ${ASSISTANT_NAME}`}
        title="Close"
        onClick={(e) => {
          e.stopPropagation();
          closeAssistant();
        }}
      />
    </div>
  );
}

/**
 * The sheet's drag handle, as the shell drawer draws it. A drag down longer
 * than `PEEK_DRAG_PX`, or a tap, drops the sheet to the strip. The header's
 * chevron is the way for a keyboard, so the handle stays out of the tab order.
 */
function SheetHandle({ onPeek }: { onPeek: () => void }) {
  const start = useRef<number | null>(null);
  const end = (y: number) => {
    if (start.current === null) return;
    const moved = y - start.current;
    start.current = null;
    // A tap, or a drag down. A drag up does nothing.
    if (moved > PEEK_DRAG_PX || Math.abs(moved) < 8) onPeek();
  };
  return (
    <div
      aria-hidden
      data-assistant-handle=""
      className="flex shrink-0 cursor-grab touch-none justify-center pt-2 pb-1"
      onPointerDown={(e) => {
        start.current = e.clientY;
        e.currentTarget.setPointerCapture?.(e.pointerId);
      }}
      onPointerUp={(e) => end(e.clientY)}
      onPointerCancel={() => {
        start.current = null;
      }}
    >
      <div className="w-10 h-1 rounded-full bg-muted-foreground/30" />
    </div>
  );
}

// ── The assistant ────────────────────────────────────────────────────────────

export default function AssistantDock({ phone = false }: { phone?: boolean }) {
  const st = useAssistant();
  // Mounted from the first open, then kept: a closed assistant keeps its
  // draft and its scroll for the next open.
  const [mounted, setMounted] = useState(false);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- latch on first open
    if (st.open) setMounted(true);
  }, [st.open]);
  if (!mounted) return null;
  return <AssistantSurface phone={phone} />;
}

function AssistantSurface({ phone }: { phone: boolean }) {
  const st = useAssistant();
  const vw = useViewportWidth();
  const form: AssistantMode = effectiveMode(st.mode, vw, phone);
  // Read once, as the other shell flags are. Off, a phone has no strip.
  const [chatFirst] = useState(() => chatFirstOn());
  // ONE-1d: the back row of the phone sheet. Read once, as the other shell flags are.
  const [sheetBack] = useState(() => sheetBackOn());
  // CO-11: the shell read says whether the member may pin a chat.
  const pinsOn = useChatPinOn();
  // CO-19a: the shell read says whether the chat may move a message to a new chat.
  const moveOn = useChatMoveOn();
  // CO-19b: the shell read says whether the chat shows the offer line of a new request.
  const moveOfferOn = useChatMoveOfferOn();
  // CO-2b: the shell read says whether the chats sort into topics.
  const topicsOn = useChatTopicsOn();
  // CO-2b: the phone's "…" control opens the topic menu, and the menu hangs
  // from that control. It opens FOR one chat (`topicMenuIsOpen`), so a
  // change of chat closes it, and it never opens again on its own.
  const [topicMenuFor, setTopicMenuFor] = useState<string | null>(null);
  const [topicAnchor, setTopicAnchor] = useState<HTMLElement | null>(null);
  const strip = phone && form === "peek";
  // Every desktop has the side panel. Below the floor it floats over the
  // page instead of sitting beside it (owner, 2026-10-14).
  const canDock = !phone;
  const floats = dockFloats(vw, phone);
  // A tight window gives the page its room: the side panel opens beside it,
  // and the app sidebar folds to its rail (owner, 2026-11-01). Once per
  // opening, so the member's own toggle wins after it.
  const fold = useOptionalSidebarFold();
  const docked = st.open && form === "dock" && !floats;
  useEffect(() => {
    if (docked && dockFoldsNav(vw, phone) && fold && !fold.collapsed) fold.foldForWork();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- only when the panel docks
  }, [docked]);
  const chat = useAssistantChat(st.open, { phone, chatFirst });
  const pathname = usePathname();
  const router = useRouter();
  const { access, loading } = useAccess();
  const sections = useMemo(
    () => visibleSections(loading ? null : access.features, access.is_admin),
    [loading, access.features, access.is_admin],
  );
  const here = paneAt(pathname, sections);
  const facts = useCurrentFacts();
  // ONE-1d: "← <app name>" over the phone sheet. Null draws nothing new.
  const backLabel = sheetBackLabel({ on: sheetBack, open: st.open, phone, chatFirst, form, here, facts });
  const { data: authSession } = useSession();
  const userId = authSession?.user?.email ?? null;
  const { memories: memoryObjs } = useChatMemories(userId);
  const memories = useMemo(() => memoryObjs.map((m) => m.memory).filter(Boolean), [memoryObjs]);
  const [listOpen, setListOpen] = useState(true);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [filesOpen, setFilesOpen] = useState(false);
  // The full view's chat draws its Share here: one header row (CO-0).
  const [headSlot, setHeadSlot] = useState<HTMLElement | null>(null);
  const [viewerEntry, setViewerEntry] = useState<FileEntry | null>(null);
  const [fileUpdates, setFileUpdates] = useState<FileEntry[]>([]);
  const rootRef = useRef<HTMLElement>(null);
  // The motion form: a phone draws the sheet or the strip.
  const motionForm: PanelForm = phone ? (form === "peek" ? "peek" : "sheet") : form;
  const { phase, settle } = usePanelPhase(st.open, formDurationMs(motionForm));
  const shown = isShown(phase);
  const moving = isMoving(phase);

  const active = chat.active;
  // CO-2b (review P2-1): a change of chat closes the topic menu. It takes no
  // focus as it closes, so the composer keeps the focus.
  const activeChatId = active?.id ?? null;
  useEffect(() => {
    setTopicMenuFor(null);
  }, [activeChatId]);
  const agent = active?.agentName ?? ASSISTANT_AGENT;
  const context = surfaceContext(here, facts);
  // WS-67 OA-7d: the app slug of the pane, sent as `surface` (a hint for the tool packs).
  const surface = surfaceOfTurn(here, facts);
  // WS-62 CF-3: the page line joins only with the chat-first flag on.
  // WS-OB GD-7: the guide line joins only when `guide` of the shell prefs is on.
  const guideOn = useGuideAllowed();
  const basePersona = chatFirstOn() ? `${ASSISTANT_PERSONA} ${CHAT_FIRST_PERSONA_LINE}` : ASSISTANT_PERSONA;
  const personaText = guideOn ? `${basePersona} ${GUIDE_PERSONA_LINE}` : basePersona;
  const persona = agent === ASSISTANT_AGENT ? `${personaText}\n\n${context}` : context;

  // A new chat's files start empty.
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- follows the chat
    setFileUpdates([]);
  }, [chat.activeId]);

  // The cursor goes to the composer each time the assistant is asked to open.
  // It waits for the panel to be on screen: a closed panel is inert. ⚠️
  // `preventScroll`: the panel moves in from the edge, and a plain focus
  // would scroll the page to the composer mid-way.
  // The first open loads the chat, so the composer can come late, or come
  // disabled. So the effect tries again for a short while. It stops once
  // the composer has focus, or once the member puts focus elsewhere in the
  // panel.
  useEffect(() => {
    if (!st.open || !shown) return;
    let tries = 0;
    const t = setInterval(() => {
      const root = rootRef.current;
      const box = root?.querySelector<HTMLTextAreaElement>("textarea") ?? null;
      const at = document.activeElement;
      const elsewhere = Boolean(root && at && at !== box && root.contains(at));
      if (box && !box.disabled && !elsewhere) box.focus({ preventScroll: true });
      if (!root || elsewhere || document.activeElement === box || ++tries >= COMPOSER_FOCUS_TRIES) clearInterval(t);
    }, 50);
    return () => clearInterval(t);
  }, [st.open, shown, st.focusSeq, chat.activeId]);

  // ── Focus back on a close ───────────────────────────────────────────────
  // The opener is what had focus outside the panel when it opened: the
  // toggle, a page's button. A close that leaves focus inside the panel, or
  // nowhere, sends it back there, else to the toggle. The panel is hidden
  // once it closes, and focus left in it would fall to the page's top.
  const openerRef = useRef<HTMLElement | null>(null);
  useEffect(() => {
    const root = rootRef.current;
    const at = document.activeElement;
    if (st.open) {
      openerRef.current = at instanceof HTMLElement && at !== document.body && !root?.contains(at) ? at : null;
      return;
    }
    const lost = !at || at === document.body || Boolean(root?.contains(at));
    if (!lost) return;
    const target = pickFocusReturn<HTMLElement>(
      [
        openerRef.current,
        document.querySelector<HTMLElement>("[data-assistant-toggle]"),
        document.querySelector<HTMLElement>("[data-ask-tab]"),
      ],
      (el) => Boolean(root?.contains(el)),
    );
    target?.focus({ preventScroll: true });
  }, [st.open]);

  // ── A page opened under the full view ───────────────────────────────────
  // The full view covers the page column, so an app the member opens from
  // the sidebar would open out of sight. The view gives way to the side
  // panel, on every desktop (owner, 2026-10-13 and 2026-10-14). The first
  // page is the one the view opened over, so only a CHANGE counts.
  const lastPathRef = useRef(pathname);
  const pageRuleRef = useRef({ open: st.open, form, canDock, phone });
  useEffect(() => {
    pageRuleRef.current = { open: st.open, form, canDock, phone };
  }, [st.open, form, canDock, phone]);
  useEffect(() => {
    if (pathname === lastPathRef.current) return;
    lastPathRef.current = pathname;
    const act = onPageChange(pageRuleRef.current);
    if (act === "dock") setAssistantMode("dock");
    else if (act === "close") closeAssistant();
  }, [pathname]);
  // A task pill in the chat opens its page. On a phone the sheet covers it,
  // so the sheet drops to the strip with the flag on, and closes with it off
  // (`onChatLink`, review of PR #1156, CF-1).
  const beforePillNavigate = useCallback(() => {
    const act = onChatLink({ phone, chatFirst });
    if (act === "peek") setAssistantMode("peek");
    else if (act === "close") closeAssistant();
  }, [phone, chatFirst]);

  // ── The strip ───────────────────────────────────────────────────────────
  // The page's last row and the toasts move up while the strip shows.
  const stripShown = st.open && strip;
  useEffect(() => {
    if (!stripShown || typeof document === "undefined") return;
    document.documentElement.setAttribute(PEEK_ATTR, "");
    return () => document.documentElement.removeAttribute(PEEK_ATTR);
  }, [stripShown]);
  const toPeek = useCallback(() => {
    setPickerOpen(false);
    setAssistantMode("peek");
  }, []);
  // A tap on the strip: the sheet, with the cursor in the composer.
  const fromPeek = useCallback(() => {
    setAssistantMode("full");
    focusAssistant();
  }, []);
  // A card raises the sheet. The member answers it with a tap, so the
  // keyboard does not open.
  const raise = useCallback(() => setAssistantMode("full"), []);

  // ── The app switch ──────────────────────────────────────────────────────
  const movedRef = useRef<Set<string>>(new Set());
  const liveRef = useRef({ open: st.open, activeId: chat.activeId, pathname, sections, form, canDock, phone, chatFirst });
  useEffect(() => {
    liveRef.current = { open: st.open, activeId: chat.activeId, pathname, sections, form, canDock, phone, chatFirst };
  }, [st.open, chat.activeId, pathname, sections, form, canDock, phone, chatFirst]);
  useAgentEvents({
    onRunStarted: ({ threadId }) => {
      if (threadId === liveRef.current.activeId) movedRef.current = new Set();
    },
    onDelegate: ({ name, threadId }) => {
      const live = liveRef.current;
      // Only while the member watches the assistant. A closed assistant
      // keeps its chat mounted, and a page that moves under a member who is
      // writing in another app loses their place (review of 2026-10-12).
      if (!live.open || !threadId || threadId !== live.activeId) return;
      const target = switchTarget({ name, pathname: live.pathname, sections: live.sections, done: movedRef.current });
      if (!target) return;
      movedRef.current.add(target.href);
      // Only beside the side panel, and with no toast (owner, 2026-11-01,
      // `runMovesPage`). The full view and a phone keep the chat as it is.
      if (!runMovesPage(live)) return;
      router.push(target.href);
    },
    // WS-OB GD-4: the run named a guide. It starts where the page may move
    // (`guideAct`), and elsewhere the member taps the chip. The store checks the id.
    onGuide: ({ guideId, threadId }) => {
      const live = liveRef.current;
      const act = guideAct({ open: live.open, threadId, activeId: live.activeId, guideId, phone, form: live.form });
      if (act === "start" && guideId) startGuide(guideId, "agent");
      else if (act === "offer" && guideId) offerGuide(guideId);
    },
    // WS-62 CF-3: the run opened a page with show_in_app. Once per turn is
    // the server's rule. The client checks the path again and acts.
    onNavigate: ({ path, threadId }) => {
      // Dark until the chat-first flag is on (review of #1197, P1).
      if (!chatFirstOn()) return;
      const live = liveRef.current;
      const act = navigateAct({
        open: live.open, threadId, activeId: live.activeId, path, sections: live.sections,
        phone, chatFirst: live.chatFirst, form: live.form, canDock: live.canDock,
      });
      // Only beside the side panel, and with no toast (owner, 2026-11-01):
      // "Opened X" covered the chat and confused. The page itself moving
      // beside the chat says it.
      if (!path || !act.push) return;
      router.push(path);
    },
  });

  const onArtifact = (entry: ArtifactEntry) => {
    setFileUpdates((prev) => mergeFileEntry(prev, entry, new Date().toISOString()));
  };

  // The shape of each form. The motion lives in `globals.css`
  // (`.assistant-panel`), keyed on the data attributes below: the panel
  // rides in from the right in the side form, fades in the full form, and
  // rises as the shell's drawer does on a phone.
  const shape = phone
    ? strip
      ? // The strip: a row on the bottom nav. The sheet's body stays under it.
        `assistant-peek-bottom fixed inset-x-0 ${LAYER_CLASS.peekStrip} overflow-hidden border-t border-border bg-card`
      : `fixed inset-0 ${LAYER_CLASS.assistantSheet} flex flex-col bg-background glass:bg-card pt-safe`
    : form === "full"
      ? // In glass the full view is the page's content card (`AppShell`'s
        // FULL_MAIN): the same 8 px inset, corners and shadow. It takes the
        // chat's own surface, so its header and the chat are one block. It clips to
        // its corners, since the chat inside paints a square surface (owner,
        // 2026-10-31: the bottom of the panel had no edge).
        `absolute inset-0 ${LAYER_CLASS.assistantDock} flex flex-col bg-background glass:top-2 glass:right-2 glass:bottom-2 glass:rounded-2xl glass:bg-card glass:shadow-card glass:overflow-hidden`
      : floats
        ? // A narrow desktop: the same panel, over the right of the page.
          // In glass it is a card too, 8 px in from the window's edge.
          `absolute inset-y-0 right-0 ${LAYER_CLASS.assistantDock} flex max-w-[90%] flex-col border-l border-border bg-card shadow-xl glass:glass-menu-flat glass:border-transparent glass:top-2 glass:right-2 glass:bottom-2 glass:rounded-2xl glass:overflow-hidden`
        : // A wide desktop: the panel sits over the spacer, beside the page.
          // In glass it is a second card, 8 px in from the window's edge,
          // clipped to its corners as the full view is.
          `absolute inset-y-0 right-0 ${LAYER_CLASS.assistantDock} flex flex-col border-l border-border bg-card glass:border-transparent glass:glass-surface glass:top-2 glass:right-2 glass:bottom-2 glass:rounded-2xl glass:shadow-card glass:overflow-hidden`;
  // The glass card is 8 px narrower than the spacer, so its left edge stays
  // where the spacer begins and the gap to the page card is 8 px too.
  const glassLook = useDocumentLook() === "glass";
  const dockWidth = glassLook && !floats ? st.width - GLASS_CARD_INSET : st.width;


  // ⚠️ The spacer is what the page reflows around, as it does for the
  // sidebar's fold. It keeps the side panel's width under the full view too,
  // so the page behind does not reflow on a switch, and the view transition
  // has one page to show on either side.
  const spaced = !phone && !floats;

  // The full view on a desktop shows the chats as a column, as ChatGPT and
  // Claude do. The side panel and the phone open the same list on demand,
  // as Claude Code does in an editor.
  const columnForm = form === "full" && !phone;
  const pickerShown = columnForm ? listOpen : pickerOpen;
  const showFiles = columnForm && filesOpen && Boolean(chat.activeId);

  // Task 6442: a panel view that the chat opened draws in the ONE side panel
  // (`SidePanelEditor`), beside the chat. The dock hosts it on a desktop, and
  // only the panel views of this chat: its file cards open the chat's own
  // viewer. In the side form the dock grows to the left, over the page, so
  // the page does not reflow. The phone sheet has no room, so the chat draws
  // the view inline there (`GenUiPanelHostContext`).
  const sideSig = useSyncExternalStore(
    subscribeSidePanel,
    () => hostSignature(chat.activeId),
    () => hostSignature(chat.activeId),
  );
  const [sideTabs, sideOpen, sideWidth] = sideSig.split("|").map(Number);
  const panelHost = !phone;
  const panelTabs = panelHost && st.open ? sideTabs : 0;
  // The room is the work area beside the sidebar (`AssistantWorkArea`), not
  // the window: the panel must never draw over the nav, and the chat keeps
  // CHAT_MIN_PX beside it. The full form takes off the columns it shows.
  const [area, setArea] = useState(0);
  useLayoutEffect(() => {
    const el = rootRef.current?.parentElement;
    if (!el || typeof ResizeObserver === "undefined") return;
    const measure = () => setArea(el.clientWidth);
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- measure again only when the panel comes or goes
  }, [panelTabs > 0]);
  const room = area > 0 ? area : vw;
  const CHAT_MIN_PX = 360;
  const panelMax = form === "full"
    ? room - (columnForm && listOpen ? 288 : 0) - (showFiles ? 256 : 0) - CHAT_MIN_PX
    : Math.floor(room * (floats ? 0.9 : 1)) - dockWidth - 80;
  // The collapsed rail of `SidePanelEditor` is 40 px wide.
  // With less room than TIGHT_MIN_WIDTH, the panel folds to its rail, so
  // the chat keeps its floor (review of #4750).
  const panelTight = panelMax < TIGHT_MIN_WIDTH;
  const panelDrawn = panelTabs === 0 ? 0
    : sideOpen && !panelTight ? Math.min(sideWidth, panelMax) : 40;
  // CF-8: the phone's chrome with the flag on. The header's controls take
  // the phone's tap size, 44 px. Five of them leave the title about 140 px
  // at 390 px, and six would leave 90, so Files moves into the chat's "…"
  // control (`chat_first_surface.md` §4.8).
  const phoneChrome = phone && chatFirst;
  const phoneTap = phoneChrome ? "h-11 w-11 glass:h-11 glass:w-11 glass:pointer-coarse:h-11 glass:pointer-coarse:w-11" : "";
  // The switcher shows a title, so it keeps the 44 px height and lets the width follow the title (task 1717).
  const phoneTapTall = phoneChrome ? "h-11 glass:h-11 glass:pointer-coarse:h-11" : "";
  // CO-11: the chat on screen may take a pin when the server holds it (it
  // has a message) and it is not archived. An archive takes it out of Pinned.
  const pinnable = pinsOn && active != null && active.messageCount > 0 && !active.archivedAt;
  const activePinned = active != null && isPinned(active);
  // CO-2b: the chat on screen may take a topic when the server holds it (it
  // has a message) and it is not archived, the rule of the pin. The move is
  // the member's own.
  const topicable = topicsOn && active != null && active.messageCount > 0 && !active.archivedAt;
  const moveActive = (topic: SessionTopic | null) => chat.move(chat.activeId, topic);
  const topicMenuOpen = topicMenuIsOpen(topicMenuFor, active?.id);
  // NDG-6: the pause of the nudges. No control shows until the server says
  // that the org has it (`REACH_PAUSE_ORGS`).
  const pause = usePauseMenu(st.open);
  const { available: canPause, open: openPause } = pause;
  const moreActs = useMemo(
    () =>
      phoneChrome && chat.activeId
        ? [
            {
              icon: "FolderOpen",
              label: "This chat's files",
              onClick: () => {
                closeAssistant();
                router.push(chatFilesHref(chat.activeId));
              },
            },
            // CO-11: the phone's header has no room for a sixth control, so
            // the pin sits here, beside the files (CF-8).
            ...(pinnable
              ? [{
                  icon: activePinned ? "PinOff" : "Pin",
                  label: activePinned ? "Unpin this chat" : "Pin this chat",
                  onClick: () => chat.pin(chat.activeId, !activePinned),
                }]
              : []),
            // CO-2b: the topic menu, for the same reason as the pin. It hangs
            // from the "…" control of this panel (`data-chat-more`), which
            // is also the place Escape gives the focus back to.
            ...(topicable
              ? [{
                  icon: "Tag",
                  label: `Topic: ${chipLabel(active)}`,
                  onClick: () => {
                    setTopicAnchor(rootRef.current?.querySelector<HTMLElement>("[data-chat-more]") ?? null);
                    setTopicMenuFor(chat.activeId);
                  },
                }]
              : []),
            // NDG-6: the pause, for the same reason as the pin.
            ...(canPause
              ? [{
                  icon: "BellOff",
                  label: PAUSE_HEADING,
                  onClick: () => {
                    const more = rootRef.current?.querySelector<HTMLElement>("[data-chat-more] button, button[data-chat-more]");
                    if (more) openPause(under(more, true));
                  },
                }]
              : []),
          ]
        : [],
    [phoneChrome, chat, router, pinnable, activePinned, topicable, active, canPause, openPause],
  );
  const pickerProps = {
    sessions: chat.sessions,
    activeId: chat.activeId,
    onSelect: (id: string) => {
      chat.select(id);
      setPickerOpen(false);
    },
    onRename: chat.rename,
    onArchive: chat.archive,
    onRemove: chat.remove,
    onPin: chat.pin,
    pinsOn,
    topicsOn,
  };

  return (
    <>
    {spaced ? (
      <div
        aria-hidden
        data-assistant-spacer=""
        data-moving={moving ? "" : undefined}
        className="assistant-spacer h-full shrink-0"
        style={{ width: shown ? st.width : 0 }}
        // The page grows or shrinks with no window `resize`, as for the fold
        // (`Sidebar.tsx`). Tell the layouts that measure on it.
        onTransitionEnd={(e) => {
          if (e.target === e.currentTarget && e.propertyName === "width") {
            window.dispatchEvent(new Event("resize"));
          }
        }}
      />
    ) : null}
    <section
      ref={rootRef}
      data-guide="chat.panel"
      data-assistant={st.open ? form : "closed"}
      data-panel-form={motionForm}
      data-panel-phase={phase}
      data-shown={shown ? "" : undefined}
      data-moving={moving ? "" : undefined}
      // The page under the full view is inert, `<main>` too. So the view is the main area (QA-1).
      // On a phone the page's `<main>` stays reachable, and a page has one main area.
      role={!phone && assistantCovers(st) ? "main" : undefined}
      aria-label={`${ASSISTANT_NAME} assistant`}
      inert={phase === "closed"}
      className={`assistant-panel ${shape}`}
      style={form === "dock" && !phone ? { width: dockWidth + panelDrawn } : undefined}
      onTransitionEnd={(e) => {
        if (e.target === e.currentTarget && (e.propertyName === "transform" || e.propertyName === "opacity")) {
          settle();
        }
      }}
    >
      {/* While a view is open, the panel's own handle owns the outer edge (task 6442). */}
      {st.open && form === "dock" && !phone && panelDrawn === 0 ? <ResizeEdge width={st.width} /> : null}
      {/* Follow-up: the notes RecordingDock sits at this same height above the nav, and nobody has looked at the two together. */}
      {strip ? (
        <PeekStrip threadId={chat.activeId} lastPreview={active?.lastPreview} onOpen={fromPeek} onRaise={raise} />
      ) : null}

      {/* The sheet's body. Under the strip it stays laid out, hidden and
          inert, so the chat keeps its scroll and its draft. The wrapper is
          there in every form, so `AgentChat` never remounts. */}
      <div
        data-assistant-body=""
        inert={strip}
        className={strip ? "assistant-peek-body invisible absolute inset-x-0 flex flex-col" : "flex min-h-0 flex-1 flex-col"}
      >
      {phone && chatFirst ? <SheetHandle onPeek={toPeek} /> : null}
      {backLabel ? (
        // ONE-1d (owner, 2026-12-05): the way back to the app under the
        // sheet. It drops the sheet to the strip through toPeek, the same
        // drop as the handle, and never closes the chat.
        <SheetBackRow label={backLabel} onBack={toPeek} className={phoneTapTall} />
      ) : null}
      {/* The header says what each control does (owner, 2026-11-01): the
          title switches chats, "New" starts one, Files shows this chat's
          files, and the window controls sit apart, after a rule. In a row
          with no room, "New" and "Files" show only their icon: the title keeps
          its room, and its arrow stays off the next button (task 7088). */}
      <header className="@container flex h-11 shrink-0 items-center gap-1 border-b border-border glass:border-transparent px-2">
        {columnForm ? (
          // The full view lists the chats in a column: this shows or hides it.
          <Button
            variant="ghost"
            size="icon-sm"
            icon="PanelLeft"
            aria-label={pickerShown ? "Hide your chats" : "Your chats"}
            aria-expanded={pickerShown}
            title={pickerShown ? "Hide your chats" : "Show your chats"}
            onClick={() => setListOpen((o) => !o)}
          />
        ) : null}
        {columnForm ? (
          <ChatTitle session={active} build={chat.build?.name} />
        ) : (
          <ChatSwitcher session={active} build={chat.build?.name} open={pickerShown} onToggle={() => setPickerOpen((o) => !o)} className={phoneTapTall} />
        )}
        <Button
          variant="secondary"
          size={phone ? "icon-sm" : "sm"}
          icon="Plus"
          aria-label={chat.build ? "New build chat" : "New chat"}
          title={chat.build ? "Start another build chat for this app" : "Start a new chat"}
          data-chat-new=""
          className={phone ? phoneTap : NARROW_ROW_BUTTON}
          onClick={() => {
            setPickerOpen(false);
            openAssistant({ fresh: true });
          }}
        >
          {phone ? null : <span className={WIDE_ROW_LABEL}>New</span>}
        </Button>
        {columnForm ? (
          <Button
            variant="ghost"
            size="sm"
            icon="Files"
            aria-label={filesOpen ? "Hide this chat's files" : "Show this chat's files"}
            aria-pressed={filesOpen}
            title={filesOpen ? "Hide files in this chat" : "Files in this chat"}
            onClick={() => setFilesOpen((o) => !o)}
          >
            Files
          </Button>
        ) : chat.activeId && !phoneChrome ? (
          // The side panel and the phone have no room for a files column. The
          // chat's files open in Artifacts, and on a desktop the chat stays
          // open beside them (D99, NS-6 slice 6c). With the chat-first flag
          // on, the phone offers it in the chat's "…" control (CF-8).
          <Button
            variant="ghost"
            size={phone ? "icon-sm" : "sm"}
            icon="Files"
            aria-label="Open this chat's files in Artifacts"
            className={phone ? "" : NARROW_ROW_BUTTON}
            title="Files in this chat"
            onClick={() => {
              if (phone) closeAssistant();
              router.push(chatFilesHref(chat.activeId));
            }}
          >
            {phone ? null : <span className={WIDE_ROW_LABEL}>Files</span>}
          </Button>
        ) : null}
        {topicable && !phoneChrome ? (
          // CO-2b: the topic of the chat on screen, for this member. A press
          // opens the menu that moves it. The full view shows the name. The
          // side panel and a phone have no room for it beside the title, so
          // they show the icon, whose name says the topic. The chat-first
          // phone offers it in the chat's "…" control (CF-8).
          <TopicChip
            key={active.id}
            session={active}
            onMove={moveActive}
            trigger={columnForm ? "chip" : "icon"}
            phone={phone}
          />
        ) : null}
        {topicable && phoneChrome ? (
          <TopicChip
            key={active.id}
            session={active}
            onMove={moveActive}
            trigger="none"
            phone
            open={topicMenuOpen}
            onOpenChange={(open) => setTopicMenuFor(open ? chat.activeId : null)}
            anchor={topicAnchor}
          />
        ) : null}
        {pinnable && !phone ? (
          // CO-11: the member's own pin of the chat on screen. The phone
          // offers it in the chat's "…" control (CF-8).
          <Button
            variant="ghost"
            size="icon-sm"
            icon={activePinned ? "PinOff" : "Pin"}
            aria-label={activePinned ? "Unpin this chat" : "Pin this chat"}
            title={activePinned ? "Unpin" : "Pin to the top of your chats"}
            data-chat-pin={activePinned ? "on" : "off"}
            onClick={() => chat.pin(chat.activeId, !activePinned)}
          />
        ) : null}
        {pause.available && !phoneChrome ? (
          // NDG-6: pause the nudges. A row under 360 px has no room for it
          // beside the title, and there the Chat row of the sidebar holds it.
          <Button
            variant="ghost"
            size="icon-sm"
            icon="BellOff"
            aria-label={PAUSE_HEADING}
            aria-haspopup="menu"
            title={PAUSE_HEADING}
            data-nudge-pause=""
            className={phone ? "" : "@max-[22.5rem]:hidden"}
            onClick={(e) => pause.open(under(e.currentTarget, e.detail === 0))}
          />
        ) : null}
        {columnForm ? <span ref={setHeadSlot} data-dock-head-slot="" className="flex shrink-0 items-center" /> : null}
        {/* The window controls, apart from the chat's own. */}
        <span aria-hidden className="mx-1 h-5 w-px shrink-0 bg-border" />
        {canDock ? (
          <Button
            variant="ghost"
            size="icon-sm"
            icon={form === "full" ? "Minimize2" : "Maximize2"}
            aria-label={form === "full" ? "Show as a side panel" : "Show full screen"}
            title={form === "full" ? "Back to the side panel" : "Full screen"}
            onClick={() => {
              setPickerOpen(false);
              const next = form === "full" ? "dock" : "full";
              // The same element changes its classes inside a view
              // transition, so the chat is never remounted.
              swapPanelForm(rootRef.current, () => setAssistantMode(next));
              focusAssistant();
            }}
          />
        ) : null}
        {phone && chatFirst ? (
          <Button
            variant="ghost"
            size="icon-sm"
            icon="ChevronDown"
            aria-label="Show as a strip"
            title="Minimize"
            className={phoneTap}
            onClick={toPeek}
          />
        ) : null}
        <Button
          variant="ghost"
          size="icon-sm"
          icon="X"
          aria-label={`Close ${ASSISTANT_NAME}`}
          title="Close"
          className={phoneTap}
          // The composer goes back into the Ask bar, where the page has one.
          onClick={() => morphAskBox("into-bar", closeAssistant)}
        />
      </header>
      {/* CO-13: which chat this one continues. A row of its own, under the header. */}
      <ContinuedMark mark={active?.continuedFrom} onOpen={pickerProps.onSelect} />
      {/* NDG-6: the pause that runs, and the way to end it. */}
      <PausedRow until={pause.until} onResume={pause.resume} phone={phone} />
      {pause.menu}

      <div className="relative flex min-h-0 flex-1">
        {columnForm && listOpen ? (
          <SessionPicker variant="column" {...pickerProps} />
        ) : null}
        {!columnForm && pickerOpen ? (
          phone ? (
            <div className="absolute inset-0 z-30">
              <SessionPicker variant="sheet" autoFocus {...pickerProps} />
            </div>
          ) : (
            <>
              {/* A press outside the dropdown closes it. */}
              <div
                aria-hidden
                onClick={() => setPickerOpen(false)}
                className="absolute inset-0 z-20 bg-background/40"
              />
              <div
                className="absolute inset-x-2 top-2 z-30"
                onKeyDown={(e) => {
                  if (e.key === "Escape") {
                    e.stopPropagation();
                    setPickerOpen(false);
                  }
                }}
              >
                <SessionPicker variant="dropdown" autoFocus {...pickerProps} />
              </div>
            </>
          )
        ) : null}
        {panelHost && st.open ? (
          <SidePanelEditor hideWhenEmpty genUiOnly sessionId={chat.activeId} maxWidth={panelMax}
            anchoredRight={form !== "full"} railLabel="Views" collapsed={panelTight} />
        ) : null}
        <div className="flex min-w-0 flex-1 flex-col">
          <div data-assistant-chat="" className="flex min-h-0 w-full flex-1 flex-col">
            {active && !chat.briefPending(active) ? (
              // No page under the assistant renders the side-panel editor
              // (Projects mounts it only with its own chat on, and the flag
              // turns that off). So a file card opens the chat's own viewer,
              // never a store that nothing draws (review of 2026-10-13).
              <PillNavigateContext.Provider value={beforePillNavigate}>
              <GenUiPanelHostContext.Provider value={panelHost}>
              <SidePanelFitContext.Provider value={false}>
              <AgentChat
                key={active.id}
                agentName={agent}
                sessionId={active.id}
                visible={st.open}
                // WAIT-1a: the open items of a new chat read again when the strip opens and on a new page.
                over={strip ? null : pathname}
                compact={form === "dock"}
                headSlot={columnForm ? headSlot : null}
                // CF-8: the sheet's one header row is this dock's. With the
                // flag on, the chat draws no agent row and no Share row, and
                // its composer is one field, Attach, "…" and Send. The
                // `compact` prop would turn the room off too, so it is not
                // the way (`chat_first_surface.md` §4.8).
                phoneChrome={phoneChrome}
                moreActs={moreActs}
                aboveComposer={<GuideOffer />}
                persona={persona}
                surface={surface}
                memories={memories}
                memoryUserId={userId ?? undefined}
                expectedMessageCount={active.messageCount}
                onActivity={chat.activity}
                onArtifact={onArtifact}
                onSessionRefused={chat.onSessionRefused}
                onContinueHeld={chat.openContinued}
                notice={chat.notice}
                pendingInput={chat.recoveredInput ?? draftFor(st.draft, active.id)?.text}
                pendingInputTyped={!chat.recoveredInput && draftFor(st.draft, active.id)?.typed === true}
                onPendingInputConsumed={() => {
                  chat.consumeRecoveredInput();
                  consumeDraft();
                }}
                autoSend={chat.moved ?? chat.sendable}
                assistantName={ASSISTANT_NAME}
                onAutoSendConsumed={(seq, outcome) => {
                  if (chat.moved?.seq === seq) chat.consumeMoved(seq);
                  else consumeAsk(seq, outcome);
                }}
                // A Studio build thread stays with its app, so its words do not move.
                onMoveToNewChat={moveOn && !st.build ? chat.moveToNewChat : undefined}
                // CO-19b: the offer line uses the move, so it needs the move too.
                offerNewRequest={moveOn && moveOfferOn && !st.build}
              />
              </SidePanelFitContext.Provider>
              </GenUiPanelHostContext.Provider>
              </PillNavigateContext.Provider>
            ) : (
              // CF-5: while the brief ask is out, the chat waits here, so its
              // first load reads the brief row and never an empty list.
              <div className="flex flex-1 items-center justify-center gap-2 text-sm text-muted-foreground" aria-busy="true" data-assistant-opening="">
                <Icon name="Loader2" size={16} className="animate-spin" />
                Opening your chat…
              </div>
            )}
          </div>
        </div>
        {showFiles ? (
          <ArtifactSidebar
            side="right"
            sessionId={chat.activeId}
            open
            onToggle={() => setFilesOpen(false)}
            onFileOpen={(entry) => setViewerEntry(entry)}
            artifactUpdates={fileUpdates}
          />
        ) : null}
      </div>
      </div>

      {viewerEntry ? (
        <ArtifactViewerModal
          origin="workspace"
          sessionId={chat.activeId}
          entry={viewerEntry}
          onClose={() => setViewerEntry(null)}
          onDelete={(entry) => {
            setViewerEntry(null);
            setFileUpdates((prev) => prev.filter((f) => f.path !== entry.path));
          }}
        />
      ) : null}
    </section>
    </>
  );
}
