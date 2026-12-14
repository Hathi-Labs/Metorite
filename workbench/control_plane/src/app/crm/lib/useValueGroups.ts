"use client";

// The read of the value groups (CRX rung 2b, task 6056). `GET /crm/mode` says
// whether they are on, so an org off the flag sends no request. The rules are
// in `valueGroups.ts`.

import { useCachedResource } from "@/lib/useCachedResource";

import { useModeRead } from "./useCrmMode";
import { VALUE_GROUPS_DEALS_KEY, VALUE_GROUPS_KEY, readValueGroups, type ValueGroupsBody } from "./valueGroups";

export type ValueGroupsState = {
  /** True when `CRM_VALUE_GROUPS_ORGS` holds this organization. */
  on: boolean;
  /** True until the first answer of the mode read. */
  unknown: boolean;
  body: ValueGroupsBody | null;
  loading: boolean;
  /** The message of the last failed read, or null. */
  error: string | null;
  refresh: () => void;
};

const readWithDeals = () => readValueGroups(true);
const readPlain = () => readValueGroups();

/** `wanted`: this screen draws the groups. Else only `on` is read. `deals`: with the sources of deals too. */
export function useValueGroups(wanted: boolean, deals = false): ValueGroupsState {
  const mode = useModeRead(true);
  const on = mode.body?.value_groups === true;
  const res = useCachedResource<ValueGroupsBody>(
    on && wanted ? (deals ? VALUE_GROUPS_DEALS_KEY : VALUE_GROUPS_KEY) : null,
    deals ? readWithDeals : readPlain,
  );
  return {
    on,
    unknown: mode.loading,
    body: on && wanted ? (res.data ?? null) : null,
    loading: on && wanted && res.loading,
    error: res.error,
    refresh: res.refresh,
  };
}
