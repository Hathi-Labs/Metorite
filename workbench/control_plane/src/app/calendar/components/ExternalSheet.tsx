"use client";

/**
 * The sheet of an external event (CE-5a, `calendar_events_reminders.md` §6.3).
 * The provider holds the event: no edit and no delete here, and one link goes
 * to it. With `CALENDAR_RSVP_ORGS` on, an Outlook meeting also takes my answer
 * (CE-19), and a Google meeting names where to answer it. A mailed invite takes my
 * answer as one reply mail, after a confirm that names the address (CE-19b).
 *
 * MEET-3: my own meeting that Metorite sent offers Change and Cancel meeting. The cancel asks a
 * confirm that names who gets mail ("Cancel and tell 3 people") before anything goes.
 */
import { useState } from "react";

import Button from "@/components/ui/Button";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import Modal from "@/components/ui/Modal";

import { ANSWERS, answerMeeting, replyToInvite, type Answer } from "../lib/answerMeeting";
import { sheetFacts, type ExternalView, type SheetFacts } from "../lib/externalEntries";
import { canCancel, canChange, cancelConfirm } from "../lib/meetingChange";
import { AnswerButtons } from "./AnswerButtons";
import { MeetingActions } from "./MeetingActions";

export const replyNote = (to: string) => `Your answer goes by mail to ${to}.`;

export const replyBody = (label: string, to: string) =>
  `One mail with your answer, "${label}", goes from your mailbox to ${to}. You cannot take it back.`;

export const DECLINE_BODY =
  "The organizer gets your answer when they asked for one. Outlook usually removes a declined meeting from your calendar.";

/** The body of the sheet, with no state, so a test can draw it. */
export function SheetBody({
  facts: f,
  current,
  busy,
  error,
  onAnswer,
}: {
  facts: SheetFacts;
  current: Answer | null;
  busy: boolean;
  error: string | null;
  onAnswer: (answer: Answer) => void;
}) {
  return (
    <div className="flex min-h-0 flex-col gap-3 overflow-y-auto p-3 text-sm">
      <p className="text-foreground">{f.when}</p>
      {f.zone && <p className="text-xs text-muted-foreground">Time zone: {f.zone}</p>}
      {f.location && <p className="text-foreground">{f.location}</p>}
      {f.note && <p className="text-xs text-muted-foreground">{f.note}</p>}
      {f.answerHere && <AnswerButtons current={current} busy={busy} error={error} onAnswer={onAnswer} />}
      {f.replyTo && (
        <AnswerButtons current={current} busy={busy} error={error} onAnswer={onAnswer} note={replyNote(f.replyTo)} />
      )}
      {f.joinHost && <p className="break-all text-xs text-muted-foreground">Call link: {f.joinHost}</p>}
      <div className="flex flex-wrap items-center justify-end gap-2">
        {f.joinUrl && (
          <Button variant="secondary" size="sm" href={f.joinUrl} target="_blank" rel="noopener noreferrer">
            Join
          </Button>
        )}
        {f.openUrl && (
          <Button
            variant={f.answerHere ? "secondary" : "primary"}
            size="sm"
            href={f.openUrl}
            target="_blank"
            rel="noopener noreferrer"
          >
            {f.openLabel}
          </Button>
        )}
      </div>
    </div>
  );
}

export function ExternalSheet({
  entry,
  zone,
  onClose,
  onAnswered,
  onCopy,
  onRetry,
  onChange,
  onCancelMeeting,
}: {
  entry: ExternalView;
  /** MEET-3: open the change window of my sent meeting. */
  onChange?: (view: ExternalView) => void;
  /** MEET-3: the member confirmed the cancel. */
  onCancelMeeting?: (view: ExternalView) => void;
  /** The call link of a meeting that Metorite sent (MEET-2). */
  onCopy?: (url: string) => void;
  onRetry?: (id: string) => void;
  zone: string;
  onClose: () => void;
  /** Read the events again after an answer. */
  onAnswered?: () => void;
}) {
  const f = sheetFacts(entry, zone);
  const [sent, setSent] = useState<{ id: string; answer: Answer } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  /** The answer that waits for a confirm. */
  const [confirming, setConfirming] = useState<Answer | null>(null);
  const current = sent?.id === entry.id ? sent.answer : entry.myAnswer;
  const [cancelling, setCancelling] = useState(false);

  async function send(answer: Answer) {
    setBusy(true);
    setError(null);
    const out = f.replyTo
      ? await replyToInvite(entry.id, answer, f.replyTo)
      : await answerMeeting(entry.id, answer);
    setBusy(false);
    setConfirming(null);
    if (out.kind === "ok") setSent({ id: entry.id, answer });
    else setError(out.message);
    // Also after a failure: the answer may have gone, and a read shows the truth.
    onAnswered?.();
  }

  if (cancelling && onCancelMeeting) {
    const words = cancelConfirm(entry);
    return (
      <ConfirmDialog
        open
        title={words.title}
        subject={words.subject}
        body={words.body}
        confirmLabel={words.confirmLabel}
        cancelLabel={words.cancelLabel}
        confirmVariant="destructive"
        defaultFocus="cancel"
        onConfirm={() => {
          setCancelling(false);
          onCancelMeeting(entry);
        }}
        onCancel={() => setCancelling(false)}
      />
    );
  }

  if (confirming) {
    const label = ANSWERS.find((a) => a.value === confirming)?.label ?? "";
    return (
      <ConfirmDialog
        open
        title={f.replyTo ? "Send your answer?" : "Decline this meeting?"}
        subject={f.title}
        body={f.replyTo ? replyBody(label, f.replyTo) : DECLINE_BODY}
        confirmLabel={f.replyTo ? "Send" : "Decline"}
        icon={f.replyTo ? "Send" : undefined}
        confirmVariant={f.replyTo ? "primary" : "destructive"}
        defaultFocus={f.replyTo ? "cancel" : undefined}
        busy={busy}
        onConfirm={() => void send(confirming)}
        onCancel={() => setConfirming(null)}
      />
    );
  }
  return (
    <Modal open onClose={onClose} size="sm" icon="CalendarClock" title={f.title} description={f.source}>
      <SheetBody
        // After my answer, the old "not accepted yet" line would contradict the button.
        facts={sent?.id === entry.id ? { ...f, note: null } : f}
        current={current}
        busy={busy}
        error={error}
        onAnswer={(a) => {
          if (a === current) return;
          // A mail goes only after a confirm. Outlook confirms a decline only.
          if (f.replyTo || a === "declined") setConfirming(a);
          else void send(a);
        }}
      />
      {entry.meeting && (
        <div className="px-3 pb-3">
          <MeetingActions view={entry} showJoin={false} onCopy={(u) => onCopy?.(u)} onRetry={(id) => onRetry?.(id)} />
          {((onChange && canChange(entry)) || (onCancelMeeting && canCancel(entry))) && (
            <div className="flex flex-wrap justify-end gap-2 pt-2">
              {onCancelMeeting && canCancel(entry) && (
                <Button variant="secondary" size="sm" onClick={() => setCancelling(true)}>
                  Cancel meeting
                </Button>
              )}
              {onChange && canChange(entry) && (
                <Button variant="primary" size="sm" onClick={() => onChange(entry)}>
                  Change
                </Button>
              )}
            </div>
          )}
        </div>
      )}
    </Modal>
  );
}
