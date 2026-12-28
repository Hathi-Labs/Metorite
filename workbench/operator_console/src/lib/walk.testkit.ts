// Shared by the fences that read the source tree. Tests only: no app file
// imports it (`writes.test.ts` checks that).
import { existsSync, readFileSync, readdirSync } from "node:fs";
import { dirname, join, relative, resolve, sep } from "node:path";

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
  return [base, `${base}.ts`, `${base}.tsx`, join(base, "index.ts")].find((p) => /\.tsx?$/.test(p) && existsSync(p)) ?? null;
}

/** Every file that a person can reach from a page or the layout. */
export function reachable(): Set<string> {
  const seen = new Set<string>();
  const queue = files("app", /(^|[\\/])(page|layout|error|not-found|loading)\.tsx$/);
  while (queue.length) {
    const f = queue.pop() as string;
    if (seen.has(f)) continue;
    seen.add(f);
    for (const m of code(f).matchAll(/(?:from|import)\s*\(?\s*"([^"]+)"/g)) {
      const t = target(f, m[1]);
      if (t) queue.push(t);
    }
  }
  return seen;
}
