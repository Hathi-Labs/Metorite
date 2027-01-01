# The repair of the app links of older CRM merges

<!-- ste-tier: strict -->

**What it does.** A merge of two CRM records removes one of them. Before
`CRM_MERGE_APP_LINKS_ORGS` was on, the links of the AI Studio apps stayed on the
record that went. This command points those links at the record that stayed, for
one organization.

**Who runs it:** a count is safe for everybody with access to the box.
⚠️ **Only the owner runs `--apply` on a live organization.** It writes customer
data.

**What owns it:** `project-docs/specs/ai_studio_rows/BRAIN-12.md`, "12c, the
design" (task 7257). The code is `scripts/crm_merge_links_repair.py`.

## 1. Before you start

1. Turn `CRM_MERGE_APP_LINKS_ORGS` on for the organization
   (`docs/flag_reload.md`). A count does not need it. The apply does.
2. Make sure that the organization is not a Zoho mirror. The apply stops when it
   is one.
3. Did somebody restore an app of the organization from a backup? Read section 5
   first.
4. Sign in to the box as `acb`. Go to `/opt/acb/app`.

### 1.1 Make a backup

Do this before the apply. A count needs no backup. Use a user with `sudo`:

    sudo systemctl start acb-backup.service
    systemctl show acb-backup.service -p Result -p ExecMainStatus

Go on only when the second command shows `Result=success` and
`ExecMainStatus=0`.

## 2. Count

This command counts for each organization, and it changes nothing:

    .venv/bin/python scripts/crm_merge_links_repair.py --all

It prints the id and the counts of each organization that has something to
repair. To count for one organization, give its id. `--list` shows the ids.

    .venv/bin/python scripts/crm_merge_links_repair.py --org <organization id>

| Line | What it tells |
|---|---|
| `Organization` | The name. Make sure that it is the correct one. |
| `Merges with a trace` | The merges that the CRM still knows. |
| `App records to move` | The app records that link to a record that went. |
| `App records that can never change` | Append-only records. They stay. |
| `Merges with no live record at the end` | The record that stayed is gone too, or the other one came back. They stay. |
| `Merges with more than 20,000 rows` | Too large for one transaction. They stay. |
| `App records that stay` | They have no room for the change, or a person changed them during the run. |
| `Merges that changed during the run` | A person did the Undo of the merge, erased it, or deleted the kept record. They stay. |

`--all` also counts for a Zoho mirror. The apply refuses it.

With 200,000 app records, 1,000 merges can take 10 minutes. The command prints a
line after each 50 merges.

## 3. Apply

    .venv/bin/python scripts/crm_merge_links_repair.py --org <organization id> --apply

People can work during the run. It starts no workflow, and it sends no mail. Each
change of an app record gets one line in its history, by `system:merge-repair`.
If somebody turns the flag off during the run, stop the command with Ctrl-C.

The apply can show a higher number than the count. A record of two merges in a
row moves two times.

Write the counts on the task.

### 3.1 When it ends

To see the exit code, run `echo $?` at once.

| Exit code | Meaning | What to do |
|---|---|---|
| 0 | It is done. | Nothing. |
| 1 | `Merges for the next run`. The organization was busy, the move took too long, or a person merged one of the records again. | Wait one minute. Run the same command again. |
| 1 | `Merges with more than 20,000 rows` | A new run does not help. Give the line to a developer. |
| 1 | `stopped by a fault` | Run the same command again. After three stops, give the line to a developer. |
| 2 | `stopped. CRM_MERGE_APP_LINKS_ORGS does not list this organization` | Turn the flag on, then run again. |
| 2 | `stopped. The CRM of this organization is a Zoho mirror` | Do not run it on this organization. |
| 2 | `stopped. No organization has this id` | Use `--list` to find the id. |
| 2 | `--org must be a UUID`, or a line of help | Correct the command. |

Each merge that is done stays done. A second run changes nothing that is good.

## 4. Undo

This command has no undo of its own. The Undo of a merge in the CRM works as
before, and it gives the app links back too. It works for 30 days after the
merge. After that time, the history of each app record shows the old link.

## 5. After a restore of an app

⚠️ A restore can bring back a link from before a merge. The command moves that
link again. A later Undo of that merge can then change one item too many, in a
list that names both records.

Do not run the apply when these two things are true:

1. A restore of an app came after a merge.
2. Somebody can still undo that merge.

Wait until the merge is older than 30 days. Then run the command.
