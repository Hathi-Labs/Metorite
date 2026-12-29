"""The deploy pipeline's safety properties, pinned.

Added 2026-08-26 after two merges three minutes apart put two deploys on the
same box concurrently and the run overran its usual 5.5 minutes by an order of
magnitude.

⚠️ **The properties here are each one line of YAML, and each one is easy to
remove for a plausible-sounding reason.** ``cancel-in-progress: false`` in
particular reads like a mistake — it is the opposite of what that field is
normally set to, and the next person tidying this workflow will want to flip it.
So every test states the failure it prevents, because the argument for the
setting is not visible from the setting.

These are STRUCTURAL. Whether the pipeline works is answered by running it; what
cannot be answered that way is whether a future edit quietly removed a guard,
since a pipeline with no guards passes just as green as one with them — right up
until the deploy it was supposed to catch.
"""
from __future__ import annotations

import ast
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

WORKFLOW = (
    Path(__file__).resolve().parents[2] / ".github" / "workflows" / "deploy.yml"
)


@pytest.fixture(scope="module")
def raw() -> str:
    return open(WORKFLOW, encoding="utf-8").read()


@pytest.fixture(scope="module")
def parsed(raw: str) -> dict:
    return yaml.safe_load(raw)


#: CIV-4d: deploy.yml's job `test` calls this file. It holds the tip job, the
#: 8 shards and the aggregate.
BATCH = WORKFLOW.parent / "unit-batch.yml"
_BATCH_DOC: dict = {}


def _batch() -> dict:
    if not _BATCH_DOC:
        _BATCH_DOC.update(yaml.safe_load(BATCH.read_text(encoding="utf-8")))
    return _BATCH_DOC


def _batch_job(job: str) -> dict:
    return _batch()["jobs"][job]


def _batch_on() -> dict:
    """PyYAML reads the bare key `on` as the boolean True."""
    doc = _batch()
    return doc["on"] if "on" in doc else doc[True]


def _flat(run: str) -> str:
    """A `run:` text on one line, with no backslash line breaks."""
    return " ".join(run.replace("\\\n", " ").split())


def test_the_workflow_exists_and_parses(parsed: dict) -> None:
    # Guards the guard: an unparseable workflow makes every test below vacuous,
    # and GitHub reports a broken workflow as "no runs" rather than as a failure.
    assert parsed["name"] == "deploy"
    assert "deploy" in parsed["jobs"]


def test_the_file_holds_no_control_bytes(raw: str) -> None:
    """Measured, not theoretical — this file shipped a 0x01 once.

    Building the SHA check with a ``sed`` backreference put a literal
    backslash-one through three quoting layers (Python source -> shell heredoc
    -> YAML) and wrote ``chr(1)`` into the workflow. YAML then refused the whole
    file, which GitHub surfaces as no runs queued rather than as an error — the
    same "nothing happened looks like nothing to do" failure the `paths-ignore`
    comment in this workflow already records once.
    """
    body = open(WORKFLOW, "rb").read()
    bad = [i for i, c in enumerate(body) if c < 9 or 13 < c < 32]
    assert not bad, (
        f"control byte(s) at offset(s) {bad[:5]} — the workflow will not parse, "
        "and GitHub renders an unparseable workflow as silence"
    )


# ── One deploy at a time ────────────────────────────────────────────────────

def test_deploys_are_serialised(parsed: dict) -> None:
    concurrency = parsed["jobs"]["deploy"].get("concurrency")
    assert concurrency, (
        "the deploy JOB has no `concurrency:` group. Two merges minutes apart "
        "then run two deploys against ONE box simultaneously — both executing "
        "vps_apply.sh, both racing the migration ladder and the workbench "
        "rebuild on 4GB of RAM. Measured 2026-08-26."
    )
    assert concurrency.get("group"), "the concurrency group needs a name"


def test_the_group_is_on_the_JOB_and_not_the_workflow(parsed: dict) -> None:
    """⚠️ The correction that cost a delivery outage, so it is pinned.

    A workflow-level group cancels the whole RUN when a newer one supersedes it
    while pending — including `publish-release`, which fast-forwards the
    `release` ref the box's pull path polls. Measured 2026-08-26: four
    consecutive runs cancelled with ZERO jobs started, `release` frozen at
    00fb8db0 while `main` moved four commits past it.

    The serialisation meant to protect delivery had silently stopped it, and
    "cancelled" reads like tidy supersession rather than like a fault.

    CIV-4 gives `test` a group of its own, and only that one group. The next
    section pins it. `release-commit` and `publish-release` still have none.
    """
    assert parsed.get("concurrency") is None, (
        "deploy.yml declares concurrency at WORKFLOW level. That queues — and "
        "then cancels — `release-commit`, `test` and `publish-release` too. None of them "
        "touch the box, and `publish-release` is how a box that cannot be "
        "reached inbound still learns what to converge on. Put the group on the "
        "`deploy` job."
    )
    for job in ("release-commit", "publish-release"):
        assert "concurrency" not in parsed["jobs"][job], (
            f"`{job}` must not be serialised behind a deploy — it never touches "
            "the box"
        )


def test_a_superseded_deploy_is_queued_and_never_cancelled(parsed: dict) -> None:
    """⚠️ The one that will look like a bug to whoever reads it next.

    `cancel-in-progress: true` is the usual setting and is right for a test job,
    whose result stops mattering the moment it is superseded. It is wrong here.
    Cancelling kills the SSH session mid-`vps_apply.sh` — the "killed mid-apply"
    state the deploy step's own 1800s timeout exists to prevent, leaving
    migrations half-applied on a ladder that CANNOT ROLL BACK (R6).

    A queued deploy costs minutes. A half-applied one costs a restore.
    """
    assert parsed["jobs"]["deploy"]["concurrency"].get("cancel-in-progress") is False, (
        "cancel-in-progress must be FALSE for production deploys — see this "
        "test's docstring before changing it"
    )


def test_the_deploy_job_is_bounded(parsed: dict) -> None:
    """Otherwise a wedged job holds the concurrency slot for GitHub's 6h default.

    Which is worse than the hang itself: every later deploy queues behind it, so
    one stuck run stops delivery entirely rather than just failing.
    """
    timeout = parsed["jobs"]["deploy"].get("timeout-minutes")
    assert timeout, "the deploy job needs a timeout-minutes backstop"
    assert timeout >= 105, (
        f"timeout-minutes={timeout} is BELOW the deploy step's own worst case "
        "(3 rounds x (1800s ssh + 240s verify) + backoff ~= 105 min). A "
        "backstop that fires during normal operation would kill a legitimate "
        "slow deploy mid-apply — the exact state it is meant to prevent."
    )
    assert timeout <= 180, (
        f"timeout-minutes={timeout} is so high it is not a backstop"
    )


# ── CIV-4: main runs the full suite in batches ──────────────────────────────
#
# `project-docs/specs/ci_velocity.md` §5, CIV-4. A push run of `test` joins
# ONE group, so one full suite runs at a time. GitHub keeps one running job
# and one pending job in a group. A newer pending job cancels the older one.
# So the merges that wait fold into the next run, and a folded run shows as
# a cancelled `test` job. That is the design.
#
# ⚠️ THE TRAP. If the daily release shared the push group, the next merge
# would cancel its pending `test` job. `publish-release` would then read
# `cancelled` and skip, and that day's release would be lost. So a schedule
# run or a dispatch gets a group of its own, named by its run id. It never
# queues, and nothing cancels it.
#
# A person's rerun of an old push run (attempt 2 or more) also gets a group
# of its own. In the push group, its pending job would cancel a newer
# pending batch, and that batch holds the newer merges.
#
# ⚠️ GitHub does not promise the order of pending jobs: "ordering is not
# guaranteed" (docs, `actions-group-concurrency`). So the pending job that
# survives can hold an OLDER merge than the tip. A batch job therefore tests
# the tip of main when it starts, not its own GITHUB_SHA. The release, a
# dispatch and a rerun test GITHUB_SHA, because that is what they ship or
# check again.

#: The ONE concurrency group that `test` may have, character for character.
SUITE_GROUP = (
    "${{ github.event_name == 'push' && github.run_attempt == 1 "
    "&& 'main-full-suite' || format('release-{0}', github.run_id) }}"
)

#: The step that names the tested range of a push batch.
RANGE_STEP = "Name the tested range"

#: The step that moves a push batch to the tip of main, and its condition.
TIP_STEP = "Test the tip of main"
TIP_IF = "${{ github.event_name == 'push' && github.run_attempt == 1 }}"
#: The one fetch that the tip step makes. It keeps `origin/main` equal to HEAD.
#: The step names the branch in TIP_BRANCH, and deploy.yml leaves it at main.
TIP_FETCH = "git fetch --no-tags --depth=1 origin +refs/heads/main:refs/remotes/origin/main"
TIP_FETCH_TEXT = 'git fetch --no-tags --depth=1 origin "+refs/heads/${TIP_BRANCH}:refs/remotes/origin/${TIP_BRANCH}"'
#: The state that actions/checkout leaves on a push: local `main` at origin/main.
TIP_CHECKOUT = "git checkout -q -B main refs/remotes/origin/main"
TIP_CHECKOUT_TEXT = 'git checkout -q -B "$TIP_BRANCH" "refs/remotes/origin/${TIP_BRANCH}"'


def _steps(parsed: dict, job: str) -> list[dict]:
    return parsed["jobs"][job]["steps"]


def _named_step(parsed: dict, name: str) -> dict:
    """The one step of this name in unit-batch.yml, the file that `test` calls."""
    found = [s for job in _batch()["jobs"].values() for s in job.get("steps", []) if s.get("name") == name]
    assert len(found) == 1, f"unit-batch.yml needs exactly one step named {name!r}"
    return found[0]


def _range_step(parsed: dict) -> dict:
    return _named_step(parsed, RANGE_STEP)


def _tip_step(parsed: dict) -> dict:
    return _named_step(parsed, TIP_STEP)


def test_a_push_batch_shares_one_group_and_a_release_gets_its_own(parsed: dict) -> None:
    """Only this expression. A plain `main-full-suite` loses the release."""
    concurrency = parsed["jobs"]["test"].get("concurrency")
    assert concurrency == {"group": SUITE_GROUP, "cancel-in-progress": False}, (
        "the `test` job's group must be EXACTLY the CIV-4 expression, with "
        "cancel-in-progress false. A group that a schedule or a dispatch "
        "shares with a push lets the next merge cancel the release's tests. "
        "cancel-in-progress true would kill a running batch at every merge, "
        "and then no batch would ever finish."
    )


def _gh_eval(
    expr: str, github: dict[str, object], inputs: dict[str, object] | None = None,
) -> object:
    """Evaluate a GitHub Actions expression of the shape the group uses.

    It models the GitHub rules that the group depends on:
    - `&&` and `||` return an operand, not a boolean. `&&` returns the first
      falsy operand, or the last one. `||` returns the first truthy operand,
      or the last one.
    - `==` on two strings ignores case. On other types, GitHub casts both
      sides to a number. `!=` is the opposite of `==`.
    - `!x` is true when `x` is falsy. A schedule run has no inputs, so
      `inputs.skip_tests` is null there, and `!inputs.skip_tests` is true.
    - `format()` puts each argument in its `{N}` place. `always()` is true, and
      `cancelled()` is false: the model holds a live run.
    Any other node fails the test, so a new shape cannot pass by accident.
    """
    body = expr.strip()
    assert body.startswith("${{") and body.endswith("}}"), body
    inner = body[3:-2].replace("&&", " and ").replace("||", " or ")
    inner = inner.replace("!=", "@NE@").replace("!", " not ").replace("@NE@", "!=").strip()
    return _gh_node(ast.parse(inner, mode="eval"), {"github": github, "inputs": inputs or {}})


def _gh_number(value: object) -> float:
    # GitHub casts null, false and the empty string to 0, and true to 1.
    if value is None or (isinstance(value, str) and not value.strip()):
        return 0.0
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return float("nan")


def _gh_equal(left: object, right: object) -> bool:
    if isinstance(left, str) and isinstance(right, str):
        return left.lower() == right.lower()
    return _gh_number(left) == _gh_number(right)


def _gh_bool_op(node: ast.BoolOp, ctx: dict[str, dict[str, object]]) -> object:
    # `&&` stops at the first falsy operand, `||` at the first truthy one.
    value: object = None
    for part in node.values:
        value = _gh_node(part, ctx)
        if (not value) if isinstance(node.op, ast.And) else bool(value):
            return value
    return value


def _gh_node(node: ast.AST, ctx: dict[str, dict[str, object]]) -> object:
    if isinstance(node, ast.Expression):
        return _gh_node(node.body, ctx)
    if isinstance(node, ast.BoolOp):
        return _gh_bool_op(node, ctx)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return not _gh_node(node.operand, ctx)
    if isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], (ast.Eq, ast.NotEq)):
        same = _gh_equal(_gh_node(node.left, ctx), _gh_node(node.comparators[0], ctx))
        return same if isinstance(node.ops[0], ast.Eq) else not same
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "github":
        return ctx["github"][node.attr]
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "inputs":
        return ctx["inputs"].get(node.attr)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "always" and not node.args:
        return True
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "cancelled" and not node.args:
        return False
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "format":
        template, *args = (_gh_node(a, ctx) for a in node.args)
        return str(template).format(*args)
    raise AssertionError(f"the expression uses a shape this model does not know: {ast.dump(node)}")


_RUN_ID = "41884338138"


@pytest.mark.parametrize(("event", "attempt", "group"), [
    # The first attempt of a push joins the batch.
    ("push", "1", "main-full-suite"),
    # A person's rerun of an old push run tests its old commit at once. In
    # the push group it would cancel a newer pending batch.
    ("push", "2", f"release-{_RUN_ID}"),
    ("push", "3", f"release-{_RUN_ID}"),
    # The release and a dispatch never queue behind a push.
    ("schedule", "1", f"release-{_RUN_ID}"),
    ("schedule", "2", f"release-{_RUN_ID}"),
    ("workflow_dispatch", "1", f"release-{_RUN_ID}"),
    ("workflow_dispatch", "2", f"release-{_RUN_ID}"),
])
@pytest.mark.parametrize("as_number", [False, True], ids=["attempt-string", "attempt-number"])
def test_each_trigger_and_attempt_gets_the_planned_group(
    parsed: dict, event: str, attempt: str, group: str, as_number: bool,
) -> None:
    """The context gives `run_attempt` and `run_id` as strings. `== 1` casts
    the string to a number. Both forms must give a string group, never a
    boolean, because a boolean group would put every run in one group."""
    expr = parsed["jobs"]["test"]["concurrency"]["group"]
    github = {
        "event_name": event,
        "run_attempt": int(attempt) if as_number else attempt,
        "run_id": int(_RUN_ID) if as_number else _RUN_ID,
    }
    got = _gh_eval(expr, github)
    assert isinstance(got, str) and got, f"the group evaluated to {got!r}, not a name"
    assert got == group, f"{event} attempt {attempt}: group {got!r}, want {group!r}"


@pytest.mark.parametrize(("event", "attempt"), [
    ("push", "1"), ("push", "2"), ("schedule", "1"), ("schedule", "2"),
    ("workflow_dispatch", "1"), ("workflow_dispatch", "2"),
])
def test_a_job_tests_the_tip_exactly_when_it_is_in_the_batch_group(
    parsed: dict, event: str, attempt: str,
) -> None:
    """A batch job tests the tip, so a fold cannot leave the tip untested.

    Every job outside the batch group keeps its checkout. A release checks
    out the release commit (CIV-30, test_green_pointer.py), so its gate tests
    the commit that it ships and no other.
    """
    github = {"event_name": event, "run_attempt": attempt, "run_id": _RUN_ID}
    in_batch = _gh_eval(parsed["jobs"]["test"]["concurrency"]["group"], github) == "main-full-suite"
    moves_to_tip = bool(_gh_eval(_tip_step(parsed)["if"], github))
    assert moves_to_tip == in_batch, f"{event} attempt {attempt}: tip={moves_to_tip}, batch={in_batch}"


def test_a_push_batch_tests_the_tip_and_a_release_tests_its_own_commit(parsed: dict) -> None:
    steps = _batch_job("tip")["steps"]
    names = [s.get("name") for s in steps]
    tip = _tip_step(parsed)
    assert tip.get("id") == "tip"
    assert tip.get("if") == TIP_IF
    assert TIP_IF.removeprefix("${{ ").removesuffix(" }}") in SUITE_GROUP, (
        "the tip step and the batch group must read the same condition"
    )
    # A half-moved tree must fail the job, never test in silence.
    assert "continue-on-error" not in tip
    assert TIP_FETCH_TEXT in tip["run"] and TIP_CHECKOUT_TEXT in tip["run"]
    assert tip["env"] == {"TIP_BRANCH": "${{ inputs.tip_branch }}"}
    # CIV-30: a release checks out the release commit, and a push keeps the
    # default checkout (GITHUB_SHA on local `main`), which the tip step moves.
    assert steps[0]["uses"].startswith("actions/checkout@") and steps[0].get("with") == {
        "ref": "${{ github.event_name != 'push' && inputs.release_sha || '' }}",
    }, "the checkout takes the release commit on a release, and the default on a push"
    assert names[1] == TIP_STEP, "the tip step comes straight after the checkout"
    assert names.index(TIP_STEP) < names.index(RANGE_STEP), "move the tree first, then name it"
    movers = [
        f"{job}: {s.get('name') or s.get('uses')}" for job, j in _batch()["jobs"].items() for s in j["steps"]
        if s is not tip and re.search(r"\bgit\s+(fetch|checkout|switch|reset|pull)\b", s.get("run", ""))
    ]
    assert not movers, f"only the tip step may move the tree: {movers}"
    # CIV-4d: each shard and the aggregate check out the ONE tested commit.
    for job in ("shard", "aggregate"):
        co = [s for s in _batch_job(job)["steps"] if str(s.get("uses", "")).startswith("actions/checkout@")]
        assert len(co) == 1 and co[0]["with"]["ref"] == "${{ needs.tip.outputs.tested }}", job
        assert "tip" in _batch_job(job)["needs"], job
    # The tip job runs no test. The suite is the shards' alone.
    assert not any("pytest" in s.get("run", "") for s in steps)
    assert _range_step(parsed)["env"]["TESTED_SHA"] == "${{ steps.tip.outputs.sha || github.sha }}", (
        "the range must end at the commit that the job tested"
    )


def _run_tip(parsed: dict, tmp_path: Path, fetch_ok: bool) -> tuple[str, str, list[str]]:
    """Run the tip step in bash. A shell function stands in for `git`."""
    step = _tip_step(parsed)
    log, out = tmp_path / "git.log", tmp_path / "output"
    shims = (
        "git() {\n"
        '  printf \'%s\\n\' "git $*" >> "$GIT_LOG"\n'
        '  case "$1" in\n'
        '    fetch) [ "$FETCH_OK" = 1 ] ;;\n'
        "    rev-parse) printf '%s\\n' \"$TIP\" ;;\n"
        "    *) return 0 ;;\n"
        "  esac\n"
        "}\n"
    )
    env = {
        **os.environ, "TIP_BRANCH": "main", "GIT_LOG": log.as_posix(), "FETCH_OK": "1" if fetch_ok else "0",
        "TIP": _TIP, "GITHUB_SHA": _SHA[_OWN], "GITHUB_OUTPUT": str(out),
    }
    done = subprocess.run(
        [_BASH, "--noprofile", "--norc", "-eo", "pipefail", "-c", shims + step["run"]],
        env=env, capture_output=True, text=True, timeout=120, cwd=tmp_path,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    calls = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    return out.read_text(encoding="utf-8"), done.stdout, calls


def test_the_suite_job_token_reads_and_never_writes(parsed: dict) -> None:
    """The range step reads the Actions API and the check-run annotations.

    It needs `actions: read` and `checks: read`, and no write. A job-level
    block REPLACES the workflow's `contents: read`, so the job names
    `contents: read` again for its checkout.
    """
    assert parsed["jobs"]["test"].get("permissions") == {
        "contents": "read", "actions": "read", "checks": "read",
    }
    # CIV-4d: the caller's block caps the token of each job it calls. The
    # tip job reads the Actions API. The shards and the aggregate read code.
    assert _batch_job("tip").get("permissions") == {"contents": "read", "actions": "read", "checks": "read"}
    for job in ("shard", "aggregate"):
        assert _batch_job(job).get("permissions") == {"contents": "read"}, job
    assert _batch().get("permissions") == {"contents": "read"}
    assert "secrets" not in parsed["jobs"]["test"], "the batch uses the GITHUB_TOKEN only"


def test_a_hung_batch_cannot_hold_the_group_for_six_hours(parsed: dict) -> None:
    """Without a limit, GitHub stops a job after 360 minutes.

    A hung push batch would hold `main-full-suite` that long, and every later
    merge would wait. CIV-4d (task 4065): the single job took 64 and 78 min
    on 2026-11-29, so the batch runs in 8 shards. A caller job takes no
    `timeout-minutes`, so each job of unit-batch.yml has its own. A simulated
    split gave a longest shard of 13 min, plus about 5 min of setup. 45 min
    is over twice that. A hung shard ends as `cancelled`, and the aggregate
    then fails. The three limits in a row stay under the old 120 min, so the
    release window of each slot still ships.
    """
    assert "timeout-minutes" not in parsed["jobs"]["test"], "GitHub refuses a timeout on a caller job"
    limits = {job: _batch_job(job).get("timeout-minutes") for job in ("tip", "shard", "aggregate")}
    assert all(isinstance(v, int) and v > 0 for v in limits.values()), limits
    assert limits["shard"] <= 45, "each shard has a timeout of 45 min or less (CIV-4d)"
    assert limits["tip"] <= 15 and limits["aggregate"] <= 15, limits
    assert sum(limits.values()) <= 120, limits


def test_no_other_group_in_any_workflow_can_meet_the_suite_group() -> None:
    """A group name is repository-wide, so it spans every workflow file."""
    groups: list[str] = []
    for path in sorted(WORKFLOW.parent.glob("*.yml")):
        doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        holders = [doc, *(doc.get("jobs") or {}).values()]
        for holder in holders:
            conc = holder.get("concurrency")
            if isinstance(conc, dict):
                groups.append(str(conc.get("group", "")))
            elif conc:
                groups.append(str(conc))
    assert groups.count(SUITE_GROUP) == 1, "the suite group is the `test` job's alone"
    others = [g for g in groups if g != SUITE_GROUP]
    clash = [g for g in others if "main-full-suite" in g or "release-" in g]
    assert not clash, f"these groups can meet the suite group: {clash}"


def test_the_range_step_runs_on_a_push_and_cannot_fail_the_suite(parsed: dict) -> None:
    step = _range_step(parsed)
    assert step.get("if") == "${{ github.event_name == 'push' }}", (
        "a push only. A release run tests the tip, and needs no range."
    )
    assert step.get("continue-on-error") is True, (
        "a failure of the range step must never fail `test`. On a release, "
        "`test` is the gate."
    )
    assert 0 < int(step.get("timeout-minutes", 0)) <= 5, "a hung API call must not hold the batch group"
    assert step["env"]["GH_TOKEN"] == "${{ github.token }}"
    # The jobs API names a job by its `name:`. A job of a called workflow
    # reads "<caller name> / <job name>" (CIV-4d). A rename that forgets
    # this value would find no green run, and every range would read
    # "unknown". A run from before CIV-4d has the caller's name alone.
    caller = parsed["jobs"]["test"]["name"]
    assert step["env"]["SUITE_JOB"] == f"{caller} / {_batch_job('aggregate')['name']}"
    assert step["env"]["SUITE_JOB_BEFORE"] == caller
    assert '"$SUITE_JOB" "$SUITE_JOB_BEFORE"' in step["run"]
    # GitHub runs the step under `bash -e`. A failed API call must reach the
    # summary line, so the script turns -e off.
    assert step["run"].lstrip().startswith("set +e")
    # The range step is in the tip job, and each shard needs the tip job.
    assert step in _batch_job("tip")["steps"], "the range goes first, so a red batch still names its PRs"
    assert "tip" in _batch_job("shard")["needs"]


# The range step, run for real in bash. Shell functions shadow `gh` and
# `python3`, so the step's own text runs unchanged, as in
# test_daily_release.py. `gh api <path>` prints the fixture file for <path>.

def _bash() -> str | None:
    if os.name == "nt":
        # Git's bash, not WSL's bash.exe, as in test_daily_release.py.
        git_bash = Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Git/bin/bash.exe"
        return str(git_bash) if git_bash.is_file() else None
    return shutil.which("bash")


_BASH = _bash()

_REPO = "Hathi-Labs/Metorite"
_RUNS = f"repos/{_REPO}/actions/workflows/deploy.yml/runs?branch=main&event=push&per_page=40"
_OWN, _FOLDED, _GREEN, _OLDER = 300, 299, 298, 297
_SHA = {_OWN: "c" * 40, _FOLDED: "b" * 40, _GREEN: "a" * 40, _OLDER: "9" * 40}
#: The tip of main when this run's job started. It holds this run's push.
_TIP = "e" * 40
#: What the green batch really tested: the tip at ITS start, per its notice.
_GREEN_TESTED = "d" * 40


def _job_id(run_id: int) -> int:
    return run_id * 10


def _jobs_path(run_id: int) -> str:
    return f"repos/{_REPO}/actions/runs/{run_id}/jobs?per_page=100"


def _notes_path(run_id: int) -> str:
    return f"repos/{_REPO}/check-runs/{_job_id(run_id)}/annotations?per_page=100"


def _notes(tested: str) -> list[dict]:
    # The shape GitHub gives a `::notice title=...::` line (read 2026-11-05).
    return [
        {"annotation_level": "notice", "path": ".github", "title": "", "message": '"The ubuntu-latest label moves."'},
        {"annotation_level": "notice", "path": ".github", "title": "Tested commit", "message": tested},
    ]


def _compare_path(base: str, head: str = _TIP) -> str:
    return f"repos/{_REPO}/compare/{base}...{head}"


def _runs(conclusions: dict[int, str | None]) -> dict:
    # Newest first, as the API lists them. This run is in the list too.
    return {"workflow_runs": [
        {"id": rid, "head_sha": _SHA[rid], "conclusion": c}
        for rid, c in sorted(conclusions.items(), reverse=True)
    ]}


def _jobs(run_id: int, suite_conclusion: str | None, name: str) -> dict:
    return {"jobs": [
        {"id": _job_id(run_id) + 1, "name": "Lint & type-check", "conclusion": "success"},
        {"id": _job_id(run_id), "name": name, "conclusion": suite_conclusion},
    ]}


def _compare(status: str, *subjects: str) -> dict:
    commits = [
        {"sha": f"{i:x}" * 40, "commit": {"message": f"{s}\n\nThe body text (#999)."}}
        for i, s in enumerate(subjects, start=1)
    ]
    return {"status": status, "total_commits": len(commits), "commits": commits}


def _run_range(
    parsed: dict, tmp_path: Path, fixtures: dict[str, object], clock: int = -600,
    tested: str = _TIP,
) -> tuple[str, list[str]]:
    step = _range_step(parsed)
    fix = tmp_path / "fix"
    fix.mkdir()
    for api_path, body in fixtures.items():
        (fix / re.sub(r"[^A-Za-z0-9]", "_", api_path)).write_text(json.dumps(body), encoding="utf-8")
    summary = tmp_path / "summary.md"
    # The fake `gh` uses bash builtins only. On a Windows PC each process
    # start costs seconds. `SECONDS=<clock>` sets the bash clock that the
    # step's 90 s budget reads, so a slow PC does not trip it by accident.
    # Python on Windows prints CRLF, and the Linux runner prints LF. So the
    # `python3` shim removes each CR, and keeps the exit code.
    shims = (
        f"SECONDS={clock}\n"
        "python3() {\n"
        f'  local out rc; out="$("{Path(sys.executable).as_posix()}" "$@")"; rc=$?\n'
        "  out=${out//$'\\r'/}\n"
        '  [ -z "$out" ] || printf \'%s\\n\' "$out"\n'
        "  return $rc\n"
        "}\n"
        "gh() {\n"
        '  [ "$1" = api ] || return 9\n'
        '  printf \'%s\\n\' "$2" >> "$FIX/calls"\n'
        '  local f="$FIX/${2//[!A-Za-z0-9]/_}" line\n'
        '  [ -f "$f" ] || return 1\n'
        '  while IFS= read -r line || [ -n "$line" ]; do printf \'%s\\n\' "$line"; done < "$f"\n'
        "}\n"
    )
    env = {
        **os.environ, **step["env"], "FIX": fix.as_posix(),
        "GITHUB_REPOSITORY": _REPO, "GITHUB_RUN_ID": str(_OWN),
        "GITHUB_SHA": _SHA[_OWN], "GITHUB_SERVER_URL": "https://github.com",
        "GITHUB_STEP_SUMMARY": str(summary), "TESTED_SHA": tested,
    }
    # The flags GitHub gives a `run:` step: bash --noprofile --norc -eo pipefail.
    done = subprocess.run(
        [_BASH, "--noprofile", "--norc", "-eo", "pipefail", "-c", shims + step["run"]],
        env=env, capture_output=True, text=True, timeout=300, cwd=tmp_path,
    )
    calls_file = fix / "calls"
    calls = calls_file.read_text(encoding="utf-8").split() if calls_file.exists() else []
    text = summary.read_text(encoding="utf-8") if summary.exists() else ""
    assert done.returncode == 0, done.stdout + done.stderr
    assert "### Tested range" in text, done.stdout + done.stderr
    assert f"- To: `{tested[:12]}`, the commit that this job tested." in text, text
    if tested != _SHA[_OWN]:
        assert f"This run's push was `{_SHA[_OWN][:12]}`" in text, text
    return text, calls


needs_bash = pytest.mark.skipif(_BASH is None, reason="no bash on this machine")


def _suite_job(parsed: dict) -> str:
    """The name of the aggregate job in the jobs API (CIV-4d)."""
    return _range_step(parsed)["env"]["SUITE_JOB"]


@needs_bash
def test_the_tip_step_moves_the_tree_to_the_tip_and_names_it(parsed: dict, tmp_path: Path) -> None:
    out, stdout, calls = _run_tip(parsed, tmp_path, fetch_ok=True)
    assert out.strip() == f"sha={_TIP}"
    assert f"::notice title=Tested commit::{_TIP}" in stdout
    assert calls[0] == TIP_FETCH and TIP_CHECKOUT in calls, calls


@needs_bash
def test_a_failed_fetch_tests_the_run_commit_and_says_so(parsed: dict, tmp_path: Path) -> None:
    out, stdout, calls = _run_tip(parsed, tmp_path, fetch_ok=False)
    assert out.strip() == f"sha={_SHA[_OWN]}"
    assert "::warning title=Tip of main unknown::" in stdout
    assert f"::notice title=Tested commit::{_SHA[_OWN]}" in stdout
    assert not any(c.startswith("git checkout") for c in calls), "no fetch, so the tree stays"


@needs_bash
def test_the_range_starts_at_what_the_last_green_batch_tested(parsed: dict, tmp_path: Path) -> None:
    """The green batch tested the tip at ITS start. Its notice names it."""
    name = _suite_job(parsed)
    text, calls = _run_range(parsed, tmp_path, {
        _RUNS: _runs({_OWN: None, _FOLDED: "cancelled", _GREEN: "success", _OLDER: "success"}),
        # A folded run: its suite never started.
        _jobs_path(_FOLDED): _jobs(_FOLDED, "cancelled", name),
        _jobs_path(_GREEN): _jobs(_GREEN, "success", name),
        _notes_path(_GREEN): _notes(_GREEN_TESTED),
        _compare_path(_GREEN_TESTED): _compare(
            "ahead", "Chat: one fix (#11)", "Merge pull request #12 from Hathi-Labs/x"),
    })
    assert f"- From: `{_GREEN_TESTED[:12]}`" in text, text
    assert f"actions/runs/{_GREEN}" in text
    assert "2 new commit(s)" in text
    assert "PRs: #11, #12." in text, "the subject names the PR, and the body does not"
    assert "#999" not in text
    assert _compare_path(_GREEN_TESTED) in calls, "the range ends at the tested tip"
    assert _jobs_path(_OWN) not in calls, "this run is not its own last green run"
    assert _jobs_path(_OLDER) not in calls, "the search stops at the newest green run"
    assert calls[0] == _RUNS, "push runs on main only"


@needs_bash
def test_a_green_batch_with_no_notice_starts_at_its_own_commit(parsed: dict, tmp_path: Path) -> None:
    """An older batch, or a failed notice read. Its push commit is an ancestor
    of what it tested, so the range can hold more commits, never fewer.
    It reads the JOB: a run is red when only `publish-staging` failed."""
    name = _suite_job(parsed)
    text, _ = _run_range(parsed, tmp_path, {
        _RUNS: _runs({_OWN: None, _FOLDED: "failure", _GREEN: "success"}),
        _jobs_path(_FOLDED): _jobs(_FOLDED, "success", name),
        _compare_path(_SHA[_FOLDED]): _compare("ahead", "Docs: a line (#13)"),
    })
    assert f"- From: `{_SHA[_FOLDED][:12]}`" in text, text
    assert f"actions/runs/{_FOLDED}" in text
    assert "PRs: #13." in text


@needs_bash
def test_a_green_run_from_before_the_shards_still_starts_the_range(parsed: dict, tmp_path: Path) -> None:
    """The first sharded batch reads the last green run of the single job."""
    old = _range_step(parsed)["env"]["SUITE_JOB_BEFORE"]
    text, _ = _run_range(parsed, tmp_path, {
        _RUNS: _runs({_OWN: None, _GREEN: "success"}),
        _jobs_path(_GREEN): _jobs(_GREEN, "success", old),
        _notes_path(_GREEN): _notes(_GREEN_TESTED),
        _compare_path(_GREEN_TESTED): _compare("ahead", "Fix (#16)"),
    })
    assert f"- From: `{_GREEN_TESTED[:12]}`" in text, text
    assert "PRs: #16." in text


@needs_bash
def test_a_rerun_names_its_own_commit(parsed: dict, tmp_path: Path) -> None:
    """A rerun skips the tip step, so it tests and names GITHUB_SHA."""
    name = _suite_job(parsed)
    text, _ = _run_range(parsed, tmp_path, {
        _RUNS: _runs({_OWN: None, _GREEN: "success"}),
        _jobs_path(_GREEN): _jobs(_GREEN, "success", name),
        _compare_path(_SHA[_GREEN], _SHA[_OWN]): _compare("ahead", "Fix (#15)"),
    }, tested=_SHA[_OWN])
    assert "This run's push was" not in text
    assert "PRs: #15." in text


@needs_bash
@pytest.mark.parametrize(("case", "why"), [
    ("api-down", "the Actions API gave no list of runs"),
    ("no-green-run", "no push run of this job passed in the last 40 runs"),
    ("base-newer", f"the last green batch tested `{_SHA[_GREEN][:12]}`, which is newer than this commit"),
    ("diverged", f"`{_SHA[_GREEN][:12]}` and this commit have diverged"),
    ("compare-down", "the compare API gave no answer"),
    ("slow-api", "the search for a green run took over 90 s"),
])
def test_the_range_reads_unknown_and_the_step_still_ends_clean(
    parsed: dict, tmp_path: Path, case: str, why: str,
) -> None:
    name = _suite_job(parsed)
    fixtures: dict[str, object] = {}
    if case != "api-down":
        fixtures[_RUNS] = _runs({_OWN: None, _FOLDED: "cancelled", _GREEN: "success"})
        fixtures[_jobs_path(_FOLDED)] = _jobs(_FOLDED, "cancelled", name)
        fixtures[_jobs_path(_GREEN)] = _jobs(
            _GREEN, "failure" if case == "no-green-run" else "success", name)
    if case == "base-newer":
        fixtures[_compare_path(_SHA[_GREEN])] = _compare("behind")
    if case == "diverged":
        fixtures[_compare_path(_SHA[_GREEN])] = _compare("diverged", "Other (#14)")
    # 1000 s on the bash clock: the budget is spent before the first call.
    text, calls = _run_range(parsed, tmp_path, fixtures, clock=1000 if case == "slow-api" else -600)
    assert "- From: unknown (" in text, text
    assert why in text, text
    assert "PRs:" not in text
    assert "is not an ancestor" not in text
    if case == "slow-api":
        assert not any("/jobs" in c for c in calls), "a spent budget makes no more calls"


# ── CIV-4b: the R8 gate of a release ────────────────────────────────────────
#
# `project-docs/specs/ci_velocity.md` §5, CIV-4b. The `test` job has no
# database, so each R8 suite skips there. A skip is not a pass. So a release
# also runs the R8 files in six shards, with pr-check's two Postgres
# services, and `publish-release` needs `release-gate` green, which reads them.
#
# Measured 2026-11-05: with both databases, the full suite needs 128 to 132
# min of test time on one runner, and `test` stops at 90 min. So the R8
# files get jobs of their own. CIV-9 makes them fast, and then R8 moves into
# the push batch.
#
# ⚠️ The services, the env, the two assert steps and the guard's lists are
# COPIES of pr-check.yml's. The 35 R8 suites that check for their own name
# read pr-check.yml only, so these tests stop the copies from drifting.

_ROOT = WORKFLOW.parents[2]
PR_CHECK = WORKFLOW.parent / "pr-check.yml"
R8_SUITE, R8_GATE = "r8-suite", "release-gate"
R8_RUN = "Run the R8 suites (this shard)"
R8_GUARD = "The R8 suites ran, and no fence skipped"
ASSERT_STEPS = (
    "Assert the Customer Console database is reachable",
    "Assert the tenant ladder database is reachable and has pgvector",
)
#: The one way past a release gate: a person's dispatch with `skip_tests`.
# A PLAIN dispatch with `skip_tests` is the one way past a gate. A nightly
# dispatch (CIV-13) never takes it.
SKIP_PAST = (
    "(github.event_name == 'workflow_dispatch' && inputs.skip_tests "
    "&& !inputs.nightly && needs.{job}.result == 'skipped')"
)

sys.path.insert(0, str(_ROOT / "scripts"))
import affected_tests  # noqa: E402  scripts/affected_tests.py, the --r8 rule
import ci_unit_guard  # noqa: E402  scripts/ci_unit_guard.py, the file cut


@pytest.fixture(scope="module")
def pr_check() -> dict:
    return yaml.safe_load(PR_CHECK.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def r8_gate_files() -> list[str]:
    return affected_tests.r8_gate_files()


def _job_step(doc: dict, job: str, name: str) -> dict:
    found = [s for s in doc["jobs"][job]["steps"] if s.get("name") == name]
    assert len(found) == 1, f"`{job}` needs exactly one step named {name!r}"
    return found[0]


def _guard_args(run: str) -> dict[str, list[str]]:
    """The flags of the `ci_unit_guard.py check` command, with their values."""
    words = shlex.split(run.replace("\\\n", " "))
    out: dict[str, list[str]] = {}
    flag = ""
    for word in words[words.index("check") + 1:]:
        if word.startswith("--"):
            flag = word
            out.setdefault(flag, [])
        else:
            out[flag].append(word)
    return out


def _guard_also(parsed: dict) -> list[str]:
    return _job_step(parsed, R8_SUITE, R8_RUN)["env"]["GUARD_ALSO"].split()


#: The release events, by name. A trigger that someone adds later must not
#: start six shards by accident.
R8_RELEASE = "github.event_name == 'schedule' || (github.event_name == 'workflow_dispatch' && !inputs.skip_tests)"


#: Task 6921: GitHub's backup run ends in `release-commit` when the box started
#: the slot. test_release_backup_run.py reads this part.
NOT_ENDED = "needs.release-commit.outputs.stand_down != 'true'"


def _live_if(job: dict) -> str:
    """The `if` of a job of a run that did not end in its first job."""
    assert NOT_ENDED in job["if"]
    return job["if"].replace(NOT_ENDED, "'a' == 'a'")


@pytest.mark.parametrize(("event", "inputs", "runs"), [
    ("push", {}, False),
    ("schedule", {}, True),
    ("workflow_dispatch", {"skip_tests": False}, True),
    ("workflow_dispatch", {"skip_tests": True}, False),
    # CIV-13 adds a `nightly` input. Every dispatch without skip_tests runs.
    ("workflow_dispatch", {"skip_tests": False, "nightly": True}, True),
    ("workflow_dispatch", {"skip_tests": True, "nightly": True}, False),
    # Not a release event.
    ("workflow_run", {}, False),
])
def test_the_r8_gate_runs_on_a_release_and_never_on_a_push(
    parsed: dict, event: str, inputs: dict, runs: bool,
) -> None:
    """A push batch does not run it. Six shards on every merge cost about
    120 runner-min, and CIV-9 moves R8 into the batch instead. A dispatch
    with `skip_tests` skips it, as it skips `test`."""
    github = {"event_name": event}
    for job in (R8_SUITE, R8_GATE):
        got = bool(_gh_eval(_live_if(parsed["jobs"][job]), github, inputs))
        assert got is runs, f"{job} on {event} with {inputs}: runs={got}"
    if event in ("schedule", "workflow_dispatch"):
        # On a release run, the R8 gate runs exactly when `test` runs.
        assert bool(_gh_eval(_live_if(parsed["jobs"]["test"]), github, inputs)) is runs


def test_the_r8_jobs_read_the_planned_conditions(parsed: dict) -> None:
    jobs = parsed["jobs"]
    assert jobs[R8_SUITE]["if"] == f"${{{{ {NOT_ENDED} && ({R8_RELEASE}) }}}}"
    # CIV-30: each shard checks out the release commit.
    assert jobs[R8_SUITE]["needs"] == "release-commit"
    # `!cancelled()`: a failed or skipped shard must turn the gate red, and a
    # cancelled run must not ship. Task 6915: it reads the unit shards
    # too, so one job stands between all shards and the clock.
    assert jobs[R8_GATE]["if"] == f"${{{{ !cancelled() && {NOT_ENDED} && ({R8_RELEASE}) }}}}"
    assert jobs[R8_GATE]["needs"] == ["test", R8_SUITE, "release-commit"]


def test_the_r8_jobs_join_no_group(parsed: dict) -> None:
    """A release job in a shared group can be cancelled by the next run.
    `publish-release` would then skip, and that day's release is lost."""
    for job in (R8_SUITE, R8_GATE):
        assert "concurrency" not in parsed["jobs"][job], job


def test_the_release_needs_the_r8_gate_with_the_one_way_past(parsed: dict) -> None:
    job = parsed["jobs"]["publish-release"]
    assert R8_GATE in job["needs"]
    cond = " ".join(str(job["if"]).split())
    assert f"(needs.{R8_GATE}.result == 'success' || {SKIP_PAST.format(job=R8_GATE)})" in cond, (
        "the release needs `release-gate` green, or skipped on a `skip_tests` dispatch only"
    )
    assert f"(needs.test.result == 'success' || {SKIP_PAST.format(job='test')})" in cond
    assert cond.count("inputs.skip_tests") == 2, "no other way past a gate"


def test_the_r8_shards_have_pr_checks_two_databases(parsed: dict, pr_check: dict) -> None:
    services = parsed["jobs"][R8_SUITE]["services"]
    # CIV-23: pr-check publishes to a host port Docker picks (four box runners
    # share one daemon), and a step writes the DSNs. Every other key matches.
    pr_services = {
        k: {f: v for f, v in svc.items() if f not in ("ports", "options")}
        for k, svc in pr_check["jobs"]["test"]["services"].items()
    }
    assert {
        k: {f: v for f, v in svc.items() if f not in ("ports", "options")} for k, svc in services.items()
    } == pr_services, "the R8 shards must start exactly pr-check's services"
    assert all(
        s["ports"] == [5432]
        for k, s in pr_check["jobs"]["test"]["services"].items() if k != "redis"
    ), "pr-check publishes to a host port that Docker picks"
    assert services["platform-postgres"]["image"] == "postgres:16"
    assert services["platform-postgres"]["ports"] == ["5433:5432"]  # r8-suite keeps fixed ports
    # The stock image has no pgvector, and 01_schema.sql cannot build there.
    assert services["tenant-postgres"]["image"] == "pgvector/pgvector:pg16"
    assert services["tenant-postgres"]["ports"] == ["5434:5432"]
    # CIV-9e: four workers write at once, so the data stays in memory, as in pr-check.
    for name in ("platform-postgres", "tenant-postgres"):
        for svc in (services[name], pr_check["jobs"]["test"]["services"][name]):
            assert "--tmpfs /var/lib/postgresql/data:rw" in svc["options"], name


def test_both_gates_run_the_link_suites_on_a_real_redis(parsed: dict, pr_check: dict) -> None:
    """Task 5796 (LNK-R8P). TestTheClaimOnARealRedis of
    test_connector_link_r8.py skips without LINK_R8_REDIS_URL. Both gates
    start a Redis 7 and set the variable, and the guard reads the skip reason
    "LINK_R8_REDIS_URL unset" as a disarmed gate."""
    assert pr_check["jobs"]["test"]["services"]["redis"]["image"] == "redis:7-alpine"
    assert pr_check["jobs"]["test"]["services"]["redis"]["ports"] == [6379]
    point = _job_step(pr_check, "test", "Point the tests at the service containers")
    assert point["env"]["REDIS_PORT"] == "${{ job.services.redis.ports['6379'] }}"
    assert 'echo "LINK_R8_REDIS_URL=redis://127.0.0.1:${REDIS_PORT}/0" >> "$GITHUB_ENV"' in point["run"]
    services = parsed["jobs"][R8_SUITE]["services"]
    assert services["redis"]["ports"] == ["6380:6379"]
    run = _job_step(parsed, R8_SUITE, R8_RUN)
    assert run["env"]["LINK_R8_REDIS_URL"] == "redis://127.0.0.1:6380/0"
    # Task 1856: the other Redis suites. tests/conftest.py gives each worker a store.
    assert 'echo "R8_REDIS_URL=redis://127.0.0.1:${REDIS_PORT}/1" >> "$GITHUB_ENV"' in point["run"]
    assert run["env"]["R8_REDIS_URL"] == "redis://127.0.0.1:6380/1"
    fences = json.loads((_ROOT / "tests" / "fences.json").read_text(encoding="utf-8"))
    assert "LINK_R8_REDIS_URL unset" in fences["r8"]["disarmed"]
    suite = (_ROOT / "tests" / "unit" / "test_connector_link_r8.py").read_text(encoding="utf-8")
    assert 'reason=f"{REDIS_URL_ENV} unset:' in suite, (
        "the skip reason must start with the variable, or the guard cannot see it"
    )


def test_the_r8_shards_set_the_two_variables_and_never_database_url(
    parsed: dict, pr_check: dict, raw: str,
) -> None:
    """DATABASE_URL would arm the two DB-gated tests of
    test_tenant_coverage.py. They fail by design against a fresh ladder.
    pr-check.yml's comment on TENANT_LADDER_DATABASE_URL gives the reason."""
    env = parsed["jobs"][R8_SUITE]["env"]
    assert set(env) == {"CUSTOMER_CONSOLE_DATABASE_URL", "TENANT_LADDER_DATABASE_URL"}
    assert env == pr_check["jobs"]["test"]["env"]
    holders = [parsed, *parsed["jobs"].values()]
    holders += [s for j in parsed["jobs"].values() for s in j.get("steps", [])]
    assert not any("DATABASE_URL" in (h.get("env") or {}) for h in holders)
    assert not re.search(r"\bDATABASE_URL\s*=", raw), "no step may export DATABASE_URL"


def test_the_r8_shards_prove_both_databases_before_the_suite(parsed: dict, pr_check: dict) -> None:
    """Without these, a service that did not come up puts the gate back to
    silent skips. The second also proves pgvector, the way the wrong image
    fails."""
    names = [s.get("name") for s in parsed["jobs"][R8_SUITE]["steps"]]
    for name in ASSERT_STEPS:
        assert _job_step(parsed, R8_SUITE, name) == _job_step(pr_check, "test", name), (
            f"{name!r} must be pr-check's step, character for character"
        )
        assert names.index("Sync deps") < names.index(name) < names.index(R8_RUN)
    assert "'vector'" in _job_step(parsed, R8_SUITE, ASSERT_STEPS[1])["run"]


def test_each_r8_shard_runs_the_r8_files_in_pr_checks_split(parsed: dict, pr_check: dict) -> None:
    job = parsed["jobs"][R8_SUITE]
    assert job["strategy"] == {"fail-fast": False, "matrix": {"shard": [1, 2, 3, 4, 5, 6]}}
    run = _job_step(parsed, R8_SUITE, R8_RUN)["run"]
    assert "python3 scripts/affected_tests.py --r8 > r8_files.txt" in run
    assert "--splits 6 --group ${{ matrix.shard }}" in run
    assert "--splitting-algorithm duration_based_chunks" in run
    assert "-o junit_family=xunit1 --junitxml=junit/r8-shard-${{ matrix.shard }}.xml" in run
    assert "--reruns 1" in run
    assert " -x " not in f" {run} ", "no -x: one run must report every failure"
    pr_run = _job_step(pr_check, "test", "Run unit tests (this shard)")["run"]
    # CIV-17: pr-check sizes the split to the selection. A full run is 6.
    assert "--splits ${{ steps.pick.outputs.splits }}" in pr_run
    assert "--splitting-algorithm duration_based_chunks" in pr_run
    keep = _job_step(parsed, R8_SUITE, "Keep this shard's report")
    assert keep["if"] == "always()", "a red shard keeps its report too"
    assert keep["with"]["name"] == "r8-junit-shard-${{ matrix.shard }}"
    assert keep["with"]["path"] == "junit/"


def test_a_hung_r8_shard_cannot_hold_the_release_for_hours(parsed: dict) -> None:
    """Task 6183. A shard took about 20 min when this limit was first set at
    60. In December 2026 the shards of four release runs took 32 to 55 min,
    and on 2026-12-11 shard 3 hit 60 at 96%, so the 21:30 release shipped
    nothing. A slow shard is now likelier than a hung one. 90 min gives the
    slow shard room. The cost: a shard that really hangs ends red after 90
    min, and the re-run then misses the slot window, so the next slot takes
    the release. More shards would keep 60 (the follow-up of task 6183)."""
    assert parsed["jobs"][R8_SUITE].get("timeout-minutes") == 90


def test_the_r8_gate_reads_every_shard_and_runs_the_guard(parsed: dict) -> None:
    steps = parsed["jobs"][R8_GATE]["steps"]
    assert steps[0]["env"]["R8"] == "${{ needs.r8-suite.result }}"
    assert '[ "$R8" = "success" ] || exit 1' in steps[0]["run"]
    downloads = [s for s in steps if str(s.get("uses", "")).startswith("actions/download-artifact@")]
    assert [d["with"] for d in downloads] == [
        {"pattern": "r8-junit-shard-*", "path": "junit", "merge-multiple": True},
        # A folder of its own: the unit shards skip each R8 suite.
        {"pattern": "unit-junit-shard-*", "path": "unit-junit", "merge-multiple": True},
    ]
    guard = _job_step(parsed, R8_GATE, R8_GUARD)["run"]
    # CIV-30: the step first reads the release commit's tests/fences.json.
    # test_green_pointer.py fences that part.
    starts = [ln for ln in guard.splitlines()
              if ln.strip().startswith("python3 scripts/ci_unit_guard.py check --junit junit")]
    # Two commands: the fences read, and the bootstrap read of an old release.
    assert len(starts) == 2, "the fences read and the bootstrap read"


def _r8_fences() -> dict[str, list[str]]:
    """The guard's lists: the `r8` key of tests/fences.json (CIV-33c-2)."""
    import json

    return json.loads((_ROOT / "tests" / "fences.json").read_text(encoding="utf-8"))["r8"]


def test_both_workflows_read_the_same_guard_lists(parsed: dict, pr_check: dict) -> None:
    """CIV-33c-2. The lists are the `r8` key of tests/fences.json. Neither
    workflow carries a list, so the two cannot drift. pr-check reads the file
    of its own checkout. deploy.yml reads the file of the release commit."""
    ours = _job_step(parsed, R8_GATE, R8_GUARD)["run"]
    theirs = _job_step(pr_check, "unit-tests", R8_GUARD)["run"]
    for flag in ("--disarmed", "--never-skip", "--must-run"):
        assert flag not in ours and flag not in theirs, f"{flag}: the list belongs in tests/fences.json"
    assert _guard_args(theirs)["--lists-from-fences"] == ["tests/fences.json"]
    assert "--lists-from-fences" in ours and "release_fences.json" in ours
    r8 = _r8_fences()
    assert len(r8["must_run"]) > 50
    assert r8["never_skip"] and r8["disarmed"]
    # A release runs every R8 suite. A filter (CIV-3) belongs to pr-check.
    assert "--only-selected" not in ours
    assert "--only-selected" in theirs


def test_every_file_that_the_guard_names_runs_in_an_r8_shard(
    parsed: dict, r8_gate_files: list[str],
) -> None:
    """Else the guard reports "no shard ran" for it, and every release is red.

    GUARD_ALSO holds the guard's files that need no database. It holds no
    other file, so it never turns into a second list of R8 suites."""
    guard = _r8_fences()
    named = set(guard["must_run"]) | set(guard["never_skip"])
    also = _guard_also(parsed)
    missing = sorted(named - set(r8_gate_files) - set(also))
    assert not missing, f"the guard names these, and no R8 shard runs them: {missing}"
    assert set(also) <= named, "GUARD_ALSO holds only files of the guard's lists"
    needless = sorted(set(also) & set(r8_gate_files))
    assert not needless, f"`affected_tests.py --r8` already lists these: {needless}"
    assert all((_ROOT / p).is_file() for p in also)


def test_the_r8_list_holds_the_measured_suites(r8_gate_files: list[str]) -> None:
    """2026-11-05: 454 files skipped for an unset R8 variable in a deploy
    run. A rule that finds far fewer has broken."""
    assert len(r8_gate_files) > 400
    # A helper-gated file and a file that names the variable.
    assert "tests/unit/test_auth_me_shell_r8.py" in r8_gate_files
    assert "tests/unit/test_customer_console_hold_settle.py" in r8_gate_files


def _run_r8_step(
    parsed: dict, tmp_path: Path, files: list[str], pytest_rc: int = 0, report: str = '<testcase name="t"/>',
) -> tuple[int, str, list[str]]:
    """Run the R8 step in bash. Shell functions stand in for python3 and uv."""
    step = _job_step(parsed, R8_SUITE, R8_RUN)
    run = step["run"].replace("${{ matrix.shard }}", "3")
    assert "${{" not in run
    log = tmp_path / "uv.log"
    shims = (
        "python3() {\n"
        '  [ "$1 $2" = "scripts/affected_tests.py --r8" ] || return 9\n'
        "  [ -z \"$R8_LIST\" ] || printf '%s\\n' $R8_LIST\n"
        "}\n"
        "uv() {\n"
        "  printf '%s\\n' \"$@\" > \"$UV_LOG\"\n"
        "  printf '%s\\n' \"$PYTHONHASHSEED\" \"$PYTHONPATH\" > \"$UV_LOG.env\"\n"
        "  cat \"$SHARD_SELECTED_FILES\" > \"$UV_LOG.selected\"\n"
        "  mkdir -p junit && printf '%s' \"$FAKE_REPORT\" > junit/r8-shard-3.xml\n"
        "  return $FAKE_RC\n"
        "}\n"
    )
    clean = {k: v for k, v in os.environ.items() if k not in ("PYTHONHASHSEED", "PYTHONPATH", "SHARD_SELECTED_FILES")}
    env = {**clean, **step["env"], "R8_LIST": " ".join(files), "UV_LOG": log.as_posix(),
           "FAKE_RC": str(pytest_rc), "FAKE_REPORT": report}
    done = subprocess.run(
        [_BASH, "--noprofile", "--norc", "-eo", "pipefail", "-c", shims + run],
        env=env, capture_output=True, text=True, timeout=120, cwd=tmp_path,
    )
    args = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    return done.returncode, done.stdout + done.stderr, args


@needs_bash
@pytest.mark.parametrize("count", [0, 99])
def test_a_short_r8_list_never_reaches_pytest(parsed: dict, tmp_path: Path, count: int) -> None:
    """pytest with no path runs the whole tree, so an empty list stops the
    shard. A list far below the measured 454 files means the rule broke."""
    code, out, args = _run_r8_step(parsed, tmp_path, [f"tests/unit/test_r{i}.py" for i in range(count)])
    assert code == 1, out
    assert "R8 list too short" in out
    assert args == [], "pytest must not start"


@needs_bash
def test_the_r8_step_gives_pytest_the_list_the_guard_files_and_the_split(
    parsed: dict, tmp_path: Path,
) -> None:
    files = [f"tests/unit/test_r{i}.py" for i in range(120)]
    code, out, args = _run_r8_step(parsed, tmp_path, files)
    assert code == 0, out
    assert args[:4] == ["run", "python", "-m", "pytest"]
    # CIV-9e: the file list goes through the plugin, and pytest gets the folder.
    assert args[4:7] == ["tests/unit/", "-p", "pytest_only_selected"]
    selected = (tmp_path / "uv.log.selected").read_text(encoding="utf-8").split()
    assert selected == files + _guard_also(parsed)
    seed, python_path = (tmp_path / "uv.log.env").read_text(encoding="utf-8").splitlines()
    assert seed == "0", "each worker must collect the same test ids"
    assert python_path.endswith("/scripts"), "pytest must find the plugin"
    rest = args[7:]
    assert rest[rest.index("-n") + 1] == "4", "one worker for each vCPU of the runner"
    assert rest[rest.index("--dist") + 1] == "loadfile", "a file shares its database rows, so one worker runs it"
    assert rest[rest.index("--group") + 1] == "3"
    assert "--junitxml=junit/r8-shard-3.xml" in rest
    assert "-x" not in rest
    assert "faulthandler_timeout=900" in rest


@needs_bash
@pytest.mark.parametrize(("pytest_rc", "report", "code"), [
    (0, '<testcase name="t"/>', 0),
    (1, '<testcase name="t"/>', 1),
    (3, "", 3),
    # Measured: with a conftest that fails in each worker but one, xdist ends
    # with 0 and a report of zero tests.
    (0, '<testsuite tests="0"></testsuite>', 1),
])
def test_the_r8_step_keeps_the_exit_code_and_fails_with_no_test(
    parsed: dict, tmp_path: Path, pytest_rc: int, report: str, code: int,
) -> None:
    files = [f"tests/unit/test_r{i}.py" for i in range(120)]
    got, out, _ = _run_r8_step(parsed, tmp_path, files, pytest_rc, report)
    assert got == code, out
    assert ("No R8 test ran" in out) == (pytest_rc == 0 and code == 1)


# ── CIV-4c: every R8 skip of the `test` job is in the --r8 list ─────────────
#
# The `test` job has no database, so each R8 suite skips there. The R8 gate
# runs the `--r8` list. A file that skips for an R8 reason and is not in the
# list runs nowhere. The step reads the job's report and fails on such a file.

UNIT_RUN = "Run unit tests (this shard)"
#: Task 6915: the three checks over the shard reports. The aggregate of a push
#: batch and the gate of a release both run this file.
BATCH_CHECKS = WORKFLOW.parents[2] / "scripts" / "ci_batch_checks.sh"


def _put_batch_checks(repo: Path) -> None:
    """The aggregate runs the script of the checkout, and `repo` is one."""
    (repo / "scripts").mkdir(exist_ok=True)
    (repo / "scripts" / BATCH_CHECKS.name).write_bytes(BATCH_CHECKS.read_bytes())


R8_COVER = "Every R8 skip is in the release gate's R8 list"
SHARD_CHECK = "Every shard passed"
REPORTS_CHECK = "Each shard left its report"
#: The pytest command of the `test` job before CIV-4c. No flag may go.
#: CIV-4d: PYTEST_PATHS is `tests/unit/`, the default of the input `paths`.
UNIT_FLAGS = "PYTHONHASHSEED=0 uv run python -m pytest $PYTEST_PATHS -x -v --reruns 1 -n 4 --dist loadfile $IGNORED"
#: The split flags of pr-check's unit shards (CIV-4d).
SPLIT_FLAGS = (
    "--splits {n} --group ${{{{ matrix.shard }}}} --splitting-algorithm duration_based_chunks"
)


def test_the_unit_run_keeps_its_flags_and_writes_a_report(parsed: dict) -> None:
    step = _named_step(parsed, UNIT_RUN)
    assert step in _batch_job("shard")["steps"]
    run = _flat(step["run"])
    assert 'IGNORED="$(python3 scripts/fences.py pytest-ignore)"' in run
    assert run.startswith("set -f ") and UNIT_FLAGS + " $PLUGIN $SPLIT " in run, "the unit run keeps -x, -v, --reruns 1 and the fence ignore"
    assert step["env"] == {"PYTEST_PATHS": "${{ inputs.paths }}"}
    assert _batch_on()["workflow_call"]["inputs"]["paths"]["default"] == "tests/unit/"
    assert "--junitxml=junit/shard-${{ matrix.shard }}.xml" in run and "-o junit_family=xunit1" in run


def test_the_r8_cover_step_runs_after_the_unit_run_and_only_on_its_success(parsed: dict) -> None:
    steps = _batch_job("aggregate")["steps"]
    names = [s.get("name") for s in steps]
    # CIV-4d: the aggregate checks the shards first, then that each report
    # is there, then the R8 skips over all of them.
    assert names[0] == SHARD_CHECK
    assert names.index(SHARD_CHECK) < names.index(REPORTS_CHECK) < names.index(R8_COVER)
    step = _named_step(parsed, R8_COVER)
    # No `if:`: the default is success(), so a red unit run is never hidden.
    assert "if" not in step and "continue-on-error" not in step
    assert step["run"] == "bash scripts/ci_batch_checks.sh r8-skips junit"
    run = BATCH_CHECKS.read_text(encoding="utf-8")
    assert "\nset -euo pipefail\n" in run
    assert "python3 scripts/affected_tests.py --r8 > r8_files.txt" in run
    assert "if ! grep -q . r8_files.txt; then" in run, "an empty list stops the step"
    assert 'python3 scripts/ci_unit_guard.py r8-covered --junit "$junit" --list r8_files.txt' in run


def test_the_r8_cover_step_leaves_the_jobs_alone(parsed: dict) -> None:
    jobs = parsed["jobs"]
    assert jobs["test"]["needs"] == "release-commit"
    assert jobs["test"]["if"] == f"${{{{ !inputs.skip_tests && {NOT_ENDED} }}}}"
    assert "ci_batch_checks" not in str(jobs[R8_SUITE]), "the R8 shards keep their own design"


@needs_bash
@pytest.mark.parametrize(("listed", "code", "guard_ran"), [("", 1, False), ("tests/unit/test_a.py", 0, True)])
def test_an_empty_r8_list_stops_the_cover_step(
    parsed: dict, tmp_path: Path, listed: str, code: int, guard_ran: bool,
) -> None:
    """A lone newline is an empty list too. The guard must not start."""
    log = tmp_path / "guard.log"
    shims = (
        "python3() {\n"
        '  if [ "$1 $2" = "scripts/affected_tests.py --r8" ]; then printf \'%s\\n\' $R8_LIST; return 0; fi\n'
        '  printf \'%s\\n\' "$@" > "$GUARD_LOG"\n'
        "}\n"
        "export -f python3\n"
    )
    _put_batch_checks(tmp_path)
    env = {**os.environ, "R8_LIST": listed, "GUARD_LOG": log.as_posix()}
    done = subprocess.run(
        [_BASH, "--noprofile", "--norc", "-c", shims + _named_step(parsed, R8_COVER)["run"]],
        env=env, capture_output=True, text=True, timeout=120, cwd=tmp_path,
    )
    assert done.returncode == code, done.stdout + done.stderr
    assert log.exists() is guard_ran
    if guard_ran:
        assert log.read_text(encoding="utf-8").split()[:2] == ["scripts/ci_unit_guard.py", "r8-covered"]


def test_pr_check_has_no_copy_of_the_r8_cover_step(pr_check: dict) -> None:
    """pr-check's guard already fails on any R8 skip, because its shards have
    both databases. A selection run also skips files by design."""
    assert "r8-covered" not in str(pr_check)


# ── Verify by evidence, never by a green tick ───────────────────────────────

def test_the_deploy_is_verified_by_the_SERVING_COMMIT(raw: str) -> None:
    """The pipeline's oldest hole, closed 2026-08-26.

    Every gate here used to ask only "is the app up?" — and an app running
    YESTERDAY'S code answers yes. That is CLAUDE.md rule 8 in one line: "four
    deploys once reported success while shipping nothing."
    """
    deploy_step = raw[raw.index("verify() {"):raw.index("hand_off_to_pull_path() {")]
    assert "/version" in deploy_step, (
        "verify() no longer reads GET /version. Health alone cannot distinguish "
        "a successful deploy from a timeout-killed one that left the OLD build "
        "running and healthy."
    )
    assert "RELEASE_SHA" in deploy_step, (
        "verify() must compare the serving SHA against THIS RUN's release "
        "commit (CIV-30) — reading /version without comparing it proves nothing"
    )


def test_a_wrong_commit_fails_rather_than_warns(raw: str) -> None:
    """A mismatch must end the round, not print a note and pass."""
    verify = raw[raw.index("verify() {"):raw.index("hand_off_to_pull_path() {")]
    ok_line = [
        line for line in verify.splitlines()
        if 'got_sha" = "$RELEASE_SHA' in line
    ]
    assert ok_line, (
        "verify()'s success condition must include the SHA equality test — if "
        "the comparison is only logged, the gate is decorative"
    )


def test_the_ssh_timeout_cannot_be_ignored(raw: str) -> None:
    """`timeout` sends SIGTERM, and a wedged ssh can ignore it.

    Observed 2026-08-26: run 32937837653 sat in this step at 35 minutes, past a
    30-minute limit that had already fired. `-k` follows with SIGKILL.

    A timeout that CAN be ignored is worse than no timeout at all, because
    everything downstream is sized from a number that turns out not to hold —
    the 3-round loop, and the job's 120-minute backstop, are both computed from
    this bound.
    """
    assert "timeout -k" in raw, (
        "the deploy ssh must use `timeout -k <grace> <limit>` so a hung session "
        "is SIGKILLed after refusing SIGTERM"
    )


def test_the_version_endpoint_the_pipeline_depends_on_still_exists() -> None:
    """The deploy gate now has a runtime dependency, so name it.

    `GET /version` shipped for WS-39 and, until this change, nothing consumed
    it. Now the pipeline does — so deleting it stops being a local decision
    about an unused endpoint and starts being a change to how delivery is
    verified.
    """
    main = (
        Path(__file__).resolve().parents[2]
        / "apps" / "services" / "gateway" / "gateway" / "main.py"
    )
    body = open(main, encoding="utf-8").read()
    assert '"/version"' in body or "'/version'" in body, (
        "GET /version is gone, and deploy.yml's verify() depends on it. "
        "Removing it makes every deploy fail verification."
    )


# ── H-137: a half-finished apply must not report success ──────────────────
#
# 🔴 **Measured 2026-09-20, on three runs all marked SUCCESS.** `vps_apply.sh`
# died at `==> Rebuilding + restarting workbench` when `npm ci` hit EACCES and
# the Next build then failed. `set -e` exited, ssh returned non-zero, the
# workflow shrugged, and `verify()` passed — because a failed build
# DELIBERATELY leaves the previous `.next` serving and the gateway restart
# happens further up the script. Every step after the failure silently did not
# run: the health watchdog timer, and the systemd unit sync.
#
# ⚠️ These are STRUCTURAL, like the rest of this file. The contract is a
# STRING printed by one file and grepped by another, which is exactly the
# shape that rots without a test — rewording either side breaks the gate and
# nothing goes red.

APPLY = Path(__file__).resolve().parents[2] / "scripts" / "vps_apply.sh"

#: The apply script's final line. The workflow proves the script finished by
#: finding it. Both sides must agree, character for character.
APPLY_DONE = "==> Deployment complete"


class TestTheApplyMustReachItsEnd:
    def test_the_apply_script_prints_the_marker_as_its_LAST_echo(self):
        body = APPLY.read_text(encoding="utf-8")
        assert APPLY_DONE in body, (
            "vps_apply.sh no longer prints the line deploy.yml greps for. "
            "A deploy that dies half way would report success again.")
        # It must be the LAST echo in the file, or a script that dies after it
        # would still look finished.
        echoes = [
            ln for ln in body.splitlines()
            if ln.strip().startswith("echo ") and "$" not in ln.split("echo ", 1)[1][:2]
        ]
        assert APPLY_DONE in echoes[-1], (
            f"the marker must be the script's final echo, found: {echoes[-1]!r}")

    def test_the_workflow_greps_for_that_exact_marker(self):
        wf = WORKFLOW.read_text(encoding="utf-8")
        assert f'APPLY_DONE="{APPLY_DONE}"' in wf, (
            "deploy.yml must pin the apply script's final line verbatim")
        assert 'grep -qF "$APPLY_DONE"' in wf, (
            "deploy.yml must TEST for the marker. Printing it is not a gate.")

    def test_the_ssh_status_is_read_from_PIPESTATUS_not_dollar_question(self):
        """🔴 The subtle way this gate turns itself off.

        The apply output goes through `tee`, and `tee` always succeeds. Reading
        `$?` after the pipe therefore reports every apply as clean.
        """
        wf = WORKFLOW.read_text(encoding="utf-8")
        assert "PIPESTATUS[0]" in wf
        assert "ssh_deploy 2>&1 | tee" in wf

    def test_a_round_requires_BOTH_the_apply_and_the_verify(self):
        """Either alone has shipped a green run that delivered nothing.

        `verify()` alone is H-137. A finished apply alone is the hole that
        `verify()` was added in 2026-08-26 to close.
        """
        wf = WORKFLOW.read_text(encoding="utf-8")
        assert 'if run_deploy; then applied=1; fi' in wf
        assert '[ "$applied" = 1 ] && verify' in wf
        # And the old shape must be gone: run_deploy called for its side
        # effects, with only verify gating the exit.
        assert "\n            run_deploy\n            if verify; then" not in wf

    def test_run_deploy_reports_a_failure_instead_of_swallowing_it(self):
        wf = WORKFLOW.read_text(encoding="utf-8")
        assert "verifying by health regardless" not in wf, (
            "that line WAS the bug: it announced the failure and continued")


UNIT_UPLOAD = "Keep the unit report for the bisect poller"
SHARD_UPLOAD = "Keep this shard's report"


def test_the_unit_report_is_kept_for_the_bisect_poller_and_can_never_fail_the_gate(parsed: dict) -> None:
    """CIV-5b. The poller (scripts/home_server/bisect_poll.sh) reads the artifact
    `unit-junit` of a RED batch run, so the upload runs `always()`. It must
    never turn the release gate red itself, so it carries continue-on-error.

    CIV-4d: each shard uploads its report `always()`. The aggregate downloads
    the 8 reports `always()`, and uploads them all as `unit-junit`."""
    shard = _named_step(parsed, SHARD_UPLOAD)
    assert shard in _batch_job("shard")["steps"]
    assert shard["if"] == "always()"
    assert shard["with"]["name"] == "unit-junit-shard-${{ matrix.shard }}"
    assert shard["with"]["path"] == "junit/"
    steps = _batch_job("aggregate")["steps"]
    down = [s for s in steps if str(s.get("uses", "")).startswith("actions/download-artifact@")]
    assert len(down) == 1 and down[0]["if"] == "always()"
    assert down[0]["with"] == {"pattern": "unit-junit-shard-*", "path": "junit", "merge-multiple": True}
    names = [s.get("name") or s.get("uses") for s in steps]
    step = _named_step(parsed, UNIT_UPLOAD)
    assert step in steps
    assert steps.index(down[0]) < steps.index(step), "download first, then upload"
    assert step["if"] == "always()"
    assert step["continue-on-error"] is True
    assert step["uses"].startswith("actions/upload-artifact@")
    assert step["with"]["name"] == "unit-junit"
    assert step["with"]["path"] == "junit/"
    assert names.index(UNIT_UPLOAD) < names.index(R8_COVER)
    # The R8 cover step is still the check that gates: no `if:` there.
    assert "if" not in _named_step(parsed, R8_COVER)
    # The poller's default artifact name, when the poller is in the tree.
    poll = Path(__file__).resolve().parents[2] / "scripts/home_server/bisect_poll.sh"
    if poll.is_file():
        assert "unit-junit" in poll.read_text(encoding="utf-8")


# ── CIV-4d: the batch runs in 8 shards through unit-batch.yml ───────────────
#
# `project-docs/specs/ci_velocity.md`, CIV-4d (task 4065). The single job took
# 64 and 78 min on 2026-11-29. `test` is now a caller job. The group stays on
# it, so the tip job, the 8 shards and the aggregate fold as one set.


def _all_shards() -> int:
    sys.path.insert(0, str(WORKFLOW.parents[2] / "scripts"))
    try:
        import ci_unit_guard
    finally:
        sys.path.pop(0)
    return ci_unit_guard.ALL_SHARDS


def test_test_is_a_caller_job_that_keeps_its_contract(parsed: dict) -> None:
    """`mark-green`, `release-gate` and `publish-release` read
    `needs.test.result` and `needs.test.outputs.tested`. They do not change."""
    job = parsed["jobs"]["test"]
    assert job["uses"] == "./.github/workflows/unit-batch.yml"
    assert job["with"] == {"release_sha": "${{ needs.release-commit.outputs.sha }}",
                           "aggregate": "${{ github.event_name == 'push' }}"}, (
        "deploy.yml leaves `tip_branch` and `paths` at their defaults"
    )
    assert "steps" not in job and "runs-on" not in job
    call = _batch_on()["workflow_call"]
    assert set(_batch_on()) == {"workflow_call"}, "the batch runs only when deploy.yml calls it"
    assert call["outputs"]["tested"]["value"] == "${{ jobs.tip.outputs.tested }}"
    assert call["inputs"]["release_sha"]["required"] is True
    assert call["inputs"]["tip_branch"]["default"] == "main"
    # Task 6915: a caller that says nothing keeps the aggregate.
    assert (call["inputs"]["aggregate"]["type"], call["inputs"]["aggregate"]["default"]) == ("boolean", True)


def test_the_group_is_on_the_caller_only() -> None:
    """A group in unit-batch.yml would meet the caller's group. One on each
    shard would let two runs fold out of step and lose part of a set."""
    assert "concurrency" not in _batch()
    for name, job in _batch()["jobs"].items():
        assert "concurrency" not in job, name


def test_the_shard_count_is_all_shards() -> None:
    """One constant drives the full run of both workflows."""
    n = _all_shards()
    shard = _batch_job("shard")
    assert shard["strategy"]["matrix"]["shard"] == list(range(1, n + 1))
    assert shard["strategy"]["fail-fast"] is False
    assert shard["name"] == f"Unit batch (shard ${{{{ matrix.shard }}}}/{n})"
    run = _flat(_named_step({}, UNIT_RUN)["run"])
    assert SPLIT_FLAGS.format(n=n) in run
    reports = BATCH_CHECKS.read_text(encoding="utf-8")
    assert f"for n in {' '.join(str(i) for i in range(1, n + 1))}; do" in reports


def test_the_shard_step_uses_the_split_of_pr_check(pr_check: dict) -> None:
    run = _flat(_named_step({}, UNIT_RUN)["run"])
    pr_run = _flat(_job_step(pr_check, "test", "Run unit tests (this shard)")["run"])
    for flag in ("--group ${{ matrix.shard }}", "--splitting-algorithm duration_based_chunks"):
        assert flag in run and flag in pr_run, flag
    assert "--splits " in pr_run
    assert (WORKFLOW.parents[2] / ".test_durations").is_file(), "pytest-split reads .test_durations"
    # CIV-4e-2 and CIV-4f: the shards of both workflows run 4 pytest-xdist
    # workers, one file at a time each. One process took up to 41 of the 45
    # minutes of a batch shard on 2026-12-22. The hash seed gives each worker
    # the same test ids, or xdist refuses to run.
    for text in (run, pr_run):
        assert "-n 4 --dist loadfile" in text
        assert "PYTHONHASHSEED=0 uv run python -m pytest" in text


_BATCH_FILES = [f"tests/unit/test_{i:02d}.py" for i in range(40)]
_BATCH_R8 = _BATCH_FILES[1:13]  # these cost the most, and they skip with no database
_BATCH_SECONDS = {f: 400.0 if f in _BATCH_R8 else 10.0 + i for i, f in enumerate(_BATCH_FILES)}
_R8_SCRIPT = f"print({chr(10).join(_BATCH_R8)!r})"
_IGNORE_SCRIPT = f"print('--ignore={_BATCH_FILES[0]}')"


def _run_batch_shards(
    tmp_path: Path, shards: list[int], guard_text: str | None = None,
    r8: str = _R8_SCRIPT, ignore: str = _IGNORE_SCRIPT, pytest_exit: int = 0,
) -> list[tuple[int, str, list[str]]]:
    """Run the real step for each shard in a small checkout. A fake `uv` prints
    its arguments. Gives the exit code, those arguments and the picked files."""
    repo = tmp_path / "repo"
    for folder in ("scripts", "tests/unit", "junit"):
        (repo / folder).mkdir(parents=True)
    for name in _BATCH_FILES:
        (repo / name).write_text("", encoding="utf-8")
    (repo / ".test_durations").write_text(
        json.dumps({f"{f}::t": s for f, s in _BATCH_SECONDS.items()}), encoding="utf-8")
    text = (WORKFLOW.parents[2] / "scripts" / "ci_unit_guard.py").read_text(encoding="utf-8")
    (repo / "scripts" / "ci_unit_guard.py").write_text(guard_text or text, encoding="utf-8")
    (repo / "scripts" / "affected_tests.py").write_text(r8 + "\n", encoding="utf-8")
    (repo / "scripts" / "fences.py").write_text(ignore + "\n", encoding="utf-8")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "uv"
    fake.write_text('#!/bin/sh\necho "UV $* SEED=$PYTHONHASHSEED LIST=$SHARD_SELECTED_FILES"\n'
                    f"exit {pytest_exit}\n",
                    encoding="utf-8", newline="\n")
    fake.chmod(0o755)
    out = []
    for shard in shards:
        run = _named_step({}, UNIT_RUN)["run"].replace("${{ matrix.shard }}", str(shard))
        assert "${{" not in run
        temp = tmp_path / f"runner{shard}"
        temp.mkdir()
        env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
               "PYTEST_PATHS": "tests/unit/", "RUNNER_TEMP": str(temp)}
        env.pop("SHARD_SELECTED_FILES", None)
        done = subprocess.run([_BASH, "--noprofile", "--norc", "-e", "-c", run],
                              env=env, capture_output=True, text=True, timeout=60, cwd=repo)
        line = next((ln for ln in done.stdout.splitlines() if ln.startswith("UV ")), "")
        listed = line.rpartition("LIST=")[2].strip()
        picked = Path(listed).read_text(encoding="utf-8").split() if listed else []
        out.append((done.returncode, line, picked))
    return out


@needs_bash
def test_the_eight_batch_shards_run_each_file_once(tmp_path: Path) -> None:
    """CIV-4f. The real step, for all 8 shards. When two shards took one group,
    the files of another group would never run at the release gate."""
    shards = _batch()["jobs"]["shard"]["strategy"]["matrix"]["shard"]
    assert shards == list(range(1, 9))
    got = _run_batch_shards(tmp_path, shards)
    for code, line, picked in got:
        assert code == 0 and picked
        assert "-p pytest_only_selected" in line and "--splits" not in line
        assert "-n 4 --dist loadfile" in line and "SEED=0" in line
    every = [f for _, _, picked in got for f in picked]
    assert sorted(every) == _BATCH_FILES[1:], "each file once, and the fence never"


@needs_bash
def test_the_batch_shards_count_an_r8_file_at_five_percent(tmp_path: Path) -> None:
    """The share is a literal here, so a change of NO_DB_SHARE needs a new measurement."""
    spent = {f: s * 0.05 if f in _BATCH_R8 else s for f, s in _BATCH_SECONDS.items()}
    want = ci_unit_guard.full_file_groups(_BATCH_FILES[1:], spent)
    assert want != ci_unit_guard.full_file_groups(_BATCH_FILES[1:], _BATCH_SECONDS)
    assert [picked for _, _, picked in _run_batch_shards(tmp_path, list(range(1, 9)))] == want


@needs_bash
def test_a_batch_of_an_older_commit_keeps_the_old_split(tmp_path: Path) -> None:
    """The workflow comes from main, and the tested commit can be older."""
    got = _run_batch_shards(tmp_path, [2, 7], guard_text="raise SystemExit(2)")
    for shard, (code, line, _) in zip([2, 7], got, strict=True):
        assert code == 0
        assert f"--splits 8 --group {shard} --splitting-algorithm duration_based_chunks" in line
        assert "pytest_only_selected" not in line


@needs_bash
@pytest.mark.parametrize("broken", [
    {"r8": "raise SystemExit(1)"},
    {"r8": "pass"},
    {"ignore": "raise SystemExit(1)"},
    {"guard_text": 'KNOWN = "--no-db-list"\nraise SystemExit(1)'},
], ids=["r8-list-fails", "r8-list-empty", "fence-list-fails", "select-fails"])
def test_a_failed_pick_fails_the_batch_shard(tmp_path: Path, broken: dict[str, str]) -> None:
    """A fallback in ONE shard would mix the two cuts, and tests would be lost."""
    [(code, line, _)] = _run_batch_shards(tmp_path, [2], **broken)
    assert code != 0 and line == ""


@needs_bash
def test_a_red_pytest_run_fails_the_batch_shard(tmp_path: Path) -> None:
    """A `|| true` after pytest, or `continue-on-error`, ships a red commit."""
    [(code, line, _)] = _run_batch_shards(tmp_path, [2], pytest_exit=1)
    assert line and code != 0
    for name in ("tip", "shard", "aggregate"):
        assert "continue-on-error" not in _batch_job(name), name
    assert "continue-on-error" not in _named_step({}, UNIT_RUN)


FILE_CHECK = "Each test file ran in one shard"


def test_the_aggregate_checks_that_each_test_file_ran() -> None:
    """CIV-4g. It runs after the shard check, so a red batch stays red, and
    before the notice that the range step of the next batch trusts."""
    steps = _batch_job("aggregate")["steps"]
    names = [s.get("name") for s in steps]
    assert names.index(R8_COVER) < names.index(FILE_CHECK) < names.index("Name the tested commit")
    step = steps[names.index(FILE_CHECK)]
    assert "if" not in step and "continue-on-error" not in step
    assert step["env"] == {"PYTEST_PATHS": "${{ inputs.paths }}"}


@needs_bash
@pytest.mark.parametrize(("paths", "knows", "check", "fences", "ran", "code"), [
    ("tests/unit/", True, 0, 0, True, 0),
    ("tests/unit/", True, 1, 0, True, 1),
    ("tests/unit/", True, 0, 1, False, 1),
    ("tests/unit/", False, 1, 0, False, 0),
    ("tests/unit/test_a.py", True, 1, 0, False, 0),
], ids=["complete", "incomplete", "fence-list-fails", "older-commit", "other-paths"])
def test_the_file_check_step_runs_the_guard(
    tmp_path: Path, paths: str, knows: bool, check: int, fences: int, ran: bool, code: int,
) -> None:
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "ci_unit_guard.py").write_text('"batch-complete"' if knows else "", encoding="utf-8")
    log = tmp_path / "guard.log"
    shims = (
        f"python3() {{ echo --ignore=tests/unit/test_f.py; return {fences}; }}\n"
        'uv() { if [ "$1" = run ]; then printf "%s\\n" "$@" > "$GUARD_LOG"; '
        f"return {check}; fi; }}\n"
        "export -f python3 uv\n"
    )
    _put_batch_checks(tmp_path)
    run = _named_step({}, FILE_CHECK)["run"]
    done = subprocess.run([_BASH, "--noprofile", "--norc", "-e", "-c", shims + run], cwd=tmp_path,
                          env={**os.environ, "PYTEST_PATHS": paths, "GUARD_LOG": log.as_posix()},
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == code, done.stdout + done.stderr
    assert log.exists() is ran
    if ran:
        assert log.read_text(encoding="utf-8").split() == [
            "run", "python", "scripts/ci_unit_guard.py", "batch-complete", "--junit", "junit",
            "--ignored=--ignore=tests/unit/test_f.py"]


def test_the_batch_shards_never_take_the_name_of_a_pr_check_shard() -> None:
    """The repair rounds of ci_unit_guard.py match "Unit tests (shard N)"."""
    sys.path.insert(0, str(WORKFLOW.parents[2] / "scripts"))
    try:
        import ci_unit_guard
    finally:
        sys.path.pop(0)
    for job in _batch()["jobs"].values():
        assert not job["name"].startswith(ci_unit_guard.SHARD_JOB), job["name"]


def test_the_aggregate_runs_always_and_needs_every_shard_green() -> None:
    """The #1077 trap: a skipped or cancelled shard must turn it red. A
    skipped aggregate would make `needs.test.result` read as no failure."""
    job = _batch_job("aggregate")
    # Task 6915: a release and a dispatch pass false. Then `release-gate` does
    # the checks and reads each shard itself (test_release_gate.py).
    assert job["if"] == "${{ always() && inputs.aggregate }}"
    assert job["needs"] == ["tip", "shard"]
    step = job["steps"][0]
    assert step["name"] == SHARD_CHECK
    assert "if" not in step and "continue-on-error" not in step
    assert step["env"] == {"TIP": "${{ needs.tip.result }}", "SHARDS": "${{ needs.shard.result }}"}
    assert '[ "$TIP" = "success" ] || exit 1' in step["run"]
    assert '[ "$SHARDS" = "success" ] || exit 1' in step["run"]
    for name in (REPORTS_CHECK, R8_COVER, "Name the tested commit"):
        s = _named_step({}, name)
        assert "if" not in s and "continue-on-error" not in s, f"{name} runs only on a green batch"


@needs_bash
@pytest.mark.parametrize(("tip", "shards", "code"), [
    ("success", "success", 0),
    ("success", "failure", 1),
    ("success", "cancelled", 1),
    ("success", "skipped", 1),
    ("failure", "skipped", 1),
    ("cancelled", "cancelled", 1),
])
def test_the_shard_check_passes_only_when_every_job_passed(tmp_path: Path, tip: str, shards: str, code: int) -> None:
    run = _batch_job("aggregate")["steps"][0]["run"]
    done = subprocess.run(
        [_BASH, "--noprofile", "--norc", "-eo", "pipefail", "-c", run],
        env={**os.environ, "TIP": tip, "SHARDS": shards}, capture_output=True, text=True, timeout=60, cwd=tmp_path,
    )
    assert done.returncode == code, done.stdout + done.stderr


@needs_bash
@pytest.mark.parametrize("missing", [None, 1, 8])
def test_a_missing_shard_report_fails_the_aggregate(tmp_path: Path, missing: int | None) -> None:
    (tmp_path / "junit").mkdir()
    for n in range(1, _all_shards() + 1):
        if n != missing:
            (tmp_path / "junit" / f"shard-{n}.xml").write_text("<testsuites/>", encoding="utf-8")
    _put_batch_checks(tmp_path)
    run = _named_step({}, REPORTS_CHECK)["run"]
    done = subprocess.run(
        [_BASH, "--noprofile", "--norc", "-eo", "pipefail", "-c", run],
        capture_output=True, text=True, timeout=60, cwd=tmp_path,
    )
    assert done.returncode == (0 if missing is None else 1), done.stdout + done.stderr


def test_the_aggregate_names_the_tested_commit_for_the_next_range() -> None:
    step = _named_step({}, "Name the tested commit")
    assert step["env"] == {"TESTED": "${{ needs.tip.outputs.tested }}"}
    assert step["run"].strip() == 'echo "::notice title=Tested commit::${TESTED}"'
