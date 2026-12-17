/**
 * AROH-10i (task 6129): the Aroh look shows no em dash in a visible string,
 * and a Metorite build keeps every string as it was.
 *
 * The scan reads each source file of the app with the TypeScript parser, so a
 * comment may hold a dash and code may not. Each JSX text and each string
 * with an em dash must go through `<Plain>`, `plain()` or `DASH`.
 */
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";
import ts from "typescript";
import { afterEach, describe, expect, it, vi } from "vitest";

const EM = "—";
const SRC = fileURLToPath(new URL("..", import.meta.url));

async function plainFor(raw: string) {
  vi.resetModules();
  vi.stubEnv("NEXT_PUBLIC_BRAND", raw);
  return import("@/lib/plain");
}

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("plain()", () => {
  it("keeps every Metorite string as it was", async () => {
    for (const raw of ["", "metorite"]) {
      const { plain, DASH } = await plainFor(raw);
      expect(plain(`Out of credit ${EM} top up.`)).toBe(`Out of credit ${EM} top up.`);
      expect(DASH).toBe(EM);
    }
  });

  it("takes every em dash out in an Aroh build", async () => {
    const { plain, DASH } = await plainFor("aroh");
    expect(plain(`Out of credit ${EM} top up.`)).toBe("Out of credit, top up.");
    expect(plain(`nobody ${EM} including us ${EM} can`)).toBe("nobody, including us, can");
    expect(plain(`The whole business ${EM}`)).toBe("The whole business:");
    expect(plain(`air ${EM} `)).toBe("air, ");
    expect(plain(`a${EM}b`)).toBe("a, b");
    expect(plain(EM)).toBe("–");
    expect(plain(`\n  ${EM}\n`)).not.toContain(EM);
    expect(DASH).toBe("–");
  });
});

function sources(dir: string): string[] {
  const out: string[] = [];
  for (const name of readdirSync(dir)) {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) out.push(...sources(path));
    else if (/\.tsx?$/.test(name) && !/\.test\.tsx?$/.test(name)) out.push(path);
  }
  return out;
}

/** Each em dash in code (not in a comment) that does not go through the helper. */
function bareDashes(path: string, text = readFileSync(path, "utf8")): string[] {
  const tsx = path.endsWith("x");
  const sf = ts.createSourceFile(path, text, ts.ScriptTarget.Latest, true, tsx ? ts.ScriptKind.TSX : ts.ScriptKind.TS);
  const K = ts.SyntaxKind;
  const hits: string[] = [];
  const inPlainCall = (n: ts.Node) => {
    for (let p = n.parent; p; p = p.parent) {
      if (ts.isCallExpression(p) && p.expression.getText(sf) === "plain") return true;
    }
    return false;
  };
  const inPlainTag = (n: ts.Node) =>
    ts.isJsxElement(n.parent) && n.parent.openingElement.tagName.getText(sf) === "Plain" && n.parent.children.length === 1;
  const visit = (n: ts.Node) => {
    const k = n.kind;
    const literal =
      k === K.StringLiteral || k === K.NoSubstitutionTemplateLiteral || k === K.TemplateHead ||
      k === K.TemplateMiddle || k === K.TemplateTail;
    if ((literal || k === K.JsxText) && n.getText(sf).includes(EM)) {
      const ok = k === K.JsxText ? inPlainTag(n) : inPlainCall(n);
      if (!ok) {
        const line = sf.getLineAndCharacterOfPosition(n.getStart(sf)).line + 1;
        hits.push(`${relative(SRC, path)}:${line}`);
      }
    }
    ts.forEachChild(n, visit);
  };
  visit(sf);
  return hits;
}

describe("the em dash fence (AROH-10i)", () => {
  const files = sources(SRC);
  const own = new Set(["lib/plain.ts", "app/Plain.tsx"].map((f) => join(SRC, f)));

  it("reads the whole app", () => {
    expect(files.length).toBeGreaterThan(100);
  });

  it("routes each em dash of a JSX text or a string through the helper", () => {
    const hits = files.filter((f) => !own.has(f)).flatMap((f) => bareDashes(f));
    expect(hits).toEqual([]);
  });

  it("finds a dash that skips the helper, so the scan is live", () => {
    const probe = join(SRC, "app", "Probe.tsx");
    const bare = [
      `const a = "one ${EM} two";`,
      `const b = \`x \${a} ${EM} y\`;`,
      `const c = <p>one ${EM} two</p>;`,
      `const d = <p title="one ${EM} two" />;`,
      `const e = <p><Plain>one ${EM} two</Plain> and ${EM}</p>;`,
    ];
    expect(bareDashes(probe, bare.join("\n"))).toHaveLength(5);
    const routed = [
      `const a = plain("one ${EM} two" + " three");`,
      `const c = <p><Plain>one ${EM} two</Plain></p>;`,
      `// A comment ${EM} may hold one.`,
    ];
    expect(bareDashes(probe, routed.join("\n"))).toEqual([]);
  });
});
