# Package host — every app is a package, arranged around the person (WS-PKG)

> **Product:** Metorite · **Feature:** the package host (the shell registry, installs, slots and the arrangement layer) · **Updated:** 2026-12-07 · **Owner:** vjvarada
> **Status:** 🚧 **IN BUILD.** PKG-1 (the jobs), PKG-2 (the 23 pane links, the 8 preset ids and the 5 card keys) and PKG-3a (`SCOPE_APPS` and `ALSO_SERVES`) are built. PKG-3b (`HREF_FEATURES` and `ALWAYS_ALLOWED`) is built too. None of them changes what a member sees. PKG-4 is built dark: the two tables of §5.1, the key on `apps` and the purge rows. PKG-5a (the manifest model) is built too: the A2 model holds the fields of §3.1, and `validate_manifest` accepts the P0 files. PKG-5b part 1 is built dark: the install store of §5.1 (`gateway/package_host/store.py`) and the one share rule (`gateway/package_host/sharing.py`), which the purge reads. No route calls the store yet. PKG-5b part 2 is built dark: the resolve of §5.2 (`gateway/package_host/resolve.py`) and `GET /shell/manifest`, behind `PACKAGE_HOST_ORGS` (default empty). PKG-6 is built dark: the workbench reads the route through `/api/shell/manifest` (`src/lib/shell/packageManifest.ts`). An org install shows in the sidebar "Apps" section and in ⌘K. PKG-6b (task 1725) is built dark. The bell panel shows one setup row for each install that needs setup. The badge counts it. The bell draws a setup row only when the entry has a valid same-origin `setup_href`. A row without it is dropped from the bell and from the badge, because a row with no next step never clears (PKG-Q11). All apps lists an install pane. The access report no longer calls an install-only slug unmapped. An install pane has no star yet. The gateway accepts only `nav.ts` panes in `pins` and `known` (see the PKG-6 row). Star and hide for install panes moved to task 2195 (PKG-6c). PKG-6c-1 (task 2195) is built dark, in the gateway only. While the flag holds the org, `PUT /auth/me/shell` stores an install href in `pins` and `known` when the viewer's own resolve holds it, and drops it in silence when not. PKG-6c-2 (task 2311) is built dark, on the client only. All apps shows a star on an install pane, and the row menu hides it. The rail and the phone drawer keep an install pane only while the stars keep it. PKG-9 is built dark, in the store only: `remove_install`, `pause_install` and `resume_install` of §5.3. No route, flag or migration calls them yet. PKG-11b-2 is built dark. `packages_store.request_org_approval`, `approve_version` and `reject_version` move `app_versions.review_status` for one version. The routes of WS-STU J2b-1 call them (task 3088), and the org install of PKG-8b needs an approved live version (path A). PKG-11b-1 is not built for now. PKG-7 is built dark: `/auth/me` adds the feature slugs of the installs that the viewer sees to `features` and `features_denied`, while `PACKAGE_HOST_ORGS` holds the org. PKG-10a is built dark, in the store only: `keep_install`, `restore_install`, `expire_due` and `notice_times` of §6.2. The routes of PKG-10d call the first two. PKG-10b is built dark: the daily expiry loop (`gateway/package_host/expiry_loop.py`) calls `expire_due` one time for each org of `PACKAGE_HOST_ORGS`, each in its own `tenant_session(org)`. The flag `PACKAGE_EXPIRY_ENABLED` (default off) gates the start. Only the owner flips it on production. The loop skips an org when the host clock differs from the database clock by more than 5 minutes. PKG-12 is built dark (task 1250): while `PACKAGE_HOST_ORGS` holds the org, the first publish from chat writes the owner's private install with `ends_at` 30 days later. A publish from the IDE writes no end date. A later publish keeps the date that the install holds. The pin of a chat card is not built. PKG-20 is built: appearance follows the member. Mode, density and accent are in `user_settings.appearance` (§9.5), behind `GET` and `PUT /auth/me/appearance`. Both routes ship dark behind `PACKAGE_HOST_ORGS`. PKG-11 is specified in §6 and split into 11a (the store), 11b-1 (the org share) and 11b-2 (the approval writer). PKG-11a is built dark, in the store only: `store.promote_to_group` and `promotion.share_with_people` of §6.2. No route, flag or migration calls them yet. PKG-14a is built dark (task 1252): the `record.field` door of §8.3. `GET` and `PUT` on `/projects/tasks/{id}/package-fields` and on `/crm/<entity>/{id}/package-fields` read and write the values that the viewer sees, behind `PACKAGE_HOST_ORGS`. No UI and no chat tool calls them yet. PKG-Q25 and PKG-Q26 are open, with defaults. PKG-13 is built dark: the table `package_field_value` of §5.1 and its store `gateway/package_host/field_values.py` of §8.3 (migration 366 at build). No route, UI or flag calls the store yet. PKG-17a (the org default, backend only) is built dark: `GET` and `PUT /shell/layout` store the default star set and preset for each role, behind `PACKAGE_HOST_ORGS`. PKG-17b is built dark. The client reads the default through `/api/shell/layout` (`orgLayout.ts`). It uses the default only for a member with no stored choice. The browser keeps a copy of the default for each account. An org with no default keeps a "no default" marker, so it does not wait again. With no copy, the sidebar waits for the default for 1.5 s at most. PKG-17c-1 is built dark: the plumbing of the admin form, with no screen. `PUT /api/shell/layout` passes to the gateway, and `orgLayoutAdmin.ts` reads the default with its faults kept apart, builds the `PUT` body and saves. No page, no nav link and no gateway change. The page is PKG-17c-2. PKG-18a is built dark, on the client only: the Today band, headed "Do first", reads the top five cards of the My Day feed, behind `NEXT_PUBLIC_TODAY_BAND` (default off). Its items hold for the visit, and start again when the member takes in new cards. It adds no route and no migration. PKG-Q14 to PKG-Q18 are open, with defaults. The rest of this spec is not built. PKG-8a is built dark: while `PACKAGE_HOST_ORGS` holds the org, a Studio publish keeps one private install of the owner, with one `nav` entry at `/apps/<package id>` in the sidebar and the phone drawer (§5.5). PKG-8b is built dark (task 1963): `POST /studio/packages/{id}/install` installs a live Studio app for the org or one group, and the org wins (PKG-Q6). §5.5 holds its limits. PKG-14a-2 is built dark (task 2319): a Studio manifest declares an extension field in `contributes.fields`, and `claims_of` makes one `fields` claim for each field (§8.3). PKG-Q29 is open, with a default. PKG-8e is built dark (task 2222): `DELETE /studio/packages/{id}/install` removes an org or group install through `store.remove_install`. Its claims and its extension values go in the same transaction (§5.3). PKG-10d is built dark (task 2949): `POST /studio/packages/{id}/keep` and `.../restore` let the owner keep or restore their own private install, behind `PACKAGE_HOST_ORGS`. The end-date bar (task 2971) and the chat tool of PAR-12 (task 4129) call them. PKG-10e-1 is built dark (task 2972): `GET /studio/packages/{id}/lifetime` gives the owner the state, the end date and the restore time of their private install. It ships behind `PACKAGE_HOST_ORGS`. PKG-10e-2 is built dark (task 2971, PR 2146). The app page draws the end-date bar, and the bar reads that route. PKG-19a-1 is built dark (task 3004): the pure rule and the per-account open counter of the pin suggestion exist. PKG-19a-2 is built dark (task 3005): the one-line pin card sits under the Do first band behind NEXT_PUBLIC_PIN_SUGGEST. The owner approved the captures. PKG-14a-3 is built dark (task 2320). An AFTER DELETE trigger on `pm_tasks` and on each of the four CRM tables deletes the extension values of a deleted record (migration 495). It adds no route, no UI and no flag. The owner chose the triggers for PKG-Q30 (task 2320).

> **STU-CF-1a is built dark (task 5543, 2026-12-07).** The owner of a package can approve their own version in the org install, behind `STUDIO_SELF_INSTALL_ORGS` (§6.2, PKG-Q10). The flag is off.

> **Verified against code on 2026-11-07 at `f2671c706`** for the paths of PKG-8a in §12, at `96c1094c8` for the paths of PKG-8b, and at `1915f2a29` for the paths of PKG-8e. Each other path in §12 was read on `787269f0a`, and the paths of PKG-15a on the branch `pkg15a-extends-resolve`.
> **Board:** WS-PKG in `work_plan.md` §2.1. **Decision:** D147. D12, D49, D87, D89, D111, D127, D136, D141 and D146 bind it.
> **Metorite:** project "Package Host", epic 1234, this spec task 1236. The slices PKG-1 to PKG-20 are tasks 1239 to 1258, in order.
> **Research first:** the comment "Research notes, 2026-11-01" on epic 491, copied into §11.
> **Gate summary:** every slice is AGENT-SAFE. The slices that change what a member sees follow the D145 loop: preview, owner approval, then the gates.

---

## 0. Thesis

The owner wants Metorite to change shape around each organization and each person, and to keep changing as the organization grows. An organization builds throwaway apps, sub-apps, and changes to the apps it has.

**Every app is a package.** Projects, the CRM and Email are packages. A company's "Field visits" app is a package. A board that Mira makes in chat for one week is a package. The shell, the assistant, ⌘K, the bell, Home, search and the MCP door read one run-time registry of installed packages. They stop reading lists that are written in code.

**An install has a scope and a lifetime.** Removal or expiry deletes every contribution of the install at once. So a throwaway app leaves nothing behind.

**A layer arranges the result around the person.** Packages decide what exists. The arrangement layer decides where it goes, for the org, for a team and for one member. The AI suggests a change and gives the reason. It never moves a stable region without a click.

This spec does not add a second app model. It grows the AI Studio package (`ai_studio.md` §3) into the one shape for every app.

---

## 1. Scope and non-goals

### 1.1 In scope

1. **One manifest for built-in apps** (§3). Each built-in app declares its contributions in the Studio manifest shape. Its views stay code.
2. **The run-time registry** (§5): installs, contributions, one resolve call for each viewer.
3. **Scopes and lifetimes** (§6): private, group, organization and system installs, an optional end date, and promotion.
4. **Sub-apps and overlays** (§8): a package that extends another package through slots that the host page declares.
5. **The arrangement layer** (§9): the org default, the team lens and the member overlay, stable and adaptive regions, and suggestions with reasons.

### 1.2 Non-goals

1. **No second plugin runtime.** The registry stores data. It runs no package code.
2. **No customer code in our process.** Member code runs only off the box (D127.2, D130).
3. **No third visibility axis.** Scopes reuse the D12 subject grammar.
4. **No Center.** A team view is a lens (D49, D87).
5. **No app-local look.** A package names no colour, font or pixel size (`ai_studio.md` §1.2).
6. **No move without consent.** The AI never moves a stable region (§9.2).
7. **No schema change for each tenant.** A field extension is a row, never a column (§8.3).
8. **No cross-company marketplace.** That needs its own spec. A `system` install from reviewed repo code is not a marketplace (D187, `agent_sandbox.md` §6.8). **Amended by D207 (2026-11-11) for stages 1 and 2.** `app_marketplace.md` owns the App Store. Each install runs in its own company.
   **D259 (2026-12-08)** also lifts it for community apps and for "Load from GitHub" (`app_store.md` §13).

---

## 2. Terms

| Term | Meaning |
|---|---|
| **Package** | One versioned manifest: what an app is and what it adds. `ai_studio.md` §3.6 holds the Studio layers |
| **Install** | One package version, installed at one scope, with an optional end date |
| **Contribution** | One thing an install adds at one point, such as a ⌘K job or a Home card |
| **Point** | A named kind of contribution (§4) |
| **Slot** | A named place on a host page that a package may fill (§8) |
| **Scope** | Who sees an install: `private`, `group:<slug>`, `org` or `system` |
| **Lifetime** | The optional `ends_at` of an install |
| **Overlay** | An install that changes another package within the change points it allows (§8.4) |
| **Arrangement** | The order and placement of contributions for one viewer (§9) |

---

## 3. One manifest for every app

### 3.1 The rule

**D257 (2026-12-05).** ONT-3e of `company_model.md` adds the field `company_type` to each object of a manifest, read by the one validator. It is a field of the `objects` section, not a second manifest.

**One manifest, one schema, one validator.** The A2 schema of `ai_studio.md` holds the Studio fields: objects, actions, views, workflows and skill. This spec owns the fields below. The A2 validator checks both halves.

| Field | Owner | Meaning |
|---|---|---|
| `kind` | this spec | `system` for a built-in app, `studio` for a Studio package |
| `contributes` | this spec | The contributions, keyed by point (§4). It grows the `shell` block of `ai_studio.md` §3.6 |
| `extends` | this spec | The id of the host package, for a sub-app or an overlay |
| `slots` | this spec | The slots that this package's pages declare (§8.1) |
| `needs` | this spec | The connections, features and packages that this package needs (§5.4) |
| `overrides` | this spec | The changes an overlay makes (§8.4) |
| `objects`, `actions`, `views`, `workflows`, `skill` | `ai_studio.md` | Unchanged |

**A2 is built** (#1562). The model and `validate_manifest` are in `packages/acb_common/acb_common/studio_manifest.py`. The JSON Schema is `studio_manifest.schema.json` beside it, and the TypeScript twin is `lib/studio/manifest.ts`. The model refuses an unknown key, so PKG-5a added the fields of this table to that one model. Do not write a second model.

**The P0 files hold fragments.** Each file of §3.3 holds the `contributes` block of one built-in app. `shell_manifest.py` (PKG-1) reads the files and checks only what the loader needs. Since PKG-5a, `validate_shell_manifests()` runs `validate_manifest` on the fragments too, and the loader keeps only the file read.

### 3.2 A built-in app

A built-in app is a **system package**. It ships in the repo and in the release. Its views are code, so its manifest has no `views` block. Every other contribution is data.

```json
{
  "studio": 1,
  "kind": "system",
  "id": "projects",
  "name": "Projects",
  "contributes": {
    "nav": [{"href": "/projects", "label": "Projects", "icon": "FolderKanban", "team": "across", "feature": "projects", "launch": "live"}],
    "jobs": [{"id": "capture", "label": "New task", "words": ["task", "todo"], "href": "/projects?do=capture", "icon": "CirclePlus"}],
    "search": [{"source": "projects.tasks"}],
    "needs": [{"provider": "projects.assigned_overdue"}],
    "cards": [{"key": "today"}],
    "agent": "projects-assistant"
  },
  "slots": [
    {"id": "task.panel", "kind": "record.panel", "record": "task"},
    {"id": "task.actions", "kind": "record.action", "record": "task"}
  ]
}
```

The example shows the shape, not the final schema. PKG-1 to PKG-3 move each real list into these files.

### 3.3 Where the files live

**One source file per app, in one folder.** The source is JSON in `packages/acb_common/acb_common/app_manifests/shell/<app>.json`. Python reads it at import. A script writes a generated TypeScript copy for the workbench, and a test fails when that copy is stale. This is the lockstep pattern of `test_genui_catalog_lockstep.py`, with one source in place of two hand-kept lists.

---

## 4. Contribution points

Each point keeps the seam that owns it today. Only the place where the seam reads its list changes.

| Point | What it adds | Consumer seam (origin/main) | Conflict rule |
|---|---|---|---|
| `nav` | A sidebar entry | `visibleSections` in `lib/nav.ts` | One owner for each `href` |
| `page` | A routed page of blocks | The Studio renderer (`ai_studio.md` D1) | One owner for each route |
| `jobs` | A verb in ⌘K "Do" | `lib/shell/registry.ts`, `routes/shell/intent.py` | One owner for each job id |
| `search` | Records in Find and in `search_company` | `retrieval/sources.py`, `routes/shell/search.py` | One owner for each source id |
| `needs` | A bell item | `routes/shell/needs.py` `register(Provider)` | `register` refuses a duplicate today |
| `cards` | A Home card | `lib/shell/presets.ts`, `routes/admin/me.py` | One owner for each card key |
| `skill` | A tool pack | `acb_skills/tool_packs.py`, then `ai_studio.md` F3 | One owner for each pack id |
| `actions` | Catalog rows | D136 manifests, `GET /studio/actions` (B1) | One owner for each action id |
| `triggers` | A workflow start on an event | `ingestion/event_hooks.py` | Many listeners are allowed |
| `agent` | The dock agent on a page | `pane.agent`, `lib/shell/assistant.ts` | One for each page |
| `slot` | Content in a host slot (§8) | The host page | The host declares the limit |
| `fields` | Fields on a host record (§8.3) | The field layer (PKG-13) | One owner for each field key |
| `settings` | A section in Settings | `personalization.md` §12.6 | One owner for each section id |

**The `channels` point (`whatsapp_bots.md` §7.2, planned with `ai_studio.md` O6) is named here and is not in the table above.** It holds a bound claim: an admin act writes it, so it is no manifest claim. A publish keeps it while the manifest still declares the purpose. `GET /shell/manifest` never returns it. The store refuses a second claim of one number and purpose under the org lock. The point joins the table and the CHECK in the slice that builds it.

**The `nudges` and `insights` points (HX-0, task 3590) are named here and are not in the table above.** The table lists the points that the registry holds, and the CHECK of `package_contribution` (`package_contribution_point`, migration of PKG-4) holds the same 13. `tests/unit/test_package_registry_r8.py` keeps the two equal. The two new points join the table in the slice that builds their consumer, with a migration that widens the CHECK (expand only, R6). `proactive_loop.md` §6 owns the fields of a finding and of a kind.

- `nudges` adds a kind of finding that asks the member to act. Its consumer seam is the provider registry of `routes/shell/feed.py` (`my_day_feed.md` §4.1), then Reach (`proactive_reach.md`). The conflict rule: one owner for each kind id.
- `insights` adds a kind of finding that states a fact, with no act due. Its consumer seam is the same registry, in the group "For your information". The conflict rule: one owner for each kind id.

The envelope of a claim:
- The claim key is the `kind` id. Two kinds with one id fail at install, as §4 says.
- A `nudges` kind has a group of Now, Needs you or Ready for you. An `insights` kind has the group "For your information", and its `reach_class` is `brief` at most.
- A declaration with no `fixtures` fails at install. A declaration with no `reach_class` gets `none`, so the kind never leaves the app.
- A claim adds no code. The `source` names a provider that already exists, a job kind or a connection.
- Delivery checks `visibility_scope` of each finding again (`proactive_loop.md` §6.4 and §8.4). The install check does not replace it.
- Fence: `tests/unit/test_finding_contract.py` (LOOP-7, task 3447) checks a declaration and its fixtures. Until the points join the registry, this section is advisory (R7).

**A duplicate claim fails at install,** not at render. The install refuses with the point, the key and the package that holds it. This is the Cordis rule: "declaring a slot is claiming it".

**Claim overlap.** Two claims on the same point and key conflict when their scopes overlap:
- A new `org` claim conflicts with the org claims and the group claims on the same key.
- A new `group:g` claim conflicts with the claims of group g and with org claims.
- A new private claim of member u conflicts with the private claims of u, with org claims, and with claims of the groups of u.
- Any claim conflicts with a key that a system package holds.
- `triggers` allows many claims. `slot` allows many claims in PKG-5b, and PKG-14 enforces the limit that the host declares.
- Two claims of installs of the same app never conflict, at any scope. Ben can install the app Q privately, and an admin can then install Q for the org. The resolve shows one of the two (§5.2).

**The org wins (PKG-Q6, decided by the owner on 2026-11-07, task 1246).** A private claim never blocks an org or a group install. The org or group install goes in, even when the private install of a different app holds the key. The resolve then shows the org or group claim to each viewer in place of the private claim (§5.2). The member still reaches the private app from the Studio library.

So the overlap is one-sided on purpose. An org or group claim blocks a later private claim, and a private claim blocks no later org or group claim. `OVERLAP` in `gateway/package_host/store.py` holds the rule. Fences: `tests/unit/test_package_host_store_r8.py` (the overlap cases) and `tests/unit/test_studio_package_install_r8.py`.

**A member of a group is an active member.** The rule is the one group query, `_MY_GROUPS_SQL` in `routes/projects/core.py`. It counts a row of `org_group_member` only when `app_user.status = 'active'`. The remove route keeps those rows for a removed member. So a group claim does not block the private claim of a removed member. The store reuses that query and keeps no copy.

Each claim that exists holds its key, also a claim of a paused or archived install, until the disposal of §5.3 deletes it.

**A kept key stays its own (PKG-8b fix round 1).** Under PKG-Q6 a wider install can take the key of a private install. That private install must still move to a new version, or its owner could not publish again. So `store.set_version` checks the overlap only for a claim whose point and key the install did not hold before the move.

A kept claim stays, and the resolve shows the wider claim in its place (§5.2). A new key meets the full overlap, as at install. Every claim still meets the system keys. Fences: `tests/unit/test_package_host_store_r8.py` (`test_r8_a_kept_key_moves_and_a_new_key_meets_the_overlap`) and `tests/unit/test_studio_package_install_r8.py` (a publish after a wider install took the key).

**The store checks these rules at install time only.** A later group join or a later share can still put two claims of one key in front of one viewer. §5.2 picks one winner.

---

## 5. The registry

### 5.1 Two tables

**The tables hold installs and contributions, never a manifest.** A Studio package is a row of `apps` (`114_custom_apps.sql`), and its versions are rows of `app_versions`. A system package is a file of §3.3. System packages have no rows here. The migration is `infra/postgres/NNN_package_registry.sql`, with the number taken at build time (R1).

**A system package may hold one `apps` row (OPM-1b, task 4609).** The row is the anchor of the Studio objects of the package, because `studio_objects` needs an `apps` row. It is one row for each org, with `format = 'manifest'`. Its owner and its slug are `system:<id>`, as `system:crm`. `packages_store.ensure_system_package` is its one writer. The row has no install and no contribution, so these two tables still hold no row of a system package. No member route makes an owner with the prefix `system:`. The admin list and the admin delete leave such a row out. Fences: `tests/unit/test_crm_product_owner.py`, `tests/unit/test_crm_product_r8.py`.

**`package_install`**: one row for each install of one Studio app at one scope.

| Column | Type and rule |
|---|---|
| `organization_id` | `uuid NOT NULL`, the tenant default and FK of `315_brief_runs.sql` |
| `id` | `uuid NOT NULL DEFAULT gen_random_uuid()`, the primary key |
| `app_id` | `uuid NOT NULL`. FK `(organization_id, app_id)` to `apps (organization_id, id)`, `ON DELETE CASCADE` |
| `version` | `int NULL`, an `app_versions.version` of the app. NULL means the owner's working draft |
| `scope_kind` | `text NOT NULL`, CHECK in `private`, `group`, `org` |
| `scope_subject` | `text NOT NULL`. The owner's email for `private`, `group:<slug>` for `group`, and `org` for `org` |
| `installed_by` | `text NOT NULL`, CHECK `installed_by = lower(installed_by)` |
| `ends_at` | `timestamptz NULL`. NULL means the install does not expire |
| `state` | `text NOT NULL DEFAULT 'active'`, CHECK in `active`, `paused`, `archived` |
| `archived_at` | `timestamptz NULL`. CHECK: it is set when, and only when, `state` is `archived` |
| `run_as` | `text NULL`. The member that a run with no viewer runs as (`ai_studio.md` B6 and B6a). NULL means no such run, so the run fails closed. CHECK: a lower-case address, with no `system:` or `group:` prefix |
| `run_as_set_by`, `run_as_set_at` | `text NULL` and `timestamptz NULL`. The member who changed `run_as` last, and the time. CHECK: both or neither, a lower-case `run_as_set_by`, and a set `run_as` has both |
| `created_at`, `updated_at` | `timestamptz NOT NULL DEFAULT now()` |

Constraints and indexes of `package_install`:
- `UNIQUE (organization_id, id)`, the target of the child FK.
- `UNIQUE (organization_id, app_id, scope_kind, scope_subject)`. One app has one install at each scope.
- CHECK `version IS NOT NULL OR scope_kind = 'private'`. Only the owner runs a draft.
- CHECK on `scope_subject`: `org` for `org`, a `group:` prefix for `group`, and a lower-case address for `private`. The address has the email shape of the CHECK in `272_knowledge_pages.sql`: one `@` and no whitespace. It has no `group:` prefix.
- CHECK `scope_kind <> 'private' OR installed_by = scope_subject`. The owner of a private install made it, so the purge finds each row of a member.
- A partial index on `(organization_id, ends_at) WHERE ends_at IS NOT NULL`, for the expiry job.
- Migration 439 (at build, B6a) adds the three `run_as` columns, with the CHECKs `package_install_run_as_member` and `package_install_run_as_stamp`. The migration adds no default and no backfill.

**`package_contribution`**: one row for each claim of one install at one point (§4).

| Column | Type and rule |
|---|---|
| `organization_id` | `uuid NOT NULL`, the tenant default and FK |
| `install_id` | `uuid NOT NULL`. FK `(organization_id, install_id)` to `package_install (organization_id, id)`, `ON DELETE CASCADE` |
| `point` | `text NOT NULL`, CHECK in the 13 points of §4 |
| `key` | `text NOT NULL`, the key that the point's conflict rule names (an `href`, a job id, a card key) |
| `payload` | `jsonb NOT NULL DEFAULT '{}'`, CHECK `octet_length(payload::text) <= 65536` |
| `position` | `int NOT NULL DEFAULT 0` |

The primary key is `(organization_id, install_id, point, key)`.

**`package_field_value`**: one row for each value of one extension field on one host record (§8.3, PKG-13).

| Column | Type and rule |
|---|---|
| `organization_id` | `uuid NOT NULL`, the tenant default and the inline FK of 324, with REFERENCES before DEFAULT |
| `install_id` | `uuid NOT NULL`. FK `(organization_id, install_id)` to `package_install (organization_id, id)`, `ON DELETE CASCADE` |
| `record_kind` | `text NOT NULL`. CHECK on the shape `^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)?$`, at most 64 characters. `HOST_RECORD_KINDS` in `field_values.py` holds the list |
| `record_id` | `uuid NOT NULL`, the id of the host row |
| `field_key` | `text NOT NULL`. CHECK on the field key pattern of `studio_fields` |
| `field_type` | `text NOT NULL`. CHECK in the 16 types of `studio_fields.FIELD_TYPES` |
| `value` | `jsonb NOT NULL`. CHECK `octet_length(value::text) <= 65536` |
| `created_at`, `updated_at` | `timestamptz NOT NULL DEFAULT now()` |

The primary key is `(organization_id, install_id, record_kind, record_id, field_key)`. An index on `(organization_id, record_kind, record_id)` serves the read of one host record. The table has no column that names a member, so the member purge has no row for it. Org deletion cascades. `gateway/package_host/field_values.py` is the one writer.

**`app_grants` is tenant-scoped.** The generated phases scope it. Lines 106 and 107 of `infra/postgres/generated/04_policies.sql` enable and force row level security on it. Line 109 adds the policy `app_grants_tenant_isolation`. `tests/unit/test_package_host_store_r8.py` confirms it on a real database (PKG-5b part 1).

**The install store.** `gateway/package_host/store.py` is the one writer of both tables (PKG-5b part 1). `store.set_run_as` (B6a) is the one writer of the three `run_as` columns, under the org lock. It checks only that the app exists in the bound org, has `format = 'manifest'`, and is not archived. It reads that row of `apps` and never writes `apps`, because `gateway/studio/packages_store.py` owns those rows. The check "may this member use this app" belongs to the install routes of PKG-8 and PKG-12.

**Both tables** take the ENABLE, FORCE and policy block of `312_jobs.sql`, in DO blocks, through the `get_db()` seam (R5).

**`apps` gains one key.** The migration adds `UNIQUE (organization_id, id)` to `apps`, so that the composite FK can point at it. `id` is the primary key already, so no row can break it. This is an expand step (R6).

**`apps.organization_id` joins the numbered ladder.** A fresh ladder database has no `apps.organization_id`, because only the generated phases add it (H-104). So the migration first adds the column to a database that does not have it, as 209 and 223 do. Production has the column, and that step does nothing there.

Five decisions that the columns carry:
1. **`needs_setup` is not stored.** The resolve computes it from the needs (§5.2 step 4), so it can never be stale.
2. **The scope grammar is D12's.** The code that writes a row (PKG-5b and later) passes each `scope_subject` through `normalize_grant_subject`. That function is in `acb_auth/permissions.py`. Do not copy it.
3. **A share with named people stays `private`.** The people get rows in `app_grants`, the sharing table of `114_custom_apps.sql`. So `apps.visibility = people` maps to a private install plus grants. The resolve (PKG-5b) shows a private install to its owner and to each grantee. `gateway/package_host/sharing.py` holds the one rule of a grantee. A grant counts only when all three tests hold:
   - Its subject is an email address, with an `@`. So a grant to `agent:<name>` or `agents:*` shares nothing.
   - Its subject is not the owner, in any case.
   - The owner made it: `lower(granted_by) = installed_by`. A consent row names the member who consents as `granted_by`. So a consent row shares nothing, and a share by another owner of the app shares nothing.

   **No route writes an `app_grants` row for a Studio package today.** `routes/apps/grants.py` serves App Workshop apps only. Its `get_app_or_404` calls `load_app`, which skips `format = 'manifest'`, so each grant route answers 404 for a Studio package. PKG-11, the promotion path of `ai_studio.md` J2, owns the writer of a share.

   **A requirement on that writer.** `upsert_app_grant` of `grants.py` runs `ON CONFLICT (app_id, subject) DO UPDATE SET role = excluded.role`. So it keeps the first `granted_by`. A share by the owner that lands on an existing row then fails the third test. That row can be a consent row of a colleague, or a grant of another editor.

   So the writer of PKG-11 sets `granted_by` to the sharer on a conflict, or the rule changes in the same slice. `hardening_backlog.md` PK-7 tracks it. PKG-11a meets it with its own statement in `package_host/promotion.py`, which sets `granted_by` on a conflict and keeps the role and the consent hash. It does not call or change `grants.py`.
4. **A duplicate claim is refused in code, not by an index.** Some points allow many claims (`triggers`, `slot`), and a private claim conflicts only with what its owner sees. PKG-5b checks the claims of §4 in the install transaction, under `pg_advisory_xact_lock` on the organization.
5. **A purge deletes a private install of the member only when nobody else sees it.** Nobody else sees it when no `app_grants` row of its app passes the three tests of decision 3. A consent row of a colleague fails test 3, so it keeps no install. Its contributions go by the cascade. A private install that the member shared with named people stays, and the purge counts it (decision 3). An org or group install that the member made stays too, and the purge counts it. This follows the rule of `routes/admin/members.py`: "purge the person, keep their work". The purge clears `run_as` of each install of the org that names the member, through `store.set_run_as`, with one audit row for each install (`ai_studio.md` B6b).

### 5.2 One resolve call

`GET /shell/manifest` returns the resolved contributions for the viewer:

1. Start with the system packages from code.
2. Add the org installs, the group installs of the viewer's groups, and the viewer's private installs.
3. Drop each contribution whose feature the viewer does not hold. The one entitlement seam decides (`acb_auth/permissions.py`).
4. Mark each install whose `needs` fail as `needs_setup` (§5.4).
5. Apply the arrangement (§9).

The workbench caches the answer through `useCachedResource`. A change to an install bumps a version, and the cache reads again.

**Response shape.** The response is `{"version": <content hash>, "contributions": {<point>: [{"key", "source": "system"|"org"|"group"|"private", "install_id": <uuid or null>, "needs_setup": bool, ...payload fields}]}}`. An entry of an install whose manifest has `extends` also carries `"extends": "<host id>"` (PKG-15a, §8.2). Only those entries carry it.

**Version.** `version` is a hash of the resolved content, so it needs no column. It is an ETag. The workbench reads it again within 10 seconds, so a paused install disappears in time (J3).

**Step 1.** The system points are `jobs`, `nav` and `cards`. A job has its `id` as its key. A nav entry has its `href`, and a card has its `key`. `load_contributes()` in `acb_common/app_manifests/shell_manifest.py` reads them, each with its feature.

**Step 2.** The resolve drops a paused, archived or expired install (`ends_at` in the past). It also drops each install whose app has `apps.status = 'archived'` or a value in `apps.paused_at` (`ai_studio.md` J3a). A draft install (`version IS NULL`) shows to its owner only.

**Step 2, private installs.** A private install shows to its owner. It also shows to each `app_grants` grantee that passes the three tests of §5.1 decision 3. It still shows to the grantees after its owner leaves the org.

**Step 2, one app.** One viewer can see two installs of the same app, because their claims never conflict (§4). The resolve shows one of them: the install of the widest scope. Org comes first, then group, then private. Two installs of one kind, such as two groups, follow the order of the next paragraph.

**Step 2, one key.** One viewer can also see two claims of one key by two different apps. Four paths reach this: a member in two groups, a grantee of a shared install, a later group join, and a later share. The store checks §4 only at install time, so the resolve must still pick one winner. The order is org, then group, then private. Then the older `created_at` of the install wins, and then the lower `id`.

**Step 3.** A contribution names its feature in `payload.feature`. A contribution with no feature shows to every member, as an unknown href does in the system gates.

**Step 3, a limit of the order (PKG-8b).** The resolve picks the winner of a key before it drops a claim for its feature. So an org or group claim that the viewer may not see still hides the private claim of the viewer on that key. The viewer then sees no entry at that key. Under PKG-Q6 this can happen only when the two claims name different features. The claims of a Studio app all name `studio`, so it does not happen today.

**Step 4.** In PKG-5b, a need is `{"feature": "<slug>"}` or `{"package": "<manifest id>"}`. Any other shape counts as unmet, so the install shows its setup card (fail closed). A feature need is met when `user.can_use_feature(slug)` holds. A package need is met when a system or Studio package with that id is visible to the viewer.

**Step 4, the source.** The resolve reads the needs from the manifest of the installed version (`app_versions.manifest`), or from `apps.manifest` for a draft. A connection need belongs to a later slice, the connection check of `ai_studio.md` I1.

**Step 5.** The arrangement (§9) is not in PKG-5b. PKG-5b orders by `position`, with the key as the tie-break.

**PKG-5b part 2 records four rules.** `gateway/package_host/resolve.py` holds them, and the tests of §14 fence them.

- **(a) A system entry.** It holds `key`, `source` `system`, `install_id` null, `needs_setup` false, `feature` and `package`, and no payload. The system entries come first in a point, in the order of `load_contributes()`. The claims of installs follow, by `position` and then by key. A key that a system package holds stays with the system package.
- **(b) The version.** It is the first 16 hex digits of the SHA-256 of the canonical JSON (sorted keys, compact separators). It covers the entries of the viewer only, so a private install of another member never moves it. The route sends it as `ETag: "<version>"`, and answers 304 when `If-None-Match` names it. `Cache-Control` is `private, no-cache`.
- **(c) A package need.** A system package or an install that this viewer sees meets it, and nothing else does. An install whose version has no row in `app_versions` has no manifest, so its needs fail closed.
- **(d) The switch.** `GET /shell/manifest` answers 404 for an org outside `PACKAGE_HOST_ORGS`, and it opens no session. `gateway/package_host/flags.py` is the one reader. The org is the bound session, and the viewer is `user.email`.

**The read of a viewer (WS-STU J2a).** `resolve.visible_installs` is the one install read of this resolve and of `package_host/viewer.py`, which `ai_studio.md` §14 J2a owns.

### 5.3 Disposal

**Removal deletes the install row in one transaction, by `install_id`, and the FK cascade of `324_package_registry.sql` deletes every contribution of it.** No point keeps a list of its own, so no point can keep a stale row. `store.remove_install` is the one path, and the expiry job of PKG-10 calls it at the end of the 30 days in the archive. **A pause is a state, not a removal.** `store.pause_install` moves one install from `active` to `paused`, and `store.resume_install` moves it back. A paused install keeps its claims and their keys (§4). The resolve hides it at the next read, because it shows only `active` installs (§5.2 step 2). The kill switch of `ai_studio.md` J3a (built dark) calls `pause_install` for each install of the package, and J3a owns the stop of new actions. It also stamps `apps.paused_at`, and the resolve drops each install of a paused app (§5.2 step 2). Each function takes the lock of `install` and works only in the bound org. The routes of PKG-8, PKG-12 and J3 decide who may call it.

**What a removal deletes (PKG-8e).** `remove_install` deletes one row of `package_install`. Two FK cascades delete the rest in the same transaction:
1. Each claim of the install in `package_contribution` (`package_contribution_install_fk`).
2. Each extension value of the install in `package_field_value` (`package_field_value_install_fk`, PKG-13).

The store keeps no copy, and `remove_install` does not call `field_values.delete_values`. That function deletes the values of one host record (PKG-14). A slice that must keep the claims or the values, such as a snapshot of MKT-7, reads them in the same transaction before the call to `remove_install`. In the uninstall route, that point is in `studio_app.remove_scope_install`, between `store.install_at_scope` and `store.remove_install`.

### 5.4 Needs

A package names what it needs: a connection, a feature, or another package. A missing need puts the install in `needs_setup`. The install shows one setup card, which links to the place that fixes it. It never shows an error. This is the Cordis `PENDING` state, and `ai_studio.md` I1 uses it for connections.

### 5.5 A Studio app in the sidebar and in ⌘K (PKG-8a to PKG-8c)

**A publish keeps one private install of the owner.** While `PACKAGE_HOST_ORGS` holds the org, `POST /studio/packages/{id}/versions` keeps the install in the session of the publish, after the sync of the objects. The first publish writes it through `store.install`. A later publish moves it through `store.set_version`, which replaces its claims and keeps its state. The version is the published number. The first publish from the IDE writes `ends_at` NULL. The first publish from chat writes `ends_at` 30 days out (PKG-12). A later publish never changes `ends_at`. With the switch off, a publish writes no install.

**The install claims one `nav` key, `/apps/<package id>`.** The payload holds `href`, `label` (the manifest name), `icon` and `feature`. When the manifest has a `purpose`, the payload also holds it as `description`, at most 280 characters (STORE-1, task 5573). The icon is `Boxes`, the icon of a package card in the Studio library. The feature is `studio`, the gate of the app page. `gateway/package_host/studio_app.py` builds the claim.

**The jobs of the manifest (PKG-8c).** Each `shell.jobs` item with a verb and a view adds one `jobs` claim to the same install. The key is `<package id>:<view>`. The payload is `label` (the verb), `href` and `feature` (`studio`). The `href` is `/apps/<package id>`, from the helper of the `nav` claim. The ⌘K "Do" group shows the job through `installJobs`, with the app name in the hint. A job only opens the app.

**The limits of the jobs.** Two jobs on one view would make a `duplicate_claim`. So the first stays and the rest are dropped. At most 20 jobs go in, and a malformed item is skipped. If a system job holds the key, the store refuses the publish with `claim_taken`, and nothing is written. A viewer who is not the owner sees the job and meets the empty state of the app page until J2 (task 1200). A job that runs an action, and a `?view=` link, are later slices.

**The href decision.** The app page is `/studio/package-preview?pkg=<id>`. The workbench drops an install entry whose href a system pane owns (`systemOwns` in `packageManifest.ts`), and `/studio` is a system pane. So the entry uses `/apps/<id>`, which no system pane owns. The route `app/apps/[id]/page.tsx` sends a package id to the app page with a server redirect, and any other id gets 404. The shell manifest `studio.json` gates `/apps` on `studio`, so the nav map and the access map agree.

**A limit of the redirect.** After the redirect, the sidebar marks Studio as the open pane, not the entry of the app. A later slice can draw the app page at `/apps/<id>` itself.

**Both navs and no reload (fix round 1).** The desktop sidebar and the phone drawer get the entries from one hook, `useInstallNav` in `lib/shell/packageManifest.ts`. A Studio write of the assistant reads the manifest again at once (`useLiveRefresh(refreshManifest, "studio")`). A delete on the app page drops it through `forgetPackage`. The delete dialog names the owner's own entry once ("Its entry in your sidebar goes too.") and counts only the installs that reach other members. The server counts the entry itself, as `own_entries` of the delete preview: an active private install of the owner, so a paused or archived install is no entry (fix round 2). The shell modules of every page import no component. So `PROJECTS_CHANGED_EVENT` lives in `lib/projectsEvents.ts`, and `liveRefresh.ts` does not pull the chat renderer into the shell.

**Three limits of PKG-8a.**
1. There is no backfill. An app that the owner published before `PACKAGE_HOST_ORGS` held the org gets its entry at its next publish. PKG-8b does not build the backfill, because it writes installs in live orgs. No slice owns it yet.
2. A publish with the switch off writes nothing. So an install from an earlier publish stays at its old version and its old label until a publish with the switch on.
3. A publish brings back an install that the disposal of PKG-9 removed. This holds until PKG-9 decides the rule of its route.

**The lock order.** A publish holds the `apps` row `FOR UPDATE`, then the org lock of `objects_store`, then the org lock of the install store. A second caller of the install store that does not hold the `apps` row must lock it first. Else the FK check of its INSERT can wait for a publish that waits for it.

The install route of PKG-8b is that caller. It locks the row `FOR KEY SHARE` through `studio/packages_store.lock_for_install` before it calls the store. Fence: `tests/unit/test_studio_package_install_r8.py` (the install waits for the row, and it does not hold the org lock while it waits).

**A refusal rolls the publish back.** A 409 or a 422 of the store is `exc.detail_for(user.email)` and nothing else.

**An org or group install (PKG-8b).** `POST /studio/packages/{id}/install`, with the body `{"scope": "org"}` or `{"scope": "group:<slug>"}`, installs the live version of a package for the whole org or for one group. The scope comes from the body. The member and the org come from the session. The route checks in this order:

1. The switches `STUDIO_ORGS`, then `PACKAGE_HOST_ORGS`. An org outside either gets 404, and no session opens.
2. The id, the body (at most 4 KiB, else 413) and the owner. Another member, another org and an App Workshop app get 404. Until J2, only the owner of the package calls the route.
3. The scope and the version. A value other than `org` or `group:<slug>` is 422 `bad_scope`. The case does not matter: `Org` and `GROUP:Ops` fold to `org` and `group:ops`. The private install comes with each publish (PKG-8a). An optional `version` must be a whole number from 1, else 422.
4. The right of §6.1. Each scope needs `studio:publish`, because D180.3 says that this verb gates the share to others. The check fails closed. Else the answer is 403 `forbidden`, and the route locks nothing and writes nothing.
5. The group. A group install needs a group of that name in the bound org (`store.group_exists`), else 403 `unknown_group`. The caller does not need to be a member of the group.
6. The row lock. `lock_for_install` holds the `apps` row `FOR KEY SHARE` and reads `apps.live_version`. A missing or archived package is 404. A package with no live version is 409 `not_published`. A `version` that is not the live version is 409 `version_changed`, with `live_version`, and the route writes nothing. This is the `based_on` idiom of STU-G1c.
7. The install, through `studio_app.keep_scope_install`: `store.set_version` first, then `store.install`, with the claims of `claims_of`. A new install is 201, and a move is 200. A refusal of the store is 409 or 422 with `detail_for` of the member.
8. The audit row. One `app_audit` row of kind `action`, op `package.install`, goes in the same transaction (`record_app_audit_in`). It names who, the scope kind, the scope and the version, and whether the call made the install. It needs no migration and no new kind.

**A later publish does not move an org or group install.** The publish moves only the private install of the owner. The holder approves a new version with a new call, which moves the install and rewrites its claim (200).

**Three limits of PKG-8b.**
1. **A viewer who is not the owner meets 404.** An org or group install shows the sidebar entry to each viewer. But `/apps/<id>` redirects to the app page, and `GET /studio/packages/{id}` serves the owner only. Read access for viewers belongs to J2 (task 1200).
2. **The uninstall is PKG-8e.** See the next paragraph.
3. **No UI and no chat tool.** No workbench page and no chat tool calls the route yet. So the chat-parity fence counts no new row.

**An org or group uninstall (PKG-8e, task 2222).** `DELETE /studio/packages/{id}/install`, with the body `{"scope": "org"}` or `{"scope": "group:<slug>"}`, removes the install of a package at that scope. The scope comes from the body. The member and the org come from the session. The route checks in this order:

1. The switches `STUDIO_ORGS`, then `PACKAGE_HOST_ORGS`. An org outside either gets 404, and no session opens.
2. The id, the body (at most 4 KiB, else 413) and the owner. Another member, another org and an App Workshop app get 404. Until J2, only the owner of the package calls the route.
3. The scope, as at install (`studio_app.install_scope`). Another value is 422 `bad_scope`. A private install goes with the delete of the package.
4. The right of §6.1. The right of the install is the right of the uninstall: `studio:publish`. The check fails closed. Else the answer is 403 `forbidden`, and the route opens no second session and writes nothing.
5. The removal, in one session, through `studio_app.remove_scope_install`. `store.install_at_scope` takes the org lock of the install store and finds the install. Then `store.remove_install` deletes it, and the cascades of §5.3 delete its claims and its values. No install at the scope is 404 `install_not_found`, and the route writes nothing.
6. The audit row. One `app_audit` row of kind `action`, op `package.uninstall`, goes in the same transaction. It names who, the scope kind, the scope and the version.

The answer is 200 `{"install": {...}, "removed": true}`. The nav entry and each job of the install leave every member in scope at the next read of the resolve. A private install of another app whose key the org or group claim held shows again to its owner (PKG-Q6, §5.2).

**Three decisions of PKG-8e.**
1. **No group check.** The route does not call `store.group_exists`. So an install of a group that an admin deleted later can still go.
2. **No `apps` row lock.** The DELETE, its cascades and the audit INSERT check no foreign key to `apps`. So the route never waits for a publish while it holds the org lock, and it needs no `lock_for_install`.
3. **No MCP or chat tool.** As in PKG-8b, the route is not in `MCP_WRITE_ROUTES`, and no chat tool or UI calls it. So the chat-parity fence counts no new row.

---

## 6. Scopes and lifetimes

### 6.1 Scopes

| Scope | Who sees it | Who installs it |
|---|---|---|
| `system` | Every member with the feature | The release |
| `org` | Every member with the feature | A holder of `studio:publish`, one approved version (`ai_studio.md` J2). Built in PKG-8b: `POST /studio/packages/{id}/install` with `{"scope": "org"}`. Since J2b-1 the route installs only an approved live version, and else it asks (202). The owner asks. A holder of `studio:publish` reads the full manifest and approves one version (D180). A diff of two versions comes later |
| `group:<slug>` | The members of the group | A holder of `studio:publish`, for a group that exists in the org (D180.3). The holder need not be a member of the group. Built in PKG-8b: the same route with `{"scope": "group:<slug>"}`. For a promotion (PKG-11a), the owner must be a member of the group (D180 item 3). `store.promote_to_group` is built dark |
| `private` | One member | Any member with `feature:studio`. Built in PKG-8a: each publish keeps it. A share by name needs `studio:publish` (D180 item 3). PKG-11a built `promotion.share_with_people` dark. WS-STU J2b-2 built its route dark: `POST /studio/packages/{id}/share` with `{"people": [...]}` (`ai_studio.md` §14 J2b-2). WS-STU J2b-5 built the per-person unshare dark: `DELETE /studio/packages/{id}/share/{email}` and `promotion.unshare_person` (`ai_studio.md` §14 J2b-5) |

**How PKG-8b reads the table (fix round 1).** D180.3 in `work_plan.md` §3 says that `studio:publish` gates the share to others. A decision of §3 wins over the older text of this table. So the check for each scope is `user.has_permission("studio:publish")`, and it fails closed.

It is the one read of that verb in `routes/studio` (fence: `test_studio_route_gate.py`). A group install also needs a group of that name in the bound org (`store.group_exists`). The call is the approval of one version: the live version at the time of the call, or the `version` that the body names. Until J2 the caller must own the package too (§5.5). The uninstall of PKG-8e reads the same right, so the holder of the install right removes the install. It asks for no group check (§5.5).

**A package that holds code (D187).** A package with a member-authored logic module (`ai_studio.md` B5) runs code for each viewer. So each install for named people, a group or the org needs the `studio:publish` approval of one version first (`agent_sandbox.md` §8.1). PKG-8b does not check this for a group install, because no package holds code before B5. B5 adds the check.

### 6.2 The lifecycle of an app made in chat (D147, PKG-Q2)

1. **Made.** Mira builds the app in chat. It is private, and `ends_at` is 30 days later.
2. **Kept.** The member taps Keep. `ends_at` becomes null.
3. **Shared.** The member shares it with named people or a group. Each viewer runs it with their own rights.
4. **Company.** A holder of `studio:publish` reads the manifest diff and approves one version.

**Promotion changes the scope of the same install.** It never copies the package.

**The rules of a promotion (PKG-11).** A promotion moves an active install that the owner kept (`ends_at` is null). A draft cannot move, because only a private install runs the draft. A share with named people keeps the install private and writes `app_grants`. A promotion to a group needs the owner to be an active member of the group. While an active named person outside the group holds a share, the promotion is refused, so nobody loses the app in silence. The store checks the claims of §4 again for the new scope, under the org lock. The store never writes `apps.visibility`. The install scope and the grants are the record. A promotion deletes the share rows of the install, and never a consent row or a row of another sharer. `share_with_people` refuses a person whom another member shares the app with (`shared_by_another_owner`). The share key is the app and the person, a known limit that PKG-11 notes for J2. The store does not check rights. The route of PKG-11b or J2 checks `studio:publish`.

**The approval record (PKG-11b-2, owner decision of 2026-11-07 on task 2174).** The record of "approved for the org" is `app_versions.review_status` of one version. The Studio package store (`gateway/studio/packages_store.py`, WS-STU J2) is its one writer. A version starts at `auto`. The owner of the package asks with `request_org_approval`, and the version moves to `pending`. A second ask of a `pending` version writes nothing. Another holder of `studio:publish` moves it to `approved` with `approve_version`, or to `rejected` with `reject_version`.

- **Who approves (PKG-Q10).** The member who published the version (`app_versions.published_by`) cannot approve it. The owner of the package (`apps.owner_email`) cannot approve it either. Another holder of `studio:publish` approves. **One exception: the solo org install** (STU-CF-1a, task 5543). The owner decided it on epic 5541 on 2026-12-07, in the words "yes go". The rules are below.
- **Who rejects.** Any holder of `studio:publish` can reject a `pending` version, the publisher and the owner too. A reject only narrows the share, so no self rule applies. A rejected version stays rejected. The owner publishes a new version and asks again.
- **The guard.** Each move reads the version row `FOR UPDATE` first. Then one UPDATE names the bound org, the package, the version and the expected state, and it must change exactly one row. A version in another state raises `ApprovalConflict`, and the store writes nothing.
- **One version only.** A move writes `review_status` of one row and no other column. It never touches another version, and it never writes the manifest, the bundle or the hash.
- **The audit.** Each move writes ONE `app_audit` row in the same transaction: kind `action`, with the detail `{"op": "package.review", "review": <new state>, "by": <actor>, "requested_by": <requester>}`. No migration and no `approved_by` column exist.
- **The routes (WS-STU J2b-1, built dark 2026-11-13, task 3088).** The owner asks, a holder lists, approves or rejects. `ai_studio.md` §14 J2b-1 holds the routes and the codes. They read `STUDIO_ORGS` and `PACKAGE_HOST_ORGS`. The chat twins are J2b-3.
- **Path A (owner, 2026-11-13, answer 5918 on task 1200).** The org install of PKG-8b is the one share to the org. It installs only an approved live version. Without one, it asks for the approval and answers 202 with no install. It refuses a paused package (423 `package_paused`), and the approval survives the pause. **PKG-11b-1 (`promote_to_org`) is not built for now.**
- **Fences (R7).** `tests/unit/test_studio_package_approval.py` (hermetic) and `tests/unit/test_studio_package_approval_r8.py` (R8, in `--must-run`). The writer fences `test_studio_packages_store.py` and `test_studio_package_delete.py` allow this one UPDATE of `app_versions` and no other.

**The solo org install (STU-CF-1a, task 5543, owner "yes go", 2026-12-07).** A company with one holder of `studio:publish` could never finish an org install, because nobody else could approve. The owner accepted this exception:

- **Who.** The owner of the package, who holds `studio:publish`, approves their own `auto` or `pending` version. This happens only in the org install of PKG-8b, while `STUDIO_SELF_INSTALL_ORGS` holds the org. The flag is off by default.
- **What the install sends.** The body carries the `version` and the `files_sha256` that `GET .../install/consent` gave. The store compares them under the row lock of the version. A missing or another value is 409 `review_conflict`, and nothing is written.
- **The one writer.** `packages_store.self_approve_for_org` makes the moves `self_auto` and `self_pending` of `REVIEW_MOVES`, through the one UPDATE. The audit row is `package.review`, with `source: self` and the `files_sha256`. The install then writes its `package.install` row.
- **A reject of another holder stops it.** Let R be the highest version number that a member other than the owner rejected. While R exists, and no member other than the owner approved a version with a number above R, the owner gets no self approval. The install then asks for an approval and answers 202, as with the flag off. An approval of an org account counts as an approve under the same number test. So an approve of an older version, or a new approval of the account of an older version, does not lift the reject. In an org with one holder, no such reject exists.
- **The lock of the guard.** The store reads the guard from `app_audit` in the transaction of the install. The self approval takes the package row `FOR SHARE` before its version row. `reject_version` takes the same row `FOR NO KEY UPDATE` first. So a reject of another version and a self approval never pass each other.
- **The approval of an org account.** A version that only its owner approved can hold code that no second holder read. When such a version holds code files, `review_for_account` asks for the stored `files_sha256` in the body of `.../approval/account`. A version with no code files needs no hash, and neither does a version that another holder approved. `GET /approvals/{id}/versions/{n}` serves the files of a version that only its owner approved, so the approver can read them first. "Only its owner approved" means that the newest `package.review` row of the version holds `source: self`. A code setting that is off gives 409 with a text that names the setting.
- **What stays.** `approve_version` and `review_for_account` still refuse the owner and the publisher. A tool version gets no self move, so its install asks for an approval as before. A code version needs the code flags of an approve by another holder. An agent, a dispatched run and a sandbox call get 403. The pause (423), the consent hash and the code right at publish stay.
- **The risk, in plain words.** Today the second approver is the only control against a screen that sends data out with the read rights of each viewer. The solo path removes that control inside the author's own org. A version that the owner approves this way also opens the group install and the share with people inside the org. Each of them reads `approved`. The skill text of the manifest of an approved org install also goes into the agent of each member of the org (`package_host/viewer.skill_rows`). So the owner alone decides what each member's agent reads from this app.
- **Limits of the guard.** The owner accepts these limits. Each self approval writes an audit row that names the owner.
  - The guard works for each package. A copy of the files into a new package has no reject, so the owner can self approve that copy.
  - The guard compares version numbers, not the content of a version. Another holder rejects version 2. Then another holder approves version 3. Now the owner can restore the draft of version 2, publish it as version 4 and self approve it.
  - The same holds when the order of the moves differs. Another holder approves version 3, and then rejects a lower version 2 that was still pending. The highest reject is 2, and an approve above it exists. So the guard does not stop a self approval of a later version with the content of version 2.
- **What still needs a second holder.** A share outside the org: a listing in the App Store, and an install in another org.
- **Fences (R7).** `tests/unit/test_studio_self_install.py` (hermetic) and `tests/unit/test_studio_self_install_r8.py` (R8, in `--must-run`).

**Expiry.** The resolve hides an install at its `ends_at` (§5.2 step 2). A daily job then archives each `active` install whose `ends_at` has passed. The archive keeps the install row and each claim, so each key stays held (§4). A paused install does not expire, because the kill switch of J3 owns it (PKG-Q8).

**Restore and deletion.** The owner can restore an archived install until 30 days after `archived_at`. A restore sets `state` to `active` and `ends_at` to 30 days after the restore (PKG-Q7). A restore of an install whose app is archived is refused. At 30 days, the job deletes the install through `remove_install` (§5.3). The owner gets a bell note at `ends_at` minus 3 days and at `archived_at` plus 27 days (PKG-10c).

**The lifetime read (PKG-10e-1).** `GET /studio/packages/{id}/lifetime` tells the owner where their private install is in this lifecycle. The answer is `{"install": {"state", "ends_at", "archived_at", "restore_until", "now"}}`. `restore_until` is `archived_at` plus 30 days for an archived install, and null for each other state. `now` is the server clock, so the page counts the days with no browser clock.

The owner rule is the one of Keep and Restore: another member, another org, an App Workshop app and an archived package get 404 `Not found`. An owner with no private install gets 200 `{"install": null}`, so the page draws no bar. An org or a group install is never the answer. The route ships dark behind `PACKAGE_HOST_ORGS`.

---

## 7. Trust tiers

| Tier | What it may hold | Who may build it | Safety line |
|---|---|---|---|
| **T0 · system** | Code views and any point | The repo, through the review loop | The review loop and the fences |
| **T1 · declarative** | Blocks, catalog actions, workflows and a skill | Any member with `feature:studio` | The A2 validator. Every action runs as the viewer |
| **T2 · sandboxed UI** | One code block (`ai_studio.md` L1) | As T1 | An iframe with `connect-src 'none'`. Each bridge call goes through the B2 door |
| **T3 · server logic** | Logic modules | First-party first. Members after SBX-9 | The off-box sandbox only (D127.2, D130) |
| **Never** | Package code in the gateway or the orchestrator | — | — |

A slot (§8) accepts T1 content only. A T2 block may fill a page of its own package, never a host slot.

---

## 8. Slots, sub-apps and overlays

### 8.1 Slots

A host page declares its slots in its manifest. A slot has an id, a kind and the record it shows.

| Slot kind | What it holds | First host pages |
|---|---|---|
| `record.panel` | A panel of blocks about this record | The CRM record sheet, the task panel |
| `record.action` | A button that calls one catalog action with this record | The CRM record sheet, the task panel |
| `record.field` | Extension fields on this record (§8.3) | The CRM record sheet, the task panel |
| `page.tab` | A tab of blocks on the host page | A project page, the CRM module list |
| `record.timeline` | One line on the host record's timeline for each record of a package object that links to this record (PKG-14d, task 4361, D238.7). A host page may leave it out, so the four kinds above stay the minimum of PKG-14c | The CRM record sheet, the task panel |

The host renders the slot through the one renderer. The package never draws outside it.

### 8.2 Sub-apps

A sub-app is a package with `extends`. Example: an "Installations" package with `"extends": "crm"`. Its nav entry shows under CRM in the sidebar, and its panel shows on each CRM account. It has its own objects and its own skill. When the host package is not installed, the sub-app is `needs_setup` (§5.4).

**How the resolve finds the host (PKG-15a).** The `extends` of a manifest is the id of the host package. The resolve adds it as one more package need, `{"package": <extends>}`, to the needs of the manifest. So the host is met by a system package id, or by an active install that this viewer sees (§5.2 step 4). A paused or archived host install is missing. A host that only another org holds is missing too, because step 2 never shows it.

**The edge cases.** An `extends` that is not text, or does not match the id pattern, fails closed. An `extends` equal to the own id of the sub-app is a missing host, and the manifest validator refuses it at install time.

**The entries.** Each entry of an install with `extends` carries the reserved payload key `extends`. The entries of other installs stay as they were.

**The sub-entry (PKG-15b).** `installNavPanes` sets `parent` when `extends` names a system package with a nav entry. `mergeInstallNav` puts the pane right after its host pane, in the section of the host. Without a host pane the pane stays in the "Apps" tail with no `parent`. A host that the viewer does not see gives the same result.

**One level only (PKG-15b).** A sub-app nests one level. Only a system pane is a host, because an install entry has no package id. The sidebar draws the sub-entry one step in. A folded section keeps it while its host is current.

**The feature gate of the host.** The resolve checks it: a system package counts as present only when the viewer can use one of its entries. The same gate hides its entries (§5.2 step 3). A system package whose entries name no feature counts for each viewer. So a CRM sub-app shows its setup card to a member without CRM. The same rule holds for a `{"package": <id>}` need.

### 8.3 Field extensions

A package may add fields to a host record, such as "warranty end" on a CRM deal. The values live in one shared table, `package_field_value` (§5.1). PKG-13 builds the table and its store. PKG-14 builds the host door that reads and writes the values as the viewer.

**The declaration.** A field is a claim at the point `fields` (§4). Its key is `<record kind>:<field key>`, such as `task:warranty_end`. So the conflict rule of §4 gives one owner for each field on each record kind. The payload is a field spec of `ai_studio.md` §3.1 without its key: `type`, and as options `label`, `many` and `options`. The store parses it with `studio_fields.parse_field_spec`. A spec that sets `required`, `hot` or `to` is refused. PKG-13 also refuses the types `relation`, `file` and `autonumber`.

**The record kinds.** The kinds are `task` (a row of `pm_tasks`) and `crm.lead`, `crm.contact`, `crm.company` and `crm.deal` (the native tables of `144_crm.sql`). Each id is a uuid. One tuple, `HOST_RECORD_KINDS`, holds the list.

**The manifest (PKG-14a-2).** A Studio manifest declares an extension field in `contributes.fields`. Each entry holds `record`, `key` and `type`, and as options `label`, `many` and `options`. The value of `record` is one of `HOST_RECORD_KINDS`, and the key has the field key pattern of `studio_fields`. `validate_manifest` refuses each other key of an entry, also `required`, `hot` and `to`. It refuses the types `relation`, `file` and `autonumber`, and two entries with the same `record` and `key`. It refuses more than `MAX_HOST_FIELDS` (20) entries.

`claims_of` makes one `fields` claim for each entry, after the `nav` claim and the `jobs` claims, in the order of the manifest. The key is `<record>:<key>`. The payload is the declaration without `record` and `key`, so it is the payload that `field_values.declared_field` reads. `claims_of` checks each entry again with that function. A bad entry raises `ContributionRefused` (422), and the publish or the install writes nothing.

Example: `{"record": "task", "key": "warranty_end", "type": "date", "label": "Warranty end"}` gives the key `task:warranty_end` and the payload `{"type": "date", "many": false, "label": "Warranty end"}`.

**A key conflict refuses (PKG-Q29).** A `fields` claim meets the conflict rule of §4, as a `nav` claim and a `jobs` claim do. A conflict raises `ClaimTaken` (409) with the point, the key and the holder, and the publish or the install writes nothing. No system package holds a `fields` key today. If one does, the key stays with the system package. Each key starts with a known record kind, so a field claim cannot take a key of another record kind.

**The cost of a shared key (PKG-Q29).** A fields key is the first claim key that two different Studio apps can share. Nav keys and job keys hold the app id, so no two apps collided before. When an org or group install holds a fields key, no route in the product can free it. No route calls `store.pause_install`, `resume_install` or `remove_install`, and the held-key check has no filter on app status or install state, so a paused install or an archived app still holds the key. Only the owner of the holding package can free the key, by publishing a version without the field and installing it again.

Until PKG-9 ships its routes, open `PACKAGE_HOST_ORGS` to a real org only with this cost in view. A private claim never blocks an org or group install (PKG-Q6), so a member cannot squat an org key from a private draft. PKG-Q29 is the same question as PKG-Q28 of PR 1992 (PKG-14a). The two fold into one when both merge.

**A value belongs to an install.** A removal of the install deletes each of its values by the FK cascade (§5.3). A promotion keeps the install id, so it keeps the values (§6.2). A pause or an archive keeps the values. The store writes and reads values of an `active` install only.

**The type check.** The store reads the declaration from the `fields` claim of the same install. It checks the value with `studio_fields.check_value`, the one value check. A value of the wrong type raises `FieldError`, and the message names the field key. A key that the install does not claim raises `FieldNotDeclared`. A value `None` deletes the row. A read leaves out a value whose stored type differs from the current declaration.

**Not in PKG-13.** PKG-13 adds no route, no UI and no flag. The store does not check that the host record exists, or that the viewer may see it. The host door of PKG-14 owns that check. **PKG-14 must close two gaps before it calls the store.** First, `get_values` and `set_value` take no viewer, so each returns or writes a value of any active install in the org, a private install of another member too. The door must pass the ids of the installs that the viewer sees (the visibility rule of §5.2), and the store must refuse an install outside that set. Second, the store counts an install as active by `state` only, while the resolve also hides an install past its `ends_at` and an install whose app is archived. The same set closes this gap. PKG-14 also calls `delete_values` from the delete paths of the host records.

**The viewer filter (PKG-14a).** PKG-14a closes both gaps in the store. `get_values` and `set_value` take a required set of install ids. A read of an empty set answers nothing and runs no statement. A write to an install outside the set raises `InstallNotFound` (404) before the first statement. So a hidden install and a missing install give the same answer.

The read of the install row and the read of the values also join `apps`. They keep an install only when its `ends_at` is NULL or in the future and its app is a Studio package that is not archived. These are the predicates of `resolve.INSTALLS_SQL`, so the write checks them under the row lock. The door resolves the viewer's install set before the `FOR KEY SHARE` lock. The lock re-checks `state`, `ends_at` and the app, but not the scope or the share. So a scope move or a share revoke that commits in that short window lets one write through. This is accepted residual risk, and it is recorded here.

**The set of the viewer.** `gateway/package_host/host_door.py` takes the set from `resolve.resolve_for`, and it keeps no copy of the resolve. It keeps each `fields` entry whose key starts with the record kind. It drops a system entry and an entry whose install needs setup (fail closed). So the viewer sees the winner of each key (§5.2). The door refuses a write to an install and a key that did not win for this viewer.

**The host record.** The door uses the visibility rule of the host app. A task must pass `load_visible_task` of the Projects routes, so a task that the viewer cannot see is 404, also with an org install. A CRM record must pass the three gates of the CRM router and `require_row`. The CRM has no rule for each record, so the door adds none. A write to a CRM record also calls `assert_writable`, so a record that a provider owns is 409.

**Not in PKG-14a.** PKG-14a-2 (task 2319) makes the `fields` claims of a Studio manifest. The slots, the panel and the button in the UI are PKG-14b (task 2321).

**A host delete takes its values (PKG-14a-3, the owner's answer to PKG-Q30).** The table has no foreign key to a host table, because one column holds the ids of five tables. So before PKG-14a-3, a host delete left its values behind as orphans.

Now the database deletes them, and no delete path calls `delete_values`. One trigger function, `package_field_value_host_delete()`, runs AFTER DELETE for each row of `pm_tasks`, `crm_leads`, `crm_contacts`, `crm_companies` and `crm_deals`. Each trigger passes its record kind as the argument. The function deletes the rows of that org, that kind and that id, in the same transaction as the host delete.

So each delete takes the values: a route, a bulk delete, an import discard, a sync delete and a foreign key cascade. A project delete cascades to its tasks, and each task delete fires the trigger. The function filters by `OLD.organization_id`. RLS does not bind a role that bypasses it, such as the superuser of a one-off. So the filter, not RLS, keeps a delete inside its org. The function is not SECURITY DEFINER, so a member session deletes under its own RLS.

The function has no EXCEPTION block. A plain DELETE on a valid session cannot fail, and a failure must abort the host delete, not leave orphans in silence. The index `package_field_value_record_idx` serves the lookup, so a host record with no values costs one empty index probe. `remove_install` still deletes the values of an install by its foreign key cascade (§5.3).

The three stores of today (`pm_custom_fields`, `crm_field_defs`, `app_data`) stay. They hold fields that an admin of the org defines. This table holds fields that a package declares. Merging them is a non-goal of this spec.
### 8.4 Overlays

An overlay changes another package within the change points that the target allows. It is how an organization changes an app it already has.

An overlay may:

1. Fill a slot of the target.
2. Add fields to the target's records.
3. Hide, reorder or rename the target's nav entries, jobs and cards for its scope.
4. Add rules to the target's skill.

An overlay may not change an action's class, remove a permission check, or reach data that the target's actions do not serve. An admin sees each layer of a package and who installed it, in the J4 admin view. A system package update keeps every overlay, or names the conflict (`ai_studio.md` K2).

**An installed store app changes in another way.** `app_marketplace.md` §9.3 owns its overlay of operations that publish a version (MKT-2), and its §9.4 owns the three-way merge of an update.

### 8.5 A sub-app feels native in its host (D238.7, 2026-11-29)

The owner asked for "a seamless integration between existing apps". A sub-app with `extends` must show inside its host app, so that a member does not see two apps. The host draws, and the sub-app declares. A sub-app never draws outside a slot, never copies a host row, and reads a host record only through the door of the host (`building_blocks.md` §3.2 rules 4 and 5).

**The example.** A clinic installs a "Prescriptions" app with `"extends": "crm"`. A prescription and a scan are Studio objects. Each one links to a CRM contact, which the clinic names "Patients" (D238.6). A file is a field of the object, not of the contact, because a field extension refuses a file (§8.3).

| What the member sees | The seam | State on `main`, 2026-11-29 |
|---|---|---|
| The sub-app sits under its host in the menu | `extends` and the nav sub-entry (§8.2, PKG-15) | Built dark: PKG-15a and PKG-15b. Task 1253 is open for the setup row |
| A panel on the host record lists the sub-app's records that link to it, with Add | `record.panel` (§8.1) | Planned: PKG-14b, task 2321. It waits on its spec blockers B1 to B6 |
| Buttons on the host record, such as "New prescription" | `record.action` (§8.1) | Planned: PKG-14b, task 2321 |
| Extra fields on the host record | `record.field` and `package_field_value` (§8.3) | The backend is built dark (PKG-14a, PKG-14a-2, PKG-14a-3). The UI is PKG-14b |
| A link both ways | A `relation` field on the object (`ai_studio.md` §3.1), and the panel back | The relation is built. The way back is the panel |
| A line on the host timeline, such as "Prescription added" | `record.timeline` (§8.1) | Planned: PKG-14d, task 4361 |
| Search finds its records | `search_company`, source `studio` (`retrieval/sources.py`) | Built, behind the Studio flag and the search flag |
| "Tell me everything about Ravi" includes them | The graph entity `studio_record` (`knowledge_graph.md`) | Planned: WS-KG rung 1, task 4164 |
| The chat runs its actions, such as "add a prescription for Ravi" | The skill of the app and its catalog actions (F3, D238.5) | Planned: task 3762, HIGH |
| A workflow starts on its records | The record trigger of STU-E3 | Built dark. A workflow on an event of the host (`crm.*`) waits on STU-E12, task 2379 |
| The host uses the org's words | The org's names of the host records (D238.6) | The CRM screens show them. The chat and the other surfaces: tasks 4358, 4359 and 4360 |

**The demo** is task 4364. It runs on sample data only, because real patient data waits on D174.6 and STU-Q11.

**Fence:** advisory as a whole. Each row names the fence of its own slice.

---

## 9. Arranged around the person

### 9.1 Three levels

1. **Org default.** An admin sets the sidebar order and the Home preset for each role.
2. **Team lens.** A team view filters the same apps (D87).
3. **Me.** The member's pins, order and preset. This exists today in `user_settings.shell_prefs`.

A nearer level wins: me, then the team lens, then the org default, then the system order.

**What "sidebar order" means (PKG-17a, default of PKG-Q13).** The sidebar has no order that a member or an admin sets. The star model of `navigation_shell.md` §3.2b keeps the order of `nav.ts`. So the org default is the **default star set** (`pins`) and the **preset** for each role. The role keys are the system roles that a person holds: `owner`, `admin`, `manager`, `member` and `guest`.

**The team lens stores nothing.** The team lens is the existing `scope=<slug>` filter (`navigation_shell.md` §4.2). It is a view, so it has no stored layer. The stored layers are two: the org default (`org_settings` key `shell_layout`) and the member (`user_settings.shell_prefs`).

**The rule of precedence (`shell_layout.resolve_layout`).** The member's own `pins` win when they are a list, and an empty list counts. A member with `null` pins gets the `pins` of the default for their role. The member's `preset` wins when it is set. Else the default preset for the role applies. Else the client falls back to `roleDefault`.

A member with many roles gets the default of the highest role that has an entry. The order is `owner`, `admin`, `manager`, `member`, `guest`. A pane in a default that the member does not hold stays hidden. The client's `visibleSections` subset rule (PKG-17b) owns that rule, not this module.

**The client fallback (PKG-17b).** The client reads `GET /api/shell/layout` and follows `resolve_layout`. A member with stored pins keeps them, even an empty list. A member with null pins takes the pins of the role default, and the preset follows the same order. Most members who answer the Welcome dialog get stored pins. So the org default reaches only members with null pins: a member who skipped the dialog, or an old row.

An org default pin that is not a live pane stays inert. The first star click copies it into the member's own pins. A 404 or a 200 body it cannot read counts as no org default. Then the shell is as it was. Any other status, or a network fault, throws. The cache then keeps the last good default, so a gateway restart does not drop it.

The client keeps a browser copy of the default for each account, as it does for the member's own layout (`shellCache.ts`). The copy draws the first frame, and the read confirms it or replaces it. A sign-out or an account switch clears the copy, through `clearCachedLayouts`.

A 404 or an empty answer writes a "no default" marker into the copy, and never removes it. So the next full page load of an org with the host off finds an empty copy, and the shell does not wait. A later answer replaces the copy or the marker. A failed read (a 5xx, a 401 or a network fault) keeps them as they were. A stored value that the client cannot read counts as no copy. A sign-out clears the marker too.

Only the fetch writes the copy, under the account that asked (`orgLayoutFetcher`). So an account switch in the same tab never writes the default of the old org into the copy of the new org.

With no copy yet, the sidebar keeps its skeleton for a member with null pins until the default answers. It waits 1,500 ms at most (`ORG_LAYOUT_WAIT_MS`), and then it draws what it has. A member with their own pins never waits. This is a known limit. On a first visit with a gateway slower than 1.5 s, the sidebar can show the full list and then collapse once. A longer wait would cost every org on every first visit.

The chat parity fence lists `GET /api/shell/layout` as exempt, like `GET /api/shell/manifest`. It is a read for the shell, so it needs no chat tool.

A read fault on `GET /shell/layout` answers the empty default, because `load_org_setting` hides every error. The PKG-17c admin form must not do a whole-document `PUT` from an empty answer without a confirmation. It must never allow a Save after a read fault.

### 9.2 Stable and adaptive regions

| Region | Where | How it changes |
|---|---|---|
| **Stable** | The sidebar, the app pages, the host slots | Only on a click by the member, or by an admin for the org default |
| **Adaptive** | A Today band on Home, the first ⌘K suggestions, the assistant's opening line | Rebuilt each morning from the member's signals. Each item says why it is there |

**Why.** Adaptive menus were not faster than fixed or customizable menus, and users preferred the ones they could customize (Findlater and McGrenere, CHI 2004). Predictability raises satisfaction on its own (Gajos et al., CHI 2008).

### 9.3 Signals and suggestions

The signals are the member's open tasks and their due dates, the calendar, the bell, the apps the member opens, and the assistant profile. The arranger makes two kinds of output:

1. **The Today band.** Up to five items, each with a reason, for example "3 visits planned today".

   **The source of the band (PKG-18).** The band is the top five cards of the My Day feed, each with its `why` line (`my_day_feed.md` §7). My Day already owns the ranking and the reasons. PKG-18 adds no ranker, no table, no request and no model call. The band reads the same `useFeed` answer as the column, so it sends no second request and runs no second poll.

   **What the band leaves out.** A card that the member marked done or hid does not show. A card with no `why` does not show, so no item lacks a reason. A reminder card does not show, because the Reminders band draws it, as in the column. So no reminder shows twice.

   **The band is stable within a visit (PKG-Q15).** A later poll adds no item and reorders none, because the band sits above the column. A new row would move the held column down under the pointer (`my_day_feed.md` §7 rule 4). A reload sets the items again. So the "rebuilt each morning" line of §9.2 does not apply to the band.

   The first fresh feed answer that gives an item sets the items. An answer that gives no item sets nothing. A cached answer of an earlier visit is not fresh. The band draws it and holds none, so the band changes once at most before it settles.

   A card that the member marks done, snoozes or hides leaves at once, because that is a member action. When no held item is left, the next fresh answer that gives an item sets the items again. When the member takes in the column's new cards, the band sets its items again from the current answer.

   **Where the band sits.** The band draws nothing when it has no item. It sits above the feed column as a summary, and the column stays whole. The heading is "Do first", because the calendar rail is already "Today" (PKG-Q18). The flag is `NEXT_PUBLIC_TODAY_BAND`, default off. The calendar `TodayCard` is a different card and stays as it is.
2. **Suggestions for a stable region.** Example: "You opened Field visits 9 times this week. Pin it?" A tap on Yes writes the change. A tap on No hides that suggestion for 30 days.

**No learning in silence** (D111). A learned change to a stable region is always a suggestion first.

### 9.4 Generated personal views

Mira can compose a view for one member from blocks over existing actions. Example: "My visits this week, with check-in". It is a private package with no objects and an end date (§6.2). It shows in the Today band. It costs nearly nothing, because it owns no data.

### 9.5 Appearance

Mode, density and accent live in the browser only today (`lib/theme/storage.ts`). PKG-20 stores them in the column `user_settings.appearance`, so they follow the member to a second device. The record is `{mode, density, accent, updated_at}`. The mode is `dark` or `light`. The density is `compact`, `default` or `comfortable`, or null to follow the org default. The accent is null or a colour literal that the rule of `lib/theme/css.ts` accepts. The server stamps `updated_at`. The last write wins. The browser copy stays as the first paint. After the first paint, the workbench reads the server copy once. It applies a field that differs, unless the member changed appearance in this page session. Only a member action writes the server copy. A failed read changes nothing. Both routes answer 404 for an org outside `PACKAGE_HOST_ORGS` (the default), and the check comes before the sign-in check, as in `GET /shell/manifest`. The client reads a 404 as "off": it applies nothing and sends no PUT for the rest of the page session. The Design choice (`cc-look`) is not part of this record.

## 10. Slices

**Tier** is the review tier of `next-ticket.md` step 1b. Every slice ships dark behind `PACKAGE_HOST_ORGS` (one `*_ORGS` reader), unless it changes no behaviour. Migration numbers are taken at build time (R1).

### Phase P0 — One manifest for each built-in app (no behaviour change)

| Id | What | Done when | Tier | Gate |
|---|---|---|---|---|
| **PKG-1** | The manifest folder, its loader and the TypeScript generator (§3.3). Move the ⌘K jobs into it: one source for `registry.ts` `JOBS` and `intent.py` `JOBS` | Both lists come from the files. The `TestOneJobList` assertions pass, with their TypeScript parser pointed at the generated copy or the loader. A new test fails when the generated copy is stale. No job changes its id, label, link, gate or order | STD | AGENT-SAFE |
| **PKG-2** | Move the panes, the presets and the cards into the files: `SHELL_PANES`, `SHELL_PRESETS` and `SHELL_CARDS` derive from them | `test_auth_me_shell.py::TestOneVocabulary` passes. `nav.test.ts` still counts 14 live panes | STD | AGENT-SAFE |
| **PKG-3a** | Move `SCOPE_APPS` and `ALSO_SERVES` into the files, with `load_gates()` and `gates.generated.ts`. **Built.** | `test_shell_manifests.py` fails when either map is written by hand, or when the generated copy is stale. The values equal a frozen copy. The search, dock and eval tests pass unchanged | STD | AGENT-SAFE |
| **PKG-3b** | Move `HREF_FEATURES` and `ALWAYS_ALLOWED` into the files (task 1308). **Built.** The `CENTERS` rows stay in code (D49). | A test fails when either map is written by hand. Fail-open pins hold: an unknown href stays open, and an `ALWAYS_ALLOWED` href stays open to every member. The access tests pass unchanged | STD | AGENT-SAFE |

The `CENTERS` rows of `HREF_FEATURES` stay in code (D49).

### Phase P1 — The run-time registry

| Id | What | Done when | Tier | Gate |
|---|---|---|---|---|
| **PKG-4** | The two tables of §5.1, the key on `apps`, the generated tenant files, and the purge rows of §5.1 decision 5 | Expand-only migration (R6). R8 in `tests/unit/test_package_registry_r8.py`: org B reads none of org A's rows, an unbound session reads none, a contribution cannot point at another org's install, and a delete of an install deletes its contributions. `test_tenant_coverage.py` passes with a new case `test_the_package_registry_tables_are_tenant_scoped`. `test_admin_member_purge.py` passes with the new rows | HIGH | AGENT-SAFE |
| **PKG-5a** | The fields of §3.1 join the A2 model, and `validate_shell_manifests()` runs `validate_manifest` on the P0 files. **Built.** | `test_every_shell_manifest_passes_the_model` passes. The validator refuses a shell file with an unknown point or an unknown key. A `studio` manifest with no `name` still fails. The schema and the TypeScript twin match | STD | AGENT-SAFE |
| **PKG-5b** | `GET /shell/manifest`, the resolve of §5.2, and the install store function (no route). PKG-8 adds the install route for Studio apps, and PKG-12 adds it for apps made in chat. **Part 1 is built:** the install store (`gateway/package_host/store.py`), the share rule (`gateway/package_host/sharing.py`) and `load_contributes()`. The store checks only that the app exists in the bound org, has `format = 'manifest'`, and is not archived. The PKG-8 and PKG-12 routes check that the member may use the app. **Part 2 is built dark:** the resolve (`gateway/package_host/resolve.py`), `GET /shell/manifest` (`routes/shell/manifest.py`) and the switch `PACKAGE_HOST_ORGS` (`gateway/package_host/flags.py`) | R8: a private install shows for its owner and for each named grantee, a group install for its members only, an org install for its org only. A contribution with a feature the viewer lacks never shows. A paused, archived or expired install shows nothing. A duplicate claim makes the store function raise. Part 1: `tests/unit/test_package_host_store_r8.py` (a duplicate claim, the overlap of §4, two installs at once, a scope that is a 422). Part 2: `tests/unit/test_package_host_resolve_r8.py`, `tests/unit/test_package_host_resolve.py` and `tests/unit/test_package_host_flag.py` | HIGH | AGENT-SAFE |
| **PKG-6** | The workbench reads the resolved manifest behind the flag | With the flag off, the shell is byte-for-byte as before. With it on, an org install shows in the sidebar, ⌘K and the bell. Visual review in four contexts **Built dark for the sidebar and ⌘K:** The code reads the route through `/api/shell/manifest` and ignores `system` entries. It drops an unsafe href, a feature the member lacks and a clash with a system pane or job. `installNeeds` feeds the bell. PKG-6b draws it in the bell panel on the client, because the needs feed has a closed app list and the resolve already computes `needs_setup`. All apps lists the install panes. A star or a hide for an install pane is NOT built. The gateway refuses a `pins` or `known` href outside `SHELL_PANES`, so it needs a gateway change first. PKG-6c-1 makes that change, behind the flag. Fence: `src/lib/shell/packageManifest.test.ts`. Visual review in four contexts is still open. | STD | AGENT-SAFE |
| **PKG-6c-1** | **Built dark (2026-11-08, task 2195).** The gateway half of a star and a hide for an install pane. `PUT /auth/me/shell` checks each href of `pins` and `known` that is not in `SHELL_PANES` against the viewer's own resolve (`gateway/package_host/shell_pins.py`). `SHELL_PANES` does not change. The cap of `pins` and `known` goes from 24 to 64 (PKG-Q24). No migration, no UI | With the flag off, the save and the read do not change: an href outside `SHELL_PANES` answers 422 and runs no SQL. With the flag on, a safe href that is a `nav` entry of an install in the viewer's resolve, and that no system pane owns, goes into the stored row and reads back. A safe href that the resolve does not hold is dropped from `pins` and `known` in silence, and the rest of the save lands (PKG-Q20). An unsafe href answers 422 in each mode. A fault in the resolve answers 503 and writes nothing. The org and the viewer come from the session only (R5). The read keeps a stored safe install href while the flag is on, and drops it while the flag is off. After a pause, a removal or an archive, the next save drops the href. Fences: `tests/unit/test_auth_me_shell.py`, `tests/unit/test_auth_me_shell_install_r8.py` (in the `r8.must_run` list of `tests/fences.json`) | HIGH | AGENT-SAFE |
| **PKG-6c-2** | **Built dark (task 2311).** The client stars and hides an install pane. The rail and the drawer filter install panes by stars before `mergeInstallNav`, and `known` is capped at 64. The client half: the star and the hide of an install pane in the sidebar and in All apps. It starts after PKG-6c-1, PKG-15b and PKG-17b | A member stars an install pane, and the star stays after a reload. A hide stays too. With the flag off, the shell is byte-for-byte as before. D145 preview first, with captures in four contexts | STD | AGENT-SAFE |
| **PKG-7** | **Built dark.** `resolve_features` in `routes/admin/me.py` gains a third source: the `payload.feature` slugs of the claims that the viewer resolves (`resolve_for`, bound tenant session, viewer `user.email`). A pure helper `install_feature_slugs(resolved)` returns each slug once, in order. It drops a slug that fails `validate_permission(feature_permission(slug))`. The union runs only while `package_host_allowed(org)` holds. No new manifest field. `FEATURES`, `allowed_features()` and `permissions.py` do not change. An install may declare a system slug such as `crm`, because the grant that exists stays the gate. Owner decision, 2026-11-05: a declared slug reaches each holder of `feature:*`, so it reaches every member and manager by migration 207, and not a guest | `tests/unit/test_auth_me_features.py` (the helper, a bad slug, and `FEATURES` equal to a frozen copy) and the new `tests/unit/test_auth_me_install_features_r8.py` (named in the `--must-run` list of `pr-check.yml`), on a real database. With the flag on, an org install that names `payload.feature = "fieldvisits"` puts `fieldvisits` in `/auth/me` `features` for a `*` holder and for a `feature:*` holder, and in `features_denied` for a guest. A private install of member B adds nothing to the lists of member A. Org B never sees the slug of org A. With the flag off, the `/auth/me` body is byte-identical to before | HIGH | AGENT-SAFE |
| **PKG-8** | Studio H1 and H2 use this path. `ai_studio.md` §14 points here. Five slices carry it, PKG-8a to PKG-8e | The sum of the five rows below: an installed Studio app reaches every point of §4 through the registry. No Studio-only list exists | — | — |
| **PKG-8a** | **Built dark (2026-11-07, task 1246).** A published Studio app joins the registry as a private `nav` entry of its owner (§5.5). `store.set_version` moves an install to a new version and replaces its claims. The route `/apps/<id>` sends the member to the app page | With `PACKAGE_HOST_ORGS` on, a publish writes one private install for the owner at the published version, with no end date and one `nav` claim. With it off, a publish writes no row and its answer does not change. A second publish moves the same install and rewrites its claim, with no second row and no 409. A refused install rolls the publish back, and the route sends only `detail_for` of the member. `GET /shell/manifest` shows the entry to the owner and to no other member (R8, two members, two orgs). The sidebar draws the entry in "Apps" at an href that `systemOwns` keeps. `nav.test.ts` still counts the built-in panes only. Fences: `tests/unit/test_studio_publish_install_r8.py`, `tests/unit/test_studio_publish_install.py`, `src/lib/shell/installedApp.test.ts`. Owner preview with four captures | HIGH | AGENT-SAFE |
| **PKG-8b** | **Built dark (2026-11-07, task 1963).** The org and group scopes of a Studio app, through `POST /studio/packages/{id}/install` with `{"scope": "org"}` or `{"scope": "group:<slug>"}` (§5.5). The route locks the `apps` row `FOR KEY SHARE` (`lock_for_install`) before it calls the install store. The owner decided PKG-Q6: the org wins (§4, §15). Each scope needs `studio:publish` (D180.3, fix round 1). The answers: 201 for a new install, 200 for a move to the live version, 403 `forbidden` for a missing right, 403 `unknown_group` for a group that the org does not have, 404 for a non-owner, another org or a switch that is off, 409 `not_published` for a draft, 409 `version_changed` for a stale `version`, and 409 or 422 with `detail_for` of the member for a store refusal. Each install and each move writes one `app_audit` row. A kept key stays its own in `set_version` (§4). Not in this slice: the uninstall (PKG-8e, task 2222), read access for viewers who are not the owner (J2, task 1200), the backfill, a UI and a chat tool | An org install shows to each member of the org, and a group install to the members of the group only. The route refuses a scope that §6.1 does not give the member, and the refusal writes nothing. PKG-Q6 has an answer in §15. Fences: `tests/unit/test_studio_package_install_r8.py` (in the `r8.must_run` list of `tests/fences.json`), `tests/unit/test_studio_package_install.py`, `tests/unit/test_package_host_store_r8.py` and `tests/unit/test_package_host_store.py` (the overlap of §4), `tests/unit/test_studio_route_gate.py` (the one read of `studio:publish`) | HIGH | AGENT-SAFE |
| **PKG-8c** | **Built dark (2026-11-08, task 1964).** The ⌘K jobs of a Studio app, from its manifest, as claims of the same install (§5.5). `claims_of` adds one `jobs` claim for each `shell.jobs` item with a verb and a view. The key is `<package id>:<view>`. The payload is `{label: verb, href: /apps/<package id>, feature: "studio", app: <manifest name>}`, and the href is the one of the `nav` claim. The verb is stripped. A verb over 120 characters, or one with a control or bidi character, is skipped. The `app` is cleaned and cut the same way, and it is left out when nothing remains. `position` is the order in the manifest. In ⌘K the row hint is `Start · <app>` and the app name joins the search words, so two apps with one verb stay apart. This is the one small change to `registry.ts` and `packageManifest.ts` (the hint and the words only). A second job on one view is dropped, because the store refuses a key that a request claims twice. The first one stays. At most 20 jobs go in. A malformed item is skipped. A job only opens the app. Not in this slice: a job that runs an action (a write path through the Studio door), a `?view=` link, and read access for a viewer who is not the owner (J2, task 1200). Such a viewer sees the job and meets the empty state of the app page, as with the sidebar entry. No change to the store, the routes or the schema | A job of a published app shows in ⌘K "Do" for each viewer of the install, and for no other member. The store refuses a job id that a system job holds, and the publish then writes nothing. Fences: `tests/unit/test_studio_publish_install.py` (the claims), `tests/unit/test_studio_publish_install_r8.py` (the owner only, a dropped job, a system clash), `tests/unit/test_studio_package_install_r8.py` (the org and group viewers), `src/lib/shell/packageManifest.test.ts` (the Do row, and two apps with one verb) | STD | AGENT-SAFE |
| **PKG-8d** | Task 1965. The Home cards, the search sources and the needs of a Studio app, as claims of the same install | A card, a search source and a need of a published app reach their seams for each viewer of the install only. An unmet need shows the setup card of §5.4. No Studio-only list exists | STD | AGENT-SAFE |
| **PKG-8e** | **Built dark (2026-11-11, task 2222).** The uninstall route of an org or group install: `DELETE /studio/packages/{id}/install` with `{"scope": "org"}` or `{"scope": "group:<slug>"}` (§5.5). The route finds the install under the org lock (`store.install_at_scope`) and removes it through `store.remove_install` (§5.3). The answers: 200 for a removal, 403 `forbidden` for a missing `studio:publish`, 404 for a non-owner, another org, a switch that is off or no install at the scope (`install_not_found`), and 422 `bad_scope`. Each removal writes one `app_audit` row (op `package.uninstall`). Not in this slice: a UI, a chat tool, the private install of PKG-8a, and the snapshot of MKT-7 | The holder of `studio:publish` removes an org or group install. Its claims and its extension values go in the same transaction. The nav entry leaves every member in scope. A refusal writes nothing, in two orgs. A private install of another app that the wider claim hid shows again (PKG-Q6). Fences: `tests/unit/test_studio_package_uninstall_r8.py` (in the `r8.must_run` list of `tests/fences.json`), `tests/unit/test_studio_package_uninstall.py`, `tests/unit/test_studio_route_gate.py` (the two reads of `studio:publish`) | HIGH | AGENT-SAFE |

### Phase P2 — Lifetimes and promotion

| Id | What | Done when | Tier | Gate |
|---|---|---|---|---|
| **PKG-9** | The store functions `remove_install`, `pause_install` and `resume_install` (§5.3), with no route, no flag and no migration. The lock and the tenant rules of `install`. The writer fence of `test_package_host_store.py` also covers UPDATE and DELETE | `tests/unit/test_package_disposal_r8.py` (named in the `--must-run` list of `pr-check.yml`): a removed install leaves no row in `package_install` or `package_contribution`. Org B cannot remove, pause or resume an install of org A. After a pause, the next `resolve_for` shows no claim of the install and the version returns to its value before the install. A resume brings the claims back. A paused install still blocks an overlapping claim, and a removed one does not. A pause or resume of an archived install is refused and writes nothing. Two removes at once give one deletion and one not-found | HIGH | AGENT-SAFE. The admin kill switch for a whole package and the stop of actions are J3. The 10-second re-read of the workbench is PKG-6 |
| **PKG-10a** | The lifetime functions of the store: `keep_install`, `restore_install`, `expire_due` and `notice_times`. There is no route, no loop, no flag and no migration. Each function takes the org lock of `install` and works only in the bound org. `keep_install` sets `ends_at` to NULL. `restore_install` moves an archived install to `active` before `archived_at` plus 30 days. `expire_due(now)` archives each `active` install whose `ends_at` is at or before `now`. Then it removes, through `remove_install`, each install that was archived 30 days or more before `now`. `notice_times` gives the times of the two bell notes, and sends nothing | `tests/unit/test_package_lifetime_r8.py` (named in the `--must-run` list of `pr-check.yml`). After `expire_due(now)`, an active install whose `ends_at` is at or before `now` has `state = 'archived'` and `archived_at = now`. It keeps each row of `package_contribution`. An install with a later or NULL `ends_at` does not change, and a paused install does not change. The next `resolve_for` shows no claim of an archived install. A restore at `archived_at` plus 29 days gives `state = 'active'`, `archived_at` NULL and `ends_at` = now plus 30 days. It keeps the same `id`, `version`, scope and claim rows, and `resolve_for` shows the claims again. At `archived_at` plus 30 days, a restore raises `StateRefused`, and `expire_due` deletes the install and its claims. After `keep_install`, `expire_due` leaves the install. A keep of an archived install raises `StateRefused` and writes nothing. A restore of an install that is not archived also raises `StateRefused` and writes nothing. A restore of an install whose app is archived raises `AppNotInstallable`. Org B cannot keep, restore or expire an install of org A. Two `expire_due` calls at once archive the install one time. `test_package_host_store.py`: the writer fence finds one writer, and `notice_times` gives `ends_at` minus 3 days and `archived_at` plus 27 days | HIGH | AGENT-SAFE. PKG-Q7 and PKG-Q8 are answered |
| **PKG-10b** | The expiry loop (task 2006). One tick each day calls `expire_due` org by org, each in its own `tenant_session(org)`, on the model of `routes/knowledge/proposal_expiry.py`. The flag `PACKAGE_EXPIRY_ENABLED` (default off) gates the start | `tests/unit/test_package_expiry_loop_r8.py`: with the flag off, a tick reads nothing. With the flag on, a tick calls `expire_due` one time for each org. A failure in one org does not stop the other orgs. `tests/unit/test_db_engine_seam.py` registers the one discovery read | HIGH | BUILT DARK (2026-11-07). The loop and the flag are built, and the flag is off. The loop skips an org when the host clock differs from the database clock by more than 5 minutes. OWNER-GATE: the flip of `PACKAGE_EXPIRY_ENABLED` on production, because the tick deletes member data and the delete is one-way |
| **PKG-10c** | The bell notes, 3 days before each step of §6.2 (task 2007) | BLOCKED. The bell has no seam for a note without a task. `pm_notifications.task_id` is NOT NULL, and `KIND_ORDER` and `NeedsApp` are closed. WS-44 (`navigation_shell.md`) picks the seam and the record of a sent note first | STD | BLOCKED: seam decision |
| **PKG-10d** | **Built dark (2026-11-11, task 2949).** The Keep and Restore routes of §6.2 over PKG-10a. **The signal.** `POST /studio/packages/{id}/keep` calls `store.keep_install`, so `ends_at` becomes NULL. `POST /studio/packages/{id}/restore` calls `store.restore_install` with the server clock. An archived install comes back active before `archived_at` plus 30 days, with `ends_at` 30 days after now (PKG-Q7). Both routes sit beside the install route in `gateway/routes/studio/packages.py` (`keep_package`, `restore_package`, `_own_private_install`). `store.private_install_id` finds the private install of the session member. **The rules.** The two switches come first: `STUDIO_ORGS`, then `PACKAGE_HOST_ORGS`, each 404 with no session. Then `lock_for_install` holds the `apps` row of a package of the member, before the org lock of the store. A member who does not own the package, another org, an App Workshop app and an archived package get 404 `Not found`. Only the owner acts, and only on the private install. The handler takes no body and no scope, so an org or a group install is never the target. An owner with no private install gets 409 `private_only`, and its message names that rule. The org and the member come from the session, and the body takes no date (R5). A second keep answers 200 with `changed` False. A store refusal is its `detail_for`: 409 `state_refused`, 409 `restore_closed`, 404 `app_not_installable` or 404 `install_not_found`. No migration. **The audit.** A keep that changes the row, and each restore, write one `app_audit` row in the same transaction (kind `action`, op `package.keep` or `package.restore`), as the install route does. **Non-goals.** No screen: the owner chooses it on task 2949. No MCP pair. The chat tool is `studio_delete_package(act="keep"\|"restore")` (PAR-12, task 4129). The bell notes (PKG-10c). **Fences.** `tests/unit/test_package_keep_restore.py`, `tests/unit/test_package_keep_restore_r8.py` (in the `r8.must_run` list of `tests/fences.json`), and `EXPECTED_ROUTES` of `tests/unit/test_studio_route_gate.py` | R8: the owner keeps, and `ends_at` is NULL. A second keep is 200 and writes nothing. An archived install restores within 30 days with the same id and the same claim rows, and `ends_at` about 30 days out. A restore after 30 days is 409 and writes nothing. A member who does not own the package gets 404, org B gets 404, and with `PACKAGE_HOST_ORGS` off each route is 404. No row changes in any refusal | HIGH | AGENT-SAFE. The flip blocker of PKG-12 now waits on the screen and on PKG-10c only |
| **PKG-10e-1** | **Built dark (2026-11-11, task 2972). Stacked on PKG-10d.** The read of the private install lifetime, for the end-date bar of PKG-10e-2. **The signal.** `GET /studio/packages/{id}/lifetime` (`gateway/routes/studio/packages.py::package_lifetime`) beside Keep and Restore. `store.read_lifetime` reads `state`, `ends_at` and `archived_at` of one install of the bound org, with no row lock and no org lock. **The owner rule.** One rule, `_owned_private_install`, serves the three routes. It answers None for an owner with no private install. Keep and Restore call it through `_own_private_install`, which turns None into 409 `private_only`. **The rules.** The two switches come first: `STUDIO_ORGS`, then `PACKAGE_HOST_ORGS`, each 404 with no session. Then the id, then one tenant session. `lock_for_install` holds the `apps` row `FOR KEY SHARE`, so another member, another org, an App Workshop app and an archived package get 404 `Not found`. The handler takes no body and no query (R5). It writes no audit row, because it is a read. **The answer.** 200 `{"install": null}` when the owner has no private install. Else 200 `{"install": {"state", "ends_at", "archived_at", "restore_until", "now"}}`. `restore_until` is `archived_at` plus `RESTORE_DAYS` (30 days) for an archived install, else null. `now` is the server clock. **Non-goals.** No screen (PKG-10e-2). No MCP pair. The chat tool of Keep and Restore reads it (PAR-12, task 4129). No write. No bell notes (PKG-10c). No migration. **Fences.** `tests/unit/test_package_lifetime_read.py`, `tests/unit/test_package_lifetime_read_r8.py` (in the `r8.must_run` list of `tests/fences.json`), and `EXPECTED_ROUTES` of `tests/unit/test_studio_route_gate.py` | R8: the owner of a chat app gets `ends_at`, and an IDE app gives null. After `expire_due`, the state is `archived` and `restore_until` is `archived_at` plus 30 days. A paused install gives `paused`. Ben of org A and Zed of org B get 404. An owner with only an org install gets 200 null. With `PACKAGE_HOST_ORGS` off the read is 404 and reads nothing | HIGH | AGENT-SAFE. Rung 1 of the ladder. Demo task 2908 |
| **PKG-10e-2** | **Built dark (task 2971); the captures are not taken yet.** The end-date bar on the app page. It waits on PKG-10e-1 and on the owner's preview path. **Where.** The app page `/studio/package-preview?pkg=<id>`. `/apps/<id>` redirects to it (`src/app/apps/[id]/page.tsx` is a server redirect with no UI). **The UI.** For an active private install with an end date: "Ends in N days" with a Keep button. For an archived private install: "Archived. You can restore it until <date>" with a Restore button. No bar for a paused install, a group or an org install, no private install, a null `ends_at` or a 404. **Chat parity.** Two debt rows (task 2971), paid by the chat tool of PAR-12 (task 4129). **Visual review.** Light mode, compact density, a changed accent, and beside the neighbour page | The bar shows the days left and Keep for an install that ends, and the restore date and Restore for an archived install. A Keep or a Restore removes or changes the bar at once | STD | AGENT-SAFE. D145: preview first |
| **PKG-11a** | Promotion in the store, with no route, no flag and no migration. `store.promote_to_group` holds the one UPDATE of the scope. `package_host/promotion.py` holds `share_with_people`. Both take the org lock of `install`. The share writes `app_grants` with `granted_by` set to the sharer, also on a conflict (PK-7). `grants.py` does not change | `tests/unit/test_package_promotion_r8.py` (in `--must-run`). A promotion to a group keeps the install id, the version, `installed_by`, `created_at` and each claim row. A claim of another app that overlaps the group scope raises `ClaimTaken` and writes nothing. A second install of the app at that group raises `AlreadyInstalled`. A draft, an install that is not active, an install with `ends_at`, and an owner outside the group are refused and write nothing. Org B cannot promote or share an install of org A. Two promotions at once give one winner. A share onto an existing consent row counts for the resolve and the purge. A share by a member other than the owner is refused. A promotion by a member other than the owner (`actor`) is refused. A promotion deletes the share rows of the install, and a new private install of the app shows to no old grantee. A share with a person whom another member shares the app with is refused and writes no row. A grantee who is not active does not block a promotion. A removal of a private install (`store.remove_install`) also deletes its share rows | HIGH | AGENT-SAFE |
| **PKG-11b-1** | **Not built for now (path A, owner 2026-11-13).** The org install of PKG-8b, gated on an approved live version (WS-STU J2b-1), is the share to the org. The old plan: the share to the org: `promote_to_org` in the install store (task 2174). It moves an install to the org scope only when its version has `review_status = 'approved'`. It comes after PKG-11a (`store.promote_to_group`) merges. | A share to the org without an approved version raises `ApprovalRequired`, and the install keeps its scope. An approval moves one version only. | HIGH | AGENT-SAFE, after PKG-11a merges |
| **PKG-11b-2** | The approval writer (task 2174), in the Studio store: `request_org_approval`, `approve_version` and `reject_version` in `gateway/studio/packages_store.py` (§6.2). **Built dark.** The routes of WS-STU J2b-1 call them (task 3088). WS-STU J2 owns the code, and WS-PKG calls it. | `tests/unit/test_studio_package_approval.py` and `tests/unit/test_studio_package_approval_r8.py` (in `--must-run`). The moves are `auto` to `pending` to `approved` or `rejected`. The publisher, the package owner and a member without `studio:publish` cannot approve. Org B cannot approve a version of org A. A second approve on a stale state raises `ApprovalConflict` and writes no second audit row. Two approvals at once give one winner. The manifest, bundle and hash columns do not change. | HIGH | AGENT-SAFE |
| **PKG-12** | **Built dark (2026-11-11, task 1250).** "Make it an app": Mira builds a private package from chat (`ai_studio.md` M1, grown). **The signal.** The chat tool `studio_publish` (`packages/acb_skills/acb_skills/studio_tools.py`) tells the route that the publish came from chat. The route `POST /studio/packages/{id}/versions` (`gateway/routes/studio/packages.py`, helper `_keep_install`) then passes `ends_at` = now + 30 days (PKG-Q2) to `keep_private_install` (`gateway/package_host/studio_app.py`) on the FIRST publish only. A later publish keeps the `ends_at` that the install holds. A publish from the IDE writes NULL, as before. The server reads the origin from the tool, and the tool takes no org, member or date argument (R5). The flag `PACKAGE_HOST_ORGS` keeps it dark. **Flip blocker:** the same flag gates PKG-8a and PKG-8b, so adding an org to it also starts the 30-day end date for chat apps. A member then has no route to Keep or Restore an app that ends. The owner must not add a live org before the Keep and Restore routes and the bell notes (PKG-10c) exist. **Non-goals.** The "pin a chat card or an artifact" half of `ai_studio.md` M1. A Keep or Restore route (they call PKG-10a). The expiry loop (PKG-10b) and the bell notes (PKG-10c). No migration: `package_install.ends_at` exists. **Fences.** `tests/unit/test_studio_publish_install_r8.py` (a chat publish gives about 30 days, an IDE publish gives NULL, a second publish keeps the date), `tests/unit/test_package_lifetime_r8.py` (the install hides at `ends_at`), `tests/unit/test_studio_publish_install.py` and a `studio_tools` test that the tool has no org, member or date argument | A chat publish writes the private install with `ends_at` 30 days out. An IDE publish writes NULL. A second chat publish keeps the first date. `/apps/<package id>` opens for the owner after the chat run ends | HIGH (it edits a chat tool, a route body and the install writer) | AGENT-SAFE |

### Phase P3 — Slots, sub-apps and overlays

| Id | What | Done when | Tier | Gate |
|---|---|---|---|---|
| **PKG-13** | The shared field-extension layer (§8.3): the table `package_field_value` of §5.1, the store `gateway/package_host/field_values.py` (`set_value`, `get_values`, `delete_values`), and the generated tenant files. No route, no UI and no flag | Expand-only migration (R6). `test_tenant_coverage.py` passes with a new case. R8 in `tests/unit/test_package_field_values_r8.py`: org B reads and writes none of org A's values, and an unbound session reads and writes none. A value cannot point at an install of another org. A value of the wrong type raises `FieldError` with the field key and writes nothing. An undeclared key raises `FieldNotDeclared`. `remove_install` deletes each value of the install. A pause keeps the values, and `get_values` hides them and `set_value` refuses. A `set_value` after a removal raises `InstallNotFound`. A value `None` deletes the row. `tests/unit/test_package_field_values.py` holds the writer fence | HIGH | AGENT-SAFE |
| **PKG-14** | Slots on the CRM record sheet and the task panel (§8.1). Four slices carry it: PKG-14a (built dark), PKG-14a-2 (task 2319), PKG-14a-3 (task 2320) and PKG-14b (task 2321). Re-tiered HIGH on 2026-11-08, because the door decides which member sees the values of which install | A T1 package fills a panel and a button. A T2 block in a host slot is refused at install. The host tests pass unchanged. Visual review | HIGH | AGENT-SAFE |
| **PKG-14a** | **Built dark (2026-11-08, task 1252).** The `record.field` door of §8.3, backend only. `GET /projects/tasks/{id}/package-fields` and `GET /crm/<entity>/{id}/package-fields` answer the declared fields that the viewer sees, with their values. `PUT` on `.../package-fields/{install_id}/{field_key}` with the body `{"value": ...}` writes one value, and a value `null` deletes it. The first line of each handler reads `package_host_allowed`. The answers: 404 for a hidden or missing record or install, 422 with the key for a `FieldError`, 422 `field_not_declared`, 403 for a member without CRM access, and 409 for a CRM record that a provider owns. No migration, no UI and no chat tool. The two Projects routes are class X in `skill_projects/manifest.py` until PKG-14b | A value of a private install of another member, of a group that the viewer is not in, of an install past its `ends_at`, of a paused install or of an archived app is never read. A write to it is 404 and writes nothing. A task that the viewer cannot see is 404, also with an org install. A member without CRM access gets 403. Org B reads and writes none of the values of org A. Each route is 404 while `PACKAGE_HOST_ORGS` leaves the org out. No route edits `resolve.py`, and the set of the door comes from `resolve_for`. Fences: `tests/unit/test_package_host_door_r8.py` (in the `r8.must_run` list of `tests/fences.json`), `tests/unit/test_package_host_door.py`, `tests/unit/test_package_field_values.py` and `tests/unit/test_package_field_values_r8.py` | HIGH | AGENT-SAFE |
| **PKG-14a-2** | **Built dark (2026-11-08, task 2319).** A Studio manifest declares extension fields in `contributes.fields` (§8.3). `claims_of` makes one `fields` claim for each field, keyed `<record kind>:<field key>`, with the declaration as the payload. `validate_manifest` checks each entry. No migration, no route, no UI and no flag of its own. The claims reach the resolve only while `PACKAGE_HOST_ORGS` holds the org | A published package with declared fields yields `fields` claims, and `resolve_for` shows them to a viewer who sees the install and to no viewer of another org. `validate_manifest` and `claims_of` refuse an unknown record kind, a bad key, a refused type, a duplicate in one manifest and an oversize list. A key conflict refuses the publish or the install with `ClaimTaken` (409). A key that a system package holds is never taken. Fences: `tests/unit/test_studio_field_claims.py`, `tests/unit/test_studio_field_claims_r8.py` (in the `r8.must_run` list of `tests/fences.json`), `tests/unit/test_studio_manifest.py` and `tests/unit/test_package_host_store.py` | HIGH | AGENT-SAFE |
| **PKG-14a-3** | **Built dark (2026-11-08, task 2320).** A host delete takes its extension values (§8.3). One migration (495, which was 372 at build) adds the trigger function `package_field_value_host_delete()` and one AFTER DELETE trigger on each of `pm_tasks`, `crm_leads`, `crm_contacts`, `crm_companies` and `crm_deals`. No route, no UI and no flag. It builds the owner's answer to PKG-Q30 | A host delete removes the values of that record in the same transaction, through a foreign key cascade too. The values of other records and of org B stay. The migration is expand-only (R6) and idempotent. Fences: `tests/unit/test_package_field_value_host_delete_r8.py` (in the `r8.must_run` list of `tests/fences.json`) and `tests/unit/test_package_field_value_host_delete.py` (the triggers equal `HOST_RECORD_KINDS`) | HIGH | AGENT-SAFE |
| **PKG-14b** | Task 2321. The slots, the panel and the button on the CRM record sheet and the task panel (§8.1), and a chat tool for the two Projects routes. Blocked on B1 to B6, which task 2321 names | The acceptance of the PKG-14 row. Visual review | HIGH | AGENT-SAFE |
| **PKG-14c** | (D202, task 2426) Slots on every core record page: the People profile, the Calendar event, the Email thread, the WhatsApp chat and the Knowledge page. The slot kinds and the renderer are those of PKG-14. `HOST_RECORD_KINDS` grows by one kind for each page | A new case in `tests/unit/test_shell_manifests.py`, `test_each_core_record_page_declares_the_four_slot_kinds`, fails when a core record page declares fewer than the four kinds of §8.1. A T1 package fills a panel on each page. The host tests pass unchanged. Visual review | STD | AGENT-SAFE. After PKG-14 (task 1252) and task 2321, the host-slot work that this spec does not hold yet |
| **PKG-14d** | Task 4361 (D238.7). The fifth slot kind, `record.timeline` (§8.1). The host timeline of the CRM record sheet and the task panel shows one line for each record of a package object that links to the host record, read as the viewer through the action door. The host draws the line. A follow-on of PKG-14, outside its four slices. After PKG-14b | An R8 test: a viewer who cannot read the package sees no line, and a viewer of another org sees none. A case in `tests/unit/test_shell_manifests.py` for the new kind. Visual review | HIGH | AGENT-SAFE |
| **PKG-15** | Sub-apps: `extends`, the nav sub-entry, `needs_setup` when the host is missing. **PKG-15a (Python) is built dark:** the resolve adds the host as one package need, and an entry of an install with `extends` carries `"extends": "<host id>"`. The manifest refuses `extends` equal to its own `id`. **PKG-15b (workbench) is built dark:** the nav sub-entry (`NavPane.parent`, `installNavPanes` and `mergeInstallNav` in `src/lib/shell/packageManifest.ts`, and `NavSectionBlock` in `Sidebar.tsx`). The setup row stays the PKG-6b rule (PKG-Q19 is open). The panel on each CRM account waits on PKG-14 | A sub-app of CRM shows under CRM. Without CRM it shows its setup card. A system host counts only when the viewer can use one of its entries. R8: a host that only another org holds is missing. R8: a member whose role lacks `crm` gets `needs_setup` true on a CRM sub-app. Run `uv run pytest tests/unit/test_package_host_resolve.py tests/unit/test_studio_manifest.py -q`, and `tests/unit/test_package_host_resolve_r8.py` on a real database with `-p no:xdist -rs` | STD | AGENT-SAFE |
| **PKG-16** | Overlays (§8.4), and the layer list in the J4 admin view | An overlay hides and renames a job for its scope only. An overlay that changes an action's class is refused | HIGH | AGENT-SAFE |

### Phase P4 — Arranged around the person

| Id | What | Done when | Tier | Gate |
|---|---|---|---|---|
| **PKG-17a** | The org default of §9.1, backend only: `GET` and `PUT /shell/layout`, the key `shell_layout` in `org_settings`, and the pure `resolve_layout` (no migration) | An admin PUT stores a per-role default. A member with stored pins gets their own. A member with null pins gets the role default. Org B reads none of org A's default. A non-admin PUT is 403. The flag off leaves the answer unchanged | STD | AGENT-SAFE |
| **PKG-17b** | The client reads the org default (`shellNav.ts`, `packageManifest.ts`). It starts after the PR that edits those two files. The team lens needs no slice: it is the `scope=<slug>` filter. **Built dark.** PKG-17b sends no `PUT`. The chat parity fence lists the new `GET /api/shell/layout` as exempt. The row for `PUT /api/shell/layout` comes with PKG-17c-1 (a DEBT row, paid by P-7). The default has a browser copy for each account. With no copy, the sidebar keeps its skeleton for 1.5 s at most while the first read is out | A member with null pins sees the starred apps of the role default, and a member with pins sees their own | STD | AGENT-SAFE |
| **PKG-17c-1** | Task 2969. The plumbing of the org admin form, with no screen. The BFF `PUT /api/shell/layout` passes to the gateway `PUT /shell/layout`. The pure module `src/lib/shell/orgLayoutAdmin.ts` holds `readOrgLayoutRaw` (`ok`, `off` or `fault`), `saveOrgLayout`, `toBody` and the role helpers. `refreshShellDefault` writes the saved default into the cache key of the shell. **Non-goals:** no page, no nav link, no gateway change, no migration, no order editing. **Files:** `src/app/api/shell/layout/route.ts` and its test, `src/lib/shell/orgLayoutAdmin.ts` and its test, `chat_parity.py`. **Verify:** `npx vitest run src/lib/shell/orgLayoutAdmin.test.ts src/app/api/shell/layout/route.test.ts src/lib/shell/orgLayout.test.ts` and `uv run pytest tests/unit/test_chat_parity.py -q`. **Built dark.** `PUT /api/shell/layout` is a DEBT row of P-7 and raises the ceiling of `shell` by one | A 404 reads as off. A fault, a 401 and a bad body read as a fault and never as empty. `toBody` drops `updatedBy` and `updatedAt`, a pin outside `STARRABLE`, a repeat and every pin past 64, and keeps an untouched role. A 422 gives the gateway reason | STD | AGENT-SAFE |
| **PKG-17c-2** | Task 2970. The page: Settings, Home layout. **Non-goals:** no order editing (PKG-Q13), no install hrefs (PKG-Q23), no custom role, no team lens, no gateway change. **Files:** a page under `src/app/settings/` and its test, and the Settings nav entry. **Visual review:** light mode, compact density, a changed accent, beside `/settings/agents` and `/settings/organization`. D145 preview first. **Status:** built dark (task 2970), at `src/app/settings/layout/`. Visual review: not taken on the box (no browser here). The four captures come from the PC. This PR does not merge until the owner approves the captures. Rung 2 of the ladder, demo task 2909 step 3 | An admin opens Settings, Home layout, picks for the role Member the starred panes and a preset, presses Save, and a member of that role with null pins sees those stars after a reload. A member with stored pins keeps their own. A fault read never allows a Save. An empty read asks first. A non-admin sees no form. An org not in `PACKAGE_HOST_ORGS` shows "Not turned on" | STD | AGENT-SAFE |
| **PKG-18** | The Today band, with a reason for each item (§9.3) | The band shows at most five items, each with a reason. A test shows that no stable region moves without a member action. D145 preview first. **Built client only (PKG-18a, task 1256), dark.** The source is the top five cards of the My Day feed with their `why` line, and there is no ranker. The items hold for the visit (PKG-Q15), and start again when the member takes in new cards. `todayBand.test.ts` fences the hold. The flag is `NEXT_PUBLIC_TODAY_BAND`, default off. Done when `src/lib/shell/arrangement.test.ts` passes its three checks: the band is a pure function of the feed answer, the band code imports nothing that writes the arrangement, and the sidebar order and the preset card order are equal before and after two feed answers pass through the band. Verify: `cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/shell src/lib/nav.test.ts`, then `uv run pytest tests/unit/test_chat_parity.py -q` | STD | AGENT-SAFE |
| **PKG-19a-1** | Task 3004. The open counter and the pure pin rule, browser only. **Rule:** a pane qualifies at 5 opens in the last 7 days. The rule gives one suggestion at a time, the pane with the most opens (a tie follows the pane order). A No hides that pane for 30 days. An "open" is a route change to a pane of the shell that the member may star, counted in the browser for each account. **Files:** `src/lib/shell/pinSuggest.ts` (pure), `pinSuggestStore.ts` (the browser store) and their test, and check 4 in `arrangement.test.ts`. **Non-goals:** no card, no hook on navigation, no flag, no server hide, no model call, no install href (PKG-Q23), no gateway change, no migration. **Status:** built dark. Rung 2 of the ladder, demo task 2909 | The rule suggests a pane opened 5 times in 7 days, and not at 4. It never suggests a starred pane, a pane the member does not hold, or an install href. A hide ends at the 30-day mark. Verify: `cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/shell` | STD | AGENT-SAFE |
| **PKG-19a-2** | Task 3005. The card under the "Do first" band: "You opened Field visits 9 times this week. Pin it?" Yes writes the pin through `saveShellPrefs`. No hides that suggestion for 30 days. A new public flag, default off. **Built dark (task 3005):** the hide and the counts live in the browser (owner, 2026-11-11). Yes writes only in `pinSuggestAccept.ts`. **Earlier owner question on task 3005:** the hide lives in the browser by default, or in `shell_prefs` on the server. **Visual review** and D145 preview first. Rung 2 of the ladder, demo task 2909 | A member who opens a pane 5 times in 7 days sees the card once. Yes stars the pane. No hides the card for 30 days. The flag off draws nothing | STD | AGENT-SAFE |
| **PKG-19b** | Generated personal views (§9.4). The private install with an end date is PKG-12, built. "Shows in the Today band" is NOT specified, so this slice is not dispatchable until the spec says how a view enters the band. Rung 2 of the ladder, demo task 2909 | Not set | STD | BLOCKED |
| **PKG-20** | Appearance in `user_settings` (§9.5). A new nullable column `appearance JSONB`, and `GET` and `PUT /auth/me/appearance`. The BFF route is `/api/auth/me/appearance` | For an org in `PACKAGE_HOST_ORGS`: browser 1 sets Light, Compact and Rose. Browser 2, with empty storage, opens with those three for the same member and org. Another member, and another org of the same member, keep their own. A failed read changes nothing. A change by the member before the read lands is not overwritten. The server refuses a value outside the three enums and the colour rule. An org outside the flag gets 404 on both routes and writes nothing. Tests: `test_auth_me_appearance.py`, `test_auth_me_appearance_r8.py`, `syncAppearance.test.ts`. D145 preview first | STD | AGENT-SAFE |

### Phase P5 — Code tiers

No new slices. `ai_studio.md` L1 (the T2 code block) and B5 (member logic after SBX-9) carry this phase.

**The first dispatchable slice is PKG-1.** It changes no behaviour and waits on no question.

---

## 11. What other apps do

Research of 2026-11-01. The full notes, with a "Not verified" line for each source, are the comment "Research notes, 2026-11-01" on epic 491.

| Product | What it does | We take | We do not take |
|---|---|---|---|
| **DeepSeek Harness** (vendor repo, Cordis kernel) | About 150 plugin services. Each registration returns a disposer. A plugin with an unmet need waits in `PENDING`. A UI slot has one owner | Disposal by install (§5.3), `needs_setup` (§5.4), one owner for each key (§4) | Plugins in the main process with full trust. Its own safety notice says it "must not be treated as secure or production-ready" |
| **Backstage** (vendor docs) | Every feature is an extension with an `attachTo` parent, and the host can override any extension | Built-in apps are packages too (§3) | Compiled-in third-party code |
| **VS Code** (vendor docs) | Manifest contributions, lazy activation, a remote kill | One manifest of contributions, the kill switch (§5.3) | Extension code with editor rights |
| **MCP Apps** (open standard, 2026-01-26) | A sandboxed `ui://` view, CSP from declared domains, a separate origin | The T2 rules (§7) | Optional consent for writes |
| **A2UI** (open protocol) | JSON from an approved component catalog | T1 is the default tier (§7) | A second protocol in our own client |
| **Salesforce, ServiceNow, Power Platform, Atlassian Forge** (vendor docs, excerpts) | Metadata as schema, cross-app access denied by default, layered solutions, re-consent on a permission change | Overlays within declared change points, and a visible layer list (§8.4) | Silent "top layer wins" overrides |
| **Retool, Airtable Omni, Microsoft Agent Builder** (vendor claims) | AI-built apps run with the viewer's rights. An admin limits sharing with the whole org | Promotion changes the scope of the same install (§6.2) | — |
| **Findlater and McGrenere 2004, Gajos et al. 2008** (papers) | Users prefer menus they can customize. Predictability raises satisfaction | Stable and adaptive regions (§9.2) | Menus that reorder by themselves |

**Not verified.** The Salesforce, ServiceNow, Power Platform and Forge rows rest on search excerpts. The paper rows rest on summaries, not full texts. **No source** shows an expiry for AI-built apps, so §6.2 is our own design.

---

## 12. Current file paths

Each path was read on `787269f0a`. The PKG-5b part 1 files are new on its branch. The PKG-5b part 2 files are new on its branch, which starts at `a221ab972`.

**Workbench** (`workbench/control_plane/src/`)
- `lib/nav.ts` (`NavPane`, `NAV_SECTIONS`, `visibleSections`), `lib/nav.test.ts` (14 live panes)
- `lib/shell/registry.ts` (`ShellJob`, `JOBS`), `lib/shell/presets.ts` (`CARD_KEYS`), `lib/shell/assistant.ts` (`ALSO_SERVES`), `lib/shell/gates.generated.ts`, `lib/shell/seams.test.ts`
- `lib/access.ts` (`HREF_FEATURES`, `ALWAYS_ALLOWED`)
- `lib/theme/storage.ts` (appearance in the browser)
- New with PKG-8a: `app/apps/[id]/page.tsx` (the redirect to the app page), `lib/shell/installedApp.ts` (`INSTALLED_APP_PREFIX`, `installedAppTarget`), `lib/shell/packageManifest.ts` (`installNavPanes`, `systemOwns`, `useInstallNav`), `lib/shell/manifestCache.ts` (`manifestKey`, `refreshManifest`), `lib/projectsEvents.ts` (`PROJECTS_CHANGED_EVENT`), `lib/studio/packagePreview.ts` (`previewHref`), `lib/studio/packageDelete.ts` (`forgetPackage`, `previewCopy`), `components/Sidebar.tsx` and `components/AppShell.tsx` (`MobileBottomNavInner`)
- `components/GenerativeUINode.tsx`, `lib/useCachedResource.ts`

**Gateway** (`apps/services/gateway/gateway/`)
- `routes/shell/intent.py` (`JOBS`), `routes/shell/needs.py` (`REGISTRY`, `register`), `routes/shell/search.py` (`PROVIDERS`, `SCOPE_APPS`)
- `routes/admin/me.py` (`SHELL_PRESETS`, `SHELL_CARDS`, `SHELL_PANES`)
- `retrieval/sources.py` (`REGISTRY`)
- `routes/apps/grants.py` (`is_valid_subject`, the consent row, `upsert_app_grant`), `studio/packages_store.py` (the rows of a Studio package, `first_bad_value`)
- `routes/projects/core.py` (`_MY_GROUPS_SQL`, the one group query)
- New with PKG-5b part 1: `package_host/store.py` (`install`, `ClaimTaken`, `ScopeRefused`, `InstallError.detail_for`), `package_host/sharing.py` (`OTHERS_SEE_THE_INSTALL`)
- New with PKG-5b part 2: `package_host/resolve.py` (`resolve`, `resolve_for`, `version_of`, `etag_matches`), `package_host/flags.py` (`package_host_allowed`), `routes/shell/manifest.py` (`GET /shell/manifest`)
- New with PKG-8a: `package_host/studio_app.py` (`claims_of`, `keep_private_install`, `APP_HREF_PREFIX`), `package_host/store.py` (`set_version`), `routes/studio/packages.py` (`publish`, `_keep_install`)
- New with PKG-8b: `routes/studio/packages.py` (`install_package`, `SHARE_RIGHT`), `package_host/studio_app.py` (`install_scope`, `keep_scope_install`), `studio/packages_store.py` (`lock_for_install`, `InstallTarget`)
- Changed by PKG-8b: `package_host/store.py` (`group_exists`, `OVERLAP`, the kept keys of `set_version`). `group_exists` reads `routes/projects/core.py` (`org_groups`)
- New with PKG-8e: `routes/studio/packages.py` (`uninstall_package`, `NO_REMOVE_RIGHT`), `package_host/studio_app.py` (`remove_scope_install`, `NO_INSTALL_AT_SCOPE`), `package_host/store.py` (`install_at_scope`)
- New with PKG-10d: `routes/studio/packages.py` (`keep_package`, `restore_package`, `_own_private_install`), `package_host/store.py` (`private_install_id`)
- New with PKG-10e-1: `routes/studio/packages.py` (`package_lifetime`, `_owned_private_install`), `package_host/store.py` (`read_lifetime`, `Lifetime`)
- `routes/crm/access.py` (`my_groups`, the group read of the resolve)
- New with PKG-6c-1: `package_host/shell_pins.py` (`install_nav_hrefs`, `safe_href`, `system_owns`). Changed by PKG-6c-1: `routes/admin/me.py` (`MAX_PINS`, `ShellPrefs._pins`, `stored_shell`, `get_my_shell`, `put_my_shell`, `_keep_install_hrefs`)

**Eval and CI**
- `evals/routing/shell.py` (`also_serves()` reads `load_gates()`), `.github/workflows/skill-eval.yml` (the path filter)

**Packages**
- `packages/acb_auth/acb_auth/permissions.py` (`FEATURES`, `EffectiveAccess`)
- `packages/acb_common/acb_common/app_manifests/` (D136 `App`, `Route`), and `app_manifests/shell_manifest.py` (`load_contributes`, new with PKG-5b part 1)
- `packages/acb_common/acb_common/studio_manifest.py` (`validate_manifest`, `CONTRIBUTION_POINTS`, PKG-5a), `studio_manifest.schema.json` and `workbench/control_plane/src/lib/studio/manifest.ts`
- `packages/acb_skills/acb_skills/tool_packs.py` (`PACKS`)

**Schema**
- New migrations are `infra/postgres/NNN_*.sql`. The patterns to copy are `312_jobs.sql` (the RLS block) and `315_brief_runs.sql` (two tables and a composite FK). `scripts/gen_tenant_migration.py` writes `infra/postgres/generated/`
- `infra/postgres/114_custom_apps.sql` (`apps`, `app_versions`, `app_grants`, `app_data`), `155_projects_custom_fields.sql`, `244_crm_mirror_columns.sql` (`crm_field_defs`), `239_user_settings_per_org.sql`, `240` (`shell_prefs`)
- `infra/postgres/322_apps_format.sql` (`apps.format`), `324_package_registry.sql` (PKG-4: `package_install`, `package_contribution`), `generated/04_policies.sql` (`app_grants_tenant_isolation`)

**Tests**
- `tests/unit/test_shell_intent.py` (`TestOneJobList`), `tests/unit/test_auth_me_shell.py` (`TestOneVocabulary`), `tests/unit/test_tenant_coverage.py`, `tests/unit/test_studio_catalog_r8.py` (the R8 pattern), `tests/unit/test_admin_member_purge.py`
- `tests/unit/test_package_registry_r8.py` (PKG-4), `tests/unit/test_studio_manifest.py` (PKG-5a), `tests/unit/test_shell_manifests.py`
- New with PKG-5b part 1: `tests/unit/test_package_host_store.py` and `tests/unit/test_package_host_store_r8.py`
- New with PKG-5b part 2: `tests/unit/test_package_host_resolve.py`, `tests/unit/test_package_host_resolve_r8.py` and `tests/unit/test_package_host_flag.py`
- New with PKG-8b: `tests/unit/test_studio_package_install.py` and `tests/unit/test_studio_package_install_r8.py`
- New with PKG-8e: `tests/unit/test_studio_package_uninstall.py` and `tests/unit/test_studio_package_uninstall_r8.py`
- New with PKG-10d: `tests/unit/test_package_keep_restore.py` and `tests/unit/test_package_keep_restore_r8.py`
- New with PKG-10e-1: `tests/unit/test_package_lifetime_read.py` and `tests/unit/test_package_lifetime_read_r8.py`
- New with PKG-6c-1: `tests/unit/test_auth_me_shell_install_r8.py`. Changed by PKG-6c-1: `tests/unit/test_auth_me_shell.py`
- `packages/acb_common/acb_common/settings.py` (`package_host_orgs`), `packages/acb_common/acb_common/env_guard.py` (`PACKAGE_HOST_`)
- `apps/services/gateway/gateway/routes/admin/members.py` (`_PURGE_DELETES`, `_PURGE_KEEPS`, `_OTHERS_SEE_THE_APP`)

---

**New with PKG-11a:** `gateway/package_host/promotion.py`, `tests/unit/test_package_promotion.py` and `tests/unit/test_package_promotion_r8.py`.
**New with PKG-20:** `routes/admin/me.py` (`/me/appearance`), `lib/theme/syncAppearance.ts`, `tests/unit/test_auth_me_appearance.py` and `tests/unit/test_auth_me_appearance_r8.py`.
**New with PKG-13:** `packages/acb_common/acb_common/studio_fields.py` (the one value check), `gateway/package_host/field_values.py`, `tests/unit/test_package_field_values.py` and `tests/unit/test_package_field_values_r8.py`.

**New with PKG-14a** (read on `0d2d09738`): `gateway/package_host/host_door.py` (`visible_fields`, `fields_of`, `read_fields`, `write_field`, `refusal`), `gateway/routes/projects/package_fields.py`, `gateway/routes/crm/package_fields.py` (`CRM_KINDS`, the one map from a record kind to a CRM entity). The tests are `tests/unit/test_package_host_door.py` and `tests/unit/test_package_host_door_r8.py`. Changed by PKG-14a: `gateway/package_host/field_values.py` (the required `install_ids`, `LIVE_INSTALL`, `LIVE_APP`), `gateway/routes/projects/__init__.py` and `gateway/routes/crm/__init__.py` (one import each), `apps/skills/skill-projects/skill_projects/manifest.py` (two class X rows), `tests/unit/test_projects_chat_x_pin.py` (`PENDING_TOOL`). The door reads `gateway/package_host/resolve.py` (`resolve_for`), `gateway/routes/projects/core.py` (`resolve_visibility`, `load_visible_task`) and `gateway/routes/crm/core.py` (`router`, `LEADS`, `DEALS`, `CONTACTS`, `ORGANIZATIONS`, `require_row`, `assert_writable`).

**New with PKG-14a-2** (read on `d3f85b840`): `tests/unit/test_studio_field_claims.py` and `tests/unit/test_studio_field_claims_r8.py`. Changed by PKG-14a-2: `gateway/package_host/studio_app.py` (`claims_of`, `_field_claims`), and `packages/acb_common/acb_common/studio_manifest.py` (`HOST_RECORD_KINDS`, `MAX_HOST_FIELDS`, `_check_host_fields`). The tuple `HOST_RECORD_KINDS` of `studio_manifest.py` is a copy of the tuple of `gateway/package_host/field_values.py`, because `acb_common` cannot import the gateway. `test_studio_field_claims.py` holds the two equal.

**New with PKG-14a-3:** `infra/postgres/495_package_field_value_host_delete.sql` (372 at build, 495 at merge), `tests/unit/test_package_field_value_host_delete.py` and `tests/unit/test_package_field_value_host_delete_r8.py`. The host tables are `pm_tasks` and the four CRM tables of `routes/crm/core.py` (`ENTITIES`).

## 13. Verification commands

Each slice names its own tests. These bind every WS-PKG PR:

```bash
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"   # R8 needs a database
uv run python scripts/affected_tests.py --run
uv run pytest tests/unit/test_shell_intent.py tests/unit/test_auth_me_shell.py tests/unit/test_tenant_coverage.py -q
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/nav.test.ts src/lib/shell/seams.test.ts
bash scripts/ci_local.sh
```

PKG-17c-1 adds:

```bash
cd workbench/control_plane && npx vitest run src/lib/shell/orgLayoutAdmin.test.ts src/app/api/shell/layout/route.test.ts src/lib/shell/orgLayout.test.ts
uv run pytest tests/unit/test_chat_parity.py -q -p no:xdist
```

PKG-17a adds:

```bash
uv run pytest tests/unit/test_shell_layout.py tests/unit/test_shell_layout_r8.py tests/unit/test_auth_me_shell.py tests/unit/test_chat_parity.py -q -p no:xdist -rs
```

PKG-14a adds these. It changes no workbench file. Run each R8 suite on a private database, one R8 run at a time:

```bash
export TENANT_LADDER_DATABASE_URL="${TENANT_LADDER_DATABASE_URL%/*}/<private db>"
uv run pytest tests/unit/test_package_field_values.py tests/unit/test_package_host_door.py tests/unit/test_package_host_flag.py tests/unit/test_chat_parity.py tests/unit/test_deploy_pipeline.py tests/unit/test_crm_access.py -q -p no:xdist -rs
uv run pytest tests/unit/test_package_field_values_r8.py -q -p no:xdist -rs
uv run pytest tests/unit/test_package_host_door_r8.py -q -p no:xdist -rs
uv run pytest tests/unit/test_package_host_resolve_r8.py -q -p no:xdist -rs
uv run pytest tests/unit/test_crm_access_r8.py -q -p no:xdist -rs
```

A slice that changes UI also runs the `visual-review` skill in light mode, at compact density, under a changed accent and at four widths.

PKG-14a-2 adds these. It changes no workbench file. Run each R8 suite on a private database, one R8 run at a time:

```bash
export TENANT_LADDER_DATABASE_URL="${TENANT_LADDER_DATABASE_URL%/*}/<private db>"
uv run pytest tests/unit/test_studio_field_claims.py tests/unit/test_package_host_store.py tests/unit/test_studio_manifest.py tests/unit/test_package_host_resolve.py tests/unit/test_package_host_flag.py tests/unit/test_studio_publish_install.py tests/unit/test_chat_parity.py tests/unit/test_deploy_pipeline.py -q -p no:xdist -rs
uv run pytest tests/unit/test_studio_field_claims_r8.py -q -p no:xdist -rs
uv run pytest tests/unit/test_package_host_store_r8.py -q -p no:xdist -rs
uv run pytest tests/unit/test_package_host_resolve_r8.py -q -p no:xdist -rs
```

PKG-8a adds these. Run the R8 suite on a private database, one R8 suite at a time:

```bash
export TENANT_LADDER_DATABASE_URL="${TENANT_LADDER_DATABASE_URL%/*}/<private db>"
uv run pytest -q tests/unit/test_package_host_store.py tests/unit/test_package_host_store_r8.py tests/unit/test_package_host_resolve_r8.py tests/unit/test_package_host_flag.py tests/unit/test_studio_packages_r8.py tests/unit/test_studio_publish_install.py tests/unit/test_studio_publish_install_r8.py tests/unit/test_shell_manifests.py
cd workbench/control_plane && npx vitest run src/lib/shell/installedApp.test.ts src/lib/shell/packageManifest.test.ts src/lib/nav.test.ts src/lib/navAccessAgreement.test.ts
```

PKG-8b adds these. It changes no workbench file. Run the R8 suites on a private database, one R8 run at a time:

```bash
export TENANT_LADDER_DATABASE_URL="${TENANT_LADDER_DATABASE_URL%/*}/<private db>"
uv run pytest -q tests/unit/test_studio_package_install.py tests/unit/test_studio_package_install_r8.py tests/unit/test_package_host_store.py tests/unit/test_package_host_store_r8.py tests/unit/test_package_host_resolve_r8.py tests/unit/test_studio_route_gate.py tests/unit/test_studio_package_routes.py tests/unit/test_chat_parity.py tests/unit/test_tenant_coverage.py
```

PKG-8e adds these. It changes no workbench file.

PKG-10d adds these. It changes no workbench file.

PKG-6c-1 adds these. It changes no workbench file. Run the R8 suites on a private database, one R8 run at a time:

```bash
export TENANT_LADDER_DATABASE_URL="${TENANT_LADDER_DATABASE_URL%/*}/<private db>"
uv run pytest -q -p no:xdist -rs tests/unit/test_auth_me_shell.py tests/unit/test_package_host_flag.py tests/unit/test_chat_parity.py tests/unit/test_deploy_pipeline.py tests/unit/test_tenant_coverage.py
uv run pytest -q -p no:xdist -rs tests/unit/test_auth_me_shell_install_r8.py
uv run pytest -q -p no:xdist -rs tests/unit/test_auth_me_shell_r8.py
uv run pytest -q -p no:xdist -rs tests/unit/test_studio_package_uninstall.py tests/unit/test_studio_package_uninstall_r8.py tests/unit/test_package_disposal_r8.py tests/unit/test_package_host_store.py tests/unit/test_studio_route_gate.py tests/unit/test_studio_package_routes.py
uv run pytest -q -p no:xdist -rs tests/unit/test_package_keep_restore.py tests/unit/test_studio_route_gate.py tests/unit/test_studio_package_routes.py tests/unit/test_package_host_store.py
uv run pytest -q -p no:xdist -rs tests/unit/test_package_keep_restore_r8.py
```

PKG-10e-1 adds these. It changes no workbench file. Run the R8 suite on a private database:

```bash
uv run pytest -q -p no:xdist -rs tests/unit/test_package_lifetime_read.py tests/unit/test_package_keep_restore.py tests/unit/test_studio_route_gate.py tests/unit/test_studio_package_routes.py tests/unit/test_package_host_store.py
uv run pytest -q -p no:xdist -rs tests/unit/test_package_lifetime_read_r8.py
```

PKG-14a-3 adds these. Run the R8 suites on a private database, one R8 run at a time:

```bash
export TENANT_LADDER_DATABASE_URL="${TENANT_LADDER_DATABASE_URL%/*}/<private db>"
uv run pytest -q -p no:xdist -rs tests/unit/test_package_field_value_host_delete.py tests/unit/test_package_field_value_host_delete_r8.py tests/unit/test_package_field_values_r8.py
uv run pytest -q -p no:xdist -rs tests/unit/test_package_field_values.py tests/unit/test_migration_prefixes.py tests/unit/test_tenant_coverage.py tests/unit/test_deploy_pipeline.py
```

---

## 14. Fences (R7)

| Rule | Fence |
|---|---|
| One source for each shell list | New with PKG-1: `tests/unit/test_shell_manifests.py` (the generated copy is current, and no hand-kept list remains) |
| A new table is tenant-scoped | `tests/unit/test_tenant_coverage.py` |
| No app mounts its own palette, bell, rail or ⌘K | `src/lib/shell/seams.test.ts` |
| The live pane count changes only on purpose | `src/lib/nav.test.ts` |
| Only the install store writes an install or a claim | New with PKG-5b part 1: `tests/unit/test_package_host_store.py` |
| The store refuses a duplicate claim under one lock for each org | New with PKG-5b part 1: `tests/unit/test_package_host_store_r8.py` |
| Only a share by the owner keeps a private install | `tests/unit/test_admin_member_purge.py`, `tests/unit/test_package_host_store_r8.py` |
| Two installs of one app never conflict, and a group counts its active members only | `tests/unit/test_package_host_store_r8.py`, `tests/unit/test_package_host_store.py` |
| A refusal never names the private install of another member | `tests/unit/test_package_host_store.py`, `tests/unit/test_package_host_store_r8.py` |
| The resolve shows an install only to the viewers of §5.2, and reads the one share rule | New with PKG-5b part 2: `tests/unit/test_package_host_resolve_r8.py`, `tests/unit/test_package_host_resolve.py` |
| `GET /shell/manifest` answers 404 while `PACKAGE_HOST_ORGS` leaves the org out | New with PKG-5b part 2: `tests/unit/test_package_host_flag.py` |
| `/auth/me` adds the slug of an install only while `PACKAGE_HOST_ORGS` holds the org, and the access set splits it | New with PKG-7: `tests/unit/test_auth_me_features.py`, `tests/unit/test_auth_me_install_features_r8.py` |
| A publish keeps one private install of the owner, moves it on the next publish, and a refusal rolls the publish back | New with PKG-8a: `tests/unit/test_studio_publish_install_r8.py` (in the `r8.must_run` list of `tests/fences.json`), `tests/unit/test_studio_publish_install.py` |
| The sidebar keeps the entry of an installed Studio app, and `/apps` has the gate of the app page | New with PKG-8a: `src/lib/shell/installedApp.test.ts`, `tests/unit/test_shell_manifests.py` |
| The shell modules of every page (`packageManifest.ts`, `liveRefresh.ts`, `manifestCache.ts`) reach no component and no chat renderer, through any chain of value imports | New with PKG-8a fix round 2: `src/lib/shell/shellImports.test.ts` |
| Removal leaves no contribution, and a pause hides the install at the next read | New with PKG-9: `tests/unit/test_package_disposal_r8.py` |
| A promotion keeps the install, and only a share by the owner counts | New with PKG-11a: `tests/unit/test_package_promotion_r8.py` |
| Only the Studio store moves `app_versions.review_status`, one version at a time, and the publisher or the owner never approves | New with PKG-11b-2: `tests/unit/test_studio_package_approval.py`, `tests/unit/test_studio_package_approval_r8.py`, `tests/unit/test_studio_packages_store.py`, `tests/unit/test_studio_package_delete.py` |
| The server copy of appearance holds no value outside the enums and the colour rule | New with PKG-20: `tests/unit/test_auth_me_appearance.py` (includes the TS and Python accent sample fence) |
| An expired install keeps its claims until the deletion, and a restore brings back the same rows | New with PKG-10a: `tests/unit/test_package_lifetime_r8.py` |
| Only the owner keeps or restores, and only the private install. Another member and another org get 404, and the switch off is 404 with no session | New with PKG-10d: `tests/unit/test_package_keep_restore.py`, `tests/unit/test_package_keep_restore_r8.py` |
| Only the owner reads the lifetime, and only of the private install. An owner with no private install gets 200 null. The store read takes no lock and writes nothing | New with PKG-10e-1: `tests/unit/test_package_lifetime_read.py`, `tests/unit/test_package_lifetime_read_r8.py` |
| Only the field store writes an extension value, and a value of the wrong type is refused | New with PKG-13: `tests/unit/test_package_field_values.py`, `tests/unit/test_package_field_values_r8.py` |
| A host delete takes the values of its record, through a cascade too, and never the values of another org. Each kind of `HOST_RECORD_KINDS` has its trigger | New with PKG-14a-3: `tests/unit/test_package_field_value_host_delete_r8.py` (in the `r8.must_run` list of `tests/fences.json`), `tests/unit/test_package_field_value_host_delete.py` |
| The org wins (PKG-Q6): a private claim never blocks an org or a group install, and an org or a group claim still blocks a private claim | New with PKG-8b: `tests/unit/test_package_host_store_r8.py` (the overlap cases), `tests/unit/test_package_host_store.py`, `tests/unit/test_studio_package_install_r8.py` |
| An org install and a group install each need `studio:publish` (D180.3), a group must exist in the org, a stale `version` is 409, and a refusal writes nothing and no audit row | New with PKG-8b: `tests/unit/test_studio_package_install_r8.py` (in the `r8.must_run` list of `tests/fences.json`), `tests/unit/test_studio_package_install.py` |
| `install_package` and `uninstall_package` are the two readers of `studio:publish` in `routes/studio`, in any quote style (a syntax-tree check), and no file reads `.access.has(` | New with PKG-8b, widened by PKG-8e: `tests/unit/test_studio_route_gate.py` |
| A kept key stays its own in `set_version`, and a new key meets the full overlap | New with PKG-8b fix round 1: `tests/unit/test_package_host_store_r8.py`, `tests/unit/test_studio_package_install_r8.py` |
| The install route locks the `apps` row before the org lock of the install store, so it never holds that lock while it waits for a publish | New with PKG-8b: `tests/unit/test_studio_package_install_r8.py`, `tests/unit/test_studio_package_install.py` |
| An uninstall needs `studio:publish`, removes the claims and the values in one transaction, shows a hidden private claim again, and a refusal writes nothing and no audit row | New with PKG-8e: `tests/unit/test_studio_package_uninstall_r8.py` (in the `r8.must_run` list of `tests/fences.json`), `tests/unit/test_studio_package_uninstall.py` |
| With the flag on, `PUT /auth/me/shell` stores an install href only when the viewer's own resolve holds it, and drops the rest in silence. With the flag off, it answers 422. An unsafe href answers 422 in each mode | New with PKG-6c-1: `tests/unit/test_auth_me_shell_install_r8.py` (in the `r8.must_run` list of `tests/fences.json`), `tests/unit/test_auth_me_shell.py` |
| A stable region moves only on a member action | New with PKG-18: `src/lib/shell/arrangement.test.ts` |
| The field store reads and writes only the installs of the set that the door passes, and only an install that is live by the predicates of the resolve | New with PKG-14a: `tests/unit/test_package_field_values.py`, `tests/unit/test_package_field_values_r8.py` |
| The door takes its set from `resolve_for` and keeps no copy of the resolve. It keeps only the winners of the record kind, drops a system entry and an install that needs setup, and checks the host record with the rule of the host app | New with PKG-14a: `tests/unit/test_package_host_door.py`, `tests/unit/test_package_host_door_r8.py` (in the `r8.must_run` list of `tests/fences.json`) |
| A Studio manifest makes one `fields` claim for each declared field, on a known record kind only. A key conflict refuses the publish or the install, and a system key is never taken | New with PKG-14a-2: `tests/unit/test_studio_field_claims.py`, `tests/unit/test_studio_field_claims_r8.py` (in the `r8.must_run` list of `tests/fences.json`), `tests/unit/test_studio_manifest.py` |

---

## 15. Owner questions

The owner accepted PKG-Q1 to PKG-Q5 as recommended on 2026-11-01 (D147).

| Id | Question | Answer |
|---|---|---|
| PKG-Q1 | Do built-in apps become packages on the same manifest? | **Yes.** Their views stay code (T0) |
| PKG-Q2 | How long does an app made in chat live? | **30 days unless kept.** Then 30 days in the archive, then deletion (§6.2) |
| PKG-Q3 | May a company app add a panel or a button to a built-in page? | **Yes**, T1 only, into declared slots (§8) |
| PKG-Q4 | How far may the product rearrange itself for each person? | **It suggests and never moves** a stable region (§9.2) |
| PKG-Q5 | Which harness lessons go first? | **Replay tests and logged model inputs**, then the goal record. `web_research.md` §8 carries them |
| PKG-Q7 | What is the end date of a restored install? | **30 days after the restore** (owner, 2026-11-07). The other option was NULL, so that a restore also keeps the install |
| PKG-Q8 | Does a paused install expire? | **No** (owner, 2026-11-07). A restore makes an install active, so an archive of a paused install would undo the kill switch of J3. The flip of `PACKAGE_EXPIRY_ENABLED` is owner-only, because the delete is one-way |
| PKG-Q10 | May a holder of `studio:publish` approve their own share to the org? | **No, another holder approves.** The publisher of the version and the owner of the package cannot approve it (owner, task 2174, 2026-11-07). PKG-11b-2 builds the rule. **Amended 2026-12-07** (owner, "yes go", epic 5541): the owner may approve their own version in the org install only, behind `STUDIO_SELF_INSTALL_ORGS` (STU-CF-1a, §6.2) |
| PKG-Q6 | May the private claim of a member, for a DIFFERENT app, block an org install? | **The org wins** (option 1). Decided by the owner on 2026-11-07 at 03:22 UTC, task 1246. An org or group install takes the key, also where the private install of a different app claims it. The member sees the org app at that key, and reaches the private app from the Studio library. Built in PKG-8b (§4) |
| PKG-Q9 | On a promotion to a group, do named people outside the group lose the app? | **No.** The store refuses the promotion while such a share exists (default, PKG-11a) |
| PKG-FQ1 | Does an extension value belong to the install or to the app? | **The install** (default, PKG-13). It matches §0 and the one disposal path of §5.3, and a promotion keeps the install id. The cost: a private install and an org install of one app hold separate values |
| PKG-Q13 | Does "sidebar order" mean the default star set per role (default, built in PKG-17a) or a real order (this amends the star-model rule of `navigation_shell.md` §3.2b)? And does the default apply only to a member with null pins (default) or also to new apps? | **OPEN.** The defaults are built. The owner may change them |
| PKG-Q14 | Is the Today band flag a public build flag, or a `PACKAGE_HOST_ORGS` entry through the manifest? | **OPEN.** Default: the public flag `NEXT_PUBLIC_TODAY_BAND`, as `NEXT_PUBLIC_BRIEF_CARD` is |
| PKG-Q15 | Is the band live, or built once each morning? | **OPEN.** Default: stable within a visit. The band sets its items again when the member takes in new cards, and once when the first fresh answer arrives. A poll adds no item, so the column under the band does not move |
| PKG-Q16 | Does the band sit above the feed column as a summary, or replace the top of the column? | **OPEN.** Default: above the column. The column stays whole. The preview shows that the band repeats the top cards of the column, and it is about 338 px tall. The owner decides between "above as a summary" (built) and "replace the top of the column" |
| PKG-Q17 | What does the band draw when it has no item? | **OPEN.** Default: nothing |
| PKG-Q18 | What is the heading of the band? | **OPEN.** Default: "Do first". The calendar rail is "Today", so two "Today" headings would show |
| PKG-Q11 | Who sees the setup row? | **OPEN.** Every member whose resolve says needs_setup (now, only with a setup_href), or the installer and admins only? |
| PKG-Q12 | May an install with `ends_at` set be shared or promoted? | **No** (default, PKG-11a). Keep comes first (§6.2) |
| PKG-Q19 | Where does the setup card of a missing host link? | **OPEN.** Default: the install payload names `setup_href`. PKG-6b draws a setup row only when `setup_href` is a valid same-origin path |
| PKG-Q20 | With the flag on, what does a save do with a stale or a foreign install href? | **OPEN.** Default: it drops the href in silence, so no answer tells an install that exists from one that does not. The other choice is a 422. Built in PKG-6c-1 |
| PKG-Q21 | Is a sub-entry of PKG-15b starrable on its own? | **OPEN.** Default: yes |
| PKG-Q22 | Does a new org install show in the sidebar of each member until the member hides it? | **OPEN.** Default: yes, by rule 4 of `navigation_shell.md` §3.2b |
| PKG-Q23 | May the org default of PKG-17a name an install href? | **OPEN.** Default: no |
| PKG-Q24 | What is the new cap of `pins` and `known`? | **OPEN.** Default: 64. Built in PKG-6c-1 |
| PKG-Q25 | Which installs' fields does a viewer see on a host record? | **OPEN.** Default, built in PKG-14a: the winners of the resolve, one winner for each key (§5.2). The cost, with PKG-FQ1: when an org install and a private install of one app both exist, the viewer sees the org install. The values of the private install do not show |
| PKG-Q26 | Who may write an extension value? | **OPEN.** Default, built in PKG-14a: each member who may edit the host record. For a task that is each member who can see it, and for a CRM record each member who passes the CRM gates |
| PKG-Q27 | What deletes the values when a member deletes the host record? | **Folded into PKG-Q30.** The owner chose AFTER DELETE triggers on the host tables (task 2320), and PKG-14a-3 built them |
| PKG-Q28 | Does a `fields` key conflict refuse a publish or an install? | **Folded into PKG-Q29**, which asks the same question |
| PKG-Q29 | Does a `fields` key conflict refuse the publish or the install, or does the install go in without that field? | **OPEN.** Default, built in PKG-14a-2: it refuses with `ClaimTaken` (409), as a `nav` or a `jobs` conflict does. A key that a system package holds stays with the system package. The cost found by the Opus review: a fields key is the first claim key that two different Studio apps can share. Nav keys and job keys hold the app id, so no two apps collided before. When an org or group install holds a fields key, no route in the product can free it. No route calls `store.pause_install`, `resume_install` or `remove_install`, and the held-key check has no filter on app status or install state, so a paused install or an archived app still holds the key. Only the owner of the holding package can free the key, by publishing a version without the field and installing it again. Until PKG-9 ships its routes, open `PACKAGE_HOST_ORGS` to a real org only with this cost in view. A private claim never blocks an org or group install (PKG-Q6), so a member cannot squat an org key from a private draft. PKG-Q28 of PKG-14a asked the same question and folds into this row. |
| PKG-Q30 | What happens to the extension values when a member deletes the host record? | **The values go with the record** (the owner, task 2320). AFTER DELETE triggers on the host tables delete them in the same transaction (§8.3). PKG-14a-3 builds it. PKG-Q27 of PKG-14a asked the same question and folds into this row |

**PKG-Q6 in detail.** Before PKG-8b the private claim blocked the org install, because an org claim conflicted with every claim. So a member could squat on a key, and no route removed the install before PKG-9. The owner had two options and chose the first:
1. **The org wins (chosen).** The org install goes in, and the resolve shows the org claim in place of the private claim (§5.2).
2. **An admin disposes.** The store still refuses the org install. An admin route disposes of the blocking install first.
