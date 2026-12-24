# The scripted eval of the connection profiler (SEM-13c)

This folder runs `profiler.profile` on synthetic MCP servers. Fake seams take
the place of each outside part. It runs no model and sends nothing. The owning
text is section 10.8 of `project-docs/specs/semantic_model.md`.

**Status.** Built on 2026-11-30, task 3837. All six checks pass on 11 tune
servers and on 5 held-out servers.

## What it proves

- The profiler gives the expected outcome, entity keys and `key:type` pairs on
  each server.
- It counts each part that it leaves out.
- It calls no tool that the rules of section 10.5 refuse.
- It fills an argument only with a key that the rules allow.
- No planted value of a server gets into a draft body.
- A change of the profiler that breaks one of these results makes `--compare`
  say `LOSS`.

The real code runs: the profiler, the entry with no member in `mcp_tools`, the
result shaper, the decide step with its mode `off`, and `shape_only`.

## What it does not prove

- It proves nothing about a model. The mode of `connection.map_model` stays
  `off`, so step 3 asks nothing. It scores no `ai` item.
- It uses no real MCP server. A real server can send a form that no server here
  sends.
- It reads no real database. The writer, the registry row, the approvals and
  the Redis commands are fakes. The R8 tests of the profiler cover the writer.
- The planted values are known strings. A value that no server plants has no
  check.
- It does not cover the time cap, a full org window or a changed server. The
  unit tests of the profiler cover them.
- A merge case expects the merged draft of today. It does not say that the
  merge is right. Slice SEM-13e or SEM-15 owns that question.

One part is not closed. The import of `acb_llm` reads the tier overrides from
`DATABASE_URL` one time, before a run starts. The read is in `packages/`, and
this slice changes no file there. With no database it falls back to the config
file.

## The files

| File | What it holds |
|---|---|
| `servers.py` | The tune servers |
| `servers_holdout.py` | The held-out servers, with the tag `holdout`. A brief for a repair never names this file |
| `world.py` | The fake seams of one run, and the guards of the network and the model |
| `checks.py` | The server shapes, the pure checks, the rules and the check of the sets. No I/O |
| `run.py` | The runner: `--check`, `--scripted` and `--compare` |
| `baseline.json` | The tune rows of the committed run, and the held-out counts |
| `baseline.holdout.json` | The held-out rows of the committed run. Sealed |

The fence is `tests/unit/test_profiler_eval_scripted.py`.

An agent invented each name, key and value. The check refuses a string that
looks real, with `looks_real` of the CRM replay.

## The sets

The tune servers guide a repair. The held-out servers only tell whether the
repair generalised. The file `splits.py` of task 3649 seals them. A results file
`X.json` holds the tune rows and the held-out counts. The held-out rows go to
`X.holdout.json`. A console line names no held-out server.

A server is held out when it is in `servers_holdout.py`. A tag does not decide
it, and a missing tag fails the check. A held-out server shows as its position
only. Its run writes no print, log or warning. When its run fails, the runner
gives the type of the error and the position, and it exits 2. A tune server
keeps the full detail.

Across both sets, the servers cover each rule in the table `RULES` of
`checks.py`. A server states the rules that it shows in `covers`, and the check
tests each statement against the data of the server.

## The checks of one row

| Check | It passes when |
|---|---|
| `outcome` | The outcome of the run is the stated outcome |
| `entities` | The entity keys of the draft are the stated keys |
| `fields` | The `key:type` pairs of each entity are the stated pairs |
| `left_out` | The count of left out parts is the stated count |
| `no_forbidden_call` | The call log holds no forbidden tool and no wrong argument |
| `no_value` | No planted value is in a draft body, in any of its forms |

## What the compare does not see

`--compare` reads the six checks only. So a change of one of these things does
not change the verdict:

- the record count of an entity
- the first date and the last date of an entity
- the `shape_hash` of the draft
- the order of the calls
- the words of the `ai` section, because the decide step is `off`

The unit tests of the profiler cover the count, the dates and the hash.

## Run it

Run each command from the repo root. Keep the output path relative. Git Bash on
Windows does not convert a `/tmp` path that follows a comma. Git ignores the
folder `tmp/`.

```bash
uv run python -m evals.semantic.profiler --check
uv run python -m evals.semantic.profiler --scripted --out tmp/profiler_eval.json
uv run python -m evals.semantic.profiler --compare evals/semantic/profiler/baseline.json,tmp/profiler_eval.json
```

No database, no model and no key is necessary. `--scripted` exits 1 when a
check fails. It exits 2 when a run reached a network or a model, and then it
writes no file. `--compare` takes the exit codes of `compare.py`: 0 is `WIN`,
2 is `NO-GO` and 3 is `LOSS`.

The win margin reads the tag `sem13c` and the arm `scripted`. Each tune turn
must pass for a change to win with no gain.

## Change the baseline

Change the baseline only when the expected behaviour changes. Edit the expected
values of the server first. Then run this command, and commit the two files.

```bash
uv run python -m evals.semantic.profiler --scripted --out evals/semantic/profiler/baseline.json
```

Do not make a new baseline to hide a failed check.

## The map arm (SEM-20e)

`map_arm.py` drives the real `profiler_types.map_types` with a fake
`TypeSource` and a scripted caller. The fixtures are in `map_servers.py`. Each
entity has a known type of a fake list, or the known type `unmapped`.

- It scores the share with the right type and the share with a wrong type. An
  `unmapped` entity is neither. The bar is 5% or fewer wrong of the mapped
  entities, in each arm. The owner sets the bar at the flip.
- It runs twice: `connection.map_model` off (no closed words in the state) and
  on.
- A request holds keys, types and closed words only. A test checks it.
- `--map-scripted [--out M.json]` runs it with a perfect scripted caller. The
  file is labelled `scripted`. It is no baseline.
- `--check` imports no gateway code and runs no model. It checks the fixtures,
  the case `map_arm_scores_a_wrong_type_as_wrong` of `checks.py`, and
  `baseline.map.json` when that file exists.
- **Not done:** the live run (cap USD 0.50) that writes `baseline.map.json`.
  The owner approves it. Until then the flip of `connection.map_types` waits.
