/**
 * The time zones that "Add a group" offers (TC-4).
 *
 * The list is the one of the Calendar settings. A person here looks for a
 * place or a plain name, and the browser can hold an old one: Chrome says
 * Asia/Calcutta. So each row shows its plain name first, and the search finds
 * it. The zone in use comes first, because "India" also finds the towns of
 * Indiana.
 */

import { zoneOptions } from "@/app/calendar/lib/zoneChoices";
import type { SelectOption } from "@/components/ui/SelectButton";

import { zoneName } from "./words";

/** The name of today, for a zone that a browser lists under its old one. */
const NOW_CALLED: Readonly<Record<string, string>> = { "Asia/Calcutta": "Kolkata" };

export function phoneZones(inUse: string, nowMs: number = Date.now()): SelectOption[] {
  const options = zoneOptions(inUse, nowMs).map((o) => {
    const plain = zoneName(o.value);
    return {
      ...o,
      label: plain === o.label ? o.label : `${plain} (${o.label})`,
      keywords: [o.keywords, plain, NOW_CALLED[o.value]].filter(Boolean).join(" "),
    };
  });
  return [...options.filter((o) => o.value === inUse), ...options.filter((o) => o.value !== inUse)];
}
