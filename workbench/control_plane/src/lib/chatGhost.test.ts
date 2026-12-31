// The gray suggestion in the chat box (task 4419).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it, vi } from "vitest";
import { requestFollowUps } from "./chatFollowUps";
import { ghostDescription, ghostKey, ghostShown, ghostSuggestion, type GhostInput } from "./chatGhost";
import { EMPTY_BOX, composerTyped, edited, filled } from "./typedMark";

const base: GhostInput = {
  scope: "s1", busy: false, starting: false, starter: undefined, answerId: "a1",
  followUps: { id: "a1", items: ["Draft the reply", "Show the deal"] },
};

describe("ghostSuggestion", () => {
  it("is the top follow-up after an answer", () => {
    expect(ghostSuggestion(base)?.text).toBe("Draft the reply");
  });

  it("is the first starter pill in an empty chat", () => {
    const g = ghostSuggestion({ ...base, starting: true, answerId: undefined, followUps: null, starter: "What can you help me with?" });
    expect(g?.text).toBe("What can you help me with?");
  });

  it("is none, so the placeholder shows, while a run or a load owns the box", () => {
    expect(ghostSuggestion({ ...base, busy: true })).toBeNull();
  });

  it("is none for a list that belongs to an older answer, or with no list", () => {
    expect(ghostSuggestion({ ...base, answerId: "a2" })).toBeNull();
    expect(ghostSuggestion({ ...base, followUps: null })).toBeNull();
    expect(ghostSuggestion({ ...base, followUps: { id: "a1", items: [] } })).toBeNull();
    expect(ghostSuggestion({ ...base, starting: true, starter: "  " })).toBeNull();
  });

  it("has a new key for a new answer and for another chat", () => {
    const next = ghostSuggestion({ ...base, answerId: "a2", followUps: { id: "a2", items: ["Draft the reply"] } });
    expect(next?.key).not.toBe(ghostSuggestion(base)?.key);
    expect(ghostSuggestion({ ...base, scope: "s2" })?.key).not.toBe(ghostSuggestion(base)?.key);
  });
});

describe("ghostShown", () => {
  const g = ghostSuggestion(base);
  it("shows only in an empty box", () => {
    expect(ghostShown(g, "", "")).toEqual(g);
    expect(ghostShown(g, "x", "")).toBeNull();
  });
  it("stays hidden for the answer that the member hid it for, and returns for the next", () => {
    expect(ghostShown(g, "", g!.key)).toBeNull();
    const next = ghostSuggestion({ ...base, answerId: "a2", followUps: { id: "a2", items: ["More"] } });
    expect(ghostShown(next, "", g!.key)).toEqual(next);
  });
});

describe("ghostKey", () => {
  it("takes Tab while the text shows", () => {
    expect(ghostKey({ key: "Tab" }, true)).toBe("accept");
  });
  it("leaves Tab alone when no text shows, so the focus moves", () => {
    expect(ghostKey({ key: "Tab" }, false)).toBeNull();
  });
  it("leaves Shift+Tab and a modified Tab alone", () => {
    expect(ghostKey({ key: "Tab", shiftKey: true }, true)).toBeNull();
    expect(ghostKey({ key: "Tab", ctrlKey: true }, true)).toBeNull();
    expect(ghostKey({ key: "Tab", altKey: true }, true)).toBeNull();
  });
  it("hides on Esc and on a typed character", () => {
    expect(ghostKey({ key: "Escape" }, true)).toBe("hide");
    expect(ghostKey({ key: "a" }, true)).toBe("hide");
    expect(ghostKey({ key: " " }, true)).toBe("hide");
  });
  it("does nothing for Enter, a modifier key, a shortcut or a composing key", () => {
    expect(ghostKey({ key: "Enter" }, true)).toBeNull();
    expect(ghostKey({ key: "Shift" }, true)).toBeNull();
    expect(ghostKey({ key: "c", metaKey: true }, true)).toBeNull();
    expect(ghostKey({ key: "a", isComposing: true }, true)).toBeNull();
  });
});

describe("the words for a screen reader", () => {
  it("names the suggestion and the key", () => {
    expect(ghostDescription("Draft the reply")).toBe("Suggestion: Draft the reply. Press Tab to use it.");
  });
});

describe("the typed mark of an accepted suggestion", () => {
  it("is filled, so the send carries no typed mark, and an edit keeps that", () => {
    const accepted = filled(EMPTY_BOX, false);
    expect(composerTyped(accepted)).toBe(false);
    expect(composerTyped(edited(accepted, "Draft the reply now"))).toBe(false);
    expect(composerTyped(edited(accepted, ""))).toBe(true);
  });
});

describe("requestFollowUps", () => {
  it("asks the model with no gate, and keeps only the texts", async () => {
    const f = vi.fn(async () => new Response(JSON.stringify({ suggestions: ["a", 3, "b"] }))) as unknown as typeof fetch;
    const ex = { userMessage: "hi", assistantMessage: "hello", agentName: "orchestrator" };
    expect(await requestFollowUps(ex, undefined, f)).toEqual(["a", "b"]);
    const [url, init] = vi.mocked(f).mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("/api/chat/suggestions");
    expect(JSON.parse(String(init.body))).toEqual(ex);
  });
  it("answers none for a body with no list", async () => {
    const f = vi.fn(async () => new Response(JSON.stringify({ error: "no" }), { status: 401 })) as unknown as typeof fetch;
    expect(await requestFollowUps({ userMessage: "", assistantMessage: "", agentName: "x" }, undefined, f)).toEqual([]);
  });
});

describe("AgentChat wiring", () => {
  const src = readFileSync(join(__dirname, "../components/AgentChat.tsx"), "utf-8");
  it("has no switch, no gate and no Follow up segment", () => {
    expect(src).not.toContain("useFollowUps");
    expect(src).not.toContain('label="Follow up"');
    expect(src).not.toMatch(/followUpPref/);
  });
  it("asks once for each answer, and only for a finished one", () => {
    expect(src).toMatch(/lastSuggestedForRef\.current === last\.id\) return/);
    expect(src).toMatch(/last\.streaming\) return/);
    expect(src.match(/requestFollowUps\(/g)).toHaveLength(1);
  });
  it("asks for no suggestion for an answer that the history load left last", () => {
    expect(src).toMatch(/if \(isLoading \|\| !historyDone\) return;/);
    expect(src).toMatch(/lastSuggestedForRef\.current = old\.id;\s*setHistoryDone\(true\)/);
  });
  it("intercepts Tab through the one rule, and accepts through the composer's filled mark", () => {
    expect(src).toMatch(/ghostKey\(/);
    expect(src).toMatch(/ghostAct === "accept"[\s\S]{0,80}e\.preventDefault\(\);[\s\S]{0,40}acceptGhost\(\)/);
    expect(src).toMatch(/const acceptGhost = useCallback\(\(\) => \{[\s\S]{0,200}suggestToComposer\(ghost\.text, ghostIsExample\)/);
    expect(src).toMatch(/const suggestToComposer = useCallback\(\(text: string, example = false\) => \{\s*boxMarkRef\.current = filled\(boxMarkRef\.current, false, example\)/);
  });
  it("hides on a change and a paste, and gives the box its description", () => {
    expect(src).toMatch(/onChange=\{\(e\) => \{\s*setInput\(e\.target\.value\);\s*if \(ghostBase\) setGhostHidden/);
    expect(src).toMatch(/onPaste=\{\(e\) => \{\s*if \(ghostBase\) setGhostHidden/);
    expect(src).toContain("aria-describedby={ghost ? ghostId : undefined}");
  });
  it("draws a chip in the bottom row that does what Tab does, not a swipe", () => {
    expect(src).toMatch(/icon="ArrowRightToLine"[\s\S]{0,200}onClick=\{acceptGhost\}[\s\S]{0,200}"Tab" : null\}\s*<\/Button>/);
  });
});

describe("Settings has no follow-up switch", () => {
  it("keeps no pane code for it", () => {
    const pane = readFileSync(join(__dirname, "../app/settings/assistant/AssistantPane.tsx"), "utf-8");
    expect(pane).not.toMatch(/follow-up suggestions/i);
    expect(pane).not.toContain("saveFollowUps");
  });
});
