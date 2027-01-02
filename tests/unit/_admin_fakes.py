"""In-memory doubles for the ``gateway.routes.admin`` package.

Extracted from ``test_signin_requests.py`` when a second file
(``test_admin_member_offboarding.py``) needed the same ``app_user`` /
``user_role`` / ``access_request`` world. There is one org-admin fake, not one
per test file: two copies of a DB mirror drift, and the copy that drifts is the
one that stops failing.

Not named ``test_*``, so pytest imports it without collecting it.

Same convention as ``test_admin_groups.py``: the route functions are called
directly with the DB seam monkeypatched onto the SUT submodule, so nothing here
touches Postgres.
"""

from __future__ import annotations

import re
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any, ClassVar

from gateway.studio.skills_store import SHARED_WITH_ORG

from tests.unit._sql_match import hits

ORG = "00000000-0000-0000-0000-00000000000a"

#: A SECOND tenant. Every fixture in the existing files seeds only :data:`ORG`,
#: which is exactly why they could not have caught S1-1: a one-organization
#: world cannot tell a route that resolves the caller's tenant from one that
#: resolves a hard-coded slug — both answer `ORG`. ``test_admin_tenancy.py``
#: seeds both.
ORG_B = "00000000-0000-0000-0000-00000000000b"

# ── Person-scoped counts and deletes (members.purge_member) ─────────────────
#
# The purge addresses twenty-odd tables with two statements each, built from
# one `where` clause. Rather than a branch per table — twenty mirrors, twenty
# chances to drift — the branch below reads the **real statement text** to
# decide which seeded rows it addresses: which column the clause names, which
# parameter it binds it to, and whether it filters on `visibility`. A route
# that starts scoping to the wrong column, or drops the `visibility` filter,
# changes what these return. That is a weaker mirror than a hand-written copy,
# on purpose.

#: ``SELECT count(*) FROM <table> WHERE`` / ``DELETE FROM <table> WHERE``, and
#: nothing with a join or an alias (``FROM user_role ur JOIN …`` must fall
#: through to `owner_count`'s own branch).
_PERSON_STMT = re.compile(r"^(SELECT count\(\*\) FROM|DELETE FROM) (\w+) WHERE ")
#: ``lower(<col>) = :email`` / ``lower(<col>) = :actor``
_PERSON_ADDR = re.compile(r"lower\((\w+)\) = :(email|actor)")
#: The same comparison **without** ``lower()``. Modelled deliberately rather
#: than left unrecognised: an unparsed clause used to fall through to "every
#: seeded row matches", which made dropping ``lower()`` — the mutation that
#: leaves a departed colleague's credentials behind — look like a pass.
_PERSON_ADDR_CS = re.compile(r"(?<!lower\()\b(\w+) = :(email|actor)")
#: ``<col> = CAST(:uid AS uuid)``
_PERSON_UID = re.compile(r"(\w+) = CAST\(:uid AS uuid\)")
#: ``visibility = 'private'`` / ``visibility <> 'private'``, and the same split
#: on ``scope_kind`` (``package_install``, WS-PKG PKG-4). The column comes from
#: the statement, so a clause that drops the split changes the answer.
_PERSON_VIS = re.compile(r"\b(visibility|scope_kind) (=|<>) 'private'")
#: ``<col> IS NULL`` / ``<col> IS NOT NULL`` — how the GTD store's LOCAL half
#: is told from its SYNCED half (`account_id`). Read from the statement like
#: everything else here, so a clause that drops the filter changes the answer.
_PERSON_NULL = re.compile(r"(\w+) IS (NOT )?NULL")
#: ``shared`` / ``NOT shared`` first in a clause: how a private saved view of
#: Studio is told from a shared one (WS-STU AF-10a, ``studio_saved_views``).
#: A row with no ``shared`` key is private.
_PERSON_SHARED = re.compile(r"\bWHERE (NOT )?shared AND ")
#: ``[NOT] <the share term>``: how a Studio skill that the org shares is told
#: from each other skill of the member (WS-STU J2d,
#: ``skills_store.SHARED_WITH_ORG``). The regex is built from the term itself,
#: so a new term no longer matches, and the purge tests fail. A row with no
#: ``visibility`` key is private, and one with no ``shared_version`` is not
#: shared.
_PERSON_SKILL_SHARED = re.compile(r"(NOT )?" + re.escape(SHARED_WITH_ORG))
#: ``[NOT] EXISTS (SELECT 1 FROM <t> AS <a> WHERE <tests>)``: does a row of
#: ``<t>`` pass each test against this row? ``members._OTHERS_SEE_THE_APP``
#: (WS-PKG PKG-4 and PKG-5b, ``package_host/sharing.py``) asks it of
#: ``app_grants``. :meth:`_FakeDB._others_test` reads each test from the
#: statement, so a clause that drops a test changes the answer. A test that
#: the fake cannot read is an error. ``EXISTS(`` with no space or with more
#: space is the same SQL, so the pattern and :data:`_ANY_EXISTS` take any
#: spacing.
_PERSON_OTHERS = re.compile(
    r"(NOT\s+)?\bEXISTS\s*\(SELECT 1 FROM (\w+) AS (\w+) WHERE ((?:[^()]|\([^()]*\))*)\)")
#: Each ``EXISTS (`` of a statement, at any spacing. When this count and the
#: count of :data:`_PERSON_OTHERS` differ, the fake cannot read a subquery,
#: and that is an error, never a pass.
_ANY_EXISTS = re.compile(r"\bEXISTS\s*\(", re.I)


class _Scalars:
    """``.scalars()`` yields the first column, the way SQLAlchemy does."""

    def __init__(self, rows: list[dict[str, Any]]):
        self._rows = rows

    def all(self) -> list[Any]:
        return [next(iter(r.values())) for r in self._rows]


class _PlanRows:
    """``fetchall`` with attribute access, the way ``teardown.py`` reads the
    teardown plans (EM-G11f1b)."""

    def __init__(self, rows: list[dict[str, Any]]):
        self._rows = rows

    def fetchall(self) -> list[Any]:
        return [SimpleNamespace(**r) for r in self._rows]


class _Rows:
    """Result shim covering the access patterns the admin routes use."""

    def __init__(self, rows: list[dict[str, Any]], rowcount: int = 0):
        self._rows = rows
        self.rowcount = rowcount

    def mappings(self) -> _Rows:
        return self

    def first(self) -> dict[str, Any] | None:
        return self._rows[0] if self._rows else None

    def all(self) -> list[dict[str, Any]]:
        return self._rows

    def fetchall(self) -> list[Any]:
        return [tuple(r.values()) for r in self._rows]

    def fetchone(self) -> Any:
        """Attribute access, the way ``resolve_organization_id`` reads it.

        ``projects.core.resolve_organization_id`` — the ONE tenant lookup this
        package now shares — does ``getattr(row, "organization_id", None)``,
        not ``row["organization_id"]``. A shim that only spoke mappings would
        make it return ``None`` for every caller, i.e. make the whole admin
        surface 403 in tests while passing in production.
        """
        if not self._rows:
            return None
        return SimpleNamespace(**self._rows[0])

    def scalars(self) -> _Scalars:
        return _Scalars(self._rows)

    def scalar(self) -> Any:
        if not self._rows:
            return None
        return next(iter(self._rows[0].values()))


class _TupleRows:
    """A result whose first row is a tuple, the way ``package_host/store``
    reads the bound org and the isolation level (``bound[0], bound[1]``)."""

    def __init__(self, row: tuple[Any, ...]) -> None:
        self._row = row

    def first(self) -> tuple[Any, ...]:
        return self._row


class _FakeDB:
    """In-memory ``app_user`` / ``org_role`` / ``user_role`` / ``access_request``.

    SQL is matched on normalised substrings — the exact strings the routes
    render — so a query-shape change fails loudly here rather than silently in
    production.

    ⚠️ **This is a MIRROR, not Postgres, and a mirror can only agree with
    itself.** The ``INSERT INTO app_user`` branch below re-implements the
    ``ON CONFLICT DO UPDATE`` arms in Python, the ``joined_at`` ``CASE`` in the
    status ``UPDATE`` likewise, and ``ORDER BY`` is ignored entirely. So every
    claim that lives *inside* a SQL statement — which statuses provisioning
    rewrites, what order the queue is served in — is asserted **structurally
    against the statement string** instead, in the "the SQL itself" section of
    ``test_signin_requests.py``. A behavioural case here proves the route calls
    the right statement with the right parameters; it cannot prove the
    statement says what we think.

    That gap is not hypothetical: widening the guard at
    ``_common._PROVISION_MEMBER_SQL`` to ``app_user.status <> 'active'``
    (which lets approve reinstate an off-boarded member on the weaker
    ``admin:members:invite``) left every behavioural case green, because the
    mirror below kept the old rule. Keep the two in step — and when they
    disagree, the structural assertion is the one that is right.

    A guard written in **Python inside a route** — ``assert_not_self_lockout``,
    ``assert_owner_survives`` — is the opposite case: the SUT runs for real and
    the fake only has to record what was written, so a behavioural assertion
    here is a genuine check on it. The discriminator to keep in mind there is
    that both of those raise **409**, so a test must assert the detail text or
    what was and was not written, never the bare status code.

    The person-scoped branch at the bottom (``members.purge_member``) is the
    least mirror-like part of this class: it reads the **statement text** to
    decide which seeded rows a clause addresses, rather than restating the
    predicate in Python. It still cannot prove *which tables* the purge names
    or that it never names ``app_audit`` — those live in the route's constants
    and are pinned structurally in
    ``tests/unit/test_admin_member_purge.py``.

    ⚠️ **This fake models NO foreign keys and therefore NO ``ON DELETE
    CASCADE``.** Deleting a seeded ``task_accounts`` row here leaves the
    seeded ``gtd_items`` rows exactly where they were; Postgres would take the
    SYNCED half with it. That is not an oversight to be fixed by a hand-written
    cascade map — a hand-written map is another mirror, and this class already
    documents what mirrors are worth. It is the reason a whole class of defect
    is **invisible to every behavioural case in this file**: a KEEP clause can
    count rows that the delete side cascades away and report them as survivors,
    and the fake will agree, because it kept them. That claim is cross-table
    and is fenced structurally instead —
    ``test_admin_member_purge.py::test_no_keep_clause_survives_a_cascade_on_the_delete_side``
    re-derives the cascade graph from ``infra/postgres/`` and checks the
    clauses against it. It shipped once without that fence and reported 847
    destroyed tasks as kept.
    """

    ROLE_RANKS: ClassVar[dict[str, int]] = {
        "owner": 0,
        "admin": 10,
        "manager": 20,
        "member": 30,
    }

    #: Only what invariant 4's third door needs to decide: does this role still
    #: let its holder undo what they just did? `owner` holds `*`, so it is
    #: matched through `permission_matches`, not by string equality — an
    #: allowlist of slugs would have refused a custom role that legitimately
    #: carries the permission. `manager` deliberately holds only
    #: `admin:members:read` (see D14: it can see the roster, not change it).
    ROLE_PERMISSIONS: ClassVar[dict[str, tuple[str, ...]]] = {
        "owner": ("*",),
        "admin": ("admin:members:read", "admin:members:manage"),
        "manager": ("admin:members:read",),
        "member": (),
    }

    def __init__(self) -> None:
        self.users: dict[str, dict[str, Any]] = {}  # id → row
        self.user_roles: dict[str, list[str]] = {}  # uid → [slug]
        self.requests: dict[str, dict[str, Any]] = {}  # lower(email) → row
        #: Everything else a person owns — one list per table name, rows as
        #: plain dicts carrying whatever columns the purge's clauses name.
        #: `user_role`, `app_user` and `access_request` are NOT here: they are
        #: modelled above and the purge branch reads and writes those, so a
        #: test sees one world rather than two.
        self.rows: dict[str, list[dict[str, Any]]] = {}
        #: EM-G11f1b. Each ``email_mailbox_purges`` row a purge wrote, as the
        #: address it was keyed by, in the order of the statements.
        self.purge_rows: list[str] = []
        #: ``organization`` — id → row. Seeded with the single tenant the
        #: pre-retrofit files assume; ``test_admin_tenancy.py`` adds a second.
        self.organizations: dict[str, dict[str, Any]] = {
            ORG: {"id": ORG, "slug": "default", "display_name": "Default Org"},
        }
        #: ``org_group`` — id → row, each carrying its own ``organization_id``.
        #: Group slugs are UNIQUE **per organization**, so `engineering` is a
        #: legal slug in every tenant at once and matching on the bare slug
        #: spans them (leak audit S2-5).
        self.groups: dict[str, dict[str, Any]] = {}
        #: ``org_group_member`` — (group_id, user_id) → row.
        self.group_members: dict[tuple[str, str], dict[str, Any]] = {}
        #: FO-43b: the org that the caller's row bound, as the request binds
        #: it. The channel case of the group gates reads in it.
        self.bound_org: str | None = None
        #: FO-43b: ``(org, group:<slug>)`` to the titles of the active team
        #: channels whose policy binds it. Empty unless a test seeds one.
        self.channel_bindings: dict[tuple[str | None, str], list[str]] = {}
        #: Each row lock of the channel case, as its SQL text.
        self.group_locks: list[str] = []
        #: ``user_permission_override`` — (user_id, permission) → row.
        self.overrides: dict[tuple[str, str], dict[str, Any]] = {}
        #: Does the deployment have an ``organization`` row at all? Only
        #: ``get_org_id``'s failure path asks, and only to tell an operator
        #: whose migration never ran (503) apart from a caller whose account is
        #: not attached (403). Set ``False`` to model the unprovisioned box.
        self.provisioned = True
        self.committed = 0
        self.invalidated: list[str] = []
        #: D63 / H-49 — seal and unseal calls, in order, as
        #: ``{"email": …, "action": "seal" | "unseal"}``. Ordered, because the
        #: claim worth asserting is that off-boarding reaches the seal INSIDE
        #: the status transaction, and a set cannot show sequence.
        self.sealed: list[dict[str, str]] = []
        #: D63 / H-49 slice 2 — what `seal_counts` answers, and who was asked
        #: about. The numbers are a knob because the DIALOG's arms are what the
        #: unit suite can test; the counts themselves belong to the live file.
        self.seal_preview: dict[str, int] = {
            "projects": 3, "tasks": 14, "handed_over": 3, "sealed": 11,
        }
        self.seal_previews: list[str] = []
        #: WS-53 CRM-Q33: each statement of the CRM half of a purge, in order.
        self.crm_purge: list[str] = []
        self.kb_purge: list[str] = []
        #: WS-61 KC-1a: the reads of the connection registry by the purge.
        self.registry_reads: list[str] = []
        #: The statements on email_scheduled_sends (H-375), in order.
        self.send_later: list[str] = []
        #: WS-63 PZ-9: the statements that forget a removed member's
        #: assistant profile, in order, with the address each one names.
        self.profile_clears: list[tuple[str, str]] = []
        #: TC-2a: the purge takes the member off each import of a team chat.
        self.importer_clears: list[tuple[str, str]] = []
        #: WS-63 PZ-33a: the clears of the chat summaries by a purge, with
        #: the address each one names.
        self.summary_clears: list[tuple[str, str]] = []
        #: WS-STU B6b: the reads of the installs that run as the leaver, with
        #: the address each one names.
        self.run_as_reads: list[tuple[str, str]] = []
        #: STU-B6c-1: the keys of the org lock of ``package_install`` that a
        #: purge took, in order.
        self.install_locks: list[str] = []
        #: Audit calls, in order, as ``(action, target)``. Ordered because the
        #: purge must record BEFORE it commits, and a set cannot show that.
        self.audit: list[tuple[str, str]] = []
        #: The same calls with their keyword payload, for the writes whose
        #: audit entry has to carry more than "it happened" — a purge that
        #: records no counts leaves nothing to reconcile against.
        self.audit_payloads: list[dict[str, Any]] = []
        #: ``people`` — lower(email) → row. The DIRECTORY, which is a
        #: different store from ``app_user`` above (``people_center_app.md``
        #: §2) and is now written by `provision_member`, so a test that
        #: invites somebody can assert they became findable.
        self.directory: dict[str, dict[str, Any]] = {}
        self.statements: list[str] = []
        #: ``len(self.audit)`` at each ``commit()`` — how a test proves the
        #: audit entry was written first rather than merely written.
        self.audit_at_commit: list[int] = []

    # helpers -----------------------------------------------------------
    def seed_rows(self, table: str, *rows: dict[str, Any]) -> None:
        """Seed person-scoped rows for a table the purge addresses."""
        self.rows.setdefault(table, []).extend(rows)

    def _person_rows(self, s: str, table: str, p: dict) -> list[dict[str, Any]]:
        """The rows in `table` that THIS statement addresses.

        Decided from the statement text: which column the clause names, which
        parameter it is compared against, and the optional `visibility`
        filter. Nothing here restates the route's predicate in Python, so a
        clause that changes column or drops a filter changes the answer.
        """
        if table == "user_role":
            return [
                {"user_id": p.get("uid"), "slug": slug}
                for slug in self.user_roles.get(p.get("uid", ""), [])
            ]
        if table == "app_user":
            row = self.users.get(p.get("uid", ""))
            return [row] if row else []
        if table == "access_request":
            want = str(p.get("email", "")).lower()
            return [r for r in self.requests.values() if r["email"].lower() == want]

        found = list(self.rows.get(table, []))
        scoped = False
        addr = _PERSON_ADDR.search(s)
        if addr:
            scoped = True
            col, key = addr.group(1), addr.group(2)
            want = str(p[key]).lower()
            found = [r for r in found if str(r.get(col, "")).lower() == want]
        else:
            # No `lower()`. Postgres would compare byte-for-byte, and so does
            # this — modelling it is what makes "drop the lower()" a failing
            # test rather than a clause the fake shrugs at.
            raw = _PERSON_ADDR_CS.search(s)
            if raw:
                scoped = True
                col, key = raw.group(1), raw.group(2)
                want = str(p[key])
                found = [r for r in found if str(r.get(col, "")) == want]
        uid = _PERSON_UID.search(s)
        if uid:
            scoped = True
            col = uid.group(1)
            found = [r for r in found if str(r.get(col, "")) == p["uid"]]
        if not scoped:
            # A clause this fake cannot read must never mean "every row".
            # Matching everything is exactly what a person-scoped DELETE must
            # not do, so an unreadable predicate is an error, not a pass.
            raise AssertionError(f"unscoped person clause in fake: {s}")
        share = _PERSON_SKILL_SHARED.search(s)
        if share:
            wants_shared = not share.group(1)
            found = [r for r in found
                     if (r.get("visibility") == "org"
                         and r.get("shared_version") is not None) is wants_shared]
            # The term holds an IS NOT NULL. The NULL scan below must not read
            # it again, because a NOT before the term turns its sense.
            s = _PERSON_SKILL_SHARED.sub("", s)
        vis = _PERSON_VIS.search(s)
        if vis:
            vis_col, wants_private = vis.group(1), vis.group(2) == "="
            found = [
                r for r in found if (r.get(vis_col, "private") == "private") is wants_private
            ]
        flag = _PERSON_SHARED.search(s)
        if flag:
            wants_shared = not flag.group(1)
            found = [r for r in found if bool(r.get("shared", False)) is wants_shared]
        for nul in _PERSON_NULL.finditer(s):
            col, negated = nul.group(1), bool(nul.group(2))
            found = [r for r in found if (r.get(col) is not None) is negated]
        others = list(_PERSON_OTHERS.finditer(s))
        if len(_ANY_EXISTS.findall(s)) != len(others):
            raise AssertionError(f"unreadable EXISTS clause in fake: {s}")
        for ex in others:
            negated, inner = bool(ex.group(1)), self.rows.get(ex.group(2), [])
            passes = self._others_test(ex.group(3), table, ex.group(4), p)
            found = [r for r in found if any(passes(g, r) for g in inner) is not negated]
        return found

    @staticmethod
    def _others_test(alias: str, table: str, body: str,
                     params: dict[str, Any] | None = None) -> Any:
        """One test of a row ``g`` of the subquery against a row ``r`` of
        *table*, read from the conjuncts of *body*. Postgres compares text
        byte for byte, and so does this. A conjunct that this cannot read is
        an error, never a pass."""
        a, o = re.escape(alias), re.escape(table)
        tests: list[Any] = []
        for part in body.split(" AND "):
            if m := re.fullmatch(rf"{a}\.(\w+) = {o}\.(\w+)", part):
                tests.append(lambda g, r, k=m[1], c=m[2]: g.get(k) == r.get(c))
            elif m := re.fullmatch(rf"strpos\({a}\.(\w+), '@'\) > 0", part):
                tests.append(lambda g, r, k=m[1]: "@" in str(g.get(k, "")))
            elif m := re.fullmatch(rf"lower\({a}\.(\w+)\) <> {o}\.(\w+)", part):
                tests.append(
                    lambda g, r, k=m[1], c=m[2]: str(g.get(k, "")).lower() != r.get(c))
            elif m := re.fullmatch(rf"lower\({a}\.(\w+)\) = {o}\.(\w+)", part):
                tests.append(
                    lambda g, r, k=m[1], c=m[2]: str(g.get(k, "")).lower() == r.get(c))
            elif (m := re.fullmatch(rf"lower\({a}\.(\w+)\) = :(\w+)", part)) and params:
                # A bound value, such as the member's address (CE-4,
                # ``calendar_attendances``). The route binds it lower-case.
                tests.append(lambda g, r, k=m[1], v=str(params[m[2]]):
                             str(g.get(k, "")).lower() == v)
            else:
                raise AssertionError(f"unreadable EXISTS test in fake: {part}")
        return lambda g, r: all(t(g, r) for t in tests)

    def _person_delete(self, table: str, matched: list[dict[str, Any]]) -> None:
        if table == "app_user":
            for row in matched:
                self.users.pop(row["id"], None)
                self.user_roles.pop(row["id"], None)
        elif table == "access_request":
            for row in matched:
                self.requests.pop(row["email"].lower(), None)
        else:
            keep = [r for r in self.rows.get(table, []) if r not in matched]
            self.rows[table] = keep

    # helpers -----------------------------------------------------------
    def seed_user(
        self,
        uid: str,
        email: str,
        *,
        status: str = "active",
        name: str = "",
        joined_at: str | None = None,
        organization_id: str | None = ORG,
    ) -> None:
        """Seed a directory row. ``organization_id`` defaults to :data:`ORG`.

        Defaulted rather than required so the single-tenant files that predate
        the retrofit read unchanged; ``None`` models the legacy row migration
        130 left unattached, which is the only row a provisioning upsert may
        adopt into a tenant.
        """
        self.users[uid] = {
            "id": uid,
            "email": email,
            "display_name": name,
            "avatar_url": "",
            "status": status,
            "legacy_role": "employee",
            "invited_by": "",
            "invited_at": None,
            "joined_at": joined_at,
            "last_login_at": None,
            "last_active_at": None,
            "created_at": None,
            "organization_id": organization_id,
        }

    def seed_organization(self, org_id: str, slug: str, name: str) -> None:
        self.organizations[org_id] = {
            "id": org_id,
            "slug": slug,
            "display_name": name,
        }

    def seed_group(
        self, gid: str, slug: str, *, organization_id: str = ORG, name: str | None = None
    ) -> None:
        self.groups[gid] = {
            "id": gid,
            "slug": slug,
            "display_name": name or slug.title(),
            "description": "",
            "organization_id": organization_id,
        }

    def seed_request(self, email: str, *, status: str = "pending", attempts: int = 1) -> None:
        self.requests[email.lower()] = {
            "id": f"r-{len(self.requests) + 1}",
            "email": email,
            "display_name": "",
            "first_seen_at": None,
            "last_seen_at": None,
            "attempt_count": attempts,
            "status": status,
            "decided_by": "",
            "decided_at": None,
        }

    def user_by_email(self, email: str) -> dict[str, Any] | None:
        return next(
            (u for u in self.users.values() if u["email"].lower() == email.lower()),
            None,
        )

    # SQLAlchemy-session surface ---------------------------------------
    async def __aenter__(self) -> _FakeDB:
        return self

    async def __aexit__(self, *exc: Any) -> None:
        return None

    async def commit(self) -> None:
        self.committed += 1
        self.audit_at_commit.append(len(self.audit))

    def begin_nested(self) -> _FakeDB:
        """A SAVEPOINT. ``provision_member`` holds its upsert in one (task
        6348). The fake has no transaction, so the savepoint does nothing."""
        return self

    async def execute(  # noqa: C901 — one branch per statement, by design
        self, sql: Any, params: dict | None = None
    ) -> _Rows:
        s = " ".join(str(sql).split())
        p = params or {}
        self.statements.append(s)

        # ── The caller's tenant (WS-29e / S1-1) ─────────────────────────────
        #
        # ⚠️ There is deliberately NO `FROM organization WHERE slug` branch any
        # more. It used to answer `ORG` unconditionally, which is what made the
        # hard-coded-slug bug invisible to every test in this suite: the fake
        # agreed that the deployment's org and the caller's org were the same
        # thing, because in a one-organization world they are.
        if "FROM app_user au" in s and "organization_id" in s:
            # `projects.core._MY_ORGANIZATION_SQL`, read for real: the ACTIVE
            # row for this address, and its tenant. An address with no row, or
            # an inactive one, resolves to nothing — which is what makes
            # `get_org_id` fail closed rather than fall back.
            row = self.user_by_email(p["email"])
            if row is None or row.get("status") != "active":
                return _Rows([])
            org = row.get("organization_id")
            # The request binds the tenant from this same row (`acb_auth`), so
            # the fake keeps it as the bound org of the session.
            self.bound_org = org
            return _Rows([{"organization_id": org}] if org else [])

        if "FROM organization LIMIT 1" in s:
            return _Rows([{"one": 1}] if self.provisioned else [])

        if "settings -> 'integration_access'" in s and "FROM organization WHERE id" in s:
            # ACC-1: the rules that the group gates read (`_common`), for the
            # org the statement names. No rule unless a test seeds one.
            row = self.organizations.get(p["org"]) or {}
            return _Rows([{"rules": row.get("integration_access")}] if row else [])

        if "FROM organization WHERE id" in s:
            # `/auth/me` naming the caller's org back to the browser. Answered
            # BY ID, which is the whole change: it used to be answered by the
            # literal slug `default` for every signed-in member of every tenant.
            row = self.organizations.get(p["id"])
            return _Rows([dict(row)] if row else [])

        if "FROM feature_catalog" in s:
            return _Rows([{"slug": "projects"}])

        if "FROM app_user u" in s and "u.organization_id = CAST(:org AS uuid)" in s:
            # `members.list_members` — the roster. The tenant predicate is read
            # from the statement, so a route that stops scoping the roster
            # shows this fake's other organization and fails.
            rows = [u for u in self.users.values() if u.get("organization_id") == p.get("org")]
            if "u.status <> 'removed'" in s:
                rows = [u for u in rows if u["status"] != "removed"]
            return _Rows(
                [
                    dict(u) | {"roles": list(self.user_roles.get(u["id"], []))}
                    for u in sorted(rows, key=lambda u: u["email"])
                ]
            )

        # FO-43b: the channel case of the group gates (`team_channels.policy`).
        # The package names the BOUND org, never an argument, so the fake
        # answers for the org that the caller's row bound above.
        if s.startswith("SELECT id::text AS id FROM org_group WHERE organization_id = CAST("
                        "NULLIF(current_setting('app.tenant_id', true)"):
            self.group_locks.append(s)
            row = next(
                (
                    g
                    for g in self.groups.values()
                    if g["slug"] == p["slug"] and g["organization_id"] == self.bound_org
                ),
                None,
            )
            return _Rows([{"id": row["id"]}] if row else [])

        if "FROM team_channel_policies p JOIN team_channels c" in s:
            titles = self.channel_bindings.get((self.bound_org, p["subject"]), [])
            return _Rows([{"title": t} for t in titles])

        if "FROM org_group" in s and "AND slug = :slug" in s:
            # `groups._get_group` — by slug WITHIN one organization.
            row = next(
                (
                    g
                    for g in self.groups.values()
                    if g["slug"] == p["slug"] and g["organization_id"] == p.get("org")
                ),
                None,
            )
            return _Rows([dict(row)] if row else [])

        if "INSERT INTO org_group_member" in s:
            key = (p["gid"], p["uid"])
            existing = self.group_members.get(key)
            if existing is None:
                self.group_members[key] = {"role": p["role"], "added_by": p["by"]}
            else:
                existing["role"] = p["role"]
            return _Rows([], rowcount=1)

        if "INSERT INTO user_permission_override" in s:
            key = (p["uid"], p["perm"])
            if key in self.overrides:  # ON CONFLICT DO NOTHING
                return _Rows([], rowcount=0)
            self.overrides[key] = {
                "effect": p.get("effect", "allow"),
                "reason": p.get("reason", ""),
                "set_by": p.get("by", ""),
            }
            return _Rows([], rowcount=1)

        if "DELETE FROM user_permission_override" in s and "effect = 'allow'" in s:
            gone = [k for k, row in self.overrides.items()
                    if k[0] == p["uid"] and row["effect"] == "allow"]
            for key in gone:
                del self.overrides[key]
            return _Rows([{"permission": perm} for _, perm in gone], rowcount=len(gone))

        if "DELETE FROM org_group_member gm USING org_group" in s:
            left = [k for k in self.group_members if k[1] == p["uid"]]
            for key in left:
                del self.group_members[key]
            return _Rows([{"slug": gid} for gid, _ in left], rowcount=len(left))

        if "MIN(r.rank)" in s:
            me = self.user_by_email(p["email"])
            # `caller_rank`'s SQL joins `org_role` on the org, so a caller's
            # rank in a tenant they do not belong to is no rank at all.
            if me is not None and me.get("organization_id") != p.get("org"):
                return _Rows([{"rank": None}])
            slugs = self.user_roles.get(me["id"], []) if me else []
            ranks = [self.ROLE_RANKS[x] for x in slugs if x in self.ROLE_RANKS]
            return _Rows([{"rank": min(ranks) if ranks else None}])

        if "UPDATE app_user SET role = :role" in s:
            # members.set_member_roles keeps the legacy coarse column truthful
            # (spec §7). Only the accept path reaches it, which is why the
            # refusal cases never needed this branch.
            self.users[p["uid"]]["legacy_role"] = p["role"]
            return _Rows([], rowcount=1)

        if "FROM org_role_permission" in s:
            # Mirror of `_common._ROLE_PERMISSIONS_SQL`, answering from
            # ROLE_PERMISSIONS. ⚠️ A mirror agrees with itself: a behavioural
            # test here cannot notice the real statement changing shape, so
            # `assert_not_self_demotion`'s SQL is *also* pinned structurally.
            out: list[dict[str, Any]] = []
            for rid in p["ids"]:
                slug = str(rid).removeprefix("role-")
                out += [{"permission": x} for x in self.ROLE_PERMISSIONS.get(slug, ())]
            return _Rows(out)

        if "FROM org_role WHERE organization_id" in s and "ANY(:slugs)" in s:
            return _Rows(
                [
                    {"id": f"role-{slug}", "slug": slug, "rank": self.ROLE_RANKS[slug]}
                    for slug in p["slugs"]
                    if slug in self.ROLE_RANKS
                ]
            )

        if "SELECT organization_id::text AS org, email FROM app_user" in s:
            # `_ADDRESS_TENANT_SQL` — the one deliberately cross-tenant read.
            want = str(p["email"]).lower()
            return _Rows(
                [
                    {"org": u.get("organization_id"), "email": u["email"]}
                    for u in self.users.values()
                    if u["email"].lower() == want
                ]
            )

        if "INSERT INTO app_user" in s:
            # ⚠️ **BYTE-EXACT**, mirroring `app_user_email_key`, which is
            # `UNIQUE (email)` and NOT `UNIQUE (lower(email))`. A fake that
            # matched case-insensitively here would agree that a lower-cased
            # invite of `Casey@Alpha.Example` conflicts — it does not, and the
            # duplicate row Postgres writes instead is a live finding this
            # class was previously unable to express.
            existing = next(
                (u for u in self.users.values() if u["email"] == p["email"]),
                None,
            )
            if existing is None:
                uid = f"u-{len(self.users) + 1}"
                self.seed_user(
                    uid,
                    p["email"],
                    status=p.get("status", "invited"),
                    name=p.get("name", ""),
                    organization_id=p.get("org"),
                )
                self.users[uid]["invited_by"] = p.get("by", "")
                if p.get("status") == "active":
                    self.users[uid]["joined_at"] = "now()"
                return _Rows([], rowcount=1)

            # ⚠️ The DO UPDATE arm's own `WHERE`, read from the STATEMENT and
            # not restated as a rule: a conflicting row belonging to another
            # tenant is not written at all. `app_user.email` is globally UNIQUE
            # (D-MT-1 (a)), so this arm is the only place a cross-tenant row can
            # be reached by an INSERT, and deleting the fence from the SQL
            # changes what this branch does rather than being shrugged at.
            # Both arms are read separately, not as one "is it fenced" flag:
            # dropping the `IS NULL` arm is a different defect from dropping
            # the whole fence — it locks out the pre-130 rows that have no
            # tenant yet, which looks identical to a correct refusal.
            allows_null = "app_user.organization_id IS NULL" in s
            allows_match = "app_user.organization_id = EXCLUDED.organization_id" in s
            org = existing.get("organization_id")
            if allows_null or allows_match:
                writable = (allows_null and org is None) or (
                    allows_match and org is not None and org == p.get("org")
                )
                if not writable:
                    return _Rows([], rowcount=0)

            # `SET organization_id = COALESCE(app_user.organization_id, …)` —
            # also read from the statement, so reverting it to the bare
            # `EXCLUDED.organization_id` (the tenant STEAL) is visible here.
            keeps_tenant = "COALESCE(app_user.organization_id" in s
            if org is None or not keeps_tenant:
                existing["organization_id"] = p.get("org")

            # ON CONFLICT (email) DO UPDATE — mirror of _PROVISION_MEMBER_SQL's
            # CASE arms. Keep in step with it; the structural test is the fence.
            if p.get("name"):
                existing["display_name"] = p["name"]
            wanted = p.get("status", "invited")
            prior = existing["status"]
            if prior == "invited" or (prior == "removed" and wanted != "active"):
                existing["status"] = wanted
                if prior == "invited" and wanted == "active" and not existing["joined_at"]:
                    existing["joined_at"] = "now()"
            return _Rows([], rowcount=1)

        if "FROM app_user WHERE lower(email)" in s:
            row = self.user_by_email(p["email"])
            # `find_member`'s tenant predicate, read from the statement for the
            # same reason as the fence above: a member lookup that drops it
            # hands every member-targeted route in the package a row from
            # another organization, and a caller-derived `get_org_id` in front
            # of it changes nothing about that.
            if (
                row is not None
                and "organization_id = CAST(:org AS uuid)" in s
                and row.get("organization_id") != p.get("org")
            ):
                row = None
            return _Rows([dict(row)] if row else [])

        if "UPDATE app_user SET status = :status" in s:
            # members.update_member — the lifecycle PATCH. Mirror of the
            # statement's `joined_at` CASE: activation stamps it once and no
            # other transition touches it.
            row = self.users[p["uid"]]
            row["status"] = p["status"]
            if p["status"] == "active" and not row["joined_at"]:
                row["joined_at"] = "now()"
            return _Rows([], rowcount=1)

        if "UPDATE app_user SET display_name = :name" in s:
            self.users[p["uid"]]["display_name"] = p["name"]
            return _Rows([], rowcount=1)

        if "UPDATE app_user SET status = 'removed'" in s:
            # members.remove_member — the off-boarding half of the P1 scenario.
            self.users[p["uid"]]["status"] = "removed"
            return _Rows([], rowcount=1)

        if "DELETE FROM user_role WHERE user_id" in s:
            self.user_roles[p["uid"]] = []
            return _Rows([], rowcount=1)

        if "INSERT INTO user_role" in s:
            slug = str(p["rid"]).removeprefix("role-")
            self.user_roles.setdefault(p["uid"], []).append(slug)
            return _Rows([], rowcount=1)

        if "r.slug = 'owner'" in s:
            # owner_count(): how many ACTIVE members would still hold `owner`
            # IN THIS ORGANIZATION — the real statement joins `org_role` on it,
            # and invariant 1 is per-tenant: another company having an owner
            # does not stop this one going ownerless.
            excluded = p.get("uid")
            return _Rows(
                [
                    {
                        "count": sum(
                            1
                            for uid, slugs in self.user_roles.items()
                            if "owner" in slugs
                            and uid != excluded
                            and (self.users.get(uid) or {}).get("status") == "active"
                            and (self.users.get(uid) or {}).get("organization_id") == p.get("org")
                        )
                    }
                ]
            )

        if "SELECT r.slug FROM user_role ur" in s:
            slugs = self.user_roles.get(p["uid"], [])
            return _Rows(
                [{"slug": x} for x in sorted(slugs, key=lambda y: self.ROLE_RANKS.get(y, 999))]
            )

        # members.purge_member — ONE branch for every person-scoped count and
        # delete, driven by the statement text (see the module header).
        #
        # Positioned here on purpose: **after** the specific branches whose
        # statements it would otherwise swallow (`set_roles`' own DELETE FROM
        # user_role) and **before** the `FROM access_request` reader, which
        # matches on a substring and would answer a `SELECT count(*) FROM
        # access_request` with a request ROW.
        # EM-G11f1b: the teardown plans of a member purge, read before the
        # deletes. The clause is ``teardown.MEMBER_MAILBOXES_WHERE``, read
        # from the statement like the purge branch below. A seeded row with
        # no provider is IMAP, so it holds no filters and no grant, and with
        # no organization it reaches no Redis.
        if s.startswith("SELECT id, organization_id, provider, credentials_encrypted"):
            assert "lower(user_id) = :email" in s, s
            want = str(p["email"]).lower()
            found = [r for r in self.rows.get("email_accounts", [])
                     if str(r.get("user_id", "")).lower() == want]
            return _PlanRows([{
                "id": r.get("id", f"acc-{i}"),
                "organization_id": r.get("organization_id"),
                "provider": r.get("provider", "imap"),
                "credentials_encrypted": r.get("credentials_encrypted", "blob"),
                "user_id": r["user_id"],
                "email_address": r.get("email_address"),
                "webhook_subscription_id": None,
            } for i, r in enumerate(found)][: int(p["limit"])])
        if s.startswith("INSERT INTO email_mailbox_purges"):
            assert "lower(user_id) = :email" in s, s
            want = str(p["email"]).lower()
            mine = [r for r in self.rows.get("email_accounts", [])
                    if str(r.get("user_id", "")).lower() == want]
            self.purge_rows.extend(str(r["user_id"]) for r in mine)
            return _Rows([], rowcount=len(mine))

        # Task 7546: and the access by address in Knowledge and on artifacts. Real
        # rows: `test_member_leaves_knowledge_r8.py` (R8).
        if s.startswith(("UPDATE kb_pages SET reviewers", "SELECT id FROM kb_spaces",
                         "UPDATE kb_spaces SET owner_email = NULL",
                         "DELETE FROM kb_space_grants", "DELETE FROM artifact_shares")):
            return _Rows([], rowcount=0)

        # WS-64 PJM-6: a removal and a purge end the project roles of the
        # member. What the statement does to real rows is proven on a real
        # Postgres in `test_project_roles_end_r8.py` (R8).
        if s.startswith(("DELETE FROM pm_project_grants WHERE lower(subject) = :who",
                         "SELECT id FROM pm_projects WHERE organization_id")):
            return _Rows([], rowcount=0)

        stmt = _PERSON_STMT.match(s)
        if stmt:
            table = stmt.group(2)
            matched = self._person_rows(s, table, p)
            if stmt.group(1).startswith("SELECT"):
                return _Rows([{"count": len(matched)}])
            self._person_delete(table, matched)
            return _Rows([], rowcount=len(matched))

        if "UPDATE access_request SET" in s:
            row = self.requests.get(str(p["email"]).lower())
            # Mirrors `_DECIDE_SQL`'s `AND status = ANY(:allowed)` — the
            # write's own copy of the filter the read already checked, which
            # is what makes two concurrent decisions resolve to one. No rows
            # updated ⇒ the RETURNING clause yields nothing.
            if row is None or row["status"] not in p["allowed"]:
                return _Rows([], rowcount=0)
            row["status"] = p["status"]
            row["decided_by"] = p["by"]
            row["decided_at"] = "now()"
            return _Rows([{"id": row["id"]}], rowcount=1)

        if "FROM access_request" in s:
            if "lower(email) = :email" in s:
                row = self.requests.get(str(p["email"]).lower())
                return _Rows([dict(row)] if row else [])
            rows = [dict(r) for r in self.requests.values() if r["status"] == "pending"]
            return _Rows(rows)

        # ⚠️ **DEAD SINCE MIGRATION 206, and kept only so a stale test cannot
        # pass for the wrong reason.** `ensure_directory_row` was deleted when
        # the directory row became a TRIGGER on `app_user`, so no application
        # code issues this INSERT any more — and a fake has no triggers, so
        # nothing here can model the real behaviour either. `self.directory`
        # stays populated for the assertions that read it; the branch simply
        # never fires. The real fence is `test_people_from_membership.py`,
        # which runs against a real Postgres for exactly this reason.
        if hits(s, "INSERT INTO people"):
            # Named `address`, not `key`: `key` is a (group_id, user_id) tuple
            # in an earlier branch of this same function, and reusing it here
            # makes the type checker read the two as one variable.
            address = str(p.get("email") or "").lower()
            if not address or address in self.directory:
                return _Rows([], rowcount=0)
            self.directory[address] = {
                "id": p.get("id"),
                "name": p.get("name"),
                "email": address,
                "status": p.get("status"),
                "source": "member",
            }
            return _Rows([], rowcount=1)

        # ── D63 / H-49: the personal tree seals with the member ────────────
        #
        # Both off-boarding doors run this inside the SAME transaction as the
        # `app_user` status write. This fake models the IDENTITY plane and has
        # no `pm_projects`, so it records the CALL rather than the rows.
        #
        # ⚠️ Recording the call is the honest thing for it to do, and it is
        # enough for what the admin suite asserts: that off-boarding reaches
        # the seal, and that a display-name-only patch does not. Whether the
        # seal actually removes a subtree is a property of a recursive CTE,
        # and `tests/live/live_member_seal.sql` proves that against real
        # Postgres (R8). A fake that answered the subtree question would be
        # agreeing with whatever SQL it was handed, which is the exact failure
        # R8 names.
        if hits(s, "UPDATE pm_projects") and "sealed_at" in s:
            self.sealed.append({
                "email": str(p.get("who") or "").lower(),
                # `SET sealed_at = now()` seals; `SET sealed_at = NULL` lifts.
                "action": "unseal" if "sealed_at = NULL" in s else "seal",
            })
            return _Rows([], rowcount=1)

        # ── D63 / H-49 slice 2: what sealing WOULD do, in numbers ──────────
        #
        # The preview read behind the deactivation dialog. Same honesty as the
        # branch above: this fake has no `pm_projects`, so it answers whatever
        # `self.seal_preview` was set to and records who was asked about.
        #
        # ⚠️ That is enough for what the admin suite can assert — the route
        # resolves the member, calls the counter, and shapes the response. What
        # the COUNTS are is a property of a recursive CTE over a tree, and
        # `tests/live/live_member_seal.sql` is where that is settled (R8).
        if hits(s, "WITH tree AS") or (
            "count(*) FROM tree" in s and "handed_over" in s
        ):
            self.seal_previews.append(str(p.get("who") or "").lower())
            return _Rows([dict(self.seal_preview)])

        # ── WS-53 CRM-Q33: the CRM half of a purge ─────────────────────────
        #
        # This fake models the identity plane and has no CRM. It records each
        # statement of the CRM half (the scrub of the org rules, and the lock
        # and the rewrite of `zoho:questions`), so a test can assert that the
        # purge reaches it. What each statement does to real rows is proven
        # on a real Postgres in `test_crm_answer_first_r8.py` (R8).
        if "crm_business_rules" in s or "crm_sync_cursors" in s or "pinned_by" in s:
            self.crm_purge.append(s)
            return _Rows([], rowcount=0)

        # WS-61 KB-9a: the Knowledge half of a purge takes the address out
        # of the gaps. What it does to real rows is proven on a real
        # Postgres in `test_kb_gaps_r8.py` (R8).
        if "kb_gaps" in s:
            self.kb_purge.append(s)
            return _Rows([], rowcount=0)

        # WS-61 KC-1a: the purge lists the connections of the org through
        # `connections/store.py`, to find the member's Knowledge sources. This
        # fake holds none. The real delete is proven in `test_kc_sources_r8.py`.
        if s.startswith("SELECT") and "FROM integration_connections" in s:
            self.registry_reads.append(s)
            return _Rows([], rowcount=0)

        # TC-2a (task 6036): a purge takes the member off each import of a team
        # chat. What the statement does to real rows is proven on a real
        # Postgres in `test_team_chats_r8.py` (R8).
        if s.startswith("UPDATE team_channel_imports SET imported_by = NULL"):
            self.importer_clears.append((s, str(p.get("email") or "")))
            return _Rows([], rowcount=0)

        # Task 7415: a removal unlinks the phone of the member. What the
        # statement does to real rows is proven on a real Postgres in
        # `test_member_remove_whatsapp_r8.py` (R8).
        if ("pg_advisory_xact_lock(hashtextextended('wac_link_code:'" in s
                or "pg_advisory_xact_lock(hashtextextended('fo77:'" in s
                or s.startswith("SELECT id FROM whatsapp_member_links")
                or s.startswith("SELECT 1 FROM whatsapp_member_links")
                or s.startswith("SELECT DISTINCT m.lid FROM team_chat_member_matches")
                or s.startswith("UPDATE team_channel_participants g SET guest_at = NULL")):
            return _Rows([])
        if s.startswith("UPDATE whatsapp_member_links SET status = 'revoked'"):
            return _Rows([], rowcount=0)

        # H-375: a removal cancels the member's queued sends, and a purge
        # deletes them. What the statements do to real rows is proven on a
        # real Postgres in `test_email_send_later.py` (R8).
        if "email_scheduled_sends" in s:
            self.send_later.append(s)
            return _Rows([], rowcount=0)

        if s.startswith("SELECT 1 FROM app_user WHERE id") and s.endswith("FOR UPDATE"):
            return _Rows([])  # the lock of a purge on the member (task 7531)
        # WS-63 PZ-9: a removal forgets the member's assistant profile. The
        # fake records the statement and the address. What it does to real
        # rows is proven on a real Postgres in
        # `test_assistant_profile_offboarding_r8.py` (R8).
        # Its ordered row lock (task 7541). The order is proven on a real Postgres in
        # `test_agent_delete_default_r8.py` (R8).
        if s.startswith("SELECT user_id FROM user_settings") and s.endswith("FOR UPDATE"):
            return _Rows([], rowcount=0)
        if s.startswith("UPDATE user_settings SET assistant_profile = NULL"):
            self.profile_clears.append((s, str(p.get("email") or "")))
            return _Rows([], rowcount=0)

        # WS-63 PZ-33a: a purge clears the chat summaries of the member. The
        # fake records the statement and the address. What it does to real
        # rows is proven on a real Postgres in `test_chat_summary_r8.py` (R8).
        if s.startswith("UPDATE chat_session AS s SET member_summary"):
            self.summary_clears.append((s, str(p.get("member") or "")))
            return _Rows([], rowcount=0)

        # FILES-5a: a purge clears the files of the member's WhatsApp messages.
        # `test_wac_files_r8.py` proves it on a real Postgres (R8).
        if s.startswith("UPDATE whatsapp_bot_messages SET media = NULL"):
            return _Rows([], rowcount=0)

        # STU-B6c-1: the clear takes the org lock of `package_install` before
        # its first read, also when no install names the member. The fake
        # answers the bound org (`ORG`) at read committed, and records the key.
        if s.startswith("SELECT CAST(CAST(NULLIF(current_setting('app.tenant_id'"):
            return _TupleRows((ORG, "read committed"))  # type: ignore[return-value]
        if s.startswith("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"):
            self.install_locks.append(str(p.get("key") or ""))
            return _Rows([])
        # WS-STU B6b and SHARE-1d: a purge or a removal reads the installs whose
        # `run_as` or `role_map` names the member. The fake records the read and answers no install, so no
        # clear runs here. The clear, its lock and its audit rows are proven
        # on a real Postgres in `test_studio_run_as_r8.py` (R8).
        if "FROM package_install" in s and "run_as = :subject" in s:
            self.run_as_reads.append((s, str(p.get("subject") or "")))
            return _Rows([])

        # SHARE-4: a writer of access reads the installs that hold a consent.
        # The fake holds none, so no consent ends. `test_studio_run_as_access_r8.py`
        # proves the end on a real Postgres (R8).
        if "FROM package_install" in s and "run_as_consented_at IS NOT NULL" in s:
            return _Rows([])

        # USG-3: the forget of the Console. The fake holds no member that was sent,
        # so no row is due. `test_usage_push_r8.py` proves it on Postgres (R8).
        if s.startswith("SELECT pg_advisory_xact_lock(hashtextextended('usage_totals:'"):
            return _Rows([])
        if s.startswith("SELECT id FROM app_user") and s.endswith("FOR UPDATE"):
            return _Rows([{"id": p["uid"]}])
        if s.startswith("INSERT INTO usage_forget"):
            return _Rows([])

        raise AssertionError(f"unhandled SQL in fake: {s}")


def bind_admin_db(monkeypatch: Any, fake: _FakeDB, modules: tuple[Any, ...]) -> None:
    """Point each admin submodule's DB / cache / audit seams at ``fake``.

    Per-module and not per-package because the routes import the seams by name
    (``from _common import _tenant_session``), so patching ``_common`` alone
    would not reach them.

    H2 note: the real seam is ``acb_common.db.tenant_session`` — an async
    context manager that begins a transaction, issues ``SET LOCAL
    app.tenant_id`` and commits on clean exit. The fake mirrors the SHAPE plus
    commit-on-clean-exit, so "one transaction, committed once" stays an
    OBSERVABLE fact (``db.committed == 1``) and a refusal that raises
    mid-block commits nothing here just as it commits nothing against
    Postgres. GUC plumbing stays out of the mirror — ``test_tenant_session.py``
    owns that.
    """

    @asynccontextmanager
    async def _tenant_session(organization_id: str | None = None) -> Any:
        yield fake
        await fake.commit()

    # WS-29 H6 (DARK): the RLS-EXEMPT identity-shadow seams
    # (`acb_auth.access.mirror_identity_membership` / `mirror_membership_status` /
    # `purge_identity_shadow`) each open their OWN session (mirroring
    # `_record_signin_request`). They are best-effort and never touch this fake or
    # its observable state (`committed`, `statements`), but left un-patched they
    # would attempt a REAL connection from a hermetic test. The H6 orphan-closure
    # slice moved the invite/approve mirror calls OUT of `provision_member` into
    # its callers (`members.invite_member`, `access_requests.approve_access_request`)
    # and added a purge-shadow delete to `members.purge_member`, so the seams are
    # now imported by the ROUTE modules, not `_common` — no-op them wherever they
    # resolve. Their behaviour is proven against real Postgres in
    # `tests/unit/test_h6_identity_shadow.py`.
    from gateway.routes.admin import _common as _common_mod

    async def _no_mirror(**_kw: Any) -> None:
        return None

    # WS-31 CP-2f joins them, with one difference worth naming:
    # `invite_member_on_console` is an HTTP hop rather than a second session, so
    # left un-patched it would try to reach a Customer Console from a hermetic
    # test. It happens to be inert on an unwired box (`is_wired()` is False with
    # the two env vars absent, and it raises before opening a socket) — but
    # "inert because the developer's environment happens to be empty" is not a
    # property, and a box with `CUSTOMER_CONSOLE_URL` exported would put this
    # suite on the network. No-oped explicitly instead. Its real behaviour is
    # proven in `tests/unit/test_invite_console_mirror.py` and, Console-side, in
    # `tests/unit/test_customer_console_member_write.py`.
    #
    # `remove_member_on_console` (2026-10-15) is the same HTTP hop for the
    # Remove and Purge doors, no-oped for the same reason. A test that wants to
    # see the call patches it again after this function runs.
    _shadow_seams = (
        "mirror_identity_membership",
        "mirror_membership_status",
        "purge_identity_shadow",
        "invite_member_on_console",
        "remove_member_on_console",
    )
    for module in (_common_mod, *modules):
        for seam in _shadow_seams:
            if hasattr(module, seam):
                monkeypatch.setattr(module, seam, _no_mirror)

    for module in modules:
        monkeypatch.setattr(module, "_tenant_session", _tenant_session)
        monkeypatch.setattr(
            module,
            "invalidate_for",
            lambda *e: fake.invalidated.extend(x for x in e if x),
        )

        def _record(actor: str, action: str, target: str, **kw: Any) -> None:
            fake.audit.append((action, target))
            fake.audit_payloads.append(kw)

        monkeypatch.setattr(module, "record_admin_change", _record)
