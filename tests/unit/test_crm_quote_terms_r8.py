"""R8 — the own words of one quote (CRX 10j-3, task 7563).

Spec: ``project-docs/specs/crm_complete.md`` §16 10j. Code: ``_terms_to_store`` of
``routes/crm/quotes.py``. The page alone is ``test_crm_quote_document.py``.

What this proves against a REAL Postgres, as the NON-privileged role of the phase-4
rehearsal, through the real ``/crm`` router:

1. The migration runs again, and the column takes an object of 16 KB at most.
2. An empty word prints the word of the company, and a full one prints its own.
3. A save with no ``terms`` key, or with the same words, keeps them for each member. Only an
   admin changes them.
4. The next version keeps them, and a copy to another customer does not.
5. The list does not read them, and ``quotes.csv`` has them at its end.

⚠️ Without ``TENANT_LADDER_DATABASE_URL`` every test here SKIPS, and the run reads green.
A skip is not a pass.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import json
import subprocess
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from gateway.routes.crm import quotes
from sqlalchemy.exc import IntegrityError

from tests.unit.test_crm_product_r8 import _admin, _member
from tests.unit.test_crm_quote_next_r8 import _look, _make_it, nx  # noqa: F401
from tests.unit.test_crm_quote_pdf_r8 import _pdf, _text, pq  # noqa: F401
from tests.unit.test_crm_quotes_r8 import (  # noqa: F401
    _files,
    _item,
    _migration,
    _no,
    _ok,
    _product,
    _quote,
    _save,
    qs,
)
from tests.unit.test_crm_recycle_r8 import _make, _run, ns  # noqa: F401
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

NONE = {"payment_terms": "", "delivery_terms": "", "warranty": ""}
OWN = {**NONE, "payment_terms": "All in 60 days.\nNo advance."}


async def _one(p: Any, org: str, terms: dict[str, str] | None = OWN) -> dict[str, Any]:
    made = await _quote(p, org, _make(p, org, "crm_deals"), _item(await _product(p, org)))
    assert made["terms"] == NONE
    if terms is None:
        return made
    return await _ok(p, _admin(org), "PUT", f"/crm/quotes/{made['id']}", {**_save(made), "terms": terms})


async def test_r8_the_column_runs_again_and_takes_an_object_only(pq, app_engine) -> None:
    dsn = pq.admin_engine.url.set(drivername="postgresql").render_as_string(hide_password=False)
    path = _migration("ADD COLUMN IF NOT EXISTS terms JSONB")
    made = await _one(pq, pq.org_a)
    for _ in range(2):
        done = subprocess.run(["psql", dsn, "-v", "ON_ERROR_STOP=1", "-q", "-f", str(path)],
                              capture_output=True, text=True, check=False)
        assert done.returncode == 0, done.stderr
    got = await _ok(pq, _member(pq.org_a), "GET", f"/crm/quotes/{made['id']}")
    assert got["terms"] == OWN
    for bad in ("[]", '"A"', json.dumps({"warranty": "A" * 17_000})):
        with pytest.raises(IntegrityError):
            _run(pq, "UPDATE crm_quotes SET terms = CAST(:t AS jsonb) WHERE id = CAST(:q AS uuid)",
                 t=bad, q=made["id"])


async def test_r8_the_longest_words_of_an_indian_script_fit(pq, app_engine) -> None:
    """Three bytes for each letter. Mutation: a limit that counts them as ASCII."""
    long = {key: "\n".join(["அ" * 498] * 2) for key in NONE}
    made = await _one(pq, pq.org_a, long)
    assert made["terms"] == long
    much = {**_save(made), "terms": {**long, "warranty": "அ" * 1001}}
    said = await _no(pq, _admin(pq.org_a), "PUT", f"/crm/quotes/{made['id']}", much, 422,
                     "terms_invalid")
    assert said["field"] == "terms.warranty"


async def test_r8_the_page_prints_the_own_words_or_those_of_the_company(pq, app_engine) -> None:
    """Mutations: the page reads the company only; an empty word prints no block."""
    member, plain = _member(pq.org_a), await _one(pq, pq.org_a, None)
    usual = _text((await _pdf(pq, member, plain)).content)
    assert "Kite terms" in usual and "All in 60 days." not in usual
    own = _text((await _pdf(pq, member, await _one(pq, pq.org_a))).content)
    assert "All in 60 days." in own and "No advance." in own
    assert "Kite terms" not in own, "the words of the company are not there too"
    assert "KiteACCOUNT" in own, "the bank is always the one of the company"


async def test_r8_only_an_admin_changes_the_words(pq, app_engine) -> None:
    """Mutations: no key wipes them; the same words of a member are refused; a member changes
    them; a member takes them away with empty texts."""
    member, admin, made = _member(pq.org_a), _admin(pq.org_a), await _one(pq, pq.org_a)
    path = f"/crm/quotes/{made['id']}"
    for more in ({}, {"terms": None}, {"terms": OWN}):
        made = await _ok(pq, member, "PUT", path, {**_save(made), **more})
        assert made["terms"] == OWN, more
    for terms in (NONE, {**OWN, "warranty": "Two years."}):
        said = await _no(pq, member, "PUT", path, {**_save(made), "terms": terms}, 422,
                         "terms_need_admin")
        assert said["field"].startswith("terms.")
    # A forgotten key wipes nothing, and no bank detail comes in.
    for key in NONE:
        part = {k: v for k, v in OWN.items() if k != key}
        await _no(pq, admin, "PUT", path, {**_save(made), "terms": part}, 422)
    await _no(pq, admin, "PUT", path, {**_save(made), "terms": {**OWN, "bank_name": "A"}}, 422)
    made = await _ok(pq, admin, "PUT", path, {**_save(made), "terms": NONE})
    assert made["terms"] == NONE
    held = _run(pq, "SELECT terms FROM crm_quotes WHERE id = CAST(:q AS uuid)", q=made["id"])
    assert [row[0] for row in held] == [None]


async def test_r8_words_of_an_older_rule_pass_while_they_do_not_change(pq, app_engine) -> None:
    """A rule that changes later stops no save. Mutation: the held words are checked again."""
    made, old = await _one(pq, pq.org_a), {**OWN, "warranty": "A" * 1500}
    _run(pq, "UPDATE crm_quotes SET terms = CAST(:t AS jsonb) WHERE id = CAST(:q AS uuid)",
         t=json.dumps(old), q=made["id"])
    path = f"/crm/quotes/{made['id']}"
    got = await _ok(pq, _member(pq.org_a), "GET", path)
    assert (await _ok(pq, _member(pq.org_a), "PUT", path, {**_save(got), "terms": old}))["terms"] == old


async def test_r8_the_next_version_keeps_the_words_and_a_copy_does_not(nx, app_engine) -> None:
    """A copy goes to another customer. Mutations: it takes the words; the next one drops them;
    they are not in the hash of the draft."""
    member, admin, made = _member(nx.org_a), _admin(nx.org_a), await _one(nx, nx.org_a)
    path = f"/crm/quotes/{made['id']}"
    draft = await _look(nx, member, f"{path}/next")
    assert draft["old"]["terms"] == draft["new"]["terms"] == OWN
    await _ok(nx, admin, "PUT", path, {**_save(made), "terms": {**OWN, "warranty": "A"}})
    assert (await _look(nx, member, f"{path}/next"))["seen"] != draft["seen"]
    after = await _make_it(nx, member, f"{path}/next")
    assert after["terms"] == {**OWN, "warranty": "A"}
    other = _make(nx, nx.org_a, "crm_deals")
    copied = await _make_it(nx, member, f"{path}/copy", deal_id=other)
    assert copied["terms"] == NONE


async def test_r8_the_list_has_no_words_and_the_copy_of_the_data_has_them(pq, app_engine) -> None:
    """Mutations: the list reads them; two columns change places."""
    words = {"payment_terms": "P", "delivery_terms": "D", "warranty": "W"}
    made = await _one(pq, pq.org_a, words)
    assert "q.terms" not in quotes._LIST_SQL
    listed = await _ok(pq, _member(pq.org_a), "GET", f"/crm/deals/{made['deal_id']}/quotes")
    assert "terms" not in listed["quotes"][0]
    row = next(q for q in (await _files(pq, _admin(pq.org_a)))["quotes.csv"] if q["id"] == made["id"])
    assert [*row][-3:] == [*NONE], "a new column comes last"
    assert {key: row[key] for key in NONE} == words
