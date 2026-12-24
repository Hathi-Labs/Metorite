# SHARE-3b-1

Tier: HIGH

Gate: AGENT-SAFE. Not beside SHARE-3a-1, because both change the install reads

## What

**The server half (task 6702).** `package_install` gets a nullable `placement`: `sidebar` or `launcher`. The flag is `STUDIO_PLACEMENT_ORGS`, default empty.

- With the flag on, a new install holds `launcher`. A row with NULL keeps the place of today, and its manifest entry has no `placement`.
- `set_version` keeps the value. The widest install of the member decides.
- An admin route sets it, with the right `admin:settings:manage`. It takes org and team installs only. A private install answers 404. An agent gets 403.
- The migration follows R6: nullable, a CHECK that goes in as `NOT VALID` and is then validated, and `lock_timeout`.
- `/shell/layout` stays the one document for the stars of a role.

Verify: `uv run pytest tests/unit/test_package_registry_r8.py tests/unit/test_package_host_store_r8.py tests/unit/test_package_host_resolve_r8.py tests/unit/test_auth_me_shell_install_r8.py tests/unit/test_flag_registry.py tests/unit/test_chat_parity.py -q` on a database.

## Done when

R8, two orgs. An admin moves an install with one audit row. A member gets 403, another org gets 404. The CHECK refuses a third value. With the flag off, the manifest is as today
