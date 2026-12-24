/**
 * AMR-12 (task 4292, `agent_coordination.md` §3.12.17): the arrows of the
 * Agents map. Pure, so a vitest proves each rule, and the screen draws the
 * same points that the test checks.
 *
 * - ONE head size. The head is in flow units (`userSpaceOnUse`), so it never
 *   grows with the stroke. Lit changes the stroke and the colour, never the head.
 * - The handles of a node are declared, not measured. React Flow then never
 *   loses them, so an edge always has its two ends (task 4340).
 * - A line between two cards of one team frame runs on right angles with
 *   round corners. Its sides come from where the target stands. No route
 *   crosses a card that it does not join, when a clear route exists.
 * - Lines into one side of a card spread from 20 to 80 % of that side, in the
 *   order of their sources, so they do not cross.
 */
import {
  type EdgeMarker,
  MarkerType,
  type NodeHandle,
  Position,
} from "@xyflow/react";

/* ── The head ──────────────────────────────────────────────────────────── */

/**
 * The marker box, in flow units. The `arrowclosed` glyph is 8 + 1 of the 20
 * units of its view box tall, and 5 + 1 long. So the drawn head is 14.4 flow
 * units across the line and 9.6 along it: about 7 px at the fit zoom of 0.5.
 */
export const HEAD_BOX = 32;
export const HEAD = {
  across: (HEAD_BOX * 9) / 20,
  along: (HEAD_BOX * 6) / 20,
} as const;

/** The one arrow head of a line. Its fill is the stroke of its line. */
export function arrowHead(color: string): EdgeMarker {
  return {
    type: MarkerType.ArrowClosed,
    width: HEAD_BOX,
    height: HEAD_BOX,
    markerUnits: "userSpaceOnUse",
    color,
  };
}

/* ── The handles ───────────────────────────────────────────────────────── */

/** The size of a handle, as `@xyflow/react/dist/style.css` draws it. */
export const HANDLE = 6;

/**
 * The handles of a graph node, at the places where the stylesheet of React
 * Flow puts them: centred on the edge. `slots` bottom handles (`b0`…) are
 * for the head of a row. The ids are the ones `FlowNode` draws.
 */
export function nodeHandles(w: number, h: number, slots = 0): NodeHandle[] {
  const half = HANDLE / 2;
  const at = (
    id: string,
    type: "source" | "target",
    position: Position,
    cx: number,
    cy: number,
  ): NodeHandle => ({
    id,
    type,
    position,
    x: cx - half,
    y: cy - half,
    width: HANDLE,
    height: HANDLE,
  });
  return [
    at("l", "target", Position.Left, 0, h / 2),
    at("r", "source", Position.Right, w, h / 2),
    at("rt", "target", Position.Right, w, h / 2),
    at("ls", "source", Position.Left, 0, h / 2),
    at("t", "target", Position.Top, w / 2, 0),
    ...Array.from({ length: slots }, (_, i) =>
      at(`b${i}`, "source", Position.Bottom, ((i + 0.5) / slots) * w, h),
    ),
  ];
}

/** Where a line meets a handle: the outer edge of its box, as React Flow reads it. */
export function handlePoint(
  handle: NodeHandle,
  node: { x: number; y: number },
): Pt {
  const w = handle.width ?? HANDLE;
  const h = handle.height ?? HANDLE;
  const x = node.x + handle.x;
  const y = node.y + handle.y;
  if (handle.position === Position.Left) return { x, y: y + h / 2 };
  if (handle.position === Position.Right) return { x: x + w, y: y + h / 2 };
  if (handle.position === Position.Top) return { x: x + w / 2, y };
  return { x: x + w / 2, y: y + h };
}

/* ── The route ─────────────────────────────────────────────────────────── */

export type Side = "left" | "right" | "top" | "bottom";
export interface Pt {
  x: number;
  y: number;
}
export interface Box {
  x: number;
  y: number;
  w: number;
  h: number;
}
/** A box that a route keeps out of. A card weighs more than the head band of a frame. */
export interface Block extends Box {
  weight: number;
  /** An agent card: a route keeps `CLEAR` from it. */
  card?: boolean;
}

/** The step out of a card before a turn, the radius of a turn, and the band of the ends. */
export const ROUTE = { offset: 24, radius: 8, from: 0.2, to: 0.8 } as const;
/** The straight run before the end, so the head stands on a straight line. */
export const END_RUN = Math.ceil(HEAD.along + 6);

/** Where the target stands from the source. */
export type Bearing = "right" | "left" | "below" | "above";

/** Right: no overlap, to the right. Left: no overlap, to the left. Else the same column. */
export function bearingOf(s: Box, t: Box): Bearing {
  if (t.x >= s.x + s.w) return "right";
  if (t.x + t.w <= s.x) return "left";
  return t.y + t.h / 2 >= s.y + s.h / 2 ? "below" : "above";
}

/**
 * The side a line leaves and the side it enters. A target to the right:
 * right to left. To the left: left to left, below the cards. In the same
 * column: bottom to top, or top to bottom when the target is above.
 */
export function sidesOf(bearing: Bearing): { from: Side; to: Side } {
  if (bearing === "right") return { from: "right", to: "left" };
  if (bearing === "left") return { from: "left", to: "left" };
  if (bearing === "below") return { from: "bottom", to: "top" };
  return { from: "top", to: "bottom" };
}

/** The point at `f` (0 to 1) along one side of a box. Left and right run down, top and bottom run across. */
export function sidePoint(box: Box, side: Side, f = 0.5): Pt {
  if (side === "left") return { x: box.x, y: box.y + f * box.h };
  if (side === "right") return { x: box.x + box.w, y: box.y + f * box.h };
  if (side === "top") return { x: box.x + f * box.w, y: box.y };
  return { x: box.x + f * box.w, y: box.y + box.h };
}

/**
 * The places of `n` ends on one side, from 20 to 80 % of it. One end stands
 * in the middle. When the ends stand closer than one head, the band grows
 * around its middle, so no two heads overlap.
 */
export function spreadFractions(
  n: number,
  length: number,
  minGap = HEAD.across + 2,
): number[] {
  if (n <= 1) return [0.5];
  const need = ((n - 1) * minGap) / Math.max(length, 1);
  const band =
    need > ROUTE.to - ROUTE.from + 1e-6 ? need : ROUTE.to - ROUTE.from;
  const start = Math.max(0, 0.5 - band / 2);
  const step = Math.min(band, 1) / (n - 1);
  return Array.from({ length: n }, (_, i) => start + i * step);
}

/** True when `n` ends fit on a side from 20 to 80 % with no two heads overlapping. */
export function endsFit(n: number, length: number): boolean {
  return (
    n <= 1 ||
    ((ROUTE.to - ROUTE.from) * length) / (n - 1) >= HEAD.across + 2 - 1e-6
  );
}

const EPS = 0.5;

/** The weight of the boxes that one leg of a route goes through. A leg is level or upright. */
function legHits(a: Pt, b: Pt, blocks: readonly Block[]): number {
  let sum = 0;
  const x0 = Math.min(a.x, b.x);
  const x1 = Math.max(a.x, b.x);
  const y0 = Math.min(a.y, b.y);
  const y1 = Math.max(a.y, b.y);
  for (const k of blocks) {
    const inX = x1 > k.x + EPS && x0 < k.x + k.w - EPS;
    const inY = y1 > k.y + EPS && y0 < k.y + k.h - EPS;
    if (inX && inY) sum += k.weight;
  }
  return sum;
}

/** The weight of the boxes that a route goes through. 0: the route crosses no box. */
export function routeHits(
  points: readonly Pt[],
  blocks: readonly Block[],
): number {
  let sum = 0;
  for (let i = 1; i < points.length; i++)
    sum += legHits(points[i - 1], points[i], blocks);
  return sum;
}

/** The boxes, by id, that a route goes through. The check of the vitest. */
export function crossedBoxes<B extends Box & { id: string }>(
  points: readonly Pt[],
  boxes: readonly B[],
): string[] {
  return boxes
    .filter((b) => routeHits(points, [{ ...b, weight: 1 }]) > 0)
    .map((b) => b.id);
}

/**
 * The least space between two parallel runs of two lines, and the least
 * space between a run and a card that the line does not join. The rows of a
 * ring stand 20 units apart, so the clearance is half of that.
 */
export const LANE = 8;
export const CLEAR = 10;
/** AMR-24: the most lanes that the last stage of a route moves a channel by, either side. */
const MAX_LANE_SHIFT = 24;

/** One leg of a route that is drawn already. Lines of one `group` may share a run: they join. */
export interface Run {
  a: Pt;
  b: Pt;
  group: string;
}

/** The legs of a route, as runs of `group`. */
export function routeRuns(points: readonly Pt[], group: string): Run[] {
  const p = cleanPoints(points);
  return p.slice(1).map((b, i) => ({ a: p[i], b, group }));
}

/** True when two legs are parallel, closer than `lane`, and overlap along their length. */
export function legsClose(a1: Pt, a2: Pt, b1: Pt, b2: Pt, lane = LANE): boolean {
  const level = (p: Pt, q: Pt) => Math.abs(p.y - q.y) < 0.01;
  const upright = (p: Pt, q: Pt) => Math.abs(p.x - q.x) < 0.01;
  const overlap = (p0: number, p1: number, q0: number, q1: number) =>
    Math.min(Math.max(p0, p1), Math.max(q0, q1)) -
      Math.max(Math.min(p0, p1), Math.min(q0, q1)) >
    1;
  if (level(a1, a2) && level(b1, b2) && !upright(a1, a2) && !upright(b1, b2))
    return Math.abs(a1.y - b1.y) < lane - 0.01 && overlap(a1.x, a2.x, b1.x, b2.x);
  if (upright(a1, a2) && upright(b1, b2) && !level(a1, a2) && !level(b1, b2))
    return Math.abs(a1.x - b1.x) < lane - 0.01 && overlap(a1.y, a2.y, b1.y, b2.y);
  return false;
}

/** How many legs of a route run closer than `lane` beside a run of another group. 0: none. */
export function closeRuns(
  points: readonly Pt[],
  runs: readonly Run[],
  group: string,
  lane = LANE,
): number {
  const p = cleanPoints(points);
  let n = 0;
  for (let i = 1; i < p.length; i++)
    for (const r of runs)
      if (r.group !== group && legsClose(p[i - 1], p[i], r.a, r.b, lane)) n++;
  return n;
}

/** AMR-26: the places where a level run of one group crosses an upright run of another group. */
export function crossingCount(runs: readonly Run[]): number {
  const level = runs.filter((r) => Math.abs(r.a.y - r.b.y) < 0.01);
  const upright = runs.filter((r) => Math.abs(r.a.x - r.b.x) < 0.01 && Math.abs(r.a.y - r.b.y) >= 0.01);
  const at = new Set<string>();
  for (const p of level) {
    const [x0, x1] = [Math.min(p.a.x, p.b.x), Math.max(p.a.x, p.b.x)];
    for (const q of upright) {
      if (p.group === q.group || q.a.x <= x0 + EPS || q.a.x >= x1 - EPS) continue;
      if (p.a.y > Math.min(q.a.y, q.b.y) + EPS && p.a.y < Math.max(q.a.y, q.b.y) - EPS) at.add(`${q.a.x},${p.a.y}`);
    }
  }
  return at.size;
}

/** The boxes, by id, that a route comes closer to than `clear` (or crosses). The check of the vitest. */
export function nearBoxes<B extends Box & { id: string }>(
  points: readonly Pt[],
  boxes: readonly B[],
  clear = CLEAR,
): string[] {
  return boxes
    .filter((b) => routeHits(points, [{ ...grow(b, clear - 0.01), weight: 1 }]) > 0)
    .map((b) => b.id);
}

const length = (p: readonly Pt[]) =>
  p
    .slice(1)
    .reduce(
      (s, q, i) => s + Math.abs(q.x - p[i].x) + Math.abs(q.y - p[i].y),
      0,
    );

/** The points with no repeat and no point in the middle of a straight run. */
export function cleanPoints(points: readonly Pt[]): Pt[] {
  const out: Pt[] = [];
  for (const p of points) {
    const last = out[out.length - 1];
    if (last && Math.abs(last.x - p.x) < 0.01 && Math.abs(last.y - p.y) < 0.01)
      continue;
    if (out.length >= 2) {
      const a = out[out.length - 2];
      const b = last;
      // A point in the middle of a straight run goes. A point where the line turns back stays.
      const level =
        Math.abs(a.y - b.y) < 0.01 &&
        Math.abs(b.y - p.y) < 0.01 &&
        Math.sign(b.x - a.x) === Math.sign(p.x - b.x);
      const upright =
        Math.abs(a.x - b.x) < 0.01 &&
        Math.abs(b.x - p.x) < 0.01 &&
        Math.sign(b.y - a.y) === Math.sign(p.y - b.y);
      if (level || upright) out.pop();
    }
    out.push(p);
  }
  return out;
}

interface Leg {
  at: Pt;
  side: Side;
}

const flip = (p: Pt): Pt => ({ x: p.y, y: p.x });
const flipBox = <B extends Box>(b: B): B => ({
  ...b,
  x: b.y,
  y: b.x,
  w: b.h,
  h: b.w,
});
const flipSide: Record<Side, Side> = {
  top: "left",
  bottom: "right",
  left: "top",
  right: "bottom",
};

/**
 * What a route keeps to. `runs`: the lines drawn already, so no run lies
 * closer than `LANE` beside one of another `group`. A run keeps `CLEAR` from
 * each card that the line does not join.
 */
export interface RouteOptions {
  below?: boolean;
  unit?: number;
  endRun?: number;
  runs?: readonly Run[];
  group?: string;
  /** A large map: skip the widest search, so the layout stays fast. */
  quick?: boolean;
  /**
   * AMR-25: a dispatch line. A run ON another line weighs half a card, and a
   * route through a node tries the shortest stub. A tree line keeps the old
   * weights, so the search for it stays as fast as before.
   */
  strict?: boolean;
}

/**
 * The route of one line: a run out of the source, at most four turns, and a
 * straight run of at least `endRun` into the target. Of the routes that
 * cross the fewest boxes, the first group wins (the preferred shape), then
 * the shortest with the fewest turns. `below`: a line to a target at the
 * left runs under the cards first.
 */
export function routeLine(
  start: Leg,
  end: Leg,
  ends: { source: Box; target: Box },
  blocks: readonly Block[],
  opts: RouteOptions = {},
): Pt[] {
  const upright = (s: Side) => s === "top" || s === "bottom";
  if (upright(start.side) !== upright(end.side)) return [start.at, end.at];
  if (upright(start.side)) {
    const out = routeLevel(
      { at: flip(start.at), side: flipSide[start.side] },
      { at: flip(end.at), side: flipSide[end.side] },
      { source: flipBox(ends.source), target: flipBox(ends.target) },
      blocks.map(flipBox),
      {
        ...opts,
        below: false,
        runs: opts.runs?.map((r) => ({ ...r, a: flip(r.a), b: flip(r.b) })),
      },
    );
    return out.map(flip);
  }
  return routeLevel(start, end, ends, blocks, opts);
}

/** `routeLine` for a line that leaves and enters on the left or the right. */
function routeLevel(
  start: Leg,
  end: Leg,
  ends: { source: Box; target: Box },
  blocks: readonly Block[],
  opts: RouteOptions,
): Pt[] {
  const u = opts.unit ?? 1;
  const runs = opts.runs ?? [];
  const group = opts.group ?? "";
  const lane = LANE * u;
  const clear = CLEAR * u;
  const o = ROUTE.offset * u;
  const r = ROUTE.radius * u;
  const run = opts.endRun ?? END_RUN;
  const { x: sx, y: sy } = start.at;
  const { x: ex, y: ey } = end.at;
  // The way the line goes as it leaves, and as it enters.
  const dS = start.side === "right" ? 1 : -1;
  const dE = end.side === "left" ? 1 : -1;
  const { source: s, target: t } = ends;
  const lowest = Math.max(s.y + s.h, t.y + t.h);
  const same = (a: Box, b: Box) =>
    Math.abs(a.x - b.x) < 0.01 && Math.abs(a.y - b.y) < 0.01 && Math.abs(a.w - b.w) < 0.01 && Math.abs(a.h - b.h) < 0.01;
  // The cards that the line does not join, grown by the clearance.
  const margins: Block[] = blocks
    .filter((k) => k.card === true && !same(k, s) && !same(k, t))
    .map((k) => ({ ...grow(k, clear - 0.01), weight: 3 }));
  // Its own two cards, grown the same: only the first and the last leg may touch them.
  const own: Block[] = [s, t].map((k) => ({ ...grow(k, clear - 0.01), weight: 3 }));
  /** Crossing a card weighs most, then a run beside another line, then a frame head, then a near card. */
  // The runs of the other lines, split into level and upright runs, for a fast count.
  type Flat = { at: number; lo: number; hi: number };
  const levelRuns: Flat[] = [];
  const uprightRuns: Flat[] = [];
  for (const r of runs) {
    if (r.group === group) continue;
    if (Math.abs(r.a.y - r.b.y) < 0.01 && Math.abs(r.a.x - r.b.x) >= 0.01) levelRuns.push({ at: r.a.y, lo: Math.min(r.a.x, r.b.x), hi: Math.max(r.a.x, r.b.x) });
    else if (Math.abs(r.a.x - r.b.x) < 0.01 && Math.abs(r.a.y - r.b.y) >= 0.01) uprightRuns.push({ at: r.a.x, lo: Math.min(r.a.y, r.b.y), hi: Math.max(r.a.y, r.b.y) });
  }
  /** `closeRuns` over the split runs: the same count, faster. */
  const laneHits = (points: Pt[]) => {
    let n = 0;
    for (let i = 1; i < points.length; i++) {
      const a = points[i - 1];
      const b = points[i];
      const level = Math.abs(a.y - b.y) < 0.01;
      const list = level ? levelRuns : uprightRuns;
      const at = level ? a.y : a.x;
      const lo = level ? Math.min(a.x, b.x) : Math.min(a.y, b.y);
      const hi = level ? Math.max(a.x, b.x) : Math.max(a.y, b.y);
      // AMR-25: a run ON another line (closer than 2) reads as one line with it. It weighs half a card.
      for (const r of list) if (Math.abs(r.at - at) < lane - 0.01 && Math.min(hi, r.hi) - Math.max(lo, r.lo) > 1) n += opts.strict && Math.abs(r.at - at) < 2 ? 25 : 1;
    }
    return n;
  };
  // `limit`: a score above it cannot win, so the count stops there.
  // AMR-23: a route through a card outweighs any count of runs beside other lines, so a line never crosses a card when a clear way exists.
  const heavy = blocks.filter((k) => k.weight >= 10);
  const light = blocks.filter((k) => k.weight < 10);
  const score = (points: Pt[], limit: number) => {
    let sum = routeHits(points, heavy) * 1000 + routeHits(points, light) * 10;
    if (sum > limit) return sum;
    sum += points.length > 3 ? routeHits(points.slice(1, -1), own) : 0;
    if (sum > limit) return sum;
    sum += routeHits(points, margins);
    if (sum > limit) return sum;
    return sum + laneHits(points) * 20;
  };
  const startOk = (x: number) => (x - sx) * dS >= r - EPS;
  const endOk = (x: number) => (ex - x) * dE >= run - EPS;
  // The stubs out of the source and into the target. The last stage moves them by lanes.
  const x1s = [o, o / 2].map((d) => sx + dS * d).filter(startOk);
  const x2s = [o, run].map((d) => ex - dE * d).filter(endOk);
  type Key = [number, number, number];
  let best: { points: Pt[]; key: Key } | null = null;
  const better = (a: Key, b: Key) =>
    a[0] < b[0] ||
    (a[0] === b[0] && (a[1] < b[1] || (a[1] === b[1] && a[2] < b[2])));
  const tried = { xs: new Set<number>(), ys: new Set<number>() };
  const consider = (raw: Pt[], shape: number) => {
    const points = cleanPoints(raw);
    // The head needs a straight run into the card, and a line never turns back on itself.
    const a = points[points.length - 2];
    const b = points[points.length - 1];
    if (
      !a ||
      Math.abs(b.x - a.x) + Math.abs(b.y - a.y) < run - EPS ||
      turnsBack(points)
    )
      return;
    const cost = length(points) + (points.length - 2) * 30 * u;
    // A clear route is in hand: a route that is not better on shape and length cannot win.
    if (best && best.key[0] === 0 && !better([0, shape, cost], best.key))
      return;
    const key: Key = [score(points, best ? best.key[0] : Infinity), shape, cost];
    if (!best || better(key, best.key)) best = { points, key };
  };
  // Each stage adds channels: one with one turn (`m`), or a detour on the level `y`.
  const stage = (xs: number[], ys: number[]) => {
    for (const m of xs) {
      if (tried.xs.has(m)) continue;
      tried.xs.add(m);
      if (startOk(m) && endOk(m))
        consider(
          [start.at, { x: m, y: sy }, { x: m, y: ey }, end.at],
          opts.below ? 1 : 0,
        );
    }
    for (const y of ys) {
      if (tried.ys.has(y)) continue;
      tried.ys.add(y);
      const shape = opts.below ? (y >= lowest ? 0 : 2) : 1;
      for (const x1 of x1s)
        for (const x2 of x2s)
          consider(
            [
              start.at,
              { x: x1, y: sy },
              { x: x1, y },
              { x: x2, y },
              { x: x2, y: ey },
              end.at,
            ],
            shape,
          );
    }
  };
  const done = () => best !== null && best.key[0] === 0 && best.key[1] === 0;
  stage(
    [(sx + ex) / 2, sx + dS * o, ex - dE * o, ex - dE * run],
    [lowest + o, Math.min(s.y, t.y) - o, (sy + ey) / 2],
  );
  // Then the gaps beside the boxes close to the two cards, then beside every box near the line.
  const local = blocks.filter(
    (k) => overlaps(k, grow(s, 3 * o)) || overlaps(k, grow(t, 3 * o)),
  );
  // A clear route of any shape ends the search once the boxes close to the cards were tried.
  const clearNow = () => best !== null && best.key[0] === 0;
  for (const list of [local, blocks]) {
    if (done() || (list === blocks && (clearNow() || opts.quick))) break;
    stage(
      list.flatMap((k) => [k.x - o / 2, k.x + k.w + o / 2]),
      list.flatMap((k) => [k.y - o / 2, k.y + k.h + o / 2]),
    );
  }
  // AMR-24: only when no clear route came of the old set: a level just above or below the end, so the last run
  // does not lie at the slot beside another line's run. A map that the old set routed clear keeps its routes.
  if (!clearNow()) stage([], [ey - o, ey + o]);
  // AMR-25: only when each route so far goes through a node: the shortest stub, for a card with another node
  // close in front of the side. A route through that node is worse than a short turn.
  const xr = sx + dS * r;
  if (opts.strict && best && (best as { key: Key }).key[0] >= 1000 && startOk(xr) && !x1s.includes(xr)) {
    x1s.push(xr);
    for (const y of tried.ys)
      for (const x2 of x2s)
        consider([start.at, { x: xr, y: sy }, { x: xr, y }, { x: x2, y }, { x: x2, y: ey }, end.at], opts.below ? (y >= lowest ? 0 : 2) : 1);
  }
  // Last, the channels of the best route so far, each moved by up to three lanes, so a run can stand beside another line.
  if (!clearNow() && best) {
    const shifts = [0, -3, -2, -1, 1, 2, 3].map((k) => k * lane);
    const p = (best as { points: Pt[] }).points;
    // AMR-24: a corridor with many lines needs more than three lanes either side. A lane
    // at a time, out to MAX_LANE_SHIFT lanes, so each line finds a free lane.
    const reach = MAX_LANE_SHIFT;
    // A move of more than three lanes never comes closer than CLEAR to a card: the lane search must not trade a card for a lane.
    const far = (d: number) => Math.abs(d) > 3 * lane + 0.01;
    const wide = [...shifts];
    for (let k = 4; k <= reach; k++) wide.push(-k * lane, k * lane);
    // AMR-24: and a channel just beyond the end of each level run of another line. A run at a fixed end slot
    // can lie beside a long run of another line, and only a channel past its end clears it.
    if (p.length >= 4) {
      const ref = p[1].x;
      const ends = new Set<number>();
      for (const r of levelRuns) ends.add(Math.round(r.hi + lane - ref)).add(Math.round(r.lo - lane - ref));
      for (const d of [...ends].sort((a, b) => Math.abs(a) - Math.abs(b)).slice(0, 40)) if (!wide.includes(d)) wide.push(d);
    }
    if (p.length === 4) {
      for (const d of wide) {
        if (!startOk(p[1].x + d) || !endOk(p[1].x + d)) continue;
        const raw = [start.at, { x: p[1].x + d, y: sy }, { x: p[1].x + d, y: ey }, end.at];
        if (far(d) && routeHits(cleanPoints(raw), margins) > 0) continue;
        consider(raw, opts.below ? 1 : 0);
      }
    } else if (p.length === 6) {
      // One channel at a time, then the level with one stub.
      const moves: Array<[number, number, number]> = [];
      for (const d of wide) moves.push([d, 0, 0], [0, d, 0], [0, 0, d]);
      if (!opts.quick) for (const d of shifts) for (const e of shifts) moves.push([d, e, 0], [0, e, d]);
      for (const [d1, dy, d2] of moves) {
        if (done()) break;
        const x1 = p[1].x + d1;
        const y = p[2].y + dy;
        const x2 = p[3].x + d2;
        if (!startOk(x1) || !endOk(x2)) continue;
        const shape = opts.below ? (y >= lowest ? 0 : 2) : 1;
        const raw = [start.at, { x: x1, y: sy }, { x: x1, y }, { x: x2, y }, { x: x2, y: ey }, end.at];
        if ((far(d1) || far(dy) || far(d2)) && routeHits(cleanPoints(raw), margins) > 0) continue;
        consider(raw, shape);
      }
    }
  }
  return best ? (best as { points: Pt[] }).points : [start.at, end.at];
}

/** True when a leg of the route runs back along the leg before it. */
function turnsBack(points: readonly Pt[]): boolean {
  for (let i = 2; i < points.length; i++) {
    const [a, b, c] = [points[i - 2], points[i - 1], points[i]];
    const back =
      Math.sign(b.x - a.x) * Math.sign(c.x - b.x) < 0 ||
      Math.sign(b.y - a.y) * Math.sign(c.y - b.y) < 0;
    if (back) return true;
  }
  return false;
}

const grow = (b: Box, by: number): Box => ({
  x: b.x - by,
  y: b.y - by,
  w: b.w + 2 * by,
  h: b.h + 2 * by,
});
const overlaps = (a: Box, b: Box) =>
  a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;

/**
 * The points of the curve that React Flow draws from a right handle to a left
 * handle (`getBezierPath`, curvature 0.25), at `n` steps. A check of the
 * clearance of a line that keeps its curve.
 */
export function curvePoints(a: Pt, b: Pt, n = 24): Pt[] {
  const d = b.x - a.x;
  const off = d >= 0 ? 0.5 * d : 0.25 * 25 * Math.sqrt(-d);
  const c1 = { x: a.x + off, y: a.y };
  const c2 = { x: b.x - off, y: b.y };
  return Array.from({ length: n + 1 }, (_, i) => {
    const t = i / n;
    const k = 1 - t;
    return {
      x: k * k * k * a.x + 3 * k * k * t * c1.x + 3 * k * t * t * c2.x + t * t * t * b.x,
      y: k * k * k * a.y + 3 * k * k * t * c1.y + 3 * k * t * t * c2.y + t * t * t * b.y,
    };
  });
}

/** AMR-27: the radius of a turn as the map draws it. The route keeps `ROUTE.radius`, so no route changes. */
export const CURVE_R = 24;
/** AMR-27: two ends that differ by less than this in height draw as one straight line. */
export const LEVEL_EPS = 6;

/**
 * The SVG path of a route, with a round turn of radius `r` at each corner. A turn
 * never takes more than half of the shorter run beside it. With `freeStart`, the
 * first run is free of that half: a branch that starts on its trunk, one radius
 * before its turn, still gets the whole turn (AMR-27).
 */
export function roundedPath(points: readonly Pt[], r: number = ROUTE.radius, freeStart = false): string {
  const p = cleanPoints(points);
  const n = (v: number) => Math.round(v * 10) / 10;
  if (p.length === 0) return "";
  let d = `M ${n(p[0].x)},${n(p[0].y)}`;
  for (let i = 1; i < p.length - 1; i++) {
    const [a, b, c] = [p[i - 1], p[i], p[i + 1]];
    const l1 = Math.abs(b.x - a.x) + Math.abs(b.y - a.y);
    const l2 = Math.abs(c.x - b.x) + Math.abs(c.y - b.y);
    const k = Math.min(r, freeStart && i === 1 ? l1 : l1 / 2, l2 / 2);
    const toward = (from: Pt, to: Pt, len: number) => {
      const dx = Math.sign(to.x - from.x);
      const dy = Math.sign(to.y - from.y);
      return { x: from.x + dx * len, y: from.y + dy * len };
    };
    const p1 = toward(b, a, k);
    const p2 = toward(b, c, k);
    d += ` L ${n(p1.x)},${n(p1.y)} Q ${n(b.x)},${n(b.y)} ${n(p2.x)},${n(p2.y)}`;
  }
  const last = p[p.length - 1];
  return `${d} L ${n(last.x)},${n(last.y)}`;
}

/**
 * AMR-27: a route of two turns whose ends differ by less than `LEVEL_EPS` in
 * height draws straight, along the height of its start. The other routes stay.
 */
export function levelEnds(points: readonly Pt[]): Pt[] {
  const p = cleanPoints(points);
  if (p.length !== 4) return [...points];
  const [a, b, c, e] = p;
  const dy = Math.abs(e.y - a.y);
  if (dy === 0 || dy >= LEVEL_EPS || a.y !== b.y || b.x !== c.x || c.y !== e.y) return [...points];
  return [a, { x: e.x, y: a.y }];
}

/**
 * AMR-27: the route of a branch that peels off its trunk. It starts on the trunk
 * one radius before the dot (or less, when the trunk is shorter), so the turn
 * has the same curve as the turn of the line that draws the trunk. `open` is true
 * when the first run is free (`roundedPath` with `freeStart`). With no vertical
 * trunk before the dot, the branch starts at the dot.
 */
export function branchFromTrunk(points: readonly Pt[], dot: Pt, r: number = CURVE_R): { points: Pt[]; open: boolean } {
  const on = (v: number, a: number, b: number) => v >= Math.min(a, b) - 0.01 && v <= Math.max(a, b) + 0.01;
  const at = points.findIndex((b, i) => i > 0 && on(dot.x, points[i - 1].x, b.x) && on(dot.y, points[i - 1].y, b.y));
  if (at < 0) return { points: [...points], open: false };
  const prev = points[at - 1];
  const rest = [dot, ...points.slice(at)];
  if (Math.abs(prev.x - dot.x) > 0.01 || Math.abs(prev.y - dot.y) < 0.01) return { points: rest, open: false };
  const len = Math.min(r, Math.abs(prev.y - dot.y));
  return { points: [{ x: dot.x, y: dot.y + Math.sign(prev.y - dot.y) * len }, ...rest], open: true };
}

/**
 * The box of the head at the end of a route, which enters `side`. Two heads
 * whose boxes overlap draw on top of each other.
 */
export function headBox(end: Pt, side: Side): Box {
  const a = HEAD.across;
  const l = HEAD.along;
  if (side === "left") return { x: end.x - l, y: end.y - a / 2, w: l, h: a };
  if (side === "right") return { x: end.x, y: end.y - a / 2, w: l, h: a };
  if (side === "top") return { x: end.x - a / 2, y: end.y - l, w: a, h: l };
  return { x: end.x - a / 2, y: end.y, w: a, h: l };
}

/** The side of a box that a line enters, from the way its last run goes. */
export function sideOfEnd(points: readonly Pt[]): Side {
  const p = cleanPoints(points);
  const a = p[p.length - 2];
  const b = p[p.length - 1];
  if (!a || !b) return "left";
  if (Math.abs(a.y - b.y) < 0.01) return b.x >= a.x ? "left" : "right";
  return b.y >= a.y ? "top" : "bottom";
}

/* ── AMR-25: the trunks ────────────────────────────────────────────────── */

export interface BranchInput {
  /** The x of the trunk, and the y at which the stub meets it. */
  trunk: Pt;
  /** The part of the trunk that crosses no box: a branch leaves inside it. */
  span: { lo: number; hi: number };
  end: Pt;
  /** The side of the target that the branch enters. */
  side: Side;
  endRun: number;
  clear: number;
  lane: number;
  /** Every node of the map and the head of each frame. A branch goes through none. */
  solid: readonly Box[];
  /** The cards that the line does not join: a branch keeps `clear` from each. */
  cards: readonly Box[];
  /** The runs of the other lines and trunks. */
  runs: readonly Run[];
  /**
   * A lone line, not a branch: the way leaves `trunk` once, to this side, and
   * `span` does not count. It may then turn on the column of `trunk`.
   */
  out?: Side;
}

/** The step of the direction codes: right, down, left, up. */
const DIRS = [
  [1, 0],
  [0, 1],
  [-1, 0],
  [0, -1],
] as const;
const INTO: Record<Side, number> = { left: 0, top: 1, right: 2, bottom: 3 };
/** The most places on one axis of the search grid. */
const GRID_MAX = 90;

/** The sorted places of one axis, with no two closer than 2, and the fixed ones kept. */
function axis(fixed: readonly number[], more: readonly number[], lo: number, hi: number): number[] {
  const out = [...new Set(fixed)];
  const rest = [...more].filter((v) => v >= lo && v <= hi).sort((a, b) => a - b);
  for (let gap = 2; ; gap *= 2) {
    const take = [...out];
    for (const v of rest) if (take.every((t) => Math.abs(t - v) >= gap)) take.push(v);
    if (take.length <= GRID_MAX || gap > 64) return take.sort((a, b) => a - b);
  }
}

/**
 * AMR-25. The branch of one agent: a way on right angles from the trunk to the
 * end of its line, with a straight last run into the side. It is the cheapest
 * way over a grid of the channels beside the boxes and the lines. A way through
 * a box costs the most, then a run close to a card or beside another line, then
 * a crossing, a turn and the length. The result starts on the
 * trunk. `null`: the grid holds no way.
 */
export function branchRoute(input: BranchInput, margin: number): Pt[] | null {
  const { trunk, span, end, side, endRun, clear, lane, solid, cards, runs, out } = input;
  const into = INTO[side];
  const goal = { x: end.x - DIRS[into][0] * endRun, y: end.y - DIRS[into][1] * endRun };
  const x0 = Math.min(trunk.x, goal.x) - margin;
  const x1 = Math.max(trunk.x, goal.x) + margin;
  const y0 = Math.min(trunk.y, goal.y) - margin;
  const y1 = Math.max(trunk.y, goal.y) + margin;
  const near = (k: Box) => k.x - clear < x1 && k.x + k.w + clear > x0 && k.y - clear < y1 && k.y + k.h + clear > y0;
  const boxes = solid.filter(near);
  const margins = cards.filter(near).map((k) => grow(k, clear - 0.01));
  const level: Array<{ at: number; lo: number; hi: number }> = [];
  const upright: Array<{ at: number; lo: number; hi: number }> = [];
  for (const r of runs) {
    if (Math.max(r.a.x, r.b.x) < x0 || Math.min(r.a.x, r.b.x) > x1 || Math.max(r.a.y, r.b.y) < y0 || Math.min(r.a.y, r.b.y) > y1) continue;
    if (Math.abs(r.a.y - r.b.y) < 0.01) level.push({ at: r.a.y, lo: Math.min(r.a.x, r.b.x), hi: Math.max(r.a.x, r.b.x) });
    else upright.push({ at: r.a.x, lo: Math.min(r.a.y, r.b.y), hi: Math.max(r.a.y, r.b.y) });
  }
  const moreX = [...boxes.flatMap((k) => [k.x - clear, k.x + k.w + clear]), ...upright.flatMap((r) => [r.at - lane, r.at + lane]), x0, x1];
  const moreY = [...boxes.flatMap((k) => [k.y - clear, k.y + k.h + clear]), ...level.flatMap((r) => [r.at - lane, r.at + lane]), y0, y1];
  // The channels close to the two ends stay when the grid thins: a narrow gap there may be the only way out.
  const close = (v: number, a: number, b: number) => Math.abs(v - a) <= 2 * clear || Math.abs(v - b) <= 2 * clear;
  const xs = axis([trunk.x, goal.x, ...moreX.filter((v) => v >= x0 && v <= x1 && close(v, trunk.x, goal.x))], moreX, x0, x1);
  const ys = axis([trunk.y, goal.y, ...moreY.filter((v) => v >= y0 && v <= y1 && close(v, trunk.y, goal.y))], moreY, y0, y1);
  const nx = xs.length;
  const ny = ys.length;
  // The cost of each step of the grid, set once: the search reads a step many times.
  const alongX = new Float64Array(nx * ny);
  const alongY = new Float64Array(nx * ny);
  const price = (flat: boolean) => {
    const out = flat ? alongX : alongY;
    const along = flat ? xs : ys;
    const across = flat ? ys : xs;
    const put = (i: number, j: number, v: number) => {
      out[flat ? j * nx + i : i * nx + j] += v;
    };
    for (let j = 0; j < across.length; j++) for (let i = 0; i + 1 < along.length; i++) put(i, j, along[i + 1] - along[i]);
    const block = (list: readonly Box[], v: number) => {
      for (const k of list) {
        const a0 = flat ? k.x : k.y;
        const a1 = a0 + (flat ? k.w : k.h);
        const c0 = flat ? k.y : k.x;
        const c1 = c0 + (flat ? k.h : k.w);
        for (let j = 0; j < across.length && across[j] < c1 - EPS; j++) {
          if (across[j] <= c0 + EPS) continue;
          for (let i = 0; i + 1 < along.length && along[i] < a1 - EPS; i++) if (along[i + 1] > a0 + EPS) put(i, j, v);
        }
      }
    };
    block(boxes, 1e7);
    block(margins, 2e4);
    for (const r of flat ? level : upright)
      for (let j = 0; j < across.length; j++) {
        const gap = Math.abs(r.at - across[j]);
        if (gap >= lane - 0.01) continue;
        // A run ON another line costs as much as a way through a box: the two lines would read as one.
        const cost = gap < 2 ? 1e6 : 4e3;
        for (let i = 0; i + 1 < along.length; i++) if (Math.min(along[i + 1], r.hi) - Math.max(along[i], r.lo) > 1) put(i, j, cost);
      }
    // A crossing counts at the step that passes it.
    for (const r of flat ? upright : level) {
      let i = 0;
      while (i + 1 < along.length && !(r.at > along[i] + 0.01 && r.at <= along[i + 1] + 0.01)) i++;
      if (i + 1 >= along.length) continue;
      for (let j = 0; j < across.length; j++) if (across[j] > r.lo && across[j] < r.hi) put(i, j, 400);
    }
  };
  price(true);
  price(false);
  /** The cost of the step from (ix, iy) in the direction `dir`. */
  const step = (ix: number, iy: number, dir: number) =>
    dir === 0 ? alongX[iy * nx + ix] : dir === 2 ? alongX[iy * nx + ix - 1] : dir === 1 ? alongY[iy * nx + ix] : alongY[(iy - 1) * nx + ix];
  // Dijkstra over (x, y, direction).
  const size = nx * ny * 4;
  const best = new Float64Array(size).fill(Infinity);
  const from = new Int32Array(size).fill(-1);
  const heap: Array<[number, number]> = [];
  const push = (cost: number, state: number) => {
    heap.push([cost, state]);
    for (let i = heap.length - 1; i > 0; ) {
      const up = (i - 1) >> 1;
      if (heap[up][0] <= heap[i][0]) break;
      [heap[up], heap[i]] = [heap[i], heap[up]];
      i = up;
    }
  };
  const pop = (): [number, number] => {
    const top = heap[0];
    const last = heap.pop()!;
    if (heap.length > 0) {
      heap[0] = last;
      for (let i = 0; ; ) {
        let low = i;
        for (const c of [2 * i + 1, 2 * i + 2]) if (c < heap.length && heap[c][0] < heap[low][0]) low = c;
        if (low === i) break;
        [heap[low], heap[i]] = [heap[i], heap[low]];
        i = low;
      }
    }
    return top;
  };
  const tx = xs.indexOf(trunk.x);
  const relax = (cost: number, ix: number, iy: number, dir: number, prev: number) => {
    const state = (iy * nx + ix) * 4 + dir;
    if (cost >= best[state]) return;
    best[state] = cost;
    from[state] = prev;
    push(cost, state);
  };
  const OUT: Record<Side, number> = { right: 0, bottom: 1, left: 2, top: 3 };
  const ty = ys.indexOf(trunk.y);
  if (out) {
    // A lone line leaves its card once, straight out of the side.
    const dir = OUT[out];
    const jx = tx + DIRS[dir][0];
    const jy = ty + DIRS[dir][1];
    if (jx >= 0 && jx < nx && jy >= 0 && jy < ny) relax(step(tx, ty, dir), jx, jy, dir, -2 - ty);
  }
  // The branch leaves the trunk level, to the right or to the left. At the stub, the left would turn back.
  for (let iy = 0; iy < ny && !out; iy++) {
    const y = ys[iy];
    if (y < span.lo - 0.01 || y > span.hi + 0.01) continue;
    const reach = Math.abs(y - trunk.y) * 0.5;
    for (const dir of [0, 2]) {
      const ix = tx + DIRS[dir][0];
      if (ix < 0 || ix >= nx || (dir === 2 && Math.abs(y - trunk.y) < 0.01)) continue;
      relax(reach + step(tx, iy, dir), ix, iy, dir, -2 - iy);
    }
  }
  const gx = xs.indexOf(goal.x);
  const gy = ys.indexOf(goal.y);
  let done = -1;
  let doneCost = Infinity;
  while (heap.length > 0) {
    const [cost, state] = pop();
    if (cost >= doneCost) break;
    if (cost > best[state]) continue;
    const dir = state % 4;
    const cell = (state - dir) / 4;
    const ix = cell % nx;
    const iy = (cell - ix) / nx;
    if (ix === gx && iy === gy && dir !== (into + 2) % 4) {
      // The last run is the same for each way in: only the turn into it differs.
      const total = cost + (dir === into ? 0 : 30);
      if (total < doneCost) {
        done = state;
        doneCost = total;
      }
    }
    for (let next = 0; next < 4; next++) {
      if (next === (dir + 2) % 4) continue;
      const jx = ix + DIRS[next][0];
      const jy = iy + DIRS[next][1];
      // A branch never runs along its own trunk.
      if (jx < 0 || jx >= nx || jy < 0 || jy >= ny || (!out && jx === tx && ix === tx)) continue;
      relax(cost + (next === dir ? 0 : 30) + step(ix, iy, next), jx, jy, next, state);
    }
  }
  if (done < 0) return null;
  const path: Pt[] = [end];
  let state = done;
  for (;;) {
    const cell = Math.floor(state / 4);
    path.push({ x: xs[cell % nx], y: ys[Math.floor(cell / nx)] });
    if (from[state] < 0) break;
    state = from[state];
  }
  path.push({ x: trunk.x, y: ys[-2 - from[state]] });
  return path.reverse();
}

/* ── AMR-25: the line under the pointer ────────────────────────────────── */

export interface HitLine {
  id: string;
  /** The trunk of the line. */
  fan?: string | null;
  points?: readonly Pt[] | null;
  /** Where the branch leaves the trunk. */
  dot?: Pt | null;
  /** A line that lights nothing, such as a tree line. It still wins when it is the nearest, so no line under it lights. */
  inert?: boolean;
}

const distance = (p: Pt, a: Pt, b: Pt) =>
  Math.hypot(Math.max(Math.min(a.x, b.x) - p.x, 0, p.x - Math.max(a.x, b.x)), Math.max(Math.min(a.y, b.y) - p.y, 0, p.y - Math.max(a.y, b.y)));

/** The stub and the trunk of one route, up to its dot, and its branch after the dot. */
function parts(line: HitLine): { shared: Array<[Pt, Pt]>; branch: Array<[Pt, Pt]> } {
  const p = line.points ?? [];
  const shared: Array<[Pt, Pt]> = [];
  const branch: Array<[Pt, Pt]> = [];
  let past = !line.dot;
  for (let i = 1; i < p.length; i++) {
    const a = p[i - 1];
    const b = p[i];
    const d = line.dot;
    if (!past && d && distance(d, a, b) < 0.01) {
      shared.push([a, d]);
      branch.push([d, b]);
      past = true;
    } else (past ? branch : shared).push([a, b]);
  }
  return { shared, branch };
}

/**
 * AMR-25. The lines that a pointer at `p` stands on, within `tol`. On a stub or
 * a trunk: every line of that trunk. On a branch or a lone line: its one line.
 * On an inert line, or on nothing: none. It
 * reads the points, so no edge takes pointer events and a drag still pans.
 */
export function linesAt(lines: readonly HitLine[], p: Pt, tol: number): string[] {
  let on: { gap: number; ids: string[]; whole: boolean; fan?: string | null; inert?: boolean } | null = null;
  for (const line of lines) {
    const { shared, branch } = parts(line);
    const trunk = Math.min(Infinity, ...shared.map(([a, b]) => distance(p, a, b)));
    const own = Math.min(Infinity, ...branch.map(([a, b]) => distance(p, a, b)));
    const gap = Math.min(trunk, own);
    const whole = Boolean(line.dot) && trunk <= own;
    if (gap > tol) continue;
    // Two branches of one trunk on one run: the pointer stands on both, so both light.
    if (on && !whole && !on.whole && !line.inert && !on.inert && line.fan && line.fan === on.fan && Math.abs(gap - on.gap) < 0.01) {
      on.ids.push(line.id);
      continue;
    }
    // The nearest line wins. At the same distance, a trunk wins over a branch.
    if (on && (gap > on.gap || (gap === on.gap && !whole))) continue;
    on = { gap, whole, fan: line.fan, inert: line.inert, ids: line.inert ? [] : whole ? lines.filter((l) => l.fan === line.fan).map((l) => l.id) : [line.id] };
  }
  return on?.ids ?? [];
}
