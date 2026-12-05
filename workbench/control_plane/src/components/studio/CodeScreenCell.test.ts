// The cell of a screen is the only host that tells the card an app asks (STU-L1d D3 and done-when 4, task 4879).
//
// Mutations, each one red here:
// - drop `asker="app"` from the card of `useScreenAsk`: the first case fails;
// - pass `asker="app"` from another host, such as "Waiting for you" or the chat: the second case fails;
// - use `useScreenAsk` outside `CodeScreenCell`: the third case fails;
// - draw a refusal of the read as no permission again: the fourth case fails.
import { readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

const SRC = fileURLToPath(new URL("../..", import.meta.url));

/** Each source file of `src`, with no test file. */
function sources(dir = SRC): string[] {
  return readdirSync(dir).flatMap((name) => {
    const full = path.join(dir, name);
    if (statSync(full).isDirectory()) return name === "node_modules" ? [] : sources(full);
    return /\.(ts|tsx)$/.test(name) && !/\.test\.(ts|tsx)$/.test(name) ? [full] : [];
  });
}

const rel = (file: string) => path.relative(SRC, file).split(path.sep).join("/");
const read = (file: string) => readFileSync(path.join(SRC, file), "utf8");

describe("the asker of the card of a screen", () => {
  it("the card of the cell passes asker app", () => {
    expect(read("components/studio/ScreenAskCard.tsx")).toMatch(/<AppRequestCard key=[\s\S]*?asker="app" \/>/);
  });

  it("no other host of the card passes asker app", () => {
    const hosts = sources().filter((f) => /asker=["{]|asker:\s*"app"/.test(readFileSync(f, "utf8")));
    expect(hosts.map(rel).sort()).toEqual(["components/studio/ScreenAskCard.tsx"]);
  });

  it("only CodeScreenCell uses the hook that draws that card", () => {
    const users = sources().filter((f) => /\buseScreenAsk\(/.test(readFileSync(f, "utf8")) && !f.endsWith("ScreenAskCard.tsx"));
    expect(users.map(rel)).toEqual(["components/studio/CodeScreenCell.tsx"]);
  });

  it("a refused read draws the words of its code (L1d D2)", () => {
    const cell = read("components/studio/CodeScreenCell.tsx");
    expect(cell).toMatch(/load\?\.kind === "refused"\) \{\s*return <ScreenFailure error=\{\{ code: load\.code, message: load\.message \}\}/);
    expect(cell).not.toMatch(/forbidden=\{load/);
  });
});
