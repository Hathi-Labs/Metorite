/**
 * CO-19b (`chat_organization.md` §7.4): the strict judge of the offer line,
 * and the gates that hide it. Each case names what it guards (R7).
 *
 * The owner chose the strict rule, with no AI call (2026-12-11). This file
 * proves it with a table of real messages against one chat about a tax
 * return. An ordinary follow-up must never offer. A long request that starts
 * with an action verb, on a new subject, must offer.
 */
import { describe, expect, it } from "vitest";

import {
  ACTION_VERBS,
  OFFER_COPY,
  OFFER_MIN_WORDS,
  POINT_BACK_WORDS,
  RECENT_MESSAGES,
  chatTextsOf,
  looksLikeNewRequest,
  offerAct,
  offerShown,
  startsWithAction,
  subjectWords,
  wordsOf,
} from "./chatMoveOffer";

/** One chat about the GST return of October. */
const CHAT = chatTextsOf("GST filing for October", [
  { role: "user", content: "What is the deadline for the GST return?" },
  {
    role: "assistant",
    content: "The GSTR-3B return for October is due on 20 November. Late filing draws a fee of 50 rupees a day.",
  },
]);

const NEVER: readonly string[] = [
  // Ordinary follow-ups and questions.
  "what happens if we file late",
  "what happens if we file late and the penalty grows each day",
  "thanks, that is very helpful for the GST work today",
  "ok",
  "can you draft a note to the landlord about the lease renewal",
  "please create a slide deck for the investor meeting next week",
  "how do I pay the late fee online through the portal",
  "is there any way to get an extension on the deadline",
  // An action verb, but the same subject as the chat.
  "file the GST return for October before the deadline please",
  "draft a reminder to file the October return on time",
  "schedule a call with the GST consultant about late fees",
  "plan the October return filing calendar for all our branches",
  "prepare a checklist of documents for the GSTR-3B return this month",
  // Words that point back to the chat.
  "write it up as a short note for the accounts team",
  "send that to the finance team before Friday afternoon",
  "also prepare a summary of the vendor contracts for review",
  "make the same table for the Bangalore office expenses",
  "create those invoices for the new clients in Pune now",
  "summarise this for the board meeting on Thursday morning please",
  "review again the hiring plan for the design team members",
  "build these dashboards for the sales leads from last quarter",
  // Too short.
  "draft a note to the landlord",
  "book a flight to Mumbai on Friday",
  // "set" alone is not "set up".
  "set the meeting room booking for the Pune team offsite",
];

const ALWAYS: readonly string[] = [
  "draft a lease renewal letter to the landlord for the Pune office",
  "Create a slide deck for the investor meeting next week with revenue charts",
  "schedule a call with Priya and Arjun about the hiring plan for design",
  "set up a weekly standup with the marketing team every Monday morning",
  "Write a job description for a senior backend engineer in Bangalore",
  "book a flight to Mumbai for the client visit on Friday morning",
  "prepare an onboarding checklist for the three new sales hires joining",
  "summarize the customer feedback survey results from the mobile app launch",
  "summarise the customer feedback survey results from the mobile app launch",
  "compare the pricing of Zoho and Freshdesk for our support desk team",
  "generate a list of potential venues for the annual offsite in Goa",
  "find three caterers near Whitefield for the office party in December",
  "Send a welcome email to the new interns starting on the first Monday",
  // A point-back word after the first eight words does not hide the line.
  "Add a recurring reminder to renew the domain name before it expires",
  "List all open support tickets older than two weeks for the helpdesk.",
];

describe("the strict judge (CO-19b)", () => {
  it("the table holds at least 30 examples", () => {
    expect(NEVER.length + ALWAYS.length).toBeGreaterThanOrEqual(30);
  });

  it.each(NEVER)("does not offer: %s", (text) => {
    expect(looksLikeNewRequest(text, CHAT)).toBe(false);
  });

  it.each(ALWAYS)("offers: %s", (text) => {
    expect(looksLikeNewRequest(text, CHAT)).toBe(true);
  });

  it("needs eight words: seven never offer, eight do", () => {
    expect(OFFER_MIN_WORDS).toBe(8);
    expect(looksLikeNewRequest("draft a lease letter for the landlord", CHAT)).toBe(false);
    expect(looksLikeNewRequest("draft a lease letter for the Pune landlord", CHAT)).toBe(true);
  });

  it.each(POINT_BACK_WORDS)("a point-back word among the first words hides it: %s", (word) => {
    const text = `draft ${word} lease renewal letter to the landlord for the Pune office`;
    expect(looksLikeNewRequest(text, CHAT)).toBe(false);
  });

  it("the spec's point-back words are all on the list", () => {
    for (const w of ["it", "that", "this", "also", "those", "same", "again"]) {
      expect(POINT_BACK_WORDS).toContain(w);
    }
  });

  it("the verb list is the one list, and each verb starts a request", () => {
    for (const v of ["create", "draft", "write", "make", "build", "prepare", "schedule", "set up",
      "add", "send", "plan", "find", "list", "compare", "summarise", "summarize", "review",
      "generate", "book", "file"]) {
      expect(ACTION_VERBS).toContain(v);
    }
    for (const v of ACTION_VERBS) expect(startsWithAction(wordsOf(`${v} a thing`))).toBe(true);
    expect(new Set(ACTION_VERBS).size).toBe(ACTION_VERBS.length);
  });

  it("only the first word counts as the verb", () => {
    expect(startsWithAction(wordsOf("we should draft a letter"))).toBe(false);
    expect(startsWithAction(wordsOf("Draft: a letter"))).toBe(true);
    expect(startsWithAction(wordsOf(""))).toBe(false);
  });

  it("a chat with no subject word cannot tell, so it does not offer", () => {
    const text = "draft a lease renewal letter to the landlord for the Pune office";
    expect(looksLikeNewRequest(text, [])).toBe(false);
    expect(looksLikeNewRequest(text, ["ok", "yes thanks"])).toBe(false);
  });

  it("a message with no subject word does not offer", () => {
    expect(looksLikeNewRequest("make one for you and your other good one with some more", CHAT)).toBe(false);
  });

  it("a plural meets its single form", () => {
    expect(subjectWords("invoices")).toEqual(subjectWords("invoice"));
    const chat = chatTextsOf("Client invoices", [{ role: "user", content: "the overdue invoices" }]);
    expect(looksLikeNewRequest("create an invoice for the Acme account in December", chat)).toBe(false);
  });
});

describe("the texts of the chat (CO-19b)", () => {
  it("takes the title and only the newest messages", () => {
    const many = Array.from({ length: RECENT_MESSAGES + 5 }, (_, i) => ({ role: "user", content: `m${i}` }));
    const got = chatTextsOf("Title", many);
    expect(got[0]).toBe("Title");
    expect(got).toHaveLength(RECENT_MESSAGES + 1);
    expect(got.at(-1)).toBe(`m${RECENT_MESSAGES + 4}`);
  });

  it("skips a row that is not a turn", () => {
    expect(chatTextsOf(null, [{ role: "system", content: "x" }, { role: "user", content: "y" }])).toEqual(["y"]);
  });
});

describe("the line stays hidden (CO-19b, item 4)", () => {
  const NEW = "draft a lease renewal letter to the landlord for the Pune office";
  const OPEN = {
    flagOn: true,
    canMove: true,
    ownAssistant: true,
    room: false,
    waiting: false,
    loading: false,
    text: NEW,
    chatTexts: CHAT,
  };

  it("shows when every gate holds and the judge offers", () => {
    expect(offerShown(OPEN)).toBe(true);
  });

  it("hides while a question or an approval waits", () => {
    expect(offerShown({ ...OPEN, waiting: true })).toBe(false);
  });

  it("hides for words that point back", () => {
    expect(offerShown({ ...OPEN, text: "draft it as a lease renewal letter to the landlord" })).toBe(false);
  });

  it("hides for a short reply", () => {
    expect(offerShown({ ...OPEN, text: "draft a letter to the landlord" })).toBe(false);
  });

  it("hides in a group chat", () => {
    expect(offerShown({ ...OPEN, room: true })).toBe(false);
  });

  it("hides in a Studio app chat or an app rail: no move, or not the member's own assistant", () => {
    expect(offerShown({ ...OPEN, canMove: false })).toBe(false);
    expect(offerShown({ ...OPEN, ownAssistant: false })).toBe(false);
  });

  it("hides when the flag is off", () => {
    expect(offerShown({ ...OPEN, flagOn: false })).toBe(false);
  });

  it("hides while the history loads", () => {
    expect(offerShown({ ...OPEN, loading: true })).toBe(false);
  });
});

describe("the words of the line (CO-19b)", () => {
  it("reads 'Start it in a new chat', and 'Start it alongside' during a running reply", () => {
    expect(OFFER_COPY.lead).toBe("Looks like a new request");
    expect(offerAct(false)).toBe("Start it in a new chat");
    expect(offerAct(true)).toBe("Start it alongside");
  });
});
