import { expect, test, type Page } from "@playwright/test";
import { useModeAndBrand } from "./accentPaint";

/**
 * The chat at its narrowest (task 7088, a report from the live app).
 *
 * - A link wraps between words, as the text around it does, also in a table.
 *   A long web address, which has no space, still breaks and stays inside the
 *   panel. A wide table scrolls in its own box.
 * - In the head row, no control covers another one, and nothing of a control
 *   paints outside its box. The title keeps room to be read.
 *
 * CHAT_NARROW_SHOTS=<folder> also writes captures, in both brands and modes.
 *
 *     npx playwright test e2e/chat-narrow.spec.ts --project=chromium
 */

const SHOTS = process.env.CHAT_NARROW_SHOTS;
const ASK = "Which outreach tasks for the veneer supplier are late this week, and who owns each one?";
const ADDRESS = `https://example.com/${"averylongaddress".repeat(8)}`;
/** A link with a name shows its host as a small label. This host is longer than the line. */
const LONG_HOST = `${"averylonghostname".repeat(3)}.example.org`;
const ANSWER = [
  "Three tasks need you today:",
  "",
  "- [Confirm the walnut veneer sample with Mehta Interiors](/projects?task=1) is late.",
  "- [Send the second outreach message to every architect in Bengaluru](/projects?task=2) is due today.",
  "- [Review the quotation for the reception furniture](/projects?task=3) waits for you.",
  "",
  "| Task | Owner | Due date | Status | Priority | Project |",
  "|---|---|---|---|---|---|",
  "| [Send the second outreach message](/projects?task=4) | Asha | 30 Dec | In progress | High | Veneer supply |",
  "| [Confirm the installation date with the subcontractor](/projects?task=5) | Ravi | 31 Dec | Waiting | Normal | Reception |",
  "",
  `The form is at ${ADDRESS}`,
  "",
  `The supplier has [a form](https://${LONG_HOST}/x) too.`,
].join("\n");

async function install(page: Page) {
  await page.addInitScript(({ answer }) => {
    window.localStorage.clear();
    for (const k of ["cc-shell-chat", "cc-shell-bar", "cc-shell-nav"]) window.localStorage.setItem(k, "1");
    const enc = new TextEncoder();
    const frame = (e: unknown) => enc.encode(`data: ${JSON.stringify(e)}\n\n`);
    const json = (body: unknown, status = 200) =>
      new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
    const orig = window.fetch.bind(window);
    window.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      const method = (init?.method ?? "GET").toUpperCase();
      if (url.includes("/api/chat/active-sessions")) return json([]);
      // The pin and the topic add two controls to the head row: its fullest state.
      if (url.includes("/api/auth/me/shell")) {
        return json({
          preset: null, answered: "skipped", pins: null, known: null, cardOrder: null, newOrder: null,
          chat_first_message_at: "2026-10-20T09:00:00.000Z", chat_pin: true, chat_topics: true,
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
            c.enqueue(frame({ type: "delta", content: answer, messageId: "m-1" }));
            c.enqueue(frame({ type: "message_end", messageId: "m-1" }));
            c.enqueue(frame({ type: "done" }));
            c.close();
          },
        });
        return new Response(stream, { status: 200, headers: { "content-type": "text/event-stream" } });
      }
      return orig(input, init);
    };
  }, { answer: ANSWER });
  await page.route("**/api/agent/list", (r) => r.fulfill({ json: [] }));
  await page.route("**/api/models/all", (r) => r.fulfill({ json: { models: [], source: "mock" } }));
  await page.route(/.*\/api\/integrations\/status.*/, (r) => r.fulfill({ json: [] }));
  await page.route("**/api/memory/**", (r) => r.fulfill({ json: [] }));
}

const panel = (page: Page) => page.locator("section[data-assistant]");

async function ask(page: Page) {
  const box = panel(page).getByRole("textbox", { name: /^Message / });
  await expect(box).toBeEnabled({ timeout: 60_000 });
  await box.fill(ASK);
  await box.press("Enter");
  await expect(panel(page).getByRole("link", { name: /walnut veneer/ })).toBeVisible({ timeout: 30_000 });
  await expect(panel(page).locator("[data-chat-switcher]")).toContainText("Which outreach");
}

/** The side panel at `width`, by its own drag edge. */
async function openSide(page: Page, width: number) {
  await page.setViewportSize({ width: 1280, height: 800 });
  await install(page);
  await page.goto("/");
  await page.getByRole("button", { name: "Open the chat beside the page" }).click({ timeout: 60_000 });
  await ask(page);
  await narrow(page, width);
}

async function narrow(page: Page, width: number) {
  const edge = page.getByRole("separator", { name: "Resize the assistant" });
  await edge.focus();
  for (let i = 0; i < 60 && Number(await edge.getAttribute("aria-valuenow")) > width; i++) await edge.press("ArrowRight");
  await expect.poll(async () => Math.round((await panel(page).boundingBox())!.width)).toBeLessThanOrEqual(width);
}

async function openPhone(page: Page) {
  await page.setViewportSize({ width: 360, height: 740 });
  await install(page);
  await page.goto("/");
  const tab = page.locator("[data-ask-tab]");
  await expect(tab).toBeVisible({ timeout: 60_000 });
  await expect(async () => {
    if ((await tab.getAttribute("aria-pressed")) !== "true") await tab.click();
    await expect(panel(page)).toHaveAttribute("data-panel-phase", "open", { timeout: 4_000 });
  }).toPass({ timeout: 60_000 });
  await ask(page);
}

/** What is wrong in the head row: controls that meet, and an icon or a word outside its own control. */
async function headFaults(page: Page) {
  return panel(page).locator("header").first().evaluate((head) => {
    const faults: string[] = [];
    const name = (b: Element) => b.getAttribute("aria-label") ?? b.textContent ?? "?";
    const buttons = [...head.querySelectorAll("button")];
    const row = head.getBoundingClientRect();
    const boxes = buttons.map((b) => b.getBoundingClientRect());
    buttons.forEach((b, i) => {
      const own = boxes[i];
      if (own.right > row.right + 0.5 || own.left < row.left - 0.5) faults.push(`"${name(b)}" leaves the row`);
      for (const part of b.querySelectorAll("svg, span")) {
        const p = part.getBoundingClientRect();
        if (p.width === 0) continue;
        if (p.right > own.right + 0.5 || p.left < own.left - 0.5) faults.push(`a part of "${name(b)}" is outside it`);
        boxes.forEach((o, j) => {
          if (j !== i && p.left < o.right - 0.5 && p.right > o.left + 0.5) faults.push(`"${name(b)}" covers "${name(buttons[j])}"`);
        });
      }
    });
    return [...new Set(faults)];
  });
}

const titleWidth = (page: Page) =>
  panel(page).locator("[data-chat-switcher] > span").first().evaluate((el) => el.getBoundingClientRect().width);

/** Words of the links that stand on two lines, and how far the text runs past the panel. */
async function linkFaults(page: Page) {
  return panel(page).evaluate((root) => {
    const broken: string[] = [];
    for (const a of root.querySelectorAll("a[href*='/projects?task=']")) {
      const walk = document.createTreeWalker(a, NodeFilter.SHOW_TEXT);
      for (let n = walk.nextNode(); n; n = walk.nextNode()) {
        for (const m of (n.textContent ?? "").matchAll(/\S+/g)) {
          const r = document.createRange();
          r.setStart(n, m.index);
          r.setEnd(n, m.index + m[0].length);
          if (new Set([...r.getClientRects()].map((x) => Math.round(x.top))).size > 1) broken.push(m[0]);
        }
      }
    }
    const right = root.getBoundingClientRect().right;
    const past = [...root.querySelectorAll("a, a span")].filter((a) => !a.closest("table") && a.getBoundingClientRect().right > right).length;
    const address = root.querySelector("a[href^='https://example.com/']");
    const cells = root.querySelectorAll("table a").length;
    return { broken, past, cells, addressLines: address ? address.getClientRects().length : 0 };
  });
}

async function check(page: Page) {
  expect(await headFaults(page)).toEqual([]);
  expect(await titleWidth(page), "the title can be read").toBeGreaterThanOrEqual(45);
  await expect(panel(page).getByRole("button", { name: "New chat" })).toBeVisible();
  const links = await linkFaults(page);
  expect(links.broken, "words of a link on two lines").toEqual([]);
  expect(links.cells, "links in the table").toBe(2);
  expect(links.past, "links past the panel").toBe(0);
  expect(links.addressLines, "the long address breaks").toBeGreaterThan(1);
}

async function shoot(page: Page, tag: string) {
  if (!SHOTS) return;
  for (const brand of [null, "aroh"]) {
    for (const light of [true, false]) {
      await useModeAndBrand(page, light, brand);
      await page.waitForTimeout(250);
      await panel(page).screenshot({ path: `${SHOTS}/${tag}-${brand ?? "metorite"}-${light ? "light" : "dark"}.png` });
    }
  }
}

test.describe("the chat at its narrowest", () => {
  test.setTimeout(150_000);

  test("the side panel at 320 px, in both brands", async ({ page }) => {
    await openSide(page, 320);
    await shoot(page, "side");
    for (const brand of [null, "aroh"]) {
      await useModeAndBrand(page, true, brand);
      await check(page);
    }
  });

  test("at each width up to the default one, nothing in the head row meets", async ({ page }) => {
    await openSide(page, 400);
    const files = panel(page).locator("header").getByText("Files", { exact: true });
    await expect(files, "the default width shows the words").toBeVisible();
    for (const width of [400, 384, 368, 352, 336, 320]) {
      await narrow(page, width);
      expect(await headFaults(page), `at ${width} px`).toEqual([]);
      expect((await linkFaults(page)).broken, `words of a link at ${width} px`).toEqual([]);
    }
    await expect(files).toBeHidden();
    await expect(panel(page).getByRole("button", { name: "Open this chat's files in Artifacts" })).toBeVisible();
  });

  test("a phone, in both brands", async ({ page }) => {
    await openPhone(page);
    await shoot(page, "phone");
    for (const brand of [null, "aroh"]) {
      await useModeAndBrand(page, true, brand);
      await check(page);
    }
  });
});
