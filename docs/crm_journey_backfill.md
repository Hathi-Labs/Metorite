# The journey backfill of the CRM

<!-- ste-tier: strict -->

**What it does.** The funnel needs the day on which each lead and each deal came
in. The CRM records that day only since the journey log is on. This command
gives the older records their entry row, for one organization.

**Who runs it:** the owner, or an agent after the owner says "Run the journey
backfill for the organization". A run with `--apply` writes a live organization.

**What owns it:** `project-docs/specs/crm_complete.md` §7, slice 4a-b (task
6058). The code is `scripts/crm_journey_backfill.py`.

## 1. Before you start

1. Make sure that `CRM_JOURNEY_LOG_ORGS` lists the organization
   (`docs/flag_reload.md`). The command stops when it does not.
2. Make sure that the organization is not a Zoho mirror. The command stops when
   it is one.
3. Sign in to the box as `acb`. Go to `/opt/acb/app`.

**This command gives no row to a deal from Zoho.** This is normal. The entry of
such a deal comes from the read of its Zoho history, which is a command
of its own (`docs/crm_zoho_history.md`). Run that command first.

### 1.1 Make a backup

Do this before the apply. A dry run needs no backup. Use a user with `sudo`:

    sudo systemctl start acb-backup.service
    systemctl show acb-backup.service -p Result -p ExecMainStatus

The first command waits until the backup ends, at most 30 minutes. Go on only
when the second one shows `Result=success` and `ExecMainStatus=0`.

Do not run `scripts/backup_db.sh` by hand. Without the settings of the service,
it can make a backup of an empty database and still pass.

You do not need the backup to undo this command (section 4). It is for a
fault that nobody expects.

### 1.2 Find the id of the organization

    .venv/bin/python scripts/crm_journey_backfill.py --list

Each line shows the id, the name and the short name. The id is the long value at
the start of the line. Copy it. The dry run prints the name again, so you can
see that the id is the correct one.

## 2. The dry run

    .venv/bin/python scripts/crm_journey_backfill.py --org <organization id>

It changes nothing. It prints these counts:

| Line | What it tells |
|---|---|
| `Organization` | The name. Make sure that it is the correct one. |
| `Entry rows to write` | The total, and then one line for each pipeline and stage. |
| `Records with no date` | The records that get no row, and the reason. |
| `Date from` | Where the dates come from. |
| `The busiest day` | The day with the most rows, in the time zone of the funnel. |
| `Records with no recorded move` | The leads and deals that the funnel estimates. |
| `Zoho history moves` | The moves from Zoho that the run marks. |

**Look at the busiest day.** If it is the day of the import, stop. Do not apply.
Give the report to a developer.

**Look at the records with no date.** If almost every imported lead has no date,
stop. The import did not keep the Zoho field `Created_Time`.

## 3. Apply

    .venv/bin/python scripts/crm_journey_backfill.py --org <organization id> --apply

It writes 200 records in one step, and it waits 0.2 seconds after each step. It
prints a line after each 10 steps.
People can work in the CRM during the run. It sends no mail, and it starts no
workflow. It changes no lead and no deal.

Write the counts on the task.

### 3.1 When it stops

The command prints one line that starts with `crm_journey_backfill: stopped`. To
see the exit code, run `echo $?` at once.

| Exit code | Meaning | What to do |
|---|---|---|
| 0 | It is done. | Nothing. |
| 1 | `stopped by a database fault`. The line names the kind of fault. `OperationalError` or `DBAPIError` is often a lock: a person did a large act at the same time. `ConnectionRefusedError` means that the database does not answer. | Wait one minute. Run the same command again. After three stops, give the line to a developer. |
| 2 | `stopped. CRM_JOURNEY_LOG_ORGS does not list this organization` | Turn the flag on, then run again. |
| 2 | `stopped. The CRM of this organization is a Zoho mirror` | Do not run it on this organization. |
| 2 | `stopped. No organization has this id` | Use `--list` to find the id. |
| 2 | `--org must be a UUID`, or a line of help | Correct the command. |

A stop in the middle of an apply adds `It wrote 400 entry rows, and it keeps
them`. Those rows are good. A second run writes the rest, and no row twice.

## 4. Undo

The first command counts the rows. The second command removes them.

    .venv/bin/python scripts/crm_journey_backfill.py --org <organization id> --undo
    .venv/bin/python scripts/crm_journey_backfill.py --org <organization id> --undo --apply

The undo removes each entry row that this command wrote, of each run. It keeps
each move and each entry of a person or a form. It works with the flag off too.

⚠️ **The undo does not take the mark off the Zoho history moves.** The mark is
the origin, the pipeline and the stage ids of a move. It changes no date and no
stage name. The pipeline in the mark is the one of the deal on the day of the
run. So an old move of a deal that changed its pipeline counts in the new one.

## 5. Where a date comes from

| Record | Date |
|---|---|
| Made in Metorite, by a person or by a form | The day that it was made |
| A lead from Zoho | `Created_Time` of Zoho |
| A deal from Zoho | No row here. The read of the Zoho history writes it, in the first stage. |
| Each other record | No date, so no row |

The day of an import is never a date. These records have no date:

- A lead from Zoho with a `Created_Time` that is not there, has no time zone, or
  is in the future.
- A deal from Zoho with no entry from the Zoho history.
- A record of a file import with no id of its source.

The row holds the stage of the record on the day of the run. The row itself
carries no estimate. The funnel makes the estimate, and it shows the word
"estimated".
