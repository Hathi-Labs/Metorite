import type { Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

import { formatFindings, lintBlocks, lintSnapshot, type UxFinding, type UxNode, type UxSnapshot } from "./uxRules";

/**
 * The UX lint in a real browser (task 5593, STU-UX-2).
 *
 * `uxRules.ts` holds the rules and runs them on a snapshot. This file makes
 * the snapshot from the live page: it walks the DOM, drops what a member
 * cannot see, and adds the box of each element and a `truncated` flag. Only a
 * layout engine knows those two, and U4 and U5 read them.
 *
 * The rig (`harness.ts`) calls {@link lintCapture} after each capture. The
 * switch is the `UX_LINT` environment variable:
 *
 * - `warn` (the default): print the findings and write them beside the
 *   capture. The run passes.
 * - `fail`: the same, and the run fails when a finding is P0 or P1.
 * - `off`: no lint.
 *
 * Use it on its own as well:
 *
 *     const findings = await lintPage(page);
 *     expect(findings.filter((f) => f.rule === "U1")).toEqual([]);
 */

/** Read the page into a snapshot. Runs inside the browser. */
export async function snapshotPage(page: Page): Promise<UxSnapshot> {
  return page.evaluate(() => {
    type N = { tag: string; attrs: Record<string, string>; children: (N | string)[]; box?: { x: number; y: number; width: number; height: number }; truncated?: boolean; padLeft?: number };
    const visible = (el: Element): boolean => {
      const cs = getComputedStyle(el);
      if (cs.display === "none" || cs.visibility === "hidden" || cs.visibility === "collapse") return false;
      if (el.getAttribute("aria-hidden") === "true") return false;
      const r = el.getBoundingClientRect();
      // A zero box with no overflow is not drawn. `display: contents` has no box and draws its children.
      return cs.display === "contents" || r.width > 0 || r.height > 0;
    };
    const go = (el: Element): N | null => {
      if (!visible(el)) return null;
      const attrs: Record<string, string> = {};
      for (const a of Array.from(el.attributes)) attrs[a.name] = a.value;
      const r = el.getBoundingClientRect();
      const cs = getComputedStyle(el);
      const he = el as HTMLElement;
      const clamp = cs.getPropertyValue("-webkit-line-clamp");
      const truncated =
        (cs.textOverflow === "ellipsis" && he.scrollWidth > he.clientWidth + 1) ||
        (!!clamp && clamp !== "none" && he.scrollHeight > he.clientHeight + 1);
      const node: N = {
        tag: el.tagName.toLowerCase(),
        attrs,
        children: [],
        box: { x: r.x + window.scrollX, y: r.y + window.scrollY, width: r.width, height: r.height },
      };
      if (truncated) node.truncated = true;
      if (/^(input|textarea|select)$/.test(node.tag)) node.padLeft = parseFloat(cs.paddingLeft) || 0;
      for (const c of Array.from(el.childNodes)) {
        if (c.nodeType === Node.TEXT_NODE) {
          const t = c.textContent ?? "";
          if (t.trim()) node.children.push(t);
        } else if (c.nodeType === Node.ELEMENT_NODE) {
          const k = go(c as Element);
          if (k) node.children.push(k);
        }
      }
      return node;
    };
    const body = go(document.body) ?? { tag: "body", attrs: {}, children: [] };
    return { root: body, viewport: { width: window.innerWidth, height: window.innerHeight }, path: window.location.pathname };
  }) as Promise<{ root: UxNode; viewport: { width: number; height: number }; path: string }>;
}

/** Lint the page as it is now. */
export async function lintPage(page: Page): Promise<UxFinding[]> {
  return lintSnapshot(await snapshotPage(page));
}

/** The lint mode from `UX_LINT`: `warn` (default), `fail` or `off`. */
export function uxLintMode(): "warn" | "fail" | "off" {
  const m = (process.env.UX_LINT ?? "warn").toLowerCase();
  return m === "fail" || m === "off" ? m : "warn";
}

/**
 * Lint the page, print the findings, and write them beside the capture as
 * `<name>.ux.txt` and `<name>.ux.json`. Returns the findings. It never throws.
 * The caller decides with {@link failOnFindings}.
 */
export async function lintCapture(page: Page, name: string, out: string): Promise<UxFinding[]> {
  if (uxLintMode() === "off") return [];
  const findings = await lintPage(page);
  const text = formatFindings(name, findings);
  console.log(text);
  fs.mkdirSync(out, { recursive: true });
  fs.writeFileSync(path.join(out, `${name}.ux.txt`), text + "\n");
  fs.writeFileSync(path.join(out, `${name}.ux.json`), JSON.stringify(findings, null, 2) + "\n");
  return findings;
}

/** Throw when `UX_LINT=fail` and a finding is P0 or P1. */
export function failOnFindings(name: string, findings: UxFinding[]): void {
  if (lintBlocks(findings, process.env.UX_LINT)) {
    throw new Error(`${formatFindings(name, findings)}\nUX_LINT=fail: a P0 or P1 finding fails the run. UX_RUBRIC.md has the rules.`);
  }
}
