// MEET-3: the words and the body of a change or a cancel of a sent meeting.
import { readFileSync } from "node:fs";
import { describe, expect, it, vi } from "vitest";

import { readExternal, type ExternalView } from "./externalEntries";
import {
  KEEP_AS_IT_WAS,
  SEND_UPDATE,
  canCancel,
  canChange,
  cancelConfirm,
  changeConfirm,
  formFromView,
  isTimeOnly,
  movePatch,
  movedView,
  patchOf,
  peopleToTell,
  updateLabel,
} from "./meetingChange";
import { CANCELLED_LINE, CANCEL_FAILED_LINE, CANCELLING_LINE, cancelEntry, inviteStateLine, updateEntry } from "./meetingSend";
import { changingView } from "./useCreatedEvents";

const meetingRow = (over: Record<string, unknown> = {}): ExternalView => {
  const v = readExternal({
    id: "e1",
    kind: "event",
    source: "metorite",
    is_mine: true,
    title: "Plan review",
    all_day: false,
    starts_at: "2026-12-14T14:30:00Z",
    ends_at: "2026-12-14T15:00:00Z",
    status: "confirmed",
    busy: true,
    notes: "Bring the numbers",
    invite_state: "sent",
    call: "meet",
    guests: ["ada@example.com", "bo@example.com"],
    send_from: "me@gmail.com",
    ...over,
  });
  if (!v) throw new Error("no view");
  return v;
};

describe("who gets mail", () => {
  it("counts the guests before and after, each once, in any case", () => {
    expect(peopleToTell(["Ada@example.com", "bo@example.com"], ["ada@example.com", "cy@example.com"])).toBe(3);
    expect(peopleToTell([], [])).toBe(0);
  });

  it("says Send update to 1 person, and to 3 people", () => {
    expect(updateLabel(1)).toBe("Send update to 1 person");
    expect(updateLabel(3)).toBe("Send update to 3 people");
  });

  it("asks about the new time for a move, and about the change for any other change", () => {
    const v = meetingRow();
    const move = movePatch(v, Date.parse("2026-12-14T16:00:00Z"), "2026-12-14T16:00:00Z", "UTC");
    expect(move).not.toBeNull();
    const words = changeConfirm(v, move!);
    expect(words.title).toBe("Tell 2 people about the new time?");
    expect([words.confirmLabel, words.cancelLabel]).toEqual([SEND_UPDATE, KEEP_AS_IT_WAS]);
    const renamed = changeConfirm(v, { title: "New name" });
    expect(renamed.title).toBe("Tell 2 people about the change?");
    expect(renamed.subject).toBe("New name");
    // A removed guest and a new guest both get mail.
    const swap = changeConfirm(v, { guests: [{ email: "ada@example.com" }, { email: "cy@example.com" }] });
    expect(swap.title).toBe("Tell 3 people about the change?");
  });

  it("names the people in the cancel: Cancel and tell 2 people", () => {
    const words = cancelConfirm(meetingRow());
    expect(words.confirmLabel).toBe("Cancel and tell 2 people");
    expect(words.cancelLabel).toBe(KEEP_AS_IT_WAS);
    expect(words.body).toContain("me@gmail.com");
  });
});

describe("the body of a change", () => {
  it("starts the window with the values of the meeting", () => {
    const f = formFromView(meetingRow(), "UTC");
    expect([f.title, f.date, f.start, f.end, f.notes]).toEqual(["Plan review", "2026-12-14", "14:30", "15:00", "Bring the numbers"]);
    expect(f.guestsText).toBe("ada@example.com, bo@example.com");
  });

  it("sends only what changed, and nothing for no change", () => {
    const before = formFromView(meetingRow(), "UTC");
    expect(patchOf(before, before, "UTC")).toBeNull();
    expect(patchOf(before, { ...before, title: "New" }, "UTC")).toEqual({ title: "New" });
    const moved = patchOf(before, { ...before, start: "16:00", end: "16:30" }, "UTC");
    expect(moved).toEqual({ starts_at: "2026-12-14T16:00:00+00:00", ends_at: "2026-12-14T16:30:00+00:00", tz: "UTC" });
    expect(isTimeOnly(moved!)).toBe(true);
  });

  it("sends the whole guest list only when the set changed", () => {
    const before = formFromView(meetingRow(), "UTC");
    expect(patchOf(before, { ...before, guestsText: "BO@example.com; ada@example.com" }, "UTC")).toBeNull();
    expect(patchOf(before, { ...before, guestsText: "ada@example.com" }, "UTC")).toEqual({ guests: [{ email: "ada@example.com" }] });
  });

  it("keeps the length of a dragged meeting", () => {
    const v = meetingRow();
    const p = movePatch(v, Date.parse("2026-12-15T09:00:00Z"), "2026-12-15T09:00:00Z", "UTC")!;
    expect(p.ends_at).toBe("2026-12-15T09:30:00.000Z");
    expect(movedView(v, p).startMs).toBe(Date.parse("2026-12-15T09:00:00Z"));
    expect(movePatch(v, v.startMs, "2026-12-14T14:30:00Z", "UTC")).toBeNull();
  });

  it("draws a change at once as pending, with the new values", () => {
    const shown = changingView(meetingRow(), { title: "New", guests: [{ email: "cy@example.com" }] });
    expect([shown.title, shown.meeting?.state, shown.meeting?.guests]).toEqual(["New", "pending", ["cy@example.com"]]);
  });
});

describe("when a change or a cancel is offered", () => {
  it("offers both on a sent meeting, and neither on a send in flight", () => {
    expect([canChange(meetingRow()), canCancel(meetingRow())]).toEqual([true, true]);
    const pending = meetingRow({ invite_state: "pending" });
    expect([canChange(pending), canCancel(pending)]).toEqual([false, false]);
  });

  it("offers no cancel mail for a send that never left", () => {
    expect(canCancel(meetingRow({ invite_state: "failed", invite_error: "needs_permission" }))).toBe(false);
    expect(canChange(meetingRow({ invite_state: "failed", invite_error: "changed_at_provider" }))).toBe(true);
  });

  it("offers a cancel when a later send failed before it left, as the server does", () => {
    const later = meetingRow({ invite_state: "failed", invite_error: "not_connected", at_provider: true });
    expect(canCancel(later)).toBe(true);
    expect(canCancel(meetingRow({ invite_state: "pending", at_provider: true }))).toBe(false);
  });

  it("drops a meeting that the provider cancelled, and keeps one that waits or failed", () => {
    const wire = (state: string) => ({
      id: "e2", kind: "event", source: "metorite", is_mine: true, title: "T", all_day: false,
      starts_at: "2026-12-14T14:30:00Z", ends_at: "2026-12-14T15:00:00Z", status: "cancelled",
      busy: true, invite_state: state, call: "meet", guests: [], send_from: null,
    });
    expect(readExternal(wire("sent"))).toBeNull();
    expect(readExternal(wire("pending"))?.cancelled).toBe(true);
    expect(readExternal(wire("failed"))?.cancelled).toBe(true);
  });

  it("draws my cancelled meeting struck, with the state of its cancel", () => {
    const v = meetingRow({ status: "cancelled", invite_state: "pending" });
    expect(v.cancelled).toBe(true);
    expect([canChange(v), canCancel(v)]).toEqual([false, false]);
    expect(inviteStateLine("pending", null, false, true)).toBe(CANCELLING_LINE);
    expect(inviteStateLine("failed", "server_error", false, true)).toBe(CANCEL_FAILED_LINE);
    expect(inviteStateLine("sent", null, false, true)).toBe(CANCELLED_LINE);
    // A cancelled synced copy is still gone.
    expect(readExternal({ id: "x", kind: "external", source: "google", status: "cancelled", all_day: false })).toBeNull();
  });
});

describe("the wire of a change and a cancel", () => {
  const reply = (status: number, body: unknown = null) =>
    vi.fn(async () => new Response(body === null ? null : JSON.stringify(body), { status })) as unknown as typeof fetch;

  it("PATCHes one change and reads the row", async () => {
    const f = reply(200, { id: "e1", invite_state: "sent" });
    const out = await updateEntry("e1", { title: "New" }, f);
    expect(out).toEqual({ kind: "ok", entry: { id: "e1", invite_state: "sent" } });
    const [url, init] = (f as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
    expect([url, init.method, init.body]).toEqual(["/api/tasks/calendar/entries/e1", "PATCH", '{"title":"New"}']);
  });

  it("reads a 204 cancel as gone, and a 200 cancel as the row that waits", async () => {
    expect(await cancelEntry("e1", reply(204))).toEqual({ kind: "ok", entry: null });
    expect(await cancelEntry("e1", reply(200, { id: "e1", status: "cancelled" }))).toEqual({
      kind: "ok",
      entry: { id: "e1", status: "cancelled" },
    });
    const refused = await updateEntry("e1", {}, reply(409, { detail: "Change or cancel a sent meeting in Google or Outlook for now." }));
    expect(refused).toEqual({ kind: "error", message: "Change or cancel a sent meeting in Google or Outlook for now." });
  });
});

describe("the surfaces (source fences)", () => {
  const read = (p: string) => readFileSync(new URL(p, import.meta.url), "utf8");

  it("asks the confirm before a change goes, and Keep as it was sends nothing", () => {
    const modal = read("../components/NewEventModal.tsx");
    expect(modal).toMatch(/changeConfirm\(edit, confirm\)/);
    expect(modal).toMatch(/onCancel=\{onClose\}/);
    expect(modal).toMatch(/import ConfirmDialog from "@\/components\/ui\/ConfirmDialog"/);
  });

  it("asks the confirm before a cancel goes", () => {
    const sheet = read("../components/ExternalSheet.tsx");
    expect(sheet).toMatch(/cancelConfirm\(entry\)/);
    expect(sheet).toMatch(/onConfirm=\{\(\) => \{\s*setCancelling\(false\);\s*onCancelMeeting\(entry\)/);
  });

  it("moves a dragged meeting only through the confirm, and back on Keep as it was", () => {
    const grid = read("../components/TimeGrid.tsx");
    const drop = grid.slice(grid.indexOf("const handleDrop"), grid.indexOf("const dropReminder"));
    expect(drop.indexOf("MEETING_DRAG_TYPE")).toBeGreaterThan(-1);
    expect(drop.indexOf("MEETING_DRAG_TYPE")).toBeLessThan(drop.indexOf("getData(DRAG_TYPE)"));
    expect(grid).toMatch(/const movable = !!onMoveMeeting && canChange\(x\)/);
    const view = read("../CalendarView.tsx");
    expect(view).toMatch(/onCancel=\{\(\) => \{\s*unpreviewMeeting\(moveAsk\.view\.id\);\s*setMoveAsk\(null\);\s*\}\}/);
  });
});
