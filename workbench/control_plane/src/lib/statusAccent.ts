/**
 * The status colour vocabulary — one palette for /projects and /tasks (WS-27ad).
 *
 * Before this module there were three vocabularies and a fact nobody drew:
 *
 *  1. `app/tasks/lib/stageColors.ts` — a real accent system (dot / soft / text /
 *     bar) resolved from the stage NAME, because /tasks' stages are user-typed
 *     and nothing machine-readable exists to key off. Its board columns, list
 *     group headers and status pill all read the same because of it.
 *  2. `app/projects/lib/tags.ts` — a six-name chip palette used for tags only.
 *  3. `pm_task_statuses.color` — stored since migration 146, exposed on the API
 *     as `StatusRow.color`, and **rendered nowhere**: every Projects board
 *     column drew the same `bg-muted`, so a Done lane and a Backlog lane looked
 *     identical while the /tasks board next door was colour-coded.
 *
 * So this is a merge, not a redesign. Both existing palettes were already
 * token-only (`DESIGN_SYSTEM.md` forbids a literal), and the class strings below
 * are theirs — which is what lets /tasks keep rendering byte-identically while
 * gaining a shared home.
 *
 * ## Precedence
 *
 * An accent is resolved by asking, in order, for the most authoritative fact
 * available. Each step exists because one of the two apps has that fact and the
 * other does not:
 *
 *   1. **stored colour** — `status.color`, `tag.color`. Somebody chose it; a
 *      derived hue must never overrule a human.
 *   2. **category** — Projects' six machine-readable values
 *      (`routes/projects/core.py` `STATUS_CATEGORIES`). Projects *knows* what a
 *      lane means; guessing from its name would be worse information.
 *   2b. **CRM stage type** (WS-53 CRM-C2) — `won`, `lost`, `on_hold` and
 *      `ongoing`. The CRM has no category, and its type is the same kind of
 *      fact. The two never both arrive, so their order is free.
 *   3. **name keyword** — /tasks' stages are user-named and have no category, so
 *      "Done"/"Waiting"/"In progress" are read out of the words. The regexes are
 *      ported unchanged from `stageColors.ts`.
 *   4. **positional** — nothing is known, so give neighbouring lanes different
 *      hues. `lastIsDone` additionally paints the final lane green, which is
 *      /tasks' rule (dropping on the last stage completes the task) and NOT
 *      Projects' (where a category already says so).
 *
 * Unknown input never throws and never returns undefined: an unrecognised colour
 * name or category falls through to the next step, and the end of the chain is
 * always a hue. A board that renders no columns because somebody typed a colour
 * we do not know is a worse failure than a grey column.
 */

/**
 * The accent shape /tasks proved, plus the chip pair tags need.
 *
 * Five slots rather than one string because a hue is used five ways and the
 * variations are not derivable from each other: `soft` is a fill behind text,
 * `text` must stay readable ON that fill, `dot` is a solid marker, `bar` is a
 * left border, and `chip` is a self-contained pill whose gray and violet
 * deliberately differ from `soft`+`text` (see CHIP below).
 */
export interface StatusAccent {
  /** The solid marker: a column's cap, the dot beside a label. */
  dot: string;
  /** A faint tinted background for a header strip or pill. */
  soft: string;
  /** A readable text tone on the `soft` background. */
  text: string;
  /** The left border accent of a list group header. */
  bar: string;
  /** A complete pill: background AND text, for a tag or status chip. */
  chip: string;
}

/**
 * The palette, by name.
 *
 * **`gray`, not `grey`.** Both spellings existed — `stageColors` wrote `grey`
 * internally, the database writes `gray` (`146_projects.sql`, `DEFAULT 'gray'`)
 * and so does `TAG_COLORS`. The stored spelling wins, because that is the one a
 * row can contain; `grey` is accepted as an alias so no call site has to care.
 */
export const ACCENT_HUES = [
  "gray",
  "red",
  "amber",
  "green",
  "blue",
  "violet",
] as const;

export type AccentHue = (typeof ACCENT_HUES)[number];

const ACCENTS: Record<AccentHue, StatusAccent> = {
  gray: {
    dot: "bg-muted-foreground/60",
    soft: "bg-muted/40",
    text: "text-muted-foreground",
    bar: "border-l-muted-foreground/40",
    // Deliberately not `soft`+`text`: a tag chip sits on a card and needs a
    // solid-enough fill to read as a chip, which `bg-muted/40` does not give.
    //
    // ⚠️ The ink is `secondary-foreground`, the partner of the fill (WS-53
    // CRM-C2 review). It was `text-muted-foreground`, which measures 4.33 : 1
    // on `--secondary` in light mode, under AA. `contrast.test.ts` measures
    // the pair this slot uses, for every hue, and fails an unmeasured one.
    chip: "bg-secondary text-secondary-foreground",
  },
  red: {
    dot: "bg-destructive",
    soft: "bg-destructive/10",
    text: "text-destructive",
    bar: "border-l-destructive",
    chip: "bg-destructive/10 text-destructive",
  },
  amber: {
    dot: "bg-warning",
    soft: "bg-warning/10",
    text: "text-warning",
    bar: "border-l-warning",
    chip: "bg-warning/10 text-warning",
  },
  green: {
    dot: "bg-success",
    soft: "bg-success/10",
    text: "text-success",
    bar: "border-l-success",
    chip: "bg-success/10 text-success",
  },
  blue: {
    // ⚠️ `--info`, NOT `--primary`. `--primary` is the accent a member picks at
    // Settings → Appearance, so while these read it, "In progress" was not
    // blue — it was whatever colour the viewer chose. Set the accent to green
    // and an active lane became the same colour as Done. Measured 2026-09-03.
    //
    // A status says what is TRUE of the work. An accent says what the member
    // likes. One must not move the other, and `statusAccent.test.ts` now fails
    // if a hue in this map reaches for `primary` again.
    dot: "bg-info",
    soft: "bg-info/10",
    text: "text-info",
    bar: "border-l-info",
    chip: "bg-info/10 text-info",
  },
  violet: {
    // ⚠️ This was `--primary` at 60% opacity, which made it BLUE ONE STEP
    // FAINTER rather than a fifth colour. Two of the five lanes on a
    // positionally-coloured board never differed by hue at all. It has its own
    // token now, so `POSITIONAL` really does hand out four distinct hues.
    dot: "bg-violet",
    soft: "bg-violet/10",
    text: "text-violet",
    bar: "border-l-violet",
    // ⚠️ This was `bg-accent text-accent-foreground` — the tag palette's
    // violet, carried over when `--violet` was minted and never revisited.
    // `--accent` is hsl(27 96% 61%): ORANGE. So the hue named violet drew a
    // violet dot, a violet bar, violet text — and an ORANGE chip. One hue,
    // five slots, and one slot a different colour.
    //
    // Two things it broke. On People → Workload, `PILL_HUE` maps `overloaded`
    // to violet and `at_risk` to amber, so the legend showed a violet dot for
    // Overloaded while the row pill beside it drew orange, indistinguishable
    // from At risk: two of five signals, one colour. And a member who picked
    // "violet" for a tag in Projects got an orange chip.
    //
    // Measured 2026-09-23 by rendering `/people/dashboard` under two accents.
    // It is NOT the member's accent leaking (the pill held still when
    // `--primary` moved) — `--accent` is its own token, which is why the
    // `primary` fence below never saw this.
    //
    // Now the same shape as every other hue, on the token already minted for
    // it. `gray` stays the deliberate exception: `bg-muted/40` is too faint to
    // read as a chip on a card.
    chip: "bg-violet/10 text-violet",
  },
};

/**
 * Spellings a stored value may legitimately use.
 *
 * The second group came in with the CRM (WS-53 CRM-C2). Its stage colour is
 * free text, and its own map accepted these names until this module took it
 * over. So a stored `sky` or `rose` still draws, as the nearest hue here.
 */
export const COLOR_ALIASES: Record<string, AccentHue> = {
  grey: "gray",
  gray: "gray",
  red: "red",
  amber: "amber",
  orange: "amber",
  yellow: "amber",
  green: "green",
  blue: "blue",
  violet: "violet",
  purple: "violet",
  slate: "gray",
  sky: "blue",
  cyan: "blue",
  emerald: "green",
  teal: "green",
  rose: "red",
  pink: "violet",
};

/**
 * Hex colour → hue (PJP-1, D168.2). A saturation under `GRAY_SATURATION` is
 * gray. Otherwise the hue angle picks a band: `[from, to)` in degrees, and
 * red wraps through 0. `skill_projects/hues.py` holds the same numbers, and a
 * parity test holds the two together through a JSON fixture.
 */
export const GRAY_SATURATION = 0.3;
export const HUE_BANDS: ReadonlyArray<{ hue: AccentHue; from: number; to: number }> = [
  { hue: "red", from: 345, to: 15 },
  { hue: "amber", from: 15, to: 65 },
  { hue: "green", from: 65, to: 170 },
  { hue: "blue", from: 170, to: 250 },
  { hue: "violet", from: 250, to: 345 },
];

/** The hue of a `#RGB` or `#RRGGBB` code, or null when the text is not hex. */
export function hueOfHex(value: string): AccentHue | null {
  const m = /^#([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(value.trim());
  if (!m) return null;
  let h = m[1];
  if (h.length === 3) h = h.split("").map((c) => c + c).join("");
  const r = parseInt(h.slice(0, 2), 16) / 255;
  const g = parseInt(h.slice(2, 4), 16) / 255;
  const b = parseInt(h.slice(4, 6), 16) / 255;
  const max = Math.max(r, g, b);
  const min = Math.min(r, g, b);
  const l = (max + min) / 2;
  const d = max - min;
  if (d === 0) return "gray";
  // Round both, as the server does: the two float paths differ in the last
  // bit, and a code on a band edge must land on the same side of it.
  const round6 = (x: number) => Math.round(x * 1e6) / 1e6;
  const sat = round6(d / (1 - Math.abs(2 * l - 1)));
  if (sat < GRAY_SATURATION) return "gray";
  let deg: number;
  if (max === r) deg = 60 * (((g - b) / d) % 6);
  else if (max === g) deg = 60 * ((b - r) / d + 2);
  else deg = 60 * ((r - g) / d + 4);
  if (deg < 0) deg += 360;
  deg = round6(deg);
  for (const band of HUE_BANDS) {
    const inBand =
      band.from < band.to ? deg >= band.from && deg < band.to : deg >= band.from || deg < band.to;
    if (inBand) return band.hue;
  }
  return "red";
}

/**
 * A CRM stage type → hue (WS-53 CRM-C2).
 *
 * The type is a closed CHECK vocabulary (`crm_*_statuses.type`), so it says
 * what a lane means even where nobody chose a colour. That matters most in
 * Mirror mode, where the sync never writes a colour and every row is `gray`.
 * `open` is gray (CRM clean-up 3b, `crm_complete.md`): when a stage has a
 * type, the KIND decides the hue and its words do not. "Discovery Meeting
 * Done" is open, so it is not green. Only a colour that a member chose beats
 * the kind. A stage with no type still falls through to its name.
 */
const STAGE_TYPE_HUES: Record<string, AccentHue> = {
  won: "green",
  lost: "red",
  on_hold: "amber",
  ongoing: "blue",
  open: "gray",
};

/**
 * `pm_task_statuses.category` → hue.
 *
 * **Agrees with `keywordHue` below, lane for lane — that agreement IS the
 * feature.** A category and a name are two ways of learning the same thing, so
 * if they disagreed, the same lane would render one colour in /projects (which
 * has categories) and another in /tasks (which has only names), which is the
 * exact divergence this module exists to end. `test_category_and_keyword_agree`
 * is the fence.
 *
 * It was briefly the other way round: this map was written to match the seeded
 * colours in `routes/projects/tree.py` (`To do` blue, `In progress` amber), and
 * the result was that two of the four default lanes still read differently in
 * the two apps. The seed moved to match this instead — the semantics belong to
 * the token vocabulary, not to whatever four rows a migration happened to
 * insert. `bg-primary` is this UI's "active" tone everywhere else, so
 * `in_progress` is blue; nothing has started in `backlog` or `todo`, so both
 * stay muted.
 *
 * `cancelled` is terminal-and-not-successful, which is what the destructive
 * tone means everywhere else here. `triage` (WS-27u) is the
 * parked-at-the-front-door lane; /tasks has no counterpart, so it takes the one
 * remaining distinct hue freely.
 *
 * ⚠️ `backlog` and `todo` are both gray, so a board carrying both draws two
 * muted lanes side by side. That is /tasks' existing behaviour (its keyword
 * rule maps both words to grey) and matching it is the point of this change,
 * not a regression introduced by it. An owner who wants them distinct now has a
 * working lever for the first time: `status.color` outranks this map, and as of
 * WS-27ad it is actually rendered.
 */
const CATEGORY_HUES: Record<string, AccentHue> = {
  backlog: "gray",
  todo: "gray",
  in_progress: "blue",
  done: "green",
  cancelled: "red",
  triage: "violet",
};

/**
 * Name keywords, ported byte-for-byte from `stageColors.ts`.
 *
 * Unchanged on purpose: /tasks' rendering is driven entirely by these, and
 * "improving" one regex here silently repaints somebody's board. A missing case
 * (there is no `cancel` rule) is a deliberate non-change, not an oversight —
 * adding it would recolour any /tasks stage named "Cancelled".
 */
function keywordHue(name: string): AccentHue | null {
  const n = name.toLowerCase();
  if (/(done|complete|closed|finished|shipped)/.test(n)) return "green";
  if (/(wait|block|hold|paused|stuck)/.test(n)) return "amber";
  if (/(progress|doing|active|working|review|in[\s-]?process)/.test(n))
    return "blue";
  if (/(todo|to[\s-]?do|backlog|new|open|inbox)/.test(n)) return "gray";
  return null;
}

/** Positional fallback hues, in axis order. Keeps early lanes distinct. */
const POSITIONAL: AccentHue[] = ["gray", "blue", "violet", "amber"];

/** Everything either app knows about one lane, tag or status. All optional. */
export interface AccentInput {
  /** A stored colour NAME — `pm_task_statuses.color`, `pm_tags.color`. */
  color?: string | null;
  /** A machine-readable category — Projects' `STATUS_CATEGORIES`. */
  category?: string | null;
  /**
   * A CRM stage type — `open`, `ongoing`, `on_hold`, `won` or `lost`. It
   * comes after the stored colour and before the name (WS-53 CRM-C2).
   */
  stageType?: string | null;
  /** The human-facing name, for axes nobody categorised (/tasks' stages). */
  name?: string | null;
  /** Where this lane sits on its axis, for the positional fallback. */
  index?: number;
  /** How many lanes the axis has. */
  total?: number;
  /**
   * Paint the LAST lane green even without a keyword.
   *
   * /tasks' rule: dropping on the final stage marks the task done, so the final
   * stage IS the done stage. Projects must not inherit it — a lane's meaning
   * there comes from its category, never from where it happens to sit.
   */
  lastIsDone?: boolean;
}

/**
 * The hue for one lane. Exported so the precedence itself is testable without
 * asserting on class strings.
 */
export function resolveHue(input: AccentInput): AccentHue {
  const stored = input.color?.trim().toLowerCase();
  if (stored && stored in COLOR_ALIASES) return COLOR_ALIASES[stored];
  if (stored) {
    const fromHex = hueOfHex(stored);
    if (fromHex) return fromHex;
  }

  const category = input.category?.trim().toLowerCase();
  if (category && category in CATEGORY_HUES) return CATEGORY_HUES[category];

  const stageType = input.stageType?.trim().toLowerCase();
  if (stageType && stageType in STAGE_TYPE_HUES) return STAGE_TYPE_HUES[stageType];

  if (input.name) {
    const keyword = keywordHue(input.name);
    if (keyword) return keyword;
  }

  const index = input.index ?? 0;
  const total = input.total ?? 0;
  if (input.lastIsDone && total > 0 && index === total - 1) return "green";
  return POSITIONAL[Math.abs(index) % POSITIONAL.length];
}

/** The accent for one lane, tag or status. */
export function statusAccent(input: AccentInput): StatusAccent {
  return ACCENTS[resolveHue(input)];
}

/** The accent for a bare hue name — the tag picker's swatch list. */
export function accentForHue(hue: AccentHue): StatusAccent {
  return ACCENTS[hue];
}

/* ── Project run state (WS-27bg / D-PM-27) ─────────────────────────────────
 *
 * A PROJECT's run state is a different axis from a TASK's status, and this is
 * the one module either of them becomes a colour in (rule 4).
 *
 * 🔴 **This map deliberately disagrees with `CATEGORY_HUES` on two hues, and
 * the disagreement is a recorded owner decision (D-PM-27), not a bug.** A task
 * board says `in_progress` in blue and `done` in green; a project tree says
 * *running* in green and *finished* in blue. The owner was shown that cost —
 * the two sit on the same screen — and chose this mapping. **An agent finding
 * it inconsistent should cite D-PM-27 and stop, not repaint it.**
 *
 * 🔴 **It is a CLOSED lookup and must never fall through `resolveHue`.**
 * `keywordHue` maps the literal word `active` → **blue** and `done` → **green**
 * — i.e. routing a run state through the generic resolver yields the exact
 * OPPOSITE of the decision on two of the five states. `projectStateAccent`
 * therefore indexes `ACCENTS` directly. `statusAccent.test.ts` pins the
 * divergence so a future "simplification" into `resolveHue` goes red.
 *
 * **The stored value is not the label.** `active` shows as *Ongoing* and
 * `on_hold` as *Paused* (D-PM-25): R6 forbids renaming a column in place, and
 * `active` is the DEFAULT on every existing row, so the display name lives here
 * — the same split `pm_task_statuses` already has between a free `name` and a
 * machine-readable `category`.
 *
 * **Every state carries a GLYPH as well as a hue.** A dense tree read at a
 * glance, or by somebody who cannot separate green from amber, must not depend
 * on colour alone — so the icon is part of the vocabulary rather than a choice
 * each call site makes.
 */

export interface ProjectStateVisual {
  /** What a human sees. Never the stored value. */
  label: string;
  /** Resolved through this module's own palette — never a class string. */
  hue: AccentHue;
  /** Lucide name for `<Icon name=… />`; the active theme picks the pack. */
  icon: string;
}

export const PROJECT_STATES: Record<string, ProjectStateVisual> = {
  queued: { label: "Queued", hue: "gray", icon: "CircleDashed" },
  active: { label: "Ongoing", hue: "green", icon: "CircleDot" },
  on_hold: { label: "Paused", hue: "amber", icon: "CirclePause" },
  stopped: { label: "Stopped", hue: "red", icon: "CircleStop" },
  done: { label: "Done", hue: "blue", icon: "CircleCheck" },
};

/**
 * The run states in lifecycle order — what a picker offers.
 *
 * ⚠️ Mirrors `routes/projects/core.RUN_STATES`. It deliberately does NOT carry
 * `archived`: that is the other axis (D-PM-25), reached by the archive action,
 * and offering it in a run-state picker is how the two-facts-one-column defect
 * this decision removed would come back through the UI.
 */
export const PROJECT_STATE_ORDER = [
  "queued",
  "active",
  "on_hold",
  "stopped",
  "done",
] as const;

/** How a run state draws, or `null` when the value is not one. */
export function projectState(value?: string | null): ProjectStateVisual | null {
  const key = value?.trim().toLowerCase();
  return (key && PROJECT_STATES[key]) || null;
}

/**
 * The accent for a project run state.
 *
 * Falls back to `gray` rather than throwing: a row carrying a value this client
 * does not know (an older row, a newer server) should draw a neutral dot, not
 * blank the tree — the same "unknown input never throws" rule `resolveHue`
 * follows at the end of its chain.
 */
export function projectStateAccent(value?: string | null): StatusAccent {
  const state = projectState(value);
  return ACCENTS[state ? state.hue : "gray"];
}

/* ── Project health (WS-39 LP-1a, `project_management_app.md` §14.2a) ──────
 *
 * The health of a project UPDATE: how the lead says the project goes. A
 * fourth axis, beside a task's status, a project's run state and an agent's
 * state, and this is still the one module it becomes a colour in (rule 4).
 * It is a CLOSED lookup, like `PROJECT_STATES`, and never goes through
 * `resolveHue`, because "track" and "risk" are no keyword of that chain.
 *
 * The three values map onto existing hues of this palette, and add none:
 * On track is green (`--success`), At risk is amber (`--warning`) and Off
 * track is red (`--destructive`). Each also carries a glyph and its words, so
 * the chip never depends on colour alone.
 */

export interface ProjectHealthVisual {
  /** What a person reads. Never the stored value. */
  label: string;
  hue: AccentHue;
  /** Lucide name for `<Icon name=… />`. */
  icon: string;
}

export const PROJECT_HEALTHS: Record<string, ProjectHealthVisual> = {
  on_track: { label: "On track", hue: "green", icon: "CircleCheck" },
  at_risk: { label: "At risk", hue: "amber", icon: "TriangleAlert" },
  off_track: { label: "Off track", hue: "red", icon: "CircleX" },
};

/** How a health draws, or `null` when the value is not one. */
export function projectHealth(value?: string | null): ProjectHealthVisual | null {
  const key = value?.trim().toLowerCase();
  return (key && Object.hasOwn(PROJECT_HEALTHS, key) && PROJECT_HEALTHS[key]) || null;
}

/** The chip's class pair (fill and ink) for a health. Unknown is gray. */
export function projectHealthChip(value?: string | null): string {
  const visual = projectHealth(value);
  return ACCENTS[visual ? visual.hue : "gray"].chip;
}

/* ── The state of a milestone (WS-39 EM-6, §13.10.8) ────────────────────────
 *
 * The gateway computes the state and sends its code and its word. This table
 * gives only the hue and the glyph. It is a CLOSED lookup, as `PROJECT_HEALTHS`
 * is, and "At risk" and "On track" draw as they do there.
 */

export const MILESTONE_STATES: Record<string, { hue: AccentHue; icon: string }> = {
  on_track: { hue: "green", icon: "CircleCheck" },
  at_risk: { hue: "amber", icon: "TriangleAlert" },
  late: { hue: "red", icon: "CircleAlert" },
  ready_to_check: { hue: "violet", icon: "ClipboardCheck" },
  met: { hue: "blue", icon: "CircleCheckBig" },
  no_tasks: { hue: "gray", icon: "CircleDashed" },
};

/** The accent of a state code. A milestone with no state is gray. */
export function milestoneStateAccent(code?: string | null): StatusAccent {
  const visual = code && Object.hasOwn(MILESTONE_STATES, code) ? MILESTONE_STATES[code] : null;
  return ACCENTS[visual ? visual.hue : "gray"];
}

/* ── Agent run state (WS-55 EA-12c, `external_agent_access.md` §12.1) ──────
 *
 * The pill on a task that an outside agent works on. A third axis, beside a
 * task's status and a project's run state, and this is still the one module
 * it becomes a colour in (rule 4). It is a CLOSED lookup, like
 * `PROJECT_STATES`, and never goes through `resolveHue`: `keywordHue` reads
 * "working" as blue, and the spec says neutral.
 *
 * The spec names five tones. They map onto this palette as follows:
 * attention is amber, info is blue, error is red. Neutral is the gray CHIP.
 * Muted is the gray `soft` fill with the gray `text`, the faintest pair this
 * palette has. Each state also carries a glyph, so the pill never depends on
 * colour alone.
 */

export interface AgentStateVisual {
  hue: AccentHue;
  /** Draw the gray `soft`+`text` pair, not the chip. Only gray uses it. */
  muted?: boolean;
  /** Lucide name for `<Icon name=… />`. */
  icon: string;
}

/** The key of the Done state of the Agents view in `AGENT_STATES` and `AGENT_MARKS`. */
export const AGENT_DONE_KEY = "lens_done";

/**
 * FORGE-10c: the pill of an agent that stopped before it finished. ⚠️ The key is
 * not a state of the server. The run still reads open, and the read of the
 * stopped agents says that the agent is gone.
 */
export const AGENT_STOPPED_KEY = "agent_stopped";

export const AGENT_STATES: Record<string, AgentStateVisual> = {
  awaiting: { hue: "amber", icon: "MessageCircleQuestion" },
  answered: { hue: "blue", icon: "CircleCheck" },
  working: { hue: "gray", icon: "Bot" },
  // Task 1045a: neutral, as working is. The agent still holds the task.
  waiting: { hue: "gray", icon: "Hourglass" },
  queued: { hue: "gray", icon: "CircleDashed" },
  stale: { hue: "gray", muted: true, icon: "CirclePause" },
  stopping: { hue: "gray", muted: true, icon: "CircleStop" },
  failed: { hue: "red", icon: "CircleAlert" },
  // AMR-4: a session whose last run completed, drawn by the Agents view only.
  // ⚠️ The key is not a state of the server. A `completed` run keeps the gray
  // chip on every surface outside `AGENT_LENSES_ORGS`.
  // FORGE-W8: the Ready chip of a card (`AgentReady.tsx`) uses this look too.
  // Ready is a finished run, so it needs no new colour.
  [AGENT_DONE_KEY]: { hue: "green", icon: "CircleCheck" },
  // The icon and the warning tone of the head of the run block.
  [AGENT_STOPPED_KEY]: { hue: "amber", icon: "CircleAlert" },
};

/**
 * AMR-4: the fill of the small mark of an agent state, the square of a session
 * and the part of a sub-agent bar (`agent_coordination.md` §3.12.9). Tokens
 * only. The Agents view draws it beside the word of the state, never in place
 * of it: each mark carries a name.
 */
export const AGENT_MARKS: Record<string, string> = {
  awaiting: "bg-warning",
  failed: "bg-destructive",
  working: "bg-primary",
  waiting: "bg-primary/40",
  stale: "bg-muted-foreground/35",
  [AGENT_DONE_KEY]: "bg-success/50",
};

/**
 * AMR-5c (task 4162): the border of a working card of the Agents map. It is
 * still, and it takes the accent of the working mark (`AGENT_MARKS.working`).
 * It is 2 px, as each agent edge is, so a change of state never moves a card.
 */
export const AGENT_WORKING_BORDER = "border-2 border-primary";

/** The fill of the mark of a state. An unknown state reads as idle. */
export function agentMarkFill(value?: string | null): string {
  const key = value?.trim().toLowerCase();
  return (key && Object.hasOwn(AGENT_MARKS, key) && AGENT_MARKS[key]) || AGENT_MARKS.stale;
}

/**
 * AMR-9: the stroke of a baton line of the Agents map, by agent state. Tokens
 * only. A late baton reads as `awaiting` (amber), a stuck one as `failed`
 * (red). Any other state draws the neutral line of the map.
 */
export const AGENT_LINES: Record<string, string> = {
  awaiting: "var(--warning)",
  failed: "var(--destructive)",
};

/** The stroke of a baton line. An unknown or calm state is the neutral line. */
export function agentLineStroke(value?: string | null): string {
  const key = value?.trim().toLowerCase();
  return (key && Object.hasOwn(AGENT_LINES, key) && AGENT_LINES[key]) ||
    "color-mix(in srgb, var(--muted-foreground) 70%, transparent)";
}

/** How an agent state draws, or `null` when the value is not one. */
export function agentStateVisual(value?: string | null): AgentStateVisual | null {
  const key = value?.trim().toLowerCase();
  return (key && AGENT_STATES[key]) || null;
}

/**
 * LIMIT-1c (`agent_coordination.md` §3.12.20): a run or a session that waits
 * on the Claude limit of its machine. It is a mark beside the agent state,
 * never a state of `AGENT_STATES`. Red, because only a person can fix it. The
 * glyph and the words say it too.
 */
export const AGENT_PAUSED_LIMIT: AgentStateVisual = { hue: "red", icon: "CirclePause" };

/** The class pair (fill and ink) of the "Paused: limit" chip. */
export function agentPausedLimitChip(): string {
  return ACCENTS[AGENT_PAUSED_LIMIT.hue].chip;
}

/** The pill's class pair (fill and ink) for an agent state. Unknown is gray. */
export function agentStateChip(value?: string | null): string {
  const visual = agentStateVisual(value);
  const accent = ACCENTS[visual ? visual.hue : "gray"];
  return visual?.muted ? `${accent.soft} ${accent.text}` : accent.chip;
}

/* ── Process flow state (STU-D8, `ai_studio.md` §5.1) ───────────────────────
 *
 * The Process flow block shows where a workflow run stands. A step and a run each
 * read as one of these words, and this is the one place such a word becomes a hue.
 * The glyph and the word say the state too, so colour is never the only signal.
 */

export type FlowState = "idle" | "queued" | "running" | "ok" | "failed" | "skipped" | "waiting";

export interface FlowStateVisual {
  hue: AccentHue;
  /** The plain word for a person, never the raw status of the engine. */
  word: string;
  /** Lucide name for `<Icon name=… />`. */
  icon: string;
  /** Draw the gray `soft`+`text` pair, not the chip. */
  muted?: boolean;
}

export const FLOW_STATES: Record<FlowState, FlowStateVisual> = {
  idle: { hue: "gray", word: "Not run", icon: "Circle", muted: true },
  queued: { hue: "gray", word: "Queued", icon: "CircleDashed" },
  running: { hue: "blue", word: "Running", icon: "Loader2" },
  ok: { hue: "green", word: "Done", icon: "CircleCheck" },
  failed: { hue: "red", word: "Failed", icon: "CircleAlert" },
  skipped: { hue: "gray", word: "Skipped", icon: "CircleSlash", muted: true },
  waiting: { hue: "amber", word: "Waiting", icon: "CirclePause" },
};

/** The pill's class pair (fill and ink) for a flow state. */
export function flowStateChip(state: FlowState): string {
  const visual = FLOW_STATES[state];
  const accent = ACCENTS[visual.hue];
  return visual.muted ? `${accent.soft} ${accent.text}` : accent.chip;
}

/* ── Pull request chip (WS-55 EA-13d, `external_agent_access.md` §12.2 item 2) ──
 *
 * The chip on a card that names one pull request of the task and its CI. This
 * is still the one module where a status becomes a tone (rule 4). The card
 * descriptor (`taskCard.pullRequestChip`) asks here, and `TaskMeta` is the only
 * file that turns the tone into a class. The words of the chip carry the state
 * too, so the tone is never the only signal.
 *
 * The rule (EA3-41): a merged pull request takes the done tone, which is the
 * green of a finished lane. Failing checks take danger. Pending checks take
 * the warning tone. Every other chip takes muted, so an open pull request with
 * passing checks stays quiet and one that needs a person is the one that shows.
 */

/** The tone names of the chip. `taskCard.MetaTone` holds the same four. */
export type PrChipTone = "success" | "danger" | "warning" | "muted";

/** The `state` of a pull request reference (`pm_task_refs.state`). */
export type PrState = "open" | "draft" | "merged" | "closed";

/** The `checks_state` of a reference (migration 282). Null: never read. */
export type PrChecksState = "pending" | "passing" | "failing" | "none";

/** The glyph and the word of each state. The icon is a Lucide name. */
export const PR_STATES: Record<PrState, { icon: string; word: string }> = {
  open: { icon: "GitPullRequest", word: "Open" },
  draft: { icon: "GitPullRequestDraft", word: "Draft" },
  merged: { icon: "GitMerge", word: "Merged" },
  closed: { icon: "GitPullRequestClosed", word: "Closed" },
};

/** How a pull request chip draws, by its state and its checks. */
export function prChipTone(
  state?: string | null,
  checksState?: string | null,
): PrChipTone {
  if (state === "merged") return "success";
  // A merged or closed pull request has no live checks to report.
  if (state === "closed") return "muted";
  if (checksState === "failing") return "danger";
  if (checksState === "pending") return "warning";
  return "muted";
}
