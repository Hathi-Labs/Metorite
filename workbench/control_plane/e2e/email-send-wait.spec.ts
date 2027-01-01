import { expect, test, type Page, type Route } from "@playwright/test";

/**
 * Task 7505: the direct send of a short reply, with its 5 seconds for Undo.
 *
 * The page is the real `/email`. No gateway runs, and no mail leaves. Each
 * save of a draft is refused here, so each reply takes the direct send
 * (`POST /email/send`) and never the send of a draft.
 *
 * What this holds: the mail goes one time, after the wait. Undo stops it and
 * gives the text back. Two replies within the wait both go. A failed send
 * gives the text and its reason back. A Send that runs again and again until the
 * page closes the composer sends one mail. An open notice and a later error both
 * show.
 */

const ACCOUNT = {
  id: "7c9e6679-7425-40de-944b-e07fc1f90ae7",
  provider: "google",
  email_address: "me@example.com",
  label: "Work",
  unread_count: 0,
  sync_enabled: true,
  sync_status: "idle",
  initial_sync_done: true,
};
const IDS = ["0f8fad5b-d9cb-469f-a165-70867728950a", "0f8fad5b-d9cb-469f-a165-70867728950b"];
const TAGS = ["A", "B"];

const message = (i: number) => ({
  id: IDS[i],
  provider_message_id: `pm-${TAGS[i]}`,
  thread_id: `t-${TAGS[i]}`,
  account_id: ACCOUNT.id,
  from_address: { name: `Sender ${TAGS[i]}`, email: `sender-${i}@contoso.test` },
  to_addresses: [{ name: "Me", email: "me@example.com" }],
  subject: `Subject of mail ${TAGS[i]}`,
  body_text: `The body of mail ${TAGS[i]}.`,
  snippet: `Mail ${TAGS[i]}`,
  folder: "inbox",
  is_read: true,
  received_at: ["2026-10-08T10:00:00Z", "2026-10-08T09:00:00Z"][i],
  has_attachments: false,
  attachments: [],
});

/** `answer` gives the status of each send, by its number from 1. */
async function installMocks(page: Page, answer: (n: number) => number = () => 200) {
  const json = (route: Route, body: unknown, status = 200) =>
    route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
  const sent: string[] = [];
  // The fallback first: Playwright tries the LAST route first.
  await page.route("**/api/**", (r) => json(r, {}));
  await page.route("**/api/health", (r) => json(r, { gateway: "up" }));
  await page.route("**/api/email/accounts", (r) => json(r, [ACCOUNT]));
  await page.route(/.*\/api\/email\/accounts\/[^/]+\/folders.*/, (r) =>
    json(r, [{ provider_folder_id: "inbox", name: "Inbox", type: "system", message_count: 2, unread_count: 0 }]));
  await page.route(/.*\/api\/email\/accounts\/[^/]+\/labels.*/, (r) => json(r, []));
  await page.route(/.*\/api\/email\/messages\/facets.*/, (r) =>
    json(r, { folder: "inbox", total: 0, unread: 0, labels: {} }));
  await page.route(/.*\/api\/email\/(messages|search)\?.*/, (r) => {
    const thread = new URL(r.request().url()).searchParams.get("thread_id");
    const emails = [message(0), message(1)].filter((m) => !thread || m.thread_id === thread);
    return json(r, { emails, total: emails.length, page: 1, page_size: 50 });
  });
  for (const i of [0, 1]) {
    await page.route(new RegExp(`.*/api/email/messages/${IDS[i]}(\\?.*)?$`), (r) => json(r, message(i)));
  }
  await page.route(/.*\/api\/email\/sent-from.*/, (r) => json(r, {}));
  await page.route(/.*\/api\/email\/contacts\/suggest.*/, (r) => json(r, []));
  await page.route("**/api/email/drafts", (r) => json(r, { detail: "no drafts in this test" }, 503));
  await page.route("**/api/email/send", (r) => {
    sent.push(String(JSON.parse(r.request().postData() ?? "{}").body_text ?? ""));
    const status = answer(sent.length);
    return json(r, status === 200 ? { id: `sent-${sent.length}` } : { detail: "Mailbox offline" }, status);
  });
  return sent;
}

const bar = (page: Page) => page.getByText("Sending message…");

async function open(page: Page) {
  await page.goto(`/email?email=${IDS[0]}&account=${ACCOUNT.id}`);
  await expect(page.getByText("The body of mail A.").first()).toBeVisible({ timeout: 60_000 });
}

async function reply(page: Page, text: string) {
  await page.locator('button[title="Reply"]:visible').first().click();
  const box = page.getByPlaceholder("Write your reply…");
  await expect(box).toBeVisible({ timeout: 15_000 });
  await box.fill(text);
  await page.getByRole("button", { name: "Send", exact: true }).first().click();
  await expect(bar(page)).toBeVisible();
}

test.describe("The direct send and its 5 seconds", () => {
  // The first visit compiles the page on a cold `next dev`.
  test.describe.configure({ timeout: 120_000 });

  test("the mail goes one time, after the wait", async ({ page }) => {
    const sent = await installMocks(page);
    await open(page);
    await reply(page, "Reply to A");
    expect(sent).toHaveLength(0);
    await expect.poll(() => sent.length, { timeout: 10_000 }).toBe(1);
    expect(sent[0]).toContain("Reply to A");
    await expect(bar(page)).toBeHidden();
    await page.waitForTimeout(1500);
    expect(sent).toHaveLength(1);
  });

  test("Undo stops the mail and gives the text back", async ({ page }) => {
    const sent = await installMocks(page);
    await open(page);
    await reply(page, "Reply to A");
    await page.getByRole("button", { name: "Undo", exact: true }).click();
    await expect(page.getByPlaceholder("Write your message...")).toHaveValue(/Reply to A/);
    await page.waitForTimeout(6000);
    expect(sent).toHaveLength(0);
  });

  test("two replies within the wait both go, one time each", async ({ page }) => {
    const sent = await installMocks(page);
    await open(page);
    await reply(page, "Reply to A");
    await page.locator(`[data-email-row="${IDS[1]}"]`).first().click();
    await expect(page.getByText("The body of mail B.").first()).toBeVisible({ timeout: 15_000 });
    await reply(page, "Reply to B");
    // Else this test did not put the two sends in one wait.
    expect(sent).toHaveLength(0);
    await expect.poll(() => sent.length, { timeout: 15_000 }).toBe(2);
    expect(sent[0]).toContain("Reply to A");
    expect(sent[1]).toContain("Reply to B");
    await page.waitForTimeout(1500);
    expect(sent).toHaveLength(2);
  });

  test("a failed send gives the text and its reason back", async ({ page }) => {
    const sent = await installMocks(page, () => 502);
    await open(page);
    await reply(page, "Reply to A");
    await expect.poll(() => sent.length, { timeout: 10_000 }).toBe(1);
    await expect(page.getByPlaceholder("Write your message...")).toHaveValue(/Reply to A/);
    await expect(page.getByText(/Mailbox offline/).first()).toBeVisible();
  });

  // A draft save runs when Send starts, so the send waits for it. Each press is a
  // task of its own, as a real press is, and the presses go on until the page takes
  // the composer away. So a gap between the end of the send and the draw gets one.
  for (const press of ["click", "Ctrl+Enter"] as const) {
    test(`Send runs again and again by ${press}, and one mail goes`, async ({ page }) => {
      const sent = await installMocks(page);
      await open(page);
      await page.locator('button[title="Reply"]:visible').first().click();
      const box = page.getByPlaceholder("Write your reply…");
      await page.route("**/api/email/drafts", async (r) => {
        await new Promise((go) => setTimeout(go, 1500));
        await r.fulfill({ status: 503, contentType: "application/json", body: "{}" });
      });
      const saving = page.waitForRequest("**/api/email/drafts");
      await box.fill("Reply to A");
      await saving;
      const button = page.getByRole("button", { name: "Send", exact: true }).first();
      const target = press === "click" ? button : box;
      const presses = await target.evaluate((el, how) => new Promise<number>((done) => {
        const tasks = new MessageChannel();
        const end = performance.now() + 8000;
        let n = 0;
        tasks.port1.onmessage = () => {
          if (!el.isConnected || performance.now() > end) return done(n);
          n += 1;
          if (how === "click") (el as HTMLButtonElement).click();
          else el.dispatchEvent(new KeyboardEvent("keydown",
            { key: "Enter", ctrlKey: true, bubbles: true, cancelable: true }));
          tasks.port2.postMessage(0);
        };
        tasks.port2.postMessage(0);
      }), press);
      expect(presses).toBeGreaterThan(1);
      await expect(bar(page)).toBeVisible();
      await expect.poll(() => sent.length, { timeout: 15_000 }).toBeGreaterThan(0);
      await page.waitForTimeout(6000);
      expect(sent).toHaveLength(1);
    });
  }

  test("an open notice does not hide the error of a later act", async ({ page }) => {
    await installMocks(page);
    await open(page);
    await reply(page, "Reply to A");
    // With another message open, an Undo puts the mail in Drafts and says so.
    await page.route("**/api/email/drafts", (r) =>
      r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ id: "d-1" }) }));
    await page.locator('button[title="New Email"]:visible').first().dispatchEvent("click");
    await page.getByRole("button", { name: "Undo", exact: true }).click();
    const notice = page.getByRole("alert").filter({ hasText: "The message is in Drafts." });
    await expect(notice).toBeVisible();
    await page.route("**/api/email/sync", (r) =>
      r.fulfill({ status: 502, contentType: "application/json", body: JSON.stringify({ detail: "No mail server" }) }));
    await page.getByRole("button", { name: /^Refresh/ }).first().dispatchEvent("click");
    await expect(notice).toContainText("No mail server");
    await expect(notice).toContainText("The message is in Drafts.");
    await page.screenshot({ path: test.info().outputPath("notice.png") });
  });
});
