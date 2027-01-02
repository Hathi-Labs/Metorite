/**
 * STU-CHAT (task 5842): in a Studio build thread the trail is a coding surface (D1 to D6). In every
 * other chat it is main's closed trail (`trailOffArm.test.tsx` holds main's markup).
 *
 * Mutation: start the coding trail closed, draw a problem line in `text-destructive` on the black
 * block, or put the model's words before a step in the answer. A case turns red.
 */
import { readFileSync } from "node:fs";
import { createElement, type ReactElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterAll, beforeAll, describe, expect, it, vi } from "vitest";

import MarkdownMessage, { type ToolEvent } from "@/components/MarkdownMessage";
import MessageBubble from "@/components/MessageBubble";
import type { ChatMessage } from "@/lib/chatStore";
import CodingTrail, { CodingStepRow, DIFF_LINES, FileDiff, WAITING_LINE } from "@/components/studio/CodingTrail";
import {
  FINISHED_TURN,
  NOW,
  RUNNING_SEGMENTS,
  RESULT_CARD,
  RUNNING_TURN,
  SAVE_APPROVED,
  SAVE_CUT,
  SAVE_NEW,
  SAVE_STOPPED,
  TURN_SEGMENTS,
} from "@/components/__fixtures__/trailEvents";
import { CodingTrailContext } from "@/lib/studio/codingTrailContext";
import type { StudioFileChange } from "@/lib/studio/studioSteps";

const BUILD = { pkg: "pkg_1" };

function inThread(el: ReactElement, build: { pkg: string } | null = BUILD): string {
  return renderToStaticMarkup(createElement(CodingTrailContext.Provider, { value: build }, el));
}

const finished = () => createElement(MarkdownMessage, {
  content: TURN_SEGMENTS[TURN_SEGMENTS.length - 1].text,
  segments: TURN_SEGMENTS,
  toolEvents: FINISHED_TURN,
  isThinkingActive: false,
});

const running = () => createElement(MarkdownMessage, {
  content: "",
  segments: RUNNING_SEGMENTS,
  toolEvents: RUNNING_TURN,
  isThinkingActive: true,
  streaming: true,
});

/** Each element that carries `attr`, whole, with its children. Good enough for flat blocks. */
function blocks(html: string, attr: string): string[] {
  const out: string[] = [];
  let at = html.indexOf(` ${attr}=`);
  while (at >= 0) {
    const start = html.lastIndexOf("<", at);
    const tag = /^<([a-z]+)/.exec(html.slice(start))![1];
    let depth = 0;
    let i = start;
    const re = new RegExp(`<(/?)${tag}\\b[^>]*>`, "g");
    re.lastIndex = start;
    for (let m = re.exec(html); m; m = re.exec(html)) {
      depth += m[1] ? -1 : 1;
      i = re.lastIndex;
      if (depth === 0) break;
    }
    out.push(html.slice(start, i));
    at = html.indexOf(` ${attr}=`, i);
  }
  return out;
}

/** The text of some markup, with no tag. */
const textOf = (html: string): string => html.replace(/<[^>]+>/g, "");

/**
 * The class strings of a black block, less the Buttons. A Button of the block keeps its variant's
 * mode ink in its class list, and overrides it with an important terminal ink (`text-term-muted!`).
 */
function blockClasses(html: string): string {
  return (html.match(/<(?!button\b)[a-z]+[^>]*class="[^"]*"/g) ?? []).join(" ");
}

beforeAll(() => {
  vi.useFakeTimers({ now: NOW, toFake: ["Date"] });
});
afterAll(() => {
  vi.useRealTimers();
});

describe("D1: the trail of a build thread starts open; every other trail starts closed", () => {
  it("open in a build thread, as soon as it draws", () => {
    const html = inThread(finished());
    expect(html).toContain("data-trail-coding");
    const [head] = blocks(html, "data-trail-head");
    expect(head).toContain('aria-expanded="true"');
    expect(html).toContain("data-trail-body");
  });

  it("closed, and main's, in any other chat", () => {
    const html = inThread(finished(), null);
    expect(html).not.toContain("data-trail-coding");
    expect(html).not.toContain("data-trail-body");
    expect(html).toContain('aria-expanded="false"');
  });

  it("a late gate mounts the coding trail fresh, so it opens: no effect, no read of the gate at mount", () => {
    const src = readFileSync(new URL("./CodingTrail.tsx", import.meta.url), "utf8");
    expect(src).toContain("const [expanded, setExpanded] = useState(true);");
    expect(src).not.toMatch(/setExpanded\(true\)/);
    // MarkdownMessage swaps the component type on the gate, so React mounts the coding trail anew.
    const mm = readFileSync(new URL("../MarkdownMessage.tsx", import.meta.url), "utf8");
    expect(mm).toMatch(/coding \? \(\s*<CodingTrail/);
  });
});

describe("D2: each step is a row in order, with the model's words between the steps", () => {
  const html = inThread(finished());

  it("the words before each step sit in the trail, and only the last words are the answer", () => {
    const [trail] = blocks(html, "data-trail-coding");
    for (const s of TURN_SEGMENTS.slice(0, 3)) expect(trail).toContain(s.text);
    expect(trail).not.toContain(TURN_SEGMENTS[3].text);
    const answer = html.slice(html.indexOf(trail) + trail.length);
    expect(answer).toContain(TURN_SEGMENTS[3].text);
    for (const s of TURN_SEGMENTS.slice(0, 3)) expect(answer).not.toContain(s.text);
  });

  it("the words come in their place: the first words, then the first step", () => {
    expect(html.indexOf(TURN_SEGMENTS[0].text)).toBeLessThan(html.indexOf("Read 3 files"));
    expect(html.indexOf(TURN_SEGMENTS[1].text)).toBeLessThan(html.indexOf("Edited index.tsx"));
    expect(html.indexOf("Wrote index.tsx")).toBeLessThan(html.indexOf(TURN_SEGMENTS[1].text));
  });

  it("a save's row says the file and its lines on a meta line", () => {
    const metas = blocks(html, "data-step-meta");
    expect(metas.some((m) => m.includes("screens/sales/index.tsx") && m.includes("+15") && m.includes("−0"))).toBe(true);
  });

  it("a step that the member stopped keeps main's row and words", () => {
    expect(html).toContain("Did not save the file changes");
    expect(SAVE_STOPPED.id).toBeTruthy();
  });
});

describe("D3: a terminal block for every command", () => {
  const html = inThread(finished());
  const terms = blocks(html, "data-terminal");

  it("the check, the sandbox run and the script each draw one", () => {
    // check-errors, run-install, check-ok, py-failed
    expect(terms.length).toBe(4);
    expect(textOf(terms[0])).toContain("$check screens");
    expect(terms[0]).toContain('data-exit-chip="failed"');
    expect(terms[0]).toContain("2 problems");
    // The state in the words of FLOW_STATES, for a screen reader and the tooltip.
    expect(terms[0]).toContain('<span class="sr-only">Failed: </span>');
    expect(terms[0]).toContain('title="Failed: 2 problems"');
    expect(terms[1]).toContain('title="Done: exit 0"');
    expect(textOf(terms[1])).toContain("pip install openpyxl==3.1.5");
    expect(terms[1]).toContain("exit 0");
    expect(terms[1]).toContain("Copy");
    expect(terms[1]).toContain("6.2 s");
    expect(terms[3]).toContain("exit 1");
  });

  it("a long output shows the last 20 lines, with Show all", () => {
    expect(terms[1]).toContain("Show all 31 lines");
    expect(terms[1]).toContain("data-term-hidden");
  });

  it("the block takes terminal ink only: no mode token that goes dark on black", () => {
    const blacks = [...terms, ...blocks(html, "data-coding-diff")];
    expect(blacks.length).toBeGreaterThan(4);
    for (const b of blacks) {
      expect(blockClasses(b)).not.toMatch(/\b(?:text|bg|border)-(?:destructive|success|warning|info|foreground|muted-foreground)\b/);
      // Each Button on the block overrides its mode ink with a terminal ink.
      for (const btn of b.match(/<button\b[^>]*>/g) ?? []) expect(btn).toContain("text-term-muted!");
    }
    expect(terms[0]).toContain("text-term-error");
  });
});

describe("D4: libraries are visible", () => {
  const html = inThread(finished());

  it("a save that adds curated libraries gets one Libraries row, after it", () => {
    const rows = blocks(html, "data-coding-libraries");
    expect(rows.length).toBe(1);
    expect(rows[0]).toContain("Added 2 libraries");
    expect(rows[0]).toContain("recharts 3.11.3");
    expect(html.indexOf("Wrote index.tsx")).toBeLessThan(html.indexOf("Added 2 libraries"));
  });

  it("a sandbox run keeps its install lines in view, and names what it installed", () => {
    const [, run] = blocks(html, "data-terminal");
    expect(run).toContain("Successfully installed et-xmlfile-2.0.0 openpyxl-3.1.5");
    expect(run).toContain("Installed et-xmlfile 2.0.0, openpyxl 3.1.5");
  });
});

describe("D5: a live Now line while the turn works", () => {
  it("names the running step and the time on it, at the foot", () => {
    const html = inThread(running());
    const [now] = blocks(html, "data-trail-now");
    expect(now).toContain("Now");
    expect(now).toContain("Checking the screens · 4 s");
    const [trail] = blocks(html, "data-trail-coding");
    expect(trail.trimEnd().endsWith(`${now}</div>`)).toBe(true);
  });

  it("the running check shows Running in its block, open", () => {
    const html = inThread(running());
    const terms = blocks(html, "data-terminal");
    expect(terms[terms.length - 1]).toContain('data-exit-chip="running"');
  });

  it("a finished turn has no Now line", () => {
    expect(inThread(finished())).not.toContain("data-trail-now");
  });
});

describe("D6: diffs open their first 20 lines, with Open in editor", () => {
  const long: StudioFileChange = {
    path: "screens/big/index.tsx", op: "write", added: 30, removed: 0,
    code: Array.from({ length: 30 }, (_, i) => `const line${i + 1} = ${i + 1};`), find: [], replace: [],
  };

  it("a new file is all added lines, cut at 20 with Show all", () => {
    const html = renderToStaticMarkup(createElement(FileDiff, { file: long, pkg: "pkg_1", ideOpen: false }));
    expect((html.match(/data-line-sign="\+"/g) ?? []).length).toBe(DIFF_LINES);
    expect(html).toContain("Show all 30 lines");
    expect(html).not.toContain("Open in editor");
  });

  it("Open in editor shows when the IDE of the app is open", () => {
    const html = renderToStaticMarkup(createElement(FileDiff, { file: long, pkg: "pkg_1", ideOpen: true }));
    expect(html).toContain("Open in editor");
  });

  it("a patch shows the lines out and the lines in", () => {
    const html = inThread(finished());
    const diffs = blocks(html, "data-coding-diff");
    const patch = diffs.find((d) => d.includes('data-line-sign="-"'))!;
    expect(patch).toContain("&lt;Line dataKey=&quot;total&quot; /&gt;");
    expect((patch.match(/data-line-sign="\+"/g) ?? []).length).toBe(2);
  });
});

describe("the coding trail draws with no message around it", () => {
  it("an empty working turn says Working and has a Now line", () => {
    const html = renderToStaticMarkup(createElement(CodingTrail, {
      build: BUILD, toolEvents: [] as ToolEvent[], progressLines: [], isActive: true, firstLine: true,
    }));
    expect(html).toContain("Working…");
    expect(html).toContain("Reading your message");
  });
});

describe("a save whose result the stream cut", () => {
  it("still draws a new file as added lines, with its counts", () => {
    const html = renderToStaticMarkup(createElement(CodingStepRow, { event: SAVE_CUT, open: true, pkg: "pkg_1", ideOpen: false }));
    expect((html.match(/data-line-sign="\+"/g) ?? []).length).toBe(DIFF_LINES);
    const [meta] = blocks(html, "data-step-meta");
    expect(textOf(meta)).toContain("+60");
    expect(textOf(meta)).toContain("−0");
  });
});

describe("a turn with a card between two steps (MessageBubble lays out the cards)", () => {
  const card = {
    name: "generative_ui",
    value: { type: "card", props: { title: "Sales chart ready" }, children: [] },
    segmentCutoff: 2,
  };
  const message: ChatMessage = {
    id: "a1", role: "assistant", timestamp: 0,
    content: TURN_SEGMENTS[3].text,
    segments: TURN_SEGMENTS,
    toolEvents: FINISHED_TURN,
    customEvents: [card],
  } as unknown as ChatMessage;

  it("each of the model's words shows once, and none is lost", () => {
    const html = inThread(createElement(MessageBubble, { message, sessionId: "s1" }));
    expect(html).toContain("data-trail-coding");
    for (const s of TURN_SEGMENTS) {
      expect(html.split(s.text).length - 1, s.text).toBe(1);
    }
  });

  it("the answer stays under the trail, also when the card comes after the last words", () => {
    for (const at of [2, 4]) {
      const html = inThread(createElement(MessageBubble, { message: { ...message, customEvents: [{ ...card, segmentCutoff: at }] }, sessionId: "s1" }));
      const [trail] = blocks(html, "data-trail-coding");
      expect(trail, `card at ${at}`).not.toContain(TURN_SEGMENTS[3].text);
      for (const s of TURN_SEGMENTS) expect(html.split(s.text).length - 1, `${at}: ${s.text}`).toBe(1);
    }
  });
});

describe("follow-up 1: the coding trail owns a turn with cards (one timeline)", () => {
  const turn = (extra: Partial<ChatMessage> = {}): ChatMessage => ({
    id: "a1", role: "assistant", timestamp: 0,
    content: TURN_SEGMENTS[3].text,
    segments: TURN_SEGMENTS,
    toolEvents: FINISHED_TURN,
    customEvents: [RESULT_CARD],
    ...extra,
  } as unknown as ChatMessage);
  const bubble = (message: ChatMessage, props: Record<string, unknown> = {}) =>
    inThread(createElement(MessageBubble, { message, sessionId: "s1", ...props } as never));

  it("a result card sits in the trail at its place: after the steps before it, before the words after it", () => {
    const html = bubble(turn());
    const [trail] = blocks(html, "data-trail-coding");
    expect(trail).toContain("data-trail-insert=\"ui:0\"");
    const card = html.indexOf("data-trail-insert=\"ui:0\"");
    expect(html.indexOf("Ran a Python script")).toBeLessThan(card);
    expect(card).toBeLessThan(html.indexOf(TURN_SEGMENTS[2].text));
  });

  it("an approval line sits right after the step that asked, among four steps with no words between", () => {
    const html = bubble(turn(), { receipts: [SAVE_APPROVED] });
    const line = html.indexOf("data-trail-insert=\"rcpt:save-new\"");
    expect(line).toBeGreaterThan(-1);
    expect(html.indexOf("Wrote index.tsx")).toBeLessThan(line);
    expect(line).toBeLessThan(html.indexOf("Checked the screens: 2 problems"));
    // Once: the line draws in the trail, and not again after the answer.
    expect(html.split("Save 1 file change in the draft?").length - 1).toBe(1);
  });

  it("a card that came after the last words draws after the answer, not in the trail", () => {
    const html = bubble(turn({ customEvents: [{ ...RESULT_CARD, segmentCutoff: 4 }] } as Partial<ChatMessage>));
    const [trail] = blocks(html, "data-trail-coding");
    expect(trail).not.toContain("data-trail-insert=\"ui:0\"");
    const late = html.indexOf("data-turn-late");
    expect(late).toBeGreaterThan(html.indexOf(TURN_SEGMENTS[3].text));
  });

  it("an approval card that waits sits at the foot of the trail, outside its body, and the clocks stop", () => {
    const running = turn({
      content: "", streaming: true, isThinkingActive: true,
      segments: TURN_SEGMENTS.slice(0, 1),
      toolEvents: [READ_WAIT, { ...SAVE_NEW, status: "running", result: undefined, endedAt: undefined, startedAt: NOW - 30_000 }],
      customEvents: [],
    } as Partial<ChatMessage>);
    const html = bubble(running, { trailWaiting: { key: "confirm", node: createElement("div", { "data-approval": "" }, "Save 1 file change in the draft?") } });
    const [trail] = blocks(html, "data-trail-coding");
    const [body] = blocks(trail, "data-trail-body");
    const [foot] = blocks(trail, "data-trail-waiting");
    expect(foot).toContain("data-approval");
    expect(body).not.toContain("data-approval");
    const [now] = blocks(trail, "data-trail-now");
    expect(textOf(now)).toContain(WAITING_LINE.label);
    expect(textOf(now)).not.toMatch(/\d+ s/);
    expect(textOf(body)).toContain("waiting for you");
    expect(textOf(body)).not.toContain("running ·");
  });

  it("closed, the body stays mounted and hides, so a card keeps what the member did in it", () => {
    const src = readFileSync(new URL("./CodingTrail.tsx", import.meta.url), "utf8");
    expect(src).toContain('<div data-trail-body="" hidden={!expanded}');
    expect(src).toMatch(/\{hasContent && \(/);
  });

  it("off the gate the turn is main's: the card is not in any trail", () => {
    const html = inThread(createElement(MessageBubble, { message: turn(), sessionId: "s1" } as never), null);
    expect(html).not.toContain("data-trail-insert");
    expect(html).not.toContain("data-trail-coding");
  });
});

const READ_WAIT: ToolEvent = { id: "read-wait", name: "studio_files", args: { package_id: "pkg_1" }, status: "done", startedAt: NOW - 40_000, endedAt: NOW - 39_000, segmentCutoff: 1 };

describe("only a blocking card waits at the foot (review of PR 4185)", () => {
  const button = (extra: Record<string, unknown> = {}) => ({
    name: "generative_ui",
    value: { type: "card", props: { title: "Pick a colour" }, children: [{ type: "button", props: { label: "Blue", action: "blue" } }], ...extra },
    segmentCutoff: 2,
  });
  const at = (customEvents: unknown[], running: boolean): ChatMessage => ({
    id: "a1", role: "assistant", timestamp: 0,
    content: running ? "" : TURN_SEGMENTS[3].text,
    segments: running ? RUNNING_SEGMENTS : TURN_SEGMENTS,
    toolEvents: running ? RUNNING_TURN : FINISHED_TURN,
    streaming: running, isThinkingActive: running,
    customEvents,
  } as unknown as ChatMessage);
  const draw = (m: ChatMessage) => inThread(createElement(MessageBubble, { message: m, sessionId: "s1" } as never));

  it.each([false, true])("a button card with no request id sits at its cutoff (turn running: %s)", (running) => {
    const html = draw(at([button()], running));
    const [trail] = blocks(html, "data-trail-coding");
    expect(trail).not.toContain("data-trail-waiting");
    expect(trail).toContain("data-trail-insert=\"ui:0\"");
    expect(html).not.toContain(WAITING_LINE.label);
  });

  it("a blocking card waits at the foot only while the run is live", () => {
    const live = draw(at([button({ request_id: "req-9" })], true));
    const [foot] = blocks(live, "data-trail-waiting");
    expect(foot).toContain("Pick a colour");
    expect(live).toContain(WAITING_LINE.label);
    const ended = draw(at([button({ request_id: "req-9" })], false));
    expect(ended).not.toContain("data-trail-waiting");
    expect(ended).toContain("data-trail-insert=\"ui:0\"");
  });

  it("a blocking card that the side panel holds does not wait in the trail", () => {
    const html = draw(at([button({ request_id: "req-9", surface: "panel" })], true));
    expect(html).not.toContain("data-trail-waiting");
  });
});

describe("Open in editor waits for the save (review of PR 4185)", () => {
  const row = (event: ToolEvent) =>
    renderToStaticMarkup(createElement(CodingStepRow, { event, open: true, pkg: "pkg_1", ideOpen: true }));

  it("a save that runs, or waits on its card, offers no Open in editor: the IDE has no such file yet", () => {
    const html = row({ ...SAVE_NEW, status: "running", result: undefined, endedAt: undefined });
    expect(html).toContain("data-coding-diff");
    expect(html).not.toContain("Open in editor");
  });

  it("a save that is done offers it", () => {
    expect(row(SAVE_NEW)).toContain("Open in editor");
  });
});

describe("a failed script that the assistant ran again (task 6982)", () => {
  it("draws its exit chip without red, and keeps the red chip when nothing repaired it", () => {
    const bad = FINISHED_TURN.find((e) => e.status !== "running" && e.name.includes("compute_run"))!;
    const good: ToolEvent = {
      ...bad, id: "again", status: "done", startedAt: (bad.endedAt ?? NOW) + 1, endedAt: (bad.endedAt ?? NOW) + 9,
      result: "{'exit_code': 0, 'timed_out': False, 'stdout': 'ok', 'stderr': '', 'files': []}",
    };
    const chip = (events: ToolEvent[]) => blocks(
      renderToStaticMarkup(createElement(CodingTrail, { build: BUILD, toolEvents: events, progressLines: [], isActive: false })),
      "data-exit-chip",
    )[0];
    expect(chip([bad])).toContain("text-term-error");
    expect(chip([bad, good])).toContain('data-exit-chip="failed"');
    expect(chip([bad, good])).not.toContain("term-error");
  });
});
