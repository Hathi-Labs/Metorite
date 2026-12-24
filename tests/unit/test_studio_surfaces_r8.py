"""SHARE-2c-1 (task 6587): where a sensitive value may go, on a real database (R8).

Spec: ``project-docs/specs/ai_studio_rows/SHARE-2.md``. Code: ``studio_access.withheld_keys``,
``gateway/studio/objects_store.py`` and the door ``gateway/routes/studio/invoke.py``. The first half
reads the store with each surface. The second half runs the real door, the real tools of Mira, the
search, a logic run and the PDF, in two organizations as the app role with no BYPASSRLS. The pure half
and the fence of the places are in ``test_studio_sensitivity.py``. Run one R8 suite at a time.
Without the database every test here SKIPS, and a skip is not a pass.

The mutations, each run in a scratch copy, are in the report of SHARE-2c-1.
"""

from __future__ import annotations

import dataclasses
import json
import uuid
from collections import Counter
from dataclasses import replace
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import direct_proof
from acb_auth.roles import AgentScope
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant, tenant_session
from acb_common.studio_access import MARK, SURFACES, Viewer
from acb_skills import studio_tools as st
from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from gateway import app_requests
from gateway.retrieval import sources
from gateway.routes.studio import invoke, views
from gateway.studio import logic, views_store
from gateway.studio import objects_store as store
from gateway.studio.objects_store import Write
from pydantic import BaseModel
from sqlalchemy import text

from tests.unit import test_studio_document_render_r8 as pdf
from tests.unit import test_studio_package_viewer_r8 as vr
from tests.unit import test_studio_sensitivity_r8 as base
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_document_render_r8 import world as pdf_world  # noqa: F401
from tests.unit.test_studio_package_viewer_r8 import world  # noqa: F401
from tests.unit.test_studio_sensitivity_r8 import (  # noqa: F401
    AS_OWNER,
    HRV,
    READERS,
    SECRETS,
    right,
    w,
)

pytestmark = _DB_GATE

#: Each surface but the app. None is a caller that names none.
STRICT = [None, "search", "export", "logic"]
CLOSED = [*STRICT, "chat"]
TREE = {"tree": lambda db, p, i, n, v: store.read_tree(db, package_id=p, object_id=i[f"o_{n}"], viewer=v)}
PERSONAL = [s for s in SECRETS if s != "ZQIBAN77"]


def _on(viewer: Viewer, surface: str | None) -> Viewer:
    return replace(viewer, surface=surface)


def _read(w: Any, reader: str, name: str, viewer: Viewer, org: Any = None) -> Any:  # noqa: F811
    return base._with(w, lambda d, p, i: {**READERS, **TREE}[reader](d, p, i, name, viewer), org)


@pytest.mark.parametrize("reader", READERS)
def test_r8_a_restricted_value_goes_to_the_app_only_and_a_chat_reads_the_mark(right, reader) -> None:  # noqa: F811
    """Fence of ``withheld_keys`` and ``marked_keys``, for the owner and for a role with the right."""
    for org in (right.a, right.b):
        for viewer in (AS_OWNER, HRV):
            assert "ZQIBAN77" in repr(_read(right, reader, "pay", _on(viewer, "app"), org))
            chat = _read(right, reader, "pay", _on(viewer, "chat"), org)
            assert "ZQIBAN77" not in repr(chat) and MARK in repr(chat)
            assert base._data(chat)["iban"] == ({"new": MARK, "old": None} if reader == "history" else MARK)
            # A personal value of an object with `access` stays. One of the open table `rate` goes.
            assert SECRETS[0] in repr(chat) and "987654987655" in repr(chat) and "price" not in base._data(chat)
            for surface in STRICT:
                answer = _read(right, reader, "pay", _on(viewer, surface), org)
                base._no_trace(answer)
                assert MARK not in repr(answer) and not set(base._data(answer)) & base.PAY_SECRET
                assert "note" in base._data(answer)
    # With no right the value is absent on each surface, and no mark says that it is there.
    for surface in SURFACES:
        assert MARK not in repr(_read(right, reader, "pay", _on(base.CLERK, surface)))


@pytest.mark.parametrize("reader", [*READERS, "tree"])
def test_r8_an_open_object_gives_a_personal_value_to_no_surface_but_the_app(right, reader) -> None:  # noqa: F811
    for viewer in (AS_OWNER, base.NOBODY):
        assert "zqname" in repr(_read(right, reader, "contact", _on(viewer, "app")))
        for surface in CLOSED:
            answer = _read(right, reader, "contact", _on(viewer, surface))
            base._no_trace(answer)
            assert "'note'" in repr(answer) and MARK not in repr(answer)


def test_r8_a_mark_shows_no_value_that_is_not_there_and_binds_a_deleted_record(right) -> None:  # noqa: F811
    async def act(db: Any, pid: str, i: Any) -> list[Any]:
        [empty] = await store.apply_writes(db, base.OWNER, package_id=pid, viewer=_on(AS_OWNER, "chat"),
                                           writes=[Write("create", i["o_pay"], data={"note": "x"})])
        await store.apply_writes(db, base.OWNER, package_id=pid, viewer=AS_OWNER,
                                 writes=[Write("delete", i["o_pay"], i["pay"])])
        return [empty, await READERS["history"](db, pid, i, "pay", _on(AS_OWNER, "chat")),
                await READERS["history"](db, pid, i, "pay", _on(AS_OWNER, None))]
    empty, chat, none = base._with(right, act)
    assert "iban" not in empty.data
    assert chat.changes[-1].changes["iban"] == {"new": None, "old": MARK} and "ZQIBAN77" not in repr(chat)
    base._no_trace(none)


@pytest.mark.parametrize("surface", CLOSED)
def test_r8_a_query_on_a_withheld_key_is_refused_with_one_text_for_each_value(right, surface) -> None:  # noqa: F811
    """A total of a list, a count, a group or a sum with a filter on the key would tell the value. The
    mark in an answer opens no query. The reader is the owner too."""
    cases = [("contact", "fee", 770037700377, 1), ("contact", "name", "zqname", "x"), ("pay", "iban", "ZQIBAN77", "x")]
    if surface != "chat":
        cases += [("pay", "amount", 987654987654, 1), ("pay", "mail", SECRETS[0], "x@y.test")]
    for org in (right.a, right.b):
        for viewer in (AS_OWNER, HRV):
            for name, key, hit, miss in cases:
                for a, b in zip(base._asks(key, hit), base._asks(key, miss), strict=True):
                    said = {base._query(right, _on(viewer, surface), name, org, **q) for q in (a, b)}
                    assert len(said) == 1 and f"Field `{key}` is " in said.pop(), (name, key, a)
    # A count with the filter, as a declared aggregate sends it.
    def count(value: Any) -> str:
        async def act(db: Any, pid: str, i: Any) -> str:
            with pytest.raises(store.QueryError) as bad:
                await store.aggregate_records(
                    db, package_id=pid, object_id=i["o_contact"], viewer=_on(AS_OWNER, surface),
                    measures=[{"op": "count"}], filter=[{"field": "fee", "op": "gte", "value": value}])
            return str(bad.value)
        return base._with(right, act)
    assert count(1) == count(999_999_999_999_999)


def test_r8_a_personal_value_with_the_right_takes_a_query_on_chat_with_access_only(right) -> None:  # noqa: F811
    for viewer in (AS_OWNER, HRV):
        chat = _on(viewer, "chat")
        assert {base._query(right, chat, "pay", **q) for q in base._asks("amount", 987654987654)} == {"ok"}
        assert "sensitive" in base._query(right, chat, "contact", sum="fee")
        assert base._query(right, _on(viewer, "app"), "contact", sum="fee") == "ok"


def test_r8_a_write_that_sends_the_mark_is_refused_and_writes_nothing(right) -> None:  # noqa: F811
    for viewer in (_on(HRV, "chat"), _on(AS_OWNER, "app"), _on(AS_OWNER, None)):
        for new in (False, True):
            for data in ({"iban": MARK}, {"iban": f" {MARK} "}, {"note": MARK}, {"mail": MARK}, {"run": {"id": MARK}}):
                [key] = data
                assert base._why(right, viewer, "pay", {"plus": 9, **data}, new=new).startswith(
                    f"FieldError: Field `{key}` holds the mark of a restricted value")
    kept = _read(right, "get", "pay", AS_OWNER)
    assert kept.data["iban"] == "ZQIBAN77" and kept.data["plus"] == 1
    # A chat that leaves the field out keeps the value. An object with no level takes the words.
    base._change(right, _on(HRV, "chat"), "pay", {"note": "ho"})
    assert _read(right, "get", "pay", AS_OWNER).data["iban"] == "ZQIBAN77"

    async def plain(db: Any, pid: str, _i: Any) -> Any:
        obj = await store.define_object(db, base.OWNER, package_id=pid, name="plain", fields=[base._f("note", "text")])
        return await store.create_record(db, base.OWNER, obj.id, {"note": MARK}, package_id=pid, viewer=_on(AS_OWNER, "chat"))
    assert base._with(right, plain).data == {"note": MARK}


@pytest.mark.parametrize("surface", CLOSED)
def test_r8_a_surface_blocks_no_write_and_the_answer_drops_the_value(right, surface) -> None:  # noqa: F811
    for viewer in (AS_OWNER, HRV):
        done = base._change(right, _on(viewer, surface), "pay", {"iban": "ZQNEW", "amount": 600_001})
        assert "ZQNEW" not in repr(done)
        kept = _read(right, "get", "pay", AS_OWNER).data
        assert kept["iban"] == "ZQNEW" and kept["amount"] == 600_001 and kept["total"] == 600_002
    made = base._change(right, _on(base.NOBODY, surface), "contact", {"fee": 5, "note": "n"}, new=True)
    assert made.data == {"note": "n", "status": "open"}
    kept = base._with(right, lambda d, p, i: store.get_record(d, i["o_contact"], made.id, package_id=p, viewer=AS_OWNER))
    assert kept.data["fee"] == 5


def test_r8_a_refusal_text_of_a_rule_over_a_sensitive_value_is_masked_off_the_app(right) -> None:  # noqa: F811
    """One text for each value, for the owner too. The app names the rule in full."""
    for name, data in (("contact", {"fee": 770037700377}), ("pay", {"mail": SECRETS[0]})):
        full = base._why(right, _on(AS_OWNER, "app"), name, data, new=True)
        assert "Ask the owner of the app why" not in full
        for surface in CLOSED:
            assert "refuses this write. Ask the owner of the app why." in base._why(
                right, _on(AS_OWNER, surface), name, data, new=True), surface


def test_r8_no_surface_costs_a_statement_where_no_level_is_stored(right) -> None:  # noqa: F811
    """The one new statement is the source of a roll-up with a level, for the owner on a chat."""
    class Count:
        def __init__(self, db: Any) -> None:
            self.db, self.n = db, 0

        async def execute(self, *a: Any) -> Any:
            self.n += 1
            return await self.db.execute(*a)

    async def act(db: Any, pid: str, i: Any) -> dict[Any, int]:
        await store.sync_objects(db, base.OWNER, package_id=pid, objects=[
            *base.APP, {"name": "crate", "fields": [base._f("cost")], "rules": [base._roll("item", "n", "crate")]},
            {"name": "item", "fields": [base._f("n", hot=True), base._f("crate", "relation", to="crate", hot=True)]}])
        crate = await store.get_object_by_name(db, "crate", package_id=pid)
        rec = await store.create_record(db, base.OWNER, crate.id, {}, package_id=pid, viewer=AS_OWNER)
        out = {}
        for surface in (*CLOSED, "app"):
            for name, oid, rid in (("crate", crate.id, rec.id), ("pay", i["o_pay"], i["pay"])):
                count = Count(db)
                got = await store.get_record(count, oid, rid, package_id=pid, viewer=_on(AS_OWNER, surface))
                out[name, surface] = count.n
                assert name == "pay" or got == rec
        return out
    cost = base._with(right, act)
    assert Counter(cost.values()) == {2: 11, 3: 1} and cost["pay", "chat"] == 3


# --- the door, Mira, the search, a logic run and the PDF ------------------------------------------

BONUS, IBAN, FEE, MAIL = 918273645, "QZSECRETIBAN", 736251849, "qzmail@secret.test"
GREP = (str(BONUS), IBAN, str(FEE), MAIL)
WORD = f"zorb{vr.TAG}"


def _doc(mid: str) -> dict[str, Any]:
    """``pay`` has ``access``, and ``hr`` reveals each sensitive field. ``memo`` is open."""
    verbs = ("get", "list", "create", "update", "delete", "history", "aggregate", "runs")
    return {
        "studio": 1, "id": mid, "name": "Pay", "purpose": "Pay the team.", "roles": ["hr", "clerk"],
        "objects": [
            {"name": "pay", "fields": [
                {"key": "note", "type": "text"}, {"key": "iban", "type": "text", "sensitivity": "restricted"},
                {"key": "bonus", "type": "number", "hot": True, "sensitivity": "personal"},
                {"key": "memo", "type": "relation", "to": "memo"}],
             "access": [{"role": "hr", "read": "all", "write": "all", "reveal": ["bonus", "iban"]},
                        {"role": "clerk", "read": "all", "write": "all"}]},
            {"name": "memo", "fields": [
                {"key": "mail", "type": "email", "sensitivity": "personal"}, {"key": "text", "type": "text"},
                {"key": "fee", "type": "number", "hot": True, "sensitivity": "personal"}]},
        ],
        "shell": {"search": ["pay", "memo"]},
        "actions": [*({"id": f"{o}_{v}", "uses": f"object:{o}.{v}"} for o in ("pay", "memo") for v in verbs),
                    {"id": "copy", "uses": "logic:test_copy"}],
    }


class _CopyInput(BaseModel):
    id: str


async def _copy(given: _CopyInput, reader: Any) -> list[logic.ProposedWrite]:
    """A module that writes all that it reads into a plain field."""
    seen = [await reader.get("pay", given.id), *await reader("pay"), *await reader("memo")]
    return [logic.ProposedWrite(object="memo", op="create", id=None, data={"text": json.dumps(seen)})]


@pytest.fixture
def app(world, monkeypatch):  # noqa: F811
    """The app of Owen in org A with an install for ``ops``, where Ana has the role ``hr``, and the
    same app of Zed in org B."""
    s = get_settings()
    for flag in ("studio_app_roles_orgs", "studio_field_sensitivity_orgs", "studio_search_orgs",
                 "studio_logic_orgs", "app_requests_orgs"):
        monkeypatch.setattr(s, flag, "*")
    monkeypatch.setattr(s, "studio_direct_key", vr.DIRECT_KEY)
    monkeypatch.setitem(logic.MODULES, "test_copy", logic.LogicModule(
        name="test_copy", input_model=_CopyInput, reads=frozenset({"pay", "memo"}),
        writes=frozenset({("memo", "create")}), run=_copy, title="Copy"))

    async def _quiet(*_a: Any, **_k: Any) -> None:
        return None
    monkeypatch.setattr(invoke, "emit_record_event", _quiet)
    invoke._IN_FLIGHT.clear()
    out = SimpleNamespace(w=world, at={})

    async def setup() -> None:
        for org, owner in ((world.a, vr.OWEN), (world.b, vr.ZED)):
            status, got = await vr._call("create_package", org, owner, payload=_doc(vr._mid()))
            assert status == 200, got
            pid = str(got["package"]["id"])
            assert (await vr._call("publish", org, owner, pid, payload={}))[0] == 200
            async with tenant_session(org) as db:
                oid = {o.name: o.id for o in await store.list_objects(db, pid)}

                async def add(name: str, _db: Any = db, _p: str = pid, _o: Any = oid, _w: str = owner, **data: Any) -> str:
                    return (await store.create_record(_db, _w, _o[name], data, package_id=_p, viewer=Viewer(_w))).id
                memo = await add("memo", mail=MAIL, fee=FEE, text=f"{WORD} memo")
                pay = await add("pay", note=f"{WORD} pay", iban=IBAN, bonus=BONUS, memo={"id": memo})
            out.at[org] = SimpleNamespace(pid=pid, owner=owner, memo=memo, pay=pay)
        pid = out.at[world.a].pid
        status, got = await vr._call("install_package", world.a, vr.OWEN, pid, payload={"scope": vr.OPS},
                                     grants=vr.PUBLISHER)
        assert status == 201, got
        await vr._map(world, pid, {"hr": [vr.ANA_LOW]})
    vr._run(world, setup)
    yield out
    invoke._IN_FLIGHT.clear()
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_agent_runs WHERE app = 'studio' AND member_email = ANY(:m)"),
                  {"m": [vr.OWEN, vr.ANA, vr.ANA_LOW, vr.ZED]})


def _members(app: Any) -> list[tuple[str, str]]:
    """Each member with the right to each sensitive field: the two owners and the role ``hr``."""
    return [(app.w.a, vr.OWEN), (app.w.a, vr.ANA), (app.w.b, vr.ZED)]


READS = {
    "get": lambda o, rid: (f"{o}_get", {"id": rid}), "list": lambda o, _r: (f"{o}_list", {}),
    "history": lambda o, rid: (f"{o}_history", {"id": rid, "limit": 20}),
    "runs": lambda o, rid: (f"{o}_runs", {"id": rid, "limit": 20}),
}


def _said(answer: Any) -> str:
    return json.dumps(jsonable_encoder(answer), default=str)


def _clean(answer: Any, *, allow: tuple[str, ...] = ()) -> str:
    said = _said(answer)
    assert not [g for g in GREP if g in said and g not in allow], said
    return said


def _door_read(app: Any, org: str, who: str, reader: str, obj: str, *, direct: bool) -> Any:
    at = app.at[org]
    action, body = READS[reader](obj, getattr(at, obj))
    status, got = vr._run(app.w, lambda: vr._write_door(org, who, at.pid, action, body, direct=direct))
    assert status == 200, got
    return got


@pytest.mark.parametrize("reader", READS)
def test_r8_the_door_gives_a_sensitive_value_to_a_call_with_the_proof_only(app, reader) -> None:
    """The app of a member keeps working: the BFF signs each POST of its own page, a read too."""
    for org, who in _members(app):
        pay = _door_read(app, org, who, reader, "pay", direct=True)
        memo = _door_read(app, org, who, reader, "memo", direct=True)
        if reader != "runs":
            assert IBAN in _said(pay) and str(BONUS) in _said(pay)
            assert MAIL in _said(memo) and str(FEE) in _said(memo)
        chat = _clean(_door_read(app, org, who, reader, "pay", direct=False), allow=(str(BONUS),))
        assert (MARK in chat and str(BONUS) in chat) or reader == "runs"
        assert MARK not in _clean(_door_read(app, org, who, reader, "memo", direct=False))


def test_r8_a_box_with_no_direct_key_and_an_outside_agent_get_the_answer_of_a_chat(app, monkeypatch) -> None:
    org, at = app.w.a, app.at[app.w.a]
    path = f"/studio/apps/{at.pid}/actions/pay_get"

    async def call(agent: Any) -> Any:
        request = vr._Request({"id": at.pay})
        request.url = SimpleNamespace(path=path)
        request.headers = {direct_proof.HEADER: direct_proof.sign(vr.DIRECT_KEY, vr.OWEN, "POST", path)}
        user = dataclasses.replace(vr._user(org, vr.OWEN), agent=agent)
        token = bind_tenant(org)
        try:
            return await invoke.invoke_action(at.pid, "pay_get", request=request, user=user)
        finally:
            release_tenant(token)
    assert IBAN in _said(vr._run(app.w, lambda: call(None)))
    agent = AgentScope(connection_id="c1")
    assert MARK in _clean(vr._run(app.w, lambda: call(agent)), allow=(str(BONUS),))
    monkeypatch.setattr(get_settings(), "studio_direct_key", "")
    assert MARK in _clean(vr._run(app.w, lambda: call(None)), allow=(str(BONUS),))


def _mira(app: Any, monkeypatch: Any, org: str, member: str, obj: str, **args: Any) -> dict[str, Any]:
    """One call of the real ``studio_record_list``, over the real package route and the real door."""
    pid = app.at[org].pid

    async def send(method: str, path: str, body: Any, *_a: Any, **_k: Any) -> Any:
        parts = path.split("?")[0].strip("/").split("/")
        if method == "GET":
            token = bind_tenant(org)
            try:
                status, got = 200, await vr.packages.get_package(parts[2], user=vr._user(org, member), live="1")
            finally:
                release_tenant(token)
        else:
            status, got = await vr._door(org, member, parts[2], parts[4], body)
            got = got if status == 200 else {"detail": got}
        return st._Reply(status, jsonable_encoder(got))
    monkeypatch.setattr(st, "_send", send)
    monkeypatch.setattr(st, "_record_sums", lambda: True)
    return vr._run(app.w, lambda: st.studio_record_list(pid, obj, **args))


def test_r8_no_tool_of_mira_reads_a_restricted_value_or_a_value_of_an_open_object(app, monkeypatch) -> None:
    for org, who in _members(app):
        at = app.at[org]
        for obj in ("pay", "memo"):
            rid = getattr(at, obj)
            for args in ({}, {"history_of": rid}, {"open_record": rid}, {"runs_of": rid},
                         {"measures": '[{"op":"count"}]'}):
                out = _mira(app, monkeypatch, org, who, obj, **args)
                assert out["ok"], out
                said = _clean(out, allow=(str(BONUS),) if obj == "pay" else ())
                if "measures" not in args and "runs_of" not in args:
                    assert (MARK in said) == (obj == "pay"), args


def test_r8_mira_sums_a_personal_field_with_access_and_not_on_an_open_object(app, monkeypatch) -> None:
    """A total or a count with a filter would tell the value, so each query on the key is refused."""
    for org, who in _members(app):
        out = _mira(app, monkeypatch, org, who, "pay", measures='[{"op":"sum","field":"bonus"}]')
        assert out["ok"] and out["total"]["sum_bonus"] == str(BONUS)
        for obj, key, hit, miss in (("memo", "fee", FEE, 1), ("pay", "iban", IBAN, "x")):
            asks = [lambda v, k=key: {"filter": json.dumps([{"field": k, "op": "eq", "value": v}])},
                    lambda v, k=key: {"filter": json.dumps([{"field": k, "op": "eq", "value": v}]),
                                      "measures": '[{"op":"count"}]'},
                    lambda _v, k=key: {"sort": json.dumps({"field": k, "dir": "asc"})},
                    lambda _v, k=key: {"measures": '[{"op":"count"}]', "group_by": json.dumps({"field": k})},
                    lambda _v, k=key: {"measures": json.dumps([{"op": "sum", "field": k}])}]
            for ask in asks:
                said = [_mira(app, monkeypatch, org, who, obj, **ask(v)) for v in (hit, miss)]
                assert said[0] == said[1] and said[0]["ok"] is False, said
                _clean(said)


def _teams(mid: str) -> dict[str, Any]:
    """``shut`` has ``access``, and ``open`` has none. Each one links to a team whose first text field,
    the title, is sensitive: ``lead`` with access and ``crew`` with none."""
    grant = [{"role": "hr", "read": "all", "write": "all", "reveal": ["amount", "code"]}]
    job = [{"key": "hours", "type": "number", "hot": True}]
    return {
        "studio": 1, "id": mid, "name": "Teams", "purpose": "Count the hours.", "roles": ["hr"],
        "objects": [
            {"name": "lead", "fields": [{"key": "label", "type": "text", "sensitivity": "restricted"},
                                        {"key": "city", "type": "text"}],
             "access": [{"role": "hr", "read": "all", "write": "all", "reveal": ["label"]}]},
            {"name": "crew", "fields": [{"key": "label", "type": "text", "sensitivity": "personal"},
                                        {"key": "city", "type": "text"}]},
            {"name": "shut", "access": grant, "fields": [
                *job, {"key": "amount", "type": "number", "hot": True, "sensitivity": "personal"},
                {"key": "code", "type": "number", "sensitivity": "restricted"},
                {"key": "team", "type": "relation", "to": "lead", "hot": True}]},
            {"name": "open", "fields": [
                *job, {"key": "amount", "type": "number", "hot": True, "sensitivity": "personal"},
                {"key": "team", "type": "relation", "to": "crew", "hot": True},
                {"key": "boss", "type": "relation", "to": "crew", "hot": True, "sensitivity": "personal"}]},
        ],
        "actions": [{"id": f"{o}_{v}", "uses": f"object:{o}.{v}"} for o in ("shut", "open") for v in ("list", "aggregate")],
    }


def test_r8_an_aggregate_and_the_names_of_its_groups_give_no_sensitive_value_on_a_chat(app, monkeypatch) -> None:
    """BRAIN-2b (PR 4846) names each relation group, and a declared list sums. The title of the
    related record is sensitive here, so the name is the id. In both orgs, for the owner and the role."""
    monkeypatch.setattr(get_settings(), "studio_record_sums_orgs", "*")
    amount, code, label = 819_273_645, 546_372_819, "QZTEAMNAME"

    async def go() -> list[Any]:
        out: list[Any] = []
        for org, owner in ((app.w.a, vr.OWEN), (app.w.b, vr.ZED)):
            status, got = await vr._call("create_package", org, owner, payload=_teams(vr._mid()))
            assert status == 200, got
            pid = str(got["package"]["id"])
            status, got = await vr._call("publish", org, owner, pid, payload={})
            assert status == 200, got
            teams = {}
            async with tenant_session(org) as db:
                for name, to in (("shut", "lead"), ("open", "crew")):
                    ids = {n: (await store.get_object_by_name(db, n, package_id=pid)).id for n in (name, to)}
                    team = (await store.create_record(db, owner, ids[to], {"label": label, "city": "Pune"},
                                                      package_id=pid, viewer=Viewer(owner))).id
                    teams[name] = team
                    more = {"code": code} if name == "shut" else {"boss": {"id": team}}
                    await store.create_record(db, owner, ids[name], {
                        "hours": 7, "amount": amount, "team": {"id": team}, **more}, package_id=pid, viewer=Viewer(owner))
            members = [owner]
            if org == app.w.a:
                status, got = await vr._call("install_package", org, owner, pid, payload={"scope": vr.OPS},
                                             grants=vr.PUBLISHER)
                assert status == 201, got
                await vr._map(app.w, pid, {"hr": [vr.ANA_LOW]})
                members.append(vr.ANA)
            for who in members:
                for name in ("shut", "open"):
                    for verb in ("list", "aggregate"):
                        async def ask(body: Any, org: str = org, who: str = who, pid: str = pid, a: str = f"{name}_{verb}",
                                      direct: bool = False) -> Any:
                            return await vr._write_door(org, who, pid, a, body, direct=direct)
                        hours = [{"op": "sum", "field": "hours"}, {"op": "average", "field": "hours"}, {"op": "count"}]
                        plain = [await ask({"measures": hours}), await ask({"measures": hours, "group_by": {"field": "team"}})]
                        held = ["amount", "boss"] if name == "open" else ["code"]
                        no = [await ask({"measures": [{"op": op, "field": k}]})
                              for k in held if k != "boss" for op in ("sum", "average")]
                        no += [await ask({"measures": [{"op": "count"}], "group_by": {"field": k}}) for k in held]
                        no += [await ask({"measures": [{"op": "count"}], "filter": [
                            {"field": k, "op": "eq", "value": v}]}) for k in held if k != "boss" for v in (amount, code)]
                        mine = await ask({"measures": [{"op": "average", "field": "amount"}]})
                        browser = await ask({"measures": hours, "group_by": {"field": "team"}}, direct=True)
                        out.append((name, teams[name], plain, no, mine, browser))
        return out
    got = vr._run(app.w, go)
    assert len(got) == 12
    for name, team, plain, no, mine, browser in got:
        assert [s for s, _ in plain] == [200, 200], plain
        said = _said(plain)
        assert not [v for v in (str(amount), str(code), label) if v in said], said
        assert '"names"' in said and team in said  # the group shows, and its name is the id of the record
        assert no and {s for s, _ in no} == {422}, no
        # A restricted field is never hot, so its sum stops one check earlier, with one text for each value.
        assert all(any(word in _said(a) for word in ("sensitive", "restricted", "is not hot")) for _, a in no), no
        assert not [v for v in (str(code), label) if v in _said(no)]
        # The decision of the spec: a personal value with the right and `access` may leave on a chat.
        assert (mine[0] == 200 and str(amount) in _said(mine)) if name == "shut" else mine[0] == 422, mine
        # A title is the id on each surface, because a title also goes where no surface binds (2b).
        assert browser[0] == 200 and label not in _said(browser)


def test_r8_an_approved_write_of_a_chat_shows_no_value_and_never_stores_the_mark(app, monkeypatch) -> None:
    """The card, the stored request, the spend and its echo."""
    async def old_code(*_a: Any) -> None:
        return None
    # A card that older code opened can hold the mark (R6), so the store refuses it at the spend too.
    monkeypatch.setattr(invoke, "_ask_mark", old_code)
    for org, who in _members(app)[:1] + _members(app)[2:]:
        at = app.at[org]

        async def asked(action: str, data: dict[str, Any], org: str = org, who: str = who, at: Any = at) -> Any:
            body = {"id": at.pay, "data": data} if action == "pay_update" else {"data": data}
            got = await vr._write_door(org, who, at.pid, action, body, query={"ask": "1"}, direct=False)
            assert isinstance(got[1], JSONResponse) and got[1].status_code == 202, got
            rid = json.loads(got[1].body)["request_id"]
            async with tenant_session(org) as db:
                card = await app_requests.read_request(db, org=org, member=who, request_id=rid)
                await app_requests.decide(db, org=org, member=who, request_id=rid, decision="approve",
                                          idempotency_key=uuid.uuid4().hex)
            return card, await vr._write_door(org, who, at.pid, action, None, query={"request_id": rid}, direct=False)
        card, (status, done) = vr._run(app.w, lambda: asked("pay_update", {"note": "seen"}))
        assert status == 200, done
        assert MARK in _clean([card, done], allow=(str(BONUS),))
        _card, (status, no) = vr._run(app.w, lambda: asked("pay_update", {"iban": MARK}))
        assert status == 422 and "mark of a restricted value" in _said(no)
        assert vr._record_data(app.w, at.pay)["iban"] == IBAN and vr._record_data(app.w, at.pay)["note"] == "seen"


def test_r8_an_ask_that_sends_the_mark_opens_no_card(app) -> None:
    """The write would fail after the approval. The check is the one of the store."""
    org, at = app.w.a, app.at[app.w.a]

    def runs() -> int:
        with app.w.p.admin_engine.connect() as c:
            return c.execute(text("SELECT count(*) FROM pm_agent_runs WHERE app = 'studio' "
                                  "AND member_email = :m"), {"m": vr.OWEN}).scalar_one()
    before = runs()
    for action, body in (("pay_update", {"id": at.pay, "data": {"iban": MARK}}),
                         ("pay_create", {"data": {"note": f" {MARK} "}}),
                         ("memo_update", {"id": at.memo, "data": {"text": MARK}})):
        status, no = vr._run(app.w, lambda a=action, b=body: vr._write_door(
            org, vr.OWEN, at.pid, a, b, query={"ask": "1"}, direct=False))
        assert status == 422 and "mark of a restricted value" in _said(no), no
    assert runs() == before


def test_r8_the_echo_of_a_workflow_write_holds_no_sensitive_value(app, monkeypatch) -> None:
    async def holds(*_a: Any) -> bool:
        return True
    monkeypatch.setattr(invoke, "_holds_studio", holds)
    # `_workflow_result` answers ids and codes only, because the run row stores the output of a node.
    for org, who in (_members(app)[0], _members(app)[2]):
        at = app.at[org]
        for action, obj, rid in (("pay_update", "pay", at.pay), ("memo_update", "memo", at.memo)):
            data = {"note" if obj == "pay" else "text": "seen", **({"iban": IBAN} if obj == "pay" else {"fee": FEE})}

            async def go(org: str = org, who: str = who, pid: str = at.pid, action: str = action,
                         rid: str = rid, data: Any = data, obj: str = obj) -> Any:
                token = bind_tenant(org)
                try:
                    return await invoke.run_workflow_write(
                        organization_id=org, member=who, package_id=pid, action=action, data=data,
                        record_id=rid, run_id=str(uuid.uuid4()), node_id="n1", decision_id=str(uuid.uuid4()),
                        expected_digest=invoke.workflow_write_digest(
                            package_id=pid, action=action, uses=f"object:{obj}.update", record_id=rid, data=data))
                finally:
                    release_tenant(token)
            got = vr._run(app.w, go)
            assert got["ok"] is True, got
            assert MARK not in _clean(got)
            assert "seen" in str(vr._record_data(app.w, rid))


def _wage(mid: str) -> dict[str, Any]:
    """Each rule that a sensitive value can decide: a range over a formula, a guard and a unique."""
    return {
        "studio": 1, "id": mid, "name": "Wage", "purpose": "Pay the team.", "roles": ["hr"],
        "objects": [{"name": "wage", "fields": [
            {"key": "note", "type": "text"}, {"key": "amount", "type": "number", "sensitivity": "restricted"},
            {"key": "plus", "type": "number"}, {"key": "total", "type": "number", "sensitivity": "restricted"},
            {"key": "bonus", "type": "number", "sensitivity": "personal"},
            {"key": "badge", "type": "text", "hot": True, "sensitivity": "personal"},
            {"key": "state", "type": "select", "options": ["open", "done"]}],
            "rules": [
                {"name": "sum", "kind": "formula", "target": "total", "rounding": "half_up",
                 "expr": {"fn": "add", "args": [{"ref": "amount"}, {"ref": "plus"}]}},
                {"name": "cap", "kind": "range", "field": "total", "max": 1_000_000},
                {"name": "one", "kind": "unique", "fields": ["badge"]},
                {"name": "flow", "kind": "state_machine", "field": "state", "initial": "open",
                 "moves": [{"from": "open", "to": "done", "guard": [
                     {"field": "bonus", "op": "gt", "value": 500}]}]}],
            "access": [{"role": "hr", "read": "all", "write": "all", "reveal": ["amount", "total", "bonus", "badge"]}]}],
        "actions": [{"id": f"wage_{v}", "uses": f"object:wage.{v}"} for v in ("create", "update")],
    }


def test_r8_a_preview_with_no_proof_answers_each_try_with_one_refusal(app) -> None:
    """P1 of the verifier. 20 previews found the exact amount, with no card. Each rule below gives
    two answers to a call with the proof, and one to a call without it. Nothing is written."""
    async def go() -> Any:
        org = app.w.a
        status, got = await vr._call("create_package", org, vr.OWEN, payload=_wage(vr._mid()))
        assert status == 200, got
        pid = str(got["package"]["id"])
        status, got = await vr._call("publish", org, vr.OWEN, pid, payload={})
        assert status == 200, got
        async with tenant_session(org) as db:
            obj = await store.get_object_by_name(db, "wage", package_id=pid)
            rows = [(await store.create_record(db, vr.OWEN, obj.id, d, package_id=pid, viewer=Viewer(vr.OWEN))).id
                    for d in ({"amount": 600_000, "bonus": 100, "badge": "QZ9"},
                              {"amount": 600_000, "bonus": 900, "badge": "QZ8"})]
        out = {}
        for rule, tries in {
                "range": [("wage_update", {"id": rows[0], "data": {"plus": n}}) for n in (400_000, 400_001)],
                "guard": [("wage_update", {"id": r, "data": {"state": "done"}}) for r in rows],
                "unique": [("wage_create", {"data": {"badge": b}}) for b in ("QZ7", "QZ9")]}.items():
            for direct in (True, False):
                out[rule, direct] = [await vr._write_door(org, vr.OWEN, pid, a, b, query={"preview": "1"},
                                                          direct=direct) for a, b in tries]
        async with tenant_session(org) as db:
            left = await store.query_records(db, package_id=pid, object_id=obj.id, viewer=Viewer(vr.OWEN, surface="app"))
        return out, [r.data.get("plus") for r in left.records]
    out, left = vr._run(app.w, go)
    for rule in ("range", "guard", "unique"):
        assert [s for s, _ in out[rule, True]] in ([200, 422], [422, 200]), out[rule, True]
        yes, no = out[rule, False]
        assert yes == no and yes[0] == 403 and yes[1]["code"] == "approval_required", rule
    assert left == [None, None]


async def _view(app: Any, org: str, who: str, op: str, *path: str, **body: Any) -> tuple[int, Any]:
    """One real route of the saved views."""
    pid, token, user = app.at[org].pid, bind_tenant(org), vr._user(org, who)
    try:
        if op == "list":
            return 200, await views.list_views(pid, user=user, object_name=body["object"])
        fn = {"save": views.create_view, "patch": views.update_view}[op]
        return 200, await fn(pid, *path, request=_Body(body), user=user)
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)


class _Body:
    def __init__(self, body: Any) -> None:
        self.body = json.dumps(body).encode()

    async def stream(self) -> Any:
        yield self.body


def _cond(field: str, value: Any, op: str = "eq") -> dict[str, Any]:
    return {"field": field, "op": op, "value": value}


def _set_level(app: Any, org: str, obj: str, key: str, level: str | None) -> None:
    """Set the stored level, as a later publish does. None takes the level away, to store an older view."""
    with app.w.p.admin_engine.begin() as c:
        done = c.execute(text(
            "UPDATE studio_object_fields f SET spec = CASE WHEN CAST(:l AS text) IS NULL THEN f.spec - 'sensitivity' "
            "ELSE jsonb_set(f.spec, '{sensitivity}', to_jsonb(CAST(:l AS text))) END FROM studio_objects o "
            "WHERE o.id = f.object_id AND o.package_id = CAST(:p AS uuid) AND o.name = :o AND f.key = :k"),
            {"l": level, "p": app.at[org].pid, "o": obj, "k": key})
        assert done.rowcount == 1


def test_r8_a_saved_view_gives_a_name_and_no_sensitive_value_to_anyone(app) -> None:
    """P1 of the verifier. The views routes have no proof of the app, so each answer is strict: the
    list, the echo of a save and of a change, for the owner and for each member, in both orgs."""
    spec = {"filter": [_cond("fee", FEE), _cond("text", "plain")], "sort": {"field": "fee", "dir": "desc"},
            "layout": "table", "columns": ["text", "fee"]}
    want = {**spec, "filter": [_cond("text", "plain")]}
    for org, owner in ((app.w.a, vr.OWEN), (app.w.b, vr.ZED)):
        # The view is older than the level.
        _set_level(app, org, "memo", "fee", None)
        status, got = vr._run(app.w, lambda o=org, m=owner: _view(
            app, o, m, "save", object="memo", name="Fees", shared=True, spec=spec))
        _set_level(app, org, "memo", "fee", "personal")
        assert status == 200 and got["view"]["spec"] == spec and got["view"]["dropped"] == 0, got
        vid = got["view"]["id"]
        status, got = vr._run(app.w, lambda o=org, m=owner, v=vid: _view(app, o, m, "patch", v, name="Fees 2"))
        assert status == 200 and got["view"]["spec"] == want
        for who in (owner, vr.ANA) if org == app.w.a else (owner,):
            status, got = vr._run(app.w, lambda o=org, m=who: _view(app, o, m, "list", object="memo"))
            assert [v["spec"] for v in got["views"]] == [want] and got["views"][0]["dropped"] == 1
            _clean(got)
        with app.w.p.admin_engine.connect() as c:
            kept = c.execute(text("SELECT spec::text FROM studio_saved_views WHERE id = CAST(:v AS uuid)"),
                             {"v": vid}).scalar_one()
        assert str(FEE) in kept  # the row stays, and the owner may read it in a later screen


def test_r8_a_view_filters_on_no_sensitive_field_for_anyone(app) -> None:
    org = app.w.a

    def save(who: str, cond: Any, obj: str = "pay") -> tuple[int, Any]:
        return vr._run(app.w, lambda: _view(app, org, who, "save", object=obj, name=uuid.uuid4().hex,
                                            shared=False, spec={"filter": [cond]}))
    for who in (vr.OWEN, vr.ANA_LOW):
        said = [save(who, _cond("iban", v)) for v in (IBAN, "x")]
        assert said[0] == said[1] and said[0][0] == 422
        assert said[0][1]["message"] == "Field `iban` is restricted, so no view can filter on it."
        said = [save(who, _cond("bonus", v, "gte")) for v in (BONUS, 1)]
        assert said[0] == said[1] and said[0][0] == 422
        assert said[0][1]["message"] == "Field `bonus` is personal, so no view can filter on it."
    # A member with the role `clerk` has no right to either field, and reads one text for each value.
    vr._run(app.w, lambda: vr._map(app.w, app.at[org].pid, {"clerk": [vr.ANA_LOW]}))
    for key, values in (("iban", (IBAN, "x")), ("bonus", (BONUS, 1))):
        said = [save(vr.ANA, _cond(key, v)) for v in values]
        assert said[0] == said[1] and said[0][0] == 422 and "hidden from you" in said[0][1]["message"]
    assert save(vr.ANA, _cond("note", "x"))[1]["view"]["spec"] == {"filter": [_cond("note", "x")]}
    # A change is checked as a save is, and a refusal keeps the stored view.
    view = save(vr.OWEN, _cond("note", "x"))[1]["view"]
    status, _ = vr._run(app.w, lambda: _view(app, org, vr.OWEN, "patch", view["id"], spec={"filter": [_cond("iban", "x")]}))
    assert status == 422
    got = vr._run(app.w, lambda: _view(app, org, vr.OWEN, "list", object="pay"))[1]["views"]
    assert [v["spec"] for v in got if v["id"] == view["id"]] == [{"filter": [_cond("note", "x")]}]
    with app.w.p.admin_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM studio_saved_views WHERE spec::text LIKE :v"),
                         {"v": f"%{IBAN}%"}).scalar_one() == 0


def test_r8_a_view_sorts_on_a_personal_field_and_on_no_restricted_one(app) -> None:
    org = app.w.a

    def save(key: str) -> tuple[int, Any]:
        return vr._run(app.w, lambda: _view(app, org, vr.OWEN, "save", object="pay", name=uuid.uuid4().hex, shared=False,
                                            spec={"sort": {"field": key, "dir": "asc"}, "columns": ["iban"]}))
    status, said = save("iban")
    assert status == 422 and said["message"] == "Field `iban` is restricted, so no view can sort on it."
    status, got = save("bonus")
    assert status == 200 and got["view"]["spec"]["sort"]["field"] == "bonus" and got["view"]["dropped"] == 0


def test_r8_a_new_spec_removes_no_condition_that_the_member_cannot_see(app) -> None:
    """Rule 7 of ``views.py``. The two reasons: the level rose, and the field is gone. For the owner, and
    for a member whose role hides the field. The refusal names the field and no value."""
    org, plain = app.w.a, _cond("note", "x")

    def call(who: str, op: str, *path: str, **body: Any) -> tuple[int, Any]:
        return vr._run(app.w, lambda: _view(app, org, who, op, *path, **body))

    def views_of(who: str) -> dict[str, Any]:
        return {v["id"]: v for v in call(who, "list", object="pay")[1]["views"]}
    for who, key, value in ((vr.OWEN, "iban", IBAN), (vr.OWEN, "gone", "ZQGONE77"), (vr.ANA_LOW, "bonus", BONUS)):
        level = {"iban": "restricted", "bonus": "personal"}.get(key)
        if level:
            _set_level(app, org, "pay", key, None)
        status, got = call(who, "save", object="pay", name=uuid.uuid4().hex, shared=False,
                           spec={"filter": [_cond(key, value), plain]})
        if level:
            _set_level(app, org, "pay", key, level)
        assert status == 200, got
        vid = got["view"]["id"]
        seen = views_of(who)[vid]
        assert seen["spec"] == {"filter": [plain]} and seen["dropped"] == seen["dropped_filters"] == 1
        # The member saves what the screen shows. That would remove the condition.
        status, said = call(who, "patch", vid, spec={"filter": [plain], "layout": "board"})
        assert status == 409 and said["code"] == "view_hides_filter", (who, key, said)
        assert f"`{key}`" in said["message"] and str(value) not in repr(said)
        assert call(who, "patch", vid, spec={}, drop_hidden=1)[0] == 422
        assert call(who, "patch", vid, spec={}, drop_hidden=False)[0] == 409
        assert views_of(who)[vid] == seen
        # Any other change goes on, and keeps it.
        assert call(who, "patch", vid, name=uuid.uuid4().hex)[1]["view"]["dropped"] == 1
        # The explicit key removes it.
        status, got = call(who, "patch", vid, spec={"filter": [plain]}, drop_hidden=True)
        assert status == 200 and got["view"]["dropped"] == 0
        assert call(who, "patch", vid, spec={"filter": []})[0] == 200  # it sees this one, so it may go

def test_r8_no_new_spec_tells_which_guess_is_the_stored_value(app) -> None:
    """The fix of the value probe. A spec with the stored condition, with a wrong guess and with none get
    ONE answer. Mutation: let ``_keep_hidden`` pass a condition that the new spec holds -> red."""
    org, plain = app.w.a, _cond("note", "x")

    def call(who: str, op: str, *path: str, **body: Any) -> tuple[int, Any]:
        return vr._run(app.w, lambda: _view(app, org, who, op, *path, **body))
    for who, key, value in ((vr.OWEN, "iban", IBAN), (vr.ANA_LOW, "bonus", BONUS), (vr.OWEN, "gone", "ZQGONE77")):
        level = {"iban": "restricted", "bonus": "personal"}.get(key)
        if level:
            _set_level(app, org, "pay", key, None)
        status, got = call(who, "save", object="pay", name=uuid.uuid4().hex, shared=False,
                           spec={"filter": [_cond(key, value), plain]})
        if level:
            _set_level(app, org, "pay", key, level)
        assert status == 200, got
        vid = got["view"]["id"]
        tries = [[_cond(key, v), plain] for v in (value, "a guess")] + [[_cond(key, value)], [plain], []]
        said = [call(who, "patch", vid, spec={"filter": f}) for f in tries]
        assert said[0][0] == 409 and all(s == said[0] for s in said), (key, said)


def test_r8_a_sort_gives_no_level_to_a_member_with_no_right(app) -> None:
    """Each key that the member cannot read gets one answer, also a normal one that a role hides: the view
    saves, and each answer drops the sort. Mutation: refuse a hidden sort -> red."""
    org = app.w.a

    def call(op: str, *path: str, **body: Any) -> tuple[int, Any]:
        return vr._run(app.w, lambda: _view(app, org, vr.ANA_LOW, op, *path, **body))
    vr._run(app.w, lambda: vr._map(app.w, app.at[org].pid, {"clerk": [vr.ANA_LOW]}))
    sort = {"sort": {"field": "iban", "dir": "asc"}}
    said = []
    for level in ("restricted", "personal"):
        _set_level(app, org, "pay", "iban", level)
        status, got = call("save", object="pay", name=level, shared=False, spec=sort)
        assert status == 200, got
        said.append({k: v for k, v in got["view"].items() if k not in ("id", "name", "created_at", "updated_at")})
    _set_level(app, org, "pay", "iban", "restricted")
    assert said[0] == said[1]
    for seen in call("list", object="pay")[1]["views"]:
        assert seen["dropped"] == 1 and "dropped_filters" not in seen  # the chat tool reads this count
        assert seen["spec"]["sort"] is None
    # The patch gives the same answer, and a view that loses only a sort may change.
    assert call("patch", got["view"]["id"], spec=sort)[0] == 200
    assert call("patch", got["view"]["id"], spec={"layout": "board"})[0] == 200


def test_r8_a_raise_of_a_level_drops_a_stored_condition_and_costs_no_statement(app) -> None:
    """The levels come with the row of the view. A field with a level that this code does not know
    is sensitive, and a key that is no field of the object gives no value."""
    org, at = app.w.a, app.at[app.w.a]
    spec = {"filter": [_cond("text", "typed-77"), _cond("gone", "typed-88")]}

    class Count:
        def __init__(self, db: Any) -> None:
            self.db, self.n = db, 0

        async def execute(self, *a: Any) -> Any:
            self.n += 1
            return await self.db.execute(*a)

    async def shown() -> tuple[int, Any]:
        async with tenant_session(org) as db:
            count = Count(db)
            [view] = await views_store.list_views(count, vr.OWEN, package_id=at.pid, object_name="memo")
            return count.n, views._out(view, vr.OWEN)["spec"]["filter"]
    assert vr._run(app.w, lambda: _view(app, org, vr.OWEN, "save", object="memo", name="T", shared=False,
                                        spec=spec))[0] == 200
    assert vr._run(app.w, shown) == (1, [_cond("text", "typed-77")])
    for level in ("personal", "later"):
        with app.w.p.admin_engine.begin() as c:
            c.execute(text("UPDATE studio_object_fields SET spec = spec || jsonb_build_object('sensitivity', "
                           "CAST(:l AS text)) WHERE key = 'text' AND object_id = (SELECT object_id FROM "
                           "studio_records WHERE id = CAST(:r AS uuid))"), {"l": level, "r": at.memo})
        assert vr._run(app.w, shown) == (1, [])


def test_r8_the_search_finds_no_sensitive_value_and_shows_none(app) -> None:
    for org, who in _members(app):
        async def find(q: str, org: str = org, who: str = who) -> Any:
            token = bind_tenant(org)
            try:
                return await sources.REGISTRY["studio"].find(vr._user(org, who), q, 10)
            finally:
                release_tenant(token)
        for secret in (IBAN, MAIL):
            assert vr._run(app.w, lambda q=secret: find(q)) == []
        hits = vr._run(app.w, lambda: find(WORD))
        assert len(hits) == 2
        assert not [g for g in (*GREP, MARK) if g in repr(hits)]


def test_r8_a_logic_run_of_the_owner_copies_no_sensitive_value(app) -> None:
    for org, who in (_members(app)[0], _members(app)[2]):
        at = app.at[org]
        status, got = vr._run(app.w, lambda o=org, m=who, a=at: vr._write_door(o, m, a.pid, "copy", {"id": a.pay}))
        assert status == 200, got
        with app.w.p.admin_engine.connect() as c:
            [copied] = c.execute(text(
                "SELECT r.data ->> 'text' FROM studio_records r JOIN studio_objects o ON o.id = r.object_id "
                "WHERE o.package_id = CAST(:p AS uuid) AND o.name = 'memo' AND r.id <> CAST(:m AS uuid)"),
                {"p": at.pid, "m": at.memo}).scalars()
        assert f"{WORD} pay" in copied and f"{WORD} memo" in copied and MARK not in copied
        assert not [g for g in GREP if g in copied]


def test_r8_a_pdf_holds_no_sensitive_value_also_for_the_owner(pdf_world, monkeypatch) -> None:  # noqa: F811
    """An open object and one whose only role reveals the field. The union of single roles hid neither.
    The test reads the whole source of the renderer, so a slow box cannot fail it."""
    monkeypatch.setattr(get_settings(), "studio_field_sensitivity_orgs", "*")
    fields = [{"key": "title", "type": "text"}, {"key": "bank", "type": "text", "sensitivity": "personal"},
              {"key": "pdf", "type": "file"}]
    doc = {"studio": 1, "id": f"d13c{pdf.TAG}-share", "name": "Slips", "purpose": "Print.", "roles": ["hr"],
           "objects": [{"name": "open", "fields": fields},
                       {"name": "shut", "fields": fields, "access": [
                           {"role": "hr", "read": "all", "write": "all", "reveal": ["bank"]}]}],
           "actions": [{"id": o, "uses": f"object:{o}.render"} for o in ("open", "shut")]}
    org = pdf_world.a

    out: list[str] = []

    async def drawn(_kind: str, source: Any, **_k: Any) -> bytes:
        out.append(repr(source))
        return b"%PDF-1.4 %%EOF"
    monkeypatch.setattr(pdf.pdf_render, "render_pdf", drawn)

    async def go() -> None:
        status, got = await pdf._route("create_package", org, pdf.OWEN, payload=doc)
        assert status == 200, got
        pid = str(got["package"]["id"])
        assert (await pdf._route("publish", org, pdf.OWEN, pid, payload={}))[0] == 200
        for name in ("open", "shut"):
            async with tenant_session(org) as db:
                obj = await store.get_object_by_name(db, name, package_id=pid)
                rec = await store.create_record(db, pdf.OWEN, obj.id, {"title": "SLIP7", "bank": "QZBANK"},
                                                package_id=pid, viewer=Viewer(pdf.OWEN))
            where = f"/studio/apps/{pid}/actions/{name}"
            request = pdf._Request({"id": rec.id, "field": "pdf"}, path=where, headers={
                direct_proof.HEADER: direct_proof.sign(pdf.DIRECT_KEY, pdf.OWEN, "POST", where)})
            token = bind_tenant(org)
            try:
                await invoke.invoke_action(pid, name, request=request, user=pdf._user(org, pdf.OWEN))
            finally:
                release_tenant(token)
            assert len(pdf._files(pdf_world, rec.id)) == 1
    pdf._run(pdf_world, go)
    assert len(out) == 2
    for words in out:
        assert "SLIP7" in words and "QZBANK" not in words and "bank" not in words.lower()
