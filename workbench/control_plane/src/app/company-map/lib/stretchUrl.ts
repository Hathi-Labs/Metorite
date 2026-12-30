/**
 * What a stretch of the Company map shows, in the address (MAP-10, task 7112,
 * `proactive_agent.md` §13.10, "One section, two places").
 *
 * The Company map (`/company-map`) and the "Sales map" of the CRM
 * (`/crm?tab=sales-map`) use this ONE grammar, so a stage of the map opens the
 * CRM with the same split and the same owner filter. It is pure.
 */
import { SPLITS, type MapPick, type Split } from "./companyMap";

export type StretchView = { split: Split; mine: boolean; pick: MapPick | null };

export const STRETCH_START: StretchView = { split: "segment", mine: false, pick: null };

/** `?split=`, `?mine=1`, and `?stage=` or `?leak=`. An unknown value reads as the default. */
export function parseStretch(params: URLSearchParams): StretchView {
  const stage = params.get("stage");
  const leak = params.get("leak");
  return {
    split: SPLITS.find((s) => s.value === params.get("split"))?.value ?? "segment",
    mine: params.get("mine") === "1",
    pick: stage === "enquiries" || stage === "quotes" || stage === "won"
      ? { kind: "stage", key: stage }
      : leak ? { kind: "leak", key: leak } : null,
  };
}

/** Write the view into `params`, without its defaults. Each other parameter stays. */
export function writeStretch(params: URLSearchParams, view: StretchView): void {
  for (const key of ["split", "mine", "stage", "leak"]) params.delete(key);
  if (view.split !== "segment") params.set("split", view.split);
  if (view.mine) params.set("mine", "1");
  if (view.pick) params.set(view.pick.kind, view.pick.key);
}

/** The Sales stretch in its app: the CRM view "Sales map". */
export function salesMapHref(view: StretchView): string {
  const params = new URLSearchParams({ tab: "sales-map" });
  writeStretch(params, view);
  return `/crm?${params.toString()}`;
}
