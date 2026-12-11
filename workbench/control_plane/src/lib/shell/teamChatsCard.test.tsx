/**
 * "From your team chats" (TC-6, `team_chats.md` §7.8).
 *
 * The runner has no DOM, so this reads the drawn card, the calls and the
 * source. `myDayPage.test.ts` holds the place of the block in My Day.
 */
import { readFileSync } from "node:fs";
import path from "node:path";

import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import TeamChatsCard, { TaskForm, TeamChatsView } from "./TeamChatsCard";
import { REREAD_MS, fetchTeamChatItems, sendNotNeeded, sendTask, watchTeamChatItems, type TeamChatItem } from "./teamChatItems";

const NOW = new Date("2026-12-11T10:00:00Z");
const item = (over: Partial<TeamChatItem> = {}): TeamChatItem => ({
  id: "i1",
  kind: "promise",
  label: "Call the baker by Friday",
  due_on: "2026-12-12",
  sent_at: "2026-12-10T10:00:00Z",
  sender: "Arun",
  body: "I will call them, Friday max",
  chat_id: "c1",
  chat_title: "Dispatch",
  message_id: "m1",
  ...over,
});

const draw = (items: TeamChatItem[], made = {}, errors = {}) =>
  renderToStaticMarkup(
    <TeamChatsView items={items} made={made} errors={errors} now={NOW} onTask={() => {}} onNotNeeded={() => {}} />,
  );

function answers(status: number, body: unknown) {
  const fetcher = vi.fn(async (_url: string, _init?: RequestInit) => new Response(JSON.stringify(body), { status }));
  vi.stubGlobal("fetch", fetcher);
  return fetcher;
}

/** The reads of a visit. `back` is a return to the tab at that time. */
function watched() {
  const doc = Object.assign(new EventTarget(), { visibilityState: "visible" as const });
  const got: TeamChatItem[][] = [];
  let at = 0;
  const stop = watchTeamChatItems(doc as unknown as Document, (items) => got.push(items), () => at);
  const settle = () => new Promise((done) => setTimeout(done, 0));
  const back = async (ms: number) => {
    await settle();
    at = ms;
    doc.dispatchEvent(new Event("visibilitychange"));
    await settle();
  };
  return { got, stop, back };
}

afterEach(() => vi.unstubAllGlobals());

describe("the card", () => {
  it("shows the kind, the group, the person, the words and the three acts", () => {
    const html = draw([item()]);
    const text = html.replace(/<[^>]+>/g, " ");
    for (const word of ["From your team chats", "Promised", "Dispatch", "Arun", "Yesterday", "due ", "Call the baker by Friday", "Make a task", "Not needed"]) {
      expect(text).toContain(word);
    }
    expect(html).toMatch(/<blockquote[^>]*><p[^>]*>I will call them, Friday max<\/p>/);
    expect(html).toContain('href="/team-chats/c1?message=m1"');
    expect(html).toContain('aria-label="Open message: Call the baker by Friday"');
  });

  it("names each kind, and needs no person and no words", () => {
    expect(draw([item({ kind: "question" })])).toContain("No answer yet");
    expect(draw([item({ kind: "problem" })])).toContain("Problem");
    const bare = draw([item({ sender: null, body: "", due_on: null })]);
    expect(bare).not.toMatch(/blockquote|· ·|null|due /);
  });

  it("draws nothing with no item, and nothing while it loads", () => {
    expect(draw([])).toBe("");
    expect(renderToStaticMarkup(<TeamChatsCard now={NOW} />)).toBe("");
  });

  it("shows no count, and no number of the items", () => {
    const html = draw([item(), item({ id: "i2" }), item({ id: "i3" })]);
    expect(html).not.toMatch(/tabular-nums|>3</);
  });

  it("turns to a link to the task", () => {
    const html = draw([item()], { i1: "t9" });
    expect(html).toContain('href="/projects?task=t9"');
    expect(html).toContain("Task made");
    expect(html).not.toMatch(/Make a task|Not needed/);
  });

  it("shows the error of an act beside its item", () => {
    expect(draw([item()], {}, { i1: "That did not work." })).toMatch(/role="alert"[^>]*>That did not work\./);
  });

  it("gives each button a place for a thumb", () => {
    const acts = draw([item()]).match(/<(?:button|a) [^>]*>/g) ?? [];
    expect(acts.length).toBe(3);
    expect(acts.filter((a) => !a.includes("pointer-coarse:min-h-11"))).toEqual([]);
  });
});

describe("the dialog of a task", () => {
  it("shows the title to confirm, and who sees the task", () => {
    const html = renderToStaticMarkup(<TaskForm label="Call the baker" onMake={async () => true} onCancel={() => {}} />);
    expect(html).toContain('value="Call the baker"');
    expect(html).toContain("Only you see this task.");
    expect(html).toContain('maxLength="200"');
  });
});

describe("the calls", () => {
  it("reads the items with no copy", async () => {
    const fetcher = answers(200, { items: [item(), { ...item(), kind: "decision" }] });
    expect(await fetchTeamChatItems()).toEqual([item()]);
    expect(fetcher.mock.calls[0]).toEqual(["/api/team-chats/my-day", { cache: "no-store", signal: undefined }]);
  });

  it.each([
    [500, {}],
    [200, { items: null }],
    [200, null],
  ])("reads a fault as no item: %s %j", async (status, body) => {
    answers(status, body);
    expect(await fetchTeamChatItems()).toEqual([]);
  });

  it("reads once when the company has no Team chats, whatever the member does", async () => {
    const fetcher = answers(404, {});
    expect(await fetchTeamChatItems()).toBe("off");
    const w = watched();
    await w.back(10 * REREAD_MS);
    await w.back(20 * REREAD_MS);
    expect(fetcher).toHaveBeenCalledTimes(2); // the one above, and the one of the visit
    expect(w.got).toEqual([[]]);
  });

  it("reads again on a return to the tab, once a minute at most", async () => {
    const fetcher = answers(200, { items: [item()] });
    const w = watched();
    await w.back(REREAD_MS - 1);
    expect(fetcher).toHaveBeenCalledTimes(1);
    await w.back(REREAD_MS);
    await w.back(REREAD_MS + 5);
    expect(fetcher).toHaveBeenCalledTimes(2);
    w.stop();
    await w.back(9 * REREAD_MS);
    expect(fetcher).toHaveBeenCalledTimes(2);
    expect(w.got).toEqual([[item()], [item()]]);
  });

  it("reads a lost line as no item, and as an act that failed", async () => {
    vi.stubGlobal("fetch", async () => Promise.reject(new TypeError("no line")));
    expect(await fetchTeamChatItems()).toEqual([]);
    expect(await sendNotNeeded("i1")).toBe("failed");
    expect(await sendTask("i1", "x")).toBe("failed");
  });

  it("says what each act gave", async () => {
    for (const [status, want] of [[200, "done"], [404, "gone"], [409, "failed"]] as const) {
      answers(status, {});
      expect(await sendNotNeeded("i1")).toBe(want);
    }
    const fetcher = answers(200, { task_id: "t9" });
    expect(await sendTask("i1", "Call")).toEqual({ taskId: "t9" });
    expect(fetcher.mock.calls[0][0]).toBe("/api/team-chats/insights/i1/task");
    expect(fetcher.mock.calls[0][1]?.body).toBe('{"title":"Call"}');
    answers(404, {});
    expect(await sendTask("i1", "Call")).toBe("gone");
    answers(503, {});
    expect(await sendTask("i1", "Call")).toBe("failed");
    answers(200, {});
    expect(await sendTask("i1", "Call")).toBe("failed");
  });
});

describe("the source", () => {
  it("keeps no copy: no cache, no store of the browser, no log, and no count", () => {
    for (const file of ["TeamChatsCard.tsx", "teamChatItems.ts"]) {
      const code = readFileSync(path.join(__dirname, file), "utf-8").replace(/\/\*[\s\S]*?\*\/|\/\/.*$/gm, "");
      expect(code).not.toMatch(/useCachedResource|dataCache|localStorage|sessionStorage|indexedDB|console\.|myDayCount/);
    }
  });

  it("closes the dialog when a new answer lacks its item", () => {
    const code = readFileSync(path.join(__dirname, "TeamChatsCard.tsx"), "utf-8");
    expect(code).toContain("open: a.open && found.some((i) => i.id === a.item.id)");
  });

  it("takes an item back when Not needed fails", () => {
    const code = readFileSync(path.join(__dirname, "TeamChatsCard.tsx"), "utf-8");
    expect(code).toMatch(/hide\(item\.id, true\);\s*if \(\(await sendNotNeeded\(item\.id\)\) === "failed"\) \{\s*hide\(item\.id, false\);/);
  });
});
