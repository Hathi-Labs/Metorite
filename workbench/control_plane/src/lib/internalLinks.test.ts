import { existsSync, readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

import { STUDIO_REDIRECTS } from "../../next.config";

// Task 1311: `/settings` and a hint on the meeting page both opened
// `/settings/models` after that page was deleted, so a member saw a 404. This
// fence reads each literal in-app target and checks that a route answers it.

const SRC = path.resolve(__dirname, "..");
const APP = path.join(SRC, "app");
const PUBLIC = path.resolve(SRC, "..", "public");

function walk(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((e) =>
    e.isDirectory() ? walk(path.join(dir, e.name)) : [path.join(dir, e.name)],
  );
}

const files = walk(SRC);

/** Each page or route handler of `app/`, as its URL segments. */
const routes = files
  .filter((f) => f.startsWith(APP + path.sep) && /^(page|route)\.(tsx?|jsx?)$/.test(path.basename(f)))
  .map((f) =>
    path
      .relative(APP, path.dirname(f))
      .split(path.sep)
      .filter((s) => s !== "" && !/^\(.*\)$/.test(s) && !s.startsWith("@")),
  );

/** `/workflows/:id` as `["workflows", "[id]"]`, the form of a route. */
const segments = (p: string) => p.split("/").filter(Boolean).map((s) => s.replace(/^:(.+)$/, "[$1]"));
const redirects = STUDIO_REDIRECTS.map((r) => segments(r.source));

function answers(route: string[], url: string[]): boolean {
  const [head, ...rest] = route;
  if (head === undefined) return url.length === 0;
  if (head.startsWith("[[...")) return true;
  if (head.startsWith("[...")) return url.length > 0;
  if (url.length === 0) return false;
  return (head.startsWith("[") || head === url[0]) && answers(rest, url.slice(1));
}

function isReal(target: string): boolean {
  const url = target.split(/[?#]/)[0].split("/").filter(Boolean);
  return [...routes, ...redirects].some((r) => answers(r, url)) || (url.length > 0 && existsSync(path.join(PUBLIC, ...url)));
}

// A literal only. A template with `${}` holds a value that a test cannot know.
const TARGET =
  /(?:\bhref=\{?|\bhref:\s*|\b(?:redirect|permanentRedirect)\(\s*|\brouter\.(?:push|replace)\(\s*)["'`](\/(?!\/)[^"'`$]*)["'`]/g;

const targets = files
  .filter((f) => /\.tsx?$/.test(f) && !/\.(test|spec|fixture|generated)\.tsx?$/.test(f))
  .flatMap((f) =>
    [...readFileSync(f, "utf-8").matchAll(TARGET)].map((m) => ({ file: path.relative(SRC, f), target: m[1] })),
  );

describe("in-app links and redirects", () => {
  it("finds the targets it checks", () => {
    expect(targets.length).toBeGreaterThan(100);
    expect(targets).toContainEqual({ file: path.join("app", "settings", "page.tsx"), target: "/settings/appearance" });
  });

  it("knows a deleted page from a real one", () => {
    expect(isReal("/settings/appearance")).toBe(true);
    expect(isReal("/settings/models")).toBe(false);
  });

  it("sends each redirect of next.config.ts to a real page", () => {
    const dead = STUDIO_REDIRECTS.filter((r) => !routes.some((x) => answers(x, segments(r.destination))));
    expect(dead).toEqual([]);
  });

  it("names a real page in each one", () => {
    expect(targets.filter((t) => !isReal(t.target))).toEqual([]);
  });
});
