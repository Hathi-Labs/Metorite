"use client";

import { PasteRefChip } from "@/components/PasteRefChip";
import { readRef, refToArtifact, type ClipRef } from "@/lib/appClipboard";
import { useFileDrop } from "@/lib/useFileDrop";
import { DropOverlay } from "@/components/DropOverlay";
import Button from "@/components/ui/Button";
import AppIcon, { themedIcon } from "@/components/Icon";
import { useState, useEffect, useRef } from "react";
import { Email } from "../lib/types";
import { NO_DATE, fullDateLabel, initials, buildOptimisticSent, bodyMatchKey } from "../lib/utils";
import { useEmailStore, isRealFolder, foldersInScope } from "../lib/emailStore";
import {
  fromWarning, mailboxOf, ownAddresses, replyRecipients, sendBlocked,
} from "../lib/mailbox";
import { getSentFrom } from "../lib/api";
import { withFailedFiles } from "../lib/attachmentRow";
import { FromRow } from "./FromRow";
import { MailboxChip, mailboxLabel } from "./MailboxChip";
import {
  fetchFullBody, getEmail, listThread, createRule,
  fileToSendAttachment, forwardEmail,
  type SendAttachment, type ArtifactAttachmentRef,
} from "../lib/api";
import {
  OUTLOOK_SUBSET_UNSENT, forwardFailure, forwardFilesOf, forwardRequest, outlookSubset,
  type ForwardFile,
} from "../lib/forward";
import { ForwardFileChips } from "./ForwardFileChips";

/** Why Pop out is off on a forward that keeps a file of the email. */
const POP_OUT_LOSES_FILES =
  "The full composer cannot send the files of the email. Take the files out to open it.";
import { useDraftSession } from "../lib/useDraftSession";
import { ArtifactAttachPicker } from "./ArtifactAttachPicker";
import { ComposerQuote, AiButton } from "./ComposerAI";
import { DraftFilesNote } from "./DraftFilesNote";
import { draftCc } from "../lib/draftRecipients";
import { DraftAssistant } from "./DraftAssistant";
import { ComposerBody, ComposerExpandButton, useComposerSize } from "./ComposerSize";
import { MessageContent } from "./MessageContent";
import { remoteHtmlId } from "../lib/htmlPrefetch";
import { AttachmentList } from "./AttachmentList";
import { createSignatureTurns, getSignatureForms, kindFrom, NO_FORMS, seedReply, stripSignature } from "../lib/signature";
import { RecipientInput } from "./RecipientInput";
import { ConversationView, DraftCard, isDraftEmail } from "./ConversationView";
import { DESIGN_REFRESH } from "@/lib/designRefresh";
import { ContactTrigger, RecipientSummary } from "./ContactCard";
import { LabelMenu } from "./LabelMenu";
import { LabelChip } from "./LabelChip";
import { MessageTimelineModal } from "./MessageTimelineModal";
import { MessageActions, MessageReplyBar } from "./MessageActions";
import { useMarkDone } from "./useMarkDone";
import { showsReplyBar } from "../lib/messageActions";
import { toggleLightVersion, useLightVersions } from "../lib/lightVersion";
import { useViewMode } from "@/components/ViewModeProvider";
import { revealWithin } from "@/lib/scrollWithin";
import { useLiveRefresh } from "@/lib/liveRefresh";
import {
  FILES_TOO_LARGE, autosaveWait, createAutosave, draftsToDiscard, failedSaveStatus,
  continuedBody, draftToContinue, isForwardSubject, draftToUpdate, holdPick, pickProblem, recordSave,
  sendsFilesDirect,
  draftToSend, NOTHING_SENT, type SendPress,
  DRAFT_HOLDS_REMOVED_FILE, filesAfterFailure, filesForSave, filesSaved, filesTried, recordOf, withUnsure, type DraftFiles,
  continuesDraft, draftHoldsFile, listedFileNames, storedForPopOut,
  DRAFT_MAY_HOLD_FILES, SEND_STOPPED_UNSEEN, continuedOf, draftToReplace, noteContinued, replaceNeedsWord, takeStale,
  saveFailureText, sendFailureText,
  supersededDraft, NO_COMPOSER_DRAFTS, draftsAfterSend, markGone, newReplyDrafts, ownDraft,
  retireDrafts, threadWithoutComposerDrafts,
  type ComposerDrafts, type DraftHandOver, type DraftStatus, type SavedDraft,
} from "../lib/draftAutosave";
import {
  clearSendFailure, holdDrafts, sendWithFiles, settleSaves, showSendFailure, useSendingDrafts,
} from "../lib/sendWithFiles";

interface EmailDetailProps {
  email: Email | null;
}

export function EmailDetail({ email }: EmailDetailProps) {
  const {
    updateEmail, deleteEmail, openCompose, hydrateEmail, folders,
    accounts, selectedAccountId, sendEmail, saveDraft, sendDraft,
    viewerCommand, setViewerCommand, triggerSync, softRefresh,
    captureEmailToTasks, authErrors, viewAll, selectFolder,
    composeOpen, composeDraftId,
  } = useEmailStore();
  const sendingDrafts = useSendingDrafts((s) => s.held);
  const hiddenDraftIds = sendingDrafts.filter((d) => !d.card).map((d) => d.id);
  // The mailbox of the open mail. Every act on it runs there: the signature,
  // the thread, the drafts, the AI draft and the send. The selected view never
  // decides it (EM-T8a, D-EM-19, MB-2).
  const mailboxId = mailboxOf(email, selectedAccountId);
  // ── The sending mailbox of the inline reply (EM-T8c, D-EM-20) ──
  // It starts on the mailbox of the mail. The From row can pick another one
  // for this mail; a new reply (startReply) starts on the mail's mailbox again.
  const [fromPick, setFromPick] = useState<{ mail: string; id: string } | null>(null);
  const fromId = fromPick && fromPick.mail === email?.id ? fromPick.id : mailboxId;
  // From another mailbox the reply goes as new mail: the provider cannot
  // answer a mail of another mailbox, and the gateway refuses it (MB-6).
  const sameConversation = fromId === mailboxId;
  // Drafts of an old mailbox, deleted once the new mailbox has its own copy.
  const staleDraftsRef = useRef<string[]>([]);
  // The From of NOW, for a save that started before a change of From.
  const liveFromRef = useRef(fromId);
  useEffect(() => {
    liveFromRef.current = fromId;
  }, [fromId]);
  /** Delete each draft of an old mailbox. Call it only once the new mailbox
   *  holds the message, or the member could lose it. A continued draft stays
   *  until the mail went out (`takeStale`, task 7413). */
  const dropDrafts = (list: string[], sent = false) => {
    for (const id of takeStale(list, sent)) void deleteEmail(id);
  };
  const dropStaleDrafts = () => dropDrafts(staleDraftsRef.current);
  const [usualSender, setUsualSender] = useState<Record<string, string>>({});
  const { isMobile } = useViewMode();
  const { enabled: canMarkDone, markDone } = useMarkDone();
  const [starred, setStarred] = useState(email?.isStarred ?? false);
  const [read, setRead] = useState(email?.isRead ?? true);
  const [flagged, setFlagged] = useState(email?.isFlagged ?? false);
  const [showMoreMenu, setShowMoreMenu] = useState(false);
  // The message whose activity is open. Each card of a thread can open its own.
  const [timelineFor, setTimelineFor] = useState<Email | null>(null);
  // The messages the member asked to see as sent, on their light sheet.
  const lightVersions = useLightVersions();
  const [showMoveMenu, setShowMoveMenu] = useState(false);
  const [showLabelMenu, setShowLabelMenu] = useState(false);
  const [replyMode, setReplyMode] = useState<"reply" | "reply-all" | "forward" | null>(
    null
  );
  // Which message in the thread the open composer is replying to (Outlook lets
  // you reply to any message in a conversation, not just the latest).
  const [replyTargetId, setReplyTargetId] = useState<string | null>(null);
  const [replyBody, setReplyBody] = useState("");
  // The quoted trailing email, kept OUT of the editable textarea so it's never
  // edited (or fed to the AI drafter); reattached to the body on send.
  const [replyQuote, setReplyQuote] = useState("");
  const [replyTo, setReplyTo] = useState("");
  const [replyCc, setReplyCc] = useState("");
  const [replyBcc, setReplyBcc] = useState("");
  // Cc/Bcc rows are shown for Reply All (and Forward) and hidden for a
  // sender-only Reply; the toggle below flips this so the fields appear/vanish
  // with the reply mode. A manual reveal is offered when they're hidden.
  const [showReplyCc, setShowReplyCc] = useState(false);
  // AI draft/improve bar (sparkles button in the composer footer).
  const [aiOpen, setAiOpen] = useState(false);
  const [aiInstruction, setAiInstruction] = useState("");
  // The account signature's plain text — it lives IN the reply body (seeded on
  // open, no separate card); kept here to judge whether the user has typed
  // anything beyond it (the AI bar's Draft-vs-Improve).
  const [sigForms, setSigForms] = useState(NO_FORMS);
  // The seed of each reply, and each change of From (WS-17 SG-5c).
  const [signature] = useState(() => createSignatureTurns(seedReply, setReplyBody));
  // A read that waits must not change a reply that closed.
  useEffect(() => {
    if (!replyMode) signature.end();
  }, [replyMode, signature]);
  useEffect(() => {
    let alive = true;
    void getSignatureForms(fromId).then((s) => {
      if (alive) setSigForms(s);
    });
    return () => {
      alive = false;
    };
  }, [fromId]);
  const [replyAttachments, setReplyAttachments] = useState<SendAttachment[]>([]);
  const [replyArtifacts, setReplyArtifacts] = useState<ArtifactAttachmentRef[]>([]);
  // The files of the email in a forward, each kept by default. The forward
  // sends through POST /email/forward, which carries them (follow-up 4 of #766).
  const [forwardFiles, setForwardFiles] = useState<ForwardFile[]>([]);
  // The files of now, for a send in the same click that changed them.
  const forwardFilesRef = useRef<ForwardFile[]>([]);
  forwardFilesRef.current = forwardFiles;
  // A refused forward that a forward without files can fix (413, Outlook, IMAP).
  const [offerNoFiles, setOfferNoFiles] = useState(false);
  // The pane got no answer about a forward, so the mail can still go out
  // (review round 1, P2). The pane offers "Open Sent", never a retry.
  const [forwardUnsure, setForwardUnsure] = useState(false);
  const [sendErr, setSendErr] = useState<string | null>(null);
  // One inline send at a time (EM-T10 item 7, EM-G3c-2-f10). The ref is the
  // guard, because a second click or Ctrl+Enter can come before a render.
  // The state draws the Send button as loading.
  const sendingRef = useRef(false);
  const [sending, setSending] = useState(false);
  // The record of the send that runs, or null (task 7503).
  const pressRef = useRef<SendPress | null>(null);
  // The fields of a reply are read-only while it sends.
  const [frozen, setFrozen] = useState(false);
  // Each step asks the autosave to save the reply again after a send failed.
  const [resave, setResave] = useState(0);
  // True when the mail changed while it sends. A failed send then saves it.
  const changedRef = useRef(false);
  // The From that the member picked last, and the session of its reply. Only
  // the press of Send reads it, because its signature can still load. Each
  // save and each draft list uses `liveFromRef`, the loaded From.
  const pickedFromRef = useRef<{ session: number; id: string } | null>(null);
  // True while the reply shows.
  const shownRef = useRef(false);
  useEffect(() => {
    shownRef.current = replyMode !== null;
    return () => {
      shownRef.current = false;
    };
  }, [replyMode]);
  // ── Auto-save (Gmail-style): the reply persists as a Drafts message as you
  //    type, so closing the composer never loses it. draftIdRef holds the local
  //    id of the saved draft so repeated saves update it in place (no dupes). ──
  const draftIdRef = useRef<string | null>(null);
  // The drafts that the inline reply holds, as state, not a ref. The thread
  // hides them while the reply is open, in the same render that gets the
  // refetched row. Else the reply showed twice (owner report, 2026-10-14).
  const [composerDrafts, setComposerDrafts] = useState<ComposerDrafts>(NO_COMPOSER_DRAFTS);
  // The resolved message object the composer is replying to — kept in a ref so
  // the auto-save effect / send handlers (which sit above the early return) read
  // the live target without re-subscribing. Set each render once `view` exists.
  const replyTargetRef = useRef<Email | null>(null);
  // The reply/forward composer block — scrolled into view when opened from a
  // conversation card so the draft box isn't off-screen below a long thread.
  const composerRef = useRef<HTMLDivElement>(null);
  // The text box of the reply. A new reply puts the focus there (UI review,
  // 2026-11-06).
  const replyBoxRef = useRef<HTMLTextAreaElement>(null);
  // The thread scroller. The composer reveal scrolls this box and no other.
  const threadRef = useRef<HTMLDivElement>(null);
  // The size of the reply body: auto-grow, a dragged height, or the whole
  // pane (owner request, 2026-10-14, `ComposerSize.tsx`).
  const composerSize = useComposerSize(composerRef, replyMode !== null, isMobile);
  const replyDirty = useRef(false);
  // The AI drafting session for this reply: live backend steps + the revision
  // history of each refine round.
  const ai = useDraftSession({
    onBody: (next) => {
      replyDirty.current = true;
      setReplyBody(next);
    },
    onError: setSendErr,
  });
  const [draftStatus, setDraftStatus] = useState<DraftStatus>("idle");
  // The pending autosave of the reply. A close, a switch to another mail and
  // an unmount run it at once (EM-G3c-2 item 11). Each reply is a session, so
  // a save that ends after the reply changed leaves the new reply alone.
  const [autosave] = useState(() => createAutosave());
  const replySessionRef = useRef(0);
  // The draft that the last autosave saved. A save of a reply that ended
  // reads its draft here, never in `draftIdRef` (EM-G3c-2 review round 1).
  const lastSaveRef = useRef<SavedDraft | null>(null);
  // `hasAttachments` of the row that the last save returned (EM-G3c-2 item 12).
  const replyHasFileRef = useRef(false);
  // The files that a save before a send put on a draft (task 4965).
  const draftFilesRef = useRef<DraftFiles | null>(null);
  // The bytes of the picks that are being read (EM-G3c-3 item 5).
  const readingRef = useRef(0);
  const [loadingFullBody, setLoadingFullBody] = useState(false);
  const [fullBodyText, setFullBodyText] = useState<string | null>(null);
  // Full message detail (body + attachments) fetched lazily on selection. The
  // list row often carries an empty body (Outlook syncs headers only), so we
  // always fetch the authoritative copy from the gateway when an email opens.
  const [detail, setDetail] = useState<Email | null>(null);
  // The message whose detail is loading. An id, not a flag: a flag that the
  // last mail set stayed true when a mail with a body opened before that
  // fetch ended, and that mail showed "Loading message…" for good.
  // Each fetch has its own number too, so after A, B, A the end of the first
  // fetch of A cannot clear the second one (review fix round 1).
  const [loadingDetailFor, setLoadingDetailFor] = useState<{ id: string; seq: number } | null>(null);
  const detailSeqRef = useRef(0);
  // The full conversation (all messages sharing this thread_id), if any.
  const [thread, setThread] = useState<Email[] | null>(null);
  // The draft that the reply continues, and `hasAttachments` before the first
  // save of files by this reply, for `DraftFilesNote` (task 7413). The row of
  // the thread is newer than the copy at open.
  const [continued, setContinued] = useState<Email | null>(null);
  const [hadFile, setHadFile] = useState<boolean | null>(null);
  const continuedRow = continued && thread?.find((m) => m.id === continued.id);
  const storedRow = continued && {
    id: continued.id,
    hasAttachments: continued.hasAttachments || Boolean(continuedRow?.hasAttachments),
    attachments: continuedRow?.attachments?.length ? continuedRow.attachments : continued.attachments,
  };
  // Just-sent replies shown optimistically until the provider sync mirrors the
  // real copy (kept in a ref so the periodic refetch can re-merge them).
  const optimisticSentRef = useRef<Email[]>([]);

  // Merge any still-unsynced optimistic sent replies into a freshly-fetched
  // thread, dropping the ones the real synced message now covers.
  const mergeThread = (fetched: Email[]): Email[] => {
    const pend = optimisticSentRef.current.filter((o) => {
      const key = bodyMatchKey(o.bodyText);
      if (!key) return false;
      const covered = fetched.some(
        (f) =>
          (f.folder || "").toLowerCase() === "sent" &&
          bodyMatchKey(f.bodyText).includes(key)
      );
      return !covered;
    });
    optimisticSentRef.current = pend;
    return pend.length ? [...fetched, ...pend] : fetched;
  };

  // Undo and a failed send: the reply did not go, so its card goes away.
  const dropOptimisticSent = (card: Email | undefined) => {
    if (!card) return;
    optimisticSentRef.current = optimisticSentRef.current.filter((o) => o.id !== card.id);
    setThread((cur) => cur?.filter((m) => m.id !== card.id) ?? cur);
  };

  // After a reply is sent: show it instantly, then pull the real copy (sync +
  // a few staged thread/list refetches so the conversation and the Reply Zero
  // chip update within a couple of seconds, not on the next 20s tick).
  const refreshThreadAfterSend = (sent?: Email) => {
    if (sent) {
      optimisticSentRef.current = [...optimisticSentRef.current, sent];
      // No merge here: an older card in `cur` is no synced copy, so a merge
      // would take the card of a reply that still waits.
      setThread((cur) => [...(cur ?? []), sent]);
    }
    const acct = mailboxId ?? undefined;
    // A reply from another mailbox lands there, so that mailbox syncs too.
    // No member asked for these syncs, so a sync that runs already is no
    // error. The gateway runs the mailbox again (owner report, 2026-10-14).
    if (fromId && fromId !== acct) void triggerSync(fromId, { quiet: true });
    const threadId = email?.threadId;
    if (acct) void triggerSync(acct, { quiet: true });
    if (!threadId) return;
    [1500, 4000, 8000].forEach((d) =>
      setTimeout(() => {
        listThread(acct, threadId)
          .then((t) => setThread(mergeThread(t)))
          .catch(() => {});
      }, d)
    );
    setTimeout(() => void softRefresh(), 5000);
  };

  // Create an archive rule for the sender of `target` (the open message by
  // default), then archive that message.
  const blockSender = async (target: Email | null = email) => {
    if (!target) return;
    const sender = target.from.email;
    // The mailbox of that message. A thread lives in one mailbox (§11.6).
    const accountId = target.accountId || mailboxId;
    if (!sender || !accountId) return;
    try {
      await createRule({
        account_id: accountId,
        name: `Block ${sender}`.slice(0, 60),
        instructions: "",
        from_pattern: sender,
        enabled: true,
        automated: true,
        run_on_threads: false,
        conditional_operator: "OR",
        actions: [{ type: "ARCHIVE" }],
      });
    } catch {
      /* best-effort — still archive below */
    }
    actOn(target, { folder: "archive" });
  };

  // Download `target` (the open message by default) as a .eml file.
  const downloadEml = (target: Email | null = email) => {
    if (!target) return;
    const body =
      target.id === detail?.id
        ? detail.bodyText || target.bodyText || fullBodyText || ""
        : target.bodyText || "";
    const eml =
      `From: ${target.from.name} <${target.from.email}>\n` +
      `To: ${target.to.map((t) => t.email).join(", ")}\n` +
      `Subject: ${target.subject}\n` +
      `Date: ${target.receivedAt ?? NO_DATE}\n\n` +
      body;
    const url = URL.createObjectURL(
      new Blob([eml], { type: "message/rfc822" })
    );
    const a = document.createElement("a");
    a.href = url;
    a.download = `${(target.subject || "email")
      .replace(/[^a-z0-9]+/gi, "_")
      .slice(0, 40)}.eml`;
    a.click();
    URL.revokeObjectURL(url);
  };

  /** The store's `updateEmail` for one message, and the same change in the
   *  open thread, so the card shows it before the next refetch. */
  const actOn = (
    target: Email,
    updates: Partial<Pick<Email, "isRead" | "isStarred" | "isFlagged" | "folder">>,
  ) => {
    void updateEmail(target.id, updates);
    setThread((cur) => cur && cur.map((m) => (m.id === target.id ? { ...m, ...updates } : m)));
  };

  /** A label change of one message, on the open thread too. The store keeps
   *  a patch only while its write is in flight (fix round 3, P3). */
  const labelOn = (target: Email, name: string, add: boolean) => {
    setThread((cur) =>
      cur &&
      cur.map((m) => {
        if (m.id !== target.id) return m;
        const cats = m.categories ?? [];
        return { ...m, categories: add ? (cats.includes(name) ? cats : [...cats, name]) : cats.filter((c) => c !== name) };
      }),
    );
  };

  /** The store's `deleteEmail` for one message. A thread hides it at once. */
  const deleteOne = (target: Email) => {
    void deleteEmail(target.id);
    setThread((cur) => cur && cur.map((m) => (m.id === target.id ? { ...m, folder: "trash" } : m)));
  };

  // Background refresh of the OPEN conversation (~20s) so an assistant-created
  // draft, or a reply that just synced from upstream, appears without reopening
  // the thread. Re-fetching keeps existing cards (keyed by message id — incl. a
  // draft you're editing) and only adds new ones. Pauses when the tab is hidden.
  useEffect(() => {
    if (!email?.threadId) return;
    const threadId = email.threadId;
    const tick = () => {
      if (document.visibilityState !== "visible") return;
      listThread(mailboxId ?? undefined, threadId)
        .then((t) => setThread(mergeThread(t)))
        .catch(() => {});
    };
    const id = setInterval(tick, 20000);
    return () => clearInterval(id);
  }, [email?.threadId, mailboxId]);

  // Mark done and its move back change the labels of the whole conversation
  // (task 3995), so the open one reads again.
  const markStamp = useEmailStore((s) => s.markStamp);
  useEffect(() => {
    if (!markStamp || !email?.threadId) return;
    listThread(mailboxId ?? undefined, email.threadId)
      .then((t) => setThread(mergeThread(t)))
      .catch(() => {});
    // Only a new mark reads here. A switch of mail has its own read below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [markStamp]);

  // Task #124: the assistant wrote to the mailbox, so the open conversation
  // reads now (a draft it made shows at once), not at the next tick.
  useLiveRefresh(() => {
    if (!email?.threadId) return;
    listThread(mailboxId ?? undefined, email.threadId)
      .then((t) => setThread(mergeThread(t)))
      .catch(() => {});
  }, "email");

  // Fetch full content whenever the selected email changes.
  useEffect(() => {
    // A switch to another mail runs the pending save of the reply at once,
    // while `draftIdRef` still names its draft (EM-G3c-2 item 11). The
    // cleanup of the autosave effect ran first and held it.
    autosave.flush();
    replySessionRef.current += 1;
    replyHasFileRef.current = false;
    // The pane stays mounted across a switch, so the AI round of the mail
    // before ends here, and so does a delete or an archive of the open mail.
    // Else its draft lands in the next reply (EM-T17).
    ai.reset();
    if (!email) {
      setDetail(null);
      setThread(null);
      return;
    }
    let cancelled = false;
    setDetail(null);
    setThread(null);
    optimisticSentRef.current = []; // new conversation — drop pending sent cards
    setFullBodyText(null);
    setReplyMode(null);
    setReplyTargetId(null);
    setReplyQuote("");
    setAiOpen(false);
    setAiInstruction("");
    draftIdRef.current = null;
    setComposerDrafts(NO_COMPOSER_DRAFTS);
    replyDirty.current = false;
    setDraftStatus("idle");
    setFrozen(false);
    // Pull the whole conversation so we can show a Gmail-style thread view.
    if (email.threadId) {
      listThread(mailboxId ?? undefined, email.threadId)
        .then((t) => { if (!cancelled) setThread(mergeThread(t)); })
        .catch(() => { if (!cancelled) setThread(null); });
    }
    const needsBody = !email.bodyHtml && !email.bodyText;
    const needsAttachments = email.hasAttachments && (!email.attachments || email.attachments.length === 0);
    if (!needsBody && !needsAttachments) {
      setDetail(email);
      return;
    }
    detailSeqRef.current += 1;
    const loading = { id: email.id, seq: detailSeqRef.current };
    setLoadingDetailFor(loading);
    getEmail(email.id)
      .then((full) => {
        if (!cancelled) {
          setDetail(full);
          hydrateEmail(full);
        }
      })
      .catch(() => {
        // Fall back to the list row. The fetch threw, so its files did not load.
        if (!cancelled) setDetail(withFailedFiles(email));
      })
      .finally(() => {
        // Each fetch clears its own id, also after a switch to another mail.
        setLoadingDetailFor((cur) => (cur?.seq === loading.seq ? null : cur));
      });
    return () => {
      cancelled = true;
    };
  }, [email?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  // ── Gmail-style auto-save ──
  // Debounce-persist the open reply/forward as a Drafts message once the user
  // edits it. Creates the draft on the first save (threaded for reply/reply-all)
  // and updates the same one thereafter, so closing the box never loses work.
  // NOTE: must stay ABOVE the `if (!email) return` early-return so the hook is
  // called on every render (moving it below crashes with a hooks-order error).
  useEffect(() => {
    // ignore the prefilled quote — wait for edits
    if (!replyMode || !fromId || !email || !replyDirty.current) {
      autosave.cancel();
      return;
    }
    // A send freezes its own draft: the inputs are read-only, and no save
    // starts until the send ends (review round 1, P3-a).
    if (pressRef.current?.session === replySessionRef.current) {
      changedRef.current = true;
      autosave.cancel();
      return;
    }
    const toArr = replyTo.split(",").map((s) => s.trim()).filter(Boolean);
    if (!replyBody.trim() && toArr.length === 0) {
      autosave.cancel();
      return;
    }
    // Each save carries the Cc and the Bcc of the reply. The gateway writes
    // the lists that it gets, so a save without them cleared both on Outlook,
    // and the send read the cleared row (EM-G3c-2 review round 2).
    const ccArr = replyCc.split(",").map((s) => s.trim()).filter(Boolean);
    const bccArr = replyBcc.split(",").map((s) => s.trim()).filter(Boolean);
    const isForward = replyMode === "forward";
    const target = replyTargetRef.current ?? email;
    const subj0 = target.subject || "";
    const subject = isForward
      ? (subj0.startsWith("Fwd:") ? subj0 : `Fwd: ${subj0}`)
      : (subj0.startsWith("Re:") ? subj0 : `Re: ${subj0}`);
    // Persist the full outgoing message — new text plus the quoted trailing chain.
    const body = replyQuote
      ? `${replyBody.replace(/\s+$/, "")}\n\n${replyQuote}`
      : replyBody;
    const savingFrom = fromId;
    const session = replySessionRef.current;
    // The drafts that this reply left in another mailbox (EM-G3c-2 review
    // round 1). A save that ends after the reply ended still deletes them.
    const stale = staleDraftsRef.current;
    autosave.schedule(async () => {
      // The save runs after the save before it settled, so it reads the
      // draft id now. A first save that made the draft gave it the id.
      const draftId = draftToUpdate(
        { session, from: savingFrom },
        { session: replySessionRef.current, draftId: draftIdRef.current },
        lastSaveRef.current,
      );
      try {
        if (replySessionRef.current === session) setDraftStatus("saving");
        const saved = await saveDraft({
          accountId: savingFrom,
          draftId: draftId ?? undefined,
          // Reply/Reply-All thread onto the target message; Forward is
          // standalone, and so is a reply from another mailbox (EM-T8c).
          replyToMessageId: isForward || !sameConversation ? undefined : target.id,
          to: toArr,
          cc: ccArr,
          bcc: bccArr,
          subject,
          body,
          // The gateway cannot tell a forward from new mail (WS-17 SG-5c).
          kind: isForward && sameConversation ? "forward" : undefined,
        });
        // The reply or the mail changed while this save ran. The save holds
        // the message, so the drafts that its reply left can go, unless the
        // save wrote one of them. It sets nothing of the new reply.
        if (replySessionRef.current !== session) {
          // A change of From left the draft that this reply saved last in the
          // old mailbox, and no list holds it (EM-G3c-3 item 4).
          const superseded = supersededDraft({ session, from: savingFrom }, lastSaveRef.current, saved.id);
          if (superseded && !stale.includes(superseded)) void deleteEmail(superseded);
          lastSaveRef.current = recordSave(lastSaveRef.current, { session, from: savingFrom, id: saved.id });
          if (!stale.includes(saved.id)) dropDrafts(stale);
          return;
        }
        if (liveFromRef.current !== savingFrom) {
          // The From changed while this save ran: its draft belongs to the
          // old mailbox (EM-T8c review).
          staleDraftsRef.current.push(saved.id);
          setComposerDrafts((d) => ownDraft(d, saved.id));
          setDraftStatus("idle");
          return;
        }
        draftIdRef.current = saved.id;
        replyHasFileRef.current = saved.hasAttachments;
        lastSaveRef.current = recordSave(lastSaveRef.current, { session, from: savingFrom, id: saved.id });
        // The same step records the draft for the thread, so no render shows
        // the draft before the hide (owner report, 2026-10-14).
        setComposerDrafts((d) => ownDraft(d, saved.id));
        // A provider draft cannot move between mailboxes (§11.6 case 7).
        dropStaleDrafts();
        setContinued((row) => (row?.id !== saved.id ? null : saved.hasAttachments ? { ...row, hasAttachments: true } : row));
        setDraftStatus("saved");
      } catch (err) {
        // The next edit tries again (EM-G3c-2 item 13).
        if (replySessionRef.current === session) setDraftStatus(failedSaveStatus(err));
      }
    }, autosaveWait(
      accounts.find((a) => a.id === savingFrom)?.provider,
      replyHasFileRef.current,
    ), session);
    // Stop the timer and keep the save, so a close or a switch can flush it.
    return () => autosave.hold();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [replyBody, replyQuote, replyTo, replyCc, replyBcc, replyMode, fromId, email?.id, resave]);

  // An unmount runs the pending save at once (EM-G3c-2 item 11).
  useEffect(() => () => autosave.flush(), [autosave]);

  // Which mailbox last wrote to each recipient, for the From warning. Only
  // for a member with two or more mailboxes, after a short pause.
  useEffect(() => {
    if (!replyMode || accounts.length < 2) return;
    const list = [...replyTo.split(","), ...replyCc.split(",")]
      .map((s) => s.trim()).filter(Boolean);
    let alive = true;
    const handle = setTimeout(() => {
      void getSentFrom(list).then((map) => {
        if (alive) setUsualSender(map);
      });
    }, 600);
    return () => {
      alive = false;
      clearTimeout(handle);
    };
  }, [replyTo, replyCc, replyMode, accounts.length]);

  // Bridge for the desktop unified toolbar: it issues a transient store command
  // (reply/forward/block/download) that this viewer executes via the live
  // handlers captured in the ref below (kept in a ref so this effect — which
  // must sit above the early return — needn't reference them before they exist).
  const cmdRef = useRef<{
    reply: (m: "reply" | "reply-all" | "forward") => void;
    block: () => void;
    download: () => void;
  }>({ reply: () => {}, block: () => {}, download: () => {} });
  // Draft-from-dashboard: "reply-ai" opens the composer then auto-runs the AI
  // draft. The two steps can't be chained synchronously — startReply sets state
  // (recipients, mode) that runAiDraft reads, and that state isn't live until
  // the next render. So we open the composer here and bump a nonce; an effect
  // below fires the draft once the fresh state has committed. Routed through a
  // ref because runAiDraft is defined after this hook (which must sit above the
  // early return).
  const runAiDraftRef = useRef<() => void>(() => {});
  // Seeds the auto-draft's AI instruction: "" for a plain reply-ai draft, a
  // nudge prompt for "nudge" (a follow-up on a thread we're waiting on).
  // Read + cleared by runAiDraft — a ref, not state, so it's live the moment
  // the nonce effect fires without another render.
  const autoDraftInstructionRef = useRef("");
  const [autoDraftTick, setAutoDraftTick] = useState(0);
  useEffect(() => {
    if (!viewerCommand) return;
    const h = cmdRef.current;
    if (viewerCommand === "block") h.block();
    else if (viewerCommand === "download") h.download();
    else if (viewerCommand === "reply-ai") {
      autoDraftInstructionRef.current = "";
      h.reply("reply");
      setAutoDraftTick((t) => t + 1);
    } else if (viewerCommand === "nudge") {
      // A follow-up on a thread we're waiting on. Reply-all (not reply): the
      // last message is usually OURS, so a plain reply would address us — reply
      // -all keeps the original recipients (the people we're waiting on).
      autoDraftInstructionRef.current =
        "Write a brief, friendly follow-up. I haven't heard back on this yet " +
        "and want to gently nudge for a reply. Keep it short and polite.";
      h.reply("reply-all");
      setAutoDraftTick((t) => t + 1);
    } else h.reply(viewerCommand);
    setViewerCommand(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [viewerCommand]);
  useEffect(() => {
    if (autoDraftTick === 0) return; // never on mount, only on an actual trigger
    runAiDraftRef.current();
  }, [autoDraftTick]);

  // Task 5783: this hook sits above the `if (!email)` return below, so the
  // order of hooks never changes. `addReplyFiles` is a closure and runs later.
  // Task 5783: a drop or a paste goes through the same add path as the button.
  // The reply is read-only while it sends, its file controls too. The ref
  // also stops a handler of an older draw.
  const filesLocked = () => pressRef.current?.session === replySessionRef.current;
  const attachReplyRef = (r: ClipRef) => {
    if (filesLocked()) return;
    const a = refToArtifact(r);
    replyDirty.current = true;
    setReplyArtifacts((prev) => (prev.some((x) => x.path === a.path) ? prev : [...prev, a]));
  };
  const drop = useFileDrop({
    enabled: replyMode !== null && !frozen,
    guardWindow: replyMode !== null,
    reference: { read: () => readRef(), onRef: attachReplyRef },
    onFiles: (f) => void addReplyFiles(f),
  });

  // Keep state in sync when email changes
  if (email && starred !== email.isStarred) setStarred(email.isStarred);
  if (email && read !== email.isRead) setRead(email.isRead);
  if (email && flagged !== email.isFlagged) setFlagged(email.isFlagged);

  if (!email) {
    return (
      <div className="flex flex-col h-full items-center justify-center text-muted-foreground gap-3">
        <div className="w-12 h-12 rounded-full bg-secondary flex items-center justify-center">
          <svg
            width="20"
            height="20"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.5"
          >
            <rect x="2" y="4" width="20" height="16" rx="2" />
            <path d="m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7" />
          </svg>
        </div>
        <p className="text-sm">Select an email to read</p>
      </div>
    );
  }

  // Render the fullest copy we have (the lazily-fetched detail, or the list row).
  // `detail` resets only after the first render of a new mail, so it can still
  // hold the last mail. Read it only when it is this mail (EM-T10 item 5, C2).
  const view: Email = detail?.id === email.id ? detail : email;
  // The chips of the open mail. With Mark done on, they come from the list row,
  // which the store changes at once. `detail` is the copy of the open (§6.6).
  const headerLabels = canMarkDone ? email.categories : view.categories;
  // "Loading message…" shows only while THIS mail has no body to draw. A mail
  // that has its body and waits for its file list draws the body at once.
  const loadingDetail = loadingDetailFor?.id === email.id && !view.bodyHtml && !view.bodyText;

  // The message the composer replies to. Defaults to the open message; a
  // conversation card can target any message in the thread (Outlook parity).
  const replyTarget: Email =
    (replyTargetId ? thread?.find((m) => m.id === replyTargetId) : undefined) ??
    view;
  // The thread as drawn: the drafts that the inline reply holds are not in
  // it, nor the draft of the full composer after a pop-out (review round 1).
  const shownThread = thread
    ? threadWithoutComposerDrafts(
        thread, composerDrafts,
        {
          replyOpen: replyMode !== null, composeOpen, composeDraftId,
          sendingDraftIds: hiddenDraftIds,
        },
        isDraftEmail,
      )
    : null;
  replyTargetRef.current = replyTarget;
  // The files of the email can arrive after the forward opened (the detail
  // loads lazily). The chips take them once, while the forward has none. Only
  // a non-empty list is set, so a file with no id cannot loop the render.
  const lateForwardFiles =
    replyMode === "forward" && forwardFiles.length === 0 ? forwardFilesOf(replyTarget.attachments) : [];
  if (lateForwardFiles.length > 0) setForwardFiles(lateForwardFiles);

  // "Not saved" or "Too large to save" after a failed save (EM-G3c-2 item 13).
  const saveFailure = saveFailureText(draftStatus);

  // The full composer sends a new mail with none of the files of the email.
  // So Pop out is off while the forward keeps a file (review round 1).
  const popOutLosesFiles = replyMode === "forward" && forwardFiles.some((f) => f.checked);

  const replyLabel =
    replyMode === "forward"
      ? "Forward"
      : replyMode === "reply-all"
        ? "Reply All"
        : "Reply";

  // The address of the mailbox that sends (the mailbox of the mail), for the
  // optimistic sent row. Reply-all leaves out EVERY address of the member, not
  // only this one (D-EM-27, MB-7).
  const mailboxAccount = accounts.find((a) => a.id === mailboxId);
  const sendingAddress = mailboxAccount?.emailAddress?.toLowerCase();
  const own = ownAddresses(accounts);

  /** Open the inline composer with recipients + a quoted body prefilled.
   *  `target` is the message being replied to (defaults to the open message);
   *  a conversation card passes the specific message the user chose. */
  const startReply = (
    mode: "reply" | "reply-all" | "forward",
    target?: Email
  ) => {
    const src = target ?? view;
    // A new reply closes the one before, so its pending save runs at once
    // (EM-G3c-2 item 11).
    autosave.flush();
    replySessionRef.current += 1;
    setReplyTargetId(src.id);
    setFromPick(null);
    staleDraftsRef.current = [];
    setSendErr(null);
    // New reply session: forget any previous draft so we don't update it.
    // A closed reply keeps its draft, and the thread shows it again.
    // A reply continues the draft that the conversation holds, from the chat
    // or an earlier reply, so no second draft starts (owner, 2026-10-22).
    // A draft with no text here (an HTML-only copy) is not opened, so an
    // edit cannot write over text that this pane does not show.
    // Reply continues a reply draft, never a forward draft (review P2).
    // Reply continues no draft that a send holds (task 7503).
    const isReplyDraft = (m: Email) => isDraftEmail(m) && !isForwardSubject(m.subject)
      && !useSendingDrafts.getState().held.some((d) => d.id === m.id);
    const found =
      mode === "forward" ? null : draftToContinue(thread, composerDrafts.gone, isReplyDraft);
    const held = found && (found.bodyText || "").trim() ? found : null;
    draftIdRef.current = held?.id ?? null;
    setComposerDrafts((d) => (held ? ownDraft(newReplyDrafts(d), held.id) : newReplyDrafts(d)));
    replyHasFileRef.current = held?.hasAttachments ?? false;
    if (held) noteContinued(held.id);
    setContinued(held);
    setHadFile(null);
    replyDirty.current = false;
    setDraftStatus("idle");
    setFrozen(false);
    // A continued draft keeps its Bcc, or the first save would clear it.
    setReplyBcc(held ? (held.bcc ?? []).map((a) => a.email).filter(Boolean).join(", ") : "");
    setReplyAttachments([]);
    setReplyArtifacts([]);
    setForwardFiles(mode === "forward" ? forwardFilesOf(src.attachments) : []);
    setOfferNoFiles(false);
    setForwardUnsure(false);
    setAiOpen(false);
    setAiInstruction("");
    // A new reply ends the AI round of the reply before (EM-T17).
    ai.reset();
    // HTML-only mail (e.g. Outlook) has no bodyText — fall back to the snippet.
    const quoteSrc = src.bodyText || src.snippet || "";
    // The editable box starts with just the SIGNATURE (Gmail-style — it's part
    // of the draft body now, visible upstream too, not a separate card); the
    // caret stays at the top so typing lands above it. The quoted trailing
    // chain is kept separate in `replyQuote`, shown collapsed below the box and
    // reattached on send — so it can never be edited or AI-rewritten by mistake.
    setReplyBody("");
    // The form of its kind (WS-17 SG-5c), and only while the box is still
    // untouched: never clobber typing (`seedReply`).
    void signature.open(mailboxId ?? "", mode === "forward" ? "forward" : "reply");
    // Reveal Cc/Bcc for Reply All / Forward; hide them for a sender-only Reply.
    setShowReplyCc(mode !== "reply");
    if (mode === "forward") {
      setReplyTo("");
      setReplyCc("");
      setReplyQuote(
        `---------- Forwarded message ----------\n` +
        `From: ${src.from.name} <${src.from.email}>\n` +
        `Date: ${src.receivedAt ?? NO_DATE}\nSubject: ${src.subject}\n\n${quoteSrc}`
      );
    } else {
      const { to, cc } = replyRecipients(src, mode, own, sendingAddress);
      const quote =
        `On ${src.receivedAt ?? NO_DATE}, ${src.from.name} wrote:\n> ` +
        quoteSrc.replace(/\n/g, "\n> ");
      if (held) {
        // The draft keeps its own text and recipients.
        const kept = continuedBody(held.bodyText || "", quote);
        const heldCc = (held.cc ?? []).map((a) => a.email).filter(Boolean);
        setReplyBody(kept.text);
        setReplyQuote(kept.quote);
        setReplyTo(held.to.length ? held.to.map((a) => a.email).join(", ") : to.join(", "));
        setReplyCc(held.to.length ? heldCc.join(", ") : cc.join(", "));
        if (heldCc.length || (held.bcc ?? []).length) setShowReplyCc(true);
      } else {
        setReplyTo(to.join(", "));
        setReplyCc(cc.join(", "));
        setReplyQuote(quote);
      }
    }
    setReplyMode(mode);
    // Bring the composer into view (it renders below a possibly-long thread).
    // Scroll the thread only. `scrollIntoView` also scrolls each box above it,
    // and that moved the app shell (owner report, 2026-10-10).
    // The focus goes to the text box. A press below another message keeps the
    // composer mounted, so `autoFocus` does not run again, and the pressed
    // button is gone: the focus fell to the page (UI review, 2026-11-06).
    // A focus already in the composer stays: the member may be in To.
    setTimeout(() => {
      revealWithin(threadRef.current, composerRef.current, "smooth");
      if (!composerRef.current?.contains(document.activeElement)) {
        replyBoxRef.current?.focus({ preventScroll: true });
      }
    }, 60);
  };

  /** Switch reply mode without resetting the body/draft — only rebuilds recipients. */
  const switchReplyMode = (mode: "reply" | "reply-all") => {
    const src = replyTargetRef.current ?? view;
    const { to, cc } = replyRecipients(src, mode, own, sendingAddress);
    setReplyTo(to.join(", "));
    setReplyCc(cc.join(", "));
    // Reply All reveals Cc/Bcc; narrowing to Reply hides them (and drops Bcc).
    setShowReplyCc(mode === "reply-all");
    if (mode === "reply") setReplyBcc("");
    setReplyMode(mode);
    replyDirty.current = true;
  };

  const replySubject = () => {
    const subj = replyTarget.subject || "";
    return replyMode === "forward"
      ? subj.startsWith("Fwd:")
        ? subj
        : `Fwd: ${subj}`
      : subj.startsWith("Re:")
        ? subj
        : `Re: ${subj}`;
  };

  const resetReplySession = () => {
    // A discard and a send end the reply. Each drained the chain before, and
    // the cancel drops a save that an edit scheduled since then.
    autosave.cancel();
    replySessionRef.current += 1;
    replyHasFileRef.current = false;
    draftIdRef.current = null;
    // The send or the discard ends each draft of the reply. The thread keeps
    // them hidden until the refetch no longer holds them.
    setComposerDrafts((d) => retireDrafts(d));
    replyDirty.current = false;
    setDraftStatus("idle");
    setFrozen(false);
    setReplyMode(null);
    setReplyBody("");
    setReplyQuote("");
    setReplyTo("");
    setReplyCc("");
    setReplyBcc("");
    setShowReplyCc(false);
    setReplyAttachments([]);
    setReplyArtifacts([]);
    setForwardFiles([]);
    setOfferNoFiles(false);
    setForwardUnsure(false);
    setAiOpen(false);
    setAiInstruction("");
    ai.reset(); // a new reply starts a fresh drafting session
  };

  /** Discard the reply and its auto-saved draft. The X keeps the draft
   *  instead. The reply closes at once. The chain drains first, so no save
   *  that waited writes the draft again, and a first save that runs gives its
   *  id to the delete (EM-G3c-2 review round 2). The delete takes each draft
   *  of the reply, in each mailbox (EM-G3c-3 item 3). */
  const discardReply = async () => {
    const session = replySessionRef.current;
    const stale = staleDraftsRef.current;
    if (pressRef.current?.session === session) pressRef.current.discarded = true;
    const drained = autosave.drain(session);
    setSendErr(null);
    resetReplySession();
    await drained;
    // The reset ended the session, so this reads the last save of the reply,
    // in the mailbox that it saved to, not the From of now.
    const ids = draftsToDiscard(
      session,
      { session: replySessionRef.current, draftId: draftIdRef.current },
      lastSaveRef.current,
      stale.splice(0),
    );
    // A save that ran during the drain can name a draft that no record holds.
    setComposerDrafts((d) => retireDrafts(d, ids));
    for (const id of ids) void deleteEmail(id);
  };

  /** The full outgoing body: the user's new text plus the quoted trailing chain. */
  const composedReply = (newBody: string) =>
    replyQuote ? `${newBody.replace(/\s+$/, "")}\n\n${replyQuote}` : newBody;

  /** Draft or refine the reply with AI — operates on the NEW text only (the
   *  quoted trailing chain is never sent). Backend steps stream into the
   *  panel, draft text lands live, and the panel stays open so the next
   *  instruction refines this draft instead of starting over. */
  const runAiDraft = async () => {
    if (!fromId || ai.busy) return;
    setSendErr(null);
    const target = replyTargetRef.current ?? email;
    const toArr = replyTo.split(",").map((s) => s.trim()).filter(Boolean);
    // A forward goes to the people in To and Cc, so the draft is a note to
    // them and not an answer to the sender (task 1817). A reply sends no Cc.
    const ccArr = draftCc(replyMode, replyCc);
    // A dashboard nudge seeds a follow-up instruction (consumed once); a
    // manual AI draft uses whatever the user typed in the AI box.
    const seeded = autoDraftInstructionRef.current;
    autoDraftInstructionRef.current = "";
    const instruction = seeded || aiInstruction.trim();
    const draft = await ai.run(
      {
        accountId: fromId,
        body: replyBody, // NEW text only — the quote is excluded by design
        instruction,
        mode: replyMode === "forward" ? "forward" : "reply",
        // The signature of the result (WS-17 SG-5c).
        kind: kindFrom(replyMode === "forward" ? "forward" : "reply", mailboxId ?? "", fromId),
        // The drafter reads the thread only inside the mailbox of the mail.
        messageId: sameConversation ? target.id : undefined,
        to: toArr,
        cc: ccArr,
        subject: replyTarget.subject,
      },
      { instruction },
    );
    // The panel stays open on success: the next instruction refines this draft.
    if (draft) setAiInstruction("");
  };

  /** True when a forward cannot go yet, with its words set. The route sends
   *  from the mailbox that holds the email and refuses any other one. Outlook
   *  forwards every file or none (follow-up 4 of #766). */
  const forwardBlocked = (files: readonly ForwardFile[]): boolean => {
    if (!mailboxId || fromId !== mailboxId) {
      const box = accounts.find((a) => a.id === mailboxId);
      setSendErr(
        `A forward goes out from the mailbox that holds the email. Pick ${box ? mailboxLabel(box) : "that mailbox"} in From.`,
      );
      return true;
    }
    if (outlookSubset(mailboxAccount?.provider, files)) {
      // The notice above the error says why, and holds the two choices. A
      // second "Forward without files" here would be a second button for
      // one choice (the screenshots of follow-up 5 of #766).
      setSendErr(OUTLOOK_SUBSET_UNSENT);
      return true;
    }
    return false;
  };

  /** After a sent forward: the forward is a new mail in Sent, so the copy
   *  that the autosave kept in Drafts goes, as a discard takes it. */
  const finishForward = async (session: number, stale: string[]) => {
    // A save that an edit scheduled after the first drain goes, and a save
    // that runs settles first, so its draft id is known. Then the reset ends
    // the session, as in `discardReply` (review round 1, P3-a). A reply that
    // the member opened during the send stays open, with its drafts.
    const drained = autosave.drain(session);
    const live = replySessionRef.current === session;
    if (live) resetReplySession();
    await drained;
    const ids = draftsToDiscard(
      session,
      { session: replySessionRef.current, draftId: draftIdRef.current },
      lastSaveRef.current,
      stale.splice(0),
    );
    setComposerDrafts((d) => markGone(d, ids));
    for (const id of ids) void deleteEmail(id);
    refreshThreadAfterSend();
  };

  /** Send the reply/forward. If it was auto-saved as a draft we send that draft
   *  natively (Drafts → Sent, no duplicate); otherwise we send a fresh message.
   *  A forward sends POST /email/forward, with the files the member kept
   *  (follow-up 4 of #766). The route builds the subject, the forwarded
   *  header and the original, so the pane sends the note only. */
  const handleInlineSend = async () => {
    // A send runs already: the click or the Ctrl+Enter does nothing (f10).
    if (sendingRef.current) return;
    if (!email) return;
    // No answer came for the last forward, so it can be in Sent already. The
    // member says "I checked Sent" first, and Ctrl+Enter waits for it too
    // (verifier F3).
    if (replyMode === "forward" && forwardUnsure) return;
    // An old send error must not hide a later "Not saved" (review round 1).
    setSendErr(null);
    if (!fromId) {
      setSendErr("This mail has no mailbox to send from");
      return;
    }
    const fromAccount = accounts.find((a) => a.id === fromId);
    if (sendBlocked(fromAccount, authErrors)) {
      setSendErr(`Reconnect ${fromAccount ? mailboxLabel(fromAccount) : "this mailbox"} to send from it.`);
      return;
    }
    const toArr = replyTo.split(",").map((s) => s.trim()).filter(Boolean);
    if (toArr.length === 0) {
      setSendErr("Add at least one recipient");
      return;
    }
    const ccArr = replyCc.split(",").map((s) => s.trim()).filter(Boolean);
    const bccArr = replyBcc.split(",").map((s) => s.trim()).filter(Boolean);
    const isForward = replyMode === "forward";
    const target = replyTargetRef.current ?? email;
    // The ref, not the state: "Forward without files" sends in the same
    // click that takes the files out.
    const files = forwardFilesRef.current;
    if (isForward && forwardBlocked(files)) return;
    const session = replySessionRef.current;
    const stale = staleDraftsRef.current;
    const press: SendPress = {
      session, from: fromId, draftId: draftIdRef.current, stale,
      picked: pickedFromRef.current?.session === session ? pickedFromRef.current.id : undefined,
    };
    const isLive = () => replySessionRef.current === session;
    const onScreen = () => isLive() && shownRef.current;
    // The draft that this send uses, and whether a save holds its text.
    let draftId = press.draftId;
    let stored = false;
    /** Keep the text of a send that did not go. The autosave saves a reply that
     *  shows. Else one save with the text goes out here. */
    const keepText = () => {
      if (onScreen()) {
        if (!stored || changedRef.current) setResave((n) => n + 1);
        return;
      }
      if (stored || press.discarded) return;
      void saveDraft({
        accountId: fromId,
        draftId: draftId ?? undefined,
        replyToMessageId: isForward || !sameConversation ? undefined : target.id,
        to: toArr,
        cc: ccArr,
        bcc: bccArr,
        subject: replySubject(),
        body: composedReply(replyBody),
        kind: isForward && sameConversation ? "forward" : undefined,
      }).catch(() => {});
    };
    // Task 4965: an IMAP draft holds no file, so a reply with files goes out
    // with `sendWithFiles`, which waits for the server.
    const direct = !isForward
      && sendsFilesDirect(fromAccount?.provider, replyAttachments.length + replyArtifacts.length);
    // The stop before a replace comes at the press, before each wait, so the
    // member is still here to read it (task 7413).
    const pressedAt = Date.now();
    const leaving = isForward || direct ? null : draftToReplace(
      draftFilesRef.current, fromId, { id: press.draftId, session }, replyAttachments, replyArtifacts);
    clearSendFailure();
    if (replaceNeedsWord([leaving, ...stale], { at: pressedAt, shown: true })) {
      setSendErr(DRAFT_MAY_HOLD_FILES);
      return;
    }
    // The send starts here, after the early returns and before the drain, so
    // the Send button shows it while the drain waits (EM-T10 item 7).
    sendingRef.current = true;
    pressRef.current = press;
    changedRef.current = false;
    holdDrafts(press, [draftId, ...stale]);
    setFrozen(true);
    setSending(true);
    setOfferNoFiles(false);
    setForwardUnsure(false);
    // The draft that this send sent, so it hides once the send ends.
    let sentDraftId: string | null = null;
    // The card of this reply in the thread. An Undo in the wait takes it out.
    let sentCard: Email | undefined;
    try {
      // The send carries the last edit, so each queued autosave goes. A save
      // that runs settles first: a first save gives its draft id, and no older
      // text without Cc lands after this save (EM-G3c-2 review round 2). A
      // save of a reply that the member closed still runs (EM-G3c-3 item 1).
      // A direct send saves no draft of its own, so the pending save runs
      // first: after a failure, the draft holds the last text and Bcc.
      if (direct) await settleSaves(autosave);
      stored = direct;
      await autosave.drain(session);
      const held = draftToSend(
        press,
        { session: replySessionRef.current, draftId: draftIdRef.current },
        lastSaveRef.current,
      );
      draftId = held.draftId;
      holdDrafts(press, [draftId, ...stale]);
      if (held.changed) {
        keepText();
        if (isLive()) setSendErr(NOTHING_SENT);
        showSendFailure(NOTHING_SENT, onScreen());
        return;
      }
      // Native draft-send now carries Cc/Bcc AND attachments (all stored on the
      // provider draft), so whenever there's a draft OR attachments we save the
      // draft with everything and send it natively (Drafts → Sent, no duplicate,
      // reply stays threaded). A plain reply with no draft/attachments still
      // sends fresh.
      const hasAtt = replyAttachments.length > 0 || replyArtifacts.length > 0;
      // Task 4965: each file goes on the draft once. A draft that holds a
      // removed file gives way to a new draft, and it goes after the send.
      // The record of an earlier composer joins this one (task 7413).
      draftFilesRef.current = withUnsure(
        draftFilesRef.current, fromId, { id: draftId, session });
      const { freshAtt, freshArt, removed } = filesForSave(
        draftFilesRef.current, { id: draftId, session },
        replyAttachments, replyArtifacts);
      if (!isForward && !direct && removed === "refuse") throw new Error(DRAFT_HOLDS_REMOVED_FILE);
      const replaced = !isForward && !direct && removed === "replace" ? draftId : null;
      // The wait can have changed the drafts, and the member can have left.
      const shown = onScreen();
      if (replaceNeedsWord([replaced, ...stale], { at: pressedAt, shown })) {
        const words = shown ? DRAFT_MAY_HOLD_FILES : SEND_STOPPED_UNSEEN;
        keepText();
        if (isLive()) setSendErr(words);
        showSendFailure(words, shown);
        return;
      }
      if (!isForward && !direct && removed === "replace" && draftId) {
        stale.push(draftId);
        draftId = null;
        if (isLive()) {
          draftIdRef.current = null;
          replyHasFileRef.current = false;
          setContinued(null);
        }
      }
      // A change of From with an old draft takes the draft path too: it awaits
      // the real send, so the old draft goes only after the send (§11.6
      // case 8). The direct path returns before the send runs.
      if (isForward) {
        await forwardEmail(forwardRequest({
          messageId: target.id,
          accountId: fromId,
          to: toArr,
          cc: ccArr,
          bcc: bccArr,
          note: replyBody,
          files,
        }));
      } else if (direct) {
        await sendWithFiles(
          {
            accountId: fromId,
            to: toArr,
            cc: ccArr.length ? ccArr : undefined,
            bcc: bccArr.length ? bccArr : undefined,
            subject: replySubject(),
            bodyText: composedReply(replyBody),
            replyToMessageId: sameConversation ? target.providerMessageId : undefined,
            attachments: replyAttachments.length ? replyAttachments : undefined,
            artifacts: replyArtifacts.length ? replyArtifacts : undefined,
          },
          {
            autosave,
            session,
            live: () => ({ session, draftId: isLive() ? draftIdRef.current : draftId }),
            last: () => lastSaveRef.current,
            stale,
          },
          (id) => {
            setComposerDrafts((d) => markGone(d, [id]));
            void deleteEmail(id);
          },
        );
      } else if (draftId || hasAtt || stale.length > 0) {
        // The flag and the line are of the reply of now.
        const holdsFile = draftHoldsFile(draftId, isLive() && replyHasFileRef.current, storedRow);
        if (isLive() && hasAtt) setHadFile((was) => was ?? holdsFile);
        // The record comes before the save (task 7413).
        const before = draftFilesRef.current;
        const tried = filesTried(
          before, { id: draftId, session }, replyAttachments, replyArtifacts,
          holdsFile, fromId, continuesDraft(draftId, storedRow));
        draftFilesRef.current = tried;
        const saved = await saveDraft({
          accountId: fromId,
          draftId: draftId ?? undefined,
          replyToMessageId: isForward || !sameConversation ? undefined : target.id,
          to: toArr,
          cc: ccArr,
          bcc: bccArr,
          subject: replySubject(),
          body: composedReply(replyBody),
          attachments: freshAtt.length ? freshAtt : undefined,
          artifacts: freshArt.length ? freshArt : undefined,
        }).catch((err: unknown) => {
          draftFilesRef.current = filesAfterFailure(
            draftFilesRef.current, tried, before, fromAccount?.provider, err, fromId);
          throw err;
        });
        draftFilesRef.current = filesSaved(
          draftFilesRef.current, { id: saved.id, session }, replyAttachments, replyArtifacts,
          holdsFile, fromId);
        stored = true;
        holdDrafts(press, [saved.id, ...stale]);
        // When the send fails, the next Send and the next autosave update this
        // draft, a new one too, and it holds the files now (EM-G3c-2 item 12).
        if (replySessionRef.current === session && liveFromRef.current !== fromId) {
          // The loaded From changed, so this draft is one of the old mailbox.
          if (!stale.includes(saved.id)) stale.push(saved.id);
        } else if (replySessionRef.current === session) {
          draftIdRef.current = saved.id;
          lastSaveRef.current = recordSave(lastSaveRef.current, { session, from: fromId, id: saved.id });
        }
        if (saved.id === draftIdRef.current) replyHasFileRef.current = saved.hasAttachments;
        // The reply holds this draft too, so the reset ends it. A reply that
        // the member opened since then does not take it (review round 1, P2).
        if (replySessionRef.current === session) setComposerDrafts((d) => ownDraft(d, saved.id));
        sentDraftId = saved.id;
        await sendDraft(fromId, saved.id);
        if (stale.includes(saved.id)) stale.splice(stale.indexOf(saved.id), 1);
        dropDrafts(stale, true);
      } else {
        sendEmail({
          accountId: fromId,
          to: toArr,
          cc: ccArr.length ? ccArr : undefined,
          bcc: bccArr.length ? bccArr : undefined,
          subject: replySubject(),
          bodyText: composedReply(replyBody),
          replyToMessageId: isForward || !sameConversation ? undefined : target.providerMessageId,
        }, () => dropOptimisticSent(sentCard));
      }
    } catch (e) {
      // The reply shows its own words. The page shows them once it is gone.
      keepText();
      showSendFailure(isForward ? forwardFailure(e).text : sendFailureText(e), onScreen());
      if (!isLive()) return;
      if (isForward) {
        // Each answer of the route has its own words (`lib/forward.ts`).
        const failure = forwardFailure(e);
        setSendErr(failure.text);
        setOfferNoFiles(failure.offerNoFiles && files.some((f) => f.checked));
        setForwardUnsure(failure.unsure);
        return;
      }
      // No file of this reply is on the draft, so the line follows the row.
      if (!recordOf(draftFilesRef.current, { id: draftIdRef.current, session: replySessionRef.current })) setHadFile(null);
      // A 413 shows "This mail is too large to send." (EM-G3c-2 item 14).
      setSendErr(sendFailureText(e));
      return;
    } finally {
      sendingRef.current = false;
      setSending(false);
      setFrozen(false);
      pressRef.current = null;
      holdDrafts(press, []);
    }
    if (isForward) {
      await finishForward(session, stale);
      return;
    }
    // Show the reply in the conversation at once, then pull the real synced copy.
    // A reply from another mailbox starts a conversation THERE, so it does not
    // join this thread.
    const sent = email.threadId && sameConversation
      ? buildOptimisticSent({
          accountId: fromId,
          threadId: email.threadId,
          fromEmail: sendingAddress || "",
          to: toArr,
          cc: ccArr,
          subject: replySubject(),
          bodyText: composedReply(replyBody),
          hasAttachments:
            replyAttachments.length > 0 || replyArtifacts.length > 0,
        })
      : undefined;
    sentCard = sent;
    // The member can open another reply while the send runs. That reply
    // stays open, and its drafts stay its own. Only the draft that went out
    // ends (review round 1, P2).
    const live = replySessionRef.current === session;
    setComposerDrafts((d) => draftsAfterSend(d, sentDraftId ? [sentDraftId] : [], live));
    if (live) resetReplySession();
    refreshThreadAfterSend(sent);
  };


  /** Read picked files into base64 and append them to the reply's attachments.
   *  A pick that makes the files pass the limit is refused whole (EM-G3c-2 item 10).
   *  The limit counts the picks that are being read too (EM-G3c-3 item 5). */
  const addReplyFiles = async (files: FileList | File[] | null) => {
    if (!files || files.length === 0 || filesLocked()) return;
    const picked = Array.from(files);
    const problem = pickProblem(replyAttachments, picked, readingRef.current);
    if (problem) {
      setSendErr(problem);
      return;
    }
    replyDirty.current = true;
    const release = holdPick(readingRef, picked);
    try {
      const added = await Promise.all(picked.map(fileToSendAttachment));
      setReplyAttachments((prev) => [...prev, ...added]);
      setSendErr((prev) => (prev === FILES_TOO_LARGE ? null : prev));
    } catch {
      setSendErr("Couldn't read one of the attachments");
    } finally {
      release();
    }
  };

  /** Change the sending mailbox of the inline reply. The signature follows
   *  it, and a saved draft moves to the new mailbox on the next save. */
  const changeFrom = async (next: string) => {
    pickedFromRef.current = { session: replySessionRef.current, id: next };
    // A send that runs records the pick at once.
    if (pressRef.current?.session === replySessionRef.current) pressRef.current.picked = next;
    if (!email || !(await signature.change(next))) return;
    if (draftIdRef.current) {
      staleDraftsRef.current.push(draftIdRef.current);
      draftIdRef.current = null;
    }
    // The next save makes a new draft in the new mailbox, with no file.
    replyHasFileRef.current = false;
    setContinued(null);
    replyDirty.current = true;
    setFromPick({ mail: email.id, id: next });
  };

  /** Keep or take out one file of the forward. */
  const toggleForwardFile = (id: string, checked: boolean) => {
    setForwardFiles((prev) => prev.map((f) => (f.id === id ? { ...f, checked } : f)));
    setOfferNoFiles(false);
  };

  /** Take every file out of the forward. With `send`, forward at once: the
   *  member already pressed Send, and the files were the refusal. */
  const forwardWithoutFiles = (send: boolean) => {
    const none = forwardFiles.map((f) => ({ ...f, checked: false }));
    forwardFilesRef.current = none;
    setForwardFiles(none);
    setOfferNoFiles(false);
    setSendErr(null);
    if (send) void handleInlineSend();
  };

  /** Hand the current draft off to the full composer (Cc/Bcc, attachments). */
  const popOutToComposer = () => {
    const session = replySessionRef.current;
    const from = fromId ?? "";
    const stale = staleDraftsRef.current;
    // On a "refuse", the reply stays open and says why (task 7413).
    const target = { id: draftIdRef.current, session };
    draftFilesRef.current = withUnsure(draftFilesRef.current, from, target);
    if (filesForSave(
      draftFilesRef.current, target, replyAttachments, replyArtifacts,
    ).removed === "refuse") {
      setSendErr(DRAFT_HOLDS_REMOVED_FILE);
      return;
    }
    // The full composer takes over the draft, so the chain of the reply
    // drains: no save of the reply writes the draft after the hand-over. A
    // save that runs settles first, so a first save gives its draft id. A
    // flush here would make two drafts (EM-G3c-2 review rounds 1 and 2).
    const drained = autosave.drain(session);
    setReplyMode(null);
    // The inline reply closes, so its AI round ends (EM-T17).
    ai.reset();
    // The draft of the reply goes to the full composer when the drain
    // settles. The composer opens now, so a New in that gap cannot take the
    // composer first (EM-G3c-3 item 6, EM-G3c-2-f8).
    const handOver: Promise<DraftHandOver> = drained.then(() => {
      const draftId = draftToUpdate(
        { session, from },
        { session: replySessionRef.current, draftId: draftIdRef.current },
        lastSaveRef.current,
      );
      // The new mailbox holds the reply once its own draft exists, so the
      // drafts of an old mailbox can go. Without one they stay, as a copy.
      if (draftId) dropDrafts(stale);
      // The full composer has no Bcc row, so its saves would clear a Bcc. A
      // reply with a Bcc keeps its draft, and the composer makes its own.
      const kept = draftId && !replyBcc.trim() ? draftId : undefined;
      // The record goes along to the full composer (task 7413).
      const files = (kept && recordOf(draftFilesRef.current, { id: kept, session })) || undefined;
      return { draftId: kept, draftHasFile: kept ? replyHasFileRef.current : undefined, files, left: continuedOf(stale) };
    });
    openCompose({
      // The pop-out opens on the mailbox of the mail (EM-T8a, MB-2), and it
      // keeps the From that the member chose (EM-T8c review). The composer
      // drops the reply target itself while the From is another mailbox.
      accountId: mailboxId ?? undefined,
      fromAccountId: fromId && fromId !== mailboxId ? fromId : undefined,
      to: replyTo,
      // The composer saves the draft that it updates with this Cc.
      cc: replyCc,
      subject: replySubject(),
      replyToBody: replyBody,   // the typed new text
      // The server signs by the kind, so the composer shows that form. From
      // another mailbox, the composer reads each kind as new mail (SG-5c).
      kind: replyMode === "forward" ? "forward" : "reply",
      // The server holds this text, so the composer reads the forms again.
      keptBody: draftIdRef.current !== null,
      // The composer opens dirty in each case, so its first save writes the
      // text that the member sees, at the cost of one save. The drain cannot
      // tell a save that failed, and this closure cannot see `draftStatus`
      // change (EM-G3c-3 item 2, EM-G3c-2-f9).
      unsavedEdit: true,
      // The composer updates the draft of the reply, in the mailbox of the
      // From above, and makes no second draft (EM-G3c-2 review round 2).
      handOver,
      // What the page knows of the draft that goes along (task 7413).
      storedFiles: replyBcc.trim() ? undefined : storedForPopOut(
        storedRow, hadFile, listedFileNames(replyAttachments, replyArtifacts)),
      // The files that are still in the reply (task 7413).
      attachments: replyAttachments,
      artifacts: replyArtifacts,
      // A stop before a replace comes once, so its words go along (task 7413).
      sendError: sendErr === DRAFT_MAY_HOLD_FILES ? sendErr : undefined,
      quote: replyQuote,        // the collapsed trailing chain
      replyToMessageId:
        replyMode === "forward" ? undefined : replyTarget.providerMessageId,
      // Local id so the popped-out "Draft with AI" keeps the reply context
      // (a forward isn't a reply, so no context to carry).
      messageId: replyMode === "forward" ? undefined : replyTarget.id,
    });
  };

  // Keep the command bridge pointed at the live handlers (runs each render).
  cmdRef.current = { reply: startReply, block: () => void blockSender(), download: () => downloadEml() };

  /** The action row of one message: the single email, or one card of a
   *  thread. Every handler gets that message (owner, 2026-10-10). */
  const messageActions = (m: Email) => (
    <MessageActions
      message={m}
      onReply={(mode) => startReply(mode, m)}
      onUpdate={(updates) => actOn(m, updates)}
      onDelete={() => deleteOne(m)}
      onTasks={() => captureEmailToTasks(m.id, m.accountId)}
      onBlock={() => void blockSender(m)}
      onDownload={() => downloadEml(m)}
      onActivity={() => setTimelineFor(m)}
      onLabel={(name, add) => labelOn(m, name, add)}
      lightVersion={lightVersions.has(m.id)}
      onToggleLight={() => toggleLightVersion(m.id)}
    />
  );
  /** The Reply, Reply all and Forward buttons below the body of one message
   *  (owner, 2026-11-06). The message that the composer answers has none. */
  const replyBar = (m: Email) =>
    showsReplyBar(m.id, replyMode, replyTargetId) ? (
      <MessageReplyBar message={m} onReply={(mode) => startReply(mode, m)} />
    ) : null;
  // Point the auto-draft ref at the current-render closure so the nonce effect
  // reads fresh reply state (recipients/mode startReply just set).
  runAiDraftRef.current = runAiDraft;

  return (
    // `overflow-clip`, not `hidden`: a script cannot scroll a clip box, so no
    // reveal or focus can shift the pane (owner report, 2026-10-10).
    <div className="flex flex-col h-full overflow-clip">
      {/* ── Main toolbar (MOBILE ONLY — on desktop the unified EmailToolbar
          below the page top bar provides these actions) ── */}
      {isMobile && (
      <div className="flex items-center justify-between px-3 py-2 border-b border-border flex-shrink-0 bg-card">
        {/* Left group */}
        <div className="flex items-center gap-0.5 flex-wrap">
          <TBtn
            icon={themedIcon("ReplyAll")}
            label="Reply All"
            onClick={() => startReply("reply-all")}
            active={replyMode === "reply-all"}
          />
          <TBtn
            icon={themedIcon("Reply")}
            label="Reply"
            onClick={() => startReply("reply")}
            active={replyMode === "reply"}
          />
          <TBtn
            icon={themedIcon("Forward")}
            label="Forward"
            onClick={() => startReply("forward")}
            active={replyMode === "forward"}
          />
          {canMarkDone && email.threadId && (
            // An icon like its neighbours. Print moves into the menu below.
            <TBtn
              icon={themedIcon("Check")}
              label="Mark done"
              onClick={() => void markDone([email])}
            />
          )}

          <TBtn
            icon={themedIcon("ListChecks")}
            label="Add to My work"
            onClick={() => {
              if (email) captureEmailToTasks(email.id);
            }}
          />

          <Divider />

          <TBtn icon={themedIcon("Archive")} label="Archive" onClick={() => {
            if (email) updateEmail(email.id, { folder: "archive" });
          }} />
          <TBtn icon={themedIcon("Trash2")} label="Delete" onClick={() => {
            if (email) deleteEmail(email.id);
          }} />
          <div className="relative">
            <TBtn
              icon={themedIcon("FolderInput")}
              label="Move to folder"
              onClick={() => setShowMoveMenu((v) => !v)}
              active={showMoveMenu}
            />
            {showMoveMenu && (
              <>
                <div
                  className="fixed inset-0 z-10"
                  onClick={() => setShowMoveMenu(false)}
                />
                <div className="absolute left-0 top-full mt-1 z-20 bg-popover border border-border rounded-lg shadow-xl py-1 w-44 max-h-64 overflow-y-auto">
                  <div className="px-3 py-1 text-[10px] uppercase tracking-wide text-muted-foreground">
                    Move to
                  </div>
                  {foldersInScope(folders, viewAll)
                    .filter((f) => isRealFolder(f.key) && f.key !== email?.folder)
                    .map((f) => (
                      <button
                        key={f.key}
                        className="w-full text-left px-3 py-1.5 text-xs text-foreground/80 hover:text-foreground hover:bg-secondary transition-colors"
                        onClick={() => {
                          if (email) updateEmail(email.id, { folder: f.key });
                          setShowMoveMenu(false);
                        }}
                      >
                        {f.label}
                      </button>
                    ))}
                </div>
              </>
            )}
          </div>

          <Divider />

          <TBtn
            icon={themedIcon("Flag")}
            label={flagged ? "Unflag" : "Flag"}
            onClick={() => {
              if (email) {
                setFlagged((v) => !v);
                updateEmail(email.id, { isFlagged: !flagged });
              }
            }}
            active={flagged}
          />
          <TBtn
            icon={themedIcon("Star")}
            label={starred ? "Unstar" : "Star"}
            onClick={() => {
              if (email) {
                setStarred((v) => !v);
                updateEmail(email.id, { isStarred: !starred });
              }
            }}
            active={starred}
          />
          <TBtn
            icon={themedIcon("MailOpen")}
            label={read ? "Mark as Unread" : "Mark as Read"}
            onClick={() => {
              if (email) {
                setRead((v) => !v);
                updateEmail(email.id, { isRead: !read });
              }
            }}
            active={!read}
          />
          <div className="relative">
            <TBtn
              icon={themedIcon("Tag")}
              label="Label"
              onClick={() => setShowLabelMenu((v) => !v)}
              active={showLabelMenu}
            />
            {showLabelMenu && email && (
              <>
                <div
                  className="fixed inset-0 z-10"
                  onClick={() => setShowLabelMenu(false)}
                />
                <div className="absolute left-0 top-full mt-1 z-20">
                  <LabelMenu email={email} />
                </div>
              </>
            )}
          </div>

          {/* With Mark done on, Print moves into the "..." menu, so the bar
              stays one row at 390 px (task 3995). */}
          {!canMarkDone && (
            <>
              <Divider />

              <TBtn icon={themedIcon("Printer")} label="Print" onClick={() => window.print()} />
            </>
          )}
        </div>

        {/* More menu */}
        <div className="relative">
          <TBtn
            icon={themedIcon("MoreHorizontal")}
            label="More options"
            onClick={() => setShowMoreMenu((v) => !v)}
            active={showMoreMenu}
          />
          {showMoreMenu && (
            <>
              <div
                className="fixed inset-0 z-10"
                onClick={() => setShowMoreMenu(false)}
              />
              <div className="absolute right-0 top-full mt-1 z-20 bg-popover border border-border rounded-lg shadow-xl py-1 w-44">
                {[
                  {
                    label: "View activity",
                    run: () => setTimelineFor(email),
                  },
                  {
                    label: "Mark as spam",
                    run: () => updateEmail(email.id, { folder: "junk" }),
                  },
                  {
                    label: "Report phishing",
                    run: () => updateEmail(email.id, { folder: "junk" }),
                  },
                  {
                    label: "Block sender",
                    run: () => blockSender(),
                  },
                  {
                    label: "Download email",
                    run: () => downloadEml(),
                  },
                  ...(canMarkDone
                    ? [{ label: "Print", run: () => window.print() }]
                    : []),
                ].map((item) => (
                  <button
                    key={item.label}
                    className="w-full text-left px-3 py-1.5 text-xs text-foreground/80 hover:text-foreground hover:bg-secondary transition-colors"
                    onClick={() => {
                      item.run();
                      setShowMoreMenu(false);
                    }}
                  >
                    {item.label}
                  </button>
                ))}
              </div>
            </>
          )}
        </div>
      </div>
      )}

      {/* ── Email content ── */}
      {/* `overscroll-contain`: a wheel at the end of the thread stops here,
          and never moves the page (owner report, 2026-10-10). */}
      <div
        ref={threadRef}
        data-email-thread=""
        className="flex-1 overflow-y-auto overscroll-contain scrollbar-hide px-6 py-5"
      >
        {/* Subject + status badges */}
        <div className="flex items-start gap-2 mb-4">
          <h2 className="flex-1 select-text text-foreground text-lg font-semibold" {...(DESIGN_REFRESH ? { "data-rf-mail-subject": "" } : {})}>
            {email.subject}
          </h2>
          <div className="flex items-center gap-1 flex-shrink-0 mt-1">
            {view.importance === "high" && (
              <span className="inline-flex items-center gap-0.5 text-[9px] px-1.5 py-0.5 bg-red-500/15 text-red-400 rounded-full">
                <AppIcon name="AlertTriangle" size={9} /> Important
              </span>
            )}
            {flagged && (
              <span className="inline-flex items-center gap-0.5 text-[9px] px-1.5 py-0.5 bg-warning/15 text-warning rounded-full">
                <AppIcon name="Flag" size={9} /> Flagged
              </span>
            )}
            {!read && (
              <span className="text-[9px] px-1.5 py-0.5 bg-primary/15 text-primary rounded-full">
                Unread
              </span>
            )}
          </div>
        </div>

        {/* The mailbox that holds this mail, for a member with two or more
            mailboxes (EM-T8b, §11.4 "Reading pane"). */}
        {mailboxAccount && accounts.length > 1 && (
          <div className="-mt-2 mb-4 flex min-w-0 items-center gap-1.5 text-[11px] text-muted-foreground">
            <span>In</span>
            <MailboxChip account={mailboxAccount} />
            <span className="truncate">· to {mailboxAccount.emailAddress}</span>
          </div>
        )}

        {/* Categories / labels — rendered in their assigned colours */}
        {headerLabels && headerLabels.length > 0 && (
          <div className="flex flex-wrap gap-1 mb-4">
            {headerLabels.map((cat) => (
              <LabelChip
                key={cat}
                name={cat}
                icon
                className="text-[11px] px-2.5 py-1"
              />
            ))}
          </div>
        )}

        {shownThread && shownThread.length > 1 ? (
          /* Conversation view — the whole thread, stacked */
          <ConversationView
            messages={shownThread}
            openedId={email.id}
            renderActions={messageActions}
            renderReplyBar={replyBar}
            lightVersions={lightVersions}
            onSent={refreshThreadAfterSend}
          />
        ) : isDraftEmail(email) ? (
          /* Standalone draft — editable composer. The key mounts a fresh card
             for each draft. Without it, opening draft B after draft A kept A's
             text, and an edit saved it into B (EM-G3c-2-f1). The card gets
             `view`, never the last mail, so it starts with the recipients of
             its own draft (EM-T10 item 5, C2). A draft that a composer sends
             shows no card until that send ends. */
          hiddenDraftIds.includes(email.id)
            ? null : <DraftCard key={email.id} draft={email} replyTo={view} />
        ) : (
        <>
        {/* Sender info — the avatar, name and every recipient open a contact card */}
        <div className="flex items-start gap-3 mb-6">
          <ContactTrigger
            contact={email.from}
            accountId={email.accountId}
            className="w-9 h-9 rounded-full bg-primary/20 text-primary flex items-center justify-center flex-shrink-0 text-xs font-semibold hover:ring-2 hover:ring-primary/40 tech-transition"
          >
            {initials(email.from.name)}
          </ContactTrigger>
          <div className="flex-1 min-w-0 select-text">
            <div className="flex items-baseline gap-2 flex-wrap" {...(DESIGN_REFRESH ? { "data-rf-mail-from": "" } : {})}>
              <ContactTrigger
                contact={email.from}
                accountId={email.accountId}
                className="text-sm font-medium text-foreground hover:text-primary hover:underline tech-transition"
              >
                {email.from.name}
              </ContactTrigger>
              <span className="text-xs text-muted-foreground">
                &lt;{email.from.email}&gt;
              </span>
            </div>
            {/* To, Cc and Bcc in one line until the member asks (owner,
                2026-11-01). A Bcc shows only on a mail the member sent:
                the provider gives no Bcc of a received mail. */}
            <RecipientSummary
              to={email.to}
              cc={email.cc}
              bcc={email.bcc}
              accountId={email.accountId}
              className="mt-0.5"
            />
            <div className="text-xs text-muted-foreground" {...(DESIGN_REFRESH ? { "data-rf-mail-time": "" } : {})}>
              {fullDateLabel(email.receivedAt)}
            </div>
          </div>
          {/* The same action row as each card of a thread. "Add to My work"
              is its first menu item (owner, 2026-10-10). */}
          {messageActions(email)}
        </div>

        {/* The files of this mail, on top of its body as in Outlook (owner,
            2026-11-06). The fetch sets `detail` when it ends, also on a failure,
            so the space holds only while the list can still arrive. */}
        {view.hasAttachments && (
          <AttachmentList
            attachments={view.attachments}
            status={view.attachmentsStatus}
            onRetry={async () => {
              // One message only: the thread and the pane stay as they are.
              const full = await getEmail(email.id);
              setDetail((cur) => (cur?.id === full.id || cur === null ? full : cur));
              hydrateEmail(full);
            }}
            pending={detail?.id !== email.id}
            className="mb-4"
          />
        )}

        {/* Body */}
        {loadingDetail ? (
          <div className="flex items-center gap-2 text-xs text-muted-foreground py-6">
            <AppIcon name="Loader2" size={14} className="animate-spin" /> Loading message…
          </div>
        ) : fullBodyText ? (
          <div className="select-text text-sm text-foreground/85 leading-relaxed whitespace-pre-wrap max-w-2xl">
            {fullBodyText}
          </div>
        ) : !view.bodyHtml && !view.bodyText && view.bodyNotice && !view.bodyRetry ? (
          <p className="text-sm text-muted-foreground py-4">{view.bodyNotice}</p>
        ) : !view.bodyHtml && !view.bodyText ? (
          <div className="text-sm text-muted-foreground italic py-4">
            {view.bodyNotice || "This message has no preview text."}{" "}
            <button
              onClick={async () => {
                setLoadingFullBody(true);
                try {
                  const fb = await fetchFullBody(view.id);
                  setFullBodyText(fb.body_text || "(empty message)");
                } catch (err) {
                  // The gateway says why, such as a mail it cannot prove (task 6066).
                  setFullBodyText((err as Error)?.message || "(failed to load message)");
                } finally {
                  setLoadingFullBody(false);
                }
              }}
              className="text-primary hover:opacity-80 not-italic"
            >
              {loadingFullBody ? "Loading…" : "Load from provider"}
            </button>
          </div>
        ) : (
          <MessageContent
            html={view.bodyHtml}
            text={view.bodyText}
            remoteId={remoteHtmlId(view)}
            lightVersion={lightVersions.has(view.id)}
            messageId={view.id}
          />
        )}

        {/* "Load full message" button — appears when body was truncated at sync */}
        {view.bodyTruncated && !fullBodyText && (
          <div className="mt-2">
            <button
              onClick={async () => {
                setLoadingFullBody(true);
                try {
                  const fb = await fetchFullBody(view.id);
                  setFullBodyText(fb.body_text);
                } catch {
                  // keep truncated body on failure
                } finally {
                  setLoadingFullBody(false);
                }
              }}
              disabled={loadingFullBody}
              className="flex items-center gap-1.5 text-xs text-primary hover:opacity-80 transition-opacity disabled:opacity-40"
            >
              <AppIcon name="ExternalLink" size={12} />
              {loadingFullBody ? "Loading…" : "Load full message from provider"}
            </button>
            <p className="text-[10px] text-muted-foreground mt-1">
              This message was truncated to save storage. Click to fetch the complete body.
            </p>
          </div>
        )}

        {/* While the body loads, the buttons wait, or they would jump down. */}
        {!loadingDetail && replyBar(view)}
        </>
        )}

        {/* Reply / Forward composer */}
        {replyMode && (
          <div
            ref={composerRef}
            data-email-composer=""
            data-ask-clear=""
            {...drop.zoneProps}
            style={composerSize.rootStyle}
            className={`relative mt-8 border border-primary/30 rounded-lg bg-secondary/30 ${composerSize.rootClass || "overflow-hidden"}`}
          >
            <DropOverlay show={drop.over} />
            <div className="px-4 py-2 bg-secondary text-xs text-muted-foreground border-b border-border flex items-center justify-between">
              <div className="flex items-center gap-2">
                {replyMode === "forward" ? (
                  <span>Forwarding with the files of the email</span>
                ) : (
                  <span>
                    Replying to{" "}
                    <span className="text-foreground">{replyTarget.from.name}</span>
                  </span>
                )}
                {/* Reply / Reply All mode toggle (hidden for forward) */}
                {replyMode !== "forward" && (
                  <div className="flex items-center bg-background rounded-md p-0.5 ml-2">
                    <button
                      onClick={() => switchReplyMode("reply-all")}
                      disabled={frozen}
                      className={`px-1.5 py-0.5 rounded text-[10px] transition-colors ${
                        replyMode === "reply-all" ? "bg-primary text-primary-foreground" : "hover:text-foreground"
                      }`}
                      title="Reply to all"
                    >
                      <AppIcon name="ReplyAll" size={11} />
                    </button>
                    <button
                      onClick={() => switchReplyMode("reply")}
                      disabled={frozen}
                      className={`px-1.5 py-0.5 rounded text-[10px] transition-colors ${
                        replyMode === "reply" ? "bg-primary text-primary-foreground" : "hover:text-foreground"
                      }`}
                      title="Reply to sender only"
                    >
                      <AppIcon name="Reply" size={11} />
                    </button>
                  </div>
                )}
              </div>
              <div className="flex items-center gap-1">
                {/* Expand fills the pane. Esc does not collapse it: Esc
                    already closes the AI panel and the recipient list. */}
                <ComposerExpandButton
                  expanded={composerSize.state.expanded}
                  onToggle={() => composerSize.dispatch({ type: "toggleExpand" })}
                />
                <button
                  type="button"
                  aria-label="Close the draft"
                  className="text-muted-foreground hover:text-foreground transition-colors"
                  onClick={() => {
                    // The X keeps the draft, so the pending save runs at once
                    // (EM-G3c-2 item 11).
                    autosave.flush();
                    setReplyMode(null);
                    // The reply closes, so its AI round ends (EM-T17).
                    ai.reset();
                  }}
                >
                  <AppIcon name="X" size={14} />
                </button>
              </div>
            </div>
            {/* From — two or more mailboxes (EM-T8c, D-EM-20) */}
            {accounts.length > 1 && fromId && (
              <div className="px-4 py-1.5 border-b border-border">
                <FromRow
                  accounts={accounts}
                  value={fromId}
                  defaultValue={mailboxId ?? undefined}
                  onChange={(id) => void changeFrom(id)}
                  warning={fromWarning({
                    fromId,
                    accounts,
                    conversationAccountId: replyMode === "forward" ? null : mailboxId,
                    recipients: [...replyTo.split(","), ...replyCc.split(",")],
                    usualSender,
                    authErrors,
                  })}
                  authErrors={authErrors}
                  labelClassName="text-[10px] text-muted-foreground w-7 flex-shrink-0"
                />
              </div>
            )}
            {/* Recipients */}
            <div className="px-4 py-1.5 border-b border-border flex items-center gap-2">
              <span className="text-[10px] text-muted-foreground w-7 flex-shrink-0">To</span>
              <RecipientInput
                value={replyTo}
                onChange={(v) => { replyDirty.current = true; setReplyTo(v); }}
                readOnly={frozen}
                accountId={fromId}
                ariaLabel="To recipients"
                placeholder="Recipients (comma-separated)…"
                className="w-full bg-transparent text-xs text-foreground placeholder:text-muted-foreground outline-none"
              />
              {/* Reveal Cc/Bcc on a sender-only reply where they're hidden. */}
              {!showReplyCc && (
                <Button variant="text" size="none" layout="" type="button" onClick={() => setShowReplyCc(true)} className="text-[10px] whitespace-nowrap px-1 flex-shrink-0">
                  Cc/Bcc
                </Button>
              )}
            </div>
            {showReplyCc && (
              <>
                <div className="px-4 py-1.5 border-b border-border flex items-center gap-2">
                  <span className="text-[10px] text-muted-foreground w-7 flex-shrink-0">Cc</span>
                  <RecipientInput
                    value={replyCc}
                    onChange={(v) => { replyDirty.current = true; setReplyCc(v); }}
                    readOnly={frozen}
                    accountId={fromId}
                    ariaLabel="Cc recipients"
                    placeholder="Cc…"
                    className="w-full bg-transparent text-xs text-foreground placeholder:text-muted-foreground outline-none"
                  />
                </div>
                <div className="px-4 py-1.5 border-b border-border flex items-center gap-2">
                  <span className="text-[10px] text-muted-foreground w-7 flex-shrink-0">Bcc</span>
                  <RecipientInput
                    value={replyBcc}
                    onChange={(v) => { replyDirty.current = true; setReplyBcc(v); }}
                    readOnly={frozen}
                    accountId={fromId}
                    ariaLabel="Bcc recipients"
                    placeholder="Bcc…"
                    className="w-full bg-transparent text-xs text-foreground placeholder:text-muted-foreground outline-none"
                  />
                </div>
              </>
            )}
            <ComposerBody size={composerSize} value={replyBody}>
            <textarea
              ref={replyBoxRef}
              onPaste={drop.onPaste}
              value={replyBody}
              readOnly={frozen}
              onChange={(e) => { replyDirty.current = true; setReplyBody(e.target.value); }}
              onKeyDown={(e) => {
                if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
                  e.preventDefault();
                  void handleInlineSend();
                }
              }}
              placeholder={`Write your ${replyLabel.toLowerCase()}…`}
              rows={6}
              autoFocus
              // No `overscroll-contain` here. On a short window, a wheel at
              // the end of the draft must go on to the thread, so the member
              // reaches the AI bar and Send. The thread holds the wheel.
              className="w-full bg-transparent px-4 py-3 text-sm text-foreground placeholder:text-muted-foreground outline-none resize-none"
            />
            </ComposerBody>
            {replyMode === "forward" && (
              <ForwardFileChips
                files={forwardFiles}
                onToggle={toggleForwardFile}
                outlookSubset={outlookSubset(mailboxAccount?.provider, forwardFiles)}
                onKeepAll={() => {
                  setForwardFiles((prev) => prev.map((f) => ({ ...f, checked: true })));
                  setOfferNoFiles(false);
                  setSendErr(null);
                }}
                onWithoutFiles={() => forwardWithoutFiles(false)}
                disabled={sending}
              />
            )}
            {(replyAttachments.length > 0 || replyArtifacts.length > 0) && (
              <div className="px-4 pb-2 flex flex-wrap gap-1.5">
                {replyAttachments.map((a, i) => (
                  <span
                    key={`f-${i}`}
                    className="inline-flex items-center gap-1 text-[10px] px-2 py-1 rounded-md border border-border bg-secondary text-muted-foreground"
                  >
                    <AppIcon name="Paperclip" size={10} />
                    <span className="truncate max-w-[140px]" title={a.filename}>
                      {a.filename}
                    </span>
                    <button
                      onClick={() => {
                        if (!filesLocked()) setReplyAttachments((prev) => prev.filter((_, j) => j !== i));
                      }}
                      disabled={frozen}
                      className="enabled:hover:text-foreground disabled:opacity-50 disabled:cursor-not-allowed"
                      title="Remove attachment"
                    >
                      <AppIcon name="X" size={10} />
                    </button>
                  </span>
                ))}
                {replyArtifacts.map((a, i) => (
                  <span
                    key={`a-${i}`}
                    className="inline-flex items-center gap-1 text-[10px] px-2 py-1 rounded-md border border-primary/40 bg-primary/5 text-primary"
                    title={a.path}
                  >
                    <AppIcon name="Paperclip" size={10} />
                    <span className="truncate max-w-[140px]">{a.name || a.path}</span>
                    <button
                      onClick={() => {
                        if (!filesLocked()) setReplyArtifacts((prev) => prev.filter((_, j) => j !== i));
                      }}
                      disabled={frozen}
                      className="enabled:hover:text-foreground disabled:opacity-50 disabled:cursor-not-allowed"
                      title="Remove attachment"
                    >
                      <AppIcon name="X" size={10} />
                    </button>
                  </span>
                ))}
              </div>
            )}
            {/* The signature is IN the editable body (seeded on open) — no
                separate preview card; what you see is what the draft stores. */}
            {/* Quoted trailing email — collapsed, read-only (reattached on send) */}
            <ComposerQuote quote={replyQuote} />
            {/* AI draft/improve bar */}
            {aiOpen && (
              <DraftAssistant
                instruction={aiInstruction}
                onInstruction={setAiInstruction}
                busy={ai.busy}
                hasText={stripSignature(replyBody, sigForms).trim().length > 0}
                hasDraft={ai.hasDraft}
                steps={ai.steps}
                thinking={ai.thinking}
                revisions={ai.revisions}
                activeRevision={ai.activeRevision}
                elapsedMs={ai.elapsedMs}
                notice={ai.notice}
                onStop={ai.stop}
                onRun={runAiDraft}
                onRestore={(id) => ai.restore(id)}
                onClose={() => setAiOpen(false)}
              />
            )}
            {/* A failed send, a refused pick or a failed save (EM-G3c-2 items
                10, 13 and 14). It takes its own line: the footer holds six
                controls, and its status text truncates at 1440 px. */}
            {(sendErr || saveFailure) && (
              <p role="alert" className="px-4 py-1.5 text-[10px] text-destructive">
                {sendErr ?? saveFailure}
              </p>
            )}
            {/* A forward that its files stopped (413, Outlook, IMAP). */}
            {replyMode === "forward" && offerNoFiles && sendErr && (
              <div className="px-4 pb-1.5" data-forward-offer="">
                <Button variant="secondary" size="sm" onClick={() => forwardWithoutFiles(true)} disabled={sending}>
                  Forward without files
                </Button>
              </div>
            )}
            {/* No answer about the forward: Send stays off until the member
                says that Sent does not hold it (verifier F3). */}
            {replyMode === "forward" && forwardUnsure && (
              <div className="px-4 pb-1.5 flex flex-wrap gap-2" data-forward-unsure="">
                <Button variant="secondary" size="sm" icon="Send" onClick={() => selectFolder("sent")}>
                  Open Sent
                </Button>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => {
                    setForwardUnsure(false);
                    setSendErr(null);
                  }}
                >
                  I checked Sent, send again
                </Button>
              </div>
            )}
            <DraftFilesNote
              draft={storedRow} provider={accounts.find((a) => a.id === fromId)?.provider} hadFile={hadFile}
              attachments={replyAttachments} artifacts={replyArtifacts} className="px-4 pt-2"
            />
            {!frozen && <PasteRefChip attachedPaths={replyArtifacts.map((a) => a.path)} onPaste={attachReplyRef} className="px-3 pt-2" />}
            {/* Footer — on phones the labels compress to icons so the full
                action row (incl. Send) always fits inside the card. */}
            <div className="px-3 sm:px-4 py-2 bg-secondary/50 border-t border-border flex items-center justify-between gap-2">
              <span className="text-[10px] truncate min-w-0">
                {draftStatus === "saving" ? (
                  <span className="text-muted-foreground">Saving draft…</span>
                ) : draftStatus === "saved" ? (
                  <span className="text-muted-foreground">Draft saved · Ctrl+Enter to send</span>
                ) : (
                  <span className="text-muted-foreground">Ctrl+Enter to send</span>
                )}
              </span>
              <div className="flex gap-1 sm:gap-2 flex-shrink-0 items-center">
                <AiButton active={aiOpen} onClick={() => setAiOpen((v) => !v)} />
                {/* POST /email/forward carries the files of the email, and no
                    file of the member's own. Pop out for a forward with more. */}
                {replyMode !== "forward" && (<>
                <label
                  className={`px-2 py-1 text-xs rounded-md text-muted-foreground transition-colors flex items-center ${frozen ? "opacity-50 cursor-not-allowed" : "hover:text-foreground hover:bg-secondary cursor-pointer"}`}
                  title={frozen ? "Sending…" : "Attach files"}
                >
                  <AppIcon name="Paperclip" size={13} />
                  <input
                    type="file"
                    multiple
                    disabled={frozen}
                    className="hidden"
                    onChange={(e) => {
                      void addReplyFiles(e.target.files);
                      e.target.value = "";
                    }}
                  />
                </label>
                <ArtifactAttachPicker
                  exclude={replyArtifacts.map((a) => a.path)}
                  disabled={frozen}
                  onPick={(ref) => {
                    if (filesLocked()) return;
                    replyDirty.current = true;
                    setReplyArtifacts((prev) =>
                      prev.some((a) => a.path === ref.path) ? prev : [...prev, ref]);
                  }}
                />
                </>)}
                <Button variant="ghost" size="none" radius="keep" layout="flex items-center" onClick={() => void popOutToComposer()} disabled={popOutLosesFiles || frozen} title={popOutLosesFiles ? POP_OUT_LOSES_FILES : "Open in the full composer (Bcc, attachments)"} aria-label="Pop out to full composer" className="px-2 sm:px-3 py-1 text-xs rounded-md gap-1">
                  <AppIcon name="ExternalLink" size={13} />
                  <span className="hidden sm:inline">Pop out</span>
                </Button>
                <Button variant="ghost" size="none" radius="keep" layout="flex items-center" onClick={() => void discardReply()} title="Discard this draft" aria-label="Discard this draft" className="px-2 sm:px-3 py-1 text-xs rounded-md gap-1">
                  <AppIcon name="Trash2" size={13} />
                  <span className="hidden sm:inline">Discard</span>
                </Button>
                <Button size="none" radius="keep" layout="flex items-center" icon="Send" loading={sending} disabled={!replyTo.trim() || (replyMode !== "forward" && !replyBody.trim()) || (replyMode === "forward" && forwardUnsure)} onClick={() => void handleInlineSend()} className="px-4 py-1 text-xs rounded-md gap-1.5">
                  Send
                </Button>
              </div>
            </div>
          </div>
        )}
      </div>

      {timelineFor && (
        <MessageTimelineModal
          messageId={timelineFor.id}
          subject={timelineFor.subject}
          onClose={() => setTimelineFor(null)}
        />
      )}
    </div>
  );
}

function TBtn({
  icon: Icon,
  label,
  onClick,
  active,
}: {
  icon: React.ElementType;
  label: string;
  onClick: () => void;
  active?: boolean;
}) {
  return (
    <button
      title={label}
      onClick={onClick}
      className={`p-1.5 rounded transition-colors ${
        active
          ? "bg-primary/15 text-primary"
          : "text-muted-foreground hover:text-foreground hover:bg-secondary"
      }`}
    >
      <Icon size={13} />
    </button>
  );
}

function Divider() {
  return <div className="w-px h-4 bg-border" />;
}

