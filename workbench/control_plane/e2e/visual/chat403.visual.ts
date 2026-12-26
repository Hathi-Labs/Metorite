import { test } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { watchErrors } from "./harness";

// Task 5635 capture rig. Not for commit: the captures are the deliverable.
const OUT = process.env.UX_OUT || "/home/vj/.claude/jobs/88da9910/tmp/caps";

const SESSION = { user: { email: "asha@example.com", name: "Asha Rao" }, expires: "2099-01-01T00:00:00.000Z" };
const MEMBER = {
  authenticated: true, email: "asha@example.com", name: "Asha Rao", is_active: true, is_admin: false,
  features: ["tasks", "projects", "email", "chat", "people", "calendar", "knowledge", "approvals"],
  permissions: [], capabilities: [], roles: ["member"],
  organization: { id: "org1", slug: "acme", display_name: "Acme" },
};
const KNOWN = ["/tasks", "/calendar", "/email", "/projects", "/people", "/chat"];
const LAYOUT = { preset: "engineer", answered: "answered", pins: KNOWN, known: KNOWN, cardOrder: null, newOrder: null };

const DETAIL = process.env.DETAIL_403 || "You are not a participant of this conversation.";
const BODIES: Record<number, string> = {
  403: JSON.stringify({ detail: DETAIL }),
  503: JSON.stringify({ detail: "We could not check your access to this conversation just now. Please try again in a moment." }),
  500: "Internal Server Error",
};
const CODES: Record<number, string> = { 403: "permission", 503: "connection", 500: "unknown" };
const TAG = process.env.CAP_TAG || "";

for (const status of [403, 503, 500]) {
  test(`capture the refusal row for ${status}`, async ({ page }) => {
    test.setTimeout(600_000);
    const errors = watchErrors(page);
    let posts = 0;
    await page.addInitScript(() => {
      for (const k of ["cc-shell-bar", "cc-shell-nav", "cc-shell-dock", "cc-shell-chat"]) localStorage.setItem(k, "1");
    });
    await page.route("**/api/**", async (route) => {
      const req = route.request();
      const p = new URL(req.url()).pathname;
      const json = (body: unknown, st = 200) => route.fulfill({ status: st, contentType: "application/json", body: JSON.stringify(body) });
      if (p === "/api/agent/chat" && req.method() === "POST") {
        posts += 1;
        const frame = `data: ${JSON.stringify({ type: "error", content: BODIES[status], code: CODES[status] })}\n\n`;
        return route.fulfill({
          status,
          headers: {
            "Content-Type": "text/event-stream",
            ...(status === 503 ? { "Retry-After": "2", "X-Metorite-Refusal": "room_check" } : {}),
          },
          body: frame,
        });
      }
      if (p === "/api/auth/me/appearance") return json({}, 404);
      if (p === "/api/shell/feed/state") return json({ written: 0 });
      if (p === "/api/auth/me/shell") return json(LAYOUT);
      if (p === "/api/auth/me") return json(MEMBER);
      if (p === "/api/auth/session") return json(SESSION);
      if (p === "/api/health") return json({ gateway: "up" });
      if (p === "/api/accounts") return json({ enabled: false });
      if (p === "/api/settings/branding") return json({ logo: null, updatedBy: "", updatedAt: "" });
      if (p.startsWith("/api/projects/notifications")) return json({ rows: [], total: 0, unread: { total: 0, mentions: 0 } });
      if (p === "/api/chat/active-sessions") return json([]);
      if (/^\/api\/(notes|chat|agent|apps|agents|email\/accounts)\b/.test(p)) return json([]);
      return json({ rows: [], items: [], total: 0 });
    });
    fs.mkdirSync(OUT, { recursive: true });
    let notes = "";
    for (const width of [1440, 390]) {
      for (const theme of ["dark", "light"]) {
        posts = 0;
        console.log("STEP", status, width, theme, "start");
        await page.setViewportSize({ width, height: width === 390 ? 844 : 900 });
        await page.goto("about:blank");
        await page.goto("/chat", { timeout: 60_000 });
        await page.evaluate((t) => localStorage.setItem("theme", t), theme);
        await page.reload({ timeout: 60_000 });
        console.log("STEP reloaded");
        await page.waitForLoadState("domcontentloaded");
        const box = page.locator("textarea").first();
        await box.waitFor({ state: "visible", timeout: 90_000 });
        await page.waitForTimeout(2500);
        console.log("STEP composer");
        await box.click({ timeout: 15_000 });
        await box.fill("Plan the release for next week");
        const sentAt = Date.now();
        await box.press("Enter");
        const card = page.locator("[data-chat-error-card]").last();
        let shown = -1;
        try {
          await card.waitFor({ state: "visible", timeout: 10_000 });
          shown = Date.now() - sentAt;
        } catch { /* no card */ }
        // The boot script resets the stored mode, so set the class itself.
        await page.evaluate((t) => {
          const el = document.documentElement;
          el.classList.remove("light", "dark");
          el.classList.add(t);
          el.style.colorScheme = t;
        }, theme);
        await page.waitForTimeout(600);
        await card.scrollIntoViewIfNeeded().catch(() => {});
        await page.screenshot({ path: path.join(OUT, `err-${status}${TAG}-${theme}-${width}.png`) });
        const text = shown >= 0 ? await card.innerText({ timeout: 3000 }).catch(() => "(gone)") : "(no card)";
        await page.waitForTimeout(5000);
        const text2 = await page.locator("[data-chat-error-card]").count();
        const cls = await page.evaluate(() => document.documentElement.className);
        notes += `[${width} ${theme}] shown_ms=${shown} posts_after_5s=${posts} html_class=${cls}\ncard_text=${JSON.stringify(text)} cards_after_5s=${text2}\n`;
      }
    }
    fs.writeFileSync(path.join(OUT, `err-${status}${TAG}-notes.txt`), notes + `errors=${JSON.stringify(errors.slice(0, 5))}\n`);
  });
}
