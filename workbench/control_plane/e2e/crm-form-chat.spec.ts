import { readFileSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";

/**
 * The form in the chat (CRM-M10 WF-6b, task 5906). The chat stream carries one `generative_ui` event for
 * the template `formPreview`, whose data is the form id only. The card reads
 * `GET /api/crm/forms/<id>/preview` (stubbed here with the page of the gateway, `FORM_PAGE`), draws it in
 * a frame with `sandbox=""`, and offers Open to `/crm?tab=forms&form=<id>`. No gateway runs under this suite.
 *
 *   FORMCHAT_SHOTS=<dir>   saves captures (DESIGN_SYSTEM.md section 11)
 *   FORMCHAT_THEME, FORMCHAT_DENSITY, FORMCHAT_ACCENT   the look under review
 *   FORMCHAT_PAGE=<file>   the HTML that the stub serves
 */

const ID = "3f2b8c1e-5d4a-4b7e-9c11-0a1b2c3d4e5f";
const PAGE_FILE = process.env.FORMCHAT_PAGE;
const FORM_PAGE = PAGE_FILE
  ? readFileSync(PAGE_FILE, "utf-8")
  : '<!doctype html><html><head><title>Demo request</title></head><body><main><h1>Demo request</h1><label>Full name <input type="text"></label><label>Work email <input type="email"></label></main></body></html>';

const LOOK = {
  theme: process.env.FORMCHAT_THEME ?? "",
  density: process.env.FORMCHAT_DENSITY ?? "",
  accent: process.env.FORMCHAT_ACCENT ?? "",
};

type Read = "page" | "gone" | "denied" | "down" | "slow";

async function install(page: Page, read: Read, cards = 1) {
  await page.addInitScript(
    ({ id, look, cards }) => {
      window.localStorage.clear();
      if (look.theme) localStorage.setItem("theme", look.theme);
      if (look.density) localStorage.setItem("cc-density", look.density);
      if (look.accent) localStorage.setItem("cc-accent", look.accent);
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
            roles: ["owner"], legacy_role: "executive", features: ["chat", "crm"],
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
            start(c) {
              c.enqueue(frame({ type: "message_start", messageId: "m-1" }));
              c.enqueue(frame({ type: "delta", content: "I made the draft form Demo request. It takes no answer until you publish it.", messageId: "m-1" }));
              for (let n = 0; n < cards; n++) {
                c.enqueue(frame({
                  type: "custom", name: "generative_ui",
                  value: { type: "template", props: { name: "formPreview", data: { form_id: id } } },
                }));
              }
              c.enqueue(frame({ type: "done" }));
              c.close();
            },
          });
          return new Response(stream, { status: 200, headers: { "content-type": "text/event-stream" } });
        }
        return orig(input, init);
      };
    },
    { id: ID, look: LOOK, cards },
  );
  await page.route("**/api/agent/list", (r) => r.fulfill({ json: [] }));
  await page.route("**/api/models/all", (r) => r.fulfill({ json: { models: [], source: "mock" } }));
  await page.route(/.*\/api\/integrations\/status.*/, (r) => r.fulfill({ json: [] }));
  await page.route("**/api/memory/**", (r) => r.fulfill({ json: [] }));
  await page.route(`**/api/crm/forms/${ID}/preview`, (r) => {
    if (read === "gone") return r.fulfill({ status: 404, json: { detail: "not found" } });
    if (read === "down") return r.fulfill({ status: 502, json: { error: "down" } });
    if (read === "slow") return new Promise(() => {});
    if (read === "denied") return r.fulfill({ status: 403, json: { detail: "no crm" } });
    return r.fulfill({ status: 200, contentType: "text/html; charset=utf-8", body: FORM_PAGE });
  });
}

async function ask(page: Page, read: Read, cards = 1) {
  await install(page, read, cards);
  await page.goto("/chat");
  const picker = page.getByText("New session", { exact: true });
  const box = page.getByRole("textbox", { name: /^Message / });
  await expect(picker.or(box)).toBeVisible({ timeout: 60_000 });
  if (await picker.isVisible()) await page.getByRole("button", { name: /General-purpose AI company brain/i }).click();
  await expect(box).toBeEnabled({ timeout: 30_000 });
  await box.fill("Make a web form for demo requests");
  await page.getByRole("button", { name: "Send", exact: true }).click();
  await expect(page.locator("[data-form-preview-card]")).toHaveCount(cards, { timeout: 20_000 });
}

/** The same turn in the assistant dock of another page, 400 px wide (the visual review of the docked chat). */
async function askDocked(page: Page) {
  await install(page, "page");
  await page.addInitScript(() => {
    for (const k of ["cc-shell-bar", "cc-shell-nav", "cc-shell-chat", "cc-shell-chat-first", "cc-my-day"]) localStorage.setItem(k, "1");
  });
  await page.goto("/");
  const box = page.getByPlaceholder("Ask or search…");
  await expect(box).toBeVisible({ timeout: 60_000 });
  await box.fill("Make a web form for demo requests");
  await box.press("Enter");
  await expect(page.locator("[data-form-preview-card]")).toHaveCount(1, { timeout: 20_000 });
}

async function shot(page: Page, name: string) {
  const dir = process.env.FORMCHAT_SHOTS;
  if (dir) await page.screenshot({ path: `${dir}/${name}.png` });
}

test.describe("the form in the chat", () => {
  test.setTimeout(120_000);
  test.use({ viewport: { width: Number(process.env.FORMCHAT_WIDTH ?? 1280), height: Number(process.env.FORMCHAT_HEIGHT ?? 860) } });

  test("one card draws the page in a frame with no right, and Open goes to the Forms tab", async ({ page }) => {
    await ask(page, "page");
    const card = page.locator("[data-form-preview-card]");
    await expect(card.locator("iframe")).toHaveAttribute("sandbox", "");
    await expect(card.locator("iframe")).toHaveAttribute("srcdoc", /Full name/);
    await expect(card.locator("[data-form-preview-open]")).toHaveAttribute("href", `/crm?tab=forms&form=${ID}`);
    await expect(card.locator("[data-form-preview-open]")).toHaveText("Open");
    await expect(card.locator("[data-form-preview-picture]")).toHaveAttribute("inert", "");
    await expect(card.getByText(/Demo request|Book a demo/).first()).toBeVisible();
    await page.waitForTimeout(600);
    await shot(page, process.env.FORMCHAT_NAME ?? "card");
  });

  test("a form that is gone says so, with no Open", async ({ page }) => {
    await ask(page, "gone");
    const card = page.locator("[data-form-preview-card]");
    await expect(card.getByText("This form is not here.")).toBeVisible();
    await expect(card.locator("[data-form-preview-open]")).toHaveCount(0);
    await expect(card.locator("iframe")).toHaveCount(0);
    await shot(page, `${process.env.FORMCHAT_NAME ?? "card"}-gone`);
  });

  test("a read that fails keeps Open, and Try again reads once more", async ({ page }) => {
    await ask(page, "down");
    const card = page.locator("[data-form-preview-card]");
    await expect(card.getByText("The form did not load.")).toBeVisible();
    await expect(card.locator("[data-form-preview-open]")).toHaveAttribute("href", `/crm?tab=forms&form=${ID}`);
    await shot(page, `${process.env.FORMCHAT_NAME ?? "card"}-failed`);
    await page.unroute(`**/api/crm/forms/${ID}/preview`);
    await page.route(`**/api/crm/forms/${ID}/preview`, (r) => r.fulfill({ status: 200, contentType: "text/html", body: FORM_PAGE }));
    await card.getByRole("button", { name: "Try again" }).click();
    await expect(card.locator("iframe")).toHaveCount(1);
  });

  test("while the page loads the card keeps its height with a skeleton", async ({ page }) => {
    await ask(page, "slow");
    const card = page.locator("[data-form-preview-card]");
    await expect(card.locator("[data-form-preview-said]")).toHaveAttribute("aria-label", "Loading the form");
    expect((await card.boundingBox())!.height).toBeGreaterThan(300);
    await shot(page, `${process.env.FORMCHAT_NAME ?? "card"}-loading`);
  });

  test("two cards draw two pages, each with its own Open", async ({ page }) => {
    await ask(page, "page", 2);
    await expect(page.locator("[data-form-preview-card] iframe")).toHaveCount(2);
    await expect(page.locator("[data-form-preview-open]")).toHaveCount(2);
    await shot(page, `${process.env.FORMCHAT_NAME ?? "card"}-two`);
  });

  test("a member with no access reads a plain sentence", async ({ page }) => {
    await ask(page, "denied");
    const card = page.locator("[data-form-preview-card]");
    await expect(card.getByText("You do not have access to this form.")).toBeVisible();
    await expect(card.locator("[data-form-preview-open]")).toHaveCount(0);
  });

  test("the card draws in the docked chat", async ({ page }) => {
    test.skip(!process.env.FORMCHAT_DOCK, "set FORMCHAT_DOCK=1 to capture the dock");
    await askDocked(page);
    const card = page.locator("[data-form-preview-card]");
    await expect(card.locator("iframe")).toHaveAttribute("sandbox", "");
    const width = await card.evaluate((el) => el.getBoundingClientRect().width);
    expect(width).toBeLessThan(420);
    await page.waitForTimeout(600);
    await shot(page, `${process.env.FORMCHAT_NAME ?? "card"}-docked`);
  });
});
