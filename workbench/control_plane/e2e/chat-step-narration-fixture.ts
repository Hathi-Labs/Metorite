import { expect, type Page } from "@playwright/test";

/**
 * The recorded runs of the step-line suite (task 5843,
 * `projects_ai_chat.md` §24.13): `chat-step-narration.spec.ts` asserts on
 * them, and `visual/step-narration.visual.ts` captures them. No model runs:
 * the page gets the events through a stubbed `/api/agent/chat`, as the BFF
 * route sends them, and the real client code draws them. The stream holds
 * after the third step starts, until `release(page)`, so a test can look at
 * the turn while it works.
 */

export const LINE_1 = "Found 4 purchase orders from Lutz for S14446. Now opening the newest one for the price.";
export const LINE_2 = "The newest is PO-1182 from 2 Dec. Now checking the price list for it.";
export const ANSWER = "The price on PO-1182 is ₹4,250 for each unit, 6% under the list price.";
export const ONE_STEP_ANSWER = "You have 3 open tasks due this week.";

type Ev = Record<string, unknown>;

const tool = (id: string, name: string, args: Ev, result: string): [Ev, Ev] => [
  { type: "tool_start", id, name, args },
  { type: "tool_end", id, name, args, success: true, result },
];
const text = (id: string, words: string): Ev[] => [
  { type: "message_start", messageId: id },
  { type: "delta", content: words, messageId: id },
  { type: "message_end", messageId: id },
];
const MARK: Ev = { type: "custom", name: "step_narration", value: { on: true } };

/** The events before the pause: two steps, two lines, and a third step running.
 *  With the flag on, the model marks each step line with `[step] ` (fix round
 *  2). With it off, the model gets no rule and writes no mark. */
export function multiStep(flag: boolean): { head: Ev[]; tail: Ev[] } {
  const mark = (words: string) => (flag ? `[step] ${words}` : words);
  const [s1, e1] = tool("t-1", "find_tasks", { query: "Lutz purchase orders S14446" }, "4 purchase orders");
  const [s2, e2] = tool("t-2", "read_email", { id: "po-1182" }, "PO-1182, 2 Dec");
  const [s3, e3] = tool("t-3", "task_detail", { task: "price list PO-1182" }, "list price 4,520");
  return {
    head: [...(flag ? [MARK] : []), s1, e1, ...text("m-1", mark(LINE_1)), s2, e2, ...text("m-2", mark(LINE_2)), s3],
    tail: [e3, ...text("m-3", ANSWER), { type: "done" }],
  };
}

export function oneStep(): { head: Ev[]; tail: Ev[] } {
  const [s1, e1] = tool("t-1", "list_tasks", { due: "this week" }, "3 tasks");
  return { head: [MARK, s1, e1, ...text("m-1", ONE_STEP_ANSWER)], tail: [{ type: "done" }] };
}

export async function install(page: Page, run: { head: Ev[]; tail: Ev[] }) {
  await page.addInitScript(
    ({ head, tail }) => {
      window.localStorage.clear();
      const w = window as unknown as Record<string, unknown>;
      let release: () => void = () => {};
      const gate = new Promise<void>((r) => { release = r; });
      w.__release = () => release();
      const enc = new TextEncoder();
      const frame = (e: unknown) => enc.encode(`data: ${JSON.stringify(e)}\n\n`);
      const json = (body: unknown, status = 200) =>
        new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
      const orig = window.fetch.bind(window);
      window.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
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
            async start(c) {
              for (const e of head) {
                c.enqueue(frame(e));
                await new Promise((r) => setTimeout(r, 60));
              }
              await gate;
              for (const e of tail) {
                c.enqueue(frame(e));
                await new Promise((r) => setTimeout(r, 60));
              }
              c.close();
            },
          });
          return new Response(stream, { status: 200, headers: { "content-type": "text/event-stream" } });
        }
        return orig(input, init);
      };
    },
    run,
  );
  await page.route("**/api/agent/list", (r) => r.fulfill({ json: [] }));
  await page.route("**/api/models/all", (r) => r.fulfill({ json: { models: [], source: "mock" } }));
  await page.route(/.*\/api\/integrations\/status.*/, (r) => r.fulfill({ json: [] }));
  await page.route("**/api/memory/**", (r) => r.fulfill({ json: [] }));
}

export async function startTurn(page: Page, words: string) {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/chat");
  const picker = page.getByText("New session", { exact: true });
  const box = page.getByRole("textbox", { name: /^Message / });
  await expect(picker.or(box)).toBeVisible({ timeout: 90_000 });
  if (await picker.isVisible()) {
    await page.getByRole("button", { name: /General-purpose AI company brain/i }).click();
  }
  await expect(box).toBeEnabled({ timeout: 30_000 });
  // A stack with real data can open its first-run dialog over the chat.
  await page.waitForTimeout(1500);
  const skip = page.getByRole("button", { name: "Skip for now" });
  if (await skip.isVisible()) await skip.click();
  await box.fill(words);
  await page.getByRole("button", { name: "Send", exact: true }).click();
}

export const release = (page: Page) =>
  page.evaluate(() => (window as unknown as { __release: () => void }).__release());
