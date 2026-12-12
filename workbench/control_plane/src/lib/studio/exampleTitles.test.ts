// @vitest-environment node
/**
 * Task 5761 fence. The app examples teach Mira by example, and she copies them. An example that draws the same words as
 * the AppShell page label and as a PageHeader title fails the layout lint ("repeated heading") on every page.
 *
 * This is a SOURCE-LEVEL test, not a render. A render of each example needs a door, a sample store and the frame
 * compile, and the lint reads real layout, which node has not. The words are what repeats, and the words are in the
 * source: the labels of the AppShell `nav` and the `title` of each `<PageHeader`. Mutation: rename a PageHeader title
 * to its nav label -> red.
 */
import { readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

const EXAMPLES = path.resolve(__dirname, "../../../../../packages/acb_playbook/acb_playbook/studio_examples");
/** Task 5554: the reference apps of the template registry are examples too. */
const TEMPLATES = path.resolve(__dirname, "../../../../../packages/acb_common/acb_common/studio_templates");

function screens(dir: string): string[] {
  const out: string[] = [];
  for (const name of readdirSync(dir)) {
    const full = path.join(dir, name);
    if (statSync(full).isDirectory()) out.push(...screens(full));
    else if (full.split(path.sep).join("/").includes("/screens/") && full.endsWith(".tsx")) out.push(full);
  }
  return out;
}

/** The nav labels of each AppShell and the literal titles of each PageHeader in a source text. */
export function titlesOf(src: string): { nav: string[]; headers: string[]; shell: string[] } {
  const nav: string[] = [];
  for (const m of src.matchAll(/nav=\{\[([\s\S]*?)\]\}/g)) for (const l of m[1].matchAll(/label:\s*"([^"]+)"/g)) nav.push(l[1]);
  const headers = [...src.matchAll(/<PageHeader\s+title="([^"]+)"/g)].map((m) => m[1]);
  const shell = [...src.matchAll(/<AppShell[\s\S]*?\stitle="([^"]+)"/g)].map((m) => m[1]);
  return { nav, headers, shell };
}

const same = (a: string, b: string) => a.trim().toLowerCase() === b.trim().toLowerCase();

/** The pairs that draw one heading twice. A shell title that equals a label is left out by the kit, so it is not a fault. */
export function repeats(src: string): string[] {
  const t = titlesOf(src);
  const bad: string[] = [];
  for (const h of t.headers) {
    if (t.nav.some((n) => same(n, h))) bad.push(`PageHeader "${h}" repeats the AppShell page label`);
  }
  const seen = new Set<string>();
  for (const h of t.headers) {
    if (seen.has(h.toLowerCase())) bad.push(`PageHeader "${h}" appears twice`);
    seen.add(h.toLowerCase());
  }
  return bad;
}

describe("the app examples show each title once (task 5761)", () => {
  const files = [...screens(EXAMPLES), ...screens(TEMPLATES)];

  it("finds the example screens and the screens of the reference apps", () => {
    expect(files.length).toBeGreaterThanOrEqual(2);
    expect(screens(TEMPLATES).length).toBeGreaterThanOrEqual(2);
  });

  for (const f of files) {
    const root = f.startsWith(TEMPLATES) ? TEMPLATES : EXAMPLES;
    it(`${path.relative(root, f).split(path.sep).join("/")} repeats no page label as a PageHeader`, () => {
      expect(repeats(readFileSync(f, "utf8"))).toEqual([]);
    });
  }

  it("the check itself names the old purchase-requests text", () => {
    const old = `<AppShell nav={[{ id: "r", label: "Requests" }, { id: "o", label: "Overview" }]}><PageHeader title="Requests" /><PageHeader title="Overview" /></AppShell>`;
    expect(repeats(old)).toEqual([
      'PageHeader "Requests" repeats the AppShell page label',
      'PageHeader "Overview" repeats the AppShell page label',
    ]);
  });
});
