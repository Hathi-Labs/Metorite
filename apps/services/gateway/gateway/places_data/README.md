# The place lookup of the CRM

These files turn a PIN code or a city into a place and a point (CRX rung 11a,
`project-docs/specs/crm_complete.md` §18). They are reference data. They hold
no tenant row, and every organization reads the same files. The gateway reads
them in its own process, so no place leaves the product (§18.1 rule 6).

| File | What it holds | Rows |
|---|---|---|
| `in_pins.tsv.gz` | Each PIN code of India, with its district, state, city, point and `exact` | 19,238 |
| `cities.tsv.gz` | Each city of the world with 15,000 people or more, with its country and point | 34,275 |
| `__init__.py` | The 36 states of India by their DataMeet names, the state codes of a GSTIN, and the reader of the two files | |

## Credit

The two data files come from [GeoNames](https://www.geonames.org/), under the
Creative Commons Attribution 4.0 licence (CC BY 4.0):

- `in_pins.tsv.gz` from the postal codes of India,
  `https://download.geonames.org/export/zip/IN.zip`, and the gazetteer of India,
  `https://download.geonames.org/export/dump/IN.zip`.
- `cities.tsv.gz` from `https://download.geonames.org/export/dump/cities15000.zip`.

`THIRD_PARTY_NOTICES.md` at the root of the repository holds the notice.

**Why GeoNames, and not the India Post directory.** The All India Pincode
Directory of data.gov.in (GODL-India) has a point for each post office. Its
download needs a sign-in or an API key, so the build cannot fetch it on its
own. GeoNames needs neither.

A screen that shows a place from these files credits GeoNames.

The state names are the names of the DataMeet state map of India. So a filter
by state and a region of the map hold the same records.

## The rules of a PIN row

GeoNames lists each post office of a PIN code. The build makes one row of them:

- **The district** is the district that the most post offices of the PIN name.
  So 110001 reads "Central Delhi". GeoNames writes "Bengaluru" and "Bangalore
  Rural", so the build gives the official names "Bengaluru Urban" and
  "Bengaluru Rural" (`DISTRICT_NAMES` in the build script).
- **The state** is the state of the PIN. GeoNames still puts Leh and Kargil in
  Jammu & Kashmir, so the build moves the PINs of those two districts to Ladakh.
- **The point.** GeoNames gives one placeholder point to many PINs: all 98
  PINs of Bengaluru shared one point, 28 km north of the city. So the build
  takes the first of these that holds. Each rule needs an anchor: the city of
  the PIN, else its district point. The district point is the median of the
  postal means of the district that no other PIN shares.
  1. The places of the gazetteer that carry the name of a post office of the
     PIN ("Whitefield S.O" is Whitefield), in the same state, 30 km or less from
     the anchor: their median point. `exact` is 1.
  2. The mean point of the post offices, when fewer than 5 PINs share it and it
     lies 20 km or less from the city, or 50 km or less from the district
     point. `exact` is 1.
  3. Else the point of the city, or the district point. `exact` is 0, and a
     write stores the precision `city`, never `pin`.

  An exact point more than 50 km from the median of the exact points of its
  district takes rule 3 too. 12,300 PINs are exact and 6,938 are not. No exact
  point is shared by 5 PINs or more, and none lies more than 50 km from its
  district median. 560066 sits at Whitefield, 411001 at Pune, and 416801 on
  the coast of Sindhudurg.
- **The city** is a city of the cities file in the same state, 20 km or less
  from the point. Its name is the sub-district or the district of the PIN.
  A new name of a renamed city counts too, such as Gurugram for Gurgaon. The
  row keeps the ASCII name ("Ghaziabad", never "Ghāziābād"), so a filter
  needs no accent. 13,209 PINs get a city. The others leave the city empty,
  and a person types it.

## Make the files again

The downloads are data from outside. Put each one in a new empty folder, and
run the build script from the repository root with `-I`:

```sh
curl -L -o /path/to/folder-1/IN.zip https://download.geonames.org/export/zip/IN.zip
curl -L -o /path/to/folder-2/cities15000.zip https://download.geonames.org/export/dump/cities15000.zip
curl -L -o /path/to/folder-3/IN.zip https://download.geonames.org/export/dump/IN.zip
python -I scripts/build_place_data.py /path/to/folder-1/IN.zip /path/to/folder-2/cities15000.zip /path/to/folder-3/IN.zip
```

The script sorts the rows and writes each file with a gzip time stamp of 0, so
the same downloads give the same bytes. Each file must stay under 1024 KB, the
limit of `check-added-large-files` in `.pre-commit-config.yaml`.

The fence is `tests/unit/test_crm_places_data.py`: the row counts, known PINs,
the points, the ASCII cities, each state name and the notice.
