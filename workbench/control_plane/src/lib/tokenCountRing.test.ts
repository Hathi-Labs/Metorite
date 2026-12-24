/**
 * The context ring uses the server window (task 5883).
 *
 * The owner asked on 2026-12-10 for the full window of the served model. The
 * static table here says 128,000 for `tier-balanced` and `auto`, so the ring
 * auto-compacted a chat at about 102,000 tokens (80 percent of 128,000). The
 * server window must win, and a covered agent, which fetches no model list,
 * must read the window that the gateway stamps on its agent list entry.
 *
 * The server sends 625,000 for a Claude tier, not the 1,000,000 of the model.
 * 80 percent of it is 500,000, where the server starts to drop old history.
 * So the browser compacts, and tells the member, at or before that point.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { computeContextUsage, getContextLimit, resolveContextLimit, ringContextWindow } from "./tokenCount";

const ONE_M = 1_000_000;

describe("the server window wins over the static table", () => {
  it.each(["tier-balanced", "tier2-sonnet", "tier-powerful", "tier-code", "auto"])(
    "%s takes the server window",
    (id) => {
      expect(resolveContextLimit(id, ONE_M)).toBe(ONE_M);
    },
  );

  it("the static table answers only when the server sends nothing", () => {
    expect(resolveContextLimit("tier-balanced", undefined)).toBe(getContextLimit("tier-balanced"));
    expect(resolveContextLimit("auto", 0)).toBe(getContextLimit("auto"));
  });

  it("a Claude tier reaches 80 percent near 500,000 tokens, not near 102,000", () => {
    const RING = 625_000;
    const turn = (chars: number) => ({ role: "user", content: "x".repeat(chars) });
    // About 110,000 tokens: past 80 percent of 128,000, far below 500,000.
    const small = computeContextUsage([turn(440_000)], "auto", undefined, RING);
    expect(small.totalTokens).toBe(RING);
    expect(small.pct).toBeLessThan(80);
    expect(computeContextUsage([turn(1_960_000)], "auto", undefined, RING).pct).toBeLessThan(80);
    // About 505,000 tokens: past 80 percent of the ring.
    const big = computeContextUsage([turn(2_020_000)], "auto", undefined, RING);
    expect(big.pct).toBeGreaterThanOrEqual(80);
  });
});

describe("ringContextWindow", () => {
  it("a covered agent reads its agent list entry", () => {
    expect(ringContextWindow(true, ONE_M, undefined)).toBe(ONE_M);
    expect(ringContextWindow(true, ONE_M, 128_000)).toBe(ONE_M);
  });

  it("any other chat reads the selected model", () => {
    expect(ringContextWindow(false, ONE_M, 200_000)).toBe(200_000);
  });

  it("no value, or a value that is not positive, leaves the static table", () => {
    expect(ringContextWindow(true, undefined, ONE_M)).toBeUndefined();
    expect(ringContextWindow(false, ONE_M, 0)).toBeUndefined();
  });
});

describe("the chat wiring", () => {
  const code = readFileSync(join(__dirname, "../components/AgentChat.tsx"), "utf-8")
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/\/\/.*/g, "");

  it("the ring window goes through ringContextWindow", () => {
    expect(code).toMatch(
      /const currentModelContextWindow = ringContextWindow\(\s*modelPlan\.covered, coverageEntry\?\.context_window, selectedModel\?\.contextWindow,\s*\)/,
    );
  });
});
