import { test } from "@playwright/test";
import { captureContexts, gotoAndSettle, stubApi, watchErrors, writeNotes } from "./harness";

/**
 * MIQ-5a visual review rig: the Email list with a search result that holds
 * keyword rows and "Related" rows. Run by name:
 *
 *     npx playwright test e2e/visual/email-related.visual.ts --project=visual
 */
const OUT = process.env.UX_OUT || "ux-shots/email-related";

const ACCOUNT = {
  id: "acc-1",
  provider: "gmail",
  email_address: "you@example.com",
  label: "Work",
  unread_count: 4,
  sync_enabled: true,
  is_default: true,
  initial_sync_done: true,
};

const SUBJECTS = [
  "Quarterly invoice for the Delhi office",
  "Re: invoice 4471 payment schedule",
  "Vendor invoice overdue reminder",
  "Fwd: Invoice from Acme Logistics",
  "Invoice approval needed by Friday",
  "Re: Re: Invoice dispute with a very long subject line that must truncate cleanly",
  "Your receipt and invoice",
  "Invoice batch 12 for review",
];
const SENDERS = ["Priya Nair", "Accounts Payable", "Rahul Mehta", "Acme Logistics Billing Team", "Sana Iqbal", "Dev Patel", "Billing", "Meera Rao"];

function row(i: number, related: boolean) {
  return {
    id: `m-${i}`,
    provider_message_id: `pm-${i}`,
    thread_id: `t-${i}`,
    thread_count: i % 3 === 0 ? 4 : 1,
    account_id: "acc-1",
    from_address: { name: SENDERS[i % SENDERS.length], email: "x@example.com" },
    to_addresses: [{ name: "You", email: "you@example.com" }],
    subject: related ? `Payment timing for the supplier (${i})` : SUBJECTS[i % SUBJECTS.length],
    snippet: related ? "We can settle the supplier balance next week once approved." : "Please find the invoice attached for your review.",
    has_attachments: i % 2 === 0,
    is_read: i % 3 !== 1,
    is_starred: i === 2,
    importance: "normal",
    labels: [],
    folder: "INBOX",
    received_at: new Date(Date.now() - i * 3600_000 * 5).toISOString(),
    synced_at: new Date().toISOString(),
    related: related || undefined,
    also_in: [],
  };
}

// Related rows: three, one of which also has a thread count (pill beside pill).
const emails = [
  ...Array.from({ length: 8 }, (_, i) => row(i, false)),
  row(8, true),
  row(9, true),
  { ...row(12, true), thread_count: 5 },
];

test("email list with related hits", async ({ page }) => {
  test.setTimeout(300_000);
  const seen = new Set<string>();
  const errors = watchErrors(page);
  await stubApi(
    page,
    {
      "auth/me": { email: "you@example.com", name: "You" },
      "email/accounts": [ACCOUNT],
      folders: [{ id: "INBOX", name: "Inbox", type: "inbox", unread_count: 4 }],
      "email/search": { emails, total: 205, page: 1, page_size: 100, hybrid: true, broadened: false, related_count: 3 },
      "email/messages": { emails, total: 205, page: 1, page_size: 100 },
    },
    { seen },
  );
  await gotoAndSettle(page, "/email");
  const box = page.getByPlaceholder(/^Search|^Filter/).first();
  await box.click();
  await box.fill("invoice");
  await box.press("Enter");
  await page.waitForTimeout(3000);
  // Related rows come after the keyword rows. Scroll the first into view.
  await page.locator("[data-email-related]").first().scrollIntoViewIfNeeded();
  await page.evaluate(() => {
    const rows = document.querySelectorAll("[data-email-row]");
    rows[rows.length - 1]?.scrollIntoView({ block: "end" });
  });
  await captureContexts(page, "email-related", {
    out: OUT,
    only: ["dark-1440", "light-1440", "compact-1440", "accent-violet-1440"],
  });
  // Mobile: the layout scrolls differently, so scroll again after the resize.
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForTimeout(800);
  await page.locator("[data-email-related]").first().scrollIntoViewIfNeeded();
  await page.waitForTimeout(500);
  await page.screenshot({ path: `${OUT}/email-related--mobile-390.png` });
  await page.screenshot({ path: `${OUT}/email-related--mobile-390-full.png`, fullPage: true });
  writeNotes(OUT, seen, errors);
});
