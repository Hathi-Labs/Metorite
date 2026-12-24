"use client";

/** Accept, Maybe and Decline of one synced Outlook meeting (CE-19). */
import Button from "@/components/ui/Button";

import { ANSWERS, type Answer } from "../lib/answerMeeting";

export const ANSWER_NOTE =
  "This answers this date only. The organizer gets a reply when they asked for one.";

export function AnswerButtons({
  current,
  busy,
  error,
  onAnswer,
  note = ANSWER_NOTE,
}: {
  current: Answer | null;
  busy: boolean;
  error: string | null;
  onAnswer: (answer: Answer) => void;
  note?: string;
}) {
  return (
    <div className="flex flex-col gap-1.5">
      <div role="group" aria-label="Your answer" className="flex flex-wrap items-center gap-2">
        {ANSWERS.map((a) => (
          <Button
            key={a.value}
            variant={current === a.value ? "primary" : "secondary"}
            size="sm"
            aria-pressed={current === a.value}
            disabled={busy}
            onClick={() => onAnswer(a.value)}
          >
            {a.label}
          </Button>
        ))}
      </div>
      <p className="break-words text-xs text-muted-foreground [overflow-wrap:anywhere]">{note}</p>
      {error && (
        <p role="alert" className="text-xs text-destructive">
          {error}
        </p>
      )}
    </div>
  );
}
