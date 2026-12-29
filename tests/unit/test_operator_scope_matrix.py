"""Each route of the role matrix says how it meets the scope — OPC-ID-9b, task 7018.

Spec: ``project-docs/specs/operator_signin_and_record.md`` §11.4 and §11.7.

Hermetic: it reads the route table and the source, so it runs with no database.
The behaviour is in ``test_operator_scope_r8.py``.

⚠️ It proves the shape. It cannot prove that a handler which calls ``_org_id``
reads nothing of another customer beside it. The review and the R8 file do that.
"""
from __future__ import annotations

import ast
import dataclasses
import pathlib
import re
import typing
from typing import get_args

import pytest

pytest.importorskip("fastapi")
from customer_console import main, operator_roles
from customer_console.auth import require_operator
from customer_console.operator_roles import MATRIX, SCOPE_CLASSES, RouteRule
from pydantic import BaseModel

_TREE = ast.parse(pathlib.Path(main.__file__).read_text(encoding="utf-8"))
_FUNCTIONS = {n.name: n for n in _TREE.body if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)}
_ROUTES = {(m, r.path): r for r in main.app.routes for m in getattr(r, "methods", None) or ()}

#: A slug-like name: ``org_slug``, ``org_slugs``, ``slug``, ``organization_id``.
#: ``plan_slug`` names a plan, and ``org_name`` of a new customer is no lookup.
_NAMES_A_CUSTOMER = re.compile(
    r"^slugs?$|(^|_)(org|orgs|organization|organizations|customer|customers|tenant|tenants)"
    r"(_(id|ids|slug|slugs|key|keys))?$", re.I)

#: A slug-like input with no class ``customer``. Each one is ``global``, so a
#: person with assigned customers gets 403 before the slug means anything.
GLOBAL_WITH_A_SLUG = {
    ("POST", "/orgs/provision"): "it makes the customer, so no customer exists yet",
    ("PATCH", "/operators/{operator_id}/scope"): "only a super admin, who holds all customers",
    ("POST", "/registry/members/domain-join"): "only a box asks, and it refuses each operator",
    ("POST", "/orgs/clean-start"): "an act for the whole fleet, with a list of customers",
}

#: Limited routes that two credentials open, so ``_scoped_operator`` is not their
#: door. The handler refuses the operator arm itself.
OWN_REFUSAL = {
    ("POST", "/orgs/provision"): "403 through _require_all_customers",
    ("POST", "/registry/orgs"): "400: only a box asks",
    ("POST", "/registry/providers/health"): "400: only a box asks",
    ("POST", "/registry/members/domain-join"): "403: only a box asks",
}

_LIMITED = {"total", "global"}

#: A list that needs no filter, and why.
UNFILTERED_LISTS = {("GET", "/operators"): "a row of our staff is no row of a customer"}

#: The routes that read a list, or a total, when no customer is sent.
OPTIONAL_LISTS = {("GET", "/activity"), ("GET", "/admin/usage/daily")}


def _calls(fn: ast.AST) -> list[ast.Call]:
    return [n for n in ast.walk(fn) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)]


def _reaches(name: str, wanted: set[str], seen: set[str] | None = None) -> bool:
    """Does the function *name* of ``main`` call one of *wanted*, at any depth?"""
    seen = seen if seen is not None else set()
    if name in seen or name not in _FUNCTIONS:
        return False
    seen.add(name)
    called = {c.func.id for c in _calls(_FUNCTIONS[name])}
    return bool(called & wanted) or any(_reaches(c, wanted, seen) for c in called)


def _models(annotation) -> list[type[BaseModel]]:
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return [annotation]
    return [m for a in get_args(annotation) for m in _models(a)]


def _fields(model: type[BaseModel], seen: frozenset = frozenset()) -> set[str]:
    out: set[str] = set()
    if model in seen:
        return out
    for name, field in model.model_fields.items():
        out |= {name, field.alias or name}
        for inner in _models(field.annotation):
            out |= _fields(inner, seen | {model})
    return out


def _inputs(route) -> set[str]:
    """The name of each input: the path, the query, and each field of the body."""
    dep = route.dependant
    names = {p.name for p in (*dep.path_params, *dep.query_params, *dep.header_params, *dep.body_params)}
    # The annotation is a string in `main`, so read the resolved type.
    for name, hint in typing.get_type_hints(route.endpoint, include_extras=True).items():
        for model in _models(hint) if name != "return" else []:
            names |= _fields(model)
    return names


def _names_a_customer(route) -> set[str]:
    return {n for n in _inputs(route) if _NAMES_A_CUSTOMER.search(n)}


def _depends_on(dependant, call) -> bool:
    return any(d.call is call or _depends_on(d, call) for d in dependant.dependencies)


def test_a_row_without_a_class_does_not_build():
    scope = next(f for f in dataclasses.fields(RouteRule) if f.name == "scope")
    assert scope.default is dataclasses.MISSING and scope.default_factory is dataclasses.MISSING
    with pytest.raises(TypeError):
        RouteRule("viewer")


def test_each_row_names_a_known_class():
    assert {"customer", "list", "total", "global", "self", "open"} == SCOPE_CLASSES
    wrong = {k: r.scope for k, r in MATRIX.items() if r.scope not in SCOPE_CLASSES}
    assert not wrong


def test_the_classes_that_let_an_assigned_person_in_are_these():
    """⚠️ A row here meets no scope check at all. Add one only when its answer holds
    no word of a customer, and say why in ``MATRIX``."""
    let_in = {k for k, r in MATRIX.items() if r.scope in {"self", "open"}}
    assert let_in == {
        ("GET", "/operators/session"), ("DELETE", "/operators/session"),
        ("GET", "/operators/elevate"), ("POST", "/operators/elevate"), ("DELETE", "/operators/elevate"),
        ("GET", "/operators/me/passkeys"), ("DELETE", "/operators/me/passkeys/{passkey_id}"),
        # The caller's own ticket. It answers with an id and a word.
        ("POST", "/orgs/tickets/close"),
        ("GET", "/admin/usage/status"), ("GET", "/billing/catalog"), ("GET", "/catalog/providers"),
    }


def test_the_scan_of_the_inputs_sees_the_routes_that_name_a_customer():
    """A scan that finds nothing passes for the wrong reason."""
    named = {k for k in MATRIX if _names_a_customer(_ROUTES[k])}
    for key in (("GET", "/billing/summary"), ("GET", "/activity"), ("POST", "/registry/seats"),
                ("POST", "/catalog/providers/{provider_id}/connect"), ("POST", "/orgs/provision"),
                ("PATCH", "/operators/{operator_id}/scope")):
        assert key in named, key
    assert ("POST", "/catalog/rates") not in named
    assert _NAMES_A_CUSTOMER.search("org_slugs") and _NAMES_A_CUSTOMER.search("slugs")
    assert not _NAMES_A_CUSTOMER.search("plan_slug")


def test_a_route_that_names_a_customer_is_of_the_class_customer():
    assert set(GLOBAL_WITH_A_SLUG) == operator_roles.GLOBAL_WITH_A_SLUG
    wrong = []
    for key, rule in MATRIX.items():
        if not (names := _names_a_customer(_ROUTES[key])):
            continue
        want = "global" if key in GLOBAL_WITH_A_SLUG else "customer"
        if rule.scope != want:
            wrong.append((key, sorted(names), rule.scope))
    assert not wrong, f"these take the name of a customer and skip the scope: {wrong}"


def test_each_customer_row_takes_a_name_and_reaches_the_scope():
    for key, rule in MATRIX.items():
        if rule.scope != "customer":
            continue
        route = _ROUTES[key]
        assert _names_a_customer(route), f"{key} names no customer, so its class is wrong"
        assert _reaches(route.endpoint.__name__, {"_org_id", "_find_org"}), f"{key} never reads the scope"


#: Inputs that are plain data: a word, a number, a date, a switch, a page, a secret to
#: store, or a name of our own catalog. An address names a person, and each statement
#: matches it inside the customer. ⚠️ A name that can find a row (a lot, an invoice, a
#: code) never goes here. It goes in ``SECOND_HANDLES``, with a reason.
PLAIN_DATA = frozenset({
    "action", "actor", "amount_paise", "api_base", "app", "confirm", "credits", "days",
    "display_name", "enabled", "end", "expires_at", "export_window_days", "form", "kind",
    "label", "limit", "max_redemptions", "mode", "name", "note", "older", "percent_bp", "plan_slug",
    "price_paid_inr", "provider", "reason", "seat_tier", "seats", "secret", "since", "source", "start",
    "step", "target", "target_kind", "term_months", "until",
    "actor_email", "email", "member_email", "new_owner_email",
    # The body itself, which FastAPI also names.
    "req",
})

#: Each other input of a ``customer`` row, and why it opens no other customer.
#: ⚠️ Add one only after you read the statement that uses it.
SECOND_HANDLES = {
    ("POST", "/keys/revoke", "prefix"): "store.revoke_key matches the customer and the prefix",
    ("GET", "/activity", "cursor"): "a place in the order. The statement still filters each row",
    ("GET", "/activity", "target_id"): "one more condition of store.activity_page, which still filters each row",
    ("GET", "/admin/usage/calls", "tier"): "one more condition of store.usage_calls_page, which binds each row to the customer",
    ("GET", "/admin/usage/calls", "model"): "one more condition of store.usage_calls_page, which binds each row to the customer",
    ("GET", "/admin/usage/calls", "cursor"): "store.usage_calls_page finds the row of the cursor inside the customer only",
    ("POST", "/credits/grant", "ref"): "a word of the ledger, unique inside one customer. It finds no row",
    ("POST", "/billing/subscriptions/activate", "reference"): "a word of the ledger and of the record. It finds no row",
    ("POST", "/orgs/forms/takedown", "form_id"): "a word of the record. The Console holds no form",
    ("POST", "/orgs/tickets", "act"): "a word of a closed list. The ticket is for the customer of _org_id",
    ("POST", "/orgs/tickets", "value"): "a word of the act, held in the ticket of that customer",
    ("POST", "/registry/tickets/redeem", "act"): "operator_tickets.refusal compares it with the ticket",
    ("POST", "/registry/tickets/redeem", "value"): "operator_tickets.refusal compares it with the ticket",
    ("POST", "/registry/tickets/redeem", "ticket"): "operator_tickets.refusal asks that its customer is the one of the body",
    ("POST", "/catalog/providers/{provider_id}/connect", "provider_id"): "a vendor, the same for each customer",
}


def _second_handles(route) -> set[str]:
    return _inputs(route) - _names_a_customer(route) - PLAIN_DATA


def test_a_customer_row_takes_one_customer_and_no_second_one():
    """``_org_id`` checks one name. A second one beside it goes past the check."""
    many = {k: sorted(names) for k, r in MATRIX.items() if r.scope == "customer"
            if len(names := _names_a_customer(_ROUTES[k])) != 1}
    assert not many


def test_each_word_of_plain_data_is_in_use():
    """A word that no route takes hides the next input with that name."""
    used = set().union(*(_inputs(_ROUTES[k]) for k, r in MATRIX.items() if r.scope == "customer"))
    assert used >= PLAIN_DATA, sorted(PLAIN_DATA - used)


def test_each_second_handle_of_a_customer_route_has_a_reason():
    """The own slug with the lot of another customer passes ``_org_id``. So a person
    reads the statement behind each input that is no plain data, and says why it is safe."""
    found = {(*key, n) for key, rule in MATRIX.items() if rule.scope == "customer"
             for n in _second_handles(_ROUTES[key])}
    assert found == set(SECOND_HANDLES), (
        "bind the statement to the customer, then name it here: "
        f"{sorted(found ^ set(SECOND_HANDLES))}")


def test_the_scan_sees_the_lot_of_another_customer():
    """A made-up route: the own slug, and the id of a lot that can be of anybody."""
    from fastapi import FastAPI

    class Refund(BaseModel):
        org_slug: str
        target_org_slug: str
        lot_id: str
        invoice: str
        code: str
        reason: str

    app = FastAPI()

    def refund(req: Refund, batch_ref: str | None = None) -> None: ...

    refund.__annotations__ = {"req": Refund, "batch_ref": str | None, "return": None}
    app.post("/credits/refund")(refund)
    [route] = [r for r in app.routes if r.path == "/credits/refund"]
    assert _second_handles(route) == {"lot_id", "batch_ref", "invoice", "code"}
    assert _names_a_customer(route) == {"org_slug", "target_org_slug"}


def test_an_optional_customer_never_skips_the_check_when_it_is_missing():
    """``_org_id(...) if slug else None`` gives the act for ALL customers."""
    lookups = {"_org_id", "_find_org", "_optional_org_id"}
    for fn in _FUNCTIONS.values():
        for node in ast.walk(fn):
            if isinstance(node, ast.IfExp):
                inside = {c.func.id for c in _calls(node)} & lookups
                assert not inside, f"{fn.name}: use _optional_org_id, line {node.lineno}"


def test_each_lookup_of_a_customer_takes_the_staff_identity():
    seen = 0
    for fn in _FUNCTIONS.values():
        for call in _calls(fn):
            if call.func.id not in {"_org_id", "_find_org", "_optional_org_id", "_require_all_customers"}:
                continue
            seen += 1
            at = 1 if call.func.id == "_require_all_customers" else 2
            assert len(call.args) > at, f"{fn.name}:{call.lineno} gives no staff"
            assert ast.unparse(call.args[at]) in {"staff", "request.state.staff"}, f"{fn.name}:{call.lineno}"
    assert seen > 33


def test_only_one_statement_of_main_finds_a_customer_by_its_slug():
    """A handler with its own SQL, or a direct call of the store, skips the scope."""
    source = ast.unparse(_TREE)
    assert not re.search(r"FROM organization\s+WHERE\s+slug", source)
    callers = {fn.name for fn in _FUNCTIONS.values() for n in ast.walk(fn)
               if isinstance(n, ast.Attribute) and n.attr == "organization_in_scope"}
    assert callers == {"_find_org"}


def test_each_limited_route_has_the_central_refusal():
    missing = []
    for key, rule in MATRIX.items():
        if rule.scope not in _LIMITED or key in OWN_REFUSAL:
            continue
        if not _depends_on(_ROUTES[key].dependant, main._scoped_operator):
            missing.append(key)
    assert not missing, f"an assigned person reaches these: {missing}"
    for key in OWN_REFUSAL:
        assert MATRIX[key].scope == "global" and not _depends_on(_ROUTES[key].dependant, main._scoped_operator)
    assert _reaches("provision", {"_require_all_customers"})


def test_no_route_takes_the_operator_door_without_the_scope():
    """``auth.Operator`` alone skips it. ``main`` gives the name to the scoped door."""
    bare = [r.path for r in main.app.routes if hasattr(r, "dependant")
            and any(d.call is require_operator for d in r.dependant.dependencies)]
    assert not bare


def test_each_list_asks_whose_customers_it_keeps_to():
    want = {k for k, r in MATRIX.items() if r.scope == "list"} - set(UNFILTERED_LISTS) | OPTIONAL_LISTS
    asks = {k for k in MATRIX if _reaches(_ROUTES[k].endpoint.__name__, {"_held_by"})}
    assert asks == want


#: The tables that a list reads with no filter. They hold our catalog and our prices.
SHARED_TABLES = frozenset({
    "credit_price", "feed_sync_log", "model_capability", "model_profile", "model_rate_card",
    "task_catalog", "tier_binding", "tier_catalog", "tier_rate_card", "vendor_price_feed",
})

#: A call of a list with ``conn`` and no filter, and why.
NO_CUSTOMER_IN_IT = {
    "_held_by": "it finds the filter",
    "_find_org": "it checks the scope of one customer",
    "_org_id": "it checks the scope of one customer",
    "_with_signed_offers": "offers of a vendor, from the catalog tables",
}


def _only_with_no_filter(fn: ast.AST) -> set[int]:
    """The nodes that run only when ``held_by`` is None: ``y`` of ``x if held_by else y``,
    and ``x`` of ``x if held_by is None else y``, also with more conditions by ``and``."""
    out = set()
    for e in (n for n in ast.walk(fn) if isinstance(n, ast.IfExp)):
        tests = e.test.values if isinstance(e.test, ast.BoolOp) and isinstance(e.test.op, ast.And) else [e.test]
        if ast.unparse(e.test) == "held_by":
            out |= {id(n) for n in ast.walk(e.orelse)}
        elif {ast.unparse(t) for t in tests} & {"held_by is None", "not held_by"}:
            out |= {id(n) for n in ast.walk(e.body)}
    return out


def _takes_conn(call: ast.Call) -> bool:
    return "conn" in {ast.unparse(a) for a in (*call.args, *(k.value for k in call.keywords))}


def _reads_past_the_scope(fn: ast.AST) -> list[str]:
    """Each read of a LIST handler that does not keep to the customers of the person.

    A read is safe with ``held_by=held_by`` to a function of ``store``, or when it runs
    only for a person with all customers, or when it names the tables of our catalog only.
    ⚠️ ``store`` alone, because :func:`_unfiltered` reads the statements of that file.
    """
    if not any(isinstance(a, ast.Assign) and "held_by" in {ast.unparse(t) for t in a.targets}
               and "_held_by" in {c.func.id for c in _calls(a.value)} for a in ast.walk(fn)):
        return ["it never asks _held_by"]
    guarded = _only_with_no_filter(fn)
    bad, bound = [], bool(guarded)
    for call in (n for n in ast.walk(fn) if isinstance(n, ast.Call)):
        direct = ast.unparse(call.func) in {"conn.execute", "conn.scalar", "conn.scalars"}
        if id(call) in guarded or not (direct or _takes_conn(call)):
            continue
        if any(k.arg == "held_by" and ast.unparse(k.value) == "held_by" for k in call.keywords):
            bound = True
            if not ast.unparse(call.func).startswith("store."):
                bad.append(f"line {call.lineno} gives held_by to {ast.unparse(call.func)}, outside store")
        elif direct:
            words = " ".join(n.value for n in ast.walk(call) if isinstance(n, ast.Constant) and isinstance(n.value, str))
            words = re.sub(r"FROM provider_credential\s+WHERE organization_id IS NULL", "", words)  # our own keys
            tables = set(re.findall(r"\b(?:FROM|JOIN)\s+(\w+)", words))
            if not tables or tables - SHARED_TABLES:
                bad.append(f"line {call.lineno} reads {sorted(tables)}")
        elif ast.unparse(call.func) not in NO_CUSTOMER_IN_IT:
            bad.append(f"line {call.lineno} calls {ast.unparse(call.func)}")
    return bad + ([] if bound else ["it gives held_by to no read"])


def test_each_read_of_a_list_keeps_to_the_customers_of_the_person():
    """🔴 Each route of the class LIST, also one that a merge brings, gives ``held_by`` to
    each read. The guard lets the person in, so the filter is the control."""
    lists = {k for k in _ROUTES if operator_roles.scope_class(*k) == "list"}
    assert set(UNFILTERED_LISTS) <= lists
    found = {k: _reads_past_the_scope(_FUNCTIONS[_ROUTES[k].endpoint.__name__])
             for k in lists - set(UNFILTERED_LISTS) | OPTIONAL_LISTS}
    assert len(found) >= 8 and not {k: bad for k, bad in found.items() if bad}


def test_the_scan_sees_each_read_that_loses_the_filter():
    """Each ``held_by=held_by`` of ``main`` goes, one at a time."""
    source, seen = ast.unparse(_TREE), 0
    for fn in ast.parse(source).body:
        if not isinstance(fn, ast.FunctionDef) or "_held_by" not in {c.func.id for c in _calls(fn)}:
            continue
        text_ = ast.unparse(fn)
        for at in re.finditer(r"held_by=held_by", text_):
            seen += 1
            lost = text_[:at.start()] + "held_by=None" + text_[at.end():]
            assert _reads_past_the_scope(ast.parse(lost).body[0]), f"{fn.name}, read {at.start()}"
    assert seen == 15


@pytest.mark.parametrize("body", [
    "rows = store.last_changes(conn, targets=t)",
    "held_by = _held_by(conn, staff, 'x')\n return rows",
    "held_by = _held_by(conn, staff, 'x')\n a = store.a(conn, held_by=held_by)\n b = usage_days.all(conn)",
    "held_by = _held_by(conn, staff, 'x')\n a = store.a(conn, held_by=held_by)\n conn.execute(text('SELECT 1 FROM usage_event'))",
    "held_by = _held_by(conn, staff, 'x')\n a = store.a(conn, held_by=held_by)\n conn.execute(_ALL)",
    "held_by = _held_by(conn, staff, 'x')\n a = store.a(conn, held_by=held_by)\n b = store.b(conn) if held_by else []",
    "held_by = _held_by(conn, staff, 'x')\n a = store.a(conn, held_by=held_by)\n b = [] if held_by is None else store.b(conn)",
    "held_by = _held_by(conn, staff, 'x')\n a = store.a(conn, held_by=held_by)\n b = store.b(conn) if held_by is None or x else []",
    "held_by = _held_by(conn, staff, 'x')\n a = store.a(conn, held_by=held_by)\n b = store.b(conn=conn)",
    "held_by = _held_by(conn, staff, 'x')\n b = usage_days.a(conn, held_by=held_by)",
])
def test_the_scan_sees_a_list_with_no_filter(body):
    assert _reads_past_the_scope(ast.parse(f"def f(conn, staff):\n {body}").body[0])


def test_the_scan_passes_a_list_with_the_filter():
    """The other half: a scan that is red for each handler says nothing."""
    body = ("held_by = _held_by(conn, staff, 'x')\n a = store.a(conn=conn, held_by=held_by)\n"
            " b = [] if held_by else store.b(conn)\n c = store.c(conn) if x and held_by is None else None")
    assert _reads_past_the_scope(ast.parse(f"def f(conn, staff):\n {body}").body[0]) == []


#: A statement or a call of a list in ``store`` with no filter, and why.
NO_FILTER_NEEDED = {
    ("cross_org_summary", "seat_grid_plans"): "the plans of our catalog",
}


def _unfiltered(source: str) -> set[tuple[str, str]]:
    """Each ``text(...)`` and each call with ``conn`` that lacks the filter, in each
    function of *source* that takes ``held_by``. A statement in a constant of the module
    never has it, so its name counts too."""
    out = set()
    tree = ast.parse(source)
    constants = {n.id for a in tree.body if isinstance(a, ast.Assign | ast.AnnAssign)
                 and "text" in {c.func.id for c in _calls(a)}
                 for n in ast.walk(a) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
    filters = {"customers_held_sql", "acts_visible_sql"}
    for fn in tree.body:
        if not isinstance(fn, ast.FunctionDef) or "held_by" not in {a.arg for a in fn.args.args + fn.args.kwonlyargs}:
            continue
        out |= {(fn.name, n.id) for n in ast.walk(fn) if isinstance(n, ast.Name) and n.id in constants}
        for call in _calls(fn):
            if call.func.id == "text":
                given = [c for c in _calls(call) if c.func.id in filters]
                if not given or any(ast.unparse(c.args[1]) != "held_by" for c in given):
                    out.add((fn.name, f"statement {ast.unparse(call.args[0])[:60]}"))
            elif _takes_conn(call):
                if not any(k.arg == "held_by" and ast.unparse(k.value) == "held_by" for k in call.keywords):
                    out.add((fn.name, call.func.id))
    return out


def test_each_statement_of_the_store_with_held_by_has_the_filter():
    from customer_console import store

    assert _unfiltered(pathlib.Path(store.__file__).read_text(encoding="utf-8")) == set(NO_FILTER_NEEDED)


def test_the_scan_sees_each_filter_that_is_lost():
    """🔴 A merge can drop one filter with no conflict. Each filter goes, one at a time."""
    from customer_console import store

    source = pathlib.Path(store.__file__).read_text(encoding="utf-8")
    filters = list(re.finditer(r"\{(customers_held_sql|acts_visible_sql)\('[a-z_.]+', held_by\)\}", source))
    assert len(filters) >= 15
    unseen = [source[:f.start()].count("\n") + 1 for f in filters
              if _unfiltered(source[:f.start()] + "TRUE" + source[f.end():]) == set(NO_FILTER_NEEDED)]
    assert not unseen, f"the filter of these lines can go with no sign of it: {unseen}"


def test_the_scan_sees_a_statement_with_no_filter():
    source = """
def a(conn, *, held_by=None):
    conn.execute(text(f"SELECT 1 FROM x WHERE {customers_held_sql('x.o', held_by)}"))
    conn.execute(text("SELECT count(*) FROM x"))
    conn.execute(text(f"SELECT 2 FROM x WHERE {customers_held_sql('x.o', None)}"))
    more(conn)
    other(conn=conn)
    more(conn, held_by=held_by)
    conn.execute(_COUNT)
    conn.execute(_TOTAL)
def b(conn):
    conn.execute(text("SELECT 3"))
_COUNT = text("SELECT count(*) FROM x")
_TOTAL: TextClause = text("SELECT 4").bindparams()
_PAGE = 50
"""
    assert {name for _, name in _unfiltered(source)} == {
        "statement 'SELECT count(*) FROM x'",
        'statement f"SELECT 2 FROM x WHERE {customers_held_sql(\'x.o\', None)}"', "more", "other", "_COUNT", "_TOTAL"}


def test_the_record_replaces_each_sign_that_postgres_cannot_hold():
    from customer_console.audit import storable

    assert storable("a\x00b\ud800c\udfff") == "a\ufffdb\ufffdc\ufffd"
    assert storable("Zoë \U0001f600\n\ue000") == "Zoë \U0001f600\n\ue000"


def test_a_route_with_no_class_is_refused_and_not_let_in():
    assert operator_roles.scope_class("GET", "/no/such/route") == "global"
