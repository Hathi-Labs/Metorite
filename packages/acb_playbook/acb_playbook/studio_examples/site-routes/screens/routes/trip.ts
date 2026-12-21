/** A place, as a `geo` field holds it. */
export interface Place {
  lat: number;
  lng: number;
}

/** One trip: the fields of data/trip.json, with the record id. */
export interface Trip {
  id: string;
  title?: string;
  from_place?: Place | null;
  to_place?: Place | null;
  distance_m?: number | null;
  drive_time?: number | null;
  line?: string | null;
}

/** The two ends of a trip, or an empty list when one end is missing. A route needs both. */
export function endsOf(trip: Pick<Trip, "from_place" | "to_place">): Place[] {
  return trip.from_place && trip.to_place ? [trip.from_place, trip.to_place] : [];
}

/** The next pick on the map: the first click starts a route, the second ends it, and the third starts again. */
export function nextPick(picked: Place[], place: Place): Place[] {
  return picked.length === 1 ? [picked[0], place] : [place];
}
