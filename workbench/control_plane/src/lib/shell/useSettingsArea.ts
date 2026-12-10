"use client";

/**
 * The Settings area for the member of this session (AROH-10g, task 6051).
 *
 * `useSettingsAreaGroups()` is the one read of the area. The left list
 * (`SettingsAreaFrame`) and the area page (`SettingsAreaHome`) both call it,
 * so they never disagree.
 *
 * It joins two models: `settingsArea.ts` (the items) and `shellNav.ts` (the
 * links of the account menu). `settingsArea.ts` must not import `shellNav.ts`,
 * because the Aroh sidebar reads it from there.
 *
 * Fence: `src/lib/shell/settingsArea.test.ts`.
 */
import { useAccess } from "@/components/AccessProvider";
import { visibleSections } from "@/lib/nav";
import { settingsAreaGroups, type SettingsAreaGroup } from "@/lib/shell/settingsArea";
import { AGENTS_LINK, ASSISTANT_LINK, type AccountLink } from "@/lib/shell/shellNav";
import { useAgentGuidanceEnabled } from "@/lib/useAgentGuidanceEnabled";
import { useAssistantProfileEnabled } from "@/lib/useAssistantProfileEnabled";

/**
 * The links of the second group, in the order of the account menu: Assistant
 * settings when `opts.assistant` is true, then Agents when `opts.agents` is
 * true. These are the conditions that `accountLinks` has for the two links.
 */
export function settingsAreaLinks(opts: { assistant?: boolean; agents?: boolean } = {}): AccountLink[] {
  return [...(opts.assistant === true ? [ASSISTANT_LINK] : []), ...(opts.agents === true ? [AGENTS_LINK] : [])];
}

/** The groups of the area for this member. An unresolved member gets none. */
export function useSettingsAreaGroups(): SettingsAreaGroup[] {
  const { access, loading } = useAccess();
  const assistant = useAssistantProfileEnabled();
  const agents = useAgentGuidanceEnabled();
  return settingsAreaGroups(
    visibleSections(loading ? null : access.features, access.is_admin),
    settingsAreaLinks({ assistant, agents }),
  );
}
