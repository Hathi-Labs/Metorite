import { expect, test, type Page, type Route } from "@playwright/test";

/**
 * WS-17 SG-5b part 2 (`email_app_master_plan.md` §23.3.6): a pop-out of a
 * reply that Metorite drafted carries one signature.
 *
 * The server signs the draft by its kind: compact in `short`, none in `none`.
 * Before the fix the full composer knew the full form only, so it added that
 * form under the compact one, and the mail carried two.
 * Each test opens the stored draft with Reply, pops it out, edits it, and
 * counts the signatures in the box and in the PUT that follows.
 * The last two tests change the signature after the draft was written.
 * Mutations caught: `ComposePanel` seeds with `appendSignature`, the pane
 * names no `keptBody`, the client drops `signature_texts_held`, and the
 * pop-out trusts the forms that the session read first.
 */

const ACCOUNT = {
  id: "7c9e6679-7425-40de-944b-e07fc1f90ae7",
  provider: "microsoft",
  email_address: "asha@contoso.example.com",
  label: "Work",
  unread_count: 0,
  sync_enabled: true,
  sync_status: "idle",
  initial_sync_done: true,
};
const MAIL = "0f8fad5b-d9cb-469f-a165-70867728950a";
const DRAFT = "0f8fad5b-d9cb-469f-a165-70867728950d";
const FULL = "Asha Rao\nSales Lead\nContoso\n+91 98450 12345";
const SHORT = "Asha Rao · Sales Lead · Contoso · +91 98450 12345";
const TEXT = "Hi Ravi,\n\nThe quote stands until Friday.";
const MODES = [
  { mode: "short", reply: SHORT, count: 1 },
  { mode: "none", reply: "", count: 0 },
  { mode: "full", reply: FULL, count: 1 },
];
const signatures = (text: string) => text.split("Asha Rao").length - 1;

function row(id: string, over: Record<string, unknown>) {
  return {
    id,
    provider_message_id: `pm-${id.slice(-1)}`,
    thread_id: "t-1",
    account_id: ACCOUNT.id,
    from_address: { name: "Ravi Nair", email: "ravi@example.com" },
    to_addresses: [{ name: "Asha Rao", email: ACCOUNT.email_address }],
    subject: "Quote for the pilot",
    snippet: "Is the quote still good?",
    body_text: "Hi,\n\nIs the quote still good?\n\nRavi",
    folder: "inbox",
    is_read: true,
    received_at: "2026-12-22T10:00:00Z",
    has_attachments: false,
    attachments: [],
    ...over,
  };
}

/** The settings answer of a layout mailbox: the reply form of its mode, and
 *  each form that a stored draft can hold. */
const layout = (reply: string) => ({
  signature_text: FULL, signature_text_reply: reply, signature_text_forward: reply,
  signature_texts_held: [FULL, SHORT],
});

/** `now` is the answer once the draft is open, when it differs from `first`. */
async function openPoppedOut(
  page: Page, reply: string, first: Record<string, unknown> = layout(reply), now = first,
) {
  let answer = first;
  const puts: Record<string, unknown>[] = [];
  const json = (route: Route, body: unknown) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
  const text = reply ? `${TEXT}\n\n${reply}` : TEXT;
  const mail = row(MAIL, {});
  const draft = row(DRAFT, {
    from_address: { name: "Asha Rao", email: ACCOUNT.email_address },
    to_addresses: [{ name: "Ravi Nair", email: "ravi@example.com" }],
    subject: "Re: Quote for the pilot",
    snippet: TEXT,
    body_text: text,
    folder: "drafts",
    received_at: "2026-12-22T11:00:00Z",
  });

  // The fallback first: Playwright tries the LAST route first.
  await page.route("**/api/**", (r) => json(r, {}));
  await page.route("**/api/health", (r) => json(r, { gateway: "up" }));
  await page.route("**/api/email/accounts", (r) => json(r, [ACCOUNT]));
  await page.route(/.*\/api\/email\/accounts\/[^/]+\/folders.*/, (r) =>
    json(r, [{ provider_folder_id: "inbox", name: "Inbox", type: "system", message_count: 1, unread_count: 0 }]));
  await page.route(/.*\/api\/email\/accounts\/[^/]+\/labels.*/, (r) => json(r, []));
  await page.route(/.*\/api\/email\/messages\/facets.*/, (r) => json(r, { folder: "inbox", total: 0, unread: 0, labels: {} }));
  await page.route(/.*\/api\/email\/(messages|search)\?.*/, (r) => {
    const thread = new URL(r.request().url()).searchParams.get("thread_id");
    const emails = thread ? [mail, draft] : [mail];
    return json(r, { emails, total: emails.length, page: 1, page_size: 50 });
  });
  await page.route(new RegExp(`.*/api/email/messages/${MAIL}(\\?.*)?$`), (r) => json(r, mail));
  await page.route(new RegExp(`.*/api/email/messages/${DRAFT}(\\?.*)?$`), (r) => json(r, draft));
  await page.route(/.*\/api\/email\/sent-from.*/, (r) => json(r, {}));
  await page.route(/.*\/api\/email\/contacts\/suggest.*/, (r) => json(r, []));
  const settings = page.waitForResponse(/\/api\/email\/assistant\/settings/);
  await page.route(/.*\/api\/email\/assistant\/settings.*/, (r) =>
    json(r, {
      account_id: ACCOUNT.id, about: "", signature: "",
      ...answer,
    }));
  await page.route(/.*\/api\/email\/drafts$/, (r) => {
    const body = JSON.parse(r.request().postData() ?? "{}");
    puts.push(body);
    return json(r, { ...draft, body_text: body.body });
  });

  await page.goto(`/email?email=${MAIL}&account=${ACCOUNT.id}`);
  await expect(page.getByText("Is the quote still good?").first()).toBeVisible({ timeout: 60_000 });
  await settings;
  await page.locator('button[title="Reply"]:visible').first().click();
  const inline = page.getByPlaceholder("Write your reply…");
  // Reply continues the stored draft, with its own text.
  await expect(inline).toHaveValue(text, { timeout: 15_000 });
  answer = now;
  await page.getByRole("button", { name: "Pop out to full composer" }).click();
  const box = page.getByPlaceholder("Write your message...");
  await expect(box).toBeVisible();
  return { box, puts, text };
}

test.describe("A pop-out of a stored reply carries one signature", () => {
  // The first visit compiles the page on a cold `next dev`.
  test.describe.configure({ timeout: 120_000 });

  for (const { mode, reply, count } of MODES) {
    test(`${mode}: ${count} in the box and in the save`, async ({ page }) => {
      const { box, puts, text } = await openPoppedOut(page, reply);
      // The seed is async, so give a wrong one the time to land.
      await page.waitForTimeout(500);
      await expect(box).toHaveValue(text);

      await box.fill(`Dear Ravi. ${text}`);
      await expect.poll(() => puts.some((p) => String(p.body).startsWith("Dear Ravi.")), { timeout: 15_000 })
        .toBe(true);
      for (const put of puts) {
        expect(signatures(String(put.body))).toBe(count);
        // The save names the stored draft and no kind, so the server reads the
        // kind of the row and signs by it.
        expect(put.draft_id).toBe(DRAFT);
        expect(put.kind ?? null).toBeNull();
        expect(put.reply_to_message_id ?? null).toBeNull();
      }
    });
  }

  const CHANGES = [
    { name: "the mode is full now", first: layout(FULL), now: layout(FULL) },
    // The session read the mailbox before the member chose the layout.
    { name: "the layout came during the session", first: { signature_text: FULL }, now: layout(SHORT) },
  ];
  for (const { name, first, now } of CHANGES) {
    test(`a compact draft, and ${name}: one signature`, async ({ page }) => {
      const { box, puts, text } = await openPoppedOut(page, SHORT, first, now);
      await page.waitForTimeout(500);
      await expect(box).toHaveValue(text);
      await expect.poll(() => puts.length, { timeout: 15_000 }).toBeGreaterThan(0);
      for (const put of puts) expect(signatures(String(put.body))).toBe(1);
    });
  }
});
