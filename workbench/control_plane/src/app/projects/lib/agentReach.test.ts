import { mergeRun, type AgentRun } from "./agentRuns";
import { canOpenSession, canSteer, sentSteer } from "./agentReach";
/**
 * FORGE-STEER (task 6527): the "Open session" values. A program typed each
 * one, so a bad link or a bad command must not show.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { OpenSessionBody } from "../components/AgentOpenSession";

import {
  CLAUDE_CODE_URL,
  attachCommand,
  newestSteer,
  openSessionUrl,
  reachOf,
  steerPayload,
} from "./agentReach";

const reach = reachOf({
  session: "0a1b2c3d",
  url: "https://claude.ai/code/session_01Abcdefgh",
  account: "v***@example.com",
  name: "6524 · Open it",
  machine: "metorite-home",
});

describe("the link", () => {
  it("takes a claude.ai session link only", () => {
    expect(openSessionUrl(reach)).toBe("https://claude.ai/code/session_01Abcdefgh");
    for (const url of ["javascript:alert(1)", "https://claude.ai.evil.test/code", "http://claude.ai/code"]) {
      expect(openSessionUrl(reachOf({ url }), url)).toBe(CLAUDE_CODE_URL);
    }
    expect(openSessionUrl(null, "https://claude.ai/code/session_01Zzzzzzzz")).toContain("session_01Z");
  });
});

describe("the terminal command", () => {
  it("names the machine only when it is one safe word", () => {
    expect(attachCommand(reach)).toBe("ssh metorite-home -t claude attach 0a1b2c3d");
    for (const machine of ["-oProxyCommand=x", "a; rm -rf ~", "a b", "$(x)", null]) {
      expect(attachCommand(reachOf({ session: "0a1b2c3d", machine }))).toBe("claude attach 0a1b2c3d");
    }
    expect(attachCommand(reachOf({ session: "x; rm" }))).toBeNull();
    expect(attachCommand(null)).toBeNull();
  });
});

describe("the popover", () => {
  const draw = (props: Parameters<typeof OpenSessionBody>[0]) =>
    renderToStaticMarkup(createElement(OpenSessionBody, props));

  it("draws the link, the account and the command", () => {
    const html = draw({ reach, onMessage: () => undefined });
    expect(html).toContain('href="https://claude.ai/code/session_01Abcdefgh"');
    expect(html).toContain("v***@example.com");
    expect(html).toContain("claude attach 0a1b2c3d");
    expect(html).toContain("Send a message");
  });

  it("with no report, draws the list link and no command", () => {
    const html = draw({ reach: null });
    expect(html).toContain(`href="${CLAUDE_CODE_URL}"`);
    expect(html).not.toContain("claude attach");
    expect(html).not.toContain("Send a message");
  });
});

describe("the message to the running agent", () => {
  it("reads the newest one and its state", () => {
    expect(newestSteer([{ id: "n1", read: true }])).toEqual({ id: "n1", read: true });
    expect(newestSteer([])).toBeNull();
    expect(newestSteer(undefined)).toBeNull();
  });

  it("sends a steer with its key", () => {
    expect(steerPayload(" go on ", "k1")).toEqual({ kind: "steer", body: "go on", idempotency_key: "k1" });
  });
});

describe("which runs take a steer and show the button", () => {
  const live = { status: "in_progress", state: "working", steers: [] };

  it("steers only a run whose session still speaks", () => {
    expect(canSteer(live)).toBe(true);
    expect(canSteer({ ...live, state: "stale" })).toBe(false);
    expect(canSteer({ ...live, stranded: { last_word_ms: 1 } })).toBe(false);
    expect(canSteer({ ...live, status: "awaiting" })).toBe(false);
    expect(canSteer({ ...live, steers: undefined })).toBe(false);
  });

  it("offers the Claude list only for Claude or a box", () => {
    expect(canOpenSession(undefined, "Claude Code")).toBe(false);
    expect(canOpenSession(null, "Claude Code")).toBe(true);
    expect(canOpenSession(null, "Box metorite-home")).toBe(true);
    expect(canOpenSession(null, "Cursor")).toBe(false);
    expect(canOpenSession({ session: "0a1b2c3d" }, "Cursor")).toBe(true);
  });

  it("drops both keys when a fresh run has none", () => {
    const held = { id: "r", reach: null, steers: [] } as unknown as AgentRun;
    const next = mergeRun(held, { id: "r" } as AgentRun);
    expect("reach" in next || "steers" in next).toBe(false);
  });
});

describe("the sent line", () => {
  const steers = [{ id: "n1", read: false }];

  it("shows with the zero count that the server always sends", () => {
    expect(sentSteer(steers, { count: 0, oldest_at: null })).toEqual({ id: "n1", read: false });
  });

  it("gives way to Steer not read", () => {
    expect(sentSteer(steers, { count: 1, oldest_at: "2026-12-23T08:00:00Z" })).toBeNull();
  });
});
