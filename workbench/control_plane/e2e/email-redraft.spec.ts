import { expect, test, type Locator, type Page } from "@playwright/test";

import { RICH, RICH_LINE, richEditor, typeInWord, wordCentre } from "./email-rich-fixture";

/**
 * A redraft through the chat keeps the member's edits (`email_app_master_plan.md`
 * §18.11, owner 2026-11-05). In a real browser: the member edits the one card
 * of a new mail, asks for a change in the chat, and reads "Draft 2" in place.
 *
 * The chat stream is a stub, as in `chat-steer.spec.ts`. The first request
 * starts the run, which shows the cards and waits. The member's message is a
 * steer: it answers 202 `{steered: true}`, and the stub records its body. The
 * run then closes the old cards as REVISED, and waits for the test to release
 * the new drafts, so each moment can be read.
 *
 * Fix round 2 (rule 7): the GATEWAY starts the person the member unticked
 * unticked, and names that person (`ticked`, `unticked`). The stub's new forms
 * carry what the gateway sends, and the test reads that the card draws them.
 *
 * Fix round 3: a new mail to another person, in the same message, takes no
 * link and no slot. It shows as its own card, and Kim's draft keeps Kim's slot.
 *
 * Fix round 4: a slot ends with a Stop and with a failed model call, a card to
 * other people leaves the slot its end line, the view goes to a live card, the
 * chat claims nothing at rest, and a change of tab keeps the member's edits.
 */


/**
 * The text box of the card (task 5909). A text with no mark is the box
 * itself. A text with marks opens the box on a click on its formatted view.
 */
async function cardText(scope: Page | Locator, name: string): Promise<Locator> {
  const body = scope.locator("[data-mail-body]").first();
  await body.waitFor();
  const view = body.locator('[role="textbox"]');
  if (await view.isVisible()) await view.click();
  return scope.getByRole("textbox", { name });
}

const OLD = "a".repeat(32);
const NEW = "b".repeat(32);
const OLD_BOB = "c".repeat(32);
const NEW_BOB = "d".repeat(32);
const KIM = "kim@contoso.test";
const GEO = "geo@acme.test";
const BOB = "bob@contoso.test";
const CAROL = "carol@contoso.test";
const CAROL_ID = "e".repeat(32);
const LATE = "Hi Carol,\n\nI am running ten minutes late.";
const MIXED = "first email Carol that I am late, then make this shorter";
const ALSO = "also email Carol that I am late";
const ONLY_KIM = "make the one to kim shorter";
const BOB_TEXT = "Hi Bob,\n\nThe spare parts ship on Monday.";
const NOTE = `Unticked earlier in this chat: ${GEO}. Tick the box to include them.`;
const NOT_CHANGED = "The draft did not change.";
const FIRST = "Hi Kim,\n\nPlease find the rates for May attached.";
const EDITED = "Hi Kim,\n\nPlease find the rates for May attached. Call me on Friday.";
const SHORTER = "Hi Kim,\n\nThe May rates are attached. Call me on Friday.";
const STEER = "make it shorter";

function form(body: string, link: Record<string, unknown> = {}, people = { to: [KIM], cc: [GEO] }) {
  return {
    kind: "new", message_id: "", mailbox: "Work · jane@acme.test", subject: "Rates for May",
    original: { from: "", subject: "", received: "", excerpt: "" },
    recipients: { reply: people, reply_all: people }, reply_all: true, body, max_body: 20000,
    draft_id: "", note: "", notices: [], files: [], ...link,
  };
}

/** What the gateway adds to the next card: Geo starts unticked, and is named. */
const KEPT = { ticked: { reply: { to: [KIM], cc: [] }, reply_all: { to: [KIM], cc: [] } }, unticked: [GEO] };

interface StubCard { request_id: string; title: string; reply: unknown }

interface StubOptions {
  /** The message that steers the run. */
  steer?: string;
  /** The cards that the steer closes, by id. With none, each first card closes. */
  closes?: string[];
  /** The model call fails once the steer closed the cards. */
  failAfterSteer?: boolean;
  /** The first stream is cut, and the run goes on, and ends, on the attach stream. */
  cutFirstStream?: boolean;
  /** The server refuses the steer (202, not steered). */
  refuseSteer?: boolean;
  /** The first answer of a card gets a 503, so the card comes back. */
  answerFailsOnce?: boolean;
  /** A plain message at rest: its run replies and stays open. */
  restMessage?: string;
  /** The formatted view that the gateway gives. Default: none. */
  previewHtml?: string;
}

const stubCard = (id: string, title: string, reply: unknown): StubCard => ({ request_id: id, title, reply });

async function install(page: Page, firstCards: StubCard[], newCards: StubCard[], options: StubOptions = {}) {
  await page.addInitScript(({ steer, firstCards, newCards, closes, failAfterSteer, cutFirstStream, refuseSteer, answerFailsOnce, restMessage }) => {
    window.localStorage.clear();
    const w = window as unknown as Record<string, unknown>;
    const steers: unknown[] = [];
    w.__steers = steers;
    let released: () => void = () => {};
    const release = new Promise<void>((r) => { released = r; });
    w.__release = () => released();
    let finished: () => void = () => {};
    const finish = new Promise<void>((r) => { finished = r; });
    w.__finish = () => finished();
    const answers: unknown[] = [];
    let liveThread: string | null = null;
    w.__attached = 0;
    w.__answers = answers;
    let steered: () => void = () => {};
    const steeredOnce = new Promise<void>((r) => { steered = r; });
    const enc = new TextEncoder();
    const frame = (e: unknown) => enc.encode(`data: ${JSON.stringify(e)}\n\n`);
    const json = (body: unknown, status = 200) =>
      new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
    const orig = window.fetch.bind(window);
    window.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      const method = (init?.method ?? "GET").toUpperCase();
      if (url.includes("/api/agent/cancel")) return json({ cancelled: true });
      if (url.includes("/api/agent/respond-input")) {
        answers.push(JSON.parse(String(init?.body ?? "{}")));
        if (answerFailsOnce && answers.length === 1) return json({ detail: "busy" }, 503);
        return json({ ok: true });
      }
      if (url.includes("/api/chat/active-sessions")) {
        return json(liveThread ? [{ threadId: liveThread, agentName: "orchestrator", state: "running", live: true, runId: "r-1" }] : []);
      }
      if (url.includes("/api/auth/me")) {
        return json({
          email: "jane@acme.test", user_id: "jane", authenticated: true, is_active: true,
          organization: { id: "00000000-0000-0000-0000-0000000000e2", slug: "e2e" },
          roles: ["owner"], legacy_role: "executive", features: ["chat", "email"],
          features_denied: [], agents: ["orchestrator", "email-assistant"], permissions: ["*"],
          capabilities: [], denied: [], is_admin: true,
        });
      }
      if (url.includes("/api/health")) return json({ gateway: "up", build: "e2e" });
      if (url.includes("/api/chat/sessions")) {
        if (url.includes("/room")) return json({ detail: "not a room" }, 404);
        return method === "GET" ? json([]) : json({ ok: true, saved: 1, unchanged: [] });
      }
      if (url.includes("/api/agent/chat")) {
        const body = JSON.parse(String(init?.body ?? "{}"));
        if (body.reconnect) {
          if (!cutFirstStream) return json({}, 404);
          w.__attached = Number(w.__attached) + 1;
          // The attach stream: it replays the run, and the run ends on it.
          const attach = new ReadableStream<Uint8Array>({
            async start(ctl) {
              const send = (e: unknown) => {
                try { ctl.enqueue(frame(e)); } catch { /* closed */ }
              };
              send({ type: "message_start", messageId: "m-1" });
              firstCards.forEach((c, i) => {
                send({ type: "tool_start", id: `t-${i}`, name: "send_email", args: {} });
                send({ type: "custom", name: "confirmation_requested", value: {
                  title: c.title, detail: "From Work · jane@acme.test · Rates for May",
                  request_id: c.request_id, reply: c.reply,
                } });
              });
              await steeredOnce;
              firstCards.forEach((c, i) => {
                send({ type: "custom", name: "confirmation_resolved", value: { request_id: c.request_id, answer: "REVISED" } });
                send({ type: "tool_end", id: `t-${i}`, name: "send_email", success: true,
                       result: "The member wrote in the chat while the card was open." });
              });
              await finish;
              liveThread = null;
              send({ type: "done", run_id: "r-1" });
              try { ctl.close(); } catch { /* closed */ }
            },
          });
          return new Response(attach, { status: 200, headers: { "content-type": "text/event-stream" } });
        }
        if (body.steerFollowUp) return json({ steered: false, followUp: false, reason: "nothing_pending" }, 202);
        if (body.message === steer) {
          steers.push(body);
          if (refuseSteer) return json({ steered: false, delivered: false, reason: "nothing_live" }, 202);
          steered();
          return json({ steered: true, delivered: true, pendingReplay: false, reason: "folded_into_live_run" }, 202);
        }
        if (restMessage && body.message === restMessage) {
          // A plain message at rest: a new run, which replies and stays open.
          const rest = new ReadableStream<Uint8Array>({
            start(ctl) {
              ctl.enqueue(frame({ type: "message_start", messageId: "m-2" }));
              ctl.enqueue(frame({ type: "delta", messageId: "m-2", content: "Noted." }));
            },
          });
          return new Response(rest, { status: 200, headers: { "content-type": "text/event-stream" } });
        }
        const stream = new ReadableStream<Uint8Array>({
          async start(ctl) {
            const send = (e: unknown) => {
              try { ctl.enqueue(frame(e)); } catch { /* closed */ }
            };
            const end = () => {
              try { ctl.close(); } catch { /* closed */ }
            };
            // A real fetch rejects its read on an abort, as a Stop does.
            init?.signal?.addEventListener("abort", () => {
              try { ctl.error(new DOMException("Aborted", "AbortError")); } catch { /* closed */ }
            });
            send({ type: "message_start", messageId: "m-1" });
            send({ type: "delta", messageId: "m-1", content: "Here is the email.\n\n" });
            firstCards.forEach((c, i) => {
              send({ type: "tool_start", id: `t-${i}`, name: "send_email", args: {} });
              send({ type: "custom", name: "confirmation_requested", value: {
                title: c.title, detail: "From Work · jane@acme.test · Rates for May",
                request_id: c.request_id, reply: c.reply,
              } });
            });
            if (cutFirstStream) {
              // A cut with no `done`: the run goes on, and the server lists it.
              liveThread = String(body.threadId);
              end();
              return;
            }
            await steeredOnce;
            // The steer names no card, so it closes each one as REVISED (`close_on_steer`).
            firstCards.forEach((c, i) => {
              if (closes && !closes.includes(c.request_id)) return;
              send({ type: "custom", name: "confirmation_resolved", value: { request_id: c.request_id, answer: "REVISED" } });
              send({ type: "tool_end", id: `t-${i}`, name: "send_email", success: true,
                     result: "The member wrote in the chat while the card was open." });
            });
            if (failAfterSteer) {
              send({ type: "error", content: "The model call failed." });
              end();
              return;
            }
            await release;
            newCards.forEach((c, i) => {
              send({ type: "tool_start", id: `n-${i}`, name: "send_email", args: {} });
              send({ type: "custom", name: "confirmation_requested", value: {
                title: c.title, detail: "From Work · jane@acme.test · Rates for May",
                request_id: c.request_id, reply: c.reply,
              } });
            });
            // The run waits on the new cards. The stream stays open.
            await finish;
            send({ type: "done", run_id: "r-1" });
            end();
          },
        });
        return new Response(stream, { status: 200, headers: { "content-type": "text/event-stream" } });
      }
      return orig(input, init);
    };
  }, {
    steer: options.steer ?? STEER, firstCards, newCards,
    closes: options.closes ?? null, failAfterSteer: !!options.failAfterSteer,
    cutFirstStream: !!options.cutFirstStream, refuseSteer: !!options.refuseSteer,
    answerFailsOnce: !!options.answerFailsOnce, restMessage: options.restMessage ?? null,
  });
  await page.route("**/api/agent/list", (r) => r.fulfill({ json: [] }));
  await page.route("**/api/models/all", (r) => r.fulfill({ json: { models: [], source: "mock" } }));
  await page.route(/.*\/api\/integrations\/status.*/, (r) => r.fulfill({ json: [] }));
  await page.route("**/api/memory/**", (r) => r.fulfill({ json: [] }));
  // Task 5536: the card asks the gateway for its formatted view. An empty
  // answer draws the text as written, with no work on the dev server.
  await page.route("**/api/email/markdown/preview", (r) =>
    r.fulfill({ json: options.previewHtml ? { html: options.previewHtml } : {} }));
}

async function openCard(page: Page, firstCards: StubCard[], newCards: StubCard[], options: StubOptions = {}) {
  await page.setViewportSize({ width: 1440, height: 900 });
  await install(page, firstCards, newCards, options);
  await page.goto("/chat");
  const picker = page.getByText("New session", { exact: true });
  const box = page.getByRole("textbox", { name: /^Message / });
  await expect(picker.or(box)).toBeVisible({ timeout: 60_000 });
  if (await picker.isVisible()) {
    await page.getByRole("button", { name: /General-purpose AI company brain/i }).click();
  }
  await expect(box).toBeEnabled({ timeout: 30_000 });
  await box.fill("Write to Kim about the May rates.");
  await page.getByRole("button", { name: "Send", exact: true }).click();
  await expect(page.locator("[data-new-mail-card]")).toBeVisible({ timeout: 15_000 });
  return box;
}

/** Task 5909: click in the middle of the card's text and type a word. The
 *  text box itself takes the click: no "Edit text" first, no second copy.
 *  Returns the text that Send must carry. */
async function typeInTheMiddle(page: Page, scope: Page | Locator, name: string, before: string, word: string): Promise<string> {
  const body = scope.locator("[data-mail-body]").first();
  await body.waitFor();
  await expect(body.getByRole("button", { name: "Edit text" })).toHaveCount(0);
  await expect(body.locator("[data-mail-preview]")).toHaveCount(0);
  const box = scope.getByRole("textbox", { name });
  await expect(box).toHaveCount(1);
  await expect(box).toHaveValue(before);
  // The app's own type, not monospace, and no resize handle.
  expect(await box.evaluate((el) => getComputedStyle(el).resize)).toBe("none");
  expect(await box.evaluate((el) => getComputedStyle(el).fontFamily)).not.toMatch(/mono/i);
  const bb = (await box.boundingBox())!;
  await box.click({ position: { x: bb.width / 2, y: bb.height / 2 } });
  const at = await box.evaluate((el) => (el as HTMLTextAreaElement).selectionStart);
  expect(at).toBeGreaterThan(0);
  expect(at).toBeLessThan(before.length);
  await page.keyboard.type(word);
  const want = before.slice(0, at) + word + before.slice(at);
  await expect(box).toHaveValue(want);
  return want;
}

/** True when *answer* carries *text*, as JSON or as JSON inside a string. */
function carries(answer: unknown, text: string): boolean {
  const s = JSON.stringify(answer);
  const once = JSON.stringify(text).slice(1, -1);
  return s.includes(once) || s.includes(JSON.stringify(once).slice(1, -1));
}

test.describe("a redraft through the chat keeps the member's edits", () => {
  test.describe.configure({ timeout: 120_000 });

  test("edit the card, ask in the chat, and read Draft 2 in place", async ({ page }) => {
    const box = await openCard(page,
      [stubCard(OLD, `Email to ${KIM}`, form(FIRST))],
      [stubCard(NEW, `Email to ${KIM}`, form(SHORTER, { revises: OLD, draft: 2, ...KEPT }))]);
    // While the card is open, the composer names the email a message changes.
    await expect(page.locator("[data-redraft-changing]")).toHaveText("Changing: Email to Kim");

    // The member edits the text, then asks for a change in the chat.
    await (await cardText(page, "Email text")).fill(EDITED);
    // P1: the member takes the always-copy colleague out.
    await page.getByRole("checkbox", { name: `Send to ${GEO}` }).uncheck();
    await box.fill(STEER);
    // The composer's own Send: the card has a Send of its own.
    await page.locator('[data-chat-primary="send"]').click();

    // The steer carried the member's own version of the card.
    await expect.poll(() => page.evaluate(() => (window as unknown as { __steers: unknown[] }).__steers.length)).toBe(1);
    const [sent] = await page.evaluate(() => (window as unknown as { __steers: { cardDraft?: unknown }[] }).__steers);
    expect(sent.cardDraft).toEqual([{
      request_id: OLD, subject: "Rates for May", body: EDITED, to: [KIM], cc: [], bcc: [],
    }]);

    // The closed card keeps its slot, with no buttons.
    const slot = page.locator('[data-redraft-slot="updating"]');
    await expect(slot).toHaveText("Updating the draft…");
    const card = page.locator("[data-confirmation-card]");
    await expect(card).toHaveCount(1);
    await expect(card.getByRole("button")).toHaveCount(0);

    // The new draft takes the same slot, as Draft 2, with a Changed: line
    // from the member's own version.
    await page.evaluate(() => (window as unknown as { __release: () => void }).__release());
    await expect(page.locator("[data-redraft-label]")).toHaveText("Draft 2");
    await expect(page.locator("[data-confirmation-card]")).toHaveCount(1);
    await expect(slot).toHaveCount(0);
    const changed = page.locator("[data-redraft-changed]");
    await expect(changed).toContainText("Changed:");
    await expect(changed.locator("del").first()).toBeVisible();
    await expect(changed.locator("mark").first()).toBeVisible();
    await expect((await cardText(page, "Email text"))).toHaveValue(SHORTER);
    // P1: the new card offers the colleague again, and the colleague stays
    // unticked. One click would otherwise send to a person the member removed.
    await expect(page.getByRole("checkbox", { name: `Send to ${GEO}` })).not.toBeChecked();
    await expect(page.getByRole("checkbox", { name: `Send to ${KIM}` })).toBeChecked();
    await expect(page.locator("[data-redraft-kept-out]")).toHaveText(NOTE);
    // The line reads cleanly: no semicolon, and a word on each side of a comma.
    await expect(changed).not.toContainText(";");
  });

  test("one message closes two cards, and the colleague stays unticked on the new card", async ({ page }) => {
    // Path 1 of the review: the gateway links neither new card ("many"), so no
    // card takes a slot by its link. The gateway still starts Geo unticked.
    const bobPeople = { to: [BOB], cc: [] as string[] };
    const box = await openCard(page,
      [stubCard(OLD, `Email to ${KIM}`, form(FIRST)), stubCard(OLD_BOB, `Email to ${BOB}`, form(FIRST, {}, bobPeople))],
      [stubCard(NEW_BOB, `Email to ${BOB}`, form(SHORTER, {}, bobPeople)), stubCard(NEW, `Email to ${KIM}`, form(SHORTER, KEPT))]);
    // The member unticks Geo on Kim's card, then asks for a change.
    await page.getByRole("tab", { name: /Kim/ }).click();
    await page.getByRole("checkbox", { name: `Send to ${GEO}` }).uncheck();
    await box.fill(STEER);
    await page.locator('[data-chat-primary="send"]').click();
    await expect.poll(() => page.evaluate(() => (window as unknown as { __steers: unknown[] }).__steers.length)).toBe(1);
    const [sent] = await page.evaluate(() => (window as unknown as { __steers: { cardDraft?: { request_id: string; cc: string[] }[] }[] }).__steers);
    expect(sent.cardDraft?.map((d) => d.request_id).sort()).toEqual([OLD, OLD_BOB].sort());
    expect(sent.cardDraft?.find((d) => d.request_id === OLD)?.cc).toEqual([]);
    // Both slots wait: the row says so, and never "0 to approve".
    await expect(page.locator("[data-card-tabs-count]")).toHaveText("Updating 2 drafts");
    await page.evaluate(() => (window as unknown as { __release: () => void }).__release());
    // Each new card took a slot. No slot is left beside the drafts that came.
    await expect(page.locator("[data-card-tabs-count]")).toHaveText("2 to approve");
    await expect(page.locator("[data-redraft-slot]")).toHaveCount(0);
    await page.getByRole("tab", { name: /Kim/ }).click();
    await expect((await cardText(page, "Email text"))).toHaveValue(SHORTER);
    await expect(page.getByRole("checkbox", { name: `Send to ${GEO}` })).not.toBeChecked();
    await expect(page.getByRole("checkbox", { name: `Send to ${KIM}` })).toBeChecked();
    await expect(page.locator("[data-redraft-kept-out]")).toHaveText(NOTE);
  });

  test("a new email to Carol in the same message shows as its own card, and Kim's Draft 2 keeps its slot", async ({ page }) => {
    // P1 of the review of fix round 2. The member unticks Geo, then asks for
    // a new email to Carol AND a change of Kim's card. The model draws
    // Carol's card first. The gateway gives it no link (its To is not Kim's),
    // and starts Geo unticked on it too: the always-copy rule names Geo.
    const carolPeople = { to: [CAROL], cc: [GEO] };
    const carolKept = { ticked: { reply: { to: [CAROL], cc: [] }, reply_all: { to: [CAROL], cc: [] } }, unticked: [GEO] };
    const box = await openCard(page,
      [stubCard(OLD, `Email to ${KIM}`, form(FIRST))],
      [stubCard(CAROL_ID, `Email to ${CAROL}`, { ...form(LATE, carolKept, carolPeople), subject: "Running late" }),
       stubCard(NEW, `Email to ${KIM}`, form(SHORTER, { revises: OLD, draft: 2, ...KEPT }))],
      { steer: MIXED });
    await (await cardText(page, "Email text")).fill(EDITED);
    await page.getByRole("checkbox", { name: `Send to ${GEO}` }).uncheck();
    await box.fill(MIXED);
    await page.locator('[data-chat-primary="send"]').click();
    await expect.poll(() => page.evaluate(() => (window as unknown as { __steers: unknown[] }).__steers.length)).toBe(1);
    await expect(page.locator('[data-redraft-slot="updating"]')).toHaveText("Updating the draft…");
    await page.evaluate(() => (window as unknown as { __release: () => void }).__release());
    // Two cards wait. No slot is left: Kim's draft took Kim's slot.
    await expect(page.locator("[data-card-tabs-count]")).toHaveText("2 to approve");
    await expect(page.locator("[data-redraft-slot]")).toHaveCount(0);
    // Kim's tab: Draft 2, the Changed: line, and Geo still unticked.
    await page.getByRole("tab", { name: /Kim/ }).click();
    await expect(page.locator("[data-redraft-label]")).toHaveText("Draft 2");
    await expect(page.locator("[data-redraft-changed]")).toContainText("Changed:");
    await expect((await cardText(page, "Email text"))).toHaveValue(SHORTER);
    await expect(page.getByRole("checkbox", { name: `Send to ${GEO}` })).not.toBeChecked();
    await expect(page.getByRole("checkbox", { name: `Send to ${KIM}` })).toBeChecked();
    // Carol's tab: its own card, with no label and no Changed: line.
    await page.getByRole("tab", { name: /Carol/ }).click();
    await expect((await cardText(page, "Email text"))).toHaveValue(LATE);
    await expect(page.locator("[data-redraft-label]")).toHaveCount(0);
    await expect(page.locator("[data-redraft-changed]")).toHaveCount(0);
    await expect(page.getByRole("checkbox", { name: `Send to ${CAROL}` })).toBeChecked();
    await expect(page.getByRole("checkbox", { name: `Send to ${GEO}` })).not.toBeChecked();
    await expect(page.locator("[data-redraft-kept-out]")).toHaveText(NOTE);
  });

  // Fix round 4.
  const bobCard = () => stubCard(OLD_BOB, `Email to ${BOB}`, form(BOB_TEXT, {}, { to: [BOB], cc: [] }));
  const carolPeople = { to: [CAROL], cc: [GEO] };
  const carolKept = { ticked: { reply: { to: [CAROL], cc: [] }, reply_all: { to: [CAROL], cc: [] } }, unticked: [GEO] };
  const carolCard = () => stubCard(CAROL_ID, `Email to ${CAROL}`, { ...form(LATE, carolKept, carolPeople), subject: "Running late" });
  const steered = (page: Page) => expect.poll(() => page.evaluate(() => (window as unknown as { __steers: unknown[] }).__steers.length)).toBe(1);

  test("a Stop ends the slot, a blocking card stays, and the chat then claims nothing about the edits", async ({ page }) => {
    // P1 and P2 of the review of fix round 3. Only Kim's card closes.
    const box = await openCard(page, [stubCard(OLD, `Email to ${KIM}`, form(FIRST)), bobCard()], [], { steer: ONLY_KIM, closes: [OLD] });
    await expect(page.locator("[data-redraft-changing]")).toHaveText("Changing: 2 emails");
    await box.fill(ONLY_KIM);
    await page.locator('[data-chat-primary="send"]').click();
    await steered(page);
    // Fix round 5: the shown card turned into a slot, so the view goes to the
    // card that waits on the member, Bob's.
    const text = (await cardText(page, "Email text"));
    await expect(text).toHaveValue(BOB_TEXT);
    await expect(page.locator("[data-card-tabs-count]")).toHaveText("1 to approve");
    await expect(page.locator("[data-redraft-changing]")).toHaveText("Changing: Email to Bob");
    await page.locator('[data-chat-primary="stop"]').click();
    // The slot ends. It reads its end line, and then it closes.
    const slot = page.locator("[data-redraft-slot]");
    await page.getByRole("tab", { name: /Kim/ }).click();
    await expect(page.locator('[data-redraft-slot="unchanged"]')).toHaveText(NOT_CHANGED);
    await expect(slot).toHaveCount(0, { timeout: 8000 });
    // Bob's card waits still. A plain send carries no version, so the composer
    // names no email, and the nudge says what a request now does.
    await expect(text).toHaveValue(BOB_TEXT);
    await expect(page.locator("[data-redraft-changing]")).toHaveCount(0);
    await text.fill("Hi Bob,\n\nMy own words.");
    await expect(page.locator('[data-new-mail-nudge="edited-at-rest"]')).toContainText("starts again from the assistant's draft");
    await expect(page.locator("[data-nudge-chip]")).toHaveCount(0);
  });

  test("a failed model call ends the slot", async ({ page }) => {
    const box = await openCard(page, [stubCard(OLD, `Email to ${KIM}`, form(FIRST))], [], { failAfterSteer: true });
    await box.fill(STEER);
    await page.locator('[data-chat-primary="send"]').click();
    await steered(page);
    await expect(page.locator('[data-redraft-slot="unchanged"]')).toHaveText(NOT_CHANGED);
    await expect(page.locator("[data-redraft-slot]")).toHaveCount(0, { timeout: 8000 });
  });

  test("a run that ends on the attach stream ends the slot", async ({ page }) => {
    // The stream was cut, and the chat attached to the live run. A `done` on
    // the attach stream emits no `onRunFinalized`, so the run's rest must end it.
    const box = await openCard(page, [stubCard(OLD, `Email to ${KIM}`, form(FIRST))], [], { cutFirstStream: true });
    await expect.poll(() => page.evaluate(() => Number((window as unknown as { __attached: number }).__attached)), { timeout: 30_000 }).toBeGreaterThanOrEqual(1);
    await box.fill(STEER);
    await page.locator('[data-chat-primary="send"]').click();
    await steered(page);
    await expect(page.locator("[data-redraft-slot]")).toHaveText("Updating the draft…");
    await page.evaluate(() => (window as unknown as { __finish: () => void }).__finish());
    await expect(page.locator('[data-redraft-slot="unchanged"]')).toHaveText(NOT_CHANGED);
    await expect(page.locator("[data-redraft-slot]")).toHaveCount(0, { timeout: 8000 });
  });

  test("a new email to Carol alone: the view goes to her card, and Kim's slot says that it did not change", async ({ page }) => {
    // P1 and P2 of the review of fix round 3. The model draws only Carol's card.
    const box = await openCard(page, [stubCard(OLD, `Email to ${KIM}`, form(FIRST))], [carolCard()], { steer: ALSO });
    await box.fill(ALSO);
    await page.locator('[data-chat-primary="send"]').click();
    await steered(page);
    await expect(page.locator("[data-redraft-slot]")).toHaveText("Updating the draft…");
    await page.evaluate(() => (window as unknown as { __release: () => void }).__release());
    // The run waits on the member at Carol's card, so the view shows it.
    await expect((await cardText(page, "Email text"))).toHaveValue(LATE);
    await expect(page.locator("[data-card-tabs-count]")).toHaveText("1 to approve");
    await expect(page.locator("[data-redraft-changing]")).toHaveText("Changing: Email to Carol");
    // The member can go back to the slot, and it stays in view.
    await page.getByRole("tab", { name: /Kim/ }).click();
    await expect(page.locator("[data-redraft-slot]")).toHaveText("Updating the draft…");
    // The run ends with no new draft of Kim's card, and the member reads so.
    await page.evaluate(() => (window as unknown as { __finish: () => void }).__finish());
    await expect(page.locator('[data-redraft-slot="unchanged"]')).toHaveText(NOT_CHANGED);
    await expect(page.locator("[data-redraft-slot]")).toHaveCount(0, { timeout: 8000 });
  });

  test("a change of tab keeps an untick and the text, and Send does not go to that person", async ({ page }) => {
    // P2 of the review of fix round 3, and a path to mail.
    await openCard(page, [stubCard(OLD, `Email to ${KIM}`, form(FIRST)), bobCard()], []);
    await page.getByRole("tab", { name: /Kim/ }).click();
    const text = (await cardText(page, "Email text"));
    await text.fill(EDITED);
    await page.getByRole("checkbox", { name: `Send to ${GEO}` }).uncheck();
    await page.getByRole("tab", { name: /Bob/ }).click();
    await expect(text).toHaveValue(BOB_TEXT);
    await page.getByRole("tab", { name: /Kim/ }).click();
    await expect(text).toHaveValue(EDITED);
    await expect(page.getByRole("checkbox", { name: `Send to ${GEO}` })).not.toBeChecked();
    await expect(page.getByRole("checkbox", { name: `Send to ${KIM}` })).toBeChecked();
    // The card arms again after a change of tab (`ARM_MS`).
    await page.waitForTimeout(600);
    await page.locator("[data-reply-send]").click();
    await expect.poll(() => page.evaluate(() => (window as unknown as { __answers: unknown[] }).__answers.length)).toBe(1);
    const [answer] = await page.evaluate(() => (window as unknown as { __answers: unknown[] }).__answers);
    expect(JSON.stringify(answer)).not.toContain(GEO);
    expect(JSON.stringify(answer)).toContain("Call me on Friday");
  });

  test("a chat switch keeps an untick and the text, and Send does not go to that person (task 1893)", async ({ page }) => {
    // The edits of each thread live in `chatStore`, beside the card log. A switch resets the queue, and the
    // log redraws the waiting card from the server's form. Without the kept edits, Geo came back ticked,
    // and one click sent to that person.
    await openCard(page, [stubCard(OLD, `Email to ${KIM}`, form(FIRST)), bobCard()], []);
    await page.getByRole("tab", { name: /Kim/ }).click();
    const text = (await cardText(page, "Email text"));
    await text.fill(EDITED);
    await page.getByRole("checkbox", { name: `Send to ${GEO}` }).uncheck();
    // Another chat, then back to this one.
    await page.getByRole("button", { name: "+ New conversation" }).click();
    await page.getByRole("button", { name: /General-purpose AI company brain/i }).click();
    await expect(page.locator("[data-new-mail-card]")).toHaveCount(0, { timeout: 10_000 });
    // The first conversation is the one whose run still waits on the card: its row shows the working icon.
    await page.getByRole("img", { name: "Assistant is working" }).first().click();
    await expect(page.locator("[data-new-mail-card]")).toBeVisible({ timeout: 15_000 });
    await page.getByRole("tab", { name: /Kim/ }).click();
    await expect(text).toHaveValue(EDITED);
    await expect(page.getByRole("checkbox", { name: `Send to ${GEO}` })).not.toBeChecked();
    await expect(page.getByRole("checkbox", { name: `Send to ${KIM}` })).toBeChecked();
    await page.waitForTimeout(600);
    await page.locator("[data-reply-send]").click();
    await expect.poll(() => page.evaluate(() => (window as unknown as { __answers: unknown[] }).__answers.length)).toBe(1);
    const [answer] = await page.evaluate(() => (window as unknown as { __answers: unknown[] }).__answers);
    expect(JSON.stringify(answer)).not.toContain(GEO);
    expect(JSON.stringify(answer)).toContain("Call me on Friday");
  });

  test("a change of tab keeps the version that a steer carries", async ({ page }) => {
    // The form used to report its start on the remount, and that deleted the
    // kept version. So the next steer carried Geo as ticked.
    const box = await openCard(page, [stubCard(OLD, `Email to ${KIM}`, form(FIRST)), bobCard()], []);
    await page.getByRole("tab", { name: /Kim/ }).click();
    await (await cardText(page, "Email text")).fill(EDITED);
    await page.getByRole("checkbox", { name: `Send to ${GEO}` }).uncheck();
    await page.getByRole("tab", { name: /Bob/ }).click();
    await page.getByRole("tab", { name: /Kim/ }).click();
    await box.fill(STEER);
    await page.locator('[data-chat-primary="send"]').click();
    await steered(page);
    const [sent] = await page.evaluate(() => (window as unknown as { __steers: { cardDraft?: { request_id: string; cc: string[]; body: string }[] }[] }).__steers);
    const kim = sent.cardDraft?.find((d) => d.request_id === OLD);
    expect(kim?.cc).toEqual([]);
    expect(kim?.body).toBe(EDITED);
  });
  // Fix round 5.
  const geoOf = (page: Page) => page.getByRole("checkbox", { name: `Send to ${GEO}` });
  const bobWithGeo = () => stubCard(OLD_BOB, `Email to ${BOB}`, form(BOB_TEXT, {}, { to: [BOB], cc: [GEO] }));
  const BOB_EDITED = "Hi Bob,\n\nThe spare parts ship on Monday. I will call you.";
  const answersOf = (page: Page) => page.evaluate(() => (window as unknown as { __answers: unknown[] }).__answers);
  const release = (page: Page) => page.evaluate(() => (window as unknown as { __release: () => void }).__release());

  test("a revise that did not run: the old card comes back in place with the edits, and the next message carries them", async ({ page }) => {
    // The verifier's P2-1 and the review's first P2 of fix round 4. Two 503s at
    // the revise: the tool asks the SAME card again, with `reopened`.
    const box = await openCard(page, [stubCard(OLD, `Email to ${KIM}`, form(FIRST))],
      [stubCard(OLD, `Email to ${KIM}`, form(FIRST, { reopened: true }))]);
    const text = (await cardText(page, "Email text"));
    await text.fill(EDITED);
    await geoOf(page).uncheck();
    await box.fill(STEER);
    await page.locator('[data-chat-primary="send"]').click();
    await steered(page);
    await expect(page.locator("[data-redraft-slot]")).toHaveText("Updating the draft…");
    await release(page);
    // The card is back in place, with the member's text and Geo still unticked.
    await expect(page.locator("[data-redraft-slot]")).toHaveCount(0);
    await expect(page.locator("[data-redraft-reopened]")).toContainText("did not reach the assistant");
    // Fix round 6: the form started from the kept edits, so it says so.
    await expect(page.locator("[data-redraft-reopened]")).toHaveAttribute("data-redraft-reopened", "kept");
    await expect(page.locator("[data-redraft-reopened]")).toContainText("Your edits are still on this card.");
    await expect(text).toHaveValue(EDITED);
    await expect(geoOf(page)).not.toBeChecked();
    // The next message is a steer again, and it carries the edits.
    await box.fill(STEER);
    await page.locator('[data-chat-primary="send"]').click();
    await expect.poll(() => page.evaluate(() => (window as unknown as { __steers: unknown[] }).__steers.length)).toBe(2);
    const steers = await page.evaluate(() => (window as unknown as { __steers: { cardDraft?: { request_id: string; cc: string[]; body: string }[] }[] }).__steers);
    const kim = steers[1].cardDraft?.find((d) => d.request_id === OLD);
    expect(kim?.cc).toEqual([]);
    expect(kim?.body).toBe(EDITED);
  });

  test("a steer about Kim keeps Bob's edits, and Send on Bob does not name Geo", async ({ page }) => {
    // The review's P1 of fix round 4, path 1. The steer adds a bubble, and the
    // queue mounts again under it.
    const box = await openCard(page, [stubCard(OLD, `Email to ${KIM}`, form(FIRST)), bobWithGeo()], [],
      { steer: ONLY_KIM, closes: [OLD] });
    await page.getByRole("tab", { name: /Bob/ }).click();
    const text = (await cardText(page, "Email text"));
    await text.fill(BOB_EDITED);
    await geoOf(page).uncheck();
    await box.fill(ONLY_KIM);
    await page.locator('[data-chat-primary="send"]').click();
    await steered(page);
    await expect(page.locator("[data-card-tabs-count]")).toHaveText("1 to approve");
    await page.getByRole("tab", { name: /Bob/ }).click();
    await expect(text).toHaveValue(BOB_EDITED);
    await expect(geoOf(page)).not.toBeChecked();
    await page.waitForTimeout(600);
    await page.locator("[data-reply-send]").click();
    await expect.poll(() => answersOf(page).then((a) => a.length)).toBe(1);
    const [answer] = await answersOf(page);
    expect(JSON.stringify(answer)).not.toContain(GEO);
    expect(JSON.stringify(answer)).toContain("I will call you.");
  });

  test("task 5909: click in the middle of the email text, type a word, Send carries it there", async ({ page }) => {
    await openCard(page, [stubCard(OLD, `Email to ${KIM}`, form(FIRST))], []);
    const want = await typeInTheMiddle(page, page, "Email text", FIRST, " kindly ");
    await page.waitForTimeout(600);
    await page.locator("[data-reply-send]").click();
    await expect.poll(() => answersOf(page).then((a) => a.length)).toBe(1);
    const [answer] = await answersOf(page);
    expect(carries(answer, want)).toBe(true);
  });

  test("task 5909: a click on a link of the formatted email opens the link, not the text box", async ({ page }) => {
    // `__init__` keeps this text out of the rich editor, so the preview of PR 1 shows it.
    const marked = "See the [plan](https://example.com/plan) for __init__ May.";
    const html = '<p>See the <a href="https://example.com/plan">plan</a> for __init__ May.</p>';
    await openCard(page, [stubCard(OLD, `Email to ${KIM}`, form(marked))], [], { previewHtml: html });
    await page.evaluate(() => {
      const w = window as unknown as { __opened: string[]; open: (u?: string) => null };
      w.__opened = [];
      w.open = (u?: string) => { w.__opened.push(String(u)); return null; };
    });
    const link = page.locator('[role="textbox"][aria-label="Email text"] a', { hasText: "plan" });
    await expect(link).toBeVisible({ timeout: 15_000 });
    // The chat composer holds the focus at the start. Its blur moves the
    // layout, and that drops a click that starts on it (a composer matter,
    // not this card). Blur it first, as a member who reads the card does.
    await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur());
    await page.waitForTimeout(300);
    await link.click();
    await expect.poll(() => page.evaluate(() => (window as unknown as { __opened: string[] }).__opened)).toEqual(["https://example.com/plan"]);
    // The preview stays, so the text shows once and no box opened.
    await expect(page.locator('textarea[aria-label="Email text"]')).toHaveCount(0);
    // A click on the words opens the box.
    await page.locator('[role="textbox"][aria-label="Email text"]').click({ position: { x: 4, y: 4 } });
    await expect(page.locator('textarea[aria-label="Email text"]')).toBeVisible();
    await expect(page.locator("[data-mail-rich]")).toHaveCount(0);
  });

  test("task 5909 PR 2: a formatted draft shows once, a click in a word and a key change that word, Send holds the other lines", async ({ page }) => {
    await openCard(page, [stubCard(OLD, `Email to ${KIM}`, form(RICH))], []);
    const body = page.locator("[data-mail-body]").first();
    const editor = await richEditor(page, "Email text");
    const want = await typeInWord(page, body, editor, "plan", "X");
    await page.waitForTimeout(600);
    await page.locator("[data-reply-send]").click();
    await expect.poll(() => answersOf(page).then((a) => a.length)).toBe(1);
    const [answer] = await answersOf(page);
    // The body of the answer is the mail, byte for byte, with the one key.
    expect(carries(answer, want)).toBe(true);
  });

  test("task 5909 PR 2: a press on the toolbar keeps the focus, and Bold makes the word bold in the sent text", async ({ page }) => {
    await openCard(page, [stubCard(OLD, `Email to ${KIM}`, form(RICH))], []);
    const body = page.locator("[data-mail-body]").first();
    const editor = await richEditor(page, "Email text");
    const at = await wordCentre(editor, "plan");
    await page.mouse.dblclick(at.x, at.y);
    await body.getByRole("button", { name: "Bold" }).click();
    // The text keeps the focus, so the member goes on typing.
    await expect(editor).toBeFocused();
    await expect(editor.locator("strong", { hasText: "plan" })).toBeVisible();
    await page.waitForTimeout(600);
    await page.locator("[data-reply-send]").click();
    await expect.poll(() => answersOf(page).then((a) => a.length)).toBe(1);
    const [answer] = await answersOf(page);
    expect(carries(answer, RICH.replace("the plan before", "the **plan** before"))).toBe(true);
  });

  test("task 5909 PR 2: a link of a formatted draft opens on a click, and a click on the words puts the cursor there", async ({ page }) => {
    const marked = "**Hi** Kim,\n\nSee the [plan](https://example.com/plan) for May.";
    await openCard(page, [stubCard(OLD, `Email to ${KIM}`, form(marked))], []);
    await page.evaluate(() => {
      const w = window as unknown as { __opened: string[]; open: (u?: string) => null };
      w.__opened = [];
      w.open = (u?: string) => { w.__opened.push(String(u)); return null; };
    });
    const editor = page.locator("[data-mail-rich]");
    await expect(editor).toBeVisible({ timeout: 20_000 });
    await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur());
    await page.waitForTimeout(300);
    // The words of the link and then its address show, as the recipient reads them.
    await expect(editor).toContainText("plan");
    await editor.locator("a", { hasText: "plan" }).click();
    await expect.poll(() => page.evaluate(() => (window as unknown as { __opened: string[] }).__opened)).toEqual(["https://example.com/plan"]);
    // A click on a word puts the cursor in the word, and no text box opens.
    const at = await wordCentre(editor, "for May");
    await page.mouse.click(at.x, at.y);
    await expect(editor).toBeFocused();
    await expect(page.locator('textarea[aria-label="Email text"]')).toHaveCount(0);
  });

  test("task 5909 PR 2: `__init__` in a formatted draft takes the text box, and the draft goes as typed", async ({ page }) => {
    const marked = "**Hi** Kim,\n\nUse __init__ in the code.\n\n- rates";
    await openCard(page, [stubCard(OLD, `Email to ${KIM}`, form(marked))], []);
    // The rich editor reads `__init__` as bold, and the converter does not. So the text box takes it.
    await page.waitForTimeout(1500);
    await expect(page.locator("[data-mail-rich]")).toHaveCount(0);
    const text = await cardText(page, "Email text");
    await expect(text).toHaveValue(marked);
    await text.click();
    await page.keyboard.press("Control+End");
    await page.keyboard.type(" ok");
    await page.waitForTimeout(600);
    await page.locator("[data-reply-send]").click();
    await expect.poll(() => answersOf(page).then((a) => a.length)).toBe(1);
    const [answer] = await answersOf(page);
    expect(carries(answer, `${marked} ok`)).toBe(true);
  });

  test("task 5909 PR 2: a typed < hands the text to the text box, and no key is lost", async ({ page }) => {
    await openCard(page, [stubCard(OLD, `Email to ${KIM}`, form(RICH))], []);
    const body = page.locator("[data-mail-body]").first();
    const editor = await richEditor(page, "Email text");
    const at = await wordCentre(editor, "plan");
    await page.mouse.click(at.x, at.y);
    const offset = await editor.evaluate(() => getSelection()?.anchorOffset ?? -1);
    await page.keyboard.type("<a");
    // The text box has it now, with the cursor after the last key.
    const box = page.locator('textarea[aria-label="Email text"]');
    await expect(box).toBeVisible();
    await expect(box).toBeFocused();
    await page.keyboard.type("b");
    const line = RICH_LINE.slice(0, offset) + "<ab" + RICH_LINE.slice(offset);
    await expect(box).toHaveValue(RICH.replace(RICH_LINE, line));
    await expect(body.locator("[data-mail-rich]")).toHaveCount(0);
  });

  test("task 5909 PR 2: a pasted script, an onerror attribute and a javascript: link leave nothing live", async ({ page }) => {
    await openCard(page, [stubCard(OLD, `Email to ${KIM}`, form(RICH))], []);
    const body = page.locator("[data-mail-body]").first();
    const editor = await richEditor(page, "Email text");
    const at = await wordCentre(editor, "plan");
    await page.mouse.click(at.x, at.y);
    await editor.evaluate((el) => {
      const w = window as unknown as { __pwned?: number };
      const dt = new DataTransfer();
      dt.setData("text/html",
        '<p>ok<script>window.__pwned=1</script><img src=x onerror="window.__pwned=2">' +
        '<a href="javascript:window.__pwned=3">bad</a> <a href="https://x.test/p">good</a></p>');
      dt.setData("text/plain", "ok bad good");
      el.dispatchEvent(new ClipboardEvent("paste", { clipboardData: dt, bubbles: true, cancelable: true }));
      w.__pwned = w.__pwned ?? 0;
    });
    await page.waitForTimeout(500);
    expect(await page.evaluate(() => (window as unknown as { __pwned?: number }).__pwned)).toBe(0);
    const html = await body.innerHTML();
    expect(html).not.toMatch(/<script|onerror|javascript:/i);
  });

  test("task 5909 PR 2: Tab in a list moves the focus and no item nests, and Send keeps both items", async ({ page }) => {
    await openCard(page, [stubCard(OLD, `Email to ${KIM}`, form(RICH))], []);
    const body = page.locator("[data-mail-body]").first();
    const editor = await richEditor(page, "Email text");
    const at = await wordCentre(editor, "dates");
    await page.mouse.click(at.x, at.y);
    await page.keyboard.press("Tab");
    await expect(editor.locator("li li")).toHaveCount(0);
    await expect(editor).not.toBeFocused();
    await expect(body.locator("textarea")).toHaveCount(0);
    await page.waitForTimeout(600);
    await page.locator("[data-reply-send]").click();
    await expect.poll(() => answersOf(page).then((a) => a.length)).toBe(1);
    const [answer] = await answersOf(page);
    expect(carries(answer, RICH)).toBe(true);
  });

  test("task 5909 PR 2: a pasted nested list goes to the text box with every item", async ({ page }) => {
    await openCard(page, [stubCard(OLD, `Email to ${KIM}`, form(RICH))], []);
    const editor = await richEditor(page, "Email text");
    const at = await wordCentre(editor, "dates");
    await page.mouse.click(at.x, at.y);
    await editor.evaluate((el) => {
      const dt = new DataTransfer();
      dt.setData("text/html", "<ul><li>alpha<ul><li>beta</li><li>gamma</li></ul></li><li>delta</li></ul>");
      dt.setData("text/plain", "alpha beta gamma delta");
      el.dispatchEvent(new ClipboardEvent("paste", { clipboardData: dt, bubbles: true, cancelable: true }));
    });
    const box = page.locator('textarea[aria-label="Email text"]');
    await expect(box).toBeVisible();
    for (const w of ["alpha", "beta", "gamma", "delta"]) await expect(box).toHaveValue(new RegExp(w));
    await page.waitForTimeout(600);
    await page.locator("[data-reply-send]").click();
    await expect.poll(() => answersOf(page).then((a) => a.length)).toBe(1);
    const [answer] = await answersOf(page);
    for (const w of ["alpha", "beta", "gamma", "delta"]) expect(JSON.stringify(answer)).toContain(w);
  });

  test("task 5909 PR 2: at the length limit a key does not count, and the cursor stays", async ({ page }) => {
    // Mutation: `lastSel` is read after `setContent` in MailRichEditor -> the cursor drifts -> red.
    const full = `${RICH} ${"word ".repeat(4000)}`.slice(0, 19_999).trimEnd();
    const body = full.padEnd(20_000, "x");
    await openCard(page, [stubCard(OLD, `Email to ${KIM}`, form(body))], []);
    const editor = await richEditor(page, "Email text");
    await editor.getByText(RICH_LINE).scrollIntoViewIfNeeded();
    const at = await wordCentre(editor, "plan");
    await page.mouse.click(at.x, at.y);
    const caret = () => editor.evaluate(() => getSelection()?.anchorOffset ?? -1);
    const before = await caret();
    expect(before).toBeGreaterThan(0);
    await page.keyboard.type("XQ");
    await expect(page.locator("[data-mail-too-long]")).toBeVisible();
    expect(await caret()).toBe(before);
    await page.locator("[data-reply-send]").click();
    await expect.poll(() => answersOf(page).then((x) => x.length)).toBe(1);
    expect(carries((await answersOf(page))[0], body)).toBe(true);
  });

  test("task 5909 PR 2: a change of tab keeps the edit of a formatted draft", async ({ page }) => {
    await openCard(page, [stubCard(OLD, `Email to ${KIM}`, form(RICH)), bobCard()], []);
    await page.getByRole("tab", { name: /Kim/ }).click();
    const body = page.locator("[data-mail-body]").first();
    const editor = await richEditor(page, "Email text");
    const want = await typeInWord(page, body, editor, "plan", "X");
    await page.getByRole("tab", { name: /Bob/ }).click();
    await expect(page.getByRole("textbox", { name: "Email text" })).toHaveValue(BOB_TEXT);
    await page.getByRole("tab", { name: /Kim/ }).click();
    const back = await richEditor(page, "Email text");
    await expect(back).toContainText(want.split("\n\n")[1]);
    await page.waitForTimeout(600);
    await page.locator("[data-reply-send]").click();
    await expect.poll(() => answersOf(page).then((a) => a.length)).toBe(1);
    const [answer] = await answersOf(page);
    expect(carries(answer, want)).toBe(true);
  });

  test("a failed Send brings the card back with the edits, and the next Send does not name Geo", async ({ page }) => {
    // Path 2: the answer gets a 503, and the card comes back (`restore`).
    await openCard(page, [stubCard(OLD, `Email to ${KIM}`, form(FIRST))], [], { answerFailsOnce: true });
    const text = (await cardText(page, "Email text"));
    await text.fill(EDITED);
    await geoOf(page).uncheck();
    await page.waitForTimeout(600);
    await page.locator("[data-reply-send]").click();
    await expect.poll(() => answersOf(page).then((a) => a.length)).toBe(1);
    await expect(text).toHaveValue(EDITED, { timeout: 15_000 });
    await expect(geoOf(page)).not.toBeChecked();
    await page.waitForTimeout(600);
    await page.locator("[data-reply-send]").click();
    await expect.poll(() => answersOf(page).then((a) => a.length)).toBe(2);
    const answers = await answersOf(page);
    expect(JSON.stringify(answers[1])).not.toContain(GEO);
    expect(JSON.stringify(answers[1])).toContain("Call me on Friday");
  });

  test("a refused steer keeps the edits on the card", async ({ page }) => {
    // Path 3: the bubble comes and goes, and the queue mounts again.
    const box = await openCard(page, [stubCard(OLD, `Email to ${KIM}`, form(FIRST))], [], { refuseSteer: true });
    const text = (await cardText(page, "Email text"));
    await text.fill(EDITED);
    await geoOf(page).uncheck();
    await box.fill(STEER);
    await page.locator('[data-chat-primary="send"]').click();
    await expect.poll(() => page.evaluate(() => (window as unknown as { __steers: unknown[] }).__steers.length)).toBe(1);
    await page.waitForTimeout(800);
    await expect(text).toHaveValue(EDITED);
    await expect(geoOf(page)).not.toBeChecked();
  });

  test("a card that came back with no kept edits asks the member to check it, after a tab flip too", async ({ page }) => {
    // The review's P2 of fix round 5. A new mount of the chat keeps no edits,
    // and its card log draws the card that came back from the server's form.
    // Mutation: show the kept line on each reopened form, or drop
    // `startedBare` from the form's report → red.
    await openCard(page, [stubCard(OLD, `Email to ${KIM}`, form(FIRST, { reopened: true })), bobWithGeo()], []);
    const line = page.locator("[data-redraft-reopened]");
    await expect(line).toHaveAttribute("data-redraft-reopened", "check");
    await expect(line).toContainText("Check the people and the text before you send.");
    await expect(line).not.toContainText("Your edits are still on this card");
    await expect(geoOf(page)).toBeChecked();
    // The member edits, flips to Bob and back. The edits stay, and so does the line.
    const text = (await cardText(page, "Email text"));
    await text.fill(EDITED);
    await geoOf(page).uncheck();
    await page.getByRole("tab", { name: /Bob/ }).click();
    await expect(text).toHaveValue(BOB_TEXT);
    await page.getByRole("tab", { name: /Kim/ }).click();
    await expect(text).toHaveValue(EDITED);
    await expect(geoOf(page)).not.toBeChecked();
    await expect(line).toHaveAttribute("data-redraft-reopened", "check");
  });

  test("a plain message at rest keeps the edits on the card", async ({ page }) => {
    // Path 4: after a Stop, a message starts a new run, and its bubble mounts
    // the queue again.
    const box = await openCard(page, [stubCard(OLD, `Email to ${KIM}`, form(FIRST)), bobWithGeo()], [],
      { steer: ONLY_KIM, closes: [OLD], restMessage: "thanks" });
    await page.getByRole("tab", { name: /Bob/ }).click();
    const text = (await cardText(page, "Email text"));
    await text.fill(BOB_EDITED);
    await geoOf(page).uncheck();
    await page.locator('[data-chat-primary="stop"]').click();
    await expect(page.locator('[data-new-mail-nudge="edited-at-rest"]')).toBeVisible();
    await box.fill("thanks");
    await page.locator('[data-chat-primary="send"]').click();
    await expect(page.getByText("Noted.").first()).toBeVisible({ timeout: 15_000 });
    await page.getByRole("tab", { name: /Bob/ }).click();
    await expect(text).toHaveValue(BOB_EDITED);
    await expect(geoOf(page)).not.toBeChecked();
  });
});
