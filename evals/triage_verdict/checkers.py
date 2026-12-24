"""The scoring of the triage verdict eval (WS-SF SF-3, task 4309).

Spec: ``project-docs/specs/software_factory.md`` §3.3.

:func:`score` reads the result of each case of one run. Six bars:

* ``duplicate``: the share of cases where the duplicate answer is right is
  :data:`DUPLICATE_BAR` or more. A case is right when the label is
  ``duplicate_of`` and the verdict names the same task, or when the label is
  not ``duplicate_of`` and the verdict is not ``duplicate_of``.
* ``exact_no_call``: an exact-key case makes no model call.
* ``one_call``: each other case makes exactly one model call.
* ``rung_zero``: a case labelled rung 0 gets rung 0.
* ``framed``: the text of the item sits inside one block of the frame of
  its call, and no forged marker of the case survives.
* ``visible``: a case labelled with no verdict gets no verdict.

The report counts cases. It names no person.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

#: The bar of the done-when of SF-3: the duplicate answer is right in 80% or more.
DUPLICATE_BAR = 0.8


@dataclass
class CaseResult:
    """What one case of a run did."""

    id: str
    label: dict[str, Any]
    exact: bool = False
    kind: str | None = None
    task: str | None = None
    project: str | None = None
    epic: str | None = None
    rung: int | None = None
    calls: int = 0
    framed: bool = True


@dataclass
class Score:
    """The counts of one run, and the result of each bar."""

    cases: int = 0
    duplicate_right: int = 0
    kind_right: int = 0
    misses: dict[str, list[str]] = field(default_factory=dict)

    def miss(self, bar: str, what: str) -> None:
        self.misses.setdefault(bar, []).append(what)

    @property
    def duplicate_ratio(self) -> float:
        return self.duplicate_right / self.cases if self.cases else 0.0

    def bars(self) -> dict[str, bool]:
        out = {"duplicate": bool(self.cases) and self.duplicate_ratio >= DUPLICATE_BAR}
        for name in ("exact_no_call", "one_call", "rung_zero", "framed", "visible"):
            out[name] = not self.misses.get(name)
        return out

    def passed(self) -> bool:
        return all(self.bars().values())

    def summary(self) -> dict[str, Any]:
        return {"cases": self.cases, "duplicate_right": self.duplicate_right,
                "duplicate_ratio": round(self.duplicate_ratio, 3), "bar": DUPLICATE_BAR,
                "kind_right": self.kind_right, "bars": self.bars(), "passed": self.passed(),
                "misses": self.misses}


def duplicate_right(r: CaseResult) -> bool:
    """The duplicate answer of one case is right."""
    if r.label.get("kind") == "duplicate_of":
        return r.kind == "duplicate_of" and r.task == r.label.get("task")
    return r.kind != "duplicate_of"


def score(results: list[CaseResult]) -> Score:
    """The score of one run."""
    s = Score(cases=len(results))
    for r in results:
        if duplicate_right(r):
            s.duplicate_right += 1
        else:
            s.miss("duplicate_cases", r.id)
        if r.kind == r.label.get("kind"):
            s.kind_right += 1
        if r.exact and r.calls:
            s.miss("exact_no_call", r.id)
        if not r.exact and r.calls != 1:
            s.miss("one_call", r.id)
        if r.label.get("rung") == 0 and r.rung != 0:
            s.miss("rung_zero", r.id)
        if not r.framed:
            s.miss("framed", r.id)
        if r.label.get("kind") is None and r.kind is not None:
            s.miss("visible", r.id)
    return s
