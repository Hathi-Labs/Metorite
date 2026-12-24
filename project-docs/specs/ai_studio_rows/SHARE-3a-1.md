# SHARE-3a-1

Tier: HIGH

Gate: AGENT-SAFE

## What

🔨 **BUILT, no flag (2026-12-24, PR later).** It is a read of the owner's own app. No screen and no chat tool calls it yet.

**The read of the audience (task 6699).** No route tells the owner who can use an app. `GET /studio/packages/{package_id}/audience` gives each install that is not archived, with its scope, version, state and end date, and the people of the shares. A new store function stands beside `store.reach_of_publish`. The answer of that function does not change, because a publish gives it to outside agents.

- Only the owner reads the names. A viewer, an agent (`_acting_agent`) and another org get 404. A plain owner needs no `studio:publish` to read.
- It says when a team stays on an older version, and when a narrower install is hidden behind the org install.
- It marks an install that does not show now: a paused app, an ended date, or a wider install in front. `resolve.order_key` decides which install wins. Write no second rule.
- A share row does not read the status of a person. So join `app_user` in the bound org. A `removed` person never shows. A `suspended` person shows only in a count, with no access.
- Read `live_version` and the installs in one statement, because a publish between two reads mixes the versions. Name `organization_id` in each join.

Verify: `uv run pytest tests/unit/test_studio_package_audience.py tests/unit/test_studio_package_audience_r8.py tests/unit/test_studio_package_install_r8.py tests/unit/test_studio_package_share_routes_r8.py tests/unit/test_package_host_resolve_r8.py tests/unit/test_studio_route_gate.py tests/unit/test_chat_parity.py -q` on a database.

## Done when

R8, two orgs. The read gives each live install and each shared person of org A only. The words name Everyone, the teams and the people. A removed person never shows. The cases hold a suspended person, and a paused, an ended and an archived install
