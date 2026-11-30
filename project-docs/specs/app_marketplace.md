# The App Store: ready apps that install in one step and keep their updates (WS-MKT)

> **Product:** Metorite · **Feature:** the App Store (the marketplace of D207) · **Updated:** 2026-11-30 · **Owner:** vjvarada

> **Status:** 🆕 **ACTIVE, 2026-11-30 (D207, MKT-0, task 2820). Nothing of this spec is built.** The package layer under it is built dark (`package_host.md`).

> **Verified against code on 2026-11-30** at `origin/main` `7cd65dff59`, for each path of §15.

> **Board:** epic WS-MKT, task 2818, in the Package Host project. §13 holds the slices.

> **Decisions:** D207 is the base. D12, D49, D87, D89, D109, D180, D187, D196, D205, D211, D238 and D241 bind it.

> **Gate summary:** each build slice is AGENT-SAFE and ships dark. §13 names the owner acts.

---

## 0. The answer in one screen

1. **The store is the marketplace of D207.** A company opens it, reads what an app does, and installs the app in one step.
2. **Stage 1 lists first-party apps.** Metorite reviews them in the repository. Each install runs inside the company that installs it.
3. **An install is a base plus an overlay.** The base is the reviewed version, and the company never edits it. The company's changes are rows beside it.
4. **An update is a three-way merge.** A clash pauses only the part that clashes.
5. **An uninstall keeps the data.** The store makes a snapshot first and offers an export.
6. **No second system.** The store uses the one manifest, the one package registry, the one approval record and the one setup status.

**The first demo** is task 4459 (Package Host Rung 6, WS-FO FO Rung 4). A fresh sample company installs "Online consultations" and "Patient records" in one step. A setup wizard asks for the settings. An uninstall keeps the data and offers an export.

---

## 1. Scope and non-goals

### 1.1 In scope

1. The listing: what the store shows about one app (§5).
2. The first-party registry of reviewed apps in the repository (§5).
3. The install of a listed app, with its record of origin (§6).
4. The setup wizard of the setup items of an app (§7).
5. The uninstall snapshot, the export and the restore (§8).
6. The overlay rules and the three-way merge of an update (§9).
7. The private catalog of one company, stage 2 (§10).
8. The store page and its shell manifest (§11).

### 1.2 Non-goals

1. **No third-party publisher and no paid app.** D207.3 holds both for a later owner decision.
2. **No money.** An app costs no fee. It spends AI credits (D207.2, STU-Q7).
3. **No code from a stage-1 bundle runs in the platform.** A listed app holds declarative parts only (tier T1 of `package_host.md` §7). It may name a first-party logic module that the repository holds (`ai_studio.md` B4).
4. **No app crosses companies.** A running app never leaves its company (D187). A bundle comes from the repository, and each install copies it into one company.
5. **No ratings, reviews or cross-company counts in stage 1.** They need a privacy decision first.
6. **No sample data in a bundle in the first release.** A person enters sample data by hand.
7. **No automatic update.** A person starts each update.
8. **No version range between apps.** A dependency names an app, never a range.
9. **No new package system.** `package_host.md` owns the registry, the scopes, the lifetimes and the contribution points.

---

## 2. Terms

| Term | Meaning |
|---|---|
| **Store** | The App Store. The marketplace of D207 |
| **Listing** | What the store shows about one app, at one version |
| **Bundle** | The files of one listing in the repository: the manifest and the listing file |
| **Preset** | A named list of listings that one step installs together (`building_blocks.md` §4.2) |
| **Origin** | The row that says which listing and version an installed app came from |
| **Base** | The version of the bundle that the company installed. It never changes |
| **Overlay** | The changes of one company, as operations on named components |
| **Component** | One named part of a manifest, such as a field or a view (§9.2) |
| **Update** | A move of an installed app to a newer bundle version |
| **Detach** | The act that ends the link to a listing. The app then gets no more updates |

---

## 3. The stages

| Stage | What it holds | Who publishes | State |
|---|---|---|---|
| **1** | First-party apps, standard apps included | Metorite, through a reviewed pull request | This spec, slices MKT-1 to MKT-7, MKT-14 and MKT-15 |
| **2** | The private catalog of one company | A holder of `studio:publish` in that company | This spec, slice MKT-8 |
| **3** | Third-party publishers and paid apps | Not decided | **OWNER-GATE.** D207.3. The old rows MKT-9 and MKT-10 are not cut |

**Standard apps are listings** (D207.7). A company turns one on from the store, with no review step of its own. A standard app gets no private API, table or hook (D207.8, §12).

---

## 4. The model

```text
repository bundle (versioned, reviewed)
        |  install: copy into the company
        v
 app + base version  <--- origin row (listing, version, hash)
        |  the company's overlay operations (rows)
        v
 merged manifest = a normal published version of the app
        |  the one install row (package_host.md §5)
        v
 members of the scope see the app
```

1. **One manifest.** A bundle holds a plain Studio manifest. The A2 validator checks it. No second manifest shape exists (D205).
2. **The runtime reads one manifest.** Each update and each overlay change publishes a normal version of the app. The resolve, the views, the actions and the objects read that version. They learn no store concept.
3. **The base stays in the company.** The base version is a row of `app_versions`. So a later merge needs no old bundle in the repository.
4. **Copy and edit is refused.** A linked app refuses a direct draft edit (§9.1). A company that wants to edit freely detaches the app.

---

## 5. The listing and the bundle (MKT-1)

### 5.1 One registry

**The registry is `packages/acb_common/acb_common/studio_templates/`.** It holds the templates of STU-K1a today. A listed app is a template with a version and a listing file. Do not add a second registry (D205).

| File | Holds |
|---|---|
| `<id>.json` | The manifest, as today. Its `id`, `name` and `purpose` are the name and the summary of the listing |
| `<id>.listing.json` | `version` (semantic, such as `1.0.0`), `publisher` (`metorite` in stage 1), `category`, `description`, `support`, `data_statement`, `licence`, `locked` (component keys) and `standard` (true for a standard app) |
| `presets.json` | Each preset: `id`, `name`, `purpose` and the list of listing ids, in install order |
| `versions.lock.json` | For each listing: each released version and the SHA-256 of its canonical manifest JSON |

A template with no listing file stays a template. The route `POST /studio/packages/from-template` stays as it is. It makes a private copy with no origin.

### 5.2 The listing contract

A listing shows these facts. The page computes each fact from a source, and no person types a count by hand.

| Fact | Source |
|---|---|
| Name, summary | The manifest |
| Version, publisher, category, description, support, data statement, licence | The listing file |
| What it makes: the count of objects, fields, views, pages and workflows | The manifest |
| What it reads, writes and sends, who sees it, its connections and its runtime kind | `acb_common/studio_consent.consent` (J6a) |
| What it needs: features, packages and connections | `needs` and `connections` of the manifest |
| The setup items | `contributes.setup` (§7) |
| State in this company: not installed, installed, update waiting, or detached | The origin row |

A listing shows no price.

### 5.3 The rules of a version

1. **A released version never changes.** A change to a manifest needs a new version. The lock file holds the old hash.
2. **A version rises.** The new version is higher than each released version of that listing.
3. **Deprecate before removal.** A bundle marks a field deprecated for one version before a later version removes it. This mirrors R6.
4. **A removed listing keeps its installs.** The page says that the app is no longer listed. No update comes.
5. **A listing passes the validator and the action catalog.** It holds no colour, no pixel size and no credential (`ai_studio.md` §1.2).

**Fence:** `tests/unit/test_studio_bundles.py` (planned, MKT-1) holds rules 1, 2, 3 and 5.

---

## 6. The install (MKT-6)

### 6.1 The route

`POST /studio/store/{listing_id}/install` with the body `{"scope": "org"}` or `{"scope": "group:<slug>"}`, the `version` and the `consent_hash`. The member and the company come from the session (R5).

The route checks in this order. A refusal writes nothing.

1. The switches `STUDIO_ORGS`, `PACKAGE_HOST_ORGS` and `MARKETPLACE_ORGS`. A company outside one gets 404, and no session opens.
2. The right `studio:publish`. A miss is 403 `forbidden`.
3. The scope, with the one parser of PKG-8b. A group must exist in the company.
4. The listing and the version, from the registry. An unknown listing is 404. Another version than the current one is 409 `version_changed`.
5. The consent. The server computes the hash of the consent of the manifest. A different hash is 409 `consent_changed`.
6. No linked origin of this listing in the company. Else 409 `already_installed`.
7. No live package of the installer with the manifest id. Else 409 `package_exists`, with a link to that copy.
8. The claims of the new install meet the conflict rules of `package_host.md` §4. Else 409 `claim_taken`.

### 6.2 What one install writes

All writes run in one transaction, so a failure leaves no half install.

1. The app row, through `studio/packages_store.create_package`. The installer owns it.
2. Version 1 from the bundle manifest, through the one publish path.
3. The approval of that version (§6.3).
4. The objects, through `objects_store.sync_objects`.
5. The install at the asked scope, through `package_host/studio_app.keep_scope_install`. The store install writes no private install.
6. The origin row (§6.4).
7. One `app_audit` row, op `package.install`, with the listing id, the version and the hash.

An unmet connection makes the install `needs_setup` (`package_host.md` §5.4). It never fails the install. The install copies no secret.

### 6.3 The approval of a reviewed bundle (MKT-Q5)

Today an organization install needs an approved version, and the publisher and the owner cannot approve it (PKG-Q10). A company with one admin would then never finish an install.

**The default (MKT-Q5, recommended and open):** the review of Metorite approves a version whose manifest hash equals a released hash of the lock file. The package store writes `review_status = approved` for that version only. It writes one `app_audit` row, op `package.review`, with the source `bundle`, the listing, the version and the hash.

1. Only `studio/packages_store.py` writes `review_status`, as today.
2. The server computes the hash from the bytes that it writes. It takes no hash from the request.
3. A version that differs by one byte gets no bundle approval. It needs the J2 approval of another holder of `studio:publish` (D180).
4. If the owner refuses MKT-Q5, rule 1 to 3 do not build. The install then asks for the J2 approval and answers 202, as path A does today.

**MKT-6 does not merge** until the owner answers MKT-Q5 on task 2820.

### 6.4 The origin row

The new table `package_origin` is tenant-scoped, with ENABLE and FORCE row level security (R5). The migration takes the next free number at build time (R1). It is expand only (R6).

| Column | Rule |
|---|---|
| `organization_id`, `id` | The tenant columns of `324_package_registry.sql` |
| `app_id` | FK to `apps`, ON DELETE CASCADE. Unique in the company |
| `listing_id`, `bundle_version`, `bundle_sha256` | The linked bundle |
| `base_version` | The `app_versions.version` that holds the base |
| `state` | `linked` or `detached` |
| `installed_by` | The member who installed. It is an audit fact, so the member purge keeps the row and MKT-6 states that rule in `routes/admin/members.py` |
| `created_at`, `updated_at` | Timestamps |

One partial unique index keeps one `linked` origin for each listing in a company.

A holder of `studio:publish` may update, uninstall and detach a linked app, even when the installer left. A departed owner never locks a store app (see task 1704 for the delete of a departed owner's app).

### 6.5 A preset installs together (MKT-4)

`POST /studio/store/presets/{preset_id}/install` takes one scope and one consent hash for each listing. It installs the listings in the order of the preset, in one transaction. A refusal on any listing writes nothing. The page shows one consent screen with each app on it.

A listing that needs another listing (`needs: {"package": ...}`) installs the other one first. A cycle is a registry error, and MKT-1 refuses it.

---

## 7. The setup wizard (MKT-6b)

**One setup status.** `gateway/setup_status.py` is the one function (D196, `personalization.md` §18). The wizard adds no second status and no second table.

1. A manifest declares its items in `contributes.setup`. Each item has an `id`, a `title`, a `why` line, a `kind` and a `target`.
2. The kinds are `connection`, `record` and `core`. `connection` is done when the connection of that name is met. `record` is done when the named object holds one record. `core` points at a step id of the setup registry.
3. `setup_status` reads the items of the installs that the member sees. It reads counts only, never content.
4. The page `/studio/store/setup/<app id>` draws the items in the manifest order, with the state of each one. Each item links to the place that fixes it. The page writes nothing.
5. The item list never holds a hand-written entry for one app.

`setup` is a new contribution point. Its migration widens the CHECK `package_contribution_point` (`package_host.md` §4, expand only). `CONTRIBUTION_POINTS` in `studio_manifest.py` gains it in the same slice.

---

## 8. Uninstall, export and restore (MKT-7)

### 8.1 What an uninstall does today

PKG-8e removes one install row (`package_host.md` §5.3). The claims and the extension values go by cascade. The app row, its objects and its records stay. Nothing keeps a copy of the values.

### 8.2 The snapshot

1. `studio_app.remove_scope_install` writes a snapshot between `store.install_at_scope` and `store.remove_install`, in the same transaction.
2. `package_uninstall` holds one row: the app, the scope, the version, who removed it, the time and `purge_after` (30 days later).
3. `package_uninstall_value` holds the extension values of the install, with the columns of `package_field_value`. Both tables are tenant-scoped with FORCE row level security (R5), expand only (R6).
4. A delete of a host record removes its snapshot values too. The function `package_field_value_host_delete()` gains that statement. So a deleted record leaves no value behind.
5. The daily expiry loop of PKG-10b removes a snapshot after `purge_after`.
6. The records of the app stay, as today. Only `DELETE /studio/packages/{id}` removes them, with its preview and its confirm step.

### 8.3 The export

`GET /studio/packages/{id}/export?format=json` or `format=csv`, for a holder of `studio:publish`.

1. The export reads each object through `query_records` as the member who asks. So row rules apply (C8).
2. It leaves out each restricted field (C9, task 1417) and each field that `studio_consent` names as sensitive. When it cannot tell, it leaves the field out.
   Until C9 is on `main`, the manifest has no restricted field type. MKT-7 refuses to export an app that declares one.
3. The patient copy of FO-16 is the one named exception for restricted data. This export does not use it.
4. A CSV cell that starts with `=`, `+`, `-`, `@`, a tab or a return gets a quote prefix. So a spreadsheet runs no formula.
5. It holds the extension values that the member may read, the manifest and the version.
6. It lists each file of a record by name and id. The file bytes are a later slice.
7. Each export writes one `app_audit` row, op `package.export`, with the counts and no content.

The uninstall answer carries the export link. The store page offers the export before the confirm step.

### 8.4 The restore

Within 30 days, `POST /studio/packages/{id}/install` with `restore: "<snapshot id>"` puts the install back at the same scope.

1. The restore installs the live version, as each install does. The claims come from that manifest.
2. The values come from the snapshot, under the new install id.
3. The store leaves out a value of a host record that no longer exists. It also leaves out a field that the version no longer declares. The answer counts both.
4. The rights are the rights of the install.

---

## 9. The overlay and the update (MKT-2 and MKT-3)

### 9.1 A linked app has one way to change

While the origin is `linked`, the package store refuses a draft write, a publish and a rollback of a member. The answer is 409 `store_app`, with the two choices: change it with an overlay, or detach it. The store paths of §6 and §9 are the only writers. A detach sets the origin to `detached`. After that the app edits like any other app, and it gets no more updates.

### 9.2 Components

A component has a stable key. The key never changes between versions.

| Component | Key |
|---|---|
| An object, without its fields | `object:<name>` |
| A field | `field:<object>.<field>` |
| The rules of an object | `rules:<object>` |
| An action, a view, a page, a workflow | `action:<id>`, `view:<id>`, `page:<id>`, `workflow:<id>` |
| The rail | `nav` |
| The skill, and each other top-level key | `skill`, `top:<key>` |

### 9.3 The overlay (MKT-2, built as PKG-16)

The overlay mechanism belongs to `package_host.md` §8.4 and task 1254, PKG-16. The board audit merged MKT-2 into it. This spec adds these rules for a linked app. PKG-16 builds them.

1. An overlay is a list of operations on components. An operation adds a field, a view column, a rule or a workflow step. It can also relabel or hide.
2. An operation never removes a base component and never changes the type of a base field.
3. A component in `locked` takes no operation. The refusal names the component.
4. Each overlay change publishes a new version: the bundle version of the origin with all operations. The validator checks the result.
5. That version differs from the bundle. So it needs the J2 approval before the organization install moves (D180).
6. An overlay never widens a permission, removes a check or changes an action class.
7. The overlay rows are tenant-scoped with FORCE row level security.

### 9.4 The three-way merge (MKT-3)

The merge is a pure function, `acb_common/studio_merge.py`. Its inputs are the base manifest, the new bundle manifest and the overlay operations. It calls no model and reads no database.

| Case, for one component | Result |
|---|---|
| The bundle changed it, and no operation touches it | Take the new one |
| An operation touches it, and the bundle did not change it | Keep the operation |
| Both changed it, and in different properties | Merge both |
| Both changed the same property | **Clash.** Hold the component at the base with the operation |
| The bundle removed or retyped what an operation uses | **Clash.** Hold the component |

1. A clash pauses only that component (D207.4). The member picks "keep mine", "take new" or "edit". The choice replaces or removes the operation.
2. A held result that fails the validator stops the whole update. The refusal names the component. Nothing moves.
3. `sync_objects` refuses a removed or a changed field today. So an update that removes or retypes a field waits for the data upgrade of `ai_studio.md` C20. Until then the merge holds that component.
4. `sync_objects` also refuses a changed field label today. MKT-3 lets it change a label, because a label changes no data.
5. A new required field on an object with records stops the update, as today.

### 9.5 Preview, apply and undo

1. `GET /studio/store/installed/{app_id}/update` gives the preview. It lists each added, changed and removed component and each clash. It shows the data effect and what the new version widens (`studio_consent.widens`). It writes nothing.
2. `POST` on the same path applies it with the preview token and the choices. A version that widens needs a new consent hash.
3. When the merged manifest equals the bundle, the bundle approval of §6.3 applies. In each other case, for example with an operation or a held component, J2 applies.
4. The apply keeps the version number from before the update, and the operations.
5. The undo returns to that version through the rollback of the package store. It restores the origin row. Data that members wrote in new fields stays in storage and shows in no view. We cannot remove it by an undo.

---

## 10. The private catalog, stage 2 (MKT-8)

A company lists its own approved app so that other groups can install it.

1. A holder of `studio:publish` lists one approved version, with a title, a summary and a category. The scope is the company or one group.
2. The table `store_listing` is tenant-scoped with FORCE row level security.
3. An install from the private catalog is the install of PKG-8b of the same app. It copies nothing and writes no origin row.
   For a listed app, each holder of `studio:publish` may install it for a listed scope, not only the owner.
4. A newer approved version reaches the install when the holder moves it, as today.
5. No listing leaves the company. G14 export (`ai_studio.md`) stays the one way to move an app between companies, and it is not a listing.

---

## 11. Shell manifest

The store is a page of AI Studio (MKT-Q6, recommended and open). It adds no sidebar pane, so `launch_surface.md` §2 and `nav.test.ts` do not change. D89 and `navigation_shell.md` §5 bind it.

| Field | Value |
|---|---|
| `href` | `/studio/store`, a page under the `studio` pane |
| `label` | App Store |
| `team` | `studio` |
| `feature` | `studio`, the gate of every Studio route |
| `blurb` | Install a ready app for your company |
| `jobs` | `add-app`, verb "Add an app", fields `q` (search words), form route `/studio/store?do=add`. `update-apps`, a link job "Update my apps", route `/studio/store?view=updates` |
| `search` | None. The page filters its own list |
| `needs` | `store_upgrades`: for a holder of `studio:publish`, an app with an update or a clash. The setup row of PKG-6b shows an unfinished setup |
| `cards` | None |
| `agent` | The one assistant, Mira, through the chat tools below |
| Chat tools | `studio_store_list` (read). `studio_store_install`, `studio_store_uninstall`, `studio_store_update` (write, one card each) |

A member with no `studio:publish` reads the store and sees "Ask an admin to install". The page mounts no palette, bell, assistant rail or ⌘K listener.

**Fences:** `src/lib/shell/seams.test.ts`, `tests/unit/test_shell_manifests.py`, `tests/unit/test_shell_intent.py` (one job list) and `tests/unit/test_chat_parity.py`.

---

## 12. One capability set (MKT-15)

A listed app and a standard app have the same powers (D207.8). `tests/unit/test_app_capability_parity.py` (planned) proves it:

1. Each listing passes `validate_manifest` with the action catalog.
2. Each `uses` of a listing is an object operation or a catalog action. A logic module name is one that the repository holds.
3. No gateway or workbench source outside the registry and the tests names a listing id. So no app gets a private branch.
4. No migration names a listing id.
5. Each listing installs through the path of §6, in an R8 case of MKT-6.

A need that only one app has becomes a contribution point for every app (`building_blocks.md` §3.2 rule 6).

---

## 13. The ladder and the slices

**The rungs are the rungs of the Package Host ladder** (D211, R10). Rung 6 is the store, stage 1. It is also FO Rung 4 of the WS-FO umbrella plan (D241, task 4425), so the demo task is 4459. Rung 7 is the customer overlay and standard apps. WS-FO pulls Rung 6 forward (D241.8). Stage 2 comes after Rung 7, and one slice needs no demo task.

| Rung | The demo | Demo task | Slices |
|---|---|---|---|
| **6** | A fresh sample company installs two clinic apps in one step. A wizard asks for the settings. An uninstall keeps the data and offers an export | 4459 | MKT-1, MKT-15, MKT-6, MKT-6b, MKT-4, MKT-7, MKT-5 |
| **7** | A company changes an installed app, and an update keeps the change and names one clash | 4528 | MKT-2, MKT-3, MKT-14 |
| **Later** | A group installs an app of its own company from the private catalog | none | MKT-8 |

**Tier** follows `next-ticket.md` step 1b. **Gate:** AGENT-SAFE means that an agent builds and merges it. Each flag flip is the `enforcement-flip` act.

| Id | Rung | Tier | What | Depends on | Gate | Done when | Fence | Task |
|---|---|---|---|---|---|---|---|---|
| MKT-0 | 6 | LOW | This spec, the index entry and the amended-by lines | D207 | AGENT-SAFE | The doc fences pass | the doc fences | 2820 |
| MKT-1 | 6 | STANDARD | The bundle registry: listing files, presets, the lock file and `list_listings` (§5) | none | AGENT-SAFE | Each listing has a version and a lock hash. A changed manifest with an old version fails the test. A dependency cycle fails | `test_studio_bundles.py` (new), `test_studio_templates.py` | 4518 |
| MKT-15 | 6 | STANDARD | The capability parity test (§12, rules 1 to 4) | MKT-1 | AGENT-SAFE | A listing with an unknown action, or a source file that names a listing id, fails the test | `test_app_capability_parity.py` (new) | 4519 |
| MKT-6 | 6 | HIGH | The store install, the origin table, the bundle approval, the list and install chat tools, the lock of a linked draft (§6, §9.1) | MKT-1, PKG-8b, MKT-Q5 | AGENT-SAFE build. MKT-Q5 before merge | A fresh company installs one listing in one step. A second install is 409. A member with no right is 403. Company B reads no row of company A. A linked app refuses a draft write | `test_store_install.py` and `test_store_install_r8.py` (new), `test_tenant_coverage.py`, `test_chat_parity.py` | 4520 |
| MKT-6b | 6 | HIGH | The setup items and the wizard page (§7) | MKT-6, task 1341 (done) | AGENT-SAFE | An install shows each setup item with its state. A met connection reads done. `setup_status` stays the one function | `test_setup_status_source.py`, `test_store_setup_r8.py` (new) | 4521 |
| MKT-4 | 6 | HIGH | Presets and dependencies: one step installs a set (§6.5) | MKT-6 | AGENT-SAFE | One call installs the "Clinic" test preset of two listings. A refusal of the second one writes nothing | `test_store_install_r8.py` | 4522 |
| MKT-7 | 6 | HIGH | The uninstall snapshot, the export and the restore (§8) | MKT-6, PKG-8e (done), C9 for restricted fields | AGENT-SAFE | An uninstall keeps the records and the values. The export holds no restricted field and no formula cell. A restore brings the values back. A deleted host record leaves no snapshot value | `test_studio_package_uninstall_r8.py` (widened), `test_store_export_r8.py` (new) | 4523 |
| MKT-5 | 6 | STANDARD | The store page, the listing page, the consent screen of J6b and the shell jobs (§5.2, §11) | MKT-1, MKT-6, task 1426 (J6b), MKT-Q6 | AGENT-SAFE. D145 preview first | A member reads a listing with its computed facts. An admin installs from the page, after the consent screen. Four captures | `seams.test.ts`, `test_shell_manifests.py` | 4524 |
| MKT-2 | 7 | HIGH | The customer overlay, built as PKG-16 with the rules of §9.3 | MKT-6, PKG-14b (task 2321) | AGENT-SAFE | The done-when of PKG-16, plus: an operation on a locked component is refused, and company B reads no overlay row | `test_app_overlay_r8.py` (new) | 1254 |
| MKT-3 | 7 | HIGH | The three-way merge, the update preview, apply and undo (§9.4, §9.5) | MKT-6, MKT-2 | AGENT-SAFE | A publisher change and an overlay change both show after an update. A same-property change holds that part. A removed field waits for C20. An undo returns the old version. It also meets the done-when of K2 (`ai_studio.md`) | `test_studio_merge.py` (new), `test_store_update_r8.py` (new) | 4525 |
| MKT-14 | 7 | STANDARD | The "Standard apps" tab of the store, for listings with `standard` true | MKT-5, MKT-15 | AGENT-SAFE | A company turns on a standard app from the tab through the same install, with no other step | `test_app_capability_parity.py` | 4526 |
| MKT-8 | Later | HIGH | The private catalog of one company (§10) | MKT-6 | AGENT-SAFE | A holder lists an approved app, and a second holder installs it for the listed group. A member outside the group sees nothing. Company B sees no listing | `test_private_catalog_r8.py` (new) | 4527 |

**Other rows that the demo needs.** J6b, the consent screen, is task 1426 (`ai_studio.md` J6). The two clinic listings are FO-21, task 4438 (`ai_studio.md` K9). FO-18 (task 4435) is the umbrella name of MKT-6, MKT-6b, MKT-4 and MKT-5. FO-20 (task 4437) is MKT-7.

**Not cut.** The Later note of epic 2818 also names quality signals, a builder kit and a company guide. The board audit folded them. This spec cuts no row for them until the owner asks, and their old ids MKT-11 to MKT-13 stay reserved (R2). MKT-9 and MKT-10 stay reserved for stage 3. These ids follow the order of the old tasks in the lookup of task 3378, and MKT-7 matches `package_host.md` §5.3.

**The flag.** `MARKETPLACE_ORGS` (new, `flag_registry.py`, default empty) gates each store route. The store also needs `STUDIO_ORGS` and `PACKAGE_HOST_ORGS`.

**Order.** MKT-1, then MKT-15 beside MKT-6, then MKT-6b, MKT-4 and MKT-7, then MKT-5. On Rung 7: MKT-2, then MKT-3, then MKT-14.

**Migrations.** MKT-6, MKT-6b, MKT-7, MKT-2 and MKT-8 add one each. Take the next free number at build time, and check it again at merge (R1). Each is expand only (R6). Each new table is tenant-scoped (R5).

---

## 14. Verification commands

Each slice runs the commands of its fences, and the affected tests.

```bash
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
timeout 600 uv run pytest tests/unit/test_studio_bundles.py tests/unit/test_studio_templates.py -q
timeout 600 uv run pytest tests/unit/test_app_capability_parity.py -q
timeout 900 uv run pytest tests/unit/test_store_install.py tests/unit/test_store_install_r8.py tests/unit/test_studio_package_install_r8.py -q
timeout 600 uv run pytest tests/unit/test_store_setup_r8.py tests/unit/test_setup_status_source.py -q
timeout 900 uv run pytest tests/unit/test_studio_package_uninstall_r8.py tests/unit/test_store_export_r8.py -q
timeout 900 uv run pytest tests/unit/test_studio_merge.py tests/unit/test_store_update_r8.py tests/unit/test_app_overlay_r8.py -q
timeout 600 uv run pytest tests/unit/test_tenant_coverage.py tests/unit/test_chat_parity.py tests/unit/test_shell_manifests.py tests/unit/test_shell_intent.py -q
timeout 2400 uv run python scripts/affected_tests.py --run
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/shell
```

A test file that a row marks as new does not exist yet. The R8 files skip without a database, and a skip is not a pass. Add each new R8 file to `r8.must_run` in `tests/fences.json`.

---

## 15. Current file paths

Read on 2026-11-30 at `7cd65dff59`.

| What | Path |
|---|---|
| The template registry (8 templates) | `packages/acb_common/acb_common/studio_templates/` (`TEMPLATE_IDS`, `get_template`) |
| The manifest model | `packages/acb_common/acb_common/studio_manifest.py` (`Manifest`, `CONTRIBUTION_POINTS`) |
| The consent model (J6a) | `packages/acb_common/acb_common/studio_consent.py` (`consent`, `widens`) |
| Templates, create, publish and install routes | `apps/services/gateway/gateway/routes/studio/packages.py` (`list_app_templates`, `create_from_template`, `_publish_draft`, `install_package`, `uninstall_package`) |
| The package store: publish, rollback, approval | `apps/services/gateway/gateway/studio/packages_store.py` (`publish_version`, `rollback`, `approve_version`) |
| The object sync | `apps/services/gateway/gateway/studio/objects_store.py` (`sync_objects`) |
| Claims, install and uninstall of a Studio app | `apps/services/gateway/gateway/package_host/studio_app.py` (`claims_of`, `keep_scope_install`, `remove_scope_install`) |
| The install store | `apps/services/gateway/gateway/package_host/store.py` (`install`, `set_version`, `remove_install`) |
| Setup status | `apps/services/gateway/gateway/setup_status.py` (`REGISTRY`, `setup_status`) |
| Flags | `apps/services/gateway/gateway/package_host/flags.py`, `packages/acb_common/acb_common/flag_registry.py` |
| The "Start from a ready app" section | `workbench/control_plane/src/app/studio/components/ReadyApps.tsx` |
| Studio shell manifest | `packages/acb_common/acb_common/app_manifests/shell/studio.json` |
| Tables | `infra/postgres/114_custom_apps.sql`, `324_package_registry.sql`, `366_package_field_value.sql`, `495_package_field_value_host_delete.sql` |

---

## 16. Conflicts that this spec settles

| Text | Its rule | The change |
|---|---|---|
| `package_host.md` §1.2 item 8 | No cross-company marketplace | **Amended by D207** for stages 1 and 2. The line now points here |
| `ai_studio.md` §1.2 item 5 | No cross-company marketplace in that spec | **Amended by D207** for stages 1 and 2. The line now points here |
| `agent_sandbox.md`, the non-goal on a tool marketplace (D187) | A running tool never leaves its company | **Holds.** The store copies a reviewed repository bundle into one company. No running tool crosses |
| STU-Q7 and `ai_studio.md` §9 point 9 | Flat price | **Holds** (D207.2) |

---

## 17. Owner questions

| Id | Question | Recommendation | State |
|---|---|---|---|
| MKT-Q1 to MKT-Q4 | Staged store, free first-party apps, third party later, base plus overlay | Yes | **Decided 2026-11-11 (D207)** |
| MKT-Q5 | May an admin install the exact reviewed bytes with no second approval (§6.3)? | Yes, for the reviewed bytes only. Each company change still needs J2 | **Open.** Asked on task 2820. It blocks the merge of MKT-6 |
| MKT-Q6 | Where does the store live (§11)? | A page of AI Studio with a job in the command bar. No new pane | **Open.** Asked on task 2820. MKT-5 builds the default |

---

## 18. Research

Two records hold the research of 2026-11-11: `project-docs/research/2026-11-epic-research/marketplace_and_operations_inventory.md` and `project-docs/research/2026-11-epic-research/marketplace_and_operations_prior_art.md`. The inventory lists 17 gaps in its §6.

**Five traps that this spec meets.**

1. A three-way merge needs stable component keys from the first install (§9.2).
2. A copy-and-edit install ends the update path (§9.1).
3. A "top layer wins" model hides a fix of the publisher. Power Platform shows this. So each clash shows, and detach exists (§9.4).
4. A change to a definition must not change open work. An app version stays fixed (§5.3).
5. Marketplace money and a foreign publisher need an owner decision first (§3).

The research could not check most vendor pages. This spec cites no vendor rule as a fact.

**The gaps of the inventory.** Gaps 1, 2, 3, 6, 7, 8, 9, 10, 13, 14 and 16 have a section here. Gap 4 (publisher identity), 5 (review of a foreign app), 12 (money) and 17 (terms) wait for stage 3. Gap 11 (ratings and counts) waits for a privacy decision. Gap 15 (credits for each app) belongs to the admin view of J4 (`ai_studio.md`).

---

## Changelog

- **2026-11-30, MKT-0 (task 2820).** First version.
