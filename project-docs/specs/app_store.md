# The app store pipeline: releases, the catalog and trust tiers (WS-STU, STU-PUB)

> **Product:** Metorite · **Feature:** how an app reaches the App Store from outside the Metorite repository · **Updated:** 2026-12-08 · **Owner:** vjvarada

> **Status:** 🆕 **ACTIVE, 2026-12-08 (D259, PUB-0, task 5576). No build slice is done.**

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
| Operator sign-in and operator roles | `customer_console.md` |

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

**One file is new: `listing.json`, at the root of the folder.** It holds the facts of a release that the manifest does not hold. Its field names are the names of the listing file of `app_marketplace.md` §5.1.

| Field | Rule |
|---|---|
| `version` | `MAJOR.MINOR.PATCH`. It rises with each release |
| `publisher` | The publisher id. `aroh` for an Aroh app |
| `icon` | An icon name of the UI kit |
| `category`, `description`, `support`, `data_statement` | Text |
| `licence` | An SPDX id, or `proprietary` |
| `kit` | `{"min": "1", "max": "1"}`. Each value is a Studio contract version (`acb_common/studio_contract.py`) |
| `changelog` | What changed in this version. Markdown, at most 4,000 characters |
| `deprecated`, `locked` | Component keys, as in `app_marketplace.md` §5.3 and §9.2 |

1. The slug is the `id` of `app.json`.
2. **No person types what an app asks for.** `acb_common/studio_consent.consent` computes it from the manifest.
3. The ingest reads `listing.json` and removes it before the join. So it never enters a draft.

## 5. The release

### 5.1 The tag and the assets

| Item | Rule |
|---|---|
| Apps repository | `apps/<slug>/` for each app in `aroh-apps`. A repository for one app puts the folder at its root |
| Tag | `<slug>@<version>` |
| Assets | `<slug>-<version>.zip`, `release.json` and, with a publisher key, `release.json.sig` |
| Zip | The folder content at the zip root, with no top directory |
| Left out of the zip | `tests/`, captures, `node_modules/` and dot files |

### 5.2 `release.json`

| Field | Rule |
|---|---|
| `format` | The whole number 1 |
| `slug`, `version` | Equal to the tag, to `app.json` and to `listing.json` |
| `zip`, `size`, `sha256` | The asset name, its bytes, and 64 lowercase hex characters |
| `kit`, `changelog`, `licence`, `publisher` | Copies of `listing.json`. A difference refuses the release |
| `repository`, `commit` | `owner/name`, and 40 hex characters |
| `proof` | `{"type": ...}`, one of the types of §5.3. A publisher key also names `key_id` |

### 5.3 The proof

| `type` | What the ingest checks | Where it works |
|---|---|---|
| `github_attestation` | The attestation covers the zip `sha256`. Its signer is the release workflow of this source | A public repository. A private one needs GitHub Enterprise Cloud |
| `publisher_key` | `release.json.sig` is a valid Ed25519 signature over the exact bytes of `release.json` | Any repository. The source row holds the public key |
| `none` | `sha256` only | From GitHub. An Aroh or Community version with `none` cannot be promoted |

⚠️ **`Hathi-Labs` is on the GitHub Team plan (read on 2026-12-08).** So a private `aroh-apps` makes no attestation. PUB-Q1 holds the choice.

## 6. The catalog (PUB-2)

**The catalog is operator data, not tenant data.** Its tables live in the Console database (`infra/customer_console/`). No tenant table holds a catalog row. The apps service of the Console is the one writer.

### 6.1 Sources

1. A source holds the GitHub repository id, the tier, the publisher and the proof type. It also holds the public key or workflow path.
2. **Trust follows the repository id, not its name.** A renamed or transferred repository keeps no trust through its old name.
3. Only an operator with the `admin` role adds, changes or stops a source (D64.3).
4. The first source that releases a slug owns that slug. No other source can release it.

### 6.2 Ingest

A sync job reads the releases of each source. A webhook may start it sooner. For one release, the ingest does these steps in order. A failed step writes no version and one audit row.

1. The release has the assets of §5.1.
2. The zip `sha256` and `size` match `release.json`.
3. The proof of §5.3 passes for this source.
4. The unzip is safe. It refuses a path escape, a link and a nested archive. It refuses a size above the draft file store caps.
5. The unpacked size is counted while the bytes are read, not from the zip headers.
6. `listing.json` passes the rules of §4, and `release.json` agrees with it.
7. `acb_common/studio_folder.join_folder` and `studio_manifest.validate_manifest` accept the folder.
8. The version is higher than each version of the slug. A component leaves only after a version that deprecates it.

**The ingest runs no code of the release.** It builds nothing and installs no package.

**A version never changes.** The same slug and version with another `sha256` is refused. A moved tag changes nothing.

**The catalog keeps the bytes.** So a deleted GitHub release changes no install.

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

1. The gateway reads the catalog from the Console with its deployment key, as it reads seats.
2. The gateway names the organization from the session, never from the request (R5).
3. The read is read-only. No tenant route writes a catalog row.
4. The flag `APP_CATALOG_ORGS` is new and empty by default. An organization outside it gets 404.
5. A Console that does not answer hides the catalog listings. It breaks no installed app.

## 7. Install, update and fork (PUB-3)

**The install is the install of `app_marketplace.md` §6, with the catalog as a second source.** There is no second install path.

### 7.1 Install

1. The gateway reads the version bytes from the catalog and checks `sha256` again.
2. It runs the join and the validator again, with the action catalog of the deployment and the screen checks.
3. One session writes the app, its version, its files and the origin row. A refusal writes nothing.
4. The origin row names the source (`repository` or `catalog`), the slug, the version and the hash. The new columns are nullable (R6).
5. The promote is the review of the exact bytes of an Aroh or Community version. This extends the bundle approval of `app_marketplace.md` §6.3.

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

1. The admin gives a repository URL. The gateway reads one release of it and runs the steps of §6.2 for that organization.
2. The install screen shows "Not reviewed by Aroh" and the consent of §4 before the install.
3. The gateway fetches only from the GitHub API hosts. It follows no other URL from the release.
4. PUB-Q2 holds who approves the loaded version.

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
| A bad hash, signature, tag move, path escape, link or zip bomb writes no version | `tests/unit/test_app_catalog_ingest.py` | PUB-2a |
| The ingest uses the one join and the one validator | `tests/unit/test_studio_folder.py`, widened | PUB-2a |
| Only an admin operator moves a state, and each move writes one audit row | `tests/unit/test_app_catalog_states_r8.py` | PUB-2b |
| An organization outside the audience reads no staged version. No tenant route writes | `tests/unit/test_app_catalog_read_r8.py`, `tests/unit/test_flag_registry.py` | PUB-2c |
| Install v1, update to v1.1, data kept. Company B reads no row of company A | `tests/unit/test_store_catalog_install_r8.py` | PUB-3 |
| Auto-update applies no widened or clashing version | `tests/unit/test_store_auto_update.py` | PUB-3 |
| A fork has no origin row and gets no update | `tests/unit/test_store_catalog_install_r8.py` | PUB-3 |
| An export opens a pull request and pushes no branch of its own to the default branch | `tests/unit/test_studio_export_github.py` | PUB-4 |
| "Load from GitHub" is off by default, admin only, and reaches no other organization | `tests/unit/test_store_load_github_r8.py` | PUB-5c |

## 10. The slices

| Slice | Tier | What | Depends on | Demo or done when | Task |
|---|---|---|---|---|---|
| PUB-0 | LOW | This spec, the index row and D259 | D207 | The doc fences pass | 5576 |
| PUB-1 | STANDARD | `aroh-apps`: the template, the CI and the release on a tag (§4, §5) | PUB-0 | A tag makes a release with the assets of §5.1 | 5577 |
| PUB-2a | HIGH | The catalog tables, the sources and the ingest (§6.1, §6.2) | PUB-0 | A release enters as staged, and a bad one does not | 5582 |
| PUB-2b | HIGH | The states, promote and pull in the Operator Console (§6.3) | PUB-2a | Promote and pull work, with the audit | 5583 |
| PUB-2c | HIGH | The tenant read and the flag (§6.4) | PUB-2b | A staged release shows in HathiLabs only. Promote shows it to each organization | 5584 |
| PUB-3 | HIGH | Install, update, auto-update and fork from the catalog (§7) | PUB-2c, MKT-6 (task 4520) | Install v1, release v1.1, update in one click, data kept | 5579 |
| PUB-4 | HIGH | Export to GitHub from the Studio IDE | PUB-1 | A pull request opens with the folder | 5580 |
| PUB-5a | HIGH | Publisher accounts and the submit of a repository | PUB-2b | An outside publisher submits a repository | 5585 |
| PUB-5b | HIGH | The review queue and the Community listing | PUB-5a, PUB-Q3 | A reviewed community app is listed | 5586 |
| PUB-5c | HIGH | "Load from GitHub" for one organization (§7.5) | PUB-3, PUB-Q2 | An admin loads a repository with the warning | 5587 |

PUB-2 (task 5578) is the parent of PUB-2a to PUB-2c. PUB-5 (task 5581) is the parent of PUB-5a to PUB-5c.

**MKT-3 and PUB-3 share one update path.** The slice that comes first builds it, and the other one uses it.

## 11. Owner acts

1. Give the Console a GitHub credential that reads `aroh-apps`.
2. Make the publisher key, when PUB-Q1 takes that answer.
3. Add each source in the Console, and promote each version.
4. Flip `APP_CATALOG_ORGS`.

## 12. Open questions

| Id | Question | Recommendation | Blocks |
|---|---|---|---|
| PUB-Q1 | What proves a release of the private `aroh-apps` repository? | A publisher key. The repository stays private, with no new plan | The first promote |
| PUB-Q2 | Who approves a From GitHub version before members run it? | A second holder of `studio:publish` (D180). In a one-admin organization, the admin who loads it | PUB-5c |
| PUB-Q3 | Does a security pull stop installed apps? | No remote stop in the first release. Tell each admin the reason, with a switch-off button | PUB-5b |

## 13. What this spec changes in other specs

| Text | Its rule | The change |
|---|---|---|
| `app_marketplace.md` §1.2 item 1 | No third-party publisher | **Amended by D259** for free apps. Paid apps stay with D207.3 |
| `app_marketplace.md` §1.2 item 3 | No code from a bundle runs | **Amended by D259** for a catalog app, under §8. A repository bundle stays declarative |
| `app_marketplace.md` §1.2 item 4 | A bundle comes from the repository | **Amended by D259.** The catalog is a second source |
| `app_marketplace.md` §1.2 item 7 | No automatic update | **Amended by D259** for Aroh apps that an admin turns on (§7.3) |
| `app_marketplace.md` §11 | The store is a page of AI Studio | Task 5573 moves the surface to All apps. That task amends §11 |

## 14. Verification commands

```bash
node .claude/hooks/ste-lint.mjs project-docs/specs/app_store.md
timeout 600 uv run pytest tests/unit/test_index_completeness.py tests/unit/test_decision_ids.py tests/unit/test_doc_names_resolve.py -q
```

## Changelog

- **2026-12-08, PUB-0 (task 5576).** First version.
