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
"""

from __future__ import annotations

import hashlib
import hmac
import http.server
import json
import os
import shutil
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
    or shutil.which("jq") is None or shutil.which("openssl") is None,
    reason="needs bash, git, jq and openssl",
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
    assert post["env"]["BEFORE_SHA"] == "${{ needs.deploy.outputs.before_sha }}"
    assert post["env"]["METORITE_RELEASE_KEY"] == "${{ secrets.METORITE_RELEASE_KEY }}"
    assert post["env"]["METORITE_RELEASE_ORG"] == "${{ vars.METORITE_RELEASE_ORG }}"
    assert "git fetch -q --no-tags origin main" in post["run"]
    assert "bash scripts/post_release_record.sh" in post["run"]
    # A release commit from before SW-72 has no script: a notice, and green.
    assert "if [ ! -f scripts/post_release_record.sh ]; then" in post["run"]


def test_the_deploy_job_gives_stale_and_before_sha(jobs: dict[str, Any]) -> None:
    deploy = jobs["deploy"]
    assert deploy["outputs"]["stale"] == "${{ steps.stale.outputs.stale }}"
    assert deploy["outputs"]["before_sha"] == "${{ steps.before.outputs.before_sha }}"
    ids = [s.get("id") for s in deploy["steps"]]
    assert ids.index("stale") < ids.index("before") < ids.index("deploy")
    before = deploy["steps"][ids.index("before")]
    assert before["if"] == "${{ steps.stale.outputs.stale != 'true' }}"
    assert "continue-on-error" not in before, "the step cannot fail: it ends in an echo"
    assert '"$GATEWAY_URL/version"' in before["run"] and "json_field sha" in before["run"]
    assert '|| before=""' in before["run"]


# ── The script ──────────────────────────────────────────────────────────────


class _Stub:
    """The answers of the stub server, and what it saw."""

    def __init__(self) -> None:
        self.version: dict[str, Any] = {}
        self.code = 201
        self.posts: list[tuple[dict[str, str], bytes]] = []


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
            state.posts.append(({k.lower(): v for k, v in self.headers.items()}, raw))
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


def _git(repo: Path, *args: str) -> str:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t.test",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t.test"}
    return subprocess.run(["git", *args], cwd=repo, env=env, check=True, text=True,
                          capture_output=True).stdout.strip()


@pytest.fixture
def repo(tmp_path: Path) -> dict[str, Any]:
    """A main line: base, then #11, a merged branch (#12, its own commit #99),
    a subject with no number, #13 not at the end, and #14 as the tip."""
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
    _git(r, "commit", "-q", "--allow-empty", "-m", "No number here")
    _git(r, "commit", "-q", "--allow-empty", "-m", "Tidy (#13) and more")
    release = _git(r, "rev-parse", "HEAD")
    _git(r, "commit", "-q", "--allow-empty", "-m", "The tip (#14)")
    tip = _git(r, "rev-parse", "HEAD")
    return {"path": r, "base": base, "release": release, "tip": tip}


def _run(repo: dict[str, Any], url: str, **env: str) -> subprocess.CompletedProcess[str]:
    full = {
        "PATH": os.environ["PATH"], "HOME": os.environ.get("HOME", "/tmp"),
        "GATEWAY_URL": url, "RELEASE_RECORD_URL": f"{url}/releases",
        "METORITE_RELEASE_KEY": KEY, "METORITE_RELEASE_ORG": ORG,
        "RELEASE_SHA": repo["release"], "BEFORE_SHA": repo["base"],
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


def _before_step(jobs: dict[str, Any]) -> str:
    return next(s for s in jobs["deploy"]["steps"] if s.get("id") == "before")["run"]


@pytest.mark.parametrize(("answer", "want"), [
    ({"sha": "a" * 40}, "a" * 40),
    ({"sha": "not-a-sha"}, ""),
    ({}, ""),
    (None, ""),
])
def test_the_before_step_never_fails(jobs: dict[str, Any], stub, tmp_path: Path,
                                     answer: Any, want: str) -> None:
    """The step of the deploy job writes ``before_sha`` and exits 0, with an
    answer, with a bad one and with none."""
    state, url = stub
    if answer is None:
        url = "http://127.0.0.1:9"
    else:
        state.version = answer
    out = tmp_path / "github_output"
    got = subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", _before_step(jobs)], cwd=ROOT, text=True,
                         capture_output=True, timeout=60, check=False,
                         env={"PATH": os.environ["PATH"], "HOME": str(tmp_path),
                              "GATEWAY_URL": url, "GITHUB_OUTPUT": str(out)})
    assert got.returncode == 0, got.stderr
    assert out.read_text(encoding="utf-8") == f"before_sha={want}\n"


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


def test_only_first_parent_subjects_count(repo: dict[str, Any], stub) -> None:
    """The merge brings #12 into main. Its branch commit #99 is not a
    first-parent subject, so it is not in the record."""
    state, url = stub
    _live(state, repo)
    _run(repo, url)
    refs = json.loads(state.posts[0][1])["pr_refs"]
    assert "hathi-labs/metorite#99" not in refs
    assert "hathi-labs/metorite#13" not in refs, "the number must end the subject"


def test_no_before_sha_takes_the_last_72_hours(repo: dict[str, Any], stub) -> None:
    state, url = stub
    _live(state, repo)
    for before in ("", "f" * 40, "not-a-sha"):
        state.posts.clear()
        got = _run(repo, url, BEFORE_SHA=before)
        assert got.returncode == 0, got.stderr
        body = json.loads(state.posts[0][1])
        assert body["base_sha"] is None
        assert body["pr_refs"] == ["hathi-labs/metorite#14", "hathi-labs/metorite#12",
                                   "hathi-labs/metorite#11"]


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
    got = _run(repo, url, RELEASE_RECORD_URL="http://127.0.0.1:9/releases")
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
