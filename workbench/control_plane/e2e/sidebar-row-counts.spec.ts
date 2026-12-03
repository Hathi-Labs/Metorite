import { expect, test, type Page, type Route } from "@playwright/test";

import { contrast } from "../src/lib/theme/contrast";
import { ACCENTS, useAccent, useModeAndBrand } from "./accentPaint";

/**
 * The sidebar's row counts in a browser (owner, 2026-10-11). Each app row
 * shows what needs the member there, from the one feed of My Day and the
 * bell (`src/lib/shell/navNeeds.ts`, `useNavNeeds.ts`).
 *
 * Each test is written so the obvious wrong build fails it:
 *   1. Email 3 and Tasks 2: the rows say 3 and 2, in a pill as My Day's is
 *      (owner, 2026-11-01, 53a965c3e), and the
 *      link names say ", 3 need you" and ", 2 need you".
 *   2. A failed email source: no number on Email, never a 0. A source that
 *      fails on a later poll drops its number, and never keeps the old one.
 *   3. Hiding Projects takes its row away. "Add apps" carries no count, and
 *      My Day still counts the 2 (owner, 2026-11-01).
 *   4. Hover on a row still shows its "···", and the count gives way.
 *   5. The folded rail shows a dot, and the name keeps the number.
 *   6. A Done in My Day takes the task out of the count at once.
 *   7. The page reads the feed once: no second fetch for the sidebar.
 *   8. The phone drawer shows the same counts.
 *   9. A feed read that fails as a whole (502) takes every number off.
 *  10. A capped source prints "15+" and says "15 or more need you".
 *  11. "Add apps" carries no count, open and folded, even with a run and
 *      needs in hidden apps.
 *
 * Mutations, run by hand (2026-10-11), each seen to fail:
 *   - drop `needs={appNeeds[p.href]}` from the open rail's `NavLink`: seven
 *     of the nine cases fail;
 *   - keep the last count of a source in `useNavNeeds`: the poll case fails;
 *   - multiply the stray count by 0: the hide case fails;
 *   - take `rail-row-meta` off the count's slot: the hover case fails.
 */

const SESSION = {
  user: { email: "priya@example.com", name: "Priya Shah" },
  expires: "2099-01-01T00:00:00.000Z",
};

const MEMBER = {
  authenticated: true,
  email: "priya@example.com",
  name: "Priya Shah",
  is_active: true,
  is_admin: false,
  features: ["tasks", "projects", "email", "chat", "people"],
  permissions: [],
  capabilities: [],
  roles: ["member"],
  organization: { id: "org1", slug: "acme", display_name: "Acme" },
};

/** Every app MEMBER may star, in nav.ts order. */
const KNOWN = ["/tasks", "/calendar", "/email", "/projects", "/people", "/chat"];

/** A stored layout that stars every app, so every row shows. */
const LAYOUT = {
  preset: "engineer",
  answered: "answered",
  pins: KNOWN,
  known: KNOWN,
  cardOrder: null,
  newOrder: null,
};

const hoursAgo = (h: number) => new Date(Date.now() - h * 3_600_000).toISOString();

const task = (id: string, title: string) => ({
  id: `tasks:${id}`,
  app: "tasks",
  kind: "overdue",
  title,
  detail: null,
  href: `/projects?task=${id}`,
  at: hoursAgo(30),
  act: "done",
  act_ref: id,
});

const reply = (id: string) => ({
  id: `email:acc1:${id}`,
  app: "email",
  kind: "needs_reply",
  title: `Re: thread ${id}`,
  detail: "From Ravi",
  href: `/email?email=${id}&account=acc1`,
  at: hoursAgo(5),
  act: null,
  act_ref: null,
});

/**
 * Email 3 and Tasks 2, all sent, and Projects with nothing. With `capped`,
 * the email source stopped at its cap and reports 15 as a floor.
 */
function feed(email: "ok" | "failed" = "ok", capped = false) {
  const items = [task("t1", "Send the quote"), task("t2", "Book the venue"), ...(email === "ok" ? [reply("a"), reply("b"), reply("c")] : [])];
  return {
    count: items.length,
    total: items.length,
    items,
    sources: { tasks: "ok", projects: "ok", email },
    totals: email === "ok" ? { tasks: 2, projects: 0, email: capped ? 15 : 3 } : { tasks: 2, projects: 0 },
    capped: email === "ok" && capped ? ["email"] : [],
  };
}

/** The one task the My Tasks store loads, so a Done from the feed finds it. */
const LENS_ROW = {
  id: "t1",
  title: "Send the quote",
  is_mine: true,
  project_id: "p1",
  disposition: "NEXT",
  due_at: hoursAgo(30),
  created_at: hoursAgo(48),
  updated_at: hoursAgo(48),
};

interface Store {
  needsGets: number;
  /** The email source the next answer reports. A test may flip it. */
  email: "ok" | "failed";
  /** The status the next feed read answers with. 502 fails it as a whole. */
  status: number;
}

async function stub(
  page: Page,
  opts: {
    email?: "ok" | "failed";
    folded?: boolean;
    myDay?: boolean;
    nav?: boolean;
    capped?: boolean;
    /** The starred apps. Default: every app. */
    pins?: string[];
    /** The live runs of `/api/chat/active-sessions`. */
    runs?: unknown[];
  } = {},
): Promise<Store> {
  const store: Store = { needsGets: 0, email: opts.email ?? "ok", status: 200 };
  let layout: Record<string, unknown> = { ...LAYOUT, ...(opts.pins ? { pins: opts.pins } : {}) };
  await page.addInitScript(
    ({ folded, myDay, nav }) => {
      localStorage.setItem("cc-shell-bar", "1");
      localStorage.setItem("cc-shell-nav", nav ? "1" : "0");
      localStorage.removeItem("cc-shell-dock");
      if (myDay) localStorage.setItem("cc-my-day", "1");
      else localStorage.removeItem("cc-my-day");
      if (folded) localStorage.setItem("cc-sidebar-collapsed", "1");
      else localStorage.removeItem("cc-sidebar-collapsed");
    },
    { folded: !!opts.folded, myDay: !!opts.myDay, nav: opts.nav ?? true },
  );
  // One router, on purpose (`org-branding.spec.ts` says why).
  await page.route("**/api/**", async (route: Route) => {
    const req = route.request();
    const path = new URL(req.url()).pathname;
    const json = (body: unknown, status = 200) =>
      route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
    if (path === "/api/auth/me/shell") {
      if (req.method() === "PUT") layout = { ...layout, ...(req.postDataJSON() as Record<string, unknown>) };
      return json(layout);
    }
    if (path === "/api/auth/me") return json(MEMBER);
    if (path === "/api/auth/session") return json(SESSION);
    if (path === "/api/health") return json({ gateway: "up" });
    if (path === "/api/accounts") return json({ enabled: false });
    if (path === "/api/settings/branding") return json({ logo: null, updatedBy: "", updatedAt: "" });
    if (path === "/api/shell/needs") {
      store.needsGets += 1;
      if (store.status !== 200) return json({ error: "needs_unavailable" }, store.status);
      return json(feed(store.email, opts.capped));
    }
    if (path === "/api/projects/my/inbox") return json({ rows: [LENS_ROW], total: 1 });
    if (path.startsWith("/api/projects/notifications")) return json({ rows: [], total: 0, unread: { total: 0, mentions: 0 } });
    if (path === "/api/chat/active-sessions") return json(opts.runs ?? []);
    if (/^\/api\/(notes|chat|agent|apps|agents|email\/accounts)\b/.test(path)) return json([]);
    return json({ rows: [], items: [], total: 0 });
  });
  return store;
}

const sidebar = (page: Page) => page.locator("aside[data-collapsed]");
const row = (page: Page, href: string) => sidebar(page).locator(`[data-nav-row="${href}"]`);
const count = (page: Page, href: string) => row(page, href).locator('[data-nav-needs="count"]');

test.describe("desktop", () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  // OP-4 (2026-10-25): My Tasks left the nav, and the member's due tasks count
  // on the Projects row (`NEEDS_APP_HREF`). The stub's Projects source adds 0.
  test("Email 3 and Tasks 2 (on Projects): each row says its number in a pill, and its name says it in words", async ({ page }) => {
    await stub(page);
    await page.goto("/settings/appearance");
    await expect(count(page, "/email")).toHaveText("3");
    await expect(count(page, "/projects")).toHaveText("2");
    await expect(sidebar(page).getByRole("link", { name: "My Email, 3 need you", exact: true })).toBeVisible();
    await expect(sidebar(page).getByRole("link", { name: "Projects, 2 need you", exact: true })).toBeVisible();
    // My Tasks is a preview pane, so it has no row of its own.
    await expect(row(page, "/tasks")).toHaveCount(0);
    // A pill, as My Day's is (53a965c3e, 2026-11-01: it was a quiet number
    // until then), and never the badge vocabulary.
    await expect(count(page, "/email")).toHaveClass(/bg-primary\/15/);
    await expect(count(page, "/email")).toHaveClass(/text-primary/);
    await expect(row(page, "/email").locator("[data-nav-badge]")).toHaveCount(0);
  });

  test("a failed email source shows no number on Email, never a 0", async ({ page }) => {
    await stub(page, { email: "failed" });
    await page.goto("/settings/appearance");
    await expect(count(page, "/projects")).toHaveText("2");
    await expect(row(page, "/email")).toBeVisible();
    await expect(row(page, "/email").locator("[data-nav-needs]")).toHaveCount(0);
    await expect(sidebar(page).getByRole("link", { name: "My Email", exact: true })).toBeVisible();
  });

  test("the poll reads the feed again, and a source that fails then drops its number, never keeps it", async ({ page }) => {
    await page.clock.install();
    const store = await stub(page);
    await page.goto("/settings/appearance");
    await expect(count(page, "/email")).toHaveText("3");
    // The next answer says the email source failed. The one poll reads it.
    store.email = "failed";
    const before = store.needsGets;
    await page.clock.fastForward(61_000);
    await expect.poll(() => store.needsGets).toBeGreaterThan(before);
    await expect(row(page, "/email").locator("[data-nav-needs]")).toHaveCount(0);
    await expect(sidebar(page).getByRole("link", { name: "My Email", exact: true })).toBeVisible();
    await expect(count(page, "/projects")).toHaveText("2");
  });

  test("a feed read that fails as a whole takes every number off", async ({ page }) => {
    await page.clock.install();
    const store = await stub(page);
    await page.goto("/settings/appearance");
    await expect(count(page, "/email")).toHaveText("3");
    await expect(count(page, "/projects")).toHaveText("2");
    // The next poll gets a 502. The cache keeps the last answer, so a row
    // that read the cache would keep its old number.
    store.status = 502;
    const before = store.needsGets;
    await page.clock.fastForward(61_000);
    await expect.poll(() => store.needsGets).toBeGreaterThan(before);
    await expect(sidebar(page).locator("[data-nav-needs]")).toHaveCount(0);
    await expect(sidebar(page).getByRole("link", { name: "My Email", exact: true })).toBeVisible();
    // The feed answers again, and the numbers come back.
    store.status = 200;
    await page.clock.fastForward(61_000);
    await expect(count(page, "/email")).toHaveText("3");
  });

  test("a capped source shows 15+, and its name says 15 or more", async ({ page }) => {
    await stub(page, { capped: true });
    await page.goto("/settings/appearance");
    await expect(count(page, "/email")).toHaveText("15+");
    await expect(sidebar(page).getByRole("link", { name: "My Email, 15 or more need you", exact: true })).toBeVisible();
    await expect(count(page, "/projects")).toHaveText("2");
  });

  // Owner, 2026-11-01: "why does this have a number ... the home's approvals
  // view would have this". Add apps is a door, not a place where things
  // wait. My Day counts what waits in a hidden app.
  test("Add apps carries no count, with a run and needs in hidden apps", async ({ page }) => {
    // Projects and Chat are not starred, and a run of the Tasks agent folds to Chat.
    const runs = [{ threadId: "th-1", agentName: "task-manager", state: "running", startedAt: hoursAgo(0.1) }];
    await stub(page, { runs, pins: ["/calendar", "/email", "/people"] });
    await page.goto("/settings/appearance");
    await expect(count(page, "/email")).toHaveText("3", { timeout: 15_000 });
    const addApps = sidebar(page).locator("[data-nav-add-apps] button");
    await expect(addApps).toHaveAccessibleName("Add apps");
    await expect(addApps.locator("[data-nav-badge], [data-nav-needs]")).toHaveCount(0);
  });

  test("hiding Projects takes its row away, and My Day still counts its 2", async ({ page }) => {
    await stub(page);
    await page.goto("/settings/appearance");
    await expect(count(page, "/projects")).toHaveText("2");
    const myDay = sidebar(page).locator("[data-nav-my-day]");
    // `textContent`: the label and the pill sit on one line now, so
    // `innerText` gave "Home\n5" where the matcher reads "Home5".
    const before = (await myDay.textContent()) ?? "";

    await row(page, "/projects").getByRole("link").click({ button: "right" });
    await page.getByRole("menuitem", { name: "Hide from sidebar" }).click();
    await expect(row(page, "/projects")).toHaveCount(0);
    await expect(sidebar(page).locator("[data-nav-add-apps] button [data-nav-needs]")).toHaveCount(0);
    await expect(myDay).toHaveText(before);
    // Email keeps its own row and its own number.
    await expect(count(page, "/email")).toHaveText("3");
  });

  test("hover on a row still shows its ···, and the count gives way", async ({ page }) => {
    await stub(page);
    await page.goto("/settings/appearance");
    const more = row(page, "/email").getByRole("button", { name: "More for My Email" });
    // The slot that holds the count (`rail-row-meta`), which the CSS clips.
    const slot = row(page, "/email").locator(".rail-row-meta");
    await expect(count(page, "/email")).toBeVisible();
    expect((await slot.boundingBox())?.width ?? 0).toBeGreaterThan(2);
    await row(page, "/email").hover();
    await expect(more).toBeVisible();
    // The count is clipped from sight, and the name still says it.
    await expect.poll(async () => (await slot.boundingBox())?.width ?? 0).toBeLessThanOrEqual(1);
    await expect(sidebar(page).getByRole("link", { name: "My Email, 3 need you", exact: true })).toBeVisible();
    await more.click();
    await expect(page.getByRole("menuitem", { name: "Hide from sidebar" })).toBeVisible();
  });

  test("folded, Add apps carries no count either", async ({ page }) => {
    const runs = [{ threadId: "th-1", agentName: "task-manager", state: "running", startedAt: hoursAgo(0.1) }];
    await stub(page, { folded: true, runs, pins: ["/calendar", "/email", "/people"] });
    await page.goto("/settings/appearance");
    await expect(sidebar(page).locator("[data-nav-my-day]")).toBeVisible({ timeout: 15_000 });
    const addApps = sidebar(page).locator("[data-nav-add-apps] button");
    await expect(addApps).toHaveAccessibleName("Add apps");
    await expect(addApps.locator("[data-nav-badge], [data-rail-corner]")).toHaveCount(0);
  });

  test("the folded rail shows a quiet dot, and the name keeps the number", async ({ page }) => {
    await stub(page, { folded: true });
    await page.goto("/settings/appearance");
    await expect(sidebar(page)).toHaveAttribute("data-collapsed", "true");
    const email = row(page, "/email");
    await expect(email.locator('[data-nav-needs="dot"]')).toHaveCount(1);
    await expect(email).toHaveAccessibleName("My Email, 3 need you");
    await expect(email).toHaveAttribute("title", /\(3 need you\)$/);
    // Projects carries the due tasks since OP-4 (2026-10-25), so its row has a dot too.
    await expect(row(page, "/projects").locator('[data-nav-needs="dot"]')).toHaveCount(1);
  });

  // UI-INK (task 4788, owner 2026-12-01): the count pills on the rail's icons
  // drew dark text on the blue accent. This reads the COMPUTED paint of the
  // real pills: My Day's and each app's, on every accent, mode and brand.
  test("folded, each count on an icon reads at 4.5 : 1 on every accent", async ({ page }) => {
    test.setTimeout(240_000);
    await stub(page, { folded: true, myDay: true });
    await page.goto("/settings/appearance");
    const pills = sidebar(page).locator("[data-rail-corner]");
    const failures: string[] = [];
    const fills = new Set<string>();
    for (const accent of ACCENTS) {
      await useAccent(page, accent);
      // My Day, Email and Projects each carry a count.
      await expect(pills).toHaveCount(3);
      for (const brand of [null, "aroh"]) {
        for (const light of [false, true]) {
          await useModeAndBrand(page, light, brand);
          const painted = await pills.evaluateAll((els) =>
            els.map((el) => {
              const hex = (value: string) => {
                const ctx = document.createElement("canvas").getContext("2d", { willReadFrequently: true })!;
                ctx.fillStyle = value;
                ctx.fillRect(0, 0, 1, 1);
                const [r, g, b, a] = ctx.getImageData(0, 0, 1, 1).data;
                return { hex: "#" + [r, g, b].map((n) => n.toString(16).padStart(2, "0")).join(""), alpha: a };
              };
              const style = getComputedStyle(el);
              // The fill must be the live accent's, not any colour that reads.
              const probe = document.createElement("div");
              probe.className = "bg-primary";
              document.body.appendChild(probe);
              const token = hex(getComputedStyle(probe).backgroundColor);
              probe.remove();
              const plain = style.opacity === "1" && style.filter === "none" && style.backgroundImage === "none";
              return { text: el.textContent ?? "", ink: hex(style.color), fill: hex(style.backgroundColor), token, plain };
            }),
          );
          for (const got of painted) {
            const ratio = contrast(got.ink.hex, got.fill.hex) ?? 0;
            const where = `accent=${accent ?? "default"} brand=${brand ?? "metorite"} ${light ? "light" : "dark"} pill ${got.text}`;
            if (got.fill.alpha !== 255 || got.ink.alpha !== 255 || !got.plain || ratio < 4.5) {
              failures.push(
                `${where}: ${got.ink.hex} on ${got.fill.hex} = ${ratio.toFixed(2)} (alpha ${got.ink.alpha}/${got.fill.alpha}, plain ${got.plain})`,
              );
            }
            if (got.fill.hex !== got.token.hex) failures.push(`${where}: fill ${got.fill.hex}, the accent fill is ${got.token.hex}`);
            fills.add(got.fill.hex);
            // The owner's rule: a blue accent draws white.
            const blue = accent === "hsl(206 100% 42%)" || accent === "#0a84ff" || (accent === null && brand === null);
            if (blue && got.ink.hex !== "#ffffff") failures.push(`${where}: ink ${got.ink.hex}`);
          }
        }
      }
    }
    expect(failures).toEqual([]);
    // The accents reached the pills: they did not all paint one fill.
    expect(fills.size).toBeGreaterThanOrEqual(6);
  });

  test("a Done in My Day takes the task out of the Tasks count at once", async ({ page }) => {
    await stub(page, { myDay: true });
    await page.goto("/");
    await expect(page.getByTestId("needs-you").getByText("Send the quote")).toBeVisible();
    await expect(count(page, "/projects")).toHaveText("2");
    await page.getByTestId("needs-you").getByRole("button", { name: "Mark Send the quote done" }).click();
    await expect(count(page, "/projects")).toHaveText("1");
    await expect(sidebar(page).getByRole("link", { name: "Projects, 1 needs you", exact: true })).toBeVisible();
  });

  test("the sidebar adds no fetch of its own: My Day reads the feed as often with it as without it", async ({ browser }) => {
    // My Day alone reads the feed twice on a first load: the identity bind
    // empties the cache once (`bindIdentity`). That is the baseline. The
    // sidebar reads the same key, so it must add no request to it.
    const reads = async (nav: boolean) => {
      const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
      const store = await stub(page, { myDay: true, nav });
      await page.goto("/");
      await expect(page.getByTestId("needs-you").getByText("Send the quote")).toBeVisible();
      if (nav) await expect(count(page, "/email")).toHaveText("3");
      await page.waitForTimeout(2500);
      await page.close();
      return store.needsGets;
    };
    const without = await reads(false);
    const withRows = await reads(true);
    expect(without).toBeGreaterThan(0);
    expect(withRows).toBe(without);
  });
});

test.describe("phone", () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });

  test("the Menu drawer shows the same counts in its rows", async ({ page }) => {
    await stub(page);
    await page.goto("/settings/appearance");
    await page.getByRole("button", { name: "Menu" }).click();
    const email = page.getByRole("link", { name: "My Email, 3 need you", exact: true });
    await expect(email).toBeVisible();
    await expect(email.locator('[data-nav-needs="count"]')).toHaveText("3");
    await expect(page.getByRole("link", { name: "Projects, 2 need you", exact: true })).toBeVisible();
  });
});
