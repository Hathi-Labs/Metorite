# The change record of Projects on Aroh

Task 7485. `infra/postgres` has a record of each create, change and delete of a project or a task, in the table `pm_change_log`. Metorite uses it (D288). On Aroh it is **off** until Ishaan says yes by name.

## The setting

One line in `deploy/gcp/change_record.conf`, for both Aroh stacks: `CHANGE_RECORD=off` or `CHANGE_RECORD=on`. The next release applies it. A redeploy and a boot of the box apply it too, because both run `db_init.sh`. It needs no `configure`.

| State | New entries | Old entries |
|---|---|---|
| `off`, never on before | None. The table stays empty | None |
| `on` | Each change, for one year | Stay |
| `off` after `on` | None | Stay, and go after one year |

The daily clean-up removes the old entries. It runs only where `JOB_QUEUE` is on.

⚠️ **A release that holds the step of `pm_change_log` must hold this switch too.** Without `change_record.sh`, the steps turn the record on, and no entry can go for 365 days. Main held the steps before the switch. So check each commit before its release, a narrow release branch too:

```bash
git ls-tree <sha> deploy/gcp/change_record.sh deploy/gcp/change_record.conf   # two lines, or no release
```

## How it works

`db_init.sh` runs the database steps of a release. `change_record.sh` works before and after them.

1. **Before the steps, when off.** It makes the empty table, with one trigger that drops each new row. This trigger is the stop, `aroh_change_record_stop`. The old version serves members during the steps, so the stop must come first.
2. **After the steps, when off.** It also turns off the triggers that fill the table. Then their code does not run on a save.
3. **After the steps, when on.** It turns those triggers on, and then it removes the stop.
4. **The check.** It reads the state back. When off, it also asks each company for an entry that must not be there, and it reads no text. Where the record was never on, that is any entry. Where it was on before, that is an entry that came during the steps. If the state is wrong, the script tries one more time.

What stops, and what goes on:

| Case | A release (`AROH_DEPLOY_PHASE=build`) | A boot or a redeploy (`all`) |
|---|---|---|
| The word is `off`, and the stop or the triggers are not right after two tries | Stops, and the old version serves on | Stops. See below |
| The word is missing, empty, unknown or there two times, or the script cannot read the text of the table | Stops before any step | Stops before any step, also when the record is off |
| The record is off, but there is an entry that must not be there, or the check has no answer | Stops, and the old version serves on | Writes `AROH-CHANGE-RECORD state=alarm` in the log and goes on |

A redeploy of a NEW commit is in the right column too. When the word is `on` and the state is not right, both stop.

When a boot or a redeploy stops (read in the scripts, not tried on a box):

- **The commit was live before:** the boot starts the units before this script runs. So the services can serve, also while the state is not proven. Do not think that the site is closed.
- **The commit is new:** its folder has no build yet, so the site can stay down. Redeploy the last live sha.

`release.sh` gives the phase. With no phase, the script acts as in a release.

The release log shows one line: `change record: off. Stop present, triggers on 0, triggers off 45, old entries no`.

## Turn it on

⚠️ From then on, nobody can remove an entry for 365 days. Only the delete of the whole company removes it.

1. Get the yes of Ishaan by name.
2. Note the version of this "on". After a later "off", no version with "on" may be a rollback target. Write this in the release plan now.
3. Check that the privacy page tells it, and that task 7486 has its decision.
4. Change the line, and the agreed word in `tests/unit/test_aroh_change_record.py`, in one pull request.
5. Look on the box that `JOB_QUEUE` is on. Else no entry goes after one year.
6. Release. Read the line in the release log.
7. Only then think about the page "Deleted work" (`PROJECTS_DELETED_LOOKUP_ORGS`). While the record is off, it would show an empty list, and that is false.

The record starts at that release. It holds nothing of the time before. The release also leaves a mark in the database, as the comment of the function `aroh_change_record_stop`. The mark says that the record was on.

## Before the first `off` after an `on`

The script then counts each entry of before a run as an old one. So first change it: keep the last entry number of the `off` in the mark, and use that number from then on. Without this, an entry that comes between two runs stays unseen.

## When a release stops here

| Line | What to do |
|---|---|
| `the value in ... is not on and not off` | Repair the line. No step ran |
| `the table pm_change_log is not in infra/postgres exactly once` | The text of the step changed. Repair `change_record.sh`. No step ran |
| `it is not off, after two tries` or `it is not on, after two tries` | Run the release again. A lock can be busy. The stop holds |
| `there is an entry that must not be there` | Do not remove an entry. Tell Ishaan. Where the record was never on, each release stops until a person decides, as below. Where it was on before, the line shows one time only: the next run takes the entry as an old one |
| `no trigger fills the table` | The steps changed the record. Repair `change_record.sh` |
| `the database does not answer` or `gave no answer` | Look at the error above the line. Run the release again |

## An entry that must not be there

The stop is back and the triggers are off when this line shows, so no more entries come. The entries stay.

⚠️ **On aroh.si, stop here.** Tell Ishaan, and find out where the entry came from. The line below needs the yes of Ishaan by name. It is a write on the live database, so `ops_sql.sh` cannot run it, because that script only reads. Agree on the way with Ishaan too.

To let the next run pass, a person sets the mark by hand. Then the entries of now count as old ones.

```sql
COMMENT ON FUNCTION public.aroh_change_record_stop() IS 'The change record was on';
```

- **On a test system** that ran the steps before this switch: the owner of the table runs the line, and then the release again.
- **A boot or a redeploy** goes on, so nobody gets a message. After each one, a person reads the boot output for `AROH-CHANGE-RECORD state=alarm`. Where the record was never on, the line comes each time. Where it was on before, it comes ONE time only, and no release stops for that entry later.
- **What it does not show:** with the mark, an entry that came BETWEEN two releases counts as an old one.

## The way back

- **A rollback** changes the folder of the release and runs no database step. So the state stays as it is, but only until the next boot or redeploy. Then the word of the OLD version applies.
- ⚠️ **Do not roll back from a version with `off` to a version with `on`.** The next boot turns the record on again. Make a new release with `off`.
- **The stop makes a fault.** ⚠️ The line below is an act on the live database, so it needs the yes of Ishaan by name. `ops_sql.sh` cannot run it. The owner of the table runs it. The triggers of point 2 stay off, so no entry comes. The next release puts the stop back.

```sql
DROP TRIGGER aroh_change_record_stop ON pm_change_log;
```

Fences: `tests/unit/test_aroh_change_record.py` and `tests/unit/test_aroh_change_record_r8.py`.
