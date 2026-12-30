import { expect, test, type Page, type Route } from "@playwright/test";

/**
 * The link of a WhatsApp message, `/open?item=<key>&org=<id>`, in a phone
 * browser (WN-4, `proactive_reach.md` §9.4).
 *
 *   1. The active account's org: one read of the key, then the item. Back does
 *      not return to `/open`.
 *   2. Another signed-in account's org: the switch comes first. The page never
 *      asks for the item as the wrong account.
 *   3. A closed item says so, and a source that did not answer offers a retry.
 *
 * The server half is `tests/unit/test_reach_open_link_r8.py`. The sign-in
 * keeps the address of the link: `src/proxy.test.ts`. ⚠️ No test runs inside
 * WhatsApp on a real phone. A person checks that.
 */

const DIGEST = "0123456789abcdef0123456789abcdef";
const ITEM = "/approvals?action=a1";
const ACTIVE_ORG = "11111111-1111-4111-8111-111111111111";
const OTHER_ORG = "22222222-2222-4222-8222-222222222222";

const MEMBER = {
  authenticated: true,
  email: "asha@example.com",
  is_admin: true,
  features: ["tasks", "email", "projects", "people", "chat", "approvals"],
  permissions: [], capabilities: [],
  roles: ["owner"],
  organization: { id: ACTIVE_ORG, slug: "acme", display_name: "Acme Works" },
};

const SESSION = {
  user: { email: "asha@example.com", name: "Asha Rao" },
  expires: "2099-01-01T00:00:00.000Z",
};

const ACCOUNTS = {
  enabled: true,
  active: { email: "asha@example.com", name: "Asha Rao", organization_id: ACTIVE_ORG },
  others: [
    { slot: 0, email: "ops@example.com", name: null, organization: "Acme Works", organization_id: ACTIVE_ORG },
    { slot: 2, email: "asha@example.org", name: "Asha Rao", organization: "Borealis Tools", organization_id: OTHER_ORG },
  ],
};


async function stub(page: Page, calls: string[], status = 200) {
  await page.route("**/api/**", async (route: Route) => {
    const req = route.request();
    const path = new URL(req.url()).pathname;
    const json = (body: unknown, code = 200) =>
      route.fulfill({ status: code, contentType: "application/json", body: JSON.stringify(body) });
    if (path === "/api/auth/me") return json(MEMBER);
    if (path === "/api/auth/session") return json(SESSION);
    if (path === "/api/health") return json({ gateway: "up" });
    if (path === "/api/accounts") return json(ACCOUNTS);
    if (path === "/api/accounts/switch" || path === "/api/shell/feed/open-item") {
      calls.push(`${path} ${req.postData() ?? ""}`);
      if (path.endsWith("switch")) return json({ ok: true, email: "asha@example.org" });
      return json(status === 200 ? { href: ITEM, session_id: null, closed: false } : { error: "x" }, status);
    }
    if (path === "/api/auth/me/shell") {
      return json({ preset: null, answered: "skipped", pins: null, known: null, cardOrder: null, newOrder: null });
    }
    if (path === "/api/shell/needs") return json({ count: 0, total: 0, items: [], sources: {} });
    return json([]);
  });
}

const ASK = `/api/shell/feed/open-item {"item":"${DIGEST}"}`;
const atItem = (u: URL) => `${u.pathname}${u.search}` === ITEM;

test.use({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });

test("the link opens the item, and Back does not return to the link", async ({ page }) => {
  const calls: string[] = [];
  await stub(page, calls);
  await page.goto("/settings/appearance");
  await page.goto(`/open?item=${DIGEST}&org=${ACTIVE_ORG}`);
  await page.waitForURL(atItem);
  expect(new Set(calls)).toEqual(new Set([ASK]));
  await page.goBack();
  await page.waitForURL((u) => u.pathname === "/settings/appearance");
});

test("a link of the other company switches the account before it asks", async ({ page }) => {
  const calls: string[] = [];
  await stub(page, calls);
  await page.goto(`/open?item=${DIGEST}&org=${OTHER_ORG}`);
  await page.waitForURL(atItem);
  expect(calls[0]).toBe('/api/accounts/switch {"slot":2}');
  expect(new Set(calls.slice(1))).toEqual(new Set([ASK]));
});

test("a closed item says so and offers My Day", async ({ page }) => {
  await stub(page, [], 404);
  await page.goto(`/open?item=${DIGEST}&org=${ACTIVE_ORG}`);
  await expect(page.getByText("This item is closed, or you cannot open it any more.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Open My Day" })).toBeVisible();
});

test("a source that did not answer offers a retry", async ({ page }) => {
  await stub(page, [], 503);
  await page.goto(`/open?item=${DIGEST}&org=${ACTIVE_ORG}`);
  await expect(page.getByRole("button", { name: "Try again" })).toBeVisible();
});

const IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko)";

test.describe("from a link to the home screen (WN-9, an iPhone)", () => {
  test.describe("in Safari", () => {
    test.use({ userAgent: `${IPHONE} Version/18.5 Mobile/15E148 Safari/604.1` });

    test("the third visit shows the install offer, and it shows once", async ({ page, context }) => {
      test.setTimeout(90_000); // four visits, and each one waits out the 4 s
      const offer = "Tap the Share button, then Add to Home Screen.";
      for (const visit of [1, 2, 3, 4]) {
        // WhatsApp opens each link in a new tab.
        const tab = visit === 1 ? page : await context.newPage();
        await stub(tab, []);
        await tab.goto(`/open?item=${DIGEST}`);
        await tab.waitForURL(atItem);
        if (visit === 3) {
          await expect(tab.getByText(offer)).toBeVisible({ timeout: 10_000 });
          if (process.env.UX_OUT) await tab.screenshot({ path: `${process.env.UX_OUT}/offer-390.png` });
          // Nobody closes the toast. The tab just closes.
        } else {
          await tab.waitForTimeout(6_000); // the offer waits 4 s
          await expect(tab.getByText(offer)).toHaveCount(0);
        }
        await tab.close();
      }
    });
  });

  test.describe("inside WhatsApp", () => {
    test.use({ userAgent: `${IPHONE} Mobile/15E148` });

    test("the sign-in says it too, because a member can stop there", async ({ page }) => {
      await stub(page, []);
      await page.goto(`/signin?callbackUrl=${encodeURIComponent(`/open?item=${DIGEST}&org=${ACTIVE_ORG}`)}`);
      await expect(page.getByText("Tap the menu of this window, then Open in Safari.")).toBeVisible({ timeout: 10_000 });
    });

    test("the first visit says how to open Safari", async ({ page }) => {
      await stub(page, []);
      await page.goto(`/open?item=${DIGEST}`);
      await page.waitForURL(atItem);
      await expect(page.getByText("Tap the menu of this window, then Open in Safari.")).toBeVisible({ timeout: 10_000 });
      if (process.env.UX_OUT) await page.screenshot({ path: `${process.env.UX_OUT}/browser-390.png` });
    });
  });
});
