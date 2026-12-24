/**
 * Task 5284 ("Send to me", AP-16, `waiting_on_me.md`). The "To" line of a
 * question that names nobody, on the Everyone tab of Questions.
 *
 * Reading this as: one small line of the question card, under "asked". It
 * uses the shared `Button`, as the rest of the card does, and it adds no
 * colour of its own.
 *
 * Three states. At rest it says "No one named" with a "Send to me" button.
 * While the send works, the button shows its busy state and takes no click.
 * After the send, the line says "To you". The server decides each refusal,
 * and the list draws its one line under the card.
 *
 * Fence: `sendToMeLine.test.ts`.
 */
import Button from "@/components/ui/Button";

import { NO_ONE_NAMED, SEND_TO_ME, SENT_TO_ME } from "../lib/agentQuestions";

export interface SendToMeLineProps {
  /** The send of this row worked. */
  sent: boolean;
  /** The send of this row works now. */
  busy: boolean;
  /** Another write of the list works now. */
  disabled?: boolean;
  onSend: () => void;
}

export function SendToMeLine({ sent, busy, disabled = false, onSend }: SendToMeLineProps) {
  if (sent) {
    return (
      <p className="text-[11px] text-muted-foreground" data-question-to="" data-question-sent="">
        {SENT_TO_ME}
      </p>
    );
  }
  return (
    <div className="mt-0.5 flex flex-wrap items-center gap-2" data-question-no-decider="">
      <p className="text-[11px] text-muted-foreground" data-question-to="">
        {NO_ONE_NAMED}
      </p>
      <Button
        size="sm"
        variant="secondary"
        icon="UserCheck"
        loading={busy}
        disabled={busy || disabled}
        aria-busy={busy || undefined}
        data-question-send-to-me=""
        onClick={onSend}
      >
        {SEND_TO_ME}
      </Button>
    </div>
  );
}
