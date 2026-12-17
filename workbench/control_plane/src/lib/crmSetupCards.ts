/**
 * crmSetupCards — the pure side of the two setup cards (CRM-SET SET-1b,
 * task 6264). `crmSetupUnderstood` ("What I understood") and `crmSetupPath`
 * ("Your sales path") draw through `components/genui/CrmSetupCards.tsx`.
 *
 * The member edits a card in place and presses one button. The button sends
 * the edited values back as "<label> — <json>", the same answer shape as the
 * form card, so `sentFormValues` reads it after a reload. Mira then goes on.
 * Neither card writes anything. Only `crm_apply_setup` writes, after its own
 * confirmation card.
 *
 * Pure, so the node-env vitest holds it. Fence: `crmSetupCards.test.ts`.
 */

import { ANSWERED_IN_CHAT } from "@/lib/typedAnswer";

export const UNDERSTOOD_LABEL = "That's right";
export const PATH_LABEL = "Apply";

/** One fact of "What I understood", with where it came from. */
export interface SetupFact {
  text: string;
  source: string;
}

export type StageType = "open" | "ongoing" | "on_hold" | "won" | "lost";

/** One stage chip of a pipeline. `win` is 0 to 100, or null when not set.
 *  `type` is null when Mira gave none. The answer then leaves it out, so the
 *  CRM reuses a stage that it has, and reads "Won" as a won stage. */
export interface SetupStage {
  name: string;
  type: StageType | null;
  win: number | null;
}

export interface SetupPipeline {
  name: string;
  kind: "deal" | "lead";
  stages: SetupStage[];
}

const TYPES: readonly StageType[] = ["open", "ongoing", "on_hold", "won", "lost"];
const FACT_MAX = 400;
const NAME_MAX = 80;

const text = (v: unknown): string => (typeof v === "string" ? v : v == null ? "" : String(v)).trim();
const list = (v: unknown): unknown[] => (Array.isArray(v) ? v : []);
const rec = (v: unknown): Record<string, unknown> =>
  v && typeof v === "object" && !Array.isArray(v) ? (v as Record<string, unknown>) : {};

/** The facts of a card. A line may be a string, or `{ text, source }`. */
export function factsFrom(raw: unknown): SetupFact[] {
  const out: SetupFact[] = [];
  for (const f of list(raw)) {
    const o = rec(f);
    const line = typeof f === "string" ? text(f) : text(o.text);
    if (!line) continue;
    out.push({ text: line.slice(0, FACT_MAX), source: typeof f === "string" ? "" : text(o.source) });
  }
  return out;
}

/** A win chance clamped to 0..100, or null when it is no number. */
export function winOf(v: unknown): number | null {
  if (v == null || v === "") return null;
  const n = typeof v === "number" ? v : parseFloat(String(v));
  return Number.isFinite(n) ? Math.min(100, Math.max(0, Math.round(n))) : null;
}

/** The type of a stage: its own, else won/lost read from its suffix, else null. */
export function typeOf(name: string, given: unknown): StageType | null {
  const g = text(given).toLowerCase() as StageType;
  if (TYPES.includes(g)) return g;
  return /\(won\)$/i.test(name) ? "won" : /\(lost\)$/i.test(name) ? "lost" : null;
}

const WON_WORDS = new Set(["won", "closed won", "converted"]);
const LOST_WORDS = new Set(["lost", "closed lost", "junk"]);

/**
 * The type the card treats a stage as, for its place and its % field only.
 * A stage with no type and a closing name closes, as the CRM reads it
 * (`closing_words` in the gateway). The answer still sends no type.
 */
export function closingOf(s: { name: string; type: StageType | null }): "won" | "lost" | null {
  if (s.type === "won" || s.type === "lost") return s.type;
  if (s.type) return null;
  const key = s.name.trim().toLowerCase().replace(/\s+/g, " ");
  return WON_WORDS.has(key) ? "won" : LOST_WORDS.has(key) ? "lost" : null;
}

/** A won stage is 100 and a lost stage is 0, whatever the card says. */
export function stageWin(s: { name: string; type: StageType | null; win: number | null }): number | null {
  const c = closingOf(s);
  return c === "won" ? 100 : c === "lost" ? 0 : s.win;
}

export function pipelinesFrom(raw: unknown): SetupPipeline[] {
  const out: SetupPipeline[] = [];
  for (const p of list(raw)) {
    const o = rec(p);
    const name = text(o.name);
    if (!name) continue;
    const stages: SetupStage[] = [];
    for (const s of list(o.stages)) {
      const so = rec(s);
      const full = (typeof s === "string" ? text(s) : text(so.name)).slice(0, NAME_MAX);
      // "Contract signed (won)" is the stage "Contract signed", of type won. The
      // CRM takes the name plain: it strips the suffix only from a string.
      const suffix = /\s*\((won|lost)\)\s*$/i.exec(full);
      const sn = suffix ? full.slice(0, suffix.index).trim() : full;
      if (!sn) continue;
      const type = typeOf(full, so.type);
      stages.push({ name: sn, type, win: stageWin({ name: sn, type, win: winOf(so.win_chance ?? so.win) }) });
    }
    out.push({ name: name.slice(0, NAME_MAX), kind: text(o.kind) === "lead" ? "lead" : "deal", stages });
  }
  return out;
}

/** "What I understood" answer: the lines as the member left them. */
export function understoodAnswer(facts: SetupFact[]): string {
  return `${UNDERSTOOD_LABEL} — ${JSON.stringify({ facts: facts.map((f) => f.text).filter(Boolean) })}`;
}

/**
 * "Your sales path" answer: the plan as `crm_apply_setup` takes it, so Mira
 * passes `pipelines` on unchanged. A pipeline with no stage is left out.
 */
export function pathAnswer(pipelines: SetupPipeline[]): string {
  const plan = pipelines
    .map((p) => ({
      name: p.name.trim(),
      kind: p.kind,
      stages: p.stages
        .filter((s) => s.name.trim())
        .map((s) => {
          const win = stageWin(s);
          const out: Record<string, unknown> = { name: s.name.trim() };
          if (s.type) out.type = s.type;
          if (win != null && p.kind !== "lead") out.win_chance = win;
          return out;
        }),
    }))
    .filter((p) => p.name && p.stages.length);
  return `${PATH_LABEL} — ${JSON.stringify({ pipelines: plan })}`;
}

/** The count line of a path: "2 pipelines · 11 stages". */
export function pathCount(pipelines: SetupPipeline[]): string {
  const stages = pipelines.reduce((n, p) => n + p.stages.length, 0);
  return `${pipelines.length} ${pipelines.length === 1 ? "pipeline" : "pipelines"} · ${stages} ${stages === 1 ? "stage" : "stages"}`;
}

/** The folded line of an answered card (`askOutcome`). */
export function setupOutcome(name: string, answered: string): string {
  if (answered === ANSWERED_IN_CHAT) return ANSWERED_IN_CHAT;
  const at = answered.indexOf(" — ");
  let body: Record<string, unknown> = {};
  try {
    body = rec(JSON.parse(answered.slice(at + 3)));
  } catch {
    return name === "crmSetupPath" ? "Plan sent" : "Confirmed";
  }
  if (name === "crmSetupPath") {
    const n = pathCount(pipelinesFrom(body.pipelines));
    return `Plan sent · ${n}`;
  }
  const n = list(body.facts).length;
  return `Confirmed · ${n} ${n === 1 ? "line" : "lines"}`;
}
