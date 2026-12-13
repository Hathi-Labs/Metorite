"use client";

/**
 * MapToolCard — the map card of the chat (STU-MAPS MAPS-1b-i, task 6256, D2).
 *
 * Mira's tool `show_map` puts one CUSTOM event `map_card` on the run stream, with the points that
 * the tool checked, the regions, the basemap and the title. `MessageBubble` mounts this file beside
 * `StudioToolCards`, and it draws one card for each event of the message.
 *
 * - The card draws with the one map part, `components/ui/MapView.tsx`, which loads MapLibre on
 *   first use. So the chat bundle does not grow. Its tiles and boundary files come from
 *   `/api/maps` through `fetchTransport`, the transport of a page.
 * - The title row is `RollupHeader` (`CollapsibleCardHeader`), the one look of a chat card.
 * - A card of CRM records takes the colour rule of the CRM Map layout (`lib/maps/records.ts`).
 * - Outline mode asks for no tile. The DataMeet outline, the states and the countries draw.
 *
 * Every rule lives in `lib/maps/card.ts`, and this file only wires it. Fences:
 * `lib/maps/card.test.ts`, `lib/chatCardConformance.test.ts` and `e2e/chat-map-card.spec.ts`.
 */

import { useMemo } from "react";

import RollupCard, { RollupBody, RollupHeader } from "@/components/RollupCard";
import { CARD_FRAME_CLASS } from "@/components/ui/Collapsible";
import MapView from "@/components/ui/MapView";
import { cardColorBy, cardFit, cardLabel, cardNote, cardTitle, mapCardsOf, type MapCard } from "@/lib/maps/card";
import { fetchTransport, shellTokens } from "@/lib/maps/host";

/** The space of one card in the turn, after the other tool cards. */
const SLOT_CLASS = "mt-3 min-w-0";
/** The icon of the card's title row. */
const ICON = "Map";
/** The height of the map in a chat card, in px. */
const HEIGHT = 320;

/** The card of ONE map that the tool drew. */
export function MapToolCard({ card }: { card: MapCard }) {
  const title = cardTitle(card);
  const regions = useMemo(
    () => (Object.keys(card.regions).length ? { values: card.regions } : undefined),
    [card.regions],
  );
  const colorBy = useMemo(() => cardColorBy(card), [card]);
  const fit = useMemo(() => cardFit(card), [card]);
  const note = cardNote(card);
  return (
    <div className={SLOT_CLASS} data-map-tool-card={card.id} data-basemap={card.basemap}>
      <RollupCard id={`map-card:${card.id}`} title={title} icon={ICON} header="own">
        <section aria-label={title} className={CARD_FRAME_CLASS}>
          <RollupHeader />
          <RollupBody className="pt-1.5">
            <MapView
              transport={fetchTransport}
              tokens={shellTokens}
              markers={card.markers}
              regions={regions}
              colorBy={colorBy}
              fit={fit}
              basemap={card.basemap}
              height={HEIGHT}
              label={cardLabel(card)}
            />
            {note ? <p className="mt-1.5 text-xs text-muted-foreground">{note}</p> : null}
          </RollupBody>
        </section>
      </RollupCard>
    </div>
  );
}

/** The map cards of one message, in order. Null when the message has none. */
export default function MapToolCards({
  customEvents,
}: {
  customEvents?: readonly { name: string; value: unknown }[];
}) {
  const cards = useMemo(() => mapCardsOf(customEvents), [customEvents]);
  if (cards.length === 0) return null;
  return (
    <>
      {cards.map((card) => (
        <MapToolCard key={card.id} card={card} />
      ))}
    </>
  );
}
