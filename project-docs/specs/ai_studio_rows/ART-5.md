# ART-5

Tier: LOW

Gate: AGENT-SAFE. Task 6548. Group ART of `ai_studio.md` §14. Dark behind `STUDIO_ART_ORGS`. The flip is the owner's, because it spends credits.

## What

A record shows an icon from the graphics of the app. Never a free URL.

## Decision

The spec round added no field type. A screen maps each option of a `select` field, such as the category, to a graphic name. `AppImage` then draws that name, or the fallback when the app has no such picture.

The reasons:

- The store already refuses a value that is not an option of the field.
- `AppImage` takes a graphic name and no URL, so a free URL cannot reach the screen.
- A new field type needs a migration of the two field type CHECKs, and a second refusal layer, because `check_value` sees no manifest.

A record that needs a picture of its own, not one of its category, is out of scope. A `file` field holds that picture.

## Done when

The rules of the `studio-art` pack tell Mira this pattern. Fence: `test_studio_code_tools.py`.
