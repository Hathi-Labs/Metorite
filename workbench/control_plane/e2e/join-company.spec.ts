import { expect, test, type Page, type Route } from "@playwright/test";

import { axeFaults } from "./axe";

/**
 * SGN-4d-2 (task 6947): the join screen in a browser. The gateway is a stub, so
 * this proves the screen only. `tests/unit/test_domain_join_r8.py` proves the list
 * and the join, and `signinJoin.test.ts` proves what the workbench sends.
 */

const ACME = { id: "11111111-1111-4111-8111-111111111111", name: "Acme Labs", owner: "priya@acmelabs.com", members: 12 };
const BETA = { id: "22222222-2222-4222-8222-222222222222", name: "Beta Works", owner: "dana@acmelabs.com", members: 1 };
const LIST = { answer: "choose", companies: [ACME, BETA] };

const NOBODY = {
  email: "arjun@acmelabs.com", authenticated: true, is_active: false, is_admin: false, no_membership: true,
  membership_state: "none", organization: {}, roles: [], features: [], features_denied: [], agents: [],
  permissions: [], capabilities: [], denied: [],
};
const MEMBER = {
  ...NOBODY, is_active: true, no_membership: false, membership_state: null,
  organization: { slug: "acme", display_name: "Acme Labs" }, roles: ["member"], features: ["chat"],
};

interface Stub {
  list?: (route: Route) => Promise<void>;
  join?: (route: Route) => Promise<void>;
  me?: () => unknown;
  signup?: boolean;
}

/** Open the home page as a person with no company. It counts the two calls. */
async function open(page: Page, stub: Stub, theme = "light") {
  const calls = { list: 0, joins: [] as unknown[] };
  await page.addInitScript((t) => localStorage.setItem("theme", t), theme);
  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/auth/me") return route.fulfill({ json: stub.me?.() ?? NOBODY });
    if (path === "/api/signup/status") return route.fulfill({ json: { open: stub.signup ?? true } });
    if (path === "/api/accounts") return route.fulfill({ json: { enabled: false } });
    if (path === "/api/join/companies") {
      calls.list += 1;
      return stub.list ? stub.list(route) : route.fulfill({ json: LIST });
    }
    if (path === "/api/join") {
      calls.joins.push(route.request().postDataJSON());
      return stub.join ? stub.join(route) : route.fulfill({ json: { join: "seat-waiting" } });
    }
    return route.fulfill({ json: [] });
  });
  await page.goto("/");
  return calls;
}

const h1 = (page: Page) => page.getByRole("heading", { level: 1 });
const NO_COMPANY = /I was invited/;

test("a person joins with one press, and the company opens with no new sign-in", async ({ page }) => {
  let joined = false;
  const calls = await open(page, {
    me: () => (joined ? MEMBER : NOBODY),
    join: async (route) => {
      joined = true;
      await route.fulfill({ json: { join: "open" } });
    },
  });
  await expect(h1(page)).toHaveText("You have an @acmelabs.com address", { timeout: 60_000 });
  await expect(page.getByText("Owner: priya@acmelabs.com")).toBeVisible();
  await expect(page.getByText("12 members")).toBeVisible();
  await expect(page.getByRole("link", { name: "Create a new company" })).toHaveAttribute("href", "/signup");

  await page.getByRole("button", { name: "Join Acme Labs" }).click();
  await expect(page.getByRole("button", { name: /^Join / })).toHaveCount(0);
  await expect(page.getByText("You are a member now")).toHaveCount(0);
  await expect(page).not.toHaveURL(/signin/);
  // The app is around the page now.
  await expect(page.getByRole("navigation").first()).toBeVisible({ timeout: 60_000 });
  expect(calls).toEqual({ list: 1, joins: [{ company: ACME.id }] });
});

test("a double press sends one request, and each other act is off", async ({ page }) => {
  let free = () => {};
  const held = new Promise<void>((r) => { free = r; });
  const calls = await open(page, {
    join: async (route) => {
      await held;
      await route.fulfill({ json: { join: "seat-waiting" } });
    },
  });
  const join = page.getByRole("button", { name: "Join Acme Labs" });
  await expect(join).toBeVisible({ timeout: 60_000 });
  await join.evaluate((b: HTMLButtonElement) => { b.click(); b.click(); });
  await expect(page.getByRole("button", { name: "Join Beta Works" })).toBeDisabled();
  free();
  await expect(h1(page)).toHaveText("There is no free seat for you yet");
  // The heading takes the focus, because the act that had it is gone.
  await expect(h1(page)).toBeFocused();
  expect(calls.joins).toEqual([{ company: ACME.id }]);
  await page.getByRole("button", { name: "Check again" }).click();
  await expect.poll(() => calls.joins.length).toBe(2);
  expect(calls.list).toBe(1);
});

test("an answer that is lost comes back with a second press", async ({ page }) => {
  let joined = false;
  await open(page, {
    me: () => (joined ? MEMBER : NOBODY),
    join: async (route) => {
      if (joined) return route.fulfill({ json: { join: "open" } });
      joined = true;
      await route.abort();
    },
  });
  await page.getByRole("button", { name: "Join Acme Labs" }).click({ timeout: 60_000 });
  await expect(h1(page)).toHaveText("We did not get an answer");
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByRole("navigation").first()).toBeVisible({ timeout: 60_000 });
});

test("a fault never reads as no company, and the second one lets the person go on", async ({ page }) => {
  const calls = await open(page, { list: (route) => route.fulfill({ status: 503, json: { answer: "could-not-check" } }) });
  await expect(h1(page)).toHaveText("We could not check for your company", { timeout: 60_000 });
  await expect(page.locator('a[href="/signup"]')).toHaveCount(0);
  await expect(page.getByText(NO_COMPANY)).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Continue without this check" })).toHaveCount(0);
  await page.getByRole("button", { name: "Try again" }).click();
  await page.getByRole("button", { name: "Continue without this check" }).click();
  await expect(page.getByText(NO_COMPANY)).toBeVisible();
  await expect(page.getByText("We could not check for your company. It may be here already.")).toBeVisible();
  await expect(h1(page)).toBeFocused();
  expect(calls.list).toBe(2);
});

test("Check again on the no-company screen reads the list too, and nothing else does", async ({ page }) => {
  let here = false;
  const calls = await open(page, { list: (route) => route.fulfill({ json: here ? LIST : { answer: "none" } }) });
  const again = page.getByRole("button", { name: /Check again/ });
  await expect(again).toBeVisible({ timeout: 60_000 });
  await again.click();
  await expect.poll(() => calls.list).toBe(2);
  await expect(page.getByText(/Still no access/)).toBeVisible();
  here = true;
  await again.click();
  await expect(h1(page)).toHaveText("You have an @acmelabs.com address");
  await expect(h1(page)).toBeFocused();
  expect(calls.list).toBe(3);
});

// The app reads the access each two minutes. After these words the person holds an
// invited row, and "Sign in again to open it" would send them around in a circle.
const row = (membership_state: string) => ({ ...NOBODY, membership_state, membership_company: "Acme Labs" });
/** Let the clock of the page pass the next access read, and wait for its answer. */
async function nextRead(page: Page) {
  const read = page.waitForResponse((r) => new URL(r.url()).pathname === "/api/auth/me");
  await page.clock.fastForward(121_000);
  await read;
}

for (const [word, title] of [
  ["seat-waiting", "There is no free seat for you yet"],
  ["try-again", "We could not finish this now"],
  ["ask-admin", "Only an admin can let you in"],
]) {
  test(`the answer ${word} stays when the access read says invited`, async ({ page }) => {
    let me: unknown = NOBODY;
    await page.clock.install();
    await open(page, {
      me: () => me,
      join: async (route) => {
        me = row("invited");
        await route.fulfill({ json: { join: word } });
      },
    });
    await page.getByRole("button", { name: "Join Acme Labs" }).click({ timeout: 60_000 });
    await expect(h1(page)).toHaveText(title);
    await nextRead(page);
    await nextRead(page);
    await expect(h1(page)).toHaveText(title);
    await expect(page.getByText(/You are invited/)).toHaveCount(0);
    // A reload forgets the press. The spec names this limit in §7.
    await page.reload();
    await expect(page.getByText(/You are invited to Acme Labs/)).toBeVisible({ timeout: 60_000 });
  });
}

for (const [state, after, seen] of [
  ["active", MEMBER, null],
  ["suspended", row("suspended"), /paused|suspended/i],
  ["removed", row("removed"), /removed|no longer/i],
] as const) {
  test(`the join screen leaves when the person becomes ${state}`, async ({ page }) => {
    let me: unknown = NOBODY;
    await page.clock.install();
    await open(page, { me: () => me });
    await page.getByRole("button", { name: "Join Acme Labs" }).click({ timeout: 60_000 });
    await expect(h1(page)).toHaveText("There is no free seat for you yet");
    me = after;
    await nextRead(page);
    await expect(page.locator("[data-join]")).toHaveCount(0);
    await expect(seen ? page.getByText(seen).first() : page.getByRole("navigation").first()).toBeVisible({ timeout: 60_000 });
  });
}

test("a person who is invited and pressed nothing reads the invited screen", async ({ page }) => {
  let me: unknown = NOBODY;
  await page.clock.install();
  await open(page, { me: () => me });
  await expect(page.getByRole("button", { name: "Join Acme Labs" })).toBeVisible({ timeout: 60_000 });
  me = row("invited");
  await nextRead(page);
  await expect(page.getByText(/You are invited to Acme Labs/)).toBeVisible();
  await expect(page.locator("[data-join]")).toHaveCount(0);
});

for (const answer of ["none", "off", "sign-in-again"]) {
  test(`the answer ${answer} never flashes, and gives the no-company screen`, async ({ page }) => {
    let free = () => {};
    const held = new Promise<void>((r) => { free = r; });
    await open(page, {
      list: async (route) => {
        await held;
        await route.fulfill({ json: { answer } });
      },
    });
    await expect(page.getByText("We look for your company…")).toBeVisible({ timeout: 60_000 });
    await expect(page.getByText(NO_COMPANY)).toHaveCount(0);
    free();
    await expect(page.getByText(NO_COMPANY)).toBeVisible();
    await expect(page.getByRole("button", { name: "Sign in again", exact: true })).toHaveCount(answer === "sign-in-again" ? 1 : 0);
  });
}

test("with the landing off, nothing asks for the list", async ({ page }) => {
  const calls = await open(page, { me: () => ({ ...NOBODY, membership_state: null }) });
  await expect(page.getByText(NO_COMPANY)).toBeVisible({ timeout: 60_000 });
  expect(calls.list).toBe(0);
});

test("the sign-up form offers the join, and a fault there stops nothing", async ({ page }) => {
  let fault = false;
  await open(page, { list: (route) => (fault ? route.abort() : route.fulfill({ json: LIST })) });
  await page.goto("/signup");
  await expect(page.getByText("2 companies here let people with your address join.")).toBeVisible({ timeout: 90_000 });
  await expect(page.getByRole("link", { name: "Join instead" })).toHaveAttribute("href", "/");
  fault = true;
  await page.reload();
  await expect(page.locator("form")).toBeVisible({ timeout: 60_000 });
  await expect(page.getByRole("link", { name: "Join instead" })).toHaveCount(0);
});

for (const theme of ["light", "dark"]) {
  test(`each state passes axe, by keyboard too (${theme})`, async ({ page }) => {
    test.setTimeout(180_000);
    let fault = false;
    await open(page, { list: (route) => (fault ? route.abort() : route.fulfill({ json: LIST })), join: (route) => route.fulfill({ json: { join: "not-open" } }) }, theme);
    const join = page.getByRole("button", { name: "Join Acme Labs" });
    await expect(join).toBeVisible({ timeout: 60_000 });
    expect(await axeFaults(page), "the list").toEqual([]);
    await join.focus();
    await page.keyboard.press("Enter");
    await expect(h1(page)).toHaveText("You cannot join Acme Labs by your address now");
    expect(await axeFaults(page), "a word").toEqual([]);
    // Tab goes from the heading to the act.
    await page.keyboard.press("Tab");
    await expect(page.getByRole("button", { name: "See the new list" })).toBeFocused();
    fault = true;
    await page.keyboard.press("Enter");
    await expect(h1(page)).toHaveText("We could not check for your company");
    expect(await axeFaults(page), "the fault").toEqual([]);
  });
}
