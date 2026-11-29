"""WS-MCP SW-72 — the release record, ``POST /releases`` and its read (R8).

Spec: ``project-docs/specs/agent_coordination.md`` row SW-72 (task 4251).

**R8**, a real Postgres: the promoted phase-4 catalog, as the NON-privileged
role (FORCE RLS). The real ``/releases`` router takes a signed body, and the
real ``/projects`` router reads the stages of the task (``GET
/projects/tasks/{id}``, ``work_stage.release_records``).

The world: in org A, a task with a MERGED pull request ``acme/widgets#501``
and a task with an OPEN one, ``#502``. In org B, a task with a merged
``acme/widgets#501`` too. The box org is org A.

R7, the mutations. Each one turns a test here red:

* **R1** ``signature_ok`` returns True -> ``test_a_bad_signature_*``.
* **R2** the org from the body instead of the box setting -> ``test_a_body_org_*``
  (and the row would land in org B).
* **R3** no ``ON CONFLICT`` -> ``test_a_replay_*`` (500 on the unique key).
* **R4** ``_RELEASES_SQL`` drops ``r.organization_id = ...`` and RLS is off ->
  ``test_another_org_*`` (RLS alone still holds it here).
* **R5** ``work_stage`` matches every reference, not only the merged ones ->
  ``test_a_ref_that_is_not_merged_stays_pending``.
* **R6** the size check of ``_read_capped`` removed -> ``test_a_body_over_the_cap_*``.
* **R7** the config check removed -> ``test_no_secret_on_the_box_*``.

Run it on a private database::

    TENANT_LADDER_DATABASE_URL=postgresql+psycopg://... \\
      uv run pytest tests/unit/test_release_events_r8.py -v -rs
"""

from __future__ import annotations

import hashlib
import hmac
import inspect
import json
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from sqlalchemy import text

from tests.unit import _agent_board_r8 as b
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

SECRET = "r8-release-record-secret"
ADMIN_A = "sw72-admin@a-release.test"
ADMIN_B = "sw72-admin@b-release.test"
RUN_URL = "https://github.com/hathi-labs/metorite/actions/runs/72"
MERGED = 501
OPEN = 502
RELEASED = datetime(2026, 11, 29, 5, 40, tzinfo=UTC)
LIVE = datetime(2026, 11, 29, 5, 52, tzinfo=UTC)


def _settings() -> Any:
    from acb_common import get_settings

    return get_settings()


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811 — a fixture
    p = promoted
    w = SimpleNamespace(p=p)
    w.admin_a = b._principal(ADMIN_A, p.org_a)
    w.admin_b = b._principal(ADMIN_B, p.org_b)
    b.member(p, p.org_a, ADMIN_A)
    b.member(p, p.org_b, ADMIN_B)
    b.clear(p)
    proj = b.project(p, p.org_a, ADMIN_A, grant="org")
    w.merged = b.task(p, p.org_a, ADMIN_A, proj, title="SW-72 merged")
    b.ref(p, p.org_a, w.merged, MERGED, "merged", merged="now() - interval '1 hour'")
    w.open = b.task(p, p.org_a, ADMIN_A, proj, title="SW-72 open")
    b.ref(p, p.org_a, w.open, OPEN, "open")
    proj_b = b.project(p, p.org_b, ADMIN_B, grant="org")
    w.task_b = b.task(p, p.org_b, ADMIN_B, proj_b, title="SW-72 org B")
    b.ref(p, p.org_b, w.task_b, MERGED, "merged", merged="now() - interval '1 hour'")
    return w


@pytest.fixture
def w(world, monkeypatch):
    monkeypatch.setattr(_settings(), "release_record_secret", SECRET)
    monkeypatch.setattr(_settings(), "release_record_org", world.p.org_a)
    monkeypatch.setattr(_settings(), "agent_map_orgs", "*")
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_release_events"))
    return world


def _body(w: Any, **over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "organization_id": w.p.org_a,
        "repository": b.REPO,
        "release_sha": "a" * 40,
        "served_sha": "b" * 40,
        "applied_sha": "b" * 40,
        "base_sha": "c" * 40,
        "pr_refs": [f"{b.REPO}#{MERGED}", f"{b.REPO}#{OPEN}"],
        "version_line": {"sha": "b" * 40, "applied_sha": "b" * 40, "env": "prod"},
        "run_url": RUN_URL,
        "released_at": RELEASED.isoformat(),
        "live_at": LIVE.isoformat(),
    }
    body.update(over)
    return body


def _raw(body: dict[str, Any]) -> bytes:
    return json.dumps(body, separators=(",", ":")).encode()


def _sign(raw: bytes, secret: str = SECRET) -> str:
    return "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()


_UNSET = object()


async def _post(w: Any, raw: bytes, signature: Any = _UNSET) -> httpx.Response:
    from fastapi import FastAPI
    from gateway.routes import releases

    headers = {"Content-Type": "application/json"}
    sig = _sign(raw) if signature is _UNSET else signature
    if sig is not None:
        headers["X-Metorite-Signature"] = sig
    app = FastAPI()
    app.include_router(releases.router)
    async with tenant_engine_scope(w.p.app_url.render_as_string(hide_password=False)), \
            httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                              base_url="http://gateway.test") as client:
        return await client.post("/releases", content=raw, headers=headers)


def _rows(w: Any) -> int:
    with w.p.admin_engine.begin() as c:
        return int(c.execute(text("SELECT count(*) FROM pm_release_events")).scalar_one())


async def _stages(w: Any, user: Any, task: str) -> dict[str, dict[str, Any]]:
    async with b._session(w.p) as call:
        got = await call(user, "GET", f"/projects/tasks/{task}")
    assert got.status_code == 200, got.text
    return {i["stage"]: i for i in got.json()["stages"]}


class TestTheReleaseRecordR8:
    async def test_a_signed_record_passes_release_and_live(self, w) -> None:
        got = await _post(w, _raw(_body(w)))
        assert got.status_code == 201, got.text
        assert _rows(w) == 1
        with w.p.admin_engine.begin() as c:
            row = c.execute(text(
                "SELECT organization_id, pr_refs, run_url FROM pm_release_events")).one()
        assert str(row.organization_id) == w.p.org_a
        assert row.pr_refs == [f"{b.REPO}#{MERGED}", f"{b.REPO}#{OPEN}"]
        stages = await _stages(w, w.admin_a, w.merged)
        assert (stages["release"]["state"], stages["release"]["link"]) == ("passed", RUN_URL)
        assert (stages["live"]["state"], stages["live"]["link"]) == ("passed", RUN_URL)
        assert datetime.fromisoformat(stages["release"]["since"]) == RELEASED
        assert datetime.fromisoformat(stages["live"]["since"]) == LIVE

    async def test_a_ref_that_is_not_merged_stays_pending(self, w) -> None:
        """The record lists ``#502``, and its reference is open. A record never
        passes a stage for a reference that is not merged."""
        assert (await _post(w, _raw(_body(w)))).status_code == 201
        stages = await _stages(w, w.admin_a, w.open)
        assert stages["merge"]["state"] == "pending"
        assert (stages["release"]["state"], stages["release"]["detail"]) == (
            "pending", "no release record")
        assert stages["live"]["state"] == "pending"

    @pytest.mark.parametrize("signature", [
        None, "", "sha256=", "sha256=zz", "sha1=" + "0" * 40, "sha256=" + "0" * 64, "wrong"])
    async def test_a_bad_signature_is_401_and_writes_nothing(self, w, signature) -> None:
        got = await _post(w, _raw(_body(w)), signature=signature)
        assert got.status_code == 401, got.text
        assert _rows(w) == 0

    async def test_a_signature_of_another_key_is_401(self, w) -> None:
        raw = _raw(_body(w))
        got = await _post(w, raw, signature=_sign(raw, "another-key"))
        assert got.status_code == 401
        assert _rows(w) == 0

    async def test_a_signature_of_another_body_is_401(self, w) -> None:
        raw = _raw(_body(w))
        got = await _post(w, raw, signature=_sign(_raw(_body(w, served_sha="d" * 40))))
        assert got.status_code == 401
        assert _rows(w) == 0

    @pytest.mark.parametrize("org", ["org_b", "not-a-uuid", None, 7])
    async def test_a_body_org_that_is_not_the_box_org_is_401(self, w, org) -> None:
        """The body is signed with the right key. Its org is org B, a bad
        value or none, so the route refuses it before the schema check: the
        bad sha here would be a 422 otherwise."""
        value = w.p.org_b if org == "org_b" else org
        body = _body(w, organization_id=value, release_sha="X")
        got = await _post(w, _raw(body))
        assert got.status_code == 401, got.text
        assert _rows(w) == 0

    async def test_a_replay_writes_one_row(self, w) -> None:
        raw = _raw(_body(w))
        first = await _post(w, raw)
        second = await _post(w, raw)
        assert first.status_code == 201
        assert (second.status_code, second.json()) == (200, {"duplicate": True})
        assert _rows(w) == 1
        # The key is the served commit: a new body for the same commit is a
        # duplicate too.
        third = await _post(w, _raw(_body(w, pr_refs=[])))
        assert (third.status_code, third.json()) == (200, {"duplicate": True})
        assert _rows(w) == 1

    async def test_another_org_never_reads_the_record(self, w, app_engine) -> None:  # noqa: F811
        """Org B has a merged ``acme/widgets#501`` too. The record of org A
        never passes its stages, and an org B session reads no record
        (FORCE RLS, as the app role)."""
        assert (await _post(w, _raw(_body(w)))).status_code == 201
        stages = await _stages(w, w.admin_b, w.task_b)
        assert stages["merge"]["state"] == "passed"
        assert (stages["release"]["state"], stages["release"]["detail"]) == (
            "pending", "no release record")
        for org, want in ((w.p.org_b, 0), (w.p.org_a, 1)):
            with app_engine.begin() as c:
                c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
                assert c.execute(text("SELECT count(*) FROM pm_release_events")).scalar_one() \
                    == want

    @pytest.mark.parametrize(("secret", "org"), [
        ("", "org_a"), (SECRET, ""), ("", ""), (SECRET, "not-a-uuid")])
    async def test_no_secret_on_the_box_is_404(self, w, monkeypatch, secret, org) -> None:
        monkeypatch.setattr(_settings(), "release_record_secret", secret)
        monkeypatch.setattr(_settings(), "release_record_org",
                            w.p.org_a if org == "org_a" else org)
        got = await _post(w, _raw(_body(w)))
        assert got.status_code == 404
        assert _rows(w) == 0

    async def test_a_body_over_the_cap_is_413(self, w) -> None:
        from gateway.routes.releases import RELEASE_MAX_BYTES

        raw = b"{" + b" " * RELEASE_MAX_BYTES + b"}"
        got = await _post(w, raw)
        assert got.status_code == 413
        assert _rows(w) == 0

    @pytest.mark.parametrize("over", [
        {"release_sha": "A" * 40},
        {"served_sha": "b" * 39},
        {"applied_sha": "g" * 40},
        {"base_sha": "c" * 41},
        {"repository": "Acme/Widgets"},
        {"repository": "acme"},
        {"pr_refs": ["acme/widgets#0"]},
        {"pr_refs": ["Acme/Widgets#5"]},
        {"pr_refs": ["acme/widgets!5"]},
        {"pr_refs": [f"acme/widgets#{n}" for n in range(1, 502)]},
        {"version_line": ["not", "an", "object"]},
        {"version_line": {"pad": "x" * 9000}},
        {"run_url": "http://github.com/x"},
        {"run_url": "https://example.com/x"},
        {"released_at": "2026-11-29T05:40:00"},
        {"surprise": True},
    ])
    async def test_a_bad_shape_is_422_and_writes_nothing(self, w, over) -> None:
        got = await _post(w, _raw(_body(w, **over)))
        assert got.status_code == 422, got.text
        assert _rows(w) == 0

    async def test_a_body_that_is_not_json_is_422(self, w) -> None:
        got = await _post(w, b"not json")
        assert got.status_code == 422
        assert _rows(w) == 0


def test_the_route_reuses_the_one_verifier() -> None:
    """The route checks the signature through ``github.webhook.signature_ok``
    and holds no HMAC code of its own. It writes no task status, no stage and
    no comment."""
    from gateway.routes import releases

    source = inspect.getsource(releases)
    assert "from gateway.routes.github.webhook import signature_ok" in source
    assert "import hmac" not in source and "hashlib" not in source
    assert "tenant_session(org)" in source
    for table in ("pm_tasks", "pm_task_stages", "pm_activities", "pm_agent_runs"):
        assert table not in source, table
