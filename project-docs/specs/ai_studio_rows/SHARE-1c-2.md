# SHARE-1c-2

Tier: HIGH

Gate: AGENT-SAFE. After SHARE-1c-1

## What

**Mira knows what the member may do (task 6697).** `studio_package_get` returns the `can` of SHARE-1f. The notes `_INSTALLED_NOTE` and `_VIEWER_NOTE` and the tool texts in `studio_tools.py` follow it. The skill pack of an approved org install holds the write actions of the role (`skill_packs.py`, `viewer.skill_rows`).

⚠️ The owner of the app writes the pack text, so it is the text of another person. The write tools of such a turn work only on the packages of that turn. Each card names the app.

A team install and a personal share load no pack. The approval of the org is the guard against a hostile text.

Verify: `uv run pytest tests/unit/test_skill_packs.py tests/unit/test_package_skill_packs_r8.py tests/unit/test_studio_split_matrix.py tests/unit/test_pack_tokens.py -q` on a database.

## Done when

A member with a role gets the write tools, and a member with no role gets reads only. A pack text that names another app of the member writes nothing there. The token budget holds
