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
* **R8** ``ON CONFLICT DO NOTHING`` again -> ``test_a_second_post_adds_refs_by_union``.
* **R9** the merge ``WHERE`` removed -> ``test_a_replay_writes_one_row`` (a pure
  replay would answer ``merged``).
* **R10** the cut ``[1:500]`` removed -> ``test_the_union_stays_under_the_cap``
  (the CHECK of 532 turns the merge into a 500).
* **R11** ``_LAST_SQL`` drops ``organization_id`` and RLS is off, or the read
  binds the org of the body -> ``test_the_last_record_read_*`` (org B holds the
  newest record).

Run it on a private database::

    TENANT_LADDER_DATABASE_URL=postgresql+psycopg://... \\
      uv run pytest tests/unit/test_release_events_r8.py -v -rs
"""

from __future__ import annotations

import hashlib
import hmac
import inspect
import json
from datetime import UTC, datetime, timedelta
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


async def _probe(w: Any, raw: bytes, signature: Any = _UNSET) -> httpx.Response:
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
        return await client.post("/releases/last", content=raw, headers=headers)


def _probe_body(w: Any, **over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "organization_id": w.p.org_a,
        "repository": b.REPO,
        "served_sha": None,
        "at": datetime.now(UTC).isoformat(),
    }
    body.update(over)
    return body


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
        # The key is the served commit. A body for the same commit that adds
        # nothing (fewer refs, later times) is a duplicate too.
        third = await _post(w, _raw(_body(
            w, pr_refs=[], released_at=(RELEASED + timedelta(hours=1)).isoformat(),
            live_at=(LIVE + timedelta(hours=1)).isoformat())))
        assert (third.status_code, third.json()) == (200, {"duplicate": True})
        assert _rows(w) == 1
        with w.p.admin_engine.begin() as c:
            row = c.execute(text(
                "SELECT pr_refs, released_at, live_at FROM pm_release_events")).one()
        assert row.pr_refs == [f"{b.REPO}#{MERGED}", f"{b.REPO}#{OPEN}"]
        assert (row.released_at, row.live_at) == (RELEASED, LIVE)

    async def test_a_second_post_adds_refs_by_union(self, w) -> None:
        """A re-run once stored too few refs (here none). A later post for the
        same served commit adds its refs by union, keeps the earliest times
        and the first run URL, and the merged ref then passes its stages."""
        first = await _post(w, _raw(_body(w, pr_refs=[], live_at=None,
                                          released_at=(RELEASED + timedelta(hours=1)).isoformat(),
                                          run_url=None)))
        assert first.status_code == 201
        stages = await _stages(w, w.admin_a, w.merged)
        assert stages["release"]["state"] == "pending"
        second = await _post(w, _raw(_body(
            w, pr_refs=[f"{b.REPO}#{OPEN}", f"{b.REPO}#{MERGED}", f"{b.REPO}#{OPEN}"])))
        assert second.status_code == 200, second.text
        assert second.json()["merged"] is True
        assert second.json()["id"] == first.json()["id"]
        assert _rows(w) == 1
        # A third post with one new ref and one known ref adds the new one only.
        third = await _post(w, _raw(_body(w, pr_refs=[f"{b.REPO}#{MERGED}", f"{b.REPO}#503"])))
        assert (third.status_code, third.json()["merged"]) == (200, True)
        with w.p.admin_engine.begin() as c:
            row = c.execute(text(
                "SELECT pr_refs, released_at, live_at, run_url FROM pm_release_events")).one()
        assert row.pr_refs == [f"{b.REPO}#{OPEN}", f"{b.REPO}#{MERGED}", f"{b.REPO}#503"]
        assert (row.released_at, row.live_at) == (RELEASED, LIVE)
        assert row.run_url is None, "every other column keeps the first post"
        stages = await _stages(w, w.admin_a, w.merged)
        assert (stages["release"]["state"], stages["live"]["state"]) == ("passed", "passed")
        # The same body again is a pure replay.
        again = await _post(w, _raw(_body(w, pr_refs=[f"{b.REPO}#{MERGED}", f"{b.REPO}#503"])))
        assert (again.status_code, again.json()) == (200, {"duplicate": True})

    async def test_the_union_stays_under_the_cap(self, w) -> None:
        """Two posts of 300 refs each, 100 shared. The union is cut at 500, in
        order and with no duplicate. A third post of new refs on a full row
        is a duplicate: nothing can change."""
        one = [f"{b.REPO}#{n}" for n in range(1, 301)]
        two = [f"{b.REPO}#{n}" for n in range(201, 501 + 100)]
        assert (await _post(w, _raw(_body(w, pr_refs=one)))).status_code == 201
        got = await _post(w, _raw(_body(w, pr_refs=two)))
        assert (got.status_code, got.json()["merged"]) == (200, True)
        with w.p.admin_engine.begin() as c:
            refs = c.execute(text("SELECT pr_refs FROM pm_release_events")).scalar_one()
        assert len(refs) == 500 and len(set(refs)) == 500
        assert refs == [f"{b.REPO}#{n}" for n in range(1, 501)]
        full = await _post(w, _raw(_body(w, pr_refs=[f"{b.REPO}#9000"])))
        assert (full.status_code, full.json()) == (200, {"duplicate": True})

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


class TestTheLastRecordReadR8:
    async def _store(self, w: Any, served: str, released: datetime, org: str | None = None) -> None:
        """One row, written by the admin role straight into the table."""
        with w.p.admin_engine.begin() as c:
            c.execute(text(
                "INSERT INTO pm_release_events (organization_id, repository, release_sha,"
                " served_sha, pr_refs, version_line, released_at)"
                " VALUES (CAST(:o AS uuid), :r, :s, :s, '{}', '{}'::jsonb, :t)"),
                {"o": org or w.p.org_a, "r": b.REPO, "s": served, "t": released})

    async def test_the_last_record_read_returns_the_newest_of_the_box_org(self, w) -> None:
        """Org A has two records. Org B has a NEWER one. The read answers the
        newest of org A, skips the served commit of the probe, and never
        answers the record of org B."""
        await self._store(w, "1" * 40, RELEASED)
        await self._store(w, "2" * 40, RELEASED + timedelta(hours=8))
        await self._store(w, "3" * 40, RELEASED + timedelta(days=1), org=w.p.org_b)
        got = await _probe(w, _raw(_probe_body(w)))
        assert (got.status_code, got.json()) == (200, {"served_sha": "2" * 40})
        got = await _probe(w, _raw(_probe_body(w, served_sha="2" * 40)))
        assert got.json() == {"served_sha": "1" * 40}
        got = await _probe(w, _raw(_probe_body(w, repository="acme/other")))
        assert got.json() == {"served_sha": None}
        assert _rows(w) == 3, "the read never writes"

    async def test_the_last_record_read_with_only_another_org_is_null(self, w) -> None:
        await self._store(w, "3" * 40, RELEASED, org=w.p.org_b)
        got = await _probe(w, _raw(_probe_body(w)))
        assert (got.status_code, got.json()) == (200, {"served_sha": None})

    async def test_the_last_record_read_reads_a_stored_post(self, w) -> None:
        assert (await _post(w, _raw(_body(w)))).status_code == 201
        got = await _probe(w, _raw(_probe_body(w)))
        assert got.json() == {"served_sha": "b" * 40}

    @pytest.mark.parametrize("signature", [None, "", "sha256=" + "0" * 64, "wrong"])
    async def test_the_last_record_read_unsigned_is_401(self, w, signature) -> None:
        await self._store(w, "1" * 40, RELEASED)
        got = await _probe(w, _raw(_probe_body(w)), signature=signature)
        assert got.status_code == 401
        assert "served_sha" not in got.text

    async def test_the_last_record_read_of_another_key_is_401(self, w) -> None:
        raw = _raw(_probe_body(w))
        got = await _probe(w, raw, signature=_sign(raw, "another-key"))
        assert got.status_code == 401

    @pytest.mark.parametrize("org", ["org_b", "not-a-uuid", None])
    async def test_the_last_record_read_of_another_org_is_401(self, w, org) -> None:
        """A signed probe that names org B gets 401, and never org B's record."""
        await self._store(w, "3" * 40, RELEASED, org=w.p.org_b)
        value = w.p.org_b if org == "org_b" else org
        got = await _probe(w, _raw(_probe_body(w, organization_id=value)))
        assert got.status_code == 401
        assert "3" * 40 not in got.text

    @pytest.mark.parametrize("skew", [timedelta(minutes=-6), timedelta(minutes=6)])
    async def test_the_last_record_read_of_an_old_probe_is_401(self, w, skew) -> None:
        got = await _probe(w, _raw(_probe_body(w, at=(datetime.now(UTC) + skew).isoformat())))
        assert (got.status_code, got.json()) == (401, {"detail": "stale_probe"})

    @pytest.mark.parametrize(("secret", "org"), [("", "org_a"), (SECRET, ""), (SECRET, "x")])
    async def test_the_last_record_read_when_dark_is_404(self, w, monkeypatch, secret, org) -> None:
        await self._store(w, "1" * 40, RELEASED)
        monkeypatch.setattr(_settings(), "release_record_secret", secret)
        monkeypatch.setattr(_settings(), "release_record_org",
                            w.p.org_a if org == "org_a" else org)
        got = await _probe(w, _raw(_probe_body(w)))
        assert got.status_code == 404

    @pytest.mark.parametrize("over", [
        {"served_sha": "B" * 40}, {"repository": "Acme/Widgets"},
        {"at": "2026-11-29T05:40:00"}, {"at": None}, {"surprise": 1}])
    async def test_the_last_record_read_of_a_bad_probe_is_422(self, w, over) -> None:
        got = await _probe(w, _raw(_probe_body(w, **over)))
        assert got.status_code == 422


def test_the_route_reuses_the_one_verifier() -> None:
    """The route checks the signature through ``github.webhook.signature_ok``
    and holds no HMAC code of its own. It writes no task status, no stage and
    no comment."""
    from gateway.routes import releases

    source = inspect.getsource(releases)
    assert "from gateway.routes.github.webhook import signature_ok" in source
    assert "import hmac" not in source and "hashlib" not in source
    assert source.count("tenant_session(org)") == 2, "the write and the read"
    assert source.count("signature_ok(") == 1, "one check, shared by both routes"
    for table in ("pm_tasks", "pm_task_stages", "pm_activities", "pm_agent_runs"):
        assert table not in source, table
