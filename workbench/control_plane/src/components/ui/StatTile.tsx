"use client";

/**
 * StatTile — the ONE stat tile (AH-1, `navigation_shell.md` §4.6.2).
 *
 * It was the private tile of the `statDashboard` and report templates in
 * `components/genUITemplates.tsx`. AH-1 moved it here, so the App Home frame
 * (`components/appHome/`) and the chat draw the same tile. Do not add a
 * second stat tile. LOOK-1 (task 3361) adds to this one.
 *
 * A tile shows a label, a value, an optional unit and an optional change.
 * The tile computes no figure. It draws the value that the caller read.
 *
 * Two props are for the App Home:
 *
 * - `href` makes the whole tile a link to the list behind the number.
 * - `countUp={false}` draws the value at once. A Home number must equal the
 *   number of the page that owns it, from the first frame (§4.6.3 rule 1).
 *
 * Fences: `components/reportView.test.ts` and `components/appHome/appHome.test.tsx`.
 */
import Link from "next/link";
import { createElement, useEffect, useState } from "react";

import Icon from "@/components/Icon";
import { resolveIcon } from "@/lib/icons";
import { groupedNumber } from "@/lib/numberFormat.mjs";
import { useNumberSystem } from "@/lib/numberSystem";
import { TYPE } from "@/lib/typeScale";

/** The data of one tile, as a template or a read sends it. */
export type StatData = Record<string, unknown>;

const str = (v: unknown, f = ""): string =>
  typeof v === "string" ? v : v == null ? f : String(v);
const num = (v: unknown, f = 0): number => {
  const n = typeof v === "number" ? v : parseFloat(String(v));
  return Number.isFinite(n) ? n : f;
};

/** The glass block of a tile: a rounded fill with no border (GL-10a). */
const G_BLOCK = "glass:rounded-[10px]! glass:border-transparent! glass:bg-secondary!";

/** Whether the viewer prefers reduced motion (evaluated once, lazily). */
function prefersReducedMotion(): boolean {
  return (
    typeof window !== "undefined" &&
    !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches
  );
}

/** Ease-out count-up for numeric values. Respects prefers-reduced-motion by
 *  starting AT the target (no animation) rather than mutating state in-effect. */
export function useCountUp(target: number, ms = 700, enabled = true): number {
  // Lazy initial state: reduced-motion users start at the final value, so the
  // effect below never needs to setState synchronously (react-hooks lint).
  const [v, setV] = useState(() => (!enabled || prefersReducedMotion() ? target : 0));
  useEffect(() => {
    if (!enabled || prefersReducedMotion()) return;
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
  }, [target, ms, enabled]);
  return enabled ? v : target;
}

/**
 * A change, with its arrow. A rise is green unless `good` says "down": for a
 * cost or a count of defects, a fall is the good news. `label` draws the
 * change as the data wrote it ("12%"), where the bare number would drop its
 * unit.
 */
export function DeltaArrow({ delta, good, label }: { delta: number; good?: unknown; label?: string }): React.ReactElement | null {
  if (!delta) return <span style={{ color: "var(--muted-foreground)" }}>—</span>;
  const up = delta > 0;
  const fine = up === (str(good).toLowerCase() !== "down");
  return (
    <span style={{ color: fine ? "var(--success)" : "var(--destructive)", fontVariantNumeric: "tabular-nums" }}>
      <Icon name={up ? "ArrowUp" : "ArrowDown"} size={11} className="inline align-[-1px]" /> {label || Math.abs(delta)}
    </span>
  );
}

/**
 * The delta a stat tile may draw, or null (WS-27bm S9).
 *
 * A model asked for "Overdue 2" sent `delta: -2`, and the tile drew a red
 * "▼ 2" that no tool ever printed: it copied the value. A delta whose size
 * equals the value, with no `deltaLabel` and no `period` to say what it is a
 * change over, is that copy, so the tile drops it. A real change over a
 * period carries one of the two. Exported for its test.
 */
export function shownDelta(stat: StatData): number | null {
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
export function deltaWords(stat: StatData): string {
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

/** The small icon of the tile's label. */
function TileIcon({ name }: { name?: unknown }) {
  if (!name || typeof name !== "string") return null;
  // createElement (not <Icon/>) so the resolved component isn't flagged as
  // declared-during-render (react-hooks/static-components).
  return createElement(resolveIcon(name), { size: 13, strokeWidth: 1.75, color: "currentColor", "aria-hidden": true });
}

/**
 * One stat tile. `dense` is the report card's form: it sits two or four to a
 * row in a chat column, so it takes no least width, a smaller value and a
 * label cut to one line.
 */
export function StatTile({
  s,
  dense = false,
  href,
  countUp = true,
}: {
  s: StatData;
  dense?: boolean;
  /** The list behind the number. The whole tile opens it (App Home, §4.6.3 rule 3). */
  href?: string;
  /** False draws the value at once, with no count from zero. */
  countUp?: boolean;
}) {
  const delta = shownDelta(s);
  const target = tileNumber(s.value);
  const animated = useCountUp(target ?? 0, 700, countUp);
  const decimals = target === null ? 0 : (String(target).split(".")[1]?.length ?? 0);
  // The member's number system (lakh and crore by default), through the ONE
  // formatter. The browser's locale grouped it before (WS-47 follow-up).
  const numbering = useNumberSystem();
  const body = (
    <>
      <div style={{ display: "flex", alignItems: "center", gap: 5, fontSize: TYPE.caption, color: "var(--muted-foreground)", minWidth: 0 }}>
        <TileIcon name={s.icon} />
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
    </>
  );
  const style: React.CSSProperties = {
    flex: 1, minWidth: dense ? 0 : 110, padding: dense ? "6px 8px" : 12, borderRadius: dense ? 8 : 12,
    border: "1px solid var(--border)", background: "var(--card)",
    animation: countUp ? "ccFadeUp .4s ease both" : undefined,
  };
  if (href) {
    return (
      <Link href={href} data-stat-tile={dense ? "dense" : ""} className={`${G_BLOCK} cc-link block hover:ring-1 hover:ring-primary/40`} style={style}>
        {body}
      </Link>
    );
  }
  return (
    <div data-stat-tile={dense ? "dense" : ""} className={G_BLOCK} style={style}>
      {body}
    </div>
  );
}

export default StatTile;
