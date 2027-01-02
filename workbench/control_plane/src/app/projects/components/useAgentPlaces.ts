"use client";

/**
 * The places where the member can start an agent (FORGE-W5). ONE reader of
 * `GET /agent-access/connections` (`listMyAgents`) for the agent block. The rules
 * that turn rows into places are in `lib/agentBlock.ts`.
 *
 * The answer is kept for a minute in memory, so a second task card opens with
 * no wait and no jump. `null` means the read has not answered.
 *
 * FORGE-READY (§21.6): the read names the task, because a computer can have a
 * folder for one project and not for another. So each answer is kept under its
 * task, and an answer of one task never shows for another. An answer with no
 * `ready` key is the same for each task, so each card uses it, as before.
 */

import { useCallback, useEffect, useRef, useState } from "react";

import {
  MY_AGENTS_KEY,
  type MyAgents,
  type PlaceLeft,
  type PlaceScope,
  listMyAgents,
  placeScopeQuery,
} from "@/app/integrations/lib/agents";
import { subscribe } from "@/lib/dataCache";

import { type BlockPlace, type PickPlace, type ReadyPlaces, isCloudPlace, pickerPlaces, placesOf, withAliases } from "../lib/agentBlock";
import { leftOfRow, notReadyPlaces, readyMode } from "../lib/agentPlaces";

/** The part of the answer that the block reads. */
type Held = Pick<MyAgents, "connections" | "cloudPlaces"> & Partial<Pick<MyAgents, "quickStart" | "readyMode">>;

const KEEP_MS = 60_000;
/** One answer, with the number of its read. A read that started later has a higher number. */
interface Answer {
  rows: Held;
  nr: number;
}

/** The kept answers, by the query of the read. */
const kept = new Map<string, Answer & { at: number }>();
let reads = 0;
/** No answer of a read up to this number is kept: the list changed after it started. */
let forgotten = 0;

/** Forget the kept answers. A connect in another tab, a refusal, or a test, calls it. */
export function forgetPlaces(): void {
  kept.clear();
  forgotten = reads;
}

// CLD-3b: the "AI agents" page changed the list, so the kept answer is old. A
// member who adds a place there sees it in the next card at once.
subscribe(MY_AGENTS_KEY, forgetPlaces);

/** The kept answer for this read, or null. An answer of another task counts only with no `ready` key. */
function keptFor(key: string): Answer | null {
  for (const [of, answer] of kept) {
    if (Date.now() - answer.at >= KEEP_MS) kept.delete(of);
    else if (of === key || !readyMode(answer.rows.connections)) return answer;
  }
  return null;
}

/** Read the list for *scope*, and keep it, unless a later read of it answered first. It throws on a failure. */
async function readPlaces(scope: PlaceScope): Promise<Answer> {
  const nr = ++reads;
  const key = placeScopeQuery(scope);
  const rows: Held = (await listMyAgents(scope)) ?? { connections: [] };
  if (nr > forgotten && nr > (kept.get(key)?.nr ?? 0)) kept.set(key, { at: Date.now(), rows, nr });
  return { rows, nr };
}

export interface PlacesState {
  /** The connections. A session finds its name here. `null` while the first read answers. */
  places: BlockPlace[] | null;
  /** The rows of the picker: the places, and the Claude cloud place (CLD-3b). In the ready mode, no other one. */
  picker: PickPlace[] | null;
  /** FORGE-READY: the computers of the ready mode. `null` while the server sends no `ready` key. */
  ready: ReadyPlaces | null;
  /** FORGE-READY: why no agent can start at this connection now, or null. It knows the hidden rows too. */
  leftOf: (connectionId: string | null | undefined) => PlaceLeft | null;
  /** True while the server sends the `cloud_places` key (`FORGE_PLACES_ORGS`). */
  cloudOn: boolean;
  /** True while the server says `quick_start` (`FORGE_ORGS`): a machine takes a start. */
  forgeOn: boolean;
  /** READY-4: the list answered, and it does not say `ready_mode`. An empty list can say so too. */
  readyOff: boolean;
  /** True when the member has no connection and no cloud place. */
  none: boolean;
  failed: boolean;
  reload: () => void;
}

/** One answer on the screen, with the read that it is of. */
interface Read extends Answer {
  key: string;
  /** No read answered yet. A failed read after a good one keeps its rows and says nothing. */
  failed: boolean;
}

/** The newer of the two for the screen. An answer of another task goes. */
const newer = (held: Read | null, next: Read): Read => (held?.key === next.key && held.nr > next.nr ? held : next);

/** A failed read holds no list, so it says nothing about another task (task 7427). */
const stands = (read: Read, key: string): boolean =>
  read.key === key || (!read.failed && !readyMode(read.rows.connections));

/** The places for *taskId*. `reread` reads at once, gives the new places back, and throws on a failure. */
export function useAgentPlaces(
  active: boolean,
  taskId?: string,
): PlacesState & { reread: () => Promise<PlacesState> } {
  const key = placeScopeQuery(taskId ? { taskIds: [taskId] } : undefined);
  const [read, setRead] = useState<Read | null>(() => {
    const held = keptFor(key);
    return held && { key, ...held, failed: false };
  });
  const [tick, setTick] = useState(0);
  const shown = useRef(key);
  useEffect(() => {
    shown.current = key;
  }, [key]);

  useEffect(() => {
    if (!active) return;
    let live = true;
    const show = (answer: Answer) => {
      if (live) {
        setRead((held) => (held?.key === key && held.rows === answer.rows ? held : newer(held, { key, ...answer, failed: false })));
      }
    };
    const held = keptFor(key);
    if (held) show(held);
    else {
      void readPlaces(taskId ? { taskIds: [taskId] } : {})
        .then(show)
        .catch(() => {
          if (!live) return;
          setRead((last) =>
            last && !last.failed && stands(last, key) ? last : { key, rows: { connections: [] }, nr: 0, failed: true },
          );
        });
    }
    return () => {
      live = false;
    };
  }, [active, tick, key, taskId]);

  const reload = useCallback(() => {
    forgetPlaces();
    setTick((n) => n + 1);
  }, []);

  const reread = useCallback(async () => {
    forgetPlaces();
    const answer = await readPlaces(taskId ? { taskIds: [taskId] } : {});
    // The member can be on another task now.
    if (shown.current === key) setRead((held) => newer(held, { key, ...answer, failed: false }));
    return placesState(answer.rows, false, reload);
  }, [key, taskId, reload]);

  const now = read && stands(read, key) ? read : null;
  return { ...placesState(now?.rows ?? null, now?.failed ?? false, reload), reread };
}

/** What the block reads from the answer. Pure, so a test runs it. */
export function placesState(rows: Held | null, failed: boolean, reload: () => void): PlacesState {
  const picker = rows === null ? null : pickerPlaces(rows.connections, rows.cloudPlaces);
  return {
    // The picker gets no alias: its rows stay as they were (FORGE-8d-1).
    places: rows === null ? null : withAliases(placesOf(rows.connections), rows.connections),
    picker,
    ready: readyMode(rows?.connections)
      ? {
          places: (picker ?? []).filter((p): p is BlockPlace => !isCloudPlace(p)),
          notReady: notReadyPlaces(rows?.connections),
        }
      : null,
    leftOf: (id) => (id ? leftOfRow(rows?.connections.find((row) => row.id === id)) : null),
    cloudOn: rows?.cloudPlaces !== undefined,
    forgeOn: rows?.quickStart === true,
    readyOff: rows !== null && !failed && !rows.readyMode,
    none: rows !== null && rows.connections.length === 0 && picker?.length === 0 && !failed,
    failed,
    reload,
  };
}
