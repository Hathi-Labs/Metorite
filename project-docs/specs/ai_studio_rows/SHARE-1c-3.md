# SHARE-1c-3

Tier: HIGH

Gate: AGENT-SAFE. After SHARE-1g

## What

**The chat twin of "Who can edit" (task 6698).** A tool reads the role map, and a second one saves it on a class C card. The card names each person and team that it adds or removes.

- `PUT /install/roles` replaces the whole map. SHARE-1g-1 built the guard: send the `map_hash` of the read as `based_on`, and a stale one is 409 `roles_changed`.
- Only the owner with `studio:publish` reads or saves it. The audit row holds counts only.
- The parity row of the route leaves the gap list of `chat_parity.py`. A new tool fits the limit of `test_studio_split_matrix.py`.

Verify: `uv run pytest tests/unit/test_chat_parity.py tests/unit/test_studio_split_matrix.py tests/unit/test_studio_package_install_r8.py -q` on a database.

## Done when

An owner asks Mira to give a person a role, approves the card, and the person can edit. Two saves at the same time lose nothing. A member who does not own the app gets no name
