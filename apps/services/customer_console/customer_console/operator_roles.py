"""What each operator role may reach — the matrix, and nothing else.

Spec: ``project-docs/specs/operator_identity_and_access.md`` §5 · §8.1
done-whens 13-15 · **D64.3**. Board: WS-31 **CP-12c**.

**One table, checked before the route body runs.** Until CP-12c anybody who
signed in could do anything, and that included destroying a customer's tenant
plane (spec §2, F4).

⚠️ **The matrix FAILS CLOSED.** A route that reaches
:func:`customer_console.auth.require_operator` and has no row here is refused.
That is deliberate and it is the fence done-when 14 asks for: a new operator
route is shut until somebody decides who may use it, rather than open until
somebody remembers to close it. ``test_operator_roles.py`` names the same rule
at source level so the failure arrives in CI rather than in production.

⚠️ **The role is checked BEFORE the organization is read.** That is what makes
done-when 15 true: a ``viewer`` probing ``POST /credits/grant`` gets the same
403 whether the company exists or not, so the refusal is not an oracle for
which customers we have.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from decimal import Decimal

from customer_console.operators import ADMIN, EDITOR, SUPER_ADMIN, VIEWER

_log = logging.getLogger("platform.operators")

__all__ = [
    "DEFAULT_CREDIT_ELEVATION",
    "GLOBAL_WITH_A_SLUG",
    "LIMITED_CLASSES",
    "MATRIX",
    "SCOPE_CLASSES",
    "RoleForbidden",
    "RouteRule",
    "check_route",
    "credit_elevation",
    "rank",
    "rule_for",
    "scope_class",
]

#: Narrowest first. A role admits a route when its rank is at least the
#: route's, which is the whole of the comparison — there is no second
#: vocabulary of per-route grants (D12 keeps ``group:<slug>`` for TENANTS).
_RANK = {VIEWER: 0, EDITOR: 1, ADMIN: 2, SUPER_ADMIN: 3}

#: ⚠️ **CREDITS, not paise — a deliberate correction to spec §5.**
#:
#: The spec named this `OPERATOR_CREDIT_ELEVATION_PAISE`. `POST /credits/grant`
#: grants a Decimal quantity of CREDITS, and the credit-to-rupee rate is a
#: `credit_price` row (017) the owner may not have set yet — the table ships
#: EMPTY on purpose (D19.2; setting it is H-42, an owner act). A threshold
#: in paise would be undefined until they do, and whoever hardcoded one
#: would be inventing a price. So the unit is the one the route moves.
#:
#: The NUMBER still echoes **D33.4b**'s ₹15,000 auto-top-up cap, so the two
#: ideas of "large enough to need a second thought" stay one idea.
#: ⚠️ Re-derive it against `credit_price` once the owner sets one.
DEFAULT_CREDIT_ELEVATION = 15_000


class RoleForbidden(Exception):
    """This role may not reach this route. Callers map this to **403**.

    ⚠️ ONE message for every cause, like
    :class:`customer_console.operators.OperatorForbidden`. A refusal that named
    the missing role would tell a caller how far off they were.
    """


@dataclass(frozen=True)
class RouteRule:
    """What a route demands."""

    min_role: str
    #: How the route meets the customers of a person (OPC-ID-9b): one word of
    #: :data:`SCOPE_CLASSES`. ⚠️ It has no default, so a new row does not build
    #: before somebody decides. Fence: ``test_operator_scope_matrix.py``.
    scope: str
    #: True when CP-12e must also find an open elevation window. The flag is
    #: recorded NOW so the matrix is written once — CP-12e reads it and adds
    #: the window check. Today it means "admin only", which is already the
    #: strongest thing this slice can enforce.
    elevated: bool = False


# ── The scope classes (OPC-ID-9b, ``operator_signin_and_record.md`` §11.4) ──
#
# They bind a person with the scope ``assigned``, while
# ``OPERATOR_CUSTOMER_SCOPE`` is ``enforce``. A person with ``all`` and the shared
# key meet none of them.

#: It names a customer. ``main._org_id`` answers 404 for one outside the scope.
CUSTOMER = "customer"
#: Rows of many customers. The person gets the rows of the own ones: the handler
#: takes ``main._held_by``, and each statement takes ``store.customers_held_sql``.
LIST = "list"
#: A number of the vendor or of all customers, which no filter can split. 403.
TOTAL = "total"
#: It changes or uses a thing that each customer shares. 403.
GLOBAL = "global"
#: The own session, window and passkeys of the caller. It lets the person in.
SELF = "self"
#: It holds no word and no number of a customer. It lets the person in, so the
#: row says why.
OPEN = "open"

SCOPE_CLASSES: frozenset[str] = frozenset({CUSTOMER, LIST, TOTAL, GLOBAL, SELF, OPEN})

#: The classes that ``main._scoped_operator`` refuses for an assigned person.
LIMITED_CLASSES: frozenset[str] = frozenset({TOTAL, GLOBAL})

#: Routes of the class ``global`` that still take the slug of a customer.
GLOBAL_WITH_A_SLUG: frozenset[tuple[str, str]] = frozenset({
    ("POST", "/orgs/provision"), ("PATCH", "/operators/{operator_id}/scope"),
    ("POST", "/orgs/clean-start"), ("POST", "/registry/members/domain-join"),
})


_R = RouteRule

#: **(METHOD, PATH) → what it demands.** The path is the ROUTE TEMPLATE as
#: FastAPI records it, not the requested URL.
MATRIX: dict[tuple[str, str], RouteRule] = {
    # ── Reads. Every operator sees the commercial record (D64.5) ────────────
    ("GET", "/orgs"): _R(VIEWER, LIST),
    ("GET", "/billing/summary"): _R(VIEWER, CUSTOMER),
    # OPEN: the plans and the prices that each customer sees.
    ("GET", "/billing/catalog"): _R(VIEWER, OPEN),
    ("GET", "/credits/balance"): _R(VIEWER, CUSTOMER),
    # TOTAL: one check of the books of all customers, with no filter in it.
    ("GET", "/credits/check"): _R(VIEWER, TOTAL),
    # The ledger history behind that balance. Same argument: the rows are
    # what a customer reads in a dispute, and "was this bank transfer
    # already credited?" must not need a privilege to answer.
    ("GET", "/credits/ledger"): _R(VIEWER, CUSTOMER),
    # Key PREFIXES only. `keys.py` states in its own docstring that a prefix is
    # "stored in the clear, indexed, and safe to show or log", so listing them
    # discloses nothing a viewer may not see. The SECRET never leaves `POST`.
    ("GET", "/keys"): _R(VIEWER, CUSTOMER),
    # Which providers we hold an account with, and when each was installed.
    # ⚠️ NO SECRET, and not a fragment of one — `store.provider_credential_
    # list` does not select the ciphertext column at all. Viewer for the same
    # reason `GET /keys` is: knowing which vendors serve our customers is
    # ordinary operational knowledge, and hiding it teaches people to ask.
    ("GET", "/providers/credentials"): _R(VIEWER, LIST),
    # What each vendor cost US over the window (migration 031). VIEWER, on the
    # same argument the row above makes: this is our own operating cost and not
    # any customer's data. An operator who cannot see the bill cannot judge
    # whether a price we charge is sound, and that judgement is ordinary work.
    # The read groups by vendor, names no organization, and excludes BYOK —
    # those tokens ran on a customer's own account and are not our spend.
    ("GET", "/providers/spend"): _R(VIEWER, TOTAL),
    # Can each vendor account serve (2026-09-28)? The balance each vendor
    # reported, and the refusals the Router saw. VIEWER on the argument the two
    # rows above make, and more so: an empty account stops AI for every
    # customer, so every operator must be able to see that it is empty. No
    # secret, and no customer's data — BYOK accounts are not in it.
    ("GET", "/providers/health"): _R(VIEWER, TOTAL),
    ("POST", "/registry/seats/overview"): _R(VIEWER, CUSTOMER),
    # The audit trail (CP-12f). VIEWER on purpose, and it is the same
    # argument `GET /operators` makes: a record of who did what to our
    # customers is worth nothing if seeing it needs a privilege. It
    # discloses no secret — `control_audit.detail` records key and
    # discount PREFIXES only, never a token, and a test pins that.
    ("GET", "/activity"): _R(VIEWER, CUSTOMER),
    ("GET", "/activity/actions"): _R(VIEWER, LIST),
    # Task 711: the sign-ins that found no customer. VIEWER, because the person
    # who answers "I cannot sign in" needs it. An address, a box and two times.
    # ⚠️ It names no customer, so it is global: a person with assigned customers gets 403.
    ("GET", "/signins/unrouted"): _R(VIEWER, GLOBAL),
    ("GET", "/activity/last"): _R(VIEWER, LIST),
    # Cross-org AI usage (WS-31). VIEWER, for the same reason the audit trail
    # is: what our customers spend on AI is a thing the team should see
    # without asking, and a number nobody may read is a number nobody
    # notices going wrong. It discloses no secret - totals and credit
    # balances only, never a prompt, a response or a key.
    ("GET", "/admin/usage/orgs"): _R(VIEWER, LIST),
    ("GET", "/admin/usage/daily"): _R(VIEWER, CUSTOMER),
    # Usage slice 2: one customer's spend by app, agent and person, with our
    # cost. VIEWER, like its two siblings, which already show cost per org.
    # 🔴 Missing from the first version, and the matrix fails CLOSED, so every
    # signed-in operator got 403 and only break-glass could open it. The
    # route tests used the shared token, which bypasses this table, so they
    # passed. `test_operator_matrix_coverage.py` now fails on any Operator
    # route without a row here.
    ("GET", "/admin/usage/breakdown"): _R(VIEWER, CUSTOMER),
    # Task 156: the tier and the vendor model of each call. It names no person.
    ("GET", "/admin/usage/calls"): _R(VIEWER, CUSTOMER),
    # USG-1: how many people of one customer used AI, in counts only. VIEWER,
    # because the breakdown above already shows the same rows by address.
    ("GET", "/admin/usage/people"): _R(VIEWER, CUSTOMER),
    # USG-3: active people, modules and acts of one customer, in counts only. The
    # doors of the box beside it have no row, so each staff person gets 403.
    ("GET", "/admin/usage/active"): _R(VIEWER, CUSTOMER),
    # USG-6: failed answers, errors, votes, input and records of one customer, in totals.
    ("GET", "/admin/usage/health"): _R(VIEWER, CUSTOMER),
    # USG-1: only if the Usage reads are on. It names no customer, so it is OPEN.
    ("GET", "/admin/usage/status"): _R(VIEWER, OPEN),
    # The own scope and the own customers of the caller, or one customer: in the
    # scope or 404 (OPC-ID-9b). The console asks it before it asks the tenant.
    ("GET", "/orgs/scope"): _R(VIEWER, CUSTOMER),
    # CP-APP: one organization's apps (Aroh), their seats and their AI use.
    ("GET", "/orgs/apps"): _R(VIEWER, CUSTOMER),
    ("GET", "/apps/connection"): _R(VIEWER, GLOBAL),

    # ── Day-to-day writes. An editor runs the business ──────────────────────
    ("POST", "/orgs/provision"): _R(EDITOR, GLOBAL),
    ("POST", "/billing/subscriptions/activate"): _R(EDITOR, CUSTOMER),
    ("POST", "/billing/seats"): _R(EDITOR, CUSTOMER),
    ("POST", "/billing/seats/release"): _R(EDITOR, CUSTOMER),
    # Set the seat COUNT (2026-09-26). No payment stands behind it and it
    # moves MRR, so it takes the gate access changes and keys take.
    ("POST", "/billing/seats/count"): _R(ADMIN, CUSTOMER, elevated=True),
    # CP-APP: turn an app on and set its seats. The seat count's gate, because
    # it is a seat count with a switch beside it.
    ("POST", "/orgs/apps"): _R(ADMIN, CUSTOMER, elevated=True),
    # CP-APP "Connect Aroh" (owner request, 2026-10-30). Each one mints, stores
    # or revokes a REAL credential: the hub token or the box key.
    ("POST", "/apps/connection/settings"): _R(ADMIN, GLOBAL, elevated=True),
    ("POST", "/apps/connection/connect"): _R(ADMIN, GLOBAL, elevated=True),
    ("POST", "/apps/connection/disconnect"): _R(ADMIN, GLOBAL, elevated=True),
    ("POST", "/registry/seats"): _R(EDITOR, CUSTOMER),
    # PLN-3: it moves one member to another tier, inside the seats the org holds.
    ("POST", "/registry/seats/tier"): _R(EDITOR, CUSTOMER),
    ("POST", "/registry/seats/tier/cancel"): _R(EDITOR, CUSTOMER),
    # The dual-arm resolve door. It mints identities and consumes Core
    # seats like the seat doors above, so the same rank. It had NO row
    # until 2026-08-30 — check_route fails CLOSED, so every signed-in
    # operator got 403 and only the break-glass token worked, the exact
    # state CP-12 exists to end. The fence missed it because ResolveCaller
    # was absent from its _GATES tuple; both are fixed together.
    ("POST", "/registry/resolve"): _R(EDITOR, CUSTOMER),
    # The inbound-bootstrap READ (CP-2i). It is deployment-key only — the
    # handler 400s an operator, because the door answers "which customers am I
    # serving" and an operator credential names no deployment. It still needs a
    # row: `check_route` fails CLOSED, so without one a signed-in operator gets
    # a mystery 403 instead of the sentence that explains the refusal, which is
    # the exact failure `/registry/resolve` above spent a month in.
    #
    # VIEWER, not EDITOR: it writes nothing, mints nothing and consumes no
    # seat. It is a read of the caller's own roster.
    ("POST", "/registry/orgs"): _R(VIEWER, GLOBAL),
    # The vendor alert READ of a box (AO-2). Deployment-key only: the handler
    # 400s an operator, who reads GET /providers/health. It needs a row for the
    # reason the row above gives. VIEWER: it writes nothing.
    ("POST", "/registry/providers/health"): _R(VIEWER, GLOBAL),
    ("POST", "/registry/seats/release"): _R(EDITOR, CUSTOMER),
    ("POST", "/registry/members"): _R(EDITOR, CUSTOMER),
    # The member-REMOVE door (owner request, 2026-10-15). EDITOR, the rank of
    # `/billing/seats/release`: it releases seats and grows nothing. Without
    # this row `check_route` fails CLOSED, so a signed-in operator would remove
    # the person on the tenant plane and then meet a Console 403. The operator
    # BFF checks EDITOR for remove and ADMIN with a window for purge first.
    ("POST", "/registry/members/remove"): _R(EDITOR, CUSTOMER),
    # The MAKE-OWNER door (task 6438). EDITOR with no window, the rank of the
    # other member doors. It adds one owner and demotes nobody. The operator
    # BFF checks EDITOR before it calls this door and the tenant door.
    ("POST", "/registry/members/make-owner"): _R(EDITOR, CUSTOMER),
    # The join by domain (SGN-4b). For the key of a box only: its door 403s
    # every operator. It needs a row for the reason the `/registry/orgs` row
    # gives. VIEWER opens nothing here, because no operator gets past the 403.
    # GLOBAL for the same reason: no person has a customer to be in scope of.
    ("POST", "/registry/members/domain-join"): _R(VIEWER, GLOBAL),
    # The org-RENAME door (CP-8, 2026-10-27). EDITOR, with no window: it
    # changes a label, grows nothing and moves no money. The operator BFF
    # checks EDITOR before the tenant rename, so a higher rank here would let
    # the tenant plane change and then refuse the Console half with a 403.
    ("POST", "/registry/orgs/rename"): _R(EDITOR, CUSTOMER),
    # The record of taking a public form down (task 5900). ADMIN, as the
    # suspend of a company is: nothing opens the form again. No window, because
    # one bad page harms every customer on the shared host and each minute
    # counts. The operator BFF checks ADMIN before the tenant act.
    ("POST", "/orgs/forms/takedown"): _R(ADMIN, CUSTOMER),
    # The ticket of an act at the gateway door (OPC-ID-6). EDITOR here is the
    # floor: `operator_tickets.ACTS` holds the role of each act, and the ask
    # checks it. The redeem is for a box, and its route refuses each operator.
    ("POST", "/orgs/tickets"): _R(EDITOR, CUSTOMER),
    # SELF: it finds only a ticket that the caller asked for, and it answers with
    # no word of the customer. One who lost the customer still says what came of
    # the act.
    ("POST", "/orgs/tickets/close"): _R(EDITOR, SELF),
    ("POST", "/registry/tickets/redeem"): _R(VIEWER, CUSTOMER),
    # ⚠️ Editor covers a grant AT OR BELOW the threshold only. The amount is in
    # the BODY, which a dependency cannot see, so the route body raises the bar
    # to `admin` above `credit_elevation()`. Both halves are tested.
    ("POST", "/credits/grant"): _R(EDITOR, CUSTOMER),
    # "Check now" on the provider balances. It changes nothing we sell and
    # moves no money. It spends one read-only request per vendor, which is why
    # it is not VIEWER: a viewer should not be able to drive our vendor quota.
    ("POST", "/providers/health/check"): _R(EDITOR, TOTAL),

    # ── The sharp edges. Admin, and CP-12e adds a window ────────────────────
    ("POST", "/orgs/lifecycle"): _R(ADMIN, CUSTOMER, elevated=True),
    # Puts customers on a free trial with a given balance (OPC-8). It closes a
    # paid period and gives AI away, so it ranks with the lifecycle. GLOBAL and not
    # LIST: it is an act for the whole fleet, so an assigned person never gets it.
    ("POST", "/orgs/clean-start"): _R(ADMIN, GLOBAL, elevated=True),
    ("POST", "/keys"): _R(ADMIN, CUSTOMER, elevated=True),
    ("POST", "/keys/revoke"): _R(ADMIN, CUSTOMER, elevated=True),
    ("POST", "/discounts"): _R(ADMIN, CUSTOMER, elevated=True),
    ("POST", "/orgs/purge"): _R(ADMIN, CUSTOMER, elevated=True),
    # OUR provider accounts (CP-10 slice 1). Installing one is the sharpest
    # act on this console after a purge: the key it stores is what every
    # customer's AI call is billed against, and a wrong one stops the
    # product for everybody. Admin AND a window.
    ("POST", "/providers/credentials"): _R(ADMIN, CUSTOMER, elevated=True),
    # ── The model catalog (CP-10 slice 3) ───────────────────────────────
    # Reading it is ordinary work: what we can call, what we use it for,
    # what it costs, and the two gaps between those.
    # LIST: a person with assigned customers gets the models, without the margins and
    # the failovers. Those are numbers of all customers.
    ("GET", "/catalog/models"): _R(VIEWER, LIST),
    # Declaring a capability is a FACT about a model, not a commercial
    # term. Nobody is billed against it and it is reversible, so `editor`
    # and no window. Getting it wrong fails loudly at the provider.
    ("POST", "/catalog/capabilities"): _R(EDITOR, GLOBAL),
    # Removing one is the same act undone, at the same severity. It destroys
    # no audit trail, the route refuses while a tier still serves from the
    # model, and the vendor feed puts it back in one click. `editor`, no
    # window — for the same reason the declare above takes neither.
    ("DELETE", "/catalog/capabilities"): _R(EDITOR, GLOBAL),
    # ⚠️ Re-pointing a tier decides what EVERY customer call runs on. A
    # wrong model here does not fail loudly — it answers, plausibly, at
    # the wrong price. Same severity as installing a provider key above.
    # ⚠️ EDITOR, and NO elevation — unlike every other catalog write. A
    # profile changes neither what runs nor what we charge: it records what a
    # model IS, so an operator can choose one. Gating a description edit behind
    # elevation teaches people to reach for the break-glass token for routine
    # work, which is the opposite of what this matrix is for.
    ("POST", "/catalog/profiles"): _R(EDITOR, GLOBAL),
    # The vendor feed (014) is the same severity as a profile: reference
    # data, nothing billing reads, and a bad sync is one more sync away
    # from fixed. EDITOR, no window — gating "fetch the current prices"
    # behind elevation would teach people the break-glass token.
    ("POST", "/catalog/feed/sync"): _R(EDITOR, GLOBAL),
    ("POST", "/catalog/bindings"): _R(ADMIN, GLOBAL, elevated=True),
    # H-178 — taking a job OFF the air. The SAME bar as binding it, because
    # the blast radius is the same size in the other direction: a wrong bind
    # answers at the wrong price, and a wrong unbind stops answering at all.
    ("DELETE", "/catalog/bindings"): _R(ADMIN, GLOBAL, elevated=True),
    # "Try a decision" (CP-13b, §6A.14). It spends OUR platform key on a real
    # vendor call, so ADMIN. It changes nothing a customer runs on or pays,
    # so NO window: an operator proves a binding right after saving it, and
    # a second window for the proof would teach the break-glass token.
    ("POST", "/catalog/decide/try"): _R(ADMIN, GLOBAL),
    # VOX-4 (task 2264): the two voice tries spend OUR platform key on a real
    # vendor call, so ADMIN with no window, exactly as the decide try.
    ("POST", "/catalog/transcribe/try"): _R(ADMIN, GLOBAL),
    ("POST", "/catalog/vision/try"): _R(ADMIN, GLOBAL),
    # MS-1 (task 2481, §6A.18). The registry and the health list are reads
    # of what we sell and why a job cannot work. No secret: `connected` and
    # the key LABEL only. VIEWER, as `GET /catalog/models`. The registry is OPEN:
    # it reads the keys of the PLATFORM only, and never a key of a customer.
    ("GET", "/catalog/providers"): _R(VIEWER, OPEN),
    ("GET", "/catalog/health"): _R(VIEWER, TOTAL),
    # A fix declares a model and writes a tier chain, so it is a bind. The
    # bind's gate: admin AND a window ("Fix all" needs elevation, owner call
    # 5 of §6A.18).
    ("POST", "/catalog/health/fix"): _R(ADMIN, GLOBAL, elevated=True),
    # MS-2 (task 2482, §6A.18). Connect checks a key live and STORES it, so
    # it takes the gate of `POST /providers/credentials`. Adopt declares,
    # spends a Try on our platform key, and writes tier chains, so it takes
    # the bind's gate. Undo writes a chain, and the H6 fix moves or revokes
    # a platform key. Each one is admin AND a window.
    ("POST", "/catalog/providers/{provider_id}/connect"): _R(ADMIN, CUSTOMER, elevated=True),
    ("POST", "/catalog/providers/{provider_id}/adopt"): _R(ADMIN, GLOBAL, elevated=True),
    ("POST", "/catalog/adopt/undo"): _R(ADMIN, GLOBAL, elevated=True),
    ("POST", "/catalog/health/fix-key"): _R(ADMIN, GLOBAL, elevated=True),
    # ⚠️ This is what customers are BILLED. Admin and a window, and the
    # number itself stays the owner's commercial act (H-42, §8).
    # The model-keyed route is RETIRED (D67) and answers 410 — the row stays
    # so the refusal is authenticated, not an anonymous probe's oracle.
    ("POST", "/catalog/rates"): _R(ADMIN, GLOBAL, elevated=True),
    ("POST", "/catalog/tier-rates"): _R(ADMIN, GLOBAL, elevated=True),
    # The margin is a commercial number like the price beside it, so it
    # takes the same gate. CI caught the ABSENCE of a row like this once
    # and it read as a mystery 403.
    ("POST", "/catalog/tier-margins"): _R(ADMIN, GLOBAL, elevated=True),
    # The credit's own rupee price (017) — the same commercial sharpness.
    ("POST", "/catalog/credit-price"): _R(ADMIN, GLOBAL, elevated=True),
    ("POST", "/providers/credentials/revoke"): _R(ADMIN, CUSTOMER, elevated=True),
    # Operator administration — admin only (D64.3), and NOT `elevated`.
    # Adding a colleague is ordinary work an admin does often, and a
    # window on it would train people to keep one open. The four guards
    # in `operators.py` are what make it safe, not a time box.
    # ⚠️ The three writes stay at ADMIN, also for `super_admin` (D277). Who may
    # write depends on the flag and on the staff list, and `_staff_writer` in
    # `main.py` decides that inside the transaction.
    # LIST with no filter: a row of our staff is no row of a customer.
    ("GET", "/operators"): _R(VIEWER, LIST),
    # Signing MYSELF out is not a privilege (CP-12f2). ⚠️ There is no row
    # for `POST /operators/session`, and there must not be: that route is
    # the front door and carries no `Operator` dependency, so it never
    # reaches this matrix. `test_operator_signin.py` names the ungated
    # routes out loud so a THIRD one cannot appear unnoticed.
    ("DELETE", "/operators/session"): _R(VIEWER, SELF),
    ("GET", "/operators/session"): _R(VIEWER, SELF),
    ("POST", "/operators"): _R(ADMIN, GLOBAL),
    # ⚠️ Opening a window is ADMIN and NOT itself `elevated` — a rule that
    # demanded a window to open a window could never be satisfied.
    ("POST", "/operators/elevate"): _R(ADMIN, SELF),
    # Reading and closing MY OWN window is not a privilege. A `viewer`
    # who somehow held one must be able to see and drop it.
    ("GET", "/operators/elevate"): _R(VIEWER, SELF),
    ("DELETE", "/operators/elevate"): _R(VIEWER, SELF),
    # OPC-PK-2a-ii, dark behind `OPERATOR_PASSKEY_SIGNIN`. Each person has the own
    # passkeys, and a reset is a staff write on another person.
    ("GET", "/operators/me/passkeys"): _R(VIEWER, SELF),
    ("DELETE", "/operators/me/passkeys/{passkey_id}"): _R(VIEWER, SELF),
    ("POST", "/operators/{operator_id}/passkeys/reset"): _R(ADMIN, GLOBAL),
    # OPC-ID-9b. ADMIN for the reason above. `patch_operator_scope` then lets only
    # a super admin in, and `patch_operator_named_usage` never the shared key.
    ("PATCH", "/operators/{operator_id}/scope"): _R(ADMIN, GLOBAL),
    ("PATCH", "/operators/{operator_id}/named-usage"): _R(ADMIN, GLOBAL),
    ("PATCH", "/operators/{operator_id}"): _R(ADMIN, GLOBAL),
    ("DELETE", "/operators/{operator_id}"): _R(ADMIN, GLOBAL),
}


def rank(role: str | None) -> int:
    """Where *role* sits. An unknown role ranks BELOW viewer, never above.

    ⚠️ Returning ``-1`` rather than raising is deliberate. A role this module
    does not recognise must be refused everywhere, and a comparison is harder
    to get wrong at a call site than an exception somebody may catch.
    """
    return _RANK.get(role or "", -1)


def rule_for(method: str, path: str) -> RouteRule | None:
    """What this route demands, or ``None`` when the matrix does not name it."""
    return MATRIX.get((method.upper(), path))


def scope_class(method: str, path: str) -> str:
    """The scope class of a route. A route with no row is ``global``, the closed one."""
    rule = rule_for(method, path)
    return rule.scope if rule else GLOBAL


def credit_elevation(env: dict[str, str] | None = None) -> Decimal:
    """Above this many CREDITS, a grant needs an admin rather than an editor."""
    source = os.environ if env is None else env
    raw = (source.get("OPERATOR_CREDIT_ELEVATION") or "").strip()
    if not raw:
        return Decimal(DEFAULT_CREDIT_ELEVATION)
    try:
        value = Decimal(raw)
    except (ArithmeticError, ValueError):
        _log.warning("operator.bad_threshold")
        return Decimal(DEFAULT_CREDIT_ELEVATION)
    # A zero or negative ceiling would send every grant to an admin, which
    # LOOKS safe and in practice trains everybody to run as admin.
    return value if value > 0 else Decimal(DEFAULT_CREDIT_ELEVATION)


def check_route(role: str | None, method: str, path: str) -> RouteRule:
    """Raise :class:`RoleForbidden` unless *role* may reach this route.

    Returns the rule so a caller can read ``elevated`` without a second lookup.
    """
    rule = rule_for(method, path)
    if rule is None:
        # FAIL CLOSED. Reaching here means an operator-gated route exists that
        # nobody has classified, and guessing on its behalf is how a purge-
        # shaped route ends up open to a viewer.
        _log.warning(
            "operator.role_refused",
            extra={"role_why": "unmapped", "role_route": f"{method} {path}"},
        )
        raise RoleForbidden("forbidden")

    if rank(role) < rank(rule.min_role):
        _log.warning(
            "operator.role_refused",
            extra={
                "role_why": "rank",
                "role_route": f"{method} {path}",
                "role_held": role or "<none>",
            },
        )
        raise RoleForbidden("forbidden")

    return rule


def check_credit_amount(role: str | None, credits: Decimal,
                        env: dict[str, str] | None = None) -> None:
    """Raise when a grant is larger than an editor may make on their own.

    ⚠️ Only a POSITIVE grant is measured. A negative delta is a correction,
    and holding corrections to the admin bar would push people to fix a
    mistake by granting MORE rather than by reversing it.
    """
    if credits > credit_elevation(env) and rank(role) < rank(ADMIN):
        _log.warning(
            "operator.role_refused",
            extra={"role_why": "credit_amount", "role_held": role or "<none>"},
        )
        raise RoleForbidden("forbidden")
