/**
 * Who gets a new lead (CRX 10b, task 6195, crm_complete.md §16): the calls, the
 * draft of the rules and the words. The server owns the checks and the pick
 * (`routes/crm/assign.py`). A rule fits a lead by its source, by the way it came
 * in, or it fits each other lead. It gives the lead to one member, or to members
 * in turn.
 */

import { call } from "./api";

export type RuleField = "lead_source" | "source" | null;
export type RuleKind = "member" | "turn";

export type AssignRule = {
  id: string;
  field: RuleField;
  value: string | null;
  kind: RuleKind;
  emails: string[];
  /** The member that the next lead of a turn goes to, when they are active. */
  next: string | null;
  /** The words that a lead shows, such as "Rule 1: source Expo". */
  reason: string;
};

export type AssignRules = { pipeline_id: string | null; rules: AssignRule[] };

/** One rule as the admin edits it. `id` is null for a new rule. */
export type DraftRule = {
  key: string;
  id: string | null;
  field: RuleField;
  value: string;
  kind: RuleKind;
  emails: string[];
};

/** The limits of the server, for the words and the boxes. */
export const RULES_MAX = 20;
/** The cache key of the read of one lead list. */
export const LEAD_ASSIGN_KEY = "crm:lead-assign";
export const VALUE_MAX = 200;

/** How a lead comes in (`core.SOURCES`), in the words of `assign.SOURCE_WORDS`. */
export const SOURCE_OPTIONS: { value: string; label: string }[] = [
  { value: "manual", label: "Typed in" },
  { value: "import", label: "An import" },
  { value: "email", label: "Mail" },
  { value: "agent", label: "The chat" },
  { value: "form", label: "A web form" },
];

export const MATCH_OPTIONS: { value: string; label: string }[] = [
  { value: "rest", label: "All other leads" },
  { value: "lead_source", label: "Lead source is" },
  { value: "source", label: "The lead came from" },
];

// ── The calls ──────────────────────────────────────────────────────────────

function listQuery(pipelineId: string | null): string {
  return pipelineId ? `?pipeline_id=${encodeURIComponent(pipelineId)}` : "";
}

export function readRules(pipelineId: string | null): Promise<AssignRules> {
  return call<AssignRules>(`/lead-assign${listQuery(pipelineId)}`);
}

export function saveRules(pipelineId: string | null, rules: DraftRule[]): Promise<AssignRules> {
  return call<AssignRules>("/lead-assign", {
    method: "PUT",
    body: JSON.stringify({ pipeline_id: pipelineId, rules: rules.map(ruleBody) }),
  });
}

// ── The draft ──────────────────────────────────────────────────────────────

let made = 0;

function newKey(): string {
  made += 1;
  return `new-${made}`;
}

export function draftOf(rules: AssignRule[]): DraftRule[] {
  return rules.map((r) => ({ key: r.id, id: r.id, field: r.field, value: r.value ?? "", kind: r.kind, emails: [...r.emails] }));
}

/** A new rule: all other leads, in turn, to the first two members. */
export function newRule(members: string[]): DraftRule {
  return { key: newKey(), id: null, field: null, value: "", kind: "turn", emails: members.slice(0, 2) };
}

export function ruleBody(rule: DraftRule): Record<string, unknown> {
  const value = rule.value.trim();
  return {
    id: rule.id,
    field: rule.field,
    value: rule.field ? value : null,
    kind: rule.kind,
    emails: rule.kind === "member" ? rule.emails.slice(0, 1) : rule.emails,
  };
}

/** True when the draft differs from what the server holds. */
export function draftChanged(saved: AssignRule[], draft: DraftRule[]): boolean {
  return JSON.stringify(draftOf(saved).map(ruleBody)) !== JSON.stringify(draft.map(ruleBody));
}

/** Move the rule at `index` up (-1) or down (+1). */
export function moveRule(rules: DraftRule[], index: number, step: -1 | 1): DraftRule[] {
  const to = index + step;
  if (to < 0 || to >= rules.length) return rules;
  const next = [...rules];
  [next[index], next[to]] = [next[to], next[index]];
  return next;
}

/** What is wrong with the draft before a save, or null. The server checks again. */
export function draftProblem(rules: DraftRule[]): string | null {
  for (let i = 0; i < rules.length; i += 1) {
    const rule = rules[i];
    const n = i + 1;
    if (rule.field === "lead_source" && !rule.value.trim()) return `Rule ${n}: type the lead source.`;
    if (rule.kind === "member" && rule.emails.length !== 1) return `Rule ${n}: pick the member.`;
    if (rule.kind === "turn" && rule.emails.length === 0) return `Rule ${n}: pick one member or more.`;
    if (rule.field === null && i < rules.length - 1) {
      return `Rule ${n} is for all other leads, so the rules under it never run. Move it to the end.`;
    }
  }
  return null;
}

/** The words of the leads that one rule fits. */
export function matchWords(rule: Pick<DraftRule, "field" | "value">): string {
  if (rule.field === "lead_source") return `Leads with the source ${rule.value.trim() || "…"}`;
  if (rule.field === "source") {
    const label = SOURCE_OPTIONS.find((o) => o.value === rule.value)?.label ?? rule.value;
    return `Leads that came from ${label.toLowerCase()}`;
  }
  return "All other leads";
}
