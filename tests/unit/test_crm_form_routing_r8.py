"""R8 — where the answers of a form go (CRM-FORMS WF-2a and WF-2b, tasks 5894 and 5895).

Spec: ``project-docs/specs/crm_conversational.md`` CRM-M10, "WF-2a and WF-2b
build notes". Code: ``gateway/routes/crm/form_routing.py``, ``forms.py``,
``public_form.py`` and ``form_test.py``. Migration 680 (found by CONTENT).

What this proves against a REAL Postgres, as the NON-privileged role of the
phase-4 rehearsal (no superuser, no BYPASSRLS), through the real door routes,
the real ``/crm`` router and the real worker, with two orgs:

1. WF-2b: one form with three rules puts three answers in three pipelines, for
   a deal form and for a lead form. "Anything else" takes a choice with no
   rule, an empty answer, a forged choice and the answer to a removed question.
   No other key of the body, no query and no source tag picks a place.
2. A rule that names a pipeline of org B is refused on a save. A row that
   names one anyway sends the answer to "Anything else", and org B gets no row.
3. A pipeline or a stage that is gone or closed sends the answer to "Anything
   else" as ``needs_fix``. When that is gone too, the fallback of before holds.
4. The owner of a rule, and the one cursor of the form.
5. The save checks: the question, the choices, the kind of the pipeline, the
   stage, the owner and the number of rules.
6. WF-2a: a live form with answers moves from A to B. The token stays, the old
   record stays in A, and the next answer goes to B. Also from a lead to a deal.
7. The rules of a move: a rep, a closed form, a mapping that does not fit.
8. The race: a post that waits for the lock of a move goes to the new place
   whole. Posts and a move at once lose no answer.
9. A person who is known already stays where they are.
10. A post that waits for a retry finishes in the new place.
11. The test of a member says where the answer lands, and keeps nothing.

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_crm_form_routing import migration
from tests.unit.test_crm_forms_audit_r8 import _rows as _history
from tests.unit.test_crm_forms_r8 import (
    _admin,
    _admin_email,
    _app_dsn,
    _call,
    _code,
    _exec,
    _q,
    _rep,
    _rep_email,
)
from tests.unit.test_crm_public_form_deal import _body as _deal_body
from tests.unit.test_crm_public_form_deal import _fields as _deal_fields
from tests.unit.test_crm_public_form_deal import _form as _deal_form
from tests.unit.test_crm_public_form_deal import deal_ns  # noqa: F401 — a fixture
from tests.unit.test_crm_public_form_r8 import (  # noqa: F401 — fixtures
    _app,
    _door,
    _fields,
    _form,
    _member,
    _post_body,
    _set_status,
    _submit,
    _writes,
    ns,
)
from tests.unit.test_crm_public_form_retry_r8 import (  # noqa: F401 — fixtures
    _break,
    _failed_post,
    _mend,
    _pin_t0,
    _run,
    rq,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401 — fixtures
    _DB_GATE,
    app_engine,
    promoted,
)

NEED = {"key": "need", "label": "What do you need?", "type": "select",
        "options": ["A printer", "Print jobs", "Spare parts", "Other"]}


# ── Helpers ─────────────────────────────────────────────────────────────────


def _deal_pipe(p: Any, org: str, name: str, stage: str = "First") -> tuple[str, str]:
    """A deal pipeline of *org* with one open stage: ``(pipeline id, stage id)``."""
    pipe = str(_exec(p, "INSERT INTO crm_pipelines (organization_id, name, kind, position) "
                        "VALUES (CAST(:o AS uuid), :n, 'deal', 9) RETURNING id", o=org, n=name).scalar())
    made = str(_exec(p, "INSERT INTO crm_deal_statuses (organization_id, name, position, type, "
                        "probability) VALUES (CAST(:o AS uuid), :n, 0, 'open', 10) RETURNING id",
                     o=org, n=f"{stage} {uuid.uuid4().hex[:6]}").scalar())
    _exec(p, "INSERT INTO crm_pipeline_stages (organization_id, pipeline_id, status_id, position) "
             "VALUES (CAST(:o AS uuid), CAST(:pl AS uuid), CAST(:s AS uuid), 0)", o=org, pl=pipe, s=made)
    return pipe, made


def _lead_pipe(p: Any, org: str, name: str) -> str:
    """A lead pipeline of *org* whose one stage is the status "New"."""
    pipe = str(_exec(p, "INSERT INTO crm_pipelines (organization_id, name, kind, position) "
                        "VALUES (CAST(:o AS uuid), :n, 'lead', 9) RETURNING id", o=org, n=name).scalar())
    _exec(p, "INSERT INTO crm_lead_pipeline_stages (organization_id, pipeline_id, status_id, "
             "position) SELECT CAST(:o AS uuid), CAST(:pl AS uuid), id, 0 FROM crm_lead_statuses "
             "WHERE organization_id = CAST(:o AS uuid) AND name = 'New'", o=org, pl=pipe)
    return pipe


def _rule(choice: str, pipeline: str, stage: str | None = None,
          owner: str | None = None) -> dict[str, Any]:
    return {"choice": choice, "pipeline_id": pipeline, "stage_id": stage,
            "owner_rule": {"kind": "member", "email": owner} if owner else None}


def _routing(*rules: dict[str, Any], key: str = "need") -> dict[str, Any]:
    return {"field_key": key, "rules": list(rules)}


def _person(name: str, **answers: Any) -> dict[str, Any]:
    return {"first_name": name, "email": f"{name.lower()}@route.test", **answers}


def _places(p: Any, form: dict[str, Any]) -> list[tuple[str, str | None, str]]:
    """``(outcome, pipeline id, kind)`` of each answer of a form, oldest first."""
    return [(r.outcome, str(r.pipeline) if r.pipeline else None, r.record_kind) for r in _q(
        p, "SELECT s.outcome, s.record_kind, COALESCE(l.pipeline_id, d.pipeline_id) AS pipeline "
           "FROM crm_form_submissions s LEFT JOIN crm_leads l ON l.id = s.record_id "
           "LEFT JOIN crm_deals d ON d.id = s.record_id "
           "WHERE s.form_id = CAST(:f AS uuid) ORDER BY s.created_at, s.id", f=form["id"])]


def _record(p: Any, form: dict[str, Any]) -> Any:
    """The lead or deal of the newest answer of a form."""
    row = _q(p, "SELECT record_kind, record_id FROM crm_form_submissions "
                "WHERE form_id = CAST(:f AS uuid) ORDER BY created_at DESC, id DESC LIMIT 1",
             f=form["id"])[0]
    table = {"lead": "crm_leads", "deal": "crm_deals"}[row.record_kind]
    return _q(p, f"SELECT * FROM {table} WHERE id = CAST(:r AS uuid)", r=str(row.record_id))[0]


def _task_body(p: Any, record: Any) -> str:
    return _q(p, "SELECT body FROM crm_activities WHERE type = 'task' AND (lead_id = CAST(:r AS uuid) "
                 "OR deal_id = CAST(:r AS uuid))", r=str(record.id))[0].body


async def _send(p: Any, form: dict[str, Any], answers: dict[str, Any], **over: Any) -> None:
    res = await _submit(p, form, answers, **over)
    assert res.status_code == 200, res.text


async def _patch(p: Any, form: dict[str, Any], user: Any = None, **change: Any) -> Any:
    version = _q(p, "SELECT version FROM crm_forms WHERE id = CAST(:f AS uuid)", f=form["id"])[0].version
    return await _call(p, user or _admin(p.org_a), "PATCH", f"/forms/{form['id']}",
                       {"version": version, **change})


async def _posts(p: Any, form: dict[str, Any], bodies: list[dict[str, Any]], *more: Any) -> list[Any]:
    """Each body posted at once on one engine, with each coroutine of *more*."""
    import httpx

    async with tenant_engine_scope(_app_dsn(p)):
        transport = httpx.ASGITransport(app=_app())
        async with httpx.AsyncClient(transport=transport, base_url="https://forms.test") as c:
            return list(await asyncio.gather(*(
                c.post(f"/f/{form['token']}/submit", content=json.dumps(b).encode(),
                       headers={"X-Real-IP": f"198.51.100.{k + 60}"})
                for k, b in enumerate(bodies)), *more))


async def _split_deal(p: Any, *, owner: str | None = None,
                      **over: Any) -> tuple[dict[str, Any], dict[str, str]]:
    """A live deal form of org A with three rules. "Anything else" is Sales,
    at Qualified. *owner* is the owner of the rule "Print jobs". Returns the
    form and the pipeline id of each choice."""
    a = p.org_a
    spares, order = _deal_pipe(p, a, "Spares", "New order")
    jobs, quote = _deal_pipe(p, a, "Print jobs", "Needs a quote")
    routing = _routing(
        _rule("A printer", p.deal[a]["events"], p.deal[a]["intro"]),
        _rule("Print jobs", jobs, quote, owner),
        _rule("Spare parts", spares, order))
    form = await _deal_form(p, a, **{"fields": _deal_fields(NEED), "routing": routing, **over})
    return form, {"A printer": p.deal[a]["events"], "Print jobs": jobs, "Spare parts": spares,
                  "else": p.deal[a]["sales"]}


async def _split_lead(p: Any, **over: Any) -> tuple[dict[str, Any], dict[str, str]]:
    """A live lead form of org A with three rules and "Anything else"."""
    a = p.org_a
    pipes = {n: _lead_pipe(p, a, n) for n in ("A printer", "Print jobs", "Spare parts", "else")}
    body: dict[str, Any] = {
        "fields": _fields(NEED), "lead_pipeline_id": pipes["else"],
        "routing": _routing(*(_rule(n, pipes[n]) for n in ("A printer", "Print jobs", "Spare parts")))}
    body.update(over)
    return await _form(p, a, **body), pipes


# ── Static ──────────────────────────────────────────────────────────────────


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_form_routing_r8.py" in r8_lists.must_run()


# ── The column ──────────────────────────────────────────────────────────────


@_DB_GATE
class TestTheColumn:

    async def test_the_migration_runs_twice_and_its_check_takes_an_object_only(self, ns) -> None:  # noqa: F811
        form = await _form(ns, ns.org_a)
        row = _q(ns, "SELECT routing FROM crm_forms WHERE id = CAST(:f AS uuid)", f=form["id"])[0]
        assert row.routing is None and form["routing"] is None, "an old form has one place"
        with ns.admin_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
            for _ in range(2):
                c.exec_driver_sql(migration().read_text(encoding="utf-8"))
            c.exec_driver_sql("RESET lock_timeout")
        for bad in ("[]", '"x"', json.dumps({"a": "x" * 40000})):
            with pytest.raises(DBAPIError, match="crm_forms_routing"):
                _exec(ns, "UPDATE crm_forms SET routing = CAST(:r AS jsonb) "
                          "WHERE id = CAST(:f AS uuid)", r=bad, f=form["id"])

    async def test_a_form_at_its_limits_saves(self, ns) -> None:  # noqa: F811
        """The longest value that the gateway takes fits the CHECK."""
        a = ns.org_a
        pipe = _lead_pipe(ns, a, "Web")
        long = [f"{n:02d}" + '"' * 78 for n in range(20)]
        form = await _form(
            ns, a, fields=_fields({**NEED, "options": long}),
            routing=_routing(*(_rule(x, pipe, owner=_rep_email(a)) for x in long)))
        assert len(form["routing"]["rules"]) == 20
        await _send(ns, form, _person("Asha", need=long[7]))
        assert str(_record(ns, form).pipeline_id) == pipe


# ── 1. The split ────────────────────────────────────────────────────────────


@_DB_GATE
class TestTheSplit:

    async def test_three_rules_put_three_answers_in_three_pipelines(self, deal_ns) -> None:  # noqa: F811
        """Done when: one published form, three rules, three pipelines. The
        fourth answer has a choice with no rule."""
        p = deal_ns
        before_b = _writes(p, p.org_b)
        form, pipes = await _split_deal(p)
        assert form["status"] == "live" and len(form["routing"]["rules"]) == 3
        stages = {r["choice"]: r["stage_id"] for r in form["routing"]["rules"]}
        for name, choice in (("Asha", "A printer"), ("Ben", "Print jobs"), ("Chitra", "Spare parts")):
            await _send(p, form, _person(name, need=choice))
            deal = _record(p, form)
            assert (str(deal.pipeline_id), str(deal.status_id)) == (pipes[choice], stages[choice])
        await _send(p, form, _person("Dev", need="Other"))
        deal = _record(p, form)
        assert (str(deal.pipeline_id), str(deal.status_id)) == (
            p.deal[p.org_a]["sales"], p.deal[p.org_a]["qual"]), "Anything else is the form's own place"
        assert [o for o, _, _ in _places(p, form)] == ["created"] * 4
        assert len({pl for _, pl, _ in _places(p, form)}) == 4
        assert _writes(p, p.org_b) == before_b, "company B gets no row"

    async def test_a_lead_form_splits_too(self, ns) -> None:  # noqa: F811
        form, pipes = await _split_lead(ns)
        for name, choice in (("Asha", "A printer"), ("Ben", "Print jobs"), ("Chitra", "Spare parts"),
                             ("Dev", "Other")):
            await _send(ns, form, _person(name, need=choice))
        assert _places(ns, form) == [
            ("created", pipes["A printer"], "lead"), ("created", pipes["Print jobs"], "lead"),
            ("created", pipes["Spare parts"], "lead"), ("created", pipes["else"], "lead")]

    async def test_a_forged_choice_lands_in_anything_else(self, ns) -> None:  # noqa: F811
        """Done when. The page of a visitor can be a day old, so a choice that
        the form does not offer makes a lead and no error. The answer stays on
        the submission, and the task shows it. Mutation: let the choice of a
        rule match with no look at the options of the question, and write one
        past the routes -> ``test_a_rule_for_a_choice_that_left_never_matches``."""
        form, pipes = await _split_lead(ns)
        for name, forged in (("Asha", "Spare parts; DROP"), ("Ben", "spare parts"),
                             ("Chitra", pipes["Spare parts"])):
            await _send(ns, form, _person(name, need=forged))
            assert str(_record(ns, form).pipeline_id) == pipes["else"], forged
            assert f"What do you need?: {forged}" in _task_body(ns, _record(ns, form))
        assert [o for o, _, _ in _places(ns, form)] == ["created"] * 3

    async def test_a_rule_for_a_choice_that_left_never_matches(self, ns) -> None:  # noqa: F811
        """The row is written past the routes: the rule stays, and its choice
        left the question. An old page still sends it. Mutation: match with no
        look at the options -> red."""
        form, pipes = await _split_lead(ns)
        less = _fields({**NEED, "options": ["A printer"]})
        _exec(ns, "UPDATE crm_forms SET fields = CAST(:x AS jsonb) WHERE id = CAST(:f AS uuid)",
              x=json.dumps(less), f=form["id"])
        await _send(ns, form, _person("Asha", need="Spare parts"))
        assert _places(ns, form) == [("created", pipes["else"], "lead")]

    async def test_a_forged_choice_never_reaches_a_crm_field(self, ns) -> None:  # noqa: F811
        """Mutation: drop ``unknown_choice`` from ``_create`` -> red."""
        need = {**NEED, "maps_to": {"target_id": "lead", "field_key": "lead_source"}}
        form, pipes = await _split_lead(ns, fields=_fields(need))
        await _send(ns, form, _person("Asha", need="Forged"))
        lead = _record(ns, form)
        assert lead.lead_source is None and str(lead.pipeline_id) == pipes["else"]
        await _send(ns, form, _person("Ben", need="Print jobs"))
        assert _record(ns, form).lead_source == "Print jobs"
        assert [o for o, _, _ in _places(ns, form)] == ["needs_fix", "created"]

    async def test_only_the_switch_question_takes_a_choice_it_does_not_offer(self, ns) -> None:  # noqa: F811
        """Every other dropdown, and each dropdown of a form with one place,
        refuses a forged choice as before."""
        size = {"key": "size", "label": "Size", "type": "select", "options": ["S", "L"]}
        form, _ = await _split_lead(ns, fields=_fields(NEED, size))
        res = await _submit(ns, form, _person("Asha", need="Other", size="XXL"))
        assert res.status_code == 400 and list(res.json()["fields"]) == ["size"]
        res = await _submit(ns, form, _person("Asha", need=["A printer"]))
        assert res.status_code == 400 and list(res.json()["fields"]) == ["need"]
        one = await _form(ns, ns.org_a, fields=_fields(NEED))
        res = await _submit(ns, one, _person("Asha", need="Forged"))
        assert res.status_code == 400
        assert _places(ns, form) == [] and _places(ns, one) == []

    async def test_the_page_and_the_query_pick_nothing(self, ns) -> None:  # noqa: F811
        """Only the answer to the question picks. Mutation: read a key of the
        body -> red."""
        form, pipes = await _split_lead(ns)
        want = pipes["Spare parts"]
        forged = {"routing": _routing(_rule("Other", want)), "lead_pipeline_id": want,
                  "pipeline_id": want, "target": "deal", "choice": "Spare parts"}
        await _send(ns, form, {**_person("Asha", need="Other"), "pipeline_id": want,
                               "routing": "Spare parts", "lead_pipeline_id": want},
                    **forged, tag="Spare parts",
                    context={"page_url": f"https://shop.test/?need=Spare%20parts&pipeline_id={want}",
                             "referrer": "", "utm": {"utm_source": "Spare parts"}})
        assert _places(ns, form) == [("created", pipes["else"], "lead")]
        res = await _door(ns, "POST", f"/f/{form['token']}/submit?need=Spare%20parts&pipeline_id={want}",
                          _post_body(ns, form, _person("Ben")))
        assert res.status_code == 200
        assert _places(ns, form)[-1] == ("created", pipes["else"], "lead"), "an empty answer"

    async def test_a_question_that_is_gone_or_no_dropdown_goes_to_anything_else(self, ns) -> None:  # noqa: F811
        """The row is written past the routes. Mutation: read the answer with
        no look at the question -> red."""
        form, pipes = await _split_lead(ns)
        for name, fields in (("Asha", _fields()),
                             ("Ben", _fields({**NEED, "type": "text", "options": None}))):
            _exec(ns, "UPDATE crm_forms SET fields = CAST(:x AS jsonb) WHERE id = CAST(:f AS uuid)",
                  x=json.dumps(fields), f=form["id"])
            await _send(ns, form, _person(name, need="Spare parts"))
        assert _places(ns, form) == [("created", pipes["else"], "lead")] * 2

    async def test_a_form_with_one_place_is_as_before(self, deal_ns) -> None:  # noqa: F811
        p, a = deal_ns, deal_ns.org_a
        form = await _deal_form(p, a, fields=_deal_fields(NEED))
        assert form["routing"] is None
        await _send(p, form, _person("Asha", need="Spare parts"))
        assert _places(p, form) == [("created", p.deal[a]["sales"], "deal")]
        res = await _patch(p, form, routing=None, name="Same place")
        assert res.status_code == 200 and res.json()["routing"] is None


# ── 2. Another org ──────────────────────────────────────────────────────────


@_DB_GATE
class TestTwoOrgs:

    async def test_a_rule_that_names_a_pipeline_of_org_b_is_refused(self, deal_ns) -> None:  # noqa: F811
        """Mutation: ``check_places`` skips the read of the ids -> red."""
        p, a, b = deal_ns, deal_ns.org_a, deal_ns.org_b
        theirs = p.deal[b]
        for rule in (_rule("A printer", theirs["sales"], theirs["new"]),
                     _rule("A printer", theirs["sales"])):
            res = await _call(p, _rep(a), "POST", "/forms", _deal_body(
                p, a, fields=_deal_fields(NEED), routing=_routing(rule)))
            assert (res.status_code, _code(res)) == (422, "pipeline_not_found"), res.text
        res = await _call(p, _rep(a), "POST", "/forms", _deal_body(
            p, a, fields=_deal_fields(NEED),
            routing=_routing(_rule("A printer", p.deal[a]["sales"], theirs["new"]))))
        assert (res.status_code, _code(res)) == (422, "stage_not_in_pipeline")
        form, _ = await _split_deal(p)
        res = await _patch(p, form, routing=_routing(_rule("A printer", theirs["sales"], theirs["new"])))
        assert (res.status_code, _code(res)) == (422, "pipeline_not_found")
        lead_b = _lead_pipe(p, b, "Theirs")
        res = await _call(p, _rep(a), "POST", "/forms", {
            "name": "Lead", "fields": _fields(NEED), "routing": _routing(_rule("A printer", lead_b))})
        assert (res.status_code, _code(res)) == (422, "pipeline_not_found")
        res = await _call(p, _rep(a), "POST", "/forms", _deal_body(
            p, a, fields=_deal_fields(NEED),
            routing=_routing(_rule("A printer", p.deal[a]["sales"], p.deal[a]["new"],
                                   _rep_email(b)))))
        assert (res.status_code, _code(res)) == (422, "owner_not_member")

    async def test_a_row_that_names_org_b_sends_the_answer_to_anything_else(self, deal_ns) -> None:  # noqa: F811
        """The row is written past the routes, as the superuser. RLS hides the
        pipeline of org B from the post. The rule's owner of org B is out too."""
        p, a, b = deal_ns, deal_ns.org_a, deal_ns.org_b
        form, pipes = await _split_deal(p)

        def in_b() -> tuple[Any, ...]:
            deals = _q(p, "SELECT count(*) AS n FROM crm_deals WHERE organization_id = "
                          "CAST(:o AS uuid)", o=b)[0].n
            return (*_writes(p, b), deals)

        before_b = in_b()
        bad = _routing(_rule("A printer", p.deal[b]["sales"], p.deal[b]["new"], _rep_email(b)),
                       _rule("Other", p.deal[a]["events"], p.deal[a]["intro"], _rep_email(b)))
        _exec(p, "UPDATE crm_forms SET routing = CAST(:r AS jsonb) WHERE id = CAST(:f AS uuid)",
              r=json.dumps(bad), f=form["id"])
        await _send(p, form, _person("Asha", need="A printer"))
        assert _places(p, form) == [("needs_fix", pipes["else"], "deal")]
        assert _record(p, form).owner_email == _rep_email(a)
        await _send(p, form, _person("Ben", need="Other"))
        assert _record(p, form).owner_email == _rep_email(a), "a member of org B owns nothing here"
        assert in_b() == before_b

    async def test_org_b_cannot_move_the_form(self, deal_ns) -> None:  # noqa: F811
        p = deal_ns
        form, _ = await _split_deal(p)
        res = await _patch(p, form, _admin(p.org_b), routing=None)
        assert res.status_code == 404


# ── 3. A place that is gone ─────────────────────────────────────────────────


@_DB_GATE
class TestAGonePlace:

    @pytest.mark.parametrize("how", ["pipeline", "stage", "closed"])
    async def test_a_deal_rule_falls_back_to_anything_else(self, deal_ns, how: str) -> None:  # noqa: F811
        """Mutation: ``_usable`` answers True -> red."""
        p = deal_ns
        form, pipes = await _split_deal(p)
        stage = form["routing"]["rules"][2]["stage_id"]
        if how == "pipeline":
            _exec(p, "DELETE FROM crm_pipelines WHERE id = CAST(:pl AS uuid)", pl=pipes["Spare parts"])
        elif how == "stage":
            _exec(p, "DELETE FROM crm_pipeline_stages WHERE status_id = CAST(:s AS uuid)", s=stage)
        else:
            _exec(p, "UPDATE crm_deal_statuses SET type = 'won', probability = 100 "
                     "WHERE id = CAST(:s AS uuid)", s=stage)
        await _send(p, form, _person("Asha", need="Spare parts"))
        deal = _record(p, form)
        assert _places(p, form) == [("needs_fix", pipes["else"], "deal")]
        assert str(deal.status_id) == p.deal[p.org_a]["qual"]
        body = _task_body(p, deal)
        assert 'sends "Spare parts" to a pipeline or a stage that is gone' in body
        assert "stage of this form is gone" not in body, "its own place is fine"
        await _send(p, form, _person("Ben", need="A printer"))
        assert _places(p, form)[-1] == ("created", pipes["A printer"], "deal"), "the other rules hold"

    async def test_with_anything_else_gone_too_the_deal_takes_the_default_pipeline(self, deal_ns) -> None:  # noqa: F811
        p, a = deal_ns, deal_ns.org_a
        rest, stage = _deal_pipe(p, a, "Rest")
        form, pipes = await _split_deal(p, deal_pipeline_id=rest, deal_stage_id=stage)
        for pipe in (pipes["Spare parts"], rest):
            _exec(p, "DELETE FROM crm_pipelines WHERE id = CAST(:pl AS uuid)", pl=pipe)
        await _send(p, form, _person("Asha", need="Spare parts"))
        assert _places(p, form) == [("needs_fix", p.deal[a]["sales"], "deal")]
        assert "pipeline of this form is gone" in _task_body(p, _record(p, form))

    async def test_a_lead_rule_falls_back_and_then_to_no_pipeline(self, ns) -> None:  # noqa: F811
        form, pipes = await _split_lead(ns)
        _exec(ns, "DELETE FROM crm_pipelines WHERE id = CAST(:pl AS uuid)", pl=pipes["Spare parts"])
        await _send(ns, form, _person("Asha", need="Spare parts"))
        assert _places(ns, form) == [("needs_fix", pipes["else"], "lead")]
        assert 'sends "Spare parts"' in _task_body(ns, _record(ns, form))
        _exec(ns, "DELETE FROM crm_lead_pipeline_stages WHERE pipeline_id = CAST(:pl AS uuid)",
              pl=pipes["else"])
        await _send(ns, form, _person("Ben", need="Other"))
        assert _places(ns, form)[-1] == ("needs_fix", None, "lead")
        assert "this lead is in no pipeline" in _task_body(ns, _record(ns, form))

    async def test_a_lead_rule_with_an_empty_pipeline_falls_back(self, ns) -> None:  # noqa: F811
        form, pipes = await _split_lead(ns)
        _exec(ns, "DELETE FROM crm_lead_pipeline_stages WHERE pipeline_id = CAST(:pl AS uuid)",
              pl=pipes["A printer"])
        await _send(ns, form, _person("Asha", need="A printer"))
        assert _places(ns, form) == [("needs_fix", pipes["else"], "lead")]


# ── 4. The owner ────────────────────────────────────────────────────────────


@_DB_GATE
class TestTheOwner:

    async def test_the_owner_of_a_rule_takes_its_answers_and_the_others_take_turns(self, deal_ns) -> None:  # noqa: F811
        """A rule with an owner moves no cursor. A member who left gives the
        owner of the form. Mutation: pass no ``place.owner`` -> red."""
        p, a = deal_ns, deal_ns.org_a
        one, two, tara = (f"{k}.{a[:8]}@s3-r8.test" for k in ("one", "two", "tara"))
        for email in (one, two, tara):
            _member(p, a, email)
        form, pipes = await _split_deal(p, owner=tara.upper(),
                                        owner_rule={"kind": "round_robin", "emails": [one, two]})
        assert form["routing"]["rules"][1]["owner_rule"] == {"kind": "member", "email": tara}
        owners = []
        for n, choice in enumerate(["Print jobs", "A printer", "Print jobs", "Spare parts", "Other"]):
            await _send(p, form, _person(f"P{n}", need=choice))
            owners.append(_record(p, form).owner_email)
        assert owners == [tara, one, tara, two, one]
        _set_status(p, a, tara, "removed")
        await _send(p, form, _person("P9", need="Print jobs"))
        assert _record(p, form).owner_email == two, "the owner rule of the form"
        assert _places(p, form)[-1] == ("created", pipes["Print jobs"], "deal"), \
            "the pipeline of the rule is fine"

    async def test_posts_at_once_to_two_rules_share_one_cursor(self, deal_ns) -> None:  # noqa: F811
        p, a = deal_ns, deal_ns.org_a
        one, two = (f"rr{k}.{a[:8]}@s3-r8.test" for k in range(2))
        for email in (one, two):
            _member(p, a, email)
        form, _ = await _split_deal(p, owner_rule={"kind": "round_robin", "emails": [one, two]})
        bodies = [_post_body(p, form, _person(f"Q{k}", need=("A printer", "Spare parts")[k % 2]))
                  for k in range(6)]
        got = await _posts(p, form, bodies)
        assert [r.status_code for r in got] == [200] * 6
        owners = [r.owner_email for r in _q(p, "SELECT owner_email FROM crm_deals WHERE "
                                               "organization_id = CAST(:o AS uuid)", o=a)]
        assert sorted(owners) == sorted([one, two] * 3)
        assert _q(p, "SELECT rr_cursor FROM crm_forms WHERE id = CAST(:f AS uuid)",
                  f=form["id"])[0].rr_cursor == 0


# ── 5. The checks of a save ─────────────────────────────────────────────────


@_DB_GATE
class TestTheSave:

    async def test_each_bad_rule_is_refused_and_nothing_is_saved(self, deal_ns) -> None:  # noqa: F811
        p, a = deal_ns, deal_ns.org_a
        ids = p.deal[a]
        ok = _rule("A printer", ids["sales"], ids["new"])
        lead = _lead_pipe(p, a, "Leads")
        gone = str(uuid.uuid4())
        note = {"key": "note", "label": "Note", "type": "text"}
        cases = [
            (_routing(ok, key="nope"), "routing_question"),
            (_routing(ok, key="note"), "routing_question"),
            (_routing(ok, key="first_name"), "routing_question"),
            (_routing(_rule("Lasers", ids["sales"], ids["new"])), "routing_choice"),
            (_routing(ok, _rule("A printer", ids["events"], ids["intro"])), "routing_choice"),
            (_routing(_rule("A printer", lead)), "pipeline_not_found"),
            (_routing(_rule("A printer", gone, ids["new"])), "pipeline_not_found"),
            (_routing(_rule("A printer", ids["sales"], ids["intro"])), "stage_not_in_pipeline"),
            (_routing(_rule("A printer", ids["sales"], gone)), "stage_not_in_pipeline"),
            (_routing({**ok, "owner_rule": {"kind": "member", "email": "x@y.test"}}), "owner_not_member"),
        ]
        before = _q(p, "SELECT count(*) AS n FROM crm_forms")[0].n
        for routing, code in cases:
            res = await _call(p, _rep(a), "POST", "/forms", _deal_body(
                p, a, fields=_deal_fields(NEED, note), routing=routing))
            assert (res.status_code, _code(res)) == (422, code), (routing, res.text)
            assert res.json()["detail"]["message"]
        res = await _call(p, _rep(a), "POST", "/forms", {
            "name": "Lead", "fields": _fields(NEED),
            "routing": _routing({**_rule("A printer", lead), "stage_id": ids["new"]})})
        assert (res.status_code, _code(res)) == (422, "stage_not_in_pipeline")
        for shape in ({"field_key": "need", "rules": []},
                      _routing(*(_rule("A printer", ids["sales"]) for _ in range(21))),
                      _routing({**ok, "owner_rule": {"kind": "round_robin",
                                                     "emails": [_rep_email(a), _admin_email(a)]}}),
                      _routing({**ok, "pipeline_id": "x"}), {**_routing(ok), "else": ok}):
            res = await _call(p, _rep(a), "POST", "/forms", _deal_body(
                p, a, fields=_deal_fields(NEED), routing=shape))
            assert res.status_code == 422 and isinstance(res.json()["detail"], list), shape
        assert _q(p, "SELECT count(*) AS n FROM crm_forms")[0].n == before

    async def test_a_publish_needs_an_open_stage_for_each_rule(self, deal_ns) -> None:  # noqa: F811
        p, a = deal_ns, deal_ns.org_a
        ids = p.deal[a]
        for rule, code in ((_rule("A printer", ids["sales"]), "stage_not_in_pipeline"),
                           (_rule("A printer", ids["sales"], ids["won"]), "stage_closed")):
            res = await _call(p, _rep(a), "POST", "/forms", _deal_body(
                p, a, fields=_deal_fields(NEED), routing=_routing(rule)))
            assert res.status_code == 201, "a draft keeps it"
            res = await _call(p, _admin(a), "POST", f"/forms/{res.json()['id']}/publish")
            assert (res.status_code, _code(res)) == (422, code)

    async def test_a_choice_that_leaves_the_question_refuses_the_save(self, ns) -> None:  # noqa: F811
        form, _ = await _split_lead(ns)
        less = {**NEED, "options": ["A printer", "Print jobs", "Other"]}
        res = await _patch(ns, form, fields=_fields(less))
        assert (res.status_code, _code(res)) == (422, "routing_choice")
        assert "Spare parts" in res.json()["detail"]["message"]
        res = await _patch(ns, form, fields=_fields())
        assert (res.status_code, _code(res)) == (422, "routing_question")
        rules = [r for r in form["routing"]["rules"] if r["choice"] != "Spare parts"]
        res = await _patch(ns, form, fields=_fields(less), routing=_routing(*rules))
        assert res.status_code == 200 and len(res.json()["routing"]["rules"]) == 2


# ── 6 and 7. The move ───────────────────────────────────────────────────────


@_DB_GATE
class TestTheMove:

    async def test_a_live_form_with_answers_moves_with_the_same_token(self, deal_ns) -> None:  # noqa: F811
        """Done when: A to B, the same token, the next answer in B and the old
        one in A. Mutation: refuse a move of a live form -> red."""
        p, a = deal_ns, deal_ns.org_a
        form = await _deal_form(p, a)
        await _send(p, form, _person("Asha"))
        old = _record(p, form)
        res = await _patch(p, form, deal_pipeline_id=p.deal[a]["events"],
                           deal_stage_id=p.deal[a]["intro"])
        assert res.status_code == 200, res.text
        moved = res.json()
        assert (moved["status"], moved["token"], moved["submissions_total"]) == (
            "live", form["token"], 1)
        await _send(p, moved, _person("Ben"))
        assert _places(p, form) == [("created", p.deal[a]["sales"], "deal"),
                                    ("created", p.deal[a]["events"], "deal")]
        kept = _q(p, "SELECT * FROM crm_deals WHERE id = CAST(:d AS uuid)", d=str(old.id))[0]
        assert tuple(kept) == tuple(old), "no value of the old deal changed"

    async def test_a_paused_form_moves_and_rules_come_and_go_on_a_live_one(self, ns) -> None:  # noqa: F811
        """A move by the rules alone leaves its row in Change history (UX-7a).
        Mutation: take ``routing`` out of ``HISTORY_KEYS`` -> red."""
        a = ns.org_a
        form, pipes = await _split_lead(ns)
        await _send(ns, form, _person("Asha", need="Spare parts"))
        res = await _patch(ns, form, routing=None)
        assert res.status_code == 200 and res.json()["routing"] is None
        row = _history(ns, a, form["id"])[-1]
        assert (row.before, row.after) == ({"routing": form["routing"]}, {"routing": None})
        assert row.actor_email == _admin_email(a)
        await _send(ns, form, _person("Ben", need="Spare parts"))
        await _call(ns, _admin(a), "POST", f"/forms/{form['id']}/pause")
        res = await _patch(ns, form, lead_pipeline_id=pipes["A printer"])
        assert res.status_code == 200 and res.json()["status"] == "paused"
        assert (await _call(ns, _admin(a), "POST", f"/forms/{form['id']}/publish")).status_code == 200
        await _send(ns, form, _person("Chitra", need="Spare parts"))
        assert [pl for _, pl, _ in _places(ns, form)] == [
            pipes["Spare parts"], pipes["else"], pipes["A printer"]]

    async def test_a_rep_cannot_move_it_and_a_closed_form_does_not_move(self, ns) -> None:  # noqa: F811
        """Mutation: drop the closed check of ``_check_move`` -> red."""
        a = ns.org_a
        form, pipes = await _split_lead(ns)
        row = "SELECT routing, lead_pipeline_id, version FROM crm_forms WHERE id = CAST(:f AS uuid)"
        before = _q(ns, row, f=form["id"])[0]
        for change in ({"routing": None}, {"lead_pipeline_id": pipes["A printer"]}):
            res = await _patch(ns, form, _rep(a), **change)
            assert (res.status_code, _code(res)) == (403, "not_crm_admin")
        assert _q(ns, row, f=form["id"])[0] == before
        await _call(ns, _admin(a), "POST", f"/forms/{form['id']}/close")
        for change in ({"routing": None}, {"lead_pipeline_id": pipes["A printer"]},
                       {"target": "deal", "fields": [], "routing": None}):
            res = await _patch(ns, form, **change)
            assert (res.status_code, _code(res)) == (409, "form_closed"), change
        same = await _patch(ns, form, name="Old fair", routing=form["routing"],
                            lead_pipeline_id=form["lead_pipeline_id"])
        assert same.status_code == 200, "the same place is no move"

    async def test_a_rep_cannot_move_a_draft_with_an_answer(self, ns) -> None:  # noqa: F811
        """Mutation: drop the permission check of ``_check_move`` -> red."""
        a = ns.org_a
        pipe = _lead_pipe(ns, a, "Web")
        res = await _call(ns, _rep(a), "POST", "/forms", {"name": "Draft", "fields": _fields(NEED)})
        draft = res.json()
        _exec(ns, "INSERT INTO crm_form_submissions (organization_id, form_id, outcome) "
                  "VALUES (CAST(:o AS uuid), CAST(:f AS uuid), 'created')", o=a, f=draft["id"])
        routing = _routing(_rule("A printer", pipe))
        res = await _patch(ns, draft, _rep(a), routing=routing)
        assert (res.status_code, _code(res)) == (409, "form_live")
        assert "CRM admin" in res.json()["detail"]["message"]
        res = await _patch(ns, draft, routing=routing)
        assert res.status_code == 200

    async def test_a_lead_form_becomes_a_deal_form(self, deal_ns) -> None:  # noqa: F811
        """A mapping that does not fit is refused in plain words, and nothing
        changes. With each mapping in place, the next answer makes a deal."""
        p, a = deal_ns, deal_ns.org_a
        form = await _form(p, a)
        await _send(p, form, _person("Asha"))
        lead = _record(p, form)
        place = {"target": "deal", "deal_pipeline_id": p.deal[a]["sales"],
                 "deal_stage_id": p.deal[a]["new"]}
        res = await _patch(p, form, **place)
        assert (res.status_code, _code(res)) == (422, "unknown_field_key")
        assert res.json()["detail"]["message"] == (
            "'First name' saves to a field of another record. This form makes a Deal, so pick a "
            "Deal field for it.")
        assert _q(p, "SELECT target FROM crm_forms WHERE id = CAST(:f AS uuid)",
                  f=form["id"])[0].target == "lead"
        res = await _patch(p, form, **place, fields=_deal_fields())
        assert res.status_code == 200 and res.json()["token"] == form["token"], res.text
        await _send(p, form, _person("Ben"))
        assert _places(p, form) == [("created", None, "lead"),
                                    ("created", p.deal[a]["sales"], "deal")]
        kept = _q(p, "SELECT * FROM crm_leads WHERE id = CAST(:l AS uuid)", l=str(lead.id))[0]
        assert tuple(kept) == tuple(lead)

    async def test_the_rules_of_a_lead_form_do_not_fit_a_deal_form(self, deal_ns) -> None:  # noqa: F811
        p, a = deal_ns, deal_ns.org_a
        form, _ = await _split_lead(p)
        place = {"target": "deal", "deal_pipeline_id": p.deal[a]["sales"],
                 "deal_stage_id": p.deal[a]["new"], "fields": _deal_fields(NEED)}
        res = await _patch(p, form, **place)
        assert (res.status_code, _code(res)) == (422, "pipeline_not_found")
        res = await _patch(p, form, **place, routing=_routing(
            _rule("A printer", p.deal[a]["events"], p.deal[a]["intro"])))
        assert res.status_code == 200, res.text


# ── 8. The race ─────────────────────────────────────────────────────────────


async def _wait_for_a_lock(p: Any) -> None:
    for _ in range(200):
        waiting = _q(p, "SELECT count(*) AS n FROM pg_locks l JOIN pg_stat_activity s "
                        "ON s.pid = l.pid WHERE NOT l.granted AND s.datname = current_database()")[0].n
        if waiting:
            return
        await asyncio.sleep(0.05)
    raise AssertionError("no post waits for the lock")


async def _post_behind_a_move(p: Any, form: dict[str, Any], answers: dict[str, Any],
                              sql: str, **params: Any) -> Any:
    """A post that reads the form, then waits for the row lock of a move. The
    move runs on a second connection, and commits while the post waits."""
    body = _post_body(p, form, answers)
    with p.admin_engine.connect() as c:
        tx = c.begin()
        c.execute(text("SELECT 1 FROM crm_forms WHERE id = CAST(:f AS uuid) FOR UPDATE"),
                  {"f": form["id"]})
        post = asyncio.create_task(_posts(p, form, [body]))
        try:
            await _wait_for_a_lock(p)
            c.execute(text(f"UPDATE crm_forms SET {sql} WHERE id = CAST(:f AS uuid)"),
                      {**params, "f": form["id"]})
            tx.commit()
        finally:
            if tx.is_active:
                tx.rollback()
            (res,) = await post
    return res


@_DB_GATE
class TestTheRace:

    async def test_a_post_that_waits_for_a_move_goes_to_the_new_place_whole(self, deal_ns) -> None:  # noqa: F811
        """Lead to deal between the two reads of the form. Mutation: take the
        target or the questions from the first read -> red."""
        p, a = deal_ns, deal_ns.org_a
        form = await _form(p, a)
        res = await _post_behind_a_move(
            p, form, _person("Asha"),
            "target = 'deal', fields = CAST(:x AS jsonb), deal_pipeline_id = CAST(:pl AS uuid), "
            "deal_stage_id = CAST(:s AS uuid)", x=json.dumps(_deal_fields()),
            pl=p.deal[a]["events"], s=p.deal[a]["intro"])
        assert res.status_code == 200, res.text
        assert _places(p, form) == [("created", p.deal[a]["events"], "deal")]
        assert _writes(p, a)[0] == 0, "no lead"

    async def test_new_rules_count_for_a_post_that_waits(self, ns) -> None:  # noqa: F811
        a = ns.org_a
        form, pipes = await _split_lead(ns)
        rules = _routing(_rule("Other", pipes["A printer"]))
        res = await _post_behind_a_move(
            ns, form, _person("Asha", need="Other"), "routing = CAST(:r AS jsonb)",
            r=json.dumps(rules))
        assert res.status_code == 200
        assert _places(ns, form) == [("created", pipes["A printer"], "lead")]
        assert _writes(ns, a)[0] == 1

    async def test_a_question_that_the_page_never_showed_asks_for_a_reload(self, ns) -> None:  # noqa: F811
        """The move added a required question. Nothing is stored."""
        form = await _form(ns, ns.org_a)
        city = {"key": "city", "label": "City", "type": "text", "required": True}
        res = await _post_behind_a_move(ns, form, _person("Asha"), "fields = CAST(:x AS jsonb)",
                                        x=json.dumps(_fields(city)))
        assert (res.status_code, res.json()) == (422, {"error": "reload"})
        assert _places(ns, form) == [] and _writes(ns, ns.org_a)[0] == 0

    async def test_posts_and_a_move_at_once_lose_no_answer(self, deal_ns) -> None:  # noqa: F811
        p, a = deal_ns, deal_ns.org_a
        form = await _deal_form(p, a)
        bodies = [_post_body(p, form, _person(f"P{k}")) for k in range(8)]

        async def move() -> Any:
            await asyncio.sleep(0.05)
            return await _patch(p, form, deal_pipeline_id=p.deal[a]["events"],
                                deal_stage_id=p.deal[a]["intro"])

        got = await _posts(p, form, bodies, move())
        assert [r.status_code for r in got] == [200] * 9, [r.text for r in got]
        rows = _q(p, "SELECT d.pipeline_id, d.status_id FROM crm_form_submissions s "
                     "JOIN crm_deals d ON d.id = s.record_id WHERE s.form_id = CAST(:f AS uuid)",
                  f=form["id"])
        assert len(rows) == 8
        whole = {(p.deal[a]["sales"], p.deal[a]["qual"]), (p.deal[a]["events"], p.deal[a]["intro"])}
        assert {(str(r.pipeline_id), str(r.status_id)) for r in rows} <= whole
        await _send(p, form, _person("Last"))
        assert str(_record(p, form).pipeline_id) == p.deal[a]["events"]


# ── 9. A person who is known already ────────────────────────────────────────


@_DB_GATE
class TestAKnownPerson:

    async def test_a_known_lead_stays_in_its_pipeline(self, ns) -> None:  # noqa: F811
        """FX-67 holds across a move and across rules: one person is one lead,
        and no value of the lead changes. The task goes on the old lead."""
        form, pipes = await _split_lead(ns)
        await _send(ns, form, _person("Asha", need="A printer"))
        await _send(ns, form, _person("Asha", need="Spare parts"))
        await _patch(ns, form, routing=None)
        await _send(ns, form, _person("Asha", need="Spare parts", message="Again"))
        assert _places(ns, form) == [("created", pipes["A printer"], "lead"),
                                     ("linked", pipes["A printer"], "lead"),
                                     ("linked", pipes["A printer"], "lead")]
        assert _writes(ns, ns.org_a)[0] == 1

    async def test_the_same_answers_after_a_move_are_still_a_twin(self, deal_ns) -> None:  # noqa: F811
        """A double press that meets a move makes one deal. Other answers of
        the same person make a new deal in the new pipeline."""
        p, a = deal_ns, deal_ns.org_a
        form = await _deal_form(p, a)
        await _send(p, form, _person("Asha"))
        await _patch(p, form, deal_pipeline_id=p.deal[a]["events"], deal_stage_id=p.deal[a]["intro"])
        await _send(p, form, _person("Asha"))
        await _send(p, form, _person("Asha", message="A new question"))
        assert _places(p, form) == [("created", p.deal[a]["sales"], "deal"),
                                    ("duplicate", p.deal[a]["sales"], "deal"),
                                    ("linked", p.deal[a]["events"], "deal")]

    async def test_a_lead_of_the_old_target_does_not_change(self, deal_ns) -> None:  # noqa: F811
        """Lead to deal: the known lead stays as it is, the same answers make a
        deal, and its task names the lead (S7, B6)."""
        p, a = deal_ns, deal_ns.org_a
        form = await _form(p, a)
        await _send(p, form, _person("Asha"))
        lead = _record(p, form)
        res = await _patch(p, form, target="deal", deal_pipeline_id=p.deal[a]["sales"],
                           deal_stage_id=p.deal[a]["new"], fields=_deal_fields())
        assert res.status_code == 200, res.text
        await _send(p, form, _person("Asha"))
        assert _places(p, form)[-1] == ("created", p.deal[a]["sales"], "deal")
        assert "An open lead matches this person" in _task_body(p, _record(p, form))
        kept = _q(p, "SELECT * FROM crm_leads WHERE id = CAST(:l AS uuid)", l=str(lead.id))[0]
        assert tuple(kept) == tuple(lead)


# ── 10. The retry ───────────────────────────────────────────────────────────


@_DB_GATE
class TestTheRetry:

    async def test_a_waiting_post_finishes_in_the_new_place(self, rq) -> None:  # noqa: F811
        """It made no record yet, so it has no old place."""
        a = rq.org_a
        form = await _form(rq, a, lead_pipeline_id=_lead_pipe(rq, a, "A"))
        _break(rq, a)
        await _failed_post(rq, form, _person("Asha"))
        assert [o for o, _, _ in _places(rq, form)] == ["retrying"]
        _mend(rq, a)
        new = _lead_pipe(rq, a, "B")
        assert (await _patch(rq, form, lead_pipeline_id=new)).status_code == 200
        assert await _run(rq, a, 1) == "done"
        assert _places(rq, form) == [("created", new, "lead")]

    async def test_a_waiting_post_takes_the_rules_of_now(self, rq) -> None:  # noqa: F811
        """The stored answer picks the rule. An answer whose choice left the
        list goes to Anything else, because no one checks it again."""
        a = rq.org_a
        form = await _form(rq, a, fields=_fields(NEED))
        _break(rq, a)
        await _failed_post(rq, form, _person("Asha", need="Spare parts"))
        await _failed_post(rq, form, _person("Ben", need="Print jobs"))
        _mend(rq, a)
        spares, rest = _lead_pipe(rq, a, "Spares"), _lead_pipe(rq, a, "Rest")
        less = {**NEED, "options": ["A printer", "Spare parts"]}
        res = await _patch(rq, form, fields=_fields(less), lead_pipeline_id=rest,
                           routing=_routing(_rule("Spare parts", spares)))
        assert res.status_code == 200, res.text
        assert [await _run(rq, a, n) for n in (1, 2)] == ["done", "done"]
        assert _places(rq, form) == [("created", spares, "lead"), ("created", rest, "lead")]

    async def test_a_waiting_lead_post_becomes_a_deal(self, rq, deal_ns) -> None:  # noqa: F811
        """The target moved. With each answer that the form needs now, it is
        ``created``. With one that it lacks, a member must look: ``needs_fix``."""
        a = rq.org_a
        form = await _form(rq, a)
        _break(rq, a)
        await _failed_post(rq, form, _person("Asha"))
        await _failed_post(rq, form, {"first_name": "Ben", "phone": "+91 98450 99999"})
        res = await _patch(rq, form, target="deal", deal_pipeline_id=deal_ns.deal[a]["sales"],
                           deal_stage_id=deal_ns.deal[a]["new"], fields=_deal_fields())
        assert res.status_code == 200, res.text
        assert [await _run(rq, a, n) for n in (1, 2)] == ["done", "done"]
        assert _places(rq, form) == [("created", deal_ns.deal[a]["sales"], "deal"),
                                     ("needs_fix", deal_ns.deal[a]["sales"], "deal")]


# ── 11. The test of a member ────────────────────────────────────────────────


@_DB_GATE
class TestTheTest:

    async def test_the_test_says_where_the_answer_lands_and_keeps_nothing(self, deal_ns) -> None:  # noqa: F811
        p, a = deal_ns, deal_ns.org_a
        form, pipes = await _split_deal(p)

        async def land(**answers: Any) -> dict[str, Any]:
            res = await _call(p, _admin(a), "POST", f"/forms/{form['id']}/test",
                              {"fields": _person("Asha", **answers)})
            assert res.status_code == 200, res.text
            assert not any(pipe in res.text for pipe in pipes.values()), "names only, no id"
            return res.json()["place"]

        got = await land(need="Spare parts")
        assert got["pipeline"] == "Spares" and got["stage"].startswith("New order")
        assert (got["choice"], got["other"], got["gone"]) == ("Spare parts", False, False)
        for answers in ({"need": "Other"}, {"need": "Forged"}, {}):
            got = await land(**answers)
            assert (got["pipeline"], got["choice"], got["other"], got["gone"]) == (
                "Sales", None, True, False), answers
        _exec(p, "DELETE FROM crm_pipelines WHERE id = CAST(:pl AS uuid)", pl=pipes["Spare parts"])
        got = await land(need="Spare parts")
        assert (got["pipeline"], got["other"], got["gone"]) == ("Sales", True, True)
        assert _places(p, form) == [] and _writes(p, a) == (0, 0, 0, 0)

    async def test_a_lead_form_with_one_place_and_a_known_person(self, ns) -> None:  # noqa: F811
        a = ns.org_a
        form = await _form(ns, a, lead_pipeline_id=_lead_pipe(ns, a, "Web leads"))
        path, body = f"/forms/{form['id']}/test", {"fields": _person("Asha")}
        got = (await _call(ns, _admin(a), "POST", path, body)).json()["place"]
        assert got == {"pipeline": "Web leads", "stage": "New", "choice": None, "other": False,
                       "gone": False}
        await _send(ns, form, _person("Asha"))
        res = (await _call(ns, _admin(a), "POST", path,
                           {"fields": _person("Asha", message="Again")})).json()
        assert (res["outcome"], res["place"]) == ("linked", None), "a match makes no new record"
