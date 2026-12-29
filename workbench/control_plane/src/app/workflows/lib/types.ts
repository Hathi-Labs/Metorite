// Workflows app — shared types (spec: project-docs/specs/workflows_app.md).
// The graph shapes mirror the gateway's edit-model (React-Flow-native JSON
// persisted verbatim — docs/workflow-editor/README.md §4).

export type WorkflowStatus = "draft" | "published" | "disabled";
export type RunStatus =
  | "queued" | "running" | "paused" | "succeeded" | "failed" | "cancelled";
export type TriggerKind = "manual" | "api" | "schedule" | "webhook" | "event";
export type NodeType =
  | "trigger" | "agent" | "tool" | "module" | "condition" | "set"
  | "approval" | "wait" | "output"
  // WFC-4a-1: each node type of the engine (`graph.NODE_TYPES`), so a graph
  // from the API or the Copilot draws. Only `human_step` has a palette item.
  // `channel_post` (CH-TEAM-2b) draws only. The palette does not drop it.
  | "human_step" | "studio_write" | "pm_task" | "pm_lifecycle" | "channel_post"
  // WB-46b-1: a pause until the next WhatsApp message of the same person.
  | "wait_for_message";

export type WorkflowNodeData = {
  label: string;
  config: Record<string, unknown>;
  /** Declared outputs → {{…}} autocomplete (typed, optional). */
  outputs?: Record<string, string>;
  /** Sample data for a safe test (FO-61b): any JSON value, also null. Absent is none. */
  pin?: unknown;
};

export type WorkflowGraphNode = {
  id: string;
  type: NodeType;
  position: { x: number; y: number };
  data: WorkflowNodeData;
};

export type WorkflowGraphEdge = {
  id: string;
  source: string;
  target: string;
  sourceHandle?: string | null;
  label?: string;
};

export type WorkflowGraph = {
  nodes: WorkflowGraphNode[];
  edges: WorkflowGraphEdge[];
};

/** The key of a new event row on the screen. A symbol survives a spread, and JSON leaves it out, so no save sends it. */
export const ROW_KEY = Symbol("workflow trigger row");

export type TriggerSpec = {
  id?: string;
  [ROW_KEY]?: string;
  kind: TriggerKind;
  config: Record<string, unknown>;
  enabled: boolean;
  last_fired_at?: string | null;
};

export type WorkflowSummary = {
  id: string;
  name: string;
  description: string;
  owner_email: string;
  status: WorkflowStatus;
  latest_version: number | null;
  created_at: string | null;
  updated_at: string | null;
  last_run_status?: RunStatus | null;
  last_run_at?: string | null;
  trigger_count?: number;
  /**
   * Why the workflow is off — set by whoever hit Disable, or by the
   * auto-disable policy after repeated unattended failures (spec R2).
   * Only meaningful when `status === "disabled"`.
   */
  disabled_reason?: string | null;
  disabled_at?: string | null;
};

export type WorkflowDetail = WorkflowSummary & {
  graph: WorkflowGraph;
  variables: Record<string, unknown>;
  hook_token?: string;
  /**
   * Absolute URL an external system posts to, as named by the GATEWAY
   * (`public_api_base_url`) — never assembled from the browser's origin, which
   * is the control plane and proxies JSON in a way that breaks HMAC.
   * Empty when the gateway's public origin is unconfigured.
   */
  hook_url?: string;
  /** The path alone, always present — shown when `hook_url` is empty. */
  hook_path?: string;
  triggers: TriggerSpec[];
  versions: { version: number; published_by: string; published_at: string | null }[];
};

export type GraphIssue = {
  code: string;
  message: string;
  node_id?: string;
  edge_id?: string;
};

export type RunSummary = {
  id: string;
  version: number;
  trigger_kind: string;
  /** "safe" for a safe test, which sent nothing (FO-61a). */
  run_mode?: "safe" | null;
  status: RunStatus;
  error: string | null;
  started_by: string;
  started_at: string | null;
  finished_at: string | null;
};

export type NodeResult = {
  status: "ok" | "error" | "skipped" | "waiting" | "pending";
  output?: unknown;
  error?: string;
  duration_ms?: number;
  /** In a safe test: the steps that gave this step no data to read. */
  no_data_from?: string[];
  /** In a safe test: the step did not run, and `output` is its sample data (FO-61b). */
  sample_data?: boolean;
};

export type RunDetail = RunSummary & {
  workflow_id: string;
  workflow_name: string;
  trigger_payload: Record<string, unknown>;
  node_results: Record<string, NodeResult>;
  output: unknown;
};

export type RunEvent = {
  event: "run" | "node" | "error";
  node_id?: string;
  status?: string;
  output?: unknown;
  error?: string;
  duration_ms?: number;
  no_data_from?: string[];
  sample_data?: boolean;
  ts?: number;
};

/**
 * An agent that the catalog OFFERS. Since WFC-2 (D223) the gateway
 * offers one: Ask Mira. A graph from before may still name another agent, and
 * the gateway still runs it, but the palette never offers it again.
 */
export type CatalogAgent = {
  /** The runtime name that a node stores in `config.agent` ("orchestrator"). */
  name: string;
  /** The member's name of the step ("Ask Mira"). Show this, never `name`. */
  label?: string;
  description: string;
  tags: string[];
  integrations: string[];
};

/**
 * The names of the old agent registry that a workflow no longer offers
 * (WFC-2c, D223). The inspector says "retired" only for one of these names.
 * An agent of the org, a typo, or an Ask Mira node when the catalog does not
 * load is not retired. Fence: `tests/unit/test_workflows_catalog_offer.py`
 * holds this list equal to `_AGENT_REGISTRY` less `catalog.OFFERED_AGENTS`.
 */
export const RETIRED_AGENT_NAMES: readonly string[] = [
  "apis-config",
  "app-builder",
  "crm-assistant",
  "email-assistant",
  "projects-assistant",
  "task-manager",
  "whatsapp-assistant",
];

/** The member's name of an offered agent. */
export function agentLabel(agent: CatalogAgent): string {
  return agent.label || agent.name;
}

/** One declared argument of a tool action, parsed server-side. */
export type ToolArg = {
  name: string;
  type: "string" | "number" | "boolean" | "object" | "array";
  required: boolean;
  description: string;
};

export type CatalogTool = {
  action: string;
  label: string;
  description: string;
  integration: string | null;
  /** Raw declaration, e.g. `{ "headers": "object?|Extra headers" }`. */
  args_schema: Record<string, string>;
  /**
   * The same contract parsed by the gateway. Render fields from THIS — the
   * browser must never re-implement the `type?|description` mini-language, or
   * the editor and the publish gate will disagree about what is required.
   */
  args?: ToolArg[];
  read_only: boolean;
  destructive: boolean;
  open_world: boolean;
};

export type CatalogIntegration = {
  service: string;
  available: boolean;
  unavailable_reason?: string | null;
  actions: CatalogTool[];
};

export type ModuleSummary = {
  id: string;
  name: string;
  description: string;
  input_schema: Record<string, unknown>;
  output_schema: Record<string, unknown>;
  status: "draft" | "ready" | "disabled";
  updated_at: string | null;
};

export type ModuleDetail = ModuleSummary & {
  language: string;
  code: string;
  provenance: Record<string, unknown>;
  created_by: string;
  created_at: string | null;
};

export type Catalog = {
  node_types: { type: NodeType; category: string; label: string; description: string }[];
  condition_ops: string[];
  /** The longest time of a step, in seconds, for each type that offers a limit (FO-W3). */
  step_timeouts?: Partial<Record<NodeType, number>>;
  /** The step types that take sample data, because a safe test does not run them (FO-61b). */
  sample_data_types?: NodeType[];
  /** The event topics of the org. WhatsApp `channel.message` shows only on the flag. */
  event_topics?: { source: string; event_type: string; label: string }[];
  agents: CatalogAgent[];
  integrations: CatalogIntegration[];
  tools: CatalogTool[];
  modules: ModuleSummary[];
  /**
   * BRAIN-5c. Absent: only a schedule starts a Studio write in this org.
   * Present: a record change can start it too. `blocked` is the plain sentence
   * of the gateway when the step cannot run yet, and `null` when it can.
   */
  record_write?: RecordWrite | null;
};

/** What the gateway says about a Studio write that a record change starts. */
export type RecordWrite = {
  open_cards_max: number;
  blocked: string | null;
  /** The words that make a field key a secret: a whole part, or a pair anywhere. The gateway owns them. */
  secret_names?: { parts: string[]; pairs: string[] };
  /** BRAIN-5d-2. Which fields of the record a step can take. Absent: the form takes fixed values only. */
  values?: RecordValueRules;
  /** BRAIN-5f-2. Which field a record trigger can test. Absent: the trigger form offers no condition. */
  condition?: RecordConditionRules;
};

/** The rules of `record_values.py`: the types that copy, the events with values, the rule kinds that compute a field. */
export type RecordValueRules = {
  types: string[]; events: string[]; computing: string[];
  /** BRAIN-5g-2. The types whose value is a link that copies, and the kind of each target name, an old one too. Absent: no link copies. */
  links?: { types: string[]; kinds: Record<string, string> };
};

/** The rules of `record_condition.py`: the types that a condition can test, and the events that can meet one. */
export type RecordConditionRules = { types: string[]; events: string[] };

export type GeneratedModule = {
  name: string;
  description: string;
  code: string;
  input_schema: Record<string, unknown>;
  output_schema: Record<string, unknown>;
  provenance: Record<string, unknown>;
};

/**
 * Palette/canvas category colour encoding (RFC §5.2 — functional, fixed).
 *
 * `tile` is the icon plate carried by every surface that renders a block
 * (palette row, canvas card, inspector header); `bar` is the card's top accent
 * strip, which is what makes a category readable across a zoomed-out graph.
 * Written out in full because Tailwind only keeps classes it can see.
 */
export const NODE_CATEGORY_STYLE: Record<
  string,
  {
    chip: string;
    border: string;
    dot: string;
    tile: string;
    text: string;
    bar: string;
  }
> = {
  trigger: {
    chip: "bg-cat-12/10 text-cat-12 border-cat-12/20",
    border: "border-cat-12/40",
    dot: "bg-cat-12",
    tile: "bg-cat-12/12 text-cat-12 border-cat-12/30",
    text: "text-cat-12",
    bar: "bg-cat-12",
  },
  agent: {
    chip: "bg-violet-500/10 text-violet-500 border-violet-500/20",
    border: "border-violet-500/40",
    dot: "bg-violet-500",
    tile: "bg-violet-500/12 text-violet-500 border-violet-500/30",
    text: "text-violet-500",
    bar: "bg-violet-500",
  },
  tool: {
    chip: "bg-teal-500/10 text-teal-500 border-teal-500/20",
    border: "border-teal-500/40",
    dot: "bg-teal-500",
    tile: "bg-teal-500/12 text-teal-500 border-teal-500/30",
    text: "text-teal-500",
    bar: "bg-teal-500",
  },
  module: {
    chip: "bg-sky-500/10 text-sky-500 border-sky-500/20",
    border: "border-sky-500/40",
    dot: "bg-sky-500",
    tile: "bg-sky-500/12 text-sky-500 border-sky-500/30",
    text: "text-sky-500",
    bar: "bg-sky-500",
  },
  logic: {
    chip: "bg-slate-500/10 text-slate-400 border-slate-500/20",
    border: "border-slate-500/40",
    dot: "bg-slate-400",
    tile: "bg-slate-500/12 text-slate-400 border-slate-500/30",
    text: "text-slate-400",
    bar: "bg-slate-400",
  },
  output: {
    chip: "bg-emerald-500/10 text-emerald-500 border-emerald-500/20",
    border: "border-emerald-500/40",
    dot: "bg-emerald-500",
    tile: "bg-emerald-500/12 text-emerald-500 border-emerald-500/30",
    text: "text-emerald-500",
    bar: "bg-emerald-500",
  },
};

export function categoryForType(type: NodeType): string {
  if (
    type === "condition" ||
    type === "set" ||
    type === "approval" ||
    type === "wait" ||
    type === "human_step" ||
    type === "wait_for_message"
  )
    return "logic";
  // A write to an app of Metorite, or a post to a team channel, draws as an
  // action, beside the tools.
  if (
    type === "studio_write" ||
    type === "pm_task" ||
    type === "pm_lifecycle" ||
    type === "channel_post"
  )
    return "tool";
  return type;
}

// ── Catalog search + Workflow Copilot ───────────────────────────────────────
// Search is keyword-ranked for now; platform-wide semantic search is BO‑22
// (FOUNDATION_BUILDOUT_CHECKLIST.md) and will swap in behind this same shape.

export type SearchResult = {
  kind: "agent" | "tool" | "integration" | "module" | "node";
  key: string;
  label: string;
  description: string;
  category: string;
  score: number;
};

export type SearchResponse = {
  query: string;
  results: SearchResult[];
};

export type CopilotResponse = {
  reply: string;
  graph: WorkflowGraph | null;
  created_modules: { id: string; name: string }[];
  issues: GraphIssue[];
  problems: string[];
  shortlist: SearchResult[];
};
