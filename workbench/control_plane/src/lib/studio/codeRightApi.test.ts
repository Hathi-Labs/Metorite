/**
 * J7-UI fence: the client of the code setting routes.
 *
 * Mutation (c): drop the `If-Match` header of `saveCodeWriters`. "sends If-Match" turns red.
 * Mutation: change a path or a verb and the matching test turns red.
 */
import { afterEach, describe, expect, it, vi } from "vitest";
import { readFileSync } from "node:fs";

import { pauseCode, readCodeSetting, resumeCode, saveCodeWriters } from "./codeRightApi";
import { STALE, STALE_UNKNOWN, type CodeSetting } from "./codeRightModel";

afterEach(() => vi.unstubAllGlobals());

const SETTING: CodeSetting = {
  writers: ["a@x.io"], paused: false, paused_at: null, paused_by: null,
  updated_by: "boss@x.io", updated_at: "2026-12-01T10:00:00.5+00:00",
};
function answer(status: number, body: unknown) {
  const f = vi.fn(async (...args: [string, RequestInit?]) => new Response(JSON.stringify(body), { status }));
  vi.stubGlobal("fetch", f);
  return f;
}
const headers = (f: ReturnType<typeof answer>) => (f.mock.calls[0][1]?.headers ?? {}) as Record<string, string>;

describe("the code setting client", () => {
  it("reads by GET", async () => {
    const f = answer(200, SETTING);
    const r = await readCodeSetting();
    expect(f.mock.calls[0][0]).toBe("/api/studio/settings/code");
    expect(f.mock.calls[0][1]?.method).toBeUndefined();
    expect(r).toEqual({ ok: true, data: SETTING });
  });
  it("saves by PUT with the list and sends If-Match of the last read", async () => {
    const f = answer(200, { ...SETTING, writers: ["a@x.io", "b@x.io"], changed: true });
    const r = await saveCodeWriters(["a@x.io", "b@x.io"], SETTING);
    expect(f.mock.calls[0][0]).toBe("/api/studio/settings/code");
    expect(f.mock.calls[0][1]?.method).toBe("PUT");
    expect(JSON.parse(String(f.mock.calls[0][1]?.body))).toEqual({ writers: ["a@x.io", "b@x.io"] });
    expect(headers(f)["If-Match"]).toBe("2026-12-01T10:00:00.5+00:00");
    expect(r.ok && r.data.changed).toBe(true);
  });
  it("sends no If-Match for a setting that was never written", async () => {
    const f = answer(200, SETTING);
    await saveCodeWriters([], { ...SETTING, updated_at: null });
    expect(Object.keys(headers(f))).not.toContain("If-Match");
  });
  it("sends no org and no member, only the writers", async () => {
    const f = answer(200, SETTING);
    await saveCodeWriters(["a@x.io"], SETTING);
    expect(Object.keys(JSON.parse(String(f.mock.calls[0][1]?.body)))).toEqual(["writers"]);
  });
  it("sends admins_default only when the caller gives it (task 5540)", async () => {
    const f = answer(200, SETTING);
    await saveCodeWriters(["a@x.io"], SETTING, { adminsDefault: false });
    expect(JSON.parse(String(f.mock.calls[0][1]?.body))).toEqual({ writers: ["a@x.io"], admins_default: false });
    expect(headers(f)["If-Match"]).toBe("2026-12-01T10:00:00.5+00:00");
  });
  it("pauses and resumes by POST, with no body", async () => {
    let f = answer(200, { ...SETTING, paused: true, changed: true });
    await pauseCode();
    expect(f.mock.calls[0][0]).toBe("/api/studio/settings/code/pause");
    expect(f.mock.calls[0][1]?.method).toBe("POST");
    expect(f.mock.calls[0][1]?.body).toBeUndefined();
    f = answer(200, { ...SETTING, changed: true });
    await resumeCode();
    expect(f.mock.calls[0][0]).toBe("/api/studio/settings/code/resume");
    expect(f.mock.calls[0][1]?.method).toBe("POST");
  });
  it("never asks the member route", () => {
    const src = readFileSync(new URL("./codeRightApi.ts", import.meta.url), "utf8");
    expect(src).not.toMatch(/fetch\([^)]*mine/);
    expect(src).not.toMatch(/`\$\{PATH\}\/mine`/);
  });
  it("a 412 answers the words and the current setting", async () => {
    const current = { ...SETTING, writers: ["z@x.io"] };
    answer(412, { detail: { code: "precondition_failed", message: "Another admin changed the list.", current } });
    const r = await saveCodeWriters([], SETTING);
    expect(r.ok).toBe(false);
    if (r.ok) return;
    expect(r.status).toBe(412);
    expect(r.current?.writers).toEqual(["z@x.io"]);
    expect(r.words).toContain("Another admin changed the list.");
    expect(r.words).not.toContain("precondition_failed");
  });
  it("a 412 with no readable current reads the setting once more and gives that list", async () => {
    const now = { ...SETTING, writers: ["z@x.io"] };
    const f = vi.fn(async (...args: [string, RequestInit?]) =>
      args[1]?.method === "PUT"
        ? new Response(JSON.stringify({ detail: { code: "precondition_failed", current: "x" } }), { status: 412 })
        : new Response(JSON.stringify(now), { status: 200 }));
    vi.stubGlobal("fetch", f);
    const r = await saveCodeWriters([], SETTING);
    expect(f.mock.calls).toHaveLength(2);
    expect(f.mock.calls[1][0]).toBe("/api/studio/settings/code");
    expect(f.mock.calls[1][1]?.method).toBeUndefined();
    expect(r).toEqual({ ok: false, status: 412, words: STALE, current: now });
  });
  it("a 412 with no current and a re-read that fails never says that the list is current", async () => {
    for (const reread of [() => new Response("{}", { status: 503 }), () => new Response("not json", { status: 200 })]) {
      const f = vi.fn(async (...args: [string, RequestInit?]) =>
        args[1]?.method === "PUT"
          ? new Response(JSON.stringify({ detail: { code: "precondition_failed", message: "Changed." } }), { status: 412 })
          : reread());
      vi.stubGlobal("fetch", f);
      const r = await saveCodeWriters([], SETTING);
      expect(f.mock.calls).toHaveLength(2);
      expect(r).toEqual({ ok: false, status: 412, words: STALE_UNKNOWN });
    }
  });
  it("a 412 with a readable current reads nothing more", async () => {
    const f = answer(412, { detail: { code: "precondition_failed", current: SETTING } });
    await saveCodeWriters([], SETTING);
    expect(f.mock.calls).toHaveLength(1);
  });
  it("a 422 shows the server message and no code", async () => {
    answer(422, { detail: { code: "bad_subject", message: "The code right names a group:<slug> or an email address, never org." } });
    const r = await saveCodeWriters(["org"], SETTING);
    expect(!r.ok && r.words).toBe("The code right names a group:<slug> or an email address, never org.");
  });
  it("a 403, a 404 and a 503 give plain words, whatever the body holds", async () => {
    for (const [status, code] of [[403, "forbidden"], [404, "not_found"], [503, "setting_unreadable"]] as const) {
      answer(status, { detail: { code, message: `RAW ${code}` } });
      const r = await readCodeSetting();
      expect(r.ok).toBe(false);
      if (!r.ok) {
        expect(r.status).toBe(status);
        expect(r.words).not.toContain(code);
        expect(r.words).not.toContain("RAW");
      }
    }
  });
  it("answers a value on a network miss", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("x"); }));
    const r = await readCodeSetting();
    expect(r).toMatchObject({ ok: false, status: 0 });
    expect(!r.ok && r.words).toMatch(/did not answer/);
  });
  it("a 200 with a body of another shape is a failure, never an empty list", async () => {
    answer(200, { nonsense: true });
    const r = await readCodeSetting();
    expect(r.ok).toBe(false);
  });
});
