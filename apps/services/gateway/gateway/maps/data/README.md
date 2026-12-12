# The boundary files of the map part

`scripts/maps/build_boundaries.py` writes these files (STU-MAPS 11c, task 6242). Do not edit
them by hand. MAPS-1a serves them at `/maps/boundary/{name}`. A map in a screen frame gets
them only through the lane, as the kind `boundary` (CRX rule 7).

| File | What it holds | Source | Licence |
|---|---|---|---|
| `india-outline.geojson` | The official outline of India, one feature, key `IN` | DataMeet `Country/india-composite.geojson` | CC0 1.0 |
| `india-states.geojson` | The 36 states and union territories, keys `IN-KA` and the others | DataMeet `States/Admin2` | CC BY 4.0 (see below) |
| `countries.geojson` | The countries from the point of view of India, keys `FR` and the others | Natural Earth `ne_10m_admin_0_countries_ind` | Public domain |

## The licences as found

These are the licences at the pinned commit `b3fbbde595` of `datameet/maps`, read on 2026-12-13:

- `Country/README.md` gives CC-0 for `india-composite.geojson`.
- `States/` has no README. The README of the repository makes CC BY 4.0 the default of each
  dataset. projects.datameet.org lists CC BY 2.5 India for the states. The file says CC BY 4.0,
  and both licences ask for the credit of DataMeet, which each map gives.

The sprites of the street map (`workbench/control_plane/public/maps/sprites/`) derive from the
MIT icons of `tangrams/icons`. Their notice ships beside them (`LICENSE-tangrams-icons.txt`). The
fonts (Noto) ship with the SIL Open Font License (`public/maps/glyphs/OFL.txt`).

## Credit lines

Each map that draws these files shows this credit, always:

- DataMeet (the outline of India, CC0, and the states, CC BY 4.0).
- Natural Earth (the countries, public domain).
- Protomaps (the street map build and its style).
- OpenStreetMap (the street map, ODbL). The link "© OpenStreetMap" opens its copyright page.

Each file holds its own credit line, its licence and its pinned source URLs as top-level
members (`credit`, `licence` and `sources`).

## The keys

A country is its ISO 3166-1 alpha-2 code. A state is its ISO 3166-2 code. These are the
codes of the places of CRX 11a, so a region and a place filter hold the same records.

## Rebuild

```bash
uv run python scripts/maps/build_boundaries.py
uv run python scripts/maps/build_boundaries.py --check
```

The build needs the network, so `--check` is advisory. The fence of the files is
`tests/unit/test_maps_boundaries.py`.
