/**
 * J6b-2 fence: the consent helper reads the route, draws each key of the answer, and runs the
 * 409 loop (`installConsent.ts`).
 *
 * Mutation 1: send no `consent_hash` in the POST. "sends the hash of the answer on screen" turns red.
 * Mutation 4 (STU-CF-1a): send no `version` or no `files_sha256`. "sends the version and the files
 * hash of the answer on screen" turns red.
 * Mutation 2: drop the re-read on a 409. "reads the consent again on a 409" turns red.
 * Mutation 5 (STU-CF-1a P2-1): read a 409 `version_changed` as an error. "reads the terms again on a
 * 409 version_changed" turns red.
 * Mutation 3: map the keys through a fixed list in `sectionsOf`. "draws a key that it does not know" turns red.
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { describe, expect, it, vi } from "vitest";

import {
  type ConsentAnswer, type InstallView, actionOf, createInstallFlow, getConsent, humanKey, installPackage,
  linesOf, parseConsent, sectionsOf,
} from "./installConsent";

const answer = (over: Record<string, unknown> = {}): Record<string, unknown> => ({
  scope_kind: "org", scope: "org", version: 2, installed_version: null,
  consent: {
    reads: [{ object: "orders", ops: ["get", "list"] }],
    writes: [],
    sends: { actions: ["slack.post"], mcp: [], app_workflows: [] },
    runtime: { kind: "none", packages: {} },
    sensitive_fields: [],
    run_as: null,
  },
  consent_hash: "a".repeat(64), widens: null, ...over,
});
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });
const typed = (over: Record<string, unknown> = {}) => parseConsent(answer(over)) as ConsentAnswer;

/** BRAIN-9a and BRAIN-9c. The cases of the Python fence too (`test_studio_install_tool.py`). */
const CASES = JSON.parse(readFileSync(
  fileURLToPath(new URL("../../../../../tests/fixtures/install_words_cases.json", import.meta.url)), "utf8",
)) as {
  exports: { wire: Record<string, unknown>; widens: string[]; raw: [string, string, string][] };
  export_copy: { consent: Record<string, unknown>; raw: [string, string, string][] };
};
const SHARED = CASES.exports;

describe("an export of another app (BRAIN-9a)", () => {
  it("names the other app with its owner, and says another app when the member cannot open it", () => {
    const a = typed(SHARED.wire);
    expect(a.widens).toEqual(SHARED.widens);
    expect(sectionsOf(a.consent).flatMap((s) => s.lines.map((l) => [s.label, l.lead, l.text]))).toEqual(SHARED.raw);
    expect(JSON.stringify(a)).not.toMatch(/[0-9a-f]{8}-[0-9a-f]{4}-/);
    // An older gateway sends no names.
    expect(JSON.stringify(typed({ ...SHARED.wire, apps: undefined }).consent)).toContain("another app");
    expect(JSON.stringify(typed({ ...SHARED.wire, apps: undefined }).consent)).not.toContain("ann@x.test");
  });
});

describe("an export with the copy mark (BRAIN-9c)", () => {
  it("shows the mark in the raw terms", () => {
    expect(sectionsOf(CASES.export_copy.consent).flatMap((s) => s.lines.map((l) => [s.label, l.lead, l.text])))
      .toEqual(CASES.export_copy.raw);
  });
});

describe("parseConsent", () => {
  it("reads an answer", () => {
    const a = typed();
    expect(a.version).toBe(2);
    expect(a.installed_version).toBeNull();
    expect(a.widens).toBeNull();
  });
  it("refuses a body that is not an answer", () => {
    expect(parseConsent(null)).toBeNull();
    expect(parseConsent(answer({ consent_hash: "" }))).toBeNull();
    expect(parseConsent(answer({ consent: [] }))).toBeNull();
    expect(parseConsent(answer({ widens: "x" }))).toBeNull();
  });
  it("reads the files hash of the live version, and null for none or a bad one", () => {
    expect(typed({ files_sha256: "c".repeat(64) }).files_sha256).toBe("c".repeat(64));
    expect(typed().files_sha256).toBeNull();
    expect(typed({ files_sha256: null }).files_sha256).toBeNull();
    expect(typed({ files_sha256: "C".repeat(64) }).files_sha256).toBeNull();
    expect(typed({ files_sha256: 7 }).files_sha256).toBeNull();
  });
});

describe("sectionsOf", () => {
  it("gives one section for each key, in the order of the answer", () => {
    expect(sectionsOf(typed().consent).map((s) => s.key)).toEqual(
      ["reads", "writes", "sends", "runtime", "sensitive_fields", "run_as"]);
  });
  it("draws a key that it does not know", () => {
    const sections = sectionsOf({ ...typed().consent, brand_new_part: [{ name: "x", level: "high" }] });
    const added = sections.find((s) => s.key === "brand_new_part");
    expect(added?.label).toBe("Brand new part");
    expect(added?.lines).toEqual([{ lead: "x", text: "level: high" }]);
  });
  it("leads a row with its object and joins its ops", () => {
    expect(linesOf([{ object: "orders", ops: ["get", "list"] }])).toEqual([{ lead: "orders", text: "ops: get, list" }]);
  });
  it("gives no line for an empty value", () => {
    expect(linesOf([])).toEqual([]);
    expect(linesOf({ actions: [], mcp: [] })).toEqual([]);
    expect(linesOf(null)).toEqual([]);
  });
  it("names a nested map", () => {
    expect(linesOf({ runtime: { kind: "python", packages: { numpy: "1.2" } } })).toEqual(
      [{ lead: "Runtime", text: "kind: python, packages: (numpy: 1.2)" }]);
  });
  it("sums up the shapes row and keeps the full text as detail", () => {
    const [row] = sectionsOf({ shapes: { fields: { "a.b": "{}", "a.c": "{}" }, mode: "strict", gone: null } });
    expect(row.lines).toEqual([{ lead: null, text: "Fields: 2" }, { lead: null, text: "Mode: strict" }]);
    expect(row.detail).toContain("Fields a.b: {}, a.c: {}");
  });
  it("makes a heading from a key", () => {
    expect(humanKey("sensitive_fields")).toBe("Sensitive fields");
  });
});

describe("actionOf", () => {
  it("installs a first time, approves a widening, updates a plain move, and is done at the same version", () => {
    expect(actionOf(typed()).kind).toBe("install");
    expect(actionOf(typed({ installed_version: 1, widens: ["Reads `x`: list."] })).kind).toBe("approve");
    expect(actionOf(typed({ installed_version: 1, widens: [] })).kind).toBe("update");
    expect(actionOf(typed({ installed_version: 2, widens: [] })).kind).toBe("done");
  });
});

describe("getConsent", () => {
  it("asks for the scope through the proxy", async () => {
    const f = vi.fn().mockResolvedValue(json(200, answer()));
    const read = await getConsent("p 1", "group:ops", f as unknown as typeof fetch);
    expect(f.mock.calls[0][0]).toBe("/api/studio/packages/p%201/install/consent?scope=group%3Aops");
    expect(read.kind).toBe("ok");
  });
  it("draws nothing for a 403, a 404 and a 409", async () => {
    for (const status of [403, 404, 409]) {
      const f = vi.fn().mockResolvedValue(json(status, { detail: { code: "x", message: "m" } }));
      expect((await getConsent("p", "org", f as unknown as typeof fetch)).kind).toBe("hidden");
    }
  });
  it("gives the sentence of another failure, and a line for a network error", async () => {
    const bad = vi.fn().mockResolvedValue(json(500, { detail: { code: "x", message: "Down." } }));
    expect(await getConsent("p", "org", bad as unknown as typeof fetch)).toEqual({ kind: "error", message: "Down." });
    const off = vi.fn().mockRejectedValue(new Error("net"));
    expect((await getConsent("p", "org", off as unknown as typeof fetch)).kind).toBe("error");
  });
});

describe("installPackage", () => {
  const sent = (f: ReturnType<typeof vi.fn>) => JSON.parse((f.mock.calls[0][1] as RequestInit).body as string);
  const read = (over: Partial<ConsentAnswer> = {}) =>
    ({ consent_hash: "h".repeat(64), version: 2, files_sha256: null, ...over });
  it("sends the scope, the hash and the version", async () => {
    const f = vi.fn().mockResolvedValue(json(201, { install: { version: 2 }, created: true }));
    const out = await installPackage("p", "org", read(), f as unknown as typeof fetch);
    expect(sent(f)).toEqual({ scope: "org", consent_hash: "h".repeat(64), version: 2 });
    expect(out).toEqual({ kind: "installed", created: true, version: 2 });
  });
  it("sends the files hash when the read names one", async () => {
    const f = vi.fn().mockResolvedValue(json(201, { install: { version: 2 }, created: true }));
    await installPackage("p", "org", read({ files_sha256: "f".repeat(64) }), f as unknown as typeof fetch);
    expect(sent(f)).toEqual({ scope: "org", consent_hash: "h".repeat(64), version: 2, files_sha256: "f".repeat(64) });
  });
  it("reads a 202 as pending", async () => {
    const f = vi.fn().mockResolvedValue(json(202, { install: null, review_status: "pending" }));
    expect((await installPackage("p", "org", read(), f as unknown as typeof fetch)).kind).toBe("pending");
  });
  it("reads a 409 consent_changed, and another 409 as an error", async () => {
    const changed = vi.fn().mockResolvedValue(json(409, { detail: { code: "consent_changed", message: "More.", widens: ["x"] } }));
    expect(await installPackage("p", "org", read(), changed as unknown as typeof fetch)).toEqual({ kind: "changed", message: "More." });
    const moved = vi.fn().mockResolvedValue(json(409, { detail: { code: "version_changed", message: "Moved.", live_version: 3 } }));
    expect(await installPackage("p", "org", read(), moved as unknown as typeof fetch)).toEqual({ kind: "changed", message: "Moved." });
    const other = vi.fn().mockResolvedValue(json(409, { detail: { code: "review_conflict", message: "No." } }));
    expect(await installPackage("p", "org", read(), other as unknown as typeof fetch)).toEqual({
      kind: "error", status: 409, message: "No.", why: { status: 409, code: "review_conflict", message: "No.", version: null, review: null },
    });
  });
});

describe("createInstallFlow", () => {
  const views: InstallView[] = [];
  const make = (f: ReturnType<typeof vi.fn>) => {
    views.length = 0;
    return createInstallFlow("p", "org", { onChange: (v) => views.push(v), fetchImpl: f as unknown as typeof fetch });
  };
  const bodies = (f: ReturnType<typeof vi.fn>) => f.mock.calls.filter((c) => (c[1] as RequestInit | undefined)?.method === "POST")
    .map((c) => JSON.parse((c[1] as RequestInit).body as string));

  it("sends the hash of the answer on screen", async () => {
    const f = vi.fn()
      .mockResolvedValueOnce(json(200, answer()))
      .mockResolvedValueOnce(json(201, { install: { version: 2 }, created: true }))
      .mockResolvedValueOnce(json(200, answer({ installed_version: 2, widens: [] })));
    const flow = make(f);
    await flow.load();
    await flow.install();
    expect(bodies(f)).toEqual([{ scope: "org", consent_hash: "a".repeat(64), version: 2 }]);
    expect(flow.view().result).toEqual({ kind: "installed", version: 2 });
    expect(flow.view().answer?.installed_version).toBe(2);
  });

  it("sends the version and the files hash of the answer on screen", async () => {
    const f = vi.fn()
      .mockResolvedValueOnce(json(200, answer({ version: 3, files_sha256: "d".repeat(64) })))
      .mockResolvedValueOnce(json(201, { install: { version: 3 }, created: true }))
      .mockResolvedValueOnce(json(200, answer({ version: 3, installed_version: 3, widens: [] })));
    const flow = make(f);
    await flow.load();
    await flow.install();
    expect(bodies(f)).toEqual([
      { scope: "org", consent_hash: "a".repeat(64), version: 3, files_sha256: "d".repeat(64) }]);
    expect(flow.view().result).toEqual({ kind: "installed", version: 3 });
  });

  it("reads the consent again on a 409 and shows the new answer with a note", async () => {
    const f = vi.fn()
      .mockResolvedValueOnce(json(200, answer()))
      .mockResolvedValueOnce(json(409, { detail: { code: "consent_changed", message: "More.", widens: null } }))
      .mockResolvedValueOnce(json(200, answer({ consent_hash: "b".repeat(64) })));
    const flow = make(f);
    await flow.load();
    await flow.install();
    expect(f).toHaveBeenCalledTimes(3);
    expect(flow.view().changed).toBe(true);
    expect(flow.view().answer?.consent_hash).toBe("b".repeat(64));
    expect(flow.view().busy).toBe(false);
    // The next press sends the new hash.
    f.mockResolvedValueOnce(json(201, { install: { version: 2 }, created: true }))
      .mockResolvedValueOnce(json(200, answer({ consent_hash: "b".repeat(64), installed_version: 2, widens: [] })));
    await flow.install();
    expect(bodies(f).map((b) => b.consent_hash)).toEqual(["a".repeat(64), "b".repeat(64)]);
    expect(flow.view().changed).toBe(false);
  });

  it("reads the terms again on a 409 version_changed, and the next press installs what it shows", async () => {
    const f = vi.fn()
      .mockResolvedValueOnce(json(200, answer({ version: 2, files_sha256: "d".repeat(64) })))
      .mockResolvedValueOnce(json(409, { detail: { code: "version_changed", message: "Moved.", live_version: 3 } }))
      .mockResolvedValueOnce(json(200, answer({ version: 3, files_sha256: "e".repeat(64) })));
    const flow = make(f);
    await flow.load();
    await flow.install();
    expect(f).toHaveBeenCalledTimes(3);
    expect(flow.view().changed).toBe(true);
    expect(flow.view().problem).toBeNull();
    expect(flow.view().answer?.version).toBe(3);
    expect(flow.view().busy).toBe(false);
    f.mockResolvedValueOnce(json(201, { install: { version: 3 }, created: true }))
      .mockResolvedValueOnce(json(200, answer({ version: 3, installed_version: 3, widens: [] })));
    await flow.install();
    expect(bodies(f).map((b) => [b.version, b.files_sha256])).toEqual([[2, "d".repeat(64)], [3, "e".repeat(64)]]);
    expect(flow.view().result).toEqual({ kind: "installed", version: 3 });
  });

  it("shows the wait of a 202 and installs nothing", async () => {
    const f = vi.fn()
      .mockResolvedValueOnce(json(200, answer()))
      .mockResolvedValueOnce(json(202, { install: null, review_status: "pending" }));
    const flow = make(f);
    await flow.load();
    await flow.install();
    expect(flow.view().result).toEqual({ kind: "pending" });
    expect(flow.view().answer?.installed_version).toBeNull();
  });

  it("sends no second POST after a 202", async () => {
    const f = vi.fn()
      .mockResolvedValueOnce(json(200, answer()))
      .mockResolvedValueOnce(json(202, { install: null, review_status: "pending" }));
    const flow = make(f);
    await flow.load();
    await flow.install();
    await flow.install();
    expect(bodies(f).length).toBe(1);
  });

  it("keeps the card in the gone phase when the re-read after a 409 is hidden", async () => {
    const f = vi.fn()
      .mockResolvedValueOnce(json(200, answer()))
      .mockResolvedValueOnce(json(409, { detail: { code: "consent_changed", message: "More.", widens: null } }))
      .mockResolvedValueOnce(json(404, {}));
    const flow = make(f);
    await flow.load();
    await flow.install();
    expect(flow.view().phase).toBe("gone");
    expect(flow.view().busy).toBe(false);
  });

  it("shows the sentence of a refusal and keeps the answer", async () => {
    const f = vi.fn()
      .mockResolvedValueOnce(json(200, answer()))
      .mockResolvedValueOnce(json(423, { detail: { code: "package_paused", message: "Paused." } }));
    const flow = make(f);
    await flow.load();
    await flow.install();
    expect(flow.view().problem).toBe("Paused.");
    expect(flow.view().answer).not.toBeNull();
  });

  it("does nothing when the version is installed, and never sets state after dispose", async () => {
    const f = vi.fn().mockResolvedValueOnce(json(200, answer({ installed_version: 2, widens: [] })));
    const flow = make(f);
    await flow.load();
    await flow.install();
    expect(f).toHaveBeenCalledTimes(1);
    flow.dispose();
    const n = views.length;
    f.mockResolvedValueOnce(json(200, answer()));
    await flow.load();
    expect(views.length).toBe(n);
  });
});
