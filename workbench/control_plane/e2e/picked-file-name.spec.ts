import { expect, test, type Page, type Route } from "@playwright/test";

/**
 * Task 7268: the name of a file that a member picked in the Inbox, before the
 * task is saved. A blob address has our origin, so a picked HTML or SVG file
 * that opens from one runs its script with the session of the member.
 *
 * Mutation: give each file a blob address in `pickedFileUrl`
 * (`src/lib/fileHeaders.ts`), and the first test turns red.
 */
const MEMBER = {
  authenticated: true, email: "asha@example.com", name: "Asha Rao", is_active: true, is_admin: false,
  features: ["tasks", "projects"], permissions: [], capabilities: [], roles: ["member"],
  organization: { id: "org1", slug: "acme", display_name: "Acme" },
};
const SCRIPT = "<script>document.title = 'RAN ' + origin</script>";

async function inbox(page: Page) {
  await page.route("**/api/**", async (route: Route) => {
    const path = new URL(route.request().url()).pathname;
    const json = (body: unknown, status = 200) =>
      route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
    if (path === "/api/auth/me") return json(MEMBER);
    if (path === "/api/auth/session") return json({ user: { email: MEMBER.email, name: MEMBER.name }, expires: "2099-01-01T00:00:00.000Z" });
    if (path === "/api/auth/me/shell") return json({ preset: "engineer", answered: "answered", pins: ["/tasks"], known: ["/tasks"], cardOrder: null, newOrder: null });
    if (path === "/api/projects/my/guess") return json({ detail: "Not Found" }, 404);
    if (path === "/api/health") return json({ gateway: "up" });
    if (path === "/api/accounts") return json({ enabled: false });
    if (path.startsWith("/api/projects/notifications")) return json({ rows: [], total: 0, unread: { total: 0, mentions: 0 } });
    if (/^\/api\/(notes|chat|agent|apps|agents|email\/accounts)\b/.test(path)) return json([]);
    return json({ rows: [], items: [], total: 0 });
  });
  await page.goto("/tasks");
}

const pick = (page: Page, name: string, mimeType: string, body: string) =>
  page.locator('input[type="file"]').first().setInputFiles({ name, mimeType, buffer: Buffer.from(body) });

test("a picked page or SVG is a plain name, so no script runs on our origin", async ({ page, context }) => {
  await inbox(page);
  for (const [name, type, body] of [
    ["plan.html", "text/html", SCRIPT],
    ["logo.svg", "image/svg+xml", '<svg xmlns="http://www.w3.org/2000/svg"><script>1</script></svg>'],
  ]) {
    await pick(page, name, type, body);
    await expect(page.getByText(name, { exact: true })).toBeVisible();
    await page.getByText(name, { exact: true }).click();
    await expect(page.getByRole("link", { name })).toHaveCount(0);
    await expect(page.getByRole("button", { name: `Remove ${name}` })).toBeVisible();
  }
  expect(context.pages()).toHaveLength(1);
});

test("a picked picture still opens in a new tab", async ({ page }) => {
  await inbox(page);
  await pick(page, "photo.png", "image/png", "x");
  const link = page.getByRole("link", { name: "photo.png" });
  await expect(link).toHaveAttribute("href", /^blob:/);
  const [tab] = await Promise.all([page.waitForEvent("popup"), link.click()]);
  expect(tab.url()).toMatch(/^blob:/);
});
