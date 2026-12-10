"use client";

// LCJ-7b (task 5882): "Having trouble?" on the side panel of a link row that
// is down or must pair again. It reads the rows of the setup dialog
// (`troubleItems`), so no second list exists. Fence: `linkTrouble.test.tsx`.

import { CollapsibleSection } from "@/components/ui/Collapsible";

import { troubleItems } from "../lib/connectGuide";
import { isLinkRow } from "../lib/connectorLink";
import { BC_KIND, isBcKind } from "../lib/connectorPairing";
import type { Connection } from "../lib/connections";

/** The line that asks for the program text when the admin asks for help. */
export const DIAGNOSTICS_LINE = "When you ask for help, paste the Copy diagnostics text from the program.";

/**
 * True for a link row that the health read marks down (`link_source_down`,
 * `link_no_poll`) or that must pair again (`needs_reconnect`). The server sets
 * these only for an org on the link flag, and the caller checks the flag too.
 */
export function linkNeedsHelp(row: Connection): boolean {
  if (!isLinkRow(row)) return false;
  if (row.status === "needs_reconnect") return true;
  return row.status === "error" && (row.last_error === "link_source_down" || row.last_error === "link_no_poll");
}

export default function LinkTroublePanel({
  row,
  canManage,
  linkOn,
}: {
  row: Connection;
  canManage: boolean;
  linkOn: boolean;
}) {
  if (!canManage || !linkOn || !linkNeedsHelp(row)) return null;
  const items = troubleItems(isBcKind(row.detail?.connector_kind) ? BC_KIND : "tally");
  return (
    <div data-link-trouble="">
      <CollapsibleSection label="Having trouble?" icon="HelpCircle" defaultOpen keepMounted>
        <dl className="flex flex-col gap-2 pt-1">
          {items.map((item) => (
            <div key={item.problem} className="text-xs">
              <dt className="font-medium text-foreground">{item.problem}</dt>
              <dd className="text-muted-foreground">{item.fix}</dd>
            </div>
          ))}
        </dl>
        <p className="pt-2 text-xs text-muted-foreground" data-diagnostics-line="">
          {DIAGNOSTICS_LINE}
        </p>
      </CollapsibleSection>
    </div>
  );
}
