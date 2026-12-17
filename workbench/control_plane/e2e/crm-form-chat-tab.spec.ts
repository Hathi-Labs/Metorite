import { expect, test, type Page } from "@playwright/test";

import { seedForms } from "../src/app/crm/lib/forms/__fixtures__/formsStub";
import { stubApi } from "./visual/harness";

/**
 * One card with the Forms tab open (CRM-M10 WF-6b, task 5906). The chat makes a card for the form that the
 * Forms tab shows now. The card draws nothing while the tab shows that form. When the member goes back to the
 * list, the card draws its picture. A card that mounted while hidden must still read and draw (review of 7ed3700a0d).
 * No gateway runs here: the CRM answers come from a stub.
 */

const ID = "3f2b8c1e-5d4a-4b7e-9c11-0a1b2c3d4e5f";
const ADMIN = {
  authenticated: true, email: "admin@example.com", name: "Asha Rao", is_admin: true, features: ["crm", "chat"],
  permissions: [], capabilities: ["admin:access:manage"], roles: ["owner"],
  organization: { id: "org1", slug: "acme", display_name: "Acme Works" },
};
const PAGE = "<!doctype html><html><head><title>Stub form</title></head><body><main><h1>Stub form</h1></main></body></html>";

async function setup(page: Page) {
  const form = { ...seedForms()[0], id: ID, status: "draft" };
  await page.addInitScript((id) => {
    const enc = new TextEncoder();
    const frame = (e: unknown) => enc.encode(`data: ${JSON.stringify(e)}\n\n`);
    const orig = window.fetch.bind(window);
    window.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      if (url.includes("/api/agent/chat")) {
        const stream = new ReadableStream<Uint8Array>({
          start(c) {
            c.enqueue(frame({ type: "message_start", messageId: "m-1" }));
            c.enqueue(frame({ type: "delta", content: "I made the draft form.", messageId: "m-1" }));
            c.enqueue(frame({ type: "custom", name: "generative_ui", value: { type: "template", props: { name: "formPreview", data: { form_id: id } } } }));
            c.enqueue(frame({ type: "done" }));
            c.close();
          },
        });
        return new Response(stream, { status: 200, headers: { "content-type": "text/event-stream" } });
      }
      return orig(input, init);
    };
  }, ID);
  await page.addInitScript(() => {
    for (const k of ["cc-shell-bar", "cc-shell-nav", "cc-shell-chat", "cc-shell-chat-first", "cc-my-day"]) localStorage.setItem(k, "1");
  });
  await stubApi(page, { "auth/me": ADMIN, health: { gateway: "up" } }, { arrayPaths: /^(notes|chat|agent|apps|agents)\b/ });
  await page.route("**/api/crm/**", (r) => {
    const p = new URL(r.request().url()).pathname.replace(/^\/api\/crm\//, "");
    if (p === `forms/${ID}/preview`) return r.fulfill({ status: 200, contentType: "text/html", body: PAGE });
    let json: unknown = { rows: [], total: 0 };
    if (p === "mode") json = { mode: "native", forms: true, entities: { leads: { records: true, turned_off: false } } };
    else if (p === "connection") json = null;
    else if (p === "settings") json = { mode: "native", access: "all", access_groups: [] };
    else if (p === "forms") json = { items: [form], next_cursor: null };
    else if (p === `forms/${ID}`) json = form;
    else if (p.startsWith("forms/")) json = {};
    else if (p === "modules" || /^(views|statuses\/|lost-reasons|pipelines)/.test(p)) json = [];
    else if (p.startsWith("fields/")) json = [];
    return r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(json) });
  });
}

test("a card that mounts while the Forms tab shows its form draws when the tab closes", async ({ page }) => {
  test.setTimeout(120_000);
  await setup(page);
  await page.goto(`/crm?tab=forms&form=${ID}`);
  const ask = page.getByPlaceholder("Ask or search…");
  await expect(ask).toBeVisible({ timeout: 60_000 });
  await ask.fill("Make a form");
  await ask.press("Enter");
  await expect(page.getByText("I made the draft form.")).toBeVisible({ timeout: 20_000 });
  // The tab shows the form, so the chat draws no second card.
  await expect(page.locator("[data-form-preview-card]")).toHaveCount(0);
  // The member leaves the Forms tab.
  await page.getByRole("navigation", { name: "CRM views" }).getByRole("button", { name: "Leads", exact: true }).click();
  await expect(page).not.toHaveURL(/form=/);
  await expect(page.locator("[data-form-preview-card] iframe")).toHaveCount(1, { timeout: 15_000 });
});
