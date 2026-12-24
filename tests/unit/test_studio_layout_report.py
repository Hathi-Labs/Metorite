"""WS-STU LOOK-4c-1 (task 5074): the layout-report routes of a draft, the hermetic half.

Spec: ``project-docs/specs/studio_layouts.md`` §11.7, "Slice 4c". Code: ``PUT``
and ``GET /studio/packages/{id}/layout-report`` in
``gateway/routes/studio/packages.py``, and the store
``gateway/studio/layout_reports.py``. The R8 half, on a real database and a
real Redis, is ``test_studio_layout_report_r8.py``.

The REAL Studio router runs. The package read (``store.get_package``), the
feature read and the session are fakes. The tenant Redis is an in-memory fake
behind the real key builder, so each key carries the bound org.

The fences (R7), each with its mutation. Each ran red, and the code came back
after each:

* ``test_a_good_report_is_stored_under_the_hash_of_the_draft``. Mutation:
  store with ``set`` and no TTL -> red.
* ``test_a_bad_body_is_422_and_stores_nothing``. Mutation: drop the
  ``_KEYS`` rule -> an extra key stores -> red.
* ``test_a_hidden_character_is_422_and_stores_nothing``. Mutation: drop
  ``_hidden`` -> red.
* ``test_a_deeply_nested_body_is_refused_not_a_crash``. Mutation: make
  ``_strings`` recursive again -> red.
* ``test_only_the_owner_stores_or_reads``. Mutation: skip the ``package is
  None`` test of ``_owned_draft_hash`` -> red.
* ``test_a_stale_based_on_is_409_and_stores_nothing``. Mutation: drop the
  hash compare -> red.
* ``test_the_read_answers_the_current_hash_only``. Mutation: read the key of
  any hash -> red.
"""
from __future__ import annotations

import copy
import json
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from acb_auth import UserContext, UserRole, build_access, get_current_user
from acb_common import get_settings
from acb_common.studio_manifest import manifest_hash
from fastapi import FastAPI
from fastapi.testclient import TestClient
from gateway.routes.studio import packages as routes
from gateway.routes.studio.actions import router as studio_router
from gateway.studio import layout_reports

MEMBER = "jane@acme.test"
OTHER = "omar@acme.test"
ORG = "11111111-1111-1111-1111-111111111111"
PID = str(uuid.uuid4())
ZWSP = chr(0x200B)
RLO = chr(0x202E)
ROOT = Path(__file__).resolve().parents[1]
REPORT = json.loads((ROOT / "fixtures" / "studio_look_layout.json").read_text(
    encoding="utf-8"))["report"]
MANIFEST = {"id": "visits", "name": "Visits", "views": [{"id": "visits", "block": "table"}]}
SHA = manifest_hash(MANIFEST)


class FakeRedis:
    """The tenant client, in memory. It keeps the wire key, so a test sees
    the org prefix."""

    def __init__(self) -> None:
        self.data: dict[str, str] = {}
        self.ttl: dict[str, int] = {}
        self.fail = False

    async def setex(self, k: Any, seconds: int, value: str) -> bool:
        if self.fail:
            raise ConnectionError("down")
        self.data[k.value] = value
        self.ttl[k.value] = seconds
        return True

    async def get(self, k: Any) -> str | None:
        if self.fail:
            raise ConnectionError("down")
        return self.data.get(k.value)


@pytest.fixture
def api(monkeypatch) -> SimpleNamespace:
    """The real router. ``manifest`` is the draft of each member who owns the
    package. Any other member owns nothing."""
    redis = FakeRedis()
    state: dict[str, Any] = {"manifest": {MEMBER: copy.deepcopy(MANIFEST)}, "sessions": 0}

    class _Session:
        async def __aenter__(self) -> Any:
            state["sessions"] += 1
            return SimpleNamespace()

        async def __aexit__(self, *a: Any) -> bool:
            return False

    async def _read(db: Any, member: str, pid: str, *, for_update: bool = False) -> Any:
        assert pid == PID and for_update is False
        found = state["manifest"].get(member)
        return None if found is None else SimpleNamespace(manifest=found)

    monkeypatch.setattr(routes, "_tenant_session", lambda: _Session())
    monkeypatch.setattr(routes.store, "get_package", _read)
    monkeypatch.setattr(layout_reports, "get_tenant_redis", lambda: redis)
    monkeypatch.setattr(get_settings(), "studio_orgs", ORG)

    def client(email: str = MEMBER) -> TestClient:
        app = FastAPI()
        app.include_router(studio_router)
        app.dependency_overrides[get_current_user] = lambda: UserContext(
            email=email, role=UserRole.EMPLOYEE, organization_id=ORG,
            access=build_access(["feature:studio"]))
        return TestClient(app, raise_server_exceptions=False)

    return SimpleNamespace(redis=redis, state=state, client=client)


def _body(**over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {"based_on": SHA, "report": copy.deepcopy(REPORT)}
    body.update(over)
    return body


def _report(**viewport: Any) -> dict[str, Any]:
    """The fixture report with keys of ``mobile_390`` changed."""
    report = copy.deepcopy(REPORT)
    report["mobile_390"].update(viewport)
    return report


def _url(pid: str = PID) -> str:
    return f"/studio/packages/{pid}/layout-report"


def _key(sha: str = SHA) -> str:
    who = layout_reports._member_part(MEMBER)
    return f"cc:{ORG}:{layout_reports.REPORT_NAMESPACE}:{who}:{PID}:{sha}"


def test_a_good_report_is_stored_under_the_hash_of_the_draft(api: SimpleNamespace) -> None:
    """One key for each (org, member, package, hash), with a TTL of 7200 s.
    The value is the report and nothing else. No address sits in the key."""
    resp = api.client().put(_url(), json=_body())
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"based_on": SHA, "stored": True}
    assert list(api.redis.data) == [_key()]
    assert json.loads(api.redis.data[_key()]) == REPORT
    assert api.redis.ttl[_key()] == layout_reports.REPORT_SECONDS == 7200
    assert MEMBER not in _key()
    got = api.client().get(_url())
    assert got.status_code == 200
    assert got.json() == {"based_on": SHA, "report": REPORT}


@pytest.mark.parametrize("over", [
    {"based_on": "abc"},
    {"based_on": None},
    {"based_on": SHA.upper()},
    {"report": None},
    {"report": "text"},
    {"report": {"mobile_390": REPORT["mobile_390"]}},
    {"report": {**REPORT, "tablet": REPORT["desktop"]}},
    {"report": _report(extra=1)},
    {"report": _report(overflow_nodes=-1)},
    {"report": _report(overflow_nodes="1")},
    {"report": _report(scroll_x=1)},
    {"report": _report(first_element={"kind": "image", "text": None})},
    {"report": _report(first_element={"kind": "text", "text": "x" * 301})},
    {"report": _report(empty_states=[{"view_id": "v", "sentences": 1, "actions": 1}] * 41)},
    {"report": _report(empty_states=[{"view_id": "v", "sentences": 1, "actions": 1,
                                      "label": "x"}])},
    {"extra": 1},
])
def test_a_bad_body_is_422_and_stores_nothing(api: SimpleNamespace, over: dict[str, Any]) -> None:
    """The strict shape: two keys, a hash and a ``LayoutReport`` with no extra
    key. Each refusal stores nothing and reads no draft."""
    resp = api.client().put(_url(), json=_body(**over))
    assert resp.status_code == 422, (over, resp.text)
    assert api.redis.data == {} and api.state["sessions"] == 0


def test_a_body_past_16_kib_is_413_and_stores_nothing(api: SimpleNamespace) -> None:
    raw = json.dumps(_body()).encode()
    pad = b" " * (layout_reports.MAX_REPORT_BODY_BYTES + 1 - len(raw))
    resp = api.client().put(_url(), content=raw + pad,
                            headers={"content-type": "application/json"})
    assert resp.status_code == 413
    assert api.redis.data == {} and api.state["sessions"] == 0
    assert api.client().put(_url(), content=raw).status_code == 200


def test_a_deeply_nested_body_is_refused_not_a_crash() -> None:
    deep: Any = []
    for _ in range(5000):
        deep = [deep]
    with pytest.raises(layout_reports.ReportRefused):
        layout_reports.parse_report({"x": deep})


@pytest.mark.parametrize("over", [
    {"report": _report(first_element={"kind": "text", "text": f"Visits{ZWSP}"})},
    {"report": _report(first_element={"kind": "text", "text": f"a{RLO}b"})},
    {"report": _report(empty_states=[{"view_id": f"v{chr(0x200D)}x", "sentences": 1,
                                      "actions": 1}])},
    {"report": {**REPORT, f"desk{ZWSP}top": REPORT["desktop"]}},
])
def test_a_hidden_character_is_422_and_stores_nothing(api: SimpleNamespace,
                                                      over: dict[str, Any]) -> None:
    """The strict rule of the draft files, at any depth, in a key or a value.
    The refusal echoes no text."""
    resp = api.client().put(_url(), json=_body(**over))
    assert resp.status_code == 422, resp.text
    assert layout_reports.REPORT_HIDDEN_TEXT in resp.text
    assert ZWSP not in resp.text and RLO not in resp.text
    assert api.redis.data == {} and api.state["sessions"] == 0


def test_only_the_owner_stores_or_reads(api: SimpleNamespace, monkeypatch) -> None:
    """Each other caller gets the one 404 body. An org outside STUDIO_ORGS
    gets 404 first, with no session."""
    assert api.client().put(_url(), json=_body()).status_code == 200
    for method in ("put", "get"):
        call = getattr(api.client(OTHER), method)
        resp = call(_url(), json=_body()) if method == "put" else call(_url())
        assert resp.status_code == 404 and resp.json() == {"detail": routes.NOT_FOUND}
    assert api.client().put(_url("not-a-uuid"), json=_body()).status_code == 404
    assert list(api.redis.data) == [_key()]
    sessions = api.state["sessions"]
    monkeypatch.setattr(get_settings(), "studio_orgs", "")
    assert api.client().put(_url(), json=_body()).status_code == 404
    assert api.client().get(_url()).status_code == 404
    assert api.state["sessions"] == sessions and list(api.redis.data) == [_key()]


def test_a_stale_based_on_is_409_and_stores_nothing(api: SimpleNamespace) -> None:
    resp = api.client().put(_url(), json=_body(based_on="b" * 64))
    assert resp.status_code == 409 and resp.json()["detail"]["code"] == "draft_changed"
    assert api.redis.data == {}


def test_the_read_answers_the_current_hash_only(api: SimpleNamespace) -> None:
    """A report of an older draft never shows. A stored value of another shape
    reads as no report."""
    assert api.client().put(_url(), json=_body()).status_code == 200
    changed = {**MANIFEST, "name": "Visits 2"}
    api.state["manifest"][MEMBER] = changed
    got = api.client().get(_url()).json()
    assert got == {"based_on": manifest_hash(changed), "report": None}
    api.redis.data[_key(manifest_hash(changed))] = json.dumps({"mobile_390": 1})
    assert api.client().get(_url()).json()["report"] is None


def test_a_redis_fault_is_503_and_names_no_key(api: SimpleNamespace) -> None:
    api.redis.fail = True
    put = api.client().put(_url(), json=_body())
    got = api.client().get(_url())
    assert put.status_code == 503 and got.status_code == 503
    assert PID not in put.text and PID not in got.text and ORG not in got.text
