"""WS-STU BRAIN-5g-1 (task 6882) — a Studio write copies a link to a CRM record.

Row: ``project-docs/specs/ai_studio_rows/BRAIN-5.md``, slice 5g-1. The hermetic part checks
the rule of the kinds. The rest runs the real event door, the real park, the real CRM reader,
the real answer and the real write on the scratch cluster, as a NOBYPASSRLS role with two
organizations. The fixtures are those of ``test_studio_workflow_write_values_r8.py``.

BRAIN-5g-3 (task 6884) adds the way from the graph of the workflow helper to the write.

``Claims`` is the source app of the owner of the workflow, and ``Pay`` is the target app.
"""
from __future__ import annotations

import asyncio
import json
import uuid
from types import SimpleNamespace
from typing import Any

import pytest
from acb_common import get_settings
from acb_common.studio_fields import CORE_CRM_TARGETS, FIELD_TYPES, parse_field_spec
from gateway.routes.studio import invoke
from gateway.routes.workflows import record_links, record_values, record_write
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit import test_studio_workflow_write_r8 as base
from tests.unit import test_studio_workflow_write_values_r8 as vals
from tests.unit import test_workflows_record_condition_r8 as cond
from tests.unit import test_workflows_record_loss_r8 as loss
from tests.unit import test_workflows_record_offer_r8 as helper
from tests.unit.test_studio_workflow_write_r8 import (  # noqa: F401
    _DB_GATE,
    OWNER_A,
    _decisions_of,
    _on_app_role,
    _one,
    _run,
    _runs_of,
    _scan,
    _sql,
    c,
    w,
    world,
)
from tests.unit.test_studio_workflow_write_values_r8 import (
    _app,
    _edit,
    _fire,
    _lost,
    _manifest,
    _record,
    _ref,
    _refused,
    _said,
    _step,
    _wf,
    _written,
    _yes,
)

#: The dedicated database of this file.
DB_SUFFIX = "studiowfl"
MISSING = str(uuid.UUID(int=7))


# ══ Hermetic: the rule of the kinds ═════════════════════════════════════════


def _field(to: str | None, *, kind: str = "relation", many: bool = False, **over: Any) -> Any:
    return parse_field_spec(
        {"key": "x", "type": kind, "many": many, **({"to": to} if to else {}), **over},
        objects=["task", "claim", "company"])


@pytest.mark.parametrize("to", CORE_CRM_TARGETS)
def test_each_crm_record_fits_its_own_kind_only(to: str) -> None:
    for other in CORE_CRM_TARGETS:
        assert record_links.fits(_field(to), _field(other)) is (to == other)
    assert record_links.fits(_field(to, many=True), _field(to, many=True))
    assert not record_links.fits(_field(to, many=True), _field(to))
    assert not record_links.fits(_field(to), _field(to, many=True))


def test_an_older_name_is_the_same_kind() -> None:
    old, new = _field("crm.account"), _field("crm.company")
    assert record_links.fits(old, new) and record_links.fits(new, old)
    assert not record_links.fits(old, _field("crm.contact"))


@pytest.mark.parametrize("field", [
    _field("task"), _field("claim"), _field("company"), _field("person"), _field("project"),
    _field("crm.product"), _field(None, kind="person"), _field(None, kind="file"),
    _field(None, kind="text"),
], ids=lambda f: f"{f.type}-{f.to}")
def test_each_other_link_never_copies(field: Any) -> None:
    """A bare ``task`` can be a list of the app or the core task. Neither copies."""
    assert record_links.link_kind(field) is None
    assert not record_links.fits(field, field)


def test_a_held_target_and_a_lines_relation_never_copy() -> None:
    held = SimpleNamespace(type="relation", to="crm.organization", many=False, lines=None)
    lines = SimpleNamespace(type="relation", to="crm.company", many=False, lines="claim")
    assert record_links.link_kind(held) is None and record_links.link_kind(lines) is None


def test_the_types_of_the_offer_name_no_link() -> None:
    """``COPIES`` stays plain, because two plain fields fit by type only. The editor reads
    ``links``, and the helper asks ``fits``."""
    assert set(FIELD_TYPES) >= record_links.LINKS
    assert not any(record_values.COPIES[t] for t in record_links.LINKS)
    assert not record_links.LINKS & set(record_values.offer()["types"])
    assert set(record_values.offer()["links"]["types"]) == record_links.LINKS


def test_a_ref_holds_the_plain_uuid_and_a_bad_id_opens_nothing() -> None:
    rid = str(uuid.uuid4())
    many = _field("crm.account", many=True)
    assert record_links.refs_of(many, [{"id": rid.upper()}, {"id": "x"}, {}]) == (
        f"company:{rid}", "company:", "company:")
    assert record_links.refs_of(_field("crm.deal"), {"id": rid.replace("-", "")}) == (f"deal:{rid}",)
    assert asyncio.run(record_links.open_links(["company:"], member="x@a.test", org=MISSING)) == {}
    assert record_links.LINKS_MAX <= invoke.CORE_NAMES_CHUNK


def test_one_closed_link_refuses_all_of_them() -> None:
    def found(asked: set[str], opened: set[str]) -> Any:
        return record_values.Found(
            data={}, fields={}, empty=frozenset(), app="", listing="",
            links={"a": ("company:1",), "b": ("company:2", "company:3")}, asked=asked,
            opened=dict.fromkeys(opened, record_links.Linked("N", "")))

    every = {"company:1", "company:2", "company:3"}
    assert found(every, every).refused_link() is None
    assert found(every, every - {"company:3"}).refused_link() == (record_values.LINK_CLOSED, "b")
    assert found(every - {"company:1"}, every).refused_link() == (record_values.LINK_CHANGED, "a")


def test_this_suite_is_in_the_list_of_the_r8_gate() -> None:
    assert "tests/unit/test_studio_workflow_write_links_r8.py" in r8_lists.must_run()


# ══ The apps and the CRM ════════════════════════════════════════════════════


def _links(*more: dict) -> list[dict]:
    kinds = [{"key": k, "type": "relation", "to": f"crm.{k}", "label": k.title()}
             for k in ("contact", "lead", "deal")]
    return [*kinds, {"key": "firms", "type": "relation", "to": "crm.company", "many": True,
                     "label": "Firms"},
            {"key": "job", "type": "relation", "to": "task", "label": "Job"},
            {"key": "place", "type": "relation", "to": "part", "label": "Place"},
            {"key": "who", "type": "person", "label": "Who"}, *more]


_PART = {"name": "part", "label": "Part", "fields": [
    {"key": "name", "type": "text", "label": "Name"}]}


@pytest.fixture
def k(c, monkeypatch):  # noqa: F811
    """The two apps, made one time. The CRM is on, and the owner may open it."""
    from tests.unit._crm_fakes import crm_switch_on

    crm_switch_on(monkeypatch, c.listed)
    # A merge keeps the loser in the recycle bin, so it needs that flag too.
    for flag in ("crm_merge_orgs", "crm_recycle_bin_orgs"):
        monkeypatch.setattr(get_settings(), flag, c.listed)
    monkeypatch.setattr(get_settings(), "package_host_orgs", c.listed)

    async def make() -> None:
        c.intake = {c.org_a: await _app(c.org_a, OWNER_A, _manifest("Claims", [
            {"name": "request", "label": "Claim", "fields": [
                {"key": "need", "type": "text", "label": "Need"},
                {"key": "customer", "type": "relation", "to": "crm.account", "label": "Customer"},
                {"key": "health", "type": "relation", "to": "crm.company", "label": "Health"},
                {"key": "door_pin", "type": "relation", "to": "crm.company", "label": "Pin"},
                *_links()]}, _PART,
            {"name": "task", "label": "Chore", "fields": [
                {"key": "name", "type": "text", "label": "Name"}]}], [
            {"id": "peek", "uses": "object:request.get"},
            {"id": "add", "uses": "object:request.create"}]))}
        c.desk = await _app(c.org_a, OWNER_A, _manifest("Pay", [
            {"name": "order", "label": "Payment", "fields": [
                {"key": "title", "type": "text", "label": "Title"},
                {"key": "company", "type": "relation", "to": "crm.company", "label": "Payer"},
                {"key": "must", "type": "text", "label": "Must"},
                {"key": "illness", "type": "relation", "to": "crm.company", "label": "Illness"},
                *_links()]}, _PART], [
            {"id": "add", "uses": "object:order.create"},
            {"id": "edit", "uses": "object:order.update"}]))
        c.slips = None

    if not hasattr(c, "desk"):
        _on_app_role(c, make)
        _seed_crm(c)
    with c.admin_engine.begin() as conn:
        conn.execute(text("UPDATE crm_settings SET access = 'everyone', access_groups = '{}'"))
        conn.execute(text("DELETE FROM crm_deals"))
        for table in ("crm_leads", "crm_contacts", "crm_companies"):
            conn.execute(text(f"DELETE FROM {table}"))
    _feature(c, "allow")
    return c


def _seed_crm(k: Any) -> None:
    from gateway.routes.crm import seed as crm_seed

    with k.admin_engine.begin() as conn:
        for org in (k.org_a, k.org_b):
            conn.execute(text("INSERT INTO crm_settings (organization_id, mode, access) VALUES "
                              "(CAST(:o AS uuid), 'native', 'everyone')"), {"o": org})
            for sql, rows in ((crm_seed._DEAL_SQL, crm_seed.DEAL_STATUSES),
                              (crm_seed._LEAD_SQL, crm_seed.LEAD_STATUSES)):
                for name, color, position, kind, is_default, *more in rows:
                    conn.execute(text(sql), {
                        "organization_id": org, "name": name, "color": color,
                        "position": position, "type": kind, "is_default": is_default,
                        **({"probability": more[0]} if more else {})})
        conn.execute(text(
            "INSERT INTO user_permission_override (user_id, permission, effect, reason, set_by, "
            "organization_id) SELECT id, 'feature:crm', 'allow', 'BRAIN-5g R8', 'seed', "
            "organization_id FROM app_user"))
    # A publish takes a level only with its own switch, so the store gets it here.
    for key in ("health", "illness"):
        _sql(k, "UPDATE studio_object_fields SET spec = spec || "
                "'{\"sensitivity\": \"restricted\"}' WHERE key = :k", k=key)


def _feature(k: Any, effect: str) -> None:
    _sql(k, "UPDATE user_permission_override SET effect = :f WHERE permission = 'feature:crm'",
         f=effect)


def _company(k: Any, name: str = "Zebra Works", industry: str | None = "Pumps",
             org: str = "") -> str:
    with k.admin_engine.begin() as conn:
        return str(conn.execute(text(
            "INSERT INTO crm_companies (organization_id, name, industry) VALUES "
            "(CAST(:o AS uuid), :n, :i) RETURNING id"),
            {"o": org or k.org_a, "n": name, "i": industry}).scalar_one())


def _gone(k: Any, rid: str) -> None:
    """The end of a delete."""
    _sql(k, "DELETE FROM crm_companies WHERE id = CAST(:r AS uuid)", r=rid)


def _merge(k: Any, winner: str, loser: str) -> None:
    """The real merge of the CRM: the *loser* goes into the *winner*."""
    from acb_auth import UserContext, UserRole, build_access
    from acb_common.db import bind_tenant, release_tenant
    from gateway.routes.crm import merge

    admin = UserContext(email=OWNER_A, role=UserRole.EMPLOYEE, organization_id=k.org_a,
                        access=build_access(["feature:crm", "admin:access:manage"]))

    async def body() -> None:
        token = bind_tenant(k.org_a)
        try:
            seen = (await merge.compare_records(
                "organizations", keep=winner, other=loser, user=admin)).seen
            await merge.merge_records(
                "organizations", winner, merge.MergeIn(other=loser, seen=seen), user=admin)
        finally:
            release_tenant(token)

    _on_app_role(k, body)
    assert _one(k, "SELECT count(*) AS n FROM crm_companies").n == 1


def _id(rid: str) -> dict:
    return {"id": rid}


def _go(k: Any, data: dict, record: dict, **over: Any) -> SimpleNamespace:
    return vals._go(k, _step(k, {"title": "Paid", **data}, **over), record)


_PAY = {"company": _ref("customer")}


def _crm_reads(monkeypatch) -> list[list[str]]:
    """Each set of links that the CRM reader gets, with the real answer."""
    asked: list[list[str]] = []
    real = record_links._open

    async def spy(refs: list[str], member: str, org: str) -> Any:
        asked.append(refs)
        return await real(refs, member, org)

    monkeypatch.setattr(record_links, "_open", spy)
    return asked


@_DB_GATE
class TestTheLinksOfTheRecordOnARealDatabase:
    # ── The card and the write ──────────────────────────────────────────

    def test_the_card_names_the_customer_and_the_yes_writes_exactly_that_one(self, k):
        """Acceptance 1 and 2: ``crm.account`` copies to ``crm.company``."""
        rid = _company(k)
        got = _go(k, _PAY, {"customer": _id(rid)})
        assert got.status == "paused", got.error
        said = _said(k, got)
        assert ("- `Payer`: `Zebra Works` (`Company · Pumps`), from `Customer` of `Claims`"
                in said.split("\n")), said
        assert rid not in said and rid[:8] not in said
        assert _yes(k, got).status == "succeeded", _run(k, got.run).error
        assert _written(k) == [{"title": "Paid", "company": _id(rid)}]

    def test_the_graph_of_the_helper_saves_publishes_and_writes_the_same_customer(
            self, k, monkeypatch):
        """BRAIN-5g-3. The words of the owner, the real save, the real publish, the card and
        the payment. Only the model is a fake.

        Mutation: drop ``link_kind`` from ``record_offer._open_fields``."""
        from acb_common.db import bind_tenant, release_tenant
        from gateway.routes.workflows import crud, publish
        from gateway.routes.workflows.engine.graph import compile_graph

        app = k.intake[k.org_a]
        wid = base._flow(k, serialized=compile_graph(helper._START), source=app[0], obj="request")
        helper._draft(k, wid, helper._START)
        data = {"title": _ref("need"), **_PAY}
        out, prompts = helper._ask(k, monkeypatch, wid, helper._pair(k, data=data))
        assert len(prompts) == 1 and out["problems"] == [] and out["issues"] == []
        said = prompts[0][2]["content"]
        assert '"key": "customer", "type": "relation", "kind": "crm.company"' in said
        assert "crm.account" not in said
        for hidden in ("illness", "health", "door_pin"):
            assert f'"key": "{hidden}"' not in said, hidden

        async def body() -> None:
            token = bind_tenant(k.org_a)
            try:
                user = helper._as(k, OWNER_A, k.org_a)
                await crud.update_workflow(
                    wid, crud.WorkflowUpdate(graph=out["graph"]), user=user)
                await publish.publish_workflow(wid, user=user)
            finally:
                release_tenant(token)

        _on_app_role(k, body)
        stored = _one(k, "SELECT graph FROM workflows WHERE id = CAST(:i AS uuid)", i=wid).graph
        assert stored == out["graph"]
        assert next(n for n in stored["nodes"] if n["id"] == "write")["data"]["config"] == {
            "package_id": k.desk[0], "action": "add", "data": data,
            "source": {"package_id": app[0], "object": "request"}}
        rid, other = _company(k), _company(k, "Zebra Works", "Paper")
        rec = _record(k, app, "request", {"need": "Claim 7", "customer": _id(rid)})
        _fire(k, app, "request", rec)
        [run] = _runs_of(k, wid)
        assert run.status == "paused", run.error
        [card] = _decisions_of(k, run.id)
        got = SimpleNamespace(card=card, run=run.id)
        text_of = _said(k, got)
        assert "`Zebra Works` (`Company · Pumps`)" in text_of
        assert rid not in text_of and other not in text_of
        assert _yes(k, got).status == "succeeded", _run(k, run.id).error
        assert _written(k) == [{"title": "Claim 7", "company": _id(rid)}]

    def test_each_kind_and_many_links_are_named_in_order(self, k):
        with k.admin_engine.begin() as conn:
            def one(sql: str) -> str:
                return str(conn.execute(text(sql + " RETURNING id"), {"o": k.org_a}).scalar_one())

            contact = one("INSERT INTO crm_contacts (organization_id, first_name, last_name, email) "
                          "VALUES (CAST(:o AS uuid), 'Dana', 'Rao', 'dana@zebra.test')")
            lead, deal = (one(
                f"INSERT INTO crm_{t}s (organization_id, {col}, status_id) VALUES "
                f"(CAST(:o AS uuid), '{name}', (SELECT id FROM crm_{t}_statuses WHERE "
                "organization_id = CAST(:o AS uuid) AND is_default LIMIT 1))")
                for t, col, name in (("lead", "lead_name", "Nut lead"), ("deal", "name", "Nut deal")))
        firms = [_id(_company(k, n)) for n in ("Yak Works", "Xerus Works")]
        record = {"contact": _id(contact), "lead": _id(lead), "deal": _id(deal), "firms": firms}
        got = _go(k, {key: _ref(key) for key in record}, record)
        assert got.status == "paused", got.error
        said = _said(k, got)
        for line in ("- `Contact`: `Dana Rao` (`Contact · dana@zebra.test`), from `Contact` of `Claims`",
                     "- `Lead`: `Nut lead` (`Lead`), from `Lead` of `Claims`",
                     "- `Deal`: `Nut deal` (`Deal`), from `Deal` of `Claims`",
                     "- `Firms`: `Yak Works` (`Company · Pumps`), `Xerus Works` (`Company · Pumps`), "
                     "from `Firms` of `Claims`"):
            assert line in said.split("\n"), said
        assert _yes(k, got).status == "succeeded"
        assert _written(k) == [{"title": "Paid", **record}]

    def test_two_customers_with_one_name_show_a_hint_each(self, k):
        """Acceptance 4."""
        first, second = _company(k), _company(k, industry="Glass")
        got = _go(k, {"firms": _ref("firms")}, {"firms": [_id(second), _id(first)]})
        assert ("`Zebra Works` (`Company · Glass`), `Zebra Works` (`Company · Pumps`)"
                in _said(k, got))
        assert _yes(k, got).status == "succeeded"
        assert _written(k)[0]["firms"] == [_id(second), _id(first)]

    def test_an_update_copies_a_link_and_an_empty_link_clears_nothing(self, k):
        old, new = _company(k, "Old firm"), _company(k)
        rec = _record(k, k.desk, "order", {"title": "Old", "company": _id(old), "must": "Keep"})
        step = {"action": "edit", "record_id": rec}
        got = _go(k, _PAY, {"customer": _id(new)}, **step)
        assert _yes(k, got).status == "succeeded"
        assert _written(k) == [{"title": "Paid", "company": _id(new), "must": "Keep"}]
        empty = _go(k, _PAY, {"need": "x"}, **step)
        assert "- `Payer`: (empty, not set), from `Customer` of `Claims`" in _said(k, empty)
        assert _yes(k, empty).status == "succeeded"
        assert _written(k)[0]["company"] == _id(new)

    def test_a_fixed_link_beside_a_copied_one_keeps_its_warning(self, k):
        """5b does not change: only a copied link gets a name."""
        got = _go(k, {**_PAY, "firms": [_id(_company(k, "Fixed firm"))]},
                  {"customer": _id(_company(k))})
        said = _said(k, got)
        assert "`Firms`: a record outside this app" in said and "Fixed firm" not in said

    # ── Which customer the owner may open ───────────────────────────────

    @pytest.mark.parametrize("why", ["missing", "other_org", "no_uuid", "no_feature", "rule",
                                     "switch"])
    def test_a_customer_that_the_owner_may_not_open_gets_one_text_and_no_card(
            self, k, monkeypatch, why):
        """Acceptance 5, and a customer of organization B never opens for A."""
        rid = {"missing": MISSING, "no_uuid": "shop:1",
               "other_org": _company(k, "Secret of B", org=k.org_b)}.get(why) or _company(k)
        if why == "no_feature":
            _feature(k, "deny")
        if why == "rule":
            _sql(k, "UPDATE crm_settings SET access = 'groups'")
        if why == "switch":
            monkeypatch.setattr(get_settings(), "crm_orgs", k.org_b)
        got = _go(k, _PAY, {"customer": _id(rid)})
        _refused(k, got, record_values.LINK_CLOSED, "company")

    def test_one_closed_link_of_three_writes_nothing(self, k):
        """Acceptance 7, at the card and at the write."""
        ids = [_company(k, f"Firm {i}") for i in range(3)]
        links = {"firms": [_id(i) for i in ids]}
        late = _go(k, {"firms": _ref("firms")}, links)
        assert late.status == "paused", late.error
        _gone(k, ids[1])
        _refused(k, _go(k, {"firms": _ref("firms")}, links), record_values.LINK_CLOSED, "firms")
        _lost(k, late, record_values.LINK_CLOSED)

    def test_a_hundred_links_pass_and_one_more_gets_no_card(self, k, monkeypatch):
        """Acceptance 7. The cap counts all the links of the step."""
        rid = _company(k, "Z", None)
        asked = _crm_reads(monkeypatch)
        step = {**_PAY, "firms": _ref("firms")}
        firms = [_id(_company(k, "Z", None)) for _ in range(99)]
        full = _go(k, step, {"customer": _id(rid), "firms": firms})
        assert full.status == "paused", full.error
        assert _said(k, full).count("`Z` (`Company`)") == 100
        del asked[:]
        _refused(k, _go(k, step, {"customer": _id(rid), "firms": [*firms, _id(rid)]}),
                 record_values.TOO_MANY_LINKS, "company")
        assert asked == []

    @pytest.mark.parametrize("name", ["", "  ", "00000000-0000-4000-8000-00000000abcd"])
    def test_a_customer_with_no_name_to_show_gets_no_card(self, k, name):
        got = _go(k, _PAY, {"customer": _id(_company(k, name))})
        _refused(k, got, record_values.LINK_NO_NAME, "company")

    # ── The kinds and the fields that stay closed ───────────────────────

    @pytest.mark.parametrize(("target", "source"), [
        ("company", "contact"), ("contact", "customer"), ("company", "firms"),
        ("firms", "customer"), ("job", "job"), ("place", "place"),
        ("who", "who"), ("title", "customer"), ("company", "need")])
    def test_another_kind_of_link_gets_no_card_and_reads_no_crm(self, k, monkeypatch, target, source):
        """Acceptance 2 and 3. ``job`` is the core task in one app, and a list of the
        other one. ``place`` is a list with the same name in each app."""
        asked = _crm_reads(monkeypatch)
        value: Any = _id(_company(k))
        value = {"firms": [value], "who": OWNER_A, "need": "x"}.get(source, value)
        got = _go(k, {target: _ref(source)}, {source: value})
        _refused(k, got, record_values.OTHER_TYPE, target)
        assert asked == []

    @pytest.mark.parametrize("source", ["health", "door_pin"])
    @pytest.mark.parametrize("filled", [True, False])
    def test_a_closed_source_field_is_refused_before_the_crm(self, k, monkeypatch, source, filled):
        asked = _crm_reads(monkeypatch)
        got = _go(k, {"company": _ref(source)}, {source: _id(_company(k))} if filled else {})
        _refused(k, got, record_values.SOURCE_FIELD, source)
        assert asked == []

    def test_a_closed_target_field_is_refused_before_the_crm(self, k, monkeypatch):
        asked = _crm_reads(monkeypatch)
        got = _go(k, {"illness": _ref("customer")}, {"customer": _id(_company(k))})
        _refused(k, got, record_write.CANNOT_SHOW, "illness")
        assert asked == []

    # ── Between the card and the write ──────────────────────────────────

    @pytest.mark.parametrize("why", ["deleted", "no_feature", "rule"])
    def test_a_customer_that_closes_after_the_card_writes_nothing(self, k, why):
        """Acceptance 6."""
        rid = _company(k)
        got = _go(k, _PAY, {"customer": _id(rid)})
        assert got.status == "paused", got.error
        if why == "deleted":
            _gone(k, rid)
        if why == "no_feature":
            _feature(k, "deny")
        if why == "rule":
            _sql(k, "UPDATE crm_settings SET access = 'groups'")
        _lost(k, got, record_values.LINK_CLOSED)

    @pytest.mark.parametrize("when", ["before_the_card", "after_the_card"])
    def test_a_real_merge_closes_the_loser_and_keeps_the_winner(self, k, when):
        """Acceptance 6, through the merge of the CRM."""
        loser, winner = _company(k), _company(k, "Quagga Works")
        if when == "after_the_card":
            lost, kept = (_go(k, _PAY, {"customer": _id(rid)}) for rid in (loser, winner))
            assert (lost.status, kept.status) == ("paused", "paused")
            _merge(k, winner, loser)
            _lost(k, lost, record_values.LINK_CLOSED)
        else:
            _merge(k, winner, loser)
            _refused(k, _go(k, _PAY, {"customer": _id(loser)}), record_values.LINK_CLOSED,
                     "company")
            kept = _go(k, _PAY, {"customer": _id(winner)})
        assert "`Quagga Works`" in _said(k, kept)
        assert _yes(k, kept).status == "succeeded"
        assert _written(k) == [{"title": "Paid", "company": _id(winner)}]

    def test_a_new_name_of_the_same_customer_is_written(self, k):
        rid = _company(k)
        got = _go(k, _PAY, {"customer": _id(rid)})
        _sql(k, "UPDATE crm_companies SET name = 'Quagga Works' WHERE id = CAST(:r AS uuid)", r=rid)
        assert _yes(k, got).status == "succeeded"
        assert _written(k)[0]["company"] == _id(rid)

    @pytest.mark.parametrize("other", ["open", "closed"])
    def test_another_customer_after_the_card_says_that_a_value_changed(self, k, other):
        got = _go(k, _PAY, {"customer": _id(_company(k))})
        rid = _company(k, "Second") if other == "open" else MISSING
        _edit(k, k.intake[k.org_a], "request", got.rec, {"customer": _id(rid)})
        _lost(k, got, invoke.WORKFLOW_VALUES_CHANGED)

    def _after_the_open(self, monkeypatch, act: Any) -> None:
        """Run *act* one time, directly after the CRM reader and before the session."""
        real, left = record_links.open_links, [act]

        async def late(*a: Any, **kw: Any) -> Any:
            answer = await real(*a, **kw)
            if left:
                await asyncio.to_thread(left.pop())
            return answer

        monkeypatch.setattr(record_links, "open_links", late)

    def _set(self, k: Any, rec: str, rid: str) -> None:
        _sql(k, "UPDATE studio_records SET data = data || CAST(:d AS jsonb) "
                "WHERE id = CAST(:r AS uuid)", d=json.dumps({"customer": _id(rid)}), r=rec)

    def test_a_link_that_prepare_did_not_open_gets_no_card(self, k, monkeypatch):
        first, second = _company(k), _company(k, "Second")
        rec = _record(k, k.intake[k.org_a], "request", {"customer": _id(first)})
        wid = _wf(k, _step(k, {"title": "Paid", **_PAY}))
        self._after_the_open(monkeypatch, lambda: self._set(k, rec, second))
        _fire(k, k.intake[k.org_a], "request", rec)
        [run] = _runs_of(k, wid)
        assert run.error == record_write.words(record_values.LINK_CHANGED, "company")
        assert _decisions_of(k, run.id) == [] and _written(k) == []

    @pytest.mark.parametrize("back", [False, True])
    def test_a_link_that_changes_after_prepare_writes_nothing(self, k, monkeypatch, back):
        """*back*: ``prepare`` sees the second customer, and the write the first one."""
        first, second = _company(k), _company(k, "Second")
        got = _go(k, _PAY, {"customer": _id(first)})
        if back:
            self._set(k, got.rec, second)
        self._after_the_open(monkeypatch, lambda: self._set(k, got.rec, first if back else second))
        _lost(k, got, record_values.LINK_CHANGED if back
                      else invoke.WORKFLOW_VALUES_CHANGED)

    # ── The sessions, the faults and the other steps ────────────────────

    def test_the_crm_reader_runs_while_no_session_is_open(self, k, monkeypatch):
        """Acceptance 8, at the card and at the write."""
        from acb_common.db import get_engine
        from gateway.routes.crm import records

        held: list[int] = []
        real, reader = record_links._open, records.open_records

        async def at_the_open(*a: Any) -> Any:
            held.append(get_engine().pool.checkedout())
            return await real(*a)

        async def at_the_read(*a: Any) -> Any:
            held.append(get_engine().pool.checkedout())
            return await reader(*a)

        monkeypatch.setattr(record_links, "_open", at_the_open)
        monkeypatch.setattr(records, "open_records", at_the_read)
        got = _go(k, _PAY, {"customer": _id(_company(k))})
        assert got.status == "paused" and held == [0, 0]
        assert _yes(k, got).status == "succeeded" and held == [0] * 4

    def test_a_step_with_no_link_asks_no_crm(self, k, monkeypatch):
        """Acceptance 10."""
        asked = _crm_reads(monkeypatch)
        got = vals._go(k, _step(k, {"title": _ref("need")}),
                       {"need": "Bolts", "customer": _id(_company(k))})
        assert _yes(k, got).status == "succeeded"
        assert _written(k) == [{"title": "Bolts"}] and asked == []

    def test_with_the_flag_off_nothing_here_runs(self, k, monkeypatch):
        """The org is off the flag: the broker gets the gate, as before 5b."""
        called: list[str] = []
        for name in ("prepare", "_read"):
            async def no(*_a: Any, _n: str = name) -> None:
                called.append(_n)
            monkeypatch.setattr(record_values.RecordValues, name, no)
        got_wf = _wf(k, _step(k, {"title": "Paid", **_PAY}))
        monkeypatch.setattr(get_settings(), "workflow_studio_write_orgs", k.org_b)
        rec = _record(k, k.intake[k.org_a], "request", {"customer": _id(_company(k))})
        _fire(k, k.intake[k.org_a], "request", rec)
        assert len(_runs_of(k, got_wf)) == 1 and called == [] and _written(k) == []

    @pytest.mark.parametrize("at", ["card", "write"])
    @pytest.mark.parametrize("fault", ["error", "slow", "access", "access_db"])
    def test_a_fault_of_the_crm_is_a_fault_and_names_nothing(
            self, k, monkeypatch, at, fault, capfd, caplog):
        """A fault never reads as "gone". The run is ``failed`` and holds no id."""
        from acb_auth import access
        from gateway.routes.crm import records

        rid = _company(k)
        got = _go(k, _PAY, {"customer": _id(rid)}) if at == "write" else None

        async def broken(*_a: Any, **_k: Any) -> Any:
            if fault == "slow":
                await asyncio.sleep(3)
                return []  # too late, so it must not read as "gone"
            raise RuntimeError(f"bad row: {rid} Zebra Works")

        monkeypatch.setattr(record_links, "OPEN_BUDGET_S", 0.5)
        if fault.startswith("access"):
            real = record_links._open

            async def at_the_open(*a: Any) -> Any:
                with monkeypatch.context() as m:
                    if fault == "access_db":
                        # The real reader of the rights meets a database error. Without
                        # ``strict`` it says "no access", and the run would say "gone".
                        m.setattr(access, "_ACCESS_IN_ORG_SQL",
                                  "SELECT 1 / 0 FROM app_user WHERE :email <> :org")
                    else:
                        m.setattr(access, "resolve_access_in_org", broken)
                    return await real(*a)

            monkeypatch.setattr(record_links, "_open", at_the_open)
        else:
            monkeypatch.setattr(records, "open_records", broken)
        capfd.readouterr()
        caplog.clear()
        if got is None:
            got = _go(k, _PAY, {"customer": _id(rid)})
            assert got.card is None
            code = record_write.CARD_FAILED
        else:
            _yes(k, got)
            code = record_write.WRITE_FAILED
        run = _run(k, got.run)
        assert run.status == "failed" and _written(k) == []
        assert run.error.removeprefix("node 'write' failed: ") == record_write.words(code)
        said = "".join(capfd.readouterr()) + caplog.text
        assert rid not in said and "Zebra" not in said

    def test_an_owner_who_is_not_active_opens_nothing(self, k, monkeypatch):
        rid = _company(k)
        refs = [f"company:{rid}"]

        async def read(org: str) -> dict:
            return await record_links.open_links(refs, member=OWNER_A, org=org)

        assert list(_on_app_role(k, lambda: read(k.org_a))) == refs
        assert _on_app_role(k, lambda: read(k.org_b)) == {}
        status = "UPDATE app_user SET status = '{}' WHERE email = :e"
        _sql(k, status.format("suspended"), e=OWNER_A)
        # The CRM is not even asked.
        monkeypatch.setattr(invoke, "_core_source", None)
        try:
            assert _on_app_role(k, lambda: read(k.org_a)) == {}
        finally:
            _sql(k, status.format("active"), e=OWNER_A)

    # ── No id and no name outside the card ──────────────────────────────

    def test_the_name_is_in_the_card_only_and_the_id_is_in_the_two_records(
            self, k, capfd, caplog):
        """Acceptance 9."""
        marker = f"zq{uuid.uuid4().hex[:10]}"
        rid = _company(k, marker)
        holds = vals.TestTheValuesOfTheRecordOnARealDatabase._holds
        rec = _record(k, k.intake[k.org_a], "request", {"customer": _id(rid)})
        wid = _wf(k, _step(k, {"title": "Paid", **_PAY}))
        names, ids = holds(self, k, marker), holds(self, k, rid)
        capfd.readouterr()
        caplog.clear()
        _fire(k, k.intake[k.org_a], "request", rec)
        [run] = _runs_of(k, wid)
        [made] = _decisions_of(k, run.id)
        # The card is a task, so the change log keeps it in a private row (D288), and no more.
        assert vals._logged(k, marker) == [("task", str(made.subject_id), True, OWNER_A)]
        assert marker not in made.question and marker not in json.dumps(made.payload, default=str)
        assert holds(self, k, marker) == {**names, "pm_tasks": 1, "pm_change_log": 1}
        assert holds(self, k, rid) == ids
        assert _yes(k, SimpleNamespace(card=made, run=run.id)).status == "succeeded"
        assert holds(self, k, marker) == {**names, "pm_tasks": 1, "pm_change_log": 1}
        after = holds(self, k, rid)
        assert set(after) == set(ids) and all(t.startswith(("crm_", "studio_")) for t in after), after
        said = "".join(capfd.readouterr()) + caplog.text + json.dumps(
            [payload for _t, payload in k.events], default=str)
        assert marker not in said and rid not in said

    def test_a_customer_that_closes_before_the_card_gives_the_owner_one_task(
            self, k, monkeypatch, capfd, caplog):
        """BRAIN-5f-3a and 5g-1 together. The record met the condition, and its customer is
        closed. So the match ends with no card, and one task tells the owner, with no id and
        no name of the customer."""
        from gateway.routes.workflows import record_condition, record_loss

        monkeypatch.setattr(record_condition, "BUDGET_S", 20.0)
        monkeypatch.setattr(record_loss, "SCAN_EVERY_S", 0.0)
        monkeypatch.setattr(record_loss, "_next", {})
        app, marker = k.intake[k.org_a], f"zq{uuid.uuid4().hex[:10]}"
        # The customer is real, and another organization holds it.
        rid = _company(k, marker, org=k.org_b)
        wid = _wf(k, _step(k, {"title": "Paid", **_PAY}))
        _sql(k, "UPDATE workflow_triggers SET config = CAST(:c AS jsonb) "
                "WHERE workflow_id = CAST(:wid AS uuid)",
             c=json.dumps(cond._config(app, "Approved", "need")), wid=wid)
        rec = cond._write(k, app, "request", {"need": "Open", "customer": _id(rid)})[1]
        wrote = cond._write(k, app, "request", {"need": "Approved"}, rec)
        capfd.readouterr()
        caplog.clear()
        cond._emit(k, app, "request", wrote, changed=("need",))
        [run] = loss._rows(k, wid)
        assert (run.status, run.error) == (
            "cancelled", record_write.words(record_values.LINK_CLOSED, "company"))
        assert run.trigger_payload[record_loss.WHY] == record_loss.CARD
        assert _decisions_of(k, str(run.id)) == [] and _written(k) == []
        assert loss._told(k) == 1 and loss._told(k) == 0
        [task] = loss._tasks(k)
        assert f"- {record_loss.SAID[record_loss.CARD]}: 1" in task.description
        assert _one(k, "SELECT count(*) AS n FROM pm_tasks WHERE source = 'automation' "
                       "AND created_at >= (SELECT started_at FROM workflow_runs "
                       "WHERE id = CAST(:r AS uuid))", r=run.id).n == 1
        said = "".join(capfd.readouterr()) + caplog.text + json.dumps(
            [dict(run._mapping), dict(task._mapping), k.events], default=str)
        assert marker not in said and rid not in said

    def test_a_refusal_names_no_customer(self, k):
        before = base._audit(k)  # The set-up of the module writes rows of its own.
        got = _go(k, _PAY, {"customer": _id(MISSING)})
        row = _one(k, "SELECT row_to_json(r)::text AS said FROM workflow_runs r "
                      "WHERE id = CAST(:r AS uuid)", r=got.run)
        assert MISSING not in row.said
        assert _scan(k) == 0
        assert base._audit(k) == before

