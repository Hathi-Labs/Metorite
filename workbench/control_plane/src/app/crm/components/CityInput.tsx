"use client";

/**
 * The City box of the Place group (CRX 11a-c, `crm_complete.md` section 18).
 *
 * The member types a city and the hits of `GET /crm/places/lookup?q=` open under the box. A pick
 * fills the city, the state and the country. Free text stays legal: a city that the list does not
 * hold is still saved as typed. The list is the shared `OptionList`, driven by the box with the
 * keys of `SearchPicker` (Down, Up, Enter, Escape), so no control is hand-rolled.
 *
 * The search waits 200 ms after the last key (M17), and an older answer never shows. A search that
 * fails shows one muted line and the box keeps working. It sends the country when one is picked.
 */
import { useEffect, useId, useRef, useState } from "react";

import { Input } from "@/components/ui/Input";
import OptionList, { optionId, type OptionRow } from "@/components/ui/OptionList";
import { pickerKey, SEARCH_WAIT_MS } from "@/components/ui/SearchPicker";

import * as api from "../lib/api";
import { cityHint, wantsCityLookup, type CityHit } from "../lib/places";

export const CITY_LIST_FAILED = "The city list did not load. Type the city.";
export const CITY_LIST_EMPTY = "No city of that name. Keep what you typed.";

export default function CityInput({
  value,
  country,
  disabled = false,
  onType,
  onPick,
}: {
  value: string;
  /** The country picked on the form, or "" for any. */
  country: string;
  disabled?: boolean;
  onType: (text: string) => void;
  onPick: (hit: CityHit) => void;
}) {
  const listId = useId();
  const [box, setBox] = useState<HTMLDivElement | null>(null);
  const [asking, setAsking] = useState(false);
  const [hits, setHits] = useState<CityHit[]>([]);
  const [failed, setFailed] = useState(false);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  // Only a key of the member opens the list, so a stored city draws none on mount.
  const typedRef = useRef(false);

  useEffect(() => {
    if (!typedRef.current || !wantsCityLookup(value)) {
      setHits([]);
      setFailed(false);
      return;
    }
    const stop = new AbortController();
    const timer = setTimeout(() => {
      api
        .lookupPlace({ q: value.trim(), country: country || undefined }, stop.signal)
        .then((answer) => {
          if (stop.signal.aborted) return;
          setHits(answer.cities ?? []);
          setFailed(false);
          setActive(-1);
        })
        .catch(() => {
          if (stop.signal.aborted) return;
          setHits([]);
          setFailed(true);
        });
    }, SEARCH_WAIT_MS);
    return () => {
      stop.abort();
      clearTimeout(timer);
    };
  }, [value, country]);

  const rows: OptionRow[] = hits.map((h, i) => ({
    id: `${i}:${h.name}:${h.country_code}`,
    label: h.name,
    description: cityHint(h),
  }));
  const listOpen = open && !disabled && typedRef.current && wantsCityLookup(value);

  function pick(index: number) {
    const hit = hits[index];
    if (!hit) return;
    setOpen(false);
    setActive(-1);
    onPick(hit);
  }

  return (
    <div ref={setBox}>
      <Input
        inputSize="sm"
        role="combobox"
        aria-label="City"
        aria-autocomplete="list"
        aria-expanded={listOpen}
        aria-controls={listOpen ? listId : undefined}
        aria-activedescendant={listOpen && active >= 0 ? optionId(listId, active) : undefined}
        value={value}
        maxLength={100}
        autoComplete="off"
        disabled={disabled}
        onChange={(event) => {
          typedRef.current = true;
          setOpen(true);
          onType(event.target.value);
        }}
        onBlur={() => setOpen(false)}
        onKeyDown={(e) => {
          const out = pickerKey(e.key, { open, listOpen, active, count: rows.length });
          if (out.kind === "none") {
            if (e.key === "Escape" && listOpen) {
              e.preventDefault();
              e.stopPropagation();
              setOpen(false);
            }
            return;
          }
          e.preventDefault();
          if (out.kind === "open") setOpen(true);
          else if (out.kind === "move") setActive(out.active);
          else {
            e.stopPropagation();
            pick(out.index);
          }
        }}
      />
      <OptionList
        anchor={box}
        open={listOpen}
        id={listId}
        label="Cities"
        rows={rows}
        active={active}
        onPick={pick}
        onHover={setActive}
        status={failed ? CITY_LIST_FAILED : null}
        emptyText={CITY_LIST_EMPTY}
        maxHeight={208}
      />
    </div>
  );
}
