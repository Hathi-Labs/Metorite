import { mkdirSync } from "node:fs";

import { expect, test, type Page } from "@playwright/test";

import { accentProperties } from "./visual/harness";

/**
 * Task 6980 — the question block of a task on a phone, 390 px wide.
 *
 * The owner saw a long answer choice run past its pill, the card and the
 * screen, and the page scrolled sideways. In the glass look the shared button
 * never wraps its label (`GLASS_BASE`), so the card must turn the wrap on for
 * its choices. Each check reads real boxes, because a class list proves no
 * layout.
 *
 * 1. Each choice, short or long, stays inside the card and shows its whole
 *    label. A word with no space breaks too.
 * 2. No part of the task detail runs past the screen, in light and in dark.
 * 3. A short choice keeps the height of the touch button.
 *
 * Run it by name. `TASK_QUESTION_OUT=<folder>` also writes the captures:
 *
 *     npx playwright test e2e/task-question-phone.spec.ts --project=chromium
 */

const OUT = process.env.TASK_QUESTION_OUT;
const ME = "you@example.com";
const PHONE = { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, deviceScaleFactor: 2 };

const LONG = "Microsoft: xms_edov is added, and I saw it true in one real sign-in token of our own tenant";
const UNBROKEN = "SIGNIN_LANDING_ENABLED_AND_MICROSOFT_XMS_EDOV_CLAIM_IS_TRUE_ON_AROH";
const SHORT = "Leave the landing off for now";
const LABELS = [LONG, "Yes to the flip, in the order above", SHORT, UNBROKEN];

const STATUSES = [
  { id: "s3", project_id: "p2", name: "In progress", color: "blue", position: 30, category: "in_progress", is_default: true },
];
const TREE = [
  {
    id: "p1", name: "Sign-in and accounts", parent_project_id: null, kind: "project",
    children: [{ id: "p2", name: "Aroh", parent_project_id: "p1", kind: "project", children: [] }],
  },
];
const TASK = {
  id: "t2",
  project_id: "p2",
  root_project_id: "p1",
  task_number: 6733,
  status_id: "s3",
  title: "SGN-1 flip · Turn on SIGNIN_LANDING_ENABLED on Aroh, after the owner reads the report (owner gate)",
  description:
    "**Why:** a new member lands on one page. See https://example.com/a/very/long/path/that/has/no/space/in/it/and/goes/on/for/ever/report.html\n\n- Set `SIGNIN_LANDING_ENABLED_WITH_A_LONG_NAME_THAT_HAS_NO_SPACE_IN_IT=true` on the box.",
  tags: ["sign-in", "owner-gate"],
  assignees: [ME],
  custom_fields: {},
  subtasks: { done: 0, total: 0 },
  blocked_by_count: 0,
  agent_state: "awaiting",
};
const RUN = {
  id: "r1", task_id: "t2", member_email: ME, client_via: "mcp:claude.ai:claude-code",
  status: "awaiting", state: "awaiting", started_at: "2026-12-27T09:58:00Z", ended_at: null,
  external_link: null, last_activity_at: "2026-12-27T10:00:00Z",
};
const QUESTION = {
  id: "a1", seq: 1, type: "elicitation",
  content: { body: "Do you approve the flip of `SIGNIN_LANDING_ENABLED` on Aroh? Set the claim first." },
  signal: "select",
  signal_metadata: {
    options: LABELS.map((label, i) => ({ id: `o${i}`, label, recommended: i === 0 })),
    allow_multiple: false,
  },
  actor: ME, actor_via: "mcp:claude.ai:claude-code", in_reply_to: null, created_at: "2026-12-27T10:00:00Z",
};
const EMPTY = { rows: [], items: [], total: 0, links: [], subtasks: [], children: [], buckets: [] };

async function openTask(page: Page, multi: boolean) {
  const question = { ...QUESTION, signal_metadata: { ...QUESTION.signal_metadata, allow_multiple: multi } };
  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname.replace(/^\/api\//, "");
    if (path === "projects/agent-runs/r1") return route.fulfill({ json: { run: RUN, activities: [question] } });
    if (path === "projects/tasks/t2/agent-runs") return route.fulfill({ json: { rows: [RUN] } });
    if (path === "projects/tasks/t2") return route.fulfill({ json: TASK });
    if (path === "projects/tasks") return route.fulfill({ json: { rows: [TASK], total: 1 } });
    if (path.includes("nodes/p2/statuses")) return route.fulfill({ json: { rows: STATUSES, total: 1 } });
    if (path.includes("projects/tree")) return route.fulfill({ json: { rows: TREE, total: 1 } });
    if (path.includes("auth/me")) return route.fulfill({ json: { email: ME, name: "You" } });
    return route.fulfill({ json: EMPTY });
  });
  await page.goto("/projects?task=t2");
  await expect(page.locator("[data-elicitation-plain]")).toBeVisible({ timeout: 45_000 });
  await expect(page.locator("[data-elicitation-option]")).toHaveCount(LABELS.length);
}

/** Each choice against its card: the box, and the ink of the label itself. */
function choiceBoxes(page: Page) {
  return page.locator("[data-elicitation-plain]").evaluate((card) => {
    const edge = card.getBoundingClientRect();
    return [...card.querySelectorAll<HTMLElement>("[data-elicitation-option]")].map((el) => {
      const range = document.createRange();
      range.selectNodeContents(el);
      const ink = range.getBoundingClientRect();
      const box = el.getBoundingClientRect();
      return {
        label: el.textContent ?? "",
        height: box.height,
        pastCard: Math.max(0, box.right - edge.right, edge.left - box.left),
        inkPastPill: Math.max(0, ink.right - box.right, box.left - ink.left, ink.bottom - box.bottom, box.top - ink.top),
      };
    });
  });
}

/**
 * Each part of the task detail that runs past the screen. An element inside a
 * box that clips or scrolls by design (a cut name, a code block) is no
 * finding, unless that box is the panel's own scroller.
 */
function pastScreen(page: Page) {
  return page.evaluate(() => {
    const card = document.querySelector("[data-elicitation-plain]")!;
    // The outermost ancestor that holds the panel: up to <body>.
    let root: HTMLElement = card as HTMLElement;
    while (root.parentElement && root.parentElement !== document.body) root = root.parentElement;
    const holdsCard = (el: Element) => el.contains(card);
    const out: string[] = [];
    for (const el of root.querySelectorAll<HTMLElement>("*")) {
      const box = el.getBoundingClientRect();
      if (box.width === 0 || box.height === 0 || box.right <= window.innerWidth + 1 || box.left >= window.innerWidth) continue;
      let clipped = false;
      for (let up = el.parentElement; up && !holdsCard(up); up = up.parentElement) {
        if (getComputedStyle(up).overflowX !== "visible") clipped = true;
      }
      if (!clipped) out.push(`${el.tagName.toLowerCase()} "${(el.textContent ?? "").slice(0, 40)}" right ${Math.round(box.right)}`);
    }
    for (let up: HTMLElement | null = card as HTMLElement; up; up = up.parentElement) {
      if (up.scrollWidth > up.clientWidth + 1) out.push(`scrolls sideways: ${up.tagName.toLowerCase()}.${up.className.slice(0, 60)}`);
    }
    return out;
  });
}

test.describe("a question on a phone (task 6980)", () => {
  test.use(PHONE);
  test.setTimeout(120_000);

  for (const multi of [false, true]) {
    test(`${multi ? "many choices" : "one choice"}: each label wraps inside its pill, and nothing runs past the screen`, async ({ page }) => {
      await openTask(page, multi);
      expect(await page.evaluate(() => document.documentElement.dataset.look)).toBe("glass");
      for (const mode of ["dark", "light"] as const) {
        await page.evaluate((light) => document.documentElement.classList.toggle("light", light), mode === "light");
        const boxes = await choiceBoxes(page);
        expect(boxes.map((b) => b.label)).toEqual(LABELS);
        if (OUT && !multi) {
          mkdirSync(OUT, { recursive: true });
          await page.locator("[data-elicitation-plain]").scrollIntoViewIfNeeded();
          await page.screenshot({ path: `${OUT}/question-390-${mode}.png` });
        }
        for (const b of boxes) {
          expect.soft(b.pastCard, `${mode}: "${b.label}" past the card`).toBeLessThanOrEqual(1);
          expect.soft(b.inkPastPill, `${mode}: "${b.label}" past its pill`).toBeLessThanOrEqual(1);
          expect.soft(b.height, `${mode}: "${b.label}" tap height`).toBeGreaterThanOrEqual(39);
        }
        // One line keeps the height of the touch button.
        expect.soft(boxes[2].height).toBeLessThanOrEqual(41);
        expect.soft(await pastScreen(page), mode).toEqual([]);
      }

      // The rest of the detail: the open "Details" row and the description.
      const details = page.locator("[data-agent-run-panel]").getByRole("button", { name: "Details" }).first();
      await details.click();
      await expect(details).toHaveAttribute("aria-expanded", "true");
      const description = page.getByText("a new member lands on one page", { exact: false }).first();
      await expect(description).toBeVisible();
      for (const mode of ["light", "dark"] as const) {
        await page.evaluate((light) => document.documentElement.classList.toggle("light", light), mode === "light");
        expect.soft(await pastScreen(page), `${mode}, Details open`).toEqual([]);
        if (!OUT || multi) continue;
        await details.scrollIntoViewIfNeeded();
        await page.screenshot({ path: `${OUT}/details-390-${mode}.png` });
        await description.evaluate((el) => el.scrollIntoView({ block: "center" }));
        await page.screenshot({ path: `${OUT}/description-390-${mode}.png` });
      }

      if (!OUT || multi) return;
      const shoot = async (name: string, vars: Record<string, string>) => {
        await page.evaluate((v) => Object.entries(v).forEach(([k, x]) => document.documentElement.style.setProperty(k, x)), vars);
        await page.locator("[data-elicitation-plain]").evaluate((el) => el.scrollIntoView({ block: "center" }));
        await page.screenshot({ path: `${OUT}/question-390-${name}.png` });
        await page.evaluate((v) => Object.keys(v).forEach((k) => document.documentElement.style.removeProperty(k)), vars);
      };
      await shoot("compact", { "--ui-scale": "0.875" });
      await shoot("accent", accentProperties("#9333ea"));
    });
  }
});
