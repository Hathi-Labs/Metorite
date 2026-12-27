"""WS-STU BRAIN-4a (task 6662): ``studio_revisions`` over the REAL routes on a real database (R8).

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-4.md``. The hermetic twin is
``test_studio_revision_tool.py``. The REAL tool runs. Its HTTP client is
swapped for one that calls the REAL G17 handlers of
``routes/studio/packages.py`` with the org bound as the auth layer does, on a
phase-4 promoted scratch database, as the non-privileged app role, so FORCE
RLS binds each statement. The world is the one of
``test_studio_revision_routes_r8.py``: ana owns the app, bob is another member
of org A, out has no code right, and org B is another company.

Run (a PRIVATE ladder database, one R8 suite at a time)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_revision_tool_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass. ``tests/fences.json`` names this file in ``must_run``.

**The mutations (R7).** Each names the test that it turns red.

* M1. ``studio_tools._rev_revert``: send ``based_on`` of the revision, not of
  the draft. ``test_r8_mira_lists_and_restores_after_one_card`` goes red.
* M2. ``studio_tools._rev_revert``: drop ``&files_based_on=``.
  ``test_r8_a_save_behind_the_card_is_not_lost`` goes red.
* M3. ``studio_tools._rev_revert``: send the POST for any decision.
  ``test_r8_a_card_that_is_not_approved_writes_nothing`` goes red.
* M4. ``packages_store._REVISION_SCOPE``: drop ``AND a.owner_email = :m``, and
  drop the ``get_package`` check of the two reads in ``packages.py``.
  ``test_r8_another_member_and_another_org_read_the_same_nothing`` goes red.
* M5. ``studio_tools._rev_revert``: drop the ``writable`` check.
  ``test_r8_no_code_right_and_a_closed_flag_change_nothing`` goes red.
"""
from __future__ import annotations

import copy
import json
import re
import uuid
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi.encoders import jsonable_encoder

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import tenant_session
from acb_common.studio_access import Viewer
from acb_common.studio_limits import ERROR_CODES
from acb_skills import ask_tools, egress
from acb_skills import studio_tools as st
from acb_skills.write_artifact import artifact_context_scope, bind_artifact_context
from fastapi import HTTPException
from gateway.routes.projects.core import ACTOR_VIA
from gateway.routes.studio import packages
from gateway.routes.studio.actions import NOT_FOUND
from gateway.studio import objects_store
from gateway.studio import packages_store as store

from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_revision_routes_r8 import (  # noqa: F401
    _assert_non_priv,
    _call,
    _create,
    _each,
    _email,
    _manifest,
    _Request,
    _run,
    _save,
    _state,
    _user,
    _with_trip,
    _writers,
    world,
)

pytestmark = _DB_GATE

APP = {"screens/App.tsx": "export default function App() { return null }\n"}


class _Dispatch:
    """An ``httpx.AsyncClient`` that calls the real handlers. ``org`` is the org
    of the session, and the member comes from ``X-User-Email``."""

    def __init__(self) -> None:
        self.org, self.calls = "", []

    async def __aenter__(self) -> _Dispatch:
        return self

    async def __aexit__(self, *a: Any) -> bool:
        return False

    async def request(self, method: str, url: str, headers: Any = None, json: Any = None):
        path, _, query = ("/" + url.split("//", 1)[1].split("/", 1)[1]).partition("?")
        self.calls.append((method, path))
        args = dict(p.split("=", 1) for p in query.split("&")) if query else {}
        found = re.fullmatch(r"/studio/packages/([0-9a-f-]{36})(/files|/revisions)?"
                             r"(?:/([0-9]+)(/revert)?)?", path)
        assert found, path
        pid, tail, seq, revert = found.groups()
        kw: dict[str, Any] = {"package_id": pid}
        if method == "POST" and revert:
            fn, kw = packages.revert_draft_revision, {**kw, "seq": seq, **args}
        elif seq:
            fn, kw = packages.get_draft_revision, {**kw, "seq": seq}
        elif tail == "/revisions":
            fn, kw = packages.list_draft_revisions, {**kw, **args}
        else:
            fn = packages.get_draft_files if tail == "/files" else packages.get_package
        token = ACTOR_VIA.set(headers.get("X-Actor-Via", ""))
        try:
            got = await _call(_user(headers["X-User-Email"].split(".")[0], self.org), fn, **kw)
        finally:
            ACTOR_VIA.reset(token)
        status, body = ((got.status_code, {"detail": got.detail})
                        if isinstance(got, HTTPException) else (200, got))
        return httpx.Response(status, json=jsonable_encoder(body),
                              request=httpx.Request(method, "http://x"))


class _Card:
    """The one card. ``then`` runs while the card is open."""

    def __init__(self) -> None:
        self.answer: Any = True
        self.shown: list[dict[str, Any]] = []
        self.then: Any = None

    async def __call__(self, title, detail="", context="", *rest, **kw):
        self.shown.append({"title": title, "context": context, **kw})
        if self.then is not None:
            await self.then()
        return self.answer


@pytest.fixture
def tool(world, monkeypatch):  # noqa: F811
    dispatch, card, me = _Dispatch(), _Card(), {"email": ""}

    async def clear(ctx=None) -> bool:
        return False

    monkeypatch.setattr(egress, "write_must_show_card", clear)
    monkeypatch.setattr(egress, "chat_is_held", clear)
    monkeypatch.setattr(ask_tools, "request_confirmation", card)
    monkeypatch.setattr(ask_tools, "confirmation_channel_open", lambda: True)
    monkeypatch.setattr(st, "_current_user_email", lambda: me["email"])
    monkeypatch.setattr(st.httpx, "AsyncClient", lambda **_kw: dispatch)

    def who(key: str, org: str) -> None:
        me["email"], dispatch.org = _email(key), org

    who("ana", world.a)
    with artifact_context_scope():
        bind_artifact_context(no_egress=False)
        yield SimpleNamespace(world=world, who=who, card=card, dispatch=dispatch)


def _rows(out: dict[str, Any]) -> list[dict[str, Any]]:
    return json.loads("\n".join(out["revisions"].split("\n")[1:-1]))


async def _files(user: Any, pid: str, files: dict[str, str], based_on: str | None = None) -> str:
    got = await _call(user, packages.save_draft_files, package_id=pid, request=_Request(files),
                      based_on=based_on)
    assert not isinstance(got, HTTPException), got.detail
    return str(got["draft_files_sha256"])


def test_r8_mira_lists_and_restores_after_one_card(tool, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    ana = _user("ana", tool.world.a)

    async def go() -> Any:
        pid, mid = await _create(ana)
        await _save(ana, pid, _with_trip(_manifest(mid, "Visits two")))
        listed = await st.studio_revisions(package_id=pid)
        done = await st.studio_revisions(package_id=pid, act="revert", revision=1)
        draft = await _call(ana, packages.get_package, package_id=pid)
        return pid, listed, done, draft, await st.studio_revisions(package_id=pid)

    pid, listed, done, draft, after = _run(tool.world, go)
    assert [r["revision"] for r in _rows(listed)] == [2, 1] and listed["next_before"] is None
    assert _rows(listed)[0]["by"] == _email("ana")
    assert len(tool.card.shown) == 1 and tool.card.shown[0]["responder"] == _email("ana")
    text = tool.card.shown[0]["context"]
    assert "App name: «Visits two» to «Visits»" in text
    assert "Record type «trip»: goes away" in text and "Version: 1, saved 20" in text
    assert done["ok"] is True and done["revision"] == 3, done
    assert draft["package"]["name"] == "Visits"
    assert done["based_on"] == draft["package"]["manifest_hash"]
    # The save history names Mira, and the audit holds one restore.
    top = _rows(after)[0]
    assert top["by"] == "Mira" and top["restores"] == 1 and _state(tool.world, pid)[2] == 1


def test_r8_a_restore_brings_the_files_back(tool) -> None:
    ana = _user("ana", tool.world.a)

    async def go() -> Any:
        pid, _mid = await _create(ana)
        sha = await _files(ana, pid, APP)
        await _files(ana, pid, {}, sha)
        done = await st.studio_revisions(package_id=pid, act="revert", revision=2)
        return done, await _call(ana, packages.get_draft_files, package_id=pid)

    done, files = _run(tool.world, go)
    assert done["ok"] is True, done
    assert "File «screens/App.tsx»: comes back, 1 line" in tool.card.shown[0]["context"]
    assert files["files"] == APP


@pytest.mark.parametrize("answer", [False, ask_tools.REVISED])
def test_r8_a_card_that_is_not_approved_writes_nothing(tool, answer: Any) -> None:
    ana = _user("ana", tool.world.a)
    tool.card.answer = answer

    async def go() -> Any:
        pid, mid = await _create(ana)
        await _save(ana, pid, _manifest(mid, "Visits two"))
        before = _state(tool.world, pid)
        return pid, before, await st.studio_revisions(package_id=pid, act="revert", revision=1)

    pid, before, out = _run(tool.world, go)
    assert out["ok"] is False and out["errors"][0]["message"].startswith("Nothing was restored.")
    assert _state(tool.world, pid) == before and len(tool.card.shown) == 1


@pytest.mark.parametrize("kind", ["manifest", "files"])
def test_r8_a_save_behind_the_card_is_not_lost(tool, kind: str) -> None:
    ana = _user("ana", tool.world.a)
    seen: dict[str, Any] = {}

    async def go() -> Any:
        pid, mid = await _create(ana)
        await _save(ana, pid, _manifest(mid, "Visits two"))

        async def other() -> None:
            if kind == "manifest":
                await _save(ana, pid, _manifest(mid, "Visits three"))
            else:
                await _files(ana, pid, APP)
            seen["state"] = _state(tool.world, pid)

        tool.card.then = other
        return pid, await st.studio_revisions(package_id=pid, act="revert", revision=1)

    pid, out = _run(tool.world, go)
    assert out["status"] == 409 and out["code"] == "draft_changed", out
    assert out["errors"][0]["message"] == store.DRAFT_CHANGED_TEXT
    assert _state(tool.world, pid) == seen["state"]


def test_r8_a_restore_that_drops_a_live_part_changes_nothing(tool) -> None:
    ana = _user("ana", tool.world.a)

    async def go() -> Any:
        pid, mid = await _create(ana)
        await _save(ana, pid, _with_trip(_manifest(mid)))
        made = await _call(ana, packages.publish, package_id=pid,
                           request=_Request({"notes": ""}))
        assert not isinstance(made, HTTPException), made.detail
        async with tenant_session(tool.world.a) as db:
            trip = await objects_store.get_object_by_name(db, "trip", package_id=pid)
            assert trip is not None
            await objects_store.create_record(db, _email("ana"), trip.id, {"note": "Pune"},
                                              package_id=pid, viewer=Viewer(_email("ana")))
        before = _state(tool.world, pid)
        return pid, before, await st.studio_revisions(package_id=pid, act="revert", revision=1)

    pid, before, out = _run(tool.world, go)
    assert out["status"] == 409 and out["code"] == "revert_drops_live", out
    assert out["errors"][0]["message"] == store.REVERT_DROPS_LIVE_TEXT
    assert "trip" in [e["path"] for e in out["errors"]]
    assert _state(tool.world, pid) == before


def test_r8_no_code_right_and_a_closed_flag_change_nothing(tool, monkeypatch) -> None:
    out_user = _user("out", tool.world.a)
    tool.who("out", tool.world.a)

    async def go() -> Any:
        await _writers(tool.world, "ana", "bob", "out")
        pid, _mid = await _create(out_user)
        sha = await _files(out_user, pid, APP)
        await _files(out_user, pid, {}, sha)
        await _writers(tool.world, "ana", "bob")
        before = _state(tool.world, pid)
        refused = await st.studio_revisions(package_id=pid, act="revert", revision=2)
        monkeypatch.setattr(get_settings(), "studio_revisions_orgs", str(uuid.uuid4()))
        off = (await st.studio_revisions(package_id=pid),
               await st.studio_revisions(package_id=pid, act="revert", revision=1))
        return pid, before, refused, off

    pid, before, refused, off = _run(tool.world, go)
    assert refused["status"] == 403 and refused["code"] == "code_off", refused
    assert refused["errors"][0]["message"] == ERROR_CODES["code_off"]
    for out in off:
        assert out["status"] == 404 and NOT_FOUND in out["errors"][0]["message"]
    assert tool.card.shown == [] and _state(tool.world, pid) == before


def test_r8_another_member_and_another_org_read_the_same_nothing(tool) -> None:
    """bob of org A and ana of org B get the answer of an id that no app has."""
    ana = _user("ana", tool.world.a)

    async def go() -> Any:
        pid, mid = await _create(ana)
        await _save(ana, pid, _manifest(mid, "Visits secret"))
        before = _state(tool.world, pid)
        got: dict[str, Any] = {}
        for name, key, org, target in (
            ("none", "ana", tool.world.a, str(uuid.uuid4())), ("member", "bob", tool.world.a, pid),
            ("org", "ana", tool.world.b, pid)):
            tool.who(key, org)
            got[name] = (await st.studio_revisions(package_id=target),
                         await st.studio_revisions(package_id=target, act="revert", revision=1))
        return pid, before, got

    pid, before, got = _run(tool.world, go)
    assert got["none"][0]["status"] == 404
    assert got["member"] == got["none"] and got["org"] == got["none"]
    assert pid not in json.dumps(got) and "secret" not in json.dumps(got)
    assert tool.card.shown == [] and _state(tool.world, pid) == before
    assert not [c for c in tool.dispatch.calls if c[0] != "GET"]


def test_r8_the_manifest_of_the_route_gives_the_lines_of_the_card(tool) -> None:
    """The names of the answers of the routes and of the tool agree."""
    ana = _user("ana", tool.world.a)

    async def go() -> Any:
        pid, mid = await _create(ana)
        changed = copy.deepcopy(_manifest(mid))
        changed["objects"][0]["fields"].append({"key": "amount", "type": "number"})
        await _save(ana, pid, changed)
        return await st.studio_revisions(package_id=pid, act="revert", revision=1)

    assert _run(tool.world, go)["ok"] is True
    assert "Record type «visit», field «amount»: goes away" in tool.card.shown[0]["context"]
