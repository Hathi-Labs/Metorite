"""CRM-Q34-5: the filter words of a module filter. Hermetic half (R7).

Spec: ``project-docs/specs/crm_platform.md`` §18.17, the row CRM-Q34-5. The
R8 half, against a real Postgres, is ``test_crm_filter_words_r8.py``.

1. ONE parser (``field_sql.filter_end``): a key of the scope wins over a
   word, and a word is parsed only with the flag (``words``).
2. The matrix of type and word: each cell builds, or is the 422 that names
   the words that the field takes.
3. The flag off: a word is the 422 ``unknown_field`` of before, and the SQL
   of each old call is the SQL of the base commit, to the byte (hashes
   proven on ``96dad67f3``). With the flag on, an old call keeps it too.
4. ``.has`` and ``.starts`` escape ``%``, ``_`` and ``\\``. ``.in`` takes
   1 to 50 values. A lowered word builds the clause of the word, through
   the ONE builder ``_filter``.
5. The tool words each filter, and names the records with no plain number
   only for a call with a word.
"""

from __future__ import annotations

import hashlib
import inspect
import json

import pytest
from fastapi import HTTPException
from gateway.routes.crm import aggregate as agg
from gateway.routes.crm import field_sql as fs

R = fs.FieldRef

_FIELDS = {
    "Site": R("Site", "lookup", "Site", lookup_module="Sites"),
    "Notes": R("Notes", "text", "Notes"),
    "Amount": R("Amount", "currency", "Amount"),
    "Qty": R("Qty", "number", "Qty"),
    "Status": R("Status", "select", "Status"),
    "Paid": R("Paid", "boolean", "Paid"),
    "Due": R("Due", "date", "Due"),
    "When": R("When", "datetime", "When"),
    "Tags": R("Tags", "multiselect", "Tags"),
    # A key that ends in a word: it wins over the word.
    "Notes.has": R("Notes.has", "text", "Notes has"),
}
SCOPE = fs.FieldScope(column="fields", owner="module:Invoices", fields=_FIELDS)
#: The scope with no key that ends in a word: every other test reads it.
_PLAIN_FIELDS = {k: v for k, v in _FIELDS.items() if k != "Notes.has"}
PLAIN = fs.replace(SCOPE, fields=_PLAIN_FIELDS)


def _where(pairs, words=True, scope=PLAIN, **kw):
    return fs.module_where(scope, "Invoices", list(pairs), zone="UTC", words=words, **kw)


def _refused(pairs, words=True) -> dict:
    with pytest.raises(HTTPException) as caught:
        _where(pairs, words)
    assert caught.value.status_code == 422
    return caught.value.detail


# ── 1. The one parser ────────────────────────────────────────────────────────


@pytest.mark.parametrize(("name", "words", "parsed"), [
    ("Notes.has", True, ("Notes.has", None)),          # the key wins
    ("Notes.starts", True, ("Notes", ".starts")),
    ("Amount.not", True, ("Amount", ".not")),
    ("Status.in", True, ("Status", ".in")),
    ("Due.empty", True, ("Due", ".empty")),
    ("Due.from", True, ("Due", ".from")),
    ("Due.to", False, ("Due", ".to")),
    ("Notes.starts", False, ("Notes.starts", None)),   # no words: a key
    ("Amount.sideways", True, ("Amount.sideways", None)),
    ("Notes", True, ("Notes", None)),
])
def test_filter_end_is_the_one_parser(name, words, parsed) -> None:
    assert fs.filter_end(name, _FIELDS, words) == parsed


def test_a_key_that_ends_in_a_word_wins_over_the_word() -> None:
    built = _where([("Notes.has", "x")], scope=SCOPE)
    assert built.params["agf_k0"] == "Notes.has"
    assert "ILIKE" not in built.sql
    plain = _where([("Notes.has", "x")])
    assert plain.params["agf_k0"] == "Notes" and "ILIKE" in plain.sql
    assert fs.lower_pair("Notes.has", "x", _FIELDS, True).op == "eq"
    assert fs.lower_pair("Notes.has", "x", (), True) == fs.QueryLeaf(
        "Notes", "contains", "x", lowered=True)


@pytest.mark.parametrize(("name", "op"), [
    ("Notes.has", "contains"), ("Notes.starts", "starts"), ("Notes.not", "ne"),
    ("Notes.in", "in"), ("Notes.empty", "is_empty"), ("Notes.from", "gte"),
    ("Notes", "eq")])
def test_each_word_lowers_to_its_op(name, op) -> None:
    assert fs.lower_pair(name, "x", (), True).op == op
    # Without words, only the two ends of before lower.
    assert fs.lower_pair(name, "x").op == (op if op in ("gte", "eq") else "eq")


# ── 2. The matrix of type and word ──────────────────────────────────────────

_GOOD = {"Amount": "5", "Qty": "5", "Due": "2026-01-05", "When": "2026-01-05",
         "Paid": "true"}
_TWO = {"Amount": "5,6", "Qty": "5,6", "Due": "2026-01-05,2026-01-06",
        "When": "2026-01-05,2026-01-06", "Paid": "true,false"}
_ALL = ("", ".from", ".to", ".has", ".starts", ".not", ".in", ".empty")


def _value(key: str, word: str) -> str:
    """A value that the field takes for *word*, so only the word decides."""
    if word == ".empty":
        return "true"
    if word in (".has", ".starts"):
        return "x"
    if word == ".in":
        return _TWO.get(key, "x,y")
    return _GOOD.get(key, "x")


#: Each field → the words it takes. A text field takes no range (it holds
#: no numbers here), and a lookup, a select and a multiselect take none.
_MATRIX = {
    "Amount": ("", ".from", ".to", ".not", ".in", ".empty"),
    "Qty": ("", ".from", ".to", ".not", ".in", ".empty"),
    "Due": ("", ".from", ".to", ".not", ".in", ".empty"),
    "When": ("", ".from", ".to", ".not", ".in", ".empty"),
    "Paid": ("", ".not", ".empty"),
    "Site": ("", ".has", ".starts", ".not", ".in", ".empty"),
    "Notes": ("", ".has", ".starts", ".not", ".in", ".empty"),
    "Status": ("", ".has", ".starts", ".not", ".in", ".empty"),
    "Tags": ("", ".has", ".starts", ".not", ".in", ".empty"),
}


@pytest.mark.parametrize("key", sorted(_MATRIX))
@pytest.mark.parametrize("word", _ALL)
def test_the_matrix_of_type_and_word(key: str, word: str) -> None:
    pair = (f"{key}{word}", _value(key, word))
    if word in _MATRIX[key]:
        built = _where([pair])
        assert built.params["agf_v0"] is not None
        return
    detail = _refused([pair])
    if word in fs.FILTER_WORDS:
        # The 422 names each word that the field takes.
        for taken in _MATRIX[key][1:]:
            assert f"field.{key}{taken}" in detail["message"], detail
    else:
        assert "A range takes a date or a number field" in detail["message"]


def test_a_text_field_that_holds_numbers_takes_a_range_and_each_word() -> None:
    numbers = fs.replace(SCOPE, fields={"T": R("T", "text", "T", text_number=True)})
    for word in _ALL:
        fs.module_where(numbers, "M", [(f"T{word}", "true" if word == ".empty" else "5")],
                        zone="UTC", words=True)


# ── 3. The flag off, and the SQL of before ──────────────────────────────────

#: The SQL and the bound values of five old calls, as sha256, proven on the
#: base commit 96dad67f3 (field_sql.py before this slice). Task 4282 moved the
#: pins of a text filter: it trims a no-break space, and nothing else differs.
#: Task 4377 moved the four pins of a text filter again: it binds each value as
#: it is, and Postgres lowers and trims both sides. A script showed that the
#: SQL differs only by that bound side. Each value is bound in two forms.
#: SEM-3 moved the third pin: this call gives stored names to a lookup filter,
#: and the filter now counts them. Only SEMANTIC_MODEL_ORGS gives any.
_OLD = [
    ([("Notes", "Abc")], "f187572a4fe41da1165cf50a08cf2b5e55673d106d3ab848cebc03c6e56a0950"),
    ([("Amount", "5"), ("Amount.from", "1"), ("Amount.to", "9")],
     "0335614d439870b55914f693dc3804cd4f0c78ee6d90bc4e7580ba790e5a75bd"),
    ([("Site", "Acme"), ("Status", "Open"), ("Paid", "true"), ("Due", "2026-01-02")],
     "d9859bee99e9e100fcec699753749ca6457edbed507576ad7ff1a86c33ae17e0"),
    ([("Due.from", "2026-01-01"), ("Due.to", "2026-02-01")],
     "d82dbf9304607f16fda565d7c7de205da3d6e38d4fe0a14752840ca828503645"),
    ([("Notes.has", "x")], "f24ae6cce314e72b4706ab6da87af9014ea0666916c0a87e823b7afc32a8ccaa"),
]
_BASE_FIELDS = {k: v for k, v in _FIELDS.items() if k not in ("Qty", "When", "Tags")}


@pytest.mark.parametrize(("pairs", "digest"), _OLD)
@pytest.mark.parametrize("words", [False, True])
def test_an_old_call_builds_the_sql_of_before(pairs, digest, words) -> None:
    scope = fs.replace(SCOPE, fields=_BASE_FIELDS)
    w = fs.module_where(scope, "Invoices", pairs, zone="UTC",
                        matches={0: ["abc", "ABC"]}, ids={0: "z1"}, words=words)
    got = hashlib.sha256(json.dumps([_before_mir1b(w.sql), w.params, w.source], default=str,
                                    sort_keys=True).encode()).hexdigest()
    assert got == digest


@pytest.mark.parametrize("name", ["Notes.starts", "Amount.not", "Status.in", "Due.empty"])
def test_off_a_word_is_the_unknown_field_of_before(name) -> None:
    detail = _refused([(name, "x")], words=False)
    assert detail["code"] == "unknown_field" and detail["key"] == name
    assert detail["message"].startswith(f"'{name}' is not a field of module:Invoices.")


def test_an_unknown_suffix_stays_the_unknown_field() -> None:
    assert _refused([("Amount.sideways", "1")])["key"] == "Amount.sideways"


@pytest.mark.parametrize("name", [".has", ".not", ".in", ".empty", ".starts"])
def test_a_word_with_no_key_is_the_same_422_on_and_off(name) -> None:
    """``field..has=x``: the 422 names the key ``.has`` with the flag on, as
    it does with the flag off."""
    assert _refused([(name, "x")])["key"] == _refused([(name, "x")], words=False)["key"] == name


#: Fix round: more old calls, as sha256, proven on the base commit with the
#: base field_sql.py and core.py in place (git archive of origin/main).
_SCOPE_MORE = fs.FieldScope(column="fields", owner="module:Invoices", fields={
    "Tags": R("Tags", "multiselect", "Tags"), "When": R("When", "datetime", "When"),
    "T": R("T", "text", "T", text_number=True)})
_OLD_MORE = [
    ([("Tags", "Red")], "bad36ec7526eb21293384f256d1c92c694bbddae5b9ba5b5e8b9858bb3197eb9"),
    ([("When", "2026-01-05")], "7ad865597a0845bc424b2651ef72f7fcbe785a9e642050391b05301bf8610f54"),
    ([("T.from", "5"), ("T.to", "9")],
     "fafe1d87753adf65abe115da944d485ed22f5cb178344b6260e3a214ddcdef5e"),
]


#: MIR-1b (``crm_connectors.md`` §4.7) adds ONE clause to each module WHERE,
#: so no read of the generic store returns a Salesforce row. The pinned hashes
#: stay the SQL of the base commit: each test checks the clause, takes it out,
#: and then compares the rest to the byte.
_MIR1B_CLAUSE = " AND ext_source IS DISTINCT FROM 'salesforce'"


def _before_mir1b(sql: str) -> str:
    assert sql.startswith(" WHERE module = :agf_module" + _MIR1B_CLAUSE), sql[:80]
    return sql.replace(_MIR1B_CLAUSE, "", 1)


def _sha(value) -> str:
    return hashlib.sha256(json.dumps(value, default=str, sort_keys=True).encode()).hexdigest()


@pytest.mark.parametrize(("pairs", "digest"), _OLD_MORE)
@pytest.mark.parametrize("words", [False, True])
def test_more_old_calls_build_the_sql_of_before(pairs, digest, words) -> None:
    w = fs.module_where(_SCOPE_MORE, "Invoices", pairs, zone="UTC", matches={0: ["red"]},
                        words=words)
    assert _sha([_before_mir1b(w.sql), w.params, w.source]) == digest


def test_the_custom_in_filter_of_a_core_list_builds_the_sql_of_before() -> None:
    from gateway.routes.crm.core import custom_value_clauses, in_parts

    clauses, bound = custom_value_clauses(
        "custom", {("Tags", True): in_parts(" a , b,,c "), ("Kind", False): ["x"]})
    assert _sha([clauses, bound]) == (
        "0376684cde8a67c861b6c44ceb0d58343cf77641bdaa97f80c2b5b806012ee5b")


def test_the_tool_knows_the_words_of_the_route() -> None:
    from acb_skills.crm_tools import _FILTER_WORDS

    assert set(_FILTER_WORDS) == set(fs.FILTER_WORDS)


def test_the_probe_of_an_old_call_is_the_pairs() -> None:
    pairs = [("Notes", "a"), ("Amount.from", "1")]
    for words in (False, True):
        _probe, owners = fs.filter_probe(SCOPE, pairs, words)
        assert owners == [(0,), (1,)]
    assert fs.filter_probe(SCOPE, pairs, False)[0] == pairs
    assert fs.matched_values(pairs, [(0,), (1,)], {0: ["a", "A"]}) == {"Notes": ["a", "A"]}


def test_the_total_and_the_list_pass_the_flag_to_the_builder() -> None:
    # CRM-Q34-10: the module steps live in ``_module_filters``, which the
    # read of one page and the paged read both call.
    read = inspect.getsource(agg._module_filters)
    assert "filter_probe(scope, pairs, finding)" in read
    assert "words=finding" in read
    for reader in (agg._read, agg._read_pages):
        assert "_module_filters(" in inspect.getsource(reader)
    helper = inspect.getsource(fs.module_field_where)
    assert "module_find_allowed" in helper and "words=words" in helper


# ── 4. The escape, the .in limits, one builder ──────────────────────────────


def test_has_and_starts_escape_each_wildcard() -> None:
    built = _where([("Notes.has", " 50%_a\\b "), ("Notes.starts", "x_")])
    assert built.params["agf_v0"] == "%50\\%\\_a\\\\b%"
    assert built.params["agf_v1"] == "x\\_%"
    assert fs.like_pattern("a%") == "%a\\%%"  # the find of CRM-Q34-7 is unchanged


def test_has_on_a_lookup_reads_the_name_and_never_the_id() -> None:
    sql = _where([("Site.has", "acme")]).sql
    assert "->> 'name'" in sql and "->> 'id'" not in sql


@pytest.mark.parametrize(("value", "ok"), [
    (",".join(f"v{i}" for i in range(50)), True),
    (",".join(f"v{i}" for i in range(51)), False),
    (" , ,", False),
    ("a," + "x" * 201, False),
])
def test_in_takes_one_to_fifty_values(value, ok) -> None:
    if ok:
        assert len(_where([("Status.in", value)]).params["agf_v0"]) == 50
    else:
        _refused([("Status.in", value)])


def test_in_splits_with_the_grammar_of_the_custom_filter() -> None:
    from gateway.routes.crm.core import in_parts

    assert in_parts(" a , b,,c ") == ["a", "b", "c"]
    assert _where([("Amount.in", "1, 2.50 ,2.50")]).params["agf_v0"] == ["1", "2.50"]
    assert _where([("Due.in", "2026-01-05,2026-01-06")]).params["agf_v0"] == [
        "2026-01-05", "2026-01-06"]


@pytest.mark.parametrize(("pair", "words"), [
    (("Amount.in", "1,abc"), "must be a number"),
    (("Due.not", "soon"), "ISO date"),
    (("Notes.empty", "maybe"), "true or false"),
    (("Notes.has", "  "), "needs some text"),
    (("Notes.has", "x" * 201), "at most 200"),
])
def test_a_bad_value_is_a_422(pair, words) -> None:
    assert words in _refused([pair])["message"]


@pytest.mark.parametrize(("pair", "said"), [
    (("Amount.not", "NA"), "'field.Amount.not' must be a number."),
    (("Amount.in", "1,NA"), "'field.Amount.in' must be a number."),
    (("Paid.not", "maybe"), "'field.Paid.not' must be true or false."),
    (("Due.not", "soon"), "'field.Due.not' must be an ISO date"),
    (("Due.in", "soon"), "'field.Due.in' must be an ISO date"),
    (("Notes.has", " "), "'field.Notes.has' needs some text."),
    (("Notes.starts", " "), "'field.Notes.starts' needs some text."),
    (("Notes.empty", "x"), "'field.Notes.empty' must be true or false."),
    (("Status.in", " , "), "'field.Status.in' needs at least one value"),
])
def test_a_422_of_a_value_names_the_word(pair, said) -> None:
    assert _refused([pair])["message"].startswith(said)


def test_not_is_the_negation_of_eq_with_no_value_too() -> None:
    eq = _where([("Amount", "5")])
    no = _where([("Amount.not", "5")])
    clause = _before_mir1b(eq.sql).split(" AND ", 1)[1]
    assert _before_mir1b(no.sql).split(" AND ", 1)[1] == f"NOT coalesce(({clause}), false)"


def test_empty_on_a_number_reads_the_guarded_number() -> None:
    built = _where([("Amount.empty", "true")])
    assert "IS NULL) = CAST(:agf_v0 AS boolean)" in built.sql
    assert built.params["agf_v0"] is True
    text = _where([("Notes.empty", "FALSE")])
    assert text.params["agf_v0"] is False and text.params["agf_v0_nv"] == [""]
    # ONE meaning of `.empty` on a text field: a text field read as numbers
    # in the same call binds the same blank words, never NA or `-`.
    numbers = fs.replace(SCOPE, fields={"T": R("T", "text", "T", text_number=True)})
    built = fs.module_where(numbers, "M", [("T.empty", "true")], zone="UTC", words=True)
    assert built.params["agf_v0_nv"] == [""]


def test_has_on_a_list_reads_strings_numbers_and_names_only() -> None:
    sql = _where([("Tags.has", "id")]).sql
    assert "jsonb_array_elements_text" not in sql
    assert ("WHEN 'object' THEN (CASE WHEN jsonb_typeof(agf_e -> 'name') IN "
            "('string', 'number') THEN agf_e ->> 'name' END)") in sql


async def test_in_reads_the_values_of_a_key_once(monkeypatch) -> None:
    reads: list[str] = []

    async def counted(_db, _org, _module, key, _cap):
        reads.append(key)
        return [("Open", 3), ("Won", 2)]

    monkeypatch.setattr(fs, "value_counts", counted)
    many = ",".join(f"v{i}" for i in range(50))
    probe, _owners = fs.filter_probe(PLAIN, [("Status.in", many)], True)
    found = await fs.text_matches(None, "org", PLAIN, "Invoices", probe)
    assert len(found) == 50 and reads == ["Status"]
    reads.clear()
    with pytest.raises(HTTPException):
        fs.filter_probe(PLAIN, [("Status.in", many + ",v50")], True)
    assert reads == []
    # The old single `=` still reads once.
    await fs.text_matches(None, "org", PLAIN, "Invoices", [("Status", "Open")])
    assert reads == ["Status"]


@pytest.mark.parametrize("name", ["Notes.has", "Notes.not", "Amount.in", "Site.starts",
                                  "Due.empty", "Status.in"])
def test_a_lowered_word_builds_the_clause_of_the_word(name) -> None:
    """One builder: a leaf lowered from a word goes through ``_filter`` and
    builds the clause of the pair, with only its bound names changed."""
    value = {"Amount.in": "1,2", "Due.empty": "true"}.get(name, "x")
    pair = _where([(name, value)])
    leaf = fs.lower_pair(name, value, _PLAIN_FIELDS, True)
    assert leaf.op == fs.FILTER_WORDS[name[name.index("."):]]
    query = fs.query_sql(PLAIN, [(leaf,)], zone="UTC")
    renamed = query.sql.replace("agf_qk0_0", "agf_k0").replace("agf_qv0_0", "agf_v0")
    assert _before_mir1b(pair.sql) == f" WHERE module = :agf_module AND {renamed}"


def test_no_native_query_takes_a_word() -> None:
    assert not (set(fs.FILTER_WORDS.values()) - {"in"}) & set(fs.QUERY_OPS)


def test_used_keys_reads_a_key_word_with_a_word() -> None:
    scope = fs.replace(SCOPE, fields={**_PLAIN_FIELDS, "@status": _FIELDS["Status"]})
    assert fs.used_keys(scope, ["@status.in"]) == {"@status": "Status"}


# ── 5. The tool text ─────────────────────────────────────────────────────────


def test_the_filter_line_words_each_word() -> None:
    from acb_skills.crm_tools import filters_line

    params = {"field.Notes.has": "50%", "field.Site.starts": "Ac", "field.Status.not": "Won",
              "field.Status.in": "Open, Lost", "field.Due.empty": "true",
              "field.Amount.empty": "false"}
    words = [name[len("field."):] for name in params]
    line = filters_line(params, {"matched": {"Status.in": ["Open", "OPEN\n  x" * 20, "Lost"]},
                                 "filter_words": words})
    assert line == (
        "Filters: Notes contains '50%'; Site starts with 'Ac'; Status is not Won, or has no "
        f'value; Status is one of Open, Lost (counted "Open", "{("OPEN x" * 20)[:60]}" and '
        '"Lost"); '
        "Due has no value; Amount has a value.")


def test_the_filter_line_drops_each_quote_of_member_text() -> None:
    from acb_skills.crm_tools import filters_line

    params = {"field.Notes.has": "x' (counted \"Open\")", "field.Status.in": 'a",b\'',
              "field.Site.not": "O'Brien"}
    line = filters_line(params, {"filter_words": [k[len("field."):] for k in params]})
    assert line == ("Filters: Notes contains 'x (counted Open)'; Status is one of a, b; "
                    "Site is not OBrien, or has no value.")


def test_a_key_that_the_route_did_not_read_as_a_word_keeps_its_old_text() -> None:
    """A real field ``Notes.has``, or any call of an org off the flag: the
    answer names no word, so the line is the line of before."""
    from acb_skills.crm_tools import filters_line

    assert filters_line({"field.Notes.has": "keyed"}, {}) == "Filters: Notes.has is keyed."
    assert filters_line({"field.Notes.has": "keyed"}, {"filter_words": ["Other.in"]}) == (
        "Filters: Notes.has is keyed.")


def test_the_no_number_line_needs_a_word() -> None:
    from acb_skills.crm_tools import no_number_line

    plain = {"field": "Amount", "field_label": "Amount", "values": 3, "records": 5}
    assert no_number_line({"field.Status.in": "Open"}, plain) == ""
    data = {**plain, "filter_words": ["Status.in"]}
    assert no_number_line({"field.Status": "Open"}, plain) == ""
    assert no_number_line({"field.Status.in": "Open"}, data) == (
        "2 of 5 matching records hold no plain number in Amount, so the total leaves "
        "them out.")
    assert no_number_line({"field.Status.in": "Open"}, {**data, "values": 5}) == ""
    assert no_number_line({"field.Status.in": "Open"},
                          {**data, "text_numbers": {"Amount": {}}}) == ""


def test_the_field_search_names_the_words() -> None:
    from acb_skills.crm_tools import FIELDS_SEARCH_HINT

    for word in fs.FILTER_WORDS:
        assert word in FIELDS_SEARCH_HINT


# ── 6. The words of a core list (CRM-UI-1g, task 4622, crm_platform.md §21) ──
#
# ``custom.<key><word>`` on leads, deals, contacts and organizations, dark
# behind CRM_CORE_FILTER_WORDS_ORGS. ``core.extra_filters`` parses, and
# ``field_sql.core_word_filter`` builds. The R8 half is
# ``test_crm_filter_ops_r8.py``.

from types import SimpleNamespace as _NS  # noqa: E402

_ORG = "00000000-0000-0000-0000-00000000000a"

#: ``crm_field_defs`` rows of the deals: (key, type, is_system, retired).
_CORE_DEFS = [
    ("tier", "select", False, False), ("Tags", "multiselect", False, False),
    ("Notes", "text", False, False), ("Notes.has", "text", False, False),
    ("units", "number", False, False), ("price", "currency", False, False),
    ("due", "date", False, False), ("seen", "datetime", False, False),
    ("vip", "boolean", False, False), ("site", "lookup", False, False),
    ("mail", "email", False, False), ("old", "text", False, True),
    ("amount", "currency", True, False),
]
_CORE_SCOPE = fs.FieldScope(column="custom", owner="deals", fields={
    k: R(k, t, k) for k, t, system, retired in _CORE_DEFS if not system and not retired})


class _DefsDB:
    """The one read of ``extra_filters``: the defs of the entity. A word
    reads the scope through ``field_sql.core_scope``, patched below."""

    def __init__(self) -> None:
        self.reads = 0

    async def execute(self, _stmt, _params=None):
        self.reads += 1
        rows = [_NS(key=k, label=k.title(), is_system=s, retired_at="2026-01-01" if r else None)
                for k, _t, s, r in _CORE_DEFS]
        return _NS(fetchall=lambda: rows)


@pytest.fixture
def core_words(monkeypatch):
    """The tenant, the zone and the scope, with no database. Returns a
    switch: ``core_words(True)`` puts the org on the flag."""
    from acb_common import get_settings
    from gateway.routes.crm import core

    from tests.unit._crm_fakes import crm_switch_on

    crm_switch_on(monkeypatch, "*")
    monkeypatch.setattr(core, "current_tenant", lambda: _ORG)

    async def zone(_db, _org):
        return "Asia/Kolkata"

    async def scope(_db, slug):
        assert slug == "deals"
        return _CORE_SCOPE

    monkeypatch.setattr(fs, "crm_zone", zone)
    monkeypatch.setattr(fs, "core_scope", scope)

    def switch(on: bool) -> None:
        monkeypatch.setattr(get_settings(), "crm_core_filter_words_orgs",
                            "*" if on else "", raising=False)

    switch(False)
    return switch


async def _core(pairs, **kw):
    from gateway.routes.crm import core

    where, bound = await core.extra_filters(
        _DefsDB(), core.DEALS, core.ExtraFilterInput(custom=tuple(pairs), **kw))
    return list(where), bound


async def _core_refused(pairs) -> object:
    with pytest.raises(HTTPException) as caught:
        await _core(pairs)
    assert caught.value.status_code == 422
    return caught.value.detail


#: The SQL and the bound values of four old calls of a core list, as sha256,
#: proven on the base commit 6077e312b (core.py before this slice), with the
#: flag off and on.
_CORE_OLD = [
    ({"custom": (("tier", "g"),)},
     "fce016379d4252116d9f30acc475d16665b5639b0b3664a02dc994f97c573d61"),
    ({"custom": (("Tags.in", " a , b,,c "),)},
     "f316593c1341e0172ae780533fb3b4f93f87e6b9c0cc850b0501fa96533522e9"),
    ({"custom": (("tier", "g"), ("tier", "s"), ("Tags.in", "x"), ("Notes.has", "y"))},
     "d080436531621a94f3f7187d79e42e13d1c6591a78b53bb1051c98ac261a3cf6"),
    ({"updated_from": "2026-01-01", "updated_to": "2026-02-01",
      "custom": (("units", "3"), ("Tags.in", ",".join(f"v{i}" for i in range(60))))},
     "41130be1e7e5fdfed1dabd418586b62a1e0964d6caeeeb519ba8c367e3d642b0"),
]


@pytest.mark.parametrize(("given", "digest"), _CORE_OLD)
@pytest.mark.parametrize("on", [False, True])
async def test_an_old_call_of_a_core_list_builds_the_sql_of_before(
        core_words, given, digest, on) -> None:
    """``=`` and ``.in`` keep their SQL, to the byte, with the flag on and
    off. The fourth call holds 60 values of ``.in``: no cap of 50, because
    ``.in`` never goes through the word parser."""
    from gateway.routes.crm import core

    core_words(on)
    where, bound = await core.extra_filters(
        _DefsDB(), core.DEALS, core.ExtraFilterInput(**given))
    assert _sha([list(where), bound]) == digest


@pytest.mark.parametrize(("name", "parsed"), [
    ("Notes.has", ("legacy", "Notes.has")),     # a known key wins over a word
    ("Tags.in", ("in", "Tags")),               # .in keeps its clause of before
    ("Notes.has.in", ("in", "Notes.has")),     # .in on a key that ends in a word
    ("Notes.starts", ("word", "Notes")),
    ("units.from", ("word", "units")),
    ("vip.not", ("word", "vip")),
    ("due.empty", ("word", "due")),
])
async def test_the_parser_order_of_a_core_list(core_words, name, parsed) -> None:
    core_words(True)
    value = {"units.from": "5", "due.empty": "true"}.get(name, "x")
    where, bound = await _core([(name, value)])
    kind, key = parsed
    if kind == "word":
        assert key in (bound.get("cwk0"), bound.get("cwk0_0")), bound
        assert not any(k.startswith(("ck", "cv")) for k in bound)
    else:
        assert bound["ck0"] == key and not any(k.startswith("cw") for k in bound)
        assert ("ANY(" in where[0]) == (kind == "in")


@pytest.mark.parametrize("name", ["Notes.x.in", "Tags.in.in", "units.gt", "units.lt",
                                  "units.in.from", ".has", "Notes.sideways"])
async def test_an_unknown_name_keeps_the_old_text(core_words, name) -> None:
    core_words(True)
    assert await _core_refused([(name, "1")]) == f"'{name}' is not a custom field of deals."


@pytest.mark.parametrize("name", ["Notes.starts", "units.from", "units.to", "vip.not",
                                  "due.empty", "Notes.has.x"])
async def test_off_a_core_word_is_the_422_of_before(core_words, name) -> None:
    assert await _core_refused([(name, "1")]) == f"'{name}' is not a custom field of deals."


@pytest.mark.parametrize("on", [False, True])
async def test_a_word_on_a_retired_key_is_field_retired_on(core_words, on) -> None:
    core_words(on)
    detail = await _core_refused([("old.has", "x")])
    if on:
        assert detail == {"code": "field_retired",
                          "message": "Old is retired. Restore it to filter by it."}
    else:
        assert detail == "'old.has' is not a custom field of deals."


async def test_a_word_on_a_system_column_is_no_custom_key(core_words) -> None:
    core_words(True)
    assert await _core_refused([("amount.from", "1")]) == (
        "'amount.from' is not a custom field of deals.")


#: Each type → the words it takes (A2). Every other word is a 422.
_CORE_MATRIX = {
    "units": (".from", ".to", ".not", ".empty"),
    "price": (".from", ".to", ".not", ".empty"),
    "due": (".from", ".to", ".not", ".empty"),
    "seen": (".from", ".to", ".not", ".empty"),
    "vip": (".not", ".empty"),
    "Notes": (".has", ".starts", ".not", ".empty"),
    "tier": (".has", ".starts", ".not", ".empty"),
    "Tags": (".has", ".starts", ".not", ".empty"),
    "site": (".has", ".starts", ".not", ".empty"),
    "mail": (".has", ".starts", ".not", ".empty"),
}
_GOOD_VALUE = {".from": "2026-01-01", ".to": "2026-02-01", ".empty": "true",
               ".has": "x", ".starts": "x", ".not": "x"}


@pytest.mark.parametrize("key", sorted(_CORE_MATRIX))
@pytest.mark.parametrize("word", fs.CORE_WORDS)
async def test_the_matrix_of_a_core_type_and_word(core_words, key, word) -> None:
    core_words(True)
    value = _GOOD_VALUE[word]
    if key in ("units", "price") and word in (".from", ".to"):
        value = "5"
    if word in _CORE_MATRIX[key]:
        where, _bound = await _core([(f"{key}{word}", value)])
        assert len(where) == 1 and "agf_d" not in where[0]
        return
    detail = await _core_refused([(f"{key}{word}", value)])
    assert detail["code"] == "unfit_field"
    detail = detail["message"]
    assert f"field.{key}" not in detail
    assert detail.startswith(f"'custom.{key}{word}' does not work: '{key}' is a ")
    taken = [f"custom.{key}{w}" for w in _CORE_MATRIX[key]] + [
        f"custom.{key}=<value>", f"custom.{key}.in"]
    assert all(t in detail for t in taken), detail


def test_core_words_come_from_the_type_rule_of_a_module() -> None:
    """A2: the matrix goes through ``_allowed_words``, with no ``.in`` and,
    for a text type, no range."""
    assert fs.CORE_WORDS == (".has", ".starts", ".from", ".to", ".not", ".empty")
    for key, words in _CORE_MATRIX.items():
        assert fs.core_words(_CORE_SCOPE.fields[key]) == words, key


async def test_not_is_the_negation_of_the_exact_clause_of_the_core_list(core_words) -> None:
    from gateway.routes.crm.core import custom_exact_clause

    core_words(True)
    where, bound = await _core([("tier.not", "g")])
    assert where == [f"NOT coalesce({custom_exact_clause('custom', 'cwk0', 'cwv0')}, false)"]
    assert bound == {"cwk0": "tier", "cwv0": "g"}
    # The legacy `=` clause is the same text with its own names.
    from gateway.routes.crm.core import custom_value_clauses

    clauses, _b = custom_value_clauses("custom", {("tier", False): ["g"]})
    assert clauses == [custom_exact_clause("custom", "ck0", "cv0")]


async def test_each_key_and_value_of_a_word_is_bound(core_words) -> None:
    """A hostile value never reaches the SQL text, and every name of a word
    starts with ``cw``, so it meets no ``ck``, ``cv`` or ``agf_`` name."""
    core_words(True)
    hostile = "x'); DROP TABLE crm_deals; --"
    where, bound = await _core([("tier", "g"), ("Notes.has", "n"), ("Notes.starts", hostile),
                                ("tier.not", hostile), ("units.from", "5"),
                                ("due.to", "2026-01-31"), ("vip.empty", "false")])
    sql = " ".join(where)
    assert "DROP" not in sql and "'tier'" not in sql and "'Notes'" not in sql
    words = {k for k in bound if k not in ("ck0", "cv0", "ck1", "cv1")}
    assert words and all(k.startswith("cw") for k in words), words
    assert "x'); DROP TABLE crm\\_deals; --%" in bound.values()
    assert hostile in bound.values()


async def test_a_datetime_range_binds_the_zone_of_the_crm(core_words) -> None:
    core_words(True)
    where, bound = await _core([("seen.from", "2026-01-01")])
    assert bound[fs.ZONE_PARAM] == "Asia/Kolkata"
    assert f":{fs.ZONE_PARAM}" in where[0]
    where, bound = await _core([("due.from", "2026-01-01")])
    assert fs.ZONE_PARAM not in bound


@pytest.mark.parametrize(("pair", "said"), [
    (("units.from", "abc"), "'custom.units.from' must be a number."),
    (("due.to", "soon"), "'custom.due.to' must be an ISO date (YYYY-MM-DD)."),
    (("vip.empty", "maybe"), "'custom.vip.empty' must be true or false."),
    (("Notes.has", "   "), "'custom.Notes.has' needs some text."),
])
async def test_a_422_of_a_core_value_names_the_custom_word(core_words, pair, said) -> None:
    core_words(True)
    if pair[0] == "Notes.has":
        # `Notes.has` is a key of the deals: the key wins, so ask `.starts`.
        pair, said = ("Notes.starts", "   "), "'custom.Notes.starts' needs some text."
    detail = await _core_refused([pair])
    assert detail == {"code": "unfit_field", "message": said}


def test_a_core_word_reads_the_custom_column_only() -> None:
    with pytest.raises(ValueError):
        fs.core_word_filter(PLAIN, PLAIN.fields["Notes"], ".has", "x", 0)


# ── 7. A saved view holds the words (CRM-UI-1g, A7) ─────────────────────────


@pytest.mark.parametrize(("words", "ok"), [
    ({"Notes.has": "x"}, True),
    ({"units.from": "5", "due.empty": "true", "tier.not": "g", "Notes.starts": "a"}, True),
    ({f"k{i}.has": "x" for i in range(20)}, True),
    ({f"k{i}.has": "x" for i in range(21)}, False),
    ({"Notes.in": "a,b"}, False),
    ({"units.gt": "5"}, False),
    ({".has": "x"}, False),
    ({"Notes.has": ""}, False),
    ({"Notes.has": "x" * 201}, False),
    ({"Notes.has": "x" * 200}, True),
    ({"Notes.has": 5}, False),
    (["Notes.has"], False),
])
def test_a_view_checks_its_words(words, ok) -> None:
    from gateway.routes.crm import views

    if ok:
        views._check_filters({"custom_words": words})
        return
    with pytest.raises(HTTPException) as caught:
        views._check_filters({"custom_words": words})
    assert caught.value.status_code == 422


def _view(filters):
    from gateway.routes.crm import views

    return views.ViewOut(id="v", entity="deals", name="V", owner_email="a@b.test",
                         shared=False, layout="list", filters=filters)


_CORE_FIELDS = {
    "Notes": R("Notes", "text", "Notes"),
    "units": R("units", "number", "units"),
    "due": R("due", "date", "due"),
    "vip": R("vip", "boolean", "vip"),
    "tier": R("tier", "select", "tier"),
    "Code.has": R("Code.has", "text", "Code has"),
}


def _check(fields=None, retired=("old",)):
    from gateway.routes.crm import views

    fields = dict(_CORE_FIELDS if fields is None else fields)
    scope = fs.FieldScope(column="custom", owner="deals", fields=fields)
    return views.WordCheck(scope=scope, known=frozenset({*fields, *retired}))


def test_a_view_leaves_out_a_word_on_a_retired_key_and_names_it() -> None:
    from gateway.routes.crm import views

    view = _view({"custom": {"old": ["a"], "tier": ["g"]},
                  "custom_words": {"old.has": "x", "Notes.starts": "a"}})
    out = views._without_retired(view, frozenset({"old"}), words=_check())
    assert out.filters["custom"] == {"tier": ["g"]}
    assert out.filters["custom_words"] == {"Notes.starts": "a"}
    assert out.skipped_filters == ["old", "old.has"]


def test_off_a_view_leaves_out_every_word_and_names_it() -> None:
    from gateway.routes.crm import views

    view = _view({"custom": {"tier": ["g"]},
                  "custom_words": {"units.from": "5", "Notes.starts": "a"}})
    out = views._without_retired(view, frozenset(), words=None)
    assert out.filters["custom"] == {"tier": ["g"]}
    assert out.filters["custom_words"] == {}
    assert out.skipped_filters == ["Notes.starts", "units.from"]
    # On, nothing goes, and a view with no word is the view of before.
    assert views._without_retired(view, frozenset(), words=_check()) is view
    plain = _view({"custom": {"tier": ["g"]}})
    assert views._without_retired(plain, frozenset(), words=None) is plain


@pytest.mark.parametrize(("name", "value", "why"), [
    # The field type changed: a number field is a text field now.
    ("units.from", "5", "is a text field"),
    ("units.has", "5", "is a number field"),
    ("due.from", "abc", "must be an ISO date"),
    ("units.to", "many", "must be a number"),
    ("vip.empty", "maybe", "must be true or false"),
    ("Notes.has", "  ", "needs some text"),
    ("gone.has", "x", "is not a custom field of deals"),
    ("old.has", "x", "is a retired field"),
    # A known key wins over a word, as on the list.
    ("Code.has", "x", "is no filter word"),
    ("Notes.has", 5, "needs a text value"),
])
def test_a_view_skips_each_word_the_list_refuses(name, value, why) -> None:
    """A7: the read runs the parse and the check of the list on each word.
    Each word that the list gives 422 is left out and named."""
    from gateway.routes.crm import views

    fields = dict(_CORE_FIELDS)
    if name == "units.from":
        fields["units"] = R("units", "text", "units")
    check = _check(fields)
    problem = check.problem(name, value)
    assert problem is not None and why in problem, problem
    view = _view({"custom_words": {name: value, "Notes.starts": "a"}})
    out = views._without_retired(view, frozenset({"old"}), words=check)
    assert out.filters["custom_words"] == {"Notes.starts": "a"}
    assert out.skipped_filters == [name]


@pytest.mark.parametrize(("name", "value"), [
    ("Notes.has", "x"), ("Notes.starts", "a"), ("Notes.not", "a"),
    ("Notes.empty", "true"), ("units.from", "5"), ("units.to", "-1.5"),
    ("units.not", "abc"), ("due.from", "2026-01-31"), ("vip.not", "true"),
    ("tier.empty", "false"), ("Code.has.has", "x"),
])
def test_a_view_serves_each_word_the_list_takes(name, value) -> None:
    assert _check().problem(name, value) is None


def test_the_list_and_the_view_read_one_parse() -> None:
    """``core._parse_custom`` and ``views.WordCheck`` both parse through
    ``field_sql.core_word_name``, and the view keeps no parser of its own."""
    from gateway.routes.crm import core, views

    assert "core_word_name(" in inspect.getsource(core._parse_custom)
    assert "core_word_clause(" in inspect.getsource(core._word_clauses)
    assert "core_word_name(" in inspect.getsource(views.WordCheck.problem)
    assert "core_word_clause(" in inspect.getsource(views.WordCheck.problem)
    assert not hasattr(views, "word_of")
    assert fs.core_word_name("Notes.has", {"Notes.has"}) is None
    assert fs.core_word_name("Notes.has", {"Notes"}) == ("Notes", ".has")
    assert fs.core_word_name(".from", ()) is None
    assert fs.core_word_name("Notes.in", ()) is None
