/**
 * PW-1 (Metorite task 5787, `proactive_agent.md` §13.6): the follow-ups of
 * My Day in the browser.
 *
 * Five claims, each written so the obvious wrong build fails it:
 *
 *   1. A `no_answer` card with a draft carries the draft, and its one act
 *      opens the draft. No act on it runs in the card, so none sends.
 *   2. At most five `no_answer` cards show, by the server's order. The rest
 *      fold into "Show more · N follow-ups", and the group keeps its count.
 *   3. The tap of the offer sets both settings together, with a wait of 3
 *      days unless the member set one. Undo puts back both prior values.
 *   4. The tap hides the card, dismisses it (the offer shows once) and
 *      offers Undo. Undo restores both settings, then the card.
 *   5. A tap that fails shows the card again with an error line.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import type { AssistantSettings } from "@/app/email/lib/types";
import { FOLLOW_UP_OFFER_DAYS, offerBody, priorOf, undoBody } from "@/app/email/lib/followUpOffer";

import {
  FOLLOW_UPS_SHOWN,
  type FeedCard,
  columnView,
  draftsFirst,
  drawnActs,
  foldFollowUps,
  followUpsMoreLabel,
  isOfferAct,
  readFeedAnswer,
  tapIcon,
} from "./feed";
import { FeedCard as FeedCardView } from "./FeedCard";
import { OFFER_DONE, OFFER_FAILED, type OfferDeps, runOfferAct } from "./feedOffer";
import { MENU_PENDING, type MenuOverlay, type StateItem } from "./feedState";

const raw = (over: Record<string, unknown>) => ({
  signal_id: "email:a-1:th-1",
  app: "email",
  kind: "no_answer",
  folded: [],
  group: "needs_you",
  score: 35,
  title: "Quote QT-0139",
  why: "You wrote Monday. Ravi has not answered. A follow-up draft is ready.",
  at: null,
  href: "/email?email=m-1&account=a-1",
  acts: [],
  state: "new",
  state_fp: "a41f09c2",
  ...over,
});

const read = (over: Record<string, unknown>): FeedCard => readFeedAnswer({ cards: [raw(over)] }).cards[0];

describe("1. the drafted follow-up", () => {
  const drafted = read({
    facts: { draft: "Hello Ravi, any news on the quote?", draft_id: "d-1" },
    acts: [{ id: "review-send", label: "Review and send", class: "A", way: "open", href: "/email?email=d-1&account=a-1" }],
  });

  it("carries the draft, and its one act is a link to the draft", () => {
    expect(drafted.draft).toBe("Hello Ravi, any news on the quote?");
    expect(drawnActs(drafted)).toEqual([expect.objectContaining({ id: "review-send", way: "open", href: "/email?email=d-1&account=a-1" })]);
    expect(drawnActs(drafted).some((a) => a.way === "tap")).toBe(false);
  });

  it("a send act from the server never draws", () => {
    const bad = read({ acts: [{ id: "send", label: "Send", way: "tap", act: "send", act_ref: "d-1" }] });
    expect(drawnActs(bad)).toEqual([]);
  });

  it("reads no draft for another kind, or for an empty text", () => {
    expect(read({ kind: "needs_reply", facts: { draft: "x" } }).draft).toBeUndefined();
    expect(read({ facts: { draft: "  " } }).draft).toBeUndefined();
    expect(read({}).draft).toBeUndefined();
  });
});

describe("1b. the phone shows Review and send under the draft (PW-1 fix 1)", () => {
  const drafted = read({
    facts: { draft: "Hello Ravi, any news on the quote?", draft_id: "d-1" },
    acts: [{ id: "review-send", label: "Review and send", class: "A", way: "open", href: "/email?email=d-1&account=a-1" }],
  });
  const html = (card: FeedCard) =>
    renderToStaticMarkup(createElement(FeedCardView, { card, nowMs: null, layout: "row", onAct: () => {} }));

  it("draws a visible link under the draft that opens the DRAFT, and only on a phone", () => {
    const out = html(drafted);
    const link = out.match(/<a[^>]*data-feed-phone-review[^>]*>/)?.[0] ?? "";
    expect(link).toContain('href="/email?email=d-1&amp;account=a-1"');
    expect(link).not.toContain("email=m-1");
    expect(link).toContain("sm:hidden");
    expect(out).toContain("Review and send");
    // Under the draft, inside the body.
    expect(out.indexOf("data-feed-phone-review")).toBeGreaterThan(out.indexOf("Hello Ravi"));
  });

  it("keeps the desktop act, and a card with no draft draws no phone link", () => {
    expect(html(drafted)).toContain("data-feed-open");
    expect(html(read({ acts: [{ id: "open-thread", label: "Open thread", class: "A", way: "open", href: "/email?email=m-1" }] }))).not.toContain(
      "data-feed-phone-review",
    );
  });
});

describe("2a. drafts take the first follow-up slots (live review)", () => {
  const card = (id: string, kind: string, draft?: string, group = "needs_you") =>
    raw({ signal_id: `email:a-1:${id}`, kind, group, title: id, ...(draft ? { facts: { draft } } : {}) });

  it("a group cut that keeps only the first 2 no_answer positions still shows the drafted cards", () => {
    // The live case: the no_answer cards score 35 and sit at the tail, and
    // the two drafted cards come last in the server's order.
    const answer = readFeedAnswer({
      cards: [
        card("t1", "overdue"),
        card("t2", "overdue"),
        card("t3", "overdue"),
        card("lighting", "no_answer"),
        card("invoice", "no_answer"),
        card("other", "no_answer"),
        card("swatches", "no_answer", "Hello, the swatches?"),
        card("estimate", "no_answer", "Hello, the estimate?"),
      ],
      groups: [{ id: "needs_you", count: 8 }],
    });
    const view = columnView(answer, null, { shown: 5, marked: new Set(), hidden: new Set() });
    const ids = view.groups.flatMap((g) => g.cards.map((c) => c.signal_id));
    expect(ids).toEqual(["email:a-1:t1", "email:a-1:t2", "email:a-1:t3", "email:a-1:swatches", "email:a-1:estimate"]);
    expect(view.hidden).toBe(3);
    // The visit holds the same order, so the next answer keeps it.
    expect(view.visit?.place.get("email:a-1:swatches")?.index).toBe(3);
  });

  it("moves only no_answer cards, inside their own group, and keeps the server order of each set", () => {
    const cards = readFeedAnswer({
      cards: [
        card("a", "no_answer"),
        card("x", "overdue"),
        card("b", "no_answer", "B"),
        card("c", "no_answer", undefined, "later"),
        card("d", "no_answer", "D"),
        card("e", "no_answer", "E", "later"),
      ],
    }).cards;
    expect(draftsFirst(cards).map((c) => c.title)).toEqual(["b", "x", "d", "e", "a", "c"]);
    // Nothing to move: the same array.
    const plain = readFeedAnswer({ cards: [card("a", "no_answer"), card("b", "no_answer")] }).cards;
    expect(draftsFirst(plain)).toBe(plain);
  });
});

describe("2. the fold", () => {
  const card = (n: number, kind = "no_answer") => ({ kind, signal_id: `email:a:${n}` });
  type Group = { id: string; cards: (ReturnType<typeof card> & { draft?: string })[]; total?: number };

  it("keeps five no_answer cards and folds the rest, in order", () => {
    const groups: Group[] = [
      { id: "now", cards: [card(0, "block_soon")] },
      { id: "needs_you", cards: [card(1), card(2, "overdue"), card(3), card(4), card(5), card(6), card(7), card(8)] },
    ];
    const out = foldFollowUps(groups, false);
    expect(FOLLOW_UPS_SHOWN).toBe(5);
    expect(out.folded).toBe(2);
    expect(out.at).toBe("needs_you");
    expect(out.groups[1].cards.map((c) => c.signal_id)).toEqual(["email:a:1", "email:a:2", "email:a:3", "email:a:4", "email:a:5", "email:a:6"]);
    expect(out.groups[1].total).toBe(8);
    // A group with nothing to fold stays the same object.
    expect(out.groups[0]).toBe(groups[0]);
    expect(followUpsMoreLabel(out.folded)).toBe("Show more · 2 follow-ups");
    expect(followUpsMoreLabel(1)).toBe("Show more · 1 follow-up");
  });

  it("keeps a drafted card first, so the fold never hides it (PW-1 review)", () => {
    const drafted = (n: number) => ({ ...card(n), draft: "Hello" });
    const groups: Group[] = [
      { id: "needs_you", cards: [1, 2, 3, 4, 5, 6].map((n) => card(n)).concat([drafted(7), drafted(8)]) },
    ];
    const out = foldFollowUps(groups, false);
    // Both drafted cards stay, and the three oldest cards with no draft.
    expect(out.groups[0].cards.map((c) => c.signal_id)).toEqual(["email:a:1", "email:a:2", "email:a:3", "email:a:7", "email:a:8"]);
    expect(out.folded).toBe(3);
    // Seven drafted cards: five show, and every card with no draft folds.
    const many: Group[] = [{ id: "needs_you", cards: [card(0), ...[1, 2, 3, 4, 5, 6, 7].map(drafted)] }];
    const kept = foldFollowUps(many, false).groups[0].cards;
    expect(kept).toHaveLength(5);
    expect(kept.every((c) => "draft" in c)).toBe(true);
  });

  it("open keeps every card, and five or fewer fold nothing", () => {
    const groups = [{ id: "needs_you", cards: [1, 2, 3, 4, 5, 6].map((n) => card(n)) }];
    expect(foldFollowUps(groups, true)).toEqual({ groups, folded: 0, at: null });
    const five = [{ id: "needs_you", cards: [1, 2, 3, 4, 5].map((n) => card(n)) }];
    expect(foldFollowUps(five, false)).toEqual({ groups: five, folded: 0, at: null });
  });
});

const settings = (over: Partial<AssistantSettings> = {}): AssistantSettings =>
  ({
    account_id: "a-1",
    about: "",
    signature: "",
    auto_run: false,
    cold_email_blocker: "off",
    digest_frequency: "off",
    personal_instructions: "",
    writing_style: "",
    draft_replies: false,
    follow_up_days: 0,
    draft_confidence: "standard",
    follow_up_awaiting_days: 0,
    follow_up_needs_reply_days: 0,
    follow_up_auto_draft: false,
    ...over,
  }) as AssistantSettings;

describe("3. the two settings", () => {
  it("the tap sets the wait and drafts together, with 3 days by default", () => {
    const body = offerBody(settings());
    expect(FOLLOW_UP_OFFER_DAYS).toBe(3);
    expect([body.follow_up_awaiting_days, body.follow_up_days, body.follow_up_auto_draft]).toEqual([3, 3, true]);
    // The marker of the member's own Auto-run act never rides along.
    expect("auto_run_choice" in body).toBe(false);
  });

  it("keeps a wait that the member set", () => {
    const body = offerBody(settings({ follow_up_awaiting_days: 5, follow_up_days: 5 }));
    expect([body.follow_up_awaiting_days, body.follow_up_days]).toEqual([5, 5]);
  });

  it("Undo puts back both prior values, and keeps a later change", () => {
    const prior = priorOf(settings());
    const after = settings({ follow_up_awaiting_days: 3, follow_up_days: 3, follow_up_auto_draft: true, writing_style: "brief" });
    const body = undoBody(after, prior);
    expect([body.follow_up_awaiting_days, body.follow_up_days, body.follow_up_auto_draft]).toEqual([0, 0, false]);
    expect(body.writing_style).toBe("brief");
  });
});

describe("4 and 5. the tap of the offer", () => {
  const offer = read({
    signal_id: "email:a-1:followup-offer",
    kind: "followup_offer",
    group: "ready",
    why: "6 mails that you sent wait for an answer. Mira can draft a follow-up after 3 business days, and you send it. That is about 6 drafts now, and each draft uses your AI credits.",
    acts: [{ id: "follow-up-drafts", label: "Draft follow-ups for me", class: "A", way: "tap", act: "follow_up_drafts", act_ref: "a-1" }],
  });
  const act = offer.acts[0];

  function deps(turnOn: OfferDeps["turnOn"]) {
    let overlay: MenuOverlay = new Map();
    const posts: StateItem[][] = [];
    const toasts: Parameters<OfferDeps["toast"]>[0][] = [];
    const errors: Record<string, string | null> = {};
    const log: string[] = [];
    const undo = vi.fn(async () => {
      log.push("undo");
    });
    const d: OfferDeps = {
      post: async (items) => {
        posts.push(items);
        return 200;
      },
      overlay: (change) => {
        overlay = change(overlay);
      },
      reread: () => log.push("reread"),
      toast: (spec) => toasts.push(spec),
      setError: (id, message) => {
        errors[id] = message;
      },
      now: () => 1_000,
      turnOn,
      undo,
    };
    return { d, posts, toasts, errors, log, undo, overlay: () => overlay };
  }

  it("draws the tap, with its own icon, and the card states the cost", () => {
    expect(drawnActs(offer)).toEqual([act]);
    expect(isOfferAct(act)).toBe(true);
    expect(tapIcon(act)).toBe("Sparkles");
    expect(offer.why).toContain("each draft uses your AI credits");
  });

  it("sets both settings, hides and dismisses the card, and Undo restores both", async () => {
    const prior = { follow_up_awaiting_days: 0, follow_up_days: 0, follow_up_auto_draft: false };
    let release: () => void = () => {};
    const turnOn = vi.fn(() => new Promise<typeof prior>((resolve) => (release = () => resolve(prior))));
    const t = deps(turnOn);
    const run = runOfferAct(offer, act, t.d);
    expect(turnOn).toHaveBeenCalledWith("a-1");
    expect(t.overlay().get(offer.signal_id)).toBe(MENU_PENDING);
    release();
    expect(await run).toBe("done");
    expect(t.posts).toEqual([[expect.objectContaining({ signal_id: offer.signal_id, kind: "followup_offer", action: "dismiss" })]]);
    expect(t.overlay().get(offer.signal_id)).toBe(1_000);
    expect(t.toasts).toHaveLength(1);
    expect(t.toasts[0].title).toBe(OFFER_DONE);
    expect(t.toasts[0].action?.label).toBe("Undo");

    t.toasts[0].action?.onClick();
    await vi.waitFor(() => expect(t.overlay().has(offer.signal_id)).toBe(false));
    expect(t.undo).toHaveBeenCalledWith("a-1", prior);
    expect(t.posts[1]).toEqual([expect.objectContaining({ action: "restore" })]);
  });

  it("a tap that fails shows the card again with an error line, and writes no state", async () => {
    const t = deps(vi.fn(async () => Promise.reject(new Error("Account not found"))));
    expect(await runOfferAct(offer, act, t.d)).toBe("failed");
    expect(t.overlay().has(offer.signal_id)).toBe(false);
    expect(t.errors[offer.signal_id]).toBe(OFFER_FAILED);
    expect(t.posts).toEqual([]);
    expect(t.toasts).toEqual([]);
  });

  it("runs no other act", async () => {
    const t = deps(vi.fn());
    const link = { id: "x", label: "Open", way: "open" as const, href: "/email" };
    expect(await runOfferAct(offer, link, t.d)).toBeNull();
    expect(t.d.turnOn).not.toHaveBeenCalled();
  });
});
