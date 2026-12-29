import { expect, test, type Page } from "@playwright/test";

import { axeFaults } from "./axe";
import { ANSWER, install, multiStep, release, startTurn } from "./chat-step-narration-fixture";

/**
 * QA-1 (task 679): sign-in, sign-up, the shell and the chat pass axe, in light and in dark, and a
 * keyboard alone reaches their acts. axe finds the names, the roles and the contrast. It cannot
 * find a row that only a mouse opens, so the keyboard tests do.
 *
 * The page for the email code draws only on a server with a mail key, so this suite cannot open it.
 * The shell flags of production are on (`localStorage`, a dev build only).
 */

const SHELL = ["cc-shell-bar", "cc-shell-nav", "cc-shell-dock", "cc-shell-chat", "cc-shell-chat-first"];
const PROVIDERS = [
  { id: "google", label: "Continue with Google" },
  { id: "resend", label: "Email me a code", kind: "email" },
];

/** Call it after a fixture that clears the storage: the init scripts run in order. */
const setup = (page: Page, theme: string, shell = false) =>
  page.addInitScript(({ theme: t, keys }) => {
    localStorage.setItem("theme", t);
    for (const k of keys) localStorage.setItem(k, "1");
  }, { theme, keys: shell ? SHELL : [] });

/**
 * The dev server has no sign-in provider, so the page draws no button. A client navigation reads
 * the page as data, and this puts two providers in it.
 */
async function openSignIn(page: Page, query: string) {
  await page.route(/\/signin\?.*_rsc/, async (r) => {
    const res = await r.fetch();
    await r.fulfill({ response: res, body: (await res.text()).replace('"providers":[]', `"providers":${JSON.stringify(PROVIDERS)}`) });
  });
  await page.goto("/signin");
  await expect(page.getByText("No sign-in provider")).toBeVisible({ timeout: 90_000 });
  await page.waitForFunction(() => Boolean((window as { next?: { router?: unknown } }).next?.router));
  await page.evaluate((to) => (window as unknown as { next: { router: { push: (h: string) => void } } }).next.router.push(to), `/signin${query || "?add=0"}`);
  await expect(page.getByRole("button", { name: "Continue with Google" })).toBeVisible({ timeout: 90_000 });
}

for (const theme of ["light", "dark"]) {
  test(`sign-in and sign-up pass axe (${theme})`, async ({ page }) => {
    test.setTimeout(300_000);
    await setup(page, theme);
    await openSignIn(page, "?error=AccessDenied");
    await expect(page.getByRole("alert").filter({ hasText: "authorized" })).toBeVisible();
    expect(await axeFaults(page)).toEqual([]);

    await page.goto("/signup");
    const address = page.getByRole("textbox", { name: "Workspace address", exact: true });
    await expect(address).toBeVisible({ timeout: 90_000 });
    expect(await axeFaults(page)).toEqual([]);
    // The name of a field is its label alone. The hint and the error follow it.
    await expect(address).toHaveAccessibleDescription(/permanent ID/);
    await address.fill("-");
    await expect(address).toHaveAccessibleDescription(/Lowercase letters/);
    await expect(address).toHaveAttribute("aria-invalid", "true");
    expect(await axeFaults(page)).toEqual([]);
    // A refusal is spoken: the box of the error is an alert.
    await page.route("**/api/signup**", (r) => r.fulfill({ status: 409, json: { code: "SlugTaken" } }));
    await page.getByLabel("Organization name").fill("Acme");
    await address.fill("acme");
    await page.getByLabel("Registered state", { exact: true }).focus();
    await page.keyboard.type("Kerala");
    await page.getByLabel("How many people will use Metorite?", { exact: true }).fill("5");
    await page.getByRole("button", { name: "Create new organization" }).click();
    await expect(page.getByRole("alert").filter({ hasText: /\S/ }).first()).toBeVisible();
    expect(await axeFaults(page), "a refused sign-up").toEqual([]);
  });

  test(`the shell and the chat pass axe (${theme})`, async ({ page }) => {
    test.setTimeout(300_000);
    await install(page, multiStep(true));
    await setup(page, theme, true);
    await page.goto("/chat");
    await expect(page.getByText("Try asking")).toBeVisible({ timeout: 90_000 });
    expect(await axeFaults(page), "an empty chat").toEqual([]);
    await startTurn(page, "What price did Lutz quote?");
    await expect(page.locator("[data-step-lines] li")).toHaveCount(2, { timeout: 30_000 });
    expect(await axeFaults(page), "a turn that works").toEqual([]);
    await release(page);
    await expect(page.getByText(ANSWER).first()).toBeVisible({ timeout: 30_000 });
    expect(await axeFaults(page), "a finished turn").toEqual([]);
    await page.goto("/");
    await expect(page.getByRole("navigation").first()).toBeVisible();
    // The ask field is a `textarea` with the role combobox, because it takes more than one line and
    // it drives a list. axe counts that pair as a minor fault. A single-line `input` is no choice.
    const role = ["aria-allowed-role"];
    expect(await axeFaults(page, role), "home").toEqual([]);
    await page.keyboard.press("Control+k");
    await expect(page.getByRole("listbox")).toBeVisible();
    expect(await axeFaults(page, role), "the command bar").toEqual([]);
  });
}

for (const theme of ["light", "dark"]) {
  test(`the chat page with its own list passes axe (${theme})`, async ({ page }) => {
    test.setTimeout(300_000);
    await install(page, multiStep(true));
    await setup(page, theme);
    await startTurn(page, "What price did Lutz quote?");
    await release(page);
    await expect(page.getByText(ANSWER).first()).toBeVisible({ timeout: 30_000 });
    await expect(page.locator("[data-open-conversation]").first()).toBeVisible();
    expect(await axeFaults(page), "the list and a finished turn").toEqual([]);
  });
}

test("a phone has one main area with the assistant open", async ({ page }) => {
  test.setTimeout(300_000);
  await install(page, multiStep(true));
  await setup(page, "light", true);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await page.getByRole("button", { name: /^Ask Metorite/ }).last().click({ timeout: 90_000 });
  // The dev server builds the panel at its first use.
  await expect(page.locator("[data-assistant=full]")).toBeVisible({ timeout: 90_000 });
  await expect(page.getByRole("main")).toHaveCount(1);
});

test("Tab reaches each field and act of sign-in and sign-up, in the order of the page", async ({ page }) => {
  test.setTimeout(300_000);
  await openSignIn(page, "");
  await page.getByRole("button", { name: "Continue with Google" }).focus();
  await page.keyboard.press("Tab");
  await expect(page.getByLabel("Work email")).toBeFocused();
  await page.keyboard.type("ada@corp.example");
  await page.keyboard.press("Tab");
  await expect(page.getByRole("button", { name: "Email me a code" })).toBeFocused();

  await page.goto("/signup");
  await page.getByLabel("Organization name").focus();
  await page.keyboard.type("Acme");
  for (const name of ["Workspace address", "Registered state", "How many people will use Metorite?", "GSTIN (optional)"]) {
    await page.keyboard.press("Tab");
    await expect(page.getByLabel(name, { exact: true })).toBeFocused();
    if (name === "Registered state") await page.keyboard.type("Kerala");
  }
  await page.keyboard.press("Tab");
  await expect(page.getByRole("button", { name: "Create new organization" })).toBeFocused();
});

test("a keyboard opens a saved conversation", async ({ page }) => {
  test.setTimeout(300_000);
  await install(page, multiStep(true));
  await startTurn(page, "What price did Lutz quote?");
  await release(page);
  await expect(page.getByText(ANSWER).first()).toBeVisible({ timeout: 30_000 });
  // A second chat, so the first one is not the open one.
  await page.getByRole("button", { name: /New conversation/ }).first().click();
  await page.getByRole("button", { name: /General-purpose AI company brain/i }).click();
  const reply = page.getByRole("paragraph").filter({ hasText: ANSWER });
  await expect(reply).toHaveCount(0);
  const old = page.locator("[data-open-conversation]").filter({ hasText: "What price did Lutz quote?" });
  await expect(old).not.toHaveAttribute("aria-current");
  // Tab goes from the name of the agent to the rows under it.
  await page.getByRole("button", { name: /^▼ orchestrator/ }).focus();
  for (let i = 0; i < 8 && !(await old.evaluate((el) => el === document.activeElement)); i++) await page.keyboard.press("Tab");
  await expect(old).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(old).toHaveAttribute("aria-current", "true");
  await expect(reply).toBeVisible();
});
