"use client";

/**
 * The events that I make in Metorite, on the grid at once (MEET-2).
 *
 * `create` draws the event with "Sending invites…" before the gateway answers, then swaps it
 * for the row of the answer. A failed create removes the drawn event and says why. A failed SEND
 * keeps the event: the row comes back as `failed`, and "Try again" calls the route made for it.
 * No call repeats a create. The read of the grid (`refresh`) brings the stored row, and the
 * local copy leaves when the read holds the same state.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { readExternal, type ExternalView } from "./externalEntries";
import { createEntry, sendAgain, type MeetingBody } from "./meetingSend";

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
  const pendingSince = useRef(new Map<string, number>());
  const [now, setNow] = useState(() => Date.now());
  const pendingIds = server.filter((v) => v.meeting?.state === "pending" && !v.id.startsWith(LOCAL)).map((v) => v.id);
  for (const id of pendingIds) if (!pendingSince.current.has(id)) pendingSince.current.set(id, now);
  for (const id of [...pendingSince.current.keys()]) if (!pendingIds.includes(id)) pendingSince.current.delete(id);
  const stuck = new Set(pendingIds.filter((id) => now - (pendingSince.current.get(id) ?? now) >= STUCK_AFTER_MS));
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

  const views = useMemo(() => {
    const merged = mergeCreated(server, local, inFlight);
    if (!stuckKey) return merged;
    const ids = new Set(stuckKey.split(","));
    return merged.map((v) => (ids.has(v.id) && v.meeting ? { ...v, meeting: { ...v.meeting, stuck: true } } : v));
  }, [server, local, inFlight, stuckKey]);
  return { views, create, retry };
}
