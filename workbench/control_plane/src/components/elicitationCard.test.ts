/**
 * The question card of `ask_questions` and `ask_user` (owner reports,
 * 2026-10-09 and 2026-10-13).
 *
 * Mutations caught, by test:
 * - the 💬 emoji comes back as the header icon;
 * - the title goes back to the question's own `header` (a fragment);
 * - the question is clipped by a class (`truncate`, `line-clamp-*`), or cut
 *   by a `slice`;
 * - the recommended mark goes back to a star, or leaves the shared badge;
 * - an option goes back to a hand-made selected fill instead of `Button`'s
 *   `selected`;
 * - Submit is on before a choice;
 * - the answered card keeps its Submit.
 *
 * The 200 and 409 click paths run in a real browser in
 * `e2e/genui-option-picker.spec.ts`, and the payload is held by
 * `src/lib/elicitationAnswer.test.ts`.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));

import { rollupOpen } from "@/lib/cardRollup";
import { DECLINED_NOTE, DECLINED_TITLE } from "@/lib/declineAnswer";
import ElicitationCard, {
  ANSWERED_TITLE,
  NEEDS_ANSWER,
  OPTIONAL_MARK,
  QUESTION_ICON,
  SOMETHING_ELSE,
  SUBMIT_HINT,
  oneTapCard,
  questionsTitle,
} from "./ElicitationCard";

/** Longer than the old server cap of 200, as the owner's question was. */
const LONG_Q =
  "Do you want me to archive #22 together with #23? Both ask for the same change: #22 «Move the assistant " +
  "button to the top bar» and #23 «The assistant button should be in the same place on every page, so a member can always find it».";

const QUESTIONS = [{
  header: "#23 with #22?",
  question: LONG_Q,
  allowFreeformInput: false,
  options: [
    { label: "Archive both #22 and #23", recommended: true },
    { label: "Archive only #22" },
  ],
}];

const render = (props: Partial<Parameters<typeof ElicitationCard>[0]> = {}) =>
  renderToStaticMarkup(createElement(ElicitationCard, { questions: QUESTIONS, onSubmit: () => {}, ...props }));

const html = render();
const src = readFileSync(fileURLToPath(new URL("./ElicitationCard.tsx", import.meta.url)), "utf8");

/** The markup of the element that carries `attr`, up to its close. */
function element(markup: string, attr: string): string {
  const at = markup.indexOf(attr);
  const start = markup.lastIndexOf("<", at);
  return markup.slice(start, markup.indexOf(">", at) + 1);
}

describe("ElicitationCard: one look with the other chat cards", () => {
  it("draws no emoji, and its icon comes from the app set", () => {
    expect(html).not.toMatch(/\p{Extended_Pictographic}/u);
    expect(QUESTION_ICON).toBe("MessageCircleQuestion");
    // The header icon is an svg from `<Icon>`, inside the shared title row.
    expect(html).toMatch(/<svg[^>]*lucide[^>]*>[\s\S]*?data-rollup-title/);
  });

  it("titles itself with a short label, never a part of the question", () => {
    expect(questionsTitle(1)).toBe("Question");
    expect(questionsTitle(3)).toBe("3 questions");
    const title = /data-rollup-title=""[^>]*><span[^>]*>([^<]*)</.exec(html)?.[1];
    expect(title).toBe("Question");
    expect(html).not.toContain(">#23 with #22?<");
  });

  it("shows the whole question, and no class clips it", () => {
    const shown = html.replace(/<[^>]+>/g, "");
    expect(shown).toContain("Do you want me to archive #22 together with #23?");
    expect(shown).toContain("so a member can always find it");
    expect(shown).not.toContain("«");
    const p = element(html, "data-elicitation-question");
    expect(p).not.toMatch(/truncate|line-clamp/);
    // A long «name» and its full stop wrap like words. The pill group's
    // `whitespace-nowrap` ran the owner's title past the card's edge.
    expect(html).toContain("data-fenced-name");
    expect(html).not.toContain('class="whitespace-nowrap"');
    expect(p).toContain("whitespace-pre-wrap");
    // The card never cuts the text itself: the server cuts at a word.
    expect(src).not.toMatch(/question\.(slice|substring)\(/);
  });

  it("marks the recommended option with the shared badge, and no star", () => {
    expect(html).toContain(">Recommended<");
    expect(html).not.toMatch(/[★⭐☆]/);
    expect(html).not.toContain("lucide-star");
    expect(src).toContain("<RecommendedBadge />");
  });

  it("draws each option as a dense row of the shared Button toggle", () => {
    expect(html.match(/data-elicitation-option=""/g)?.length).toBe(2);
    expect(html.match(/aria-pressed="false"/g)?.length).toBe(2);
    expect(html).not.toContain("bg-primary/20");
    expect(html).not.toMatch(/rounded-full[^"]*border/);
  });

  it("keeps Submit off until a choice is made, on the shared primary Button", () => {
    // ASK-2: a card of one question with one choice sends on the tap, so a
    // card of several choices shows Submit.
    const many = render({ questions: QUESTIONS });
    const submit = element(many, "data-elicitation-submit");
    expect(submit).toMatch(/\sdisabled=""/);
    expect(submit).toContain("bg-primary text-primary-foreground");
  });

  it("draws an answered card as answered, with no Submit and no box", () => {
    const done = render({ answered: "Archive both #22 and #23" });
    expect(done).toContain('data-elicitation-card="answered"');
    expect(done).toContain(`>${ANSWERED_TITLE}<`);
    expect(done).toContain("Archive both #22 and #23");
    expect(done).not.toContain("data-elicitation-submit");
    expect(done).not.toContain("<textarea");
  });
});

// Owner report, 2026-10-17: "even after selecting, i cant submit." A pick
// did count, but the text question above it had no answer, and the card
// did not say so. The click path (a pick, then the reason and the mark,
// then text, then Submit) runs in a real browser in
// `e2e/genui-option-picker.spec.ts`. The rules are in
// `src/lib/elicitationAnswer.test.ts`.
// Mutations caught: the reason line goes, Submit loses its
// `aria-describedby`, the mark shows on a card with no answer, and an
// optional question loses its mark.
describe("ElicitationCard: Submit never blocks without a reason", () => {
  const OWNER = [
    {
      header: "Target deadline",
      question: "What date should the system be live by?",
      allowFreeformInput: true,
      options: null,
    },
    {
      header: "Task owners",
      question: "Who should own the plan tasks?",
      allowFreeformInput: true,
      options: [{ label: "Propose from the team", recommended: true }, { label: "I'll give owners" }],
    },
  ];

  it("names the questions that block Submit, and Submit points at that line", () => {
    const two = render({ questions: OWNER });
    const submit = element(two, "data-elicitation-submit");
    expect(submit).toMatch(/\sdisabled=""/);
    const describedBy = /aria-describedby="([^"]+)"/.exec(submit)?.[1];
    expect(describedBy).toBeTruthy();
    const reason = element(two, "data-elicitation-blocked");
    expect(reason).toContain(`id="${describedBy}"`);
    expect(reason).toContain('aria-live="polite"');
    expect(two).toContain(">Answer Target deadline and Task owners to submit.<");
  });

  it("marks no question on a card with no answer yet", () => {
    const two = render({ questions: OWNER });
    expect(two).not.toContain(NEEDS_ANSWER);
    expect(two).not.toContain("data-elicitation-unanswered");
  });

  it("says 'the question' on a card of one question", () => {
    expect(html).toContain(">Answer the question to submit.<");
  });

  it("marks an optional question, and does not count it", () => {
    const optional = render({ questions: [{ ...OWNER[0], required: false }, OWNER[1]] });
    expect(optional).toContain(`· ${OPTIONAL_MARK}`);
    expect(optional).toContain(">Answer Task owners to submit.<");
  });

  it("draws no reason and no mark on an answered card", () => {
    const done = render({ questions: OWNER, answered: "Target deadline: 1 Dec" });
    expect(done).not.toContain("data-elicitation-blocked");
    expect(done).not.toContain(OPTIONAL_MARK);
  });
});

// Owner request, 2026-10-18: "if I don't want to answer a question for some
// reason, I should be allowed to turn off the card." The envelope and the
// gate are in `src/lib/declineAnswer.test.ts`, and the shared control in
// `src/components/notNow.test.ts`.
// Mutations caught: Not now shows on a card that parks no run, the X loses
// its name, a declined card keeps Submit, Not now or the box, it draws as an
// error, or Submit and Not now stop sharing the one gate.
describe("ElicitationCard: Not now", () => {
  it("draws Not now beside Submit and an X in the title row", () => {
    const live = render({ onDecline: () => {} });
    expect(live).toContain('data-not-now=""');
    expect(element(live, "data-not-now-close")).toContain('aria-label="Not now"');
    // Submit comes first, then Not now.
    expect(live.indexOf("data-elicitation-submit")).toBeLessThan(live.indexOf('data-not-now=""'));
  });

  it("draws no Not now on a card that parks no run", () => {
    expect(html).not.toContain("data-not-now");
  });

  it("locks a declined card, and says Not answered in muted words", () => {
    const done = render({ onDecline: () => {}, declined: true });
    expect(done).toContain('data-elicitation-card="declined"');
    expect(done).toContain(`>${DECLINED_TITLE}<`);
    expect(done).toContain(DECLINED_NOTE);
    expect(done).not.toContain("data-elicitation-submit");
    expect(done).not.toContain("data-not-now");
    expect(done).not.toContain("<textarea");
    expect(done).not.toMatch(/destructive|role="alert"/);
    // Each option is off.
    const opts = done.match(/<button[^>]*data-elicitation-option[^>]*>/g) ?? [];
    expect(opts.length).toBe(2);
    expect(opts.every((b) => b.includes("disabled"))).toBe(true);
  });

  it("sends Submit and Not now through one gate, so only the first fires", () => {
    expect(src).toMatch(/exit\.current\.submit\(\(\) => onSubmit\(/);
    expect(src).toMatch(/exit\.current\.decline\(onDecline\)/);
  });
});

// Review of #1152: a "Not now" may name only a default the member SAW. The
// card draws each stated default, and a declined card with one says what
// Metorite uses now, not "ask again later".
// Mutations caught: the line goes, a recommended option draws as a default,
// or the declined note ignores the default.
describe("ElicitationCard: the stated default", () => {
  const STATED = [{
    header: "Archive",
    question: "Archive the 8 done tasks?",
    default: "Keep them for now",
    allowFreeformInput: false,
    options: [{ label: "Yes", recommended: true }, { label: "No" }],
  }];
  const CRM = [{
    header: "Revenue",
    question: "When you ask about revenue, what should Metorite count?",
    allowFreeformInput: false,
    options: [
      { label: "Billed", key: "invoice" },
      { label: "Use the default", description: "Billed, until a CRM admin answers", key: "@default" },
    ],
  }];

  it("draws If you skip under the question, from the card's default or the CRM default", () => {
    expect(element(render({ questions: STATED }), "data-elicitation-default")).toContain("text-muted-foreground");
    expect(render({ questions: STATED })).toMatch(/If you skip: .*Keep them for now/);
    expect(render({ questions: CRM })).toMatch(/If you skip: .*Billed, until a CRM admin answers/);
  });

  it("never draws a recommended option as the default", () => {
    expect(html).not.toContain("data-elicitation-default");
  });

  it("says what Metorite uses now on a declined card with a default", () => {
    const done = render({ questions: STATED, onDecline: () => {}, declined: true });
    expect(done).toContain("Metorite uses Keep them for now.");
    expect(done).not.toContain(DECLINED_NOTE);
    expect(render({ onDecline: () => {}, declined: true })).toContain(DECLINED_NOTE);
  });
});

// Review of 64f663a72: the default line and the declined note are ONE plain
// muted string. No pill, link, mark or highlight pass may wrap part of it
// (for example the words of an option label inside the default).
describe("ElicitationCard: the default line and the note are plain text", () => {
  const CARD = [{
    header: "Archive",
    question: "Archive the 8 done tasks in Apollo?",
    default: "Keep them open for now",
    allowFreeformInput: false,
    options: [{ label: "Archive all 8", recommended: true }, { label: "Keep them" }],
  }];
  /** The inner markup of the first element that carries `attr`. */
  const inner = (markup: string, attr: string) => {
    const open = element(markup, attr);
    const tag = /^<(\w+)/.exec(open)![1];
    const from = markup.indexOf(open) + open.length;
    return markup.slice(from, markup.indexOf(`</${tag}>`, from));
  };

  it("draws the default line with no nested element", () => {
    for (const declined of [false, true]) {
      const body = inner(render({ questions: CARD, declined, onDecline: () => {} }), "data-elicitation-default");
      expect(body).toBe("If you skip: Keep them open for now");
    }
  });

  it("draws the declined note with no nested element", () => {
    const body = inner(render({ questions: CARD, declined: true, onDecline: () => {} }), "data-rollup-aside");
    expect(body).toBe("Metorite uses Keep them open for now.");
  });
});

describe("ElicitationCard: an answered card folds to one line (task 5535)", () => {
  // The fold needs the body measured, which a server render cannot do. So the
  // test holds the two parts: the card hands `answered` to the roll-up, and
  // the roll-up shuts an answered card even when it is the newest one.
  it("the card hands `answered` to the roll-up for an answered or declined card", () => {
    expect(src).toMatch(/answered=\{closed\}/);
    expect(src).toMatch(/const closed = isAnswered \|\| declined;/);
  });

  it("rule 1a shuts an answered card, even the newest one, unless opened by hand", () => {
    expect(rollupOpen({ pending: false, answered: true, newest: true, long: false })).toBe(false);
    expect(rollupOpen({ pending: false, answered: true, newest: true, long: false, held: true })).toBe(false);
    expect(rollupOpen({ pending: false, answered: true, newest: true, long: false, manual: "open" })).toBe(true);
    // While it waits, it stays open.
    expect(rollupOpen({ pending: true, answered: false, newest: false, long: true })).toBe(true);
  });

  it("an answered card reads \"Answered\" with the choices on its title row", () => {
    const done = render({ answered: "#23 with #22?: Archive both #22 and #23" });
    expect(done).toContain(`>${ANSWERED_TITLE}<`);
    // The title keeps its words (owner: "Answe…"): an open answered card
    // draws no aside beside it. The folded summary names the choices.
    expect(done).not.toContain("data-rollup-aside");
    expect(src)
      .toContain("summary={declined ? declinedNote : (answered || undefined)}");
  });
});

describe("ASK-2 (task 5888): one tap answers, Something else opens a line, the card says it once", () => {
  const ONE = [{ header: "Room", question: "Which room?", options: [{ label: "Blue" }, { label: "Green" }] }];

  it("a card of one question with one choice draws no Submit", () => {
    expect(oneTapCard(ONE)).toBe(true);
    expect(render({ questions: ONE, tapToAnswer: true })).not.toContain("data-elicitation-submit");
    // No Submit, so no "Answer the question to submit".
    expect(render({ questions: ONE, tapToAnswer: true })).not.toContain("to submit");
    // Only the chat opts in: the task panel keeps Submit.
    expect(render({ questions: ONE })).toContain("data-elicitation-submit");
  });

  it("several choices, several questions or a CRM question keep Submit", () => {
    expect(oneTapCard([{ ...ONE[0], multiSelect: true }])).toBe(false);
    expect(oneTapCard([...ONE, { ...ONE[0], header: "Time" }])).toBe(false);
    expect(oneTapCard([{ ...ONE[0], crm_question: "lead_source" }])).toBe(false);
    expect(oneTapCard([{ header: "Name", question: "Your name?" }])).toBe(false);
    expect(render({ questions: [{ ...ONE[0], crm_question: "lead_source" }], tapToAnswer: true })).toContain("data-elicitation-submit");
  });

  it("each card with options ends with Something else, and draws no text box until it is pressed", () => {
    const html = render({ questions: ONE });
    expect(html).toContain(SOMETHING_ELSE);
    expect(html.indexOf("Green")).toBeLessThan(html.indexOf(SOMETHING_ELSE));
    expect(html).toContain('aria-expanded="false"');
    expect(html).not.toContain("<textarea");
    expect(html).not.toContain('aria-label="Your own answer"');
  });

  it("a card that comes back with typed text opens its line", () => {
    const html = render({ questions: ONE, initial: { Room: { selected: [], freeform: "The big hall" } } });
    expect(html).toContain('aria-expanded="true"');
    expect(html).toContain('aria-label="Your own answer"');
    expect(html).toContain("The big hall");
    // The line has a Submit to send it.
    expect(html).toContain("data-elicitation-submit");
  });

  it("a card with no options keeps its text box", () => {
    const html = render({ questions: [{ header: "Name", question: "Your name?" }] });
    expect(html).toContain("<textarea");
    expect(html).not.toContain(SOMETHING_ELSE);
  });

  it("a card that does not take words draws no Something else", () => {
    expect(render({ questions: QUESTIONS })).not.toContain(SOMETHING_ELSE);
  });

  it("the chat's card no longer says that the assistant waits", () => {
    expect(SUBMIT_HINT).toBe("");
    expect(render({ questions: [{ ...ONE[0], multiSelect: true }] })).not.toContain("waits for your answer");
  });
});
