# The place lookup of the CRM

These files turn a PIN code or a city into a place and a point (CRX rung 11a,
`project-docs/specs/crm_complete.md` §18). They are reference data. They hold
no tenant row, and every organization reads the same files. The gateway reads
them in its own process, so no place leaves the product (§18.1 rule 6).

| File | What it holds | Rows |
|---|---|---|
| `in_pins.tsv.gz` | Each PIN code of India, with its district, state, city and point | 19,238 |
| `cities.tsv.gz` | Each city of the world with 15,000 people or more, with its country and point | 34,275 |
| `__init__.py` | The 36 states of India by their DataMeet names, the state codes of a GSTIN, and the reader of the two files | |

## Credit

The two data files come from [GeoNames](https://www.geonames.org/), under the
Creative Commons Attribution 4.0 licence (CC BY 4.0):

- `in_pins.tsv.gz` from the postal codes of India,
  `https://download.geonames.org/export/zip/IN.zip`.
- `cities.tsv.gz` from `https://download.geonames.org/export/dump/cities15000.zip`.

A screen that shows a place from these files credits GeoNames.

The state names are the names of the DataMeet state map of India, so a filter
by state and a region of the map hold the same records.

## The rules of a PIN row

GeoNames lists each post office of a PIN code. The build makes one row of them:

- **The district** is the district that the most post offices of the PIN name.
  So 110001 reads "Central Delhi". GeoNames writes "Bengaluru" and "Bangalore
  Rural", so the build gives the official names "Bengaluru Urban" and
  "Bengaluru Rural" (`DISTRICT_NAMES` in the build script).
- **The state** is the state of the PIN. GeoNames still puts Leh and Kargil in
  Jammu & Kashmir, so the build moves the PINs of those two districts to Ladakh.
- **The point** is the mean of the points of the post offices. GeoNames gives
  an approximate point for most Indian post offices, so the point is the middle
  of an area, never an address.
- **The city** is a city of the cities file in the same state, 30 km or less
  from the point, with the name of the sub-district or the district of the PIN.
  A new name of a renamed city counts too, such as Gurugram for Gurgaon. The
  largest such city wins. 11,736 PINs get a city. The others leave the city
  empty, and a person types it.

## Make the files again

The downloads are data from outside. Put each one in a new empty folder, and
run the build script from the repository root with `-I`:

```sh
curl -L -o /path/to/new-folder/IN.zip https://download.geonames.org/export/zip/IN.zip
curl -L -o /path/to/other-folder/cities15000.zip https://download.geonames.org/export/dump/cities15000.zip
python -I scripts/build_place_data.py /path/to/new-folder/IN.zip /path/to/other-folder/cities15000.zip
```

The script sorts the rows and writes each file with a gzip time stamp of 0, so
the same downloads give the same bytes. Each file must stay under 1024 KB, the
limit of `check-added-large-files` in `.pre-commit-config.yaml`.

The fence is `tests/unit/test_crm_places_data.py`: the row counts, known PINs
and each state name.
