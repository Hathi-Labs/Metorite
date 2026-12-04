"use client";

/**
 * genUITemplates — Tier 2 of generative UI: a registry of pre-DESIGNED, polished,
 * animated React components an agent renders by NAME while supplying only data.
 *
 * Why templates: Tier 1 (GenerativeUINode primitives) is safe but generic; Tier 3
 * (SandboxedHtml) is unlimited but inconsistent run-to-run. Templates are the
 * sweet spot — the agent picks `weatherCard` / `statDashboard` / … and passes
 * typed data; the DESIGN (layout, motion, theming) is ours and identical every
 * time, so on-the-fly UI still looks like one coherent product.
 *
 * An agent triggers a template with a generative_ui node:
 *   { "type": "template", "props": { "name": "weatherCard", "data": { ... } } }
 * Unknown names fall back to the neutral card of `GenUIFallback` (same safety
 * posture as Tier 1). The tool refuses an unknown name (`genui_refusal`).
 *
 * SOURCE OF TRUTH: TEMPLATE_CATALOG below lists every template + its data shape.
 * The backend MUST mirror this list, or agents will emit names the renderer
 * drops: the emit_generative_ui docstring names each template, and
 * write_artifact.GENUI_TEMPLATE_SHAPES holds each `data` string, which the
 * tool returns on demand. test_genui_catalog_lockstep.py keeps them in lockstep.
 *
 * All animation is CSS/SVG only (no new bundle deps). Every template is
 * theme-agnostic: it styles via the app's CSS custom-property tokens (full
 * colors — see theme-css-vars memory) so it reads correctly in light and dark.
 */

import { createContext, createElement, useContext, useEffect, useLayoutEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";

import GenUIFallback from "@/components/GenUIFallback";
import LiveChart from "@/components/LiveChart";
import { MarkdownBody } from "@/components/MarkdownMessage";
import { saveBlob } from "@/lib/export";
import { ArtifactOpenContext, type ArtifactOpeners, openFileLink } from "@/components/ArtifactLink";
import { useViewMode } from "@/components/ViewModeProvider";
import { workspaceFileUrl } from "@/lib/artifactKind";
import {
  type Report,
  type ReportVisual,
  REPORT_LIMITS,
  baseName,
  bareChartSpec,
  firstVisualSection,
  kpiGridClass,
  liteMarkdown,
  mapVisual,
  moreNote,
  sectionLabels,
  plainSummary,
  reportFrom,
  reportMeta,
} from "@/lib/report";
import { useFloor } from "@/lib/floorContext";
import { resolveIcon } from "@/lib/icons";
import { groupedNumber } from "@/lib/numberFormat.mjs";
import { useNumberSystem } from "@/lib/numberSystem";
import { hasMoreToTheRight } from "@/lib/scrollCue";
import PlanCardBody from "@/components/PlanCardBody";
import Badge from "@/components/ui/Badge";
import { Input } from "@/components/ui/Input";
import RecommendedBadge, { RECOMMENDED_RING } from "@/components/RecommendedBadge";
import { pickedFromAnswer } from "@/lib/askAnswers";
import { sentFormValues } from "@/lib/askOutcome";
import { cardExit, isDeclinedAnswer } from "@/lib/declineAnswer";
import { DeclinedNote, NotNowButton, NotNowClose } from "@/components/NotNow";
import { Checkbox } from "@/components/ui/Checkbox";
import GenUiText from "@/components/GenUiText";
import SuggestionPills from "@/components/SuggestionPills";
import { runHelloChip } from "@/lib/shell/buddyHello";
import { clipWords, plainTitle } from "@/lib/fencedText";
import { type CardFamily, templateTitle } from "@/lib/chatPlacement";
import { fieldSpec, formatCardDate } from "@/lib/cardFields";
import {
  CollapsibleCardBody,
  CollapsibleCardHeader,
  useCardFold,
} from "@/components/ui/Collapsible";
import Button from "@/components/ui/Button";
import Icon from "@/components/Icon";
import { ReportFileButtons } from "@/app/projects/components/ReportFileButtons";
import { taskCell } from "@/app/projects/lib/matrix";
import { reportLink } from "@/app/projects/lib/reportBuilder";
import { PriorityChip } from "@/components/TaskMeta";
import EntityPill from "@/components/ui/EntityPill";
import { ValueElement } from "@/components/CardFieldValue";
import {
  type CellKind,
  type GridColumn,
  type GridLayout,
  cellText,
  gridColumns,
  gridLabels,
  gridLayout,
  isEmptyCell,
  splitMany,
} from "@/lib/dataGridLayout";
import {
  REMINDER_CHIPS,
  actOfWords,
  actResultWords,
  actTurn,
  chipsLabel,
  closedWords,
  reminderActs,
  runReminderAct,
  useKnownReminder,
} from "@/lib/shell/reminderOpen";
import { laterPresets } from "@/lib/reminderClock";
import { useMemberZone } from "@/lib/shell/memberZone";
import { snoozeZone } from "@/lib/shell/reminderBand";
import { statusAccent } from "@/lib/statusAccent";
import { priorityChip } from "@/lib/taskCard";
import { TYPE } from "@/lib/typeScale";
import { productName } from "@/lib/brand";

type Data = Record<string, unknown>;

/**
 * The glass card language for a template (GL-10a, `glass_look.md` GL-4),
 * copied from ConfirmationCard and ToolCardShell: a 22 px surface with a
 * hairline and no border, and a solid icon tile for the title's icon
 * (the card-tile utility of globals.css). A template draws its frame as an inline style, which
 * beats a class, so each glass utility carries `!`. Under classic the
 * variant matches nothing and the markup is what it was
 * (`glassCards.test.ts`).
 *
 * Never the chrome or menu material here: a card holds non-portalled `fixed` children.
 */
const G_FRAME = "glass:glass-card-tile glass:rounded-[16px]! glass:border-transparent! glass:glass-raised! glass:p-4!";
/** The frame of a card that waits on the member: the raised card with a
 *  hairline in the tint. A wash of the tint read as navy on the dark page. */
const G_FRAME_ASK = "glass:glass-card-tile glass:rounded-[16px]! glass:border-primary/35! glass:glass-raised! glass:p-4!";
/** A frame whose children bring their own padding (a table, a comparison). */
const G_FRAME_FLUSH = "glass:glass-card-tile glass:rounded-[16px]! glass:border-transparent! glass:glass-raised!";
/** A card drawn INSIDE another card (a table in a report). The parent is the
 *  raised surface, so the inner one keeps a visible hairline and no second
 *  raise. A transparent border here drew only the corners (task 1651). */
const G_NESTED = "glass:glass-card-tile glass:rounded-[12px]! glass:border-border! glass:p-3!";
/** An inner group: a rounded block on the card, with no border. */
const G_BLOCK = "glass:rounded-[10px]! glass:border-transparent! glass:bg-secondary!";
/** A field of a form: a rounded fill with no border. */
const G_FIELD = "glass:rounded-[10px]! glass:border-transparent! glass:bg-field!";
/** The solid tile's colour, one per kind of card. */
const T_BLUE = "glass:[--tile:var(--system-blue)]";
const T_TEAL = "glass:[--tile:var(--system-teal)]";
const T_GREEN = "glass:[--tile:var(--system-green)]";
const T_ORANGE = "glass:[--tile:var(--system-orange)]";
const T_INDIGO = "glass:[--tile:var(--system-indigo)]";
const T_PURPLE = "glass:[--tile:var(--system-purple)]";
const T_PINK = "glass:[--tile:var(--system-pink)]";

/** Small inline Lucide icon for templates (optional `icon` fields). */
function TIcon({ name, size = 16, color, className }: { name?: unknown; size?: number; color?: string; className?: string }) {
  if (!name || typeof name !== "string") return null;
  // createElement (not <Icon/>) so the resolved component isn't flagged as
  // declared-during-render (react-hooks/static-components).
  return createElement(resolveIcon(name), {
    size, strokeWidth: 1.75, color: color ?? "currentColor", "aria-hidden": true,
    ...(className ? { className } : {}),
  });
}

const str = (v: unknown, f = ""): string =>
  typeof v === "string" ? v : v == null ? f : String(v);
const num = (v: unknown, f = 0): number => {
  const n = typeof v === "number" ? v : parseFloat(String(v));
  return Number.isFinite(n) ? n : f;
};
const arr = (v: unknown): unknown[] => (Array.isArray(v) ? v : []);

// ── Catalog (source of truth, also consumed for the fallback listing) ────────

export interface TemplateSpec {
  name: string;
  summary: string;
  /** Human-readable data shape, mirrored into GENUI_TEMPLATE_SHAPES (backend). */
  data: string;
  /**
   * The card's family in the chat (spec `projects_ai_chat.md` §29): it says
   * where the card sits, whether it folds, and what happens after it is
   * answered. A template that the member fills in and sends WAITS. Every
   * other template is a RESULT. Fence: `chatCardPolicy.test.ts`.
   */
  family: CardFamily;
}

export const TEMPLATE_CATALOG: TemplateSpec[] = [
  {
    name: "weatherCard",
    summary: "Current conditions + multi-day forecast, animated sky icon.",
    data: "{ location, tempC|tempF, condition('sunny'|'cloudy'|'rain'|'snow'|'storm'), highC?, lowC?, humidity?, wind?, forecast?:[{day,condition,high,low}] }",
    family: "result",
  },
  {
    name: "statDashboard",
    summary: "Row of KPI stat tiles with delta arrows and animated count-up.",
    data: "{ title?, stats:[{ label, value, unit?, delta?:number, icon?(Lucide name e.g. 'trending-up') }] }",
    family: "result",
  },
  {
    name: "barChart",
    summary: "Horizontal bar chart with animated grow-in bars.",
    data: "{ title?, unit?, bars:[{ label, value, tone?('primary'|'success'|'warning'|'danger') }] }",
    family: "result",
  },
  {
    name: "sparkTrend",
    summary: "Single metric with an inline SVG sparkline trend.",
    data: "{ label, value, unit?, delta?:number, series:number[] }",
    family: "result",
  },
  {
    name: "comparison",
    summary: "Side-by-side option comparison with a highlighted winner.",
    data: "{ title?, options:[{ name, recommended?:bool, rows:[{ label, value }] }] }",
    family: "result",
  },
  {
    name: "progressTracker",
    summary: "Ordered steps with done/active/pending states and a progress bar.",
    data: "{ title?, steps:[{ label, state('done'|'active'|'pending') }] }",
    family: "result",
  },
  {
    name: "recipeCard",
    summary: "Recipe with meta chips, ingredient checklist, numbered steps.",
    data: "{ title, description?, servings?, prepMinutes?, cookMinutes?, calories?, ingredients:[{item,amount?}], steps:[string], tags?:[string], tip? }",
    family: "result",
  },
  {
    name: "flightStatus",
    summary: "Flight route card with animated progress, gates and status badge.",
    data: "{ airline?, flightNo, status('scheduled'|'boarding'|'departed'|'in-air'|'landed'|'delayed'|'cancelled'), from:{code,city?,time?,terminal?,gate?}, to:{code,city?,time?,terminal?,gate?}, progressPct?, durationMin?, date?, note? }",
    family: "result",
  },
  {
    name: "trainStatus",
    summary: "Train journey card with stops timeline, platforms and delay badge.",
    data: "{ operator?, trainNo?, line?, status('scheduled'|'boarding'|'departed'|'arrived'|'delayed'|'cancelled'), from:{station,time?,platform?}, to:{station,time?,platform?}, stops?:[{station,time?,state?('done'|'active'|'pending')}], delayMin?, note? }",
    family: "result",
  },
  {
    name: "formCard",
    summary: "Schema-driven form (text/number/select/slider/toggle/checkbox/date/textarea) that submits values back — pair with hitl.",
    data: "{ title?, description?, submitLabel?, fields:[{ name, label, type('text'|'number'|'select'|'slider'|'toggle'|'checkbox'|'date'|'textarea'), placeholder?, value?, required?, options?:[string], min?, max?, step?, unit?, hint? }] }",
    family: "waits",
  },
  {
    name: "optionPicker",
    summary: "Rich choice cards (single or multi select) that submit the pick back — pair with hitl.",
    data: "{ title?, description?, multi?:bool, options:[{ id, label, description?, icon?, badge?, recommended?:bool }] }",
    family: "waits",
  },
  // ── The Projects chat's views (WS-27bm S4) ───────────────────────────────
  {
    name: "timeline",
    summary: "A record's activity feed, newest first: comments, field changes, system notes, who and when.",
    data: "{ title?, taskId?, total?, rows:[{ id?, at, type, actor, body?, field?, before?, after?, via? }] }",
    family: "result",
  },
  {
    name: "taskBoard",
    summary: "A kanban board: one column per lane, task cards with assignees and due dates; a card opens the task.",
    data: "{ title?, total?, columns:[{ id?, name, category?, tasks:[{ id, number?, title, assignees?:[string], due?, due_at?, importance?, leveraged?:bool, done?:bool }] }] }",
    family: "result",
  },
  {
    name: "dataGrid",
    summary: "A sortable table of rows; a row with an id opens `openBase + id`.",
    data: "{ title?, columns:[string], rows:[{ id?, cells:[string|number] }], openBase? }",
    family: "result",
  },
  {
    name: "reportCard",
    summary: "A saved report: headline tiles plus one table per section. `pills` are lines a tap sends as the member's next message (the day's brief, CF-5).",
    data: "{ title, period?, reportId?, stats?:[{label,value,unit?,icon?}], tables?:[{ title, columns:[string], rows:[{cells:[string|number]}] }], pills?:[string], note? }",
    family: "result",
  },
  {
    name: "planCard",
    summary: "An editable project plan (title, owner, effort, start, due, after per task, with a priority score in the open row; the owner's fit, hours and marks read-only) that submits the ticked rows back — pair with hitl. An empty owner is an unassigned task: no fit, no hours. A phase groups rows under a fold, and is never sent back.",
    data: "{ title?, description?, submitLabel?, project:{ name, parent?, description? }, tasks:[{ key, title, owner?, effort_mins, start?, due, after?:[key], phase?, important?:bool, leveraged?:bool, impact?, urgency?, effort?, priority?, fit?, hours?, marks?:[string], warnings?:[string] }], capacity?, warnings?:[string], risks?:[string] }",
    family: "waits",
  },
  {
    name: "chart",
    summary: `A live chart in ${productName()}'s chart language (13 kinds), with a tooltip and a legend. The WhatsApp bot sends the same spec as an image.`,
    data: "{ type('bar'|'line'|'area'|'donut'|'progress'|'scatter'|'heatmap'|'radar'|'box'|'waterfall'|'funnel'|'calendar'|'gantt'), title?, subtitle?, unit?, labels?:[string], values?:[number], series?:[{name,values}], stacked?:bool, tones?:[status], totals?:[number], center?, groups?:[{name,points|values}], x_name?, y_name?, x?, y?, axes?, max?, steps?:[{label,value}|{label,total:true}], days?:[[date,n]], rows?:[{label,start,end,progress,status}], today? }",
    family: "result",
  },
  // ── A report the agent makes (owner directive, 2026-10-16) ───────────────
  {
    name: "report",
    summary: "A report make_report wrote: KPI tiles, a summary, sections with their charts and tables, the sources and a PDF. Opens in full in the side panel.",
    data: "{ kind?('metorite.report'), path?, pdf?, title, subtitle?, for?, date?, period?, summary?(bold, italic, lists), kpis?:[{label,value,unit?,delta?,good?('up'|'down')}](8), sections:[{ heading?, text?, bullets?:[string], visual?:{ kind('chart'|'stats'|'table'|'board'|'timeline'|'gantt'|'agenda'), title?, ... } }](1-30), sources?:[string] }",
    family: "result",
  },
  // ── A reminder that a tap opened (WS-66 RM-4) ───────────────────────────
  {
    name: "reminderCard",
    summary: "A reminder that a tap opened in the chat, with its chips: Done, Not yet, Later, Drop, Make it a task. The server writes it as the chat's first row. An agent does not emit it.",
    data: "{ reminderId, title, when?, zone?, state('scheduled'|'due'|'unconfirmed'|'done'|'dropped'|'cancelled'), resolution?, kind?('action'|'notice'), link? }",
    family: "result",
  },
  // ── The hello of a new member (WS-BUD BUD-1) ────────────────────────────
  {
    name: "buddyHello",
    summary: "The hello a new member sees in the assistant, with three chips: Show me around, What can you do here?, I'll look around. The server writes it as the chat's first row. An agent does not emit it.",
    data: "{ chips:[{ id('tour'|'ask'|'look'), label }] }",
    family: "result",
  },
];

// ── Shared bits ──────────────────────────────────────────────────────────────

/** Whether the viewer prefers reduced motion (evaluated once, lazily). */
function prefersReducedMotion(): boolean {
  return (
    typeof window !== "undefined" &&
    !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches
  );
}

/** Ease-out count-up for numeric values. Respects prefers-reduced-motion by
 *  starting AT the target (no animation) rather than mutating state in-effect. */
function useCountUp(target: number, ms = 700): number {
  // Lazy initial state: reduced-motion users start at the final value, so the
  // effect below never needs to setState synchronously (react-hooks lint).
  const [v, setV] = useState(() => (prefersReducedMotion() ? target : 0));
  useEffect(() => {
    if (prefersReducedMotion()) return;
    let raf = 0;
    let start: number | null = null;
    const step = (t: number) => {
      if (start == null) start = t;
      const p = Math.min((t - start) / ms, 1);
      setV(target * (1 - Math.pow(1 - p, 3)));
      if (p < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [target, ms]);
  return v;
}

// These are Tier-2 templates: real React components in OUR bundle, rendered
// under `html[data-theme]`, so every semantic token is defined and a literal
// here is simply a colour the theming engine cannot reach.
const TONE_COLOR: Record<string, string> = {
  // A bar with no tone is a CATEGORY, so it takes the first categorical slot.
  // It used to take `--primary`, which is the member's accent: set the accent
  // to red and every plain bar read as a warning (S8 visual review).
  neutral: "var(--cat-1)",
  primary: "var(--primary)",
  success: "var(--success)",
  warning: "var(--warning)",
  danger: "var(--destructive)",
};

/** A bar's fill: its tone when it names one, else the neutral slot. */
export function barColor(tone: unknown): string {
  return TONE_COLOR[str(tone, "neutral")] ?? TONE_COLOR.neutral;
}

/**
 * A change, with its arrow. A rise is green unless `good` says "down": for a
 * cost or a count of defects, a fall is the good news. `label` draws the
 * change as the data wrote it ("12%"), where the bare number would drop its
 * unit.
 */
function DeltaArrow({ delta, good, label }: { delta: number; good?: unknown; label?: string }): React.ReactElement | null {
  if (!delta) return <span style={{ color: "var(--muted-foreground)" }}>—</span>;
  const up = delta > 0;
  const fine = up === (str(good).toLowerCase() !== "down");
  return (
    <span style={{ color: fine ? "var(--success)" : "var(--destructive)", fontVariantNumeric: "tabular-nums" }}>
      <Icon name={up ? "ArrowUp" : "ArrowDown"} size={11} className="inline align-[-1px]" /> {label || Math.abs(delta)}
    </span>
  );
}

// ── Animated weather glyph (pure SVG/CSS) ────────────────────────────────────

/**
 * The one place in this file that is deliberately NOT themed.
 *
 * These are depictions, not chrome: a sun is yellow and a raincloud is
 * blue-grey because that is what those things look like, and routing them
 * through `--warning` / `--muted` would make the weather card recolour when
 * somebody changes theme — which is not a themed illustration, it is a broken
 * one. Semantic tokens describe MEANING (danger, success); nothing here means
 * anything, it just depicts.
 *
 * Collected here rather than inlined so the exception is one visible, argued
 * decision instead of seven literals a reader has to judge one at a time —
 * and so `theme-conformance.test.ts` can allow exactly this constant.
 */
const WEATHER_INK = {
  sun: "#fbbf24",
  cloud: "#94a3b8",
  cloudLight: "#cbd5e1",
  rain: "#38bdf8",
  snow: "#e0f2fe",
} as const;

function WeatherGlyph({ condition, size = 48 }: { condition: string; size?: number }) {
  const c = condition.toLowerCase();
  const sun = (
    <g>
      <circle cx="24" cy="24" r="9" fill={WEATHER_INK.sun}>
        <animate attributeName="r" values="9;9.8;9" dur="3s" repeatCount="indefinite" />
      </circle>
      {Array.from({ length: 8 }).map((_, i) => (
        <line
          key={i}
          x1="24" y1="24" x2="24" y2="6"
          stroke={WEATHER_INK.sun} strokeWidth="2" strokeLinecap="round"
          transform={`rotate(${i * 45} 24 24)`}
        >
          <animate attributeName="opacity" values="0.4;1;0.4" dur="2s"
            begin={`${i * 0.15}s`} repeatCount="indefinite" />
        </line>
      ))}
    </g>
  );
  const cloud = (
    <g>
      <ellipse cx="24" cy="30" rx="14" ry="8" fill={WEATHER_INK.cloud}>
        <animate attributeName="cx" values="22;26;22" dur="4s" repeatCount="indefinite" />
      </ellipse>
      <circle cx="17" cy="26" r="7" fill={WEATHER_INK.cloudLight} />
      <circle cx="30" cy="26" r="8" fill={WEATHER_INK.cloudLight} />
    </g>
  );
  const drops = (
    <g>
      {[14, 24, 34].map((x, i) => (
        <line key={x} x1={x} y1="34" x2={x - 2} y2="42" stroke={WEATHER_INK.rain} strokeWidth="2"
          strokeLinecap="round">
          <animate attributeName="opacity" values="0;1;0" dur="1s"
            begin={`${i * 0.25}s`} repeatCount="indefinite" />
        </line>
      ))}
    </g>
  );
  return (
    <svg width={size} height={size} viewBox="0 0 48 48" aria-hidden>
      {c.includes("sun") || c.includes("clear") ? sun : null}
      {c.includes("cloud") || c.includes("rain") || c.includes("storm") ? cloud : null}
      {c.includes("rain") || c.includes("storm") ? drops : null}
      {c.includes("snow") ? (
        <text x="24" y="40" textAnchor="middle" fontSize="16" fill={WEATHER_INK.snow}>❄</text>
      ) : null}
    </svg>
  );
}

// ── Templates ────────────────────────────────────────────────────────────────

function WeatherCard({ data }: { data: Data }) {
  const location = templateTitle("weatherCard", data);
  // In a chat card the place is the header, so the body does not say it again.
  const fold = useCardFold();
  const temp = data.tempF != null ? num(data.tempF) : num(data.tempC);
  const unit = data.tempF != null ? "°F" : "°C";
  const condition = str(data.condition, "clear");
  const animated = useCountUp(temp);
  const forecast = arr(data.forecast);
  return (
    <div className={`${G_FRAME} ${T_TEAL} glass:bg-none!`} style={{
      borderRadius: 14, padding: 16, border: "1px solid var(--border)",
      background: "linear-gradient(135deg, color-mix(in srgb, var(--primary) 12%, var(--card)), var(--card))",
    }}>
      <TemplateHead icon="cloud-sun" title={location} foldOnly />
      <TemplateBody>
      <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
        <WeatherGlyph condition={condition} />
        <div style={{ flex: 1 }}>
          {!fold && <div style={{ fontSize: TYPE.sm, color: "var(--muted-foreground)" }}>{location}</div>}
          <div style={{ fontSize: TYPE["4xl"], fontWeight: 600, color: "var(--foreground)", lineHeight: 1.1 }}>
            {Math.round(animated)}{unit}
          </div>
          <div style={{ fontSize: TYPE.xs, color: "var(--muted-foreground)", textTransform: "capitalize" }}>
            {condition}
          </div>
        </div>
        <div style={{ textAlign: "right", fontSize: TYPE.caption, color: "var(--muted-foreground)", lineHeight: 1.6 }}>
          {data.highC != null && <div>H {num(data.highC)}°</div>}
          {data.lowC != null && <div>L {num(data.lowC)}°</div>}
          {data.humidity != null && <div style={INLINE_ICON}><TIcon name="droplets" size={11} /> {num(data.humidity)}%</div>}
          {data.wind != null && <div style={INLINE_ICON}><TIcon name="wind" size={11} /> {str(data.wind)}</div>}
        </div>
      </div>
      {forecast.length > 0 && (
        <div style={{ display: "flex", gap: 8, marginTop: 14 }}>
          {forecast.slice(0, 7).map((d, i) => {
            const day = (d ?? {}) as Data;
            return (
              <div key={i} style={{
                flex: 1, textAlign: "center", padding: "8px 4px", borderRadius: 10,
                background: "var(--secondary)", animation: `ccFadeUp .4s ease ${i * 0.05}s both`,
              }}>
                <div style={{ fontSize: TYPE.micro, color: "var(--muted-foreground)" }}>{str(day.day)}</div>
                <WeatherGlyph condition={str(day.condition, condition)} size={26} />
                <div style={{ fontSize: TYPE.caption, color: "var(--foreground)" }}>
                  {num(day.high)}°<span style={{ color: "var(--muted-foreground)" }}> {num(day.low)}°</span>
                </div>
              </div>
            );
          })}
        </div>
      )}
      </TemplateBody>
      <style>{`@keyframes ccFadeUp{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}`}</style>
    </div>
  );
}

/** A small icon in a line of text, on the text's baseline. */
const INLINE_ICON: React.CSSProperties = { display: "flex", alignItems: "center", justifyContent: "flex-end", gap: 3 };

/**
 * The delta a stat tile may draw, or null (WS-27bm S9).
 *
 * A model asked for "Overdue 2" sent `delta: -2`, and the tile drew a red
 * "▼ 2" that no tool ever printed: it copied the value. A delta whose size
 * equals the value, with no `deltaLabel` and no `period` to say what it is a
 * change over, is that copy, so the tile drops it. A real change over a
 * period carries one of the two. Exported for its test.
 */
export function shownDelta(stat: Data): number | null {
  if (stat.delta == null || (typeof stat.delta === "string" && stat.delta.trim() === "")) return null;
  // A report writes its change as text: "-3%", a minus sign, or a down
  // triangle. The sign of that text is the sign of the change. The marks
  // are escapes, so the glyph fence of the chat cards reads no glyph here.
  const delta = typeof stat.delta === "string"
    ? num(stat.delta.trim().replace(/^[\u2212\u25BC]\s*/, "-").replace(/^[\u25B2+]\s*/, ""))
    : num(stat.delta);
  const labelled = str(stat.deltaLabel).trim() !== "" || str(stat.period).trim() !== "";
  if (!labelled && delta !== 0 && Math.abs(delta) === Math.abs(num(stat.value, NaN))) return null;
  return delta;
}

/**
 * The words of a text change without its sign, or "" for a plain number:
 * "+12%" draws as "12%" after its arrow. Exported for its test.
 */
export function deltaWords(stat: Data): string {
  if (typeof stat.delta !== "string") return "";
  const t = stat.delta.trim();
  if (/^[+-]?\d+(?:\.\d+)?$/.test(t)) return "";
  return t.replace(/^[+\-\u2212\u25B2\u25BC\s]+/, "");
}

/**
 * A tile's value as a number to count up to, or null to draw it as text.
 * Only a plain number counts: "42%", "4.2L" and "1,234" keep their words,
 * which the count-up once cut to "42", "4" and "1". Exported for its test.
 */
export function tileNumber(value: unknown): number | null {
  if (typeof value === "number") return Number.isFinite(value) ? value : null;
  const t = str(value).trim();
  return /^-?\d+(?:\.\d+)?$/.test(t) ? Number(t) : null;
}

/**
 * One stat tile. `dense` is the report card's form: it sits two or four to a
 * row in a chat column, so it takes no least width, a smaller value and a
 * label cut to one line.
 */
function StatTile({ s, dense = false }: { s: Data; dense?: boolean }) {
  const delta = shownDelta(s);
  const target = tileNumber(s.value);
  const animated = useCountUp(target ?? 0);
  const decimals = target === null ? 0 : (String(target).split(".")[1]?.length ?? 0);
  // The member's number system (lakh and crore by default), through the ONE
  // formatter. The browser's locale grouped it before (WS-47 follow-up).
  const numbering = useNumberSystem();
  return (
    <div data-stat-tile={dense ? "dense" : ""} className={G_BLOCK} style={{
      flex: 1, minWidth: dense ? 0 : 110, padding: dense ? "6px 8px" : 12, borderRadius: dense ? 8 : 12,
      border: "1px solid var(--border)", background: "var(--card)",
      animation: "ccFadeUp .4s ease both",
    }}>
      <div style={{ display: "flex", alignItems: "center", gap: 5, fontSize: TYPE.caption, color: "var(--muted-foreground)", minWidth: 0 }}>
        <TIcon name={s.icon} size={13} />
        <span style={dense ? { overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" } : undefined}
          title={dense ? str(s.label) : undefined}>{str(s.label)}</span>
      </div>
      {/* A value never cuts: a number cut to "4..." is a wrong number. */}
      <div style={{ fontSize: dense ? TYPE.base : TYPE["2xl"], fontWeight: 600, color: "var(--foreground)", fontVariantNumeric: "tabular-nums",
        ...(dense ? { overflowWrap: "anywhere" as const } : {}) }}>
        {target !== null
          ? groupedNumber(animated, numbering, decimals)
          : str(s.value)}
        {s.unit != null && str(s.unit) !== "" && <span style={{ fontSize: TYPE.sm, color: "var(--muted-foreground)" }}> {str(s.unit)}</span>}
      </div>
      {delta != null && (
        <div style={{ fontSize: TYPE.caption, marginTop: 2 }}><DeltaArrow delta={delta} good={s.good} label={deltaWords(s)} /></div>
      )}
    </div>
  );
}

function StatDashboard({ data }: { data: Data }) {
  const stats = arr(data.stats);
  // The tiles have no frame of their own. In a chat card the card's frame
  // holds the header and the tiles, as the other chat templates draw.
  const fold = useCardFold();
  return (
    <div className={fold ? `${G_FRAME} ${T_BLUE}` : undefined} style={fold ? CARD_BOX : undefined}>
      <TemplateHead icon="layout-dashboard" title={data.title != null ? str(data.title) : null} />
      <TemplateBody>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
        {stats.map((s, i) => <StatTile key={i} s={(s ?? {}) as Data} />)}
      </div>
      </TemplateBody>
      <style>{`@keyframes ccFadeUp{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}`}</style>
    </div>
  );
}

/** The `barChart` template's data as a chart-language spec (WAC-10g), so the
 *  chat has ONE bar chart: the one the WhatsApp bot draws too. */
const BAR_TONES: Record<string, string> = { primary: "blue", success: "green", warning: "amber", danger: "red" };
export function barChartSpec(data: Data): Data {
  const bars = arr(data.bars).map((b) => (b ?? {}) as Data);
  return {
    type: "bar",
    title: data.title,
    unit: data.unit,
    labels: bars.map((b) => str(b.label)),
    values: bars.map((b) => num(b.value)),
    tones: bars.map((b) => BAR_TONES[str(b.tone)] ?? "blue"),
  };
}

function SparkTrend({ data }: { data: Data }) {
  const series = arr(data.series).map((n) => num(n));
  const value = num(data.value);
  const animated = useCountUp(value);
  const w = 120, h = 36;
  const min = Math.min(...series, 0), max = Math.max(...series, 1);
  const range = max - min || 1;
  const pts = series.map((v, i) => {
    const x = series.length > 1 ? (i / (series.length - 1)) * w : 0;
    const y = h - ((v - min) / range) * h;
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  }).join(" ");
  // In a chat card the label is the header, so the tile does not say it again.
  const fold = useCardFold();
  const label = templateTitle("sparkTrend", data);
  return (
    <div className={`${G_FRAME} ${T_GREEN}`} style={{ padding: 14, borderRadius: 12, border: "1px solid var(--border)", background: "var(--card)" }}>
    <TemplateHead icon="trending-up" title={label || null} foldOnly />
    <TemplateBody>
    <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
      <div style={{ flex: 1 }}>
        {!fold && <div style={{ fontSize: TYPE.caption, color: "var(--muted-foreground)" }}>{label}</div>}
        <div style={{ fontSize: TYPE["2xl"], fontWeight: 600, color: "var(--foreground)", fontVariantNumeric: "tabular-nums" }}>
          {Math.round(animated).toLocaleString()}
          {data.unit != null && <span style={{ fontSize: TYPE.sm, color: "var(--muted-foreground)" }}> {str(data.unit)}</span>}
        </div>
        {data.delta != null && <div style={{ fontSize: TYPE.caption }}><DeltaArrow delta={num(data.delta)} /></div>}
      </div>
      <svg width={w} height={h} viewBox={`0 0 ${w} ${h}`}>
        <polyline points={pts} fill="none" stroke="var(--primary)" strokeWidth="2"
          strokeLinecap="round" strokeLinejoin="round"
          style={{ strokeDasharray: 400, strokeDashoffset: 400, animation: "ccDraw 1s ease forwards" }} />
      </svg>
      <style>{`@keyframes ccDraw{to{stroke-dashoffset:0}}`}</style>
    </div>
    </TemplateBody>
    </div>
  );
}

function Comparison({ data }: { data: Data }) {
  const options = arr(data.options).map((o) => (o ?? {}) as Data);
  const rowLabels = Array.from(new Set(
    options.flatMap((o) => arr(o.rows).map((r) => str((r as Data).label))),
  ));
  // The title strip is the card's header in a chat card. It draws while the
  // card folds even with no title, so the toggle has its place.
  const fold = useCardFold();
  return (
    <div className={`${G_FRAME_FLUSH} ${T_INDIGO}`} style={{ borderRadius: 12, border: "1px solid var(--border)", overflow: "hidden" }}>
      {(data.title != null || fold?.toggle) && (
        <div style={{ padding: "10px 12px", borderBottom: "1px solid var(--border)", background: "var(--card)" }}>
          <TemplateHead icon="scale" title={data.title != null ? str(data.title) : null} gap={0} />
        </div>
      )}
      <TemplateBody>
      <div style={{ display: "grid", gridTemplateColumns: `140px repeat(${options.length}, 1fr)` }}>
        <div style={{ background: "var(--card)" }} />
        {options.map((o, i) => (
          // Glass: the badge is the tint, so the column takes the tint too.
          <div key={i} className={o.recommended ? "glass:bg-primary/[0.10]!" : undefined} style={{
            padding: "8px 10px", fontSize: TYPE.xs, fontWeight: 600, textAlign: "center",
            color: "var(--foreground)",
            // The highlight family of the Recommended badge, so the column
            // and its mark read as one thing (owner report, 2026-10-09).
            background: o.recommended ? "color-mix(in srgb, var(--warning) 10%, var(--card))" : "var(--card)",
            borderLeft: "1px solid var(--border)",
            display: "flex", flexDirection: "column", alignItems: "center", gap: 4,
          }}>
            <span>{str(o.name)}</span>
            {o.recommended ? <RecommendedBadge /> : null}
          </div>
        ))}
        {rowLabels.map((label, ri) => (
          <div key={label} style={{ display: "contents" }}>
            <div className="glass:bg-transparent!" style={{ padding: "8px 10px", fontSize: TYPE.caption, color: "var(--muted-foreground)",
              borderTop: "1px solid var(--border)", background: ri % 2 ? "var(--secondary)" : "transparent" }}>
              {label}
            </div>
            {options.map((o, ci) => {
              const row = arr(o.rows).map((r) => (r ?? {}) as Data).find((r) => str(r.label) === label);
              return (
                <div key={ci} className={o.recommended ? "glass:bg-primary/[0.06]!" : "glass:bg-transparent!"} style={{ padding: "8px 10px", fontSize: TYPE.xs, textAlign: "center",
                  color: "var(--foreground)", borderTop: "1px solid var(--border)", borderLeft: "1px solid var(--border)",
                  background: o.recommended ? "color-mix(in srgb, var(--warning) 6%, transparent)" : (ri % 2 ? "var(--secondary)" : "transparent") }}>
                  {row ? str(row.value) : "—"}
                </div>
              );
            })}
          </div>
        ))}
      </div>
      </TemplateBody>
    </div>
  );
}

function ProgressTracker({ data }: { data: Data }) {
  const steps = arr(data.steps).map((s) => (s ?? {}) as Data);
  const done = steps.filter((s) => str(s.state) === "done").length;
  const pct = steps.length ? (done / steps.length) * 100 : 0;
  return (
    <div className={`${G_FRAME} ${T_GREEN}`} style={{ padding: 14, borderRadius: 12, border: "1px solid var(--border)", background: "var(--card)" }}>
      <TemplateHead icon="gauge" title={data.title != null ? str(data.title) : null} gap={10} />
      <TemplateBody>
      <div style={{ height: 6, borderRadius: 3, background: "var(--secondary)", overflow: "hidden", marginBottom: 12 }}>
        <div style={{ height: "100%", width: `${pct}%`, background: "var(--success)",
          animation: "ccGrow .7s cubic-bezier(.22,1,.36,1) both" }} />
      </div>
      <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
        {steps.map((s, i) => {
          const state = str(s.state, "pending");
          const dot = state === "done" ? "var(--success)" : state === "active" ? "var(--primary)" : "var(--border)";
          return (
            <div key={i} style={{ display: "flex", alignItems: "center", gap: 10 }}>
              <span style={{ width: 14, height: 14, borderRadius: "50%", background: dot,
                boxShadow: state === "active" ? "0 0 0 4px color-mix(in srgb, var(--primary) 25%, transparent)" : "none",
                animation: state === "active" ? "ccPulse 1.6s ease-in-out infinite" : "none",
                display: "flex", alignItems: "center", justifyContent: "center",
                fontSize: TYPE.micro, color: "var(--success-foreground)" }}>
                {state === "done" ? <Icon name="Check" size={10} /> : null}
              </span>
              <span style={{ fontSize: TYPE.xs,
                color: state === "pending" ? "var(--muted-foreground)" : "var(--foreground)",
                fontWeight: state === "active" ? 600 : 400 }}>
                {str(s.label)}
              </span>
            </div>
          );
        })}
      </div>
      </TemplateBody>
      <style>{`@keyframes ccGrow{from{width:0}}@keyframes ccPulse{0%,100%{opacity:1}50%{opacity:.55}}`}</style>
    </div>
  );
}

function RecipeCard({ data }: { data: Data }) {
  const ingredients = arr(data.ingredients).map((x) => (x ?? {}) as Data);
  const steps = arr(data.steps).map((s) => str(s));
  const tags = arr(data.tags).map((t) => str(t));
  const meta: Array<[string, string]> = [];
  if (data.servings != null) meta.push(["users", `Serves ${num(data.servings)}`]);
  if (data.prepMinutes != null) meta.push(["timer", `Prep ${num(data.prepMinutes)} min`]);
  if (data.cookMinutes != null) meta.push(["chef-hat", `Cook ${num(data.cookMinutes)} min`]);
  if (data.calories != null) meta.push(["flame", `${num(data.calories)} kcal`]);
  // In a chat card the strip holds only the header, and the description and
  // the facts move into the body, so they fold with it.
  const fold = useCardFold();
  const intro = (
    <>
        {data.description != null && (
          <div style={{ fontSize: TYPE.xs, color: "var(--muted-foreground)", marginTop: 4 }}><GenUiText text={str(data.description)} /></div>
        )}
        {meta.length > 0 && (
          <div style={{ display: "flex", flexWrap: "wrap", gap: 10, marginTop: 8 }}>
            {meta.map(([icon, label]) => (
              <span key={label} style={{ display: "inline-flex", alignItems: "center", gap: 4, fontSize: TYPE.caption,
                color: "var(--muted-foreground)", background: "var(--secondary)", borderRadius: 999, padding: "3px 9px" }}>
                <TIcon name={icon} size={12} /> {label}
              </span>
            ))}
          </div>
        )}
    </>
  );
  const hasIntro = data.description != null || meta.length > 0;
  return (
    <div className={`${G_FRAME_FLUSH} ${T_ORANGE}`} style={{ borderRadius: 14, border: "1px solid var(--border)", background: "var(--card)", overflow: "hidden" }}>
      <div style={{
        padding: "14px 16px", borderBottom: "1px solid var(--border)",
        background: "linear-gradient(135deg, color-mix(in srgb, var(--accent) 10%, var(--card)), var(--card))",
      }}>
        <TemplateHead icon="utensils" title={str(data.title, "Recipe")} gap={0} />
        {!fold && intro}
      </div>
      <TemplateBody>
      {fold && hasIntro && <div style={{ padding: "10px 16px 0" }}>{intro}</div>}
      <div style={{ padding: "12px 16px", display: "flex", flexDirection: "column", gap: 12 }}>
        {ingredients.length > 0 && (
          <div>
            <div style={{ fontSize: TYPE.caption, fontWeight: 600, textTransform: "uppercase", letterSpacing: "0.05em",
              color: "var(--muted-foreground)", marginBottom: 6 }}>Ingredients</div>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(180px, 1fr))", gap: 4 }}>
              {ingredients.map((ing, i) => (
                <div key={i} style={{ display: "flex", alignItems: "baseline", gap: 6, fontSize: TYPE.xs,
                  color: "var(--foreground)", animation: `ccFadeUp .3s ease ${i * 0.03}s both` }}>
                  <TIcon name="check" size={11} color="var(--success)" />
                  <span>{str(ing.item)}</span>
                  {ing.amount != null && <span style={{ color: "var(--muted-foreground)", fontSize: TYPE.caption }}>{str(ing.amount)}</span>}
                </div>
              ))}
            </div>
          </div>
        )}
        {steps.length > 0 && (
          <div>
            <div style={{ fontSize: TYPE.caption, fontWeight: 600, textTransform: "uppercase", letterSpacing: "0.05em",
              color: "var(--muted-foreground)", marginBottom: 6 }}>Steps</div>
            <ol style={{ display: "flex", flexDirection: "column", gap: 8, margin: 0, padding: 0, listStyle: "none" }}>
              {steps.map((s, i) => (
                <li key={i} style={{ display: "flex", gap: 10, fontSize: TYPE.xs, color: "var(--foreground)",
                  animation: `ccFadeUp .3s ease ${i * 0.05}s both` }}>
                  <span style={{ flexShrink: 0, width: 20, height: 20, borderRadius: "50%", display: "flex",
                    alignItems: "center", justifyContent: "center", fontSize: TYPE.micro, fontWeight: 600,
                    background: "color-mix(in srgb, var(--primary) 15%, transparent)",
                    color: "var(--primary)" }}>{i + 1}</span>
                  <span style={{ lineHeight: 1.55 }}>{s}</span>
                </li>
              ))}
            </ol>
          </div>
        )}
        {data.tip != null && (
          <div style={{ display: "flex", gap: 8, fontSize: TYPE.xs, color: "var(--foreground)", padding: "8px 10px",
            borderRadius: 10, background: "color-mix(in srgb, var(--accent) 10%, transparent)" }}>
            <TIcon name="lightbulb" size={14} color="var(--accent)" />
            <span><GenUiText text={str(data.tip)} /></span>
          </div>
        )}
        {tags.length > 0 && (
          <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
            {tags.map((t) => (
              <span key={t} style={{ fontSize: TYPE.micro, color: "var(--muted-foreground)",
                border: "1px solid var(--border)", borderRadius: 999, padding: "2px 8px" }}>{t}</span>
            ))}
          </div>
        )}
      </div>
      </TemplateBody>
      <style>{`@keyframes ccFadeUp{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}`}</style>
    </div>
  );
}

const STATUS_TONE: Record<string, { color: string; bg: string }> = {
  scheduled: { color: "var(--muted-foreground)", bg: "var(--secondary)" },
  boarding: { color: "var(--primary)", bg: "color-mix(in srgb, var(--primary) 14%, transparent)" },
  departed: { color: "var(--primary)", bg: "color-mix(in srgb, var(--primary) 14%, transparent)" },
  "in-air": { color: "var(--primary)", bg: "color-mix(in srgb, var(--primary) 14%, transparent)" },
  landed: { color: "var(--success)", bg: "color-mix(in srgb, var(--success) 14%, transparent)" },
  arrived: { color: "var(--success)", bg: "color-mix(in srgb, var(--success) 14%, transparent)" },
  delayed: { color: "var(--warning)", bg: "color-mix(in srgb, var(--warning) 14%, transparent)" },
  cancelled: { color: "var(--destructive)", bg: "color-mix(in srgb, var(--destructive) 14%, transparent)" },
};

function StatusBadge({ status }: { status: string }) {
  const tone = STATUS_TONE[status] ?? STATUS_TONE.scheduled;
  return (
    <span style={{ fontSize: TYPE.caption, fontWeight: 600, textTransform: "uppercase", letterSpacing: "0.05em",
      color: tone.color, background: tone.bg, borderRadius: 999, padding: "3px 10px" }}>
      {status}
    </span>
  );
}

function EndpointBlock({ e, align }: { e: Data; align: "left" | "right" }) {
  return (
    <div style={{ textAlign: align, minWidth: 72 }}>
      <div style={{ fontSize: TYPE.xl, fontWeight: 700, color: "var(--foreground)", letterSpacing: "0.02em" }}>
        {str(e.code ?? e.station, "—")}
      </div>
      {e.city != null && <div style={{ fontSize: TYPE.caption, color: "var(--muted-foreground)" }}>{str(e.city)}</div>}
      {e.time != null && <div style={{ fontSize: TYPE.xs, color: "var(--foreground)", fontVariantNumeric: "tabular-nums" }}>{str(e.time)}</div>}
      <div style={{ fontSize: TYPE.micro, color: "var(--muted-foreground)" }}>
        {e.terminal != null && <span>T{str(e.terminal)} </span>}
        {e.gate != null && <span>Gate {str(e.gate)}</span>}
        {e.platform != null && <span>Platform {str(e.platform)}</span>}
      </div>
    </div>
  );
}

function FlightStatus({ data }: { data: Data }) {
  const from = (data.from ?? {}) as Data;
  const to = (data.to ?? {}) as Data;
  const status = str(data.status, "scheduled");
  const pct = Math.max(0, Math.min(100, num(data.progressPct,
    status === "landed" ? 100 : status === "in-air" ? 50 : 0)));
  return (
    <div className={`${G_FRAME} ${T_BLUE}`} style={{ borderRadius: 14, border: "1px solid var(--border)", background: "var(--card)", padding: 16 }}>
      <TemplateHead icon="plane" title={templateTitle("flightStatus", data)} gap={12}
        aside={data.date != null ? str(data.date) : undefined} end={<StatusBadge status={status} />} />
      <TemplateBody>
      <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
        <EndpointBlock e={from} align="left" />
        <div style={{ flex: 1, position: "relative", height: 24 }}>
          <div style={{ position: "absolute", top: 11, left: 0, right: 0, height: 2, borderRadius: 1,
            background: "var(--secondary)" }} />
          <div style={{ position: "absolute", top: 11, left: 0, width: `${pct}%`, height: 2, borderRadius: 1,
            background: "var(--primary)", transition: "width 0.6s var(--cc-ease, ease)" }} />
          <span style={{ position: "absolute", top: 0, left: `${pct}%`, transform: "translateX(-50%)",
            animation: "ccFadeUp .5s ease both" }}>
            <TIcon name="plane" size={20} color="var(--primary)" />
          </span>
        </div>
        <EndpointBlock e={to} align="right" />
      </div>
      {(data.durationMin != null || data.note != null) && (
        <div style={{ display: "flex", justifyContent: "space-between", marginTop: 10, fontSize: TYPE.caption,
          color: "var(--muted-foreground)" }}>
          <span>{data.durationMin != null ? `${Math.floor(num(data.durationMin) / 60)}h ${num(data.durationMin) % 60}m` : ""}</span>
          <span>{data.note != null ? str(data.note) : ""}</span>
        </div>
      )}
      </TemplateBody>
      <style>{`@keyframes ccFadeUp{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}`}</style>
    </div>
  );
}

function TrainStatus({ data }: { data: Data }) {
  const from = (data.from ?? {}) as Data;
  const to = (data.to ?? {}) as Data;
  const status = str(data.status, "scheduled");
  const stops = arr(data.stops).map((s) => (s ?? {}) as Data);
  const delay = num(data.delayMin);
  return (
    <div className={`${G_FRAME} ${T_BLUE}`} style={{ borderRadius: 14, border: "1px solid var(--border)", background: "var(--card)", padding: 16 }}>
      <TemplateHead icon="train-front" title={templateTitle("trainStatus", data)} gap={12} end={
        <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
          {delay > 0 && (
            <span style={{ fontSize: TYPE.caption, fontWeight: 600, color: "var(--warning)",
              background: "color-mix(in srgb, var(--warning) 14%, transparent)",
              borderRadius: 999, padding: "3px 10px" }}>+{delay} min</span>
          )}
          <StatusBadge status={status} />
        </div>
      } />
      <TemplateBody>
      <div style={{ display: "flex", alignItems: "flex-start", gap: 12, marginBottom: stops.length ? 12 : 0 }}>
        <EndpointBlock e={from} align="left" />
        <div style={{ flex: 1, borderTop: "2px dashed var(--border)", marginTop: 12 }} />
        <EndpointBlock e={to} align="right" />
      </div>
      {stops.length > 0 && (
        <div style={{ display: "flex", flexDirection: "column", gap: 0, borderLeft: "2px solid var(--secondary)",
          marginLeft: 6, paddingLeft: 14 }}>
          {stops.map((s, i) => {
            const state = str(s.state, "pending");
            const dot = state === "done" ? "var(--success)"
              : state === "active" ? "var(--primary)" : "var(--border)";
            return (
              <div key={i} style={{ position: "relative", padding: "5px 0", fontSize: TYPE.xs,
                color: state === "pending" ? "var(--muted-foreground)" : "var(--foreground)",
                animation: `ccFadeUp .3s ease ${i * 0.04}s both` }}>
                <span style={{ position: "absolute", left: -20, top: 9, width: 10, height: 10,
                  borderRadius: "50%", background: dot,
                  boxShadow: state === "active" ? "0 0 0 3px color-mix(in srgb, var(--primary) 25%, transparent)" : "none" }} />
                <span style={{ fontWeight: state === "active" ? 600 : 400 }}>{str(s.station)}</span>
                {s.time != null && <span style={{ color: "var(--muted-foreground)", marginLeft: 8,
                  fontVariantNumeric: "tabular-nums" }}>{str(s.time)}</span>}
              </div>
            );
          })}
        </div>
      )}
      {data.note != null && (
        <div style={{ marginTop: 8, fontSize: TYPE.caption, color: "var(--muted-foreground)" }}>{str(data.note)}</div>
      )}
      </TemplateBody>
      <style>{`@keyframes ccFadeUp{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}`}</style>
    </div>
  );
}

const FIELD_INPUT_STYLE: React.CSSProperties = {
  width: "100%", fontSize: TYPE.xs, color: "var(--foreground)", background: "var(--secondary)",
  border: "1px solid var(--border)", borderRadius: 8, padding: "7px 10px", outline: "none",
};

function FormCard({ data, ctx }: { data: Data; ctx?: TemplateCtx }) {
  const fields = arr(data.fields).map((f) => (f ?? {}) as Data);
  const [values, setValues] = useState<Record<string, unknown>>(() => {
    const init: Record<string, unknown> = {};
    for (const f of fields) {
      const name = str(f.name);
      if (!name) continue;
      init[name] = f.value ?? (str(f.type) === "toggle" || str(f.type) === "checkbox" ? false
        : str(f.type) === "slider" ? num(f.min, 0) : "");
    }
    // A form with an answer shows the values it SENT, never its defaults
    // (review of #1160), as the picker and the plan card do.
    const sent = sentFormValues(ctx?.answered);
    if (sent) for (const name of Object.keys(init)) if (name in sent) init[name] = sent[name];
    return init;
  });
  // An answer the run already got locks the form after a remount and a
  // reload, as the option picker does. Without it a reloaded form took a
  // second submit (spec `projects_ai_chat.md` §29 rule 1). A decline is no
  // submit: `declined` below locks it.
  const [submitted, setSubmitted] = useState(() => !!ctx?.answered && !isDeclinedAnswer(ctx?.answered));
  // "Not now" (`lib/declineAnswer.ts`): the card reads its decline from the
  // answer the chat holds, so a remount and a reload keep it declined.
  const declined = isDeclinedAnswer(ctx?.answered);
  const locked = submitted || declined;
  const canDecline = !!ctx?.onDecline && !locked;
  // Submit and Not now: only the first one fires.
  const exit = useRef(cardExit());
  useEffect(() => {
    if (!locked) exit.current = cardExit();
  }, [locked]);
  const set = (name: string, v: unknown) => setValues((p) => ({ ...p, [name]: v }));
  const missing = fields.some((f) => {
    if (!f.required) return false;
    const v = values[str(f.name)];
    return v == null || v === "";
  });
  const submit = () => {
    const act = ctx?.onAction;
    if (!act || locked) return;
    exit.current.submit(() => {
      setSubmitted(true);
      const label = str(data.submitLabel ?? data.title, "Form");
      act(`${label} — ${JSON.stringify(values)}`);
    });
  };
  const decline = () => {
    const off = ctx?.onDecline;
    if (!off || locked) return;
    exit.current.decline(off);
  };
  return (
    <div className={`${locked ? G_FRAME : G_FRAME_ASK} ${T_ORANGE}`} style={{ borderRadius: 14, border: "1px solid var(--border)", background: "var(--card)", padding: 16 }}>
      <TemplateHead icon="clipboard-list" rich gap={4} title={data.title != null ? str(data.title) : null}
        actions={canDecline ? <NotNowClose onClick={decline} /> : undefined} />
      <TemplateBody>
      {data.description != null && (
        <div style={{ fontSize: TYPE.xs, color: "var(--muted-foreground)", marginBottom: 10 }}><GenUiText text={str(data.description)} /></div>
      )}
      <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        {fields.map((f, i) => {
          const name = str(f.name);
          const type = str(f.type, "text");
          const v = values[name];
          if (type === "checkbox") {
            // WS-46 P13: one row of a batch the member can leave out. The
            // label is the row, and the hint carries its facts in plain words.
            return (
              <label key={name || i} className="flex min-w-0 items-start gap-2"
                style={{ animation: `ccFadeUp .3s ease ${i * 0.04}s both` }}>
                <Checkbox size="sm" checked={!!v} disabled={locked} className="mt-0.5"
                  onChange={(e) => set(name, e.target.checked)} />
                <span className="flex min-w-0 flex-col gap-0.5">
                  <span className="text-xs text-foreground" style={{ overflowWrap: "anywhere" }}>
                    {str(f.label, name)}
                  </span>
                  {f.hint != null && (
                    <span className="text-[11px] text-muted-foreground" style={{ overflowWrap: "anywhere" }}>
                      <GenUiText text={str(f.hint)} />
                    </span>
                  )}
                </span>
              </label>
            );
          }
          return (
            <label key={name || i} style={{ display: "flex", flexDirection: "column", gap: 4,
              animation: `ccFadeUp .3s ease ${i * 0.04}s both` }}>
              <span style={{ fontSize: TYPE.caption, color: "var(--muted-foreground)" }}>
                {str(f.label, name)}{f.required ? " *" : ""}
                {type === "slider" && (
                  <span style={{ float: "right", color: "var(--foreground)", fontVariantNumeric: "tabular-nums" }}>
                    {String(v)}{f.unit != null ? ` ${str(f.unit)}` : ""}
                  </span>
                )}
              </span>
              {type === "select" ? (
                <select value={str(v)} disabled={locked} className={G_FIELD} style={FIELD_INPUT_STYLE}
                  onChange={(e) => set(name, e.target.value)}>
                  <option value="" disabled>{str(f.placeholder, "Choose…")}</option>
                  {arr(f.options).map((o) => (
                    <option key={str(o)} value={str(o)}>{str(o)}</option>
                  ))}
                </select>
              ) : type === "textarea" ? (
                <textarea value={str(v)} disabled={locked} rows={3} placeholder={str(f.placeholder)}
                  className={G_FIELD} style={{ ...FIELD_INPUT_STYLE, resize: "vertical" }}
                  onChange={(e) => set(name, e.target.value)} />
              ) : type === "toggle" ? (
                <button type="button" disabled={locked} onClick={() => set(name, !v)}
                  aria-pressed={!!v}
                  style={{ width: 40, height: 22, borderRadius: 999, border: "1px solid var(--border)",
                    background: v ? "var(--primary)" : "var(--secondary)", position: "relative",
                    cursor: locked ? "default" : "pointer", transition: "background 0.2s var(--cc-ease, ease)" }}>
                  {/* Glass: the knob is white in both states, as a system switch. */}
                  <span className="glass:bg-white! glass:shadow-sm" style={{ position: "absolute", top: 2, left: v ? 20 : 2, width: 16, height: 16,
                    borderRadius: "50%", background: v ? "var(--primary-foreground)" : "var(--foreground)",
                    transition: "left 0.2s var(--cc-ease, ease)" }} />
                </button>
              ) : type === "slider" ? (
                <input type="range" disabled={locked} min={num(f.min, 0)} max={num(f.max, 100)}
                  step={num(f.step, 1)} value={num(v, num(f.min, 0))}
                  onChange={(e) => set(name, parseFloat(e.target.value))}
                  style={{ width: "100%", accentColor: "var(--primary)" }} />
              ) : (
                <input type={type === "number" ? "number" : type === "date" ? "date" : "text"}
                  value={str(v)} disabled={locked} placeholder={str(f.placeholder)}
                  min={f.min != null ? num(f.min) : undefined} max={f.max != null ? num(f.max) : undefined}
                  className={G_FIELD} style={FIELD_INPUT_STYLE}
                  onChange={(e) => set(name, type === "number" && e.target.value !== ""
                    ? parseFloat(e.target.value) : e.target.value)} />
              )}
            </label>
          );
        })}
      </div>
      {declined ? (
        <DeclinedNote className="mt-3" />
      ) : submitted ? (
        <div role="status" className="mt-3 flex items-center gap-2">
          <Badge tone="success" icon="Check">{PICKER_SENT}</Badge>
          <span style={{ fontSize: TYPE.caption, color: "var(--muted-foreground)" }}>{PICKER_SENT_NOTE}</span>
        </div>
      ) : canDecline ? (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <Button size="sm" onClick={submit} disabled={!ctx?.onAction || missing}>
            {str(data.submitLabel, "Submit")}
          </Button>
          <NotNowButton onClick={decline} />
        </div>
      ) : (
        // A form that parks no run keeps its one Submit, exactly as before.
        <Button size="sm" onClick={submit} disabled={!ctx?.onAction || missing} className="mt-3">
          {str(data.submitLabel, "Submit")}
        </Button>
      )}
      </TemplateBody>
      <style>{`@keyframes ccFadeUp{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}`}</style>
    </div>
  );
}

/** The words under a picker once its answer went, or when it cannot send. */
export const PICKER_SENT = "Sent";
export const PICKER_SENT_NOTE = "Your answer went to the assistant.";
export const PICKER_INERT_NOTE = "This card cannot send an answer here.";

function OptionPicker({ data, ctx }: { data: Data; ctx?: TemplateCtx }) {
  const options = arr(data.options).map((o) => (o ?? {}) as Data);
  const multi = !!data.multi;
  const [clicked, setPicked] = useState<string[]>([]);
  const [clickedSend, setSubmitted] = useState(false);
  // An answer the run already got survives a remount: a reload, or a move of
  // the card in the tree. Without it an answered picker drew as new, and a
  // second click sent the answer again (review round 1, P2-c).
  // "Not now" (`lib/declineAnswer.ts`) is held as the card's answer, so a
  // remount and a reload keep it declined. It is no pick.
  const declined = isDeclinedAnswer(ctx?.answered);
  const answered = declined ? "" : (ctx?.answered ?? "");
  const submitted = clickedSend || !!answered;
  const picked = clicked.length > 0
    ? clicked
    : pickedFromAnswer(answered, options.map((o, i) => ({
        id: str(o.id, str(o.label, String(i))), label: str(o.label) })));
  // No handler means no way to answer: say so, and take no click. A click
  // that does nothing reads as a broken card (owner report, 2026-10-09).
  const inert = !ctx?.onAction && !submitted && !declined;
  const locked = submitted || inert || declined;
  const canDecline = !!ctx?.onDecline && !locked;
  // A pick and Not now: only the first one fires.
  const exit = useRef(cardExit());
  useEffect(() => {
    if (!locked) exit.current = cardExit();
  }, [locked]);
  const submit = (ids: string[]) => {
    const act = ctx?.onAction;
    if (!act || locked || !ids.length) return;
    exit.current.submit(() => {
      setSubmitted(true);
      const labels = ids.map((id) =>
        str(options.find((o) => str(o.id) === id)?.label, id));
      act(`Selected: ${labels.join(", ")}`);
    });
  };
  const decline = () => {
    const off = ctx?.onDecline;
    if (!off || locked) return;
    exit.current.decline(off);
  };
  const toggle = (id: string) => {
    if (locked) return;
    if (!multi) {
      setPicked([id]);
      submit([id]);
      return;
    }
    setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));
  };
  return (
    <div className={`${locked ? G_FRAME : G_FRAME_ASK} ${T_ORANGE}`} style={CARD_BOX}>
      <TemplateHead icon="list-checks" gap={4} rich title={data.title != null ? str(data.title) : null}
        actions={canDecline ? <NotNowClose onClick={decline} /> : undefined} />
      <TemplateBody>
      {data.description != null && (
        <div style={{ fontSize: TYPE.xs, color: "var(--muted-foreground)", marginBottom: 10 }}><GenUiText text={str(data.description)} /></div>
      )}
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(160px, 1fr))", gap: 8 }}>
        {options.map((o, i) => {
          const id = str(o.id, str(o.label, String(i)));
          const active = picked.includes(id);
          const recommended = !!o.recommended;
          return (
            <button key={id} type="button" onClick={() => toggle(id)} disabled={locked}
              aria-pressed={active}
              className={`glass:rounded-[10px]! ${active ? "glass:bg-primary/[0.12]!" : "glass:border-transparent! glass:bg-secondary!"}`}
              // A column from the top: a button centres its content, so an
              // option with a Recommended badge set the row height and the
              // titles beside it sat lower (follow-up 5 of #766).
              style={{ textAlign: "left", display: "flex", flexDirection: "column", justifyContent: "flex-start",
                borderRadius: 12, padding: "10px 12px", cursor: locked ? "default" : "pointer",
                border: `1px solid ${active ? "var(--primary)" : recommended ? RECOMMENDED_RING : "var(--border)"}`,
                background: active ? "color-mix(in srgb, var(--primary) 10%, var(--card))" : "var(--card)",
                boxShadow: active ? "0 0 0 3px color-mix(in srgb, var(--primary) 15%, transparent)" : "none",
                // `backwards`, never `both`: a `both` fill holds the last
                // frame's opacity after the motion, and an animation value
                // beats the inline opacity below. So the lock never showed.
                transition: "all 0.15s var(--cc-ease, ease)", animation: `ccFadeUp .3s ease ${i * 0.05}s backwards`,
                opacity: locked && !active ? 0.5 : 1 }}>
              <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                <TIcon name={active ? "check" : o.icon} size={14} color="var(--primary)" />
                <span style={{ fontSize: TYPE.xs, fontWeight: 600, color: "var(--foreground)" }}>{str(o.label)}</span>
                {recommended ? <RecommendedBadge /> : null}
              </div>
              {o.description != null && (
                <div style={{ fontSize: TYPE.caption, color: "var(--muted-foreground)", marginTop: 3, lineHeight: 1.45 }}>
                  <GenUiText text={str(o.description)} />
                </div>
              )}
              {o.badge != null && (
                <div style={{ marginTop: 5 }}>
                  <Badge tone="primary" size="xs">{str(o.badge)}</Badge>
                </div>
              )}
            </button>
          );
        })}
      </div>
      {!locked && (multi || canDecline) && (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          {multi && (
            <Button size="sm" onClick={() => submit(picked)} disabled={!picked.length}>
              Confirm selection
            </Button>
          )}
          {canDecline && <NotNowButton onClick={decline} />}
        </div>
      )}
      {multi && inert && (
        <Button size="sm" disabled className="mt-3">
          Confirm selection
        </Button>
      )}
      {declined && <DeclinedNote className="mt-3" />}
      {submitted && (
        <div role="status" style={{ display: "flex", alignItems: "center", gap: 8, marginTop: 12 }}>
          <Badge tone="success" icon="Check">{PICKER_SENT}</Badge>
          <span style={{ fontSize: TYPE.caption, color: "var(--muted-foreground)" }}>{PICKER_SENT_NOTE}</span>
        </div>
      )}
      {inert && (
        <div style={{ marginTop: 12, fontSize: TYPE.caption, color: "var(--muted-foreground)" }}>{PICKER_INERT_NOTE}</div>
      )}
      </TemplateBody>
      <style>{`@keyframes ccFadeUp{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}`}</style>
    </div>
  );
}

// ── The Projects chat's views (WS-27bm S4) ────────────────────────────────────
//
// Five templates the Projects assistant draws from its own reads
// (`skill_projects/views.py`, `forms.py`). Same rules as the rest of the
// file: tokens only, CSS motion only, an unknown or missing field renders
// as nothing. A row with an `id` is a plain link into the app (`?task=`),
// which is the same door the tool cards use.

const CELL: React.CSSProperties = { fontSize: TYPE.xs, color: "var(--foreground)" };
const MUTED: React.CSSProperties = { fontSize: TYPE.caption, color: "var(--muted-foreground)" };
/** The frame of a chat template: the radius and the padding of the
 *  generative-UI `card` (`rounded-lg p-3`), so the two read as one kind. */
const CARD_BOX: React.CSSProperties = {
  borderRadius: "var(--radius)", border: "1px solid var(--border)", background: "var(--card)", padding: 12,
};

/**
 * The templates that draw their own title row as the chat card's one header
 * (owner report, 2026-10-13). In the transcript the roll-up drew its own
 * frame and title round a template, and the template drew its title again
 * inside: two titles and a card in a card. Each of these draws
 * {@link TemplateHead} instead, which is the card's `RollupHeader` inside
 * a fold and the template's own row anywhere else. `MessageBubble` passes
 * `header="own"` for them (`genUiRootOwnsHead`).
 * Fence: `src/lib/chatCardConformance.test.ts`.
 */
export const OWN_HEAD_TEMPLATES: ReadonlySet<string> = new Set([
  "timeline", "taskBoard", "dataGrid", "reportCard", "planCard", "optionPicker",
  // The follow-up of #945: every other template that drew a title of its own.
  "weatherCard", "statDashboard", "sparkTrend", "comparison", "progressTracker",
  "recipeCard", "flightStatus", "trainStatus", "formCard", "barChart", "chart",
  // A report the agent makes (2026-10-16).
  "report",
  // A reminder that a tap opened (WS-66 RM-4).
  "reminderCard",
  // The hello (WS-BUD BUD-1) draws no head at all: the chat's title says Welcome.
  // It is here so the frame adds no generic "Card" header over its chips.
  "buddyHello",
]);

/**
 * A template's title row. Inside a folding chat card it is the card's one
 * header and toggle (`CollapsibleCardHeader`, with the template's icon in
 * the icon slot). Anywhere else (the side panel, a nested table) it draws
 * the row the template always drew. With no title, a chat card still gets
 * the toggle while it folds, and draws nothing while it is open.
 */
/** The title row of a template. A Studio card list (STU-LOOK-2c) draws it too, so it matches its table. */
export function TemplateHead({ icon, title, href = null, rich = false, aside, end, actions, foldOnly = false, gap = 8 }: {
  icon: string;
  /** The title's words, or null for a template with no title. */
  title: string | null;
  /** Where the title links to, in the app. */
  href?: string | null;
  /** The title is generative-UI text: Markdown and «names» outside a fold. */
  rich?: boolean;
  /** Plain words after the title. Never a link or a control. */
  aside?: string;
  /** A mark at the row's end, such as a status badge. It draws BESIDE the
   *  toggle, never inside it, and it is never a control. */
  end?: React.ReactNode;
  /** The card's own controls, such as "Open" and "PDF". They draw BESIDE the
   *  toggle, never inside it, as the Email cards' `CardHead` draws them. The
   *  title gives way first: it cuts to one line, with its words as a tip. */
  actions?: React.ReactNode;
  /** Draw only inside a chat card. A template whose own body names it (the
   *  weather card's place) draws no title row anywhere else. */
  foldOnly?: boolean;
  gap?: number;
}) {
  const fold = useCardFold();
  if (fold) {
    // ⚠️ The header is the fold's trigger, a `<button>`. A link inside it
    // was invalid HTML, and one click followed the link AND folded the card
    // (review of #945, P2). So the title is plain words, and the link is
    // its own control beside the header, as `ToolCardShell` puts its X.
    return (
      <div className="flex min-w-0 items-center gap-1.5">
        <div className="min-w-0 flex-1">
          <CollapsibleCardHeader
            lead={<TIcon name={icon} size={14} color="var(--primary)" className="glass:stroke-current" />}
            title={title === null ? undefined : plainTitle(title)}
            quiet={title === null}
            aside={aside}
            className="text-sm"
            titleClassName="font-semibold text-foreground glass:text-subhead"
          />
        </div>
        {end != null && <div data-template-end="" className="flex shrink-0 items-center">{end}</div>}
        {actions != null && <div data-template-actions="" className="flex shrink-0 items-center gap-1">{actions}</div>}
        {href && (
          <a href={href} data-template-open="" aria-label={`Open ${title === null ? "it" : plainTitle(title)}`}
            title="Open" className="cc-control flex shrink-0 rounded p-1 text-muted-foreground hover:text-foreground">
            <Icon name="ExternalLink" size={13} />
          </a>
        )}
      </div>
    );
  }
  if (title === null || foldOnly) return null;
  const words = rich ? <GenUiText text={title} /> : title;
  return (
    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, marginBottom: gap }}>
      <div style={{ display: "flex", alignItems: "center", gap: 8, minWidth: 0 }}>
        <TIcon name={icon} size={15} color="var(--primary)" />
        <span title={actions != null ? plainTitle(title) : undefined} style={{ fontSize: TYPE.sm, fontWeight: 600, color: "var(--foreground)",
          ...(actions != null ? { minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" as const } : {}) }}>
          <TitleLink href={href}>{words}</TitleLink>
        </span>
      </div>
      {(aside != null || end != null || actions != null) && (
        <div style={{ display: "flex", alignItems: "center", gap: 8, flexShrink: 0 }}>
          {aside != null && <span style={MUTED}>{aside}</span>}
          {end}
          {actions != null && <div data-template-actions="" className="flex items-center gap-1">{actions}</div>}
        </div>
      )}
    </div>
  );
}

/** The part of a template under its title: the fold's body in a chat card. */
function TemplateBody({ children }: { children: React.ReactNode }) {
  const fold = useCardFold();
  if (!fold) return <>{children}</>;
  return <CollapsibleCardBody className="pt-2">{children}</CollapsibleCardBody>;
}

/** The app link for a row that carries a task id, or null. Exported for its test. */
export function taskHref(id: unknown, base = "/projects?task="): string | null {
  const s = str(id);
  return /^[0-9a-f-]{36}$/i.test(s) ? `${base}${encodeURIComponent(s)}` : null;
}

function TitleLink({ href, children }: { href: string | null; children: React.ReactNode }) {
  return href
    ? <a href={href} style={{ color: "var(--foreground)", textDecoration: "none" }}>{children}</a>
    : <>{children}</>;
}

/** The dot of a report's milestone, by its state (`make_document`'s states). */
const MILESTONE_TONE: Record<string, string> = {
  done: "var(--success)",
  current: "var(--info)",
  late: "var(--destructive)",
  blocked: "var(--warning)",
};

function Timeline({ data }: { data: Data }) {
  const rows = arr(data.rows).map((r) => (r ?? {}) as Data);
  const tone = (type: string): string =>
    // A category, so the categorical ramp: never `--primary`, which is the
    // member's accent and means "selected", nor `--warning`, which means
    // caution (visual review, 2026-09-23).
    type === "comment" ? "var(--cat-1)"
      : type === "field_change" ? "var(--cat-3)"
        : type === "merge" || type === "attachment" ? "var(--cat-5)"
          // A report's milestone carries a STATE, and a state is a status:
          // its hue is information, so a semantic tone (AGENTS.md rule 7).
          : MILESTONE_TONE[type] ?? "var(--border)";
  return (
    <div className={`${G_FRAME} ${T_INDIGO}`} style={CARD_BOX}>
      <TemplateHead icon="history" title={str(data.title, "Timeline")} href={taskHref(data.taskId)}
        aside={data.total != null ? `${rows.length} of ${num(data.total)}` : undefined} />
      <TemplateBody>
      {rows.length === 0 && <div style={MUTED}>Nothing has happened here yet.</div>}
      {/* The scroll box and the line are two boxes. The dots sit 20px left of
          each row, over the line. On one box with overflowY the scroll clip
          cut every dot in half (S8 visual review); the outer box now holds the
          scroll, and the line sits inside it with room for the dots. */}
      <div data-timeline-scroll style={{ maxHeight: 420, overflowY: "auto" }}>
      <div style={{ borderLeft: "2px solid var(--secondary)", marginLeft: 6, paddingLeft: 14 }}>
        {rows.map((r, i) => {
          const type = str(r.type);
          return (
            <div key={str(r.id) || i} style={{ position: "relative", padding: "6px 0",
              animation: `ccFadeUp .3s ease ${Math.min(i, 20) * 0.03}s both` }}>
              <span style={{ position: "absolute", left: -20, top: 11, width: 10, height: 10,
                borderRadius: "50%", background: tone(type) }} />
              <div style={{ display: "flex", gap: 8, alignItems: "baseline", flexWrap: "wrap" }}>
                <span style={{ ...CELL, fontWeight: 600 }}>{str(r.actor, "someone")}</span>
                <span style={MUTED}>{type.replace(/_/g, " ")}</span>
                <span style={{ ...MUTED, marginLeft: "auto", fontVariantNumeric: "tabular-nums" }}>
                  {formatCardDate(str(r.at))}
                </span>
              </div>
              {r.body != null && str(r.body) !== "" && (
                <div style={{ ...CELL, whiteSpace: "pre-wrap", marginTop: 2 }}>
                  {/* A report's detail is plain text: no Markdown, so no link and no image. */}
                  {data.plain === true ? str(r.body) : <GenUiText text={str(r.body)} />}
                </div>
              )}
              {r.field != null && (
                <div style={{ ...CELL, marginTop: 2 }}>
                  <span style={MUTED}>{fieldSpec(str(r.field)).label}: </span>
                  <span style={{ textDecoration: "line-through", color: "var(--muted-foreground)" }}>{str(r.before, "—")}</span>
                  <span style={MUTED}> → </span>
                  <span>{str(r.after, "—")}</span>
                </div>
              )}
              {r.via != null && <div style={MUTED}>via {str(r.via)}</div>}
            </div>
          );
        })}
      </div>
      </div>
      </TemplateBody>
      <style>{`@keyframes ccFadeUp{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}`}</style>
    </div>
  );
}

function TaskChip({ t }: { t: Data }) {
  const href = taskHref(t.id);
  // D78 (H-173): THE priority chip, the level the Projects card draws, from
  // the one client rule. Low Priority earns no chip there, so none here.
  const level = taskCell({
    importance: typeof t.importance === "number" ? t.importance : null,
    leveraged: t.leveraged === true,
    due_at: typeof t.due_at === "string" ? t.due_at : typeof t.due === "string" ? t.due : null,
  });
  const people = arr(t.assignees).map((a) => str(a)).filter(Boolean);
  const chip = level !== "low-priority";
  const due = t.due != null && str(t.due) !== "";
  // The title has the card's whole width (follow-up of #716 and #735). Beside
  // the priority chip in a 180px lane it kept about 60px, and a long title
  // wrapped one word per line. The chip now sits in the facts row under it,
  // with the assignees as person chips and the due date.
  const body = (
    <div data-board-card="" className={G_BLOCK} style={{ borderRadius: 10, border: "1px solid var(--border)", background: "var(--secondary)",
      padding: "6px 8px", marginBottom: 6, opacity: t.done ? 0.6 : 1 }}>
      <div style={{ ...CELL, overflowWrap: "anywhere" }}>
        {t.number != null && <span style={{ ...MUTED, marginRight: 4 }}>#{str(t.number)}</span>}
        <span style={{ textDecoration: t.done ? "line-through" : "none" }}>{str(t.title)}</span>
      </div>
      {/* A report's board card: one muted line under the title. */}
      {str(t.meta) !== "" && <div style={{ ...MUTED, marginTop: 2, overflowWrap: "anywhere" }}>{str(t.meta)}</div>}
      {(chip || people.length > 0 || due) && (
        <div style={{ ...MUTED, display: "flex", gap: 4, marginTop: 4, flexWrap: "wrap", alignItems: "center" }}>
          {chip && <PriorityChip chip={priorityChip(level)} />}
          {people.map((p, i) => <PersonChip key={i} text={p} />)}
          {due && <span>due {formatCardDate(str(t.due))}</span>}
        </div>
      )}
    </div>
  );
  return href ? <a href={href} style={{ textDecoration: "none", display: "block" }}>{body}</a> : body;
}

function TaskBoard({ data }: { data: Data }) {
  const columns = arr(data.columns).map((c) => (c ?? {}) as Data);
  // A cue while lanes sit off to the right (`lib/scrollCue.ts`). In the rail
  // the third lane was cut at the edge with nothing to say it scrolls.
  const stripRef = useRef<HTMLDivElement>(null);
  const [more, setMore] = useState(false);
  useEffect(() => {
    const el = stripRef.current;
    if (!el) return;
    const check = () => setMore(hasMoreToTheRight(el.scrollWidth, el.clientWidth, el.scrollLeft));
    check();
    el.addEventListener("scroll", check, { passive: true });
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(check);
    observer?.observe(el);
    return () => {
      el.removeEventListener("scroll", check);
      observer?.disconnect();
    };
  }, [columns.length]);
  return (
    <div className={`${G_FRAME} ${T_PURPLE}`} style={CARD_BOX}>
      <TemplateHead icon="kanban" title={str(data.title, "Board")} gap={10}
        aside={data.total != null ? `${num(data.total)} tasks` : undefined} />
      <TemplateBody>
      <div ref={stripRef} style={{ display: "flex", gap: 10, overflowX: "auto", paddingBottom: 4 }}>
        {columns.map((c, i) => {
          const tasks = arr(c.tasks).map((t) => (t ?? {}) as Data);
          // A column may say its true count (`total`), as a report's does.
          // The header shows it, and the cards it does not draw are named.
          const total = Math.max(tasks.length, num(c.total, tasks.length));
          return (
            <div key={str(c.id) || i} style={{ minWidth: 180, flex: "0 0 180px" }}>
              <div style={{ ...MUTED, fontWeight: 600, textTransform: "uppercase", letterSpacing: 0.4,
                marginBottom: 6, display: "flex", justifyContent: "space-between" }}>
                <span>{str(c.name)}</span><span>{total}</span>
              </div>
              {tasks.map((t, k) => <TaskChip key={str(t.id) || k} t={t} />)}
              {total > tasks.length && <div data-board-more="" style={MUTED}>+{total - tasks.length} more</div>}
            </div>
          );
        })}
      </div>
      {more && (
        <div style={{ ...MUTED, display: "flex", justifyContent: "flex-end", alignItems: "center", gap: 4, marginTop: 4 }}>
          More lanes to the right <TIcon name="arrow-right" size={12} color="var(--muted-foreground)" />
        </div>
      )}
      </TemplateBody>
    </div>
  );
}

/**
 * A date cell (`2026-09-30`, or a date and a time) never wraps (WS-27bm S9).
 * In the 26rem rail the column was narrow enough that the browser broke the
 * date at a hyphen, and "2026-09-" sat above "30". Exported for its test.
 */
export function isDateCell(cell: unknown): boolean {
  return /^\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?)?$/.test(str(cell).trim());
}

/**
 * A person as a chip, through the one value renderer (`ValueElement`). It
 * owns the `agent:` rule and `personOf`, so the board, the grid and a card
 * draw a person the same way (review round 1, AGENTS.md rule 4).
 */
function PersonChip({ text }: { text: string }) {
  return <ValueElement item={{ text, named: true }} kind="person" />;
}

/**
 * One cell, drawn by its kind (`lib/dataGridLayout.ts` rule 1). A status
 * draws here, because its colour can come from a hidden category cell. Every
 * other kind draws through `ValueElement`, the one value renderer.
 */
function GridCell({ kind, cell, category }: { kind: CellKind; cell: unknown; category?: unknown }) {
  if (isEmptyCell(cell)) {
    return <span style={{ color: "var(--muted-foreground)" }}>{kind === "text" ? cellText(cell) : ""}</span>;
  }
  const text = cellText(cell).trim();
  if (kind === "status") {
    return (
      <EntityPill fit kind="status" label={text}
        accent={statusAccent({ category: category == null ? undefined : cellText(category), name: text })} />
    );
  }
  if (kind === "tag" || kind === "person") {
    return (
      <span style={{ display: "inline-flex", flexWrap: "wrap", gap: 4, maxWidth: "100%" }}>
        {splitMany(cell).map((v, i) => <ValueElement key={i} item={{ text: v, named: true }} kind={kind} />)}
      </span>
    );
  }
  if (kind === "text") return <>{text}</>;
  return <ValueElement item={{ text, named: true }} kind={kind} />;
}

/** The kinds whose cell never wraps: a short value or one chip. */
const NOWRAP: ReadonlySet<CellKind> = new Set(["status", "category", "date"]);

/** The root font size in px, so the stack threshold follows the density. */
function rootRemPx(): number {
  if (typeof window === "undefined") return 16;
  const px = parseFloat(window.getComputedStyle(document.documentElement).fontSize);
  return Number.isFinite(px) && px > 0 ? px : 16;
}

const useIsoLayoutEffect = typeof window === "undefined" ? useEffect : useLayoutEffect;

/**
 * The touch height of the cell edit button, in the floor view of a Studio app
 * only (STU-D23a-2, `lib/floorContext.ts`). A chat card and every other grid
 * draw the button with the classes it always had, also on a phone.
 */
export const CELL_EDIT_FLOOR = " pointer-coarse:min-h-10";

/**
 * The cell editing of a Studio Table (STU-D2b). A grid with no `edit` draws as
 * it always did. `components/studio/StudioTable.tsx` supplies one, and the
 * store behind it is `lib/studio/inlineEdit.ts`. A row with no `id` never edits.
 */
export interface GridEdit {
  /** Can the cells of column `index` edit? */
  can(index: number): boolean;
  /** The editor that replaces the cell, or null to draw the cell with an edit button. */
  editor(rowId: string, index: number): React.ReactNode | null;
  /** The member asked to edit this cell. */
  open(rowId: string, index: number): void;
  /** Is a save of this cell in flight? */
  pending(rowId: string, index: number): boolean;
}

/**
 * The end of a row of a Studio Table (STU task 4849): the row action buttons. A grid with no
 * `rowEnd` draws as it always did. `label` names the column for a screen reader.
 */
export interface GridRowEnd {
  label: string;
  /** The controls of the row, or null to draw nothing. */
  render(rowId: string): React.ReactNode | null;
}

/**
 * The row selection of a Studio Table with a bulk bar (STU-LY-2b). A grid with no `select`
 * draws as it always did. A row with no `id` takes no checkbox. The "Filter rows" box hides rows
 * and keeps their ticks, so `bar` gets the ids that the rows show now and can count the hidden ones.
 */
export interface GridSelect {
  selected(rowId: string): boolean;
  toggle(rowId: string): void;
  /** No tick may change now, because a run is in flight. */
  disabled?: boolean;
  /** The words of the checkbox of a row. */
  label(rowId: string): string;
  /** The part above the rows. */
  bar(shown: ReadonlySet<string>): React.ReactNode;
}

/**
 * The `dataGrid` template. It draws a table where the box is wide enough,
 * and stacked rows where it is not (`lib/dataGridLayout.ts`). `layout` fixes
 * one of the two, for a test. The data may also carry `kinds`, one card kind
 * per column (`task_dataset` sends them). Without them, each column takes
 * the kind of its card label.
 */
/**
 * The row of a grid whose item is open beside it (STU-LY-6c, the list of a queue). The grid marks that
 * row. `null`, the default, marks no row, so every other grid draws as it did.
 */
export const GridCurrentRow = createContext<string | null>(null);

/** The mark of the current row: a tint and a bar at its start, so colour is not the one sign. */
const CURRENT_ROW = {
  background: "color-mix(in srgb, var(--primary) 10%, transparent)",
  boxShadow: "inset 3px 0 0 var(--primary)",
} as const;

export function DataGrid({ data, layout, edit, nested, rowEnd, select }: { data: Data; layout?: GridLayout; edit?: GridEdit; nested?: boolean; rowEnd?: GridRowEnd; select?: GridSelect }) {
  const kinds = Array.isArray(data.kinds)
    ? data.kinds.map((k) => (typeof k === "string" ? k : undefined))
    : undefined;
  const rows = arr(data.rows).map((r) => (r ?? {}) as Data);
  // A cell past the last label gets a "Column N" label, and never drops.
  const labels = gridLabels(arr(data.columns).map((c) => str(c)), rows);
  const { shown, categoryAt, primaryAt } = gridColumns(labels, kinds);
  const base = str(data.openBase, "/projects?task=");
  const currentId = useContext(GridCurrentRow);
  const isCurrent = (r: Data) => currentId !== null && str(r.id) === currentId;
  const [sort, setSort] = useState<{ col: number; dir: 1 | -1 } | null>(null);
  // `data.sortable: false` draws no header that sorts the rows in the browser. The list of a queue keeps
  // the order of its read, so Previous and Next of the item follow the list (STU-LY-6b).
  const sortable = data.sortable !== false;
  // A Studio table (`data.filterable`) shows a box that keeps the rows whose
  // cells hold the typed words (STU-D2a). Other grids draw as they did.
  const filterable = data.filterable === true;
  const [filter, setFilter] = useState("");
  const query = filterable ? filter.trim().toLowerCase() : "";
  const kept = query
    ? rows.filter((r) => arr(r.cells).some((c) => cellText(c).toLowerCase().includes(query)))
    : rows;
  const boxRef = useRef<HTMLDivElement>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  const [more, setMore] = useState(false);
  const floor = useFloor();
  const mode = layout ?? gridLayout(width, shown, rootRemPx());
  useIsoLayoutEffect(() => {
    const el = boxRef.current;
    if (!el || layout) return;
    const measure = () => setWidth(el.clientWidth);
    measure();
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(measure);
    observer?.observe(el);
    return () => observer?.disconnect();
  }, [layout]);
  // The cue while columns sit off to the right (`lib/scrollCue.ts`): a
  // column is never cut at the edge with nothing to say the table scrolls.
  useEffect(() => {
    const el = scrollRef.current;
    if (!el || mode !== "table") return;
    const check = () => setMore(hasMoreToTheRight(el.scrollWidth, el.clientWidth, el.scrollLeft));
    check();
    el.addEventListener("scroll", check, { passive: true });
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(check);
    observer?.observe(el);
    return () => {
      el.removeEventListener("scroll", check);
      observer?.disconnect();
    };
  }, [mode, kept.length]);
  const sorted = sort && sortable
    ? [...kept].sort((a, b) => {
      const av = arr(a.cells)[sort.col];
      const bv = arr(b.cells)[sort.col];
      const an = typeof av === "number" ? av : parseFloat(cellText(av));
      const bn = typeof bv === "number" ? bv : parseFloat(cellText(bv));
      if (Number.isFinite(an) && Number.isFinite(bn)) return (an - bn) * sort.dir;
      return cellText(av).localeCompare(cellText(bv)) * sort.dir;
    })
    : kept;
  // A cell that edits shows its editor, or a button that opens it (STU-D2b). In the floor view
  // of a Studio app the button takes the touch height (STU-D23a-2). Elsewhere its classes stay.
  const cellEditClass = `min-h-5 w-full min-w-8 cursor-text text-left${floor ? CELL_EDIT_FLOOR : ""}`;
  const withEdit = (r: Data, c: GridColumn, plain: React.ReactNode): React.ReactNode => {
    const id = str(r.id);
    if (!edit || !id || !edit.can(c.index)) return plain;
    const editor = edit.editor(id, c.index);
    if (editor !== null) return editor;
    const busy = edit.pending(id, c.index);
    return (
      <Button type="button" variant="text" size="none" radius="keep" layout="block" data-cell-edit=""
        aria-label={`Edit ${c.label}`} aria-busy={busy || undefined} disabled={busy}
        onClick={() => edit.open(id, c.index)} style={{ color: "inherit" }}
        className={cellEditClass}>
        {isEmptyCell(arr(r.cells)[c.index]) ? <span style={{ color: "var(--muted-foreground)" }}>—</span> : plain}
        {/* A quiet pencil says the cell edits. It needs no hover, so touch sees it too. */}
        <span data-edit-mark="" aria-hidden="true"
          style={{ display: "inline-block", marginLeft: 4, verticalAlign: "middle", opacity: 0.45 }}>
          <Icon name="Pencil" size={10} />
        </span>
      </Button>
    );
  };
  const cellOf = (r: Data, c: GridColumn) => withEdit(r, c, (
    <GridCell kind={c.kind} cell={arr(r.cells)[c.index]}
      category={categoryAt >= 0 ? arr(r.cells)[categoryAt] : undefined} />
  ));
  const titleOf = (r: Data) => {
    // An empty `openBase` means "no link": a Studio record id is a UUID, and `base + id` would be a bad relative link.
    const href = base ? taskHref(r.id, base) : null;
    // The title draws by its column's kind: a groups table by stage puts the
    // stage first, and it reads as its label, never the key (review round 1).
    const kind = shown.find((c) => c.index === primaryAt)?.kind ?? "text";
    const cell = <GridCell kind={kind} cell={arr(r.cells)[primaryAt]}
      category={categoryAt >= 0 ? arr(r.cells)[categoryAt] : undefined} />;
    const plain = href ? <a href={href} style={{ color: "var(--primary)", textDecoration: "none" }}>{cell}</a> : cell;
    const primary = shown.find((c) => c.index === primaryAt);
    return primary ? withEdit(r, primary, plain) : plain;
  };
  const lead = shown.find((c) => c.role === "lead");
  // STU-LY-2b: the tick of one row. It sits outside the title link and the cell edit button, so a
  // press selects only. On touch the label is a target of 44 px.
  const tick = (r: Data) => {
    const id = str(r.id);
    if (!select || !id) return null;
    return (
      <label data-row-select="" className="inline-flex cursor-pointer items-center justify-center pointer-coarse:min-h-11 pointer-coarse:min-w-11">
        <Checkbox checked={select.selected(id)} disabled={select.disabled}
          onChange={() => select.toggle(id)} aria-label={select.label(id)} />
      </label>
    );
  };
  const extraCols = (rowEnd ? 1 : 0) + (select ? 1 : 0);
  return (
    <div ref={boxRef} data-grid-layout={mode} className={`${nested ? G_NESTED : G_FRAME} ${T_BLUE}`} style={CARD_BOX}>
      <TemplateHead icon="table-2" title={data.title != null ? str(data.title) : null} />
      <TemplateBody>
      {filterable && (
        <div style={{ marginBottom: 6 }}>
          <Input inputSize="sm" icon="Search" value={filter} placeholder="Filter rows"
            aria-label="Filter rows" onChange={(e) => setFilter(e.target.value)} />
        </div>
      )}
      {select ? select.bar(new Set(kept.map((r) => str(r.id)).filter(Boolean))) : null}
      {mode === "stacked" ? (
        <div style={{ maxHeight: 420, overflowY: "auto" }}>
          {kept.map((r, i) => {
            const facts = shown.filter((c) => c.role === "secondary" && !isEmptyCell(arr(r.cells)[c.index]));
            const body = (
              <>
                <div style={{ ...CELL, overflowWrap: "anywhere" }}>
                  {lead && <span style={{ ...MUTED, marginRight: 4 }}>{cellText(arr(r.cells)[lead.index])}</span>}
                  {titleOf(r)}
                </div>
                {facts.length > 0 && (
                  <div style={{ ...CELL, display: "flex", flexWrap: "wrap", alignItems: "center", gap: "4px 10px", marginTop: 3 }}>
                    {facts.map((c) => (
                      c.kind === "text" || c.kind === "date" ? (
                        <span key={c.index} data-grid-fact="" style={{ overflowWrap: "anywhere" }}>
                          <span style={MUTED}>{c.label} </span>{cellOf(r, c)}
                        </span>
                      ) : (
                        <span key={c.index} title={c.label} style={{ display: "inline-flex", maxWidth: "100%" }}>
                          {cellOf(r, c)}
                        </span>
                      )
                    ))}
                  </div>
                )}
                {rowEnd && str(r.id) ? (
                  <div data-row-end="" style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 4 }}>
                    {rowEnd.render(str(r.id))}
                  </div>
                ) : null}
              </>
            );
            return (
              <div key={str(r.id) || i} data-grid-row="" aria-current={isCurrent(r) ? "true" : undefined}
                style={{ padding: "6px 0", borderBottom: i < kept.length - 1 ? "1px solid var(--border)" : "none",
                  ...(isCurrent(r) ? { ...CURRENT_ROW, paddingLeft: 8 } : {}),
                  ...(select ? { display: "flex", gap: 8, alignItems: "flex-start" } : {}) }}>
                {select ? <>{tick(r)}<div style={{ flex: 1, minWidth: 0 }}>{body}</div></> : body}
              </div>
            );
          })}
          {kept.length === 0 && <div style={{ ...MUTED, padding: 8 }}>{query ? "No rows match." : "No rows."}</div>}
        </div>
      ) : (
        <>
          <div ref={scrollRef} className="glass:rounded-[10px] glass:ring-1 glass:ring-border" style={{ overflowX: "auto", maxHeight: 420, overflowY: "auto" }}>
            <table style={{ width: "100%", borderCollapse: "collapse" }}>
              <thead>
                <tr>
                  {select && (
                    <th style={{ ...MUTED, width: 1, padding: "4px 6px", borderBottom: "1px solid var(--border)", position: "sticky",
                      top: 0, zIndex: 1, background: "var(--card)" }}>
                      <span className="sr-only">Select</span>
                    </th>
                  )}
                  {shown.map((c) => (
                    <th key={c.index} onClick={sortable ? () => setSort((s) =>
                      s && s.col === c.index ? { col: c.index, dir: s.dir === 1 ? -1 : 1 } : { col: c.index, dir: 1 }) : undefined}
                      style={{ ...MUTED, textAlign: "left", padding: "4px 6px", cursor: sortable ? "pointer" : "default",
                        borderBottom: "1px solid var(--border)", position: "sticky", top: 0, zIndex: 1,
                        background: "var(--card)", userSelect: "none", whiteSpace: "nowrap" }}>
                      {c.label}{sort && sortable && sort.col === c.index ? (sort.dir === 1 ? " ↑" : " ↓") : ""}
                    </th>
                  ))}
                  {rowEnd && (
                    <th style={{ ...MUTED, padding: "4px 6px", borderBottom: "1px solid var(--border)", position: "sticky",
                      top: 0, zIndex: 1, background: "var(--card)" }}>
                      <span className="sr-only">{rowEnd.label}</span>
                    </th>
                  )}
                </tr>
              </thead>
              <tbody>
                {sorted.map((r, i) => (
                  <tr key={str(r.id) || i} aria-current={isCurrent(r) ? "true" : undefined}
                    style={{ borderBottom: "1px solid var(--border)", ...(isCurrent(r) ? CURRENT_ROW : {}) }}>
                    {select && (
                      <td data-row-select-cell="" style={{ ...CELL, padding: "5px 6px", verticalAlign: "top" }}>{tick(r)}</td>
                    )}
                    {shown.map((c) => {
                      const cell = arr(r.cells)[c.index];
                      const nowrap = c.role === "lead" || NOWRAP.has(c.kind) || isDateCell(cell);
                      return (
                        <td key={c.index} style={{ ...CELL, padding: "5px 6px", verticalAlign: "top",
                          ...(c.role === "primary" ? { minWidth: "10rem", overflowWrap: "anywhere" as const } : {}),
                          ...(nowrap ? { whiteSpace: "nowrap" as const } : {}) }}>
                          {c.role === "primary" ? titleOf(r) : cellOf(r, c)}
                        </td>
                      );
                    })}
                    {rowEnd && (
                      <td data-row-end="" style={{ ...CELL, padding: "5px 6px", verticalAlign: "top", whiteSpace: "nowrap", textAlign: "right" }}>
                        {str(r.id) ? rowEnd.render(str(r.id)) : null}
                      </td>
                    )}
                  </tr>
                ))}
                {sorted.length === 0 && (
                  <tr><td colSpan={Math.max(1, shown.length + extraCols)} style={{ ...MUTED, padding: 8 }}>{query ? "No rows match." : "No rows."}</td></tr>
                )}
              </tbody>
            </table>
          </div>
          {more && (
            <div data-grid-more="" style={{ ...MUTED, display: "flex", justifyContent: "flex-end", alignItems: "center", gap: 4, marginTop: 4 }}>
              More columns to the right <TIcon name="arrow-right" size={12} color="var(--muted-foreground)" />
            </div>
          )}
        </>
      )}
      </TemplateBody>
    </div>
  );
}

/** The pills of a `reportCard`: its `pills` strings, trimmed, empties dropped. Exported for its test. */
export function reportCardPills(data: Data): string[] {
  return arr(data.pills).map((p) => str(p).trim()).filter(Boolean);
}

/** The label over the pills of the day's brief (WS-62 CF-5). */
export const BRIEF_PILLS_LABEL = "Tap a line to act on it";

function ReportCard({ data, ctx }: { data: Data; ctx?: TemplateCtx }) {
  const stats = arr(data.stats);
  const tables = arr(data.tables).map((t) => (t ?? {}) as Data);
  // WS-62 CF-5: the day's brief draws as this card, with one pill for each
  // line. A tap sends the line as the member's next message, through the
  // same `onAction` every template button uses. The one pill component
  // (`SuggestionPills`) draws them, so the brief's pills and the starter
  // pills are one control. With no `onAction` (the side panel) they draw
  // and do nothing.
  const pills = reportCardPills(data);
  const note = str(data.note).trim();
  // In a chat card the report is ONE card: its title row is the card's
  // header, and the tiles and the tables are its body (owner report,
  // 2026-10-13). Elsewhere it is the column it always was.
  const fold = useCardFold();
  return (
    <div className={fold ? `${G_FRAME} ${T_INDIGO}` : undefined} style={fold ? CARD_BOX : undefined} data-report-pills={pills.length > 0 ? "" : undefined}>
      {/* The one address builder of Reports (`projects_reports.md` §6.5 item 18). */}
      <TemplateHead icon="file-text" gap={10} title={str(data.title, "Report")} href={pills.length > 0 ? null : reportLink()}
        aside={data.period != null ? str(data.period) : undefined} />
      <TemplateBody>
      <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
      {/* WS-27bm S8: the saved report as a Markdown or PDF file. Drawn only
          when the card carries a real report id, and rendered again on the
          click, so the file is the Reports app's numbers of that moment. */}
      <ReportFileButtons reportId={data.reportId} />
      {stats.length > 0 && <StatDashboard data={{ stats }} />}
      {tables.map((t, i) => <DataGrid key={i} nested={fold != null} data={{ title: t.title, columns: t.columns, rows: t.rows, openBase: "" }} />)}
      {pills.length > 0 && (
        <SuggestionPills suggestions={pills} onPick={(line) => ctx?.onAction?.(line)} label={BRIEF_PILLS_LABEL} align="start" />
      )}
      {note ? <div className="text-xs text-muted-foreground"><GenUiText text={note} /></div> : null}
      </div>
      </TemplateBody>
    </div>
  );
}

/**
 * The plan card (WS-27bm S7d; redesigned read-first, owner 2026-10-18). The
 * title row is the chat card's one header, with a short title, because the
 * card waits on the member. The project's name is in the body's summary
 * line, where a click renames it. `PlanCardBody` draws the rest, and its
 * header comment lists the owner's nine changes. `@container` lets a row
 * be one line in a wide column and a small card in a narrow one.
 */
function PlanCard({ data, ctx }: { data: Data; ctx?: TemplateCtx }) {
  return (
    <div data-plan-card="" className={`@container min-w-0 ${ctx?.answered ? G_FRAME : G_FRAME_ASK} ${T_ORANGE}`} style={CARD_BOX}>
      <TemplateHead icon="list-todo" title="Plan" gap={8} />
      <TemplateBody>
        <PlanCardBody data={data} onAction={ctx?.onAction} answered={ctx?.answered ?? ""} onDecline={ctx?.onDecline} />
      </TemplateBody>
    </div>
  );
}

/**
 * A reminder that a tap opened in the chat (WS-66 RM-4,
 * `calendar_events_reminders.md` §5.7). The server writes it as the chat's
 * first row, under the first message. The chips are the one pill row of the
 * brief (`SuggestionPills`). Done, Not yet and Drop call the member's own
 * reminder routes at once, and Undo calls `/reopen` (D-CF-5). Later and Make
 * it a task send the member's words to the model through `onAction`. The
 * newest row comes from `lib/shell/reminderOpen.ts`, so a chip's answer
 * shows after a remount. With no `onAction` (the side panel) the card draws
 * read-only, with no chips.
 */
function ReminderCard({ data, ctx }: { data: Data; ctx?: TemplateCtx }) {
  const id = str(data.reminderId);
  const known = useKnownReminder(id);
  const state = known?.row.state ?? str(data.state);
  const resolution = known ? known.row.resolution : data.resolution == null ? null : str(data.resolution);
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState<string | null>(null);
  // The presets of "Later" read the member's SAVED zone, as the window of My
  // Day does, else the browser's (RX-7).
  const laterZone = snoozeZone(useMemberZone());
  // "Later" asks for a time first: three presets, then `/snooze` (RX-2).
  const [choosing, setChoosing] = useState(false);
  const acts = ctx?.onAction ? reminderActs({ state, resolution, via: known?.via }) : [];
  const link = str(data.link).trim();
  const closed = said ? "" : closedWords(state, resolution);
  const pickLater = async (words: string) => {
    if (busy) return;
    if (words === "Back") {
      setChoosing(false);
      return;
    }
    const zone = laterZone;
    const preset = laterPresets(Date.now(), zone).find((p) => p.label === words);
    if (!preset) return;
    setChoosing(false);
    setBusy(true);
    const got = await runReminderAct(id, "later", fetch, { fireAt: preset.time.iso, tz: zone });
    setBusy(false);
    setSaid(got.ok ? actResultWords("later", got.row, zone) : got.words);
  };
  const pick = async (words: string) => {
    const act = actOfWords(words);
    if (!act || busy) return;
    if (act === "later") {
      setChoosing(true);
      return;
    }
    const turn = actTurn(act);
    if (turn) {
      ctx?.onAction?.(turn);
      return;
    }
    setBusy(true);
    const got = await runReminderAct(id, act);
    setBusy(false);
    setSaid(got.ok ? actResultWords(act, got.row, str(data.zone) || null) : got.words);
  };
  const fold = useCardFold();
  return (
    <div className={fold ? `${G_FRAME} ${T_PINK}` : undefined} style={fold ? CARD_BOX : undefined} data-reminder-card="" aria-busy={busy || undefined}>
      <TemplateHead icon="bell" title={str(data.title, "Reminder") || "Reminder"} aside={str(data.when) || undefined} />
      <TemplateBody>
        <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
          {link ? <div className="text-xs text-muted-foreground" data-reminder-link="">{link}</div> : null}
          {closed ? <div className="text-xs text-muted-foreground" data-reminder-closed="">{closed}</div> : null}
          <div role="status" className="text-xs text-foreground" data-reminder-said="">{said ?? ""}</div>
          {acts.length > 0 && !choosing && (
            <SuggestionPills
              suggestions={acts.map((a) => REMINDER_CHIPS[a])}
              onPick={(words) => void pick(words)}
              label={chipsLabel(acts)}
              align="start"
              disabled={busy}
            />
          )}
          {acts.length > 0 && choosing && (
            <SuggestionPills
              suggestions={laterPresets(Date.now(), laterZone).map((p) => p.label).concat("Back")}
              onPick={(words) => void pickLater(words)}
              label="Remind me again"
              align="start"
              disabled={busy}
            />
          )}
        </div>
      </TemplateBody>
    </div>
  );
}

// ── The hello of a new member (WS-BUD BUD-1, D177) ──────────────────────────
//
// The server writes the row and its words (`routes/chat_brief.py`). This card
// draws the three chips under the text. A tap runs on the client
// (`lib/shell/buddyHello.ts`): the tour starts, the question goes out as the
// member's message, or the panel closes. With no `onAction` (the side panel)
// the card draws read-only, with no chips.

/** The words over the chips. */
const HELLO_CHIPS_LABEL = "Where to start";

/** The chips. Its own component, so only a card that can act asks for the router. */
function HelloChips({ chips, onAction }: { chips: Array<{ label: string; message: string }>; onAction: (text: string) => void }) {
  const router = useRouter();
  // One chip acts, and all three hold: a second tap would send the question
  // twice (the reminder chips, `ReminderCard`, hold the same way).
  const [busy, setBusy] = useState(false);
  return (
    <SuggestionPills
      suggestions={chips}
      onPick={(id) => {
        if (busy) return;
        setBusy(true);
        runHelloChip(id, onAction, (href) => router.push(href));
      }}
      disabled={busy}
      label={HELLO_CHIPS_LABEL}
      align="start"
    />
  );
}

function BuddyHello({ data, ctx }: { data: Data; ctx?: TemplateCtx }) {
  const chips = arr(data.chips)
    .map((c) => (c ?? {}) as Data)
    .map((c) => ({ label: str(c.label).trim(), message: str(c.id).trim() }))
    .filter((c) => c.label && c.message);
  return (
    <div data-buddy-hello="">
      {/* No header, icon or chevron: the chat's title already says Welcome. */}
      <TemplateBody>
        {ctx?.onAction && chips.length > 0 ? <HelloChips chips={chips} onAction={ctx.onAction} /> : null}
      </TemplateBody>
    </div>
  );
}

// ── A report the agent makes (owner directive, 2026-10-16) ──────────────────
//
// `make_report` writes a report as data and its PDF beside it. ONE component
// draws the data: `ReportView`. The chat card draws its short form, and the
// side panel, the file viewer and `/artifacts` draw it whole. Every visual
// draws through the template that already draws its kind, so a report adds
// no second chart, table or board. `lib/report.ts` reads the data and maps
// each visual. A field it cannot read draws nothing, never a blank view.

/** The note in place of a visual that no template draws. */
export const REPORT_VISUAL_MISSING = "This visual cannot show here.";

/** The tallest chart in a report card. The full view keeps the chart's own height. */
export const REPORT_CARD_CHART_MAX = 240;

/**
 * The note of what a cut left out, such as "+5 more rows". Every cut draws
 * one: a read says what it left out (owner rule, review of #1065).
 */
function MoreNote({ notes }: { notes: string[] }) {
  const words = notes.filter(Boolean);
  if (!words.length) return null;
  return (
    <p data-report-more="" className="text-muted-foreground" style={{ fontSize: TYPE.caption }}>
      {words.join(" · ")}
    </p>
  );
}

/** One visual, by the template that draws its kind, or the note. */
function ReportVisualBlock({ visual, minWidth, heading = "", card = false }: {
  visual: ReportVisual;
  minWidth?: string;
  /** The section's heading. A chart title that only repeats it draws once. */
  heading?: string;
  card?: boolean;
}) {
  const mapped = mapVisual(visual);
  if (!mapped) {
    return (
      <p role="note" data-report-visual-missing="" className="flex items-center gap-1.5 text-muted-foreground"
        style={{ fontSize: TYPE.caption }}>
        <Icon name="ImageOff" size={12} /> {REPORT_VISUAL_MISSING}
      </p>
    );
  }
  const drawn = (() => {
    switch (mapped.template) {
      case "chart": {
        // The chart's title draws as the report's own words, at the report's
        // size, never inside the picture: there it drew larger than the
        // heading above it. A title that repeats the heading draws once.
        const title = visual.title.trim();
        const caption = card ? title || heading.trim() : title !== heading.trim() ? title : "";
        return (
          <>
            {caption && <div data-report-chart-title="" className="mb-1 truncate text-xs font-medium text-foreground" title={caption}>{caption}</div>}
            <LiveChart spec={bareChartSpec(mapped.data)} label={title || heading}
              maxHeight={card ? REPORT_CARD_CHART_MAX : undefined} />
          </>
        );
      }
      case "statDashboard":
        return <StatDashboard data={mapped.data} />;
      case "dataGrid":
        return <DataGrid data={mapped.data} nested />;
      case "taskBoard":
        return <TaskBoard data={mapped.data} />;
      case "timeline":
        return <Timeline data={mapped.data} />;
    }
  })();
  // In a narrow chat column a chart drew as a thumbnail. With a least
  // width it keeps a readable size, and the column scrolls it sideways.
  if (minWidth) {
    return (
      <div data-report-visual={visual.kind} data-template={mapped.template} className="min-w-0">
        <div className="min-w-0 overflow-x-auto">
          <div style={{ minWidth }}>{drawn}</div>
        </div>
        <MoreNote notes={mapped.more} />
      </div>
    );
  }
  return (
    <div data-report-visual={visual.kind} data-template={mapped.template} className="min-w-0">
      {drawn}
      <MoreNote notes={mapped.more} />
    </div>
  );
}

/** A refusal this button words itself, as against a network fault's words. */
class PdfMissing extends Error {}

/**
 * "Download PDF": the companion file, through the one save seam
 * (`lib/export.ts`). It fetches first, so a PDF that is not there says so in
 * words instead of a failed browser download. A hook, so the chat card puts
 * the button in its header row and the words of a failure in its body.
 */
function usePdfDownload(url: string | null, name: string) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function run() {
    if (!url) return;
    setBusy(true);
    setError(null);
    try {
      const res = await fetch(url, { cache: "no-store" });
      if (!res.ok) throw new PdfMissing(res.status === 404
        ? "The PDF is not there yet. Try again in a moment."
        : "The PDF could not be downloaded. Try again.");
      saveBlob(await res.blob(), name);
    } catch (e) {
      setError(e instanceof PdfMissing ? e.message : "The PDF could not be downloaded. Try again.");
    } finally {
      setBusy(false);
    }
  }
  return { busy, error, run };
}

/** The words of a failed PDF download. */
function PdfError({ error }: { error: string | null }) {
  if (!error) return null;
  return <p role="alert" className="w-full text-destructive" style={{ fontSize: TYPE.caption }}>{error}</p>;
}

/** A small control in a dense card row: the Email cards' size (#945). */
const DENSE_ACT = "gap-0.5 px-1.5 py-0.5 text-[10px]";

/**
 * The chat card's two acts, in its header row. Each is an icon and a short
 * word. Where the card is narrow, the word gives way and the icon stays,
 * named for a screen reader.
 */
function ReportCardActions({ onOpen, pdf, pdfName }: {
  onOpen: (() => void) | null;
  pdf: ReturnType<typeof usePdfDownload> | null;
  pdfName: string;
}) {
  if (!onOpen && !pdf) return null;
  return (
    <>
      {onOpen && (
        <Button variant="secondary" size="none" className={DENSE_ACT} onClick={onOpen}
          aria-label="Open report" title="Open the report in full">
          <Icon name="PanelRight" size={10} /><span className="hidden @[17rem]:inline">Open</span>
        </Button>
      )}
      {pdf && (
        // Below 12rem the title needs the room. The PDF is then in the side
        // panel, which is what makes a chat column that narrow.
        <Button variant="secondary" size="none" className={DENSE_ACT} onClick={pdf.run} loading={pdf.busy}
          layout="hidden items-center justify-center @[12rem]:inline-flex"
          aria-label="Download PDF" title={`Download ${pdfName}`}>
          {!pdf.busy && <Icon name="FileDown" size={10} />}<span className="hidden @[17rem]:inline">PDF</span>
        </Button>
      )}
    </>
  );
}

/** Markdown-lite through the one chat renderer, with no raw HTML. */
function ReportText({ text }: { text: string }) {
  return (
    <div data-report-text="" className="min-w-0 leading-relaxed text-foreground" style={{ overflowWrap: "anywhere" }}>
      <MarkdownBody content={liteMarkdown(text)} fences textOnly />
    </div>
  );
}

function ReportSectionBlock({ section }: { section: Report["sections"][number] }) {
  return (
    <section data-report-section="" className="flex min-w-0 flex-col gap-2">
      {section.heading && <h3 className="text-sm font-semibold text-foreground">{section.heading}</h3>}
      {section.text && <ReportText text={section.text} />}
      {section.bullets.length > 0 && (
        <ul className="ml-5 list-outside list-disc space-y-1 text-foreground marker:text-muted-foreground">
          {section.bullets.map((b, i) => (
            <li key={i} style={{ overflowWrap: "anywhere" }}><MarkdownBody content={b} inline fences textOnly /></li>
          ))}
        </ul>
      )}
      <MoreNote notes={[moreNote(section.moreBullets, "bullet", "bullets")]} />
      {section.visual && <ReportVisualBlock visual={section.visual} heading={section.heading} />}
    </section>
  );
}

export interface ReportViewProps {
  report: Report;
  /** The companion PDF's address. Null or absent: no download. */
  pdfUrl?: string | null;
  /** `full` draws the whole report. `card` draws the chat card's short form,
   *  under the card's own header, which carries the title. */
  variant?: "full" | "card";
}

/**
 * THE report renderer. The chat card, the side panel, the file viewer and
 * `/artifacts` all draw a report through it, so the four cannot disagree.
 */
export function ReportView({ report, pdfUrl = null, variant = "full" }: ReportViewProps) {
  const card = variant === "card";
  // The card's header carries the title alone: in a narrow chat column an
  // aside there took the title's room. So the period is in the meta line.
  const meta = reportMeta(report, { period: true });
  const pdfName = report.pdf ? baseName(report.pdf) : "report.pdf";
  const pdf = usePdfDownload(pdfUrl, pdfName);
  // The full form's one act. The card's acts sit in its header row
  // (`ReportTemplate`), so the card form draws none here.
  const actions = !card && pdfUrl && (
    <div data-report-actions="" className="flex flex-wrap items-center gap-1.5">
      <Button variant="secondary" size="sm" icon="FileDown" loading={pdf.busy} onClick={pdf.run} title={`Download ${pdfName}`}>
        Download PDF
      </Button>
      <PdfError error={pdf.error} />
    </div>
  );
  // The KPI tiles are the stat template's tiles, in a grid by their count:
  // two or four to a row, never one alone at the end of a row.
  const tiles = report.kpis.length > 0 && (
    <div data-report-kpis="" className="@container min-w-0">
      <div className={kpiGridClass(report.kpis.length)}>
        {report.kpis.map((k, i) => <StatTile key={i} s={k as unknown as Data} dense={card} />)}
      </div>
      <MoreNote notes={[moreNote(report.more.kpis, "KPI", "KPIs")]} />
      <style>{`@keyframes ccFadeUp{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}`}</style>
    </div>
  );
  const moreSections = <MoreNote notes={[moreNote(report.more.sections, "section", "sections")]} />;

  if (card) {
    const leadSection = firstVisualSection(report);
    const lead = leadSection?.visual ?? null;
    const summary = clipWords(plainSummary(report.summary), REPORT_LIMITS.cardSummary);
    // Every section, by its heading or its place: never only the headed ones.
    const heads = sectionLabels(report);
    return (
      <div data-report-view="card" className="flex min-w-0 flex-col gap-2 text-xs">
        {(report.subtitle || meta.length > 0) && (
          <div className="min-w-0 text-muted-foreground">
            {report.subtitle && <div className="truncate text-foreground" title={report.subtitle}>{report.subtitle}</div>}
            {meta.length > 0 && <div className="truncate" title={meta.join(" · ")}>{meta.join(" · ")}</div>}
          </div>
        )}
        {tiles}
        {summary && (
          <p data-report-summary="" className="line-clamp-3 text-foreground" title={summary} style={{ overflowWrap: "anywhere" }}>
            {summary}
          </p>
        )}
        {lead && <ReportVisualBlock visual={lead} minWidth="18rem" heading={leadSection?.heading ?? ""} card />}
        {heads.length > 0 && (
          <div data-report-contents="">
            <div className="mb-1 font-medium text-muted-foreground">In this report</div>
            <ol className="flex flex-col gap-0.5">
              {heads.map((h, i) => (
                <li key={i} className="flex min-w-0 gap-2">
                  <span className="shrink-0 tabular-nums text-muted-foreground">{i + 1}</span>
                  <span className="min-w-0 truncate text-foreground" title={h}>{h}</span>
                </li>
              ))}
            </ol>
            {moreSections}
          </div>
        )}
      </div>
    );
  }

  return (
    <article data-report-view="full" className="mx-auto flex w-full min-w-0 max-w-4xl flex-col gap-5 text-sm">
      <header className="flex flex-wrap items-start justify-between gap-3 border-b border-border pb-3">
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <Icon name="FileChartColumn" size={18} className="shrink-0 text-primary" />
            <h2 className="min-w-0 text-base font-semibold text-foreground" style={{ overflowWrap: "anywhere" }}>
              {report.title}
            </h2>
          </div>
          {report.subtitle && <p className="mt-1 text-muted-foreground">{report.subtitle}</p>}
          {meta.length > 0 && <p className="mt-1 text-xs text-muted-foreground">{meta.join(" · ")}</p>}
        </div>
        {actions}
      </header>
      {tiles}
      {report.summary && (
        <section data-report-summary="" className="rounded-lg border border-border bg-muted/30 p-3">
          <h3 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Summary</h3>
          <ReportText text={report.summary} />
        </section>
      )}
      {report.sections.map((s, i) => <ReportSectionBlock key={i} section={s} />)}
      {moreSections}
      {report.sources.length > 0 && (
        <footer data-report-sources="" className="border-t border-border pt-3 text-xs text-muted-foreground">
          <h3 className="mb-1 font-semibold">Sources</h3>
          <ul className="flex flex-col gap-0.5">
            {report.sources.map((s, i) => <li key={i} style={{ overflowWrap: "anywhere" }}>{s}</li>)}
          </ul>
          <MoreNote notes={[moreNote(report.more.sources, "source", "sources")]} />
        </footer>
      )}
    </article>
  );
}

/**
 * The `report` template: the chat card of a report. Its title row is the
 * card's one header, and its body is `ReportView`'s short form. "Open
 * report" and the PDF come from the chat that hosts the card
 * (`ArtifactOpenContext`), because the card holds a path and no session.
 */
/**
 * The two acts of a report card: open the report by ITS path, and the
 * address of its PDF. Null for an act this chat cannot do. It opens through
 * the seam a file link in the reply uses (`openFileLink`), so the card and
 * the link open a file in the same place (`artifactOpenSurface`). Exported
 * for its test.
 */
export function reportCardActions(
  report: { path: string | null; pdf: string | null },
  openers: ArtifactOpeners | null,
  isMobile: boolean,
): { open: (() => void) | null; pdfUrl: string | null } {
  const path = report.path;
  const canOpen = Boolean(openers && path && (openers.openPanel || openers.openModal));
  return {
    open: canOpen && openers && path
      ? () => {
          // The file is this chat's, so a viewer always takes it. The page
          // navigation is the seam's last resort, and never runs here.
          openFileLink({ sessionId: openers.sessionId, path, name: baseName(path) }, openers, isMobile,
            (href) => window.location.assign(href));
        }
      : null,
    pdfUrl: openers && report.pdf ? workspaceFileUrl(openers.sessionId, report.pdf, { download: true }) : null,
  };
}

function ReportTemplate({ data }: { data: Data }) {
  const report = reportFrom(data);
  const { isMobile } = useViewMode();
  const { open, pdfUrl } = reportCardActions(report, useContext(ArtifactOpenContext), isMobile);
  const pdfName = report.pdf ? baseName(report.pdf) : "report.pdf";
  const pdf = usePdfDownload(pdfUrl, pdfName);
  // The card is its own size container: its acts drop their words, and its
  // tiles set their row, by the card's width and not the window's.
  return (
    <div data-report-card="" className={`@container min-w-0 ${G_FRAME} ${T_INDIGO}`} style={CARD_BOX}>
      <TemplateHead icon="file-chart-column" gap={10} title={report.title}
        actions={open || pdfUrl ? <ReportCardActions onOpen={open} pdf={pdfUrl ? pdf : null} pdfName={pdfName} /> : undefined} />
      <TemplateBody>
        <PdfError error={pdf.error} />
        <ReportView report={report} variant="card" />
      </TemplateBody>
    </div>
  );
}

/**
 * A chart template. In a chat card its title is the card's one header, so
 * the chart draws no title of its own: it drew it in the picture, under the
 * fold's header, and the title read twice. Anywhere else the chart draws as
 * before, its title in the picture (the WhatsApp bot draws the same one).
 */
function ChartCard({ spec }: { spec: Data }) {
  const fold = useCardFold();
  if (!fold) return <LiveChart spec={spec} />;
  const title = str(spec.title).trim();
  const subtitle = str(spec.subtitle).trim();
  const bare: Data = { ...spec, title: undefined, subtitle: undefined };
  return (
    <div className={`${G_FRAME} ${T_PURPLE}`} style={CARD_BOX}>
      <TemplateHead icon="chart-column" title={title || null} aside={subtitle || undefined} />
      <TemplateBody>
        <LiveChart spec={bare} bare />
      </TemplateBody>
    </div>
  );
}

// ── Registry ─────────────────────────────────────────────────────────────────

/** Interaction context threaded from the transcript/panel host: `onAction`
 *  sends a message back to the agent — via the blocking HITL resume when the
 *  spec carried a request_id, else as the user's next chat message. */
export interface TemplateCtx {
  onAction?: (message: string) => void;
  /** The answer a blocking card already got (`lib/askAnswers.ts`). A card
   *  that has one draws as sent and takes no click, after any remount. */
  answered?: string;
  /** "Not now" (`lib/declineAnswer.ts`): set only for a card that parks a
   *  run. A card with it draws the shared `NotNow` controls. */
  onDecline?: () => void;
}

export type TemplateRenderer = (data: Data, ctx?: TemplateCtx) => React.ReactElement;

export const TEMPLATE_REGISTRY: Record<string, TemplateRenderer> = {
  weatherCard: (data) => <WeatherCard data={data} />,
  statDashboard: (data) => <StatDashboard data={data} />,
  barChart: (data) => <ChartCard spec={barChartSpec(data)} />,
  sparkTrend: (data) => <SparkTrend data={data} />,
  comparison: (data) => <Comparison data={data} />,
  progressTracker: (data) => <ProgressTracker data={data} />,
  recipeCard: (data) => <RecipeCard data={data} />,
  flightStatus: (data) => <FlightStatus data={data} />,
  trainStatus: (data) => <TrainStatus data={data} />,
  formCard: (data, ctx) => <FormCard data={data} ctx={ctx} />,
  optionPicker: (data, ctx) => <OptionPicker data={data} ctx={ctx} />,
  timeline: (data) => <Timeline data={data} />,
  taskBoard: (data) => <TaskBoard data={data} />,
  dataGrid: (data) => <DataGrid data={data} />,
  reportCard: (data, ctx) => <ReportCard data={data} ctx={ctx} />,
  planCard: (data, ctx) => <PlanCard data={data} ctx={ctx} />,
  chart: (data) => <ChartCard spec={data} />,
  report: (data) => <ReportTemplate data={data} />,
  reminderCard: (data, ctx) => <ReminderCard data={data} ctx={ctx} />,
  buddyHello: (data, ctx) => <BuddyHello data={data} ctx={ctx} />,
};

/** Render a template node, or an inert fallback if the name is unknown. */
export function renderTemplate(
  name: string, data: unknown, ctx?: TemplateCtx,
): React.ReactElement {
  const renderer = TEMPLATE_REGISTRY[name];
  const safeData = (data && typeof data === "object" ? data : {}) as Data;
  if (!renderer) {
    // Not "unknown template: X". The member sees the words the data holds,
    // in the neutral fallback (`GenUIFallback.tsx`), or nothing.
    return <GenUIFallback node={{ type: name, props: safeData }} />;
  }
  return renderer(safeData, ctx);
}
