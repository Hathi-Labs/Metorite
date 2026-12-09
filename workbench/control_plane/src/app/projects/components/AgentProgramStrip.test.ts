/**
 * AMR-18 (task 4301): the one suggestion chip of the program strip.
 *
 * The runner has no DOM, so the markup is checked with `renderToStaticMarkup`.
 * `AnchoredPanel` draws nothing before it measures, so the panel test renders
 * `AdviceBody`, the one body of the panel.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import type { MapAdvice } from "../lib/agentMap";
import { type ProgramGroup, waitShareFact } from "../lib/agentProgram";
import { AdviceBody, AgentProgramStrip, adviceToneClass } from "./AgentProgramStrip";

const groups: ProgramGroup[] = [
  { key: "now", label: "Now", facts: [{ key: "working", label: "Working", value: "3", filter: null }] },
  { key: "plan", label: "Plan", facts: [] },
];

const advice = (extra: Partial<MapAdvice> = {}): MapAdvice => ({
  kind: "route_approvals",
  subject_kind: "person",
  subject: "ann@x.test",
  subject_label: "ann@x.test",
  reason: "One person holds 5 of the 5 open approvals of this project.",
  action: "Route the approvals for this project to a second person.",
  numbers: { held: 5, total: 5, share: 1 },
  tone: "neutral",
  ...extra,
});

const strip = (props: Record<string, unknown>) =>
  renderToStaticMarkup(createElement(AgentProgramStrip, { groups, ...props }));

/** How many chips the markup holds. */
const chips = (html: string) => (html.match(/data-agent-advice=""/g) ?? []).length;

describe("AMR-18: the suggestion chip", () => {
  it("with an advice, one chip draws in the map line and in compact", () => {
    const map = strip({ advice: advice() });
    // One chip in each form of the map line: the wrap row and the ScrollStrip.
    const wrap = map.slice(map.indexOf('data-agent-program-line="wrap"'), map.indexOf('data-agent-program-line="scroll"'));
    const scroll = map.slice(map.indexOf('data-agent-program-line="scroll"'));
    expect(chips(wrap)).toBe(1);
    expect(chips(scroll)).toBe(1);
    // After the groups.
    expect(wrap.indexOf('data-agent-advice=""')).toBeGreaterThan(wrap.lastIndexOf("data-agent-program-group"));
    expect(map).toContain("Route the approvals for this project to a second person.");
    expect(map).toContain("cc-control");

    const phone = strip({ advice: advice(), compact: true });
    expect(chips(phone)).toBe(1);
    expect(phone).toContain("data-agent-program-advice");
    expect(phone.indexOf("data-agent-program-advice")).toBeGreaterThan(phone.lastIndexOf("data-agent-program-group"));
  });

  it("with no advice, no chip draws", () => {
    for (const html of [strip({}), strip({ advice: null }), strip({ advice: null, compact: true })]) {
      expect(chips(html)).toBe(0);
      expect(html).not.toContain("data-agent-program-advice");
    }
    // No read, no strip: the chip does not draw alone.
    expect(renderToStaticMarkup(createElement(AgentProgramStrip, { groups: [], advice: advice() }))).toBe("");
  });

  it("the reason is the title of the chip", () => {
    const html = strip({ advice: advice() });
    expect(html).toContain('title="One person holds 5 of the 5 open approvals of this project."');
    expect(html).toContain('aria-expanded="false"');
  });

  it("the popover holds the action and the numbers, and no start, assign or dispatch control", () => {
    const html = renderToStaticMarkup(createElement(AdviceBody, { advice: advice(), onDismiss: () => undefined }));
    expect(html).toContain("Route the approvals for this project to a second person.");
    expect(html).toContain("One person holds 5 of the 5 open approvals of this project.");
    expect(html).toContain("Held by one person");
    expect(html).toContain("Open approvals");
    expect(html).toContain("100%");
    expect(html).toContain('data-agent-advice-number="held"');
    // One button only: Dismiss.
    expect((html.match(/<button/g) ?? []).length).toBe(1);
    expect(html).toContain("Dismiss");
    // The words of the panel, with no markup.
    expect(html.replace(/<[^>]*>/g, " ")).not.toMatch(/\b(start|assign|dispatch)\b/i);
  });

  it("warn tone draws text-warning, neutral does not", () => {
    expect(adviceToneClass("warn")).toBe("text-warning");
    expect(adviceToneClass("neutral")).toBe("text-foreground");
    const warn = strip({ advice: advice({ kind: "quota_blocked", tone: "warn" }) });
    const neutral = strip({ advice: advice() });
    expect(warn).toContain("text-warning");
    expect(warn).toContain('data-agent-advice-tone="warn"');
    expect(neutral).not.toContain("text-warning");
  });

  it("builds from the primitives: no raw colour and no lucide import", () => {
    const src = readFileSync(join(__dirname, "AgentProgramStrip.tsx"), "utf-8");
    expect(src).not.toMatch(/from\s+["']lucide-react["']/);
    expect(src).not.toMatch(/#[0-9a-fA-F]{3,8}\b|rgb\(|hsl\(/);
  });
});

describe("AMR-16: the wait share fact", () => {
  const share = { share: 0.62, person_s: 620, agent_s: 380, runs: 8, finished_tasks: 5 };
  const flow = (admin: boolean): ProgramGroup[] => [
    { key: "flow", label: "Flow today", facts: [waitShareFact({ waitShare: share, admin })!] },
  ];

  it("draws the fact as text with one help control, in the map line and in compact", () => {
    for (const compact of [false, true]) {
      const html = renderToStaticMarkup(createElement(AgentProgramStrip, { groups: flow(true), compact }));
      expect(html).toContain('data-agent-program-fact="wait_share"');
      expect(html).toContain("Waits on people 62% of run time today");
      expect(html).toContain('aria-label="How Waits on people is counted"');
      // Plain text: no filter button, and no warning tone.
      expect(html).not.toContain("text-warning");
    }
  });

  it("the help holds the rule, the counts and, for a member, the reach", () => {
    // `AnchoredPanel` draws nothing before it measures, so the lines are checked on the fact.
    const member = waitShareFact({ waitShare: share, admin: false })!.help!;
    expect(member).toContain("Only the runs you can see.");
    expect(member).toContain("8 runs, 5 finished tasks.");
    expect(waitShareFact({ waitShare: share, admin: true })!.help).not.toContain("Only the runs you can see.");
    // The strip draws the help through the one help control, never a native title.
    const src = readFileSync(join(__dirname, "AgentProgramStrip.tsx"), "utf-8");
    expect(src).toMatch(/<InfoTip label=\{`How \$\{fact\.label\} is counted`\}/);
  });

  it("draws nothing for the fact when the read sends no figure", () => {
    const html = strip({});
    expect(html).not.toContain("wait_share");
    expect(html).not.toContain("of run time");
  });
});
