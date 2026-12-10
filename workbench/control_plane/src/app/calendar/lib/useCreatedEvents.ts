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
export function mergeCreated(server: readonly ExternalView[], local: Readonly<Record<string, ExternalView>>): ExternalView[] {
  const extra = Object.values(local).filter((v) => {
    const held = server.find((s) => s.id === v.id);
    return !held || held.meeting?.state !== v.meeting?.state;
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
        if (held && held.meeting?.state === v.meeting?.state) {
          if (next === m) next = { ...m };
          delete next[v.id];
        }
      }
      return next;
    });
  }, [server]);

  // A meeting that the server still holds as pending: read again in a few seconds.
  const waiting = server.some((v) => v.meeting?.state === "pending" && !v.id.startsWith(LOCAL));
  useEffect(() => {
    if (!waiting) return;
    const t = setTimeout(refresh, 4000);
    return () => clearTimeout(t);
  }, [waiting, server, refresh]);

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
      put({ ...current, pending: true, meeting: { ...current.meeting, state: "pending", error: null } });
      const out = await sendAgain(id);
      busy.current.delete(id);
      if (out.kind === "error") {
        say("error", out.message);
        put(current);
        refresh();
        return;
      }
      const view = readExternal(out.entry);
      if (view) put(view);
      refresh();
    },
    [put, say, refresh],
  );

  const views = useMemo(() => mergeCreated(server, local), [server, local]);
  return { views, create, retry };
}
