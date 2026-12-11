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
3. Do the read of the Zoho history first (task 5884), if the organization came
   from Zoho. Without it, each imported deal gets no row. You can also run this
   command again after that read.
4. Find the id of the organization. It is a UUID.

## 2. The dry run

On the box, as `acb`, from `/opt/acb/app`:

    .venv/bin/python scripts/crm_journey_backfill.py --org <organization id>

It changes nothing. It prints these counts:

| Line | What it tells |
|---|---|
| `Organization` | The name. Make sure that it is the correct one. |
| `Entry rows to write` | The total, and then one line for each pipeline and stage. |
| `Records with no date` | The records that get no row, and the reason. |
| `Date from` | Where the dates come from. |
| `The busiest day` | The day with the most rows. |
| `Deals with no recorded move` | The deals that the funnel estimates. |
| `Zoho history moves` | The moves from Zoho that the run marks. |

**Look at the busiest day.** If it is the day of the import, stop. Do not apply.
Give the report to a developer.

**Look at the records with no date.** If almost every imported lead has no date,
stop. The import did not keep the Zoho field `Created_Time`.

## 3. Apply

    .venv/bin/python scripts/crm_journey_backfill.py --org <organization id> --apply

It writes 200 records in one step, and it waits 0.2 seconds after each step.
People can work in the CRM during the run. It sends no mail, and it starts no
workflow. It changes no lead and no deal.

If it stops, run the same command again. It keeps the rows that it wrote. A
second run writes no row twice.

Write the counts on the task.

## 4. Undo

The first command counts the rows. The second command removes them.

    .venv/bin/python scripts/crm_journey_backfill.py --org <organization id> --undo
    .venv/bin/python scripts/crm_journey_backfill.py --org <organization id> --undo --apply

The undo removes each entry row that this command wrote, of each run. It keeps
each move and each entry of a person or a form. It works with the flag off too.

The undo does not take the mark off the Zoho history moves. The mark changes no
date and no stage.

## 5. Where a date comes from

| Record | Date |
|---|---|
| Made in Metorite, by a person or by a form | The day that it was made |
| A lead from Zoho | `Created_Time` of Zoho |
| A deal from Zoho | Its first move in the Zoho history |
| Each other record | No date, so no row |

The day of an import is never a date. These records have no date:

- A lead from Zoho with a `Created_Time` that is not there, has no time zone, or
  is in the future.
- A deal from Zoho with no Zoho history.
- A record of a file import with no id of its source.

The row holds the stage of the record on the day of the run. The row itself
carries no estimate. The funnel makes the estimate, and it shows the word
"estimated".
