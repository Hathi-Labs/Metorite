import { expect, test, type Page } from "@playwright/test";

import { FIXTURE as COMPANY_MAP } from "../src/app/company-map/lib/fixture";
import { stubApi } from "./visual/harness";

/**
 * Every app opens with ONE title bar, and the bar never loses a control
 * (owner, 2026-10-10. `navigation_shell.md` §3.1, `AGENTS.md` rule 11).
 *
 * This is the runtime half of `src/lib/shell/appBar.test.ts`. That file reads
 * source, so it cannot see a bar behind a branch that never renders. This one
 * opens each page and counts.
 *
 *   1. Every live pane, My Day, and the Settings sub-pages draw exactly
 *      one `<h1>` and exactly one app bar, at 1440 and at 390.
 *   2. At 1024 with the sidebar OPEN, Calendar (with every tool up), Email,
 *      Projects and the CRM keep every control of the bar inside the window,
 *      and the name overlaps no control. Measured in round 2: Month ended at
 *      x=1095, and the h1 painted over "< Today".
 */

const ADMIN = {
  authenticated: true,
  email: "admin@example.com",
  name: "Asha Rao",
  is_admin: true,
  // `studio` since J1-1 (3f3e42ce6, 2026-11-06): each Studio route needs feature:studio.
  features: ["tasks", "email", "whatsapp", "projects", "people", "chat", "approvals", "crm", "integrations", "artifacts", "knowledge", "workflows", "studio"],
  permissions: ["admin:members:read", "admin:members:manage"],
  capabilities: ["admin:members:read", "admin:members:manage"],
  roles: ["owner"],
  organization: { id: "org1", slug: "acme", display_name: "Acme Works" },
};

const ACCOUNT = {
  id: "acc1",
  provider: "microsoft",
  email_address: "asha@acme.example",
  label: "Work",
  avatar_color: "#6366f1",
  unread_count: 3,
  sync_enabled: true,
  sync_status: "idle",
  initial_sync_done: true,
  onboarding_done: true,
};

const MEMBER_ACCESS = {
  email: "priya@acme.example",
  display_name: "Priya Rao",
  status: "active",
  roles: [],
  overrides: [],
  features: [],
  capabilities: [],
  agents: [],
  integrations: [],
  granted: [],
  denied: [],
};

/** The CRM's reads, by path under `/api/crm/`. Anything else is an empty page. */
const CRM_STAGE = { id: "st1", name: "Qualified", type: "open", color: "blue", position: 1, probability: 40 };
const CRM: Record<string, unknown> = {
  pipeline: {
    lanes: [
      {
        status: CRM_STAGE,
        count: 1,
        weighted: 100000,
        amount: 250000,
        rows: [{ id: "d1", name: "Acme pilot", amount: 250000, status_id: "st1", owner_email: "admin@example.com" }],
      },
    ],
  },
  "statuses/deal": [CRM_STAGE],
  // The rail reads the modules in Native mode too (CRM-U17a, 1b2df77da). The
  // rail calls `.filter` on the answer, so it must be an array.
  modules: [],
  "statuses/lead": [],
  "lost-reasons": [],
  // The Company map reads its report here (MAP-2). The empty page of the
  // fallback has no stages, so the page would draw its error and no bar.
  "reports/company-map": COMPANY_MAP,
};

/** The Knowledge reads: the Company space and one published page in it. */
const KB_SPACE = {
  id: "ks1", slug: "company", name: "Company", purpose: "How we do things.", icon: "",
  kind: "company", owner_email: null, archived_at: null, created_at: null, level: "manage", page_count: 1,
};
const KB_PAGE = {
  id: "kp1", space_id: "ks1", parent_id: null, position: 0, title: "Refund policy", state: "published",
  author_email: "admin@example.com", reviewers: [], review_at: null, source_ref: null, published_at: null,
  archived_at: null, history_from: null, archived_from_state: null, updated_at: null, created_at: null,
};

/** Three tasks that put every Calendar tool up: due soon, done today, and replan. */
function calendarRows() {
  const at = (h: number, m = 0) => {
    const d = new Date();
    d.setHours(h, m, 0, 0);
    return d.toISOString();
  };
  const base = { is_mine: true, project_id: "p1", created_at: at(0), updated_at: at(0) };
  return [
    // An unscheduled next action due in three days: the due-soon pill.
    { ...base, id: "t1", title: "Send the quote", disposition: "NEXT", due_at: new Date(Date.now() + 3 * 86400000).toISOString() },
    // A block done today: Review.
    { ...base, id: "t2", title: "Stand-up", disposition: "DONE", scheduled_start: at(0, 5), scheduled_end: at(0, 35), completed_at: at(0, 35) },
    // A flexible block still open today: Fit what's left.
    { ...base, id: "t3", title: "Draft the plan", disposition: "NEXT", flexible: true, scheduled_start: at(23, 0), scheduled_end: at(23, 30) },
  ];
}

async function setup(page: Page, opts: { chatName?: string; memberName?: string } = {}) {
  await page.addInitScript((chatName: string) => {
    localStorage.setItem("cc-shell-bar", "1");
    localStorage.setItem("cc-shell-nav", "1");
    localStorage.setItem("cc-my-day", "1");
    localStorage.removeItem("cc-sidebar-collapsed");
    // One conversation, so Chat opens it rather than its agent picker.
    const now = new Date().toISOString();
    localStorage.setItem(
      "cc-chat::admin@example.com|org1::sessions",
      JSON.stringify([{ id: "s1", name: chatName, agentName: "assistant", createdAt: now, updatedAt: now, messageCount: 0 }]),
    );
  }, opts.chatName ?? "Supplier follow-up");
  const rows = calendarRows();
  await stubApi(
    page,
    {
      "auth/me": ADMIN,
      health: { gateway: "up" },
      "email/accounts": [ACCOUNT],
      "accounts/acc1/folders": [{ provider_folder_id: "inbox", name: "Inbox", type: "system", message_count: 12, unread_count: 3 }],
      "accounts/acc1/labels": [],
      "email/messages/facets": { folder: "inbox", total: 0, unread: 0, uncategorized: 0, labels: {} },
      "email/messages": { emails: [], total: 0, page: 1, page_size: 50 },
      "projects/my/inbox": { rows, total: rows.length },
      "people/facets": { departments: [], teams: [], statuses: [] },
      "actions/pending": [],
      "admin/members/requests": [],
      "example/access": opts.memberName ? { ...MEMBER_ACCESS, display_name: opts.memberName } : MEMBER_ACCESS,
      "admin/members": [],
      "admin/roles": [],
      "admin/groups": [],
      "admin/features": [],
      // Knowledge (WS-61 KB-2a): one space with one page, so the bar draws
      // over the real Spaces view and its rail.
      "knowledge/spaces": { spaces: [KB_SPACE] },
      "knowledge/pages": { pages: [KB_PAGE] },
      agents: [],
    },
    { arrayPaths: /^(notes|chat|agent|apps|agents|workflows|studio)\b/ },
  );
  // The CRM reads its own BFF. A board with one lane and the vocabulary is
  // enough for the bar and the rail to draw over real content.
  await page.route("**/api/crm/**", (r) => {
    const p = new URL(r.request().url()).pathname.replace(/^\/api\/crm\//, "");
    const json = CRM[p] ?? { rows: [], total: 0 };
    return r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(json) });
  });
  // Billing reads the Customer Console, which no test runs. It answers 503
  // there, and the page draws its unavailable state under its bar.
  await page.route("**/api/billing/**", (r) =>
    r.fulfill({ status: 503, contentType: "application/json", body: JSON.stringify({ detail: "Billing is not configured" }) }),
  );
}

/** Every page that opens with the bar, by its route. */
const PAGES: Array<[string, string]> = [
  ["My Day", "/"],
  ["My Tasks", "/tasks"],
  // Live pane since 2026-11-05 (AI Studio A1, D179).
  ["Studio", "/studio"],
  ["Calendar", "/calendar"],
  ["My Profile", "/people/me"],
  ["My Email", "/email"],
  // Preview since 2026-11-30 (D241.14, QW-4). The page still routes.
  ["My WhatsApp", "/whatsapp"],
  // Live since 2026-10-13 (D99, NS-6 slice 6c).
  ["Artifacts", "/artifacts"],
  ["Projects", "/projects"],
  // Live since 2026-10-11 (WS-53 CRM-L2).
  ["CRM", "/crm"],
  ["People", "/people"],
  ["Chat", "/chat"],
  ["Approvals", "/approvals"],
  ["Organisation", "/settings/organization"],
  ["Appearance", "/settings/appearance"],
  // Live since 2026-10-13 (owner, WS-54).
  ["Integrations", "/integrations"],
  // Live since 2026-10-18 (WS-61 KB-12). It was preview from KB-0.
  ["Knowledge", "/knowledge"],
  // Live since 2026-12-11 (TC-L1, task 6161). It was preview from TC-4.
  ["Team chats", "/team-chats"],
  // Live since 2026-12-12 (MAP-2, task 5811). It was preview.
  ["Company map", "/company-map"],
  ["Teams", "/settings/groups"],
  ["Roles", "/settings/roles"],
  ["Billing", "/settings/billing"],
  ["a member", "/settings/members/priya%40acme.example"],
  // SW-31b. The page draws its bar in each state, the dark 404 too.
  ["Rules for AI agents", "/settings/agents"],
  // PKG-17c-2. The Home layout page draws its bar in each state.
  ["Home layout", "/settings/layout"],
];

/**
 * The one named exception, on the phone only. Chat opens there with the
 * chat's own header (the agent and Share) under the bottom tabs, and it had
 * no h1 before round 2 either. A compact bar above it would stack a third
 * row on the smallest screen, for a name the Chats tab already says.
 */
const PHONE_WITHOUT_BAR = new Set(["/chat"]);

async function counts(page: Page, path: string) {
  const errors: string[] = [];
  const onError = (e: Error) => errors.push(String(e.stack || e).slice(0, 600));
  page.on("pageerror", onError);
  await page.goto(path);
  await expect(
    page.locator("[data-app-bar]").or(page.locator("main textarea")).first(),
    [path, ...errors].join(" | "),
  ).toBeVisible({ timeout: 20_000 });
  page.off("pageerror", onError);
  await page.waitForTimeout(600);
  return page.evaluate(() => ({
    h1: Array.from(document.querySelectorAll("h1")).filter((h) => h.getClientRects().length > 0).length,
    bars: Array.from(document.querySelectorAll("[data-app-bar]")).filter((b) => b.getClientRects().length > 0).length,
  }));
}

test.describe("one title bar and one h1 on every page", () => {
  test("at 1440", async ({ page }) => {
    test.setTimeout(300_000);
    await page.setViewportSize({ width: 1440, height: 900 });
    await setup(page);
    for (const [name, path] of PAGES) {
      expect(await counts(page, path), `${name} (${path})`).toEqual({ h1: 1, bars: 1 });
    }
  });

  test("at 390, the phone", async ({ browser }) => {
    test.setTimeout(300_000);
    const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
    const page = await ctx.newPage();
    await setup(page);
    for (const [name, path] of PAGES) {
      const want = PHONE_WITHOUT_BAR.has(path) ? { h1: 0, bars: 0 } : { h1: 1, bars: 1 };
      expect(await counts(page, path), `${name} (${path}) on a phone`).toEqual(want);
    }
    // Each phone bar is the compact one.
    await page.goto("/settings/organization");
    await expect(page.locator('[data-app-bar="compact"]')).toBeVisible();
    // The Email inbox's heading names the folder, and its mailbox mark is
    // not part of the name: "Inbox", never "AInbox" (round 3).
    await page.goto("/email");
    await expect(page.getByRole("heading", { level: 1, name: "Inbox", exact: true })).toBeVisible();
    await ctx.close();
  });
});

/** Every control of the bar: inside the window, and clear of the name. */
async function barFits(page: Page, width: number) {
  return page.locator('[data-app-bar="desktop"]').evaluate((bar, w) => {
    const h1 = bar.querySelector("h1")!.getBoundingClientRect();
    const controls = Array.from(bar.querySelectorAll("button, a, [role='button'], input"))
      .map((el) => ({ el, r: el.getBoundingClientRect() }))
      .filter(({ r }) => r.width > 0 && r.height > 0);
    const out: string[] = [];
    for (const { el, r } of controls) {
      const label = el.getAttribute("aria-label") || el.textContent?.trim() || el.tagName;
      if (r.left < 0 || r.right > w + 0.5) out.push(`${label} leaves the window (${Math.round(r.left)}..${Math.round(r.right)})`);
      const overlap = r.left < h1.right - 0.5 && r.right > h1.left + 0.5 && r.top < h1.bottom - 0.5 && r.bottom > h1.top + 0.5;
      if (overlap && !el.contains(bar.querySelector("h1")) && !bar.querySelector("h1")!.contains(el)) {
        out.push(`the name overlaps ${label}`);
      }
      // The control is the thing a press at its centre lands on.
      const hit = document.elementFromPoint((r.left + r.right) / 2, (r.top + r.bottom) / 2);
      if (hit && !el.contains(hit) && !hit.contains(el)) out.push(`${label} is covered by ${hit.tagName}`);
    }
    if (bar.scrollWidth > bar.clientWidth + 1) out.push(`the bar scrolls (${bar.scrollWidth} > ${bar.clientWidth})`);
    return { problems: out, controls: controls.length };
  }, width);
}

test.describe("at 1024 with the sidebar open, nothing leaves the bar", () => {
  test.use({ viewport: { width: 1024, height: 768 } });

  // 1024, then a half-snapped 1920 window (960) and a small one (800), where
  // the row must wrap rather than run off the screen.
  for (const width of [1024, 960, 800]) {
    test(`Calendar at ${width}, with every tool up`, async ({ page }) => {
      await page.setViewportSize({ width, height: 768 });
      await setup(page);
      await page.goto("/calendar");
      const bar = page.locator('[data-app-bar="desktop"]');
      await expect(bar.getByRole("heading", { level: 1, name: "Calendar" })).toBeVisible();
      // The sidebar is open, as the member left it.
      await expect(page.locator("aside[data-collapsed]")).toHaveAttribute("data-collapsed", "false");
      // The bar (CAL-UX-2): two menus, the switch and Settings, each with words.
      for (const name of ["Plan my day", "New", "Calendar settings", "Previous", "Next"]) {
        await expect(bar.getByRole("button", { name }), name).toBeVisible();
      }
      await expect(bar.getByRole("button", { name: "Month" })).toBeVisible();
      const fit = await barFits(page, width);
      expect(fit.problems).toEqual([]);
      expect(fit.controls).toBeGreaterThan(5);
    });
  }

  for (const [name, path] of [["My Email", "/email"], ["Projects", "/projects"], ["CRM", "/crm"]] as const) {
    test(name, async ({ page }) => {
      await setup(page);
      await page.goto(path);
      await expect(page.locator('[data-app-bar="desktop"]').getByRole("heading", { level: 1, name })).toBeVisible();
      await page.waitForTimeout(500);
      expect((await barFits(page, 1024)).problems).toEqual([]);
    });
  }
});

/**
 * A long name never splits the left group (round 3). Measured before the
 * fix: Chat with a long conversation at 900px put the rail toggle alone on
 * line 1 and the h1 on line 2, and the member page drew three rows (back
 * arrow / name / Save).
 */
const LONG_CHAT =
  "Supplier follow-up on the March shipment, the customs paperwork, the revised delivery schedule and the second quote from the freight forwarder";
const LONG_MEMBER = "Priyadarshini Venkataraghavan Subramanian-Ramachandran (Firmware and Embedded Systems)";

async function leftGroup(page: Page) {
  return page.locator('[data-app-bar="desktop"]').evaluate((bar) => {
    const group = bar.querySelector("[data-app-bar-name]")!;
    const lead = group.querySelector("button, a")!.getBoundingClientRect();
    const h1 = group.querySelector("h1")!;
    const sub = h1.nextElementSibling as HTMLElement | null;
    const mid = (r: DOMRect) => r.top + r.height / 2;
    return {
      leadMid: mid(lead),
      h1Mid: mid(h1.getBoundingClientRect()),
      h1Cut: h1.scrollWidth > h1.clientWidth + 1,
      subCut: sub ? sub.scrollWidth > sub.clientWidth + 1 : null,
    };
  });
}

for (const width of [900, 1024]) {
  test.describe(`a long name at ${width}`, () => {
    test.use({ viewport: { width, height: 768 } });

    test("Chat: the rail toggle and the name share one row, and the scope line gives way", async ({ page }) => {
      await setup(page, { chatName: LONG_CHAT });
      await page.goto("/chat");
      await expect(page.locator('[data-app-bar="desktop"]').getByRole("heading", { level: 1, name: "Chat" })).toBeVisible();
      await expect(page.getByRole("button", { name: "Hide conversations" })).toBeVisible();
      const g = await leftGroup(page);
      expect(Math.abs(g.leadMid - g.h1Mid), "the toggle and the h1 on one row").toBeLessThan(4);
      expect(g.subCut, "the conversation name truncates").toBe(true);
      expect(g.h1Cut, "the app's name stays whole").toBe(false);
      expect((await barFits(page, width)).problems).toEqual([]);
    });

    test("a member page: the way back and the name share one row, the subtitle gives way first", async ({ page }) => {
      await setup(page, { memberName: LONG_MEMBER });
      await page.goto("/settings/members/priya%40acme.example");
      const bar = page.locator('[data-app-bar="desktop"]');
      await expect(bar.getByRole("heading", { level: 1, name: LONG_MEMBER })).toBeVisible();
      await expect(bar.getByRole("link", { name: "Back to Organisation" })).toBeVisible();
      const g = await leftGroup(page);
      expect(Math.abs(g.leadMid - g.h1Mid), "the back link and the h1 on one row").toBeLessThan(4);
      // The order of giving way: a cut name implies a cut subtitle.
      expect(g.subCut, "the subtitle truncates").toBe(true);
      if (g.h1Cut) expect(g.subCut).toBe(true);
      expect((await barFits(page, width)).problems).toEqual([]);
    });
  });
}
