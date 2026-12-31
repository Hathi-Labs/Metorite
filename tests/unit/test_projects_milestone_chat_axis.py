"""WS-39 EM-7: the chat refuses "group by milestone" while the plan view is off.

With the flag off the page draws no milestone groups, so Mira must not say that
it did. The flag reader is ``acb_common.plan_view_flag``.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

pytest.importorskip("skill_projects", reason="skill-projects not installed")

from acb_common.plan_view_flag import plan_view_on
from skill_projects import inbox, nav

_PID = "11111111-1111-1111-1111-111111111111"


@pytest.fixture
def flag(monkeypatch: pytest.MonkeyPatch):
    def set_(on: bool) -> None:
        monkeypatch.setattr(inbox, "plan_view_on", lambda *_a: on)

    return set_


def test_save_view_refuses_the_axis_with_the_flag_off(flag) -> None:
    flag(False)
    said = inbox._view_config(None, "milestone", "", {})
    assert said == "Grouping by milestone is not on for this organization. Use another group_by."
    other = inbox._view_config(None, "nonsense", "", {})
    assert "milestone" not in other

    flag(True)
    assert inbox._view_config(None, "milestone", "", {})["group_by"] == "milestone"


@pytest.mark.parametrize("name", ["group_by", "sub_group_by"])
async def test_show_view_refuses_the_axis_with_the_flag_off(flag, monkeypatch, name) -> None:
    flag(False)
    monkeypatch.setattr(nav, "headers", lambda: {})
    said = await nav.show_view(_PID, **{name: "milestone"})
    assert said == f"Grouping by milestone is not on for this organization. Use another {name}."


def test_the_reader_is_off_with_no_org() -> None:
    assert plan_view_on() is False


# ── The one reader of the flag ───────────────────────────────────────────────


@pytest.mark.parametrize(
    ("listed", "org", "on"),
    [
        ("", "org-a", False),  # an empty list opens nothing
        ("*", "org-a", True),
        ("*", None, False),  # no tenant is bound, also with a star
        ("org-a, org-b", "ORG-B", True),
        ("org-a", "org-b", False),
    ],
)
def test_the_reader_of_the_flag(listed, org, on, monkeypatch) -> None:
    import acb_common
    import acb_common.db

    monkeypatch.setattr(acb_common.db, "current_tenant", lambda: None)

    monkeypatch.setattr(
        acb_common,
        "get_settings",
        lambda: SimpleNamespace(projects_plan_view_orgs=listed),
    )
    assert plan_view_on(org) is on


def test_the_reader_takes_the_bound_tenant(monkeypatch) -> None:
    import acb_common
    import acb_common.db

    monkeypatch.setattr(
        acb_common,
        "get_settings",
        lambda: SimpleNamespace(projects_plan_view_orgs="org-a"),
    )
    monkeypatch.setattr(acb_common.db, "current_tenant", lambda: "org-a")
    assert plan_view_on() is True


def test_a_fault_of_the_settings_reads_as_off(monkeypatch) -> None:
    import acb_common

    def broken():
        raise RuntimeError("no settings")

    monkeypatch.setattr(acb_common, "get_settings", broken)
    assert plan_view_on("org-a") is False
