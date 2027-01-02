# SHARE-1c-3a

Tier: HIGH

Rung: 2 (demo task 2893)

Gate: AGENT-SAFE to build dark. The flip of `STUDIO_APP_ROLES_ORGS` is OWNER-GATE (`enforcement-flip`). After SHARE-1g-1 and SHARE-3a-3a, both on main. Verified against code on 2026-12-31

## What

🔨 **BUILT, dark behind `STUDIO_APP_ROLES_ORGS` (2026-12-31, task 6698).** It is the server half. The chat tool of SHARE-1c-3b calls it. No screen does.

**The check of a role change.** `POST /studio/packages/{id}/install/roles/check` says what one change of the roles does, before it happens. It adds no flag and no migration.

- The body is `{"scope", "act": "give" or "take", "role", "people"}`, with 1 to 10 entries. An entry is a name, an address, a team or everyone.
- The gate is `_roles_gate` and `_roles_install`. An app of another member, an agent and a flag that is off get 404. A member without `studio:publish` gets 403 with no name.
- The check takes no lock. It writes no row and no log line about a person.
- **A match.** `share_check` holds the rule for a name. A give looks at the active members and the teams of the bound org. A take looks only at the subjects of the stored map, so a suspended person matches by address.
- "Everyone", "Everyone in the company" and `org` name everyone. A team matches by its display name or by `group:<slug>`. A team with no display name matches by its slug.
- Each entry is `one`, `many` or `none`. Nobody gives one text, whatever the reason. The answer never repeats the entry.
- **The new map.** The server builds the whole map after the act. A role that the installed version does not have leaves the map, and `dropped` names it with its count.
- **The refusals** are those of `store.set_role_map`. They moved to `store._passed_map`, with the same order. The save calls it under its locks, and the check with no lock. A role that the app does not have is refused. So is the owner as a subject. No refusal names an address.
- **The facts** come from `role_facts.facts` on the map after the act. No code computes a reach or a right a second time.

**The answer.** It holds the keys of the two roles routes: `scope`, `version`, `roles`, `role_map`, `map_hash`, `can`, `core`, `changed` and `reach`. Here `role_map` is the map after the act, and `map_hash` is the hash of the stored map. The other keys are these.

| Key | What it says |
|---|---|
| `package_id`, `act`, `role` | The app and the change |
| `app_name`, `scope_name` | The name of the installed version, and the team of the install or null |
| `paused` | The app is paused, so no role counts now |
| `asked` | One row for each entry: the subject, the choices, or the one text for nobody |
| `changes` | False when each entry has that state already |
| `dropped` | Each old role that the save drops, with its count |
| `reveals` | The sensitive fields that the role reads, by object |
| `reads_apps` | The installed version reads the records of another app (added by SHARE-1c-3b) |
| `people` | One row for each subject of the act |
| `roles_hash` | The hash of all that a card shows |

Each row of `people` has the `subject`, its `kind` and its `name`. `kind` is `person`, `team` or `everyone`.

- `changes` says if the act changes this subject.
- `roles` holds the roles after the act. `roles_wide` holds the part that a team or everyone gives too.
- `guest` is true for a person with the guest role alone.
- `in_scope` is false for a person without the app: no share, or not in the team. It stands beside the reason, because a pause hides the reason. It is null for an account that is not active.
- `core` is true when no role changes a record for this person. An app can read another app, and an older install of that app closes the save for one person only (`viewer.core_app`).
- ⚠️ `core` is null for a team and for everyone, because the check asks no person of them. With `reads_apps` true, one member can still be refused. It is also null for an account that is not active, and while the app is paused. With only the install paused it has a value, and `reach` says the pause.
- `reach` is the row of SHARE-1g-1: if the role counts now, and why not. A team and everyone have a count. A taken subject has it too.

**The hash.** `roles_hash` is null unless each entry names one subject. It covers the act, the stored map, the rights of the role and each row of `people`. It does not cover a role or a subject that the card does not name. It covers the counts of a team, and not its members. The docstring of `role_check.py` lists each part.

⚠️ The hash is no one-time approval. The `PUT` does not change, and `based_on` guards the save.

**Decided by default.** A person without the app may get a role, and so may a team and everyone. The audit row of the save keeps counts only.

## Paths

- `apps/services/gateway/gateway/package_host/role_check.py` (new)
- `apps/services/gateway/gateway/routes/studio/packages.py`: `check_install_roles`, beside `set_install_roles`
- `apps/services/gateway/gateway/package_host/store.py`: `_passed_map`, `refuse_unknown_roles` and `checked_role_map`
- `apps/services/gateway/gateway/package_host/share_check.py`: `asks` takes a reader of one entry. `role_facts.py` does not change
- `tests/unit/test_studio_role_check_r8.py` (new), and its line in `tests/fences.json`
- `tests/unit/test_studio_exports_r8.py`: the case of an app that reads another app

Verify: `uv run pytest tests/unit/test_studio_role_check_r8.py tests/unit/test_studio_exports_r8.py tests/unit/test_studio_install_roles_r8.py tests/unit/test_studio_install_rights_r8.py tests/unit/test_studio_share_check.py tests/unit/test_studio_share_check_r8.py tests/unit/test_studio_route_gate.py tests/unit/test_studio_route_gate_scan.py tests/unit/test_studio_package_routes.py tests/unit/test_studio_run_as_access.py tests/unit/test_mcp_edge_coverage.py tests/unit/test_studio_sensitivity.py tests/unit/test_studio_row_rules.py tests/unit/test_deploy_pipeline.py -q` on a database. Then run `ruff` and `mypy` on the changed files.

## Done when

R8, two orgs. The facts of a check equal the facts of the `PUT` that sends its map. The check changes no row and writes no audit row.

A person, a team and everyone each work. Two people of one name give choices. A person of org B, a removed person and an unknown name give one answer.

A map with an old role gives a new map without it, and `dropped` names it. An unshare, a removal or a group delete after the check moves `roles_hash` when the card named that subject. An agent, a member who does not own the app and a flag that is off get 404 with no name
