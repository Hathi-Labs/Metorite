// A control that refuses says why (owner report, H-178). The size of a button
// comes from the one `Button` in `app/ui/`, so no page can pair two sizes.

import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

const SRC = join(__dirname, "..");

/** The surfaces the owner named, plus the one they are all FOR.
 *
 * ⚠️ `customers/[slug]` carries the "Add AI credits" panel. Every other page
 * here exists so that panel can be used correctly, so leaving it out would
 * fence the journey and not its destination. */
const PAGES = ["ai", "customers"] as const;

function sourcesFor(page: string): [string, string][] {
  // ⚠️ Recursive, because `customers` holds its components one level down in
  // `[slug]/`. A flat read there would find one file and silently fence
  // nothing — the shape of green-but-checking-nothing this suite is about.
  const { readdirSync } = require("node:fs") as typeof import("node:fs");
  const out: [string, string][] = [];
  const walk = (dir: string, prefix: string) => {
    for (const e of readdirSync(dir, { withFileTypes: true })) {
      if (e.isDirectory()) walk(join(dir, e.name), `${prefix}${e.name}/`);
      else if (e.name.endsWith(".tsx"))
        out.push([`${prefix}${e.name}`, readFileSync(join(dir, e.name), "utf8")]);
    }
  };
  walk(join(SRC, "app", page), "");
  return out;
}

describe("a control that refuses says why", () => {
  it("🔴 the tier drawer says what a Save of an empty chain does", () => {
    // The owner emptied a chain to rebuild it, and Save went grey with no
    // word (H-178). An empty chain is a real act: it turns the tier off. So
    // Save stays live, and the drawer says it before the click.
    const src = readFileSync(join(SRC, "app", "ai", "TierDrawer.tsx"), "utf8");
    expect(src).toContain("Save turns this tier off.");
  });

  it("every disabled button on these pages carries a title", () => {
    // A greyed control with no reason reads as broken, not as refusing.
    // `disabled={busy}` alone is exempt: an in-flight spinner explains itself.
    const bare: string[] = [];
    let seen = 0;
    for (const page of PAGES) {
      for (const [name, src] of sourcesFor(page)) {
        const re = /<(?:button|Button)\b((?:[^>"]|"[^"]*"|\{[^}]*\})*?)>/g;
        let m: RegExpExecArray | null;
        while ((m = re.exec(src)) !== null) {
          const attrs = m[1];
          const d = /disabled=\{([^}]*)\}/.exec(attrs);
          if (!d) continue;
          const cond = d[1].trim();
          // ⚠️ An IN-FLIGHT guard is exempt, and only that. A spinner explains
          // itself, so a title there would be noise on every surface. The test
          // is whether anything SURVIVES stripping the busy flags and the
          // operators that join them — `busy !== null || bulkBusy` reduces to
          // nothing and is exempt; `busy || chain.length === 0` does not.
          const residue = cond
            .replace(/\b(ctx\.)?(busy|bulkBusy)\b/g, "")
            .replace(/[!=]==?\s*null/g, "")
            .replace(/[()|!&\s]/g, "");
          if (residue === "") continue;
          seen += 1;
          // A wrapper can carry the reason, as "Test" in the tier drawer does.
          const wrapped = src.slice(Math.max(0, m.index - 160), m.index).includes("data-tip=");
          if (!attrs.includes("title=") && !wrapped) bare.push(`${page}/${name}: ${cond}`);
        }
      }
    }
    expect(bare, `disabled with no reason given:\n  ${bare.join("\n  ")}`).toEqual(
      [],
    );
    // The scan must find controls, or it proves nothing.
    expect(seen).toBeGreaterThan(3);
  });
});
