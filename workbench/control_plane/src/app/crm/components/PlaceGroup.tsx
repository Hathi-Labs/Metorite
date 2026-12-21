"use client";

/**
 * The Place group of a record form (CRX rung 11a, `crm_complete.md` section 18).
 *
 * Four inputs: Country, State, City and PIN. Typing a valid PIN of India asks
 * the gateway (`GET /crm/places/lookup?pin=`) and fills each input that the
 * member did not type, at once, with a small "Filled from PIN 560066" note.
 * A typed input keeps its value, as the gateway keeps it on the save
 * (`places.plan_place`). The save sends the four inputs as `place`, and the
 * gateway fills the district and the point.
 *
 * The City box asks `GET /crm/places/lookup?q=` for the cities of what the member types
 * (`CityInput`). A pick fills the city, the state and the country.
 *
 * The note line has one height in each state (M1): empty, looking up, filled,
 * refused with the gateway's words, and failed with "Try again". It is one
 * `role="status"` region (M9). A newer PIN drops the answer of an older one
 * (M17). Shared controls only: `Input`, `SelectButton` and `Button`.
 *
 * ⚠️ Only a PIN that the member typed asks. A stored PIN on mount asks
 * nothing, so "Edit place" never changes a stored city or state by itself, and
 * Save waits for a real edit. Fence: `components/crmPlacesMount.test.ts`.
 */

import { useEffect, useId, useRef, useState } from "react";

import Button from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import SelectButton from "@/components/ui/SelectButton";

import * as api from "../lib/api";
import CityInput from "./CityInput";
import { CrmError } from "../lib/api";
import {
  INDIA,
  INDIA_STATES,
  LOOKING_UP,
  LOOKUP_FAILED,
  PLACES_CREDIT,
  countryOptions,
  editPlace,
  fillFromPin,
  lookupRefusal,
  pickCity,
  pinDigits,
  pinNote,
  wantsLookup,
  type PlaceForm,
  type PlaceKey,
} from "../lib/places";

/** The state of the PIN lookup. */
export type LookupState =
  | { kind: "idle" }
  | { kind: "loading"; pin: string }
  | { kind: "filled"; pin: string }
  | { kind: "refused"; text: string }
  | { kind: "failed"; pin: string };

/** How long the PIN box waits after a key before it asks (M17). */
const LOOKUP_WAIT_MS = 200;

const LABEL = "mb-1 block text-[10px] uppercase tracking-wide text-muted-foreground";

export default function PlaceGroup({
  value,
  onChange,
  disabled = false,
  initialNote = null,
  showLegend = true,
  initialTyped = [],
  onReady,
}: {
  value: PlaceForm;
  onChange: (next: PlaceForm) => void;
  disabled?: boolean;
  /** A note to start with, such as the PIN of a stored place. */
  initialNote?: string | null;
  /**
   * Draw the "Place" legend. The record page has its own heading, so it keeps
   * the legend for a screen reader only.
   */
  showLegend?: boolean;
  /** The inputs that hold a typed value already: a PIN fill keeps them. */
  initialTyped?: readonly PlaceKey[];
  /**
   * False while a typed PIN waits for its lookup, or its lookup failed or was
   * refused. A save then waits, so the screen never sends a place that it does
   * not show.
   */
  onReady?: (ready: boolean) => void;
}) {
  const id = useId();
  const [typed, setTyped] = useState<ReadonlySet<PlaceKey>>(() => new Set(initialTyped));
  // Only a PIN that the member typed asks: a stored one on mount never does.
  const [pinTyped, setPinTyped] = useState(false);
  const [lookup, setLookup] = useState<LookupState>({ kind: "idle" });
  const [retry, setRetry] = useState(0);
  // The form of the moment, for the answer of a lookup that the member typed past.
  const latest = useRef(value);
  latest.current = value;
  const typedRef = useRef(typed);
  typedRef.current = typed;

  const pin = pinDigits(value.pin);
  const asks = pinTyped && wantsLookup(value);
  useEffect(() => {
    if (!asks) {
      setLookup((was) => (was.kind === "idle" ? was : { kind: "idle" }));
      return;
    }
    const stop = new AbortController();
    const timer = setTimeout(() => {
      setLookup({ kind: "loading", pin });
      api
        .lookupPin(pin, stop.signal)
        .then(({ place }) => {
          if (stop.signal.aborted) return;
          onChange(fillFromPin(latest.current, typedRef.current, place));
          setLookup({ kind: "filled", pin });
        })
        .catch((error: unknown) => {
          if (stop.signal.aborted) return;
          if (error instanceof CrmError && error.status === 422) {
            setLookup({ kind: "refused", text: lookupRefusal(error.message, pin) });
          } else {
            setLookup({ kind: "failed", pin });
          }
        });
    }, LOOKUP_WAIT_MS);
    return () => {
      stop.abort();
      clearTimeout(timer);
    };
    // `onChange` is the caller's setter. The lookup runs again for a new PIN only.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [asks, pin, retry]);

  // A typed PIN is ready once its own lookup filled the group.
  const ready = !asks || (lookup.kind === "filled" && lookup.pin === pin);
  useEffect(() => {
    onReady?.(ready);
    // `onReady` is the caller's setter. The flag is what changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready]);

  const set = (key: PlaceKey, next: string) => {
    setTyped((was) => new Set(was).add(key));
    if (key === "pin") setPinTyped(true);
    onChange(editPlace(latest.current, key, next));
  };

  const india = value.country_code === "" || value.country_code === INDIA;
  const stateOptions = [
    { value: "", label: "No state" },
    ...INDIA_STATES.map((name) => ({ value: name, label: name })),
    // A stored state that the list does not hold stays a choice.
    ...(value.state_name && !INDIA_STATES.includes(value.state_name)
      ? [{ value: value.state_name, label: value.state_name }]
      : []),
  ];
  const noteId = `${id}-note`;

  return (
    <fieldset data-place-group="" className="min-w-0 space-y-2" aria-describedby={noteId}>
      <legend className={showLegend ? "mb-1 text-xs font-medium text-foreground" : "sr-only"}>Place</legend>
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        <div className="min-w-0">
          <span className={LABEL} id={`${id}-country`}>
            Country
          </span>
          <SelectButton
            label="Country"
            value={value.country_code}
            options={[{ value: "", label: "No country" }, ...countryOptions()]}
            onChange={(next) => set("country_code", next)}
            disabled={disabled}
            widthClass="w-full"
            filterAbove={10}
            describedBy={`${id}-country`}
          />
        </div>
        <div className="min-w-0">
          <span className={LABEL} id={`${id}-state`}>
            State
          </span>
          {india ? (
            <SelectButton
              label="State"
              value={value.state_name}
              options={stateOptions}
              onChange={(next) => set("state_name", next)}
              disabled={disabled}
              widthClass="w-full"
              filterAbove={10}
              describedBy={`${id}-state`}
            />
          ) : (
            <Input
              inputSize="sm"
              aria-labelledby={`${id}-state`}
              value={value.state_name}
              maxLength={100}
              disabled={disabled}
              onChange={(event) => set("state_name", event.target.value)}
            />
          )}
        </div>
        <label className="block min-w-0">
          <span className={LABEL}>City</span>
          <CityInput
            value={value.city}
            country={value.country_code}
            disabled={disabled}
            onType={(next) => set("city", next)}
            onPick={(hit) => {
              setTyped((was) => new Set(was).add("city").add("country_code").add("state_name"));
              onChange(pickCity(latest.current, hit));
            }}
          />
        </label>
        <label className="block min-w-0">
          <span className={LABEL}>{india ? "PIN code" : "Postal code"}</span>
          <Input
            inputSize="sm"
            value={value.pin}
            maxLength={12}
            inputMode={india ? "numeric" : "text"}
            autoComplete="postal-code"
            placeholder={india ? "e.g. 560001" : undefined}
            aria-invalid={lookup.kind === "refused" || undefined}
            aria-describedby={noteId}
            disabled={disabled}
            onChange={(event) => set("pin", event.target.value)}
          />
        </label>
      </div>
      <PlaceNote
        id={noteId}
        state={lookup}
        idleText={initialNote}
        onRetry={() => setRetry((n) => n + 1)}
      />
      <p className="text-[10px] text-muted-foreground">{PLACES_CREDIT}</p>
    </fieldset>
  );
}

/** The one note line under the group. It keeps one height in each state (M1). */
export function PlaceNote({
  id,
  state,
  idleText = null,
  onRetry,
}: {
  id?: string;
  state: LookupState;
  idleText?: string | null;
  onRetry: () => void;
}) {
  return (
    <div id={id} role="status" className="flex min-h-7 flex-wrap items-center gap-x-2 text-[11px]">
      {state.kind === "loading" ? (
        <span className="text-muted-foreground">{LOOKING_UP(state.pin)}</span>
      ) : state.kind === "filled" ? (
        <span className="text-muted-foreground">{pinNote(state.pin)}</span>
      ) : state.kind === "refused" ? (
        <span className="break-words text-destructive">{state.text}</span>
      ) : state.kind === "failed" ? (
        <>
          <span className="text-destructive">{LOOKUP_FAILED}</span>
          <Button variant="secondary" size="sm" onClick={onRetry}>
            Try again
          </Button>
        </>
      ) : idleText ? (
        <span className="text-muted-foreground">{idleText}</span>
      ) : null}
    </div>
  );
}
