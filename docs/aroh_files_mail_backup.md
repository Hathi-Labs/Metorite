# Aroh: files, mail, backup and restore

<!-- ste-tier: strict -->

**Status:** the code is built and its settings are off (AROH-6, task 4243). On
2026-11-30 the restore drill (§3) passed. The same day, the Cloud Storage calls
passed with the token of a person (§1.4). **No request of a VM identity has
succeeded yet.** Nobody sent mail through the relay.

**What this page owns:** the settings of AROH-6 and the restore drill of the
Aroh database. `docs/gcp_aroh.md` owns the facts of the Google Cloud project.
`docs/aroh_gcp_plan.md` owns the choices and their reasons.

**Who runs it:** a person or an agent of the Aroh deployment. Metorite uses
none of these settings.

---

## 1. Files on Cloud Storage

The object store has two backends. `s3` is the default, and Metorite uses it.
`gcs` is Google Cloud Storage with the identity of the VM. The backend stores
no key.

### 1.1 Settings

Put these in the environment of the app services.

| Setting | Value |
|---|---|
| `OBJECT_STORE_ENABLED` | `true` |
| `OBJECT_STORE_BACKEND` | `gcs` |
| `OBJECT_STORE_BUCKET` | `aroh-files-test` |

With `gcs`, the store reads no other `OBJECT_STORE_*` setting except the size
cap. A value of `OBJECT_STORE_BACKEND` that is not `s3` or `gcs` turns the
store off.

### 1.2 What Google must give first

1. The bucket `aroh-files-test` in `asia-south1`, with the label `app=aroh`.
   It exists since 2026-11-30.
2. The service account of the app VM, attached to the VM.
3. The role Storage Object Admin for that account, on the bucket only. This is
   still missing.

Our account cannot give a role. `docs/aroh_gcp_plan.md` §7.4 holds the text of
the ask.

The bucket came from this command. It has uniform access, no public access and
a soft delete of 7 days.

```bash
gcloud storage buckets create gs://aroh-files-test --project=metorite-513907 \
  --location=asia-south1 --uniform-bucket-level-access \
  --public-access-prevention --labels=app=aroh,env=test
```

### 1.3 The live check

The tests use a fake of Google. They do not prove that Google accepts a
request. Run this check once on the VM, after the bucket exists.

Save the script as `/tmp/aroh-store-check/check.py` on the VM. Run it with the
Python of the app, from the app folder.

```python
import asyncio, uuid
from acb_common import object_store as store

ORG = str(uuid.uuid4())

async def main() -> None:
    small = await store.put_bytes("tasks", b"aroh", organization_id=ORG)
    assert await store.get_bytes(small.key, organization_id=ORG) == b"aroh"
    assert (await store.head(small.key, organization_id=ORG)).size == 4
    await store.delete(small.key, organization_id=ORG)
    assert await store.head(small.key, organization_id=ORG) is None
    big = "/tmp/aroh-store-check/big.bin"
    with open(big, "wb") as fh:
        fh.write(b"x" * (20 * 1024 * 1024))
    put = await store.put_file("tasks", big, organization_id=ORG)
    assert (await store.head(put.key, organization_id=ORG)).size == put.size
    await store.delete(put.key, organization_id=ORG)
    print("PASS")

asyncio.run(main())
```

The file of 20 MB goes up in parts. Post the result on the task.

### 1.4 The result of 2026-11-30

A longer script than §1.3 ran from `aroh-dev-1` against
`gs://aroh-files-test`, on `main` at `dc600570c`. It also reads a range, reads a
missing object, deletes twice, and compares the large file byte for byte. The
script is not in the repo. It had two runs.

| Identity | Result |
|---|---|
| The VM identity, `sa-aroh-dev`, which has no role | `AccessDenied` on put. The code got a token, and Google refused the account. |
| The token of the `gcloud` user, given to the seam in memory | All steps passed: put, get, head, ranged read, delete, a missing object, and a 20 MiB upload in parts with an equal read back. |

**Not proven:** a request of the VM identity that Google allows. Run §1.3 on
the app VM after the role exists.

---

## 2. Mail through the Google Workspace relay

Resend is the default, and Metorite uses it. The SMTP transport knows the
sender by the IP address of the VM. So it takes no password.

### 2.1 Settings

Put these in the environment of the control plane
(`workbench.env.local`).

| Setting | Value |
|---|---|
| `MAIL_TRANSPORT` | `smtp` |
| `MAIL_SMTP_HOST` | `smtp-relay.gmail.com` |
| `MAIL_SMTP_PORT` | `587`, the default |
| `EMAIL_OTP_FROM` | an address of the Workspace domain. SMTP needs this setting. |
| `MAIL_SMTP_HELO_NAME` | optional. The default is the domain of the sender. |

These settings choose the transport only. `EMAIL_OTP_ENABLED` and
`MEMBER_INVITE_EMAIL_ENABLED` still turn each mail on. Both stay `false` until
Vijay says yes.

A value of `MAIL_TRANSPORT` that is not `resend` or `smtp` sends no mail.

### 2.2 What the Workspace admin must set

`docs/aroh_gcp_plan.md` §6.3 holds the four settings. The VM needs a static
external IP, because the relay allows that IP only.

### 2.3 TLS

The transport requires TLS for each host that is not a loopback address. Port
465 uses TLS from the start. Each other port uses `STARTTLS`.

⚠️ Never send a test to a real person. Send a test only to an address that
Ishaan names, after Vijay says yes.

---

## 3. Backup and restore of the database

Cloud SQL backups and point-in-time recovery (PITR) replace
`scripts/backup_db.sh` and the off-box scripts on Aroh. Aroh does not run
those scripts for the database.

**State on 2026-11-30:** the drill passed (§3.7).

**The route is Private Service Connect (PSC).** `aroh-sql-test` has no IP of its
own. An endpoint `aroh-sql-test-psc` at `10.41.0.10`, in the subnet `aroh-sql`,
reaches it (task 4267). A copy of the instance needs its own endpoint.

### 3.1 Before the drill

1. `gcloud sql instances list --project=metorite-513907` must succeed. On
   `aroh-dev-1`, use `/snap/bin/gcloud` when `gcloud` is not found.
2. The instance `aroh-sql-test` must exist, with the ladder applied
   (task 4238, `scripts/aroh/sql_test.sh --psc`).
3. No run of task 4238 may use the instance at that time. An `r8` run holds a
   lock, so this command must print `free`. A `create` or a `ladder` run takes
   no lock. Ask on task 4238 that none runs.

   ```bash
   flock -n ~/lanes/aroh-sql-test.lock echo free || echo busy
   ```
4. Set the project and the region for the shell:

   ```bash
   P=--project=metorite-513907
   R=--region=asia-south1
   ```

### 3.2 Check the backups, and turn on PITR

1. Read the backup settings:

   ```bash
   gcloud sql instances describe aroh-sql-test $P \
     --format='yaml(settings.backupConfiguration)'
   ```

2. `enabled` must be `true`. If `pointInTimeRecoveryEnabled` is not `true`,
   turn PITR on. The patch can restart the instance.

   ```bash
   gcloud sql instances patch aroh-sql-test $P \
     --enable-point-in-time-recovery --retained-transaction-log-days=7
   ```

3. Make one backup now, so the drill has a recent base:

   ```bash
   gcloud sql backups create --instance=aroh-sql-test $P
   gcloud sql backups list --instance=aroh-sql-test $P --limit=3
   ```

4. The newest row must show `SUCCESSFUL`. PITR needs a backup that is older
   than the time that you restore to.

### 3.3 Run the drill

The drill makes a copy of `aroh-sql-test` as it was at one moment. It reads a
row count in both, then it deletes the copy. The copy costs money while it
exists.

1. Read the row count of the source, from `aroh-dev-1`. The password of
   `postgres` is in the secret `aroh-sql-test-postgres`. Do not print it.

   ```bash
   export PGPASSWORD="$(gcloud secrets versions access latest $P \
     --secret=aroh-sql-test-postgres)"
   psql "host=10.41.0.10 port=5432 user=postgres dbname=acb_tenant sslmode=require" \
     -Atc 'SELECT count(*) FROM schema_migrations'
   ```

   Write the number down. If the `gcloud secrets` command fails, the script
   kept the password in `~/lanes/aroh-sql-test.pgpass`. That file names the
   source address only, so the copy cannot use it as a password file. Read the
   password from it into the same variable:

   ```bash
   export PGPASSWORD="$(cut -d: -f5- < ~/lanes/aroh-sql-test.pgpass | head -1)"
   ```

   Run `unset PGPASSWORD` when you stop, also after a failed check.

2. Wait 5 minutes. Then take the restore time, in UTC:

   ```bash
   T=$(date -u -d '2 minutes ago' +%Y-%m-%dT%H:%M:%SZ)
   ```

3. Make the copy:

   ```bash
   gcloud sql instances clone aroh-sql-test aroh-sql-restore-drill $P \
     --point-in-time="$T"
   ```

   ⚠️ `gcloud` stops waiting after 10 minutes and returns an error. The clone
   still runs. Do not start it again. Read the operation until it is `DONE`.
   Its start and end times give the time of the clone.

   ```bash
   gcloud sql operations list --instance=aroh-sql-restore-drill $P \
     --format='table(operationType,status,startTime,endTime,error)'
   ```

   Wait for `DONE` before you do step 4 or a later step. The copy can show
   `RUNNABLE` before the clone ends.

4. Check that the copy has no IP of its own, and that PSC is on:

   ```bash
   gcloud sql instances describe aroh-sql-restore-drill $P \
     --format='yaml(ipAddresses,settings.ipConfiguration,pscServiceAttachmentLink,settings.userLabels)'
   ```

   `ipAddresses` must hold no `PRIMARY` and no `PRIVATE` address. `pscEnabled` must be `true`,
   and `pscServiceAttachmentLink` must have a value. If a check fails, stop,
   and delete the copy (§3.4).

5. The label `app=aroh` must be there. If it is not there, add it. Only the
   `beta` command has the label flag.

   ```bash
   gcloud beta sql instances patch aroh-sql-restore-drill $P \
     --update-labels=app=aroh,env=test
   ```

6. Make an endpoint for the copy, at `10.41.0.11`:

   ```bash
   ATTACH="$(gcloud sql instances describe aroh-sql-restore-drill $P \
     --format='value(pscServiceAttachmentLink)')"
   gcloud compute addresses create aroh-sql-restore-drill-psc $P $R \
     --subnet=aroh-sql --addresses=10.41.0.11
   gcloud compute forwarding-rules create aroh-sql-restore-drill-psc $P $R \
     --network=aroh-vpc --address=aroh-sql-restore-drill-psc \
     --target-service-attachment="$ATTACH"
   gcloud compute addresses update aroh-sql-restore-drill-psc $P $R \
     --update-labels=app=aroh,env=test
   gcloud compute forwarding-rules update aroh-sql-restore-drill-psc $P $R \
     --update-labels=app=aroh,env=test
   ```

7. Read the same row count on the copy. The user and the password are those of
   the source. The number must be equal to step 1.

   ```bash
   psql "host=10.41.0.11 port=5432 user=postgres dbname=acb_tenant sslmode=require" \
     -Atc 'SELECT count(*) FROM schema_migrations'
   unset PGPASSWORD
   ```

### 3.4 Delete the copy

⚠️ Delete only the names that hold `restore-drill`. Read the name in each
command two times. `aroh-sql-test` and `aroh-sql-test-psc` stay. The copy takes
the deletion protection of the source.

```bash
gcloud compute forwarding-rules delete aroh-sql-restore-drill-psc $P $R
gcloud compute addresses delete aroh-sql-restore-drill-psc $P $R
gcloud sql instances patch aroh-sql-restore-drill $P --no-deletion-protection
gcloud sql instances delete aroh-sql-restore-drill $P
gcloud sql instances list $P
gcloud compute forwarding-rules list $P
gcloud compute addresses list $P
unset PGPASSWORD
```

The three lists must show nothing with `restore-drill` in its name.

### 3.5 Post the evidence

Put on task 4243:

- the restore time `T`,
- the time that step 3 of §3.3 took,
- the row count of the source and of the copy,
- the output of the three lists of §3.4.

### 3.6 A real restore

A clone never changes the source. After a loss of data, make a clone at a time
before the loss. Make an endpoint for the clone, as in §3.3 step 6, with a name
and an address of its own. Check the data in the clone. Then point the app at
the clone, and restart the services. Keep the old instance until a person confirms the
data.

---

### 3.7 The result of 2026-11-30

| Step | Result |
|---|---|
| Point-in-time recovery | It was off. It is on now, with 7 days of logs. |
| Restore time | `2026-11-30T06:42:00Z` |
| Time of the clone | 12 minutes 29 seconds (06:44:09 to 06:56:38 UTC) |
| Rows of `acb_tenant.schema_migrations` | source 424, copy 424. The copy was read at 06:54:49 UTC, before the operation showed `DONE`. This drill did steps 6 and 7 too early. |
| Labels | The copy took `app=aroh,env=test` from the source, so step 5 was not needed. |
| Clean-up | The endpoint, the address and the copy are deleted. |

---

## 4. Not covered yet

- A backup of the files bucket. It has only the soft delete of 7 days.
- A logical dump outside Cloud SQL. Metorite keeps `scripts/backup_db.sh` for
  Supabase. `docs/aroh_gcp_plan.md` §3 names one change to that script, the
  flag `--no-role-passwords`. It is not made, because Aroh does not run the
  script. Make it if Aroh later takes a logical dump.
