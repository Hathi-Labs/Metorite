"""HIST-3b (task 5383): the chat extends the mail history of a mailbox, stops it
and reads its estimate.

Spec ``project-docs/specs/email_app_master_plan.md`` §14.4.5b, "HIST-3 as
built". The three acts are modes of two tools that the email pack already
holds, so no pack line changes:

* ``update_account(extend_months=...)`` or ``extend_since=...`` sends
  ``POST /email/accounts/{id}/import/extend``, after ONE card;
* ``update_account(stop_history=true)`` sends ``POST .../import/stop``, after
  ONE card;
* ``get_rules_and_settings(import_estimate=true)`` sends
  ``GET .../import/estimate``.

The gateway is faked at ``_request``, the one seam under ``_get`` and
``_post``. No network, no database. The routes keep their own fences
(``test_email_history_extend.py``, ``test_email_history_gate.py``).
Each rule names the mutation that turns it red (R7):

1. The extend asks first. A decline sends no extend. Mutation M1: drop
   ``_card_refusal`` in ``_history_act`` -> ``test_a_decline_sends_no_extend``.
2. The extend sends the value that the member gave, once, after the gate.
   Mutation M2: send no body -> ``test_the_extend_sends_months_after_one_card``.
3. A 404 of the gate (the flag is off, or the member does not manage the
   mailbox) shows no card and sends no extend or Stop. Mutation M3: drop the
   ``_history_gate`` call -> the two refusal tests.
4. Stop asks first. Mutation M4: drop the card in ``_history_stop`` ->
   ``test_a_decline_sends_no_stop``.
5. The estimate reads the route and says plainly that it is off. Mutation M5:
   treat a 404 as an empty answer -> ``test_the_estimate_says_that_it_is_off``.
6. The row of the parity table names a built tool. Mutation M6: add the three
   rows back to ``DEBT`` -> ``test_chat_parity.py``.
"""
from __future__ import annotations

import importlib.util
import inspect
from pathlib import Path
from typing import Any

import pytest

_AGENT = (Path(__file__).resolve().parents[2]
          / "apps" / "agents" / "agent-email-assistant" / "agents.py")


def _load():
    spec = importlib.util.spec_from_file_location("ea_history_chat", _AGENT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


agents = _load()

BOX = "0a0a0a0a-0000-4000-8000-0000000000c1"
FOREIGN = "0a0a0a0a-0000-4000-8000-0000000000ff"
EXTEND = f"/email/accounts/{BOX}/import/extend"
STOP = f"/email/accounts/{BOX}/import/stop"
ESTIMATE = f"/email/accounts/{BOX}/import/estimate"


class _Resp:
    def __init__(self, data: Any) -> None:
        self._data = data
        self.status_code = 200
        self.content = b"{}"

    def json(self) -> Any:
        return self._data


class Gateway:
    """Records each call and each card. ``answer`` is the reply of the card."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, Any, dict[str, Any]]] = []
        self.cards: list[dict[str, Any]] = []
        self.answer: Any = True
        self.accounts: list[dict[str, Any]] = [
            {"id": BOX, "email_address": "jane@acme.test", "display_label": "Work",
             "provider": "gmail"},
        ]
        #: The gate: the route answers 422 to the body {} when it is on.
        self.gate: int = 422
        self.extended: Any = {"account_id": BOX, "import_since": "2026-06-06T00:00:00+00:00",
                              "import_phase": "history", "import_count": 0}
        self.stopped: Any = {"account_id": BOX, "import_since": "2026-09-01T00:00:00+00:00",
                             "import_phase": "done", "import_count": 120}
        self.estimate: Any = {
            "account_id": BOX, "max_days": 180, "source": "provider",
            "choices": [
                {"months": 3, "since": "2026-09-07", "messages": 410,
                 "rules_calls": 410, "insights_calls": 90, "exact": True},
                {"months": 6, "since": "2026-06-09", "messages": None,
                 "rules_calls": None, "insights_calls": None, "exact": False},
            ],
        }
        self.fail: dict[tuple[str, str], BaseException] = {}

    @property
    def writes(self) -> list[tuple[str, str, Any]]:
        """Each write, with the gate request left out (the extend with the body {})."""
        return [(m, p, b) for m, p, b, _ in self.calls
                if m != "GET" and not (p == EXTEND and b == {})]

    def paths(self) -> list[tuple[str, str]]:
        return [(m, p) for m, p, _b, _q in self.calls]

    def answer_of(self, method: str, path: str, body: Any) -> Any:
        if (method, path) in self.fail:
            raise self.fail[(method, path)]
        if method == "GET" and path == "/email/accounts":
            return self.accounts
        if method == "POST" and path == EXTEND and body == {}:
            raise agents.GatewayError("gate", self.gate, detail="Send months or since.")
        if method == "POST" and path == EXTEND:
            return self.extended
        if method == "POST" and path == STOP:
            return self.stopped
        if method == "GET" and path == ESTIMATE:
            return self.estimate
        return {"ok": True}


@pytest.fixture()
def gw(monkeypatch: pytest.MonkeyPatch) -> Gateway:
    g = Gateway()

    async def fake_request(method: str, path: str, **kwargs: Any) -> _Resp:
        params = dict(kwargs.get("params") or {})
        g.calls.append((method, path, kwargs.get("json"), params))
        return _Resp(g.answer_of(method, path, kwargs.get("json")))

    async def card(**kw: Any) -> Any:
        g.cards.append(kw)
        return g.answer

    monkeypatch.setattr(agents, "_request", fake_request)
    monkeypatch.setattr("acb_skills.ask_tools.request_confirmation", card)
    monkeypatch.setattr("acb_skills.ask_tools.confirmation_channel_open", lambda: True)
    return g


def _not_found() -> BaseException:
    return agents.GatewayError("Email POST failed (404)", 404, detail="Not found")


# ── 1. The extend ───────────────────────────────────────────────────────────


async def test_the_extend_sends_months_after_one_card(gw: Gateway) -> None:
    out = await agents.update_account(BOX, extend_months=6)
    [card] = gw.cards
    assert card["title"] == "Read the older mail of Work · jane@acme.test back 6 months?"
    assert "Mailbox: Work · jane@acme.test" in card["context"]
    # The gate request comes first and writes nothing. The extend comes once.
    assert [(m, p, b) for m, p, b, _ in gw.calls if m == "POST"] == [
        ("POST", EXTEND, {}), ("POST", EXTEND, {"months": 6})]
    assert gw.writes == [("POST", EXTEND, {"months": 6})]
    assert out.startswith("The import of the older mail of Work · jane@acme.test started.")
    assert "back to 2026-06-06" in out


async def test_the_extend_sends_since_after_one_card(gw: Gateway) -> None:
    out = await agents.update_account(BOX, extend_since="2026-01-15")
    [card] = gw.cards
    assert card["title"] == "Read the older mail of Work · jane@acme.test back to 2026-01-15?"
    assert gw.writes == [("POST", EXTEND, {"since": "2026-01-15"})]
    assert "started" in out


@pytest.mark.parametrize("answer", [False, None, ""])
async def test_a_decline_sends_no_extend(gw: Gateway, answer: Any) -> None:
    gw.answer = answer
    out = await agents.update_account(BOX, extend_months=6)
    assert len(gw.cards) == 1
    assert gw.writes == []
    assert "started" not in out


async def test_the_gate_refuses_a_mailbox_that_the_member_does_not_manage(gw: Gateway) -> None:
    """The route answers 404 for a mailbox that the member does not manage.
    No card shows, and no extend goes out. Mutation M3 -> red."""
    gw.fail[("POST", EXTEND)] = _not_found()
    out = await agents.update_account(BOX, extend_months=6)
    assert gw.cards == []
    assert gw.writes == []
    assert out == agents._HISTORY_OFF
    assert "started" not in out


async def test_the_dark_route_says_so_and_never_fakes_success(gw: Gateway) -> None:
    gw.gate = 404
    out = await agents.update_account(BOX, extend_since="2026-01-15")
    assert gw.cards == [] and gw.writes == []
    assert out.startswith("Nothing changed. The mail history is not available")
    assert "started" not in out


async def test_a_404_after_the_card_is_not_a_success(gw: Gateway) -> None:
    """The flag turns off between the gate and the extend."""
    def late(method: str, path: str, body: Any) -> Any:
        if method == "POST" and path == EXTEND and body != {}:
            raise _not_found()
        return Gateway.answer_of(gw, method, path, body)

    gw.answer_of = late  # type: ignore[method-assign]
    out = await agents.update_account(BOX, extend_months=3)
    assert len(gw.cards) == 1
    assert out == agents._HISTORY_OFF


async def test_a_gate_with_no_clear_answer_changes_nothing(gw: Gateway) -> None:
    gw.fail[("POST", EXTEND)] = agents.GatewayError(
        "x", 409, detail="Older mail is still coming in. Stop it first.")
    # A 409 is no answer of the gate (422 is yes, 404 is no), so the tool changes nothing.
    out = await agents.update_account(BOX, extend_months=3)
    assert gw.cards == [] and out == agents._HISTORY_NO_CHECK


async def test_a_409_of_the_extend_names_its_case(gw: Gateway) -> None:
    def busy(method: str, path: str, body: Any) -> Any:
        if method == "POST" and path == EXTEND and body != {}:
            raise agents.GatewayError(
                "x", 409, detail="Older mail is still coming in. Stop it first.")
        return Gateway.answer_of(gw, method, path, body)

    gw.answer_of = busy  # type: ignore[method-assign]
    out = await agents.update_account(BOX, extend_months=3)
    assert out == "Nothing changed. Older mail is still coming in. Stop it first."


async def test_a_mailbox_that_is_not_in_the_own_list_gets_no_call(gw: Gateway) -> None:
    out = await agents.update_account(FOREIGN, extend_months=6)
    assert out.startswith("Nothing changed.")
    assert gw.cards == [] and gw.writes == []
    assert not any(p.endswith("/import/extend") for _m, p in gw.paths())


@pytest.mark.parametrize("kwargs", [
    {"extend_months": 6, "extend_since": "2026-01-15"},
    {"extend_months": 0},
    {"extend_months": 25},
    {"extend_months": True},
    {"extend_since": "last spring"},
    {"extend_since": "2999-01-01"},
    {"extend_months": 6, "stop_history": True},
    {"extend_months": 6, "name": "Home"},
    {"stop_history": True, "disconnect": True},
])
async def test_a_wrong_request_changes_nothing(gw: Gateway, kwargs: dict[str, Any]) -> None:
    out = await agents.update_account(BOX, **kwargs)
    assert out.startswith("Nothing changed.")
    assert gw.cards == [] and gw.calls == []


# ── 2. Stop ─────────────────────────────────────────────────────────────────


async def test_stop_sends_one_stop_after_one_card(gw: Gateway) -> None:
    out = await agents.update_account(BOX, stop_history=True)
    [card] = gw.cards
    assert card["title"] == "Stop the import of older mail of Work · jane@acme.test?"
    assert gw.writes == [("POST", STOP, {})]
    assert out.startswith("Stopped the import of older mail of Work · jane@acme.test.")


@pytest.mark.parametrize("answer", [False, None, ""])
async def test_a_decline_sends_no_stop(gw: Gateway, answer: Any) -> None:
    gw.answer = answer
    out = await agents.update_account(BOX, stop_history=True)
    assert len(gw.cards) == 1
    assert not any(p == STOP for _m, p in gw.paths())
    assert "Stopped" not in out


async def test_stop_is_refused_for_a_mailbox_that_the_member_does_not_manage(
        gw: Gateway) -> None:
    gw.fail[("POST", EXTEND)] = _not_found()
    out = await agents.update_account(BOX, stop_history=True)
    assert gw.cards == []
    assert not any(p == STOP for _m, p in gw.paths())
    assert out == agents._HISTORY_OFF


async def test_stop_with_no_run_gives_the_words_of_the_route(gw: Gateway) -> None:
    gw.fail[("POST", STOP)] = agents.GatewayError(
        "x", 409, detail="No import of older mail is running.")
    out = await agents.update_account(BOX, stop_history=True)
    assert out == "Nothing changed. No import of older mail is running."


async def test_stop_does_not_claim_a_stop_while_the_run_is_open(gw: Gateway) -> None:
    gw.stopped = {"account_id": BOX, "import_phase": "history"}
    out = await agents.update_account(BOX, stop_history=True)
    assert "Stopped" not in out and "still shows as open" in out


# ── 3. The estimate ─────────────────────────────────────────────────────────


async def test_the_estimate_reads_the_route(gw: Gateway) -> None:
    out = await agents.get_rules_and_settings(BOX, import_estimate=True)
    assert [(m, p) for m, p in gw.paths() if m == "GET" and p == ESTIMATE] == [("GET", ESTIMATE)]
    assert gw.writes == [] and gw.cards == []
    assert "3 months, from 2026-09-07: 410 mail(s), 410 rule calls, 90 Insights calls" in out
    assert "6 months, from 2026-06-09: no count" in out
    assert "The bound is 180 days." in out


async def test_the_estimate_sends_the_custom_date(gw: Gateway) -> None:
    await agents.get_rules_and_settings(BOX, import_estimate=True, estimate_since="2026-02-01")
    [(_m, _p, _b, query)] = [c for c in gw.calls if c[1] == ESTIMATE]
    assert query == {"since": "2026-02-01"}


async def test_the_estimate_says_that_it_is_off(gw: Gateway) -> None:
    gw.fail[("GET", ESTIMATE)] = _not_found()
    out = await agents.get_rules_and_settings(BOX, import_estimate=True)
    assert out == agents._ESTIMATE_OFF


async def test_the_estimate_of_a_mailbox_that_the_member_does_not_manage_is_off(
        gw: Gateway) -> None:
    """The route answers 404 for the mailbox of another member. The tool says so
    and shows no count."""
    gw.fail[("GET", f"/email/accounts/{FOREIGN}/import/estimate")] = _not_found()
    out = await agents.get_rules_and_settings(FOREIGN, import_estimate=True)
    assert out == agents._ESTIMATE_OFF
    assert "mail(s)" not in out


# ── 4. The wiring ───────────────────────────────────────────────────────────


def test_each_mode_is_a_parameter_of_a_pack_tool() -> None:
    from acb_skills.skill_families import SKILL_FAMILIES

    for tool, param in (
        ("update_account", "extend_months"),
        ("update_account", "extend_since"),
        ("update_account", "stop_history"),
        ("get_rules_and_settings", "import_estimate"),
        ("get_rules_and_settings", "estimate_since"),
    ):
        assert any(tool in SKILL_FAMILIES[slug]["tools"] for slug in ("email", "email-setup")), tool
        assert param in inspect.signature(getattr(agents, tool)).parameters, (tool, param)


def test_the_longest_preset_is_the_one_of_the_gateway() -> None:
    pytest.importorskip("gateway.routes.email.transport.import_history")
    from gateway.routes.email.transport import import_history

    assert agents._EXTEND_MAX_MONTHS == import_history.EXTEND_MAX_MONTHS


def test_the_parity_table_has_no_debt_row_of_the_mail_history() -> None:
    from acb_skills import chat_parity as cp

    for key, tool in (
        ("GET /api/email/accounts/{}/import/estimate", "get_rules_and_settings"),
        ("POST /api/email/accounts/{}/import/extend", "update_account"),
        ("POST /api/email/accounts/{}/import/stop", "update_account"),
    ):
        assert cp.COVERED[key] == tool and key not in cp.DEBT, key
    assert not [k for k in cp.DEBT if "/import/" in k and "/email/" in k]
