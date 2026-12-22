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
 * - Fix round 2: the note under the map counts the regions that the tool left out, and the chat
 *   keeps the space of the card while this code loads (`MAP_CARD_SLOT_PX` of `lib/maps/card.ts`).
 * - Fix round 1: the map is `cooperative`, so a wheel scrolls the thread and does not zoom the map.
 *   A map of regions fits the filled regions, shows its legend and a readout of the pressed region
 *   (MapView), and the card lists each region with its value, so a keyboard reaches each value.
 *
 * - A road route (MAPS-2 slice B, task 6297): the tool `map_route` puts the same event with a `route`. The
 *   card draws the line with the `routes` of MapView, shows the road distance and the drive time, lists the
 *   steps (at most 20, drawn as text because a road name is outside text) and names the maker of the
 *   route: "Route by openrouteservice (HeiGIT), OpenStreetMap contributors".
 *
 * - A place name (MAPS-3a, task 6251): a card with a point of the place table names GeoNames under the map.
 *
 * Every rule lives in `lib/maps/card.ts`, and this file only wires it. Fences:
 * `lib/maps/card.test.ts`, `lib/chatCardConformance.test.ts` and `e2e/chat-map-card.spec.ts`.
 */

import { useMemo } from "react";

import RollupCard, { RollupBody, RollupHeader } from "@/components/RollupCard";
import { CARD_FRAME_CLASS } from "@/components/ui/Collapsible";
import MapView from "@/components/ui/MapView";
import ShowMore from "@/components/ui/ShowMore";
import {
  cardColorBy, cardFit, cardLabel, cardNote, cardTitle, cardValues, MAP_CARD_HEIGHT, mapCardsOf, type MapCard,
} from "@/lib/maps/card";
import { formatDistance, formatDuration } from "@/lib/maps/format";
import { fetchTransport, shellTokens } from "@/lib/maps/host";
import { compactNumber } from "@/lib/numberFormat.mjs";

/** The space of one card in the turn, after the other tool cards. */
const SLOT_CLASS = "mt-3 min-w-0";
/** The icon of the card's title row. */
const ICON = "Map";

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
  const values = useMemo(() => cardValues(card), [card]);
  const route = card.route;
  const routes = useMemo(() => (route ? [{ id: "route", line: route.line }] : undefined), [route]);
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
              routes={routes}
              fit={fit}
              basemap={card.basemap}
              height={MAP_CARD_HEIGHT}
              label={cardLabel(card)}
              cooperative
              nameRoom
            />
            {route ? (
              <div className="mt-1.5 flex flex-col gap-0.5" data-map-route="">
                <p className="text-sm text-foreground">
                  <span className="font-semibold" data-route-distance="">{formatDistance(route.distanceM)}</span>
                  <span className="text-muted-foreground"> by road · </span>
                  <span data-route-time="">{formatDuration(route.durationS)}</span>
                </p>
                {route.steps.length ? (
                  <ShowMore cap={112} className="mt-0.5">
                    <ol className="list-decimal pl-5 text-xs text-foreground" aria-label="The steps of the route" data-route-steps="">
                      {route.steps.map((s, i) => (
                        <li key={i}>
                          {s.text || s.road}
                          {s.text && s.road ? <span className="text-muted-foreground"> ({s.road})</span> : null}
                          <span className="text-muted-foreground"> · {formatDistance(s.distanceM)}</span>
                        </li>
                      ))}
                    </ol>
                  </ShowMore>
                ) : null}
                {route.moreSteps ? (
                  <p className="text-xs text-muted-foreground">The route has {route.stepCount} steps. The first {route.steps.length} show here.</p>
                ) : null}
                <p className="text-xs text-muted-foreground" data-route-credit="">{route.credit}</p>
              </div>
            ) : null}
            {values.length ? (
              <ShowMore cap={64} className="mt-1.5">
                <ul className="flex flex-wrap gap-x-3 gap-y-0.5 text-xs text-foreground" aria-label="The value of each region" data-map-values="">
                  {values.map((v) => (
                    <li key={v.key}>
                      <span className="text-muted-foreground">{v.name}</span> {compactNumber(v.value)}
                    </li>
                  ))}
                </ul>
              </ShowMore>
            ) : null}
            {note ? <p className="mt-1.5 text-xs text-muted-foreground">{note}</p> : null}
            {card.placesCredit ? (
              <p className="mt-0.5 text-xs text-muted-foreground" data-places-credit="">{card.placesCredit}</p>
            ) : null}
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
