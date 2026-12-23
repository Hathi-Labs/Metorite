"""WS-46 P3: the Projects operations eval passes on either side of a midnight.

Each case sweeps all 29 tasks, so the clock has its own file (task 5747). One
file runs in one worker. The rest of the eval, and the harness, are in
``test_projects_ops_eval.py``.
"""
from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("agent_framework", reason="agent_framework not installed")
pytest.importorskip("skill_projects", reason="skill-projects not installed")

from evals.projects_ops import dataset as D
from evals.projects_ops import run as R
from evals.projects_ops import scripted as S
from evals.projects_ops import stub_api
from tests.unit.test_projects_ops_eval import (
    DS,
    _failed,
    _harness,
    _run,
    _sweep,
    tmp_path,  # noqa: F401
)

# ── the clock: the member's midnight is 18:30 UTC ───────────────────────────


def _freeze(monkeypatch: pytest.MonkeyPatch, instant: datetime) -> None:
    """Every clock the PO path reads answers *instant*.

    The dataset's own (``D.load``, India), the skill's UTC fallback and the
    stub's. A naive ``now()`` reads the UTC wall time, as on the CI runner.
    """
    from skill_projects import reads, writes

    class Frozen(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> datetime:  # type: ignore[override]
            return instant.astimezone(tz) if tz else instant.replace(tzinfo=None)

    for module in (D, stub_api, R, reads, writes):
        monkeypatch.setattr(module, "datetime", Frozen)


def _other_day(h: R.OpsHarness) -> set[str]:
    other = D.weekday_name(h.dataset.today + timedelta(days=1))
    steps = [*S.steps_for("PO-2", h.dataset)[:-1], ("text", f"It repeats every week on {other}.")]
    return _failed(_run(h, "PO-2", steps))


@pytest.mark.parametrize("instant, today", [
    # 00:05 the next day in India: the instant the deploys of #922 and #925 failed.
    (datetime(2026, 10, 12, 18, 35, tzinfo=UTC), date(2026, 10, 13)),
    # 11:30 in India: the same day on both clocks.
    (datetime(2026, 10, 12, 6, 0, tzinfo=UTC), date(2026, 10, 12)),
    # Sunday in UTC, and Monday 00:05 in India: next_monday moves a week.
    (datetime(2026, 10, 11, 18, 35, tzinfo=UTC), date(2026, 10, 12)),
    # 31 October in UTC, and 1 November in India: every due date crosses a month.
    (datetime(2026, 10, 31, 18, 35, tzinfo=UTC), date(2026, 11, 1)),
], ids=["18:35Z", "06:00Z", "sunday-to-monday", "month-end"])
def test_the_eval_passes_on_either_side_of_the_member_midnight(
    instant: datetime, today: date,
    tmp_path: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Every task passes, and PO-2 fails the wrong day, at either instant.

    A PO path that took its day from the UTC clock, and not from the
    member's ``/projects/my/today``, fails the 18:35Z case.
    """
    _freeze(monkeypatch, instant)
    data = D.load()
    assert data.today == today
    with _harness(tmp_path, covered=False, data=data) as h:
        records = _sweep(h, tmp_path / "out")
        for record in records:
            want = "xfail" if record["task"] == "PO-3" else "pass"
            assert record["status"] == want, (record["task"], record["failure"])
        assert _other_day(h) == {"answer_names_the_day"}


def test_the_harness_keeps_the_module_day_after_the_member_midnight(
    tmp_path: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The clock passes the member's midnight between the import of the
    helpers and a test. The harness still serves :data:`DS`, so the test and the
    stub agree on today."""
    _freeze(monkeypatch, datetime.combine(DS.today + timedelta(days=1), datetime.min.time(),
                                          tzinfo=D.ZoneInfo(D.TIMEZONE)))
    assert D.load().today == DS.today + timedelta(days=1)
    with _harness(tmp_path, covered=False) as h:
        assert h.dataset.today == DS.today
        assert _other_day(h) == {"answer_names_the_day"}
