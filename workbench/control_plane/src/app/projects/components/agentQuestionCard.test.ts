/**
 * `AgentQuestionCard` — the one answer component (WS-55 EA-18b,
 * `external_agent_access.md` §12.8). The run panel and the Questions list both
 * render it, and this file holds its five states.
 *
 * Mutations caught, by test:
 * - an option card draws for a reader the server says may not answer;
 * - a typed archive request draws the generic card with free text;
 * - another member sees Approve and Decline of a request;
 * - the answered state loses "Answered by <name>";
 * - `allow_multiple` draws one choice and not check boxes;
 * - the run panel keeps its own copy of the card (source test);
 * - CIV-14b: a question with images draws no picture, a picture comes from
 *   another path than the cookie serve route, or a click opens nothing;
 * - CIV-14b fix round 1: a picture that fails to load draws no "Removed"
 *   tile, or that tile is an active button.
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));

import { goneOfRow, questionActivity, questionsPage } from "../lib/agentQuestions";
import {
  AGENT_IMAGES_MAX,
  type AgentActivity,
  activityImages,
  agentImageUrl,
  newestEphemeral,
  newestEphemeralActivity,
} from "../lib/agentRuns";
import type { AttachmentRow } from "../lib/api";
import { previewKind } from "../lib/preview";
import {
  AgentImageStripView,
  type AgentImageStripViewProps,
  REMOVED_TEXT,
  REMOVED_TIP,
} from "./AgentImageStrip";
import { AgentPill } from "./AgentPill";
import { AgentQuestionCard, type AgentQuestionCardProps } from "./AgentQuestionCard";
import { AttachmentViewer, ImageStage, SWIPE_MIN_PX, neighbours } from "./AttachmentViewer";

const ELICITATION: AgentActivity = {
  id: "e1",
  seq: 3,
  type: "elicitation",
  content: { body: "Which database?" },
  signal: "select",
  signal_metadata: {
    options: [
      { id: "pg", label: "Postgres", recommended: true },
      { id: "my", label: "MySQL" },
    ],
    allow_multiple: false,
  },
};

const ARCHIVE: AgentActivity = {
  id: "e2",
  seq: 4,
  type: "elicitation",
  content: { body: "Archive this task?" },
  content_metadata: {
    request: { kind: "archive_task", expires_at: new Date(Date.now() + 3_600_000).toISOString() },
  },
  signal: "select",
  signal_metadata: {
    options: [
      { id: "approve", label: "Approve" },
      { id: "decline", label: "Decline" },
    ],
  },
};

const noop = () => {};

function draw(over: Partial<AgentQuestionCardProps> = {}) {
  return renderToStaticMarkup(
    createElement(AgentQuestionCard, {
      elicitation: ELICITATION,
      run: { member_email: "priya.rao@example.com" },
      clientLabel: "Claude Code",
      open: true,
      archiveMine: false,
      onAnswer: noop,
      onDecision: noop,
      ...over,
    }),
  );
}

describe("an open question", () => {
  const html = draw();

  it("draws the chat's card with the agent's options in order and the recommended mark", () => {
    expect(html).toContain('data-elicitation-card="open"');
    expect(html.indexOf("Postgres")).toBeGreaterThan(-1);
    expect(html.indexOf("Postgres")).toBeLessThan(html.indexOf("MySQL"));
    expect(html.toLowerCase()).toContain("recommended");
  });

  it("offers a free-text field beside the options", () => {
    // ASK-2 (task 5888): "Something else…" opens the line.
    expect(html).toContain("data-elicitation-other");
    expect(html).toContain("Something else…");
  });

  it("names the agent in the line beside Submit", () => {
    expect(html).toContain("The agent reads your answer at its next step.");
  });

  it("draws check boxes for allow_multiple", () => {
    const multi = draw({
      elicitation: {
        ...ELICITATION,
        signal_metadata: { ...ELICITATION.signal_metadata, allow_multiple: true },
      },
    });
    // The shared card draws a circle for one choice and a box for many.
    expect(multi).toMatch(/lucide-square/);
    expect(multi).not.toMatch(/lucide-circle[^-]/);
    expect(html).toMatch(/lucide-circle/);
    expect(html).not.toMatch(/lucide-square/);
  });

  it("draws nothing once the question no longer waits", () => {
    expect(draw({ open: false })).toBe("");
  });
});

describe("a question that nobody can answer (SW-121e2)", () => {
  it("draws the gone line in place of the read-only line, with no option and no field", () => {
    for (const canAnswer of [false, true]) {
      const html = draw({ canAnswer, addresseeGone: "Lena" });
      expect(html).toContain('data-agent-question="readonly"');
      expect(html).toContain("data-agent-question-gone");
      expect(html).toContain("Lena can no longer open this task. The agent must ask again.");
      expect(html).not.toContain("can answer this");
      expect(html).not.toContain("<textarea");
      expect(html).not.toContain('data-elicitation-card="open"');
    }
  });

  it("draws as before with no prop", () => {
    expect(draw({ canAnswer: false })).not.toContain("data-agent-question-gone");
    expect(draw({ addresseeGone: null })).toContain('data-elicitation-card="open"');
  });

  it("is read by the run panel from the server's key only", () => {
    const panel = readFileSync(
      fileURLToPath(new URL("./AgentRunPanel.tsx", import.meta.url)),
      "utf8",
    );
    expect(panel).toContain("goneAddressee(live.open_elicitation, elicitation, activities)");
    expect(panel).toContain("addresseeGone={");
  });
});

describe("the Questions list is the second host of the gone line (SW-121e3)", () => {
  const source = (name: string) =>
    readFileSync(fileURLToPath(new URL(name, import.meta.url)), "utf8");

  it("passes the server's key to the card, and draws the gone line with no control", () => {
    const view = source("./QuestionsView.tsx");
    expect(view).toContain("addresseeGone={goneOfRow(row)}");
    expect(view).toContain("whyTag(row.why, row.addressee, row.addressee_gone === true)");
    const [row] = questionsPage({
      rows: [{
        run_id: "r1", activity_id: "a1", task_id: "t1", task_title: "T",
        question: { body: "Which database?", options: [{ label: "pg" }] },
        can_answer: true, why: "asked_you", addressee_gone: true,
        addressee: { name: "Lena Berg", is_you: false },
      }],
    }).rows;
    const html = draw({ canAnswer: row.can_answer, addresseeGone: goneOfRow(row) });
    expect(html).toContain("data-agent-question-gone");
    expect(html).toContain("Lena can no longer open this task. The agent must ask again.");
    expect(html).not.toContain('data-elicitation-card="open"');
    expect(html).not.toContain("<textarea");
  });

  it("the pill of the task panel reads the run's key, and the run panel merges it", () => {
    const pill = (task: Record<string, unknown>) =>
      renderToStaticMarkup(
        createElement(AgentPill, {
          state: task.agent_state as string,
          size: "sm",
          memberEmail: task.agent_member_email as string,
          viewerEmail: "ravi@example.com",
          gone: task.agent_addressee_gone === true,
        }),
      );
    const row = { agent_state: "awaiting", agent_member_email: "ravi@example.com" };
    // A gone run: neither "Needs you" nor "Waiting for".
    for (const viewer of ["ravi@example.com", "other@example.com"]) {
      const html = renderToStaticMarkup(
        createElement(AgentPill, {
          state: "awaiting", memberEmail: "ravi@example.com", viewerEmail: viewer, gone: true,
        }),
      );
      expect(html).toContain("Ask again");
      expect(html).not.toContain("Needs you");
      expect(html).not.toContain("Waiting for");
    }
    // Flag off, no key: the pill reads as on main.
    expect(pill(row)).toContain("Needs you");
    expect(pill({ ...row, agent_addressee_gone: false })).toContain("Needs you");
    expect(pill({ ...row, agent_member_email: "lena@example.com" })).toContain("Waiting for");
    // The hosts: the run panel reports the fact, the task panel keeps it in
    // its own state, and the task row (a save replaces it) never holds it.
    const panel = source("./TaskPanel.tsx");
    expect(panel).toContain("gone={gone.id === task.id && gone.gone}");
    expect(panel).toContain("onRunGone={(id, g) => setGone({ id, gone: g })}");
    expect(source("./TaskBody.tsx")).toContain("onRunGone={onRunGone}");
    const run = source("./AgentRunPanel.tsx");
    expect(run).toContain("useRunGone(run, task.id, enabled === true, onRunGone)");
    const hook = source("./useRunGone.ts");
    expect(hook).toContain("goneReport(() => callback.current, taskId, gone)");
    // No DOM test tool runs an effect here, so the wiring is pinned: the task
    // id is a dependency, and an effect (never a render) writes the ref.
    expect(hook).toContain("[gone, taskId]);");
    expect(hook).toMatch(/useEffect\(\(\) => \{\s*callback\.current = onRunGone;\s*\}, \[onRunGone\]\);/);
    expect(hook.match(/callback\.current = /g)).toHaveLength(1);
    // The longer gone title wraps. The live title keeps its one line.
    expect(run).toContain("wrap={asking && gone !== null}");
    expect(run).toContain("BLOCK_COPY.asksAgain(who)");
    for (const text of [panel, run, source("../lib/api.ts")]) {
      expect(text).not.toContain("agent_addressee_gone");
    }
  });

  it("offers no stand-in button on a gone question", () => {
    const onStandIn = vi.fn();
    expect(draw({ onStandIn })).toContain("data-stand-in-card-action");
    expect(draw({ onStandIn, addresseeGone: "Lena" })).not.toContain("data-stand-in-card-action");
    expect(draw({ onStandIn, addresseeGone: "" })).not.toContain("data-stand-in-card-action");
  });
});

describe("a reader who may not answer", () => {
  const html = draw({ canAnswer: false });

  it("shows the question read-only with who can answer it", () => {
    expect(html).toContain('data-agent-question="readonly"');
    expect(html).toContain("Which database?");
    expect(html).toContain("Only Priya, the creator of the task, its assignees, or an owner, admin or manager can answer this");
  });

  it("draws no option and no Submit", () => {
    expect(html).not.toContain("data-elicitation-card");
    expect(html).not.toContain("Postgres");
    expect(html).not.toContain("<button");
  });

  it("treats an absent flag as the old rule, so the card is open", () => {
    expect(draw({ canAnswer: undefined })).toContain('data-elicitation-card="open"');
  });
});

describe("a typed archive request", () => {
  it("draws the server's two options and no free text for the run's member", () => {
    const html = draw({ elicitation: ARCHIVE, archiveMine: true });
    expect(html).toContain('data-archive-request="mine"');
    expect(html).toContain("Archive request");
    expect(html).toContain("Approve");
    expect(html).toContain("Decline");
    expect(html).not.toContain("<textarea");
  });

  it("shows every other member the request and who must answer it, with no button", () => {
    const html = draw({ elicitation: ARCHIVE, archiveMine: false });
    expect(html).toContain('data-archive-request="waiting"');
    expect(html).toContain("Waiting for Priya");
    expect(html).not.toContain("<button");
    expect(html).not.toContain("<textarea");
  });

  it("reads the list row's kind from the server and not from the activity", () => {
    // A list row has no request stamp. The kind says it is a request.
    const bare: AgentActivity = { ...ARCHIVE, content_metadata: null };
    const html = draw({ elicitation: bare, archiveMine: true, kind: "archive_request", expired: false });
    expect(html).toContain('data-archive-request="mine"');
  });

  it("an expired request lets the member Decline it and nobody else", () => {
    const old: AgentActivity = {
      ...ARCHIVE,
      content_metadata: { request: { kind: "archive_task", expires_at: "2020-01-01T00:00:00Z" } },
    };
    const mine = draw({ elicitation: old, archiveMine: true });
    const other = draw({ elicitation: old, archiveMine: false });
    expect(mine).toContain('data-archive-request="expired"');
    expect(mine).toContain("data-archive-decline");
    expect(other).toContain('data-archive-request="expired"');
    expect(other).not.toContain("data-archive-decline");
  });
});

describe("an answered question", () => {
  const prompt: AgentActivity = {
    id: "p1",
    seq: 5,
    type: "prompt",
    content: { selected: ["pg"] },
    actor: "asha.nair@example.com",
    in_reply_to: "e1",
  };

  it("reads 'Answered by <name>: <labels>' and nothing else", () => {
    const html = draw({ answer: prompt, open: false });
    expect(html).toContain("data-agent-answered");
    expect(html).toContain("Answered by Asha Nair: Postgres");
    expect(html).not.toContain("data-elicitation-card");
  });

  it("uses the directory name when the host has one", () => {
    const html = draw({
      answer: prompt,
      open: false,
      personLabels: new Map([["asha.nair@example.com", "Asha N."]]),
    });
    expect(html).toContain("Answered by Asha N.");
  });
});

describe("one component, no copy", () => {
  const dir = fileURLToPath(new URL(".", import.meta.url));
  const panel = readFileSync(`${dir}AgentRunPanel.tsx`, "utf8");
  const list = readFileSync(`${dir}QuestionsView.tsx`, "utf8");

  it("the run panel and the list both render AgentQuestionCard", () => {
    expect(panel).toContain("<AgentQuestionCard");
    expect(list).toContain("<AgentQuestionCard");
  });

  it("neither host draws the question card by hand", () => {
    // SW-43b: the panel's one `<ElicitationCard` is the "Change answer" form
    // (`key={`change-...`}`). The first answer and the archive form are the card.
    const hand = panel.match(/<ElicitationCard[^>]*>/g) ?? [];
    expect(hand.length).toBeLessThanOrEqual(1);
    for (const h of hand) expect(panel.slice(panel.indexOf(h), panel.indexOf(h) + 120)).toMatch(/change-/);
    expect(list).not.toContain("<ElicitationCard");
  });

  it("the run panel reads can_answer off the run, and reads an absent flag as true", () => {
    expect(panel).toContain("live.can_answer !== false");
  });

  it("a failed send resets the exit gate and never remounts the card", () => {
    // A remount would throw away the typed text and the picks (DESIGN_SYSTEM §9).
    for (const host of [panel, list]) {
      // No key may hold a failure or retry count.
      expect(host).not.toMatch(/<AgentQuestionCard[^>]*\bkey=\{[^}]*(retry|fail|attempt)/i);
      expect(host).toContain("retryToken=");
    }
    // A new question is a new card (review of #945, P1): the panel keys on the
    // question id. SW-43b's `cardNonce` joins the key: it moves only when an
    // "Are you sure?" step starts, never on a failed send.
    expect(panel).toMatch(/<AgentQuestionCard\s+key=\{`\$\{elicitation\.id\}:\$\{cardNonce\}`\}/);
    expect(list).toContain("attempts[row.activity_id]");
    const card = readFileSync(`${dir}../../../components/ElicitationCard.tsx`, "utf8");
    expect(card).toMatch(/\}, \[closed, retryToken\]\)/);
    expect(card).toMatch(/exit\.current = cardExit\(\)/);
  });

  it("the panel bumps the token for a failed answer only, not for a failed Stop", () => {
    const write = panel.slice(panel.indexOf("async function write("), panel.indexOf("async function submitAnswer"));
    expect(write).not.toContain("setRetryToken");
    const submit = panel.slice(panel.indexOf("async function submitAnswer"), panel.indexOf("async function withdraw"));
    expect(submit.match(/setRetryToken/g)?.length).toBe(2);
    const stop = panel.slice(panel.indexOf("async function stop()"), panel.indexOf("return (\n    <section"));
    expect(stop).not.toContain("setRetryToken");
  });

  it("the list dims old rows and clears them after a failed read of a changed query", () => {
    expect(list).toContain("rowsAreStale(");
    expect(list).toContain("aria-busy={stale || undefined}");
    expect(list).toContain("keepRowsAfterFailedRead(");
  });

  it("the list has a Retry for a failed read and passes the server's expiry", () => {
    expect(list).toContain("Retry");
    expect(list).not.toContain("expired={false}");
  });

  it("the list sends a typed request to archive-approval and not to the generic route", () => {
    expect(list).toContain("agentRunsApi.archiveApproval");
    expect(list).toContain("agentRunsApi.post");
  });
});

describe("images on a question (CIV-14b, external_agent_access.md §12.9)", () => {
  const A = "00000000-0000-4000-8000-000000009801";
  const B = "00000000-0000-4000-8000-000000009802";
  // The gateway adds `url` at each read: the cookie serve route.
  const served = (id: string, name: string) => `/api/projects/attachments/${id}/${name}`;
  const WITH_IMAGES: AgentActivity = {
    ...ELICITATION,
    content: {
      body: "Which layout?",
      attachments: [
        { attachment_id: A, name: "layout one.png", mime: "image/png", size: 4096,
          url: served(A, "layout one.png") },
        { attachment_id: B, name: "after.webp", mime: "image/webp", size: 2048,
          url: served(B, "after.webp") },
      ],
    },
  };
  const dir = fileURLToPath(new URL(".", import.meta.url));
  const strip = readFileSync(`${dir}AgentImageStrip.tsx`, "utf8");
  const card = readFileSync(`${dir}AgentQuestionCard.tsx`, "utf8");
  const panel = readFileSync(`${dir}AgentRunPanel.tsx`, "utf8");

  it("draws an img for each id, from the cookie serve route", () => {
    const html = draw({ elicitation: WITH_IMAGES });
    const sources = [...html.matchAll(/<img[^>]*\ssrc="([^"]+)"/g)].map((m) => m[1]);
    // The served path, with a name segment that needs no escape.
    expect(sources).toEqual([
      `/api/projects/attachments/${A}/layout_one.png`,
      `/api/projects/attachments/${B}/after.webp`,
    ]);
    expect(html).toContain('data-agent-images="2"');
    // The question card still draws, below the pictures.
    expect(html).toContain('data-elicitation-card="open"');
    expect(html.indexOf("data-agent-images")).toBeLessThan(html.indexOf("data-elicitation-card"));
  });

  it("each picture is a button named for its full-size view", () => {
    const html = draw({ elicitation: WITH_IMAGES });
    expect(html).toContain('aria-label="Open image 1 of 2 at full size: layout one.png"');
    expect(html).toContain('aria-label="Open image 2 of 2 at full size: after.webp"');
    expect(html).toContain('aria-label="Images from Claude Code"');
    // G8: the picture keeps its space while it loads.
    // The owner (2026-12-10): at least 160 px high, the whole picture, its name under it.
    expect(html).toMatch(/<img[^>]*class="[^"]*\bh-40\b[^"]*\bobject-contain\b/);
    expect(html).not.toMatch(/<img[^>]*object-cover/);
    expect(html).toContain(">layout one.png</span>");
    expect(html).toContain("overflow-x-auto");
    // The row scrolls, so no picture shrinks to fit: each item holds its size.
    expect(html).toMatch(/<li class="shrink-0"/);
  });

  // Fix round 1, item 6. The runner has no DOM, and `Modal` draws nothing on
  // the server. `AgentImageStripView` holds no hook, so these tests read its
  // element tree, press a button there, and draw it again with the state
  // that the press set. `AgentImageStrip` only holds that state.
  type Node = { type: unknown; props: Record<string, unknown> };
  function nodes(tree: unknown): Node[] {
    const out: Node[] = [];
    const walk = (node: unknown): void => {
      if (Array.isArray(node)) {
        node.forEach(walk);
        return;
      }
      if (!node || typeof node !== "object" || !("props" in node)) return;
      out.push(node as Node);
      walk((node as Node).props.children);
    };
    walk(tree);
    return out;
  }
  const rows = activityImages(WITH_IMAGES);
  const view = (over: Partial<AgentImageStripViewProps> = {}) =>
    nodes(
      AgentImageStripView({
        images: rows,
        agentLabel: "Claude Code",
        opened: null,
        broken: new Set<string>(),
        onOpen: noop,
        onBroken: noop,
        onClose: noop,
        ...over,
      }),
    );
  const by = (tree: Node[], key: string, id: string) => tree.find((n) => n.props[key] === id);
  const viewerOf = (tree: Node[]) => tree.find((n) => n.type === AttachmentViewer);

  it("a click on a picture opens that image at full size in the one attachment viewer", () => {
    // Mutation: make the button's onClick do nothing, or pass the viewer
    // no file, and this test fails.
    let opened: AttachmentRow | null = null;
    const onOpen = vi.fn((file: AttachmentRow) => {
      opened = file;
    });
    const before = view({ onOpen });
    expect(viewerOf(before)?.props.file).toBeNull();
    (by(before, "data-agent-image-open", B)?.props.onClick as () => void)();
    expect(onOpen).toHaveBeenCalledWith(rows[1]);
    const onClose = vi.fn();
    const after = view({ opened, onClose });
    const shown = viewerOf(after);
    expect(shown?.props.file).toBe(rows[1]);
    (shown?.props.onClose as () => void)();
    expect(onClose).toHaveBeenCalledTimes(1);
    // The viewer draws that image at full size, from its served path.
    const full = nodes(AttachmentViewer({ file: rows[1], onClose: noop }));
    const img = full.find((n) => n.type === "img");
    expect(img).toBeUndefined(); // the picture is drawn by `ImageStage`, a child component
    const stage = full.find((n) => n.type === ImageStage);
    expect(stage?.props.file).toBe(rows[1]);
    const drawn = renderToStaticMarkup(createElement(ImageStage, { file: rows[1], prev: null, next: null }));
    expect(drawn).toContain(`src="/api/projects/attachments/${B}/after.webp"`);
    for (const row of rows) expect(previewKind(row.mime)).toBe("image");
    // The strip keeps the state that the view asks for.
    expect(strip).toContain("onOpen={setOpened}");
    expect(strip).toContain("onClose={() => setOpened(null)}");
  });

  it("the viewer opens near full window, fits the picture, and moves between the pictures", () => {
    const viewer = AttachmentViewer({ file: rows[0], onClose: noop, siblings: rows, onNavigate: noop }) as unknown as Node;
    expect(viewer.props.size).toBe("6xl");
    expect(String(viewer.props.className)).toContain("max-w-[96vw]!");
    expect(String(viewer.props.className)).toContain("h-[92dvh]");
    expect(String(viewer.props.className)).toContain("max-sm:h-full"); // fills the screen on a phone
    expect(String(viewer.props.className)).toContain("max-sm:max-h-full"); // Modal caps the height unless the caller sets one
    // The strip hands the viewer the pictures of the question, and the open call to move.
    const tree = view({ opened: rows[0] });
    expect(viewerOf(tree)?.props.siblings).toEqual(rows);
    expect(viewerOf(tree)?.props.onNavigate).toBe(noop);
    // A removed picture is not a stop on the way.
    expect(viewerOf(view({ opened: rows[1], broken: new Set([A]) }))?.props.siblings).toEqual([rows[1]]);
    expect(neighbours(rows[0], rows)).toMatchObject({ index: 0, total: 2, prev: null, next: rows[1] });
    expect(neighbours(rows[1], rows)).toMatchObject({ index: 1, prev: rows[0], next: null });
    expect(neighbours(rows[0], [rows[0]]).total).toBe(1); // one picture: no Back or Next
    expect(SWIPE_MIN_PX).toBeGreaterThanOrEqual(40);
    const html = renderToStaticMarkup(
      createElement(ImageStage, { file: rows[0], prev: null, next: rows[1], onNavigate: noop }),
    );
    expect(html).toContain('data-image-zoom="fit"');
    expect(html).toMatch(/<img[^>]*class="[^"]*\bobject-contain\b/);
    expect(html).toContain('aria-label="Show the picture at 100%"');
    expect(html).toContain('aria-label="Next picture"');
    expect(html).toMatch(/<button[^>]*disabled=""[^>]*aria-label="Back to the previous picture"|aria-label="Back to the previous picture"[^>]*disabled=""/);
    // The picture viewer body is the shared `components/ImageStage.tsx` (task 6230).
    const src = readFileSync(new URL("../../../components/ImageStage.tsx", import.meta.url), "utf8");
    expect(src).toContain('"ArrowLeft"');
    expect(src).toContain('"ArrowRight"');
    expect(src).toContain("onTouchEnd");
    expect(src).toContain("if (isZoomed) return;"); // zoomed, the arrow keys scroll
    expect(src).toContain('addEventListener("keydown", onKey, true)'); // capture: the dialog may stop the key
  });

  it("a picture that fails to load draws a Removed tile, and that button does nothing", () => {
    // Mutation: drop the onError of the picture, or draw the tile as an
    // active button, and this test fails.
    const onBroken = vi.fn();
    (by(view({ onBroken }), "data-agent-image", A)?.props.onError as () => void)();
    expect(onBroken).toHaveBeenCalledWith(A);
    const onOpen = vi.fn();
    const broken = new Set([A]);
    const after = view({ broken, onOpen });
    const tile = by(after, "data-agent-image-removed", A);
    expect(tile?.type).toBe("button");
    expect(tile?.props.disabled).toBe(true);
    expect(tile?.props.onClick).toBeUndefined();
    expect(by(after, "data-agent-image", A)).toBeUndefined();
    expect(by(after, "data-agent-image-open", A)).toBeUndefined();
    // The other image still opens.
    (by(after, "data-agent-image-open", B)?.props.onClick as () => void)();
    expect(onOpen).toHaveBeenCalledWith(rows[1]);
    // A viewer that showed the removed image closes.
    expect(viewerOf(view({ broken, opened: rows[0] }))?.props.file).toBeNull();
    // The drawn tile: the word, its label, the tokens and the same 64 px.
    const html = renderToStaticMarkup(
      createElement(AgentImageStripView, {
        images: rows, agentLabel: "Claude Code", opened: null, broken,
        onOpen: noop, onBroken: noop, onClose: noop,
      }),
    );
    expect(html).toContain(`>${REMOVED_TEXT}<`);
    expect(html).toContain('aria-label="Image 1 of 2 was removed from the task: layout one.png"');
    expect(html).toContain(`title="${REMOVED_TIP}"`);
    expect(html).toMatch(/<button[^>]*disabled=""[^>]*data-agent-image-removed=/);
    expect(html).toMatch(/class="[^"]*\bh-40 w-40\b[^"]*\bborder-border bg-muted text-muted-foreground\b/);
    expect([...html.matchAll(/<img/g)]).toHaveLength(1);
    // The strip keeps the ids that failed, and the set only grows.
    expect(strip).toMatch(/onBroken=\{\(id\) => setBroken\(/);
  });

  it("the read-only question draws the pictures too, and the answered line draws none", () => {
    const readonly = draw({ elicitation: WITH_IMAGES, canAnswer: false });
    expect(readonly).toContain('data-agent-question="readonly"');
    expect([...readonly.matchAll(/<img/g)]).toHaveLength(2);
    const answered = draw({
      elicitation: WITH_IMAGES,
      open: false,
      answer: { id: "p9", seq: 9, type: "prompt", content: { selected: ["pg"] }, in_reply_to: "e1" },
    });
    expect(answered).not.toContain("<img");
  });

  it("a question with no images draws the card alone", () => {
    expect(draw()).not.toContain("data-agent-images");
    expect(draw()).not.toContain("<img");
  });

  it("never draws an SVG, an id of another shape, a repeat or a fifth image", () => {
    const ids = [1, 2, 3, 4, 5].map((n) => `00000000-0000-4000-8000-00000000990${n}`);
    const rows = activityImages({
      content: {
        attachments: [
          { attachment_id: "x", name: "bad.png", mime: "image/png", size: 1, url: served("x", "bad.png") },
          { attachment_id: ids[0], name: "logo.svg", mime: "image/svg+xml", size: 1,
            url: served(ids[0], "logo.svg") },
          ...ids.map((id) => ({ attachment_id: id, name: `${id}.png`, mime: "image/png", size: 1,
                                url: served(id, `${id}.png`) })),
          { attachment_id: ids[1], name: "again.png", mime: "image/png", size: 1,
            url: served(ids[1], "again.png") },
        ],
      },
    });
    expect(rows.map((r) => r.attachment_id)).toEqual(ids.slice(0, AGENT_IMAGES_MAX));
    expect(AGENT_IMAGES_MAX).toBe(4);
    expect(activityImages({ content: { attachments: null } })).toEqual([]);
    expect(activityImages(null)).toEqual([]);
  });

  it("draws only the served path of this origin for the same id, and never the MCP bytes path", () => {
    const row = { attachment_id: A, name: "a b/../c.png", mime: "image/png", size: 1 };
    expect(agentImageUrl({ ...row, url: served(A, "x") })).toBe(
      `/api/projects/attachments/${A}/a_b_.._c.png`,
    );
    expect(agentImageUrl({ ...row, name: "  ", url: served(A, "x") })).toBe(
      `/api/projects/attachments/${A}/image`,
    );
    // No url, another id, another origin, a query or a fragment: no image.
    for (const url of [undefined, served(B, "x"), `//evil.example${served(A, "x")}`,
                       `https://evil.example${served(A, "x")}`, `${served(A, "x")}?a=1`,
                       `${served(A, "x")}#f`, "javascript:alert(1)"]) {
      expect(agentImageUrl({ ...row, url })).toBeNull();
    }
    expect(activityImages({ content: { attachments: [row] } })).toEqual([]);
    for (const source of [strip, card]) {
      expect(source).not.toContain("get_attachment");
      expect(source).not.toMatch(/base64|data:image/);
    }
  });

  it("the Questions list row carries the images to the same card", () => {
    const page = questionsPage({
      rows: [{
        run_id: "r1", activity_id: "e1", task_id: "t1", task_number: 7, task_title: "Layout",
        agent_name: "Claude Code", client_via: "mcp:claude.ai", asked_at: null,
        run_started_at: null, project_path: [], can_answer: true, why: "created",
        question: { kind: "question", body: "Which layout?", options: [], allow_multiple: false,
                    attachments: WITH_IMAGES.content.attachments },
      }],
    });
    expect(activityImages(questionActivity(page.rows[0])).map((r) => r.attachment_id)).toEqual([A, B]);
  });

  it("the run panel line draws the images of the newest thought", () => {
    const thought: AgentActivity = { ...WITH_IMAGES, id: "t1", seq: 4, type: "thought" };
    const older: AgentActivity = { id: "t0", seq: 3, type: "thought", content: { body: "Earlier" } };
    expect(newestEphemeralActivity([older, thought])?.id).toBe("t1");
    expect(newestEphemeral([older, thought])).toBe("Which layout?");
    expect(panel).toContain("activityImages(newestEphemeralActivity(activities))");
    expect(panel).toContain("<AgentImageStrip images={lineImages} agentLabel={client} />");
  });
});
