# Studio builds: Mira builds the example apps, and a reviewer scores them

**Status: ACTIVE.** Task 6522 (STU-EVAL-R5). Rounds 1 to 4 ran from a session
folder on 2026-12-08 and 12-09 (task 5554). This folder holds the same harness,
so any session can run a round again.
**Fence:** `tests/unit/test_studio_builds_eval.py` (no model, no browser).

A round has four steps:

1. **Build.** `run.sh` asks Mira for each app of `briefs.json` in the local
   Studio, in a real browser. A robot plays the member. It picks the
   Recommended option on each question card and presses Approve on each
   approval card.
2. **Capture.** `run.sh` then takes the review captures of each app.
3. **Score.** A reviewer who did not build scores each app with `RUBRIC.md`,
   and posts the round table on the task.
4. **Fix.** Each failure becomes a fix to the rules, the kit or the harness, in
   its own pull request. Then the round runs again for the failed apps only.

## 1. Spend: get the budget first

Each build calls the model on YOUR key. A round costs more than USD 0.50, so it
needs the owner's budget line first (owner rule, 2026-10-30). Never use the key
of a Metorite member or the Router eval key, because that bills the credits of
a live organization.

`run.sh` refuses a build round with no `--budget-usd`. It stops before a build
when the round has spent the budget. A watcher presses Stop in the middle of a
build when the spend reaches it. The count comes from the spend log of the
model router, `<stack>/.dev_up/model-spend.jsonl`. That log holds every call
of the stack, and not only the calls of the robot. A round does not start when
the log is not there.

⚠️ The router writes that log only on a main that holds the spend log of
`scripts/dev_up/run_model_router.py` (task 6522, the second pull request).
On an older main, `run.sh` refuses every build round.

## 2. Start the stack

Use a worktree of today's main. Install the web app first, in its own folder
(no link): `cd workbench/control_plane && npm install`.

```bash
DEV_UP_SLOT=9 DEV_MODEL_KEY_FILE=~/.metorite/secrets/llm.env \
  bash scripts/dev_up.sh --profile studio --model --files
```

- `--profile studio` turns on the Studio switches. Without them, Mira says that
  Studio is not available, and the old IDE shows.
- `--model` starts the model router with your key. The key file holds one line,
  `GEMINI_API_KEY=<key>`. Only the path of the file goes on the command line.
- `--files` starts a local object store and turns on the file upload. Without
  it, an app cannot attach a file.
- `DEV_UP_SLOT` picks the ports. Other stacks on the same machine use other
  slots. `bash scripts/dev_up.sh --env` prints the URLs.

## 3. Run a round

From the repo root:

```bash
bash evals/studio_builds/run.sh --round r5 --budget-usd <the owner's budget>
```

- `--stack <worktree>` reads the stack of another worktree. The default is
  this checkout.
- `--only "support-desk hiring"` builds only those apps. The fix loop uses it.
- `--minutes 25` is the limit for one build.
- `--captures-only` takes the captures again and builds nothing.

A build with a `done` file is skipped, so a stopped round goes on where it
stopped. Everything goes to `results/<round>/`, which git ignores:

| File | What it holds |
|---|---|
| `round.txt` | The served SHA, the start, the budget and the app URL |
| `spend.txt` | The spend of the round: USD, calls and tokens |
| `mech_check.txt` | The frozen mechanical checks of each app |
| `<slug>/log.txt` and `NN-*.png` | The build, as the robot saw it |
| `<slug>/files.json`, `check.json` | The files that Mira wrote, and the screen check |
| `<slug>/spend.json` | The spend of that one build |
| `<slug>/<round>-*.png`, `-*.txt` | The review captures (RUBRIC.md §4) |

## 4. Score the round

Give the round folder and `RUBRIC.md` to a reviewer sub-agent that did not
build (Opus). The reviewer posts the table on the task in the shape of
RUBRIC.md §5. Before a new round, reset the stack
(`bash scripts/dev_up.sh --reset`), because each build adds a package to the
organization, and the organization has limits.

## 5. The files

| File | What it does |
|---|---|
| `briefs.json` | The briefs. Each has a slug, the round it joined (`since`), the reference app to compare with (`reference`) and the text. Change no brief of an old slug, or the rounds stop comparing. `staff-records` (r6) needs an organization on `STUDIO_FIELD_SENSITIVITY_ORGS` and on `STUDIO_APP_ROLES_ORGS`. Score its fields with `marks` of `evals/trajectories/test_studio_build_trajectory.py`. |
| `run.sh` | One round: the builds, the spend, the captures and the checks |
| `build.cjs` | The robot member of one build |
| `capture.cjs` | The review captures of one app |
| `walk.cjs` | A read-only walk of one app: named steps, or `@auto` for every nav item and tab |
| `samples.cjs` | The preview rows against the samples of the manifest, and the viewer of the preview |
| `spend.py` | The spend of a time window from the router's spend log, and the budget watcher |
| `mech_check.py` | The frozen regex checks of rounds 3 and later |
| `lib.cjs` | The shared helpers of the browser scripts |
| `RUBRIC.md` | The score, the severity, the method and the old scores |

## 6. Clean up

Stop the stack when the captures are done: `bash scripts/dev_up.sh --stop`.
`--down` also removes the containers and the data.
