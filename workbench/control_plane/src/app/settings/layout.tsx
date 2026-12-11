import type { ReactNode } from "react";

import SettingsAreaFrame from "@/lib/shell/SettingsAreaFrame";

/**
 * Every Settings route joins the Settings area of the Aroh look (AROH-10g,
 * `aroh_look.md` §8.4). In a Metorite build the frame returns the page alone.
 *
 * ⚠️ This file is the layout of `/settings`. The folder `layout/` beside it
 * is the route `/settings/layout`, the Home layout page.
 */
export default function SettingsLayout({ children }: { children: ReactNode }) {
  return <SettingsAreaFrame>{children}</SettingsAreaFrame>;
}
