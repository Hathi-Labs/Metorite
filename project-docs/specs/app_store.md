# The app store pipeline: releases, the catalog and trust tiers (WS-STU, STU-PUB)

> **Product:** Metorite · **Feature:** how an app reaches the App Store from outside the Metorite repository · **Updated:** 2026-12-31 · **Owner:** vjvarada

> **Status:** 🆕 **ACTIVE, 2026-12-08 (D259, PUB-0, task 5576). PUB-2a-1 (task 5598) is built: the path and size rules of the draft store live in `acb_common/studio_paths.py`. PUB-2a-2 (task 5599) is built: `listing.json` is a named file of the draft store, and it is not code (§4 items 3 to 6). PUB-2a-3 (task 5600) is built: the pure release checks live in `acb_common/app_release.py`, with the golden release in `tests/fixtures/app_release/`. PUB-2a-4 (task 5601) is built: `041_app_release_catalog.sql` and `customer_console/app_releases.py`. The GitHub reader, the sync job and each other slice are open.**

> **Board:** WS-STU in `work_plan.md` §2. Epic STU-PUB, task 5575, in the AI Studio project. §10 holds the slices.

> **Decisions:** D259 holds the owner answers Q1 to Q4. D12, D15, D127, D180, D187, D202, D205, D207, D255 and D258 bind it.

> **Gate summary:** each build slice is AGENT-SAFE and ships dark. §11 names the owner acts.

---

## 0. The answer in one screen

1. **An app lives in a GitHub repository.** A tag makes a release: one zip of the Studio folder and one `release.json`.
2. **The Operator Console holds the catalog.** It reads a release, checks it, and keeps a copy as **staged**.
3. **An operator promotes a staged version to available.** Then each organization sees it in the store.
4. **Install makes a managed copy that gets updates.** "Use as a starting point" makes a private fork that gets none.
5. **There are three trust tiers:** Aroh, Community and From GitHub. Each tier runs in the same containment.
6. **No second system.** The folder, join, validator, install and update exist already, or another spec owns them.

## 1. Scope

### 1.1 What this spec owns

1. The listing file and the release of an app (§4 and §5).
2. The catalog in the Operator Console, its ingest and its states (§6).
3. The catalog as a second source of the store install (§7).
4. The trust tiers and the containment rule (§3 and §8).

### 1.2 What another spec owns

| Topic | Owner |
|---|---|
| The app folder, the server join and the validator | `ai_studio.md` §6.5 (D255) |
| The outside kit and the MCP push | `ai_studio.md` §6.5 (ONE-5, ONE-6) |
| The install, the origin row, the overlay, the merge, the uninstall | `app_marketplace.md` §6 to §9 |
| The store surface and the three build paths | Task 5573 (STU-STORE) |
| Packages, scopes and contribution points | `package_host.md` |
| The Metorite GitHub App | `github_integration.md` |
| Operator sign-in and operator roles | `operator_identity_and_access.md` (D64.3), `customer_console.md` |

### 1.3 Non-goals

1. No paid app and no money to a publisher. D207.3 holds that for a later owner decision.
2. No ratings, reviews or install counts across organizations in the first release.
3. No bundle that a laptop built and no compiled code. Metorite accepts source (`ai_studio.md` G25).
4. No app that reads or writes another organization. A running app never leaves its organization (D187).

## 2. The owner answers (D259)

The owner approved all four on 2026-12-08: "approved, go ahead with all four".

```text
Q1: one `aroh-apps` repo for Aroh apps; a repo for each app is accepted for community.
Q2: the catalog lives in the Operator Console, staged in HathiLabs, then promoted.
Q3: Install is a managed copy with updates; "Use as a starting point" is a private fork with none.
Q4: "Load from GitHub" for org admins, off by default, with an unreviewed warning, and the same containment for every source.
```

## 3. The trust tiers

| Tier | Publisher | Review before a member sees it | Proof of the release (§5.3) | Who sees it |
|---|---|---|---|---|
| **Aroh** | The Aroh team | Pull request review in the apps repo, then promote | Required | Each organization, after promote |
| **Community** | An outside publisher with an account in the Console | The automatic checks, then a human read by Aroh, then promote | Required | Each organization, after promote |
| **From GitHub** | Any public repository | **None by Aroh** | Shown when the release has one | Only the organization that loaded it |

1. **A listing names its tier.** The card and the install screen show it.
2. **A From GitHub app shows "Not reviewed by Aroh"** on the install screen and on the app.
3. **A From GitHub app never enters the catalog.** The gateway reads it for one organization only.
4. **"Load from GitHub" is off by default.** An organization admin turns it on. Only an admin loads a repository.

## 4. The folder and the listing file

**The app format is the Studio folder of `ai_studio.md` §6.5.** `app.json` and the manifest schema do not change.

**One file is new: `listing.json`, at the root of the folder.** It holds the facts of a release. Its field names are the names of the listing file of `app_marketplace.md` §5.1.

**Why not `app.json`.** Task 5576 asked for the version, icon, kit range and publisher in `app.json`. The manifest model refuses an unknown key (`studio_manifest.py`, `extra="forbid"`). A release fact is not part of the app definition, so it must not change `manifest_hash`.

| Field | Rule |
|---|---|
| `version` | `MAJOR.MINOR.PATCH`. It rises with each release |
| `publisher` | The publisher id. `aroh` for an Aroh app. A repository bundle keeps `metorite` |
| `icon` | An icon name of the UI kit |
| `category`, `description`, `support`, `data_statement` | Text |
| `licence` | An SPDX id, or `proprietary` |
| `kit` | `{"min": "1", "max": "1"}`. Each value is a Studio contract version (`acb_common/studio_contract.py`) |
| `changelog` | What changed in this version. Markdown, at most 4,000 characters |
| `deprecated`, `locked` | Component keys, as in `app_marketplace.md` §5.3 and §9.2 |

1. The slug is the `id` of `app.json`.
2. **No person types what an app asks for.** `acb_common/studio_consent.consent` computes it from the manifest.
3. **`listing.json` becomes a named file of the draft store, as `AGENTS.md` is (ONE-3).** It runs nothing. So a push and an export keep it, and no step removes it.
4. PUB-2a-2 (task 5599) added it to the path rules, the client twin and their shared cases.
5. **`listing.json` is not code.** Four rules must ignore it: the approve rule, the code version rule, the screen file rule and the code right.
6. So a declarative app with `listing.json` needs no code right and waits for no code approval.
7. **A release holds each field of the table.** `deprecated` and `locked` can be empty lists. Each key that the table does not name refuses the release.
8. `standard` of a repository listing is not a release field. The ingest refuses a release that holds it.
9. `publisher` matches `[a-z][a-z0-9-]{1,39}`. Each text field holds at most 2,000 characters.
10. `icon` is a name of `NAV_ICONS` in `acb_common/studio_manifest.py`. `licence` is one SPDX id, such as `MIT`, and not an expression.
11. `deprecated` and `locked` name only the component keys of the manifest of this release.
12. `support` is a link that starts with `https://` or `mailto:`. After the scheme it holds printable ASCII with no space, so no bidi mark hides in it. The card shows it as a link, so plain text and other schemes are refused.
13. No JSON text of a release holds a NUL character or half of a UTF-16 pair (`json_bad_text`). A later database write fails on each one.

## 5. The release

### 5.1 The tag and the assets

| Item | Rule |
|---|---|
| Apps repository | `apps/<slug>/` for each app in `aroh-apps`. A repository for one app puts the folder at its root |
| Tag | `<slug>@<version>` |
| Assets | `<slug>-<version>.zip`, `release.json` and, with a publisher key, `release.json.sig` |
| Zip | The folder content at the zip root, with no top directory |
| The paths that the zip may hold | `app.json`, `listing.json`, `AGENTS.md`, `data/`, `pages/`, `logic/`, `workflows/` and `skill/` |
| Code files | A page screen is `.ts` or `.tsx`. A logic module holds the module files of the draft store only |
| Screen source at another path | Each path that the draft store keeps as screen source (`studio_paths.is_screen_source`), such as `lib/util.ts` (G8) |
| Each other path | The ingest refuses the release. So captures, `README.md` and dot files stay out |

1. The draft store keeps a `.ts` file under `tests/` as screen source, so G8 takes it. Keep the tests of an app outside its folder.
2. **The zip holds file entries only.** A directory entry, a link and a special file refuse the release.
3. Each entry uses the method `stored` or `deflate`. An encrypted entry refuses the release.
4. Each file is UTF-8 text with no NUL character.
5. Each path is relative and uses `/` only. It has no `..` part, no part that starts with `.`, no drive letter and no `\`.
6. No two paths are equal, and no two paths differ only in case.
7. **Each tool reads one content.** The entries and the central directory cover each byte of the zip, with no gap. No byte comes before the first entry or after the end record. The zip and its entries have no comment.
8. A deflate stream ends at the last byte of its entry. A stored entry has equal sizes. A Unicode Path or Unicode Comment extra field (`0x7075`, `0x6375`) refuses the release.
9. A data descriptor is allowed, because a writer to a stream (`zip -`, Node `archiver`) makes one. A ZIP64 record is refused, because no release needs one.
   That covers the ZIP64 end record, its locator and the `0x0001` extra field (`zip_zip64`).
10. Python `zipfile` and `zip -r -X` with a list of files make a zip that passes. `zip -r` of a directory also writes directory entries, so the producer adds `-D`.
11. **One parser reads the central directory:** the classic end record and its central records. `zipfile.ZipFile` builds no second view.
12. An entry sets only the flag bits `0x2`, `0x4`, `0x8` and `0x800`. The local header has the same flags as the central record.

### 5.1a The caps (G7)

| Item | Cap |
|---|---|
| The zip | 7 MiB |
| `release.json` | 16 KiB |
| `release.json.sig` | 256 bytes |
| The entries of the zip | 2,600 |
| The unpacked bytes, counted while the bytes are read | 7 MiB |
| The JSON text of the joined manifest | `MAX_MANIFEST_BYTES` of `acb_common/studio_paths.py` |
| The code files | `check_files_text` of `studio_paths.py`, then `check_source_size` of the `browser` kind |
| The nesting of a JSON file | 32 levels. A whole number has at most 15 digits |

**Why these numbers (STU-CAP-2, task 7360).** An app at both caps of the draft store fits when the files of its manifest hold 2 MiB at most. A large indent, `\u` escapes or thousands of very short list items make those files larger. Such a folder can go over the cap, and the ingest then refuses it.

- **The bytes** are the code cap (5 MiB) plus two times the manifest cap (1 MiB). The manifest cap counts compact JSON, and the files of the folder are larger.
- **The entries** are the code file cap (2,000) plus 600 for `app.json`, the objects, the pages, the workflows and the skill.
- **One home.** `app_release.py` computes them from `studio_limits.py` and `studio_paths.py`. The zip upload of Studio (`folderUpload.ts`) holds the same three numbers. Fence: `tests/unit/test_app_release_size.py`.

### 5.2 `release.json`

| Field | Rule |
|---|---|
| `format` | The whole number 1 |
| `slug`, `version` | Equal to the tag, to `app.json` and to `listing.json` |
| `zip`, `size`, `sha256` | The asset name, its bytes, and 64 lowercase hex characters |
| `kit`, `changelog`, `licence`, `publisher` | Copies of `listing.json`. A difference refuses the release |
| `repository`, `commit` | `owner/name`, and 40 hex characters |
| `proof` | `{"type": ...}`, one of the types of §5.3. A publisher key also names `key_id`. An attestation names `attestation_url` |

1. **The parse is strict.** An unknown key, a duplicate key, a missing key and a wrong type refuse the release.
2. `true` and `false` are not numbers. A number with a fraction, an exponent, `NaN` or `Infinity` refuses the release.
3. `size` is a whole number from 1 to the cap of the zip. `zip` is `<slug>-<version>.zip`.
4. `slug` has the shape of the `id` of `app.json`: `[a-z][a-z0-9_-]{0,47}`.
5. `commit` and `sha256` are lowercase hex. `key_id` is 16 lowercase hex characters.
6. The same strict parse reads `listing.json`. In each other JSON file of the zip, the ingest refuses a duplicate key, `NaN` and a long number.

### 5.3 The proof

| `type` | What the ingest checks | Where it works |
|---|---|---|
| `github_attestation` | The attestation covers the zip `sha256`. Its signer is the release workflow of this source | A public repository. A private one needs GitHub Enterprise Cloud |
| `publisher_key` | `release.json.sig` is a valid Ed25519 signature over the exact bytes of `release.json` | Any repository. The source row holds the public key |
| `none` | `sha256` only | From GitHub. An Aroh or Community version with `none` cannot be promoted |

**The publisher key (G3).** The algorithm is Ed25519.

1. The source row holds the raw 32-byte public key, as base64.
2. `key_id` is the first 16 hex characters of the SHA-256 of the raw 32 bytes.
3. `release.json.sig` is the base64 of the 64-byte signature over the exact bytes of `release.json`. It can end in one newline.
4. The decode is strict. A character outside the base64 alphabet, a bad pad or another length refuses the release.
5. `acb_common/app_release.py` reads the shape of the key and the signature. It imports no `cryptography`. The Console checks the signature (slice D).

**The attestation (G4).** A later slice checks it. Until then, the ingest refuses a source or a release that names `github_attestation`, with `proof_unsupported`.

An attestation covers the zip only, not `release.json`. So the ingest trusts no field of `release.json` alone: it checks each one against the zip, the tag and the commit.

The slice that first checks an attestation adds a Sigstore verifier. No dependency holds one today.

⚠️ **`Hathi-Labs` is on the GitHub Team plan (read on 2026-12-08).** So a private `aroh-apps` makes no attestation. PUB-Q1 holds the choice.

## 6. The catalog (PUB-2)

**The catalog is operator data, not tenant data.** Its tables live in the Console database (`infra/customer_console/`). No tenant table holds a catalog row. The Console service (`apps/services/customer_console`) is the one writer.

**One module checks a release: `acb_common/app_release.py` (new).** The Console ingest and the gateway of §7.5 both call it. The signature check of a publisher key stays in the Console, which declares `cryptography`. PUB-2a moves the path and size rules of the draft store into `acb_common`, and the gateway imports them from there. PUB-2a also adds `acb-common` to the Console dependencies.

### 6.1 Sources

1. A source holds the GitHub repository id, the tier, the publisher and the proof type. It also holds the public key or workflow path.
2. **Trust follows the repository id, not its name.** A renamed or transferred repository keeps no trust through its old name.
3. Only an operator with the `admin` role adds, changes or stops a source (D64.3). PUB-2b builds that admin route (G10).
4. The first source that releases a slug owns that slug. No other source can release it.
5. **The slug owner is a primary key (G11).** A table keyed by the slug names the source that owns it. So two sources cannot take one slug.
6. The ingest holds an advisory lock for each source while it reads one source. So two runs never ingest one source at the same time.
   The lock is a session lock, with a wait limit. No transaction stays open while the ingest reads GitHub. Each release commits in its own short transaction. Each transaction sets `lock_timeout`, `statement_timeout` and `idle_in_transaction_session_timeout`.
   Each call of the reader has a deadline (`READER_TIMEOUT_SECONDS`). When the lock give-back fails, the ingest closes the connection. So the pool never gets back a held lock.
7. **`app_root` (G5)** is `apps/{slug}` for `aroh-apps`, or empty for a repository of one app. No other value is legal.
   A source with an empty `app_root` owns one slug at most. A second slug is refused with `source_one_app`.
   **Open point for PUB-5a:** a Community repository of many apps, and which name wins when two sources want one slug. PUB-5a decides both.
8. A `community` source never has the publisher `aroh` or `metorite`. An `aroh` source has the publisher `aroh`.

### 6.2 Ingest

A sync job reads the releases of each source. A webhook may start it sooner. For one release, the ingest does these steps in order. A failed step writes no version and one audit row.

The ingest reads the releases in ascending version order, and each bad tag comes last. So a reader that lists the newest first loses no lower version. One sync reads at most 50 releases, the newest by version.

1. The release has the assets of §5.1.
2. The zip `sha256` and `size` match `release.json`.
3. The proof of §5.3 passes for this source. The tag names `commit`, and the default branch holds that commit. A tag runs the workflow file of its own commit, so the CI of the repository alone is no gate.
   Each file of the zip is byte-equal to its file in the app folder at `commit`. So a changed workflow cannot release other bytes.
4. The unzip is safe. It refuses a path escape, a link and a nested archive. Each path and size obeys §5.1 and the draft store rules.
5. The unpacked size is counted while the bytes are read, not from the zip headers.
6. `listing.json` passes the rules of §4, and `release.json` agrees with it.
7. `acb_common/studio_folder.join_folder` and `studio_manifest.validate_manifest` accept the folder.
8. The `kit` range holds a contract version that the server serves (`studio_contract.check_contract`).
9. The version is higher than each version of the slug. A component leaves only after a version that deprecates it.

Each step has these rules too.

1. **The source (step 3).** `listing.publisher` and `release.publisher` equal the publisher of the source row. So a Community source cannot declare `aroh`.
2. `release.repository` equals the current full name of the repository id of the source. The proof type equals the source row. A publisher key also equals `key_id` of the source key.
3. **The commit (G6).** The ingest reads the tree at `commit`. Each file of the zip must be in that tree at `<app_root>/<path>`.
4. The git blob SHA-1 of each zip file equals the blob SHA-1 of that tree entry. The check goes one way: a file of the tree that the zip does not hold is no refusal.
5. **Key shapes (G9).** The ingest runs the key shapes of the draft store (`acb_common/secret_shapes.py`) on each file and each path.
   The install runs the rule of hidden characters (`acb_skills.hidden_text`), because `acb_common` does not import `acb_skills`.
6. **The validator (step 7).** It runs with `catalog=None`, so it checks no action catalog. The install of §7.1 runs it again with the catalog of the deployment.
7. **The version (step 9).** The same slug, version and `sha256` as a stored version is no refusal and no new row (G2).

`acb_common/app_release.py` names each refusal with a stable reason code and one plain sentence. `REASONS` in that module lists each code.

### 6.2a The audit of the ingest (G1, G2)

1. **The ingest writes to the console `control_audit`.** There is no second audit table.
2. The actor is `system:app-release-sync`. The organization is NULL, because a catalog row is not tenant data.
3. The action is `app_release.staged` for a version that enters. It is `app_release.ingest_refused` for a refusal, with the reason code.
4. The ingest writes one row for each source, tag, release `sha256` and reason. So a sync that reads the same bad release again writes no second row.
   For a refusal, the release `sha256` is the SHA-256 of `release.json`. The row holds the SHA-256 of the tag, not the tag.
5. A version that is already staged writes no row.
6. One sync writes at most 20 new refusal rows for one source. It writes one `app_release.refusals_capped` row for the rest. A partial index on `control_audit` serves the dedup read.
7. Some reasons follow from the bytes of `release.json` alone (`FINAL_REASONS` in `customer_console/app_releases.py`). A refusal row can hold such a reason for the same tag and `release.json` SHA-256. Then the ingest reads no zip again.
8. A failed audit write is logged. It stops no other release.

**The ingest runs no code of the release.** It builds nothing and installs no package.

**A version never changes.** The same slug and version with another `sha256` is refused. A moved tag changes nothing.

**The catalog keeps the bytes.** So a deleted GitHub release changes no install. A version row keeps the bytes of `release.json.sig`, and a copy of the publisher and the tier of its source at the ingest.

### 6.3 States and moves

| State | Meaning | Who sees it |
|---|---|---|
| `staged` | It passed the ingest | The organizations of the staged audience |
| `available` | An operator promoted it | Each organization with the catalog flag |
| `pulled` | An operator withdrew it | Nobody sees it as new. Installs keep it |

| Move | Who |
|---|---|
| (new) to `staged` | The ingest |
| `staged` to `available` | An operator with the `admin` role |
| `staged` or `available` to `pulled`, with a reason | An operator with the `admin` role |
| `pulled` to `available` | An operator with the `admin` role |

1. Each move writes one audit row with the operator, the version, both states and the reason.
2. **The staged audience is a Console list of organization ids.** HathiLabs is its first entry. No code names an organization.
3. A Community version needs a recorded human review before the move to `available`.
4. A pulled version takes no new install and no update. The app page of an install says that the version was pulled.

### 6.4 The tenant read

1. A new Console route serves the read. A deployment key with the new capability `catalog_read` opens it.
2. **The gateway never names an organization.** The Console refuses a deployment key that names one (R11).
3. **An `available` version is the same for each organization.** Its read needs no organization.
4. **A `staged` version needs one.** The gateway sends the acting member's address. The Console derives the organization from placement and active membership, for each role.
   The answer names that organization. The gateway shows staged versions only when it equals the organization of the session.
5. When the Console derives no organization, or more than one, the answer holds `available` versions only. So the PUB-2c demo uses a member of one organization.
6. The read of the version bytes follows the same rule.
7. The read is read-only. No tenant route writes a catalog row.
8. The flag `APP_CATALOG_ORGS` is new and empty by default. An organization outside it gets 404.
9. A Console that does not answer hides the catalog listings. It breaks no installed app.
10. The new gateway caller joins `_ALLOWED_CALLERS` of `test_console_dependency_boundary.py`.

## 7. Install, update and fork (PUB-3)

**The install is the install of `app_marketplace.md` §6, with the catalog as a second source.** There is no second install path.

### 7.1 Install

1. The gateway reads the version bytes from the catalog and checks `sha256` again.
2. It runs the join and the validator again, with the action catalog of the deployment and the screen checks. It checks the `kit` range again.
3. One session writes the app, its version, its files and the origin row. A refusal writes nothing.
4. The origin row names the source, the slug, the version and the hash. The new columns are nullable (R6).
5. The source is `bundle` (the Metorite repository), `catalog` or `github`. The "Not reviewed by Aroh" mark follows `github`.
6. When PUB-Q5 takes yes, the promote is the review of the exact bytes of an Aroh or Community version. This extends the bundle approval of `app_marketplace.md` §6.3.
7. That move compares `manifest_hash` and `files_sha256` of the stored version with those of the verified bytes.

### 7.2 A linked app

1. The organization never edits the files of a linked app.
2. It changes the manifest only through the overlay of `app_marketplace.md` §9.3.
3. An update replaces the files as one set.

### 7.3 Update

1. The app and the store show "Update available" with the changelog.
2. An organization admin starts the update. The preview, the clashes, the held parts and the undo are those of `app_marketplace.md` §9.4 and §9.5.
3. **The update keeps the data (R6 expand and contract).** It adds objects, fields and options. It holds a removal or a type change.
4. A version that widens what the app asks for needs a new consent.
5. **Auto-update is off by default.** An admin may turn it on for Aroh apps only.
6. Auto-update applies no version that widens the consent, that clashes or that holds a part. Then it waits for the admin.

### 7.4 Use as a starting point

1. It makes a private draft that the member owns. It writes no origin row, so no update comes.
2. It needs `feature:studio`. A folder with code also needs the code right (D258).
3. The draft keeps the licence of the source. A licence that forbids a copy removes the action.

### 7.5 From GitHub

1. The admin gives a repository URL. The gateway reads one release of it and checks it with `app_release.py`.
2. It runs steps 1, 2 and 4 to 8 of §6.2. It always runs the commit and file checks of step 3, and an attestation check when one exists.
   No key is pinned here, so the screen shows a publisher key as not checked.
3. It runs step 9 against the version that this organization holds. There is no source row and no catalog row.
4. The install screen shows "Not reviewed by Aroh" and the consent of §4 before the install.
5. The gateway fetches only from GitHub: the API, and the download host to which the API redirects an asset.
6. It follows no URL that a release file names.
7. PUB-Q2 holds who approves the loaded version.

### 7.6 Export to GitHub (PUB-4)

1. The Studio IDE splits the draft into its folder (`split_folder`). The draft holds `listing.json`.
2. A draft with no `listing.json` asks the member for its fields first.
   PUB-Q4 also settles which repository an export writes and who may export. A member of a customer organization never writes the Aroh apps repository.
3. The export opens a pull request. **The Metorite GitHub App cannot do this today.** It has no Contents permission and reads pull requests only (G-9, `github_integration.md` §13.2).
   It keeps no user token. PUB-Q4 holds the way, and PUB-4 waits for it.
4. It writes a new branch only. It never writes the default branch, and it makes no tag.

### 7.7 Community publishers (PUB-5a)

1. A publisher account lives in the Console. It is not an organization member and not an operator.
2. It proves control of the repository that it submits. PUB-5a writes the account and proof design before its build.
3. A submitted source stays stopped until an admin operator starts it.
4. **Open point for PUB-5a: a publisher id that looks like Aroh.** The ingest refuses only `aroh` and `metorite` for a Community source (§6.1 item 8). So `aroh-apps` or `aroh-team` passes today. PUB-5a decides the reserved names before the first Community source.

## 8. Containment, the same for every tier

1. A screen runs in the sandboxed frame, with no network.
2. Data goes only through the door, with the rights of the viewer.
3. Server code runs only in the sandbox (D127.2). With no sandbox for the organization, no logic module runs.
4. An outside send and a money action ask the viewer to confirm.
5. An admin can switch an app off, and the activity log shows what it did.
6. A flag that stops code screens or code approval stops them for catalog apps too.

**An app never gets more than the member who uses it.** A tier changes who reviewed the app. It never changes what the app may do.

## 9. Fences (R7)

Each test file below is new. Until its slice lands, its rule is advisory.

| Rule | Test | Slice |
|---|---|---|
| `release.json` and `listing.json` have the fields of §4 and §5, and they agree | `tests/unit/test_app_release_format.py` | PUB-2a |
| A release that `aroh-apps` builds from a sample app passes the same checks | The CI of `aroh-apps`, with a copy of that fixture | PUB-1 |
| A publisher account moves no catalog state and reads no organization | `tests/unit/test_app_publisher_accounts_r8.py` | PUB-5a |
| A Community version with no recorded human review cannot be promoted | `tests/unit/test_app_catalog_states_r8.py` | PUB-5b |
| A bad hash, signature, tag move, path escape, link or zip bomb writes no version. So do changed zip bytes and a commit outside the default branch | `tests/unit/test_app_catalog_ingest.py` | PUB-2a |
| A declarative app with `listing.json` needs no code right and waits for no code approval | `tests/unit/test_studio_listing_file.py` | PUB-2a |
| The ingest uses the one join and the one validator | `tests/unit/test_studio_folder.py`, widened | PUB-2a |
| Only an admin operator moves a state, and each move writes one audit row | `tests/unit/test_app_catalog_states_r8.py` | PUB-2b |
| An organization outside the audience reads no staged version. No tenant route writes | `tests/unit/test_app_catalog_read_r8.py`, `tests/unit/test_flag_registry.py` | PUB-2c |
| Install v1, update to v1.1, data kept. Company B reads no row of company A | `tests/unit/test_store_catalog_install_r8.py` | PUB-3 |
| Auto-update applies no widened or clashing version | `tests/unit/test_store_auto_update.py` | PUB-3 |
| A fork has no origin row and gets no update | `tests/unit/test_store_catalog_install_r8.py` | PUB-3 |
| An export opens a pull request and never writes the default branch | `tests/unit/test_studio_export_github.py` | PUB-4 |
| "Load from GitHub" is off by default, admin only, and reaches no other organization | `tests/unit/test_store_load_github_r8.py` | PUB-5c |

## 10. The slices

| Slice | Rung | Tier | What | Depends on | Demo or done when | Task |
|---|---|---|---|---|---|---|
| PUB-0 | 1 | LOW | This spec, the index row and D259 | D207 | The doc fences pass | 5576 |
| PUB-1 | 1 | STANDARD | `aroh-apps`: the template, the CI and the release on a tag (§4, §5) | PUB-0 | A tag makes a release with the assets of §5.1 | 5577 |
| PUB-2a | 1 | HIGH | The shared release checks, the catalog tables, the sources and the ingest (§4, §6.1, §6.2) | PUB-0 | A release enters as staged, and a bad one does not | 5582 |
| PUB-2b | 1 | HIGH | The states, promote and pull in the Operator Console (§6.3) | PUB-2a | Promote and pull work, with the audit | 5583 |
| PUB-2c | 1 | HIGH | The tenant read and the flag (§6.4) | PUB-2b | A staged release shows in HathiLabs only. Promote shows it to each organization | 5584 |
| PUB-3 | 2 | HIGH | Install, update, auto-update and fork from the catalog (§7) | PUB-2c, MKT-6 (task 4520), PUB-Q5 | Install v1, release v1.1, update in one click, data kept | 5579 |
| PUB-4 | 3 | HIGH | Export to GitHub from the Studio IDE | PUB-1, PUB-Q4 | A pull request opens with the folder | 5580 |
| PUB-5a | 4 | HIGH | Publisher accounts and the submit of a repository | PUB-2b | An outside publisher submits a repository | 5585 |
| PUB-5b | 4 | HIGH | The review queue and the Community listing | PUB-5a, PUB-Q3 | A reviewed community app is listed | 5586 |
| PUB-5c | 5 | HIGH | "Load from GitHub" for one organization (§7.5) | PUB-3, PUB-Q2 | An admin loads a repository with the warning | 5587 |

The rungs follow `orchestration_playbook.md` §6d. Rung 1 ends at the PUB-2c demo: a staged Aroh app shows in HathiLabs. Rung 2 is the install and the update. The `Rung N` tags on the board are the authority.

PUB-2a has these build slices. PUB-2a-1 (task 5598) moves the path rules to `acb_common`. PUB-2a-2 (task 5599) makes `listing.json` a named file. PUB-2a-3 (task 5600) adds the pure release checks of `acb_common/app_release.py`. PUB-2a-4 (task 5601) adds the catalog tables and the ingest of `customer_console/app_releases.py`, behind the `ReleaseReader` contract. The GitHub reader and the sync job follow in a later PUB-2a slice.

PUB-2 (task 5578) is the parent of PUB-2a to PUB-2c. PUB-5 (task 5581) is the parent of PUB-5a to PUB-5c.

**MKT-3 and PUB-3 share one update path.** The slice that comes first builds it, and the other one uses it.

## 11. Owner acts

1. Give the Console a GitHub credential that reads `aroh-apps`.
2. Give each deployment key the capability `catalog_read`.
3. Make the publisher key, when PUB-Q1 takes that answer.
4. Add each source in the Console, and promote each version.
5. Flip `APP_CATALOG_ORGS`.
6. Register any GitHub write permission that PUB-Q4 chooses.

## 12. Open questions

| Id | Question | Recommendation | Blocks |
|---|---|---|---|
| PUB-Q1 | What proves a release of the private `aroh-apps` repository? | A publisher key. The repository stays private, with no new plan | The first promote |
| PUB-Q2 | Who approves a From GitHub version before members run it? | A second holder of `studio:publish` (D180). In a one-admin organization, the admin who loads it. That is a new exception to PKG-Q10, so only the owner grants it | PUB-5c |
| PUB-Q3 | Does a security pull stop installed apps? | No remote stop in the first release. Tell each admin the reason, with a switch-off button | PUB-5b |
| PUB-Q4 | How does Export to GitHub get the right to write? | A second GitHub App for publishing, with Contents and Pull requests write, on the apps repository only. The customer App gets no new write | PUB-4 |
| PUB-Q5 | May an organization admin install a promoted app that holds code, with no second holder of `studio:publish`? | Yes, for the exact promoted bytes only, as MKT-Q5 does for reviewed bundles | PUB-3 |

## 13. What this spec changes in other specs

| Text | Its rule | The change |
|---|---|---|
| `app_marketplace.md` §1.2 item 1 | No third-party publisher | **Amended by D259** for free apps. Paid apps stay with D207.3 |
| `app_marketplace.md` §1.2 item 3 | No code from a bundle runs | **Amended by D259** for an app from the catalog or from GitHub, under §8. A repository bundle stays declarative |
| `app_marketplace.md` §1.2 item 4 | A bundle comes from the repository | **Amended by D259.** The catalog and a GitHub repository are two more sources |
| `app_marketplace.md` §1.2 item 7 | No automatic update | **Amended by D259** for Aroh apps that an admin turns on (§7.3) |
| `app_marketplace.md` §3, stage 3 | Third-party publishers are not decided | **Amended by D259** for free apps |
| `app_marketplace.md` §5.1 | Do not add a second registry (D205) | **Amended by D259 (Q2).** The repository registry holds repository bundles. The catalog holds released apps. There is no third |
| `app_marketplace.md` §10 item 5 | No listing leaves the company | **Holds** for the private catalog. A Community app comes from its publisher's repository, not from a company's listing |
| `ai_studio.md` §1.2 item 5, `package_host.md` §1.2 item 8 | No cross-company marketplace, lifted by D207 for stages 1 and 2 | **D259 also lifts it** for Community and From GitHub |
| `agent_sandbox.md`, the non-goal on a tool marketplace | Holds because the store copies a reviewed bundle | A From GitHub app is not reviewed. It is still a copy of source into one company, and no running tool crosses |
| PKG-Q10, `ai_studio.md` §19.10 rule 7 | Another holder approves a version | **Not changed by D259.** PUB-Q5 asks for catalog apps, and PUB-Q2 for From GitHub |
| `ai_studio.md` §6.5, the folder table | The paths of an app folder | PUB-2a adds `listing.json` (§4) |
| `github_integration.md` G-9 | The App has no Contents permission | **Holds.** PUB-Q4 asks the owner |
| `app_marketplace.md` §11 | The store is a page of AI Studio | Task 5573 moves the surface to All apps. That task amends §11 |

## 14. Verification commands

```bash
node .claude/hooks/ste-lint.mjs project-docs/specs/app_store.md
timeout 600 uv run pytest tests/unit/test_index_completeness.py tests/unit/test_decision_ids.py tests/unit/test_doc_names_resolve.py -q
```

For each slice (G12):

```bash
# PUB-2a-1 and PUB-2a-2: the path rules and listing.json
timeout 600 uv run pytest tests/unit/test_studio_paths_one_home.py tests/unit/test_studio_listing_file.py -q -n 2
# PUB-2a-3: the pure release checks
timeout 600 uv run pytest tests/unit/test_app_release_format.py tests/unit/test_app_catalog_ingest.py tests/unit/test_studio_folder.py tests/unit/test_studio_bundles.py tests/unit/test_fence_lists.py -q -n 2
# PUB-2a, the later slices: the tables and the sync need a database (R8)
eval "$(bash scripts/dev_db.sh --export)"
timeout 900 uv run pytest tests/unit/test_studio_listing_file_r8.py -q -n 2
# PUB-2a-4: the catalog tables and the ingest
timeout 900 uv run pytest tests/unit/test_app_release_ingest.py tests/unit/test_app_release_ingest_r8.py -q -n 2
```

## Changelog

- **2026-12-08, PUB-0 (task 5576).** First version.
- **2026-12-08, PUB-2a-3 (task 5600).** The audit answers G1 to G12 go into §4, §5, §6 and §14. §10 gets the rung column.
- **2026-12-08, PUB-2a-3 (task 5600), fix round 2.** §5.1 items 9, 11 and 12 hold no ZIP64 record, one parser and the flag bits. §4 item 12 holds printable ASCII in `support`.
- **2026-12-08, PUB-2a-3 (task 5600), fix round 1.** §4 items 12 and 13 hold the `support` link and `json_bad_text`. §5.1 items 7 to 10 hold one content for each tool. §7.7 item 4 holds the publisher ids that look like Aroh.
- **2026-12-08, PUB-2a-3 (task 5600), build.** `acb_common/app_release.py` holds the pure release checks of §5 and §6.2, with their reason codes in `REASONS`. The fences are `test_app_release_format.py` and `test_app_catalog_ingest.py`.
