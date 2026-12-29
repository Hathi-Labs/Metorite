/**
 * FLOW-3 (task 5242): an admin disconnects Zoho Books, and each surface then
 * offers one way back. The click starts the Zoho consent.
 *
 * The BFF is mocked, so no gateway runs, and the consent page is a stub.
 */
import { expect, test, type Page } from "@playwright/test";

import { stubApi } from "./visual/harness";

const ADMIN = {
  authenticated: true,
  email: "asha@acme.example",
  name: "Asha Rao",
  is_active: true,
  is_admin: true,
  features: ["integrations"],
  features_denied: [],
  permissions: ["admin:members:read", "integrations:manage"],
  capabilities: ["admin:members:read", "integrations:manage"],
  roles: ["owner"],
  agents: [],
  denied: [],
  organization: { id: "org-1", slug: "acme", display_name: "Acme Works" },
};
const READER = { ...ADMIN, permissions: ["admin:members:read"], capabilities: ["admin:members:read"] };
const SHELL = { preset: "engineer", answered: "answered", pins: [], known: [], cardOrder: null, newOrder: null };
const CONSENT = "https://accounts.zoho.example/oauth/v2/auth";
const NOTHING = { scopes: [], operations: [] };

type Keys = { status: string; attention: string; reasons: string[]; missing: { scopes: object[]; operations: object[] } };
const LIVE: Keys = { status: "connected", attention: "none", reasons: [], missing: NOTHING };
const GONE: Keys = { status: "disconnected", attention: "disconnected", reasons: ["disconnected"], missing: NOTHING };
const MORE: Keys = {
  status: "needs_reconnect",
  attention: "more_access",
  reasons: ["missing_scope"],
  missing: { scopes: [{ id: "a", title: "Items" }, { id: "b", title: "Contacts" }], operations: [] },
};

/** A gateway that holds one Zoho Books row. The list and the status say the same state. */
async function setup(page: Page, first: Keys, me: object = ADMIN, catalog = true) {
  let now = first;
  await stubApi(page, { "auth/me": me, health: { gateway: "up" } }, { arrayPaths: /^(notes|chat|agent\/|apps|agents)\b/ });
  await page.addInitScript(() => localStorage.setItem("cc-shell-nav", "1"));
  await page.route("**/api/auth/me/shell", (r) => r.fulfill({ json: { ...SHELL, integrations_catalog: catalog } }));
  await page.route("**/api/integrations/connections**", (r) => {
    if (r.request().url().endsWith("/disconnect")) {
      now = GONE;
      return r.fulfill({ json: { ok: true } });
    }
    return r.fulfill({
      json: {
        connections: [{
          id: "api:zoho_books:1", kind: "oauth", provider: "api:zoho_books", label: "Zoho Books", owning_app: "integrations",
          scope: "org", owner: null, last_sync_at: null, last_error: null, setup_href: "/integrations",
          can_disconnect: now.status !== "disconnected", detail: {}, ...now,
        }],
      },
    });
  });
  await page.route("**/api/integrations/api/zoho_books", (r) =>
    r.fulfill({ json: { connected: now.status === "connected", choices: [], card: null, ...now } }),
  );
  await page.route("**/api/integrations/api/zoho_books/start", (r) => r.fulfill({ json: { url: CONSENT } }));
  await page.route(`${CONSENT}**`, (r) => r.fulfill({ contentType: "text/html", body: "<h1>Zoho consent</h1>" }));
}

test("a disconnect leaves Connect again on the row, and the click reaches the Zoho consent", async ({ page }) => {
  await setup(page, LIVE);
  await page.goto("/integrations?view=connections");
  const list = page.getByRole("list", { name: "Connections" });
  await expect(list.getByText("Connected", { exact: true })).toBeVisible();
  await expect(list.getByRole("button", { name: "Connect again" })).toHaveCount(0);

  await list.getByRole("button", { name: /Zoho Books/ }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Disconnect" }).click();
  await page.getByRole("dialog", { name: /Disconnect Zoho Books/ }).getByRole("button", { name: "Disconnect" }).click();

  await expect(list.getByText("Disconnected", { exact: true })).toBeVisible();
  await list.getByRole("button", { name: "Connect again" }).click();
  await expect(page.getByRole("heading", { name: "Zoho consent" })).toBeVisible();
});

test("the card, its dialog, the row and the side panel offer the same act", async ({ page }) => {
  await setup(page, MORE);
  await page.goto("/integrations?view=browse");
  const line = "Zoho Books needs new access for Items and Contacts. The rest keeps working.";
  const card = page.locator("[data-card]").filter({ has: page.getByRole("heading", { name: "Zoho Books" }) });
  await expect(card.getByText(line)).toBeVisible();
  await card.getByRole("button", { name: "Give more access" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText(line)).toBeVisible();
  await expect(dialog.getByRole("button", { name: "Give more access" })).toBeVisible();

  await page.goto("/integrations?view=connections");
  const list = page.getByRole("list", { name: "Connections" });
  await expect(list.getByRole("button", { name: "Give more access" })).toBeVisible();
  await list.getByRole("button", { name: /^Zoho Books/ }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Give more access" }).click();
  await expect(page.getByRole("heading", { name: "Zoho consent" })).toBeVisible();
});

test("Manage in the dialog opens the connection, and starts no sign-in", async ({ page }) => {
  await setup(page, LIVE, ADMIN, false);
  let started = 0;
  page.on("request", (r) => { if (r.url().endsWith("/zoho_books/start")) started += 1; });
  await page.goto("/integrations?view=keys");
  await page.getByRole("button", { name: "Connect an API" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText("Connected", { exact: true })).toBeVisible();
  await dialog.getByRole("button", { name: "Manage", exact: true }).click();
  await expect(page.getByRole("list", { name: "Connections" }).getByRole("button", { name: /^Zoho Books/ })).toBeVisible();
  expect(started).toBe(0);

  // The panel of a live connection can take a new sign-in. Nothing asks for it.
  await page.getByRole("list", { name: "Connections" }).getByRole("button", { name: /^Zoho Books/ }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Sign in again" }).click();
  await expect(page.getByRole("heading", { name: "Zoho consent" })).toBeVisible();
});

test("a member who cannot manage reads the state and asks an admin", async ({ page }) => {
  await setup(page, GONE, READER);
  for (const view of ["browse", "connections"]) {
    await page.goto(`/integrations?view=${view}`);
    await expect(page.getByText("Ask an admin to connect it again.")).toBeVisible();
    await expect(page.getByRole("button", { name: "Connect again" })).toHaveCount(0);
  }
});

// FLOW-5 (task 5244): the link that the chat gives. With the catalog off, `view=apis` is no view of its own.
for (const catalog of [true, false]) {
  test(`the deep link opens the dialog once and reaches the consent (catalog ${catalog})`, async ({ page }) => {
    await setup(page, GONE, ADMIN, catalog);
    let started = 0;
    page.on("request", (r) => { if (r.url().endsWith("/zoho_books/start")) started += 1; });
    await page.goto("/integrations?view=apis&connect=zoho_books");
    const dialog = page.getByRole("dialog", { name: "Connect an API" });
    await expect(dialog.getByText("Disconnected", { exact: true })).toBeVisible();
    await expect(page).toHaveURL(/\/integrations\?view=apis$/);
    expect(started).toBe(0);
    await dialog.getByRole("button", { name: "Connect again" }).click();
    await expect(page.getByRole("heading", { name: "Zoho consent" })).toBeVisible();
  });
}

test("the deep link gives a member who cannot manage the words and no button", async ({ page }) => {
  await setup(page, GONE, READER);
  await page.goto("/integrations?view=apis&connect=zoho_books");
  await expect(page.locator("[data-connect-ask]")).toHaveText("Zoho Books: Ask an admin to connect it again.");
  await expect(page).toHaveURL(/\/integrations\?view=apis$/);
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Connect again" })).toHaveCount(0);
});

test("the deep link does nothing for an unknown API or a company with no API connections", async ({ page }) => {
  await setup(page, GONE);
  await page.goto("/integrations?view=apis&connect=acme_erp");
  await expect(page.getByRole("heading", { name: "Zoho Books" })).toBeVisible();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await page.route("**/api/integrations/api/zoho_books", (r) => r.fulfill({ status: 404, json: {} }));
  await page.goto("/integrations?view=apis&connect=zoho_books");
  await expect(page).toHaveURL(/\/integrations\?view=apis$/);
  await expect(page.getByRole("dialog")).toHaveCount(0);
});

// FLOW-4 (task 5243): the consent came back, and the gateway asks for a person.
const HANDLE = "AbCdEfGhIjKlMnOpQrStUv";
async function openPick(page: Page, choices: object[], previous: string | null, row: Keys) {
  await setup(page, row);
  await page.route("**/api/integrations/api/zoho_books?pick=**", (r) =>
    r.fulfill({ json: { connected: row.status === "connected", card: null, ...row, choices, previous_organization_id: previous } }),
  );
  await page.goto(`/integrations?api_pick=${HANDLE}`);
  return page.getByRole("dialog", { name: "Pick a Zoho Books organization" });
}

test("the pick sheet marks the organization in use, or says that the account does not have it", async ({ page }) => {
  const choices = [{ id: "60001", name: "Acme India" }, { id: "60002", name: "Acme Global" }];
  const live = await openPick(page, choices, "60002", LIVE);
  const rows = live.getByRole("list", { name: "Zoho Books organizations" }).getByRole("listitem");
  await expect(rows.filter({ hasText: "Acme Global" }).getByText("In use now")).toBeVisible();
  await expect(rows.filter({ hasText: "Acme India" }).getByText("In use now")).toHaveCount(0);

  const other = await openPick(page, choices.slice(0, 1), "70009", GONE);
  await expect(other.getByText("Your Zoho account has 1 Zoho Books organization.", { exact: false })).toBeVisible();
  await expect(other.getByText("used the organization with ID 70009", { exact: false })).toBeVisible();
  await expect(other.getByRole("button", { name: "Use this one" })).toHaveCount(1);
});
