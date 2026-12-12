"""R8 — the delete of one form submission (CRM-M10-UX-7b, task 5017, FX-54).

Spec: ``project-docs/specs/crm_conversational.md`` "UX-7 build notes", part
UX-7b, and the owner answers D1 and D5 of task 5017. Code:
``gateway/routes/crm/form_erase.py`` and ``form_mail.delete_for_submission``.

What this proves against a REAL Postgres, as the NON-privileged role of the
phase-4 rehearsal, through the real ``/crm`` router and the real door, with
two orgs:

1. A CRM admin deletes one submission. Its row, its consent rows and its mail
   row are really gone. The lead that it made stays, and so does each other
   submission with its rows. The send job finds no mail to claim.
2. One Change history row records the delete: the area ``form``, the form id,
   the action ``delete``, ``always_ask`` and ``reversible`` false. It holds no
   answer and no visitor value.
3. A member who is not a CRM admin gets 403, and nothing goes.
4. A second org gets 404 and loses nothing. A wrong form, a bad id and a
   second delete are 404 too, and none writes a history row.
5. A failure after the delete rolls back each row and the history row.
6. A retry job of a deleted submission finds no row and writes nothing.
7. A mail row in ``sending`` goes too, and the send job then ends no row.
8. The delete runs in Mirror mode too.

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import json
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_crm_forms_r8 import _admin, _app_dsn, _call, _exec, _q, _rep, _set_mode
from tests.unit.test_crm_public_form_r8 import _form, _submit, ns  # noqa: F401
from tests.unit.test_crm_public_form_retry_r8 import (  # noqa: F401
    _break,
    _jobs,
    _mend,
    _pin_t0,
    _run,
    rq,
)
from tests.unit.test_crm_thank_you_queue import _mail_form, mail  # noqa: F401
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

#: A visitor value. No history row and no log line may hold it.
SENTINEL = "Zq7-visitor-erase-5017"
ASHA = {"first_name": "Asha", "email": "asha@erase.test", "phone": "+91 98450 10001",
        "message": SENTINEL}
RAVI = {"first_name": "Ravi", "email": "ravi@erase.test", "phone": "+91 98450 10002",
        "message": "keep me"}
#: The keys of ``before`` in the history row of a delete.
_BEFORE_KEYS = {"submission_id", "created_at", "outcome", "record_kind", "record_id",
                "consent_rows", "mail_rows"}


# ── Static ──────────────────────────────────────────────────────────────────


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_forms_erasure_r8.py" in r8_lists.must_run()


# ── Helpers ─────────────────────────────────────────────────────────────────


@pytest.fixture
def er(mail):
    """The mail suite, with no ``crm_change_log`` row of either org before and
    after each test."""
    _purge_log(mail)
    yield mail
    _purge_log(mail)


def _purge_log(p: Any) -> None:
    with p.admin_engine.begin() as c:
        for org in (p.org_a, p.org_b):
            c.execute(text("DELETE FROM crm_change_log WHERE organization_id = CAST(:o AS uuid)"),
                      {"o": org})


def _n(p: Any, table: str, org: str) -> int:
    return int(_q(p, f"SELECT count(*) AS n FROM {table} WHERE organization_id = CAST(:o AS uuid)",
                  o=org)[0].n)


def _of(p: Any, table: str, sid: str) -> int:
    return int(_q(p, f"SELECT count(*) AS n FROM {table} WHERE submission_id = CAST(:s AS uuid)",
                  s=sid)[0].n)


def _subs(p: Any, form_id: str) -> list[Any]:
    return _q(p, "SELECT id, outcome, record_kind, record_id FROM crm_form_submissions "
                 "WHERE form_id = CAST(:f AS uuid) ORDER BY created_at, id", f=form_id)


def _state(p: Any) -> tuple[int, ...]:
    """The counts of each table that a delete can touch, in both orgs."""
    return tuple(_n(p, t, org) for org in (p.org_a, p.org_b)
                 for t in ("crm_form_submissions", "crm_consents", "crm_form_mails",
                           "crm_leads", "crm_change_log"))


def _history(p: Any, org: str) -> list[Any]:
    return _q(p, "SELECT actor_email, via, ladder_level, area, action, entity_id, summary, "
                 "before, after, reversible, before::text AS before_text "
                 "FROM crm_change_log WHERE organization_id = CAST(:o AS uuid) "
                 "AND area = 'form' AND action = 'delete' ORDER BY at, id", o=org)


async def _two_posts(p: Any, org: str) -> tuple[dict[str, Any], str, str]:
    """A live mail form of *org* with two posts. The first ticks the box, so
    it has two consent rows. Each has one mail row. Returns (form, asha, ravi)."""
    form = await _mail_form(p, org)
    res = await _submit(p, form, ASHA, consent={
        "marketing": True, "notice_version": _version(p, form)})
    assert res.status_code == 200, res.text
    res = await _submit(p, form, RAVI)
    assert res.status_code == 200, res.text
    asha, ravi = (str(s.id) for s in _subs(p, form["id"]))
    return form, asha, ravi


def _version(p: Any, form: dict[str, Any]) -> str:
    from tests.unit.test_crm_public_form_r8 import _notice_version

    return _notice_version(p, form)


def _path(form_id: str, sid: str) -> str:
    return f"/forms/{form_id}/submissions/{sid}"


# ── 1 and 2. The delete, and its history row ────────────────────────────────


@_DB_GATE
async def test_an_admin_deletes_one_submission_and_its_rows_and_the_lead_stays(er) -> None:
    from acb_common.db import tenant_session
    from gateway.routes.crm import form_mail

    p, a = er, er.org_a
    form, asha, ravi = await _two_posts(p, a)
    # Non-vacuity: the rows that the delete must take are there.
    assert (_of(p, "crm_consents", asha), _of(p, "crm_form_mails", asha)) == (2, 1)
    assert (_of(p, "crm_consents", ravi), _of(p, "crm_form_mails", ravi)) == (1, 1)
    sub = next(s for s in _subs(p, form["id"]) if str(s.id) == asha)
    assert sub.outcome == "created" and sub.record_kind == "lead"
    leads = _n(p, "crm_leads", a)
    other = _state(p)[5:]

    res = await _call(p, _admin(a), "DELETE", _path(form["id"], asha))
    assert (res.status_code, res.content) == (204, b""), res.text

    assert [str(s.id) for s in _subs(p, form["id"])] == [ravi]
    assert (_of(p, "crm_consents", asha), _of(p, "crm_form_mails", asha)) == (0, 0)
    assert (_of(p, "crm_consents", ravi), _of(p, "crm_form_mails", ravi)) == (1, 1)
    # The record stays.
    assert _n(p, "crm_leads", a) == leads
    assert _q(p, "SELECT count(*) AS n FROM crm_leads WHERE id = CAST(:i AS uuid)",
              i=str(sub.record_id))[0].n == 1
    # The form stays, with its count of posts.
    got = await _call(p, _admin(a), "GET", f"/forms/{form['id']}")
    assert got.status_code == 200 and got.json()["submissions_total"] == 2
    # The other org lost nothing.
    assert _state(p)[5:] == other

    [row] = _history(p, a)
    assert (row.area, row.action, row.entity_id, row.ladder_level) == (
        "form", "delete", form["id"], "always_ask")
    assert row.reversible is False and row.after is None and row.via == "ui"
    assert row.actor_email == _admin(a).email
    assert set(row.before) == _BEFORE_KEYS
    assert row.before["submission_id"] == asha and row.before["outcome"] == "created"
    assert row.before["record_kind"] == "lead" and row.before["record_id"] == str(sub.record_id)
    assert (row.before["consent_rows"], row.before["mail_rows"]) == (2, 1)
    whole = f"{row.summary}{row.before_text}"
    for value in (SENTINEL, "Asha", "asha@erase.test", "98450", "shop.test/contact"):
        assert value not in whole, value

    # The send job claims Ravi's mail only: Asha's mail is gone.
    async with tenant_engine_scope(_app_dsn(p)), tenant_session(a) as db:
        claimed = await form_mail.claim_due(db, a)
        await db.rollback()
    assert claimed is not None and claimed.to_address == "ravi@erase.test"


# ── 3. Only a CRM admin ─────────────────────────────────────────────────────


@_DB_GATE
async def test_a_member_who_is_not_admin_gets_403_and_nothing_goes(er) -> None:
    p, a = er, er.org_a
    form, asha, _ = await _two_posts(p, a)
    before = _state(p)
    res = await _call(p, _rep(a), "DELETE", _path(form["id"], asha))
    assert res.status_code == 403 and res.json()["detail"]["code"] == "not_crm_admin", res.text
    assert _state(p) == before


# ── 4. A second org, a wrong form, a bad id, a second delete ────────────────


@_DB_GATE
async def test_a_second_org_gets_404_and_loses_nothing(er) -> None:
    p, a, b = er, er.org_a, er.org_b
    form, asha, _ = await _two_posts(p, a)
    theirs = await _form(p, b)
    before = _state(p)
    for path in (_path(form["id"], asha), _path(theirs["id"], asha)):
        res = await _call(p, _admin(b), "DELETE", path)
        assert res.status_code == 404, (path, res.text)
    assert _state(p) == before


@_DB_GATE
async def test_a_wrong_form_a_bad_id_and_a_second_delete_are_404(er) -> None:
    p, a = er, er.org_a
    form, asha, _ = await _two_posts(p, a)
    other = await _form(p, a, name="Other form")
    before = _state(p)
    for path in (_path(other["id"], asha), _path(form["id"], "not-a-uuid"),
                 _path("not-a-uuid", asha)):
        res = await _call(p, _admin(a), "DELETE", path)
        assert res.status_code == 404, (path, res.text)
    assert _state(p) == before
    assert (await _call(p, _admin(a), "DELETE", _path(form["id"], asha))).status_code == 204
    after = _state(p)
    assert (await _call(p, _admin(a), "DELETE", _path(form["id"], asha))).status_code == 404
    assert _state(p) == after and len(_history(p, a)) == 1


@_DB_GATE
async def test_a_submission_of_a_deleted_form_is_404(er) -> None:
    """A deleted form leaves each read, so its submissions are 404 here. UX-7c
    erases them by person."""
    p, a = er, er.org_a
    form, asha, _ = await _two_posts(p, a)
    _exec(p, "UPDATE crm_forms SET deleted_at = now() WHERE id = CAST(:f AS uuid)", f=form["id"])
    before = _state(p)
    res = await _call(p, _admin(a), "DELETE", _path(form["id"], asha))
    assert res.status_code == 404, res.text
    assert _state(p) == before


# ── 5. A failure after the delete ───────────────────────────────────────────


@_DB_GATE
async def test_a_failure_after_the_delete_rolls_all_back(er, monkeypatch) -> None:
    from gateway.routes.crm import change_log

    p, a = er, er.org_a
    form, asha, _ = await _two_posts(p, a)
    before = _state(p)
    seen: list[tuple[int, int, int]] = []

    async def broken(db: Any, *_args: Any, **_kw: Any) -> str:
        # Non-vacuity: inside the transaction, the three deletes ran.
        counts = []
        for table, key in (("crm_form_submissions", "id"), ("crm_consents", "submission_id"),
                           ("crm_form_mails", "submission_id")):
            counts.append(int((await db.execute(text(
                f"SELECT count(*) FROM {table} WHERE {key} = CAST(:s AS uuid)"),
                {"s": asha})).scalar()))
        seen.append(tuple(counts))
        raise RuntimeError("after the delete")

    monkeypatch.setattr(change_log, "log_change", broken)
    with pytest.raises(RuntimeError, match="after the delete"):
        await _call(p, _admin(a), "DELETE", _path(form["id"], asha))
    assert seen == [(0, 0, 0)]
    assert _state(p) == before
    assert (_of(p, "crm_consents", asha), _of(p, "crm_form_mails", asha)) == (2, 1)
    assert asha in [str(s.id) for s in _subs(p, form["id"])]


# ── 6. A retry job of a deleted submission ──────────────────────────────────


@_DB_GATE
async def test_a_retry_job_that_finds_no_submission_writes_nothing(rq) -> None:
    p, a = rq, rq.org_a
    _purge_log(p)
    try:
        form = await _form(p, a)
        _break(p, a)
        res = await _submit(p, form, ASHA)
        assert res.status_code == 200, res.text
        [sub] = _subs(p, form["id"])
        assert sub.outcome == "retrying"
        [job] = _jobs(p, a)
        payload = json.loads(job.payload) if isinstance(job.payload, str) else job.payload
        assert job.state == "queued" and payload == {"submission_id": str(sub.id)}
        assert _of(p, "crm_consents", str(sub.id)) == 1
        res = await _call(p, _admin(a), "DELETE", _path(form["id"], str(sub.id)))
        assert res.status_code == 204, res.text
        _mend(p, a)
        before = _state(p)
        await _run(p, a, 1)
        assert _state(p) == before, "the try wrote nothing"
        assert _n(p, "crm_leads", a) == 0 and _subs(p, form["id"]) == []
        assert _jobs(p, a)[0].state == "done"
    finally:
        _purge_log(p)


# ── 7. A mail row in sending ────────────────────────────────────────────────


@_DB_GATE
async def test_a_mail_in_sending_goes_and_the_job_then_ends_no_row(er) -> None:
    from acb_common.db import tenant_session
    from gateway.routes.crm import form_mail

    p, a = er, er.org_a
    form, asha, _ = await _two_posts(p, a)
    row = _q(p, "SELECT id FROM crm_form_mails WHERE submission_id = CAST(:s AS uuid)", s=asha)[0]
    _exec(p, "UPDATE crm_form_mails SET status = 'sending', claimed_at = now() "
             "WHERE id = CAST(:i AS uuid)", i=str(row.id))
    res = await _call(p, _admin(a), "DELETE", _path(form["id"], asha))
    assert res.status_code == 204, res.text
    assert _of(p, "crm_form_mails", asha) == 0
    async with tenant_engine_scope(_app_dsn(p)), tenant_session(a) as db:
        ended = await form_mail.finish(db, a, str(row.id), "sent", None)
    assert ended is False


# ── 8. Mirror mode ──────────────────────────────────────────────────────────


@_DB_GATE
async def test_the_delete_runs_in_mirror_mode(er) -> None:
    p, a = er, er.org_a
    form, asha, ravi = await _two_posts(p, a)
    _set_mode(p, a, "mirror")
    try:
        res = await _call(p, _admin(a), "DELETE", _path(form["id"], asha))
        assert res.status_code == 204, res.text
    finally:
        _set_mode(p, a, "native")
    assert [str(s.id) for s in _subs(p, form["id"])] == [ravi]
    assert len(_history(p, a)) == 1
