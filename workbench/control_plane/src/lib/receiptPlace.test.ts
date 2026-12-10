import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import { genUiFlow } from "@/lib/chatPlacement";
import { collapsedReceipts, confirmationReducer, EMPTY_CONFIRMATIONS, receiptText } from "@/lib/confirmationQueue";
import { receiptHome, recordCutoff, textCount, textSegments, turnRecords } from "@/lib/receiptPlace";

// Task 5553 (owner, 2026-12-07): receipts and a notice collected under the
// finished answer.

// ASK-1b (task 5887): the answered questions and the approval lines of a turn.
describe("the first answer stands first at one place of a turn", () => {
  const q = { answeredAt: 20 };
  const early = { at: 10 };
  const late = { at: 30 };

  it("a question between two approvals splits their lines", () => {
    expect(turnRecords([{ at: 1, card: q }], [{ at: 1, line: early }, { at: 1, line: late }])).toEqual([
      { at: 1, lines: [early] }, { at: 1, card: q }, { at: 1, lines: [late] },
    ]);
  });

  it("with a time that is not known, the question stands first", () => {
    expect(turnRecords([{ at: 1, card: {} }], [{ at: 1, line: early }])).toEqual([
      { at: 1, card: {} }, { at: 1, lines: [early] },
    ]);
    expect(turnRecords([{ at: 1, card: q }], [{ at: 1, line: {} }])[0]).toEqual({ at: 1, card: q });
  });

  it("two places stay two records, and no line is lost", () => {
    expect(turnRecords([], [{ at: 2, line: late }, { at: 1, line: early }])).toEqual([
      { at: 2, lines: [late] }, { at: 1, lines: [early] },
    ]);
  });
});

describe("where a record draws among the text of a turn", () => {
  it("keeps the place where the card was answered", () => {
    expect(recordCutoff(1, 3, false)).toBe(1);
    expect(recordCutoff(0, 2, false)).toBe(0);
  });

  it("never draws after the final text of a finished turn", () => {
    expect(recordCutoff(1, 1, false)).toBe(0);
    expect(recordCutoff(5, 3, false)).toBe(2);
    expect(recordCutoff(undefined, 2, false)).toBe(1);
  });

  it("draws where it happened while the turn streams", () => {
    expect(recordCutoff(1, 1, true)).toBe(1);
    expect(recordCutoff(undefined, 2, true)).toBe(2);
    expect(recordCutoff(0, 0, false)).toBe(0);
  });

  it("does not count an empty last segment as the final text", () => {
    expect(textCount([{ text: "Done." }, { text: "" }])).toBe(1);
    expect(recordCutoff(1, textCount([{ text: "Done." }, { text: " " }]), false)).toBe(0);
  });

  it("reads a turn with text and no segment as one segment", () => {
    expect(textSegments(undefined, "done")).toEqual([{ text: "done" }]);
    expect(textSegments([], "  ")).toEqual([]);
  });

  it("puts the records between the text blocks, with the answer last", () => {
    const flow = genUiFlow([{ text: "I will build it." }, { text: "Done." }], [], [1, 1]);
    expect(flow).toEqual([
      { kind: "text", text: "I will build it." },
      { kind: "records", indexes: [0, 1] },
      { kind: "text", text: "Done." },
    ]);
  });
});

describe("the turn of a receipt line", () => {
  const messages = [
    { id: "u1", role: "user", timestamp: 1 },
    { id: "a1", role: "assistant", timestamp: 2 },
    { id: "u2", role: "user", timestamp: 10 },
    { id: "a2", role: "assistant", timestamp: 11 },
  ];

  it("is the message it was answered under", () => {
    expect(receiptHome({ afterId: "a1", at: 20 }, messages)).toBe("a1");
  });

  it("is the reply of its time when that message is gone", () => {
    expect(receiptHome({ afterId: "gone", at: 5 }, messages)).toBe("a1");
    expect(receiptHome({ afterId: "gone", at: 20 }, messages)).toBe("a2");
    expect(receiptHome({}, messages)).toBe("a2");
    expect(receiptHome({}, [])).toBeNull();
  });
});

describe("the receipt of an answered card", () => {
  it("keeps the place and the time of the answer", () => {
    const next = confirmationReducer(EMPTY_CONFIRMATIONS, {
      type: "answering", key: "r1", label: "6 parts.", intent: "approved", afterId: "a1", cutoff: 2, answeredAt: 7,
    });
    expect(next.receipts[0]).toMatchObject({ afterId: "a1", cutoff: 2, at: 7 });
  });

  it("draws two equal lines in one place as one line that says so", () => {
    const line = { label: "6 parts.", kind: "approved" as const, intent: "approved" as const };
    const out = collapsedReceipts([{ key: "r1", ...line }, { key: "r2", ...line }]);
    expect(out).toHaveLength(1);
    expect(receiptText(out[0])).toBe("Approved · 6 parts. (2 times)");
    // A line that still offers an action stays its own line.
    expect(collapsedReceipts([{ key: "r1", ...line }, { key: "r2", ...line, undo: true }])).toHaveLength(2);
  });
});

describe("the chat", () => {
  const here = fileURLToPath(new URL(".", import.meta.url));
  const chat = readFileSync(join(here, "../components/AgentChat.tsx"), "utf8");
  const bubble = readFileSync(join(here, "../components/MessageBubble.tsx"), "utf8");

  // Mutation: put the "already answered" notice back in the message list.
  it("never adds the already-answered notice to the thread", () => {
    expect(chat).not.toMatch(/id: `answered-once-/);
    expect(chat).toContain("showPassingNotice(");
  });

  // Mutation: draw a write card under the text again.
  it("draws each write card through the one record slot of the turn", () => {
    for (const name of ["EmailToolCards", "TaskToolCards", "ProjectToolCards", "ProfileToolCards"]) {
      expect(bubble.split(`<${name}`).length - 1, name).toBe(1);
      expect(bubble.indexOf(`<${name}`), name).toBeLessThan(bubble.indexOf("// ═══ Assistant message"));
    }
  });
});
