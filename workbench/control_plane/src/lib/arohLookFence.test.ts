/**
 * AROH-11 step 3 (task 6268, epic 6217): Aroh is Metorite with a skin.
 *
 * `arohLook()` may change only the skin: the tokens, the colour mode, the
 * logo and lockup, the icons, the photographs and the pill buttons
 * (`project-docs/specs/aroh_look.md` §1 and §8). It never switches a screen,
 * a panel, a feature or a flow. This fence counts each use of `arohLook` in
 * the source, with comments removed and test files left out, and holds the
 * counts equal to `ALLOWED`.
 *
 * A new use fails here. Before you add a row: show that the use is skin only,
 * cite the section of `aroh_look.md` that allows it, and get Ishaan's Approve
 * on the task. A fork goes to the Metorite code for both brands instead.
 */
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative, sep } from "node:path";
import { describe, expect, it } from "vitest";

const SRC = join(__dirname, "..");

/** Each file that may use `arohLook`, with the number of uses, and why. */
const ALLOWED: Record<string, { uses: number; why: string }> = {
  "lib/brand.ts": { uses: 1, why: "the definition" },
  "components/Sidebar.tsx": { uses: 3, why: "the Aroh tone of the open row (§8.1)" },
  "components/onboarding/ForcedLight.tsx": { uses: 1, why: "the colour mode of onboarding (§8.3)" },
  "lib/designRefresh.ts": { uses: 1, why: "the colour mode of onboarding (§8.3)" },
  "lib/theme/storage.ts": { uses: 1, why: "the default colour mode of the brand (§3)" },
  "components/onboarding/OnboardingAct.tsx": { uses: 1, why: "the pill buttons of onboarding (§8.3)" },
};

function sourceFiles(dir: string): string[] {
  const out: string[] = [];
  for (const name of readdirSync(dir)) {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) {
      out.push(...sourceFiles(path));
    } else if (/\.(ts|tsx)$/.test(name) && !/\.(test|spec)\.(ts|tsx)$/.test(name)) {
      out.push(path);
    }
  }
  return out;
}

/** The source with its comments removed, so a word in a comment never counts. */
export function stripComments(text: string): string {
  return text.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:"'`\\])\/\/.*$/gm, "$1");
}

/** The uses of `arohLook` in code, not counting the line that imports it. */
export function usesOf(text: string): number {
  // An import statement can span lines, so remove each one whole.
  const code = stripComments(text).replace(/^\s*import\s[\s\S]*?\sfrom\s*["'][^"']+["'];?/gm, "");
  return (code.match(/\barohLook\b/g) ?? []).length;
}

function counts(): Record<string, number> {
  const seen: Record<string, number> = {};
  for (const path of sourceFiles(SRC)) {
    const n = usesOf(readFileSync(path, "utf-8"));
    if (n > 0) seen[relative(SRC, path).split(sep).join("/")] = n;
  }
  return seen;
}

describe("arohLook() is skin only (AROH-11, aroh_look.md §1)", () => {
  it("is used only in the allowed files, and as many times as the list says", () => {
    const expected = Object.fromEntries(Object.entries(ALLOWED).map(([f, v]) => [f, v.uses]));
    expect(counts()).toEqual(expected);
  });

  it("is never imported under another name", () => {
    const renamed = sourceFiles(SRC).filter((path) =>
      /\barohLook\s+as\s+\w+/.test(stripComments(readFileSync(path, "utf-8"))),
    );
    expect(renamed).toEqual([]);
  });

  it("counts a call, and never a word in a comment or the import line", () => {
    expect(usesOf('import { arohLook } from "@/lib/brand";\nconst a = arohLook();')).toBe(1);
    expect(usesOf("// arohLook() here\n/* arohLook() */\nconst b = 1;")).toBe(0);
    expect(usesOf("const c = arohLook() && arohLook(brand());")).toBe(2);
    expect(usesOf("const pick = arohLook;")).toBe(1);
    expect(usesOf('import {\n  arohLook,\n  brand,\n} from "@/lib/brand";\nconst d = arohLook();')).toBe(1);
  });
});
