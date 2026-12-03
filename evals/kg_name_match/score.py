"""The checks and the score of the KG-V1 gold set. Pure, and no model.

Spec: ``project-docs/specs/semantic_model.md`` §15.7. A scorer gives one pick
or no pick for each set. A set whose truth is ``None`` has no right pick.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

GOLD = Path(__file__).with_name("gold.json")
BASELINE = Path(__file__).with_name("baseline.json")

#: The thresholds of §15.7. A proposal until the owner confirms it.
MIN_PRECISION = 0.98
MIN_COVERAGE = 0.25

CATEGORIES = ("full_name_one", "name_variant", "first_name_one", "company_breaks_tie",
              "domain_breaks_tie", "tie", "shared_box", "role_record", "first_name_stub",
              "no_name", "new_person")
#: A set of these categories has no right pick.
NO_PICK = ("tie", "shared_box", "role_record", "first_name_stub", "no_name", "new_person")

#: The keys of a candidate. Another key is a fault.
CANDIDATE_KEYS = frozenset({"id", "kind", "name", "company", "company_domain"})
#: The most candidates of one set: five records on one key link nothing
#: (``graph.SHARED_KEY_MIN``).
MAX_CANDIDATES = 4
_EXAMPLE = ".example.com"


def load(path: Path = GOLD) -> list[dict[str, Any]]:
    return json.loads(path.read_text(encoding="utf-8"))["sets"]


def digest(path: Path = GOLD) -> str:
    """The hash of the gold set. The baseline records it, so a changed label
    is a change of both files."""
    return hashlib.sha256(path.read_text(encoding="utf-8").encode("utf-8")).hexdigest()


def _candidate_problems(sid: str, kind: Any, c: dict[str, Any]) -> list[str]:
    found: list[str] = []
    if set(c) != CANDIDATE_KEYS:
        found.append(f"{sid}: a candidate has other keys")
    # The graph: a phone key gives CRM contacts only. ``people.phone`` is private.
    allowed = ("contact",) if kind == "phone" else ("person", "contact")
    if c.get("kind") not in allowed:
        found.append(f"{sid}: the graph cannot give this candidate kind")
    if c.get("kind") == "person" and (c.get("company") or c.get("company_domain")):
        found.append(f"{sid}: a person has no company")
    host = c.get("company_domain")
    if host is not None and not str(host).endswith(_EXAMPLE):
        found.append(f"{sid}: a company domain must be a reserved example domain")
    if "@" in str(c.get("name")) or not str(c.get("name") or "").strip():
        found.append(f"{sid}: a candidate needs a name, with no address")
    return found


def problems(sets: list[dict[str, Any]]) -> list[str]:
    """Each fault of the gold set. Empty when the set is sound."""
    found: list[str] = []
    seen: set[str] = set()
    for s in sets:
        sid, kind = str(s.get("id")), s.get("kind")
        candidates = s.get("candidates") or []
        ids = [c.get("id") for c in candidates]
        if sid in seen:
            found.append(f"{sid}: the set id repeats")
        seen.add(sid)
        if s.get("category") not in CATEGORIES:
            found.append(f"{sid}: unknown category")
        if kind not in ("address", "phone"):
            found.append(f"{sid}: unknown kind")
        if not 2 <= len(ids) <= MAX_CANDIDATES or len(set(ids)) != len(ids):
            found.append(f"{sid}: a set needs 2 to {MAX_CANDIDATES} candidates with their own ids")
        for c in candidates:
            found.extend(_candidate_problems(sid, kind, c))
        if s.get("truth") is not None and s["truth"] not in ids:
            found.append(f"{sid}: the truth is not a candidate")
        if (s.get("truth") is None) != (s.get("category") in NO_PICK):
            found.append(f"{sid}: the truth does not fit the category")
        ident, shown = str(s.get("identifier")), str(s.get("display_name"))
        if kind == "address" and not (ident.count("@") == 1 and ident.endswith(_EXAMPLE)):
            found.append(f"{sid}: an address must use a reserved example domain")
        if kind == "phone" and not (ident.startswith("+999") and ident[1:].isdigit()):
            found.append(f"{sid}: a phone number must use the unassigned code +999")
        if "@" in shown and shown != ident:
            found.append(f"{sid}: a display name holds another address")
    for category in CATEGORIES:
        if not any(s.get("category") == category for s in sets):
            found.append(f"{category}: no set")
    return found


@dataclass(frozen=True)
class Score:
    sets: int
    picks: int
    right: int
    #: Right picks of all picks. ``None`` with no pick.
    precision: float | None
    #: Sets with one pick, of all sets.
    coverage: float
    wrong: tuple[str, ...]

    @property
    def passes(self) -> bool:
        return (self.precision is not None and self.precision >= MIN_PRECISION
                and self.coverage >= MIN_COVERAGE)


def score(sets: list[dict[str, Any]], picks: Mapping[str, str | None]) -> Score:
    """Score *picks* (set id to candidate id, or ``None``). A pick of a set
    with no truth is wrong. A set id that the gold set does not hold raises."""
    known = {s["id"] for s in sets}
    unknown = sorted(set(picks) - known)
    if unknown:
        raise ValueError(f"picks for unknown sets: {unknown}")
    made = [(s["id"], picks[s["id"]], s["truth"]) for s in sets if picks.get(s["id"])]
    wrong = tuple(sid for sid, pick, truth in made if pick != truth)
    right = len(made) - len(wrong)
    return Score(sets=len(sets), picks=len(made), right=right,
                 precision=right / len(made) if made else None,
                 coverage=len(made) / len(sets) if sets else 0.0, wrong=wrong)
