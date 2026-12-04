/**
 * The Embed tab of a saved form (CRM-M10, tasks 4934 and 4942).
 *
 * It shows no code yet. The routes for the code, the link and the QR image come
 * with slice S6, which restores the finished tab from commit aa0021d995.
 */

import { StatusChip } from "@/components/StatusChip";
import { STATUS_WORDS, statusAccentOf } from "../../lib/forms/listModel";
import type { FormStatus } from "../../lib/forms/types";

export const NO_CODE_YET = "The embed code, link and QR code are not available yet.";
export const CLOSED_LINE = "A closed form takes no answers, and it cannot open again.";

export default function EmbedTab({ status }: { status: FormStatus }) {
  return (
    <p className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground" data-forms-embed="">
      <span>This form is</span>
      <StatusChip accent={statusAccentOf(status)} label={STATUS_WORDS[status]} />
      <span>{status === "closed" ? CLOSED_LINE : NO_CODE_YET}</span>
    </p>
  );
}
