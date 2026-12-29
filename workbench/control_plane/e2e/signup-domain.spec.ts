import { expect, test, type Page } from "@playwright/test";

import { axeFaults } from "./axe";

/**
 * SGN-5 (task 6618): the line of the sign-up form that opens a new company to the mail domain of its
 * founder. The suite has no gateway, so the page reads "no offer". A client navigation reads the
 * page as data, and this puts an offer in it, as `a11y.spec.ts` puts the providers in the sign-in.
 */
async function openWithOffer(page: Page, theme = "light") {
  await page.addInitScript((t) => localStorage.setItem("theme", t), theme);
  await page.route(/\/signup\?.*_rsc/, async (r) => {
    const res = await r.fetch();
    await r.fulfill({ response: res, body: (await res.text()).replace('"joinDomain":null', '"joinDomain":"acmelabs.com"') });
  });
  await page.goto("/signin");
  await expect(page.getByText("No sign-in provider")).toBeVisible({ timeout: 90_000 });
  await page.waitForFunction(() => Boolean((window as { next?: { router?: unknown } }).next?.router));
  await page.evaluate(() => (window as unknown as { next: { router: { push: (h: string) => void } } }).next.router.push("/signup?offer=1"));
  await expect(page.getByRole("switch")).toBeVisible({ timeout: 90_000 });
}

const NAME = /^People with an @acmelabs\.com address can join .* as members\.$/;

for (const theme of ["light", "dark"]) {
  test(`the domain line passes axe, and its name and hint are read (${theme})`, async ({ page }) => {
    test.setTimeout(300_000);
    await openWithOffer(page, theme);
    const line = page.getByRole("switch", { name: NAME });
    await expect(line).toBeChecked();
    await expect(line).toHaveAccessibleName("People with an @acmelabs.com address can join your company as members.");
    await expect(line).toHaveAccessibleDescription(/They need no invitation/);
    expect(await axeFaults(page), "on").toEqual([]);
    await line.click();
    await expect(line).not.toBeChecked();
    expect(await axeFaults(page), "off").toEqual([]);
  });
}

test("a keyboard turns it off, and the browser sends the choice and no domain", async ({ page }) => {
  test.setTimeout(300_000);
  let sent: Record<string, unknown> = {};
  await page.route("**/api/signup", (r) => {
    sent = r.request().postDataJSON() as Record<string, unknown>;
    return r.fulfill({ json: { admit: false, code: "SlugTaken" } });
  });
  await openWithOffer(page);
  await page.getByLabel("Organization name").fill("Acme Labs");
  await page.getByLabel("Registered state", { exact: true }).focus();
  await page.keyboard.type("Kerala");
  const line = page.getByRole("switch", { name: NAME });
  await expect(line).toHaveAccessibleName("People with an @acmelabs.com address can join Acme Labs as members.");

  // The line stands after the last field and before the main act.
  await page.getByLabel("GSTIN (optional)", { exact: true }).focus();
  await page.keyboard.press("Tab");
  await expect(line).toBeFocused();
  const act = page.getByRole("button", { name: "Create new organization" });
  await act.click();
  await expect.poll(() => sent.domain_join).toBe(true);

  await line.focus();
  await page.keyboard.press("Space");
  await expect(line).not.toBeChecked();
  await page.keyboard.press("Tab");
  await expect(act).toBeFocused();
  await page.keyboard.press("Enter");
  await expect.poll(() => sent.domain_join).toBe(false);
  expect(Object.keys(sent)).not.toContain("domain");
  expect(JSON.stringify(sent)).not.toContain("acmelabs.com");
});

test("a press on the words turns the switch, and a page with no offer has none", async ({ page }) => {
  test.setTimeout(300_000);
  await openWithOffer(page);
  await page.getByText("People with an @acmelabs.com address").click();
  await expect(page.getByRole("switch")).not.toBeChecked();
  await page.goto("/signup");
  await expect(page.getByLabel("Organization name")).toBeVisible({ timeout: 90_000 });
  await expect(page.getByRole("switch")).toHaveCount(0);
});
