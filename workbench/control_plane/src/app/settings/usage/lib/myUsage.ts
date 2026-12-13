/**
 * myUsage: the rules of `/settings/usage`, the member's own usage page
 * (ORG-USAGE-3a, `launch_surface.md` §12, D273).
 *
 * The read is `GET /api/me/usage` (`lib/useMyUsage.ts`). The page computes no
 * figure. It draws the row that the gateway counted, with the formatters of
 * the admin Usage tab (`organization/lib/usageTable.ts`), so a member reads
 * the same words and the same numbers as an admin.
 *
 * Fence: `myUsage.test.tsx`.
 */

import type { StatData } from "@/components/ui/StatTile";
import {
  appNames,
  creditCell,
  lastActiveCell,
  windowLabel,
  type UsageReport,
} from "@/app/settings/organization/lib/usageTable";
import type { MyUsage } from "@/lib/useMyUsage";

/**
 * The notice line, word for word (D273 point 4, §12.1). An admin reads the
 * counts of each member, so each member reads this line on their own page.
 */
export const USAGE_NOTICE = "Admins can see your usage counts, never your messages.";

/** A 404 of the own read: the flag does not hold the org. */
export const OFF_LINE = "Your usage counts are not on for your company.";

/** A 401 of the own read: the session ended. */
export const SIGNED_OUT_LINE = "Your session has ended. Sign in again to see your usage counts.";

/** A 403 of the own read: the access of the member is not active. */
export const INACTIVE_LINE =
  "Your account is not active in this company, so this page cannot show your usage counts. Ask an admin of your company.";

/** The five tiles, in the order of the admin table's columns. */
export function myUsageTiles(usage: MyUsage): StatData[] {
  const { row, window } = usage;
  const credits = creditCell(row.credits);
  return [
    { label: "Days active", value: row.days_active, unit: `of ${window.days}`, icon: "CalendarCheck" },
    { label: "Questions asked", value: row.questions, icon: "MessageSquare" },
    {
      label: "AI used",
      value: credits,
      unit: row.credits === null ? "" : "credits",
      icon: "Sparkles",
    },
    { label: "Apps used", value: row.apps.length, icon: "LayoutGrid" },
    { label: "Last active", value: lastActiveCell(row.last_active), icon: "Clock" },
  ];
}

/** The line under the tiles that names the apps, or says there was none. */
export function appsLine(usage: MyUsage): string {
  const apps = usage.row.apps;
  if (apps.length === 0) return "You used no app in these 7 days.";
  return `Apps you used: ${appNames(apps)}.`;
}

/** The days of the window, as the admin tab writes them. */
export function myWindowLabel(usage: MyUsage): string {
  // `windowLabel` reads only the window of a report.
  return windowLabel({ window: usage.window } as UsageReport);
}
