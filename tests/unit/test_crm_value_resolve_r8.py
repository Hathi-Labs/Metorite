"""R8 — a record name in part, through the real router (SEM-3, task 4279).

Spec: ``project-docs/specs/semantic_model.md`` §5 step 4 and §10.2 row SEM-3.
Against a REAL Postgres, as the non-privileged role of the phase-4 rehearsal.
The fixture is synthetic: no name or value of a real org.

1. A lookup filter by a part of a name counts each spelling of the ONE name
   that it means, and the answer names them.
2. Two names that fit give no total: a 422 ``ambiguous_value`` that names them.
3. A member gets no match and no name from a record that they cannot read:
   another org, a hidden field, and a user with no CRM grant.
4. No record name is kept as an alias fact of the org.
5. A filter that fits no name counts zero and names the nearest stored names.
6. The old filter words, a ``query`` leaf and the module list count the same.
7. Off ``SEMANTIC_MODEL_ORGS`` each answer is the answer of before.

Non-vacuity (each mutation was run once, and the named test went red): drop
``ref.visible`` from ``_name_filters``, seed ``{**matches, **stored}``, drop
the flag check of ``lookup_names``, and bind the first of several fits.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import json
from typing import Any
from urllib.parse import urlencode

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit.test_crm_answer_first_r8 import member
from tests.unit.test_crm_questions_r8 import (  # noqa: F401
    bound,
    call,
    cursor,
    fills,
    mirror,
    module_row,
    q_env,
    records,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

# Without the gate the suite ERRORS where no ladder URL is set (deploy.yml).
pytestmark = _DB_GATE

#: key, type, visible.
FIELDS: list[tuple[str, str, bool]] = [
    ("Name", "text", True),
    ("Customer", "lookup", True),
    ("Partner", "lookup", False),
    ("Secret_Note", "text", False),
    ("Fee", "currency", True),
]


def _row(i: int, customer: str, fee: int, partner: str = "Hidden Partner") -> dict[str, Any]:
    return {"Name": f"INV-{i}", "Customer": {"id": f"90000000000000{i:04d}", "name": customer},
            "Partner": {"id": f"80000000000000{i:04d}", "name": partner}, "Fee": fee,
            "Secret_Note": f"Covert Plan {i}" if i == 3 else "plain"}


ROWS_A = [
    _row(1, "Zenith Global Pvt Ltd", 100),
    _row(2, "ZENITH GLOBAL PVT. LTD.\u00a0", 200),
    _row(3, "Acme Traders", 1000),
    _row(4, "Acme Foods", 2000),
    _row(5, "मुंबई ट्रेडर्स", 7),
    _row(6, "R.K. Steels", 11),
    _row(7, "RK STEELS", 13),
    _row(8, "PhonePe Pvt. Ltd.", 17),
    _row(9, "PHONEPE PVT LTD", 19),
    _row(10, "Mu Corp", 100),
    _row(11, "MU CORP\u2003", 101),
    _row(12, "Mu Corp\u3000", 102),
    _row(13, "Kappa Works\u202f", 23),
    _row(14, "\u0130pek Yarn", 29),
    _row(15, "ipek yarn", 31),
    _row(16, "\u039f\u0394\u039f\u03a3 Cargo", 37),
    _row(17, "\u03bf\u03b4\u03bf\u03c3 cargo", 41),
]
#: Org B holds the same keys, and names that org A never holds.
ROWS_B = [_row(1, "Bluewater Secret Holdings", 99999), _row(2, "Zenith Foreign", 55555)]


@pytest.fixture
def vr(q_env, monkeypatch):
    from acb_common import get_settings

    p = q_env
    for org, rows in ((p.org_a, ROWS_A), (p.org_b, ROWS_B)):
        mirror(p, org, [module_row("Invoices", custom=False, singular="Invoice")])
        with p.admin_engine.begin() as c:
            for position, (key, kind, visible) in enumerate(FIELDS):
                c.execute(text(
                    "INSERT INTO crm_field_defs (organization_id, entity, key, label, "
                    "type, source, provider_api_name, position, visible) VALUES "
                    "(CAST(:o AS uuid), 'module:Invoices', :k, :k, :t, 'zoho', :k, "
                    ":pos, :v)"),
                    {"o": org, "k": key, "t": kind, "pos": position, "v": visible})
        fills(p, org, "Invoices", {key: 1.0 for key, _t, _v in FIELDS})
        records(p, org, "Invoices", rows)
    settings = get_settings()
    monkeypatch.setattr(settings, "crm_module_find_orgs", "*", raising=False)
    monkeypatch.setattr(settings, "crm_questions_orgs", "*", raising=False)

    def flag(value: str) -> None:
        monkeypatch.setattr(settings, "semantic_model_orgs", value, raising=False)

    p.flag = flag
    flag(p.org_a)
    return p


def _path(pairs: dict[str, str]) -> str:
    return "/crm/aggregate?" + urlencode(
        {"entity": "module:Invoices", "measure": "sum", "field": "Fee", **pairs})


async def _ok(p: Any, org: str, **pairs: str) -> dict[str, Any]:
    res = await call(p, member(org), "GET", _path(pairs))
    assert res.status_code == 200, (pairs, res.text)
    return res.json()


async def _by(p: Any, org: str, value: str, key: str = "field.Customer") -> dict[str, Any]:
    return await _ok(p, org, **{key: value})


async def test_a_part_of_a_name_counts_each_spelling_of_one_customer(vr, app_engine) -> None:
    for asked in ("zenith", "Zenith Global", "zenith global pvt ltd"):
        got = await _by(vr, vr.org_a, asked)
        assert (got["total"], got["records"]) == (300, 2), (asked, got)
        assert sorted(got["matched"]["Customer"]) == [
            "ZENITH GLOBAL PVT. LTD.", "Zenith Global Pvt Ltd"]
    got = await _by(vr, vr.org_a, "मुंबई")
    assert (got["total"], got["records"]) == (7, 1)


async def test_dots_and_case_keep_one_customer_whole(vr, app_engine) -> None:
    for asked, total in (("rk steels", 24), ("R.K. Steels", 24), ("rk", 24),
                         ("phonepe", 36), ("PhonePe", 36), ("phone pe", 36)):
        got = await _by(vr, vr.org_a, asked)
        assert (got["total"], got["records"]) == (total, 2), (asked, got)


async def test_each_name_that_the_answer_states_is_counted(vr, app_engine) -> None:
    """A stored name can end in a wide space that SQL does not trim."""
    for asked in ("mu", "Mu Corp", "mu corp"):
        got = await _by(vr, vr.org_a, asked)
        assert (got["total"], got["records"]) == (303, 3), (asked, got)
        assert len(got["matched"]["Customer"]) == 3, got
    got = await _by(vr, vr.org_a, "kappa")
    assert (got["total"], got["records"]) == (23, 1), got
    assert (await _by(vr, vr.org_a, "mu", "field.Customer.not"))["total"] == 3528


async def test_each_counted_name_of_another_script_is_stated(vr, app_engine) -> None:
    """Postgres and Python lower some letters in two ways. The arm compares the
    stated names as they are, and the matcher reads both forms as one name."""
    for asked, total in (("ipek", 60), ("\u03bf\u03b4\u03bf\u03c3", 78),
                         ("\u039f\u0394\u039f\u03a3 cargo", 78)):
        got = await _by(vr, vr.org_a, asked)
        assert (got["total"], got["records"]) == (total, 2), (asked, got)
        assert len(got["matched"]["Customer"]) == 2, got


async def test_a_part_finds_a_name_in_each_spelling_of_its_letters(vr, app_engine) -> None:
    """The read of the names must hold each name that the words may mean."""
    import unicodedata

    rows = [("Gro\u00df Metals", 43), ("\u00b5Tech Labs", 47), ("\ufb01lter Works", 53),
            ("\u09df\u09be\u09a6 Traders", 59), ("\u095bubin Stores", 61),
            ("Cafe\u0301 Rio", 67), ("I\u0307zmir Mills", 71)]
    with vr.admin_engine.begin() as c:
        for i, (name, fee) in enumerate(rows):
            row = _row(100 + i, name, fee)
            c.execute(text(
                "INSERT INTO crm_module_records (organization_id, module, ext_source, "
                "ext_id, name, fields) VALUES (CAST(:o AS uuid), 'Invoices', 'zoho', :e, "
                ":e, CAST(:f AS jsonb))"),
                {"o": vr.org_a, "e": row["Name"], "f": json.dumps(row)})
    for name, fee in rows:
        composed = unicodedata.normalize("NFC", name)
        for asked in (name.split()[0], name, composed.split()[0], composed):
            got = await _by(vr, vr.org_a, asked)
            assert (got["total"], got["records"]) == (fee, 1), (ascii(asked), got)
            assert got["matched"]["Customer"] == [name], ascii(got["matched"])


async def test_a_cut_read_still_counts_a_full_stored_name(vr, app_engine, monkeypatch) -> None:
    from gateway.routes.crm import field_sql

    monkeypatch.setattr(field_sql, "NAME_SCAN", 1)
    got = await _by(vr, vr.org_a, "acme traders")
    assert (got["total"], got["records"]) == (1000, 1), got


async def test_two_customers_never_share_a_total(vr, app_engine) -> None:
    for pairs in ({"field.Customer": "acme"}, {"field.Customer.not": "acme"},
                  {"field.Customer.in": "zenith,acme"},
                  {"query": json.dumps([{"field": "Customer", "op": "eq", "value": "acme"}])}):
        res = await call(vr, member(vr.org_a), "GET", _path(pairs))
        assert res.status_code == 422, (pairs, res.text)
        detail = res.json()["detail"]
        assert detail["code"] == "ambiguous_value" and detail["filter"] == "Customer"
        assert sorted(detail["names"]) == ["Acme Foods", "Acme Traders"]
        assert "Ask the member which one" in detail["message"]


async def test_the_words_the_query_and_the_list_count_the_same(vr, app_engine) -> None:
    leaf = json.dumps([{"field": "Customer", "op": "eq", "value": "zenith"}])
    assert (await _ok(vr, vr.org_a, query=leaf))["total"] == 300
    both = json.dumps([{"field": "Customer", "op": "in",
                        "value": ["zenith", "acme foods"]}])
    got = await _ok(vr, vr.org_a, query=both)
    assert (got["total"], got["records"]) == (2300, 3), got
    assert (await _by(vr, vr.org_a, "zenith,acme foods",
                      "field.Customer.in"))["total"] == 2300
    assert (await _by(vr, vr.org_a, "zenith", "field.Customer.not"))["total"] == 3531
    listed = await call(vr, member(vr.org_a), "GET",
                        "/crm/modules/Invoices/records?field.Customer=zenith")
    assert listed.status_code == 200, listed.text
    assert listed.json()["total"] == 2, listed.json()


async def test_no_name_comes_from_a_record_that_the_member_cannot_read(
    vr, app_engine,
) -> None:
    from acb_auth import UserContext, UserRole, build_access

    # Another org: its names give no match and no hint.
    for asked in ("bluewater", "secret holdings", "Zenith Foreign"):
        got = await _by(vr, vr.org_a, asked)
        assert got["records"] == 0, (asked, got)
        assert "Bluewater" not in json.dumps(got) and "Foreign" not in json.dumps(
            got.get("near_values"))
    # A hidden field: the exact name reads as before, and a part names nothing.
    got = await _by(vr, vr.org_a, "hidden", "field.Partner")
    assert got["records"] == 0 and got["near_values"] == {}, got
    # No CRM grant: no answer at all.
    outsider = UserContext(email="out@crm-sem3.test", role=UserRole.EMPLOYEE,
                           access=build_access([]), organization_id=vr.org_a)
    res = await call(vr, outsider, "GET", _path({"field.Customer": "zenith"}))
    assert res.status_code in (403, 404), res.text
    assert "Zenith" not in res.text


async def test_a_hidden_text_field_names_no_stored_value(vr, app_engine) -> None:
    """Task 4377: a part of a hidden text value counted its record and named
    the whole value in ``matched``."""
    for flag in (vr.org_a, ""):
        vr.flag(flag)
        got = await _by(vr, vr.org_a, "covert", "field.Secret_Note")
        assert got["records"] == 0, got
        assert "matched" not in got and "Covert" not in json.dumps(got), got
        # The full stored value, in any case, still counts, as before.
        exact = await _by(vr, vr.org_a, "covert plan 3", "field.Secret_Note")
        assert exact["records"] == 1 and "matched" not in exact, exact


async def test_a_name_that_fits_none_counts_zero_and_names_the_nearest(
    vr, app_engine,
) -> None:
    got = await _by(vr, vr.org_a, "Zenit Globel")
    assert got["records"] == 0, got
    assert any("Zenith" in n or "ZENITH" in n for n in got["near_values"]["Customer"])


async def test_no_record_name_is_kept_as_a_fact_of_the_org(vr, app_engine) -> None:
    await _by(vr, vr.org_a, "zenith")
    await _ok(vr, vr.org_a, query=json.dumps(
        [{"field": "Customer", "op": "eq", "value": "zenith"}]))
    with vr.admin_engine.begin() as c:
        rows = c.execute(text(
            "SELECT cursor_state::text FROM crm_sync_cursors WHERE organization_id = "
            "CAST(:o AS uuid)"), {"o": vr.org_a}).fetchall()
    assert "enith" not in " ".join(str(r[0]) for r in rows).lower(), rows


async def test_a_cut_read_binds_no_part_of_a_name(vr, app_engine, monkeypatch) -> None:
    from gateway.routes.crm import field_sql

    monkeypatch.setattr(field_sql, "NAME_SCAN", 1)
    res = await call(vr, member(vr.org_a), "GET", _path({"field.Customer": "zen"}))
    assert res.status_code == 422, res.text
    assert res.json()["detail"]["code"] == "ambiguous_value"


async def test_off_the_flag_each_answer_is_the_one_of_before(vr, app_engine) -> None:
    vr.flag("")
    for asked in ("zenith", "acme"):
        got = await _by(vr, vr.org_a, asked)
        assert got["records"] == 0, got
        assert "near_values" not in got and "matched" not in got
    exact = await _by(vr, vr.org_a, "Acme Traders")
    assert exact["total"] == 1000 and "matched" not in exact
    # The other org is not on the list either.
    vr.flag(vr.org_b)
    assert (await _by(vr, vr.org_a, "zenith"))["records"] == 0
