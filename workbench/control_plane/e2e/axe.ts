import { readFileSync } from "node:fs";
import { join } from "node:path";
import type { Page } from "@playwright/test";

/** The axe-core source, run in the page. `page.evaluate` needs no script tag, so a CSP cannot stop it. */

const AXE = readFileSync(join(__dirname, "..", "node_modules", "axe-core", "axe.min.js"), "utf8");

/** WCAG 2.2 A and AA, and the best practices of landmarks and headings. */
const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"];

/** One line for each fault: the rule, the element and the reason. An empty list is a pass. */
export async function axeFaults(page: Page, off: string[] = []): Promise<string[]> {
  // A fade that is half done reads as faint text. Wait for each animation that has an end.
  await page.evaluate(() =>
    Promise.all(
      document.getAnimations()
        .filter((a) => Number.isFinite(Number(a.effect?.getComputedTiming().endTime)))
        .map((a) => a.finished.catch(() => undefined)),
    ).then(() => undefined),
  );
  await page.evaluate(AXE);
  return page.evaluate(async ({ tags, off: skip }) => {
    const { axe } = window as unknown as { axe: { run: (c: unknown, o: unknown) => Promise<{ violations: { id: string; impact: string; nodes: { target: unknown[]; failureSummary?: string; html: string }[] }[] }> } };
    const { violations } = await axe.run(
      // The overlay of the dev server is not ours.
      { exclude: [["nextjs-portal"]] },
      { runOnly: { type: "tag", values: tags }, rules: Object.fromEntries(skip.map((id) => [id, { enabled: false }])) },
    );
    return violations.flatMap((v) =>
      v.nodes.map((n) => `${v.id} (${v.impact}) ${n.target.join(" ")} | ${n.html.slice(0, 140)} | ${(n.failureSummary ?? "").split("\n").slice(1, 2).join(" ").trim()}`),
    );
  }, { tags: TAGS, off });
}
