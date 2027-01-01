"use client";

import Icon from "@/components/Icon";
import { useState, useRef, useEffect, useMemo, useCallback, useContext } from "react";
import React from "react";
import type { ChatMessage } from "@/hooks/useAgentChat";
import type { FileEntry } from "@/components/ArtifactSidebar";
import { parseStoredRunError } from "@/lib/runErrors";
import MarkdownMessage, { MarkdownBody } from "@/components/MarkdownMessage";
import MessageActionBar from "@/components/MessageActionBar";
import { DESIGN_REFRESH } from "@/lib/designRefresh";
import { isHelloRow } from "@/lib/shell/buddyHello";
import GenerativeUIPanel from "@/components/GenerativeUIPanel";
import ArtifactCard, { type ArtifactMeta, artifactEntry, isPictureArtifact } from "@/components/ArtifactCard";
import { fileCardsOf } from "@/lib/artifactCards";
import { ArtifactOpenContext, type ArtifactOpeners } from "@/components/ArtifactLink";
import { CardWaitsContext } from "@/lib/cardWaits";
import { receiptCalls } from "@/lib/stepTone";
import EmailToolCards, { emailEvidence } from "@/components/email/EmailToolCards";
import { EMAIL_AGENT, delegatedSteps, withEmailSteps } from "@/lib/delegatedSteps";
import TaskToolCards, { taskEvidence } from "@/components/tasks/TaskToolCards";
import ProjectToolCards, {
  PROJECT_CARD_TOOLS,
  projectEvidence,
} from "@/components/projects/ProjectToolCards";
import ProfileToolCards from "@/components/profile/ProfileToolCards";
import StudioToolCards from "@/components/studio/StudioToolCards";
import dynamic from "next/dynamic";
import { hasMapCard, MAP_CARD_SLOT_PX } from "@/lib/maps/card";
import { Skeleton } from "@/components/ui/Skeleton";
import SkillOfferCard from "@/components/studio/SkillOfferCard";
import { crmEvidence } from "@/components/crm/CrmEvidence";
import type { ToolEvent } from "@/components/MarkdownMessage";
import ConfirmationReceipts from "@/components/ConfirmationReceipts";
import { collapsedReceipts, type ConfirmationReceipt } from "@/lib/confirmationQueue";
import { recordCutoff, textCount, textSegments, turnRecords } from "@/lib/receiptPlace";
import { splitStepLines, stepAnswer, stepNarrationOn, turnIsLive, withStepCutoffs } from "@/lib/stepNarration";
import { genUiFlow, placementOf, genUiPlacement, genUiTitle, type FlowBlock } from "@/lib/chatPlacement";
import { answerStart, stepOfAnswer, type TrailInsert } from "@/lib/studio/codingTrail";
import { CodingTrailContext } from "@/lib/studio/codingTrailContext";
import { unfenced } from "@/lib/fencedText";
import RollupCard from "@/components/RollupCard";
import { answersFromTools } from "@/lib/askAnswers";
import { askOutcome } from "@/lib/askOutcome";
import { genUiTarget } from "@/lib/askPin";
import GenerativeUINode, { genUiRootOwnsHead } from "@/components/GenerativeUINode";
import ErrorCard from "@/components/ChatErrorCard";
import { OtherAccountNotice } from "@/components/OtherAccountNotice";
import { DismissableCard } from "@/components/ToolCardShell";
import { useDismissedToolCards, dismissToolCard, noticeDismissKey } from "@/lib/dismissedTools";
import { openDoc, openGenUI } from "@/lib/sidePanelStore";
import { useSidePanelFits } from "@/lib/sidePanelFit";
import { genUiPanelId, genUiPanelTitle, isPanelView, useGenUiPanelHost } from "@/lib/genUiPanel";
import { AgentAvatar, useAgentAvatars } from "@/components/AgentAvatar";
import { capabilityLabel, type RoomParticipant } from "@/lib/rooms";
import { EntityIndexContext } from "@/components/ChatEntityPill";
import { buildEntityIndex } from "@/lib/entityIndex";
import { turnIndex } from "@/lib/turnTasks";
import { buildLinkChipIndex } from "@/lib/linkChips";
import { pillsForTurn, taskRefModeForTurn } from "@/lib/projectsAgent";
import { useRevalidateOnTools } from "@/lib/taskRefs";
import AnswerDetails from "@/components/AnswerDetails";
import { profileMarkShown, ranByViewer } from "@/lib/profileMark";
import { offerPrompt } from "@/lib/studio/skillOffer";
import { useSkillOfferOn } from "@/lib/shell/shellPrefs";
import { tierRouteLabel, tierRoutingUiOn } from "@/lib/tierRouting";
import { VOICE_LABEL, voiceTurnOf } from "@/lib/voiceTurn";
import { isEdited } from "@/lib/chatEdit";
import { cardAnswerOf, cardAnswerText } from "@/lib/cardAnswer";
import CardAnswerContent from "@/components/CardAnswerContent";
import { STEER_WAITING, enterSends, isSteered, touchKeyboard } from "@/lib/chatSteer";
import ChatSendButton from "@/components/ChatSendButton";
import { PendingChips, SentChips, workspaceFileUrl } from "@/components/ChatAttachmentChips";
import { canSend as canSendEdit, composeMessage, editStart } from "@/lib/chatAttachments";
import type { PendingFile } from "@/lib/chatAttachments";
import { parseUploadNote, wordsOfMessage } from "@/lib/chatUpload";
import Button from "@/components/ui/Button";

/**
 * The map card of the chat (STU-MAPS MAPS-1b-i). It loads on first use, so a chat with no map
 * loads no code of the map part, no map stylesheet and no map style.
 */
const MapToolCards = dynamic(() => import("@/components/maps/MapToolCard"), {
  ssr: false,
  // The space of the card while its code loads, so the turn does not jump (fix round 1, P2-8). Fix
  // round 2: the height of a real card, not 384 px.
  loading: () => (
    <div className="mt-3 min-w-0" data-map-card-loading="" style={{ height: MAP_CARD_SLOT_PX }}>
      <Skeleton className="h-full w-full" />
    </div>
  ),
});

/** The only part of a room participant a message bubble needs: a face. */
export type BubbleParticipant = Pick<
  RoomParticipant,
  "subject" | "displayName" | "avatarUrl"
>;

/** An answered question card that draws inside its reply (task 5538). */
export interface TurnCard {
  /** Names the card and its answer. */
  key: string;
  /** The text segments of the turn at the answer (`cardInTurn`). */
  at: number;
  /** ASK-1b: the step of the turn that asked it. The coding trail draws the card after that step. */
  step?: string;
  /** ASK-1b: when the member answered, for the order of two records at one place. */
  answeredAt?: number;
  node: React.ReactNode;
}

/** Initials for a person with no avatar image — two letters at most. */
function initialsOf(name: string): string {
  const parts = name.trim().split(/[\s._-]+/).filter(Boolean);
  const letters = parts.slice(0, 2).map((p) => p[0]).join("");
  return (letters || name.slice(0, 1) || "?").toUpperCase();
}

/**
 * Small circular face for another person's turn. `avatarUrl` when they have a
 * picture, initials on a neutral surface when they don't — never a blank gap,
 * because the avatar is what makes "not you" readable at a glance.
 */
function PersonAvatar({
  name,
  avatarUrl,
}: {
  name: string;
  avatarUrl?: string | null;
}) {
  if (avatarUrl) {
    return (
      // eslint-disable-next-line @next/next/no-img-element
      <img
        src={avatarUrl}
        alt={name}
        title={name}
        className="w-7 h-7 shrink-0 rounded-full border border-border object-cover"
      />
    );
  }
  return (
    <div
      title={name}
      className="w-7 h-7 shrink-0 rounded-full border border-border bg-secondary flex items-center justify-center text-[10px] font-semibold text-muted-foreground"
    >
      {initialsOf(name)}
    </div>
  );
}

/**
 * A member's words. A message that ends in the upload note draws its words,
 * then chips (projects_ai_chat §30.4). A note that does not parse stays text.
 * The words of a voice note have a small label above them (`lib/voiceTurn.ts`).
 */
function UserWords({ message, sessionId, onPrimary = false }: {
  message: ChatMessage;
  sessionId: string;
  /** The bubble has the primary fill in the glass theme. */
  onPrimary?: boolean;
}) {
  const { content } = message;
  if (voiceTurnOf(message)) {
    return (
      <>
        <p className={`text-xs text-muted-foreground ${onPrimary ? "glass:text-primary-foreground" : ""}`}>
          {VOICE_LABEL}
        </p>
        <p className="whitespace-pre-wrap break-words">{content}</p>
      </>
    );
  }
  const note = parseUploadNote(content);
  if (!note) return <p className="whitespace-pre-wrap break-words">{content}</p>;
  return (
    <>
      {note.words && <p className="whitespace-pre-wrap break-words">{note.words}</p>}
      <SentChips files={note.files} sessionId={sessionId} />
    </>
  );
}

/**
 * Name plate over an agent's turn, used only when the thread has more than one
 * voice in it. Lives in its own component so the avatar map is fetched for the
 * handful of labelled turns rather than once per message bubble in the thread.
 */
function AgentLabel({ agentName }: { agentName: string }) {
  const avatars = useAgentAvatars();
  return (
    <div className="flex items-center gap-1.5 mb-1">
      <AgentAvatar
        libraryId={avatars[agentName]}
        size={18}
        title={agentName}
        fallback={<Icon name="Bot" size={13} className="text-muted-foreground shrink-0" />}
      />
      <span className="text-[11px] font-medium text-muted-foreground">
        {agentName}
      </span>
    </div>
  );
}

function MessageBubble({
  message,
  sessionId,
  onChoice,
  onHitlRespond,
  onHitlDecline,
  askAnswers,
  onFileOpen,
  onEditLast,
  onMoveToNewChat,
  onRetryMessage,
  emailContext,
  viewerEmail,
  participants,
  sessionAgentName,
  entityPills = false,
  taskRefAgent,
  skillOfferOf,
  receipts,
  turnCards,
  onUndo,
  onUndoArchive,
  trailWaiting,
}: {
  message: ChatMessage;
  sessionId: string;
  onChoice?: (choice: string) => void;
  /** Resolve a BLOCKING generative-UI interaction (spec carried a request_id):
   *  answers resume the parked run via /agent/respond-input instead of being
   *  sent as a new chat message. Falls back to onChoice when absent. */
  onHitlRespond?: (requestId: string, answer: string) => void;
  /** "Not now" on a blocking generative-UI card (`lib/declineAnswer.ts`).
   *  Only a card with a `request_id` parks a run, so only it gets one. */
  onHitlDecline?: (requestId: string) => void;
  /** The answers this session sent to blocking cards, by `request_id`
   *  (`lib/askAnswers.ts`). A card that has one stays locked on a remount. */
  askAnswers?: ReadonlyMap<string, string>;
  onFileOpen?: (entry: FileEntry, pictures?: readonly FileEntry[]) => void;
  /** Present on the member's LAST user message only (`lib/chatEdit.ts`).
   *  The edit replaces that message and every reply after it. An earlier
   *  message offers no Edit, because editing it would fork the thread. */
  onEditLast?: (messageId: string, content: string) => Promise<string | null>;
  /** CO-19a: present on the member's newest message only, while its reply
   *  made no write (`lib/chatMove.ts`, `moveOffered`). It moves the words to
   *  a new chat. */
  onMoveToNewChat?: (m: ChatMessage) => void;
  onRetryMessage?: (m: ChatMessage) => void;
  emailContext?: { accountId?: string | null; emailId?: string | null };
  /** Who is reading. Absent in a solo thread, where every human turn is yours. */
  viewerEmail?: string;
  /** Room members, for putting a name and a face on someone else's turn. */
  participants?: BubbleParticipant[];
  /** The thread's own agent — a turn from any OTHER agent gets a name plate. */
  sessionAgentName?: string;
  /** Draw «names» as entity pills (WS-27bm S9). The caller passes true for
   *  the Projects assistant only. A turn by another agent in the thread
   *  still draws none. */
  entityPills?: boolean;
  /** The thread's agent, for the bare `#171` task links (owner report,
   *  2026-10-13). `taskRefsForTurn` decides, by the agent of each turn. */
  taskRefAgent?: string;
  /** The skill offer of an assistant turn (STU-F6a): the member's message
   *  just before it (`promptBefore`), and whether the chat is solo on
   *  positive evidence (`provenSolo`). `AgentChat` passes it, and
   *  `lib/studio/skillOffer.ts` decides. */
  skillOfferOf?: { prompt: ChatMessage | null; solo: boolean };
  /** The answered approval lines of this turn (task 5553). Each draws at its
   *  place in the turn, never after the final text. */
  receipts?: readonly ConfirmationReceipt[];
  /** Task 5538: the answered question cards that draw inside this turn. */
  turnCards?: readonly TurnCard[];
  onUndo?: (key: string) => void;
  onUndoArchive?: (key: string) => void;
  /**
   * STU-CHAT (task 5842): the approval cards that wait on the member, when the coding trail of a
   * build thread holds them (`codingTrail.confirmInTrail`). Absent: AgentChat draws them after the turn.
   */
  trailWaiting?: { key: string; node: React.ReactNode };
}) {
  // Whether a document may open in the side panel here (`lib/sidePanelFit.ts`).
  const panelFits = useSidePanelFits();
  // Whether a side panel draws beside this chat. The phone sheet has none,
  // so a panel view draws inline there (task 6442).
  const panelHost = useGenUiPanelHost();
  // A link to a file in the reply opens these viewers, as the file card does
  // (owner report, 2026-10-16, `components/ArtifactLink.tsx`). The report
  // card opens its report through the same openers (`ReportTemplate`).
  const artifactOpeners = useMemo<ArtifactOpeners>(() => ({
    sessionId,
    openModal: onFileOpen,
    openPanel: panelFits
      ? (entry) => openDoc({ path: entry.path, name: entry.name, sessionId })
      : undefined,
  }), [sessionId, onFileOpen, panelFits]);
  // Deliberately NOT `role === "user"`.  `role` is the model's vocabulary: it
  // says which side of the conversation a turn sits on, and in a room every
  // person's turn is `role: "user"` — mine and yours alike.  Ownership is an
  // authorship question, so it is answered from authorKind/authorEmail, with
  // one fallback: a turn with no author at all is a pre-rooms row from a solo
  // thread, and the only human who could have written it is the reader.
  const isHuman = message.authorKind === "human" || message.authorKind === undefined;
  const isMine =
    isHuman &&
    (!message.authorEmail ||
      !viewerEmail ||
      message.authorEmail.toLowerCase() === viewerEmail.toLowerCase());
  const isUser = message.role === "user";
  const isSystem = message.role === "system";
  // A card answer that went as a new message (`lib/cardAnswer.ts`). The
  // turn's content is the envelope the model reads, and the member reads
  // the answered card instead. It is never edited: its words are the
  // server's.
  const cardAnswer = isUser ? cardAnswerOf(message) : null;
  const author = message.authorEmail
    ? participants?.find((p) => p.subject === message.authorEmail)
    : undefined;
  const authorName =
    author?.displayName || message.authorEmail?.split("@")[0] || "Someone";
  // Name an agent turn only where the name earns its space: a thread with a
  // single agent already says whose reply this is in the header.
  const otherVoices =
    participants?.filter((p) => p.subject !== viewerEmail).length ?? 0;
  const showAgentLabel =
    message.authorKind === "agent" &&
    !!message.authorEmail &&
    (sessionAgentName
      ? message.authorEmail !== sessionAgentName
      : otherVoices > 0);
  const [editing, setEditing] = useState(false);
  // The server's answer to an edit: pending while it decides, then the
  // reason it refused. A refusal keeps the composer open with the text.
  const [editPending, setEditPending] = useState(false);
  const [editError, setEditError] = useState<string | null>(null);
  const [editText, setEditText] = useState(() => editStart(message.content).words);
  const [editItems, setEditItems] = useState<PendingFile[]>([]);
  const openEdit = () => {
    const e = editStart(message.content, (p) => workspaceFileUrl(sessionId, p));
    setEditText(e.words);
    setEditItems(e.items);
  };
  const editRef = useRef<HTMLTextAreaElement>(null);

  // Auto-grow the edit textarea + focus when entering edit mode
  useEffect(() => {
    if (editing && editRef.current) {
      const t = editRef.current;
      t.focus();
      t.style.height = "auto";
      t.style.height = `${Math.max(t.scrollHeight, 32)}px`;
    }
  }, [editing]);

  // Dedup tool events by id before rendering.  A streamed tool call can arrive
  // more than once (MAF surfaces a function_call across several updates as its
  // args fill in), and React throws (#185 / duplicate-key) when sibling
  // elements share a key.  Both the thinking timeline AND the email cards key
  // by tool id, so dedup once here and feed both the same clean list.
  const dedupedToolEvents = useMemo(() => {
    const seen = new Set<string>();
    return (message.toolEvents ?? []).filter((t) => {
      if (seen.has(t.id)) return false;
      seen.add(t.id);
      return true;
    });
  }, [message.toolEvents]);

  // Task 5843 (`projects_ai_chat.md` §24.13): the step lines of a turn with
  // the step-line mark. While the turn works they draw in the flow. After it,
  // they draw in the trail. The body keeps each segment index, with a step
  // line's text blank. With no mark, `steps.body` is `message.segments`.
  const stepsLive = turnIsLive(message);
  const steps = useMemo(
    () => splitStepLines(
      { segments: message.segments, customEvents: message.customEvents },
      stepsLive,
    ),
    [message.segments, message.customEvents, stepsLive],
  );
  const stepTrail = !stepsLive && steps.trail.length > 0 ? steps.trail : undefined;
  // Fix round 3: the flat text of a labelled turn, with no marked line and no
  // half mark. The body falls back to it, and Copy takes it, so no raw mark
  // ever draws or leaves the bubble. Any other turn keeps `message.content`.
  const answerContent = stepNarrationOn(message.customEvents)
    ? stepAnswer(message.content, stepsLive)
    : message.content;
  const trailToolEvents = useMemo(
    () => (stepTrail ? withStepCutoffs(dedupedToolEvents) : dedupedToolEvents),
    [stepTrail, dedupedToolEvents],
  );

  // The names this turn's tools printed (WS-27bm S9), built once. The answer
  // gets it as a prop, and a generative-UI `markdown` node reads it through
  // the context. Only a Projects turn builds it: another agent's tools hold
  // email bodies and other text that no pill may resolve against.
  const pills = pillsForTurn(entityPills, message);
  // An orchestrator turn links every bare #N only when it asked a task agent
  // (review of PR #1156). Otherwise only a number followed by its title.
  const refs = taskRefModeForTurn(taskRefAgent, message, dedupedToolEvents);
  // What this turn's Projects tool results hold. A `task 171` in the reply
  // links to one of its tasks, or by the title after it (task 1595). Absent
  // for a turn that links no task number.
  const usedTasks = useMemo(
    () => (refs ? turnIndex(dedupedToolEvents, PROJECT_CARD_TOOLS) : undefined),
    [refs, dedupedToolEvents],
  );
  // A tool of this turn may have created the #234 that its answer, or a card,
  // names next. Ask the task lookup again, so a miss read before the write
  // does not stay text (owner report, 2026-10-19). Only this chat's answers
  // and the cards (`""`) are asked again, never another session's numbers.
  // TOF-1d: the shell read says whether the org of the member has the offer.
  const skillOfferShown = useSkillOfferOn();
  useRevalidateOnTools(
    dedupedToolEvents.filter((t) => t.status === "done").length,
    !!message.streaming,
    sessionId,
  );
  const entityIndex = useMemo(
    () => (pills ? buildEntityIndex(dedupedToolEvents) : null),
    [pills, dedupedToolEvents],
  );
  // The hrefs this turn's tools printed (KB-4b). A link in the answer to one
  // of them draws as a chip. An assistant turn only, and not tied to pills.
  const linkChips = useMemo(
    () => (isUser || isSystem ? undefined : buildLinkChipIndex(dedupedToolEvents)),
    [isUser, isSystem, dedupedToolEvents],
  );

  // A READ's receipt draws in its step, inside the trail, and never after the
  // answer (spec `projects_ai_chat.md` §24 rule 2, owner 2026-10-08). Each
  // card file says whether an event is its read; `lib/chatPlacement.ts` is
  // the one map behind all four.
  const accountId = emailContext?.accountId;
  const evidenceFor = useCallback(
    (e: ToolEvent) => {
      const own = projectEvidence(e) ?? taskEvidence(e) ?? emailEvidence(e, accountId) ?? crmEvidence(e);
      if (own) return own;
      // A hand-off to email-assistant holds the reads of its sub-run, so
      // they draw in that step (navigation_shell.md §7.1.1 rule 5).
      const reads = delegatedSteps([e], EMAIL_AGENT)
        .map((st) => ({ id: st.id, node: emailEvidence(st, accountId) }))
        .filter((r) => r.node != null);
      if (reads.length === 0) return null;
      return (
        <div className="space-y-2 min-w-0">
          {reads.map((r) => <div key={r.id}>{r.node}</div>)}
        </div>
      );
    },
    [accountId],
  );
  // The steps of a delegated email run, after the turn's own events, so the
  // draft, thread and rule cards draw in the one assistant (§7.1.1 rule 5).
  const calm = !useContext(CardWaitsContext) && stepsLive;
  const emailCardEvents = useMemo(() => receiptCalls(withEmailSteps(dedupedToolEvents), calm), [dedupedToolEvents, calm]);
  // A try that a later call replaced draws no receipt, and a failure waits for the end (task 6982).
  const receiptEvents = useMemo(() => receiptCalls(dedupedToolEvents, calm), [dedupedToolEvents, calm]);

  // Dismissed tool/artifact cards (persisted) — filter them out of every card
  // surface so closing a card sticks across reloads.
  const dismissed = useDismissedToolCards();

  // ── Extract artifact events from custom events ──────────────────────────
  // One card per path (last write wins), and none for a QUIET file: a file
  // that another card shows, such as the files behind a report card
  // (`lib/artifactCards.ts`, §14.10).
  const artifactEvents: ArtifactMeta[] = fileCardsOf(message.customEvents);

  // ── Generative-UI events → inline declarative component trees ───────────
  // Agents push `generative_ui` CUSTOM events carrying a safe component tree
  // (data, not code — GenerativeUINode whitelists the node types). Rendered
  // inline as a first-class element (not buried in the "Interactive view"
  // fold) so on-the-fly UI is prominent. Button actions route through onChoice
  // — the same follow-up contract as the ```choices``` MCQ block.
  // The answers the run itself recorded, so a reload keeps a card answered.
  const toolAnswers = useMemo(() => answersFromTools(dedupedToolEvents), [dedupedToolEvents]);
  // STU-CHAT (task 5842): in a build thread the coding trail owns the turn (below). Null: main's layout.
  const codingTrail = React.useContext(CodingTrailContext);
  const genUiRaw = (message.customEvents ?? [])
    .filter((e) => e.name === "generative_ui" && e.value != null);
  const genUiEvents = genUiRaw.map((e) => e.value);
  // Text that streamed AFTER a card draws below that card (owner report,
  // 2026-10-09: the run's answer to a picked option drew above the picker,
  // so the click looked dead). `null` keeps the old order: all the text,
  // then all the cards. `genUiFlow` in lib/chatPlacement.ts is the rule.
  //
  // Task 5553: the receipts of the turn (answered approvals, saved writes)
  // draw at their place among the text, and the final text is last
  // (`lib/receiptPlace.ts`, spec §24.12).
  const cutoffs = genUiRaw.map((e) => e.segmentCutoff);
  const live = !!message.streaming;
  // The card components below are ALWAYS mounted: a day plan, an email board
  // and a delegated draft are not writes. `writes` only sets their place.
  const writes = [...receiptEvents, ...emailCardEvents].filter(
    (e) => placementOf(e.name) === "write" || e.status === "error");
  const hasRecords = writes.length > 0 || !!receipts?.length || !!turnCards?.length;
  const segs = hasRecords ? textSegments(steps.body, answerContent) : (steps.body ?? []);
  const lines = receipts ?? [];
  const stamps = writes.flatMap((e) => {
    const stamp = (e as { segmentCutoff?: number }).segmentCutoff;
    return typeof stamp === "number" ? [stamp] : [];
  });
  // A finished turn can end on an empty segment. It is no text.
  const said = live ? segs.length : textCount(segs);
  // The answered question cards and the receipt lines, then one entry for the
  // write cards. At one place, the first answer stands first (`turnRecords`).
  const records: { at: number; lines?: ConfirmationReceipt[]; card?: TurnCard }[] = [
    ...turnRecords(
      (turnCards ?? []).map((card) => ({ at: recordCutoff(card.at, said, live), card })),
      lines.map((line) => ({ at: recordCutoff(line.cutoff, said, live), line })),
    ),
    ...(writes.length
      ? [{ at: recordCutoff(stamps.length ? Math.max(...stamps) : undefined, said, live) }]
      : []),
  ];
  const flow = genUiFlow(segs, message.segments?.length ? cutoffs : cutoffs.map(() => undefined),
    records.map((r) => r.at));
  const head = flow && flow[0]?.kind === "text" ? flow[0].text : "";
  // ONE slot for the cards in both layouts, so a card keeps its place in
  // the tree when the turn's first text arrives after it, and never
  // remounts: its block is the first after the head in both (`cards-0`).
  const ordered: FlowBlock[] = flow
    ? (head ? flow.slice(1) : flow)
    : [
        ...(records.length ? [{ kind: "records" as const, indexes: records.map((_, i) => i) }] : []),
        ...(genUiEvents.length > 0
          ? [{ kind: "cards" as const, indexes: genUiEvents.map((_, i) => i) }]
          : []),
      ];
  // With no write in the turn, the card components keep their old place, last.
  const blocks: FlowBlock[] = writes.length
    ? ordered
    : [...ordered, { kind: "records", indexes: [records.length] }];
  const lastTextIdx = flow ? flow.map((b) => b.kind).lastIndexOf("text") : -1;

  // The tiers that served this answer (WS-45 S3, D90 Q4), for every member.
  // Null with the UI flag off, so the action row is as it was.
  const tierLabel = tierRoutingUiOn() ? tierRouteLabel(message.customEvents) : null;

  const timestamp = new Date(message.timestamp).toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
  });

  // ═══ Redacted turn — this reader is not cleared for it ═══
  // Checked before every other branch because the notice, not the turn, is what
  // exists here: there is no markdown, no tools, no author to align against.
  // Styled as a quiet aside rather than an error — nothing went wrong, the
  // room's access boundary held.
  if (message.redacted) {
    const caps = message.redactedCaps ?? [];
    return (
      <div className="rounded-xl border border-border bg-secondary/40 px-3.5 py-2.5">
        <div className="flex items-start gap-2">
          <Icon name="EyeOff" size={14} className="mt-0.5 shrink-0 text-muted-foreground" />
          <div className="min-w-0 space-y-1">
            <p className="text-[12px] leading-relaxed text-muted-foreground">
              {message.content}
            </p>
            {caps.length > 0 && (
              <p className="text-[10px] text-muted-foreground/70">
                Requires {caps.map(capabilityLabel).join(", ")}
              </p>
            )}
          </div>
          <div className="ml-auto text-[10px] text-muted-foreground/70 shrink-0">
            {timestamp}
          </div>
        </div>
      </div>
    );
  }

  if (isSystem) {
    const content = message.content;
    if (content.startsWith("__ERROR__")) {
      const runError = parseStoredRunError(content.slice(9));
      // The other-account notice switches accounts (owner call, 2026-10-18).
      if (runError.code === "answer_in_other_account") {
        return (
          <OtherAccountNotice
            id={`error:${message.id}`}
            dismissKey={noticeDismissKey(sessionId, message.id)}
            error={runError}
          />
        );
      }
      // Retry re-sends the member's last message (`lib/chatRetry.ts`).
      return (
        <ErrorCard
          id={`error:${message.id}`}
          dismissKey={noticeDismissKey(sessionId, message.id)}
          error={runError}
          onRetry={onRetryMessage ? () => onRetryMessage(message) : undefined}
        />
      );
    }
    // Context-compaction summary pill — styled distinctly so users know
    // the conversation was compressed.
    if (content.startsWith("[CONTEXT SUMMARY")) {
      const lines = content.split("\n");
      const header = lines[0];
      const body = lines.slice(2).join("\n").trim();
      return (
        <div className="rounded-lg border border-primary/20 bg-primary/5 px-3 py-2 text-[11px] text-primary/80">
          <div className="flex items-center gap-1.5 font-medium mb-1">
            <Icon name="ArrowRight" size={12} className="shrink-0" />
            {header}
          </div>
          {body && (
            <pre className="whitespace-pre-wrap text-[10px] text-primary/60 leading-relaxed">{body}</pre>
          )}
        </div>
      );
    }
    return (
      <div className="text-center text-xs text-muted-foreground italic py-1">
        {content}
      </div>
    );
  }

  const handleEditSubmit = async () => {
    if (editPending) return;
    // The words, then the note of the files that are kept (`composeMessage`).
    const trimmed = composeMessage(editText, editItems).trim();
    // An unchanged text is a RESEND (owner, task 1653): it takes the same
    // supersede path as a changed one, so the old answer is replaced and the
    // model reads the note of the writes that already ran. Retry cannot do
    // that: it sends a new turn with no note and keeps the old rows.
    if (!trimmed || !onEditLast) {
      setEditing(false);
      return;
    }
    setEditPending(true);
    setEditError(null);
    const refused = await onEditLast(message.id, trimmed);
    setEditPending(false);
    // Accepted: the edited turn replaces this bubble. Refused: the thread is
    // as it was, and the member keeps the text and reads why.
    if (refused) setEditError(refused);
    else setEditing(false);
  };
  const cancelEdit = () => {
    setEditing(false);
    setEditError(null);
    openEdit();
  };
  const startEdit = onEditLast && !cardAnswer
    ? () => { openEdit(); setEditError(null); setEditing(true); }
    : undefined;

  const handleEditKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    // The main composer's keys: Enter sends and Shift+Enter is a new line.
    if (enterSends({ ...e, isComposing: e.nativeEvent.isComposing }, touchKeyboard())) {
      e.preventDefault();
      void handleEditSubmit();
    } else if (e.key === "Escape") {
      cancelEdit();
    }
  };

  const handleEditInput = (e: React.ChangeEvent<HTMLTextAreaElement>) => {
    setEditText(e.target.value);
    const t = e.currentTarget;
    t.style.height = "auto";
    t.style.height = `${Math.min(Math.max(t.scrollHeight, 32), 300)}px`;
  };

  // ═══ Someone ELSE's turn — left-aligned, with a face and a name ═══
  // Mirrors the right-aligned "mine" bubble below rather than replacing it, so
  // a thread reads as two columns: your side and theirs.  No edit affordance —
  // resending another person's words as your own is not an edit.
  if (isUser && isHuman && !isMine) {
    return (
      <div className="flex items-start gap-2.5 group">
        <PersonAvatar name={authorName} avatarUrl={author?.avatarUrl} />
        <div className="min-w-0 max-w-[88%] sm:max-w-[78%]">
          <div className="flex items-baseline gap-2 mb-1 pl-0.5">
            <span className="text-[11px] font-medium text-foreground">
              {authorName}
            </span>
            <span className="text-[10px] text-muted-foreground">{timestamp}</span>
          </div>
          <div className="px-4 py-2.5 text-[13px] sm:text-sm leading-relaxed bg-secondary text-foreground rounded-2xl rounded-tl-md">
            {cardAnswer ? (
              <CardAnswerContent answer={cardAnswer} />
            ) : (
              <UserWords message={message} sessionId={sessionId} />
            )}
          </div>
          {message.content.trim() && (
            <div className="flex items-center gap-2 mt-1 pl-0.5">
              <MessageActionBar
                content={cardAnswer ? cardAnswerText(cardAnswer) : wordsOfMessage(message.content)}
                messageId={message.id}
                role="user"
              />
            </div>
          )}
        </div>
      </div>
    );
  }

  if (isUser) {
    return (
      <div className="flex justify-end group">
        {editing && onEditLast ? (
          /* ═══ Edit mode — a variant of the chat composer (owner, 2026-10-09).
             Same container, radius, padding and Send button as the composer
             in AgentChat. The cue is the primary border and a Pencil icon,
             tokens only. The keyboard hint shows on a desktop pointer only. */
          <div className="w-full sm:max-w-[85%]">
            <div className="rounded-2xl border border-primary/40 bg-secondary/50 tech-transition">
              <div className="flex items-center gap-1.5 pl-3 pr-1 pt-1.5 text-[11px] text-muted-foreground">
                <Icon name="Pencil" size={12} className="shrink-0 text-primary" />
                <span className="font-medium text-foreground">Editing</span>
                <span className="hidden lg:inline pointer-coarse:hidden truncate">
                  · Ctrl+Enter to send · Esc to cancel
                </span>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={cancelEdit}
                  className="ml-auto"
                >
                  Cancel
                </Button>
              </div>
              <div className="flex items-end gap-2 px-2 pt-1 pb-2">
                <textarea
                  ref={editRef}
                  value={editText}
                  onChange={handleEditInput}
                  onKeyDown={handleEditKeyDown}
                  rows={1}
                  aria-label="Edit your message"
                  className="flex-1 resize-none bg-transparent px-1 py-1.5 text-[16px] sm:text-sm text-foreground placeholder-muted-foreground focus:outline-none overflow-y-auto scrollbar-thin"
                  style={{ minHeight: "32px", maxHeight: "300px" }}
                />
                <ChatSendButton
                  type="button"
                  onClick={() => void handleEditSubmit()}
                  disabled={!canSendEdit(editText, editItems)}
                  loading={editPending}
                  label="Send edited message"
                  title="Send edited message"
                />
              </div>
              <div className={editItems.length > 0 ? "pb-2" : undefined}>
                <PendingChips
                  items={editItems}
                  onRemove={(id) => { setEditItems((xs) => xs.filter((x) => x.id !== id)); editRef.current?.focus(); }}
                  onRetry={() => {}}
                />
              </div>
              {editError && (
                <p role="alert" className="flex items-start gap-1.5 px-3 pb-2 text-[11px] text-destructive">
                  <Icon name="AlertCircle" size={12} className="mt-0.5 shrink-0" />
                  <span className="min-w-0">{editError}</span>
                </p>
              )}
            </div>
          </div>
        ) : isSteered(message) ? (
          /* ═══ A steer (owner, 2026-10-12, lib/chatSteer.ts) ═══
             Words the member added to a reply while the agent worked. A
             small note, not a new turn: a quiet tinted box, the words, and
             one line under it that says what the server did with them. */
          <div className="max-w-[88%] sm:max-w-[78%]" data-chat-steer={message.steerAck ?? "added"}>
            <div className="flex items-start gap-1.5 rounded-xl border border-primary/20 bg-primary/5 px-3 py-1.5 text-[13px] sm:text-sm leading-relaxed text-foreground">
              <Icon name="MessageSquarePlus" size={13} className="mt-1 shrink-0 text-primary" />
              {/* A card answer that steered a live run (review of #942): the
                  answered card, never the envelope the model reads. */}
              {cardAnswer ? (
                <CardAnswerContent answer={cardAnswer} />
              ) : (
                <div className="min-w-0"><UserWords message={message} sessionId={sessionId} /></div>
              )}
            </div>
            <div className="mt-1 flex items-center justify-end gap-1.5 pr-0.5 text-[10px] text-muted-foreground">
              {message.steerAck === "sending" ? (
                <>
                  <Icon name="Loader2" size={10} className="animate-spin shrink-0" />
                  <span>Adding to the reply…</span>
                </>
              ) : message.steerWaiting ? (
                <span data-steer-waiting>{STEER_WAITING}</span>
              ) : (
                <>
                  <Icon name="Check" size={10} className="shrink-0 text-success" />
                  <span>Added to the reply</span>
                </>
              )}
              <span>{timestamp}</span>
            </div>
          </div>
        ) : (
          /* ═══ Normal user bubble — compact, right-aligned, no avatar ═══ */
          <div className="max-w-[88%] sm:max-w-[78%]">
            <div
              onDoubleClick={startEdit}
              {...(DESIGN_REFRESH ? { "data-chat-turn": "user" } : {})}
              className={`px-4 py-2.5 text-[13px] sm:text-sm leading-relaxed bg-primary/15 text-foreground rounded-2xl rounded-tr-md tech-transition ${cardAnswer ? "" : "glass:bg-primary glass:text-primary-foreground "}glass:text-body glass:sm:text-body glass:leading-normal glass:rounded-[16px] glass:rounded-br-[6px] ${startEdit ? `cursor-pointer select-none hover:bg-primary/20${cardAnswer ? "" : " glass:hover:bg-primary"}` : ""}`}
              title={startEdit ? "Double-click to edit" : undefined}
            >
              {cardAnswer ? (
                <CardAnswerContent answer={cardAnswer} />
              ) : (
                <UserWords message={message} sessionId={sessionId} onPrimary />
              )}
            </div>
            <div className="flex items-center justify-end gap-2 mt-1 pr-0.5 opacity-100 transition-opacity">
              {message.content.trim() && (
                <MessageActionBar
                  content={cardAnswer ? cardAnswerText(cardAnswer) : wordsOfMessage(message.content)}
                  messageId={message.id}
                  role="user"
                  onEdit={startEdit}
                  onMove={onMoveToNewChat && !cardAnswer ? () => onMoveToNewChat(message) : undefined}
                />
              )}
              {isEdited(message) && (
                <span className="text-[10px] text-muted-foreground">Edited</span>
              )}
              <div className="whitespace-nowrap text-[10px] text-muted-foreground">{timestamp}</div>
            </div>
          </div>
        )}
      </div>
    );
  }

  // One generative-UI card, by its index in `genUiEvents`. Both orders draw
  // through it: the old order and the stream order of `genUiFlow`.
  const renderGenUi = (i: number) => {
    const spec = genUiEvents[i];

    const rec = (spec && typeof spec === "object"
      ? spec : {}) as Record<string, unknown>;
    const requestId =
      typeof rec.request_id === "string" ? rec.request_id : null;
    const act = (msg: string) => {
      if (requestId && onHitlRespond) onHitlRespond(requestId, msg);
      else onChoice?.(msg);
    };
    const answered = requestId
      ? (askAnswers?.get(requestId) ?? toolAnswers.get(requestId))
      : undefined;
    const decline = requestId && onHitlDecline ? () => onHitlDecline(requestId) : undefined;
    // An element that needs the member is marked, so the pin above
    // the composer can find it and scroll to it (§24 rule 1).
    const ask = genUiPlacement(spec) === "ask";
    const askAttr = ask ? { "data-chat-ask": genUiTarget(message.id, i, spec) } : {};
    if (panelHost && isPanelView(spec)) {
      // The chip names the view (task 6442): its title, else a heading in
      // it. Its id is the live stream's id, so a click focuses the tab that
      // the stream opened, and never opens a second one.
      const title = genUiPanelTitle(spec);
      return (
        <Button
          key={i}
          type="button"
          variant="secondary"
          size="sm"
          icon="AppWindow"
          data-genui-panel-chip=""
          onClick={() => openGenUI({
            id: genUiPanelId(spec),
            title,
            sessionId,
            spec,
          })}
        >
          <span className="font-medium text-foreground">{title}</span>
          <span>· Open beside the chat</span>
        </Button>
      );
    }
    // A long card rolls up when a newer card arrives (`components/RollupCard`).
    // An ask that still waits never does: the pin's own rule says when.
    // A root `card`, and a template with its own head, has its own title
    // row, and that row is the one toggle. A root card never wore an icon,
    // and a template draws its own, so neither gets one. A frame does.
    const target = genUiTarget(message.id, i, spec);
    const title = unfenced(genUiTitle(spec)) || "Card";
    const header = genUiRootOwnsHead(spec) ? "own" : "frame";
    const icon = header === "own" ? undefined : "LayoutTemplate";
    if (ask) {
      // An answered card folds to one line that says what happened (§29
      // rule 1, owner report 2026-10-19). It never folds to a bare title.
      return (
        <RollupCard key={i} id={target} title={title} icon={icon} header={header}
          askTarget={answered === undefined ? target : undefined}
          answered={answered !== undefined} summary={askOutcome(spec, answered) || undefined}>
          <div {...askAttr} className="min-w-0 outline-none">
            <GenerativeUINode spec={spec} onAction={act} answered={answered} onDecline={decline} />
          </div>
        </RollupCard>
      );
    }
    // A result card: a long one opens cut, with "Show all" (§29 rule 2).
    return (
      <RollupCard key={i} id={target} title={title} icon={icon} header={header} clamp>
        <GenerativeUINode spec={spec} onAction={act} answered={answered} onDecline={decline} />
      </RollupCard>
    );
  };

  // One receipt record of the turn: the answered approval lines of one place,
  // or the write cards. Its key is stable, so a record that moves keeps its
  // state (an email draft keeps the member's edits).
  const renderRecord = (record: { lines?: ConfirmationReceipt[]; card?: TurnCard }) =>
    record.card ? (
      <div key={record.card.key} className="mt-3">{record.card.node}</div>
    ) : record.lines ? (
      <ConfirmationReceipts
        key={`lines-${record.lines[0].key}`}
        receipts={collapsedReceipts(record.lines)}
        onUndo={onUndo}
        onUndoArchive={onUndoArchive}
      />
    ) : (
      <EntityIndexContext.Provider key="writes" value={null}>
        <div className="min-w-0">
          {/* Inline email-assistant cards (editable draft, rule disable/delete).
              Inert unless the message holds email-assistant tool calls. */}
          <EmailToolCards
            toolEvents={emailCardEvents}
            accountId={emailContext?.accountId}
            emailId={emailContext?.emailId}
          />
          {/* Inline task-manager cards. Inert unless the message holds
              my_tasks_* tool calls. */}
          <TaskToolCards toolEvents={receiptEvents} />
          {/* Inline projects-assistant cards (WS-27bm). */}
          <ProjectToolCards toolEvents={receiptEvents} mine={ranByViewer(message, viewerEmail)} />
          {/* The receipts of the assistant profile writes, each with Undo
              (WS-63 PZ-6a). */}
          <ProfileToolCards toolEvents={receiptEvents} />
        </div>
      </EntityIndexContext.Provider>
    );

  // ═══ STU-CHAT (task 5842): the coding trail owns the turn of a build thread ═══
  // The steps, the words between them, and each card at its place: one timeline, as in Copilot. A
  // card keeps the place that `genUiFlow` gives it among the words. An approval line goes right after
  // the step that asked for it (`stepOfAnswer`). A card that waits goes to the foot of the trail. The
  // cards that came after the last step draw after the answer, in their order. Off the gate, none of
  // this runs, and the turn is main's (`trailOffArm.test.tsx`).
  const codingTurn = codingTrail && dedupedToolEvents.length > 0 ? (() => {
    const words = steps.body ?? [];
    const cut = answerStart(words.length, dedupedToolEvents);
    const clamp = (at: number | undefined) => Math.min(Math.max(at ?? words.length, 0), words.length);
    const inserts: TrailInsert[] = [];
    const late: { at: number; key: string; node: React.ReactNode }[] = [];
    const place = (key: string, at: number, node: React.ReactNode) => {
      if (at <= cut) inserts.push({ key, node, place: { kind: "segment", at } });
      else late.push({ at, key, node });
    };
    const byStep = new Map<string, ConfirmationReceipt[]>();
    const byWords = new Map<number, ConfirmationReceipt[]>();
    for (const r of receipts ?? []) {
      const step = r.cutoff === undefined || r.cutoff <= cut ? stepOfAnswer(dedupedToolEvents, r.cutoff, r.at) : null;
      if (step) byStep.set(step, [...(byStep.get(step) ?? []), r]);
      else byWords.set(clamp(r.cutoff), [...(byWords.get(clamp(r.cutoff)) ?? []), r]);
    }
    // ASK-1b: the answered cards and the approval lines, in the order of the answers, so the first
    // one stands first at one place. A question card draws right after the step that asked it, when
    // no words came between. Without a step it draws among the words, as before.
    const answered: { time: number; add: () => void }[] = [];
    for (const card of turnCards ?? []) {
      const at = clamp(card.at);
      const asked = dedupedToolEvents.find((e) => e.id === card.step && (e.segmentCutoff ?? at) >= at);
      answered.push({ time: card.answeredAt ?? 0, add: () => (asked
        ? inserts.push({ key: `turn:${card.key}`, node: renderRecord({ card }), place: { kind: "step", id: asked.id } })
        : place(`turn:${card.key}`, at, renderRecord({ card }))) });
    }
    for (const [id, lines] of byStep) {
      answered.push({ time: lines[0].at ?? Number.MAX_SAFE_INTEGER, add: () =>
        inserts.push({ key: `rcpt:${id}`, node: renderRecord({ lines }), place: { kind: "step", id } }) });
    }
    for (const [at, lines] of byWords) {
      answered.push({ time: lines[0].at ?? Number.MAX_SAFE_INTEGER, add: () => place(`rcpt@${at}`, at, renderRecord({ lines })) });
    }
    answered.sort((a, b) => a.time - b.time).forEach((a) => a.add());
    // A card reads the names of the turn, as in main's flow.
    const ui = (i: number) => <EntityIndexContext.Provider value={entityIndex}>{renderGenUi(i)}</EntityIndexContext.Provider>;
    genUiEvents.forEach((spec, i) => {
      const c = cutoffs[i];
      const stamped = typeof c === "number" && Number.isInteger(c) && c >= 0;
      const rec = (spec && typeof spec === "object" ? spec : {}) as Record<string, unknown>;
      const requestId = typeof rec.request_id === "string" ? rec.request_id : null;
      const answered = requestId ? (askAnswers?.get(requestId) ?? toolAnswers.get(requestId)) : undefined;
      // Only a BLOCKING ask waits at the foot, as `askPin.genUiAsk` decides: it has a request id,
      // nobody answered it, the run is live, and the side panel does not hold it. Every other card,
      // a button card with no request id too, sits at its cutoff (review of PR 4185).
      const blocking = genUiPlacement(spec) === "ask" && !!requestId && answered === undefined
        && !!message.isThinkingActive && rec.surface !== "panel";
      if (blocking) {
        inserts.push({ key: `ui:${i}`, node: ui(i), place: { kind: "wait" } });
      } else if (stamped) {
        place(`ui:${i}`, c, ui(i));
      } else {
        late.push({ at: Number.POSITIVE_INFINITY, key: `ui:${i}`, node: ui(i) });
      }
    });
    // The write cards (email, tasks, projects, profile) are inert unless the turn holds their tools.
    if (writes.length) place("writes", clamp(stamps.length ? Math.max(...stamps) : undefined), renderRecord({}));
    else late.push({ at: Number.POSITIVE_INFINITY, key: "writes", node: renderRecord({}) });
    if (trailWaiting) inserts.push({ key: trailWaiting.key, node: trailWaiting.node, place: { kind: "wait" } });
    // A stable sort: at one place, the order above (approvals, question cards, cards, writes).
    late.sort((a, b) => a.at - b.at);
    return { inserts, late };
  })() : null;

  // ═══ Assistant message — no bubble, renders directly ═══
  return (
    <ArtifactOpenContext.Provider value={artifactOpeners}>
    <div className="group" {...(DESIGN_REFRESH ? { "data-chat-turn": "assistant" } : {})}>
      {/* Which agent is speaking — only in a thread where that is a real
          question (see showAgentLabel). The turn's layout is otherwise
          untouched. */}
      {showAgentLabel && <AgentLabel agentName={message.authorEmail!} />}
      {/* Content renders directly in the chat window — no wrapper bubble.
          ThinkingContainer, code blocks, and artifact cards have their own
          visual containers. Only the timestamp and action bar are added. */}
      <MarkdownMessage
        content={flow && !codingTurn ? head : answerContent}
        // In flow order the caret sits on the LAST text block, wherever it is.
        streaming={flow && !codingTurn ? message.streaming && !!head && lastTextIdx === 0 : message.streaming}
        toolEvents={trailToolEvents}
        progressLines={message.progressLines}
        progressNotice={message.progressNotice?.text}
        isThinkingActive={message.isThinkingActive}
        firstLine={message.firstLine}
        phaseWord={message.phaseWord}
        quietStep={message.quietStep}
        reasoningBlocks={message.reasoningBlocks}
        segments={flow && !codingTurn ? (head ? [{ id: "flow-head", text: head }] : undefined) : steps.body}
        onChoice={onChoice}
        sessionId={sessionId}
        entityPills={pills}
        entityIndex={entityIndex ?? undefined}
        fences
        taskRefs={refs}
        // The chat reply links `task 171` too, for a task it used (task
        // 1595). The reply only: a card, the task card and the saved links
        // keep the bare `#171`.
        wordForm={usedTasks}
        linkChips={linkChips}
        evidenceFor={evidenceFor}
        trailInserts={codingTurn?.inserts}
        stepLines={stepsLive && steps.lines.length > 0 ? steps.lines : undefined}
        stepTrail={stepTrail}
      />
      {/* Inline artifact cards — dismissable (persisted), keyed by sha/path. */}
      {(() => {
        const visible = artifactEvents.filter(
          (a) => !dismissed.has(a.sha256 ?? a.path),
        );
        if (visible.length === 0) return null;
        // The pictures of this message, in order, for Back and Next in the viewer.
        const pictureEntries = visible.filter(isPictureArtifact).map(artifactEntry);
        return (
          <div className="mt-3 space-y-2">
            {visible.map((a) => {
              const id = a.sha256 ?? a.path;
              return (
                <DismissableCard key={id} onDismiss={() => dismissToolCard(id)}>
                  <ArtifactCard
                    artifact={a}
                    sessionId={sessionId}
                    onOpen={onFileOpen}
                    pictures={pictureEntries}
                    // Absent where the board would lose its minimum width
                    // (`lib/sidePanelFit.ts`): the card then opens the
                    // full-screen viewer instead.
                    onOpenInSidePanel={
                      panelFits
                        ? (entry) =>
                            openDoc({ path: entry.path, name: entry.name, sessionId })
                        : undefined
                    }
                  />
                </DismissableCard>
              );
            })}
          </div>
        );
      })()}
      {/* Inline generative-UI trees — agent-pushed declarative components.
          surface:"panel" specs render as a compact open-chip (the immersive
          view lives in the side panel); specs carrying a request_id route
          interactions through the blocking HITL resume path. */}
      {/* STU-CHAT: the cards that came after the last step, after the answer, in their order. */}
      {codingTurn && codingTurn.late.length > 0 && (
        <EntityIndexContext.Provider value={entityIndex}>
          {codingTurn.late.map((l) => <div key={`late:${l.key}`} data-turn-late="" className="mt-3">{l.node}</div>)}
        </EntityIndexContext.Provider>
      )}
      {!codingTurn && blocks.length > 0 && (
        <EntityIndexContext.Provider value={entityIndex}>
          {blocks.flatMap((b, k) => {
            // The key counts the blocks of its own kind, so a receipt that
            // arrives never renumbers a card or a text block.
            const nth = blocks.slice(0, k).filter((x) => x.kind === b.kind).length;
            if (b.kind === "records") return b.indexes.map((i) => renderRecord(records[i] ?? {}));
            return b.kind === "cards" ? (
              <div key={`cards-${nth}`} className="mt-3 space-y-2">
                {b.indexes.map((i) => renderGenUi(i))}
              </div>
            ) : (
              <div key={`text-${nth}`} className="mt-3 text-[12px] sm:text-[13px] text-foreground leading-relaxed min-w-0 glass:text-body glass:sm:text-body glass:leading-normal glass:glass-prose">
                <MarkdownBody
                  content={b.text}
                  onChoice={onChoice}
                  sessionId={sessionId}
                  entityPills={pills}
                  entityIndex={entityIndex ?? undefined}
                  fences
                  taskRefs={refs}
                  wordForm={usedTasks}
                  linkChips={linkChips}
                  caret={!!message.streaming && flow!.indexOf(b) === lastTextIdx}
                />
              </div>
            );
          })}
        </EntityIndexContext.Provider>
      )}
      {/* The approval card of a Studio record change (STU-B2c-2c). Inert
          unless the message holds an ask of a studio_record_* write tool. */}
      <StudioToolCards toolEvents={dedupedToolEvents} sessionId={sessionId} />
      {/* The map card of the chat (STU-MAPS MAPS-1b-i). Inert unless the message holds a
          `map_card` event of show_map. Its code loads only then (`MapToolCards` above). */}
      {hasMapCard(message.customEvents) ? <MapToolCards customEvents={message.customEvents} /> : null}
      <GenerativeUIPanel
        agentState={message.agentState}
        customEvents={message.customEvents}
      />
      {!message.streaming && (
        <div className="flex items-center gap-2 mt-1.5 opacity-100 transition-opacity">
          {/* The hello is words that code wrote, not a model answer: no Copy
              and no feedback under it (BUD-1). */}
          {answerContent.trim() && !isHelloRow(message.id) && (
            <MessageActionBar
              content={answerContent}
              messageId={message.id}
              role="assistant"
              sessionId={sessionId}
              onRetry={onRetryMessage ? () => onRetryMessage(message) : undefined}
            />
          )}
          {profileMarkShown(message, viewerEmail) && (
            <Button
              variant="ghost"
              size="none"
              layout="inline-flex items-center"
              href="/settings/assistant"
              data-profile-mark=""
              title="Your profile was used in this answer. Open Assistant settings."
              className="gap-0.5 px-1 py-0.5 text-[10px]"
            >
              <Icon name="UserRound" size={11} />
              Profile
            </Button>
          )}
          {tierLabel && <AnswerDetails tierLabel={tierLabel} />}
          <div className="text-[10px] text-muted-foreground">{timestamp}</div>
        </div>
      )}
      {/* Last, the skill offer of the turn (STU-F6a), dark behind
          STUDIO_SKILL_OFFER_ORGS (the shell read serves it). It comes after the turn ends, so it sits
          under the action bar and its arrival moves no part of the turn. It
          reads only the typed words and the catalog, never a tool argument
          or a tool result. The ONE mount of the card. */}
      {skillOfferOf && skillOfferShown && (
        <SkillOfferCard
          turn={{
            messageId: message.id,
            streaming: !!message.streaming,
            solo: skillOfferOf.solo,
            ranByViewer: ranByViewer(message, viewerEmail),
            prompt: offerPrompt(skillOfferOf.prompt, viewerEmail),
            calls: dedupedToolEvents,
          }}
        />
      )}
    </div>
    </ArtifactOpenContext.Provider>
  );
}

// Memoised: the message store updates immutably (every change yields a NEW
// message object), so a reference check on `message` re-renders exactly the
// messages that changed and skips the rest — without this, every streamed token
// re-ran ReactMarkdown for every message in the thread. Callbacks are stable
// (the parent useCallback's them), so comparing their identity is safe.
//
// Authorship rides on `message`, so the reference check above already catches a
// turn that gains an author or becomes redacted (the store replaces the object).
// What it does NOT catch is the room changing around a message that didn't:
// the reader's own identity, and the participant list a name and avatar are
// looked up in — both compared here, the latter field-wise because callers
// commonly derive the array inline and a fresh array every render would defeat
// the memo entirely.
function sameParticipants(
  a?: BubbleParticipant[],
  b?: BubbleParticipant[],
): boolean {
  if (a === b) return true;
  if (!a || !b || a.length !== b.length) return false;
  return a.every(
    (p, i) =>
      p.subject === b[i].subject &&
      p.displayName === b[i].displayName &&
      p.avatarUrl === b[i].avatarUrl,
  );
}

export default React.memo(MessageBubble, (a, b) =>
  a.message === b.message &&
  a.sessionId === b.sessionId &&
  a.onChoice === b.onChoice &&
  // The blocking-card answer. Left out, a bubble kept the handler of the
  // render when the card arrived, with a stale `submitText` inside it, so a
  // 409 fallback could queue the answer behind a run that had ended.
  a.onHitlRespond === b.onHitlRespond &&
  a.onHitlDecline === b.onHitlDecline &&
  a.askAnswers === b.askAnswers &&
  a.onEditLast === b.onEditLast &&
  a.onMoveToNewChat === b.onMoveToNewChat &&
  a.onRetryMessage === b.onRetryMessage &&
  a.onFileOpen === b.onFileOpen &&
  a.emailContext?.accountId === b.emailContext?.accountId &&
  a.emailContext?.emailId === b.emailContext?.emailId &&
  a.viewerEmail === b.viewerEmail &&
  a.sessionAgentName === b.sessionAgentName &&
  a.entityPills === b.entityPills &&
  a.taskRefAgent === b.taskRefAgent &&
  // The skill offer (STU-F6a): AgentChat derives the object inline, so it
  // is compared field-wise. The prompt is a store message, kept by identity.
  a.skillOfferOf?.prompt === b.skillOfferOf?.prompt &&
  a.skillOfferOf?.solo === b.skillOfferOf?.solo &&
  // The receipt lines (task 5553): AgentChat filters them inline, so they are
  // compared one by one. A line that changes is a new object.
  (a.receipts?.length ?? 0) === (b.receipts?.length ?? 0) &&
  (a.receipts ?? []).every((r, i) => r === b.receipts?.[i]) &&
  // The question cards of the turn (task 5538): the key names the card and its
  // answer, and a folded card has nothing else that changes.
  (a.turnCards?.length ?? 0) === (b.turnCards?.length ?? 0) &&
  (a.turnCards ?? []).every((c, i) => c.key === b.turnCards?.[i].key && c.at === b.turnCards?.[i].at
    && c.step === b.turnCards?.[i].step) &&
  a.trailWaiting === b.trailWaiting &&
  sameParticipants(a.participants, b.participants),
);
