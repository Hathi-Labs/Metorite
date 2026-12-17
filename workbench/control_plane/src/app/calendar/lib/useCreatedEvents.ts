"use client";

/**
 * The events that I make in Metorite, on the grid at once (MEET-2).
 *
 * `create` draws the event with "Sending invites…" before the gateway answers, then swaps it
 * for the row of the answer. A failed create removes the drawn event and says why. A failed SEND
 * keeps the event: the row comes back as `failed`, and "Try again" calls the route made for it.
 * No call repeats a create. The read of the grid (`refresh`) brings the stored row, and the
 * local copy leaves when the read holds the same state.
 *
 * MEET-3: `change` and `cancel` draw the meeting as pending at once, then send ONE request. A
 * cancel that went hides the row until the read no longer holds it. `preview` draws a dragged
 * meeting at its new time while the confirm waits, and `unpreview` puts it back.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { readExternal, type ExternalView } from "./externalEntries";
import { movedView, type MeetingPatch } from "./meetingChange";
import { cancelEntry, createEntry, inviteErrorLine, sendAgain, updateEntry, type MeetingBody } from "./meetingSend";

const LOCAL = "local-";
/** Matches meetings.STALE_PENDING_MINUTES on the server (2 minutes). */
export const STUCK_AFTER_MS = 2 * 60 * 1000;

export interface Say {
  (variant: "success" | "error", title: string): void;
}

/** A drawn event from the body of the request, before the gateway answers. */
export function draftView(id: string, body: MeetingBody): ExternalView | null {
  return readExternal({
    id,
    kind: "event",
    source: "metorite",
    is_mine: true,
    title: body.title,
    all_day: !!body.start_date,
    starts_at: body.starts_at,
    ends_at: body.ends_at,
    start_date: body.start_date,
    end_date: body.end_date,
    status: "confirmed",
    busy: true,
    location: body.location,
    conference_url: body.call === "link" ? body.conference_url : null,
    invite_state: body.connection_id ? "pending" : null,
    call: body.call === "none" ? null : body.call,
  });
}

/** The server's views, and my local ones that the server does not hold yet. */
export function mergeCreated(
  server: readonly ExternalView[],
  local: Readonly<Record<string, ExternalView>>,
  inFlight: ReadonlySet<string> = new Set(),
): ExternalView[] {
  // A local copy of a row that the server holds wins only while its request
  // is in flight (review P1): after that, the server's state is the truth.
  const extra = Object.values(local).filter((v) => {
    const held = server.find((s) => s.id === v.id);
    return !held || (inFlight.has(v.id) && held.meeting?.state !== v.meeting?.state);
  });
  if (extra.length === 0) return server as ExternalView[];
  const ids = new Set(extra.map((v) => v.id));
  return [...server.filter((s) => !ids.has(s.id)), ...extra].sort(
    (a, b) => Number(b.allDay) - Number(a.allDay) || a.startDate.localeCompare(b.startDate) || a.startMs - b.startMs,
  );
}

/** The view of a meeting while its change goes: the new values, pending. */
export function changingView(current: ExternalView, patch: MeetingPatch): ExternalView {
  const moved = movedView(current, patch);
  const meeting = current.meeting
    ? {
        ...current.meeting,
        state: "pending" as const,
        error: null,
        guests: patch.guests ? patch.guests.map((g) => g.email) : current.meeting.guests,
      }
    : current.meeting;
  return {
    ...moved,
    title: patch.title ?? current.title,
    location: patch.location === undefined ? current.location : patch.location,
    pending: true,
    meeting,
  };
}

/** The pending rows seen for 2 minutes or more, not counting a row that is being tried again. */
export function stuckIds(
  pending: readonly string[],
  since: Readonly<Record<string, number>>,
  now: number,
  inFlight: ReadonlySet<string>,
): Set<string> {
  return new Set(pending.filter((id) => !inFlight.has(id) && since[id] !== undefined && now - since[id] >= STUCK_AFTER_MS));
}

export function useCreatedEvents(server: ExternalView[], refresh: () => void, say: Say) {
  const [local, setLocal] = useState<Record<string, ExternalView>>({});
  const counter = useRef(0);
  const busy = useRef(new Set<string>());
  const [inFlight, setInFlight] = useState<ReadonlySet<string>>(() => new Set());
  const mark = useCallback((id: string, on: boolean) => {
    setInFlight((s) => {
      const next = new Set(s);
      if (on) next.add(id);
      else next.delete(id);
      return next;
    });
  }, []);

  const put = useCallback((view: ExternalView) => setLocal((m) => ({ ...m, [view.id]: view })), []);
  const drop = useCallback(
    (id: string) =>
      setLocal((m) => {
        if (!(id in m)) return m;
        const { [id]: _gone, ...rest } = m;
        return rest;
      }),
    [],
  );

  // A local copy leaves when the read holds the same state.
  useEffect(() => {
    setLocal((m) => {
      let next = m;
      for (const v of Object.values(m)) {
        const held = server.find((s) => s.id === v.id);
        if (held && !busy.current.has(v.id)) {
          if (next === m) next = { ...m };
          delete next[v.id];
        }
      }
      return next;
    });
    // A Try again that answered stays shown until this read (no flicker back).
    setInFlight((f) => {
      const keep = [...f].filter((id) => busy.current.has(id));
      return keep.length === f.size ? f : new Set(keep);
    });
  }, [server]);

  // A meeting that the server still holds as pending: read again in a few
  // seconds, for 2 minutes. After that it is "stuck": one line and Try again,
  // and no more reads (review P2).
  const pendingIds = useMemo(
    () => server.filter((v) => v.meeting?.state === "pending" && !v.id.startsWith(LOCAL)).map((v) => v.id),
    [server],
  );
  const pendingKey = pendingIds.join(",");
  // When this page first saw each pending row: stamped in an effect, with the clock of that moment.
  const [pendingSince, setPendingSince] = useState<Readonly<Record<string, number>>>({});
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const at = Date.now();
    setPendingSince((m) => {
      const next: Record<string, number> = {};
      for (const id of pendingKey ? pendingKey.split(",") : []) next[id] = m[id] ?? at;
      const same = Object.keys(next).length === Object.keys(m).length && Object.keys(next).every((id) => m[id] === next[id]);
      return same ? m : next;
    });
    setNow(at);
  }, [pendingKey]);
  // A row that is being tried again is not stuck while it runs.
  const stuck = stuckIds(pendingIds, pendingSince, now, inFlight);
  const waiting = pendingIds.some((id) => !stuck.has(id));
  useEffect(() => {
    if (!waiting) return;
    const t = setTimeout(() => {
      setNow(Date.now());
      refresh();
    }, 4000);
    return () => clearTimeout(t);
  }, [waiting, server, now, refresh]);
  const stuckKey = [...stuck].sort().join(",");

  const create = useCallback(
    async (body: MeetingBody) => {
      const tempId = `${LOCAL}${++counter.current}`;
      const draft = draftView(tempId, body);
      if (draft) put(draft);
      const out = await createEntry(body);
      drop(tempId);
      if (out.kind === "error") {
        say("error", out.message);
        // The result may be unknown: a read shows the truth.
        if (out.unknown) refresh();
        return;
      }
      const view = readExternal(out.entry);
      if (view) put(view);
      refresh();
    },
    [put, drop, say, refresh],
  );

  const retry = useCallback(
    async (id: string, current: ExternalView) => {
      if (busy.current.has(id) || !current.meeting) return;
      busy.current.add(id);
      mark(id, true);
      put({ ...current, pending: true, meeting: { ...current.meeting, state: "pending", error: null } });
      const out = await sendAgain(id);
      busy.current.delete(id);
      if (out.kind === "error") {
        mark(id, false);
        // Never put the old row back: a 409 can mean that the invite went.
        say("error", out.message);
        drop(id);
        refresh();
        return;
      }
      const view = readExternal(out.entry);
      if (view) put(view);
      refresh();
    },
    [put, drop, mark, say, refresh],
  );

  // A meeting whose cancel went: hidden until the read no longer holds it.
  const [gone, setGone] = useState<ReadonlySet<string>>(() => new Set());
  useEffect(() => {
    setGone((g) => {
      const keep = [...g].filter((id) => server.some((s) => s.id === id));
      return keep.length === g.size ? g : new Set(keep);
    });
  }, [server]);

  const send = useCallback(
    async (id: string, shown: ExternalView, call: () => ReturnType<typeof updateEntry>, done: string) => {
      if (busy.current.has(id)) return;
      busy.current.add(id);
      mark(id, true);
      put(shown);
      const out = await call();
      busy.current.delete(id);
      if (out.kind === "error") {
        mark(id, false);
        say("error", out.message);
        drop(id);
        refresh();
        return;
      }
      const view = out.entry ? readExternal(out.entry) : null;
      if (view) put(view);
      else {
        mark(id, false);
        drop(id);
        setGone((g) => new Set([...g, id]));
      }
      if (view?.meeting?.state === "failed") say("error", inviteErrorLine(view.meeting.error));
      else say("success", view?.meeting?.state === "pending" ? "The change is on its way" : done);
      refresh();
    },
    [put, drop, mark, say, refresh],
  );

  /** One change of a sent meeting (rule 14). The caller asked the confirm first. */
  const change = useCallback(
    (current: ExternalView, patch: MeetingPatch) =>
      send(current.id, changingView(current, patch), () => updateEntry(current.id, patch), "Update sent"),
    [send],
  );

  /** The cancel of a sent meeting (rule 18). The caller asked the confirm first. */
  const cancel = useCallback(
    (current: ExternalView) =>
      send(
        current.id,
        { ...current, cancelled: true, pending: true, meeting: current.meeting ? { ...current.meeting, state: "pending", error: null } : current.meeting },
        () => cancelEntry(current.id),
        "Meeting cancelled",
      ),
    [send],
  );

  /** A dragged meeting at its new time, while the confirm waits. */
  const [moved, setMoved] = useState<Readonly<Record<string, ExternalView>>>({});
  const preview = useCallback((view: ExternalView) => setMoved((m) => ({ ...m, [view.id]: view })), []);
  const unpreview = useCallback(
    (id: string) =>
      setMoved((m) => {
        if (!(id in m)) return m;
        const { [id]: _back, ...rest } = m;
        return rest;
      }),
    [],
  );

  const views = useMemo(() => {
    const merged = mergeCreated(server, local, inFlight)
      .filter((v) => !gone.has(v.id))
      .map((v) => moved[v.id] ?? v);
    if (!stuckKey) return merged;
    const ids = new Set(stuckKey.split(","));
    return merged.map((v) => (ids.has(v.id) && v.meeting ? { ...v, meeting: { ...v.meeting, stuck: true } } : v));
  }, [server, local, inFlight, stuckKey, gone, moved]);
  return { views, create, retry, change, cancel, preview, unpreview };
}
