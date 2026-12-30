/**
 * The layout reader (NS-7). "Never asked" opens the first sign-in question,
 * so only a real layout may say it. A body that is not a layout is a failed
 * read, and the shell then asks nothing.
 *
 * Mutation: make `asLayout` accept any object, and the `{}` and `[]` cases
 * fail. In a browser, the catch-all stub of `e2e/sidebar-fold.spec.ts` then
 * opens the question over every test.
 *
 * The nudge mark (WS-62 CF-2, `chat_first_surface.md` §4.7, D-CF-7):
 * `chat_first_message_at` reads with the layout, `nudgeShows` says when the
 * bubble draws, and `markChatFirstMessage` writes the mark to the server
 * once and to this browser at once. Mutation, seen to fail first: drop
 * `a.retiredInBrowser` from `nudgeShows`, and "the browser copy hides it
 * before the read" fails.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { clearAll, peek, put } from "@/lib/dataCache";
import { chatScope } from "@/lib/sessions";

import { EMPTY_SHELL, type StoredShell } from "./presets";
import { NUDGE_PREFIX, clearNudgeMarks, nudgeKey, readNudgeRetired } from "./shellCache";
import { __guideRunner, guideState } from "./guide";
import {
  SHELL_PREFS_PATH,
  __newShellPageForTests,
  asLayout,
  bodyFor,
  chatFilesStay,
  chatFilesStayOn,
  chatPinAllowed,
  agentLensesAllowed,
  agentLensesOn,
  chatPinOn,
  chatMoveOn,
  chatMoveOfferOn,
  chatTopicsAllowed,
  chatTopicsOn,
  guideOn,
  markChatFirstMessage,
  markTourSeen,
  memberWrote,
  moduleRunsAllowed,
  moduleRunsOn,
  newChatItemsAllowed,
  nudgeShows,
  readShellPrefs,
  saveShellPrefs,
  skillOfferAllowed,
  skillOfferOn,
  integrationsCatalogAllowed,
  integrationsCatalogOn,
  appHomeAllowed,
  appHomeOn,
  studioCodeFirstAllowed,
  studioCodeFirstOn,
  studioLogoAllowed,
  studioLogoOn,
  studioFileUploadAllowed,
  studioFileUploadOn,
  studioScreenClickWritesAllowed,
  studioScreenClickWritesOn,
  studioMapsAllowed,
  studioMapsOn,
  studioMapsPlaceAllowed,
  studioMapsPlaceOn,
  studioMapsRouteAllowed,
  studioMapsRouteOn,
  openOnOf,
  saveOpenOn,
} from "./shellPrefs";

const SRC = fileURLToPath(new URL("../..", import.meta.url));
const read = (rel: string) => readFileSync(join(SRC, rel), "utf8");

describe("asLayout", () => {
  it("reads the gateway's layout", () => {
    expect(asLayout({ ...EMPTY_SHELL, answered: "skipped" })).toEqual({ ...EMPTY_SHELL, answered: "skipped" });
    expect(asLayout(EMPTY_SHELL)).toEqual(EMPTY_SHELL);
  });

  it("refuses a body that does not say whether the member was asked", () => {
    expect(asLayout({})).toBeNull();
    expect(asLayout([])).toBeNull();
    expect(asLayout(null)).toBeNull();
    expect(asLayout("null")).toBeNull();
    // `/auth/me` itself, which a loose stub can answer for this path.
    expect(asLayout({ email: "a@example.com", features: [], roles: ["member"] })).toBeNull();
  });

  it("reads the nudge mark, and a row from before it reads null (CF-2)", () => {
    const stamp = "2026-10-21T09:00:00.000Z";
    expect(asLayout({ ...EMPTY_SHELL, answered: "skipped", chat_first_message_at: stamp })?.chat_first_message_at).toBe(stamp);
    const old: Record<string, unknown> = { ...EMPTY_SHELL, answered: "skipped" };
    delete old.chat_first_message_at;
    expect(asLayout(old)?.chat_first_message_at).toBeNull();
  });
});

class MemoryStorage {
  private map = new Map<string, string>();
  get length(): number {
    return this.map.size;
  }
  key(i: number): string | null {
    return [...this.map.keys()][i] ?? null;
  }
  getItem(k: string): string | null {
    return this.map.has(k) ? (this.map.get(k) as string) : null;
  }
  setItem(k: string, v: string): void {
    this.map.set(k, String(v));
  }
  removeItem(k: string): void {
    this.map.delete(k);
  }
  keys(): string[] {
    return [...this.map.keys()];
  }
}

const SCOPE = chatScope("Priya@Acme.example", "org-acme") as string;
const NEVER: StoredShell = { ...EMPTY_SHELL, answered: "skipped" };
const WROTE: StoredShell = { ...NEVER, chat_first_message_at: "2026-10-21T09:00:00.000Z" };

describe("the nudge (WS-62 CF-2)", () => {
  let storage: MemoryStorage;
  let fetches: Array<{ method: string; body: unknown }>;

  beforeEach(() => {
    storage = new MemoryStorage();
    vi.stubGlobal("window", { localStorage: storage });
    vi.stubGlobal("localStorage", storage);
    fetches = [];
    __newShellPageForTests();
    clearAll();
  });
  afterEach(() => vi.unstubAllGlobals());

  /** A gateway that answers the read with `layout`, and echoes each write. */
  const gateway = (layout: StoredShell) =>
    vi.fn(async (_url: string, init?: RequestInit) => {
      const method = (init?.method ?? "GET").toUpperCase();
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      fetches.push({ method, body });
      return new Response(JSON.stringify(method === "GET" ? layout : body), { status: 200 });
    });

  const shows = {
    chatFirst: true, fresh: NEVER, retiredHere: false, retiredInBrowser: false, welcomeOpen: false, assistantOpen: false,
    hasChats: false as boolean | null,
  };

  it("shows for a member the server says never wrote, and for nobody else", () => {
    expect(nudgeShows(shows)).toBe(true);
    expect(nudgeShows({ ...shows, fresh: WROTE })).toBe(false);
    expect(nudgeShows({ ...shows, chatFirst: false })).toBe(false);
    // Not before the server answers: the browser copy of the layout may be old.
    expect(nudgeShows({ ...shows, fresh: undefined })).toBe(false);
  });

  it("counts a chat as written in only with a MEMBER turn: the brief alone keeps the nudge (CF-5, review of #1216)", () => {
    // The day's brief: one agent row, and the server says no member wrote.
    expect(memberWrote([{ messageCount: 1, hasUserMessage: false }])).toBe(false);
    expect(memberWrote([])).toBe(false);
    expect(memberWrote([{ messageCount: 0 }])).toBe(false);
    // A member turn, from the server or from this page.
    expect(memberWrote([{ messageCount: 2, hasUserMessage: true }])).toBe(true);
    expect(memberWrote([{ messageCount: 1, hasUserMessage: false }, { messageCount: 3, hasUserMessage: true }])).toBe(true);
    // A chat the server has not listed yet: the count stands in, as before.
    expect(memberWrote([{ messageCount: 1 }])).toBe(true);
    // The nudge and the dock both read it, and neither counts a bare message.
    const nudge = read("lib/shell/ChatNudge.tsx");
    expect(nudge).toContain("const has = memberWrote(list);");
    expect(nudge).not.toMatch(/messageCount \?\? 0\) > 0/);
    const dock = read("lib/shell/AssistantDock.tsx");
    expect(dock).toContain("if (info.firstUserMessage && chatFirstOn()) void markChatFirstMessage(");
  });

  it("never for a member who already has a chat with a message, and not before the list answers (review of #1206)", () => {
    // A stored layout from before the mark has no key, so every existing
    // member reads as null. Their chats say they wrote (§4.7).
    expect(nudgeShows({ ...shows, hasChats: true })).toBe(false);
    expect(nudgeShows({ ...shows, hasChats: null })).toBe(false);
  });

  it("never shows while the welcome dialog or the assistant is open", () => {
    expect(nudgeShows({ ...shows, welcomeOpen: true })).toBe(false);
    expect(nudgeShows({ ...shows, assistantOpen: true })).toBe(false);
  });

  it("the browser copy hides it before the read, and a dismissal in this page hides it at once", () => {
    expect(nudgeShows({ ...shows, retiredInBrowser: true })).toBe(false);
    expect(nudgeShows({ ...shows, retiredHere: true })).toBe(false);
  });

  it("the copy is per account, keeps the shell prefix, and a sign-out clears it", () => {
    expect(nudgeKey(SCOPE)).toBe(`${NUDGE_PREFIX}priya@acme.example|org-acme`);
    expect(NUDGE_PREFIX.startsWith("cc-chat")).toBe(false);
    expect(nudgeKey(null)).toBeNull();
    expect(nudgeKey("no-org")).toBeNull();
    expect(readNudgeRetired(SCOPE)).toBe(false);
    storage.setItem(nudgeKey(SCOPE) as string, "1");
    expect(readNudgeRetired(SCOPE)).toBe(true);
    clearNudgeMarks(["priya@acme.example"]);
    expect(readNudgeRetired(SCOPE)).toBe(false);
  });

  /** A gateway that merges a key-only write into `layout`, as `me.py` does in SQL. */
  const merging = (layout: StoredShell) =>
    vi.fn(async (_url: string, init?: RequestInit) => {
      const method = (init?.method ?? "GET").toUpperCase();
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      fetches.push({ method, body });
      return new Response(JSON.stringify(method === "GET" ? layout : { ...layout, ...body }), { status: 200 });
    });

  it("the first message sends the time alone, and the server's merged layout keeps the stars (review of #1206)", async () => {
    // The server holds a star this page never saw. A whole-layout write
    // would have written it over.
    vi.stubGlobal("fetch", merging({ ...NEVER, pins: ["/tasks", "/email"] }));
    put(SHELL_PREFS_PATH, { ...NEVER, pins: ["/tasks"] });
    await markChatFirstMessage(SCOPE);
    expect(readNudgeRetired(SCOPE)).toBe(true);
    expect(fetches.map((f) => f.method)).toEqual(["PUT"]);
    const body = fetches[0].body as Record<string, unknown>;
    expect(Object.keys(body)).toEqual(["chat_first_message_at"]);
    expect(Number.isFinite(Date.parse(String(body.chat_first_message_at)))).toBe(true);
    const shown = peek<StoredShell>(SHELL_PREFS_PATH)?.data;
    expect(shown?.chat_first_message_at).toBe(body.chat_first_message_at);
    expect(shown?.pins).toEqual(["/tasks", "/email"]);
  });

  it("with no layout in the page yet, it still sends the key alone, and reads nothing first", async () => {
    vi.stubGlobal("fetch", merging({ ...NEVER, pins: ["/email"] }));
    await markChatFirstMessage(SCOPE);
    expect(fetches.map((f) => f.method)).toEqual(["PUT"]);
    expect(Object.keys(fetches[0].body as object)).toEqual(["chat_first_message_at"]);
  });

  it("a layout the server already stamped is left alone, and a second call writes nothing", async () => {
    vi.stubGlobal("fetch", gateway(WROTE));
    put(SHELL_PREFS_PATH, WROTE);
    await markChatFirstMessage(SCOPE);
    await markChatFirstMessage(SCOPE);
    expect(fetches).toEqual([]);
    expect(readNudgeRetired(SCOPE)).toBe(true);
  });

  it("a refused write keeps the browser copy, so this device shows it no more", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 503 })));
    put(SHELL_PREFS_PATH, NEVER);
    await markChatFirstMessage(SCOPE);
    expect(readNudgeRetired(SCOPE)).toBe(true);
  });

  // Task 6025: each message of the member wrote the mark again while the
  // server refused it, 276 times in 15 minutes. Mutation: drop the
  // `markTries` line of `markChatFirstMessage`, and each of these two fails.
  it("a write that the server keeps refusing goes out three times at the most, each after a longer wait", async () => {
    vi.useFakeTimers();
    try {
      const put503 = vi.fn(async () => new Response("{}", { status: 503 }));
      vi.stubGlobal("fetch", put503);
      const at: number[] = [];
      const from = Date.now();
      // The member writes once each second for ten minutes.
      for (let s = 0; s < 600; s++) {
        const before = put503.mock.calls.length;
        await markChatFirstMessage(SCOPE);
        if (put503.mock.calls.length > before) at.push((Date.now() - from) / 1000);
        vi.advanceTimersByTime(1_000);
      }
      expect(at).toEqual([0, 30, 150]);
    } finally {
      vi.useRealTimers();
    }
  });

  it.each([401, 403])("a %i on that write is final", async (status) => {
    const refused = vi.fn(async () => new Response("{}", { status }));
    vi.stubGlobal("fetch", refused);
    for (let i = 0; i < 5; i++) await markChatFirstMessage(SCOPE);
    expect(refused).toHaveBeenCalledTimes(1);
  });

  it("a layout save never names the mark as null, so the server keeps the stored one", async () => {
    vi.stubGlobal("fetch", gateway(NEVER));
    await saveShellPrefs({ ...NEVER, pins: ["/chat"] });
    expect(fetches[0].method).toBe("PUT");
    expect("chat_first_message_at" in (fetches[0].body as object)).toBe(false);
    expect((fetches[0].body as StoredShell).pins).toEqual(["/chat"]);
    // A stamped layout carries its stamp.
    await saveShellPrefs(WROTE);
    expect((fetches[1].body as StoredShell).chat_first_message_at).toBe(WROTE.chat_first_message_at);
    expect(bodyFor(null)).toBeNull();
  });
});

describe("GD-5a: the tour mark and the guide's switch", () => {
  let fetches: Array<{ method: string; body: unknown }>;
  const SEEN = "2026-11-02T10:00:00.000Z";

  beforeEach(() => {
    vi.stubGlobal("window", { localStorage: new MemoryStorage() });
    fetches = [];
    __newShellPageForTests();
    clearAll();
  });
  afterEach(() => vi.unstubAllGlobals());

  /** A gateway that merges a key-only write and stamps the tour with ITS time, as `me.py` does. */
  const server = (
    layout: StoredShell & {
      guide?: boolean;
      module_runs?: boolean;
      skill_offer?: boolean;
      chat_pin?: boolean;
      chat_topics?: boolean;
      chat_files_stay?: boolean;
      agent_lenses?: boolean;
      integrations_catalog?: boolean;
      app_home?: boolean;
      studio_code_first?: boolean;
      studio_logo?: boolean;
      studio_file_upload?: boolean;
      studio_screen_click_writes?: boolean;
      studio_maps?: boolean;
      studio_maps_route?: boolean;
      studio_maps_place?: boolean;
      new_chat_items?: boolean;
    },
  ) =>
    vi.fn(async (_url: string, init?: RequestInit) => {
      const method = (init?.method ?? "GET").toUpperCase();
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      fetches.push({ method, body });
      // The gateway merges "Open on" one app at a time (AH-1), as it does here.
      const openOn = body?.openOn ? { openOn: { ...(layout.openOn ?? {}), ...body.openOn } } : {};
      const merged = method === "GET" ? layout : { ...layout, ...body, ...openOn, ...(body?.tour_seen_at ? { tour_seen_at: SEEN } : {}) };
      return new Response(JSON.stringify(merged), { status: 200 });
    });

  it("asLayout reads the tour mark, and keeps no key that is not the layout's (`guide`)", () => {
    const read = asLayout({ ...EMPTY_SHELL, answered: "skipped", tour_seen_at: SEEN, guide: true });
    expect(read?.tour_seen_at).toBe(SEEN);
    expect(read && "guide" in read).toBe(false);
    const old: Record<string, unknown> = { ...EMPTY_SHELL, answered: "skipped" };
    delete old.tour_seen_at;
    expect(asLayout(old)?.tour_seen_at).toBeNull();
  });

  it("a layout save never sends the tour mark or `guide`, so the gateway keeps the mark and refuses nothing", async () => {
    vi.stubGlobal("fetch", server({ ...NEVER, tour_seen_at: SEEN, guide: true }));
    const stamped = { ...NEVER, pins: ["/chat"], tour_seen_at: SEEN, guide: true } as StoredShell;
    await saveShellPrefs(stamped);
    const body = fetches[0].body as Record<string, unknown>;
    expect("tour_seen_at" in body).toBe(false);
    expect("buddy_hello_at" in body).toBe(false);
    expect("guide" in body).toBe(false);
    expect(Object.keys(bodyFor(stamped) ?? {}).sort()).toEqual(["answered", "cardOrder", "known", "newOrder", "pins", "preset"]);
  });

  it("the tour mark is ONE key-only write, the server's time comes back, and a second call writes nothing", async () => {
    vi.stubGlobal("fetch", server({ ...NEVER, pins: ["/tasks", "/email"] }));
    put(SHELL_PREFS_PATH, { ...NEVER, pins: ["/tasks"] });
    await markTourSeen();
    await markTourSeen();
    expect(fetches.map((f) => f.method)).toEqual(["PUT"]);
    expect(Object.keys(fetches[0].body as object)).toEqual(["tour_seen_at"]);
    const shown = peek<StoredShell>(SHELL_PREFS_PATH)?.data;
    expect(shown?.tour_seen_at).toBe(SEEN);
    expect(shown?.pins).toEqual(["/tasks", "/email"]);
  });

  it("a layout that already holds the mark keeps the first start: no write", async () => {
    vi.stubGlobal("fetch", server({ ...NEVER, tour_seen_at: SEEN }));
    put(SHELL_PREFS_PATH, { ...NEVER, tour_seen_at: SEEN });
    await markTourSeen();
    expect(fetches).toEqual([]);
  });

  it("guideOn: only `guide: true` is on, and a missing field is off", () => {
    expect(guideOn({ ...NEVER, guide: true })).toBe(true);
    expect(guideOn({ ...NEVER, guide: false })).toBe(false);
    expect(guideOn({ ...NEVER })).toBe(false);
    expect(guideOn({ ...NEVER, guide: "true" })).toBe(false);
    expect(guideOn(null)).toBe(false);
  });

  it("moduleRunsOn: only `module_runs: true` is on, and a missing field is off (STU-Q15a)", () => {
    expect(moduleRunsOn({ ...NEVER, module_runs: true })).toBe(true);
    expect(moduleRunsOn({ ...NEVER, module_runs: false })).toBe(false);
    expect(moduleRunsOn({ ...NEVER })).toBe(false);
    expect(moduleRunsOn({ ...NEVER, module_runs: "true" })).toBe(false);
    expect(moduleRunsOn(null)).toBe(false);
  });

  it("the read sets the module runs switch, and a new member resets it to off", async () => {
    vi.stubGlobal("fetch", server({ ...NEVER, module_runs: true }));
    await readShellPrefs();
    expect(moduleRunsAllowed()).toBe(true);
    clearAll();
    expect(moduleRunsAllowed()).toBe(false);
    vi.stubGlobal("fetch", server({ ...NEVER, module_runs: true }));
    await readShellPrefs();
    vi.stubGlobal("fetch", server({ ...NEVER }));
    await readShellPrefs();
    expect(moduleRunsAllowed()).toBe(false);
  });

  it("skillOfferOn: only `skill_offer: true` is on, and a missing field is off (TOF-1d)", () => {
    expect(skillOfferOn({ ...NEVER, skill_offer: true })).toBe(true);
    expect(skillOfferOn({ ...NEVER, skill_offer: false })).toBe(false);
    expect(skillOfferOn({ ...NEVER })).toBe(false);
    expect(skillOfferOn({ ...NEVER, skill_offer: "true" })).toBe(false);
    expect(skillOfferOn(null)).toBe(false);
  });

  it("the read sets the skill offer switch, and a new member resets it to off", async () => {
    vi.stubGlobal("fetch", server({ ...NEVER, skill_offer: true }));
    await readShellPrefs();
    expect(skillOfferAllowed()).toBe(true);
    clearAll();
    expect(skillOfferAllowed()).toBe(false);
    vi.stubGlobal("fetch", server({ ...NEVER, skill_offer: true }));
    await readShellPrefs();
    vi.stubGlobal("fetch", server({ ...NEVER }));
    await readShellPrefs();
    expect(skillOfferAllowed()).toBe(false);
  });

  it("the read sets the open items switch, and a new member resets it to off (NDG-1)", async () => {
    vi.stubGlobal("fetch", server({ ...NEVER, new_chat_items: true }));
    await readShellPrefs();
    expect(newChatItemsAllowed()).toBe(true);
    clearAll();
    expect(newChatItemsAllowed()).toBe(false);
    vi.stubGlobal("fetch", server({ ...NEVER, new_chat_items: true }));
    await readShellPrefs();
    vi.stubGlobal("fetch", server({ ...NEVER }));
    await readShellPrefs();
    expect(newChatItemsAllowed()).toBe(false);
  });

  it("a failed read and a body that is no layout set the open items switch to off (NDG-1)", async () => {
    for (const bad of [
      async () => new Response("no", { status: 500 }),
      async () => new Response(JSON.stringify([]), { status: 200 }),
    ]) {
      vi.stubGlobal("fetch", server({ ...NEVER, new_chat_items: true }));
      await readShellPrefs();
      expect(newChatItemsAllowed()).toBe(true);
      vi.stubGlobal("fetch", bad);
      await expect(readShellPrefs()).rejects.toThrow("shell layout");
      expect(newChatItemsAllowed()).toBe(false);
    }
  });

  it("the skill offer switch is never part of the stored layout", () => {
    expect(asLayout({ ...NEVER, skill_offer: true })).not.toHaveProperty("skill_offer");
  });

  it("the switch is never part of the stored layout", () => {
    expect(asLayout({ ...NEVER, module_runs: true })).not.toHaveProperty("module_runs");
  });

  it("chatMoveOn: only `chat_move: true` is on, and a missing field is off (CO-19a)", () => {
    expect(chatMoveOn({ ...NEVER, chat_move: true })).toBe(true);
    expect(chatMoveOn({ ...NEVER, chat_move: false })).toBe(false);
    expect(chatMoveOn({ ...NEVER })).toBe(false);
    expect(chatMoveOn({ ...NEVER, chat_move: "true" })).toBe(false);
    expect(chatMoveOn({ ...NEVER, chat_pin: true })).toBe(false);
    expect(chatMoveOn(null)).toBe(false);
  });

  it("chatMoveOfferOn: only `chat_move_offer: true` is on, and a missing field is off (CO-19b)", () => {
    expect(chatMoveOfferOn({ ...NEVER, chat_move_offer: true })).toBe(true);
    expect(chatMoveOfferOn({ ...NEVER, chat_move_offer: false })).toBe(false);
    expect(chatMoveOfferOn({ ...NEVER })).toBe(false);
    expect(chatMoveOfferOn({ ...NEVER, chat_move_offer: "true" })).toBe(false);
    expect(chatMoveOfferOn({ ...NEVER, chat_move: true })).toBe(false);
    expect(chatMoveOfferOn(null)).toBe(false);
  });

  it("the offer switch is never part of the stored layout (CO-19b)", () => {
    expect(asLayout({ ...NEVER, chat_move_offer: true })).not.toHaveProperty("chat_move_offer");
  });

  it("chatPinOn: only `chat_pin: true` is on, and a missing field is off (CO-11)", () => {
    expect(chatPinOn({ ...NEVER, chat_pin: true })).toBe(true);
    expect(chatPinOn({ ...NEVER, chat_pin: false })).toBe(false);
    expect(chatPinOn({ ...NEVER })).toBe(false);
    expect(chatPinOn({ ...NEVER, chat_pin: "true" })).toBe(false);
    expect(chatPinOn(null)).toBe(false);
  });

  it("the read sets the chat pin switch, and a new member resets it to off (CO-11)", async () => {
    vi.stubGlobal("fetch", server({ ...NEVER, chat_pin: true }));
    await readShellPrefs();
    expect(chatPinAllowed()).toBe(true);
    clearAll();
    expect(chatPinAllowed()).toBe(false);
    vi.stubGlobal("fetch", server({ ...NEVER, chat_pin: true }));
    await readShellPrefs();
    vi.stubGlobal("fetch", server({ ...NEVER }));
    await readShellPrefs();
    expect(chatPinAllowed()).toBe(false);
    expect(asLayout({ ...NEVER, chat_pin: true })).not.toHaveProperty("chat_pin");
  });

  // Mutation: let the read set the topic switch from `chat_pin` -> red.
  it("chatTopicsOn: only `chat_topics: true` is on, and a missing field is off (CO-2b)", () => {
    expect(chatTopicsOn({ ...NEVER, chat_topics: true })).toBe(true);
    expect(chatTopicsOn({ ...NEVER, chat_topics: false })).toBe(false);
    expect(chatTopicsOn({ ...NEVER })).toBe(false);
    expect(chatTopicsOn({ ...NEVER, chat_topics: "true" })).toBe(false);
    // The pin switch is not the topic switch.
    expect(chatTopicsOn({ ...NEVER, chat_pin: true })).toBe(false);
    expect(chatTopicsOn(null)).toBe(false);
  });

  it("the read sets the chat topics switch, and a new member resets it to off (CO-2b)", async () => {
    vi.stubGlobal("fetch", server({ ...NEVER, chat_topics: true }));
    await readShellPrefs();
    expect(chatTopicsAllowed()).toBe(true);
    clearAll();
    expect(chatTopicsAllowed()).toBe(false);
    vi.stubGlobal("fetch", server({ ...NEVER, chat_topics: true }));
    await readShellPrefs();
    vi.stubGlobal("fetch", server({ ...NEVER }));
    await readShellPrefs();
    expect(chatTopicsAllowed()).toBe(false);
    expect(asLayout({ ...NEVER, chat_topics: true })).not.toHaveProperty("chat_topics");
  });

  // Mutation: take a missing field as on, and the question promises a loss away.
  it("the read says whether a chat's files stay, and a new member resets it (AM-10)", async () => {
    expect(chatFilesStayOn({ ...NEVER, chat_files_stay: true })).toBe(true);
    for (const body of [{ ...NEVER }, { ...NEVER, chat_files_stay: "true" }, null]) {
      expect(chatFilesStayOn(body)).toBe(false);
    }
    vi.stubGlobal("fetch", server({ ...NEVER, chat_files_stay: true }));
    await readShellPrefs();
    expect(chatFilesStay()).toBe(true);
    clearAll();
    expect(chatFilesStay()).toBe(false);
    expect(asLayout({ ...NEVER, chat_files_stay: true })).not.toHaveProperty("chat_files_stay");
  });

  it("the read sets the Agents lenses switch, and a new member resets it (AMR-1)", async () => {
    expect(agentLensesOn({ ...NEVER, agent_lenses: true })).toBe(true);
    expect(agentLensesOn({ ...NEVER, agent_lenses: "true" })).toBe(false);
    expect(agentLensesOn({ ...NEVER, chat_topics: true })).toBe(false);
    expect(agentLensesOn(null)).toBe(false);
    vi.stubGlobal("fetch", server({ ...NEVER, agent_lenses: true }));
    await readShellPrefs();
    expect(agentLensesAllowed()).toBe(true);
    clearAll();
    expect(agentLensesAllowed()).toBe(false);
    expect(asLayout({ ...NEVER, agent_lenses: true })).not.toHaveProperty("agent_lenses");
  });

  it("the read sets the catalog console switch, and a new member resets it (INT-UX)", async () => {
    expect(integrationsCatalogOn({ ...NEVER, integrations_catalog: true })).toBe(true);
    expect(integrationsCatalogOn({ ...NEVER, integrations_catalog: "true" })).toBe(false);
    expect(integrationsCatalogOn({ ...NEVER, agent_lenses: true })).toBe(false);
    expect(integrationsCatalogOn(null)).toBe(false);
    vi.stubGlobal("fetch", server({ ...NEVER, integrations_catalog: true }));
    await readShellPrefs();
    expect(integrationsCatalogAllowed()).toBe(true);
    clearAll();
    expect(integrationsCatalogAllowed()).toBe(false);
    expect(asLayout({ ...NEVER, integrations_catalog: true })).not.toHaveProperty("integrations_catalog");
  });

  it("the read sets the App Home switch, a new member resets it, and a failed read is off (AH-1)", async () => {
    expect(appHomeOn({ ...NEVER, app_home: true })).toBe(true);
    expect(appHomeOn({ ...NEVER, app_home: "true" })).toBe(false);
    expect(appHomeOn({ ...NEVER, integrations_catalog: true })).toBe(false);
    expect(appHomeOn(null)).toBe(false);
    vi.stubGlobal("fetch", server({ ...NEVER, app_home: true }));
    await readShellPrefs();
    expect(appHomeAllowed()).toBe(true);
    clearAll();
    expect(appHomeAllowed()).toBe(false);
    expect(asLayout({ ...NEVER, app_home: true })).not.toHaveProperty("app_home");
    // On, then a read that fails: the flag reads off, so no Home opens on a guess.
    await readShellPrefs();
    expect(appHomeAllowed()).toBe(true);
    vi.stubGlobal("fetch", vi.fn(async () => new Response("unavailable", { status: 503 })));
    await expect(readShellPrefs()).rejects.toThrow();
    expect(appHomeAllowed()).toBe(false);
  });

  it("the read sets the Studio file upload, a new member resets it, and a failed read is off (STU-FILE)", async () => {
    expect(studioFileUploadOn({ ...NEVER, studio_file_upload: true })).toBe(true);
    expect(studioFileUploadOn({ ...NEVER, studio_file_upload: "true" })).toBe(false);
    expect(studioFileUploadOn({ ...NEVER, studio_code_first: true })).toBe(false);
    expect(studioFileUploadOn(null)).toBe(false);
    vi.stubGlobal("fetch", server({ ...NEVER, studio_file_upload: true }));
    await readShellPrefs();
    expect(studioFileUploadAllowed()).toBe(true);
    clearAll();
    expect(studioFileUploadAllowed()).toBe(false);
    expect(asLayout({ ...NEVER, studio_file_upload: true })).not.toHaveProperty("studio_file_upload");
    await readShellPrefs();
    expect(studioFileUploadAllowed()).toBe(true);
    vi.stubGlobal("fetch", vi.fn(async () => new Response("unavailable", { status: 503 })));
    await expect(readShellPrefs()).rejects.toThrow();
    expect(studioFileUploadAllowed()).toBe(false);
  });

  // STU-L1e (task 6191). The case fails if the fact reads as truthy, or stays on after a failed read.
  it("the read sets the click write of a screen, a new member resets it, and a failed read is off (STU-L1e)", async () => {
    expect(studioScreenClickWritesOn({ ...NEVER, studio_screen_click_writes: true })).toBe(true);
    expect(studioScreenClickWritesOn({ ...NEVER, studio_screen_click_writes: "true" })).toBe(false);
    expect(studioScreenClickWritesOn({ ...NEVER, studio_file_upload: true })).toBe(false);
    expect(studioScreenClickWritesOn(null)).toBe(false);
    vi.stubGlobal("fetch", server({ ...NEVER, studio_screen_click_writes: true }));
    await readShellPrefs();
    expect(studioScreenClickWritesAllowed()).toBe(true);
    clearAll();
    expect(studioScreenClickWritesAllowed()).toBe(false);
    expect(asLayout({ ...NEVER, studio_screen_click_writes: true })).not.toHaveProperty("studio_screen_click_writes");
    await readShellPrefs();
    expect(studioScreenClickWritesAllowed()).toBe(true);
    vi.stubGlobal("fetch", server({ ...NEVER }));
    await readShellPrefs();
    expect(studioScreenClickWritesAllowed()).toBe(false);
    vi.stubGlobal("fetch", server({ ...NEVER, studio_screen_click_writes: true }));
    await readShellPrefs();
    vi.stubGlobal("fetch", vi.fn(async () => new Response("unavailable", { status: 503 })));
    await expect(readShellPrefs()).rejects.toThrow();
    expect(studioScreenClickWritesAllowed()).toBe(false);
  });

  // STU-MAPS MAPS-1a D1 (task 6249). Mutation (2026-12-13): read the fact as truthy, or leave out
  // `setStudioMaps(false)` of the failed read, and this case turns red.
  it("the read sets the map of a screen, a new member resets it, and a failed read is off (STU-MAPS)", async () => {
    expect(studioMapsOn({ ...NEVER, studio_maps: true })).toBe(true);
    expect(studioMapsOn({ ...NEVER, studio_maps: "true" })).toBe(false);
    expect(studioMapsOn({ ...NEVER, studio_code_first: true })).toBe(false);
    expect(studioMapsOn(null)).toBe(false);
    vi.stubGlobal("fetch", server({ ...NEVER, studio_maps: true }));
    await readShellPrefs();
    expect(studioMapsAllowed()).toBe(true);
    clearAll();
    expect(studioMapsAllowed()).toBe(false);
    expect(asLayout({ ...NEVER, studio_maps: true })).not.toHaveProperty("studio_maps");
    await readShellPrefs();
    expect(studioMapsAllowed()).toBe(true);
    vi.stubGlobal("fetch", server({ ...NEVER }));
    await readShellPrefs();
    expect(studioMapsAllowed()).toBe(false);
    vi.stubGlobal("fetch", server({ ...NEVER, studio_maps: true }));
    await readShellPrefs();
    vi.stubGlobal("fetch", vi.fn(async () => new Response("unavailable", { status: 503 })));
    await expect(readShellPrefs()).rejects.toThrow();
    expect(studioMapsAllowed()).toBe(false);
  });

  // STU-MAPS MAPS-2 D1 (task 6250). Mutation run on 2026-12-13: leave out `setStudioMapsRoute(false)` of the
  // failed read, and this case turns red.
  it("the read sets the road route of a screen, a new member resets it, and a failed read is off (STU-MAPS)", async () => {
    expect(studioMapsRouteOn({ ...NEVER, studio_maps_route: true })).toBe(true);
    expect(studioMapsRouteOn({ ...NEVER, studio_maps_route: "true" })).toBe(false);
    expect(studioMapsRouteOn({ ...NEVER, studio_maps: true })).toBe(false);
    expect(studioMapsRouteOn(null)).toBe(false);
    vi.stubGlobal("fetch", server({ ...NEVER, studio_maps: true, studio_maps_route: true }));
    await readShellPrefs();
    expect(studioMapsRouteAllowed()).toBe(true);
    clearAll();
    expect(studioMapsRouteAllowed()).toBe(false);
    expect(asLayout({ ...NEVER, studio_maps_route: true })).not.toHaveProperty("studio_maps_route");
    await readShellPrefs();
    expect(studioMapsRouteAllowed()).toBe(true);
    vi.stubGlobal("fetch", server({ ...NEVER, studio_maps: true }));
    await readShellPrefs();
    expect(studioMapsRouteAllowed()).toBe(false);
    vi.stubGlobal("fetch", server({ ...NEVER, studio_maps_route: true }));
    await readShellPrefs();
    vi.stubGlobal("fetch", vi.fn(async () => new Response("unavailable", { status: 503 })));
    await expect(readShellPrefs()).rejects.toThrow();
    expect(studioMapsRouteAllowed()).toBe(false);
  });

  // STU-MAPS MAPS-3b D1 (task 6452). Mutation run on 2026-12-22: leave out `setStudioMapsPlace(false)` of the
  // failed read, and this case turns red.
  it("the read sets the place search of a screen, a new member resets it, and a failed read is off (STU-MAPS)", async () => {
    expect(studioMapsPlaceOn({ ...NEVER, studio_maps_place: true })).toBe(true);
    expect(studioMapsPlaceOn({ ...NEVER, studio_maps_place: "true" })).toBe(false);
    expect(studioMapsPlaceOn({ ...NEVER, studio_maps: true })).toBe(false);
    expect(studioMapsPlaceOn(null)).toBe(false);
    vi.stubGlobal("fetch", server({ ...NEVER, studio_maps: true, studio_maps_place: true }));
    await readShellPrefs();
    expect(studioMapsPlaceAllowed()).toBe(true);
    clearAll();
    expect(studioMapsPlaceAllowed()).toBe(false);
    expect(asLayout({ ...NEVER, studio_maps_place: true })).not.toHaveProperty("studio_maps_place");
    await readShellPrefs();
    expect(studioMapsPlaceAllowed()).toBe(true);
    vi.stubGlobal("fetch", server({ ...NEVER, studio_maps: true }));
    await readShellPrefs();
    expect(studioMapsPlaceAllowed()).toBe(false);
    // An answer that is no layout is off too, so no path keeps the fact of the last company.
    vi.stubGlobal("fetch", server({ ...NEVER, studio_maps_place: true }));
    await readShellPrefs();
    expect(studioMapsPlaceAllowed()).toBe(true);
    vi.stubGlobal("fetch", vi.fn(async () => new Response("[]", { status: 200 })));
    await expect(readShellPrefs()).rejects.toThrow();
    expect(studioMapsPlaceAllowed()).toBe(false);
    vi.stubGlobal("fetch", server({ ...NEVER, studio_maps_place: true }));
    await readShellPrefs();
    vi.stubGlobal("fetch", vi.fn(async () => new Response("unavailable", { status: 503 })));
    await expect(readShellPrefs()).rejects.toThrow();
    expect(studioMapsPlaceAllowed()).toBe(false);
  });

  it("the read sets Studio code first, a new member resets it, and a failed read is off (STU-LAND)", async () => {
    expect(studioCodeFirstOn({ ...NEVER, studio_code_first: true })).toBe(true);
    expect(studioCodeFirstOn({ ...NEVER, studio_code_first: "true" })).toBe(false);
    expect(studioCodeFirstOn({ ...NEVER, app_home: true })).toBe(false);
    expect(studioCodeFirstOn(null)).toBe(false);
    vi.stubGlobal("fetch", server({ ...NEVER, studio_code_first: true }));
    await readShellPrefs();
    expect(studioCodeFirstAllowed()).toBe(true);
    clearAll();
    expect(studioCodeFirstAllowed()).toBe(false);
    expect(asLayout({ ...NEVER, studio_code_first: true })).not.toHaveProperty("studio_code_first");
    // On, then a read that fails: the flag reads off, so no code-first shape turns on by a guess.
    await readShellPrefs();
    expect(studioCodeFirstAllowed()).toBe(true);
    vi.stubGlobal("fetch", vi.fn(async () => new Response("unavailable", { status: 503 })));
    await expect(readShellPrefs()).rejects.toThrow();
    expect(studioCodeFirstAllowed()).toBe(false);
  });

  it("the read sets the Studio logo, a new member resets it, and a failed read is off (STU-LOGO)", async () => {
    expect(studioLogoOn({ ...NEVER, studio_logo: true })).toBe(true);
    expect(studioLogoOn({ ...NEVER, studio_logo: "true" })).toBe(false);
    expect(studioLogoOn({ ...NEVER, studio_code_first: true })).toBe(false);
    expect(studioLogoOn(null)).toBe(false);
    vi.stubGlobal("fetch", server({ ...NEVER, studio_logo: true }));
    await readShellPrefs();
    expect(studioLogoAllowed()).toBe(true);
    clearAll();
    expect(studioLogoAllowed()).toBe(false);
    expect(asLayout({ ...NEVER, studio_logo: true })).not.toHaveProperty("studio_logo");
    // On, then a read that fails: the flag reads off, so no Generate shows by a guess.
    await readShellPrefs();
    expect(studioLogoAllowed()).toBe(true);
    vi.stubGlobal("fetch", vi.fn(async () => new Response("unavailable", { status: 503 })));
    await expect(readShellPrefs()).rejects.toThrow();
    expect(studioLogoAllowed()).toBe(false);
  });

  it("Open on: Home is the default, and the save sends the one app's choice alone (AH-1, §4.6.5)", async () => {
    expect(openOnOf(undefined, "/projects")).toBe("home");
    expect(openOnOf(NEVER, "/projects")).toBe("home");
    expect(openOnOf({ openOn: { "/crm": "last" } }, "/projects")).toBe("home");
    expect(openOnOf({ openOn: { "/projects": "last" } }, "/projects")).toBe("last");
    put(SHELL_PREFS_PATH, { ...NEVER, pins: ["/tasks"], openOn: { "/crm": "last" } });
    vi.stubGlobal("fetch", server({ ...NEVER, pins: ["/tasks"], openOn: { "/crm": "last" } }));
    const saved = await saveOpenOn("/projects", "last");
    // The body names this app only. A choice that another tab saved for
    // another app stays, because the server merges the entry.
    expect(fetches).toEqual([{ method: "PUT", body: { openOn: { "/projects": "last" } } }]);
    expect(saved?.openOn).toEqual({ "/crm": "last", "/projects": "last" });
    expect(peek<StoredShell>(SHELL_PREFS_PATH)?.data?.pins).toEqual(["/tasks"]);
    // A layout save never names it, so an older bundle and this one keep it alike.
    expect(bodyFor({ ...NEVER, openOn: { "/projects": "last" } })).not.toHaveProperty("openOn");
  });

  it("Open on: a refused save puts back what the server confirmed, and throws", async () => {
    vi.stubGlobal("fetch", server({ ...NEVER, openOn: null }));
    await readShellPrefs();
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 422 })));
    await expect(saveOpenOn("/projects", "last")).rejects.toThrow();
    expect(peek<StoredShell>(SHELL_PREFS_PATH)?.data?.openOn ?? null).toBeNull();
  });

  it("the read passes the switch to the guide, and a new member resets it", async () => {
    vi.stubGlobal("fetch", server({ ...NEVER, guide: true }));
    await readShellPrefs();
    expect(guideState().phase).toBe("idle");
    expect(__guideRunner.allowed()).toBe(true);
    clearAll();
    expect(__guideRunner.allowed()).toBeNull();
    vi.stubGlobal("fetch", server({ ...NEVER }));
    await readShellPrefs();
    expect(__guideRunner.allowed()).toBe(false);
  });
});
