/**
 * CO-19a: move a typed message to a new chat (`chat_organization.md` §7.4).
 *
 * Each case names the mutation that turns it red (R7):
 * - Enter, Shift+Enter or Ctrl+Enter moves -> the key cases go red.
 * - the menu entry shows after a write, a card or an unknown tool -> the rule
 *   E cases go red.
 * - the move takes the files of a sent message -> the words case goes red.
 * - the undo names an org or a member -> the body case goes red.
 */
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it, vi } from "vitest";

import { enterSends } from "./chatSteer";
import {
  MOVE_COPY,
  MOVE_LABEL,
  MOVE_VIA,
  dropFrom,
  isMoveVia,
  moveCopy,
  moveKey,
  moveOffered,
  moveWords,
  requestSupersede,
} from "./chatMove";
import { uploadNote } from "./chatUpload";

const key = (k: Partial<{ key: string; shiftKey: boolean; ctrlKey: boolean; metaKey: boolean; altKey: boolean; isComposing: boolean }>) =>
  ({ key: "Enter", ...k });

describe("the shortcut", () => {
  it("moves on Ctrl+Shift+Enter and on Cmd+Shift+Enter", () => {
    expect(moveKey(key({ shiftKey: true, ctrlKey: true }))).toBe(true);
    expect(moveKey(key({ shiftKey: true, metaKey: true }))).toBe(true);
  });

  it("never moves on Enter, Shift+Enter, Ctrl+Enter or Cmd+Enter", () => {
    expect(moveKey(key({}))).toBe(false);
    expect(moveKey(key({ shiftKey: true }))).toBe(false);
    expect(moveKey(key({ ctrlKey: true }))).toBe(false);
    expect(moveKey(key({ metaKey: true }))).toBe(false);
  });

  it("never moves on Alt, on another key, or at the end of an IME composition", () => {
    expect(moveKey(key({ shiftKey: true, ctrlKey: true, altKey: true }))).toBe(false);
    expect(moveKey(key({ key: "a", shiftKey: true, ctrlKey: true }))).toBe(false);
    expect(moveKey(key({ shiftKey: true, ctrlKey: true, isComposing: true }))).toBe(false);
  });

  it("is never a plain send: plain Enter sends and does not move", () => {
    const plain = key({});
    expect(enterSends(plain, false)).toBe(true);
    expect(moveKey(plain)).toBe(false);
  });

  it("is checked before the send in the composer, and only with the move prop", () => {
    const chat = readFileSync(new URL("../components/AgentChat.tsx", import.meta.url), "utf-8");
    const down = chat.slice(chat.indexOf("const handleKeyDown"), chat.indexOf("/** Send an MCQ choice"));
    const move = down.indexOf("onMoveToNewChat && moveKey(");
    const send = down.indexOf("if (enterSends(");
    expect(move).toBeGreaterThan(0);
    expect(send).toBeGreaterThan(move);
  });
});

describe("the via code (CO-19b)", () => {
  it("is one of three codes, and nothing else passes", () => {
    expect([...MOVE_VIA]).toEqual(["key", "menu", "offer"]);
    for (const v of MOVE_VIA) expect(isMoveVia(v)).toBe(true);
    for (const v of ["", "KEY", "enter", "typed words", 1, null, undefined, ["key"]]) {
      expect(isMoveVia(v)).toBe(false);
    }
  });

  it("each path of the chat names its own code, and only a tap on the line sends `offer`", () => {
    const chat = readFileSync(new URL("../components/AgentChat.tsx", import.meta.url), "utf-8");
    const down = chat.slice(chat.indexOf("const handleKeyDown"), chat.indexOf("/** Send an MCQ choice"));
    expect(down).toContain('void handleMove("key")');
    // Enter never moves: the key handler never calls the offer path.
    expect(down).not.toContain('"offer"');
    expect(chat).toContain('via: "menu"');
    const line = chat.slice(chat.indexOf("{moveOfferShown && ("), chat.indexOf("{/* The message box (owner"));
    expect(line).toContain('onClick={() => { void handleMove("offer"); }}');
    expect(chat.match(/handleMove\("offer"\)/g)).toHaveLength(1);
  });

  it("the BFF route passes only a code of the list to the gateway", () => {
    const route = readFileSync(
      path.join(process.cwd(), "src/app/api/chat/sessions/[sessionId]/continue/route.ts"), "utf-8",
    );
    expect(route).toContain("isMoveVia(body.via)");
    // The route never passes the browser's body on as it came.
    expect(route).not.toContain("JSON.stringify(body)");
  });
});

describe("rule E: the menu entry", () => {
  const me = { id: "u1", role: "user" };
  const read = { id: "a1", role: "assistant", toolEvents: [{ name: "task_detail" }] };
  const base = { messageId: "u1", newestId: "u1", runActive: false };

  it("shows on the newest message when the reply made no write", () => {
    expect(moveOffered({ ...base, messages: [me, { id: "a1", role: "assistant" }] })).toBe(true);
    expect(moveOffered({ ...base, messages: [me, read] })).toBe(true);
  });

  it("hides on an older message, on another person's message, and while a reply runs", () => {
    expect(moveOffered({ ...base, newestId: "u2", messages: [me, read] })).toBe(false);
    expect(moveOffered({ ...base, newestId: null, messages: [me, read] })).toBe(false);
    expect(moveOffered({ ...base, runActive: true, messages: [me, read] })).toBe(false);
    expect(moveOffered({ ...base, messages: [me, { ...read, streaming: true }] })).toBe(false);
  });

  it("hides while the message has no reply, because a run may still work", () => {
    expect(moveOffered({ ...base, messages: [me] })).toBe(false);
  });

  it("hides after a write tool, an unknown tool, a card, or an artifact", () => {
    const after = (m: object) => moveOffered({ ...base, messages: [me, { id: "a1", role: "assistant", ...m }] });
    expect(after({ toolEvents: [{ name: "create_task" }] })).toBe(false);
    expect(after({ toolEvents: [{ name: "send_email" }] })).toBe(false);
    expect(after({ toolEvents: [{ name: "write_artifact" }] })).toBe(false);
    expect(after({ toolEvents: [{ name: "a_tool_nobody_knows" }] })).toBe(false);
    expect(after({ customEvents: [{ name: "confirmation_requested" }] })).toBe(false);
    expect(after({ customEvents: [{ name: "frontend_tool" }] })).toBe(false);
    expect(after({ customEvents: [{ name: "artifact_saved" }] })).toBe(false);
  });
});

describe("what travels", () => {
  it("moves the words of a sent message, and offers no move for a message with files", () => {
    const sent = `Plan the launch\n\n${uploadNote([{ name: "a.pdf", path: "uploads/a.pdf" }])}`;
    expect(moveWords(sent)).toBe("");
    expect(moveWords("  just words  ")).toBe("just words");
  });

  it("drops the turn and every reply after it from the screen", () => {
    const msgs = [{ id: "u0" }, { id: "a0" }, { id: "u1" }, { id: "a1" }];
    expect([...dropFrom(msgs, "u1")]).toEqual(["u1", "a1"]);
    expect(dropFrom(msgs, "gone").size).toBe(0);
  });

  it("has short plain copy", () => {
    expect(MOVE_LABEL).toBe("Move to a new chat");
    expect(moveCopy(404)).toBe(MOVE_COPY.closed);
    expect(moveCopy(503)).toBe(MOVE_COPY.retry);
    for (const line of Object.values(MOVE_COPY)) {
      expect(line.split(/\s+/).length).toBeLessThanOrEqual(20);
    }
  });
});

describe("the undo before a move", () => {
  it("names the message only, through the one supersede route", async () => {
    const f = vi.fn(async () => new Response(JSON.stringify({ ok: true }), { status: 200 }));
    const got = await requestSupersede("s 1", "m-1", f as unknown as typeof fetch);
    expect(got).toEqual({ ok: true });
    const [url, init] = f.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("/api/chat/sessions/s%201/supersede");
    expect(init.method).toBe("POST");
    expect(JSON.parse(String(init.body))).toEqual({ superseded_id: "m-1" });
  });

  it("reads a refusal and a network fault as not removed", async () => {
    const no = vi.fn(async () => new Response("{}", { status: 409 }));
    expect(await requestSupersede("s", "m", no as unknown as typeof fetch)).toEqual({ ok: false, status: 409 });
    const down = vi.fn(async () => { throw new Error("offline"); });
    expect(await requestSupersede("s", "m", down as unknown as typeof fetch)).toEqual({ ok: false, status: 503 });
  });
});

describe("an ask after a moved message", () => {
  // A moved message counts from 1e9, and an ask of the store counts from 1. A
  // "seq <= last" guard dropped each later ask in the new chat with no word
  // (review of PR 4362). The guard is a set of the seqs that went out.
  it("is not dropped by its lower seq", () => {
    const src = readFileSync(path.join(process.cwd(), "src/components/AgentChat.tsx"), "utf-8");
    expect(src).toContain("if (autoSentRef.current.has(autoSend.seq)) return;");
    expect(src).not.toMatch(/autoSend\.seq\s*<=/);
  });
});
