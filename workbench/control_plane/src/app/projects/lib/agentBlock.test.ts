/**
 * FORGE-W5 (task 5994) — the agent block of the task card
 * (`metorite_forge.md` §11.6). One block with five states: Ask, Starting,
 * Works, Asks and Finished. The rules are pure, and the states draw through
 * `renderToStaticMarkup` in the node env.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import type { AgentConnection } from "@/app/integrations/lib/agents";
import { isKnownIcon } from "@/lib/icons";

import ElicitationCard from "@/components/ElicitationCard";

import { AgentAskLine } from "../components/AgentAskLine";
import { AgentFinished } from "../components/AgentFinished";
import { AgentResultTiles } from "../components/AgentResultTiles";
import { AgentStarting } from "../components/AgentStarting";
import { StartNote, WhereLine } from "../components/AgentWhere";
import { placesState } from "../components/useAgentPlaces";
import {
  OFFLINE_LIMIT_MS,
  STARTING_LIMIT_MS,
  askLineBody,
  type BlockPlace,
  blockRunOf,
  blockState,
  chooseStart,
  openNameOf,
  fileLook,
  instructionOf,
  lastPlaceKey,
  machineNameOf,
  placeGroups,
  placesOf,
  prStateWords,
  readLastPlace,
  resultTiles,
  startKey,
  startingView,
  summaryOf,
  tookText,
  waitsForMember,
  wordsToSend,
  writeLastPlace,
} from "./agentBlock";
import { BLOCK_COPY, STARTERS } from "./agentBlockCopy";
import { ASK_COPY, type AskOutcome, MAX_INSTRUCTION, bulkDescription, bulkLimitText, outcomeLine, startFailure } from "./askAgent";
import { type AgentActivity, type AgentResultFile, type AgentResultLink, type AgentRun, HANDOFF_MARKER } from "./agentRuns";
import { appViewerKind } from "./preview";

const here = join(__dirname, "..");
const source = (...p: string[]) => readFileSync(join(here, ...p), "utf8");

const row = (over: Partial<AgentConnection> & { place?: unknown } = {}): AgentConnection =>
  ({
    id: "c1",
    member_email: "me@x.test",
    client_name: "Claude Code",
    client_origin: "https://claude.ai",
    scopes: ["projects:read", "projects:write"],
    pinned_projects: [],
    include_personal: false,
    created_at: "2026-12-01T00:00:00Z",
    last_used_at: null,
    expires_at: "2027-12-01T00:00:00Z",
    ...over,
  }) as AgentConnection;

const place = (over: Partial<BlockPlace> = {}): BlockPlace => ({
  id: "p1",
  name: "metorite-home",
  detail: "Server, Claude Code",
  starts: "now",
  startsText: "Starts right away",
  order: 0,
  ...over,
});

const run = (over: Partial<AgentRun> = {}): AgentRun =>
  ({
    id: "r1",
    task_id: "t1",
    member_email: "me@x.test",
    client_via: "mcp:claude.ai:claude-code",
    status: "in_progress",
    state: "working",
    created_at: "2026-12-10T10:00:00Z",
    ...over,
  }) as AgentRun;

const file = (over: Partial<AgentResultFile> = {}): AgentResultFile => ({
  attachment_id: "a1",
  kind: "file",
  name: "Form demo.pptx",
  mime: "application/vnd.openxmlformats-officedocument.presentationml.presentation",
  size: 1_258_291,
  url: "/api/projects/attachments/a1/Form demo.pptx",
  ...over,
});

const link = (over: Partial<AgentResultLink> = {}): AgentResultLink => ({
  id: "l1",
  kind: "pull_request",
  provider: "github",
  ref: "acme/widgets#4310",
  repo: "acme/widgets",
  number: 4310,
  url: "https://github.com/acme/widgets/pull/4310",
  title: "Demo form in our colours",
  state: "open",
  checks_state: "passing",
  ...over,
});

describe("the words (one file, and the old words are out)", () => {
  // Mutation caught: a word of the old model in the copy file.
  const OLD_WORDS = ["Forge", "Foreman", "lane", "seat", "run", "job", "runner", "order"];
  const clean = (text: string) => {
    for (const word of OLD_WORDS) expect(text, word).not.toMatch(new RegExp(`\\b${word}s?\\b`, "i"));
  };

  it("never says Forge, Foreman, lane, seat, run, job, runner or order", () => {
    clean(source("lib", "agentBlockCopy.ts"));
  });

  // FORGE-9a, UX-5: what a member reads in the "Ask an agent" dialog.
  it("holds for each word of the Ask dialog", () => {
    const sent = { taskId: "t", ok: true, result: {} } as AskOutcome;
    const refused = { taskId: "t", ok: false, error: "" } as AskOutcome;
    const said = [
      ...Object.values(ASK_COPY),
      bulkLimitText(21),
      bulkDescription(1),
      bulkDescription(2),
      outcomeLine([sent, refused, refused]),
      outcomeLine([sent]),
      startFailure(409, ""),
      startFailure(422, ""),
      startFailure(500, ""),
    ];
    for (const text of said) clean(text);
    // The text inside the tags of the two files that draw it.
    for (const file of ["AskAgentDialog.tsx", "QuickAskFields.tsx", "AgentPlacePick.tsx"]) {
      for (const [, text] of source("components", file).matchAll(/>\s*([A-Z][^<>{}=;]*)</g)) clean(text);
      for (const [, text] of source("components", file).matchAll(/["'`]([A-Z][a-z]+(?: [^"'`\n]*)?)["'`]/g)) clean(text);
    }
  });

  it("holds the words of the contract", () => {
    expect(BLOCK_COPY.askLine).toBe("Ask an agent to do this task\u2026");
    expect(BLOCK_COPY.start).toBe("Start");
    expect(BLOCK_COPY.defaultBody).toBe("Work on this task");
    expect(BLOCK_COPY.closeTask).toBe("Looks good, close the task");
    expect(BLOCK_COPY.askChange).toBe("Ask for a change");
    expect(BLOCK_COPY.startingOn("metorite-home")).toBe("Starting on metorite-home");
    expect(BLOCK_COPY.didNotStart("metorite-home")).toBe("metorite-home did not start it");
    expect(BLOCK_COPY.waitsForOpen("VS Code")).toBe("Not started yet. Open VS Code to start it.");
    expect(STARTERS.map((c) => c.label)).toEqual(["Do this task", "Plan it first", "Review it"]);
    for (const chip of STARTERS) expect(chip.text.length).toBeGreaterThan(10);
  });

  it("uses only icons that exist", () => {
    const names = [
      "Bot", "Play", "Server", "Cloud", "Monitor", "Code", "Loader", "CircleAlert", "Hourglass",
      "RotateCw", "CircleCheck", "Check", "MessageSquarePlus", "History", "ChevronDown",
      "ChevronRight", "Presentation", "FileSpreadsheet", "FileText", "Image", "FileArchive",
      "File", "GitMerge", "GitPullRequest", "Link", "CircleHelp", "CircleStop", "Send",
    ];
    for (const name of names) expect(isKnownIcon(name), name).toBe(true);
  });

  it("the starters send plain text that a member can edit", () => {
    expect(instructionOf("")).toBe("Work on this task");
    expect(instructionOf("   ")).toBe("Work on this task");
    expect(instructionOf(" Make the form ")).toBe("Make the form");
  });
});

describe("the places", () => {
  // Mutation caught: a row that may not write is offered.
  it("drops a row that may not write to Projects", () => {
    expect(placesOf([row({ scopes: ["projects:read"] })])).toEqual([]);
  });

  it("reads `place` of the contract, and hides a row with offer false", () => {
    const rows = [
      row({ id: "a", place: { name: "VS Code on Ingenuity", detail: "Computer", starts: "when_open", starts_text: "Starts when you open it", offer: true, order: 2 } }),
      row({ id: "b", place: { name: "metorite-home", detail: "Server, Claude Code", starts: "now", starts_text: "Starts right away", offer: true, order: 0 } }),
      row({ id: "c", place: { name: "old", detail: null, starts: "offline", starts_text: "", offer: false, order: 1 } }),
    ];
    const got = placesOf(rows);
    expect(got.map((p) => p.name)).toEqual(["metorite-home", "VS Code on Ingenuity"]);
    expect(got[0]).toMatchObject({ id: "b", starts: "now", startsText: "Starts right away" });
  });

  it("falls back to a plain place while a gateway sends no `place`", () => {
    const got = placesOf([row({ credential: "box", client_name: "box-1" })]);
    expect(got).toHaveLength(1);
    expect(got[0].starts).toBe("when_open");
    expect(got[0].name).toBe("box-1, signed in 1 Dec 2026");
  });

  // Mutation caught: the last machine is ignored.
  it("chooses the last place of the member, else the first that starts now", () => {
    const a = place({ id: "a", starts: "when_open" });
    const b = place({ id: "b", starts: "now" });
    const c = place({ id: "c", starts: "now" });
    expect(chooseStart([a, b, c], "c")?.id).toBe("c");
    expect(chooseStart([a, b, c], null)?.id).toBe("b");
    expect(chooseStart([a, b, c], "gone")?.id).toBe("b");
    expect(chooseStart([a], null)?.id).toBe("a");
    expect(chooseStart([], "x")).toBeNull();
  });

  // Task 7309. The owner's card: an old sign-in was the last choice, so the
  // block offered a place where a press starts nothing.
  it("puts a machine that starts now before an old choice that does not", () => {
    const old = place({ id: "old", starts: "when_open" });
    const pc = place({ id: "pc", starts: "now" });
    expect(chooseStart([old, pc], "old")?.id).toBe("pc");
    // A pick on this screen always wins.
    expect(chooseStart([old, pc], "pc", "old")?.id).toBe("old");
    // With nothing that starts now, the last choice stays.
    const other = place({ id: "other", starts: "when_open" });
    expect(chooseStart([other, old], "old")?.id).toBe("old");
  });

  it("names the program to open with no sign-in date", () => {
    expect(openNameOf("Claude Code, signed in 21 Nov 2026")).toBe("Claude Code");
    expect(openNameOf("Claude Code on Ingenuity")).toBe("Claude Code on Ingenuity");
  });

  it("says what a press does when nothing starts by itself", () => {
    const old = place({ id: "old", name: "Claude Code, signed in 21 Nov 2026", starts: "when_open" });
    const pc = place({ id: "pc", name: "My PC", starts: "now" });
    const draw = (p: BlockPlace, all: BlockPlace[]) =>
      renderToStaticMarkup(createElement(StartNote, { place: p, places: all }));
    expect(draw(old, [old])).toContain("Your request waits until you open Claude Code on your computer.");
    expect(draw(old, [old])).toContain("Connect a computer");
    expect(draw(old, [old, pc])).not.toContain("Connect a computer");
    expect(draw(pc, [pc])).toBe("");
  });

  it("always says where a session runs", () => {
    const draw = (machine: string | null) => renderToStaticMarkup(createElement(WhereLine, { machine }));
    expect(draw("Ingenuity")).toContain("On Ingenuity");
    expect(draw(null)).toContain("The session did not name its computer");
  });

  it("keeps the last place for each member and project in a store", () => {
    const mem = new Map<string, string>();
    const store = { getItem: (k: string) => mem.get(k) ?? null, setItem: (k: string, v: string) => void mem.set(k, v) };
    expect(readLastPlace("Me@X.test", "p1", store)).toBeNull();
    writeLastPlace("Me@X.test", "p1", "c9", store);
    expect(readLastPlace("me@x.test", "p1", store)).toBe("c9");
    expect(readLastPlace("me@x.test", "p2", store)).toBeNull();
    expect(lastPlaceKey("A@b.c", "p")).toBe("metorite.agent-ask:a@b.c:p");
    const broken = { getItem: () => { throw new Error("blocked"); }, setItem: () => { throw new Error("blocked"); } };
    expect(readLastPlace("a@b.c", "p", broken)).toBeNull();
    expect(() => writeLastPlace("a@b.c", "p", "x", broken)).not.toThrow();
  });
});

describe("the Ask state", () => {
  const draw = (places: BlockPlace[]) =>
    renderToStaticMarkup(
      createElement(AgentAskLine, { taskId: "t1", projectId: "p1", email: "me@x.test", places, onStarted: () => undefined }),
    );

  it("draws one line, Start, the machine, its words, and no Change for one place", () => {
    const html = draw([place()]);
    expect(html).toContain("Ask an agent to do this task\u2026");
    expect(html).toContain(">Start<");
    expect(html).toContain("metorite-home");
    expect(html).toContain("Starts right away");
    expect(html).not.toContain("data-agent-change-place");
  });

  it("draws Change for two places", () => {
    expect(draw([place(), place({ id: "p2", name: "My PC" })])).toContain("data-agent-change-place");
  });

  it("says Connect a machine, with the existing link, for no place", () => {
    const html = draw([]);
    expect(html).toContain("Connect a machine");
    expect(html).toContain("/integrations?view=agents");
    expect(html).not.toContain(">Start<");
  });

  it("opens the box with the three chips", () => {
    const html = renderToStaticMarkup(
      createElement(AgentAskLine, { taskId: "t1", projectId: "p1", email: "me@x.test", places: [place()], onStarted: () => undefined, startOpen: true }),
    );
    for (const label of ["Do this task", "Plan it first", "Review it"]) expect(html).toContain(label);
    expect(html).toContain("Start on metorite-home");
  });
});

describe("the state of the block", () => {
  it("picks one of five", () => {
    expect(blockState(null, false)).toBe("ask");
    expect(blockState(run({ status: "created", state: "queued" }), false)).toBe("starting");
    expect(blockState(run(), false)).toBe("works");
    expect(blockState(run({ status: "awaiting", state: "awaiting" }), true)).toBe("asks");
    expect(blockState(run({ status: "completed", state: "completed" }), false)).toBe("finished");
    expect(blockState(run({ status: "failed", state: "failed" }), false)).toBe("finished");
  });

  // Mutation caught: a stopped session reads as finished.
  it("shows a finished session, a failed one, and nothing for a stopped one", () => {
    const done = run({ id: "d", status: "completed" });
    expect(blockRunOf([done], null)?.id).toBe("d");
    expect(blockRunOf([done], null, true)).toBeNull();
    expect(blockRunOf([run({ id: "f", status: "failed" })], null)?.id).toBe("f");
    expect(blockRunOf([run({ status: "stopped" })], null)).toBeNull();
    expect(blockRunOf([], null)).toBeNull();
    const open = run({ id: "o" });
    expect(blockRunOf([open, done], open)?.id).toBe("o");
  });
});

describe("the Starting state", () => {
  const made = "2026-12-10T10:00:00Z";
  const at = (s: number) => Date.parse(made) + s * 1000;

  // Mutation caught: the limit is not 90 seconds.
  it("says Starting for 90 seconds, then that the machine did not start it", () => {
    expect(STARTING_LIMIT_MS).toBe(90_000);
    expect(startingView({ created_at: made }, place(), "x", at(89), "p1").kind).toBe("starting");
    expect(startingView({ created_at: made }, place(), "x", at(90), "p1")).toEqual({ kind: "stalled", name: "metorite-home" });
  });

  // Mutation caught: a place that starts when opened gets a clock.
  it("gives a place that starts when opened no clock", () => {
    const editor = place({ name: "VS Code on Ingenuity", starts: "when_open" });
    expect(startingView({ created_at: made }, editor, "x", at(9999), "p1").kind).toBe("waits");
    // An agent took it (task 7383): no person and no clock is left to wait for.
    expect(startingView({ created_at: made, agent_has_it: true }, editor, "x", at(9999), "p1").kind).toBe("taken");
    expect(startingView({ created_at: made, agent_has_it: true }, place(), "x", at(9999), "p1").kind).toBe("taken");
  });

  // Mutation caught: the wait has another length than the one of the server, or no end.
  it("gives a machine that is off 24 hours to come back", () => {
    const off = place({ starts: "offline" });
    expect(OFFLINE_LIMIT_MS).toBe(24 * 3_600_000);
    expect(startingView({ created_at: made }, off, "x", at(24 * 3600 - 1), "p1")).toEqual({ kind: "offline", name: "metorite-home" });
    expect(startingView({ created_at: made }, off, "x", at(24 * 3600), "p1").kind).toBe("stalled");
  });

  // Mutations caught: 90 seconds for a machine whose order waits 24 hours, or the same wait for a refused one.
  it("names the step of the CLI on a machine that starts now, for 24 hours", () => {
    const left = (over: object) => ({ ...place(), projects: ["p1"], ...over });
    const view = (over: object, s: number) => startingView({ created_at: made }, left(over), "x", at(s), "p1");
    const out = { agent_left: "signed_out" as const };
    expect(view(out, 9)).toEqual({ kind: "step", name: "metorite-home", step: "sign in to Claude Code on it", late: false });
    // Try again shows after 90 seconds: the card does not know if the start still waits.
    expect(view(out, 90)).toMatchObject({ kind: "step", late: true });
    expect(view(out, 24 * 3600 - 1).kind).toBe("step");
    expect(view(out, 24 * 3600).kind).toBe("stalled");
    expect(view({ agent_left: "agent_missing" }, 91)).toMatchObject({ step: "install Claude Code on it and sign in" });
    expect(view({ projects: [], ...out }, 91).kind).toBe("stalled");
    expect(view({}, 91).kind).toBe("stalled");
  });

  // Mutation caught: a restart of a restart loses the words of the person.
  it("reads back over two sessions of the server to the words of the person", async () => {
    const act = (seq: number, content: object, over: object = {}) => ({ id: `x${seq}`, seq, type: "prompt", content, ...over }) as AgentActivity;
    const from = (id: string) => [act(1, { body: `${HANDOFF_MARKER} ${id}`, system: true })];
    const old: Record<string, AgentActivity[]> = {
      b: from("a"),
      a: [act(1, { body: "Fix it" }), act(2, { body: "How?" }, { type: "elicitation" }), act(3, { body: "Fast" }, { in_reply_to: "x2" })],
    };
    const read = async (id: string) => old[id];
    expect(await wordsToSend(from("b"), read)).toBe("My answer: Fast\nQuestion: How?\n\nFix it");
    expect(await wordsToSend([act(1, { body: "Work on this task" })], read)).toBe("");
    expect(await wordsToSend([act(1, { body: " Do it " })], read)).toBe("Do it");
    // At the cap, the question and the instruction lose their end, and the answer stays whole.
    const long = (question: string, answer: string) =>
      wordsToSend([act(1, { body: "Do it" }), act(2, { body: question }, { type: "elicitation" }), act(3, { body: answer }, { in_reply_to: "x2" })], read);
    const cut = await long("q".repeat(MAX_INSTRUCTION), "Fast");
    expect(cut).toHaveLength(MAX_INSTRUCTION);
    expect(cut).toMatch(/^My answer: Fast\nQuestion: q+$/);
    expect(await long("How?", "a".repeat(MAX_INSTRUCTION))).toBe("a".repeat(MAX_INSTRUCTION));
    // The fixed text of Resume is no words of the person (READY-4).
    expect(await wordsToSend([act(1, { body: "Resume this work", resume: true })], read)).toBe("");
    expect(await wordsToSend([act(1, { body: "Resume this work", resume: true }), act(2, { body: "Do it" })], read)).toBe("Do it");
    // A server prompt that names no session gives no words at all.
    expect(await wordsToSend([act(1, { body: "Go on", system: true })], read)).toBe("");
    expect(await wordsToSend([act(1, { body: HANDOFF_MARKER })], read)).toBe("");
  });

  it("draws each of the five views", () => {
    const draw = (kind: "starting" | "waits" | "offline" | "stalled" | "step", canEnd = true, late = false) =>
      renderToStaticMarkup(
        createElement(AgentStarting, { view: { kind, name: "metorite-home", step: "sign in to Claude Code on it", late }, busy: false, canEnd, canChange: true, onCancel: () => undefined, onTryAgain: () => undefined, onChange: () => undefined }),
      );
    expect(draw("starting")).toContain("Starting on metorite-home");
    expect(draw("starting")).toContain("Cancel");
    const stalled = draw("stalled");
    expect(stalled).toContain("metorite-home did not start it");
    expect(stalled).toContain("Try again");
    expect(stalled).toContain("Change");
    expect(draw("waits")).toContain("Not started yet. Open metorite-home to start it.");
    expect(draw("offline")).toContain("The agent starts when metorite-home comes back.");
    expect(draw("offline")).toContain("Change");
    expect(draw("offline")).toContain("Cancel");
    const step = draw("step");
    expect(step).toContain("metorite-home is not ready. One step is left: sign in to Claude Code on it. The agent can start after that step, for 24 hours at most.");
    expect(step).not.toContain("Try again");
    expect(draw("step", true, true)).toContain("Try again");
    expect(draw("step", true, true).match(/>Cancel</g)).toHaveLength(1);
    expect(draw("step", false, true)).not.toContain("<button");
    expect(step).toContain("Change");
    expect(step).toContain("Cancel");
    expect(step).not.toContain("animate-spin");
    // Mutation caught: a person who may not end the run gets a button that the server refuses.
    for (const kind of ["starting", "waits", "offline", "stalled", "step"] as const) {
      expect(draw(kind, false)).not.toContain("<button");
    }
  });

  it("names the machine of a session", () => {
    const p = [place({ id: "c9", name: "My PC" })];
    expect(machineNameOf({ connection_id: "c9" }, p)).toBe("My PC");
    expect(machineNameOf({ agent_host: "box-2" }, p)).toBe("box-2");
    expect(machineNameOf({}, p)).toBeNull();
  });

  it("each start surface says when a press starts nothing (task 7309)", () => {
    expect(waitsForMember(place({ starts: "when_open" }))).toBe(true);
    expect(waitsForMember(place({ starts: "now" }))).toBe(false);
    expect(waitsForMember(place({ starts: "offline" }))).toBe(false);
    expect(waitsForMember(null)).toBe(false);
    // Only the picked sign-in can take the request, so the words may not promise any computer.
    expect(BLOCK_COPY.waitsHow("Claude Code")).toContain("Another sign-in cannot take this request.");
  });

  it("a sign-in of a program is no machine (task 7309)", () => {
    // Without the rule the card read "On Claude Code", and hid the reported computer.
    const p = [place({ id: "old", name: "Claude Code", starts: "when_open" })];
    expect(machineNameOf({ connection_id: "old", agent_host: "Office PC" }, p)).toBe("Office PC");
    expect(machineNameOf({ connection_id: "old" }, p)).toBeNull();
  });

  // FORGE-8d-1. A claim moves the run to the agent token, and the server hides that row.
  it("names the machine of a run on its hidden agent token, with one hop", () => {
    const at = (id: string, name: string, offer: boolean, same_as?: string): AgentConnection => ({
      ...row({ id }),
      place: { name, detail: null, starts: "now", starts_text: "", offer, order: 0, ...(same_as ? { same_as } : {}) },
    });
    const rows = [
      at("seat", "My PC", true),
      at("agent", "old name", false, "seat"),
      at("far", "far", false, "agent"),
      at("lost", "lost", false, "gone"),
    ];
    const state = placesState({ connections: rows }, false, () => undefined);
    // Mutation: read the alias from the offered rows only, or send `places` with no `withAliases`.
    expect(machineNameOf({ connection_id: "agent" }, state.places)).toBe("My PC");
    expect(machineNameOf({ connection_id: "seat" }, state.places)).toBe("My PC");
    // Mutation: follow the chain. A second hop, and a row that is not there, fall back as before.
    expect(machineNameOf({ connection_id: "far", agent_host: "box-2" }, state.places)).toBe("box-2");
    expect(machineNameOf({ connection_id: "lost" }, state.places)).toBeNull();
    // The picker is as before: one row, and no new key.
    expect(state.picker).toEqual(placesOf(rows));
    expect(state.picker?.map((p) => Object.keys(p))).toEqual(placesOf([rows[0]]).map((p) => Object.keys(p)));
    expect(state.places?.map((p) => p.id)).toEqual(["seat"]);
  });
});

describe("the results", () => {
  // Mutation caught: a state word is dropped or reworded.
  it("says the state of a pull request in words", () => {
    expect(prStateWords("open", "passing")).toBe("Open, tests passed");
    expect(prStateWords("open", "failing")).toBe("Tests failed");
    expect(prStateWords("open", "pending")).toBe("Open, tests running");
    expect(prStateWords("open", "none")).toBe("Open");
    expect(prStateWords("draft", "passing")).toBe("Draft, tests passed");
    expect(prStateWords("merged", "passing")).toBe("Merged");
    expect(prStateWords("closed", null)).toBe("Closed");
    expect(prStateWords(null, null)).toBeNull();
  });

  it("makes one tile for each file and link, pull requests first", () => {
    const tiles = resultTiles({ files: [file()], links: [link({ id: "x", kind: "url", ref: "https://a.test/x", url: "https://a.test/x", title: null, state: null, checks_state: null, number: null, repo: null }), link()] });
    expect(tiles.map((t) => t.type)).toEqual(["pull_request", "link", "file"]);
    expect(tiles[0]).toMatchObject({ title: "Demo form in our colours", meta: "Pull request 4310", note: "Open, tests passed", tone: "success" });
    expect(tiles[2]).toMatchObject({ title: "Form demo.pptx", meta: "Slides", note: "1.2 MB" });
    expect(resultTiles(null)).toEqual([]);
    expect(resultTiles({ files: [], links: [] })).toEqual([]);
  });

  it("takes the colour of statusAccent for each state", () => {
    const tone = (state: string, checks: string | null) => resultTiles({ files: [], links: [link({ state, checks_state: checks })] })[0].tone;
    expect(tone("merged", "passing")).toBe("success");
    expect(tone("open", "failing")).toBe("danger");
    expect(tone("open", "pending")).toBe("warning");
    expect(tone("closed", null)).toBe("muted");
  });

  it("draws the tiles, with the words of the drawing", () => {
    const html = renderToStaticMarkup(
      createElement(AgentResultTiles, { tiles: resultTiles({ files: [file()], links: [link()] }) }),
    );
    expect(html).toContain("Demo form in our colours");
    expect(html).toContain("Pull request 4310");
    expect(html).toContain("Open, tests passed");
    expect(html).toContain("Form demo.pptx");
    expect(html).toContain("https://github.com/acme/widgets/pull/4310");
  });

  it("gives a file a look by its name", () => {
    expect(fileLook({ name: "a.pdf", mime: "application/pdf" }).word).toBe("PDF");
    expect(fileLook({ name: "a.xlsx", mime: "" }).word).toBe("Spreadsheet");
    expect(fileLook({ name: "a.png", mime: "image/png" }).word).toBe("Image");
    expect(fileLook({ name: "a.bin", mime: "" }).word).toBe("File");
  });

  it("opens a deck, a sheet and a Word file in the app viewer", () => {
    expect(appViewerKind("Form demo.pptx", "")).toBe("deck");
    expect(appViewerKind("sales.xlsx", "")).toBe("sheet");
    expect(appViewerKind("brief.docx", "")).toBe("docx");
    expect(appViewerKind("shot.png", "image/png")).toBeNull();
    expect(appViewerKind("guide.pdf", "application/pdf")).toBeNull();
  });
});

describe("the Finished state", () => {
  const draw = (over: Partial<Parameters<typeof AgentFinished>[0]> = {}) =>
    renderToStaticMarkup(
      createElement(AgentFinished, {
        who: "Claude Code",
        failed: false,
        when: "14:32, took 18 min",
        summary: "The demo form works.",
        tiles: resultTiles({ files: [file()], links: [link()] }),
        earlier: 2,
        busy: false,
        onCloseTask: () => undefined,
        onSendChange: async () => true,
        onAskAgain: () => undefined,
        details: null,
        error: null,
        ...over,
      }),
    );

  it("shows the summary, the tiles, the two buttons and one line for earlier sessions", () => {
    const html = draw();
    expect(html).toContain("Claude Code finished");
    expect(html).toContain("14:32, took 18 min");
    expect(html).toContain("The demo form works.");
    expect(html).toContain("Pull request 4310");
    expect(html).toContain("Looks good, close the task");
    expect(html).toContain("Ask for a change");
    expect(html).toContain("2 earlier sessions");
  });

  it("offers no close button when the task has no done status", () => {
    expect(draw({ onCloseTask: null })).not.toContain("Looks good, close the task");
  });

  it("says so when the agent gave no summary", () => {
    expect(draw({ summary: null })).toContain("The agent gave no summary.");
  });

  it("offers Ask again after an error", () => {
    const html = draw({ failed: true });
    expect(html).toContain("stopped with an error");
    expect(html).toContain("Ask again");
    expect(html).not.toContain("Looks good, close the task");
  });

  it("reads the newest response as the summary, and the time as words", () => {
    const acts = [
      { type: "response", content: { body: "first" } },
      { type: "thought", content: { body: "t" } },
      { type: "response", content: { body: " second " } },
    ];
    expect(summaryOf(acts)).toBe("second");
    expect(summaryOf([])).toBeNull();
    expect(tookText("2026-12-10T10:00:00Z", "2026-12-10T10:18:00Z")).toBe("18 min");
    expect(tookText("2026-12-10T10:00:00Z", "2026-12-10T10:00:20Z")).toBe("under a minute");
    expect(tookText("2026-12-10T10:00:00Z", "2026-12-10T12:05:00Z")).toBe("2 h 5 min");
    expect(tookText(null, null)).toBeNull();
  });
});

describe("the wiring", () => {
  // Mutation caught: the old dialog comes back into the card.
  it("draws the block, and the dialog stays out of the panel", () => {
    const panel = source("components", "AgentRunPanel.tsx");
    expect(panel).toContain("<AgentAskLine");
    expect(panel).toContain("<AgentStarting");
    expect(panel).toContain("<AgentFinished");
    expect(panel).toContain("<AgentBlockDetails");
    expect(panel).not.toContain("<AskAgentDialog");
    // The question stays the ONE answer component.
    expect(panel).toContain("<AgentQuestionCard");
  });

  // Mutation caught: a feature of the old panel is lost.
  it("keeps release, strand, verify line, handoff note, limit chip, withdraw and archive", () => {
    const panel = source("components", "AgentRunPanel.tsx");
    for (const needle of [
      "data-agent-release",
      "data-agent-stranded",
      "data-agent-verified-by",
      "{noteCard}",
      "<PausedLimitChip",
      "data-agent-withdraw",
      "sendDecision",
      "archiveApprovalPayload",
      "<SteerNotReadLine",
      "agentRunsApi.replaceAnswer",
    ]) {
      expect(panel, needle).toContain(needle);
    }
  });

  it("keeps the menu and bulk bar dialog, and moves Wait on someone to the Add row", () => {
    expect(source("components", "AskAgentDialog.tsx")).toContain("MAX_BULK_ASK");
    const body = source("components", "TaskBody.tsx");
    expect(body).toContain("BLOCK_COPY.waitOnSomeone");
    expect(body).toContain("onAskReady={setOpenWait}");
    const panel = source("components", "DecisionPanel.tsx");
    expect(panel).toContain("canAsk && !asking && !onAskReady");
    expect(panel).toContain("if (bare) return null;");
  });

  it("reserves the space of the Ask state until the first read answers", () => {
    expect(source("components", "AgentRunPanel.tsx")).toContain("data-ask-agent-placeholder");
  });

  it("the file viewer takes a task file to the app viewer", () => {
    expect(source("components", "AttachmentViewer.tsx")).toContain("ArtifactViewerModal");
  });
});

describe("the plain question (Asks state)", () => {
  const q = {
    header: "Question",
    question: "Which colour goes on the Send button?",
    options: [
      { label: "Blue, as in the logo", recommended: true },
      { label: "Green" },
    ],
  };
  const draw = (over: Record<string, unknown> = {}) =>
    renderToStaticMarkup(createElement(ElicitationCard, { questions: [q], onSubmit: () => undefined, plain: true, ...over }));

  // Mutation caught: the plain card keeps its own box or its title.
  it("draws the question and its answers with no box, no title and no Submit", () => {
    const html = draw();
    expect(html).toContain("data-elicitation-plain");
    expect(html).toContain("Which colour goes on the Send button?");
    expect(html).toContain("Blue, as in the logo");
    expect(html).not.toContain("data-elicitation-card=\"open\" class");
    expect(html).not.toContain(">Question<");
    expect(html).not.toContain(">Submit<");
    expect(html).toContain("Or type your answer");
  });

  it("keeps the old look for every other user of the card", () => {
    const html = renderToStaticMarkup(createElement(ElicitationCard, { questions: [q], onSubmit: () => undefined }));
    expect(html).not.toContain("data-elicitation-plain");
    expect(html).toContain(">Submit<");
  });

  it("keeps Submit for a many-choice question", () => {
    expect(draw({ questions: [{ ...q, multiSelect: true, allowFreeformInput: false }] })).toContain(">Submit<");
  });

  it("the panel asks for the plain card, the plan waits in Details, the archive card keeps Submit", () => {
    const panel = source("components", "AgentRunPanel.tsx");
    expect(panel).toMatch(/plain\s+canAnswer/);
    expect(panel).toContain("{asking ? <AgentRunPlan plan={live.plan} /> : null}");
    const card = source("components", "AgentQuestionCard.tsx");
    expect(card).toContain("plain={plain}");
    expect(card.match(/plain=\{plain\}/g)).toHaveLength(1);
  });
});

describe("the key of a start (D4)", () => {
  let n = 0;
  const make = () => `k${++n}`;

  // Mutation caught: a retry after a timeout gets a new key.
  it("keeps the key for the same words on the same machine, and changes it for anything else", () => {
    const a = startKey(null, "p1", "Make the form", make);
    expect(startKey(a, "p1", "Make the form", make).key).toBe(a.key);
    expect(startKey(a, "p1", "Make the form better", make).key).not.toBe(a.key);
    expect(startKey(a, "p2", "Make the form", make).key).not.toBe(a.key);
  });

  it("the ask line drops its key after a success and keeps it after a failure", () => {
    const src = source("components", "AgentAskLine.tsx");
    expect(src).toMatch(/attempt\.current = startKey\(attempt\.current, place\.id, body, newIdempotencyKey\)/);
    expect(src).toMatch(/askLineBody\(place\.id, body, attempt\.current\.key\)[\s\S]{0,80}attempt\.current = null;/);
  });
});

describe("the open states keep the rare parts", () => {
  it("draws the strand outside the fold, and the fold in Starting", () => {
    const panel = source("components", "AgentRunPanel.tsx");
    expect(panel).toContain("strand={strandNode}");
    expect(panel).toContain("details={details}");
    expect(panel.match(/\{strandNode\}/g)).toHaveLength(2);
    expect(source("components", "AgentStarting.tsx")).toContain("{details}");
  });

  // D6: at 390 px only the icon shows, so the label must be on the control.
  it("labels the icon-only Stop for a screen reader", () => {
    expect(source("components", "AgentRunPanel.tsx")).toMatch(/aria-label="Stop agent"\s+title="Stop agent"\s+data-agent-stop/);
  });
});

describe("the Ask line starts a NEW run (FORGE-9d, task 6133)", () => {
  it("sends new_run: true with the connection, the words and the key", () => {
    expect(askLineBody("conn-1", "Fix the date", "key-1")).toEqual({
      connection_id: "conn-1",
      body: "Fix the date",
      idempotency_key: "key-1",
      new_run: true,
    });
  });

  it("also asks for a new run when no words are written", () => {
    expect(askLineBody("conn-1", instructionOf(""), "key-2").new_run).toBe(true);
  });

  it("is the only body the line sends to the start route", () => {
    const line = source("components/AgentAskLine.tsx");
    expect(line).toContain("agentRunsApi.start(taskId, askLineBody(place.id, body, attempt.current.key))");
    expect(line).not.toMatch(/agentRunsApi\.start\(taskId,\s*\{/);
  });

  it("shows the sentence of the 409 and keeps the question open", () => {
    const sentence = "You have an open run on this task. Answer its question there.";
    expect(startFailure(409, sentence)).toBe(sentence);
    // The failure path sets an error and calls no `onStarted`.
    const line = source("components/AgentAskLine.tsx");
    const catchBlock = line.slice(line.indexOf("} catch (err)"), line.indexOf("} finally"));
    expect(catchBlock).toContain("setError(startFailure(");
    expect(catchBlock).not.toContain("onStarted");
  });

  it("is the same line after a run ended, so Ask for a change still starts", () => {
    const panel = source("components/AgentRunPanel.tsx");
    expect(panel).toContain("<AgentAskLine");
    expect(panel).toContain("startOpen");
  });
});

describe("placeGroups (CLD-1)", () => {
  const place = (id: string, group?: string) => ({
    id,
    name: id,
    detail: null,
    starts: "now" as const,
    startsText: "",
    order: 0,
    group,
  });

  it("gives one section with no heading when the server sends no group", () => {
    const got = placeGroups([place("a"), place("b")]);
    expect(got.map((s) => [s.group, s.places.map((p) => p.id)])).toEqual([[null, ["a", "b"]]]);
  });

  it("orders the groups and keeps the server order inside each", () => {
    const got = placeGroups([place("c", "cloud"), place("m", "machines"), place("x", "computers"), place("y", "computers")]);
    expect(got.map((s) => [s.group, s.places.map((p) => p.id)])).toEqual([
      ["computers", ["x", "y"]],
      ["machines", ["m"]],
      ["cloud", ["c"]],
    ]);
  });

  it("leaves out an empty group and reads an unknown one as a computer", () => {
    const got = placeGroups([place("m", "machines"), place("n", "moon")]);
    expect(got.map((s) => [s.group, s.places.map((p) => p.id)])).toEqual([
      ["computers", ["n"]],
      ["machines", ["m"]],
    ]);
  });
});

