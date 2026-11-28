# Aroh: files, mail, backup and restore

<!-- ste-tier: strict -->

**Status:** the code is built and its settings are off (AROH-6, task 4243).
Nobody ran a live step of this page against Google Cloud.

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
2. The service account of the app VM, attached to the VM.
3. The role Storage Object Admin for that account, on the bucket only.

Our account cannot make a bucket or give a role. `docs/aroh_gcp_plan.md` §7.4
holds the text of the ask.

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

**State on 2026-11-28:** the drill did not run. `gcloud` on `aroh-dev-1` has no
roles, and `aroh-sql-test` does not exist.

### 3.1 Before the drill

1. `gcloud sql instances list --project=metorite-513907` must succeed.
2. The instance `aroh-sql-test` must exist, with the ladder applied
   (task 4238). Its script `scripts/aroh/sql_test.sh` arrives with pull
   request 2989. Merge that pull request first.
3. Set the project for the shell:

   ```bash
   P=--project=metorite-513907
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

1. Read the row count of the source. Use the connection of
   `scripts/aroh/sql_test.sh`, from `aroh-dev-1`:

   ```sql
   SELECT count(*) FROM schema_migrations;
   ```

   Run it in the database `acb_tenant`. Write the number down.

2. Wait 5 minutes. Then take the restore time, in UTC:

   ```bash
   T=$(date -u -d '2 minutes ago' +%Y-%m-%dT%H:%M:%SZ)
   ```

3. Make the copy, and time it:

   ```bash
   time gcloud sql instances clone aroh-sql-test aroh-sql-restore-drill $P \
     --point-in-time="$T"
   ```

4. Check that the copy has no public IP. Each address must be `PRIVATE`.

   ```bash
   gcloud sql instances describe aroh-sql-restore-drill $P \
     --format='yaml(ipAddresses,settings.userLabels)'
   ```

5. The label `app=aroh` must be there. If it is not there, add it. Only the
   `beta` command has the label flag.

   ```bash
   gcloud beta sql instances patch aroh-sql-restore-drill $P \
     --update-labels=app=aroh,env=test
   ```

6. Read the same row count on the copy, at its private address. The user and
   the password are those of the source. The number must be equal to step 1.

### 3.4 Delete the copy

⚠️ Delete only `aroh-sql-restore-drill`. Read the name in each command two
times. The copy takes the deletion protection of the source.

```bash
gcloud sql instances patch aroh-sql-restore-drill $P --no-deletion-protection
gcloud sql instances delete aroh-sql-restore-drill $P
gcloud sql instances list $P
```

The last command must show `aroh-sql-test` and not the copy.

### 3.5 Post the evidence

Put on task 4243:

- the restore time `T`,
- the time that step 3 of §3.3 took,
- the row count of the source and of the copy,
- the output of the last command of §3.4.

### 3.6 A real restore

A clone never changes the source. After a loss of data, make a clone at a time
before the loss. Check the data in the clone. Then point the app at the clone,
and restart the services. Keep the old instance until a person confirms the
data.

---

## 4. Not covered yet

- A backup of the files bucket. Check its soft-delete setting after the bucket
  exists: `gcloud storage buckets describe gs://aroh-files-test`.
- A logical dump outside Cloud SQL. Metorite keeps `scripts/backup_db.sh` for
  Supabase. `docs/aroh_gcp_plan.md` §3 names one change to that script, the
  flag `--no-role-passwords`. It is not made, because Aroh does not run the
  script. Make it if Aroh later takes a logical dump.
