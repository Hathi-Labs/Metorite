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
 * The "slow read" tests hold the read of the pop-out, and the member changes
 * the From, or opens New in another mailbox, before it ends. The late read
 * must sign nothing.
 * Mutations caught: `ComposePanel` seeds with `appendSignature`, the pane
 * names no `keptBody`, the client drops `signature_texts_held`, and the
 * pop-out trusts the forms that the session read first, and the seed of
 * `ComposePanel` has no check of the session or of the From.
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
/** A second mailbox, with one pasted signature. */
const HOME = {
  ...ACCOUNT, id: "7c9e6679-7425-40de-944b-e07fc1f90ae8",
  email_address: "asha@home.example.com", label: "Home",
};
const HOME_SIG = "-- Asha, Home";
/** A third one, for two changes of From. */
const LAB = {
  ...ACCOUNT, id: "7c9e6679-7425-40de-944b-e07fc1f90ae9",
  email_address: "asha@lab.example.com", label: "Lab",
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

/** `now` is the answer once the draft is open, when it differs from `first`.
 *  With `slow`, the member has three mailboxes, and the read of the pop-out
 *  waits for `release`. */
async function openPoppedOut(
  page: Page, reply: string, first: Record<string, unknown> = layout(reply), now = first,
  slow = false,
) {
  let answer = first;
  let held: Promise<void> | null = null;
  let release = () => {};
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
  await page.route("**/api/email/accounts", (r) => json(r, slow ? [ACCOUNT, HOME, LAB] : [ACCOUNT]));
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
  await page.route(/.*\/api\/email\/assistant\/settings.*/, async (r) => {
    const id = new URL(r.request().url()).searchParams.get("account_id");
    if (id === HOME.id) {
      return json(r, { account_id: id, about: "", signature: "", signature_text: HOME_SIG });
    }
    const body = { account_id: id, about: "", signature: "", ...answer };
    if (held) await held;
    return json(r, body);
  });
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
  if (slow) held = new Promise<void>((done) => { release = done; });
  await page.getByRole("button", { name: "Pop out to full composer" }).click();
  const box = page.getByPlaceholder("Write your message...");
  await expect(box).toBeVisible();
  return { box, puts, text, release };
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

  test("a stored reply with no form opens with the compact form that the server adds", async ({ page }) => {
    const { box } = await openPoppedOut(page, "", layout(SHORT));
    await expect(box).toHaveValue(`${TEXT}\n\n${SHORT}`);
  });

  // Task 6608: the signature is only a name, and the draft names that person.
  for (const [name, first] of [
    ["a pasted name", { signature_text: "Asha Rao" }],
    ["a layout with a compact name", {
      signature_text: "Asha Rao\nasha@example.com", signature_text_reply: "Asha Rao",
      signature_text_forward: "Asha Rao",
      signature_texts_held: ["Asha Rao\nasha@example.com", "Asha Rao"],
    }],
  ] as const) {
    test(`${name}: a name in a sentence stays, and one signature is under it`, async ({ page }) => {
      const { box, puts, text } = await openPoppedOut(page, "Asha Rao will call you at five.", first);
      const want = `${text}\n\nAsha Rao`;
      await expect(box).toHaveValue(want);
      await box.fill(`Dear Ravi. ${want}`);
      await expect.poll(() => puts.at(-1)?.body, { timeout: 15_000 }).toBe(`Dear Ravi. ${want}`);
    });
  }

  // One pasted signature: the case that main has too.
  const ONE = { signature_text: FULL };

  test("slow read, and a change of From: only the new mailbox signs", async ({ page }) => {
    const { box, puts, release } = await openPoppedOut(page, FULL, ONE, ONE, true);
    const want = `${TEXT}\n\n${HOME_SIG}`;
    await page.getByRole("button", { name: "Send from", exact: true }).last().click();
    await page.getByRole("option", { name: /home\.example/ }).click();
    await expect(box).toHaveValue(want);
    release();
    await page.waitForTimeout(500);
    await expect(box).toHaveValue(want);
    await box.fill(`Dear Ravi. ${await box.inputValue()}`);
    await expect.poll(() => puts.filter((p) => p.account_id === HOME.id).at(-1)?.body, { timeout: 15_000 })
      .toContain("Dear Ravi.");
    for (const put of puts.filter((p) => p.account_id === HOME.id)) {
      expect(signatures(String(put.body))).toBe(0); // none of the old mailbox
      expect(String(put.body).split(HOME_SIG)).toHaveLength(2);
    }
  });

  test("slow read, and a From change of an unsigned text: the new mailbox signs", async ({ page }) => {
    const { box, release } = await openPoppedOut(page, "", ONE, ONE, true);
    await page.getByRole("button", { name: "Send from", exact: true }).last().click();
    await page.getByRole("option", { name: /home\.example/ }).click();
    await expect(box).toHaveValue(`${TEXT}\n\n${HOME_SIG}`);
    release();
    await page.waitForTimeout(500);
    await expect(box).toHaveValue(`${TEXT}\n\n${HOME_SIG}`);
  });

  /** Holds the read of HOME, and changes the From to it. */
  async function changeToSlowHome(page: Page) {
    const popped = await openPoppedOut(page, FULL, ONE, ONE, true);
    let release = () => {};
    const held = new Promise<void>((done) => { release = done; });
    await page.route(new RegExp(`assistant/settings.*${HOME.id}`), async (r) => {
      await held;
      await r.fallback();
    });
    popped.release();
    const from = page.getByRole("button", { name: "Send from", exact: true }).last();
    await from.click();
    await page.getByRole("option", { name: /home\.example/ }).click();
    return { ...popped, from, release };
  }

  test("an overtaken From change does nothing: the last choice stays", async ({ page }) => {
    const { from, release } = await changeToSlowHome(page);
    await from.click();
    await page.getByRole("option", { name: /lab\.example/ }).click();
    await expect(from).toContainText(LAB.email_address);
    release();
    await page.waitForTimeout(500);
    await expect(from).toContainText(LAB.email_address);
  });

  test("a From change of a closed window does nothing to the next one", async ({ page }) => {
    const { box, from, release } = await changeToSlowHome(page);
    await page.getByRole("button", { name: "Close the draft" }).click();
    await expect(box).toBeHidden();
    await page.locator('button[title="New Email"]:visible').first().click();
    await expect(box).toHaveValue(FULL);
    release();
    await page.waitForTimeout(500);
    await expect(from).toContainText(ACCOUNT.email_address);
    await expect(box).toHaveValue(FULL);
  });

  test("slow read, then New in another mailbox: the new mail keeps its own signature", async ({ page }) => {
    const { box, release } = await openPoppedOut(page, FULL, ONE, ONE, true);
    await page.getByRole("button", { name: "Close the draft" }).click();
    await expect(box).toBeHidden();
    await page.getByText(HOME.email_address).first().click();
    await page.locator('button[title="New Email"]:visible').first().click();
    await expect(box).toHaveValue(HOME_SIG);
    release();
    await page.waitForTimeout(500);
    await expect(box).toHaveValue(HOME_SIG);
  });
});
