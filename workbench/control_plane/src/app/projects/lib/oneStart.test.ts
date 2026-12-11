/**
 * UX-1 of Metorite Forge (`metorite_forge.md` §11.1, FORGE-9a): no second way
 * to start an agent on a screen. Only the Ask line of the task panel and the
 * "Ask an agent" dialog may call the start.
 *
 * The scan reads each source file under `src/app/projects`, without its
 * comments. A file is a starter when it calls the start of the one client
 * (under any name), or names a start route itself.
 */
import { readFileSync, readdirSync } from "node:fs";
import { join, relative, sep } from "node:path";

import { describe, expect, it } from "vitest";

const ROOT = join(__dirname, "..");

/** The two doors. */
const STARTERS = ["components/AgentAskLine.tsx", "components/AskAgentDialog.tsx"];
/** The one client. It holds the route, and no screen. */
const CLIENT = "lib/api.ts";

const withoutComments = (src: string): string =>
  src.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:])\/\/.*$/gm, "$1");

function isStarter(path: string, source: string): boolean {
  const src = withoutComments(source);
  // The client, then `.start`, `?.start` or `["start"]`.
  if (/\bagentRunsApi\s*(?:\?\.|\.)\s*start\b/.test(src)) return true;
  if (/\bagentRunsApi\s*(?:\?\.)?\s*\[/.test(src)) return true;
  // The client under another name, or taken apart, hides a start from this scan.
  if (/\bagentRunsApi\s+as\s+\w/.test(src)) return true;
  if (/=\s*agentRunsApi\b(?!\s*[.?])/.test(src)) return true;
  if (path === CLIENT) return false;
  // A request of its own to a start route, with or without the client.
  return /["'`][^"'`\n]*tasks\/[^"'`\n]*\/(?:agent-runs|starts)\b/.test(src);
}

function sources(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) return sources(path);
    return /\.tsx?$/.test(entry.name) && !/\.test\.tsx?$/.test(entry.name) ? [path] : [];
  });
}

describe("one way to start an agent (UX-1)", () => {
  it("only the Ask line and the Ask dialog start one", () => {
    const files = sources(ROOT);
    expect(files.length).toBeGreaterThan(100);
    const found = files
      .map((file) => ({ path: relative(ROOT, file).split(sep).join("/"), src: readFileSync(file, "utf8") }))
      .filter(({ path, src }) => isStarter(path, src))
      .map(({ path }) => path)
      .sort();
    expect(found).toEqual(STARTERS);
  });

  it.each([
    ["a call", "await agentRunsApi.start(task.id, body);"],
    ["a call on two lines", "agentRunsApi\n  .start(id, body)"],
    ["a reference", "startMany(tasks, c, t, agentRunsApi.start)"],
    ["a name in brackets", 'agentRunsApi["start"](id, body)'],
    ["taken apart", "const { start } = agentRunsApi;"],
    ["another name", 'import { agentRunsApi as runs } from "../lib/api";'],
    ["a raw request", "call(`tasks/${id}/agent-runs`, { method: 'POST' })"],
    ["the order route", "fetch(`/api/projects/tasks/${id}/starts`, { method: 'POST' })"],
  ])("catches a third starter: %s", (_, src) => {
    expect(isStarter("components/Third.tsx", src)).toBe(true);
  });

  it.each([
    ["another call of the client", "await agentRunsApi.post(id, body); agentRunsApi.startled();"],
    ["a comment", "/** See agentRunsApi.start. */\n// agentRunsApi.start(id)"],
  ])("leaves alone %s", (_, src) => {
    expect(isStarter("components/Other.tsx", src)).toBe(false);
  });
});
