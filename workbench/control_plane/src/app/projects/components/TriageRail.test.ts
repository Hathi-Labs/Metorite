import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import type { TriageVerdict } from "../lib/triageVerdict";
import { AttachedNote, TriageRail, TriageVerdictLine } from "./TriageRail";

const noop = () => {};

function line(verdict: TriageVerdict | undefined, candidateTitle?: string): string {
  return renderToStaticMarkup(
    createElement(TriageVerdictLine, {
      verdict,
      candidateTitle,
      onAccept: noop,
      onDismiss: noop,
    })
  );
}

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

describe("the verdict line", () => {
  it("draws a duplicate with its reason, its candidate and two acts", () => {
    const out = line(
      { task_id: "i", verdict: "duplicate_of", target_task_id: "bug-1", reason: "Same stack trace" },
      "Login fails on Safari"
    );
    expect(out).toContain('data-triage-verdict="duplicate_of"');
    expect(out).toContain("Duplicate");
    expect(out).toContain("Same stack trace");
    expect(out).toContain('data-triage-candidate="bug-1"');
    expect(out).toContain("Login fails on Safari");
    expect(out).toContain("Accept duplicate");
    expect(out).toContain("Dismiss");
    // The line wraps on a phone, so both acts stay in reach.
    expect(out).toContain("flex-wrap");
    expect(out).not.toMatch(/<button[^>]*disabled=""[^>]*>.*Accept duplicate/);
  });

  it("names a loading candidate without its id", () => {
    const out = line({
      task_id: "i",
      verdict: "duplicate_of",
      target_task_id: "bug-1",
      reason: "r",
    });
    expect(out).toContain("Loading the task…");
  });

  it("draws a related task as a suggestion with Accept disabled", () => {
    const out = line(
      { task_id: "i", verdict: "related_to", target_task_id: "t-2", reason: "Same screen" },
      "Checkout redesign"
    );
    expect(out).toContain("Related");
    expect(out).toContain("A related task is a suggestion.");
    expect(out).toMatch(/<button[^>]*disabled=""[^>]*>.*?Accept</);
  });

  it("draws a new bug with its suggested rung", () => {
    const out = line({ task_id: "i", verdict: "new", reason: "No match", suggested: { rung: 0 } });
    expect(out).toContain("New bug");
    expect(out).toContain("Suggested rung 0");
    expect(out).toContain("Accept as new");
    expect(out).not.toContain("data-triage-candidate");
  });

  it("writes no hard-coded colour", () => {
    const out = line(
      { task_id: "i", verdict: "duplicate_of", target_task_id: "b", reason: "r" },
      "t"
    );
    expect(out).not.toMatch(/#[0-9a-f]{3,6}\b|rgb\(|hsl\(/i);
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
