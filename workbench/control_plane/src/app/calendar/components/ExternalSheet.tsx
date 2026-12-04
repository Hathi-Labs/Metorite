"use client";

/**
 * The sheet of an external event (CE-5a, `calendar_events_reminders.md` §6.3).
 * The provider holds the event: no edit and no delete here, and one link goes
 * to it. With `CALENDAR_RSVP_ORGS` on, an Outlook meeting also takes my answer
 * (CE-19), and a Google meeting names where to answer it.
 */
import { useState } from "react";

import Button from "@/components/ui/Button";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import Modal from "@/components/ui/Modal";

import { answerMeeting, type Answer } from "../lib/answerMeeting";
import { sheetFacts, type ExternalView, type SheetFacts } from "../lib/externalEntries";
import { AnswerButtons } from "./AnswerButtons";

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
}: {
  entry: ExternalView;
  zone: string;
  onClose: () => void;
  /** Read the events again after an answer. */
  onAnswered?: () => void;
}) {
  const f = sheetFacts(entry, zone);
  const [sent, setSent] = useState<{ id: string; answer: Answer } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);
  const current = sent?.id === entry.id ? sent.answer : entry.myAnswer;

  async function send(answer: Answer) {
    setBusy(true);
    setError(null);
    const out = await answerMeeting(entry.id, answer);
    setBusy(false);
    setConfirming(false);
    if (out.kind === "ok") setSent({ id: entry.id, answer });
    else setError(out.message);
    // Also after a failure: the answer may have gone, and a read shows the truth.
    onAnswered?.();
  }

  if (confirming) {
    return (
      <ConfirmDialog
        open
        title="Decline this meeting?"
        subject={f.title}
        body={DECLINE_BODY}
        confirmLabel="Decline"
        confirmVariant="destructive"
        busy={busy}
        onConfirm={() => void send("declined")}
        onCancel={() => setConfirming(false)}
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
          if (a === "declined") setConfirming(true);
          else void send(a);
        }}
      />
    </Modal>
  );
}
