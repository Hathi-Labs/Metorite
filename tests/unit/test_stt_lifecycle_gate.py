"""Task 6836: speech-to-text asks the Console before it spends.

Spec: ``project-docs/specs/customer_console.md`` §6A.10d.

* ``stt-gate-answers``: only a 200 with ``use_ai`` true opens the gate, and only
  the Console's fixed lifecycle 403 closes it. Each other answer is "unknown".
* ``stt-gate-request``: the question carries the proven member and no body.
* ``stt-gate-unwired``: a box with no Console opens the gate only in dev.
* ``stt-gate-callers``: a file that resolves a speech provider asks the gate, or
  a named row below says why it does not yet.
"""
from __future__ import annotations

import ast
from pathlib import Path

import httpx
import pytest
from acb_auth import console_resolve
from acb_common import get_settings, job_member_scope
from acb_stt import SttAccess, stt_access

from tests.unit.test_console_resolve_transcribe import DEPLOYMENT_KEY, MEMBER, ORG_KEY, _wire

_REPO = Path(__file__).resolve().parents[2]

#: Callers that spend and do not ask yet. Remove a row when its slice lands.
NOT_YET = {
    "apps/services/gateway/gateway/routes/notes/pipeline.py":
        "task 6836 slice 2: meetings, behind a flag",
    "apps/services/gateway/gateway/routes/whatsapp_channel/readback.py":
        "no app code calls it yet. It asks when it gets a caller and a payer",
}
#: The seam itself.
_SEAM = "packages/acb_stt/acb_stt/"


@pytest.fixture(autouse=True)
def _fresh_settings():
    yield
    get_settings.cache_clear()


async def _ask() -> SttAccess:
    with job_member_scope(MEMBER, app="whatsapp", agent="whatsapp.automation"):
        return await stt_access()


@pytest.mark.parametrize("status,body,want", [
    (200, {"use_ai": True}, SttAccess.OPEN),
    (200, {"use_ai": "yes"}, SttAccess.UNKNOWN),
    (200, {}, SttAccess.UNKNOWN),
    (403, {"detail": "organization is suspended"}, SttAccess.CLOSED),
    (403, {"detail": "organization is cancelled"}, SttAccess.CLOSED),
    (403, {"detail": "organization is deleted"}, SttAccess.CLOSED),
    (403, {"detail": "deployment key lacks the serve capability"}, SttAccess.UNKNOWN),
    (403, {"detail": "no organization for this member"}, SttAccess.UNKNOWN),
    (403, "a page of a proxy", SttAccess.UNKNOWN),
    (400, {"detail": "organization is suspended"}, SttAccess.UNKNOWN),
    *[(s, {}, SttAccess.UNKNOWN) for s in (400, 401, 404, 408, 409, 429, 500, 502, 503)],
])
async def test_only_a_clear_answer_opens_or_closes(monkeypatch, status, body, want):
    fake = _wire(monkeypatch)
    fake.answers(status, body)
    assert await _ask() is want
    assert len(fake.requests) == 1


@pytest.mark.parametrize("exc", [httpx.ConnectTimeout("t"), httpx.ConnectError("c")])
async def test_no_answer_is_unknown(monkeypatch, exc):
    _wire(monkeypatch).explodes(exc)
    assert await _ask() is SttAccess.UNKNOWN


@pytest.mark.parametrize("deployment,key", [(False, ORG_KEY), (True, DEPLOYMENT_KEY)])
async def test_the_question_names_the_proven_member_and_holds_no_content(
        monkeypatch, deployment, key):
    fake = _wire(monkeypatch, org_key="" if deployment else ORG_KEY, deployment=deployment)
    fake.answers(200, {"use_ai": True})
    assert await _ask() is SttAccess.OPEN
    (sent,) = fake.requests
    assert (sent.method, sent.url.path, sent.content) == ("POST", "/v1/ai/allowed", b"")
    assert sent.headers["Authorization"] == f"Bearer {key}"
    assert sent.headers["X-CC-Member"] == MEMBER
    assert sent.headers["X-CC-Member-Proven"] == "1"
    assert fake.timeouts == [5.0]


async def test_a_member_that_is_not_proven_is_unknown_on_the_box_key(monkeypatch):
    from acb_common import bind_run_context, run_context_scope

    fake = _wire(monkeypatch, org_key="", deployment=True)
    with run_context_scope():
        bind_run_context(user=MEMBER)
        assert await stt_access() is SttAccess.UNKNOWN
    assert fake.requests == []


@pytest.mark.parametrize("dev,want", [(True, SttAccess.OPEN), (False, SttAccess.UNKNOWN)])
async def test_a_box_with_no_console_opens_only_in_dev(monkeypatch, dev, want):
    from acb_llm import routed

    monkeypatch.setattr(console_resolve, "router_is_wired", lambda: False)
    monkeypatch.setattr(routed, "direct_arm_allowed", lambda: dev)
    assert await _ask() is want


def _calls(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {getattr(n.func, "id", getattr(n.func, "attr", ""))
            for n in ast.walk(tree) if isinstance(n, ast.Call)}


def test_each_caller_of_the_speech_provider_asks_the_gate():
    bare, asks = set(), set()
    for root in ("apps", "packages"):
        for path in (_REPO / root).rglob("*.py"):
            rel = path.relative_to(_REPO).as_posix()
            if rel.startswith(_SEAM) or "/.venv/" in rel or "/node_modules/" in rel:
                continue
            if "resolve_stt_provider" not in path.read_text(encoding="utf-8"):
                continue
            calls = _calls(path)
            if "resolve_stt_provider" in calls:
                (asks if "stt_access" in calls else bare).add(rel)
    assert bare == set(NOT_YET), "ask acb_stt.stt_access() before the download"
    assert asks == {"apps/services/gateway/gateway/routes/whatsapp/automation/transcription.py"}
