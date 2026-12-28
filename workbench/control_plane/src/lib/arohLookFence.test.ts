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
 *
 * AROH-11 step 3b (task 6269): the same rule holds for a DIRECT brand check.
 * A check such as `brand().key === "aroh"` or `process.env.NEXT_PUBLIC_BRAND`
 * passes the `arohLook` count above. So the second block counts those too
 * (`DIRECT_ALLOWED`). Each row there was read and judged skin or plumbing on
 * 13 Dec 2026 (task 6269, comment b7697c31). The one fork found, `boxMcpUrl`,
 * was converged by task 6275 (PR 4548), and the box files hold only a default
 * argument now. Mutation: add `if (brand().key === "aroh")` to any other
 * file, and the second block goes red.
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
  // Task 6341 (Ishaan, 2026-12-16): the new onboarding is Aroh only. Each
  // view below has one check, which picks its Aroh arm or the view of before,
  // so a Metorite build draws main's view.
  "components/WelcomeDialog.tsx": {
    uses: 3,
    why: "task 6341: the welcome frame, the Aroh body of the welcome, and one read for the Aroh-only steps of the dialog",
  },
  "components/onboarding/NoMembership.tsx": { uses: 1, why: "task 6341: the Aroh chooser, or the screen of before" },
  "app/signin/SignInForm.tsx": { uses: 1, why: "task 6341: the Aroh sign-in card, or the card of before" },
  "app/signup/SignUpForm.tsx": { uses: 1, why: "task 6341: the Aroh sign-up form, or the form of before" },
  "app/signup/page.tsx": { uses: 2, why: "task 6341: the two acts of the signup-off page, in the frame and on the card, Aroh only" },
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

/**
 * A direct read of the brand, in code: a call of `brand()`, the build variable
 * `NEXT_PUBLIC_BRAND`, a test of a `key` against `"aroh"`, `"metorite"` or `DEFAULT_BRAND` (the old
 * `boxMcpUrl` test was of this last kind), or
 * the `BRAND_ATTRIBUTE` constant. Each of these passes the `arohLook` fence
 * above, and each can switch a screen, a panel, a feature or a flow for one
 * brand. A read of a field of the brand that is passed in (`b.mcp_host`) is
 * not counted: it follows the data and tests no brand.
 */
const DIRECT_BRAND_CHECK = /\bbrand\(\)|\bNEXT_PUBLIC_BRAND\b|\bkey\s*[!=]==?\s*(?:["'](?:aroh|metorite)["']|DEFAULT_BRAND\b)|\bBRAND_ATTRIBUTE\b/g;

/** The direct brand checks in code, not counting a comment or an import line. */
export function directChecksOf(text: string): number {
  const code = stripComments(text).replace(/^\s*import\s[\s\S]*?\sfrom\s*["'][^"']+["'];?/gm, "");
  return (code.match(DIRECT_BRAND_CHECK) ?? []).length;
}

function directCounts(): Record<string, number> {
  const seen: Record<string, number> = {};
  for (const path of sourceFiles(SRC)) {
    const n = directChecksOf(readFileSync(path, "utf-8"));
    if (n > 0) seen[relative(SRC, path).split(sep).join("/")] = n;
  }
  return seen;
}

/**
 * Each file that may read the brand directly, with the number of reads, the
 * class and why. `skin`: the read picks a token, a mark, a photograph, an
 * icon, the product name in text or a file name. `plumbing`: the read is
 * deploy or build plumbing. There is NO `fork` row: a read that switches a
 * screen, a panel, a feature or a flow for one brand is a defect, and it
 * converges to the Metorite code for both brands (task 6217).
 */
const DIRECT_ALLOWED: Record<string, { uses: number; kind: "skin" | "plumbing"; why: string }> = {
  "lib/brand.ts": { uses: 16, kind: "skin", why: "the definition, and the legal links of the sign-in card (task 6341)" },
  "lib/brandIcons.ts": { uses: 1, kind: "skin", why: "the favicon files of the brand; the default brand gets no rewrite" },
  "app/layout.tsx": { uses: 4, kind: "skin", why: "the product name, the description and `data-brand` on <html>" },
  "app/manifest.ts": { uses: 3, kind: "skin", why: "the product name and the description of the web manifest" },
  "components/ProductMark.tsx": { uses: 2, kind: "skin", why: "picks the mark" },
  "components/OrgBrandLockup.tsx": { uses: 2, kind: "skin", why: "picks the lockup (AROH-10c)" },
  "components/onboarding/OnboardingFrame.tsx": { uses: 5, kind: "skin", why: "picks the photographs and the lockup (§8.3)" },
  "lib/shell/RefreshHero.tsx": { uses: 1, kind: "skin", why: "picks the home photograph" },
  "lib/icons.tsx": { uses: 3, kind: "skin", why: "picks the icon pack and the weight (§6)" },
  "lib/brandText.ts": { uses: 3, kind: "skin", why: "the sample company name and the email placeholder" },
  "lib/theme/storage.ts": { uses: 1, kind: "skin", why: "the default colour mode (§3)" },
  "lib/push.ts": { uses: 3, kind: "plumbing", why: "the service worker URL carries `?brand=`, and the title word follows it" },
  "app/integrations/lib/agentKit.ts": { uses: 1, kind: "skin", why: "the brand key in the zip file name" },
  "lib/studio/outsideKit/download.ts": { uses: 1, kind: "skin", why: "the brand key in the zip file name" },
  "app/integrations/lib/box.ts": { uses: 4, kind: "skin", why: "the default argument: the brand of this build (task 6275 converged the fork)" },
  "app/integrations/lib/runAgents.ts": { uses: 2, kind: "skin", why: "the default argument: the brand of this build (task 6831)" },
  "lib/connectBoxScripts.ts": { uses: 2, kind: "skin", why: "the default argument: the brand of this build (task 6275)" },
  "lib/foremanInstallFiles.ts": { uses: 2, kind: "skin", why: "the default argument: the brand of this build. A brand with another MCP address gets 404 (task 6829)" },
  "app/integrations/lib/connectorPairing.ts": { uses: 1, kind: "skin", why: "the default argument: the brand of this build" },
  "lib/compileArtifact.ts": { uses: 1, kind: "plumbing", why: "sets the variable to an empty string in an artifact bundle" },
  "lib/studio/frameBuild.ts": { uses: 1, kind: "plumbing", why: "sets the variable to an empty string in an artifact bundle" },
};

describe("a direct brand check is held to an allow-list (AROH-11 step 3b, task 6269)", () => {
  it("is used only in the allowed files, and as many times as the list says", () => {
    const expected = Object.fromEntries(Object.entries(DIRECT_ALLOWED).map(([f, v]) => [f, v.uses]));
    expect(directCounts()).toEqual(expected);
  });

  it("lists no fork: each row is skin or plumbing, and says why", () => {
    for (const [file, row] of Object.entries(DIRECT_ALLOWED)) {
      expect(["skin", "plumbing"], file).toContain(row.kind);
      expect(row.why.length, file).toBeGreaterThan(10);
    }
  });

  it("counts a check, and never a word in a comment, a field read or the import line", () => {
    expect(directChecksOf('const a = brand().key === "aroh";')).toBe(2);
    expect(directChecksOf('const b = process.env.NEXT_PUBLIC_BRAND === "aroh";')).toBe(1);
    expect(directChecksOf('if (key === "metorite") return 1;')).toBe(1);
    expect(directChecksOf("const c = BRAND_ATTRIBUTE;")).toBe(1);
    expect(directChecksOf('import { brand } from "@/lib/brand";\nconst d = b.mcp_host;')).toBe(0);
    expect(directChecksOf('// brand().key === "aroh"\n/* NEXT_PUBLIC_BRAND */\nconst e = 1;')).toBe(0);
    expect(directChecksOf("return b.key === DEFAULT_BRAND && b.app_host ? MCP_URL : null;")).toBe(1);
    expect(directChecksOf('const f = publisher === "aroh";')).toBe(0);
  });
});
