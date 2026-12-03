import { afterEach, describe, expect, it, vi } from "vitest";

import {
  type PairStore,
  type TriageVerdict,
  type TriageVerdictRow,
  isUndone,
  primaryAct,
  readVerdicts,
  rememberUndone,
  reportedLine,
  candidateLabel,
  reportsLine,
  rungChip,
  shownVerdicts,
  suggestedPlace,
  undoneKey,
  verdictLabel,
  verdictOfRow,
} from "./triageVerdict";

const P = "project-1";

function memoryStore(): PairStore & { data: Map<string, string> } {
  const data = new Map<string, string>();
  return {
    data,
    getItem: (key) => data.get(key) ?? null,
    setItem: (key, value) => void data.set(key, value),
  };
}

const dup: TriageVerdict = {
  task_id: "item-1",
  verdict: "duplicate_of",
  target_task_id: "bug-1",
  reason: "Same stack trace",
};
const related: TriageVerdict = {
  task_id: "item-2",
  verdict: "related_to",
  target_task_id: "bug-2",
  reason: "Same screen",
};
const fresh: TriageVerdict = {
  task_id: "item-3",
  verdict: "new",
  reason: "No match",
  suggested: { project_id: "p", epic_id: "e", rung: 0 },
};

/** Answer each fetch with *body* and *status*, and keep each URL. */
function stubFetch(status: number, body: unknown): string[] {
  const urls: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      urls.push(url);
      return new Response(JSON.stringify(body), {
        status,
        headers: { "Content-Type": "application/json" },
      });
    })
  );
  return urls;
}

const ROW_DUP: TriageVerdictRow = {
  task_id: "item-1",
  verdict: "duplicate_of",
  target_task_id: "bug-1",
  reason: "Same stack trace",
  suggested: null,
};
const ROW_NEW: TriageVerdictRow = {
  task_id: "item-3",
  verdict: "new",
  target_task_id: null,
  reason: null,
  suggested: { project_id: "p", epic_id: null, rung: 0 },
};

describe("the read of the route (SF-4d)", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("reads GET /projects/intake/verdicts for the project", async () => {
    const urls = stubFetch(200, { rows: [ROW_DUP] });
    expect(await readVerdicts("project 1")).toEqual([dup]);
    expect(urls).toEqual(["/api/projects/intake/verdicts?project_id=project+1"]);
  });

  it("answers no rows when the route has none (the flag off)", async () => {
    stubFetch(200, { rows: [] });
    expect(await readVerdicts(P)).toEqual([]);
  });

  it("throws on a failed read, so the rail draws no line", async () => {
    stubFetch(500, { detail: "boom" });
    await expect(readVerdicts(P)).rejects.toThrow();
  });

  it("maps a null target to absent, a null reason to '' and keeps only a present suggestion", () => {
    expect(verdictOfRow(ROW_NEW)).toEqual({
      task_id: "item-3",
      verdict: "new",
      reason: "",
      suggested: { project_id: "p", rung: 0 },
    });
    const bare = verdictOfRow({ ...ROW_NEW, suggested: { project_id: null, epic_id: null, rung: null } });
    expect(bare).not.toHaveProperty("suggested");
    expect(bare).not.toHaveProperty("target_task_id");
  });

  it("shows nothing with no verdict rows", () => {
    const shown = shownVerdicts(P, ["item-1", "item-2"], [], new Set(), memoryStore());
    expect(shown.size).toBe(0);
  });
});

describe("which verdicts show", () => {
  it("shows a verdict of a queued item only", () => {
    const shown = shownVerdicts(P, ["item-1"], [dup, related], new Set(), memoryStore());
    expect([...shown.keys()]).toEqual(["item-1"]);
  });

  it("hides a dismissed item", () => {
    const shown = shownVerdicts(P, ["item-1"], [dup], new Set(["item-1"]), memoryStore());
    expect(shown.size).toBe(0);
  });

  it("drops a verdict that names the item as its own candidate", () => {
    const self = { ...dup, target_task_id: "item-1" };
    expect(shownVerdicts(P, ["item-1"], [self], new Set(), memoryStore()).size).toBe(0);
  });

  it("never offers an undone pair again, and offers another bug", () => {
    const store = memoryStore();
    rememberUndone({ projectId: P, taskId: "item-1", targetId: "bug-1" }, store);
    expect(shownVerdicts(P, ["item-1"], [dup], new Set(), store).size).toBe(0);
    const other = { ...dup, target_task_id: "bug-9" };
    expect(shownVerdicts(P, ["item-1"], [other], new Set(), store).get("item-1")).toEqual(other);
  });

  it("lets the newest row of an item win", () => {
    const newer = { ...dup, reason: "Newer" };
    const shown = shownVerdicts(P, ["item-1"], [dup, newer], new Set(), memoryStore());
    expect(shown.get("item-1")?.reason).toBe("Newer");
  });
});

describe("the primary act", () => {
  it("attaches a duplicate to its known bug", () => {
    expect(primaryAct(dup)).toEqual({ kind: "attach", targetId: "bug-1" });
  });

  it("accepts a new bug", () => {
    expect(primaryAct(fresh)).toEqual({ kind: "accept_new" });
  });

  it("has no act for a related task, and says why", () => {
    const act = primaryAct(related);
    expect(act.kind).toBe("none");
  });

  it("has no act for a duplicate with no candidate", () => {
    expect(primaryAct({ ...dup, target_task_id: undefined }).kind).toBe("none");
  });
});

describe("the words", () => {
  it("names each verdict with a shared Badge tone", () => {
    expect(verdictLabel("duplicate_of")).toEqual({ word: "Duplicate", tone: "warning" });
    expect(verdictLabel("related_to")).toEqual({ word: "Related", tone: "info" });
    expect(verdictLabel("new")).toEqual({ word: "New bug", tone: "neutral" });
    // A verdict kind is a status: no tone of the three follows the accent of the member.
    for (const kind of ["duplicate_of", "related_to", "new"] as const) {
      expect(verdictLabel(kind).tone).not.toBe("primary");
    }
  });

  it("counts the reports", () => {
    expect(reportedLine(1)).toBe("Reported once");
    expect(reportedLine(3)).toBe("Reported 3 times");
  });

  it("names the current reports of a known bug", () => {
    expect(reportsLine(1)).toBe("1 report");
    expect(reportsLine(2)).toBe("2 reports");
  });

  it("labels a candidate as '#N title'", () => {
    expect(candidateLabel(42, "Login fails")).toBe("#42 Login fails");
    expect(candidateLabel(null, "Login fails")).toBe("Login fails");
  });

  it("states the suggested place with only what reads", () => {
    expect(suggestedPlace("Payments", "Checkout bugs")).toBe("Suggested: Payments > Checkout bugs");
    expect(suggestedPlace("Payments", null)).toBe("Suggested: Payments");
    expect(suggestedPlace(undefined, "Checkout bugs")).toBe("Suggested: Checkout bugs");
    expect(suggestedPlace(null, undefined)).toBeNull();
  });

  it("gives rung 0 the danger tone and another rung the neutral tone", () => {
    expect(rungChip(fresh)).toEqual({ word: "Rung 0", tone: "destructive" });
    expect(rungChip({ ...fresh, suggested: { rung: 3 } })).toEqual({ word: "Rung 3", tone: "neutral" });
    expect(rungChip({ ...fresh, suggested: {} })).toBeNull();
    expect(rungChip(dup)).toBeNull();
  });
});

describe("the undone memory", () => {
  it("keeps the pairs under one key per project", () => {
    const store = memoryStore();
    const pair = { projectId: P, taskId: "item-1", targetId: "bug-1" };
    expect(isUndone(pair, store)).toBe(false);
    rememberUndone(pair, store);
    rememberUndone(pair, store);
    expect(isUndone(pair, store)).toBe(true);
    expect(JSON.parse(store.data.get(undoneKey(P)) ?? "[]")).toEqual(["item-1>bug-1"]);
    expect(undoneKey(P)).toBe("cc-triage-undone:project-1");
    expect(isUndone({ ...pair, projectId: "project-2" }, store)).toBe(false);
  });

  it("fails open when the store throws or holds junk", () => {
    const broken: PairStore = {
      getItem: () => {
        throw new Error("blocked");
      },
      setItem: () => {
        throw new Error("full");
      },
    };
    const pair = { projectId: P, taskId: "item-1", targetId: "bug-1" };
    expect(() => rememberUndone(pair, broken)).not.toThrow();
    expect(isUndone(pair, broken)).toBe(false);
    const junk = memoryStore();
    junk.data.set(undoneKey(P), "{not json");
    expect(isUndone(pair, junk)).toBe(false);
    expect(isUndone(pair, null)).toBe(false);
  });

  it("works with no browser storage at all", () => {
    const pair = { projectId: P, taskId: "item-1", targetId: "bug-1" };
    expect(() => rememberUndone(pair)).not.toThrow();
    expect(isUndone(pair)).toBe(false);
  });
});
