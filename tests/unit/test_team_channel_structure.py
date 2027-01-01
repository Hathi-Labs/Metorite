"""The structure of ``gateway/team_channels/``: what its code may name (CH-TEAM-1b, task 5124).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3 CH-TEAM-1,
done-whens 6, 10 and 13. Hermetic: it reads the source and runs no SQL.

These tests list the Python files of the package, so any change of a Python
file selects them. That is why they are not in the R8 file
``test_team_channel_read_scope_r8.py``: a scan there makes each change run a
slow database suite (``test_affected_tests.py`` holds the cap, CIV-3d).
"""

from __future__ import annotations

import ast
from pathlib import Path

from tests.unit._word_check import may_hold

_ROOT = Path(__file__).resolve().parents[2]
_GATEWAY = _ROOT / "apps" / "services" / "gateway" / "gateway"
_PACKAGE = _GATEWAY / "team_channels"


def _names(path: Path) -> set[str]:
    """Each name that the code of *path* uses: names, attributes, imports
    and string constants that are not docstrings."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docs = {
        id(node.body[0].value) for node in ast.walk(tree)
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        and node.body and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant)
    }
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            out.add(node.id)
        elif isinstance(node, ast.Attribute):
            out.add(node.attr)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            out.update(a.name.rsplit(".", 1)[-1] for a in node.names)
            if isinstance(node, ast.ImportFrom) and node.module:
                out.add(node.module)
        elif (isinstance(node, ast.Constant) and isinstance(node.value, str)
              and id(node) not in docs):
            out.add(node.value)
    return out


def test_dw13_the_package_never_names_resolve_session_access() -> None:
    """Done-when 13 (D-CHT-2): no module of ``gateway/team_channels/``
    names ``resolve_session_access`` in code."""
    files = sorted(_PACKAGE.glob("*.py"))
    assert {p.name for p in files} >= {"read_scope.py", "run_tools.py", "send_check.py",
                                       "adapters.py", "group_read.py", "email_adapter.py"}
    for path in files:
        assert "resolve_session_access" not in _names(path), path.name


def test_dw10_the_run_module_reads_no_thread_memory_or_mail() -> None:
    """Done-when 10 (structure): the run module and the read rule import no
    chat store, no memory and no mail, and name no chat table."""
    for name in ("run_tools.py", "read_scope.py", "send_check.py", "adapters.py"):
        used = _names(_PACKAGE / name)
        for word in ("gateway.routes.chat", "gateway.chat_fold", "bot_run",
                     "acb_memory", "memory_tools", "email_chat_context"):
            assert word not in used, (name, word)
        src = (_PACKAGE / name).read_text(encoding="utf-8").lower()
        assert "chat_messages" not in src and "chat_sessions" not in src


def test_dw6_no_code_calls_deliver_but_send_to_channel() -> None:
    """Done-when 6 (structure): the two calls of ``deliver_checked`` in the gateway
    are in ``send_to_channel``, after its call of ``send_check``. One is of the
    registered adapter, and one is of a linked WhatsApp group (FO-71b). Only
    ``send_check.py`` names the seal."""
    calls: list[tuple[str, str]] = []
    for path in sorted(_GATEWAY.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        if not may_hold(text, ("deliver_checked", "_SEAL")):
            continue
        tree = ast.parse(text)
        for fn in ast.walk(tree):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for node in ast.walk(fn):
                if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                        and node.func.attr == "deliver_checked"):
                    calls.append((path.relative_to(_GATEWAY).as_posix(), fn.name))
        if path.name != "send_check.py":
            assert "_SEAL" not in _names(path), path
    assert calls == [("team_channels/adapters.py", "send_to_channel")] * 2
    tree = ast.parse((_PACKAGE / "adapters.py").read_text(encoding="utf-8"))
    fn = next(n for n in ast.walk(tree)
              if isinstance(n, ast.AsyncFunctionDef) and n.name == "send_to_channel")
    lines = {}
    for node in ast.walk(fn):
        if isinstance(node, ast.Call):
            name = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
            lines.setdefault(name, node.lineno)
    assert lines["send_check"] < lines["deliver_checked"]


def test_fo43c_the_handoff_sends_nothing_and_starts_no_turn() -> None:
    """FO-43c (d), D-CHT-5: no module of the package names the headless
    turn or its switch. ``handoff.py`` calls no send and imports no way out."""
    for path in sorted(_PACKAGE.glob("*.py")):
        used = _names(path)
        for word in ("HEADLESS_TURN_ORGS", "headless_turn", "headless_allowed", "HeadlessTurn",
                     "run_turn", "run_worker", "gateway.jobs.headless_turn"):
            assert word not in used, (path.name, word)
    used = _names(_PACKAGE / "handoff.py")
    for word in ("gateway.team_channels.adapters", "gateway.reach", "gateway.push",
                 "gateway.jobs", "bot_run", "run_agent", "enqueue"):
        assert not any(n == word or n.startswith(word + ".") for n in used), word
    tree = ast.parse((_PACKAGE / "handoff.py").read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = getattr(node.func, "id", None) or getattr(node.func, "attr", None) or ""
            assert not any(w in name.lower() for w in ("send", "deliver", "push", "notify")), name


def test_fo43c_a_policy_names_only_projects_and_crm() -> None:
    """FO-43c Q3: no Studio app joins ``policy.APPS`` before C9 (FO-8)."""
    from gateway.team_channels import policy

    assert set(policy.APPS) == {"projects", "crm"}


# ── FO-43c-2a: the park of a write (task 6099, done-when 7) ─────────────────

def _function(path: Path, name: str) -> ast.AST:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return next(n for n in ast.walk(tree)
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name)


def _call_name(node: ast.Call) -> str:
    return getattr(node.func, "id", None) or getattr(node.func, "attr", None) or ""


def _node_names(root: ast.AST) -> set[str]:
    out: set[str] = set()
    for node in ast.walk(root):
        if isinstance(node, ast.Name):
            out.add(node.id)
        elif isinstance(node, ast.Attribute):
            out.add(node.attr)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            out.update(a.name.rsplit(".", 1)[-1] for a in node.names)
            if isinstance(node, ast.ImportFrom) and node.module:
                out.add(node.module)
    return out


def test_fo43c2_the_park_is_the_one_quiet_capture_of_the_package() -> None:
    """Done-when 7: inside ``gateway/team_channels/``, ``acts.park_act`` is
    the one caller of ``create_personal_task(announce=False)``, and
    ``settle._make_task`` is the one caller with ``announce=True``
    (FO-43c-2b). A ``**`` expansion counts as a quiet call. A call with no
    ``announce`` counts as loud, so it fails too. Other code outside the
    package calls the helper too, and this test does not scan it."""
    quiet: list[tuple[str, str]] = []
    loud: list[tuple[str, str]] = []
    for path in sorted(_PACKAGE.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for fn in ast.walk(tree):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for node in ast.walk(fn):
                if not (isinstance(node, ast.Call)
                        and _call_name(node) == "create_personal_task"):
                    continue
                is_quiet = any(
                    kw.arg is None or (kw.arg == "announce" and not (
                        isinstance(kw.value, ast.Constant) and kw.value.value is True))
                    for kw in node.keywords)
                if is_quiet:
                    quiet.append((path.name, fn.name))
                else:
                    loud.append((path.name, fn.name))
                    assert any(kw.arg == "announce" and isinstance(kw.value, ast.Constant)
                               and kw.value.value is True for kw in node.keywords), path.name
    assert quiet == [("acts.py", "park_act")]
    assert loud == [("settle.py", "_make_task")]


def test_fo43c2_the_tool_entry_makes_no_direct_write() -> None:
    """Done-when 7: the tool entry and the park it calls never name
    ``create_task_in``, ``_broker_write``, ``routes/actions`` or
    ``resolve_session_access``. The write parks for the asker, and only."""
    entry = _node_names(_function(_PACKAGE / "run_tools.py", "create_task_for_asker"))
    park = _names(_PACKAGE / "acts.py")
    for used in (entry, park):
        for word in ("create_task_in", "_broker_write", "resolve_session_access",
                     "gateway.routes.actions", "broker_write"):
            assert word not in used, word
        assert not any(n.startswith("gateway.routes.actions") for n in used)


def test_fo43c2b_the_settle_makes_no_direct_write() -> None:
    """Done-when 7 (FO-43c-2b): the settle never names ``create_task_in``,
    ``_broker_write``, ``routes/actions`` or ``resolve_session_access``. It
    names no SQL write of ``team_channel_acts``: the moves of ``acts.py``
    are its only writes of the table."""
    path = _PACKAGE / "settle.py"
    used = _names(path)
    for word in ("create_task_in", "_broker_write", "resolve_session_access",
                 "gateway.routes.actions", "broker_write", "resolve_visibility",
                 "resolve_access"):
        assert word not in used, word
    assert not any(n.startswith("gateway.routes.actions") for n in used)
    assert not [n for n in used if "team_channel_acts" in n]
    for move in ("claim_parked_act", "end_act", "finish_act", "parked_acts"):
        assert move in used, move


def test_fo43c2b_acts_is_the_one_writer_of_the_acts_table() -> None:
    """Q-D: inside the package, only ``acts.py`` names an INSERT or UPDATE of
    ``team_channel_acts``."""
    import re

    write = re.compile(r"\b(INSERT\s+INTO|UPDATE)\s+team_channel_acts\b", re.IGNORECASE)
    writers = sorted(p.name for p in _PACKAGE.glob("*.py")
                     if any(write.search(n) for n in _names(p)))
    assert writers == ["acts.py"]


def test_fo43c2b_the_scheduler_checks_both_flags_before_the_settle() -> None:
    """Q-B: the loop of ``scan_channel_acts`` checks ``settle_allowed`` first,
    and it never reads ``WORKFLOW_UNATTENDED_ORGS``."""
    path = _GATEWAY / "routes" / "workflows" / "scheduler.py"
    fn = _function(path, "scan_channel_acts")
    loop = next(n for n in ast.walk(fn) if isinstance(n, ast.For))
    first = loop.body[0]
    assert isinstance(first, ast.If)
    assert "settle_allowed" in _node_names(first.test)
    assert "unattended" not in _node_names(fn) and "org_allowed" not in _node_names(fn)
    tree = ast.parse(path.read_text(encoding="utf-8"))
    calls = [n for n in ast.walk(tree)
             if isinstance(n, ast.Call) and _call_name(n) == "scan_channel_acts"]
    assert len(calls) == 1


def test_fo43c2_the_answer_of_a_decision_gains_no_channel_import() -> None:
    """Done-when 7: ``decisions.py`` imports nothing of the team channels,
    and ``answer_decision`` names no channel. The settle runs outside the
    answer (Q-B)."""
    path = _GATEWAY / "routes" / "projects" / "decisions.py"
    used = _names(path)
    assert not any(n.startswith("gateway.team_channels") for n in used)
    body = _node_names(_function(path, "answer_decision"))
    assert not [n for n in body if "channel" in n.lower()]


def test_ch_team_2a_nothing_registers_the_email_adapter_yet() -> None:
    """CH-TEAM-2a: no code of the gateway calls ``register_email_adapter``,
    and the module runs no call at import. The R8 fixture of
    ``test_team_channel_read_scope_r8.py`` registers a fake for ``email``,
    and a second adapter for one kind raises. CH-TEAM-2b registers the
    adapter on first use through ``ensure_email_adapter``, which keeps a
    fake (fence: ``test_workflow_channel_post.py``)."""
    adapter = _PACKAGE / "email_adapter.py"
    tree = ast.parse(adapter.read_text(encoding="utf-8"))
    assert not [n for n in tree.body if isinstance(n, ast.Expr) and isinstance(n.value, ast.Call)]
    for path in sorted(_GATEWAY.rglob("*.py")):
        if path == adapter or not may_hold(
                path.read_text(encoding="utf-8"), ("register_email_adapter",)):
            continue
        assert "register_email_adapter" not in _names(path), path


def test_ch_team_2a_only_the_email_adapter_names_the_plain_sibling_send() -> None:
    """CH-TEAM-2a: ``email_adapter.py`` is the one caller of
    ``send_plain_to_many_as_owner`` outside ``transport/send.py``, and
    ``adapters.py`` imports no email module (done-when 10)."""
    send = _GATEWAY / "routes" / "email" / "transport" / "send.py"
    callers = {path.relative_to(_GATEWAY).as_posix() for path in sorted(_GATEWAY.rglob("*.py"))
               if path != send
               and may_hold(path.read_text(encoding="utf-8"), ("send_plain_to_many_as_owner",))
               and "send_plain_to_many_as_owner" in _names(path)}
    assert callers == {"team_channels/email_adapter.py"}
    assert not any(n.startswith("gateway.routes.email") for n in _names(_PACKAGE / "adapters.py"))


def _functions(path: Path) -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
    return [n for n in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]


def _call_lines(node: ast.AST, name: str) -> list[int]:
    return [n.lineno for n in ast.walk(node) if isinstance(n, ast.Call)
            and name in (getattr(n.func, "id", None), getattr(n.func, "attr", None))]


def test_em_t4a_4d_one_caller_finishes_a_send_and_one_adapter_makes_it() -> None:
    """EM-T4a-4 slice 4d: ``finish_send`` is the second half of the one way
    out. Only ``channel_post._deliver`` calls it, and only the email adapter
    makes a ``ReadySend``."""
    found: dict[str, set[tuple[str, str]]] = {"finish_send": set(), "ReadySend": set()}
    for path in sorted(_GATEWAY.rglob("*.py")):
        if not may_hold(path.read_text(encoding="utf-8"), ("finish_send", "ReadySend")):
            continue
        for fn in _functions(path):
            for name, where in found.items():
                if _call_lines(fn, name):
                    where.add((path.relative_to(_GATEWAY).as_posix(), fn.name))
    assert found == {
        "finish_send": {("routes/workflows/channel_post.py", "_deliver")},
        "ReadySend": {("team_channels/email_adapter.py", "deliver_checked")}}


def test_em_t4a_4d_the_send_runs_after_the_session_of_the_checks() -> None:
    """The call of ``finish_send`` is in no ``async with`` of ``_deliver``,
    and it comes after the one that holds ``send_to_channel``."""
    path = _GATEWAY / "routes" / "workflows" / "channel_post.py"
    [fn] = [f for f in _functions(path) if f.name == "_deliver"]
    blocks = [n for n in ast.walk(fn) if isinstance(n, ast.AsyncWith)]
    assert [bool(_call_lines(b, "send_to_channel")) for b in blocks] == [True]
    assert not any(_call_lines(b, "finish_send") for b in blocks)
    [finish] = _call_lines(fn, "finish_send")
    assert finish > (blocks[0].end_lineno or 0)


def test_em_t4a_4d_the_email_adapter_never_reads_as_sent_before_the_send() -> None:
    """None from ``deliver_checked`` means that the message went. So each
    return of the email adapter is a ``ReadySend``, and the last statement is
    that return."""
    [fn] = [f for f in _functions(_PACKAGE / "email_adapter.py") if f.name == "deliver_checked"]
    inner = {id(n) for f in ast.walk(fn) if f is not fn
             and isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) for n in ast.walk(f)}
    returns = [n for n in ast.walk(fn) if isinstance(n, ast.Return) and id(n) not in inner]
    assert returns == [fn.body[-1]]
    value = returns[0].value
    assert isinstance(value, ast.Call) and getattr(value.func, "id", None) == "ReadySend"
