"use client";

/**
 * The lead-conversion mapping of a Native CRM (WS-53 CRM-C6a, spec section
 * 20.9). It is the card of the `field-mapping` section in Native mode.
 *
 * One table for each target entity: Contact, Company and Deal. Each row is a
 * custom lead field and a `SelectButton` with Auto, Skip and the target fields
 * that the gateway says can take its value. A choice writes the whole map
 * through `PUT /crm/conversion-mapping`, and the answer goes into the cache.
 * Each cell saves through `useAction` and shows a `SaveMark` with Undo
 * (CRM-U17b-2c). The write is `mappingSpec` of `../lib/saveUndo.ts`.
 *
 * The page draws this card only for an admin of a Native org whose layout
 * says `studio_admin` (`settingsSections.ts`). The Mirror Field map
 * (`FieldMapCard`, CRM-Q7a) is another card, and this one never draws there.
 * The card does not navigate.
 */

import { useState } from "react";

import Button from "@/components/ui/Button";
import SelectButton from "@/components/ui/SelectButton";
import { SkeletonRows } from "@/components/ui/Skeleton";
import { put as cachePut } from "@/lib/dataCache";
import { useAction, type ActionSpec } from "@/lib/useAction";
import { useCachedResource } from "@/lib/useCachedResource";

import {
  CONVERT_MAPPING_KEY,
  CONVERT_MAPPING_NOTE,
  MAP_ENTITIES,
  MAPPING_READ_FAILED,
  NO_LEAD_FIELDS,
  offersSetToAuto,
  problemText,
  AUTO,
  choiceOf,
  choiceOptions,
  getConversionMapping,
  putConversionMapping,
  tableRows,
  type ConversionMapping,
  type LeadFieldMapping,
  type MapEntity,
  type MappingCell,
  type TargetField,
} from "../lib/convertMapping";
import { restorableChoice } from "../lib/cardSaves";
import { typeLabel } from "../lib/fieldStudio";
import { writeBusy } from "../lib/pipelineSaves";
import { mappingSpec, type CardWrite } from "../lib/saveUndo";
import MarkLine from "./MarkLine";
import { Card } from "./SettingsCards";

/** The card title. The Mirror Field map keeps "Field mapping". */
export const CONVERT_MAPPING_TITLE = "When a lead converts";

/** The save of one cell, to the choice that the admin picked. */
export type CellSave = (field: LeadFieldMapping, entity: MapEntity, choice: string) => ActionSpec<void>;

/** One cell: its lead field, "Set to Auto", the select and the mark. */
function CellRow({
  field,
  cell,
  entity,
  label,
  targets,
  saving,
  save,
}: {
  field: LeadFieldMapping;
  cell: MappingCell;
  entity: MapEntity;
  label: string;
  targets: readonly TargetField[];
  saving: boolean;
  save: CellSave;
}) {
  const action = useAction();
  const busy = writeBusy(saving, action.phase);
  const change = (choice: string) => {
    if (busy || choice === choiceOf(cell)) return;
    void action.run(save(field, entity, choice));
  };
  return (
    <li>
      <div className="grid grid-cols-1 items-center gap-1 sm:grid-cols-[minmax(0,1fr)_auto]">
        <span className="min-w-0 text-xs text-foreground">
          <span className="truncate">{field.label}</span>
          <span className="ml-1.5 text-[10px] text-muted-foreground">{typeLabel(field.type)}</span>
          {cell.problem && (
            <span className="block text-[10px] text-warning">{problemText(cell, targets)}</span>
          )}
        </span>
        <span className="flex flex-wrap items-center gap-1.5">
          {offersSetToAuto(cell) && (
            <Button variant="secondary" size="sm" disabled={busy} onClick={() => change(AUTO)}>
              Set to Auto
            </Button>
          )}
          <SelectButton
            label={`${field.label} to ${label}`}
            value={choiceOf(cell)}
            options={choiceOptions(cell, targets)}
            onChange={change}
            disabled={busy}
            widthClass="w-full sm:w-56"
          />
        </span>
      </div>
      <MarkLine action={action} at="bare" className="sm:justify-end" />
    </li>
  );
}

/** The tables, drawn from a served map. */
export function ConvertMappingView({
  mapping,
  saving,
  save,
}: {
  mapping: ConversionMapping;
  /** A write of this card runs. */
  saving: boolean;
  save: CellSave;
}) {
  return (
    <Card title={CONVERT_MAPPING_TITLE} note={CONVERT_MAPPING_NOTE}>
      {mapping.fields.length === 0 ? (
        <p className="px-4 py-3 text-xs text-muted-foreground">
          {NO_LEAD_FIELDS}
        </p>
      ) : (
        <div className="divide-y divide-border">
          {MAP_ENTITIES.map(({ entity, label }) => (
            <div key={entity} className="px-4 py-3">
              <h3 className="mb-2 text-xs font-semibold text-foreground">
                Lead to {label}
              </h3>
              <ul className="space-y-1.5" aria-label={`Lead to ${label}`}>
                {tableRows(mapping, entity).map(({ field, cell }) => (
                  <CellRow
                    key={field.key}
                    field={field}
                    cell={cell}
                    entity={entity}
                    label={label}
                    targets={mapping.targets[entity]}
                    saving={saving}
                    save={save}
                  />
                ))}
              </ul>
            </div>
          ))}
        </div>
      )}
    </Card>
  );
}

/** The card with its own read and its writes. */
export default function ConvertMappingCard() {
  const res = useCachedResource<ConversionMapping>(
    CONVERT_MAPPING_KEY,
    getConversionMapping,
  );
  const [writes, setWrites] = useState(0);

  // A refused write reads the map again: another admin may have changed it.
  const write: CardWrite = async (work) => {
    setWrites((n) => n + 1);
    try {
      await work();
    } catch (err) {
      res.refresh();
      throw err;
    } finally {
      setWrites((n) => n - 1);
    }
  };

  const save: CellSave = (field, entity, choice) =>
    mappingSpec({
      api: { get: getConversionMapping, put: putConversionMapping },
      write,
      source: field.key,
      label: field.label,
      entity,
      before: restorableChoice(field.mapping[entity]),
      after: choice,
      // The answer of the write is the stored map, so no re-read can fail.
      onMap: (map) => cachePut(CONVERT_MAPPING_KEY, map),
    });

  if (res.data === undefined && res.error === null) {
    return (
      <Card title={CONVERT_MAPPING_TITLE}>
        <SkeletonRows count={4} className="p-4" />
      </Card>
    );
  }
  if (res.data === undefined) {
    return (
      <Card title={CONVERT_MAPPING_TITLE}>
        <div
          role="alert"
          className="flex flex-wrap items-center gap-2 px-4 py-3 text-xs text-muted-foreground"
        >
          <span>
            {MAPPING_READ_FAILED} {res.error}
          </span>
          <Button
            variant="secondary"
            size="sm"
            icon="RefreshCw"
            onClick={res.refresh}
          >
            Retry
          </Button>
        </div>
      </Card>
    );
  }
  return <ConvertMappingView mapping={res.data} saving={writes > 0} save={save} />;
}
