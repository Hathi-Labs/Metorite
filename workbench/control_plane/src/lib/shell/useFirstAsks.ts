"use client";

/**
 * The first asks of this member (`firstAsksModel.ts`, WS-OB OB-10), for the two
 * places that show them: the empty chat and My Day. Behind the flag of the Get
 * started card (`getStartedCardOn`), so one flip turns on the whole rung.
 *
 * `null`: no asks, so the caller keeps its own list. `undefined`: a read is
 * still out, so the caller draws nothing yet (`asksState`).
 */
import { useMemo, useSyncExternalStore } from "react";

import { useAccess } from "@/components/AccessProvider";
import type { StarterPill } from "@/lib/starterPills";

import { asksState, firstAskPills } from "./firstAsksModel";
import { getStartedCardOn, getStartedCardOnServer } from "./getStartedFlag";
import { useShellPrefs } from "./shellPrefs";

const noSubscribe = () => () => {};

export function useFirstAsks(wanted: boolean): StarterPill[] | null | undefined {
  const flag = useSyncExternalStore(noSubscribe, getStartedCardOn, getStartedCardOnServer);
  const { access, loading } = useAccess();
  const shell = useShellPrefs();
  const state = asksState({
    on: wanted && flag,
    accessLoading: loading,
    shellLoading: shell.loading,
    shellEnabled: shell.enabled,
    answered: shell.stored?.answered,
  });
  const preset = shell.layout.preset.id;
  return useMemo(
    () => (state === "waiting" ? undefined : state === "ready" ? firstAskPills(preset, access) : null),
    [state, preset, access],
  );
}
