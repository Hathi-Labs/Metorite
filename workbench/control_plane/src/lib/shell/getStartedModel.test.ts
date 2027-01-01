/**
 * The Get started card (`onboarding.md` §6, OB-1b). One test group for each
 * rule of §6, over the pure model, and source fences for what the component
 * draws and does (vitest runs in `node` here and renders no component).
 *
 *   1. Header: "Get started", the count "2 of 4", a menu with "Hide this list".
 *   2. At most four open steps, and "More steps" for the rest.
 *   3. Each step: icon, title, one line on why, one button for its act.
 *   4. A done step goes to the foot, with a tick, muted.
 *   5. Each open step has "Skip" in its row menu.
 *   6. It shows while a step is open and the list is not hidden.
 *   7. The last step done: "You're set up" once, then never.
 *   8. "Hide this list" hides at once, with one toast that names Help.
 *   9. Every way out is optimistic, and a failed save does not throw.
 *  10. The order is the founder's (D-OB-5), and a step with no copy stays out.
 *  11. The flag reads the literal member expression.
 */
import fs from "node:fs";
import path from "node:path";

import { afterEach, describe, expect, it, vi } from "vitest";

import {
  EMPTY_PREF,
  HIDE_TOAST,
  HIDE_TOAST_HELP,
  MAX_OPEN,
  STEP_COPY,
  STEP_ORDER,
  cardView,
  countLabel,
  createSaveQueue,
  hide,
  markDoneSeen,
  mergePref,
  unhide,
  UNDO_LABEL,
  parsePref,
  readAndMerge,
  parseSteps,
  setupChanges,
  skip,
  noteCleared,
  withoutCleared,
  type SetupChange,
  type SetupPref,
  type SetupStep,
} from "./getStartedModel";
import { saveFeedPref, saveSetupChange } from "./feed";

const step = (id: string, status: SetupStep["status"] = "open"): SetupStep => ({
  id,
  app: "x",
  status,
  done_at: status === "done" ? "2026-11-02T10:00:00+00:00" : null,
});
const NOW = new Date("2026-11-02T10:00:00Z");

const src = (file: string) => fs.readFileSync(path.join(__dirname, file), "utf8");
const code = (s: string) => s.replace(/\/\*[\s\S]*?\*\//g, "").replace(/\/\/.*/g, "");

describe("the header (§6)", () => {
  it("counts the done steps over the steps that count", () => {
    const view = cardView([step("connect_email", "done"), step("invite_team"), step("first_project"), step("ask_assistant")], EMPTY_PREF);
    expect(countLabel(view!)).toBe("1 of 4");
  });
  it("does not count a skipped step", () => {
    const view = cardView([step("connect_email", "done"), step("invite_team", "skipped"), step("first_project")], EMPTY_PREF);
    expect(countLabel(view!)).toBe("1 of 2");
  });
  it("draws the title, the count and the menu", () => {
    const text = src("GetStartedCard.tsx");
    expect(text).toContain("Get started");
    expect(text).toContain("get-started-count");
    expect(text).toContain('label: "Hide this list"');
  });
});

describe("at most four open steps (§6)", () => {
  const six = ["connect_email", "invite_team", "first_project", "ask_assistant", "org_profile", "know_me"].map((id) => step(id));
  it("shows four and leaves the rest under More steps", () => {
    const view = cardView(six, EMPTY_PREF)!;
    expect(view.shown.map((s) => s.id)).toEqual(["connect_email", "invite_team", "first_project", "ask_assistant"]);
    expect(view.more.map((s) => s.id)).toEqual(["org_profile", "know_me"]);
    expect(view.shown).toHaveLength(MAX_OPEN);
  });
  it("has no More steps with four or fewer", () => {
    expect(cardView(six.slice(0, 4), EMPTY_PREF)!.more).toEqual([]);
    expect(src("GetStartedCard.tsx")).toContain("More steps");
  });
});

describe("each step (§6)", () => {
  it("has an icon, a title, a line on why and one act with a real route", () => {
    for (const [id, c] of Object.entries(STEP_COPY)) {
      expect(c.icon, id).toMatch(/^[A-Z]/);
      expect(c.title, id).not.toBe("");
      expect(c.why, id).not.toBe("");
      expect(c.act, id).not.toBe("");
      expect(c.href, id).toMatch(/^\/[a-z]/);
    }
  });
  it("draws the shared InviteForm for the invite step, and builds no field of its own", () => {
    expect(STEP_COPY.invite_team.href).toBe("/settings/organization");
    expect(code(src("GetStartedCard.tsx"))).toMatch(/import InviteForm from "@\/components\/InviteForm"/);
    expect(code(src("GetStartedCard.tsx"))).not.toMatch(/<input|<textarea|<select/i);
  });
  it("has a copy row for every step that the server registry holds", () => {
    const registry = fs.readFileSync(
      path.join(__dirname, "../../../../../apps/services/gateway/gateway/setup_status.py"),
      "utf8",
    );
    const ids = [...registry.matchAll(/^\s{4}Step\(\n\s+"([a-z_]+)"/gm)].map((m) => m[1]);
    expect(ids.length).toBeGreaterThanOrEqual(7);
    for (const id of ids) expect(STEP_COPY[id], id).toBeDefined();
  });
});

describe("a done step (§6)", () => {
  it("moves to the foot and leaves the open list", () => {
    const view = cardView([step("connect_email", "done"), step("invite_team"), step("first_project")], EMPTY_PREF)!;
    expect(view.shown.map((s) => s.id)).toEqual(["invite_team", "first_project"]);
    expect(view.finished.map((s) => s.id)).toEqual(["connect_email"]);
  });
  it("draws a tick and the muted tone", () => {
    const text = src("GetStartedCard.tsx");
    expect(text).toMatch(/function DoneRow[\s\S]*text-muted-foreground[\s\S]*name="Check"/);
  });
});

describe("Skip (§6)", () => {
  it("is in the row menu of an open step", () => {
    expect(src("GetStartedCard.tsx")).toMatch(/label: "Skip"/);
  });
  it("takes the step off the card at once, and keeps the other marks", () => {
    const first = skip(EMPTY_PREF, "invite_team", NOW);
    expect(first.skipped).toEqual({ invite_team: NOW.toISOString() });
    const second = skip(first, "first_project", NOW);
    expect(Object.keys(second.skipped)).toEqual(["invite_team", "first_project"]);
    const view = cardView([step("connect_email"), step("invite_team"), step("first_project")], second)!;
    expect(view.shown.map((s) => s.id)).toEqual(["connect_email"]);
  });
  it("does not hide a done step that was skipped before", () => {
    const view = cardView([step("connect_email", "done"), step("first_project")], skip(EMPTY_PREF, "connect_email", NOW))!;
    expect(view.finished.map((s) => s.id)).toEqual(["connect_email"]);
  });
});

describe("when the card shows (§6)", () => {
  it("shows while one step is open", () => {
    expect(cardView([step("connect_email")], EMPTY_PREF)?.mode).toBe("steps");
  });
  it("shows nothing for no steps, or only skipped ones", () => {
    expect(cardView([], EMPTY_PREF)).toBeNull();
    expect(cardView([step("connect_email", "skipped")], EMPTY_PREF)).toBeNull();
  });
  it("shows nothing once hidden", () => {
    expect(cardView([step("connect_email")], hide(EMPTY_PREF, NOW))).toBeNull();
  });
  it("lets a member see only their own steps: the server list is the whole list", () => {
    // The server filters by audience. A member's list holds no `invite_team`.
    const view = cardView([step("connect_email"), step("ask_assistant")], EMPTY_PREF)!;
    expect(view.shown.map((s) => s.id)).toEqual(["connect_email", "ask_assistant"]);
  });
});

describe("the last step done (§6)", () => {
  const all = [step("connect_email", "done"), step("invite_team", "done")];
  it("says You're set up", () => {
    expect(cardView(all, EMPTY_PREF)?.mode).toBe("set_up");
    expect(src("GetStartedCard.tsx")).toContain("You&apos;re set up");
  });
  it("writes done_seen_at, and then never shows again", () => {
    const seen = markDoneSeen(EMPTY_PREF, NOW);
    expect(seen.done_seen_at).toBe(NOW.toISOString());
    expect(cardView(all, seen)).toBeNull();
    // A new open step does not bring it back (D-OB-4).
    expect(cardView([...all, step("first_project")], seen)).toBeNull();
  });
  it("a skipped step does not hold the card open", () => {
    expect(cardView([step("connect_email", "done"), step("invite_team", "skipped")], EMPTY_PREF)?.mode).toBe("set_up");
  });
});

describe("Hide this list (§6)", () => {
  it("sets hidden_at, so the card goes at once", () => {
    const next = hide(EMPTY_PREF, NOW);
    expect(next.hidden_at).toBe(NOW.toISOString());
    expect(cardView([step("connect_email")], next)).toBeNull();
  });
  it("shows one toast with an Undo, which names the menu row that opens the list again (HLP-1)", () => {
    expect(HIDE_TOAST).toBe("Get started list hidden.");
    expect(HIDE_TOAST_HELP).toMatch(/^Get started in the account menu/);
    expect(UNDO_LABEL).toBe("Undo");
    const text = code(src("GetStartedCard.tsx"));
    expect(text.match(/title: HIDE_TOAST,/g)).toHaveLength(1);
    expect(text).toMatch(/description: getStartedRowDrawn\(\) \? HIDE_TOAST_HELP : undefined,\s*action: \{ label: UNDO_LABEL/);
  });
  it("Undo clears hidden_at and keeps the rest, so the card comes back", () => {
    const hidden = hide(skip(EMPTY_PREF, "invite_team", NOW), NOW);
    const back = unhide(hidden);
    expect(back.hidden_at).toBeNull();
    expect(back.skipped).toEqual(hidden.skipped);
    expect(cardView([step("connect_email")], back)?.mode).toBe("steps");
  });
});

describe("every way out is optimistic (§6, P3)", () => {
  it("draws before it saves, and never awaits the save", () => {
    const text = code(src("GetStartedCard.tsx"));
    expect(text).toMatch(/const commit = useCallback\(\(from: SetupPref, next: SetupPref\) => \{\s*prefRef\.current = next;\s*setPref\(next\);\s*void queue\.current\?\.push\(setupChanges\(from, next\)\);/);
    expect(text).not.toMatch(/await saveSetupChange/);
  });
  it("sends one change of one item, and never the whole object (SH-12a)", async () => {
    const bodies: unknown[] = [];
    vi.stubGlobal("fetch", vi.fn(async (_url: string, init: RequestInit) => {
      bodies.push(JSON.parse(String(init.body)));
      return new Response("{}");
    }));
    const changes = setupChanges(EMPTY_PREF, skip(EMPTY_PREF, "invite_team", NOW));
    await saveSetupChange(changes[0]);
    expect(bodies).toEqual([
      { key: "setup", change: { field: "skipped", item: "invite_team", value: NOW.toISOString() } },
    ]);
    expect(code(src("GetStartedCard.tsx"))).not.toContain("saveFeedPref");
  });
  it("gives one change for each field or item that moved", () => {
    const at = NOW.toISOString();
    const from: SetupPref = { hidden_at: at, done_seen_at: at, skipped: { know_me: at } };
    expect(setupChanges(from, from)).toEqual([]);
    expect(setupChanges(from, { ...from, hidden_at: null, done_seen_at: null })).toEqual([
      { field: "hidden_at", value: null },
      { field: "done_seen_at", value: null },
    ]);
    expect(setupChanges(from, { ...from, skipped: {} })).toEqual([{ field: "skipped", item: "know_me", value: null }]);
  });
  it("a failed save does not throw and does not undo the screen", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => {
      throw new Error("offline");
    }));
    await expect(saveFeedPref("setup", hide(EMPTY_PREF, NOW))).resolves.toBeNull();
    await expect(saveSetupChange({ field: "hidden_at", value: null })).resolves.toBeNull();
    // `commit` ignores the answer, so nothing in it reverts the pref.
    expect(code(src("GetStartedCard.tsx"))).not.toMatch(/saveSetupChange\([^)]*\)\s*\.then/);
  });
  it("draws nothing until both reads answer, and nothing when one fails", () => {
    expect(cardView([step("connect_email")], parsePref(undefined))?.mode).toBe("steps");
    const text = code(src("GetStartedCard.tsx"));
    expect(text).toContain("steps !== null && pref !== null");
    expect(text).toMatch(/return prefs === null \? null : parsePref/);
  });
});

describe("the order (D-OB-5) and the reads", () => {
  it("sorts by the founder's order, whatever order the server sends", () => {
    const view = cardView(["first_project", "invite_team", "connect_email"].map((id) => step(id)), EMPTY_PREF)!;
    expect(view.shown.map((s) => s.id)).toEqual(["connect_email", "invite_team", "first_project"]);
    expect(STEP_ORDER.slice(0, 5)).toEqual(["company_context", "connect_email", "connect_surfaces", "invite_team", "first_project"]);
  });
  it("keeps a step with no copy out of the list", () => {
    const view = cardView([step("company_context"), step("connect_email")], EMPTY_PREF)!;
    expect(view.shown.map((s) => s.id)).toEqual(["connect_email"]);
  });
  it("reads a wrong shape as no state, and drops a bad step row", () => {
    expect(parsePref("x")).toEqual(EMPTY_PREF);
    expect(parsePref({ hidden_at: 5, skipped: { a: 1, b: "t" } })).toEqual({ hidden_at: null, done_seen_at: null, skipped: { b: "t" } });
    expect(parseSteps({ steps: [{ id: "a", status: "open" }, { id: "b", status: "weird" }, 3] })).toHaveLength(1);
    expect(parseSteps(null)).toEqual([]);
  });
});

describe("the flag", () => {
  afterEach(() => vi.unstubAllEnvs());
  it("is off by default, and on with the build value", async () => {
    const { getStartedCardOn, getStartedCardOnServer } = await import("./getStartedFlag");
    vi.stubEnv("NEXT_PUBLIC_GET_STARTED_CARD", "");
    expect(getStartedCardOnServer()).toBe(false);
    vi.stubEnv("NEXT_PUBLIC_GET_STARTED_CARD", "1");
    expect(getStartedCardOn()).toBe(true);
    expect(getStartedCardOnServer()).toBe(true);
  });
  it("gates the whole card in My Day, and the card makes no request when off", () => {
    expect(code(src("MyDayPage.tsx"))).toMatch(/getStartedOn && !accessLoading \? <GetStartedCard/);
    expect(src("getStartedFlag.ts")).toContain("process.env.NEXT_PUBLIC_GET_STARTED_CARD");
  });
});

describe("the save queue", () => {
  const skipIt: SetupChange = { field: "skipped", item: "invite_team", value: NOW.toISOString() };
  const hideIt: SetupChange = { field: "hidden_at", value: NOW.toISOString() };
  const unhideIt: SetupChange = { field: "hidden_at", value: null };

  it("runs the saves one at a time, in order, and drops none", async () => {
    const log: string[] = [];
    const sent: SetupChange[] = [];
    const gates: Array<() => void> = [];
    let running = 0;
    let peak = 0;
    const queue = createSaveQueue(async (change) => {
      running += 1;
      peak = Math.max(peak, running);
      sent.push(change);
      log.push(`start ${sent.length}`);
      // The first save is slow. The second would be fast.
      if (sent.length === 1) await new Promise<void>((r) => gates.push(r));
      running -= 1;
      log.push(`end ${sent.length}`);
    });
    const first = queue.push([skipIt]);
    const second = queue.push([hideIt]);
    await Promise.resolve();
    // The second save has not started while the first one runs.
    expect(sent).toHaveLength(1);
    gates[0]();
    await Promise.all([first, second]);
    expect(peak).toBe(1);
    expect(log).toEqual(["start 1", "end 1", "start 2", "end 2"]);
    expect(sent).toEqual([skipIt, hideIt]);
  });
  it("sends every change of one push", async () => {
    const sent: SetupChange[] = [];
    await createSaveQueue(async (c) => void sent.push(c)).push([skipIt, hideIt]);
    expect(sent).toEqual([skipIt, hideIt]);
  });
  it("goes on after a failed save, and sends it again with the next push", async () => {
    const sent: SetupChange[] = [];
    const queue = createSaveQueue(async (change) => {
      sent.push(change);
      if (sent.length === 1) throw new Error("offline");
      return {};
    });
    await expect(queue.push([skipIt])).resolves.toBeUndefined();
    await queue.push([hideIt]);
    expect(sent).toEqual([skipIt, skipIt, hideIt]);
    await queue.push([]);
    expect(sent).toHaveLength(3);
  });
  it("a newer change of a field replaces the failed one", async () => {
    const sent: SetupChange[] = [];
    const queue = createSaveQueue(async (change) => {
      sent.push(change);
      return sent.length === 1 ? null : {};
    });
    await queue.push([hideIt]);
    await queue.push([unhideIt]);
    expect(sent).toEqual([hideIt, unhideIt]);
  });
  it("sends a change that the server did not take again with the next push", async () => {
    const other = { field: "done_seen_at", value: null } as const;
    const sent: unknown[] = [];
    // `saveSetupChange` answers null for a failed save, and never throws.
    const queue = createSaveQueue(async (change) => {
      sent.push(change);
      return sent.length === 1 ? null : {};
    });
    await queue.push([hideIt]);
    await queue.push([other]);
    await queue.push([]);
    expect(sent).toEqual([hideIt, hideIt, other]);
  });
  it("saves the Undo of a hide, so the list also comes back after a reload", () => {
    const text = code(src("GetStartedCard.tsx"));
    const undo = text.slice(text.indexOf("const undoHide"), text.indexOf("const hideList"));
    expect(undo).toMatch(/const next = unhide\(from\);[\s\S]*commit\(from, next\);/);
  });
  it("is the only path of a save in the card", () => {
    const text = code(src("GetStartedCard.tsx"));
    expect(text).toContain("queue.current?.push(setupChanges(from, next))");
    expect(text.match(/createSaveQueue\(saveSetupChange\)/g)).toHaveLength(1);
    expect(text).not.toMatch(/saveSetupChange\(/);
    expect(text).toContain("setUpWritten.current");
  });
});

describe("two tabs: the merge of a fresh read", () => {
  const T1 = "2026-11-02T10:00:00Z";
  const T2 = "2026-11-02T11:00:00Z";
  it("keeps a hide that another tab saved", () => {
    const stale = EMPTY_PREF;
    const remote = { hidden_at: T1, done_seen_at: null, skipped: {} };
    expect(mergePref(stale, remote).hidden_at).toBe(T1);
  });
  it("keeps the newest time of each field", () => {
    const m = mergePref(
      { hidden_at: T2, done_seen_at: null, skipped: {} },
      { hidden_at: T1, done_seen_at: T1, skipped: {} },
    );
    expect(m).toEqual({ hidden_at: T2, done_seen_at: T1, skipped: {} });
  });
  it("joins the skip marks of both sides", () => {
    const m = mergePref(
      { hidden_at: null, done_seen_at: null, skipped: { a: T1, b: T1 } },
      { hidden_at: null, done_seen_at: null, skipped: { b: T2, c: T1 } },
    );
    expect(m.skipped).toEqual({ a: T1, b: T2, c: T1 });
  });
  it("is read on window focus through readAndMerge", () => {
    const text = code(src("GetStartedCard.tsx"));
    expect(text).toContain("mergePref(prefRef.current");
    expect(text).toContain("readAndMerge(");
  });
  it("drops a read that a save overtook, even when that save has ended", async () => {
    const q = createSaveQueue(async () => {});
    let answer: (v: SetupPref | null) => void = () => {};
    const applied: SetupPref[] = [];
    // The read starts. The server will say hidden_at is T1.
    const run = readAndMerge(q, () => new Promise((r) => (answer = r)), (remote) => applied.push(remote));
    // The member clicks Undo, and the save ends before the older read answers.
    await q.push(setupChanges(hide(EMPTY_PREF, NOW), EMPTY_PREF));
    expect(q.idle()).toBe(true);
    answer(hide(EMPTY_PREF, NOW));
    await run;
    expect(applied).toEqual([]);
  });
  it("drops a read that started while a save ran, even when the save ends first", async () => {
    let release: () => void = () => {};
    const q = createSaveQueue(() => new Promise<void>((r) => (release = r)));
    const applied: SetupPref[] = [];
    const save = q.push([{ field: "hidden_at", value: null }]);
    await Promise.resolve();
    let answer: (v: SetupPref | null) => void = () => {};
    const run = readAndMerge(q, () => new Promise((r) => (answer = r)), (r) => applied.push(r));
    release();
    await save;
    answer(hide(EMPTY_PREF, NOW));
    await run;
    expect(applied).toEqual([]);
  });
  // The save of a clear failed, so the server still holds the old mark.
  const old: SetupPref = { hidden_at: T1, done_seen_at: T1, skipped: {} };
  const none = { hidden_at: null, done_seen_at: null };
  it("an old mark that this tab cleared does not come back from the server", () => {
    const next = { ...old, hidden_at: null, done_seen_at: null };
    const marks = noteCleared(none, old, next);
    expect(marks).toEqual({ hidden_at: T1, done_seen_at: T1 });
    expect(mergePref(next, withoutCleared(old, marks))).toEqual(next);
    // A later act that clears nothing keeps what is noted.
    expect(noteCleared(marks, next, next)).toEqual(marks);
  });
  it("a newer hide and a skip of another device still join after a failed save", () => {
    const next = unhide(hide(EMPTY_PREF, new Date(T1)));
    const marks = noteCleared(none, hide(EMPTY_PREF, new Date(T1)), next);
    const remote: SetupPref = { hidden_at: T2, done_seen_at: null, skipped: { know_me: T2 } };
    expect(mergePref(next, withoutCleared(remote, marks))).toEqual(remote);
  });
  it("a mark that this tab never cleared stays", () => {
    expect(withoutCleared(old, none)).toEqual(old);
  });
  it("applies a read that no save overtook", async () => {
    const q = createSaveQueue(async () => {});
    const applied: SetupPref[] = [];
    await readAndMerge(q, async () => hide(EMPTY_PREF, NOW), (r) => applied.push(r));
    expect(applied).toHaveLength(1);
    await readAndMerge(q, async () => null, (r) => applied.push(r));
    expect(applied).toHaveLength(1);
  });
  it("sets no focus want when the last skip leaves no card (no done step)", () => {
    const text = code(src("GetStartedCard.tsx"));
    expect(text).toMatch(/: view && view\.finished\.length > 0\s*\? \{ kind: "heading" \}\s*: null/);
  });
  it("the queue is idle only when every save has ended", async () => {
    let release: () => void = () => {};
    const q = createSaveQueue(() => new Promise<void>((r) => (release = r)));
    expect(q.idle()).toBe(true);
    const p = q.push([{ field: "hidden_at", value: null }]);
    expect(q.idle()).toBe(false);
    await Promise.resolve();
    release();
    await p;
    expect(q.idle()).toBe(true);
  });
});

describe("the place of the card (no layout shift)", () => {
  it("sits below the capture box and above the brief card", () => {
    const text = code(src("MyDayPage.tsx"));
    const at = (needle: string) => text.indexOf(needle);
    expect(at("<MyDayCapture")).toBeGreaterThan(-1);
    expect(at("<GetStartedCard")).toBeGreaterThan(at("<MyDayCapture"));
    expect(at("<GetStartedCard")).toBeLessThan(at("<BriefCard"));
  });
  it("fades in with a motion token, and only without reduced motion", () => {
    const css = fs.readFileSync(path.join(__dirname, "../../app/globals.css"), "utf8");
    expect(css).toMatch(/prefers-reduced-motion: no-preference\) \{\s*\.get-started-in \{\s*animation: chat-fade-in var\(--sheet-duration\)/);
  });
});
