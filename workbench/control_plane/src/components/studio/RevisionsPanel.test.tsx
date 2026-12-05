/**
 * ONE-1c fence (task 5294): the panel draws nothing while it loads or while the flag is off,
 * and it uses the shared kit. The list and restore logic have their fence in `revisions.test.ts`.
 *
 * Mutation 1: swap `ConfirmDialog` for `window.confirm`. "uses the shared dialog" turns red.
 * Mutation 2: draw a raw `<button`. "uses the shared Button" turns red.
 */
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import RevisionsPanel from "@/components/studio/RevisionsPanel";

const SRC = readFileSync(new URL("./RevisionsPanel.tsx", import.meta.url), "utf-8");
const draft = { id: "p", name: "n", manifest: {}, liveVersion: null, manifestHash: "h", objects: [] };

describe("RevisionsPanel", () => {
  it("draws nothing before the first read", () => {
    expect(renderToStaticMarkup(createElement(RevisionsPanel, { pkg: "p", draft, dirty: false, onRestored: () => {} }))).toBe("");
  });
  it("uses the shared dialog and Button, and no confirm of the browser", () => {
    expect(SRC).toContain('from "@/components/ui/ConfirmDialog"');
    expect(SRC).toContain('from "@/components/ui/Button"');
    expect(SRC).not.toMatch(/<button|window\.confirm/);
  });
  it("is mounted only while the one IDE is on", () => {
    const page = readFileSync(new URL("../../app/studio/build/page.tsx", import.meta.url), "utf-8");
    expect(page).toMatch(/ONE_IDE \? <RevisionsPanel/);
  });
});
