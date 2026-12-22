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

## Aroh

An Aroh VM has no SSH from us, so the file reaches it through the deploy (task 6441). The
release and the boot run `deploy/gcp/deploy.sh`, and its step 6b places the file. A person
publishes a build once, and each Aroh box takes it at its next release or boot.

### How the pin works

`deploy/gcp/street_map.json` is the pin. It holds the Protomaps build key, the size and the
sha256 of the whole file, and one row for each part (`url`, `size`, `sha256`). GitHub keeps
each asset under 2 GiB, so the file goes up in parts. The `license` line stays: the data is
ODbL, from the OpenStreetMap contributors.

Step 6b runs `scripts/street_map_place.py` as `acb`. The target is
`/opt/aroh/shared/maps/street_map.pmtiles` (`AROH_STREET_MAP` of `deploy/gcp/lib.sh`). A release
folder never holds it, so a release, a rollback and a VM reset keep it. `render_env.sh` writes
that path as `MAPS_PMTILES_PATH` of the gateway.

- The pin says `unpublished`: the step prints `AROH-STREET-MAP state=skipped`.
- The target holds the file of the pin: the step prints `state=kept`. The stamp
  `street_map.pmtiles.stamp` beside it spares a new hash of 4 GB.
- Else the script checks the free disk (the size and 1 GiB more). It streams each part into
  `street_map.pmtiles.part`, and checks the sha256 of each part and of the whole file. Then it
  moves the file over the target in one rename and prints `state=placed`.
- Any failure prints `state=failed rc=N`. The script deletes the `.part` file and keeps the old
  target. The deploy goes on.

The script accepts only the URL
`https://github.com/Hathi-Labs/Metorite/releases/download/street-map-<build>/street_map.pmtiles.partN`.
A redirect may go only to `github.com`, `objects.githubusercontent.com` or
`release-assets.githubusercontent.com`, on https.

### Publish a build

1. Build the file and check it. Follow "Build it", then steps 1 and 2 of "Put it on the box".
2. Cut the file into parts of 1,900,000,000 bytes (under the 2 GiB limit of a GitHub asset). The names must end in `.part1`, `.part2` and on.

   ```bash
   split -b 1900MB -d --numeric-suffixes=1 -a 1 street_map.pmtiles street_map.pmtiles.part
   sha256sum street_map.pmtiles street_map.pmtiles.part*
   ls -l street_map.pmtiles.part*
   ```

3. Upload the parts to a GitHub release with the tag `street-map-<build>`, for example
   `street-map-20261212`.

   ```bash
   gh release create street-map-20261212 street_map.pmtiles.part* \
     --repo Hathi-Labs/Metorite --title "Street map 20261212" --notes "ODbL, OpenStreetMap contributors"
   ```

4. Fill the pin. Set `state` to `published` and `build` to the build key. Set `size` and
   `sha256` to the values of the whole file. Give each part its URL, its size and its sha256, in
   order.
5. Merge the pin. The next release prints `AROH-STREET-MAP state=placed`. Then the gateway
   writes `maps.street_map.file` with `state=present` and the same size and sha256.

A new build gets a new tag and a new pin. The box downloads it beside the old file and moves
it over the old file. The gateway reads the new file after its next start.
