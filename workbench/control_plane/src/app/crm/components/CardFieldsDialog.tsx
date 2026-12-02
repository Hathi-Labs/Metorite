"use client";

/**
 * Which fields a board card shows (CRM-X8b). The rules are in
 * `lib/boardShape.ts`. Each box saves at once, as the Columns dialog does.
 */

import { useState, type ReactNode, type RefObject } from "react";

import Button from "@/components/ui/Button";
import Checkbox from "@/components/ui/Checkbox";
import Input from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";

import {
  CARD_FIELDS,
  MAX_CARD_CUSTOM,
  chosenCustomCount,
  customCardKey,
  shownCardFields,
  toggleCardField,
} from "../lib/boardShape";
import { fieldMatches, pickable, type FieldDef } from "../lib/fields";
import type { BoardShapeControl } from "../lib/useBoardShape";

/** A list this long gets a search box. */
const SEARCH_FROM = 8;

/** Why a box of the custom fields is disabled. */
export const CARD_FULL_TIP = `A card shows ${MAX_CARD_CUSTOM} more fields at most. Clear one first.`;

export default function CardFieldsDialog({
  control,
  defs,
  onClose,
  returnFocusTo,
}: {
  control: BoardShapeControl;
  defs: FieldDef[] | null;
  onClose: () => void;
  /** The control that gets focus on close, when the opener is gone. */
  returnFocusTo?: RefObject<HTMLElement | null>;
}) {
  return (
    <Modal
      open
      onClose={onClose}
      finalFocus={returnFocusTo}
      title="Card fields"
      description="Each card shows its name. An overdue activity and a missing lost reason always show. This browser keeps your choice."
      size="sm"
      closeLabel="Close card fields"
      className="max-h-[85vh]"
    >
      <CardFieldList control={control} defs={defs} />
    </Modal>
  );
}

export function CardFieldList({
  control,
  defs,
}: {
  control: BoardShapeControl;
  defs: FieldDef[] | null;
}) {
  const { entity, shape, change } = control;
  const [query, setQuery] = useState("");
  const shown = shownCardFields(entity, shape.cardFields, defs);
  const custom = pickable(defs);
  const full = chosenCustomCount(shape.cardFields, defs) >= MAX_CARD_CUSTOM;

  const box = (key: string, label: string, off = false): ReactNode => (
    <li key={key}>
      <label
        className={`flex items-center gap-2 py-1 text-xs ${off ? "cursor-not-allowed text-muted-foreground" : "text-foreground"}`}
        title={off ? CARD_FULL_TIP : undefined}
      >
        <Checkbox
          checked={shown.has(key)}
          disabled={off}
          className="disabled:bg-muted"
          aria-label={label}
          onChange={() =>
            change({ cardFields: toggleCardField(entity, shape.cardFields, key, defs) })
          }
        />
        <span className="min-w-0 flex-1 truncate">{label}</span>
      </label>
    </li>
  );

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="min-h-0 flex-1 overflow-y-auto p-4">
        <ul>{CARD_FIELDS[entity].map((field) => box(field.key, field.label))}</ul>
        {custom.length > 0 ? (
          <div role="group" aria-label="More fields" className="mt-2 border-t border-border pt-2">
            <p className="pb-1 text-xs text-muted-foreground">
              More fields, {MAX_CARD_CUSTOM} at most
            </p>
            {custom.length > SEARCH_FROM ? (
              <Input
                icon="Search"
                inputSize="sm"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Find a field"
                aria-label="Find a field"
              />
            ) : null}
            <ul>
              {custom
                .filter((def) => fieldMatches(def, query))
                .map((def) => {
                  const key = customCardKey(def.key);
                  return box(key, def.label, full && !shown.has(key));
                })}
            </ul>
          </div>
        ) : null}
      </div>
      <div className="flex shrink-0 justify-end border-t border-border p-3">
        <Button
          variant="ghost"
          size="sm"
          disabled={shape.cardFields === null}
          onClick={() => change({ cardFields: null })}
        >
          Use the standard fields
        </Button>
      </div>
    </div>
  );
}
