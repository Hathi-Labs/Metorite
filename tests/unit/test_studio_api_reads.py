"""WS-STU CONN-3 (task 7440): the hermetic half of a read of an "Add API" connection.

Spec: ``project-docs/specs/ai_studio_rows/CONN-3.md``. The real-database twin is
``tests/unit/test_studio_api_reads_r8.py``. This file fences the pure parts: the
grammar, the two flags, ``refusal_for``, the pin, the closed table of the refusals
and its words.

**The mutations (R7).**

* B1. ``store.same_account``: drop ``all(held)``. ``test_an_empty_id_is_no_account`` goes red.
* B2. ``refusal_for``: drop ``connection`` of the first line.
  ``test_refusal_for_opens_a_direct_read_only`` goes red.
* B3. ``connection_read._API``: take a code out. ``test_each_code_of_the_seam_has_a_place``
  goes red.
* B4. ``actions.is_workflow_tool``: answer False. ``test_a_tool_of_a_workflow_keeps_its_id``
  goes red.
* B5. ``studio_tools._skill_classes``: keep the source ``api``.
  ``test_a_skill_names_no_read_of_an_api`` goes red.
* B6. ``studio_flags.api_reads_on``: drop ``api_connections_allowed``.
  ``test_both_flags_open_the_read`` goes red.
* B7. ``invoke._COMPANY_ONLY``: drop ``api:``.
  ``test_a_connection_of_the_company_has_no_member_account`` goes red.
* B8. ``studio_manifest.outside_reads``: count each ref with a ``connection``.
  ``test_a_tool_of_a_workflow_is_no_read`` goes red.
* B9 (CONN-3b). ``labels.provider_kind``: answer ``account`` for ``api:``.
  ``test_the_kind_tells_two_connections_with_one_name_apart`` goes red.
* B10 (CONN-3b). ``api_egress.app_budget``: give the whole share of a member.
  ``test_the_share_of_an_app_is_half_of_the_share_of_a_member`` goes red.
* B11 (CONN-3b). ``invoke._run_api_read``: pass no ``app``.
  ``test_the_door_names_the_app_to_the_seam`` goes red.
* B12 (CONN-3b). ``invoke._run_api_read``: answer ``read["data"] or {}``.
  ``test_a_text_a_number_and_null_reach_the_app`` goes red.
"""

from __future__ import annotations

import ast
import inspect
import json
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from acb_common import get_settings
from acb_common.studio_consent import consent
from acb_common.studio_flags import api_reads_on
from acb_common.studio_manifest import outside_reads, parse_uses
from acb_skills import studio_tools
from gateway.connections import api_egress, mcp_tools, store
from gateway.connections.api import call as api_call
from gateway.connections.labels import provider_label
from gateway.routes import api_connections
from gateway.routes.studio import actions, connection_read, invoke
from gateway.studio import account_queue

from tests.unit.test_api_call_egress import _EGRESS_STEPS, _calls_and_imports
from tests.unit.test_studio_action_door import ORG

ROOT = Path(__file__).resolve().parents[2]
USES = "integration:acme.list_orders"
REF = parse_uses(USES)
ROW = "11111111-1111-1111-1111-111111111111"
CONSENT = "22222222-2222-2222-2222-222222222222"
APP = "33333333-3333-4333-8333-333333333333"


# ── The grammar ────────────────────────────────────────────────────────────


def test_a_uses_of_two_parts_names_a_connection_and_an_operation() -> None:
    assert REF is not None
    assert (REF.source, REF.api, REF.op, REF.connection) == (
        "integration", "acme", "list_orders", "api:acme")
    whole = parse_uses("integration:whatsapp")
    assert whole is not None and (whole.api, whole.op, whole.connection) == (None, None, None)
    server = parse_uses("mcp:erp.list_molds")
    assert server is not None and (server.api, server.connection) == (None, "mcp:erp")
    for other in ("object:visit.list", "logic:close", "crm.list_deals"):
        ref = parse_uses(other)
        assert ref is not None and ref.connection is None, other
    for bad in ("integration:Acme.list", "integration:acme.list.more", "integration:acme.", "api:acme.x"):
        assert parse_uses(bad) is None, bad


def test_the_page_takes_the_same_ids_as_the_gateway() -> None:
    """``API_READ`` of ``doorVet.ts`` is the one pattern of the page."""
    source = (ROOT / "workbench/control_plane/src/lib/studio/doorVet.ts").read_text(encoding="utf-8")
    found = re.search(r"const API_READ = /(.+)/;", source)
    assert found is not None
    page = re.compile(found.group(1))
    for uses in (USES, "integration:a.b", "integration:zoho_books.get_invoice", "integration:acme",
                 "integration:acme.a.b", "integration:Acme.b", "integration:" + "a" * 48 + ".b",
                 "integration:" + "a" * 49 + ".b", "integration:a." + "b" * 49, "mcp:erp.x"):
        ref = parse_uses(uses)
        assert bool(page.fullmatch(uses)) is (ref is not None and ref.api is not None), uses


def test_the_read_counts_outside_the_app_and_keeps_its_place_in_the_consent() -> None:
    name = f"api:{USES.split(':')[1].split('.')[0]}"
    manifest = {"studio": 1, "connections": [{"name": name, "as": "org"}],
                "actions": [{"id": "read", "uses": USES}]}
    assert outside_reads(manifest).connections is True
    assert outside_reads({**manifest, "connections": [name]}).connections is True
    assert outside_reads({"actions": [{"id": "a", "uses": "integration:whatsapp"}]}).connections is False
    # The terms that an owner agreed to before CONN-3 stay the same terms.
    assert "acme.list_orders" in json.dumps(consent(manifest)["sends"]["integrations"])


@pytest.mark.parametrize("connections", [
    None, [], ["google"], [{"name": "api:other", "as": "org"}], "api:mail", [None, 3]])
def test_a_tool_of_a_workflow_is_no_read(connections: Any) -> None:
    """B8. A tool has the shape of a read and no connection of the manifest. So an app with one
    still saves the records of a member, as before CONN-3."""
    manifest = {"studio": 1, "actions": [{"id": "send", "uses": "integration:mail.send"}],
                **({} if connections is None else {"connections": connections})}
    assert not outside_reads(manifest)


def test_the_read_is_never_a_write_of_a_set() -> None:
    create = parse_uses("integration:acme.create")
    assert create is not None and invoke._bad_set(create, {"a": 1}) is True


# ── The flags ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("reads", "apis", "on"), [
    ("", "", False), ("own", "", False), ("", "*", False), ("own", "own", True),
    ("*", "*", True), ("other", "*", False)])
def test_both_flags_open_the_read(monkeypatch, reads: str, apis: str, on: bool) -> None:
    monkeypatch.setattr(get_settings(), "studio_connection_reads_orgs", reads.replace("own", ORG))
    monkeypatch.setattr(get_settings(), "api_connections_orgs", apis.replace("own", ORG))
    assert api_reads_on(ORG) is on and api_reads_on(None) is False
    assert REF is not None and invoke._api_open(REF, ORG) is on


def test_a_tool_of_a_workflow_keeps_its_id(monkeypatch) -> None:
    """A clash closes the read at the door. A tool with no integration counts too."""
    for name in ("studio_connection_reads_orgs", "api_connections_orgs"):
        monkeypatch.setattr(get_settings(), name, "*")
    assert REF is not None and invoke._api_open(REF, ORG) is True
    monkeypatch.setattr(actions, "list_tools", lambda: [
        SimpleNamespace(action="acme.list_orders", integration=None)])
    assert actions.is_workflow_tool(USES) is True and invoke._api_open(REF, ORG) is False


def test_no_shipped_template_shares_an_id_with_a_tool_of_a_workflow() -> None:
    from gateway.connections.api import TEMPLATES

    ids = {f"integration:{t.id}.{op.name}" for t in TEMPLATES.values() for op in t.operations}
    assert ids and sorted(i for i in ids if actions.is_workflow_tool(i)) == []


def test_refusal_for_opens_a_direct_read_only() -> None:
    assert REF is not None
    closed = invoke.SOURCE_NOT_OPEN
    for viewer in (False, True):
        assert invoke.refusal_for(REF, "A", True, viewer=viewer, connection=True) is None
    assert invoke.refusal_for(REF, "A", False, connection=True) == closed
    assert invoke.refusal_for(REF, "A", True, preview=True, connection=True) == closed
    assert invoke.refusal_for(REF, "A", True, preview=True, live=True, connection=True) == closed
    assert invoke.refusal_for(REF, "A", True) == closed
    for cls in ("B", "C"):
        assert invoke.refusal_for(REF, cls, True, connection=True) == closed
        # With no mark the id can name a tool of a workflow, and that keeps the answer of main.
        assert invoke.refusal_for(REF, cls, True) == invoke.APPROVAL_REQUIRED
    assert invoke.refusal_for(REF, None, True) == invoke.NOT_IN_CATALOG


def test_a_skill_names_no_read_of_an_api() -> None:
    rows = [{"id": USES, "class": "A", "source": "api"},
            {"id": "integration:mail.send", "class": "B", "source": "integration"}]
    assert set(studio_tools._skill_classes(rows)) == {"integration:mail.send"}
    assert set(studio_tools._app_classes(rows)) == {USES, "integration:mail.send"}


@pytest.mark.parametrize("kind", [dict, frozenset])
def test_a_connection_of_the_company_has_no_member_account(kind: Any) -> None:
    """A member row of ``api:`` meets no need, so ``as: member`` stays unmet."""
    names = ("api:zoho_books", "mcp:hub", "google")
    rows = dict.fromkeys(names, "x") if kind is dict else frozenset(names)
    met = invoke._no_mcp_member(SimpleNamespace(org=rows, member=rows))
    assert set(met.member) == {"google"} and met.org == rows


# ── The pin ────────────────────────────────────────────────────────────────


def _row(row_id: Any = ROW, consent_id: Any = CONSENT) -> Any:
    return SimpleNamespace(id=row_id, consent_id=consent_id)


def test_the_pin_matches_one_account_only() -> None:
    assert store.same_account(_row(), ROW, CONSENT) is True
    for row in (None, _row("other"), _row(consent_id="other"), _row(consent_id=None)):
        assert store.same_account(row, ROW, CONSENT) is False


@pytest.mark.parametrize(("row", "pin"), [
    (_row("", ""), ("", "")), (_row(ROW, ""), (ROW, "")), (_row("", CONSENT), ("", CONSENT)),
    (_row(None, None), (None, None))])
def test_an_empty_id_is_no_account(row: Any, pin: Any) -> None:
    assert store.same_account(row, *pin) is False


def test_the_door_copies_no_step_of_the_seam() -> None:
    """``read_for`` is the one path to an API. Mutation: call ``api_egress.fetch`` here."""
    for module in (invoke, connection_read):
        calls, imported = _calls_and_imports(module)
        assert not calls & _EGRESS_STEPS, module.__name__
        assert not {c for c in calls if c[0] == "api_egress"}, module.__name__
        assert "gateway.connections.api_egress" not in imported
        assert "gateway.connections.shared_token" not in imported


# ── The closed table of the refusals ───────────────────────────────────────


def _codes() -> set[str]:
    """Each code that ``read_for`` can answer, from the source of the seam."""
    found: set[str] = set()
    for module in (api_connections.read_for, api_connections._resolve, api_connections._spend_limiter,
                   api_connections._spend_app, api_connections._spend_day, api_connections.chat_body):
        for node in ast.walk(ast.parse(inspect.getsource(module).lstrip())):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                    and node.func.id in ("_refused", "_limited"):
                found |= {a.value for a in node.args if isinstance(a, ast.Constant)
                          and isinstance(a.value, str)}
    for node in ast.walk(ast.parse(inspect.getsource(api_egress))):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "Refused":
            found |= {a.value for a in node.args if isinstance(a, ast.Constant)
                      and isinstance(a.value, str)}
    for node in ast.walk(ast.parse(inspect.getsource(api_call))):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                and node.func.id == "AnswerRefused" and isinstance(node.args[0], ast.Constant):
            found.add(node.args[0].value)
    return found | {"daily_budget", "member_budget", "app_budget"}


#: The codes that say "the API answered with something that we cannot use", and the codes of
#: a total or a summary, which the door never asks for (B6).
_ELSE = {"upstream_error", "not_json", "too_deep", "not_a_list", "not_exact",
         "no_total", "total_or_summary"}


def test_each_code_of_the_seam_has_a_place() -> None:
    codes = _codes()
    assert {"needs_reconnect", "answer_too_large", "rate_limit", "untrusted_host"} <= codes
    assert codes - set(connection_read._API) == _ELSE


SECRET = "SECRET https://secret-host/x"


def _all_refusals() -> list[connection_read.ApiRefusal]:
    extra = {"message": SECRET, "reason": SECRET, "argument": SECRET, "kind": SECRET, "status": 500}
    out = [connection_read.api_refusal({"code": c, **extra}, "acme", "list_orders", 7)
           for c in sorted(_codes() | {"a_code_of_later"})]
    return [*out, connection_read.api_refusal("Not Found", "acme", "list_orders"),
            connection_read.api_refusal({"code": "needs_reconnect", "reason": "missing_scope"},
                                        "acme", "list_orders"),
            *(connection_read.api_refusal({"code": "upstream_error", "limit": kind, **extra},
                                          "acme", "list_orders", None)
              for kind in (api_call.LIMIT_BUSY, api_call.LIMIT_DAILY))]


def test_each_sentence_is_plain_and_holds_no_word_of_the_api() -> None:
    found = re.search(r'DEV_REASON_SOURCE =\s*"((?:[^"\\]|\\.)*)"', (
        ROOT / "workbench/control_plane/src/lib/studio/screenMemberWords.ts").read_text(
            encoding="utf-8"))
    assert found is not None
    dev = re.compile(json.loads(f'"{found.group(1)}"'), re.IGNORECASE)
    for said in _all_refusals():
        assert said.code == connection_read.CONNECTION_NOT_OPEN or said.code.startswith("api_")
        assert said.status in (403, 409, 422, 429, 502, 503)
        assert (said.retry_after is not None) is (said.status == 429)
        if said.code == connection_read.API_BAD_ARGS:
            continue  # the door says it
        assert "acme" in said.text and said.text.endswith("."), said
        assert said.text.count(".") == 1 and len(said.text.split()) <= 25, said
        for word in ("SECRET", "http", "mcp", "MCP", "class", "server", "consent", "Metorite",
                     "{", "api:", "Not Found"):
            assert word not in said.text, (word, said)
        assert not dev.search(said.text) and len(said.text) <= 200, said


def test_a_limit_of_the_api_itself_is_a_busy_connection() -> None:
    busy = connection_read.api_refusal(
        {"code": "upstream_error", "limit": api_call.LIMIT_BUSY}, "acme", "list_orders")
    day = connection_read.api_refusal(
        {"code": "upstream_error", "limit": api_call.LIMIT_DAILY}, "acme", "list_orders")
    assert (busy.code, busy.status, day.code, day.status) == (
        "api_rate_limited", 429, "api_daily_limit", 429)


async def _run(monkeypatch, detail: Any, headers: dict[str, str] | None = None) -> invoke._Outcome:
    async def _raise(*_a: Any, **_k: Any) -> Any:
        raise invoke.HTTPException(status_code=502, detail=detail, headers=headers)

    monkeypatch.setattr(api_connections, "read_for", _raise)
    out = invoke._Outcome(action="peek", uses=USES)
    await invoke._run_api_read(SimpleNamespace(), REF, b"", out,  # type: ignore[arg-type]
                               mcp_tools.ReadPin(ROW, CONSENT), APP)
    return out


async def test_no_answer_and_no_audit_row_holds_a_text_of_the_api(monkeypatch) -> None:
    for code in sorted(_codes() | {SECRET}):
        out = await _run(monkeypatch, {"code": code, "message": SECRET, "reason": SECRET},
                         {"Retry-After": "7"})
        with pytest.raises(invoke.HTTPException) as refused:
            invoke._answer(out)
        blob = json.dumps([refused.value.detail, invoke._audit_detail(out),
                           dict(refused.value.headers or {})])
        assert "SECRET" not in blob and "secret-host" not in blob, code


async def test_only_a_changed_account_asks_for_an_approval(monkeypatch) -> None:
    changed = await _run(monkeypatch, {"code": api_egress.ACCOUNT_CHANGED})
    assert changed.refusal == invoke.NEEDS_CONNECTION and changed.fail is None
    assert changed.unmet is not None
    assert changed.unmet.text == connection_read.account_text("api:acme", True)
    down = await _run(monkeypatch, {"code": "transport_error"})
    assert down.refusal is None and down.fail is not None
    assert "approve" not in str(down.fail.error.detail)


async def test_a_body_that_is_no_object_calls_nothing(monkeypatch) -> None:
    async def _never(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("called")

    monkeypatch.setattr(api_connections, "read_for", _never)
    out = invoke._Outcome(action="peek", uses=USES)
    await invoke._run_api_read(SimpleNamespace(), REF, b"[1]", out,  # type: ignore[arg-type]
                               mcp_tools.ReadPin(ROW, CONSENT), APP)
    assert out.fail is not None and out.fail.error.status_code == 422


# ── The share of one app and the plain answers (CONN-3b) ───────────────────


def test_the_share_of_an_app_is_half_of_the_share_of_a_member() -> None:
    from gateway.connections.api import TEMPLATES

    books = TEMPLATES["zoho_books"]
    assert (api_egress.app_budget(books), api_egress.member_budget(books),
            api_egress.members_budget(books)) == (125, 250, 375)
    for template in TEMPLATES.values():
        # One app that loops leaves each member the other half.
        assert 1 <= api_egress.app_budget(template) * 2 <= api_egress.member_budget(template)


async def test_the_door_names_the_app_to_the_seam(monkeypatch) -> None:
    seen: list[dict[str, Any]] = []

    async def _read(*_a: Any, **kw: Any) -> Any:
        seen.append(kw)
        return {"data": [1]}

    monkeypatch.setattr(api_connections, "read_for", _read)
    out = invoke._Outcome(action="peek", uses=USES)
    pin = mcp_tools.ReadPin(ROW, CONSENT)
    await invoke._run_api_read(SimpleNamespace(), REF, b"", out, pin, APP)  # type: ignore[arg-type]
    assert seen == [{"pin": pin, "app": APP}] and out.live_result["result"] == [1]


@pytest.mark.parametrize(("body", "value"), [
    (b'"OK"', "OK"), (b"3", 3), (b"0", 0), (b"false", False), (b"null", None), (b'""', "")])
async def test_a_text_a_number_and_null_reach_the_app(monkeypatch, body: bytes, value: Any) -> None:
    """The seam gives the plain JSON, and the door answers it with the key ``result``."""
    from gateway import outbound_guard

    from tests.unit import _api_call_fakes as f

    _, wire, _ = f.hermetic(monkeypatch)
    wire.answer = lambda _s: outbound_guard.Answer(status_code=200, body=body)
    ref = parse_uses("integration:zoho_books.get_invoice")
    out = invoke._Outcome(action="peek", uses="integration:zoho_books.get_invoice")
    assert ref is not None
    real = api_connections.read_for

    async def _no_pin(*a: Any, **kw: Any) -> Any:
        return await real(*a, **{**kw, "pin": None})

    monkeypatch.setattr(api_connections, "read_for", _no_pin)
    await invoke._run_api_read(f.user(), ref, b'{"invoice_id": "1000"}', out,
                               mcp_tools.ReadPin(ROW, CONSENT), APP)
    assert out.fail is None and out.refusal is None, (out.fail, out.refusal)
    answer = invoke._answer(out)
    assert "result" in answer and answer["result"] == value and answer["truncated"] is False


# ── The names on a screen ──────────────────────────────────────────────────


def test_the_kind_tells_two_connections_with_one_name_apart() -> None:
    from gateway.connections.labels import provider_kind

    assert provider_label("api:acme") == provider_label("mcp:acme") == "acme"
    assert [provider_kind(n) for n in ("api:acme", "mcp:acme", "google", "api:zoho_books")] == [
        "api", "mcp", "account", "api"]
    need = account_queue.AccountNeed(provider="api:acme", label="acme", state="new", accounts=(),
                                     kind="api", added_api=True)
    assert need.out() == {"provider": "api:acme", "label": "acme", "kind": "api",
                          "added_api": True, "state": "new", "accounts": []}
    # Only an API with no template of ours was added by the company.
    assert [account_queue._added_api(n) for n in (
        "api:acme", "api:zoho_books", "api:salesforce", "mcp:acme", "google")] == [
        True, False, False, False, False]


def test_the_name_and_the_sign_in_of_an_api_on_a_screen() -> None:
    assert provider_label("api:zoho_books") == "Zoho Books"
    assert provider_label("api:acme") == "acme" and provider_label("mcp:erp") == "erp"
    assert connection_read.label_of("api:acme") == "acme" and connection_read.label_of("erp") == "erp"
    facts = (store.OrgAccountFacts(id=ROW, consent_id=CONSENT, connected_by=None, sign_in="key"),)
    assert account_queue._sign_in("api:zoho_books", facts)[0].sign_in == "account"
    for name in ("api:salesforce", "api:acme", "mcp:erp", "zoho_books"):
        assert account_queue._sign_in(name, facts) == facts, name


def test_the_guide_holds_the_part_on_an_api_only_with_both_flags(monkeypatch) -> None:
    from acb_common.studio_connection_rules import api_section, connection_section
    from agent_edge import playbook_gate

    def body() -> str:
        return next(t for t in playbook_gate.topics(ORG) if t.slug == "studio-app").body

    for reads, apis, server, api in (("*", "", True, False), ("", "*", False, False), ("*", ORG, True, True)):
        monkeypatch.setattr(get_settings(), "studio_connection_reads_orgs", reads)
        monkeypatch.setattr(get_settings(), "api_connections_orgs", apis)
        text = body()
        assert (connection_section() in text, api_section() in text) == (server, api), (reads, apis)
        assert ("integration:acme" in text) is api
    for uses in re.findall(r'"uses": "([^"]+)"', api_section()):
        assert parse_uses(uses) is not None and "Metorite" not in api_section()
