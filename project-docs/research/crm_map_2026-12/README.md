# Places and the map in the CRM (2026-12-12)

The owner asked for a map that shows where leads come in and where customers are.
The owner sent a picture of a street map with number bubbles, pins and a contact
card. On 2026-12-12, after the working sample, the owner approved the plan in chat
("I love the maps"). The owner asked that the map be woven into the CRM screens "in
the best way possible". Task 6236 records it. The spec is
`specs/crm_complete.md` §18 (rung 11), with tasks 6240 to 6247.

## Files

| File | What it holds |
|---|---|
| `index.html` | The proposal: the screen piece by piece, why places come first, how to build it, the steps, the outline sources and the decisions. |
| `prototype/index.html` | A working map sample on MapLibre, with 780 made-up deals in 36 cities. It shows bubbles, pins, a card, the in-view list, select in view, states and countries, and a street map switch. The street map switch uses OpenStreetMap tiles for the demo only. |
| `india-states.js`, `prototype/india-states.js` | India's 36 states and union territories, and India's official outline, made small (155 KB). |
| `prototype/world.js` | The countries of the world from India's point of view, made small (700 KB). |
| `shots/` | Pictures of the sample: India with bubbles, a record card in Pune, the states, the world, and the street map look. |

Every company, person and number in the sample is made up.

## What production measured (counts only, 2026-12-12)

The largest CRM holds 2,047 leads, 1,220 contacts, 763 companies and 575 deals.

| Records | With a city or a state |
|---|---|
| Leads | 0 |
| Contacts | 75 (6%) |
| Companies | 31 (4%) |
| Deals | none, but 522 name their company |

A lead has no place column. A company has an `address` JSON. So rung 11 starts with
places on records (11a), and the map follows.

## Sources of the outlines and their licences

| Data | Source | Licence |
|---|---|---|
| India's outline, per the official boundary (Survey of India) | DataMeet `Country/india-composite.geojson` | CC0 |
| India's states and union territories | DataMeet `States/Admin2` (from ECI) | CC BY 2.5 India |
| Countries of the world, India's point of view | Natural Earth `ne_10m_admin_0_countries_ind` | Public domain |
| India's PIN codes with a point (for 11a) | India Post, All India Pincode Directory (data.gov.in) | GODL-India |
| Cities of the world with a point (for 11a) | GeoNames | CC BY |
| The street map (for 11c) | OpenStreetMap data through Protomaps | ODbL (credit OpenStreetMap) |

GADM is not used, because its licence forbids commercial use.

The script that made the two small files (simplify with shapely, tolerance 0.03 for India
and 0.08 for the world) was a scratch tool. 11c makes the real build step.
