# STU-MAPS

Tier: HIGH

Gate: AGENT-SAFE for each build. Each flag flip is OWNER-GATE (`enforcement-flip`). The street map file on the box is `deploy-write`. A hosted router, an outside address provider and the server buy are OWNER-GATE

Verified against code at `b29e18ae20` (`origin/main`), 2026-12-12. That head holds `crm_complete.md` §18 (CRX rung 11, task 6236). Task 6235. The spike is commit `7f1ecaa7cd` on the branch `stu-maps-spike`.

**Status (2026-12-29): on Aroh, the routes of MAPS-2 follow the key (task 7196, D270). Ishaan decided: "yes, turn on agent access and map route access". The render writes `MAPS_ROUTE_ORGS=*` only when the secret `maps-ors-api-key` holds a good key.**

The Aroh key is not there yet. Done-when 11 and 13 come before it (`deploy/gcp/MAP_ROUTES.md`). Metorite keeps its own flip.

**Status (2026-12-22): MAPS-3a, a place name in the chat, is on `main` (PR 4759, task 6251). It is dark behind `MAPS_PLACE_ORGS` ("Built (MAPS-3a)"). MAPS-3b, a place in a screen, is BUILT on the branch `maps-3b` (task 6452), dark behind the same flag ("Built (MAPS-3b)").**

**Status (2026-12-21): MAPS-1b-iii, the rule of Mira for a screen, is built on the branch `maps-1b-iii` (task 6432), with D10 of MAPS-2. It is dark behind `MAPS_ORGS` and `STUDIO_CODE_FIRST_ORGS` ("Built (1b-iii)").**

**Status (2026-12-21): MAPS-4, the outside kit, is built on the branch `maps-kit` (task 6252). The map parts of the kit stay dark behind `MAPS_ORGS` and `MAPS_ROUTE_ORGS` ("Built (MAPS-4)").**

**Status (2026-12-21): MAPS-1b-ii, the districts of India, is built on the branch `maps-districts` (task 6298), dark behind `MAPS_ORGS`. City outlines are not built, because no clean source exists ("Built (1b-ii)").**

**Status (2026-12-14): MAPS-2 slice B (D9, task 6297) is built on the branch `maps-2b`, dark. `main` holds CRX 11c and 11c-b (PR 4545 and PR 4558). It holds MAPS-1a-i (PR 4561), MAPS-1a-ii (PR 4570), MAPS-CAP (PR 4579) and MAPS-2 slice A (PR 4586). All are dark, with no live call. MAPS-1b-i (PR 4587) merges with this text.**

The street map file is on the box, and the gateway reads it after `MAPS_PMTILES_PATH` is set (`docs/street_map.md`). The router key is not on the box yet (the owner, through the secrets drop). MAPS-3c, MAPS-5 and MAPS-6 are not built.

The order is CRX 11c (task 6242), then MAPS-1a, MAPS-1b and MAPS-2. Tasks 6249 to 6254 hold MAPS-1 to MAPS-6. MAPS-1 is split: MAPS-1a keeps task 6249, and MAPS-1b has task 6256. `ai_studio.md` §12 records the answer to STU-Q8, and §14 holds the index lines.

## What

A member sees records on a real map, in a Studio app and in the chat. The member gets a road route between two or more points, with the road distance, the drive time and the turns. The app saves the route on a record, so the value stays after the screen closes. Later slices add place search, the outside kit, Google with the key of the org, and our own server for routes.

**The interaction (rung 1).** A member opens a screen of an app that holds a map. The map shows the records as pins. The member clicks two points, and the map draws the route along the roads, with the road distance and the drive time. The member clicks Save, and the record stores the distance, the time and the line. In the chat, a member asks Mira for a map or a route, and a map card shows under her answer.

### What fails today

- No map library is in the product. `maplibre-gl` is not in `workbench/control_plane/package.json`.
- The screen frame cannot fetch. `FRAME_CSP` (`src/lib/theme/sandbox-frame.ts`) holds `default-src 'none'`, `img-src data: blob:` and `connect-src 'none'`, and no `worker-src`. One constant serves each kind of frame, the artifact and the screen.
- So a screen that loads OpenStreetMap tiles from a remote host shows no map. The app "Fibre route length" does this today (HathiLabs, app `c4e71830`, `screens/routes/RouteMap.tsx`).
- The gateway has no tile route, no route lookup and no place search.
- The Integrations card `google-maps` stores `GOOGLE_MAPS_API_KEY` (`routes/integrations.py`). No chat tool reads it, and `tests/unit/test_connector_chat_reach.py` marks `google_maps` as `gap`.
- A `geo` field exists. It holds `{lat, lng}` (`studio_fields._geo`).

## The owner decisions

Items 1 to 3 are on task 6235. Item 4 is on task 6236.

**1. The answer to the plan question** (decision `5ac5b73b`, 2026-12-12), verbatim:

```text
open maps is fine. but we should show route, road information etc. Unless Google can be connected for free basically, different kinds of functionality where, on a map, you want to say, "show location details, routing details from via the road, etc." We should be able to do those things. Even externally, if we create an app using maps, we should be able to connect those things.
```

**2. The update in chat** (2026-12-12, after the plan), verbatim:

```text
things like being able to find the routing and distance between two places by road, not just on the fly, should be possible. Something like the map that we tried to build in the afternoon, where we wanted to find the road distance between two points, should be possible to do.
```

**3. The accepted recommendations** (2026-12-12):

- Open maps first. Google comes later, as an extra, with the key of the company (MAPS-5).
- Our own server for routes and place search costs about $50 to $100 a month. Its buy needs a separate yes from the owner (MAPS-6).
- `worker-src blob:` goes into screen frames only. The spike proved it (below).
- No charge to customers now. Each org has a cap of 2,000 lookups a day.
- The first rung is MAPS-1 and MAPS-2 together. A route result is a value that an app saves on a record, not only a line on the screen (update 2).
- A hosted open router serves routes until our own server is ready. CRX rule 6 (item 4) says that no place leaves the product. So this point is an exception to rule 6. The owner said yes on 2026-12-12, for coordinates only (Q-MAPS-4, answer `1ea555df`).

**4. The CRM map plan** (task 6236, 2026-12-12, `crm_complete.md` §18). The owner approved our own street map, the official outline of India, and rule 6: no place leaves the product. This answers Q-MAPS-0: each map of the product uses our own street map. The earlier recommendation of an outside tile host is withdrawn.

### What the spike proved, and what it did not

The spike is `workbench/control_plane/e2e/maplibre-frame-spike.spec.ts`, with MapLibre 6.22.0. It builds a frame with the attributes of `CustomScreen` (`sandbox="allow-scripts"`, `allow=""`) and tries five CSP variants.

- **Proved.** With `FRAME_CSP` plus `worker-src blob:`, MapLibre draws in Chromium, Firefox and WebKit. The worker runs from a `blob:` URL with the suffix `#.cjs`. The parent gives the tile bytes to the frame through a custom protocol (`addProtocol`).
- **Proved.** With no `worker-src blob:`, the map fails in each browser.
- **Proved.** `connect-src 'none'` still holds. A fetch from the frame fails, and a fetch from a worker that the frame starts fails too.
- **Not proved.** The spike drew one raster PNG and two GeoJSON shapes, with `attributionControl: false`. Our street map is vector tiles in the Protomaps schema, with glyphs, a sprite, the boundary files and an attribution line. MAPS-1a proves each of them through the lane (MAPS-1a done-when 3).

## Google: why it is later, and separate

- The Google Maps Platform Service Terms, Routes 20.2 and Geocoding 6.2, forbid Google content with a map that is not a Google map. The words of the terms:

```text
in conjunction with a non-Google map
```

- So a Google route or address shows only on a Google map. The Maps JavaScript API loads from Google domains, and a screen frame has `connect-src 'none'`. So a Google map cannot run in a screen frame as it is.
- The free tiers in India are about 70,000 routes, 70,000 geocodes and 700,000 map loads a month. They are free on the key of each org, and Google bills the org past them.
- MAPS-5 holds this design and its open question (Q-MAPS-2).

## Scope

- **CRX 11c (task 6242), the first part.** The one map part `MapView.tsx`, our own street map file, the style, the boundary files and the fence of one importer. `crm_complete.md` §18 lists the slice. This row holds its API and its done-when (section "11c" below).
- **MAPS-1a.** The flag, the CSP of a screen frame, the kit, the bridge lane, the BFF, and the gateway routes for tiles and boundaries.
- **MAPS-1b.** The chat tool `show_map`, its card and Mira's rule.
- **MAPS-2.** A road route between two or more points, with the road distance, the drive time, the turns and the road names. The app saves the result on a record.
- **MAPS-3.** Location details: a place name to a point (3a in the chat, 3b in a screen), then a full address, a point to an address, and places near a point (3c).
- **MAPS-4.** The outside kit: an app that a coding agent builds outside Metorite uses the same map parts.
- **MAPS-5.** Google, with the key of the org.
- **MAPS-6.** Our own server for routes and place search.

## Non-goals

- No paid tile key, no outside tile host, and no charge to a customer (owner, decisions 3 and 4).
- No range request from a browser. The gateway reads the street map file and serves each tile.
- No Google content on our own map (the Google terms above).
- No map on the public door (O1, `ai_studio.md` §20). A public form or page draws no map in this row.
- No new field type in MAPS-1a to MAPS-3. A route saves into the field types that exist (MAPS-2 D7).
- No live position, no fleet tracking and no offline map.
- No route that a workflow computes on the server with no screen open. It is a candidate for rung 2, and it needs its own row.
- No migration in 11c and MAPS-1a to MAPS-5, and no tenant table is added. Each counter and each cache is a prefixed Redis key (R5). MAPS-1b adds one read of the CRM places (`GET /crm/map/points`), with its R8 test. 11c, MAPS-1a and MAPS-2 to MAPS-5 have no SQL.
- No change to the artifact frame. It keeps `FRAME_CSP` byte for byte.

## The shape (all slices)

```text
screen frame (opaque, connect-src 'none')     CRM pages and the chat (not sandboxed)
  @cc/ui/maps = a build of MapView.tsx           components/ui/MapView.tsx
    addProtocol("cc-map") -> cc.maps.tile          addProtocol("cc-map") -> fetch
    cc.maps.route -> the bridge                    chat tool events: show_map, map_route
          | postMessage                                   |
  parent page: screenDispatcher, the maps lane --> the same fetch of the same paths
          |
  BFF: src/app/api/maps/[[...path]]/route.ts      static: public/maps/ (glyphs and sprite)
          |
  gateway: routes/maps.py -> gateway/maps/street_map.py (reads the PMTiles file, no outside call)
                          -> gateway/maps/<router>.py -> outbound_guard.request_https (MAPS-2)
```

**One tile transport.** Each map reads its tiles from `/api/maps/tiles/{z}/{x}/{y}` and its boundary files from `/api/maps/boundary/{name}`. A CRM page and the chat fetch these paths. A screen frame gets the same bytes through the lane, from its parent page. No browser makes a range request, and no browser calls another host.

**One map part (CRX §18 rule 5).** `src/components/ui/MapView.tsx` is the one file that imports MapLibre. CRX 11c makes it, and a rule in `src/lib/theme/conformance.test.ts` refuses each other import of the engine. This row extends that part and adds no second one:

- The CRM layouts and the chat card draw with it.
- The kit `@cc/ui/maps` is a build of the same file for the screen frame, with the same style. The vendor build reads `maplibre-gl` from `node_modules`, so no source file imports the engine a second time.
- `workbench/control_plane/src/lib/maps/` holds the pure code of the part, and it imports no engine. It holds the styles, the grammar of a tile request, the layer builders, the line codec, and the format of a distance and a time.

## The CRM map plan (CRX rung 11)

`crm_complete.md` §18 merged on 2026-12-12 (`b29e18ae20`, task 6236), and the owner approved it in chat. Its rules bind each map of the product, so this row takes them:

- **Rule 5, one map part.** See "The shape" above.
- **Rule 6, no place leaves the product.** The street map comes from our own server. A hosted router is the one exception, and the owner said yes to it for coordinates only (Q-MAPS-4, 2026-12-12). An outside address provider needs its own yes (Q-MAPS-1).
- **Rule 7, the official outline of India.** Each map that shows India draws the DataMeet `india-composite` outline (CC0) on top. It hides the country lines of the base map, and credits DataMeet, Natural Earth and OpenStreetMap. In a screen frame, the outline comes only through the lane, as the kind `boundary`. The official outline draws to zoom 8. Above it, no border is drawn (11c, "Built").
- **Slice 11a, the place table.** CRX 11a ships a lookup table of the PIN codes of India and of the cities of the world in the gateway. MAPS-3 uses it first, so a PIN or a city becomes a point with no outside call.

**The order (agreed with the CRM lane).** The session `metorite-78` builds CRX 11c first, as the first part of this row. MAPS-1a and MAPS-1b extend the part. CRX 11d to 11h build on 11c, and the flip of 11d needs the routes of MAPS-1a.

---

## 11c — the one map part and our street map (HIGH), task 6242

Gate: AGENT-SAFE for the build. The street map file on the box is a deploy step (`deploy-write`).

Flag: none. 11c has no flag of its own. Its callers carry `CRM_MAP_ORGS` (CRX 11d to 11g) or `MAPS_ORGS` (MAPS-1a and MAPS-1b).

**The read.** One map part draws each map of the product, in the one look, on our own street map.

### What 11c brings

- **The part.** `src/components/ui/MapView.tsx` is the one importer of MapLibre, and it loads MapLibre on first use. `maplibre-gl` 6.x joins `package.json` at an exact version. The spike used 6.22.0.
- **The transport.** The host passes the tile transport in, as the prop `transport`. A page uses `fetch` of the paths of "The shape". A frame uses the bridge lane of MAPS-1a. MapView registers the `cc-map` protocol with it.
- **The colours.** MapView reads its colours through a `tokens` reader, the prop `tokens`. A page reads the shell tokens, and a frame reads the `--cc-*` tokens (DESIGN_SYSTEM §5).
- **The street map file.** One Protomaps (PMTiles) file, from OpenStreetMap, holds the world at low zoom and India in full. The script `scripts/maps/build_street_map.sh` (new) cuts it from a Protomaps build. The same script makes a small extract for the local stack and a tiny fixture for the tests.
- **The style.**
  - `src/lib/maps/styles/light.json` and `dark.json` come from `@protomaps/basemaps`, the flavors `light` and `dark`. The script `scripts/maps-styles.mjs` (new, with `--check`) writes them.
  - The layers are the layers of the Protomaps schema, such as `earth`, `water`, `landuse`, `roads`, `buildings`, `boundaries` and `places`. The script reads the exact list from the built file, and `styles.test.ts` pins it.
  - Each URL of the style uses the `cc-map:` scheme. The glyphs and the sprite are local files from the Protomaps assets, under `workbench/control_plane/public/maps/`. They hold no data of an org.
  - The style hides the country lines of the base map (rule 7).
- **The boundary files.** There are three:
  - the DataMeet `india-composite` outline (CC0).
  - the DataMeet states (CC BY 4.0, the default of the repository. projects.datameet.org lists CC BY 2.5 India).
  - the Natural Earth countries from the point of view of India (public domain).
  - `scripts/maps/build_boundaries.py` (new) makes them from their sources, with the tolerances of the research page: 0.03 for India and 0.08 for the world.
  - It does not copy the scratch files of `project-docs/research/crm_map_2026-12/`. The gateway ships the built files.
  - The one directory of the built files is `apps/services/gateway/gateway/maps/data/`. 11c writes the files there, with their credit lines. MAPS-1a D6 serves them from there.
- **The look.** `project-docs/research/crm_map_2026-12/prototype/index.html` and its pictures under `shots/` are the target.
- **The fence of rule 5.** A rule in `src/lib/theme/conformance.test.ts` refuses each import of `maplibre-gl` outside `MapView.tsx`. The vendor build of MAPS-1a reads `node_modules` from a script, so the rule does not see it.
- **The spike moves here.** The spike spec is on the branch `stu-maps-spike` (commit `7f1ecaa7cd`): `e2e/maplibre-frame-spike.spec.ts` and `e2e/maplibre-spike.config.ts`. 11c carries it into the config `e2e/maps-browsers.config.ts`, which runs Chromium, Firefox and WebKit. The carried spec has a name that the `ci` project does not collect, because `ci` has no SwiftShader. MAPS-1a adds its own spec to that config (MAPS-1a done-when 4).

### The MapView API (one API for the CRM and Studio)

The CRM asked for items 1 to 7 of the list after the block. Studio asked for the markers, the routes, the fit, the height and the click.

```ts
MapView({
  // the host (a page passes the readers of src/lib/maps/, a frame passes the kit readers of MAPS-1a)
  transport,      // (request: MapRequest, signal: AbortSignal) => Promise<ArrayBuffer | null>
                  //   MapRequest is the closed set of MAPS-1a D4: tile, boundary, glyph or sprite. null is "no data here"
  tokens,         // (name: MapToken) => string, one colour token as CSS. A page reads the shell tokens, a frame the --cc-* tokens
  // the points
  markers,        // { id: string; lat: number; lng: number; label?: string; props?: Record<string, string | number> }[]
  cluster?,       // default true
  colorBy?,       // { key: string; scale: "category" | "status" }
  selectedId?,    // a highlight ring on this point
  onMarkerClick?, // (id: string) => void
  renderCard?,    // (id: string) => ReactNode, the card of the clicked point
  // the lines
  routes?,        // { id: string; line: string | [number, number][] }[]
  // the regions
  regions?,       // { values, onRegionClick? }: values keyed IN-KA or FR, and a click gives the key
  // the view
  view?,          // { lat: number; lng: number; zoom: number }, a controlled view
  viewKey?,       // string | number: a new value applies view again, the same view included
  onViewChange?,  // (view) => void, on each move
  onMoveEnd?,     // ({ view, bounds: [west, south, east, north] }) => void
  fit?,           // "markers" (default) | "none" | [west, south, east, north]
  // added by CRX 11d: bubbles that the server counted, past MAX_CLUSTERED points
  bubbles?,       // [{ id, lat, lng, count }], drawn as clusters with their count, never joined
  onBubbleClick?, // (id) => void
  // a marker also takes `approximate: true` (CRX 11d): the pin draws hollow, in its own colour
  // the frame
  height?,        // px, default 360, from 160 to 960
  emptyText?,     // the words of the "nothing to show" state
  label,          // the accessible name of the map
})
mapStyle(mode: "light" | "dark")  // the style of the part
decodeLine(line: string)          // an encoded polyline (precision 5) to [lng, lat] pairs
```

1. **Points and clusters.** The markers are one GeoJSON point layer. A cluster shows its count, and a click on a cluster zooms to its expansion zoom. The colour of a cluster is a step ramp of one colour family, from the accent (`--primary`). The ramp gets darker as the count grows, and it never uses green, amber or red (CRX rule 3).
2. **The colour of a point.** `colorBy` names a key of `props`. With `category`, the part takes a slot of `categorical.ts` (`hashSlot`). With `status`, it takes `statusAccent.ts`. A caller names a key, never a colour.
3. **The card and the ring.** `renderCard` draws a React card for the clicked point, in a slot of the map. It is not a MapLibre popup with HTML. `selectedId` draws a highlight ring on one point. A label is text, set with `setText`.
4. **The view.** `view` and `onViewChange` make a controlled view: the part reports each move. `onMoveEnd` gives the view and the bounds when a move ends. A new `viewKey` applies the `view` again. "Built (11c)" holds the contract.
5. **Regions.** `regions` fills the states of India at India zoom and the countries at world zoom. The value of each region goes in by feature state, keyed by the feature property `key`. A click on a region gives its key.
6. **Load, credit, look and network.** The part loads MapLibre only on first use. The attribution names DataMeet, Natural Earth and OpenStreetMap, and it is always on. The map follows light, dark, compact density and a changed accent. Each network call goes to our own host.
7. **Keyboard and the states** (CRX rule 9). The zoom buttons and each other control take the focus. The part draws each state:
   - **loading**, while MapLibre, the style or the boundary files load.
   - **empty**: with no marker and no region, the map shows `emptyText`.
   - **failed**, when MapLibre, the style or a boundary file does not load. It has the button Try again, which loads them again. One tile that fails is not a failed map.

Two more rules:

- At most 2,000 markers draw as points. Past 20,000 points, CRX 11d sends bubbles from the server.
- A marker with `lat` or `lng` out of range draws no point and logs one line.

### Done when (11c)

Each item names its fence (R7). 11c has no SQL, so no item is R8.

1. No source file other than `MapView.tsx` imports `maplibre-gl`. Fence: `src/lib/theme/conformance.test.ts`.
2. The layer builders hold API items 1, 2, 3 and 5. They give the cluster and its expansion zoom, the count and a ramp with no status colour. They also give `colorBy`, the ring and the region fill by feature state. Fence: `src/lib/maps/layers.test.ts` (new). Item 4 fences the React part in a real browser. `vitest.config.ts` collects `src/**/*.test.tsx`. But its environment is `node`, with no DOM and no WebGL, so a vitest case cannot draw the map.
3. The styles equal a fresh build from `@protomaps/basemaps`. They hold no `https:` URL, and they name only the local glyphs and sprite. They hide the country lines, and they name only the layers of the built file. Fence: `src/lib/maps/styles.test.ts` (new) and `node scripts/maps-styles.mjs --check`.
4. In a real Chromium, a page with `MapView` and stubbed tiles shows these things:
   - clusters with counts, and a click on a cluster zooms in.
   - the card slot and the highlight ring.
   - a region fill, and a controlled view that reports its moves and its bounds.
   - the official outline on top, and the attribution.
   - the "nothing to show" state, and controls that take the focus.
   - the loading state, and the failed state with Try again.

   Each request goes to our own host. Fence: `e2e/map-view.spec.ts` (new), in the `ci` project of pr-check.
5. Each boundary file has its schema, its property keys and its credit line. Fence: `tests/unit/test_maps_boundaries.py` (new). A fresh build from the sources needs the network, so `scripts/maps/build_boundaries.py --check` is advisory.
6. The street map file is on the box. The evidence is `ls -l` and `sha256sum` of the file on the box. They equal the size and the sha256 that the build script printed. Fence: advisory. It is the evidence of the deploy (CLAUDE.md §3 rule 8). 11c has no gateway code, so the log line of the sha256 at start is MAPS-1a D6.
7. The UI gate of DESIGN_SYSTEM §11 passes, with four captures beside the pictures of the research page. Fence: advisory.

### Risks (11c)

- **The schema.** The Protomaps layer names are not the names of other schemas. `styles.test.ts` pins the list from the built file, so a new build that moves a layer fails.
- **The size.** The file holds the world at low zoom and India in full. Measure it, and check the disk of the box before the deploy.
- **New dependencies.** `maplibre-gl` joins `package.json`, and `@protomaps/basemaps` joins as a dev dependency. A change of `package.json` needs a stop and a start of the local stack.
- **The outline.** A line of the base map that differs from the official outline must not show (rule 7). Item 4 checks it with a pixel probe.

### Verify (11c)

```bash
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/maps src/lib/theme/conformance.test.ts
cd workbench/control_plane && node scripts/maps-styles.mjs --check && npx playwright test e2e/map-view.spec.ts --project=ci
timeout 300 uv run pytest -q tests/unit/test_maps_boundaries.py
```

### Built (11c), 2026-12-13

The branch is `stu-maps-11c`, cut from `stu-maps`. What the build added to the text above:

- **The API as built.** `MapView` takes the props of the block above. `MapToken` is a closed set of 19 shell tokens (`src/lib/maps/types.ts`), so the frame reader of MAPS-1a maps each one to a `--cc-*` token. `regions` has no `key`: no part read it, so round 2 took it out. The region keys are ISO codes: `IN-KA` for a state and `FR` for a country, the codes of CRX 11a.
- **The colours.** An accent in a hue of green, amber or red gives the ramp of `--info`. So a cluster never takes a status hue (CRX rule 3).
- **The worker of a page.** A page loads the MapLibre worker from `public/maps/maplibre-gl-worker.mjs`. `scripts/maps-styles.mjs` copies it from `node_modules`, and `--check` fails on a stale copy. MapView sets this URL only when the host set no worker, so the `blob:` worker of a frame (MAPS-1a D3) wins.
- **The local files.** `public/maps/` holds about 14 MB from `protomaps/basemaps-assets` at a pinned commit. These are the four Noto font stacks that the styles name (1,024 glyph files), and the `light` and `dark` sprites. `public/maps/assets.json` holds one sha256 over them.
- **The street map tool.** `scripts/maps/build_street_map.sh` calls `workbench/control_plane/scripts/maps-street-map.mjs`. It reads the Protomaps build with HTTP range requests and writes one PMTiles v3 file. The dry run on the build of 2026-12-12 measured 4,743,320 tiles and 4,016,832,839 bytes. The fixture is `tests/fixtures/maps/street_map_fixture.pmtiles` (8 tiles, 564,944 bytes). One of its tiles is over Kashmir and holds a country line, so the test of the hidden lines can fail. One is over Dubai at zoom 6, for the test of the ancestor tile.
- **The boundary build.** `build_boundaries.py` reads the shapefile of DataMeet `States/Admin2` with a small reader of its own, so it adds no Python dependency. It leaves out seven areas with no ISO code, or with no area at the tolerance. These are Akrotiri, Bir Tawil, Dhekelia, Guantanamo Bay, Scarborough Reef, the Spratly Islands and Vatican City.
- **The style.** It draws no line of the `boundaries` layer, the state lines of the street map included. MapView draws the DataMeet states and outline. The light style takes the land and the water of the approved look, and it calms the land cover toward that land. A dark label has a halo of 2 px, so it reads over a pale region fill.
- **The borders stop at zoom 8** (`BORDER_MAX_ZOOM` in `lib/maps/layers.ts`). The outline, the state lines and the region fills draw below zoom 8 only. The files are simplified at 0.03 degrees, about 3.3 km, so a line at a street zoom could put a border village on the wrong side. Below zoom 8 the error stays under 6 px. At a street zoom, no country line and no state line draws, from either source.
- **A missing tile draws its ancestor.** The style source is `sparse` (MapLibre 6). MapView answers each tile that the file does not hold with a 404, and MapLibre draws the nearest ancestor that exists. So past zoom 6 the land outside India comes from the tiles of zoom 6, and it does not draw as water.
- **The card stays in the map.** It sits above its point, below it near the top edge, and never past a side edge (`placeCard` in `lib/maps/geo.ts`). A card taller than the map gets the height of the map less the margins, and it scrolls.
- **The contract of a controlled view (round 3).** `ViewEchoes` in `lib/maps/geo.ts` holds it, and the doc of the `view` prop says it to a caller. `sameView` decides what is an echo of a report. Its step is 4 decimals of a degree or one px of the map, the larger of the two. Its zoom step is 0.01. So a view that a page rounds for its address is an echo. Only an echo (rule 2) has this rounding. Rules 1 and 4 use `sameSpot`, which is 1 px (11c-b), so a command 8 m away at zoom 18 moves the map. MapView takes each new prop by these rules, in this order:
  1. The same `view` (less than 1 px apart) and the same `viewKey` as the last prop move nothing. So a page that does not echo can draw again. The map then stays where the member dragged it.
  2. A prop with the same `viewKey` can be an echo. It is an echo when its `view` is the same as a report since the last command. It moves nothing, so it never stops an animation or a drag. The echo uses up that report and each report before it. An echo of each move, exact or rounded, and an echo on `onMoveEnd` only, are all echoes.
  3. Any other prop is a command, and the map jumps there. A view that the map showed before is a command too (Back). A new `viewKey` is always a command.
  4. A command to the view that the map shows now (less than 1 px apart) needs no move. A command that moves clears the reports.
  - A page that does not echo sets a new `viewKey` with each command. Then "Go to a place" twice works, and so does Back to a view that the map showed since the last command.
  - MapView reports the moves of the member and of an animation. A move that a command or the fit causes is no report, so a command never comes back as an echo of itself. `onViewChange` still gets it.
  - Fences: `requests.test.ts` (the rules), and `e2e/map-view.spec.ts` with the harness `?echo=each|rounded|moveend|none`.
- **The names of the points.** A symbol layer draws `label` under each point, with a halo, in the local `Noto Sans Regular`. A name that collides with another does not draw. The names draw above the points, so a near point never covers a letter (round 3). A hidden box at each point (`cc-point-boxes`) keeps each name off the other points, so a name that would cover a point does not draw. The clusters and the ring draw above the names. A cluster count keeps a box near the size of the smallest cluster, so a name does not go under it.
- **One call for each tile.** The tile loader (`lib/maps/tileLoader.ts`) joins the asks in flight, and keeps 512 tiles in an LRU.
  - Each ask that joins a call is one waiter with its own signal. When every waiter of a call has aborted, the loader aborts the call (round 3). So a quick move stops the tiles of the views that it left.
  - It asks once more after `runtime_busy`, after 400 ms. A 429 comes from `door_limiter`, which counts each refused call in fixed windows. So the loader asks once more after a 429 only after its `Retry-After`, and only when that is 5 s or less. A 429 with no `Retry-After` gets no retry.
- **The tile answers of MAPS-1a D6 (round 3).** The page transport answers 204 as a missing tile. MapView gives MapLibre a 404 for it, so the parent tile draws, and the loader keeps it. A tile answer of 404 means that the org has neither map flag. Then each map of the page shows its own words ("Maps are not turned on for this company. An admin can turn them on.") with a quiet "Check again" and no Try again, and the loader keeps nothing (11c-b). Try again forgets the missing tiles that the loader keeps.
- **When the street map is down.** Before the first draw, when 3 tile requests fail in a row with no tile drawn between them, the map shows the failed state with Try again. A 503 `street_map_missing` and a 429 that gets no retry both count. After the first draw (11c-b), a short loss of the network must not fail the map. A tile error starts a timer of 5 s (`OUTAGE_MS` in `MapView.tsx`). A tile that draws does not clear it, because a cached tile draws in an outage too. At the end, the part probes one tile that failed, with a timeout of 8 s. The probe aborts on Try again and on unmount. The map fails only when the street map is down: the probe fetch throws or times out, or it answers 502, 503 or 504. A definite answer about that one tile (a 500, a 413) means that the server is up, so the tile is missing and the map stays. A probe answer of 429, 401 or 403 fails the map too, with plain words ("The map is busy…", or sign in again), because no tile loads then. A tile that fails is not a failed map. The tile that the probe asked stays a hole while it stays in view when it answered a definite error. It loads again when it re-enters the view, or on Try again. When the probe shows that the server is up, the part asks `map.refreshTiles` for the tiles that failed, with their ids, because MapLibre does not load an errored tile again by itself. Without the ids, MapLibre 6.22 leaves the tiles at "loading". Try again keeps the camera of the member and fits no more. The failed state of a company with no map flag (404) offers a quiet "Check again", which makes the map again.
- **Known cosmetic (11c-b).** Rule 4 with `sameSpot` adds a second `jumpTo` to a rounded echo at a street zoom: a shift of about 4 px. The echo is read as a command there when the map has moved on. It is cosmetic, and 11d may tighten it.
- **The credit links.** DataMeet, Natural Earth, Protomaps and "© OpenStreetMap" are links. The last opens the copyright page of OpenStreetMap, as the attribution guidelines of the OSMF ask. The title of each link names its licence.
- **The credit on a narrow map (round 3).** A map narrower than 30 rem shows "© OpenStreetMap" on one line, and a button "Show all map credits" opens the full line. The band lets a press through to the map, and only a link and the button take the pointer.
- **The licences.** `gateway/maps/data/README.md` records the DataMeet licences as found. The sprites ship the MIT notice of `tangrams/icons`.
- **The `local` preset** holds the world to zoom 5 (about 22 MB). Each preset that serves a map holds the world to zoom 15 less 10, the reach of the ancestor ladder of MapLibre.
- **The runbook** builds the file on a dev machine and copies it to the box. The dry run of `full` peaked at 2,442 MB.
- **The test page.** `e2e/maps/` serves a page with `MapView` at `http://maps.test/`, so the spec needs no dev server and no screen of the app.
- **The parity table.** `chat_parity.py` names `/api/maps` as a path of the shell, and the two GET routes as `download` (the bytes that the part draws).
- **The runbook** is `docs/street_map.md`. It holds the deploy step of done-when 6.

---

## MAPS-1a — the map in a screen frame, and the tile routes (HIGH), task 6249

**Depends on 11c.** 11c brings `MapView.tsx`, the style, the glyph and sprite files, the boundary files, the street map file and its fixture. MAPS-1a builds the frame half, the lane and the routes on them.

**Two slices (the audit of 2026-12-13).**

- **1a-i, the server half (task 6249).** D1, D5, D6 and D8 to D10. Done-when 6, 7, 8 and 14, and the fence of 10.
- **1a-ii, the frame half (task 6291).** D2, D3, D4 and D7. Done-when 1 to 5, 9, 11, 12 and 13.

Gate: AGENT-SAFE. The build ships dark behind `MAPS_ORGS`. The flip of `MAPS_ORGS` is OWNER-GATE (`enforcement-flip`), after the owner preview (D145).

**The read (DESIGN_SYSTEM §9).** A map shows where records are. It draws pins on our own street map, and it adds no colour of its own.

**The interaction.** A member opens a screen with a `MapView`. The records show as pins on our own street map, and the map fits them. A click on a pin calls `onMarkerClick` with the id, and the screen opens that record.

### Decisions

**D1. The flags.**

- `MAPS_ORGS` holds org ids or `*`. The default is empty, and a SIGHUP reload applies a change (`docs/flag_reload.md`).
- The field is `maps_orgs` in `acb_common/flag_registry.py`, at its sorted place.
- `acb_common/maps_flag.py` (new) holds the readers, in the shape of `chat_voice_flag.py`. A fault reads as off.
  - `maps_on(org)` reads `MAPS_ORGS`.
  - `tiles_on(org)` is true for an org on `CRM_MAP_ORGS` or on `MAPS_ORGS`. The tile and boundary routes read it.
- `CRM_MAP_ORGS` is the flag of CRX 11d to 11g. 11c has no flag of its own. If its field is not in `flag_registry.py` yet, MAPS-1a adds it, and its meaning stays the one of `crm_complete.md` §18.
- The shell read (`routes/admin/me.py`) answers the fact `studio_maps`, and `READ_ONLY_ANSWER_KEYS` holds it. `shellPrefs.ts` reads it, and a missing field reads as off.
- `studio_maps` is true only when `MAPS_ORGS` and `STUDIO_CODE_FIRST_ORGS` both hold the org, as `studio_file_upload` is. The reason: `resolveImport` takes a curated library only with the code-first fact.
- The flags of the rung 1 demo for one org: `STUDIO_ORGS`, `STUDIO_CODE_FIRST_ORGS`, `MAPS_ORGS` and `MAPS_ROUTE_ORGS`. `STUDIO_SCREEN_CLICK_WRITES_ORGS` is optional. With it, a click on Save stores the route with no card (L1e).
- The org comes from the session, never from request input (R5).
- With `MAPS_ORGS` off, the frame CSP is `FRAME_CSP` and `cc.maps` is absent. The compile refuses the two map imports. With both flags off, the tile and boundary routes answer the one 404 body.

**D2. The CSP variant.**

- `sandbox-frame.ts` exports `SCREEN_MAP_CSP`, which is `FRAME_CSP` plus `; worker-src blob:` and nothing more.
- `buildSrcDoc` uses it only for the kind `screen`, and only when the caller passes the `studio_maps` fact. `CustomScreen.tsx` passes it through `SandboxedHtml`.
- The artifact frame, and a screen frame with the fact off, keep `FRAME_CSP`.
- A `blob:` worker takes the CSP of the frame that starts it. So `connect-src 'none'` binds the worker too. The spike measured this.
- **The credit links open through the bridge (found in 11c round 3, chosen by the audit).** A screen frame has no `allow-popups`. Both frames of `SandboxedHtml.tsx` set `sandbox="allow-scripts"` only. So a credit link with `target="_blank"` opens nothing there.
  - The kit calls `cc.maps.openCredit(id)`. The id is the `name` of one of the 4 entries of `MAP_CREDITS` (`lib/maps/words.ts`).
  - The parent opens the fixed `href` of that entry, with `noopener`. The call takes no URL, so a frame can open no other page.
  - Any other id gets `door_refused`, and the parent opens nothing.
  - The credit stays in view in the frame in each case (CRX rule 7).

**D3. The libraries of a screen.**

- `maplibre-gl` joins `SCREEN_VENDOR_IMPORTS` (`src/lib/studio/screenCompile.ts`), with `needs: []`. Its vendor file holds the worker source and the CSS. On load, it calls `setWorkerUrl` with a `blob:` URL of the worker and the suffix `#.cjs`, as the spike did.
- `@cc/ui/maps` joins the list with `needs: ["maplibre-gl"]`. It is repo source, not an npm package. `src/lib/studio/kit/maps.tsx` (new) exports `MapView.tsx` of 11c with the lane as its transport, and the same style.
  - `ScreenVendor` gets an optional field `source: "kit"`. `scripts/build-screen-runtime.mjs` bundles a kit source from the repo.
  - `screenVendors.test.ts` pins the sha256 of a kit source, in place of the pin from `package.json`.
- Both entries carry `dark: "maps"`. `resolveImport` refuses a dark entry with plain words when the fact is off.
- `scripts/build-studio-kit.mjs` leaves a dark entry out of `screen_imports.json`. So the outside kit does not change here. MAPS-4 adds the entries in the key `dark_vendors`.
- The gateway reads `screen_imports.json` in the import check of the two folder check routes (`gateway/studio/screen_imports.py`). So until MAPS-4, those two routes refuse the map imports. Rung 1 does not use them. Mira checks a screen with `studio_check_screen`, which reads the compile of the browser.
- The refusal words of `resolveImport` name only the libraries that the org may import. So an org off the fact reads the same words as the server port. Fence: `tests/unit/test_studio_screen_imports.py`.
- A kit part imports no vendor library (the note in `kit/charts.tsx`). So the map lives in `@cc/ui/maps`, and never in `@cc/ui/blocks`.

**D4. The lane on the bridge.**

- The SDK gets `cc.maps.tile(request)` only when the fact is on, through a marker in `SCREEN_SDK`, as `FILE_SDK` does. The kit calls it from its `cc-map` protocol. A screen may call it, under the same limits.
- A request is one of a closed set of kinds. The parent fetches the path that the kind names:
  - `tile`: integers `z`, `x` and `y`. `z` is in the zoom range of the street map file (read its `maxzoom` at build time). `x` and `y` go from 0 to `2^z - 1`. Path: `/api/maps/tiles/{z}/{x}/{y}`.
  - `boundary`: `india-outline`, `india-states` or `countries`. Path: `/api/maps/boundary/{name}`. The India outline reaches a frame only through this kind (rule 7).
  - `glyph`: one of the font stacks that the style of 11c names, and a range `n*256` to `n*256 + 255`, with `n` from 0 to 255. Path: the local file under `/maps/glyphs/`.
  - `sprite`: the `light` or the `dark` sprite of 11c, as `.json` or `.png`, at 1x or 2x. Path: the local file under `/maps/sprites/`.
- `screenDispatcher` (`src/app/build/apps/lib/ccBridge.ts`) serves the method `maps.tile`. Its `run` takes from the shared bucket (`tokenBucket`, 20 calls a second) before each method. So `run` branches to the lane before that take, and the lane never takes from the shared bucket.
- The lane has its own limits:
  - a bucket of 60 calls a second.
  - 6 calls in flight, and 64 that wait. The next call gets `runtime_busy`.
  - 3,000 fetches in any 5 minutes for each frame. A hit of the cache of the page does not count. The next fetch gets `runtime_busy` (fix round 1 of the review: a count for the life of a mount kept Try again from working).
  - These limits count the ancestor ladder of a sparse source. Past zoom 6 outside India, MapLibre asks for each missing tile and then for each ancestor, up to 10 levels, for each child. The tile loader of 11c (`lib/maps/tileLoader.ts`) joins the asks in flight and keeps 512 tiles (32 MiB) for each page. So each z/x/y costs one call for each page, and a view of 12 tiles at zoom 14 over Dubai costs about 12 + 8 calls, not 90.
  - 512 KiB for each answer. A larger answer gets `limit_exceeded`.
  - **The 429 of the gateway is the real limit (the audit).** The gateway lets each member make 1,200 calls a minute (D6), which is 20 a second. The lane bucket of 60 a second and the 3,000 calls of a mount do not keep a page under that cap. The lane gives the 429 and its `Retry-After` to the kit as the answer of the call. The tile loader of 11c then waits a `Retry-After` of 5 s or less, or counts a failure.
  - The lane test of the sparse ladder is part of 1a-ii (task 6291). A view of 12 tiles at zoom 14 over Dubai costs 12 + 8 = 20 calls, not 90.
  - 1a-ii also checks the 512 KiB cap against each boundary file. `countries.geojson` of 11c is 703,308 bytes, so the lane cap refuses it as it stands.
- The dispatcher checks each part of a request before any fetch. A bad part gets `door_refused`, and no fetch runs.
- The parent replies with the bytes by transfer, as `door.file` does.
- The parent keeps a memory cache of 32 MiB for each page, keyed by the request. The frames of one page share it.
- The numbers live in `SCREEN_CALL_LIMITS`. The answer cap `map_tile_bytes` also goes into `STUDIO_LIMITS.browser` (`src/lib/studio/limits.ts`) and its twin `acb_common/studio_limits.py`, because the gateway uses it too. The golden file is `tests/unit/golden/studio_code_errors.json`.

**D5. The BFF.** `src/app/api/maps/[[...path]]/route.ts` (new) takes the shape of the Studio proxy (`src/app/api/studio/[[...path]]/route.ts`).

- It passes back `Retry-After` too. The tile loader of 11c retries a 429 only after its `Retry-After`.

- It takes GET for `tiles/{z}/{x}/{y}` and `boundary/{name}`. MAPS-2 adds one POST.
- A request with no `sameOrigin(req)` gets 403.
- A path part outside the closed set gets 400 `bad_map_request`, never 404, and no gateway call runs (D10).
- It sends the session to the gateway, and passes back `Content-Type`, `Cache-Control` and `ETag`.

**D6. The gateway.**

- The router is `apps/services/gateway/gateway/routes/maps.py` (new). `gateway/maps/street_map.py` (new) reads the file. Each later provider gets one module in `gateway/maps/`.
- The routes are `GET /maps/tiles/{z}/{x}/{y}` and `GET /maps/boundary/{name}`.
- Each route reads the member through `get_current_user`, and the org from `user.organization_id`. With `tiles_on(org)` false, it answers the one 404 body.
- The setting `MAPS_PMTILES_PATH` names the file. The gateway opens it read only, with a reader of the PMTiles v3 format: the `pmtiles` package of Protomaps, a new entry in `uv.lock`. The read runs in `asyncio.to_thread`, and the header and the directories stay in memory.
- The gateway unzips a gzip tile, so a fetch and the lane get the same plain bytes.
- A tile that the file does not hold gets 204 with no body. A tile past 512 KiB is refused. A missing file gets 503 `street_map_missing`, with one log line.
- At start, the gateway writes one log line with the path, the size and the sha256 of the street map file. With no file, the line says so. It is the deploy evidence of 11c (11c done-when 6).
- An answer holds `Cache-Control: private, max-age=86400` and an `ETag` of the file. No tile goes into Redis.
- The boundary route serves the built files of 11c from disk, from `gateway/maps/data/`.
- No route of this slice calls another host, so no call goes through `outbound_guard`.
- Each member has a cap of 1,200 tile calls a minute, through the one limiter `acb_common.door_limiter.take`, as L1e uses it. Its key has the tenant prefix. Past the cap, the answer is 429 `maps_busy`, with the `Retry-After` of the limiter. A missing tile is a call too, with the ancestors that the ladder asks for. The tile loader asks for each z/x/y once for each page. After a 429 it asks once more only after a `Retry-After` of 5 s or less, because the limiter counts each refused call.
- **The two budgets of the process (MAPS-CAP, task 6292).** The caps of a member and an org do not bound the sum, and the routes run in the one gateway process. `gateway/maps/process_cap.py` holds the counts in process memory, each one second long. A refusal spends nothing from the budget that refuses it. A tile that the leaf budget refuses has already spent one call of the ceiling and of its org's call share. After the member and org caps pass, a total of 300 calls a second holds over both routes. At the parse, a budget of 25 leaf parses a second holds, and a spent budget means no parse. Past either, the answer is 429 `maps_busy` with `Retry-After: 1`. Measured on 2026-12-13: a leaf miss costs 7.8 ms, and a hit costs 0.7 to 1.7 ms. So the leaf budget is 20% of one core, and the total is 21% to 51% on hits. A view at zoom 15 needs 1 to 3 leaves, so the budget allows 10 to 25 new views a second across all orgs. The leaf budget bounds a hostile walk, for any number of orgs. With MAPS-CAP live, `MAPS_ORGS` and `CRM_MAP_ORGS` may hold `*` under open sign-up. Fence: `tests/unit/test_maps_process_cap.py`.
  - **Why each budget needs a share.** The caps of a member and an org count in fixed windows of 60 s (`door_limiter`), so a burst is legal. One member may send its 1,200 calls at once: 300 a second for 4 s. An org of three members may do it for 12 s, and a minute edge doubles both.
  - **A call share for each org (fix round 2).** Each org may take 100 of the 300 calls in a second. With no share, one burst filled the ceiling. Each other org then got 429 for its hits, its 304s and its boundary files, and its one retry got 429 again. With the share, one org takes at most 100 (33%). Two orgs at their share leave 100. Three orgs take all 300. So for the calls, the cost to starve the others goes from one org to three. A page opens 20 to 30 tiles, so one org may open 3 to 5 pages in the same second. The number comes from that count of a page, not from a live load.
  - **A leaf share for each org (fix round 1).** Each org may take 6 of the 25 leaf parses in a second. The parse counts for the org of the session that missed the LRU. With no share, one org took all 25 in the first part of each second. The cold tile of each other org then got 429, and its one retry got 429 again. With the share, one org takes at most 6 (24%). Four orgs at their share take 24 and leave 1. Five orgs take all 25. So for the parses, the cost to starve the others goes from one org to five. The trade: one org gets 2 to 6 new views a second at zoom 15, not 10 to 25.
  - **A share is a cap, not a reserve.** It stops one org from taking more than its share. It keeps no part free for each org, so three orgs (calls) or five orgs (parses) at their share still fill a budget.
  - **The LRU has no share.** One org now puts at most 6 new leaves a second into the LRU of 64, so a flush takes 10.7 s, not 2.6 s. The org whose leaf went out parses it again from its own share. No other org can spend that share.
  - **The shares hold org ids.** Each share holds the orgs of one second in process memory, at most 300 (calls) or 25 (parses), until the first count of a later second. No log line names an org.
  - **One parse for concurrent misses.** One lock for each leaf joins the concurrent misses of a leaf, so one parse serves them and spends one unit. A waiter that finds the leaf still cold asks the budget for its own org, so no org gets the refusal of another.
  - **A refusal writes a line.** Each refusal gives one line `maps.process_busy` with the kind (`calls`, `call_share`, `leaf` or `leaf_share`) and the count, at most once a second for each kind.
  - **One process.** The gateway runs one uvicorn process, so these are the bounds of the gateway. N workers make each budget N times larger.

**D7. The preview pane.** Tiles work in the preview pane of the IDE too. A tile holds no data of the org, so the sample door may serve it.

**D8. One zoom bound (the audit).** `TILE_MAX_ZOOM = 15` in `src/lib/maps/requests.ts` is the one bound of a tile request.

- The BFF imports `validTile` from `requests.ts`, so it has no number of its own.
- The gateway keeps the twin `TILE_MAX_ZOOM = 15` in `gateway/maps/street_map.py`. The lane of 1a-ii imports `requests.ts`.
- `MAX_ZOOM` of `scripts/maps-street-map.mjs` builds the file, and it equals the bound.
- The header of the fixture says `max_zoom` 12, because the fixture holds 8 tiles only. So the fence holds the fixture at or below the bound, not equal to it.
- Fence: `tests/unit/test_maps_routes.py` fails when the gateway twin, `requests.ts` or `maps-street-map.mjs` differ, or when the fixture header is past the bound. `route.test.ts` of the BFF fails when the BFF takes a zoom past `TILE_MAX_ZOOM`.

**D9. The input grammar of the gateway (the audit).** The routes check each part before any read.

- `z`, `x` and `y` are plain decimal integers with no sign and no leading zero (`0` or `[1-9][0-9]*`). `z` is at most 15, and `x` and `y` are less than `2^z`.
- A boundary name is one of the 3 names of D4. A fixed map gives the file of each name, so a name never goes into a path.
- Any other part, and any other path under `/maps`, gets 400 `bad_map_request` and never 404. No file opens. The test sends `../`, `%2e`, `1e3`, `-1` and `01`.
- **404 means only that the org has neither map flag (the review of 11c-b, task 6290).** The page transport and MapView read a tile 404 as "Maps are not turned on for this company". So a bad request must never answer 404, in the gateway or in the BFF.

**D10. Each answer, pinned (the audit).** The checks run in this order: the session, the flag, the grammar, the cap, and then the file.

| Case | The gateway | The BFF |
|---|---|---|
| No session | 401 (the app-wide guard) | 401 |
| A request from another site | none | 403, and no gateway call |
| Neither map flag holds the org | the one 404 body, before any file opens | passes the 404 and its body |
| A part or a path outside the grammar, a zoom of 16 included | 400 `bad_map_request`, and no file opens | 400 `bad_map_request`, and no gateway call |
| Past the cap of the member or of the org | 429 `maps_busy`, with `Retry-After` | passes the 429, its body and its `Retry-After` |
| `If-None-Match` holds the `ETag` | 304 with no body, and no read of the tile | forwards the header, and passes the 304 with no body |
| The limiter has no Redis | 503 `store_busy`. The route fails closed | passes the 503 and its body |
| The file does not hold the tile | 204 with no body | 204 with no body |
| No file, an empty `MAPS_PMTILES_PATH`, or a file that is not PMTiles v3 | 503 `street_map_missing`, with one log line | passes the 503 and its body |
| A tile past 512 KiB when unzipped | 500 `tile_too_large`, with one log line | passes the 500 and its body |
| A tile or a boundary file | 200 with the bytes | passes the bytes, `Content-Type`, `Cache-Control` and `ETag` |

- 204 means a missing tile, and 404 means that the org has neither flag (`host.ts` of 11c). A bad request is 400, never 404.
- The flag runs before the grammar in the gateway. So an org on neither flag gets 404 for each path, and an org on a flag gets 400 for a bad one.
- Only a 200 and a 304 carry `Cache-Control: private, max-age=86400`. So a 404 of a flag that is off never stays in a cache after a flip.
- The cap counts the tile route and the boundary route together, in one counter for each member. The key is `cc:<org>:door-rl:maps:call:minute:<bucket>:<member hash>`, through `tenant_redis`. A session with no address counts as one member of its org.
- **The cap of the org (fix round 1).** Each org also has a cap of 3,600 calls a minute, 3 times the cap of a member. Its key is `cc:<org>:door-rl:maps:org:minute:<bucket>:all`. A call that the member cap refuses does not count for the org. The reason: the gateway is one process, and a leaf that the LRU does not hold costs about 10 ms of CPU. With no org cap, a few members of one org could take the process from each tenant.
- **304 (fix round 1).** The BFF forwards only `If-None-Match` from the browser, up to 512 characters. When it holds the `ETag`, the gateway answers 304 with no body and does not read the tile. The 304 still counts against the cap.
- The unzip stops at the cap (`zlib` with a `max_length`), so a small tile can never grow past it in memory.
- The setting `MAPS_PMTILES_PATH` is not a per-org list, so it lives in `settings.py`. A change needs a restart.
- The reader keeps the header and the root directory in memory. It keeps 64 leaf directories in an LRU, about 45 MB. Measured on 2026-12-13: one leaf holds 4,096 entries, 704 KB as Python objects, and takes about 10 ms to parse. The full file has about 1,160 leaves (817 MB), so the reader cannot keep each one. A view at zoom 15 needs 1 to 3 leaves, so 64 leaves hold the views of about 20 to 30 places.
- **A cut or broken leaf (fix round 1).** A partial copy or a full disk can cut a leaf while the header and the root still read. Each tile under that leaf then gets 503 `street_map_missing`, with one log line. The reader keeps the leaf as bad for 60 s, so it does not parse the leaf on each request.
- The sha256 at the start runs in a thread after the start. So the start does not wait for the 4 GB read, and the `ETag` does not use it. The `ETag` is a hash of the size, the change time, the header and the root directory.

### Done when (MAPS-1a)

Each item names its fence (R7). MAPS-1a has no SQL, so no item is R8.

1. With `MAPS_ORGS` off, all of these hold:
   - the CSP of a screen frame is `FRAME_CSP`.
   - `cc.maps` is absent.
   - the compile refuses `maplibre-gl` and `@cc/ui/maps`.

   Fence: `src/lib/studio/customScreenFrame.test.ts`, `ccBridge.test.ts`, `screenCompile.test.ts` and `src/lib/shell/shellPrefs.test.ts`.
2. With the flag on, a screen frame has `FRAME_CSP` plus `; worker-src blob:` and nothing more. The artifact frame keeps `FRAME_CSP`. Fence: an exact pin of each string in `customScreenFrame.test.ts`, and `src/lib/studio/frameRuntime.test.ts`. Mutation: drop the check of the fact, and the case of a screen with the fact off turns red.
3. In a real Chromium, a screen with `MapView` draws a vector tile, a glyph label and a sprite icon. It also draws the India outline, three markers, one route line and the attribution line. Each byte comes through `cc.maps.tile`. A fetch from the frame, and from a worker that screen code starts, fails. Fence: `e2e/studio-map-frame.spec.ts` (new), in the `ci` project of pr-check. It stubs `/api/maps/**` with bytes from the fixture file of 11c.
4. The test of item 3 passes in Firefox and WebKit too. Fence: advisory, because pr-check runs Chromium only. Run `npx playwright test -c e2e/maps-browsers.config.ts`. 11c made that config from the config of the spike, and MAPS-1a adds the test of item 3 to it.
5. The lane holds its limits:
   - it never takes from the shared bucket.
   - past each limit it gives `runtime_busy` or `limit_exceeded`.
   - a bad kind, zoom, `x`, `y`, font stack, range, sprite or boundary name gets `door_refused`, and no fetch runs.

   Fence: `ccBridge.test.ts`.
6. The gateway serves the closed set from the file for an org on either flag. Each other org gets the one 404 body. A tile that the file does not hold gets 204, and a missing file gets 503. A member past the cap gets 429 `maps_busy`. No route calls another host. The start writes the one log line of the sha256 of the file. Fence: `tests/unit/test_maps_routes.py` (new), on a fixture file, and `tests/unit/test_maps_redis_keys.py` (new, the key of the limiter has the prefix). The audit pins these answers (D10):
   - An org on neither flag gets 404 and not 503, also with no file. The test replaces the reader with one that raises, so it proves that the flag check runs before any file opens.
   - 204 is a missing tile, and 404 is a flag that is off.
   - A bad part or a path outside the closed set gets 400 `bad_map_request`, never 404.
   - The 429 carries `Retry-After`.
   - A tile past 512 KiB gets 500 `tile_too_large`.
   - An empty `MAPS_PMTILES_PATH` gets 503 `street_map_missing`.
   - A new case runs the limiter of the route on a fake client. It reads each key that the client gets, and each key has the prefix of the org. A listing of the namespace alone is not enough. The case is in `test_maps_redis_keys.py`, beside `test_tenant_redis.py`: that file is over the scanner budget (`test_scanner_budget.py`), so a pull request that edits it fails.
7. The BFF refuses a request from another site with 403. A part outside the closed set gets 400 `bad_map_request` and never 404, and no gateway call runs. A zoom of 16 is such a part. Fence: `src/app/api/maps/[[...path]]/route.test.ts` (new). The audit pins these answers (D10):
   - The BFF passes a 204 with no body.
   - It passes the 404 of a flag that is off, with its body.
   - It passes a 429 with its `Retry-After`, and a 503 with its body.
   - It passes the bytes of a 200 with `Content-Type`, `Cache-Control` and `ETag`.
8. `flag_registry.py` and `docs/flag_reload.md` list `MAPS_ORGS` and `CRM_MAP_ORGS`, and the shell read answers `studio_maps`. Fence: `tests/unit/test_flag_registry.py`, `tests/unit/test_flag_reload.py` and `tests/unit/test_auth_me_shell.py`.
9. The vendor file of `maplibre-gl` has the version of `package.json`. The sha256 pin of `@cc/ui/maps` holds, and the outside kit does not change. Fence: `src/lib/studio/screenVendors.test.ts`, `src/lib/studio/kit/kitMaps.test.ts` and `src/lib/studio/outsideKit/kitFiles.test.ts`.
10. The limits match their twins and the golden file. Fence: `tests/unit/test_studio_code_error_codes.py` and `src/lib/studio/codeErrors.test.ts`.
11. The refusal words of a map import are the same in the browser and in the server port. Fence: `tests/unit/test_studio_screen_imports.py`.
12. The UI gate of DESIGN_SYSTEM §11 passes, with four captures: light, dark, compact density and a changed accent. One capture is at 390 px, and the PR holds a `Visual review:` line. Fence: advisory (the UI gate).
13. A credit link in a screen frame opens through `cc.maps.openCredit(id)` (D2). The parent opens only the fixed `href` of one of the 4 credit names. Any other id gets `door_refused`, and the parent opens nothing. Fence: `ccBridge.test.ts` (1a-ii, task 6291).
14. The BFF, the gateway and the lane use the one zoom bound of `requests.ts` (D8). Fence: `tests/unit/test_maps_routes.py` and `src/app/api/maps/[[...path]]/route.test.ts`.

### Risks (MAPS-1a)

- **The vector path in a frame is not proved (the top risk).** Build done-when 3 first. If MapLibre cannot draw a vector tile or a glyph through the lane, stop and report.
- **WebGL in CI.** The `ci` project of `playwright.config.ts` does not have the SwiftShader arguments that the spike needed. The new spec sets them with `test.use({ launchOptions })` and keeps `PLAYWRIGHT_EXECUTABLE_PATH`.
- **Weight.** `maplibre-gl.mjs` is 1,130,566 bytes (250,932 with brotli), and its worker is 524,620 bytes (125,031 with brotli). Only a screen that imports a map loads them.
- **Tile speed.** Each tile is one read of the file in a thread. Measure the 95th percentile on the local stack. The memory cache and the browser cache serve each tile again.
- **The CRM waits on this slice.** The flip of CRX 11d needs the routes of D6.

### Files (MAPS-1a)

- `workbench/control_plane/src/lib/theme/sandbox-frame.ts`, `src/components/SandboxedHtml.tsx` and `src/components/studio/CustomScreen.tsx`: D2.
- `src/lib/studio/screenCompile.ts`, `src/lib/studio/kit/maps.tsx` (new), `scripts/build-screen-runtime.mjs` and `scripts/build-studio-kit.mjs`: D3.
- `tsconfig.json` and `vitest.config.ts`: the alias `@cc/ui/maps`, beside the alias `@cc/ui/blocks` that each file has (D3).
- `src/app/build/apps/lib/ccBridge.ts`, `src/lib/studio/limits.ts`, `packages/acb_common/acb_common/studio_limits.py` and the golden file: D4.
- `src/app/api/maps/[[...path]]/route.ts` (new): D5.
- `apps/services/gateway/gateway/routes/maps.py` (new), `gateway/maps/street_map.py` (new), `gateway/main.py`, `acb_common/settings.py` (`MAPS_PMTILES_PATH`) and `uv.lock`: D6.
- `packages/acb_common/acb_common/maps_flag.py` (new), `flag_registry.py`, `routes/admin/me.py`, `src/lib/shell/shellPrefs.ts` and `docs/flag_reload.md`: D1.
- `e2e/studio-map-frame.spec.ts` (new), and `e2e/maps-browsers.config.ts` (from 11c), which gets the test of done-when 3.

### Verify (MAPS-1a)

```bash
timeout 900 uv run pytest -q tests/unit/test_maps_routes.py tests/unit/test_maps_redis_keys.py tests/unit/test_tenant_redis.py tests/unit/test_flag_registry.py tests/unit/test_flag_reload.py tests/unit/test_auth_me_shell.py tests/unit/test_studio_code_error_codes.py tests/unit/test_studio_screen_imports.py
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/maps src/lib/studio/customScreenFrame.test.ts src/lib/studio/frameRuntime.test.ts src/lib/studio/screenCompile.test.ts src/lib/studio/screenVendors.test.ts src/lib/studio/kit/kitMaps.test.ts src/lib/studio/useScreenCompile.test.ts src/lib/studio/outsideKit/kitFiles.test.ts src/lib/studio/codeErrors.test.ts src/app/build/apps/lib/ccBridge.test.ts src/lib/shell/shellPrefs.test.ts "src/app/api/maps/[[...path]]/route.test.ts"
cd workbench/control_plane && npx playwright test e2e/studio-map-frame.spec.ts e2e/map-view.spec.ts --project=ci && npx playwright test -c e2e/maps-browsers.config.ts
cd workbench/control_plane && node scripts/build-studio-kit.mjs --check
python3 scripts/ai_studio_rows.py check
```

Then run `bash scripts/dev_up.sh` with the small extract of 11c, put the org on `MAPS_ORGS` in the local flags, and open a screen with a `MapView`. Check each state: no records, one record, 300 or more records, light and dark.

### Built (1a-i), 2026-12-13

1a-i is BUILT on the branch `maps-1a-i-mt-692e08de` (task 6249), dark. "Built (1a-ii)" below holds the frame half.

- **What is built.** D1, D5, D6 and D8 to D10. Done-when 6, 7, 8 and 14, and the fence of 10 (`map_tile_bytes` in the twins and the golden file).
- **The flags.** `MAPS_ORGS` and `CRM_MAP_ORGS` are in `flag_registry.py`, and `acb_common/maps_flag.py` holds `maps_on` and `tiles_on`. CRX 11d (PR 4560) registered `CRM_MAP_ORGS` first, with its reader `crm.flags.map_allowed`. 1a-i keeps that entry, and `tiles_on` reads the same field. Neither flag is in `OWNER_ONLY_FLAGS`, because a tile spends nothing. The flip of `MAPS_ORGS` stays an `enforcement-flip`, after the owner preview.
- **The dependency.** `pmtiles` 3.8.1 of Protomaps (BSD 3-Clause, pure Python). The lock pins 3.8.1, because 3.8.2 is two days old and changes only the writer.
- **What the build chose.**
  - The cap counts each member, as D6 says, inside the key space of the org. It counts the tile route and the boundary route together.
  - The gateway answers each other path under `/maps` with 400 `bad_map_request` for an org on a flag. So no path of `/maps` answers 404 for such an org.
  - `dev_up.sh` gives the local gateway the fixture as `MAPS_PMTILES_PATH`, or the file of `DEV_UP_MAPS_PMTILES`.
- **The local run (2026-12-13, fixture, `DEV_UP_ORGS_ON="MAPS_ORGS"`).** Through the BFF, `0/0/0` gave 200 with 93,230 plain bytes and `12/2930/1899` gave 251,504. `3/0/0` gave 204 with no body, and zoom 16 gave 400. With the flag off, each tile and boundary gave the one 404. The start line gave the sha256 that `sha256sum` gives for the fixture.
- **MAPS-CAP (task 6292, 2026-12-13).** The two budgets of the process are built (D6: 300 calls and 25 leaf parses a second). Fix round 1 of the review adds a share of 6 leaf parses a second for each org, one parse for the concurrent misses of a leaf, and the line `maps.process_busy`. Fix round 2 adds a share of 100 of the 300 calls a second for each org. To starve the other orgs now takes three orgs for the calls and five for the parses, not one. One org gets 2 to 6 new views a second, and 3 to 5 page opens. The flip of `MAPS_ORGS` or `CRM_MAP_ORGS` to `*` is allowed once it is live, and it stays an `enforcement-flip`.
- **Open.** The street map file is not on the box, and `MAPS_PMTILES_PATH` is not set there (`deploy-write`, `env-write`, `docs/street_map.md`).

### Built (1a-ii), 2026-12-13

1a-ii is BUILT on the branch `maps-1a-ii-mt-217f0d18` (task 6291), dark. PR 4570 holds it, on top of 1a-i (PR 4561, merged).

- **What is built.** D2, D3 and D4, and the credit opener of D2. Done-when 1 to 5, 9, 11, 12 and 13. D7 holds by construction, because the lane never reads the door.
- **Done-when 3 holds in a real browser.** `e2e/studio-map-frame.spec.ts` runs the real `CustomScreen` on the fixture street map, in the `ci` project.
  - A vector tile, a glyph label, a sprite icon, the India outline, three markers, one route and the credit draw through `cc.maps.tile`.
  - A fetch from the frame fails, and a fetch from a worker that the screen starts fails too.
  - The same body passes in Firefox and WebKit (`e2e/maps/studio-map-frame.browsers.ts`, done-when 4).
- **The CSP.** `SCREEN_MAP_CSP` is `FRAME_CSP` plus `; worker-src blob:`. `buildSrcDoc` gives it to the kind `screen` with the fact only.
- **The two vendor files.**
  - The `maplibre-gl` file holds the worker source and the sheet of the engine. It starts the worker from a `blob:` URL with the suffix `#.cjs`.
  - The `@cc/ui/maps` file is a build of `kit/maps.tsx` over `MapView.tsx`, and it reads the engine from the frame.
  - Each file puts its sheet first in the head of the frame. So the kit sheet and the screen sheet come later, and they keep the order of their own classes.
  - The `version` of the kit file is the sha256 of its source files (`kitSourceVersion`). `screenVendors.test.ts` pins it.
- **The lane.** It branches before the take of the shared bucket. Its limits are the limits of D4: 60 calls a second, 6 at once and 64 waiting. Fix round 1 changed the last limit. It is now 3,000 fetches in any 5 minutes, and a hit of the page cache does not count. The 429 of the gateway is the real limit, and the lane gives it to the kit with its `Retry-After`.
- **The status crosses as an answer.** The lane answers `{status, bytes?, retryAfterMs?}` from `fetchTransport` of the page. The kit throws the same `MapRequestError` as a page. So 204, 404, 400 and 429 mean the same in a frame.
- **The file `countries.geojson`.** It is 703,308 bytes. The build gives the kind `boundary` a cap of its own, 1 MiB, in `SCREEN_CALL_LIMITS` only. A split would change the closed set of PR 4561, and a new simplification would change the built data of 11c. A tile, a glyph range and a sprite keep 512 KiB.
- **The cache.** A page keeps 32 MiB of 200 answers, keyed by the path. It keeps no 204 and no 404.
- **The credit opener.** `cc.maps.openCredit(name)` takes one of the 4 names of `MAP_CREDITS`. The parent opens the fixed `href` with `noopener`, and only during the activation of a click. MapView takes the new prop `openCredit`.
- **The sparse ladder.** A view of 12 tiles at zoom 14 over Dubai costs one call for each z/x/y: 23 calls, not 108. Its ancestors are 4 tiles at zoom 13 and one at each zoom from 12 to 6. The number "12 + 8" above takes one chain, and a block of 4 by 3 tiles has 2 parents in each direction.
  - On the local stack with the full street map, a map of 360 px at zoom 14 over Dubai asked 11 tiles, each one once. These were 2 tiles at zoom 14 and 9 ancestors.
- **The look (done-when 12).** The captures are in `workbench/control_plane/ux-shots/maps-1a-ii/`, which git ignores. They show light, dark, 390 px, compact density, a changed accent, no record, one record and 320 records in clusters.
  - A screen frame takes its colours from the theme through `appTokens`, not from the accent or the density of the member. So under a violet accent the map keeps `--cc-primary`, as each screen does today.
- **Fix round 1 of the review.**
  - The strip of the IDE compiles with the map fact too (`compileStrip` of `useScreenCompile.ts`). So the strip and the Stage give one verdict and one cache entry for each screen.
  - The kit reads a refusal of the lane as a page answer (`laneError`): a full lane is a 429, which the probe shows as busy. A lane that cannot send is a fetch that threw, as on a page. `probeVerdict` of `tileLoader.ts` holds the one rule of the probe.
  - The probes of `e2e/studio-map-frame.spec.ts` are `no-cors` to paths with open CORS, and no probe request may reach the network. So only the CSP can make them pass.
  - `main` holds 1a-i (squash `9e678ff022`), 11c-b and CRX 11d, and the branch merged `main` on 2026-12-13.
- **The fences of done-when 1 and 9.** Done-when 1 is also in `screenCompile.test.ts`. The version pins of done-when 9 are in `screenVendors.test.ts`, where the pins of each library are, and not in `screenAssetBuild.test.ts`.
- **The outside kit.** `screen_imports.json` gains two refusal cases and no library. The bundled check holds the dark list, and it never opens it.
- **A category colour in a frame.** Each `--cat-N` reads the muted ink in a frame (task 4884). So `colorBy` with `category` draws one colour in a screen.
- **Open.**
  - Mira's rule, `show_map` and the chat card are MAPS-1b (task 6256).
  - The lane has no cancel. A tile that MapLibre no longer needs keeps its slot until its fetch ends.

---

## MAPS-1b — the map in the chat, and Mira's rule (HIGH), task 6256 — BUILT, dark

**Depends on 11c and MAPS-1a.** 11c brings `MapView.tsx`. MAPS-1a brings `MAPS_ORGS`, the routes and the kit that Mira's rule names.

Gate: AGENT-SAFE, dark behind `MAPS_ORGS`. The flip is the flip of MAPS-1a. The tier is HIGH, because the chat tool reads CRM points under row level security.

**The interaction.** In the chat, the member asks Mira to show the customers on a map. Mira calls `show_map`, and a map card with the pins shows under her answer. For "sales by state", the card shows the states filled by value, on an outline map with no streets.

### The owner's words (2026-12-13)

```text
Ensure, when absolutely needed, the AI will actually reach for the map and plot things onto the map. Check out the map that even the CRM is used for. Maybe, again, those outlines also could be used in a different way in terms of map layers, or not only the OpenStreetMaps, but sometimes a regular state outline or city outline can also be used. I leave it up to you how to do that, and, appropriately, depending on the query, you're able to reach for the appropriate map.
```

The spec-auditor gave GO-NARROWED on 2026-12-13. The owner's words give three asks:

1. **Reach for the map.** The words of a question about places load the `maps` pack. The rule of the pack tells Mira to call `show_map`. A question with no place loads no map (D5).
2. **The right basemap for the query.** `show_map` takes `basemap`: `street` or `outline`. Figures by region get the outline map with filled regions. Points get the street map (D1, D2).
3. **The CRM look.** The card draws with the one `MapView` and the layer builders of CRX 11d. Its colours come from `statusAccent.ts` and `categorical`. A pin of a CRM record takes the colour rule of the CRM Map layout (D2).

### The slices

| Slice | Rung | Task | What |
|---|---|---|---|
| 1b-i | 1 | 6256 | `show_map`, the coordinate source, the outline basemap, the card, the chat rule of the `maps` pack and the registries (D1 to D3, D5) |
| 1b-ii | 2 | 6298 | BUILT, dark. The districts of India as regions, with their outlines. The city outlines are not built, because no clean source exists |
| 1b-iii | 1 | 6432 | [x] BUILT, dark. Mira's rule for a screen (D4), with D10 of MAPS-2 |

### Decisions

**D1. The tool.**

- `show_map` lives in `packages/acb_skills/acb_skills/map_tools.py` (new). It joins a new pack `maps` in `tool_packs.py`, with a `when` line. `hidden_packs` hides the pack from an org off `MAPS_ORGS`, as it hides `team-chats`.
- The owner of the pack is `org-admin`, a pack-only owner with no specialist, as for `team-chats`. So the pack changes no hand-off.
- The arguments:
  - `markers`: 1 to 200 points, each with `lat`, `lng` and a `label` of at most 80 characters.
  - `title`: optional.
  - `basemap`: `street` or `outline`. With no value, it is `outline` when the call has regions and no points. Else it is `street`.
  - `regions`: `{name: value}`. A name is a state of India or a country, or its key (`IN-KA`, `FR`). The tool changes each name to the key of the boundary files. It drops an unknown name and a value that is not a number, and its answer names each one.
  - `source`: `{entity, ids}`, the CRM records whose points the map shows (D1a).
- The tool makes no outside call, and it writes nothing. It declares its risk annotations (`acb_skills/tool_annotations.py`, root `AGENTS.md` harness rule 1): read only, not destructive, idempotent, and not open world.
- The names of the regions have one home, `acb_skills/map_regions.py`. A test holds its keys equal to the keys of `gateway/maps/data/`, because `acb_skills` cannot import the gateway.
- The pack holds 1 tool here, and MAPS-2 adds 1. `MAX_REQUEST_TOOLS` is 110, and the pack counts against it.

**D1a. The source of the coordinates (option a, decided).**

- `source: {entity, ids}` reads `lat` and `lng` from the CRM places of CRX 11a. The tool calls `GET /crm/map/points?entity=…&ids=…` (`routes/crm/map_points.py`, new) as the member, through `crm_tools._get`, the one CRM client.
- The route reads in `_tenant_session()`, so row level security holds the org of the session. It reuses `_source` and `HAS_POINT` of CRX 11d, so a deal takes its company, else its contact.
- The route needs `MAPS_ORGS` (`maps_flag.maps_on`) and the CRM places (`flags.places_allowed`). Off either, it answers 404 `map_points_off`. A Mirror CRM answers 404, as the Map layout does.
- An id of another org, an id that does not exist and an id with no point give one count: "N not on the map". The answer never says which, so it tells no member that a record exists.
- The tool never finds a point from an address. A record with an address and no point counts as not on the map. MAPS-3 brings the address lookup.
- A point from the model needs its numbers in the member's own words of this turn (`member_message` of the run context). Else the tool refuses the call, so the model cannot invent a point. A point from a tool comes through `source`. MAPS-3 adds the place tools as a second source.
- A shared room reads no CRM (`crm_tools.CRM_SHARED_ROOM`), so `source` refuses there too.

**D1b. The cap.** More than 200 points is a clear refusal: "use regions, or narrow the list". The tool never cuts a list in silence. The card joins near points into clusters by default.

**D1c. Privacy.** The org comes from the bound session, never from an argument. No log line holds a coordinate, and no coordinate goes into a URL. The answer to the model holds counts and keys, and no coordinate.

**D2. The card.**

- The tool puts one CUSTOM event `map_card` on the run stream. It holds the checked points, the regions, the basemap and the title. `chat_fold.py` keeps a CUSTOM event on the message, so the card draws again after a reload. The stream cuts the answer of a tool at 2,000 characters (`RESULT_CAP`), so the points do not go in it.
- The card is `src/components/maps/MapToolCard.tsx` (new). `MessageBubble.tsx` mounts it beside `StudioToolCards`. It draws its title row through `CollapsibleCardHeader`, and each control is the shared `Button`.
- The card draws with `src/components/ui/MapView.tsx`, which loads MapLibre on first use. `MessageBubble` loads the card with `next/dynamic`, and only for a message with a `map_card` event. So the chat bundle holds no code, stylesheet or style of the map. Its tiles and its boundary files come from the paths of "The shape", through `fetch`.
- `MapView` takes `basemap?: "street" | "outline"`. In outline mode, `composeStyle` drops the street source and its layers. The part then asks for no tile, and it sends no probe of the street map. The DataMeet outline, the states and the countries still draw.
- The card keeps the CRM look. A pin of a lead or a deal takes the colour of its stage type from `statusAccent.ts`. A pin of a contact or a company takes the colour of its owner from `categorical`. The rule is `colorOf`, and it moves to `src/lib/maps/` with `isApproximate`.
- The chat page is not sandboxed. The CSP of the app sets only `frame-ancestors` (`next.config.ts`), so the card needs no CSP change.

**D3. The registries.**

- `DISPLAY_TOOLS` in `subagent_contract.py`. Fence: `tests/unit/test_pack_guards.py`.
- `WITHHELD_TOOLS` and the WhatsApp form in `whatsapp_ui.py`. WhatsApp gets the labels as a text list. Fence: `tests/unit/test_wac_channel_parity.py`.
- `src/lib/chatPlacement.ts`, `src/lib/chatCardScroll.test.ts` and `src/lib/chatCardConformance.test.ts`.
- `acb_skills/chat_parity.py`: 11c named `/api/maps` and its GET routes. The new CRM route gets its row in `acb_common/app_manifests/crm.py`. Fences: `tests/unit/test_chat_parity.py` and `tests/unit/test_crm_ui_actions.py`.

**D4. Mira's rule for a screen (1b-iii).** It waits on 1a-ii (task 6291), because `@cc/ui/maps` and the two map imports of `SCREEN_VENDOR_IMPORTS` come from that slice. A rule that names an import that the compile refuses would break each screen that follows it. The text stays as written:

- `_STUDIO_MAP_RULES` in `tool_packs.py` is a dark block, as `_STUDIO_FILE_RULES` is. `pack_rules` adds it to the `studio-code` rules for an org that is also on `MAPS_ORGS`. It holds at most 80 words.
- `_STUDIO_CODE_FIRST_RULES` holds 1,314 of its 1,320 words. So no map word goes into it.
- The block says three things. Show places with `MapView` of `@cc/ui/maps`. Read `lat` and `lng` from a `geo` field. Never load a map script or a tile URL.
- `tests/unit/test_studio_code_tools.py` changes in three places:
  - `len(libs) == 12` becomes 14.
  - The libraries that the rules do not name become exactly `["maplibre-gl", "@cc/ui/maps"]`, as `FileField` and `FileView` are for the kit.
  - A new case holds that `_STUDIO_MAP_RULES` names `MapView`, `@cc/ui/maps` and the props `markers`, `routes`, `fit`, `height` and `onMarkerClick`. It also holds that an org off the flag reads no map word.

**D5. The chat rule (the `maps` pack).**

- The `words` and the `references` of the pack load it for a question about places: a map, sites, customers by place, figures by region. A question with no place does not load it. Route words wait for a route in the chat (task 6297). The words of the CRM ("company map", "map the columns") do not load it either.
- The `rules` of the pack hold at most 80 words, and they pin four cases:
  - a question about places gets the map.
  - a question with no place gets no map.
  - figures by region get the outline map with filled regions.
  - points get the street map. A route gets its words and its line with task 6297.
- The `when` line tells the loader to load the pack for a map.
- The production list of `TOOL_PACKS` must name `maps`, or `*`, before the flip of `MAPS_ORGS` turns the map on. A line of `TOOL_PACKS` is OWNER-ONLY (`work_plan.md` §6 D4). `test_maps_pack_dark.py` holds that rule.

### Done when (MAPS-1b)

Items 1 to 6 bind 1b-i, except item 5, which binds 1b-iii. Items 7 to 12 are the acceptance of 1b-i.

1. Off `MAPS_ORGS`, the `maps` pack is hidden. Fence: `tests/unit/test_maps_pack_dark.py` (new, in the shape of `test_crm_modules_pack_dark.py`).
2. `show_map` checks and returns its markers, and it declares its annotations. Fence: `tests/unit/test_map_tools.py` (new).
3. The chat card draws the markers with `MapView.tsx`, and each registry of D3 names the tool or the card. Fence: `test_pack_guards.py`, `test_wac_channel_parity.py`, `chatCardConformance.test.ts`, `chatCardScroll.test.ts` and `test_chat_parity.py`.
4. The new pack passes the registry and the count. Fence: `tests/unit/test_tool_packs_registry.py` (one tool, one pack) and `tests/unit/test_exact_tool_count.py` (the count of the pack cap).
5. [x] Mira's rule holds D4 (1b-iii, task 6432). Fence: `test_studio_code_tools.py`.
6. In a real Chromium, the card of a stubbed tool event draws three pins. Fence: `e2e/chat-map-card.spec.ts` (new), in the `ci` project.
7. The words of the pack load `maps` for a place question, and not for a question with no place. Fence: `tests/unit/test_map_pack_words.py` (new). It is deterministic, and it blocks.
8. The rules of the pack pin the four cases of D5 in at most 80 words. Fence: `test_map_pack_words.py`.
9. A golden trajectory holds three place questions and three questions with no place, with a scripted model. Fence: `evals/trajectories/test_map_reach_trajectory.py` (new), advisory. A live model eval needs the owner, because it costs more than USD 0.50.
10. `show_map` refuses more than 200 points, a bad point and an invented point. It names each unknown region. It takes the org from the session, and no log line holds a coordinate. Fence: `test_map_tools.py`. The `source` read stays in the org of the session under row level security. Fence: `tests/unit/test_map_tools_r8.py` (new, R8).
11. `MapView` in outline mode asks for no tile. Fence: `src/lib/maps/layers.test.ts` and `e2e/chat-map-card.spec.ts`.
12. The card and the CRM Map layout share the palette and the colour rule. Fence: `src/lib/maps/records.test.ts` (new).

### Verify (MAPS-1b)

```bash
timeout 900 uv run pytest -q tests/unit/test_map_tools.py tests/unit/test_maps_pack_dark.py tests/unit/test_pack_guards.py tests/unit/test_wac_channel_parity.py tests/unit/test_chat_parity.py tests/unit/test_tool_packs_registry.py tests/unit/test_exact_tool_count.py tests/unit/test_studio_code_tools.py
timeout 900 uv run pytest -q tests/unit/test_map_pack_words.py tests/unit/test_map_tools_r8.py tests/unit/test_crm_ui_actions.py evals/trajectories/test_map_reach_trajectory.py
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/maps src/lib/chatCardConformance.test.ts src/lib/chatCardScroll.test.ts && npx playwright test e2e/chat-map-card.spec.ts --project=ci
```

### Built (1b-i), 2026-12-13

1b-i is BUILT on the branch `maps-1b-mt-914cca11` (task 6256), dark behind `MAPS_ORGS`. 1b-iii (D4) came later, with task 6432 ("Built (1b-iii)").

- **What is built.** D1, D1a to D1c, D2, D3 and D5. Done-when 1 to 4 and 6 to 12. Task 6432 built done-when 5.
- **The pack.** `maps` is the last pack of `PACKS`, so the cap of a turn drops it first. It is a web chat pack, so a WhatsApp turn or a batch run holds no map.
- **What the build chose.**
  - A pair of coordinates in the words of the member loads the pack. Each number needs 3 decimals or more, so a pair of sums of money loads nothing.
  - The tool refuses the whole call when one point of the model is not in the words of the member. So the card draws only points that the tool checked.
  - `map_regions.py` takes a key (`IN-KA`), a name of the boundary files, or a common other name (`Orissa`, `USA`, `UK`). It sums two names of one region.
  - A boundary file that answers 404 now reads as "Maps are not turned on", as a tile 404 does. An outline map asks for no tile, so this is the way it learns it.
  - The card fits its points. Regions with no point fit India when each key is of India, and else the world.
  - India does not fit a chat card at the zoom of the states (3.5). So when each region is a state of India, `composeStyle` draws the states from zoom 0 (`statesOnly`). The CRM passes no regions, so its map does not change.
  - The fold "Interactive view" of `GenerativeUIPanel` hides `map_card`. The local run showed the points there a second time, as raw data.
  - `MessageBubble` loads the card with `next/dynamic`, only for a message with a `map_card` event.
- **The helpers that moved.** `colorOf` and `isApproximate` moved from `app/crm/lib/map.ts` to `src/lib/maps/records.ts`. The CRM Map layout, its test and the card import them from there. `boundsOfView`, `viewForBounds`, `stateBounds`, `boundsOfGeometry` and `totalsByCurrency` stay in the CRM, because the card does not use them.
- **The local run (2026-12-13).** The stack ran with `MAPS_ORGS`, the CRM places and our own street map, and Mira used the model of the developer. "Show our customers on a map" loaded the pack by its words. Mira read the companies and called `show_map` with `source`. The card drew 6 pins on the street map, with "1 record is not on the map". "Show sales by state on a map" with six figures drew the outline map with six filled states. After a reload both cards drew again from `chat_message.custom_events`. A search of the logs of the stack found none of the six points, at 3 decimals. The caplog case of `test_map_tools.py` is the fence of that rule.
- **Fix round 1 (PR 4587, the review of 2026-12-13).**
  - The CRM stores a bare code of a state (`MH`, `TN`). Such a code reads as a state when the other names of the map are states, or when no name is a country (`map_regions.resolve_regions`). A map of states and countries together is refused. The answer to the model names each filled region.
  - `MapView` draws a legend of the region values, from `regionLegend`, the ramp of the fill. A press on a region reads its name and its value. The card lists each region with its value, so a keyboard reaches each value.
  - `MapView` takes `cooperative`. The card sets it, so a wheel scrolls the thread, and only Ctrl or ⌘ with the wheel zooms the map. The CRM map keeps the wheel.
  - A map of regions fits the filled regions (`fit="regions"`). `regionsBounds` and `boundsOfGeometry` are in `src/lib/maps/geo.ts`. A short map takes a padding of 16 px.
  - A pin of a lead or a deal takes the hue of its stage (`stageHue`). The route now gives the colour and the name of the stage.
  - A Mirror CRM answers 404 `map_points_mirror`, and the tool says that the mirror holds no places yet.
  - The words load no map for "tasks by state", "plot the trend", a heat map or "where are our invoices". Route words wait for task 6297.
- **Fix round 2 (PR 4587, the second review of 2026-12-13).**
  - The `when` line of the pack names no route. `test_map_pack_words.py` checks the `when` line and the rules. Three suites that list each pack now hold `maps`.
  - A fit of regions stops at `REGIONS_FIT_MAX_ZOOM`, half a step under `BORDER_MAX_ZOOM`. So one small region, such as Delhi or Singapore, fills.
  - A country fits its main land (`mainLandBounds`). That is its largest polygon, and each polygon with a third of that area. So France and Germany fit Europe. A state of India keeps its whole box.
  - Values under 1, such as a win rate, get a ramp and a legend. The answer names a region of 0 or less as "not filled".
  - The card carries `left_out`, and its note counts the regions that the tool left out.
  - A fit of points in a short map keeps room for each name and for the credit strip. A fit of regions keeps them clear of the legend and the credit strip. A new size fits the map again until the member moves it.
  - The chat keeps 356 px for a card while its code loads (`MAP_CARD_SLOT_PX`). The tool catches a gateway that is down or slow.
- **Fix round 3 (PR 4587, the CI fences of 2026-12-13).**
  - The answer names every filled region, with no cut. A label takes `ask_tools.clip_words`.
  - The coordinate pattern of the pack is `COORDINATE_PAIR` of `acb_common.number_check`, the one number seam.
  - `show_map` is in the table of the tools that a sub-agent cannot call. The eval reads no internal token.
  - The tools of the Integrations pack stay last in the tools of `org-admin`.
- **Known limits.** The number check of CRM-Q29 does not read the regions of a card yet.

### Built (1b-ii), 2026-12-21

1b-ii is BUILT on the branch `maps-districts` (task 6298), dark behind `MAPS_ORGS`. It adds no flag, no table and no route.

**The interaction.** The member asks for sales by district in Kerala. The card fits Kerala, fills its districts by value, and lists each district with its value. A press on a district reads its name and its value.

- **The file.** `scripts/maps/build_boundaries.py` writes `india-districts.geojson`, the fourth boundary file. It holds the 640 districts of the Census of 2011, in 623,053 bytes. The lane takes 1 MiB for a boundary file, and `test_maps_boundaries.py` holds this file under 700 KB.
- **The source and the licence.** The source is DataMeet `Districts/Census_2011`, at the pinned commit of the other DataMeet files. `Districts/README.md` gives CC BY 2.5 India, and the file and the credit of the map say so. The state and country files did not change by one byte.
- **The key.** A district is the key of its state and its census code: `IN-KL-595` is Ernakulam. The 10 districts of Telangana and the 2 of Ladakh take the state that holds them now.
- **The record that stays out.** The source has one record with the code 0, "Data Not Available". It covers the land that the census did not count. It is no district, so it has no key and no fill. The official outline of India still draws round it.
- **The tolerance.** A district is simplified at 0.02 degrees, with the tool of the states. A district whose area moves more than 5 % takes 0.004, so 23 small districts such as Chennai and Mahe keep their shape.
- **The names.** `acb_skills/map_districts.py` holds the names and the other names, such as Gurugram for Gurgaon. `map_regions.py` stays the one map from a name to a key.
  - A name can carry its state: `Bijapur, Karnataka` or `Bijapur (KA)`.
  - 10 names are in two states. `show_map` refuses such a name alone, and its words give the two choices. It never picks one.
  - Four districts of Delhi have a bare name of a part of India: `Central`, `North East`, `North West` and `South West`. "Region wise" figures would fill a part of Delhi, so `show_map` refuses the bare name too. `Central, Delhi` names the district. `North`, `South`, `East` and `West` are in Delhi and in Sikkim, so the rule of the 10 names holds them.
  - `Balrampur` is in Uttar Pradesh in the file, and Chhattisgarh made its own in 2012. So the name needs its state. The list is `NAMES_THAT_NEED_A_STATE`.
  - One map shows one kind: states, districts or countries. A mix is refused, and the refusal names the regions that do not fit. Delhi alone is a state.
  - A map holds 640 regions at most. Past that, the refusal gives the cap and the count.
  - `Puducherry` is a state and a district. The other names of the map decide, and alone it is the state.
- **The year.** India made many districts after 2011. A new district, such as Palghar, is unknown, and the tool names it as left out. A new district that has the name of an old one in another state needs its state. A check from memory of the new districts of each state found one such name, `Balrampur`. An old district that lost land shows its shape of 2011. The card and the answer of the tool say that the districts are those of the Census of 2011.
- **The borders.** The fill and the lines of the districts stop at zoom 8, as each border does (CRX rule 7). The lines start at zoom 4. They are fainter than the state lines, and they draw under the state lines and the official outline.
- **The load.** The map loads the districts file only when a value has a district key. So a map of states, the CRM map and a map of points never load it.
- **The closed set.** `BOUNDARY_FILES` of the gateway and `BOUNDARY_NAMES` of the page hold the same 4 names. `test_maps_routes.py` holds them equal. The BFF and the lane read `BOUNDARY_NAMES`.
- **Why there are no city outlines.** The one open set is DataMeet `Municipal_Spatial_Data`, read at commit `9b4d1c2ece` on 2026-12-21. It is not clean, for these reasons:
  - The licence is CC BY-SA 2.5 India in 12 of the 17 city folders that the build read, and that asks for the same licence on each changed copy. The README of the repository gives CC BY 4.0, and there is no licence file. Most of the shapes were scraped from city sites, which give no open licence for them.
  - It holds 27 places. The Mumbai, Bengaluru, Pune and Kolkata folders have wards or zones, and no file of one city boundary.
  - It has no stable code for a city, and the years of the files differ.
  - The shapes of OpenStreetMap are ODbL. A cut of them in this file set needs an owner decision on the share-alike terms. The district of a city is the nearest region today.
- **Known limits.** Each district is simplified alone, as each state is. So at zoom 7 a thin double line can show between two districts. A census name such as `North` (Delhi) shows with no state in the readout of the map, and the list of the card says `North, Delhi`.

### Built (1b-iii), 2026-12-21

1b-iii is BUILT on the branch `maps-1b-iii` (task 6432). It holds D4, and D10 of MAPS-2.

- **The one text.** `_STUDIO_MAP_RULES` in `tool_packs.py` is `STUDIO_MAP_RULES` of `acb_common/studio_map_rules.py`, by import. The outside kit holds the same text. It has 79 words, and its cap is 80.
- **The gate.** `pack_rules` adds the block to `studio-code` when `STUDIO_CODE_FIRST_ORGS` and `MAPS_ORGS` both hold the org of the run. These two flags make the fact `studio_maps`, which opens the two map imports in the compile. A fault reads as off. The flag `CRM_MAP_ORGS` alone opens no rule.
- **The two imports.** The IMPORTS rule of Mira lists each import that a file may have, and it names no map import. So the first line of the map rule opens `@cc/ui/maps` and `maplibre-gl`.
- **The route.** The rule names the hook `useRoute`, which calls `cc.maps.route`. It gives the exact shape: the line is `result.line`, and `routes` takes `{id, line}` objects. For an org off `MAPS_ROUTE_ORGS`, the hook answers an `error` with words, and the screen still compiles.
- **Not checked.** No live model built a screen with this rule. The rung 1 demo checks it after the flags flip.

---

## MAPS-2 — a road route with distance, time and turns, saved on a record (HIGH), task 6250

Gate: AGENT-SAFE for the build, dark behind `MAPS_ROUTE_ORGS`. The build runs against a fake of `outbound_guard.request_https`, and it makes no live call. The owner said yes to Q-MAPS-4 (answer `1ea555df`, 2026-12-12): hosted openrouteservice of HeiGIT serves the routes until MAPS-6. Four acts stay OWNER-GATE:

- the account at openrouteservice and its key. The owner makes the account, and puts `MAPS_ORS_API_KEY` in `app.env` of the drop folder (`docs/secrets_drop.md`). It is a third party (CLAUDE.md §3a rule 3).
- the push of `app-env` to the box (`env-write`).
- the line in the privacy notice that names openrouteservice (HeiGIT) as a processor. It comes before the flip (done-when 13).
- the flip of `MAPS_ROUTE_ORGS` (`enforcement-flip`). The flag is in `OWNER_ONLY_FLAGS`, because a flip sends coordinates to a third party.

**Two slices (the audit of 2026-12-13).**

- **Slice A, the route of a screen (task 6250).** D1 to D8. Done-when 1 to 8 and 12 to 14. Done-when 11 is the live call, and the owner runs it after the key.
- **Slice B, the chat (task 6297). [x] D9 built, [x] D10 built with MAPS-1b-iii (task 6432).** D9 and D10. Done-when 9 and 10, and the chat half of done-when 1. It needs MAPS-1b (task 6256) first, because MAPS-1b makes the `maps` pack and `_STUDIO_MAP_RULES`.

**The read.** A route is a value of a record: a road distance, a drive time and a line. The map draws it, and the record keeps it.

**The interaction.** A member clicks a first point and a second point on the map. The map draws the route along the roads, and a summary shows the road distance and the drive time. The member clicks Save, and the record stores the numbers and the line. In the chat, the member asks how far it is by road between two points. Mira calls `map_route`, and a map card shows the route and its numbers.

### Decisions

**D1. The flag.** The key is a separate act, so the routes have their own flag.

- `MAPS_ROUTE_ORGS` has the grammar of `MAPS_ORGS`: org ids or `*`, empty by default. A SIGHUP reload applies a change.
- The field is `maps_route_orgs` in `acb_common/flag_registry.py`, at its sorted place, and it is in `OWNER_ONLY_FLAGS`.
- The reader is `maps_flag.route_on(org)`. It is true only when `MAPS_ROUTE_ORGS` holds the org AND `tiles_on(org)` is true. So a route never shows on a map that cannot draw.
- The shell fact is `studio_maps_route`: `route_on`, `maps_on` and `code_first_on` together. Only a code-first screen with a map can ask for a route. `READ_ONLY_ANSWER_KEYS` holds the fact.
- `env_guard.PLATFORM_ENV_NAMES` lists `MAPS_ROUTE_ORGS` and `MAPS_ORS_API_KEY`, so no tenant write can set one.

**D2. The provider, and the exception to rule 6.**

- **The exception.** A hosted router gets the coordinates of the route points. CRX rule 6 says that no place leaves the product. So a hosted router is an exception to rule 6. The owner said yes on 2026-12-12 (answer `1ea555df`), for coordinates only, until MAPS-6.
- **The provider.** openrouteservice, which HeiGIT runs on OpenStreetMap data. The adapter is `gateway/maps/openrouteservice.py`. It sends `POST /openrouteservice/v2/directions/{profile}/json` to the one host `api.heigit.org`, with the key in the header `Authorization`. The official client `openrouteservice-py` names this host and this path since 2026-11-12. The live call of done-when 11 proves them.
- **What leaves.** Only the coordinates of the points and the profile leave Metorite. No address, no record text and no name leaves. The points go in the body of a POST, never in a URL, because a client logs a URL.
- **Until the key.** The build and its tests run against a fake of `request_https` with answers built from the public docs. The fake answers are not recorded from the live service, so done-when 11 checks the field names.
- The key is the setting `MAPS_ORS_API_KEY`. The owner puts it in `app.env` of the drop folder, and `scripts/secrets.sh push app-env` writes it to the box. Today the `app-env` entry of `deploy/secrets/manifest.json` refuses a key that is not in its `allowed_keys`. So this row adds `MAPS_ORS_API_KEY` to `allowed_keys`, with the validator `non_empty` (done-when 12). The key is never in the repo, never in the browser, never in an answer and never in a log.
- **The limits of the free plan.** These are the limits of the Standard plan. The HeiGIT account FAQ and the page "Hosted API Restrictions" of the openrouteservice docs give them (read on 2026-12-13):
  - 2,000 directions a day for one key. The day is a window of 24 hours from the first request, not a UTC day.
  - 40 directions in any 60 seconds (a sliding window).
  - Past the daily limit, the service answers 403. Past the minute limit, it answers 429.
  - At most 50 waypoints in one route.
  - The docs give no size limit for the body of a directions request. They name only the answer 413 for a request that is too large. A body of 25 points is about 1 KiB, and the BFF and the gateway refuse a body past 4 KiB.
  - At most 6,000 km of route for the foot, bicycle and car profiles. The service measures the distance between the waypoints before it routes.
  - The provider takes a request with areas to avoid up to 150 km only. This row sends no area to avoid.
- **What HeiGIT keeps** (the HeiGIT account FAQ). It keeps the coordinates of a request with two decimals, about 1 km, to detect abuse. Its servers are in the EU. The privacy notice says this (done-when 13).
- **If the yes is withdrawn.** MAPS-2 waits for MAPS-6. Our own router then serves the same adapter.

**D3. The request.**

- The body is `{points, profile}`, the one shape of the gateway, the BFF and the lane.
- `points`: 2 to 25 points, each `{lat, lng}` in range. The two-point route is the must-have. A route may hold stops between them. 25 is below the 50 waypoints of the provider.
- `profile`: `car` (the default), `bike` or `walk`. The adapter sends `driving-car`, `cycling-regular` or `foot-walking`. Each costs the same one lookup.
- **The longest route.** The gateway adds the great-circle distance of each leg. A sum past 6,000 km gets 422 `route_too_long` before any lookup, because the provider refuses it too. The error code 2004 of the provider gets the same answer.
- A point that is not near a road gets 422 `no_route`, with plain words. So does a route that the provider cannot find. The adapter reads the error codes 2009 and 2010 of the provider, and never the text of its error.
- The gateway reads each point at 6 decimals, about 11 cm. A point with no number, or out of range, gets 400 `bad_map_request`, never 404.

**D4. The result.** The gateway gives one plain object, the same for the screen and the chat:

```ts
{
  distance_m: number;    // whole metres, along the roads
  duration_s: number;    // whole seconds
  line: string;          // encoded polyline, precision 5, at most 16,000 characters
  bbox: [number, number, number, number];               // west, south, east, north
  legs: { distance_m: number; duration_s: number }[];   // one for each pair of points
  steps: { text: string; road: string; distance_m: number; duration_s: number }[]; // at most 200
  provider: "openrouteservice" | "own" | "sample",  // the source of the result
  at: string;            // the time of the lookup, ISO 8601, UTC
  attribution: string;
}
```

The gateway makes the line simpler (Douglas-Peucker) until it fits in 16,000 characters. So the line fits a `longText` field.

- A simpler line keeps only points of the line of the provider. So each of its points is on that line.
- The tolerance stays at 50 m or less while the line fits at 50 m.
- A dense winding road of 1,500 km fits at 50 m (the measure of 2026-12-13). A longer road takes a larger tolerance.

`attribution` is a constant of the gateway, never text of the provider: "Route by openrouteservice (HeiGIT), OpenStreetMap contributors". A sample route says that it is a straight sample line.

**D5. The gateway.**

- The route is `POST /maps/route`. It reads the org from the session, and answers the one 404 body when `route_on(org)` is false.
- The checks run in this order:
  1. the session and the flag.
  2. the grammar.
  3. the call cap of `/maps` (`take_call`), the flood cap of the tiles. It allows 1,200 calls a minute for each member and 3,600 for each org. A cache hit counts here too.
  4. the longest route, the key and the cache.
  5. the lookup cap of the member and the lookup cap of the org.
  6. the provider.
- The cache is a key `maps-route:<sha256>` through `tenant_redis`, for 24 hours. The hash covers the profile and each point at 6 decimals. Only a route goes into the cache.
- **The cap of a member.** Each member makes at most 20 lookups a minute, through the one limiter `acb_common.door_limiter.take` (door `maps`, action `route`). Past it, the answer is 429 `maps_busy` with `Retry-After`. 20 is half of the 40 a minute of the key.
- **The cap of the org.** Each org makes at most 400 lookups a day (fix round 1). The owner's 2,000 is the ceiling, but one key serves every org with 2,000 a day. So one org may take a fifth of the key, and no org can empty it for the others. The counter is `api_egress.spend_day`, with the namespace `maps`, the counter `lookups` and the code `maps_daily_cap`. It adds no second counter. Past the cap, the answer is 429 `maps_daily_cap` with `Retry-After`.
- **The guard of the one key (fix round 1).** `openrouteservice.KeyGuard` holds the whole gateway process under the plan, before any call:
  - at most 40 calls in any 60 seconds, and at most 1,900 calls in a UTC day. The day of the plan starts at its first request, so the margin covers the drift.
  - past either, the answer is 429 `maps_provider_busy`, and no call goes. The day refusal says that the routes are used up for today.
  - after a 401 of the service, a breaker stops each call for 15 minutes. After a 403 (the daily quota), it stops each call until the next UTC day, and at least 15 minutes.
  - the guard counts by the UTC day, but the day of the plan starts at its first request. So a 403 can come before UTC midnight, or the plan can open again before it. The margin of 100 calls and the breaker cover the difference.
  - the guard holds counts and times only. It holds no tenant data, so it needs no Redis key across the orgs.
  - ⚠️ The gateway runs one process (`deploy/hostinger/acb-gateway.service.d/50-hardening.conf`). N workers would each hold a guard, and multiply its limits by N.
- **What a lookup costs.** A cache hit spends no lookup: no lookup of the day and no lookup of the member cap. It still counts against the call cap of `/maps`. A call that reaches the provider counts.
  - `api_egress.refund_day` gives the count of the day back when the provider gave no route for a reason of its own.
  - These reasons are a 429, a 5xx, a 401 or a 403, a timeout and a transport fault.
  - A 200, a 400, a 404 and a 413 keep the count, because the provider did the lookup.
- A Redis fault gets 503 `store_busy`, so the route fails closed.
- **The outside call.** It goes through `outbound_guard.request_https`, with a cap of 2 MiB and 15 s. `request_https` has no list of hosts. It takes `https` on port 443 to a public address only, and it follows no redirect. The adapter names its one host as a constant. It asks for no elevation, so the standard polyline decoder reads the line. `gateway/maps/openrouteservice.py` joins the files that may pass a cap in `tests/unit/test_outbound_guard_cap.py`, because a route answer is larger than the 64 KiB default.
- The answers:

| Case | Status and code |
|---|---|
| The route flag does not hold the org | the one 404 body |
| A body outside the grammar | 400 `bad_map_request` |
| A sum of the legs past 6,000 km, the code 2004 of the provider, a 413, or an answer past 2 MiB | 422 `route_too_long` |
| No `MAPS_ORS_API_KEY`, a 401 of the provider, or its breaker | 503 `maps_route_unavailable`: "Road routes are not available right now. Try again later." |
| A 403 of the provider (the day of the key is spent), or its breaker | 503 `maps_route_unavailable`: "Road routes are not available right now. Try again tomorrow." |
| Past 40 calls of the key in a minute, for the whole process | 429 `maps_provider_busy`, with `Retry-After` |
| Past 1,900 calls of the key in a UTC day, for the whole process | 429 `maps_provider_busy`: "Road routes are used up for today. Try again tomorrow." |
| Past the cap of the member | 429 `maps_busy`, with `Retry-After` |
| Past the cap of the org | 429 `maps_daily_cap`, with `Retry-After` |
| A Redis fault | 503 `store_busy` |
| The provider codes 2009 and 2010: no road near a point, or no route | 422 `no_route` |
| A 429 of the provider | 429 `maps_provider_busy`, with `Retry-After` |
| A 5xx of the provider, another 4xx, a timeout, a transport fault or an answer that does not parse | 502 `maps_upstream` |
| A route | 200 with the result of D4 |

- Each refusal holds a code and a sentence in plain words. No answer and no log holds the body of an error of the provider, because that body can hold the coordinates.
- The audit (`acb_audit.record`) holds the org, the member, the number of points, the profile and the result code. It holds no coordinate. Only a call past the lookup cap of the member writes an audit row. A cache hit and a refusal before that cap write none, so no loop of them fills the audit table. No log line holds a coordinate or the key.

**D6. The bridge and the BFF.**

- The SDK gets `cc.maps.route({points, profile})` only with the route fact, through its own marker in `SCREEN_SDK`. So with the fact off, the script is byte for byte the script of MAPS-1a.
- The parent checks each part of the request before any call: 2 to 25 points in range, and a profile of D3. A bad part gets `door_refused`, and nothing goes out.
- The lane `maps.route` branches before the shared bucket, as `maps.tile` does. It has its own small limits:
  - a bucket of 2 calls a second.
  - one route at a time for each frame, and ONE waiting slot (fix round 1).
  - 100 routes for each mount.
  - a time limit of 45 s for each route, in the SDK and in the parent, because a route can wait for the running one.
- **The waiting slot (fix round 1).** While a route runs, the newest request waits in the slot, and it runs when the running one ends. So two maps on one screen, or a new profile or stop during a lookup, each get an answer.
  - A newer request replaces the waiter. The older waiter gets `door_refused` with the plain words "A newer route of this screen took its place." It spends nothing.
  - `useRoute` asks again after that answer, and after `runtime_busy` of an empty route bucket (fix round 2), at most 5 times, 1 s apart. So three maps on one screen each get a route. Then it shows that the routes are busy.
- The parent asks the door of the page (`door.route`). Only the real door of a live app (`createRealDoor`) posts to the BFF. A door with no `route` refuses with plain words.
- The BFF adds `POST /api/maps/route`, with the same-origin check and a body of at most 4 KiB. It sends the JSON body to the gateway and passes back the status, the body and `Retry-After`.
- **The preview spends no lookup.** The two preview doors answer a straight line between the points, with `provider: "sample"`. They are `makeSampleDoor` (`sampleDoor.ts`) and the test door of the IDE pane (`makeTestDoor` in `sampleRows.ts`). The live preview door (`createLivePreviewDoor`) passes the route of its base door. No preview door reaches the BFF, as STU-RUN refuses an outside call in the preview.
- A refusal reaches the screen as the plain sentence of the gateway, through `door_refused`. The sentence has none of the words of a reason for the author (`DEV_REASON_SOURCE`), so the screen shows it.

**D7. Save the route on a record (owner update 2).**

- The app calls `cc.maps.route` and gets the plain result of D4. It then writes the values into its own fields through the door write that exists. The write keeps its approval rules: the card of L1c, or the click write of L1e when that flag holds the org.
- No new field type is needed. The fields to use:

| Value | Field type | Note |
|---|---|---|
| The two ends, and each stop | `geo` | `{lat, lng}`, as today |
| The road distance | `number` | Whole metres. The screen shows kilometres with `formatDistance` |
| The drive time | `duration` | Whole seconds. This type exists (C14) |
| The line | `longText` | The encoded polyline. `longText` holds 20,000 characters, and the line holds at most 16,000 |
| The provider | `text` | Optional |
| The time of the lookup | `datetime` | Optional |

- A `geoLine` field type is not needed for this rung. A `longText` holds the line, and `MapView` draws it with `decodeLine`. A query over the shape of a line is a later need, and it would need its own row.
- The example for a screen:

```ts
const r = await cc.maps.route({ points: [a, b] });
await cc.door.run("object:fibre_route.update", {
  id: record.id,
  data: { length_m: r.distance_m, drive_s: r.duration_s, route_line: r.line },
});
```

**D8. The kit.**

- `MapView` gets `onMapClick?: (point: {lat: number; lng: number}) => void`, for a screen that picks points. It joins the one API of 11c. A click on a point or a cluster is not a map click.
- A map click waits 250 ms (`MAP_CLICK_MS`, fix round 1). The `dblclick` of a double-click cancels both of its clicks, so a double-click zooms and places no point.
- `useRoute(points, profile?)` calls `cc.maps.route` and gives `{result, error, busy}`. With fewer than 2 points it asks nothing.
- `RouteSummary({result})` shows the distance, the time and the attribution.
- `formatDistance(m)` and `formatDuration(s)` live in `src/lib/maps/format.ts`. They use the number format of the kit (`numberFormat.mjs`, Indian by default).
- The line codec of the page is `decodeLine` and `encodeLine` of `src/lib/maps/geo.ts` (11c). The gateway keeps its twin in `gateway/maps/line.py`, and one test vector holds the two equal.
- Each step text and each road name comes from outside data. The gateway removes control characters and cuts each one to 200 characters. The kit draws it as text.

**D9. The chat.**

- The tool `map_route` joins the `maps` pack, hidden off `MAPS_ROUTE_ORGS`. Its arguments are the points of D3. MAPS-3 adds a place name for each point.
- The model gets the numbers, at most 20 steps and a line of at most 2,000 characters. The card draws the same line.
- To save a route from the chat, Mira calls the Studio record write tools that exist, with their cards.
- `chat_parity.py` moves `POST /api/maps/route` from `DEBT` to a `COVERED` row: the route is `map_route`. Slice A adds the request as debt of the wave P-7, paid by task 6297.
- A road name is outside text. The tool result marks the steps as data, in the envelope that the chat uses for outside content.

**D10. Mira's rule.** `_STUDIO_MAP_RULES` adds the route and the save shape of D7, within its cap. The rule says to save a route into a `number`, a `duration` and a `longText` field.

### Done when (MAPS-2)

1. With the route flag off, `cc.maps.route` is absent and `POST /maps/route` answers the one 404 body. Fence: `ccBridge.test.ts` and `tests/unit/test_maps_route.py` (new). Slice B adds `map_route` hidden, with its fence `test_maps_pack_dark.py`.
2. A route between two points gives the result of D4. A route with three stops gives two legs. Fence: `test_maps_route.py`, on a fake of `request_https` with openrouteservice answers built from the public docs.
3. The line of a long route fits in 16,000 characters. It decodes to points within 50 m of the route of the provider. Fence: `test_maps_route.py`.
4. The second call of a route hits the cache and does not count. Call 2,001 of a day gets 429 `maps_daily_cap`, and the count goes back. A Redis fault gets 503. Fence: `test_maps_route.py`, and `tests/unit/test_maps_redis_keys.py` for the prefix of each key. `test_tenant_redis.py` is over the scanner budget, so no slice edits it.
5. No coordinate goes into a log or an audit row. The key goes into no answer and no log. Fence: `test_maps_route.py` (a case reads the captured log).
6. The adapter may pass the answer cap, and no other new file may. Fence: `tests/unit/test_outbound_guard_cap.py`.
7. A screen picks two points, gets a route, and saves `length_m`, `drive_s` and `route_line` through the card of L1c. After a reload, the record shows them. Fence: `e2e/studio-map-route.spec.ts` (new), in the `ci` project, with `/api/maps/route` and the door stubbed.
8. The preview gives a straight sample route and calls no provider. Fence: `src/lib/studio/sampleDoor.test.ts` (new), for `makeSampleDoor` and for the test door of the IDE pane.
9. `map_route` gives the numbers, at most 20 steps and a short line, and the card draws the route. The tool declares read only, idempotent and open world. A golden trajectory holds the route question (advisory). Fence: `test_map_tools.py`, `test_chat_parity.py` and `chatCardConformance.test.ts`. Slice B.
10. [x] The rule names the route and the save shape. Fence: `test_studio_code_tools.py`. Built with MAPS-1b-iii (task 6432).
11. After the key, a live call gives a route between two points in Bengaluru. It checks the host, the header and the field names of the adapter. Fence: advisory. The owner, or the verifier with the key, runs `tests/live/live_maps_route.py` (new) by hand. ⚠️ This run is a gate before the flip of `MAPS_ROUTE_ORGS`. The fakes of the tests come from the docs. Only the live run proves the host, the path, the header and the fields.
12. The `app-env` entry of `deploy/secrets/manifest.json` takes `MAPS_ORS_API_KEY`, with the validator `non_empty`. Fence: `tests/unit/test_secrets_drop.py` (the exact list of `allowed_keys` and `validators`).
13. The member sees who made the route. The route summary of a screen shows "Route by openrouteservice (HeiGIT), OpenStreetMap contributors". The card of slice B shows it too. Fence: `test_maps_route.py` (the constant of the gateway) and `e2e/studio-map-route.spec.ts` (the words on the screen). Before the flip, the privacy notice names openrouteservice (HeiGIT) as a processor of the route points. That line is an OWNER-GATE act, and its fence is advisory.
14. `MAPS_ROUTE_ORGS` is in `flag_registry.py`, `OWNER_ONLY_FLAGS`, `env_guard` and `docs/flag_reload.md`, and the shell read answers `studio_maps_route`. Fence: `tests/unit/test_flag_registry.py`, `tests/unit/test_flag_flip.py`, `tests/unit/test_flag_reload.py` and `tests/unit/test_auth_me_shell.py`.

### Risks (MAPS-2)

- **The yes can be withdrawn.** Then rung 1 waits for MAPS-6, and the buy of the server needs its own yes.
- **One key for all orgs.** The free quota of the key serves every org: 2,000 a day and 40 a minute. The guard of the process holds the gateway under both (fix round 1). The breaker stops each call after a 401 or a 403, and the cap of an org is 400 a day. Five orgs at their caps still fill the day of the key. MAPS-6 removes the limit, or a paid plan does (Q-MAPS-3).
- **Coordinates leave Metorite.** The privacy notice names openrouteservice (HeiGIT) as a processor before the flip (done-when 13).
- **The CPU of a long route.** The simplification runs in a thread. On 2026-12-13 a line of 50,000 points took about 0.2 s, and a line of 75,000 points about 0.3 s.
- **Roads in India.** OpenStreetMap roads can be thin in rural areas. The owner checks the demo route against a known length.
- **Outside text.** A road name in OpenStreetMap is text that anyone can edit. The kit draws it as text, and the model reads it as data.

### Verify (MAPS-2)

```bash
timeout 900 uv run pytest -q tests/unit/test_maps_route.py tests/unit/test_maps_routes.py tests/unit/test_maps_redis_keys.py tests/unit/test_tenant_redis.py tests/unit/test_outbound_guard_cap.py tests/unit/test_chat_parity.py tests/unit/test_secrets_drop.py tests/unit/test_flag_registry.py tests/unit/test_flag_flip.py tests/unit/test_flag_reload.py tests/unit/test_auth_me_shell.py
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/maps src/app/build/apps/lib/ccBridge.test.ts src/lib/studio/sampleDoor.test.ts "src/app/api/maps/[[...path]]/route.test.ts" src/lib/studio/screenVendors.test.ts src/lib/studio/kit/kitMaps.test.ts src/lib/studio/outsideKit/kitFiles.test.ts src/lib/shell/shellPrefs.test.ts
cd workbench/control_plane && node scripts/build-studio-kit.mjs --check && npx playwright test e2e/studio-map-route.spec.ts e2e/map-view.spec.ts --project=ci
# Slice B adds: tests/unit/test_map_tools.py tests/unit/test_maps_pack_dark.py tests/unit/test_studio_code_tools.py src/lib/chatCardConformance.test.ts
```

### Built (slice A), 2026-12-13

Slice A is BUILT on the branch `maps-2a-mt-0b2e1ef4` (task 6250), dark behind `MAPS_ROUTE_ORGS`. The branch starts from 1a-ii (PR 4570). No test and no run called the service.

- **What is built.** D1 to D8. Done-when 1 (the screen half), 2 to 8 and 12 to 14. Done-when 11 waits for the key. Done-when 9 and 10 are slice B (task 6297), after MAPS-1b (task 6256). Slice B built D9 (see "Built (slice B)").
- **The gateway.** `POST /maps/route` in `routes/maps.py`, the adapter `gateway/maps/openrouteservice.py` and the line `gateway/maps/line.py`. The answers and the caps are the table of D5.
- **The line codec.** The page codec was there already (`decodeLine` and `encodeLine` of `lib/maps/geo.ts`, 11c). So the build added no second one on the page. The gateway twin reads the same test vector.
- **The door of a route.** The route is the part `RouteDoor` of `lib/maps/route.ts`, not a member of `StudioDataDoor`. A member there would change the door type of the outside kit, which MAPS-4 owns. Only `createRealDoor` gives `fetchRoute`. The sample door, the test door of the IDE pane, the door of the author check and the live preview door give `sampleRoute`.
- **The kit.** `useRoute`, `RouteSummary`, `formatDistance` and `formatDuration` (`lib/maps/format.ts`), and `onMapClick` on `MapView`. A click on a point or a cluster is no map click.
- **What the build chose.**
  - The member cap answers 429 `maps_busy`, the code of the tile cap.
  - A step text loses each control character and each format character, such as a bidi override.
  - The cache write is best effort: the lookup is spent, so the member still gets the route.
  - The parent drops each key of a point but `lat` and `lng`, so a screen may pass its markers.
  - `chat_parity.py` records `POST /api/maps/route` as debt of the wave P-7, paid by task 6297. The `shell` ceiling goes from 5 to 6. Slice B paid it (6 to 5).
- **The measure of the line (2026-12-13).** The road is dense and winding, and the tolerance is 50 m.
  - 1,000 km: 2,218 of 50,001 points stay, in 9,246 characters. One pass took 0.2 s.
  - 1,500 km: 3,361 of 75,001 points stay, in 13,963 characters. One pass took 0.3 s.
- **The local run (2026-12-13, slot 47, the fixture street map).** `DEV_UP_ORGS_ON="MAPS_ORGS MAPS_ROUTE_ORGS STUDIO_CODE_FIRST_ORGS"`. A gateway with a fake of `request_https` served the route. No call left the PC.
  - With no key, the route gave 503 `maps_route_unavailable`. The shell read said `studio_maps_route: true`.
  - With the key, two points in Bengaluru gave 200 with `provider: "openrouteservice"` and the credit line. The second call gave the same answer from the cache, and the fake saw one lookup.
  - Redis held `maps:lookups` at 1, one `maps-route` key with a TTL of about 24 hours, and one `door-rl:maps:route` key. Each key had the prefix of the org. No log line held a coordinate.
  - A bad body gave 400, Bengaluru to London gave 422 `route_too_long`, and another site gave 403.
  - With `MAPS_ROUTE_ORGS` empty, the route gave the one 404 body, and a tile still gave 200.
- **The look.** `e2e/studio-map-route.spec.ts` writes the captures with `STUDIO_MAP_ROUTE_SHOTS`: the route in light and dark, the card of the save, and the saved distance after a reload. They are in `workbench/control_plane/ux-shots/maps-2a/`, which git ignores.
- **Open.**
  - The owner puts `MAPS_ORS_API_KEY` in the drop folder and pushes `app-env`. Then the owner, or the verifier with the key, runs done-when 11: `tests/live/live_maps_route.py`. With no key, the script exits 2 and sends nothing.
  - The privacy notice names openrouteservice (HeiGIT) before the flip (done-when 13, OWNER-GATE).
  - Fix round 1 added the guard of the key in the process, the breaker and the org cap of 400. It also added the waiting slot of the bridge and the wait of a map click.


### Built (slice B), 2026-12-14

Slice B builds D9 on the branch `maps-2b` (task 6297), dark behind `MAPS_ROUTE_ORGS`. A fake of the gateway stands in for the route service. No test and no run called the service.

- **The tool.** `map_route(from_point, to_point, stops, mode)` is the second tool of the `maps` pack (`acb_skills/map_tools.py`). The names `from_point` and `to_point` replace `from` and `to`, because `from` is a Python keyword. A point is `{label, lat, lng}`, and its numbers must be in the member's words of the turn, as for `show_map`. The mode is `car`, `bike` or `walk`. A place name with no typed coordinates gives the refusal `route_invented` until MAPS-3 adds the place lookup.
- **The same action.** The tool posts `{points, profile}` to `POST /maps/route` as the member. It sends only the two numbers of each point, in the body. The label stays in Metorite. The gateway keeps the flag, the caps, the cache and the one outside call.
- **The answer to the model.** The numbers, at most 20 steps and the credit. The steps sit in one block of `UntrustedFrame` with the label `TOOL DATA`, with its data note. The line goes to the model only when it holds 2,000 characters or fewer. The card keeps the line of the gateway, up to 16,000 characters.
- **The risk marks.** `read_only`, `idempotent` and `open_world=True`. A held chat drops the tool in most cases. With `PERM_READ_GRANT_ORGS` on, a held chat for mail keeps `map_route`, because `egress.is_platform_read` does not test `open_world`.
- **Dark.** `_tool_injection._drop_pack_route_unless_on` drops the tool for an org off `MAPS_ROUTE_ORGS` (`route_on`, which needs `MAPS_ORGS` too). It fails closed. The `when` line of the pack names no route, so an org on `MAPS_ORGS` only sees no route offer. The words "by road", "road distance", "driving distance", "drive time" and "driving time" load the pack. The rule holds one line for `map_route`, "if you hold it", and the rule stays at 78 words.
- **The card.** The event is `map_card` with a `route` key. `MapToolCard` draws the line with `routes` of `MapView`, the road distance, the drive time, the steps as text and "Route by openrouteservice (HeiGIT), OpenStreetMap contributors". The words are a constant of the card (`ROUTE_CREDIT`), never text of the event.
- **The registries.** `DISPLAY_TOOLS`, `WITHHELD_TOOLS` and `WHATSAPP_FORMS`, the family `maps`, `config.json` of `agent-org-admin`, `chatPlacement.ts` and the org-admin scope fence. `chat_parity.py` holds `POST /api/maps/route` as a COVERED row (`map_route`, `POST /maps/route`), and the `shell` ceiling goes from 6 to 5.
- **D10.** Slice B did not build it. MAPS-1b-iii (task 6432) built it, with the route and the save shape of D7 in the rule ("Built (1b-iii)").
- **Open.** The golden trajectory of the route question (done-when 9, advisory) is not written. The e2e capture of the route card is not taken. Both need a stack with the route flag on and a fake service.

### Rung 1 demo (11c, MAPS-1a, MAPS-1b and MAPS-2)

Before the demo, the screen `screens/routes/RouteMap.tsx` of the app "Fibre route length" (HathiLabs, app `c4e71830`) moves to `MapView` and `useRoute`. The owner, or Mira in the session of the owner, makes that change in a draft, and the owner publishes it. It is app content of the HathiLabs org, not repo code, so no slice owns it. The demo task holds it.

In the demo, the owner opens the app. The owner picks two points, sees the route along the roads with its road distance and drive time, and clicks Save. After a reload, the record shows the saved distance. In the chat, the owner asks for the road distance between the same two points, and gets the same number. The rung ends only when each slice of the rung is live.

---

## MAPS-3 — location details: an address, a point, and places near it (HIGH), tasks 6251, 6452 and 6453

Gate: AGENT-SAFE for the build, dark behind `MAPS_PLACE_ORGS`. A hosted address provider is OWNER-GATE, because the text of an address leaves Metorite (CRX rule 6, Q-MAPS-1). The flip is OWNER-GATE (`enforcement-flip`).

**The interaction.** A member types a place in a screen or in the chat. The map moves to the point, and shows the place and its area. With 3c, the member types a full address, and a click on the map shows the address of that point.

### The slices (the split of 2026-12-22)

| Slice | Task | What | Waits for |
|---|---|---|---|
| 3a | 6251 | [x] BUILT, dark. The chat, from the table. The tool `map_place`, a place name in `show_map` and `map_route`, and `POST /maps/place` | Nothing |
| 3b | 6452 | The screen, from the table. `cc.maps.place`, the BFF, the kit and the map rule of Mira | 3a |
| 3c | 6453 | A full address, `reverse` and `nearby`, from a provider | MAPS-6, or an owner yes to Q-MAPS-1 |

- **The table.** 3a and 3b read the PIN and city table of CRX 11a. They make no outside call, so no address leaves Metorite.
- **The cap.** A table answer spends no lookup of the 2,000 a day. It counts only in the call cap of `/maps`. An answer of a provider (3c) spends one.
- **The flip.** Only 3c waits for MAPS-6. The flip of `MAPS_PLACE_ORGS` for 3a and 3b waits for the owner preview only.
- **The switch of 3c.** The outside provider gets its own switch. So `MAPS_PLACE_ORGS` alone never sends the text of an address out of Metorite.

### MAPS-3a — a place name in the chat, from the table (HIGH), task 6251

**The interaction (3a).** A member asks for a map or a road distance and names a city or a PIN code. The map card shows the point of each place, with its resolved name and the credit of GeoNames.

**D1. The flag.** `MAPS_PLACE_ORGS` is a list of org ids or `*`, and it is empty by default. The reader is `maps_flag.place_on(org)`: the org is on the list, AND `tiles_on(org)` is true. The flag is not owner-only, because nothing leaves Metorite.

**D2. The route.** `POST /maps/place` takes `{q}`. The checks run in this order:

1. The session.
2. The flag. Off, the answer is the one 404 body.
3. The grammar. An empty text, more than 200 characters or a control character gets 400 `bad_map_request`.
4. The call cap of `/maps` (`take_call`). Past it, 429. With a Redis fault, 503.
5. The table (`gateway/maps/places.py`).

The route makes no outside call, and it never calls `spend_day`. It writes no audit row. No log line holds the text of the query or a coordinate.

**D3. The answer.** It is `{matches, exact, country_named, names, longer}`.

- `matches` holds at most 5 places. Each one is `{lat, lng, label, road, area, city, state, postcode, country, kind, provider, at, approximate, attribution}`, with null for an unknown value. `provider` is `table`.
- `kind` is `pin`, `city` or `district`. A PIN with no point of its own takes the point of its city (`city`) or of its district (`district`). `approximate` is true for both.
- `exact` is false when no place has the name, and each match only starts with it. Such a match is an offer, never an answer.
- `country_named` is true when the query has a part for a state or a country.
- `names` holds the names that mean the same place: the name itself and its old or new name (`CITY_ALIASES`).
- `longer` holds the longer names of cities that hold the name as whole words. "Mumbai" gives "navi mumbai". A longer name of the same state is left out, so "Delhi" does not give "new delhi".

**D4. The rules of the table.**

- With no country in the query, the places of India answer first. Places outside India answer when India has none.
- A city outside India also answers when it is 10 times larger than each city of India with its name (`FAR_LARGER`). "Dhaka" gives the capital of Bangladesh and the town of Bihar, so the member chooses. "Hyderabad" gives only the city of India.
- A part after a comma must be a state of India or a country. Any other part gives no match, so "MG Road, Pune" is never a guess.
- A name that several places have gives each of them. The table never picks one.

**D5. The tool `map_place(q)`.** It joins the `maps` pack, hidden off the flag (`_drop_pack_route_unless_on`). It draws no card. Its answer holds the matches with their numbers. Its docstring is the one place that teaches the form `{"place": "Pune"}`. The signature and the docstring of `show_map` and `map_route` do not change, so an org off the flag sees the schema of `main`.

**D6. A place in a map tool.** A marker of `show_map` and a point of `map_route` take `{"place": "Pune"}` in the JSON that they take today.

- A point with raw numbers keeps its rule: its numbers must be in the member's words. An answer of `map_place` never adds a number to that list.
- The tool resolves the name through `POST /maps/place`. The model never copies a coordinate.
- Several matches give a refusal with the choices. A name that is only outside India gives a refusal with the offer ("Whitefield, GB"), unless the call names the country.
- `show_map` takes a name from any context, and the card shows the resolved name.
- `map_route` takes a name only from the member's words of this turn. An old and a new name of a city count both ways. A state or country that the member did not write never decides between places.
- A part that only the model wrote must still fit the place that the member's words give. Else `map_route` refuses the call, names that place and asks the member. So "Dhaka, Pakistan" or "Gandhinagar, Bengaluru" never gives a distance from another city.
- A name that the member wrote only inside a longer city name is refused. From "Navi Mumbai", the model may not pass "Mumbai".
- A state or a country that the member wrote right after the name must fit too. "Hyderabad, Pakistan" or "Hyderabad, Sindh, Pakistan" with "Hyderabad" from the model is refused. The refusal tells the model not to call again with the bare name.
- A city after a comma never stops a route, because it is most often the next place ("Pune to Mumbai, Delhi to Agra"). Delhi, Chandigarh and Puducherry count as cities here.
- `map_route` refuses a `district` match. For a `city` match, the answer says that the distance runs from the centre of the city.
- `map_route` sends only numbers to `POST /maps/route`, never a name.

**D7. The card.** A card with a point of the table shows "Places: GeoNames (CC BY 4.0)". The words are a constant of the card, never text of the event. A point that is approximate draws hollow, as a CRM point does.

**Done when (MAPS-3a).**

1. Off the flag, `POST /maps/place` gives the one 404 body and `map_place` is absent. The schemas of `show_map` and `map_route` equal `main`, and a place name gets the refusal of `main`. Fence: `tests/unit/test_maps_place.py` (new), `test_maps_flag.py` and `test_maps_pack_dark.py`.
2. 560066 gives one `pin` match, and 781001 gives an approximate match. Bangalore gives Bengaluru, and "Pune, Maharashtra" gives Pune. Aurangabad gives two or more. An unknown name gives none. Fence: `test_maps_place.py`.
3. A bad query gets 400, a call past the cap 429, and a Redis fault 503. A table answer never calls `spend_day`. Fence: `test_maps_place.py`.
4. No path calls `outbound_guard` or another host. No log and no audit row holds the query or a coordinate. Fence: `test_maps_place.py`.
5. `show_map` with names draws the resolved points, with the GeoNames credit and the approximate mark. It refuses a name of several places, a name only outside India and an unknown name, with the choices. Fence: `test_map_tools.py` and `card.test.ts`.
6. `map_route` takes two names from the member's words, and the body to `/maps/route` holds numbers only. A name that is not in the words, or a `district` match, is refused with no route call. Fence: `test_map_tools.py`.
7. An invented raw coordinate is refused, also right after a `map_place` answer that held it. Fence: `test_map_tools.py`.

### Verify (MAPS-3a)

```bash
timeout 900 uv run pytest -q tests/unit/test_maps_place.py tests/unit/test_maps_flag.py tests/unit/test_maps_route.py tests/unit/test_maps_routes.py tests/unit/test_maps_redis_keys.py tests/unit/test_map_tools.py tests/unit/test_map_pack_words.py tests/unit/test_maps_pack_dark.py tests/unit/test_pack_cues.py tests/unit/test_pack_requests.py tests/unit/test_tool_packs_registry.py tests/unit/test_subagent_blocked_tools.py tests/unit/test_chat_parity.py tests/unit/test_crm_places_data.py tests/unit/test_flag_registry.py tests/unit/test_flag_flip.py tests/unit/test_flag_reload.py tests/unit/test_flag_doc_sorted.py
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/maps src/lib/chatCardConformance.test.ts src/lib/chatPlacement.test.ts
cd workbench/control_plane && npx playwright test e2e/chat-map-card.spec.ts --project=ci
```

### Built (MAPS-3a), 2026-12-22

MAPS-3a is BUILT and on `main` (PR 4759, task 6251), dark behind `MAPS_PLACE_ORGS`. It adds no table and no migration, and it makes no outside call.

- **A PIN with no point of its own.** The table holds 6,754 of them. It gives the point of the city, or of the district. So 781001 is a `district` match, and `map_route` refuses it.
- **Two towns with one name in one state.** 37 names have two or three towns in one state, such as Udaipur in Rajasthan. The label cannot tell them apart, so the refusal asks for the PIN code.
- **The start of a name.** "Thiruvananthap" gives the full name as an offer. A map tool never draws an offer.
- **The words of the member.** `map_route` drops a state that the member did not write, before it asks. So "Aurangabad" from the member is refused with its two choices, also when the model writes "Aurangabad, Bihar". A state counts by each of its names, and a code of two letters counts only in capital letters.
- **Fix round 1 (2026-12-22).** `map_route` dropped a part of the model with no check, so "Dhaka, Bangladesh" gave the town of Bihar. It now asks the table a second time with the whole text, and the two answers must hold the same place. This also refuses a part that is no state and no country. The label of a PIN fits its own city, so it still works.
- **Fix round 2 (2026-12-22).** 142 PINs hold a district with a mark, such as "Bilaspur (HP)", and their own label gave no match. Each PIN of the table now resolves from its own label. Only the chat card asks for the room of a name that wraps (`nameRoom` of `MapView`), so the map of the CRM keeps the padding of `main`.
- **Fix round 3 (2026-12-22).** The check of what the member wrote after a name reads states and countries only. It needs a lookup only for the part between of "Hyderabad, Sindh, Pakistan", one for each different part and at most 5 for one call.
- **The size rule.** At `FAR_LARGER` = 10, six names of India get a second offer: Dhaka, Jining, Kandahar, Bissau, Wellington and Samba. A border town such as Bharatpur is 1.5 times larger in Nepal, and it stays the city of India.
- **The words of a refusal.** In a route, the refusal says that the member must write the state or the country. It never says to call again with a country that only the model wrote.
- **The name under a pin.** A fit of points in a short map keeps room for each line of the longest name (`nameLines`). "560066, Bengaluru, Karnataka" takes two lines, and the credit covered the second one. A tall map keeps its padding.
- **The label.** The card shows the name of the table, never a label of the model.
- **The cap of names.** One map takes at most 50 different place names, because each one is a call of the gateway.
- **Known limits.**
  - The table has no area, no street and no district name.
  - "Bijapur" gives the town of Chhattisgarh only. The table holds the city of Karnataka as Vijayapura, and `CITY_ALIASES` has no row for it. With "Karnataka" from the member, the answer is no match. With "Karnataka" from the model only, the tool asks the member.
  - A bare name with a larger city outside India, but less than 10 times larger, gives the city of India. The model can add the country, and the tool then asks the member. The answer and the card name the resolved place.
  - "Vadodara" from the model settles a "Baroda" of the member. The table has a small town "Baroda" too, but the old and the new name of a city count as one name.
  - A city that the member wrote after a comma is not read as a part of the name. "Gandhinagar, Jammu" with "Gandhinagar" from the model gives the city of Gujarat. The answer and the card name the resolved place.
  - The table knows no state of another country. "Salem, Oregon" gives a refusal, but a second call with "Salem" gives the city of Tamil Nadu.
  - A country in another form of words is not seen: "Hyderabad of Pakistan" or "Pakistan's Hyderabad".
  - A state that starts the next pair is read as a part of the name: "Pune to Mumbai, Goa to Pune" is refused, and the tool asks.
  - Past 5 different parts between in one message, the check passes over the rest.
  - The rule of the longer name knows the cities of the table only. It does not know a station or an area, such as "Mumbai Central".
  - The state of the member can stand beside another city of the same message. The answer and the card name the resolved place.

### MAPS-3b — a place in a screen, from the table (HIGH), task 6452

**The interaction (3b).** A member types a city or a PIN code in a screen of an app and clicks Find place. The map shows the place, or the screen shows the choices. The member clicks Save, and the record keeps the point and its words.

`cc.maps.place({q})` gives the answer of `POST /maps/place` (3a D2 and D3). The gateway route does not change. The slice adds no table, no migration, no provider and no flag.

**D1. The fact and its three flags.** The shell read says `studio_maps_place: true` when three lists hold the org: `MAPS_PLACE_ORGS`, `MAPS_ORGS` and `STUDIO_CODE_FIRST_ORGS`. It does not need `MAPS_ROUTE_ORGS`, so an org can have places and no routes. The client resets the fact on each path that resets `studio_maps_route`, so a change of tenant never keeps it.

**D2. The marker of the SDK.** `cc.maps.place` has its own marker in the map part of the SDK, beside the marker of the route. Off the fact, the marker is empty, and the script equals the script of before, byte for byte. The call posts only `{q}`.

**D3. The lane.** `maps.place` has its own bucket of 2 calls a second and its own cap of 300 for each mount. It never takes from the 20 calls a second of the door, and never from the route lane. Past either, the screen gets `runtime_busy`. The parent checks the text with the grammar of 3a D2 and sends only `q`.

**D4. The BFF.** `POST /api/maps/place` checks the origin and the session, as the route does. A body past 4 KiB or outside the grammar gets 400, and no gateway call runs. The text goes in the body only, never in a URL or a log line. The answer of the gateway passes back with `Retry-After` and `Cache-Control: no-store`.

**D5. The door part and the sample answer.** `PlaceDoor` holds `place`, as `RouteDoor` holds `route`. It is not a member of `StudioDataDoor`. Only `createRealDoor` asks the BFF. Each preview door and the mock door of the outside kit answer one sample place, with `provider: "sample"` and no network.

**D6. The kit part.** `PlaceSearch` of `@cc/ui/maps` holds the field, the button, the choices, the words and the credit. `onPick` gives the place, or `null` when the member changes the text.

- One sure place goes to `onPick` at once. It is one match with `exact: true`, in India, or with a country in the text.
- Several matches are choices, and the member picks one.
- With `exact: false`, or one place outside India with no country in the text, each match is an offer. It goes to `onPick` only after a click.
- No match shows plain words with the next step.
- `PlaceSearch` never writes. The Save of the screen does.

**D7. The credit.** The credit of GeoNames shows beside the result. It is the `attribution` of the answer, drawn as text.

**D8. The map and the save.** `placeMarker(place)` gives the marker of a place, and a kind other than `pin` draws hollow. `placeView(place)` takes the map to it, because the fit of `MapView` runs once.

The screen saves `{lat, lng}` in a `geo` field, and `label` and `kind` in `text` fields. The write is the door write of today, with the card of L1c. After a reload, `placeMarker` draws the saved record from these three values.

**D9. The second rule.** `STUDIO_PLACE_RULES` is a second constant in `acb_common/studio_map_rules.py`, with its own cap of 70 words. `STUDIO_MAP_RULES` does not change, because it holds 79 of its 80 words. Mira reads the place rule only for an org with the three flags of D1. The outside kit holds the same text for the same orgs, and `kit.json` holds `mapsPlace`.

**D10. The parity.** `POST /api/maps/place` is a COVERED row of `chat_parity.py`, with `map_place` as its tool.

**The flip.** The flip of `MAPS_PLACE_ORGS` opens 3a and 3b together. So the owner preview of the flip needs the captures of 3a and of 3b.

**Done when (MAPS-3b).**

1. Off the flag, the call is absent. Fence: `ccBridge.test.ts`.
2. A screen finds a place and saves its point and its words on a record. Fence: `e2e/studio-map-place.spec.ts` (new).
3. `studio_maps_place` is true only with the three flags of D1, and it does not need `MAPS_ROUTE_ORGS`. Off, the SDK script equals the script of before, byte for byte. Fence: `test_auth_me_shell.py`, `test_auth_me_shell_r8.py`, `shellPrefs.test.ts` and `ccBridge.test.ts`.
4. The BFF sends only `{q}`, in the body. A bad body gets 400 with no gateway call. A 404, a 429 and a 503 pass back with `Retry-After`. No URL and no log holds the query. Fence: `route.test.ts` of the BFF and `place.test.ts`.
5. The lane has its own bucket and its own cap for each mount. It never takes from the 20 calls a second of the door. Fence: `ccBridge.test.ts`.
6. Each preview door and the mock door answer a marked sample with no network. Fence: `sampleDoor.test.ts` and `mockDoor.test.ts`.
7. Several matches are choices. An offer never saves by itself. No match shows plain words. Fence: `place.test.ts` and `e2e/studio-map-place.spec.ts`.
8. The credit shows beside the result, from `attribution`. An approximate place draws hollow. Fence: `e2e/studio-map-place.spec.ts`.
9. The save goes through the door write into a `geo` field and `text` fields, with the card of L1c. The record shows them after a reload. Fence: `e2e/studio-map-place.spec.ts`.
10. The committed kit equals a fresh build, and `kit.json` holds `mapsPlace`. Fence: `kitFiles.test.ts` and `test_studio_outside_kit.py`.
11. Mira and the kit get the place rule only for an org with the fact, and `STUDIO_MAP_RULES` does not change. Fence: `test_studio_code_tools.py` and `test_studio_outside_kit.py`.
12. `POST /api/maps/place` is a COVERED row. Fence: `test_chat_parity.py` and `test_home_tools.py`.

### Verify (MAPS-3b)

```bash
timeout 900 uv run pytest -q tests/unit/test_auth_me_shell.py tests/unit/test_maps_place.py tests/unit/test_maps_flag.py tests/unit/test_maps_pack_dark.py tests/unit/test_studio_outside_kit.py tests/unit/test_studio_code_tools.py tests/unit/test_studio_screen_imports.py tests/unit/test_tool_packs_registry.py tests/unit/test_chat_parity.py tests/unit/test_home_tools.py tests/unit/test_flag_reload.py tests/unit/test_flag_registry.py tests/unit/test_flag_doc_sorted.py tests/unit/test_read_tool_paging.py
# R8, with a database of scripts/dev_db.sh:
timeout 900 uv run pytest -q tests/unit/test_auth_me_shell_r8.py
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/maps src/app/build/apps/lib/ccBridge.test.ts "src/app/api/maps/[[...path]]/route.test.ts" src/lib/shell/shellPrefs.test.ts src/lib/studio src/components
cd workbench/control_plane && node scripts/build-studio-kit.mjs --check && npx playwright test e2e/studio-map-place.spec.ts e2e/studio-map-route.spec.ts e2e/studio-map-frame.spec.ts --project=ci
```

### Built (MAPS-3b), 2026-12-22

MAPS-3b is BUILT on the branch `maps-3b` (task 6452), dark behind `MAPS_PLACE_ORGS`. It adds no table, no migration, no provider and no flag. The gateway route did not change.

- **The part.** A screen draws `<PlaceSearch onPick={...}/>`. A change of the text takes the pick away, so a Save never keeps the place of an older text.
- **Two towns with one label.** Udaipur of Rajasthan is in the table two times. The choices then show the coordinates, so the member can tell them apart.
- **The words of a 503.** The BFF passes the 503 of the gateway back. The page shows its own words for it, because the gateway text is for a developer.
- **The answers of the test.** `e2e/maps/placeAnswers.json` holds the answers that `gateway/maps/places.py` gave on 2026-12-22.
- **Known limits.**
  - A saved record shows no GeoNames credit after a reload, unless the screen saves that text too. A saved route has the same limit.
  - Each preview answers one fixed sample place near Bengaluru for each text.
  - The card of L1c shows the point and the words as the text of the write. It draws no map.
  - The limits of the table in "Built (MAPS-3a)" bind here too.

### MAPS-3c — a full address, reverse and nearby (HIGH), task 6453

It waits for MAPS-6, or for an owner yes to a hosted provider (Q-MAPS-1).

- **Calls.** `cc.maps.place({q})` takes a full address and gives up to 5 matches. `cc.maps.reverse({lat, lng})` gives one address. `cc.maps.nearby({lat, lng, kind, radius_m})` gives up to 50 places of one kind, within 5 km. The tools are `map_place`, `map_reverse` and `map_nearby`.
- **The provider.** For a full address, the gateway calls one adapter behind `gateway/maps/places.py`, after the table. The build and the tests use a fake with recorded answers. The real provider is our own server of MAPS-6 (Nominatim or Photon for addresses, and an index of places from OpenStreetMap).
- **The switch.** The provider has its own switch, beside `MAPS_PLACE_ORGS`.
- **The cap.** Each lookup of the provider counts in the same 2,000 a day of the org as a route (owner).
- **The order.** The build may land before MAPS-6. The flip of the switch waits for MAPS-6, or for an owner yes to a hosted provider.

**Done when (MAPS-3c).**

1. Off the switch, the new calls and tools are absent, and `place` reads the table only. Fence: `ccBridge.test.ts`, `test_maps_place.py` and `test_maps_pack_dark.py`.
2. Each call gives the shape of D3, from the fake. A radius past 5 km is refused. Fence: `test_maps_place.py`.
3. A lookup of the provider counts in the cap of the org, and a cache hit does not. No address text goes into a log. Fence: `test_maps_place.py`.
4. The chat tools pass the parity and the card rules. Fence: `test_chat_parity.py`, `test_map_tools.py` and `chatCardConformance.test.ts`.

**Risk.** Addresses in India are often not in OpenStreetMap at house level. A match may stop at the road or the area. The result says which (`kind`).

---

## MAPS-4 — the outside kit (STANDARD), task 6252

Gate: AGENT-SAFE. No flag of its own. A map in an outside app still needs `MAPS_ORGS` for the org at run time.

**The interaction.** A coding agent outside Metorite builds an app with a map. It imports `@cc/ui/maps`, checks the folder, and pushes it as a draft. The member previews the app with the map in Studio.

- `scripts/build-studio-kit.mjs` writes the two map imports into `screen_imports.json`, so the gateway check (`gateway/studio/screen_imports.py`) takes them.
- The kit gets `types/maps.d.ts` from the source of `@cc/ui/maps`, and the types of `cc.maps` in `types/cc.d.ts`.
- The mock door (`src/lib/studio/outsideKit/mockDoor.ts`) answers `cc.maps.tile` with a blank tile, and `cc.maps.route` and the place calls with the sample answers of the preview.
- The `AGENTS.md` of the kit names the map rule of Mira (`_STUDIO_MAP_RULES`). It holds the text of the rule, not a second copy of it.
- An app from "Load from GitHub" (D259) passes the same check.

**Done when (MAPS-4).**

1. The committed kit equals a fresh build, and it holds the map imports and types. Fence: `src/lib/studio/outsideKit/kitFiles.test.ts`.
2. The zip of the kit holds the new files. Fence: `tests/unit/test_studio_outside_kit.py`.
3. The gateway check of a folder takes `@cc/ui/maps` for an org with the fact. It refuses a map script from a URL. Fence: `tests/unit/test_studio_screen_imports.py`.
4. An outside folder with a `MapView` screen passes `npm run check` with the mock door. Fence: `src/lib/studio/outsideKit/screenCheck.test.ts` and `mockDoor.test.ts`.

**Risks.**

- The check routes then take the map imports for an org on the fact only. The check must read the fact of the session, as it reads `code_first_on` today.
- A coding agent can write a map that works in the mock door and fails on real tiles. The mock tile is blank, so the preview in Studio is the real check.

### Built (MAPS-4), 2026-12-21

MAPS-4 is built on the branch `maps-kit` (task 6252). It adds no flag and no migration. No test and no run called the route service.

- **What is built.** Done-when 1 to 4. The kit holds `types/maps.d.ts`, `mock/mapMock.ts` and the lane `cc.maps` in `types/cc.d.ts`. The example app is `examples/site-routes/`.
- **How a dark entry is gated.** `build-studio-kit.mjs` writes the two map imports to the key `dark_vendors` of `screen_imports.json`, with `dark: "maps"`. The key `vendors` holds only the open libraries, so a reader that does not ask the fact opens no map.
  - The two check routes pass `maps_on` of the session org to `screen_import_problems`. Off the flag, or off code first, each map import is refused.
  - The kit route stamps `kit.json` with `maps` and `mapsRoute` of the session org. `npm run check` and the mock door read the stamp. A missing fact reads as off.
  - Off the flag, `AGENTS.md`, `package.json` and the examples name no map.
  - Seven files are the same for each org, so they name maps with the flag off too. They are `types/maps.d.ts`, `types/cc.d.ts`, `mock/door.ts`, `mock/mapMock.ts`, `check/screen-compile.mjs`, `screen_imports.json` and `tsconfig.json`.
- **The caps and the key.** An outside app runs in the same frame as each Studio screen. So it uses the lane of MAPS-1a and MAPS-2, with the same caps, and it receives no key.
- **The door type.** The outside kit gets no `route` on `StudioDataDoor`. A screen calls `cc.maps.route`, and only the page around it asks `RouteDoor`. So the lane is the one path for a route.
- **The one map rule.** The text lives in `acb_common/studio_map_rules.py` as `STUDIO_MAP_RULES`, and `AGENTS.md` reads it. `_STUDIO_MAP_RULES` of Mira is the same object (MAPS-1b-iii, task 6432).
- **Place calls.** MAPS-3b added `cc.maps.place` to the lane type, to `mapMock.ts` and to the kit. MAPS-3c adds `reverse` and `nearby`.
- **"Load from GitHub" (D259).** No route of the gateway loads an app from GitHub yet. When it lands, it must use the same check with the maps fact.

---

## MAPS-5 — Google, with the key of the org (HIGH), task 6253

Gate: AGENT-SAFE for the build, dark behind `MAPS_GOOGLE_ORGS`. The flip is OWNER-GATE (`enforcement-flip`). Google bills the org for use past the free tier, so each flip for an org needs the owner (CLAUDE.md §3a rule 3).

- **The key.** An admin of the org puts the key in the Integrations card `google-maps`. The gateway reads it with `key_store.get("google-maps", organization_id)` (`packages/acb_llm/acb_llm/key_store.py`), in the tenant session. The key never goes to the browser, except as a Maps JavaScript key that the admin limits to the host of the app.
- **The rule of the terms.** A Google route or address shows only on a Google map. So a Google result never draws on our own map of `MapView`, and the code holds the two apart by type (`provider`).
- **Where a Google map can draw.** The chat card can load the Maps JavaScript API in the page. The CSP of the app sets only `frame-ancestors` (`next.config.ts`), so the page needs no CSP change for Google hosts. A screen frame cannot, because it has `connect-src 'none'`. Q-MAPS-2 asks how a screen gets Google.
- **Rule 6.** A Google lookup sends a place to Google. It is an exception to CRX rule 6, and the owner decides it with the flip of each org.
- **The card.** The description of the card changes from Places only to Routes, Geocoding, Places and Maps JavaScript.
- `tests/unit/test_connector_chat_reach.py` changes `google_maps` from `gap` to the tools that read the key.

**Done when (MAPS-5).**

1. With the flag off, or with no key, each call uses our own provider, and no Google host is called. Fence: `tests/unit/test_maps_google.py` (new).
2. A Google result carries `provider: "google"`, and `MapView` refuses to draw it on our own map. Fence: `test_maps_google.py` and `src/lib/maps` tests.
3. The key of one org never serves another org. Fence: R8 is not needed, because `key_store` reads in the tenant session. The fence is `test_maps_google.py` with two orgs.
4. `test_connector_chat_reach.py` records the new reach.

**Risks.**

- Google bills the org, and a loop in an app can spend money fast. The org cap of 2,000 lookups a day binds Google calls too.
- A mix of a Google result and our own map breaks the terms. The `provider` type and the refusal of done-when 2 hold them apart.
- A Maps JavaScript key goes to the browser. The admin limits it to the host of the app in the Google console. The card says so.

---

## MAPS-6 — our own server for routes and places (HIGH), task 6254

Gate: OWNER-GATE for the buy of the server (money), and `deploy` for its setup on the box. The adapter change is AGENT-SAFE.

Flag: none. The setting `MAPS_ROUTE_PROVIDER` picks the provider, and a change of it is an `enforcement-flip`.

- **What runs.** openrouteservice on the India extract of OpenStreetMap, so the adapter of MAPS-2 changes its base URL only. Nominatim or Photon serves addresses for MAPS-3.
- **Tiles.** Our own tiles are the street map file of 11c (Q-MAPS-0, answered). MAPS-6 builds no second copy.
- **Rung 1.** If the owner says no to Q-MAPS-4, MAPS-6 comes before MAPS-2 in rung 1.
- **Size.** About $50 to $100 a month (owner decision 3). Measure the memory that the build of the India graph needs before the buy.
- **The reach.** `outbound_guard.request_https` takes `https` on port 443 only, and refuses an address that is not public. So the server has a public HTTPS name and a key. A private path through the tailnet needs a change to the guard, and its own review.
- **The switch.** The setting `MAPS_ROUTE_PROVIDER` picks `ors-hosted` or `ors-own`. The same for places. A switch needs no code change.
- **The data.** A weekly job takes a fresh extract, and builds the graph again.

**Done when (MAPS-6).**

1. With `ors-own`, the route of MAPS-2 done-when 2 gives the same result shape, and `provider` says `own`. Fence: `test_maps_route.py`.
2. The server answers a route between two points in Bengaluru within 1 s. Fence: advisory, `tests/live/live_maps_route.py` against the server.
3. `docs/` holds the runbook of the server: setup, the weekly rebuild, the key and the restore. Fence: advisory.

**Risks.**

- The build of the India graph needs much memory. A box that is too small fails the weekly rebuild. Measure it before the buy.
- One server is one point of failure. When it does not answer, the routes fail with 502. With the yes of Q-MAPS-4, the setting can go back to the hosted service.
- Our own server is a new box to patch and to back up. The runbook names the owner of each task.

---

## The rungs (D211)

| Rung | Slices | Demo |
|---|---|---|
| 1 | CRX 11c, MAPS-1a, MAPS-1b and MAPS-2. MAPS-6 too, if Q-MAPS-4 is no | "Fibre route length": pick two points, see the route on the roads, save the road distance (above) |
| 2 | MAPS-3a, MAPS-3b, then MAPS-6 and MAPS-3c | Name a city or a PIN, see the point and the road distance. Then type an address, see the details and the places near it. Routes come from our own server |
| 3 | MAPS-4 | An app that a coding agent built outside Metorite shows a map and a route in Studio |
| 4 | MAPS-5 | An org with its own Google key gets a Google map and Google routes in the chat |

The demo task of each rung is not made yet. A route that a workflow fills on the server is a candidate for rung 2, as its own row.

## Open questions

| Id | Question | Recommendation | Answer |
|---|---|---|---|
| **Q-MAPS-0** | Which street map do the maps use? | **Our own street map**, the file of CRX 11c | ✅ **Answered 2026-12-12**: our own map, by the approval of `crm_complete.md` §18 (task 6236) |
| **Q-MAPS-1** | May the text of an address go to a hosted provider before MAPS-6? | **No.** Wait for our own server, so no address leaves Metorite | Open |
| **Q-MAPS-2** | How does a screen get a Google map, when the frame cannot load Google hosts? | **Google stays in the chat card and the pages of Metorite.** Screens keep our own map | Open |
| **Q-MAPS-3** | If the free route quota runs out before MAPS-6, do we pay for a plan or wait? | **An alarm at 80 percent of the quota first.** Then the owner decides with the measure | Open |
| **Q-MAPS-4** | May the coordinates of route points go to a hosted router (openrouteservice) before MAPS-6? It is an exception to CRX rule 6 | **Yes, for coordinates only,** with no address and no name, until MAPS-6 | ✅ **Answered 2026-12-12** (answer `1ea555df`): yes. Hosted openrouteservice (HeiGIT) until MAPS-6, the coordinates only. The owner gives the key later, through the secrets drop |

## Conflicts with other rows

- **D10, the Map block** (`ai_studio_rows/D10.md`). It plans pins for records with a `geo` field, with an OWNER-GATE for a paid tile key (STU-Q8). STU-Q8 is answered, and our own map needs no paid key. This row recommends that D10 draws through `MapView.tsx` and drops that gate. This change does not edit the D10 row.
- **§5.1 of `ai_studio.md`** said that the map needs a library and tiles. 11c and MAPS-1a give both.
- **`crm_complete.md` §18 (CRX rung 11).** This row takes its rules 5, 6 and 7, its place table (11a), and the API and done-when of 11c. Two lines of §18 change with this row. Rule 6 names the exception of Q-MAPS-4. 11c names the tile route of the gateway in place of range requests.
- **`test_connector_chat_reach.py`** marks `google_maps` as `gap`. MAPS-5 changes it.
- **O1, the public door.** A map on a public page is a non-goal here.
- **STU-FILE, "Which fence runs where".** It says that nothing runs `e2e/` in CI. pr-check runs the `ci` project of `playwright.config.ts` in Chromium. So the e2e specs of this row are fences in Chromium, and advisory in Firefox and WebKit.
- **L1c and L1e.** A saved route is a normal write. It takes the card of L1c, or the click write of L1e.

## Files (all slices)

- Gateway: `routes/maps.py` (new), `gateway/maps/` (new: `street_map.py`, `openrouteservice.py`, `line.py`, `places.py`), `gateway/maps/data/` (11c), `gateway/main.py`, `connections/api_egress.py` (it owns `spend_day` and `refund_day`, and MAPS-2 calls them with no change).
- Packages: `acb_common/maps_flag.py` (new), `acb_common/flag_registry.py`, `acb_common/studio_limits.py`, `acb_skills/map_tools.py` (new), `acb_skills/tool_packs.py`, `acb_skills/subagent_contract.py`, `acb_skills/whatsapp_ui.py`, `acb_skills/chat_parity.py`, and `uv.lock` (the PMTiles reader).
- Control plane:
  - 11c: `src/components/ui/MapView.tsx`, `src/lib/maps/`, `public/maps/`, `e2e/map-view.spec.ts`, `e2e/maps-browsers.config.ts` and `package.json`.
  - The files of MAPS-1a and MAPS-1b.
  - MAPS-2: `src/lib/maps/route.ts`, `src/lib/maps/format.ts`, `src/lib/studio/sampleDoor.ts` and `e2e/studio-map-route.spec.ts`.
  - MAPS-4: `src/lib/studio/outsideKit/`.
- Scripts: `scripts/maps/build_street_map.sh`, `scripts/maps/build_boundaries.py` and `workbench/control_plane/scripts/maps-styles.mjs` (11c).
- Tests: `tests/unit/test_maps_boundaries.py` (11c), and the fixture of the street map file (11c).
- Docs: `docs/flag_reload.md`, a runbook of the street map file (11c), and a runbook of the server (MAPS-6).
