"use client";

/**
 * The short "Ask an agent" of one task (FORGE-9a, `metorite_forge.md` §11.1):
 * a text box that may stay empty, and the machine under it. The rules are in
 * `lib/quickAsk.ts`, and the dialog holds the state.
 *
 * Who does what, and what they see next: a member picks "Ask an agent" in the
 * menu of a card and presses Start. The dialog then says "Request sent".
 */

import { Textarea } from "@/components/ui/Input";

import { type PickPlace, pickKey } from "../lib/agentBlock";
import { BLOCK_COPY } from "../lib/agentBlockCopy";
import type { NotReadyPlace } from "../lib/agentPlaces";
import { MAX_INSTRUCTION } from "../lib/askAgent";
import { PlaceLine, PlaceList } from "./AgentPlacePick";
import { NotReadyFold } from "./NotReadyPlaces";

interface Props {
  places: readonly PickPlace[];
  /** Null while no place takes a start: then only the box shows. */
  place: PickPlace | null;
  text: string;
  onText: (text: string) => void;
  picking: boolean;
  onPicking: (on: boolean) => void;
  onPick: (key: string) => void;
  /** CLD-3b: the list ends with the link that adds a place. */
  addPlace?: boolean;
  /** FORGE-READY: the known computers that take no start now, in one folded line. */
  notReady?: readonly NotReadyPlace[];
  busy: boolean;
}

export function QuickAskFields({ places, place, text, onText, picking, onPicking, onPick, addPlace, notReady = [], busy }: Props) {
  return (
    <div className="space-y-3" data-quick-ask="">
      <label className="block space-y-1">
        <span className="text-muted-foreground">{BLOCK_COPY.boxLabel}</span>
        {/* The placeholder is the text that an empty box sends. */}
        <Textarea
          value={text}
          onChange={(e) => onText(e.target.value)}
          placeholder={BLOCK_COPY.defaultBody}
          rows={3}
          inputSize="sm"
          maxLength={MAX_INSTRUCTION}
          disabled={busy}
        />
      </label>
      {place ? (
        <div className="flex min-h-8 flex-wrap items-center gap-2 text-muted-foreground">
          <PlaceLine
            place={place}
            places={places}
            picking={picking}
            disabled={busy}
            onToggle={() => onPicking(!picking)}
          />
        </div>
      ) : null}
      {place && picking && !busy ? (
        <PlaceList
          places={places}
          placeId={pickKey(place)}
          addPlace={addPlace}
          onPick={(key) => {
            onPick(key);
            onPicking(false);
          }}
        />
      ) : null}
      {picking || places.length === 1 ? <NotReadyFold places={notReady} /> : null}
    </div>
  );
}
