# The gold set of KG-V1: names in identity matching

Row SEM-VM (task 4969) of `project-docs/specs/semantic_model.md` §15.8. The
measurement plan is §15.7.

`gold.json` holds synthetic AMBIGUOUS sets with a known truth. Each set has one
address or phone number, a display name and two or more candidates. No set
names a real person. Addresses use `.example.com`, and numbers use `+999`.

| Category | The right answer |
|---|---|
| `full_name_one`, `name_variant`, `first_name_one` | The one candidate that the name fits |
| `company_breaks_tie`, `domain_breaks_tie` | The candidate of that company or domain |
| `tie`, `shared_box`, `no_name`, `new_person` | No pick |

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

The sets are synthetic. The share of each category does not match a real org.
So a manager also reads 50 real picks before the second flag of KG-V1 (§15.7).
No model runs here, so a run costs USD 0.
