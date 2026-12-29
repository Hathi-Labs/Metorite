"use client";

/**
 * GenerativeUINode — a SAFE, declarative generative-UI renderer.
 *
 * Agents push a `generative_ui` CUSTOM AG-UI event carrying a component TREE
 * (data, never code) which renders as real UI inside chat. This is the
 * "generative UI over our AG-UI custom channel + renderer registry" approach
 * (see specs/chat_ui_agui_hitl_review_2026-07.md): we adopt the PATTERN that
 * Prefab/FastMCP-Apps embody, but over our own AG-UI transport — no MCP-Apps
 * host, no arbitrary HTML/JS.
 *
 * Four tiers of richness, all safe:
 *   • Tier 1 — the whitelisted primitives below (card/table/badge/…): inert data,
 *     no code path. The default and safest.
 *   • Tier 2 — `template` node: renders a pre-designed, animated React component
 *     from TEMPLATE_REGISTRY by NAME, supplying only data. Our design, every time.
 *   • Tier 3 — `html` node: agent-GENERATED HTML/CSS/JS, executed inside a
 *     locked-down opaque-origin iframe (SandboxedHtml). Unlimited/animated but
 *     fully isolated — no ambient authority, actions bridged via postMessage.
 *   • Tier 4 — `react` node: an agent-authored React COMPONENT, bundled
 *     server-side (SandboxedReact) and run in that same isolated frame. Real
 *     state/hooks/effects for immersive artifacts, same zero authority.
 * There is NO in-tree raw-markup injection: an unknown `type` renders its words
 * as plain text (`GenUIFallback`), and neither the `html` nor `react` tier's code ever touches
 * our DOM/origin.
 *
 * Interactivity: `button` nodes carry an `action` string; clicking one calls
 * onAction(action), which the chat wires to submit the action as a follow-up
 * (same contract as the ```choices``` MCQ block). Template buttons and sandboxed
 * [data-cc-action] elements use the SAME onAction contract. No client-side eval
 * of agent code in our context.
 */

import { createElement, useContext } from "react";
import dynamic from "next/dynamic";

import { EntityIndexContext } from "@/components/ChatEntityPill";
import FencedText from "@/components/FencedText";
import GenUiText from "@/components/GenUiText";
import { MarkdownBody } from "@/components/MarkdownMessage";
import SandboxedHtml from "@/components/SandboxedHtml";
import { EmptyState } from "@/components/EmptyState";
import Button from "@/components/ui/Button";
import { Skeleton } from "@/components/ui/Skeleton";
import { CollapsibleCardBody, CollapsibleCardHeader, useCardFold } from "@/components/ui/Collapsible";
import SandboxedReact from "@/components/SandboxedReact";
import { OWN_HEAD_TEMPLATES, renderTemplate } from "@/components/genUITemplates";
import GenUIFallback from "@/components/GenUIFallback";
import { isEmptyNode } from "@/lib/genUiFallback";
import { plainTitle } from "@/lib/fencedText";
import { tableCells, tableColumns, text } from "@/lib/genUiText";
import { resolveIcon } from "@/lib/icons";
import {
  actionDisabled, boundView, bindsSource, canRetryRead, gridData, parseAction, parseSource, pressAction, sourceKey,
  type BoundView, type Row, type StudioDataDoor,
} from "@/lib/studio/dataDoor";
import StudioTable from "@/components/studio/StudioTable";
import StudioBoard from "@/components/studio/StudioBoard";
import StudioChart from "@/components/studio/StudioChart";
import StudioGallery from "@/components/studio/StudioGallery";
import StudioStat from "@/components/studio/StudioStat";
import StudioFlowLoading from "@/components/studio/StudioFlowLoading";
import { isFlowNode, parseFlowSource } from "@/lib/studio/flowModel";
import { parseAggregate } from "@/lib/studio/aggregateModel";
import { StudioDataContext } from "@/lib/studio/dataContext";
import { TypedActionButton } from "@/lib/studio/TypedActionButton";
import { useCachedResource } from "@/lib/useCachedResource";
import { type AccentHue, accentForHue } from "@/lib/statusAccent";

// STU-D8: the Process flow draws on a Studio page only (it needs a door), so the graph code, with
// `@xyflow/react` and its style sheet, loads on that page alone and never rides in the chat bundle.
const StudioFlow = dynamic(() => import("@/components/studio/StudioFlow"), {
  ssr: false,
  loading: () => <StudioFlowLoading />,
});

// ─── Schema ────────────────────────────────────────────────────────────────

/** One node in the generative-UI tree. `type` MUST be a whitelisted kind. */
export interface GenUINode {
  type: string;
  props?: Record<string, unknown>;
  children?: GenUINode[];
}

/** The whitelisted component kinds. Extend deliberately — each is inert data.
 *  `GENUI_NODE_TYPES` in `write_artifact.py` is the copy the tool refuses
 *  against, and `test_genui_catalog_lockstep.py` fails when the two differ. */
const KNOWN_TYPES = new Set([
  "card", "stack", "row", "heading", "text", "markdown", "badge",
  "divider", "keyValue", "table", "list", "code", "link", "button", "callout",
  "template", "html", "react", "icon",
]);

/**
 * An agent's tone → the status hue that draws it. One vocabulary with the
 * rest of the product (`lib/statusAccent.ts`), so a badge, a callout and an
 * icon read in light mode, in dark mode and under any accent. Until the S8
 * visual review these were raw palette classes and hex values tuned for dark
 * mode only.
 */
export const TONE_HUE: Record<string, AccentHue> = {
  success: "green",
  error: "red",
  danger: "red",
  warning: "amber",
  info: "blue",
};

/** tone → icon colour, as a CSS variable. */
const ICON_TONE: Record<string, string> = {
  success: "var(--success)",
  error: "var(--destructive)",
  warning: "var(--warning)",
  info: "var(--info)",
  muted: "var(--muted-foreground)",
  neutral: "var(--foreground)",
};

/**
 * Coerce an agent-supplied prop to display text — the ONE funnel for every
 * node type, so no shape mismatch can ever render "[object Object]" (it
 * shipped that way in a table header row when columns arrived as {key,label}).
 * Pure + unit-tested in lib/genUiText.test.ts.
 */
const s = text;

// ─── Node renderer ───────────────────────────────────────────────────────

/**
 * A `markdown` node's body: pills only inside a Projects turn's provider
 * (`EntityIndexContext`, WS-27bm S9 fix round 1), plain Markdown elsewhere.
 * Exported for its test.
 */
export function GenUiMarkdown({ content }: { content: string }) {
  const index = useContext(EntityIndexContext);
  return (
    <MarkdownBody content={content} entityPills={index !== null} entityIndex={index ?? undefined} fences />
  );
}

/** Re-exported for its test. The component lives in `GenUiText.tsx`. */
export { GenUiText };

/**
 * A node whose rows come from the page's door (STU-D1, `ai_studio.md` §5.2).
 * A component of its own, because `Node` calls hooks before its guards and a
 * conditional hook is unsafe. `Node` mounts it only when a door exists.
 */
/** The loading, error and empty states of a bound block. Words are plain. */
export function BoundStatus({
  view, onRetry, title, error,
}: {
  view: BoundView;
  onRetry: () => void;
  title?: string;
  /** The sentence of a failed read, from the door. */
  error?: string | null;
}): React.ReactElement | null {
  if (view === "loading") {
    return (
      <div className="space-y-2" aria-busy="true">
        <Skeleton className="h-6 w-full" />
        <Skeleton className="h-6 w-5/6" />
        <Skeleton className="h-6 w-4/6" />
      </div>
    );
  }
  if (view === "error") {
    // The door words the fault (`realDoor.ts`), so say its sentence once, and offer a retry only where one can help.
    return (
      <div className="flex items-center gap-2 text-xs text-destructive" role="alert">
        <span>{error || "Could not load this list."}</span>
        {canRetryRead(error) && <Button type="button" variant="secondary" size="sm" onClick={onRetry}>Try again</Button>}
      </div>
    );
  }
  if (view === "empty") {
    return <EmptyState icon="Inbox" message={title ? `No ${title} yet` : "Nothing to show yet"} />;
  }
  return null;
}

function BoundSource({
  node, door, onAction, answered, onDecline, depth,
}: {
  node: GenUINode;
  door: StudioDataDoor;
  onAction?: (action: string) => void;
  answered?: string;
  onDecline?: () => void;
  depth: number;
}): React.ReactElement | null {
  const props = (node.props ?? {}) as Record<string, unknown>;
  const source = parseSource(props.source);
  const { data, loading, error, refresh } = useCachedResource<Row[]>(
    source ? sourceKey(door, source) : null,
    () => door.read(source as NonNullable<typeof source>),
  );
  const view = boundView({ data, loading, error });
  if (view !== "rows") {
    const title = s(props.title ?? (props.data as Record<string, unknown> | undefined)?.title, "");
    return <BoundStatus view={view} onRetry={refresh} title={title} error={error} />;
  }
  const rows = data as Row[];
  const { source: _drop, ...rest } = props;
  void _drop;
  // A board is not a template of the registry: it needs the door to move a card.
  if (s(node.type) === "template" && props.name === "board") {
    return <StudioBoard data={rest.data} rows={rows} door={door} />;
  }
  // A gallery is not a template of the registry either: it takes the image address from the door (STU-D19a).
  if (s(node.type) === "template" && props.name === "gallery") {
    return <StudioGallery data={rest.data} rows={rows} address={door.fileAddress ?? null} />;
  }
  // A Chart or a Stat of an aggregate (STU-D4): one row, the C2b result. A read that is no
  // aggregate falls through and draws as the template always did.
  if (s(node.type) === "template" && (props.name === "chart" || props.name === "sparkTrend") && parseAggregate(rows)) {
    return props.name === "chart"
      ? <StudioChart data={rest.data} rows={rows} />
      : <StudioStat data={rest.data} rows={rows} />;
  }
  // A Table with inline edit needs the door to write a cell (STU-D2b). A Table with row actions
  // needs it to run an action (STU task 4849), and so does one with a bulk bar (STU-LY-2b).
  const gridProps = (rest.data ?? {}) as Record<string, unknown>;
  const needsDoor = gridProps.editable === true
    || [gridProps.rowActions, gridProps.bulk].some((list) => Array.isArray(list) && list.length > 0);
  if (s(node.type) === "template" && props.name === "dataGrid" && needsDoor && source) {
    return <StudioTable data={gridProps} rows={rows} door={door} source={source} />;
  }
  const bound: GenUINode = s(node.type) === "template"
    ? {
      ...node,
      props: {
        ...rest,
        data: gridData((rest.data ?? {}) as Record<string, unknown>, rows),
      },
    }
    : { ...node, props: { ...rest, rows } };
  return <Node node={bound} onAction={onAction} answered={answered} onDecline={onDecline} depth={depth} />;
}

function Node({
  node, onAction, answered, onDecline, depth = 0,
}: {
  node: GenUINode;
  onAction?: (action: string) => void;
  /** The answer this card already got (`lib/askAnswers.ts`), or nothing. */
  answered?: string;
  /** "Not now" of a blocking card (`lib/declineAnswer.ts`), or nothing. */
  onDecline?: () => void;
  depth?: number;
}): React.ReactElement | null {
  // The chat card this tree draws in, if it folds (`components/RollupCard`).
  // Read before the guards below, so the hook runs on every render.
  const fold = useCardFold();
  // The page's data door, or null in chat. Read before the guards, for the
  // same reason (STU-D1).
  const door = useContext(StudioDataContext);
  // Depth guard — a pathological/looping tree can't blow the stack.
  if (depth > 20) return null;
  if (!node || typeof node !== "object") return null;
  // A node that holds nothing draws nothing: no frame, no gap, no bar
  // (`lib/genUiFallback.ts`). An empty callout drew a lone accent bar.
  const type = s(node.type);
  const props = (node.props ?? {}) as Record<string, unknown>;
  // With a door, a bound node draws its loading, empty and error states, so
  // it is not "empty" for want of rows.
  // The Process flow reads a workflow, not a package object, so it does not go through the door
  // (STU-D8). It draws on a Studio page only: chat has no door.
  const flowSource = door && isFlowNode(type, props) ? parseFlowSource(props.source) : null;
  if (flowSource) return <StudioFlow source={flowSource} />;
  if (door && bindsSource(type, props)) {
    return (
      <BoundSource node={node} door={door} onAction={onAction} answered={answered}
        onDecline={onDecline} depth={depth} />
    );
  }
  if (isEmptyNode(node)) return null;
  const kids = Array.isArray(node.children) ? node.children : [];

  const renderKids = () =>
    kids.map((k, i) => (
      <Node key={i} node={k} onAction={onAction} answered={answered} onDecline={onDecline} depth={depth + 1} />
    ));

  switch (type) {
    case "card": {
      const title = props.title != null ? <GenUiText text={s(props.title)} /> : null;
      // The root card of a chat card: its title row is the roll-up's one
      // toggle, inside its own border (owner feedback, 2026-10-10). A card
      // nested deeper sees no fold state (`CollapsibleCardBody`).
      if (depth === 0 && fold) {
        // The header is the fold's `<button>`: plain words, never a link
        // (review of #945, P2, `plainTitle`).
        return (
          <div className="rounded-lg border border-border/60 bg-card/50 p-3 glass:rounded-[16px] glass:border-transparent glass:glass-raised glass:p-3 glass:glass-card-tile">
            <CollapsibleCardHeader
              title={title === null ? undefined : plainTitle(s(props.title))}
              quiet={title === null}
              className="text-sm"
              titleClassName="font-semibold text-foreground glass:text-subhead"
            />
            <CollapsibleCardBody className={title !== null || fold.toggle ? "space-y-2 pt-2" : "space-y-2"}>
              {renderKids()}
            </CollapsibleCardBody>
          </div>
        );
      }
      return (
        <div className="rounded-lg border border-border/60 bg-card/50 p-3 space-y-2 glass:rounded-[10px] glass:border-transparent glass:bg-secondary">
          {title !== null && (
            <div className="text-sm font-semibold text-foreground glass:text-subhead">{title}</div>
          )}
          {renderKids()}
        </div>
      );
    }

    case "stack":
      return <div className="space-y-2">{renderKids()}</div>;

    case "row":
      return <div className="flex flex-wrap items-center gap-2">{renderKids()}</div>;

    case "heading":
      return <div className="text-sm font-semibold text-foreground glass:text-subhead"><GenUiText text={s(props.text)} /></div>;

    case "text":
      return (
        <p className={`text-[13px] leading-relaxed glass:text-label ${
          props.muted ? "text-muted-foreground" : "text-foreground"
        }`}><GenUiText text={s(props.text)} /></p>
      );

    case "markdown":
      return (
        <div className="min-w-0 text-[13px] leading-relaxed text-foreground glass:text-label">
          {/* Pills only inside a Projects turn (WS-27bm S9): the names
              resolve against that turn's tools through `EntityIndexContext`.
              Anywhere else this is plain Markdown. */}
          <GenUiMarkdown content={s(props.text)} />
        </div>
      );

    case "badge": {
      // The hue is the tint and the dot. The words are foreground ink:
      // `--warning` on a light card measures 1.57:1 (a known shortfall in
      // `theme/contrast.test.ts`), so "At risk" in warning text read as faint
      // yellow on pale yellow (S8 fix round 4).
      const hue = TONE_HUE[s(props.tone, "neutral")];
      if (!hue) {
        return (
          <span className="inline-block text-[10px] font-medium px-1.5 py-0.5 rounded border border-border text-muted-foreground bg-secondary/50 glass:rounded-full glass:border-transparent glass:text-caption">
            <FencedText text={s(props.text)} />
          </span>
        );
      }
      const accent = accentForHue(hue);
      return (
        <span className={`inline-flex items-center gap-1 text-[10px] font-medium px-1.5 py-0.5 rounded border border-transparent text-foreground ${accent.soft} glass:rounded-full glass:text-caption`}>
          <span aria-hidden className={`size-1.5 shrink-0 rounded-full ${accent.dot}`} />
          <FencedText text={s(props.text)} />
        </span>
      );
    }

    case "divider":
      return <hr className="border-border/60 my-1" />;

    case "keyValue": {
      const pairs = Array.isArray(props.pairs) ? props.pairs : [];
      return (
        <dl className="grid grid-cols-[max-content_1fr] gap-x-3 gap-y-1 text-[12px] glass:rounded-[10px] glass:bg-secondary glass:p-3 glass:text-footnote">
          {pairs.map((p, i) => {
            const pair = (p ?? {}) as Record<string, unknown>;
            return (
              <div key={i} className="contents">
                <dt className="text-muted-foreground"><FencedText text={s(pair.key)} pills={false} /></dt>
                <dd className="min-w-0 break-words text-foreground"><GenUiText text={s(pair.value)} /></dd>
              </div>
            );
          })}
        </dl>
      );
    }

    case "table": {
      // Columns arrive as plain strings OR as objects ({key,label}, {title},
      // {header}) — models emit both, and rows may be positional arrays or
      // objects keyed by the column key. tableColumns/tableCells normalise all
      // of it (and are unit-tested against the "[object Object]" header row
      // this once shipped).
      const rows = Array.isArray(props.rows) ? props.rows : [];
      const cols = tableColumns(props.columns, rows);
      const hasHeader = cols.some((c) => c.label.trim());
      return (
        <div className="overflow-x-auto rounded-md border border-border/60 glass:rounded-[10px] glass:border-transparent glass:bg-secondary">
          <table className="w-full text-left text-[12px] glass:text-footnote">
            {hasHeader && (
              <thead className="bg-secondary/60 glass:bg-transparent">
                <tr>{cols.map((c, i) => (
                  <th key={i} className="px-2 py-1 font-medium text-muted-foreground">{c.label}</th>
                ))}</tr>
              </thead>
            )}
            <tbody>
              {rows.map((r, ri) => (
                <tr key={ri} className="border-t border-border/60 glass:border-border">
                  {tableCells(r, cols).map((cell, ci) => (
                    <td key={ci} className="px-2 py-1 text-foreground"><GenUiText text={cell} /></td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
    }

    case "list": {
      const items = Array.isArray(props.items) ? props.items : [];
      const ordered = !!props.ordered;
      const Tag = ordered ? "ol" : "ul";
      return (
        <Tag className={`ml-5 space-y-0.5 text-[13px] text-foreground glass:text-label ${
          ordered ? "list-decimal" : "list-disc"
        } list-outside marker:text-muted-foreground`}>
          {items.map((it, i) => <li key={i}><GenUiText text={s(it)} /></li>)}
        </Tag>
      );
    }

    case "code":
      return (
        <pre className="rounded-md bg-muted border border-border p-2.5 overflow-x-auto text-[11px] text-foreground font-mono glass:rounded-[10px] glass:border-transparent glass:bg-secondary glass:text-caption">
          {s(props.text)}
        </pre>
      );

    case "link": {
      const href = s(props.href);
      // Only http(s) links — never javascript:/data: (injection guard).
      const safe = /^https?:\/\//i.test(href);
      if (!safe) return <span className="text-muted-foreground">{s(props.text, href)}</span>;
      return (
        <a href={href} target="_blank" rel="noopener noreferrer"
          className="text-primary underline underline-offset-2 hover:opacity-80 min-w-0 break-words text-[13px]">
          {s(props.text, href)}
        </a>
      );
    }

    case "button": {
      // A string action is a sentence for the agent. An object action is typed
      // (`{ id, args?, message? }`): a page runs it through its door, and chat
      // sends `message ?? id` as the sentence (`generative_ui_2.md` §3).
      const action = parseAction(props.action);
      const label = s(props.label, "Action");
      const tone = s(props.tone, "default");
      // The one control primitive (DESIGN_SYSTEM.md rule 3), so the button
      // wears the theme's focus ring and state layer in both modes.
      const variant =
        tone === "primary" ? "primary" : tone === "danger" ? "destructive" : "secondary";
      if (door && action?.kind === "typed") {
        return <TypedActionButton door={door} action={action} label={label} variant={variant} />;
      }
      return (
        <Button
          type="button"
          variant={variant}
          size="sm"
          disabled={actionDisabled(action, door, onAction)}
          onClick={() => pressAction(action, door, onAction)}
        >
          {label}
        </Button>
      );
    }

    case "callout": {
      const accent = accentForHue(TONE_HUE[s(props.tone, "info")] ?? "blue");
      return (
        <div className={`rounded-md border border-border border-l-2 px-3 py-2 space-y-1 glass:rounded-[10px] glass:border-transparent glass:border-l-0 ${accent.bar} ${accent.soft}`}>
          {props.title != null && (
            <div className="text-[12px] font-semibold text-foreground"><GenUiText text={s(props.title)} /></div>
          )}
          {props.text != null && (
            <div className="text-[12px] text-muted-foreground"><GenUiText text={s(props.text)} /></div>
          )}
          {renderKids()}
        </div>
      );
    }

    case "icon": {
      // A Lucide icon by name (kebab/camel/Pascal accepted). On-brand, bundled,
      // no network. Unknown names fall back to a neutral glyph, never crash.
      const size = typeof props.size === "number" ? props.size : 16;
      const color = ICON_TONE[s(props.tone, "neutral")] ?? ICON_TONE.neutral;
      const label = s(props.label);
      // createElement (not <Icon/>) so the resolved Lucide component isn't seen
      // as a component declared during render (react-hooks/static-components).
      const glyph = createElement(resolveIcon(s(props.name)), {
        size, color, strokeWidth: 1.75,
        "aria-hidden": label ? undefined : true,
        "aria-label": label || undefined,
      });
      if (!label) return <span className="inline-flex align-middle">{glyph}</span>;
      return (
        <span className="inline-flex items-center gap-1.5 align-middle text-[13px] text-foreground">
          {glyph}
          <span>{label}</span>
        </span>
      );
    }

    case "template": {
      // Tier 2 — render a pre-designed animated component by name (data-only).
      // Interactive templates (formCard, optionPicker) receive the same
      // onAction channel buttons use, so their submits flow back to the agent.
      const name = s(props.name);
      const data = props.data;
      return renderTemplate(name, data, { onAction, answered, onDecline });
    }

    case "html": {
      // Tier 3 — agent-generated markup/JS, executed ONLY inside the isolated
      // opaque-origin iframe. Actions bridge back through the same onAction path.
      const code = s(props.code ?? props.html);
      if (!code) return null;
      const height =
        typeof props.height === "number" ? props.height : undefined;
      // The frame resolves the icons the agent declared into inline SVG, from
      // the active theme's pack, with no network (ccIcon / [data-cc-icon]).
      return (
        <SandboxedHtml
          html={code}
          height={height}
          onAction={onAction}
          iconNames={props.icons}
        />
      );
    }

    case "react": {
      // Tier 4 — a real React component. Compiled server-side into a
      // self-contained bundle, then run in the SAME isolated frame as the html
      // tier, with the same action bridge. Richer than `html` (state, hooks,
      // effects) with no extra authority.
      const code = s(props.code);
      if (!code) return null;
      const height = typeof props.height === "number" ? props.height : undefined;
      return (
        <SandboxedReact
          code={code}
          height={height}
          onAction={onAction}
          iconNames={props.icons}
        />
      );
    }

    default:
      // Unknown type → its words as text, never raw props or markup, and
      // never "unsupported UI element" (`GenUIFallback.tsx`). The tool
      // refuses an unknown type now (`genui_refusal`), so this draws the
      // rows saved before that.
      if (!KNOWN_TYPES.has(type)) return <GenUIFallback node={node} />;
      return null;
  }
}

// ─── Public component ────────────────────────────────────────────────────

/**
 * Does the tree's root draw its own title row (a `card`)? The chat card then
 * hands that row the roll-up toggle (`RollupCard` `header="own"`), so the
 * title does not draw twice. Any other root has no title row, and the
 * roll-up draws its own frame round it while it folds.
 */
export function genUiRootIsCard(spec: unknown): boolean {
  if (!spec || typeof spec !== "object") return false;
  const sp = spec as Record<string, unknown>;
  const root = (sp.root ?? sp.view ?? sp) as GenUINode | null;
  return !!root && typeof root === "object" && s(root.type) === "card";
}

/**
 * Does the tree's root draw its own title row as the chat card's header?
 * A `card` does, and so does a template that draws `TemplateHead`
 * (`OWN_HEAD_TEMPLATES` in `genUITemplates.tsx`, owner report 2026-10-13).
 * The chat card then passes `header="own"`, and the title draws once.
 */
export function genUiRootOwnsHead(spec: unknown): boolean {
  if (genUiRootIsCard(spec)) return true;
  if (!spec || typeof spec !== "object") return false;
  const sp = spec as Record<string, unknown>;
  const root = (sp.root ?? sp.view ?? sp) as GenUINode | null;
  if (!root || typeof root !== "object" || s(root.type) !== "template") return false;
  const props = (root.props ?? {}) as Record<string, unknown>;
  return OWN_HEAD_TEMPLATES.has(s(props.name));
}

/**
 * Render a generative-UI tree (the value of a `generative_ui` CUSTOM event).
 * Accepts either a single node or `{ root: node }` / `{ view: node }` wrappers.
 */
export default function GenerativeUINode({
  spec, onAction, answered, onDecline,
}: {
  spec: unknown;
  onAction?: (action: string) => void;
  /** The answer a blocking card already got, so a remount keeps it locked. */
  answered?: string;
  /** "Not now" of a blocking card (`lib/declineAnswer.ts`). The host passes
   *  it only for a card that parks a run. */
  onDecline?: () => void;
}): React.ReactElement | null {
  const root =
    spec && typeof spec === "object"
      ? ((spec as Record<string, unknown>).root
        ?? (spec as Record<string, unknown>).view
        ?? spec)
      : spec;
  if (!root || typeof root !== "object") return null;
  return <Node node={root as GenUINode} onAction={onAction} answered={answered} onDecline={onDecline} />;
}
