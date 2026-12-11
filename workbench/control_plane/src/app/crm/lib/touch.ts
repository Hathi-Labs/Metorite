// Where a lead or a deal came from (CRX rung 2a, task 6055).
//
// Spec: project-docs/specs/crm_complete.md section 5, 2a. The gateway makes the
// words (`routes/crm/touch.py`), and it sends them on the read of ONE record.
// A visitor of a web form picks parts of them. So they are text, never a link.

import { shortDate } from "./format";

type Row = Record<string, unknown>;

export type TouchLine = { label: string; text: string };

const said = (value: unknown): string => (typeof value === "string" ? value.trim() : "");

/** The lines for the top of the card. None for a record with no touch. */
export function touchLines(record: Row | null | undefined): TouchLine[] {
  const touch = record?.touch;
  if (!touch || typeof touch !== "object" || Array.isArray(touch)) return [];
  const { came_from, latest, latest_at } = touch as Row;
  const lines: TouchLine[] = [];
  if (said(came_from)) lines.push({ label: "Came from", text: said(came_from) });
  if (said(latest)) {
    const day = said(latest_at) ? shortDate(said(latest_at)) : "";
    lines.push({ label: "Latest web form", text: day ? `${said(latest)} (${day})` : said(latest) });
  }
  return lines;
}

/** A line that may need a third row on a narrow card (about 50 letters a row). */
export const isLongTouch = ({ label, text }: TouchLine): boolean => label.length + text.length > 84;

/**
 * The answer of a save, with the touch of the record on screen. A save answers
 * with no touch, and no save changes one.
 */
export function keepTouch(shown: Row | null, saved: Row): Row {
  return shown?.touch && shown.id === saved.id && !("touch" in saved)
    ? { ...saved, touch: shown.touch }
    : saved;
}
