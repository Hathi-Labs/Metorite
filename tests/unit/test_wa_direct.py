"""WN-10 part 2, database-free: the flag, the ids and the answers of the service.

Spec: ``project-docs/specs/team_chats.md`` §7.12.8 (D286, task 7171). Code:
``team_channels/flags.py``, ``reach/team_number.py`` and the door. The proof
with two orgs is ``tests/unit/test_wa_direct_r8.py``.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import httpx
import pytest

pytest.importorskip("gateway.reach.team_number", reason="gateway not installed")

from acb_common import get_settings
from gateway.reach import team_number
from gateway.routes.whatsapp_channel import bot_run, company
from gateway.team_channels import flags, wa_control

A = "00000000-0000-0000-0000-00000000000a"
B = "00000000-0000-0000-0000-00000000000b"


@pytest.fixture
def opened(monkeypatch: pytest.MonkeyPatch) -> Any:
    def set_to(team: str, chats: str = "*", connect: str = "*") -> None:
        s = get_settings()
        monkeypatch.setattr(s, "whatsapp_team_number_orgs", team, raising=False)
        monkeypatch.setattr(s, "team_chats_orgs", chats, raising=False)
        monkeypatch.setattr(s, "team_chats_connect_orgs", connect, raising=False)

    return set_to


# ── The flag ────────────────────────────────────────────────────────────────

def test_the_flag_ships_empty() -> None:
    from acb_common.settings import Settings

    assert Settings.model_fields["whatsapp_team_number_orgs"].default == ""


def test_the_flag_needs_connect_whatsapp_too(opened: Any) -> None:
    opened("")
    assert not flags.team_number_allowed(A)
    opened(A)
    assert flags.team_number_allowed(A) and not flags.team_number_allowed(B)
    assert not flags.team_number_allowed(None)
    opened(A, connect=B)
    assert not flags.team_number_allowed(A)
    opened("*", chats="")
    assert not flags.team_number_allowed(A)


def test_the_sweep_visits_named_orgs_only(opened: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "whatsapp_assistant_enabled", False, raising=False)
    opened(f"{A.upper()}, *")
    assert bot_run._swept_orgs() == {A}
    opened("")
    assert bot_run._swept_orgs() == set()


async def test_off_the_flag_nothing_is_read_or_sent(
        opened: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    async def boom(*_a: Any, **_kw: Any) -> Any:
        raise AssertionError("a closed number did something")

    opened("")
    monkeypatch.setattr(team_number, "_recipient", boom)
    monkeypatch.setattr(wa_control, "call", boom)
    assert await team_number.send(A, "m@x.test", "1555", kind="nudge", message_id="x",
                                  body="b") == team_number.NOT_READY
    assert (await team_number.read(A)).ready is False
    assert await team_number.push_mode(A, (0.0,)) is False
    team_number.push_mode_soon(A)
    assert not team_number._MODES


# ── The ids ─────────────────────────────────────────────────────────────────

def test_the_same_parts_give_the_same_id_and_no_others() -> None:
    one = team_number.send_id("reach", A, "7")
    assert re.fullmatch(r"3EB0[0-9A-F]{18}", one) and one == team_number.send_id("reach", A, "7")
    others = {team_number.send_id("reach", B, "7"), team_number.send_id("reach", A, "8"),
              team_number.send_id("answer", A, "7"), team_number.send_id("reach", A + "7")}
    assert one not in others and len(others) == 4


def test_nobody_can_use_up_the_id_of_another_person() -> None:
    base = (A, "1:1@s.whatsapp.net", "9@lid", "3AAA")
    keys = {company.message_key(*base)} | {
        company.message_key(*(*base[:i], "x", *base[i + 1:])) for i in range(4)}
    assert len(keys) == 5
    assert all("9@lid" not in k and "3AAA" not in k for k in keys)


# ── The answers of the service ──────────────────────────────────────────────

@pytest.mark.parametrize(("status", "error", "want"), [
    (200, None, "sent"), (502, "unsure", "unsure"), (409, "sent", "unsure"),
    (409, "not_connected", "number_not_ready"), (409, "off", "number_not_ready"),
    (409, "not_linked", "number_not_ready"), (409, "store", "number_not_ready"),
    (409, "day_limit", "day_limit"), (409, "no_message", "no_message"),
])
async def test_each_answer_has_one_meaning(monkeypatch: pytest.MonkeyPatch, status: int,
                                           error: str | None, want: str) -> None:
    async def call(_path: str, _body: Any) -> Any:
        return wa_control.ControlAnswer(status, {"error": error} if error else {})

    monkeypatch.setattr(wa_control, "call", call)
    assert await team_number._ask(A, "1555", "nudge", "3EB0", "b") == want


async def test_a_lost_answer_is_never_sent_again(
        opened: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    async def call(path: str, _body: Any) -> Any:
        calls.append(path)
        raise wa_control.ControlError("unavailable")

    async def yes(*_a: Any, **_kw: Any) -> bool:
        return True

    opened(A)
    monkeypatch.setattr(wa_control, "call", call)
    monkeypatch.setattr(team_number, "_recipient", yes)
    assert await team_number.send(A, "m@x.test", "1555", kind="answer", message_id="x",
                                  body="b") == team_number.UNSURE
    assert calls == ["/v2/direct"]


@pytest.mark.parametrize(("fault", "code"), [
    (httpx.ConnectError("x"), team_number.RETRY),
    (httpx.ConnectTimeout("x"), team_number.RETRY),
    (httpx.ReadTimeout("x"), team_number.UNSURE),
    (httpx.WriteError("x"), team_number.UNSURE),
])
async def test_only_a_service_that_nobody_reached_lets_a_send_go_again(
        opened: Any, monkeypatch: pytest.MonkeyPatch, fault: Exception, code: str) -> None:
    """WN-10b, through the real control client. Mutation: no ``unreached`` -> red."""
    async def post(*_a: Any, **_kw: Any) -> Any:
        raise fault

    async def yes(*_a: Any, **_kw: Any) -> bool:
        return True

    opened(A)
    monkeypatch.setattr(get_settings(), "wa_group_trial_secret", "s" * 48, raising=False)
    monkeypatch.setattr(get_settings(), "wa_group_trial_control", "http://127.0.0.1:9", raising=False)
    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    monkeypatch.setattr(team_number, "_recipient", yes)
    assert await team_number.send(A, "m@x.test", "1555", kind="nudge", message_id="x",
                                  body="b") == code


async def test_a_stop_while_a_nudge_waits_ends_it(
        opened: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    allowed = [True, False]
    calls: list[str] = []

    async def recipient(*_a: Any, **_kw: Any) -> bool:
        return allowed.pop(0)

    async def call(path: str, _body: Any) -> Any:
        calls.append(path)
        return wa_control.ControlAnswer(409, {"error": "too_soon"})

    opened(A)
    monkeypatch.setattr(team_number, "_WAITS", {"nudge": (0.0, 0.0)})
    monkeypatch.setattr(team_number, "_recipient", recipient)
    monkeypatch.setattr(wa_control, "call", call)
    assert await team_number.send(A, "m@x.test", "1555", kind="nudge", message_id="x",
                                  body="b") == team_number.NOT_READY
    assert len(calls) == 1


def test_the_number_of_a_device_and_no_number_in_a_repr() -> None:
    n = team_number.Number("15550000001:11@s.whatsapp.net", "connected", True)
    assert n.ready and n.phone == "15550000001" and "1555" not in repr(n)
    assert not team_number.Number("15550000001:11@s.whatsapp.net", "connected").ready
    assert not team_number.Number("15550000001:11@s.whatsapp.net", "offline", True).ready


# ── One sender ──────────────────────────────────────────────────────────────

def test_one_module_calls_the_service_and_only_reach_sends_a_nudge() -> None:
    """Done-when 12. A second way to `/v2/direct` would miss the checks."""
    root = Path(team_number.__file__).resolve().parents[1]
    sources = {p.relative_to(root).as_posix(): p.read_text(encoding="utf-8")
               for p in root.rglob("*.py")}
    assert {n for n, src in sources.items() if '"/v2/direct"' in src} == {
        "reach/team_number.py", "team_channels/wa_control.py"}
    assert {n for n, src in sources.items() if "team_number.send(" in src} == {
        "reach/whatsapp.py", "routes/whatsapp_channel/bot_run.py"}
    assert 'kind="nudge"' in sources["reach/whatsapp.py"]
    assert {n for n, src in sources.items() if 'team_number.send(' in src
            and 'kind="nudge"' in src} == {"reach/whatsapp.py"}
