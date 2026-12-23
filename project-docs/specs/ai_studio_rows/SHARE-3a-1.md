# SHARE-3a-1

Tier: HIGH

Gate: AGENT-SAFE

## What

**The read of the audience (task 6699).** No route tells the owner who can use an app. One owner read gives the live installs with their scope, version and state, and the people of the shares. It extends `store.reach_of_publish`.

- Only the owner reads the names. A viewer, an agent and another org get 404.
- It says when a team stays on an older version, and when a narrower install is hidden behind the org install.
- It handles an owner who left.

Verify: `uv run pytest tests/unit/test_studio_package_install_r8.py tests/unit/test_studio_package_share_routes_r8.py tests/unit/test_package_host_resolve_r8.py tests/unit/test_studio_route_gate.py tests/unit/test_chat_parity.py -q` on a database.

## Done when

R8, two orgs. The read gives each live install and each shared person of org A only. The words name Everyone, the teams and the people. A person who is gone never shows
