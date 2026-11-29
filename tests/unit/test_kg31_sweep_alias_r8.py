"""KG-31 (task 4215), R8: a host alias that the real sweep writes never shows.

The Opus review of PR 3023 proved that a shape rule leaked: the KG-5 sweep
(``graph._sync_domain_aliases``) writes a mail host as an alias of a CRM
customer entity with no shape test, so a host that is not ASCII passed the old
``HOST_SHAPE`` rule. The list, the ``q`` match and ``resolve_alias`` all showed
it. This test runs the REAL sweep on a mail row from such a host, then proves
that the alias is stored, never listed, never matched by ``q`` and never
resolved. The rule is ``kb_entities.visibility.alias_shown``: every alias of a
``crm_companies`` entity hides.
"""
from __future__ import annotations

import uuid

from sqlalchemy import text

from tests.unit.test_h3_rls_promotion_rehearsal import _DB_GATE, app_engine, promoted  # noqa: F401
from tests.unit.test_kg_resolve_r8 import (  # noqa: F401
    TAG, _address, _aliases, _in_org, _mail, _principal, _sweep, kg, ns, seeded,
)

pytestmark = _DB_GATE

#: A host that is not ASCII: "пример-<tag>.рф".
HOST = "пример-" + TAG + ".рф"


async def test_a_sweep_host_alias_that_is_not_ascii_never_shows(kg, monkeypatch) -> None:
    from acb_common import get_settings
    from gateway.kb_entities import registry, resolver

    a, o = kg.seeded["a"], kg.org_a
    s = get_settings()
    monkeypatch.setattr(s, "crm_enabled", True, raising=False)
    monkeypatch.setattr(s, "crm_orgs", "*", raising=False)
    co, mail = str(uuid.uuid4()), str(uuid.uuid4())
    try:
        with kg.admin_engine.begin() as c:
            c.execute(text("INSERT INTO crm_companies (id, name, website, organization_id) "
                           "VALUES (CAST(:i AS uuid), 'Prim', :w, CAST(:o AS uuid))"),
                      {"i": co, "w": "https://" + HOST, "o": o})
            _mail(c, o, a["account"], mail, "info@" + HOST, [])
        await _sweep(kg, o)

        # The sweep stored it, so the rule below is what hides it.
        assert _aliases(kg, o).get(co) == [HOST]

        member = _principal(_address("crm"), o, "feature:crm", "admin:access:manage")
        rows, _ = await _in_org(kg, o, lambda db: registry.directory_rows(db, member, "customer"))
        mine = [r for r in rows if r["ref_id"] == co]
        assert mine, "the customer row itself still lists"
        assert all(r["aliases"] == [] for r in mine), "a sweep alias showed in the list"

        folded = resolver.fold(HOST)
        qrows, _ = await _in_org(kg, o, lambda db: registry.directory_rows(
            db, member, "customer", q=folded))
        # The SQL twin must drop the row itself: matches_query reads aliases that
        # _row_dict already emptied, so it alone cannot catch a broken twin.
        assert co not in [r["ref_id"] for r in qrows], "q matched a sweep alias"

        hits = await _in_org(kg, o, lambda db: resolver.resolve_alias(db, member, HOST, "customer"))
        assert co not in [h["ref_id"] for h in hits], "resolve_alias resolved a sweep alias"
    finally:
        with kg.admin_engine.begin() as c:
            c.execute(text("DELETE FROM email_messages WHERE id = CAST(:i AS uuid)"), {"i": mail})
            c.execute(text("DELETE FROM kb_entities WHERE ref_table = 'crm_companies' "
                           "AND ref_id = CAST(:i AS uuid)"), {"i": co})
            c.execute(text("DELETE FROM crm_companies WHERE id = CAST(:i AS uuid)"), {"i": co})
