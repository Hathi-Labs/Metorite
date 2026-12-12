"use client";

/**
 * A live chart in the web chat (WS-47 WAC-10g).
 *
 * It draws the SAME short spec the WhatsApp bot sends as an image, through
 * the same `lib/charts/kinds.mjs`, so a chart reads the same on both. Here it
 * is live: a tooltip on hover, a legend that hides a series, a resize with
 * the chat column, and the member's colour mode.
 *
 * A bad spec shows its reason in place of the chart, never a blank card.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { useMode } from "@/lib/theme/surfaces";
import { resolveHue } from "@/lib/statusAccent";
import { TYPE } from "@/lib/typeScale";
import { ChartSpecError, chartOption } from "@/lib/charts/kinds.mjs";
import { type NumberSystem, useNumberSystem } from "@/lib/numberSystem";

type Spec = Record<string, unknown>;
type Built = { option: unknown; height: number; fits: boolean } | { error: string };

/** The font the page uses: next/font names Geist with its own family. */
function pageFont(): string | undefined {
  if (typeof document === "undefined") return undefined;
  return getComputedStyle(document.body).fontFamily || undefined;
}

/** A status word or colour as one of statusAccent's six hues. */
const hueOf = (w: unknown) => (typeof w === "string" ? resolveHue({ color: w, category: w, name: w }) : w);

/**
 * The spec with each status word as a hue NAME. The chart engine knows the
 * six names only, and the rule from a word ("On hold") to a hue is
 * statusAccent's, the product's one colour vocabulary (WAC-10f review).
 */
export function withHues(spec: Spec): Spec {
  const out: Spec = { ...spec };
  if (Array.isArray(spec.tones)) out.tones = spec.tones.map(hueOf);
  if (Array.isArray(spec.rows)) {
    out.rows = spec.rows.map((r) =>
      r && typeof r === "object" && (r as Spec).status != null ? { ...(r as Spec), status: hueOf((r as Spec).status) } : r);
  }
  return out;
}

/**
 * The most the web chat scales the chart language's 1080-unit drawing. The
 * engine sizes its type for a 1080-pixel image, so a scale that follows a
 * 768-pixel chat column drew axis labels near 17 px and a 28 px title,
 * twice the text beside them (report visual review, 2026-10-16). Past
 * 1080 x WEB_MAX_SCALE pixels the drawing grows WIDER, at the same type
 * size: axis labels near 11 px, a legend near 12 px. A narrower box still
 * scales down, as before.
 */
export const WEB_MAX_SCALE = 0.45;

/** The scale of a chart drawn `width` pixels wide in the web chat. */
export function webScale(width: number): number {
  return Math.min(width / 1080, WEB_MAX_SCALE);
}

/**
 * `maxHeight` caps a chart inside a card. The ENGINE applies it
 * (`chartOption`): a chart that lays out in its box draws at the capped
 * height, with every graphic placed from it. A chart that grows by its rows
 * (`fits: false`) keeps its height, and its box scrolls. Nothing is cut, and
 * no caption leaves its row.
 *
 * `numbering` is the member's number system (§13.10 of the WhatsApp spec).
 * It wins over the spec's own `numbering`, which the server stamped when it
 * made the chart. Until the member's preference loads it is undefined, and
 * the chart draws with the spec's value.
 *
 * `scale` overrides {@link webScale}. A screen gives one, so its type keeps one
 * size at each width, and a narrow box is a narrower drawing.
 */
export function buildChart(
  spec: Spec, width: number, mode: "dark" | "light", font?: string, maxHeight?: number, numbering?: NumberSystem,
  scale: number = webScale(width),
): Built {
  try {
    const { option, height, fits } = chartOption(withHues(spec), {
      width, scale, mode, font, footer: false, animate: true, interactive: true, maxHeight, numbering,
    });
    return { option, height, fits };
  } catch (err) {
    return { error: err instanceof ChartSpecError ? err.message : "This chart could not be drawn." };
  }
}

/**
 * The keyboard half of a chart box that scrolls (re-review of #1065). Safari
 * puts no scrolling box in the Tab order by itself, and a macOS or iOS
 * scrollbar hides until it scrolls. So a box that scrolls takes the
 * MarkdownBody table's pattern: a Tab stop, a region, and a label that says
 * it scrolls. Null for a box that does not scroll: no idle Tab stop.
 */
export function chartScrollProps(
  fits: boolean | null,
  maxHeight: number | undefined,
  title: string,
): { tabIndex: 0; role: "region"; "aria-label": string } | null {
  if (!maxHeight || fits !== false) return null;
  return { tabIndex: 0, role: "region", "aria-label": `${title.trim() || "Chart"}. Scroll for more rows.` };
}

/** What an ECharts click event says, as `pickedIndex` reads it. */
export interface PickEvent { componentType?: string; dataType?: string; dataIndex?: number; value?: unknown }

/**
 * The index of the mark that a click picked, in the order of the main list of the spec: `labels`, `days` of a
 * calendar, `rows` of a gantt (STU-LY-7c-2), or `links` of a sankey. `null` for a click that picked no mark. A calendar draws only its
 * days above zero, so its index comes from the day, and a gantt row carries its own index.
 */
export function pickedIndex(spec: Spec, e: PickEvent): number | null {
  if (e.componentType !== "series") return null;
  const kind = typeof spec.type === "string" ? spec.type.trim().toLowerCase() : "";
  // A sankey picks a band. A node is not one mark of the main list.
  if (kind === "sankey" && e.dataType !== "edge") return null;
  // A valueflow (MAP-2) has one mark for each item of `[...stages, ...leaks]`,
  // so its index is the `dataIndex` of the custom series, as below.
  const first = Array.isArray(e.value) ? e.value[0] : undefined;
  if (kind === "calendar") {
    const days = Array.isArray(spec.days) ? spec.days : [];
    const i = days.findIndex((d) => Array.isArray(d) && d[0] === first);
    return i >= 0 ? i : null;
  }
  if (kind === "gantt") return typeof first === "number" && Number.isInteger(first) ? first : null;
  return typeof e.dataIndex === "number" && Number.isInteger(e.dataIndex) ? e.dataIndex : null;
}

/** The line and the area draw no mark to click, so a click on the plot picks the nearest column. */
const AXIS_PICK = new Set(["line", "area"]);

/**
 * `bare`: no frame of its own. The chart sits in a chat card's frame, under
 * the card's header (`ChartCard` in `genUITemplates.tsx`), and a second
 * border there drew a card in a card.
 */
export default function LiveChart({ spec, bare = false, maxHeight, label, onPick, scale }: {
  spec: Spec;
  bare?: boolean;
  maxHeight?: number;
  /** The chart's name for a screen reader, when its spec has no title. */
  label?: string;
  /**
   * A click on a mark (STU-LY-7c-2): the index of the mark, as `pickedIndex` gives it. Absent in chat, so a chat
   * chart takes no click. The caller also gives a keyboard path, because a mark is not a Tab stop.
   */
  onPick?: (index: number) => void;
  /** The scale of the type, for a screen that draws at each width: 0.5 is 12 px. Absent: it follows the box. */
  scale?: number;
}) {
  const box = useRef<HTMLDivElement>(null);
  const mode = useMode();
  const numbering = useNumberSystem();
  const [width, setWidth] = useState(0);
  // The newest pick, read at the click, so a new callback never draws the chart again.
  const pick = useRef(onPick);
  useEffect(() => { pick.current = onPick; }, [onPick]);
  const picks = onPick !== undefined;

  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(([entry]) => setWidth(Math.round(entry.contentRect.width)));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  // Keyed by the spec's CONTENT. A streamed token renders the message again,
  // and a template may hand a fresh but equal object each time; a key by
  // identity redrew the chart from zero on every token (WAC-10g review).
  const specKey = JSON.stringify(spec);
  const built = useMemo(
    () => (width > 0 ? buildChart(JSON.parse(specKey) as Spec, width, mode, pageFont(), maxHeight, numbering, scale) : null),
    [specKey, width, mode, maxHeight, numbering, scale],
  );

  useEffect(() => {
    const el = box.current?.firstElementChild as HTMLDivElement | null;
    if (!el || !built || "error" in built) return;
    let alive = true;
    let chart: { dispose(): void; setOption(o: unknown): void } | null = null;
    void import("@/lib/charts/echarts").then(({ echarts }) => {
      if (!alive) return;
      const c = echarts.init(el, null, { renderer: "svg", width, height: built.height });
      // Glass: the chart draws on its card, not on the classic palette's own
      // dark fill, which read as a well inside the raised card (owner, 2026-10-31).
      const glass = document.documentElement.getAttribute("data-look") === "glass";
      c.setOption((glass ? { ...(built.option as object), backgroundColor: "transparent" } : built.option) as never);
      if (picks) {
        const spec0 = JSON.parse(specKey) as Spec;
        c.on("click", (e) => {
          const i = pickedIndex(spec0, e as PickEvent);
          if (i !== null) pick.current?.(i);
        });
        if (AXIS_PICK.has(String(spec0.type))) {
          const n = Array.isArray(spec0.labels) ? spec0.labels.length : 0;
          const column = (x: number, y: number): number | null => {
            if (!c.containPixel({ gridIndex: 0 }, [x, y])) return null;
            const at = c.convertFromPixel({ gridIndex: 0 }, [x, y]) as unknown;
            const i = Math.round(Number(Array.isArray(at) ? at[0] : at));
            return Number.isInteger(i) && i >= 0 && i < n ? i : null;
          };
          const zr = c.getZr();
          zr.on("click", (e) => {
            const i = column(e.offsetX, e.offsetY);
            if (i !== null) pick.current?.(i);
          });
          zr.on("mousemove", (e) => { if (column(e.offsetX, e.offsetY) !== null) zr.setCursorStyle("pointer"); });
        }
      }
      chart = c;
    });
    return () => {
      alive = false;
      chart?.dispose();
    };
  }, [built, width, picks, specKey]);

  // Under a card's cap a chart that grows by its rows keeps its height, so
  // the box scrolls it. A chart that fits is no taller than the cap anyway.
  const scroll = maxHeight ? { maxHeight, overflowY: "auto" as const } : {};
  const fits = built && !("error" in built) ? built.fits : null;
  const scrollProps = chartScrollProps(fits, maxHeight, typeof spec.title === "string" && spec.title ? spec.title : (label ?? ""));
  return (
    <>
    <div
      ref={box}
      data-chart-max-height={maxHeight}
      className={bare ? undefined : "glass:rounded-[10px]! glass:border-transparent! glass:bg-transparent!"}
      {...(scrollProps ?? {})}
      style={
        bare
          ? { width: "100%", overflow: "hidden", ...scroll }
          : { width: "100%", borderRadius: 12, border: "1px solid var(--border)", overflow: "hidden", background: "var(--card)", ...scroll }
      }
    >
      {built && "error" in built ? (
        <div role="note" style={{ padding: 14, fontSize: TYPE.sm, color: "var(--muted-foreground)" }}>
          {built.error}
        </div>
      ) : (
        <div style={{ width: "100%", height: built ? built.height : Math.min(220, maxHeight ?? 220) }} />
      )}
    </div>
    {/* A hidden scrollbar says nothing, so the words say it. */}
    {scrollProps && (
      <p data-chart-scroll-hint="" aria-hidden style={{ marginTop: 4, fontSize: TYPE.caption, color: "var(--muted-foreground)" }}>
        Scroll the chart for more rows.
      </p>
    )}
    </>
  );
}
