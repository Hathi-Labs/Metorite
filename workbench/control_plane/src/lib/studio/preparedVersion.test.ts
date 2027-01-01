/** STU-MCP S3d fence (`ai_studio.md` §6.9 "The apps of other members", task 6516): the prepared version in the Publish box. */
import { describe, expect, it, vi } from "vitest";

import {
  ASK_FAILED, DATA_CHANGED_LINE, NO_RIGHT_LINE, PRESS_UNKNOWN, askApproval, blockedLine, installLine, moveLine, parsePrepared, pressPrepared,
  readPrepared, sharedLine, staleLine,
} from "./preparedVersion";

const RAW = {
  backup_id: "b1", version: { version: 4 }, live_version: 3, files_sha256: "a".repeat(64), consent_hash: "c1",
  installs: [{ scope: "org", version: 3, widens: ["It reads the calendar"] }, { scope: "group:ops", version: 2, widens: [] }],
  removed_objects: ["old"], migrated: { visit: { kept: 1200, changed: 1, added: 2, removed: 0 } },
  labels: { visit: "Visit", old: "Old visits" }, stale_views: [{ object: "old", name: "My view" }],
  stale_workflows: [{ object: "old", name: "Mine" }, { object: "old", name: "Mine" }, { object: "old", name: null }],
  data_changed: false, review_status: "auto", needs_approval: false, can_install: true,
};
const parsed = (over: Record<string, unknown> = {}) => parsePrepared({ ...RAW, ...over })!;
const answers = (...list: [number, unknown][]) => {
  const f = vi.fn(async () => {
    const [status, body] = list.length > 1 ? list.shift()! : list[0];
    return new Response(JSON.stringify(body), { status });
  });
  return f as unknown as typeof fetch & typeof f;
};
const wait = async () => {};

describe("the read", () => {
  it("gives the counts, the installs and what goes stale", () => {
    const p = parsed();
    expect(p.moves.map(moveLine)).toEqual(["Visit: 1 record changed, 2 added, 1,200 kept as they are"]);
    expect(p.removedTables).toEqual(["Old visits"]);
    expect(parsed({ labels: null }).removedTables).toEqual(["old"]);
    expect(p.installs.map((i) => installLine(i, p.version))).toEqual([
      "Your organization moves from version 3 to version 4.", "The group ops moves from version 2 to version 4."]);
    expect(staleLine(p)).toBe("Check these saved views: My view. Check these workflows of yours: Mine. 1 workflow of other members may no longer start.");
    // No label stands in a line of the consent: a label could hide what the app reaches.
    const wide = parsed({ labels: { gmail: "Notes", "gmail.send": "Notes: Text" },
      installs: [{ scope: "org", version: 3, widens: ["Sends through `gmail.send`.", "Needs the connection `gmail` with the org account."] }] });
    expect(wide.installs[0].widens).toEqual(["Sends through “gmail.send”.", "Needs the connection “gmail” with the org account."]);
    // Two tables with one label stay apart.
    const twins = parsed({ labels: { client: "Clients", customer: "\u200bclients ", visit: "Visit" }, removed_objects: ["client", "visit"] });
    expect(twins.removedTables).toEqual(["Clients (client)", "Visit"]);
    expect(staleLine({ staleViews: [], staleWorkflows: [], otherWorkflows: 0 })).toBeNull();
  });
  it("names another app and its owner, and never shows its id", () => {
    const [a, b] = ["3f0c1f0e-0000-4000-8000-000000000001", "3f0c1f0e-0000-4000-8000-000000000002"];
    const widens = [a, b].map((id) => `Reads \`customers\` of the app \`${id}\`: list.`);
    const app_reads = [a, b].map((app) => ({ app, object: "customers", ops: ["list"] }));
    const read = parsed({ installs: [{ scope: "org", version: 3, widens }], app_reads, apps: { [a]: { name: 'Sto"ck', owner: "owen@example.com" } } });
    expect(read.installs[0].widens).toEqual([
      `Reads “customers” of owen@example.com's app "Stock": list.`, "Reads “customers” of another app: list."]);
  });
  it("counts the people with a share, who get the version at the press", () => {
    expect(sharedLine(parsed().sharedPeople)).toBeNull();
    expect(sharedLine(parsed({ shared_people: 1 }).sharedPeople)).toBe("1 person you shared the app with gets this version too.");
    expect(sharedLine(parsed({ shared_people: 3 }).sharedPeople)).toBe("3 people you shared the app with get this version too.");
  });
  it("names each sensitive field that the press opens", () => {
    expect(parsed().opens).toEqual([]);
    expect(parsed({ sync: { revealed: [["visit", "sales", "phone"]], lowered: [["visit", "notes", "personal", "normal"]] } }).opens)
      .toEqual(["The role «sales» will read the field «phone» in «Visit».", "The field «notes» in «Visit» goes from personal to normal."]);
    // Task 6886.
    expect(parsed({ sync: { chat_readers: [["visit", "sales", "phone"], ["visit", "+", "sum"]] } }).opens)
      .toEqual(["The role «sales» will read the field «phone» in «Visit» in the AI chat too.", "A member with more than one role will read the field «sum» in «Visit» in the AI chat too."]);
  });
  // BRAIN-9d. Mutation: `openedLines` reads no `exported` -> red.
  it("names each field that other apps can read after the press, one line for each table", () => {
    expect(parsed({ sync: { exported: [["visit", "notes"], ["visit", "phone"], ["odd"]] } }).opens)
      .toEqual(["Other apps can read «notes», «phone» in «Visit», with the access of the person who uses them."]);
  });
  it("says that other apps can keep a copy after the press, and who reads the copy (BRAIN-9c)", () => {
    expect(parsed({ sync: { copied: [["visit", "phone"]] } }).opens).toEqual([
      "Other apps can keep a copy of «phone» in «Visit». The owner of such an app can read the copy, and that app can give it to other apps."]);
  });
  it("names the text that goes to an outside AI service after the press (BRAIN-10g)", () => {
    expect(parsed({ sync: { sent: [["visit", "phone"]] } }).opens).toEqual([
      "The text of «phone» in each record of «Visit» goes to an outside AI service, so that search finds it by meaning."]);
  });
  it("names each open table that takes roles, by its label", () => {
    expect(parsed().closes).toEqual([]);
    expect(parsed({ closed_objects: ["visit"] }).closes).toEqual(["«Visit» closes: a person with no role for it no longer sees its records."]);
  });
  it("is gone for a 404, and failed for a body it cannot read", async () => {
    expect(await readPrepared("p", "b1", answers([404, {}]))).toEqual({ kind: "gone" });
    expect(await readPrepared("p", "b1", answers([200, { version: {} }]))).toEqual({ kind: "failed" });
    // The press agrees to the terms, so terms that did not come give no box to press.
    const blind = { ...RAW, installs: [{ scope: "org", version: 3, widens: null }] };
    expect(await readPrepared("p", "b1", answers([200, blind]))).toEqual({ kind: "failed" });
    expect(await readPrepared("p", "b1", answers([200, RAW]))).toMatchObject({ kind: "ok", prepared: { version: 4 } });
  });
  it("closes the press when the data changed or the right is missing", () => {
    expect(blockedLine(parsed())).toBeNull();
    expect(blockedLine(parsed({ data_changed: true }))).toBe(DATA_CHANGED_LINE);
    expect(blockedLine(parsed({ can_install: false }))).toBe(NO_RIGHT_LINE);
    // A body with no right in it is no right.
    expect(blockedLine(parsed({ can_install: undefined }))).toBe(NO_RIGHT_LINE);
  });
});

describe("the press", () => {
  it("sends what the owner read, and reads the job until it ends", async () => {
    const f = answers([200, { state: "running" }], [200, { state: "done", version: { version: 4 } }]);
    expect(await pressPrepared("p", parsed(), { fetchImpl: f, wait })).toEqual({ kind: "done", version: 4 });
    const calls = f.mock.calls as unknown as [string, RequestInit][];
    expect(calls).toHaveLength(2);
    expect(calls[0][0]).toBe("/api/studio/packages/p/backups/b1/publish");
    expect(JSON.parse(String(calls[0][1].body))).toEqual({
      version: 4, consent_hash: "c1", installs: { org: 3, "group:ops": 2 }, files_sha256: "a".repeat(64) });
  });
  it("never says that nothing changed when the server gave no answer", async () => {
    const lost = (async () => { throw new Error("net"); }) as unknown as typeof fetch;
    expect(await pressPrepared("p", parsed(), { fetchImpl: lost, wait })).toEqual({ kind: "unknown", message: PRESS_UNKNOWN });
    expect(await pressPrepared("p", parsed(), { fetchImpl: answers([503, {}]), wait })).toEqual({ kind: "unknown", message: PRESS_UNKNOWN });
    expect(await pressPrepared("p", parsed(), { fetchImpl: answers([409, { detail: { code: "x", message: "Ask first." } }]), wait }))
      .toEqual({ kind: "refused", message: "Ask first." });
  });
  it("asks for the approval of the version", async () => {
    const f = answers([202, {}]);
    expect(await askApproval("p", 4, f)).toBeNull();
    expect((f.mock.calls as unknown as [string][])[0][0]).toBe("/api/studio/packages/p/versions/4/approval");
    expect(await askApproval("p", 4, answers([500, {}]))).toBe(ASK_FAILED);
  });
});
