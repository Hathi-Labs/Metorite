/** WS-60 AM-10 item 8: the words of the delete dialog of a chat. */
import { afterEach, describe, expect, it, vi } from "vitest";

import { chatFileCount, confirmDeleteChat, deleteWords } from "./chatDelete";

const AS_BEFORE = 'Delete "Plan" and its files? This cannot be undone.';
const answer = (status: number, body: unknown) =>
  vi.fn(async (url: string) => {
    void url;
    return new Response(JSON.stringify(body), { status });
  });

afterEach(() => vi.unstubAllGlobals());

describe("deleteWords", () => {
  // Mutation: say "stay in Files" for null, and a purge promises what it breaks.
  it("asks as before when the registry is off", () => {
    expect(deleteWords(null, AS_BEFORE)).toBe(AS_BEFORE);
  });
  it("says how many files stay", () => {
    expect(deleteWords(3, AS_BEFORE)).toBe("Delete this chat? Its 3 files stay in Files.");
    expect(deleteWords(1, AS_BEFORE)).toBe("Delete this chat? Its 1 file stays in Files.");
    expect(deleteWords(200, AS_BEFORE)).toBe("Delete this chat? Its 200+ files stay in Files.");
  });
  it("gives no number for a chat that the registry knows no file of", () => {
    expect(deleteWords(0, AS_BEFORE)).toBe("Delete this chat? Its files stay in Files.");
  });
});

describe("chatFileCount", () => {
  it("counts the rows of this chat alone", async () => {
    const fetched = answer(200, { rows: [{}, {}, {}], limit: 200, offset: 0 });
    vi.stubGlobal("fetch", fetched);
    expect(await chatFileCount("a b")).toBe(3);
    expect(fetched.mock.calls[0][0]).toBe("/api/artifacts?session_id=a%20b&limit=200");
  });
  it("gives null for a registry that is off, an outage and an odd answer", async () => {
    for (const [status, body] of [[404, {}], [503, {}], [403, {}], [200, { rows: 3 }], [200, []]] as const) {
      vi.stubGlobal("fetch", answer(status, body));
      expect(await chatFileCount("c1"), `${status}`).toBeNull();
    }
    vi.stubGlobal("fetch", vi.fn(async () => { throw new Error("offline"); }));
    expect(await chatFileCount("c1")).toBeNull();
  });
});

describe("confirmDeleteChat", () => {
  it("asks with the true words, and answers with the member's choice", async () => {
    const confirm = vi.fn((words: string) => words.includes("2 files stay"));
    vi.stubGlobal("window", { confirm });
    vi.stubGlobal("fetch", answer(200, { rows: [{}, {}] }));
    expect(await confirmDeleteChat("c1", AS_BEFORE)).toBe(true);
    vi.stubGlobal("fetch", answer(404, {}));
    expect(await confirmDeleteChat("c1", AS_BEFORE)).toBe(false);
    expect(confirm.mock.calls[1][0]).toBe(AS_BEFORE);
  });
});
