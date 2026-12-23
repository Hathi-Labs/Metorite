# SHARE-1d

Tier: HIGH

Gate: AGENT-SAFE. After SHARE-1a and SHARE-4

## What

🔨 **BUILT, no flag (2026-12-23, PR 4853).** It only takes a right away.

**A subject that goes loses its app roles (task 6598, from SHARE-1b).** `store._take_out` in `package_host/store.py` is the one core. It takes the org lock first. Then it takes one subject out of each `package_install.role_map` of the bound org.

These writers call it:

- `purge_member_rows` (`routes/admin/members.py`), through `purge_package_run_as`, which calls `store.clear_run_as_of`.
- `remove_member_rows` calls `_run_as.end_removed_member` BEFORE its first write of the member row. The admin DELETE and the operator door use it. ⚠️ A later call can deadlock with a publish.
- The PATCH of a member does the same before the status UPDATE, only when the new status is `removed`.
- `delete_group` (`routes/admin/groups.py`), for `group:<slug>`. A new group with that slug gets no old role.
- `promotion.unshare_person`, after its DELETE, for that private install only. It also runs when no share row went.

**It is not a part of `end_lost_run_as`.** That helper returns early with no consent. It also runs for a suspend, a role edit and a group change, and each of those keeps the map.

**A stale save brings nobody back.** `set_role_map` refuses, under the lock, an address with no member row or with the status `removed`. A suspended member stays valid.

There is no flag, on purpose. The slice only takes a right away, and no map exists before the first flip.

**Not here:** a member who leaves a group and returns keeps a role that names their address.

Verify: `uv run pytest tests/unit/test_admin_member_purge.py tests/unit/test_admin_groups.py tests/unit/test_operator_door.py tests/unit/test_studio_run_as_access.py tests/unit/test_studio_run_as_access_r8.py tests/unit/test_studio_package_install_r8.py tests/unit/test_studio_package_share_routes_r8.py -q` on a database.

## Done when

R8, two orgs. A purge, a DELETE, a PATCH to `removed` and a group delete clear the map of org A only. A suspend and a rollback keep it. A stale PUT that names a leaver is refused. A removal and a PUT in parallel end with no deadlock and no leaver in the map.

An unshare, then a new share, gives no role. A fence goes red when a writer drops its call
