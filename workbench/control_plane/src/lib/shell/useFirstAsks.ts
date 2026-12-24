"use client";

/**
 * The first asks of this member (`firstAsks.ts`, WS-OB OB-10), for the two
 * places that show them: the empty chat and My Day. Behind the flag of the Get
 * started card (`getStartedCardOn`), so one flip turns on the whole rung.
 *
 * `null`: no asks, so the caller keeps its own list. `undefined`: the layout or
 * the access read is still out. A caller then draws nothing, because a list
 * that changes under the cursor sends the wrong words.
 */
import { useMemo, useSyncExternalStore } from "react";

import { useAccess } from "@/components/AccessProvider";
import type { StarterPill } from "@/lib/starterPills";

import { firstAskPills } from "./firstAsks";
import { getStartedCardOn, getStartedCardOnServer } from "./getStartedFlag";
import { useShellPrefs } from "./shellPrefs";

const noSubscribe = () => () => {};

export function useFirstAsks(wanted: boolean): StarterPill[] | null | undefined {
  const flag = useSyncExternalStore(noSubscribe, getStartedCardOn, getStartedCardOnServer);
  const { access, loading } = useAccess();
  const shell = useShellPrefs();
  const on = wanted && flag;
  const waiting = on && (loading || shell.loading);
  // "Skip for now" is an answer too: the layout then holds the role's preset.
  const answered = on && !waiting && shell.enabled && (shell.stored?.answered ?? null) !== null;
  const preset = shell.layout.preset.id;
  return useMemo(
    () => (waiting ? undefined : answered ? firstAskPills(preset, access) : null),
    [waiting, answered, preset, access],
  );
}
