/**
 * The placement rule of a turn (spec `projects_ai_chat.md` §24, owner
 * 2026-10-08): where a read, a write, an ask and an answer card draw.
 *
 * Mutations this file catches (R7), each run red before the change:
 *
 * - a tool a card file draws is dropped from `PLACEMENT` -> "every tool a
 *   card file draws is classified";
 * - a `skill-projects` export is dropped from `PLACEMENT` -> "every
 *   skill-projects tool is classified" (the Python twin also checks classes);
 * - `ProjectToolCards` draws a read in the flow again -> "a read draws in
 *   its step, and never as a card after the answer";
 * - the trail drops `evidenceFor` -> "the owner's turn: the four reads sit in
 *   the steps";
 * - a write moves into the trail -> "a write draws in the flow";
 * - `genUiPlacement` reads a picker as an answer -> "a picker, a form and a
 *   button are asks".
 * - `MessageBubble` draws every card after all the text again -> "the
 *   follow-up to a picked option draws below the picker" (owner report,
 *   2026-10-09; the Playwright twin is `e2e/genui-option-picker.spec.ts`);
 * - the memo comparator drops `onHitlRespond` -> "a new answer handler
 *   reaches the bubble".
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));

import { CRM_CARD_TOOLS } from "@/components/crm/CrmEvidence";
import EmailToolCards, { EMAIL_CARD_TOOLS, emailEvidence } from "@/components/email/EmailToolCards";
import MessageBubble from "@/components/MessageBubble";
import type { ToolEvent } from "@/components/MarkdownMessage";
import ProjectToolCards, { PROJECT_CARD_TOOLS, projectEvidence } from "@/components/projects/ProjectToolCards";
import TaskToolCards, { TASK_CARD_TOOLS, taskEvidence } from "@/components/tasks/TaskToolCards";
import { PROFILE_CARD_TOOLS } from "@/components/profile/ProfileToolCards";
import { STUDIO_CARD_TOOLS } from "@/lib/studio/studioCardState";
import { RECORDS_CARD_TOOLS } from "@/lib/studio/recordsCard";
import { MAP_CARD_TOOLS } from "@/lib/maps/card";
import { ToolStepRow, TrailStartsOpen } from "@/components/ThinkingContainer";
import {
  CACHED_SEGMENTS_MAX_CHARS,
  PLACEMENT,
  genUiFlow,
  segmentsForCache,
  genUiPlacement,
  isEvidenceTool,
  placementOf,
} from "@/lib/chatPlacement";
import { OWNER_PICKER, OWNER_READS, ownerTurn } from "@/lib/ownerTurn.fixture";

const ROOT = fileURLToPath(new URL("../../../..", import.meta.url));

const ID = "0f8fad5b-d9cb-469f-a165-70867728950e";

function ev(name: string, result: string, status: ToolEvent["status"] = "done"): ToolEvent {
  return { id: `e-${name}`, name, args: {}, result, status, startedAt: 1, endedAt: 2 };
}

describe("one map classifies every tool a card file draws", () => {
  it("every tool a card file draws is classified", () => {
    const unnamed = [
      ...PROJECT_CARD_TOOLS, ...TASK_CARD_TOOLS, ...EMAIL_CARD_TOOLS, ...CRM_CARD_TOOLS, ...PROFILE_CARD_TOOLS,
      ...STUDIO_CARD_TOOLS, ...RECORDS_CARD_TOOLS, ...MAP_CARD_TOOLS,
    ].filter((n) => placementOf(n) === undefined);
    expect(unnamed).toEqual([]);
  });

  it("a Studio record write asks the member: its card waits (STU-B2c-2c)", () => {
    for (const n of STUDIO_CARD_TOOLS) expect(placementOf(n), n).toBe("ask");
  });

  it("the map of the chat is an answer card (STU-MAPS MAPS-1b-i)", () => {
    for (const n of MAP_CARD_TOOLS) expect(placementOf(n), n).toBe("answer");
  });

  it("a Studio records read draws its live table as an answer card (STU-F5a)", () => {
    for (const n of RECORDS_CARD_TOOLS) expect(placementOf(n), n).toBe("answer");
  });

  it("every skill-projects tool is classified", () => {
    // `__all__` is the tool surface (`skill_projects/__init__.py`). The
    // Python twin, `test_chat_placement_classes.py`, also checks each class.
    const init = readFileSync(join(ROOT, "apps/skills/skill-projects/skill_projects/__init__.py"), "utf8");
    const names = new Set<string>();
    for (const block of init.matchAll(/from skill_projects\.\w+ import \(([^)]*)\)/g)) {
      for (const n of block[1].split(",")) if (n.trim()) names.add(n.trim());
    }
    for (const one of init.matchAll(/from skill_projects\.\w+ import (\w+(?:, \w+)*)\n/g)) {
      for (const n of one[1].split(",")) if (n.trim()) names.add(n.trim());
    }
    expect(names.size).toBeGreaterThan(80);
    expect([...names].filter((n) => placementOf(n) === undefined)).toEqual([]);
  });

  it("names each tool once, in one of four kinds", () => {
    expect(new Set(Object.values(PLACEMENT))).toEqual(new Set(["ask", "evidence", "write", "answer"]));
    expect(placementOf("skill_projects.list_tasks")).toBe("evidence");
    expect(placementOf("projects__create_task")).toBe("write");
    // WS-48: the narrowing tool of every data agent is a read.
    expect(placementOf("narrow_and_read")).toBe("evidence");
    // PZ-27: the interview tool is a write, so its receipt draws (PZ-26 added it).
    expect(placementOf("profile_interview")).toBe("write");
    expect(placementOf("no_such_tool")).toBeUndefined();
  });

  it("no card file guesses a placement from a name", () => {
    // The map is the one place. A regex on a tool name in a card file is the
    // defect this module replaced.
    const files = [
      "components/projects/ProjectToolCards.tsx",
      "components/tasks/TaskToolCards.tsx",
      "components/email/EmailToolCards.tsx",
      "components/crm/CrmEvidence.tsx",
      "components/ThinkingContainer.tsx",
      // STU-F6a: the skill offer maps a call through the `tool` of a catalog
      // row, never through a pattern on its name.
      "components/studio/SkillOfferCard.tsx",
      "lib/studio/skillOffer.ts",
    ];
    for (const f of files) {
      const src = readFileSync(join(ROOT, "workbench/control_plane/src", f), "utf8");
      expect(src, f).not.toMatch(/\/\^?\(?(?:list|find|get|read)[_|]/);
    }
  });
});

describe("a read draws in its step, and never as a card after the answer", () => {
  const list = ev("list_tasks", `Tasks (1 total):\n- #7 «Fix the extruder» · unassigned\n  full_id: ${ID}`);
  const created = ev("create_task", `Created #9 «Call» in «Ops».\n  full_id: ${ID}`);

  it("a Projects read has a step receipt and no flow card", () => {
    expect(renderToStaticMarkup(createElement(ProjectToolCards, { toolEvents: [list] }))).toBe("");
    const html = renderToStaticMarkup(createElement("div", null, projectEvidence(list)));
    expect(html).toContain("Fix the extruder");
  });

  it("a write draws in the flow, and has no step receipt", () => {
    const html = renderToStaticMarkup(createElement(ProjectToolCards, { toolEvents: [created] }));
    expect(html).toContain("Task created");
    expect(projectEvidence(created)).toBeNull();
  });

  it("a Tasks read and an email read draw in the step too", () => {
    const mine = ev("my_tasks_list", `[NEXT·me] "Ship it" · due today\n  full_id: ${ID}`);
    expect(renderToStaticMarkup(createElement(TaskToolCards, { toolEvents: [mine] }))).toBe("");
    expect(taskEvidence(mine)).not.toBeNull();
    const labels = ev("list_labels", "Labels (1):\n- Finance");
    expect(renderToStaticMarkup(createElement(EmailToolCards, { toolEvents: [labels] }))).toBe("");
    expect(emailEvidence(labels)).not.toBeNull();
  });

  it("a step with a receipt opens to it, in place of the raw output", () => {
    const html = renderToStaticMarkup(
      createElement(ToolStepRow, { event: list, open: true, evidence: projectEvidence(list) }),
    );
    expect(html).toContain("data-step-evidence");
    expect(html).toContain("Fix the extruder");
    expect(html).not.toContain("full_id");
    expect(html).not.toContain("data-step-output");
  });

  it("a closed step with a receipt shows that it opens", () => {
    const html = renderToStaticMarkup(
      createElement(ToolStepRow, { event: list, open: false, evidence: projectEvidence(list) }),
    );
    expect(html).toContain("data-step-has-evidence");
    expect(html).not.toContain("Fix the extruder");
  });
});

describe("the owner's turn (2026-10-08)", () => {
  const [, turn] = ownerTurn({ live: true });
  // The trail as a member sees it once they open it (it starts closed).
  const html = renderToStaticMarkup(
    createElement(TrailStartsOpen.Provider, { value: true }, createElement(MessageBubble, { message: turn, sessionId: "s1" })),
  );

  it("the four reads sit in the steps, as four steps that open", () => {
    expect(html.match(/data-step-has-evidence/g)?.length).toBe(OWNER_READS.length);
    for (const e of OWNER_READS) expect(isEvidenceTool(e.name)).toBe(true);
  });

  it("no read draws as a card after the answer", () => {
    // The receipts the owner saw: "Projects", "Vocabulary", "Tasks (10)" and
    // "Task dataset". Each was a card with a title in the flow.
    for (const title of ["Tasks (10)", "Task dataset", ">Vocabulary<", ">Projects<"]) {
      expect(html).not.toContain(title);
    }
    expect(html).not.toContain(" | status_category | ");
  });

  it("the picker is the last element of the turn", () => {
    const pick = html.indexOf('data-chat-ask="genui:req-tags-1"');
    expect(pick).toBeGreaterThan(html.indexOf('data-trail=""'));
    expect(html.slice(pick)).not.toContain("data-step-");
  });
});

describe("a picker, a form and a button are asks", () => {
  it("a card with only a typed-action button has a control", () => {
    expect(genUiPlacement({ type: "card", children: [{ type: "button", props: { label: "Go", action: { id: "task.complete" } } }] })).toBe("ask");
  });

  it("reads the spec, never the tool name", () => {
    expect(genUiPlacement(OWNER_PICKER)).toBe("ask");
    expect(genUiPlacement({ type: "template", props: { name: "formCard", data: {} } })).toBe("ask");
    expect(genUiPlacement({ type: "card", children: [{ type: "button", props: { label: "Go", action: "go" } }] })).toBe("ask");
    expect(genUiPlacement({ hitl: true, request_id: "r", type: "text", props: { text: "x" } })).toBe("ask");
    expect(genUiPlacement({ type: "template", props: { name: "statDashboard", data: {} } })).toBe("answer");
    expect(genUiPlacement({ type: "template", props: { name: "dataGrid", data: {} } })).toBe("answer");
    expect(genUiPlacement(null)).toBe("answer");
  });
});

describe("a card keeps its place in the order the turn streamed (2026-10-09)", () => {
  const segs = (...texts: string[]) => texts.map((text, i) => ({ id: `m-${i}`, text }));

  it("no stamp keeps the old order: all the text, then all the cards", () => {
    expect(genUiFlow(segs("a", "b"), [undefined])).toBeNull();
    expect(genUiFlow(undefined, [])).toBeNull();
  });

  it("text that streamed after a card draws below it", () => {
    expect(genUiFlow(segs("Before.", "After."), [1])).toEqual([
      { kind: "text", text: "Before." },
      { kind: "cards", indexes: [0] },
      { kind: "text", text: "After." },
    ]);
  });

  it("a stamped card is in the flow before any text follows it, so it never remounts", () => {
    // Before the follow-up and after it, the card is the block right after
    // the head text. A layout that changed only when the follow-up began
    // would remount the picker and lose the choice it shows.
    const before = genUiFlow(segs("Before."), [1])!;
    const after = genUiFlow(segs("Before.", "After."), [1])!;
    expect(before[1]).toEqual({ kind: "cards", indexes: [0] });
    expect(after[1]).toEqual(before[1]);
  });

  it("joins the text between two cards, drops empty segments, and puts unstamped cards last", () => {
    expect(genUiFlow(segs("One.", "", "Two.", "Three."), [1, 3, undefined])).toEqual([
      { kind: "text", text: "One." },
      { kind: "cards", indexes: [0] },
      { kind: "text", text: "Two." },
      { kind: "cards", indexes: [1] },
      { kind: "text", text: "Three." },
      { kind: "cards", indexes: [2] },
    ]);
  });

  it("a card first, with no head text, leads the flow", () => {
    expect(genUiFlow(segs("After."), [0])).toEqual([
      { kind: "cards", indexes: [0] },
      { kind: "text", text: "After." },
    ]);
  });

  it("the follow-up to a picked option draws below the picker", () => {
    const picker = {
      type: "template",
      props: { name: "optionPicker", data: { title: "How should we forward it?", options: [{ id: "a", label: "Forward" }] } },
      request_id: "req-fwd",
    };
    const message = {
      id: "a1", role: "assistant" as const, content: "", timestamp: 1, streaming: false,
      segments: segs("The email has a PDF.", "Done. I forwarded it."),
      customEvents: [{ name: "generative_ui", value: picker, segmentCutoff: 1 }],
    };
    const html = renderToStaticMarkup(createElement(MessageBubble, { message, sessionId: "s1" }));
    const head = html.indexOf("The email has a PDF.");
    const card = html.indexOf('data-chat-ask="genui:req-fwd"');
    const follow = html.indexOf("Done. I forwarded it.");
    expect(head).toBeGreaterThan(-1);
    expect(card).toBeGreaterThan(head);
    expect(follow).toBeGreaterThan(card);
  });

  it("stamps and no segments keep the old layout (a cached turn, P1-a)", () => {
    expect(genUiFlow(undefined, [2])).toBeNull();
    expect(genUiFlow([], [0])).toBeNull();
  });

  it("a cached turn with stamps and no segments draws its text AND its card (P1-a)", () => {
    // The local cache of the first build kept the stamps and dropped the
    // segments, so the flow drew the card alone and the answer vanished.
    const picker = {
      type: "template",
      props: { name: "optionPicker", data: { title: "How should we forward it?", options: [{ id: "a", label: "Forward" }] } },
      request_id: "req-cached",
    };
    const message = {
      id: "a2", role: "assistant" as const, timestamp: 1, streaming: false,
      content: "The email has a PDF.\n\nDone. I forwarded it.",
      customEvents: [{ name: "generative_ui", value: picker, segmentCutoff: 2 }],
    };
    const html = renderToStaticMarkup(createElement(MessageBubble, { message, sessionId: "s1" }));
    expect(html).toContain("The email has a PDF.");
    expect(html).toContain("Done. I forwarded it.");
    expect(html.indexOf('data-chat-ask="genui:req-cached"')).toBeGreaterThan(html.indexOf("Done. I forwarded it."));
  });

  it("the cache keeps segments only for a stamped card, and only when small", () => {
    const stamped = [{ name: "generative_ui", value: {}, segmentCutoff: 1 }];
    expect(segmentsForCache(segs("a", "b"), stamped)).toEqual(segs("a", "b"));
    const unstamped: { name: string; value: unknown; segmentCutoff?: number }[] = [{ name: "generative_ui", value: {} }];
    expect(segmentsForCache(segs("a"), unstamped)).toBeUndefined();
    // Every CUSTOM event carries a stamp. Only a card places itself by it
    // (review round 2, P3).
    const notACard = [{ name: "artifact_created", value: {}, segmentCutoff: 1 }];
    expect(segmentsForCache(segs("a"), notACard)).toBeUndefined();
    expect(segmentsForCache(undefined, stamped)).toBeUndefined();
    expect(segmentsForCache([{ id: "x", text: "y".repeat(CACHED_SEGMENTS_MAX_CHARS + 1) }], stamped)).toBeUndefined();
    const src = readFileSync(join(ROOT, "workbench/control_plane/src/components/AgentChat.tsx"), "utf-8");
    expect(src.match(/segments: segmentsForCache\(m\.segments, m\.customEvents\)/g)?.length).toBe(2);
  });

  it("an answered picker draws as sent after a reload, from the run's own record (P2-c)", () => {
    const rid = "0123456789abcdef0123456789abcdef";
    const picker = {
      type: "template",
      props: { name: "optionPicker", data: { title: "How?", options: [
        { id: "a", label: "Forward" }, { id: "b", label: "Send a link" }] } },
      request_id: rid,
    };
    const message = {
      id: "a3", role: "assistant" as const, content: "", timestamp: 1, streaming: false,
      segments: segs("Pick one."),
      toolEvents: [{ id: "t1", name: "emit_generative_ui", args: {}, status: "done" as const,
        result: JSON.stringify({ ok: true, response: "Selected: Send a link", request_id: rid }) }],
      customEvents: [{ name: "generative_ui", value: picker, segmentCutoff: 1 }],
    };
    const html = renderToStaticMarkup(createElement(MessageBubble, { message, sessionId: "s1" }));
    expect(html).toContain(">Sent<");
    expect(html).toMatch(/aria-pressed="true"[^>]*>(?:(?!<\/button>).)*Send a link/);
    expect(html.match(/<button[^>]*disabled=""[^>]*aria-pressed/g)?.length).toBe(2);
  });

  it("a live answer of this session locks the card too (P2-c)", () => {
    const rid = "fedcba9876543210fedcba9876543210";
    const picker = {
      type: "template",
      props: { name: "optionPicker", data: { options: [{ id: "a", label: "Forward" }] } },
      request_id: rid,
    };
    const message = {
      id: "a4", role: "assistant" as const, content: "", timestamp: 1, streaming: true,
      segments: segs("Pick one."),
      customEvents: [{ name: "generative_ui", value: picker, segmentCutoff: 1 }],
    };
    const html = renderToStaticMarkup(createElement(MessageBubble, {
      message, sessionId: "s1", askAnswers: new Map([[rid, "Selected: Forward"]]) }));
    expect(html).toContain(">Sent<");
    expect(html).toContain('aria-pressed="true"');
  });

  it("a new answer handler reaches the bubble", () => {
    // Left out of the memo, the bubble kept the handler of the render when
    // the card arrived, with a stale `submitText` inside it.
    const compare = (MessageBubble as unknown as { compare: (a: object, b: object) => boolean }).compare;
    const message = { id: "a1", role: "assistant" as const, content: "x", timestamp: 1 };
    const base = { message, sessionId: "s1" };
    expect(compare({ ...base, onHitlRespond: () => {} }, { ...base, onHitlRespond: () => {} })).toBe(false);
    const same = () => {};
    expect(compare({ ...base, onHitlRespond: same }, { ...base, onHitlRespond: same })).toBe(true);
  });
});
