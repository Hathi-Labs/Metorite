"use client";

/**
 * The area page of Settings, at `/settings` (AROH-10g, task 6051,
 * `aroh_look.md` §8.4). Only an Aroh build draws it. A Metorite build keeps
 * the redirect of `app/settings/page.tsx`.
 *
 * It lists each item of the area that the member holds, with its one line,
 * and then Assistant settings and Agents under "More".
 * The left list only names an item, and this page describes it (§8.2). On a
 * phone this page IS the list of the area (§8.5).
 *
 * Each tile is the one place tile, `CardTile`, in its row shape: the rows of
 * the Admin section of the mockups. The page is flat: no gradient
 * (§7.1, "Inner pages"). It opens with `AppTopBar`, which holds its one title.
 *
 * Fence: `src/lib/shell/settingsArea.test.ts`.
 */
import { useAccess } from "@/components/AccessProvider";
import { AppTopBar } from "@/components/AppTopBar";
import CardTile from "@/components/ui/CardTile";
import { visibleSections } from "@/lib/nav";
import { SETTINGS_AREA_LABEL, settingsAreaGroups } from "@/lib/shell/settingsArea";
import { useAgentGuidanceEnabled } from "@/lib/useAgentGuidanceEnabled";
import { useAssistantProfileEnabled } from "@/lib/useAssistantProfileEnabled";

export default function SettingsAreaHome() {
  const { access, loading } = useAccess();
  const assistant = useAssistantProfileEnabled();
  const agents = useAgentGuidanceEnabled();
  const groups = settingsAreaGroups(visibleSections(loading ? null : access.features, access.is_admin), {
    assistant,
    agents,
  });

  return (
    <div className="flex h-full flex-col">
      <AppTopBar title={SETTINGS_AREA_LABEL} icon="Settings" />
      <div className="min-h-0 flex-1 overflow-y-auto p-4 sm:p-6">
        <div className="flex max-w-3xl flex-col gap-6">
          {groups.map((group) => (
            <section key={group.id} aria-label={group.label} data-settings-group={group.id}>
              {/* The first group needs no caption: the title bar names it. */}
              {group.id === "settings" ? null : (
                <h2 className="pb-2 text-xs font-medium text-muted-foreground">{group.label}</h2>
              )}
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                {group.rows.map((row) => (
                  <CardTile key={row.href} shape="row" href={row.href} title={row.label} line={row.line} icon={row.icon} />
                ))}
              </div>
            </section>
          ))}
        </div>
      </div>
    </div>
  );
}
