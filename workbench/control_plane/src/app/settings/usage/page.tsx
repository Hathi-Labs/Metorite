"use client";

/**
 * /settings/usage — "Your usage": the member's own usage counts and the
 * notice line (ORG-USAGE-3a, `launch_surface.md` §12, D273).
 *
 * The interaction: a member opens the account menu and picks Your usage.
 * They see their own counts for the last 7 days, and the line "Admins can see
 * your usage counts, never your messages."
 *
 * Open to every member: `canSeePath` lets `/settings/*` through with no
 * feature slug. The gateway's own read (`GET /api/me/usage`) is the one
 * switch. It answers 404 off `MEMBER_USAGE_ORGS`, and then the page says that
 * the counts are not on. The way in is the "Your usage" row of the account
 * menu, which shows only on a 200 of the same read. It is not a nav pane
 * (`launch_surface.md` §2).
 */

import { AppTopBar } from "@/components/AppTopBar";
import { useMyUsageRead } from "@/lib/useMyUsage";

import { MyUsageBody } from "./MyUsageBody";

export default function MyUsagePage() {
  const { state, usage, refresh } = useMyUsageRead();
  return (
    <div className="flex h-full flex-col">
      <AppTopBar
        title="Your usage"
        subtitle={<span className="hidden sm:inline">Your own counts for the last 7 days</span>}
      />
      <div className="flex-1 overflow-y-auto p-4 sm:p-6">
        <MyUsageBody state={state} usage={usage} onRetry={refresh} />
      </div>
    </div>
  );
}
