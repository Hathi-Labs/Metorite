"""OB-1a: one ``setup_status``, and no second status function (spec §7.1, §11).

Hermetic. The R8 half is ``test_setup_status_r8.py``. This file proves the
fence of ``onboarding.md`` §11 "One setup_status, and no second status
function", and the shape of the registry.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_GATEWAY = _ROOT / "apps" / "services" / "gateway" / "gateway"

#: A function that reports the state of setup or onboarding.
_STATUS_DEF = re.compile(
    r"^\s*(?:async\s+)?def\s+(\w*(?:setup|onboarding)_(?:status|steps|state|progress)\w*)\s*\(",
    re.MULTILINE,
)


def _sources() -> list[Path]:
    out: list[Path] = []
    for base in (_ROOT / "apps", _ROOT / "packages"):
        out += [p for p in base.rglob("*.py")
                if "node_modules" not in p.parts and ".venv" not in p.parts]
    return out


def test_one_setup_status_and_no_second_status_function() -> None:
    found: list[tuple[str, str]] = []
    for path in _sources():
        text = path.read_text(encoding="utf-8")
        for m in _STATUS_DEF.finditer(text):
            found.append((path.relative_to(_ROOT).as_posix(), m.group(1)))
    assert found == [
        ("apps/services/gateway/gateway/setup_status.py", "setup_status"),
    ], found


def test_the_route_runs_no_sql_of_its_own() -> None:
    src = (_GATEWAY / "routes" / "shell" / "setup.py").read_text(encoding="utf-8")
    assert "text(" not in src and "tenant_session" not in src and "get_db" not in src
    assert "setup_status(" in src


def test_the_route_is_registered_on_the_shell_router() -> None:
    init = (_GATEWAY / "routes" / "shell" / "__init__.py").read_text(encoding="utf-8")
    assert "shell import setup as _setup" in init


def test_the_registry_has_the_steps_of_the_spec() -> None:
    from gateway.setup_status import START, rows_of

    REGISTRY = rows_of(START)  # the steps of the member, not the company rows
    ids = [s.id for s in REGISTRY]
    assert ids == ["invite_team", "connect_email", "first_project", "ask_assistant",
                   "org_profile", "phone_push", "know_me", "connect_surfaces"]
    # `phone_push` needs web push (task 7135), and `know_me` needs the assistant
    # profile (task 7399). `connect_surfaces` is dark (OB-15a).
    assert [s.id for s in REGISTRY if s.offered] == ["phone_push", "know_me", "connect_surfaces"]
    assert "connect_calendar" not in ids  # waits on CE-10
    assert len(set(ids)) == len(ids)


def test_each_query_names_the_bound_tenant() -> None:
    from gateway.setup_status import _SKIPPED_SQL, REGISTRY, START, rows_of

    for step in REGISTRY:
        # A row with no statement reads the one of a step, or a named reader (SH-12).
        assert step.done_sql or step.same_as or step.reader, step.id
        assert step.done_sql is None or "app.tenant_id" in step.done_sql, step.id
    assert all(s.done_sql for s in rows_of(START))
    assert "app.tenant_id" in _SKIPPED_SQL


def test_audience_filters_by_permission_and_feature() -> None:
    from gateway.setup_status import visible_steps

    assert len(visible_steps()) == 5
    member = visible_steps(permission=lambda p: False, feature=lambda f: True)
    assert [s.id for s in member] == [
        "connect_email", "first_project", "ask_assistant"]
    no_features = visible_steps(permission=lambda p: True, feature=lambda f: False)
    assert [s.id for s in no_features] == ["invite_team", "org_profile"]


def test_time_reading_is_lenient() -> None:
    from gateway.setup_status import _iso, _skipped_ids

    assert _iso(None) is None
    assert _iso("not a time") is None
    assert _iso("2026-11-02T10:00:00Z") == "2026-11-02T10:00:00+00:00"
    assert _skipped_ids([None, "x", {"a": "t", "b": None}, {"c": "t"}]) == {"a", "c"}


@pytest.mark.parametrize(
    ("enabled", "key", "subject", "chat", "shows"),
    [
        (True, "k", "mailto:a@x.test", True, True),
        (False, "k", "mailto:a@x.test", True, False),
        (True, None, "mailto:a@x.test", True, False),
        (True, "k", None, True, False),
        (True, "k", "mailto:a@x.test", False, False),
    ],
)
def test_phone_push_shows_only_where_web_push_serves(
    monkeypatch, enabled, key, subject, chat, shows,
) -> None:
    """Task 7135: the conditions of ``GET /push/public-key``, and no other flag."""
    from gateway.push import flags
    from gateway.setup_status import visible_steps

    monkeypatch.setattr(flags, "enabled", lambda: enabled)
    monkeypatch.setattr(flags, "public_key", lambda: key)
    monkeypatch.setattr(flags, "subject", lambda: subject)
    ids = [s.id for s in visible_steps("org", "a@x.test", feature=lambda f: chat or f != "chat")]
    assert ("phone_push" in ids) is shows


@pytest.mark.parametrize(
    ("on", "orgs", "org", "chat", "shows"),
    [
        (True, "", "8c0f7a52-6d0e-4d0b-9a55-1f3f0c5b7a01", True, True),
        (True, "8c0f7a52-6d0e-4d0b-9a55-1f3f0c5b7a01", "8c0f7a52-6d0e-4d0b-9a55-1f3f0c5b7a01", True, True),
        (True, "8c0f7a52-6d0e-4d0b-9a55-1f3f0c5b7a01", "8c0f7a52-6d0e-4d0b-9a55-1f3f0c5b7a02", True, False),
        (False, "", "8c0f7a52-6d0e-4d0b-9a55-1f3f0c5b7a01", True, False),
        (True, "", "8c0f7a52-6d0e-4d0b-9a55-1f3f0c5b7a01", False, False),
    ],
)
def test_know_me_shows_only_where_the_assistant_profile_is_on(
    monkeypatch, on, orgs, org, chat, shows,
) -> None:
    """Task 7399: with the profile off, the page of the step has no interview."""
    from types import SimpleNamespace

    import acb_common
    from gateway.setup_status import visible_steps

    monkeypatch.setattr(acb_common, "get_settings", lambda: SimpleNamespace(
        assistant_profile_enabled=on, assistant_profile_orgs=orgs))
    ids = [s.id for s in visible_steps(org, "a@x.test", feature=lambda f: chat or f != "chat")]
    assert ("know_me" in ids) is shows


def test_the_close_of_the_chat_hint_is_not_a_question() -> None:
    """Task 7135: the hint writes ``chat_first_message_at`` when a member closes it."""
    from gateway.setup_status import REGISTRY

    sql = next(s for s in REGISTRY if s.id == "ask_assistant").done_sql
    assert "chat_first_message_at" not in sql and "shell_prefs" not in sql
    assert "chat_message" in sql and "member_typed IS NOT FALSE" in sql
    assert "content" not in sql and "m.body" not in sql
    # A tapped example counts, and the words of another person never do.
    assert '"example_ask"' in sql and '"forwarded"' in sql
