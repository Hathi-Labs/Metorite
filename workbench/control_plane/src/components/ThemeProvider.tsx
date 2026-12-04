"use client";

/**
 * ThemeProvider — the appearance runtime.
 *
 * Renders nothing. Five jobs, all side effects:
 *
 *   1. Read the member's stored preferences into the store on mount. The boot
 *      script has already applied them to the DOM; this is what tells React
 *      about them.
 *   2. Fetch the organisation's defaults so a member who has never opened
 *      Settings still gets the company look, and cache them locally so the
 *      boot script can apply them on the next load with no flash.
 *   3. Bind the appearance scope to the account `useAccess()` names
 *      (`lib/theme/scope.ts`). When the pointer disagreed, the store and
 *      the colour mode re-read at once. So it mounts INSIDE `AccessProvider`.
 *   4. Copy each colour-mode change made in THIS tab into the tab's own
 *      scope. next-themes writes only its bare `theme` key, and one watcher
 *      here covers every caller of `setTheme`. A mode that arrived from
 *      another tab is not copied (`lib/theme/storage.ts`).
 *   5. After the bind and the org defaults, read the member's server copy of
 *      the appearance once, and apply a field that differs
 *      (`lib/theme/syncAppearance.ts`, PKG-20). The browser copy stays the
 *      first paint, and a member change in this page wins. THEME-1: after
 *      the read, a new member who never answered gets "Light or dark?"
 *      (`lib/theme/modeQuestion.ts`).
 *
 * ⚠️ A third job — preloading the active theme's icon pack — went with the
 * theming engine on 2026-08-31. There is one pack, it ships in the bundle,
 * and there is nothing to fetch.
 *
 * The name is kept: it is what `layout.tsx` mounts, and "appearance
 * provider" would be a rename for its own sake in a diff already deleting an
 * engine.
 */

import { useEffect, useRef, useState } from "react";
import { useTheme } from "next-themes";
import { useAccess } from "@/components/AccessProvider";
import { DESIGN_REFRESH } from "@/lib/designRefresh";
import { defaultModeFor } from "@/lib/theme/defaultMode";
import { holdModeQuestion, settleModeQuestion } from "@/lib/theme/modeQuestion";
import { reconcileAppearanceScope } from "@/lib/theme/scope";
import { themeStorage, watchAppearanceStorage } from "@/lib/theme/storage";
import { useAppearanceStore } from "@/lib/theme/store";
import { noteMemberMode, startAppearanceSync } from "@/lib/theme/syncAppearance";
import type { AppearanceSettings, ThemeMode } from "@/lib/theme/types";

export default function ThemeProvider() {
  const hydrate = useAppearanceStore((s) => s.hydrate);
  const rehydrate = useAppearanceStore((s) => s.rehydrate);
  const setOrgDefaults = useAppearanceStore((s) => s.setOrgDefaults);
  const { theme, setTheme } = useTheme();
  const { access, loading } = useAccess();
  const email = access.email ?? null;
  const orgId = access.organization?.id ?? null;
  const joinedAt = access.joined_at ?? null;
  const [org, setOrg] = useState<AppearanceSettings["org"] | null>(null);
  // True once the org defaults answered or failed, so the sync knows the lock.
  const [orgSettled, setOrgSettled] = useState(false);
  // ⚠️ Out of the bind's deps on purpose (review round 2, P1). next-themes
  // gives `setTheme` a new identity when another tab's `storage` event
  // changes the mode. In the deps, that re-ran the bind, and two tabs on two
  // accounts moved the pointer back and forth and swapped their modes.
  const setThemeRef = useRef(setTheme);
  useEffect(() => {
    setThemeRef.current = setTheme;
  }, [setTheme]);

  // Hear the other tabs first: a moved pointer makes this tab passive, and a
  // mode another tab chose is not copied into this tab's scope.
  useEffect(() => watchAppearanceStorage(), []);

  useEffect(() => {
    hydrate();
  }, [hydrate]);

  // ⚠️ ORDER MATTERS. React runs these effects in the order written. The mode
  // copy runs BEFORE the bind on mount, so it writes the mode the boot script
  // read back into the scope it came from. Written after the bind, it would
  // copy the old account's mode into the new account's scope.
  // THEME-1: with the design refresh flag, the copy skips a default that
  // next-themes shows when nothing is saved (`choiceOnly`), and a paint of
  // the member's default (`paintOnly`). Only a choice or a server copy saves.
  const themeRef = useRef(theme);
  useEffect(() => {
    themeRef.current = theme;
    if (theme) themeStorage.mirrorMode(theme, DESIGN_REFRESH ? { choiceOnly: true } : undefined);
  }, [theme]);

  // Once for each identity: the deps are the account and nothing else.
  // `joinedAt` arrives with the identity, in the same answer of `/auth/me`.
  useEffect(() => {
    if (loading) return;
    // THEME-1: show a default and do not save it.
    const paint = (m: ThemeMode) => {
      if (themeRef.current !== m) themeStorage.paintOnly(m);
      setThemeRef.current(m);
    };
    reconcileAppearanceScope(email, orgId, {
      rehydrate,
      setMode: (m) => setThemeRef.current(m),
      // THEME-1 (task 4966): with the design refresh flag on, an account with
      // no saved mode paints the member's default, keyed on the join date
      // (`defaultMode.ts`). The flag off passes nothing, as before.
      ...(DESIGN_REFRESH
        ? {
            fallbackMode: defaultModeFor(joinedAt),
            paintMode: paint,
            // The sign-up answer is the member's own choice: send it to the
            // server copy too (PKG-20). A default is not a choice.
            onChosen: (m: ThemeMode) => noteMemberMode(m),
          }
        : {}),
    });
    // THEME-1: hold "Light or dark?" until the server read below settles.
    if (DESIGN_REFRESH) holdModeQuestion({ email, organizationId: orgId, joinedAt });
  }, [loading, email, orgId, joinedAt, rehydrate]);

  // The org defaults land only after the bind, or they would be cached in the
  // scope of the account the pointer named before it moved.
  useEffect(() => {
    if (!loading && org) setOrgDefaults(org);
  }, [loading, org, setOrgDefaults]);

  // PKG-20: the server copy, once for each account, after the bind above and
  // after the org defaults (an org that locks the density keeps it). Written
  // after both effects, so React runs it after them in the same commit.
  // THEME-1: the question opens only after this read settles, so its close
  // can never write over a server copy that the read has not applied yet.
  useEffect(() => {
    if (loading || !orgSettled) return;
    const facts = { email, organizationId: orgId, joinedAt };
    void startAppearanceSync(email, orgId, { setMode: (m) => setThemeRef.current(m) }).then((read) => {
      if (DESIGN_REFRESH) settleModeQuestion(facts, read, (m) => setThemeRef.current(m));
    });
  }, [loading, orgSettled, email, orgId, joinedAt]);

  useEffect(() => {
    const controller = new AbortController();
    fetch("/api/settings/appearance", { signal: controller.signal })
      .then((r) => (r.ok ? r.json() : null))
      .then((data: AppearanceSettings | null) => {
        if (data?.org) setOrg(data.org);
        setOrgSettled(true);
      })
      .catch(() => {
        // Signed out, offline, or the gateway is down — the cached org
        // defaults the boot script already applied remain in force. An
        // abort on unmount settles nothing: the provider is gone.
        if (!controller.signal.aborted) setOrgSettled(true);
      });
    return () => controller.abort();
  }, []);

  return null;
}
