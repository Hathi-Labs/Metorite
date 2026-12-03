# The gold set of KG-V1: names in identity matching

Row SEM-VM (task 4969) of `project-docs/specs/semantic_model.md` §15.8. The
measurement plan is §15.7.

`gold.json` holds synthetic AMBIGUOUS sets with a known truth, on one fixture
org. Each set has one address or phone number, a display name and 2 to 4
candidates. The names are invented. Addresses use `.example.com`, and numbers
use `+999`.

The shapes are those of `kb_entities/graph.py`. A phone number gives CRM
contacts only. An address gives people and contacts, and each candidate holds
that same address. `company_domain` is the website host of the company of a
contact. A person has no company. The graph calls a CRM contact `contact`.

| Category | The right answer |
|---|---|
| `full_name_one`, `name_variant`, `first_name_one` | The one candidate that the name fits |
| `company_breaks_tie`, `domain_breaks_tie` | The candidate of that company or domain |
| `tie`, `shared_box`, `no_name`, `new_person` | No pick |
| `role_record` | No pick: the record that the name fits is a role, not a person |
| `first_name_stub` | No pick: a record with a first name only does not show which person sent it |

The last two rows are traps for a plain name rule. Two plain rules fail the
gate on this set, and a test holds that. The owner confirms these labels with
the thresholds of §15.7.

## Run

```
uv run python -m evals.kg_name_match --check
uv run python -m evals.kg_name_match --picks picks.json
```

`--picks` takes one JSON object: set id to candidate id, or `null`. The output
holds precision, coverage, the wrong sets and `passes`.

## The baseline (2026-12-03)

Code picks no candidate today. So the picks are 0, the coverage is 0 and there
is no precision. `baseline.json` records it. The proposed gate of KG-V1 is a
precision of 0.98 or more and a coverage of 0.25 or more.

## What this set does not prove

The sets are synthetic, and no database holds them. KG-V1 seeds them where its
scorer needs rows. The share of each category does not match a real org.
So a manager also reads 50 real picks before the second flag of KG-V1 (§15.7).
No model runs here, so a run costs USD 0.
