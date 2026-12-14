"""CRX 9d (task 6150) — the rules of a stage, on the screen.

Spec: ``project-docs/specs/crm_complete.md`` §15, slice 9d. Code:
``routes/crm/admin.py`` (the write of ``required_fields``),
``routes/crm/pipeline.py`` (``entry_rules`` and ``_require_entry_fields``) and
``routes/crm/records.py`` (the two call sites of the gate).

What this file proves, hermetic (the fake CRM database):

1. The flag ``CRM_STAGE_RULES_ORGS`` has one reader, and it is empty by default.
2. Off the flag, each answer is the answer of before: a lead status refuses
   ``required_fields`` in the words of before, a ``custom.<key>`` is the 422 of
   before, and a refused move is the sentence of before. A rule that was stored
   on the flag stops acting off it.
3. On the flag, a stage may need a field that the company made, and a lead
   status may need fields. The admin write takes a field of this org only. A
   refused move names each field in plain words.
4. The same request may carry the value. A create takes the default of the
   field. A retired field is no rule.
5. The chat reads the refusal through ``acb_common.tool_refusals``, and its
   text names the missing fields in plain words.
6. A bulk edit (6c) moves no stage, and the rule does not stop it. An import
   (6a) never reaches the gate.

The R8 half (a real Postgres, the app role, FORCE RLS, two orgs) is
``test_crm_stage_rules_r8.py``.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import HTTPException
from gateway.routes.crm import activities as crm_activities
from gateway.routes.crm import admin as crm_admin
from gateway.routes.crm import core as crm_core
from gateway.routes.crm import pipeline as crm_pipeline
from gateway.routes.crm import records as crm_records
from gateway.routes.crm.core import DEALS, LEADS, CustomMerge
from gateway.routes.crm.field_studio import CustomField

from tests.unit._crm_fakes import FakeCrmDB, bind_db, crm_user

USER = crm_user()


@pytest.fixture
def db(monkeypatch: pytest.MonkeyPatch) -> FakeCrmDB:
    fake = FakeCrmDB()
    bind_db(
        monkeypatch, fake,
        (crm_core, crm_records, crm_pipeline, crm_activities, crm_admin),
    )
    return fake


def _field(key: str, label: str, kind: str = "text", *, retired: bool = False,
           default: Any = None) -> CustomField:
    return CustomField(
        key=key, label=label, type=kind, options=(), required=False,
        default_value=default, lookup_target=None, retired=retired,
    )


#: The fields that the company made, as the patched loader answers them.
FIELDS: dict[str, dict[str, CustomField]] = {
    "deals": {
        "budget": _field("budget", "Budget", "decimal"),
        "old_code": _field("old_code", "Old code", retired=True),
    },
    "leads": {"visit": _field("visit", "Visit", "date")},
}


@pytest.fixture
def rules_on(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[str]]:
    """The flag on for the org of the request, and a loader of the fields.

    The hermetic tests patch the one reader in each module that imports it.
    ``test_the_flag_has_one_reader_and_is_empty_by_default`` proves the reader
    itself. Returns the slugs that the loader was asked for, in order.
    """
    asked: dict[str, list[str]] = {"slugs": []}

    async def load(_db: Any, slug: str, **_: Any) -> dict[str, CustomField]:
        asked["slugs"].append(slug)
        return dict(FIELDS.get(slug, {}))

    for module in (crm_admin, crm_pipeline):
        monkeypatch.setattr(module, "stage_rules_allowed", lambda _org: True)
        monkeypatch.setattr(module, "load_custom_fields", load)
    return asked


def _stages(db: FakeCrmDB) -> dict[str, Any]:
    deal = {
        "Qualification": ("open", 10, 10, True),
        "Proposal": ("ongoing", 30, 50, False),
        "Closed Lost": ("lost", 60, 0, False),
    }
    lead = {"New": ("open", 10, True), "Qualified": ("ongoing", 20, False)}
    out = {
        name: db.seed(
            "crm_deal_statuses", name=name, type=kind, position=pos,
            probability=prob, is_default=default, required_fields=[],
        )
        for name, (kind, pos, prob, default) in deal.items()
    }
    out.update({
        name: db.seed(
            "crm_lead_statuses", name=name, type=kind, position=pos,
            is_default=default, required_fields=[],
        )
        for name, (kind, pos, default) in lead.items()
    })
    return out


def _gate(db: FakeCrmDB, table: str, stage: Any, *fields: str) -> None:
    """Store rules on a seeded stage, as a write of an earlier flag state would."""
    for row in db.rows(table):
        if str(row["id"]) == str(stage.id):
            row["required_fields"] = list(fields)
            return
    raise AssertionError(f"no such seeded stage: {stage}")


def _deal(db: FakeCrmDB, stage: Any, **over: Any) -> Any:
    columns = {
        "name": "Printer order", "status_id": stage.id,
        "status_changed_at": datetime.now(UTC) - timedelta(days=3),
        "probability": None, "closed_at": None, "lost_reason_id": None,
        "amount": None, "custom": {},
    }
    return db.seed(DEALS.table, **{**columns, **over})


def _lead(db: FakeCrmDB, stage: Any, **over: Any) -> Any:
    columns = {"lead_name": "Asha", "status_id": stage.id, "email": None, "custom": {}}
    return db.seed(LEADS.table, **{**columns, **over})


async def _move_deal(deal: Any, stage: Any, **body: Any) -> dict:
    return await crm_records.patch_record(
        DEALS, str(deal.id), crm_core.DealIn(status_id=str(stage.id), **body), USER,
    )


async def _move_lead(lead: Any, stage: Any, **body: Any) -> dict:
    return await crm_records.patch_record(
        LEADS, str(lead.id), crm_core.LeadIn(status_id=str(stage.id), **body), USER,
    )


# ── 1. The flag ─────────────────────────────────────────────────────────────


def test_the_flag_has_one_reader_and_is_empty_by_default(monkeypatch) -> None:
    from acb_common import get_settings
    from gateway.routes.crm.flags import stage_rules_allowed

    from tests.unit._crm_fakes import crm_switch_on

    org = "0b0b0b0b-0000-4000-8000-000000000001"
    crm_switch_on(monkeypatch, "*")
    monkeypatch.setattr(get_settings(), "crm_stage_rules_orgs", "", raising=False)
    assert stage_rules_allowed(org) is False
    monkeypatch.setattr(get_settings(), "crm_stage_rules_orgs", org.upper(), raising=False)
    assert stage_rules_allowed(org) is True
    monkeypatch.setattr(get_settings(), "crm_stage_rules_orgs", "*", raising=False)
    assert stage_rules_allowed(org) is True
    assert stage_rules_allowed(None) is False
    monkeypatch.setattr(get_settings(), "crm_enabled", False, raising=False)
    assert stage_rules_allowed(org) is False, "the CRM switch comes first"


def test_the_registry_default_is_empty() -> None:
    from acb_common.flag_registry import FlagRegistry

    assert FlagRegistry.model_fields["crm_stage_rules_orgs"].default == ""


# ── 2. Off the flag, each answer is the answer of before ────────────────────


async def test_off_a_lead_status_refuses_rules_in_the_words_of_before(db) -> None:
    stages = _stages(db)
    with pytest.raises(HTTPException) as exc:
        await crm_admin.patch_status(
            "lead", str(stages["New"].id),
            crm_admin.StatusIn(required_fields=["email"], max_dwell_days=3), USER,
        )
    assert exc.value.status_code == 422
    # The exact words of main, with both names in the one sorted list.
    assert exc.value.detail == (
        "Lead statuses have no max_dwell_days, required_fields — those columns "
        "are deal-only."
    )


async def test_off_a_custom_name_is_the_422_of_before(db) -> None:
    stages = _stages(db)
    with pytest.raises(HTTPException) as exc:
        await crm_admin.patch_status(
            "deal", str(stages["Proposal"].id),
            crm_admin.StatusIn(required_fields=["custom.budget"]), USER,
        )
    assert exc.value.status_code == 422
    assert exc.value.detail == (
        "['custom.budget'] cannot be required on a stage. One of: "
        "['amount', 'expected_close_date', 'company_id', 'owner_email']."
    )


async def test_off_the_refusal_of_a_move_is_the_sentence_of_before(db) -> None:
    stages = _stages(db)
    _gate(db, "crm_deal_statuses", stages["Proposal"], "amount")
    deal = _deal(db, stages["Qualification"])
    with pytest.raises(HTTPException) as exc:
        await _move_deal(deal, stages["Proposal"])
    assert exc.value.detail == (
        "'Proposal' requires ['amount'] before a deal can enter it. Send the "
        "missing field(s) in the same request."
    )


async def test_off_a_stored_custom_rule_stops_acting(db) -> None:
    """A rule stored while the flag was on does not act off it: a flip back is
    the rule of before, and before no deal could need a company field."""
    stages = _stages(db)
    _gate(db, "crm_deal_statuses", stages["Proposal"], "custom.budget")
    deal = _deal(db, stages["Qualification"])
    out = await _move_deal(deal, stages["Proposal"])
    assert out["status_id"] == str(stages["Proposal"].id)


async def test_off_a_stored_lead_rule_stops_acting(db) -> None:
    stages = _stages(db)
    _gate(db, "crm_lead_statuses", stages["Qualified"], "email")
    lead = _lead(db, stages["New"])
    out = await _move_lead(lead, stages["Qualified"])
    assert out["status_id"] == str(stages["Qualified"].id)


async def test_off_the_rules_read_no_field(db, monkeypatch) -> None:
    """Off the flag, ``entry_rules`` runs no SQL of its own."""
    async def boom(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("no field read off the flag")

    monkeypatch.setattr(crm_pipeline, "load_custom_fields", boom)
    deal_rules = await crm_pipeline.entry_rules(db, DEALS, _proposal("amount", "custom.budget"))
    assert deal_rules == crm_pipeline.EntryRules((crm_pipeline.EntryRule("amount", "amount"),))
    lead_rules = await crm_pipeline.entry_rules(db, LEADS, _proposal("email", "custom.visit"))
    assert lead_rules == crm_pipeline.EntryRules(())


# ── 3. On the flag: the admin write ─────────────────────────────────────────


async def test_on_a_deal_stage_takes_a_field_of_this_org(db, rules_on) -> None:
    stages = _stages(db)
    out = await crm_admin.patch_status(
        "deal", str(stages["Proposal"].id),
        crm_admin.StatusIn(required_fields=["amount", "custom.budget"]), USER,
    )
    assert out.required_fields == ["amount", "custom.budget"]
    assert rules_on["slugs"] == ["deals"]


@pytest.mark.parametrize(("name", "words"), [
    ("custom.ghost", "custom.ghost is not a field of your deals"),
    ("custom.old_code", "Old code is retired"),
])
async def test_on_a_custom_name_must_be_a_live_field(db, rules_on, name, words) -> None:
    stages = _stages(db)
    with pytest.raises(HTTPException) as exc:
        await crm_admin.patch_status(
            "deal", str(stages["Proposal"].id),
            crm_admin.StatusIn(required_fields=[name]), USER,
        )
    assert exc.value.status_code == 422
    assert words in str(exc.value.detail)


async def test_on_a_lead_status_takes_lead_fields_and_its_own(db, rules_on) -> None:
    stages = _stages(db)
    out = await crm_admin.patch_status(
        "lead", str(stages["Qualified"].id),
        crm_admin.StatusIn(required_fields=["email", "custom.visit"]), USER,
    )
    assert out.required_fields == ["email", "custom.visit"]
    assert rules_on["slugs"] == ["leads"]


@pytest.mark.parametrize(("kind", "stage", "name"), [
    ("lead", "Qualified", "amount"),
    ("deal", "Proposal", "email"),
    ("lead", "Qualified", "custom."),
])
async def test_on_a_name_of_the_other_kind_is_422(db, rules_on, kind, stage, name) -> None:
    stages = _stages(db)
    with pytest.raises(HTTPException) as exc:
        await crm_admin.patch_status(
            kind, str(stages[stage].id), crm_admin.StatusIn(required_fields=[name]), USER,
        )
    assert exc.value.status_code == 422
    assert "cannot be required on a stage" in str(exc.value.detail)


async def test_on_a_lead_status_still_refuses_the_warning_days(db, rules_on) -> None:
    stages = _stages(db)
    with pytest.raises(HTTPException) as exc:
        await crm_admin.patch_status(
            "lead", str(stages["New"].id), crm_admin.StatusIn(max_dwell_days=3), USER,
        )
    assert exc.value.detail == (
        "Lead statuses have no max_dwell_days — that column is deal-only."
    )


# ── 3. On the flag: the move ────────────────────────────────────────────────


async def test_on_a_refused_move_names_each_field_in_plain_words(db, rules_on) -> None:
    stages = _stages(db)
    _gate(db, "crm_deal_statuses", stages["Proposal"], "amount", "custom.budget")
    deal = _deal(db, stages["Qualification"])
    with pytest.raises(HTTPException) as exc:
        await _move_deal(deal, stages["Proposal"])
    assert exc.value.status_code == 422
    assert exc.value.detail == {
        "code": "stage_needs_fields",
        "message": (
            "Proposal needs Amount and Budget before a deal can enter it. Fill "
            "them in, then move the deal again."
        ),
        "fields": [
            {"name": "Amount", "key": "amount", "type": "number"},
            {"name": "Budget", "key": "custom.budget", "type": "decimal"},
        ],
    }
    # Refused before the three effects: the deal stays, and no log row exists.
    assert str(db.rows(DEALS.table)[0]["status_id"]) == str(stages["Qualification"].id)
    assert db.rows("crm_status_changes") == []


async def test_on_stored_values_satisfy_the_rules(db, rules_on) -> None:
    stages = _stages(db)
    _gate(db, "crm_deal_statuses", stages["Proposal"], "amount", "custom.budget")
    deal = _deal(db, stages["Qualification"], amount=0, custom={"budget": 5000})
    out = await _move_deal(deal, stages["Proposal"])
    assert out["status_id"] == str(stages["Proposal"].id)


async def test_on_the_same_patch_may_carry_the_column(db, rules_on) -> None:
    stages = _stages(db)
    _gate(db, "crm_deal_statuses", stages["Proposal"], "amount")
    deal = _deal(db, stages["Qualification"])
    out = await _move_deal(deal, stages["Proposal"], amount=400000)
    assert out["status_id"] == str(stages["Proposal"].id)


def _proposal(*names: str) -> Any:
    from types import SimpleNamespace

    return SimpleNamespace(name="Proposal", type="ongoing", required_fields=list(names))


def _budget_rules(default: Any = None) -> crm_pipeline.EntryRules:
    return crm_pipeline.EntryRules(
        (crm_pipeline.EntryRule("custom.budget", "Budget", "decimal", default),), words=True,
    )


def test_the_custom_value_of_the_same_patch_counts() -> None:
    """The PATCH pops ``custom`` before the gate. The gate reads its merge."""
    from types import SimpleNamespace

    record = SimpleNamespace(custom={})
    status = _proposal("custom.budget")
    crm_pipeline._require_entry_fields(
        status, record, {}, rules=_budget_rules(), custom=CustomMerge(put={"budget": 10}),
    )
    with pytest.raises(HTTPException):
        crm_pipeline._require_entry_fields(status, record, {}, rules=_budget_rules())


def test_a_value_dropped_by_the_same_patch_is_missing() -> None:
    from types import SimpleNamespace

    record = SimpleNamespace(custom={"budget": 10})
    status = _proposal("custom.budget")
    crm_pipeline._require_entry_fields(status, record, {}, rules=_budget_rules())
    with pytest.raises(HTTPException):
        crm_pipeline._require_entry_fields(
            status, record, {}, rules=_budget_rules(),
            custom=CustomMerge(put={}, drop=("budget",)),
        )


@pytest.mark.parametrize("empty", [None, "", "  ", [], {}])
def test_an_empty_custom_value_is_missing(empty: Any) -> None:
    from types import SimpleNamespace

    with pytest.raises(HTTPException):
        crm_pipeline._require_entry_fields(
            _proposal("custom.budget"), SimpleNamespace(custom={"budget": empty}), {},
            rules=_budget_rules(),
        )


@pytest.mark.parametrize("value", [0, False])
def test_zero_and_false_are_values_of_a_custom_field(value: Any) -> None:
    from types import SimpleNamespace

    crm_pipeline._require_entry_fields(
        _proposal("custom.budget"), SimpleNamespace(custom={"budget": value}), {},
        rules=_budget_rules(),
    )


def test_a_create_takes_the_default_of_the_field() -> None:
    """``custom_for_create`` fills an absent key with the default of its field,
    so the gate counts the default on a create, and only on a create."""
    status = _proposal("custom.budget")
    crm_pipeline._require_entry_fields(
        status, crm_pipeline.NO_EXISTING_RECORD, {}, rules=_budget_rules(100), custom={},
    )
    with pytest.raises(HTTPException):
        crm_pipeline._require_entry_fields(
            status, crm_pipeline.NO_EXISTING_RECORD, {}, rules=_budget_rules(), custom={},
        )
    with pytest.raises(HTTPException):
        # A key that the body names as empty takes no default.
        crm_pipeline._require_entry_fields(
            status, crm_pipeline.NO_EXISTING_RECORD, {}, rules=_budget_rules(100),
            custom={"budget": ""},
        )


async def test_on_a_retired_or_gone_field_is_no_rule(db, rules_on) -> None:
    """No write can fill a retired field, so a rule on it would close the lane."""
    stages = _stages(db)
    _gate(db, "crm_deal_statuses", stages["Proposal"], "custom.old_code", "custom.ghost")
    deal = _deal(db, stages["Qualification"])
    out = await _move_deal(deal, stages["Proposal"])
    assert out["status_id"] == str(stages["Proposal"].id)


async def test_on_a_stage_with_no_custom_rule_reads_no_field(db, rules_on) -> None:
    stages = _stages(db)
    _gate(db, "crm_deal_statuses", stages["Proposal"], "amount")
    deal = _deal(db, stages["Qualification"], amount=10)
    await _move_deal(deal, stages["Proposal"])
    assert rules_on["slugs"] == []


async def test_on_a_lead_move_needs_its_fields(db, rules_on) -> None:
    stages = _stages(db)
    _gate(db, "crm_lead_statuses", stages["Qualified"], "email", "custom.visit")
    lead = _lead(db, stages["New"], custom={"visit": "2026-12-25"})
    with pytest.raises(HTTPException) as exc:
        await _move_lead(lead, stages["Qualified"])
    assert exc.value.detail["message"] == (
        "Qualified needs Email before a lead can enter it. Fill them in, then "
        "move the lead again."
    )
    assert exc.value.detail["fields"] == [{"name": "Email", "key": "email", "type": "email"}]
    out = await _move_lead(lead, stages["Qualified"], email="asha@example.com")
    assert out["status_id"] == str(stages["Qualified"].id)


async def test_on_the_lost_reason_is_still_asked_first(db, rules_on) -> None:
    stages = _stages(db)
    _gate(db, "crm_deal_statuses", stages["Closed Lost"], "amount")
    deal = _deal(db, stages["Qualification"])
    with pytest.raises(HTTPException) as exc:
        await _move_deal(deal, stages["Closed Lost"])
    assert "lost_reason_id" in str(exc.value.detail)


async def test_on_a_create_into_a_stage_meets_its_rules(db, rules_on) -> None:
    """The create path is the second call site of the gate (D-CRM-13)."""
    stages = _stages(db)
    _gate(db, "crm_deal_statuses", stages["Proposal"], "amount")
    with pytest.raises(HTTPException) as exc:
        await crm_records.create_record(
            DEALS, crm_core.DealIn(name="New", status_id=str(stages["Proposal"].id)), USER,
        )
    assert exc.value.detail["code"] == "stage_needs_fields"


# ── 5. The chat ─────────────────────────────────────────────────────────────


async def _refusal(db: FakeCrmDB) -> HTTPException:
    stages = _stages(db)
    _gate(db, "crm_deal_statuses", stages["Proposal"], "amount", "custom.budget")
    deal = _deal(db, stages["Qualification"])
    with pytest.raises(HTTPException) as exc:
        await _move_deal(deal, stages["Proposal"])
    return exc.value


async def test_on_the_chat_reads_the_missing_fields_in_plain_words(db, rules_on) -> None:
    """A chat move reaches the same PATCH (``agent-crm`` ``move_deal``). Its
    refusal goes through ``safe_detail`` and ``refusal_text``, and the model
    reads the stage and each field in plain words. No chat tool is added."""
    from acb_common.tool_refusals import GatewayRefusal, RefusalVoice, refusal_text, safe_detail

    refused = await _refusal(db)
    text, fields = safe_detail(422, {"detail": refused.detail}, member="rep@example.com")
    assert text == (
        "Proposal needs Amount and Budget before a deal can enter it. Fill them "
        "in, then move the deal again."
    )
    assert fields == ("Amount", "Budget")
    said = refusal_text(
        GatewayRefusal("x", status=422, detail=text, fields=fields),
        RefusalVoice(app="CRM", log_event="crm.refused", not_found_next="Find it first."),
    )
    assert "Proposal needs Amount and Budget" in said
    assert "Fix the value for Amount, Budget" in said
    assert "custom.budget" not in said, "the model reads words, not keys"


async def test_off_the_chat_reads_the_sentence_of_before(db) -> None:
    from acb_common.tool_refusals import safe_detail

    refused = await _refusal(db)
    text, fields = safe_detail(422, {"detail": refused.detail})
    assert text == refused.detail and fields == ()


# ── 6. A bulk edit and an import never move a stage ─────────────────────────


def test_a_bulk_edit_offers_no_stage_field() -> None:
    from gateway.routes.crm import bulk_edit

    for entity, fields in bulk_edit.FIELDS.items():
        assert not {"status_id", "pipeline_id", "lost_reason_id"} & set(fields), entity


async def test_a_write_in_a_caller_session_moves_no_stage(db) -> None:
    """``bulk_edit`` writes each record through ``patch_record(within=…)``.
    A stage in that body is a ValueError, before any read."""
    stages = _stages(db)
    deal = _deal(db, stages["Qualification"])
    with pytest.raises(ValueError, match="moves no stage"):
        await crm_records.patch_record(
            DEALS, str(deal.id), crm_core.DealIn(status_id=str(stages["Proposal"].id)), USER,
            within=db,
        )


async def test_on_a_bulk_edit_of_a_record_in_a_gated_stage_is_not_stopped(db, rules_on) -> None:
    """The rule gates an ENTRY. A record that sits in a stage whose needs it
    lacks is still edited, also in a bulk run."""
    stages = _stages(db)
    _gate(db, "crm_deal_statuses", stages["Proposal"], "amount", "custom.budget")
    deal = _deal(db, stages["Proposal"])
    out = await crm_records.patch_record(
        DEALS, str(deal.id), crm_core.DealIn(owner_email="asha@example.com"), USER, within=db,
    )
    assert out["owner_email"] == "asha@example.com"
    assert out["status_id"] == str(stages["Proposal"].id)


def test_an_import_never_reaches_the_gate() -> None:
    """D-CRM-13 and `gateway/AGENTS.md`: the import create path stays ungated.
    No static call path from the writer of one row of a file reaches the move
    or the entry gate. ⚠️ A new lead of a file CAN start in a stage that the
    file names (``import_plan._stage``), and the rule does not stop it. The
    import of a known record never moves its stage (``test_crm_imports_r8.py``).

    ``write_batch`` is not the entry: it hands a run of the bulk edit to
    ``bulk_edit.write_rows``, which writes through ``patch_record`` and so
    reaches the gate in the static graph. That path is closed at run time:
    ``bulk_edit.FIELDS`` has no stage, and ``patch_record(within=…)`` refuses
    one (the two tests above)."""
    from pathlib import Path

    from tests.unit.test_crm_pipeline import (
        _ENTRY_GATE,
        _MOVE_GATE,
        _crm_call_graph,
        _gate_reached_from,
    )

    package = Path(crm_core.__file__).parent
    entries = (("imports", "_write_row"),)
    graph = _crm_call_graph(package)
    assert all(graph.get(entry) for entry in entries), "an entry point moved"
    for gate in (_ENTRY_GATE, _MOVE_GATE):
        chain = _gate_reached_from(package, entries, gate)
        assert chain == [], " -> ".join(chain)
    # The control: the same graph finds the gate from the PATCH of a record.
    assert _gate_reached_from(package, (("records", "patch_record"),), _ENTRY_GATE)


async def test_on_a_conversion_is_not_stopped_by_a_rule_of_the_won_status(db, rules_on) -> None:
    """The conversion moves the lead to its won status, a stage that the
    server picks (D-CRM-13). A rule on that status would otherwise refuse
    every conversion of a lead that lacks the field."""
    from gateway.routes.crm.pipeline import ConvertRequest, convert_lead

    stages = _stages(db)
    won = db.seed("crm_lead_statuses", name="Won", type="won", position=40,
                  is_default=False, required_fields=["email", "custom.visit"])
    lead = _lead(db, stages["New"], organization_name="Bosch India", source="manual",
                 converted_at=None)
    result = await convert_lead(str(lead.id), ConvertRequest(), USER)
    assert result.lead["status_id"] == str(won.id)


async def test_on_a_custom_value_of_the_same_patch_meets_the_rule_through_patch_record(
    db, rules_on, monkeypatch,
) -> None:
    """F1: the PATCH pops ``custom`` before the gate, and ``records.patch_record``
    hands its merge to ``apply_status_transition`` (``custom=merge``). The fake
    session has no jsonb merge, so this test checks the value with a stand-in
    ``custom_for_patch`` and drops the merge before the fake UPDATE. If the
    merge does not reach the gate, the move is a 422 for Budget."""
    stages = _stages(db)
    _gate(db, "crm_deal_statuses", stages["Proposal"], "custom.budget")
    deal = _deal(db, stages["Qualification"])

    async def checked(_db, _slug, given, _stored, **_kw):
        return dict(given), ()

    real_update = crm_records.update_row

    async def update_without_merge(session, table, record_id, values, **kw):
        values = {k: v for k, v in values.items() if k != "custom"}
        return await real_update(session, table, record_id, values, **kw)

    monkeypatch.setattr(crm_records, "custom_for_patch", checked)
    monkeypatch.setattr(crm_records, "update_row", update_without_merge)

    out = await _move_deal(deal, stages["Proposal"], custom={"budget": 5000})
    assert out["status_id"] == str(stages["Proposal"].id)


# ── Fix round 2: S3 at the gateway, a held rule after the flag goes off ─────

_FLIP_BACK = Path(__file__).resolve().parents[1] / "fixtures" / "crm_stage_rules_flip_back.json"


@pytest.mark.parametrize("case", ["rename", "tick_owner", "untick_amount"])
async def test_off_each_patch_of_the_box_list_keeps_a_held_company_rule(db, case) -> None:
    """The round trip of S3. ``crmStageRules.test.ts`` pins each PATCH of the
    fixture to what the client writes (``toggleRequirement``,
    ``planStatusEdit``). Off the flag, the gateway takes each one: a held
    ``custom.<key>`` passes, so a tick of a box saves, and the rule stays."""
    import json

    fixture = json.loads(_FLIP_BACK.read_text(encoding="utf-8"))
    stages = _stages(db)
    _gate(db, "crm_deal_statuses", stages["Proposal"], *fixture["stored"])
    patch = fixture["patches"][case]
    out = await crm_admin.patch_status(
        "deal", str(stages["Proposal"].id), crm_admin.StatusIn(**patch), USER,
    )
    assert "custom.budget" in out.required_fields
    if "required_fields" in patch:
        assert out.required_fields == patch["required_fields"]
    else:
        assert out.required_fields == fixture["stored"]


async def test_off_a_new_company_rule_beside_a_held_one_is_the_422_of_before(db) -> None:
    stages = _stages(db)
    _gate(db, "crm_deal_statuses", stages["Proposal"], "amount", "custom.budget")
    with pytest.raises(HTTPException) as exc:
        await crm_admin.patch_status(
            "deal", str(stages["Proposal"].id),
            crm_admin.StatusIn(required_fields=["amount", "custom.budget", "custom.po_number"]),
            USER,
        )
    assert exc.value.detail == (
        "['custom.po_number'] cannot be required on a stage. One of: "
        "['amount', 'expected_close_date', 'company_id', 'owner_email']."
    )


async def test_on_a_held_rule_of_a_retired_field_does_not_block_a_save(db, rules_on) -> None:
    """The gate skips a retired field, and the picker shows it as "(retired)"
    so an admin can clear it. A tick of another box keeps it and saves."""
    stages = _stages(db)
    _gate(db, "crm_deal_statuses", stages["Proposal"], "custom.old_code")
    out = await crm_admin.patch_status(
        "deal", str(stages["Proposal"].id),
        crm_admin.StatusIn(required_fields=["amount", "custom.old_code"]), USER,
    )
    assert out.required_fields == ["amount", "custom.old_code"]
