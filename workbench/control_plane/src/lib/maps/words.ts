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
  /** The credit line. It is always on (CRX rule 7, the ODbL of OpenStreetMap). */
  credit: "DataMeet · Natural Earth · © OpenStreetMap",
  creditLabel: "Map data: DataMeet (India outline CC0, states CC BY 2.5 India), Natural Earth, © OpenStreetMap contributors (ODbL)",
} as const;
