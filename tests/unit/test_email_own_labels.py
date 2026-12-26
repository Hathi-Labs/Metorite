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
    ("email/automation/replyzero.py", "_reconcile_thread_labels"): "note_all",
    ("tasks/capture_email.py", "_tag_thread_task_category"): "note",
}
#: ``{(file, function): the function of the file that leaves the note}``. No
#: session is open at the call, so the block right before it leaves the note.
_NOTED_BEFORE = {
    ("email/automation/label_settle.py", "_push_rounds"): "_mirror_step",
    ("email/automation/label_sweep.py", "_send"): "_settle_here",
    ("email/automation/followups.py", "_remind"): "_look_and_mirror",
}
#: ``_push_state`` touches no database either, and it has these two callers.
#: ``settle_labels`` leaves the note of the second one.
_STATE = ("email/automation/mark_done.py", "_push_state")
_STATE_CALLERS = {"converge": "note_all", "recheck_after_io": "settle_labels",
                  "settle_labels": "note_all"}
_PUSH = ("email/automation/actions.py", "push_label")

#: The writers with no note, and why.
_NO_NOTE = {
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
    assert set(writers) == {
        *_NOTED, *_NOTED_BEFORE, *_NO_NOTE, _PUSH, _STATE}, (
        "A new label writer needs a note (own_labels.note), or a line in "
        "_NO_NOTE with a reason. A line of a writer that is gone must go too.")
    # A second call in a function of the list needs a look too.
    twice = {writer for writer, count in sites.items() if count > 1}
    assert twice == {("email/automation/replyzero.py", "_reconcile_thread_labels")}
    for writer, helper in _NOTED.items():
        assert helper in writers[writer], f"{writer} leaves no note"
    for (name, function), before in _NOTED_BEFORE.items():
        calls = _called(dict(_functions(_ROUTES / name))[before])
        assert calls & {"note", "note_all"}, f"{before} leaves no note"
        assert function in {f for f, _ in _functions(_ROUTES / name)}
    state = {f: _called(node) for f, node in _functions(_ROUTES / _STATE[0])}
    assert {f for f, calls in state.items() if "_push_state" in calls} == {
        "converge", "recheck_after_io"}, "a new caller of _push_state"
    assert [p.relative_to(_ROUTES).as_posix() for p in _python_files()
            if "_push_state" in p.read_text(encoding="utf-8")] == [_STATE[0]]
    for function, helper in _STATE_CALLERS.items():
        assert helper in state[function], f"{function} leaves no note"
    assert pushers, "nobody calls push_label"
    for pusher, calls in pushers.items():
        assert "mirror_label" in calls, f"{pusher} pushes a label with no note"


@pytest.mark.parametrize(("file", "function", "write"), [
    ("actions.py", "mirror_label", "execute"),
    ("actions.py", "mirror_removal", "execute"),
    ("followups.py", "_look_and_mirror", "execute"),
    ("label_settle.py", "_mirror_step", "_apply"),
    ("label_sweep.py", "_settle_here", "_settle_row"),
    ("mark_done.py", "converge", "settle_open"),
    ("mark_done.py", "settle_labels", "execute"),
])
def test_the_note_comes_after_the_last_write_of_the_mail(
    file, function, write,
) -> None:
    """The note comes last, so a writer holds the row of the mail first. A
    note before the UPDATE can deadlock with a second writer of the mail."""
    node = dict(_functions(_ROUTES / "email" / "automation" / file))[function]
    lines: dict[str, list[int]] = defaultdict(list)
    for call in ast.walk(node):
        if isinstance(call, ast.Call):
            lines[getattr(call.func, "attr", getattr(call.func, "id", ""))
                  ].append(call.lineno)
    notes = lines["note"] + lines["note_all"]
    assert len(notes) == 1
    assert max(lines[write]) < notes[0]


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
