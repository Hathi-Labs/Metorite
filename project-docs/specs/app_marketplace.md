# The App Store: ready apps that install in one step and keep their updates (WS-MKT)

> **Product:** Metorite · **Feature:** the App Store (the marketplace of D207) · **Updated:** 2026-11-30 · **Owner:** vjvarada

> **Status:** 🆕 **ACTIVE, 2026-11-30 (D207, MKT-0, task 2820). MKT-1 is built (task 4518): the bundle registry of §5. No other slice is built.** The package layer under it is built dark (`package_host.md`).

> **Verified against code on 2026-11-30** at `origin/main` `7cd65dff59`, for each path of §15.

> **Board:** epic WS-MKT, task 2818, in the Package Host project. §13 holds the slices.

> **Decisions:** D207 is the base. D12, D49, D87, D89, D109, D180, D187, D196, D205, D211 and D238 bind it. D241 (`front_office_apps.md`) orders it inside WS-FO.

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

**Amended by D259 (2026-12-08).** Items 1, 3, 4 and 7 change for apps that come from the catalog or from GitHub, and so do §3 (stage 3) and §5.1 (one registry). `app_store.md` §13 holds each change. They stand as written for a repository bundle.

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

**Standard apps are listings** (D207.7). A company turns one on from All apps, with no marketplace step (MKT-14). The install is the install of §6. A standard app gets no private API, table or hook (D207.8, §12).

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
3. **The base stays in the company.** The origin row holds the base manifest. So a later merge needs no old bundle in the repository.
4. **Copy and edit is refused.** A linked app refuses a direct draft edit (§9.1). A company that wants to edit freely detaches the app.

---

## 5. The listing and the bundle (MKT-1)

### 5.1 One registry

**The registry is `packages/acb_common/acb_common/studio_templates/`.** It holds the templates of STU-K1a today. A listed app is a template with a version and a listing file. Do not add a second registry (D205).

| File | Holds |
|---|---|
| `<id with _>.json` | The manifest, as today. Its `id`, `name` and `purpose` are the id, the name and the summary of the listing |
| `store/<id with _>.json` | The listing: `version` (semantic, such as `1.0.0`), `publisher` (`metorite` in stage 1), `category`, `description`, `support`, `data_statement`, `licence`, `locked` and `deprecated` (component keys) and `standard` (true for a standard app) |
| `store/presets.json` | Each preset: `id`, `name`, `purpose` and the list of listing ids, in install order |
| `store/versions.lock.json` | For each listing and each released version: the `studio_manifest.manifest_hash`, the component keys (§9.2) and the deprecated keys |

The new files sit in `store/`. The test `test_the_files_equal_the_registry` reads `*.json` in the registry folder only, so it stays true.

**`store/presets.json` is the preset registry of `building_blocks.md` §4.2.** It starts with the apps. A later slice adds the settings, the templates, the setup items and the CRM labels of D238.6 to the same file.

MKT-1 lists one template, `field-visits`, at version `1.0.0`, so each fence has a real case. FO-21 adds the clinic listings.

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
3. **Deprecate before removal.** A version removes a component only when the version before it lists the key in `deprecated`. The lock file holds both lists, so the test needs no old manifest. This mirrors R6.
4. **A removed listing keeps its installs.** The page says that the app is no longer listed. No update comes.
5. **A listing passes the validator and the action catalog.** It holds no colour, no pixel size and no credential (`ai_studio.md` §1.2).

**Fence:** `tests/unit/test_studio_bundles.py` (MKT-1, built) holds rules 1, 2, 3 and 5, and the dependency cycle of §6.6. `acb_common/studio_templates/bundles.py` holds the checks (`check_registry`, `registry_errors`), the component keys of §9.2 (`component_keys`) and `list_listings`.

The test pins each released listing and version in `RELEASED`, to a digest of its whole lock entry (`manifest_hash(entry)`). The digest covers the manifest hash, the component keys and the deprecated keys. The lock must hold exactly those entries. So a deleted, renamed or changed old entry fails, and so does a key added to an old `deprecated` list. A new version adds one pin line.

A review must still hold one case: a pull request that edits both an old lock entry and its pin. A store file with a duplicate key is refused.

---

## 6. The install (MKT-6)

### 6.0 The read routes (MKT-6)

1. `GET /studio/store` lists each listing with its state in this company.
2. `GET /studio/store/{listing_id}` gives the facts of §5.2 and the state. It gives the consent and its hash for the version that an install would use. That is the bundle version, or the live version of the linked app (§6.5).
3. Each member with `feature:studio` reads them. The chat tool `studio_store_list` calls them.

### 6.1 The route

`POST /studio/store/{listing_id}/install` with the body `{"scope": "org"}` or `{"scope": "group:<slug>"}`, the listing `version` and the `consent_hash`. The member and the company come from the session (R5).

The route checks in this order. A refusal writes nothing. MKT-6 adds the flag `MARKETPLACE_ORGS`.

1. The switches `STUDIO_ORGS`, `PACKAGE_HOST_ORGS` and `MARKETPLACE_ORGS`. A company outside one gets 404, and no session opens.
2. The right `studio:publish`. A miss is 403 `forbidden`.
3. The scope, with `studio_app.install_scope`. A group must exist in the company.
4. The listing, from the registry. An unknown listing is 404.
5. A linked origin of this listing. With one, the route goes to §6.5.
6. The version. Another version than the current one of the listing is 409 `version_changed`.
7. The consent. The server computes `studio_consent.consent_hash(manifest)`, the one hash of J6b-1. A different hash is 409 `consent_changed`.
8. No package of the installer holds the manifest id, a draft included. Else 409 `package_exists`, with a link to it.
9. The package cap of one member (`MAX_PACKAGES_PER_MEMBER`). Else 409 `package_limit`.

### 6.2 What one install writes

**The store install does not use the route helpers.** `_create_checked` and `_publish_draft` each open their own session, and `_publish_draft` writes a private install. The new module `gateway/studio/store_origin.py` runs the install in ONE `tenant_session`. It reads the action catalog before it opens the session.

1. `packages_store.lock_create` and `packages_store.create_package`, with the bundle manifest. The installer owns the app.
2. `packages_store.publish_version` (version 1).
3. The approval of that version (§6.3).
4. `objects_store.sync_objects`.
5. `studio_app.keep_scope_install` at the asked scope. A claim conflict raises `ClaimTaken`, and the whole install rolls back. The store install writes no private install.
6. The origin row (§6.4).
7. One `app_audit` row, op `package.install`, with the listing id, the version and the hash.

The lock order is the order of a publish: the `apps` row, then the object lock, then the install lock. `test_each_publish_or_rollback_is_followed_by_a_sync` names `store_origin.py` as a second publish site.

An unmet connection makes the install `needs_setup` (`package_host.md` §5.4). It never fails the install. The install copies no secret.

### 6.3 The approval of a reviewed bundle (MKT-Q5)

Today an organization install needs an approved version. The publisher and the owner cannot approve it (PKG-Q10). A company with one admin would then never finish an install.

**Amended 2026-12-07 (owner, "yes go", epic 5541).** PKG-Q10 has one exception now, the solo org install of STU-CF-1a (`package_host.md` §6.2). The owner of a package approves their own version in the org install of their own org, behind `STUDIO_SELF_INSTALL_ORGS`. It does not cover a listing of the App Store. A bundle from another origin still needs this review or a second holder of `studio:publish`.

**The owner decided this on 2026-11-30 (MKT-Q5, task 2820).** The review of Metorite approves a version when its `manifest_hash` is a released hash of the lock file. This holds for the exact reviewed bytes only.

1. `studio/packages_store.py` gains one review move, `bundle`, from `auto` to `approved`. It stays the one writer of `review_status`.
2. The move computes `manifest_hash` of the stored version manifest. It must equal the lock hash of the listing and version of this origin. It takes no hash from the request. The column `bundle_sha256` of `app_versions` is not canonical, so no rule reads it here.
3. The move writes one `app_audit` row, op `package.review`. It holds the actor, the source `bundle`, the listing, the version and the hash.
4. A version with another hash gets no bundle approval. It needs the J2 approval of another holder of `studio:publish` (D180).
5. MKT-6 adds the amendment line to `package_host.md` §6.2 in the same pull request.

### 6.4 The origin row

The new table `package_origin` is tenant-scoped, with ENABLE and FORCE row level security (R5). The migration takes the next free number at build time (R1). It is expand only (R6). `store_origin.py` is its one writer.

| Column | Rule |
|---|---|
| `organization_id`, `id` | The tenant columns of `324_package_registry.sql` |
| `app_id` | FK to `apps`, ON DELETE CASCADE. Unique in the company |
| `listing_id`, `bundle_version`, `bundle_sha256` | The linked bundle. The hash is `manifest_hash` |
| `base_manifest` | `jsonb`. The base of the next merge (§9.4), under the size cap of `apps.manifest` |
| `state` | `linked` or `detached` |
| `installed_by` | The member who installed. It is an audit fact, so the member purge keeps the row. MKT-6 states that rule in `routes/admin/members.py` |
| `created_at`, `updated_at` | Timestamps |

One partial unique index keeps one `linked` origin for each listing in a company. MKT-3 adds nullable columns for the base of one undo step.

**A store act works for a departed owner.** The member purge keeps the app row with the owner's address. Every package store read and write filters on the owner. So a store act reads the owner from the `apps` row and passes it to the store.

1. A publish or an install reads the owner under the row lock that it takes already. The uninstall takes no `apps` row lock (§8.2), so it reads the owner with a plain read.
2. Today `publish_version` and `update_manifest` use one `member` for the owner filter and for `published_by`. MKT-6 adds an `actor` argument. The filter keeps the owner, and `published_by` takes the actor.
3. So J2 still refuses a self-approval by the actor and by the owner.

The store acts are: a further install (§6.5), uninstall, restore, export, update, undo and detach (§9.1). Each one needs a `linked` origin and `studio:publish`. Each one changes the owner check of its route for that app only.

### 6.5 A further install of a linked app

One company holds one linked app for each listing. A later install of the listing installs that app and creates no new app.

1. An install at a scope that already holds the app is 409 `already_installed`. `store_origin.py` asks `store.install_at_scope` first, because `keep_scope_install` moves an existing install.
2. Else the route installs the live version at the asked scope, with the consent of that version. An unapproved version answers 202, as path A does.
3. An app with no install shows as "not installed" in the store. A snapshot of §8 can put its values back.

So an uninstall never blocks a new install.

### 6.6 A preset installs together (MKT-4)

`POST /studio/store/presets/{preset_id}/install` takes one scope and one consent hash for each listing. It runs the writes of §6.2 for each listing, in the preset order, in one session. A refusal on any listing writes nothing. The page shows one consent screen with each app on it.

A listing that needs another listing (`needs: [{"package": "<listing id>"}]`, `package_host.md` §5.2 step 4) installs the other one first. A cycle is a registry error, and MKT-1 refuses it.

## 7. The setup wizard (MKT-6b)

**One setup status.** `gateway/setup_status.py` is the one function (D196, `personalization.md` §18). The wizard adds no second status and no second table. The fields of a check follow `personalization.md` §18.5.

1. A manifest declares its items in `contributes.setup`. Each item has an `item` id, a `scope` (`member` or `org`), a `why` line, a `kind` and a `target`.
2. The kinds are `connection`, `record` and `core`. Each item becomes a row of the answer with the id, the app, the status and the feature `studio`. The registry holds no other field of §18.5 today, so MKT-6b adds none.
3. `connection` asks `package_host/resolve.met_connections`, the one rule of a met connection. So the wizard and the bell agree, and a broken connection reads open.
   `record` counts one record of the named object, and `core` runs the `done_sql` of the named step of `REGISTRY`. Each value goes in as a bound parameter, never as SQL text.
4. The settings of an app are a settings object of the app. A `record` item links to its form, and the member saves it there. So the wizard asks for each setting and writes nothing itself.
5. The check id is `<package id>.<item>`, and the app is `/apps/<package id>`. The claim key is `<package id>:<item>`, so two apps never clash.
6. `setup_status` adds the items of the installs that the viewer sees. The static `REGISTRY` stays as it is. It reads counts and settings only, never content.
7. The page `/studio/store/setup/<app id>` draws the items in the manifest order, with the state of each one. No item is written by hand for one app.
8. The claims of a store install name the page as their `setup_href`. So the setup row of PKG-6b opens the wizard. An open item alone never sets `needs_setup`.

`setup` is a new contribution point. The migration widens the CHECK `package_contribution_point` of `324_package_registry.sql` from 13 points to 14 (expand only). The same slice adds it to `CONTRIBUTION_POINTS`, to `package_host.md` §4 and to its fences (`test_package_registry_r8.py`, `test_studio_field_claims.py`).

## 8. Uninstall, restore and export (MKT-7 and MKT-7b)

### 8.1 What an uninstall does today

PKG-8e removes one install row (`package_host.md` §5.3). The claims and the extension values go by cascade. The app row, its objects and its records stay. Nothing keeps a copy of the values.

### 8.2 The snapshot (MKT-7)

1. `studio_app.remove_scope_install` writes a snapshot between `store.install_at_scope` and `store.remove_install`, in the same transaction. Each uninstall by the route writes one, of a store app or not. The expiry of a private install writes none, as today.
2. `package_uninstall` holds one row for each uninstall. It holds the app id, the scope, the version and who removed it. `purge_after` is 30 days later.
3. `package_uninstall_value` holds the extension values: the record kind, the record id, the field key, the field type and the value.
4. **Neither table has a foreign key to `apps` or `package_install`.** The uninstall holds the install lock and no row lock on `apps`. A key check against `apps` could then wait for a publish that waits for the same lock. A key to `package_install` would delete the snapshot at the removal.
5. Both tables are tenant-scoped with FORCE row level security (R5), expand only (R6). Organization deletion cascades. `delete_package` removes the snapshots of its app.
6. A delete of a host record removes its snapshot values too. The function `package_field_value_host_delete()` gains that statement. So a deleted record leaves no value behind.
7. Each uninstall and each restore first removes the expired snapshots of the company. The expiry loop of PKG-10b removes them too, when it runs. So a snapshot needs no flag of its own.

### 8.3 The restore (MKT-7)

Within 30 days, `POST /studio/packages/{id}/install` with `from_snapshot: "<snapshot id>"` puts the install back at the same scope. The name differs from `POST /studio/packages/{id}/restore`, which is PKG-10d.

1. The route installs the live version, as each install does. The owner check and the store act of §6.4 apply.
2. The values come back only when the call makes or moves the install. A 202 writes no value, and the snapshot stays.
3. `package_host/field_values.py`, the one writer, gains `restore_values`. It writes under the new install id.
4. It leaves out a value of a deleted host record. It also leaves out a field that the version no longer declares. The answer counts both.

### 8.4 The export (MKT-7b)

**MKT-7b waits for C9** (field sensitivity, task 1417). Before C9, the manifest has no restricted field type, so no export can leave one out.

`GET /studio/packages/{id}/export?object=<name>&format=json` or `format=csv`.

1. **Reach first.** The owner may export an app of their own. A holder of `studio:publish` may export a linked app. Each other caller gets 404.
2. `query_records` cannot page an export: a page holds at most 100 records, and an offset stops at 10,000. So MKT-7b adds one keyset read to `objects_store`, ordered by record id.
3. The keyset read uses the row rule and the hidden-key code of `query_records` (C8). So the export has no second visibility rule. It reads as the member who asks.
4. It reads pages of at most 500 records after a record id. One request holds at most 50,000 records, and the answer names the next id.
5. It leaves out each restricted field of C9, and each field whose sensitivity it cannot read. The patient copy of FO-16 is the one named exception for restricted data, and this export does not use it.
6. A CSV text cell that starts with `=`, `+`, `-`, `@`, a tab or a return gets a quote prefix. A number cell stays a number.
7. It lists each file of a record by name and id. The file bytes are a later slice.
8. It holds no extension value of a host record. Those values stay in the snapshot and return with a restore.
9. Each export writes one `app_audit` row, op `package.export`, with the counts and no content.

The uninstall answer and the store page offer the export.

## 9. The overlay and the update (MKT-2 and MKT-3)

### 9.1 A linked app has one way to change

While the origin is `linked`, `update_manifest`, `publish_version` and `rollback` of the package store refuse a call with 409 `store_app`. The two choices show: change it with an overlay, or detach it.

1. The keyword `store_act` lets a call pass. Only `gateway/studio/store_origin.py` passes it. A source test in `test_store_install.py` holds that rule.
2. So the IDE, the chat tool `studio_save` and a template create meet the same refusal in the store.
3. MKT-6 builds `POST /studio/store/installed/{app_id}/detach`, with the chat tool `studio_store_detach`. It sets the origin to `detached`, for a holder of `studio:publish`.
4. After a detach the owner edits the app like any other app, and it gets no more updates.
5. Until MKT-2 ships, detach is the one way to change a linked app.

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

### 9.3 The overlay of a linked app (MKT-2)

**This is not the scoped overlay of PKG-16.** PKG-16 (`package_host.md` §8.4, task 1254) hides and renames shell entries for one scope at read time. A read-time layer cannot add a stored field. So a linked app takes its changes as operations that publish a version. The board audit merged MKT-2 into task 1254, and this spec splits it again for that reason. One company gets one overlay for a listed app and for a standard app (D207.7).

1. An overlay is a list of operations on components, in the table `app_overlay_op` (FORCE row level security).
2. The operations add a field, a view column or a rule. They also relabel, or hide a view column, a page or a rail row. A new workflow step is a later slice.
3. An operation never removes a base object or field, and never changes the type of a base field. It never widens a permission, removes a check or changes an action class.
4. A component in `locked` takes no operation. The refusal names the component.
5. Each change builds the manifest from the base of the origin and all operations. It publishes it through `store_origin.py`, with `published_by` the member who acts.
6. `sync_objects` refuses a changed field label today. MKT-2 lets it change a label, because a label changes no data.
7. The new version differs from the bundle. So each install moves only after the J2 approval (D180).

### 9.4 The three-way merge (MKT-3)

The merge is a pure function, `acb_common/studio_merge.py`. Its inputs are the base manifest of the origin, the new bundle manifest and the overlay operations. It calls no model and reads no database.

| Case, for one component | Result |
|---|---|
| The bundle changed it, and no operation touches it | Take the new one |
| An operation touches it, and the bundle did not change it | Keep the operation |
| Both changed it, and in different properties | Merge both |
| Both changed the same property | **Clash.** Hold the component at the base with the operation |
| The bundle removed or retyped what an operation uses | **Clash.** Hold the component |
| The bundle removed an object or a field, or changed `type`, `many`, `to`, `required` or removed an option | **Held** until the data upgrade of `ai_studio.md` C20 |

1. A clash pauses only that component (D207.4). The member picks "keep mine", "take new" or "edit". The choice replaces or removes the operation.
2. A held result that fails the validator stops the whole update. The refusal names the component. Nothing moves.
3. `sync_objects` refuses a changed `options` list today. MKT-3 lets it accept an added option, because stored data stays valid.
4. A new required field on an object with records stops the update, as today.
5. The new base is the new bundle manifest. A held component keeps its old base value, so the next merge sees it again.

### 9.5 Preview, apply and undo (MKT-3)

1. `GET /studio/store/installed/{app_id}/update` gives the preview. It lists each added, changed, removed and held component and each clash. It shows what the new version widens (`studio_consent.widens`). It writes nothing.
2. `POST` on the same path applies it, with a preview token and the choices. A version that widens needs a new consent hash.
3. One session writes the draft and the version, syncs the objects, and saves the new base.
4. A merged manifest that equals the new bundle gets the bundle approval of §6.3. Then each install moves in the same session. Else the installs wait, and the apply asks for the J2 approval.
5. **The undo publishes a new version** from the manifest of the version before the update. It keeps each object, field and option that the update added, so `sync_objects` accepts it. No view of that manifest shows them. It restores the old base. It needs the same approval rule.
6. MKT-3 also adds the needs kind `store_upgrades` to `KIND_ORDER` and its client, and the chat tool `studio_store_update`.

## 10. The private catalog, stage 2 (MKT-8)

A company lists its own approved app so that other groups can install it.

1. A holder of `studio:publish` lists one approved version, with a title, a summary and a category. The scope is the company or one group.
2. The table `store_listing` is tenant-scoped with FORCE row level security.
3. An install from the private catalog is the install of PKG-8b of the same app. It copies nothing and writes no origin row.
   For a listed app, each holder of `studio:publish` may install it for a listed scope. So MKT-8 changes the owner check of `_require_owned` and `lock_for_install` for a listed app only.
4. A newer approved version reaches the install when the holder moves it, as today.
5. No listing leaves the company. G14 export (`ai_studio.md`) stays the one way to move an app between companies, and it is not a listing.

---

## 11. Shell manifest

The store is a page of AI Studio (MKT-Q6, decided by the owner on 2026-11-30). It adds no sidebar pane, so `launch_surface.md` §2 and `nav.test.ts` do not change. D89 and `navigation_shell.md` §5 bind it.

| Field | Value |
|---|---|
| `href` | `/studio/store`, a page under the `studio` pane |
| `label` | App Store |
| `team` | `studio` |
| `feature` | `studio`, the gate of every Studio route |
| `blurb` | Install a ready app for your company |
| `jobs` | `add-app`, verb "Add an app", fields `q` (search words), form route `/studio/store?do=add`. `update-apps`, a link job "Update my apps", route `/studio/store?view=updates` |
| `search` | None. The page filters its own list |
| `needs` | The setup row of PKG-6b shows an install that needs setup. MKT-3 adds `store_upgrades` for a holder of `studio:publish`: an app with an update or a clash |
| `cards` | None |
| `agent` | The one assistant, Mira, through the chat tools below |
| Chat tools | `studio_store_list` (read), `studio_store_install` and `studio_store_detach` (MKT-6). `studio_store_uninstall` (MKT-7) and `studio_store_update` (MKT-3). Each write shows one card |

A member with no `studio:publish` reads the store and sees "Ask an admin to install". The page mounts no palette, bell, assistant rail or ⌘K listener.

**Fences:** `src/lib/shell/seams.test.ts`, `tests/unit/test_shell_manifests.py`, `tests/unit/test_shell_intent.py` (one job list) and `tests/unit/test_chat_parity.py`.

---

## 12. One capability set (MKT-15)

A listed app and a standard app have the same powers (D207.8). `tests/unit/test_app_capability_parity.py` (planned) proves it:

1. Each listing passes `validate_manifest` with the action catalog.
2. Each `uses` of a listing is an object operation or a catalog action. A logic module name is one that the repository holds.
3. No Studio source names a listing id as a literal. The scan reads `gateway/studio`, `gateway/routes/studio`, `gateway/package_host` and the workbench Studio folders. A named list holds each allowed case. An id such as `hiring` is an ordinary word elsewhere, so the scan stays in these folders.
4. No migration names a listing id.
5. Each listing installs through the path of §6, in an R8 case of MKT-6 (`test_store_install_r8.py`).

A need that only one app has becomes a contribution point for every app (`building_blocks.md` §3.2 rule 6).

---

## 13. The ladder and the slices

**The rungs are the rungs of the Package Host project on the board** (D211, R10). Rung 6 is the store, stage 1, and Rung 7 is the customer overlay and standard apps. Stage 2 comes later, and its one slice needs no demo task.

**WS-FO.** Rung 6 is also FO Rung 4 of `front_office_apps.md` (task 4425), so its demo task is 4459. WS-FO pulls this rung forward (D241.8).

| Rung | The demo | Demo task | Slices |
|---|---|---|---|
| **6** | A fresh sample company installs two clinic apps in one step. A wizard asks for the settings. An uninstall keeps the data and offers an export | 4459 | MKT-1, MKT-15, MKT-6, MKT-6b, MKT-4, MKT-7, MKT-7b, MKT-5 |
| **7** | A company changes an installed app, and an update keeps the change and names one clash | 4528 | MKT-2, MKT-3, MKT-14 |
| **Later** | A group installs an app of its own company from the private catalog | none | MKT-8 |

**Tier** follows `next-ticket.md` step 1b. **Gate:** AGENT-SAFE means that an agent builds and merges it. Each flag flip is the `enforcement-flip` act. Each slice that adds a Studio route adds it to `EXPECTED_ROUTES` of `test_studio_route_gate.py`.

| Id | Rung | Tier | What | Depends on | Gate | Done when | Fence | Task |
|---|---|---|---|---|---|---|---|---|
| MKT-0 | 6 | LOW | This spec, the index entry and the amended-by lines | D207 | AGENT-SAFE | The doc fences pass | the doc fences | 2820 |
| MKT-1 | 6 | STANDARD | The bundle registry: the `store/` files, presets, the lock file, `list_listings` and the listing `field-visits` (§5). **Built.** `store/presets.json` holds no preset yet. A dependency edge comes from `needs[].package` and from `extends` (`package_host.md` §8.2) | none | AGENT-SAFE | Each listing has a version and a lock hash. A changed manifest with an old version fails the test. So does a removal with no deprecation. A dependency cycle fails | `test_studio_bundles.py` (new), `test_studio_templates.py` | 4518 |
| MKT-15 | 6 | STANDARD | The capability parity test (§12, rules 1 to 4) | MKT-1 | AGENT-SAFE | A listing with an unknown action fails the test. So does a Studio source file that names a listing id | `test_app_capability_parity.py` (new) | 4519 |
| MKT-6 | 6 | HIGH | The read routes, the store install, the origin table, the bundle approval, the lock of a linked draft, detach, the further install, the flag and the chat tools (§6, §9.1) | MKT-1, PKG-8b (done) | AGENT-SAFE | A fresh company installs one listing in one step, with no private install. An install at the same scope is 409. A member with no right is 403. Company B reads no row of company A. A linked app refuses a draft write by the owner. After a detach the owner saves a draft | `test_store_install.py` and `test_store_install_r8.py` (new), `test_studio_package_routes.py`, `test_tenant_coverage.py`, `test_chat_parity.py`, `test_studio_route_gate.py`, `test_flag_registry.py` | 4520 |
| MKT-6b | 6 | HIGH | The setup items and the wizard page (§7) | MKT-6, task 1341 (done) | AGENT-SAFE | An install shows each setup item with its state. A met connection reads done and a broken one reads open. A saved settings record reads done. `setup_status` stays the one function | `test_setup_status_source.py`, `test_package_registry_r8.py`, `test_store_setup_r8.py` (new) | 4521 |
| MKT-4 | 6 | HIGH | Presets and dependencies: one step installs a set (§6.6) | MKT-6 | AGENT-SAFE | One call installs a test preset of two listings. A refusal of the second one writes nothing | `test_store_install_r8.py` | 4522 |
| MKT-7 | 6 | HIGH | The uninstall snapshot and the restore (§8.2, §8.3), and the chat tool `studio_store_uninstall` | MKT-6, PKG-8e (done) | AGENT-SAFE | An uninstall keeps the records and the values. A restore brings the values back. A deleted host record leaves no snapshot value. An expired snapshot goes with no flag | `test_studio_package_uninstall_r8.py` (widened), `test_package_field_values.py`, `test_package_field_value_host_delete.py`, `test_chat_parity.py` | 4523 |
| MKT-7b | 6 | HIGH | The export and its keyset read (§8.4) | MKT-6, C9 (task 1417) | AGENT-SAFE | A member with no reach gets 404. An export of 20,000 records holds each one. It holds no restricted field and no formula cell. A role rule hides the same rows as in a view | `test_store_export_r8.py` (new) | 4532 |
| MKT-5 | 6 | STANDARD | The store page, the listing page, the consent screen of J6b and the shell jobs (§5.2, §11) | MKT-1, MKT-6, J6b (task 1426) | AGENT-SAFE. D145 preview first | A member reads a listing with its computed facts. An admin installs from the page, after the consent screen. Four captures | `seams.test.ts`, `test_shell_manifests.py`, `test_shell_intent.py` | 4524 |
| MKT-2 | 7 | HIGH | The component overlay of a linked app, and the label change of `sync_objects` (§9.3) | MKT-6 | AGENT-SAFE | A new field and a new label show after the J2 approval. An operation on a locked component is refused. Company B reads no operation | `test_app_overlay_r8.py` (new) | 4531 |
| MKT-3 | 7 | HIGH | The three-way merge, the update preview, apply and undo, and the needs kind (§9.4, §9.5) | MKT-6, MKT-2 | AGENT-SAFE | A publisher change and an overlay change both show after an update. A same-property change holds that part. A removed field stays held. An undo publishes the old screens and keeps the new fields. It also meets the done-when of K2 (`ai_studio.md`) | `test_studio_merge.py` (new), `test_store_update_r8.py` (new), `test_chat_parity.py` | 4525 |
| MKT-14 | 7 | STANDARD | "Standard apps" in All apps: turn one on with the install of §6 (D207.7) | MKT-6, MKT-15 | AGENT-SAFE. D145 preview first | A company turns on a standard app from All apps, with no store visit | `test_app_capability_parity.py`, `seams.test.ts` | 4526 |
| MKT-8 | Later | HIGH | The private catalog of one company (§10) | MKT-6 | AGENT-SAFE | A holder lists an approved app, and a second holder installs it for the listed group. A member outside the group sees nothing. Company B sees no listing | `test_private_catalog_r8.py` (new) | 4527 |

**Other rows that the demo needs.** J6b, the consent screen, is task 1426 (`ai_studio.md` J6). The two clinic listings are FO-21, task 4438 (`ai_studio.md` K9). FO-18 (task 4435) is the umbrella name of MKT-6, MKT-6b, MKT-4 and MKT-5. FO-20 (task 4437) is MKT-7 and MKT-7b.

**Not cut.** The Later note of epic 2818 also names quality signals, a builder kit and a company guide. The board audit folded them. This spec cuts no row for them until the owner asks, and their old ids MKT-11 to MKT-13 stay reserved (R2). MKT-9 and MKT-10 stay reserved for stage 3. These ids follow the order of the old tasks in the lookup of task 3378, and MKT-7 matches `package_host.md` §5.3.

**The flag.** `MARKETPLACE_ORGS` (new, `flag_registry.py`, default empty) gates each store route. The store also needs `STUDIO_ORGS` and `PACKAGE_HOST_ORGS`.

**Order.** MKT-1, then MKT-15 beside MKT-6, then MKT-6b, MKT-4 and MKT-7, then MKT-7b and MKT-5. On Rung 7: MKT-2, then MKT-3. MKT-14 can run beside them.

**Migrations.** MKT-6, MKT-6b, MKT-7, MKT-2, MKT-3 and MKT-8 add one each. Take the next free number at build time, and check it again at merge (R1). Each is expand only (R6). Each new table is tenant-scoped (R5).

---

## 14. Verification commands

Each slice runs the commands of its fences, and the affected tests.

```bash
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
timeout 600 uv run pytest tests/unit/test_studio_bundles.py tests/unit/test_studio_templates.py -q
timeout 600 uv run pytest tests/unit/test_app_capability_parity.py -q
timeout 900 uv run pytest tests/unit/test_store_install.py tests/unit/test_store_install_r8.py tests/unit/test_studio_package_install_r8.py tests/unit/test_studio_package_routes.py tests/unit/test_flag_registry.py -q
timeout 600 uv run pytest tests/unit/test_store_setup_r8.py tests/unit/test_setup_status_source.py tests/unit/test_package_registry_r8.py tests/unit/test_studio_field_claims.py -q
timeout 900 uv run pytest tests/unit/test_studio_package_uninstall_r8.py tests/unit/test_package_field_values.py tests/unit/test_package_field_value_host_delete.py tests/unit/test_store_export_r8.py -q
timeout 900 uv run pytest tests/unit/test_studio_merge.py tests/unit/test_store_update_r8.py tests/unit/test_app_overlay_r8.py -q
timeout 600 uv run pytest tests/unit/test_tenant_coverage.py tests/unit/test_studio_route_gate.py tests/unit/test_chat_parity.py tests/unit/test_shell_manifests.py tests/unit/test_shell_intent.py -q
timeout 2400 uv run python scripts/affected_tests.py --run
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/shell
```

A test file that a row marks as new does not exist yet. The R8 files skip without a database, and a skip is not a pass. Add each new R8 file to `r8.must_run` in `tests/fences.json`.

---

## 15. Current file paths

Read on 2026-11-30 at `7cd65dff59`.

| What | Path |
|---|---|
| The template registry (8 templates) | `packages/acb_common/acb_common/studio_templates/` (`TEMPLATE_IDS`, `get_template`, `<id with _>.json`) |
| The manifest model and its hash | `packages/acb_common/acb_common/studio_manifest.py` (`Manifest`, `CONTRIBUTION_POINTS`, `manifest_hash`) |
| The consent model (J6a) | `packages/acb_common/acb_common/studio_consent.py` (`consent`, `widens`) |
| Templates, create, publish and install routes | `apps/services/gateway/gateway/routes/studio/packages.py` (`list_app_templates`, `create_from_template`, `_publish_draft`, `install_package`, `uninstall_package`) |
| The package store: create, publish, rollback, review | `apps/services/gateway/gateway/studio/packages_store.py` (`create_package`, `lock_create`, `publish_version`, `rollback`, `approve_version`, `REVIEW_MOVES`, `lock_for_install`) |
| The object sync and the record read | `apps/services/gateway/gateway/studio/objects_store.py` (`sync_objects`, `query_records`) |
| The extension values | `apps/services/gateway/gateway/package_host/field_values.py` |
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
| MKT-Q5 | May an admin install the exact reviewed bytes with no second approval (§6.3)? | Yes, for the reviewed bytes only. Each company change still needs J2 | **Decided 2026-11-30** (owner, task 2820, answer `6f4cb0c1`) |
| MKT-Q6 | Where does the store live (§11)? | A page of AI Studio with a job in the command bar. No new pane | **Decided 2026-11-30** (owner, task 2820, answer `6f4cb0c1`) |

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

- **2026-11-30, MKT-1 (task 4518).** The bundle registry is built: the three `store/` files, `bundles.py` and its fence. The listing `field-visits` is at version 1.0.0. The status header, §5.3 and the slice row say so.
- **2026-11-30, MKT-0 (task 2820).** First version, with the fixes of the spec audit and of the verifier. MKT-2 left PKG-16, and the export became MKT-7b. The install runs in one session, and the origin holds the base manifest. The owner approved MKT-Q5 and MKT-Q6 the same day.
