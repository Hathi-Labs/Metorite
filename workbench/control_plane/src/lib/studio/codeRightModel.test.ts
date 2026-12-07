/**
 * J7-UI fence: the model of the card "Who can write code".
 *
 * Mutation (a): let `checkWriter` accept `org`. "refuses org" turns red.
 * Mutation (b): pass a raw server code to the words. "no words hold a raw code" turns red.
 * Mutation (c) is in `codeRightApi.test.ts`, and (d) and (e) are in `CodeRightCard.test.ts`.
 */
import { describe, expect, it } from "vitest";

import {
  ADD_EMAIL_HINT,
  ADD_GROUP_HINT,
  MAX_HITS,
  FULL_LIST,
  MAX_WRITERS,
  MAX_WRITER_CHARS,
  NOT_A_WRITER,
  NO_GROUP_NAME,
  ORG_WRITER,
  STALE,
  STALE_UNKNOWN,
  TOO_LONG_WRITER,
  TWIN_WRITER,
  checkWriter,
  failureWords,
  groupHint,
  canOpenAgain,
  introLine,
  INTRO_LIST,
  INTRO_OPEN,
  keptListLine,
  nobodyWrites,
  openToEveryone,
  writerHits,
  ifMatchOf,
  lastChangeLine,
  leavesNoControls,
  listAfterAdd,
  listAfterRemove,
  readSetting,
  serverMessageOf,
  switchLabel,
  switchLine,
  whenText,
  writerLabel,
} from "./codeRightModel";

const ok = (raw: string, cur: string[] = []) => {
  const r = checkWriter(raw, cur);
  if (!r.ok) throw new Error(`refused: ${r.message}`);
  return r.writer;
};
const refused = (raw: string, cur: string[] = []) => {
  const r = checkWriter(raw, cur);
  return r.ok ? null : r.message;
};

describe("checkWriter: the one D12 grammar, as the server folds it", () => {
  it("takes an email, trimmed and lower-cased", () => {
    expect(ok("  Ada@Example.COM ")).toBe("ada@example.com");
  });
  it("takes a group, trimmed and lower-cased", () => {
    expect(ok("group:Design")).toBe("group:design");
    expect(ok("  GROUP:  Design Team ")).toBe("group:design team");
  });
  it("refuses an empty text", () => {
    expect(refused("")).toMatch(/Type an email/);
    expect(refused("   ")).toMatch(/Type an email/);
  });
  it("refuses org, in any case", () => {
    expect(refused("org")).toBe(ORG_WRITER);
    expect(refused(" ORG ")).toBe(ORG_WRITER);
  });
  it("refuses a group with no name", () => {
    expect(refused("group:")).toBe(NO_GROUP_NAME);
    expect(refused("group:   ")).toBe(NO_GROUP_NAME);
  });
  it("refuses a text with no @ and no group prefix", () => {
    expect(refused("ada")).toBe(NOT_A_WRITER);
    expect(refused("team:design")).toBe(NOT_A_WRITER);
  });
  it("refuses an email of a bad shape", () => {
    for (const bad of ["@x.io", "ada@", "a@b@c", "a b@x.io", "a@x .io"]) {
      expect(refused(bad), bad).toBe(NOT_A_WRITER);
    }
  });
  it("refuses a writer over 320 characters", () => {
    const long = `${"a".repeat(MAX_WRITER_CHARS)}@x.io`;
    expect(refused(long)).toBe(TOO_LONG_WRITER);
    const edge = `${"a".repeat(MAX_WRITER_CHARS - 5)}@x.io`;
    expect(edge).toHaveLength(MAX_WRITER_CHARS);
    expect(ok(edge)).toBe(edge);
    expect(refused(`group:${"g".repeat(MAX_WRITER_CHARS)}`)).toBe(TOO_LONG_WRITER);
  });
  it("gives the length words to a long text of any shape", () => {
    for (const long of ["a".repeat(MAX_WRITER_CHARS + 1), `${"a".repeat(MAX_WRITER_CHARS)}@`, `a b@${"x".repeat(MAX_WRITER_CHARS)}`]) {
      expect(refused(long), long.slice(0, 12)).toBe(TOO_LONG_WRITER);
    }
    expect(TOO_LONG_WRITER).toBe("A writer is at most 320 characters.");
    expect(refused("a".repeat(MAX_WRITER_CHARS))).toBe(NOT_A_WRITER);
  });
  it("refuses a twin, after the fold", () => {
    expect(refused("ADA@x.io", ["ada@x.io"])).toBe(TWIN_WRITER);
    expect(refused("group:Design", ["group:design"])).toBe(TWIN_WRITER);
  });
  it("refuses an add to a full list, and takes the 200th", () => {
    const list = Array.from({ length: MAX_WRITERS }, (_, i) => `u${i}@x.io`);
    expect(refused("new@x.io", list)).toBe(FULL_LIST);
    expect(ok("new@x.io", list.slice(1))).toBe("new@x.io");
  });
});

describe("the next list", () => {
  it("an add puts the writer last and keeps the rest", () => {
    expect(listAfterAdd(["a@x.io", "group:ops"], "b@x.io")).toEqual(["a@x.io", "group:ops", "b@x.io"]);
  });
  it("an add of a twin changes nothing", () => {
    expect(listAfterAdd(["a@x.io"], "a@x.io")).toEqual(["a@x.io"]);
  });
  it("a remove drops that writer only", () => {
    expect(listAfterRemove(["a@x.io", "group:ops", "b@x.io"], "group:ops")).toEqual(["a@x.io", "b@x.io"]);
  });
  it("a remove of the last writer sends an empty list", () => {
    expect(listAfterRemove(["a@x.io"], "a@x.io")).toEqual([]);
  });
  it("neither changes its input", () => {
    const cur = ["a@x.io"];
    listAfterAdd(cur, "b@x.io");
    listAfterRemove(cur, "a@x.io");
    expect(cur).toEqual(["a@x.io"]);
  });
});

describe("the If-Match token", () => {
  it("is the updated_at of the read, unchanged", () => {
    expect(ifMatchOf({ updated_at: "2026-12-01T10:00:00.123456+00:00" })).toBe("2026-12-01T10:00:00.123456+00:00");
  });
  it("is null for a setting never written, and for no read", () => {
    expect(ifMatchOf({ updated_at: null })).toBeNull();
    expect(ifMatchOf(null)).toBeNull();
  });
});

describe("readSetting", () => {
  const body = { writers: ["a@x.io"], paused: false, paused_at: null, paused_by: null, updated_by: "boss@x.io", updated_at: "2026-12-01T10:00:00+00:00" };
  it("reads the server shape, and `changed` of a write", () => {
    expect(readSetting(body)).toEqual(body);
    expect(readSetting({ ...body, changed: true })?.changed).toBe(true);
  });
  it("answers null for a body of another shape", () => {
    for (const bad of [null, "x", 3, {}, { writers: "a", paused: false }, { writers: [1], paused: false }, { writers: [] }]) {
      expect(readSetting(bad)).toBeNull();
    }
  });
});

describe("the words of each failure", () => {
  const CODES = ["precondition_failed", "setting_unreadable", "bad_body", "bad_subject", "body_too_large", "forbidden", "Traceback", "HTTPException"];
  const statuses = [0, 400, 401, 403, 404, 412, 413, 422, 429, 500, 502, 503, 504];
  it("gives a sentence for each status, read and write", () => {
    for (const s of statuses) {
      for (const op of ["read", "write"] as const) {
        const w = failureWords(s, null, op);
        expect(w.length, `${s}`).toBeGreaterThan(20);
        expect(w).toMatch(/[.]$/);
      }
    }
  });
  it("no words hold a raw code, a stack or a status number", () => {
    // The hostile message is what a server could send. It shows for a 412 and a 422 only,
    // so the raw code of the body is tested through `serverMessageOf`.
    const body = { detail: { code: "precondition_failed", error: "precondition_failed", message: "Another admin changed the list." } };
    expect(serverMessageOf(body)).toBe("Another admin changed the list.");
    for (const s of statuses) {
      const w = failureWords(s, serverMessageOf(body), "write", true);
      for (const code of CODES) expect(w, `${s} ${code}`).not.toContain(code);
      if (s !== 0) expect(w, String(s)).not.toMatch(new RegExp(`\\b${s}\\b`));
    }
  });
  it("a body that holds a code and no message gives no words from the code", () => {
    for (const code of CODES) {
      const body = { detail: { code, error: code } };
      expect(serverMessageOf(body), code).toBeNull();
      for (const s of statuses) expect(failureWords(s, serverMessageOf(body), "write"), `${s} ${code}`).not.toContain(code);
    }
  });
  it("only a 412 and a 422 show the server message", () => {
    for (const s of statuses) {
      const w = failureWords(s, "SERVER SENTENCE.", "write", true);
      expect(w.includes("SERVER SENTENCE."), String(s)).toBe(s === 412 || s === 422);
    }
  });
  it("a 412 with no message still says what happened", () => {
    expect(failureWords(412, null, "write", true)).toBe(STALE);
    expect(failureWords(412, "Another admin changed the list.", "write", true)).toContain("The card now shows the current list.");
  });
  it("a 412 with no current list never says that the list is current", () => {
    for (const message of [null, "Another admin changed the list."]) {
      const w = failureWords(412, message, "write");
      expect(w).toBe(STALE_UNKNOWN);
      expect(w).not.toContain("The card now shows");
      expect(w).toContain("Reload the page");
    }
  });
  it("a 422 with no message names the grammar", () => {
    expect(failureWords(422, null)).toMatch(/email address or group:<slug>/);
  });
  it("a 403 says who may change the list, and a 404 says it is not available", () => {
    expect(failureWords(403, "x")).toMatch(/Ask an admin of your organization/);
    expect(failureWords(404, "x")).toMatch(/not available for your organization/);
  });
  it("a 503 of a read and of a write differ, and the write says nothing changed", () => {
    expect(failureWords(503, null, "read")).not.toBe(failureWords(503, null, "write"));
    expect(failureWords(503, null, "write")).toContain("Nothing changed");
  });
  it("reads a message only from detail.message", () => {
    expect(serverMessageOf({ detail: "plain string" })).toBeNull();
    expect(serverMessageOf({ detail: [{ msg: "x" }] })).toBeNull();
    expect(serverMessageOf({ detail: { message: 5 } })).toBeNull();
    expect(serverMessageOf(null)).toBeNull();
  });
  it("only a 403 and a 404 leave no controls", () => {
    for (const s of statuses) expect(leavesNoControls(s)).toBe(s === 403 || s === 404);
  });
});

describe("the lines of the card", () => {
  it("names the pause, the time and who", () => {
    const line = switchLine({ paused: true, paused_at: "2026-12-01T10:00:00+00:00", paused_by: "boss@x.io" });
    expect(line).toMatch(/^Code is paused since .+ by boss@x\.io\.$/);
    expect(line).toContain("2026");
  });
  it("says code is on while it runs", () => {
    expect(switchLine({ paused: false, paused_at: null, paused_by: null })).toBe("Code is on for the people below.");
  });
  it("labels the switch with the act", () => {
    expect(switchLabel(false)).toBe("Pause code for everyone");
    expect(switchLabel(true)).toBe("Resume code");
  });
  it("names the last change, or none", () => {
    expect(lastChangeLine({ updated_by: "boss@x.io", updated_at: "2026-12-01T10:00:00+00:00" })).toMatch(/^Last changed by boss@x\.io at .+2026.+\.$/);
    expect(lastChangeLine({ updated_by: null, updated_at: null })).toBeNull();
  });
  it("writes a bad time as words", () => {
    expect(whenText("not a time")).toBe("an unknown time");
    expect(whenText(null)).toBe("an unknown time");
  });
  it("shows a group by its slug and a person by email", () => {
    expect(writerLabel("group:design")).toEqual({ kind: "group", name: "design" });
    expect(writerLabel("a@x.io")).toEqual({ kind: "person", name: "a@x.io" });
  });
});


// ── Task 5540: the people-and-group picker, and everyone or named people (D258) ──

describe("the hits of the picker", () => {
  const person = (subject: string, displayName = "") => ({ subject, displayName, kind: "person" as const });
  const group = (slug: string, memberCount?: number) =>
    ({ subject: `group:${slug}`, displayName: slug.toUpperCase(), kind: "group" as const, memberCount });

  it("shows a person by name with the email, and a group by name with its count", () => {
    expect(writerHits([person("Ana@X.io", "Ana"), group("design", 3)], "a", [])).toEqual([
      { id: "ana@x.io", name: "Ana", hint: "ana@x.io" },
      { id: "group:design", name: "DESIGN", hint: "Group, 3 members" },
    ]);
    expect(groupHint({ memberCount: 1 })).toBe("Group, 1 member");
    expect(groupHint({})).toBe("Group");
    // A person with no name shows the email as the name.
    expect(writerHits([person("bo@x.io")], "", [])[0].name).toBe("bo@x.io");
  });

  it("drops each writer on the list and each twin", () => {
    const hits = writerHits([person("ana@x.io"), person("ANA@x.io"), group("design"), person("bo@x.io")], "", ["ana@x.io", "group:design"]);
    expect(hits.map((h) => h.id)).toEqual(["bo@x.io"]);
  });

  it("adds a typed email or group that the directory does not hold, once", () => {
    expect(writerHits([], " New@X.io ", [])).toEqual([{ id: "new@x.io", name: "new@x.io", hint: ADD_EMAIL_HINT }]);
    expect(writerHits([], "group:ops", [])).toEqual([{ id: "group:ops", name: "group:ops", hint: ADD_GROUP_HINT }]);
    // The directory holds it: no second row.
    expect(writerHits([person("new@x.io", "New")], "new@x.io", [])).toHaveLength(1);
    // Not a writer, or on the list already: no typed row.
    expect(writerHits([], "ne", [])).toEqual([]);
    expect(writerHits([], "org", [])).toEqual([]);
    expect(writerHits([], "new@x.io", ["new@x.io"])).toEqual([]);
  });

  it("keeps the groups reachable when many people match", () => {
    const people = (n: number) => Array.from({ length: n }, (_, i) => person(`p${i}@x.io`));
    const groups = (n: number) => Array.from({ length: n }, (_, i) => group(`g${i}`, 2));
    const kinds = (hits: { id: string }[]) => [hits.filter((h) => !h.id.startsWith("group:")).length,
      hits.filter((h) => h.id.startsWith("group:")).length];
    expect(kinds(writerHits([...people(24), ...groups(3)], "", []))).toEqual([17, 3]);
    expect(kinds(writerHits([...people(30), ...groups(30)], "", []))).toEqual([10, 10]);
    expect(kinds(writerHits([...people(2), ...groups(30)], "", []))).toEqual([2, 18]);
    expect(kinds(writerHits(groups(5), "", []))).toEqual([0, 5]);
  });

  it("shows at most MAX_HITS hits of the directory", () => {
    const many = Array.from({ length: 50 }, (_, i) => person(`p${i}@x.io`));
    expect(writerHits(many, "", [])).toHaveLength(MAX_HITS);
  });
});

describe("everyone, or named people (D258)", () => {
  it("reads restricted only as a boolean, and never makes one up", () => {
    const base = { writers: [], paused: false };
    expect(readSetting({ ...base, restricted: true })?.restricted).toBe(true);
    expect(readSetting({ ...base, restricted: false })?.restricted).toBe(false);
    expect(readSetting(base)).not.toHaveProperty("restricted");
    expect(readSetting({ ...base, restricted: "yes" })).not.toHaveProperty("restricted");
    // The key of the withdrawn admins default is not read.
    expect(readSetting({ ...base, admins_default: true })).not.toHaveProperty("admins_default");
  });

  it("opens to everyone only for restricted false, and offers Allow everyone only for true", () => {
    expect(openToEveryone({ restricted: false })).toBe(true);
    expect(openToEveryone({ restricted: true })).toBe(false);
    expect(openToEveryone({})).toBe(false);
    expect(canOpenAgain({ restricted: true })).toBe(true);
    expect(canOpenAgain({ restricted: false })).toBe(false);
    expect(canOpenAgain({})).toBe(false);
  });

  it("nobody writes only when the list decides and it is empty", () => {
    expect(nobodyWrites({ writers: [] })).toBe(true);
    expect(nobodyWrites({ writers: [], restricted: true })).toBe(true);
    expect(nobodyWrites({ writers: [], restricted: false })).toBe(false);
    expect(nobodyWrites({ writers: ["a@x.io"] })).toBe(false);
  });

  it("the intro and the switch line are true in each state", () => {
    const at = { paused: false, paused_at: null, paused_by: null };
    expect(introLine(null)).toBe(INTRO_LIST);
    expect(introLine({})).toBe(INTRO_LIST);
    expect(introLine({ restricted: true })).toBe(INTRO_LIST);
    expect(introLine({ restricted: false })).toBe(INTRO_OPEN);
    expect(switchLine({ ...at, writers: [], restricted: false })).toBe("Code is on for everyone who can use AI Studio.");
    expect(switchLine({ ...at, writers: ["a@x.io"], restricted: false })).toBe("Code is on for everyone who can use AI Studio.");
    expect(switchLine({ ...at, writers: ["a@x.io"], restricted: true })).toBe("Code is on for the people below.");
    expect(switchLine({ ...at, writers: ["a@x.io"] })).toBe("Code is on for the people below.");
    for (const restricted of [true, undefined]) {
      expect(switchLine({ ...at, writers: [], restricted })).toBe("Code is off for every member, because the list is empty.");
    }
    expect(switchLine({ paused: true, paused_at: null, paused_by: "b@x.io", writers: [], restricted: false }))
      .toMatch(/^Code is paused since/);
  });

  it("names a kept list only in the open state", () => {
    expect(keptListLine({ writers: ["a@x.io"], restricted: false })).toContain("1 named person or group");
    expect(keptListLine({ writers: ["a@x.io", "b@x.io"], restricted: false })).toContain("2 named people and groups");
    expect(keptListLine({ writers: [], restricted: false })).toBeNull();
    expect(keptListLine({ writers: ["a@x.io"], restricted: true })).toBeNull();
    expect(keptListLine({ writers: ["a@x.io"] })).toBeNull();
  });
});
