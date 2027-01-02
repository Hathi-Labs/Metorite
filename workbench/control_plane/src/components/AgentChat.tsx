"use client";

/**
 * AgentChat — chat UI for LangGraph agents routed via the Metorite gateway.
 *
 * Used by chat/page.tsx when session.agentName is set to a named agent.
 * Missing integrations are surfaced inline — users can configure them via chat
 * or dismiss the banner and configure later in the Integrations page.
 */

import { useFileDrop } from "@/lib/useFileDrop";
import Button from "@/components/ui/Button";
import Icon from "@/components/Icon";
import { useState, useRef, useEffect, useCallback, useId, useMemo, useReducer, useSyncExternalStore } from "react";
import React from "react";
import { createPortal } from "react-dom";
import Link from "next/link";
import { useAgentChat } from "@/hooks/useAgentChat";
import type { ArtifactEntry, ChatMessage } from "@/hooks/useAgentChat";
import type { IntegrationStatus } from "@/app/api/integrations/status/route";
import type { AgentEntry } from "@/app/api/agent/list/route";
import { offeredAgents } from "@/lib/offeredAgents";
import type { UnifiedModel } from "@/app/api/models/all/route";
import ArtifactViewerModal from "@/components/ArtifactViewerModal";
import { subscribe as subscribeSidePanel, getOpenDocsForSession, autoOpenGenUI } from "@/lib/sidePanelStore";
import { genUiPanelId, genUiPanelTitle, isPanelView } from "@/lib/genUiPanel";
import type { FileEntry } from "@/components/ArtifactSidebar";
import FileUploadButton from "@/components/FileUploadButton";
import VoiceInputButton, { type VoiceControls } from "@/components/VoiceInputButton";
import { useVoiceAvailability } from "@/hooks/useVoiceDictation";
import { insertAtCaret, type VoicePhase } from "@/lib/voiceDictation";
import { wordsOfMessage } from "@/lib/chatUpload";
import { PendingChips, workspaceFileUrl } from "@/components/ChatAttachmentChips";
import { useChatAttachments } from "@/hooks/useChatAttachments";
import {
  canSend as canSendMessage,
  composeMessage,
  editStart,
  hasFailed,
  isUploading,
  readyFiles,
} from "@/lib/chatAttachments";
import { AgentAvatar, useAgentAvatars } from "@/components/AgentAvatar";
import DecisionChips from "@/components/chat/DecisionChips";
import SuggestionPills, { type SuggestionItem } from "@/components/SuggestionPills";
import InterviewOffer, { useInterviewOffer } from "@/components/profile/InterviewOffer";
import { starterPills } from "@/lib/starterPills";
import { chatFirstOn } from "@/lib/shell/chatFlag";
import { type FeedAnswer, feedAppIcon, feedKey, fetchFeed } from "@/lib/shell/feed";
import { holdsOnlyBrief } from "@/lib/shell/briefTurn";
import { announceHelloOnce, isHelloRow } from "@/lib/shell/buddyHello";
import { useFirstAsks } from "@/lib/shell/useFirstAsks";
import { useCachedResource } from "@/lib/useCachedResource";
import { requestFollowUps } from "@/lib/chatFollowUps";
import { ghostDescription, ghostKey, ghostShown, ghostSuggestion } from "@/lib/chatGhost";
import ConfirmationQueue, { type ConfirmationAnswer } from "@/components/ConfirmationQueue";
import { DELETE_EARLIER_ANSWER } from "@/lib/replyCard";
import ConfirmationReceipts from "@/components/ConfirmationReceipts";
import AskPin from "@/components/AskPin";
import { scrollToEnd } from "@/lib/scrollWithin";
import { CardWaitsContext } from "@/lib/cardWaits";
import { HITL_TARGET, PIN_LEAD, pendingAsk, waitingTargets } from "@/lib/askPin";
import { receiptHome, textSegments } from "@/lib/receiptPlace";
import { ANSWERED_BY_YOU_TEXT, ANSWERED_ONCE_TEXT } from "@/lib/respondInput";
import { answeredAfter, cardInTurn, cardsInOrder, cardSlot, foldedCardDrawsTurn, newestShown, stepsAfter, turnPlaceOf, type TurnPlace } from "@/lib/cardSlots";
import {
  cardAnswerOf,
  genUiAnswersFromTurns,
  parseCardAnswerEnvelope,
  resendOutcomeOfSteer,
  resendPlan,
  STEER_UNSUPPORTED_CARD,
  type ResendOutcome,
} from "@/lib/cardAnswer";
import RollupCard, { RollupContext, type RollupScope } from "@/components/RollupCard";
import { noActionOf } from "@/components/email/EmailToolCards";
import { DraftPinContext, draftPin, draftsOf } from "@/lib/pinnedDraft";
import { withEmailSteps } from "@/lib/delegatedSteps";
import { mailboxMarksOf } from "@/lib/mailboxMark";
import MailboxMark from "@/components/MailboxMark";
import PackSwitchMark from "@/components/PackSwitchMark";
import { packSwitchesOf } from "@/lib/packSwitch";
import ContinueOffer from "@/components/ContinueOffer";
import { MOVE_COPY, dropFrom, moveKey, moveOffered, moveWords, requestSupersede, type MoveVia } from "@/lib/chatMove";
import { OFFER_COPY, chatTextsOf, offerAct, offerShown } from "@/lib/chatMoveOffer";
import { newestOfferId, type ContinueOpened } from "@/lib/chatContinue";
import {
  ANSWER_CAPTION, ANSWERED_IN_CHAT, type CardPicks, cardPicksOf, isBareStop, QUESTION_RESOLVED, questionResolvedFold,
  typedAnswers, typedAnswerTarget, answeringCaption, ANSWER_PLACEHOLDER, ANSWER_SEND_LABEL,
} from "@/lib/typedAnswer";
import { RollupRegistry, TURN_ATTR, turnThenArrival } from "@/lib/cardRollup";
import { attachStickToBottom, nearAfterScroll, showJumpToBottom } from "@/lib/stickToBottom";
import { segmentsForCache } from "@/lib/chatPlacement";
import {
  CONFIRMATION_NOT_DONE,
  CONFIRMATION_ROW_RESULTS,
  CONFIRMATION_RESOLVED,
  EMPTY_CONFIRMATIONS,
  NO_EDITS,
  confirmationReducer,
  formEditsReducer,
  liveCards,
  closedEdits,
  heldKeys,
  answerReceiptLabel,
  receiptLabel,
  rowResultsFromEvent,
  settleAnswer,
  type FormEdit,
  type FormEdits,
  type PendingConfirmation,
  type ConfirmationReceipt,
} from "@/lib/confirmationQueue";
import {
  UNCHANGED_CLOSE_MS,
  changingLine,
  pickCardDrafts,
  type CardDraft,
  type KeptDraft,
  type SentVersion,
} from "@/lib/redraftCard";
import { answeredGivesBack, resendsAnswer, sendRespondInputResult, type AnsweredBy } from "@/lib/respondInput";
import { mailActOf, type CardActResult } from "@/lib/cardSend";
import { createRejectHold } from "@/lib/rejectHold";
import {
  CONFIRMATION_UNDO,
  archiveUndoEntry,
  archiveUndoFromEvent,
  browserArchiveIo,
} from "@/lib/archiveUndo";
import type { UndoEntry } from "@/lib/undo";
import { cardsToRestore, cardsToSettle, fetchPendingAsksOrNull, fetchSettledAsks } from "@/lib/pendingAsks";
import { refreshLiveRuns } from "@/lib/liveRuns";
import { goesOnInParkedReply, receiptAnchorBeforeRun, waitingCardIds } from "@/lib/chatResume";
import {
  APPROVAL_MOVED, QUESTION_MOVED, knownCardIds, missingWaitingCards, planCardRedraw, statusWaitsWithNoCard,
} from "@/lib/cardReplay";
import { identity as boundIdentity } from "@/lib/dataCache";
import { useChatOpen, useThreadNeedsInput } from "@/hooks/useActiveSessions";
import { CONTINUE_TEXT, interruptedTurn } from "@/lib/chatRecovery";
import { isStaleErrorRow } from "@/lib/chatRunFailed";
import { coverOutage, uncoverOutage } from "@/lib/shell/serviceHealth";
import { ErrorCardView } from "@/components/ChatErrorCard";
import ElicitationCard from "@/components/ElicitationCard";
import type { ElicitationQuestion, ElicitationAnswers } from "@/components/ElicitationCard";
import {
  ASK_USER_HEADER,
  answerSummary,
  blockingAnswer,
  formattedAnswers,
  userInputAnswer,
} from "@/lib/elicitationAnswer";
import { DECLINED_ANSWER, declineBody } from "@/lib/declineAnswer";
import TodoPanel from "@/components/TodoPanel";
import ContextRing from "@/components/ContextRing";
import RunStatusRow, { useSteadyRunView } from "@/components/RunStatusRow";
import { isLivePhase, isRunActiveForUi } from "@/lib/runStatus";
import { dispatchRun, getCardLog, getFormEdits, getSessionState, keepFormEdits, noteCardAnswered } from "@/lib/chatStore";
import { PHONE_MAX_WIDTH, composerCap, composerHeight, offerExpand } from "@/lib/composerHeight";
import { PROJECTS_AGENT } from "@/lib/projectsAgent";
import { saveConversationOnUnmount } from "@/lib/chatMemorySave";
import MessageBubble from "@/components/MessageBubble";
import type { TurnCard } from "@/components/MessageBubble";
import { DESIGN_REFRESH } from "@/lib/designRefresh";
import PushPromptSheet from "@/components/PushPromptSheet";
import ChatMoreMenu from "@/components/ChatMoreMenu";
import ChatSendButton from "@/components/ChatSendButton";
import {
  STEER_CAPTION,
  STEER_UNSUPPORTED,
  isSteered,
  lastNonSteer,
  primaryAction,
  sendRoute,
  enterSends, touchKeyboard,
  takeLeftoverQueue,
} from "@/lib/chatSteer";
import { boxHadFocus, refocusAfterPress, refocusQuietly } from "@/lib/composerFocus";
import { canRetry, retryPlan } from "@/lib/chatRetry";
import { CHAT_SYNC_REFUSAL_ID, mergeCappedText } from "@/lib/chatTurnFailure";
import { createHistoryHold, drainAssumesRun, type HistoryHold } from "@/lib/historyHold";
import { EDIT_LOADING, editableLastUserId, submitEdit, withoutSuperseded, type EditOutcome } from "@/lib/chatEdit";
import { cancelSourceOf } from "@/lib/chatStop";
import { describeToolStep } from "@/lib/toolSteps";
import { RoomHeader } from "@/components/room/RoomHeader";
import { ShareSheet } from "@/components/room/ShareSheet";
import { PresenceRail } from "@/components/room/PresenceRail";
import { useRoom } from "@/hooks/useRoom";
import { peopleOf } from "@/lib/rooms";
import { getMessages, getSessions, saveMessages, fetchMessagesFromDb, cacheMessages, isSaveBlocked, type PersistedMessage } from "@/lib/sessions";
import { hydrateRows, redactionChanged } from "@/lib/chatOrder";
import { computeContextUsage, activeContextSlice, isCompactionCheckpoint, ringContextWindow } from "@/lib/tokenCount";
import { serializeReasoning } from "@/lib/chatStream";
import { useAgentEvents } from "@/lib/agentEvents";
import { buildFrontendToolsAddendum, runFrontendToolEvent } from "@/hooks/useFrontendTool";
import { isInterruptedReply } from "@/lib/chatInterrupted";
import { missingAgentIntegrations, missingIntegrationsText } from "@/lib/missingIntegrations";
import { HOLD_EXAMPLE, sendMark } from "@/lib/exampleAsk";
import { EMPTY_BOX, composerMark, composerTyped, edited, filled, type ComposerMark } from "@/lib/typedMark";
import { useNewChatItemsOn, useSkillOfferOn } from "@/lib/shell/shellPrefs";
import ItemChatCard, { isItemRow } from "@/lib/shell/ItemChatCard";
import NewChatItemsList, { useReadOnShow } from "@/lib/shell/NewChatItemsList";
import { listedAsRoom, newChatItems, newChatItemsPending, newChatItemsWanted } from "@/lib/shell/newChatItems";
import { offerSolo, promptBefore } from "@/lib/studio/skillOffer";
import { confirmInTrail } from "@/lib/studio/codingTrail";
import { CodingTrailContext, useCodingTrail } from "@/lib/studio/codingTrailContext";
import type { AskOutcome } from "@/lib/shell/assistant";
import {
  composerControls,
  composerModelPlan,
  forgetModelChoice,
  getLastModel,
  getModelUsage,
  incrementModelUsage,
  modelMemoryStep,
  sentThinkMode,
  setLastModel,
  tierRoutingUiOn,
  type ThinkMode,
} from "@/lib/tierRouting";
import { productName } from "@/lib/brand";

// Unified model fallback — shown while /api/models/all is loading.
// Always includes the tiers (always accessible) and Gemini models (default provider).
// Provider-specific models for other providers are added dynamically after fetch.
const MODELS_FALLBACK: UnifiedModel[] = [
  // "copilot" is the name of the agent-executor mode (the MAF tool path), not the SDK.
  // The name retires with WS-43q (task 2285).
  { id: "auto",              label: "Auto (the assistant picks)", runtime: "copilot", group: "Assistant" },
  { id: "tier-fast",     label: "Tier 1 (fast / cheap)", runtime: "litellm", group: "LiteLLM — Tiers" },
  { id: "tier-balanced", label: "Tier 2 (balanced)",     runtime: "litellm", group: "LiteLLM — Tiers" },
  { id: "tier-powerful", label: "Tier 3 (powerful)",     runtime: "litellm", group: "LiteLLM — Tiers" },
  { id: "gemini/gemini-2.5-flash", label: "Gemini 2.5 Flash", runtime: "litellm", group: "LiteLLM — Gemini" },
  { id: "gemini/gemini-2.5-pro",   label: "Gemini 2.5 Pro",   runtime: "litellm", group: "LiteLLM — Gemini" },
];

// Number of messages loaded per window when restoring / paging history.
// Keeps initial restore fast for very long sessions; older messages load on
// scroll-up.
const HISTORY_PAGE_SIZE = 30;
const HISTORY_LOADER_DELAY_MS = 300;

// HRD-17c: one send that waits for the history. `undo` puts back what the
// sender changed (a card), else the words go back to the box.
type HeldSend = {
  text: string;
  opts: { typed?: boolean; example?: boolean; onKept?: () => void; assumeRun?: boolean };
  undo?: () => void;
};
/** The mark of a button or card send: hold it while the history loads. */
const HOLD_WORDS = { hold: {} };
const heldBack = (undo?: () => void) => ({ hold: { undo } });
/**
 * CF-8: on a phone the context ring joins the composer from this share of
 * the window. It is the floor of the auto-compaction band (75 to 80 %), so
 * the ring shows where the member may want to act on it, and nowhere else.
 */
export const PHONE_RING_PCT = 75;

// ── Suggestion pills (CopilotKit-style starter prompts) ─────────────────

const DEFAULT_SUGGESTIONS = [
  "What can you help me with?",
  "Summarize recent activity",
  "Create a new task",
];

const AGENT_SUGGESTIONS: Record<string, string[]> = {
  // WS-27bm: the Projects chat. Scoped to the selected node by its persona.
  "projects-assistant": [
    "What is stuck here?",
    "Plan a project from a goal",
    "Write the weekly report for this space",
    "Show me the board",
  ],
  orchestrator: [
    "What can you help me with?",
    "Summarize recent activity across the company",
    "Create a task in Projects",
  ],
  "task-manager": [
    "Show my open tasks",
    "Create a new high-priority task",
    "What's due this week?",
  ],
  "crm-assistant": [
    "Show pipeline summary",
    "Create a new lead",
    "What deals are closing this month?",
  ],
  "email-assistant": [
    "Summarize my unread email",
    "What needs a reply?",
    "Draft a reply to this email",
    "Set up a rule to archive newsletters",
  ],
};

// ── Per-agent model memory ──────────────────────────────────────────────
// The helpers and the `localStorage` keys live in `lib/tierRouting.ts`
// (WS-45 S3), so a covered agent reads no stored choice and a test can
// prove it.

interface AgentChatProps {
  agentName: string;
  sessionId: string;
  /**
   * False while a parent keeps the chat mounted but hidden, as the Projects
   * dock does under a task (WS-51 S5). A hidden chat is not "open": a run
   * that ends in it marks it unread and may raise a toast. Default true.
   */
  visible?: boolean;
  /**
   * The page that this chat stands over, or null while the phone strip covers
   * the chat. The open items of a new chat read again when it changes
   * (WAIT-1a). It is not `visible`: a chat under the strip is still open.
   */
  over?: string | null;
  agentDescription?: string;
  /** Integration statuses passed from the parent. If absent, fetched on mount. */
  integrationStatuses?: IntegrationStatus[];
  /** Full agent list for mid-chat agent switching. If absent, fetched on mount. */
  availableAgents?: AgentEntry[];
  /** Persona / system prompt injected as system context (e.g. Metorite brain). */
  persona?: string;
  /** WS-67 OA-7d: the app slug of the pane (`email`). Only the assistant dock
   *  sets it. It goes in the request as `surface`, a hint for the tool packs. */
  surface?: string | null;
  /** Persistent memory lines (Mem0) injected as system context. */
  memories?: string[];
  /** When set, the conversation is saved to Mem0 on unmount under this userId. */
  memoryUserId?: string;
  /**
   * Reports conversation activity to the parent so it can enrich the session
   * list (auto-title from the first user message + last-turn preview).
   */
  onActivity?: (info: {
    firstUserMessage?: string;
    lastPreview?: string;
    messageCount: number;
  }) => void;
  /** Called when the agent writes a file via write_artifact tool. */
  onArtifact?: (entry: ArtifactEntry) => void;
  /**
   * Number of messages this session is known to have (from the sidebar list,
   * sourced from Postgres). Drives the history-loading skeleton when the local
   * cache is empty but the server still has rows to fetch.
   */
  expectedMessageCount?: number;
  /**
   * Email-app context: the currently-selected account + open email. Passed down
   * to the rich email tool cards (Save-to-Drafts / rule actions) so they can act
   * on the user's current selection. Harmless to omit — the cards also self-source
   * these ids from the agent's tool-call args.
   */
  emailContext?: { accountId?: string | null; emailId?: string | null };
  /**
   * Mailboxes the email assistant can act on, for the composer's mailbox
   * picker. Only meaningful for the email assistant — every other agent omits
   * it and the control doesn't render.
   *
   * A chat thread is not per-account (sessions are keyed by agent), so the same
   * conversation can span mailboxes. Making the active one an explicit control
   * — rather than something inherited silently from whatever the inbox happened
   * to be showing — is what stops "which inbox is it talking about?" from being
   * unanswerable, and the switch is marked in the transcript when it happens.
   *
   * `accent` is optional: the class of a colour dot beside the label, from the
   * categorical ramp (`mailboxAccent(a).dot` in the email app, EM-T8f-3).
   * Never a hex value or a raw palette class. `/chat` sends none, and then
   * the picker draws as before.
   */
  mailboxes?: { id: string; label: string; accent?: string }[];
  /** The mailbox currently in force. Controlled by the parent. */
  activeMailboxId?: string | null;
  /** Raised when the user picks a different mailbox in the composer. */
  onMailboxChange?: (id: string) => void;
  /**
   * One note above the composer, with an optional dismiss. The email chat
   * sends one when the mailbox of its scope leaves (EM-T8f-3, §11.6 case 17).
   * Optional: every other caller omits it, and nothing draws.
   */
  notice?: { text: string; onDismiss?: () => void } | null;
  /**
   * Force the model this chat runs on (e.g. the email app's assistant
   * `chat_model` setting). When set it overrides the per-agent localStorage
   * default and stays in sync as the value changes — so the surface conforms to
   * an externally-configured model rather than its own picker. Empty/undefined
   * keeps the normal per-agent picker behaviour.
   */
  model?: string;
  /**
   * Hide the in-chat model picker. Use with `model` when the model is governed
   * elsewhere (e.g. the email Assistant settings) so there's a single source of
   * truth instead of two competing controls.
   */
  lockModel?: boolean;
  /**
   * Compact layout for narrow embeds (e.g. the email app's 288px rail): trims the
   * footer disclaimer + keyboard hints to save vertical space.
   */
  compact?: boolean;
  /**
   * The full view's header slot (CO-0, owner 2026-11-02: one header row).
   * A solo chat draws its Share there, in the dock's own header, and no
   * agent row: the dock's title already names the chat. A room keeps its
   * rows, because its people and its room toggle need them.
   */
  headSlot?: HTMLElement | null;
  /**
   * The chat's chrome on a phone (WS-62 CF-8, `chat_first_surface.md` §4.8).
   * The host draws the one header row, so the agent row and the Share row
   * go. The composer keeps the field, Attach and Send, and the effort
   * choice, the context ring and the model picker move into one "…" control
   * (`ChatMoreMenu`). Share and the status live there too. Unlike `compact`,
   * it keeps the room on, because Share is a room act.
   */
  phoneChrome?: boolean;
  /**
   * CF-8: acts the host lends to the phone's "…" control, such as the
   * dock's "This chat's files". Read only with `phoneChrome`.
   */
  moreActs?: readonly { icon: string; label: string; onClick: () => void }[];
  /**
   * WS-OB GD-4: a line the shell lends, drawn above the message box (the guide's
   * step card). The chat knows nothing of it.
   */
  aboveComposer?: React.ReactNode;
  /**
   * One-shot text to drop into the composer (not auto-sent) — used by the email
   * Assistant's "Fix" flow to hand a correction prompt to the user for review.
   * Changing this value injects it; `onPendingInputConsumed` fires once applied.
   */
  pendingInput?: string;
  /**
   * WS-63 D-PZ-37: true only when `pendingInput` holds the member's own typed
   * words (the command bar's Ask). Missing or false, the words are not
   * typed: a send of them from the box carries no typed mark. The Fix prompt
   * passes nothing (`lib/typedMark.ts`).
   */
  pendingInputTyped?: boolean;
  onPendingInputConsumed?: () => void;
  /**
   * Words to SEND once, as the member's turn (D99: the shell's chat bar).
   * Unlike `pendingInput`, the member already pressed Enter in the bar. It
   * waits until the history has loaded, sends each `seq` once, and then
   * calls `onAutoSendConsumed` with `sent`, or with `kept` when the chat
   * refused the send and the words wait in the composer. A steer that the
   * server refuses later calls it again with `kept` (STU-B2c-2c).
   */
  autoSend?: { seq: number; text: string; typed?: boolean; example?: boolean; files?: readonly File[] } | null;
  onAutoSendConsumed?: (seq: number, outcome: AskOutcome) => void;
  /**
   * D99: the one assistant's name, "Metorite". The member talks to one
   * assistant and never picks an agent, so with this set the chat shows the
   * name in place of the agent's, and it offers no agent switch.
   */
  assistantName?: string;
  /**
   * The server refused this SESSION on send (another org, or a room the member
   * is not in). Return true to take the turn: no error card is drawn, and the
   * parent opens a new chat. Pass it ONLY for a session restored from storage
   * (`useAgentSessions` in hooks/useChatSessions.ts). A chat the member opened
   * on purpose omits it, and its refusal shows as an error.
   */
  onSessionRefused?: (pendingText: string) => boolean;
  /**
   * The shell opens the fresh chat that the pill "Continue in a fresh chat"
   * made (`lib/chatContinue.ts`, `one_assistant_context.md` §9 WT-2). Pass it
   * only from the shell's dock. A host that omits it draws no pill. The new
   * chat gets `text` in its composer, and nothing is sent.
   */
  onContinueHeld?: (opened: ContinueOpened) => void;
  /**
   * CO-19a (`chat_organization.md` §7.4, `lib/chatMove.ts`): move the member's
   * words and files to a new chat. Ctrl+Shift+Enter in the message box calls
   * it, and so does "Move to a new chat" in the menu of the member's newest
   * message. It resolves with nothing when the new chat opened, or with the words
   * of the refusal. Pass it only from the shell's dock, and only while
   * `CHAT_MOVE_ORGS` holds the org. With no prop, nothing changes.
   */
  onMoveToNewChat?: (move: { text: string; files: File[]; typed: boolean; via?: MoveVia }) => Promise<string | undefined>;
  /**
   * CO-19b (`chat_organization.md` §7.4, `lib/chatMoveOffer.ts`): show the
   * line "Looks like a new request · Start it in a new chat" above the
   * message box when the typed words look like a new piece of work. A tap
   * moves the message through `onMoveToNewChat`. The dock passes it only
   * while `chat_move_offer` and `chat_move` are on. With no prop, no line.
   */
  offerNewRequest?: boolean;
}

/** The `answer` of a resolved card that closed with no answer. */
const CARD_CLOSED_UNANSWERED: ReadonlySet<string> = new Set(["TIMEOUT", "CANCELLED"]);

/** How long a notice that only informs stays (task 5553). */
const PASSING_NOTICE_MS = 8000;

/** The one line a member reads when compaction fails. Nothing was removed. */
const COMPACT_FAILED_NOTICE = "Could not shorten this chat. Every message is kept.";

/** Task 5553: the place of a receipt line of a card answered now: the reply
 *  that the run writes into, and how much text it holds. */
function receiptPlaceNow(threadId: string): { afterId: string | null; cutoff?: number; step?: string; answeredAt: number } {
  const st = getSessionState(threadId);
  const afterId = receiptAnchorBeforeRun(st.messages, st.run.messageId, true);
  const reply = st.messages.find((m) => m.id === afterId && m.role === "assistant");
  return {
    afterId,
    ...(reply ? { cutoff: textSegments(reply.segments, reply.content).length } : {}),
    // ASK-1b: the step that ran then, so the coding trail can place a card.
    ...(turnPlaceOf(reply)?.step ? { step: turnPlaceOf(reply)?.step } : {}),
    answeredAt: Date.now(),
  };
}

/** ASK-1b: how long a card that shows waits before the chat asks the server
 *  whether it still waits. */
const SETTLE_CARDS_MS = 4_000;

/** The place of an answer, without the message it draws under. */
const turnPlaceFrom = ({ replyId, cutoff, step, answeredAt }: TurnPlace): TurnPlace =>
  ({ replyId, cutoff, step, answeredAt });

/** RESUME-3a: where the "Approved" line of a card that another device
 *  approved draws: under the last message before the reply that goes on.
 *  RESUME-3b: in case A the reply that goes on is the parked one, so the
 *  line draws under it. */
function lineAnchorBeforeRun(threadId: string): string | null {
  const st = getSessionState(threadId);
  return receiptAnchorBeforeRun(st.messages, st.run.messageId, goesOnInParkedReply(st.run));
}

export default function AgentChat({
  agentName,
  sessionId,
  visible = true,
  over = "",
  agentDescription,
  integrationStatuses: externalStatuses,
  availableAgents: externalAgents,
  persona,
  surface,
  memories,
  memoryUserId,
  onActivity,
  onArtifact,
  expectedMessageCount,
  emailContext,
  mailboxes,
  activeMailboxId,
  onMailboxChange,
  notice,
  model: forcedModel,
  lockModel,
  compact,
  headSlot = null,
  phoneChrome = false,
  moreActs,
  aboveComposer,
  pendingInput,
  pendingInputTyped,
  onPendingInputConsumed,
  autoSend,
  onAutoSendConsumed,
  assistantName,
  onSessionRefused,
  onContinueHeld,
  onMoveToNewChat,
  offerNewRequest = false,
}: AgentChatProps) {
  // Active agent / model can change mid-chat (VS Code Copilot style).
  const [currentAgentName, setCurrentAgentName] = useState(agentName);
  // WS-45 S3: the UI flag. Off, the model picker works as it always did.
  const tierUi = tierRoutingUiOn();
  const [currentModel, setCurrentModel] = useState(
    // With the UI flag on, the stored choice is read only once the agent is
    // known to keep its picker (the persist effect below), never for a
    // covered agent.
    () => forcedModel || (tierUi ? null : getLastModel(agentName)) || "auto",
  );
  // Conform to an externally-governed model (e.g. the email assistant's
  // `chat_model` setting) and re-sync if it changes.
  useEffect(() => {
    if (forcedModel) setCurrentModel(forcedModel);
  }, [forcedModel]);
  // ── Mailbox switches, marked in the transcript ─────────────────────
  // A thread is keyed by agent, not by account, so one conversation can span
  // mailboxes. Without a marker the assistant's standing instructions swap
  // silently mid-thread and neither the reader nor the model can tell where the
  // boundary is. Each switch is anchored to the message it followed.
  const [showMailboxMenu, setShowMailboxMenu] = useState(false);
  const [mailboxMarks, setMailboxMarks] =
    useState<{ afterId: string; label: string }[]>([]);
  const activeMailbox = mailboxes?.find((m) => m.id === activeMailboxId);
  // ── Thinking mode ──────────────────────────────────────────────────
  const [thinkMode, setThinkMode] = useState<ThinkMode>("auto");
  const [showAgentMenu, setShowAgentMenu] = useState(false);
  const [agents, setAgents] = useState<AgentEntry[]>(externalAgents ?? []);
  // RSA-3 row M: a menu draws these. A lookup by name reads `agents`.
  const offered = useMemo(() => offeredAgents(agents), [agents]);
  // True once the agent list has answered (or the parent passed one). The
  // UI flag reads coverage from it, so nothing is decided before it lands.
  const [agentsKnown, setAgentsKnown] = useState(!!externalAgents);
  const [models, setModels] = useState<UnifiedModel[]>(MODELS_FALLBACK);

  // ────────────────────────────────────────────────────────────────────────

  // Resolve the selected model's routing runtime (copilot SDK vs gateway BYOK).
  const selectedModel = models.find((m) => m.id === currentModel);
  const currentRuntime = selectedModel?.runtime ?? "copilot";

  // Resolve the active agent's metadata (runtime classification, repo link, etc.)
  // NOTE: computed here (before useAgentChat) so we can override the routing mode.
  const currentAgentEntry = agents.find((a) => a.name === currentAgentName);
  // WS-45 S3 (D90): for an agent that the backend flag covers, the platform
  // picks the tier. No picker, no models fetch, no stored choice and no
  // `model` field. The gateway stamps `tier_routed` on the agent list entry,
  // so nothing here names an agent. UI flag off: every field is as today.
  // The orchestrator (Metorite) is the one agent with an agent selector.
  const isOrchestrator = currentAgentName === "orchestrator" || currentAgentName === "metorite";
  // Coverage reads the entry of the agent that serves the run. A legacy
  // "metorite" session runs on the orchestrator, so it reads that entry
  // (review P3). UI flag off: no plan reads the entry.
  const coverageEntry = currentAgentEntry
    ?? (isOrchestrator ? agents.find((a) => a.name === "orchestrator") : undefined);
  const modelPlan = composerModelPlan({
    uiOn: tierUi,
    agentsKnown,
    entry: coverageEntry,
  });
  // The member chooses no effort and no agent for a covered agent (owner,
  // 2026-10-07, amendment of D90 §5 and §7). UI flag off: both as today.
  // Computed before the memos below, which read `modelPlan`.
  const routed = composerControls({
    uiOn: tierUi,
    agentsKnown,
    entry: coverageEntry,
    isOrchestrator,
  });
  // D99: the one assistant offers no agent switch.
  const controls = assistantName ? { ...routed, showAgentSwitch: false } : routed;

  // Fetch the unified model list (Copilot SDK + LiteLLM) once the picker is
  // live. UI flag off: on mount, as before.
  const modelsFetchedRef = useRef(false);
  useEffect(() => {
    if (!modelPlan.fetchModels || modelsFetchedRef.current) return;
    modelsFetchedRef.current = true;
    fetch("/api/models/all")
      .then((r) => r.json())
      .then((data: unknown) => {
        const d = data as { models?: UnifiedModel[] };
        if (Array.isArray(d.models) && d.models.length > 0) {
          setModels(d.models);
        }
      })
      .catch(() => {}); // Keep fallback list on error
  }, [modelPlan.fetchModels]);

  // Persist model preference per agent + track usage count.
  // Only count usage on an ACTUAL model change (not on mount or agent switch),
  // otherwise every session open inflates the "Frequently Used" ranking.
  const prevModelRef = useRef<string | null>(null);
  // UI flag on: the agent whose stored choice this mount already read.
  const restoredForRef = useRef<string | null>(null);
  useEffect(() => {
    // Don't persist/track an externally-forced model — it's governed by its own
    // setting and would otherwise overwrite the agent's own picker default.
    // A covered agent keeps no choice (WS-45 S3, §8). With the UI flag on,
    // the first live render of an agent restores its choice and writes
    // nothing over it. `modelMemoryStep` decides which, and says why.
    const step = modelMemoryStep({
      forced: !!forcedModel,
      remember: modelPlan.rememberModel,
      tierUi,
      agent: currentAgentName,
      model: currentModel,
      restoredFor: restoredForRef.current,
      readStored: () => getLastModel(currentAgentName),
    });
    restoredForRef.current = step.restoredFor;
    if (step.kind === "skip") return;
    if (step.kind === "restore") {
      prevModelRef.current = step.model;
      setCurrentModel(step.model);
      return;
    }
    setLastModel(currentAgentName, currentModel);
    if (prevModelRef.current !== null && prevModelRef.current !== currentModel) {
      incrementModelUsage(currentModel);
    }
    prevModelRef.current = currentModel;
  }, [currentModel, currentAgentName, forcedModel, tierUi, modelPlan.rememberModel]);

  // A covered agent's stored choice goes, once per mount (§8).
  useEffect(() => {
    if (!modelPlan.covered) return;
    forgetModelChoice(currentAgentName, agents);
  }, [modelPlan.covered, currentAgentName, agents]);

  // ── Model sorting: frequently used models float to the top ──────────────
  const sortedModels = useMemo(() => {
    // A covered agent reads no stored counts (WS-45 S3). UI flag off: always read.
    const usage = modelPlan.showPicker ? getModelUsage() : {};
    const topIds = Object.entries(usage)
      .sort(([, a], [, b]) => b - a)
      .slice(0, 4)
      .map(([id]) => id);
    const topSet = new Set(topIds);

    // Only promote models that are still in the list (not hidden/removed).
    const frequent = models.filter((m) => topSet.has(m.id) && m.id !== "auto");
    const rest = models.filter((m) => !topSet.has(m.id) || m.id === "auto");

    // Attach a synthetic group so the picker can render the section header.
    const withGroup = (m: UnifiedModel, group: string): UnifiedModel => ({ ...m, group });
    return [
      ...frequent.map((m) => withGroup(m, "Frequently Used")),
      ...rest,
    ];
  }, [models, modelPlan.showPicker]);
  const agentRuntime: string = currentAgentEntry?.agent_runtime ?? "maf";
  // Friendly display name (alias) for UI labels only — dispatch, localStorage
  // and routing keep using the canonical `currentAgentName`.
  const currentAgentLabel = assistantName || currentAgentEntry?.display_name || currentAgentName;
  // Assigned pixel-art avatars (name → libraryId) for the agent switcher/header.
  const agentAvatars = useAgentAvatars();

  // All named agents route through the Copilot SDK executor (/agent/run/stream)
  // regardless of the model selected. The model is forwarded as a hint for
  // BYOK provider injection in the executor. This ensures every agent gets
  // its tools + instructions even when using a custom model.
  // The orchestrator (Metorite) still uses model-driven routing for
  // fast stateless chat when LiteLLM models are selected.
  // A covered orchestrator takes the executor path too: the direct LiteLLM
  // path would skip the tier policy (WS-45 S3).
  const effectiveRuntime = isOrchestrator && !modelPlan.covered ? currentRuntime : "copilot";

  // Documents the user currently has open in the side-panel editor — folded
  // into the agent's context so it knows what the user is looking at / editing
  // and can reference or update those files. Stable snapshot per session.
  const openDocs = useSyncExternalStore(
    subscribeSidePanel,
    () => getOpenDocsForSession(sessionId),
    () => getOpenDocsForSession(sessionId),
  );

  // System context = persona + persistent memories + frontend tools + open docs
  // (sent as system message).
  const systemContext = useMemo(() => {
    const parts: string[] = [];
    if (persona) parts.push(persona);
    if (memories && memories.length > 0) {
      parts.push(
        "Memories from past conversations with this user — use them for continuity:\n" +
          memories.map((m) => `• ${m}`).join("\n")
      );
    }
    // Inject registered frontend tools into the agent's system prompt
    const toolsAddendum = buildFrontendToolsAddendum();
    if (toolsAddendum) parts.push(toolsAddendum);
    if (openDocs.length > 0) {
      parts.push(
        "The user currently has these workspace files open in the side-panel " +
          "editor and may be viewing or editing them — read them with your file " +
          "tools before referencing, and write changes back to the same path:\n" +
          openDocs.map((d) => `• ${d.path}`).join("\n"),
      );
    }
    return parts.length > 0 ? parts.join("\n\n") : undefined;
  }, [persona, memories, openDocs]);

  // Local cache (localStorage) — instant restore when re-opening a session that
  // was active in this browser. Empty when the session lives only in Postgres
  // (cache cleared, a different device, or the first time we open it here).
  // Drop stale __ERROR__ system messages saved by older builds.
  const cachedFull = useMemo(
    () =>
      (getMessages(sessionId) as ChatMessage[]).filter((m) => !isStaleErrorRow(m)),
    [sessionId],
  );
  // The composer is declared below the hook, so the run-cap restore reaches
  // it through this ref (WS-51 D-3).
  const restoreCappedRef = useRef<(text: string, typed: boolean, example: boolean) => void>(() => {});
  const restoreCappedText = useCallback(
    (text: string, typed: boolean, example: boolean) => restoreCappedRef.current(text, typed, example), []);
  // WS-63 D-PZ-37: whether a send from the box carries the typed mark. Words
  // that a program puts in the box take it away until the box is empty
  // (`lib/typedMark.ts`). A ref: only the send reads it.
  const boxMarkRef = useRef<ComposerMark>(EMPTY_BOX);
  // §18.11 step 1: the member's version of each open new-mail card that
  // they edited, by card key (`lib/redraftCard.ts`). Each steer takes the
  // newest one. The queue is declared below the hook, so its cards and its
  // dispatch reach the steer through refs.
  const cardDraftsRef = useRef(new Map<string, KeptDraft>());
  const cardPicksGetterRef = useRef<() => CardPicks | null>(() => null);
  const draftSeqRef = useRef(0);
  const cardsRef = useRef<readonly PendingConfirmation[]>([]);
  const markSentRef = useRef<(key: string, version: SentVersion) => void>(() => {});
  const takeCardDraft = useCallback((): CardDraft[] => {
    // P2: one version for EACH open new-mail card, an unedited card too.
    const drafts = pickCardDrafts(cardsRef.current, cardDraftsRef.current);
    // Each card keeps what went, so its next draft can say what changed,
    // people included.
    for (const d of drafts) {
      markSentRef.current(d.request_id, { subject: d.subject, body: d.body, to: d.to, cc: d.cc, bcc: d.bcc });
    }
    return drafts;
  }, []);
  const {
    messages, isLoading, error, sendMessage, steerMessage, stopGeneration, setMessages,
    stopping, stopError,
    outage, retryHeld, retryRefused, run,
  } = useAgentChat({
    agentName: currentAgentName,
    threadId: sessionId,
    // `null` sends no `model` field for a covered agent (WS-45 S3).
    model: modelPlan.sendModel ? currentModel : null,
    mode: effectiveRuntime,
    systemContext,
    surface,
    // A covered agent sends "auto", and the executor reads the effort from
    // the member's words (`tier_policy.turn_kind`).
    thinkMode: sentThinkMode(modelPlan.covered, thinkMode),
    onArtifact,
    // WS-51 D-3: the run cap refused the send. The words come back to the
    // composer, unless the member already typed something new.
    onRunCapped: restoreCappedText,
    // §18.11: a steer carries the member's version of each open new-mail card.
    cardDraft: takeCardDraft,
    // ASK-1 (task 5887): a steer carries the picks made so far on a waiting
    // question card. The getter is set below, where the card state lives.
    cardPicks: () => cardPicksGetterRef.current(),
    onSessionRefused,
    // Load the FULL persisted history into memory so the context sent to the
    // model and the context-usage estimate are both accurate.  We only window
    // the RENDERING (below) for performance — not the data.
    initialMessages: cachedFull,
  });

  // ── Windowed RENDERING (perf) ───────────────────────────────────────────────
  // The full conversation lives in `messages`; we render only the most recent
  // `renderLimit` to keep very long sessions snappy.  Scrolling near the top
  // reveals older messages (no refetch — they're already in memory).
  const [renderLimit, setRenderLimit] = useState(HISTORY_PAGE_SIZE);
  const hasMoreHistory = renderLimit < messages.length;
  // Scroll-position preservation when revealing older messages: holds the
  // pre-expand scrollHeight so a layout effect can keep the viewport anchored.
  const pendingPrependRef = useRef<number | null>(null);
  // Latest reveal-older fn, callable from the (deps:[]) scroll handler.
  const loadOlderHistoryRef = useRef<() => void>(() => {});

  // Reset the render window when switching sessions.
  useEffect(() => {
    setRenderLimit(HISTORY_PAGE_SIZE);
  }, [sessionId]);

  // History-loading state: always true when the sidebar says this session has
  // prior messages.  When localStorage has cached messages we show them right
  // away with a subtle "syncing…" banner; when nothing is cached we show a
  // skeleton until the DB fetch completes.  This avoids both the blank "start
  // a conversation" empty state and the jarring silent update when richer DB
  // messages replace the local cache.
  const [loadingHistory, setLoadingHistory] = useState(
    () => (expectedMessageCount ?? 0) > 0,
  );
  // Task 4419: true once the history load of this chat is over. An answer that is
  // already there then is an old answer, and it asks for no suggestion.
  const [historyDone, setHistoryDone] = useState(false);
  // The loader appears only if the load takes longer than HISTORY_LOADER_DELAY_MS.
  // A fast load used to flash a spinner and three skeleton bubbles for a
  // fraction of a second, then swap in the thread.
  const [historyLoaderVisible, setHistoryLoaderVisible] = useState(false);
  useEffect(() => {
    if (!loadingHistory) {
      setHistoryLoaderVisible(false);
      return;
    }
    const t = setTimeout(() => setHistoryLoaderVisible(true), HISTORY_LOADER_DELAY_MS);
    return () => clearTimeout(t);
  }, [loadingHistory]);

  // The hello comes without a click, so a screen reader hears its words once
  // (DESIGN_SYSTEM.md §11 M9). The line is always in the page, empty until
  // the row is there: a live region that arrives with its text is missed.
  const helloWords = messages.find((m) => isHelloRow(m.id))?.content ?? "";
  const [helloSaid, setHelloSaid] = useState("");
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- said once, from the row
    if (helloWords && announceHelloOnce(sessionId)) setHelloSaid(helloWords);
  }, [helloWords, sessionId]);

  // ── The starter pills (WS-62 CF-4, chat_first_surface.md §4.6) ──────────
  // With the chat-first flag on, the empty chat of the one assistant draws
  // its three pills from the member's My Day feed, through the feed's OWN
  // cache key. My Day reads the same key (`useFeed` in FeedCard.tsx), so a
  // feed the page already loaded costs the chat no request, and a feed the
  // chat loaded first answers My Day. The key is null until the empty state
  // shows, so a chat with messages, or another agent's chat, never reads the
  // feed. The flag is read once, as the dock reads it. No model writes a
  // starter pill: `starterPills` is the one pure rule. My Day owns the poll
  // and the focus read, so the chat only looks.
  const [chatFirst] = useState(() => chatFirstOn());
  // CF-4b: a fresh chat is empty, or holds only the day's brief (a phone's
  // first turn, CF-5) with no word from the member. The brief row has its own
  // id (`holdsOnlyBrief`), so a chat that a reminder opens is not a fresh chat.
  const briefOnly = holdsOnlyBrief(messages);
  const starterFeedWanted =
    chatFirst && isOrchestrator && !loadingHistory && (messages.length === 0 || briefOnly);
  // NDG-1 (`proactive_reach.md` §19.2): the open items of a new chat read the
  // same feed through the same key, so the two uses cost one request. With the
  // server's flag off, the list never reads the feed. The room itself is read
  // below, at the draw. The dock reads no room, so the chat list answers here.
  const newChatItemsFlag = useNewChatItemsOn();
  const newItemsFeedWanted = newChatItemsWanted({
    flagOn: newChatItemsFlag,
    isOrchestrator,
    isRoom: newChatItemsFlag && messages.length === 0 && listedAsRoom(getSessions(), sessionId),
    loadingHistory,
    messageCount: messages.length,
  });
  const starterFeed = useCachedResource<FeedAnswer>(
    starterFeedWanted || newItemsFeedWanted ? feedKey() : null,
    () => fetchFeed(),
    // The pills are examples, so they need no newer read. The list says what still waits.
    { revalidateOnFocus: newItemsFeedWanted },
  );
  useReadOnShow(visible ? over : null, newItemsFeedWanted, starterFeed.refresh);
  const starterFeedCards = starterFeed.data?.cards;
  // OB-10: a new member's fixed list is the three asks of their welcome answer.
  // Undefined while their layout loads, and then no fixed pill shows.
  const firstAsks = useFirstAsks(starterFeedWanted);
  const starters = useMemo<SuggestionItem[]>(
    () =>
      starterPills({
        chatFirst: starterFeedWanted,
        cards: starterFeedCards,
        fallback:
          firstAsks === undefined ? [] : (firstAsks ?? AGENT_SUGGESTIONS[currentAgentName] ?? DEFAULT_SUGGESTIONS),
      }).map((p) => ({ label: p.label, message: p.message, icon: p.app ? feedAppIcon(p.app) : undefined })),
    [starterFeedWanted, starterFeedCards, currentAgentName, firstAsks],
  );

  // On mount, fetch the authoritative FULL message history from Postgres and
  // sync into memory if it's richer than the local cache (more messages OR
  // longer content — refresh-recovery where persistAssistantMessage grew the
  // assistant record in-place during streaming).  The cached window paints
  // instantly; this background load keeps the full context + token estimate
  // accurate.  Rendering stays windowed regardless of how many we hold.
  useEffect(() => {
    let cancelled = false;
    // eslint-disable-next-line react-hooks/set-state-in-effect -- a new chat starts a new load
    setHistoryDone(false);
    fetchMessagesFromDb(sessionId).then((remoteRaw) => {
      if (cancelled || remoteRaw.length === 0) return;
      // Drop stale __ERROR__ system messages persisted by older builds —
      // transient errors must never resurface on reload.
      // An edit in this page removed some rows. A load that answered before
      // the gateway deleted them must not bring them back (lib/chatEdit.ts).
      const remote = withoutSuperseded(sessionId, (remoteRaw as ChatMessage[]).filter((m) => !isStaleErrorRow(m)));
      if (remote.length === 0) return;
      // The store NOW, not the render that started this load: that render
      // held no messages yet, so every load replaced the thread, and a reply
      // that had re-attached meanwhile vanished (owner report, 2026-10-19:
      // "a thinking container for a fleeting moment before it disappears").
      const cur = getSessionState(sessionId);
      const local = cur.messages;
      // The reply of a live run is the stream's own: the saved row lags it.
      // The load may have read before the gateway saved the prompt of that
      // run. The prompt then stays, before its reply (task 4146): dropping
      // it let the poll append it after the reply. `lib/chatOrder.ts` is
      // the one merge of server rows.
      const liveId = isLivePhase(cur.run.phase) ? cur.run.messageId : null;
      const hydrated = () => hydrateRows(local, remote as ChatMessage[], liveId);
      // Quick check: more messages → definitely use DB.
      if (remote.length > local.length) {
        setMessages(hydrated());
        return;
      }
      // Same count but maybe richer content?  Compare total content length,
      // tool-event counts, and CUSTOM-event counts (refresh-recovery: same id,
      // longer content).  Custom events belong in this comparison: the
      // run-boundary fold persists generative_ui / artifact cards the browser
      // may never have received (dropped SSE), and without them here a lean
      // local cache won and the very next save wrote that leanness back.
      const localTotalLen = local.reduce((sum, m) => sum + (m.content?.length ?? 0), 0);
      const remoteTotalLen = remote.reduce((sum: number, m: { content?: string }) => sum + (m.content?.length ?? 0), 0);
      const localToolCount = local.reduce((sum, m) => sum + ((m as { toolEvents?: unknown[] }).toolEvents?.length ?? 0), 0);
      const remoteToolCount = remote.reduce((sum: number, m: { toolEvents?: unknown[] }) => sum + (m.toolEvents?.length ?? 0), 0);
      const localCustomCount = local.reduce((sum, m) => sum + (m.customEvents?.length ?? 0), 0);
      const remoteCustomCount = remote.reduce((sum: number, m: { customEvents?: unknown[] }) => sum + (m.customEvents?.length ?? 0), 0);
      if (
        remoteTotalLen > localTotalLen ||
        remoteToolCount > localToolCount ||
        remoteCustomCount > localCustomCount ||
        redactionChanged(local, remote)
      ) {
        setMessages(hydrated());
      }
    }).catch(() => {}).finally(() => {
      if (cancelled) return;
      // Task 4419: the answer that the load left last is an old one. Only an
      // answer that finishes while this box is open asks for a suggestion.
      const cur = getSessionState(sessionId);
      const old = lastNonSteer(cur.messages);
      if (old?.role === "assistant" && !isLivePhase(cur.run.phase)) lastSuggestedForRef.current = old.id;
      setHistoryDone(true);
      setLoadingHistory(false);
    });
    return () => { cancelled = true; };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sessionId]);

  // Persist messages to localStorage + Postgres whenever they change.
  // We skip mid-stream placeholder messages (streaming=true, content empty)
  // to avoid saving incomplete assistant turns.  We also skip transient
  // __ERROR__ system messages so a one-off disconnect error doesn't get
  // persisted and re-displayed on every future refresh.
  useEffect(() => {
    const settled = messages.filter(
      (m) =>
        (!m.streaming || m.content.trim().length > 0) &&
        !(m.role === "system" && m.content.startsWith("__ERROR__")) &&
        // A turn the server has not answered yet (WS-51 D-3). A send that
        // the run cap refuses must leave no row.
        !m.awaitingServer,
    );
    if (settled.length === 0) return;
    const toSave: PersistedMessage[] = settled.map((m) => ({
      id: m.id,
      role: m.role,
      content: m.content,
      timestamp: m.timestamp,
      streaming: m.streaming,
      toolEvents: m.toolEvents,
      progressLines: m.progressLines,
      reasoningBlocks: m.reasoningBlocks,
      agentState: m.agentState,
      customEvents: m.customEvents,
      todos: m.todos,
      // The cards of the turn draw in stream order from these (P1-a).
      segments: segmentsForCache(m.segments, m.customEvents),
      // Carried so a run this browser watched is attributed to the agent that
      // produced it. The server owns human attribution — it stamps the
      // authenticated caller — so a human author sent here would be ignored.
      authorEmail: m.authorEmail,
      authorKind: m.authorKind,
      redacted: m.redacted,
      redactedCaps: m.redactedCaps,
    }));
    saveMessages(sessionId, toSave);
  }, [messages, sessionId]);

  const [input, setInput] = useState("");
  // One plain note under the box: a steer the server refused, or a model
  // that cannot take one. The words are back in the box when it shows.
  const [composerNotice, setComposerNotice] = useState<string | null>(null);
  // A notice that only informs goes by itself (task 5553).
  const passingRef = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const showPassingNotice = useCallback((text: string) => {
    setComposerNotice(text);
    clearTimeout(passingRef.current);
    passingRef.current = setTimeout(
      () => setComposerNotice((now) => (now === text ? null : now)), PASSING_NOTICE_MS);
  }, []);

  // A run is "active" while the ONE run state says it may still run
  // (`lib/runStatus.ts`, owner report 2026-10-19): starting, working, waiting
  // for the member, or finishing while the server answers. The server is the
  // source of truth, so a long silent tool call, a delegation, a reload and a
  // stream the proxy cut all keep it active until the run really ends. The
  // composer's Stop, the placeholder, the header dot and the status row all
  // read this one value. No indicator decides on its own.
  // A remount's "checking" offers no Stop and no "working…" until the
  // server lists the run (`isRunActiveForUi`, re-review of #1171).
  const isRunActive = isRunActiveForUi(run);
  // §18.11: a message goes as a steer now, the one path that carries the
  // member's version of a card (`cardDraft`). A plain send carries none.
  const steerOpen = sendRoute({ runActive: isRunActive, mode: effectiveRuntime }) === "steer";
  // Glass (GL-10b): the colour edge around the composer is always drawn. Its
  // state says what the run is doing, and the caller's CSS keys on it.
  const glowState = isRunActive ? (run.phase === "waiting_for_you" ? "waiting" : "live") : "rest";
  const [composerFocused, setComposerFocused] = useState(false);
  const runView = useSteadyRunView(run);

  const inputRef = useRef<HTMLTextAreaElement>(null);
  // Task 2867 (owner, 2026-11-11): on a phone, a focus() on the box opens the
  // keyboard. A press in the composer notes whether the box had focus, and
  // only then may the box take it back (`lib/composerFocus.ts`).
  const pressFocusRef = useRef(false);
  const focusAfterPress = useCallback(() => {
    const box = inputRef.current;
    if (!box) return;
    const hadFocus = pressFocusRef.current || boxHadFocus(box);
    pressFocusRef.current = false;
    if (refocusAfterPress({ touch: touchKeyboard(), hadFocus })) box.focus();
  }, []);
  const focusQuietly = useCallback(() => {
    const box = inputRef.current;
    if (box && refocusQuietly({ touch: touchKeyboard() })) box.focus();
  }, []);
  // VOX-1 (projects_ai_chat §31): the mic beside Attach. The flag decides
  // whether it shows. The transcript goes in at the caret, and the member
  // sends it. Enter and Escape in the box stop or cancel a recording.
  const voiceAvailability = useVoiceAvailability();
  const voiceRef = useRef<VoiceControls>(null);
  const [voicePhase, setVoicePhase] = useState<VoicePhase>("idle");
  // VOX-7: while the mic records or transcribes, the pickers give the row to
  // the wave. They stay mounted, so a choice and an open menu survive.
  const voiceBusy = voicePhase === "recording" || voicePhase === "transcribing";
  // The pickers may sit on a row of their own. The bar keeps the height that
  // it had when the mic asked, so the composer never shrinks.
  const barRef = useRef<HTMLDivElement>(null);
  const barLock = useRef(0);
  useEffect(() => {
    if (voicePhase === "asking") barLock.current = barRef.current?.offsetHeight ?? 0;
  }, [voicePhase]);
  // VOX-9: a dictation that ends with a send word sends the box. The effect
  // after `handleSubmit` reads this flag once the new text is in `input`.
  const dictationSendRef = useRef(false);
  const composerFormRef = useRef<HTMLFormElement>(null);
  const putDictation = useCallback((text: string, opts?: { send: boolean }) => {
    const el = inputRef.current;
    const prev = el?.value ?? "";
    const next = insertAtCaret(prev, el?.selectionStart ?? prev.length, el?.selectionEnd ?? prev.length, text);
    // D-PZ-37: the member spoke these words and did not type them. A program
    // put them in the box, so a send of the box carries no typed mark.
    boxMarkRef.current = filled(boxMarkRef.current, false);
    dictationSendRef.current = opts?.send === true;
    setInput(next.value);
    setComposerNotice(null);
    requestAnimationFrame(() => {
      const box = inputRef.current;
      if (!box) return;
      // Task 2867: dictation never opens the phone's keyboard.
      focusQuietly();
      box.setSelectionRange(next.caret, next.caret);
    });
  }, [setInput, setComposerNotice, focusQuietly]);
  // IMG-1 (projects_ai_chat §30.4): a file is a chip until the member sends.
  const att = useChatAttachments(sessionId);
  const attRef = useRef(att);
  attRef.current = att;
  const hasReadyFiles = readyFiles(att.items).length > 0;

  // ── The composer's height (owner request, 2026-10-09) ─────────────────────
  // It grows with the message up to a cap, and goes back to one line when the
  // message is sent. ⚠️ An `onInput` handler alone missed the send: clearing
  // the text is not an input event, so the box stayed tall. So the height
  // follows `input` itself. A message past the cap offers a taller editor.
  const [composerExpanded, setComposerExpanded] = useState(false);
  const [composerOverflow, setComposerOverflow] = useState(false);
  useEffect(() => {
    const el = inputRef.current;
    if (!el) return;
    const cap = composerCap(window.innerHeight, composerExpanded, window.innerWidth < PHONE_MAX_WIDTH);
    el.style.height = "auto";
    el.style.maxHeight = `${cap}px`;
    el.style.height = `${composerHeight(el.scrollHeight, cap)}px`;
    // eslint-disable-next-line react-hooks/set-state-in-effect -- measured from the DOM
    setComposerOverflow(offerExpand(el.scrollHeight, cap, composerExpanded));
  }, [input, composerExpanded]);
  // A sent (emptied) message closes the taller editor too.
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- follows the text
    if (!input) setComposerExpanded(false);
    // D-PZ-37: an empty box starts clean, so new typed words carry the mark.
    boxMarkRef.current = edited(boxMarkRef.current, input);
  }, [input]);

  // Inject one-shot external text into the composer (e.g. the email Assistant's
  // "Fix" flow hands a correction prompt here for the user to review & send).
  /* eslint-disable react-hooks/set-state-in-effect */
  useEffect(() => {
    if (pendingInput && pendingInput.trim()) {
      // D-PZ-37: the words replace the box. They carry the typed mark only
      // when the surface says that the member typed them.
      boxMarkRef.current = filled(EMPTY_BOX, pendingInputTyped === true);
      setInput(pendingInput);
      inputRef.current?.focus();
      onPendingInputConsumed?.();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pendingInput]);
  /* eslint-enable react-hooks/set-state-in-effect */
  // WS-51 D-3: a send the run cap refused gives its words back. Text the
  // member typed since then keeps its place, and the refused words follow
  // it, so nothing they wrote is lost (`mergeCappedText`).
  useEffect(() => {
    restoreCappedRef.current = (text: string, typed: boolean, example: boolean) => {
      boxMarkRef.current = filled(boxMarkRef.current, typed, example);
      // The words go in the box and the files come back as chips, never the note.
      const back = editStart(text, (p) => workspaceFileUrl(sessionIdRef.current, p));
      setInput((prev) => mergeCappedText(prev, back.words));
      if (back.items.length) attRef.current.restore(back.items);
      focusQuietly();
    };
  }, [focusQuietly]);
  const [bannerDismissed, setBannerDismissed] = useState(false);
  const [statuses, setStatuses] = useState<IntegrationStatus[]>(externalStatuses ?? []);
  const [viewerEntry, setViewerEntry] = useState<FileEntry | null>(null);
  // The pictures of the message that opened the viewer: Back and Next move between them.
  const [viewerPictures, setViewerPictures] = useState<readonly FileEntry[] | undefined>(undefined);

  // ── Context-window tracking + auto-compaction ─────────────────────────────
  // Recompute when the count changes (new message added), when the total settled
  // content length changes (streaming completed and content grew), when the model
  // changes (different context limit), or when the system context changes.
  // Using settled length (non-streaming messages only) avoids thrashing on every
  // streaming delta while still updating promptly after each turn completes.
  // Context usage reflects only the ACTIVE window (from the last compaction
  // checkpoint forward) — the same set sent to the model — so the ring drops
  // after a compaction, exactly like Claude Code / Copilot CLI.
  const activeMessages = useMemo(() => activeContextSlice(messages), [messages]);
  const settledCount = activeMessages.filter((m) => !m.streaming).length;
  const settledContentLen = useMemo(
    () => activeMessages
      .filter((m) => !m.streaming)
      .reduce((s, m) => {
        let len = m.content?.length ?? 0;
        for (const t of m.toolEvents ?? []) {
          len += (t.result?.length ?? 0) + (t.args ? JSON.stringify(t.args).length : 0);
        }
        for (const b of m.reasoningBlocks ?? []) len += b.length;
        return s + len;
      }, 0),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [activeMessages.length, settledCount],
  );
  // Real per-model context window (dynamically loaded from the gateway via
  // /api/models/all).  Falls back to the static estimate when unknown.
  // Task 5883: a covered agent fetches no models, so its window comes from
  // the agent list entry, which the gateway stamps from the AI Router.
  const currentModelContextWindow = ringContextWindow(
    modelPlan.covered, coverageEntry?.context_window, selectedModel?.contextWindow,
  );
  // A covered agent has no chosen model, so the ring estimates on the
  // default window and names no model (WS-45 S3).
  const ringModel = modelPlan.covered ? "auto" : currentModel;
  const contextUsage = useMemo(
    () => computeContextUsage(activeMessages, ringModel, systemContext, currentModelContextWindow),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [settledContentLen, activeMessages.length, ringModel, systemContext, currentModelContextWindow],
  );
  const [compacting, setCompacting] = useState(false);
  // Armed = allowed to auto-compact.  Disarmed after a compaction fires and
  // re-armed (via hysteresis) once usage falls back below the lower bound, so
  // a long conversation auto-compacts EACH time it fills up — not just once.
  const compactArmedRef = useRef(true);

  // Re-arm on session or model change so a switch (especially to a smaller
  // context window) can trigger its own auto-compaction immediately.
  useEffect(() => {
    compactArmedRef.current = true;
  }, [sessionId]);

  useEffect(() => {
    compactArmedRef.current = true;
  }, [currentModel]);

  // ── Compaction (Claude Code / Copilot CLI checkpoint model) ────────────────
  // Summarise the ACTIVE window (from the last checkpoint) into a new summary
  // checkpoint, INSERTED before the last few turns.  The full transcript stays
  // visible for scrollback; only [summary + recent turns] are sent to the model
  // and counted toward context usage.  Returns true if a checkpoint was added.
  const KEEP_LAST = 6;
  const applyCompaction = useCallback(async (): Promise<boolean> => {
    const forSession = sessionId;
    const active = activeContextSlice(messagesRef.current);
    if (active.length <= KEEP_LAST + 1) return false; // not enough to compact
    setCompacting(true);
    try {
      const res = await fetch(`/api/chat/sessions/${sessionId}/compact`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        // Summarise only the active window — bounds the summariser's input and
        // subsumes any earlier checkpoint it contains.
        body: JSON.stringify({ messages: active, keepLast: KEEP_LAST }),
      });
      const data = (await res.json().catch(() => ({}))) as {
        messages?: ChatMessage[]; compacted?: boolean; error?: string;
      };
      if (forSession !== sessionIdRef.current) return false; // session switched
      if (!res.ok || data.error) {
        // The route kept every message. Say so in one plain line (task 1128).
        setComposerNotice(COMPACT_FAILED_NOTICE);
        return false;
      }
      if (!data.compacted || !Array.isArray(data.messages)) return false;
      const summaryMsg = data.messages.find((m) => isCompactionCheckpoint(m));
      if (!summaryMsg) return false;
      setMessages((prev) => {
        if (prev.some((m) => m.id === summaryMsg.id)) return prev;
        const keep = Math.min(KEEP_LAST, prev.length);
        // Insert the checkpoint before the kept tail: active window becomes
        // [summary + last KEEP_LAST turns]; everything older stays for scrollback.
        return [...prev.slice(0, prev.length - keep), summaryMsg, ...prev.slice(prev.length - keep)];
      });
      return true;
    } catch {
      if (forSession === sessionIdRef.current) setComposerNotice(COMPACT_FAILED_NOTICE);
      return false;
    } finally {
      setCompacting(false);
    }
  }, [sessionId, setMessages]);

  // Auto-compact at 80% of the model's context window (GitHub Copilot CLI
  // parity; Claude Code uses ~83%).  75/80 hysteresis so it fires once per
  // fill-up and re-arms after a compaction drops usage.  Between turns only.
  // (A narrow 75/80 band — rather than 70/80 — re-arms even when a compaction
  // only partially reduced usage, so it can't wedge ≥80% and stop firing.)
  // Because contextUsage uses the model's REAL window, switching mid-chat to a
  // smaller-context model re-triggers compaction if the history now overflows.
  useEffect(() => {
    // GitHub Copilot SDK agents keep server-side session state and run their
    // OWN native compaction (Copilot CLI compacts ~80%); when resuming a
    // session they ignore the frontend-sent history entirely.  Running our
    // compaction there is redundant and would make the ring misleading, so we
    // defer to the SDK.  Our compaction is authoritative for MAF agents and the
    // orchestrator (stateless per request — they use the messages we send).
    if (agentRuntime === "github-copilot") return;
    if (contextUsage.pct < 75) compactArmedRef.current = true;
    if (contextUsage.pct < 80) return;
    if (isLoading || compacting) return;
    if (!compactArmedRef.current) return;
    compactArmedRef.current = false;
    void applyCompaction();
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [contextUsage.pct, isLoading, compacting, applyCompaction, agentRuntime]);

  /** Manual /compact trigger — user clicks the context ring when it's high. */
  const handleCompact = useCallback(() => {
    if (compacting || isLoading) return;
    compactArmedRef.current = false; // prevent auto-fire right after manual compact
    void applyCompaction();
  }, [compacting, isLoading, applyCompaction]);

  // ── HITL (Human-in-the-Loop) confirmation queue ────────────────────────
  // A turn can park many gated tools at once, each on its own card, so this
  // is a QUEUE keyed by request_id (`lib/confirmationQueue.ts`), never one
  // slot. A blocking card (requestId) answers by POST to
  // /api/agent/respond-input, which resumes the SAME stream. Without
  // requestId the legacy non-blocking path sends APPROVE/REJECT as a new
  // chat message.
  const [confirmations, dispatchConfirmation] = useReducer(
    confirmationReducer,
    EMPTY_CONFIRMATIONS,
  );
  // §18.11: the steer reads the queue's cards, and marks what it carried.
  useEffect(() => { cardsRef.current = confirmations.cards; }, [confirmations.cards]);
  // RESUME-3a: the request ids of the cards that waited parked in this chat.
  // Only an answer to one of them, from another tab or device, adds a line.
  const parkedCardsRef = useRef<Set<string>>(new Set());
  useEffect(() => { parkedCardsRef.current = new Set(); }, [sessionId]);
  useEffect(() => {
    if (run.phase !== "parked") return;
    for (const c of confirmations.cards) if (c.requestId) parkedCardsRef.current.add(c.requestId);
  }, [run.phase, confirmations.cards]);
  useEffect(() => {
    markSentRef.current = (key, version) => dispatchConfirmation({ type: "memberVersion", key, version });
  }, []);
  // A new-mail card reports the member's version after each edit, or null
  // when it shows its own start again.
  // Fix round 5: the member's edits of each new-mail form, by key. The CHAT
  // holds them, and not the queue, because the queue mounts again on each new
  // message and when its last card leaves. A ref: the form reads them once,
  // when it mounts.
  // Task 1893: the edits of each THREAD also live in `chatStore`, beside the card log. A chat switch
  // and a new mount of this component (another chat, the Email pane, a rail, the dock) read them back,
  // so the card that the log redraws keeps an untick. `clearCardLog` (a new run, the end of one) clears
  // them with the log. The ref is read DURING render on a switch, because a form reads its edits once,
  // when it mounts, and that can be in the same commit.
  const formEditsRef = useRef<FormEdits>(getFormEdits(sessionId) ?? NO_EDITS);
  const editsThreadRef = useRef(sessionId);
  const heldRef = useRef<ReadonlySet<string>>(new Set());
  if (editsThreadRef.current !== sessionId) {
    editsThreadRef.current = sessionId;
    formEditsRef.current = getFormEdits(sessionId) ?? NO_EDITS;
    heldRef.current = new Set();
  }
  const onFormEdits = useCallback((key: string, value: FormEdit) => {
    formEditsRef.current = formEditsReducer(formEditsRef.current, { key, value });
    keepFormEdits(sessionId, formEditsRef.current);
  }, [sessionId]);
  const savedFormEdits = useCallback((key: string) => formEditsRef.current.get(key), []);
  useEffect(() => {
    // Only a card that LEFT the queue in this thread loses its edits: an answer, a slot that a draft
    // took, a slot that ended. The reset of a chat switch is not that: it empties the queue, and the
    // card log then redraws the card. `heldRef` starts empty on a switch, so nothing counts as left.
    const now = heldKeys(confirmations);
    const next = closedEdits(formEditsRef.current, heldRef.current, now);
    heldRef.current = now;
    if (next !== formEditsRef.current) {
      formEditsRef.current = next;
      keepFormEdits(sessionId, next);
    }
  }, [confirmations, sessionId]);
  const onCardDraft = useCallback((key: string, draft: CardDraft | null) => {
    if (draft) cardDraftsRef.current.set(key, { draft, seq: ++draftSeqRef.current });
    else cardDraftsRef.current.delete(key);
  }, []);
  // §18.11 step 7: "The draft did not change." shows for a moment, and the
  // slot then closes, as a card that closed with no answer does.
  const hasUnchanged = confirmations.cards.some((c) => c.redraft === "unchanged");
  useEffect(() => {
    if (!hasUnchanged) return;
    const t = setTimeout(() => dispatchConfirmation({ type: "closeUnchanged" }), UNCHANGED_CLOSE_MS);
    return () => clearTimeout(t);
  }, [hasUnchanged]);
  // Rejects held for Undo (`lib/rejectHold.ts`). A session switch or an
  // unmount sends every held REJECT at once: the rule that keeps a run from
  // parking. The cleanup runs before `sessionIdRef` moves on.
  const [rejectHold] = useState(() => createRejectHold());
  const heldCardsRef = useRef(new Map<string, PendingConfirmation>());
  useEffect(() => () => { rejectHold.flushAll(); }, [sessionId, rejectHold]);
  // A closed tab inside the window sends the held REJECT too. The POST is
  // `keepalive`, so the browser finishes it after the page is gone.
  useEffect(() => {
    const flush = () => rejectHold.flushAll();
    window.addEventListener("pagehide", flush);
    return () => window.removeEventListener("pagehide", flush);
  }, [rejectHold]);

  // ── HITL elicitation state (VS Code ask_questions parity) ────────────
  // When requestId is set the tool is blocking (MAF Tier 2 path — the
  // agent is parked on a Future).  The answer must be POSTed to
  // /api/agent/respond-input to resume the SAME stream, identical to the
  // native ask_user flow below.  When requestId is absent (Copilot SDK
  // path), the answer is sent as a new chat message.
  const [elicitation, setElicitation] = useState<{
    questions: ElicitationQuestion[];
    requestId?: string;
    /** The member answered and the run took it: the one line the card
     *  shows (`answerSummary`). The card waits no more. The run's end
     *  clears it, as it clears a waiting card. */
    answered?: string;
    /** The member pressed "Not now" (`lib/declineAnswer.ts`). The card
     *  locks and reads "Not answered". The run's end clears it. */
    declined?: boolean;
    /** Task 5535: the message the card was answered (or declined) under.
     *  The folded card stays there, at its place in time, and a newer card
     *  draws below it (`cardSlots`). */
    at?: string;
    /** Task 5538: the reply it was answered inside (`cardInTurn`). */
    replyId?: string;
    cutoff?: number;
    step?: string;
    answeredAt?: number;
    /** ASK-1b: where the run asked it. A folded card stands there. */
    asked?: TurnPlace;
    /** The member's picks, so a card that mounts again shows them. */
    picks?: ElicitationAnswers;
  } | null>(null);

  // ── Native ask_user state (Copilot SDK on_user_input_request) ────────
  // This prompt BLOCKS the agent run; the answer is POSTed to
  // /api/agent/respond-input to resume the SAME stream.
  const [userInput, setUserInput] = useState<{
    requestId: string;
    question: string;
    choices: string[];
    allowFreeform: boolean;
    /** As for `elicitation`: the answer, once the run took it. */
    answered?: string;
    /** As for `elicitation`: the member pressed "Not now". */
    declined?: boolean;
    /** As for `elicitation`: the message it was answered under. */
    at?: string;
    /** As for `elicitation` (task 5538 and ASK-1b). */
    replyId?: string;
    cutoff?: number;
    step?: string;
    answeredAt?: number;
    asked?: TurnPlace;
    picks?: ElicitationAnswers;
  } | null>(null);

  // The words of each answer this session sent to a blocking generative-UI
  // card, by `request_id`, so a card that remounts keeps its choice and stays
  // locked (`lib/askAnswers.ts`, review round 1 P2-c).
  const [askAnswers, setAskAnswers] = useState<ReadonlyMap<string, string>>(() => new Map());

  // ASK-1b: ask the server about these cards, and take away each one that the
  // server PROVES to wait no more (`fetchSettledAsks`). A card that no list
  // names proves nothing, and neither does a failed read, so it stays. It
  // sends no answer to any run, so nothing is ever approved here. The id is
  // not remembered as resolved, so a card that the server sends again shows.
  const settleCards = (threadId: string, ids: readonly string[]) => {
    void fetchSettledAsks(threadId, ids).then((settled) => {
      if (sessionIdRef.current !== threadId) return;
      for (const id of settled) {
        settledRef.current.add(id);
        dispatchConfirmation({ type: "settled", requestId: id });
        // A question goes as in RESUME-3a step 7: the turn of its answer says it.
        setElicitation((prev) => (prev?.requestId === id && prev.answered === undefined && !prev.declined ? null : prev));
        setUserInput((prev) => (prev?.requestId === id && prev.answered === undefined && !prev.declined ? null : prev));
      }
    });
  };

  // ASK-1b: the order in which the cards came, by request id. A replay sends
  // the cards in the same order, so a reload and a second tab agree.
  const [arrivals, setArrivals] = useState<ReadonlyMap<string, number>>(() => new Map());
  const cameAt = (id: string | undefined): number => (id ? arrivals.get(id) : undefined) ?? Number.MAX_SAFE_INTEGER;

  // The cards that the server proved to wait no more, in this chat.
  const settledRef = useRef<Set<string>>(new Set());
  useEffect(() => { settledRef.current = new Set(); }, [sessionId]);

  // Subscribe to agent events for HITL detection. The subscriber is kept in a
  // ref too, so a card the server hands back (WS-51 S2, below) takes the SAME
  // path as a card from the stream.
  const hitlSubscriber: Parameters<typeof useAgentEvents>[0] = {
    onCustomEvent: ({ name, value, threadId, place: asked }) => {
      // The subscriber registry is global — ignore events from any session
      // other than the one this chat is showing, so a background run on a
      // different agent never injects its question card / HITL state here.
      if (threadId && threadId !== sessionId) return;
      if (name === "confirmation_requested" || name === "elicitation_requested" || name === "user_input_requested") {
        const id = String((value as { request_id?: unknown } | null)?.request_id ?? "");
        if (id) setArrivals((prev) => (prev.has(id) ? prev : new Map(prev).set(id, prev.size)));
      }
      if (name === "confirmation_requested") {
        dispatchConfirmation({ type: "requested", value });
      }
      // The server closed a card: answered, timed out or cancelled. A replay
      // carries this too, so an answered card never comes back.
      // Task 3827: the card was approved, and the tool then refused the write
      // (the object changed after the card). Its line must not read "Approved".
      if (name === CONFIRMATION_NOT_DONE && value && typeof value === "object") {
        const rid = (value as Record<string, unknown>).request_id;
        if (rid) dispatchConfirmation({ type: "notDone", requestId: String(rid) });
      }
      // SBX-3b: the result of each row of a held sandbox card goes on the
      // receipt line of that card.
      if (name === CONFIRMATION_ROW_RESULTS) {
        const results = rowResultsFromEvent(value);
        if (results) dispatchConfirmation({ type: "rowResults", ...results });
      }
      if (name === CONFIRMATION_RESOLVED && value && typeof value === "object") {
        const rid = (value as Record<string, unknown>).request_id;
        const answer = (value as Record<string, unknown>).answer;
        // The closing answer goes with it: a new-mail card that a chat
        // message closed (REVISED) stays as the slot of its new draft (§18.11).
        if (rid) {
          // RESUME-3a: a card that waited parked here, and that another tab or
          // device approved, leaves with "Approved". Its line draws under the
          // last message before the reply that goes on now.
          const elsewhere = parkedCardsRef.current.has(String(rid));
          dispatchConfirmation({
            type: "resolved", requestId: String(rid),
            ...(typeof answer === "string" ? { answer } : {}),
            ...(elsewhere ? { elsewhere: true, afterId: lineAnchorBeforeRun(sessionId), answeredAt: Date.now() } : {}),
          });
        }
        // An answer from anywhere (another tab, another member of a room)
        // locks the blocking card too. A timeout or a cancel is no answer:
        // that card stays open, and a click on it goes out as a message.
        if (rid && typeof answer === "string" && answer && !CARD_CLOSED_UNANSWERED.has(answer)) {
          setAskAnswers((prev) => new Map(prev).set(String(rid), answer));
        }
      }
      // WT-6a: an approved archive card names its row. The receipt of that
      // card, in this chat only, offers Undo (`lib/archiveUndo.ts`).
      if (name === CONFIRMATION_UNDO) {
        const offer = archiveUndoFromEvent(value);
        if (offer) dispatchConfirmation({ type: "undoOffered", ...offer });
      }
      // ASK-1 (task 5887): the server closed a question card. It folds in
      // each tab, so no tab keeps a card that the run moved past.
      // The folded card keeps the place it has now (`answeredPlace`, task
      // 5535), so it never moves to the foot of a later turn (ASK-1b).
      const foldQuestion = (
        rid: string,
        fold: ReturnType<typeof questionResolvedFold>,
        place: ReturnType<typeof answeredPlace> = answeredPlace(),
      ) => {
        if (!rid || !fold) return;
        // The card stands where the run asked it (`asked`). The place of the
        // fold is the second choice: after a reload the saved reply can
        // already hold what came later. With no pick to show, the title row
        // reads "Answered" alone, so the fold gives an empty summary.
        const shut = <T extends { requestId?: string; answered?: string; declined?: boolean; asked?: TurnPlace }>(prev: T | null): T | null =>
          !prev || prev.requestId !== rid || prev.answered !== undefined || prev.declined ? prev
            : fold === "declined" ? { ...prev, ...place, ...prev.asked, declined: true }
              : { ...prev, ...place, ...prev.asked, answered: fold === "chat" ? ANSWERED_IN_CHAT : "" };
        setElicitation(shut);
        setUserInput(shut);
        // A blocking generative-UI card folds through the answered set.
        setAnsweredAsks((prev) => (prev.has(rid) ? prev : new Set(prev).add(rid)));
        setAskAnswers((prev) => (prev.has(rid) ? prev
          : new Map(prev).set(rid, fold === "declined" ? DECLINED_ANSWER
            : fold === "chat" ? ANSWERED_IN_CHAT : "Answered")));
      };
      if (name === QUESTION_RESOLVED && value && typeof value === "object") {
        foldQuestion(
          String((value as Record<string, unknown>).request_id ?? ""),
          questionResolvedFold((value as Record<string, unknown>).answer),
        );
      }
      // ASK-1b (owner report, 2026-12-10): the run wrote model output after a
      // question, and no `question_resolved` came (a card of a run before
      // ASK-1, replayed by an attach after a reload). The server's row is the
      // truth: each moved question whose row reads answered or closed folds
      // as answered. A parked card has no such row, and stays open.
      if (name === QUESTION_MOVED && value && typeof value === "object") {
        const ids = (value as { request_ids?: unknown }).request_ids;
        const moved = Array.isArray(ids) ? ids.filter((x): x is string => typeof x === "string") : [];
        if (moved.length && threadId) {
          // The place of the card now, before the run writes on.
          const place = answeredPlace();
          void fetchSettledAsks(threadId, moved).then((settled) => {
            if (sessionIdRef.current !== threadId) return;
            for (const rid of settled) foldQuestion(rid, questionResolvedFold("ANSWERED"), place);
          });
        }
      }
      // The same for an approval card that a replay wrote past. Only the
      // server's proof closes it. It leaves with no answer sent, and typed
      // words never approve it. The server proves only the cards of this
      // member, so a card that asks another member of a room stays.
      if (name === APPROVAL_MOVED && value && typeof value === "object" && threadId) {
        const ids = (value as { request_ids?: unknown }).request_ids;
        settleCards(threadId, Array.isArray(ids) ? ids.filter((x): x is string => typeof x === "string") : []);
      }
      if (name === "elicitation_requested" && value && typeof value === "object") {
        const v = value as Record<string, unknown>;
        const qs = v.questions;
        const reqId = v.request_id ? String(v.request_id) : undefined;
        if (Array.isArray(qs) && qs.length > 0) {
          // ASK-1b: a replay of a card that this chat shows as answered keeps
          // it answered, with the member's picks.
          setElicitation((prev) => (prev && reqId && prev.requestId === reqId && (prev.answered !== undefined || prev.declined)
            ? prev
            : { questions: qs as ElicitationQuestion[], requestId: reqId, asked }));
        }
      }
      if (name === "user_input_requested" && value && typeof value === "object") {
        const v = value as Record<string, unknown>;
        const requestId = String(v.request_id ?? "");
        const question = String(v.question ?? "");
        if (requestId && question) {
          setUserInput((prev) => (prev && prev.requestId === requestId && (prev.answered !== undefined || prev.declined)
            ? prev
            : {
              requestId,
              question,
              choices: Array.isArray(v.choices)
                ? (v.choices as unknown[]).map(String)
                : [],
              allowFreeform: v.allowFreeform !== false,
              asked,
            }));
        }
      }
      // Immersive generative UI (surface:"panel") — auto-open in the side
      // panel as it arrives, Claude-artifacts style. The transcript keeps a
      // compact re-open chip (MessageBubble). Only a live event opens it, so
      // a history load never does. The id is the chip's id
      // (`lib/genUiPanel.ts`), so one element is one tab, and it opens once
      // (`autoOpenGenUI`, task 6442).
      if (name === "generative_ui" && isPanelView(value)) {
        autoOpenGenUI({
          id: genUiPanelId(value),
          title: genUiPanelTitle(value),
          sessionId,
          spec: value,
        });
      }
      // A skill tool asked the open page to act (`acb_skills.frontend_tools`,
      // H-164). The page registered the handler through `useFrontendTool`;
      // an unregistered name is a page that is not open, and is ignored.
      if (name === "frontend_tool") {
        void runFrontendToolEvent(value);
      }
      // Interaction from a panel-surface generative UI (SidePanelEditor emits
      // through the global bus — it has no direct line to this component's
      // send/HITL plumbing).
      if (name === "genui_panel_action" && value && typeof value === "object") {
        const v = value as Record<string, unknown>;
        const message = typeof v.message === "string" ? v.message : "";
        if (!message) return;
        const spec = (v.spec && typeof v.spec === "object"
          ? v.spec : {}) as Record<string, unknown>;
        const reqId = typeof spec.request_id === "string" ? spec.request_id : "";
        if (reqId) {
          postRespondInput(
            { request_id: reqId, answer: message, was_freeform: true },
            () => submitText(message, HOLD_WORDS),
            // A "drop" sends the answer as a message, so it is never lost.
            // "answered" (HRD-16) sends nothing: someone answered it first.
            (outcome) => { if (resendsAnswer(outcome)) submitText(message, HOLD_WORDS); },
          );
        } else {
          submitText(message, HOLD_WORDS);
        }
      }
    },
    // §18.11 step 7: any end of a run ends a slot of a redraft, and a blocking
    // card stays as it is (`runRested`).
    onRunRested: ({ threadId }) => {
      if (threadId && threadId !== sessionId) return;
      dispatchConfirmation({ type: "runRested" });
    },
    onRunFinalized: ({ threadId }) => {
      if (threadId && threadId !== sessionId) return;
      // Clear any stale HITL state when a run completes — a finished
      // run can never be waiting on input anymore.  Only clear a BLOCKING
      // confirmation (requestId, parked on a Future): a non-blocking one must
      // persist until the user answers (its answer is a new chat message).
      dispatchConfirmation({ type: "runFinalized" });
      // Only clear elicitation when the agent was BLOCKED on a Future
      // (requestId present, MAF Tier 2 path).  For the Copilot SDK
      // non-blocking path (no requestId), the card must persist until
      // the user submits — clearing here makes it vanish mid-interaction.
      setElicitation((prev) => prev && prev.requestId ? null : prev);
      setUserInput((prev) => prev && prev.requestId ? null : prev);
      // A run that PARKED on a card also ends here (WS-51 S2). While the
      // thread still needs the member, ask the server again for its cards.
      setPendingAskTick((n) => n + 1);
    },
  };
  useAgentEvents(hitlSubscriber);

  // Keep a live ref to messages so the unmount handler can save the latest.
  const messagesRef = useRef<ChatMessage[]>(messages);
  useEffect(() => {
    messagesRef.current = messages;
  }, [messages]);

  // The latest sendMessage, for callbacks that must not re-create on each
  // render (the card answer path above).
  const sendMessageRef = useRef(sendMessage);
  useEffect(() => { sendMessageRef.current = sendMessage; }, [sendMessage]);
  // The steer and the route, for a card answer's resend (review of #942).
  const steerMessageRef = useRef(steerMessage);
  useEffect(() => { steerMessageRef.current = steerMessage; }, [steerMessage]);
  const resendRouteRef = useRef({ runActive: isRunActive, mode: effectiveRuntime });
  useEffect(() => {
    resendRouteRef.current = { runActive: isRunActive, mode: effectiveRuntime };
  }, [isRunActive, effectiveRuntime]);

  // Live ref to the current sessionId so async callbacks (e.g. /compact) can
  // bail if the user switched sessions while the request was in flight.
  const sessionIdRef = useRef(sessionId);
  useEffect(() => {
    sessionIdRef.current = sessionId;
  }, [sessionId]);

  const hitlRef = useRef(hitlSubscriber);
  useEffect(() => { hitlRef.current = hitlSubscriber; });

  // A chat that mounts again (the Email pane, a rail, the dock) draws the
  // cards of the run in flight again (`getCardLog`, CI regression of
  // #1171). The run still waits on them, and the stream that read them may
  // still read the run, so no replay comes. The queue keys each card by its
  // request id, so a card never draws twice.
  //
  // A card redraws as WAITING only when nothing says it is settled
  // (`planCardRedraw`, review of #1171, P1). An answered card draws as
  // answered, with the answer. A question the run moved past draws nothing:
  // another tab answered it. And where the server keeps pending asks, a card
  // it does not list settles (the effect below).
  const redrawnRef = useRef<{ all: Set<string>; waiting: Set<string> }>({ all: new Set(), waiting: new Set() });
  useEffect(() => {
    const all = new Set<string>();
    const waiting = new Set<string>();
    redrawnRef.current = { all, waiting };
    const emit = (name: string, value: unknown, place?: TurnPlace) =>
      hitlRef.current.onCustomEvent?.({ name, value, threadId: sessionId, place });
    for (const c of planCardRedraw(getCardLog(sessionId))) {
      if (c.kind === "confirmation") {
        all.add(c.requestId);
        emit("confirmation_requested", c.value);
        if (c.waiting) waiting.add(c.requestId);
        else emit(CONFIRMATION_RESOLVED, { request_id: c.requestId, ...(c.answer ? { answer: c.answer } : {}) });
        continue;
      }
      // Settled elsewhere, with no answer of this tab to show: nothing waits.
      if (!c.waiting && c.answer === undefined && !c.declined) continue;
      all.add(c.requestId);
      if (c.waiting) waiting.add(c.requestId);
      emit(c.kind === "elicitation" ? "elicitation_requested" : "user_input_requested", c.value, c.place);
      if (c.waiting) continue;
      const settled = { answered: c.declined ? undefined : c.answer, declined: c.declined || undefined, ...c.kept };
      if (c.kind === "elicitation") {
        setElicitation((prev) => (prev?.requestId === c.requestId ? { ...prev, ...settled } : prev));
      } else {
        setUserInput((prev) => (prev?.requestId === c.requestId ? { ...prev, ...settled } : prev));
      }
    }
  }, [sessionId]);

  // ── A durable "needs input" (WS-51 S2, `lib/pendingAsks.ts`) ─────────
  // The cards of this chat that still wait on the server: a run that parked,
  // a run a restart killed, or a reload. Fetched ONLY while the shared poller
  // says this thread needs the member, and again when a run ends then. The
  // server says that only with `CHAT_DURABLE_ASKS` on, so with the flag off
  // this sends no request at all (review of #813).
  // A card that comes back answers through `postRespondInput`, and the
  // gateway's 409 `run_restarted` turns the answer into a new run.
  const [pendingAskTick, setPendingAskTick] = useState(0);
  // WS-51 S5: this chat shows, so it is read. A run that ends here while the
  // tab shows marks nothing, and raises no toast (`lib/runSignals.ts`).
  useChatOpen(visible ? sessionId : null);
  const threadNeedsInput = useThreadNeedsInput(sessionId);
  useEffect(() => {
    if (!sessionId || !threadNeedsInput) return;
    let stale = false;
    const forSession = sessionId;
    void fetchPendingAsksOrNull(forSession).then((asks) => {
      if (stale || sessionIdRef.current !== forSession) return;
      for (const card of cardsToRestore(asks ?? [])) {
        hitlRef.current.onCustomEvent?.({ name: card.name, value: card.value, threadId: forSession });
      }
      // The server is the authority on what waits: a card redrawn from the
      // log as waiting that its real list does not hold settles.
      for (const id of cardsToSettle(asks, redrawnRef.current.waiting)) {
        redrawnRef.current.waiting.delete(id);
        dispatchConfirmation({ type: "resolved", requestId: id });
        setElicitation((prev) => (prev?.requestId === id && prev.answered === undefined ? null : prev));
        setUserInput((prev) => (prev?.requestId === id && prev.answered === undefined ? null : prev));
      }
    });
    return () => { stale = true; };
  }, [sessionId, threadNeedsInput, pendingAskTick]);

  // RESUME-3a step 7: the server stopped listing a parked thread. Another tab
  // or device answered its card, or the card closed. Once the run rests, ask
  // the server ONCE for what still waits, and settle each card that shows as
  // waiting and is not on the list. A continuation that runs first closes the
  // card itself, with "Approved", through its `confirmation_resolved`.
  const parkedWaitRef = useRef(false);
  const askCheckDueRef = useRef(false);
  const runRests = !isLivePhase(run.phase) && run.phase !== "parked";
  useEffect(() => {
    parkedWaitRef.current = false;
    askCheckDueRef.current = false;
  }, [sessionId]);
  useEffect(() => {
    if (threadNeedsInput) {
      if (run.phase === "parked") parkedWaitRef.current = true;
      return;
    }
    if (parkedWaitRef.current) {
      parkedWaitRef.current = false;
      askCheckDueRef.current = true;
    }
    if (!askCheckDueRef.current || !runRests || !sessionId) return;
    askCheckDueRef.current = false;
    const forSession = sessionId;
    const waiting = waitingCardIds(
      confirmations.cards,
      [
        elicitation && elicitation.answered === undefined && !elicitation.declined ? elicitation.requestId : null,
        userInput && userInput.answered === undefined && !userInput.declined ? userInput.requestId : null,
      ],
      redrawnRef.current.waiting,
    );
    if (waiting.size === 0) return;
    void fetchPendingAsksOrNull(forSession).then((asks) => {
      if (sessionIdRef.current !== forSession) return;
      for (const id of cardsToSettle(asks, waiting)) {
        redrawnRef.current.waiting.delete(id);
        dispatchConfirmation({ type: "resolved", requestId: id });
        setElicitation((prev) => (prev?.requestId === id && prev.answered === undefined ? null : prev));
        setUserInput((prev) => (prev?.requestId === id && prev.answered === undefined ? null : prev));
      }
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- the cards are read at the check, not watched
  }, [sessionId, threadNeedsInput, run.phase, runRests]);

  // HITL cards are per-session component state — clear them on a session
  // switch so a question raised in session A never renders in (or gets its
  // answer routed from) session B.  The event subscriber above already
  // filters incoming events by threadId; this handles the card that was
  // ALREADY showing when the user switched.  Reset-during-render (not an
  // effect) — React's "adjusting state when a prop changes" pattern.
  // The `request_id`s of blocking generative-UI asks the member answered in
  // this session. The pin above the composer reads it (`lib/askPin.ts`), so
  // an answered picker stops waiting before the run's next event lands.
  const [answeredAsks, setAnsweredAsks] = useState<ReadonlySet<string>>(() => new Set());

  const [hitlSession, setHitlSession] = useState(sessionId);
  if (hitlSession !== sessionId) {
    setHitlSession(sessionId);
    dispatchConfirmation({ type: "reset" });
    setElicitation(null);
    setUserInput(null);
    setArrivals(new Map());
    setAnsweredAsks(new Set());
    setAskAnswers(new Map());
  }

  // POST a blocking-HITL answer to /api/agent/respond-input.
  //
  // A failure that can pass on a retry (a network fault, a 5xx) RESTORES the
  // card: the agent is still parked on its Future server-side, and the old
  // fire-and-forget `.catch(() => {})` left a blocked run with no card and no
  // error (a dead conversation). A 4xx does NOT restore it. A 409 says no
  // question waits on that id, and a restored card got a 409 on every click
  // (2026-10-06). `settle` hears "ok" or "drop" (`lib/respondInput.ts`).
  //
  // A 409 `run_restarted` (incident 2026-10-09): the run that asked died
  // with an app update. The gateway hands back the question and the answer
  // as ONE message, and this sends it, with a notice that says why. The
  // caller then hears "resent" and sends nothing of its own.
  //
  // A 409 `answered_once` (HRD-16, owner decision 2026-11-23): a run already
  // took an answer for this card, from another device or a double tap. The
  // caller hears "answered" and sends NOTHING: no message, no run. A notice
  // says that someone answered it, unless the card's own line says so
  // (`answeredLine`, the confirmation receipt). Task 4036: when the member's
  // own answer was taken, the notice says so, and `settle` hears `answeredBy`.
  const postRespondInput = useCallback(
    (
      payload: { request_id: string; answer: string; was_freeform: boolean; declined?: boolean },
      restoreCard: (reason?: string) => void,
      settle?: (
        outcome: "ok" | "drop" | "resent" | "answered", reason?: string, answeredBy?: AnsweredBy,
        /** Task 5642: what the gateway did with a Send on a parked email card. */
        card?: CardActResult,
      ) => void,
      /** A held Reject sends for the session that held it (`lib/rejectHold.ts`). */
      sessionOverride?: string,
      /** The card draws its own "someone answered it" line, so no notice. */
      answeredLine?: boolean,
    ) => {
      const forSession = sessionOverride ?? sessionIdRef.current;
      // The account this tab drew the card for. The route refuses the answer
      // when the browser is signed in to another account now (WS-51 S2).
      const drawnFor = boundIdentity();
      void sendRespondInputResult({ ...payload, thread_id: forSession, as: drawnFor }).then(({ outcome, resend, display, otherAccount, reason, resumed, answeredBy, card }) => {
        // RESUME-3a: the late Approve started a continuation run. The run
        // state of its thread hears it, and the run list is asked at once, so
        // the attach starts. No envelope goes and no notice draws.
        if (resumed) {
          dispatchRun(forSession, {
            type: "resumed", at: Date.now(), runId: resumed.runId,
            ...(resumed.messageId ? { messageId: resumed.messageId } : {}),
            // RESUME-3b: case A goes on in the parked reply, under its run id.
            ...(resumed.sameReply ? { sameReply: true } : {}),
          });
          refreshLiveRuns();
        }
        // Only touch the cards if the user is still on the session that asked.
        if (sessionIdRef.current !== forSession) return;
        if (otherAccount) {
          setMessages((prev) => [...prev.filter((m) => m.id !== `other-account-${payload.request_id}`), {
            id: `other-account-${payload.request_id}`,
            role: "system",
            content: `__ERROR__${JSON.stringify({ code: "answer_in_other_account", ref: null, raw: otherAccount })}`,
            timestamp: Date.now(),
          }]);
        }
        // The card says why, beside its buttons (UXD-3). An other-account
        // refusal has its own notice above.
        if (outcome === "retry") { restoreCard(otherAccount ? undefined : reason); return; }
        if (outcome === "answered") {
          // Task 5553: the notice says it and goes. It was a message at the end
          // of the thread, under the answer, for good.
          if (!answeredLine) showPassingNotice(answeredBy === "you" ? ANSWERED_BY_YOU_TEXT : ANSWERED_ONCE_TEXT);
          settle?.("answered", reason, answeredBy, card);
          return;
        }
        if (resend) {
          // The model reads the envelope. The member reads the answered
          // card (owner report, 2026-10-13, `lib/cardAnswer.ts`). An old
          // gateway sends no display, so the envelope is parsed instead.
          // The notice and the card follow what became of the send, so the
          // notice never says "went" for an answer that did not go
          // (review of #942, `resendPlan`).
          const cardAnswer = display ?? parseCardAnswerEnvelope(resend);
          const finish = (outcome: ResendOutcome) => {
            if (sessionIdRef.current !== forSession) return;
            const plan = resendPlan(outcome);
            if (plan.notice) {
              const code = plan.notice;
              setMessages((prev) => [...prev.filter((m) => m.id !== `restarted-${payload.request_id}`), {
                id: `restarted-${payload.request_id}`,
                role: "system",
                content: `__ERROR__${JSON.stringify({ code, ref: null, raw: "" })}`,
                timestamp: Date.now(),
              }]);
            }
            if (plan.card === "keep") restoreCard();
            else settle?.("resent");
          };
          // A run is live in this thread (#920): the answer STEERS it, the
          // same path as the composer's Send, so the live run reads it now.
          // The server folds it in, or starts a run when that one has ended.
          const steer = () => {
            void steerMessageRef.current(resend, { cardAnswer }).then((out) => {
              if (out.kind === "refused" && sessionIdRef.current === forSession) setComposerNotice(out.notice);
              finish(resendOutcomeOfSteer(out.kind));
            });
          };
          const route = sendRoute(resendRouteRef.current);
          if (route === "steer") { steer(); return; }
          if (route === "unsupported") {
            // The direct model path takes no steer. The card stays open.
            setComposerNotice(STEER_UNSUPPORTED_CARD);
            finish("refused");
            return;
          }
          void sendMessageRef.current(resend, {
            cardAnswer,
            // A run that started between the route and the send: steer it.
            onSettled: (outcome) => (outcome === "busy" ? steer() : finish(outcome)),
          });
          return;
        }
        settle?.(outcome, reason, undefined, card);
      });
    },
    [setMessages, showPassingNotice],
  );


  // The send queue is gone (owner, 2026-10-12): a message sent during a run
  // steers it. A browser can still hold words an older build queued for this
  // session. They go into the box ONCE and the stored queue is cleared, so
  // nothing the member typed is lost and nothing sends by itself.
  useEffect(() => {
    const left = takeLeftoverQueue(sessionId);
    if (!left) return;
    // An older build queued them, and no mark came with them (D-PZ-37).
    boxMarkRef.current = filled(boxMarkRef.current, false);
    // eslint-disable-next-line react-hooks/set-state-in-effect -- a one-time move out of storage
    setInput((prev) => mergeCappedText(prev, left));
  }, [sessionId]);

  // Save messages on beforeunload so partial streams survive browser close.
  useEffect(() => {
    const handleUnload = () => {
      const msgs = messagesRef.current;
      const settled = msgs.filter(
        (m) =>
          (!m.streaming || m.content.trim().length > 0) &&
          !(m.role === "system" && m.content.startsWith("__ERROR__")),
      );
      if (settled.length === 0) return;
      const toSave: PersistedMessage[] = settled.map((m) => ({
        id: m.id,
        role: m.role,
        content: m.content,
        timestamp: m.timestamp,
        toolEvents: m.toolEvents,
        progressLines: m.progressLines,
        reasoningBlocks: m.reasoningBlocks,
        agentState: m.agentState,
        customEvents: m.customEvents,
        todos: m.todos,
        segments: segmentsForCache(m.segments, m.customEvents),
        // Without these the notice of a hidden reply opens as a normal reply.
        redacted: m.redacted,
        redactedCaps: m.redactedCaps,
      }));
      // Use sendBeacon for reliable delivery during page unload. A beacon
      // cannot see its answer, so it does not go to a session whose saves a
      // 403 stopped (task 5635). The local cache below still keeps the turns.
      const blocked = isSaveBlocked(sessionId);
      const payload = toSave.filter((m) => !m.redacted).map((m) => ({
        id: m.id,
        role: m.role,
        content: m.content,
        timestamp: m.timestamp,
        tool_events: m.toolEvents ?? [],
        progress_lines: m.progressLines ?? [],
        reasoning: serializeReasoning(m.reasoningBlocks),
        agent_state: m.agentState ?? null,
        custom_events: m.customEvents ?? [],
        todos: m.todos ?? [],
        ...(m.authorKind === "agent"
          ? { author_kind: "agent", author_email: m.authorEmail }
          : {}),
      }));
      if (!blocked && payload.length > 0) {
        try {
          navigator.sendBeacon(
            `/api/chat/sessions/${sessionId}/messages`,
            JSON.stringify(payload)
          );
        } catch { /* best-effort */ }
      }
      // Also save to the local cache synchronously, in the member's namespace.
      cacheMessages(sessionId, toSave);
    };
    window.addEventListener("beforeunload", handleUnload);
    window.addEventListener("pagehide", handleUnload);
    return () => {
      window.removeEventListener("beforeunload", handleUnload);
      window.removeEventListener("pagehide", handleUnload);
    };
  }, [sessionId]);

  // Report activity to the parent for session-list enrichment (title + preview).
  const onActivityRef = useRef(onActivity);
  useEffect(() => {
    onActivityRef.current = onActivity;
  }, [onActivity]);
  useEffect(() => {
    if (!onActivityRef.current) return;
    // Only enrich on SETTLED turns. This effect runs on every streamed token;
    // firing onActivity (which PATCHes the session row in Postgres) per token
    // spammed dozens of writes per turn. Skip while the last message is still
    // streaming — the title/preview only need to reflect settled content.
    if (messages[messages.length - 1]?.streaming) return;
    const firstUser = messages.find((m) => m.role === "user" && m.content.trim());
    const lastAssistant = [...messages]
      .reverse()
      .find((m) => m.role === "assistant" && m.content.trim());
    const counted = messages.filter(
      (m) => (m.role === "user" || m.role === "assistant") && m.content.trim(),
    ).length;
    if (counted === 0) return;
    onActivityRef.current({
      firstUserMessage: firstUser ? wordsOfMessage(firstUser.content) : undefined,
      // The notice of a hidden reply is for this reader only, and the preview
      // belongs to the whole chat.
      lastPreview: lastAssistant?.redacted ? undefined : lastAssistant?.content,
      messageCount: counted,
    });
  }, [messages]);

  // Persist the DEFAULT agent's turns to Mem0 on unmount (H-236 follow-up).
  // Each turn names its own agent, so a switch mid-chat changes nothing. The
  // gateway extracts every named agent's turns at the run's end, and it skips
  // a covered run. See lib/chatMemorySave.ts.
  useEffect(() => {
    return () => {
      saveConversationOnUnmount({ memoryUserId, threadId: sessionIdRef.current, messages: messagesRef.current });
    };
  }, [memoryUserId]);

  // Fetch integration statuses if not passed from parent
  useEffect(() => {
    if (externalStatuses) { setStatuses(externalStatuses); return; }
    fetch(`/api/integrations/status?agent=${encodeURIComponent(currentAgentName)}`)
      .then((r) => r.json())
      .then((data: unknown) => { if (Array.isArray(data)) setStatuses(data as IntegrationStatus[]); })
      .catch(() => {});
  }, [currentAgentName, externalStatuses]);

  // Fetch available agents for the switcher if not provided by parent
  useEffect(() => {
    if (externalAgents) { setAgents(externalAgents); setAgentsKnown(true); return; }
    fetch("/api/agent/list")
      .then((r) => r.json())
      .then((data: unknown) => { if (Array.isArray(data)) setAgents(data as AgentEntry[]); })
      .catch(() => {})
      // Known on an error too: the static fallback marks no agent covered.
      .finally(() => setAgentsKnown(true));
  }, [externalAgents]);

  // Refresh statuses once a NEW assistant message has SETTLED (credentials may
  // have just been saved).  Gate on the message id + agent so we DON'T refetch
  // on every streaming delta — `messages` changes on every token, and the old
  // unguarded version fired this request dozens of times per response.
  const lastStatusKeyRef = useRef<string>("");
  useEffect(() => {
    const last = lastNonSteer(messages);
    if (last?.role !== "assistant" || last.streaming) return;
    const key = `${last.id}:${currentAgentName}`;
    if (lastStatusKeyRef.current === key) return;
    lastStatusKeyRef.current = key;
    fetch(`/api/integrations/status?agent=${encodeURIComponent(currentAgentName)}`)
      .then((r) => r.json())
      .then((data: unknown) => { if (Array.isArray(data)) setStatuses(data as IntegrationStatus[]); })
      .catch(() => {});
  }, [messages, currentAgentName]);

  // Only what this agent itself requires. The gateway's platform-level github
  // prerequisite is not the agent's, and it raised a false banner in every chat.
  const missingMandatory = missingAgentIntegrations(statuses);

  // ── Smart follow-up suggestions (LLM-generated, contextual) ───────
  // Task 4419: the top follow-up is the gray text in the empty box
  // (`lib/chatGhost.ts`). Each member gets the request, once for each
  // finished answer. No gate: the "Follow up" pills and their switch are gone.
  // Each list names its answer, so an old list never shows under a new answer.
  const [followUpFor, setFollowUpFor] = useState<{ id: string; items: string[] } | null>(null);
  const lastSuggestedForRef = useRef<string>("");
  const followUpCtrlRef = useRef<AbortController | null>(null);
  // Only a closed chat stops the request. A later change of `messages` must not
  // cut it, because the answer is already marked as asked.
  useEffect(() => () => followUpCtrlRef.current?.abort(), []);
  useEffect(() => {
    if (isLoading || !historyDone) return;
    const last = lastNonSteer(messages);
    if (last?.role !== "assistant" || !last.content.trim() || last.streaming) return;
    // The hello and the day's brief have their own chips and starter pills.
    if (isHelloRow(last.id) || (briefOnly && starterFeedWanted)) return;
    if (lastSuggestedForRef.current === last.id) return; // already fetched
    lastSuggestedForRef.current = last.id;
    const lastUser = [...messages].reverse().find((m) => m.role === "user");
    const ctrl = new AbortController();
    followUpCtrlRef.current = ctrl;
    const answerId = last.id;
    requestFollowUps(
      {
        userMessage: lastUser?.content ?? "",
        assistantMessage: last.content.slice(0, 4000),
        agentName: currentAgentName,
      },
      ctrl.signal,
    )
      .then((items) => {
        if (items.length > 0) setFollowUpFor({ id: answerId, items });
      })
      .catch(() => {});
  }, [messages, isLoading, historyDone, currentAgentName, briefOnly, starterFeedWanted]);

  // The gray text in the empty box (task 4419). `ghostHidden` holds the key of
  // the suggestion that the member hid (a key, a paste, Esc or Tab), so it stays
  // hidden for this answer and returns for the next.
  const ghostId = useId();
  const [ghostHidden, setGhostHidden] = useState("");
  const ghostLast = lastNonSteer(messages);
  const ghostAnswerId =
    ghostLast?.role === "assistant" && ghostLast.content.trim() && !ghostLast.streaming && !isHelloRow(ghostLast.id)
      ? ghostLast.id
      : undefined;
  const ghostIsExample = messages.length === 0 || (briefOnly && starterFeedWanted);
  const ghostBase = ghostSuggestion({
    scope: sessionId,
    busy:
      isLoading || isRunActive || loadingHistory || !!outage || voicePhase !== "idle" ||
      interruptedTurn(messages) !== null,
    starting: ghostIsExample,
    starter: starters[0]?.message,
    answerId: ghostAnswerId,
    followUps: followUpFor,
  });
  const ghost = ghostShown(ghostBase, input, ghostHidden);

  // ── Smart auto-scroll + scroll-to-bottom button ─────────────────────
  const threadRef = useRef<HTMLDivElement>(null);
  const [showScrollBtn, setShowScrollBtn] = useState(false);
  const isNearBottomRef = useRef(true);

  // Track whether user has scrolled away from the bottom
  useEffect(() => {
    const el = threadRef.current;
    if (!el) return;
    let lastTop = el.scrollTop;
    const onScroll = () => {
      // Only a scroll up leaves the bottom (`lib/stickToBottom.ts`).
      const nearBottom = nearAfterScroll(isNearBottomRef.current, lastTop, el);
      lastTop = el.scrollTop;
      isNearBottomRef.current = nearBottom;
      setShowScrollBtn(showJumpToBottom(nearBottom));
      // Near the top → lazy-load the previous page of history.
      if (el.scrollTop < 140) loadOlderHistoryRef.current();
    };
    el.addEventListener("scroll", onScroll, { passive: true });
    return () => el.removeEventListener("scroll", onScroll);
  }, []);

  // Stick to the bottom on every change of size, not only on a new message
  // (`lib/stickToBottom.ts`, owner 2026-10-10). An approval card comes from
  // the confirmation queue, not from `messages`, so the effect below never
  // saw it: the card drew below the fold of a member who sat at the bottom,
  // and the pin then pointed at it. A fold by hand keeps its place.
  const contentRef = useRef<HTMLDivElement>(null);
  const lastManualToggleRef = useRef(Number.NEGATIVE_INFINITY);
  // NDG-1: a new chat with the flag on stays at its top, so nothing is cut.
  // This effect stays above the two that stick to the bottom.
  const keepTopRef = useRef(false);
  useEffect(() => {
    // Leaving that state, the thread lands at its end again.
    if (keepTopRef.current && !newItemsFeedWanted) isNearBottomRef.current = true;
    keepTopRef.current = newItemsFeedWanted;
    if (newItemsFeedWanted && threadRef.current) threadRef.current.scrollTop = 0;
  }, [newItemsFeedWanted]);
  useEffect(() => {
    const thread = threadRef.current;
    const content = contentRef.current;
    if (!thread || !content) return;
    return attachStickToBottom(thread, content, {
      getNearBottom: () => !keepTopRef.current && isNearBottomRef.current,
      // The button follows the flag, as `onScroll` keeps it (review round 1):
      // a fold by hand can leave the bottom with no scroll event.
      setNearBottom: (near) => {
        isNearBottomRef.current = near;
        setShowScrollBtn(showJumpToBottom(near));
      },
      lastManualToggleAt: () => lastManualToggleRef.current,
    });
  }, []);

  // Auto-scroll only when the user is near the bottom.  Use "auto" (instant),
  // NOT "smooth": this fires on every streamed token, and queuing a smooth-
  // scroll animation per token causes visible stutter during long responses.
  // Each of these scrolls the thread only. `scrollIntoView` also scrolled each
  // box above the thread, and so it could shift the page (owner report,
  // 2026-10-10, `src/lib/scrollWithin.ts`).
  useEffect(() => {
    if (!keepTopRef.current && isNearBottomRef.current) {
      scrollToEnd(threadRef.current, "auto");
    }
  }, [messages]);

  // When the USER sends a new message, snap to the bottom even if they had
  // scrolled up to read history — otherwise sending looks like it did nothing.
  const userMessageCount = useMemo(
    () => messages.reduce((n, m) => (m.role === "user" ? n + 1 : n), 0),
    [messages],
  );
  useEffect(() => {
    if (userMessageCount === 0) return;
    isNearBottomRef.current = true;
    scrollToEnd(threadRef.current, "auto");
  }, [userMessageCount]);

  const scrollToBottom = useCallback(() => {
    scrollToEnd(threadRef.current, "smooth");
  }, []);

  // ── Reveal older history (scroll-up) — expand the render window ────────────
  // The full conversation is already in memory; this just renders more of it.
  const loadOlderHistory = useCallback(() => {
    if (renderLimit >= messages.length) return;
    const el = threadRef.current;
    pendingPrependRef.current = el ? el.scrollHeight : null; // anchor viewport
    setRenderLimit((r) => Math.min(r + HISTORY_PAGE_SIZE, messages.length));
  }, [renderLimit, messages.length]);

  // Keep the scroll-handler-callable ref pointing at the latest closure.
  useEffect(() => {
    loadOlderHistoryRef.current = loadOlderHistory;
  }, [loadOlderHistory]);

  // After revealing older messages, keep the viewport anchored where the user
  // was reading (offset by the height that was just added at the top).
  React.useLayoutEffect(() => {
    if (pendingPrependRef.current != null) {
      const el = threadRef.current;
      if (el) el.scrollTop += el.scrollHeight - pendingPrependRef.current;
      pendingPrependRef.current = null;
    }
  }, [renderLimit, messages]);

  // The slice of messages actually rendered (most recent `renderLimit`).
  const visibleMessages = useMemo(
    () => (messages.length > renderLimit ? messages.slice(-renderLimit) : messages),
    [messages, renderLimit],
  );
  // WT-2: the newest settled turn that the server marked as held.
  const continueOfferId = useMemo(() => newestOfferId(visibleMessages), [visibleMessages]);

  // A steer the server refused gives its words back, and says why. Text the
  // member typed since then keeps its place (`mergeCappedText`).
  const giveBack = useCallback((text: string, notice: string, typed: boolean, example: boolean) => {
    boxMarkRef.current = filled(boxMarkRef.current, typed, example);
    const back = editStart(text, (p) => workspaceFileUrl(sessionIdRef.current, p));
    setInput((prev) => mergeCappedText(prev, back.words));
    if (back.items.length) attRef.current.restore(back.items);
    setComposerNotice(notice);
    focusQuietly();
  }, [focusQuietly]);

  // §18.10 (owner, 2026-11-03): a chip of a new-mail card puts its words in
  // the box and focuses it. It sends nothing. A program put the words there,
  // so they carry no typed mark (D-PZ-37). Words the member typed stay.
  const suggestToComposer = useCallback((text: string, example = false) => {
    boxMarkRef.current = filled(boxMarkRef.current, false, example);
    setInput((prev) => mergeCappedText(prev, text));
    inputRef.current?.focus();
  }, []);

  // Task 4419: Tab, or the chip, puts the gray text in the box. It sends
  // nothing, and the words carry no typed mark (`suggestToComposer`). The caret
  // goes to the end. The box is empty, so no word of the member is lost.
  const acceptGhost = useCallback(() => {
    if (!ghost) return;
    setGhostHidden(ghost.key);
    // In an empty chat the gray text is the first example question (task 7135).
    suggestToComposer(ghost.text, ghostIsExample);
    requestAnimationFrame(() => {
      const box = inputRef.current;
      if (box) box.setSelectionRange(box.value.length, box.value.length);
    });
  }, [ghost, ghostIsExample, suggestToComposer]);

  /**
   * Send words. While a run is live they STEER it (owner, 2026-10-12,
   * `lib/chatSteer.ts`): the run goes on, its partial reply stays, and no
   * second stream opens. Returns false when the words were not taken, so
   * the box keeps them.
   *
   * WS-63 D-PZ-37: `opts.typed` is the ONE typed mark. Only the composer's
   * send and the shell's Ask field (one box with the composer) pass it. A
   * pill, a choice, a card action, a feed starter, a retry and the Fix
   * prompt call this with no mark (`lib/typedMark.test.ts`).
   */
  // HRD-17c: the sends that wait for the history. In memory only, per mount.
  // The deadline gives the words back: the sender's `undo`, or the box.
  const loadingHistoryRef = useRef(loadingHistory);
  loadingHistoryRef.current = loadingHistory;
  const holdRef = useRef<HistoryHold<HeldSend> | null>(null);
  const giveBackHeldRef = useRef<(dropped: HeldSend[]) => void>(() => {});
  giveBackHeldRef.current = (dropped) => {
    for (const h of dropped) {
      if (h.undo) h.undo();
      else {
        // A held example that comes back is still an example (task 7135).
        boxMarkRef.current = filled(boxMarkRef.current, h.opts.typed === true, h.opts.example === true);
        setInput((prev) => mergeCappedText(prev, h.text));
      }
    }
  };
  if (holdRef.current === null) {
    holdRef.current = createHistoryHold<HeldSend>((dropped) => giveBackHeldRef.current(dropped));
  }
  // A send held for this thread never posts into another: drop it on a switch
  // or an unmount.
  useEffect(() => {
    const hold = holdRef.current;
    return () => hold?.clear();
  }, [sessionId]);
  const submitText = useCallback(
    // `opts.onKept` (STU-B2c-2c): a steer that the server refuses later gives
    // the words back to the box, and this tells the sender so.
    // `opts.hold` (HRD-17c): a button or a card passes it. While the history
    // loads, the words wait in memory and go out after the load, once. The
    // typed box and the chat bar never pass it (they keep their words).
    (text: string, opts?: { typed?: boolean; example?: boolean; onKept?: () => void; hold?: { undo?: () => void }; assumeRun?: boolean }): boolean => {
      const trimmed = text.trim();
      // Guard ALL senders (suggestion pills, MCQ choices, HITL card submits,
      // the email "Fix" flow) — not just the textarea form — against sending
      // while history is still hydrating from Postgres, which would clobber the
      // about-to-be-replaced messages array.
      if (!trimmed) return false;
      // The CURRENT state, from a ref: a call that comes after a round trip
      // holds the closure of the click, and the load may be done by then.
      if (loadingHistoryRef.current) {
        if (!opts?.hold) return false;
        holdRef.current?.hold({
          text: trimmed,
          opts: { typed: opts.typed, example: opts.example, onKept: opts.onKept },
          undo: opts.hold.undo,
        });
        return true;
      }
      setComposerNotice(null);
      // `assumeRun` (HRD-17c): a later held send meets the run that the first
      // one just started, which this render has not seen yet.
      const route = opts?.assumeRun === true && !isRunActive
        ? sendRoute({ runActive: true, mode: effectiveRuntime })
        : sendRoute({ runActive: isRunActive, mode: effectiveRuntime });
      const mark = sendMark(opts);
      if (route === "send") {
        void (mark ? sendMessage(trimmed, mark) : sendMessage(trimmed));
        return true;
      }
      if (route === "unsupported") {
        setComposerNotice(STEER_UNSUPPORTED);
        return false;
      }
      void (mark ? steerMessage(trimmed, mark) : steerMessage(trimmed)).then((out) => {
        if (out.kind === "refused") giveBack(trimmed, out.notice, opts?.typed === true, opts?.example === true);
        if (out.kind === "refused") opts?.onKept?.();
      });
      return true;
    },
    [isRunActive, effectiveRuntime, sendMessage, steerMessage, giveBack]
  );

  // HRD-17c: the held sends go out in order, once each, through submitText,
  // so `sendRoute` still picks send or steer. `release` empties the hold, so
  // a re-render or a StrictMode double effect sends nothing twice. This effect
  // sits before the chat bar's effect, so the older words go first.
  useEffect(() => {
    if (loadingHistory) return;
    (holdRef.current?.release() ?? []).forEach((h, i) => {
      const withRun = { ...h.opts, assumeRun: drainAssumesRun(i, false) };
      const sent = submitText(h.text, withRun);
      if (!sent) giveBackHeldRef.current([h]);
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loadingHistory]);

  // D99: the chat bar's words, sent once each, after the history loads. The
  // ref holds the last seq sent, so a re-render or a remount of the same
  // chat never sends it twice (the store also drops it, `consumeAsk`).
  // It is a set and not the last number: an ask and a moved message (CO-19a)
  // count from different bases, so a lower seq can come later.
  const autoSentRef = useRef(new Set<number>());
  // CO-19a: a moved message with files waits here while its files upload in
  // this chat. The effect after this one sends it once, when no chip uploads.
  const movedSendRef = useRef<{ seq: number; text: string; typed: boolean } | null>(null);
  useEffect(() => {
    if (!autoSend || loadingHistory) return;
    if (autoSentRef.current.has(autoSend.seq)) return;
    autoSentRef.current.add(autoSend.seq);
    if (autoSend.files && autoSend.files.length > 0) {
      movedSendRef.current = { seq: autoSend.seq, text: autoSend.text, typed: autoSend.typed === true };
      att.add([...autoSend.files]);
      return;
    }
    // Refused (a live run that cannot take a steer): the words wait in the
    // composer with the notice, as a refused steer does. The field that sent
    // them has already cleared, so they must not vanish (review, 2026-10-14).
    // D-PZ-37: the Ask field is one box with the composer, so its typed
    // words carry the mark. A start pill of the field sends none.
    const askTyped = autoSend.typed === true;
    // STU-B2c-2c: the sender learns what became of the words. A card says
    // "Sent to the chat" only after a send, never while they wait in the box.
    const seq = autoSend.seq;
    const onKept = () => onAutoSendConsumed?.(seq, "kept");
    const sent = submitText(autoSend.text, askTyped ? { typed: true, onKept } : autoSend.example === true ? { example: true, onKept } : { onKept });
    if (!sent) {
      boxMarkRef.current = filled(boxMarkRef.current, askTyped, autoSend.example === true);
      setInput((prev) => mergeCappedText(prev, autoSend.text));
    }
    onAutoSendConsumed?.(seq, sent ? "sent" : "kept");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [autoSend?.seq, loadingHistory]);
  // CO-19a: the moved message goes out once its files are ready, as the
  // member's own send with files would (`composeMessage`). A failed upload
  // keeps the words in the box beside the chip, so nothing is lost.
  useEffect(() => {
    const moved = movedSendRef.current;
    if (!moved || att.items.length === 0 || isUploading(att.items)) return;
    movedSendRef.current = null;
    const keep = () => {
      boxMarkRef.current = filled(boxMarkRef.current, moved.typed);
      setInput((prev) => mergeCappedText(prev, moved.text));
    };
    if (hasFailed(att.items)) {
      keep();
      onAutoSendConsumed?.(moved.seq, "kept");
      return;
    }
    const sent = submitText(composeMessage(moved.text, att.items), moved.typed ? { typed: true } : undefined);
    if (sent) att.clear();
    else keep();
    onAutoSendConsumed?.(moved.seq, sent ? "sent" : "kept");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [att.items]);

  /** Stop: it halts the run. There is no "stop and send". */
  // Task 6228: the cancel names what asked for it, for the server's log. A
  // click passes its event, which is no source, so it reads as the button.
  const handleStop = useCallback((source?: unknown) => {
    // One cancel at a time: Esc during "Stopping" does not send a second.
    if (stopping) return;
    void stopGeneration(cancelSourceOf(source) ?? "stop_button");
  }, [stopGeneration, stopping]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (loadingHistory || !canSendMessage(input, att.items)) return;
    // `answerTyped` is defined below, where the question state is read. A
    // submit runs after the render, so it is in scope.
    // WS-63 D-PZ-37: the ONE send that sets the typed mark, unless words
    // that the member did not type sit in the box (`boxMarkRef`).
    const mark = composerMark(boxMarkRef.current);
    // A message with files is the member's words, then the note that names the
    // files (`composeMessage`). It never answers a question card.
    const withFiles = att.items.length > 0;
    const sent =
      (!withFiles && answerTyped(input)) ||
      submitText(withFiles ? composeMessage(input, att.items) : input, mark);
    if (sent) {
      setInput("");
      att.clear();
    }
    // Task 2867: a closed phone keyboard stays closed after Send.
    focusAfterPress();
  };
  // CO-19a: Ctrl+Shift+Enter moves the words and the files to a new chat. The
  // old chat keeps nothing of them, and a running reply there runs on.
  const movingRef = useRef(false);
  // CO-19b: the offer line calls it too, with `via` "offer".
  const handleMove = async (via: MoveVia) => {
    if (!onMoveToNewChat || movingRef.current) return;
    if (isUploading(att.items)) {
      setComposerNotice(MOVE_COPY.uploading);
      return;
    }
    if (loadingHistory || !canSendMessage(input, att.items)) return;
    const files = att.filesOf(att.items);
    if (!files) {
      setComposerNotice(MOVE_COPY.files);
      return;
    }
    movingRef.current = true;
    const words = input.trim();
    const refused = await onMoveToNewChat({ text: words, files, typed: composerTyped(boxMarkRef.current), via });
    movingRef.current = false;
    if (refused) {
      setComposerNotice(refused);
      return;
    }
    setInput("");
    att.clear();
  };
  // VOX-9: the member said "send" at the end. The words are in `input` now,
  // so the form submits them through `handleSubmit`, as the Send button does.
  useEffect(() => {
    if (!dictationSendRef.current) return;
    dictationSendRef.current = false;
    composerFormRef.current?.requestSubmit();
  }, [input]);

  // Collapse the auto-grown textarea back to one line whenever the input is
  // cleared. The auto-grow sets the height IMPERATIVELY on the `onInput` event
  // (see the textarea below); clearing `input` via React state does NOT fire
  // `onInput`, so without this the empty composer stays as tall as the
  // just-sent multi-line message — it looks like a giant blank box while the
  // agent is processing. Keyed on `input === ""` so it never fights the
  // grow-on-type path.
  useEffect(() => {
    if (input === "" && inputRef.current) {
      inputRef.current.style.height = "auto";
    }
  }, [input]);

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    // Task 4419: Tab takes the gray text while it shows, and only then. Shift+Tab
    // and a Tab with no gray text keep their usual meaning. Esc and a typed
    // key hide it. Enter in the empty box sends nothing (`canSendMessage`).
    const ghostAct = ghostKey(
      { key: e.key, shiftKey: e.shiftKey, ctrlKey: e.ctrlKey, metaKey: e.metaKey, altKey: e.altKey, isComposing: e.nativeEvent.isComposing },
      !!ghost,
    );
    if (ghostAct === "accept") {
      e.preventDefault();
      acceptGhost();
      return;
    }
    if (ghostAct === "hide" && ghost) {
      setGhostHidden(ghost.key);
      if (e.key === "Escape") {
        e.preventDefault();
        return;
      }
    }
    // VOX-1: while the mic records, Enter stops it and Escape cancels it.
    // Neither sends: the transcript goes in the box first.
    if (voicePhase === "recording" && e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      voiceRef.current?.stop();
      return;
    }
    if ((voicePhase === "recording" || voicePhase === "asking") && e.key === "Escape") {
      e.preventDefault();
      voiceRef.current?.cancel();
      return;
    }
    // CO-19a: Ctrl+Shift+Enter (Cmd+Shift+Enter on a Mac) moves the message
    // to a new chat, only while the dock passes the move. Enter never moves.
    if (onMoveToNewChat && moveKey({ ...e, isComposing: e.nativeEvent.isComposing })) {
      e.preventDefault();
      void handleMove("key");
      return;
    }
    // Enter sends and Shift+Enter is a new line (owner, 2026-10-31). On a
    // touch keyboard Enter stays a new line (`enterSends`, lib/chatSteer.ts).
    if (enterSends({ ...e, isComposing: e.nativeEvent.isComposing }, touchKeyboard())) {
      e.preventDefault();
      handleSubmit(e as unknown as React.FormEvent);
      return;
    }
    // Esc stops a live run, only from an empty box: with text, Esc keeps its
    // usual meaning and the words stay (owner, 2026-10-12).
    if (e.key === "Escape" && primaryAction({ runActive: isRunActive && !loadingHistory, hasText: !!input.trim() || hasReadyFiles }) === "stop") {
      e.preventDefault();
      handleStop("esc");
    }
  };

  /** Send an MCQ choice the user clicked. */
  const handleChoice = useCallback(
    (choice: string) => {
      submitText(choice, HOLD_WORDS);
    },
    [submitText]
  );

  /** Send a tapped example question: a starter pill, or the hello's own. It
   *  finishes the Get started step, and a choice in a reply does not. */
  const handleExample = useCallback(
    (question: string) => {
      submitText(question, HOLD_EXAMPLE);
    },
    [submitText]
  );

  /** Resolve a BLOCKING generative-UI interaction (emit_generative_ui with
   *  hitl:true — the run is parked on a server Future keyed by request_id).
   *  Resumes the SAME stream via /api/agent/respond-input; on failure falls
   *  back to sending the answer as a normal message so it's never lost. */
  const handleGenUiHitl = useCallback(
    (requestId: string, answer: string) => {
      setAnsweredAsks((prev) => {
        const next = new Set(prev);
        next.add(requestId);
        return next;
      });
      setAskAnswers((prev) => new Map(prev).set(requestId, answer));
      // HRD-17c: at the deadline the card is no longer "answered", so the
      // member can answer it again.
      const hold = {
        hold: {
          undo: () => {
            setAnsweredAsks((prev) => {
              const next = new Set(prev);
              next.delete(requestId);
              return next;
            });
            setAskAnswers((prev) => {
              const next = new Map(prev);
              next.delete(requestId);
              return next;
            });
          },
        },
      };
      postRespondInput(
        { request_id: requestId, answer, was_freeform: true },
        () => submitText(answer, hold),
        // HRD-16: only a "drop" sends the answer. "answered" sends nothing.
        (outcome) => { if (resendsAnswer(outcome)) submitText(answer, hold); },
      );
    },
    [postRespondInput, submitText]
  );

  // "Not now" on a blocking generative-UI card (`lib/declineAnswer.ts`). The
  // card reads the decline from the answer map, so it stays declined on a
  // remount. A decline that cannot pass now (a network fault, a 5xx) opens
  // the card again. A 4xx keeps it declined: no run waits on it, and a
  // decline sends nothing as a message.
  const handleGenUiDecline = useCallback(
    (requestId: string) => {
      setAnsweredAsks((prev) => new Set(prev).add(requestId));
      setAskAnswers((prev) => new Map(prev).set(requestId, DECLINED_ANSWER));
      postRespondInput(declineBody(requestId), () => {
        setAnsweredAsks((prev) => {
          const next = new Set(prev);
          next.delete(requestId);
          return next;
        });
        setAskAnswers((prev) => {
          const next = new Map(prev);
          next.delete(requestId);
          return next;
        });
      });
    },
    [postRespondInput]
  );

  // Stable callbacks for MessageBubble so React.memo can skip re-rendering
  // unchanged messages (per-message closures used to defeat the memoization —
  // every message re-ran ReactMarkdown on every streamed token).
  const handleFileOpen = useCallback((entry: FileEntry, pictures?: readonly FileEntry[]) => {
    setViewerEntry(entry);
    // A tap on Back or Next calls this with no list, so the list stays.
    if (pictures) setViewerPictures(pictures);
  }, []);
  // An edit REPLACES the last user message (owner, 2026-10-09). It stops a
  // run in flight and waits for the stop, then starts one new run that takes
  // the old message's place. It never appends and never steers, so the thread
  // has no fork (`lib/chatEdit.ts`, `gateway/chat_supersede.py`).
  const runActiveRef = useRef(isRunActive);
  useEffect(() => { runActiveRef.current = isRunActive; }, [isRunActive]);
  // Resolves with null when the server accepted the edit, or the reason it
  // refused. The composer stays open with the text on a refusal.
  const handleEditLast = useCallback(async (messageId: string, content: string): Promise<string | null> => {
    // A silent null here closed the composer as if the edit had gone through,
    // and nothing happened (task 1653). Say why, and keep the text.
    if (loadingHistory) return EDIT_LOADING;
    const out = await submitEdit(
      {
        threadId: sessionId,
        getMessages: () => messagesRef.current,
        isRunning: () => runActiveRef.current,
        stop: () => stopGeneration("edit"),
        send: (text, opts) => new Promise<EditOutcome>((resolve) => {
          void sendMessage(text, { ...opts, onEditOutcome: resolve });
        }),
      },
      messageId,
      content,
    );
    return out.ok ? null : out.reason;
  }, [loadingHistory, sessionId, stopGeneration, sendMessage]);
  // CO-19a, the second chance (§7.3): "Move to a new chat" in the menu of the
  // member's newest message. The existing undo removes the turn first, then
  // the same words move. The entry shows only when the reply made no write
  // (`moveOffered`), so the move never repeats a write. A message with files shows none.
  // A plain function on purpose: only the newest message gets it, so the memo
  // of the other bubbles holds.
  const handleMoveSent = async (m: ChatMessage) => {
    if (!onMoveToNewChat || movingRef.current) return;
    const words = moveWords(m.content);
    if (!words) return;
    movingRef.current = true;
    const removed = await requestSupersede(sessionId, m.id);
    if (!removed.ok) {
      movingRef.current = false;
      setComposerNotice(MOVE_COPY.undo);
      return;
    }
    const drop = dropFrom(messagesRef.current, m.id);
    setMessages((prev) => prev.filter((x) => !drop.has(x.id)));
    const refused = await onMoveToNewChat({ text: words, files: [], typed: m.typed === true, via: "menu" });
    movingRef.current = false;
    if (refused) {
      // The turn already left this chat. The words come back to the box, so
      // the member can send them here or try the move again.
      setComposerNotice(refused);
      setInput((prev) => mergeCappedText(prev, words));
    }
  };
  // The ONE retry path (`lib/chatRetry.ts`): an answer's "Retry" and a failed
  // turn's error-card "Retry" both land here.
  const handleRetryMessage = useCallback((m: ChatMessage) => {
    // A refused request goes again as the same turn, or the refused load
    // goes again (task 5635, `useAgentChat`'s `retryRefused`).
    if (retryRefused(m.id)) return;
    const plan = retryPlan(messagesRef.current, m.id);
    if (!plan) return;
    // Regenerate: drop this turn AND its prompt, then re-send — no duplicate
    // user+assistant pair on top of the old (rejected or failed) turn.
    setMessages((prev) => prev.filter((x) => !plan.drop.includes(x.id)));
    submitText(plan.resend, HOLD_WORDS);
  }, [submitText, setMessages, retryRefused]);

  // While the chat shows its own "Metorite is updating" notice, the shell's
  // toast stands down, so the member reads it once (review of #797).
  useEffect(() => {
    if (!outage) return;
    const id = `chat:${sessionId}`;
    coverOutage(id);
    return () => uncoverOutage(id);
  }, [outage, sessionId]);

  // The last answer an app update cut, if the member has not moved on.
  const interruptedId = useMemo(() => interruptedTurn(messages), [messages]);
  // Continue: a fresh run picks up where the cut one stopped. The gateway
  // writes the note the model reads, from the saved partial reply.
  const handleContinue = useCallback(() => {
    void sendMessage(CONTINUE_TEXT, { resume: true });
  }, [sendMessage]);

  /** Ask the agent to help configure a specific integration. */
  const handleAskAgentConfigure = (svc: IntegrationStatus) => {
    setBannerDismissed(true);
    sendMessage(
      `I need to configure the ${svc.label ?? svc.service} integration. ` +
      `Please guide me through setting it up.`
    );
  };

  /** Switch the active agent mid-chat. History is retained and passed as context. */
  const handleSwitchAgent = useCallback((entry: AgentEntry) => {
    setCurrentAgentName(entry.name);
    // UI flag on: the persist effect restores the stored choice, and only
    // for an agent that keeps its picker (WS-45 S3).
    setCurrentModel(tierUi ? "auto" : (getLastModel(entry.name) ?? "auto"));
    setShowAgentMenu(false);
  }, [tierUi]);

  const currentModelLabel =
    sortedModels.find((m) => m.id === currentModel)?.label ?? currentModel;
  const modelGroups = Array.from(new Set(sortedModels.map((m) => m.group)));

  // GitHub Copilot SDK agents support BYOK (Bring Your Own Key): when a
  // LiteLLM model (e.g. openrouter/deepseek/deepseek-v4-pro) is selected,
  // the executor injects a provider block so the SDK routes through the local
  // gateway /v1 (litellm SDK) instead of api.githubcopilot.com.  All models are available.
  const isCopilotSdkAgent = agentRuntime === "github-copilot";
  // True when a Copilot SDK agent is running via BYOK (gateway /v1).
  const isByokActive = isCopilotSdkAgent && currentRuntime === "litellm";

  // Model picker state
  const [showModelMenu, setShowModelMenu] = useState(false);
  const [showThinkMenu, setShowThinkMenu] = useState(false);
  const modelMenuRef = useRef<HTMLDivElement>(null);

  // Close model menu on outside click
  useEffect(() => {
    if (!showModelMenu) return;
    const handleOutside = (e: MouseEvent) => {
      if (modelMenuRef.current && !modelMenuRef.current.contains(e.target as Node)) {
        setShowModelMenu(false);
      }
    };
    document.addEventListener("mousedown", handleOutside);
    return () => document.removeEventListener("mousedown", handleOutside);
  }, [showModelMenu]);

  const THINK_MODES: { mode: ThinkMode; label: string; title: string }[] = [
    { mode: "auto", label: "Auto", title: "Let the model decide" },
    { mode: "thinking", label: "Thinking", title: "Enable chain-of-thought reasoning" },
    { mode: "max", label: "Max", title: "Maximum effort / deeper reasoning" },
  ];

  // HITL cards (confirmation / elicitation / ask_user) — rendered INLINE,
  // anchored to the assistant turn that raised the prompt (VS Code / AG-UI
  // reference behaviour), not detached at the bottom of the message list. The
  // agent is parked mid-turn, so the card belongs with that turn's bubble.
  // Returns null when nothing is pending.
  // Answer ONE confirmation card. Only that card leaves the queue.
  const answerConfirmation = (card: PendingConfirmation, answer: ConfirmationAnswer) => {
    if (!card.requestId) {
      dispatchConfirmation({ type: "dismiss", key: card.key });
      submitText(`${answer}: ${card.key}`, {
        hold: { undo: () => dispatchConfirmation({ type: "restore", card }) },
      });
      return;
    }
    const requestId = card.requestId;
    // Task 3978: a Discard that also deletes the earlier draft is a REJECT, with
    // the same Undo, so a slip of the finger trashes nothing.
    const rejecting = answer === "REJECT" || answer === DELETE_EARLIER_ANSWER;
    // Task 5642: Send or Save draft on an email card. Its line never reads
    // "Approved" before the send is known (`lib/cardSend.ts`).
    const mail = !rejecting && card.reply ? mailActOf(answer) : null;
    // The card leaves with a word: one line says "Applying", then what
    // became of the answer (UXD-3). It draws under the newest message.
    dispatchConfirmation({
      type: "answering",
      key: card.key,
      label: receiptLabel(card),
      // Task 3978: "Delete it" says that the member asked for the delete.
      ...(answer === DELETE_EARLIER_ANSWER ? { label: answerReceiptLabel(card, answer) } : {}),
      intent: rejecting ? "rejected" : "approved",
      ...receiptPlaceNow(sessionId),
      ...(rejecting ? { undo: true } : {}),
      ...(mail ? { mail } : {}),
    });
    const heldFor = sessionId;
    const send = () => {
      dispatchConfirmation({ type: "released", key: card.key });
      noteCardAnswered(sessionId, requestId, answer);
      postRespondInput(
        { request_id: requestId, answer, was_freeform: false },
        (reason) => dispatchConfirmation(settleAnswer(card, "retry", reason)),
        // "resent": the run died with an update and the answer went out as a
        // message. The card leaves, as on any answer no run can take, and its
        // line goes with it: the notice of the resend says what happened.
        (outcome, reason, _by, acted) => dispatchConfirmation(
          outcome === "resent" ? settleAnswer(card, "drop") : settleAnswer(card, outcome, reason, acted)),
        heldFor,
        // HRD-16: the receipt line says "someone answered it" for this card.
        true,
      );
    };
    if (!rejecting) { send(); return; }
    // Undo for 5 s (#916). The REJECT waits, and a session switch or an
    // unmount sends it at once (the effect below), so a run never stays parked.
    heldCardsRef.current.set(card.key, card);
    rejectHold.start(card.key, () => { heldCardsRef.current.delete(card.key); send(); });
  };
  const undoReject = (key: string) => {
    const card = heldCardsRef.current.get(key);
    if (!rejectHold.undo(key) || !card) return;
    heldCardsRef.current.delete(key);
    dispatchConfirmation({ type: "restore", card });
  };
  // WT-6a: the Undo of an approved archive. The browser calls the unarchive
  // route under the member's own session, with the version as If-Match. One
  // entry per line, so a double click sends one write.
  const archiveUndosRef = useRef(new Map<string, UndoEntry>());
  useEffect(() => { archiveUndosRef.current.clear(); }, [sessionId]);
  const undoArchive = (key: string) => {
    const receipt = confirmations.receipts.find((r) => r.key === key);
    if (!receipt?.archive) return;
    let entry = archiveUndosRef.current.get(key);
    if (!entry) {
      entry = archiveUndoEntry(browserArchiveIo(), receipt.archive, receipt.label, (state, said) =>
        dispatchConfirmation({ type: "undoState", key, state, said }));
      archiveUndosRef.current.set(key, entry);
    }
    void entry.undo();
  };
  const hasConfirmations = confirmations.cards.length > 0;
  // No card pins above the composer (owner report, 2026-10-23). A reply
  // card, a draft and a question card each draw in the thread, at the foot
  // of the live turn, and scroll with it. A pin above the box hid the chat
  // on a phone, and an answered card stayed stuck there. `AskPin` brings a
  // waiting card back into view, and `lib/cardSlots.ts` keeps the newest card
  // below the member's latest message.

  // A question card that the run took an answer for waits no more. It
  // stays in view with its answer until the run ends (owner, 2026-10-13).
  const elicitationWaits = !!elicitation && elicitation.answered === undefined && !elicitation.declined;
  const userInputWaits = !!userInput && userInput.answered === undefined && !userInput.declined;
  // A card's answer, from its own Submit or from the composer.
  // `giveBack` puts typed words back in the box when the answer did not
  // reach the run, so they are never lost (review of this change, P2).
  // Task 5535: the message a card is answered under. It is the message the
  // card draws under at that moment (`cardSlots`), so the card does not move.
  // Task 5538 adds the reply the run writes into, and how far it had written.
  // ASK-1b: where the run ASKED wins (`asked`), as the run waits on the answer.
  const answeredPlace = (asked?: TurnPlace): { at: string | undefined } & TurnPlace => {
    const { afterId, cutoff, step, answeredAt } = receiptPlaceNow(sessionId);
    return {
      at: visibleMessages.length ? visibleMessages[visibleMessages.length - 1].id : undefined,
      replyId: afterId ?? undefined,
      cutoff,
      step,
      answeredAt,
      ...asked,
    };
  };
  const answerElicitation = (answers: ElicitationAnswers, giveBack?: () => void) => {
    if (!elicitation) return;
    if (elicitation.requestId) {
      // The wire shape is `lib/elicitationAnswer.ts`, unchanged.
      const { answer, wasFreeform } = blockingAnswer(elicitation.questions, answers);
      const card = elicitation;
      const reqId = card.requestId!;
      const summary = answerSummary(card.questions, answers);
      const place = answeredPlace(card.asked);
      setElicitation({ ...card, answered: summary, ...place, picks: answers });
      noteCardAnswered(sessionId, reqId, summary, false, { ...turnPlaceFrom(place), picks: answers });
      postRespondInput(
        { request_id: reqId, answer, was_freeform: wasFreeform },
        () => { setElicitation(card); giveBack?.(); },
        // A 4xx says no question waits on this id (a stale card).
        // The answer goes out as a message, as the genUI path
        // does, so it is never lost (2026-10-09). The message
        // carries the answer, so the card leaves.
        (outcome, _reason, answeredBy) => {
          // Task 5535 item 5: a late answer went as the next message of the
          // thread. The card stays folded to "Answered", with no notice.
          if (outcome === "ok" || outcome === "resent") return;
          setElicitation((prev) => (prev?.requestId === reqId ? null : prev));
          // A card redrawn from the log may be one the run already
          // took an answer for: a refusal then is no lost answer,
          // and a steer would send it twice (review of #1171, P1).
          // HRD-16: "answered" sends nothing. Task 4036: the words go back
          // only when another member answered, so they never act twice.
          if (outcome === "answered") { if (answeredGivesBack(answeredBy)) giveBack?.(); return; }
          if (!resendsAnswer(outcome)) return;
          if (!redrawnRef.current.all.has(reqId)) submitText(answer, heldBack(giveBack));
          else giveBack?.();
        },
      );
    } else {
      submitText(formattedAnswers(answers), { hold: { undo: () => setElicitation(elicitation) } });
      setElicitation(null);
    }
  };
  const answerUserInput = (answers: ElicitationAnswers, giveBack?: () => void) => {
    if (!userInput) return;
    const { answer, wasFreeform } = userInputAnswer(answers);
    const card = userInput;
    const place = answeredPlace(card.asked);
    setUserInput({ ...card, answered: answer, ...place, picks: answers });
    noteCardAnswered(sessionId, card.requestId, answer, false, { ...turnPlaceFrom(place), picks: answers });
    postRespondInput(
      { request_id: card.requestId, answer, was_freeform: wasFreeform },
      () => { setUserInput(card); giveBack?.(); },
      (outcome, _reason, answeredBy) => {
        // Task 5535 item 5: a late answer keeps the card folded, as above.
        if (outcome === "ok" || outcome === "resent") return;
        setUserInput((prev) => (prev?.requestId === card.requestId ? null : prev));
        // HRD-16: "answered" sends nothing. Task 4036: the words go back
        // only when another member answered, so they never act twice.
        if (outcome === "answered") { if (answeredGivesBack(answeredBy)) giveBack?.(); return; }
        if (!resendsAnswer(outcome) || !answer) return;
        if (!redrawnRef.current.all.has(card.requestId)) submitText(answer, heldBack(giveBack));
        else giveBack?.();
      },
    );
  };
  // A message typed while one question waits answers it
  // (`lib/typedAnswer.ts`, owner report 2026-10-23). Else it steers.
  const typedTarget = typedAnswerTarget({ userInput, elicitation });
  // ASK-2 (task 5888): while a question waits, the box says that it answers
  // it, before any typing ("Answering: <question>").
  const answering = answeringCaption({ userInput, elicitation });
  // ASK-1: the picks on the waiting card, so a steer can carry them.
  const cardPicksRef = useRef<{ requestId?: string; answers: ElicitationAnswers } | null>(null);
  const cardPicksNow = (): ElicitationAnswers | null =>
    elicitation && elicitation.answered === undefined && !elicitation.declined
      && cardPicksRef.current?.requestId === elicitation.requestId
      ? cardPicksRef.current?.answers ?? null
      : null;
  cardPicksGetterRef.current = () => {
    const picks = cardPicksNow();
    return elicitation && picks ? cardPicksOf(elicitation.requestId, elicitation.questions, picks) : null;
  };
  const answerTyped = (text: string): boolean => {
    // ASK-1: a bare "stop" ends the run. It never answers the card.
    if (isBareStop(text)) return false;
    // D-PZ-37: the words go back with the mark that the box had.
    const was = boxMarkRef.current;
    const giveBack = () => {
      boxMarkRef.current = filled(boxMarkRef.current, composerTyped(was));
      setInput((prev) => (prev.trim() ? prev : text));
    };
    if (typedTarget === "userInput") answerUserInput(typedAnswers("userInput", text), giveBack);
    else if (typedTarget === "elicitation") answerElicitation(typedAnswers("elicitation", text, elicitation?.questions, cardPicksNow()), giveBack);
    else return false;
    return true;
  };
  // The two question cards. The slot after a message draws them, and so does
  // the reply that went on after the answer (task 5538).
  const questionCard = (): React.ReactNode =>
    elicitation && (
      <ElicitationCard
        // A new question is a new card (review of #945, P1). The answered
        // card stays mounted, so with no key the next question took its
        // picks and its typed text. A retry keeps its id, and its picks.
        key={elicitation.requestId ?? "questions"}
        id={`ask:${elicitation.requestId ?? "questions"}`}
        questions={elicitation.questions}
        answered={elicitation.answered}
        declined={elicitation.declined}
        initial={elicitation.picks}
        onPicksChange={(answers) => { cardPicksRef.current = { requestId: elicitation.requestId, answers }; }}
        tapToAnswer
        // Only a blocking card parks a run, so only it can be declined.
        // A decline that cannot pass now opens the card again. A 4xx
        // keeps it declined: no run waits, and nothing goes as a message.
        onDecline={elicitation.requestId ? () => {
          const card = elicitation;
          const place = answeredPlace(card.asked);
          setElicitation({ ...card, declined: true, ...place });
          noteCardAnswered(sessionId, card.requestId!, "", true, turnPlaceFrom(place));
          postRespondInput(declineBody(card.requestId!), () => setElicitation(card));
        } : undefined}
        onSubmit={answerElicitation}
      />
    );
  const inputCard = (): React.ReactNode =>
    userInput && (
      <ElicitationCard
        key={userInput.requestId}
        id={`ask:${userInput.requestId}`}
        questions={[{
          header: ASK_USER_HEADER,
          question: userInput.question,
          multiSelect: false,
          allowFreeformInput: userInput.allowFreeform,
          options: userInput.choices.length > 0
            ? userInput.choices.map((c) => ({ label: c }))
            : null,
        }]}
        answered={userInput.answered}
        declined={userInput.declined}
        initial={userInput.picks}
        onDecline={() => {
          const card = userInput;
          const place = answeredPlace(card.asked);
          setUserInput({ ...card, declined: true, ...place });
          noteCardAnswered(sessionId, card.requestId, "", true, turnPlaceFrom(place));
          postRespondInput(declineBody(card.requestId), () => setUserInput(card));
        }}
        onSubmit={answerUserInput}
        tapToAnswer
      />
    );
  // The approval cards that wait. AgentChat draws them after a turn, or (STU-CHAT, task 5842) the
  // coding trail of a build turn holds them at its foot (`codingTrail.confirmInTrail`).
  const confirmCard = (): React.ReactNode => (
    <RollupCard id={HITL_TARGET} key="confirm" title="Waiting for you" pending>
    <ConfirmationQueue
      cards={confirmations.cards}
      errors={confirmations.errors}
      onAnswer={answerConfirmation}
      onSuggest={suggestToComposer}
      onDraftChange={onCardDraft}
      carriesEdits={steerOpen}
      savedEdits={savedFormEdits}
      onEdits={onFormEdits}
    />
    </RollupCard>
  );
  const renderCardsAt = (slot: string | null): React.ReactNode => {
    const askHere = !!elicitation && elicitationSlot === slot;
    const inputHere = !!userInput && userInputSlot === slot;
    const confirmHere = hasConfirmations && confirmSlot === slot && !confirmTrail;
    if (!askHere && !inputHere && !confirmHere) return null;
    // Task 5535: one slot per message (`lib/cardSlots.ts`). A card that
    // waits draws after the newest message. An answered question card stays
    // under the message it was answered under, folded, at its place in time,
    // so a newer card draws below it. In this slot an answered card comes
    // first, and the cards that wait come in the order that they arrived
    // (`cardsInOrder`, ASK-1b). The question card keeps its place in this slot when it is answered, so it
    // folds in place and does not remount (the WD guardrail, task 4087).
    // The pin above the composer scrolls to the slot that holds a card that
    // waits (`lib/askPin.ts`, spec §24 rule 1).
    const waitsHere = confirmHere || (askHere && elicitationWaits) || (inputHere && userInputWaits);
    return (
      <div data-chat-ask={waitsHere ? HITL_TARGET : undefined} className="space-y-2 outline-none">
        {cardsInOrder([
          ...(askHere ? [{ waits: elicitationWaits, came: cameAt(elicitation?.requestId), node: questionCard() }] : []),
          ...(inputHere ? [{ waits: userInputWaits, came: cameAt(userInput?.requestId), node: inputCard() }] : []),
          ...(confirmHere ? [{ waits: true, came: approvalCame, node: confirmCard() }] : []),
        ]).map((c) => c.node)}
      </div>
    );
  };

  // The element that waits on the member, for the pin above the composer
  // (spec §24 rule 1). It reads the queue and the question state above, and
  // keeps none of its own.
  // The room: read here, before the card answers below, which count only
  // the viewer's own turns (review of #942). The room layer is further down.
  const viewerEmail = memoryUserId ?? "";
  const { room, shared: isRoom, presence, timeline, refresh: refreshRoom, error: roomError } =
    useRoom(sessionId, viewerEmail, { enabled: !compact });
  // STU-F6a: the skill offer needs proof of a chat of one member. The dock
  // form reads no room (`compact`), and a failed read falls back to a room
  // of one, so both count as "could be shared" (`provenSolo`). With the flag
  // off the value stays false, so no bubble draws again when the room answers.
  const skillOfferShown = useSkillOfferOn();
  const soloForOffer = offerSolo(skillOfferShown, { enabled: !compact, room, error: roomError });
  // The member's own assistant, not a room: the push prompt asks only here (OB-8).
  const ownAssistantChat = isOrchestrator && !isRoom;
  // A blocking generative-UI card whose answer went as a new message after a
  // restart: its run died before its tool result recorded the answer, so the
  // answer comes from the member's turn (`lib/cardAnswer.ts`). The card then
  // stays answered after a reload too. Keyed on the text, so a streamed
  // token makes no new map and every bubble keeps its memo.
  const restartAnswersKey = JSON.stringify([...genUiAnswersFromTurns(messages, viewerEmail || undefined, isRoom)]);
  const cardAskAnswers = useMemo<ReadonlyMap<string, string>>(() => {
    const fromTurns = JSON.parse(restartAnswersKey) as [string, string][];
    return fromTurns.length === 0 ? askAnswers : new Map([...fromTurns, ...askAnswers]);
  }, [askAnswers, restartAnswersKey]);
  const askSources = {
    // A slot of a redraft (§18.11) waits on nobody.
    confirmations: liveCards(confirmations.cards),
    elicitation: elicitationWaits ? elicitation : null,
    userInput: userInputWaits ? userInput : null,
    messages,
    runActive: isRunActive,
    answered: cardAskAnswers.size === askAnswers.size
      ? answeredAsks
      : new Set([...answeredAsks, ...cardAskAnswers.keys()]),
  };
  const waiting = pendingAsk(askSources);
  // A card that waits on the member is the run's "waiting for you"
  // (`lib/runStatus.ts`). The run state, not the card, decides the status.
  const cardWaits = !!waiting;
  // The status names the kind of card that waits (task 5535): an answered
  // question stops reading "Waiting for your answer" when a draft waits next.
  const cardLabel = waiting ? PIN_LEAD[waiting.kind] : undefined;
  useEffect(() => {
    dispatchRun(sessionId, { type: "card", at: Date.now(), open: cardWaits, label: cardLabel });
  }, [sessionId, cardWaits, cardLabel]);

  // Task 5535 item 7 (owner, 2026-12-07, a phone): the status read "Waiting
  // for your answer", and no card showed until a reload. The status also
  // comes from the server's run list, so a card event that the live stream
  // missed leaves the two in disagreement. When the status waits and no card
  // waits here, draw the cards that a reload draws: the waiting cards of the
  // stream's card log, then the server's pending asks. A card that shows, or
  // that the member answered here, never draws again (`knownCardIds`).
  const noCardShows = statusWaitsWithNoCard(run.phase, cardWaits);
  useEffect(() => {
    if (!sessionId || !noCardShows) return;
    let stale = false;
    const forSession = sessionId;
    const emit = (name: string, value: unknown) =>
      hitlRef.current.onCustomEvent?.({ name, value, threadId: forSession });
    const log = getCardLog(forSession);
    const known = knownCardIds(log, [
      ...confirmations.cards.map((c) => c.requestId),
      elicitation?.requestId,
      userInput?.requestId,
    ]);
    // A card that the server proved to wait no more never draws again from the
    // log, so a run list that lags never makes it flicker. The server's own
    // list, below, still brings it back.
    for (const c of missingWaitingCards(log, new Set([...known, ...settledRef.current]))) {
      redrawnRef.current.all.add(c.requestId);
      redrawnRef.current.waiting.add(c.requestId);
      known.add(c.requestId);
      emit(c.name, c.value);
    }
    void fetchPendingAsksOrNull(forSession).then((asks) => {
      if (stale || sessionIdRef.current !== forSession) return;
      for (const card of cardsToRestore(asks ?? [], known, true)) {
        settledRef.current.delete(String(card.value.request_id ?? ""));
        emit(card.name, card.value);
      }
    });
    return () => { stale = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- the cards are read when the status and the chat disagree, not watched
  }, [sessionId, noCardShows]);

  // ASK-1b (task 5887, owner report 2026-12-10): an approval card or a question
  // that was answered on another device stayed here as waiting while the next
  // run worked, beside the card of that run. The check above (RESUME-3a step 7)
  // waits until the run rests, and a run that asks again never rests. So each
  // time the run or the server's list changes, the chat asks the server about
  // each card that shows as waiting, and a card that the server proves to wait
  // no more leaves (`settleCards`). `threadNeedsInput` says that the server
  // keeps rows (`CHAT_DURABLE_ASKS`), so with the flag off nothing is asked.
  // The wait lets the run that goes on close its own card with "Approved".
  const listKeptRef = useRef(false);
  useEffect(() => { listKeptRef.current = false; }, [sessionId]);
  const shownCards = [
    ...confirmations.cards.flatMap((c) => (c.requestId && !c.redraft ? [c.requestId] : [])),
    ...(elicitationWaits && elicitation?.requestId ? [elicitation.requestId] : []),
    ...(userInputWaits && userInput ? [userInput.requestId] : []),
  ].join(" ");
  useEffect(() => {
    if (threadNeedsInput) listKeptRef.current = true;
    if (!shownCards || !listKeptRef.current) return;
    const ids = shownCards.split(" ");
    // The server lists this thread as parked, and one card shows: it is that
    // card. A check here can only race the run that goes on.
    if (threadNeedsInput && run.phase === "parked" && ids.length === 1) return;
    const forSession = sessionId;
    const t = setTimeout(() => settleCards(forSession, ids), SETTLE_CARDS_MS);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `settleCards` is made again on each render
  }, [sessionId, threadNeedsInput, run.phase, run.runKey, shownCards]);

  // The transcript's cards, for the roll-up (`lib/cardRollup.ts`): which one
  // is the newest, and which ones wait. Keyed on the targets' text, so the
  // context changes only when what waits changes, not on every token.
  const [rollupRegistry] = useState(() => new RollupRegistry<Element>(turnThenArrival));
  const waitingKey = JSON.stringify([...waitingTargets(askSources)]);
  const onManualToggle = useCallback(() => {
    lastManualToggleRef.current = performance.now();
  }, []);
  // The newest email draft draws in full in the thread, and a draft that a
  // revision replaced folds to one line (`lib/pinnedDraft.ts`). No draft
  // pins above the composer (owner report, 2026-10-23).
  // A draft of a delegated email run counts too (§7.1.1 rule 5).
  const drafts = useMemo(
    () => draftsOf(messages.map((m) => ({ toolEvents: withEmailSteps(m.toolEvents) })), (e) => !noActionOf(e.result)),
    [messages],
  );
  const pinScope = useMemo(
    () => ({ pinnedId: null, superseded: draftPin(drafts, null).superseded }),
    [drafts],
  );

  const rollupScope = useMemo<RollupScope>(
    () => ({
      registry: rollupRegistry,
      waiting: new Set(JSON.parse(waitingKey) as string[]),
      onManualToggle,
    }),
    [rollupRegistry, waitingKey, onManualToggle],
  );

  // Task 5553: each answered approval line, under the turn it belongs to.
  const receiptsByHome = new Map<string | null, ConfirmationReceipt[]>();
  for (const r of confirmations.receipts) {
    const home = receiptHome(r, messages);
    receiptsByHome.set(home, [...(receiptsByHome.get(home) ?? []), r]);
  }
  // The cards that park a run draw after a message (`lib/cardSlots.ts`).
  // A card that waits draws after the LAST message of the thread, so a steer
  // the member sent while a card waits sits above it, never below it (owner
  // report, 2026-10-22). An answered question card stays under the message
  // it was answered under (task 5535). Before any message, the slot is the
  // list tail (`null`).
  const shownIds = visibleMessages.map((m) => m.id);
  const lastShownId = newestShown(shownIds);
  // STU-CHAT (task 5842): a build thread of a Studio app draws the coding trail (`codingTrail.ts`).
  // Its last turn holds the approval cards that wait, at the foot of its trail. Off the gate, never.
  // ASK-1b: a question that came BEFORE it and still waits draws after the turn, so the approval
  // card draws below that question, and not above it in the trail.
  const codingTrail = useCodingTrail(sessionId);
  const approvalCame = Math.min(...confirmations.cards.map((c) => cameAt(c.requestId)));
  const questionFirst = (elicitationWaits && cameAt(elicitation?.requestId) < approvalCame)
    || (userInputWaits && cameAt(userInput?.requestId) < approvalCame);
  const confirmTrail = confirmInTrail(
    codingTrail, hasConfirmations && !questionFirst,
    visibleMessages.find((m) => m.id === lastShownId) ?? null);
  // Task 5538: a folded card that its reply went past draws inside the reply.
  // ASK-1b: the reply also goes on with no new text. The line of an approval
  // came after the answer. In the coding trail, so did a step or an approval
  // card. The answered card then stands above each of them.
  const wentOn = (card: TurnPlace | null): boolean => {
    if (!card?.replyId) return false;
    if (answeredAfter(receiptsByHome.get(card.replyId), card)) return true;
    if (!codingTrail) return false;
    return (confirmTrail && lastShownId === card.replyId)
      || stepsAfter(visibleMessages.find((m) => m.id === card.replyId)?.toolEvents, card.step);
  };
  const elicitationTurn = cardInTurn(elicitation && { ...elicitation, waits: elicitationWaits }, visibleMessages, wentOn(elicitation));
  const userInputTurn = cardInTurn(userInput && { ...userInput, waits: userInputWaits }, visibleMessages, wentOn(userInput));
  const elicitationSlot = elicitationTurn
    ? undefined
    : cardSlot(elicitation && { waits: elicitationWaits, at: elicitation.at }, shownIds);
  const userInputSlot = userInputTurn
    ? undefined
    : cardSlot(userInput && { waits: userInputWaits, at: userInput.at }, shownIds);
  const turnCardsOf = (messageId: string): TurnCard[] | undefined => {
    const out: TurnCard[] = [];
    if (elicitation && elicitationTurn?.messageId === messageId) {
      out.push({
        key: `ask-${elicitation.requestId}-${elicitation.declined ? "declined" : elicitation.answered}`,
        at: elicitationTurn.cutoff,
        step: elicitationTurn.step,
        answeredAt: elicitationTurn.answeredAt,
        node: questionCard(),
      });
    }
    if (userInput && userInputTurn?.messageId === messageId) {
      out.push({
        key: `input-${userInput.requestId}-${userInput.declined ? "declined" : userInput.answered}`,
        at: userInputTurn.cutoff,
        step: userInputTurn.step,
        answeredAt: userInputTurn.answeredAt,
        node: inputCard(),
      });
    }
    return out.length ? out : undefined;
  };
  const confirmSlot = hasConfirmations ? lastShownId : undefined;
  // Task 5535 item 5: the cards this chat draws folded. A late answer to one
  // of them draws as the card, not as a second turn.
  const foldedCardIds = [
    elicitation && !elicitationWaits ? elicitation.requestId : undefined,
    userInput && !userInputWaits ? userInput.requestId : undefined,
  ];

  // ── The room layer ────────────────────────────────────────────────────
  // A conversation with nobody else in it costs one request and renders
  // nothing: `shared` is false, so no rail, no banner, no stream, no
  // heartbeat. Everything below keys off `shared` rather than off the room
  // object, so solo chat is exactly the surface it has always been.
  // `viewerEmail` and `isRoom` are read above, by the card answers.
  const [railOpen, setRailOpen] = useState(false);
  // CF-8: Share from the phone's "…" control. The Share row's own sheet
  // is gone on a phone, so the chat raises the same sheet here.
  const [sharing, setSharing] = useState(false);
  const roomPeople = useMemo(() => (room ? peopleOf(room) : []), [room]);
  // Only the member's OWN last user message offers Edit (lib/chatEdit.ts).
  // An earlier one would fork, and another person's is not theirs to edit.
  // While the saved history loads, the thread on screen is the browser's
  // cache. It can end at an older turn than the server's, so its last message
  // is not yet THE last one: no message offers Edit until the load ends (task
  // 1653). It showed Edit under an older message, and a Send from it did
  // nothing.
  const lastUserId = useMemo(
    () => (loadingHistory ? null : editableLastUserId(messages, viewerEmail || undefined, isRoom)),
    [messages, viewerEmail, isRoom, loadingHistory],
  );
  // A watcher reads the room and cannot drive its agents. The composer says so
  // instead of failing the send with a 403 after they have typed a paragraph.
  const canSend = room ? room.you.canSend : true;
  // Task 5783: the shared drop zone of the chat and of the mail composers.
  const drop = useFileDrop({
    enabled: canSend,
    onFiles: (files, via) => {
      att.add(files, via === "paste" ? { pasted: true } : undefined);
      if (via === "drop") focusAfterPress();
    },
  });
  const dragOver = drop.over;
  // Stop while a run is live and the box is empty, else Send (lib/chatSteer.ts).
  const primary = primaryAction({ runActive: isRunActive && !loadingHistory, hasText: !!input.trim() || hasReadyFiles });
  const uploadingFiles = isUploading(att.items);
  const failedFiles = hasFailed(att.items);
  // The box's bar always holds Attach and the one primary control. These
  // controls join it only when the agent has them (owner, 2026-10-12).
  const hasComposerControls =
    controls.showAgentSwitch ||
    (mailboxes?.length ?? 0) > 0 ||
    (!lockModel && modelPlan.showPicker) ||
    controls.showEffort;
  // CF-8: on the phone the ring shows in the composer only once it matters,
  // at 75 %, where the compaction band begins. Below that it waits in the
  // "…" control. The row above the box goes when it has nothing to say.
  const ringInComposer = !phoneChrome || contextUsage.pct >= PHONE_RING_PCT;
  const steerShown = primary === "send" && isRunActive && !!input.trim();
  // §18.11 step 7: while a new-mail card is open and a message goes as a
  // steer, the composer names the emails that a message changes ("Changing:
  // Email to Kim", "Changing: 2 emails"). After a Stop, it claims nothing.
  const changing = steerOpen ? changingLine(confirmations.cards) : null;
  const composerRowShown = !phoneChrome || !!runView || ringInComposer || composerOverflow || steerShown || !!changing || !!answering;
  // CO-19b (`lib/chatMoveOffer.ts`): the offer line of a new request. A strict
  // rule in the browser, with no model call. It reads only what this page
  // holds: the title of the chat and its newest messages. It hides while a
  // card waits, in a group chat, outside the member's own assistant, and
  // whenever the dock passes no move.
  // `getSessions` parses the whole chat list, so it runs for a new message and
  // not for each word of a reply that streams.
  const messageCount = messages.length;
  const offerTitle = useMemo(
    () => (offerNewRequest && messageCount > 0 ? getSessions().find((s) => s.id === sessionId)?.title : undefined),
    [offerNewRequest, sessionId, messageCount],
  );
  const offerChatTexts = useMemo(
    () => (offerNewRequest ? chatTextsOf(offerTitle, messages) : []),
    [offerNewRequest, offerTitle, messages],
  );
  const moveOfferShown = offerShown({
    flagOn: offerNewRequest,
    canMove: !!onMoveToNewChat,
    ownAssistant: ownAssistantChat,
    room: isRoom,
    waiting: !!waiting || !!answering,
    loading: loadingHistory,
    text: input,
    chatTexts: offerChatTexts,
  });
  // The phone's tap size, on Attach and on Send (CF-8).
  const tap = phoneChrome ? "h-11 w-11" : "h-8 w-8";
  // A new chat in the full view centres its composer, with the greeting
  // above it (CO-0, owner 2026-11-02). Two equal spaces, one above the
  // greeting and one under the composer, hold it there.
  const emptyHero = !loadingHistory && messages.length === 0 && !compact && !phoneChrome;
  // NDG-1: null until the feed answers with an open item. The empty state
  // changes its layout only while this is not null.
  // With the flag on, a tall empty state also keeps its top (`justify-end-safe`).
  // While the "Get to know me" card draws, or may still draw, the list waits.
  const interviewOffer = useInterviewOffer({ isOrchestrator, messageCount: messages.length, isRoom, loadingHistory });
  const openItems = newItemsFeedWanted && !isRoom && interviewOffer.state === "none"
    ? newChatItems(starterFeed.data)
    : null;
  // WAIT-1a: the "Get to know me" card is the one thing of the empty state. Under
  // it the pills were cut at 1440x900. With the flag off, nothing changes.
  const pillsGiveWay = newItemsFeedWanted && interviewOffer.state === "shows";
  const openItemsPending = newChatItemsPending({
    wanted: newItemsFeedWanted && !isRoom, offer: interviewOffer.state, feed: starterFeed,
  });

  return (
    <CardWaitsContext.Provider value={cardWaits}>
    <CodingTrailContext.Provider value={codingTrail}>
    <div className="flex h-full bg-background glass:bg-card" {...(DESIGN_REFRESH ? { "data-chat-surface": "" } : {})}>
    <div className="flex flex-col h-full flex-1 min-w-0 bg-background glass:bg-card" {...(DESIGN_REFRESH ? { "data-chat-surface": "" } : {})}>
      {/* Agent header — VS Code-style minimal bar (hidden in compact embeds,
          where the host provides its own toolbar, and on a phone with the
          chat-first flag on, where the "…" control carries the status). */}
      {/* Glass (owner, 2026-10-31): the agent row and the room row are one
          line on the thread's own column (50rem less the 16 px gutters is the
          thread's 48rem), so the name and Share line up with the messages.
          Classic keeps its two full-width rows: the wrapper is `contents`. */}
      {!compact && !phoneChrome && !(headSlot && !isRoom) && (
      <div data-chat-head="" className="contents glass:mx-auto glass:flex glass:w-full glass:max-w-[50rem] glass:shrink-0 glass:flex-wrap glass:items-center glass:gap-2 glass:px-4">
      <div data-chat-agent-row="" className="flex items-center gap-2 h-9 px-4 border-b border-border bg-card/40 shrink-0 glass:min-w-0 glass:flex-1 glass:px-0 glass:border-transparent glass:bg-transparent glass:h-11">
        <div className={`w-2 h-2 rounded-full shrink-0 ${isRunActive ? "bg-warning motion-safe:animate-pulse" : "bg-success"}`} />
        <AgentAvatar libraryId={agentAvatars[currentAgentName]} size={20} fallback={null} />
        <span className="text-xs font-medium text-foreground truncate glass:text-label glass:font-semibold">{currentAgentLabel}</span>
        {isRunActive && (
          <span className="hidden sm:inline text-[10px] text-warning glass:text-caption">working…</span>
        )}
        {agentRuntime === "github-copilot" && currentAgentEntry?.repo_url && (
          <a href={currentAgentEntry.repo_url} target="_blank" rel="noopener noreferrer"
            className="shrink-0 text-muted-foreground/40 hover:text-muted-foreground tech-transition ml-auto"
            title={`Source: ${currentAgentEntry.repo_name ?? currentAgentEntry.repo_url}`}>
            <svg width="13" height="13" viewBox="0 0 16 16" fill="currentColor">
              <path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z" />
            </svg>
          </a>
        )}
        {isRoom && (
          <Button variant="ghost" size="none" radius="keep" layout="" onClick={() => setRailOpen((v) => !v)} className="ml-auto shrink-0 rounded-md px-1.5 py-0.5 text-[11px] lg:hidden glass:glass-chrome glass:glass-press glass:rounded-full glass:px-3 glass:py-1 glass:text-caption">
            {railOpen ? "Hide room" : "Room"}
          </Button>
        )}
      </div>
      {/* Who is in this conversation, and what it costs the agents. Renders a
          lone Share button while you are alone — see RoomHeader. */}
        <div data-chat-room-row="" className="shrink-0 border-b border-border bg-card/20 px-4 py-2 glass:min-w-0 glass:max-w-full glass:border-transparent glass:bg-transparent glass:px-0 glass:py-0">
          <RoomHeader room={room} presence={presence} onChanged={refreshRoom} />
        </div>
      </div>
      )}

      {!compact && !phoneChrome && headSlot && !isRoom
        ? createPortal(
            <div data-chat-head="slot" className="flex items-center">
              <RoomHeader room={room} presence={presence} onChanged={refreshRoom} />
            </div>,
            headSlot,
          )
        : null}

      {/* Missing integrations banner (compact) */}
      {!bannerDismissed && missingMandatory.length > 0 && (
        <div className="shrink-0 border-b border-warning/20 bg-warning/5 px-4 py-2 flex items-center gap-2 text-[11px]">
          <span className="text-warning">⚡</span>
          <span className="text-warning">{missingIntegrationsText(missingMandatory)}</span>
          <button onClick={() => setBannerDismissed(true)} aria-label="Dismiss" className="ml-auto w-5 h-5 flex items-center justify-center rounded text-muted-foreground hover:text-foreground hover:bg-secondary tech-transition">✕</button>
        </div>
      )}

      {/* Message thread */}
      {/* CF-8: a 16 px gutter on the phone sheet, the full width between. */}
      <div ref={threadRef} className={`${emptyHero ? `flex flex-[1_1_0%] flex-col ${newItemsFeedWanted ? "justify-end-safe" : "justify-end"}` : "flex-1"} overflow-y-auto ${phoneChrome ? "px-4" : "px-3 sm:px-4"} py-4 relative scrollbar-thin`}>
        {/* Scroll-to-bottom floating button */}
        {showScrollBtn && !newItemsFeedWanted && (
          <button onClick={scrollToBottom}
            className="sticky bottom-3 left-1/2 -translate-x-1/2 z-10 w-8 h-8 rounded-full bg-card border border-border text-foreground shadow-lg flex items-center justify-center hover:bg-secondary hover:text-foreground tech-transition glass:glass-chrome glass:glass-press glass:border-transparent"
            aria-label="Scroll to bottom">
            <svg width="12" height="12" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="2">
              <path d="M4 6l4 4 4-4" />
            </svg>
          </button>
        )}

        <DraftPinContext.Provider value={pinScope}>
        <RollupContext.Provider value={rollupScope}>
        <div ref={contentRef} className="max-w-3xl mx-auto space-y-5">
          {/* The old "Agent running… / Reconnecting…" banner sat at the TOP of
              the thread and read its own flags. The one run state draws the
              status now: in the thread where the reply will appear (below),
              and above the composer. */}
          {/* One indicator only: skeleton bubbles in the shape of a thread,
              with one caption. It used to stack a spinner, two lines of text
              and the bubbles, centred in half the viewport, beside a second
              spinner in the send button. */}
          {loadingHistory && historyLoaderVisible && messages.length === 0 && (
            <div role="status" aria-live="polite" className="space-y-3 pt-2 animate-fade-in">
              <div className="text-muted-foreground text-xs text-center">Loading conversation…</div>
              <div className="space-y-3" aria-hidden>
                <div className="h-10 w-2/3 rounded-2xl bg-muted/40 animate-pulse ml-auto" />
                <div className="h-16 w-5/6 rounded-2xl bg-muted/30 animate-pulse" />
                <div className="h-10 w-1/2 rounded-2xl bg-muted/40 animate-pulse ml-auto" />
              </div>
            </div>
          )}
          {/* Cached messages are already on screen. A slow server sync gets
              one quiet line, with no spinner. */}
          {loadingHistory && historyLoaderVisible && messages.length > 0 && (
            <div role="status" aria-live="polite" className="text-center text-[11px] text-muted-foreground animate-fade-in">
              Syncing your history…
            </div>
          )}
          {!loadingHistory && messages.length === 0 && (
            <div className={`flex flex-col items-center justify-center gap-3 text-center ${emptyHero ? "pb-2" : "min-h-[50vh]"}`} {...(DESIGN_REFRESH ? { "data-chat-empty": "" } : {})}>
              <AgentAvatar
                libraryId={agentAvatars[currentAgentName]}
                size={48}
                className="tech-glow"
                fallback={
                  <div className="w-12 h-12 rounded-2xl bg-primary/10 border border-primary/20 flex items-center justify-center tech-glow glass:rounded-[10px] glass:border-transparent glass:bg-secondary">
                    <div className="w-2.5 h-2.5 rounded-full bg-success" />
                  </div>
                }
              />
              <div className="text-muted-foreground text-sm font-medium glass:text-headline glass:font-semibold" {...(DESIGN_REFRESH ? { "data-chat-greeting": "" } : {})}>
                Chat with <span className="text-foreground">{currentAgentLabel}</span>
              </div>
              {agentDescription && currentAgentName === agentName && (
                <div className="text-muted-foreground/60 text-xs max-w-sm leading-relaxed glass:text-muted-foreground glass:text-subhead">{agentDescription}</div>
              )}
              {/* PZ-27: the "Get to know me" offer. It shows only when its own rule holds. */}
              <InterviewOffer offer={interviewOffer} />
              {/* NDG-1: the open items of "Needs you". None, or no answer yet, draws nothing. */}
              <NewChatItemsList items={openItems} />
              {/* CF-4: the feed's headlines with the flag on, else the fixed list (`starters`).
                  NDG-1: the list says the same items, so the pills step aside for it.
                  WAIT-1a: they step aside for the "Get to know me" card too. */}
              {!openItems && !openItemsPending && !pillsGiveWay && (
                <SuggestionPills
                  suggestions={starters}
                  onPick={handleExample}
                />
              )}
            </div>
          )}

          {/* Older-history affordance — auto-reveals on scroll-up; also clickable.
              Messages are already in memory; this just renders more of them. */}
          {hasMoreHistory && visibleMessages.length > 0 && (
            <div className="flex items-center justify-center py-2">
              <button
                type="button"
                onClick={() => loadOlderHistory()}
                className="text-[11px] text-muted-foreground hover:text-foreground px-3 py-1 rounded-full border border-border/60 hover:border-primary/40 tech-transition"
              >
                ↑ Show earlier messages ({messages.length - renderLimit} more)
              </button>
            </div>
          )}

          {visibleMessages.map((msg, i) => {
            const prevMsg = i > 0 ? visibleMessages[i - 1] : null;
            // Find the preceding user message for retry (walk back to the
            // most recent user message before this assistant message).
            // An error card retries too (owner report, 2026-10-08).
            const prevUserMsg =
              canRetry(msg)
                ? [...visibleMessages.slice(0, i)].reverse().find((m) => m.role === "user")
                : null;
            const showDateDivider = prevMsg &&
              new Date(msg.timestamp).toDateString() !== new Date(prevMsg.timestamp).toDateString();
            return (
              <div key={msg.id} className="animate-fade-in" {...{ [TURN_ATTR]: "" }}>
                {showDateDivider && (
                  <div className="flex items-center gap-3 my-4">
                    <div className="flex-1 h-px bg-border" />
                    <span className="text-[10px] text-muted-foreground/40 font-medium shrink-0">
                      {new Date(msg.timestamp).toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" })}
                    </span>
                    <div className="flex-1 h-px bg-secondary" />
                  </div>
                )}
                {/* The one assistant's mailbox mark (§7.1.1 rule 6): the email
                    work of this turn moved to another mailbox. Saved with the
                    turn, so a reload draws it in the same place. */}
                {msg.role === "assistant" &&
                  mailboxMarksOf(msg.customEvents).map((label, k) => (
                    <MailboxMark key={`mbx-run-${msg.id}-${k}`} label={label} />
                  ))}
                {/* WT-4: this turn loaded a tool pack that the last turn did not
                    hold. One plain line, no tap. Saved with the turn. */}
                {msg.role === "assistant" &&
                  packSwitchesOf(msg.customEvents).map((label, k) => (
                    <PackSwitchMark key={`psw-${msg.id}-${k}`} label={label} />
                  ))}
                {/* Task 5535 item 5: the folded card stands for its late answer. */}
                {!foldedCardDrawsTurn(msg.role === "user" ? cardAnswerOf(msg)?.requestId : undefined, foldedCardIds) &&
                <MessageBubble message={msg} sessionId={sessionId} onChoice={isHelloRow(msg.id) ? handleExample : handleChoice}
                  onHitlRespond={handleGenUiHitl}
                  onHitlDecline={handleGenUiDecline}
                  askAnswers={cardAskAnswers}
                  emailContext={emailContext}
                  onFileOpen={handleFileOpen}
                  onEditLast={msg.id === lastUserId ? handleEditLast : undefined}
                  onMoveToNewChat={onMoveToNewChat && !isRoom && msg.id === lastUserId && moveWords(msg.content) &&
                    moveOffered({ messages, messageId: msg.id, newestId: lastUserId, runActive: isRunActive || loadingHistory })
                    ? handleMoveSent : undefined}
                  viewerEmail={viewerEmail}
                  participants={isRoom ? roomPeople : undefined}
                  // Entity pills for the Projects assistant only (S9).
                  entityPills={currentAgentName === PROJECTS_AGENT}
                  // Bare `#171` task links, for the task agents (2026-10-13).
                  taskRefAgent={currentAgentName}
                  // The skill offer of the turn (STU-F6a): its prompt, and
                  // whether the chat is solo. `skillOffer.ts` decides.
                  skillOfferOf={msg.role === "assistant"
                    ? { prompt: promptBefore(visibleMessages, i), solo: soloForOffer }
                    : undefined}
                  // Task 5553: the answered approval lines draw inside the turn.
                  receipts={msg.role === "assistant" ? receiptsByHome.get(msg.id) : undefined}
                  turnCards={turnCardsOf(msg.id)}
                  trailWaiting={confirmTrail && msg.id === lastShownId
                    ? { key: "confirm", node: <div data-chat-ask={HITL_TARGET} className="space-y-2">{confirmCard()}</div> }
                    : undefined}
                  onUndo={undoReject}
                  onUndoArchive={undoArchive}
                  onRetryMessage={prevUserMsg || msg.id === CHAT_SYNC_REFUSAL_ID ? handleRetryMessage : undefined} />}
                {/* NDG-4: the item of this chat, with its acts, under its first message. */}
                {isItemRow(msg.id) && <ItemChatCard rowId={msg.id} visible={visible} />}
                {/* Mailbox switch — everything below this line is about a
                    different inbox, and the assistant's per-account
                    instructions changed with it. */}
                {mailboxMarks
                  .filter((mk) => mk.afterId === msg.id)
                  .map((mk, k) => (
                    <MailboxMark key={`mbx-${msg.id}-${k}`} label={mk.label} />
                  ))}
                {/* What became of each answered approval card (UXD-3). */}
                {/* A turn that draws no body (redacted) keeps its lines here. */}
                {(msg.role !== "assistant" || msg.redacted) && (
                  <ConfirmationReceipts
                    receipts={receiptsByHome.get(msg.id) ?? []}
                    onUndo={undoReject}
                    onUndoArchive={undoArchive}
                  />
                )}
                {/* WT-2: the server marked this held turn, and the shell can open
                    the fresh chat. Under the newest marked turn only. */}
                {onContinueHeld && msg.id === continueOfferId && (
                  <ContinueOffer sessionId={sessionId} onOpened={onContinueHeld} />
                )}
                {/* Inline HITL card — anchored to the asking assistant turn. */}
                {renderCardsAt(msg.id)}
              </div>
            );
          })}

          {/* Fallback: a HITL prompt arrived before any assistant bubble exists
              (rare — e.g. a tool asks before any text streamed). Render at the
              list tail so the card is never lost. */}
          {/* A line with no message at all (an empty chat) draws here. A line
              whose message is gone goes back to its turn (`receiptHome`). */}
          <ConfirmationReceipts
            onUndo={undoReject}
            onUndoArchive={undoArchive}
            receipts={receiptsByHome.get(null) ?? []}
          />
          {lastShownId === null && renderCardsAt(null)}

          {/* No follow-up pills under a cut answer or during an update: the
              notice below is the next step, and it sits right under the answer. */}
          {/* CF-4b: under the day's brief the starter pills show, not the follow-ups. */}
          {briefOnly && starterFeedWanted && !isLoading && (
            <SuggestionPills
              suggestions={starters}
              onPick={handleExample}
              align="start"
            />
          )}
          {/* Turn errors render once, inline in the thread, via the __ERROR__
              system message (see MessageBubble). The old bottom banner here was
              a duplicate and lingered after recovery, so it was removed. */}

          {/* An app update (incident 2026-10-09, lib/chatRecovery.ts). ONE
              status at a time, in the error card's own idiom: "Metorite is
              updating" while a send is held, else "interrupted" with
              Continue on the last answer that an update cut. */}
          {outage ? (
            <div className="chat-fade-in" data-chat-notice="updating">
              <ErrorCardView error={{ code: "updating", ref: null, raw: "" }} onRetry={retryHeld} />
            </div>
          ) : interruptedId && !isRunActive ? (
            <div className="chat-fade-in" data-chat-notice="interrupted">
              <ErrorCardView error={{ code: "interrupted", ref: null, raw: "" }} onRetry={handleContinue} />
            </div>
          ) : null}
        </div>
        </RollupContext.Provider>
        </DraftPinContext.Provider>
      </div>

      {/* ── Input area + VS Code-style bottom bar ─────────────────────── */}
      <form ref={composerFormRef} onSubmit={handleSubmit} className={`shrink-0 border-t border-border bg-card/40 glass:border-transparent glass:bg-transparent ${phoneChrome ? "px-4" : "px-3 sm:px-4"} pt-2 pb-safe-full`}>
        {/* VS Code-style Todos panel — latest assistant turn's todo list */}
        {(() => {
          for (let i = messages.length - 1; i >= 0; i--) {
            const m = messages[i];
            if (m.role === "assistant" && m.todos && m.todos.length > 0) {
              return <TodoPanel todos={m.todos} running={!!m.streaming} startOpen={!phoneChrome} />;
            }
            if (isSteered(m)) continue; // a steer is part of the live turn
            if (m.role === "user") break; // only the current turn's todos
          }
          return null;
        })()}
        {/* The element that waits on the member, while it is out of view. */}
        <AskPin ask={waiting} threadRef={threadRef} />
        {/* Live working indicator — always visible at bottom of output while
            agent is active. Mirrors Claude / GitHub Copilot style: status is
            always in view regardless of scroll position or whether the
            ThinkingContainer is expanded or collapsed. */}
        {/* The composer's header row (owner request, 2026-10-09): the live
            status on the left, and the context ring always on the right, in
            one place. It used to sit in a second row INSIDE the message box,
            and took its bottom from the message. */}
        {composerRowShown && (
        <div className="max-w-3xl mx-auto mb-1.5 flex min-h-5 items-center gap-2 text-[11px] text-muted-foreground glass:text-caption">
          {/* The status starts at its own width and can shrink, so a long
              step cuts its words and the ring stays in the row. The
              "Changing:" line keeps its width up to 60% of the row, so the
              email's name stays readable at 390 px, and the status gives way
              first (fix round 3). */}
          <div className="flex min-w-0 flex-auto items-center gap-2">
            {runView ? (
              <RunStatusRow view={runView} placement="composer" />
            ) : null}
            {/* The keys moved to Send's tooltip (CO-0): a line of hints
                under every message box read as clutter. */}
          </div>
          {/* A send during a run adds to the reply, or answers the one
              question that waits (`lib/typedAnswer.ts`). Said once, short. */}
          {/* §18.11: a message while a new-mail card is open changes that
              email, so the line names it, typed or not. A typed answer to
              the one waiting question still says so. */}
          {changing && !(steerShown && typedTarget) ? (
            <span data-redraft-changing="" className="max-w-[60%] shrink-0 truncate text-[10px] text-primary">
              {changing}
            </span>
          ) : answering && !input.trim() ? (
            <span data-answer-caption="" className="max-w-[60%] shrink-0 truncate text-[10px] text-primary" title={answering}>
              {answering}
            </span>
          ) : steerShown && (
            <span data-steer-caption className="shrink-0 text-[10px] text-primary">
              {typedTarget ? ANSWER_CAPTION : STEER_CAPTION}
            </span>
          )}
          {composerOverflow && (
            <Button
              type="button"
              variant="ghost"
              size="icon-xs"
              icon={composerExpanded ? "Minimize2" : "Maximize2"}
              onClick={() => {
                setComposerExpanded((v) => !v);
                focusAfterPress();
              }}
              aria-label={composerExpanded ? "Make the message box smaller" : "Make the message box taller"}
              title={composerExpanded ? "Make the message box smaller" : "Make the message box taller"}
              className="shrink-0"
            />
          )}
          {ringInComposer && (
          <span className="shrink-0" data-chat-composer-ring="">
            <ContextRing
              pct={contextUsage.pct}
              usedTokens={contextUsage.usedTokens}
              totalTokens={contextUsage.totalTokens}
              compacting={compacting}
              onCompact={handleCompact}
              modelId={modelPlan.covered ? undefined : currentModel}
            />
          </span>
          )}
        </div>
        )}

        <div className="max-w-3xl mx-auto">
          <p role="status" aria-live="polite" className="sr-only" data-hello-status="">{helloSaid}</p>
          {/* One note from the parent, for example the email chat after the
              mailbox of its scope left (EM-T8f-3). A status, so a screen
              reader hears it once. */}
          {notice && (
            <div
              role="status"
              className="mb-2 flex items-start gap-2 rounded-lg border border-border bg-muted px-3 py-2 text-[11px] text-muted-foreground"
            >
              <Icon name="Info" size={12} className="mt-0.5 shrink-0" />
              <span className="min-w-0 flex-1">{notice.text}</span>
              {notice.onDismiss && (
                <Button
                  type="button"
                  variant="ghost"
                  size="icon-xs"
                  icon="X"
                  onClick={notice.onDismiss}
                  aria-label="Dismiss note"
                  title="Dismiss note"
                  className="shrink-0"
                />
              )}
            </div>
          )}
          {/* A watcher reads the room and cannot drive its agents. Saying so
              here is the difference between a boundary and a bug: the
              alternative is a 403 after they have typed a paragraph. */}
          {!canSend && (
            <div className="mb-2 rounded-2xl border border-border bg-secondary/30 px-4 py-3 text-[12px] text-muted-foreground">
              You are watching this conversation. Ask an owner to make you a
              contributor if you need to send turns to its agents.
            </div>
          )}
          {/* OB-8: asks a phone member to turn on push. It docks above the
              message box, as the notes above do. The member's own assistant
              only, after the first turn, and never during a run. The server's
              `prompt` flag decides whether it draws at all. */}
          {aboveComposer}
          {/* HRD-12b: the decisions this chat keeps, each with an Undo. The server
              says nothing while CHAT_CONSTRAINTS is off, so nothing draws. */}
          <DecisionChips sessionId={sessionId} enabled={ownAssistantChat} settledKey={isLoading ? null : messages.length} onEmptied={focusQuietly} />
          <PushPromptSheet
            ownChat={ownAssistantChat}
            messageCount={messages.length}
            streaming={isLoading}
            visible={visible}
            onClosed={focusQuietly}
          />
          {/* CO-19b: the offer line of a new request, one line above the box.
              A tap moves the message, as Ctrl+Shift+Enter does. Enter still
              sends here. On a phone the lead words cut first, so the act
              stays whole on one line (projects_ai_chat.md §24.10). */}
          {moveOfferShown && (
            <Button
              type="button"
              variant="ghost"
              size="none"
              layout="flex w-full min-w-0 items-center justify-start"
              data-move-offer=""
              aria-label={`${OFFER_COPY.lead}. ${offerAct(isRunActive)}`}
              onClick={() => { void handleMove("offer"); }}
              className={`mb-1.5 gap-1.5 rounded-lg px-2 text-xs ${phoneChrome ? "min-h-9" : "min-h-7"}`}
            >
              <Icon name="MessageSquarePlus" size={12} className="shrink-0" />
              <span className="min-w-0 truncate">{OFFER_COPY.lead}</span>
              <span aria-hidden className="shrink-0">·</span>
              <span className="shrink-0 whitespace-nowrap font-medium text-primary">{offerAct(isRunActive)}</span>
            </Button>
          )}
          {/* The message box (owner, 2026-10-12: "it looks quite untidy").
              The message takes the whole width, with no gutter. One bar inside
              the box holds the quiet tools at the left and ONE round control
              at the right: Send, or Stop while a run is live and the box is
              empty. There is no send mode: a send during a run steers it
              (`lib/chatSteer.ts`). */}
          {/* Glass only (GL-4): while a run is live, a spectrum turns round
              the capsule. The glow is a SIBLING of the composer, never an
              ancestor, so its filter cannot flatten the composer's blur. It
              is `hidden` in classic. */}
          <div className="relative">
          <div aria-hidden data-testid="working-glow" data-glow={glowState} data-glow-focus={composerFocused ? "true" : "false"} className="hidden glass:block glass:glass-working-glow absolute -inset-1 rounded-[24px]">
            <div className="glass:glass-glow-ring" />
          </div>
          <div data-guide="chat.message-field" data-chat-composer data-drop={dragOver ? "over" : undefined}
            {...drop.zoneProps}
            // Task 2867: a press anywhere in the composer notes whether the
            // box had focus, before the press can move it.
            onPointerDownCapture={() => { pressFocusRef.current = boxHadFocus(inputRef.current); }}
            onFocus={() => setComposerFocused(true)} onBlur={() => setComposerFocused(false)} className={[
            dragOver ? "rounded-2xl border border-primary bg-primary/10 tech-transition glass:ring-2 glass:ring-primary glass:bg-primary/10" : "rounded-2xl border border-border bg-secondary/50 focus-within:border-primary/40 tech-transition",
            "glass:relative glass:z-10 glass:rounded-[20px] glass:border-transparent glass:focus-within:border-transparent glass:glass-chrome glass:glass-spectrum-edge",
            canSend ? "" : "pointer-events-none opacity-40",
          ].join(" ")}>
            <PendingChips items={att.items} onRemove={(id) => { att.remove(id); focusAfterPress(); }} onRetry={att.retry} />
            <div className="relative">
            <textarea ref={inputRef} value={input}
              onChange={(e) => {
                setInput(e.target.value);
                if (ghostBase) setGhostHidden(ghostBase.key);
                if (composerNotice) setComposerNotice(null);
              }}
              aria-describedby={ghost ? ghostId : undefined}
              onPaste={(e) => {
                if (ghostBase) setGhostHidden(ghostBase.key);
                // A pasted image goes the same way as an attach. Pasted text
                // stays text: a copy from a page can carry a picture as well.
                drop.onPaste(e);
              }}
              onKeyDown={handleKeyDown} rows={1}
              disabled={loadingHistory}
              aria-label={`Message ${currentAgentLabel}`}
              placeholder={
                voicePhase === "recording"
                  ? "Listening… tap the mic to stop"
                  : voicePhase === "transcribing"
                    ? "Transcribing…"
                    : loadingHistory
                  ? "Loading previous messages…"
                  : answering
                    ? ANSWER_PLACEHOLDER
                  : isRunActive
                    ? `Add to the reply of ${currentAgentLabel}…`
                    : ghost
                      ? ""
                      : `Message ${currentAgentLabel}…`
              }
              className="block w-full resize-none bg-transparent px-3 pt-2.5 pb-1 text-[16px] sm:text-sm text-foreground placeholder-muted-foreground focus:outline-none overflow-y-auto scrollbar-thin disabled:opacity-50 disabled:cursor-not-allowed glass:px-[18px] glass:pt-3.5"
              style={{ minHeight: "36px" }} />
            {/* Task 4419: the gray suggestion. It overlays the empty box, so the box
                keeps its height. The line truncates. The chip of the bottom row does
                what Tab does, for a phone that has no Tab key and for a mouse. */}
            {ghost && (
              <div data-chat-ghost="" className="pointer-events-none absolute inset-0 flex items-start gap-2">
                <span aria-hidden="true" className="min-w-0 flex-1 truncate pl-3 pr-3 pt-2.5 text-[16px] sm:text-sm text-muted-foreground glass:pl-[18px] glass:pr-[18px] glass:pt-3.5">
                  {ghost.text}
                </span>
              </div>
            )}
            {ghost && <span id={ghostId} className="sr-only">{ghostDescription(ghost.text)}</span>}
            </div>
            {/* Glass: the capsule's corner is 20 px, so the text sits 18 px in
                and the bar 10 px in, clear of the corner (owner, 2026-10-31:
                the text was too close to the rounded corner). */}

            {/* The bar: tools at the left, the one primary control at the
                right. On a phone the agent's controls take a row of their
                own above Attach and the primary control, so neither row wraps
                into a staircase (visual review, 2026-10-12, 390 px). */}
            <div ref={barRef} style={voiceBusy && barLock.current ? { minHeight: barLock.current } : undefined} className="flex flex-wrap items-end gap-1 px-1.5 pb-1.5 glass:px-2.5 glass:pb-2.5">
              <FileUploadButton sessionId={sessionId}
                onPick={(files) => { att.add(files); focusAfterPress(); }}
                className={`shrink-0 flex ${tap} items-center justify-center`} />
              {voiceAvailability.shown && (
                <VoiceInputButton ref={voiceRef} availability={voiceAvailability}
                  onText={putDictation} onNotice={setComposerNotice} onPhase={setVoicePhase}
                  className={`shrink-0 flex ${tap} items-center justify-center`} />
              )}
            {hasComposerControls && !phoneChrome && (
            <div data-chat-pickers="" style={voiceBusy ? { display: "none" } : undefined} className="order-first flex min-w-0 basis-full flex-wrap items-center gap-1 text-[11px] text-muted-foreground sm:order-none sm:basis-auto sm:flex-initial sm:self-center" ref={modelMenuRef}>
            <>
              {/* Agent selector — only the orchestrator can switch agents mid-session.
                  Specialised agents lock you into their session for clean history. */}
              {controls.showAgentSwitch && (
                <div className="relative">
                  <button type="button" onClick={() => setShowAgentMenu((v) => !v)}
                    className="flex items-center gap-1.5 px-2 py-1 rounded-md hover:bg-secondary hover:text-foreground tech-transition">
                    <span className="w-1.5 h-1.5 rounded-full bg-success shrink-0" />
                    <span className="truncate max-w-[72px] sm:max-w-[90px] font-medium">{currentAgentLabel}</span>
                    <span className="text-muted-foreground/50">▾</span>
                  </button>
                  {showAgentMenu && (
                    <div className="absolute bottom-full left-0 mb-1.5 w-64 rounded-lg border border-border bg-popover shadow-xl z-50 py-1 tech-glass-subtle"
                      onMouseLeave={() => setShowAgentMenu(false)}>
                      {offered.length === 0 ? (
                        <div className="px-3 py-2 text-xs text-muted-foreground">No agents available</div>
                      ) : (
                        offered.map((a) => (
                          <button type="button" key={a.name} onClick={() => handleSwitchAgent(a)}
                            className={`w-full text-left px-3 py-1.5 text-xs hover:bg-secondary tech-transition ${a.name === currentAgentName ? "text-foreground bg-secondary/60" : "text-muted-foreground"}`}>
                            <div className="flex items-center justify-between gap-1">
                              <span className="flex items-center gap-1.5 min-w-0">
                                <AgentAvatar libraryId={agentAvatars[a.name]} size={18} fallback={null} />
                                <span className="font-medium truncate">{a.display_name || a.name}</span>
                              </span>
                              {a.name === currentAgentName && <span className="text-emerald-400 text-[10px]">✓</span>}
                            </div>
                          </button>
                        ))
                      )}
                    </div>
                  )}
                </div>
              )}

              {controls.showAgentSwitch && <span className="w-px h-3.5 bg-border shrink-0" />}

              {/* Mailbox picker — the email assistant only. Which inbox the
                  assistant acts on is a per-conversation choice, so it belongs
                  next to the model, not buried in whatever the inbox list
                  happens to be showing. Switching mid-thread drops a marker in
                  the transcript (see mailboxMarks). */}
              {(mailboxes?.length ?? 0) > 0 && (
                <>
                  <div className="relative">
                    <button
                      type="button"
                      onClick={() => setShowMailboxMenu((v) => !v)}
                      title={
                        activeMailbox
                          ? `The assistant is working on ${activeMailbox.label}`
                          : "Choose which mailbox the assistant works on"
                      }
                      aria-haspopup="listbox"
                      aria-expanded={showMailboxMenu}
                      className="flex items-center gap-1 px-2 py-1 rounded-md hover:bg-secondary hover:text-foreground tech-transition truncate max-w-[120px] sm:max-w-[170px]"
                    >
                      {/* The dot of the mailbox in force, when the parent
                          sends one (EM-T8f-3). Else the mail glyph. */}
                      {activeMailbox?.accent ? (
                        <span
                          className={`h-1.5 w-1.5 shrink-0 rounded-full ${activeMailbox.accent}`}
                          aria-hidden="true"
                        />
                      ) : (
                        <Icon name="Mail" size={11} className="shrink-0 text-muted-foreground/70" />
                      )}
                      <span className="truncate">
                        {activeMailbox?.label ?? "Pick mailbox"}
                      </span>
                      <span className="text-muted-foreground/50 shrink-0">▾</span>
                    </button>
                    {showMailboxMenu && (
                      <div
                        role="listbox"
                        className="absolute bottom-full left-0 mb-1.5 w-64 rounded-lg border border-border bg-popover shadow-2xl z-50 overflow-hidden tech-glass-subtle"
                      >
                        <div className="px-3 pt-2 pb-1 text-[9px] text-muted-foreground/60 uppercase tracking-wider font-semibold">
                          Mailbox
                        </div>
                        <div className="max-h-60 overflow-y-auto py-1 scrollbar-thin">
                          {mailboxes!.map((mb) => (
                            <button
                              type="button"
                              key={mb.id}
                              role="option"
                              aria-selected={mb.id === activeMailboxId}
                              onClick={() => {
                                setShowMailboxMenu(false);
                                if (mb.id === activeMailboxId) return;
                                // Anchor the marker to the last message so the
                                // switch reads in the right place; a switch
                                // before the first message needs no marker.
                                const last =
                                  visibleMessages[visibleMessages.length - 1];
                                if (last) {
                                  setMailboxMarks((prev) => [
                                    ...prev,
                                    { afterId: last.id, label: mb.label },
                                  ]);
                                }
                                onMailboxChange?.(mb.id);
                              }}
                              className={`w-full text-left px-3 py-1.5 text-xs tech-transition flex items-center justify-between gap-2 ${
                                mb.id === activeMailboxId
                                  ? "text-foreground bg-secondary/60"
                                  : "text-muted-foreground hover:bg-secondary"
                              }`}
                            >
                              <span className="flex min-w-0 items-center gap-1.5">
                                {/* The dot always sits beside the label, so
                                    the hue is never the only signal. */}
                                {mb.accent && (
                                  <span
                                    className={`h-1.5 w-1.5 shrink-0 rounded-full ${mb.accent}`}
                                    aria-hidden="true"
                                  />
                                )}
                                <span className="truncate">{mb.label}</span>
                              </span>
                              {mb.id === activeMailboxId && (
                                <span className="text-primary text-[10px] shrink-0">✓</span>
                              )}
                            </button>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                  <span className="w-px h-3.5 bg-secondary/60 shrink-0" />
                </>
              )}

              {/* Model selector — hidden when the model is governed externally
                  (e.g. the email Assistant's chat_model setting), and for an
                  agent the tier policy covers (WS-45 S3, D90). */}
              {!lockModel && modelPlan.showPicker && (
              <div className="relative">
                <button type="button" onClick={() => setShowModelMenu((v) => !v)}
                  className="flex items-center gap-1 px-2 py-1 rounded-md hover:bg-secondary hover:text-foreground tech-transition truncate max-w-[110px] sm:max-w-[150px]">
                  <span className="truncate">{currentModelLabel}</span>
                  <span className="text-muted-foreground/50 shrink-0">▾</span>
                </button>
                {showModelMenu && (
                  <div className="absolute bottom-full left-0 mb-1.5 w-72 rounded-lg border border-border bg-popover shadow-2xl z-50 overflow-hidden tech-glass-subtle">
                    <div className="max-h-72 overflow-y-auto py-1 scrollbar-thin">
                      {modelGroups.map((group) => (
                        <div key={group}>
                          <div className="px-3 pt-2 pb-1 text-[9px] text-muted-foreground/60 uppercase tracking-wider font-semibold">{group}</div>
                          {sortedModels.filter((m) => m.group === group).map((m) => (
                            <button type="button" key={m.id}
                              onClick={() => { setCurrentModel(m.id); setShowModelMenu(false); }}
                              className={`w-full text-left px-3 py-1.5 text-xs tech-transition flex items-center justify-between gap-2 ${m.id === currentModel ? "text-foreground bg-secondary/60" : "text-muted-foreground hover:bg-secondary"}`}>
                              <span className="truncate">{m.label}</span>
                              {m.id === currentModel && <span className="text-emerald-400 text-[10px] shrink-0">✓</span>}
                            </button>
                          ))}
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
              )}

              {/* The picker's divider goes with it (WS-45 S3). */}
              {modelPlan.showPicker && <span className="w-px h-3.5 bg-secondary/60 shrink-0" />}

              {/* Thinking mode — compact dropdown (saves space, easier tap on mobile).
                  A covered agent has none: the executor reads the effort from
                  the member's words (owner, 2026-10-07). */}
              {controls.showEffort && (
              <div className="relative">
                <Button variant="ghost" size="none" radius="keep" layout="flex items-center" type="button" onClick={() => setShowThinkMenu((v) => !v)} title={THINK_MODES.find((t) => t.mode === thinkMode)?.title} className="gap-1 px-2 py-1 rounded-md">
                  <span>{THINK_MODES.find((t) => t.mode === thinkMode)?.label ?? "Auto"}</span>
                  <span className="text-muted-foreground/50 text-[9px]">▾</span>
                </Button>
                {showThinkMenu && (
                  <div className="absolute bottom-full left-0 mb-1.5 w-44 rounded-lg border border-border bg-popover shadow-xl z-50 py-1 tech-glass-subtle"
                    onMouseLeave={() => setShowThinkMenu(false)}>
                    {THINK_MODES.map((tm) => (
                      <button key={tm.mode} type="button"
                        onClick={() => { setThinkMode(tm.mode); setShowThinkMenu(false); }}
                        className={`w-full text-left px-3 py-2 text-xs hover:bg-secondary tech-transition ${thinkMode === tm.mode ? "text-foreground bg-secondary/60" : "text-muted-foreground"}`}>
                        <div className="flex items-center justify-between gap-1">
                          <span className="font-medium">{tm.label}</span>
                          {thinkMode === tm.mode && <span className="text-emerald-400 text-[10px]">✓</span>}
                        </div>
                        <div className="text-muted-foreground mt-0.5 text-[10px]">{tm.title}</div>
                      </button>
                    ))}
                  </div>
                )}
              </div>
              )}

            </>
            </div>
            )}
              {!voiceBusy && <span className="flex-1" aria-hidden="true" />}
              {/* CF-8: the phone's one "…" control, at the composer's end.
                  The status, Share, the effort choice, the context window
                  and the model picker live in it. */}
              {phoneChrome && !voiceBusy && (
                <ChatMoreMenu
                  status={{ label: currentAgentLabel, active: isRunActive }}
                  acts={moreActs}
                  share={room ? { shared: isRoom, onOpen: () => setSharing(true) } : null}
                  roomRail={isRoom ? { open: railOpen, onToggle: () => setRailOpen((v) => !v) } : null}
                  effort={controls.showEffort ? { current: thinkMode, options: THINK_MODES, onPick: setThinkMode } : null}
                  context={{
                    pct: contextUsage.pct,
                    usedTokens: contextUsage.usedTokens,
                    totalTokens: contextUsage.totalTokens,
                    compacting,
                    onCompact: handleCompact,
                    modelId: modelPlan.covered ? undefined : currentModel,
                  }}
                  model={!lockModel && modelPlan.showPicker
                    ? { label: currentModelLabel, current: currentModel, groups: modelGroups, models: sortedModels, onPick: setCurrentModel }
                    : null}
                />
              )}
              {/* Task 4419: the chip does what Tab does, for a phone that has no Tab
                  key and for a mouse. It is one of this row's buttons, left of Send. */}
              {ghost && (
                <Button type="button" variant="ghost" size="sm" icon="ArrowRightToLine" tabIndex={-1}
                  aria-label="Use the suggestion (Tab)" title="Use the suggestion (Tab)" onClick={acceptGhost}
                  className={phoneChrome ? "h-11 shrink-0" : "h-8 w-8 shrink-0 !p-0"}>
                  {phoneChrome ? "Tab" : null}
                </Button>
              )}
              {/* While history loads, the button stays in place and is
                  disabled. It showed a second spinner, beside the one in the
                  thread, which read as two separate things loading. */}
              <ChatSendButton
                action={primary}
                onClick={primary === "stop" ? handleStop : undefined}
                // A Stop waits for the server's answer (UXD-4).
                loading={primary === "stop" ? stopping : uploadingFiles}
                label={primary === "stop" ? (stopping ? "Stopping the reply" : undefined) : uploadingFiles ? "Uploading…" : answering ? ANSWER_SEND_LABEL : undefined}
                title={
                  primary === "stop"
                    ? stopping ? "Stopping…" : undefined
                    : uploadingFiles
                      ? "Uploading…"
                      : failedFiles
                        ? "Retry or remove the file that failed, then send."
                        : undefined
                }
                disabled={primary === "send" ? !canSendMessage(input, att.items) || loadingHistory : stopping}
                large={phoneChrome}
              />
            </div>
          </div>
          </div>

          {/* A Stop that did not stop the run: it is still live, and the
              next Stop (or Esc) tries again (UXD-4). */}
          {stopError && isRunActive && !stopping && (
            <p role="alert" data-chat-stop-error className="mt-1.5 flex items-start gap-1.5 px-1 text-[11px] text-destructive">
              <Icon name="AlertCircle" size={12} className="mt-0.5 shrink-0" />
              <span className="min-w-0">{stopError}</span>
              <Button type="button" variant="text" size="none" onClick={handleStop} className="shrink-0 font-medium">
                Retry
              </Button>
            </p>
          )}

          {/* A steer the server refused, or a model that cannot take one.
              The words are back in the box. */}
          {composerNotice && (
            <p role="status" data-chat-composer-notice className="mt-1.5 flex items-start gap-1.5 px-1 text-[11px] text-muted-foreground">
              <Icon name="Info" size={12} className="mt-0.5 shrink-0" />
              <span className="min-w-0">{composerNotice}</span>
            </p>
          )}

          {/* Disclaimer */}
          {!compact && (
            <p className="text-[9px] text-muted-foreground text-center mt-1.5">
              {productName()} can make mistakes. Please verify important information.
            </p>
          )}
        </div>
      </form>
      {emptyHero ? <div aria-hidden data-chat-hero-space="" className="flex-[1_1_0%]" /> : null}

      {/* Artifact viewer modal */}
      {viewerEntry && (
        <ArtifactViewerModal origin="workspace" sessionId={sessionId} entry={viewerEntry}
          pictures={viewerPictures} onNavigate={(e) => setViewerEntry(e)}
          onClose={() => { setViewerEntry(null); setViewerPictures(undefined); }} onDelete={() => setViewerEntry(null)} />
      )}

      {/* CF-8: the Share sheet, raised from the phone's "…" control. The
          Share row raises the same sheet on a desktop (RoomHeader). */}
      {phoneChrome && sharing && room && (
        <ShareSheet room={room} onClose={() => setSharing(false)} onChanged={refreshRoom} />
      )}
    </div>

    {/* The room's own side — people, agents, what just happened. Present on
        wide screens whenever this is a room; a drawer below that. */}
    {isRoom && room && (
      <>
        <div className="hidden lg:flex lg:shrink-0">
          <PresenceRail room={room} presence={presence} timeline={timeline}
            availableAgents={offered.map((a) => a.name)}
            onChanged={refreshRoom} />
        </div>
        {railOpen && (
          <div className="fixed inset-y-0 right-0 z-50 flex w-72 max-w-[85vw] lg:hidden">
            <PresenceRail room={room} presence={presence} timeline={timeline}
              availableAgents={offered.map((a) => a.name)}
              onChanged={refreshRoom} onClose={() => setRailOpen(false)} />
          </div>
        )}
      </>
    )}
    </div>
    </CodingTrailContext.Provider>
    </CardWaitsContext.Provider>
  );
}
