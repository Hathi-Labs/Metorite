/**
 * Enter in a form saves it, and does not press another button (task 6747).
 *
 * A browser presses the FIRST submit button of a form when a person types a value and presses
 * Enter. A `<button>` with no `type` is a submit button. So a Cancel button with no type, before
 * Save, closed the dialog on Enter and saved nothing. Three live forms had this fault.
 *
 * The shared `Button` keeps the browser's default on purpose. The screens of customers in the
 * Studio use it, and one of them can have a Save button with no type.
 *
 * This test reads each `<form>` and each component inside it, and wants a `type` on each button.
 * It follows imports from `@/` and relative ones. A parent can also pass a button down, as a
 * prop or a child. So the test finds each prop that a component draws inside a form, also
 * through a second component, and reads what each caller passes there. It does not follow a prop
 * that a component copies to a variable with another name.
 *
 * Mutations that it catches: drop `type="button"` from the Cancel of `ConnectorPairModal.tsx`,
 * from the icon choice of `SpaceSettings.tsx`, or from a tab of `Tabs.tsx`. Drop it from a button
 * that comes in as a prop: Remove in `StudioWriteForm.tsx`, Copy in `ConnectGuideModal.tsx`, or
 * one of `GuideOffer.tsx`.
 */
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { dirname, join, relative, resolve } from "node:path";

import ts from "typescript";
import { describe, expect, it } from "vitest";

const SRC = resolve(__dirname, "../..");

type Tag = ts.JsxOpeningElement | ts.JsxSelfClosingElement;
interface Parsed { file: string; source: ts.SourceFile; imports: Map<string, { from: string; name: string }> }

const parsed = new Map<string, Parsed>();

function find(from: string, spec: string): string | null {
  const base = spec.startsWith("@/") ? join(SRC, spec.slice(2)) : spec.startsWith(".") ? resolve(dirname(from), spec) : null;
  if (!base) return null;
  return [`${base}.tsx`, join(base, "index.tsx")].find((f) => existsSync(f)) ?? null;
}

function parse(file: string): Parsed {
  const known = parsed.get(file);
  if (known) return known;
  const source = ts.createSourceFile(file, readFileSync(file, "utf-8"), ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
  const imports: Parsed["imports"] = new Map();
  for (const s of source.statements) {
    if (!ts.isImportDeclaration(s) || !s.importClause) continue;
    const from = find(file, (s.moduleSpecifier as ts.StringLiteral).text);
    if (!from) continue;
    if (s.importClause.name) imports.set(s.importClause.name.text, { from, name: "default" });
    const named = s.importClause.namedBindings;
    if (named && ts.isNamedImports(named)) {
      for (const e of named.elements) imports.set(e.name.text, { from, name: (e.propertyName ?? e.name).text });
    }
  }
  const out = { file, source, imports };
  parsed.set(file, out);
  return out;
}

/** The declaration of a component in its file. `default` is the default export. */
function declaration(p: Parsed, name: string): ts.Node | null {
  for (const s of p.source.statements) {
    if (ts.isExportAssignment(s) && name === "default") {
      return ts.isIdentifier(s.expression) ? declaration(p, s.expression.text) : s;
    }
    if (ts.isFunctionDeclaration(s)) {
      const isDefault = s.modifiers?.some((m) => m.kind === ts.SyntaxKind.DefaultKeyword);
      if (s.name?.text === name || (name === "default" && isDefault)) return s;
    }
    if (ts.isVariableStatement(s)) {
      const d = s.declarationList.declarations.find((x) => x.name.getText() === name);
      if (d) return d;
    }
  }
  return null;
}

const tagOf = (n: ts.Node): Tag | null =>
  ts.isJsxElement(n) ? n.openingElement : ts.isJsxSelfClosingElement(n) ? n : null;
const has = (t: Tag, name: string) =>
  t.attributes.properties.some((a) => ts.isJsxAttribute(a) && a.name.getText() === name);
const spreads = (t: Tag) => t.attributes.properties.some(ts.isJsxSpreadAttribute);

/** Each button with no `type` in `node`, and in the components that `node` draws. */
function typeless(p: Parsed, node: ts.Node, seen: Set<string>, out: Set<string>): void {
  const tag = tagOf(node);
  if (tag) {
    const name = tag.tagName.getText();
    if (name === "button" || name === "Button") {
      // A spread can carry the type. A link is no button.
      if (!has(tag, "type") && !has(tag, "href") && !spreads(tag)) {
        const line = p.source.getLineAndCharacterOfPosition(tag.getStart()).line + 1;
        out.add(`${relative(SRC, p.file).replaceAll("\\", "/")}:${line}`);
      }
    } else if (/^[A-Z]\w*$/.test(name)) {
      const from = p.imports.get(name);
      const next = from ? parse(from.from) : p;
      const key = `${next.file}#${from?.name ?? name}`;
      const body = seen.has(key) ? null : declaration(next, from?.name ?? name);
      seen.add(key);
      if (body) typeless(next, body, seen, out);
    }
  }
  ts.forEachChild(node, (c) => typeless(p, c, seen, out));
}

function sources(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const at = join(dir, e.name);
    if (e.isDirectory()) return sources(at);
    return /\.tsx$/.test(e.name) && !/\.test\.tsx$/.test(e.name) ? [at] : [];
  });
}

/** The component that a tag names: its file and its declaration. */
function component(p: Parsed, tag: Tag): { in: Parsed; body: ts.Node; key: string } | null {
  const name = tag.tagName.getText();
  if (!/^[A-Z]\w*$/.test(name)) return null;
  const from = p.imports.get(name);
  const next = from ? parse(from.from) : p;
  const body = declaration(next, from?.name ?? name);
  return body ? { in: next, body, key: `${next.file}#${from?.name ?? name}` } : null;
}

/** The names in an expression, but not in the JSX inside it. */
function names(n: ts.Node, out: Set<string>): void {
  if (tagOf(n)) return;
  if (ts.isIdentifier(n)) out.add(n.text);
  ts.forEachChild(n, (x) => names(x, out));
}

/**
 * The names that a component draws, or draws INSIDE a form when `inForm` is set. A prop with such
 * a name, or `children`, lands there. It follows a prop that goes on to the next component.
 */
const drawnBy = new Map<string, Set<string>>();
function drawn(c: { in: Parsed; body: ts.Node; key: string }, inForm: boolean): Set<string> {
  const key = `${c.key}#${inForm}`;
  const known = drawnBy.get(key);
  if (known) return known;
  const out = new Set<string>();
  drawnBy.set(key, out); // A component that draws itself ends here.
  const walk = (n: ts.Node, inside: boolean): void => {
    const tag = tagOf(n);
    const within = inside || tag?.tagName.getText() === "form";
    const next = tag && component(c.in, tag);
    if (tag && next) {
      const lands = drawn(next, !within);
      for (const a of tag.attributes.properties) {
        if (ts.isJsxAttribute(a) && a.initializer && lands.has(a.name.getText())) names(a.initializer, out);
      }
    }
    if (within && ts.isJsxExpression(n) && !ts.isJsxAttribute(n.parent)) names(n, out);
    ts.forEachChild(n, (x) => walk(x, within));
  };
  walk(c.body, !inForm);
  return out;
}

/** What a caller passes that a component draws inside a form. */
function passed(p: Parsed, n: ts.Node): ts.Node[] {
  const tag = tagOf(n);
  const c = tag && component(p, tag);
  if (!tag || !c) return [];
  const lands = drawn(c, true);
  return [
    ...tag.attributes.properties.filter((a) => ts.isJsxAttribute(a) && lands.has(a.name.getText())),
    ...(ts.isJsxElement(n) && lands.has("children") ? n.children : []),
  ];
}

describe("a button in a form says what it does", () => {
  it("each button in a form has a type", () => {
    const out = new Set<string>();
    let count = 0;
    let handed = 0;
    for (const file of sources(SRC)) {
      const p = parse(file);
      const walk = (n: ts.Node): void => {
        if (tagOf(n)?.tagName.getText() === "form") {
          count += 1;
          typeless(p, n, new Set(), out);
          return;
        }
        for (const part of passed(p, n)) {
          handed += 1;
          typeless(p, part, new Set(), out);
        }
        ts.forEachChild(n, walk);
      };
      walk(p.source);
    }
    expect(count).toBeGreaterThan(50);
    expect(handed).toBeGreaterThan(100);
    expect([...out].sort(), 'Add type="button", or type="submit" to the button that saves.').toEqual([]);
  }, 60_000);
});
