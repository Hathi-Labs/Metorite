import { expect, test, type Locator, type Page } from "@playwright/test";

/**
 * The Email chat cards, in a real browser against the real chat page
 * (follow-up of #945, "chat cards: one look").
 *
 * Two halves.
 *
 * 1. **The payload.** Each act of a card sends the same request as before
 *    the cards moved onto the shared header: Save and Send of a draft, and
 *    Disable and Delete of a rule. The spec records every `/api/email/*`
 *    call the page makes, and compares the method, the path and the body by
 *    value. This half ran green on `main` BEFORE the change, so it is the
 *    snapshot of the payload, not of the markup.
 * 2. **The look.** The draft card waits on the member, so it draws the
 *    shared header and no fold toggle while it waits, even after newer
 *    cards arrive. Once the draft is saved, it may fold.
 *
 * No gateway runs under this suite. Every request the page makes either has
 * a stub here, or fails at once (`GATEWAY_RETRY_DEADLINE_MS=0`).
 */

const RULE_ID = "aaaaaaaa-1111-4000-8000-000000000001";
const RULE = {
  id: RULE_ID,
  accountId: "acct-1",
  name: "Invoices",
  enabled: true,
  automated: false,
  instructions: "Invoices from vendors",
  actions: [{ type: "LABEL", label: "Invoices" }],
};

type Frame = Record<string, unknown>;

const tool = (id: string, name: string, args: Record<string, unknown>, result: string): Frame[] => [
  { type: "tool_start", id, name, args },
  { type: "tool_end", id, name, success: true, args, result },
];

const DRAFT = tool(
  "t-draft",
  "draft_reply",
  { email_id: "msg-1", account_id: "acct-model" },
  "Draft from Ops <ops@example.com> (mailbox acct-1):\n\nHello there,\n\nThe quote is attached.",
);
const RULE_EVENT = tool(
  "t-rule",
  "create_rule",
  {
    account_id: "acct-1",
    name: "Invoices",
    instructions: "Invoices from vendors",
    action_type: "LABEL",
    label: "Invoices",
    automated: false,
  },
  `Created rule 'Invoices' (id=${RULE_ID}).`,
);
const SETTINGS = tool(
  "t-settings",
  "update_assistant_settings",
  { account_id: "acct-1", auto_run: true, signature: "Best, Ops" },
  "Settings updated.",
);
const ARCHIVE = tool(
  "t-archive",
  "manage_inbox",
  { action: "archive", message_ids: ["msg-2", "msg-3"] },
  "Archived 2 emails.",
);
/** A newer receipt with a long body, so an older long card would fold. */
const LONG = tool(
  "t-long",
  "add_knowledge",
  {},
  Array.from({ length: 30 }, (_, i) => `Line ${i + 1} of the knowledge entry.`).join("\n"),
);

interface Call {
  method: string;
  path: string;
  body: unknown;
}

async function install(page: Page, frames: Frame[]) {
  await page.addInitScript(
    ({ frames, rule }) => {
      window.localStorage.clear();
      const w = window as unknown as Record<string, unknown>;
      const calls: { method: string; path: string; body: unknown }[] = [];
      w.__calls = calls;
      const enc = new TextEncoder();
      const frame = (e: unknown) => enc.encode(`data: ${JSON.stringify(e)}\n\n`);
      const json = (body: unknown, status = 200) =>
        new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
      const orig = window.fetch.bind(window);
      window.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
        const method = (init?.method ?? "GET").toUpperCase();
        const path = new URL(url, window.location.href);
        if (path.pathname.startsWith("/api/email/")) {
          const raw = init?.body ? String(init.body) : "";
          calls.push({ method, path: path.pathname + path.search, body: raw ? JSON.parse(raw) : null });
          if (path.pathname === "/api/email/drafts/save") return json({ created: true, id: "draft-1" });
          if (path.pathname === "/api/email/drafts/send") return json({ sent: true });
          if (path.pathname === "/api/email/rules" && method === "GET") return json({ rules: [rule] });
          if (path.pathname.startsWith("/api/email/rules/")) {
            return method === "DELETE" ? new Response(null, { status: 204 }) : json(rule);
          }
          return json({});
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
          if (url.includes("/room")) return json({ detail: "not a room" }, 404);
          return method === "GET" ? json([]) : json({ ok: true, saved: 1, unchanged: [] });
        }
        if (url.includes("/api/agent/chat")) {
          const body = JSON.parse(String(init?.body ?? "{}"));
          if (body.reconnect) return json({}, 404);
          const stream = new ReadableStream<Uint8Array>({
            start(c) {
              c.enqueue(frame({ type: "message_start", messageId: "m-1" }));
              c.enqueue(frame({ type: "delta", content: "Here is what I did.", messageId: "m-1" }));
              for (const f of frames) c.enqueue(frame(f));
              c.enqueue(frame({ type: "done" }));
              c.close();
            },
          });
          return new Response(stream, { status: 200, headers: { "content-type": "text/event-stream" } });
        }
        return orig(input, init);
      };
    },
    { frames, rule: RULE },
  );
  await page.route("**/api/agent/list", (r) => r.fulfill({ json: [] }));
  await page.route("**/api/models/all", (r) => r.fulfill({ json: { models: [], source: "mock" } }));
  await page.route(/.*\/api\/integrations\/status.*/, (r) => r.fulfill({ json: [] }));
  await page.route("**/api/memory/**", (r) => r.fulfill({ json: [] }));
}

async function startTurn(page: Page, frames: Frame[]) {
  await page.setViewportSize({ width: 1440, height: 900 });
  await install(page, frames);
  await page.goto("/chat");
  const picker = page.getByText("New session", { exact: true });
  const box = page.getByRole("textbox", { name: /^Message / });
  await expect(picker.or(box)).toBeVisible({ timeout: 60_000 });
  if (await picker.isVisible()) {
    await page.getByRole("button", { name: /General-purpose AI company brain/i }).click();
  }
  await expect(box).toBeEnabled({ timeout: 30_000 });
  await box.fill("Draft the reply and make the rule");
  await page.getByRole("button", { name: "Send", exact: true }).click();
  await expect(page.getByText("Here is what I did.").first()).toBeVisible({ timeout: 15_000 });
}

const calls = (page: Page) =>
  page.evaluate(() => (window as unknown as { __calls: Call[] }).__calls.slice());

/** The draft's text box: the one textarea that holds the draft. */
async function draftBox(page: Page): Promise<Locator> {
  const all = page.locator("textarea");
  await expect.poll(async () => {
    for (let i = 0; i < (await all.count()); i++) {
      if ((await all.nth(i).inputValue()).includes("Hello there")) return i;
    }
    return -1;
  }).toBeGreaterThan(-1);
  for (let i = 0; i < (await all.count()); i++) {
    if ((await all.nth(i).inputValue()).includes("Hello there")) return all.nth(i);
  }
  throw new Error("no draft box");
}

/** The innermost element that holds the text: the card itself. */
const cardWith = (page: Page, text: string) =>
  page.locator("[data-rollup-card], div.rounded-lg").filter({ hasText: text }).last();

/** Captures of a card for a review, in light and dark at two widths. Off by default. */
async function shoot(page: Page, card: Locator, name: string) {
  const dir = process.env.CAPTURE_DIR;
  if (!dir) return;
  for (const dark of [false, true]) {
    await page.evaluate((d) => {
      document.documentElement.classList.toggle("dark", d);
      document.documentElement.classList.toggle("light", !d);
    }, dark);
    for (const width of [390, 1440]) {
      await page.setViewportSize({ width, height: 900 });
      await page.waitForTimeout(500);
      await card.scrollIntoViewIfNeeded();
      await page.screenshot({ path: `${dir}/${name}-${width}-${dark ? "dark" : "light"}.png` });
    }
  }
}

test.describe("the Email chat cards send the same payload", () => {
  test.setTimeout(120_000);

  test("Save to Drafts saves the edited text in the mailbox of the draft", async ({ page }) => {
    await startTurn(page, DRAFT);
    const box = await draftBox(page);
    // The text goes as typed: its outer blank lines too, so a trim shows.
    const typed = "  Edited body\n\n";
    await box.fill(typed);
    await page.getByRole("button", { name: "Save to Drafts" }).click();
    await expect(page.getByText("Saved to Drafts")).toBeVisible();
    expect(await calls(page)).toEqual([
      { method: "POST", path: "/api/email/drafts/save", body: { account_id: "acct-1", message_id: "msg-1", body: typed } },
    ]);
  });

  test("Send asks first, then saves and sends that draft", async ({ page }) => {
    await startTurn(page, DRAFT);
    const asked: string[] = [];
    page.on("dialog", (d) => {
      asked.push(d.message());
      void d.accept();
    });
    await cardWith(page, "Draft reply").getByRole("button", { name: "Send", exact: true }).click();
    // The shared dialog asks, never the browser's confirm box (UXD-3).
    const ask = page.getByRole("dialog").filter({ hasText: "Send this reply?" });
    await expect(ask).toContainText("It goes from Ops <ops@example.com>.");
    expect(await calls(page)).toEqual([]);
    await ask.getByRole("button", { name: "Send", exact: true }).click();
    await expect(page.getByText("Sent", { exact: true })).toBeVisible();
    expect(asked).toEqual([]);
    expect(await calls(page)).toEqual([
      {
        method: "POST",
        path: "/api/email/drafts/save",
        body: { account_id: "acct-1", message_id: "msg-1", body: "Hello there,\n\nThe quote is attached." },
      },
      { method: "POST", path: "/api/email/drafts/send", body: { account_id: "acct-1", draft_id: "draft-1" } },
    ]);
  });

  test("a reply that went out while its draft stays says so on the card", async ({ page }) => {
    await startTurn(page, DRAFT);
    await page.evaluate(() => {
      const before = window.fetch;
      window.fetch = async (input, init) =>
        String(input instanceof Request ? input.url : input).includes("/api/email/drafts/send")
          ? new Response(JSON.stringify({ sent: true, recorded: false }), { status: 200 })
          : before(input, init);
    });
    await cardWith(page, "Draft reply").getByRole("button", { name: "Send", exact: true }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Send", exact: true }).click();
    const card = page.locator('[data-email-card="draft"]');
    await expect(card.getByRole("status")).toHaveText(
      "Your email was sent, but it still shows in Drafts. Do not send it again.",
    );
    await expect(card.getByRole("button", { name: "Send", exact: true })).toHaveCount(0);
    // The card is a receipt now: its text takes no edit, and it may fold.
    await expect(card.getByRole("textbox", { name: "Draft reply" })).toBeDisabled();
    await shoot(page, card, "stays");
    // The chat opens again, and the card starts afresh with its Send button. The
    // second press sends nothing, and the card never reads "Sent".
    await page.getByRole("button", { name: /New conversation/ }).first().click();
    await page.getByRole("button", { name: /General-purpose AI company brain/i }).click();
    await expect(card).toHaveCount(0);
    await page.getByText("Draft the reply and make", { exact: false }).first().click();
    await card.getByRole("button", { name: "Send", exact: true }).click();
    const before = (await calls(page)).length;
    await page.getByRole("dialog").getByRole("button", { name: "Send", exact: true }).click();
    await expect(card.getByRole("alert")).toHaveText(
      "Not sent. A reply to this email went out before, and it still shows in Drafts. To send one more, press Save to Drafts, and send it from the Email app.",
    );
    await expect(card.getByText("Sent", { exact: true })).toHaveCount(0);
    expect((await calls(page)).slice(before)).toEqual([]);
    await shoot(page, card, "stopped");
  });

  test("Disable reads the rule, then writes it back with enabled off", async ({ page }) => {
    await startTurn(page, RULE_EVENT);
    const card = cardWith(page, "Created rule: Invoices");
    await card.getByRole("button", { name: "Disable", exact: true }).click();
    await expect(card.getByText("Disabled.")).toBeVisible();
    expect(await calls(page)).toEqual([
      { method: "GET", path: "/api/email/rules?account_id=acct-1", body: null },
      { method: "PATCH", path: `/api/email/rules/${RULE_ID}`, body: { ...RULE, enabled: false } },
    ]);
  });

  test("Delete asks first, then deletes that rule", async ({ page }) => {
    await startTurn(page, RULE_EVENT);
    const asked: string[] = [];
    page.on("dialog", (d) => {
      asked.push(d.message());
      void d.accept();
    });
    const card = cardWith(page, "Created rule: Invoices");
    await card.getByRole("button", { name: "Delete", exact: true }).click();
    // The shared dialog asks, never the browser's confirm box (UXD-3).
    const ask = page.getByRole("dialog").filter({ hasText: "Delete this rule?" });
    await expect(ask).toContainText("Invoices");
    expect(await calls(page)).toEqual([]);
    await ask.getByRole("button", { name: "Delete", exact: true }).click();
    await expect(card.getByText("Deleted.")).toBeVisible();
    expect(asked).toEqual([]);
    expect(await calls(page)).toEqual([{ method: "DELETE", path: `/api/email/rules/${RULE_ID}`, body: null }]);
  });

  test("the rule and settings cards show what the tool wrote", async ({ page }) => {
    await startTurn(page, [...RULE_EVENT, ...SETTINGS]);
    const rule = cardWith(page, "Created rule: Invoices");
    await expect(rule).toContainText("AI: Invoices from vendors");
    await expect(rule).toContainText("LABEL: Invoices");
    await expect(rule).toContainText("Proposes for approval (not auto-applied)");
    const settings = cardWith(page, "Settings updated");
    await expect(settings).toContainText("Auto-run rules: on");
    await expect(settings).toContainText("Signature: Best, Ops");
    // Showing a card writes nothing.
    expect(await calls(page)).toEqual([]);
  });
});

test.describe("the Email waiting card draws the shared header, and no toggle while it waits", () => {
  test.setTimeout(120_000);

  test("the draft waits: the shared header, and no fold toggle, under newer cards", async ({ page }) => {
    await startTurn(page, [...DRAFT, ...RULE_EVENT, ...SETTINGS, ...ARCHIVE, ...LONG]);
    // The newest draft draws in full in the thread, and nothing pins above
    // the composer (owner report, 2026-10-23, `projects_ai_chat.md` §24.10).
    await expect(page.locator("[data-pinned-draft]")).toHaveCount(0);
    await expect(page.locator('[data-email-card="draft-line"]')).toHaveCount(0);
    const draft = page.locator('[data-rollup-card="tool:t-draft"]');
    // The shared header: its title box, with the card's icon, and no toggle.
    await expect(draft.locator("[data-rollup-title]")).toHaveText("Draft reply");
    await expect(draft.locator("[data-rollup-toggle]")).toHaveCount(0);
    await expect(draft.getByRole("textbox", { name: "Draft reply" })).toBeVisible();
    // A receipt that does not wait has its toggle.
    await expect(page.locator('[data-rollup-card="tool:t-rule"] [data-rollup-toggle]')).toHaveCount(1);
    // No toggle on the page holds a link or a control.
    const nested = await page
      .locator("[data-rollup-toggle]")
      .evaluateAll((els) => els.filter((el) => el.querySelector("a,button,input,select,textarea")).length);
    expect(nested).toBe(0);
    // Saved, the draft waits no more, and it may fold.
    await draft.getByRole("button", { name: "Save to Drafts" }).click();
    await expect(draft.getByText("Saved to Drafts")).toBeVisible();
    await expect(draft.locator("[data-rollup-toggle]")).toHaveCount(1);
  });

  test("a folded rule card still says Disabled. after Disable (review of #1012)", async ({ page }) => {
    // The header's aside shows only while the card is open. The result of
    // an act sat there, so a folded card lost its buttons and said nothing.
    await startTurn(page, [...RULE_EVENT, ...SETTINGS]);
    const rule = page.locator('[data-rollup-card="tool:t-rule"]');
    // The rule is a receipt, so it opens folded (task 1003). No click needed.
    await expect(rule.locator('[data-rollup="closed"]')).toHaveCount(1);
    await rule.getByRole("button", { name: "Disable", exact: true }).click();
    await expect(rule.getByText("Disabled.", { exact: true })).toBeVisible();
    await expect(rule.locator('[data-rollup="closed"]')).toHaveCount(1);
  });
});
