"""The §5 role matrix, checked against the SOURCE — no database needed.

Spec: ``project-docs/specs/customer_console.md`` §5 · CP-12e.

🔴 **These three moved out of `test_operator_roles.py` on 2026-08-30, and the
reason is the whole point.** That module is R8-gated: a `pytestmark` skips
every test in it unless `CUSTOMER_CONSOLE_DATABASE_URL` names a real Postgres.
Correct for the forty-odd tests that drive the API. Wrong for these three,
which read a file and a dict and touch no database at all — so on a developer's
machine they could not run, and the only place they ever failed was CI, two and
a half minutes after a push.

That is exactly what happened: `GET /admin/usage/orgs` and
`GET /admin/usage/daily` shipped with an `Operator` gate and no matrix row, the
matrix failed closed, and a signed-in operator opening `/usage` would have been
refused with an unexplained 403. The fence caught it — one push too late.

⚠️ **Do not add a database-backed test to this file.** Its value is that it
runs everywhere, always. One `pytestmark` here would put all three back behind
the same gate they were just freed from.
"""
from __future__ import annotations

import pathlib
import re

REPO = pathlib.Path(__file__).resolve().parents[2]

_ROOT = pathlib.Path(__file__).resolve().parents[2]

_MAIN = (
    _ROOT / "apps" / "services" / "customer_console" / "customer_console"
    / "main.py"
)

#: The dependency names that mark a route as operator-reachable.
#: ⚠️ EVERY dual-arm gate belongs here. ResolveCaller was missing until
#: 2026-08-30, so this fence passed green while `/registry/resolve` had no
#: matrix row and every signed-in operator got 403 on it — the exact
#: "mystery 403" class the module docstring describes.
_GATES = (
    "Operator", "ProvisionCaller", "SeatAdminCaller", "MemberAdminCaller",
    "CatalogCaller", "ResolveCaller",
    # AO-2: the vendor alert read of a box. Its handler 400s an operator, and
    # it needs a row for the reason the `/registry/orgs` row gives.
    "ServeReadCaller",
    # SGN-4b: the join by domain. Its handler 403s an operator with a sentence.
    "DomainJoinCaller",
    # SGN-4d-1: the read of the resolve. It refuses an operator in the same way.
    "ResolveCheckCaller",
)

_ROUTE = re.compile(
    r'@app\.(get|post|patch|delete)\("([^"]+)"\)\s*\ndef \w+\(([^)]*)\)',
    re.S,
)


def test_every_operator_gated_route_has_a_matrix_row():
    """Done-when 14, as a SOURCE fence.

    ⚠️ This is the test that stops the matrix rotting. A new operator route
    added without a row is refused at RUNTIME (the matrix fails closed), which
    is safe but arrives as a mystery 403 in production. This makes it arrive
    when the developer runs the suite, which is what R7 asks a rule to do.
    """
    from customer_console import operator_roles

    src = _MAIN.read_text(encoding="utf-8")
    missing = []
    for m in _ROUTE.finditer(src):
        method, path, args = m.group(1).upper(), m.group(2), m.group(3)
        if not any(re.search(rf":\s*{g}\b", args) for g in _GATES):
            continue
        if operator_roles.rule_for(method, path) is None:
            missing.append(f"{method} {path}")

    assert not missing, (
        "these operator-reachable routes have no row in the §5 matrix, so a "
        f"signed-in operator is refused with an unexplained 403: {missing}"
    )


def test_the_matrix_names_no_route_that_does_not_exist():
    """The mirror of the above — a row for a deleted route is a lie."""
    from customer_console import operator_roles

    src = _MAIN.read_text(encoding="utf-8")
    declared = {
        (m.group(1).upper(), m.group(2))
        for m in re.finditer(r'@app\.(get|post|patch|delete)\("([^"]+)"\)', src)
    }
    # CP-12d and CP-12f add `/operators*`; a row may legitimately land first.
    stale = [
        f"{k[0]} {k[1]}"
        for k in operator_roles.MATRIX
        if k not in declared and not k[1].startswith("/operators")
    ]
    assert not stale, f"the matrix names routes that do not exist: {stale}"


def test_every_matrix_row_names_a_known_role():
    from customer_console import operator_roles
    from customer_console.operators import ROLES

    for key, rule in operator_roles.MATRIX.items():
        assert rule.min_role in ROLES, f"{key} demands an unknown role"


def test_every_window_test_pins_the_flag():
    """⚠️ The fence for the mistake D72 actually made.

    Flipping the default broke tests in FOUR files. I ran a list I had
    guessed at, found four failures in one file, fixed those, and pushed —
    and CI found three more in three files I had not opened.

    A default that other suites depend on cannot be changed by hunting the
    fallout file by file. So: any suite that asserts a WINDOW refusal must
    also pin `OPERATOR_ELEVATION_REQUIRED`, and this says so in CI rather
    than leaving it to whoever changes the default next.
    """
    tests = REPO / "tests" / "unit"
    # The vocabulary a window-dependent assertion is written in.
    marks = ("without_a_window", "needs_the_WINDOW", "AND_window",
             "NotElevated", "elevation_window")
    missing = []
    for path in sorted(tests.glob("test_*.py")):
        body = path.read_text(encoding="utf-8")
        if any(m in body for m in marks) and "OPERATOR_ELEVATION_REQUIRED" not in body:
            missing.append(path.name)
    assert not missing, (
        "these suites assert a window refusal but do not pin the flag, so they"
        " break silently when the D72 default changes: " + ", ".join(missing)
    )


def test_the_member_remove_door_is_an_editor_act_with_no_window():
    """The rank the operator BFF pre-checks, pinned here (2026-10-15).

    The BFF checks EDITOR for a removal before it calls the tenant plane. A
    row at a higher rank, or one that needs a window, would let the tenant
    plane remove the person and then refuse the Console half with a 403. The
    rank is the seat release's, because a removal releases seats and grows
    nothing.
    """
    from customer_console import operator_roles
    from customer_console.operators import EDITOR

    rule = operator_roles.rule_for("POST", "/registry/members/remove")
    assert rule is not None, "the member-remove door has no matrix row"
    assert rule.min_role == EDITOR
    assert not rule.elevated
    release = operator_roles.rule_for("POST", "/billing/seats/release")
    assert (rule.min_role, rule.elevated) == (
        release.min_role, release.elevated)


def test_the_takedown_of_a_form_is_an_admin_act_with_no_window():
    """Task 5900. Nothing opens the form again, so it takes the role of the
    suspend. The BFF pre-checks ADMIN and no window, so a row that needs a window
    would close a form and then refuse its record."""
    from customer_console import operator_roles
    from customer_console.operators import ADMIN

    rule = operator_roles.rule_for("POST", "/orgs/forms/takedown")
    assert rule is not None, "the takedown has no matrix row"
    assert rule.min_role == ADMIN == operator_roles.rule_for("POST", "/orgs/lifecycle").min_role
    assert not rule.elevated


def test_the_org_rename_door_is_an_editor_act_with_no_window():
    """CP-8 "Rename an organization" (2026-10-27). The BFF pre-checks EDITOR.

    The BFF renames the tenant plane first, then calls this door. A row at a
    higher rank, or one that needs a window, would let the tenant rename land
    and then refuse the Console half with a 403.
    """
    from customer_console import operator_roles
    from customer_console.operators import EDITOR

    rule = operator_roles.rule_for("POST", "/registry/orgs/rename")
    assert rule is not None, "the org-rename door has no matrix row"
    assert rule.min_role == EDITOR
    assert not rule.elevated


def test_a_super_admin_passes_each_row_of_an_admin():
    """OPC-ID-9a (D277). A test for the word ``admin`` alone would lock the
    super admin out, and ``ADMIN_ROLES`` and the rank must say the same."""
    from customer_console import operator_elevation, operator_roles
    from customer_console.operators import ADMIN, ADMIN_ROLES, ROLES, SUPER_ADMIN

    assert max(ROLES, key=operator_roles.rank) == SUPER_ADMIN
    assert {r for r in ROLES if operator_roles.rank(r) >= operator_roles.rank(ADMIN)} == ADMIN_ROLES
    for method, path in operator_roles.MATRIX:
        operator_roles.check_route(SUPER_ADMIN, method, path)
    operator_elevation.may_elevate(SUPER_ADMIN)


def test_the_staff_writes_stay_at_admin():
    """OPC-ID-9a. Who writes a staff row depends on the flag and on the list, so
    ``main._staff_writer`` decides. A row at ``super_admin`` would lock each
    person out while no super admin exists."""
    from customer_console import operator_roles
    from customer_console.operators import ADMIN

    for key in (("POST", "/operators"), ("PATCH", "/operators/{operator_id}"),
                ("DELETE", "/operators/{operator_id}")):
        assert operator_roles.rule_for(*key).min_role == ADMIN


def test_each_write_of_a_staff_row_takes_the_lock_of_the_list():
    """OPC-ID-9a. A new writer that skips ``_staff_writer`` skips each guard."""
    import ast

    writes = {"operator_insert", "operator_set_role", "operator_set_status"}
    for name, lock in (("main.py", "_staff_writer"), ("operators.py", "lock_staff_list")):
        tree = ast.parse((_MAIN.parent / name).read_text(encoding="utf-8"))
        seen = 0
        for fn in ast.walk(tree):
            if not isinstance(fn, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            at = [(n.lineno, getattr(n.func, "attr", getattr(n.func, "id", ""))) for n in ast.walk(fn)
                  if isinstance(n, ast.Call)]
            if first := min((line for line, called in at if called in writes), default=0):
                seen += 1
                assert any(line < first for line, called in at if called == lock), f"{name}:{fn.name}"
        assert seen, f"{name} writes no staff row, so this test reads nothing"
