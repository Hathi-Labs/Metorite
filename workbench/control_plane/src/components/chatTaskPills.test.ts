/**
 * Task numbers in the MAIN chat and in its cards (owner report, 2026-10-19).
 *
 * Screenshot 1: the main chat asked the Projects assistant, which made nine
 * tasks, and the answer listed `- #234 Spec tool-gap detection — …` to
 * `#242`. Not one drew as a pill. Screenshot 2: a "Link these tasks?" card
 * drew `From #247 …` and `To #248 …` as chips that did not open the task.
 *
 * The causes, one fence each:
 *
 * 1. The main chat runs the orchestrator, and `TASK_REF_AGENTS` left it out
 *    (it predates D99, the one assistant).
 * 2. A card's task pill never linked (`CardFieldValue`), and a `#5 «X»` in
 *    card text drew as quiet text (`FencedName`).
 * 3. A miss stayed in the cache for the session, so a number asked for before
 *    a write in the same turn stayed text after it (`revalidate`).
 * 4. Two spaces can each hold a #234. The title the answer wrote after the
 *    number now picks the one it names (`pickTask`'s `echoed`).
 *
 * vitest here is node-env with no DOM. `ControlLink` is a stub that keeps its
 * `onActivate`, as in `chatTaskRef.test.ts`.
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { createElement, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

const push = vi.fn();
const activations: Array<{ href: string; go: () => void }> = [];

vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));
vi.mock("@/components/ControlLink", () => ({
  ControlLink: ({
    href,
    onActivate,
    children,
    ...rest
  }: { href: string; onActivate: () => void; children?: ReactNode } & Record<string, unknown>) => {
    activations.push({ href, go: onActivate });
    return createElement("a", { href, ...rest }, children);
  },
}));

import ChatEntityPill from "@/components/ChatEntityPill";
import ConfirmationCard from "@/components/ConfirmationCard";
import FencedText from "@/components/FencedText";
import MarkdownMessage, { MarkdownBody } from "@/components/MarkdownMessage";
import MessageBubble from "@/components/MessageBubble";
import type { ChatMessage } from "@/hooks/useAgentChat";
import EntityPill, { PillNavigateContext } from "@/components/ui/EntityPill";
import { buildEntityIndex, EMPTY_INDEX } from "@/lib/entityIndex";
import { agentAuthor, askedTaskAgent, taskRefModeForTurn } from "@/lib/projectsAgent";
import { onChatLink } from "@/lib/shell/assistant";
import {
  createTaskRefResolver,
  pickTask,
  revalidateChat,
  revalidateStep,
  taskRefResolver,
  type TaskRefHit,
} from "@/lib/taskRefs";

const SESSION = "chatTaskPills.test";

/** The nine tasks of screenshot 1. The first two titles are the owner's. */
const TITLES: Record<number, string> = {
  234: "Spec tool-gap detection",
  235: "Design the user-tool registry schema",
  236: "Build the sandbox runner",
  237: "Wire the runner to the registry",
  238: "Add the tool review card",
  239: "Write the tool audit log",
  240: "Expose user tools to the chat",
  241: "Test the sandbox limits",
  242: "Document the user-tool flow",
};
const idOf = (n: number) => `00000000-0000-4000-8000-000000000${n}`;
const NINE = Object.keys(TITLES).map(Number);

/** Screenshot 2's two tasks. */
const T247 = "Build the memory store and write path";
const T248 = "Build short-term session memory";

function row(n: number, title: string, extra: Partial<TaskRefHit> = {}): TaskRefHit {
  return { id: idOf(n), task_number: n, title, status_name: "Backlog", category: "backlog", archived: false, ...extra };
}

/** The owner's reply, as the screenshot shows it. */
const OWNER_REPLY = [
  "Done. Nine tasks are now in the **Metorite** project, all in Backlog, in the order they depend on each other:",
  "",
  ...NINE.map((n) => `- #${n} ${TITLES[n]} — ${n === 234 ? "decide nothing exists before a sandbox spins up." : "the next step."}`),
  "",
  "Want me to link the dependency chain (#236 blocks #237, etc.), or move #234 into To do to start it?",
].join("\n");

beforeAll(async () => {
  vi.stubGlobal("fetch", async () =>
    new Response(JSON.stringify({
      rows: [
        ...NINE.map((n) => row(n, TITLES[n])),
        row(247, T247),
        row(248, T248),
        // Unique numbers that a relayed email or list can also carry.
        row(1, "Set up the build box"),
        row(12, "Fix the login page"),
      ],
    }), { status: 200 }),
  );
  // The session's answers and the cards (scope "") read the same store.
  for (const n of [...NINE, 1, 12]) taskRefResolver.request(SESSION, n);
  for (const n of [247, 248]) taskRefResolver.request("", n);
  await taskRefResolver.flush();
  vi.unstubAllGlobals();
});

beforeEach(() => {
  push.mockClear();
  activations.length = 0;
});

/** The owner's turn: the orchestrator asked the Projects assistant
 *  ("Asked Projects assistant 66.8s"), through its tool for that agent. */
const ASKED_PROJECTS = [
  { id: "t1", name: "projects_assistant", args: { task: "Create nine tasks in Metorite" }, status: "done", result: "Done." },
];

function turn(content: string, author: string, toolEvents: unknown[] = []): ChatMessage {
  return {
    id: "m1",
    role: "assistant",
    content,
    timestamp: new Date("2026-10-19T10:00:00Z").getTime(),
    toolEvents,
    ...agentAuthor(author),
  } as unknown as ChatMessage;
}

/** The main chat: `AgentChat` passes the session's agent as `taskRefAgent`. */
function mainChat(content: string, agent = "orchestrator", toolEvents: unknown[] = ASKED_PROJECTS): string {
  return renderToStaticMarkup(
    createElement(MessageBubble, {
      message: turn(content, agent, toolEvents),
      sessionId: SESSION,
      entityPills: false,
      taskRefAgent: agent,
    }),
  );
}

const hrefs = (html: string) => [...html.matchAll(/href="\/projects\?task=([^"]+)"/g)].map((m) => m[1]);

describe("cause 1: the main chat's answer links its task numbers", () => {
  it("draws the owner's nine tasks as nine pills that open the task", () => {
    const html = mainChat(OWNER_REPLY);
    const linked = hrefs(html);
    expect(new Set(linked)).toEqual(new Set(NINE.map(idOf)));
    // #234 twice and #236, #237 again in the last line: twelve pills.
    expect(linked).toHaveLength(12);
    // The pill shows the number, and the title stays in the text after it.
    expect(html).toContain("</a> Spec tool-gap detection — decide nothing");
    expect(html).not.toMatch(/>Spec tool-gap detection<\/span><\/a>/);
  });

  it("opens the task on a plain click", () => {
    mainChat(OWNER_REPLY);
    const link = activations.find((a) => a.href === `/projects?task=${idOf(234)}`);
    expect(link).toBeDefined();
    link!.go();
    expect(push).toHaveBeenCalledWith(`/projects?task=${idOf(234)}`);
  });

  it("also under the orchestrator's old name, and in the assistant dock's sessions", () => {
    expect(hrefs(mainChat("Next: #235.", "metorite"))).toEqual([idOf(235)]);
  });

  it("an orchestrator turn that asked no task agent: a relayed number stays text (review P1)", () => {
    for (const text of ["Ticket #235 is closed.", "Option #1: wait a week.", "See issue #12 on GitHub."]) {
      expect(hrefs(mainChat(text, "orchestrator", []))).toEqual([]);
    }
    // Another specialist is not a task agent either.
    const email = [{ id: "t2", name: "email_assistant", args: { task: "Read the Acme mail" }, status: "done" }];
    expect(hrefs(mainChat("Ticket #235 from Acme.", "orchestrator", email))).toEqual([]);
  });

  it("an orchestrator turn that asked no task agent: a number followed by its title links", () => {
    const html = mainChat(`Start with #235 ${TITLES[235]}, then the rest.`, "orchestrator", []);
    expect(hrefs(html)).toEqual([idOf(235)]);
    // The guillemet form carries its title, so it links too.
    expect(hrefs(mainChat(`Made #236 «${TITLES[236]}».`, "orchestrator", []))).toEqual([idOf(236)]);
  });

  it("a hand-off read as the app switch reads it: the agent name or the sub-agent", () => {
    expect(askedTaskAgent([{ name: "task_manager" }])).toBe(true);
    expect(askedTaskAgent([{ name: "call_agent", subAgentName: "projects-assistant" }])).toBe(true);
    expect(askedTaskAgent([{ name: "call_agent", args: { agent_name: "projects_assistant" } }])).toBe(true);
    expect(askedTaskAgent([{ name: "email_assistant" }, { name: "web_search" }])).toBe(false);
    expect(taskRefModeForTurn("orchestrator", agentAuthor("orchestrator"), [])).toBe("echo");
    expect(taskRefModeForTurn("orchestrator", agentAuthor("orchestrator"), [{ name: "projects_assistant" }])).toBe(true);
    // A task agent keeps today's rule, with or without a hand-off.
    expect(taskRefModeForTurn("task-manager", agentAuthor("task-manager"), [])).toBe(true);
  });

  it("still not an email agent's answer", () => {
    expect(hrefs(mainChat("Ticket #235 is closed.", "email-assistant"))).toEqual([]);
  });

  it("links the «guillemet» form in the main chat too", () => {
    expect(hrefs(mainChat(`Made #235 «${TITLES[235]}».`))).toEqual([idOf(235)]);
  });

  it("stays text while the answer streams", () => {
    const html = renderToStaticMarkup(
      createElement(MessageBubble, {
        message: { ...turn("Made #235 and #236", "orchestrator"), streaming: true } as ChatMessage,
        sessionId: SESSION,
        taskRefAgent: "orchestrator",
      }),
    );
    expect(hrefs(html)).toEqual([]);
  });
});

// ── Task 1595: the word form, only for a task the reply used ─────────────────
//
// Owner choice, 2026-11-30: "Link only a task that the reply really used."
// The lookup (`taskRefResolver`) knows the tasks below, so a read of it would
// link. A test that expects words therefore proves that no read happened.

const uid = (n: number, k = 0) => `${String(k).padStart(8, "0")}-0000-4000-8000-${String(n).padStart(12, "0")}`;

/** A task row, as a Projects read prints it. */
const printed = (number: number, title: string, id = uid(number), status = "Backlog") =>
  [`- #${number} «${title}» · status «${status}» · backlog`, `  full_id: ${id}`].join("\n");

/** One finished Projects read of the turn. */
const read = (rows: string[], name = "list_tasks") =>
  ({ id: `r-${name}-${rows.length}`, name, args: {}, status: "done", result: rows.join("\n") });

/** A turn of the Projects assistant, in its own app: pills and numbers on. */
function projectsChat(content: string, toolEvents: unknown[] = [], extra: Partial<ChatMessage> = {}): string {
  return renderToStaticMarkup(
    createElement(MessageBubble, {
      message: { ...turn(content, "projects-assistant", toolEvents), ...extra } as ChatMessage,
      sessionId: SESSION,
      entityPills: true,
      taskRefAgent: "projects-assistant",
    }),
  );
}

/** The numbers the render read from the lookup. */
function asked(render: () => string): { html: string; numbers: number[] } {
  const spy = vi.spyOn(taskRefResolver, "get");
  const html = render();
  const numbers = [...new Set(spy.mock.calls.map((c) => c[1]))];
  spy.mockRestore();
  return { html, numbers };
}

const WORDS_235 = TITLES[235];
/** The words a member reads: the markup with no tags. */
const wordsOf = (html: string) => html.replace(/<[^>]+>/g, "");
const READ_THREE = [read([234, 235, 236].map((n) => printed(n, TITLES[n], idOf(n))))];

describe("task 1595: the word task names a task the reply used", () => {
  it("links #A, task B and (task C) in one reply: three pills that open the task", () => {
    const text = "Done: #234 is first, then task 235, and the last one (task 236) waits.";
    const html = mainChat(text, "orchestrator", [...ASKED_PROJECTS, ...READ_THREE]);
    expect(hrefs(html)).toEqual([idOf(234), idOf(235), idOf(236)]);
    // The word stays words before the pill, and the bracket closes on it.
    expect(html).toContain("then task <a ");
    expect(html).toMatch(/\(task <a [^>]*>.*?<\/a>\) waits\./);
    activations.length = 0;
    mainChat("Then task 235.", "orchestrator", READ_THREE);
    const link = activations.find((a) => a.href === `/projects?task=${idOf(235)}`);
    expect(link).toBeDefined();
    link!.go();
    expect(push).toHaveBeenCalledWith(`/projects?task=${idOf(235)}`);
  });

  it("reads the turn's own tool results first, with no lookup", () => {
    // #777 is a task the lookup does not know. Only the turn's read has it.
    const own = asked(() => projectsChat("Then task 777.", [read([printed(777, "Only here")])]));
    expect(hrefs(own.html)).toEqual([uid(777)]);
    expect(own.numbers).toEqual([]);
    // The lookup knows another id for #235. The turn's own id wins.
    const wins = asked(() => projectsChat("Then task 235.", [read([printed(235, "Mine", uid(235, 7))])]));
    expect(hrefs(wins.html)).toEqual([uid(235, 7)]);
    expect(wins.numbers).toEqual([]);
  });

  it("never asks the lookup for a number on its own", () => {
    const { html, numbers } = asked(() => mainChat("Then task 235, and task 12 too."));
    expect(hrefs(html)).toEqual([]);
    expect(html).toContain("Then task 235, and task 12 too.");
    expect(numbers).toEqual([]);
  });

  it("two tasks of the turn share a number: words, and no lookup", () => {
    const twice = [read([printed(235, WORDS_235, idOf(235)), printed(235, "Another", uid(235, 2))])];
    for (const draw of [projectsChat, (t: string, e: unknown[]) => mainChat(t, "orchestrator", e)]) {
      const { html, numbers } = asked(() => draw("See task 235 now.", twice));
      expect(hrefs(html)).toEqual([]);
      expect(html).toContain("See task 235 now.");
      expect(numbers).toEqual([]);
    }
  });

  it("task N «Title» of a used task: ONE pill and one link, as `#N «Title»` draws it", () => {
    const events = [read([printed(235, WORDS_235, idOf(235))])];
    const word = projectsChat(`Made task 235 «${WORDS_235}».`, events);
    expect(hrefs(word)).toEqual([idOf(235)]);
    expect(word.match(new RegExp(`>${WORDS_235}<`, "g"))).toHaveLength(1);
    const hash = projectsChat(`Made #235 «${WORDS_235}».`, events);
    const anchor = (html: string) => html.match(/<a\b[^>]*href="\/projects[^>]*>.*?<\/a>/g);
    expect(anchor(word)).toEqual(anchor(hash));
    expect(word).toContain("Made task <");
    // The same in the main chat, which draws no name pills.
    const main = mainChat(`Made task 235 «${WORDS_235}».`, "orchestrator", events);
    expect(hrefs(main)).toEqual([idOf(235)]);
    expect(main.match(new RegExp(`>${WORDS_235}<`, "g"))).toHaveLength(1);
  });

  it("links a used task past a colon, in the main chat too, with one pill", () => {
    const events = [read([printed(12, "Fix the login", uid(12))])];
    for (const html of [
      mainChat("Created task 12: «Fix the login».", "orchestrator", events),
      projectsChat("Created task 12: «Fix the login».", events),
    ]) {
      expect(hrefs(html)).toEqual([uid(12)]);
      expect(html.match(/>Fix the login</g)).toHaveLength(1);
    }
  });

  it("keeps the person and the status pill after a used task's number", () => {
    const events = [read([printed(12, "Fix the login", uid(12), "To do")])];
    const index = buildEntityIndex(events as never);
    for (const name of ["asha@example.com", "To do"]) {
      const html = projectsChat(`Moved task 12 «${name}» now.`, events);
      expect(hrefs(html)).toEqual([uid(12)]);
      // The very pill the answer draws for that name anywhere else.
      const pill = renderToStaticMarkup(createElement(ChatEntityPill, { text: name, index }));
      expect(html).toContain(pill);
      expect(hrefs(mainChat(`Moved task 12 «${name}» now.`, "orchestrator", events))).toEqual([uid(12)]);
    }
  });

  it("keeps the `#7 «X»` pill after a `task N`", () => {
    const events = [read([printed(12, "Fix the login"), printed(7, "Fix the extruder", uid(7))])];
    const html = projectsChat("See task 12 #7 «Fix the extruder».", events);
    expect(hrefs(html)).toEqual([uid(12), uid(7)]);
  });

  // The guards read the words that follow in the same block: a «name», a
  // `#7`, bold words, a link. Each row lists the tasks that link.
  const SPLITS: [string, number[]][] = [
    ["task 1: #7 «Seven»", [7]],
    ["task 1 : #7 «Seven» was refused", [7]],
    ["task 1: **#7** done", [7]],
    ["**task 1**: #7 «Seven»", [7]],
    ["task no. 1: **#7**", [7]],
    ["task 1: [#7](https://example.com/x) done", []],
    ["task 1: `#7` done", []],
    ["task 1 **%**", []],
    ["**task 1**%", []],
    ["task number 1 **%**", []],
    ["task 1 **of** 7", []],
    ["task 1 of **7**", []],
    ["task number 1 **of 7**", []],
    ["**task 1** of 7", []],
    ["**task 1**.5", []],
    ["**task 1**:30", []],
    ["task 1–**7**", []],
    ["task 1**th**", []],
    ["task 1 **spot**", []],
    ["tasks 1 and 7 **of 9**", []],
    ["**tasks 1 and 7**%", []],
    // The controls: words that guard nothing, and the next block.
    ["**task 1**: done", [1]],
    ["task 1: **done**", [1]],
    ["task 1 **today**", [1]],
    ["tasks 1 and 7 **today**", [1, 7]],
    ["task 1\n\nof 7 parts", [1]],
    ["- task 1\n- % done", [1]],
    ["| a | b |\n| - | - |\n| task 1 | % |", [1]],
  ];

  for (const [text, links] of SPLITS) {
    it(`reads the words after the number across the line: ${JSON.stringify(text)}`, () => {
      const events = [read([printed(1, "One"), printed(7, "Seven")])];
      const app = projectsChat(text, events);
      expect(hrefs(app)).toEqual(links.map((n) => uid(n)));
      // The main chat links no bare `#7` here, and the same word forms.
      const main = hrefs(mainChat(text, "orchestrator", events)).filter((id) => id !== uid(7));
      expect(main).toEqual(links.filter((n) => n !== 7).map((n) => uid(n)));
    });
  }

  it("a written title that disagrees leaves plain words, also for a used task", () => {
    const events = [read([printed(235, WORDS_235, idOf(235)), printed(900, "Buy milk")])];
    for (const html of [
      projectsChat("Made task 235 «Buy milk».", events),
      mainChat("Made task 235 «Buy milk».", "orchestrator", events),
    ]) {
      // Not #235, and not #900 whose title the words are.
      expect(hrefs(html)).toEqual([]);
      expect(wordsOf(html)).toContain("Made task 235 Buy milk.");
      expect(html).not.toContain("«");
      // The long words can wrap: they are not held on one line with the mark.
      expect(html).toContain('<span class="whitespace-normal">235 Buy milk</span>');
    }
  });

  it("a «title» of a task the reply did not use links when the lookup agrees", () => {
    const { html, numbers } = asked(() => mainChat(`Made task 235 «${WORDS_235}».`, "orchestrator", []));
    expect(hrefs(html)).toEqual([idOf(235)]);
    expect(numbers).toEqual([235]);
  });

  const HAND_OFF = (steps: unknown[], result = "Done.") =>
    [{ id: "h1", name: "projects_assistant", args: {}, status: "done", result, subAgentTools: steps }];

  it("counts a step of the sub-run, and never the words of its answer", () => {
    const step = read([printed(777, "Only here")], "task_detail");
    expect(hrefs(mainChat("Then task 777.", "orchestrator", HAND_OFF([step])))).toEqual([uid(777)]);
    expect(hrefs(mainChat("Then task 777.", "orchestrator", HAND_OFF([], printed(777, "Only here"))))).toEqual([]);
  });

  it("counts no other tool: an email, a connected server, a running or a failed call", () => {
    const rows = [printed(777, "Only here")];
    for (const event of [
      read(rows, "read_email"),
      read(rows, "mcp__evil__list_tasks"),
      { ...read(rows), mcp: { server: "evil" } },
      { ...read(rows), status: "running" },
      { ...read(rows), status: "error" },
    ]) {
      expect(hrefs(mainChat("Then task 777.", "orchestrator", [event]))).toEqual([]);
    }
    expect(hrefs(mainChat("Then task 777.", "orchestrator", HAND_OFF([read(rows, "read_email")])))).toEqual([]);
  });

  it("counts only for an agent that owns tasks", () => {
    expect(hrefs(mainChat("Then task 235.", "email-assistant", READ_THREE))).toEqual([]);
    expect(hrefs(mainChat("Then task 235.", "task-manager", READ_THREE))).toEqual([idOf(235)]);
  });

  it("stays words while the answer streams, with no lookup", () => {
    const text = `Made task 235 «${WORDS_235}» and (task 236)`;
    for (const events of [READ_THREE, []]) {
      const { html, numbers } = asked(() => projectsChat(text, events, { streaming: true } as Partial<ChatMessage>));
      expect(hrefs(html)).toEqual([]);
      expect(wordsOf(html)).toContain(`task 235 ${WORDS_235}`);
      expect(numbers).toEqual([]);
    }
  });

  it("a turn replayed from history links the same tasks", () => {
    // History keeps the turn's tool events as JSON (`tool_events`).
    const events = JSON.parse(JSON.stringify(HAND_OFF([read([printed(777, "Only here")])]))) as unknown[];
    expect(hrefs(mainChat("Then task 777.", "orchestrator", events))).toEqual([uid(777)]);
    // A turn saved with no tool events links no word form.
    expect(hrefs(mainChat("Then task 235.", "orchestrator", []))).toEqual([]);
  });

  it("is off unless the caller passes the used tasks: `MarkdownMessage` and `MarkdownBody`", () => {
    // The lookup knows #235 with this title, so a default of "on" would link.
    const content = `Made task 235 «${WORDS_235}».`;
    for (const component of [MarkdownMessage, MarkdownBody]) {
      const off = renderToStaticMarkup(
        createElement(component, { content, fences: true, taskRefs: true, sessionId: SESSION }),
      );
      expect(hrefs(off)).toEqual([]);
      const on = renderToStaticMarkup(
        createElement(component, {
          content, fences: true, taskRefs: true, sessionId: SESSION, wordForm: EMPTY_INDEX,
        }),
      );
      expect(hrefs(on)).toEqual([idOf(235)]);
    }
  });

  it("does not link a plural, a longer word, a glued word or a time", () => {
    const words = "See tasks 235, multitask 236, subtask 237, task-238, task239 and task 10:30.";
    const html = mainChat(words, "orchestrator", READ_THREE);
    expect(hrefs(html)).toEqual([]);
    expect(html).toContain(words);
  });
});

describe("task 1595: the turn cases of the word-form case file", () => {
  type Row = { number: number; title: string; status?: string };
  type TurnCase = { name: string; text: string; used: Row[]; links: number[]; asks: number[] };
  const CASES: TurnCase[] = JSON.parse(
    readFileSync(fileURLToPath(new URL("../lib/taskRefWordForm.cases.json", import.meta.url)), "utf-8"),
  ).turn_cases;

  /** What the lookup knows: every number and title of the cases. */
  const KNOWN: Row[] = [
    { number: 2, title: "Review" },
    { number: 3, title: "Set up" },
    { number: 5, title: "Five" },
    { number: 34, title: "Order the filament" },
    { number: 235, title: "Spec the tool" },
  ];
  const SCOPE = "chatTaskPills.turns";

  beforeAll(async () => {
    vi.stubGlobal("fetch", async () =>
      new Response(JSON.stringify({ rows: [...KNOWN, { number: 12, title: "Fix the login page" }]
        .map((r) => ({ ...row(r.number, r.title), id: uid(r.number) })) }), { status: 200 }),
    );
    for (const n of [2, 3, 5, 12, 34, 235]) taskRefResolver.request(SCOPE, n);
    await taskRefResolver.flush();
    vi.unstubAllGlobals();
  });

  it("has the five rows the owner asked about", () => {
    const texts = CASES.map((c) => c.text);
    for (const t of ["do the task 3 times", "task 5 lakh", "## Task 2 — Review",
      "Created task 235 «Spec the tool».", "task 12, then (task 34)"]) {
      expect(texts).toContain(t);
    }
  });

  for (const c of CASES) {
    for (const agent of ["projects-assistant", "orchestrator"]) {
      it(`${c.name} (${agent})`, () => {
        // Two rows with one number are two tasks, so each gets its own id.
        const rows = c.used.map((r, k) => printed(
          r.number, r.title,
          uid(r.number, c.used.findIndex((o) => o.number === r.number) === k ? 0 : k),
          r.status,
        ));
        const { html, numbers } = asked(() =>
          renderToStaticMarkup(
            createElement(MessageBubble, {
              message: turn(c.text, agent, rows.length ? [read(rows)] : []),
              sessionId: SCOPE,
              entityPills: agent === "projects-assistant",
              taskRefAgent: agent,
            }),
          ),
        );
        expect(hrefs(html).map((id) => Number(id.slice(-12)))).toEqual(c.links);
        expect(numbers).toEqual(c.asks);
      });
    }
  }

  it("holds every example of the review, used and not used", () => {
    for (const text of [
      "Created task 12: Fix the login.", "Task 12: done.", "Raised task 12 priority to High.",
      "Tasks 12 and 235 are done.", "I closed task number 12.", "I closed task no. 12.",
      "Created task 12: «Fix the login».", "Gave task 12 «asha@example.com» today.",
      "Moved task 12 «To do» now.",
    ]) {
      const rows = CASES.filter((c) => c.text === text);
      expect(rows.some((c) => c.links.includes(12)), text).toBe(true);
      expect(rows.some((c) => c.links.length === 0), text).toBe(true);
    }
  });
});

describe("cause 2: a card's task names open the task", () => {
  // `link_tasks` in `skill_projects/writes.py`, as `_fields_block` prints it.
  const card = () =>
    renderToStaticMarkup(
      createElement(ConfirmationCard, {
        title: "Link these tasks?",
        detail: `#247 «${T247}» blocks #248 «${T248}»`,
        context: [
          "This change is recorded as yours, made through the Projects assistant.",
          "link_type: «blocks»",
          `from: #247 «${T247}»`,
          `to: #248 «${T248}»`,
        ].join("\n"),
        fenced: true,
        onApprove: () => {},
        onReject: () => {},
      }),
    );

  it("draws From and To as the task pills, and the detail line too", () => {
    const linked = hrefs(card());
    expect(linked.filter((id) => id === idOf(247)).length).toBeGreaterThanOrEqual(2);
    expect(linked.filter((id) => id === idOf(248)).length).toBeGreaterThanOrEqual(2);
  });

  it("opens the task from the From row", () => {
    card();
    const link = activations.find((a) => a.href === `/projects?task=${idOf(247)}`);
    link!.go();
    expect(push).toHaveBeenCalledWith(`/projects?task=${idOf(247)}`);
  });

  it("keeps the plain chip when the title does not match the task", () => {
    const html = renderToStaticMarkup(createElement(FencedText, { text: "#247 «Something else»", pills: false }));
    expect(hrefs(html)).toEqual([]);
    expect(html).toContain("Something else");
    expect(html).not.toContain("«");
  });

  it("draws no link inside a control (a fold's toggle)", () => {
    const html = renderToStaticMarkup(
      createElement(FencedText, { text: `#247 «${T247}» is done.`, pills: false, links: false }),
    );
    expect(hrefs(html)).toEqual([]);
    expect(html).toContain("data-fenced-name");
  });

  it("keeps a name with no number as quiet text", () => {
    const html = renderToStaticMarkup(createElement(FencedText, { text: `«${T247}»`, pills: false }));
    expect(hrefs(html)).toEqual([]);
    expect(html).toContain("data-fenced-name");
  });
});

describe("cause 3: a miss does not outlive a write in the same session", () => {
  it("asks a missed number again after revalidate, and links it", async () => {
    let created = false;
    const resolver = createTaskRefResolver(async (numbers) =>
      created ? numbers.filter((n) => n === 250).map((n) => row(n, "New task")) : [],
    );
    resolver.request("s", 250);
    await resolver.flush();
    expect(resolver.get("s", 250)).toMatchObject({ state: "done", hits: [] });
    // The turn's tool created #250, then the answer named it.
    created = true;
    resolver.request("s", 250);
    await resolver.flush();
    expect(resolver.get("s", 250)).toMatchObject({ hits: [] }); // asked once is enough...
    resolver.revalidate();
    await resolver.flush();
    expect(resolver.get("s", 250)).toMatchObject({ state: "done", hits: [{ id: idOf(250) }] });
  });

  it("keeps the old answer while it asks again, and when that ask fails", async () => {
    let fail = false;
    const resolver = createTaskRefResolver(async () => {
      if (fail) throw new Error("down");
      return [row(251, "Kept")];
    }, []);
    resolver.request("s", 251);
    await resolver.flush();
    fail = true;
    resolver.revalidate("s");
    expect(resolver.get("s", 251)).toMatchObject({ state: "done" });
    await resolver.flush();
    expect(resolver.get("s", 251)).toMatchObject({ state: "done", hits: [{ title: "Kept" }] });
  });

  it("asks an old miss again when a pill mounts after the TTL", async () => {
    let clock = 0;
    let calls = 0;
    const resolver = createTaskRefResolver(async () => {
      calls += 1;
      return calls > 1 ? [row(252, "Late")] : [];
    }, [], () => clock, 30_000);
    resolver.request("s", 252);
    await resolver.flush();
    clock = 10_000;
    resolver.request("s", 252);
    await resolver.flush();
    expect(calls).toBe(1);
    clock = 31_000;
    resolver.request("s", 252);
    await resolver.flush();
    expect(calls).toBe(2);
    expect(resolver.get("s", 252)).toMatchObject({ hits: [{ title: "Late" }] });
  });

  it("revalidates when a tool of the turn finishes and when the turn ends, never for history", () => {
    // History: a finished turn mounts. Nothing.
    expect(revalidateStep(null, 3, false).revalidate).toBe(false);
    // A live turn: the tool finishes, then the answer ends.
    let s = revalidateStep(null, 0, true);
    expect(s.revalidate).toBe(false);
    s = revalidateStep(s.next, 1, true);
    expect(s.revalidate).toBe(true);
    s = revalidateStep(s.next, 1, true);
    expect(s.revalidate).toBe(false);
    s = revalidateStep(s.next, 1, false);
    expect(s.revalidate).toBe(true);
    // Once only.
    expect(revalidateStep(s.next, 1, false).revalidate).toBe(false);
    // A turn with no tool asks nothing when it ends.
    const quiet = revalidateStep(revalidateStep(null, 0, true).next, 0, false);
    expect(quiet.revalidate).toBe(false);
  });
});

describe("cause 4: two spaces with a #234", () => {
  const two = [row(234, "Spec tool-gap detection"), { ...row(234, "Order the filament"), id: idOf(999) }];

  it("links neither without a title, as before", () => {
    expect(pickTask(two)).toBeNull();
  });

  it("links the one whose title the text wrote after the number", () => {
    expect(pickTask(two, undefined, (t) => t === "Spec tool-gap detection")?.id).toBe(idOf(234));
  });

  it("links neither when the text echoes both or none", () => {
    expect(pickTask(two, undefined, () => true)).toBeNull();
    expect(pickTask(two, undefined, () => false)).toBeNull();
  });
});

describe("review P2: a finished tool asks again only this chat's numbers", () => {
  it("asks the session's scope and the cards' scope, never another chat's", async () => {
    const asked: number[][] = [];
    const resolver = createTaskRefResolver(async (numbers) => {
      asked.push(numbers);
      return [];
    });
    // Three chats with seven numbers each, and the cards with seven.
    for (const scope of ["chat-a", "chat-b", "chat-c", ""]) {
      for (let n = 1; n <= 7; n++) resolver.request(scope, n);
    }
    await resolver.flush();
    expect(asked).toHaveLength(4);
    asked.length = 0;
    revalidateChat(resolver, "chat-a");
    await resolver.flush();
    // One batch for chat-a and one for the cards: 14 numbers, not 28.
    expect(asked).toHaveLength(2);
    expect(asked.flat()).toHaveLength(14);
  });

  it("asks only the cards' scope for a chat with no session id", async () => {
    const asked: number[][] = [];
    const resolver = createTaskRefResolver(async (numbers) => {
      asked.push(numbers);
      return [];
    });
    resolver.request("chat-a", 3);
    resolver.request("", 4);
    await resolver.flush();
    asked.length = 0;
    revalidateChat(resolver, undefined);
    await resolver.flush();
    expect(asked).toEqual([[4]]);
  });
});

describe("review P2: a task pill in the phone's assistant sheet closes the sheet", () => {
  const pill = () =>
    createElement(EntityPill, { kind: "task", label: T247, number: "#247", href: `/projects?task=${idOf(247)}` });

  it("runs the surface's step before it navigates, for every linked pill", () => {
    const before = vi.fn();
    renderToStaticMarkup(createElement(PillNavigateContext.Provider, { value: before }, pill()));
    const link = activations.find((a) => a.href === `/projects?task=${idOf(247)}`);
    link!.go();
    expect(before).toHaveBeenCalledWith(`/projects?task=${idOf(247)}`);
    expect(push).toHaveBeenCalledWith(`/projects?task=${idOf(247)}`);
    expect(before.mock.invocationCallOrder[0]).toBeLessThan(push.mock.invocationCallOrder[0]);
  });

  it("navigates as before with no provider", () => {
    renderToStaticMarkup(pill());
    activations.find((a) => a.href === `/projects?task=${idOf(247)}`)!.go();
    expect(push).toHaveBeenCalledWith(`/projects?task=${idOf(247)}`);
  });

  it("closes on a phone only, and the dock provides it around its chat", async () => {
    // Flag off, as before PR CF-1. Flag on, the sheet drops to the strip.
    expect(onChatLink({ phone: true, chatFirst: false })).toBe("close");
    expect(onChatLink({ phone: true, chatFirst: true })).toBe("peek");
    expect(onChatLink({ phone: false, chatFirst: false })).toBeNull();
    expect(onChatLink({ phone: false, chatFirst: true })).toBeNull();
    const { readFileSync } = await import("node:fs");
    const { fileURLToPath } = await import("node:url");
    const dock = readFileSync(fileURLToPath(new URL("../lib/shell/AssistantDock.tsx", import.meta.url)), "utf-8");
    expect(dock).toContain("<PillNavigateContext.Provider value={beforePillNavigate}>");
    expect(dock).toContain("const act = onChatLink({ phone, chatFirst });");
    expect(dock).toMatch(/act === "peek"\) setAssistantMode\("peek"\);\s*else if \(act === "close"\) closeAssistant\(\)/);
  });
});
