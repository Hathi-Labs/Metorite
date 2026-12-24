"use client";

// ── The words of a relation chip (WS-53 CRM-UI-4) ─────────────────────────
//
// A relation filter holds an id. Its chip names the record, as "Company: Bosch
// India". The name comes from the record route, so the server decides what the
// member can see. The chip shows before the answer, and after a failed read,
// so the member can always remove the filter.

import { useCachedResource } from "@/lib/useCachedResource";

import * as api from "./api";
import { contactName } from "./related";
import { pickerNoun } from "./recordPicker";
import type { EntitySlug } from "./types";
import type { Linked } from "./urlState";
import type { SourceLabels } from "./views";

type Row = Record<string, unknown>;

/** The chip words: the noun of the entity, then the name or what is known. */
export function linkedWord(noun: string, row: Row | undefined, failed: boolean, entity: EntitySlug): string {
  const title = `${noun.charAt(0).toUpperCase()}${noun.slice(1)}`;
  if (!row) return `${title}: ${failed ? "name not read" : "…"}`;
  const name =
    entity === "contacts" ? contactName(row) : String(row.name ?? "").trim() || "Unnamed company";
  return `${title}: ${name}`;
}

const RECORD_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/**
 * Is this id from the address a record id? The name read puts the id in a
 * request path. So a hand-edited address with `../` or any other text must
 * never reach that path. The list still sends it as a query value, and the
 * server refuses it there.
 */
export function readableId(id: string | undefined): id is string {
  return id !== undefined && RECORD_ID.test(id);
}

/** The record of one end of a relation filter. No record id, no request. */
function useLinkedRecord(entity: EntitySlug, id: string | undefined) {
  const key = readableId(id) ? `crm:linked:${entity}:${id}` : null;
  return useCachedResource<Row>(key, () => api.getRecord<Row>(entity, String(id)));
}

export function useLinkedWords(linked: Linked | undefined, labels: SourceLabels | null): Linked {
  const company = useLinkedRecord("organizations", linked?.company_id);
  const contact = useLinkedRecord("contacts", linked?.contact_id);
  const out: Linked = {};
  if (linked?.company_id) {
    out.company_id = linkedWord(
      pickerNoun("organizations", labels), company.data,
      company.error !== null || !readableId(linked.company_id), "organizations",
    );
  }
  if (linked?.contact_id) {
    out.contact_id = linkedWord(
      pickerNoun("contacts", labels), contact.data,
      contact.error !== null || !readableId(linked.contact_id), "contacts",
    );
  }
  return out;
}
