import type { ReactNode } from "react";

import SettingsAreaFrame from "@/lib/shell/SettingsAreaFrame";

/**
 * Approvals joins the Settings area of the Aroh look (AROH-10g,
 * `aroh_look.md` §8.4). In a Metorite build the frame returns the page alone.
 */
export default function ApprovalsLayout({ children }: { children: ReactNode }) {
  return <SettingsAreaFrame>{children}</SettingsAreaFrame>;
}
