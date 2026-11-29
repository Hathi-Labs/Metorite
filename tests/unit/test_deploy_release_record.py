"""WS-MCP SW-72 — the release record job of ``deploy.yml`` and its script.

Spec: ``project-docs/specs/agent_coordination.md`` row SW-72 (task 4251),
``project-docs/specs/ci_velocity.md`` §8.11.

Hermetic. The workflow half parses ``.github/workflows/deploy.yml``. The
script half runs ``scripts/post_release_record.sh`` in a scratch git
repository, against a stub HTTP server on 127.0.0.1 that answers
``GET /version`` and takes ``POST /releases``. Nothing leaves the machine.

R7, the mutations. Each one turns a test here red:

* **D1** drop ``continue-on-error`` or let a job need ``release-record`` ->
  ``test_the_job_can_never_turn_a_release_red``.
* **D2** read ``github.sha`` for the release commit -> ``test_the_job_reads_the_release_commit``.
* **D3** drop the ``stale`` or the reach arm of the ``if`` -> ``test_the_job_runs_only_after_a_live_release``.
* **D4** ``exit 1`` on a fault -> ``test_each_fault_exits_0_with_a_warning``.
* **D5** sign anything but the exact body -> ``test_a_live_release_posts_one_signed_record``.
* **D6** take the second parent of a merge -> ``test_only_first_parent_subjects_count``.
* **D7** post when ``applied_sha`` does not contain the release ->
  ``test_no_post_while_the_release_is_not_live``.
* **D8** start the window at what the box served before the apply, not at
  the newest stored record -> ``test_the_window_starts_at_the_last_stored_record``.
* **D9** take a base equal to the served commit (an empty range) ->
  ``test_an_empty_range_never_posts_an_empty_list``.
* **D10** put the key in an argv (``openssl -hmac "$KEY"``) ->
  ``test_the_key_never_enters_an_argv``.
"""

from __future__ import annotations

import hashlib
import hmac
import http.server
import json
import os
import shutil
import socket
import subprocess
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "deploy.yml"
SCRIPT = ROOT / "scripts" / "post_release_record.sh"
KEY = "fence-release-key"
ORG = "6a0c6c1e-6f8e-4a51-9a52-2f3b1b2e9d10"
JOB = "release-record"

pytestmark = pytest.mark.skipif(
    shutil.which("bash") is None or shutil.which("git") is None
    or shutil.which("jq") is None or shutil.which("python3") is None
    or shutil.which("curl") is None,
    reason="needs bash, git, jq, python3 and curl",
)


# ── The workflow ────────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def jobs() -> dict[str, Any]:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]


def _needs(job: dict[str, Any]) -> list[str]:
    needs = job.get("needs") or []
    return [needs] if isinstance(needs, str) else list(needs)


def test_the_job_runs_only_after_a_live_release(jobs: dict[str, Any]) -> None:
    job = jobs[JOB]
    assert set(_needs(job)) == {"deploy", "pull-delivery", "release-commit"}
    assert " ".join(job["if"].split()) == (
        "${{ always() && needs.deploy.result == 'success' "
        "&& needs.deploy.outputs.stale != 'true' "
        "&& (needs.deploy.outputs.reach != 'unreachable' "
        "|| needs.pull-delivery.result == 'success') }}"
    )


def test_the_job_can_never_turn_a_release_red(jobs: dict[str, Any]) -> None:
    job = jobs[JOB]
    assert job["continue-on-error"] is True
    assert job["timeout-minutes"] == 5
    assert "concurrency" not in job, "it does not touch the box"
    assert job.get("permissions") == {"contents": "read"}
    after = sorted(n for n, j in jobs.items() if JOB in _needs(j))
    assert not after, f"no job may need {JOB}: {after}"


def test_the_job_reads_the_release_commit(jobs: dict[str, Any]) -> None:
    """The release commit is ``needs.release-commit.outputs.sha``. On a slot
    run it is ``green/main``, not ``GITHUB_SHA`` (CIV-30)."""
    job = jobs[JOB]
    blob = json.dumps(job)
    assert "github.sha" not in blob
    checkout = job["steps"][0]
    assert checkout["uses"].startswith("actions/checkout@")
    assert checkout["with"] == {"ref": "${{ needs.release-commit.outputs.sha }}",
                                "fetch-depth": 0}, "the release commit, with the full history"
    post = job["steps"][-1]
    assert post["env"]["RELEASE_SHA"] == "${{ needs.release-commit.outputs.sha }}"
    assert "BEFORE_SHA" not in post["env"], "the base is the last stored record"
    assert post["env"]["METORITE_RELEASE_KEY"] == "${{ secrets.METORITE_RELEASE_KEY }}"
    assert post["env"]["METORITE_RELEASE_ORG"] == "${{ vars.METORITE_RELEASE_ORG }}"
    assert "git fetch -q --no-tags origin main" in post["run"]
    assert "bash scripts/post_release_record.sh" in post["run"]
    # A release commit from before SW-72 has no script: a notice, and green.
    assert "if [ ! -f scripts/post_release_record.sh ]; then" in post["run"]


def test_the_deploy_job_gives_stale(jobs: dict[str, Any]) -> None:
    """The deploy job gives ``stale``. It gives no ``before_sha``: what the
    box served before the apply is never the base of the record."""
    deploy = jobs["deploy"]
    assert deploy["outputs"]["stale"] == "${{ steps.stale.outputs.stale }}"
    assert "before_sha" not in deploy["outputs"]
    ids = [s.get("id") for s in deploy["steps"]]
    assert "before" not in ids
    assert ids.index("stale") < ids.index("deploy")


# ── The script ──────────────────────────────────────────────────────────────


class _Stub:
    """The answers of the stub server, and what it saw."""

    def __init__(self) -> None:
        self.version: dict[str, Any] = {}
        self.code = 201
        self.posts: list[tuple[dict[str, str], bytes]] = []
        #: The answer of POST /releases/last, and its code.
        self.last: Any = {"served_sha": None}
        self.last_code = 200
        self.probes: list[tuple[dict[str, str], bytes]] = []


@pytest.fixture
def stub() -> Iterator[tuple[_Stub, str]]:
    state = _Stub()

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args: Any) -> None:
            pass

        def do_GET(self) -> None:
            body = json.dumps(state.version).encode()
            self.send_response(200 if self.path == "/version" else 404)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self) -> None:
            raw = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            headers = {k.lower(): v for k, v in self.headers.items()}
            if self.path == "/releases/last":
                state.probes.append((headers, raw))
                body = json.dumps(state.last).encode()
                self.send_response(state.last_code)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            state.posts.append((headers, raw))
            body = b'{"ok": true}'
            self.send_response(state.code)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield state, f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()


def _dead_url() -> str:
    """A loopback URL with no listener. A port that was just free refuses at
    once. Port 9 can drop the packet on some machines, and then each try
    waits for the whole curl time-out."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    return f"http://127.0.0.1:{port}"


def _git(repo: Path, *args: str) -> str:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t.test",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t.test"}
    return subprocess.run(["git", *args], cwd=repo, env=env, check=True, text=True,
                          capture_output=True).stdout.strip()


@pytest.fixture
def repo(tmp_path: Path) -> dict[str, Any]:
    """A main line: base, then #11, a merged branch (#12, its own commit #99),
    ``mid``, a subject with no number, #13 not at the end, and #14 as the
    tip."""
    r = tmp_path / "repo"
    r.mkdir()
    _git(r, "init", "-q", "-b", "main")
    _git(r, "commit", "-q", "--allow-empty", "-m", "base")
    base = _git(r, "rev-parse", "HEAD")
    _git(r, "commit", "-q", "--allow-empty", "-m", "Fix the login (#11)")
    _git(r, "checkout", "-q", "-b", "side")
    _git(r, "commit", "-q", "--allow-empty", "-m", "A branch commit (#99)")
    _git(r, "checkout", "-q", "main")
    _git(r, "merge", "-q", "--no-ff", "side", "-m", "Merge the side work (#12)")
    mid = _git(r, "rev-parse", "HEAD")
    _git(r, "commit", "-q", "--allow-empty", "-m", "No number here")
    _git(r, "commit", "-q", "--allow-empty", "-m", "Tidy (#13) and more")
    release = _git(r, "rev-parse", "HEAD")
    _git(r, "commit", "-q", "--allow-empty", "-m", "The tip (#14)")
    tip = _git(r, "rev-parse", "HEAD")
    return {"path": r, "base": base, "mid": mid, "release": release, "tip": tip}


def _run(repo: dict[str, Any], url: str, **env: str) -> subprocess.CompletedProcess[str]:
    full = {
        "PATH": os.environ["PATH"], "HOME": os.environ.get("HOME", "/tmp"),
        "GATEWAY_URL": url, "RELEASE_RECORD_URL": f"{url}/releases",
        "METORITE_RELEASE_KEY": KEY, "METORITE_RELEASE_ORG": ORG,
        "RELEASE_SHA": repo["release"],
        "GITHUB_REPOSITORY": "Hathi-Labs/Metorite",
        "RUN_URL": "https://github.com/Hathi-Labs/Metorite/actions/runs/72",
        "RELEASE_POST_NAP": "0", "RELEASE_VERSION_NAP": "0",
        **env,
    }
    return subprocess.run(["bash", str(SCRIPT)], cwd=repo["path"], env=full, text=True,
                          capture_output=True, timeout=120, check=False)


def _live(state: _Stub, repo: dict[str, Any], **more: Any) -> None:
    state.version = {"sha": repo["tip"], "applied_sha": repo["tip"], "env": "prod",
                     "applied_at": "2026-11-29T05:40:00Z", **more}


def test_an_empty_env_exits_0_with_a_notice(repo: dict[str, Any], stub) -> None:
    state, url = stub
    for env in ({"METORITE_RELEASE_KEY": ""}, {"METORITE_RELEASE_ORG": ""}):
        got = _run(repo, url, **env)
        assert got.returncode == 0, got.stderr
        assert "::notice title=Release record::" in got.stdout
    got = subprocess.run(["bash", str(SCRIPT)], cwd=repo["path"], text=True,
                         capture_output=True, timeout=60, check=False,
                         env={"PATH": os.environ["PATH"]})
    assert got.returncode == 0 and "::notice" in got.stdout
    assert state.posts == []


def test_a_live_release_posts_one_signed_record(repo: dict[str, Any], stub) -> None:
    state, url = stub
    _live(state, repo)
    state.last = {"served_sha": repo["base"]}
    got = _run(repo, url)
    assert got.returncode == 0, got.stderr
    assert "Release record posted" in got.stdout, got.stdout
    assert len(state.posts) == 1
    headers, raw = state.posts[0]
    want = "sha256=" + hmac.new(KEY.encode(), raw, hashlib.sha256).hexdigest()
    assert headers["x-metorite-signature"] == want
    assert headers["content-type"] == "application/json"
    body = json.loads(raw)
    assert body == {
        "organization_id": ORG,
        "repository": "hathi-labs/metorite",
        "release_sha": repo["release"],
        "served_sha": repo["tip"],
        "applied_sha": repo["tip"],
        "base_sha": repo["base"],
        "pr_refs": ["hathi-labs/metorite#14", "hathi-labs/metorite#12",
                    "hathi-labs/metorite#11"],
        "version_line": state.version,
        "run_url": "https://github.com/Hathi-Labs/Metorite/actions/runs/72",
        "released_at": "2026-11-29T05:40:00Z",
        "live_at": body["live_at"],
    }
    assert body["live_at"].endswith("Z")
    # The probe of the base is signed the same way, and names the served commit.
    assert len(state.probes) == 1
    p_headers, p_raw = state.probes[0]
    assert p_headers["x-metorite-signature"] == (
        "sha256=" + hmac.new(KEY.encode(), p_raw, hashlib.sha256).hexdigest())
    probe = json.loads(p_raw)
    assert set(probe) == {"organization_id", "repository", "served_sha", "at"}
    assert (probe["organization_id"], probe["repository"], probe["served_sha"]) == (
        ORG, "hathi-labs/metorite", repo["tip"])
    assert probe["at"].endswith("Z")


def test_only_first_parent_subjects_count(repo: dict[str, Any], stub) -> None:
    """The merge brings #12 into main. Its branch commit #99 is not a
    first-parent subject, so it is not in the record."""
    state, url = stub
    _live(state, repo)
    _run(repo, url)
    refs = json.loads(state.posts[0][1])["pr_refs"]
    assert "hathi-labs/metorite#99" not in refs
    assert "hathi-labs/metorite#13" not in refs, "the number must end the subject"


ALL_THREE = ["hathi-labs/metorite#14", "hathi-labs/metorite#12", "hathi-labs/metorite#11"]


def test_the_window_starts_at_the_last_stored_record(repo: dict[str, Any], stub) -> None:
    """The newest stored record served ``mid``. The window is mid..tip, so
    #11 and #12 (in an earlier release) are not in it. A BEFORE_SHA from the
    old job changes nothing."""
    state, url = stub
    _live(state, repo)
    state.last = {"served_sha": repo["mid"]}
    got = _run(repo, url, BEFORE_SHA=repo["base"])
    assert got.returncode == 0, got.stderr
    body = json.loads(state.posts[0][1])
    assert body["base_sha"] == repo["mid"]
    assert body["pr_refs"] == ["hathi-labs/metorite#14"]
    assert "starts at the last stored record" in got.stdout


def test_an_old_stored_record_keeps_a_lost_release(repo: dict[str, Any], stub) -> None:
    """The release that served ``mid`` stored no record, so the newest stored
    record is ``base``. The window reaches back to base: #11 and #12 of the
    lost release are in this record."""
    state, url = stub
    _live(state, repo)
    state.last = {"served_sha": repo["base"]}
    _run(repo, url, BEFORE_SHA=repo["mid"])
    body = json.loads(state.posts[0][1])
    assert body["base_sha"] == repo["base"]
    assert body["pr_refs"] == ALL_THREE


@pytest.mark.parametrize("case", [
    "null", "no_key", "404", "401", "500", "no_answer", "not_in_clone", "not_a_sha", "html"])
def test_no_stored_base_takes_the_last_72_hours(repo: dict[str, Any], stub, case) -> None:
    state, url = stub
    _live(state, repo)
    env: dict[str, str] = {}
    if case == "null":
        state.last = {"served_sha": None}
    elif case == "no_key":
        state.last = {}
    elif case in ("404", "401", "500"):
        state.last_code = int(case)
    elif case == "no_answer":
        env["RELEASE_LAST_URL"] = f"{_dead_url()}/releases/last"
    elif case == "not_in_clone":
        state.last = {"served_sha": "f" * 40}
    elif case == "not_a_sha":
        state.last = {"served_sha": "not-a-sha"}
    else:
        state.last = "<html>"
    got = _run(repo, url, **env)
    assert got.returncode == 0, got.stderr
    assert len(state.posts) == 1, got.stdout
    body = json.loads(state.posts[0][1])
    assert body["base_sha"] is None
    assert body["pr_refs"] == ALL_THREE


def test_an_empty_range_never_posts_an_empty_list(repo: dict[str, Any], stub) -> None:
    """A re-run after a red deploy: the box already serves the release, so
    the old BEFORE_SHA equals the served commit, and a stub that answers the
    served commit itself is no base either. The record takes the last 72
    hours, never ``[]``."""
    state, url = stub
    _live(state, repo)
    state.last = {"served_sha": repo["tip"]}
    got = _run(repo, url, BEFORE_SHA=repo["tip"])
    assert got.returncode == 0, got.stderr
    body = json.loads(state.posts[0][1])
    assert body["base_sha"] is None
    assert body["pr_refs"] == ALL_THREE


def _argv_spies(where: Path, log: Path) -> str:
    """A bin folder of wrappers that write their argv to ``log``, one line a
    call, and then run the real tool."""
    bindir = where.parent / "spybin"
    bindir.mkdir(exist_ok=True)
    for tool in ("python3", "curl", "jq", "openssl", "git", "sed", "awk", "date", "mktemp"):
        real = shutil.which(tool)
        if real is None:
            continue
        fake = bindir / tool
        fake.write_text(
            "#!/bin/bash\n"
            f"printf '%s ' {tool} \"$@\" >> '{log}'\n"
            f"printf '\\n' >> '{log}'\n"
            f"exec '{real}' \"$@\"\n",
            encoding="utf-8",
        )
        fake.chmod(0o755)
    return str(bindir)


def test_the_key_never_enters_an_argv(repo: dict[str, Any], stub, tmp_path: Path) -> None:
    """Every external tool of the script runs under a wrapper that records its
    argv. The key is in none of them, python3 signs, openssl never runs, and
    the signatures still match the posted bytes."""
    state, url = stub
    _live(state, repo)
    state.last = {"served_sha": repo["base"]}
    log = tmp_path / "argv.log"
    spies = _argv_spies(repo["path"], log)
    got = _run(repo, url, PATH=f"{spies}:{os.environ['PATH']}")
    assert got.returncode == 0, got.stderr
    assert "Release record posted" in got.stdout, got.stdout
    calls = log.read_text(encoding="utf-8").splitlines()
    assert any(c.startswith("python3 ") for c in calls), calls
    assert any(c.startswith("curl ") for c in calls), calls
    assert not any(c.startswith("openssl ") for c in calls), calls
    assert not [c for c in calls if KEY in c]
    for headers, raw in [*state.probes, *state.posts]:
        assert headers["x-metorite-signature"] == (
            "sha256=" + hmac.new(KEY.encode(), raw, hashlib.sha256).hexdigest())


def test_the_script_has_no_key_in_a_command_line() -> None:
    """The source half of D10: no ``-hmac`` and no ``$METORITE_RELEASE_KEY``
    as an argument. The one use is an env assignment for python3."""
    source = SCRIPT.read_text(encoding="utf-8")
    assert "-hmac" not in source and "openssl" not in source.split("set -euo pipefail")[1]
    uses = [ln.strip() for ln in source.splitlines()
            if "$METORITE_RELEASE_KEY" in ln and not ln.lstrip().startswith("#")]
    assert sorted(uses) == sorted([
        'if [ -z "$METORITE_RELEASE_KEY" ] || [ -z "$METORITE_RELEASE_ORG" ]; then',
        'METORITE_RELEASE_KEY="$METORITE_RELEASE_KEY" python3 -I -c \'',
    ]), uses


@pytest.mark.parametrize("version", [
    {"sha": "BASE", "applied_sha": "TIP"},
    {"sha": "TIP", "applied_sha": "BASE"},
    {"sha": "TIP", "applied_sha": None},
    {"sha": None, "applied_sha": None},
])
def test_no_post_while_the_release_is_not_live(repo: dict[str, Any], stub, version) -> None:
    state, url = stub
    names = {"BASE": repo["base"], "TIP": repo["tip"], None: None}
    state.version = {k: names[v] for k, v in version.items()}
    got = _run(repo, url, RELEASE_VERSION_TRIES="2")
    assert got.returncode == 0
    assert "::warning title=Release record::/version does not show" in got.stdout
    assert state.posts == []


@pytest.mark.parametrize(("code", "words"), [
    (404, "answered 404"), (401, "answered 401"), (500, "answered HTTP 500"),
    (503, "answered HTTP 503")])
def test_each_fault_exits_0_with_a_warning(repo: dict[str, Any], stub, code, words) -> None:
    state, url = stub
    _live(state, repo)
    state.code = code
    got = _run(repo, url)
    assert got.returncode == 0
    assert "::warning title=Release record::" in got.stdout and words in got.stdout
    # A 5xx tries three times, a 4xx once.
    assert len(state.posts) == (3 if code >= 500 else 1)


def test_no_answer_exits_0_with_a_warning(repo: dict[str, Any], stub) -> None:
    state, url = stub
    _live(state, repo)
    got = _run(repo, url, RELEASE_RECORD_URL=f"{_dead_url()}/releases")
    assert got.returncode == 0
    assert "answered HTTP 000" in got.stdout


def test_a_crash_inside_the_script_still_exits_0(repo: dict[str, Any], stub) -> None:
    """A ``jq`` that fails stops the script under ``set -e``. The EXIT trap
    turns that into a warning and exit 0, and nothing is posted."""
    state, url = stub
    _live(state, repo)
    got = _run(repo, url, PATH=f"{_jq_that_fails(repo['path'])}:{os.environ['PATH']}")
    assert got.returncode == 0
    assert "stopped on a fault" in got.stdout
    assert state.posts == []


def _jq_that_fails(where: Path) -> str:
    bindir = where.parent / "bin"
    bindir.mkdir(exist_ok=True)
    fake = bindir / "jq"
    fake.write_text("#!/usr/bin/env bash\nexit 5\n", encoding="utf-8")
    fake.chmod(0o755)
    return str(bindir)


def _pr_numbers(lines: list[str]) -> list[str]:
    got = subprocess.run(
        ["bash", "-c", 'source "$1"; pr_numbers', "_", str(SCRIPT)],
        input="\n".join(lines) + "\n", text=True, capture_output=True, timeout=60, check=True,
    )
    return got.stdout.split()


def test_the_pr_parse_takes_only_a_number_that_ends_the_subject() -> None:
    assert _pr_numbers([
        "Fix the login (#12)",
        "Merge pull request #13 from x/y",
        "Thing (#14) and more",
        "Again (#12)",
        "Zero (#0)",
        "Spaces after (#15)   ",
        "SW-72 (task 4251): the record (HIGH) (#3040)",
        "Not a number (#12a)",
    ]) == ["12", "15", "3040"]


def test_the_pr_parse_caps_the_list_at_500() -> None:
    got = _pr_numbers([f"Change {n} (#{n})" for n in range(1, 701)])
    assert len(got) == 500
    assert got[0] == "1" and got[-1] == "500"


def test_the_script_passes_shellcheck() -> None:
    if shutil.which("shellcheck") is None:
        pytest.skip("shellcheck is not installed")
    got = subprocess.run(["shellcheck", "-x", str(SCRIPT)], cwd=ROOT, text=True,
                         capture_output=True, timeout=60, check=False)
    assert got.returncode == 0, got.stdout
