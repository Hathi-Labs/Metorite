import { expect, type Page } from "@playwright/test";

/**
 * The stub server of the card-order suite (`chat-card-order.spec.ts`) and of
 * its captures (`visual/ask-cards.visual.ts`).
 *
 * The chat is a build thread of a Studio app: the code-first fact is on, and
 * the thread is in the build map, so the coding trail draws the turn. The
 * server lives in `localStorage`, so a reload and a second tab read the same
 * run, as they do from the gateway. A stream plays `steps` from the start,
 * and it stops at each `wait` until the server has that answer.
 */

export const ASK = "a".repeat(32);
export const PLAN = "b".repeat(32);
export const OLD = "c".repeat(32);
export const THREE = [
  { header: "Audience", question: "Who will use the app?", allowFreeformInput: true,
    options: [{ label: "The sales team", recommended: true }, { label: "Customers" }] },
  { header: "Source", question: "Where do the quotes come from?", allowFreeformInput: true,
    options: [{ label: "A form in the app", recommended: true }, { label: "Email" }, { label: "A spreadsheet" }] },
  { header: "Approval", question: "Who approves a quote?", allowFreeformInput: true,
    options: [{ label: "Nobody" }, { label: "The sales manager", recommended: true }] },
];

type Frame = Record<string, unknown>;
/** A frame of the stream, a wait for the answer of one card, or that many pieces of
 *  text with no pause between them, as the replay of a long run sends them. */
export type Step = { ev: Frame } | { wait: string } | { burst: number };
export type Row = Record<string, unknown>;

export interface Srv {
  steps: Step[];
  /** The card ids that the server has an answer for. */
  answers: string[];
  /** The run list of the thread. `none`: no run, and nothing waits. */
  state: "none" | "running" | "needs_input";
  live: boolean;
  runId: string;
  /** The rows of `/api/chat/pending-asks`, or `fail` for a 500. */
  asks: Row[] | "fail";
  /** The cards that the server PROVES to wait no more: an answered or closed row. */
  settled: string[];
  /** How many times the chat asked for a proof. */
  proofs: number;
  threadId: string | null;
  userId?: string;
  replyId?: string;
  startedAt: number;
  saved?: Row | null;
  /** The chat list of the server names this chat, so a new browser finds it. */
  listed?: boolean;
}

const custom = (name: string, value: unknown): Step => ({ ev: { type: "custom", name, value } });
const tool = (id: string, name: string): Step => ({ ev: { type: "tool_start", id, name, args: {} } });
const toolEnd = (id: string, name: string): Step =>
  ({ ev: { type: "tool_end", id, name, args: {}, result: "{\"ok\":true}", success: true } });
const said = (id: string, text: string): Step[] => [
  { ev: { type: "message_start", messageId: id } },
  { ev: { type: "delta", content: text, messageId: id } },
  { ev: { type: "message_end", messageId: id } },
];

export const confirmation = (rid: string, name = "Quote Tracker") => ({
  request_id: rid, title: `Build «${name}»?`, fenced: true,
  detail: "4 parts. Nothing changes until you approve.", context: "",
});
export const askRow = (rid: string, answerBy: "run" | "new_run", name?: string): Row => ({
  requestId: rid, kind: "confirmation", event: "confirmation_requested",
  payload: confirmation(rid, name), askedAt: null, answerBy,
});

/** The owner's picture: three questions, the answer, then an approval card. */
export const OWNER_STEPS: Step[] = [
  ...said("m-1", "I have a few questions first."),
  tool("t-ask", "ask_questions"),
  custom("elicitation_requested", { request_id: ASK, questions: THREE }),
  { wait: ASK },
  custom("question_resolved", { request_id: ASK, answer: "ANSWERED" }),
  toolEnd("t-ask", "ask_questions"),
  tool("t-plan", "studio_plan"),
  custom("confirmation_requested", confirmation(PLAN)),
  { wait: PLAN },
  custom("confirmation_resolved", { request_id: PLAN, answer: "APPROVE" }),
  toolEnd("t-plan", "studio_plan"),
  tool("t-save", "studio_save"),
  { wait: "never" },
];

/** An approval card that a run before this fix left with no close event. */
export const OLD_STEPS: Step[] = [
  ...said("m-1", "Here is the plan."),
  tool("t-plan", "studio_plan"),
  custom("confirmation_requested", confirmation(OLD, "Old plan")),
  { wait: "go" },
  ...said("m-2", "I build the app now."),
  { wait: "never" },
];

/** Task 6032: a long reply, then an approval card. The run waits on it. */
export const LONG_PIECES = 1500;
export const LONG_STEPS: Step[] = [
  { ev: { type: "message_start", messageId: "m-1" } },
  { burst: LONG_PIECES },
  { ev: { type: "message_end", messageId: "m-1" } },
  tool("t-plan", "studio_plan"),
  custom("confirmation_requested", confirmation(PLAN)),
  { wait: PLAN },
  custom("confirmation_resolved", { request_id: PLAN, answer: "APPROVE" }),
  toolEnd("t-plan", "studio_plan"),
  ...said("m-2", "The run went on."),
  { wait: "never" },
];

/** The run parks on an approval card. */
export const PARK_STEPS: Step[] = [
  ...said("m-1", "Here is the plan."),
  tool("t-plan", "studio_plan"),
  custom("confirmation_requested", confirmation(OLD, "Old plan")),
  { ev: { type: "done", parked: true } },
];

/** The cards of PR 4257: the short plan card ("Build it") and the publish card. */
export const FIRST_PLAN = {
  name: "Quote Tracker", icon: "Boxes", purpose: "Track each quote.", first: true,
  screens: [{ name: "Quotes", line: "Each quote and its state" }], data: [{ name: "Quote", fields: ["Customer", "Total"] }],
  actions: ["Add a quote"], parts: 4,
};
export const PUBLISH = {
  kind: "publish", app: "Quote Tracker", version: 3, replaces: 2, since: [], notes: "",
  groups: [{ id: "pages", title: "Pages and views", rows: [{ text: "New page: Price history" }] }],
  effect: "This replaces version 2.",
};

/** The owner's run, with one of those cards in the place of the plain approval. */
export const withPlan = (plan: unknown): Step[] => OWNER_STEPS.map((s) =>
  ("ev" in s && s.ev.name === "confirmation_requested"
    ? custom("confirmation_requested", { ...confirmation(PLAN), plan }) : s));

/** Two cards that wait at once, in one model turn. `first` names the one that came first. */
export const bothWait = (first: "approval" | "question"): Step[] => {
  const approval = [tool("t-plan", "studio_plan"), custom("confirmation_requested", confirmation(PLAN))];
  const question = [tool("t-ask", "ask_questions"), custom("elicitation_requested", { request_id: ASK, questions: THREE })];
  return [...said("m-1", "Two things."), ...(first === "approval" ? [...approval, ...question] : [...question, ...approval]),
    { wait: "never" }];
};

/** The run parks on the three questions. */
export const PARK_ASK_STEPS: Step[] = [
  ...said("m-1", "I have a few questions first."),
  tool("t-ask", "ask_questions"),
  custom("elicitation_requested", { request_id: ASK, questions: THREE }),
  { ev: { type: "done", parked: true } },
];

/** The run after it works on, and it asks nothing. */
export const WORK_STEPS: Step[] = [
  ...said("n-1", "Thanks. I build the app now."),
  tool("t-save", "studio_save"),
  { wait: "never" },
];

/** The run after it, which another device started with its answer. */
export const NEXT_STEPS: Step[] = [
  ...said("n-1", "Thanks. I changed the plan."),
  tool("t-plan-2", "studio_plan"),
  custom("confirmation_requested", confirmation(PLAN, "New plan")),
  { wait: "never" },
];

/** `build`: true makes `/chat` draw this chat as a build thread. `dock` is the
 *  Studio IDE itself, whose dock opens the build thread of its own app. */
export async function install(page: Page, initial: Partial<Srv> & { steps: Step[] }, opts: { build?: boolean | "dock" } = {}) {
  await page.addInitScript(({ initial, build }) => {
    const KEY = "__e2e_srv";
    const raw = Storage.prototype.getItem;
    if (!raw.call(localStorage, KEY)) {
      localStorage.clear();
      localStorage.setItem(KEY, JSON.stringify({
        answers: [], state: "none", live: true, runId: "run-1", asks: [], settled: [], proofs: 0,
        threadId: null, startedAt: 0, ...initial,
      }));
    }
    const read = () => JSON.parse(raw.call(localStorage, KEY) || "{}");
    const write = (patch: Record<string, unknown>) =>
      localStorage.setItem(KEY, JSON.stringify({ ...read(), ...patch }));
    const w = window as unknown as Record<string, unknown>;
    w.__srv = { read, write };
    const respond: unknown[] = [];
    w.__respond = respond;
    if (build === "dock") localStorage.setItem("cc-shell-nav", "1");
    if (build === true) {
      // The shell read carries the code-first fact, and the map names this chat as a build thread.
      localStorage.setItem("cc-shell-nav", "1");
      Storage.prototype.getItem = function (key: string) {
        if (key.endsWith("::studioBuild")) return JSON.stringify({ "pkg-1": [read().threadId ?? ""] });
        return raw.call(this, key);
      };
    }
    const enc = new TextEncoder();
    const frame = (e: unknown) => enc.encode(`data: ${JSON.stringify(e)}\n\n`);
    const json = (body: unknown, status = 200) =>
      new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
    const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
    const sse = (signal?: AbortSignal | null) => new Response(new ReadableStream<Uint8Array>({
      async start(c) {
        for (const step of read().steps) {
          if ("wait" in step) {
            while (!read().answers.includes(step.wait)) {
              if (signal?.aborted) { c.error(new DOMException("The operation was aborted.", "AbortError")); return; }
              await sleep(80);
            }
            continue;
          }
          if ("burst" in step) {
            for (let i = 0; i < step.burst; i += 1) c.enqueue(frame({ type: "delta", content: `piece${i} `, messageId: "m-1" }));
            continue;
          }
          c.enqueue(frame(step.ev));
          await sleep(20);
          if (step.ev.type === "done") break;
        }
        c.close();
      },
    }), { status: 200, headers: { "content-type": "text/event-stream" } });
    const orig = window.fetch.bind(window);
    window.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      const method = (init?.method ?? "GET").toUpperCase();
      const s = read();
      if (url.includes("/api/agent/respond-input")) {
        const body = JSON.parse(String(init?.body ?? "{}"));
        respond.push(body);
        setTimeout(() => write({ answers: [...read().answers, body.request_id] }), 60);
        return json({ ok: true });
      }
      if (url.includes("/api/chat/active-sessions")) {
        return json(s.state === "none" || !s.threadId ? [] : [{
          threadId: s.threadId, agentName: "orchestrator", title: "Quote Tracker",
          startedAt: new Date(s.startedAt).toISOString(), state: s.state, live: s.live,
          runId: s.live ? s.runId : null, askKind: s.state === "needs_input" ? "confirmation" : null, lastStep: null,
        }]);
      }
      if (url.includes("/api/chat/pending-asks")) {
        const ids = (new URL(url, location.href).searchParams.get("ids") ?? "").split(",").filter(Boolean);
        if (ids.length) write({ proofs: (s.proofs ?? 0) + 1 });
        if (s.asks === "fail") return json({ error: "down" }, 500);
        return json([...s.asks, ...ids.filter((i) => s.settled.includes(i)).map((requestId) => ({ requestId, state: "settled" }))]);
      }
      if (url.includes("/api/auth/me/shell")) {
        return json({
          preset: "engineer", answered: "answered", pins: [], known: [], cardOrder: null, newOrder: null,
          ...(build ? { studio_code_first: true } : {}),
        });
      }
      if (url.includes("/api/auth/me")) {
        return json({
          email: "dev@e2e.test", user_id: "dev", authenticated: true, is_active: true,
          organization: { id: "00000000-0000-0000-0000-0000000000e2", slug: "e2e" },
          roles: ["owner"], legacy_role: "executive", features: ["chat", "studio", "build.apps"],
          features_denied: [], agents: ["orchestrator"], permissions: ["*"],
          capabilities: [], denied: [], is_admin: true,
        });
      }
      if (url.includes("/api/health")) return json({ gateway: "up", build: "e2e" });
      if (url.includes("/api/chat/sessions")) {
        if (url.includes("/room")) return json({ detail: "not a room" }, 403);
        if (method === "GET" && url.includes("/messages") && s.threadId && url.includes(s.threadId) && s.saved) {
          // The server holds the turn, and the last save of the reply so far.
          return json([
            { id: s.userId, role: "user", content: "Build a quote tracker", timestamp: s.startedAt },
            { id: s.replyId, role: "assistant", timestamp: s.startedAt + 1, ...s.saved },
          ]);
        }
        if (method === "GET" && s.listed && s.threadId && new URL(url, location.href).pathname === "/api/chat/sessions") {
          const at = new Date(s.startedAt).toISOString();
          return json([{ id: s.threadId, agentName: "orchestrator", title: "Quote Tracker", isOwner: true,
            hasUserMessage: true, messageCount: 2, createdAt: at, updatedAt: at }]);
        }
        return method === "GET" ? json([]) : json({ ok: true, saved: 1, unchanged: [] });
      }
      if (url.includes("/api/agent/chat")) {
        const body = JSON.parse(String(init?.body ?? "{}"));
        if (body.steerFollowUp) return json({ steered: false, followUp: false, reason: "nothing_pending" }, 202);
        if (body.reconnect) return s.threadId ? sse(init?.signal) : json({}, 404);
        ((w.__chat ??= []) as unknown[]).push(body);
        if (s.threadId) {
          // A message while the run works is a steer. It starts no second stream.
          return json({ steered: true, delivered: true, pendingReplay: false, reason: "folded_into_live_run" }, 202);
        }
        if (!s.threadId) {
          write({
            threadId: body.threadId, userId: body.userMessageId, replyId: body.assistantMessageId,
            startedAt: Date.now(), state: s.state === "none" ? "running" : s.state,
          });
        }
        return sse(init?.signal);
      }
      return orig(input, init);
    };
  }, { initial, build: opts.build ?? true });
  await page.route("**/api/agent/list", (r) => r.fulfill({ json: [] }));
  await page.route("**/api/models/all", (r) => r.fulfill({ json: { models: [], source: "mock" } }));
  await page.route(/.*\/api\/integrations\/status.*/, (r) => r.fulfill({ json: [] }));
  await page.route("**/api/memory/**", (r) => r.fulfill({ json: [] }));
}

type Win = {
  __srv: { read: () => Srv; write: (p: Partial<Srv>) => void };
  __respond: Record<string, unknown>[];
  __chat?: Record<string, unknown>[];
};
/** The messages that the chat sent: the first one starts the run, and each later one steers it. */
export const sends = (page: Page) => page.evaluate(() => (window as unknown as Win).__chat ?? []);
export const setSrv = (page: Page, patch: Partial<Srv>) =>
  page.evaluate((p) => (window as unknown as Win).__srv.write(p), patch as Partial<Srv>);
export const srv = (page: Page) => page.evaluate(() => (window as unknown as Win).__srv.read());
export const responds = (page: Page) => page.evaluate(() => (window as unknown as Win).__respond);

export async function startTurn(page: Page) {
  await page.goto("/chat");
  const picker = page.getByText("New session", { exact: true });
  const box = page.getByRole("textbox", { name: /^Message / });
  await expect(picker.or(box)).toBeVisible({ timeout: 60_000 });
  if (await picker.isVisible()) {
    await page.getByRole("button", { name: /General-purpose AI company brain/i }).click();
  }
  await expect(box).toBeEnabled({ timeout: 30_000 });
  await box.fill("Build a quote tracker");
  await page.getByRole("button", { name: "Send", exact: true }).click();
}
