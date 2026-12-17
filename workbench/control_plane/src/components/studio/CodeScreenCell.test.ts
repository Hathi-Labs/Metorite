// The cell of a screen is the only host that tells the card an app asks (STU-L1d D3 and done-when 4, task 4879).
//
// Mutations, each one red here:
// - drop `asker="app"` from the card of `useScreenAsk`: the first case fails;
// - pass `asker="app"` from another host, such as "Waiting for you" or the chat: the second case fails;
// - use `useScreenAsk` outside `CodeScreenCell`: the third case fails;
// - draw a refusal of the read as no permission again: "a code_paused refusal draws the D1 words" fails;
// - give a refusal a Retry: the same case fails.
import { readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import type { StudioDataDoor } from "@/lib/studio/dataDoor";
import { STUDIO_CODE_ERRORS } from "@/lib/studio/codeErrors";
import { SCREEN_VIEWER_WORDS } from "@/lib/studio/screenErrors";
import type { ScreenLoad } from "@/lib/studio/screenFiles";

import CodeScreenCell from "./CodeScreenCell";

/** The load that the stubbed read gives. */
const current: { load: ScreenLoad | undefined } = { load: undefined };

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: () => undefined }) }));
vi.mock("@/lib/useCachedResource", () => ({
  useCachedResource: () => ({ data: current.load, error: null, refresh: () => undefined }),
}));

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

});

// L1d D2: the cell draws a refused read in the words of its code. A stub of the read gives each load.
describe("the cell over a stubbed screen read", () => {
  const draw = (load: ScreenLoad, access: "viewer" | "owner" = "viewer") => {
    current.load = load;
    return renderToStaticMarkup(createElement(CodeScreenCell, { pkg: "p1", access, from: "live", screen: "kiosk", door: {} as StudioDataDoor }));
  };

  it("a code_paused refusal draws the D1 words and no Retry", () => {
    const html = draw({ kind: "refused", code: "code_paused", message: STUDIO_CODE_ERRORS.code_paused });
    expect(html).toContain('data-screen-code="code_paused"');
    expect(html).toContain(SCREEN_VIEWER_WORDS.code_paused.message);
    expect(html).toContain(SCREEN_VIEWER_WORDS.code_paused.hint);
    expect(html).not.toMatch(/>Retry</);
    expect(html).not.toContain("You cannot open");
  });

  it("a not_approved refusal draws its own words", () => {
    const html = draw({ kind: "refused", code: "not_approved", message: STUDIO_CODE_ERRORS.not_approved });
    expect(html).toContain(SCREEN_VIEWER_WORDS.not_approved.message);
    expect(html).toContain("Ask a publisher to approve it.");
  });

  it("a 404 (off) still draws the not-found state", () => {
    const html = draw({ kind: "off" });
    expect(html).toContain('data-screen-state="off"');
    expect(html).toContain("This screen was not found, or you cannot open it.");
    expect(html).not.toContain("data-screen-code");
  });
});
