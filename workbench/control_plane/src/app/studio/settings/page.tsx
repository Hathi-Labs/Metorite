"use client";

/**
 * /studio/settings — the settings of Studio for the org (WS-STU J7-UI,
 * `ai_studio_rows/J7.md`). One card today: "Who can write code".
 *
 * It is a sub-page of Studio and not a new app, so `lib/nav.ts` holds no entry
 * for it. The link is on the Studio home. The page sits under the same
 * `/studio` gate as the library: the nav pane `feature` and the `STUDIO_ORGS`
 * switch of the gateway. The card reads the setting, and the gateway answers
 * 403 to a member without the right and 404 to an org outside `STUDIO_ORGS`.
 * The card then shows plain words and no control.
 */

import { AppTopBar } from "@/components/AppTopBar";
import CodeRightCard from "@/components/studio/CodeRightCard";

export default function StudioSettingsPage() {
  return (
    <div className="flex h-full flex-col">
      <AppTopBar title="Studio settings" subtitle="Who can write code" back={{ href: "/studio", label: "Back to Studio" }} />
      <div className="flex-1 overflow-y-auto p-3 sm:p-4">
        <div className="mx-auto flex max-w-2xl flex-col gap-3 sm:gap-4">
          <CodeRightCard />
        </div>
      </div>
    </div>
  );
}
