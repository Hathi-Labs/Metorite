"use client";

import { PasteRefChip } from "@/components/PasteRefChip";
import { readRef, refToArtifact, type ClipRef } from "@/lib/appClipboard";
import { useFileDrop } from "@/lib/useFileDrop";
import { DropOverlay } from "@/components/DropOverlay";
import { useCloseOnBarTap } from "@/lib/phoneBarTap";
import Button from "@/components/ui/Button";
import Icon from "@/components/Icon";
import { useState, useEffect, useRef } from "react";
import { useEmailStore } from "../lib/emailStore";
import {
  fileToSendAttachment, getSentFrom,
  type SendAttachment, type ArtifactAttachmentRef,
} from "../lib/api";
import type { MailKind } from "../lib/types";
import { fromWarning, sendBlocked } from "../lib/mailbox";
import { FromRow } from "./FromRow";
import { mailboxLabel } from "./MailboxChip";
import { useDraftSession } from "../lib/useDraftSession";
import { DraftAssistant } from "./DraftAssistant";
import { splitQuotedText } from "../lib/quoting";
import { createSignatureTurns, getSignatureForms, kindFrom, NO_FORMS, openingBody, stripSignature } from "../lib/signature";
import { ArtifactAttachPicker } from "./ArtifactAttachPicker";
import { RecipientInput } from "./RecipientInput";
import { ComposerQuote, AiButton } from "./ComposerAI";
import { DraftFilesNote } from "./DraftFilesNote";
import {
  FILES_TOO_LARGE, autosaveWait, createAutosave, draftsToDiscard, failedSaveStatus,
  draftToUpdate, holdPick, pickProblem, recordSave, saveFailureText, sendFailureText, sendsFilesDirect,
  draftToSend, NOTHING_SENT, sameFrom, type SendPress,
  DRAFT_HOLDS_REMOVED_FILE, filesAfterFailure, filesForSave, filesSaved, filesTried, recordOf, withUnsure, type DraftFiles,
  continuesDraft, draftHoldsFile, type StoredFiles,
  DRAFT_MAY_HOLD_FILES, SEND_STOPPED_UNSEEN, draftToReplace, replaceNeedsWord, takeStale,
  supersededDraft,
  type DraftHandOver, type DraftStatus, type SavedDraft,
} from "../lib/draftAutosave";
import { clearSendFailure, holdDrafts, sendWithFiles, settleSaves, showSendFailure } from "../lib/sendWithFiles";

interface ComposePanelProps {
  open: boolean;
  onClose: () => void;
  /** The mailbox the composer opens on: the mailbox of the mail a reply
   *  answers, else the selected one. The From row can change it (EM-T8c). */
  accountId: string;
  /** The From that the inline reply chose before a pop-out. Absent, the
   *  composer sends from `accountId`. */
  defaultFromId?: string;
  onSend: (params: {
    /** The mailbox that sends: the choice of the From row. */
    accountId: string;
    to: string[];
    cc?: string[];
    bcc?: string[];
    subject: string;
    bodyText: string;
    replyToMessageId?: string;
    kind?: MailKind;
    attachments?: SendAttachment[];
    artifacts?: ArtifactAttachmentRef[];
  }) => Promise<void>;
  defaultTo?: string;
  defaultSubject?: string;
  /** Seeds the Cc field (e.g. restored on an undo-send reopen). */
  defaultCc?: string;
  /** Seeds the editable body (e.g. text carried over from a popped-out reply). */
  replyToBody?: string;
  /** What the mail is while the From is `accountId`. It picks the form of the
   *  signature (WS-17 SG-5c). Absent, a mail with `replyToMessageId` is a
   *  reply, and any other one is new. */
  kind?: MailKind;
  /** `replyToBody` is a text that the server holds, or a sent reply that came
   *  back. The composer reads the forms of the signature again (SG-5b). */
  keptBody?: boolean;
  /** A pop-out hands over an edit that the inline reply did not save. The
   *  composer opens dirty, so its own save keeps it (EM-G3c-2 review round 1). */
  unsavedEdit?: boolean;
  /** Fields the command bar's AI filled. Compose names them (§6.4 rule 2). */
  aiFilled?: string[];
  /** The draft that the inline reply saved, in the mailbox of `defaultFromId`
   *  or `accountId`, when the drain of the reply settles. The composer updates
   *  it, and makes no second draft (EM-G3c-2 review round 2). The pop-out
   *  opens the composer at once, before the drain (EM-G3c-3 item 6). */
  handOver?: Promise<DraftHandOver>;
  /** What the page knows of the files of that draft (task 7413). It comes at
   *  once, so the line shows before the hand-over settles. */
  storedFiles?: StoredFiles;
  /** The quoted trailing chain — shown collapsed below the box, reattached on
   *  send, and kept OUT of the editable body so AI/edits never touch it. */
  quote?: string;
  replyToMessageId?: string;
  /** LOCAL id of the message being replied to — lets "Draft with AI" load the
   *  same reply context the inline reply had (compose-assist keys off it). */
  messageId?: string;
  /** Seed attachments/artifacts (e.g. restored on an undo-send reopen) so the
   *  user doesn't silently lose what they'd attached before undoing. */
  initialAttachments?: SendAttachment[];
  initialArtifacts?: ArtifactAttachmentRef[];
  /** Why the last send of this message failed. It shows next to Send when
   *  the composer opens again (UXD-2). */
  initialSendError?: string;
}

export function ComposePanel({
  open,
  onClose,
  accountId,
  defaultFromId,
  onSend,
  defaultTo = "",
  defaultSubject = "",
  defaultCc = "",
  replyToBody,
  kind,
  keptBody,
  unsavedEdit,
  aiFilled,
  handOver,
  storedFiles,
  quote,
  replyToMessageId,
  messageId,
  initialAttachments,
  initialArtifacts,
  initialSendError,
}: ComposePanelProps) {
  const [to, setTo] = useState(defaultTo);
  const [cc, setCc] = useState(defaultCc);
  const [subject, setSubject] = useState(defaultSubject);
  const [body, setBody] = useState(replyToBody || "");
  const [sending, setSending] = useState(false);
  const [sendError, setSendError] = useState<string | null>(null);
  // AI draft/refine panel (sparkles button in the footer). The session owns
  // the live backend steps and the per-round revision history.
  const [aiOpen, setAiOpen] = useState(false);
  const [aiInstruction, setAiInstruction] = useState("");
  const { saveDraft, sendDraft, deleteEmail, accounts, authErrors, setComposeDraftId } = useEmailStore();
  // ── The sending mailbox (EM-T8c, D-EM-20) ──
  // The pick of the From row holds only while the composer opens on the same
  // mailbox, so a new compose session starts on its own mailbox.
  const [fromPick, setFromPick] = useState<{ base: string; id: string } | null>(null);
  const fromId = fromPick && fromPick.base === accountId ? fromPick.id : accountId;
  // A reply answers a mail of `accountId`. From any other mailbox it goes as
  // new mail: the provider cannot answer a mail of another mailbox, and the
  // gateway refuses it (MB-6).
  const conversationId = replyToMessageId ? accountId : null;
  const sameConversation = fromId === accountId;
  const replyTarget = sameConversation ? replyToMessageId : undefined;
  const replyContextId = sameConversation ? messageId : undefined;
  const openedKind = kind ?? (replyToMessageId ? "reply" : "new");
  const mailKind = kindFrom(openedKind, accountId, fromId);
  // The gateway reads a reply from its target and from the row of its draft.
  // It cannot tell a forward from new mail (WS-17 SG-5c).
  const namedKind = mailKind === "forward" ? mailKind : undefined;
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
  // For each recipient, the mailbox that wrote to them last.
  const [usualSender, setUsualSender] = useState<Record<string, string>>({});
  // Gmail-style auto-save: the composed message persists as a Drafts row as you
  // type (draftIdRef holds the local id so repeated saves update it in place).
  const draftIdRef = useRef<string | null>(null);
  const dirty = useRef(false);
  const [draftStatus, setDraftStatus] = useState<DraftStatus>("idle");
  // The pending autosave. A close and an unmount run it at once (EM-G3c-2
  // item 11). Each open of the window is a new session, so a save that ends
  // after the window opened again leaves the new session alone.
  const [autosave] = useState(() => createAutosave());
  const sessionRef = useRef(0);
  // The record of the send that runs, or null (task 7503).
  const pressRef = useRef<SendPress | null>(null);
  // Each step asks the autosave to save the mail again after a send failed.
  const [resave, setResave] = useState(0);
  // True when the mail changed while it sends. A failed send then saves it.
  const changedRef = useRef(false);
  // True while the window shows.
  const shownRef = useRef(false);
  useEffect(() => {
    shownRef.current = open;
    return () => {
      shownRef.current = false;
    };
  }, [open]);
  // The draft that the last autosave saved. A save of a session that ended
  // reads its draft here, never in `draftIdRef` (EM-G3c-2 review round 1).
  const lastSaveRef = useRef<SavedDraft | null>(null);
  // `hasAttachments` of the row that the last save returned (EM-G3c-2 item 12).
  const draftHasFileRef = useRef(false);
  // The files that a save before a send put on a draft (task 4965).
  const draftFilesRef = useRef<DraftFiles | null>(null);
  // The draft that a pop-out handed over, and `hasAttachments` before the
  // first save of files by this composer, for `DraftFilesNote` (task 7413).
  const [continued, setContinued] = useState<StoredFiles | null>(null);
  const [hadFile, setHadFile] = useState<boolean | null>(null);
  // The bytes of the picks that are being read (EM-G3c-3 item 5).
  const readingRef = useRef(0);
  // Uploaded files (base64) + picked AI artifacts (resolved server-side).
  const [attachments, setAttachments] = useState<SendAttachment[]>([]);
  const [artifacts, setArtifacts] = useState<ArtifactAttachmentRef[]>([]);
  const ai = useDraftSession({
    onBody: (next) => {
      dirty.current = true;
      setBody(next);
    },
    onError: setSendError,
  });

  // Each form of the signature's plain text — it lives IN the editable body (seeded below),
  // not a separate card, so the auto-saved draft carries it upstream too.
  const [sigForms, setSigForms] = useState(NO_FORMS);
  // The seed of each open, and each change of From (WS-17 SG-5c).
  const [signature] = useState(() => createSignatureTurns(openingBody, setBody));
  useEffect(() => {
    let alive = true;
    void getSignatureForms(fromId).then((s) => {
      if (alive) setSigForms(s);
    });
    return () => {
      alive = false;
    };
  }, [fromId]);

  // A fresh compose session each time the window opens: re-sync fields from the
  // (possibly new) props and forget any prior draft so we don't update it.
  useEffect(() => {
    if (!open) {
      // The panel stays mounted when it closes, so its AI round ends here.
      // Else a late draft writes into a closed composer (EM-T17).
      ai.reset();
      signature.end();
      return;
    }
    setTo(defaultTo);
    setCc(defaultCc);
    setSubject(defaultSubject);
    setBody(replyToBody || "");
    sessionRef.current += 1;
    const opened = sessionRef.current;
    const from = defaultFromId || accountId;
    // The From of this open. The effect that follows `fromId` runs only after
    // the next render, and the read or the hand-over can settle before it.
    liveFromRef.current = from;
    // Seed the signature of the kind (idempotent — a popped-out reply or an
    // undo-send reopen may already carry it, in any form). Async: never
    // clobber typing. A stored text reads the forms again, because the
    // signature can change during a session.
    void signature.open(accountId, openedKind, from, Boolean(keptBody));
    draftIdRef.current = null;
    draftHasFileRef.current = false;
    setContinued(storedFiles ?? null);
    setHadFile(null);
    // A pop-out opens the composer at once, and it hands over the draft of
    // the inline reply when the drain of the reply settles (EM-G3c-3 item 6).
    // The hand-over goes at the head of the chain, so each save, send and
    // discard waits for it, and then updates that draft.
    const openedStale: string[] = [];
    if (handOver) {
      // The chain applies the hand-over in its order, so each save before it
      // settled first, and no older save writes over the record of this one.
      autosave.after(handOver, ({ draftId, draftHasFile, files, left }) => {
        // The Send stops once for each continued draft that the reply left. The
        // list is the one of this open, because a Send that runs keeps it.
        openedStale.push(...(left ?? []));
        if (!draftId) return;
        // It counts as the last save of the session that opened, so a save
        // or a discard after that session ended finds it too (EM-G3c-2
        // review round 2). It comes before the guard on purpose.
        lastSaveRef.current = recordSave(lastSaveRef.current, { session: opened, from, id: draftId });
        // The record of the reply comes along (task 7413). A Send that runs
        // reads it too, so it also comes before the guard.
        if (files) draftFilesRef.current = { ...files, session: opened };
        // A compose that opened since then keeps its own draft.
        if (sessionRef.current !== opened) return;
        if (liveFromRef.current !== from) {
          // The member changed the From before the hand-over settled. The
          // draft stays in the old mailbox, so it is stale (§11.6 case 7).
          staleDraftsRef.current.push(draftId);
          return;
        }
        draftIdRef.current = draftId;
        draftHasFileRef.current = Boolean(draftHasFile);
        // The reading pane hides this draft while the composer edits it.
        setComposeDraftId(draftId);
      });
    }
    staleDraftsRef.current = openedStale;
    // A pop-out keeps the From that the inline reply chose (EM-T8c review).
    setFromPick(defaultFromId && defaultFromId !== accountId
      ? { base: accountId, id: defaultFromId } : null);
    // The pop-out drops the pending save of the inline reply, so the edit
    // that it held is saved here. A close flushes that save.
    dirty.current = Boolean(unsavedEdit);
    setDraftStatus("idle");
    // Restore any carried attachments/artifacts (undo-send reopen); a fresh
    // compose passes none, so this stays empty as before.
    setAttachments(initialAttachments ?? []);
    setArtifacts(initialArtifacts ?? []);
    // A failed send opens again with its reason, and Send tries again.
    setSendError(initialSendError ?? null);
    setSending(false);
    setAiOpen(false);
    setAiInstruction("");
    ai.reset(); // a new compose window starts a fresh drafting session
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  /** The full outgoing body: the editable text plus the quoted trailing chain. */
  const combinedBody = () =>
    quote ? `${body.replace(/\s+$/, "")}\n\n${quote}` : body;

  /** Draft or refine with AI. Operates only on the NEW text — any inline quote
   *  in the body is split off (and the separate `quote` prop is never sent) so
   *  the AI never rewrites the trailing email. Each run refines the CURRENT
   *  text, so the panel stays open for as many rounds as the user wants. */
  const runAi = async () => {
    if (!fromId || ai.busy) return;
    setSendError(null);
    const { main, quoted } = splitQuotedText(body);
    const toArr = to.split(",").map((s) => s.trim()).filter(Boolean);
    const instruction = aiInstruction.trim();
    const draft = await ai.run(
      {
        accountId: fromId,
        body: main,
        instruction,
        mode: replyTarget ? "reply" : "new",
        // The signature of the result (WS-17 SG-5c).
        kind: mailKind,
        // The local message id lets the drafter load the replied-to thread +
        // direction context (parity with the inline reply's "Draft with AI").
        messageId: replyContextId,
        to: toArr,
        subject,
      },
      { instruction, quote: quoted },
    );
    // The bar stays open on success: the next instruction refines this draft.
    if (draft) setAiInstruction("");
  };

  /** The window is read-only while it sends, its file controls too. The ref
   *  also stops a handler of an older draw. */
  const filesLocked = () => pressRef.current?.session === sessionRef.current;

  /** Read picked files into base64 and append them to the attachments. A
   *  pick that makes the files pass the limit is refused whole (EM-G3c-2 item 10).
   *  The limit counts the picks that are being read too (EM-G3c-3 item 5). */
  const addFiles = async (files: FileList | File[] | null) => {
    if (!files || files.length === 0 || filesLocked()) return;
    const picked = Array.from(files);
    const problem = pickProblem(attachments, picked, readingRef.current);
    if (problem) {
      setSendError(problem);
      return;
    }
    const release = holdPick(readingRef, picked);
    try {
      const added = await Promise.all(picked.map(fileToSendAttachment));
      setAttachments((prev) => [...prev, ...added]);
      setSendError((prev) => (prev === FILES_TOO_LARGE ? null : prev));
    } catch {
      setSendError("Couldn't read one of the attachments");
    } finally {
      release();
    }
  };

  // Task 5783: a drop or a paste goes through the same add path as the button.
  const attachRef = (r: ClipRef) => {
    if (filesLocked()) return;
    const a = refToArtifact(r);
    dirty.current = true;
    setArtifacts((prev) => (prev.some((x) => x.path === a.path) ? prev : [...prev, a]));
  };
  const drop = useFileDrop({
    enabled: open && !sending,
    guardWindow: open,
    reference: { read: () => readRef(), onRef: attachRef },
    onFiles: (f) => void addFiles(f),
  });

  // Debounced auto-save once the user edits the draft.
  useEffect(() => {
    if (!open || !fromId || !dirty.current) {
      autosave.cancel();
      return;
    }
    // A send freezes its own draft: no save starts until the send ends.
    if (pressRef.current?.session === sessionRef.current) {
      changedRef.current = true;
      autosave.cancel();
      return;
    }
    const toArr = to.split(",").map((s) => s.trim()).filter(Boolean);
    if (!body.trim() && toArr.length === 0 && !subject.trim()) {
      autosave.cancel();
      return;
    }
    const savingFrom = fromId;
    const session = sessionRef.current;
    // The drafts that this session left in another mailbox (EM-G3c-2 review
    // round 1). A save that ends after the session ended still deletes them.
    const stale = staleDraftsRef.current;
    autosave.schedule(async () => {
      // The save runs after the save before it settled, so it reads the
      // draft id now. A first save that made the draft gave it the id.
      const draftId = draftToUpdate(
        { session, from: savingFrom },
        { session: sessionRef.current, draftId: draftIdRef.current },
        lastSaveRef.current,
      );
      try {
        if (sessionRef.current === session) setDraftStatus("saving");
        const saved = await saveDraft({
          accountId: savingFrom,
          draftId: draftId ?? undefined,
          replyToMessageId: draftId ? undefined : (replyTarget || undefined),
          to: toArr,
          cc: cc ? cc.split(",").map((s) => s.trim()).filter(Boolean) : [],
          subject,
          body: combinedBody(),
          kind: namedKind,
        });
        // The window closed and opened again while this save ran. The save
        // holds the message, so the drafts that its session left can go,
        // unless the save wrote one of them. It sets nothing of the new session.
        if (sessionRef.current !== session) {
          // A change of From left the draft that this session saved last in
          // the old mailbox, and no list holds it (EM-G3c-3 item 4).
          const superseded = supersededDraft({ session, from: savingFrom }, lastSaveRef.current, saved.id);
          if (superseded && !stale.includes(superseded)) void deleteEmail(superseded);
          lastSaveRef.current = recordSave(lastSaveRef.current, { session, from: savingFrom, id: saved.id });
          if (!stale.includes(saved.id)) dropDrafts(stale);
          return;
        }
        if (liveFromRef.current !== savingFrom) {
          // The From changed while this save ran. Its draft belongs to the
          // old mailbox, so it is stale, and the next save starts a new one
          // in the new mailbox (EM-T8c review). Two saves in the wait of
          // changeFrom can give one id, and it goes on the list once.
          if (!staleDraftsRef.current.includes(saved.id)) staleDraftsRef.current.push(saved.id);
          setDraftStatus("idle");
          return;
        }
        draftIdRef.current = saved.id;
        draftHasFileRef.current = saved.hasAttachments;
        lastSaveRef.current = recordSave(lastSaveRef.current, { session, from: savingFrom, id: saved.id });
        // The reading pane hides this draft while the composer edits it. A
        // pop-out with no hand-over draft makes its first draft here.
        setComposeDraftId(saved.id);
        // A provider draft cannot move between mailboxes: the new mailbox
        // saved its own, so the drafts of the old one go (§11.6 case 7).
        dropStaleDrafts();
        setContinued((row) => (row?.id !== saved.id ? null : saved.hasAttachments ? { ...row, hasAttachments: true } : row));
        setDraftStatus("saved");
      } catch (err) {
        // The next edit tries again (EM-G3c-2 item 13).
        if (sessionRef.current === session) setDraftStatus(failedSaveStatus(err));
      }
    }, autosaveWait(
      accounts.find((a) => a.id === savingFrom)?.provider,
      draftHasFileRef.current,
    ), session);
    // Stop the timer and keep the save, so a close can still flush it.
    return () => autosave.hold();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [to, cc, subject, body, open, fromId, resave]);

  // An unmount runs the pending save at once (EM-G3c-2 item 11).
  useEffect(() => () => autosave.flush(), [autosave]);

  // Which mailbox last wrote to each recipient, for the From warning. It
  // runs only for a member with two or more mailboxes, after a short pause.
  useEffect(() => {
    if (!open || accounts.length < 2) return;
    const list = [...to.split(","), ...cc.split(",")].map((s) => s.trim()).filter(Boolean);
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
  }, [to, cc, open, accounts.length]);

  // A bar tap closes the window as the X does: the pending save runs first,
  // so the draft is kept (MOB-9). ⚠️ Above the early return, as every hook
  // must be: after it, opening the window adds a hook and React throws.
  useCloseOnBarTap(() => {
    autosave.flush();
    onClose();
  }, open);

  if (!open) return null;

  const fromAccount = accounts.find((a) => a.id === fromId) ?? null;
  const fromBlocked = sendBlocked(fromAccount, authErrors);
  const warning = fromWarning({
    fromId,
    accounts,
    conversationAccountId: conversationId,
    recipients: [...to.split(","), ...cc.split(",")],
    usualSender,
    authErrors,
  });

  /** Change the sending mailbox. The signature follows it, and a saved
   *  draft moves to the new mailbox on the next save. */
  const changeFrom = async (next: string) => {
    if (!next || next === liveFromRef.current) return;
    // The From of now changes at once, before the wait for the signatures. A
    // save or a hand-over that settles in that wait then counts its draft as
    // stale (EM-G3c-3 review round 1).
    liveFromRef.current = next;
    // A send that runs records the pick.
    if (pressRef.current?.session === sessionRef.current) pressRef.current.picked = next;
    // Back on the mailbox of the open draft: a save that settled in the wait
    // put it on the stale list, and the next save would delete it.
    const live = next === fromId ? staleDraftsRef.current.indexOf(draftIdRef.current ?? "") : -1;
    if (live >= 0) staleDraftsRef.current.splice(live, 1);
    // False: the composer opened again or closed, or the From changed again.
    if (!(await signature.change(next))) return;
    if (draftIdRef.current) {
      // A save that settled in the wait can have put this draft on the list.
      if (!staleDraftsRef.current.includes(draftIdRef.current)) staleDraftsRef.current.push(draftIdRef.current);
      draftIdRef.current = null;
    }
    // The next save makes a new draft in the new mailbox, with no file.
    draftHasFileRef.current = false;
    setContinued(null);
    dirty.current = true;
    setFromPick({ base: accountId, id: next });
  };

  /** Close the window. The X and the backdrop keep the draft, so the
   *  pending save runs at once first (EM-G3c-2 item 11). */
  const closeComposer = () => {
    autosave.flush();
    onClose();
  };

  /** Discard the auto-saved draft. The X keeps it instead. The window closes
   *  at once. The chain drains first, so no save that waited writes the draft
   *  again, and a first save that runs gives its id to the delete (EM-G3c-2
   *  review round 2). The delete takes each draft of the session, in each
   *  mailbox (EM-G3c-3 item 3). */
  const discardDraft = async () => {
    // A close does not end the session, so a create that runs settles in
    // the live branch, and a change of From puts its draft on this list.
    const session = sessionRef.current;
    const stale = staleDraftsRef.current;
    const drained = autosave.drain(session);
    onClose();
    await drained;
    const ids = draftsToDiscard(
      session,
      { session: sessionRef.current, draftId: draftIdRef.current },
      lastSaveRef.current,
      stale.splice(0),
    );
    for (const id of ids) void deleteEmail(id);
  };

  const handleSend = async () => {
    if (!to.trim() || sending) return;
    if (fromBlocked) {
      setSendError(`Reconnect ${fromAccount ? mailboxLabel(fromAccount) : "this mailbox"} to send from it.`);
      return;
    }
    const direct = sendsFilesDirect(fromAccount?.provider, attachments.length + artifacts.length);
    // The stop before a replace comes at the press, before each wait, so the
    // member is still here to read it (task 7413).
    const pressedAt = Date.now();
    const session = sessionRef.current;
    const stale = staleDraftsRef.current;
    const press: SendPress = {
      session, from: fromId, draftId: draftIdRef.current, stale, picked: liveFromRef.current,
    };
    const leaving = direct ? null : draftToReplace(
      draftFilesRef.current, fromId, { id: press.draftId, session }, attachments, artifacts);
    clearSendFailure();
    if (replaceNeedsWord([leaving, ...stale], { at: pressedAt, shown: true })) {
      setSendError(DRAFT_MAY_HOLD_FILES);
      return;
    }
    setSending(true);
    setSendError(null);
    const isLive = () => sessionRef.current === session;
    const onScreen = () => isLive() && shownRef.current;
    const toArr = to.split(",").map((s) => s.trim()).filter(Boolean);
    const ccArr = cc ? cc.split(",").map((s) => s.trim()).filter(Boolean) : [];
    const hasAttachments = attachments.length > 0 || artifacts.length > 0;
    // The draft that this send uses, and whether a save holds its text.
    let draftId = press.draftId;
    let stored = false;
    /** Keep the text of a send that did not go. The autosave saves a window
     *  that shows. Else one save with the text goes out here. */
    const keepText = () => {
      if (onScreen()) {
        if (!stored || changedRef.current) setResave((n) => n + 1);
        return;
      }
      if (stored) return;
      void saveDraft({
        accountId: fromId,
        draftId: draftId ?? undefined,
        replyToMessageId: draftId ? undefined : (replyTarget || undefined),
        to: toArr,
        cc: ccArr,
        subject,
        body: combinedBody(),
        kind: namedKind,
      }).catch(() => {});
    };
    pressRef.current = press;
    changedRef.current = false;
    holdDrafts(press, [draftId, ...stale]);
    // The send carries the last edit, so each queued autosave goes. A save
    // that runs settles first: a first save gives its draft id, and no older
    // text lands after this save (EM-G3c-2 review round 2). A save of an
    // ended session still runs (EM-G3c-3 item 1).
    // Task 4965: an IMAP draft holds no file, so a mail with files goes out
    // with `sendWithFiles`, which waits for the server. It saves no draft of
    // its own, so the pending save runs first.
    try {
      if (direct) await settleSaves(autosave);
      stored = direct;
      await autosave.drain(session);
      const held = draftToSend(
        press,
        { session: sessionRef.current, draftId: draftIdRef.current },
        lastSaveRef.current,
      );
      draftId = held.draftId;
      holdDrafts(press, [draftId, ...stale]);
      if (held.changed) {
        keepText();
        if (isLive()) {
          setSendError(NOTHING_SENT);
          setSending(false);
        }
        showSendFailure(NOTHING_SENT, onScreen());
        return;
      }
      // Native draft-send whenever there's a draft OR attachments: Cc/Bcc AND
      // attachment content now ride ON the provider draft, so the draft write-
      // path (create/update with attachments) → native send handles everything.
      // A fresh message with no attachments still sends directly. A change of
      // From with an old draft also takes the draft path: that path awaits the
      // real send, so the old draft goes only after the new mailbox sent it
      // (§11.6 case 8). The direct path returns before the send runs, and it
      // closes the window, so it is for the window of this send only.
      // Task 4965: each file goes on the draft once. A draft that holds a
      // removed file gives way to a new draft, and it goes after the send.
      // The record of an earlier composer joins this one (task 7413).
      draftFilesRef.current = withUnsure(
        draftFilesRef.current, fromId, { id: draftId, session });
      const { freshAtt, freshArt, removed } = filesForSave(
        draftFilesRef.current, { id: draftId, session }, attachments, artifacts);
      if (!direct && removed === "refuse") throw new Error(DRAFT_HOLDS_REMOVED_FILE);
      const replaced = !direct && removed === "replace" ? draftId : null;
      // The wait can have changed the drafts, and the member can have left.
      const shown = onScreen();
      if (replaceNeedsWord([replaced, ...stale], { at: pressedAt, shown })) {
        const words = shown ? DRAFT_MAY_HOLD_FILES : SEND_STOPPED_UNSEEN;
        keepText();
        if (isLive()) {
          setSendError(words);
          setSending(false);
        }
        showSendFailure(words, shown);
        return;
      }
      if (!direct && removed === "replace" && draftId) {
        stale.push(draftId);
        draftId = null;
        if (isLive()) {
          draftIdRef.current = null;
          draftHasFileRef.current = false;
          setContinued(null);
        }
      }
      if (direct) {
        await sendWithFiles(
          {
            accountId: fromId,
            to: toArr,
            cc: ccArr.length ? ccArr : undefined,
            subject,
            bodyText: combinedBody(),
            replyToMessageId: replyTarget,
            kind: namedKind,
            attachments: attachments.length ? attachments : undefined,
            artifacts: artifacts.length ? artifacts : undefined,
          },
          {
            autosave,
            session,
            live: () => ({ session, draftId: isLive() ? draftIdRef.current : draftId }),
            last: () => lastSaveRef.current,
            stale,
          },
          deleteEmail,
        );
        // A window that the member opened during the send stays open.
        if (isLive()) onClose();
      } else if (draftId || hasAttachments || stale.length > 0 || !isLive()) {
        // The flag and the line are of the window of now.
        const holdsFile = draftHoldsFile(draftId, isLive() && draftHasFileRef.current, continued);
        if (isLive() && hasAttachments) setHadFile((was) => was ?? holdsFile);
        // The record comes before the save (task 7413).
        const before = draftFilesRef.current;
        const tried = filesTried(
          before, { id: draftId, session }, attachments, artifacts,
          holdsFile, fromId, continuesDraft(draftId, continued));
        draftFilesRef.current = tried;
        const saved = await saveDraft({
          accountId: fromId,
          draftId: draftId ?? undefined,
          replyToMessageId: draftId
            ? undefined : (replyTarget || undefined),
          to: toArr,
          cc: ccArr,
          subject,
          body: combinedBody(),
          kind: namedKind,
          attachments: freshAtt.length ? freshAtt : undefined,
          artifacts: freshArt.length ? freshArt : undefined,
        }).catch((err: unknown) => {
          draftFilesRef.current = filesAfterFailure(
            draftFilesRef.current, tried, before, fromAccount?.provider, err, fromId);
          throw err;
        });
        draftFilesRef.current = filesSaved(
          draftFilesRef.current, { id: saved.id, session }, attachments, artifacts,
          holdsFile, fromId);
        stored = true;
        holdDrafts(press, [saved.id, ...stale]);
        // When the send fails, the next Send and the next autosave update this
        // draft, a new one too, and it holds the files now (EM-G3c-2 item 12).
        if (sessionRef.current === session && !sameFrom(press)) {
          // The From changed, so this draft is one of the old mailbox.
          if (!stale.includes(saved.id)) stale.push(saved.id);
        } else if (sessionRef.current === session) {
          draftIdRef.current = saved.id;
          lastSaveRef.current = recordSave(lastSaveRef.current, { session, from: fromId, id: saved.id });
          setComposeDraftId(saved.id);
        }
        if (saved.id === draftIdRef.current) draftHasFileRef.current = saved.hasAttachments;
        await sendDraft(fromId, saved.id);
        if (stale.includes(saved.id)) stale.splice(stale.indexOf(saved.id), 1);
        dropDrafts(stale, true);
        if (isLive()) onClose();
      } else {
        await onSend({
          accountId: fromId,
          to: toArr,
          cc: ccArr.length ? ccArr : undefined,
          subject,
          bodyText: combinedBody(),
          replyToMessageId: replyTarget,
          kind: namedKind,
          attachments: attachments.length ? attachments : undefined,
          artifacts: artifacts.length ? artifacts : undefined,
        });
        if (isLive() && draftIdRef.current) void deleteEmail(draftIdRef.current);
        // onClose is called by the store after successful send
      }
    } catch (err) {
      // A 413 shows "This mail is too large to send." (EM-G3c-2 item 14).
      // The window shows its own words. The page shows them once it is gone.
      keepText();
      showSendFailure(sendFailureText(err), onScreen());
      if (isLive()) {
        // No file of this composer is on the draft, so the line follows the row.
        if (!recordOf(draftFilesRef.current, { id: draftIdRef.current, session: sessionRef.current })) setHadFile(null);
        setSendError(sendFailureText(err));
        setSending(false);
      }
    } finally {
      if (pressRef.current === press) pressRef.current = null;
      holdDrafts(press, []);
    }
  };

  const saveFailure = saveFailureText(draftStatus);

  return (
    <div className="fixed inset-0 z-[60] flex items-start justify-center pt-12 sm:pt-20 px-4">
      {/* Backdrop */}
      <div className="absolute inset-0 bg-black/40" onClick={closeComposer} />

      {/* Compose window — height-capped (the layer, which ends at the phone bar's
          top edge, minus its pt-12 offset) with the fields scrolling inside, so the footer
          with Send/Discard is always on screen, even on short phone viewports. */}
      <div data-ask-clear="" className="relative w-full max-w-2xl bg-card border border-border rounded-xl shadow-2xl overflow-hidden flex flex-col max-h-full sm:max-h-[85vh]" {...drop.zoneProps}>
        <DropOverlay show={drop.over} />
        {/* Header */}
        <div className="shrink-0 flex items-center justify-between px-4 py-3 border-b border-border bg-secondary/50">
          <span className="text-sm font-medium text-foreground">New Message</span>
          <Button variant="ghost" size="icon-xs" radius="keep" layout="" onClick={closeComposer} aria-label="Close the draft" className="rounded">
            <Icon name="X" size={16} />
          </Button>
        </div>

        {/* §6.4 rule 2: a field the AI filled says so, until the member sends. */}
        {aiFilled && aiFilled.length ? (
          <p className="shrink-0 flex items-center gap-1.5 border-b border-border px-4 py-2 text-xs text-muted-foreground">
            <Icon name="Sparkles" size={13} className="shrink-0 text-primary" />
            Filled by AI: {aiFilled.map((k) => (k === "to" ? "To" : k === "subject" ? "Subject" : k)).join(", ")}. Check them before you send.
          </p>
        ) : null}

        {/* Fields — the scrolling region when the window hits its max height */}
        <div className="flex-1 min-h-0 overflow-y-auto px-4 py-3 space-y-3">
          {/* From — two or more mailboxes (EM-T8c, D-EM-20) */}
          <FromRow
            accounts={accounts}
            value={fromId}
            defaultValue={accountId}
            onChange={(id) => void changeFrom(id)}
            warning={warning}
            authErrors={authErrors}
          />

          {/* To */}
          <div className="flex items-center gap-2">
            <span className="text-xs text-muted-foreground w-8 flex-shrink-0">To:</span>
            <RecipientInput
              value={to}
              onChange={(v) => { dirty.current = true; setTo(v); }}
              readOnly={sending}
              accountId={fromId}
              ariaLabel="To recipients"
              placeholder="Email address..."
              className="w-full bg-transparent text-sm text-foreground placeholder:text-muted-foreground outline-none"
            />
          </div>

          {/* Cc */}
          <div className="flex items-center gap-2">
            <span className="text-xs text-muted-foreground w-8 flex-shrink-0">Cc:</span>
            <RecipientInput
              value={cc}
              onChange={(v) => { dirty.current = true; setCc(v); }}
              readOnly={sending}
              accountId={fromId}
              ariaLabel="Cc recipients"
              placeholder="Cc..."
              className="w-full bg-transparent text-sm text-foreground placeholder:text-muted-foreground outline-none"
            />
          </div>

          {/* Subject */}
          <div className="flex items-center gap-2 border-t border-border pt-3">
            <span className="text-xs text-muted-foreground w-8 flex-shrink-0">Subj:</span>
            <input
              type="text"
              value={subject}
              onChange={(e) => { dirty.current = true; setSubject(e.target.value); }}
              readOnly={sending}
              placeholder="Subject..."
              className="flex-1 bg-transparent text-sm text-foreground placeholder:text-muted-foreground outline-none"
            />
          </div>

          {/* Body */}
          <div className="border-t border-border pt-3">
            <textarea
              value={body}
              onChange={(e) => { dirty.current = true; setBody(e.target.value); }}
              readOnly={sending}
              onPaste={drop.onPaste}
              placeholder="Write your message..."
              rows={12}
              autoFocus
              className="w-full bg-transparent text-sm text-foreground placeholder:text-muted-foreground outline-none resize-none leading-relaxed"
            />
          </div>

          {/* Quoted trailing email — collapsed, read-only (reattached on send) */}
          <ComposerQuote quote={quote || ""} className="pb-1" />

          {/* Attachment chips */}
          {(attachments.length > 0 || artifacts.length > 0) && (
            <div className="border-t border-border pt-2 flex flex-wrap gap-1.5">
              {attachments.map((a, i) => (
                <span
                  key={`f-${i}`}
                  className="inline-flex items-center gap-1 text-[10px] px-2 py-1 rounded-md border border-border bg-secondary text-muted-foreground"
                >
                  <Icon name="Paperclip" size={10} />
                  <span className="truncate max-w-[160px]" title={a.filename}>{a.filename}</span>
                  <button
                    onClick={() => { if (!filesLocked()) setAttachments((prev) => prev.filter((_, j) => j !== i)); }}
                    disabled={sending}
                    className="enabled:hover:text-foreground disabled:opacity-50 disabled:cursor-not-allowed"
                    title="Remove attachment"
                  >
                    <Icon name="X" size={10} />
                  </button>
                </span>
              ))}
              {artifacts.map((a, i) => (
                <span
                  key={`a-${i}`}
                  className="inline-flex items-center gap-1 text-[10px] px-2 py-1 rounded-md border border-primary/40 bg-primary/5 text-primary"
                  title={a.path}
                >
                  <Icon name="Paperclip" size={10} />
                  <span className="truncate max-w-[160px]">{a.name || a.path}</span>
                  <button
                    onClick={() => { if (!filesLocked()) setArtifacts((prev) => prev.filter((_, j) => j !== i)); }}
                    disabled={sending}
                    className="enabled:hover:text-foreground disabled:opacity-50 disabled:cursor-not-allowed"
                    title="Remove attachment"
                  >
                    <Icon name="X" size={10} />
                  </button>
                </span>
              ))}
            </div>
          )}
        </div>

        {/* AI draft/improve bar */}
        {aiOpen && (
          <DraftAssistant
            instruction={aiInstruction}
            onInstruction={setAiInstruction}
            busy={ai.busy}
            hasText={stripSignature(body, sigForms).trim().length > 0}
            hasDraft={ai.hasDraft}
            steps={ai.steps}
            thinking={ai.thinking}
            revisions={ai.revisions}
            activeRevision={ai.activeRevision}
            elapsedMs={ai.elapsedMs}
            notice={ai.notice}
            onStop={ai.stop}
            onRun={runAi}
            onRestore={(id) => ai.restore(id, splitQuotedText(body).quoted)}
            onClose={() => setAiOpen(false)}
          />
        )}

        <DraftFilesNote
          draft={continued} provider={fromAccount?.provider} hadFile={hadFile}
          attachments={attachments} artifacts={artifacts} className="shrink-0 px-4 pb-2"
        />
        {!sending && <PasteRefChip attachedPaths={artifacts.map((a) => a.path)} onPaste={attachRef} className="shrink-0 px-4 pb-2" />}
        {/* Footer. The line wraps inside its own width (M11). When the row has no
            room, the buttons take a second line, so Send stays on a phone screen. */}
        <div className="shrink-0 px-4 py-3 border-t border-border flex flex-wrap items-center justify-between gap-2">
          <div className="min-w-0 flex-1 basis-40 [overflow-wrap:anywhere]">
            {sendError ? (
              <span role="alert" className="text-[10px] text-destructive">{sendError}</span>
            ) : draftStatus === "saving" ? (
              <span className="text-[10px] text-muted-foreground">Saving draft…</span>
            ) : draftStatus === "saved" ? (
              <span className="text-[10px] text-muted-foreground">Draft saved to Drafts</span>
            ) : saveFailure ? (
              <span className="text-[10px] text-destructive">{saveFailure}</span>
            ) : (
              <span className="text-[10px] text-muted-foreground">
                {fromAccount
                  ? `From ${mailboxLabel(fromAccount)} · ${fromAccount.emailAddress}`
                  : "Sent from your connected email account"}
              </span>
            )}
          </div>
          <div className="ml-auto flex flex-wrap items-center justify-end gap-2">
            <AiButton active={aiOpen} onClick={() => setAiOpen((v) => !v)} />
            <label
              className={`px-2 py-1.5 text-xs rounded-md text-muted-foreground transition-colors flex items-center ${sending ? "opacity-50 cursor-not-allowed" : "hover:text-foreground hover:bg-secondary cursor-pointer"}`}
              title={sending ? "Sending…" : "Attach files"}
            >
              <Icon name="Paperclip" size={14} />
              <input
                type="file"
                multiple
                disabled={sending}
                className="hidden"
                onChange={(e) => { void addFiles(e.target.files); e.target.value = ""; }}
              />
            </label>
            <ArtifactAttachPicker
              exclude={artifacts.map((a) => a.path)}
              disabled={sending}
              onPick={(ref) => {
                if (filesLocked()) return;
                setArtifacts((prev) => (prev.some((a) => a.path === ref.path) ? prev : [...prev, ref]));
              }}
            />
            <Button variant="ghost" size="none" radius="keep" layout="" onClick={() => void discardDraft()} disabled={sending} className="px-3 py-1.5 text-xs rounded-md">
              Discard
            </Button>
            <Button size="none" radius="keep" layout="flex items-center" onClick={handleSend} disabled={sending || !to.trim()} className="px-4 py-1.5 text-xs rounded-md gap-1.5">
              {sending && <Icon name="Loader2" size={12} className="animate-spin" />}
              {sending ? "Sending…" : "Send"}
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}
