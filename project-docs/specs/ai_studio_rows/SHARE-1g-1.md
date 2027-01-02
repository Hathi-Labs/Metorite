# SHARE-1g-1

Tier: HIGH

Gate: AGENT-SAFE. After SHARE-1f-2 and SHARE-3a-3a

## What

🔨 **BUILT, dark behind `STUDIO_APP_ROLES_ORGS` (2026-12-25, task 6601).** It is the server half. No screen and no chat tool calls it yet.

**What the dialog needs from the server.** `GET` and `PUT /studio/packages/{id}/install/roles` give more facts. Each key is added, and none changes. Paths: `package_host/role_facts.py`, `audience.role_reach`, `store.set_role_map` and the two routes of `routes/studio/packages.py`.

- **`map_hash`** is a hash of the scope, the installed version and the stored map.
- **`based_on`** is optional in the PUT. The store compares it with the hash under the row lock, before each other check. A difference is 409 `roles_changed`, and nothing is written. A value that is not 64 hex digits is 422, and a null is such a value. With no `based_on`, the PUT works as before.
- **`can`** is `{"<role>": {"<object>": {verbs, closed, unread, no_new, where}}}`. A line object can also hold `inside` (SHARE-1c-3b). It is `viewer.can_do` for a viewer with only that role, on the version of this install. `where` names the person field of the row rule, or is null.
- **`core`** is true when the app reads CRM records or tasks in any version (`viewer.copy_rule`). An export of another app with no copy mark counts too (BRAIN-9c), and so does a connected service (CONN-1). Then no role writes, and `can` holds no write verb.
- **`changed`** names each object whose roles a newer version changed. The door answers `app_changed` for it, so no role opens it until the install has the new version.
- **`gone`** names each stored role that the installed version does not have. A save with a role of `gone` is 422 `unknown_role`. A save that leaves it out works.
- **`reach`** says for each subject of the map if the role counts. A person gives `{name, opens, reason, studio}`. A team and `org` give `{name, opens, reason, gets, people}`.
- **An agent.** Both routes answer 404 for a dispatched run, an agent and a sandbox.

**A person.** `opens` is true when the person opens the app through THIS install, because no other install gives its roles. `studio` says if the person has AI Studio. It stands beside each reason, because a share alone does not help a person without it. It is null for an account that is not active.

**A team and `org`.** `people` counts the active people of it, and `gets` counts the ones who open the app through THIS install. The owner is in neither. `opens` is true when `gets` is over zero.

The dialog can then say "3 of 12 people". At zero, the reason is the one of the most people. `no_studio` comes first, because then the install reaches somebody.

⚠️ A team or `org` with `gets` at zero has one reason, the one of the most people. The other people can have another.

| Reason | What it says |
|---|---|
| `no_share` | The map is of the private install, and the subject has no share |
| `not_in_team` | The install is of a team, and the subject is not in it |
| `no_people` | The team has no active person but the owner |
| `another_install_in_front` | A wider or an older install wins. A share does not help |
| `no_studio` | The install wins, and only AI Studio is missing |
| `not_active` | The account is not active, or the org has no such member |
| `owner` | The owner opens the app as its owner, so a role changes nothing |
| `app_paused`, `install_paused`, `ended`, `not_live`, `team_gone` | The words of the audience (SHARE-3a-1) |

- `audience.reached` picks the install of each person, by `resolve.order_key`. For a count, `audience.in_front` gives the installs that win by the same order, and `store.read_role_people` finds their people. So this slice holds no second rule of who has an app. A test compares each count with the open route.
- `org_with_feature` of `acb_auth.access` gives the right to AI Studio of the whole org, by `build_access`. A test compares it with `members_with_feature`.
- ⚠️ A display name is text of another person. The answer puts it on one line, cuts it, and gives null for a name with an address. It does not take a hidden character out. The dialog must show it as text, never as HTML.
- The answer names a suspended person too, because the directory of the dialog does not.
- `can` holds keys and no labels. The dialog reads the labels from `GET /studio/packages/{id}/versions/{n}`, with the version of the answer.

**The privacy rules.** Only the owner with `studio:publish` reads a name. The audit row holds counts, and no log line holds a name or an address.

**The locks and the time.** The GET takes no lock. The PUT reads its facts after the commit, so no lock waits for them. When that read fails, the save stands. The answer is then 200 with the map and its `map_hash`. `can`, `core`, `changed` and `reach` are null, and one log line names the kind of the error.

- The org of the test has 5,000 people in 40 teams. The map names 160 people and 40 teams.
- The GET took 140 ms to 1,050 ms, by the load of the box.
- With 200 teams and a million memberships, the GET took up to 2.3 s.
- The PUT held the org lock for about 100 ms at most.
- An app at each cap (50 objects, 60 fields, 16 roles) gives an answer of 700 KB, and `can` takes 230 ms.
- The page of `store.read_audience` holds each named person, because only a person on the page has each team.

**What `can` does not tell** is the list in the docstring of `viewer.can_do`.

⚠️ `can` speaks of one role alone. A person in two roles reads the union of both.

Verify: `uv run pytest tests/unit/test_studio_install_roles_r8.py tests/unit/test_studio_install_rights_r8.py tests/unit/test_studio_package_install_r8.py tests/unit/test_studio_package_viewer_r8.py tests/unit/test_studio_route_gate.py -q` on a database, then `ruff` and `mypy`.

## Done when

R8, two orgs. Of two saves from one read, one writes and one gets 409, also at the same time. An unshare between the read and the save gives 409. A name of org B never shows.

`can` of each role equals what the real door does for a member with that role. The cases are a `where`, a hidden field, append-only, a CRM app and a changed `access`.

`reach` equals the open route. The cases are no share, two teams, a paused org install and a suspended person
