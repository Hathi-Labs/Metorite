"use client";

/**
 * The answer part of an agent question — ONE component (WS-55 EA-18b,
 * `external_agent_access.md` §12.8).
 *
 * It was the middle of `AgentRunPanel`. Now the run panel and the Questions
 * list both render it, and neither keeps a copy. It draws one of five things
 * for one open or answered question:
 *
 * - the chat's question card (`ElicitationCard`), with the agent's options in
 *   the order it sent them, a "recommended" mark, check boxes for
 *   `allow_multiple`, and a free-text field;
 * - for a typed archive request, the server's two options and no free text,
 *   for the run's member. Approve and Decline go to `onDecision`, and the host
 *   sends them to `archive-approval`, never to `/activities`;
 * - the same request as a read-only block, with "Waiting for <name>", for
 *   everybody else, and its expired state;
 * - a read-only question with the line "Only <name>, the creator of the
 *   task, its assignees, or an owner, admin or manager can answer this"
 *   (`readOnlyLine`), for a reader the server says may not answer
 *   (`canAnswer` false). SW-121e2: when the server says nobody can answer
 *   (`addresseeGone`), the line is "<name> can no longer open this task. The
 *   agent must ask again." (`addresseeGoneLine`) in place of that sentence;
 * - after the answer, one line: "Answered by <name>: <labels>".
 *
 * CIV-14b (`external_agent_access.md` §12.9). An open question draws the
 * images that the agent put on it, above the card, as small pictures from the
 * cookie serve route (`AgentImageStrip`). A click opens one at full size. The
 * read-only question draws them too. The answered line and an archive request
 * draw none.
 *
 * ⚠️ **It decides no rule.** `canAnswer` is the server's (`can_answer`, from
 * `may_answer_run`). `kind` is the server's too. The host owns the writes, the
 * busy flag and the error line.
 *
 * Fence: `agentQuestionCard.test.ts`.
 */

import Icon from "@/components/Icon";
import ElicitationCard from "@/components/ElicitationCard";
import Button from "@/components/ui/Button";
import type { ElicitationAnswers } from "@/lib/elicitationAnswer";

import {
  ARCHIVE_CARD_TITLE,
  ARCHIVE_EXPIRED_HINT,
  ARCHIVE_EXPIRED_TEXT,
  ARCHIVE_HINT,
  type AgentActivity,
  type AgentRun,
  type ArchiveDecision,
  activityImages,
  answeredLine,
  archiveCardQuestion,
  archiveDecisionOf,
  archiveExpired,
  archiveRequestOf,
  archiveWaitingText,
  cardQuestion,
  firstName,
} from "../lib/agentRuns";
import { STAND_INS_COPY } from "../lib/answerStandIns";
import { addresseeGoneLine, readOnlyLine } from "../lib/agentQuestions";
import { MarkdownBody } from "@/components/MarkdownMessage";
import { AgentImageStrip } from "./AgentImageStrip";

/** The line beside the card's Submit. The chat's own line names "the assistant". */
export const AGENT_SUBMIT_HINT = "The agent reads your answer at its next step.";

export interface AgentQuestionCardProps {
  /** The question: an `elicitation` activity. */
  elicitation: AgentActivity;
  /** The run it belongs to. Only the member's address is read. */
  run: Pick<AgentRun, "member_email">;
  /** The client's name, for the fallback words of a request. */
  clientLabel: string;
  /** The prompt that answered it, if any. The card then draws one line. */
  answer?: AgentActivity | null;
  /** True while the question waits for an answer. */
  open: boolean;
  /** The server's `can_answer`. An absent flag means the old rule, so true. */
  canAnswer?: boolean;
  /** The reader is the run's member: the one person who approves a typed request. */
  archiveMine: boolean;
  /**
   * `question.kind` of a list row. The panel leaves it out, and the card
   * reads the request off the activity. The list sends the server's word.
   */
  kind?: "question" | "archive_request";
  /**
   * The host may force the expired state. A list row carries its expiry in
   * `question.expires_at`, so the card reads it off the activity. The server
   * still refuses a late decision.
   */
  expired?: boolean;
  /** The host bumps this after a failed send. The input stays and Submit works again. */
  retryToken?: number;
  busy?: boolean;
  personLabels?: ReadonlyMap<string, string>;
  /**
   * FORGE-W5. The agent block already has a head, so a plain question draws
   * with no frame and no "Question" title, and a tap on a single-choice option
   * sends it. Only an open question of the non-archive kind reads it.
   */
  plain?: boolean;
  /** An option or free-text answer to a question. */
  onAnswer: (answers: ElicitationAnswers) => void;
  /** Approve or Decline of a typed archive request. */
  onDecision: (decision: ArchiveDecision) => void;
  /**
   * SW-121b. Given only to the addressee of an open question, with the flag on.
   * It draws one text button, "Let an admin answer for me", under the card.
   * The host opens the panel with `via` `card`.
   */
  onStandIn?: () => void;
  /**
   * SW-121e2. The name of the person that the question is for, when the
   * server says nobody can answer it (`open_elicitation.addressee_gone`).
   * The card then draws the question read-only, with `addresseeGoneLine` in
   * place of `readOnlyLine`. Absent or null: as before.
   */
  addresseeGone?: string | null;
}

export function AgentQuestionCard({ onStandIn, ...props }: AgentQuestionCardProps) {
  // SW-121e3: nobody can answer a gone question, so no one answers for it.
  const shown = Boolean(onStandIn) && !props.answer && props.open && props.addresseeGone == null;
  // ⚠️ The same tree with and without the button. `onStandIn` arrives after the
  // stand-in read, and a new element type above the card would mount it again
  // and erase an answer that the member types.
  return (
    <>
      <AgentQuestionCardBody {...props} />
      {shown ? (
        <Button variant="text" size="none" icon="UserPlus" className="mt-1.5 gap-1.5 text-xs font-normal" data-stand-in-card-action="" onClick={onStandIn}>
          {STAND_INS_COPY.cardAction}
        </Button>
      ) : null}
    </>
  );
}

function AgentQuestionCardBody({
  elicitation,
  run,
  clientLabel,
  answer = null,
  open,
  canAnswer = true,
  archiveMine,
  kind,
  expired,
  retryToken,
  busy = false,
  personLabels,
  onAnswer,
  onDecision,
  plain = false,
  addresseeGone = null,
}: AgentQuestionCardProps) {
  const request = archiveRequestOf(elicitation);
  const archive = kind ? kind === "archive_request" : request !== null;
  const stale = archive && (expired ?? (request ? archiveExpired(request) : false));

  if (answer) {
    return (
      <p
        data-agent-answered=""
        className="flex items-start gap-1.5 text-xs text-muted-foreground"
      >
        <Icon name="CircleCheck" size={12} className="mt-0.5 shrink-0" aria-hidden />
        <span className="min-w-0 break-words">
          <MarkdownBody content={answeredLine(answer, elicitation, personLabels)} inline />
        </span>
      </p>
    );
  }
  if (!open) return null;

  if (!archive) {
    const images = activityImages(elicitation);
    const gone = addresseeGone !== null;
    if (!canAnswer || gone) {
      const who = firstName(run.member_email, personLabels) || "The member of this run";
      return (
        <div
          data-agent-question="readonly"
          className="space-y-1 rounded-md border border-border p-2 text-xs"
        >
          <div className="min-w-0 whitespace-pre-wrap break-words text-foreground">
            <MarkdownBody content={elicitation.content.body?.trim() || "The agent asks a question."} inline />
          </div>
          <AgentImageStrip images={images} agentLabel={clientLabel} />
          <p
            className="text-muted-foreground"
            data-agent-question-readonly=""
            data-agent-question-gone={gone ? "" : undefined}
          >
            {gone ? addresseeGoneLine(addresseeGone) : readOnlyLine(who)}
          </p>
        </div>
      );
    }
    const card = (
      <ElicitationCard
        id={`agent-run:${elicitation.id}`}
        questions={[cardQuestion(elicitation)]}
        onSubmit={onAnswer}
        disabled={busy}
        hint={AGENT_SUBMIT_HINT}
        retryToken={retryToken}
        plain={plain}
      />
    );
    if (images.length === 0) return card;
    return (
      <div className="space-y-1.5" data-agent-question-images="">
        <AgentImageStrip images={images} agentLabel={clientLabel} />
        {card}
      </div>
    );
  }

  if (stale) {
    return (
      <div data-archive-request="expired" className="space-y-1.5 text-xs">
        <p className="flex items-start gap-1.5 text-muted-foreground">
          <Icon name="Clock" size={12} className="mt-0.5 shrink-0" aria-hidden />
          <span className="min-w-0 break-words">{ARCHIVE_EXPIRED_TEXT}</span>
        </p>
        {archiveMine ? (
          <div className="flex flex-wrap items-center gap-2">
            <Button
              size="sm"
              variant="secondary"
              icon="X"
              disabled={busy}
              data-archive-decline=""
              onClick={() => onDecision("decline")}
            >
              Decline
            </Button>
            <span className="text-[10px] text-muted-foreground">{ARCHIVE_EXPIRED_HINT}</span>
          </div>
        ) : null}
      </div>
    );
  }

  if (archiveMine) {
    return (
      <div data-archive-request="mine">
        <ElicitationCard
          id={`agent-run:${elicitation.id}`}
          questions={[archiveCardQuestion(elicitation)]}
          onSubmit={(answers) => {
            const decision = archiveDecisionOf(elicitation, answers);
            if (decision) onDecision(decision);
          }}
          disabled={busy}
          hint={ARCHIVE_HINT}
          title={ARCHIVE_CARD_TITLE}
          retryToken={retryToken}
        />
      </div>
    );
  }

  // Every other member reads the request and who must answer it.
  return (
    <div
      data-archive-request="waiting"
      className="space-y-1 rounded-md border border-border p-2 text-xs"
    >
      <p className="flex items-start gap-1.5 text-foreground">
        <Icon name="Archive" size={12} className="mt-0.5 shrink-0" aria-hidden />
        <span className="min-w-0 whitespace-pre-wrap break-words">
          <MarkdownBody
            content={elicitation.content.body?.trim() || `${clientLabel} asks to archive this task.`}
            inline
          />
        </span>
      </p>
      <p className="text-muted-foreground" data-archive-waiting="">
        {archiveWaitingText(run, personLabels)}
      </p>
    </div>
  );
}
