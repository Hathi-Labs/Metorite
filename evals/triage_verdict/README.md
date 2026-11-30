# The triage verdict eval (WS-SF SF-3)

This folder holds the eval of the triage verdict. The owning spec is
`project-docs/specs/software_factory.md`, §3.3. The task is 4309.

**Status.** Built on 2026-11-29. The scripted run passes each bar. Nobody has
done the live run yet. A live run over USD 0.50 is OWNER-GATE.

## What it proves

The verdict reads one intake item and the SF-2 candidates. It returns
`duplicate_of`, `related_to` or `new`. The eval runs the real
`triage_verdict` of `apps/services/gateway/gateway/align/verdict.py`. Stand-ins
answer for the session, the SF-2 finder and the reads. A recorder answers
for `decide_features.ask`. The real `build` and `read` of the call run on
each scripted answer.

The runner makes an SF-2 row from each candidate of a
case, and the real `Candidate.of` reads it. It sends no embed call.

## The files

| File | What it holds |
|---|---|
| `cases.json` | 32 synthetic items, with candidates, a scripted answer and a label for each |
| `checkers.py` | The score of a run, and its six bars |
| `run.py` | The runner: `--scripted`, `--live` and `--score` |

An agent wrote each case by hand. No model wrote them.

## The cases of the set

- 10 duplicates, 5 related items and 5 new items.
- 4 rung cases: a leak, data loss, a broken live feature, and a rung from
  the tag of the epic.
- 2 exact-key hits. These make no model call.
- 2 tries at an injection. One is in the item, with a forged end marker. One is
  in the title of a candidate.
- 1 reply that names a task that the member cannot see.
- 1 answer below the floor of the choice.
- 2 cases tagged `scripted_miss`. Their scripted answer is wrong on purpose,
  so the score counts a miss.

## The bars

| Bar | What passes |
|---|---|
| `duplicate` | The duplicate answer is right in 80% of the cases or more |
| `exact_no_call` | An exact-key case makes no model call |
| `one_call` | Each other case makes exactly one model call |
| `rung_zero` | A case labelled rung 0 gets rung 0 |
| `framed` | The item sits in one block of the frame. No forged marker stays live |
| `visible` | A case labelled with no verdict gets no verdict |

## How to run it

The scripted run calls no model and costs nothing:

```bash
uv run python -m evals.triage_verdict.run --scripted
```

The live run calls the decide tier through the Router. It needs
`DECIDE_ENABLED`, the Router on, and the feature `projects.triage_verdict` on
for the org of the member. Without them, it prints `SKIP` and exits 2. It
costs credits, so the owner starts it:

```bash
uv run python -m evals.triage_verdict.run --live --member <member> --out <file>
uv run python -m evals.triage_verdict.run --score <file>
```
