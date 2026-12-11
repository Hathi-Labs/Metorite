import { expect, test, type Page } from "@playwright/test";

/**
 * CO-19a (`chat_organization.md` §7.4), in a real browser against the dock:
 *
 * - Ctrl+Shift+Enter with a file moves the words and the file to a new chat
 *   in one press. The continue route gets `{"mode": "move"}`, the file uploads
 *   to the new chat, and the run starts there. The old chat gets no new turn.
 * - A move during a running reply leaves that reply running. Nothing cancels
 *   it, its stream is not aborted, and the new reply starts.
 * - Enter never moves a message, also with the flag on.
 * - With the flag off, Ctrl+Shift+Enter sends as before, and no entry shows.
 * - The newest message of a reply that made no write offers "Move to a new
 *   chat". The act removes the turn with the undo, then moves the words.
 *
 * The vitest twins are `src/lib/chatMove.test.ts` and
 * `src/lib/chatContinue.test.ts`. The server half is
 * `tests/unit/test_continue_move.py`. No gateway runs here: each request the
 * page makes has a stub, or fails at once.
 */

const MOVED_ID = "moved-chat-1";
const FIRST = "Plan the release";
const MOVED = "Draft the launch mail";

/** What the page asked of the stubs, in order. */
interface Call {
  kind: "run" | "continue" | "upload" | "cancel" | "supersede";
  threadId?: string;
  message?: string;
  body?: unknown;
  session?: string;
}

async function install(page: Page, moveOn = true, offerOn = false) {
  await page.addInitScript(({ movedId, moveOn, offerOn }) => {
    window.localStorage.clear();
    // The one assistant needs its flag and the full frame (`chatFlag.ts`).
    for (const k of ["cc-shell-chat", "cc-shell-bar", "cc-shell-nav"]) window.localStorage.setItem(k, "1");
    const w = window as unknown as Record<string, unknown>;
    const calls: Record<string, unknown>[] = [];
    w.__calls = calls;
    w.__firstAborted = false;
    w.__firstDone = false;
    let open: (() => void) | null = null;
    w.__release = () => open?.();
    const enc = new TextEncoder();
    const frame = (e: unknown) => enc.encode(`data: ${JSON.stringify(e)}\n\n`);
    const json = (body: unknown, status = 200) =>
      new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
    const whole = (id: string, text: string) =>
      new Response(
        new ReadableStream<Uint8Array>({
          start(c) {
            c.enqueue(frame({ type: "message_start", messageId: id }));
            c.enqueue(frame({ type: "delta", content: text, messageId: id }));
            c.enqueue(frame({ type: "message_end", messageId: id }));
            c.enqueue(frame({ type: "done" }));
            c.close();
          },
        }),
        { status: 200, headers: { "content-type": "text/event-stream" } },
      );
    const orig = window.fetch.bind(window);
    window.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      const method = (init?.method ?? "GET").toUpperCase();
      if (url.includes("/api/chat/active-sessions")) return json([]);
      // Before `/api/auth/me`, which this path also contains.
      if (url.includes("/api/auth/me/shell")) {
        return json({
          preset: null, answered: "skipped", pins: null, known: null, cardOrder: null, newOrder: null,
          chat_first_message_at: "2026-10-20T09:00:00.000Z", tour_seen_at: null, buddy_hello_at: null,
          openOn: null, chat_move: moveOn, chat_move_offer: offerOn,
        });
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
      const upload = url.match(/\/api\/agent\/workspace\/([^/]+)\/upload/);
      if (upload) {
        calls.push({ kind: "upload", session: decodeURIComponent(upload[1]) });
        return json([{ name: "brief.txt", path: "uploads/brief.txt", size: 12 }]);
      }
      const cont = url.match(/\/api\/chat\/sessions\/([^/]+)\/continue/);
      if (cont) {
        calls.push({ kind: "continue", session: decodeURIComponent(cont[1]), body: JSON.parse(String(init?.body ?? "null")) });
        return json({ session_id: movedId, text: "" });
      }
      const sup = url.match(/\/api\/chat\/sessions\/([^/]+)\/supersede/);
      if (sup) {
        calls.push({ kind: "supersede", session: decodeURIComponent(sup[1]), body: JSON.parse(String(init?.body ?? "null")) });
        return json({ ok: true, removed: [] });
      }
      if (url.includes("/api/chat/sessions")) {
        if (url.includes("/room")) return json({ detail: "not a room" }, 404);
        return method === "GET" ? json([]) : json({ ok: true, saved: 1, unchanged: [] });
      }
      if (url.includes("/api/agent/cancel")) {
        calls.push({ kind: "cancel" });
        return json({ ok: true });
      }
      if (url.includes("/api/agent/chat")) {
        const body = JSON.parse(String(init?.body ?? "{}"));
        if (body.reconnect) return json({}, 404);
        if (body.steerFollowUp) return json({ steered: false, followUp: false, reason: "nothing_pending" }, 202);
        calls.push({ kind: "run", threadId: body.threadId, message: body.message });
        if (body.threadId === movedId) return whole("m-moved", "Moved reply.");
        if (w.__holdFirst !== true) return whole("m-1", "Done with the plan.");
        // The first chat's run holds after its first words, until released.
        const signal = init?.signal;
        signal?.addEventListener("abort", () => { w.__firstAborted = true; });
        const gate = new Promise<void>((r) => { open = r; });
        return new Response(
          new ReadableStream<Uint8Array>({
            async start(c) {
              c.enqueue(frame({ type: "message_start", messageId: "m-1" }));
              c.enqueue(frame({ type: "delta", content: "Working on the plan. ", messageId: "m-1" }));
              await gate;
              if (signal?.aborted) { c.close(); return; }
              c.enqueue(frame({ type: "delta", content: "The due date is Friday.", messageId: "m-1" }));
              c.enqueue(frame({ type: "message_end", messageId: "m-1" }));
              c.enqueue(frame({ type: "done" }));
              w.__firstDone = true;
              c.close();
            },
          }),
          { status: 200, headers: { "content-type": "text/event-stream" } },
        );
      }
      return orig(input, init);
    };
  }, { movedId: MOVED_ID, moveOn, offerOn });
  await page.route("**/api/agent/list", (r) => r.fulfill({ json: [] }));
  await page.route("**/api/models/all", (r) => r.fulfill({ json: { models: [], source: "mock" } }));
  await page.route(/.*\/api\/integrations\/status.*/, (r) => r.fulfill({ json: [] }));
  await page.route("**/api/memory/**", (r) => r.fulfill({ json: [] }));
}

const panel = (page: Page) => page.locator("section[data-assistant]");
const composer = (page: Page) => panel(page).getByRole("textbox", { name: /^Message / });
const calls = (page: Page) => page.evaluate(() => (window as unknown as { __calls: Call[] }).__calls);
const flag = (page: Page, name: string) =>
  page.evaluate((n) => (window as unknown as Record<string, unknown>)[n], name);

async function openDock(
  page: Page,
  opts: { holdFirst?: boolean; moveOn?: boolean; offerOn?: boolean; width?: number } = {},
) {
  await page.setViewportSize({ width: opts.width ?? 1440, height: 900 });
  await install(page, opts.moveOn ?? true, opts.offerOn ?? false);
  if (opts.holdFirst) await page.addInitScript(() => { (window as unknown as Record<string, unknown>).__holdFirst = true; });
  if ((opts.width ?? 1440) < 640) {
    // A phone has no dock toggle. The chat opens in its full view.
    await page.goto("/chat");
    await expect(composer(page)).toBeEnabled({ timeout: 60_000 });
    return;
  }
  await page.goto("/");
  const toggle = page.getByRole("button", { name: "Open the chat beside the page" });
  await expect(toggle).toBeVisible({ timeout: 60_000 });
  await toggle.click();
  await expect(composer(page)).toBeEnabled({ timeout: 60_000 });
}

/** Send the first message with Send, and return the id of the first chat. */
async function sendFirst(page: Page, reply: string): Promise<string> {
  await composer(page).fill(FIRST);
  await composer(page).press("Enter");
  await expect(panel(page).getByText(reply).first()).toBeVisible({ timeout: 15_000 });
  const run = (await calls(page)).find((c) => c.kind === "run");
  expect(run?.message).toBe(FIRST);
  return run!.threadId!;
}

test.describe("CO-19a: move a message to a new chat", () => {
  test.setTimeout(150_000);

  test("Ctrl+Shift+Enter moves the words and the file in one press, and the old chat holds no new turn", async ({ page }) => {
    await openDock(page);
    const oldId = await sendFirst(page, "Done with the plan.");

    await panel(page).locator('input[type="file"]').setInputFiles({
      name: "brief.txt", mimeType: "text/plain", buffer: Buffer.from("launch brief"),
    });
    await expect.poll(async () => (await calls(page)).filter((c) => c.kind === "upload").length).toBe(1);
    await composer(page).fill(MOVED);
    await composer(page).press("Control+Shift+Enter");

    // The route took the move, for the old chat, with the mode and the code of
    // the key (CO-19b), and nothing else.
    await expect.poll(async () => (await calls(page)).some((c) => c.kind === "continue")).toBe(true);
    const cont = (await calls(page)).find((c) => c.kind === "continue")!;
    expect(cont.session).toBe(oldId);
    expect(cont.body).toEqual({ mode: "move", via: "key" });

    // The file uploads again to the new chat, and the run starts there with it.
    await expect.poll(async () => (await calls(page)).filter((c) => c.kind === "run" && c.threadId === MOVED_ID).length).toBe(1);
    const all = await calls(page);
    expect(all.filter((c) => c.kind === "upload").map((c) => c.session)).toEqual([oldId, MOVED_ID]);
    const moved = all.find((c) => c.kind === "run" && c.threadId === MOVED_ID)!;
    expect(moved.message).toContain(MOVED);
    expect(moved.message).toContain("brief.txt");
    await expect(panel(page).getByText("Moved reply.").first()).toBeVisible({ timeout: 15_000 });
    if (process.env.CAPTURE_DIR) {
      await panel(page).screenshot({ path: `${process.env.CAPTURE_DIR}/move-new-chat.png` });
    }

    // The old chat got no new turn: one run only, the first message.
    expect(all.filter((c) => c.kind === "run" && c.threadId === oldId).map((c) => c.message)).toEqual([FIRST]);
    // The new chat starts clean: the old turn does not show in it.
    await expect(panel(page).getByText("Done with the plan.")).toHaveCount(0);
  });

  test("a move during a running reply leaves that reply running, and the new reply starts", async ({ page }) => {
    await openDock(page, { holdFirst: true });
    const oldId = await sendFirst(page, "Working on the plan.");

    await composer(page).fill(MOVED);
    await composer(page).press("Control+Shift+Enter");
    await expect(panel(page).getByText("Moved reply.").first()).toBeVisible({ timeout: 15_000 });

    // The old run was not stopped and its stream was not aborted.
    const all = await calls(page);
    expect(all.some((c) => c.kind === "cancel")).toBe(false);
    expect(all.filter((c) => c.kind === "run" && c.threadId === oldId).map((c) => c.message)).toEqual([FIRST]);
    expect(await flag(page, "__firstAborted")).toBe(false);
    // Enter did not steer the words into the old reply either.
    expect(all.filter((c) => c.kind === "run").map((c) => c.message)).toEqual([FIRST, MOVED]);

    // The old reply runs on to its end.
    await page.evaluate(() => (window as unknown as { __release: () => void }).__release());
    await expect.poll(() => flag(page, "__firstDone")).toBe(true);
    expect(await flag(page, "__firstAborted")).toBe(false);
  });

  test("Enter never moves a message, also with the flag on", async ({ page }) => {
    await openDock(page);
    const oldId = await sendFirst(page, "Done with the plan.");
    await composer(page).fill(MOVED);
    await composer(page).press("Enter");
    await expect.poll(async () => (await calls(page)).filter((c) => c.kind === "run").length).toBe(2);
    const all = await calls(page);
    expect(all.some((c) => c.kind === "continue")).toBe(false);
    expect(all.filter((c) => c.kind === "run").map((c) => [c.threadId, c.message])).toEqual([
      [oldId, FIRST], [oldId, MOVED],
    ]);
  });

  test("with the flag off, Ctrl+Shift+Enter sends here as before, and no menu entry shows", async ({ page }) => {
    await openDock(page, { moveOn: false });
    const oldId = await sendFirst(page, "Done with the plan.");
    await expect(panel(page).getByRole("button", { name: "Move to a new chat" })).toHaveCount(0);
    await composer(page).fill(MOVED);
    await composer(page).press("Control+Shift+Enter");
    await expect.poll(async () => (await calls(page)).filter((c) => c.kind === "run").length).toBe(2);
    const all = await calls(page);
    expect(all.some((c) => c.kind === "continue")).toBe(false);
    expect(all.filter((c) => c.kind === "run").map((c) => c.threadId)).toEqual([oldId, oldId]);
  });

  test("the newest message of a reply with no write offers the move, and the undo runs first", async ({ page }) => {
    await openDock(page);
    const oldId = await sendFirst(page, "Done with the plan.");
    const entry = panel(page).getByRole("button", { name: "Move to a new chat" });
    await expect(entry).toHaveCount(1);
    if (process.env.CAPTURE_DIR) {
      await panel(page).screenshot({ path: `${process.env.CAPTURE_DIR}/move-entry.png` });
    }
    await entry.click();
    await expect.poll(async () => (await calls(page)).filter((c) => c.kind === "run" && c.threadId === MOVED_ID).length).toBe(1);
    const all = await calls(page);
    const kinds = all.map((c) => c.kind);
    expect(kinds.indexOf("supersede")).toBeLessThan(kinds.indexOf("continue"));
    const sup = all.find((c) => c.kind === "supersede")!;
    expect(sup.session).toBe(oldId);
    expect(all.find((c) => c.kind === "run" && c.threadId === MOVED_ID)!.message).toBe(FIRST);
    expect(all.find((c) => c.kind === "continue")!.body).toEqual({ mode: "move", via: "menu" });
  });
});

/** A new request on a subject that the first chat never named. */
const REQUEST = "Draft a lease renewal letter to the landlord for the Pune office";
/** A follow-up of the first chat. */
const FOLLOW_UP = "what happens if we ship the release late on Friday";

const offerLine = (page: Page) => panel(page).locator("[data-move-offer]");

test.describe("CO-19b: the offer line of a new request", () => {
  test.setTimeout(150_000);

  test("a new request shows the line, and a tap moves it as Ctrl+Shift+Enter does", async ({ page }) => {
    await openDock(page, { offerOn: true });
    const oldId = await sendFirst(page, "Done with the plan.");
    await composer(page).fill(REQUEST);
    await expect(offerLine(page)).toHaveCount(1);
    await expect(offerLine(page)).toContainText("Looks like a new request");
    await expect(offerLine(page)).toContainText("Start it in a new chat");
    if (process.env.CAPTURE_DIR) {
      await panel(page).screenshot({ path: `${process.env.CAPTURE_DIR}/move-offer.png` });
    }
    await offerLine(page).click();
    await expect.poll(async () => (await calls(page)).filter((c) => c.kind === "run" && c.threadId === MOVED_ID).length).toBe(1);
    const all = await calls(page);
    const cont = all.find((c) => c.kind === "continue")!;
    expect(cont.session).toBe(oldId);
    expect(cont.body).toEqual({ mode: "move", via: "offer" });
    expect(all.find((c) => c.kind === "run" && c.threadId === MOVED_ID)!.message).toBe(REQUEST);
    expect(all.filter((c) => c.kind === "run" && c.threadId === oldId).map((c) => c.message)).toEqual([FIRST]);
  });

  test("a follow-up shows no line, and Enter with the line shown never moves", async ({ page }) => {
    await openDock(page, { offerOn: true });
    const oldId = await sendFirst(page, "Done with the plan.");
    await composer(page).fill(FOLLOW_UP);
    await expect(offerLine(page)).toHaveCount(0);
    await composer(page).fill(REQUEST);
    await expect(offerLine(page)).toHaveCount(1);
    await composer(page).press("Enter");
    await expect.poll(async () => (await calls(page)).filter((c) => c.kind === "run").length).toBe(2);
    const all = await calls(page);
    expect(all.some((c) => c.kind === "continue")).toBe(false);
    expect(all.filter((c) => c.kind === "run").map((c) => [c.threadId, c.message])).toEqual([
      [oldId, FIRST], [oldId, REQUEST],
    ]);
  });

  test("during a running reply the line reads 'Start it alongside', and the reply runs on", async ({ page }) => {
    await openDock(page, { offerOn: true, holdFirst: true });
    await sendFirst(page, "Working on the plan.");
    await composer(page).fill(REQUEST);
    await expect(offerLine(page)).toContainText("Start it alongside");
    await offerLine(page).click();
    await expect(panel(page).getByText("Moved reply.").first()).toBeVisible({ timeout: 15_000 });
    expect((await calls(page)).some((c) => c.kind === "cancel")).toBe(false);
    expect(await flag(page, "__firstAborted")).toBe(false);
  });

  test("with the offer flag off, no line shows", async ({ page }) => {
    await openDock(page, { offerOn: false });
    await sendFirst(page, "Done with the plan.");
    await composer(page).fill(REQUEST);
    await expect(composer(page)).toHaveValue(REQUEST);
    await expect(offerLine(page)).toHaveCount(0);
  });

  test("the line is one line on a phone at 390 px", async ({ page }) => {
    await openDock(page, { offerOn: true, width: 390 });
    await sendFirst(page, "Done with the plan.");
    await composer(page).fill(REQUEST);
    await expect(offerLine(page)).toHaveCount(1);
    const box = await offerLine(page).boundingBox();
    expect(box).not.toBeNull();
    expect(box!.width).toBeLessThanOrEqual(390);
    // One line of 11 px text sits in a 36 px tap row. Two lines would need more.
    expect(box!.height).toBeLessThanOrEqual(40);
    const act = offerLine(page).getByText("Start it in a new chat");
    const actBox = await act.boundingBox();
    expect(actBox!.x + actBox!.width).toBeLessThanOrEqual(box!.x + box!.width + 1);
    if (process.env.CAPTURE_DIR) {
      await panel(page).screenshot({ path: `${process.env.CAPTURE_DIR}/move-offer-390.png` });
    }
  });
});
