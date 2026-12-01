import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { type TriageVerdict, verdictOfRow, verdictsOrNone } from "../lib/triageVerdict";
import { AttachedNote, TriageRail, TriageVerdictLine } from "./TriageRail";

const noop = () => {};

type LineProps = Parameters<typeof TriageVerdictLine>[0];

function line(verdict: TriageVerdict | undefined, extra: Partial<LineProps> = {}): string {
  return renderToStaticMarkup(
    createElement(TriageVerdictLine, { verdict, onAccept: noop, onDismiss: noop, ...extra })
  );
}

const DUP: TriageVerdict = {
  task_id: "i",
  verdict: "duplicate_of",
  target_task_id: "bug-1",
  reason: "Same stack trace",
};
const RELATED: TriageVerdict = {
  task_id: "i",
  verdict: "related_to",
  target_task_id: "t-2",
  reason: "Same screen",
};
const NEW0: TriageVerdict = {
  task_id: "i",
  verdict: "new",
  reason: "No match",
  suggested: { project_id: "proj-zz9", epic_id: "epic-zz9", rung: 0 },
};

/** The <button> elements of a render, as their text. */
function buttons(out: string): string[] {
  return [...out.matchAll(/<button[^>]*>(.*?)<\/button>/g)].map((m) =>
    m[1].replace(/<[^>]+>/g, "")
  );
}

/** The class of the badge that holds a word, as the render wrote it. */
function badgeClass(out: string, word: string): string {
  const m = out.match(new RegExp(`<span class="([^"]*)"[^>]*>(?:<svg.*?</svg>)?${word}</span>`));
  return m ? m[1] : "";
}

describe("a verdict kind is a status: its hue does not follow the accent", () => {
  it("draws the New bug badge with a fixed tone, never primary", () => {
    const cls = badgeClass(line(NEW0), "New bug");
    expect(cls).not.toBe("");
    expect(cls).not.toMatch(/\bprimary\b|text-primary|bg-primary/);
  });

  it("draws Duplicate and Related with fixed tones too", () => {
    for (const [v, word] of [[DUP, "Duplicate"], [RELATED, "Related"]] as const) {
      const cls = badgeClass(line(v, { candidate: { number: 7, title: "x" } }), word);
      expect(cls).not.toBe("");
      expect(cls).not.toMatch(/text-primary|bg-primary/);
    }
  });
});

describe("the rail with no verdict rows (dark)", () => {
  it("draws no verdict line", () => {
    expect(line(undefined)).toBe("");
  });

  it("draws what it drew before: nothing until the queue loads", () => {
    const out = renderToStaticMarkup(
      createElement(TriageRail, { projectId: "p", statuses: [] })
    );
    expect(out).toBe("");
  });
});

describe("a verdict from a route row (SF-4d)", () => {
  it("draws the line of a duplicate row of GET /projects/intake/verdicts", () => {
    const verdict = verdictOfRow({
      task_id: "i",
      verdict: "duplicate_of",
      target_task_id: "bug-1",
      reason: "Same stack trace",
      suggested: null,
    });
    const out = line(verdict, { candidate: { number: 42, title: "Login fails" }, reportCount: 2 });
    expect(out).toContain('data-triage-verdict="duplicate_of"');
    expect(out).toContain("Same stack trace");
    expect(out).toContain(", 2 reports");
    expect(buttons(out)).toEqual(["#42 Login fails", "Accept duplicate", "Dismiss suggestion"]);
  });

  it("draws a new row with a null reason and no suggestion, and never writes null", () => {
    const out = line(
      verdictOfRow({ task_id: "i", verdict: "new", target_task_id: null, reason: null, suggested: null })
    );
    expect(out).toContain('data-triage-verdict="new"');
    expect(out).not.toContain("null");
    expect(out).not.toContain("Suggested:");
    expect(out).not.toContain("data-triage-rung");
  });

  it("draws what it drew before when the read fails: the rail reads through verdictsOrNone", async () => {
    const failing = async () => {
      throw new Error("the route failed");
    };
    expect(await verdictsOrNone(failing, "p")).toEqual([]);
    // The rail's load reads the verdicts through the wrapper, never bare.
    const src = readFileSync(fileURLToPath(new URL("./TriageRail.tsx", import.meta.url)), "utf8");
    expect(src).toContain("setVerdicts(await verdictsOrNone(readVerdicts, projectId))");
    const row: TriageVerdict = { task_id: "i", verdict: "new", reason: "x" };
    expect(await verdictsOrNone(async () => [row], "p")).toEqual([row]);
    const out = renderToStaticMarkup(
      createElement(TriageRail, { projectId: "p", statuses: [], readVerdicts: failing })
    );
    expect(out).toBe("");
  });
});

describe("a duplicate", () => {
  const out = line(DUP, { candidate: { number: 42, title: "Login fails on Safari" }, reportCount: 2 });

  it("names the known bug as '#N title' in a button that opens it", () => {
    expect(out).toContain("Same as");
    expect(out).toMatch(/<button[^>]*data-triage-candidate="bug-1"[^>]*>#42 Login fails on Safari<\/button>/);
    expect(out).toContain('aria-label="Open #42 Login fails on Safari"');
  });

  it("shows the current report count from the supplied read", () => {
    expect(out).toContain(", 2 reports");
  });

  it("shows no count when the read gave none", () => {
    const bare = line(DUP, { candidate: { number: 42, title: "x" } });
    expect(bare).not.toContain("data-triage-reports");
    expect(bare).not.toContain("report");
  });

  it("has Accept duplicate and Dismiss suggestion", () => {
    expect(buttons(out)).toEqual(["#42 Login fails on Safari", "Accept duplicate", "Dismiss suggestion"]);
    expect(out).toContain('aria-label="Dismiss suggestion"');
    // The line wraps on a phone, so both acts stay in reach.
    expect(out).toContain("flex-wrap");
  });

  it("names a loading candidate without its id", () => {
    expect(line(DUP)).toContain("Loading the task…");
  });
});

describe("a related task", () => {
  const out = line(RELATED, { candidate: { number: 7, title: "Checkout redesign" } });

  it("has no verdict button, only the title link and Dismiss suggestion", () => {
    expect(buttons(out)).toEqual(["#7 Checkout redesign", "Dismiss suggestion"]);
    expect(out).not.toContain("Accept");
  });

  it("keeps the sentence", () => {
    expect(out).toContain("A related task is a suggestion. Open it, then rule on this item.");
    expect(out).toContain("Related");
  });

  it("shows no report count", () => {
    expect(line(RELATED, { candidate: { number: 7, title: "x" }, reportCount: 4 })).not.toContain("reports");
  });
});

describe("a new bug", () => {
  it("shows where to file it and a danger chip for rung 0", () => {
    const out = line(NEW0, { suggestedProject: "Payments", suggestedEpic: "Checkout bugs" });
    expect(out).toContain("Suggested: Payments &gt; Checkout bugs");
    expect(out).toContain('data-triage-rung="destructive"');
    expect(out).toContain("Rung 0");
    expect(out).not.toContain("data-triage-candidate");
    expect(buttons(out)).toEqual(["Accept as new", "Dismiss suggestion"]);
  });

  it("uses the neutral tone for another rung", () => {
    const out = line({ ...NEW0, suggested: { rung: 2 } });
    expect(out).toContain('data-triage-rung="neutral"');
    expect(out).not.toContain('data-triage-rung="destructive"');
  });

  it("hides what the member cannot read, and never shows an id", () => {
    const out = line(NEW0, { suggestedProject: "Payments" });
    expect(out).toContain("Suggested: Payments");
    expect(out).not.toContain("&gt;");
    expect(line(NEW0)).not.toContain("Suggested:");
    expect(line(NEW0)).not.toMatch(/proj-zz9|epic-zz9/);
  });
});

describe("the look", () => {
  it("writes no hard-coded colour", () => {
    const out = line(DUP, { candidate: { number: 1, title: "t" }, reportCount: 2 });
    expect(out).not.toMatch(/#[0-9a-f]{6}\b|rgb\(|hsl\(/i);
  });
});

describe("the note after an attach", () => {
  it("names the bug, the count and the Undo", () => {
    const out = renderToStaticMarkup(
      createElement(AttachedNote, { targetTitle: "Login fails", count: 3, onUndo: noop })
    );
    expect(out).toContain("Attached to Login fails.");
    expect(out).toContain("Reported 3 times");
    expect(out).toContain("Undo");
    expect(out).toContain('role="status"');
  });
});

describe("the item row on a phone (TRG-1)", () => {
  const src = readFileSync(fileURLToPath(new URL("./TriageRail.tsx", import.meta.url)), "utf8");
  const row = src.slice(src.indexOf("<li key={item.id}"), src.indexOf("togglePicker(item.id, \"accept\")"));
  // The first class list is the one of the <li>, and the rest are inside it.
  const classes = [...row.matchAll(/className="([^"]*)"/g)].slice(1).map((m) => m[1].split(" "));

  it("wraps, so the acts drop below the title on a narrow width", () => {
    expect(classes[0]).toContain("flex-wrap");
  });

  it("gives the title a width of its own, so it cannot collapse to zero", () => {
    const title = classes[1];
    expect(title).toEqual(expect.arrayContaining(["min-w-0", "grow", "basis-40"]));
    expect(title).not.toContain("flex-1"); // flex-1 sets a basis of zero
  });

  it("never lets the project name of a duplicate hit take the hit title", () => {
    expect(src).toContain('<span className="min-w-0 truncate">{hit.title}</span>');
    expect(src).toContain("ml-auto max-w-1/2 shrink-0 truncate");
  });

  it("lets the four acts wrap inside the row", () => {
    const group = classes[classes.length - 1];
    expect(group).toEqual(expect.arrayContaining(["flex-wrap", "max-w-full"]));
  });
});
