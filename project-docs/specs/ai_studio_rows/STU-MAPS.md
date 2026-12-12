# STU-MAPS

Tier: HIGH

Gate: AGENT-SAFE for each build. Each flag flip is OWNER-GATE (`enforcement-flip`). The route key, an outside address provider and the server buy are OWNER-GATE

Verified against code at `651a1bb6c1` (`origin/main`), 2026-12-12. Task 6235. The spike is commit `7f1ecaa7cd` on the branch `stu-maps-spike`. The row was then checked against `crm_complete.md` §18 at `b29e18ae20` (CRX rung 11, task 6236), which merged on the same day.

**Status (2026-12-12): spec, not built.** No slice is built. Tasks 6249 to 6254 hold MAPS-1 to MAPS-6. The first rung is MAPS-1 and MAPS-2 together. `ai_studio.md` §12 records the answer to STU-Q8, and §14 holds one index line for this row and one for each slice.

## What

A member sees records on a real map, in a Studio app and in the chat. The member gets a road route between two or more points, with the road distance, the drive time and the turns. The app saves the route on a record, so the value stays after the screen closes. Later slices add place search, the outside kit, Google with the key of the org, and our own server.

**The interaction (rung 1).** A member opens a screen of an app that holds a map. The map shows the records as pins. The member clicks two points, and the map draws the route along the roads, with the road distance and the drive time. The member clicks Save, and the record stores the distance, the time and the line. In the chat, a member asks Mira for a map or a route, and a map card shows under her answer.

### What fails today

- No map library is in the product. `maplibre-gl` is not in `workbench/control_plane/package.json`.
- The screen frame cannot fetch. `FRAME_CSP` (`src/lib/theme/sandbox-frame.ts`) holds `default-src 'none'`, `img-src data: blob:` and `connect-src 'none'`, and no `worker-src`. One constant serves each kind of frame, the artifact and the screen.
- So a screen that loads OpenStreetMap tiles from a remote host shows no map. The app "Fibre route length" does this today (HathiLabs, app `c4e71830`, `screens/routes/RouteMap.tsx`).
- The gateway has no tile route, no route lookup and no place search.
- The Integrations card `google-maps` stores `GOOGLE_MAPS_API_KEY` (`routes/integrations.py`). No chat tool reads it, and `tests/unit/test_connector_chat_reach.py` marks `google_maps` as `gap`.
- A `geo` field exists. It holds `{lat, lng}` (`studio_fields._geo`).

## The owner decisions

All three are on task 6235.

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
- OpenFreeMap tiles to start. Our own copy of the tiles comes later (MAPS-6).
- Our own server for routes and place search costs about $50 to $100 a month. Its buy needs a separate yes from the owner (MAPS-6).
- `worker-src blob:` goes into screen frames only. The spike proved it (below).
- No charge to customers now. Each org has a cap of 2,000 lookups a day.
- Routes use a hosted open service until our own server is ready (MAPS-2, MAPS-6).
- The first rung is MAPS-1 and MAPS-2 together. A route result is a value that an app saves on a record, not only a line on the screen (update 2).

The CRM map plan of task 6236 sets our own street map, and it differs from "OpenFreeMap tiles to start". Q-MAPS-0 asks the owner which one holds (see "The CRM map plan" below).

### What the spike proved, and what it did not

The spike is `workbench/control_plane/e2e/maplibre-frame-spike.spec.ts`, with MapLibre 6.22.0. It builds a frame with the attributes of `CustomScreen` (`sandbox="allow-scripts"`, `allow=""`) and tries five CSP variants.

- **Proved.** With `FRAME_CSP` plus `worker-src blob:`, MapLibre draws in Chromium, Firefox and WebKit. The worker runs from a `blob:` URL with the suffix `#.cjs`. The parent gives the tile bytes to the frame through a custom protocol (`addProtocol`).
- **Proved.** With no `worker-src blob:`, the map fails in each browser.
- **Proved.** `connect-src 'none'` still holds. A fetch from the frame fails, and a fetch from a worker that the frame starts fails too.
- **Not proved.** The spike drew one raster PNG and two GeoJSON shapes, with `attributionControl: false`. OpenFreeMap serves vector tiles, three glyph stacks, a sprite and a raster layer to zoom 6, and it needs an attribution line. MAPS-1 proves each of them (MAPS-1 done-when 3).

### OpenFreeMap, measured on 2026-12-12

- The styles `liberty`, `positron` and `dark` under `https://tiles.openfreemap.org/styles/` name the same parts:
  - the vector source `openmaptiles`, from the TileJSON at `https://tiles.openfreemap.org/planet`. The TileJSON names a dated path, such as `planet/20261122_124456_pt/{z}/{x}/{y}.pbf`, for zoom 0 to 14.
  - the raster source `ne2_shaded`, PNG, for zoom 0 to 6.
  - the sprite `sprites/ofm_f384/ofm` and the glyphs `fonts/{fontstack}/{range}.pbf`.
  - three font stacks: `Noto Sans Regular`, `Noto Sans Bold` and `Noto Sans Italic`.
- One tile at zoom 14 was 2,479 bytes, of the type `application/vnd.mapbox-vector-tile`.
- The attribution names OpenMapTiles and OpenStreetMap.

## Google: why it is later, and separate

- The Google Maps Platform Service Terms, Routes 20.2 and Geocoding 6.2, forbid Google content with a map that is not a Google map. The words of the terms:

```text
in conjunction with a non-Google map
```

- So a Google route or address shows only on a Google map. The Maps JavaScript API loads from Google domains, and a screen frame has `connect-src 'none'`. So a Google map cannot run in a screen frame as it is.
- The free tiers in India are about 70,000 routes, 70,000 geocodes and 700,000 map loads a month. They are free on the key of each org, and Google bills the org past them.
- MAPS-5 holds this design and its open question (Q-MAPS-2).

## Scope

- **MAPS-1.** A map with pins in a Studio screen and in the chat. Tiles come from OpenFreeMap through the gateway.
- **MAPS-2.** A road route between two or more points, with the road distance, the drive time, the turns and the road names. The app saves the result on a record.
- **MAPS-3.** Location details: an address to a point, a point to an address, and places near a point.
- **MAPS-4.** The outside kit: an app that a coding agent builds outside Metorite uses the same map parts.
- **MAPS-5.** Google, with the key of the org.
- **MAPS-6.** Our own server for routes and place search. Our own tiles are the file of CRX 11c (Q-MAPS-0).

## Non-goals

- No paid tile key, and no charge to a customer (owner, decision 3).
- No Google content on an open map (the Google terms above).
- No map on the public door (O1, `ai_studio.md` §20). A public form or page draws no map in this row.
- No new field type in MAPS-1 to MAPS-3. A route saves into the field types that exist (MAPS-2 D7).
- No live position, no fleet tracking and no offline map.
- No route that a workflow computes on the server with no screen open. It is a candidate for rung 2, and it needs its own row.
- No SQL and no migration in MAPS-1 to MAPS-5. So no R8 suite runs, and no tenant table is added. Each counter and each cache is a prefixed Redis key (R5).
- No change to the artifact frame. It keeps `FRAME_CSP` byte for byte.

## The shape (all slices)

```text
screen frame (opaque, connect-src 'none')         chat page (not sandboxed)
  @cc/ui/maps: MapView                              components/maps/MapToolCard
    addProtocol("cc-map") -> cc.maps.tile             addProtocol("cc-map") -> fetch
    cc.maps.route -> the bridge                       tool events: show_map, map_route
          | postMessage                                       |
  parent page: screenDispatcher, the maps lane      same-origin fetch
          |                                                   |
  BFF: src/app/api/maps/[[...path]]/route.ts (same-origin check)
          |
  gateway: routes/maps.py -> gateway/maps/<provider>.py -> outbound_guard.request_https
           the org from the session, Redis through tenant_redis
```

**One map part (CRX §18 rule 5).** `src/components/ui/MapView.tsx` is the one file that imports MapLibre. CRX slice 11c (task 6242) makes it, and a rule in `src/lib/theme/conformance.test.ts` refuses each other import of the engine. This row uses that part and adds no second one:

- The chat card draws with it.
- The kit `@cc/ui/maps` is a build of the same file for the screen frame. The vendor build reads `maplibre-gl` from `node_modules`, so no source file imports the engine a second time.
- `workbench/control_plane/src/lib/maps/` holds the pure code of the part, and it imports no engine. It holds the styles, the grammar of a tile request, the line codec, and the format of a distance and a time.
- The first PR to land, CRX 11c or MAPS-1, makes `MapView.tsx`. The other one extends it.

## The CRM map plan (CRX rung 11)

`crm_complete.md` §18 merged on 2026-12-12 (`b29e18ae20`, task 6236), and the owner approved it in chat. Its rules bind each map of the product, so this row takes them:

- **Rule 5, one map part.** See "The shape" above.
- **Rule 7, the official outline of India.** Each map that shows India draws the DataMeet `india-composite` outline (CC0) on top. It hides the country lines of the base map, and credits DataMeet, Natural Earth and OpenStreetMap. The boundary files are static files of CRX 11c. In a screen frame they come through the lane, as the kind `boundary` (MAPS-1 D6).
- **Slice 11a, the place table.** CRX 11a ships a lookup table of the PIN codes of India and of the cities of the world in the gateway. MAPS-3 uses it first, so a PIN or a city becomes a point with no outside call.

One point conflicts, and the owner decides it (Q-MAPS-0):

- Task 6235 accepted OpenFreeMap tiles to start, and our own copy later.
- CRX rule 6 and slice 11c say that the street map comes from our own server. It is one Protomaps file built from OpenStreetMap.
- In both plans, each tile request of the browser goes to our own host only. With OpenFreeMap, the gateway then fetches the tile from the OpenFreeMap host. That host sees which tiles our server asks for, but no member and no org.

The recommendation is one street map for the product. Build MAPS-1 against the tile routes of the gateway. The gateway serves the file of CRX 11c when that file is on the box, and OpenFreeMap only until then. So MAPS-1 waits for no deploy, and the switch is one setting.

---

## MAPS-1 — a map with pins, in apps and in the chat (HIGH), task 6249

Gate: AGENT-SAFE. The build ships dark behind `MAPS_ORGS`. The flip of `MAPS_ORGS` is OWNER-GATE (`enforcement-flip`), after the owner preview (D145).

**The read (DESIGN_SYSTEM §9).** A map shows where records are. It draws pins on an open base map, and it adds no colour of its own.

**The interaction.** A member opens a screen with a `MapView`. The records show as pins on the open base map, and the map fits them. A click on a pin calls `onMarkerClick` with the id, and the screen opens that record. In the chat, the member asks Mira to show the sites on a map. Mira calls `show_map`, and a map card with the pins shows under her answer.

### Decisions

**D1. The flag.**

- `MAPS_ORGS` holds org ids or `*`. The default is empty, and a SIGHUP reload applies a change (`docs/flag_reload.md`).
- The field is `maps_orgs` in `acb_common/flag_registry.py`, at its sorted place.
- `acb_common/maps_flag.py` `maps_on(org)` is the one reader, in the shape of `chat_voice_flag.py`. A fault reads as off.
- The shell read (`routes/admin/me.py`) answers the fact `studio_maps`, and `READ_ONLY_ANSWER_KEYS` holds it. `shellPrefs.ts` reads it, and a missing field reads as off.
- `studio_maps` is true only when `MAPS_ORGS` and `STUDIO_CODE_FIRST_ORGS` both hold the org, as `studio_file_upload` is. The reason: `resolveImport` takes a curated library only with the code-first fact.
- The chat needs `MAPS_ORGS` only. The `maps` pack and the tile routes read `maps_on(org)`, and the chat page is not a Studio screen.
- The flags of the rung 1 demo for one org: `STUDIO_ORGS`, `STUDIO_CODE_FIRST_ORGS`, `MAPS_ORGS` and `MAPS_ROUTE_ORGS`. `STUDIO_SCREEN_CLICK_WRITES_ORGS` is optional. With it, a click on Save stores the route with no card (L1e).
- The org comes from the session, never from request input (R5).
- With the flag off, the frame CSP is `FRAME_CSP` and `cc.maps` is absent. The compile refuses the two map imports, and each maps route answers the one 404 body. The `maps` pack is hidden.

**D2. The CSP variant.**

- `sandbox-frame.ts` exports `SCREEN_MAP_CSP`, which is `FRAME_CSP` plus `; worker-src blob:` and nothing more.
- `buildSrcDoc` uses it only for the kind `screen`, and only when the caller passes the `studio_maps` fact. `CustomScreen.tsx` passes it through `SandboxedHtml`.
- The artifact frame, and a screen frame with the fact off, keep `FRAME_CSP`.
- A `blob:` worker takes the CSP of the frame that starts it. So `connect-src 'none'` binds the worker too. The spike measured this.

**D3. The libraries.**

- Add `maplibre-gl` 6.x to `package.json` at an exact version. The spike used 6.22.0.
- `maplibre-gl` joins `SCREEN_VENDOR_IMPORTS` (`src/lib/studio/screenCompile.ts`), with `needs: []`. Its vendor file holds the worker source and the CSS. On load, it calls `setWorkerUrl` with a `blob:` URL of the worker and the suffix `#.cjs`, as the spike did.
- `@cc/ui/maps` joins the list with `needs: ["maplibre-gl"]`. It is repo source, not an npm package. `src/lib/studio/kit/maps.tsx` exports the one part `src/components/ui/MapView.tsx` with the tile transport of the frame.
  - `ScreenVendor` gets an optional field `source: "kit"`. `scripts/build-screen-runtime.mjs` bundles a kit source from the repo.
  - `screenAssetBuild.test.ts` pins the sha256 of a kit source, in place of the pin from `package.json`.
- Both entries carry `dark: "maps"`. `resolveImport` refuses a dark entry with plain words when the fact is off.
- `scripts/build-studio-kit.mjs` leaves a dark entry out of `screen_imports.json`. So the outside kit does not change in MAPS-1, and MAPS-4 adds the entries.
- The gateway reads `screen_imports.json` in the import check of the two folder check routes (`gateway/studio/screen_imports.py`, `POST /studio/packages/{id}/tree/check` and `POST /studio/folder/check`). So until MAPS-4, those two routes refuse the map imports. Rung 1 does not use them. Mira checks a screen with `studio_check_screen`, which reads the compile of the browser, and a save runs no import check.
- The refusal words of `resolveImport` name only the libraries that the org may import. So an org off the fact reads the same words as the server port. Fence: `tests/unit/test_studio_screen_imports.py`.
- A kit part imports no vendor library (the note in `kit/charts.tsx`). So `MapView` lives in `@cc/ui/maps`, and never in `@cc/ui/blocks`.

**D4. The API of the one part, as the kit exports it.** CRX 11d adds its own props, such as bubbles, to the same part.

```ts
MapView({
  markers,        // { id: string; lat: number; lng: number; label?: string; tone?: Tone }[]
  routes?,        // { id: string; line: string | [number, number][]; tone?: Tone }[]
  fit?,           // "markers" (default) | "none" | { lat: number; lng: number; zoom: number }
  height?,        // px, default 360, from 160 to 960
  onMarkerClick?, // (id: string) => void
})
mapStyle(mode: "light" | "dark")   // the style that the map uses, for a screen that draws with maplibre-gl
decodeLine(line: string)           // an encoded polyline (precision 5) to [lng, lat] pairs
```

- A marker takes `lat` and `lng` from a `geo` field. A value out of range draws no pin and logs one line.
- A map holds at most 2,000 markers. Past 300, the pins cluster (a GeoJSON source with `cluster: true`).
- `routes` draws each line. In MAPS-1 a line comes from the screen. MAPS-2 adds the line of a route lookup.
- The base map follows the tile source of Q-MAPS-0, in light or dark by the mode of the frame. On OpenFreeMap, the styles are `positron` and `dark`.
- Each map that shows India draws the official outline on top, and hides the country lines of the base map (CRX rule 7).
- The pins and the lines take their colour from the `--cc-*` tokens of the frame (DESIGN_SYSTEM §5). A `tone` is a name, as in `kit/calendar.tsx`, and never a colour value.
- A label is text. The kit sets it with `setText`, never with `setHTML`.
- The attribution control is always on, in its compact form, with the text of the style.
- The zoom goes from 0 to 18. Past zoom 14, MapLibre draws the vector tiles of zoom 14 larger.

**D5. The styles.** The kit ships the styles.

- `src/lib/maps/styles/light.json` and `dark.json` are copies of the OpenFreeMap `positron` and `dark` styles.
- The script `scripts/maps-styles.mjs` (with `--check`) rewrites each URL to the `cc-map:` scheme. So the style itself needs no fetch.
- When the tile source changes (Q-MAPS-0), the styles change in this one place.

**D6. The tile lane on the bridge.**

- The SDK gets `cc.maps.tile(request)` only when the fact is on, through a marker in `SCREEN_SDK`, as `FILE_SDK` does. The kit calls it from its `cc-map` protocol. A screen may call it, under the same limits.
- A request is one of a closed set of kinds:
  - `tile`: the source `openmaptiles` (zoom 0 to 14) or `ne2` (zoom 0 to 6). `z`, `x` and `y` are integers, with `x` and `y` from 0 to `2^z - 1`.
  - `glyph`: one of the three font stacks, and a range `n*256` to `n*256 + 255`, with `n` from 0 to 255.
  - `sprite`: `ofm.json`, `ofm.png`, `ofm@2x.json` or `ofm@2x.png`.
  - `boundary`: `india-outline`, `india-states` or `countries`, the static files of CRX 11c.
- `screenDispatcher` (`src/app/build/apps/lib/ccBridge.ts`) serves the method `maps.tile`. Its `run` takes from the shared bucket (`tokenBucket`, 20 calls a second) before each method. So `run` branches to the lane before that take, and the lane never takes from the shared bucket.
- The lane has its own limits:
  - a bucket of 60 calls a second.
  - 6 calls in flight, and 64 that wait. The next call gets `runtime_busy`.
  - 3,000 calls for each mount. The next call gets `runtime_busy`.
  - 512 KiB for each answer. A larger answer gets `limit_exceeded`.
- The dispatcher checks each part of a request before any fetch. A bad part gets `door_refused`, and no fetch runs.
- The parent replies with the bytes by transfer, as `door.file` does.
- The parent keeps a memory cache of 32 MiB for each page, keyed by the request. The frames of one page share it.
- The numbers live in `SCREEN_CALL_LIMITS`. The answer cap `map_tile_bytes` also goes into `STUDIO_LIMITS.browser` (`src/lib/studio/limits.ts`) and its twin `acb_common/studio_limits.py`, because the gateway uses it too. The golden file is `tests/unit/golden/studio_code_errors.json`.

**D7. The BFF.** `src/app/api/maps/[[...path]]/route.ts` (new) takes the shape of the Studio proxy (`src/app/api/studio/[[...path]]/route.ts`).

- It takes GET for the kinds of D6. MAPS-2 adds one POST.
- A request with no `sameOrigin(req)` gets 403.
- A path part outside the closed set gets 404, and no gateway call runs.
- It sends the session to the gateway, and passes back `Content-Type` and `Cache-Control`.

**D8. The gateway.**

- The router is `apps/services/gateway/gateway/routes/maps.py` (new). The provider code is in `gateway/maps/` (new): `openfreemap.py` now, and one module for each later provider.
- The routes are `GET /maps/tiles/{source}/{z}/{x}/{y}`, `GET /maps/glyphs/{fontstack}/{range}`, `GET /maps/sprite/{name}` and `GET /maps/boundary/{name}`.
- The setting `MAPS_TILE_SOURCE` picks `openfreemap` or `own`. With `own`, the gateway reads each tile from the file of CRX 11c, and makes no outside call. The boundary files are always local.
- Each route reads the member through `get_current_user`, and the org from `user.organization_id`, as recent routes do. With `maps_on(org)` false, it answers the one 404 body.
- Each route parses each part to the closed set of D6, and then builds the outside URL from constants. No URL and no host comes from input.
- The TileJSON names a dated path. `openfreemap.py` reads the TileJSON at most once an hour, and keeps the path in process memory.
- Each outside call goes through `outbound_guard.request_https`, with `max_bytes=524288` and `total_s=10`. `gateway/maps/` joins the files that may pass a cap in `tests/unit/test_outbound_guard_cap.py`. The reason: a tile and a sprite are larger than the 64 KiB default.
- An answer holds the bytes, the content type of the kind and `Cache-Control: private, max-age=86400`. No tile goes into Redis.
- Each member has a cap of 1,200 tile calls a minute, through the one limiter `acb_common.door_limiter.take`, as L1e uses it. Its key has the tenant prefix. Past the cap, the answer is 429 `maps_busy`.
- A fault of the host gets 502 `maps_upstream`. A tile that the host does not have gets 404.

**D9. The chat.**

- The tool `show_map` lives in `packages/acb_skills/acb_skills/map_tools.py` (new). It joins a new pack `maps` in `tool_packs.py`, with a `when` line. `hidden_packs` hides the pack from an org off `MAPS_ORGS`, as it hides `crm-modules`.
- The arguments are `markers` (1 to 200, each with `lat`, `lng` and a `label` of at most 80 characters) and an optional `title`. The tool checks them and returns them. It makes no outside call.
- The tool declares its risk annotations (`acb_skills/tool_annotations.py`, root `AGENTS.md` harness rule 1): read only, not destructive, idempotent, and not open world.
- A golden trajectory in `evals/trajectories/` holds that Mira calls `show_map` to show sites on a map (harness rule 3). It is advisory, because pr-check does not run that folder.
- The pack holds 1 tool in MAPS-1, and MAPS-2 adds 1. `MAX_REQUEST_TOOLS` is 110, and the pack counts against it.
- The card is `src/components/maps/MapToolCard.tsx` (new). `MessageBubble.tsx` mounts it beside `StudioToolCards`. It draws its title row through `CollapsibleCardHeader`, and each control is the shared `Button`.
- The card draws with `src/components/ui/MapView.tsx`, which loads MapLibre on first use (CRX 11c). So the chat bundle does not grow. Its tiles come from `/api/maps/...` through `fetch`, with the same request grammar of `src/lib/maps/`.
- The chat page is not sandboxed. The CSP of the app sets only `frame-ancestors` (`next.config.ts`), so the card needs no CSP change.
- The registries:
  - `DISPLAY_TOOLS` in `subagent_contract.py`. Fence: `tests/unit/test_pack_guards.py`.
  - `WITHHELD_TOOLS` and the WhatsApp form in `whatsapp_ui.py`. WhatsApp gets the labels as a text list. Fence: `tests/unit/test_wac_channel_parity.py`.
  - `src/lib/chatPlacement.ts`, `src/lib/chatCardScroll.test.ts` and `src/lib/chatCardConformance.test.ts`.
  - `acb_skills/chat_parity.py`: an `APP_OF` row for the maps BFF, and an `EXEMPT` row of the kind `download` for each GET path. A tile is a picture stream. Fence: `tests/unit/test_chat_parity.py`.

**D10. Mira's rule.**

- `_STUDIO_MAP_RULES` in `tool_packs.py` is a dark block, as `_STUDIO_FILE_RULES` is. `pack_rules` adds it to the `studio-code` rules for an org that is also on `MAPS_ORGS`. It holds at most 80 words.
- `_STUDIO_CODE_FIRST_RULES` holds 1,314 of its 1,320 words. So no map word goes into it.
- The block says three things. Show places with `MapView` of `@cc/ui/maps`. Read `lat` and `lng` from a `geo` field. Never load a map script or a tile URL.
- `tests/unit/test_studio_code_tools.py` changes in three places:
  - `len(libs) == 12` becomes 14.
  - The libraries that the rules do not name become exactly `["maplibre-gl", "@cc/ui/maps"]`, as `FileField` and `FileView` are for the kit.
  - A new case holds that `_STUDIO_MAP_RULES` names `MapView`, `@cc/ui/maps` and each prop of D4. It also holds that an org off the flag reads no map word.

**D11. The preview pane.** Tiles work in the preview pane of the IDE too. A tile holds no data of the org, so the sample door may serve it.

### Done when

Each item names its fence (R7). MAPS-1 has no SQL, so no item is R8.

1. With the flag off, all of these hold:
   - the CSP of a screen frame is `FRAME_CSP`.
   - `cc.maps` is absent.
   - the compile refuses `maplibre-gl` and `@cc/ui/maps`.
   - each maps route answers the one 404 body.
   - the `maps` pack is hidden.
   Fence: `src/lib/studio/customScreenFrame.test.ts`, `ccBridge.test.ts`, `screenCompile.test.ts`, `tests/unit/test_maps_routes.py` (new), `tests/unit/test_maps_pack_dark.py` (new, in the shape of `test_crm_modules_pack_dark.py`) and `src/lib/shell/shellPrefs.test.ts`.
2. With the flag on, a screen frame has `FRAME_CSP` plus `; worker-src blob:` and nothing more. The artifact frame keeps `FRAME_CSP`. Fence: an exact pin of each string in `customScreenFrame.test.ts`, and `src/lib/studio/frameRuntime.test.ts`. Mutation: drop the check of the fact, and the case of a screen with the fact off turns red.
3. In a real Chromium, a screen with `MapView` draws a vector tile, a glyph label and a sprite icon. It also draws three markers, one route line and the attribution line. Each byte comes through `cc.maps.tile`. A fetch from the frame, and from a worker that screen code starts, fails. Fence: `e2e/studio-map-frame.spec.ts` (new), in the `ci` project of pr-check. It stubs `/api/maps/**` with real fixtures under `e2e/fixtures/maps/`: one `.pbf` tile, one glyph range and the sprite.
4. The test of item 3 passes in Firefox and WebKit too. Fence: advisory, because pr-check runs Chromium only. Run `npx playwright test -c e2e/maps-browsers.config.ts`, the config of the spike with a new name.
5. The lane holds its limits:
   - it never takes from the shared bucket.
   - past each limit it gives `runtime_busy` or `limit_exceeded`.
   - a bad kind, source, zoom, `x`, `y`, font stack, range or sprite name gets `door_refused`, and no fetch runs.
   Fence: `ccBridge.test.ts`.
6. The gateway serves the closed set only. It builds each URL from constants, and refuses an answer past 512 KiB. A member past the cap gets 429 `maps_busy`. Fence: `test_maps_routes.py`, `test_outbound_guard_cap.py` and `tests/unit/test_tenant_redis.py` (the key of the limiter has the prefix).
7. The BFF refuses a request from another site with 403. A part outside the closed set gets 404, and no gateway call runs. Fence: `src/app/api/maps/[[...path]]/route.test.ts` (new).
8. `show_map` checks and returns its markers, and it declares its annotations. The chat card draws the markers, and each registry of D9 names the tool. Fence: `tests/unit/test_map_tools.py` (new), `test_pack_guards.py`, `test_wac_channel_parity.py`, `chatCardConformance.test.ts`, `chatCardScroll.test.ts` and `test_chat_parity.py`. The new pack also passes `tests/unit/test_tool_packs_registry.py` (one tool, one pack) and `tests/unit/test_exact_tool_count.py` (the count of the pack cap).
9. Mira's rule holds D10. Fence: `test_studio_code_tools.py`.
10. `flag_registry.py` and `docs/flag_reload.md` list `MAPS_ORGS`, and the shell read answers `studio_maps`. Fence: `tests/unit/test_flag_registry.py`, `tests/unit/test_flag_reload.py` and `tests/unit/test_auth_me_shell.py`.
11. The vendor file of `maplibre-gl` has the version of `package.json`. The sha256 pin of `@cc/ui/maps` holds, and the outside kit does not change. Fence: `screenAssetBuild.test.ts` and `src/lib/studio/outsideKit/kitFiles.test.ts`.
12. The limits match their twins and the golden file. Fence: `tests/unit/test_studio_code_error_codes.py` and `src/lib/studio/codeErrors.test.ts`.
13. The styles equal a fresh rewrite of the OpenFreeMap styles, and hold no `https:` URL. Fence: `src/lib/maps/styles.test.ts` (new).
14. A map that shows India draws the DataMeet outline on top, and no country line of the base map shows. No source file other than `MapView.tsx` imports MapLibre. Fence: a pixel probe in `e2e/studio-map-frame.spec.ts`, and the rule of CRX 11c in `src/lib/theme/conformance.test.ts`.
15. The UI gate of DESIGN_SYSTEM §11 passes, with four captures: light, dark, compact density and a changed accent. One capture is at 390 px, and the PR holds a `Visual review:` line. The pins and the line follow the accent. Fence: advisory (the UI gate).

### Risks

- **The vector path is not proved (the top risk).** Build done-when 3 first. If MapLibre cannot draw a vector tile or a glyph through the lane, stop and report. OpenFreeMap has no raster tiles at street zoom.
- **WebGL in CI.** The `ci` project of `playwright.config.ts` does not have the SwiftShader arguments that the spike needed. The new spec sets them with `test.use({ launchOptions })` and keeps `PLAYWRIGHT_EXECUTABLE_PATH`.
- **Weight.** `maplibre-gl.mjs` is 1,130,566 bytes (250,932 with brotli), and its worker is 524,620 bytes (125,031 with brotli). Only a screen that imports a map loads them, and the chat card loads them on demand.
- **Tile speed.** Each tile is one gateway call, and the guard looks up the host each time. Measure the 95th percentile on the local stack. The memory cache and the browser cache serve each tile again.
- **The host.** OpenFreeMap is free and has no service level. A fault shows an empty base map, and the pins still draw. MAPS-6 adds our own copy.
- **The dated path.** The tile path changes when OpenFreeMap rebuilds the planet. The adapter reads it again each hour.
- **Two plans build one part.** CRX 11c and MAPS-1 both need `MapView.tsx`. The first PR makes it, and the reviewer of the second refuses a second importer of the engine.
- **Two tile schemas.** A Protomaps file and OpenFreeMap use different layer names. So a switch of the source also switches the style, in `src/lib/maps/styles/` only.

### Files

- `workbench/control_plane/src/lib/theme/sandbox-frame.ts`, `src/components/SandboxedHtml.tsx` and `src/components/studio/CustomScreen.tsx`: D2.
- `workbench/control_plane/package.json`, `src/lib/studio/screenCompile.ts`, `scripts/build-screen-runtime.mjs` and `scripts/build-studio-kit.mjs`: D3.
- `src/components/ui/MapView.tsx` (new or extended, with CRX 11c), `src/lib/studio/kit/maps.tsx` (new), `src/lib/maps/` (new) and `scripts/maps-styles.mjs` (new): D4 and D5.
- `src/app/build/apps/lib/ccBridge.ts`, `src/lib/studio/limits.ts`, `packages/acb_common/acb_common/studio_limits.py` and the golden file: D6.
- `src/app/api/maps/[[...path]]/route.ts` (new): D7.
- `apps/services/gateway/gateway/routes/maps.py` (new), `gateway/maps/` (new) and `gateway/main.py`: D8.
- `packages/acb_common/acb_common/maps_flag.py` (new), `flag_registry.py`, `routes/admin/me.py`, `src/lib/shell/shellPrefs.ts` and `docs/flag_reload.md`: D1.
- `packages/acb_skills/acb_skills/map_tools.py` (new), `tool_packs.py`, `subagent_contract.py`, `whatsapp_ui.py`, `chat_parity.py`, `src/components/maps/MapToolCard.tsx` (new), `src/components/MessageBubble.tsx` and `src/lib/chatPlacement.ts`: D9 and D10.
- `e2e/studio-map-frame.spec.ts` (new), `e2e/fixtures/maps/` (new) and `e2e/maps-browsers.config.ts` (new).

### Verify

```bash
timeout 900 uv run pytest -q tests/unit/test_maps_routes.py tests/unit/test_map_tools.py tests/unit/test_outbound_guard_cap.py tests/unit/test_tenant_redis.py tests/unit/test_flag_registry.py tests/unit/test_flag_reload.py tests/unit/test_auth_me_shell.py tests/unit/test_pack_guards.py tests/unit/test_wac_channel_parity.py tests/unit/test_chat_parity.py tests/unit/test_maps_pack_dark.py tests/unit/test_tool_packs_registry.py tests/unit/test_exact_tool_count.py tests/unit/test_studio_code_tools.py tests/unit/test_studio_code_error_codes.py tests/unit/test_studio_screen_imports.py
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/maps src/lib/studio/customScreenFrame.test.ts src/lib/studio/frameRuntime.test.ts src/lib/studio/screenCompile.test.ts src/lib/studio/screenAssetBuild.test.ts src/lib/studio/outsideKit/kitFiles.test.ts src/lib/studio/codeErrors.test.ts src/app/build/apps/lib/ccBridge.test.ts src/lib/shell/shellPrefs.test.ts src/lib/chatCardConformance.test.ts src/lib/chatCardScroll.test.ts "src/app/api/maps/[[...path]]/route.test.ts"
cd workbench/control_plane && npx playwright test e2e/studio-map-frame.spec.ts --project=ci && npx playwright test -c e2e/maps-browsers.config.ts
cd workbench/control_plane && node scripts/build-studio-kit.mjs --check && node scripts/maps-styles.mjs --check
python3 scripts/ai_studio_rows.py check
```

Then run `bash scripts/dev_up.sh`, put the org on `MAPS_ORGS` in the local flags, and open a screen with a `MapView`. Check each state: no records, one record, 300 or more records, light and dark.

---

## MAPS-2 — a road route with distance, time and turns, saved on a record (HIGH), task 6250

Gate: AGENT-SAFE for the build, dark behind `MAPS_ROUTE_ORGS`. Three acts are OWNER-GATE:

- the account at openrouteservice and its key. The owner makes the account, and puts the key in the drop folder (`docs/secrets_drop.md`). It is a third party (CLAUDE.md §3a rule 3).
- the write of the key into the `.env` of the box (`env-write`).
- the flip of `MAPS_ROUTE_ORGS` (`enforcement-flip`).

**The read.** A route is a value of a record: a road distance, a drive time and a line. The map draws it, and the record keeps it.

**The interaction.** A member clicks a first point and a second point on the map. The map draws the route along the roads, and a summary shows the road distance and the drive time. The member clicks Save, and the record stores the numbers and the line. In the chat, the member asks how far it is by road between two points. Mira calls `map_route`, and a map card shows the route and its numbers.

### Decisions

**D1. The flag.** `MAPS_ROUTE_ORGS` has the grammar of `MAPS_ORGS`, and a route also needs `MAPS_ORGS`. The reader is `maps_flag.route_on(org)`, and the shell fact is `studio_maps_route`. The key is a separate act, so the routes have their own flag.

**D2. The provider: openrouteservice, hosted.**

- HeiGIT runs openrouteservice on open data (OpenStreetMap). The adapter is `gateway/maps/openrouteservice.py`. It calls the directions API with the profile `driving-car`.
- Coordinates leave Metorite to HeiGIT. No address, no record text and no name leaves.
- The key is the setting `MAPS_ORS_API_KEY`, through `scripts/secrets.sh`. It is never in the repo, never in the browser and never in a log.
- The owner brief gives about 2,000 directions a day for the free plan of one key. Read the current limits of the plan at build time, and write them here.
- MAPS-6 replaces the hosted service with our own server. The adapter then changes its base URL only, if MAPS-6 runs openrouteservice.

**D3. The request.**

- `points`: 2 to 25 points, each `{lat, lng}` in range. The two-point route is the must-have. Stops between them are allowed.
- `profile`: `car` only in MAPS-2.
- A route longer than the limit of the provider gets 422 `route_too_long`. Read the limit at build time.
- A point that is not near a road gets 422 `no_route`, with plain words.

**D4. The result.** The gateway gives one plain object, the same for the screen and the chat:

```ts
{
  distance_m: number;    // whole metres, along the roads
  duration_s: number;    // whole seconds
  line: string;          // encoded polyline, precision 5, at most 16,000 characters
  bbox: [number, number, number, number];               // west, south, east, north
  legs: { distance_m: number; duration_s: number }[];   // one for each pair of points
  steps: { text: string; road: string; distance_m: number; duration_s: number }[]; // at most 200
  provider: "openrouteservice" | "sample";
  at: string;            // the time of the lookup, ISO 8601, UTC
  attribution: string;
}
```

The gateway makes the line simpler (Douglas-Peucker) until it fits in 16,000 characters. So the line fits a `longText` field.

**D5. The gateway.**

- The route is `POST /maps/route`. It reads the org from the session, and answers the one 404 body when the flag is off.
- The cache is a key `maps-route:<sha256>` through `tenant_redis`, for 24 hours. The hash covers the profile and each point at 6 decimals.
- The cap is 2,000 lookups a day for each org (owner). Only a call that reaches the provider counts. A cache hit costs nothing. The counter is `api_egress.spend_day`, with the namespace `maps`, the counter `lookups` and the code `maps_daily_cap`. It adds no second counter.
- Past the cap, the answer is 429 `maps_daily_cap` with `Retry-After`. A Redis fault gets 503, so the route fails closed.
- The outside call goes through `outbound_guard.request_https`, with a cap of 2 MiB and 15 s. It sends the key in a header.
- A 429 of the provider gets 429 `maps_provider_busy`. A 5xx of the provider gets 502 `maps_upstream`.
- The audit holds the org, the member, the number of points and the result code. It holds no coordinate.

**D6. The bridge and the BFF.**

- The SDK gets `cc.maps.route({points, profile})` when the route fact is on. The parent serves `maps.route`, and it takes from the shared bucket as `door.read` does.
- One route runs at a time for each frame, and 100 run for each mount. The next call gets `runtime_busy`.
- The BFF adds `POST /api/maps/route`, with the same-origin check.
- In the preview pane, the sample door answers a straight line between the points, with `provider: "sample"`. The preview spends no lookup, as STU-RUN refuses an outside call in the preview.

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

- `MapView` gets `onMapClick?: (point: {lat: number; lng: number}) => void`, for a screen that picks points.
- `useRoute(points)` calls `cc.maps.route` and gives `{result, error, busy}`.
- `RouteSummary({result})` shows the distance, the time and the attribution.
- `formatDistance(m)` and `formatDuration(s)` use the number format of the kit (`chartTheme`, Indian by default).
- Each step text and each road name comes from outside data. The kit draws it as text.

**D9. The chat.**

- The tool `map_route` joins the `maps` pack, hidden off `MAPS_ROUTE_ORGS`. Its arguments are the points of D3. MAPS-3 adds a place name for each point.
- The model gets the numbers, at most 20 steps and a line of at most 2,000 characters. The card draws the same line.
- To save a route from the chat, Mira calls the Studio record write tools that exist, with their cards.
- `chat_parity.py` gets a `COVERED` row: `POST /api/maps/route` is `map_route`.
- A road name is outside text. The tool result marks the steps as data, in the envelope that the chat uses for outside content.

**D10. Mira's rule.** `_STUDIO_MAP_RULES` adds the route and the save shape of D7, within its cap. The rule says to save a route into a `number`, a `duration` and a `longText` field.

### Done when

1. With the route flag off, `cc.maps.route` is absent, `POST /maps/route` answers the one 404 body, and `map_route` is hidden. Fence: `ccBridge.test.ts`, `tests/unit/test_maps_route.py` (new) and `test_maps_pack_dark.py`.
2. A route between two points gives the result of D4. A route with three stops gives two legs. Fence: `test_maps_route.py`, on a fake of `request_https` with recorded openrouteservice answers.
3. The line of a long route fits in 16,000 characters. It decodes to points within 50 m of the route of the provider. Fence: `test_maps_route.py`.
4. The second call of a route hits the cache and does not count. Call 2,001 of a day gets 429 `maps_daily_cap`, and the count goes back. A Redis fault gets 503. Fence: `test_maps_route.py` and `test_tenant_redis.py`.
5. No coordinate goes into a log or an audit row. The key goes into no answer and no log. Fence: `test_maps_route.py` (a case reads the captured log).
6. A screen picks two points, gets a route, and saves `length_m`, `drive_s` and `route_line` through the card of L1c. After a reload, the record shows them. Fence: `e2e/studio-map-route.spec.ts` (new), in the `ci` project, with `/api/maps/route` and the door stubbed.
7. The preview gives a straight sample route and calls no provider. Fence: `src/lib/studio/sampleDoor.test.ts` (new).
8. `map_route` gives the numbers, at most 20 steps and a short line, and the card draws the route. The tool declares read only, idempotent and open world. A golden trajectory holds the route question (advisory). Fence: `test_map_tools.py`, `test_chat_parity.py` and `chatCardConformance.test.ts`.
9. The rule names the route and the save shape. Fence: `test_studio_code_tools.py`.
10. A live call to openrouteservice with the real key gives a route between two points in Bengaluru. Fence: advisory. The verifier runs `tests/live/live_maps_route.py` (new) by hand, after the owner gives the key.

### Risks

- **One key for all orgs.** The free quota of the key serves every org. One org can use it all before its own cap. The cache helps. MAPS-6 removes the limit, or a paid plan does (Q-MAPS-3).
- **Coordinates leave Metorite.** The owner accepted a hosted open service until our own server is ready. The privacy notice names openrouteservice as a processor before the flip.
- **Roads in India.** OpenStreetMap roads can be thin in rural areas. The owner checks the demo route against a known length.
- **Outside text.** A road name in OpenStreetMap is text that anyone can edit. The kit draws it as text, and the model reads it as data.

### Verify

```bash
timeout 900 uv run pytest -q tests/unit/test_maps_route.py tests/unit/test_maps_routes.py tests/unit/test_map_tools.py tests/unit/test_tenant_redis.py tests/unit/test_outbound_guard_cap.py tests/unit/test_chat_parity.py tests/unit/test_maps_pack_dark.py tests/unit/test_studio_code_tools.py
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/maps src/app/build/apps/lib/ccBridge.test.ts src/lib/studio/sampleDoor.test.ts "src/app/api/maps/[[...path]]/route.test.ts" src/lib/chatCardConformance.test.ts
cd workbench/control_plane && npx playwright test e2e/studio-map-route.spec.ts --project=ci
```

### Rung 1 demo (MAPS-1 and MAPS-2)

Before the demo, the screen `screens/routes/RouteMap.tsx` of the app "Fibre route length" (HathiLabs, app `c4e71830`) moves to `MapView` and `useRoute`. The owner, or Mira in the session of the owner, makes that change in a draft, and the owner publishes it. It is app content of the HathiLabs org, not repo code, so no slice owns it. The demo task holds it.

In the demo, the owner opens the app. The owner picks two points, sees the route along the roads with its road distance and drive time, and clicks Save. After a reload, the record shows the saved distance. In the chat, the owner asks for the road distance between the same two points, and gets the same number. The rung ends only when both slices are live.

---

## MAPS-3 — location details: an address, a point, and places near it (HIGH), task 6251

Gate: AGENT-SAFE for the build, dark behind `MAPS_PLACE_ORGS`. A hosted address provider is OWNER-GATE, because the text of an address leaves Metorite (Q-MAPS-1). The flip is OWNER-GATE (`enforcement-flip`).

**The interaction.** A member types an address in a screen or in the chat. The map moves to the point, and shows the address, the area and the places near it. A click on the map shows the address of that point.

- **Calls.** `cc.maps.place({q})` gives up to 5 matches. `cc.maps.reverse({lat, lng})` gives one address. `cc.maps.nearby({lat, lng, kind, radius_m})` gives up to 50 places of one kind, within 5 km. The tools are `map_place`, `map_reverse` and `map_nearby`.
- **The result.** Each match holds `{lat, lng, label, road, area, city, state, postcode, country, kind, provider, at}`. An app saves the point into a `geo` field and the words into `text` fields, through the door write.
- **The PIN and city table first.** For a PIN code or a city name, the gateway uses the table of CRX 11a, with no outside call.
- **The provider.** For a full address, the gateway calls one adapter seam, `gateway/maps/places.py`. The build and the tests use a fake with recorded answers. The real provider is our own server of MAPS-6 (Nominatim or Photon for addresses, and an index of places from OpenStreetMap). A hosted provider before MAPS-6 needs the owner (Q-MAPS-1).
- **The cap.** Each lookup counts in the same 2,000 a day of the org as a route (owner).
- **The order.** The build may land before MAPS-6. The flip waits for MAPS-6, or for an owner yes to a hosted provider.

**Done when.**

1. Off the flag, the calls are absent, and the routes and tools are hidden. Fence: `ccBridge.test.ts`, `tests/unit/test_maps_place.py` (new) and `test_maps_pack_dark.py`.
2. Each call gives the shape above, from the fake. A query of more than 200 characters, or a radius past 5 km, is refused. Fence: `test_maps_place.py`.
3. A lookup counts in the cap of the org, and a cache hit does not. No address text goes into a log. Fence: `test_maps_place.py`.
4. A screen finds an address and saves its point and its words on a record. Fence: `e2e/studio-map-place.spec.ts` (new).
5. The chat tools pass the parity and the card rules. Fence: `test_chat_parity.py`, `test_map_tools.py` and `chatCardConformance.test.ts`.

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

**Done when.**

1. The committed kit equals a fresh build, and it holds the map imports and types. Fence: `src/lib/studio/outsideKit/kitFiles.test.ts`.
2. The zip of the kit holds the new files. Fence: `tests/unit/test_studio_outside_kit.py`.
3. The gateway check of a folder takes `@cc/ui/maps` for an org with the fact. It refuses a map script from a URL. Fence: `tests/unit/test_studio_screen_imports.py`.
4. An outside folder with a `MapView` screen passes `npm run check` with the mock door. Fence: `src/lib/studio/outsideKit/screenCheck.test.ts` and `mockDoor.test.ts`.

**Risks.**

- The check routes then take the map imports for an org on the fact only. The check must read the fact of the session, as it reads `code_first_on` today.
- A coding agent can write a map that works in the mock door and fails on real tiles. The mock tile is blank, so the preview in Studio is the real check.

---

## MAPS-5 — Google, with the key of the org (HIGH), task 6253

Gate: AGENT-SAFE for the build, dark behind `MAPS_GOOGLE_ORGS`. The flip is OWNER-GATE (`enforcement-flip`). Google bills the org for use past the free tier, so each flip for an org needs the owner (CLAUDE.md §3a rule 3).

- **The key.** An admin of the org puts the key in the Integrations card `google-maps`. The gateway reads it with `key_store.get("google-maps", organization_id)` (`packages/acb_llm/acb_llm/key_store.py`), in the tenant session. The key never goes to the browser, except as a Maps JavaScript key that the admin limits to the host of the app.
- **The rule of the terms.** A Google route or address shows only on a Google map. So a Google result never draws on the open map of `MapView`, and the code holds the two apart by type (`provider`).
- **Where a Google map can draw.** The chat card can load the Maps JavaScript API in the page. The CSP of the app sets only `frame-ancestors` (`next.config.ts`), so the page needs no CSP change for Google hosts. A screen frame cannot, because it has `connect-src 'none'`. Q-MAPS-2 asks how a screen gets Google.
- **The card.** The description of the card changes from Places only to Routes, Geocoding, Places and Maps JavaScript.
- `tests/unit/test_connector_chat_reach.py` changes `google_maps` from `gap` to the tools that read the key.

**Done when.**

1. With the flag off, or with no key, each call uses the open provider, and no Google host is called. Fence: `tests/unit/test_maps_google.py` (new).
2. A Google result carries `provider: "google"`, and `MapView` refuses to draw it on the open map. Fence: `test_maps_google.py` and `src/lib/maps` tests.
3. The key of one org never serves another org. Fence: R8 is not needed, because `key_store` reads in the tenant session. The fence is `test_maps_google.py` with two orgs.
4. `test_connector_chat_reach.py` records the new reach.

**Risks.**

- Google bills the org, and a loop in an app can spend money fast. The org cap of 2,000 lookups a day binds Google calls too.
- A mix of a Google result and an open map breaks the terms. The `provider` type and the refusal of done-when 2 hold them apart.
- A Maps JavaScript key goes to the browser. The admin limits it to the host of the app in the Google console. The card says so.

---

## MAPS-6 — our own server for routes and places (HIGH), task 6254

Gate: OWNER-GATE for the buy of the server (money), and `deploy` for its setup on the box. The adapter change is AGENT-SAFE.

Flag: none. The setting `MAPS_ROUTE_PROVIDER` picks the provider, and a change of it is an `enforcement-flip`.

- **What runs.** openrouteservice on the India extract of OpenStreetMap, so the adapter of MAPS-2 changes its base URL only. Nominatim or Photon serves addresses for MAPS-3.
- **Tiles.** Our own copy of the tiles is the file of CRX 11c (Q-MAPS-0). MAPS-6 builds no second copy.
- **Size.** About $50 to $100 a month (owner decision 3). Measure the memory that the build of the India graph needs before the buy.
- **The reach.** `outbound_guard.request_https` takes `https` on port 443 only, and refuses an address that is not public. So the server has a public HTTPS name and a key. A private path through the tailnet needs a change to the guard, and its own review.
- **The switch.** The setting `MAPS_ROUTE_PROVIDER` picks `ors-hosted` or `ors-own`. The same for places. A switch needs no code change.
- **The data.** A weekly job takes a fresh extract, and builds the graph again.

**Done when.**

1. With `ors-own`, the route of MAPS-2 done-when 2 gives the same result shape, and `provider` says so. Fence: `test_maps_route.py`.
2. The server answers a route between two points in Bengaluru within 1 s. Fence: advisory, `tests/live/live_maps_route.py` against the server.
3. `docs/` holds the runbook of the server: setup, the weekly rebuild, the key and the restore. Fence: advisory.

**Risks.**

- The build of the India graph needs much memory. A box that is too small fails the weekly rebuild. Measure it before the buy.
- One server is one point of failure. When it does not answer, the routes fail with 502, and the setting can go back to the hosted service.
- Our own server is a new box to patch and to back up. The runbook names the owner of each task.

---

## The rungs (D211)

| Rung | Slices | Demo |
|---|---|---|
| 1 | MAPS-1 and MAPS-2 | "Fibre route length": pick two points, see the route on the roads, save the road distance (above) |
| 2 | MAPS-6, then MAPS-3 | Type an address, see the point, the details and the places near it. Routes come from our own server |
| 3 | MAPS-4 | An app that a coding agent built outside Metorite shows a map and a route in Studio |
| 4 | MAPS-5 | An org with its own Google key gets a Google map and Google routes in the chat |

The demo task of each rung is not made yet. A route that a workflow fills on the server is a candidate for rung 2, as its own row.

## Open questions

| Id | Question | Recommendation | Answer |
|---|---|---|---|
| **Q-MAPS-0** | Task 6235 accepted OpenFreeMap tiles to start. CRX rung 11 (task 6236) sets our own street map. Which holds? | **One street map for the product.** The gateway serves the file of CRX 11c when it is on the box, and OpenFreeMap until then | Open |
| **Q-MAPS-1** | May the text of an address go to a hosted provider before MAPS-6? | **No.** Wait for our own server, so no address leaves Metorite | Open |
| **Q-MAPS-2** | How does a screen get a Google map, when the frame cannot load Google hosts? | **Google stays in the chat card and the pages of Metorite.** Screens keep the open map | Open |
| **Q-MAPS-3** | If the free route quota runs out before MAPS-6, do we pay for a plan or wait? | **An alarm at 80 percent of the quota first.** Then the owner decides with the measure | Open |

## Conflicts with other rows

- **D10, the Map block** (`ai_studio_rows/D10.md`). It plans pins for records with a `geo` field, with an OWNER-GATE for a paid tile key (STU-Q8). STU-Q8 is answered, and the open map needs no paid key. This row recommends that D10 draws through the `MapView` of MAPS-1 and drops that gate. This change does not edit the D10 row.
- **§5.1 of `ai_studio.md`** said that the map needs a library and tiles. MAPS-1 gives both.
- **`crm_complete.md` §18 (CRX rung 11).** This row takes its rules 5 and 7 and its place table (11a). The street map source conflicts with decision 3 of this row. Q-MAPS-0 holds it. The first PR of CRX 11c or MAPS-1 makes `MapView.tsx`.
- **`test_connector_chat_reach.py`** marks `google_maps` as `gap`. MAPS-5 changes it.
- **O1, the public door.** A map on a public page is a non-goal here.
- **STU-FILE, "Which fence runs where".** It says that nothing runs `e2e/` in CI. pr-check runs the `ci` project of `playwright.config.ts` in Chromium. So the e2e specs of this row are fences in Chromium, and advisory in Firefox and WebKit.
- **L1c and L1e.** A saved route is a normal write. It takes the card of L1c, or the click write of L1e.

## Files (all slices)

- Gateway: `routes/maps.py` (new), `gateway/maps/` (new), `gateway/main.py`, `connections/api_egress.py` (it owns `spend_day`, and MAPS-2 calls it with no change).
- Packages: `acb_common/maps_flag.py` (new), `acb_common/flag_registry.py`, `acb_common/studio_limits.py`, `acb_skills/map_tools.py` (new), `acb_skills/tool_packs.py`, `acb_skills/subagent_contract.py`, `acb_skills/whatsapp_ui.py`, `acb_skills/chat_parity.py`.
- Control plane: the files of MAPS-1, plus `src/lib/studio/sampleDoor.ts` (MAPS-2) and `src/lib/studio/outsideKit/` (MAPS-4).
- Docs: `docs/flag_reload.md`, and a runbook under `docs/` for MAPS-6.
