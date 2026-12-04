/**
 * AMR-24. The routes of the dispatch lines of the Agents map.
 *
 * A dispatch line is an orthogonal polyline from the card of the dispatcher to
 * the card of the target. The code is pure and has no DOM, so the same input
 * gives the same routes. Each line has its own lane in a clear vertical band.
 * Each line has its own port on a card, and no port sits at mid-height, where
 * the handles of the tree lines sit.
 */
import type { MapNode } from "./agentMap";

export interface RoutePoint {
  x: number;
  y: number;
}

export interface RouteLine {
  /** The id of the edge. */
  id: string;
  /** The id of the session node of the dispatcher. */
  from: string;
  /** The id of the session node of the target. */
  to: string;
}

export interface RouteOptions {
  grouped: boolean;
  /** Ungrouped: from the x of a column to the start of its clear band on the right. */
  bandFrom: number;
  /** Ungrouped: the width of the clear band between two columns. */
  bandWidth: number;
}

/** The x step from one lane to the next, when the gutter can grow. */
export const LANE_PITCH = 8;
/** The smallest step that a grown gutter keeps. */
export const LANE_PITCH_MIN = 3;
/** The most that the gutter grows by, before the step shrinks. */
export const GUTTER_EXTRA_MAX = 240;
/** Entry ports start this far below the top of a card. */
const ENTRY_TOP = 14;
/**
 * Exit ports start at this part of the height of a card. Known limit: the exit
 * pitch is min(6, span/n). Beyond about 13 dispatches from ONE card it drops
 * under LANE_PITCH_MIN (3px) and the stubs sit closer than that.
 */
const EXIT_FROM = 0.56;
const PORT_PITCH = 6;
/** The entry ports use this much height, below ENTRY_TOP. */
const ENTRY_BAND = 28;
/** Exit ports run from this part of the height to this far above the bottom. Mid-height stays free for the tree edge. */
const EXIT_BOTTOM_PAD = 4;
/** Grouped: the lanes start this far right of the machine column. */
const GROUPED_LANES_AT = 240;
/** Ungrouped: a lane keeps this far from each side of its band. */
const BAND_PAD = 4;

/** The node kinds that sit right of the machine gutter when the map is grouped. */
const SHIFTED: ReadonlySet<string> = new Set(["session", "task", "quiet", "child"]);

interface Plan {
  line: RouteLine;
  a: MapNode;
  b: MapNode;
  yExit: number;
  yEntry: number;
  /** The key of the band that holds the lane. */
  band: string;
  /** The left x of the band, before any grouped shift. */
  bandLeft: number;
  /** True when the line leaves by the right edge of the dispatcher. */
  rightExit: boolean;
  lane: number;
}

/** The y of each port of one kind on one card, in the order of the other end. */
function portYs(
  lines: readonly RouteLine[],
  cardOf: (l: RouteLine) => MapNode,
  otherOf: (l: RouteLine) => MapNode,
  top: (card: MapNode) => number,
  band: (card: MapNode) => number,
): Map<string, number> {
  const byCard = new Map<string, RouteLine[]>();
  for (const l of lines) byCard.set(cardOf(l).id, [...(byCard.get(cardOf(l).id) ?? []), l]);
  const ys = new Map<string, number>();
  for (const list of byCard.values()) {
    const card = cardOf(list[0]);
    const pitch = Math.min(PORT_PITCH, band(card) / list.length);
    const ordered = [...list].sort((p, q) => otherOf(p).y - otherOf(q).y || (p.id < q.id ? -1 : 1));
    ordered.forEach((l, i) => ys.set(l.id, top(card) + i * pitch));
  }
  return ys;
}

/**
 * Colour the spans of the lines of one band. Two lines share a lane only when
 * their spans stay one pixel apart, and two lines of one source never share one.
 */
function assignLanes(plans: Plan[]): number {
  const span = (p: Plan): [number, number] => [Math.min(p.yExit, p.yEntry), Math.max(p.yExit, p.yEntry)];
  const lanes: Array<{ end: number; sources: Set<string> }> = [];
  const ordered = [...plans].sort(
    (p, q) => span(p)[0] - span(q)[0] || span(p)[1] - span(q)[1] || (p.line.id < q.line.id ? -1 : 1),
  );
  for (const p of ordered) {
    const [start, end] = span(p);
    let k = lanes.findIndex((lane) => start >= lane.end + 1 && !lane.sources.has(p.line.from));
    if (k < 0) {
      lanes.push({ end, sources: new Set() });
      k = lanes.length - 1;
    }
    lanes[k].end = Math.max(lanes[k].end, end);
    lanes[k].sources.add(p.line.from);
    p.lane = k;
  }
  return lanes.length;
}

/**
 * Route the lines. The call moves the nodes of a grouped map right by the room
 * that its lanes need, and it returns one route for each line. A map with no
 * line moves nothing. `nodes` holds every node, and the ids of the lines name
 * session nodes of it.
 */
export function routeDispatchLines(
  nodes: MapNode[],
  lines: readonly RouteLine[],
  options: RouteOptions,
): Map<string, RoutePoint[]> {
  const routes = new Map<string, RoutePoint[]>();
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const kept = lines.filter((l) => byId.has(l.from) && byId.has(l.to));
  if (kept.length === 0) return routes;
  const exits = portYs(kept, (l) => byId.get(l.from)!, (l) => byId.get(l.to)!, (c) => c.y + EXIT_FROM * c.h, (c) => c.h - EXIT_BOTTOM_PAD - EXIT_FROM * c.h);
  const entries = portYs(kept, (l) => byId.get(l.to)!, (l) => byId.get(l.from)!, (c) => c.y + ENTRY_TOP, () => ENTRY_BAND);

  const plans: Plan[] = kept.map((line) => {
    const a = byId.get(line.from)!;
    const b = byId.get(line.to)!;
    // Ungrouped, a deeper target takes the clear band at the right of the dispatcher.
    const rightExit = !options.grouped && b.x > a.x;
    const bandLeft = rightExit ? a.x + options.bandFrom : Math.min(a.x, b.x) - options.bandWidth;
    return {
      line,
      a,
      b,
      yExit: exits.get(line.id)!,
      yEntry: entries.get(line.id)!,
      band: options.grouped ? "grouped" : String(bandLeft),
      bandLeft,
      rightExit,
      lane: 0,
    };
  });

  const bands = new Map<string, Plan[]>();
  for (const p of plans) bands.set(p.band, [...(bands.get(p.band) ?? []), p]);
  const laneCount = new Map<string, number>();
  for (const [key, list] of bands) laneCount.set(key, assignLanes(list));

  // Grouped, the lanes need room in the gutter between the machines and the sessions.
  let laneX: (p: Plan) => number;
  if (options.grouped) {
    const count = laneCount.get("grouped") ?? 0;
    const pitch = count * LANE_PITCH > GUTTER_EXTRA_MAX ? Math.max(LANE_PITCH_MIN, GUTTER_EXTRA_MAX / count) : LANE_PITCH;
    const extra = Math.ceil(count * pitch);
    for (const n of nodes) if (SHIFTED.has(n.kind)) n.x += extra;
    laneX = (p) => GROUPED_LANES_AT + p.lane * pitch;
  } else {
    laneX = (p) => {
      const count = laneCount.get(p.band) ?? 1;
      const room = options.bandWidth - 2 * BAND_PAD;
      return p.bandLeft + BAND_PAD + p.lane * Math.max(LANE_PITCH_MIN, Math.min(LANE_PITCH, room / count));
    };
  }

  for (const p of plans) {
    const x = laneX(p);
    const start = p.rightExit ? p.a.x + p.a.w : p.a.x;
    routes.set(p.line.id, [
      { x: start, y: p.yExit },
      { x, y: p.yExit },
      { x, y: p.yEntry },
      { x: p.b.x, y: p.yEntry },
    ]);
  }
  return routes;
}
