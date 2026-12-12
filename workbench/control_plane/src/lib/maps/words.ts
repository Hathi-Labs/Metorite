/**
 * The words of the map part (STU-MAPS 11c, DESIGN_SYSTEM §10). One action has one label on every
 * page that draws a map, so the words live here and not in each caller. A caller sets only the
 * empty words (`emptyText`), because only the caller knows what is empty.
 */
export const MAP_WORDS = {
  loading: "Loading the map…",
  failed: "The map did not load. Check the connection, then try again.",
  retry: "Try again",
  empty: "Nothing to show on the map yet.",
  zoomIn: "Zoom in",
  zoomOut: "Zoom out",
  closeCard: "Close the card",
  tilesFailed: "The street map did not load. Its server did not answer. Try again in a minute.",
} as const;

/**
 * The credit line, always on and always in view (CRX rule 7). Each source is a link. The link of
 * OpenStreetMap says "© OpenStreetMap" and opens its copyright page, as the attribution guidelines
 * of the OSMF ask for an ODbL map.
 */
export const MAP_CREDITS = [
  { name: "DataMeet", href: "https://github.com/datameet/maps" },
  { name: "Natural Earth", href: "https://www.naturalearthdata.com/" },
  { name: "Protomaps", href: "https://protomaps.com/" },
  { name: "© OpenStreetMap", href: "https://www.openstreetmap.org/copyright" },
] as const;
