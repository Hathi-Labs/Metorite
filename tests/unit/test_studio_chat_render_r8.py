"""WS-STU BRAIN-3: Mira makes the PDF of one record from the chat, on a real database (R8).

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-3.md``. The door runs whole, as the
app role with FORCE RLS. The world is the one of
``test_studio_document_render_r8.py``: Owen owns an app in org A, and Zed owns
one in org B. A call here holds no proof, so it is delegated, as a call of the
chat tool is. ``render_pdf`` is the real renderer, except in the race case.

The number of each case is the number of the check in the row, and each case
names its mutation. The builder ran each mutation on 2026-12-23.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant, tenant_session
from acb_skills import studio_tools as st
from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from gateway import app_requests, pdf_render
from gateway.routes.studio import core_write, invoke, packages

from tests.unit import test_studio_document_render_r8 as dr
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_document_render_r8 import hr, world  # noqa: F401

pytestmark = _DB_GATE

BEN = f"ben.{dr.TAG}@d13c.test"


@pytest.fixture
def chat(world, monkeypatch):  # noqa: F811
    """The three flags on, and a count of the renders. ``w.fail`` makes the
    renderer raise."""
    w = world
    monkeypatch.setattr(get_settings(), "app_requests_orgs", "*")
    monkeypatch.setattr(get_settings(), "studio_chat_render_orgs", "*")
    w.renders, w.fail = 0, None
    real = pdf_render.render_pdf

    async def counted(*args: Any, **kwargs: Any) -> bytes:
        w.renders += 1
        if w.fail is not None:
            raise w.fail
        return await real(*args, **kwargs)

    monkeypatch.setattr(pdf_render, "render_pdf", counted)
    yield w
    dr._admin(w, "DELETE FROM pm_agent_runs WHERE app = 'studio' AND member_email LIKE :e",
              e=dr._EMAIL_LIKE)


async def _call(w: Any, payload: Any = None, rid: str | None = None, *, org: str | None = None,
                email: str = dr.OWEN, pid: str | None = None) -> tuple[int, Any]:
    """The real door with no proof: an ask, or the resend of the request *rid*."""
    org, pid = org or w.a, pid or w.pid
    request = dr._Request(payload, path=f"/studio/apps/{pid}/actions/slip")
    request.query_params = {"ask": "1"} if rid is None else {"request_id": rid}
    token = bind_tenant(org)
    try:
        found = await invoke.invoke_action(pid, "slip", request=request, user=dr._user(org, email))
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)
    if isinstance(found, JSONResponse):
        return found.status_code, json.loads(found.body)
    return 200, found


async def _decide(w: Any, rid: str, decision: str = "approve") -> None:
    async with tenant_session(w.a) as db:
        await app_requests.decide(db, org=w.a, member=dr.OWEN, request_id=rid,
                                  decision=decision, idempotency_key=uuid.uuid4().hex)


async def _asked(w: Any, decision: str | None = "approve", record: str | None = None) -> str:
    status, got = await _call(w, {"id": record or w.r1, "field": "pdf"})
    assert status == 202, got
    if decision is not None:
        await _decide(w, got["request_id"], decision)
    return str(got["request_id"])


async def _request(w: Any, rid: str) -> dict[str, Any]:
    async with tenant_session(w.a) as db:
        found = await app_requests.read_request(db, org=w.a, member=dr.OWEN, request_id=rid)
    assert found is not None
    return found


async def _state(w: Any, rid: str) -> str:
    return str((await _request(w, rid))["state"])


def _move(w: Any) -> None:
    dr._admin(w, "UPDATE studio_records SET data = data || '{\"title\": \"Edited\"}', "
                 "updated_at = now() WHERE id = CAST(:r AS uuid)", r=w.r1)


def _code(got: tuple[int, Any]) -> tuple[int, str]:
    return got[0], got[1]["code"]


# ── 1. The ask ─────────────────────────────────────────────────────────────


def test_r8_1_an_ask_opens_one_card_and_makes_no_pdf(chat) -> None:
    """Mutation: call ``_render_pdf`` in ``_run_render_ask`` -> red. Mutation: drop the
    ``files``, the ``title`` or the ``class_line`` of ``_open_render_card`` -> red.
    Mutation: send the class line with no old file -> red."""
    w = chat

    async def go() -> Any:
        first = await _call(w, {"id": w.r1, "field": "pdf"})
        again = await _call(w, {"id": w.r1, "field": "pdf"})
        plain = await _request(w, first[1]["request_id"])
        assert w.renders == 0 and dr._files(w, w.r1) == []
        # With a file in the field, the card names the file that the PDF replaces.
        assert (await dr._render(w.a, dr.OWEN, w.pid, w.r1))[0] == 200
        full = await _request(w, await _asked(w, None))
        return first, again, plain, full

    first, again, plain, full = dr._run(w, go)
    assert first[0] == 202 and first[1]["state"] == "awaiting", first
    assert again[1]["request_id"] == first[1]["request_id"], "a second ask finds the first"
    assert plain["class"] == "B" and plain["op"] == "slip"
    assert plain["card"]["title"] == (
        "Make the PDF of a record of invoice in its field pdf. "
        "The PDF shows the record and its lines at the time it is made.")
    # The class line of each other class B card stays as it is, byte for byte.
    assert plain["card"]["class_line"] == f"You can undo this in {plain['card']['app_name']}."
    assert full["card"]["class_line"] == "You cannot undo this: the old file is deleted."
    assert full["class"] == "B"
    assert "files" not in plain["card"]
    assert plain["call"]["body"] == {"id": w.r1, "field": "pdf"} and plain["call"]["if_match"]
    assert plain["call"]["if_match"].endswith(" app_version=1")
    assert full["card"]["title"].endswith("It replaces 1 file, and the old file is deleted.")
    assert full["card"]["files"] == [
        {"field": "pdf", "change": "remove", "name": "invoice — INV 7.pdf"}]
    asked = [a for a in dr._audits(w, w.pid) if a.get("outcome") == "asked"]
    assert len(asked) == 3 and asked[0]["request_id"] == first[1]["request_id"]


# ── 2 and 3. The spend, once ───────────────────────────────────────────────


def test_r8_2_and_3_one_resend_writes_one_pdf_and_the_next_is_spent(chat) -> None:
    """Mutation: drop ``via`` in ``_spend_render`` -> red. Mutation: return *asked* from
    ``_approved_render`` with no test spend -> red (a second render starts)."""
    w = chat

    async def go() -> Any:
        rid = await _asked(w)
        ran = await _call(w, rid=rid)
        served = await dr._get(w.a, dr.OWEN, w.pid, w.r1, ran[1]["file"]["id"])
        again = await _call(w, rid=rid)
        return rid, ran, served, again, await _state(w, rid)

    rid, (status, got), served, again, state = dr._run(w, go)
    assert status == 200, got
    (row,) = dr._files(w, w.r1)
    assert row[0] == got["file"]["id"] and bytes(row[5]).startswith(b"%PDF")
    assert served[0] == 200 and served[1].body == bytes(row[5])
    assert dr._data(w, w.r1)["pdf"] == {"id": row[0]}
    assert _code(again) == (409, "request_spent") and state == "done" and w.renders == 1
    # Point 7: the history names the agent and the request.
    via = dr._admin(w, "SELECT via_kind, via_id FROM studio_record_changes WHERE record_id = "
                       "CAST(:r AS uuid) ORDER BY id DESC LIMIT 1", r=w.r1)
    assert tuple(via[0]) == ("agent", rid)
    ran_row = dr._audits(w, w.pid)[-2]
    assert (ran_row["outcome"], ran_row["request_id"], ran_row["file_id"]) == ("ran", rid, row[0])


def test_r8_3_two_resends_at_once_write_one_file(chat, monkeypatch) -> None:
    """Both PDFs are made before either writes. Mutation: drop the spend of
    ``_spend_render`` (use a true value) -> red."""
    w = chat

    async def go() -> Any:
        rid = await _asked(w)
        both, count = asyncio.Event(), [0]

        async def fake(*_a: Any, **_k: Any) -> bytes:
            count[0] += 1
            if count[0] == 2:
                both.set()
            await asyncio.wait_for(both.wait(), 60)
            return b"%PDF-1.7\nrace\n%%EOF"

        monkeypatch.setattr(pdf_render, "render_pdf", fake)
        got = await asyncio.gather(_call(w, rid=rid), _call(w, rid=rid))
        return got, count[0], await _state(w, rid)

    got, count, state = dr._run(w, go)
    assert count == 2, "both resends reached the renderer"
    ok = [g for s, g in got if s == 200]
    assert len(ok) == 1, got
    assert [_code(g) for g in got if g[0] != 200] == [(409, "request_spent")]
    assert [r[0] for r in dr._files(w, w.r1)] == [ok[0]["file"]["id"]] and state == "done"


def test_r8_3_a_failed_audit_rolls_the_spend_and_the_file_back(chat, monkeypatch) -> None:
    """The spend, the file, the field and the audit row are one transaction.
    Mutation: spend in a session of its own -> red."""
    w = chat
    real = invoke.record_app_audit_in

    async def go() -> Any:
        rid = await _asked(w)

        async def broken(db: Any, **kw: Any) -> None:
            if kw["detail"].get("file_id"):
                raise RuntimeError("audit down")
            await real(db, **kw)

        monkeypatch.setattr(invoke, "record_app_audit_in", broken)
        with pytest.raises(RuntimeError, match="audit down"):
            await _call(w, rid=rid)
        return await _state(w, rid)

    assert dr._run(w, go) == "approved"
    assert dr._files(w, w.r1) == [] and "pdf" not in dr._data(w, w.r1)


# ── 4. A request that may not run ──────────────────────────────────────────


@pytest.mark.parametrize("case,want", [
    ("awaiting", (409, "request_awaiting")), ("declined", (403, "request_declined")),
    ("expired", (409, "request_expired")), ("unknown", (404, "request_not_found")),
    ("closed", (409, "request_closed"))])
def test_r8_4_a_request_that_is_not_approved_starts_no_child(chat, case, want) -> None:
    """Mutation: return *asked* from ``_approved_render`` with no test spend -> red."""
    w = chat

    async def go() -> Any:
        if case == "unknown":
            return await _call(w, rid=str(uuid.uuid4()))
        rid = await _asked(w, {"awaiting": None, "declined": "decline"}.get(case, "approve"))
        if case == "expired":
            dr._admin(w, "UPDATE pm_agent_run_activities SET content_metadata = jsonb_set("
                         "content_metadata, '{request,expires_at}', "
                         "to_jsonb(CAST('2020-01-01T00:00:00+00:00' AS text))) "
                         "WHERE id = CAST(:r AS uuid)", r=rid)
        if case == "closed":
            async with tenant_session(w.a) as db:
                assert await app_requests.close_unrun(db, org=w.a, member=dr.OWEN,
                                                      request_id=rid, code="record_changed")
        return await _call(w, rid=rid)

    assert _code(dr._run(w, go)) == want
    assert w.renders == 0 and dr._files(w, w.r1) == []


# ── 5. The record moved ────────────────────────────────────────────────────


@pytest.mark.parametrize("when", ["before", "during"])
def test_r8_5_a_record_that_moved_is_409_keeps_the_file_and_closes(chat, when) -> None:
    """*before*: session A compares the stamp of the ask. Mutation: return True
    from ``_same_stamp`` -> red. *during*: the lock of session B compares it again.
    Mutation: drop ``updated_at`` of ``lock_record`` in ``_render_store`` -> red.
    Both: drop ``close_unrun`` of ``_close_render`` -> red."""
    w = chat

    async def go() -> Any:
        first = await dr._render(w.a, dr.OWEN, w.pid, w.r1)
        w.renders = 0
        rid = await _asked(w)
        if when == "before":
            _move(w)
        else:
            w.between = lambda: _move(w)
        got = await _call(w, rid=rid)
        w.between = None
        made = w.renders
        state = await _state(w, rid)
        fresh = await _asked(w, None)
        return first[1]["file"]["id"], got, made, state, rid, fresh

    old, got, made, state, rid, fresh = dr._run(w, go)
    assert _code(got) == (409, "record_changed") and state == "refused"
    assert made == (0 if when == "before" else 1)
    assert [r[0] for r in dr._files(w, w.r1)] == [old]
    assert dr._data(w, w.r1)["pdf"] == {"id": old}
    assert fresh != rid, "the next ask opens a new card"


def test_r8_5_a_refused_write_rolls_the_spend_back_and_closes(chat) -> None:
    """The object turns append-only while the PDF is made. The store refuses the
    update after the file. Mutation: drop ``raise _Undo`` of ``_spend_render`` -> red:
    the request reads ``done``, and nothing was written."""
    w = chat
    w.between = lambda: dr._admin(w, "UPDATE studio_objects SET append_only = true "
                                     "WHERE package_id = CAST(:p AS uuid)", p=w.pid)

    async def go() -> Any:
        rid = await _asked(w)
        return await _call(w, rid=rid), await _state(w, rid)

    got, state = dr._run(w, go)
    assert _code(got) == (422, "access_denied") and state == "refused"
    assert dr._files(w, w.r1) == [] and "pdf" not in dr._data(w, w.r1)


# ── BRAIN-F1. A publish after the ask, and a sensitive title ───────────────


async def _publish(w: Any, sensitivity: str | None = None) -> None:
    """A new version of the app of Owen, with a *sensitivity* on the title field."""
    async with tenant_session(w.a) as db:
        found = await invoke.packages_store.get_package(db, dr.OWEN, w.pid)
        doc = json.loads(json.dumps(found.manifest))
    doc["purpose"] = f"Bill the work again {uuid.uuid4().hex[:6]}."
    if sensitivity is not None:
        doc["objects"][0]["fields"][0]["sensitivity"] = sensitivity
    for route, payload in (("save_draft", doc), ("publish", {})):
        status, got = await dr._route(route, w.a, dr.OWEN, w.pid, payload=payload)
        assert status == 200, got


def test_r8_f1_a_publish_after_the_card_is_app_changed(chat) -> None:
    """The record did not move, and the app did. Mutation: drop the version compare of
    ``_moved_since_ask`` -> red: the PDF of a version that no card named is written."""
    w = chat

    async def go() -> Any:
        rid = await _asked(w)
        await _publish(w)
        got = await _call(w, rid=rid)
        made, state = w.renders, await _state(w, rid)
        fresh = await _asked(w)
        return got, made, state, rid, fresh, await _call(w, rid=fresh)

    got, made, state, rid, fresh, later = dr._run(w, go)
    assert _code(got) == (409, "app_changed") and made == 0 and state == "refused"
    assert got[1]["message"] == invoke.APP_CHANGED_ASK_TEXT
    assert fresh != rid and later[0] == 200, later


def _core_steps(w: Any, monkeypatch) -> list[str]:
    """The steps of a core write (BRAIN-8c) that run from now on, by name."""
    used: list[str] = []
    for home, name in ((core_write, "call_of"), (core_write, "send"), (core_write, "prepare"),
                       (app_requests, "mark_sending"), (app_requests, "settle_sent")):
        monkeypatch.setattr(home, name, lambda *a, _n=name, **k: used.append(_n))
    for flag in ("studio_core_writes_orgs", "studio_core_reads_orgs", "studio_door_ops_orgs"):
        monkeypatch.setattr(get_settings(), flag, "*", raising=False)
    return used


def test_r8_8c_a_render_takes_no_step_of_a_core_write(chat, monkeypatch) -> None:
    """The flags of BRAIN-8c are on. Mutation: call ``core_write.call_of`` in
    ``_approved_render`` -> red."""
    w = chat
    used = _core_steps(w, monkeypatch)

    async def go() -> Any:
        return await _call(w, rid=await _asked(w))

    status, got = dr._run(w, go)
    assert status == 200 and got["file"]["id"] and used == []


def test_r8_8c_the_approval_of_a_render_never_spends_as_a_core_write(chat, monkeypatch) -> None:
    """A publish makes the same action id a core write. Mutation: take the ``uses`` of
    the digest from the stored call in ``_spend_core_call`` -> red."""
    w = chat
    _core_steps(w, monkeypatch)
    sent: list[Any] = []
    monkeypatch.setattr(core_write, "call_of", lambda *a, **k: object())

    async def send(*a: Any, **k: Any) -> Any:
        sent.append(a)
        return core_write.Sent(core_write.UNKNOWN)

    async def core_row(*_a: Any, **_k: Any) -> str:
        return "B"

    async def nothing(*_a: Any, **_k: Any) -> None:
        return None

    monkeypatch.setattr(core_write, "send", send)
    monkeypatch.setattr(app_requests, "mark_sending", nothing)
    monkeypatch.setattr(invoke, "_catalog_class", core_row)

    async def go() -> Any:
        rid = await _asked(w)
        real = invoke._declared
        monkeypatch.setattr(invoke, "_declared", lambda manifest, action: {
            "id": "slip", "uses": "crm.update_deal"} if action == "slip" else real(manifest, action))
        return await _call(w, rid=rid), await _state(w, rid)

    got, state = dr._run(w, go)
    assert _code(got) == (409, "request_mismatch") and state == "approved"
    assert sent == [] and w.renders == 0 and dr._files(w, w.r1) == []


def test_r8_f1_a_sensitive_title_gives_the_card_no_file_name(chat, monkeypatch) -> None:
    """The first PDF names the title. Then the title field turns ``personal``. Mutation:
    read ``held_names`` in each case of ``_open_render_card`` -> red."""
    w = chat
    monkeypatch.setattr(get_settings(), "studio_field_sensitivity_orgs", "*")

    async def go() -> Any:
        assert (await dr._render(w.a, dr.OWEN, w.pid, w.r1))[0] == 200
        plain = await _request(w, await _asked(w, None))
        await _publish(w, "personal")
        return plain, await _request(w, await _asked(w, None))

    plain, shown = dr._run(w, go)
    (row,) = dr._files(w, w.r1)
    assert plain["card"]["files"][0]["name"] == "invoice — INV 7.pdf"
    assert shown["card"]["files"] == [{"field": "pdf", "change": "remove"}]
    assert "INV 7" not in json.dumps(shown) and row[0] not in json.dumps(shown)


# ── 6. A render that failed ────────────────────────────────────────────────


@pytest.mark.parametrize("status", [429, 503])
def test_r8_6_a_failed_render_keeps_the_file_and_the_approval(chat, status) -> None:
    """Mutation: spend in session A and keep it -> red. The same request then runs."""
    w = chat

    async def go() -> Any:
        first = await dr._render(w.a, dr.OWEN, w.pid, w.r1)
        rid = await _asked(w)
        w.fail = pdf_render.PdfRenderError("The renderer is busy.", status=status)
        got = await _call(w, rid=rid)
        kept, state = [r[0] for r in dr._files(w, w.r1)], await _state(w, rid)
        w.fail = None
        return first[1]["file"]["id"], got, kept, state, await _call(w, rid=rid)

    old, got, kept, state, later = dr._run(w, go)
    assert _code(got) == (status, "render_failed") and state == "approved"
    assert kept == [old] and later[0] == 200, later


def test_r8_6_a_busy_writer_slot_keeps_the_approval(chat, monkeypatch) -> None:
    w = chat

    async def go() -> Any:
        rid = await _asked(w)
        monkeypatch.setattr(invoke, "WRITERS_PER_ORG", 0)
        got = await _call(w, rid=rid)
        return got, await _state(w, rid)

    got, state = dr._run(w, go)
    assert _code(got) == (503, "store_busy") and state == "approved"
    assert dr._files(w, w.r1) == []


# ── 7 and 9. The rights ────────────────────────────────────────────────────


def test_r8_7_a_second_org_gets_404_and_cannot_spend(chat) -> None:
    """Zed of org B names the app and the request of Owen, then his own app with that
    request. RLS, the binding and the member check each hold it apart, so no one
    mutation opens it to org B. Mutation: ``_check`` reads the package as its owner and
    not as the member -> red, because Ben then passes the app and reaches the request."""
    w = chat

    async def go() -> Any:
        rid = await _asked(w)
        got = [await _call(w, {"id": w.r1, "field": "pdf"}, org=w.b, email=dr.ZED),
               await _call(w, rid=rid, org=w.b, email=dr.ZED),
               await _call(w, rid=rid, org=w.b, email=dr.ZED, pid=w.pid_b),
               # Another member of org A, with no install.
               await _call(w, rid=rid, email=BEN)]
        return got, await _state(w, rid)

    got, state = dr._run(w, go)
    assert [g[0] for g in got] == [404, 404, 404, 404] and state == "approved"
    assert [got[0][1], got[1][1], got[3][1]] == [invoke.NOT_FOUND] * 3
    assert _code(got[2]) == (404, "request_not_found")
    assert w.renders == 0 and dr._files(w, w.r1) == [] and dr._files(w, w.z1) == []


def test_r8_7_an_install_viewer_is_read_only(chat, hr) -> None:  # noqa: F811
    """Ana reads the app ``hr`` through an install. Two guards hold her. Mutation: lift
    each refusal in ``_chat_render_open``, and drop the type guard of ``_held_render``
    -> red. Each guard alone keeps this case green."""
    w = chat

    async def go() -> Any:
        body = {"id": hr.rid, "field": "payslip"}
        return [await _call(w, body, email=dr.ANA, pid=hr.pid),
                await _call(w, rid=str(uuid.uuid4()), email=dr.ANA, pid=hr.pid)]

    assert [_code(g) for g in dr._run(w, go)] == [(403, "read_only")] * 2
    assert w.renders == 0


def test_r8_9_a_member_with_no_access_gets_404_from_the_link(chat) -> None:
    """The link of the chat is the serve route, with its access check. The chat
    result holds ids only, so no copy of the file exists. Mutation: drop the package
    check of ``files._read`` -> red."""
    w = chat

    async def go() -> Any:
        got = await _call(w, rid=await _asked(w))
        fid = got[1]["file"]["id"]
        return [(await dr._get(org, who, w.pid, w.r1, fid))[0]
                for org, who in ((w.a, dr.OWEN), (w.a, BEN), (w.b, dr.ZED))]

    assert dr._run(w, go) == [200, 404, 404]


# ── 8. A paused app and a workflow ─────────────────────────────────────────


def test_r8_8_a_paused_app_is_423_and_a_workflow_write_is_refused(chat, monkeypatch) -> None:
    """Mutation: drop the ``owned is None`` return of session B -> red. The mutation of
    the workflow half (the executor sets, the mark) is in the hermetic twin."""
    w = chat

    async def held(*_a: Any) -> bool:
        return True

    async def go() -> Any:
        rid = await _asked(w)
        flow = await invoke.run_workflow_write(
            organization_id=w.a, member=dr.OWEN, package_id=w.pid, action="slip",
            data={"field": "pdf"}, record_id=w.r1, run_id=str(uuid.uuid4()), node_id="n1",
            expected_digest="x", decision_id="d1")
        async with tenant_session(w.a) as db:
            plan = await invoke.plan_workflow_write(
                db, member=dr.OWEN, package_id=w.pid, action="slip", data={"field": "pdf"},
                record_id=w.r1)
        # The app is paused while the PDF is made, then before a resend.
        w.between = lambda: dr._admin(
            w, "UPDATE apps SET paused_at = now() WHERE id = CAST(:p AS uuid)", p=w.pid)
        during = await _call(w, rid=rid)
        w.between, made = None, w.renders
        paused = [await _call(w, rid=rid), await _call(w, {"id": w.r1, "field": "pdf"})]
        return flow, plan, during, made, paused, await _state(w, rid)

    monkeypatch.setattr(invoke, "_holds_studio", held)
    flow, plan, during, made, paused, state = dr._run(w, go)
    assert (flow["ok"], flow["code"]) == (False, "source_not_open") and plan is None
    assert _code(during) == (423, "package_paused") and made == 1
    assert [_code(g) for g in paused] == [(423, "package_paused")] * 2
    assert w.renders == made and state == "approved" and dr._files(w, w.r1) == []


# ── 10. The flag off ───────────────────────────────────────────────────────


def test_r8_10_with_the_flag_off_nothing_opens(chat, monkeypatch) -> None:
    """Mutation: return True from ``chat_render_on`` -> red."""
    w = chat

    async def go() -> Any:
        rid = await _asked(w)
        monkeypatch.setattr(get_settings(), "studio_chat_render_orgs", w.b)
        got = [await _call(w, {"id": w.r1, "field": "pdf"}), await _call(w, rid=rid)]
        return got, await _state(w, rid)

    got, state = dr._run(w, go)
    assert [_code(g) for g in got] == [(403, "approval_required")] * 2
    assert state == "approved" and w.renders == 0 and dr._files(w, w.r1) == []


# ── The tool, whole ────────────────────────────────────────────────────────


def test_r8_the_tool_asks_then_makes_the_pdf(chat, monkeypatch) -> None:
    """``studio_record_update`` over the real package route, request store and door."""
    w = chat

    async def send(method: str, path: str, body: Any, *_a: Any, **_k: Any) -> Any:
        path, _, query = path.partition("?")
        parts = path.strip("/").split("/")
        if parts[0] == "agent-access":
            return st._Reply(200, jsonable_encoder(await _request(w, parts[2])))
        if method == "GET":
            token = bind_tenant(w.a)
            try:
                got = await packages.get_package(parts[2], user=dr._user(w.a, dr.OWEN), live="1")
            finally:
                release_tenant(token)
            return st._Reply(200, jsonable_encoder(got))
        rid = query.removeprefix("request_id=") if query.startswith("request_id=") else None
        status, got = await _call(w, body, rid)
        return st._Reply(status, jsonable_encoder(got if status < 300 else {"detail": got}))

    monkeypatch.setattr(st, "_send", send)
    monkeypatch.setattr(st, "_run_org", lambda: str(w.a))

    async def go() -> Any:
        asked = await st.studio_record_update(w.pid, "invoice", w.r1, pdf_field="pdf")
        assert asked.get("request_id"), asked
        waits = await st.studio_record_update(request_id=asked["request_id"])
        await _decide(w, asked["request_id"])
        return asked, waits, await st.studio_record_update(request_id=asked["request_id"])

    asked, waits, made = dr._run(w, go)
    assert asked["saved"] is False and asked["state"] == "awaiting"
    assert waits["code"] == "request_awaiting" and waits["saved"] is False
    (row,) = dr._files(w, w.r1)
    assert made["ok"] and made["saved"], made
    assert (made["package_id"], made["object"], made["record_id"], made["file_id"],
            made["size_bytes"]) == (w.pid, "invoice", w.r1, row[0], row[4])
    assert "invoice — INV 7.pdf" in made["file_name"].splitlines()
