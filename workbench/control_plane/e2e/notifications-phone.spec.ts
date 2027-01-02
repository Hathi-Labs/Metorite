import { expect, test } from "@playwright/test";

/**
 * Settings → Notifications on a phone (task 7320): the controls of a row wrap, so none
 * goes past the edge of its card. The widest row is the quiet hours with "Use default".
 * `vitest` has no layout here. Everything under `/api/**` is a stub.
 */
test("the rows fit a phone, with each Use default shown", async ({ page }) => {
  // The dev server builds the page on the first visit.
  test.setTimeout(120_000);
  const quiet = { from: "21:00", to: "08:00" };
  await page.route("**/api/**", (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/auth/me") {
      return route.fulfill({ json: {
        email: "asha@northwind.example", is_admin: false, features: [], permissions: [], capabilities: [], roles: ["member"] } });
    }
    if (path.endsWith("/reach/settings")) {
      return route.fulfill({ json: {
        available: true, whatsapp: { linked: true, nudges: true },
        chosen: { cap: 2, quiet, brief_at: "08:00" },
        effective: { channels: {}, cap: 2, quiet, brief: true, brief_at: "08:00", hide: false } } });
    }
    return route.fulfill({ json: [] });
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/settings/notifications");
  const end = page.getByLabel("Quiet hours end");
  await expect(end).toBeVisible({ timeout: 90_000 });
  await expect(page.getByRole("button", { name: "Use default" })).toHaveCount(3);
  const outside = await page.locator("main section").evaluateAll((cards) =>
    cards.flatMap((card) => {
      const edge = card.getBoundingClientRect().right;
      return [...card.querySelectorAll("input, button")].filter((c) => c.getBoundingClientRect().right > edge + 1)
        .map((c) => c.getAttribute("aria-label") ?? c.textContent);
    }));
  expect(outside).toEqual([]);
});
