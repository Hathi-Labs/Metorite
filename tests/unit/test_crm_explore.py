"""The Explore screen reads ``GET /crm/aggregate`` and nothing else (CRX 9a, task 6149).

Spec: ``project-docs/specs/crm_complete.md`` section 15, slice 9a. The screen adds no
route. Its choices are the parameters of ``aggregate.aggregate``, and its filters are
the filters of the list. The chat tool ``crm_aggregate`` must send the same
parameters for the same question, so a member and the chat get one number.

The cases sit in one file that the vitest fence ``crmExplore.test.ts`` reads too:
``workbench/control_plane/src/app/crm/components/__fixtures__/explore-params.json``.

Mutations this file catches (R7):

* a screen parameter that the route does not take, or a value that the route
  refuses -> ``test_each_choice_is_a_parameter_that_the_route_takes``;
* a screen that sends a parameter that the chat does not send for the same
  question -> ``test_the_chat_tool_sends_what_the_screen_sends``;
* a flag that gives the screen to an org off the list, or that needs the funnel
  flag -> ``test_the_flag_gives_the_screen_to_the_listed_orgs_only``;
* a second route for the screen -> ``test_the_screen_adds_no_route``.

Hermetic: no gateway, no database, no network.
"""

from __future__ import annotations

import ast
import inspect
import json
import re
from pathlib import Path
from typing import Any

import pytest
from acb_common import get_settings

REPO = Path(__file__).resolve().parents[2]
CRM = REPO / "apps" / "services" / "gateway" / "gateway" / "routes" / "crm"
UI = REPO / "workbench" / "control_plane" / "src" / "app" / "crm"
CASES = json.loads(
    (UI / "components" / "__fixtures__" / "explore-params.json").read_text(encoding="utf-8")
)["cases"]


def _route_params() -> set[str]:
    """The query parameters of ``GET /crm/aggregate``: its own, and each of ``ListParams``."""
    from gateway.routes.crm import aggregate as agg
    from gateway.routes.crm.records import ListParams

    own = set(inspect.signature(agg.aggregate).parameters)
    own -= {"request", "params", "user"}
    return own | set(inspect.signature(ListParams).parameters)


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_each_choice_is_a_parameter_that_the_route_takes(case: dict[str, Any]) -> None:
    from gateway.routes.crm import aggregate as agg
    from gateway.routes.crm import field_sql

    takes = _route_params()
    wire = case["wire"]
    assert set(wire) <= takes, sorted(set(wire) - takes)
    assert wire["entity"] in agg.ENTITIES
    assert wire["measure"] in {*agg.MEASURES, *field_sql.FIELD_MEASURES}
    if "group_by" in wire:
        assert wire["group_by"] in agg.GROUPS
    if "bucket" in wire:
        assert wire["bucket"] in field_sql.BUCKETS
        assert "group_field" in wire and "group_by" not in wire
    # The route refuses these pairs with a 422 (``aggregate._check``).
    assert not ("group_by" in wire and "group_field" in wire)
    assert ("field" in wire) == (wire["measure"] in field_sql.FIELD_MEASURES)
    if wire["measure"] in agg.DEAL_MEASURES or wire.get("group_by") in agg.DEAL_GROUPS:
        assert agg.ENTITIES[wire["entity"]].table == "crm_deals"
    if wire.get("group_by") == "status":
        assert agg.ENTITIES[wire["entity"]].status_table


def test_the_screen_names_the_groups_and_measures_of_the_route() -> None:
    """``lib/exploreUrl.ts`` holds the words of the route. A new word of the route is a new choice."""
    from gateway.routes.crm import aggregate as agg
    from gateway.routes.crm import field_sql

    text = (UI / "lib" / "exploreUrl.ts").read_text(encoding="utf-8")

    def listed(name: str) -> list[str]:
        found = re.search(rf"{name} = \[(.*?)\] as const", text, re.S)
        assert found, name
        return re.findall(r'"([a-z_]+)"', found.group(1))

    assert listed("EXPLORE_GROUPS") == list(agg.GROUPS)
    assert listed("EXPLORE_BUCKETS") == list(field_sql.BUCKETS)
    # The measures: a count, the sum of the amount, and the sum or the average of a field.
    # The route also has ``weighted``, ``min`` and ``max``, and the screen leaves them out.
    assert set(listed("EXPLORE_MEASURES")) <= {*agg.MEASURES, *field_sql.FIELD_MEASURES}
    # Number fields: the types that the screen offers are the types that the route sums.
    ui = (UI / "lib" / "explore.ts").read_text(encoding="utf-8")
    for key, words in (("NUMBER_TYPES", field_sql.MEASURE_TYPES),
                       ("VALUE_TYPES", field_sql.VALUE_GROUP_TYPES),
                       ("DATE_TYPES", field_sql.DATE_TYPES)):
        found = re.search(rf"const {key} = \[(.*?)\] as const", ui, re.S)
        assert found, key
        assert re.findall(r'"([a-z]+)"', found.group(1)) == list(words)


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
async def test_the_chat_tool_sends_what_the_screen_sends(case: dict[str, Any], monkeypatch) -> None:
    """One number for one question: ``crm_aggregate`` sends the parameters of the screen."""
    import acb_skills.crm_tools as tools

    sent: list[dict[str, Any]] = []

    async def _get(path: str, params: dict | None = None, timeout: float = 30.0) -> Any:
        if path != "/crm/aggregate":
            # The tool also reads the catalogue and the mode, for the notes of its answer.
            return {}
        sent.append({k: v for k, v in (params or {}).items() if v is not None})
        return {"entity": case["wire"]["entity"], "measure": case["wire"]["measure"],
                "groups": [], "total": 0, "other": 0, "omitted": 0, "records": 0}

    monkeypatch.setattr(tools, "_get", _get)
    await tools.crm_aggregate(**case["chat"])
    assert len(sent) == 1 and sent[0] == case["wire"]


def test_the_flag_gives_the_screen_to_the_listed_orgs_only(monkeypatch) -> None:
    from gateway.routes.crm import flags

    settings = get_settings()
    for listed, org, want in (("", "acme", False), ("acme", "acme", True), ("acme", "globex", False),
                              ("*", "globex", True), ("Acme, globex", "GLOBEX", True), ("*", None, False)):
        monkeypatch.setattr(settings, "crm_explore_orgs", listed, raising=False)
        # The flag needs no other flag: the funnel list stays empty.
        monkeypatch.setattr(settings, "crm_funnel_orgs", "", raising=False)
        assert flags.explore_allowed(org) is want, (listed, org)


def test_the_screen_adds_no_route() -> None:
    """No file of the routes names Explore as a path, and the mode answer carries the flag."""
    for path in CRM.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"@router\.(get|post|put|patch|delete)\(\s*[\"']/explore", text), path.name
    settings = (CRM / "settings.py").read_text(encoding="utf-8")
    assert "explore=True if mode == \"native\" and explore_allowed(org) else None" in settings
    tree = ast.parse((CRM / "flags.py").read_text(encoding="utf-8"))
    names = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    assert {"crm_explore_orgs", "explore_allowed"} <= names
    # No `require_` guard: the screen reads a route that has its own checks.
    assert "require_explore" not in names
