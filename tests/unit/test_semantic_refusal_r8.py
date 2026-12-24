"""R8 — a refused total names the way, and is counted (WS-SEM SEM-4, task 3734).

Spec: ``project-docs/specs/semantic_model.md`` §5 steps 7 and 10, and §10.2
row SEM-4. Through the real router, against a REAL Postgres as the
non-privileged role of the phase-4 rehearsal. The fixture is synthetic.

1. An unknown field names the most filled fields of the module, at most 8, the
   most filled first, and no hidden field. A field with no value is not named.
2. It names the filter operators, with the filter words only for an org on
   ``CRM_MODULE_FIND_ORGS``.
3. Org B reads its own fields and fills only.
4. The refusal is counted once in the org's Redis, with no value of the call,
   and the line names the entity only when the route resolved it.
5. With long names, the chat tool still reads the operators and the fields.

Non-vacuity (each mutation was run once, and the named test went red):

* drop ``d.visible`` from ``filled_hint``:
  ``test_an_unknown_field_names_the_most_filled_fields`` fails;
* sort by key only: the same test fails;
* log the asked entity: ``test_a_name_that_resolves_nothing_is_never_logged``
  fails;
* give the hint no room limit: ``test_long_names_still_fit_the_tool_cut``
  fails.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

from typing import Any
from urllib.parse import urlencode

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit.test_crm_answer_first_r8 import member
from tests.unit.test_crm_questions_r8 import (  # noqa: F401
    call,
    fills,
    mirror,
    module_row,
    q_env,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

# Without the gate the suite ERRORS where no ladder URL is set (deploy.yml).
pytestmark = _DB_GATE

#: key, label, fill, visible. Ten visible filled fields, one hidden, one empty.
FIELDS_A: list[tuple[str, str, float, bool]] = [
    ("Zeta", "Zeta Amount", 0.99, True), ("Alpha", "Alpha", 0.98, True),
    ("Beta", "Beta", 0.9, True), ("Gamma", "Gamma", 0.8, True),
    ("Delta", "Delta", 0.7, True), ("Epsilon", "Epsilon", 0.6, True),
    ("Eta", "Eta", 0.5, True), ("Theta", "Theta", 0.4, True),
    ("Iota", "Iota", 0.3, True), ("Kappa", "Kappa", 0.2, True),
    ("Secret", "Secret Margin", 1.0, False), ("Empty", "Empty", 0.0, True),
]
FIELDS_B: list[tuple[str, str, float, bool]] = [("Other", "Org B Field", 0.5, True)]


class _Counts:
    def __init__(self) -> None:
        self.hashes: dict[str, dict[str, int]] = {}

    async def hincrby(self, name: str, field: str, amount: int = 1) -> int:
        fields = self.hashes.setdefault(name, {})
        fields[field] = fields.get(field, 0) + amount
        return fields[field]

    async def expire(self, name: str, seconds: int) -> bool:
        return True


@pytest.fixture
def sr(q_env, monkeypatch):
    from acb_common import get_settings, tenant_redis

    p = q_env
    for org, rows in ((p.org_a, FIELDS_A), (p.org_b, FIELDS_B)):
        mirror(p, org, [module_row("Invoices", custom=False, singular="Invoice")])
        with p.admin_engine.begin() as c:
            for position, (key, label, _fill, visible) in enumerate(rows):
                c.execute(text(
                    "INSERT INTO crm_field_defs (organization_id, entity, key, label, "
                    "type, source, provider_api_name, position, visible) VALUES "
                    "(CAST(:o AS uuid), 'module:Invoices', :k, :l, 'currency', 'zoho', :k, "
                    ":pos, :v)"),
                    {"o": org, "k": key, "l": label, "pos": position, "v": visible})
        fills(p, org, "Invoices", {k: f for k, _l, f, _v in rows})
    monkeypatch.setattr(get_settings(), "crm_module_find_orgs", "", raising=False)
    counts = _Counts()
    monkeypatch.setattr(tenant_redis, "get_tenant_redis",
                        lambda **_kw: tenant_redis.TenantRedis(counts))
    p.counts = counts
    return p


async def _message(p: Any, org: str, **query: Any) -> str:
    res = await call(p, member(org), "GET", "/crm/aggregate?" + urlencode(
        {"entity": "module:Invoices", **query}))
    assert res.status_code == 422, res.text
    detail = res.json()["detail"]
    assert detail["code"] == "unknown_field", detail
    return detail["message"]


async def test_an_unknown_field_names_the_most_filled_fields(sr, app_engine) -> None:
    message = await _message(sr, sr.org_a, measure="sum", field="Nope")
    shown = message.split("The most filled fields are: ")[1].split(". ")[0]
    order = ["Zeta", "Alpha", "Beta", "Gamma", "Delta", "Epsilon", "Eta", "Theta"]
    assert [part.split("'")[1] for part in shown.split(", ")] == order, shown
    assert "Secret" not in shown and "Empty" not in shown and "Iota" not in shown
    assert "'Zeta' (label 'Zeta Amount')" in shown
    assert "To filter, give field.<key>=<value>" in message
    assert ".starts" not in message
    # The hint comes before the long list of keys, which the tool may cut.
    assert message.index("The most filled") < message.index("Its fields are")


async def test_the_filter_words_show_only_where_they_work(
    sr, app_engine, monkeypatch,
) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "crm_module_find_orgs", sr.org_a, raising=False)
    message = await _message(sr, sr.org_a, measure="count", **{"field.Nope": "1"})
    for word in (".has", ".starts", ".not", ".in", ".empty"):
        assert word in message, message


async def test_org_b_reads_its_own_fields(sr, app_engine) -> None:
    message = await _message(sr, sr.org_b, measure="sum", field="Zeta Amount")
    assert "Org B Field" in message
    assert "Zeta Amount'" not in message.split("The most filled")[1]
    assert "Alpha" not in message


class _Lines:
    def __init__(self) -> None:
        self.entities: list[str] = []

    def info(self, event: str, **fields: Any) -> None:
        if event == "semantic.refusal":
            self.entities.append(fields["entity"])

    def warning(self, *_a: Any, **_k: Any) -> None:
        return None


async def test_a_name_that_resolves_nothing_is_never_logged(
    sr, app_engine, monkeypatch,
) -> None:
    from acb_common import tool_refusals

    lines = _Lines()
    monkeypatch.setattr(tool_refusals, "_log", lines)
    for path in ("entity=module:Acme_Secret_Merger&measure=bogus",
                 "entity=RaviKumar&measure=count",
                 "entity=module:Acme_Secret_Merger&measure=count"):
        res = await call(sr, member(sr.org_a), "GET", f"/crm/aggregate?{path}")
        assert res.status_code in (404, 422), res.text
    await _message(sr, sr.org_a, measure="count", **{"field.Nope": "1"})
    assert lines.entities == ["unknown", "unknown", "unknown", "module:Invoices"]


async def test_long_names_still_fit_the_tool_cut(sr, app_engine, monkeypatch) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "crm_module_find_orgs", sr.org_a, raising=False)
    with sr.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE crm_field_defs SET label = repeat('Total Amount Before Tax ', 3), "
            "key = key || repeat('_x', 20) WHERE organization_id = CAST(:o AS uuid)"),
            {"o": sr.org_a})
        c.execute(text(
            "UPDATE crm_field_fill SET key = key || repeat('_x', 20) "
            "WHERE organization_id = CAST(:o AS uuid)"), {"o": sr.org_a})
    message = await _message(sr, sr.org_a, measure="sum", field="Nope")
    read = message[:800]
    assert ".empty" in read, read
    assert "The most filled fields are: " in read, read
    assert "'Zeta" in read.split("The most filled fields are: ")[1], read
    assert ". " in read.split("The most filled fields are: ")[1], read


async def test_the_refusal_is_counted_once_with_no_value(sr, app_engine) -> None:
    await _message(sr, sr.org_a, measure="count", **{"field.Nope": "Ravi Kumar"})
    (name,) = [k for k in sr.counts.hashes if sr.org_a in k]
    assert sr.counts.hashes[name] == {"crm:unknown_field": 1}
    assert "Ravi" not in str(sr.counts.hashes)
    assert not [k for k in sr.counts.hashes if sr.org_b in k]
