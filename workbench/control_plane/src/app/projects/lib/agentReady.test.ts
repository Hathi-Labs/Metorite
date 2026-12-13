/**
 * Ready on a task card (FORGE-W8, task 6065, `metorite_forge.md` §11.6a).
 *
 * Mutations caught, by test:
 * - the words lose a count, get the plural wrong, or show a zero count;
 * - the chip draws with the key absent or null, or beside an open-run pill;
 * - the chip names a colour that is not the Done look of the agent vocabulary;
 * - an open of the task sends no mark, or sends two for one end;
 * - with the key absent (flag off) a mark goes out;
 * - a late read with the old key draws Ready again after the mark;
 * - a failed mark draws no Ready, or tries again in a loop;
 * - the page does not wire the mark to the open of the task.
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { AGENT_DONE_KEY, agentStateChip } from "@/lib/statusAccent";

import { AgentReady } from "../components/AgentReady";
import {
  type AgentReadyFacts,
  ReadyMarks,
  agentReadyOf,
  clearReady,
  markReadyOnOpen,
  readyMarks,
  readyShown,
} from "./agentReady";
import { READY_TEXT, READY_TITLE, agentReadyText } from "./agentRuns";

const READY: AgentReadyFacts = {
  run_id: "11111111-1111-1111-1111-111111111111",
  ended_at: "2026-12-12T10:00:00+00:00",
  files: 2,
  links: 1,
};

describe("agentReadyText: the words of the Ready chip", () => {
  it("shows the links and the files, with the plural", () => {
    expect(agentReadyText({ links: 1, files: 2 }).text).toBe("Ready · 1 link, 2 files");
    expect(agentReadyText({ links: 3, files: 1 }).text).toBe("Ready · 3 links, 1 file");
  });

  it("leaves out a zero count", () => {
    expect(agentReadyText({ links: 0, files: 4 }).text).toBe("Ready · 4 files");
    expect(agentReadyText({ links: 2, files: 0 }).text).toBe("Ready · 2 links");
  });

  it("says Ready alone with no result, or with a bad count", () => {
    expect(agentReadyText({ links: 0, files: 0 }).text).toBe(READY_TEXT);
    expect(agentReadyText({}).text).toBe("Ready");
    expect(agentReadyText({ links: -1, files: Number.NaN }).text).toBe("Ready");
  });

  it("gives the hover text", () => {
    expect(agentReadyText({ links: 1, files: 0 }).title).toBe(READY_TITLE);
  });
});

describe("agentReadyOf: the shape of the key", () => {
  it("is null for an absent, null or broken key", () => {
    expect(agentReadyOf(undefined)).toBeNull();
    expect(agentReadyOf(null)).toBeNull();
    expect(agentReadyOf({ run_id: "", ended_at: "x" })).toBeNull();
    expect(agentReadyOf({ run_id: "r" })).toBeNull();
  });

  it("reads a whole key", () => {
    expect(agentReadyOf(READY)).toEqual(READY);
  });
});

describe("AgentReady: the chip", () => {
  const html = (props: Parameters<typeof AgentReady>[0]) =>
    renderToStaticMarkup(createElement(AgentReady, props));

  it("draws nothing when the key is absent (flag off) or null", () => {
    expect(html({})).toBe("");
    expect(html({ ready: undefined })).toBe("");
    expect(html({ ready: null })).toBe("");
  });

  it("draws Ready with the counts when the key is present", () => {
    const out = html({ ready: { ...READY, run_id: "draw-1" } });
    expect(out).toContain("Ready · 1 link, 2 files");
    expect(out).toContain('data-agent-ready="draw-1"');
    expect(out).toContain(`title="${READY_TITLE}"`);
  });

  it("uses the Done look of the agent vocabulary, and no new colour", () => {
    const out = html({ ready: { ...READY, run_id: "draw-2" } });
    for (const cls of agentStateChip(AGENT_DONE_KEY).split(/\s+/)) {
      expect(out).toContain(cls);
    }
  });

  it("draws nothing beside an open-run pill", () => {
    expect(html({ ready: { ...READY, run_id: "draw-3" }, state: "working" })).toBe("");
    expect(html({ ready: { ...READY, run_id: "draw-3" }, state: "awaiting" })).toBe("");
  });

  it("draws nothing for an end that this tab marked seen", () => {
    const facts = { ...READY, run_id: "draw-4" };
    readyMarks.took(facts);
    expect(html({ ready: facts })).toBe("");
    // The same run with a newer end is Ready again.
    expect(html({ ready: { ...facts, ended_at: "2026-12-12T11:00:00+00:00" } })).toContain("Ready");
  });
});

describe("markReadyOnOpen: one mark for each end", () => {
  const row = (ready: unknown, id = "t1") => ({ id, agent_state: null, agent_ready: ready });

  it("sends ONE mark on open, and the key clears", async () => {
    const marks = new ReadyMarks();
    const send = vi.fn(async () => ({ run_id: READY.run_id, seen: true }));
    let rows = [row(READY), row(READY, "t2")];
    const cleared = vi.fn((taskId: string, facts: AgentReadyFacts) => {
      rows = clearReady(rows, taskId, facts);
    });
    expect(await markReadyOnOpen(rows[0], send, cleared, marks)).toBe(true);
    expect(send).toHaveBeenCalledTimes(1);
    expect(send).toHaveBeenCalledWith(READY.run_id);
    expect(rows[0].agent_ready).toBeNull();
    // Another task with the same key keeps it in the rows.
    expect(rows[1].agent_ready).toEqual(READY);
    expect(readyShown(row(READY), marks)).toBeNull();
  });

  it("sends no mark when the key is absent (flag off)", async () => {
    const marks = new ReadyMarks();
    const send = vi.fn(async () => ({}));
    const cleared = vi.fn();
    expect(await markReadyOnOpen({ id: "t1", agent_state: null }, send, cleared, marks)).toBe(false);
    expect(await markReadyOnOpen(row(null), send, cleared, marks)).toBe(false);
    expect(await markReadyOnOpen(null, send, cleared, marks)).toBe(false);
    expect(send).not.toHaveBeenCalled();
    expect(cleared).not.toHaveBeenCalled();
  });

  it("sends no second mark for the same end", async () => {
    const marks = new ReadyMarks();
    const send = vi.fn(async () => ({}));
    await markReadyOnOpen(row(READY), send, () => {}, marks);
    await markReadyOnOpen(row(READY), send, () => {}, marks);
    expect(send).toHaveBeenCalledTimes(1);
  });

  it("sends no second mark while the first is in flight", async () => {
    const marks = new ReadyMarks();
    let finish: () => void = () => {};
    const send = vi.fn(() => new Promise<void>((resolve) => { finish = resolve; }));
    const first = markReadyOnOpen(row(READY), send, () => {}, marks);
    await markReadyOnOpen(row(READY), send, () => {}, marks);
    finish();
    await first;
    expect(send).toHaveBeenCalledTimes(1);
  });

  it("sends a new mark when the run ends again", async () => {
    const marks = new ReadyMarks();
    const send = vi.fn(async () => ({}));
    await markReadyOnOpen(row(READY), send, () => {}, marks);
    await markReadyOnOpen(row({ ...READY, ended_at: "2026-12-12T12:00:00+00:00" }), send, () => {}, marks);
    expect(send).toHaveBeenCalledTimes(2);
  });

  it("keeps Ready hidden when a late read brings the old key back", async () => {
    const marks = new ReadyMarks();
    await markReadyOnOpen(row(READY), async () => ({}), () => {}, marks);
    expect(readyShown(row(READY), marks)).toBeNull();
  });

  it("keeps the chip and does not try again after a failed mark", async () => {
    const marks = new ReadyMarks();
    const send = vi.fn(async () => {
      throw new Error("404");
    });
    const cleared = vi.fn();
    expect(await markReadyOnOpen(row(READY), send, cleared, marks)).toBe(false);
    expect(await markReadyOnOpen(row(READY), send, cleared, marks)).toBe(false);
    expect(send).toHaveBeenCalledTimes(1);
    expect(cleared).not.toHaveBeenCalled();
    expect(readyShown(row(READY), marks)).toEqual(READY);
  });

  it("sends no mark for a row with an open-run pill", async () => {
    const marks = new ReadyMarks();
    const send = vi.fn(async () => ({}));
    await markReadyOnOpen({ id: "t1", agent_state: "working", agent_ready: READY }, send, () => {}, marks);
    expect(send).not.toHaveBeenCalled();
  });
});

describe("clearReady", () => {
  it("keeps a newer end, and keeps the same array when nothing changes", () => {
    const newer = { ...READY, ended_at: "2026-12-12T13:00:00+00:00" };
    const rows = [{ id: "t1", agent_ready: newer }];
    expect(clearReady(rows, "t1", READY)).toBe(rows);
  });
});

describe("the wiring (source)", () => {
  const read = (rel: string) => readFileSync(fileURLToPath(new URL(rel, import.meta.url)), "utf-8");

  it("the page marks on the open of the task, through the API helper", () => {
    const page = read("../page.tsx");
    expect(page).toContain("markReadyOnOpen(openReadyRow, agentRunsApi.markSeen");
    expect(page).toContain("clearReady(current, taskId, facts)");
  });

  it("the List, the Board and the Calendar draw the chip from the row", () => {
    for (const view of ["TaskList.tsx", "TaskBoard.tsx", "CalendarView.tsx"]) {
      expect(read(`../components/${view}`)).toContain(
        "<AgentReady state={task.agent_state} ready={task.agent_ready} />",
      );
    }
  });

  it("the API posts to the seen route with no body", () => {
    const api = read("./api.ts");
    expect(api).toMatch(/markSeen: \(runId: string\) =>[\s\S]{0,120}\/seen`,\s*\{ method: "POST" \}/);
  });
});
