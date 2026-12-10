"use client";

/**
 * The area page of Settings, at `/settings` (AROH-10g, task 6051,
 * `aroh_look.md` §8.4). Only an Aroh build draws it. A Metorite build keeps
 * the redirect of `app/settings/page.tsx`.
 *
 * It lists each item of the area that the member holds, with its one line.
 * The left list only names an item, and this page describes it (§8.2). On a
 * phone this page IS the list of the area (§8.5).
 *
 * Each tile is the one place tile, `CardTile`. The page is flat: no gradient
 * (§7.1, "Inner pages"). It opens with `AppTopBar`, which holds its one title.
 *
 * Fence: `src/lib/shell/settingsArea.test.ts`.
 */
import { useAccess } from "@/components/AccessProvider";
import { AppTopBar } from "@/components/AppTopBar";
import CardTile from "@/components/ui/CardTile";
import { visibleSections } from "@/lib/nav";
import { SETTINGS_AREA_LABEL, settingsAreaItems } from "@/lib/shell/settingsArea";

export default function SettingsAreaHome() {
  const { access, loading } = useAccess();
  const items = settingsAreaItems(visibleSections(loading ? null : access.features, access.is_admin));

  return (
    <div className="flex h-full flex-col">
      <AppTopBar title={SETTINGS_AREA_LABEL} icon="Settings" />
      <div className="min-h-0 flex-1 overflow-y-auto p-4 sm:p-6">
        <div data-settings-items="" className="mx-auto grid max-w-3xl grid-cols-1 gap-3 sm:grid-cols-2">
          {items.map((item) => (
            <CardTile key={item.href} href={item.href} title={item.label} line={item.note} icon={item.icon} />
          ))}
        </div>
      </div>
    </div>
  );
}
