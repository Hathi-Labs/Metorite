"""BRAIN-10c (task 6773): the search by meaning of Studio records inside company search, with no
database and no vendor.

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-10.md``, "Done when" 13. The reads and the rights are
in ``test_studio_search_meaning_r8.py``. The embed door is the fake of
``test_company_search_meaning.py``, so each call to it is counted.
"""
from __future__ import annotations

import asyncio
import inspect
from typing import Any

import pytest
from acb_common import get_settings
from gateway.retrieval import company, sources
from gateway.studio import search, search_meaning

from tests.unit.test_company_search_meaning import _ask, world  # noqa: F401
from tests.unit.test_company_search_recency import recency  # noqa: F401
from tests.unit.test_company_search_sources import ALL, ORG, apps, member  # noqa: F401

FLAGS = ("studio_orgs", "studio_search_orgs", "studio_field_sensitivity_orgs",
         "studio_search_meaning_orgs")
#: A member with each app of the tests of company search, and Studio.
WHO = (*ALL, "studio")


def _found(rid: str) -> search.Found:
    return search.Found(package_id="p", package_name="Notes", object_name="note", record_id=rid,
                        title=rid, snippet="", updated_at=None)


@pytest.fixture
def studio(world, monkeypatch):  # noqa: F811
    """Company search with the flags of Studio on. ``s-word`` matches the words, and ``s-near``
    matches by meaning only."""
    for key in FLAGS:
        monkeypatch.setattr(get_settings(), key, "*", raising=False)
    world.budgets = []

    async def words(user: Any, q: str, k: int, *, budget_s: float | None = None) -> list[Any]:
        return [_found("s-word")]

    async def meaning(user: Any, q: str, k: int, *, vector: Any,
                      budget_s: float | None = None) -> list[Any]:
        world.budgets.append(budget_s)
        return [] if await vector(q) is None else [_found("s-near"), _found("s-word")]

    monkeypatch.setattr(search, "search_records", words)
    monkeypatch.setattr(search_meaning, "search_by_meaning", meaning)
    return world


def _studio_ids(answer: dict[str, Any]) -> list[str]:
    return [h["id"].rsplit("/", 1)[1] for h in answer["hits"] if h["app"] == "studio"]


def test_one_turn_makes_one_embed_for_all_sources(studio) -> None:
    """Studio, Email and Knowledge ask in one turn. A record of both lists shows once."""
    answer = asyncio.run(_ask(user=member(*WHO)))
    assert len(studio.door) == 1
    assert sorted(_studio_ids(answer)) == ["s-near", "s-word"]
    assert {"m-near", "k-near"} <= {h["id"] for h in answer["hits"]}
    [budget] = studio.budgets
    assert 0 < budget <= company.TOTAL_BUDGET_S - company.MEANING_RESERVE_S


@pytest.mark.parametrize("fault", ["none", "late", "raises"])
def test_a_failed_or_late_embed_keeps_the_word_hits(studio, monkeypatch, fault) -> None:
    if fault == "none":
        studio.vector = None
    elif fault == "late":
        studio.door_delay = 9.0
        monkeypatch.setattr(company, "EMBED_BUDGET_S", 0.2)
    else:
        async def broken(*_a: Any, **_kw: Any) -> Any:
            raise RuntimeError("down")
        monkeypatch.setattr(search_meaning, "search_by_meaning", broken)
    answer = asyncio.run(_ask(user=member(*WHO)))
    assert _studio_ids(answer) == ["s-word"]


@pytest.mark.parametrize(("error", "said"), [
    (search_meaning.MeaningFailed("down"), "failed"), (TimeoutError("late"), "timed_out")])
def test_a_studio_search_that_failed_is_said_when_no_other_source_answered(
        studio, monkeypatch, error, said) -> None:
    """BRAIN-10e. The word hits stay, and an answer of another source gives ``ran``. The search fails
    before it asks for the vector, as it does when the list of apps cannot be read."""
    async def broken(*_a: Any, **_kw: Any) -> Any:
        raise error
    monkeypatch.setattr(search_meaning, "search_by_meaning", broken)
    both = asyncio.run(_ask(user=member(*WHO)))
    monkeypatch.setattr(get_settings(), "knowledge_embed", "")
    monkeypatch.setattr(get_settings(), "email_semantic_search_enabled", False)
    alone = asyncio.run(_ask(user=member(*WHO)))
    assert (both["meaning"], alone["meaning"]) == ("ran", said)
    assert _studio_ids(both) == _studio_ids(alone) == ["s-word"]


@pytest.mark.parametrize("off", FLAGS)
def test_with_a_flag_off_studio_asks_no_vector(studio, monkeypatch, off) -> None:
    monkeypatch.setattr(get_settings(), off, "")
    monkeypatch.setattr(get_settings(), "knowledge_embed", "")
    monkeypatch.setattr(get_settings(), "email_semantic_search_enabled", False)
    answer = asyncio.run(_ask(user=member(*WHO)))
    assert studio.door == [] and studio.budgets == []
    assert "s-near" not in _studio_ids(answer)


def test_the_source_itself_asks_the_flags(studio, monkeypatch) -> None:
    async def vector(_q: str) -> list[float]:
        return [1.0]

    find = sources.REGISTRY["studio"].find
    assert len(asyncio.run(find(member(*WHO), "w", 5, vector=vector))) == 2
    for key in FLAGS:
        monkeypatch.setattr(get_settings(), key, "")
        assert asyncio.run(find(member(*WHO), "w", 5, vector=vector)) == [], key
        monkeypatch.setattr(get_settings(), key, ORG)


def test_a_member_with_no_studio_gets_no_hit_and_no_read(studio) -> None:
    async def vector(_q: str) -> list[float]:
        return [1.0]

    assert asyncio.run(sources.REGISTRY["studio"].find(member("email"), "w", 5,
                                                       vector=vector)) == []
    assert studio.budgets == []


def test_the_module_writes_no_sql_and_cancels_no_statement() -> None:
    source = inspect.getsource(search_meaning)
    assert "sqlalchemy" not in source and "execute(" not in source and "wait_for" not in source
