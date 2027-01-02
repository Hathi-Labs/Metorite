import { expect, test } from "@playwright/test";

import { stubApi } from "./visual/harness";

/**
 * Task 7534: the Remove and the Delete permanently dialogs of a person work
 * with the keyboard. Both were drawn by hand, so Escape did nothing and Tab
 * walked into the page behind them.
 *
 * Mutation: put the `fixed inset-0` overlay back in `MemberDangerZone.tsx`,
 * and both tests go red. Take `WholeTitle` off a title, and the test
 * of that dialog goes red. `modal.spec.ts` is in quarantine, so these tests run
 * the keys here.
 */
const EMAIL = "dana@example.com";
const NAME = "Priyadarshini Venkataraman Subramaniam";
const ME = {
  authenticated: true, email: "admin@example.com", name: "Admin", is_active: true, is_admin: true,
  features: [], permissions: ["*"], capabilities: ["admin:members:read", "admin:members:manage"],
  roles: ["admin"], organization: { id: "org1", slug: "acme", display_name: "Acme" },
};

for (const [status, act, first] of [
  ["active", "Remove", "Cancel"],
  ["removed", "Delete permanently", `Type ${EMAIL} to confirm`],
] as const) {
  test(`${act}: the focus goes in, stays in, and comes back after Escape`, async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 640 });
    const writes: string[] = [];
    page.on("request", (r) => {
      if (r.method() === "DELETE") writes.push(r.url());
    });
    await stubApi(page, {
      "auth/me": ME,
      "admin/members/": {
        email: EMAIL, display_name: NAME, status, roles: ["member"], overrides: [], granted: [],
        denied: [], features: [], agents: [], integrations: [], capabilities: [],
      },
      "example.com/seal-preview": { total: 14, handed_over: 3, sealed: 11, tasks: 14, projects: 2 },
      "admin/roles": [],
    }, { arrayPaths: /^(notes|chat|agent|apps)\// });
    await page.goto(`/settings/members/${encodeURIComponent(EMAIL)}`);
    await page.getByRole("button", { name: /Danger zone/ }).click();
    const opener = page.getByRole("button", { name: act, exact: true });
    await opener.click();

    const dialog = page.getByRole("dialog");
    await expect(dialog).toBeVisible();
    // The focus starts on a control that changes nothing.
    await expect(dialog.getByLabel(first, { exact: true }).or(
      dialog.getByText(first, { exact: true })).and(page.locator(":focus"))).toHaveCount(1);
    // The whole title shows: the name, and what the act does.
    const title = dialog.getByRole("heading");
    await expect(title).toContainText(NAME);
    expect(await title.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(0);
    // The act is on the screen at 390, although the words are longer than it.
    await expect(dialog.getByRole("button", { name: act, exact: true })).toBeInViewport({ ratio: 1 });
    for (let i = 0; i < 8; i++) {
      await page.keyboard.press(i < 5 ? "Tab" : "Shift+Tab");
      // A focus guard of the trap can hold the focus for a moment.
      await expect.poll(() => dialog.evaluate((el) => el.contains(document.activeElement))).toBe(true);
    }
    await page.keyboard.press("Escape");
    await expect(dialog).toHaveCount(0);
    await expect(opener).toBeFocused();
    // A click outside closes it too, and sends nothing.
    await opener.click();
    await expect(dialog).toBeVisible();
    await page.mouse.click(3, 3);
    await expect(dialog).toHaveCount(0);
    expect(writes).toEqual([]);
  });
}
