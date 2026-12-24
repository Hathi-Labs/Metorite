"use client";

/**
 * The picker of a company or a contact (WS-53 CRM-U16, `crm_platform.md`
 * section 20.20).
 *
 * One control for the New deal form, the New contact form, the Company row of
 * a deal and "Add contact" on the Related tab. It is ONE box: the member
 * types, the hits open in a list right under the box, and a pick closes it.
 * It is the shared `SearchPicker` (`components/ui/SearchPicker.tsx`, REL-R3),
 * which the Studio relation field uses too. Nothing is hand-rolled.
 *
 * Keys, with the focus in the box: Down and Up move through the hits, Enter
 * picks the hit that is marked, and Escape closes the list. A pointer pick
 * keeps the focus in the box.
 *
 * The search is debounced and calls the list route of the target. With a
 * `companyId`, a contact search shows that company's contacts first. It also
 * lists them before the member types, and any other contact stays pickable.
 * When a value is held, the list ends with one "Clear" row. With no value it
 * has none.
 *
 * It only reads. The write belongs to the screen that holds the picker, and
 * that screen does not draw the picker in Mirror mode.
 */

import SearchPicker, { searchRows } from "@/components/ui/SearchPicker";
import type { OptionRow } from "@/components/ui/OptionList";
import { searchHits, type Pick, type PickerTarget } from "../lib/recordPicker";
import { LOOKUP_WAIT_MS, SEARCH_FAILED } from "./FieldInput";

/** The icon of a hit of the target. */
const iconOf = (target: PickerTarget): string => (target === "organizations" ? "Building2" : "User");

/** The rows of the list: the hits, then "Clear" when a value is held. */
export function pickerRows(
  target: PickerTarget,
  hits: readonly Pick[],
  value: Pick | null,
): OptionRow[] {
  return searchRows(hits, value, iconOf(target), true);
}

export default function RecordPicker({
  target,
  label,
  plural,
  value,
  onChange,
  companyId = null,
  companyName = null,
  disabled = false,
  autoFocus = false,
  id,
}: {
  target: PickerTarget;
  /** The name of the entity as the CRM calls it: "Company", "Contact". */
  label: string;
  /** Its plural, for the placeholder: "companies". Defaults to the label. */
  plural?: string;
  value: Pick | null;
  onChange: (next: Pick | null) => void;
  /** Contacts only. Its contacts are listed first. */
  companyId?: string | null;
  /** The name of that company, for the hint under the box. */
  companyName?: string | null;
  disabled?: boolean;
  /** Focus the box on mount, which opens the list. */
  autoFocus?: boolean;
  id?: string;
}) {
  const narrow = target === "contacts" ? companyId : null;
  const plain = (plural ?? label).toLowerCase();
  return (
    <SearchPicker
      id={id}
      label={label}
      aria-label={`Search for ${label.toLowerCase()}`}
      placeholder={`Search ${plain}…`}
      // The first list of a company does not wait. Any other contact stays pickable.
      search={(q) => searchHits(target, q, narrow)}
      searchKey={`${target}:${narrow ?? ""}`}
      searchEmpty={Boolean(narrow)}
      value={value}
      onChange={onChange}
      clearable
      icon={iconOf(target)}
      wait={LOOKUP_WAIT_MS}
      errorText={() => SEARCH_FAILED}
      note={narrow ? (companyName ? `Contacts at ${companyName} come first.` : "Contacts at this company come first.") : null}
      disabled={disabled}
      autoFocus={autoFocus}
    />
  );
}
