"""R8 — where a web form was seen (CRM-M10-UX-5, task 5015, migration 686).

Spec: ``project-docs/specs/crm_conversational.md`` CRM-M10, "UX-5 build
notes". Code: ``gateway/routes/crm/form_seen.py``, ``public_form.py`` and
``forms.py``.

What this proves against a REAL Postgres, as the role with no BYPASSRLS,
through the real door routes and the real ``/crm`` router:

1. A load of the script code and of the iframe code shows on the form of its
   own org only. The row holds the host, and never a path, a query, a fragment
   or an address.
2. A burst of loads writes the row once.
3. A load during a save of the editor does not wait, and the save of an open
   editor gets no conflict, because ``version`` and ``updated_at`` stay. The
   history gets no row.
4. A forged or hostile origin writes nothing. A list of allowed sites counts
   only its own, and a narrower list hides the websites that left it.
5. A paused, closed, past, deleted or Mirror form writes nothing.
6. The page shows when the write fails, and the transaction is still good.
7. A new link clears the list. The CHECK refuses an 11th entry.

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any
from urllib.parse import urlencode

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import tenant_session
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_crm_forms_r8 import _admin, _app_dsn, _call, _exec, _q, _rep, _set_mode
from tests.unit.test_crm_public_form_r8 import (  # noqa: F401 — fixtures
    _app,
    _door_id,
    _form,
    _post_body,
    ns,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

SITE, HOST = "https://www.acme-shop.com", "www.acme-shop.com"


def _script(origin: str = SITE, path: str = "/contact?email=a@b.com#top", **over: str) -> str:
    """The query of the script code."""
    return "?" + urlencode({"embed": "1", "origin": origin, "page_url": origin + path, **over})


async def _loads(p: Any, form: dict[str, Any], *queries: str, **headers: str) -> list[Any]:
    """The page loads of *queries*, all at once, through the real door."""
    import httpx

    async with tenant_engine_scope(_app_dsn(p)):
        transport = httpx.ASGITransport(app=_app())
        async with httpx.AsyncClient(transport=transport, base_url="https://forms.test",
                                     headers={"X-Real-IP": "198.51.100.20", **headers}) as client:
            return list(await asyncio.gather(
                *(client.get(f"/f/{form['token']}{q}") for q in queries)))


async def _load(p: Any, form: dict[str, Any], query: str = "", **headers: str) -> Any:
    return (await _loads(p, form, query or _script(), **headers))[0]


def _stored(p: Any, form: dict[str, Any]) -> Any:
    return _row(p, form).seen_on


def _row(p: Any, form: dict[str, Any]) -> Any:
    return _q(p, "SELECT seen_on, version, updated_at, xmin::text AS tx FROM crm_forms "
                 "WHERE id = CAST(:f AS uuid)", f=form["id"])[0]


async def _seen(p: Any, form: dict[str, Any], org: str) -> list[dict[str, Any]]:
    res = await _call(p, _rep(org), "GET", f"/forms/{form['id']}")
    assert res.status_code == 200, res.text
    return res.json()["seen_on"]


def _age(p: Any, form: dict[str, Any], minutes: int) -> None:
    """Make each entry of the list *minutes* older."""
    from datetime import datetime, timedelta

    rows = _stored(p, form)
    for row in rows:
        for key in ("first_at", "last_at"):
            row[key] = (datetime.fromisoformat(row[key]) - timedelta(minutes=minutes)).isoformat()
    _put(p, form, rows)


def _put(p: Any, form: dict[str, Any], rows: Any) -> None:
    _exec(p, "UPDATE crm_forms SET seen_on = CAST(:s AS jsonb) WHERE id = CAST(:f AS uuid)",
          s=json.dumps(rows), f=form["id"])


# ── Static ──────────────────────────────────────────────────────────────────


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_form_seen_r8.py" in r8_lists.must_run()


# ── 1. The sighting, and the other org ──────────────────────────────────────


@_DB_GATE
class TestTheSighting:

    async def test_the_script_and_the_iframe_show_on_the_form_of_their_org_only(self, ns) -> None:  # noqa: F811
        """Mutation: drop the org from the write -> RLS still holds it."""
        a, b = ns.org_a, ns.org_b
        form, other, theirs = await _form(ns, a), await _form(ns, a), await _form(ns, b)
        assert await _seen(ns, form, a) == []
        assert (await _load(ns, form)).status_code == 200
        res = await _load(ns, form, "?embed=1", Referer="https://blog.acme-shop.com/")
        assert res.status_code == 200
        seen = await _seen(ns, form, a)
        assert [(r["host"], r["via"]) for r in seen] == [
            ("blog.acme-shop.com", "iframe"), (HOST, "script")]
        assert all(set(r) == {"host", "via", "first_at", "last_at"} for r in seen)
        raw = json.dumps(_stored(ns, form))
        for word in ("/", "?", "#", "@", "contact", "email", "198.51.100"):
            assert word not in raw, word
        # Another form of the org, and the other org.
        assert await _seen(ns, other, a) == [] and await _seen(ns, theirs, b) == []
        assert (await _call(ns, _admin(b), "GET", f"/forms/{form['id']}")).status_code == 404
        assert _q(ns, "SELECT count(*) AS n FROM crm_forms WHERE seen_on IS NOT NULL")[0].n == 1
        listed = {r["id"]: r["seen_host"] for r in
                  (await _call(ns, _rep(a), "GET", "/forms")).json()["items"]}
        assert listed == {form["id"]: "blog.acme-shop.com", other["id"]: None}

    async def test_the_page_of_a_visitor_is_never_stored_or_answered(self, ns) -> None:  # noqa: F811
        """A form in a footer loads on the page of a password reset too.
        Mutation: store any part of the address but the host -> red."""
        form = await _form(ns, ns.org_a)
        secret = "/account/reset/81e9d182/FR5KsErwifCk?email=a@b.com&t=S3CRET#S3CRET"
        for query, referer in ((_script(path=secret), SITE + secret),
                               ("?embed=1", "https://blog.acme-shop.com" + secret),
                               (_script("https://x.acme-shop.com" + secret), "")):
            res = await _load(ns, form, query, **({"Referer": referer} if referer else {}))
            assert res.status_code == 200
        stored = _stored(ns, form)
        assert {r["host"] for r in stored} == {HOST, "blog.acme-shop.com", "x.acme-shop.com"}
        assert all(set(r) == {"host", "via", "first_at", "last_at"} for r in stored)
        answer = (await _call(ns, _rep(ns.org_a), "GET", f"/forms/{form['id']}")).json()["seen_on"]
        listed = (await _call(ns, _rep(ns.org_a), "GET", "/forms")).json()["items"]
        raw = json.dumps([stored, answer, [r["seen_host"] for r in listed]])
        for part in ("/", "?", "#", "@", "reset", "81e9d182", "S3CRET", "FR5K"):
            assert part not in raw, part

    async def test_the_session_of_another_org_writes_nothing(self, ns) -> None:  # noqa: F811
        """The write names the org of the door, and RLS holds it as well."""
        from gateway.routes.crm import form_seen

        form = await _form(ns, ns.org_a)
        ids = {"id": form["id"], "door": _door_id(ns, form["id"])}
        async with tenant_engine_scope(_app_dsn(ns)):
            for session_org, named in ((ns.org_b, ns.org_b), (ns.org_b, ns.org_a),
                                       (ns.org_a, ns.org_b)):
                async with tenant_session(session_org) as db:
                    row = (await db.execute(text(form_seen._LOCK_SQL), {**ids, "org": named})).first()
                    assert row is None
                    done = await db.execute(text(form_seen._WRITE_SQL), {
                        "id": form["id"], "org": named, "seen": "[]"})
                    assert done.rowcount == 0
        assert _stored(ns, form) is None

    async def test_a_link_that_a_person_opens_is_no_website(self, ns) -> None:  # noqa: F811
        form = await _form(ns, ns.org_a)
        await _load(ns, form, "?tag=stall", Referer=f"{SITE}/")
        await _load(ns, form, "?embed=1", Referer=f"{SITE}/", **{"Sec-Fetch-Dest": "document"})
        await _load(ns, form, "?embed=1")
        assert _stored(ns, form) is None
        await _load(ns, form, "?embed=1", Referer=f"{SITE}/", **{"Sec-Fetch-Dest": "iframe"})
        assert [r["host"] for r in _stored(ns, form)] == [HOST]


# ── 2. One write ────────────────────────────────────────────────────────────


@_DB_GATE
class TestOneWrite:

    async def test_a_burst_of_loads_writes_the_row_once(self, ns, monkeypatch) -> None:  # noqa: F811
        """Mutation: drop the ``_fresh`` test of ``merged`` -> red."""
        from gateway.routes.crm import form_seen

        writes: list[str] = []
        real = form_seen.text
        monkeypatch.setattr(form_seen, "text", lambda sql: (writes.append(sql), real(sql))[1])
        form = await _form(ns, ns.org_a)
        for _ in range(3):
            pages = await _loads(ns, form, *(_script(path=f"/p{i}") for i in range(12)))
            assert {r.status_code for r in pages} == {200}
        assert writes.count(form_seen._WRITE_SQL) == 1
        assert len(_stored(ns, form)) == 1
        # The host is fresh, so a load takes no lock and opens no savepoint.
        writes.clear()
        before = _row(ns, form)
        await _load(ns, form)
        assert writes == [] and _row(ns, form).tx == before.tx

    async def test_the_same_page_after_the_window_keeps_its_first_time(self, ns) -> None:  # noqa: F811
        form = await _form(ns, ns.org_a)
        await _load(ns, form)
        _age(ns, form, 11)
        old = _stored(ns, form)[0]
        await _load(ns, form)
        new = _stored(ns, form)
        assert len(new) == 1
        assert new[0]["first_at"] == old["first_at"] and new[0]["last_at"] > old["last_at"]

    async def test_a_flood_of_false_sites_is_10_lines_and_keeps_the_real_one(self, ns) -> None:  # noqa: F811
        form = await _form(ns, ns.org_a)
        await _load(ns, form)
        _age(ns, form, 9)
        for i in range(15):
            res = await _load(ns, form, _script(f"https://fake{i}.com"), **{"X-Real-IP": f"198.51.100.{i}"})
            assert res.status_code == 200
        hosts = [r["host"] for r in _stored(ns, form)]
        assert len(hosts) == 10 and HOST in hosts


# ── 3. An editor that is open ───────────────────────────────────────────────


@_DB_GATE
class TestTheEditor:

    async def test_a_load_gives_an_open_editor_no_conflict_and_no_history(self, ns) -> None:  # noqa: F811
        """Mutation: bump ``version`` or ``updated_at`` in the write -> red."""
        form = await _form(ns, ns.org_a)
        before = _row(ns, form)
        log = "SELECT count(*) AS n FROM crm_change_log WHERE entity_id = :f"
        rows = _q(ns, log, f=form["id"])[0].n
        await _load(ns, form)
        after = _row(ns, form)
        assert after.seen_on is not None
        assert (after.version, after.updated_at) == (before.version, before.updated_at)
        assert _q(ns, log, f=form["id"])[0].n == rows
        res = await _call(ns, _admin(ns.org_a), "PATCH", f"/forms/{form['id']}",
                          {"version": form["version"], "name": "New name"})
        assert res.status_code == 200, res.text
        assert [r["host"] for r in res.json()["seen_on"]] == [HOST], "a save keeps the list"
        for row in _q(ns, "SELECT before, after FROM crm_change_log WHERE entity_id = :f",
                      f=form["id"]):
            assert "seen_on" not in json.dumps([row.before, row.after])

    async def test_a_load_during_a_save_does_not_wait(self, ns) -> None:  # noqa: F811
        """Mutation: drop ``SKIP LOCKED`` -> the load waits -> red."""
        form = await _form(ns, ns.org_a)
        with ns.admin_engine.connect() as c, c.begin():
            c.execute(text("SELECT 1 FROM crm_forms WHERE id = CAST(:f AS uuid) FOR UPDATE"),
                      {"f": form["id"]})
            res = await asyncio.wait_for(_load(ns, form), timeout=20)
            assert res.status_code == 200 and "<form" in res.text
        assert _stored(ns, form) is None
        await _load(ns, form)
        assert len(_stored(ns, form)) == 1, "the next load writes it"

    async def test_loads_saves_and_posts_at_once_all_work(self, ns) -> None:  # noqa: F811
        import httpx

        from tests.unit._crm_app import crm_app

        form = await _form(ns, ns.org_a)
        assert crm_app() is not None
        async with tenant_engine_scope(_app_dsn(ns)):
            transport = httpx.ASGITransport(app=_app())
            async with httpx.AsyncClient(transport=transport, base_url="https://forms.test",
                                         headers={"X-Real-IP": "198.51.100.9"}) as client:
                url = f"/f/{form['token']}"
                got = await asyncio.wait_for(asyncio.gather(
                    *(client.get(url + _script(f"https://site{i}.com")) for i in range(8)),
                    *(client.post(f"{url}/submit", content=json.dumps(_post_body(
                        ns, form, {"first_name": f"P{i}", "email": f"p{i}@shop.test"})).encode())
                      for i in range(4))), timeout=60)
        assert {r.status_code for r in got} == {200}, [r.text[:80] for r in got]
        res = await _call(ns, _admin(ns.org_a), "PATCH", f"/forms/{form['id']}",
                          {"version": form["version"], "name": "After the storm"})
        assert res.status_code == 200, res.text


# ── 4. A forged origin ──────────────────────────────────────────────────────


@_DB_GATE
class TestAForgedOrigin:

    async def test_a_hostile_origin_writes_nothing_and_the_page_shows(self, ns) -> None:  # noqa: F811
        form = await _form(ns, ns.org_a)
        bad = ("http://shop.com", "https://localhost", "https://10.0.0.8", "https://[::1]",
               "https://shop.com:8443", "https://a@shop.com", "null", "https://x.internal",
               "javascript:alert(1)", "https://<script>.com", "https://sh'op.com", "x" * 5000,
               "https://editor.wix.com", "https://forms.metorite.com", "https://shop.com\x00")
        for i, origin in enumerate(bad):
            res = await _load(ns, form, _script(origin), **{"X-Real-IP": f"198.51.100.{i}"})
            assert res.status_code == 200 and "<form" in res.text, origin
        assert _stored(ns, form) is None

    async def test_a_list_of_allowed_sites_counts_only_its_own(self, ns) -> None:  # noqa: F811
        form = await _form(ns, ns.org_a, allowed_origins=[SITE])
        for origin in ("https://evil.com", "https://acme-shop.com"):
            assert (await _load(ns, form, _script(origin))).status_code == 200
        assert _stored(ns, form) is None
        await _load(ns, form)
        assert [r["host"] for r in _stored(ns, form)] == [HOST]

    async def test_a_narrower_list_hides_the_websites_that_left_it(self, ns) -> None:  # noqa: F811
        """Mutation: answer the stored list as it is -> red."""
        form = await _form(ns, ns.org_a)
        await _load(ns, form, _script("https://old.com"))
        await _load(ns, form)
        res = await _call(ns, _admin(ns.org_a), "PATCH", f"/forms/{form['id']}",
                          {"version": form["version"], "allowed_origins": ["https://old.com"]})
        assert res.status_code == 200, res.text

        async def listed() -> Any:
            items = (await _call(ns, _rep(ns.org_a), "GET", "/forms")).json()["items"]
            return items[0]["seen_host"]

        assert [r["host"] for r in res.json()["seen_on"]] == ["old.com"]
        assert await listed() == "old.com"
        await _call(ns, _admin(ns.org_a), "PATCH", f"/forms/{form['id']}",
                    {"version": res.json()["version"], "allowed_origins": ["https://new.com"]})
        assert await _seen(ns, form, ns.org_a) == [] and await listed() is None


# ── 5. A form that takes no answers ─────────────────────────────────────────


@_DB_GATE
class TestAFormThatIsNotLive:

    async def test_paused_closed_past_deleted_and_mirror_write_nothing(self, ns) -> None:  # noqa: F811
        a = ns.org_a
        admin = _admin(a)
        form = await _form(ns, a)
        await _call(ns, admin, "POST", f"/forms/{form['id']}/pause")
        assert "not taking answers" in (await _load(ns, form)).text
        assert _stored(ns, form) is None
        await _call(ns, admin, "POST", f"/forms/{form['id']}/publish")
        _exec(ns, "UPDATE crm_forms SET closes_at = now() - interval '1 hour' "
                  "WHERE id = CAST(:f AS uuid)", f=form["id"])
        assert "closed" in (await _load(ns, form)).text
        _exec(ns, "UPDATE crm_forms SET closes_at = NULL WHERE id = CAST(:f AS uuid)", f=form["id"])
        _set_mode(ns, a, "mirror")
        assert (await _load(ns, form)).status_code == 404
        _set_mode(ns, a, "native")
        await _call(ns, admin, "POST", f"/forms/{form['id']}/close")
        assert (await _load(ns, form)).status_code == 200
        assert _stored(ns, form) is None
        await _call(ns, admin, "DELETE", f"/forms/{form['id']}")
        assert (await _load(ns, form)).status_code == 404
        assert _stored(ns, form) is None

    async def test_a_form_that_a_member_pauses_under_a_load_writes_nothing(self, ns) -> None:  # noqa: F811
        """The row under the lock decides, and not the row that the page drew."""
        from gateway.routes.crm import form_seen

        form = await _form(ns, ns.org_a)
        await _call(ns, _admin(ns.org_a), "POST", f"/forms/{form['id']}/pause")
        async with tenant_engine_scope(_app_dsn(ns)), tenant_session(ns.org_a) as db:
            row = (await db.execute(text(form_seen._LOCK_SQL), {
                "id": form["id"], "org": ns.org_a, "door": _door_id(ns, form["id"])})).first()
            assert row is None


# ── 6. The write fails ──────────────────────────────────────────────────────


@_DB_GATE
class TestAFailedWrite:

    @pytest.mark.parametrize("sql", [
        "SELECT 1/0 AS x, CAST(:seen AS text), CAST(:id AS text), CAST(:org AS text)",
        "UPDATE crm_forms SET seen_on = '{}'::jsonb WHERE id = CAST(:id AS uuid) "
        "AND CAST(:seen AS text) <> CAST(:org AS text)",
        "UPDATE no_such_table SET x = :seen WHERE id = :id AND o = :org",
    ])
    async def test_the_page_shows_and_the_transaction_is_good(self, ns, monkeypatch, sql) -> None:  # noqa: F811
        """``raise`` turns an aborted transaction into the 404 page (H-249).
        Mutation: take the savepoint away -> red."""
        from gateway.routes.crm import form_seen

        monkeypatch.setattr(get_settings(), "tenant_session_abort_mode", "raise", raising=False)
        form = await _form(ns, ns.org_a)
        good = await _load(ns, form, "?embed=1")
        monkeypatch.setattr(form_seen, "_WRITE_SQL", sql)
        res = await _load(ns, form)
        assert res.status_code == 200 and "<form" in res.text
        assert good.status_code == 200
        assert _stored(ns, form) is None


# ── 7. A new link, and the CHECK ────────────────────────────────────────────


@_DB_GATE
class TestTheRow:

    async def test_a_new_link_clears_the_list(self, ns) -> None:  # noqa: F811
        form = await _form(ns, ns.org_a)
        await _load(ns, form)
        res = await _call(ns, _admin(ns.org_a), "POST", f"/forms/{form['id']}/rotate-token")
        assert res.status_code == 200, res.text
        assert await _seen(ns, form, ns.org_a) == []
        assert (await _load(ns, form)).status_code == 404, "the old code stops"
        assert _stored(ns, form) is None
        await _load(ns, {**form, "token": res.json()["token"]})
        assert len(await _seen(ns, form, ns.org_a)) == 1

    async def test_the_check_keeps_the_row_a_row(self, ns) -> None:  # noqa: F811
        form = await _form(ns, ns.org_a)
        for bad in ({}, "x", 7, [{}] * 11, ["a" * 9000]):
            with pytest.raises(IntegrityError):
                _put(ns, form, bad)
        _put(ns, form, [{}] * 10)
        assert await _seen(ns, form, ns.org_a) == [], "a bad entry never fails a read"
