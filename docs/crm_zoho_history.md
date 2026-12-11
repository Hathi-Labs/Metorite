# The read of the Zoho history of the CRM

<!-- ste-tier: strict -->

**What it does.** An organization that moved from Zoho has its deals, and not
the stages that each deal passed. Zoho still holds them. This command reads
them, for one organization. It also links each converted lead to its deal.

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
2. Make sure that the organization is not a Zoho mirror. The command stops when
   it is one.
3. Sign in to the box as `acb`. Go to `/opt/acb/app`.

The order of the work is:

1. The plan and the dry run (section 2).
2. The backup (section 3).
3. This command with `--apply` (section 4).
4. The journey backfill again (`docs/crm_journey_backfill.md`). It gives each
   deal its date from the history.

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
| `Deals that stayed in one stage` | They have no move, so they get no row. |
| `Moves to write` | The moves that the apply writes. |
| `Moves after the first move in this CRM` | The log of this CRM is the truth from there. |
| `Moves beside a stage id that has no name` | The command does not guess, so it leaves them out. |
| `Converted leads that this CRM does not hold` | The import did not bring them. Their deal gets no link. |
| `Links` | The links that the apply writes. |
| `Stage that this CRM does not have` | An old name. The move keeps it. |

**Stop before the apply when one of these is true**, and give the report to a
developer:

- Most deals have a history that the command cannot read.
- Most deals have a history that ends on another stage.
- `Moves to write` is 0.

No one tested the command on a live Zoho account before its first dry run. So
these lines are the check of the format.

## 3. Make a backup

Use a user with `sudo`:

    sudo systemctl start acb-backup.service
    systemctl show acb-backup.service -p Result -p ExecMainStatus

Go on only when the second one shows `Result=success` and `ExecMainStatus=0`.

## 4. Apply

Use the same command, with a record file. The undo of the links needs that file,
so keep it. It holds ids only.

    .venv/bin/python scripts/crm_zoho_history.py --org <organization id> \
        --server-account --apply --record /home/acb/crm_zoho_links.jsonl

People can work in the CRM during the run. Write the counts on the task.

Then run the journey backfill (`docs/crm_journey_backfill.md` sections 2 and 3).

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
| 3 | `Zoho did not answer` | Wait one minute. Run the command that the line shows. |

Each line that names `--after` shows where to go on. Add that option to the same
command. `--only links` does only the leads. `--only history` does only the deals.

## 5. Undo

If the journey backfill ran after this command, undo it first
(`docs/crm_journey_backfill.md` section 4). Its dates come from these moves.

    .venv/bin/python scripts/crm_zoho_history.py --org <organization id> \
        --undo --record /home/acb/crm_zoho_links.jsonl

This counts. Add `--apply` to make the change. It removes each move that came
from Zoho. It empties each link of the record file that still has the same
value. It calls nobody. Without `--record`, the links stay.

Then run the journey backfill again, so each other record has its row.
