"""Each writer of a draft names its kind, for the row and for the signature (SG-5b).

Spec: ``email_app_master_plan.md`` §23.3.6 decisions 4 to 6 and 10 (task 2513).
A source scan with no database. ``test_email_draft_kind_r8.py`` holds the
database half. The two stay apart, because a test that lists Python files runs
for every Python change, and a database file must not (CIV-3d,
``test_affected_tests.py``).

Mutations this file catches (R7):

* a call of the upsert with no ``kind=`` -> ``test_each_call_names_the_kind``;
* a writer that signs with no kind, or with ``None`` ->
  ``test_each_signed_draft_names_the_kind``;
* a writer that signs around ``_signed_draft``, or takes the ``new`` form
  itself -> ``test_only_the_named_paths_sign_without_a_kind``;
* a caller, or a test, that gives ``_apply_rule_actions`` the text of a
  signature and not its forms -> ``test_each_rule_run_gets_the_forms``.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]


def _calls_with_no_kind(source: str) -> tuple[int, list[int]]:
    """How many calls of ``_upsert_local_draft`` *source* holds, and the line
    of each one that passes no ``kind=``."""
    calls = [n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Call)
             and getattr(n.func, "id", getattr(n.func, "attr", "")) == "_upsert_local_draft"]
    return len(calls), [c.lineno for c in calls if "kind" not in {k.arg for k in c.keywords}]


def test_each_call_names_the_kind() -> None:
    found, bad = 0, []
    for path in sorted((ROOT / "apps").rglob("*.py")):
        source = path.read_text(encoding="utf-8-sig")
        if "_upsert_local_draft(" not in source:
            continue
        calls, lines = _calls_with_no_kind(source)
        found += calls
        bad += [f"{path.relative_to(ROOT)}:{line}" for line in lines]
    assert found >= 4, "the scan no longer finds the writers of a draft"
    assert not bad, f"pass kind= (new, reply, forward or None): {bad}"


def test_the_scan_finds_a_call_with_no_kind() -> None:
    planted = "async def f():\n    await d._upsert_local_draft(db, 'a', 'p', subject='s')\n"
    assert _calls_with_no_kind(planted) == (1, [2])


# ── the signature of each writer (SG-5b part 2) ─────────────────────────────

_EMAIL = ROOT / "apps/services/gateway/gateway/routes/email"
#: The paths that sign with no kind of a draft row, and why.
_NO_KIND = {
    "_signed_draft": "the one backstop. Its caller names the kind",
    "_compose_draft": "Draft with AI. The step of the request takes the form of its kind (SG-5c)",
    "_nudge": "a follow-up writes no local row, so its send reads `new`",
}
#: The paths that take the ``new`` form by name, and why.
_NEW_FORM = {
    "get_assistant_settings": "the text that a new-mail composer seeds",
    "put_assistant_settings": "the text that a new-mail composer seeds",
    "_read_scan": "a follow-up writes no local row, so its send reads `new`",
}


def _name(call: ast.Call) -> str:
    return getattr(call.func, "id", getattr(call.func, "attr", ""))


def _signs_with_no_kind(source: str) -> tuple[int, list[int]]:
    """How many calls of ``_signed_draft`` and ``draft_form`` *source* holds,
    and the line of each one with no kind, or with the literal ``None``."""
    found, bad = 0, []
    for call in ast.walk(ast.parse(source)):
        if not isinstance(call, ast.Call) or _name(call) not in ("_signed_draft", "draft_form"):
            continue
        found += 1
        kind = call.args[2] if len(call.args) > 2 else next(
            (k.value for k in call.keywords if k.arg == "kind"), None)
        if kind is None or (isinstance(kind, ast.Constant) and kind.value is None):
            bad.append(call.lineno)
    return found, bad


def _functions_that(source: str, test: Any) -> set[str]:
    """Each function of *source* that holds a call for which *test* is true."""
    return {fn.name for fn in ast.walk(ast.parse(source))
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
            and any(isinstance(c, ast.Call) and test(c) for c in ast.walk(fn))}


def _sources() -> list[tuple[Path, str]]:
    return [(p, p.read_text(encoding="utf-8-sig")) for p in sorted(_EMAIL.rglob("*.py"))
            if p.name != "signature.py"]


def test_each_signed_draft_names_the_kind() -> None:
    found, bad = 0, []
    for path, source in _sources():
        calls, lines = _signs_with_no_kind(source)
        found += calls
        bad += [f"{path.relative_to(ROOT)}:{line}" for line in lines]
    assert found >= 8, "the scan no longer finds the writers of a signed draft"
    assert not bad, f"name the kind (new, reply, forward, or the row's): {bad}"


def test_only_the_named_paths_sign_without_a_kind() -> None:
    signs: set[str] = set()
    new: set[str] = set()
    for _path, source in _sources():
        signs |= _functions_that(source, lambda c: _name(c) == "append_signature_text")
        new |= _functions_that(source, lambda c: _name(c) == "of" and any(
            isinstance(a, ast.Constant) and a.value == "new" for a in c.args))
    assert signs == set(_NO_KIND), "sign a draft with drafting._signed_draft and its kind"
    assert new == set(_NEW_FORM), "take the form of the kind of the draft"


def test_the_signature_scans_can_go_red() -> None:
    planted = ("def f():\n    _signed_draft(forms, body)\n"
               "    draft_form(forms, body, None)\n    _signed_draft(forms, body, 'reply')\n"
               "    append_signature_text(forms.of('new'), body)\n")
    assert _signs_with_no_kind(planted) == (3, [2, 3])
    assert _functions_that(planted, lambda c: _name(c) == "append_signature_text") == {"f"}


#: ``forms`` is the eighth place of ``_apply_rule_actions``.
_FORMS_PLACE = 7


def _runs_with_a_text(source: str) -> tuple[int, list[int]]:
    """How many calls of ``_apply_rule_actions`` *source* holds, and the line
    of each one that passes a string where the forms go."""
    found, bad = 0, []
    for call in ast.walk(ast.parse(source)):
        if not isinstance(call, ast.Call) or _name(call) != "_apply_rule_actions":
            continue
        found += 1
        forms = call.args[_FORMS_PLACE] if len(call.args) > _FORMS_PLACE else next(
            (k.value for k in call.keywords if k.arg == "forms"), None)
        if isinstance(forms, ast.JoinedStr) or (
                isinstance(forms, ast.Constant) and isinstance(forms.value, str)):
            bad.append(call.lineno)
    return found, bad


def test_each_rule_run_gets_the_forms() -> None:
    """The run catches each error of an action, so a string there gives no
    draft and no error. The tests count too: most of them need a database, so
    a run with none does not show it."""
    found, bad = 0, []
    for path in [*sorted(_EMAIL.rglob("*.py")), *sorted((ROOT / "tests").rglob("*.py"))]:
        source = path.read_text(encoding="utf-8-sig")
        if "_apply_rule_actions" not in source:
            continue
        calls, lines = _runs_with_a_text(source)
        found += calls
        bad += [f"{path.relative_to(ROOT)}:{line}" for line in lines]
    assert found >= 10, "the scan no longer finds the runs of a rule"
    assert not bad, f"pass a SignatureForms, or drafting._NO_FORMS: {bad}"
    head = "await a._apply_rule_actions(db, p, 'm', 'pm', [], {}, '', "
    planted = f"async def f():\n  {head}'', 'u')\n  {head}forms, 'u')\n  {head}f'x')\n"
    assert _runs_with_a_text(planted) == (3, [2, 4])
