# SHARE-1a

Tier: HIGH

Gate: AGENT-SAFE. After J2a and C8a

## What

**The backend of C8b (task 6550).** Today each member who does not own an app gets `read_only` for each write. This slice gives a member the roles of the install, and the door runs a write that the role allows.

- **The map.** `package_install` gets one nullable JSONB column `role_map`: `{"<role>": ["<subject>", ...]}`. A subject is an email, `group:<slug>` or `org` (`normalize_grant_subject`, D12). The migration follows R6: nullable, a named CHECK that goes in as `NOT VALID` and is then validated, and `lock_timeout`. A row with no map gives no role.
- **The keys of the map.** The roles that the installed version declares, and the reserved role `+editor`. The door ignores each other key, so it fails closed.
- **The role `+editor`.** An object with no `access` is open to read. A member writes to it only in the role `+editor`. An object with `access` follows its grants, and `+editor` adds nothing there. The `+` keeps the name out of the grammar of a role, so no manifest can declare it. A declared `editor` stays a plain role, and an app from before this slice still publishes.
- **The writer.** `package_host/store.py` holds the one writer, under the org lock. It refuses an unknown group and an unknown role. It also refuses more than 20 roles, and more than 200 subjects.
- **The routes.** `GET` and `PUT /studio/packages/{id}/install/roles`. Both take `scope`: `org`, `group:<slug>` or `private`, because one app can have more than one install. Only the owner of the package with `studio:publish` calls them, as for a share (D180.3). The audit row names the roles and the counts, and no address leaves in a log line.
- **The roles of a call.** The one install read (`resolve.visible_installs`) gives the map of the widest install that the member sees (`widest_per_app`). No other map counts. A `run_as` read takes the map of its own install. The door resolves the roles from the session member and the groups that this read already has. It does so at the second check and again at a spend. No second group query exists, and there is no `data:org:read` shortcut.
- **What stays read-only for a viewer.** A preview write, a workflow write (`run_workflow_write`), a logic module, a render and a CSV import. A file upload (SHARE-1b) stays closed here too. SHARE-1c-1 later opened the ask and the spend of an object write. A class B or C action of another source stays closed too.
- **The other readers.** Search, saved views, the timer bell and the file route build their `Viewer` through the same helper. So a row rule binds there too.
- **The flag.** `STUDIO_APP_ROLES_ORGS`, default empty. Off, each viewer has no role and each write answers `read_only`, as today.

**The write-path review (2026-12-23).** The C8 record asks for it before C8b. Its findings bind this slice:

1. **A read role must not widen a write role.** Today a member with a write role that hides `salary` and a second role that reads all may set `salary`. The scope must refuse a changed key that each matching write grant hides. It tests the record before and after the write.
2. **The grants of the installed version bind.** The store reads the `access` of the newest publish. So a publish with no `access` opens each record to a member of an older version. The `Viewer` carries the installed `access` of each object. The store compares it with the stored one in the statement that it runs now. On a difference, each read and write of that member answers `app_changed`. A roll-up or lookup source that differs hides its target.
3. **The installed version binds a write.** The door refuses each body key, line key and object that the installed version does not declare. The text is one. The answer goes through `project_record`, so it holds no address of another member.
4. **An open object gives no write by default.** The role `+editor` above is the rule. The store holds it, not only the door, so it binds a line and a parent too.
5. **A write grant covers each declared action on the object.** A `set` is not a permission. The screen of SHARE-1b says so when the owner picks a role.
6. **A line needs a parent that the member may write.** The check covers each line, also one with no roll-up. A parent that the member only reads refuses the line.

## Done when

R8, two orgs. A member of a mapped `group:<slug>` gets the grant of its role. A member in no mapped subject reads nothing of an object with `access`, and writes nothing. A member who leaves the group loses the rows at the next call. No role comes from a body.

A direct create, update and delete of a mapped member commit, and the audit row names the member. The answer holds only fields of the installed version. A body with a field of a newer version is refused. A role map with an unknown role or group is refused. A case covers each of the six findings above.

The flag off gives the answers of today, also the texts. Fences: `test_studio_row_rules_r8.py`, `test_studio_package_install_r8.py`, and a test that no site builds a `Viewer` with roles outside the one helper

Verify: `uv run pytest tests/unit/test_studio_row_rules.py tests/unit/test_studio_row_rules_r8.py tests/unit/test_studio_package_install_r8.py tests/unit/test_studio_package_viewer_r8.py tests/unit/test_studio_action_door.py -q` on a database, then `ruff` and `mypy` on the changed files.

## Built

**Built (2026-12-23, task 6550), dark behind `STUDIO_APP_ROLES_ORGS`.** One fact for each decision:

- **The one helper.** `package_host/viewer.row_viewer` builds each `Viewer` with roles. The door, search, the saved views, the timer bell, the file route and `run_as_read` call it.
- **The installed access.** `Viewer.installed` holds the grants of the installed version by object name. `studio_access.scope_for` compares the parsed grants with the stored ones. A difference raises `AccessChanged`, and the door answers 409 `app_changed`. The bell and search skip the object. The file route answers 404.
- **The write of a viewer.** The door opens only a direct create, update or delete of an object that a role of the member writes. A click write of a custom screen and a form submit are such writes. So a form submit of a member emits `studio.form.submitted`.
- **A newer version.** A body that names a key of a newer version gets one text. A refusal by a rule of a newer version gets one text too, and it names nothing.
- **The line parent.** `objects_store._check_line_rights` reads each parent of a written line under the org lock. It runs only for a viewer of an install.
- **Still open.** The chat row of the two routes comes with the screen of SHARE-1b, because the parity fence counts the calls of the screen (task 6552). SHARE-1d (task 6598) takes a member who is purged or removed out of each `role_map` of the org.
