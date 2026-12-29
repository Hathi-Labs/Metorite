"use client";

/**
 * /studio/workflows/[id] — the visual workflow editor (RFC §5: three panes + run
 * console; spec F2–F6). React Flow canvas; palette + inspector are served
 * from the gateway catalog; Test ▸ runs the draft and streams per-node
 * status onto the canvas over SSE.
 */

import CardMenu from "@/components/studio/CardMenu";
import { useConfirmedDelete } from "@/components/studio/useConfirmedDelete";
import Button from "@/components/ui/Button";
import Icon from "@/components/Icon";
import Tabs from "@/components/Tabs";
import { useViewMode } from "@/components/ViewModeProvider";
import {
  DEFAULT_PHONE_TAB,
  PHONE_TABS,
  layoutFor,
  leftTabFor,
  phoneTabAfter,
  runConsoleCollapsed,
  visiblePanes,
  type PhoneTab,
} from "@/app/workflows/lib/editorPhone";
import { selectionAfterChange } from "@/app/workflows/lib/editorSelection";
import { useContainerWidth } from "@/app/workflows/lib/useContainerWidth";
import {
  Suspense,
  use,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  Background,
  BackgroundVariant,
  Controls,
  MarkerType,
  ReactFlow,
  ReactFlowProvider,
  addEdge,
  applyEdgeChanges,
  applyNodeChanges,
  useReactFlow,
  type Connection,
  type Edge,
  type EdgeChange,
  type Node,
  type NodeChange,
  type OnSelectionChangeParams,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { useTheme } from "next-themes";
import { useAccess } from "@/components/AccessProvider";
import { hasCapability } from "@/lib/access";
import CopilotPanel from "@/app/workflows/components/CopilotPanel";
import NodeInspector from "@/app/workflows/components/NodeInspector";
import NodePalette, { type PaletteDrop } from "@/app/workflows/components/NodePalette";
import RunConsole, { shownStatus, withNoData } from "@/app/workflows/components/RunConsole";
import TriggerPanel from "@/app/workflows/components/TriggerPanel";
import { CANVAS_STYLE } from "@/app/workflows/lib/canvasLook";
import { catalogOffersCrmEvents, catalogOffersWhatsapp, triggersSaved, triggersToSave } from "@/app/workflows/lib/eventTriggers";
import WorkflowEdge from "@/app/workflows/components/WorkflowEdge";
import WorkflowNode, { type CCNodeData } from "@/app/workflows/components/WorkflowNode";
import {
  ApiError,
  disableWorkflow,
  enableWorkflow,
  getCatalog,
  getWorkflow,
  publishWorkflow,
  rollbackWorkflow,
  runWorkflow,
  safeTestWorkflow,
  getRun,
  updateWorkflow,
  validateWorkflow,
} from "@/app/workflows/lib/api";
import { workflowDeleteCopy, workflowDeleteUrl } from "@/lib/studio/libraryDelete";
import { refusalNotice } from "@/app/workflows/lib/refusalNotice";
import { agentLabel } from "@/app/workflows/lib/types";
import { readOnlyNote } from "@/app/workflows/lib/humanStep";
import { keepSampleText, pinOf, readSample, sampleSaveProblem, sampleTextOf } from "@/app/workflows/lib/sampleData";
import { offersStudioPicker, startsRecordWrite, studioWriteSummary, writerRole } from "@/app/workflows/lib/studioWrite";
import { newWorkflowGraph, normalizeTriggerId } from "@/app/workflows/lib/triggerId";
import type {
  Catalog,
  GraphIssue,
  NodeResult,
  NodeType,
  RunEvent,
  TriggerSpec,
  WorkflowDetail,
  WorkflowGraph,
  WorkflowGraphNode,
} from "@/app/workflows/lib/types";

const nodeTypes = { ccNode: WorkflowNode };
const edgeTypes = { ccEdge: WorkflowEdge };

const TRIGGER_KIND_HINTS = [
  { kind: "manual" as const, hint: "Run button / POST /workflows/{id}/run" },
  { kind: "webhook" as const, hint: "per-workflow tokened URL (+ optional HMAC)" },
  { kind: "schedule" as const, hint: "cron expression, UTC" },
  { kind: "event" as const, hint: "platform events (Zoho/Gmail changes)" },
];

/** Edit-model graph → React Flow state (used on load and on copilot apply). */
function flowFromGraph(
  stored: WorkflowGraph,
  catalog: Catalog | null,
): { nodes: Node[]; edges: Edge[] } {
  // Task 3382: an old draft names its trigger node `trigger`, a reserved root.
  const graph = normalizeTriggerId(stored);
  const graphNodes = Array.isArray(graph?.nodes) ? graph.nodes : [];
  const graphEdges = Array.isArray(graph?.edges) ? graph.edges : [];
  return {
    nodes: graphNodes.map((n) => ({
      id: n.id,
      type: "ccNode",
      position: n.position ?? { x: 0, y: 0 },
      data: {
        label: n.data?.label ?? n.id,
        nodeType: n.type,
        config: n.data?.config ?? {},
        sampleText: sampleTextOf(n.data),
        ...describeNode(n.type, n.data?.config ?? {}, catalog),
      },
    })),
    // Branch labels and colour are derived at render time (displayEdges), so
    // nothing about presentation is baked into the persisted graph.
    edges: graphEdges.map((e) => ({
      id: e.id ?? `e_${e.source}_${e.sourceHandle ?? "out"}_${e.target}`,
      source: e.source,
      target: e.target,
      sourceHandle: e.sourceHandle ?? undefined,
    })),
  };
}

/** "2 hours" / "30 seconds" — the wait node's card summary. */
function humanDuration(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds <= 0) return "";
  const units: [number, string][] = [
    [86400, "day"],
    [3600, "hour"],
    [60, "minute"],
    [1, "second"],
  ];
  for (const [secs, name] of units) {
    if (seconds >= secs) {
      const n = Math.round((seconds / secs) * 10) / 10;
      return `${n} ${name}${n === 1 ? "" : "s"}`;
    }
  }
  return `${seconds}s`;
}

/**
 * Vertical distance between nodes that the editor places. A card is at most
 * 152 px tall at default and comfortable density, so 180 leaves a gap of 28 px
 * or more. A saved workflow can hold a pitch of 160 px, and the card fits that
 * too. Fence: `e2e/workflow-card-height.spec.ts`.
 */
const NODE_PITCH = 180;

/** Single-line clip for card text — the card clamps, this stops giant strings. */
function clip(value: unknown, max = 160): string {
  const s = String(value ?? "").replace(/\s+/g, " ").trim();
  return s.length > max ? `${s.slice(0, max - 1)}…` : s;
}

/**
 * What a card says about itself (RFC §5: "legible at a glance"). Every node
 * type answers the same three questions from its own config:
 *
 *   summary — what this step will do, in words
 *   detail  — the capability it is bound to (agent, action, expression)
 *   badges  — flags worth seeing before you select it, e.g. a destructive write
 *
 * Unconfigured nodes say so rather than rendering blank: a card that reads
 * "no agent selected yet" is the same signal the validator will give at publish.
 */
function describeNode(
  type: NodeType,
  config: Record<string, unknown>,
  catalog: Catalog | null,
): { summary: string; detail: string; badges: string[] } {
  const none = { summary: "", detail: "", badges: [] as string[] };

  if (type === "trigger") {
    return {
      summary: "Entry point — the payload arrives downstream as {{trigger.*}}.",
      detail: "",
      badges: [],
    };
  }

  if (type === "agent") {
    const agent = String(config.agent ?? "");
    const known = catalog?.agents.find((a) => a.name === agent);
    const message = clip(config.message);
    const model = String(config.model ?? "");
    return {
      summary:
        message ||
        clip(known?.description) ||
        (agent ? "Runs this agent with no instruction yet." : "No agent selected yet."),
      // The member's name of an offered step (WFC-2), and the stored name of
      // a retired one, so the card shows which assistant an old step runs.
      detail: known ? agentLabel(known) : agent,
      badges: model ? [model] : [],
    };
  }

  if (type === "tool") {
    const action = String(config.action ?? "");
    const tool = catalog?.tools.find((t) => t.action === action);
    const badges: string[] = [];
    if (tool?.integration) badges.push(tool.integration);
    if (tool?.destructive) badges.push("write");
    else if (tool?.read_only) badges.push("read-only");
    return {
      summary:
        clip(tool?.description) ||
        (action ? "Calls this action." : "No action selected yet."),
      detail: action,
      badges,
    };
  }

  if (type === "module") {
    const mod = catalog?.modules.find((m) => m.id === config.module_id);
    return {
      summary:
        clip(mod?.description) ||
        (mod ? "Runs this code module." : "No module selected yet."),
      detail: mod?.name ?? "",
      badges: mod ? ["code"] : [],
    };
  }

  if (type === "condition") {
    const expr = `${config.left ?? ""} ${config.op ?? ""} ${config.right ?? ""}`
      .replace(/\s+/g, " ")
      .trim();
    return {
      summary: expr
        ? "Takes the yes branch when this holds, the no branch otherwise."
        : "No test configured yet.",
      detail: expr,
      badges: [],
    };
  }

  if (type === "set") {
    const keys = Object.keys((config.assignments as object) ?? {});
    return {
      summary: keys.length
        ? `Assigns ${keys.length} variable${keys.length === 1 ? "" : "s"} into {{vars.*}}.`
        : "No assignments yet.",
      detail: keys.join(", "),
      badges: [],
    };
  }

  if (type === "approval") {
    return {
      summary:
        clip(config.message) ||
        "Pauses the run and waits in the Approvals inbox.",
      detail: "",
      badges: ["pauses run"],
    };
  }

  if (type === "wait") {
    const seconds = Number(config.seconds);
    const human = humanDuration(seconds);
    return {
      summary: human ? `Pauses for ${human}, then continues.` : "No duration set yet.",
      detail: human,
      badges: seconds > 60 ? ["parks the run"] : [],
    };
  }

  if (type === "output") {
    return {
      summary: "Yields the run's result and ends this path.",
      detail: clip(config.value, 60),
      badges: [],
    };
  }

  // WFC-4a-2a and 2b-1: a Studio write names its action. The owner approves each
  // record. The words come from the config alone and never name the record.
  if (type === "studio_write") return studioWriteSummary(config);

  // WFC-4a-1: a human step names its person, and the two types with no form
  // say why they cannot be set here.
  if (type === "human_step") {
    const title = clip(config.title);
    const who = String(config.assignee ?? "").trim();
    return {
      summary: title || "No title yet.",
      detail: who || "No person picked yet.",
      badges: ["waits for a person"],
    };
  }

  const note = readOnlyNote(type);
  if (note) return { summary: note, detail: "", badges: [] };

  return none;
}

function EditorInner({ id }: { id: string }) {
  const router = useRouter();
  const { resolvedTheme } = useTheme();
  const { screenToFlowPosition } = useReactFlow();
  // Publishing arms live triggers, so it needs its own authority (spec Q3).
  // Drafting, validating, and Test runs stay open to the workflows feature.
  const { access, loading: accessLoading } = useAccess();
  const canPublish = hasCapability(access, "workflows:publish");
  // E7a: below 768 px the editor draws one pane at a time under a tab bar
  // (`lib/editorPhone.ts`). These hooks sit above the early returns.
  const { isMobile } = useViewMode();
  // E7e: the width of the editor's own box decides too, because the shell
  // sidebar and the assistant take a part of the window. The loader and the
  // editor carry the same ref, so the width is known before the editor draws.
  const [editorBox, setEditorBox] = useState<HTMLDivElement | null>(null);
  const editorWidth = useContainerWidth(editorBox);
  const phone = layoutFor(isMobile, editorWidth) === "phone";
  const [phoneTab, setPhoneTab] = useState<PhoneTab>(DEFAULT_PHONE_TAB);

  const [detail, setDetail] = useState<WorkflowDetail | null>(null);
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [nodes, setNodes] = useState<Node[]>([]);
  const [edges, setEdges] = useState<Edge[]>([]);
  const [triggers, setTriggers] = useState<TriggerSpec[]>([]);
  const [name, setName] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [issues, setIssues] = useState<GraphIssue[]>([]);
  const [dirty, setDirty] = useState(false);
  /** A trigger changed and is not saved. A trigger goes live with its save, so a safe test leaves it out. */
  const [triggersDirty, setTriggersDirty] = useState(false);
  /** The newest triggers. A save compares them with the ones that it sent. */
  const triggersNow = useRef<TriggerSpec[] | null>(null);
  const unsaved = dirty || triggersDirty;
  const [saving, setSaving] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [showTriggers, setShowTriggers] = useState(false);
  const [showVersions, setShowVersions] = useState(false);
  const [showTestPayload, setShowTestPayload] = useState(false);
  const [testPayload, setTestPayload] = useState('{\n  "body": "example"\n}');
  const [runEvents, setRunEvents] = useState<RunEvent[]>([]);
  const [running, setRunning] = useState(false);
  /** The run that shows is a safe test (FO-61a). */
  const [safeRun, setSafeRun] = useState(false);
  /** What the page could not read of the live run. The console shows it in full. */
  const [runNote, setRunNote] = useState<string | null>(null);
  // Null until the member chooses: open on a desktop, shut on a phone (E7a).
  const [consoleCollapsed, setConsoleCollapsed] = useState<boolean | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  // The message of a refused save, shown in full inside the Trigger panel. The
  // top bar truncates `notice`, and a 403 for a Studio trigger needs its words.
  const [saveError, setSaveError] = useState<string | null>(null);
  // WS-STU I1b: the sentences of a refused rollback or enable. The top bar
  // truncates `notice`, so they show in full on the notice line under it.
  const [refusal, setRefusal] = useState<string | null>(null);
  const [leftTab, setLeftTab] = useState<"palette" | "copilot">("palette");
  // `steps` keeps the text of each sample data box, because `graph` holds no wrong text (FO-61b).
  const [undoState, setUndoState] = useState<{ graph: WorkflowGraph; steps: Node[] } | null>(null);
  /** Edge armed by its "+": the next block picked is spliced into it. */
  const [insertEdgeId, setInsertEdgeId] = useState<string | null>(null);
  /** Text handed from the canvas prompt bar to the Copilot, once. */
  const [copilotSeed, setCopilotSeed] = useState<{ text: string; n: number } | null>(
    null,
  );
  const [describe, setDescribe] = useState("");
  const counter = useRef(1);
  const esRef = useRef<EventSource | null>(null);
  /** One test at a time, from the press to the end of its run (FO-61a). */
  const testLock = useRef(false);
  /** The number of the newest test. A late answer of an older one changes nothing. */
  const testSeq = useRef(0);

  // ── Load ────────────────────────────────────────────────────────────────
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [wf, cat] = await Promise.all([getWorkflow(id), getCatalog()]);
        if (cancelled) return;
        setDetail(wf);
        setCatalog(cat);
        setName(wf.name);
        setTriggers(wf.triggers);
        const g = wf.graph ?? { nodes: [], edges: [] };
        const graphNodes: WorkflowGraphNode[] = Array.isArray(g.nodes)
          ? g.nodes
          : [];
        if (graphNodes.length === 0) {
          // Every workflow starts from its trigger (RFC §5.2), with a free id.
          setNodes(flowFromGraph(newWorkflowGraph(), cat).nodes);
          setDirty(true);
        } else {
          const flow = flowFromGraph(g, cat);
          setNodes(flow.nodes);
          setEdges(flow.edges);
        }
      } catch (e) {
        if (!cancelled)
          setLoadError(String(e instanceof Error ? e.message : e));
      }
    })();
    return () => {
      cancelled = true;
      esRef.current?.close();
    };
  }, [id]);

  // The same delete as the library card. A deleted workflow returns to the library.
  const remove = useConfirmedDelete(workflowDeleteUrl(id), workflowDeleteCopy(name || "Untitled workflow"), () => {
    esRef.current?.close();
    router.replace("/studio");
  });

  // ── Graph serialization ─────────────────────────────────────────────────
  const toGraph = useCallback((): WorkflowGraph => {
    return {
      nodes: nodes.map((n) => {
        const d = n.data as CCNodeData & { config: Record<string, unknown> };
        return {
          id: n.id,
          type: d.nodeType,
          position: { x: Math.round(n.position.x), y: Math.round(n.position.y) },
          data: { label: d.label, config: d.config ?? {}, ...pinOf(d.sampleText) },
        };
      }),
      edges: edges.map((e) => ({
        id: e.id,
        source: e.source,
        target: e.target,
        sourceHandle: (e.sourceHandle as string) ?? null,
      })),
    };
  }, [nodes, edges]);

  // `parts`: "draft" saves the name and the steps, and leaves the triggers out.
  // The gateway puts a saved trigger of a published workflow live at once.
  // "all" sends the triggers only when they changed here (`triggersToSave`).
  const save = useCallback(async (parts: "all" | "draft" = "all"): Promise<boolean> => {
    const withTriggers = parts === "all" && triggersDirty;
    setNotice(null);
    setRefusal(null);
    setSaveError(null);
    // FO-61b: a wrong text in a sample data box is never lost without a word.
    const wrong = sampleSaveProblem(nodes);
    if (wrong) {
      setRefusal(wrong);
      return false;
    }
    setSaving(true);
    try {
      const wf = await updateWorkflow(id, {
        name: name.trim() || "Untitled workflow",
        graph: toGraph(),
        ...triggersToSave(withTriggers, triggers),
      });
      // The save answer holds no versions or hook fields: keep what the page already has.
      setDetail((d) => (d ? { ...d, ...wf } : wf));
      // A trigger that changed while this save ran is still to save.
      if (triggersSaved(withTriggers, triggers, triggersNow.current)) setTriggersDirty(false);
      setDirty(false);
      return true;
    } catch (e) {
      // The gateway refused the steps: the toolbar cuts its words, the line under it does not.
      if (e instanceof ApiError && (e.status === 422 || e.status === 413)) setRefusal(refusalNotice(e));
      else setNotice(String(e instanceof Error ? e.message : e));
      setSaveError(String(e instanceof Error ? e.message : e));
      return false;
    } finally {
      setSaving(false);
    }
  }, [id, name, nodes, toGraph, triggers, triggersDirty]);

  // ── Canvas callbacks ────────────────────────────────────────────────────
  const onNodesChange = useCallback((changes: NodeChange[]) => {
    setNodes((ns) => applyNodeChanges(changes, ns));
    if (changes.some((c) => c.type !== "select" && c.type !== "dimensions"))
      setDirty(true);
  }, []);

  const onEdgesChange = useCallback((changes: EdgeChange[]) => {
    setEdges((es) => applyEdgeChanges(changes, es));
    if (changes.some((c) => c.type !== "select")) setDirty(true);
  }, []);

  // E7e: ONE handler for the life of the page. React Flow reports the
  // selection again each time this prop changes, and an inline arrow then
  // cleared the step that a tap on the palette had just selected. The ref
  // holds what the canvas had selected before each report
  // (`lib/editorSelection.ts`).
  const canvasSelection = useRef<string[]>([]);
  const onSelectionChange = useCallback(({ nodes: sel }: OnSelectionChangeParams) => {
    const before = canvasSelection.current;
    const after = sel.map((n) => n.id);
    canvasSelection.current = after;
    setSelectedId((cur) => selectionAfterChange(cur, before, after));
  }, []);

  const onConnect = useCallback((conn: Connection) => {
    setEdges((es) =>
      addEdge(
        {
          ...conn,
          id: `e_${conn.source}_${conn.sourceHandle ?? "out"}_${conn.target}`,
        },
        es,
      ),
    );
    setDirty(true);
  }, []);

  /**
   * Add a block. Three ways in, one implementation: dropped at a point, armed
   * on an edge (spliced between its two ends, the old edge replaced), or
   * appended below the graph when neither applies.
   */
  const addNode = useCallback(
    (drop: PaletteDrop, position?: { x: number; y: number }) => {
      // A drop may carry a chain (WFC-4a-2a: a Human approval, then the Studio
      // write). Each block is added, and each is joined to the next by ONE edge.
      const chain = [drop, ...(drop.then ?? [])];
      const ids = chain.map(
        (d) => `${d.nodeType}_${counter.current++}${Date.now().toString(36).slice(-3)}`,
      );
      const splice = insertEdgeId
        ? (edges.find((e) => e.id === insertEdgeId) ?? null)
        : null;
      const source = splice ? nodes.find((n) => n.id === splice.source) : null;
      const target = splice ? nodes.find((n) => n.id === splice.target) : null;

      let where = position;
      if (!where && source && target) {
        where = {
          x: Math.round((source.position.x + target.position.x) / 2),
          y: Math.round((source.position.y + target.position.y) / 2),
        };
      }
      if (!where) {
        const maxY = nodes.reduce((acc, n) => Math.max(acc, n.position.y), 0);
        where = { x: 140, y: maxY + NODE_PITCH };
      }
      const first = where;

      // E7e: the last new step is selected on the canvas too, so React Flow
      // reports it, and the canvas and the inspector show the same step.
      setNodes((ns) => [
        ...ns.map((n) => (n.selected ? { ...n, selected: false } : n)),
        ...chain.map((d, i) => ({
          id: ids[i],
          type: "ccNode",
          position: { x: first.x, y: first.y + i * NODE_PITCH },
          selected: i === chain.length - 1,
          data: {
            label: d.label,
            nodeType: d.nodeType,
            config: d.config,
            ...describeNode(d.nodeType, d.config, catalog),
          },
        })),
      ]);
      const inner = ids.slice(1).map((nid, i) => ({
        id: `e_${ids[i]}_out_${nid}`,
        source: ids[i],
        target: nid,
      }));
      const last = ids[ids.length - 1];
      if (splice) {
        setEdges((es) => [
          ...es.filter((e) => e.id !== splice.id),
          {
            id: `e_${splice.source}_${splice.sourceHandle ?? "out"}_${ids[0]}`,
            source: splice.source,
            target: ids[0],
            sourceHandle: (splice.sourceHandle as string) ?? undefined,
          },
          ...inner,
          { id: `e_${last}_out_${splice.target}`, source: last, target: splice.target },
        ]);
        setInsertEdgeId(null);
      } else if (inner.length > 0) {
        setEdges((es) => [...es, ...inner]);
      }
      setSelectedId(last);
      setDirty(true);
    },
    [catalog, edges, nodes, insertEdgeId],
  );

  const onDrop = useCallback(
    (e: React.DragEvent) => {
      e.preventDefault();
      const raw = e.dataTransfer.getData("application/cc-workflow-node");
      if (!raw) return;
      try {
        const drop = JSON.parse(raw) as PaletteDrop;
        addNode(drop, screenToFlowPosition({ x: e.clientX, y: e.clientY }));
      } catch {
        /* malformed drag payload — ignore */
      }
    },
    [addNode, screenToFlowPosition],
  );

  const selected = useMemo(() => {
    const n = nodes.find((x) => x.id === selectedId);
    if (!n) return null;
    const d = n.data as CCNodeData & { config: Record<string, unknown> };
    return {
      id: n.id,
      type: d.nodeType,
      position: n.position,
      data: { label: d.label, config: d.config ?? {} },
    } as WorkflowGraphNode;
  }, [nodes, selectedId]);

  // WFC-4a-2a: a Studio write runs as the owner of the workflow, so only the
  // owner sees its palette item and its form. While access loads, nobody does.
  const studioRole = writerRole(detail?.owner_email, access?.email, accessLoading);
  const studioWrite = useMemo(
    () => ({
      role: studioRole,
      ownerEmail: detail?.owner_email ?? "",
      nodes: nodes.map((n) => ({ id: n.id, type: (n.data as CCNodeData).nodeType })),
      edges: edges.map((e) => ({
        source: e.source,
        target: e.target,
        sourceHandle: (e.sourceHandle as string | null | undefined) ?? null,
      })),
      started: startsRecordWrite(triggers),
      triggers,
    }),
    [studioRole, detail?.owner_email, nodes, edges, triggers],
  );

  const upstreamIds = useMemo(() => {
    if (!selectedId) return [];
    const parents = new Map<string, string[]>();
    for (const e of edges) {
      parents.set(e.target, [...(parents.get(e.target) ?? []), e.source]);
    }
    const seen = new Set<string>();
    const stack = [...(parents.get(selectedId) ?? [])];
    while (stack.length) {
      const cur = stack.pop()!;
      if (seen.has(cur)) continue;
      seen.add(cur);
      stack.push(...(parents.get(cur) ?? []));
    }
    // The trigger node's data is the `{{trigger.*}}` root, whatever its id.
    for (const n of nodes) {
      if ((n.data as CCNodeData).nodeType === "trigger") seen.delete(n.id);
    }
    return [...seen];
  }, [edges, nodes, selectedId]);

  /**
   * The trigger card reads from the Triggers panel, not from its own config —
   * "Schedule · 0 9 * * 1-5" on the card is the thing makers keep re-opening
   * the panel to check. Derived at render so editing a trigger updates it.
   */
  const triggerFacts = useMemo(() => {
    const live = triggers.filter((t) => t.enabled);
    const detail = live.length
      ? live
          .map((t) =>
            t.kind === "schedule" && t.config?.cron
              ? `${t.kind} · ${String(t.config.cron)}`
              : t.kind,
          )
          .join("  ·  ")
      : "manual";
    return {
      detail,
      badges: live.length === 0 ? ["run manually"] : [],
    };
  }, [triggers]);

  const displayNodes = useMemo(
    () =>
      nodes.map((n) => {
        const d = n.data as CCNodeData;
        if (d.nodeType === "trigger") return { ...n, data: { ...d, ...triggerFacts } };
        // FO-61b: the card says that the step holds sample data.
        return readSample(d.sampleText).value === undefined
          ? n
          : { ...n, data: { ...d, badges: [...(d.badges ?? []), "sample data"] } };
      }),
    [nodes, triggerFacts],
  );

  const armInsert = useCallback(
    (edgeId: string) =>
      setInsertEdgeId((cur) => {
        if (cur !== edgeId) {
          setLeftTab("palette");
          setPhoneTab(phoneTabAfter("arm"));
        }
        return cur === edgeId ? null : edgeId;
      }),
    [],
  );

  /**
   * Edge presentation (mockup §.edge-path): the branch a condition took is
   * labelled and coloured, and the wire the run is flowing through lights up —
   * during a Test run you should be able to follow the path without reading the
   * console. None of this is persisted; `edges` stays the edit-model.
   */
  const displayEdges = useMemo(() => {
    const statusOf = new Map(
      nodes.map((n) => [n.id, (n.data as CCNodeData).runStatus]),
    );
    return edges.map((e) => {
      const branch =
        e.sourceHandle === "true" || e.sourceHandle === "false"
          ? (e.sourceHandle as "true" | "false")
          : null;
      const from = statusOf.get(e.source);
      const to = statusOf.get(e.target);
      const hot =
        from === "ok" &&
        (to === "running" || to === "waiting" || to === "ok" || to === "error");
      const stroke = hot
        ? "var(--primary)"
        : branch === "true"
          ? "var(--success)"
          : "var(--muted-foreground)";
      return {
        ...e,
        type: "ccEdge",
        animated: hot && to !== "ok",
        style: {
          stroke,
          strokeWidth: hot ? 2.2 : 1.6,
          strokeOpacity: hot ? 1 : branch === "true" ? 0.75 : 0.5,
          strokeDasharray: branch === "false" ? "5 4" : undefined,
        },
        markerEnd: {
          type: MarkerType.ArrowClosed,
          width: 14,
          height: 14,
          color: stroke,
        },
        data: {
          branch,
          hot,
          onInsert: armInsert,
          insertArmed: insertEdgeId === e.id,
        },
      } as Edge;
    });
  }, [edges, nodes, armInsert, insertEdgeId]);

  const patchSelected = useCallback(
    (patch: Record<string, unknown>) => {
      if (!selectedId) return;
      setNodes((ns) =>
        ns.map((n) => {
          if (n.id !== selectedId) return n;
          const d = n.data as CCNodeData & { config: Record<string, unknown> };
          const config = { ...d.config, ...patch };
          return {
            ...n,
            data: { ...d, config, ...describeNode(d.nodeType, config, catalog) },
          };
        }),
      );
      setDirty(true);
    },
    [selectedId, catalog],
  );

  const relabelSelected = useCallback(
    (label: string) => {
      if (!selectedId) return;
      setNodes((ns) =>
        ns.map((n) =>
          n.id === selectedId ? { ...n, data: { ...n.data, label } } : n,
        ),
      );
      setDirty(true);
    },
    [selectedId],
  );

  const setSelectedSample = useCallback(
    (sampleText: string) => {
      if (!selectedId) return;
      setNodes((ns) =>
        ns.map((n) => (n.id === selectedId ? { ...n, data: { ...n.data, sampleText } } : n)),
      );
      setDirty(true);
    },
    [selectedId],
  );

  const deleteSelected = useCallback(() => {
    if (!selectedId) return;
    setNodes((ns) => ns.filter((n) => n.id !== selectedId));
    setEdges((es) =>
      es.filter((e) => e.source !== selectedId && e.target !== selectedId),
    );
    setSelectedId(null);
    setDirty(true);
  }, [selectedId]);

  // ── Copilot: apply / undo / catalog refresh ─────────────────────────────
  const applyCopilotGraph = useCallback(
    (graph: WorkflowGraph) => {
      setUndoState({ graph: toGraph(), steps: nodes }); // snapshot for one-click undo
      const flow = flowFromGraph(graph, catalog);
      setNodes((ns) => keepSampleText(flow.nodes, ns));
      setEdges(flow.edges);
      setSelectedId(null);
      setDirty(true);
    },
    [toGraph, nodes, catalog],
  );

  const undoCopilot = useCallback(() => {
    if (!undoState) return;
    const flow = flowFromGraph(undoState.graph, catalog);
    setNodes((ns) => keepSampleText(flow.nodes, [...undoState.steps, ...ns]));
    setEdges(flow.edges);
    setUndoState(null);
    setDirty(true);
  }, [undoState, catalog]);

  const refreshCatalog = useCallback(async () => {
    try {
      setCatalog(await getCatalog());
    } catch {
      /* palette keeps the last good catalog */
    }
  }, []);

  // ── Actions ─────────────────────────────────────────────────────────────
  const applyIssues = useCallback((next: GraphIssue[]) => {
    setIssues(next);
    setNodes((ns) =>
      ns.map((n) => ({
        ...n,
        data: {
          ...n.data,
          issueCount: next.filter((i) => i.node_id === n.id).length,
        },
      })),
    );
  }, []);

  const onValidate = useCallback(async () => {
    setBusy("validate");
    setNotice(null);
    setRefusal(null);
    try {
      if (!(await save())) return;
      const res = await validateWorkflow(id);
      applyIssues(res.issues);
      setNotice(res.ok ? "Graph is valid." : `${res.issues.length} issue(s) found.`);
    } catch (e) {
      setNotice(String(e instanceof Error ? e.message : e));
    } finally {
      setBusy(null);
    }
  }, [id, save, applyIssues]);

  const setNodeRunStatus = useCallback(
    (
      nodeId: string,
      status: CCNodeData["runStatus"],
      durationMs?: number,
    ) => {
      setNodes((ns) =>
        ns.map((n) =>
          n.id === nodeId
            ? {
                ...n,
                data: {
                  ...n.data,
                  runStatus: status,
                  // The card keeps the last known duration while the node is
                  // running again; a finished event overwrites it.
                  durationMs:
                    typeof durationMs === "number"
                      ? durationMs
                      : status === "running"
                        ? undefined
                        : (n.data as CCNodeData).durationMs,
                },
              }
            : n,
        ),
      );
    },
    [],
  );

  // History drill-in (spec F9): paint a recorded run's node_results onto the
  // canvas (null clears). Nodes added since that run simply stay unpainted.
  const paintRunResults = useCallback(
    (results: Record<string, NodeResult> | null, safe = false) => {
      setNodes((ns) =>
        ns.map((n) => {
          const r = results?.[n.id];
          const status = shownStatus(r, safe) as CCNodeData["runStatus"];
          return {
            ...n,
            data: {
              ...n.data,
              runStatus: status,
              durationMs: status === "skipped" ? undefined : r?.duration_ms,
            },
          };
        }),
      );
    },
    [],
  );

  const stepNames = useMemo(
    () => Object.fromEntries(nodes.map((n) => [n.id, (n.data as CCNodeData).label])),
    [nodes],
  );

  // `how`: "real" runs each step, "safe" sends nothing (FO-61a), and a run id
  // is a safe test with the stored input of that past run.
  const onTest = useCallback(async (how: "real" | "safe" | { again: string } = "real") => {
    if (testLock.current) return;
    testLock.current = true;
    const seq = ++testSeq.current;
    let streaming = false;
    const safe = how !== "real";
    setBusy(how === "real" ? "test" : "safe");
    setSafeRun(safe);
    setNotice(null);
    setRefusal(null);
    setRunNote(null);
    setRunEvents([]);
    setConsoleCollapsed(false);
    setNodes((ns) =>
      ns.map((n) => ({
        ...n,
        data: { ...n.data, runStatus: undefined, durationMs: undefined },
      })),
    );
    try {
      if (!(await save(safe ? "draft" : "all"))) return;
      let payload: Record<string, unknown> = {};
      try {
        // A run again reads its input on the server, never from this box.
        if (typeof how === "string") payload = JSON.parse(testPayload || "{}");
      } catch {
        setNotice("Test payload is not valid JSON");
        return;
      }
      const res =
        how === "real"
          ? await runWorkflow(id, payload, true)
          : await safeTestWorkflow(id, how === "safe" ? { payload } : { from_run_id: how.again });
      setRunning(true);
      const es = new EventSource(`/api/workflows/runs/${res.run_id}/stream`);
      esRef.current = es;
      streaming = true;
      const over = () => {
        setRunning(false);
        es.close();
        if (testSeq.current === seq) testLock.current = false;
      };
      es.onmessage = (ev) => {
        try {
          const event = JSON.parse(ev.data) as RunEvent;
          setRunEvents((prev) => [...prev, event]);
          if (event.event === "node" && event.node_id) {
            const status = shownStatus(event, safe);
            setNodeRunStatus(
              event.node_id,
              status as CCNodeData["runStatus"],
              status === "skipped" ? undefined : event.duration_ms,
            );
          }
          if (event.event === "run" && event.status !== "running") {
            over();
            // The stream does not carry which steps had no data to read.
            if (safe) {
              void getRun(res.run_id)
                .then((run) => {
                  if (testSeq.current !== seq) return;
                  setRunEvents((prev) => withNoData(prev, run));
                })
                .catch(() => {
                  if (testSeq.current !== seq) return;
                  setRunNote("The page could not read which steps had no data. Open this run from History.");
                });
            }
          }
        } catch {
          /* ignore malformed frames */
        }
      };
      es.onerror = () => {
        over();
        if (testSeq.current !== seq) return;
        setRunNote("The page lost this run before its end. Open it from History.");
      };
    } catch (e) {
      const err = e instanceof ApiError ? e : null;
      if (err && err.issues().length) {
        applyIssues(err.issues());
        setNotice("Fix the validation issues, then test again.");
      } else {
        setNotice(String(e instanceof Error ? e.message : e));
      }
      setRunning(false);
    } finally {
      if (!streaming) testLock.current = false;
      setBusy(null);
    }
  }, [id, save, testPayload, applyIssues, setNodeRunStatus]);

  // Rollback = republish an old version (spec F6). The draft canvas is left
  // alone — only the LIVE version changes; detail refreshes for the badge.
  const onRollback = useCallback(
    async (version: number) => {
      setBusy("rollback");
      setNotice(null);
      setRefusal(null);
      try {
        const res = await rollbackWorkflow(id, version);
        const wf = await getWorkflow(id);
        setDetail(wf);
        setShowVersions(false);
        setNotice(
          `Rolled back — v${res.version} is live (a copy of v${res.rolled_back_to})` +
            (res.warnings.length
              ? ` · ${res.warnings.length} catalog warning(s); validate the draft.`
              : "."),
        );
      } catch (e) {
        // WS-STU I1b: a 422 issue list reads as plain sentences, in full. The
        // issues belong to the old version, so they never go on the canvas.
        setRefusal(refusalNotice(e));
      } finally {
        setBusy(null);
      }
    },
    [id],
  );

  // Take offline — the deliberate half of spec R2's disabled state. Keeps the
  // published version intact; only the triggers stop.
  const onDisable = useCallback(async () => {
    setBusy("disable");
    setNotice(null);
    setRefusal(null);
    try {
      await disableWorkflow(id);
      const wf = await getWorkflow(id);
      setDetail(wf);
      setShowVersions(false);
      setNotice("Taken offline — no trigger fires until you re-enable it.");
    } catch (e) {
      setNotice(String(e instanceof Error ? e.message : e));
    } finally {
      setBusy(null);
    }
  }, [id]);

  // Re-enable = put the existing live version back on its triggers (spec R2).
  // Distinct from Publish on purpose: when the auto-disable policy trips on a
  // transient outage, the graph is fine and a new version would be noise.
  const onEnable = useCallback(async () => {
    setBusy("enable");
    setNotice(null);
    setRefusal(null);
    try {
      const res = await enableWorkflow(id);
      setDetail((d) =>
        d
          ? { ...d, status: "published", disabled_reason: null, disabled_at: null }
          : d,
      );
      setNotice(
        res.already_live
          ? "Already live."
          : `Re-enabled — v${res.version} is live again.`,
      );
    } catch (e) {
      // WS-STU I1b: the same plain sentences in full, and none on the canvas.
      setRefusal(refusalNotice(e));
    } finally {
      setBusy(null);
    }
  }, [id]);

  const onPublish = useCallback(async () => {
    setBusy("publish");
    setNotice(null);
    setRefusal(null);
    try {
      if (!(await save())) return;
      const res = await publishWorkflow(id);
      applyIssues([]);
      setDetail((d) =>
        d ? { ...d, status: "published", latest_version: res.version } : d,
      );
      setNotice(`Published v${res.version} — triggers are live.`);
    } catch (e) {
      const err = e instanceof ApiError ? e : null;
      if (err && err.issues().length) {
        applyIssues(err.issues());
        setNotice("Publish blocked — fix the validation issues.");
      } else {
        setNotice(String(e instanceof Error ? e.message : e));
      }
    } finally {
      setBusy(null);
    }
  }, [id, save, applyIssues]);

  // ── Render ──────────────────────────────────────────────────────────────
  if (loadError) {
    return (
      <div className="flex flex-col items-center justify-center h-full gap-3">
        <p className="text-sm text-destructive">{loadError}</p>
        <button
          onClick={() => router.push("/studio")}
          className="text-xs text-muted-foreground hover:text-foreground underline"
        >
          Back to workflows
        </button>
      </div>
    );
  }
  if (!detail) {
    return (
      <div ref={setEditorBox} className="flex items-center justify-center h-full">
        <Icon name="Loader2" className="w-5 h-5 animate-spin text-muted-foreground" />
      </div>
    );
  }

  const published = detail.status === "published";
  // E7a: a desktop draws the three panes, a phone the one pane of its tab.
  // E7e: `phone` is the phone layout, so a narrow editor box takes it too.
  const panes = visiblePanes(phone, phoneTab, leftTab);
  const leftShown = panes.includes(leftTab);
  const canvasShown = panes.includes("canvas");
  const inspectorShown = panes.includes("inspector");
  const openPhoneTab = (id: string) => {
    const tab = id as PhoneTab;
    setPhoneTab(tab);
    setLeftTab((cur) => leftTabFor(tab, cur));
  };

  return (
    <div ref={setEditorBox} className="flex flex-col h-full min-h-0 overflow-hidden relative">
      {/* Topbar. On a phone it wraps: the name on top, the trigger and the actions below (E7a). */}
      <div
        className={
          phone
            ? "flex flex-wrap items-center gap-x-2 gap-y-1.5 px-3 py-2 border-b border-border shrink-0"
            : "flex items-center gap-2 px-3 sm:px-4 py-2 border-b border-border shrink-0"
        }
      >
        <Link
          href="/studio"
          className="p-1.5 rounded-lg text-muted-foreground hover:text-foreground hover:bg-secondary tech-transition"
        >
          <Icon name="ArrowLeft" className="w-4 h-4" />
        </Link>
        <input
          value={name}
          aria-label="Workflow name"
          onChange={(e) => {
            setName(e.target.value);
            setDirty(true);
          }}
          className={`bg-transparent text-sm font-semibold text-foreground focus:outline-none focus:ring-1 focus:ring-ring rounded-md px-1.5 py-0.5 min-w-0 ${phone ? "flex-1" : "w-48 sm:w-64"}`}
        />
        <div className="relative shrink-0">
          <button
            onClick={() =>
              detail.versions.length > 0 && setShowVersions((s) => !s)
            }
            disabled={detail.versions.length === 0}
            title={
              detail.versions.length > 0
                ? "Version history — roll back to an earlier version"
                : undefined
            }
            className={`text-[10px] px-2 py-0.5 rounded-full border ${
              published
                ? "bg-success/10 text-success border-success/20"
                : "bg-warning/10 text-warning border-warning/20"
            } ${detail.versions.length > 0 ? "hover:ring-1 hover:ring-ring cursor-pointer" : "cursor-default"}`}
          >
            {detail.status}
            {detail.latest_version ? ` · v${detail.latest_version}` : ""}
          </button>
          {showVersions && (
            <div className={`absolute ${phone ? "right-0" : "left-0"} top-7 z-30 w-80 rounded-xl border border-border bg-popover shadow-lg p-2`}>
              <div className="text-[10px] font-medium text-muted-foreground uppercase tracking-wide px-1.5 pb-1">
                Versions — rollback republishes a copy
              </div>
              <div className="max-h-64 overflow-y-auto scrollbar-thin">
                {[...detail.versions]
                  .sort((a, b) => b.version - a.version)
                  .map((v) => (
                    <div
                      key={v.version}
                      className="flex items-center gap-2 px-1.5 py-1 text-[11px] rounded-md hover:bg-secondary/50"
                    >
                      <span className="text-foreground font-medium">
                        v{v.version}
                      </span>
                      <span className="text-muted-foreground truncate">
                        {v.published_by}
                      </span>
                      <span className="ml-auto text-muted-foreground shrink-0">
                        {v.published_at
                          ? new Date(v.published_at).toLocaleString()
                          : ""}
                      </span>
                      {v.version === detail.latest_version && published ? (
                        <span className="text-[10px] px-1.5 py-0.5 rounded-full bg-success/10 text-success border border-success/20 shrink-0">
                          live
                        </span>
                      ) : (
                        <button
                          onClick={() => onRollback(v.version)}
                          disabled={busy !== null || !canPublish}
                          title={
                            canPublish
                              ? undefined
                              : "Rolling back changes the live version — needs workflows:publish."
                          }
                          className="text-[10px] px-1.5 py-0.5 rounded-md border border-border text-foreground hover:bg-secondary tech-transition disabled:opacity-50 disabled:cursor-not-allowed shrink-0"
                        >
                          {busy === "rollback" ? (
                            <Icon name="Loader2" className="w-3 h-3 animate-spin" />
                          ) : (
                            "Roll back"
                          )}
                        </button>
                      )}
                    </div>
                  ))}
              </div>
              {published && (
                <div className="border-t border-border mt-1.5 pt-1.5">
                  <button
                    onClick={onDisable}
                    disabled={busy !== null || !canPublish}
                    title={
                      canPublish
                        ? "Stop every trigger without deleting anything"
                        : "Disabling changes what runs live — needs workflows:publish."
                    }
                    className="w-full flex items-center gap-1.5 px-1.5 py-1 text-[11px] rounded-md text-muted-foreground hover:text-destructive hover:bg-secondary/50 tech-transition disabled:opacity-50 disabled:cursor-not-allowed"
                  >
                    {busy === "disable" ? (
                      <Icon name="Loader2" className="w-3 h-3 animate-spin" />
                    ) : (
                      <Icon name="Power" className="w-3 h-3" />
                    )}
                    Take offline — stops all triggers, keeps the version
                  </button>
                </div>
              )}
            </div>
          )}
        </div>
        {phone && <div aria-hidden="true" className="basis-full" />}
        {/* What fires this workflow, said in words — the mockup's trigger chip */}
        <button
          onClick={() => setShowTriggers((s) => !s)}
          title="Configure triggers"
          className={`flex items-center gap-1.5 text-[11px] px-2.5 py-1 rounded-full border border-cat-12/30 bg-cat-12/10 text-cat-12 hover:bg-cat-12/15 tech-transition ${phone ? "min-w-0 flex-1 max-w-fit" : "shrink-0 max-w-56"}`}
        >
          <Icon name="Zap" className="w-3 h-3 shrink-0" />
          <span className="truncate">
            {triggerFacts.detail === "manual"
              ? "Trigger: run manually"
              : `Trigger: ${triggerFacts.detail}`}
          </span>
        </button>

        <div className="ml-auto flex items-center gap-1.5 shrink-0">
          {/* E7e: the phone layout shows the notice on its own line, also from 768 px. */}
          {notice && !phone && (
            <span className="hidden md:inline text-[11px] text-muted-foreground max-w-64 truncate">
              {notice}
            </span>
          )}
          {/* On a phone, Save and Validate show their icon and keep their name for a screen reader. */}
          <button
            onClick={() => void save()}
            disabled={saving || !unsaved}
            aria-label={phone ? (unsaved ? "Save" : "Saved") : undefined}
            className="rounded-lg border border-border px-2.5 py-1.5 text-xs text-foreground hover:bg-secondary tech-transition flex items-center gap-1 disabled:opacity-50"
          >
            {saving ? (
              <Icon name="Loader2" className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <Icon name="Save" className="w-3.5 h-3.5" />
            )}
            {phone ? null : unsaved ? "Save" : "Saved"}
          </button>
          <button
            onClick={onValidate}
            disabled={busy !== null}
            aria-label={phone ? "Validate" : undefined}
            className="rounded-lg border border-border px-2.5 py-1.5 text-xs text-foreground hover:bg-secondary tech-transition flex items-center gap-1 disabled:opacity-50"
          >
            {busy === "validate" ? (
              <Icon name="Loader2" className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <Icon name="ShieldCheck" className="w-3.5 h-3.5" />
            )}
            {phone ? null : "Validate"}
          </button>
          {/* A phone has no room for a fifth button, so Safe test is in the menu there. */}
          {!phone && <button
            onClick={() => void onTest("safe")}
            disabled={busy !== null || running}
            title="Runs only the data steps of the draft. Nothing is sent."
            className="rounded-lg border border-border px-2.5 py-1.5 text-xs font-medium text-foreground hover:bg-secondary tech-transition flex items-center gap-1 disabled:opacity-50"
          >
            {busy === "safe" || (running && safeRun) ? (
              <Icon name="Loader2" className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <Icon name="FlaskConical" className="w-3.5 h-3.5" />
            )}
            Safe test
          </button>}
          <div className="flex items-center">
            <button
              onClick={() => {
                if (phone) setPhoneTab(phoneTabAfter("test"));
                void onTest("real");
              }}
              disabled={busy !== null || running}
              title="Runs each step of the draft for real"
              className="rounded-l-lg border border-border px-2.5 py-1.5 text-xs font-medium text-foreground hover:bg-secondary tech-transition flex items-center gap-1 disabled:opacity-50"
            >
              {busy === "test" || (running && !safeRun) ? (
                <Icon name="Loader2" className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <Icon name="Play" className="w-3.5 h-3.5" />
              )}
              Test
            </button>
            <button
              onClick={() => setShowTestPayload((s) => !s)}
              className="rounded-r-lg border border-l-0 border-border px-1 py-1.5 text-muted-foreground hover:bg-secondary tech-transition"
              title="Sample trigger payload"
            >
              <Icon name="ChevronDown" className="w-3.5 h-3.5" />
            </button>
          </div>
          {/* On a phone, Publish is the icon button of the Studio IDE. */}
          <Button size={phone ? "icon" : "none"} layout={phone ? undefined : "flex items-center"} onClick={onPublish} disabled={busy !== null || !canPublish} aria-label={phone ? "Publish" : undefined} title={
              canPublish
                ? undefined
                : "Publishing needs the workflows:publish permission — ask an admin. You can still edit and Test this draft."
            } className={phone ? undefined : "px-2.5 py-1.5 text-xs gap-1"}>
            {busy === "publish" ? (
              <Icon name="Loader2" className="w-3.5 h-3.5 animate-spin" />
            ) : published ? (
              <Icon name="BadgeCheck" className="w-3.5 h-3.5" />
            ) : (
              <Icon name="Rocket" className="w-3.5 h-3.5" />
            )}
            {phone ? null : "Publish"}
          </Button>
          <CardMenu name={name || "this workflow"} items={[
            ...(phone && busy === null && !running ? [{
              label: "Safe test: sends nothing", icon: "FlaskConical",
              onSelect: () => { setPhoneTab(phoneTabAfter("test")); void onTest("safe"); },
            }] : []),
            { label: "Delete workflow", icon: "Trash2", onSelect: remove.ask, danger: true },
          ]} />
        </div>
      </div>
      {remove.dialog}

      {/* A phone has no room for the notice in the toolbar, so it shows on its own line (E7a).
          A refused rollback or enable (WS-STU I1b) uses the same line at each width, in full. */}
      {(refusal || (phone && notice)) && (
        <p
          role="status"
          className={`px-3 py-1.5 border-b border-border text-xs break-words shrink-0 ${refusal ? "text-destructive" : "text-muted-foreground"}`}
        >
          {refusal ?? notice}
        </p>
      )}

      {detail.status === "disabled" && (
        <div className="flex items-center gap-2 px-3 sm:px-4 py-2 border-b border-warning/20 bg-warning/10 shrink-0">
          <Icon name="AlertTriangle" className="w-4 h-4 text-warning shrink-0" />
          <p className="text-xs text-warning min-w-0">
            <span className="font-medium">Not live — no trigger fires. </span>
            {detail.disabled_reason ??
              "This workflow is disabled. Re-enable it to put its published version back on its triggers."}
          </p>
          <button
            onClick={onEnable}
            disabled={busy !== null || !canPublish || !detail.latest_version}
            title={
              !detail.latest_version
                ? "Never published — use Publish instead."
                : canPublish
                  ? "Put the published version back on its triggers"
                  : "Re-enabling needs the workflows:publish permission — ask an admin."
            }
            className="ml-auto shrink-0 rounded-lg border border-warning/30 px-2.5 py-1.5 text-xs font-medium text-warning hover:bg-warning/15 tech-transition flex items-center gap-1 disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {busy === "enable" ? (
              <Icon name="Loader2" className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <Icon name="Power" className="w-3.5 h-3.5" />
            )}
            Re-enable
          </button>
        </div>
      )}

      {showTriggers && (
        <TriggerPanel
          triggers={triggers}
          hookUrl={detail.hook_url}
          hookPath={detail.hook_path}
          published={published}
          error={saveError}
          onChange={(next) => {
            setSaveError(null);
            setTriggers(next);
            triggersNow.current = next;
            setTriggersDirty(true);
          }}
          onClose={() => setShowTriggers(false)}
          phone={phone}
          whatsappEvents={catalogOffersWhatsapp(catalog?.event_topics)}
          crmEvents={catalogOffersCrmEvents(catalog?.event_topics)}
          studioPicker={offersStudioPicker(studioRole, catalog?.record_write)}
          recordWrite={catalog?.record_write}
        />
      )}

      {showTestPayload && (
        <div className={`absolute right-3 ${phone ? "top-28" : "top-12"} z-20 w-80 rounded-xl border border-border bg-popover shadow-lg p-3`}>
          <div className="text-[10px] font-medium text-muted-foreground uppercase tracking-wide mb-1">
            Sample trigger payload (JSON) — {"{{trigger.*}}"}
          </div>
          <textarea
            value={testPayload}
            onChange={(e) => setTestPayload(e.target.value)}
            rows={6}
            spellCheck={false}
            className="w-full rounded-lg border border-input bg-background px-2.5 py-1.5 text-[11px] font-mono text-foreground focus:outline-none focus:ring-1 focus:ring-ring"
          />
        </div>
      )}

      {/* Panes. A phone picks one with the tab bar of the Studio IDE on a phone (E7a). */}
      {phone && (
        <Tabs tabs={PHONE_TABS} activeTab={phoneTab} onTabChange={openPhoneTab} variant="segmented" chrome="inline" className="p-2" />
      )}
      <div className="flex-1 min-h-0 flex">
        {/* A phone keeps the left column mounted on the other tabs, so a Copilot
            conversation and its Undo stay while the member looks at the canvas. */}
        <div
          className={
            !phone
              ? "flex flex-col shrink-0 border-r border-border"
              : leftShown
                ? "flex flex-col flex-1 min-w-0"
                : "hidden"
          }
        >
          {!phone && (
            <div className="flex border-b border-border">
              <button
                onClick={() => setLeftTab("palette")}
                className={`flex-1 text-[11px] px-3 py-2 tech-transition ${
                  leftTab === "palette"
                    ? "text-primary font-semibold border-b-2 border-primary -mb-px"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                Palette
              </button>
              <button
                onClick={() => setLeftTab("copilot")}
                className={`flex-1 text-[11px] px-3 py-2 tech-transition inline-flex items-center justify-center gap-1 ${
                  leftTab === "copilot"
                    ? "text-primary font-semibold border-b-2 border-primary -mb-px"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                <Icon name="Sparkles" className="w-3 h-3" /> Copilot
              </button>
            </div>
          )}
          {insertEdgeId && leftTab === "palette" && (
            <div className="flex items-center gap-1.5 px-2 py-1.5 border-b border-primary/30 bg-primary/10 text-[10px] text-primary">
              <span className="min-w-0 truncate">
                Inserting into a connection — pick a block
              </span>
              <button
                onClick={() => setInsertEdgeId(null)}
                className="ml-auto shrink-0 underline hover:no-underline"
              >
                cancel
              </button>
            </div>
          )}
          <div className="flex-1 min-h-0 flex">
            {leftTab === "palette" ? (
              <NodePalette
                catalog={catalog}
                onAdd={(drop) => {
                  addNode(drop);
                  if (phone) setPhoneTab(phoneTabAfter("add"));
                }}
                studioWriteOffered={studioRole === "owner"}
                fill={phone}
              />
            ) : (
              <CopilotPanel
                workflowId={id}
                seed={copilotSeed}
                onApplyGraph={applyCopilotGraph}
                onUndo={undoCopilot}
                canUndo={undoState !== null}
                onModulesCreated={refreshCatalog}
                fill={phone}
              />
            )}
          </div>
        </div>
        {/* A phone mounts the canvas on its own tab only. React Flow then fits the
            graph again on the way back, and a hidden canvas cannot clear the
            selection of the step that a tap on the palette added. */}
        {canvasShown && <div
          className="flex-1 min-w-0 relative"
          onDragOver={(e) => {
            e.preventDefault();
            e.dataTransfer.dropEffect = "move";
          }}
          onDrop={onDrop}
        >
          <ReactFlow
            nodes={displayNodes}
            edges={displayEdges}
            nodeTypes={nodeTypes}
            edgeTypes={edgeTypes}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            onConnect={onConnect}
            onSelectionChange={onSelectionChange}
            colorMode={resolvedTheme === "light" ? "light" : "dark"}
            style={CANVAS_STYLE}
            fitView
            proOptions={{ hideAttribution: true }}
            defaultEdgeOptions={{ type: "ccEdge" }}
          >
            <Background variant={BackgroundVariant.Dots} gap={22} size={1.2} />
            <Controls showInteractive={false} position={phone ? "top-left" : undefined} />
          </ReactFlow>

          <div className="absolute right-3 top-3 z-10 pointer-events-none rounded-lg border border-border bg-background/80 backdrop-blur-sm px-2 py-1 text-[10px] text-muted-foreground">
            {phone ? (
              "Pinch to zoom · tap a step"
            ) : (
              <>
                Drag to move · scroll to zoom · <span className="text-foreground">+</span> on a
                wire inserts a block
              </>
            )}
          </div>

          {/* Describe → generate → refine (RFC §5.4), on the canvas where the
              blank-canvas problem actually is. Hands off to the Copilot pane so
              there is one place graphs get applied, undone and explained. */}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              const text = describe.trim();
              if (!text) return;
              setLeftTab("copilot");
              setPhoneTab(phoneTabAfter("generate"));
              setCopilotSeed((s) => ({ text, n: (s?.n ?? 0) + 1 }));
              setDescribe("");
            }}
            className="absolute left-1/2 -translate-x-1/2 bottom-4 z-10 w-[min(560px,84%)] flex items-center gap-2 rounded-xl border border-border bg-card/95 backdrop-blur-sm shadow-lg pl-3 pr-2 py-2"
          >
            <Icon name="Sparkles" className="w-4 h-4 text-primary shrink-0" />
            <input
              value={describe}
              onChange={(e) => setDescribe(e.target.value)}
              placeholder="Describe an automation to generate… e.g. “When a lead emails, log it to Zoho and draft a reply”"
              className="flex-1 min-w-0 bg-transparent text-xs text-foreground placeholder:text-muted-foreground focus:outline-none"
            />
            <Button size="none" layout="" type="submit" disabled={!describe.trim()} className="shrink-0 px-2.5 py-1.5 text-xs">
              Generate
            </Button>
          </form>
        </div>}
        {inspectorShown && (
          <NodeInspector
            node={selected}
            catalog={catalog}
            upstreamIds={upstreamIds}
            issues={issues}
            triggerKinds={TRIGGER_KIND_HINTS}
            onConfig={patchSelected}
            onLabel={relabelSelected}
            onDelete={deleteSelected}
            studioWrite={studioWrite}
            sampleText={(nodes.find((n) => n.id === selectedId)?.data as CCNodeData | undefined)?.sampleText}
            onSampleText={setSelectedSample}
            fill={phone}
          />
        )}
      </div>

      <RunConsole
        workflowId={id}
        events={runEvents}
        running={running}
        collapsed={runConsoleCollapsed(consoleCollapsed, phone)}
        onToggle={() => setConsoleCollapsed((c) => !runConsoleCollapsed(c, phone))}
        onPaintRun={paintRunResults}
        safe={safeRun}
        note={runNote}
        starting={busy === "test" || busy === "safe"}
        stepNames={stepNames}
        canRunAgain={busy === null && !running}
        onRunAgain={(runId) => void onTest({ again: runId })}
      />
    </div>
  );
}

export default function WorkflowEditorPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = use(params);
  return (
    <Suspense
      fallback={
        <div className="flex items-center justify-center h-full">
          <Icon name="Loader2" className="w-5 h-5 animate-spin text-muted-foreground" />
        </div>
      }
    >
      <ReactFlowProvider>
        {/* WS-STU I1b: a new id mounts a new editor, so no state (a refusal too) carries over. */}
        <EditorInner key={id} id={id} />
      </ReactFlowProvider>
    </Suspense>
  );
}
