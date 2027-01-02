"""The CRM assistant's four write tools (WS-26d-write).

Spec: ``project-docs/specs/crm_app.md`` §9 ``### WS-26d-write``. The
whole-surface properties — registration, the verb allowlist, the path fence,
risk annotations across all eight tools — live in ``test_crm_agent.py``; what is
asserted HERE is what each write tool *does*.

The property this file exists for is one sentence: **nothing is written until a
human says so, and when there is no human, nothing is written.**

Three things follow from that, and each is tested separately because each fails
separately:

1. **Denied ⇒ no mutation.** The shape at
   ``test_email_tool_consolidation.py::test_digest_send_is_gated_and_fails_closed``.
   ⚠️ The invariant is *no mutation before consent*, not *no traffic before
   consent* — and the difference is deliberate. ``update_deal_status`` has to
   resolve "Negotiation" to a status id, and ``convert_lead`` has to know
   whether this lead has already been converted, BEFORE either can put an
   honest sentence on the confirmation card. A card that reads "move deal
   8f3c-… to <a stage nobody checked exists>" is not consent; it is a
   signature bought under a misdescription. So both may GET first, and the
   assertion is that the recorded calls contain no POST/PATCH — while
   ``create_lead`` and ``log_activity``, which need no pre-read, are held to
   literally zero calls.
2. **No channel ⇒ denied.** Asserted against the REAL
   ``request_confirmation``, not a stub returning False: the fail-closed
   behaviour is a property of that function's last line, and a test that stubs
   it proves only that the stub works. This is the one that catches
   ``non_interactive_default="approve"`` creeping in.
3. **Approved ⇒ exactly the intended request.** Endpoint and body both. A tool
   that confirms and then posts the wrong payload has passed the gate and
   failed the job.

Plus the two arguments that are NOT on the surface, because leaving them off is
the control: no ``owner_email`` anywhere (the route derives it from the acting
user), and no status/lost-reason UUID — those are given by name and resolved
here against the CRM's own vocabulary, which the tool reads and never writes.

Hermetic: no gateway, no DB, no network, no MAF runtime.
"""

from __future__ import annotations

import ast
import inspect
import json
from typing import Any, ClassVar
from uuid import uuid4

import pytest

from tests.unit import _crm_record_fakes as rf
from tests.unit._crm_agent_fakes import (
    FakeClient,
    FakeResponse,
    agent_source,
    approve,
    deny,
    fake_gateway,
    is_read,
    load_agent_module,
    writes,
)
from tests.unit._crm_form_fakes import DRAFT_FORM_ID as _DRAFT_FORM_ID
from tests.unit._crm_form_fakes import FORM_ID as _FORM_ID
from tests.unit._crm_form_fakes import NOT_MINE as NOT_FORM
from tests.unit._crm_form_fakes import form_answer
from tests.unit._crm_module_fakes import NOT_MINE as NOT_MODULE
from tests.unit._crm_module_fakes import module_answer
from tests.unit._crm_price_fakes import LATER_ID as _LATER_PRICE
from tests.unit._crm_price_fakes import NOT_MINE as NOT_PRICE
from tests.unit._crm_price_fakes import price_answer
from tests.unit._crm_quote_fakes import DEAL_ID as _QUOTE_DEAL
from tests.unit._crm_quote_fakes import NOT_MINE as NOT_QUOTE
from tests.unit._crm_quote_fakes import quote_answer
from tests.unit._crm_record_fakes import NOT_MINE as NOT_RECORD
from tests.unit._crm_record_fakes import record_answer
from tests.unit._crm_rules_views_fakes import NOT_MINE, rules_views_answer, said
from tests.unit._crm_setup_admin_fakes import NOT_MINE as NOT_SETUP_ADMIN
from tests.unit._crm_setup_admin_fakes import setup_answer
from tests.unit._crm_studio_fakes import NOT_STUDIO, studio_answer
from tests.unit._crm_sync_fakes import NOT_MINE as NOT_SYNC
from tests.unit._crm_sync_fakes import sync_answer

#: WS-24c slice 2: an empty internal token sends no ``Authorization`` header.
#: These tests set one, and check the exact bearer.
_INTERNAL = "test-internal-token"


@pytest.fixture(autouse=True)
def _internal_token_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", _INTERNAL)


_M = load_agent_module("crm_assistant_agent_write")

_USER = "sales@fracktal.in"

_LEAD_ID = str(uuid4())
_DEAL_ID = str(uuid4())
_NEW_LEAD_ID = str(uuid4())
_NEW_DEAL_ID = str(uuid4())
_CONTACT_ID = str(uuid4())
_ORG_ID = str(uuid4())

_QUALIFICATION = str(uuid4())
_NEGOTIATION = str(uuid4())
_CLOSED_LOST = str(uuid4())
_REASON_PRICE = str(uuid4())
_REASON_COMPETITOR = str(uuid4())

#: The deal stage vocabulary, as ``GET /crm/statuses/deal`` serves it. Three
#: lanes, one of them ``lost``-type — the lane the 422 lives behind.
_STATUSES = [
    {"id": _QUALIFICATION, "name": "Qualification", "type": "open",
     "probability": 10},
    {"id": _NEGOTIATION, "name": "Negotiation", "type": "open",
     "probability": 60},
    {"id": _CLOSED_LOST, "name": "Closed Lost", "type": "lost",
     "probability": 0},
]
_REASONS = [
    {"id": _REASON_PRICE, "label": "Price", "position": 10},
    {"id": _REASON_COMPETITOR, "label": "Chose a competitor", "position": 20},
]

_DEAL = {"id": _DEAL_ID, "name": "Acme AMC", "amount": 250000.0,
         "currency": "INR", "owner_email": _USER}
_LEAD = {"id": _LEAD_ID, "lead_name": "Ravi Menon", "email": "ravi@acme.test",
         "organization_name": "Acme Industries", "owner_email": _USER}

_WRITE_TOOLS = ["create_lead", "update_deal_status", "log_activity",
                "convert_lead", "crm_create_pipeline", "crm_update_record",
                "crm_update_task", "crm_edit_status", "crm_edit_lost_reason",
                "crm_edit_field_rule", "crm_draft_mapping_plan",
                "crm_approve_mapping_plan", "crm_restore_mapping_plan",
                # CRM-SET SET-1a (task 6263): a whole setup on one card.
                "crm_apply_setup"]

#: WS-CRM CRM-M3a: the pipelines and the plan that the gateway answers.
_PIPELINE_ID = str(uuid4())
_PLAN = {
    "name": "AMC contracts", "kind": "deal", "copy_of": None,
    "stages": [
        {"id": None, "name": "Site visit", "type": "open", "source": "new"},
        {"id": _NEGOTIATION, "name": "Negotiation", "type": "open", "source": "existing"},
        {"id": str(uuid4()), "name": "Closed Won", "type": "won", "source": "added"},
        {"id": _CLOSED_LOST, "name": "Closed Lost", "type": "lost", "source": "added"},
    ],
}

_TASK_ID = str(uuid4())
_COMPANY_A = str(uuid4())
_COMPANY_B = str(uuid4())
#: The task as ``GET /crm/activities/{id}`` serves it: open, due 2026-11-30,
#: on the Acme AMC deal.
_TASK = {"id": _TASK_ID, "type": "task", "subject": "Send quote",
         "completed_at": None, "due_at": "2026-11-30T00:00:00+00:00",
         "deal_id": _DEAL_ID}


def _pipelines(call: dict) -> Any:
    """The pipeline routes of ``_responder`` (CRM-M3a)."""
    path, method, body = call["path"], call["method"], call["json"] or {}
    if path == "/crm/pipelines" and method == "GET":
        return [{"id": _PIPELINE_ID, "name": "Sales pipeline", "is_default": True,
                 "position": 0, "stages": []}]
    if path == "/crm/pipelines/preview" and method == "GET":
        return dict(_PLAN, name=call["params"].get("name") or _PLAN["name"])
    if path == "/crm/pipelines" and method == "POST":
        return {"id": str(uuid4()), "name": body.get("name"), "is_default": False,
                "position": 1, "stages": [
                    {"id": s.get("id") or str(uuid4()), "name": s["name"], "position": i,
                     "type": s["type"]} for i, s in enumerate(_PLAN["stages"])]}
    raise AssertionError(f"a tool reached an unexpected route: {method} {path}")


def _mapping(call: dict) -> Any:
    """The suggestion and analysis routes of ``_responder`` (P-3, task 3954)."""
    path, method = call["path"], call["method"]
    if path == "/crm/mapping/suggestions" and method == "GET":
        return _SUGGESTIONS
    if path.startswith("/crm/mapping/suggestions/") and method == "POST":
        return {"slot": "deal", "module": "Deals_X", "version": 3}
    if path == "/crm/analysis/status" and method == "GET":
        return {"run": None, "allowed": True}
    if path == "/crm/analysis/rerun" and method == "POST":
        return {"id": "a1", "state": "running", "started_at": "2026-11-25T10:00:00Z",
                "steps": {}, "outcome": None, "started": True}
    raise AssertionError(f"a tool reached an unexpected route: {method} {path}")


#: What :func:`_setup` gives for a call that is not a set-up call.
_NOT_SETUP = object()


def _setup(call: dict) -> Any:
    """The set-up routes of CRM-M2e: the writes of task 3951, and the mode,
    the count of a stage, the deletes and the order of task 3994, and the
    Field studio and the lead conversion map of task 3952."""
    path, method, body = call["path"], call["method"], call["json"] or {}
    # Task 3952: the Field studio and the lead conversion map.
    studio = studio_answer(call)
    if studio is not NOT_STUDIO:
        return studio
    # P-3f (task 3956): the business rules, the saved views and the digests.
    mine = rules_views_answer(call)
    if mine is not NOT_MINE:
        return mine
    # P-3g (task 3957): the records of the delete, the module and the deal.
    record = record_answer(call)
    if record is not NOT_RECORD:
        return record
    # P-3h (task 3958): the Zoho connection and the mirror sync.
    synced = sync_answer(call)
    if synced is not NOT_SYNC:
        return synced
    # P-3i (task 3959): the cutover, the settings and the record names.
    admin = setup_answer(call)
    if admin is not NOT_SETUP_ADMIN:
        return admin
    # CRM-M10 S10b (task 5352): the mode with forms on, and the form routes.
    form = form_answer(call)
    if form is not NOT_FORM:
        return form
    # CRX-1b (task 2734): the routes of the modules that a company makes.
    module = module_answer(call)
    if module is not NOT_MODULE:
        return module
    # CRX 10g-4 (task 7297): the quotes of a deal.
    quote = quote_answer(call)
    if quote is not NOT_QUOTE:
        return quote
    # CRX 10f-1 (task 6199): the products and their prices.
    price = price_answer(call)
    if price is not NOT_PRICE:
        return price
    if path.startswith(("/crm/statuses/", "/crm/lost-reasons")) and method in ("POST", "PATCH"):
        # CRM-M2e (task 3951): the set-up writes answer the row they wrote.
        made = path.rsplit("/", 1)[-1] if method == "PATCH" else str(uuid4())
        return {"id": made, **body}
    if path == "/crm/mode" and method == "GET":
        return {"mode": "native"}
    if path in ("/crm/deals", "/crm/leads") and method == "GET":
        return {"rows": [], "total": 0}
    if method == "DELETE" and path.startswith(("/crm/statuses/", "/crm/lost-reasons/")):
        return {"deleted": path.rsplit("/", 1)[-1]}
    if method == "PUT" and path.endswith("/order"):
        return list(_STATUSES)
    return _NOT_SETUP


#: CRM-M2f and CRM-M2i (task 3953): one field that goes to custom, and the
#: plan: version 1 superseded, 2 approved, 3 a draft on 2.
_FIELD_KEY = "Industry_Code"
_FIELD_MAP = {
    "entity": "deal", "profile_version": 4, "targets": [],
    "fields": [{"key": _FIELD_KEY, "label": "Industry code", "type": "text",
                "targets": ["next_step"]}],
    "rules": [],
}


def _item(field: str, column: str = "next_step") -> dict[str, Any]:
    return {"kind": "field", "entity": "deal", "field_api_name": field,
            "field_type": "text", "target_column": column, "profile_version": 4}


_PLANS: dict[str, dict[str, Any]] = {
    "1": {"version": 1, "state": "superseded", "rules": [_item("Region")]},
    "2": {"version": 2, "state": "approved", "based_on": 1, "rules": [_item(_FIELD_KEY)]},
    "3": {"version": 3, "state": "draft", "based_on": 2,
          "rules": [_item(_FIELD_KEY), _item("Segment", "description")]},
}


def _field_map(call: dict) -> Any:
    """The Field map and the plan routes of ``_responder`` (task 3953)."""
    path, method, body = call["path"], call["method"], call["json"] or {}
    if path == "/crm/field-rules" and method == "GET":
        return _FIELD_MAP
    if path == "/crm/field-rules" and method == "POST":
        return {"id": str(uuid4()), "status": "approved", **body}
    if path == "/crm/mapping/plans" and method == "GET":
        return {"approved": 2, "versions": list(_PLANS.values())}
    if path == "/crm/mapping/plans" and method == "POST":
        return {"version": 4, "state": "draft", "based_on": 2, "rules": []}
    if method == "GET":
        return _PLANS[path.rsplit("/", 1)[-1]]
    if method == "POST":
        return {"version": 4, "state": "approved", "based_on": 2, "rules": []}
    raise AssertionError(f"a tool reached an unexpected route: {method} {path}")


def _by_prefix(call: dict) -> Any:
    """The pipelines (CRM-M3a), the Field map and its plan (task 3953), and
    the suggestions and the analysis (P-3, task 3954)."""
    if call["path"].startswith("/crm/pipelines"):
        return _pipelines(call)
    if call["path"].startswith("/crm/setup/"):
        return _setup_routes(call)  # CRM-SET SET-1a (task 6263), defined below
    if call["path"].startswith(("/crm/field-rules", "/crm/mapping/plans")):
        return _field_map(call)
    if call["path"].startswith(("/crm/questions", "/crm/catalogue")):
        return _questions(call)  # CRM-M2h and P-3e (task 3955), defined below
    return _mapping(call)


def _setup_routes(call: dict) -> Any:
    """The two routes of a whole CRM setup (CRM-SET SET-1a, task 6263)."""
    path, method, body = call["path"], call["method"], call["json"] or {}
    if path == "/crm/setup/preview" and method == "GET":
        # CRM-SET SET-1a review round 1: the dry run that feeds the card.
        plan = json.loads(call["params"]["plan"])
        return {"pipelines": [
            {"name": p["name"], "kind": p.get("kind", "deal"), "planned": [],
             "stages": [{"name": st["name"], "type": st.get("type") or "open",
                         "source": "new", "probability": st.get("probability")}
                        for st in p["stages"]]}
            for p in plan["pipelines"]]}
    if path == "/crm/setup/apply" and method == "POST":
        # CRM-SET SET-1a (task 6263): the one apply of a whole setup.
        made = [{"id": str(uuid4()), "name": p["name"], "kind": p.get("kind", "deal"),
                 "stages": len(p["stages"])} for p in body.get("pipelines") or []]
        return {"change_set_id": str(uuid4()), "pipelines": made,
                "stages": sum(p["stages"] for p in made), "new_stages": 0,
                "changes": len(made), "undo_until": "2026-12-20T00:00:00+00:00"}
    raise AssertionError(f"a tool reached an unexpected route: {method} {path}")


def _responder(call: dict) -> Any:
    """The gateway, as far as these tools can tell.

    Raises on a route no tool should ever reach: a write tool that wanders is a
    failure this file should report, not a KeyError three asserts later.
    """
    path, method, body = call["path"], call["method"], call["json"] or {}
    if path == "/crm/statuses/deal" and method == "GET":
        return _STATUSES
    if path == "/crm/lost-reasons" and method == "GET":
        return _REASONS
    if path.startswith(("/crm/mapping/", "/crm/analysis/", "/crm/pipelines", "/crm/field-rules",
                        "/crm/questions", "/crm/catalogue", "/crm/setup/")):
        return _by_prefix(call)
    if path == f"/crm/deals/{_DEAL_ID}":
        return {**_DEAL, **body}
    if path == f"/crm/leads/{_LEAD_ID}" and method == "GET":
        return dict(_LEAD)
    if path == f"/crm/leads/{_LEAD_ID}/convert" and method == "POST":
        return {
            "lead": {**_LEAD, "converted_deal_id": _NEW_DEAL_ID},
            "deal": {"id": _NEW_DEAL_ID,
                     "name": (body.get("deal") or {}).get("name") or "Acme AMC"},
            "contact": {"id": _CONTACT_ID},
            "organization": {"id": _ORG_ID},
        }
    if path == f"/crm/activities/{_TASK_ID}":
        return {**_TASK, **body} if method == "PATCH" else dict(_TASK)
    if path == f"/crm/organizations/{_COMPANY_A}" and method == "GET":
        return {"id": _COMPANY_A, "name": "Alpha Pumps"}
    if path == f"/crm/organizations/{_COMPANY_B}" and method == "GET":
        return {"id": _COMPANY_B, "name": "Beta Valves"}
    if path.endswith("/activities") and method == "POST":
        return {"id": str(uuid4()), **body}
    if path == "/crm/leads" and method == "POST":
        return {**body, "id": _NEW_LEAD_ID, "owner_email": _USER}
    setup = _setup(call)
    if setup is not _NOT_SETUP:
        return setup
    if method == "PATCH" and path.count("/") == 3:
        return {"id": path.rsplit("/", 1)[-1], "name": "Acme AMC",
                "first_name": "Ravi", **body}
    if method == "GET" and path.count("/") == 3:
        # Any other single record — the read `log_activity` now makes so its
        # card can name what it is writing to. Carries every column
        # `_row_title` consults, so the title is well-defined per entity.
        return {"id": path.rsplit("/", 1)[-1], "name": "Acme AMC",
                "lead_name": "Ravi Menon", "first_name": "Ravi"}
    raise AssertionError(f"a tool reached an unexpected route: {method} {path}")


def _gateway(monkeypatch, responder: Any = _responder) -> list[dict]:
    return fake_gateway(_M, monkeypatch, responder, user=_USER)


#: Each write tool with arguments that would succeed. Used by every property
#: that holds for all four, so a fifth write tool cannot be added without
#: appearing here.
_CALLS: dict[str, Any] = {
    "create_lead": lambda: _M.create_lead(
        "Ravi Menon", email="ravi@acme.test",
        organization_name="Acme Industries",
    ),
    "update_deal_status": lambda: _M.update_deal_status(_DEAL_ID, "Negotiation"),
    "log_activity": lambda: _M.log_activity(
        "deals", _DEAL_ID, "call", "Intro call", body="Discussed the AMC",
    ),
    "convert_lead": lambda: _M.convert_lead(_LEAD_ID, deal_name="Acme AMC"),
    "crm_create_pipeline": lambda: _M.crm_create_pipeline(
        "AMC contracts", stages=["Site visit", "Negotiation"],
    ),
    # CRM-SET SET-1a (task 6263): a whole setup on one card.
    "crm_apply_setup": lambda: _M.crm_apply_setup([
        {"name": "AMC sales", "stages": ["Site visit", {"name": "Quote sent", "win_chance": 40}]},
        {"name": "Inbound", "kind": "lead", "stages": ["New enquiry"]},
    ]),
    "crm_update_record": lambda: _M.crm_update_record(
        "deals", _DEAL_ID,
        {"amount": 300000, "expected_close_date": "2026-12-31"},
    ),
    "crm_update_task": lambda: _M.crm_update_task(_TASK_ID, completed=True),
    "crm_edit_status": lambda: _M.crm_edit_status(
        "deal", "change", "Negotiation", new_name="Talks",
    ),
    "crm_edit_lost_reason": lambda: _M.crm_edit_lost_reason(
        "change", "Price", new_label="Too expensive",
    ),
    # CRM-M2f and CRM-M2i (task 3953): a field rule and the mapping plan.
    "crm_edit_field_rule": lambda: _M.crm_edit_field_rule(
        "add", "deals", "industry code", "next_step",
    ),
    "crm_draft_mapping_plan": lambda: _M.crm_draft_mapping_plan(
        [{"op": "put", "entity": "deals", "field_api_name": "Segment",
          "target_column": "description"}],
    ),
    "crm_approve_mapping_plan": lambda: _M.crm_approve_mapping_plan(3),
    "crm_restore_mapping_plan": lambda: _M.crm_restore_mapping_plan(1),
}

#: The one tool that needs nothing from the gateway before it can describe what
#: it is about to do — it is creating the record, so it already holds every
#: fact the card needs. It is held to a strictly stronger rule.
#:
#: ``log_activity`` used to be in here and was moved out under review: its card
#: named the note but not the record, so a wrong ``record_id`` produced a card
#: byte-identical to the correct call.
#:
#: ``crm_draft_mapping_plan`` (task 3953) joins it: a draft writes no rule,
#: and its card shows each change as the member gave it.
_NO_PRE_READ = ["create_lead", "crm_draft_mapping_plan"]

#: What the card must NAME, per tool: the record the write lands on. Not "a
#: card was shown" — *which record*, in words the approver can check against
#: what they asked for.
_CARD_MUST_NAME: dict[str, str] = {
    "create_lead": "Ravi Menon",       # the lead being created
    "update_deal_status": "Acme AMC",  # the deal being moved
    "log_activity": "Acme AMC",        # the record being written to
    "convert_lead": "Ravi Menon",      # the lead being converted
    "crm_create_pipeline": "AMC contracts",  # the pipeline being made
    "crm_apply_setup": "AMC sales",    # each pipeline of the setup
    "crm_update_record": "Acme AMC",   # the deal being edited
    "crm_update_task": "Send quote",   # the task being changed (its subject)
    "crm_edit_status": "Negotiation",  # the stage being changed
    "crm_edit_lost_reason": "Price",   # the lost reason being changed
    "crm_edit_field_rule": "Industry code",      # the field being mapped
    "crm_draft_mapping_plan": "«Segment»",       # the field of the change
    "crm_approve_mapping_plan": "«Segment»",     # the rule the approve adds
    "crm_restore_mapping_plan": "«Region»",      # the rule the restore brings back
}

# P-3 (task 3954): the two card writes of the suggestions of the field map and
# the AI analysis. Each reads before its card.
_SUGGESTIONS = {
    "suggestions": [{"slot": "deal", "version": 2, "module": "Deals_X",
                     "label": "Commercials", "records": 40, "targets": [], "stage": None}],
    "overlays": [],
}
_WRITE_TOOLS += ["crm_decide_suggestion", "crm_rerun_analysis"]
_CALLS["crm_decide_suggestion"] = lambda: _M.crm_decide_suggestion("approve", "deals")
_CALLS["crm_rerun_analysis"] = lambda: _M.crm_rerun_analysis()
_CARD_MUST_NAME["crm_decide_suggestion"] = "Commercials"  # the module being used
_CARD_MUST_NAME["crm_rerun_analysis"] = "AI analysis"     # the act itself

# CRM-M2h (task 3955): the three card writes of the setup questions. Each reads
# the open questions before its card.
_QUESTION = {
    "id": "purpose:Collection", "kind": "purpose", "module": "Collection",
    "label": "Collection", "part": "purpose", "reason": "open", "records": 12,
    "money": False, "why": "What is Collection?", "none": True, "other": True,
    "dismissible": True,
    "choices": [{"value": "payment_in", "label": "Payment received", "best": True}],
    "options": [{"value": "invoice", "label": "Invoice"}],
}


def _questions(call: dict) -> Any:
    """The routes of the setup questions (task 3955)."""
    path, method = call["path"], call["method"]
    if path == "/crm/questions" and method == "GET":
        # P-3e: with ``all``, one answer in use that an admin set.
        answered = [_ANSWERED] if (call["params"] or {}).get("all") else []
        return {"open": 1, "more": 0, "plan": 7, "shown": [_QUESTION], "answered": answered}
    if path == "/crm/questions/mine" and method == "GET":
        return {"choices": [{"id": "purpose:Collection", "question": "What is Collection?",
                             "value": "invoice", "label": "Invoice", "at": "2026-11-27"}]}
    if path == "/crm/catalogue" and method == "GET":
        return {"mode": "mirror", "entries": [
            {"module": "Fee_Receipts", "label": "Receipts", "kind": "module"},
            {"module": "Invoices", "label": "Invoices", "kind": "module"}]}
    if method == "DELETE" and path.endswith("/dismiss"):
        return {"id": path.split("/")[3], "dismissed": False}
    if method == "DELETE" and path.endswith("/mine"):
        return {"id": path.split("/")[3], "cleared": True}
    if method == "PUT" and path.startswith("/crm/catalogue/"):
        return {"module": path.rsplit("/", 1)[-1], "version": 9}
    body = call["json"] or {}
    if path == "/crm/questions/accept-best" and body.get("dry_run") is True:
        # The route's own dry run: what the batch applies, and no write.
        return {"dry_run": True, "version": None, "items": [
            {"id": _QUESTION["id"], "label": "Collection", "part": "purpose",
             "value": "payment_in", "value_label": "Payment received",
             "line": "Collection is now a payment received module."}]}
    if method == "POST":
        return {"id": _QUESTION["id"], "kind": "purpose", "version": 8, "dry_run": False,
                "items": []}
    raise AssertionError(f"a tool reached an unexpected route: {method} {path}")


_WRITE_TOOLS += ["crm_answer_setup_question", "crm_dismiss_question", "crm_accept_best_guesses"]
_CALLS["crm_answer_setup_question"] = lambda: _M.crm_answer_setup_question(
    "purpose:Collection", "Payment received")
_CALLS["crm_dismiss_question"] = lambda: _M.crm_dismiss_question("purpose:Collection")
_CALLS["crm_accept_best_guesses"] = lambda: _M.crm_accept_best_guesses()
_CARD_MUST_NAME["crm_answer_setup_question"] = "«Collection»"  # the module of the question
_CARD_MUST_NAME["crm_dismiss_question"] = "«Collection»"       # the module of the question
_CARD_MUST_NAME["crm_accept_best_guesses"] = "«Collection»"    # the module of each guess


# Task 3994: the two deletes and the order of the set-up. Each reads first.
_WRITE_TOOLS += ["crm_delete_status", "crm_delete_lost_reason", "crm_order_statuses"]
_CALLS["crm_delete_status"] = lambda: _M.crm_delete_status("deal", "Negotiation")
_CALLS["crm_delete_lost_reason"] = lambda: _M.crm_delete_lost_reason("Price")
_CALLS["crm_order_statuses"] = lambda: _M.crm_order_statuses(
    "deal", ["Negotiation", "Qualification", "Closed Lost"])
_CARD_MUST_NAME["crm_delete_status"] = "Negotiation"   # the stage being deleted
_CARD_MUST_NAME["crm_delete_lost_reason"] = "Price"    # the reason being deleted
_CARD_MUST_NAME["crm_order_statuses"] = "Negotiation → Qualification → Closed Lost"

# P-3e (task 3955): the Undo of a dismissal, the clear of a pick and the change
# of an answer in use. Each reads the server first, and its card names what it
# read: the label of the module, the pick and the new answer.
_ANSWERED = {
    "id": "purpose:Invoices", "kind": "purpose", "module": "Invoices",
    "label": "Invoices", "part": "purpose", "reason": "answered", "records": 3,
    "money": True, "why": "What is Invoices?", "none": True, "other": True,
    "dismissible": True, "current": "invoice", "by": "admin", "set_by": "Veena Rao",
    "choices": [], "options": [{"value": "invoice", "label": "Invoice"},
                               {"value": "payment_in", "label": "Payment received"}],
}
_WRITE_TOOLS += ["crm_undo_dismissal", "crm_clear_my_question_pick", "crm_change_setup_answer"]
_CALLS["crm_undo_dismissal"] = lambda: _M.crm_undo_dismissal("purpose:Fee_Receipts")
_CALLS["crm_clear_my_question_pick"] = lambda: _M.crm_clear_my_question_pick(
    "purpose:Collection")
_CALLS["crm_change_setup_answer"] = lambda: _M.crm_change_setup_answer(
    "purpose:Invoices", "Payment received")
_CARD_MUST_NAME["crm_undo_dismissal"] = "«Receipts»"         # the label from the catalogue
_CARD_MUST_NAME["crm_clear_my_question_pick"] = "«Invoice»"  # the pick from the server
_CARD_MUST_NAME["crm_change_setup_answer"] = "«Payment received»"  # the new answer


# Task 3952: the Field studio and the lead conversion map. Each reads first.
_WRITE_TOOLS += ["crm_edit_field", "crm_retire_field", "crm_edit_field_section",
                 "crm_delete_field_section", "crm_order_fields", "crm_map_conversion_field"]
_CALLS["crm_edit_field"] = lambda: _M.crm_edit_field("deals", "change", "Region", required=True)
_CALLS["crm_retire_field"] = lambda: _M.crm_retire_field("deals", "Next note")
_CALLS["crm_edit_field_section"] = lambda: _M.crm_edit_field_section(
    "deals", "rename", "More", new_label="Extra")
_CALLS["crm_delete_field_section"] = lambda: _M.crm_delete_field_section("deals", "More")
_CALLS["crm_order_fields"] = lambda: _M.crm_order_fields("deals", [
    {"section": "More", "fields": ["Region"]},
    {"section": "Main", "fields": ["Amount", "Deal name"]},
    {"section": "none", "fields": ["Next note"]}])
_CALLS["crm_map_conversion_field"] = lambda: _M.crm_map_conversion_field(
    "Region", "deal", "Zone")
_CARD_MUST_NAME["crm_edit_field"] = "«Region»"          # the field being changed
_CARD_MUST_NAME["crm_retire_field"] = "«Next note»"     # the field being retired
_CARD_MUST_NAME["crm_edit_field_section"] = "«More» → «Extra»"
_CARD_MUST_NAME["crm_delete_field_section"] = "«More»"  # the section being deleted
_CARD_MUST_NAME["crm_order_fields"] = "«Main»: «Amount» → «Deal name»"
_CARD_MUST_NAME["crm_map_conversion_field"] = "«Zone»"  # the new target of the cell


# P-3f (task 3956): a business rule and a saved view. Each reads first.
_WRITE_TOOLS += ["crm_edit_rule", "crm_delete_rule", "crm_edit_view", "crm_delete_view"]
_CALLS["crm_edit_rule"] = lambda: said("save this for all: amounts are in lakh",
                                       lambda: _M.crm_edit_rule("add", "Amounts are in lakh",
                                                                scope="org"))
_CALLS["crm_delete_rule"] = lambda: _M.crm_delete_rule("all-amounts-net-of-gst")
_CALLS["crm_edit_view"] = lambda: _M.crm_edit_view("change", "deals", "Big pumps",
                                                   search="valve")
_CALLS["crm_delete_view"] = lambda: _M.crm_delete_view("deals", "Big pumps")
_CARD_MUST_NAME["crm_edit_rule"] = "«Amounts are in lakh»"        # the new rule
_CARD_MUST_NAME["crm_delete_rule"] = "«All amounts net of GST»"   # the rule that goes
_CARD_MUST_NAME["crm_edit_view"] = "search: «pump» → search: «valve»"
_CARD_MUST_NAME["crm_delete_view"] = "«Big pumps»"                # the view that goes


# P-3g (task 3957): the records. Each reads first.
_WRITE_TOOLS += ["crm_delete_record", "crm_update_module_record", "crm_add_deal_contact",
                 "crm_remove_deal_contact"]
_CALLS["crm_delete_record"] = lambda: _M.crm_delete_record("deals", rf.DEAL)
_CALLS["crm_update_module_record"] = lambda: _M.crm_update_module_record(
    "Products", rf.PRODUCT, fields={"Region": "North"})
_CALLS["crm_add_deal_contact"] = lambda: _M.crm_add_deal_contact(rf.DEAL, rf.ASHA)
_CALLS["crm_remove_deal_contact"] = lambda: _M.crm_remove_deal_contact(rf.DEAL, rf.RAVI)
_CARD_MUST_NAME["crm_delete_record"] = "«Acme pumps AMC»"         # the deal that goes
_CARD_MUST_NAME["crm_update_module_record"] = "«South» → «North»"
_CARD_MUST_NAME["crm_add_deal_contact"] = "«Asha Iyer»"           # the contact who joins
_CARD_MUST_NAME["crm_remove_deal_contact"] = "«Ravi K»"           # the contact who goes


# P-3h (task 3958): Sync now and the hold of one module. Each reads the health first.
_WRITE_TOOLS += ["crm_sync_now", "crm_set_module_sync"]
_CALLS["crm_sync_now"] = lambda: _M.crm_sync_now()
_CALLS["crm_set_module_sync"] = lambda: _M.crm_set_module_sync("Invoices", True)
_CARD_MUST_NAME["crm_sync_now"] = "1200 of 5000 used in the last 24 hours"  # the credits
_CARD_MUST_NAME["crm_set_module_sync"] = "the module «Invoices»"   # the module that changes


# P-3i (task 3959): the rename of a record type. It reads the settings first.
_WRITE_TOOLS += ["crm_rename_records"]
_CALLS["crm_rename_records"] = lambda: said(
    "rename deals to Projects", lambda: _M.crm_rename_records("deals", "Projects"))
_CARD_MUST_NAME["crm_rename_records"] = "«Projects»"               # the new name


# CRM-M10 S10b (task 5352): the seven writes of the web forms. Each reads the
# mode and the form first. WF-6a (task 5905): a write of a DRAFT form shows no
# card in a clear chat with a member. These tests bind no run, so the gate
# fails closed and each one shows its card. The free half is in
# ``test_crm_form_write_tools.py``.
_FORM_WRITES = ["crm_create_form", "crm_update_form", "crm_pause_form", "crm_publish_form",
                "crm_close_form", "crm_new_form_link", "crm_delete_form"]
_WRITE_TOOLS += _FORM_WRITES
_CALLS["crm_create_form"] = lambda: _M.crm_create_form("Webinar sign-up", [
    {"key": "email", "label": "Work email", "type": "email", "required": True,
     "maps_to": {"target_id": "lead", "field_key": "email"}}])
_CALLS["crm_update_form"] = lambda: _M.crm_update_form(_FORM_ID, {"name": "Demo requests"})
_CALLS["crm_pause_form"] = lambda: _M.crm_pause_form(_FORM_ID)
_CALLS["crm_publish_form"] = lambda: _M.crm_publish_form("Demo request")
_CALLS["crm_close_form"] = lambda: _M.crm_close_form(_FORM_ID)
_CALLS["crm_new_form_link"] = lambda: _M.crm_new_form_link(_FORM_ID)
_CALLS["crm_delete_form"] = lambda: _M.crm_delete_form(_FORM_ID)
_CARD_MUST_NAME["crm_create_form"] = "«Work email»"                  # each field, whole
_CARD_MUST_NAME["crm_update_form"] = "«Demo request» → «Demo requests»"
_CARD_MUST_NAME["crm_pause_form"] = "«Demo request»"                 # the form that pauses
_CARD_MUST_NAME["crm_publish_form"] = "The public link takes posts from now on."
_CARD_MUST_NAME["crm_close_form"] = "It cannot open again."
_CARD_MUST_NAME["crm_new_form_link"] = "Each pasted code and each printed QR stops at once."
_CARD_MUST_NAME["crm_delete_form"] = "The submissions stay."


def test_the_call_table_covers_every_write_tool() -> None:
    annotations = pytest.importorskip("acb_skills.tool_annotations")
    declared = {
        fn.__name__ for fn in _M._TOOLS
        if (annotations.TOOL_ANNOTATIONS.get(fn.__name__) or {}).get("destructive")
    }
    assert set(_CALLS) == declared == set(_WRITE_TOOLS)


# ── 1. Denied ⇒ nothing was written ─────────────────────────────────────────

@pytest.mark.parametrize("tool", _WRITE_TOOLS)
async def test_a_denied_confirmation_writes_nothing(tool: str, monkeypatch) -> None:
    """The gate, from the user's side: they said no, so nothing happened."""
    asked = deny(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _CALLS[tool]()
    # HRD-7: the words of a declined card, from the one table.
    assert out.startswith("Declined:"), f"{tool} did not say it was declined: {out}"
    assert writes(calls) == [], (
        f"{tool} mutated the CRM after the user declined: "
        f"{[(c['method'], c['path']) for c in writes(calls)]}"
    )
    assert len(asked) == 1, f"{tool} showed {len(asked)} confirmation cards"


@pytest.mark.parametrize("tool", _NO_PRE_READ)
async def test_a_denied_confirmation_costs_no_gateway_call_at_all(
    tool: str, monkeypatch,
) -> None:
    """The strict form, for the two tools that owe nothing to a pre-read.

    Kept separate from the test above rather than merged into it: collapsing
    them would either weaken these two to "no writes" or falsely accuse the
    other two of a violation they cannot avoid, and both losses are silent.
    """
    deny(monkeypatch)
    calls = _gateway(monkeypatch)
    await _CALLS[tool]()
    assert calls == [], f"{tool} called the gateway before it had consent: {calls}"


@pytest.mark.parametrize("tool", _WRITE_TOOLS)
async def test_everything_read_before_the_confirmation_is_a_read(
    tool: str, monkeypatch,
) -> None:
    """The general invariant behind both tests above, stated once.

    Whatever a tool does before the card goes up, it is a GET. This is what
    makes "reads may precede the confirmation" a bounded allowance rather than
    a loophole big enough to walk a POST through.
    """
    before: list[dict] = []
    calls = _gateway(monkeypatch)

    async def _snapshot(**_kw: Any) -> bool:
        before.extend(calls)
        return False

    import acb_skills.ask_tools as ask_tools
    monkeypatch.setattr(ask_tools, "request_confirmation", _snapshot)
    await _CALLS[tool]()
    # A read is a GET, or the one dry run of a batch (``is_read``, task 3955).
    assert all(is_read(c) for c in before), (
        f"{tool} issued {[(c['method'], c['path']) for c in before if not is_read(c)]} "
        "before anybody approved anything"
    )


# ── 2. No channel ⇒ denied (the real function, not a stub) ──────────────────

@pytest.mark.parametrize("tool", _WRITE_TOOLS)
async def test_a_non_interactive_run_writes_nothing(tool: str, monkeypatch) -> None:
    """Fail-closed, against the REAL ``request_confirmation``.

    Nothing is patched over the gate here. With no ``_active_run_queue`` and no
    relay thread — which is every automated run, and this test process — it
    falls through to ``non_interactive_default``, whose default is ``"deny"``.
    A tool that passed ``"approve"`` would silently write the live CRM from an
    unattended run; that is the failure this test is for, and a stub returning
    False could never see it.
    """
    calls = _gateway(monkeypatch)
    out = await _CALLS[tool]()
    # HRD-7: no card could show, in the words of the one table.
    assert out.startswith("Not shown:"), f"{tool} proceeded unattended: {out}"
    assert writes(calls) == [], f"{tool} wrote the CRM with nobody in the loop"


def test_no_call_in_the_module_opts_out_of_failing_closed() -> None:
    """Structural, in the spirit of the path guard: assert the ABSENCE.

    ``non_interactive_default="approve"`` is a legitimate per-call opt-out for
    reversible actions, so nothing stops one being added here later — except
    this. It fires on the keyword being passed AT ALL, not on the value being
    "approve": a CRM write has no business making that decision explicitly,
    and pinning the argument rather than the value means the mutant does not
    get to pick a spelling ("Approve", " approve") the fence does not know.
    """
    offenders: list[str] = []
    for node in ast.walk(ast.parse(agent_source())):
        if not isinstance(node, ast.Call):
            continue
        for keyword in node.keywords:
            if keyword.arg == "non_interactive_default":
                offenders.append(f"line {node.lineno}")
    assert offenders == [], (
        "a CRM write tool opts out of failing closed at "
        f"{offenders}. That opt-out is for reversible actions; a CRM row is "
        "born zoho_dirty and queues for the live tenant (D-CRM-9)."
    )


def _tool_def(name: str) -> ast.AsyncFunctionDef:
    for node in ast.walk(ast.parse(agent_source())):
        if isinstance(node, ast.AsyncFunctionDef) and node.name == name:
            return node
    raise AssertionError(f"{name} is not defined in the agent module")


def _call_lines(fn: ast.AST, names: set[str]) -> list[int]:
    found = []
    for node in ast.walk(fn):
        if not isinstance(node, ast.Call):
            continue
        ident = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
        if ident in names:
            found.append(node.lineno)
    return sorted(found)


@pytest.mark.parametrize("tool", _WRITE_TOOLS)
def test_the_confirmation_is_asked_for_before_the_write_is_issued(tool: str) -> None:
    """Source order, not just runtime behaviour.

    The behavioural tests above can only observe the paths they exercise; this
    one reads the function. A tool whose confirmation sits after the ``_post``
    — or on a branch that some argument combination skips — fails here.
    """
    fn = _tool_def(tool)
    confirmations = _call_lines(fn, {"request_confirmation"})
    # CRM-M10 S10b (task 5352): crm_delete_form sends its DELETE through
    # ``_request`` itself, because the route answers 204 with no body.
    # CRX 10g-4 (task 7297): crm_make_quote sends its write through ``_send_quote``, which
    # sends it once more after a lost answer. Its ``dry_run`` goes through ``_quote_look``.
    mutations = _call_lines(
        fn, {"_post", "_patch", "_delete", "_put", "_request", "_send_quote"})
    assert confirmations, f"{tool} never asks for confirmation"
    assert mutations, f"{tool} issues no write at all — is it still a write tool?"
    assert min(confirmations) < min(mutations), (
        f"{tool} writes at line {min(mutations)} but only confirms at "
        f"{min(confirmations)}"
    )


# ── 2a. The card identifies WHAT is being written ───────────────────────────
#
# Distinct from "a card was shown", which is all the tests above check. A
# confirmation the approver cannot check is a formality: the model chooses the
# record id, `search_crm` routinely returns several deals whose names differ by
# one word, and if it picks the wrong one the approver's only defence is that
# the card says which record this lands on.

@pytest.mark.parametrize("tool", _WRITE_TOOLS)
async def test_the_card_names_the_record_being_written_to(
    tool: str, monkeypatch,
) -> None:
    """The card must be DIFFERENT for a different target.

    ``log_activity`` shipped failing this: its card carried the type, the
    subject and the body — every one of which comes from the same turn of
    conversation — so logging "Discussed the AMC" against the wrong Acme deal
    produced a card byte-identical to the right call. There is no delete tool
    to take that note back, and by D-CRM-9 it is queued for the live Zoho
    tenant by the time anybody notices.
    """
    cards = approve(monkeypatch)
    _gateway(monkeypatch)
    await _CALLS[tool]()

    assert len(cards) == 1
    shown = " · ".join(
        str(cards[0].get(field) or "")
        for field in ("title", "detail", "context")
    )
    assert _CARD_MUST_NAME[tool] in shown, (
        f"{tool}'s confirmation card never names the record it writes to — "
        f"the approver has nothing to check. Card was: {cards[0]}"
    )


async def test_two_similar_records_produce_two_different_cards(
    monkeypatch,
) -> None:
    """The property behind the test above, stated as the failure it prevents:
    the same note against a different deal must not look the same."""
    other_id = str(uuid4())

    def _two_deals(call: dict) -> Any:
        if call["path"] == f"/crm/deals/{other_id}":
            return {**_DEAL, "id": other_id, "name": "Acme AMC — Bengaluru"}
        if call["path"] == f"/crm/deals/{other_id}/activities":
            return {"id": str(uuid4()), **(call["json"] or {})}
        return _responder(call)

    cards = approve(monkeypatch)
    _gateway(monkeypatch, _two_deals)
    await _M.log_activity("deals", _DEAL_ID, "note", "Agreed the price")
    await _M.log_activity("deals", other_id, "note", "Agreed the price")

    assert cards[0] != cards[1], (
        "the same note on two different deals produced identical cards"
    )
    assert "Bengaluru" in str(cards[1])


# ── 2b. The card body fits, and says so when it does not ────────────────────

async def test_a_long_body_keeps_the_zoho_note_and_admits_the_truncation(
    monkeypatch,
) -> None:
    """``request_confirmation`` clips ``context`` at 4000 characters.

    With the Zoho note appended LAST, a 4KB note body pushed it off the end —
    so the one card that most needed the "this leaves for the live tenant"
    warning was the one that silently dropped it, and the card stopped
    matching the wire with nothing on screen to say so. The fixed line now
    goes first and the payload is budgeted under it.
    """
    body = "x" * 5000
    approve(monkeypatch)
    calls = _gateway(monkeypatch)
    cards = approve(monkeypatch)
    await _M.log_activity("deals", _DEAL_ID, "note", "Long one", body=body)

    context = cards[0]["context"]
    assert len(context) <= _M._CARD_CONTEXT_LIMIT, (
        "the card body would be clipped by request_confirmation itself, which "
        "is the truncation nobody can see"
    )
    assert _M._ZOHO_NOTE in context, "the Zoho warning was dropped"
    assert _M._TRUNCATED in context, "the card was cut without saying so"
    # The WIRE keeps everything: the truncation is a display budget, never a
    # quiet edit to what gets written.
    assert calls[-1]["json"]["body"] == body


async def test_a_short_body_is_shown_whole_with_no_marker(monkeypatch) -> None:
    cards = approve(monkeypatch)
    _gateway(monkeypatch)
    await _M.log_activity("deals", _DEAL_ID, "note", "Short", body="all of it")

    context = cards[0]["context"]
    assert "all of it" in context
    assert _M._TRUNCATED not in context
    assert context.startswith(_M._ZOHO_NOTE)


# ── 2c. A name that matches two rows is a question, not a coin toss ─────────
#
# Postgres UNIQUE is case-SENSITIVE, and the Zoho importer's `ensure_status`
# mints unseen lanes by name — so "Closed Won" and "Closed won" can coexist
# without anybody having decided to create both. A case-insensitive lookup that
# takes the first hit moves the deal into whichever the query happened to order
# first, which is a silent wrong answer of exactly the class this agent's path
# and verb guards exist to refuse.

_AMBIGUOUS_STATUSES = [
    *_STATUSES,
    {"id": str(uuid4()), "name": "negotiation", "type": "open",
     "probability": 55},
]
_AMBIGUOUS_REASONS = [*_REASONS, {"id": str(uuid4()), "label": "price",
                                  "position": 30}]


def _ambiguous(call: dict) -> Any:
    if call["path"] == "/crm/statuses/deal":
        return _AMBIGUOUS_STATUSES
    if call["path"] == "/crm/lost-reasons":
        return _AMBIGUOUS_REASONS
    return _responder(call)


async def test_an_ambiguous_stage_name_is_refused_naming_both(
    monkeypatch,
) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, _ambiguous)
    out = await _M.update_deal_status(_DEAL_ID, "Negotiation")

    assert writes(calls) == [], "a deal was moved into a lane nobody named"
    assert cards == [], "an ambiguous move was put in front of a human as if settled"
    # Quoted, because the two candidates differ by nothing but casing and an
    # unquoted list reads like the same word printed twice.
    assert "'Negotiation'" in out and "'negotiation'" in out


async def test_an_ambiguous_lost_reason_is_refused_naming_both(
    monkeypatch,
) -> None:
    approve(monkeypatch)
    calls = _gateway(monkeypatch, _ambiguous)
    out = await _M.update_deal_status(
        _DEAL_ID, "Closed Lost", lost_reason="Price",
    )

    assert writes(calls) == []
    assert "'Price'" in out and "'price'" in out


async def test_an_unambiguous_name_still_resolves_against_the_same_reader(
    monkeypatch,
) -> None:
    """The other direction: refusing a genuine duplicate must not refuse the
    ordinary case, which is the failure mode that gets a guard deleted."""
    approve(monkeypatch)
    calls = _gateway(monkeypatch, _ambiguous)
    await _M.update_deal_status(_DEAL_ID, "Qualification")
    assert calls[-1]["method"] == "PATCH"
    assert calls[-1]["json"] == {"status_id": _QUALIFICATION}


# ── 3. Approved ⇒ exactly the intended request ──────────────────────────────

async def test_create_lead_posts_the_lead_and_says_who_owns_it(monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _CALLS["create_lead"]()

    assert [(c["method"], c["path"]) for c in calls] == [("POST", "/crm/leads")]
    assert calls[0]["json"] == {
        "lead_name": "Ravi Menon",
        "source": "agent",
        "email": "ravi@acme.test",
        "organization_name": "Acme Industries",
    }
    assert _NEW_LEAD_ID in out and "Ravi Menon" in out
    # The card names the lead — the person approving must be able to tell what
    # they are approving without opening the CRM.
    assert "Ravi Menon" in cards[0]["detail"]


def test_create_lead_takes_no_owner_email_argument() -> None:
    """The identity argument that is not there.

    ``create_record`` already defaults ``owner_email`` to the acting user
    server-side, so surfacing it here would add an LLM-filled identity field
    whose only power is to attribute a lead to somebody who never asked for it
    — the same control class as ``_record_uuid``. If a tool ever needs to
    surface ownership, it reads it back; it does not write it.
    """
    params = set(inspect.signature(_M.create_lead).parameters)
    assert "owner_email" not in params
    assert "owner" not in params


async def test_create_lead_never_sends_an_owner(monkeypatch) -> None:
    approve(monkeypatch)
    calls = _gateway(monkeypatch)
    await _M.create_lead("Ravi Menon")
    assert "owner_email" not in (calls[0]["json"] or {})


async def test_create_lead_refuses_a_nameless_lead_without_asking(
    monkeypatch,
) -> None:
    """A tool that cannot succeed should not spend somebody's attention on a
    card first."""
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.create_lead("   ")
    assert "needs a name" in out
    assert calls == [] and cards == []


async def test_update_deal_status_resolves_the_stage_by_name(monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.update_deal_status(_DEAL_ID, "negotiation")

    assert [(c["method"], c["path"]) for c in calls] == [
        ("GET", f"/crm/deals/{_DEAL_ID}"),
        ("GET", "/crm/statuses/deal"),
        ("PATCH", f"/crm/deals/{_DEAL_ID}"),
    ]
    # The id never came from the model: it came from the vocabulary read.
    assert calls[-1]["json"] == {"status_id": _NEGOTIATION}
    # The card shows the RESOLVED lane, spelled the way the board spells it.
    assert "Negotiation" in cards[0]["title"]
    assert "Acme AMC" in cards[0]["detail"]
    assert "Acme AMC" in out and "Negotiation" in out


async def test_an_unknown_stage_is_refused_with_the_real_lane_names(
    monkeypatch,
) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.update_deal_status(_DEAL_ID, "Nearly Closed")

    assert writes(calls) == []
    assert cards == [], "a stage that does not exist was put in front of a human"
    assert "Nearly Closed" in out
    for lane in ("Qualification", "Negotiation", "Closed Lost"):
        assert lane in out, f"the refusal does not name {lane}"


async def test_moving_to_a_lost_stage_needs_a_lost_reason(monkeypatch) -> None:
    """The 422 the demo would otherwise hit on "close this as lost".

    ``_resolve_status``/``apply_status_transition`` refuse a lost-type target
    with no ``lost_reason_id``. Answering that here — with the list of reasons
    that exist — is the difference between "I can't, here are the options" and
    a relayed error the model will retry verbatim.
    """
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.update_deal_status(_DEAL_ID, "Closed Lost")

    assert writes(calls) == []
    assert cards == []
    assert "Price" in out and "Chose a competitor" in out


async def test_an_unknown_lost_reason_is_refused_never_invented(
    monkeypatch,
) -> None:
    approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.update_deal_status(
        _DEAL_ID, "Closed Lost", lost_reason="They ghosted us",
    )

    assert writes(calls) == [], "a lost reason was invented rather than refused"
    assert "They ghosted us" in out and "Price" in out


async def test_a_lost_move_sends_the_resolved_reason_id(monkeypatch) -> None:
    approve(monkeypatch)
    calls = _gateway(monkeypatch)
    await _M.update_deal_status(_DEAL_ID, "Closed Lost", lost_reason="price")

    assert calls[-1]["method"] == "PATCH"
    assert calls[-1]["json"] == {
        "status_id": _CLOSED_LOST, "lost_reason_id": _REASON_PRICE,
    }


async def test_the_vocabulary_is_only_ever_read(monkeypatch) -> None:
    """Ruling 2's second half: never create a reason (or a stage) to make a
    call succeed. Asserted over every lost-stage path, including the ones that
    refuse — the tempting place to "helpfully" mint the missing row."""
    approve(monkeypatch)
    calls = _gateway(monkeypatch)
    await _M.update_deal_status(_DEAL_ID, "Closed Lost")
    await _M.update_deal_status(_DEAL_ID, "Closed Lost", lost_reason="nope")
    await _M.update_deal_status(_DEAL_ID, "Closed Lost", lost_reason="Price")

    for call in calls:
        if call["path"] in ("/crm/lost-reasons", "/crm/statuses/deal"):
            assert call["method"] == "GET", (
                f"the agent wrote the CRM's vocabulary: {call['method']} "
                f"{call['path']}"
            )


async def test_log_activity_posts_to_the_records_own_activities_route(
    monkeypatch,
) -> None:
    approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _CALLS["log_activity"]()

    assert [(c["method"], c["path"]) for c in calls] == [
        ("GET", f"/crm/deals/{_DEAL_ID}"),
        ("POST", f"/crm/deals/{_DEAL_ID}/activities"),
    ]
    assert calls[-1]["json"] == {
        "type": "call", "subject": "Intro call", "body": "Discussed the AMC",
    }
    assert "Intro call" in out and "Acme AMC" in out


@pytest.mark.parametrize("kind", ["note", "call", "meeting", "task"])
async def test_every_loggable_type_is_accepted(kind: str, monkeypatch) -> None:
    approve(monkeypatch)
    calls = _gateway(monkeypatch)
    await _M.log_activity("deals", _DEAL_ID, kind, "Something happened")
    assert calls[-1]["json"]["type"] == kind


@pytest.mark.parametrize("kind", ["status_change", "system", "email", "delete"])
async def test_a_type_the_platform_owns_is_refused_before_the_card(
    kind: str, monkeypatch,
) -> None:
    """``status_change`` is written by the pipeline. A hand-written one is a
    funnel event with no transition behind it — the route 422s, and relaying
    that 422 teaches the model less than naming the four types it may use."""
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.log_activity("deals", _DEAL_ID, kind, "Subject")
    assert calls == [] and cards == []
    assert "note" in out and "call" in out


@pytest.mark.parametrize("kind", ["", "   ", "NOTE"])
async def test_an_unstated_type_is_a_note_rather_than_a_refusal(
    kind: str, monkeypatch,
) -> None:
    """"Log that I called them" arrives with a type; "log this" often does not,
    and a note is the honest default for it. Refusing here would trade a
    correct entry for a round trip that teaches nothing."""
    approve(monkeypatch)
    calls = _gateway(monkeypatch)
    await _M.log_activity("deals", _DEAL_ID, kind, "Subject")
    assert calls[-1]["json"]["type"] == "note"


async def test_log_activity_reaches_every_entity(monkeypatch) -> None:
    """Both path segments are validated, and both are interpolated — this is
    the tool the extended AST fence was written for."""
    approve(monkeypatch)
    calls = _gateway(monkeypatch)
    for entity, slug in (("lead", "leads"), ("deal", "deals"),
                         ("contact", "contacts"), ("company", "organizations")):
        record = _DEAL_ID
        await _M.log_activity(entity, record, "note", "Noted")
        assert calls[-1]["path"] == f"/crm/{slug}/{record}/activities"


async def test_convert_lead_posts_the_deal_overrides_and_reports_the_new_ids(
    monkeypatch,
) -> None:
    approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.convert_lead(
        _LEAD_ID, deal_name="Acme AMC", amount=250000, expected_close_date="2026-09-30",
    )

    assert [(c["method"], c["path"]) for c in calls] == [
        ("GET", f"/crm/leads/{_LEAD_ID}"),
        ("POST", f"/crm/leads/{_LEAD_ID}/convert"),
    ]
    assert calls[-1]["json"] == {
        "deal": {"name": "Acme AMC", "amount": 250000.0,
                 "expected_close_date": "2026-09-30"},
    }
    assert _NEW_DEAL_ID in out and _CONTACT_ID in out and _ORG_ID in out


async def test_convert_lead_with_no_overrides_sends_an_empty_body(
    monkeypatch,
) -> None:
    """``/convert`` takes an optional body; "work it out" is a real request and
    must not become ``{"deal": {}}``, which would be a caller asserting empty
    overrides rather than none."""
    approve(monkeypatch)
    calls = _gateway(monkeypatch)
    await _M.convert_lead(_LEAD_ID)
    assert calls[-1]["json"] == {}


async def test_an_already_converted_lead_is_refused_and_points_at_its_deal(
    monkeypatch,
) -> None:
    """§8 B6 — the guard keys on ``converted_deal_id``."""
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, lambda _c: {
        **_LEAD, "converted_at": "2026-08-01T10:00:00Z",
        "converted_deal_id": _NEW_DEAL_ID,
    })
    out = await _M.convert_lead(_LEAD_ID)

    assert writes(calls) == [], "a second deal was minted from one lead"
    assert cards == [], "a doomed conversion was put in front of a human"
    assert _NEW_DEAL_ID in out


async def test_a_lead_whose_deal_was_deleted_is_convertible_again(
    monkeypatch,
) -> None:
    """The other half of B6, and the reason the key matters.

    Deleting the deal SET-NULLs ``converted_deal_id`` while ``converted_at``
    survives as history. A guard reading the timestamp would strand this lead
    as permanently un-convertible — invisible in the lead list (it hides
    converted leads) and unreachable through the only tool that could fix it.
    """
    approve(monkeypatch)
    calls = _gateway(monkeypatch, lambda call: (
        {**_LEAD, "converted_at": "2026-08-01T10:00:00Z",
         "converted_deal_id": None}
        if call["method"] == "GET" else _responder(call)
    ))
    out = await _M.convert_lead(_LEAD_ID)

    assert [c["method"] for c in calls] == ["GET", "POST"]
    assert _NEW_DEAL_ID in out


# ── 4. Identity and path guards, on the write paths ─────────────────────────

@pytest.mark.parametrize("tool", _WRITE_TOOLS)
async def test_the_write_itself_carries_the_acting_user(
    tool: str, monkeypatch,
) -> None:
    """A bearer with no ``X-User-Email`` is read as the platform acting as
    itself and granted SERVICE_ACCESS (``acb_auth/deps.py`` §1b). On a read
    that is scope escape; on a write it is an unattributable row in shared
    team data."""
    approve(monkeypatch)
    calls = _gateway(monkeypatch)
    await _CALLS[tool]()
    mutations = writes(calls)
    assert mutations, f"{tool} issued no write"
    for call in mutations:
        assert call["headers"]["X-User-Email"] == _USER
        assert call["headers"]["Authorization"] == f"Bearer {_INTERNAL}"


@pytest.mark.parametrize(
    "bad",
    ["../../admin/members", "x/../../../email/messages", "ACME-123", "",
     "..%2F..%2Fadmin%2Fmembers"],
)
@pytest.mark.parametrize(
    "tool", ["update_deal_status", "log_activity", "convert_lead"],
)
async def test_a_bad_record_id_never_reaches_the_gateway_or_a_human(
    tool: str, bad: str, monkeypatch,
) -> None:
    """The read half's hole, pointed at a write: httpx removes ``..`` segments
    before the request leaves, so an unvalidated id turned the tool into a
    general authenticated client against the whole gateway — with a body
    attached, on this half."""
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    invoke = {
        "update_deal_status": lambda: _M.update_deal_status(bad, "Negotiation"),
        "log_activity": lambda: _M.log_activity("deals", bad, "note", "x"),
        "convert_lead": lambda: _M.convert_lead(bad),
    }[tool]
    with pytest.raises(RuntimeError, match="Invalid CRM record id"):
        await invoke()
    assert calls == [] and cards == []


async def test_an_unknown_entity_never_reaches_the_gateway_or_a_human(
    monkeypatch,
) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    with pytest.raises(RuntimeError, match="Unknown CRM record type"):
        await _M.log_activity("invoices", _DEAL_ID, "note", "x")
    assert calls == [] and cards == []


# ── Mirror mode (WS-53 CRM-Z6) ──────────────────────────────────────────────

class _MirrorRefusingClient(FakeClient):
    """The gateway in Mirror mode: every write answers 409 with a coded detail."""

    async def request(self, method: str, url: str, **kwargs: Any) -> FakeResponse:
        resp = await super().request(method, url, **kwargs)
        if method.upper() == "GET":
            return resp
        code = "mirror_mode_create" if url.endswith("/crm/leads") else "mirrored_record"
        return FakeResponse(
            {"detail": {"code": code, "message": "This record comes from Zoho."}},
            status_code=409,
        )


@pytest.mark.parametrize("tool", ["create_lead", "update_deal_status", "convert_lead"])
async def test_a_mirror_mode_refusal_comes_back_as_a_message(monkeypatch, tool) -> None:
    approve(monkeypatch)
    fake_gateway(_M, monkeypatch, _responder, user=_USER,
                 client_class=_MirrorRefusingClient)
    out = await _CALLS[tool]()  # must return text, not raise
    assert "Nothing was changed" in out
    assert "Zoho" in out and "read-only" in out


async def test_log_activity_relays_a_mirror_mode_refusal(monkeypatch) -> None:
    approve(monkeypatch)
    fake_gateway(_M, monkeypatch, _responder, user=_USER,
                 client_class=_MirrorRefusingClient)
    out = await _CALLS["log_activity"]()
    assert "Nothing was changed" in out and "read-only" in out


# ── WS-CRM CRM-M3a: a new pipeline ──────────────────────────────────────────


async def test_the_pipeline_tool_reads_the_plan_and_posts_the_same_body(monkeypatch) -> None:
    """The card shows the gateway's plan, in order, and Apply sends the body
    that the plan read. The read is a GET, before the card."""
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_create_pipeline("AMC contracts", stages=["Site visit", "Negotiation"])
    assert [(c["method"], c["path"]) for c in calls] == [
        ("GET", "/crm/pipelines/preview"), ("POST", "/crm/pipelines")]
    sent = calls[1]["json"]
    # The card's plan goes with the create, so a plan that changed is refused.
    assert sent == {"name": "AMC contracts",
                    "stages": [{"name": "Site visit"}, {"name": "Negotiation"}],
                    "planned": [stage["id"] for stage in _PLAN["stages"]]}
    assert json.loads(calls[0]["params"]["stages"]) == sent["stages"]
    assert "planned" not in calls[0]["params"], "the preview reads only the request"
    assert calls[0]["params"]["name"] == "AMC contracts"
    context = cards[0]["context"]
    order = [context.index(name) for name in
             ("Site visit", "Negotiation", "Closed Won", "Closed Lost")]
    assert order == sorted(order), context
    assert "added, so that a deal can close" in context
    assert "starts from: new" in context
    assert "Created the pipeline AMC contracts" in out


async def test_the_card_of_a_pipeline_says_what_it_changes_and_no_zoho_note(monkeypatch) -> None:
    """A pipeline never queues for Zoho, so the Zoho note would be false."""
    cards = approve(monkeypatch)
    _gateway(monkeypatch)
    await _M.crm_create_pipeline("AMC contracts", stages=["Site visit"])
    assert _M._ZOHO_NOTE not in cards[0]["context"]
    assert _M._PIPELINE_NOTE in cards[0]["context"]


async def test_a_typed_new_stage_sends_its_type(monkeypatch) -> None:
    approve(monkeypatch)
    calls = _gateway(monkeypatch)
    await _M.crm_create_pipeline("Renewals", stages=["Renewal due", "Signed (won)", "Gone (LOST)"])
    assert calls[-1]["json"]["stages"] == [
        {"name": "Renewal due"}, {"name": "Signed", "type": "won"},
        {"name": "Gone", "type": "lost"}]


async def test_copy_from_takes_a_name_and_sends_the_id(monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    await _M.crm_create_pipeline("AMC contracts", copy_from="sales PIPELINE")
    assert [c["path"] for c in calls] == [
        "/crm/pipelines", "/crm/pipelines/preview", "/crm/pipelines"]
    assert calls[1]["params"] == {"name": "AMC contracts", "copy_from": _PIPELINE_ID}
    assert calls[2]["json"] == {"name": "AMC contracts", "copy_from": _PIPELINE_ID,
                                "planned": [stage["id"] for stage in _PLAN["stages"]]}
    assert len(cards) == 1


@pytest.mark.parametrize(("kwargs", "words"), [
    ({"copy_from": "Renewals"}, "no pipeline called 'Renewals'"),
    ({"copy_from": "Sales pipeline", "stages": ["Qualify"]}, "not both"),
    ({}, "Which stages"),
])
async def test_a_bad_start_is_refused_before_any_card(monkeypatch, kwargs, words) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_create_pipeline("AMC contracts", **kwargs)
    assert words in out and "nothing was changed" in out.lower()
    assert cards == [] and writes(calls) == []


class _PreviewRefusingClient(FakeClient):
    """The gateway answers the preview with one refusal."""

    status: ClassVar[int] = 404
    detail: ClassVar[Any] = "Not Found"

    async def request(self, method: str, url: str, **kwargs: Any) -> FakeResponse:
        resp = await super().request(method, url, **kwargs)
        if url.endswith("/crm/pipelines/preview"):
            return FakeResponse({"detail": self.detail}, status_code=self.status)
        return resp


async def test_an_org_off_the_flag_reads_plain_words(monkeypatch) -> None:
    """The run drops the tool for such an org. If it still runs, the 404 of
    the route reads as words, with no card."""
    cards = approve(monkeypatch)
    calls = fake_gateway(_M, monkeypatch, _responder, user=_USER,
                         client_class=_PreviewRefusingClient)
    out = await _M.crm_create_pipeline("AMC contracts", stages=["Site visit"])
    assert out == _M._PIPELINES_OFF
    assert cards == [] and writes(calls) == []


async def test_a_mirror_org_reads_that_zoho_owns_its_pipelines(monkeypatch) -> None:
    class _Mirror(_PreviewRefusingClient):
        status: ClassVar[int] = 409
        detail: ClassVar[Any] = {"code": "mirror_mode_settings",
                                 "message": "The stages, pipelines and lost reasons come from Zoho."}

    cards = approve(monkeypatch)
    calls = fake_gateway(_M, monkeypatch, _responder, user=_USER, client_class=_Mirror)
    out = await _M.crm_create_pipeline("AMC contracts", stages=["Site visit"])
    assert out.startswith("Nothing was changed.") and "Make the pipeline in Zoho" in out
    assert cards == [] and writes(calls) == []


async def test_the_card_shows_the_type_of_each_stage_and_a_hidden_one(monkeypatch) -> None:
    """Repair round 1 (P2): the member sees each type, new or reused, before
    Apply, in words, and a hidden stage of a copied pipeline says so."""
    plan = {**_PLAN, "stages": [
        {"id": None, "name": "Site visit", "type": "open", "source": "new"},
        {"id": _NEGOTIATION, "name": "Negotiation", "type": "ongoing", "source": "existing"},
        {"id": _CLOSED_LOST, "name": "Old lane", "type": "on_hold", "source": "existing",
         "hidden": True},
    ]}

    def responder(call: dict) -> Any:
        if call["path"] == "/crm/pipelines/preview":
            return plan
        return _responder(call)

    cards = approve(monkeypatch)
    _gateway(monkeypatch, responder)
    await _M.crm_create_pipeline("AMC contracts", stages=["Site visit", "Negotiation"])
    context = cards[0]["context"]
    assert "Site visit · open · new" in context
    assert "Negotiation · in progress · a stage the CRM has" in context
    assert "Old lane · on hold · a stage the CRM has · hidden" in context


class _PlanChangedClient(FakeClient):
    """The create answers 409 ``plan_changed``: a stage changed after the card."""

    async def request(self, method: str, url: str, **kwargs: Any) -> FakeResponse:
        resp = await super().request(method, url, **kwargs)
        if method.upper() == "POST" and url.endswith("/crm/pipelines"):
            return FakeResponse({"detail": {
                "code": "plan_changed",
                "message": "The stages changed after the card showed them.",
            }}, status_code=409)
        return resp


async def test_a_plan_that_changed_after_the_card_reads_plain_words(monkeypatch) -> None:
    """Repair round 1 (P3): Apply makes the card or nothing. The route refuses
    a plan that changed, and the tool says so in words."""
    approve(monkeypatch)
    fake_gateway(_M, monkeypatch, _responder, user=_USER, client_class=_PlanChangedClient)
    out = await _M.crm_create_pipeline("AMC contracts", stages=["Site visit"])
    assert out == _M._PLAN_CHANGED


class _FeedChangedClient(FakeClient):
    """The create answers 409 ``plan_changed`` with ``changed: feeds``."""

    async def request(self, method: str, url: str, **kwargs: Any) -> FakeResponse:
        resp = await super().request(method, url, **kwargs)
        if method.upper() == "POST" and url.endswith("/crm/pipelines"):
            return FakeResponse({"detail": {
                "code": "plan_changed", "changed": "feeds",
                "message": "The deal pipeline that this lead pipeline feeds changed.",
            }}, status_code=409)
        return resp


async def test_a_feed_that_changed_after_the_card_says_the_feed(monkeypatch) -> None:
    """Repair round 2 (P3): the route says what changed, so the tool tells the
    member that the feed changed, not the stages."""
    approve(monkeypatch)
    fake_gateway(_M, monkeypatch, _responder, user=_USER, client_class=_FeedChangedClient)
    out = await _M.crm_create_pipeline("AMC contracts", stages=["Site visit"])
    assert out == _M._FEED_CHANGED
    assert "feeds changed" in out and "stages" not in out


async def test_each_call_of_the_agent_carries_its_chat_stamp(monkeypatch) -> None:
    """The gateway logs ``via=chat`` only for this stamp beside the internal
    bearer (``change_log.via_of``)."""
    approve(monkeypatch)
    calls = _gateway(monkeypatch)
    await _M.crm_create_pipeline("AMC contracts", stages=["Site visit"])
    assert calls and all(c["headers"]["X-Actor-Via"] == "chat:crm-assistant" for c in calls)


# ── WS-CRM CRM-M4a: a lead pipeline, on the same tool ───────────────────────

_WEB_ID = str(uuid4())
#: The plan of a lead pipeline, as the gateway answers it.
_LEAD_PLAN = {
    "name": "Trade show", "kind": "lead", "copy_of": None, "feeds": "Sales pipeline",
    "feeds_id": _PIPELINE_ID, "default_deal_pipeline": "Sales pipeline",
    "stages": [
        {"id": str(uuid4()), "name": "New", "type": "open", "source": "existing"},
        {"id": None, "name": "Booth visit", "type": "open", "source": "new"},
        {"id": None, "name": "Converted", "type": "won", "source": "new"},
        {"id": str(uuid4()), "name": "Lost", "type": "lost", "source": "added"},
    ],
}


def _lead_responder(plan: dict[str, Any] = _LEAD_PLAN) -> Any:
    def respond(call: dict) -> Any:
        path, method, params = call["path"], call["method"], call["params"] or {}
        if path == "/crm/pipelines" and method == "GET" and params.get("kind") == "lead":
            return [{"id": _WEB_ID, "name": "Web", "kind": "lead", "is_default": False,
                     "position": 0, "stages": []}]
        if path == "/crm/pipelines/preview":
            fed = bool(params.get("feeds"))
            return dict(plan, name=params.get("name") or plan["name"],
                        feeds=plan["feeds"] if fed else None,
                        feeds_id=plan["feeds_id"] if fed else None)
        if path == "/crm/pipelines" and method == "POST":
            return {"id": str(uuid4()), "name": call["json"]["name"], "kind": "lead",
                    "is_default": False, "position": 1,
                    "stages": [{"id": s["id"] or str(uuid4()), "name": s["name"],
                                "type": s["type"]} for s in plan["stages"]]}
        return _responder(call)
    return respond


async def test_a_lead_pipeline_sends_its_kind_and_feed_and_its_card_names_both(
    monkeypatch,
) -> None:
    """Acceptance 4. ``kind="lead"`` goes to the preview and the create, the
    name of the fed deal pipeline is the one that the CRM holds, and the card
    says "lead pipeline", each status with its type, and the deal pipeline it
    feeds. The read of the deal pipelines sends no query, as before."""
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, _lead_responder())
    out = await _M.crm_create_pipeline(
        "Trade show", stages=["New", "Booth visit", "Converted (won)"], kind="lead",
        feeds="sales PIPELINE")
    assert [(c["method"], c["path"]) for c in calls] == [
        ("GET", "/crm/pipelines"), ("GET", "/crm/pipelines/preview"), ("POST", "/crm/pipelines")]
    assert not calls[0]["params"], "the deal list is read as before"
    assert calls[1]["params"]["kind"] == "lead"
    assert calls[1]["params"]["feeds"] == "Sales pipeline"
    sent = calls[2]["json"]
    assert sent == {
        "name": "Trade show", "kind": "lead", "feeds": "Sales pipeline",
        "stages": [{"name": "New"}, {"name": "Booth visit"},
                   {"name": "Converted", "type": "won"}],
        "planned": [s["id"] for s in _LEAD_PLAN["stages"]],
        # Repair 1: the feed that the card showed, by id.
        "planned_feeds": _PIPELINE_ID}
    (card,) = cards
    assert card["title"] == "Create the lead pipeline Trade show?"
    assert "lead pipeline" in card["detail"] and "4 statuses" in card["detail"]
    context = card["context"]
    assert "kind: lead pipeline" in context
    assert "feeds deals into: Sales pipeline" in context
    assert "status 2: Booth visit · open · new" in context
    assert "status 1: New · open · a status the CRM has" in context
    assert "status 4: Lost · lost · added, so that a lead can close" in context
    assert _M._LEAD_PIPELINE_NOTE in context and _M._ZOHO_NOTE not in context
    assert "Created the lead pipeline Trade show" in out
    assert "A converted lead's deal goes to Sales pipeline" in out


async def test_a_lead_pipeline_with_no_feed_names_the_default_deal_pipeline(monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, _lead_responder())
    await _M.crm_create_pipeline("Trade show", stages=["New"], kind="LEAD")
    assert "feeds" not in calls[0]["params"] and "feeds" not in calls[1]["json"]
    assert "planned_feeds" not in calls[1]["json"]
    # Repair 1: one set of words with Settings: no feed follows the default.
    assert "feeds deals into: the default deal pipeline (now Sales pipeline)" in cards[0]["context"]


async def test_a_lead_copy_reads_the_lead_pipelines(monkeypatch) -> None:
    approve(monkeypatch)
    calls = _gateway(monkeypatch, _lead_responder())
    await _M.crm_create_pipeline("Web retarget", copy_from="web", kind="lead")
    assert calls[0]["path"] == "/crm/pipelines" and calls[0]["params"] == {"kind": "lead"}
    assert calls[1]["params"] == {"name": "Web retarget", "kind": "lead", "copy_from": _WEB_ID}


@pytest.mark.parametrize(("kwargs", "words"), [
    ({"kind": "deal", "feeds": "Sales pipeline"}, "Only a lead pipeline feeds a deal pipeline"),
    ({"kind": "contact"}, "is not a kind of pipeline"),
    ({"kind": "lead", "feeds": "Partner deals"}, "There is no deal pipeline called 'Partner deals'"),
    ({"kind": "lead", "copy_from": "Events"}, "There is no lead pipeline called 'Events'"),
])
async def test_a_bad_kind_or_feed_is_refused_before_any_card(monkeypatch, kwargs, words) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, _lead_responder())
    stages = None if "copy_from" in kwargs else ["New"]
    out = await _M.crm_create_pipeline("Trade show", stages=stages, **kwargs)
    assert words in out and "nothing was changed" in out.lower(), out
    assert cards == [] and writes(calls) == []
    assert all(c["path"] != "/crm/pipelines/preview" for c in calls)


def _feed_responder(feeds: str | None = None) -> Any:
    base = _lead_responder()

    def respond(call: dict) -> Any:
        if call["method"] == "PATCH":
            return {"id": _WEB_ID, "name": "Web", "kind": "lead"}
        found = base(call)
        if call["path"] == "/crm/pipelines" and (call["params"] or {}).get("kind") == "lead":
            found[0]["feeds_pipeline_id"] = feeds
        return found
    return respond


async def test_change_feed_patches_the_lead_pipeline_on_one_card(monkeypatch) -> None:
    """CRM-M4b: the chat sets and clears what a lead pipeline feeds."""
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, _feed_responder())
    out = await _M.crm_create_pipeline("web", feeds="sales PIPELINE", change_feed=True)
    (write,) = writes(calls)
    assert (write["method"], write["path"]) == ("PATCH", f"/crm/pipelines/{_WEB_ID}")
    assert write["json"] == {"feeds_pipeline_id": _PIPELINE_ID}
    assert ("feeds deals into: Sales pipeline (before: the default deal pipeline "
            "(now Sales pipeline))") in cards[0]["context"]
    assert "Web feeds Sales pipeline now" in out
    calls = _gateway(monkeypatch, _feed_responder(_PIPELINE_ID))
    await _M.crm_create_pipeline("web", feeds="default", change_feed=True)
    assert writes(calls)[0]["json"] == {"feeds_pipeline_id": None}


@pytest.mark.parametrize(("name", "feeds", "words"), [
    ("Events", "Sales pipeline", "no lead pipeline called 'Events'"),
    ("Web", "Nowhere", "no deal pipeline called 'Nowhere'"),
    ("Web", None, "Which deal pipeline"),
    ("Web", "default", "already"),
])
async def test_a_bad_feed_change_writes_nothing(monkeypatch, name, feeds, words) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, _feed_responder())
    out = await _M.crm_create_pipeline(name, feeds=feeds, change_feed=True)
    assert words in out, out
    assert cards == [] and writes(calls) == []


async def test_a_declined_feed_change_writes_nothing(monkeypatch) -> None:
    deny(monkeypatch)
    calls = _gateway(monkeypatch, _feed_responder())
    await _M.crm_create_pipeline("Web", feeds="Sales pipeline", change_feed=True)
    assert writes(calls) == []


async def test_a_rename_patches_the_lead_pipeline_on_one_card(monkeypatch) -> None:
    """CRM-M2j (task 6102): the chat renames a pipeline."""
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, _feed_responder())
    out = await _M.crm_create_pipeline("web", kind="lead", new_name="Website")
    (write,) = writes(calls)
    assert (write["method"], write["path"]) == ("PATCH", f"/crm/pipelines/{_WEB_ID}")
    assert write["json"] == {"name": "Website"}
    assert "new name: Website" in cards[0]["context"]
    assert "The lead pipeline Web is called Website now" in out


@pytest.mark.parametrize(("name", "extra", "words"), [
    ("Events", {"new_name": "Shows"}, "no lead pipeline called 'Events'"),
    ("Web", {"new_name": "Web"}, "called Web already"),
    ("Web", {"new_name": "Shows", "change_feed": True}, "not both"),
])
async def test_a_bad_rename_writes_nothing(monkeypatch, name, extra, words) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, _feed_responder())
    out = await _M.crm_create_pipeline(name, kind="lead", **extra)
    assert words in out, out
    assert cards == [] and writes(calls) == []


async def test_a_rename_to_a_name_that_differs_only_in_spaces_is_refused(monkeypatch) -> None:
    """The chat finds a pipeline by name with case and spaces folded, so a
    rename must refuse the same way."""
    cards = approve(monkeypatch)
    base = _feed_responder()

    def respond(call: dict) -> Any:
        found = base(call)
        if call["method"] == "GET" and (call["params"] or {}).get("kind") == "lead":
            found = [*found, {"id": str(uuid4()), "name": "Trade show", "kind": "lead"}]
        return found

    calls = _gateway(monkeypatch, respond)
    out = await _M.crm_create_pipeline("Web", kind="lead", new_name="Trade  SHOW")
    assert "A lead pipeline named Trade show exists already" in out, out
    assert cards == [] and writes(calls) == []


async def test_a_declined_rename_writes_nothing(monkeypatch) -> None:
    deny(monkeypatch)
    calls = _gateway(monkeypatch, _feed_responder())
    await _M.crm_create_pipeline("Web", kind="lead", new_name="Website")
    assert writes(calls) == []


async def test_the_convert_card_names_the_fed_pipeline(monkeypatch) -> None:
    """CRM-M4b: a lead of a lead pipeline says where its deal opens."""
    cards = approve(monkeypatch)
    base = _feed_responder(_PIPELINE_ID)

    def respond(call: dict) -> Any:
        found = base(call)
        if call["method"] == "GET" and call["path"].startswith("/crm/leads/"):
            return {**found, "pipeline_id": _WEB_ID, "converted_deal_id": None}
        return found
    _gateway(monkeypatch, respond)
    await _CALLS["convert_lead"]()
    assert "pipeline: Sales pipeline" in cards[0]["context"]


def test_the_tool_docstring_says_when_to_send_a_lead_kind() -> None:
    """The model picks the kind from the docstring, so it names the cue."""
    doc = _M.crm_create_pipeline.__doc__ or ""
    assert 'kind="lead"' in doc and "LEAD pipeline" in doc and "feeds" in doc


# ── 7. CRM-M2b: the record edit and the task change ─────────────────────────

_EDIT_ARGS = ("deals", _DEAL_ID, {"amount": 300000, "expected_close_date": "2026-12-31"})


async def test_a_record_edit_shows_one_card_with_the_before_and_after(monkeypatch) -> None:
    asked = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_update_record(*_EDIT_ARGS)
    assert len(asked) == 1
    context = asked[0]["context"]
    assert "field Amount: 250000 → 300000" in context
    assert "field Expected close date: (empty) → 2026-12-31" in context
    assert "deal: Acme AMC" in context
    assert [(c["method"], c["path"]) for c in calls] == [
        ("GET", f"/crm/deals/{_DEAL_ID}"),
        ("PATCH", f"/crm/deals/{_DEAL_ID}"),
    ]
    assert calls[-1]["json"] == {"amount": 300000, "expected_close_date": "2026-12-31"}
    assert "Changed Acme AMC" in out


@pytest.mark.parametrize("field, owner", [
    ("owner_email", "later slice"),
    ("status_id", "update_deal_status"),
    ("stage", "update_deal_status"),
    ("lost_reason_id", "update_deal_status"),
    ("lost_note", "update_deal_status"),
])
async def test_a_record_edit_refuses_the_owner_the_stage_and_the_lost_reason(
    field: str, owner: str, monkeypatch,
) -> None:
    asked = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_update_record("deals", _DEAL_ID, {"amount": 1, field: "x"})
    assert owner in out and "Nothing was changed" in out
    assert calls == [] and asked == []


async def test_a_declined_record_edit_sends_nothing(monkeypatch) -> None:
    deny(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_update_record(*_EDIT_ARGS)
    assert out.startswith("Declined:") and writes(calls) == []


@pytest.mark.parametrize("entity, record, title, fields", [
    ("leads", _LEAD_ID, "Ravi Menon", {"phone": "99"}),
    ("contacts", _CONTACT_ID, "Ravi", {"title": "CTO"}),
    ("companies", _ORG_ID, "Acme AMC", {"industry": "Pumps"}),
], ids=["leads", "contacts", "companies"])
async def test_a_record_edit_reaches_leads_contacts_and_companies(
    entity: str, record: str, title: str, fields: dict, monkeypatch,
) -> None:
    approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_update_record(entity, record, fields)
    slug = "organizations" if entity == "companies" else entity
    assert calls[-1]["method"] == "PATCH" and calls[-1]["path"] == f"/crm/{slug}/{record}"
    assert calls[-1]["json"] == fields
    assert title in out


async def test_a_custom_field_goes_in_the_custom_map(monkeypatch) -> None:
    approve(monkeypatch)
    calls = _gateway(monkeypatch)
    await _M.crm_update_record("deals", _DEAL_ID, {"region": "South"})
    assert calls[-1]["json"] == {"custom": {"region": "South"}}


async def test_an_edit_that_changes_nothing_sends_nothing(monkeypatch) -> None:
    asked = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_update_record("deals", _DEAL_ID, {"amount": 250000})
    assert "nothing was changed" in out and asked == [] and writes(calls) == []


async def test_a_mirror_mode_record_edit_comes_back_as_a_message(monkeypatch) -> None:
    approve(monkeypatch)
    fake_gateway(_M, monkeypatch, _responder, user=_USER,
                 client_class=_MirrorRefusingClient)
    out = await _CALLS["crm_update_record"]()
    assert "Nothing was changed" in out and "read-only" in out


async def test_a_task_completion_shows_one_card_and_sends_completed_at(monkeypatch) -> None:
    asked = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_update_task(_TASK_ID, completed=True)
    assert len(asked) == 1 and "field Done: no → yes" in asked[0]["context"]
    assert "field Task: Send quote" in asked[0]["context"]
    assert "deal: Acme AMC" in asked[0]["context"]
    assert _TASK_ID not in asked[0]["context"] and _TASK_ID not in asked[0]["detail"]
    assert [(c["method"], c["path"]) for c in calls][:2] == [
        ("GET", f"/crm/activities/{_TASK_ID}"), ("GET", f"/crm/deals/{_DEAL_ID}")]
    assert calls[-1]["method"] == "PATCH" and calls[-1]["path"] == f"/crm/activities/{_TASK_ID}"
    assert set(calls[-1]["json"]) == {"completed_at"} and calls[-1]["json"]["completed_at"]
    assert "Send quote" in out


async def test_a_task_due_date_is_sent_as_the_midnight_of_that_day(monkeypatch) -> None:
    asked = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    await _M.crm_update_task(_TASK_ID, due_at="2026-12-31")
    assert calls[-1]["json"] == {"due_at": "2026-12-31T00:00:00+00:00"}
    assert "field Due date: 2026-11-30 → 2026-12-31" in asked[0]["context"]


async def test_reopening_a_task_sends_a_null_completed_at(monkeypatch) -> None:
    monkeypatch.setitem(_TASK, "completed_at", "2026-11-01T09:00:00+00:00")
    approve(monkeypatch)
    calls = _gateway(monkeypatch)
    await _M.crm_update_task(_TASK_ID, completed=False)
    assert calls[-1]["json"] == {"completed_at": None}


async def test_a_task_change_with_nothing_to_change_or_a_bad_date_sends_nothing(
    monkeypatch,
) -> None:
    asked = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    assert "Nothing was changed" in await _M.crm_update_task(_TASK_ID)
    assert "not a date" in await _M.crm_update_task(_TASK_ID, due_at="next week")
    assert calls == [] and asked == []


async def test_log_activity_takes_a_due_date_for_a_task(monkeypatch) -> None:
    approve(monkeypatch)
    calls = _gateway(monkeypatch)
    await _M.log_activity("deals", _DEAL_ID, "task", "Send quote", due_at="2026-12-01")
    assert calls[-1]["json"]["due_at"] == "2026-12-01T00:00:00+00:00"
    assert "not a date" in await _M.log_activity(
        "deals", _DEAL_ID, "task", "x", due_at="soon")


async def test_completing_a_done_task_shows_its_real_before_and_sends_nothing(
    monkeypatch,
) -> None:
    """The card never states a false before value (repair round 1, P2)."""
    monkeypatch.setitem(_TASK, "completed_at", "2026-11-01T09:00:00+00:00")
    asked = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_update_task(_TASK_ID, completed=True)
    assert "already has those values" in out and asked == [] and writes(calls) == []


async def test_a_done_task_reopened_with_a_new_due_date_shows_both_real_befores(
    monkeypatch,
) -> None:
    monkeypatch.setitem(_TASK, "completed_at", "2026-11-01T09:00:00+00:00")
    asked = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    await _M.crm_update_task(_TASK_ID, completed=False, due_at="2026-12-05")
    context = asked[0]["context"]
    assert "field Done: yes → no (reopened)" in context
    assert "field Due date: 2026-11-30 → 2026-12-05" in context
    assert calls[-1]["json"]["completed_at"] is None


async def test_a_task_change_sends_only_the_part_that_differs(monkeypatch) -> None:
    approve(monkeypatch)
    calls = _gateway(monkeypatch)
    await _M.crm_update_task(_TASK_ID, completed=True, due_at="2026-11-30")
    assert set(calls[-1]["json"]) == {"completed_at"}


async def test_a_company_change_shows_names_never_ids_and_sends_only_changes(
    monkeypatch,
) -> None:
    monkeypatch.setitem(_DEAL, "company_id", _COMPANY_A)
    asked = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_update_record(
        "deals", _DEAL_ID,
        {"company_id": _COMPANY_B, "amount": 250000, "name": "Acme AMC 2"},
    )
    context = asked[0]["context"]
    assert "field Company: Alpha Pumps → Beta Valves" in context
    assert "field Name: Acme AMC → Acme AMC 2" in context
    assert "Amount" not in context, "an unchanged field is not on the card"
    assert _COMPANY_A not in context + out and _COMPANY_B not in context + out
    assert calls[-1]["json"] == {"company_id": _COMPANY_B, "name": "Acme AMC 2"}


async def test_an_unchanged_custom_field_is_not_sent(monkeypatch) -> None:
    approve(monkeypatch)
    calls = _gateway(monkeypatch)
    await _M.crm_update_record("deals", _DEAL_ID, {"region": "South", "amount": 1})
    assert calls[-1]["json"] == {"amount": 1, "custom": {"region": "South"}}


@pytest.mark.parametrize("tool", ["crm_update_record", "crm_update_task"])
async def test_a_card_that_errors_sends_nothing(tool: str, monkeypatch) -> None:
    """If the card cannot be asked, the tool raises before any write."""
    import acb_skills.ask_tools as ask_tools

    async def _boom(**_kw: Any) -> bool:
        raise RuntimeError("the relay is down")

    monkeypatch.setattr(ask_tools, "request_confirmation", _boom)
    calls = _gateway(monkeypatch)
    with pytest.raises(RuntimeError):
        await _CALLS[tool]()
    assert writes(calls) == []


@pytest.mark.parametrize("tool", ["crm_update_record", "crm_update_task"])
async def test_a_card_that_times_out_sends_nothing(tool: str, monkeypatch) -> None:
    """The REAL ``request_confirmation``: a timeout on the wait answers False
    (``_block_on`` maps ``TimeoutError`` to ``TIMEOUT``), so the tool writes
    nothing. HRD-7: its answer says that the card timed out, never "no"."""
    import asyncio

    import orchestrator.executor as executor

    queue: asyncio.Queue = asyncio.Queue()
    token = executor._active_run_queue.set(queue)

    async def _late(_fut: Any, _secs: Any) -> Any:
        raise TimeoutError

    monkeypatch.setattr(executor, "wait_user_future", _late)
    calls = _gateway(monkeypatch)
    try:
        out = await _CALLS[tool]()
    finally:
        executor._active_run_queue.reset(token)
    assert out.startswith("Timed out:") and writes(calls) == []


# CRX-1b (task 2734): a new module and a record of one. Each reads the mode first.
_WRITE_TOOLS += ["crm_create_module", "crm_add_module_record"]
_CALLS["crm_create_module"] = lambda: _M.crm_create_module(
    "Event sign-ups", fields=[{"label": "Company size", "type": "number"}])
_CALLS["crm_add_module_record"] = lambda: _M.crm_add_module_record("Event sign-ups", "Asha")
_CARD_MUST_NAME["crm_create_module"] = "Stages and fields cannot be taken away later."
_CARD_MUST_NAME["crm_add_module_record"] = "«Asha»"

# WF-2d (task 5897): a module from the questions of a form.
_WRITE_TOOLS += ["crm_module_from_form"]
_CALLS["crm_module_from_form"] = lambda: _M.crm_module_from_form(_FORM_ID)
_CARD_MUST_NAME["crm_module_from_form"] = "cannot be taken away later."

# WF-3c (task 6092): the changes of a live form.
_WRITE_TOOLS += ["crm_publish_form_changes", "crm_restore_form"]
_CALLS["crm_publish_form_changes"] = lambda: _M.crm_publish_form_changes(_DRAFT_FORM_ID)
_CALLS["crm_restore_form"] = lambda: _M.crm_restore_form(_DRAFT_FORM_ID)
_CARD_MUST_NAME["crm_publish_form_changes"] = "«Demo request» → «Demo today»"
_CARD_MUST_NAME["crm_restore_form"] = "Visitors see nothing new until a CRM admin publishes them."

# CRX 10f-1 (task 6199): a price of a catalog product. Each reads the product and
# its prices first, so the card names the product and the price of today.
_WRITE_TOOLS += ["crm_add_price", "crm_change_price"]
_CALLS["crm_add_price"] = lambda: _M.crm_add_price("PRN-1", "1400", valid_from="2027-05-01")
_CALLS["crm_change_price"] = lambda: _M.crm_change_price("PRN-1", _LATER_PRICE, amount="1350")
_CARD_MUST_NAME["crm_add_price"] = "«PRN-1» · «3D printer»"
_CARD_MUST_NAME["crm_change_price"] = "«1300.00» → «1350»"

# CRX 10g-4 (task 7297): a draft quote. Its card holds the numbers of the dry run.
_WRITE_TOOLS += ["crm_make_quote"]
_CALLS["crm_make_quote"] = lambda: _M.crm_make_quote(
    _QUOTE_DEAL, [{"product": "PRN-1", "quantity": "3"}])
_CARD_MUST_NAME["crm_make_quote"] = "price INR 1,250.50 · total INR 3,751.50"

# CRX 10g-7 (task 7538): the GST rate of a product, with the old and the new value.
_WRITE_TOOLS += ["crm_set_product_tax"]
_CALLS["crm_set_product_tax"] = lambda: _M.crm_set_product_tax("PRN-1", "5")
_CARD_MUST_NAME["crm_set_product_tax"] = "«18»% → «5»%"
