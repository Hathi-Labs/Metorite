"""CRM-FORMS S13a (task 5348): the suppression list and the opt-out door.

Spec: ``project-docs/specs/crm_conversational.md`` "S13 build notes" B5, B6
and B7, and CRM-M11 items 3 and 4. Code: ``gateway/mail_suppression.py``,
``gateway/mail_optout.py``, ``gateway/public_door.py`` and migration 633.

The static half runs everywhere:

1. The gate module lives outside ``routes/crm``, and a fixed list names the
   callers of each of its functions. Only the gate module runs SQL on the two
   tables. Mutation: call ``is_suppressed`` from a new module. The list test
   fails.
2. The hash is per org and keeps no address (FX-70).
3. The CRM start over and the member purge name neither table.
4. ``crm_forms_mail_orgs`` is in the registry, empty, and owner-only. The
   opt-out door reads no flag.
5. The page of a link has one button, no script, and no org.

The R8 half runs against a REAL Postgres, as the NON-privileged role, through
the real door routes:

6. A minted link has the standing door of the org and a new ``u``. GET shows
   the button and changes nothing. POST suppresses the address at once, while
   ``PUBLIC_DOOR_ORGS`` and ``CRM_FORMS_ORGS`` hold no org. A form body (not
   JSON) is fine.
7. An unknown ``u``, a bad ``u``, no ``u`` and a ``u`` of another org give the
   same bytes as a known ``u``, and change nothing (no oracle).
8. Company B reads no row of company A.
9. The row survives the CRM start over and the member purge.
10. A rotate and a close never touch the standing door.
11. Migration 633 is found by content and replays with no change.

Without the database the R8 tests SKIP, and the run reads green. A skip is
not a pass.
"""

from __future__ import annotations

import ast
import re
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists

_ROOT = Path(__file__).resolve().parents[2]
_GATEWAY = _ROOT / "apps" / "services" / "gateway" / "gateway"
_TABLES = ("mail_suppressions", "mail_optout_links")

#: The callers of each function of the gate, by path under ``gateway/``. A new
#: caller joins this list in its own PR, with the review of B5. S13b and S13c
#: add the thank-you queue here, and STU-O9 adds its send.
CALLERS: dict[str, frozenset[str]] = {
    # S13b (task 5349): the enqueue of the thank-you mail asks the gate.
    # S13c (task 5350): the send job asks it again, and mints the link.
    "is_suppressed": frozenset({"routes/crm/form_mail.py", "routes/crm/form_mail_job.py"}),
    "suppress": frozenset(),
    "mint_optout_link": frozenset({"routes/crm/form_mail_job.py"}),
    "suppress_by_link": frozenset({"mail_optout.py"}),
}

#: The only module that runs SQL on the two tables.
_GATE = "mail_suppression.py"


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_suppression.py" in r8_lists.must_run()


# ── 1. The gate and its callers ─────────────────────────────────────────────


def _py_files() -> list[Path]:
    return sorted(p for p in _GATEWAY.rglob("*.py") if "__pycache__" not in p.parts)


def _uses(path: Path, name: str) -> bool:
    """True when *path* names ``mail_suppression.<name>`` or imports *name*
    from the gate."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if (isinstance(node, ast.Attribute) and node.attr == name
                and isinstance(node.value, ast.Name) and node.value.id == "mail_suppression"):
            return True
        if (isinstance(node, ast.ImportFrom) and (node.module or "").endswith("mail_suppression")
                and any(a.name == name for a in node.names)):
            return True
    return False


def test_the_gate_lives_outside_the_crm_routes() -> None:
    from gateway import mail_suppression

    path = Path(mail_suppression.__file__).resolve()
    assert path == (_GATEWAY / _GATE).resolve()
    assert "crm" not in path.relative_to(_GATEWAY.resolve()).parts


@pytest.mark.parametrize("name", sorted(CALLERS))
def test_a_fixed_list_names_the_callers_of_the_gate(name: str) -> None:
    found = {p.relative_to(_GATEWAY).as_posix() for p in _py_files()
             if p.name != _GATE and _uses(p, name)}
    assert found == CALLERS[name], (
        f"the callers of mail_suppression.{name} changed. A new caller joins "
        "CALLERS in a reviewed PR (S13 build notes B5).")


def test_only_the_gate_runs_sql_on_the_two_tables() -> None:
    pattern = re.compile(r"\b(?:FROM|INTO|UPDATE|JOIN|TABLE)\s+(?:mail_suppressions|mail_optout_links)\b",
                         re.I)
    hits = {p.relative_to(_GATEWAY).as_posix() for p in _py_files()
            if pattern.search(p.read_text(encoding="utf-8"))}
    assert hits == {_GATE}
    for pkg in ("packages", "apps"):
        for p in (_ROOT / pkg).rglob("*.py"):
            if "__pycache__" in p.parts or p.resolve() == (_GATEWAY / _GATE).resolve():
                continue
            assert not pattern.search(p.read_text(encoding="utf-8", errors="ignore")), p


# ── 2. The hash ─────────────────────────────────────────────────────────────


def test_the_hash_is_per_org_and_keeps_no_address() -> None:
    from gateway import mail_suppression as ms

    a, b = str(uuid.uuid4()), str(uuid.uuid4())
    one = ms.address_hash(a, "  Asha@Shop.TEST ")
    assert one == ms.address_hash(a, "asha@shop.test")
    assert re.fullmatch(r"[0-9a-f]{64}", one)
    assert one != ms.address_hash(b, "asha@shop.test"), "one address, one hash in each org"
    assert "asha" not in one


@pytest.mark.parametrize("bad", ["", "asha", "@shop.test", "asha@", "a@b@c", "a b@shop.test",
                                 "a" * 250 + "@x.test"])
def test_a_text_that_is_not_an_address_is_refused(bad: str) -> None:
    from gateway import mail_suppression as ms

    with pytest.raises(ms.AddressInvalid):
        ms.address_hash(str(uuid.uuid4()), bad)


async def test_a_bad_address_reads_as_suppressed_with_no_query() -> None:
    from gateway import mail_suppression as ms

    class _Db:
        async def execute(self, *_a: Any, **_k: Any) -> Any:
            raise AssertionError("no query for a bad address")

    assert await ms.is_suppressed(_Db(), str(uuid.uuid4()), "not an address") is True


# ── 3. The start over and the member purge ──────────────────────────────────


def test_the_start_over_and_the_member_purge_name_neither_table() -> None:
    from gateway.routes.admin.members import _PURGE_DELETES, _PURGE_KEEPS
    from gateway.routes.crm import core
    from gateway.routes.crm.settings import _RESET_DELETES

    named = (set(core.RESET_TABLES) | set(core.RESET_KEEPS) | set(_RESET_DELETES)
             | {r.table for r in (*_PURGE_DELETES, *_PURGE_KEEPS)})
    assert not named & set(_TABLES)
    assert not any(t.startswith("crm_") for t in _TABLES), (
        "a crm_ name would put the table in the start over lists")


# ── 4. The flag ─────────────────────────────────────────────────────────────


def test_the_mail_flag_is_registered_empty_and_owner_only() -> None:
    from acb_common.flag_registry import OWNER_ONLY_FLAGS, FlagRegistry

    assert FlagRegistry.model_fields["crm_forms_mail_orgs"].default == ""
    assert "crm_forms_mail_orgs" in OWNER_ONLY_FLAGS


def test_the_optout_door_reads_no_flag() -> None:
    """B7. The door kind skips ``PUBLIC_DOOR_ORGS``, and its two modules read
    no ``*_orgs`` setting, so a link works when the forms are off."""
    from gateway import public_door

    assert "mail_optout" in public_door.FLAG_EXEMPT_KINDS
    for name in ("mail_optout.py", _GATE):
        src = (_GATEWAY / name).read_text(encoding="utf-8")
        assert not re.search(r"[a-z_]+_orgs\b", src), name
        assert "get_settings" not in src, name


# ── 5. The page ─────────────────────────────────────────────────────────────


def test_the_page_has_one_button_and_runs_nothing() -> None:
    from gateway import mail_optout

    u = "A" * 43
    page = mail_optout.ask_page("/f/" + "T" * 43, u)
    body = page.body.decode()
    assert f'<form method="post" action="/f/{"T" * 43}/submit?u={u}">' in body
    assert body.count("<button") == 1 and "<script" not in body and "<style" not in body
    assert page.headers["content-security-policy"].startswith("default-src 'none'")
    assert "form-action 'self'" in page.headers["content-security-policy"]
    assert page.headers["referrer-policy"] == "no-referrer"
    for cut in ('"><script>x</script>', None, "", u[:-1]):
        bad = mail_optout.ask_page("/f/" + "T" * 43, cut).body.decode()
        assert "<script" not in bad and "<form" not in bad
        assert mail_optout.INCOMPLETE_TEXT in bad, "a cut link shows the next step"


# ── R8 ──────────────────────────────────────────────────────────────────────

from tests.unit.test_crm_forms_r8 import _app_dsn, _exec, _q  # noqa: E402
from tests.unit.test_crm_public_form_r8 import _door, ns  # noqa: E402,F401 — the fixture
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: E402,F401
    _DB_GATE,
    app_engine,
    promoted,
)

FORMS = "https://forms.test"


@pytest.fixture
def mail(ns, monkeypatch):  # noqa: F811 — a fixture
    """The fixture of the form suite, with the door and the forms OFF for
    every org, and a forms host. The rows of this suite go after each test."""
    settings = get_settings()
    monkeypatch.setattr(settings, "public_door_orgs", "", raising=False)
    monkeypatch.setattr(settings, "crm_forms_orgs", "", raising=False)
    monkeypatch.setattr(settings, "forms_public_base_url", FORMS, raising=False)
    yield ns
    with ns.admin_engine.begin() as c:
        for org in (ns.org_a, ns.org_b):
            for table in _TABLES:
                c.execute(text(f"DELETE FROM {table} WHERE organization_id = CAST(:o AS uuid)"),
                          {"o": org})
            c.execute(text("DELETE FROM public_doors WHERE organization_id = CAST(:o AS uuid) "
                           "AND kind = 'mail_optout'"), {"o": org})


async def _in_org(p: Any, org: str, fn: Any) -> Any:
    """Run *fn(db)* in ``tenant_session(org)`` as the app role, and commit."""
    from gateway.db import tenant_session

    from tests.unit._tenant_ladder import tenant_engine_scope

    async with tenant_engine_scope(_app_dsn(p)), tenant_session(org) as db:
        out = await fn(db)
        await db.commit()
        return out


async def _mint(p: Any, org: str, address: str) -> tuple[str, str, str]:
    from gateway import mail_suppression as ms

    _link_id, url = await _in_org(p, org, lambda db: ms.mint_optout_link(db, org, address))
    parts = urlsplit(url)
    token = parts.path.rsplit("/", 1)[1]
    return url, token, parse_qs(parts.query)["u"][0]


async def _suppressed(p: Any, org: str, address: str) -> bool:
    from gateway import mail_suppression as ms

    return await _in_org(p, org, lambda db: ms.is_suppressed(db, org, address))


def _rows(p: Any, org: str) -> int:
    return int(_q(p, "SELECT count(*) AS n FROM mail_suppressions "
                     "WHERE organization_id = CAST(:o AS uuid)", o=org)[0].n)


async def _form_post(p: Any, path: str) -> Any:
    """A post as a browser sends the form of the page: form-encoded."""
    import httpx

    from tests.unit._tenant_ladder import tenant_engine_scope

    async with tenant_engine_scope(_app_dsn(p)):
        from tests.unit.test_crm_public_form_r8 import _app

        transport = httpx.ASGITransport(app=_app())
        async with httpx.AsyncClient(transport=transport, base_url=FORMS,
                                     headers={"X-Real-IP": "198.51.100.30"}) as client:
            return await client.post(path, content=b"go=1",
                                     headers={"Content-Type": "application/x-www-form-urlencoded",
                                              "Origin": FORMS})


@_DB_GATE
class TestTheLink:

    async def test_a_link_suppresses_its_address_with_the_flags_off(self, mail) -> None:
        a = mail.org_a
        url, token, u = await _mint(mail, a, "Asha@Shop.test")
        assert url == f"{FORMS}/f/{token}?u={u}"
        assert re.fullmatch(r"[A-Za-z0-9_-]{43}", token) and re.fullmatch(r"[A-Za-z0-9_-]{43}", u)
        stored = _q(mail, "SELECT kind, ref_id, status, public_token, token_hash FROM public_doors "
                          "WHERE organization_id = CAST(:o AS uuid) AND kind = 'mail_optout'", o=a)
        assert len(stored) == 1
        door = stored[0]
        assert (str(door.ref_id), door.status, door.public_token) == (a, "live", token)
        links = _q(mail, "SELECT u_hash FROM mail_optout_links WHERE organization_id = CAST(:o AS uuid)",
                   o=a)
        assert len(links) == 1 and u not in links[0].u_hash

        # A second link of the org has the same door and a new u.
        _url2, token2, u2 = await _mint(mail, a, "ravi@shop.test")
        assert token2 == token and u2 != u

        page = await _door(mail, "GET", f"/f/{token}?u={u}")
        assert page.status_code == 200, page.text
        assert f'action="/f/{token}/submit?u={u}"' in page.text
        assert "<button" in page.text and "asha" not in page.text.lower()
        assert not await _suppressed(mail, a, "asha@shop.test"), "a page read changes nothing"

        done = await _form_post(mail, f"/f/{token}/submit?u={u}")
        assert done.status_code == 200, done.text
        assert "You will not get these emails again." in done.text
        assert await _suppressed(mail, a, "ASHA@shop.test")
        assert not await _suppressed(mail, a, "ravi@shop.test")
        assert _rows(mail, a) == 1
        row = _q(mail, "SELECT source, address_hash FROM mail_suppressions "
                       "WHERE organization_id = CAST(:o AS uuid)", o=a)[0]
        assert row.source == "unsubscribe" and "asha" not in row.address_hash

        again = await _form_post(mail, f"/f/{token}/submit?u={u}")
        assert (again.status_code, again.content) == (done.status_code, done.content)
        assert _rows(mail, a) == 1, "a second press adds no row"

    async def test_only_a_known_u_acts_and_claims_success(self, mail) -> None:
        """Review P1. The done page shows only when the address is on the list
        now. A cut, missing, unknown or other-org ``u`` shows the page "This
        link is not complete" and writes nothing."""
        from gateway import mail_optout

        a, b = mail.org_a, mail.org_b
        _url, token, u = await _mint(mail, a, "asha@shop.test")
        _url_b, token_b, u_b = await _mint(mail, b, "bo@other.test")
        known = await _form_post(mail, f"/f/{token}/submit?u={u}")
        assert known.status_code == 200 and mail_optout.DONE_TEXT in known.text
        assert _rows(mail, a) == 1
        _exec(mail, "DELETE FROM mail_suppressions WHERE organization_id = CAST(:o AS uuid)", o=a)
        answers = {}
        for name, path in (("unknown", f"/f/{token}/submit?u={'Z' * 43}"),
                           ("bad", f"/f/{token}/submit?u=abc"),
                           ("none", f"/f/{token}/submit"),
                           ("other_org_u", f"/f/{token}/submit?u={u_b}")):
            res = await _form_post(mail, path)
            answers[name] = (res.status_code, res.content)
        assert len(set(answers.values())) == 1, answers
        status, content = next(iter(answers.values()))
        assert status == 200 and mail_optout.INCOMPLETE_TEXT.encode() in content
        assert mail_optout.DONE_TEXT.encode() not in content
        assert _rows(mail, a) == 0 and _rows(mail, b) == 0, "no unknown u writes a row"

        # A page read echoes only the u of the request in the action.
        seen = await _door(mail, "GET", f"/f/{token}?u={u}")
        unknown = await _door(mail, "GET", f"/f/{token}?u={'Z' * 43}")
        assert seen.status_code == unknown.status_code == 200
        assert seen.content.replace(u.encode(), b"U") == unknown.content.replace(b"Z" * 43, b"U")
        # The link of org B acts in org B only.
        await _form_post(mail, f"/f/{token_b}/submit?u={u_b}")
        assert _rows(mail, b) == 1 and _rows(mail, a) == 0

    async def test_a_form_door_of_the_org_stays_the_flat_404(self, mail) -> None:
        """B7 exempts the opt-out kind only. A form door with the flags off
        keeps the flat 404."""
        from gateway import public_door

        async def make(db: Any) -> str:
            _id, token = await public_door.create_door(db, kind="crm_form", ref_id=str(uuid.uuid4()))
            return token

        token = await _in_org(mail, mail.org_a, make)
        res = await _door(mail, "GET", f"/f/{token}")
        assert (res.status_code, res.content) == (404, public_door.NOT_FOUND_PAGE)


@_DB_GATE
class TestTheRows:

    async def test_company_b_reads_and_writes_no_row_of_company_a(self, mail) -> None:
        from gateway import mail_suppression as ms

        a, b = mail.org_a, mail.org_b
        assert await _in_org(mail, a, lambda db: ms.suppress(db, a, "asha@shop.test", "unsubscribe"))
        seen = await _in_org(mail, b, lambda db: db.execute(text(
            "SELECT count(*) FROM mail_suppressions")))
        assert seen.scalar_one() == 0
        with pytest.raises(Exception):  # noqa: B017 — RLS WITH CHECK refuses it
            await _in_org(mail, b, lambda db: ms.suppress(db, a, "x@shop.test", "unsubscribe"))
        assert _rows(mail, a) == 1

    async def test_the_row_survives_the_crm_start_over(self, mail) -> None:
        from gateway import mail_suppression as ms
        from gateway.routes.crm.core import reset_crm_from_admin

        a = mail.org_a
        await _in_org(mail, a, lambda db: ms.suppress(db, a, "asha@shop.test", "unsubscribe"))
        await _mint(mail, a, "ravi@shop.test")
        await _in_org(mail, a, lambda db: reset_crm_from_admin(db, a))
        assert await _suppressed(mail, a, "asha@shop.test")
        assert int(_q(mail, "SELECT count(*) AS n FROM mail_optout_links "
                            "WHERE organization_id = CAST(:o AS uuid)", o=a)[0].n) == 1

    async def test_the_row_survives_the_member_purge(self, mail, monkeypatch) -> None:
        """The address of the row is the address of the member who goes. The
        purge has no column to find it by, and keeps it."""
        from gateway import mail_suppression as ms
        from gateway.routes.admin import members
        from gateway.routes.admin._common import get_member
        from gateway.routes.crm import questions

        async def _no_keys(org: str, email: str) -> int:
            return 0

        monkeypatch.setattr(members, "record_admin_change", lambda *a, **k: None)
        monkeypatch.setattr(questions, "forget_member_keys", _no_keys)
        a = mail.org_a
        email = f"leaver-{uuid.uuid4().hex[:6]}@s13a-r8.test"
        owner = f"owner-{uuid.uuid4().hex[:6]}@s13a-r8.test"
        _exec(mail, "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                    "VALUES (:e, :e, 'employee', 'active', CAST(:o AS uuid))", e=email, o=a)
        # The purge refuses to leave the org with no owner, so the org gets one.
        with mail.admin_engine.begin() as c:
            c.execute(text(
                "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                "VALUES (:e, :e, 'executive', 'active', CAST(:o AS uuid))"), {"e": owner, "o": a})
            role_id = c.execute(text(
                "INSERT INTO org_role (organization_id, slug, display_name, is_system, rank) "
                "VALUES (CAST(:o AS uuid), 'owner', 'Owner', true, 0) "
                "ON CONFLICT DO NOTHING RETURNING id"), {"o": a}).scalar()
            if role_id is None:
                role_id = c.execute(text(
                    "SELECT id FROM org_role WHERE organization_id = CAST(:o AS uuid) "
                    "AND slug = 'owner'"), {"o": a}).scalar()
            c.execute(text(
                "INSERT INTO user_role (user_id, role_id, organization_id) "
                "SELECT id, :r, CAST(:o AS uuid) FROM app_user WHERE email = :e"),
                {"r": role_id, "e": owner, "o": a})
        try:
            await _in_org(mail, a, lambda db: ms.suppress(db, a, email, "unsubscribe"))
            await _mint(mail, a, email)

            async def purge(db: Any) -> Any:
                member = await get_member(db, a, email)
                return await members.purge_member_rows(db, a, member, actor_email=owner)

            await _in_org(mail, a, purge)
            assert await _suppressed(mail, a, email)
            assert int(_q(mail, "SELECT count(*) AS n FROM mail_optout_links "
                                "WHERE organization_id = CAST(:o AS uuid)", o=a)[0].n) == 1
        finally:
            with mail.admin_engine.begin() as c:
                for who in (email, owner):
                    c.execute(text("DELETE FROM user_role WHERE user_id IN "
                                   "(SELECT id FROM app_user WHERE email = :e)"), {"e": who})
                    c.execute(text("DELETE FROM app_user WHERE email = :e"), {"e": who})

    def test_no_key_names_a_member_or_a_crm_record(self, mail) -> None:
        """Only the org key reaches each table, so no member or CRM delete can
        cascade into it."""
        keys = _q(mail, (
            "SELECT rel.relname AS tbl, ref.relname AS target, c.confdeltype AS rule "
            "FROM pg_constraint c JOIN pg_class rel ON rel.oid = c.conrelid "
            "JOIN pg_class ref ON ref.oid = c.confrelid "
            "WHERE c.contype = 'f' AND rel.relname IN ('mail_suppressions', 'mail_optout_links')"))
        assert sorted((k.tbl, k.target, k.rule) for k in keys) == [
            ("mail_optout_links", "organization", "c"), ("mail_suppressions", "organization", "c")]
        cols = {r.column_name for r in _q(mail, (
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name IN ('mail_suppressions', 'mail_optout_links')"))}
        assert not {c for c in cols if "email" in c or c == "address"}, cols


@_DB_GATE
class TestTheStandingDoor:

    async def test_a_rotate_a_close_and_an_origin_write_never_touch_it(self, mail) -> None:
        from gateway import public_door

        a = mail.org_a
        _url, token, u = await _mint(mail, a, "asha@shop.test")
        door_id = str(_q(mail, "SELECT id FROM public_doors WHERE organization_id = CAST(:o AS uuid) "
                               "AND kind = 'mail_optout'", o=a)[0].id)
        for act in (public_door.rotate_door, public_door.close_door,
                    lambda db, d: public_door.set_door_origins(db, d, ["https://evil.example"])):
            with pytest.raises(public_door.DoorMissing):
                await _in_org(mail, a, lambda db, act=act: act(db, door_id))
        row = _q(mail, "SELECT status, allowed_origins FROM public_doors WHERE id = CAST(:d AS uuid)",
                 d=door_id)[0]
        assert (row.status, list(row.allowed_origins)) == ("live", [])
        with pytest.raises(ValueError, match="standing"):
            await _in_org(mail, a, lambda db: public_door.create_door(
                db, kind="mail_optout", ref_id=str(uuid.uuid4())))
        res = await _form_post(mail, f"/f/{token}/submit?u={u}")
        assert res.status_code == 200 and await _suppressed(mail, a, "asha@shop.test")

    def test_only_a_standing_door_holds_a_plain_token(self, mail) -> None:
        from sqlalchemy.exc import IntegrityError

        with (pytest.raises(IntegrityError, match="public_doors_public_token"),
              mail.admin_engine.begin() as c):
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": mail.org_a})
            c.execute(text(
                "INSERT INTO public_doors (organization_id, kind, ref_id, token_hash, "
                "public_token) VALUES (CAST(:o AS uuid), 'crm_form', gen_random_uuid(), "
                "repeat('c', 64), repeat('A', 43))"), {"o": mail.org_a})

    def test_the_migration_is_found_by_content_and_replays(self, mail) -> None:
        [migration] = [p for p in (_ROOT / "infra" / "postgres").glob("[0-9]*_*.sql")
                       if "CREATE TABLE IF NOT EXISTS mail_suppressions" in
                       p.read_text(encoding="utf-8")]
        sql = migration.read_text(encoding="utf-8")
        for table in _TABLES:
            assert f"ALTER TABLE {table} FORCE  ROW LEVEL SECURITY" in sql
        assert re.search(r"^\s+(address|email)\s", sql, re.M) is None, "no column keeps an address"
        before = _q(mail, "SELECT count(*) AS n FROM pg_constraint "
                          "WHERE conname LIKE 'mail_%' OR conname = 'public_doors_public_token'")[0].n
        with mail.admin_engine.connect() as c:
            c.exec_driver_sql(sql)
            c.commit()
        after = _q(mail, "SELECT count(*) AS n FROM pg_constraint "
                         "WHERE conname LIKE 'mail_%' OR conname = 'public_doors_public_token'")[0].n
        assert before == after
