// ── Saved funnels: the choices, the words and the tiles of the Home (CRX 5e) ──
//
// A saved funnel is a saved view of the entity `funnel` (`routes/crm/views.py`,
// with its rules in `saved_funnels.py`). It holds the choices of the Funnel
// screen and no number. A tile reads the funnel again each time.
//
// Pure, so the rules have tests without a browser.

import { orderViews, stableJson, type DirtyState, type SavedView as BaseView } from "@/lib/savedViews";

import { RANGE_OPTIONS, rangeDays, type FunnelBasis, type FunnelChoice, type FunnelQuery, type FunnelReportV2, type FunnelStep, type RangeKey } from "./funnel";
import { ME } from "./filterBar";
import { readToken } from "./valueGroups";

/** What a saved funnel holds. The names are the ones of the wire. */
export type FunnelChoices = {
  pipeline: string;
  chain: boolean;
  range: RangeKey;
  source: string;
  owner: string;
  recorded_only: boolean;
  basis: FunnelBasis;
};

export type FunnelPart = "pipeline" | "owner" | "source";

/** One row of `GET /crm/views?entity=funnel`. */
export type SavedFunnel = BaseView & {
  entity: "funnel";
  filters: FunnelChoices;
  /** This member pinned it to the CRM Home. */
  pinned?: boolean;
  /** Each part that is gone, in words. Only the list says it. */
  problems?: { part: FunnelPart; message: string }[];
  updated_at?: string | null;
};

/** The most funnels on the Home of one member. The server holds the same number. */
export const MAX_PINS = 4;

/** Each choice of the screen when it opens. */
export const FIRST_CHOICES: Omit<FunnelChoices, "pipeline" | "chain"> = {
  range: "90", source: "", owner: "", recorded_only: false, basis: "previous",
};

/** The value of the pipeline picker for a saved funnel (`FunnelChoice.value`). */
export function pickOf(saved: Pick<FunnelChoices, "pipeline" | "chain">): string {
  return saved.chain ? `chain:${saved.pipeline}` : saved.pipeline;
}

/** The message of one part that is gone, or null. */
export function goneText(funnel: Pick<SavedFunnel, "problems"> | null, part: FunnelPart): string | null {
  return funnel?.problems?.find((p) => p.part === part)?.message ?? null;
}

/**
 * The funnel on show for a picked saved funnel. It is the choice of the picker,
 * or null when the pipeline is gone. While the pipelines load, it is the saved
 * one, so the screen never shows another funnel under this name.
 */
export function savedChoice(
  choices: readonly FunnelChoice[],
  funnel: Pick<SavedFunnel, "filters" | "problems">,
): FunnelChoice | null {
  if (goneText(funnel, "pipeline")) return null;
  const value = pickOf(funnel.filters);
  return (
    choices.find((c) => c.value === value) ?? {
      value, label: "", group: "", pipeline: funnel.filters.pipeline, chain: funnel.filters.chain, deal: null,
    }
  );
}

/** Which save control the bar shows. The first funnel can be saved too. */
export function funnelDirty(active: SavedFunnel | null, screen: FunnelChoices | null): DirtyState {
  if (!screen) return active ? "clean" : "blank";
  if (!active) return "unsaved";
  return stableJson(active.filters) === stableJson(screen) ? "clean" : "changed";
}

/** The list with the row that this member saved just now, until the next read holds it. */
export function withFresh(list: readonly SavedFunnel[], fresh: SavedFunnel | null): SavedFunnel[] {
  if (!fresh) return [...list];
  const held = list.find((f) => f.id === fresh.id);
  if (!held) return [...list, fresh];
  return (held.updated_at ?? "") >= (fresh.updated_at ?? "") ? [...list] : list.map((f) => (f.id === fresh.id ? { ...fresh, pinned: f.pinned, problems: f.problems } : f));
}

// ── The tiles of the Home ──────────────────────────────────────────────────

/** The funnels of the Home, in the order of the chips. */
export function pinnedFunnels(list: readonly SavedFunnel[] | null | undefined): SavedFunnel[] {
  return orderViews((list ?? []).filter((f) => f.pinned)).slice(0, MAX_PINS);
}

/**
 * The rows of one tile. A step that no record reached goes, so the tile of a
 * chain stays short. The first row and the last one ("Won") always stay.
 */
export function tileRows(rows: readonly FunnelStep[]): { shown: FunnelStep[]; hidden: number } {
  const shown = rows.filter((r, i) => r.reached > 0 || i === 0 || i === rows.length - 1);
  return { shown, hidden: rows.length - shown.length };
}

/** The link that opens a saved funnel with each choice. */
export function savedFunnelHref(id: string): string {
  return `/crm?tab=reports&funnel=${encodeURIComponent(id)}`;
}

/** The question of a saved funnel. The days of its range are days of `zone`. */
export function savedQuery(saved: FunnelChoices, zone?: string, now: Date = new Date()): FunnelQuery {
  const days = rangeDays(saved.range, now, zone);
  return {
    pipeline: saved.pipeline, chain: saved.chain, from: days.from, to: days.to,
    source: saved.source, owner: saved.owner, recordedOnly: saved.recorded_only,
  };
}

/** "Last 90 days · Trade show · Me · Recorded moves only". */
export function choicesLine(saved: FunnelChoices): string {
  return [
    RANGE_OPTIONS.find((r) => r.value === saved.range)?.label ?? "",
    saved.source ? readToken(saved.source).word : "",
    saved.owner === ME ? "Me" : saved.owner,
    saved.recorded_only ? "Recorded moves only" : "",
  ].filter(Boolean).join(" · ");
}

/** "Leads → Sales", from the answer of the route. The default list of leads is "Leads". */
export function pipelineLine(report: Pick<FunnelReportV2, "pipeline" | "feeds">): string {
  const first = report.pipeline.id === null ? "Leads" : report.pipeline.name;
  return report.feeds ? `${first} → ${report.feeds.name}` : first;
}
