"""R8 — the retry key of a public form post (CRM-FORMS UX-1a, task 5011).

Spec: ``project-docs/specs/crm_conversational.md`` "UX-1a build notes".
Code: ``gateway/routes/crm/public_form.py`` (``_store``, ``_IDEM_SQL``,
``_INSERT_SQL``), ``form_page.py`` (``_SCRIPT``) and migration 650 (found by
CONTENT, so a renumber at merge keeps this suite green).

What this proves against a REAL Postgres, as the NON-privileged role of the
phase-4 rehearsal (no superuser, no BYPASSRLS), through the real door routes:

1. A post with a key stores the key. A second post with that key, also with
   other answers, gets the same bytes and writes nothing: no submission row,
   no consent row, no mail row, no lead, no ``submissions_total`` bump and no
   event.
2. A replay does not count against the daily cap or the minute limit. The
   door still counts its address, so a replay never dodges the limiter.
3. No key, and a key of the wrong shape, work as before and store NULL.
4. The same key on another form, and in company B, still stores a row. The
   lookup reads the org of the door row and the form only.
5. A honeypot hit with a key writes nothing, so a real post with that key
   still stores.
6. Two posts at the same time with one key make one row and two identical
   200 answers.
7. The unique index is the backstop: with the lookup turned off, a second
   post with one key gets the thank-you, not 503, and its lead rolls back.
8. A replay after the form closes gets the flat 404 (known, in the spec).
9. The migration: the column, the CHECK and the partial unique index, and
   the CHECK refuses a bad key.

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_crm_forms_r8 import _admin, _app_dsn, _call, _q
from tests.unit.test_crm_public_form_r8 import (  # noqa: F401 — fixtures
    _app,
    _door,
    _form,
    _post_body,
    _submit,
    events,
    ns,
)
from tests.unit.test_crm_thank_you_queue import _mail_form, mail  # noqa: F401 — a fixture
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401 — fixtures
    _DB_GATE,
    app_engine,
    promoted,
)

_ROOT = Path(__file__).resolve().parents[2]
KEY = "k3y-Of_A-Page-Load-0001"
OTHER = "k3y-Of_A-Page-Load-0002"
NOT_FOUND = b'{"error":"not_found"}'


def _migration() -> tuple[Path, str]:
    hits = [p for p in (_ROOT / "infra" / "postgres").glob("[0-9]*_*.sql")
            if "ADD COLUMN IF NOT EXISTS idem_key TEXT NULL" in p.read_text(encoding="utf-8")]
    assert len(hits) == 1, hits
    return hits[0], hits[0].read_text(encoding="utf-8")


def _n(p: Any, table: str, org: str) -> int:
    return int(_q(p, f"SELECT count(*) AS n FROM {table} WHERE organization_id = CAST(:o AS uuid)",
                  o=org)[0].n)


def _state(p: Any, org: str, form_id: str) -> tuple[int, ...]:
    total = _q(p, "SELECT submissions_total FROM crm_forms WHERE id = CAST(:f AS uuid)",
               f=form_id)[0].submissions_total
    return (*(_n(p, t, org) for t in ("crm_leads", "crm_contacts", "crm_activities",
                                      "crm_form_submissions", "crm_consents",
                                      "crm_form_mails")), int(total))


def _keys(p: Any, form_id: str) -> list[Any]:
    return [r.idem_key for r in _q(
        p, "SELECT idem_key FROM crm_form_submissions WHERE form_id = CAST(:f AS uuid) "
           "ORDER BY created_at, id", f=form_id)]


ASHA = {"first_name": "Asha", "email": "asha@idem.test"}
RAVI = {"first_name": "Ravi", "email": "ravi@idem.test", "message": "Other answers"}


# ── Static ──────────────────────────────────────────────────────────────────


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_public_form_idem_r8.py" in r8_lists.must_run()


def test_the_migration_is_expand_only() -> None:
    _, sql = _migration()
    assert "SET lock_timeout" in sql
    assert "ADD COLUMN IF NOT EXISTS idem_key TEXT NULL" in sql
    assert ") NOT VALID;" in sql and "VALIDATE CONSTRAINT crm_form_submissions_idem_key" in sql
    assert "CREATE UNIQUE INDEX IF NOT EXISTS crm_form_submissions_idem_uniq" in sql
    assert "ON crm_form_submissions (organization_id, form_id, idem_key)" in sql
    assert "WHERE idem_key IS NOT NULL" in sql
    code = "\n".join(line for line in sql.splitlines() if not line.lstrip().startswith("--"))
    for word in ("DROP ", "RENAME", "SET NOT NULL", "DEFAULT"):
        assert word not in code.upper(), word


def test_the_index_name_of_the_code_is_the_index_of_the_migration() -> None:
    from gateway.routes.crm import public_form

    assert f"INDEX IF NOT EXISTS {public_form.IDEM_INDEX}\n" in _migration()[1]


# ── The database ────────────────────────────────────────────────────────────


@_DB_GATE
class TestTheReplay:

    async def test_a_replay_gets_the_same_bytes_and_writes_nothing(self, ns, events) -> None:  # noqa: F811
        a = ns.org_a
        form = await _form(ns, a)
        first = await _submit(ns, form, ASHA, idem=KEY)
        assert first.status_code == 200, first.text
        after = _state(ns, a, form["id"])
        assert after[0] == 1 and after[3] == 1 and after[-1] == 1
        again = await _submit(ns, form, ASHA, idem=KEY)
        other = await _submit(ns, form, RAVI, idem=KEY, consent={
            "marketing": True, "notice_version": _post_body(ns, form, {})["consent"]["notice_version"]})
        for res in (again, other):
            assert (res.status_code, res.content) == (first.status_code, first.content)
            assert res.headers.get("content-type") == first.headers.get("content-type")
        assert _state(ns, a, form["id"]) == after, "a replay writes nothing"
        assert _keys(ns, form["id"]) == [KEY]
        answers = _q(ns, "SELECT answers FROM crm_form_submissions WHERE form_id = CAST(:f AS uuid)",
                     f=form["id"])[0].answers
        assert "Other answers" not in json.dumps(answers), "the answers of a replay never land"
        assert [e[2]["outcome"] for e in events] == ["created"], "one event"

    async def test_a_replay_with_the_mail_on_queues_no_second_mail(self, mail) -> None:  # noqa: F811
        a = mail.org_a
        form = await _mail_form(mail, a)
        assert (await _submit(mail, form, ASHA, idem=KEY)).status_code == 200
        assert _n(mail, "crm_form_mails", a) == 1
        assert (await _submit(mail, form, ASHA, idem=KEY)).status_code == 200
        assert _n(mail, "crm_form_mails", a) == 1
        assert _n(mail, "crm_form_submissions", a) == 1

    async def test_a_replay_counts_against_no_cap_and_no_minute_limit(self, ns, monkeypatch) -> None:  # noqa: F811
        from gateway.routes.crm import public_form

        a = ns.org_a
        full = await _form(ns, a, daily_cap=1)
        assert (await _submit(ns, full, ASHA, idem=KEY)).status_code == 200
        replay = await _submit(ns, full, ASHA, idem=KEY)
        assert replay.status_code == 200, "a replay of a full form still thanks"
        res = await _submit(ns, full, RAVI, idem=OTHER)
        assert (res.status_code, res.json()) == (429, {"error": "form_full"})
        monkeypatch.setattr(public_form, "MINUTE_LIMIT", 1)
        busy = await _form(ns, a, name="Busy form")
        assert (await _submit(ns, busy, ASHA, idem=KEY)).status_code == 200
        assert (await _submit(ns, busy, ASHA, idem=KEY)).status_code == 200
        res = await _submit(ns, busy, RAVI, idem=OTHER)
        assert (res.status_code, res.json()) == (429, {"error": "too_many"})
        assert _n(ns, "crm_form_submissions", a) == 2

    async def test_a_replay_still_counts_against_the_address_limit(self, ns, monkeypatch) -> None:  # noqa: F811
        from acb_common import door_limiter
        from gateway import public_door

        taken: list[str] = []

        async def take(org: str, door_id: str, action: str, addr: str, windows: Any) -> Any:
            taken.append(action)
            n = taken.count(public_door.SUBMIT)
            allowed = action != public_door.SUBMIT or n <= 2
            return door_limiter.Verdict(allowed=allowed, retry_after=0 if allowed else 60)

        monkeypatch.setattr(public_door.door_limiter, "take", take)
        form = await _form(ns, ns.org_a)
        assert (await _submit(ns, form, ASHA, idem=KEY)).status_code == 200
        assert (await _submit(ns, form, ASHA, idem=KEY)).status_code == 200
        res = await _submit(ns, form, ASHA, idem=KEY)
        assert (res.status_code, res.json()["error"]) == (429, "rate_limited")
        assert taken.count(public_door.SUBMIT) == 3, "the door counts each replay"

    async def test_no_key_or_a_bad_key_works_as_before_and_stores_null(self, ns) -> None:  # noqa: F811
        a = ns.org_a
        form = await _form(ns, a)
        bad = ("short", KEY + "=", "x" * 65, 42, None)
        for n, raw in enumerate(bad):
            over = {} if raw is None else {"idem": raw}
            res = await _submit(ns, form, {"first_name": f"P{n}", "email": f"p{n}@idem.test"}, **over)
            assert res.status_code == 200, (raw, res.text)
        assert _keys(ns, form["id"]) == [None] * len(bad)
        assert _n(ns, "crm_leads", a) == len(bad)

    async def test_the_same_key_on_another_form_or_in_company_b_still_stores(self, ns) -> None:  # noqa: F811
        a, b = ns.org_a, ns.org_b
        one, two = await _form(ns, a), await _form(ns, a, name="Second form")
        form_b = await _form(ns, b)
        for form in (one, two, form_b):
            res = await _submit(ns, form, ASHA, idem=KEY)
            assert res.status_code == 200, res.text
        for form in (one, two, form_b):
            assert _keys(ns, form["id"]) == [KEY]
        assert _n(ns, "crm_form_submissions", a) == 2
        assert _n(ns, "crm_form_submissions", b) == 1
        assert _n(ns, "crm_leads", b) == 1

    async def test_a_honeypot_hit_with_a_key_writes_nothing(self, ns) -> None:  # noqa: F811
        a = ns.org_a
        form = await _form(ns, a)
        before = _state(ns, a, form["id"])
        hit = await _submit(ns, form, ASHA, idem=KEY, hp="http://spam.test")
        assert hit.status_code == 200
        assert _state(ns, a, form["id"]) == before
        real = await _submit(ns, form, ASHA, idem=KEY)
        assert (real.status_code, real.content) == (hit.status_code, hit.content)
        assert _keys(ns, form["id"]) == [KEY], "the hit stored no key"

    async def test_a_replay_after_the_form_closes_is_the_flat_404(self, ns) -> None:  # noqa: F811
        a = ns.org_a
        form = await _form(ns, a)
        assert (await _submit(ns, form, ASHA, idem=KEY)).status_code == 200
        res = await _call(ns, _admin(a), "POST", f"/forms/{form['id']}/close")
        assert res.status_code == 200, res.text
        late = await _submit(ns, form, ASHA, idem=KEY)
        assert (late.status_code, late.content) == (404, NOT_FOUND)


@_DB_GATE
class TestTheRace:

    async def test_two_posts_at_once_with_one_key_make_one_row(self, ns, events) -> None:  # noqa: F811
        import httpx

        a = ns.org_a
        form = await _form(ns, a)
        bodies = [_post_body(ns, form, ASHA, idem=KEY), _post_body(ns, form, RAVI, idem=KEY)]
        async with tenant_engine_scope(_app_dsn(ns)):
            transport = httpx.ASGITransport(app=_app())
            async with httpx.AsyncClient(transport=transport, base_url="https://forms.test") as c:
                answers = await asyncio.gather(*(
                    c.post(f"/f/{form['token']}/submit", content=json.dumps(body).encode(),
                           headers={"X-Real-IP": f"198.51.100.{k + 80}"})
                    for k, body in enumerate(bodies)))
        assert [r.status_code for r in answers] == [200, 200]
        assert answers[0].content == answers[1].content
        assert _keys(ns, form["id"]) == [KEY]
        assert _n(ns, "crm_leads", a) == 1 and _n(ns, "crm_consents", a) == 1
        assert len(events) == 1

    async def test_the_unique_index_is_the_backstop_and_never_a_503(self, ns, monkeypatch) -> None:  # noqa: F811
        """The lookup misses on purpose. The INSERT clashes on the index, the
        savepoint rolls back with the second lead, and the visitor gets the
        thank-you."""
        from gateway.routes.crm import public_form

        a = ns.org_a
        form = await _form(ns, a)
        first = await _submit(ns, form, ASHA, idem=KEY)
        assert first.status_code == 200
        monkeypatch.setattr(public_form, "_IDEM_SQL",
                            public_form._IDEM_SQL.replace("WHERE ", "WHERE false AND ", 1))
        second = await _submit(ns, form, RAVI, idem=KEY)
        assert (second.status_code, second.content) == (first.status_code, first.content)
        assert _keys(ns, form["id"]) == [KEY]
        assert _n(ns, "crm_leads", a) == 1, "the lead of the clash rolls back"
        assert _n(ns, "crm_consents", a) == 1
        total = _q(ns, "SELECT submissions_total FROM crm_forms WHERE id = CAST(:f AS uuid)",
                   f=form["id"])[0].submissions_total
        assert total == 1
        # The session goes on after the clash: a new key still stores.
        third = await _submit(ns, form, RAVI, idem=OTHER)
        assert third.status_code == 200
        assert _keys(ns, form["id"]) == [KEY, OTHER]

    async def test_the_index_name_in_an_answer_is_still_a_503(self, ns, monkeypatch) -> None:  # noqa: F811
        """FX-72 regression: the error text of SQLAlchemy holds the bound
        values. A failed INSERT whose answer holds the index name is 503,
        never the thank-you with no row."""
        from gateway.routes.crm import public_form

        a = ns.org_a
        form = await _form(ns, a)
        # The cast fails in Postgres, and both its text and the parameters
        # of the error hold the answer.
        broken = public_form._INSERT_SQL.replace(
            "CAST(:answers AS jsonb)", "CAST(CAST(CAST(:answers AS text) AS int) AS text)::jsonb")
        assert broken != public_form._INSERT_SQL
        monkeypatch.setattr(public_form, "_INSERT_SQL", broken)
        res = await _submit(ns, form, {**ASHA, "message": public_form.IDEM_INDEX}, idem=KEY)
        assert (res.status_code, res.json()) == (503, {"error": "unavailable"})
        assert _n(ns, "crm_form_submissions", a) == 0 and _n(ns, "crm_leads", a) == 0


@_DB_GATE
class TestTheSchema:

    def test_the_column_the_check_and_the_index(self, ns) -> None:  # noqa: F811
        with ns.admin_engine.connect() as c:
            col = c.execute(text(
                "SELECT data_type, is_nullable, column_default FROM information_schema.columns "
                "WHERE table_name = 'crm_form_submissions' AND column_name = 'idem_key'")).one()
            assert (col.data_type, col.is_nullable, col.column_default) == ("text", "YES", None)
            check = c.execute(text(
                "SELECT convalidated FROM pg_constraint WHERE conname = "
                "'crm_form_submissions_idem_key'")).one()
            assert check.convalidated is True
            index = c.execute(text(
                "SELECT indexdef FROM pg_indexes WHERE indexname = "
                "'crm_form_submissions_idem_uniq'")).scalar_one()
            assert "UNIQUE" in index and "(organization_id, form_id, idem_key)" in index
            assert "WHERE (idem_key IS NOT NULL)" in index

    async def test_the_check_refuses_a_bad_key(self, ns) -> None:  # noqa: F811
        from sqlalchemy.exc import IntegrityError

        form = await _form(ns, ns.org_a)
        for bad in ("short", "x" * 65, "has space in the key 01", "plus+sign+in+the+key+01"):
            with pytest.raises(IntegrityError), ns.admin_engine.begin() as c:
                c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": ns.org_a})
                c.execute(text(
                    "INSERT INTO crm_form_submissions (organization_id, form_id, outcome, idem_key) "
                    "VALUES (CAST(:o AS uuid), CAST(:f AS uuid), 'failed', :k)"),
                    {"o": ns.org_a, "f": form["id"], "k": bad})
