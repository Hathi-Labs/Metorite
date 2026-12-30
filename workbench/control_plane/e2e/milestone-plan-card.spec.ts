import { expect, test, type Page } from "@playwright/test";

/**
 * The plan card of Mira (WS-39 EM-5, `project_management_app.md` §13.10.7,
 * rules 4 to 6). In a real browser, on the stub harness of
 * `task-edit-card.spec.ts`: no model and no server run. The stub sends ONE
 * `propose_plan` card with the form that `plan_edit_card.py` builds. It records
 * each answer, and after an answer it closes the card and offers Undo.
 */

const REQ = "b".repeat(32);
const PLAN = "99999999-2222-4333-8444-555555555555";
/** The receipt of `milestones._receipt` for a saved plan. */
const DONE = `Done. «Online booking works» has 2 tasks.\n  plan_id: ${PLAN}`;
const own = { owner: "", after: [] as string[], description: "" };
const LONG = `The form asks for the name, the date and the number of guests.\n${"It checks each field before it sends. ".repeat(20)}\nTHE LAST LINE.`;
const FORM = {
  kind: "plan", project: "Website", contract: true,
  milestones: [
    {
      key: "m1", name: "Online booking works", date: "2027-02-20", outcome: "Guests book a table online.",
      checks: ["A guest books a table on a phone"], fixed: false,
      tasks: [
        { key: "a", title: "Build the form", fixed: false, facts: "Asha · due 3 Feb", ...own, owner: "asha@acme.test", description: LONG },
        { key: "old", title: "Fix the old form", fixed: true, facts: "#214 · already here", ...own },
      ],
    },
    { key: "m2", name: "Launch", date: "", outcome: "", checks: [], fixed: true,
      tasks: [{ key: "b", title: "Send the mail", fixed: false, facts: "", ...own, after: ["a"] }] },
  ],
  tasks: [{ key: "c", title: "Tidy up the images", fixed: false, facts: "Dan", ...own, owner: "dan@acme.test" }],
};
const CONTEXT = [
  "project: «Website»",
  "milestone 1: «Online booking works» · by 2027-02-20",
  "joins the project: «dan@acme.test»",
  "capacity: «Asha has 12 hours of work and 10 hours free.»",
].join("\n");

declare global {
  interface Window { __planAnswers: string[]; __planCalls: { url: string; body: string }[] }
}

async function open(page: Page, width = 1440, light = false, result = DONE) {
  await page.setViewportSize({ width, height: 900 });
  await page.addInitScript(({ form, req, plan, context, light, result }) => {
    window.localStorage.clear();
    if (light) window.localStorage.setItem("theme", "light");
    window.__planAnswers = [];
    window.__planCalls = [];
    const enc = new TextEncoder();
    const json = (body: unknown, status = 200) =>
      new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
    let ctl: ReadableStreamDefaultController<Uint8Array>;
    const send = (e: unknown) => ctl.enqueue(enc.encode(`data: ${JSON.stringify(e)}\n\n`));
    const orig = window.fetch.bind(window);
    window.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      const method = (init?.method ?? "GET").toUpperCase();
      if (url.includes("/api/projects/plan/undo")) {
        window.__planCalls.push({ url, body: String(init?.body ?? "") });
        return json({ undone: true, archived: [], kept: [] });
      }
      if (url.includes("/api/agent/cancel")) return json({ cancelled: true });
      if (url.includes("/api/agent/respond-input")) {
        const { answer } = JSON.parse(String(init?.body ?? "{}"));
        window.__planAnswers.push(answer);
        if (String(answer).startsWith("APPROVE")) {
          send({ type: "custom", name: "confirmation_resolved", value: { request_id: req, approved: true } });
          send({ type: "custom", name: "confirmation_undo", value: { request_id: req, kind: "plan", id: plan } });
          send({ type: "tool_end", id: "t-1", name: "propose_plan", success: true, result });
          if (result.startsWith("Done."))
            send({ type: "delta", messageId: "m-1", content: "Done. Online booking works has 2 tasks. [Open the plan](/projects?project=11111111-2222-4333-8444-555555555555&view=plan)" });
        }
        return json({ ok: true });
      }
      if (url.includes("/api/chat/active-sessions")) return json([]);
      if (url.includes("/api/auth/me")) {
        return json({
          email: "jane@acme.test", user_id: "jane", authenticated: true, is_active: true,
          organization: { id: "00000000-0000-0000-0000-0000000000e2", slug: "e2e" },
          roles: ["owner"], legacy_role: "executive", features: ["chat", "projects"],
          features_denied: [], agents: ["orchestrator"], permissions: ["*"],
          capabilities: [], denied: [], is_admin: true,
        });
      }
      if (url.includes("/api/health")) return json({ gateway: "up", build: "e2e" });
      if (url.includes("/api/chat/sessions")) {
        if (url.includes("/room")) return json({ detail: "not a room" }, 404);
        return method === "GET" ? json([]) : json({ ok: true, saved: 1, unchanged: [] });
      }
      if (url.includes("/api/agent/chat")) {
        if (JSON.parse(String(init?.body ?? "{}")).reconnect) return json({}, 404);
        const stream = new ReadableStream<Uint8Array>({
          start(c) {
            ctl = c;
            send({ type: "message_start", messageId: "m-1" });
            send({ type: "tool_start", id: "t-1", name: "propose_plan", args: {} });
            send({ type: "custom", name: "confirmation_requested", value: {
              title: "Save this plan?", detail: "1 new milestone, 3 new tasks in «Website»",
              context, fenced: true, request_id: req, edit: form,
            } });
          },
        });
        return new Response(stream, { status: 200, headers: { "content-type": "text/event-stream" } });
      }
      return orig(input, init);
    };
  }, { form: FORM, req: REQ, plan: PLAN, context: CONTEXT, light, result });
  await page.route("**/api/agent/list", (r) => r.fulfill({ json: [] }));
  await page.route("**/api/models/all", (r) => r.fulfill({ json: { models: [], source: "mock" } }));
  await page.route(/.*\/api\/integrations\/status.*/, (r) => r.fulfill({ json: [] }));
  await page.route("**/api/memory/**", (r) => r.fulfill({ json: [] }));
  await page.goto("/chat");
  const picker = page.getByText("New session", { exact: true });
  const box = page.getByRole("textbox", { name: /^Message / });
  await expect(picker.or(box)).toBeVisible({ timeout: 60_000 });
  if (await picker.isVisible()) {
    await page.getByRole("button", { name: /General-purpose AI company brain/i }).click();
  }
  await expect(box).toBeEnabled({ timeout: 30_000 });
  await box.fill("Plan the online booking.");
  await page.getByRole("button", { name: "Send", exact: true }).click();
  await expect(page.locator("[data-plan-edit-card]")).toBeVisible({ timeout: 15_000 });
}

const answers = (page: Page) => page.evaluate(() => window.__planAnswers);
const press = async (page: Page) => {
  // The card arms again after a mount (`ARM_MS`).
  await page.waitForTimeout(600);
  await page.getByRole("button", { name: "Create all" }).click();
  await expect.poll(async () => (await answers(page)).length).toBe(1);
  return (await answers(page))[0];
};

test.describe("the plan card of Mira on a phone with touch", () => {
  test.describe.configure({ timeout: 120_000 });
  test.use({ hasTouch: true, isMobile: true });

  // The touch size is that of the shared Button (`pointer-coarse`, 40 px). A
  // browser can measure 39.99997, so half a pixel is allowed.
  test("each row button has the shared touch size", async ({ page }) => {
    await open(page, 390, true);
    for (const b of await page.locator("[data-plan-edit-card] button[aria-label^='Remove']").all()) {
      const box = (await b.boundingBox())!;
      expect(Math.min(box.width, box.height), (await b.getAttribute("aria-label"))!).toBeGreaterThanOrEqual(39.5);
    }
  });
});

// The heading and the text of each receipt that did not save the whole plan.
// The first text is that of `milestones.py`.
const RECEIPTS = [
  {
    name: "lost", heading: "The plan may have been created", line: "Open the plan to check before you try again.",
    result: `unknown: row 1 the plan for «Website» may or may not be saved.\nstopped: Metorite did not confirm the save.\n  link: /projects?project=${PLAN}&view=plan\nCall get_plan with project_id ${PLAN} before you try again.`,
  },
  {
    name: "stopped", heading: "Plan created — stopped part way", line: "task 5 of 7 was refused",
    result: `Created project «Website».\n  project_id: ${PLAN}\nstopped: task 5 of 7 was refused.`,
  },
  {
    name: "refused", heading: "Not done", line: "Nothing was saved.",
    result: "«Website» is archived now. Restore it first, and then ask again. Nothing was saved.",
  },
];

test.describe("the receipt of a plan that was not saved whole", () => {
  test.describe.configure({ timeout: 120_000 });

  for (const { name, heading, line, result } of RECEIPTS) {
    for (const width of [390, 1440]) {
      for (const light of [true, false]) {
        // The title truncates, so its box is narrower than its text when it is cut.
        test(`${name}: the heading is whole at ${width} px, ${light ? "light" : "dark"}`, async ({ page }) => {
          await open(page, width, light, result);
          await press(page);
          const title = page.locator("[data-rollup-title] > span").filter({ hasText: heading });
          await expect(title).toBeVisible();
          expect(await title.evaluate((e) => e.scrollWidth - e.clientWidth)).toBeLessThanOrEqual(0);
          await expect(page.getByText(line)).toBeVisible();
          // A long title has its line under it, never beside it.
          await expect(page.locator("[data-rollup-aside]")).toHaveCount(name === "refused" ? 1 : 0);
          await expect(page.getByText("get_plan")).toHaveCount(0);
          if (name === "lost") {
            await expect(page.locator(`a[href="/projects?project=${PLAN}&view=plan"]`).first()).toHaveText("Open the plan");
          }
          expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
          if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/${name}-${width}-${light ? "light" : "dark"}.png` });
        });
      }
    }
  }
});

test.describe("the plan card of Mira", () => {
  test.describe.configure({ timeout: 120_000 });

  test("an edit of a name, a date and the tasks is what Create all sends", async ({ page }) => {
    await open(page);
    // The form folds by milestone, and work that exists has no field.
    await expect(page.locator("[data-plan-milestone]")).toHaveCount(2);
    await expect(page.getByText("Fix the old form")).toBeVisible();
    await expect(page.locator('input[value="Fix the old form"]')).toHaveCount(0);
    await expect(page.getByText(/dan@acme\.test/)).toBeVisible();

    const first = page.getByRole("group", { name: "Milestone 1" });
    await first.getByLabel("Milestone", { exact: true }).fill("Booking is live");
    await first.getByLabel("Date (optional)").fill("2027-03-01");
    await first.getByRole("button", { name: "Add a task" }).click();
    // The new row has the focus, and Enter presses nothing.
    await page.keyboard.type("Tell the customers");
    await page.keyboard.press("Enter");
    expect(await answers(page)).toHaveLength(0);
    await page.getByRole("button", { name: "Remove milestone 2 and its tasks from the plan" }).click();

    const said = await press(page);
    expect(JSON.parse(said.slice("APPROVE ".length))).toEqual({ edit: {
      kind: "plan",
      milestones: [{
        key: "m1", name: "Booking is live", date: "2027-03-01", outcome: "Guests book a table online.",
        checks: ["A guest books a table on a phone"],
        tasks: [{ key: "a", title: "Build the form" }, { key: "old", title: "Fix the old form" }, { key: "", title: "Tell the customers" }],
      }],
      tasks: [{ key: "c", title: "Tidy up the images" }],
    } });
  });

  test("the card says where it writes, shows a whole description, and follows a removed row", async ({ page }) => {
    await open(page);
    await expect(page.locator("[data-plan-project]")).toHaveText("In Website");
    await expect(page.locator("[data-plan-project]")).toBeVisible();
    // Under the title, and above the plan.
    const y = async (what: string) => (await page.locator(what).first().boundingBox())!.y;
    expect(await y("[data-plan-project]")).toBeLessThan(await y("[data-plan-milestone]"));
    // The description folds, and Show all opens each word of it.
    await page.getByRole("button", { name: "Show all" }).click();
    await expect(page.getByRole("button", { name: "Show less" })).toBeVisible();
    await expect(page.locator("[data-plan-description]")).toContainText("THE LAST LINE.");
    const [text, box] = await page.locator("[data-plan-description]").evaluate((el) => [
      el.getBoundingClientRect().bottom, el.parentElement!.getBoundingClientRect().bottom]);
    expect(text).toBeLessThanOrEqual(box + 1);

    await expect(page.getByText("waits for Build the form")).toBeVisible();
    await expect(page.getByText(/12 hours of work/)).toBeVisible();
    await page.getByRole("group", { name: "Milestone 1" }).getByRole("button", { name: "Remove task 1" }).click();
    await page.getByRole("group", { name: "Other tasks" }).getByRole("button", { name: "Remove task 1" }).click();
    await expect(page.getByText(/waits for/)).toHaveCount(0);
    await expect(page.getByText(/12 hours of work/)).toHaveCount(0);
    await expect(page.getByText(/dan@acme\.test/)).toHaveCount(0);
    await expect(page.locator("[data-plan-checks-gone]")).toBeVisible();
  });

  test("a card that nobody changed sends the plain APPROVE, and Undo calls the plan door once", async ({ page }) => {
    await open(page);
    expect(await press(page)).toBe("APPROVE");
    await expect(page.getByRole("link", { name: "Open the plan" })).toHaveAttribute("href", /[?]project=[0-9a-f-]+&view=plan$/);
    await page.getByRole("button", { name: "Undo" }).click();
    await expect.poll(() => page.evaluate(() => window.__planCalls.length)).toBe(1);
    const [call] = await page.evaluate(() => window.__planCalls);
    expect(JSON.parse(call.body)).toEqual({ plan_id: PLAN });
    await expect(page.getByRole("button", { name: "Undo" })).toHaveCount(0);
  });

  test("a remove never drops the focus", async ({ page }) => {
    await open(page);
    const now = () => page.evaluate(() => document.activeElement?.getAttribute("aria-label") ?? document.activeElement?.textContent ?? document.activeElement?.tagName);
    const first = page.getByRole("group", { name: "Milestone 1" });
    // The last row of two, then the only row of a list.
    await first.getByRole("button", { name: "Remove task 2" }).press("Enter");
    await expect.poll(now).toBe("Remove task 1");
    await first.getByRole("button", { name: "Remove task 1" }).press("Enter");
    await expect.poll(now).toBe("Add a task");
    // The milestone before the last one, so the next one takes its place.
    await page.getByRole("button", { name: "Remove milestone 1 and its tasks from the plan" }).press("Enter");
    await expect(page.locator("[data-plan-milestone]")).toHaveCount(1);
    await expect.poll(() => page.evaluate(() => !!document.activeElement?.closest("[data-plan-milestone]"))).toBe(true);
  });

  test("an empty name holds Create all, with the reason beside it", async ({ page }) => {
    await open(page);
    await page.getByRole("group", { name: "Milestone 1" }).getByLabel("Milestone", { exact: true }).fill("");
    await expect(page.locator("[data-confirmation-hint]")).toContainText("Give the milestone a name.");
    await expect(page.getByRole("button", { name: "Create all" })).toBeDisabled();
  });

  test("the card fits a phone, in light mode", async ({ page }) => {
    await open(page, 390, true);
    await expect(page.locator("html")).toHaveClass(/light/);
    const card = await page.locator("[data-confirmation-card]").boundingBox();
    expect(card!.x).toBeGreaterThanOrEqual(0);
    expect(card!.x + card!.width).toBeLessThanOrEqual(390);
  });
});
