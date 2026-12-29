"""The source fences of the record — OPC-ID-3 and OPC-ID-4, tasks 6971 and 6972.

Spec: ``operator_signin_and_record.md`` §7.1 done-whens 16, 17, 21 and 24. The
behaviour is in ``test_operator_record.py`` (R8). These read the source only,
so they need no database.
"""
from __future__ import annotations

import ast
import pathlib
import re
from typing import get_args

import pytest
from customer_console.audit import SECRET_FIELDS, TARGET_KINDS, ActorKind
from customer_console.operator_activity import STAMP_ACTIONS, UNSTAMPED_ACTIONS

_CC = (
    pathlib.Path(__file__).resolve().parents[2]
    / "apps" / "services" / "customer_console" / "customer_console"
)


#: The one writer, its import name in `main`, and the two that write for others.
_WRITERS = frozenset({"_audit", "_audit_try", "_record", "write_audit"})

#: The expressions that make an actor without `Actor(...)` at the call. Each one
#: is spelled in full, so `req.audit_actor` is not one of them. A new spelling
#: goes here only when its value is an `auth.StaffIdentity` of this request, or
#: a constant. A bare `audit_actor` must never go here.
ACTOR_HELPERS = frozenset({
    "staff.audit_actor",  # auth.StaffIdentity.audit_actor
    "request.state.staff.audit_actor",  # the same property
    "SYSTEM_ACTOR",  # operator_breakglass, a constant
})

#: The functions that return an actor inside a tuple, and its place in it.
ACTOR_IN_TUPLE = {"_admin_scheme_context": 1, "_tier_door_target": 1}

#: The expressions that give a kind and are no literal: the one property of
#: `auth.StaffIdentity`, from its own class and from the request.
KIND_HELPERS = frozenset({"self.actor_kind", "request.state.staff.actor_kind"})

#: Where a staff or a shared-key actor gets its NAME, as (function, expression).
#: A sign-in proved the first two, `_first_admin` and `_staff_record`. The others come from `StaffIdentity`.
PROVED_NAMES = frozenset({
    ("main.py:operator_sign_in", "identity.email"),
    ("main.py:operator_sign_in", "operator.email"),
    ("main.py:_admin_scheme_context", "name"),
    # OPC-PK-1b: the address of the bootstrap setting, after a correct code.
    ("operator_code.py:_first_admin", "address"),
    # OPC-PK-2a-i: the locked staff row, after a correct answer of an authenticator.
    ("operator_passkey.py:_staff_record", "email"),
    ("operator_breakglass.py:announce_use", "actor"),
    ("auth.py:audit_actor", "self.actor"),
})

_FUNCTION = (ast.FunctionDef, ast.AsyncFunctionDef)


class _Module:
    """One source file, with the aliases that it gives to a name."""

    def __init__(self, name: str, source: str) -> None:
        self.name, self.tree = name, ast.parse(source)
        self.alias: dict[str, str] = {}
        self.parent: dict[ast.AST, ast.AST] = {}
        for node in ast.walk(self.tree):
            for child in ast.iter_child_nodes(node):
                self.parent[child] = node
            if isinstance(node, ast.ImportFrom):
                self.alias.update({a.asname: a.name for a in node.names if a.asname})
            elif isinstance(node, ast.Assign) and isinstance(node.value, ast.Name | ast.Attribute):
                said = self.said(node.value)
                if said in _WRITERS | {"Actor"}:
                    self.alias.update({t.id: said for t in node.targets if isinstance(t, ast.Name)})

    def said(self, func: ast.expr) -> str | None:
        """The real name of what a call names: bare, an attribute or an alias."""
        if isinstance(func, ast.Attribute):
            return func.attr
        return self.alias.get(func.id, func.id) if isinstance(func, ast.Name) else None

    def constants(self) -> dict[str, str]:
        """Each string that the file gives to a name one time, at its top level. A
        name that a function also binds is not here, because it can say more."""
        bound = [n.id for n in ast.walk(self.tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)]
        bound += [n.arg for n in ast.walk(self.tree) if isinstance(n, ast.arg)]
        return {n.targets[0].id: n.value.value for n in self.tree.body
                if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name)
                and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str)
                and bound.count(n.targets[0].id) == 1}

    def calls(self, names) -> list[ast.Call]:
        return [n for n in ast.walk(self.tree)
                if isinstance(n, ast.Call) and self.said(n.func) in names]

    def function_of(self, node: ast.AST):
        while node is not None and not isinstance(node, _FUNCTION):
            node = self.parent.get(node)
        return node

    def is_actor(self, value: ast.expr | None, at: ast.AST) -> bool:
        """True when *value* is an `Actor` that this fence can trace."""
        if isinstance(value, ast.IfExp):
            return self.is_actor(value.body, at) and self.is_actor(value.orelse, at)
        if isinstance(value, ast.Call):
            return self.said(value.func) == "Actor"
        if value is None or ast.unparse(value) in ACTOR_HELPERS:
            return value is not None
        fn = self.function_of(at)
        return isinstance(value, ast.Name) and fn is not None and self._is_bound(value.id, fn)

    def _is_bound(self, name: str, fn) -> bool:
        """A parameter `name: Actor`, and each assignment of the name is an actor."""
        found = []
        for arg in [*fn.args.posonlyargs, *fn.args.args, *fn.args.kwonlyargs]:
            if arg.arg == name:
                found.append(arg.annotation is not None and self.said(arg.annotation) == "Actor")
        for node in ast.walk(fn):
            if not (isinstance(node, ast.Name) and node.id == name
                    and isinstance(node.ctx, ast.Store)):
                continue
            up = self.parent[node]
            if isinstance(up, ast.Assign):
                found.append(self.is_actor(up.value, up))
            elif isinstance(up, ast.Tuple) and isinstance(self.parent[up], ast.Assign):
                made = self.parent[up].value
                found.append(isinstance(made, ast.Call)
                             and ACTOR_IN_TUPLE.get(self.said(made.func)) == up.elts.index(node))
            else:
                found.append(False)
        return bool(found) and all(found)


def _modules() -> list[_Module]:
    return [_Module(str(p.relative_to(_CC)), p.read_text(encoding="utf-8"))
            for p in sorted(_CC.glob("**/*.py"))]


def _takes_an_actor(modules: list[_Module]) -> dict[str, dict[str, int | None]]:
    """Each function with a parameter of the type `Actor`, whatever its name, and
    the place of each such parameter in a call by position. An actor passes
    through these before it reaches the writer."""
    out: dict[str, dict[str, int | None]] = {}
    for m in modules:
        for fn in ast.walk(m.tree):
            if not isinstance(fn, _FUNCTION):
                continue
            by_place = [*fn.args.posonlyargs, *fn.args.args]
            for arg in [*by_place, *fn.args.kwonlyargs]:
                if arg.annotation and m.said(arg.annotation) == "Actor":
                    out.setdefault(fn.name, {})[arg.arg] = (
                        by_place.index(arg) if arg in by_place else None)
    return out


def _is_release_shortcut(m: _Module, call: ast.Call) -> bool:
    """`app_releases._audit` takes no target and no actor: it computes them for
    its callers, and its own call of `write_audit` is read like each other."""
    return m.name == "app_releases.py" and ast.unparse(call.func) == "_audit"


def _bad_targets(modules: list[_Module]) -> list[str]:
    bad = []
    for m in modules:
        for call in m.calls(_WRITERS):
            if _is_release_shortcut(m, call):
                continue
            where = f"{m.name}:{call.lineno}"
            given = {k.arg: k.value for k in call.keywords}
            kind = given.get("target_kind")
            if kind is None or "target_id" not in given:
                bad.append(f"{where} names no target")
            elif isinstance(kind, ast.Constant):
                if kind.value not in TARGET_KINDS:
                    bad.append(f"{where} says {kind.value!r}, which TARGET_KINDS does not hold")
            elif not (isinstance(kind, ast.Name) and kind.id == "target_kind"):
                bad.append(f"{where} computes the kind, so nobody can check it")
    return bad


def _bad_actors(modules: list[_Module]) -> list[str]:
    takes = {name: {"actor": None} for name in ("_audit", "write_audit")}
    takes |= _takes_an_actor(modules)
    bad = []
    for m in modules:
        for call in m.calls(takes):
            if _is_release_shortcut(m, call):
                continue
            for param, at in takes[m.said(call.func)].items():
                value = next((k.value for k in call.keywords if k.arg == param), None)
                if value is None and at is not None and len(call.args) > at:
                    value = call.args[at]
                if not m.is_actor(value, call):
                    said = "nothing" if value is None else f"`{ast.unparse(value)}`"
                    bad.append(
                        f"{m.name}:{call.lineno} passes {said} as `{param}`, and this fence "
                        "cannot trace it to a credential. Pass `Actor(name, kind)`, or the "
                        "result of one of the helpers in ACTOR_HELPERS "
                        "(tests/unit/test_operator_record_source.py). Add a helper to that "
                        "list only when a credential makes its value.")
    return bad


def _bad_kinds(modules: list[_Module]) -> list[str]:
    allowed = set(get_args(ActorKind))
    bad = []
    for m in modules:
        for call in m.calls({"Actor"}):
            kind = next((k.value for k in call.keywords if k.arg == "kind"), None)
            if kind is None and len(call.args) == 2:
                kind = call.args[1]
            literal = isinstance(kind, ast.Constant) and kind.value in allowed
            if not literal and (kind is None or ast.unparse(kind) not in KIND_HELPERS):
                bad.append(f"{m.name}:{call.lineno} {ast.unparse(call)} has a kind from elsewhere")
    return bad


def _bad_names(modules: list[_Module]) -> list[str]:
    """The name of a staff or a shared-key actor never comes from a request.

    Only a literal `member`, `deployment` or `system` is free of the rule. The
    list is closed, so a field that passes through a variable is refused too.
    """
    bad = []
    for m in modules:
        for call in m.calls({"Actor"}):
            given = dict(zip(("name", "kind"), call.args, strict=False))
            given |= {k.arg: k.value for k in call.keywords}
            name, kind = given.get("name"), given.get("kind")
            if isinstance(kind, ast.Constant) and kind.value not in ("staff", "breakglass"):
                continue
            fn = m.function_of(call)
            home = f"{m.name}:{fn.name if fn else '(module)'}"
            if name is None or (home, ast.unparse(name)) not in PROVED_NAMES:
                bad.append(f"{m.name}:{call.lineno} {ast.unparse(call)} has a name that "
                           "PROVED_NAMES does not hold. Use `staff.audit_actor`.")
    return bad


def _bad_fields(modules: list[_Module]) -> list[str]:
    """No function that writes a record builds one with a secret field in it.

    It reads each dict literal, each ``x["field"] = …`` and each
    ``dict(field=…)`` inside the ``detail`` argument, and inside each local
    name that the argument reads.
    """
    bad = []
    for m in modules:
        for call in m.calls(_WRITERS | {"changes"}):
            names = {n.id for a in _detail_of(m, call) for n in ast.walk(a)
                     if isinstance(n, ast.Name)}
            reads = [*_detail_of(m, call)]
            for node in ast.walk(m.function_of(call) or ast.Module(body=[], type_ignores=[])):
                if isinstance(node, ast.Assign | ast.AugAssign | ast.AnnAssign) and node.value:
                    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                    if any(isinstance(t.value if isinstance(t, ast.Subscript) else t, ast.Name)
                           and (t.value if isinstance(t, ast.Subscript) else t).id in names
                           for t in targets):
                        reads.append(node)
            for field in sorted({f for r in reads for f in _fields_in(r)} & SECRET_FIELDS):
                bad.append(f"{m.name}:{call.lineno} puts the field {field!r} in a record. "
                           "Write the prefix or the label of a key, never the key.")
    return bad


def _detail_of(m: _Module, call: ast.Call) -> list[ast.expr]:
    """The ``detail`` of a call. For ``changes``, both sides."""
    if m.said(call.func) == "changes":
        return [*call.args, *(k.value for k in call.keywords)]
    given = [k.value for k in call.keywords if k.arg == "detail"]
    return given or [a for a in call.args if not isinstance(a, ast.Constant)]


def _fields_in(node: ast.AST) -> set[str]:
    found: set[str] = set()
    for n in ast.walk(node):
        if isinstance(n, ast.Dict):
            found |= {k.value for k in n.keys if isinstance(k, ast.Constant)}
        elif isinstance(n, ast.Subscript) and isinstance(n.ctx, ast.Store):
            found |= {n.slice.value} if isinstance(n.slice, ast.Constant) else set()
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "dict":
            found |= {k.arg for k in n.keywords if k.arg}
    return found


def _bad_bases(modules: list[_Module]) -> list[str]:
    """An ``api_base`` can hold a token, so a record holds the mask of it."""
    bad = []
    for m in modules:
        for call in m.calls(_WRITERS):
            fn = m.function_of(call)
            for n in ast.walk(fn) if fn else ():
                if not isinstance(n, ast.Dict):
                    continue
                for k, v in zip(n.keys, n.values, strict=True):
                    if (isinstance(k, ast.Constant) and k.value == "api_base"
                            and "_recorded_base(" not in ast.unparse(v)):
                        bad.append(f"{m.name}:{v.lineno} records a raw api_base. "
                                   "Pass it through `_recorded_base`.")
    return bad


def test_no_call_puts_a_secret_field_in_a_record():
    """Done-when 24. ``test_operator_record.py`` scans the rows themselves."""
    modules = _modules()
    assert sum(len(m.calls({"changes"})) for m in modules) >= 9, "did `changes` change its name?"
    assert not (bad := _bad_fields(modules)), "\n".join(bad)


def test_each_recorded_api_base_is_masked():
    assert not (bad := _bad_bases(_modules())), "\n".join(bad)


def test_each_call_names_a_target():
    """``_audit_refusals``, ``_audit_try`` and ``_record`` swallow each error, so
    a missing target there would lose the record with no sign of it."""
    modules = _modules()
    assert sum(len(m.calls(_WRITERS)) for m in modules) >= 70, (
        "the fence reads too few calls: did a writer change its name?")
    assert not (bad := _bad_targets(modules)), "\n".join(bad)


#: A helper that takes the act from its caller, and the one kind that it writes.
#: The fence reads each call of the helper, and not the call inside it.
_PASS_THE_ACT = {
    "operator_code.py:_note": "operator",
    "operator_passkey.py:_note": "operator",
    "operator_passkey.py:_staff_record": "operator",
}


def _acts_of(arg: ast.expr, names: dict[str, str]) -> set[str] | None:
    """Each act that *arg* can be, or None when a part of it is not readable."""
    if isinstance(arg, ast.IfExp):
        one, other = _acts_of(arg.body, names), _acts_of(arg.orelse, names)
        return None if one is None or other is None else one | other
    word = arg.value if isinstance(arg, ast.Constant) else names.get(arg.id) if isinstance(arg, ast.Name) else None
    return {word} if isinstance(word, str) and re.fullmatch(r"[a-z_]+(\.[a-z_]+)+", word) else None


def _unsorted_acts(modules: list[_Module]) -> list[str]:
    """The acts on a stamped kind that neither list of the stamp holds."""
    bad = []
    for m in modules:
        names = m.constants()
        helpers = {key.split(":")[1]: kind for key, kind in _PASS_THE_ACT.items() if key.startswith(f"{m.name}:")}
        for call in m.calls(_WRITERS | helpers.keys()):
            inside = m.function_of(call)
            if inside is not None and inside.name in helpers:
                continue
            kind = next((k.value for k in call.keywords if k.arg == "target_kind"), None)
            if m.said(call.func) in helpers:
                kind = ast.Constant(helpers[m.said(call.func)])
            if not isinstance(kind, ast.Constant) or kind.value not in STAMP_ACTIONS:
                continue
            # `"a" if x else "b"` spells two acts. A try call that
            # passes its act to `_audit_try` spells none here.
            said = [*call.args, *(k.value for k in call.keywords if k.arg == "action")]
            acts = set().union(*(_acts_of(arg, names) or () for arg in said))
            if not acts and m.said(call.func) != "_audit_try":
                bad.append(f"{m.name}:{call.lineno} writes an act on {kind.value!r} that this fence "
                           "cannot read. Spell the act as a string, in the call or in a constant.")
            for act in sorted(acts - STAMP_ACTIONS[kind.value] - UNSTAMPED_ACTIONS):
                bad.append(f"{m.name}:{call.lineno} writes {act!r} on {kind.value!r}. Put it in "
                           "STAMP_ACTIONS if it changes the thing, or in UNSTAMPED_ACTIONS.")
    return bad


def test_each_act_on_a_stamped_kind_is_sorted():
    """OPC-ID-5, done-when 28. A new act must say if it sets "Changed by"."""
    assert STAMP_ACTIONS.keys() <= TARGET_KINDS
    assert not frozenset().union(*STAMP_ACTIONS.values()) & UNSTAMPED_ACTIONS
    assert not (bad := _unsorted_acts(_modules())), "\n".join(bad)
    for act in ("'org.probe', {}", "ACT, {}", "action='org.probe', detail={}", "action=ACT, detail={}",
                "f'org.{x}', {}", "f'org.rename{x}', {}", "'org.rename' + x, {}", "make(), {}",
                "NAMES['a'], {}", "'org.rename' if x else act, {}"):
        probe = _Module("main.py", f"_audit(c, o, {act}, actor=a, target_kind='org', target_id=o)")
        assert len(_unsorted_acts([probe])) == 1, act
    for act, bad in (("'operator.probe'", 1), ("act", 1), ("'operator.code_sent'", 0)):
        assert len(_unsorted_acts([_Module("operator_code.py", f"_note({act}, {{}}, address)")])) == bad, act
    write = "_audit(c, o, ACT, {}, actor=a, target_kind='org', target_id=o)"
    for top, bad in (("ACT = 'org.probe'\n", 1), ("ACT = 'org.rename'\n", 0),
                     ("ACT = 'org.rename'\ndef f(ACT): pass\n", 1), ("ACT = 'org.rename'\nACT = x\n", 1)):
        assert len(_unsorted_acts([_Module("main.py", top + write)])) == bad, top


def test_each_call_passes_an_actor_that_a_credential_made():
    """A string, or a field of the request, is a name with no proof."""
    modules = _modules()
    assert {"write_audit", "_audit_try", "_record"} <= _takes_an_actor(modules).keys()
    assert not (bad := _bad_actors(modules)), "\n".join(bad)


def test_each_kind_is_a_word_that_the_source_spells():
    modules = _modules()
    assert sum(len(m.calls({"Actor"})) for m in modules) >= 15, "did `Actor` change its name?"
    assert not (bad := _bad_kinds(modules)), "\n".join(bad)


def test_each_staff_name_comes_from_a_credential():
    assert not (bad := _bad_names(_modules())), "\n".join(bad)


def test_the_refusal_says_what_to_do():
    """A valid spelling that the list lacks must send the author to the list."""
    [said] = _bad_actors([_Module("main.py", (
        "_audit(c, o, 'x', {}, actor=identity.audit_actor, target_kind='org', target_id=o)"))])
    for words in ("main.py:1", "`identity.audit_actor`", "Actor(name, kind)", "ACTOR_HELPERS",
                  "tests/unit/test_operator_record_source.py"):
        assert words in said


@pytest.mark.parametrize(("judge", "source"), [
    (_bad_actors, "_audit(c, o, 'x', {}, actor=req.member_email, target_kind='org', target_id=o)"),
    (_bad_actors, "_audit(c, o, 'x', {}, actor='operator', target_kind='org', target_id=o)"),
    (_bad_actors, "_audit(c, o, 'x', {}, actor=req.audit_actor, target_kind='org', target_id=o)"),
    (_bad_actors, "audit.write_audit(c, o, 'x', {}, actor=req.name)"),
    (_bad_actors, "def f(actor: str):\n    _audit(c, o, 'x', {}, actor=actor)"),
    (_bad_actors, "def f():\n    actor = req.member_email\n    _audit(c, o, 'x', {}, actor=actor)"),
    (_bad_actors, "def f(actor: Actor):\n    pass\nf(actor=req.member_email)"),
    (_bad_actors, "def f(x, actor: Actor):\n    pass\nf(1, 'operator')"),
    (_bad_actors, "def f(x, who: Actor):\n    pass\nf(1, 'operator')"),
    (_bad_actors, "def f(*, who: Actor):\n    pass\nf(who=req.member_email)"),
    (_bad_names, "Actor(req.member_email, 'staff')"),
    (_bad_names, "Actor(name=req.actor, kind='breakglass')"),
    (_bad_names, "def f(req):\n    who = req.email\n    return Actor(who, 'staff')"),
    (_bad_names, "def operator_sign_in(req):\n    return Actor(req.email, 'staff')"),
    (_bad_names, "Actor(req.email, request.state.staff.actor_kind)"),
    (_bad_targets, "main._audit(c, o, 'x', {}, actor=staff.audit_actor)"),
    (_bad_targets, "from a import write_audit as w\nw(c, o, 'x', {}, actor=staff.audit_actor)"),
    (_bad_targets, "w = audit.write_audit\nw(c, o, 'x', {}, actor=staff.audit_actor)"),
    (_bad_fields, "_audit(c, o, 'x', {'token': t}, actor=a)"),
    (_bad_fields, "_audit(c, o, 'x', {'old': {'secret_enc': t}}, actor=a)"),
    (_bad_fields, "_audit(c, o, 'x', dict(key_hash=t), actor=a)"),
    (_bad_fields, "def f():\n    d = {}\n    d['secret'] = t\n    _audit(c, o, 'x', d, actor=a)"),
    (_bad_fields, "def f():\n    d = {'key': t}\n    _audit(c, o, 'x', d, actor=a)"),
    (_bad_fields, "changes({'token': t}, new)"),
    (_bad_bases, "def f():\n    _audit(c, o, 'x', {'api_base': b}, actor=a)"),
    (_bad_kinds, "Actor(x, some_variable)"),
    (_bad_kinds, "Actor(x, req.actor_kind)"),
    (_bad_kinds, "Actor(x, 'owner')"),
    (_bad_kinds, "Actor(**given)"),
    (_bad_kinds, "from customer_console.audit import Actor as A\nA(x, kind=k)"),
])
def test_the_fence_refuses(judge, source):
    """Each shape that a reviewer found, or could write next."""
    assert len(judge([_Module("main.py", source)])) == 1


def test_the_word_staff_has_five_homes():
    """The session property, the two rows of the sign-in that MAKES the session,
    the first admin, whom a correct code proved (OPC-PK-1b), and the person whom
    an authenticator proved (OPC-PK-2a-i). One more home is a place that could
    forge a staff record."""
    homes = []
    for m in _modules():
        made = {
            call for call in m.calls({"Actor"})
            if any(isinstance(a, ast.Constant) and a.value == "staff"
                   for a in [*call.args, *(k.value for k in call.keywords)])
        }
        for node in ast.walk(m.tree):
            fn = m.function_of(node)
            name = fn.name if fn else "(module)"
            if node in made or (name == "actor_kind" and isinstance(node, ast.Constant)
                                and node.value == "staff"):
                homes.append(f"{m.name}:{name}")
    assert homes == ["auth.py:actor_kind", "main.py:operator_sign_in", "main.py:operator_sign_in",
                     "operator_code.py:_first_admin", "operator_passkey.py:_staff_record"]


def test_one_insert_of_control_audit_in_the_service():
    homes = [
        path.name
        for path in sorted(_CC.glob("**/*.py"))
        for _ in re.finditer(r"INSERT\s+INTO\s+control_audit\b",
                             path.read_text(encoding="utf-8"), re.IGNORECASE)
    ]
    assert homes == ["audit.py"]


# The two scans of OPC-PK-2a-i (task 7029). They live here, and not in the R8
# file of the passkeys, because a scan in an R8 file makes each Python change
# select that whole file (the limit in test_affected_tests.py).
def test_two_places_make_a_session() -> None:
    """The source half of T11 of the passkey spec: the old route, and
    ``operator_passkey._open_session``."""
    homes = [
        f"{path.name}:{fn.name}"
        for path in sorted(_CC.glob("*.py"))
        for fn in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(fn, _FUNCTION)  # an `async def` too
        for n in ast.walk(fn)
        if isinstance(n, ast.Call) and getattr(n.func, "attr", None) == "operator_session_insert"
    ]
    assert homes == ["main.py:operator_sign_in", "operator_passkey.py:_open_session"]


def test_the_acts_of_a_passkey_are_in_the_correct_list() -> None:
    """Task 6973. A person adds and removes their own passkey, so those two would
    hide the admin who last changed the row. A reset is the act of an admin."""
    own = {"operator.passkey_added", "operator.passkey_removed"}
    assert own <= UNSTAMPED_ACTIONS and not own & frozenset().union(*STAMP_ACTIONS.values())
    assert "operator.passkey_reset" in STAMP_ACTIONS["operator"] - UNSTAMPED_ACTIONS


def test_one_module_reads_the_webauthn_library() -> None:
    """``operator_passkey.py`` is the only importer of ``webauthn`` (apps/AGENTS.md)."""
    readers = set()
    for path in sorted(_CC.glob("**/*.py")):
        for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = ([n.module or ""] if isinstance(n, ast.ImportFrom)
                     else [a.name for a in n.names] if isinstance(n, ast.Import) else [])
            if any(name.split(".")[0] == "webauthn" for name in names):
                readers.add(path.name)
    assert readers == {"operator_passkey.py"}
