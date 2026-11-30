"""R8 — the identifier term ``tax_id``, through the real router (WS-SEM SEM-22).

Spec: ``project-docs/specs/semantic_model.md`` §10.2, the SEM-22 row (task
4247). Against a REAL Postgres, as the non-privileged role of the phase-4
rehearsal, with the harness of ``test_crm_questions_r8.py``. The seed goes
in as the superuser, so each read below is the first thing the app role
does.

1. An uncertified field gives no key.
2. An admin certifies a text field of the companies through ``/answer``,
   and ``certified_tax_id_field`` gives its key.
3. A member who is not an admin cannot certify: ``/answer`` is 403, and
   ``/reply`` records a proposal only.
4. A second certification replaces the first. "None of these" removes the
   answer, and the read gives None.
5. A retired or deleted field gives None.
6. Org B reads no term of org A, also when the read names org A, and a
   certification of org B does not show in org A.
7. With ``CRM_TAX_ID_TERM_ORGS`` empty, no question shows and the read
   gives None.

Mutation: drop ``organization_id`` from ``_IDENTIFIER_FIELDS_SQL`` and item 6
still holds by RLS. Read the answer with no check of the fields, and item 5
fails. Accept ``None`` for a money term in ``answer_problem`` and the
hermetic file fails.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit.test_crm_questions_r8 import (  # noqa: F401
    _user,
    bound,
    call,
    cursor_state,
    mirror,
    module_row,
    plan,
    q_env,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

# Without the gate the suite ERRORS where no ladder URL is set (deploy.yml).
pytestmark = _DB_GATE

Q = "/crm/questions"
TAX = "term:@company:tax-id"

#: key, label, type: the custom fields of the companies.
COMPANY = [
    ("Region", "Region", "text"),
    ("GSTIN_No", "GSTIN No", "text"),
    ("PAN", "PAN", "text"),
    ("GST_Amount", "GST Amount", "currency"),
]


def seed(p: Any, org: str) -> None:
    mirror(p, org, [module_row("Invoices", custom=False, singular="Invoice")])
    plan(p, org, [])
    with p.admin_engine.begin() as c:
        for position, (key, label, kind) in enumerate(COMPANY):
            c.execute(text(
                "INSERT INTO crm_field_defs (organization_id, entity, key, label, type, "
                "source, provider_api_name, position) VALUES (CAST(:o AS uuid), "
                "'company', :k, :l, :t, 'zoho', :k, :pos)"),
                {"o": org, "k": key, "l": label, "t": kind, "pos": position})
        # A field of another object is never a tax id.
        c.execute(text(
            "INSERT INTO crm_field_defs (organization_id, entity, key, label, type, "
            "source, provider_api_name, position) VALUES (CAST(:o AS uuid), "
            "'contact', 'GST_Contact', 'GST Contact', 'text', 'zoho', 'GST_Contact', 0)"),
            {"o": org})


@pytest.fixture
def tax_env(q_env, monkeypatch):
    """The seed of both orgs, the flag on, and a raw Redis fake under the
    real tenant wrapper for the clear of a late answer."""
    from acb_common import get_settings
    from gateway.routes.crm import questions as routes

    from tests.unit._crm_redis_fake import RawRedis, tenant_client

    monkeypatch.setattr(get_settings(), "crm_tax_id_term_orgs", "*", raising=False)
    fake = RawRedis()
    monkeypatch.setattr(routes, "_redis", lambda: tenant_client(fake))
    seed(q_env, q_env.org_a)
    seed(q_env, q_env.org_b)
    return q_env


async def certified(p: Any, session_org: str, org: str | None = None) -> Any:
    from gateway.routes.crm.questions import certified_tax_id_field

    return await bound(p, session_org,
                       lambda db: certified_tax_id_field(db, org or session_org))


async def tax_question(p: Any, org: str, *, everything: bool = False) -> Any:
    res = await call(p, _user(org), "GET",
                     f"{Q}?limit=200" + ("&all=1" if everything else ""))
    assert res.status_code == 200, res.text
    body = res.json()
    found = [q for q in [*body["shown"], *body.get("answered", [])] if q["id"] == TAX]
    return found[0] if found else None


async def answer(p: Any, org: str, value: Any, *, admin: bool = True) -> Any:
    return await call(p, _user(org, admin=admin), "POST", f"{Q}/{TAX}/answer",
                      {"value": value})


async def reply(p: Any, org: str, choice: str, *, admin: bool = True) -> Any:
    return await call(p, _user(org, admin=admin), "POST", f"{Q}/{TAX}/reply",
                      {"choice": choice})


def term_answers(p: Any, org: str) -> dict:
    return (cursor_state(p, org, "zoho:questions") or {}).get("term_answers") or {}


# ── 1 and 2: uncertified, then certified ────────────────────────────────────


async def test_an_uncertified_field_gives_no_key(tax_env) -> None:
    p = tax_env
    assert await certified(p, p.org_a) is None
    q = await tax_question(p, p.org_a)
    assert q is not None and q["reason"] == "open" and q["money"] is False
    assert [c["value"] for c in q["choices"]] == ["GSTIN_No", "PAN"]
    assert [o["value"] for o in q["options"]] == ["Region", "GSTIN_No", "PAN"]
    assert q["none"] is True
    assert await certified(p, p.org_a) is None


async def test_a_certified_field_gives_its_key(tax_env) -> None:
    p = tax_env
    res = await answer(p, p.org_a, "GSTIN_No")
    assert res.status_code == 200, res.text
    assert await certified(p, p.org_a) == "GSTIN_No"
    assert term_answers(p, p.org_a) == {TAX: {"field": "GSTIN_No"}}
    q = await tax_question(p, p.org_a, everything=True)
    assert q is not None and q["reason"] == "answered" and q["current"] == "GSTIN_No"


async def test_a_money_field_or_a_field_of_another_object_is_refused(tax_env) -> None:
    p = tax_env
    for value in ("GST_Amount", "GST_Contact"):
        res = await answer(p, p.org_a, value)
        assert res.status_code == 422, res.text
    assert await certified(p, p.org_a) is None


# ── 3: only an admin certifies ──────────────────────────────────────────────


async def test_a_non_admin_cannot_certify(tax_env) -> None:
    p = tax_env
    res = await answer(p, p.org_a, "GSTIN_No", admin=False)
    assert res.status_code == 403, res.text
    res = await reply(p, p.org_a, "GSTIN_No", admin=False)
    assert res.status_code == 200, res.text
    assert res.json()["result"] == "proposal"
    assert await certified(p, p.org_a) is None
    assert TAX not in term_answers(p, p.org_a)


# ── 4: superseded and rejected ──────────────────────────────────────────────


async def test_a_second_certification_replaces_the_first(tax_env) -> None:
    p = tax_env
    assert (await answer(p, p.org_a, "GSTIN_No")).status_code == 200
    res = await reply(p, p.org_a, "PAN")
    assert res.status_code == 200 and res.json()["result"] == "answer", res.text
    assert await certified(p, p.org_a) == "PAN"
    assert term_answers(p, p.org_a) == {TAX: {"field": "PAN"}}


async def test_a_rejected_answer_gives_none(tax_env) -> None:
    p = tax_env
    assert (await answer(p, p.org_a, "GSTIN_No")).status_code == 200
    res = await reply(p, p.org_a, "none")
    assert res.status_code == 200 and res.json()["result"] == "answer", res.text
    assert await certified(p, p.org_a) is None
    assert TAX not in term_answers(p, p.org_a)
    # The refusal holds: the question does not ask again on the same fields.
    assert await tax_question(p, p.org_a) is None


async def test_none_of_these_on_an_open_question_certifies_nothing(tax_env) -> None:
    p = tax_env
    res = await answer(p, p.org_a, None)
    assert res.status_code == 200, res.text
    assert await certified(p, p.org_a) is None


# ── 5: a retired or deleted field ───────────────────────────────────────────


async def test_a_retired_or_deleted_field_gives_none(tax_env) -> None:
    p = tax_env
    assert (await answer(p, p.org_a, "GSTIN_No")).status_code == 200
    with p.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE crm_field_defs SET retired_at = now() WHERE organization_id = "
            "CAST(:o AS uuid) AND entity = 'company' AND key = 'GSTIN_No'"), {"o": p.org_a})
    assert await certified(p, p.org_a) is None
    with p.admin_engine.begin() as c:
        c.execute(text(
            "DELETE FROM crm_field_defs WHERE organization_id = CAST(:o AS uuid) "
            "AND entity = 'company' AND key = 'GSTIN_No'"), {"o": p.org_a})
    assert await certified(p, p.org_a) is None


# ── 6: the tenancy ──────────────────────────────────────────────────────────


async def test_org_b_reads_no_term_of_org_a(tax_env) -> None:
    p = tax_env
    assert (await answer(p, p.org_a, "GSTIN_No")).status_code == 200
    assert await certified(p, p.org_a) == "GSTIN_No"
    # Org B has the same fields, and its session reads nothing of org A.
    assert await certified(p, p.org_b) is None
    assert await certified(p, p.org_b, p.org_a) is None
    q = await tax_question(p, p.org_b)
    assert q is not None and q["reason"] == "open"


async def test_a_certification_of_org_b_does_not_show_in_org_a(tax_env) -> None:
    p = tax_env
    assert (await answer(p, p.org_b, "PAN")).status_code == 200
    assert await certified(p, p.org_b) == "PAN"
    assert await certified(p, p.org_a) is None
    assert term_answers(p, p.org_a) == {}
    assert (await answer(p, p.org_a, "GSTIN_No")).status_code == 200
    assert await certified(p, p.org_a) == "GSTIN_No"
    assert await certified(p, p.org_b) == "PAN"


# ── 7: dark ─────────────────────────────────────────────────────────────────


async def test_the_flag_off_offers_nothing_and_reads_none(tax_env, monkeypatch) -> None:
    from acb_common import get_settings

    p = tax_env
    assert (await answer(p, p.org_a, "GSTIN_No")).status_code == 200
    monkeypatch.setattr(get_settings(), "crm_tax_id_term_orgs", "", raising=False)
    assert await certified(p, p.org_a) is None
    assert await tax_question(p, p.org_a, everything=True) is None
    res = await answer(p, p.org_a, "PAN")
    assert res.status_code == 409, res.text
