/**
 * The page flows of the Support desk when the connection drops (task 6888, found in task 6735).
 *
 * The page runs the REAL screen of the reference app `helpdesk` in Chromium, against a store in the page. The store can
 * lose an answer, land a write later, refuse a write and fail a read. The functions of `data.ts` have their own tests.
 * This spec holds what only the page does: the reply box, the open ticket and the notice.
 *
 * It needs no dev server. It proves nothing about the frame, the real store or the approval card.
 *
 * Mutations, each turns a test red: keep only the newest lost try; drop `settleLate` from `reopen`; close the ticket after
 * each failed read; let `reopen` go on when the list does not load; drop `ownSince` from `reopen` or from `checkFresh`; drop the
 * fresh read of a refusal, or empty the box after each refusal.
 */
import path from "node:path";

import { build } from "esbuild";
import { expect, test, type Page } from "@playwright/test";

const ROOT = path.resolve(__dirname, "..");
const SCREEN = path.resolve(ROOT, "../../packages/acb_common/acb_common/studio_templates/helpdesk/screens/tickets/index.tsx");

const HARNESS = `
import { createElement as h } from "react";
import { createRoot } from "react-dom/client";
import Screen from ${JSON.stringify(SCREEN)};

window.cc = { me: { email: "asha@example.in", name: "Asha Rao" } };
const ticket = { id: "t1", number: "TKT-2026-0001", subject: "Wrong GST number", customer: "Kaveri Agro Foods", channel: "mail",
  priority: "normal", status: "open", owner: "dev@example.in", owner_name: "Dev Malhotra", opened_by: "Dev Malhotra",
  opened_by_email: "dev@example.in", opened_at: "2026-12-20T08:00:00Z", reply_count: 0, files: [] };
const s = window.store = {
  replies: [], held: [], writes: 0, sent: [],
  /** What the next writes do, in order: ok, lost (it can land later), land (a lost one lands first), refuse (it lands, and the write is refused), other (another member changes the ticket, and the write is refused). */
  next: [], failReads: 0, failAfterWrite: "",
  apply(data) {
    const { replies = [], ...rest } = data;
    if (replies.some((r) => s.replies.some((x) => x.slot === r.data.slot))) return false;
    Object.assign(ticket, rest);
    for (const r of replies) s.replies.push({ id: "r" + (s.replies.length + 1), ticket: { id: "t1" }, ...r.data });
    return true;
  },
};
const failing = new Set();
const door = {
  scope: "test",
  read: async ({ action, args }) => {
    if (failing.has(action)) throw new Error("The connection dropped.");
    const rows = action === "object:ticket.list" ? [ticket] : s.replies;
    return structuredClone(rows.slice(args.offset ?? 0, (args.offset ?? 0) + (args.limit ?? 100)));
  },
  run: async (action, args) => {
    const how = s.next.shift() ?? "ok";
    s.writes += 1;
    if (how === "lost") { s.held.push(args.data); return { ok: false, unsure: true, message: "The connection dropped." }; }
    if (how === "land" || how === "refuse") for (const data of s.held.splice(0)) s.apply(data);
    if (how === "other") ticket.priority = "urgent";
    if (how === "refuse" || how === "other") return { ok: false, message: "This record changed after the card was made, so ask for the change again." };
    if (!s.apply(args.data)) return { ok: false, message: "Another entry was added to this ticket at the same time." };
    if (s.failAfterWrite) failing.add(s.failAfterWrite);
    return { ok: true, data: { id: "t1" } };
  },
};
s.connect = () => { failing.clear(); s.failAfterWrite = ""; };
let root = null;
s.mount = () => { root?.unmount(); root = createRoot(document.getElementById("root")); root.render(h(Screen, { door })); };
s.mount();
`;

interface Store { replies: { body: string }[]; next: string[]; held: unknown[]; failAfterWrite: string; writes: number; apply(data: unknown): boolean; mount(): void; connect(): void }

let js = "";
test.beforeAll(async () => {
  const out = await build({
    stdin: { contents: HARNESS, resolveDir: path.join(ROOT, "src"), loader: "tsx", sourcefile: "harness.tsx" },
    bundle: true, write: false, format: "iife", platform: "browser", jsx: "automatic", logLevel: "silent",
    alias: { "@cc/ui/blocks": path.join(ROOT, "src/lib/artifactUiBlocks.ts"), "@": path.join(ROOT, "src") },
    nodePaths: [path.join(ROOT, "node_modules")],
    define: { "process.env.NODE_ENV": '"production"', "process.env": "{}" },
  });
  js = out.outputFiles[0].text;
});

const store = <T,>(page: Page, read: (s: Store) => T) =>
  page.evaluate(`(${read.toString()})(window.store)`) as Promise<T>;
const box = (page: Page) => page.locator("#reply-body");
const ticketPage = (page: Page) => page.getByRole("region", { name: "Work the ticket" });
const bodies = (page: Page) => store(page, (s) => s.replies.map((r) => r.body));

async function openTicket(page: Page): Promise<void> {
  await page.getByRole("button", { name: /Wrong GST number/ }).first().click();
  await expect(box(page)).toBeVisible();
}
/** Open the page with the ticket on it. `next` is what the next writes do. */
async function start(page: Page, next: string[]): Promise<string[]> {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.setContent('<!doctype html><html><body><div id="root"></div></body></html>');
  await page.addScriptTag({ content: js });
  await page.evaluate((list) => { (window as unknown as { store: Store }).store.next = list; }, next);
  await openTicket(page);
  return errors;
}
async function add(page: Page, text?: string): Promise<void> {
  if (text !== undefined) await box(page).fill(text);
  await page.locator("fieldset", { has: box(page) }).getByRole("button").last().click();
}
const takeOwner = (page: Page) => page.getByRole("button", { name: "Assign to me" }).click();

for (const lost of [1, 2]) {
  test(`a reply with ${lost} lost ${lost === 1 ? "try" : "tries"} that lands during another change is stored once, and the box is empty`, async ({ page }) => {
    const errors = await start(page, [...Array<string>(lost).fill("lost"), "land"]);
    await add(page, "Sent the invoice.");
    await expect(page.getByText("The change may not be saved")).toBeVisible();
    for (let i = 1; i < lost; i += 1) {
      // The time of a try is a whole second, and the two tries must differ in it.
      await page.waitForTimeout(1100);
      await add(page);
      await expect.poll(() => store(page, (s) => s.writes)).toBe(i + 1);
      await expect(page.getByText("The change may not be saved")).toBeVisible();
    }
    await expect(box(page)).toHaveValue("Sent the invoice.");
    await takeOwner(page);
    await expect(page.getByText(/reply or note on ticket TKT-2026-0001 is stored too/)).toBeVisible();
    await expect(box(page)).toHaveValue("");
    expect(await bodies(page)).toEqual(["Sent the invoice."]);
    expect(errors).toEqual([]);
  });
}

test("a lost reply that lands under the card of another change empties the box at once", async ({ page }) => {
  await start(page, ["lost", "refuse"]);
  await add(page, "Sent the invoice.");
  await expect(page.getByText("The change may not be saved")).toBeVisible();
  await takeOwner(page);
  await expect(page.getByText("The change is not saved")).toBeVisible();
  await expect(page.getByText(/reply or note on ticket TKT-2026-0001 is stored too.*Make the change again/)).toBeVisible();
  await expect(box(page)).toHaveValue("");
  expect(await bodies(page)).toEqual(["Sent the invoice."]);
});

test("a lost reply that did not land stays in the box when another member changed the ticket under the card", async ({ page }) => {
  await start(page, ["lost", "other"]);
  await add(page, "Sent the invoice.");
  await expect(page.getByText("The change may not be saved")).toBeVisible();
  await takeOwner(page);
  await expect(page.getByText("The change is not saved")).toBeVisible();
  await expect(page.getByText(/The ticket changed before you approved the card, so nothing is written/)).toBeVisible();
  await expect(box(page)).toHaveValue("Sent the invoice.");
  expect(await bodies(page)).toEqual([]);
  // The page read the ticket again, so the reply goes out with one more press, once.
  await add(page);
  await expect(page.getByText("The reply is recorded")).toBeVisible();
  expect(await bodies(page)).toEqual(["Sent the invoice."]);
});

test("after a reload, a lost reply that landed before another change is named, and the change is not saved", async ({ page }) => {
  await start(page, ["lost"]);
  await add(page, "Sent the invoice.");
  await expect(page.getByText("The change may not be saved")).toBeVisible();
  await store(page, (s) => s.mount());
  await openTicket(page);
  await box(page).fill("Sent the invoice.");
  await store(page, (s) => { for (const data of s.held.splice(0)) s.apply(data); });
  await takeOwner(page);
  await expect(page.getByText(/Nothing is saved\. A new reply or note of yours is on ticket TKT-2026-0001 now/)).toBeVisible();
  expect(await store(page, (s) => s.writes)).toBe(1);
  expect(await bodies(page)).toEqual(["Sent the invoice."]);
});

test("after a reload, a lost reply that lands during another change is named, and the typed text stays", async ({ page }) => {
  await start(page, ["lost", "land"]);
  await add(page, "Sent the invoice.");
  await expect(page.getByText("The change may not be saved")).toBeVisible();
  await store(page, (s) => s.mount());
  await openTicket(page);
  await box(page).fill("Sent the invoice.");
  await takeOwner(page);
  await expect(page.getByText(/A new reply or note of yours is on ticket TKT-2026-0001 now/)).toBeVisible();
  await expect(box(page)).toHaveValue("Sent the invoice.");
  expect(await bodies(page)).toEqual(["Sent the invoice."]);
});

for (const action of ["object:ticket.list", "object:ticket_reply.list"]) {
  test(`a typed reply stays when ${action} fails after another change`, async ({ page }) => {
    await start(page, []);
    await box(page).fill("Half a reply");
    await page.evaluate((a) => { (window as unknown as { store: Store }).store.failAfterWrite = a; }, action);
    await takeOwner(page);
    await expect(page.getByText(/It is saved, but the page could not read the ticket again, so it can show old values/)).toBeVisible();
    await expect(box(page)).toHaveValue("Half a reply");
  });

  test(`the ticket closes when ${action} fails after a new reply, so it does not go out twice`, async ({ page }) => {
    await start(page, []);
    await page.evaluate((a) => { (window as unknown as { store: Store }).store.failAfterWrite = a; }, action);
    await add(page, "Sent the invoice.");
    await expect(page.getByText(/It is saved, but the page could not read the ticket again\. Open it/)).toBeVisible();
    await expect(ticketPage(page)).toHaveCount(0);
    expect(await bodies(page)).toEqual(["Sent the invoice."]);
  });
}
