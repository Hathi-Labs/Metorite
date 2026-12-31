"use client";

/**
 * ElicitationCard — the question card of `ask_questions` and `ask_user`.
 *
 * The agent calls `ask_questions` (or the Copilot SDK's `ask_user`), and the
 * run parks on the member's answer. This card draws the questions in the
 * chat, and Submit sends the answer (`lib/elicitationAnswer.ts` holds its
 * wire shape).
 *
 * ## One look with the other chat cards (owner report, 2026-10-13)
 *
 * The owner said the card looked "out of place compared to the other AGUI
 * cards". It had a tall tinted header with a 💬 emoji, a title that was a
 * fragment of the question, large rounded option pills, a yellow star badge
 * and a large footer. Now it is a chat card like the receipts:
 *
 * - It draws through `RollupCard` with `header="own"`. Its title row is
 *   `RollupHeader`, with an icon from the app set and a short label
 *   ("Question", "2 questions"), never a part of the question.
 * - It waits on the member, so it is `pending`: no toggle, no fold. Once it
 *   is answered (`answered`), it draws "Answered" and the answer on its
 *   title row, and it may fold like any older card.
 * - The question is in the body, whole. The server cuts a long text at a
 *   word, with an ellipsis (`acb_skills.ask_tools.clip_words`), and this
 *   card shows what came. It never cuts the text again.
 * - Each option is one dense row: the shared `Button`, its `selected` pair,
 *   and a circle (one choice) or a box (many) from the icon set.
 * - `RecommendedBadge` is the one mark of a recommended option.
 * - Submit is the shared primary `Button`. It is disabled only while a
 *   question that is not optional has no answer.
 *
 * ## Never stuck without a reason (owner report, 2026-10-17)
 *
 * The owner picked an option on a card of two questions and could not
 * submit. The pick did count. The first question was a text question with
 * no answer, and nothing on the card said that it blocked Submit. Now:
 *
 * - The line beside Submit names each question that blocks it
 *   (`submitBlockedReason`), and Submit points at that line through
 *   `aria-describedby`.
 * - Once the member answers one question, each question that still blocks
 *   Submit shows "Needs an answer".
 * - A question with `required: false` never blocks Submit, and it shows
 *   "Optional".
 *
 * ## Not now (owner request, 2026-10-18)
 *
 * The member may decline the card. "Not now" beside Submit, and the X in
 * the title row, send the decline (`lib/declineAnswer.ts`), and the run goes
 * on without an answer. The card then locks, and its title row reads "Not
 * answered · You can ask again later." It never draws as an error. Submit
 * and Not now share one gate (`cardExit`), so only the first one fires. The
 * controls come from `components/NotNow.tsx`, the one control of every card
 * that parks a run. A card with no `onDecline` draws neither.
 *
 * A question, a header and an option draw through `GenUiText`, so a «mark»
 * never reaches the member (AGENTS.md rule 4).
 *
 * Fences: `src/components/elicitationCard.test.ts`,
 * `src/lib/elicitationAnswer.test.ts`, `src/lib/chatCardConformance.test.ts`,
 * `e2e/genui-option-picker.spec.ts` and `e2e/task-question-phone.spec.ts`.
 */

import { useCallback, useEffect, useId, useRef, useState } from "react";

import GenUiText from "@/components/GenUiText";
import Icon from "@/components/Icon";
import { NotNowButton, NotNowClose } from "@/components/NotNow";
import RecommendedBadge from "@/components/RecommendedBadge";
import RollupCard, { RollupBody, RollupHeader } from "@/components/RollupCard";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import { CARD_FRAME_CLASS } from "@/components/ui/Collapsible";
import Input, { Textarea } from "@/components/ui/Input";
import { cardExit, DECLINED_TITLE, declinedNoteFor } from "@/lib/declineAnswer";
import { plainTitle } from "@/lib/fencedText";
import {
  IF_YOU_SKIP,
  collectAnswers,
  isAnswered as hasAnswer,
  statedDefault,
  submitBlockedReason,
  unansweredQuestions,
  type ElicitationAnswers,
  type ElicitationQuestion,
} from "@/lib/elicitationAnswer";

export type { ElicitationAnswers, ElicitationOption, ElicitationQuestion } from "@/lib/elicitationAnswer";

/** The icon of a question card, from the app's one icon set. */
export const QUESTION_ICON = "MessageCircleQuestion";
/** The icon of an answered question card. */
export const ANSWERED_ICON = "CircleCheck";
/** The title of an answered card. The answer follows it on the row. */
export const ANSWERED_TITLE = "Answered";
/** The icon of a declined card ("Not now"). */
export const DECLINED_ICON = "CircleMinus";
/** The line beside Submit. ASK-2 (task 5888): the chat draws none, because
 *  the message box already says "Answering: …". A host may pass its own. */
export const SUBMIT_HINT = "";
/** One option row: dense with a mouse, and the tap height of a Button on a phone. */
const OPTION_ROW = "-mx-1.5 gap-2 px-1.5 py-1 text-left text-xs glass:pointer-coarse:min-h-10 glass:pointer-coarse:py-2.5";
/**
 * One choice of the plain card (task 6980). In the glass look the shared Button
 * never wraps its label and has a fixed height, so a long choice ran past the
 * card and the phone's screen. Here the label wraps, a word with no space
 * breaks, and the pill grows. One line keeps the Button's height. The fixed
 * corner keeps the ends of many lines clear of the curve.
 */
const PLAIN_OPTION =
  "max-w-full text-left [overflow-wrap:anywhere] glass:h-auto! glass:min-h-7 glass:whitespace-normal! glass:py-1! glass:pointer-coarse:min-h-10 glass:pointer-coarse:py-2! glass:[--button-radius:20px]!";
/** ASK-2: the last option of a card with options. It opens one text line. */
export const SOMETHING_ELSE = "Something else…";

/**
 * ASK-2: one tap answers a card of ONE question with ONE choice. A card with
 * several choices, several questions, or a CRM question (its pick saves a
 * rule) keeps Submit. Pure, so the node-env vitest holds it.
 */
export function oneTapCard(questions: readonly ElicitationQuestion[]): boolean {
  if (questions.length !== 1) return false;
  const q = questions[0];
  return !!q.options && q.options.length > 0 && !q.multiSelect && !q.crm_question;
}
/** The mark of a question that still blocks Submit. */
export const NEEDS_ANSWER = "Needs an answer";
/** The mark of a question the member may skip (`required: false`). */
export const OPTIONAL_MARK = "Optional";

/** The card's short title. Never a part of the question. */
export function questionsTitle(count: number): string {
  return count === 1 ? "Question" : `${count} questions`;
}

interface ElicitationCardProps {
  questions: ElicitationQuestion[];
  onSubmit: (answers: ElicitationAnswers) => void;
  disabled?: boolean;
  /**
   * The card got its answer: the one line to show (`answerSummary`). The
   * card then takes no click, draws no Submit, and may fold.
   */
  answered?: string;
  /**
   * The member's "Not now". With it, the card draws "Not now" beside
   * Submit and an X in its title row. A card with no handler has neither.
   */
  onDecline?: () => void;
  /** The member declined the card: it locks and reads "Not answered". */
  declined?: boolean;
  /** The roll-up's id: stable for the card's life (its request id). */
  id?: string;
  /**
   * The line beside Submit. The chat's default names "the assistant". The
   * agent run panel of a task (EA-12c) names the outside agent.
   */
  hint?: string;
  /**
   * The short title of an open card, in place of "Question". The agent run
   * panel names an archive request this way (WS-55 EA-6g). An answered card
   * still reads "Answered".
   */
  title?: string;
  /**
   * The host bumps this after a failed send of THIS card's answer. The card
   * then makes a new exit gate, so Submit works again. The typed text and the
   * picks stay: the card does not remount.
   */
  retryToken?: number;
  /**
   * The picks and typed text that a card starts with (task 5538). An answered
   * card that mounts again shows what the member sent.
   */
  initial?: ElicitationAnswers;
  /**
   * FORGE-W5. The card inside a host that already has a head, such as the
   * agent block: no frame, no "Question" title, no second box. With ONE question,
   * a tap on an option of a single-choice question sends it at once. A
   * many-choice question keeps Submit. Any other card ignores this flag.
   */
  plain?: boolean;
  /**
   * ASK-1 (task 5887): the card's picks and typed text as they change. The
   * chat sends them with words that the member writes in the message box.
   */
  onPicksChange?: (answers: ElicitationAnswers) => void;
  /** ASK-2: the chat sends a one-choice card on the tap. Other hosts keep Submit. */
  tapToAnswer?: boolean;
}

export default function ElicitationCard({
  questions,
  onSubmit,
  disabled = false,
  answered,
  onDecline,
  declined = false,
  id,
  hint = SUBMIT_HINT,
  title: openTitle,
  retryToken = 0,
  initial,
  plain = false,
  onPicksChange,
  tapToAnswer = false,
}: ElicitationCardProps) {
  const [answers, setAnswers] = useState<ElicitationAnswers>(() => initial ?? {});
  const [freeformTexts, setFreeformTexts] = useState<Record<string, string>>(() =>
    Object.fromEntries(Object.entries(initial ?? {}).flatMap(([h, v]) => (v.freeform ? [[h, v.freeform]] : []))));
  const uid = useId();
  const isAnswered = answered !== undefined;
  // Answered or declined: the card waits no more.
  const closed = isAnswered || declined;
  const locked = disabled || closed;
  // Submit and Not now: only the first one fires (`cardExit`). A card the
  // chat opens again after a failed send (a retry) gets a fresh gate.
  const exit = useRef(cardExit());
  useEffect(() => {
    if (!closed) exit.current = cardExit();
  }, [closed, retryToken]);

  const toggleOption = useCallback(
    (header: string, label: string, multi: boolean) => {
      if (locked) return;
      setAnswers((prev) => {
        const cur = prev[header]?.selected ?? [];
        let next: string[];
        if (multi) {
          next = cur.includes(label) ? cur.filter((l) => l !== label) : [...cur, label];
        } else {
          next = cur.includes(label) ? [] : [label];
        }
        return { ...prev, [header]: { ...prev[header], selected: next } };
      });
    },
    [locked],
  );

  useEffect(() => {
    onPicksChange?.(collectAnswers(questions, answers, freeformTexts));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [answers, freeformTexts]);

  // ASK-2: "Something else…" opens one text line. A card that comes back
  // with typed text opens it at once.
  const [otherOpen, setOtherOpen] = useState<Record<string, boolean>>(() =>
    Object.fromEntries(Object.entries(initial ?? {}).flatMap(([h, v]) => (v.freeform ? [[h, true]] : []))));
  const oneTap = tapToAnswer && oneTapCard(questions);
  const tapAnswer = (label: string) => {
    if (locked) return;
    const h = questions[0].header;
    const picked = { [h]: { selected: [label] } };
    setAnswers(picked);
    exit.current.submit(() => onSubmit(collectAnswers(questions, picked, {})));
  };
  const openOther = (header: string, multi: boolean) => {
    if (locked) return;
    const closes = !!otherOpen[header];
    setOtherOpen((prev) => ({ ...prev, [header]: !closes }));
    // Closed, the line answers nothing: words that the member cannot see never go.
    if (closes) setFreeformTexts((prev) => ({ ...prev, [header]: "" }));
    // One choice: the text replaces a pick, so the answer says one thing.
    else if (!multi) setAnswers((prev) => ({ ...prev, [header]: { ...prev[header], selected: [] } }));
  };
  // Enter in a text line sends the card. While another question still needs an
  // answer, Enter goes to that question, so the keyboard never gets stuck.
  const sectionRef = useRef<HTMLElement>(null);
  const enterInLine = () => {
    if (canSubmit) return handleSubmit();
    sectionRef.current
      ?.querySelector<HTMLElement>("[data-elicitation-unanswered] :is(button, input, textarea)")
      ?.focus();
  };

  const unanswered = unansweredQuestions(questions, answers, freeformTexts);
  const canSubmit = unanswered.length === 0;
  const blockedReason = submitBlockedReason(questions, unanswered);
  // The marks wait for the first answer, so a new card is not a wall of
  // warnings. The line beside Submit says it from the start.
  const touched = questions.some((q) => hasAnswer(q, answers, freeformTexts));
  const reasonId = `${uid}-blocked`;
  const handleSubmit = () => {
    if (locked || !canSubmit) return;
    exit.current.submit(() => onSubmit(collectAnswers(questions, answers, freeformTexts)));
  };
  const handleDecline = () => {
    if (locked || !onDecline) return;
    exit.current.decline(onDecline);
  };

  if (questions.length === 0) return null;

  if (plain && questions.length === 1 && !closed) {
    const q = questions[0];
    const hasOptions = !!q.options && q.options.length > 0;
    const multi = !!q.multiSelect;
    const selected = answers[q.header]?.selected ?? [];
    const ft = freeformTexts[q.header] ?? "";
    const free = q.allowFreeformInput !== false;
    // A tap is the whole answer (ASK-2), so typed words do not go with it.
    const send = (next: ElicitationAnswers, typed: Record<string, string> = freeformTexts) => {
      if (locked) return;
      exit.current.submit(() => onSubmit(collectAnswers(questions, next, typed)));
    };
    return (
      <div data-elicitation-card="open" data-elicitation-plain="" className="space-y-2">
        <p
          data-elicitation-question=""
          className="whitespace-pre-wrap break-words text-sm leading-relaxed text-foreground"
        >
          <GenUiText text={q.question} />
        </p>
        {hasOptions && (
          <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label={q.question}>
            {q.options!.map((opt, oi) => {
              const on = selected.includes(opt.label);
              return (
                <Button
                  key={oi}
                  size="sm"
                  variant={opt.recommended && !multi ? "primary" : "secondary"}
                  selected={multi ? on : undefined}
                  disabled={locked}
                  data-elicitation-option=""
                  className={PLAIN_OPTION}
                  data-recommended={opt.recommended ? "" : undefined}
                  title={opt.description || undefined}
                  onClick={() =>
                    multi
                      ? toggleOption(q.header, opt.label, true)
                      : send({ ...answers, [q.header]: { selected: [opt.label] } }, {})
                  }
                >
                  {opt.label}
                </Button>
              );
            })}
          </div>
        )}
        {free && (
          <div className="flex items-end gap-2">
            <Textarea
              value={ft}
              onChange={(e) => setFreeformTexts((prev) => ({ ...prev, [q.header]: e.target.value }))}
              disabled={locked}
              aria-label={hasOptions ? "Your own answer" : "Your answer"}
              placeholder={hasOptions ? "Or type your answer\u2026" : "Type your answer\u2026"}
              rows={1}
              inputSize="sm"
              className="min-w-0 flex-1 resize-none"
            />
            <Button
              size="sm"
              variant="secondary"
              icon="Send"
              aria-label="Send"
              title="Send"
              disabled={locked || (multi ? !canSubmit : !ft.trim())}
              data-elicitation-submit=""
              onClick={() => (multi ? handleSubmit() : send({ ...answers, [q.header]: { ...answers[q.header], selected: [] } }))}
            />
          </div>
        )}
        {multi && !free && (
          <Button size="sm" icon="Send" disabled={locked || !canSubmit} data-elicitation-submit="" onClick={handleSubmit}>
            Submit
          </Button>
        )}
      </div>
    );
  }

  const many = questions.length > 1;
  const title = declined
    ? DECLINED_TITLE
    : isAnswered ? ANSWERED_TITLE : (openTitle ?? questionsTitle(questions.length));
  const declinedNote = declinedNoteFor(questions.map(statedDefault));
  // Task 5535: an answered card names its choices in the folded summary
  // only. Open, its body shows them, so no aside cuts the title ("Answe…").
  const aside = declined ? declinedNote : undefined;
  const canDecline = !!onDecline && !closed;
  // Glass only (GL-4): a card that wants an answer is tinted, and a settled
  // card is a plain surface. Each has a solid icon tile in a system colour.
  const glassFrame = !closed
    ? "glass:glass-card-tile glass:rounded-[16px] glass:border-primary/35 glass:glass-raised glass:p-3"
    : `glass:glass-card-tile glass:rounded-[16px] glass:border-transparent glass:glass-raised glass:p-3 ${
        declined ? "glass:[--tile:var(--system-gray)]" : "glass:[--tile:var(--system-green)]"
      }`;

  return (
    <RollupCard
      id={id ?? "ask:questions"}
      title={title}
      icon={declined ? DECLINED_ICON : isAnswered ? ANSWERED_ICON : QUESTION_ICON}
      header="own"
      pending={!closed}
      // Task 5535: an answered or declined card folds at once to its title
      // row ("Answered" and the choices, rule 1a of `lib/cardRollup.ts`).
      // The chevron opens it again.
      answered={closed}
      summary={declined ? declinedNote : (answered || undefined)}
    >
      <section
        ref={sectionRef}
        aria-label={title}
        data-elicitation-card={declined ? "declined" : isAnswered ? "answered" : "open"}
        className={`${CARD_FRAME_CLASS} ${glassFrame}`}
      >
        {canDecline ? (
          <div className="flex min-w-0 items-center gap-1.5">
            <div className="min-w-0 flex-1">
              <RollupHeader aside={aside} />
            </div>
            <NotNowClose onClick={handleDecline} disabled={disabled} />
          </div>
        ) : (
          <RollupHeader aside={aside} />
        )}
        <RollupBody className="space-y-2.5 pt-1.5">
          {questions.map((q, qi) => {
            const hasOptions = !!q.options && q.options.length > 0;
            const multi = !!q.multiSelect;
            const selected = answers[q.header]?.selected ?? [];
            const ft = freeformTexts[q.header] ?? "";
            const qid = `${uid}-q${qi}`;
            const optional = q.required === false;
            const blocks = !closed && touched && unanswered.includes(q);
            return (
              <div
                key={qi}
                role="group"
                aria-labelledby={qid}
                data-elicitation-unanswered={blocks ? "" : undefined}
                className="space-y-1.5"
              >
                {many && (
                  <div className="flex flex-wrap items-center gap-1.5 text-[10px] font-medium text-muted-foreground">
                    <GenUiText text={q.header} />
                    {optional && !closed && <span className="font-normal">· {OPTIONAL_MARK}</span>}
                    {blocks && (
                      <Badge tone="warning" size="xs">
                        {NEEDS_ANSWER}
                      </Badge>
                    )}
                  </div>
                )}
                <p
                  id={qid}
                  data-elicitation-question=""
                  className="whitespace-pre-wrap break-words text-xs leading-relaxed text-foreground"
                >
                  <GenUiText text={q.question} />
                </p>
                {/* A stated default shows, so a "Not now" never uses a
                    default the member did not see (review of #1152). */}
                {!isAnswered && statedDefault(q) && (
                  <p data-elicitation-default="" className="break-words text-[11px] text-muted-foreground">
                    {IF_YOU_SKIP}: {plainTitle(statedDefault(q))}
                  </p>
                )}

                {hasOptions && (
                  <div className="flex flex-col gap-0.5">
                    {q.options!.map((opt, oi) => {
                      const on = selected.includes(opt.label);
                      const mark = multi ? (on ? "SquareCheck" : "Square") : on ? "CircleDot" : "Circle";
                      // ON is the house pair through `Button`'s `selected`
                      // (DESIGN_SYSTEM.md §3), never a hand-made fill.
                      return (
                        <Button
                          key={oi}
                          variant="ghost"
                          size="none"
                          layout="flex items-start justify-start"
                          selected={on}
                          onClick={() => {
                            if (oneTap) return tapAnswer(opt.label);
                            toggleOption(q.header, opt.label, multi);
                            // One choice: a pick closes the text line and drops its words.
                            if (!multi && otherOpen[q.header]) {
                              setOtherOpen((prev) => ({ ...prev, [q.header]: false }));
                              setFreeformTexts((prev) => ({ ...prev, [q.header]: "" }));
                            }
                          }}
                          disabled={locked}
                          data-elicitation-option=""
                          className={OPTION_ROW}
                        >
                          <Icon name={mark} size={14} className="mt-px shrink-0" />
                          <span className="flex min-w-0 flex-1 flex-col gap-0.5">
                            <span className={`flex flex-wrap items-center gap-1.5 break-words ${on ? "" : "text-foreground"}`}>
                              <span className="min-w-0">
                                <GenUiText text={opt.label} />
                              </span>
                              {opt.recommended && <RecommendedBadge />}
                            </span>
                            {opt.description && (
                              <span className="break-words text-[11px] text-muted-foreground">
                                <GenUiText text={opt.description} />
                              </span>
                            )}
                          </span>
                        </Button>
                      );
                    })}
                  </div>
                )}

                {hasOptions && q.allowFreeformInput !== false && !closed && (
                  <div className="flex flex-col gap-1">
                    <Button
                      variant="ghost"
                      size="none"
                      layout="flex items-start justify-start"
                      selected={!!otherOpen[q.header]}
                      aria-expanded={!!otherOpen[q.header]}
                      onClick={() => openOther(q.header, multi)}
                      disabled={locked}
                      data-elicitation-other=""
                      className={OPTION_ROW}
                    >
                      <Icon name="PencilLine" size={14} className="mt-px shrink-0" />
                      <span className={`min-w-0 flex-1 ${otherOpen[q.header] ? "" : "text-foreground"}`}>{SOMETHING_ELSE}</span>
                    </Button>
                    {otherOpen[q.header] && (
                      <Input
                        autoFocus
                        value={ft}
                        onChange={(e) => setFreeformTexts((prev) => ({ ...prev, [q.header]: e.target.value }))}
                        onKeyDown={(e) => {
                          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                            e.preventDefault();
                            enterInLine();
                          }
                        }}
                        disabled={locked}
                        aria-label="Your own answer"
                        placeholder="Type your answer"
                        inputSize="sm"
                        // A phone: 16 px, or iOS zooms the page on the tap.
                        className="glass:pointer-coarse:text-[16px]!"
                      />
                    )}
                  </div>
                )}
                {!hasOptions && q.allowFreeformInput !== false && !closed && (
                  <Textarea
                    value={ft}
                    onChange={(e) => setFreeformTexts((prev) => ({ ...prev, [q.header]: e.target.value }))}
                    disabled={locked}
                    aria-label={hasOptions ? "Your own answer" : "Your answer"}
                    placeholder={hasOptions ? "Or type your own answer" : "Type your answer"}
                    rows={2}
                    inputSize="sm"
                    className="resize-none"
                  />
                )}
              </div>
            );
          })}

          {!closed && (
            <div className="flex flex-wrap items-center gap-2">
              {(!oneTap || otherOpen[questions[0].header]) && (
              <Button
                size="sm"
                icon="Send"
                onClick={handleSubmit}
                disabled={locked || !canSubmit}
                aria-describedby={blockedReason ? reasonId : undefined}
                data-elicitation-submit=""
              >
                Submit
              </Button>
              )}
              {canDecline && <NotNowButton onClick={handleDecline} disabled={disabled} />}
              {/* Always mounted, so a screen reader hears it change. */}
              <span
                id={reasonId}
                aria-live="polite"
                data-elicitation-blocked=""
                className="text-[10px] font-medium text-foreground empty:hidden"
              >
                {/* ASK-2: a one-tap card has no Submit, so it names no reason. */}
                {oneTap && !otherOpen[questions[0].header] ? "" : (blockedReason ?? "")}
              </span>
              {hint && <span className="text-[10px] text-muted-foreground">{hint}</span>}
            </div>
          )}
        </RollupBody>
      </section>
    </RollupCard>
  );
}
