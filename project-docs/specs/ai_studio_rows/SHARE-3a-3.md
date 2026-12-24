# SHARE-3a-3

Tier: HIGH

Gate: AGENT-SAFE. After SHARE-3a-1

## What

**The chat twin of the control (task 6701).** Mira reads the audience, and shares or unshares an app on a class C card that names each person. This row takes over J2b-3b (task 3090), so one row owns the act. The parity rows of the share routes leave the gap list.

Verify: `uv run pytest tests/unit/test_chat_parity.py tests/unit/test_studio_package_share_routes_r8.py tests/unit/test_studio_split_matrix.py -q` on a database.

## Done when

An owner asks Mira to share an app with a person, approves the card, and the person opens the app. No name of another org ever shows
