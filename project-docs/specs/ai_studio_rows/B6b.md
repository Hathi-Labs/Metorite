# B6b

Tier: HIGH

Gate: AGENT-SAFE. No migration. Only the dark route of B6a sets `run_as`, so the clear finds a row only in an org on `STUDIO_ORGS` and `PACKAGE_HOST_ORGS`

## What

🔨 **BUILT, dark (2026-12-02, task 1413).** **A purge clears the leaver from `run_as`, and the read takes one install.**

**The purge.** `members.purge_member_rows` calls `purge_package_run_as` after invariant 1 (`assert_owner_survives`). `scrub_member_rules` stays the first statement, so the org rule lock comes first. `package_host/store.clear_run_as_of` reads the installs of the bound org whose `run_as` is the leaver. When it finds none, it takes no lock. Else it takes the org lock and reads them again.

Then it clears each one through `store.set_run_as`, the one writer that the column COMMENT of migration 439 names.

Each clear stamps the purging actor. It writes one `app_audit` row of op `package.run_as`, in the shape of the route, with the `reason` `member_purged`. The row names the install, the old member (`was`) and the actor.

**The operator door.** It runs the same body with the actor `operator`, which is no member. So `members.run_as_purger` gives the stamp `system:operator`. `store._run_as_setter` takes a `system:` actor for a clear only. A set still needs a member.

**The read.** `resolve.install_seen_by` runs one statement, `INSTALL_SEEN_SQL`. It is `INSTALLS_SQL` with the filter `package_install.id = CAST(:install AS uuid)`, built from the one constant. An id that is not a UUID gives None before the first statement

## Done when

The fences are `tests/unit/test_studio_run_as_r8.py` cases q and r (R8, two orgs) and `tests/unit/test_studio_run_as.py`. The purge fence is `test_every_run_as_column_is_cleared_by_the_purge` in `tests/unit/test_admin_member_purge.py`.

After a purge of M in org A, no install of org A has `run_as` = M. Each cleared row has `run_as` NULL. It holds the purging actor in `run_as_set_by` and a time in `run_as_set_at`. The same address in org B stays, and an install that names another member stays. A refused purge leaves `run_as` as it was. One audit row goes with each clear, and the run of a cleared install answers `no_run_as`.

**Not in B6b:** `DELETE /admin/members/{email}` keeps `run_as`. The run already fails closed through `invoke.may_run_as`. A `run_as_set_by` that names the leaver on a row that names another member stays (D63)
