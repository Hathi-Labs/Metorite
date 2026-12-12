# The street map file — runbook

Our own street map is one PMTiles file. Each map of the product draws it (STU-MAPS 11c, task
6242, CRX §18 rule 6). No browser calls another host for a tile. The gateway reads the file and
serves each tile at `/maps/tiles/{z}/{x}/{y}` (MAPS-1a D6).

## What the file holds

| Part | Zoom | Source |
|---|---|---|
| The world | 0 to 6 | The daily Protomaps build of OpenStreetMap (ODbL) |
| India, inside the DataMeet outline, with one tile of margin at zoom 10 | 0 to 15 | The same build |

Measured on the build of 2026-12-12 (`--dry-run`): 4,743,320 tiles and 4,016,832,839 bytes
(about 4.0 GB). Zoom 15 is 2.0 GB of it.

The map part credits DataMeet, Natural Earth and OpenStreetMap on each map, always.

## Build it

The build reads the Protomaps build with HTTP range requests. It never downloads the whole
build (about 140 GB). It takes only a 206 answer with the exact range, so a host that ignores the
range stops the run. It checks the size of the build against the list of Protomaps, and it stops
when the size or the ETag changes during the run. It needs `npm install` in
`workbench/control_plane`.

```bash
bash scripts/maps/build_street_map.sh full --dry-run              # the sizes only
bash scripts/maps/build_street_map.sh full /path/street_map.pmtiles
bash scripts/maps/build_street_map.sh local /path/street_map_local.pmtiles   # about 13 MB
bash scripts/maps/build_street_map.sh fixture                     # the test fixture, 8 tiles
```

The last line of a build prints the size and the sha256. Keep them: they are the deploy evidence.

`--build 20261212` names another daily build. `https://build-metadata.protomaps.dev/builds.json`
lists them. A new build can move a layer, so run `node scripts/maps-styles.mjs --check` and
`npx vitest run src/lib/maps` after you change it.

## Put it on the box

This step needs the grant `deploy-write` (`.claude/OWNER_GRANTS.md`). The target is
`/opt/acb/data/maps/street_map.pmtiles`. That folder is outside the checkout of the box
(`/opt/acb/app`, the `WorkingDirectory` of `acb-gateway.service`), so a deploy never touches it.
`scripts/vps_apply.sh` runs `npm ci` in `/opt/acb/app/workbench/control_plane` with the dev
dependencies, so `node` and the `pmtiles` package are there.

1. Check the disk. The file needs 4.1 GB, and the copy needs the same again while it moves.

   ```bash
   ssh metorite 'df -h /opt/acb/data'
   ```

2. Build the file on the box, so 4 GB does not cross the network twice.

   ```bash
   ssh metorite 'mkdir -p /opt/acb/data/maps && cd /opt/acb/app/workbench/control_plane && \
     node scripts/maps-street-map.mjs --preset full --out /opt/acb/data/maps/street_map.pmtiles'
   ```

   If the box has no `pmtiles` package in `node_modules`, build on a PC and copy the file:

   ```bash
   bash scripts/maps/build_street_map.sh full ./street_map.pmtiles
   rsync -P ./street_map.pmtiles metorite:/opt/acb/data/maps/street_map.pmtiles.part
   ssh metorite 'mv /opt/acb/data/maps/street_map.pmtiles.part /opt/acb/data/maps/street_map.pmtiles'
   ```

3. Record the evidence (11c done-when 6). The size and the sha256 must equal the lines that the
   build printed.

   ```bash
   ssh metorite 'ls -l /opt/acb/data/maps/street_map.pmtiles && sha256sum /opt/acb/data/maps/street_map.pmtiles'
   ```

4. MAPS-1a points the gateway at the file with `MAPS_PMTILES_PATH`. At start, the gateway writes
   one log line with the path, the size and the sha256.

## Replace it

Build the new file beside the old one (`street_map.pmtiles.part`), then move it over the old
file. The gateway reopens the file at its next start. Keep the old file until the new one draws.
