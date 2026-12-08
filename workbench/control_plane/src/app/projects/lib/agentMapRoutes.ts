/**
 * AMR-24. The routes of the dispatch lines of the Agents map.
 *
 * A dispatch line is an orthogonal polyline from the card of the dispatcher to
 * the card of the target. The code is pure and has no DOM, so the same input
 * gives the same routes.
 *
 * AMR-25 (task 5125, owner ask): the lines of one dispatcher and one kind share
 * ONE exit point and ONE trunk in a clear vertical band. Each agent has one
 * branch, a level run from the trunk to its own entry point. Two dispatchers
 * never share a trunk lane. No port sits at mid-height, where the handles of
 * the tree lines sit.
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
  /** AMR-25: the kind of the line. Lines of two kinds never share a trunk. */
  kind?: string;
}

export interface Route {
  points: RoutePoint[];
  /** AMR-25: the id of the trunk. Lines of one trunk share their stub and their lane. */
  fan: string;
  /** AMR-25: where the branch leaves the trunk, when the trunk holds more than one line. */
  dot?: RoutePoint;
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
/** Exit ports start at this part of the height of a card: below the tree handle. */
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

/** The lines of one dispatcher and one kind, on one side of its card. They share one trunk. */
interface Trunk {
  id: string;
  a: MapNode;
  lines: RouteLine[];
  /** True when the lines leave by the right edge of the dispatcher. */
  rightExit: boolean;
  /** The key of the band that holds the lane. */
  band: string;
  /** The left x of the band, before any grouped shift. */
  bandLeft: number;
  yExit: number;
  lane: number;
}

/** The y of each entry port of a card, one for each line, in the order of the dispatchers. */
function entryYs(lines: readonly RouteLine[], byId: Map<string, MapNode>): Map<string, number> {
  const byCard = new Map<string, RouteLine[]>();
  for (const l of lines) byCard.set(l.to, [...(byCard.get(l.to) ?? []), l]);
  const ys = new Map<string, number>();
  for (const [id, list] of byCard) {
    const card = byId.get(id)!;
    const pitch = Math.min(PORT_PITCH, ENTRY_BAND / list.length);
    const ordered = [...list].sort((p, q) => byId.get(p.from)!.y - byId.get(q.from)!.y || (p.id < q.id ? -1 : 1));
    ordered.forEach((l, i) => ys.set(l.id, card.y + ENTRY_TOP + i * pitch));
  }
  return ys;
}

/** The exit y of each trunk of one card: one point for each kind, below mid-height. */
function placeExits(trunks: readonly Trunk[], byId: Map<string, MapNode>): void {
  const byCard = new Map<string, Trunk[]>();
  for (const t of trunks) byCard.set(t.a.id, [...(byCard.get(t.a.id) ?? []), t]);
  const firstTarget = (t: Trunk) => Math.min(...t.lines.map((l) => byId.get(l.to)!.y));
  for (const list of byCard.values()) {
    const card = list[0].a;
    const pitch = Math.min(PORT_PITCH, (card.h - EXIT_BOTTOM_PAD - EXIT_FROM * card.h) / list.length);
    const ordered = [...list].sort((p, q) => firstTarget(p) - firstTarget(q) || (p.id < q.id ? -1 : 1));
    ordered.forEach((t, i) => (t.yExit = card.y + EXIT_FROM * card.h + i * pitch));
  }
}

/**
 * Give each trunk of one band its own lane, so two dispatchers never share one.
 * The long trunks stand far from the cards that their branches leave for, so a
 * short branch crosses few trunks.
 */
function assignLanes(trunks: Trunk[], span: (t: Trunk) => number): number {
  const ordered = [...trunks].sort(
    (p, q) => (p.rightExit ? span(p) - span(q) : span(q) - span(p)) || p.yExit - q.yExit || (p.id < q.id ? -1 : 1),
  );
  ordered.forEach((t, i) => (t.lane = i));
  return ordered.length;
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
): Map<string, Route> {
  const routes = new Map<string, Route>();
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const kept = lines.filter((l) => byId.has(l.from) && byId.has(l.to));
  if (kept.length === 0) return routes;

  const byTrunk = new Map<string, Trunk>();
  for (const line of kept) {
    const a = byId.get(line.from)!;
    const b = byId.get(line.to)!;
    // Ungrouped, a deeper target takes the clear band at the right of the dispatcher.
    const rightExit = !options.grouped && b.x > a.x;
    const bandLeft = rightExit ? a.x + options.bandFrom : Math.min(a.x, b.x) - options.bandWidth;
    const band = options.grouped ? "grouped" : String(bandLeft);
    const id = `${line.from}|${line.kind ?? ""}|${rightExit ? "r" : band}`;
    const trunk = byTrunk.get(id) ?? { id, a, lines: [], rightExit, band, bandLeft, yExit: 0, lane: 0 };
    trunk.lines.push(line);
    byTrunk.set(id, trunk);
  }
  const trunks = [...byTrunk.values()];
  placeExits(trunks, byId);
  const entries = entryYs(kept, byId);
  const span = (t: Trunk) => {
    const ys = [t.yExit, ...t.lines.map((l) => entries.get(l.id)!)];
    return Math.max(...ys) - Math.min(...ys);
  };

  const bands = new Map<string, Trunk[]>();
  for (const t of trunks) bands.set(t.band, [...(bands.get(t.band) ?? []), t]);
  const laneCount = new Map<string, number>();
  for (const [key, list] of bands) laneCount.set(key, assignLanes(list, span));

  // Grouped, the lanes need room in the gutter between the machines and the sessions.
  let laneX: (t: Trunk) => number;
  if (options.grouped) {
    const count = laneCount.get("grouped") ?? 0;
    const pitch = count * LANE_PITCH > GUTTER_EXTRA_MAX ? Math.max(LANE_PITCH_MIN, GUTTER_EXTRA_MAX / count) : LANE_PITCH;
    const extra = Math.ceil(count * pitch);
    for (const n of nodes) if (SHIFTED.has(n.kind)) n.x += extra;
    laneX = (t) => GROUPED_LANES_AT + t.lane * pitch;
  } else {
    laneX = (t) => {
      const count = laneCount.get(t.band) ?? 1;
      const room = options.bandWidth - 2 * BAND_PAD;
      return t.bandLeft + BAND_PAD + t.lane * Math.max(LANE_PITCH_MIN, Math.min(LANE_PITCH, room / count));
    };
  }

  for (const t of trunks) {
    const x = laneX(t);
    const start = t.rightExit ? t.a.x + t.a.w : t.a.x;
    for (const line of t.lines) {
      const y = entries.get(line.id)!;
      routes.set(line.id, {
        points: [
          { x: start, y: t.yExit },
          { x, y: t.yExit },
          { x, y },
          { x: byId.get(line.to)!.x, y },
        ],
        fan: t.id,
        ...(t.lines.length > 1 ? { dot: { x, y } } : {}),
      });
    }
  }
  return routes;
}
