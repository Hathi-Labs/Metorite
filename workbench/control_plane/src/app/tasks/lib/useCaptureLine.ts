"use client";

/**
 * The capture line, live half (WS-64 PF-3, `one_projects_app.md` §9f.6).
 *
 * One hook for each capture box. It asks for the guess after a pause in the
 * typing, it drops an answer that is late, and it holds the picks of the
 * member. `captureLine.ts` holds the rules, and `CaptureLine.tsx` draws them.
 *
 * ⚠️ **The line shows only after the route answered 200 once.** With
 * `PLAIN_FLOW_ORGS` off the route answers 404. The hook then asks no more, and
 * the box keeps its controls of today.
 *
 * ⚠️ **Enter never waits (item 4).** `file()` takes the line as it stands. With
 * no answer yet, the task goes to To sort.
 */
import { type ClipboardEvent, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";

import { ProjectsApiError, projectsApi } from "@/app/projects/lib/api";
import type { PickerRow } from "@/app/projects/lib/assignees";
import type { MyTaskAdd } from "@/app/projects/lib/myTasks";
import type { ProjectNode } from "@/app/projects/lib/tree";
import { useAccess } from "@/components/AccessProvider";

import {
  type CaptureLineState,
  type GuessAnswer,
  type HeldGuess,
  type LinePerson,
  type LinePick,
  GUESS_LIMIT_MS,
  GUESS_WAIT_MS,
  askGuess,
  dayOf,
  isFragmentOf,
  pickFor,
  guessText,
  lineOf,
  linesOf,
  personNamed,
  personWords,
} from "./captureLine";
import { captureDestinations, destinations, useCompanyTree } from "./companyTree";
import type { LensArea } from "./lens";
import { type CaptureDestination, openHashQuery, parseProjectToken, stripOpenHash } from "./quickAdd";
import { type FileResult, useTaskStore } from "./taskStore";
import type { MyTasksProject, TaskAttachment } from "./types";

/** What the route said about the flag, for this page load. Null before the first answer. */
let supported: boolean | null = null;
const flagListeners = new Set<() => void>();
function setSupported(next: boolean): void {
  if (supported === next) return;
  supported = next;
  flagListeners.forEach((l) => l());
}
const subscribeFlag = (l: () => void) => {
  flagListeners.add(l);
  return () => void flagListeners.delete(l);
};
const useSupported = () => useSyncExternalStore(subscribeFlag, () => supported, () => null);

/** Did the flag answer yes the last time in this browser? Then To sort waits a moment for the route, and the list does not flash. */
const SEEN_KEY = "cc.tasks.plainFlow";
const seenBefore = () => {
  try {
    return window.localStorage.getItem(SEEN_KEY) === "1";
  } catch {
    return false;
  }
};

/**
 * PF-4 — is the plain flow on? "asking" only when it was on before and the
 * route has not answered yet. *words* is any text to ask the route with, and
 * null asks nothing.
 */
export function usePlainFlow(words: string | null): "on" | "off" | "asking" {
  const live = useTaskStore((s) => s.backend) === "live";
  const known = useSupported();
  const [failed, setFailed] = useState(false);
  const seen = useSyncExternalStore(subscribeFlag, seenBefore, () => false);
  const ask = live && known === null && words !== null;
  const first = useRef(words);
  useEffect(() => {
    if (first.current === null) first.current = words;
  }, [words]);
  useEffect(() => {
    if (!ask) return;
    let mine = true;
    void flagOn(first.current ?? "task").then((yes) => mine && !yes && supported === null && setFailed(true));
    return () => {
      mine = false;
    };
  }, [ask]);
  useEffect(() => {
    if (known === null) return;
    try {
      if (known) window.localStorage.setItem(SEEN_KEY, "1");
      else window.localStorage.removeItem(SEEN_KEY);
    } catch { /* private mode */ }
  }, [known]);
  if (!live) return "off";
  if (known !== null) return known ? "on" : "off";
  return seen && ask && !failed ? "asking" : "off";
}

/** Ask the route once whether the flag is on. A slow or failed answer is a no for this paste only. */
async function flagOn(words: string): Promise<boolean> {
  const ctl = new AbortController();
  const limit = setTimeout(() => ctl.abort(), GUESS_LIMIT_MS);
  try {
    await projectsApi.guessProject(guessText(words), ctl.signal);
    setSupported(true);
  } catch (err) {
    if (err instanceof ProjectsApiError && err.status === 404) setSupported(false);
  } finally {
    clearTimeout(limit);
  }
  return supported === true;
}

/** PF-3c — is the plain flow on? It asks the route once for each page load. */
export const plainFlowOn = async (): Promise<boolean> => supported ?? flagOn("task");

/** The parts of the line that open a picker. */
export type LinePart = "project" | "person" | "day";

/** The people who can open the project. A person who must be added first is not offered (item 3). */
export const linePeople = (rows: readonly PickerRow[] | undefined): LinePerson[] =>
  (rows ?? [])
    .filter((r) => r.kind === "person" && r.has_login && r.member !== false)
    .map((r) => ({ email: r.assignee, name: r.name || r.assignee }));

export interface CaptureLineControl {
  /** The line shows. False until the route answered, and with the flag off. */
  on: boolean;
  /** Draw the line now: it is on, and the box holds words or a pick that waits for them. */
  show: boolean;
  /**
   * Take a paste of several lines (item 9), and give them to *take*. One line,
   * and a paste with the flag off, stay in the box as they do today. A page that
   * does not know the flag yet asks the route once, before it decides.
   */
  onPaste: (e: ClipboardEvent<HTMLInputElement>, take: (lines: string[]) => void) => void;
  line: CaptureLineState;
  /** PF-4 — the guess that the line stands on, or null: none yet, or a late one. */
  answer: GuessAnswer | null;
  /** PF-4 — the guess for this text is on its way. */
  looking: boolean;
  open: LinePart | null;
  setOpen: (part: LinePart | null) => void;
  /** `fromList` is true for a pick in the project list, and false for an offer or another part. */
  setPick: (patch: LinePick, fromList?: boolean) => void;
  /** The `#` fragment that opened the project picker and filters it, or null. */
  hashQuery: string | null;
  /**
   * The host submits the box or takes its words away. A paste that still waits
   * then makes no rows, or its lines would go in twice.
   */
  dropPaste: () => void;
  /** Tab opens the project picker. Answers true when it took the key. */
  onTab: (e: { key: string; shiftKey: boolean; preventDefault(): void }) => boolean;
  /** Save the line and file it, and clear the picks. `day` counts only when the line has none. */
  file: (opts?: { attachments?: TaskAttachment[]; note?: Promise<string | undefined>; day?: string; /** Runs when the project took the task. */ filed?: () => void }) => Promise<FileResult>;
  /** Each place that takes a capture: my Areas and the company projects. */
  targets: CaptureDestination[];
  areas: LensArea[];
  roots: ProjectNode[];
  projects: MyTasksProject[];
}

export function useCaptureLine({ text, setText, ready, saved, writtenAt, list }: {
  text: string;
  setText: (next: string) => void;
  /** Loads the task store, on a page that loads it late. A paste waits for it. */
  ready?: () => Promise<unknown>;
  /**
   * PF-4 — the text is the title of a saved task, and not words that a member
   * types. So a "#" is part of the title, and the guess does not wait for a
   * pause. The value is what the task holds already.
   */
  saved?: LinePick;
  /** PF-4 — when the member wrote the title, so an old "tomorrow" is not tomorrow. */
  writtenAt?: string;
  /** PF-3c — the box of My tasks: the list that takes the task. */
  list?: MyTaskAdd;
}): CaptureLineControl {
  const { access } = useAccess();
  const live = useTaskStore((s) => s.backend) === "live";
  const areas = useTaskStore((s) => s.areas);
  const projects = useTaskStore((s) => s.projects);
  const known = useSupported();
  const [guess, setGuess] = useState<HeldGuess | null>(null);
  const [held, setPickState] = useState<LinePick>(saved ?? {});
  const isSaved = saved !== undefined;
  /** The text that got no answer in time. */
  const [lost, setLost] = useState<string | null>(null);
  const [part, setPart] = useState<LinePart | null>(null);
  /** Where the `#` stood when the member closed its picker, so it stays closed. */
  const [closedHash, setClosedHash] = useState(-1);

  /** The words now, for an answer that comes later. */
  const latest = useRef(text);
  /** The paste that waits for the route: its lines, and the one line in the box. */
  const waiting = useRef<{ raw: string; flat: string } | null>(null);
  useEffect(() => {
    latest.current = text;
  }, [text]);

  const pick = pickFor(held, text);
  if (pick !== held) setPickState(pick);

  const on = live && known === true;
  const { roots } = useCompanyTree(on);
  const targets = useMemo(
    () => captureDestinations({ areas, tree: destinations(roots), projects }),
    [areas, roots, projects],
  );
  const parsed = useMemo(() => parseProjectToken(text.trim(), targets), [text, targets]);
  // A token with no title is a plain capture, as in `captureLine` of the store.
  const hash = !isSaved && parsed.title ? (parsed.match ?? null) : null;
  const title = hash ? parsed.title : text.trim();
  const asked = guessText(text);

  // ── The guess ──
  // A project that the member named needs no guess, once the flag is known.
  const settled = known !== null && (pick.project !== undefined || hash !== null);
  useEffect(() => {
    if (!live || known === false || settled || asked.length < 2) return;
    return askGuess(asked, projectsApi.guessProject, {
      answer: (held) => {
        setSupported(true);
        setGuess(held);
      },
      off: () => setSupported(false),
      isOff: (err) => err instanceof ProjectsApiError && err.status === 404,
      lost: () => setLost(asked),
    }, isSaved ? 0 : undefined);
  }, [live, known, settled, asked, isSaved]);
  const answer = guess?.text === asked ? guess.answer : null;

  // ── The person that the words name ──
  const said = on && pick.person === undefined ? personWords(title) : null;
  const where = pick.project?.id ?? hash?.id ?? (guess?.text === asked && guess.answer.strength === "strong" ? guess.answer.project?.id : undefined) ?? "";
  const [people, setPeople] = useState<{ key: string; rows: LinePerson[] } | null>(null);
  const peopleKey = said ? `${where}|${said.first}` : "";
  useEffect(() => {
    if (!peopleKey) return;
    let mine = true;
    const [project, first] = [peopleKey.slice(0, peopleKey.indexOf("|")), peopleKey.slice(peopleKey.indexOf("|") + 1)];
    const wait = setTimeout(() => {
      projectsApi.suggestAssignees(first, null, project || null).then(
        (res) => mine && setPeople({ key: peopleKey, rows: linePeople(res.people) }),
        () => {},
      );
    }, GUESS_WAIT_MS);
    return () => {
      mine = false;
      clearTimeout(wait);
    };
  }, [peopleKey]);
  const named = people?.key === peopleKey ? personNamed(said, people.rows) : null;

  const stands = lineOf({ title, asked, hash, guess, pick, named, me: access.email || null,
    now: writtenAt ? new Date(writtenAt) : new Date(),
    ...(writtenAt ? { today: dayOf(new Date(), 0) } : {}),
  });
  const line = list ? { ...stands, list } : stands;

  const hashAt = text.lastIndexOf("#");
  const fragment = on && !isSaved ? openHashQuery(text) : null;
  // A new "#" at the same place opens the picker again.
  if (fragment === null && closedHash !== -1) setClosedHash(-1);
  // Tab on an open "#" list keeps its filter, so the fragment is never left behind.
  const byHash = (part === null || part === "project") && fragment !== null && hashAt !== closedHash;
  const open = byHash ? "project" : part;
  const setOpen = (next: LinePart | null) => {
    if (next === null) setClosedHash(fragment !== null ? hashAt : -1);
    setPart(next);
  };

  return {
    on,
    line,
    answer,
    looking: on && !settled && !answer && lost !== asked && asked.length >= 2,
    open,
    setOpen,
    show: on && Boolean(text.trim() || pick.waits),
    hashQuery: byHash ? fragment : null,
    setPick: (patch, fromList = false) => {
      const strong = guess?.text === asked && guess.answer.strength === "strong" ? guess.answer.project?.id : undefined;
      const overruled = patch.project !== undefined && strong !== undefined && patch.project?.id !== strong;
      // A pick from the list that `#…` filters takes the fragment out of the
      // title. After Tab the list has its own search, so the fragment must fit.
      const strip = fromList && fragment !== null && (byHash || isFragmentOf(fragment, patch.project?.name ?? ""));
      const next = strip ? stripOpenHash(text) : text;
      setPickState((p) => ({ ...p, ...patch, ...(overruled ? { overruled } : {}), ...(!next.trim() && patch.project ? { waits: true } : {}) }));
      if (strip) setText(next);
      else if (fragment !== null) setClosedHash(hashAt);
      setPart(null);
    },
    onPaste: (e, take) => {
      if ((!live && !ready) || known === false || supported === false) return;
      const { selectionStart, selectionEnd, value } = e.currentTarget;
      const pasted = e.clipboardData.getData("text/plain");
      if (linesOf(pasted).length < 2) return;
      e.preventDefault();
      // A second paste at the end of a waiting one keeps the lines of both.
      const first = waiting.current?.flat === value && selectionStart === value.length ? `${waiting.current.raw}\n` : null;
      const all = (mid: string) => (first ?? value.slice(0, selectionStart ?? value.length)) + mid + value.slice(selectionEnd ?? value.length);
      const rows = () => {
        waiting.current = null;
        take(linesOf(all(pasted)));
      };
      if (supported && live) return rows();
      // The words stay in sight while the route answers.
      const mine = { raw: all(pasted), flat: all(pasted).replace(/\s*[\r\n]+\s*/g, " ") };
      waiting.current = mine;
      setText(mine.flat);
      const flag = Promise.resolve(live ? undefined : ready?.()).then(() => supported ?? flagOn(linesOf(pasted)[0]));
      void flag.catch(() => false).then((yes) => {
        // The member typed on or submitted, so the words are theirs.
        if (waiting.current !== mine) return;
        if (yes && latest.current === mine.flat) rows();
        else waiting.current = null;
      });
    },
    dropPaste: () => {
      waiting.current = null;
    },
    onTab: (e) => {
      if (!on || e.key !== "Tab" || e.shiftKey || !text.trim()) return false;
      e.preventDefault();
      setPart("project");
      return true;
    },
    file: (opts) => {
      setPickState({});
      setPart(null);
      setClosedHash(-1);
      const sent = useTaskStore.getState().fileCapture({ ...line, day: line.day ?? (pick.day === undefined ? opts?.day : null) ?? null }, opts);
      // A save that failed keeps the words in the box of My tasks, so the picks come back with them.
      void sent.then((result) => {
        if (result === "failed" && latest.current === text) setPickState((now) => (Object.keys(now).length ? now : pick));
      });
      return sent;
    },
    targets,
    areas,
    roots,
    projects,
  };
}
