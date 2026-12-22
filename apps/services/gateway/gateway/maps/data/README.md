# The boundary files of the map part

`scripts/maps/build_boundaries.py` writes these files (STU-MAPS 11c, task 6242, and MAPS-1b-ii, task 6298). Do not edit
them by hand. MAPS-1a serves them at `/maps/boundary/{name}`. A map in a screen frame gets
them only through the lane, as the kind `boundary` (CRX rule 7).

| File | What it holds | Source | Licence |
|---|---|---|---|
| `india-outline.geojson` | The official outline of India, one feature, key `IN` | DataMeet `Country/india-composite.geojson` | CC0 1.0 |
| `india-states.geojson` | The 36 states and union territories, keys `IN-KA` and the others | DataMeet `States/Admin2` | CC BY 4.0 (see below) |
| `india-districts.geojson` | The 640 districts of the Census of 2011, keys `IN-KL-595` and the others | DataMeet `Districts/Census_2011` | CC BY 2.5 India |
| `countries.geojson` | The countries from the point of view of India, keys `FR` and the others | Natural Earth `ne_10m_admin_0_countries_ind` | Public domain |

## The licences as found

These are the licences at the pinned commit `b3fbbde595` of `datameet/maps`, read on 2026-12-13:

- `Country/README.md` gives CC-0 for `india-composite.geojson`.
- `States/` has no README. The README of the repository makes CC BY 4.0 the default of each
  dataset. projects.datameet.org lists CC BY 2.5 India for the states. The file says CC BY 4.0,
  and both licences ask for the credit of DataMeet, which each map gives.

- `Districts/README.md` says: "The dataset is shared under Creative Commons Attribution 2.5 India
  license" (read on 2026-12-21). It wins over the default of the repository. The licence permits a
  changed copy with credit, and the credit line of the file says that it is simplified.

The sprites of the street map (`workbench/control_plane/public/maps/sprites/`) derive from the
MIT icons of `tangrams/icons`. Their notice ships beside them (`LICENSE-tangrams-icons.txt`). The
fonts (Noto) ship with the SIL Open Font License (`public/maps/glyphs/OFL.txt`).

## Credit lines

Each map that draws these files shows this credit, always:

- DataMeet (the outline of India, CC0, the states, CC BY 4.0, and the districts, CC BY 2.5 India).
- Natural Earth (the countries, public domain).
- Protomaps (the street map build and its style).
- OpenStreetMap (the street map, ODbL). The link "© OpenStreetMap" opens its copyright page.

Each file holds its own credit line, its licence and its pinned source URLs as top-level
members (`credit`, `licence` and `sources`).

## The keys

A country is its ISO 3166-1 alpha-2 code. A state is its ISO 3166-2 code. These are the
codes of the places of CRX 11a, so a region and a place filter hold the same records.

A district is the key of its state and its 3-digit code of the Census of 2011. `IN-KL-595` is
Ernakulam in Kerala. The districts of Telangana and Ladakh take the state that holds them now. The
source has one more record, "Data Not Available", with the code 0. It is no district, so the file
leaves it out. A district that India made after 2011 is not in the file.

## Rebuild

```bash
uv run python scripts/maps/build_boundaries.py
uv run python scripts/maps/build_boundaries.py --check
```

The build needs the network, so `--check` is advisory. The fence of the files is
`tests/unit/test_maps_boundaries.py`.
