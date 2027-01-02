import { expect, test, type Page } from "@playwright/test";

/**
 * The dialogs of the Danger zone on a short phone (task 4642). The title and
 * both buttons show on open, no text is cut, Escape closes, and Tab stays inside. `vitest` has no
 * layout here, so these facts live in this file. Everything under `/api/**` is a stub.
 */

// No hyphen: a browser may break a line there, and then a label with no wrap rule still fits.
const EMAIL = "anantharamakrishnan.venkatasubramanian.of.the.plant@northwindindustries.example";
const NAME = "Anantharamakrishnan Venkatasubramanian of Northwind Industries";

async function open(page: Page, status: "active" | "invited" | "removed") {
  const writes: string[] = [];
  await page.route("**/api/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (request.method() !== "GET") writes.push(`${request.method()} ${decodeURIComponent(path)}`);
    if (path === "/api/auth/me") {
      return route.fulfill({ json: {
        email: "asha@northwind.example", is_admin: true, features: [], permissions: ["*"],
        capabilities: ["admin:members:read"], roles: ["admin"] } });
    }
    if (path === "/api/auth/me/zone") return route.fulfill({ json: { timezone: "Asia/Kolkata" } });
    if (path.endsWith("/access")) {
      return route.fulfill({ json: {
        email: EMAIL, display_name: NAME, status, roles: ["member"],
        features: [], agents: [], integrations: [], capabilities: [], overrides: [] } });
    }
    if (path.endsWith("/seal-preview")) return route.fulfill({ json: null });
    return route.fulfill({ json: request.method() === "GET" ? [] : { deleted: {}, kept: {} } });
  });
  await page.setViewportSize({ width: 390, height: 667 });
  await page.goto(`/settings/members/${encodeURIComponent(EMAIL)}`);
  await page.getByRole("button", { name: "Danger zone" }).click({ timeout: 30_000 });
  return writes;
}

const ACTS = [
  { status: "removed", act: "Delete permanently", title: "Delete permanently?" },
  { status: "active", act: "Remove", title: "Remove this member?" },
  { status: "active", act: "Suspend", title: "Suspend this member?" },
  { status: "invited", act: "Revoke invite", title: "Revoke this invite?" },
] as const;

for (const { status, act, title } of ACTS) {
  test(`${act}: the title and both buttons show on open, and Escape closes it`, async ({ page }) => {
    const writes = await open(page, status);
    const opener = page.getByRole("button", { name: act, exact: true });
    await opener.click();
    const dialog = page.getByRole("dialog");
    const heading = dialog.getByRole("heading", { name: title });
    const cancel = dialog.getByRole("button", { name: "Cancel", exact: true }).last();
    const confirm = dialog.getByRole("button", { name: act, exact: true });
    for (const part of [heading, cancel, confirm]) await expect(part).toBeInViewport({ ratio: 1 });
    // Enter on open must not do the act. Suspend can be undone, so it keeps the usual focus.
    if (act !== "Suspend") await expect(cancel).toBeFocused();
    // The whole name shows, and no line of the dialog is wider than its box.
    await expect(dialog.getByText(NAME)).toBeInViewport({ ratio: 1 });
    expect(await dialog.evaluate((d) =>
      [...d.querySelectorAll("*")].filter((e) => !e.matches(".sr-only, input") && e.clientWidth > 0 && e.scrollWidth > e.clientWidth + 1).map((e) => e.textContent),
    )).toEqual([]);

    // Tab goes round inside the dialog.
    for (let i = 0; i < 8; i++) {
      await page.keyboard.press("Tab");
      await expect.poll(() => dialog.evaluate((d) => d.contains(document.activeElement))).toBe(true);
    }
    await page.keyboard.press("Escape");
    await expect(dialog).toHaveCount(0);
    await expect(opener).toBeFocused();
    expect(writes).toEqual([]);
  });
}

test("Delete permanently: the warning and the whole name show first, and only the typed address opens the act", async ({ page }) => {
  const writes = await open(page, "removed");
  await page.getByRole("button", { name: "Delete permanently", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText(/^This cannot be undone\./)).toBeInViewport();
  const name = dialog.getByText(NAME);
  await expect(name).toBeInViewport({ ratio: 1 });
  expect(await name.evaluate((e) => e.scrollWidth <= e.clientWidth)).toBe(true);
  const confirm = dialog.getByRole("button", { name: "Delete permanently", exact: true });
  await expect(confirm).toBeDisabled();
  await dialog.getByRole("textbox").fill(EMAIL);
  await expect(dialog.getByRole("heading", { name: "Delete permanently?" })).toBeInViewport({ ratio: 1 });
  await confirm.click();
  await expect.poll(() => writes).toEqual([`DELETE /api/admin/members/${EMAIL}/purge`]);
});
