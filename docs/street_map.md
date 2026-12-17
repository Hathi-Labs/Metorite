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
bash scripts/maps/build_street_map.sh local /path/street_map_local.pmtiles   # about 22 MB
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

Build the file on a dev machine, never on the production box. The build holds about 4.7 million
entries in memory. These are the figures measured on this PC on 2026-12-13:

- The dry run of `full` peaked at 2,442 MB. It holds the directories and the layout, with no tile.
- A real build of `local` peaked at 130 MB.
- A real `full` build adds the buffers of its reads and the table of its 3.5 million contents. So
  expect about 3 GB to 3.5 GB. This is an estimate from the dry run, not a measured full build.
- The default heap of node is too small for that. So `build_street_map.sh` starts node with
  `--max-old-space-size=8192`, a limit of 8 GB. Run the build on a machine with 8 GB of free memory.
  If you run `maps-street-map.mjs` without the script, give node the same flag.

The production box shares its memory with the services, and the console box ran out of memory
once. So the build stays off it.

1. Build the file here, and keep the two lines that the build prints last.

   ```bash
   bash scripts/maps/build_street_map.sh full ./street_map.pmtiles
   # street map: wrote ...  size <bytes>, sha256 <hash>
   ```

2. Check the file here: the size and the sha256 must equal those lines.

   ```bash
   ls -l ./street_map.pmtiles && sha256sum ./street_map.pmtiles
   ```

3. Check the disk of the box. The file needs 4.1 GB, and the copy needs the same again while it
   moves.

   ```bash
   ssh metorite 'df -h /opt/acb/data'
   ```

4. Copy the file to the box, beside the old one, and move it into place.

   ⚠️ Never `cp` or `rsync` over the live file. The gateway reads the file through `mmap`, so a
   write in place gives the gateway a SIGBUS, and the gateway stops. Always copy to `.part`, then
   `mv` it over the old file.

   ```bash
   ssh metorite 'mkdir -p /opt/acb/data/maps'
   rsync -P ./street_map.pmtiles metorite:/opt/acb/data/maps/street_map.pmtiles.part
   ssh metorite 'mv /opt/acb/data/maps/street_map.pmtiles.part /opt/acb/data/maps/street_map.pmtiles'
   ```

5. Record the evidence (11c done-when 6). The size and the sha256 on the box must equal the lines
   of step 1.

   ```bash
   ssh metorite 'ls -l /opt/acb/data/maps/street_map.pmtiles && sha256sum /opt/acb/data/maps/street_map.pmtiles'
   ```

6. MAPS-1a points the gateway at the file with `MAPS_PMTILES_PATH`. At start, the gateway writes
   one log line with the path, the size and the sha256.

## Replace it

Build the new file beside the old one (`street_map.pmtiles.part`), then move it over the old
file. The gateway reopens the file at its next start. Keep the old file until the new one draws.
