# SHARE-3a-1

Tier: HIGH

Gate: AGENT-SAFE

## What

🔨 **BUILT, no flag (2026-12-24, PR 4946).** It is a read of the owner's own app. No screen and no chat tool calls it yet.

**The read of the audience (task 6699).** No route tells the owner who can use an app. `GET /studio/packages/{package_id}/audience` gives each install that is not archived, with its scope, version, state and end date, and the people of the shares. A new store function stands beside `store.reach_of_publish`. The answer of that function does not change, because a publish gives it to outside agents.

- Only the owner reads the names. A viewer, an agent (`_acting_agent`) and another org get 404. A plain owner needs no `studio:publish` to read.
- It says when a team stays on an older version, and when a narrower install is hidden behind the org install.
- It marks an install that does not show now: a paused app, an ended date, or a wider install in front. `resolve.order_key` decides which install wins. Write no second rule.
- A share row does not read the status of a person. So join `app_user` in the bound org. A `removed` person never shows. A `suspended` person shows only in a count, with no access.
- Read `live_version` and the installs in one statement, because a publish between two reads mixes the versions. Name `organization_id` in each join.

**The rules after the review.**

- **A repair pin is no share.** The owner never shared it, so it is in no list and in no sentence about a share. It still decides the version of that person. `private_copies` counts the people who use the app through a pin alone.
- The answer follows the sidebar and the open route. A tool run can differ, because `runnable_tool_files` lets a pin beat a wider install.
- ⚠️ **The answer does not read the right to AI Studio.** A guest with a share gets `can_use: true`, and the open route answers 403. `not_checked` holds `ai_studio`, and the words say it. No helper reads this right for many members in one session, so the per-person reason waits for a decision.
- **Pages.** A page holds 50 people by address. `next_after` is the `user_id` of the last person, or null. Send it as `?after=`. A bad value gives 422. It is never an address, because a server logs the query. The words, the counts and the installs are the same on each page.
- A person or a team with no name has `name: null`. The words say "a person with no name" or "a team with no name". A name that holds an address counts as no name.
- `through` is `org`, `group` or null, and `through_team` is the name of the team.
- The answer names no role, so it does not say who loses a role. SHARE-3a-2 reads that from `GET .../install/roles`.
- The read sets `enable_nestloop` and `jit` off for its transaction. 5,000 people in 100 teams then take less than 1.5 s, with and without table statistics.

Verify: `uv run pytest tests/unit/test_studio_package_audience.py tests/unit/test_studio_package_audience_r8.py tests/unit/test_studio_package_install_r8.py tests/unit/test_studio_package_share_routes_r8.py tests/unit/test_package_host_resolve_r8.py tests/unit/test_studio_route_gate.py tests/unit/test_chat_parity.py -q` on a database.

## Done when

R8, two orgs. The read gives each live install and each shared person of org A only. The words name Everyone, the teams and the people. A removed person never shows. The cases hold a suspended person, and a paused, an ended and an archived install
