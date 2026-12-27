"""The flag, and the list of label writers (task 6680, no database).

Spec: ``email_app_master_plan.md`` §6.6.1, criterion 12 of "Done when". A label
that Metorite writes must leave a note, or the label learner can take it for an
act of the member (``own_labels.py``). So this file lists each ``.set_labels(``
call in ``gateway/routes``. A new one must leave a note, or go on the list
:data:`_NO_NOTE` with a reason. The R8 half is ``test_email_own_labels_r8.py``.
"""
from __future__ import annotations

import ast
import subprocess
from collections import defaultdict
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_ROUTES = _ROOT / "apps" / "services" / "gateway" / "gateway" / "routes"

#: ``{(file, function): the helper that leaves the note}``. The function calls
#: the helper itself. ``push_label`` cannot, because it touches no database, so
#: each function that calls IT must name ``mirror_label``.
_NOTED = {
    ("email/automation/actions.py", "remove_label"): "mirror_removal",
    ("email/automation/runner.py", "undo_execution"): "mirror_removal",
    ("email/transport/messages.py", "update_message"): "note",
}
_PUSH = ("email/automation/actions.py", "push_label")

_S2 = "S2 of task 6680: a race there can still teach a false exclude pattern"
_S2_ADD = "S2 of task 6680: it only adds, so a race can still teach a false include pattern"
#: The writers with no note, and why. ``*`` is each function of the file: the
#: sweep only sends labels, and PR 5110 moves its one call.
_NO_NOTE = {
    ("email/automation/replyzero.py", "_reconcile_thread_labels"): _S2,
    ("email/automation/label_settle.py", "_push_rounds"): _S2,
    ("email/automation/mark_done.py", "_push_state"): _S2,
    ("email/automation/label_sweep.py", "*"): _S2,
    ("email/automation/followups.py", "_remind"): _S2_ADD,
    ("tasks/capture_email.py", "_tag_thread_task_category"): _S2_ADD,
    ("email/automation/stale_labels.py", "set_labels"):
        "a wrapper: it passes the call of its caller on, for the reconcile",
}


def _functions(path: Path) -> list[tuple[str, ast.AST]]:
    """Each outermost function or method of *path*, with its name."""
    out: list[tuple[str, ast.AST]] = []

    def _walk(node: ast.AST) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef):
                out.append((child.name, child))
            else:
                _walk(child)

    _walk(ast.parse(path.read_text(encoding="utf-8")))
    return out


def _called(node: ast.AST) -> set[str]:
    """The names that *node* calls, or passes on as ``partial(name, ...)``."""
    names = set()
    for call in ast.walk(node):
        if isinstance(call, ast.Call):
            for part in (call.func, *call.args):
                if isinstance(part, ast.Attribute):
                    names.add(part.attr)
                elif isinstance(part, ast.Name):
                    names.add(part.id)
    return names


def _python_files() -> list[Path]:
    got = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard",
         "--", "*.py"], cwd=_ROUTES, capture_output=True, text=True,
        encoding="utf-8", check=True)
    return [_ROUTES / line for line in got.stdout.splitlines()]


def test_each_label_writer_leaves_a_note_or_has_a_reason() -> None:
    writers: dict[tuple[str, str], set[str]] = defaultdict(set)
    pushers: dict[tuple[str, str], set[str]] = {}
    sites: dict[tuple[str, str], int] = {}
    outside = defaultdict(int)
    for path in _python_files():
        body = path.read_text(encoding="utf-8")
        if "set_labels" not in body and "push_label" not in body:
            continue
        name = path.relative_to(_ROUTES).as_posix()
        for function, node in _functions(path):
            calls = _called(node)
            if (name, "*") in _NO_NOTE:
                function = "*"
            outside[name] += sum(
                isinstance(n, ast.Attribute) and n.attr == "set_labels"
                for n in ast.walk(node))
            if "set_labels" in calls:
                writers[name, function] |= calls
                sites[name, function] = sum(
                    isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                    and n.func.attr == "set_labels" for n in ast.walk(node))
            if "push_label" in calls:
                pushers[name, function] = calls
        total = sum(isinstance(n, ast.Attribute) and n.attr == "set_labels"
                    for n in ast.walk(ast.parse(body)))
        assert outside[name] == total, f"{name} writes a label in no function"
    assert set(writers) == {*_NOTED, *_NO_NOTE, _PUSH}, (
        "A new label writer needs a note (own_labels.note), or a line in "
        "_NO_NOTE with a reason. A line of a writer that is gone must go too.")
    # A second call in a function of the list needs a look too.
    twice = {writer for writer, count in sites.items() if count > 1}
    assert twice == {("email/automation/replyzero.py", "_reconcile_thread_labels")}
    for writer, helper in _NOTED.items():
        assert helper in writers[writer], f"{writer} leaves no note"
    assert pushers, "nobody calls push_label"
    for pusher, calls in pushers.items():
        assert "mirror_label" in calls, f"{pusher} pushes a label with no note"


def test_the_two_mirrors_leave_the_note_after_their_update() -> None:
    """The note comes last, so a writer holds the row of the mail first. A
    note before the UPDATE can deadlock with a second writer of the mail."""
    actions = _ROUTES / "email" / "automation" / "actions.py"
    found = 0
    for name, node in _functions(actions):
        if name not in ("mirror_label", "mirror_removal"):
            continue
        found += 1
        lines = {call.func.attr: call.lineno for call in ast.walk(node)
                 if isinstance(call, ast.Call)
                 and isinstance(call.func, ast.Attribute)}
        assert lines["execute"] < lines["note"], name
    assert found == 2


@pytest.mark.parametrize(("value", "want"), [
    ("", False), (" , ", False), ("*", True),
    ("11111111-1111-1111-1111-111111111111", True),
    ("22222222-2222-2222-2222-222222222222", False),
])
def test_the_flag_names_an_org(monkeypatch, value, want) -> None:
    from acb_common import get_settings
    from acb_common.db import bind_tenant, release_tenant
    from gateway.routes.email.automation.own_labels import own_label_on

    org = "11111111-1111-1111-1111-111111111111"
    monkeypatch.setattr(get_settings(), "email_own_label_orgs", value)
    assert own_label_on(org) is want
    token = bind_tenant(org)
    try:
        assert own_label_on() is want
    finally:
        release_tenant(token)


def test_the_flag_fails_closed(monkeypatch) -> None:
    import acb_common
    from gateway.routes.email.automation.own_labels import own_label_on

    def _raises() -> None:
        raise RuntimeError("no settings")

    monkeypatch.setattr(acb_common, "get_settings", _raises)
    assert own_label_on("11111111-1111-1111-1111-111111111111") is False


def test_the_flag_is_off_by_default() -> None:
    from acb_common.settings import Settings

    assert Settings.model_fields["email_own_label_orgs"].default == ""
