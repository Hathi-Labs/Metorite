"""The import check of the two folder check routes, on a real database (STU-STORE-3, task 5574, R8).

The database-free half is ``test_studio_screen_imports.py``. This file runs
``POST /studio/packages/{id}/tree/check`` and ``POST /studio/folder/check``
as the non-privileged app role, so FORCE RLS binds. It reuses the world of
``test_mcp_edge_studio_folder_r8.py``.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_screen_imports_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.

PR 4172 review P1-2: each test runs twice, for an org on
``STUDIO_CODE_FIRST_ORGS`` and for an org off it. Off, the routes refuse a
curated library with main's words, as the browser compile of that org does.
"""

from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from fastapi import HTTPException
from gateway.studio.screen_imports import refusal

from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_mcp_edge_studio_folder_r8 import _app, _check, _check_folder, _new_id
from tests.unit.test_studio_draft_files_r8 import (  # noqa: F401 - fixtures
    _create,
    _each,
    _run,
    _user,
    world,
)
from tests.unit.test_studio_folder_r8 import _revisions

pytestmark = _DB_GATE

BAD = 'import { Button } from "@cc/ui/blocks";\nimport pad from "left-pad";\nexport default () => pad;\n'
GOOD = 'import { Button } from "@cc/ui/blocks";\nimport { format } from "date-fns";\nexport default () => null;\n'


@pytest.fixture(autouse=True)
def _folder_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "studio_folder_orgs", "*")


@pytest.mark.parametrize("code_first", [True, False], ids=["code-first org", "org off code first"])
def test_r8_both_check_routes_name_a_refused_import(world, monkeypatch, code_first) -> None:  # noqa: F811
    monkeypatch.setattr(get_settings(), "studio_code_first_orgs", "*" if code_first else "")
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid = await _create(ana)
        before = _revisions(world, pid)
        tree = await _check(ana, pid, {"pages/visits/index.tsx": BAD})
        fine = await _check(ana, pid, {"pages/visits/index.tsx": GOOD})
        whole = await _check_folder(ana, {**_app(_new_id()), "pages/visits/index.tsx": BAD})
        return pid, before, tree, fine, whole

    pid, before, tree, fine, whole = _run(world, go)
    for found in (tree, fine, whole):
        assert not isinstance(found, HTTPException), found.detail
    want = {"file": "pages/visits/index.tsx", "line": 2, "path": None,
            "message": refusal("left-pad", "index.tsx", {}, vendors=code_first)}
    for found in (tree, whole):
        assert found["ok"] is False
        assert found["problems"] == [want], found["problems"]
    if code_first:
        assert fine["ok"] is True, fine["problems"]
    else:
        # Off the code-first fact, the curated library is refused, with main's words.
        assert fine["problems"] == [{**want, "message": refusal("date-fns", "index.tsx", {}, vendors=False)}]
        assert "or @cc/ui/blocks." in fine["problems"][0]["message"]
    # A check writes nothing.
    assert _revisions(world, pid) == before
