/**
 * WT-6a (one_assistant_context.md §9.4): the Undo of an archive that a chat
 * card approved. The command runs the unarchive route with `If-Match`, and a
 * 412 means the row changed since. The receipt line offers the button.
 *
 * Each case names the mutation that turns it red (R7).
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { projectsApi, projectsKey } from "@/app/projects/lib/api";
import { undoToast } from "@/app/projects/lib/planView";
import ConfirmationReceipts from "@/components/ConfirmationReceipts";
import { isFresh, peek, put } from "@/lib/dataCache";
import {
  STALE_MESSAGE,
  archiveUndoEntry,
  archiveUndoFromEvent,
  archiveUndoText,
  browserArchiveIo,
  runArchiveUndo,
  unarchivePath,
  type ArchiveIo,
  type ArchiveUndo,
  type ArchiveUndoState,
} from "@/lib/archiveUndo";
import {
  EMPTY_CONFIRMATIONS,
  confirmationReducer,
  receiptText,
  settleAnswer,
  type ConfirmationAction,
  type ConfirmationQueueState,
  type PendingConfirmation,
} from "@/lib/confirmationQueue";

const TID = "11111111-1111-4111-8111-111111111111";
const STAMP = "2026-11-07T10:00:00.123456+00:00";
const RID = "a".repeat(32);
const undo: ArchiveUndo = { kind: "task", id: TID, version: STAMP };

const failing = (status?: number): ArchiveIo => ({
  undoPlan: vi.fn(),
  unarchive: async () => {
    throw Object.assign(new Error("x"), status === undefined ? {} : { status });
  },
});

describe("archiveUndoFromEvent", () => {
  it("takes a request id, a kind, a UUID and a stamp with an offset", () => {
    expect(archiveUndoFromEvent({ request_id: RID, kind: "task", id: TID.toUpperCase(), version: STAMP }))
      .toEqual({ requestId: RID, undo });
  });

  it.each([
    ["no request id", { kind: "task", id: TID, version: STAMP }],
    ["another kind", { request_id: RID, kind: "member", id: TID, version: STAMP }],
    ["a path in the id", { request_id: RID, kind: "task", id: "../members", version: STAMP }],
    ["no version", { request_id: RID, kind: "task", id: TID }],
    ["a stamp with no offset", { request_id: RID, kind: "task", id: TID, version: "2026-11-07T10:00:00" }],
    ["a token", { request_id: RID, kind: "task", id: TID, version: STAMP, token: "t" }],
  ])("refuses %s", (_name, value) => {
    // Mutation: accept any id -> "a path in the id" goes red. A token is
    // ignored, never carried: the result has no key for it.
    const got = archiveUndoFromEvent(value);
    if (_name === "a token") expect(got && Object.keys(got.undo)).toEqual(["kind", "id", "version"]);
    else expect(got).toBeNull();
  });
});

describe("runArchiveUndo", () => {
  it("sends the version as If-Match and reads done", async () => {
    const io: ArchiveIo = { unarchive: vi.fn(async () => ({})), undoPlan: vi.fn() };
    expect(await runArchiveUndo(io, undo)).toBe("done");
    expect(io.unarchive).toHaveBeenCalledWith("task", TID, STAMP);
  });

  it("a 412 reads stale, so the member learns it changed since", async () => {
    // Mutation: treat a 412 as a failure that may retry -> red.
    expect(await runArchiveUndo(failing(412), undo)).toBe("stale");
  });

  it("another 4xx stops the Undo, and a 5xx or a network fault may retry", async () => {
    expect(await runArchiveUndo(failing(404), undo)).toBe("refused");
    expect(await runArchiveUndo(failing(503), undo)).toBe("failed");
    expect(await runArchiveUndo(failing(), undo)).toBe("failed");
  });

  it("a 409 may retry, because the route wrote nothing", async () => {
    // `core.transient_as_409`: a lock that an agent write holds rolls the
    // transaction back. Mutation: read a 409 as any other 4xx -> red.
    expect(await runArchiveUndo(failing(409), undo)).toBe("failed");
  });
});

describe("archiveUndoEntry", () => {
  it("is a lib/undo.ts command: one write for two clicks, then spent", async () => {
    let release!: () => void;
    const io: ArchiveIo = {
      undoPlan: vi.fn(),
      unarchive: vi.fn(() => new Promise<void>((r) => (release = r))),
    };
    const states: ArchiveUndoState[] = [];
    const entry = archiveUndoEntry(io, undo, "archived #7", (s) => states.push(s));
    const a = entry.undo();
    const b = entry.undo();
    expect(a).toBe(b);
    release();
    await a;
    await entry.undo();
    expect(io.unarchive).toHaveBeenCalledTimes(1);
    expect(states).toEqual(["busy", "done"]);
    expect(entry.label).toBe("archived #7");
  });

  it("after a 412 the entry is dead and writes nothing more", async () => {
    // Mutation: leave the entry live after a 412 -> a second write -> red.
    const io = failing(412);
    const spy = vi.spyOn(io, "unarchive");
    const states: ArchiveUndoState[] = [];
    const entry = archiveUndoEntry(io, undo, "x", (s) => states.push(s));
    await entry.undo();
    await entry.undo();
    expect(spy).toHaveBeenCalledTimes(1);
    expect(states).toEqual(["busy", "stale"]);
  });

  it("after a network fault the member may try again", async () => {
    const io = failing();
    const spy = vi.spyOn(io, "unarchive");
    const entry = archiveUndoEntry(io, undo, "x", () => undefined);
    await entry.undo();
    await entry.undo();
    expect(spy).toHaveBeenCalledTimes(2);
  });

  it("after a 409 the entry stays live, and the button stays", async () => {
    // Mutation: spend the entry on a 409 -> one write for two clicks -> red.
    const io = failing(409);
    const spy = vi.spyOn(io, "unarchive");
    const states: ArchiveUndoState[] = [];
    const entry = archiveUndoEntry(io, undo, "x", (s) => states.push(s));
    await entry.undo();
    await entry.undo();
    expect(spy).toHaveBeenCalledTimes(2);
    expect(states).toEqual(["busy", "failed", "busy", "failed"]);
  });
});

describe("browserArchiveIo", () => {
  it("posts to the session proxy with If-Match and no other credential", async () => {
    const fetchFn = vi.fn(async () => new Response("{}", { status: 200 }));
    await browserArchiveIo(fetchFn as unknown as typeof fetch).unarchive("project", TID, STAMP);
    expect(fetchFn).toHaveBeenCalledWith(`/api/projects/nodes/${TID}/unarchive`, {
      method: "POST",
      credentials: "same-origin",
      headers: { "If-Match": STAMP },
    });
    expect(unarchivePath("task", TID)).toBe(`/api/projects/tasks/${TID}/unarchive`);
  });

  it("a 412 throws with its status, so the command reads stale", async () => {
    const fetchFn = vi.fn(async () => new Response("{}", { status: 412 }));
    const io = browserArchiveIo(fetchFn as unknown as typeof fetch);
    expect(await runArchiveUndo(io, undo)).toBe("stale");
  });

  // Mutation: raise no event, or raise it after a refusal → red.
  it("tells an open Projects screen to read again, only after a plan went back", async () => {
    const win = new EventTarget();
    const heard: string[] = [];
    win.addEventListener("cc-projects-changed", (e) => heard.push((e as CustomEvent).detail.eventId));
    vi.stubGlobal("window", win);
    try {
      const io = (status: number) => {
        vi.stubGlobal("fetch", async () => new Response('{"left":[]}', { status }));
        return browserArchiveIo();
      };
      expect(await runArchiveUndo(io(409), { kind: "plan", id: TID, version: "" })).toBe("failed");
      expect(heard).toEqual([]);
      expect(await runArchiveUndo(io(200), { kind: "plan", id: TID, version: "" })).toBe("done");
      expect(heard).toEqual([`undo-plan-${TID}`]);
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("a 409 from the proxy reads failed, so the member may try again", async () => {
    const fetchFn = vi.fn(async () => new Response("{}", { status: 409 }));
    const io = browserArchiveIo(fetchFn as unknown as typeof fetch);
    expect(await runArchiveUndo(io, undo)).toBe("failed");
  });
});

// ── The receipt line ─────────────────────────────────────────────────────

const card: PendingConfirmation = {
  key: RID,
  title: "Archive this task?",
  detail: "#7 Fix the extruder · 1 task archived",
  requestId: RID,
};
const run = (actions: ConfirmationAction[], from: ConfirmationQueueState = EMPTY_CONFIRMATIONS) =>
  actions.reduce(confirmationReducer, from);
const approved = run([
  { type: "requested", value: { request_id: RID, title: card.title, detail: card.detail } },
  { type: "answering", key: RID, label: card.detail!, intent: "approved", afterId: "m1" },
  settleAnswer(card, "ok"),
]);
const offered = run([{ type: "undoOffered", requestId: RID, undo }], approved);
const draw = (s: ConfirmationQueueState, onUndoArchive?: (key: string) => void) =>
  renderToStaticMarkup(createElement(ConfirmationReceipts, { receipts: s.receipts, onUndoArchive }));

describe("the receipt of an approved archive", () => {
  it("offers Undo only after the server named its row", () => {
    // Mutation: draw Undo on every approved line -> red.
    expect(draw(approved, () => undefined)).not.toContain("data-confirmation-undo");
    expect(draw(offered, () => undefined)).toContain(`data-confirmation-undo="${RID}"`);
    expect(draw(offered)).not.toContain("data-confirmation-undo");
  });

  it("a request id of another chat attaches nothing", () => {
    // Mutation: attach to the newest line -> red.
    const elsewhere = run([{ type: "undoOffered", requestId: "b".repeat(32), undo }], approved);
    expect(elsewhere).toEqual(approved);
    expect(run([{ type: "reset" }], offered).receipts).toEqual([]);
  });

  it("a rejected card never offers it", () => {
    const rejected = run([
      { type: "requested", value: { request_id: RID, title: card.title, detail: card.detail } },
      { type: "answering", key: RID, label: card.detail!, intent: "rejected", afterId: "m1" },
      settleAnswer(card, "ok"),
      { type: "undoOffered", requestId: RID, undo },
    ]);
    expect(rejected.receipts[0].archive).toBeUndefined();
  });

  it("says what the Undo did, and a 412 says it changed since", () => {
    const at = (state: ArchiveUndoState) =>
      run([{ type: "undoState", key: RID, state }], offered).receipts.map(receiptText)[0];
    expect(at("busy")).toBe(`Restoring… ${card.detail}`);
    expect(at("done")).toBe(`Restored · ${card.detail}`);
    expect(at("stale")).toBe(`Approved · ${card.detail}. ${STALE_MESSAGE}`);
    // A refused Undo names the next step: the Archive view.
    expect(at("refused")).toBe(
      `Approved · ${card.detail}. Undo could not restore it. Restore it from the Archive view.`,
    );
    const stale = run([{ type: "undoState", key: RID, state: "stale" }], offered);
    expect(draw(stale, () => undefined)).not.toContain("data-confirmation-undo");
    const failed = run([{ type: "undoState", key: RID, state: "failed" }], offered);
    expect(draw(failed, () => undefined)).toContain("data-confirmation-undo");
  });
});

// WS-39 EM-5 (`project_management_app.md` §13.10.7 rule 6): the Undo of a saved plan.
describe("the Undo of a plan card", () => {
  const PLAN = { kind: "plan" as const, id: TID, version: "" };
  const io = (undoPlan: ArchiveIo["undoPlan"]): ArchiveIo => ({ unarchive: vi.fn(), undoPlan });

  it("reads the event with no version, and a bad id offers nothing", () => {
    expect(archiveUndoFromEvent({ request_id: RID, kind: "plan", id: TID })).toEqual({ requestId: RID, undo: PLAN });
    expect(archiveUndoFromEvent({ request_id: RID, kind: "plan", id: "../tasks" })).toBeNull();
  });

  // Mutation: send the plan to the unarchive route → red.
  it("posts the plan id to the one undo route", async () => {
    const fetchFn = vi.fn(async () => new Response(JSON.stringify({ left: [] }), { status: 200 }));
    vi.stubGlobal("fetch", fetchFn);
    try {
      expect(await runArchiveUndo(browserArchiveIo(), PLAN)).toBe("done");
    } finally {
      vi.unstubAllGlobals();
    }
    expect(fetchFn).toHaveBeenCalledWith("/api/projects/plan/undo", expect.objectContaining({
      method: "POST", body: JSON.stringify({ plan_id: TID }),
    }));
  });

  // The join with EM-3. Mutation: a second fetch of the route in this file, or a second text → red.
  it("is the one client and the one text of the Projects screens", async () => {
    const answer = { left: [{ id: TID, title: "Test it", reason: "changed", message: "Somebody changed it after the plan." }], hidden: 2 };
    const client = vi.spyOn(projectsApi, "undoPlan").mockResolvedValue(answer as never);
    const heard: [ArchiveUndoState, string | undefined][] = [];
    try {
      await archiveUndoEntry(browserArchiveIo(), PLAN, "x", (s, said) => heard.push([s, said])).undo();
      expect(client).toHaveBeenCalledWith(TID);
    } finally {
      client.mockRestore();
    }
    const said = undoToast(answer as never).title;
    expect(heard).toEqual([["busy", undefined], ["partly", said]]);
    const lines = run([{ type: "undoOffered", requestId: RID, undo: PLAN }, { type: "undoState", key: RID, state: "partly", said }], approved).receipts.map(receiptText);
    expect(lines[0]).toBe(`${card.detail}. ${said}`);
    expect(said).toContain("Test it: Somebody changed it after the plan.");
  });

  // Mutation: undo with no drop of the cache → an open screen paints the old plan → red.
  it("drops each cached Projects read", async () => {
    vi.stubGlobal("fetch", async () => new Response('{"left":[]}', { status: 200 }));
    const key = projectsKey("nodes/n1/plan");
    const fresh = () => { const e = peek(key); return !!e && isFresh(e, Date.now()); };
    put(key, { on: true });
    try {
      expect(fresh()).toBe(true);
      await runArchiveUndo(browserArchiveIo(), PLAN);
      expect(fresh()).toBe(false);
    } finally {
      vi.unstubAllGlobals();
    }
  });

  // Mutation: read each 409 as "try again" → an expired plan offers Undo for ever → red.
  it("says when work stays, when it is too late, and when to try again", async () => {
    const fails = (status: number, error?: string) => io(async () => {
      throw Object.assign(new Error("no"), { status, detail: { error } });
    });
    const left = await runArchiveUndo(io(async () => ({ left: [{ id: TID }] })), PLAN);
    expect(left).toBe("partly");
    expect(await runArchiveUndo(fails(409, "undo_expired"), PLAN)).toBe("refused");
    expect(await runArchiveUndo(fails(404), PLAN)).toBe("refused");
    expect(await runArchiveUndo(fails(409), PLAN)).toBe("failed");
    expect(await runArchiveUndo(fails(503), PLAN)).toBe("failed");
    expect(archiveUndoText("done", "Plan for Website", "plan")).toBe("Plan for Website. Undone.");
    expect(archiveUndoText("done", "Launch", "task")).toBe("Restored · Launch");
  });
});
