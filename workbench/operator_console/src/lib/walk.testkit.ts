// Shared by the fences that read the source tree. Tests only: no app file
// imports it (`writes.test.ts` checks that).
import { existsSync, readFileSync, readdirSync } from "node:fs";
import { dirname, join, relative, resolve, sep } from "node:path";

import ts from "typescript";

export const SRC = resolve(__dirname, "..");
export const rel = (p: string): string => relative(SRC, p).split(sep).join("/");
export const files = (dir: string, ext: RegExp): string[] =>
  (readdirSync(join(SRC, dir), { recursive: true }) as string[])
    .map((f) => join(SRC, dir, f))
    .filter((f) => ext.test(f) && !/\.test\.tsx?$|\.testkit\.ts$/.test(f));

/** Source with no comment, so a fence never matches its own prose. */
export const code = (path: string): string =>
  readFileSync(path, "utf8")
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/(^|[\s;{(,])\/\/.*$/gm, "$1");

function target(from: string, spec: string): string | null {
  const base = spec.startsWith("@/") ? join(SRC, spec.slice(2)) : spec.startsWith(".") ? resolve(dirname(from), spec) : null;
  if (!base) return null;
  return [base, `${base}.ts`, `${base}.tsx`, join(base, "index.ts"), join(base, "index.tsx")].find((p) => /\.tsx?$/.test(p) && existsSync(p)) ?? null;
}

type Decl = { text: string; uses: Set<string> };
type Mod = {
  decls: Map<string, Decl>;
  /** exported name → a local name, or a name of another module */
  exports: Map<string, { local?: string; from?: string; name?: string }>;
  imports: Map<string, { from: string; name: string }>;
  stars: string[];
};

const mods = new Map<string, Mod>();
const has = (n: ts.Node, k: ts.SyntaxKind) =>
  ts.canHaveModifiers(n) && (ts.getModifiers(n) ?? []).some((m) => m.kind === k);

/** Read one file as its top-level declarations, and what each one uses. */
function read(path: string): Mod {
  const known = mods.get(path);
  if (known) return known;
  const mod: Mod = { decls: new Map(), exports: new Map(), imports: new Map(), stars: [] };
  mods.set(path, mod);
  const sf = ts.createSourceFile(path, code(path), ts.ScriptTarget.Latest, true, path.endsWith("x") ? ts.ScriptKind.TSX : ts.ScriptKind.TS);
  const to = (spec: ts.Expression) => (ts.isStringLiteral(spec) ? target(path, spec.text) : null);
  const uses = (n: ts.Node): Set<string> => {
    const out = new Set<string>();
    const walk = (c: ts.Node) => {
      // A type mounts nothing.
      if (ts.isTypeNode(c) || ts.isInterfaceDeclaration(c)) return;
      if (ts.isIdentifier(c)) out.add(c.text);
      if (ts.isCallExpression(c) && c.expression.kind === ts.SyntaxKind.ImportKeyword) {
        const t = to(c.arguments[0]);
        if (t) {
          const name = `import:${t}`;
          mod.imports.set(name, { from: t, name: "*" });
          out.add(name);
        }
      }
      ts.forEachChild(c, walk);
    };
    ts.forEachChild(n, walk);
    return out;
  };
  const add = (name: string, n: ts.Node) => mod.decls.set(name, { text: n.getText(sf), uses: uses(n) });
  for (const st of sf.statements) {
    if (ts.isImportDeclaration(st)) {
      const from = to(st.moduleSpecifier);
      const c = st.importClause;
      if (!from || !c || c.isTypeOnly) continue;
      if (c.name) mod.imports.set(c.name.text, { from, name: "default" });
      const b = c.namedBindings;
      if (b && ts.isNamespaceImport(b)) mod.imports.set(b.name.text, { from, name: "*" });
      if (b && ts.isNamedImports(b))
        for (const e of b.elements)
          if (!e.isTypeOnly) mod.imports.set(e.name.text, { from, name: (e.propertyName ?? e.name).text });
    } else if (ts.isExportDeclaration(st)) {
      const from = st.moduleSpecifier ? to(st.moduleSpecifier) : null;
      if (st.exportClause && ts.isNamedExports(st.exportClause))
        for (const e of st.exportClause.elements) {
          const name = (e.propertyName ?? e.name).text;
          mod.exports.set(e.name.text, from ? { from, name } : { local: name });
        }
      else if (from) mod.stars.push(from);
    } else if (ts.isExportAssignment(st)) {
      add("default", st);
      mod.exports.set("default", { local: "default" });
    } else if (ts.isVariableStatement(st)) {
      for (const d of st.declarationList.declarations) {
        const names = ts.isIdentifier(d.name) ? [d.name.text] : [...uses(d.name)];
        for (const n of names) {
          add(n, d);
          if (has(st, ts.SyntaxKind.ExportKeyword)) mod.exports.set(n, { local: n });
        }
      }
    } else if (ts.isFunctionDeclaration(st) || ts.isClassDeclaration(st) || ts.isEnumDeclaration(st)) {
      const n = st.name?.text ?? "default";
      add(n, st);
      if (has(st, ts.SyntaxKind.ExportKeyword))
        mod.exports.set(has(st, ts.SyntaxKind.DefaultKeyword) ? "default" : n, { local: n });
    }
  }
  return mod;
}

/** The code that a person can reach from a page: file → the text of each
 *  declaration that a page USES, straight or through another one.
 *
 * 🔴 An import is not a use. A board whose `<Board />` is gone does not count,
 * and neither does a sibling component in the same file. */
export function reachable(): Map<string, string> {
  const seen = new Set<string>();
  const found = new Map<string, string>();
  const queue: [string, string][] = [];
  for (const f of files("app", /(^|[\\/])(page|layout|error|not-found|loading)\.tsx$/)) queue.push([f, "default"]);
  const visit = (path: string, name: string) => {
    if (name === "*") {
      const m = read(path);
      for (const e of m.exports.keys()) queue.push([path, e]);
      return;
    }
    queue.push([path, name]);
  };
  while (queue.length) {
    const [path, name] = queue.pop() as [string, string];
    const key = `${path}#${name}`;
    if (seen.has(key)) continue;
    seen.add(key);
    const mod = read(path);
    const e = mod.exports.get(name);
    if (!e) {
      for (const s of mod.stars) queue.push([s, name]);
      continue;
    }
    if (e.from) {
      visit(e.from, e.name as string);
      continue;
    }
    const local = [e.local as string];
    while (local.length) {
      const n = local.pop() as string;
      const imp = mod.imports.get(n);
      if (imp) visit(imp.from, imp.name);
      const d = mod.decls.get(n);
      if (!d || seen.has(`${path}:${n}`)) continue;
      seen.add(`${path}:${n}`);
      found.set(path, `${found.get(path) ?? ""}\n${d.text}`);
      local.push(...d.uses);
    }
  }
  return found;
}
