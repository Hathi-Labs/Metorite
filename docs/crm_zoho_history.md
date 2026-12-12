# The read of the Zoho history of the CRM

<!-- ste-tier: strict -->

**What it does.** An organization that moved from Zoho has its deals, and not
the stages that each deal passed. Zoho still holds them. This command reads
them, for one organization. It also gives each deal the day that it came in, and
it links each converted lead to its deal.

**Who runs it:** the owner, or an agent after the owner says "Run the Zoho
history read for the organization, after the dry run". It calls the live Zoho
account, and a run with `--apply` writes a live organization.

**What owns it:** `project-docs/specs/crm_complete.md` §4, slice 1b (task
5884). The code is `scripts/crm_zoho_history.py`.

**It is safe for the records.** It only reads Zoho. It makes no lead and no
deal, and it removes none. It sends no mail, and it starts no workflow. Do not
use the button "Connect Zoho" for this work, because that button empties the
CRM.

## 1. Before you start

1. Make sure that the Zoho account is open. It must stay open until the end.
2. Make sure that `CRM_JOURNEY_LOG_ORGS` lists the organization
   (`docs/flag_reload.md`). The command stops when it does not.
3. Make sure that the organization is not a Zoho mirror. The command stops when
   it is one. For a mirror, use section 6.
4. Sign in to the box as `acb`. Go to `/opt/acb/app`.

The order of the work is:

1. The plan and the dry run (section 2).
2. The backup (section 3).
3. This command with `--apply` (section 4).
4. The journey backfill (`docs/crm_journey_backfill.md`). It gives each lead,
   and each deal that this CRM made, its date. It does not date a Zoho deal.

To find the id of the organization:

    .venv/bin/python scripts/crm_journey_backfill.py --list

### 1.1 The Zoho sign-in

An organization that left Zoho usually has no Zoho connection. Then the command
stops and asks for `--server-account`. That option uses the Zoho account in the
settings of the server, the account that the import used.

**Use `--server-account` only for the organization whose records came from that
account.** The command stops when the account holds none of the first deals. It
never prints a token, and it stores none.

## 2. The plan and the dry run

    .venv/bin/python scripts/crm_zoho_history.py --org <organization id> --plan
    .venv/bin/python scripts/crm_zoho_history.py --org <organization id> --server-account

The first command calls nobody. It prints how many calls to Zoho a run needs,
which is about one for each deal. The second command is the dry run. It reads
Zoho, and it changes nothing. It prints these counts:

| Line | What it tells |
|---|---|
| `Organization` | The name. Make sure that it is the correct one. |
| `Deals read from Zoho` | The deals whose history the command read. |
| `Deals with a history that the command cannot read` | A stage or a time is missing. The command skips the deal. |
| `Deals whose history ends on another stage` | The history and the deal do not agree in Zoho. The command skips the deal. |
| `Deals that Zoho did not answer for` | Run the same command again, without `--after`. |
| `Deals that stayed in one stage` | They have no move. They get their entry row. |
| `Entry rows to write` | One for each deal: its first stage, and the day of it. |
| `Moves to write` | The moves that the apply writes. |
| `Moves in Zoho after the CRM took over` | A move after the switch, or after the import. The log of this CRM is the truth from there. |
| `Deals whose history ends on another stage than this CRM shows` | Nobody moved the deal here, and the last stage is not the same. |
| `Moves beside a stage id that has no name` | The command does not guess, so it leaves them out. |
| `Converted leads that this CRM does not hold` | The import did not bring them. Their deal gets no link. |
| `Converted leads with another link here` | The lead or the deal names another record. The command keeps that link. |
| `Links` | The links that the apply writes. |
| `Stage that this CRM does not have` | An old name. The move keeps it. |

**Stop before the apply when one of these is true**, and give the report to a
developer:

- Most deals have a history that the command cannot read.
- Most deals have a history that ends on another stage.
- `Moves to write` is 0.
- Most deals end on another stage than this CRM shows.

⚠️ **A linked lead leaves the list of open leads.** Its page shows its deal. A
form that the same person sends no longer goes to that lead. Tell the sales team
before the apply.

No one tested the command on a live Zoho account before its first dry run. So
these lines are the check of the format.

## 3. Make a backup

Use a user with `sudo`:

    sudo systemctl start acb-backup.service
    systemctl show acb-backup.service -p Result -p ExecMainStatus

Go on only when the second one shows `Result=success` and `ExecMainStatus=0`.

## 4. Apply

Use the same command, with a record file. The undo of the links needs that file,
so keep it. It holds ids only, and only the user who runs the command can read it.

    .venv/bin/python scripts/crm_zoho_history.py --org <organization id> \
        --server-account --apply --record /home/acb/crm_zoho_links.jsonl

People can work in the CRM during the run. Write the counts on the task.

When the command asks you to run it again, do that first. Then run the journey
backfill (`docs/crm_journey_backfill.md` sections 2 and 3).

### 4.1 When it stops

What the command wrote before it stopped is good, and it stays. A second run
writes no row twice. To see the exit code, run `echo $?` at once.

| Exit code | Meaning | What to do |
|---|---|---|
| 0 | It is done. | Nothing. |
| 1 | `stopped by a fault`. The database or the file did not answer. | Wait one minute. Run the command that the line shows. |
| 2 | `stopped`, with the reason. | Correct it. The command wrote nothing after that point. |
| 3 | `Zoho is at its rate limit` | Wait until the next day. Run the command that the line shows. |
| 3 | `the run is at its limit of calls` | The limit is 1,000. Run the command that the line shows, or add `--max-calls 2000`. |
| 3 | `Zoho refused the sign-in`, or `may not read this data` | The account is closed, or its rights are too small. Stop. |
| 3 | `Zoho did not answer for 3 deals` | The run ended, and these deals are missing. Run the same command again, without `--after`. |
| 3 | `stopped, because Zoho did not answer` | Zoho failed or refused three deals in a row. A sign-in that ends in the middle of a run (an HTTP 401) shows this line too. Wait one minute. Run the command that the line shows. After three stops, give the line to a developer. |

Each line that names `--after` shows where to go on. Add that option to the same
command. `--only links` does only the leads. `--only history` does only the deals.

## 5. Undo

    .venv/bin/python scripts/crm_zoho_history.py --org <organization id> \
        --undo --record /home/acb/crm_zoho_links.jsonl

This counts. Add `--apply` to make the change. It removes each entry row and each
move that came from Zoho. It empties each link of the record file that still has the same
value. It calls nobody. Without `--record`, the links stay.

## 6. An organization that keeps Zoho (a mirror)

**What it does.** The sync sees each change of a stage, and it knows only about
when. This command reads the true times from Zoho. One run reads 200 deals, and
the next run goes on. The owner starts each run. No timer does.

**What it costs.** One run makes about 204 calls to the Zoho account of the
customer. A run stops at one day of the read budget of the sync. It also stops
when the account has few calls left. A dry run costs the same.

1. Ask the customer for a yes. Write it on the task.
2. Put the id of the organization in `CRM_MIRROR_JOURNEY_ORGS`, and wait until
   the next sync ends (`docs/flag_reload.md`).
3. Put the same id in `CRM_MIRROR_HISTORY_ORGS`. `*` does not count there.
4. Count the calls. This calls nobody:

       .venv/bin/python scripts/crm_zoho_history.py --org <organization id> --mirror --plan

5. Do the dry run. Read the stop rules of section 2:

       .venv/bin/python scripts/crm_zoho_history.py --org <organization id> --mirror

6. Make the backup of section 3.
7. Apply. Start the same command again until it says `Each deal was read`:

       .venv/bin/python scripts/crm_zoho_history.py --org <organization id> --mirror --apply

8. Take the id out of `CRM_MIRROR_HISTORY_ORGS`.

| Line | What it tells |
|---|---|
| `Moves that the sync saw until now` | The moves with a time that is near. |
| `Moves of the sync that the history takes the place of` | One move is one row, so they go when the recorded ones come. |
| `Deals that changed here during the read, skipped` | The sync has the deal. Read it again with `--restart`. |
| `Deals whose history ends on another stage than this CRM shows` | The sync has not seen the last move. Read it again with `--restart`. |
| `Deals whose history has fewer moves than the sync saw, skipped` | Zoho does not give the whole history. The deal keeps its moves. |
| `Deals that the next run reads` | What is left. |

`--restart` starts again at the first deal. It writes no move twice, but it
spends the calls again. The exit codes are the ones of section 4.1. Exit code 2
with `The read budget of this day is spent` means: wait 24 hours.

No screen shows the moves yet. To count them, use step 4.

**Undo.** This takes back each row that came from the history. It calls nobody:

    .venv/bin/python scripts/crm_zoho_history.py --org <organization id> --mirror --undo --apply

⚠️ The moves of the sync that the history took the place of do not come back. A
new read brings their recorded form.
