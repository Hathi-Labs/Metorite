import { expect, test, type Page } from "@playwright/test";
import { CONTEXTS } from "./visual/harness";

/**
 * ASK-1 (task 5887), owner report of 2026-12-10, in a real browser. A card
 * asked which address to use, with options and no text box. The owner typed
 * the answer in the message box. The bubble read "Added to the reply", but
 * the card stayed open and the run stayed parked. Only "Not now" moved it on.
 *
 * Now the words never sit unread:
 * - a card of several questions: the words go as a steer, with the picks made
 *   so far (`cardPicks`). The server closes the card on that steer
 *   (`ask_tools.watch_question`) and sends `question_resolved`. This stub
 *   plays the server's part. The card folds, and the run goes on with no
 *   click.
 * - a card of one question that offered only picks: the words answer it.
 *
 * The server's half is `tests/unit/test_question_closes_on_steer.py`.
 */

const RID = "a".repeat(32);
const RID_ONE = "b".repeat(32);
const RID_FOUR = "c".repeat(32);

type Card = { rid: string; questions: Record<string, unknown>[] };

const TWO: Card = {
  rid: RID,
  questions: [
    { header: "Address", question: "Which address do I use?", allowFreeformInput: true,
      options: [{ label: "Home" }, { label: "Office" }] },
    { header: "Time", question: "What time?", allowFreeformInput: true,
      options: [{ label: "9 am" }, { label: "10 am" }] },
  ],
};

const ONE_PICKS_ONLY: Card = {
  rid: RID_ONE,
  questions: [
    { header: "Address", question: "Which address do I use?", allowFreeformInput: false,
      options: [{ label: "Home" }, { label: "Office" }] },
  ],
};

/** The owner's card of 2026-12-10 07:27 UTC (task 5887): 4 questions, 3 with
 *  one pick and 1 with several. The server forces a text box on each
 *  (`ask_tools.ask_questions`), so each question draws its own. */
const FOUR: Card = {
  rid: RID_FOUR,
  questions: [
    { header: "Audience", question: "Who reads it?", allowFreeformInput: true,
      options: [{ label: "Staff" }, { label: "Clients" }] },
    { header: "Tone", question: "Which tone?", allowFreeformInput: true,
      options: [{ label: "Formal" }, { label: "Friendly" }] },
    { header: "Length", question: "How long?", allowFreeformInput: true,
      options: [{ label: "Short" }, { label: "Long" }] },
    { header: "Topics", question: "Which topics?", multiSelect: true, allowFreeformInput: true,
      options: [{ label: "Prices" }, { label: "Dates" }, { label: "Staff" }] },
  ],
};

/** ASK-1b: how the stub server plays a card of a run BEFORE ASK-1. */
interface Old {
  /** The stream writes on past the card at once, with no resolve event: an
   *  attach replays a card that the member answered before the reload. */
  replay?: boolean;
  /** No `question_resolved` after the answer (a server before ASK-1). */
  noResolve?: boolean;
  /** The server's pending asks: the card's row still waits (a parked card). */
  stillWaits?: boolean;
  /** Task 6796: the run stays live after its reply until `endRun`. The end of
   *  a run clears the answered card, so a test that reads the card while the
   *  run lives must own the time of the end. */
  holdEnd?: boolean;
}

async function install(page: Page, card: Card, old: Old = {}) {
  await page.addInitScript(({ card, old }) => {
    window.localStorage.clear();
    const w = window as unknown as Record<string, unknown>;
    const chat: Record<string, unknown>[] = [];
    const respond: Record<string, unknown>[] = [];
    w.__chat = chat;
    w.__respond = respond;
    let wake: ((why: string) => void) | null = null;
    const woken = new Promise<string>((r) => { wake = r; });
    const ended = new Promise<void>((r) => { w.__endRun = () => r(); });
    const enc = new TextEncoder();
    const frame = (e: unknown) => enc.encode(`data: ${JSON.stringify(e)}\n\n`);
    const json = (body: unknown, status = 200) =>
      new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
    const orig = window.fetch.bind(window);
    window.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      if (url.includes("/api/agent/respond-input")) {
        respond.push(JSON.parse(String(init?.body ?? "{}")));
        setTimeout(() => wake?.("answered"), 50);
        return json({ ok: true });
      }
      if (url.includes("/api/chat/active-sessions")) return json([]);
      if (url.includes("/api/chat/pending-asks")) {
        // The proof that a card waits no more: its row reads answered.
        if (new URL(url, location.href).searchParams.get("ids")) {
          return json(old.stillWaits ? [] : [{ requestId: card.rid, state: "settled" }]);
        }
        return json(old.stillWaits ? [{
          requestId: card.rid, kind: "elicitation", event: "elicitation_requested",
          payload: { request_id: card.rid, questions: card.questions }, askedAt: null, answerBy: "new_run",
        }] : []);
      }
      if (url.includes("/api/auth/me")) {
        return json({
          email: "dev@e2e.test", user_id: "dev", authenticated: true, is_active: true,
          organization: { id: "00000000-0000-0000-0000-0000000000e2", slug: "e2e" },
          roles: ["owner"], legacy_role: "executive", features: ["chat"],
          features_denied: [], agents: ["orchestrator"], permissions: ["*"],
          capabilities: [], denied: [], is_admin: true,
        });
      }
      if (url.includes("/api/health")) return json({ gateway: "up", build: "e2e" });
      if (url.includes("/api/chat/sessions")) {
        const method = (init?.method ?? "GET").toUpperCase();
        if (url.includes("/room")) return json({ detail: "not a room" }, 404);
        return method === "GET" ? json([]) : json({ ok: true, saved: 1, unchanged: [] });
      }
      if (url.includes("/api/agent/chat")) {
        const body = JSON.parse(String(init?.body ?? "{}"));
        if (body.reconnect) return json({}, 404);
        if (body.steerFollowUp) return json({ steered: false, followUp: false, reason: "nothing_pending" }, 202);
        chat.push(body);
        if (chat.length > 1) {
          // The steer: the server buffers it, and the question wait sees it.
          setTimeout(() => wake?.("steered"), 50);
          return json({ steered: true, delivered: true, pendingReplay: false, reason: "folded_into_live_run" }, 202);
        }
        const stream = new ReadableStream<Uint8Array>({
          async start(c) {
            c.enqueue(frame({ type: "message_start", messageId: "m-1" }));
            c.enqueue(frame({ type: "delta", content: "One thing first.", messageId: "m-1" }));
            c.enqueue(frame({
              type: "custom", name: "elicitation_requested",
              value: { request_id: card.rid, questions: card.questions },
            }));
            const why = old.replay ? "replayed" : await woken;
            if (!old.replay && !old.noResolve) {
              c.enqueue(frame({
                type: "custom", name: "question_resolved",
                value: { request_id: card.rid, answer: why === "steered" ? "CLOSED_BY_MESSAGE" : "ANSWERED" },
              }));
            }
            await new Promise((r) => setTimeout(r, 200));
            c.enqueue(frame({ type: "message_start", messageId: "m-2" }));
            c.enqueue(frame({ type: "delta", content: "Booked at the office.", messageId: "m-2" }));
            c.enqueue(frame({ type: "message_end", messageId: "m-2" }));
            if (old.replay || old.noResolve) {
              // ASK-1b: two more turns in the SAME run (steer turns), and the
              // run stays live, so no run end clears the card.
              for (const n of [2, 3]) {
                await new Promise((r) => setTimeout(r, 150));
                c.enqueue(frame({ type: "message_start", messageId: `m-t${n}` }));
                c.enqueue(frame({ type: "delta", content: `Reply of turn ${n}.`, messageId: `m-t${n}` }));
                c.enqueue(frame({ type: "message_end", messageId: `m-t${n}` }));
              }
              await new Promise(() => undefined);
            }
            if (old.holdEnd) await ended;
            c.enqueue(frame({ type: "done" }));
            c.close();
          },
        });
        return new Response(stream, { status: 200, headers: { "content-type": "text/event-stream" } });
      }
      return orig(input, init);
    };
  }, { card, old });
  await page.route("**/api/agent/list", (r) => r.fulfill({ json: [] }));
  await page.route("**/api/models/all", (r) => r.fulfill({ json: { models: [], source: "mock" } }));
  await page.route(/.*\/api\/integrations\/status.*/, (r) => r.fulfill({ json: [] }));
  await page.route("**/api/memory/**", (r) => r.fulfill({ json: [] }));
}

async function startTurn(page: Page) {
  await page.setViewportSize({ width: 1280, height: 860 });
  await page.goto("/chat");
  const picker = page.getByText("New session", { exact: true });
  const box = page.getByRole("textbox", { name: /^Message / });
  await expect(picker.or(box)).toBeVisible({ timeout: 60_000 });
  if (await picker.isVisible()) {
    await page.getByRole("button", { name: /General-purpose AI company brain/i }).click();
  }
  await expect(box).toBeEnabled({ timeout: 30_000 });
  await box.fill("Book the meeting room");
  await page.getByRole("button", { name: "Send", exact: true }).click();
  return box;
}

const chatBodies = (page: Page) =>
  page.evaluate(() => (window as unknown as { __chat: Record<string, unknown>[] }).__chat);
/** Ends the run of a stub with `holdEnd`. */
const endRun = (page: Page) =>
  page.evaluate(() => (window as unknown as { __endRun: () => void }).__endRun());
const respondBodies = (page: Page) =>
  page.evaluate(() => (window as unknown as { __respond: Record<string, unknown>[] }).__respond);

test.describe("words typed while a question card waits never sit unread", () => {
  test.describe.configure({ timeout: 120_000 });

  test("a card of several questions: the words steer with the picks, the card folds, the run goes on", async ({ page }) => {
    await install(page, TWO);
    const box = await startTurn(page);

    const card = page.locator('[data-elicitation-card="open"]');
    await expect(card).toContainText("Which address do I use?", { timeout: 15_000 });
    await card.getByRole("button", { name: "Office" }).click();

    await box.fill("Not sure about the time yet, ask me later");
    await page.getByRole("button", { name: "Answer", exact: true }).click(); // ASK-2: Send reads Answer while a card waits

    // The card folds with no click on it, and the run writes on.
    await expect(page.locator('[data-elicitation-card="open"]')).toHaveCount(0);
    await expect(page.getByText("Booked at the office.").first()).toBeVisible();
    expect(await respondBodies(page)).toEqual([]);

    const steer = (await chatBodies(page))[1];
    expect(steer.message).toBe("Not sure about the time yet, ask me later");
    expect(steer.cardPicks).toEqual({ request_id: RID, answer: "[Address]\nSelected: Office" });
  });

  test("a card of one question that offered only picks: the words answer it", async ({ page }) => {
    await install(page, ONE_PICKS_ONLY);
    const box = await startTurn(page);

    const card = page.locator('[data-elicitation-card="open"]');
    await expect(card).toContainText("Which address do I use?", { timeout: 15_000 });
    await box.fill("The office on the 4th floor");
    await page.getByRole("button", { name: "Answer", exact: true }).click(); // ASK-2: Send reads Answer while a card waits

    await expect.poll(async () => (await respondBodies(page)).length).toBe(1);
    expect((await respondBodies(page))[0]).toMatchObject({
      request_id: RID_ONE, answer: "The office on the 4th floor", was_freeform: true,
    });
    await expect(page.locator('[data-elicitation-card="open"]')).toHaveCount(0);
    await expect(page.getByText("Booked at the office.").first()).toBeVisible();
    // Nothing went as a steer.
    expect((await chatBodies(page)).length).toBe(1);
  });

  test("the owner's card of 4 questions: each draws its own text box, typed words alone answer one, Submit sends them under its header", async ({ page }) => {
    await install(page, FOUR);
    await startTurn(page);

    const card = page.locator('[data-elicitation-card="open"]');
    await expect(card).toContainText("Which topics?", { timeout: 15_000 });
    // One "Something else…" for each question, the several-pick question
    // too (ASK-2, task 5888). Each opens its own text line.
    const other = card.getByRole("button", { name: "Something else…" });
    await expect(other).toHaveCount(4);
    const own = card.getByRole("textbox", { name: "Your own answer" });
    await expect(own).toHaveCount(0);
    const submit = card.getByRole("button", { name: "Submit", exact: true });

    await card.getByRole("button", { name: "Staff" }).first().click();
    await card.getByRole("button", { name: "Friendly" }).click();
    await card.getByRole("button", { name: "Short" }).click();
    await expect(submit).toBeDisabled();
    // Topics: typed words only, no option picked. Submit opens.
    await other.nth(3).click();
    await expect(own).toHaveCount(1);
    await own.first().fill("The new office hours");
    await expect(submit).toBeEnabled();
    await submit.click();

    await expect.poll(async () => (await respondBodies(page)).length).toBe(1);
    const sent = (await respondBodies(page))[0];
    expect(sent.request_id).toBe(RID_FOUR);
    const answer = String(sent.answer);
    // The words reach the model under the header of their question.
    expect(answer).toMatch(/\[Topics\]\n[^\[]*The new office hours/);
    for (const h of ["[Audience]", "[Tone]", "[Length]"]) expect(answer).toContain(h);
    await expect(page.locator('[data-elicitation-card="open"]')).toHaveCount(0);
  });

  test.describe("ASK-1b: an answered card never asks again (owner report, 2026-12-10)", () => {
    async function laterTurns(page: Page) {
      await expect(page.getByText("Reply of turn 3.").first()).toBeVisible({ timeout: 15_000 });
    }
    /** The folded card draws above the later turns, never at their foot. */
    async function cardAboveLaterTurns(page: Page) {
      const folded = page.locator('[data-elicitation-card="answered"]');
      await expect(folded).toHaveCount(1);
      const later = await page.getByText("Reply of turn 3.").last().elementHandle();
      const order = await folded.evaluate((card, other) => (other ? card.compareDocumentPosition(other as Node) : 0), later);
      // DOCUMENT_POSITION_FOLLOWING: the later turn comes after the card.
      expect(order & 4).toBe(4);
      await expect(page.locator('[data-elicitation-card="open"]')).toHaveCount(0);
      await expect(page.locator("[data-ask-pin]")).toHaveCount(0);
      await expect(page.getByText("Waiting for your answer")).toHaveCount(0);
    }

    test("a 4-question card answered on a server with no resolve event, then two more turns", async ({ page }) => {
      await install(page, FOUR, { noResolve: true });
      await startTurn(page);
      const card = page.locator('[data-elicitation-card="open"]');
      await expect(card).toContainText("Which topics?", { timeout: 15_000 });
      await card.getByRole("button", { name: "Staff" }).first().click();
      await card.getByRole("button", { name: "Friendly" }).click();
      await card.getByRole("button", { name: "Short" }).click();
      await card.getByRole("button", { name: "Prices" }).click();
      await card.getByRole("button", { name: "Submit", exact: true }).click();
      await expect(page.getByText("Booked at the office.").first()).toBeVisible({ timeout: 15_000 });
      await laterTurns(page);
      await cardAboveLaterTurns(page);
    });

    test("an attach after a reload replays a card of a run before ASK-1: its answered row is the truth", async ({ page }) => {
      // The replay: the card, then the run writes on, and no resolve event.
      await install(page, FOUR, { replay: true });
      await startTurn(page);
      await expect(page.getByText("Booked at the office.").first()).toBeVisible({ timeout: 15_000 });
      await expect(page.locator('[data-elicitation-card="answered"]')).toHaveCount(1, { timeout: 15_000 });
      await laterTurns(page);
      await cardAboveLaterTurns(page);
      expect(await respondBodies(page)).toEqual([]);
    });

    test("a parked card that the server still lists stays open after the run writes on", async ({ page }) => {
      await install(page, FOUR, { replay: true, stillWaits: true });
      await startTurn(page);
      await expect(page.getByText("Booked at the office.").first()).toBeVisible({ timeout: 15_000 });
      await page.waitForTimeout(1500);
      await expect(page.locator('[data-elicitation-card="open"]')).toHaveCount(1);
    });
  });

  test.describe("ASK-2 (task 5888): the message box is the answer box", () => {
    const ROOM: Card = {
      rid: "e".repeat(32),
      questions: [{ header: "Room", question: "Which room do I book?", allowFreeformInput: true,
        options: [{ label: "Blue" }, { label: "Green" }] }],
    };

    test("before any typing the box says what it answers, and one tap sends", async ({ page }) => {
      await install(page, ROOM, { holdEnd: true });
      const box = await startTurn(page);
      const card = page.locator('[data-elicitation-card="open"]');
      await expect(card).toContainText("Which room do I book?", { timeout: 15_000 });
      await expect(page.locator("[data-answer-caption]")).toHaveText("Answering: Which room do I book?");
      await expect(box).toHaveAttribute("placeholder", "Type your answer, or pick one above");
      // Said once: no line on the card says that the assistant waits.
      await expect(card).not.toContainText("waits for your answer");
      await expect(card.getByRole("button", { name: "Submit", exact: true })).toHaveCount(0);
      // The bar shows only for a card out of view.
      await expect(page.locator("[data-ask-pin]")).toHaveCount(0);
      // CAPTURE_DIR=<dir> writes the owner's preview: the waiting card and
      // the box in each context, light and dark at 390 px too.
      const out = process.env.CAPTURE_DIR;
      if (out) {
        const light = CONTEXTS.find((c) => c.name === "light-1440")!;
        const shots = [...CONTEXTS.filter((c) => ["dark-1440", "light-1440", "compact-1440", "accent-violet-1440", "mobile-390"].includes(c.name)),
          { ...light, name: "light-390", width: 390, height: 844 }];
        for (const ctx of shots) {
          await page.setViewportSize({ width: ctx.width, height: ctx.height });
          if (ctx.apply) await ctx.apply(page);
          await page.waitForTimeout(500);
          await page.screenshot({ path: `${out}/open-${ctx.name}.png` });
          if (ctx.name === "light-1440") {
            await card.getByRole("button", { name: "Something else…" }).click();
            await page.waitForTimeout(300);
            await page.screenshot({ path: `${out}/other-${ctx.name}.png` });
            await card.getByRole("button", { name: "Something else…" }).click();
          }
          if (ctx.undo) await ctx.undo(page);
        }
        await page.setViewportSize({ width: 1440, height: 900 });
      }
      await box.fill("x");
      await expect(page.locator('[data-chat-primary="send"]')).toHaveAttribute("aria-label", "Answer");
      await box.fill("");
      await card.getByRole("button", { name: "Green" }).click();
      await expect.poll(async () => (await respondBodies(page)).length).toBe(1);
      expect((await respondBodies(page))[0]).toMatchObject({ request_id: ROOM.rid, answer: "Green" });
      // The run writes on and stays live, so the folded card must stay. The
      // stub ended the run about 250 ms after the tap, and the end of a run
      // clears the card. A slow machine then looked too late (task 6796).
      await expect(page.getByText("Booked at the office.").first()).toBeVisible();
      await expect(page.locator('[data-elicitation-card="answered"]')).toHaveCount(1);
      await expect(page.locator("[data-answer-caption]")).toHaveCount(0);
      if (out) {
        for (const name of ["light-1440", "dark-1440"]) {
          const ctx = CONTEXTS.find((c) => c.name === name)!;
          if (ctx.apply) await ctx.apply(page);
          await page.waitForTimeout(400);
          await page.screenshot({ path: `${out}/answered-${name}.png` });
          if (ctx.undo) await ctx.undo(page);
        }
      }
      // The end of the run brings no question back.
      await endRun(page);
      await expect(page.locator("[data-elicitation-card]")).toHaveCount(0);
      await expect(page.locator("[data-answer-caption]")).toHaveCount(0);
      expect((await respondBodies(page)).length).toBe(1);
    });

    // Review of PR 4282, P1-4: a digit picked an option and sent it at once,
    // so a member who began to type "2 weeks" answered with option 2.
    test("a digit in the message box is text: it picks nothing and sends nothing", async ({ page }) => {
      await install(page, ROOM);
      const box = await startTurn(page);
      await expect(page.locator('[data-elicitation-card="open"]')).toContainText("Which room", { timeout: 15_000 });
      await box.focus();
      await page.keyboard.type("2 weeks");
      await expect(box).toHaveValue("2 weeks");
      expect(await respondBodies(page)).toEqual([]);
      await page.keyboard.press("Enter");
      await expect.poll(async () => (await respondBodies(page)).length).toBe(1);
      expect((await respondBodies(page))[0]).toMatchObject({ answer: "2 weeks", was_freeform: true });
    });

    test("Something else opens one line in the card, and Enter sends it", async ({ page }) => {
      await install(page, ROOM);
      await startTurn(page);
      const card = page.locator('[data-elicitation-card="open"]');
      await expect(card).toContainText("Which room", { timeout: 15_000 });
      await card.getByRole("button", { name: "Something else…" }).click();
      const line = card.getByRole("textbox", { name: "Your own answer" });
      await expect(line).toBeFocused();
      await line.fill("The big hall");
      await line.press("Enter");
      await expect.poll(async () => (await respondBodies(page)).length).toBe(1);
      expect((await respondBodies(page))[0]).toMatchObject({ answer: "The big hall", was_freeform: true });
    });
  });
});
