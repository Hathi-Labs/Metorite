import { expect, test, type Page } from "@playwright/test";

import { captureContexts } from "./visual/harness";

/**
 * A change to a live Studio app, from the chat to the open app page (`ai_studio.md` §6.3; the owner's
 * report of 2026-12-10). The member has the page of a live app open, with the chat beside it. Mira edits a
 * screen and asks to publish. The member reads ONE card with what changed, presses Publish, and the page
 * draws the new screen with no reload. Before that, the save of the draft restarts nothing.
 *
 * The app frame and the code view are behind two build-time flags, so the dev server of this run starts
 * with `NEXT_PUBLIC_STUDIO_APP_FRAME=1 NEXT_PUBLIC_STUDIO_CODE_SCREENS=1`, and
 * `node scripts/build-screen-runtime.mjs --if-flag --dev` must have written the runtime. Without the two
 * flags this spec skips. No gateway runs: each request of the page has a stub.
 *
 * Mutations, each one red here:
 *   - key the screen by null again (`AppFrame.tsx`) -> the old screen stays after Publish;
 *   - drop the invalidate of `studio_publish` (`assistantWrites.ts`) -> the same;
 *   - label the buttons Approve and Reject -> no Publish button.
 *
 * `PUBLISH_CARD_SHOTS=<dir>` writes the captures of the visual review.
 */
const ON = process.env.NEXT_PUBLIC_STUDIO_APP_FRAME === "1" && process.env.NEXT_PUBLIC_STUDIO_CODE_SCREENS === "1";
const SHOTS = process.env.PUBLISH_CARD_SHOTS;

const PKG = "11111111-2222-3333-4444-555555555555";
const MANIFEST = {
  studio: 1, id: "stl-cost", name: "STL cost calculator", purpose: "Price a print job from its STL file.",
  objects: [{ name: "estimate", label: "Estimates", fields: [{ key: "customer", type: "text" }] }],
  actions: [{ id: "find", uses: "object:estimate.list" }],
  views: [{ id: "main", block: "code", screen: "calculator", title: "Calculator" }],
  pages: [{ id: "home", title: "Calculator", cells: [{ view: "main" }] }],
};
const screen = (words: string) => `import { useState } from "react";
export default function Screen() {
  const [name, setName] = useState("");
  return <div className="p-4"><h2 data-words="">${words}</h2>
    <input aria-label="Customer" value={name} onChange={(e) => setName(e.target.value)} /></div>;
}
`;
const PLAN = {
  kind: "publish", app: "STL cost calculator", version: 3, replaces: 2,
  groups: [
    { id: "code", title: "Screens and code", more: 0, rows: [
      { text: "Calculator", kind: "screen", state: "changed", added: 42, removed: 12 },
      { text: "Price history", kind: "screen", state: "new", added: 118, removed: 0 },
      { text: "Cost", kind: "server", state: "changed", added: 9, removed: 3 },
      { text: "lib/price.ts", kind: "shared", state: "changed", added: 2, removed: 2 }] },
    { id: "pages", title: "Pages and views", more: 0, rows: [{ text: "New page: Price history" }] },
    { id: "data", title: "Data it keeps", more: 0, rows: [{ text: "Estimates: new field Discount" }] },
    { id: "actions", title: "What it can do", more: 0, rows: [{ text: "New: Send the quote" }] },
    { id: "access", title: "New access", more: 0, rows: [
      { text: "Sends through Gmail (send)" }, { text: "Connects to Gmail with one shared account. It asks for: send" }] },
    { id: "libraries", title: "New libraries", more: 0, rows: [{ text: "three" }] },
  ],
  since: ["Price history: the screen changed"], since_more: 0, notes: "",
  effect: "This replaces version 2. A table or a field that is live cannot be removed later.",
};

interface Installed { since?: boolean }

async function install(page: Page, opts: Installed = {}) {
  await page.addInitScript(({ pkg, manifest, oldFiles, newFiles, plan }) => {
    window.localStorage.clear();
    for (const k of ["cc-shell-chat", "cc-shell-bar", "cc-shell-nav"]) window.localStorage.setItem(k, "1");
    const w = window as unknown as Record<string, unknown>;
    const answers: unknown[] = [];
    w.__answers = answers;
    w.__reads = { files: 0, pkg: 0 };
    // The store of the app. A save of the draft moves the files. A publish moves the live version.
    const app = { files: oldFiles, sha: "a".repeat(64), live: 2 };
    w.__app = app;
    const enc = new TextEncoder();
    const frame = (e: unknown) => enc.encode(`data: ${JSON.stringify(e)}\n\n`);
    const json = (body: unknown, status = 200) =>
      new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
    let answer: (a: string) => void = () => {};
    const answered = new Promise<string>((r) => { answer = r; });
    let go: () => void = () => {};
    const gate = new Promise<void>((r) => { go = r; });
    w.__askToPublish = () => go();
    const orig = window.fetch.bind(window);
    window.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      const method = (init?.method ?? "GET").toUpperCase();
      const path = new URL(url, location.href).pathname;
      if (path === "/api/agent/respond-input") {
        const body = JSON.parse(String(init?.body ?? "{}"));
        answers.push(body);
        answer(String(body.answer));
        return json({ ok: true });
      }
      if (path === `/api/studio/packages/${pkg}/files`) {
        (w.__reads as { files: number }).files += 1;
        return json({ files: app.files, draft_files_sha256: app.sha, writable: true, refusal: null });
      }
      if (path === `/api/studio/packages/${pkg}`) {
        (w.__reads as { pkg: number }).pkg += 1;
        return json({
          package: { id: pkg, name: manifest.name, status: "live", live_version: app.live, manifest, manifest_hash: "b".repeat(64) },
          objects: [{ id: "o1", name: "estimate", label: "Estimates", fields: [], rules: [] }],
        });
      }
      if (path === "/api/studio/packages") return json({ packages: [{ id: pkg, name: manifest.name, status: "live", live_version: app.live }] });
      if (path.startsWith("/api/studio/")) return json({ detail: "Not found" }, 404);
      if (path === "/api/chat/active-sessions") return json([]);
      if (path === "/api/auth/me/shell") {
        return json({ preset: null, answered: "skipped", pins: null, known: null, cardOrder: null, newOrder: null,
          chat_first_message_at: "2026-10-20T09:00:00.000Z", studio_code_first: true });
      }
      if (path === "/api/auth/me") {
        return json({
          email: "jane@acme.test", user_id: "jane", authenticated: true, is_active: true,
          organization: { id: "00000000-0000-0000-0000-0000000000e2", slug: "e2e" },
          roles: ["owner"], legacy_role: "executive", features: ["chat", "studio"],
          features_denied: [], agents: ["orchestrator"], permissions: ["*"], capabilities: [], denied: [], is_admin: true,
        });
      }
      if (path === "/api/health") return json({ gateway: "up", build: "e2e" });
      if (path.startsWith("/api/chat/sessions")) {
        if (path.includes("/room")) return json({ detail: "not a room" }, 404);
        return method === "GET" ? json([]) : json({ ok: true, saved: 1, unchanged: [] });
      }
      if (path.startsWith("/api/agent/chat")) {
        const body = JSON.parse(String(init?.body ?? "{}"));
        if (body.reconnect) return json({}, 404);
        const stream = new ReadableStream<Uint8Array>({
          async start(c) {
            const send = (e: unknown) => { try { c.enqueue(frame(e)); } catch { /* closed */ } };
            send({ type: "message_start", messageId: "m-1" });
            send({ type: "tool_start", id: "t-1", name: "studio_file_save", args: {} });
            app.files = newFiles;
            app.sha = "c".repeat(64);
            send({ type: "tool_end", id: "t-1", name: "studio_file_save", success: true, result: JSON.stringify({ ok: true }) });
            send({ type: "delta", messageId: "m-1", content: "The new price screen works. I can publish it now.\n\n" });
            await gate;
            send({ type: "tool_start", id: "t-2", name: "studio_publish", args: { package_id: pkg } });
            send({
              type: "custom", name: "confirmation_requested",
              value: {
                title: "Publish version 3 of STL cost calculator?", detail: plan.effect, fenced: true, request_id: "r-1",
                context: `Screens and code:\n- «Calculator (screen): 42 lines added, 12 removed»\nDraft ${"b".repeat(64)}`, plan,
              },
            });
            const said = await answered;
            const ok = said === "APPROVE";
            if (ok) app.live = 3;
            send({ type: "custom", name: "confirmation_resolved", value: { request_id: "r-1", answer: ok ? "APPROVE" : "REJECT" } });
            send({ type: "tool_end", id: "t-2", name: "studio_publish", success: true,
              result: JSON.stringify(ok ? { ok: true, version: 3, decision: "approved" } : { ok: false, decision: "stopped" }) });
            send({ type: "delta", messageId: "m-1", content: ok ? "Version 3 is live." : "Nothing was published." });
            send({ type: "message_end", messageId: "m-1" });
            send({ type: "done" });
            try { c.close(); } catch { /* closed */ }
          },
        });
        return new Response(stream, { status: 200, headers: { "content-type": "text/event-stream" } });
      }
      return orig(input, init);
    };
  }, {
    pkg: PKG, manifest: MANIFEST, oldFiles: { "screens/calculator/index.tsx": screen("The old price screen") },
    newFiles: { "screens/calculator/index.tsx": screen("The new price screen") },
    plan: opts.since === false ? { ...PLAN, since: [] } : PLAN,
  });
  await page.route("**/api/agent/list", (r) => r.fulfill({ json: [] }));
  await page.route("**/api/models/all", (r) => r.fulfill({ json: { models: [], source: "mock" } }));
  await page.route(/.*\/api\/integrations\/status.*/, (r) => r.fulfill({ json: [] }));
  await page.route("**/api/memory/**", (r) => r.fulfill({ json: [] }));
}

const words = (page: Page) => page.frameLocator("[data-code-screen-cell] iframe").locator("[data-words]");
const customer = (page: Page) => page.frameLocator("[data-code-screen-cell] iframe").getByLabel("Customer");
const card = (page: Page) => page.locator("[data-confirmation-card]");

/** Open the page of the live app, then the chat beside it, and ask Mira for a change. */
async function askForAChange(page: Page) {
  await page.goto(`/studio/package-preview?pkg=${PKG}`);
  await expect(words(page)).toHaveText("The old price screen", { timeout: 120_000 });
  await page.evaluate(() => { (window as unknown as { __noReload: boolean }).__noReload = true; });
  await page.getByRole("button", { name: "Open the chat beside the page" }).click();
  const box = page.locator("section[data-assistant]").getByRole("textbox", { name: /^Message / });
  await expect(box).toBeEnabled({ timeout: 30_000 });
  // The chat mounts late, and a mount clears the box. So fill it until Send is ready.
  const send = page.locator("section[data-assistant]").getByRole("button", { name: "Send", exact: true });
  await expect(async () => {
    await box.fill("Make the price screen better, then publish it.");
    await expect(send).toBeEnabled({ timeout: 2_000 });
  }).toPass({ timeout: 60_000 });
  await send.click();
  await expect(page.getByText("I can publish it now.")).toBeVisible({ timeout: 30_000 });
}

test.describe("a change to a live app", () => {
  test.skip(!ON, "NEXT_PUBLIC_STUDIO_APP_FRAME and NEXT_PUBLIC_STUDIO_CODE_SCREENS are not 1 in this run");
  test.describe.configure({ timeout: 240_000 });
  test.use({ viewport: { width: 1440, height: 900 } });

  test("one publish card, then the open page draws the new screen with no reload", async ({ page }) => {
    await install(page);
    await askForAChange(page);

    // The save of the draft restarts nothing: the member keeps the screen and the typed text.
    await customer(page).fill("Asha");
    await page.evaluate(() => window.dispatchEvent(new Event("focus")));
    await page.waitForTimeout(1_500);
    await expect(words(page)).toHaveText("The old price screen");
    await expect(customer(page)).toHaveValue("Asha");
    await expect(card(page)).toHaveCount(0);

    await page.evaluate(() => (window as unknown as { __askToPublish: () => void }).__askToPublish());
    await expect(card(page)).toHaveCount(1, { timeout: 15_000 });
    await expect(card(page)).toContainText("Publish version 3 of STL cost calculator?");
    await expect(card(page)).toContainText("You approved an earlier version. Since then:");
    await expect(card(page)).toContainText("42 lines added, 12 removed");
    await expect(card(page)).toContainText("Estimates: new field Discount");
    await expect(card(page)).toContainText("Connects to Gmail with one shared account");
    await expect(card(page)).toContainText("This replaces version 2.");
    await expect(card(page)).not.toContainText(/[«»]|[0-9a-f]{12}/);
    await expect(card(page).getByRole("button", { name: "Not yet" })).toBeVisible();

    await page.waitForTimeout(600); // A new card ignores a click for ARM_MS.
    await card(page).getByRole("button", { name: "Publish", exact: true }).click();
    await expect(words(page)).toHaveText("The new price screen", { timeout: 30_000 });
    expect(await page.evaluate(() => (window as unknown as { __answers: { answer: string }[] }).__answers.map((a) => a.answer))).toEqual(["APPROVE"]);
    expect(await page.evaluate(() => (window as unknown as { __noReload?: boolean }).__noReload)).toBe(true);
    await expect(card(page)).toHaveCount(0);
  });

  test("Not yet publishes nothing, and the page keeps its screen", async ({ page }) => {
    await install(page);
    await askForAChange(page);
    await customer(page).fill("Asha");
    await page.evaluate(() => (window as unknown as { __askToPublish: () => void }).__askToPublish());
    await expect(card(page)).toHaveCount(1, { timeout: 15_000 });
    await page.waitForTimeout(600);
    await card(page).getByRole("button", { name: "Not yet" }).click();
    await expect(page.getByText("Nothing was published.")).toBeVisible({ timeout: 30_000 });
    expect(await page.evaluate(() => (window as unknown as { __answers: { answer: string }[] }).__answers.map((a) => a.answer))).toEqual(["REJECT"]);
    await page.waitForTimeout(1_000);
    await expect(words(page)).toHaveText("The old price screen");
    await expect(customer(page)).toHaveValue("Asha");
  });

  test("captures for the visual review", async ({ page }) => {
    test.skip(!SHOTS, "set PUBLISH_CARD_SHOTS to write the captures");
    await install(page);
    await askForAChange(page);
    await page.evaluate(() => (window as unknown as { __askToPublish: () => void }).__askToPublish());
    await expect(card(page)).toHaveCount(1, { timeout: 15_000 });
    await card(page).scrollIntoViewIfNeeded();
    await captureContexts(page, "publish-card", { out: SHOTS });
  });
});
