"""Task 5134 (D-EM-4): the origin rule of the my-tasks projection, hermetic.

``routes/tasks/email_origin.py`` owns the rule. The R8 proof on each read
route is ``test_my_task_email_origin_r8.py``. This file holds:

1. The rule of ``public_origin``: an email origin keeps its kind only.
2. ``reveal_owned_origins``: one query, the viewer bound, and a failure that
   leaves the stripped form.
3. The source fence (R7). Each function in ``personal.py`` that calls
   ``_project_task`` is named here. A new caller fails until a person says
   whether it shows the owner the full origin. ``_project_task`` writes the
   origin through ``public_origin`` only.

Hermetic: no Postgres, no network.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
from types import SimpleNamespace

from gateway.routes.tasks.email_origin import (
    MAIL_KEYS,
    public_origin,
    reveal_owned_origins,
)

_PERSONAL = (Path(__file__).resolve().parents[2]
             / "apps/services/gateway/gateway/routes/projects/personal.py")

FULL = {"kind": "email", "account_id": "a1", "email_id": "m1", "thread_id": "t1",
        "subject": "Quote", "from_name": "Sanjay", "from_email": "s@x.example",
        "body": "text", "commitment": True}

#: The callers that give the owner the full origin back on their page.
REVEALS = {"my_inbox", "led_projects_for", "_read_my_task", "my_calendar"}
#: The callers that keep the stripped form for everybody. Their rows feed the
#: My Day feed and the due push, and neither reads the origin.
KIND_ONLY = {"my_due_rows", "my_quiet_tasks", "my_unblocked_since", "my_due_ahead"}


# ── 1. The rule ─────────────────────────────────────────────────────────────

def test_an_email_origin_keeps_its_kind_only() -> None:
    assert public_origin(FULL) == {"kind": "email"}
    assert public_origin(json.dumps(FULL)) == {"kind": "email"}
    assert public_origin({**FULL, "kind": " Email "}) == {"kind": "email"}
    assert public_origin({**FULL, "new_mail_key": "x"}) == {"kind": "email"}


def test_nothing_and_an_unreadable_origin_give_none() -> None:
    assert public_origin(None) is None
    assert public_origin("{not json") is None
    assert public_origin("[1, 2]") is None
    assert public_origin(7) is None


def test_another_kind_passes_through_less_any_mail_key() -> None:
    wa = {"kind": "whatsapp", "chat_id": "c", "wa_chat_id": "w",
          "wa_message_id": "m", "sender_name": "N", "commitment": True}
    assert public_origin(wa) == wa
    meeting = {"kind": "meeting", "meeting_id": "x", "segment_ids": ["s"]}
    assert public_origin(meeting) == meeting
    odd = {"kind": "import", "run_id": "r", "subject": "S", "account_id": "a"}
    assert public_origin(odd) == {"kind": "import", "run_id": "r"}
    assert {"subject", "from_name", "from_email", "account_id",
            "thread_id", "email_id", "body"} <= MAIL_KEYS


# ── 2. The owner step ───────────────────────────────────────────────────────

class _Nested:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class _DB:
    def __init__(self, rows=(), fail: bool = False) -> None:
        self.rows, self.fail, self.calls = list(rows), fail, []

    def begin_nested(self):
        return _Nested()

    async def execute(self, statement, params):
        self.calls.append((str(statement), params))
        if self.fail:
            raise RuntimeError("boom")
        return SimpleNamespace(fetchall=lambda: self.rows)


async def test_the_owner_gets_the_full_origin_in_one_query() -> None:
    tasks = [{"id": "1", "origin": {"kind": "email"}},
             {"id": "2", "origin": {"kind": "email"}},
             {"id": "3", "origin": None},
             {"id": "4", "origin": {"kind": "whatsapp"}}]
    db = _DB(rows=[SimpleNamespace(id="1", origin=json.dumps(FULL)),
                   SimpleNamespace(id="2", origin={"kind": "whatsapp"})])
    await reveal_owned_origins(db, "Owner@X.example", tasks)
    (sql, params), = db.calls
    assert params == {"ids": ["1", "2"], "viewer": "Owner@X.example"}
    assert "LOWER(a.user_id) = LOWER(:viewer)" in sql
    assert "a.organization_id = t.organization_id" in sql
    assert tasks[0]["origin"] == FULL
    # A row that the query gives with another kind changes nothing.
    assert tasks[1]["origin"] == {"kind": "email"}
    assert tasks[2]["origin"] is None and tasks[3]["origin"] == {"kind": "whatsapp"}


async def test_no_viewer_and_no_email_row_run_no_query() -> None:
    db = _DB()
    await reveal_owned_origins(db, "", [{"id": "1", "origin": {"kind": "email"}}])
    await reveal_owned_origins(db, "a@x", [{"id": "1", "origin": None}])
    assert db.calls == []


async def test_a_failed_query_keeps_the_stripped_form() -> None:
    tasks = [{"id": "1", "origin": {"kind": "email"}}]
    await reveal_owned_origins(_DB(fail=True), "a@x", tasks)
    assert tasks[0]["origin"] == {"kind": "email"}


# ── 3. The source fence ─────────────────────────────────────────────────────

def _functions() -> dict[str, ast.AST]:
    tree = ast.parse(_PERSONAL.read_text(encoding="utf-8"))
    return {n.name: n for n in ast.walk(tree)
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}


def _calls(node: ast.AST, name: str) -> bool:
    return any(isinstance(c, ast.Call) and isinstance(c.func, ast.Name)
               and c.func.id == name for c in ast.walk(node))


def test_each_caller_of_the_projection_is_named() -> None:
    callers = {name for name, fn in _functions().items()
               if name != "_project_task" and _calls(fn, "_project_task")}
    assert callers == REVEALS | KIND_ONLY, (
        "A new caller of _project_task. Name it in REVEALS (it calls "
        "reveal_owned_origins) or in KIND_ONLY (no reader of its rows shows "
        f"the mail). Found: {sorted(callers)}")


def test_each_revealing_caller_calls_the_owner_step() -> None:
    fns = _functions()
    for name in REVEALS:
        assert _calls(fns[name], "reveal_owned_origins"), name


def test_the_projection_writes_the_origin_through_the_rule() -> None:
    fn = _functions()["_project_task"]
    writes = [n for n in ast.walk(fn) if isinstance(n, ast.Assign)
              and any(isinstance(t, ast.Subscript)
                      and isinstance(t.slice, ast.Constant)
                      and t.slice.value == "origin" for t in n.targets)]
    assert len(writes) == 1
    value = writes[0].value
    assert isinstance(value, ast.Call) and getattr(value.func, "id", "") == "public_origin"
