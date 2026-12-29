// WS-59 NDG-6 (`proactive_reach.md` §19.4): the pause of the nudges.
// The runner has no DOM, so the row renders to a string and the wiring is read
// from the source.
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import { clearAll, isFresh, peek } from "@/lib/dataCache";
import { announceAssistantWrite } from "@/lib/assistantWrites";

import { PausedRow } from "./NudgePause";
import {
  PAUSE_LENGTHS, PAUSE_PATH, asPause, fetchPause, runningUntil, savePause, untilWords,
} from "./nudgePause";

const NOW = Date.parse("2026-12-29T08:00:00Z"); // 13:30 in +05:30
const END = "2026-12-29T15:30:00+05:30";
const read = (p: string) => readFileSync(new URL(p, import.meta.url), "utf8");

afterEach(() => {
  vi.unstubAllGlobals();
  clearAll();
});

describe("the pause of the nudges", () => {
  it("offers the four lengths of the spec, in order", () => {
    expect(PAUSE_LENGTHS.map((l) => l.length)).toEqual(["30m", "1h", "2h", "tomorrow"]);
  });

  it("shows the end in the zone of the member, not of the browser", () => {
    expect(untilWords(END, NOW)).toBe("15:30");
    expect(untilWords("2026-12-30T09:00:00+05:30", NOW)).toBe("09:00 tomorrow");
    // 23:30 UTC on the 29th is already the 30th for this member.
    expect(untilWords("2026-12-30T09:00:00+05:30", Date.parse("2026-12-29T23:30:00Z"))).toBe("09:00");
  });

  it("ends by itself, and a dark flag shows nothing", () => {
    expect(runningUntil({ available: true, paused_until: END }, NOW)).toBe(END);
    expect(runningUntil({ available: true, paused_until: END }, Date.parse(END))).toBeNull();
    expect(runningUntil({ available: false, paused_until: END }, NOW)).toBeNull();
    expect(runningUntil(undefined, NOW)).toBeNull();
  });

  it("refuses a body that is not ours", () => {
    expect(asPause({ detail: "x" })).toBeNull();
    expect(asPause({ available: true, paused_until: "soon" })).toEqual({ available: true, paused_until: null });
  });

  it("sends the name of a length and never a time, and keeps the answer", async () => {
    const calls: unknown[] = [];
    vi.stubGlobal("fetch", async (path: string, init: RequestInit) => {
      calls.push([path, init.method, init.body]);
      return new Response(JSON.stringify({ available: true, paused_until: END }));
    });
    expect(await savePause("2h")).toBe(true);
    expect(calls).toEqual([[PAUSE_PATH, "PUT", '{"length":"2h"}']]);
    expect(peek(PAUSE_PATH)?.data).toEqual({ available: true, paused_until: END });
  });

  it("says no on a refusal, and a failed read throws", async () => {
    vi.stubGlobal("fetch", async () => new Response("{}", { status: 404 }));
    expect(await savePause(null)).toBe(false);
    await expect(fetchPause()).rejects.toThrow();
  });

  it("draws the row only while a pause runs", () => {
    const draw = (until: string | null) =>
      renderToStaticMarkup(createElement(PausedRow, { until, onResume: () => undefined }));
    expect(draw(null)).toBe("");
    expect(draw("15:30")).toContain("Paused until 15:30");
    expect(draw("15:30")).toContain("Resume");
  });

  it("stands in the chat header, the phone's more control and the Chat row", () => {
    const dock = read("./AssistantDock.tsx");
    expect(dock).toContain("<PausedRow until={pause.until}");
    expect(dock).toContain('data-nudge-pause=""');
    expect(dock).toContain("openPause(under(more, true))");
    const row = read("../../components/Sidebar.tsx").split("function ChatRow(")[1].split("function RunningDot(")[0];
    expect(row).toContain("usePauseMenu()");
    expect(row).toContain("onContextMenu={");
    expect(row).toContain('data-chat-row-more=""');
  });

  it("a pause from the chat drops the cached read, and names no app", async () => {
    vi.stubGlobal("fetch", async () => new Response(JSON.stringify({ available: true, paused_until: END })));
    await savePause("1h");
    const fresh = () => {
      const hit = peek(PAUSE_PATH);
      return hit !== undefined && isFresh(hit, Date.now());
    };
    expect(fresh()).toBe(true);
    expect(announceAssistantWrite("pause_nudges")).toEqual([]);
    expect(fresh()).toBe(false);
  });
});
