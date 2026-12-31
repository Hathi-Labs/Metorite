"""The source scans of the AI Studio route gate (STU-J1-1).

CIV-33f (task 3223). These tests read the files of ``routes/studio``, so a file that
holds them is a scanner file. They live apart from ``test_studio_route_gate.py``,
which keeps the slow route cases. The bodies are unchanged.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from acb_auth.permissions import CAPABILITIES, FEATURES
from gateway.routes import studio as studio_pkg
from gateway.routes.studio import actions

_ROOT = Path(__file__).resolve().parents[2]
_STUDIO_DIR = _ROOT / "apps/services/gateway/gateway/routes/studio"


def test_the_package_exports_the_one_router() -> None:
    assert studio_pkg.router is actions.router
    sources = {p.name: p.read_text(encoding="utf-8") for p in _STUDIO_DIR.glob("*.py")}
    assert [n for n, s in sources.items() if "APIRouter(" in s] == ["actions.py"]


def test_no_studio_file_names_the_workflows_gate() -> None:
    gate = re.compile(
        r"""(?:require_feature(?:_router)?|require_permission|require_any_permission)"""
        r"""\(\s*["'](?:feature:)?workflows["']""")
    for path in sorted(_STUDIO_DIR.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        assert not gate.search(text), path.name
        assert "feature:workflows" not in text, path.name
    actions_src = (_STUDIO_DIR / "actions.py").read_text(encoding="utf-8")
    assert 'dependencies=[require_feature_router("studio")]' in actions_src


def _owners(tree: Any) -> dict[int, str]:
    """The top-level function that holds each node, by ``id(node)``. A node
    outside every function maps to ``<module>``."""
    import ast

    out: dict[int, str] = {}
    for top in tree.body:
        name = top.name if isinstance(top, ast.AsyncFunctionDef | ast.FunctionDef) else "<module>"
        for node in ast.walk(top):
            out[id(node)] = name
    return out


def test_the_share_verb_is_read_by_the_install_only() -> None:
    """J1-1 adds `studio:publish` to the vocabulary. Version publish of a
    member's own app needs `feature:studio` and ownership (STU-Q4b). The one
    readers in `routes/studio` are the org and group install of PKG-8b, a
    share to others (D180.3, `package_host.md` §6.1), and its uninstall of
    PKG-8e. WS-STU B6a adds the third reader: `set_install_run_as`, because the
    right that installs the app names the member of a run with no viewer.
    WS-STU J6b-1 adds `install_consent`, with one
    `user.has_permission(SHARE_RIGHT)`: the right of the install reads what
    the install asks.

    J2a (the read of a viewer, `ai_studio.md` §14 J2a) adds no reader. A
    viewer reads through an install that a holder of the verb made, and the
    read checks no right of its own. The new module `package_host/viewer.py`
    must not read the verb either, so the scan covers it too.

    WS-STU J2b-2 adds one reader: `share_package`, the share with people
    (D180.3), with one `user.has_permission(SHARE_RIGHT)`. WS-STU J2b-5 adds
    one more: `unshare_package`, the per-person unshare, with one read too.
    The test takes out the one entry of each of the two from each list
    first, so the lists below stay those of the install.

    The check reads the syntax tree, so the quote style does not matter. The
    string constant `studio:publish` occurs once in `routes/studio`: the
    definition of `packages.SHARE_RIGHT`. The name `SHARE_RIGHT` is read in
    `install_package`, `uninstall_package` and `set_install_run_as` (WS-STU
    B6a), each with one `user.has_permission(SHARE_RIGHT)`. WS-STU J2b-1 adds
    three readers, each with one `user.has_permission(SHARE_RIGHT)`:
    `list_approvals` (the list of an approver, 403 for each other caller), and
    `approve_approval` and `reject_approval`, which pass the answer to the
    store as `can_publish`. The ask of the owner (`request_approval`) reads no
    right. SBX-6c adds one reader: `read_approval`, the approver's read of
    one pending version (403 for each other caller, and the answer goes to
    the store as `can_publish`). Since A5c-2,
    `user.has_permission(ADMIN_RIGHT)` in `_delete_mode`: the admin
    path of a delete, which reads `admin:members:manage` (the seam of
    `routes/admin/members.py`) and no other right. No route gains a
    dependency, so the gate stays one gate. No file reads `.access.has(`,
    the other door to the same check.

    WS-STU J2c adds four readers in `skills.py`, each with one
    `user.has_permission(SHARE_RIGHT)`: `list_skill_shares` (403 for each
    other caller), `approve_skill_share` and `reject_skill_share` (the
    answer goes to the store as `can_publish`), and `unshare_skill` (a
    member who is not the owner needs it). The ask of the owner
    (`request_skill_share`) reads no right. `skills.py` imports the name
    from `packages.py`, so the constant stays once.

    SBX-1a adds one reader in `tool_gaps.py`: `list_tool_gaps`, the gap view
    of an approver (`agent_sandbox.md` §9.2), with one
    `user.has_permission(SHARE_RIGHT)` (403 for each other caller). It
    imports the name from `packages.py`. The test takes out its one entry of
    each list first.

    WS-STU B1b-3 adds one reader of another right: `approve_mcp_tool` reads
    `integrations:manage` (`routes/integrations.MANAGE_PERMISSION`), the right
    that connects and edits an MCP server. It reads no share verb. The test
    takes out its one entry first.

    WS-STU J7a adds one reader of another right: `_admin_gate` of
    `code_settings.py` reads `admin:access:manage` (`CODE_ADMIN_RIGHT`), the
    right of `routes/crm/access.py` `ADMIN_PERMISSION`. Each of the four
    admin routes of the code right calls it. It reads no share verb. The
    test takes out its one entry first.

    WS-STU J3c-2 adds one reader in `skills.py`: `set_skill_state`, with one
    `user.has_permission(SHARE_RIGHT)`. A holder of the verb pauses and
    resumes an `org` skill of another member (the answer goes to the store
    as `can_publish`), only for an org in `WORKFLOW_STOP_ORGS`.

    WS-STU I9b-2 adds one reader in `packages.py`:
    `approve_account_approval`, the approval of the org account of one
    version, with one `user.has_permission(SHARE_RIGHT)`. The answer goes to
    the store as `can_publish`.

    SHARE-1a adds one reader in `packages.py`: `_roles_gate`, the one gate of
    `read_install_roles`, `set_install_roles` and `check_install_roles` (403 for
    each other caller).

    BRAIN-8a adds one reader of another right: `list_actions` in `actions.py`
    reads the feature of a core app, and it hides the core reads of that app
    from a member without it. It reads no share verb. The test takes out its
    one entry first.

    STU-MCP S3d adds two readers: `_open_installs` in `packages.py`, the gate of a
    press or a restore that moves the installs (403 for each other caller), and
    `read_prepared` in `backups.py`, which tells the page if the press is open."""
    import ast

    from gateway.routes.studio import packages

    assert "studio:publish" in CAPABILITIES
    assert "studio" in FEATURES
    assert packages.SHARE_RIGHT == "studio:publish"
    verbs: list[tuple[str, str, str]] = []
    names: list[tuple[str, str, str]] = []
    calls: list[tuple[str, str, str]] = []
    viewer = _ROOT / "apps/services/gateway/gateway/package_host/viewer.py"
    assert viewer.is_file()
    for path in [*sorted(_STUDIO_DIR.glob("*.py")), viewer]:
        text = path.read_text(encoding="utf-8")
        assert ".access.has(" not in text, path.name
        tree = ast.parse(text)
        owner = _owners(tree)
        for node in ast.walk(tree):
            where = (path.name, owner.get(id(node), "<module>"))
            if isinstance(node, ast.Constant) and node.value == "studio:publish":
                verbs.append((*where, "constant"))
            if isinstance(node, ast.Name) and node.id == "SHARE_RIGHT":
                names.append((*where, type(node.ctx).__name__))
            if isinstance(node, ast.Attribute) and node.attr == "SHARE_RIGHT":
                names.append((*where, "attribute"))
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and \
                    node.func.attr in ("has_permission", "has"):
                calls.append((*where, ast.unparse(node)))
    # WS-STU J2b-2: the share with people reads the verb exactly once.
    # WS-STU J2b-5: the per-person unshare reads it exactly once too.
    # SHARE-3a-3a: the check of a share reads it exactly once too.
    for handler in ("share_package", "check_share", "unshare_package"):
        share_name = ("packages.py", handler, "Load")
        share_call = ("packages.py", handler, "user.has_permission(SHARE_RIGHT)")
        assert names.count(share_name) == 1 and calls.count(share_call) == 1, (names, calls)
        names.remove(share_name)
        calls.remove(share_call)
    # BRAIN-8a: the catalog hides a core read from a member without the feature.
    core_read = ("actions.py", "list_actions", "user.has_permission(f'feature:{app.feature}')")
    assert calls.count(core_read) == 1, calls
    calls.remove(core_read)
    # WS-STU J2c: the skill share reads the verb once in each of four handlers.
    # WS-STU J3c-2: the holder path of the skill state reads it once too.
    for handler in ("list_skill_shares", "approve_skill_share", "reject_skill_share",
                    "unshare_skill", "set_skill_state"):
        share_name = ("skills.py", handler, "Load")
        share_call = ("skills.py", handler, "user.has_permission(SHARE_RIGHT)")
        assert names.count(share_name) == 1 and calls.count(share_call) == 1, (
            handler, names, calls)
        names.remove(share_name)
        calls.remove(share_call)
    # SBX-1a: the gap view of an approver reads the verb once.
    gaps_name = ("tool_gaps.py", "list_tool_gaps", "Load")
    gaps_call = ("tool_gaps.py", "list_tool_gaps", "user.has_permission(SHARE_RIGHT)")
    assert names.count(gaps_name) == 1 and calls.count(gaps_call) == 1, (names, calls)
    names.remove(gaps_name)
    calls.remove(gaps_call)
    # WS-STU B1b-3: the approval of an MCP tool reads the connections right once.
    approve_call = ("actions.py", "approve_mcp_tool",
                    "user.has_permission(_integrations.MANAGE_PERMISSION)")
    assert calls.count(approve_call) == 1, calls
    calls.remove(approve_call)
    # WS-STU J7a: the admin routes of the code right read the access right once.
    code_call = ("code_settings.py", "_admin_gate", "user.has_permission(CODE_ADMIN_RIGHT)")
    assert calls.count(code_call) == 1, calls
    calls.remove(code_call)

    # STU-MCP S3d: the press, and the read of the page, read the verb once each.
    for where in (("packages.py", "_open_installs"), ("backups.py", "read_prepared")):
        assert names.count((*where, "Load")) == 1, names
        assert calls.count((*where, "user.has_permission(SHARE_RIGHT)")) == 1, calls
        names.remove((*where, "Load"))
        calls.remove((*where, "user.has_permission(SHARE_RIGHT)"))

    assert verbs == [("packages.py", "<module>", "constant")], verbs
    assert sorted(names) == [("packages.py", "<module>", "Store"),
                             ("packages.py", "_roles_gate", "Load"),
                             ("packages.py", "approve_account_approval", "Load"),
                             ("packages.py", "approve_approval", "Load"),
                             ("packages.py", "install_consent", "Load"),
                             ("packages.py", "install_package", "Load"),
                             ("packages.py", "list_approvals", "Load"),
                             ("packages.py", "read_approval", "Load"),
                             ("packages.py", "reject_approval", "Load"),
                             ("packages.py", "set_install_run_as", "Load"),
                             ("packages.py", "uninstall_package", "Load")], names
    assert sorted(calls) == [("packages.py", "_delete_mode", "user.has_permission(ADMIN_RIGHT)"),
                             ("packages.py", "_roles_gate", "user.has_permission(SHARE_RIGHT)"),
                             ("packages.py", "approve_account_approval",
                              "user.has_permission(SHARE_RIGHT)"),
                             ("packages.py", "approve_approval",
                              "user.has_permission(SHARE_RIGHT)"),
                             ("packages.py", "install_consent",
                              "user.has_permission(SHARE_RIGHT)"),
                             ("packages.py", "install_package",
                              "user.has_permission(SHARE_RIGHT)"),
                             ("packages.py", "list_approvals",
                              "user.has_permission(SHARE_RIGHT)"),
                             ("packages.py", "read_approval",
                              "user.has_permission(SHARE_RIGHT)"),
                             ("packages.py", "reject_approval",
                              "user.has_permission(SHARE_RIGHT)"),
                             ("packages.py", "set_install_run_as",
                              "user.has_permission(SHARE_RIGHT)"),
                             ("packages.py", "uninstall_package",
                              "user.has_permission(SHARE_RIGHT)")], calls
    assert packages.ADMIN_RIGHT == "admin:members:manage"


#: The one right of the admin path of a delete (STU-A5c-2).
_ADMIN_TEXT = "admin:members:manage"
#: Each read of that right in ``routes/studio``: the definition of
#: ``packages.ADMIN_RIGHT`` (its name and its text), and one load in
#: ``_delete_mode``.
_ADMIN_READS = [("packages.py", "<module>", "Store"),
                ("packages.py", "<module>", "constant"),
                ("packages.py", "_delete_mode", "Load")]


def _docstrings(tree: Any) -> set[int]:
    """The ids of the docstring nodes of a module and of each def in it."""
    import ast

    out: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                out.add(id(body[0].value))
    return out


def admin_right_reads(sources: dict[str, str]) -> list[tuple[str, str, str]]:
    """Each read of ``ADMIN_RIGHT``, and each string that holds the text of
    the right, in *sources* (a file name -> its text), as ``(file, top-level
    function, kind)``. A docstring may name the right. Any other string that
    holds it counts, an f-string part too."""
    import ast

    found: list[tuple[str, str, str]] = []
    for name, text in sorted(sources.items()):
        tree = ast.parse(text)
        owner, docs = _owners(tree), _docstrings(tree)
        for node in ast.walk(tree):
            where = (name, owner.get(id(node), "<module>"))
            if (isinstance(node, ast.Constant) and isinstance(node.value, str)
                    and _ADMIN_TEXT in node.value and id(node) not in docs):
                found.append((*where, "constant"))
            if isinstance(node, ast.Name) and node.id == "ADMIN_RIGHT":
                found.append((*where, type(node.ctx).__name__))
            if isinstance(node, ast.Attribute) and node.attr == "ADMIN_RIGHT":
                found.append((*where, "attribute"))
    return sorted(found)


def _studio_sources() -> dict[str, str]:
    return {p.name: p.read_text(encoding="utf-8") for p in sorted(_STUDIO_DIR.glob("*.py"))}


def test_the_admin_right_is_read_by_the_delete_mode_only() -> None:
    """STU-A5c-2 fix round 1. The admin path reads ``admin:members:manage``
    in ``_delete_mode`` and nowhere else in ``routes/studio``. So no other
    route grows an admin path by a second read, and no route names the right
    in its own text. Mutation M6 -> red."""
    from gateway.routes.studio import packages

    assert packages.ADMIN_RIGHT == _ADMIN_TEXT
    assert admin_right_reads(_studio_sources()) == _ADMIN_READS


def test_a_second_read_of_the_admin_right_fails() -> None:
    """M6, run on the real sources: a read of ``ADMIN_RIGHT`` in
    ``_open_installs``, and the text of the right in a function of another
    module, each give one more read."""
    sources = _studio_sources()
    share = "    if not user.has_permission(SHARE_RIGHT):\n"
    text = sources["packages.py"].replace("\r\n", "\n")
    assert text.count(share) == 9, (
        "non-vacuity: the share checks of the install, the consent read (J6b-1), the "
        "uninstall, the run_as (B6a), the share of J2b-2, its check, the unshare of J2b-5, the "
        "roles of an install (SHARE-1a), and the installs of a press (STU-MCP S3d)")
    mutated = {**sources, "packages.py": text.replace(
        share, "    if not (user.has_permission(SHARE_RIGHT) or user.has_permission(ADMIN_RIGHT)):\n", 1)}
    assert admin_right_reads(mutated) == sorted(
        [*_ADMIN_READS, ("packages.py", "_open_installs", "Load")])
    other = {**sources, "skills.py": sources["skills.py"] + (
        "\n\ndef _peek(user):\n    return user.has_permission(f\"admin:members:manage\")\n")}
    assert admin_right_reads(other) == sorted([*_ADMIN_READS, ("skills.py", "_peek", "constant")])


# ── G8a: the file routes ask the feature before the session ────────────────

#: WS-STU G8a (task 4857). The two routes of the draft files, in
#: ``packages.py``. Each asks ``members_holding_studio`` (through
#: ``_studio_held``) BEFORE it opens its ``_tenant_session``, and passes the
#: answer to the store as ``studio_held`` (J7a, ``code_right.code_refusal``).
#: G8b (task 4858) adds ``_publish_draft``, the one publish path: it passes
#: ``studio_held`` to ``store.publish_version``. Each key is a function of
#: ``packages.py``, and its value is the store function that takes the answer.
#: G16c-1 (task 4902) adds ``_checked_draft``, the draft read of the two check routes.
#: ONE-3 (task 5275) adds ``save_draft_tree``, the save of the draft as a folder.
#: STU-ONE-5 (task 5277) adds ``create_package_from_folder``, the save of a new
#: draft from a folder. Its fix round 1 adds the two folder checks, which read
#: the code-right gate of the save (``tree_code_refusal``).
#: Task 5554 (STU-CF-EX) adds ``_create_template_draft``, the save of the files of a reference app.
_FILE_ROUTES = {"get_draft_files": "get_draft_files", "_put_files": "save_draft_files",
                "_publish_draft": "publish_version", "_checked_draft": "get_draft_files",
                "_reverted": "revert_to_revision",
                "_put_tree": "save_draft_tree",
                "_made_tree": "save_draft_tree",
                "_checked_tree": "tree_code_refusal",
                "_checked_folder": "tree_code_refusal",
                "_create_template_draft": "save_draft_files",
                # STU-MCP S3d: the prepared version, and the press on it.
                "_store_prepared": "publish_version", "_publish_prepared": "make_live"}
#: STU-ISO-1. A session function of ``_FILE_ROUTES`` that runs again after a check in a
#: child, and the route that asks the feature for it, once, and passes the answer.
_ASKED_BY = {"_put_files": "save_draft_files", "_reverted": "revert_draft_revision",
             "_put_tree": "save_draft_tree", "_made_tree": "create_package_from_folder",
             "_checked_tree": "check_draft_tree"}
_SESSIONS = {"_tenant_session", "write_session"}


def _held_names(fn: Any) -> set[str]:
    """The names to which *fn* assigns the answer of ``_studio_held(...)``,
    with or without ``await``."""
    import ast

    names: set[str] = set()
    for n in ast.walk(fn):
        if not isinstance(n, ast.Assign):
            continue
        value = n.value.value if isinstance(n.value, ast.Await) else n.value
        if isinstance(value, ast.Call) and getattr(value.func, "id", None) == "_studio_held":
            names.update(t.id for t in n.targets if isinstance(t, ast.Name))
    return names


def _opened(fn: Any) -> list[int]:
    """The lines on which *fn* opens a session."""
    import ast

    return [n.lineno for n in ast.walk(fn) if isinstance(n, ast.AsyncWith)
            for i in n.items for c in ast.walk(i.context_expr)
            if isinstance(c, ast.Call) and getattr(c.func, "id", None) in _SESSIONS]


def file_route_order_gaps(src: str) -> list[str]:
    """Each file route of *src* that opens its session before it asks the
    feature, or that does not pass ``studio_held`` to the store. The value of
    the keyword must be the name that holds the answer of ``_studio_held``
    (G8b review, P3), so ``studio_held=True`` is a gap."""
    import ast

    tops = {t.name: t for t in ast.parse(src).body
            if isinstance(t, ast.AsyncFunctionDef | ast.FunctionDef)}
    gaps: list[str] = []
    for name, target in _FILE_ROUTES.items():
        fn = tops.get(name)
        if fn is None:
            gaps.append(f"{name}: missing")
            continue
        asked = [n.lineno for n in ast.walk(fn) if isinstance(n, ast.Call)
                 and getattr(n.func, "id", None) == "_studio_held"]
        opened = _opened(fn)
        stored = [n for n in ast.walk(fn) if isinstance(n, ast.Call)
                  and getattr(n.func, "attr", None) == target]
        given = [k.value for n in stored for k in n.keywords if k.arg == "studio_held"]
        held = _held_names(fn)
        if route := tops.get(_ASKED_BY.get(name, "")):
            held = {a.arg for a in fn.args.args if a.arg == "held"} - held
            answers = _held_names(route)
            sent = any(isinstance(a, ast.Name) and a.id in answers for n in ast.walk(route)
                       if isinstance(n, ast.Call) and getattr(n.func, "id", None) == name
                       for a in n.args)
            asked = [0] if sent and not asked and not _opened(route) else []
        if not asked or not opened or min(asked) >= min(opened):
            gaps.append(f"{name}: the session opens before the feature answer")
        if not given:
            gaps.append(f"{name}: no studio_held to the store")
        elif not all(isinstance(v, ast.Name) and v.id in held for v in given):
            gaps.append(f"{name}: studio_held is not the feature answer")
    helper = tops.get("_studio_held")
    calls = {getattr(n.func, "id", None) for n in ast.walk(helper)
             if isinstance(n, ast.Call)} if helper else set()
    if "members_holding_studio" not in calls or "_tenant_session" in calls:
        gaps.append("_studio_held: not the resolver alone")
    return gaps


def test_the_file_routes_ask_the_feature_before_the_session() -> None:
    assert file_route_order_gaps(_studio_sources()["packages.py"]) == []


def test_a_file_route_that_asks_inside_its_session_fails_the_scan() -> None:
    """Non-vacuity: move the ask of each function into its session, and open a session in a
    route that asks for one. G8b: the publish path too. Then drop ``studio_held`` from the
    publish call."""
    import re

    src = _studio_sources()["packages.py"].replace("\r\n", "\n")
    late = "the session opens before the feature answer"
    ask = re.compile(r"^( +)held = await _studio_held\(user\)\n"
                     r"((?: +#[^\n]*\n)*)( +async with [^\n]* as db:\n)", re.M)
    assert len(ask.findall(src)) == len(_FILE_ROUTES) - len(_ASKED_BY)
    moved = ask.sub(r"\2\3\1    held = await _studio_held(user)\n", src)
    assert sorted(file_route_order_gaps(moved)) == sorted(
        f"{name}: {late}" for name in _FILE_ROUTES if name not in _ASKED_BY)
    for name, route in _ASKED_BY.items():
        at = src.index("    held = await _studio_held(user)\n", src.index(f"def {route}("))
        opened = src[:at] + "    async with _tenant_session() as _db:\n        pass\n" + src[at:]
        assert file_route_order_gaps(opened) == [f"{name}: {late}"]
    at = src.index("studio_held=held)", src.index("def _publish_draft("))
    dropped = src[:at] + ")" + src[at + len("studio_held=held)"):]
    assert file_route_order_gaps(dropped) == ["_publish_draft: no studio_held to the store"]


def test_a_file_route_that_passes_a_constant_fails_the_scan() -> None:
    """G8b review, P3. Non-vacuity: ``studio_held=True`` in each of the six
    routes (G16c-1 adds ``_checked_draft``, task 5293 adds ``revert_draft_revision``,
    ONE-3 adds ``save_draft_tree``, STU-ONE-5 adds ``create_package_from_folder``) gives a
    gap, and so does a name that is not the answer of
    ``_studio_held``. Each route still asks the feature, so only the value
    is wrong."""
    src = _studio_sources()["packages.py"].replace("\r\n", "\n")
    keyword = "studio_held=held)"
    assert src.count(keyword) == 13, ("the save, the read, the publish, the check read, the "
                                      "revert, the tree, the create from a folder, the "
                                      "two folder checks, and the save and the read of the "
                                      "install of a reference app (task 5554), the "
                                      "prepare and the press (STU-MCP S3d)")
    for name in _FILE_ROUTES:
        fn = src.index(f"def {name}(")
        at = src.index(keyword, fn)
        mutated = src[:at] + "studio_held=True)" + src[at + len(keyword):]
        assert file_route_order_gaps(mutated) == [
            f"{name}: studio_held is not the feature answer"], name
    other = src.replace("studio_held=held)", "studio_held=pid)", 1)
    assert len(file_route_order_gaps(other)) == 1


# ── G16a: the read of the gate asks the feature before the session ─────────


def mine_route_order_gaps(src: str) -> list[str]:
    """WS-STU G16a (task 4787). ``get_my_code_right`` of ``code_settings.py``
    must ask ``_studio_held`` BEFORE it opens its ``_tenant_session``, and pass
    the answer to ``code_refusal`` as ``studio_held``. Each gap is a line."""
    import ast

    tops = {t.name: t for t in ast.parse(src).body
            if isinstance(t, ast.AsyncFunctionDef | ast.FunctionDef)}
    fn = tops.get("get_my_code_right")
    if fn is None:
        return ["get_my_code_right: missing"]
    gaps: list[str] = []
    asked = [n.lineno for n in ast.walk(fn) if isinstance(n, ast.Call)
             and getattr(n.func, "id", None) == "_studio_held"]
    opened = [n.lineno for n in ast.walk(fn) if isinstance(n, ast.AsyncWith)
              and any(getattr(i.context_expr.func, "id", None) == "_tenant_session"
                      for i in n.items if isinstance(i.context_expr, ast.Call))]
    held = _held_names(fn)
    passed = [n for n in ast.walk(fn) if isinstance(n, ast.Call)
              and getattr(n.func, "attr", None) == "code_refusal"
              and any(k.arg == "studio_held" and isinstance(k.value, ast.Name)
                      and k.value.id in held for k in n.keywords)]
    if not asked or not opened or min(asked) >= min(opened):
        gaps.append("get_my_code_right: the session opens before the feature answer")
    if not passed:
        gaps.append("get_my_code_right: no studio_held to the gate")
    return gaps


def test_the_mine_route_asks_the_feature_before_the_session() -> None:
    assert mine_route_order_gaps(_studio_sources()["code_settings.py"]) == []


def test_a_mine_route_that_asks_inside_its_session_fails_the_scan() -> None:
    """Non-vacuity: move the ask into the session, or drop ``studio_held``."""
    src = _studio_sources()["code_settings.py"].replace("\r\n", "\n")
    ask = "    held = await _studio_held(user)\n    async with _tenant_session() as db:\n"
    assert src.count(ask) == 1
    moved = src.replace(ask, "    async with _tenant_session() as db:\n"
                             "        held = await _studio_held(user)\n")
    assert mine_route_order_gaps(moved) == [
        "get_my_code_right: the session opens before the feature answer"]
    dropped = src.replace("user.email, studio_held=held)", "user.email, held)")
    assert dropped != src
    assert mine_route_order_gaps(dropped) == ["get_my_code_right: no studio_held to the gate"]
    constant = src.replace("user.email, studio_held=held)", "user.email, studio_held=True)")
    assert mine_route_order_gaps(constant) == ["get_my_code_right: no studio_held to the gate"]
