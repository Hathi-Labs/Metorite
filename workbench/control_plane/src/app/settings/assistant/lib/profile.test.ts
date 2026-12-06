// The Assistant pane's pure rules (WS-63 PZ-7).
import { afterEach, describe, expect, it, vi } from "vitest";
import { clearAll, peek, put, read, subscribe } from "@/lib/dataCache";
import {
  CAPS,
  LANGUAGES,
  concernsGate,
  factCount,
  addLanguage,
  focusAfterRemove,
  pickLanguageButton,
  languageName,
  languagesToAdd,
  moveLanguage,
  removeLanguage,
  styleLanguages,
  EMPTY_PROFILE,
  ProfileError,
  chatHref,
  DELETE_ONE_BODY,
  deleteAllBody,
  deleteAllSummaries,
  deleteSummary,
  fetchSummaries,
  saveKeepSummaries,
  saveVoiceLanguage,
  voiceLanguage,
  VOICE_LANGUAGES,
  VOICE_LANGUAGE_LABELS,
  fetchProfileAndGate,
  summaryCount,
  summaryGate,
  errorText,
  exportPath,
  fetchBlock,
  fetchExport,
  fetchProfile,
  forgetAll,
  mergeAddress,
  mergeStyle,
  nearCap,
  normalize,
  resetArea,
  resetInterview,
  startInterview,
  saveAddress,
  saveLearning,
  shortDate,
  sourceLabel,
} from "./profile";

describe("mergeAddress", () => {
  it("keeps the keys the edit does not touch", () => {
    expect(mergeAddress({ name: "Vijay", formality: "casual" }, { greeting: "warm" })).toEqual({
      name: "Vijay",
      formality: "casual",
      greeting: "warm",
    });
  });
  it("drops a cleared key, never sending an empty string or null", () => {
    const out = mergeAddress({ name: "Vijay", greeting: "warm" }, { name: "  ", greeting: null });
    expect(out).toEqual({});
    expect(JSON.stringify(out)).not.toContain('""');
    expect(JSON.stringify(out)).not.toContain("null");
  });
  it("trims a name", () => {
    expect(mergeAddress({}, { name: " Vi " })).toEqual({ name: "Vi" });
  });
});

describe("mergeStyle", () => {
  it("keeps notes when the length changes", () => {
    expect(mergeStyle({ notes: ["Answer first"], language: "en" }, { length: "short" })).toEqual({
      notes: ["Answer first"],
      language: "en",
      length: "short",
    });
  });
  it("drops an emptied notes list and a cleared language", () => {
    expect(mergeStyle({ notes: ["a"], language: "en", length: "short" }, { notes: [], language: "" })).toEqual({
      length: "short",
    });
  });
});

describe("mergeStyle language_fixed", () => {
  it("keeps the mark when the language changes", () => {
    expect(mergeStyle({ language: "en", language_fixed: true }, { language: "hi" })).toEqual({
      language: "hi",
      languages: ["hi"],
      language_fixed: true,
    });
  });
  it("moves the mark to the new first language of a reorder (PZ-52)", () => {
    const fixed = { language: "en", languages: ["en", "hi"], language_fixed: true };
    expect(mergeStyle(fixed, { languages: ["hi", "en"] })).toEqual({
      language: "hi",
      languages: ["hi", "en"],
      language_fixed: true,
    });
  });
  it("drops the mark when the list is emptied (PZ-52)", () => {
    const fixed = { language: "en", languages: ["en"], language_fixed: true, length: "short" as const };
    expect(mergeStyle(fixed, { languages: [] })).toEqual({ length: "short" });
  });
  it("drops the mark when the language is cleared", () => {
    expect(mergeStyle({ language: "en", language_fixed: true, length: "short" }, { language: "" })).toEqual({
      length: "short",
    });
  });
});

describe("errorText", () => {
  it("reads a pydantic array", () => {
    expect(errorText([{ msg: "Value error, fact too long" }, { msg: "bad kind" }], 422)).toBe(
      "fact too long bad kind",
    );
  });
  it("reads a string detail", () => {
    expect(errorText("at most 40 facts", 422)).toBe("at most 40 facts");
  });
  it("words 404, 503 and the unknown case", () => {
    expect(errorText(undefined, 404)).toMatch(/gone/);
    expect(errorText("unavailable", 503)).toMatch(/not available/);
    expect(errorText(undefined, 500)).toMatch(/did not save/);
  });
});

describe("small helpers", () => {
  it("nearCap warns at 80%", () => {
    expect(nearCap(31, 40)).toBe(false);
    expect(nearCap(32, 40)).toBe(true);
  });
  it("shortDate and sourceLabel", () => {
    expect(shortDate("2026-10-23T11:00:00Z")).toBe("2026-10-23");
    expect(shortDate(undefined)).toBe("");
    expect(sourceLabel("chat")).toBe("Learned in chat");
    expect(sourceLabel(undefined)).toBe("");
  });
});

describe("fetch helpers", () => {
  afterEach(() => vi.unstubAllGlobals());
  const stub = (res: () => Response) => {
    const f = vi.fn(async (_u: string, _i?: RequestInit) => res());
    vi.stubGlobal("fetch", f);
    return f;
  };

  it("the learning switch sends {key:'learning'}", async () => {
    const f = stub(() => new Response(JSON.stringify({ v: 1, learning: false }), { status: 200 }));
    const p = await saveLearning(false);
    expect(p.learning).toBe(false);
    expect(f.mock.calls[0][0]).toBe("/api/auth/me/assistant-profile");
    expect(f.mock.calls[0][1]?.method).toBe("PUT");
    expect(JSON.parse(String(f.mock.calls[0][1]?.body))).toEqual({ key: "learning", value: false });
  });
  it("an address save sends the whole sub-object under its key", async () => {
    const f = stub(() => new Response("{}", { status: 200 }));
    await saveAddress({ name: "V" });
    expect(JSON.parse(String(f.mock.calls[0][1]?.body))).toEqual({ key: "address", value: { name: "V" } });
  });
  it("a 503 on load throws, never the empty profile", async () => {
    stub(() => new Response(JSON.stringify({ detail: "unavailable" }), { status: 503 }));
    await expect(fetchProfile()).rejects.toBeInstanceOf(ProfileError);
  });
  it("a network failure throws", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("x"); }));
    await expect(fetchProfile()).rejects.toBeInstanceOf(ProfileError);
  });
  it("a 422 carries the gateway message", async () => {
    stub(() => new Response(JSON.stringify({ detail: [{ msg: "Value error, name too long" }] }), { status: 422 }));
    await expect(saveAddress({ name: "x" })).rejects.toThrow("name too long");
  });
  it("forget everything sends DELETE and returns the empty profile", async () => {
    const f = stub(() => new Response(null, { status: 204 }));
    expect(await forgetAll()).toEqual(EMPTY_PROFILE);
    expect(f.mock.calls[0][1]?.method).toBe("DELETE");
  });
});

// PZ-9: the download. Mutation: drop the `?format=text`, and the text case
// fails. Make a failed export resolve, and the 503 case fails.
describe("fetchExport", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("asks the proxy for each format and names no member", () => {
    expect(exportPath("json")).toBe("/api/auth/me/assistant-profile/export");
    expect(exportPath("text")).toBe("/api/auth/me/assistant-profile/export?format=text");
  });

  it("keeps the bytes and takes the server's file name", async () => {
    const seen: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      seen.push(url);
      return new Response("Your assistant profile\n", {
        status: 200,
        headers: { "Content-Disposition": 'attachment; filename="assistant-profile.txt"' },
      });
    }));
    const file = await fetchExport("text");
    expect(seen).toEqual(["/api/auth/me/assistant-profile/export?format=text"]);
    expect(file.filename).toBe("assistant-profile.txt");
    expect(await file.body.text()).toBe("Your assistant profile\n");
  });

  it("falls back to its own name when the header is missing", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 200 })));
    expect((await fetchExport("json")).filename).toBe("assistant-profile.json");
  });

  it("throws a ProfileError on a failed export, never an empty file", async () => {
    vi.stubGlobal("fetch", vi.fn(async () =>
      new Response(JSON.stringify({ detail: "unavailable" }), { status: 503 })));
    await expect(fetchExport("json")).rejects.toBeInstanceOf(ProfileError);
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("offline"); }));
    await expect(fetchExport("text")).rejects.toMatchObject({ status: 0 });
  });
});

describe("the interview (PZ-27)", () => {
  afterEach(() => vi.unstubAllGlobals());
  it("normalize keeps the interview and a fact's area", () => {
    const p = normalize({
      interview: {
        started_at: "2026-10-25T08:00:00Z",
        areas: { role: { state: "answered", at: "2026-10-25T08:01:00Z" }, goals: { state: "skipped" } },
      },
      facts: [{ id: "f1", text: "x", kind: "work", area: "role" }],
    });
    expect(p.interview?.started_at).toBe("2026-10-25T08:00:00Z");
    expect(p.interview?.areas.role).toEqual({ state: "answered", at: "2026-10-25T08:01:00Z" });
    expect(p.interview?.areas.goals?.state).toBe("skipped");
    expect(p.facts[0].area).toBe("role");
  });

  it("normalize drops an unknown area, an unknown state and an unknown fact area", () => {
    const p = normalize({
      interview: {
        areas: { role: { state: "maybe" }, bogus: { state: "answered" }, people: { state: "never" } },
      } as never,
      facts: [{ id: "f1", text: "x", kind: "work", area: "bogus" } as never],
    });
    expect(Object.keys(p.interview?.areas ?? {})).toEqual(["people"]);
    expect(p.facts[0]).not.toHaveProperty("area");
  });

  it("a profile with no interview has no interview key", () => {
    expect(normalize({})).not.toHaveProperty("interview");
    expect(EMPTY_PROFILE).not.toHaveProperty("interview");
  });

  it("startInterview, resetArea and resetInterview call their routes", async () => {
    const calls: { url: string; method?: string; body?: unknown }[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url, method: init?.method, body: init?.body });
      return new Response(null, { status: 204 });
    }));
    await startInterview();
    await resetArea("good_day");
    await resetInterview();
    expect(calls).toEqual([
      { url: "/api/auth/me/assistant-profile/interview", method: "POST", body: undefined },
      { url: "/api/auth/me/assistant-profile/interview/good_day", method: "DELETE", body: undefined },
      { url: "/api/auth/me/assistant-profile/interview", method: "DELETE", body: undefined },
    ]);
  });
});

// PZ-20a: "Read as text". Mutation: let a 503 resolve with "", and the 503
// case fails. Drop the shape check, and the bad-shape case fails.
describe("fetchBlock", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("asks the proxy with no query and returns the text as sent", async () => {
    const seen: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      seen.push(url);
      return new Response(JSON.stringify({ enabled: true, text: "## About line" }), { status: 200 });
    }));
    expect(await fetchBlock()).toEqual({ enabled: true, text: "## About line" });
    expect(seen).toEqual(["/api/auth/me/assistant-profile/block"]);
  });

  it("passes an off org through", async () => {
    vi.stubGlobal("fetch", vi.fn(async () =>
      new Response(JSON.stringify({ enabled: false, text: "" }), { status: 200 })));
    expect(await fetchBlock()).toEqual({ enabled: false, text: "" });
  });

  it("throws a ProfileError on a 503, never an empty text", async () => {
    vi.stubGlobal("fetch", vi.fn(async () =>
      new Response(JSON.stringify({ detail: "unavailable" }), { status: 503 })));
    await expect(fetchBlock()).rejects.toBeInstanceOf(ProfileError);
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("offline"); }));
    await expect(fetchBlock()).rejects.toMatchObject({ status: 0 });
  });

  it("throws on a body of the wrong shape", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ text: 1 }), { status: 200 })));
    await expect(fetchBlock()).rejects.toBeInstanceOf(ProfileError);
    vi.stubGlobal("fetch", vi.fn(async () => new Response("not json", { status: 200 })));
    await expect(fetchBlock()).rejects.toBeInstanceOf(ProfileError);
  });
});

describe("Voice input language (VLANG-1)", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("holds the closed list, and a plain label for each value", () => {
    expect([...VOICE_LANGUAGES]).toEqual([
      "auto", "en-IN", "hi-IN", "hinglish", "ta-IN", "te-IN", "bn-IN", "mr-IN", "kn-IN", "ml-IN", "gu-IN", "pa-IN",
    ]);
    expect(Object.keys(VOICE_LANGUAGE_LABELS).sort()).toEqual([...VOICE_LANGUAGES].sort());
    expect(VOICE_LANGUAGE_LABELS.auto).toBe("Auto: detect it for me");
    expect(VOICE_LANGUAGE_LABELS["hi-IN"]).toBe("Hindi (हिंदी)");
    expect(VOICE_LANGUAGE_LABELS.hinglish).toBe("Hinglish (Hindi in English letters)");
  });

  it("reads the value, and a missing or unknown value is auto", () => {
    expect(voiceLanguage({ apps: { chat: { voice_language: "hi-IN" } } })).toBe("hi-IN");
    expect(voiceLanguage({ apps: { chat: { voice_language: "fr-FR" } } })).toBe("auto");
    expect(voiceLanguage({ apps: { chat: { summaries: true } } })).toBe("auto");
    expect(voiceLanguage(null)).toBe("auto");
  });

  it("writes the value through the apps key, and nothing else", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 200 })));
    await saveVoiceLanguage("hinglish");
    const calls = vi.mocked(fetch).mock.calls as unknown as [string, RequestInit][];
    expect(calls[0][0]).toBe("/api/auth/me/assistant-profile");
    expect(calls[0][1].method).toBe("PUT");
    expect(JSON.parse(String(calls[0][1].body))).toEqual({
      key: "apps",
      value: { chat: { voice_language: "hinglish" } },
    });
  });
});

describe("Recent chats (PZ-35)", () => {
  afterEach(() => vi.unstubAllGlobals());
  const reply = (status: number, body?: unknown) =>
    vi.fn(async () => new Response(body === undefined ? null : JSON.stringify(body), { status }));

  it("reads the gate: the flag of the org, and the switch of the member (on by default)", () => {
    expect(summaryGate({ summaries_enabled: true, apps: { chat: { summaries: false } } })).toEqual({
      enabled: true,
      keep: false,
    });
    expect(summaryGate({ summaries_enabled: true, apps: { brief: { enabled: true } } })).toEqual({
      enabled: true,
      keep: true,
    });
    expect(summaryGate({ enabled: true })).toEqual({ enabled: false, keep: true });
    expect(summaryGate(null)).toEqual({ enabled: false, keep: true });
  });

  it("lists, and a fault throws, never an empty list", async () => {
    const page = { summaries: [{ id: "s1", title: "Q3", date: null, text: "t", follow_ups: [] }], more: false };
    vi.stubGlobal("fetch", reply(200, page));
    expect(await fetchSummaries()).toEqual(page);
    expect(vi.mocked(fetch).mock.calls[0][0]).toBe("/api/auth/me/assistant-profile/summaries");
    vi.stubGlobal("fetch", reply(503, { detail: "unavailable" }));
    await expect(fetchSummaries()).rejects.toBeInstanceOf(ProfileError);
    vi.stubGlobal("fetch", reply(200, { nope: 1 }));
    await expect(fetchSummaries()).rejects.toBeInstanceOf(ProfileError);
  });

  it("deletes one, deletes all, and writes the switch through the apps key", async () => {
    vi.stubGlobal("fetch", reply(204));
    await deleteSummary("a b");
    await deleteAllSummaries();
    await saveKeepSummaries(false);
    const calls = vi.mocked(fetch).mock.calls as unknown as [string, RequestInit][];
    expect(calls[0][0]).toBe("/api/auth/me/assistant-profile/summaries/a%20b");
    expect(calls[0][1].method).toBe("DELETE");
    expect(calls[1][0]).toBe("/api/auth/me/assistant-profile/summaries");
    expect(calls[1][1].method).toBe("DELETE");
    expect(calls[2][1].method).toBe("PUT");
    expect(JSON.parse(String(calls[2][1].body))).toEqual({ key: "apps", value: { chat: { summaries: false } } });
  });

  it("links to the chat and counts for the confirm", () => {
    expect(chatHref("s 1")).toBe("/chat?do=open-chat&fill.session=s%201");
    expect(summaryCount({ summaries: [], more: false })).toBe("0");
    const one = { id: "s1", title: "", date: null, text: "", follow_ups: [] };
    expect(summaryCount({ summaries: [one, one], more: false })).toBe("2");
    expect(summaryCount({ summaries: [one, one], more: true })).toBe("2 or more");
    expect(deleteAllBody({ summaries: [one, one], more: false })).toContain("This deletes all 2 chat summaries.");
    expect(deleteAllBody({ summaries: [one], more: false })).toContain(
      "If you keep chatting, new summaries can appear. To stop them, turn off Keep chat summaries. You cannot undo this.",
    );
    expect(DELETE_ONE_BODY).toBe("If you keep chatting in this chat, a new one can appear. You cannot undo this.");
    expect(deleteAllBody({ summaries: [one, one], more: true })).toContain("This deletes all 2 or more chat summaries.");
  });
});

describe("languages I speak (PZ-52, PZ-53)", () => {
  it("keeps the nine languages of the picker, and a cap of six", () => {
    expect(Object.keys(LANGUAGES)).toHaveLength(9);
    expect(CAPS.languages).toBe(6);
  });
  it("sets language to the first tag when the list changes", () => {
    expect(mergeStyle({ length: "short" }, { languages: ["hi", "en"] })).toEqual({
      length: "short",
      language: "hi",
      languages: ["hi", "en"],
    });
  });
  it("clears both keys with an empty list", () => {
    expect(mergeStyle({ language: "en", languages: ["en", "hi"], length: "short" }, { languages: [] })).toEqual({
      length: "short",
    });
  });
  it("a lone language replaces the list", () => {
    expect(mergeStyle({ language: "en", languages: ["en", "hi"] }, { language: "kn" })).toEqual({
      language: "kn",
      languages: ["kn"],
    });
    expect(mergeStyle({ language: "en", languages: ["en", "hi"] }, { language: "" })).toEqual({});
  });
  it("keeps the pair when only the length changes", () => {
    expect(mergeStyle({ language: "en", languages: ["en", "hi"] }, { length: "short" })).toEqual({
      length: "short",
      language: "en",
      languages: ["en", "hi"],
    });
  });
  it("reads an old style as a list of one", () => {
    expect(styleLanguages({ language: "kn" })).toEqual(["kn"]);
    expect(styleLanguages({ language: "kn", languages: ["kn", "en"] })).toEqual(["kn", "en"]);
    expect(styleLanguages({})).toEqual([]);
  });
  it("names a tag, and shows an unknown tag bare", () => {
    expect(languageName("kn")).toBe("Kannada");
    expect(languageName("or-IN")).toBe("or-IN");
  });
  it("moves one row and leaves the input alone", () => {
    const list = ["en", "hi", "kn"];
    expect(moveLanguage(list, 2, 0)).toEqual(["kn", "en", "hi"]);
    expect(moveLanguage(list, 0, 1)).toEqual(["hi", "en", "kn"]);
    expect(moveLanguage(list, 0, 3)).toEqual(list);
    expect(moveLanguage(list, 1, 1)).toEqual(list);
    expect(list).toEqual(["en", "hi", "kn"]);
  });
  it("adds only a known language, once, up to the cap", () => {
    expect(addLanguage(["en"], "hi")).toEqual(["en", "hi"]);
    expect(addLanguage(["en"], "en")).toEqual(["en"]);
    expect(addLanguage(["en"], "xx")).toEqual(["en"]);
    const six = ["en", "hi", "kn", "ta", "te", "mr"];
    expect(addLanguage(six, "bn")).toEqual(six);
  });
  it("removes one row", () => {
    expect(removeLanguage(["en", "hi", "kn"], 1)).toEqual(["en", "kn"]);
  });
  it("offers the languages that the list lacks, in picker order", () => {
    expect(languagesToAdd(["hi", "en"])).toEqual(["kn", "ta", "te", "mr", "bn", "gu", "ml"]);
    expect(languagesToAdd(Object.keys(LANGUAGES))).toEqual([]);
  });
});

describe("the focus after a change of the language list (PZ-53)", () => {
  const button = (tag: string, act: string, disabled = false) => ({ dataset: { tag, act }, disabled });
  const rows = [
    button("en", "up", true), button("en", "down"), button("en", "remove"),
    button("hi", "up"), button("hi", "down", true), button("hi", "remove"),
  ];

  it("wants the removed row (a failed save), then the next row, else the one before", () => {
    expect(focusAfterRemove(["en", "hi", "kn"], 1).map((w) => w.tag)).toEqual(["hi", "kn"]);
    expect(focusAfterRemove(["en", "hi"], 1)).toEqual([
      { tag: "hi", act: "remove" },
      { tag: "en", act: "remove" },
    ]);
    expect(focusAfterRemove(["en"], 0).map((w) => w.tag)).toEqual(["en"]);
  });

  it("takes the wanted button of the first wanted row that the list holds", () => {
    expect(pickLanguageButton(rows, [{ tag: "hi", act: "up" }])).toBe(rows[3]);
    expect(pickLanguageButton(rows, [{ tag: "kn", act: "remove" }, { tag: "en", act: "remove" }])).toBe(rows[2]);
  });

  it("takes another button of the row when the wanted one is disabled", () => {
    expect(pickLanguageButton(rows, [{ tag: "en", act: "up" }])).toBe(rows[1]);
  });

  it("answers null when the list holds no wanted row", () => {
    expect(pickLanguageButton(rows, [{ tag: "ta", act: "up" }])).toBeNull();
    expect(pickLanguageButton([], focusAfterRemove(["en"], 0))).toBeNull();
  });
});

describe("the concerns (PZ-55)", () => {
  it("normalize moves a concern out of the facts, in stored order", () => {
    const p = normalize({
      facts: [
        { id: "f1", text: "I work in Pune", kind: "work" },
        { id: "fc1", text: "Overdue invoices", kind: "concern", source: "chat" } as never,
        { id: "f2", text: "Tea, no sugar", kind: "preference" },
        { id: "fc2", text: "The Acme launch", kind: "concern" } as never,
      ],
    });
    expect(p.facts.map((f) => f.id)).toEqual(["f1", "f2"]);
    expect(p.concerns.map((c) => c.id)).toEqual(["fc1", "fc2"]);
    expect(factCount(p)).toBe(4);
    expect(normalize({}).concerns).toEqual([]);
    expect(EMPTY_PROFILE.concerns).toEqual([]);
  });

  it("the gate is on only for a true concerns_enabled", () => {
    expect(concernsGate({ concerns_enabled: true })).toBe(true);
    for (const raw of [null, {}, { concerns_enabled: "true" }, { concerns_enabled: false }]) {
      expect(concernsGate(raw)).toBe(false);
    }
  });
});
