"use client";

/**
 * The Place group of the record page (CRX rung 11a, `crm_complete.md` section 18).
 *
 * It draws only when the read holds the key `place`, which the gateway adds
 * for an org on `CRM_PLACES_ORGS` alone (`places.attach`). So an org off the
 * flag sees the page of before, with no read of the flag here.
 *
 * - A lead, a contact or a company shows "Bengaluru, Karnataka 560066" and the
 *   district, with "Edit place". The editor is the Place group of the record
 *   form (`PlaceGroup`), and Save sends `place` through the record PATCH.
 * - A deal shows the place of its company, read at query time. It has no
 *   editor: the place belongs to the company.
 * - No place: "No place yet." with "Add a place".
 * - A point that is not the point of its PIN shows a muted hint beside the
 *   place: "Near Gurugram", or "Approximate: Leh district" (`approxNote`).
 * - On `CRM_MAP_ORGS` (`map`, rung 11e) a place with a point also shows a
 *   small still map and "Customers nearby" (`RecordPlaceMap`).
 */

import { useState } from "react";

import Button from "@/components/ui/Button";

import {
  PLACES_CREDIT,
  approxNamesDistrict,
  approxNote,
  formChanged,
  formOf,
  placeBodyAll,
  placeLine,
  placeOf,
  typedKeys,
  type PlaceForm,
} from "../lib/places";
import { placePoint } from "../lib/recordMap";
import type { EntitySlug } from "../lib/types";
import PlaceGroup from "./PlaceGroup";
import RecordPlaceMap from "./RecordPlaceMap";

/** The source of a place, in the words of the page. */
const SOURCE_WORDS: Record<string, string> = {
  pin: "Filled from the PIN code",
  gstin: "Filled from the GSTIN",
  typed: "Typed",
  form: "From a web form",
  import: "From an import",
};

export default function RecordPlace({
  entity,
  record,
  saving,
  locked = false,
  startEditing = false,
  map = false,
  onNearby,
  onPatch,
}: {
  entity: EntitySlug;
  record: Record<string, unknown>;
  saving: boolean;
  /** A mirrored record: Zoho owns it, so the place reads only. */
  locked?: boolean;
  /** Open the editor at once. A test passes it. */
  startEditing?: boolean;
  /** The org has the Map layout (`map` of `GET /crm/mode`). */
  map?: boolean;
  /** "Customers nearby" was pressed (`RecordPlaceMap`). */
  onNearby?: () => void;
  onPatch: (body: Record<string, unknown>) => void | Promise<boolean>;
}) {
  const place = placeOf(record);
  const [editing, setEditing] = useState(startEditing);
  const [form, setForm] = useState<PlaceForm>(() => formOf(place));
  // False while a typed PIN waits for its lookup (`PlaceGroup`).
  const [ready, setReady] = useState(true);
  const ofCompany = entity === "deals";
  const line = placeLine(place);
  const approx = approxNote(place);
  const point = map ? placePoint(place) : null;
  const detail = [
    place?.district && !approxNamesDistrict(place) ? `District: ${place.district}` : null,
    place?.source ? SOURCE_WORDS[place.source] ?? null : null,
  ].filter(Boolean).join(" · ");

  const open = () => {
    setForm(formOf(place));
    setEditing(true);
  };
  const save = async () => {
    // What the screen shows, each input as typed: the gateway stores the same.
    const ok = await onPatch({ place: placeBodyAll(form) });
    // A refusal keeps the editor open with the typed values (the 422 rule).
    if (ok !== false) setEditing(false);
  };

  return (
    <section data-record-place="" className="border-b border-border px-4 py-3">
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-[10px] uppercase tracking-wide text-muted-foreground">
          {ofCompany ? "Place of the company" : "Place"}
        </h3>
        {!ofCompany && !locked && !editing && (
          <Button variant="text" size="none" className="text-xs" disabled={saving} onClick={open}>
            {place ? "Edit place" : "Add a place"}
          </Button>
        )}
      </div>
      {editing ? (
        <div className="mt-2 space-y-2">
          <PlaceGroup
            value={form}
            onChange={setForm}
            disabled={saving}
            showLegend={false}
            initialTyped={typedKeys(place)}
            onReady={setReady}
            initialNote={place?.pin && place.source === "pin" ? `Filled from PIN ${place.pin}` : null}
          />
          <div className="flex flex-wrap justify-end gap-2">
            <Button variant="secondary" size="sm" disabled={saving} onClick={() => setEditing(false)}>
              Cancel
            </Button>
            <Button
              size="sm"
              loading={saving}
              disabled={saving || !ready || !formChanged(formOf(place), form)}
              onClick={() => void save()}
            >
              {saving ? "Saving…" : "Save place"}
            </Button>
          </div>
        </div>
      ) : line ? (
        <div className="mt-1 min-w-0">
          <p className="break-words text-xs text-foreground">
            {line}
            {approx && (
              <span data-place-approx="" className="text-muted-foreground">
                {" · "}
                {approx}
              </span>
            )}
          </p>
          {detail && <p className="break-words text-xs text-muted-foreground">{detail}</p>}
          {point && (
            // Any precision but the PIN's own is approximate, as on the Map layout.
            <RecordPlaceMap
              point={point}
              approximate={place?.precision !== "pin"}
              label={line}
              onNearby={onNearby}
            />
          )}
          {place?.lat !== null && place?.lat !== undefined && (
            <p className="text-[10px] text-muted-foreground">{PLACES_CREDIT}</p>
          )}
        </div>
      ) : (
        <p className="mt-1 text-xs text-muted-foreground">
          {!ofCompany
            ? "No place yet."
            : record.company_id
              ? "The company has no place yet."
              : "The deal names no company, so it has no place."}
        </p>
      )}
    </section>
  );
}
