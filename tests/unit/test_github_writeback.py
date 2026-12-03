"""WS-SF SF-8a — the write-back to GitHub issues: the renderer, the sender, the gate.

Spec: ``project-docs/specs/software_factory.md`` §4.3.1 to §4.3.3 (task 4315).
Code: ``gateway/github_writeback.py``.

Hermetic. A fake GitHub replaces the one HTTP door (``github_app.call``), so
the real ``installation_call`` runs, and it answers with recorded payloads in
the shape of GitHub's REST answers. ``httpx.AsyncClient`` raises in every
test, so no test reaches ``api.github.com``. The ledger is a dict here. The
R8 half (``test_github_writeback_r8.py``) runs the same handler against a real
Postgres.

The "Done when" list of §4.3.3, and the tests that hold each item:

1. Each step -> ``test_each_step_posts_its_fixed_words``.
2. The edit on retry -> ``test_a_second_send_edits_the_stored_comment``.
3. The crash window -> ``test_a_retry_with_no_ledger_row_finds_the_marker_and_edits``.
4. No private text -> ``test_no_private_text_reaches_a_body``.
5. The close on Live -> ``test_live_closes_the_issue``.
6. The installation token only -> ``test_the_installation_token_is_the_only_credential``
   and ``test_the_module_names_no_legacy_token_reader``.
7. The flag is off by default -> ``test_the_flag_is_off_by_default_*``.

R7, the mutations. Each one turns a test here red:

* **W1** ``_find_marked`` skipped -> the crash window test (a second POST).
* **W2** a 403 retries -> ``test_a_refusal_skips_with_no_retry``.
* **W3** ``_checked`` tests ``REFUSED`` before ``rate_limited`` ->
  ``test_a_rate_limit_retries`` (the 403 rate limit case).
* **W4** ``release_slot`` rounds to the same day before 05:30 ->
  ``test_the_slot_before_0530_is_2130_of_the_day_before``.
* **W5** the order check removed -> ``test_a_step_after_live_posts_nothing``.
* **W6** ``send_step`` calls ``github.token_or_none`` -> the source fence.
"""

from __future__ import annotations

import ast
import copy
import json
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.settings import Settings
from gateway import github_sync
from gateway import github_writeback as wb
from gateway.connections import github as github_connection
from gateway.connections import github_app
from gateway.jobs import queue, worker

_ROOT = Path(__file__).resolve().parents[2]
_MODULE = _ROOT / "apps/services/gateway/gateway/github_writeback.py"

ORG = "11111111-1111-1111-1111-111111111111"
REPO = "acme/widgets"
REPO_ID = 4242
ISSUE = 77
INSTALLATION = 9001
TOKEN = "ghs_installation_token_sf8"
SLUG = "metorite"
LIVE_AT = datetime(2026, 11, 30, 14, 2, tzinfo=UTC)

#: Recorded from the shape of GitHub's REST answer to
#: ``POST /repos/{owner}/{repo}/issues/{n}/comments`` by an App
#: (docs.github.com, "Create an issue comment", 2022-11-28).
RECORDED_COMMENT: dict[str, Any] = {
    "id": 1,
    "node_id": "IC_kwDOAAABc84AAAAB",
    "url": "https://api.github.com/repos/acme/widgets/issues/comments/1",
    "html_url": "https://github.com/acme/widgets/issues/77#issuecomment-1",
    "body": "",
    "user": {"login": "metorite[bot]", "id": 151000001, "type": "Bot",
             "site_admin": False},
    "created_at": "2026-11-30T14:05:00Z",
    "updated_at": "2026-11-30T14:05:00Z",
    "issue_url": "https://api.github.com/repos/acme/widgets/issues/77",
    "author_association": "NONE",
    "performed_via_github_app": {"id": 900001, "slug": "metorite", "name": "Metorite"},
}

#: The same shape for a comment that a person wrote.
RECORDED_PERSON_COMMENT: dict[str, Any] = {
    **RECORDED_COMMENT,
    "user": {"login": "octocat", "id": 583231, "type": "User", "site_admin": False},
    "author_association": "OWNER",
    "performed_via_github_app": None,
}

#: The shape of GitHub's answer to ``PATCH /repos/{owner}/{repo}/issues/{n}``.
RECORDED_ISSUE: dict[str, Any] = {
    "id": 2001, "number": ISSUE, "state": "closed", "state_reason": "completed",
    "title": "a title that the fake never reads", "locked": False,
}


class FakeGitHub:
    """A GitHub of one repo, at the level of the HTTP door."""

    def __init__(self) -> None:
        self.comments: dict[int, dict[str, Any]] = {}
        self.calls: list[dict[str, Any]] = []
        self.issue_state = "open"
        self.next_id = 5000
        self.force: dict[tuple[str, str], tuple[int, dict[str, str]]] = {}

    def add(self, body: str, recorded: dict[str, Any] = RECORDED_COMMENT) -> int:
        self.next_id += 1
        item = copy.deepcopy(recorded)
        item["id"] = self.next_id
        item["body"] = body
        self.comments[self.next_id] = item
        return self.next_id

    def posts(self) -> list[dict[str, Any]]:
        return [c for c in self.calls if c["method"] == "POST"]

    def patches(self) -> list[dict[str, Any]]:
        return [c for c in self.calls if c["method"] == "PATCH"]

    async def call(self, method: str, path: str, *, auth: str | None = None,
                   json_body: Any = None, form: Any = None,
                   base: str = github_app.API_BASE, accept: str | None = None) -> github_app.Answer:
        self.calls.append({"method": method, "path": path, "auth": auth,
                           "json": copy.deepcopy(json_body), "base": base})
        assert base == github_app.API_BASE
        prefix = f"/repos/{REPO}/issues"
        verb = "list" if method == "GET" else (
            "post" if method == "POST" else (
                "edit" if "/comments/" in path else "close"))
        forced = self.force.get((verb, method))
        if forced is not None:
            status, headers = forced
            return github_app.Answer(status=status, body={"message": "forced"}, headers=headers)
        if method == "GET" and path.startswith(f"{prefix}/{ISSUE}/comments?"):
            page = int(path.rsplit("page=", 1)[1])
            items = list(self.comments.values())[(page - 1) * 100: page * 100]
            return github_app.Answer(status=200, body=copy.deepcopy(items))
        if method == "POST" and path == f"{prefix}/{ISSUE}/comments":
            cid = self.add(json_body["body"])
            return github_app.Answer(status=201, body=copy.deepcopy(self.comments[cid]))
        if method == "PATCH" and path.startswith(f"{prefix}/comments/"):
            cid = int(path.rsplit("/", 1)[1])
            if cid not in self.comments:
                return github_app.Answer(status=404, body={"message": "Not Found"})
            self.comments[cid]["body"] = json_body["body"]
            return github_app.Answer(status=200, body=copy.deepcopy(self.comments[cid]))
        if method == "PATCH" and path == f"{prefix}/{ISSUE}":
            self.issue_state = json_body["state"]
            return github_app.Answer(status=200, body=copy.deepcopy(RECORDED_ISSUE))
        return github_app.Answer(status=500, body=None)


class FakeLedger:
    """The ledger rows of one org, keyed ``(repo_id, issue, step)``."""

    def __init__(self) -> None:
        self.rows: dict[tuple[int, int, str], tuple[int | None, str]] = {}
        self.settled = 0
        self.given_up: list[str] = []
        #: SF-8b: the repo row at send time. ``None`` means off or gone.
        self.repos: dict[int, str | None] = {}


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    """No test may open a socket to GitHub."""
    import httpx

    class _Refuse:
        def __init__(self, *a: Any, **k: Any) -> None:
            raise AssertionError("a test reached for the network")

    monkeypatch.setattr(httpx, "AsyncClient", _Refuse)


@pytest.fixture
def on(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "github_app_enabled", True)
    monkeypatch.setattr(s, "github_app_orgs", "*")
    monkeypatch.setattr(s, "github_writeback_orgs", ORG)
    monkeypatch.setattr(s, "github_app_slug", SLUG)
    return s


@pytest.fixture
def gh(monkeypatch):
    fake = FakeGitHub()
    monkeypatch.setattr(github_app, "call", fake.call)

    async def _token(installation_id: int, *, now: Any = None) -> str:
        assert installation_id == INSTALLATION
        return TOKEN

    async def _refuse(*a: Any, **k: Any) -> Any:
        raise AssertionError("a legacy or App-level credential was asked for")

    monkeypatch.setattr(github_app, "installation_token", _token)
    monkeypatch.setattr(github_app, "app_call", _refuse)
    monkeypatch.setattr(github_connection, "token_or_none", _refuse)
    monkeypatch.setattr(github_connection, "token_for_org", _refuse)
    return fake


@pytest.fixture
def ledger(monkeypatch):
    led = FakeLedger()

    async def _installation(org: str) -> int | None:
        assert org == ORG
        return INSTALLATION

    async def _read(org: str, facts: dict[str, Any]) -> dict[str, tuple[int | None, str]]:
        out = {}
        for step in (facts["step"], wb.STEP_LIVE):
            key = (facts["repo_id"], facts["issue_number"], step)
            if key in led.rows:
                out[step] = led.rows[key]
        return out

    async def _record(org: str, claim: Any, facts: dict[str, Any],
                      comment_id: int | None, state: str) -> bool:
        key = (facts["repo_id"], facts["issue_number"], facts["step"])
        old = led.rows.get(key, (None, ""))[0]
        led.rows[key] = (comment_id if comment_id is not None else old, state)
        return True

    async def _settle(org: str, claim: Any) -> None:
        led.settled += 1

    async def _repo_on(org: str, repo_id: int) -> str | None:
        return led.repos.get(repo_id, REPO)

    monkeypatch.setattr(github_sync, "installation_of_org", _installation)
    monkeypatch.setattr(wb, "_repo_on", _repo_on)
    monkeypatch.setattr(wb, "_ledger", _read)
    monkeypatch.setattr(wb, "_record", _record)
    monkeypatch.setattr(wb, "_settle", _settle)
    return led


def _claim(payload: dict[str, Any], attempts: int = 1) -> queue.Claim:
    return queue.Claim(id="job-1", organization_id=ORG, kind=wb.KIND, payload=payload,
                       attempts=attempts, max_attempts=5, token="tok-1")


def _payload(step: str, **over: Any) -> dict[str, Any]:
    payload = wb.build_payload(
        repo_id=REPO_ID, full_name=REPO, writeback_enabled=True, issue_number=ISSUE,
        step=step, **over)
    return payload


# ── The renderer ────────────────────────────────────────────────────────────


def test_the_renderer_writes_the_fixed_words_of_each_step() -> None:
    m = wb.marker
    assert wb.render("triaged", full_name=REPO, verdict="duplicate",
                     duplicate_of="acme/widgets#12") == (
        f"Triaged in Metorite: a duplicate of #12.\n\n{m('triaged')}")
    assert wb.render("triaged", full_name=REPO, verdict="duplicate",
                     duplicate_of="Acme/Widgets#12").startswith(
        "Triaged in Metorite: a duplicate of #12.")
    assert wb.render("triaged", full_name=REPO, verdict="duplicate",
                     duplicate_of="other/repo#12") == (
        f"Triaged in Metorite: a duplicate of a known issue.\n\n{m('triaged')}")
    assert wb.render("triaged", full_name=REPO, verdict="duplicate") == (
        f"Triaged in Metorite: a duplicate of a known issue.\n\n{m('triaged')}")
    for verdict in ("related", "new", None):
        assert wb.render("triaged", full_name=REPO, verdict=verdict) == (
            f"Triaged in Metorite: planned.\n\n{m('triaged')}")
    assert wb.render("in_progress", full_name=REPO) == (
        f"In progress in Metorite.\n\n{m('in_progress')}")
    assert wb.render("live", full_name=REPO, live_at=LIVE_AT,
                     pr_ref="acme/widgets#501") == (
        "Fixed. Live in the 13:30 UTC release of 2026-11-30.\n\n"
        "The fix: https://github.com/acme/widgets/pull/501\n\n<!-- metorite:sf8:live -->")
    assert wb.render("live", full_name=REPO, live_at=LIVE_AT,
                     pr_ref="hathi-labs/metorite#501") == (
        "Fixed. Live in the 13:30 UTC release of 2026-11-30.\n\n<!-- metorite:sf8:live -->")


def test_no_body_links_to_a_metorite_page() -> None:
    for step in wb.STEPS:
        body = wb.render(step, full_name=REPO, verdict="duplicate",
                         duplicate_of="acme/widgets#3", live_at=LIVE_AT,
                         pr_ref="acme/widgets#9")
        assert "metorite.com" not in body and "/projects" not in body


def test_the_renderer_refuses_a_bad_step_or_a_live_with_no_time() -> None:
    with pytest.raises(ValueError):
        wb.render("closed", full_name=REPO)
    with pytest.raises(ValueError):
        wb.render("live", full_name=REPO)
    with pytest.raises(ValueError):
        wb.render("triaged", full_name="not a repo")


@pytest.mark.parametrize(("at", "slot"), [
    (datetime(2026, 11, 30, 5, 30, tzinfo=UTC), datetime(2026, 11, 30, 5, 30, tzinfo=UTC)),
    (datetime(2026, 11, 30, 13, 29, 59, tzinfo=UTC), datetime(2026, 11, 30, 5, 30, tzinfo=UTC)),
    (datetime(2026, 11, 30, 13, 30, tzinfo=UTC), datetime(2026, 11, 30, 13, 30, tzinfo=UTC)),
    (datetime(2026, 11, 30, 21, 29, tzinfo=UTC), datetime(2026, 11, 30, 13, 30, tzinfo=UTC)),
    (datetime(2026, 11, 30, 23, 59, tzinfo=UTC), datetime(2026, 11, 30, 21, 30, tzinfo=UTC)),
])
def test_the_release_slot_rounds_down(at: datetime, slot: datetime) -> None:
    assert wb.release_slot(at) == slot


def test_the_slot_before_0530_is_2130_of_the_day_before() -> None:
    assert wb.release_slot(datetime(2026, 12, 1, 5, 29, tzinfo=UTC)) == datetime(
        2026, 11, 30, 21, 30, tzinfo=UTC)
    assert wb.release_slot(datetime(2026, 1, 1, 0, 0, tzinfo=UTC)) == datetime(
        2025, 12, 31, 21, 30, tzinfo=UTC)
    # The date in the body is the date of the slot, not of live_at.
    body = wb.render("live", full_name=REPO, live_at=datetime(2026, 12, 1, 3, 0, tzinfo=UTC))
    assert body.startswith("Fixed. Live in the 21:30 UTC release of 2026-11-30.")
    # A time with another offset is read in UTC: 09:00 at +05:30 is 03:30 UTC.
    ist = timezone(timedelta(hours=5, minutes=30))
    assert wb.release_slot(datetime(2026, 12, 1, 9, 0, tzinfo=ist)) == datetime(
        2026, 11, 30, 21, 30, tzinfo=UTC)
    with pytest.raises(ValueError):
        wb.release_slot(datetime(2026, 12, 1, 9, 0))


# ── 1. Each step ────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("step", "over", "words"), [
    ("triaged", {"verdict": "new"}, "Triaged in Metorite: planned."),
    ("triaged", {"verdict": "duplicate", "duplicate_of": "acme/widgets#12"},
     "Triaged in Metorite: a duplicate of #12."),
    ("in_progress", {}, "In progress in Metorite."),
    ("live", {"live_at": LIVE_AT}, "Fixed. Live in the 13:30 UTC release of 2026-11-30."),
])
async def test_each_step_posts_its_fixed_words(on, gh, ledger, step, over, words) -> None:
    await wb.send_step(ORG, _payload(step, **over), _claim({}))
    posts = gh.posts()
    assert len(posts) == 1
    assert posts[0]["path"] == f"/repos/{REPO}/issues/{ISSUE}/comments"
    assert posts[0]["json"]["body"].startswith(words)
    assert posts[0]["json"]["body"].endswith(wb.marker(step))
    cid, state = ledger.rows[(REPO_ID, ISSUE, step)]
    assert state == "posted" and cid in gh.comments
    assert ledger.settled == 1


# ── 2. The edit on retry ────────────────────────────────────────────────────


async def test_a_second_send_edits_the_stored_comment(on, gh, ledger) -> None:
    await wb.send_step(ORG, _payload("in_progress"), _claim({}))
    cid = ledger.rows[(REPO_ID, ISSUE, "in_progress")][0]
    gh.calls.clear()
    await wb.send_step(ORG, _payload("in_progress"), _claim({}, attempts=2))
    assert gh.posts() == []
    assert [c["path"] for c in gh.patches()] == [f"/repos/{REPO}/issues/comments/{cid}"]
    # The edit reads no comment list: the ledger names the comment.
    assert [c for c in gh.calls if c["method"] == "GET"] == []
    assert len(gh.comments) == 1


# ── 3. The crash window ─────────────────────────────────────────────────────


async def test_a_retry_with_no_ledger_row_finds_the_marker_and_edits(on, gh, ledger) -> None:
    gh.add("Some talk.", RECORDED_PERSON_COMMENT)
    cid = gh.add(wb.render("in_progress", full_name=REPO))
    await wb.send_step(ORG, _payload("in_progress"), _claim({}, attempts=2))
    assert gh.posts() == []
    assert [c["path"] for c in gh.patches()] == [f"/repos/{REPO}/issues/comments/{cid}"]
    assert ledger.rows[(REPO_ID, ISSUE, "in_progress")] == (cid, "posted")


async def test_a_marker_that_a_person_wrote_is_not_the_app_s_comment(on, gh, ledger) -> None:
    gh.add(f"I quote it: {wb.marker('in_progress')}", RECORDED_PERSON_COMMENT)
    await wb.send_step(ORG, _payload("in_progress"), _claim({}))
    assert len(gh.posts()) == 1
    assert gh.patches() == []


async def test_the_marker_of_another_step_is_not_this_step(on, gh, ledger) -> None:
    gh.add(wb.render("triaged", full_name=REPO))
    await wb.send_step(ORG, _payload("in_progress"), _claim({}))
    assert len(gh.posts()) == 1


async def test_the_marker_search_reads_the_next_page(on, gh, ledger) -> None:
    for _ in range(100):
        gh.add("talk", RECORDED_PERSON_COMMENT)
    cid = gh.add(wb.render("in_progress", full_name=REPO))
    await wb.send_step(ORG, _payload("in_progress"), _claim({}))
    assert gh.posts() == []
    assert [c["path"] for c in gh.patches()] == [f"/repos/{REPO}/issues/comments/{cid}"]


# ── 4. No private text ──────────────────────────────────────────────────────


async def test_no_private_text_reaches_a_body(on, gh, ledger) -> None:
    sentinels = {"title": "SENTINEL-TITLE-7f3a", "description": "SENTINEL-DESC-91bc",
                 "private_notes": "SENTINEL-PRIVATE-c0de",
                 "custom_fields": {"secret": "SENTINEL-FIELD-55aa"}}
    for step, over in (("triaged", {"verdict": "duplicate", "duplicate_of": "acme/widgets#4"}),
                       ("in_progress", {}),
                       ("live", {"live_at": LIVE_AT, "pr_ref": "acme/widgets#9"})):
        payload = {**_payload(step, **over), **sentinels}
        await wb.send_step(ORG, payload, _claim({}))
    sent = json.dumps([c["json"] for c in gh.calls])
    assert len(gh.posts()) == 3
    for value in ("SENTINEL-TITLE-7f3a", "SENTINEL-DESC-91bc", "SENTINEL-PRIVATE-c0de",
                  "SENTINEL-FIELD-55aa"):
        assert value not in sent
    assert wb.parse_payload({**_payload("in_progress"), **sentinels}) is not None
    assert "title" not in wb.parse_payload({**_payload("in_progress"), **sentinels})


def test_the_payload_builder_takes_no_text_argument() -> None:
    with pytest.raises(TypeError):
        wb.build_payload(repo_id=REPO_ID, full_name=REPO, writeback_enabled=True,
                         issue_number=ISSUE, step="triaged", title="x")  # type: ignore[call-arg]


# ── 5. The close on Live ────────────────────────────────────────────────────


async def test_live_closes_the_issue(on, gh, ledger) -> None:
    await wb.send_step(ORG, _payload("live", live_at=LIVE_AT), _claim({}))
    closes = [c for c in gh.patches() if c["path"] == f"/repos/{REPO}/issues/{ISSUE}"]
    assert closes == [{"method": "PATCH", "path": f"/repos/{REPO}/issues/{ISSUE}",
                       "auth": f"Bearer {TOKEN}",
                       "json": {"state": "closed", "state_reason": "completed"},
                       "base": github_app.API_BASE}]
    assert gh.issue_state == "closed"
    # The ledger row is written before the close, so a failed close edits on retry.
    assert gh.calls.index(closes[0]) > gh.calls.index(gh.posts()[0])


async def test_no_other_step_closes_the_issue(on, gh, ledger) -> None:
    await wb.send_step(ORG, _payload("triaged", verdict="new"), _claim({}))
    await wb.send_step(ORG, _payload("in_progress"), _claim({}))
    assert gh.issue_state == "open"
    assert gh.patches() == []


async def test_a_failed_close_retries_and_the_retry_edits(on, gh, ledger) -> None:
    gh.force[("close", "PATCH")] = (502, {})
    with pytest.raises(wb.WritebackRetry):
        await wb.send_step(ORG, _payload("live", live_at=LIVE_AT), _claim({}))
    assert ledger.rows[(REPO_ID, ISSUE, "live")][1] == "posted"
    del gh.force[("close", "PATCH")]
    await wb.send_step(ORG, _payload("live", live_at=LIVE_AT), _claim({}, attempts=2))
    assert len(gh.posts()) == 1
    assert gh.issue_state == "closed"


# ── 6. The installation token is the only credential ───────────────────────


async def test_the_installation_token_is_the_only_credential(on, gh, ledger) -> None:
    gh.add(wb.render("triaged", full_name=REPO))
    await wb.send_step(ORG, _payload("triaged", verdict="new"), _claim({}))
    await wb.send_step(ORG, _payload("in_progress"), _claim({}))
    await wb.send_step(ORG, _payload("live", live_at=LIVE_AT), _claim({}))
    assert gh.calls
    assert {c["auth"] for c in gh.calls} == {f"Bearer {TOKEN}"}
    assert {c["base"] for c in gh.calls} == {github_app.API_BASE}


async def test_an_org_with_no_app_installation_gets_no_write(on, gh, ledger, monkeypatch) -> None:
    async def _none(org: str) -> None:
        return None

    monkeypatch.setattr(github_sync, "installation_of_org", _none)
    await wb.send_step(ORG, _payload("in_progress"), _claim({}))
    assert gh.calls == []
    assert ledger.rows == {}
    assert ledger.settled == 1


def _names(source: str) -> set[str]:
    out: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Name):
            out.add(node.id)
        elif isinstance(node, ast.Attribute):
            out.add(node.attr)
        elif isinstance(node, ast.alias):
            out.add(node.name.rsplit(".", 1)[-1])
            if node.asname:
                out.add(node.asname)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            out.add(node.value)
    return out


#: The names that the write-back must never use: the two legacy token readers
#: (they can give a token that a member holds), and the App-level calls that
#: skip the installation token.
_FORBIDDEN = ("token_or_none", "token_for_org", "app_call", "app_jwt", "load_credential")


def test_the_module_names_no_legacy_token_reader() -> None:
    source = _MODULE.read_text(encoding="utf-8")
    assert not set(_FORBIDDEN) & _names(source)
    # Text too, so a getattr with a string or a comment that invites it is caught.
    code = "\n".join(line.split("#", 1)[0] for line in source.splitlines())
    for name in ("token_or_none", "token_for_org"):
        assert name not in code
    # Each GitHub call goes through installation_call, never the bare door.
    calls = [n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name)
             and n.func.value.id == "github_app"]
    assert {c.func.attr for c in calls} <= {"installation_call", "github_app_org_allowed",
                                            "slug"}


def test_the_source_fence_sees_a_planted_name() -> None:
    assert "token_or_none" in _names("from gateway.connections.github import token_or_none")
    assert "token_for_org" in _names("x = github.token_for_org(org)")
    assert "token_or_none" in _names("getattr(github, 'token_or_none')")


# ── 7. The flag is off by default ───────────────────────────────────────────


def test_the_flag_is_off_by_default_in_settings(monkeypatch) -> None:
    monkeypatch.delenv("GITHUB_WRITEBACK_ORGS", raising=False)
    assert Settings(_env_file=None).github_writeback_orgs == ""
    assert Settings.model_fields["github_writeback_orgs"].default == ""


class _NoDB:
    """A session that fails on any statement."""

    def __init__(self) -> None:
        self.statements = 0

    async def execute(self, *a: Any, **k: Any) -> Any:
        self.statements += 1
        raise AssertionError("the enqueue wrote with the flag off")


async def test_the_flag_is_off_by_default_nothing_is_enqueued(monkeypatch) -> None:
    s = get_settings()
    monkeypatch.setattr(s, "github_app_enabled", True)
    monkeypatch.setattr(s, "github_app_orgs", "*")
    monkeypatch.setattr(s, "github_writeback_orgs", "")
    db = _NoDB()
    got = await wb.enqueue_step(db, ORG, repo_id=REPO_ID, full_name=REPO,
                                writeback_enabled=True, issue_number=ISSUE, step="in_progress")
    assert got is None and db.statements == 0


async def test_the_flag_is_off_by_default_nothing_is_sent(gh, ledger, monkeypatch) -> None:
    s = get_settings()
    monkeypatch.setattr(s, "github_app_enabled", True)
    monkeypatch.setattr(s, "github_app_orgs", "*")
    monkeypatch.setattr(s, "github_writeback_orgs", "")
    for step, over in (("triaged", {"verdict": "new"}), ("in_progress", {}),
                       ("live", {"live_at": LIVE_AT})):
        await wb.send_step(ORG, _payload(step, **over), _claim({}))
    assert gh.calls == []
    assert ledger.rows == {}
    assert ledger.settled == 3


async def test_each_gate_stops_the_enqueue(on, monkeypatch) -> None:
    db = _NoDB()
    kw = {"repo_id": REPO_ID, "full_name": REPO, "issue_number": ISSUE, "step": "in_progress"}
    # The repo did not opt in.
    assert await wb.enqueue_step(db, ORG, writeback_enabled=False, **kw) is None
    # Another org.
    assert await wb.enqueue_step(db, "22222222-2222-2222-2222-222222222222",
                                 writeback_enabled=True, **kw) is None
    # The App is off for the org.
    monkeypatch.setattr(get_settings(), "github_app_orgs", "")
    assert await wb.enqueue_step(db, ORG, writeback_enabled=True, **kw) is None
    monkeypatch.setattr(get_settings(), "github_app_enabled", False)
    monkeypatch.setattr(get_settings(), "github_app_orgs", "*")
    assert await wb.enqueue_step(db, ORG, writeback_enabled=True, **kw) is None
    assert db.statements == 0


async def test_a_repo_that_did_not_opt_in_gets_nothing_at_send(on, gh, ledger) -> None:
    payload = {**_payload("in_progress"), "writeback_enabled": False}
    await wb.send_step(ORG, payload, _claim({}))
    assert gh.calls == []


async def test_the_enqueue_queues_one_job_with_the_dedupe_key(on, monkeypatch) -> None:
    seen: list[tuple[Any, ...]] = []

    async def _enqueue(db: Any, kind: str, payload: dict[str, Any], **kw: Any) -> queue.Enqueued:
        seen.append((kind, payload, kw))
        return queue.Enqueued("job-9", True)

    monkeypatch.setattr(queue, "enqueue", _enqueue)
    got = await wb.enqueue_step(object(), ORG, repo_id=REPO_ID, full_name=REPO,
                                writeback_enabled=True, issue_number=ISSUE, step="live",
                                live_at=LIVE_AT, pr_ref="acme/widgets#5")
    assert got == queue.Enqueued("job-9", True)
    kind, payload, kw = seen[0]
    assert kind == wb.KIND
    assert kw["dedupe_key"] == f"sf8:{REPO_ID}:{ISSUE}:live"
    assert set(payload) == {"repo_id", "full_name", "writeback_enabled", "issue_number",
                            "step", "live_at", "pr_ref"}


def test_writeback_org_listed_reads_the_list(monkeypatch) -> None:
    s = get_settings()
    for value, org, want in (("", ORG, False), ("*", ORG, True), (ORG.upper(), ORG, True),
                             (f"x, {ORG}", ORG, True), ("x", ORG, False), ("*", "", False)):
        monkeypatch.setattr(s, "github_writeback_orgs", value)
        assert wb.writeback_org_listed(org) is want, (value, org)


def test_the_flag_has_one_reader() -> None:
    """Only the module and the registry name the field ``github_writeback_orgs``."""
    holders: list[str] = []
    for root in (_ROOT / "apps", _ROOT / "packages"):
        for path in root.rglob("*.py"):
            if ".venv" in path.parts or "node_modules" in path.parts:
                continue
            try:
                tree = ast.parse(path.read_text(encoding="utf-8"))
            except (SyntaxError, UnicodeDecodeError):
                continue
            for node in ast.walk(tree):
                if (isinstance(node, ast.Constant) and node.value == "github_writeback_orgs") or (
                        isinstance(node, ast.Name) and node.id == "github_writeback_orgs"):
                    holders.append(path.name)
                    break
    assert sorted(holders) == ["flag_registry.py", "github_writeback.py"]


# ── The error codes (§4.3.1 item 7) ─────────────────────────────────────────


@pytest.mark.parametrize("status", [403, 404, 410, 422])
async def test_a_refusal_skips_with_no_retry(on, gh, ledger, status) -> None:
    gh.force[("post", "POST")] = (status, {})
    await wb.send_step(ORG, _payload("in_progress"), _claim({}))
    assert ledger.rows[(REPO_ID, ISSUE, "in_progress")] == (None, "skipped")
    assert ledger.settled == 1
    # A skipped step stays skipped: the next try calls nothing.
    gh.calls.clear()
    del gh.force[("post", "POST")]
    await wb.send_step(ORG, _payload("in_progress"), _claim({}, attempts=2))
    assert gh.calls == []


@pytest.mark.parametrize(("status", "headers"), [
    (429, {}), (500, {}), (502, {}), (503, {}),
    (403, {"x-ratelimit-remaining": "0"}), (403, {"retry-after": "60"}),
])
async def test_a_rate_limit_retries(on, gh, ledger, status, headers) -> None:
    gh.force[("post", "POST")] = (status, headers)
    with pytest.raises(wb.WritebackRetry):
        await wb.send_step(ORG, _payload("in_progress"), _claim({}))
    assert ledger.rows == {}
    assert ledger.settled == 0


async def test_a_refused_list_read_skips_too(on, gh, ledger) -> None:
    gh.force[("list", "GET")] = (404, {})
    await wb.send_step(ORG, _payload("triaged", verdict="new"), _claim({}))
    assert gh.posts() == []
    assert ledger.rows[(REPO_ID, ISSUE, "triaged")] == (None, "skipped")


# ── The order (§4.3.1 item 8) ───────────────────────────────────────────────


async def test_a_step_after_live_posts_nothing(on, gh, ledger) -> None:
    await wb.send_step(ORG, _payload("live", live_at=LIVE_AT), _claim({}))
    gh.calls.clear()
    await wb.send_step(ORG, _payload("triaged", verdict="new"), _claim({}))
    await wb.send_step(ORG, _payload("in_progress"), _claim({}))
    assert gh.calls == []
    assert (REPO_ID, ISSUE, "triaged") not in ledger.rows


# ── The registry and the payload ────────────────────────────────────────────


def test_the_kind_is_a_detached_idempotent_send_with_a_policy() -> None:
    entry = worker._HANDLERS[wb.KIND]
    assert entry.mode == "detached"
    assert entry.idempotent is True
    assert entry.effect == "send"
    assert entry.policy == wb.POLICY and "GITHUB_WRITEBACK_ORGS" in wb.POLICY


async def test_a_bad_payload_gives_up(on, gh, ledger, monkeypatch) -> None:
    gave: list[str] = []

    async def _give_up(db: Any, job: Any, error: str, *, now: Any) -> bool:
        gave.append(error)
        return True

    class _Session:
        async def __aenter__(self) -> Any:
            return object()

        async def __aexit__(self, *a: Any) -> None:
            return None

    monkeypatch.setattr(queue, "give_up", _give_up)
    monkeypatch.setattr(wb, "tenant_session", lambda org: _Session())
    for bad in ({}, {**_payload("in_progress"), "step": "closed"},
                {**_payload("in_progress"), "full_name": "../x"},
                {**_payload("in_progress"), "repo_id": True},
                {**_payload("live", live_at=LIVE_AT), "live_at": "yesterday"},
                {**_payload("triaged"), "verdict": "maybe"},
                {**_payload("triaged"), "duplicate_of": "https://evil.test/x"}):
        await wb.send_step(ORG, bad, _claim({}))
    assert len(gave) == 7 and all(g.startswith("bad_payload") for g in gave)
    assert gh.calls == []


def test_build_payload_refuses_a_bad_value() -> None:
    with pytest.raises(ValueError):
        wb.build_payload(repo_id=0, full_name=REPO, writeback_enabled=True,
                         issue_number=ISSUE, step="triaged")
    with pytest.raises(ValueError):
        wb.build_payload(repo_id=REPO_ID, full_name=REPO, writeback_enabled=True,
                         issue_number=ISSUE, step="live")
