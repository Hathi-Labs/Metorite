# Aroh on Google Cloud: the plan, the cost and the blockers

<!-- ste-tier: strict -->

**Task:** AROH-0, task 4237, under the epic AROH, task 4236.

**Written:** 2026-11-28, by the lane `aroh-research` on `aroh-dev-1`.

**Prices read:** 2026-11-28, from the Cloud Billing Catalog API (§2.4). All
prices are list prices in USD, before any discount.

**Reference page:** `docs/gcp_aroh.md` holds the project, the network and the
boxes. This page holds the plan to run Aroh there. It does not copy those facts.

---

## 1. The answer first

| # | Question | Answer |
|---|---|---|
| 1 | Cost per month | About **USD 244** for the stack in the expected case, plus the Gemini calls. The model calls cost more than the stack when people use chat (§2). |
| 2 | Supabase ties | The tenant app is almost free of Supabase. Four ties need code or a script: the operator sign-in, the GCS mode of the object store, one backup command and the app role. The rest is configuration (§3). |
| 3 | Cloud SQL fit | The five extensions of the ladder are on Cloud SQL Postgres 16. `age` is not in use. The `postgres` user is not a true superuser. AROH-1 must run three tests (§4). |
| 4 | Google sign-in | Plain Google OAuth. Members: configuration only. Operators: code, because the operator console uses Supabase Auth today (§5). |
| 5 | Google mail | The Google Workspace SMTP relay, through the one mail seam (§6). |
| 6 | IAM blockers | Our account cannot change IAM or make a bucket. Five asks go to the Google admin (§7). |
| 7 | Region | Mumbai, `asia-south1`, for the VM and Cloud SQL (§8). |

Points 4, 5 and 6 are also on task 4236, as the comments "AROH-0 point N
answered", because AROH-5 and AROH-6 start from them.

---

## 2. Point 1: the cost per month

### 2.1 The production stack, three cases

The assumptions of each case are in §2.2. Each unit price is in §2.4.

| Item | Low | Expected | High |
|---|---:|---:|---:|
| App VM, N2D, 730 hours | 40.71 (2 vCPU, 8 GB) | 81.42 (4 vCPU, 16 GB) | 162.84 (8 vCPU, 32 GB) |
| External IPv4 of the VM | 3.65 | 3.65 | 3.65 |
| VM disk, `pd-balanced` | 6.00 (50 GB) | 12.00 (100 GB) | 24.00 (200 GB) |
| VM disk snapshots | 1.04 (20 GB) | 2.08 (40 GB) | 5.20 (100 GB) |
| Cloud SQL, zonal, dedicated core | 59.20 (1 vCPU, 3.75 GB) | 121.47 (2 vCPU, 8 GB) | 242.94 (4 vCPU, 16 GB) |
| Cloud SQL SSD storage | 2.04 (10 GB) | 5.10 (25 GB) | 20.40 (100 GB) |
| Cloud SQL backups | 0.96 (10 GB) | 2.40 (25 GB) | 9.60 (100 GB) |
| Cloud SQL IP address | 0.00 | 0.00 | 8.76 |
| Cloud Storage, Standard, Mumbai | 0.46 (20 GB) | 2.30 (100 GB) | 13.80 (600 GB) |
| Egress to the internet, to India | 2.40 (20 GB) | 12.00 (100 GB) | 60.00 (500 GB) |
| Secret Manager | 0.84 (20 secrets) | 2.04 (40 secrets) | 3.24 (60 secrets) |
| Cloud Logging | 0.00 | 0.00 | 0.00 |
| **Stack, no model calls** | **117.30** | **244.46** | **554.43** |
| Vertex Gemini (§2.3) | 52.80 | 528.00 | 3,168.00 |
| **Total** | **170.10** | **772.46** | **3,722.43** |

**Read the table this way.** The stack costs USD 117 to 554 a month. The model
calls grow with use, so the AI credits of each tenant must pay for them (D152).
Metorite production on Hostinger costs about USD 15 a month for the box
(`deploy/hostinger/README.md`, KVM 2 row), plus Supabase. The GCP stack costs
more, and it takes away the Supabase bill.

### 2.2 The assumptions

- **The app VM.** Production runs today on a Hostinger KVM 2: 2 vCPU, 8 GB,
  no swap. It runs the gateway, the workbench, the Console, the operator
  console, the agent edge, Redis and the meeting bot
  (`project-docs/specs/staging_and_daily_release.md` §5.1). That box restarted
  the gateway 36 times in 24 hours. So the low case equals today's box, and
  the expected case is the KVM 4 size that `deploy/hostinger/README.md`
  recommends (4 vCPU, 16 GB).
- **Redis runs on the VM**, in a container, as it does on Hostinger. It costs
  nothing extra. Memorystore is not in this plan.
- **One Cloud SQL instance holds three databases:** the tenant database, the
  Console database and the LiteLLM database. Today these are 193 MB and 11 MB
  for `acb` and `litellm_proxy` (`project-docs/specs/backup_and_restore.md:83`).
  Aroh starts empty, so 10 GB, the smallest disk, is enough at first.
- **A dedicated core, not a shared core.** The shared-core `db-g1-small` costs
  less (USD 30.66 a month), but the gateway pools need steady CPU.
- **Zonal, not high availability.** A regional instance doubles the vCPU and
  RAM price (SKU `65ED-2048-3203` is USD 0.0991 an hour, against USD 0.0496).
- **Backups:** seven daily automated backups with point-in-time recovery on.
  The table budgets the backup store at one times the database size. The
  catalog has no separate SKU for the PITR logs. Read the first bill to
  confirm.
- **The Cloud SQL IP SKU** (`F0AE-7399-2B25`, USD 0.012 an hour) is in the
  high case only. Nobody confirmed whether Google charges it for an instance
  with a private IP only.
- **The VM IPv4.** The SKU `C054-7F72-A02E` gives 721 free hours a month for
  each billing account. `aroh-dev-1` already holds an external IP, so the
  table charges the app VM for its own IP. The SMTP relay needs a static IP
  (§6).
- **Logging.** The first 50 GiB of logs each month are free (SKU
  `143F-A1B0-E0BE`). The stack writes much less than that.
- **No discount.** The table uses list prices. A committed use discount or
  a sustained use discount lowers the VM and Cloud SQL lines. Nobody read
  those rates.

### 2.3 Vertex Gemini: the assumed load

- **One chat turn** = 8,000 input tokens (the system text, the tools and the
  history) and 800 output tokens.
- **The model mix** = 80% Gemini 3.8 Flash and 20% Gemini 4 Argon, both on the
  `global` location (`docs/gcp_aroh.md` §7).
- **One turn costs** USD 0.018 on Flash and USD 0.048 on Argon. So the mix
  costs USD 0.024 a turn.
- **Turns a month:** 22 working days.
  - Low: 10 members, 10 turns a day = 2,200 turns.
  - Expected: 50 members, 20 turns a day = 22,000 turns.
  - High: 200 members, 30 turns a day = 132,000 turns.
- **Not in the number:** context caching, batch prices and embeddings. Each
  one changes the cost. AROH-4 must measure real token counts on a test
  stack. A live run over USD 0.50 needs Vijay.

### 2.4 The unit prices and their SKUs

All rows are `asia-south1` (Mumbai), OnDemand, from the catalog on 2026-11-28.

| Service | SKU | Description | Price |
|---|---|---|---|
| Compute | `0DAC-F520-B2D1` | N2D AMD Instance Core running in Mumbai | 0.018151 per vCPU hour |
| Compute | `E021-0FE4-1AC3` | N2D AMD Instance Ram running in Mumbai | 0.002433 per GiB hour |
| Compute | `406A-AA4B-1013` | C2D AMD Instance Core running in Mumbai | 0.019512 per vCPU hour |
| Compute | `BD36-0399-11EF` | C2D AMD Instance Ram running in Mumbai | 0.002613 per GiB hour |
| Compute | `DFC1-04D4-B4A1` | E2 Instance Core running in Mumbai | 0.0261993 per vCPU hour |
| Compute | `90AB-A7A8-F873` | E2 Instance Ram running in Mumbai | 0.00351072 per GiB hour |
| Compute | `C24C-88D9-75ED` | Balanced PD Capacity in Mumbai | 0.12 per GiB month |
| Compute | `A0EA-3B8B-0794` | Storage PD Snapshot in Mumbai | 0.052 per GiB month |
| Compute | `C054-7F72-A02E` | External IP Charge on a Standard VM | 721 hours free, then 0.005 per hour |
| Cloud SQL | `DF80-E0D1-CCE3` | Cloud SQL for PostgreSQL: Zonal - vCPU in Mumbai | 0.0496 per vCPU hour |
| Cloud SQL | `72C1-62A1-2C8B` | Cloud SQL for PostgreSQL: Zonal - RAM in Mumbai | 0.0084 per GiB hour |
| Cloud SQL | `42A1-880A-9B0F` | Cloud SQL for PostgreSQL: Zonal - Standard storage in Mumbai | 0.204 per GiB month |
| Cloud SQL | `D737-A9D2-80AB` | Cloud SQL: Backups in Mumbai | 0.096 per GiB month |
| Cloud SQL | `63F5-312D-3156` | Cloud SQL for PostgreSQL: Zonal - Small instance in Mumbai | 0.042 per hour |
| Cloud SQL | `F0AE-7399-2B25` | Cloud SQL for PostgreSQL: Zonal - IP address reservation in Mumbai | 0.012 per hour |
| Cloud Storage | `2717-BEFE-3773` | Standard Storage Mumbai | 0.023 per GiB month |
| Networking | `31FB-BB20-320E` | Network Internet Data Transfer Out from Mumbai to India | 0.12 per GiB, first TiB |
| Secret Manager | `7756-ADEF-84F4` | Secret version replica storage | 6 free, then 0.06 per version month |
| Secret Manager | `EBA7-264F-2D2C` | Secret access operations | 10,000 free, then 0.000003 each |
| Logging | `143F-A1B0-E0BE` | Log Storage cost | 50 GiB free, then 0.50 per GiB |
| Vertex AI | `2A35-AC68-14D6` | Gemini 3.8 Flash Global Text Input - Predictions | 1.50 per million tokens |
| Vertex AI | `90FD-DC5F-DC55` | Gemini 3.8 Flash Global Text Output - Predictions | 7.50 per million tokens |
| Vertex AI | `3BAE-62B7-C9B9` | Gemini 4 Argon Global Text Input - Online Predictions | 4.00 per million tokens |
| Vertex AI | `1E84-F91D-8B95` | Gemini 4 Argon Global Text Output - Online Predictions | 20.00 per million tokens |
| Identity Platform | `25AA-EC24-EA10` | Tier 1 Monthly Active Users | 50,000 free, then 0.0055 each |

A month is 730 hours. A machine price is (vCPU × core price + GiB × RAM price)
× 730. The N2D rows agree with the console: `n2d-standard-4` = USD 81.42
(`docs/gcp_aroh.md` §4). In Mumbai, E2 costs more than N2D for each vCPU and
each GiB, so this plan uses N2D.

**Read a price again.** The Catalog API needs no IAM role. The box identity
`sa-aroh-dev` can read it.

```bash
TOK=$(gcloud auth print-access-token)
curl -s -H "Authorization: Bearer $TOK" \
  "https://cloudbilling.googleapis.com/v1/services/6F81-5844-456A/skus?currencyCode=USD&pageSize=5000" \
  | jq -r '.skus[] | select(.skuId=="0DAC-F520-B2D1") | .pricingInfo[0].pricingExpression.tieredRates'
```

The service IDs: Compute `6F81-5844-456A`, Cloud SQL `9662-B51E-5089`, Cloud
Storage `95FF-2EF5-5EA1`, Networking `E505-1604-58F8`, Secret Manager
`EE82-7A5E-871C`, Vertex AI `C7E2-9256-1C43`, Logging `5490-F7B7-8DF6`,
Identity Platform `DC5D-D207-FD2F`. The catalog response has more than one
page, so follow `nextPageToken`.

### 2.5 The boxes that run now

| Box | Machine | Per month | Note |
|---|---|---:|---|
| `aroh-dev-1` | `c2d-highcpu-32`: 32 vCPU, 64 GB | 577.88 | Read from the metadata server on 2026-11-28. `docs/gcp_aroh.md` §4 still says `n2d-standard-16` (USD 325.67). |
| `aroh-dev-1` disk | 300 GB `pd-balanced` | 36.00 | `lsblk` on the box |
| `aroh-dev-1` snapshots | about 100 GB stored, 7 days | 5.20 | an estimate of the stored size |
| `aroh-dev-1` IPv4 | ephemeral, in use | 0.00 to 3.65 | it takes the 721 free hours first |
| `aroh-sandbox-1` | `n2d-standard-2` and 50 GB | 46.71 | `docs/gcp_aroh.md` §4a |
| **Total** | | **about 666 to 669** | |

**Lower the dev box cost.** A stopped VM pays for its disk only. The box at
264 hours a month (12 hours on 22 days) costs USD 208.99 for the machine. The
resize to `c2d-highcpu-32` added USD 252 a month against `n2d-standard-16`.

**The test stack of AROH-1 and AROH-2** is the low case of §2.1. It costs
about USD 0.16 an hour for the stack without model calls. Delete it when the
rung 1 demo is done.

---

## 3. Point 2: every Supabase tie, and what Aroh uses instead

"Config" means a setting or a value. "Code" means a change in the repo.

| Tie | Where | What Aroh uses | Config or code |
|---|---|---|---|
| The roles `anon`, `authenticated`, `service_role` | 11 migrations, for example `infra/postgres/222_chat_session_exists.sql:96`. Each runs `REVOKE ALL` on a function or a table, inside `IF EXISTS (pg_roles ...)`. | Nothing. The guard skips a role that does not exist. | Neither |
| `auth.uid()`, `auth.jwt()`, `auth.users`, the `storage` schema | none in `infra/postgres/` | not needed | Neither |
| RLS policies | `infra/postgres/generated/04_policies.sql`: `organization_id = current_setting('app.tenant_id', true)::uuid`, no `TO` role | the same policies | Neither |
| The app role `acb_app` (NOSUPERUSER, NOBYPASSRLS) | made by scripts, not by migrations: `scripts/staging_refresh.sh:135-143`, `scripts/dev_up.sh:653-665` | the same role, made once on Cloud SQL | Code: a script step for AROH-1 |
| The `extensions` schema | `scripts/bootstrap_external_db.sh:21-50` puts the extensions in `public` | Cloud SQL puts them in `public` by default | Config: run the script once |
| Member sign-in | Auth.js, not Supabase (`workbench/control_plane/src/auth.ts`) | the Auth.js Google provider | Config (§5) |
| Operator sign-in | Supabase Auth: `workbench/operator_console/src/app/login/page.tsx:39` (`/auth/v1/authorize`), `src/lib/otp.ts:152,159` (`/auth/v1/otp`, `/auth/v1/verify`), `apps/services/customer_console/customer_console/operator_signin.py:490` (`/auth/v1/user`). Settings `OPERATOR_SUPABASE_URL`, `OPERATOR_SUPABASE_ANON_KEY`. | a Google ID token, checked against Google's keys | Code (§5) |
| Operator sign-in mail | the Supabase project sends the sign-in email. Its default body holds a link and no code (`otp.ts:140-145`). | none: the operator email code is off in Aroh | Config |
| The object store | `packages/acb_common/acb_common/object_store.py`: boto3 S3, with a Supabase sign-in mode (`:219-250`) and a key pair mode | a GCS mode with the VM identity | Code (§7.1) |
| The pooler | `packages/acb_common/acb_common/db.py:139-146` and `DB_STATEMENT_CACHE_SIZE`. The pool sizes in `settings.py` fit the Supabase cap of 15 connections. | a direct connection to the Cloud SQL private IP | Config: leave `DB_STATEMENT_CACHE_SIZE` unset, and set the pool sizes |
| The database address | `postgres.<ref>@pooler:5432/postgres` (`docs/EXTERNAL_POSTGRES.md:30`) | `postgres@10.41.x.x:5432/<db>` with `sslmode=require` | Config |
| Backup, the roles dump | `scripts/backup_db.sh:792`: `pg_dumpall --globals-only` | `pg_dumpall --globals-only --no-role-passwords`. Cloud SQL blocks `pg_authid` by default, and that flag reads `pg_roles` instead. | Code: one line, AROH-6 |
| Backup, the data dump | `scripts/backup_db.sh:838`: `pg_dump -Fc` of each database | the same | Neither |
| Backup, off the box | `scripts/offbox_lib.sh:254-263`: rclone with `TYPE=s3`. `deploy/secrets/manifest.json:62` holds a Supabase endpoint. | rclone with its GCS backend and the VM identity | Config, with a small change in `offbox_lib.sh` for the GCS type |
| Restore | `scripts/restore_db.sh:172-194`: `--clean --if-exists --no-owner --no-acl` | the same | Neither |
| The backup unit | `deploy/hostinger/acb-backup.service` | the same script, from a unit under `deploy/gcp/` | Code: AROH-2 or AROH-6 |
| Realtime, Edge Functions, the Supabase CLI | none in the repo | not needed | Neither |

---

## 4. Point 3: the Cloud SQL fit (input to AROH-1)

### 4.1 Extensions

| Extension | Where the ladder makes it | On Cloud SQL Postgres 16 |
|---|---|---|
| `uuid-ossp` | `infra/postgres/01_schema.sql:5` | yes, version 1.1 |
| `vector` | `01_schema.sql:6` and five later files | yes, pgvector 0.8.5 |
| `pg_trgm` | `infra/postgres/170_projects_search_trgm.sql:100` | yes, version 1.6 |
| `pgcrypto` | `infra/customer_console/001_customer_console.sql` (the Console) | yes, version 1.3 |
| `citext` | `infra/customer_console/001_customer_console.sql` (the Console) | yes, version 1.6 |
| `age` | `01_schema.sql:11`, a comment only | not needed |

Source: the Google page "Configure PostgreSQL extensions" for Cloud SQL. Only a
member of `cloudsqlsuperuser` can make an extension. The `postgres` user is a
member.

### 4.2 The migration role (H-448)

- Cloud SQL gives no true superuser. The `postgres` user has no `SUPERUSER`
  attribute. It has `CREATEROLE`, `CREATEDB` and `LOGIN` (Google page "About
  PostgreSQL users").
- No numbered migration needs a superuser. No migration has `ALTER ROLE`,
  `ALTER SYSTEM`, an event trigger or `COPY ... FROM PROGRAM`.
- One migration has `CREATE ROLE`: `550_acb_definer_lookups.sql` (AROH-1c,
  task 4416) makes the NOLOGIN role `acb_definer`. A `CREATEROLE` owner can
  run it. The role is cluster-wide. On a server with two owners, the first
  owner that runs 550 makes the role. The second owner then needs a grant
  from the first one, and 550 stops with that statement. §4.3 gives the reason.
- The three `CREATE EXTENSION` lines of the tenant ladder run in
  `scripts/bootstrap_external_db.sh`. `apply_migrations.sh` skips the `00_`
  and `01_` files.
- **The plan:** `postgres` runs the bootstrap and the ladder, and owns the
  tables. The app connects as `acb_app`, which is NOSUPERUSER and NOBYPASSRLS.

### 4.3 FORCE RLS

`infra/postgres/generated/04_policies.sql` turns on ENABLE and FORCE row level
security on each tenant table. FORCE binds the table owner too. A role with
`SUPERUSER` or `BYPASSRLS` still passes it. Some functions are `SECURITY
DEFINER` (for example `infra/postgres/222_chat_session_exists.sql`). Their
comments (222:33-68) require an owner with no bypass.

**Measured on `aroh-sql-test` (task 4238):** no role has `BYPASSRLS`, so 9
lookups that must see every tenant saw no row. Migration 550 (task 4416)
fixes them:

- The NOLOGIN role `acb_definer` owns the 9 lookups. It has no bypass.
- Each table that they read has one SELECT policy `TO acb_definer USING (true)`.
- The owner joins the role with SET and without INHERIT. So FORCE RLS still
  binds a session of the owner.
- `infra/postgres/README.md` gives the rule for a later migration.

The app sign-in needs `IDENTITY_CUTOVER=true` and `ACB_GRAPH_TENANT_BIND=true`
as well (`docs/EXTERNAL_POSTGRES.md` §3.1). Without them, the access lookup
reads `app_user` with no tenant bound.

### 4.4 What AROH-1 must test

Google's pages do not state these. Do not trust them until AROH-1 reads them
on `aroh-sql-test`:

1. `SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname IN ('postgres','acb_app');`
   The `acb_app` row must be `f, f`. If `postgres` shows `rolbypassrls = t`, the
   `SECURITY DEFINER` functions skip RLS. Then a separate owner role must own them.
2. The R8 suites pass as `acb_app`, and a cross-tenant read returns no row.
3. `pg_dumpall --globals-only --no-role-passwords` works as `postgres`.

---

## 5. Point 4: Google sign-in

**Choice: plain Google OAuth (OpenID Connect) for members and operators.
Identity Platform is not in the plan.**

### 5.1 Members: configuration only

- The Auth.js Google provider exists at
  `workbench/control_plane/src/auth.ts:109`. It turns on when `AUTH_GOOGLE_ID`
  and `AUTH_GOOGLE_SECRET` are set (`src/authPosture.ts:103-118`).
- Also set `AUTH_SECRET`. The redirect address is
  `<origin>/api/auth/callback/google`.
- The member list is the gate. The `signIn` callback (`auth.ts:319`) resolves
  the email to a member. Then `packages/acb_auth/acb_auth/deps.py`
  (`_resolve_and_bind`) binds `organization_id` at the tenancy seam. The
  tenancy code does not change.
- **One code item for AROH-5:** Auth.js accepts each Google account. Add a
  check of `email_verified` in the `signIn` callback, behind a setting that is
  off in Metorite.
- **No domain yet.** Google does not accept a raw IP as a redirect address.
  Test through a tunnel to `http://localhost:<port>`, which Google accepts.

### 5.2 Operators: code

- The operator console uses Supabase Auth for the sign-in and for the check
  of the token (§3).
- AROH-5 adds a second token source to `operator_signin.py`: a Google ID
  token. The console checks its signature against Google's public keys. It
  also checks `aud` (the operator OAuth client) and `hd` (the Dewin domain).
- The directory rule does not change: the provider `google` and the `hd`
  pin `OPERATOR_GOOGLE_HD` (`customer_console/operators.py:129-150`).
- Set `OPERATOR_ALLOW_EMAIL_OTP` off in Aroh, because Supabase sends that email.
- The session stays the same: the opaque `operator_session` cookie, checked
  against the Console database (`customer_console/auth.py:338`).

### 5.3 Why not Identity Platform

- Auth.js already does Google OIDC for members. Identity Platform adds a second
  user store and a second session idiom (CLAUDE.md §5).
- The cost does not decide it: 50,000 monthly users are free (§2.4).

---

## 6. Point 5: Google mail

**Choice: the Google Workspace SMTP relay. The Gmail API is not in the plan.**

### 6.1 The seam today

- One function sends all transactional mail: `resendSender`
  (`workbench/control_plane/src/lib/emailOtp.ts:191`). It posts to Resend.
- Two callers use it: the sign-in code (`src/auth.ts:174-199`) and the invite
  (`src/app/api/admin/members/invite/route.ts:160`, through
  `src/lib/inviteEmail.ts`).
- The sender is `EMAIL_OTP_FROM`. Its default is
  `Metorite <no-reply@metorite.com>` (`emailOtp.ts:48`, `:136`).
- No Python code sends transactional mail.

### 6.2 The code for AROH-6

1. Add an SMTP transport beside `resendSender`. A setting chooses it, and its
   default is Resend.
2. Change the two ready checks: `isEmailOtpProviderReady` (`emailOtp.ts:127`)
   and the gate in `inviteEmail.ts:89`.
3. The control plane has no SMTP library today, so the slice adds one.
4. Test against a local SMTP sink. Never send to a real person without
   Vijay's yes.

### 6.3 What Dewin's Workspace admin sets up

In the Admin console: Apps, Google Workspace, Gmail, Routing, SMTP relay
service.

1. Allowed senders: "Only addresses in my domains". The sender then needs no
   Workspace seat.
2. "Only accept mail from the specified IP addresses": the static external IP
   of the app VM.
3. "Require TLS encryption": on. With the IP allow-list, Aroh stores no mail
   password.
4. A sender address, for example `no-reply@dewin.in`, until Aroh has a domain.
   Dewin confirms that SPF and DKIM for that domain cover Google.

The host is `smtp-relay.gmail.com`, port 587, with TLS. Compute Engine blocks
outbound port 25. Google permits ports 587 and 465 (Google page "Sending email
from an instance"). A change in the Admin console can take up to 24 hours.

### 6.4 Why not the Gmail API

- To send as a domain address with no mailbox of a person, the Gmail API needs
  domain-wide delegation for a service account.
- The org blocks key files. So the service account must sign its own token,
  which needs a token-creator role (an IAM grant) and a Workspace grant.
- The relay needs one admin screen and one IP.

**The limit.** Workspace lets one user send 2,000 messages a day. The relay has
its own limit, and nobody read it yet. Sign-in codes and invites stay far below
both.

---

## 7. Point 6: files, IAM and the blockers

### 7.1 Files on Cloud Storage

- **Choice: a GCS mode in `object_store.py` that uses the VM's attached
  service account.** Aroh then stores no key. The mode stays behind a setting
  that is off in Metorite, and the S3 mode stays the default.
- **Why not an HMAC key with the S3 mode.** That would be configuration only,
  with the endpoint `https://storage.googleapis.com`. But an HMAC key is a
  long-lived secret, and the epic forbids key files. Nobody checked whether the
  org policy permits an HMAC key.
- **Off-box backups** go to a second bucket through rclone's GCS backend, with
  the VM identity (§3).

### 7.2 What our account cannot do

`docs/gcp_aroh.md` §2 holds the list, read on 2026-11-19. In short: read or
change IAM, give a role to a service account, make a bucket, read logs, and
SSH through IAP.

On `aroh-dev-1`, `gcloud` runs as `sa-aroh-dev`, which has no roles. On
2026-11-28 at 18:17 UTC, `gcloud sql instances list --project=metorite-513907`
was refused. No lane makes a GCP resource until this changes.

### 7.3 What each Aroh piece needs

| Piece | Slice | Needs | Can our account do it? |
|---|---|---|---|
| Cloud SQL with a private IP | AROH-1 | the Service Networking API, a range `10.41.0.0/16`, the peering to `aroh-vpc` | Make the instance: yes. The API and the peering: not tested. |
| The app VM | AROH-2 | a VM, a static IP, the service account `sa-aroh-app` | Yes |
| The roles of `sa-aroh-app` | AROH-2, 4, 6 | `roles/cloudsql.client`, `roles/secretmanager.secretAccessor`, `roles/aiplatform.user`, `roles/logging.logWriter`, `roles/monitoring.metricWriter` | No: an IAM grant |
| Secrets | AROH-2 | Secret Manager secrets, label `app=aroh` | Make them: yes. Read access for the VM: no (above). |
| Gemini on Vertex | AROH-4 | `roles/aiplatform.user` for the VM identity | No: an IAM grant |
| OAuth clients | AROH-5 | a consent screen and two web clients | Not tested |
| Buckets | AROH-6 | `aroh-files-test`, `aroh-backups-test` | No |
| SMTP relay | AROH-6 | the Workspace settings in §6.3 | No: a Workspace admin act |
| Logs and IAP SSH | all | `roles/logging.viewer`, `roles/iap.tunnelResourceAccessor` | No (H-446) |

### 7.4 The ask for the Google admin (Khan)

Send this text as it stands. It names each resource and each role.

```text
Please make these changes in the project `metorite-513907`.

Every resource takes the name `aroh-*`, the label `app=aroh` and the region
`asia-south1`.

1. Give the service account `sa-aroh-app@metorite-513907.iam.gserviceaccount.com`
   five roles on the project. The roles are Cloud SQL Client, Secret Manager
   Secret Accessor, Vertex AI User, Logs Writer and Monitoring Metric Writer.
   We make the account. We do not need a key for it.

2. Make two buckets in `asia-south1`: `aroh-files-test` and
   `aroh-backups-test`. Give `sa-aroh-app` Storage Object Admin on each
   bucket only, not on the project.

3. Give the account that runs `gcloud` IAP-secured Tunnel User and Logs
   Viewer (as H-446 asks).

4. Turn on the Service Networking API. Then add Private Service Access to
   `aroh-vpc` with the range `10.41.0.0/16`, or let us add it.

5. Make an OAuth consent screen and two web OAuth clients, "Aroh members"
   and "Aroh operators". Or let us make them.
```

### 7.5 Each blocker and its owner

| # | Blocker | Owner | Blocks |
|---|---|---|---|
| B1 | `gcloud` on `aroh-dev-1` signs in as `sa-aroh-dev`, which has no roles | Ishaan: sign `gcloud` in on the box with an account that can act | AROH-1, AROH-2 and every GCP resource |
| B2 | IAM grants for `sa-aroh-app` (§7.4 item 1) | Khan | AROH-2 secrets, AROH-4, AROH-6 |
| B3 | The two buckets (§7.4 item 2) | Khan | AROH-6 |
| B4 | IAP and log access (§7.4 item 3, H-446) | Khan | reading logs, IAP SSH |
| B5 | Private Service Access for Cloud SQL (§7.4 item 4) | Khan, if our account cannot add the peering | AROH-1 |
| B6 | The OAuth consent screen and clients (§7.4 item 5) | Khan, or our account after a test | AROH-5 |
| B7 | The SMTP relay and a sender address (§6.3) | Dewin's Workspace admin | AROH-6 live mail |
| B8 | The `postgres` role facts (§4.4) | the AROH-1 lane | the RLS proof |
| B9 | The domain and the Dewin repo. The go-live grant is given (D269, 2026-12-10) | Vijay | nothing now |
| B10 | A live model run over USD 0.50 | Vijay | AROH-4 measurements |

---

## 8. Point 7: the region

**Choice: Mumbai, `asia-south1`, for the app VM and Cloud SQL.**

1. **One region for both.** The gateway runs many queries for each request.
   The VM and the database in one region keep each query inside the region.
2. **The network is already there.** `aroh-vpc`, its subnets, `aroh-router`
   and `aroh-nat` are in `asia-south1` (`docs/gcp_aroh.md` §3). The range
   `10.40.16.0/20` waits for `aroh-prod`, and `10.41.0.0/16` for Cloud SQL.
3. **Near the users.** Dewin and its first customers are in India. The data of
   Aroh members then stays in India.
4. **The price.** The catalog gives one price for Cloud SQL backups in Mumbai
   and in Delhi (USD 0.096). The plan does not need Delhi.

**Note for Vijay.** The Gemini models run on the `global` location
(`docs/gcp_aroh.md` §7). Google then picks where the model processes a
request, and that place can be outside India. A regional location costs 10%
more on the catalog: Flash input is USD 1.65 against USD 1.50 per million
tokens. Choose this before go-live.

---

## 9. What this page does not prove

- No number here is from a bill. Each one is a list price from the catalog,
  times an assumed size.
- Google's pages did not state the Cloud SQL IP charge for a private-only
  instance, the PITR log charge, or the sustained use discount.
- The three tests of §4.4 wait for AROH-1.
- Nobody tested whether our account can make OAuth clients or add the
  Service Networking peering.
