"use client";

/**
 * Projects · the Agents view (WS-MCP AMR-5, `agent_coordination.md` §3.12.8,
 * dark behind `AGENT_LENSES_ORGS`).
 *
 * Reading this as: the Agents canvas of a project, as one map of everyone's
 * work. The toolbar holds the people, one switch (Active or All), a find box and
 * "Needs you N" with a step back and next. Each node folds in place. Details open
 * in a dock at the right, where the task panel opens. A narrow window uses the
 * shared `Modal`. At 760 px and under, the phone view takes the place of the map.
 *
 * AMR-9: the rail at the right of the map says who holds the work now. A
 * station filters the map to its cards. A second click, or Escape, clears it.
 *
 * AMR-10: the program strip above the map says the flow, the work now, the
 * health and the plan. The pill "Ended (N)" folds each session that ended or
 * has been quiet for 24 hours. A click on the pill shows them, and a second
 * click folds them again.
 *
 * AMR-7 (task 4208): All opens the whole map: every person, machine,
 * orchestrator, agent and sub-agent, from one tree read (`detail=tree`).
 * "Collapse all" and "Expand all" sit beside the switch, and the folds stay
 * for each member. A click on a node selects it and never changes the scope.
 * The strip gains the scale of the map.
 *
 * AMR-23 (task 4782, owner, 2026-12-01): Active is the same map as All, drawn
 * with the live agents only. It reads the tree too, so one routing draws both.
 * The old state boxes ("N idle or done") are gone from the desktop. The phone
 * keeps its level view under Active.
 *
 * AMR-20 (task 4374): the host chip on each card names its machine, and a
 * click on it opens the machine card in the dock.
 *
 * AMR-20d (task 4597, owner, 2026-11-30): the whole map shows the machine
 * level by default again: person, machine, orchestrator, agent and sub-agent.
 * The switch "Group by machine" is ON unless the account keeps OFF
 * (`readByMachine` in `lib/agentMapLayout.ts`). The canvas, the List and the
 * phone outline read the one choice. "N machines" of the scale group opens the
 * map to the machine level, and turns the switch on when it is off.
 *
 * AMR-21 (task 4379): the desktop has a switch "Map | List" beside
 * Active and All. List draws the whole map as the foldable outline
 * (`AgentsOutline`), with the same folds, Find, selection and details dock.
 * The choice stays for each account (`lib/agentMapLayout.ts`). Map is the
 * default. The phone keeps its outline and shows no switch.
 * LIMIT-1c (task 4704): the machine record also gives each machine node of
 * "Group by machine" its Claude limit badge (`limitsOfSessions`).
 *
 * ⚠️ **The view only reads.** Every act on an agent is a control of the run
 * panel, of the question card or of the session details ("Release all runs",
 * SW-62 item 4), and each keeps its own route.
 *
 * ⚠️ Every name in the map is untrusted text, drawn as text.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { useAccess } from "@/components/AccessProvider";
import { chatScope } from "@/lib/sessions";
import Icon from "@/components/Icon";
import { type ModeOption, ModeSwitch } from "@/components/ModeSwitch";
import Button from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";
import SelectButton from "@/components/ui/SelectButton";
import { Skeleton } from "@/components/ui/Skeleton";
import { Switch } from "@/components/ui/Switch";

import { agentMapApi, questionsApi } from "../lib/api";
import { type StationKey, type StationPick, batonBoard, heldBy, keptStation, personStop } from "../lib/agentBaton";
import { QUESTIONS_COPY } from "../lib/agentQuestions";
import {
  DEFAULT_BY_MACHINE,
  DEFAULT_LAYOUT,
  type MapLayout,
  readByMachine,
  readLayout,
  writeByMachine,
  writeLayout,
} from "../lib/agentMapLayout";
import {
  FOLDS_KEPT_MAX,
  type MapPrefs,
  readMinimap,
  readPrefs,
  readTreeFolds,
  writeMinimap,
  writePrefs,
  writeTreeFolds,
} from "../lib/agentMapPrefs";
import { type ProgramFilter, type ScaleFilter, programStrip, scaleFacts, sessionsCut, topologyFacts } from "../lib/agentProgram";
import {
  type OutlineRow,
  type TreeFolds,
  FOLDED_TREE,
  OPEN_TREE,
  WHOLE_NODES_MAX,
  hiddenBy,
  isFolded,
  drawnSessionIds,
  findPath,
  openAll,
  openToLevel,
  pathTo,
  pruneFolds,
  treeFoldIds,
  scaleCounts,
  subsNodeId,
  toggleFold,
  scopeTopologyCounts,
  sessionsOfMachine,
  topologySessions,
  treeNodeCount,
  wholeTree,
} from "../lib/agentTree";
import {
  type AgentMap,
  type AgentMapRead,
  CLEAR_STATION_LABEL,
  GROUP_BY_MACHINE_LABEL,
  MAP_ERROR_COPY,
  MAP_RESPONSE_MARK,
  MAP_TRUNCATED_COPY,
  STATION_WORDS,
  type Topology,
} from "../lib/agentMap";
import { asideSessionIds, downMachines, downOf, downSessionIds, markStopped, panelRows, seeTarget, withoutSessions } from "../lib/machineStates";
import { type GraphNode, type OpenSubs, type WholeInput, ROOT_ID, drawnContextIds } from "../lib/agentGraph";
import {
  type LensSession,
  type LensState,
  buildLensModel,
  downRows,
  lensIcon,
  matchesFind,
  subRows,
} from "../lib/agentLenses";
import { type DownRow } from "../lib/agentDownstream";
import {
  type MapMode,
  type MapView,
  NEW_VIEW,
  blankCanvas,
  bucketView,
  endedIds,
  foldView,
  idleWorkText,
  idleWorkTotal,
  isActive,
  personNodeId,
  questionStops,
  rememberStarts,
  restView,
  sessionNodeId,
  stepStop,
} from "../lib/agentScale";
import { type ReadSession, useSessionReads, wantedSessions } from "../lib/agentSessionReads";
import { AgentDetails, type LensSelection, machineNodeSelection, machineSelection, selectedSessionId, selectionNodeId, selectionNodeIds, selectionTitle } from "./AgentDetails";
import { AgentGraphLens, EVERYONE, type GraphFocus, type NodeActions } from "./AgentGraphLens";
import { NO_MATCH_COPY } from "./AgentSquares";
import { AgentsOutline, type ListScrolled, type ScrollMemory } from "./AgentsOutline";
import { AgentsPhone } from "./AgentsPhone";
import { MachineRecords } from "./AgentSessionCard";
import { AgentProgramStrip } from "./AgentProgramStrip";
import { hasCapability } from "@/lib/access";
import { ORG_WRITE_CAPABILITY } from "@/app/settings/agents/guidance";
import { MachineDownLine } from "./MachineDown";
import { MachinesAside, MachinesPanel } from "./MachinesPanel";
import { type AgentMachine, MACHINES_BUTTON, limitsOfSessions, machinesButtonTip } from "../lib/agentMachines";
import { FOLDS_INLINE, SWITCH_INLINE, TIGHT_PAD, ToolbarMore } from "./AgentToolbarMore";
import { type MachinesRead, useAgentMachines } from "../lib/useAgentMachines";

const MODES: readonly ModeOption<MapMode>[] = [
  { id: "active", icon: "Activity", label: "Active", title: "Needs you, failed, working and waiting" },
  { id: "all", icon: "Layers", label: "All", title: "Idle and done too" },
];
export const MODE_SWITCH_LABEL = "Agents shown";
/** AMR-21. The two ways the desktop draws the whole map, under Active and All. */
export const MAP_WORD = "Map";
export const LIST_WORD = "List";
export const LAYOUT_SWITCH_LABEL = "Draw the agents as";
const LAYOUTS: readonly ModeOption<MapLayout>[] = [
  { id: "map", icon: "Network", label: MAP_WORD, title: "The map of cards and lines" },
  { id: "list", icon: "ListTree", label: LIST_WORD, title: "The same tree as a list that folds" },
];
export const PEOPLE_LABEL = "People";
export const ME = "Me";
/** The value of the "Me" option of the People filter. */
const ME_VALUE = "me";
export const FIND_LABEL = "Find a session, task or subagent";
export const NEEDS_YOU = "Needs you";
/** AMR-10. The pill of the ended fold. */
export const ENDED_WORD = "Ended";
export const endedPillText = (count: number): string => `${ENDED_WORD} (${count})`;
export const NO_AGENT_OF_YOURS = "No agent of yours is here now.";
export const NO_AGENT_WORKS = "No agent works now.";
/** AMR-7. The two buttons beside the switch, on the whole map only. */
export const COLLAPSE_ALL = "Collapse all";
export const EXPAND_ALL = "Expand all";
/** AMR-7. The note when the tree read failed and the summary stands in for it. */
export const TREE_FAILED_COPY = "The whole tree did not load.";
export const READ_AGAIN = "Read again";
/** AMR-7. The cue while the read of a new choice of Active or All loads. */
export const LOADING_CUE = "Loading…";
/** The performance mark and measure of the first drawn map (AMR-4, AMR-5). */
export const MAP_DRAWN_MARK = "agents-view:map-drawn";
export const MAP_MEASURE = "agents-view:first-map";

/**
 * One row with the dock open too: in a narrow column the switch keeps its icons
 * and hides its words. A hidden word stays the name of its control.
 * AMR-21: the words hide below 40 rem, not 32. The column of a 1024 px window
 * is 504 to 512 px wide, and at 1440 with the dock open it is 568 to 576 px,
 * as the scroll bar takes its room or not (measured in the rig). At the top of
 * each range the old rule kept the words, and the row wrapped. 40 rem gives
 * one row in both, with a margin. It is the width where People narrows too.
 * Each control keeps a `title`, so an icon alone still has its tip.
 * AMR-21b (task 4744): the words hide below 46 rem. With the Machines button
 * and the question pager, the row with words needs about 43 rem (684 px, 650
 * px in compact density). At 40 rem it wrapped between 40 and 43 rem, and in
 * compact density, where a rem is smaller. The same 46 rem narrows People,
 * the gap and the padding of the buttons (`TIGHT_PAD`).
 */
export const MODE_WORD = "@max-[46rem]:sr-only";
/**
 * AMR-21: the words of Map and List hide below an 80 rem toolbar. So the
 * switch adds no row at 1600 with the question pager, and none at 1440 and
 * 1024 with no pill and no pager. Each button keeps its word as its name, and
 * its title as its tip.
 */
export const LAYOUT_WORD = "@max-[80rem]:sr-only";
/** AMR-21. The tip of the "Needs you" button, for the icon and the count alone. */
export const NEEDS_YOU_TIP = "Go to the questions that need you";
/** The phone view takes over at this width (the owner's mockup). */
export const PHONE_QUERY = "(max-width: 760px)";
/** The dock stands beside the lens from this width. Under it, the details are a `Modal`. */
export const DOCK_QUERY = "(min-width: 1100px)";
const NOW_TICK_MS = 15_000;

function useMedia(query: string): boolean {
  const [matches, setMatches] = useState(false);
  useEffect(() => {
    const mql = window.matchMedia(query);
    const sync = () => setMatches(mql.matches);
    sync();
    mql.addEventListener("change", sync);
    return () => mql.removeEventListener("change", sync);
  }, [query]);
  return matches;
}

function useNowMs(given: number | undefined): number {
  const [clock, setClock] = useState(() => Date.now());
  useEffect(() => {
    if (given !== undefined) return undefined;
    const timer = window.setInterval(() => setClock(Date.now()), NOW_TICK_MS);
    return () => window.clearInterval(timer);
  }, [given]);
  return given ?? clock;
}

interface Questions {
  /** False when the questions list is off for this org. */
  on: boolean;
  /** Run id to the text of its open question. */
  byRun: ReadonlyMap<string, string>;
  /** The runs of the questions, oldest first. The pager walks them. */
  order: readonly string[];
}

const NO_QUESTIONS: Questions = { on: false, byRun: new Map(), order: [] };

/**
 * The text of each question that waits on the member, read again with the map.
 * It is the list of `QuestionsView`, so the card and the list never disagree.
 * A failed read keeps the last answer.
 */
function useQuestionTexts(map: AgentMap | null, projectId: string | undefined): Questions {
  const [questions, setQuestions] = useState<Questions>(NO_QUESTIONS);
  useEffect(() => {
    if (!map) return;
    let live = true;
    questionsApi
      .list({ scope: "mine", project: projectId ?? null, sort: "oldest" })
      .then((page) => {
        if (!live) return;
        if (!page) return setQuestions(NO_QUESTIONS);
        const byRun = new Map<string, string>();
        for (const row of page.rows) {
          if (row.question.body && !byRun.has(row.run_id)) byRun.set(row.run_id, row.question.body);
        }
        setQuestions({ on: true, byRun, order: page.rows.map((row) => row.run_id) });
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [map, projectId]);
  return questions;
}

/**
 * Marks the paint of the map, and measures it from the answer of the read that it
 * draws. Each answer is measured once (AMR-4). AMR-5c: an answer that draws no
 * map (words in place of it) is never measured, also when a later view draws it.
 */
function useMapTiming(drawn: boolean, map: AgentMap | null) {
  const measured = useRef<number | null>(null);
  useEffect(() => {
    if (!drawn) {
      if (map) measured.current = performance.getEntriesByName(MAP_RESPONSE_MARK).at(-1)?.startTime ?? measured.current;
      return undefined;
    }
    // Two frames: the first draws the cards, and the second runs after that paint.
    let second = 0;
    const first = requestAnimationFrame(() => {
      second = requestAnimationFrame(() => {
        const answer = performance.getEntriesByName(MAP_RESPONSE_MARK).at(-1);
        performance.clearMarks(MAP_DRAWN_MARK);
        performance.mark(MAP_DRAWN_MARK);
        if (answer && measured.current !== answer.startTime) {
          measured.current = answer.startTime;
          performance.measure(MAP_MEASURE, MAP_RESPONSE_MARK, MAP_DRAWN_MARK);
        }
      });
    });
    return () => {
      cancelAnimationFrame(first);
      cancelAnimationFrame(second);
    };
  }, [drawn, map]);
}

export interface AgentLensesProps {
  read: AgentMapRead;
  onOpenTask: (taskId: string) => void;
  onOpenProject?: (projectId: string) => void;
  /** The project in scope. The questions list reads its subtree. */
  projectId?: string;
  personLabels?: ReadonlyMap<string, string>;
  /** The addresses on the map, so the page can resolve their names. */
  onPeopleSeen?: (emails: string[]) => void;
  /** Reads the map again, after an answer. */
  onRefresh?: () => void;
  emptyCopy: string;
  /** A test fixes the clock, the switch, the scope, the width and the viewer. */
  viewerEmail?: string;
  nowMs?: number;
  initialMode?: MapMode;
  /** "", "me" or an address. */
  initialPerson?: string;
  phone?: boolean;
  /** AMR-4: reads one session when it opens. A test gives its own. */
  readSession?: ReadSession;
  /** AMR-21: a test fixes Map or List. Absent, the kept choice of the account applies. */
  initialLayout?: MapLayout;
  /** AMR-20d: a test fixes "Group by machine". Absent, the kept choice of the account applies, else ON. */
  initialByMachine?: boolean;
  /** MCAP-3: a test gives the machine read. Without it the view reads `/api/agent-machines`. */
  machinesRead?: MachinesRead;
}

export function AgentLenses({
  read,
  onOpenTask,
  onOpenProject,
  projectId,
  personLabels,
  onPeopleSeen,
  onRefresh,
  emptyCopy,
  nowMs: nowGiven,
  initialMode = "active",
  initialPerson = "",
  phone: phoneGiven,
  viewerEmail,
  readSession,
  initialLayout,
  initialByMachine,
  machinesRead,
}: AgentLensesProps) {
  const nowMs = useNowMs(nowGiven);
  const narrow = useMedia(PHONE_QUERY);
  const phone = phoneGiven ?? narrow;
  const docked = useMedia(DOCK_QUERY);
  const [mode, setMode] = useState<MapMode>(initialMode);
  const [person, setPerson] = useState(initialPerson);
  const [find, setFind] = useState("");
  const [view, setView] = useState<MapView>(NEW_VIEW);
  const [subsOf, setSubsOf] = useState<string | null>(null);
  const [focus, setFocus] = useState<GraphFocus | null>(null);
  /**
   * AMR-21: the jump (by its `n`) and the Find that the desktop List already
   * scrolled to. It lives here, above Map or List, Active or All and the empty
   * views, so each one scrolls once only while this view lives. A new mount of
   * the outline then replays no old jump.
   */
  const listScrolledRef = useRef<ListScrolled>({ n: null, find: "" });
  /** AMR-21b: the count of picks in the Machines panel. Each new one scrolls the List once. */
  const [pickN, setPickN] = useState(0);
  const listScrolled = useMemo<ScrollMemory>(
    () => ({
      read: () => listScrolledRef.current,
      keep: (done) => {
        listScrolledRef.current = done;
      },
    }),
    [],
  );
  const [questionAt, setQuestionAt] = useState(0);
  const [selection, setSelection] = useState<LensSelection | null>(null);
  const [picked, setPicked] = useState<StationPick | null>(null);
  /** AMR-10: the ended fold starts folded. */
  const [endedOpen, setEndedOpen] = useState(false);
  /** AMR-7: the folds of the whole map, and "working now" of the scale group. */
  const [treeFolds, setTreeFolds] = useState<TreeFolds>(OPEN_TREE);
  const [workingOnly, setWorkingOnly] = useState(false);
  /** AMR-8: a topology count of the scale group narrows the map to the teams of that topology. */
  const [topologyOnly, setTopologyOnly] = useState<Topology | null>(null);
  /** MCAP-3: the Machines panel, and the machine that its row picked. A 404 of the read hides every part of it. */
  const map = read.kind === "ready" ? read.map : null;
  /** LIMIT-1c: a session with the `paused_limit` key says that the limit flag is on. */
  const limitsOn = map?.sessions.some((s) => "paused_limit" in s) ?? false;
  const ownMachines = useAgentMachines(machinesRead === undefined, limitsOn);
  const machines = machinesRead ? { read: machinesRead, reload: ownMachines.reload } : ownMachines;
  /** MCAP-2 (task 4398): the records for the host chips and the dock. A 404 (flag off) or a failed read gives none. */
  const machineRecordList = machines.read.kind === "ready" ? machines.read.data.machines : null;
  const machineRecords = useMemo(() => ({ records: machineRecordList, nowMs }), [machineRecordList, nowMs]);
  const [machinesOpen, setMachinesOpen] = useState(false);
  const [machineId, setMachineId] = useState<string | null>(null);
  const questions = useQuestionTexts(map, projectId);
  const { access } = useAccess();
  const signedIn = access.email;
  const me = viewerEmail ?? signedIn;
  /**
   * AMR-21: Map or List, kept for each account (`<email>|<orgId>`). A new
   * account reads its own choice on this render, so no account sees another's.
   */
  const accountScope = chatScope(me, access.organization?.id);
  const [layout, setLayout] = useState<MapLayout>(initialLayout ?? DEFAULT_LAYOUT);
  const [layoutRead, setLayoutRead] = useState<string | null>(null);
  if (initialLayout === undefined && accountScope && layoutRead !== accountScope) {
    setLayoutRead(accountScope);
    setLayout(readLayout(accountScope));
  }
  const pickLayout = useCallback(
    (next: MapLayout) => {
      setLayout(next);
      writeLayout(accountScope, next);
    },
    [accountScope],
  );
  /**
   * AMR-20d (owner, 2026-11-30): "Group by machine" on the whole map, ON by
   * default. It is kept for each account as Map or List is, so a kept OFF wins.
   * The canvas, the List and the phone outline read this one choice.
   */
  const [byMachine, setByMachine] = useState<boolean>(initialByMachine ?? DEFAULT_BY_MACHINE);
  const [byMachineRead, setByMachineRead] = useState<string | null>(null);
  if (initialByMachine === undefined && accountScope && byMachineRead !== accountScope) {
    setByMachineRead(accountScope);
    setByMachine(readByMachine(accountScope));
  }
  const pickByMachine = useCallback(
    (next: boolean) => {
      setByMachine(next);
      writeByMachine(accountScope, next);
    },
    [accountScope],
  );
  // AMR-7 and AMR-23: the canvas draws the whole map under Active and All.
  // Active keeps only the live agents. The phone keeps its level view under Active.
  const treeOn = mode === "all" || !phone;
  // The canvas draws the whole map. The phone draws it as the outline (AMR-7 item 10).
  const whole = treeOn && !phone;
  // AMR-21 and AMR-23: List is the outline on the desktop, under Active and under All.
  const listOn = whole && layout === "list";
  // AMR-7 and AMR-23: the page reads only the tree (`detail=tree`), which holds the
  // whole summary. An answer with no `cut` is not a tree: the tree did not load.
  const shown = map;
  // The tree read failed, and the one summary read stands in for it. The rows
  // of the sub-agents did not load, so each note says so.
  const treeFailed = treeOn && read.kind === "ready" && read.treeFailed === true;
  /** The map of the last choice, drawn while the read of the new one loads. */
  const stale = read.kind === "ready" && read.stale === true;
  const plain = useMemo(
    () => (shown ? buildLensModel(shown, questions.byRun, { email: me, labels: personLabels }) : null),
    [shown, questions.byRun, me, personLabels],
  );
  /** MCAP-6b: the machines that went down with work on them, and the sessions on each. None while the flag is off. */
  const machineStates = map?.machines;
  const down = useMemo(() => downMachines(machineStates), [machineStates]);
  const downIds = useMemo(() => downSessionIds(machineStates, plain?.sessions ?? []), [machineStates, plain]);
  /** MCAP-6d: the agents that stopped with a machine say "Stopped", and each count holds them as stopped. */
  const model = useMemo(() => (plain ? markStopped(plain, downIds) : null), [plain, downIds]);
  const asideIds = useMemo(() => asideSessionIds(machineStates, model?.sessions ?? []), [machineStates, model]);
  const mutedIds = useMemo(() => new Set([...downIds, ...asideIds]), [downIds, asideIds]);
  /** The map with no agent of a machine that nobody uses: the phone and the counts of the strip read it. */
  const inUse = useMemo(() => (model ? withoutSessions(model, asideIds) : null), [model, asideIds]);
  /** The route asks for this right for the machine of another person. `map.viewer` is wider: it only reads. */
  const managesMachines = hasCapability(access, ORG_WRITE_CAPABILITY);
  /**
   * AMR-7: the sub-agent rows of the tree read, by session. A session with no
   * entry got no row from the caps. `null` when the answer is not a tree.
   * AMR-6 (task 4205): the job rows join them, the most urgent first, and a
   * job that ended more than 1 hour ago folds (`downRows`).
   */
  const treeSubs = useMemo(() => {
    if (!treeOn || !map?.cut || !model) return null;
    const by = new Map<string, typeof map.children>();
    for (const c of map.children) by.set(c.session_id, [...(by.get(c.session_id) ?? []), c]);
    const out = new Map<string, DownRow[]>();
    for (const s of model.sessions) {
      const subs = by.get(s.id);
      if (!subs && s.jobRows.length === 0) continue;
      out.set(s.id, downRows(subRows(subs ?? []), s.jobRows, nowMs));
    }
    return out;
  }, [treeOn, map, model, nowMs]);
  const nameOf = useCallback(
    (email: string) => personLabels?.get(email) ?? personLabels?.get(email.toLowerCase()) ?? email,
    [personLabels],
  );
  const emails = (map?.people ?? []).map((p) => p.person).join("\n");
  useEffect(() => {
    if (emails) onPeopleSeen?.(emails.split("\n"));
  }, [emails, onPeopleSeen]);

  const title = model && selection ? selectionTitle(model, selection, nameOf) : null;
  // A selection whose node left the map closes at once, and does not come back.
  if (model && selection !== null && title === null) setSelection(null);
  const openTask = useCallback(
    (taskId: string) => {
      // The task panel takes the place of the dock.
      setSelection(null);
      onOpenTask(taskId);
    },
    [onOpenTask],
  );
  const openSession = useCallback((s: LensSession) => setSelection({ kind: "session", id: s.id }), []);
  const mine = (me ?? "").trim().toLowerCase();
  // Decision G5: the People choice and Active or All come back for each member.
  const restored = useRef<string | null>(null);
  useEffect(() => {
    if (!mine || restored.current === mine) return;
    restored.current = mine;
    const prefs = readPrefs(mine);
    setPerson(prefs.person);
    setMode(prefs.mode);
  }, [mine]);
  // The folds are kept for each member and each scope, so a new project reads its own.
  const foldScope = projectId ?? "";
  // AMR-7: the minimap, shown or hidden, kept for each member.
  // The minimap starts hidden. The toggle shows it, and the choice stays.
  const [minimap, setMinimap] = useState(false);
  const [minimapRead, setMinimapRead] = useState<string | null>(null);
  if (mine && minimapRead !== mine) {
    setMinimapRead(mine);
    setMinimap(readMinimap(mine));
  }
  const toggleMinimap = useCallback(() => {
    setMinimap((old) => {
      if (mine) writeMinimap(mine, !old);
      return !old;
    });
  }, [mine]);
  const foldsKeyNow = `${mine}|${foldScope}`;
  const [foldsRead, setFoldsRead] = useState<string | null>(null);
  if (mine && foldsRead !== foldsKeyNow) {
    // A new member or scope reads its own folds, on this render.
    setFoldsRead(foldsKeyNow);
    setTreeFolds(readTreeFolds(mine, foldScope));
  }
  /** AMR-7: a new fold of the whole map, kept for the member. */
  /** Every node id of the whole tree of this read: a fold of a node that is gone is dropped. */
  const foldIds = useMemo(() => (model && treeOn ? treeFoldIds(model) : null), [model, treeOn]);
  const keepFolds = useCallback(
    (next: TreeFolds) => {
      const kept = pruneFolds(next, foldIds, FOLDS_KEPT_MAX);
      setTreeFolds(kept);
      if (mine) writeTreeFolds(mine, foldScope, kept, undefined, foldIds);
    },
    [mine, foldScope, foldIds],
  );
  const keep = useCallback(
    (next: MapPrefs) => {
      setPerson(next.person);
      setMode(next.mode);
      if (mine) writePrefs(mine, next);
    },
    [mine],
  );
  /** The address of the scope: "" for everyone. "Me" is the address of the viewer. */
  // With no address, "Me" matches nobody. It never reads as everyone.
  // A kept person that left the map reads as everyone.
  const known = person === "" || person === ME_VALUE || (model?.people.some((p) => p.person === person) ?? false);
  const choice = known ? person : "";
  const scope =
    choice === ME_VALUE
      ? (model?.people.find((p) => p.person.toLowerCase() === mine)?.person ?? (mine || ME_VALUE))
      : choice;
  const selected = selectedSessionId(selection);
  // Decision G4: the order of the orchestrators holds over a new read.
  const [starts, setStarts] = useState<ReadonlyMap<string, number>>(() => new Map());
  const seenStarts = model ? rememberStarts(starts, model.sessions, nowMs) : starts;
  if (seenStarts !== starts) setStarts(seenStarts);
  // AMR-9: the batons of the sessions in scope. A station that holds no card
  // filters nothing, so a read that empties it clears the filter.
  const board = useMemo(
    () => (inUse ? batonBoard(scope ? inUse.sessions.filter((s) => s.person === scope) : inUse.sessions, nowMs) : null),
    [inUse, scope, nowMs],
  );
  // A read that empties the station, or a new People choice, ends the filter
  // for good: the state stores the null, so the filter never comes back.
  const kept = board ? keptStation(picked, board, scope) : null;
  if (kept !== picked && board) setPicked(kept);
  const station = kept?.key ?? null;
  const only = useMemo(() => (board ? heldBy(board, station) : null), [board, station]);
  // AMR-10: the sessions in scope that ended, or that have been quiet for 24 hours.
  const endedSet = useMemo(
    () => {
      if (!model) return new Set<string>();
      const all = endedIds(scope ? model.sessions.filter((s) => s.person === scope) : model.sessions, nowMs);
      // MCAP-6b: the agents of a machine that is down stopped, and they did not end.
      return downIds.size === 0 ? all : new Set([...all].filter((id) => !downIds.has(id)));
    },
    [model, scope, nowMs, downIds],
  );
  // AMR-7: past `WHOLE_NODES_MAX` nodes with every ended session open, the done
  // sessions stay folded, and the strip says so.
  const doneFolded = useMemo(
    () =>
      treeOn &&
      model !== null &&
      endedSet.size > 0 &&
      treeNodeCount(
        wholeTree(model, { person: scope, only, ended: { ids: endedSet, open: true }, pin: selected, me: mine, byMachine }),
        treeSubs,
      ) > WHOLE_NODES_MAX,
    [treeOn, model, scope, only, endedSet, selected, mine, treeSubs, byMachine],
  );
  const ended = useMemo(() => ({ ids: endedSet, open: endedOpen && !doneFolded }), [endedSet, endedOpen, doneFolded]);
  /** AMR-7: "working now" of the scale group narrows the map, with the station filter. */
  const narrowed = useMemo(() => {
    const live = mode === "active";
    if (!whole || !model || (!workingOnly && !topologyOnly && !live)) return only;
    // AMR-8: the members of the teams of the picked topology, in the tree of the station filter.
    const teams = topologyOnly
      ? topologySessions(wholeTree(model, { person: scope, ended, pin: selected, starts: seenStarts, me: mine }), topologyOnly)
      : null;
    // A topology with no team left filters nothing.
    const inTeam = teams && teams.size > 0 ? teams : null;
    const kept = model.sessions.filter(
      (s) => (!live || (isActive(s) && !asideIds.has(s.id)) || downIds.has(s.id)) && (!workingOnly || s.state === "working") && (!only || only.has(s.id)) && (!inTeam || inTeam.has(s.id)),
    );
    return new Set(kept.map((s) => s.id));
  }, [whole, mode, workingOnly, topologyOnly, model, only, scope, ended, selected, seenStarts, mine, downIds, asideIds]);
  // LIMIT-1c: the records, for the limit badge of a machine node. None while dark.
  const records = machines.read.kind === "ready" ? machines.read.data.machines : null;
  const limitsOf = useMemo(
    () => (records ? (on: readonly LensSession[]) => limitsOfSessions(records, on) : undefined),
    [records],
  );
  const wholeInput = useMemo<WholeInput | null>(
    () => (whole ? { folds: treeFolds, subs: treeSubs, failed: treeFailed, byMachine } : null),
    [whole, treeFolds, treeSubs, treeFailed, byMachine],
  );
  const options = useMemo(
    () => ({
      ...view,
      mode,
      person: scope,
      find,
      nameOf,
      me: mine,
      pin: selected,
      starts: seenStarts,
      only: narrowed,
      ended,
      rail: board ? { board, picked: only ? station : null } : null,
      whole: wholeInput,
      limitsOf,
      ...(mutedIds.size > 0 || down.length > 0 ? { downIds: mutedIds, downOf: (who: string, host: string | null) => downOf(down, who, host) } : {}),
    }),
    [down, mutedIds, view, mode, scope, find, nameOf, mine, selected, seenStarts, narrowed, only, ended, board, station, wholeInput, limitsOf],
  );
  /** AMR-7: the options of the tree of the whole map as the member scoped it. */
  const shapeOptions = useMemo(
    () => ({ person: scope, only: narrowed, ended, pin: selected, starts: seenStarts, me: mine }),
    [scope, narrowed, ended, selected, seenStarts, mine],
  );
  /** AMR-7: the tree of the whole map as the member scoped it, for the folds and the counts. */
  const shape = useMemo(
    () => (treeOn && model ? wholeTree(model, { ...shapeOptions, byMachine }) : null),
    [treeOn, model, shapeOptions, byMachine],
  );

  // AMR-5b: a context node draws only with a lane that it dispatched. When its
  // card leaves the map (a fold, the People choice, the switch), its details close.
  const contextId = selection?.kind === "context" ? selection.id : null;
  const contextGone = useMemo(
    () => contextId !== null && model !== null && !drawnContextIds(model, options).has(contextId),
    [contextId, model, options],
  );
  if (contextGone) setSelection(null);
  const stops = useMemo(() => (model ? questionStops(model, questions.order) : []), [model, questions.order]);
  const inScope = !model ? [] : scope ? model.sessions.filter((s) => s.person === scope) : model.sessions;
  // MCAP-6b: an agent on a machine that nobody uses is not active.
  const counted = mode === "active" && !find.trim() ? inScope.filter((s) => !asideIds.has(s.id) || !isActive(s)) : inScope;
  const emptied = blankCanvas(inScope.length > 0 && counted.length === 0 ? [{ ...inScope[0], state: "idle" }] : counted, { mode, find, selected, nameOf });
  // MCAP-6b: a machine that is down keeps its place, also when no agent is active.
  const blank = emptied === "idle" && inScope.some((s) => downIds.has(s.id)) ? null : emptied;
  // AMR-5c: the words of an empty view are no map, so they set no first-map measure.
  const drawn = !phone && model !== null && model.sessions.length > 0 && blank === null;
  useMapTiming(drawn, map);

  /** Closes the details when their session is under a node that folds. */
  const dropSelection = useCallback(
    (hidden: (s: LensSession) => boolean) => {
      const s = selected ? model?.byId.get(selected) : undefined;
      if (s && hidden(s)) setSelection(null);
    },
    [model, selected],
  );

  const onFold = useCallback(
    (node: GraphNode, deep = false) => {
      const open = "folded" in node && node.folded;
      if (shape) {
        // AMR-7: the whole map folds in place, and Shift folds the whole branch.
        const id =
          node.kind === "root"
            ? ROOT_ID
            : node.kind === "person"
              ? personNodeId(node.person)
              : node.kind === "machine"
                ? node.id
                : node.kind === "orch"
                  ? sessionNodeId(node.session.id)
                  : null;
        if (id === null) return;
        const next = toggleFold(treeFolds, shape, id, deep);
        keepFolds(next);
        if (isFolded(next, id)) {
          if (id === ROOT_ID) setSelection(null);
          else dropSelection((s) => hiddenBy(shape, id).has(s.id));
        }
        return;
      }
      if (node.kind === "root") {
        setView((old) => foldView(old, ROOT_ID, open, null));
        if (!open) setSelection(null);
      } else if (node.kind === "person") {
        setView((old) => foldView(old, personNodeId(node.person), open, node.person));
        if (!open) dropSelection((s) => s.person === node.person);
      } else if (node.kind === "orch") {
        setView((old) => foldView(old, sessionNodeId(node.session.id), open, node.session.person));
        const lanes = new Set(node.members.map((m) => m.id));
        if (!open) dropSelection((s) => s.id !== node.session.id && lanes.has(s.id));
      }
    },
    [dropSelection, shape, treeFolds, keepFolds],
  );
  const onRest = useCallback(
    (who: string) => {
      setView((old) => restView(old, who));
      if (view.restOpen.has(who)) dropSelection((s) => s.person === who && !isActive(s));
    },
    [view.restOpen, dropSelection],
  );
  const onBucket = useCallback((who: string, state: LensState, next: number) => {
    setView((old) => bucketView(old, who, state, next));
  }, []);
  const onPick = useCallback((node: GraphNode) => {
    if (node.kind === "root") setSelection({ kind: "root", person: node.person });
    else if (node.kind === "person") setSelection({ kind: "person", person: node.person });
    else if (node.kind === "session" || node.kind === "orch") setSelection({ kind: "session", id: node.session.id });
    else if (node.kind === "context") setSelection({ kind: "context", id: node.context.id });
    // AMR-20d: a machine node opens the machine card of its person in the dock. Its chevron folds.
    else if (node.kind === "machine") setSelection(machineNodeSelection(node.person, node.sessions));
  }, []);
  /**
   * AMR-21: a chevron of the List. It is the fold of the canvas: a fold that
   * hides the open session closes its details, as on the canvas.
   */
  const onOutlineFold = useCallback(
    (id: string, deep: boolean) => {
      if (!shape) return;
      const next = toggleFold(treeFolds, shape, id, deep);
      keepFolds(next);
      if (isFolded(next, id)) dropSelection((s) => hiddenBy(shape, id).has(s.id));
    },
    [shape, treeFolds, keepFolds, dropSelection],
  );
  /**
   * AMR-21: on the desktop List, a person row and a machine row open the dock,
   * as their nodes do on the canvas (§3.12.13 rule 4). AMR-20d: a machine row
   * opens the machine card of its person. The chevron still folds.
   */
  const onOutlineRow = useCallback((row: OutlineRow) => {
    if (row.kind === "person") setSelection({ kind: "person", person: row.person });
    else if (row.kind === "machine" && row.sessions[0]) setSelection(machineNodeSelection(row.sessions[0].person, row.sessions));
  }, []);
  /** AMR-20: the host chip of a card opens the card of its machine in the dock. */
  const onMachine = useCallback((s: LensSession) => setSelection(machineSelection(s)), []);
  /** Unfolds the way to a session, selects it and centres its card. */
  const goToSession = useCallback(
    (sessionId: string) => {
      const s = model?.byId.get(sessionId);
      if (!model || !s) return;
      if (scope && s.person !== scope) setPerson("");
      if (find && !matchesFind(s, find, nameOf(s.person))) setFind("");
      const orch = model.people
        .find((p) => p.person === s.person)
        ?.groups.find((g) => g.sessions.some((x) => x.id === s.id))?.orch;
      setView((old) => {
        let next = foldView(old, ROOT_ID, true, null);
        if (orch) next = foldView(next, sessionNodeId(orch.id), true, s.person);
        return foldView(next, personNodeId(s.person), true, s.person);
      });
      // AMR-7: on the whole map, the way to the card opens, and every other fold stays.
      if (whole) {
        const all = wholeTree(model, { person: "", ended: { ids: new Set(), open: true }, pin: sessionId, me: mine, byMachine });
        keepFolds(openAll(treeFolds, pathTo(all, sessionId)));
      }
      setSelection({ kind: "session", id: sessionId });
      setFocus((old) => ({ id: sessionNodeId(sessionId), n: (old?.n ?? 0) + 1 }));
    },
    [model, scope, find, nameOf, whole, mine, treeFolds, keepFolds, byMachine],
  );

  // AMR-4: only an open session is read: the one whose rows show, and the one in the details.
  const subsShown = phone || whole ? null : subsOf;
  const reader = useCallback<ReadSession>(
    (id) => (readSession ? readSession(id) : agentMapApi.read({ session: id, projectId })),
    [readSession, projectId],
  );
  const { reads, retry } = useSessionReads(projectId ?? "", wantedSessions(subsShown, selected), map, reader);
  const subsRead = subsShown ? reads.get(subsShown) : undefined;
  const openSubs: OpenSubs | null = useMemo(
    () =>
      subsShown
        ? {
            sessionId: subsShown,
            rows: subsRead?.kind === "ready" ? subRows(subsRead.children) : null,
            failed: subsRead?.kind === "error",
          }
        : null,
    [subsShown, subsRead],
  );
  const toggleSubs = useCallback(
    (id: string) => {
      // AMR-7: on the whole map, each agent folds its own sub-agent rows.
      if (whole) keepFolds(toggleFold(treeFolds, shape ?? { people: [], sessions: [], byMachine: false }, subsNodeId(id), false));
      else setSubsOf((old) => (old === id ? null : id));
    },
    [whole, treeFolds, shape, keepFolds],
  );
  /**
   * AMR-7: "Collapse all" and a level of the scale group. A fold that hides the
   * selected session closes its details, as a chevron does (spec item 5).
   */
  const foldTo = useCallback(
    (next: TreeFolds, tree: typeof shape = shape) => {
      keepFolds(next);
      const path = tree ? findPath(tree, find, nameOf) : null;
      if (tree && selected !== null && !drawnSessionIds(tree, next, path).has(selected)) setSelection(null);
    },
    [keepFolds, shape, selected, find, nameOf],
  );
  /**
   * AMR-7: a number of the scale group opens the map to its level, or narrows it
   * to the working agents. AMR-20d: "N machines" opens the map to the machine
   * level, which shows by default. When the member turned the switch off, the
   * click turns it on again and keeps that choice, as the switch does.
   */
  const onScale = useCallback(
    (filter: ScaleFilter) => {
      if (filter.kind === "working") setWorkingOnly((old) => !old);
      else if (filter.kind === "topology") setTopologyOnly((old) => (old === filter.topology ? null : filter.topology));
      else if (model && treeOn) {
        const next = openToLevel(model, { ...shapeOptions, byMachine }, filter.level);
        if (next.byMachine !== byMachine) pickByMachine(next.byMachine);
        foldTo(next.folds, next.tree);
      }
    },
    [foldTo, model, treeOn, shapeOptions, byMachine, pickByMachine],
  );
  const scale = useMemo(
    () =>
      shape
        ? [
            ...scaleFacts(scaleCounts(shape), { cut: shown?.cut ?? null, truncated: shown?.truncated ?? false, doneFolded }),
            // AMR-8: the topology counts join the one scale group. They add no second strip.
            // They read the tree before the filters, so no filter hides a count or changes a team.
            ...topologyFacts(model ? scopeTopologyCounts(model, { person: scope, ended, pin: selected, starts: seenStarts, me: mine }) : []),
          ]
        : null,
    [shape, shown, doneFolded, model, scope, ended, selected, seenStarts, mine],
  );
  const onStation = useCallback(
    (key: StationKey) => setPicked((old) => (old?.key === key && old.scope === scope ? null : { key, scope })),
    [scope],
  );
  /** A People row opens the questions: the pager stop of that person, else their oldest wait. */
  const onPersonRow = useCallback(
    (who: string) => {
      if (!board) return;
      const id = personStop(board, who, stops);
      if (!id) return;
      const stop = stops.indexOf(id);
      if (stop >= 0) setQuestionAt(stop);
      goToSession(id);
    },
    [board, stops, goToSession],
  );
  /** AMR-10: a number of the strip sets the station filter, or goes to the People row. */
  const onProgram = useCallback(
    (filter: ProgramFilter) => (filter.kind === "station" ? onStation(filter.station) : onPersonRow(filter.person)),
    [onStation, onPersonRow],
  );
  const toggleEnded = useCallback(() => {
    // A fold closes the details of a session that it hides.
    if (endedOpen) dropSelection((s) => endedSet.has(s.id));
    setEndedOpen((old) => !old);
  }, [endedOpen, endedSet, dropSelection]);
  const program = useMemo(
    () => {
      if (!inUse || !board) return [];
      const inScope = scope ? inUse.sessions.filter((s) => s.person === scope) : inUse.sessions;
      // AMR-20c: on the whole map, the Health line names the machines of the sessions the map shows.
      // AMR-16: the wait share counts everyone the viewer sees, so a People choice hides it.
      return programStrip(inScope, board, {
        nowMs,
        truncated: shown ? sessionsCut(shown) : false,
        mapSessions: shape?.sessions,
        waitShare: map?.waitShare ?? null,
        peopleFiltered: Boolean(scope),
        admin: map?.viewer === "admin",
      });
    },
    [inUse, board, scope, nowMs, shown, shape, map?.waitShare, map?.viewer],
  );
  const actions = useMemo<Omit<NodeActions, "onHover" | "onPickId">>(
    () => ({
      onPick,
      onFold,
      onRest,
      onBucket,
      onToggleSubs: toggleSubs,
      onPickSession: (s: LensSession) => goToSession(s.id),
      onStation,
      onPersonRow,
      onMachine,
    }),
    [onPick, onFold, onRest, onBucket, toggleSubs, goToSession, onStation, onPersonRow, onMachine],
  );

  if (read.kind === "loading" || (read.kind === "ready" && !model)) {
    return (
      <div className="space-y-2 p-3" data-agent-lenses="loading">
        <Skeleton className="h-10 w-full" />
        <Skeleton className="h-24 w-full" />
      </div>
    );
  }
  if (read.kind === "error") {
    // AMR-7: the error view keeps the switch, so a failed read never traps the member.
    return (
      <div data-agent-lenses="error" className="flex flex-col items-start gap-2 p-3">
        <ModeSwitch modes={MODES} mode={mode} onPick={(next) => keep({ person, mode: next })} label={MODE_SWITCH_LABEL} />
        <p role="alert" data-agent-map-error="" className="text-sm text-foreground">
          {MAP_ERROR_COPY}
        </p>
        {onRefresh ? (
          <Button size="sm" variant="ghost" onClick={onRefresh}>
            {READ_AGAIN}
          </Button>
        ) : null}
      </div>
    );
  }
  if (!map || !model) return null;
  if (map.sessions.length === 0) {
    return (
      <div>
        <MachineDownLine down={down} nowMs={nowMs} />
        <p data-agent-map-empty="" className="p-3 text-sm text-muted-foreground">
          {emptyCopy}
        </p>
      </div>
    );
  }
  const machineChanged = () => {
    machines.reload();
    onRefresh?.();
  };
  const machinesShown = machines.read.kind === "ready" || machines.read.kind === "error";
  // MCAP-6b: "See". The panel opens only when it holds each machine that is down: a member reads only their own there.
  const panelStates = machines.read.kind === "ready" ? machines.read.data.states : undefined;
  const see = seeTarget(down, panelStates, model.sessions);
  const seeDown = () => {
    if (see === null) return;
    setMachinesOpen(see === "panel");
    if (see === "panel") return;
    // A People choice that hides the machine ends, as for a jump to a session.
    if (scope && see[0].person !== scope) setPerson("");
    const drawn = shape ? see.filter((s) => shape.sessions.some((x) => x.id === s.id)) : [];
    setSelection(drawn.length > 0 ? machineNodeSelection(see[0].person, drawn) : machineSelection(see[0]));
  };
  const downLine = <MachineDownLine down={down} nowMs={nowMs} phone={phone} onSee={see === null ? undefined : seeDown} />;

  const details =
    selection && title !== null ? (
      <AgentDetails
        model={model}
        selection={selection}
        // A session of the details opens the way to its card, so it always draws.
        // The phone has no map, so a click there changes no filter of its view.
        onSelect={(next) => (!phone && next.kind === "session" ? goToSession(next.id) : setSelection(next))}
        onOpenTask={openTask}
        personLabels={personLabels}
        nameOf={nameOf}
        nowMs={nowMs}
        read={selected ? reads.get(selected) : undefined}
        onRetryRead={retry}
        projectId={projectId}
        onReleased={onRefresh}
        mapSessions={shape?.sessions}
        tree={shape}
        machines={machineStates}
        me={me}
        admin={managesMachines}
        onMachineChanged={machineChanged}
      />
    ) : null;
  const sheet = (
    <Modal
      // MCAP-3: while the Machines panel is open, the details wait. A second dialog would cover it.
      open={details !== null && (phone || !docked) && !(machinesOpen && machinesShown)}
      onClose={() => setSelection(null)}
      title={title ?? ""}
      placement={phone ? "sheet" : "end"}
      size="md"
    >
      <div className="min-h-0 flex-1 overflow-y-auto p-3">{details}</div>
    </Modal>
  );
  // AMR-7: the cue of a stale map, and the note of a failed tree with its "Read again".
  // AMR-7: the note of a failed tree takes its own row, because it stays until
  // the member acts. The cue of a stale map sits inline beside the switch, so
  // a switch of Active or All moves no row of the canvas.
  const notes = treeFailed ? (
    <div aria-live="polite" data-agent-read-note="" className="flex shrink-0 items-center gap-2 px-3 py-1 text-xs text-muted-foreground">
      <span data-agent-tree-failed="">{TREE_FAILED_COPY}</span>
      {onRefresh ? (
        <Button variant="text" size="sm" onClick={onRefresh}>
          {READ_AGAIN}
        </Button>
      ) : null}
    </div>
  ) : null;
  /**
   * The live region of the cue. AMR-21: it takes no width while no new choice
   * loads (`sr-only`), so it leaves no hole in the toolbar. A new choice of
   * Active or All changes the controls beside it anyway.
   */
  const cue = (
    <span
      aria-live="polite"
      data-agent-loading-cue={stale ? "" : undefined}
      className={stale ? "shrink-0 whitespace-nowrap text-xs text-muted-foreground" : "sr-only"}
    >
      {stale ? LOADING_CUE : null}
    </span>
  );
  const truncated = (shown ?? map).truncated ? <p className="px-3 py-2 text-xs text-muted-foreground">{MAP_TRUNCATED_COPY}</p> : null;

  // MCAP-3: the Machines panel. A 404 of the read ("off") hides the button and the panel with no error.
  const pickedMachine =
    machines.read.kind === "ready" ? (machines.read.data.machines.find((m) => m.connection_id === machineId) ?? null) : null;
  // MCAP-6b: a machine that nobody uses is not in the count.
  const panelShown = machines.read.kind === "ready" ? panelRows(machines.read.data.machines, machines.read.data.states).shown : null;
  const machinesCount = panelShown?.length ?? null;
  const machinesTipText = machinesButtonTip(machinesCount, panelShown?.filter((r) => r.state?.state === "resting").length ?? 0);
  const idleWork = machines.read.kind === "ready" ? idleWorkTotal(machines.read.data.machines) : null;
  const pickMachine = (m: AgentMachine) => {
    setMachineId(m.connection_id);
    const on = sessionsOfMachine(model.sessions, m);
    setSelection(on.length > 0 ? machineSelection(on[0]) : null);
    // AMR-21b: under List the pick scrolls to its first row. Under Map nothing scrolls, so the pick is done now and a later List replays none.
    setPickN(pickN + 1);
    if (!listOn) listScrolledRef.current = { ...listScrolledRef.current, pick: pickN + 1 };
  };
  const machinesButton = machinesShown ? (
    <Button
      variant="secondary"
      size="sm"
      icon="Server"
      aria-label={machinesTipText}
      title={machinesTipText}
      selected={machinesOpen}
      className={TIGHT_PAD}
      data-agent-machines-button=""
      onClick={() => {
        setMachinesOpen(true);
        if (machines.read.kind === "error") machines.reload();
      }}
    >
      {/* AMR-21b: below 80 rem the word hides, as the words of Map and List. The name and the tip keep it. */}
      <span className={LAYOUT_WORD}>{MACHINES_BUTTON}</span>
      {machinesCount === null ? null : ` (${machinesCount})`}
    </Button>
  ) : null;
  const machinesPanel = machinesShown ? (
    <MachinesPanel
      open={machinesOpen}
      onClose={() => setMachinesOpen(false)}
      read={machines.read}
      phone={phone}
      nowMs={nowMs}
      nameOf={nameOf}
      me={me}
      admin={managesMachines}
      onChanged={onRefresh}
      pickedId={machineId}
      onPick={pickMachine}
      onRetry={machines.reload}
    />
  ) : null;
  // On a screen with the dock, the panel takes the dock and blocks nothing, so the lit agents show on the canvas.
  const machinesAside = machinesShown ? (
    <MachinesAside
      onClose={() => setMachinesOpen(false)}
      read={machines.read}
      nowMs={nowMs}
      nameOf={nameOf}
      me={me}
      admin={managesMachines}
      onChanged={onRefresh}
      pickedId={machineId}
      onPick={pickMachine}
      onRetry={machines.reload}
    />
  ) : null;

  if (phone) {
    // AMR-7: the phone keeps Active or All. All draws the whole map as an outline.
    const modes = (
      <div className="flex shrink-0 items-center px-3 pt-2">
        <ModeSwitch
          modes={MODES}
          mode={mode}
          onPick={(next) => keep({ person, mode: next })}
          label={MODE_SWITCH_LABEL}
        />
        {cue}
        {machinesButton ? <span className="ml-auto">{machinesButton}</span> : null}
      </div>
    );
    if (shape) {
      return (
        <div data-agent-lenses="phone" className="flex h-full min-h-0 flex-1 flex-col">
          {modes}
          {notes}
          {downLine}
          <AgentsOutline
            tree={shape}
            machines={machineStates}
            downIds={mutedIds}
            nowMs={nowMs}
            folds={treeFolds}
            subs={treeSubs}
            failed={treeFailed}
            find={find}
            onFind={setFind}
            onFold={(id, deep) => keepFolds(toggleFold(treeFolds, shape, id, deep))}
            onCollapseAll={() => foldTo(FOLDED_TREE)}
            onExpandAll={() => keepFolds(OPEN_TREE)}
            onOpenSession={openSession}
            nameOf={nameOf}
            byMachine={byMachine}
            onByMachine={pickByMachine}
          />
          {truncated}
          {sheet}
          {machinesPanel}
        </div>
      );
    }
    return (
      <div data-agent-lenses="phone" className="flex h-full min-h-0 flex-1 flex-col">
        {modes}
        {notes}
        {downLine}
        <AgentsPhone
          model={inUse ?? model}
          truncated={sessionsCut(map)}
          nowMs={nowMs}
          nameOf={nameOf}
          onOpenSession={openSession}
          onOpenTask={openTask}
          onOpenProject={onOpenProject ?? (() => undefined)}
          projectId={projectId}
          personLabels={personLabels}
          questionsOn={questions.on}
          onAnswered={onRefresh}
          find={find}
          onFind={setFind}
          advice={map?.advice ?? null}
          adviceOwner={projectId ? { email: mine, projectId } : null}
          waitShare={map?.waitShare ?? null}
          admin={map?.viewer === "admin"}
        />
        {truncated}
        {sheet}
        {machinesPanel}
      </div>
    );
  }

  // Decision G6: under Active with no active agent, say so and offer them all.
  const idle = blank === "idle";
  const emptyWords =
    blank === "empty" && choice === ME_VALUE ? NO_AGENT_OF_YOURS : blank === "empty" || blank === "no-match" ? NO_MATCH_COPY : null;
  const questionStop = selected ? stops.indexOf(selected) : -1;
  const at = questionStop >= 0 ? questionStop : Math.min(questionAt, Math.max(stops.length - 1, 0));
  const goQuestion = (by: number) => {
    const next = stepStop(at, by, stops.length);
    setQuestionAt(next);
    if (stops[next]) goToSession(stops[next]);
  };
  return (
    // MCAP-2: the host chips and the dock read the machine records of the one read above.
    <MachineRecords.Provider value={machineRecords}>
    <div data-agent-lenses="map" className="flex h-full min-h-0 flex-1">
      <div
        className="flex min-w-0 flex-1 flex-col"
        onKeyDown={(e) => {
          // AMR-9: Escape clears the station filter. The legend takes it first.
          if (e.key === "Escape" && !e.defaultPrevented && only) {
            e.preventDefault();
            setPicked(null);
          }
        }}
      >
        <div className="@container shrink-0 border-b border-border">
          <div role="toolbar" aria-label="Agent filters" className="flex flex-wrap items-center gap-x-2 gap-y-1 px-2 py-2 @max-[46rem]:gap-x-1">
            <SelectButton
              label={PEOPLE_LABEL}
              widthClass="w-36 @max-[46rem]:w-28 @max-[24rem]:w-28"
              value={choice}
              defaultValue=""
              onChange={(who) => {
                keep({ person: who, mode });
                setView((old) => ({ ...old, latest: null, window: null }));
                setSelection(null);
              }}
              options={[
                { value: "", label: EVERYONE },
                { value: ME_VALUE, label: ME },
                ...model.people.map((p) => ({ value: p.person, label: nameOf(p.person) })),
              ]}
            />
            <ModeSwitch
              modes={MODES}
              mode={mode}
              onPick={(next) => {
                // The raw choice: a person who left the map for a while stays kept.
                keep({ person, mode: next });
                setView((old) => ({ ...old, window: null }));
              }}
              label={MODE_SWITCH_LABEL}
              labelClass={MODE_WORD}
              buttonClass={TIGHT_PAD}
            />
            {cue}
            {whole ? (
              // AMR-21 and AMR-23: Map or List, under Active and All. The phone shows no switch.
              <span className="flex shrink-0" data-agent-layout-switch={layout}>
                <ModeSwitch
                  modes={LAYOUTS}
                  mode={layout}
                  onPick={pickLayout}
                  label={LAYOUT_SWITCH_LABEL}
                  labelClass={LAYOUT_WORD}
                  buttonClass={TIGHT_PAD}
                />
              </span>
            ) : null}
            {whole ? (
              // AMR-21b: from 56 rem the folds and the machine switch sit in the row. Below it they sit in one "More" menu, so the row never wraps for them.
              <>
                <div role="group" aria-label="Folds of the map" className={`${FOLDS_INLINE} items-center gap-0.5`} data-agent-tree-folds="">
                  <Button variant="ghost" size="sm" icon="ChevronsDownUp" aria-label={COLLAPSE_ALL} title={COLLAPSE_ALL} onClick={() => foldTo(FOLDED_TREE)}>
                    <span className={LAYOUT_WORD}>{COLLAPSE_ALL}</span>
                  </Button>
                  <Button variant="ghost" size="sm" icon="ChevronsUpDown" aria-label={EXPAND_ALL} title={EXPAND_ALL} onClick={() => keepFolds(OPEN_TREE)}>
                    <span className={LAYOUT_WORD}>{EXPAND_ALL}</span>
                  </Button>
                </div>
                {/* AMR-20d: the machine level of SW-106, on by default and kept for each account. */}
                <label className={`${SWITCH_INLINE} items-center gap-1.5 text-xs text-muted-foreground`} title={GROUP_BY_MACHINE_LABEL} data-agent-group-machine="">
                  <Switch checked={byMachine} onChange={pickByMachine} label={GROUP_BY_MACHINE_LABEL} />
                  <span className={LAYOUT_WORD}>{GROUP_BY_MACHINE_LABEL}</span>
                </label>
                <ToolbarMore
                  byMachine={byMachine}
                  onByMachine={pickByMachine}
                  onCollapseAll={() => foldTo(FOLDED_TREE)}
                  onExpandAll={() => keepFolds(OPEN_TREE)}
                />
              </>
            ) : null}
            {machinesButton}
            <div className="min-w-12 max-w-64 flex-1 basis-12">
              <Input
                inputSize="sm"
                icon="Search"
                value={find}
                onChange={(e) => setFind(e.target.value)}
                placeholder="Find"
                aria-label={FIND_LABEL}
              />
            </div>
            {/* AMR-23: Active draws no ended agent, so the Ended pill is of All. */}
            {(endedSet.size > 0 && mode === "all") || idleWork !== null ? (
              // IDLE-6c: the two halves of the pill stay together, so a wrap moves both.
              <div className="flex shrink-0 items-center gap-2" data-agent-pill="">
                {endedSet.size > 0 && mode === "all" ? (
                  <Button
                    variant="secondary"
                    size="sm"
                    icon={endedOpen ? "ChevronDown" : "ChevronRight"}
                    selected={endedOpen}
                    data-agent-ended-fold={endedOpen ? "open" : "folded"}
                    onClick={toggleEnded}
                  >
                    {endedPillText(endedSet.size)}
                  </Button>
                ) : null}
                {idleWork === null ? null : (
                  // A count, not a button. Plain text, so it never reads as a field or a control. The item detail stays in the report on the box.
                  <span className="whitespace-nowrap px-1 text-xs text-muted-foreground" data-agent-idle-work="">
                    {idleWorkText(idleWork)}
                  </span>
                )}
              </div>
            ) : null}
            {only && station ? (
              <Button
                variant="secondary"
                size="sm"
                icon="X"
                aria-label={`${CLEAR_STATION_LABEL}: ${STATION_WORDS[station]}`}
                data-agent-station-filter={station}
                onClick={() => setPicked(null)}
              >
                {STATION_WORDS[station]}
              </Button>
            ) : null}
            {stops.length > 0 ? (
              <div className="ml-auto flex items-center gap-0.5" role="group" aria-label={NEEDS_YOU} data-agent-question-pager="">
                <Button
                  variant="ghost"
                  size="icon-sm"
                  icon="ChevronLeft"
                  aria-label={QUESTIONS_COPY.previous}
                  onClick={() => goQuestion(-1)}
                />
                <Button variant="ghost" size="sm" className={TIGHT_PAD} title={NEEDS_YOU_TIP} onClick={() => goQuestion(0)}>
                  <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
                    <Icon name={lensIcon("you")} size={14} className="text-warning" aria-hidden />
                    <span className={LAYOUT_WORD}>{NEEDS_YOU}</span> {stops.length}
                  </span>
                </Button>
                <Button
                  variant="ghost"
                  size="icon-sm"
                  icon="ChevronRight"
                  aria-label={QUESTIONS_COPY.next}
                  onClick={() => goQuestion(1)}
                />
              </div>
            ) : null}
          </div>
        </div>
        {notes}
        {downLine}
        <AgentProgramStrip
          groups={program}
          station={only ? station : null}
          onFilter={onProgram}
          scale={scale}
          onScale={onScale}
          workingOn={workingOnly}
          topologyOn={topologyOnly}
          advice={map?.advice ?? null}
          adviceOwner={projectId ? { email: mine, projectId } : null}
        />
        {emptyWords ? (
          <p data-agent-lens-empty="" className="p-4 text-sm text-muted-foreground">
            {emptyWords}
          </p>
        ) : idle ? (
          <div data-agent-lens-idle="" className="flex flex-col items-start gap-2 p-4">
            <p className="text-sm text-foreground">{NO_AGENT_WORKS}</p>
            <Button variant="secondary" size="sm" onClick={() => keep({ person, mode: "all" })}>
              Show all {inScope.length}
            </Button>
          </div>
        ) : listOn && shape ? (
          // AMR-21: the whole map as the outline, at full width. The toolbar
          // above holds its Find and its folds, so it draws no tools of its own.
          // Fit, zoom, the legend and the minimap belong to the canvas only.
          <AgentsOutline
            tree={shape}
            machines={machineStates}
            downIds={mutedIds}
            nowMs={nowMs}
            folds={treeFolds}
            subs={treeSubs}
            failed={treeFailed}
            find={find}
            onFind={setFind}
            onFold={onOutlineFold}
            onOpenRow={onOutlineRow}
            focus={focus}
            scrolled={listScrolled}
            pick={pickN === 0 ? null : pickN}
            bounded
            onCollapseAll={() => foldTo(FOLDED_TREE)}
            onExpandAll={() => keepFolds(OPEN_TREE)}
            onOpenSession={openSession}
            nameOf={nameOf}
            tools={false}
            selectedId={selectionNodeId(selection)}
            // MCAP-3: a machine row of the Machines panel selects the rows of its agents, as it lights their cards.
            selectedIds={selectionNodeIds(model, selection, machinesOpen, pickedMachine)}
          />
        ) : (
          <AgentGraphLens
            model={model}
            options={options}
            selectedId={selectionNodeId(selection)}
            selectedIds={selectionNodeIds(model, selection, machinesOpen, pickedMachine)}
            nowMs={nowMs}
            subs={openSubs}
            actions={actions}
            focus={focus}
            minimap={minimap}
            onMinimap={toggleMinimap}
          />
        )}
        {truncated}
      </div>
      {docked && machinesOpen && machinesAside ? (
        machinesAside
      ) : docked && details !== null ? (
        <aside
          aria-label="Agent details"
          data-agent-dock=""
          className="flex min-h-0 w-[22rem] shrink-0 flex-col border-l border-border"
          onKeyDown={(e) => {
            if (e.key === "Escape" && !e.defaultPrevented) setSelection(null);
          }}
        >
          <div className="flex min-h-10 items-center gap-2 border-b border-border py-1 pl-3 pr-2">
            <h3 className="min-w-0 flex-1 truncate text-sm font-semibold text-foreground">{title}</h3>
            <Button variant="ghost" size="icon-sm" icon="X" aria-label="Close the details" onClick={() => setSelection(null)} />
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto p-3">{details}</div>
        </aside>
      ) : (
        sheet
      )}
      {docked ? null : machinesPanel}
    </div>
    </MachineRecords.Provider>
  );
}

export default AgentLenses;
