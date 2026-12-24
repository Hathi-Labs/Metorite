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
  busy: "The map is busy. Try again in a minute.",
  signedOut: "Your session ended, or you no longer have access to the map. Sign in again, then try again.",
  checkAgain: "Check again",
  notOn: "Maps are not turned on for this company. An admin can turn them on.",
  moreCredits: "Show all map credits",
  // MAPS-1b-i fix round 1: a map inside a scrolling page, and the legend of the regions.
  wheelHelp: "Use Ctrl + scroll to zoom the map",
  wheelHelpMac: "Use ⌘ + scroll to zoom the map",
  touchHelp: "Use two fingers to move the map",
  legend: "Value of each region",
  pressRegion: "Press a region to read its value",
  fewerCredits: "Show fewer map credits",
} as const;

/**
 * The credit line, always on and always in view (CRX rule 7). Each source is a link, and its title
 * names the licence (`gateway/maps/data/README.md`). The link of OpenStreetMap says
 * "© OpenStreetMap" and opens its copyright page, as the attribution guidelines of the OSMF ask for
 * an ODbL map. A narrow map shows the `short` credits on one line, and a button opens the rest.
 */
export const MAP_CREDITS = [
  { name: "DataMeet", href: "https://github.com/datameet/maps", licence: "DataMeet: the outline of India CC0 1.0, the states CC BY 4.0, the districts CC BY 2.5 India", short: false },
  { name: "Natural Earth", href: "https://www.naturalearthdata.com/", licence: "Natural Earth: the countries, public domain", short: false },
  { name: "Protomaps", href: "https://protomaps.com/", licence: "Protomaps: the street map build and its style, BSD 3-Clause", short: false },
  {
    name: "© OpenStreetMap",
    href: "https://www.openstreetmap.org/copyright",
    licence: "OpenStreetMap contributors: the street map data, ODbL 1.0",
    short: true,
  },
] as const;
