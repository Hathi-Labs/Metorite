import { expect, test, type Page } from "@playwright/test";

/**
 * A tier write on Settings, Organisation, Seat assignments (PLN-5a,
 * `seat_plans.md` §5): the result shows in every state, the rows stay drawn,
 * and the focus stays in the row.
 *
 * `vitest` runs with no DOM here, so the focus rules live in this file.
 * Everything under `/api/**` is a stub.
 */

const at = (n: string) => `${n}@northwind.example`;
const person = (name: string, n: string) => ({ email: at(n), display_name: name, status: "active", roles: ["member"] });
const seat = (n: string, slug: string) => ({ email: at(n), role: "member", status: "active", seats: [slug] });
const WAITS = { member_email: at("ben"), to_tier: "core", to_name: "Standard", effective_at: "2031-01-31T12:00:00Z", blocked: false };

const overview = (changes: unknown[] = []) => ({
  plans: [
    { plan_slug: "core", purchased: 5, assigned: 1, available: 4, oversubscribed: false },
    { plan_slug: "pro", purchased: 3, assigned: 1, available: 2, oversubscribed: false },
  ],
  members: [seat("asha", "core"), seat("ben", "pro")],
  tiers: [
    { plan_slug: "core", display_name: "Standard", rank: 1 },
    { plan_slug: "pro", display_name: "Pro", rank: 2 },
  ],
  tier_changes: changes,
});

type Answer = { status: number; body: unknown } | "drop";
const ok = (body: unknown): Answer => ({ status: 200, body });

/** Open the tab. `read` and `write` answer each call, so a test can change them. */
async function open(
  page: Page,
  api: { read: () => Answer; write: (path: string, body: unknown) => Answer | Promise<Answer>; capabilities?: string[] },
) {
  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    const send = (a: Answer) =>
      a === "drop" ? route.abort() : route.fulfill({ status: a.status, json: a.body as object });
    if (path === "/api/org/seats") return send(api.read());
    if (path.startsWith("/api/billing/seats/")) return send(await api.write(path, route.request().postDataJSON()));
    if (path === "/api/auth/me") {
      return send(ok({ email: at("asha"), is_admin: true, features: [], permissions: ["*"], capabilities: api.capabilities ?? ["billing:purchase"], roles: ["admin"] }));
    }
    if (path === "/api/auth/me/zone") return send(ok({ timezone: "Asia/Kolkata" }));
    if (path === "/api/admin/members") return send(ok([person("Asha Rao", "asha"), person("Ben Okafor", "ben")]));
    return send(ok([]));
  });
  await page.goto("/settings/organization?tab=seats");
  await expect(page.getByText(at("asha"))).toBeVisible({ timeout: 30_000 });
}

const trigger = (page: Page, name: string) => page.getByRole("button", { name: `Change tier of ${name}` });

/** Pick a tier with the keyboard alone. */
async function move(page: Page, name: string) {
  await trigger(page, name).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("option").first()).toBeFocused();
  await page.keyboard.press("Enter");
}

const MOVED = ok({ changed: true, from_tier: "core", seat_tier: "pro", effective_at: null, blocked: false });

test("a write that worked shows, also when the next read drops", async ({ page }) => {
  let read: Answer = ok(overview());
  await open(page, { read: () => read, write: () => { read = "drop"; return MOVED; } });
  await move(page, "Asha Rao");

  await expect(page.getByRole("status").filter({ hasText: "Asha Rao is now on Pro." })).toBeVisible();
  await expect(page.getByText("Could not refresh")).toBeVisible();
  await expect(trigger(page, "Ben Okafor")).toBeVisible();
  await expect(page.getByText(/nothing (has|was) changed/i)).toHaveCount(0);

  read = ok(overview());
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByText("Could not refresh")).toHaveCount(0);
});

test("a write and a read that both answer 503 show the problem and keep the rows", async ({ page }) => {
  let read: Answer = ok(overview());
  const down: Answer = { status: 503, body: { detail: "Seat management is temporarily unavailable." } };
  await open(page, { read: () => read, write: () => (read = down) });
  await move(page, "Asha Rao");

  await expect(page.getByRole("alert").filter({ hasText: "did not confirm the change for Asha Rao" })).toBeVisible();
  await expect(page.getByText("Could not refresh")).toBeVisible();
  await expect(trigger(page, "Ben Okafor")).toBeVisible();
  await expect(page.getByText("is not configured")).toHaveCount(0);
});

test("the focus stays in the row", async ({ page }) => {
  let read: Answer = ok(overview());
  let write: Answer = { status: 409, body: { detail: { reason: "seat_changed", message: "Try again." } } };
  await open(page, { read: () => read, write: () => write });

  // A refusal: the same trigger.
  await move(page, "Ben Okafor");
  await expect(page.getByRole("alert").filter({ hasText: "Try again." })).toBeVisible();
  await expect(trigger(page, "Ben Okafor")).toBeFocused();

  // The control of the row changed, so the next one in the row.
  write = ok({ changed: false, from_tier: "pro", seat_tier: "core", effective_at: WAITS.effective_at, blocked: false });
  read = ok(overview([WAITS]));
  await move(page, "Ben Okafor");
  await expect(page.getByRole("button", { name: "Cancel change for Ben Okafor" })).toBeFocused();
});

test("a pick and a cancel reach their own door, and the rows follow the next read", async ({ page }) => {
  const sent: unknown[] = [];
  let read: Answer = ok(overview());
  await open(page, {
    read: () => read,
    write: (path, body) => {
      sent.push([path, body]);
      const cancel = path.endsWith("/cancel");
      read = ok(overview(cancel ? [] : [WAITS]));
      return ok(
        cancel
          ? { cancelled: true }
          : { changed: false, from_tier: "pro", seat_tier: "core", effective_at: WAITS.effective_at, blocked: false },
      );
    },
  });
  await trigger(page, "Ben Okafor").click();
  await page.getByRole("option", { name: "Standard" }).click();
  await expect(page.getByText("Moves to Standard on 31 Jan 2031.")).toBeVisible();
  await page.getByRole("button", { name: "Cancel change for Ben Okafor" }).click();
  await expect(trigger(page, "Ben Okafor")).toBeVisible();
  expect(sent).toEqual([
    ["/api/billing/seats/tier", { member_email: at("ben"), seat_tier: "core" }],
    ["/api/billing/seats/tier/cancel", { member_email: at("ben") }],
  ]);
});

test("with no billing capability the tab shows the tiers and no control", async ({ page }) => {
  await open(page, { read: () => ok(overview([WAITS])), write: () => "drop", capabilities: [] });
  await expect(page.getByText("Moves to Standard on 31 Jan 2031.")).toBeVisible();
  await expect(page.getByRole("button", { name: /Change tier|Cancel change|Release/ })).toHaveCount(0);
});

test("one write at a time: every row waits", async ({ page }) => {
  let finish: (a: Answer) => void = () => undefined;
  await open(page, { read: () => ok(overview()), write: () => new Promise<Answer>((done) => { finish = done; }) });
  await move(page, "Asha Rao");
  await expect(trigger(page, "Ben Okafor")).toBeDisabled();
  await expect(page.getByRole("button", { name: "Release" })).toBeDisabled();
  finish(MOVED);
  await expect(trigger(page, "Ben Okafor")).toBeEnabled();
});
