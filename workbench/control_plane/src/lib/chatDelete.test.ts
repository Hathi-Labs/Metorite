/** WS-60 AM-10 item 8: the question before a chat goes. */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { __askedForTests, answerDeleteChat, askDeleteChat, chatFiles, deleteWords } from "./chatDelete";
import { __setChatFilesStayForTests } from "./shell/shellPrefs";

const AS_BEFORE = 'Delete "Plan" and its files? This cannot be undone.';
const answer = (status: number, body: unknown) =>
  vi.fn(async (url: string) => {
    void url;
    return new Response(JSON.stringify(body), { status });
  });

beforeEach(() => __setChatFilesStayForTests(false));
afterEach(() => {
  answerDeleteChat(false);
  __setChatFilesStayForTests(false);
  vi.unstubAllGlobals();
});

describe("askDeleteChat with the registry off", () => {
  // Mutation: read the registry first, and the question waits for the server.
  it("asks at once, in the words of the place, and sends no request", () => {
    const fetched = answer(404, {});
    vi.stubGlobal("fetch", fetched);
    const yes = vi.fn();
    const confirm = vi.fn(() => false);
    vi.stubGlobal("window", { confirm });
    askDeleteChat("c1", AS_BEFORE, yes);
    expect(confirm.mock.calls).toEqual([[AS_BEFORE]]);
    expect(yes).not.toHaveBeenCalled();
    vi.stubGlobal("window", { confirm: () => true });
    askDeleteChat("c1", AS_BEFORE, yes);
    expect(yes).toHaveBeenCalledTimes(1);
    expect(fetched).not.toHaveBeenCalled();
    expect(__askedForTests()).toBeNull();
  });
});

describe("askDeleteChat with the registry on", () => {
  // Mutation: drop the guard, and a second press replaces the open question.
  it("opens one question at once, and a second press opens no other", () => {
    __setChatFilesStayForTests(true);
    const confirm = vi.fn(() => true);
    vi.stubGlobal("window", { confirm });
    const first = vi.fn();
    const second = vi.fn();
    askDeleteChat("c1", AS_BEFORE, first);
    askDeleteChat("c2", AS_BEFORE, second);
    expect(__askedForTests()?.chatId).toBe("c1");
    expect(confirm).not.toHaveBeenCalled();
    answerDeleteChat(true);
    answerDeleteChat(true);
    expect(first).toHaveBeenCalledTimes(1);
    expect(second).not.toHaveBeenCalled();
    expect(__askedForTests()).toBeNull();
  });
  it("a no deletes nothing", () => {
    __setChatFilesStayForTests(true);
    const yes = vi.fn();
    askDeleteChat("c1", AS_BEFORE, yes);
    answerDeleteChat(false);
    expect(yes).not.toHaveBeenCalled();
  });
});

describe("chatFiles", () => {
  it("counts the files that stay, and those that go, of this chat alone", async () => {
    const fetched = answer(200, { rows: [{ stays: true }, { stays: true }, { stays: false }, {}] });
    vi.stubGlobal("fetch", fetched);
    expect(await chatFiles("a b")).toEqual({ stay: 2, go: 2 });
    expect(fetched.mock.calls[0][0]).toBe("/api/artifacts?session_id=a%20b&limit=200");
  });
  it("gives null for an outage and an odd answer", async () => {
    for (const [status, body] of [[404, {}], [503, {}], [403, {}], [200, { rows: 3 }], [200, []]] as const) {
      vi.stubGlobal("fetch", answer(status, body));
      expect(await chatFiles("c1"), `${status}`).toBeNull();
    }
    vi.stubGlobal("fetch", vi.fn(async () => { throw new Error("offline"); }));
    expect(await chatFiles("c1")).toBeNull();
  });
});

describe("deleteWords", () => {
  it("says how many files stay", () => {
    expect(deleteWords({ stay: 3, go: 0 })).toBe("Its 3 files stay in Files.");
    expect(deleteWords({ stay: 1, go: 0 })).toBe("Its 1 file stays in Files.");
    expect(deleteWords({ stay: 200, go: 0 })).toBe("Its 200+ files stay in Files.");
  });
  it("gives no number with no answer of the registry", () => {
    expect(deleteWords(null)).toBe("Its files stay in Files.");
  });
  // Mutation: say that the files stay for a chat that has none.
  it("says nothing more for a chat with no file", () => {
    expect(deleteWords({ stay: 0, go: 0 })).toBe("");
  });
  // Mutation: count a file that goes as one that stays.
  it("names a loss", () => {
    expect(deleteWords({ stay: 2, go: 1 })).toBe(
      "Its 2 files stay in Files. 1 file goes, because its name is hidden or secret.");
    expect(deleteWords({ stay: 1, go: 2 })).toBe(
      "Its 1 file stays in Files. 2 files go, because their names are hidden or secret.");
    expect(deleteWords({ stay: 0, go: 1 })).toBe("1 file goes, because its name is hidden or secret.");
  });
});
