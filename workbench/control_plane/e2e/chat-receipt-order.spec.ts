import { expect, test, type Page } from "@playwright/test";

/**
 * Task 5553 (owner, 2026-12-07): after the final answer, the chat drew the
 * "Approved" lines of cards that the member answered BEFORE it. A receipt
 * draws at its place in the turn, and the final answer is last
 * (`projects_ai_chat.md` §24.12).
 *
 * One run asks for two approvals and then answers. No gateway runs.
 */

const FIRST = "I will plan the calculator first.";
const SECOND = "The plan is in. Now I write the code files.";
const FINAL = "I have built and published the Cost Calculator.";
const card = (rid: string, title: string, detail: string) => ({
  type: "custom",
  name: "confirmation_requested",
  value: { title, detail, context: "", request_id: rid },
});
const STEPS = {
  one: card("a".repeat(32), "Build the calculator?", "6 parts. Build cost: not priced yet."),
  two: card("b".repeat(32), "Save the files?", "It changes the code files of the draft. Nothing goes live."),
};

async function install(page: Page, planOnly = false) {
  await page.addInitScript(
    ({ steps, first, second, final, planOnly }) => {
      window.localStorage.clear();
      const enc = new TextEncoder();
      const frame = (e: unknown) => enc.encode(`data: ${JSON.stringify(e)}\n\n`);
      const json = (body: unknown, status = 200) =>
        new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
      let answered: () => void = () => {};
      const next = () => new Promise<void>((r) => { answered = r; });
      const orig = window.fetch.bind(window);
      window.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
        if (url.includes("/api/agent/respond-input")) {
          setTimeout(() => answered(), 300);
          return json({ ok: true });
        }
        if (url.includes("/api/chat/active-sessions")) return json([]);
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
          const stream = new ReadableStream<Uint8Array>({
            async start(controller) {
              const say = (id: string, text: string) => {
                controller.enqueue(frame({ type: "message_start", messageId: id }));
                controller.enqueue(frame({ type: "delta", content: text, messageId: id }));
                controller.enqueue(frame({ type: "message_end", messageId: id }));
              };
              say("m-1", first);
              if (planOnly) {
                // A day plan is no write. Its card must still draw.
                const call = { id: "t-1", name: "my_tasks_plan_day", args: {} };
                controller.enqueue(frame({ type: "tool_start", ...call }));
                controller.enqueue(frame({ type: "tool_end", ...call, success: true, result: "09:00 Write the release note" }));
                say("m-9", final);
                controller.enqueue(frame({ type: "done" }));
                controller.close();
                return;
              }
              let wait = next();
              controller.enqueue(frame(steps.one));
              await wait;
              say("m-2", second);
              wait = next();
              controller.enqueue(frame(steps.two));
              await wait;
              say("m-3", final);
              controller.enqueue(frame({ type: "done" }));
              controller.close();
            },
          });
          return new Response(stream, { status: 200, headers: { "content-type": "text/event-stream" } });
        }
        return orig(input, init);
      };
    },
    { steps: STEPS, first: FIRST, second: SECOND, final: FINAL, planOnly },
  );
  await page.route("**/api/agent/list", (r) => r.fulfill({ json: [] }));
  await page.route("**/api/models/all", (r) => r.fulfill({ json: { models: [], source: "mock" } }));
  await page.route(/.*\/api\/integrations\/status.*/, (r) => r.fulfill({ json: [] }));
  await page.route("**/api/memory/**", (r) => r.fulfill({ json: [] }));
}

async function startTurn(page: Page, waitFor: string) {
  await page.goto("/chat");
  const picker = page.getByText("New session", { exact: true });
  const box = page.getByRole("textbox", { name: /^Message / });
  await expect(picker.or(box)).toBeVisible({ timeout: 60_000 });
  if (await picker.isVisible()) {
    await page.getByRole("button", { name: /General-purpose AI company brain/i }).click();
  }
  await expect(box).toBeEnabled({ timeout: 30_000 });
  await box.fill("Plan the release");
  await page.getByRole("button", { name: "Send", exact: true }).click();
  await expect(page.getByText(waitFor).first()).toBeVisible({ timeout: 15_000 });
}


/** The words as the answer draws them. The trail header repeats a step. */
const said = (page: Page, text: string) => page.getByRole("paragraph").filter({ hasText: text });
const line = (page: Page, text: string) => page.locator("[data-confirmation-receipt]").filter({ hasText: text });

const top = async (page: Page, text: string) => {
  const el = text.startsWith("Approved") ? line(page, text) : said(page, text);
  const box = await el.first().boundingBox();
  expect(box, text).not.toBeNull();
  return box!.y;
};

for (const width of [1280, 390]) {
  test(`each receipt draws where its card was answered, and the answer is last (${width}px)`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    await install(page);
    await startTurn(page, FIRST);
    await page.getByRole("button", { name: /^Approve/ }).first().click();
    await expect(said(page, SECOND)).toBeVisible({ timeout: 15_000 });
    await page.getByRole("button", { name: /^Approve/ }).first().click();
    await expect(said(page, FINAL)).toBeVisible({ timeout: 15_000 });
    const lines = page.locator("[data-confirmation-receipt]");
    await expect(lines).toHaveCount(2);
    const order = [
      await top(page, FIRST),
      await top(page, "Approved · 6 parts"),
      await top(page, SECOND),
      await top(page, "Approved · It changes the code files"),
      await top(page, FINAL),
    ];
    expect(order).toEqual([...order].sort((a, b) => a - b));
    if (process.env.CAPTURE_DIR) {
      await page.screenshot({ path: `${process.env.CAPTURE_DIR}/order-${width}.png` });
    }
  });
}

test("a turn with a day plan and no write still draws the plan card", async ({ page }) => {
  await install(page, true);
  await startTurn(page, FIRST);
  await expect(said(page, FINAL)).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText("Day plan").first()).toBeVisible();
});
