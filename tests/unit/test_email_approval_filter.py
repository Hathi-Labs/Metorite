"""The Approval quick filter of Email (APR-4, task 6427), hermetic half.

Spec: ``email_app_master_plan.md`` §26.4 items 5 to 7 and §26.7 APR-4. The
flag is ``EMAIL_APPROVAL_ASK_ORGS``, read only through
``approval_ask.approval_ask_on``.

* ``GET /email/messages/facets`` gives the count ``approval_mark`` only for
  a listed org. For an org that is not listed, the statements and the answer
  are main's, byte for byte.
* ``GET /email/messages`` and ``GET /email/search`` take ``approval=true``.
  For a listed org it keeps the mail of marked Needs Reply threads. For an
  org that is not listed the rule is EMPTY: the read adds ``FALSE`` and
  gives no mail, so the parameter never widens the answer, and a typed
  ``is:approval`` pill never shows mail that it does not filter.
  Without the parameter each statement is main's.
* ``cache.features_hash`` holds ``approval=1`` only for a listed org.

The record of main is ``tests/unit/_email_before_apr4.py``. It holds the
statements, the parameters and the answers of base ``1d6ab701ea``, made
with :func:`capture` before the APR-4 edit. The R8 half, on a real
database, is ``test_email_approval_ask_r8.py``.

Mutations this file catches (R7):

* the facet reads or answers ``approval_mark`` with the flag off ->
  ``TestTheFacet.test_with_the_flag_off_the_facet_is_mains``;
* the facet leaves out the count for a listed org ->
  ``TestTheFacet.test_the_control_a_listed_org_gets_the_count``;
* a read with no ``approval`` parameter changes ->
  ``TestTheFilter.test_without_the_parameter_the_reads_are_mains``;
* the filter drops the status or the mark ->
  ``TestTheFilter.test_the_clause_names_the_status_and_the_mark``;
* an org that is not listed gets a wider read ->
  ``TestTheFilter.test_an_org_that_is_not_listed_gets_no_mail``;
* the key part is missing, or is there with the flag off ->
  ``TestTheCacheKey``.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import pytest

from tests.unit._email_fakes import bind_db

ORG = "0b000000-0000-4000-8000-0000000000b0"
OTHER = "0c000000-0000-4000-8000-0000000000c0"
ACCOUNT = "a0000000-0000-4000-8000-000000000001"
ME = "u@example.com"

#: The count of marked threads that the fake gives the approval statement.
MARKED = 2


class _Result:
    """The answer of one fake statement. The facet label tally gives two
    labels, the totals give three numbers, a count gives 0, and the approval
    count gives :data:`MARKED`."""

    def __init__(self, sql: str) -> None:
        self.sql = sql

    def fetchall(self) -> list[Any]:
        if "GROUP BY 1" in self.sql:
            return [
                SimpleNamespace(label="needs reply", n=4),
                SimpleNamespace(label="newsletter", n=11),
            ]
        return []

    def fetchone(self) -> Any:
        return SimpleNamespace(total=30, unread=5, uncategorized=7)

    def scalar(self) -> int:
        return MARKED if "approval_ask" in self.sql else 0


class _Db:
    def __init__(self) -> None:
        self.seen: list[list[Any]] = []

    async def execute(self, stmt: Any, params: dict[str, Any] | None = None) -> _Result:
        sql = str(stmt)
        self.seen.append([sql, json.loads(json.dumps(params or {}, default=str, sort_keys=True))])
        return _Result(sql)


def _user(org: str = ORG) -> SimpleNamespace:
    return SimpleNamespace(email=ME, organization_id=org)


def _list_args(**kw: Any) -> dict[str, Any]:
    args: dict[str, Any] = dict(
        account_id=ACCOUNT, folder="inbox", label=None, uncategorized=False, query=None,
        thread_id=None, received_after=None, received_before=None, is_read=None,
        is_starred=None, has_attachments=None, importance=None, from_email=None,
        to_addr=None, attachment_name=None, sender_category=None, sort="newest",
        collapse=True, unanswered=False, exclude_bulk=False, page=1, page_size=50,
        user=_user(),
    )
    args.update(kw)
    return args


def _search_args(**kw: Any) -> dict[str, Any]:
    args: dict[str, Any] = dict(
        q=None, account_id=None, folder="inbox", label=None, labels=None,
        uncategorized=False, from_addr=None, to_addr=None, received_after=None,
        received_before=None, is_read=None, is_starred=None, has_attachments=None,
        sender_category=None, attachment_name=None, importance=None, hybrid=False,
        light=True, page=1, page_size=50, broaden=True, with_total=True, user=_user(),
    )
    args.update(kw)
    return args


#: The reads of the record. Each one is a route and its arguments, with no
#: ``approval`` parameter, as main takes them.
CASES: dict[str, tuple[str, dict[str, Any]]] = {
    "facets_inbox": ("facets", {"account_id": ACCOUNT, "folder": "inbox"}),
    "facets_all": ("facets", {"account_id": None, "folder": "all"}),
    "list_collapsed": ("list", _list_args()),
    "list_flat_all": ("list", _list_args(account_id=None, folder="all", collapse=False)),
    "list_unread": ("list", _list_args(is_read=False, label="Needs Reply")),
    "search_pills": ("search", _search_args(labels=["Needs Reply"])),
    "search_all": ("search", _search_args(folder="all", is_read=False)),
}


async def capture(route: str, args: dict[str, Any]) -> dict[str, Any]:
    """Run one route over the fake session. Returns its statements with their
    parameters, and its answer, as JSON values."""
    from gateway.routes.email.transport import messages, search

    db = _Db()
    session = bind_db(db)
    with patch.object(messages, "_tenant_session", session), \
            patch.object(search, "_tenant_session", session):
        if route == "facets":
            out = await messages.message_facets(user=_user(), **args)
        elif route == "list":
            out = await messages.list_messages(**args)
        else:
            out = await search.search_messages(**args)
    answer = json.loads(json.dumps(out, default=str, sort_keys=True))
    return {"statements": db.seen, "answer": answer}


#: The head of the record file. :func:`write_record` writes it, with the base.
RECORD_HEAD = '''"""The record of main for the APR-4 fences (task 6427). DO NOT EDIT.

``test_email_approval_filter.write_record`` made it on base ``{base}``,
before the APR-4 edit, with no ``approval`` parameter and the flag off. It
holds the statements, the parameters and the answer of each read of
``CASES``. With the flag off, and with no parameter, today's reads must
equal it, byte for byte (§26.7 APR-4, the lane rule of task 6427).

Make it again from a base sha, from the root of a checkout of the branch:

    mkdir /tmp/apr4-base && git archive <sha> | tar -x -C /tmp/apr4-base
    cp tests/unit/test_email_approval_filter.py /tmp/apr4-base/tests/unit/
    (cd /tmp/apr4-base && EMAIL_APPROVAL_ASK_ORGS= uv run python -m tests.unit.test_email_approval_filter tests/unit/_email_before_apr4.py <sha>)
    cp /tmp/apr4-base/tests/unit/_email_before_apr4.py tests/unit/

Remove this file and the two tests that read it after the flag flips
(APR-5 cleanup): ``TestTheFacet.test_with_the_flag_off_the_facet_is_mains``
and ``TestTheFilter.test_without_the_parameter_the_reads_are_mains``.
"""

'''


def write_record(path: str, base: str) -> None:
    """Write the record of the code of this checkout to *path*. Run it on a
    tree of the base, as the head of the record says."""
    import asyncio
    import pprint
    from pathlib import Path

    async def reads() -> dict[str, Any]:
        return {name: await capture(route, args) for name, (route, args) in CASES.items()}

    record = asyncio.run(reads())
    Path(path).write_text(
        RECORD_HEAD.format(base=base) + "MAIN = "
        + pprint.pformat(record, width=100, sort_dicts=True) + "\n",
        encoding="utf-8")


@pytest.fixture
def flag(monkeypatch):
    """Set ``EMAIL_APPROVAL_ASK_ORGS`` on the cached settings, and bind the
    tenant ORG, as the request seam does."""
    from acb_common.db import bind_tenant, release_tenant
    from acb_common.settings import get_settings

    token = bind_tenant(ORG)

    def set_to(value: str) -> None:
        monkeypatch.setattr(get_settings(), "email_approval_ask_orgs", value)

    set_to("")
    yield set_to
    release_tenant(token)


def _main(name: str) -> dict[str, Any]:
    from tests.unit._email_before_apr4 import MAIN

    return MAIN[name]


def _sql(read: dict[str, Any]) -> list[str]:
    return [sql for sql, _ in read["statements"]]


# ── the facet (§26.7 APR-4 item 1) ───────────────────────────────────────────


class TestTheFacet:
    @pytest.mark.parametrize("name", ["facets_inbox", "facets_all"])
    @pytest.mark.parametrize("value", ["", OTHER])
    async def test_with_the_flag_off_the_facet_is_mains(self, flag, name, value):
        """An org that is not listed: the same statements, parameters and
        answer as main, byte for byte. ``OTHER`` lists another org only."""
        flag(value)
        route, args = CASES[name]
        assert await capture(route, args) == _main(name)

    async def test_the_control_a_listed_org_gets_the_count(self, flag):
        """Non-vacuity: the same read for a listed org runs one more
        statement and answers ``approval_mark``, a count of MAILS (the APR-4
        review, P3), as each other count of the facets is."""
        flag(ORG)
        route, args = CASES["facets_inbox"]
        today = await capture(route, args)
        main = _main("facets_inbox")
        assert today != main
        assert today["statements"][:2] == main["statements"]
        assert today["answer"] == {**main["answer"], "approval_mark": MARKED}
        assert "approval" not in today["answer"]["labels"]
        [(extra, params)] = today["statements"][2:]
        assert params == main["statements"][1][1]
        # The count reads the mails of the view of the other counts, and the
        # mark only with the status NEEDS_REPLY (§26.3 item 5). The totals
        # statement of main counts over the same FROM and WHERE.
        from gateway.routes.email.automation.approval_ask import MARKED_MAIL_SQL

        totals = main["statements"][1][0]
        view = totals[totals.rindex("WHERE ") + len("WHERE "):]
        assert extra == (
            "SELECT COUNT(*) FROM email_messages em"
            " JOIN email_accounts ea ON em.account_id = ea.id"
            f" WHERE {view} AND {MARKED_MAIL_SQL}")
        assert "em.account_id = :account_id" in extra
        assert "apr.status = 'NEEDS_REPLY' AND apr.approval_ask IS TRUE" in extra

    async def test_a_star_lists_every_org(self, flag):
        flag("*")
        route, args = CASES["facets_all"]
        assert (await capture(route, args))["answer"]["approval_mark"] == MARKED


# ── the list filter and the search filter (§26.7 APR-4 item 2) ──────────────


class TestTheFilter:
    @pytest.mark.parametrize("name", [n for n in CASES if not n.startswith("facets")])
    @pytest.mark.parametrize("value", ["", ORG])
    async def test_without_the_parameter_the_reads_are_mains(self, flag, name, value):
        """No ``approval`` parameter: main's statements, parameters and
        answer, byte for byte, with the flag off and with the flag on."""
        flag(value)
        route, args = CASES[name]
        assert await capture(route, args) == _main(name)

    @pytest.mark.parametrize("name", ["list_collapsed", "list_flat_all", "search_pills"])
    async def test_the_clause_names_the_status_and_the_mark(self, flag, name):
        """Control: the parameter for a listed org adds the one clause to the
        count and to the page, and keeps each other part of main's read."""
        from gateway.routes.email.automation.approval_ask import MARKED_MAIL_SQL

        flag(ORG)
        route, args = CASES[name]
        today = await capture(route, {**args, "approval": True})
        main = _main(name)
        assert today != main
        assert MARKED_MAIL_SQL == (
            "(LOWER(COALESCE(em.folder, '')) NOT IN ('sent', 'drafts', 'outbox') AND "
            "EXISTS (SELECT 1 FROM email_thread_status apr"
            " WHERE apr.account_id = em.account_id AND apr.thread_id = em.thread_id"
            " AND apr.status = 'NEEDS_REPLY' AND apr.approval_ask IS TRUE))")
        filtered = [s for s in _sql(today) if MARKED_MAIL_SQL in s]
        assert len(filtered) == 2, "the count and the page"
        # Take the clause out, and the read is main's again.
        plain = [s.replace(f" AND {MARKED_MAIL_SQL}", "") for s in _sql(today)]
        assert plain == _sql(main)

    @pytest.mark.parametrize("name", ["list_collapsed", "search_pills"])
    @pytest.mark.parametrize("value", ["", OTHER])
    async def test_an_org_that_is_not_listed_gets_no_mail(self, flag, name, value):
        """The rule is EMPTY. The read adds ``FALSE``, so it never widens, and
        it never reads the mark of a switched-off org."""
        flag(value)
        route, args = CASES[name]
        today = await capture(route, {**args, "approval": True})
        assert not any("approval_ask" in s for s in _sql(today))
        plain = [s.replace(" AND FALSE", "") for s in _sql(today)]
        assert plain == _sql(_main(name))
        assert sum(" AND FALSE" in s for s in _sql(today)) == 2

    async def test_a_thread_load_keeps_every_message(self, flag):
        flag(ORG)
        args = _list_args(thread_id="th-1", collapse=False)
        with_it = await capture("list", {**args, "approval": True})
        without = await capture("list", args)
        assert with_it == without

    def test_a_direct_call_that_leaves_it_out_gets_false(self):
        """A plain default, not ``Query(False)``: a direct call that leaves
        the parameter out must not read a truthy ``Query`` object."""
        import inspect

        from gateway.routes.email.transport import messages, search

        for route in (messages.list_messages, search.search_messages):
            assert inspect.signature(route).parameters["approval"].default is False


# ── the My Day cache key (APR-3 review, carry-over note a) ───────────────────


class TestTheCacheKey:
    @staticmethod
    def _member(org: str = ORG):
        from acb_auth import UserContext, UserRole

        return UserContext(email=ME, role=UserRole.EMPLOYEE, organization_id=org)

    def test_the_key_moves_with_the_flag_only(self, flag):
        from gateway.routes.shell import cache

        member = self._member()
        flag("")
        off = cache.features_hash(member)
        flag(OTHER)
        assert cache.features_hash(member) == off
        flag(ORG)
        on = cache.features_hash(member)
        assert on != off
        flag("*")
        assert cache.features_hash(member) == on

    def test_with_the_flag_off_the_key_keeps_its_bytes(self, flag, monkeypatch):
        """The hash of the flag off is the hash of the parts of before, with
        no ``approval=1``. The control: the flag on is that hash with the
        part at the end."""
        import hashlib

        from gateway.routes.shell import cache

        member = self._member()
        flag("")
        off = cache.features_hash(member)
        parts: list[str] = []
        real = hashlib.sha256

        def spy(data: bytes = b"", *a: Any, **kw: Any):
            parts.append(data.decode("utf-8"))
            return real(data, *a, **kw)

        monkeypatch.setattr(cache.hashlib, "sha256", spy)
        cache.features_hash(member)
        flag(ORG)
        cache.features_hash(member)
        monkeypatch.setattr(cache.hashlib, "sha256", real)
        before, after = parts
        assert "approval=1" not in before.split(",")
        assert real(before.encode("utf-8")).hexdigest()[:16] == off
        assert after == (f"{before},approval=1" if before else "approval=1")


if __name__ == "__main__":
    import sys

    write_record(sys.argv[1], sys.argv[2])
