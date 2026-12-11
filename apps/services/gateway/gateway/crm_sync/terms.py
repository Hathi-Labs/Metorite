"""The org's own words for its figures and its values (WS-53 §18.16 parts 4 and 6).

Spec: ``project-docs/specs/crm_platform.md`` §18.16.

PURE functions. This module reads no database and calls no model. The
route ``routes/crm/terms.py`` and the aggregate read the inputs and call it.

**Generic by construction (owner, 2026-10-19).** No org name, field name,
term or value lives here. A term matches the labels and the keys of the
org's own fields. A value alias comes from the org's own distinct values.
``tests/unit/test_crm_answer_consistency.py`` greps this file for the words
of the incident.

**A term (part 4).** A member says a figure in the org's words: a fee, a
billing or a charge with a short code before it. :func:`term_words` keeps the
words that tell one field from another and drops the general words of money
(:data:`GENERAL_WORDS`). :func:`candidates` gives the money fields of one
module whose label or key holds each such word, the most filled first. A
field that holds a tax part, or that the arithmetic marks as including GST,
is no candidate while another one is left.

**Who decides (the confidence rule).** In this order, the first wins:

1. an admin's answer of the term question;
2. a business rule that names the term and exactly one candidate;
3. the member's own pick (a proposal of the question);
4. the pick of another member, as the proposed org answer;
5. a single candidate.

With none of these, the term is open. The chat tool then reads a total for
each of the first candidates, and asks the member FIRST only when the
totals differ by more than :data:`CLOSE_SHARE` (``crm_tools``).

**A value alias (part 6).** A filter value with case or short-form variants
counts each of them. :func:`value_matches` takes the distinct values of the
field: the same value in another case, a short form that is the start of
exactly one longer value (3 letters or more), and the initials of a value of
two or more words.

**A link (SEM-2a).** :func:`link_field` maps a word of the model to the
stored key of one field. A wrong link is worse than a refusal, so only a
certain name links: the exact key, an admin's answer of the term, the key in
any case, or the folded label, in that order. Two or more fields at one of
these steps give each key and pick none. A near fit by the words of
:func:`_hit` is a suggestion only, which the caller can name in a refusal.
The caller passes only the fields that the member may use, and the caller
applies :func:`close` to the totals of two money fields. The word never goes
into the result.

**An identifier term (SEM-22).** The term ``tax_id`` names the one text
field of the companies that holds the tax id of a company. It is no money
term, so :func:`candidates` never offers it. :func:`tax_id_candidates` gives
the text fields whose label or key holds a word of :data:`TAX_ID_HINTS`.
These words only rank a field. The admin decides, and can pick any text
field of :func:`identifier_fields`. The answer lives in the same store as a
money term: ``term_answers`` of ``zoho:questions``, under the one id
:data:`TAX_ID_QUESTION`. So a second answer replaces the first, and one org
holds at most one certified field. :func:`certified_tax_id` is the one rule
of a certified key: the admin's answer, while it names a text field of the
companies that is still there.

**A term family (SEM-20c).** :func:`term_families` gives the term families
of an org (``semantic_model.md`` §10.13.6). Two entities are in one family
when ``catalogue.model_types`` gives each of them the same type id, in one
source or in two. The type id is the one key and the name of a family. A
family never takes a word of a source, and it holds source ids, entity keys
and the type id only. The caller reads the approved rows with
``semantic_model.read_approved_all`` in a session of ``tenant_session(org)``.
This module imports no ``gateway.db`` and no ``semantic_model``. Fence:
``tests/unit/test_connection_term_family.py``.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from gateway.crm_sync.catalogue import SUM_KEY_JOIN, UNMAPPED

#: The kind and the id prefix of a term question in the CRM-Q32 store.
KIND_TERM = "term"
TERM_PREFIX = "term:"
#: The cursor-row buckets of ``zoho:questions``: the terms that the chat
#: asked (question id → ``{"module", "word"}``), and an admin's answers
#: (question id → ``{"field"}``).
TERMS_BUCKET = "terms"
TERM_ANSWERS_BUCKET = "term_answers"
#: The bucket of the seeded value aliases: ``<Module>.<key>.<value>`` → the
#: list of the stored values that one filter value counts.
ALIASES_BUCKET = "aliases"

#: The share within which two totals read as one answer (owner, 2026-10-19).
#: Over it, two readings give materially different numbers, and the chat
#: asks first.
CLOSE_SHARE = 0.05
#: The most candidates of one term: the choices of its question.
MAX_CANDIDATES = 3
#: The longest slug of a term in a question id.
SLUG_MAX = 40

#: The field types that can hold a figure of money.
MONEY_TYPES: tuple[str, ...] = ("currency", "number")

#: The general words of money and of a period. They never tell one field
#: from another, so a term keeps only its other words.
GENERAL_WORDS = frozenset({
    "a", "an", "the", "of", "for", "and", "in", "on", "to", "per", "by", "with", "my",
    "our", "all", "total", "totals", "amount", "amounts", "value", "values", "sum",
    "charge", "charges", "charged", "fee", "fees", "billing", "billed", "bill", "bills",
    "invoice", "invoices", "invoiced", "revenue", "income", "earning", "earnings",
    "collection", "collections", "collected", "payment", "payments", "paid", "basic",
    "base", "net", "gross", "grand", "sub", "month", "monthly", "year", "yearly",
    "annual", "rs", "inr", "price", "cost", "costs", "money", "figure", "number",
})

#: The words of a tax part of an amount. A field that holds one is no
#: candidate while another candidate is left.
TAX_WORDS = frozenset({"gst", "cgst", "sgst", "igst", "utgst", "tds", "vat", "tax", "cess"})
#: The words of a field that holds a tax PART alone. A total "with tax"
#: stays beside the amount fields, so the arithmetic can compare the two.
TAX_PART_WORDS = TAX_WORDS - {"tax"}

_WORD = re.compile(r"[a-z0-9]+")
#: A key splits at "_" and at each change from lower case to upper case.
_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


def words(text: Any) -> list[str]:
    """The lower-case words of *text*, in order."""
    return _WORD.findall(_CAMEL.sub(" ", str(text or "")).lower())


def term_words(term: str) -> list[str]:
    """The words of *term* that tell one field from another. A term of
    general words only keeps them all, so it still matches."""
    found = list(dict.fromkeys(words(term)))
    kept = [w for w in found if w not in GENERAL_WORDS]
    return kept or found


def slug(term: str) -> str:
    """The slug of a term in a question id: its words, with "-"."""
    return "-".join(words(term))[:SLUG_MAX].strip("-")


def term_id(module: str, term: str) -> str:
    return f"{TERM_PREFIX}{module}:{slug(term)}"


def _hit(word: str, field_words: Sequence[str]) -> bool:
    """True when a field word is *word*, or starts with it and is at most 2
    letters longer (a short code and its plural or its letter of kind)."""
    return any(w == word or (len(word) >= 2 and w.startswith(word) and len(w) <= len(word) + 2)
               for w in field_words)


def _near_hit(word: str, field_words: Sequence[str]) -> bool:
    """:func:`_hit`, or the same for the word with no final "s". Only the
    ``near`` step of :func:`link_field` calls it, so it suggests and never
    links or ranks a candidate."""
    if _hit(word, field_words):
        return True
    return word.endswith("s") and len(word) > NEAR_MIN and _hit(word[:-1], field_words)


@dataclass(frozen=True)
class Candidate:
    key: str
    label: str
    fill: float | None = None
    evidence: tuple[str, ...] = ()


def _fill(fills: Mapping[str, float] | None, key: str) -> float | None:
    if not fills or key not in fills:
        return None
    try:
        return float(fills[key])
    except (TypeError, ValueError):
        return None


def candidates(fields: Sequence[Any], fills: Mapping[str, float] | None, term: str,
               evidence: Mapping[str, Sequence[str]] | None = None) -> list[Candidate]:
    """The money fields of one module that *term* names, the most filled
    first, at most :data:`MAX_CANDIDATES`. *fields* have ``key``, ``label``
    and ``type``. A field with no value is never one. A tax part, and a
    field that the arithmetic marks as including GST, drop while another
    candidate is left."""
    wanted = term_words(term)
    if not wanted:
        return []
    found: list[Candidate] = []
    for f in fields:
        if str(getattr(f, "type", "")) not in MONEY_TYPES:
            continue
        key, label = str(getattr(f, "key", "")), str(getattr(f, "label", "") or "")
        fw = list(dict.fromkeys([*words(label), *words(key)]))
        if not all(_hit(w, fw) for w in wanted):
            continue
        fill = _fill(fills, key)
        if fill is not None and fill <= 0:
            continue
        found.append(Candidate(key=key, label=label or key, fill=fill,
                               evidence=tuple((evidence or {}).get(key, ()))))
    plain = [c for c in found if not (TAX_WORDS & set(words(c.label)) | TAX_WORDS
                                      & set(words(c.key)))
             and "includes_gst" not in c.evidence]
    pool = plain or found
    pool.sort(key=lambda c: (-(c.fill if c.fill is not None else 0.0), c.key))
    return pool[:MAX_CANDIDATES]


def _norm(text: Any) -> str:
    return " ".join(words(text))


def rule_pick(rules: Sequence[str], term: str, cands: Sequence[Candidate]) -> str | None:
    """The key of the one candidate that a business rule names for *term*,
    or None. The rule must hold each word of the term, and the label or the
    key of exactly one candidate. A rule reads ASCII words only, so it
    decides no term that :func:`_plain_term` refuses."""
    if not _plain_term(term.strip()):
        return None
    wanted = term_words(term)
    for rule in rules:
        said = _norm(rule)
        if not all(re.search(rf"\b{re.escape(w)}\b", said) for w in wanted):
            continue
        named = [c.key for c in cands
                 if (_norm(c.label) and re.search(rf"\b{re.escape(_norm(c.label))}\b", said))
                 or re.search(rf"\b{re.escape(_norm(c.key))}\b", said)]
        if len(set(named)) == 1:
            return named[0]
    return None


@dataclass(frozen=True)
class Pick:
    """What decides a term: ``by`` is ``admin``, ``rule``, ``me``,
    ``member``, ``single`` or None (open), and ``field`` the key."""

    by: str | None
    field: str | None
    cands: tuple[Candidate, ...] = ()
    why: str = ""


#: What a note says for each way that a term was decided.
WHY: Mapping[str, str] = {
    "admin": "a CRM admin set it",
    "rule": "a business rule names it",
    "me": "you chose it",
    "member": "a member chose it, and a CRM admin can confirm it",
    "single": "it is the only field that matches",
    "close": "the matching fields give totals within 5% of each other",
}


def decide(cands: Sequence[Candidate], *, answer: str | None = None,
           rules: Sequence[str] = (), term: str = "",
           mine: str | None = None, others: Sequence[str] = ()) -> Pick:
    """Who decides the term, in the order of the module docstring. A pick
    that names no candidate is ignored, so a gone field never decides."""
    keys = {c.key for c in cands}
    cands_t = tuple(cands)
    if answer in keys:
        return Pick("admin", answer, cands_t, WHY["admin"])
    ruled = rule_pick(rules, term, cands)
    if ruled is not None:
        return Pick("rule", ruled, cands_t, WHY["rule"])
    if mine in keys:
        return Pick("me", mine, cands_t, WHY["me"])
    for other in reversed(list(others)):
        if other in keys:
            return Pick("member", other, cands_t, WHY["member"])
    if len(cands) == 1:
        return Pick("single", cands[0].key, cands_t, WHY["single"])
    return Pick(None, None, cands_t, "")


def close(totals: Sequence[float | None]) -> bool:
    """True when each total is within :data:`CLOSE_SHARE` of the largest."""
    found = [abs(float(t)) for t in totals if t is not None]
    if len(found) < 2:
        return True
    top = max(found)
    return top == 0 or (top - min(found)) <= CLOSE_SHARE * top


# ── Value aliases (part 6) ──────────────────────────────────────────────────

#: The shortest short form that counts as the start of a longer value.
SHORT_MIN = 3
#: The longest value that reads as a code when it is asked for itself.
SHORT_MAX = 4


def _initials(text: str) -> str:
    parts = text.split()
    return "".join(p[0] for p in parts) if len(parts) >= 2 else ""


def _expands(short: str, long: str) -> bool:
    """True when *short* is a short form of *long*: its start (3 letters or
    more, no space, and no letter cut from its marks), or the initials of a
    value of two or more words. :func:`value_matches` gives it the
    :func:`_plain` words of both."""
    if short == long or not short or " " in short:
        return False
    if (_letters(short) >= SHORT_MIN and long.startswith(short)
            and not _is_mark(long[len(short)])):
        return True
    return _letters(short) >= 2 and short == _initials(long)


def _value_words(text: Any) -> str:
    """The words of a stored value in any script: letters, digits and the
    combining marks that follow them, in lower case, with one space between
    them. A mark with no letter or digit before it is dropped, so a symbol
    with an emoji selector is no word. :func:`words` keeps only a-z and 0-9,
    so it reads each value of another script as the same empty value, and
    :func:`value_matches` would count them all (task 4280). A symbol that
    changes a meaning stays (task 4282): each of :data:`MEANING_MARKS` as a
    word of its own, and a minus that leads a number, with no letter and no
    digit before it. So "A+", "C#" and "-5" are not "A", "C" and "5", while
    "North+South" is "North + South" and "Area-6" is "Area 6"."""
    text = _fold_case(_CAMEL.sub(" ", unicodedata.normalize("NFC", str(text or ""))))
    # A lower-case letter can come apart, so the marks join it once more.
    text = unicodedata.normalize("NFC", text)
    kept: list[str] = []
    named = False  # a letter or a digit stands before
    for i, ch in enumerate(text):
        before = kept[-1] if kept else " "
        if ch.isalnum() or (_is_mark(ch) and before != " "):
            kept.append(ch)
            named = True
        elif ch in MEANING_MARKS:
            kept += [" ", ch, " "]
        elif ch in _MINUS and not named and text[i + 1:i + 2].isdigit():
            kept.append("-")
        else:
            kept.append(" ")
    return " ".join("".join(kept).split())


#: The symbols that a filter value never loses (task 4282).
MEANING_MARKS = ("+", "#")
#: The hyphen and the minus sign, which are a sign before a number.
_MINUS = ("-", "\u2212")


def _meaning(text: str) -> list[str]:
    """The meaning marks and the signs of the words of a value, in order. A
    short form must hold the same ones as the value that it stands for."""
    return [ch for ch in text if ch in MEANING_MARKS or ch == "-"]


def _plain(text: str) -> str:
    """The words of a value with no meaning mark and no sign. Which value a
    short form stands for is read from these, so a value with a mark still
    makes a short form ambiguous."""
    return " ".join(w.lstrip("-") for w in text.split() if w not in MEANING_MARKS)


def _is_mark(ch: str) -> bool:
    """True for a combining mark that is part of a letter. An emoji selector
    (U+FE00 to U+FE0F) and an enclosing mark are not."""
    category = unicodedata.category(ch)
    return category in ("Mn", "Mc") and not 0xFE00 <= ord(ch) <= 0xFE0F


def _letters(text: str) -> int:
    """The count of the letters and digits of *text*. A combining mark is no
    letter, so it never makes a short form long enough."""
    return sum(1 for ch in text if ch.isalnum())


@dataclass(frozen=True)
class ValueIndex:
    """The stored values of one field, folded once for each filter value of a
    call. ``ordered`` holds the values, the most records first. ``norm`` maps
    a value to its words, ``plain`` a word class to its words with no meaning
    mark, and ``names`` holds each of those once. ``complete`` is False when
    the read of the values was cut."""

    ordered: tuple[str, ...]
    norm: Mapping[str, str]
    classes: tuple[str, ...]
    plain: Mapping[str, str]
    names: tuple[str, ...]
    complete: bool = True


def value_index(distinct: Sequence[tuple[str, int]], *, complete: bool = True) -> ValueIndex:
    """The :class:`ValueIndex` of *distinct*, ``(value, records)`` pairs."""
    ordered = tuple(v for v, _n in sorted(distinct, key=lambda d: (-d[1], d[0])))
    norm = {v: _value_words(v) for v in ordered}
    classes = tuple(sorted(set(norm.values())))
    plain = {c: _plain(c) for c in classes}
    return ValueIndex(ordered, norm, classes, plain, tuple(sorted(set(plain.values()))),
                      complete)


def value_matches(asked: str, distinct: Sequence[tuple[str, int]] | ValueIndex) -> list[str]:
    """The stored values that the filter value *asked* counts, the most
    records first: each value equal to it in another case, and each short
    form of it. A short form counts only when it is the short form of ONE
    longer value, so a code that two values share counts for neither. It
    also holds the same meaning marks as that value (task 4282). With
    no stored value like it, or with no letter and no digit in *asked*, the
    list holds *asked* alone. A value of any script keeps its letters
    (:func:`_value_words`).

    The short forms need EVERY stored value: one value that is not read can
    be a second owner. So a cut read (``ValueIndex.complete`` False) counts
    only the values equal to *asked*, and no short form (task 4339)."""
    index = distinct if isinstance(distinct, ValueIndex) else value_index(distinct)
    norm, classes, plain, names = index.norm, index.classes, index.plain, index.names
    target = _value_words(asked)
    if not _letters(target):
        return [asked]
    if not index.complete:
        return [v for v in index.ordered if norm[v] == target] or [asked]
    word = _plain(target)
    longer = [n for n in names if _expands(word, n)]
    # SHORT_MAX counts every character, marks too: counted by letters, a short
    # name of another script reads as a code and takes a longer name.
    if len(longer) == 1 and (word not in names or len(word) <= SHORT_MAX):
        # A code asked for reads the one value that it stands for. A whole
        # value that starts a longer one keeps itself.
        same = [c for c in classes
                if plain[c] == longer[0] and _meaning(c) == _meaning(target)]
        if len(same) == 1:
            target = same[0]
    word = _plain(target)

    def short_of(c: str) -> bool:
        owners = [n for n in names if _expands(plain[c], n)]
        return owners == [word] and _meaning(c) == _meaning(target)

    # `short_of` reads each name, so it runs only for a short form of `word`.
    kept = {c for c in classes
            if c == target or (_expands(plain[c], word) and short_of(c))}
    found = [v for v in index.ordered if norm[v] in kept]
    return found or [asked]


def value_key(value: Any) -> str:
    """What makes two values of a free-text field ONE value (CRX 2b, task
    6056): the words of :func:`_value_words` with the spaces left out, so a
    value in another case, with another space or with another mark is the same
    one. A space between two digits stays, because "Hall 1 2" is not "Hall
    12". A value with no letter and no digit matches only itself, as in
    :func:`value_matches`. An empty value gives an empty key."""
    folded = _value_words(value)
    if _letters(folded):
        return _GAP.sub("", folded)
    mark = " ".join(_fold_case(str(value or "")).split())
    return f"= {mark}" if mark else ""


def stands_for(asked: str, names: Sequence[str]) -> str | None:
    """The ONE name of *names* that the short form *asked* stands for, by the
    rule of a short form in :func:`value_matches`, or None (CRX 2b)."""
    word = _value_words(asked)
    found = [n for n in names
             if _expands(_plain(word), _plain(_value_words(n)))
             and _meaning(_value_words(n)) == _meaning(word)]
    return found[0] if len(found) == 1 else None


# ── A record name in part (WS-SEM SEM-3) ───────────────────────────────────

@dataclass(frozen=True)
class NameBinding:
    """What a record name in a filter stands for. *bound* holds the stored
    spellings of ONE name. *fit* holds one spelling of each name that the
    words may mean, when the server cannot be sure of one. *complete* is
    False when the read of the stored names was cut."""

    bound: tuple[str, ...] = ()
    fit: tuple[str, ...] = ()
    complete: bool = True


#: A capital that starts a word inside a name: "PhonePe". A digit before a
#: capital splits no word, so "Plot 1A" keeps "1a".
_NAME_CAMEL = re.compile(r"(?<=[a-z])(?=[A-Z])")

def _name_form(words: str) -> str:
    """The words of a name as :func:`name_binding` compares them: no meaning
    mark, and a run of one-letter words as one word, so "R.K." reads as
    "RK". A mark ends a run."""
    out: list[str] = []
    joins = False
    for raw in words.split():
        if raw in MEANING_MARKS:
            joins = False
            continue
        part = raw.lstrip("-")
        one = len(part) == 1 and part.isalpha()
        if one and joins:
            out[-1] += part
        else:
            out.append(part)
        joins = one
    return " ".join(out)


def _fold_case(text: str) -> str:
    """*text* in NFC and lower case, as Postgres lowers it for the read of
    the names: a final sigma reads as a sigma, and the Turkish capital I with
    a dot as "i", in either spelling. No letter becomes another letter, so
    "\u00df" stays itself. NFC comes first, so a split capital I is one
    letter before its case goes."""
    text = unicodedata.normalize("NFC", text).replace("\u0130", "i").lower()
    return text.replace("i\u0307", "i").replace("\u03c2", "\u03c3")


def _name_forms(text: str) -> set[str]:
    """Both readings of the letter case of a name: "PhonePe" as one word, and
    as "Phone Pe"."""
    return {_name_form(_value_words(_fold_case(spelled)))
            for spelled in (text, _NAME_CAMEL.sub(" ", text))}


def _name_key(text: str) -> tuple[str, tuple[str, ...]]:
    """What makes two stored names ONE name: the same words in any case, with
    any punctuation, and the same meaning marks. A space between two words of
    two letters or more stays, so "Vivek Anand" is not "Vivekanand"."""
    words = _value_words(_fold_case(text))
    return _name_form(words), tuple(_meaning(words))


#: Each space of a name form that does not stand between two digits.
_GAP = re.compile(r"(?<![0-9]) | (?![0-9])")


def _spans(word: str, name: str) -> bool:
    """True when *name* starts with the letters of *word* with the gaps left
    out: "hitech" and "Hi-Tech", "sai ram" and "Sairam". Such a name is a
    question, and it never binds by this. A number is never cut."""
    word, name = _GAP.sub("", word), _GAP.sub("", name)
    if _letters(word) < SHORT_MIN or not name.startswith(word):
        return False
    return not (word[-1].isdigit() and name[len(word):][:1].isdigit())


def name_words(asked: Any) -> list[str]:
    """The words of *asked* with no letter case split. The caller narrows its
    read of the stored names with them."""
    return _name_form(_value_words(_fold_case(str(asked or "")))).split()


def _starts_name(word: str, name: str) -> bool:
    """True when *name* starts with *word*, as its first words or as a short
    form. A number is never cut: "Plot 1" starts no "Plot 10", no "Plot 1A",
    no "Plot 1-A" and no "Plot 1 2"."""
    if name.startswith(word) and len(name) > len(word):
        rest = name[len(word)]
        if word[-1].isdigit():
            after = name[len(word):].split()
            if rest != " " or (after and (len(after[0]) == 1 or after[0].isdigit())):
                return False
        if rest == " " or (_letters(word) >= SHORT_MIN and not _is_mark(rest)):
            return True
    return " " not in word and _letters(word) >= 2 and word == _initials(name)


def name_binding(asked: Any, names: Sequence[str], *, complete: bool = True) -> NameBinding:
    """The ONE stored name that the filter value *asked* means (semantic
    model §5 step 4).

    * The same name in another case, with other spaces or punctuation, binds
      each such spelling (:func:`_name_key`). An exact name binds alone.
    * Else the one stored name that starts with the words, or has them as its
      initials, binds. Its meaning marks must match.
    * Two or more names that hold the words give ``fit`` and bind nothing.
      So does one name that holds a word only in its middle, and each cut
      read. Two different records of the org never share one total.
    * A name that differs from the words by a gap inside a word
      (:func:`_spans`) also holds them, so "hitech" asks between "Hi-Tech"
      and "Hitech".

    No name that holds the words gives an empty answer."""
    said = str(asked or "")
    key = _name_key(said)
    if not _letters(key[0]):
        return NameBinding()
    classes: dict[tuple[str, tuple[str, ...]], list[str]] = {}
    for name in names:
        classes.setdefault(_name_key(name), []).append(name)
    if key in classes:
        return NameBinding(bound=tuple(classes[key]), complete=complete)
    asks = {form for form in _name_forms(said) if form}
    holds: list[tuple[str, tuple[str, ...]]] = []
    leads: set[tuple[str, tuple[str, ...]]] = set()
    for found, members in classes.items():
        forms = {form for member in members for form in _name_forms(member) if form}
        if any(a == n or _starts_name(a, n) for a in asks for n in forms):
            leads.add(found)
            holds.append(found)
        elif any(set(a.split()) <= set(n.split()) or _spans(a, n)
                 for a in asks for n in forms):
            holds.append(found)
    if complete and len(holds) == 1 and holds[0] in leads and holds[0][1] == key[1]:
        return NameBinding(bound=tuple(classes[holds[0]]))
    return NameBinding(fit=tuple(classes[c][0] for c in holds), complete=complete)


@dataclass
class TermState:
    """The term buckets of ``zoho:questions``."""

    asked: dict[str, dict[str, str]] = field(default_factory=dict)
    answers: dict[str, str] = field(default_factory=dict)


def term_state(state: Mapping[str, Any] | None) -> TermState:
    """The asked terms and the admin's answers in a cursor state. An entry
    that does not parse is left out."""
    out = TermState()
    raw = (state or {}).get(TERMS_BUCKET)
    for qid, entry in (raw.items() if isinstance(raw, Mapping) else ()):
        if (isinstance(entry, Mapping) and str(qid).startswith(TERM_PREFIX)
                and isinstance(entry.get("module"), str) and isinstance(entry.get("word"), str)):
            out.asked[str(qid)] = {"module": entry["module"], "word": entry["word"]}
    raw = (state or {}).get(TERM_ANSWERS_BUCKET)
    for qid, entry in (raw.items() if isinstance(raw, Mapping) else ()):
        value = entry.get("field") if isinstance(entry, Mapping) else None
        if isinstance(value, str) and value:
            out.answers[str(qid)] = value
    return out


def alias_lines(state: Mapping[str, Any] | None) -> list[tuple[str, str, list[str]]]:
    """The seeded aliases in a cursor state: ``(Module.key, value, values)``."""
    raw = (state or {}).get(ALIASES_BUCKET)
    out = []
    for name, values in (raw.items() if isinstance(raw, Mapping) else ()):
        if isinstance(values, list) and len(values) > 1 and all(isinstance(v, str) for v in values):
            head, _sep, value = str(name).rpartition(".")
            out.append((head, value, list(values)))
    return out


# ── The link of a word to a field (SEM-2a) ──────────────────────────────────

#: The longest word that :func:`link_field` reads. The route
#: ``routes/crm/terms.py`` takes a term of the same length (its own
#: ``TERM_MAX``), and ``tests/unit/test_crm_query_link.py`` checks that the
#: two agree. This module imports no route, so it keeps its own copy.
TERM_MAX = 80
#: The first character of a key word of a module scope (``@amount``). A
#: stored key never starts with it.
KEY_WORD_MARK = "@"
#: The steps of :func:`link_field` that link a field, in the order of the
#: ladder. Each is a certain name. The ``near`` step only suggests.
LINK_STEPS: tuple[str, ...] = ("exact", "term", "case", "label")
#: The shortest word that the ``near`` step reads. A shorter word ("in",
#: "id", "no") is part of too many field names to suggest one.
NEAR_MIN = 3
#: The word that ``%`` reads as in a folded label, so "GST %" and
#: "GST Amount" fold apart, and "gst" folds to neither.
PERCENT_WORD = "percent"


@dataclass(frozen=True)
class Link:
    """What :func:`link_field` found for one word.

    ``keys`` holds stored field keys only, never the word: none, one, or up
    to :data:`MAX_CANDIDATES`. ``step`` names the step that decided:
    ``exact``, ``term``, ``case`` or ``label`` for one field (a link),
    ``ambiguous`` for two or more fields at one of those steps, ``near`` for
    the fields that the words of the word fit (a suggestion), ``none`` for
    no field, and ``passthrough`` for a key word or a sum of keys that the
    caller reads on its old path.

    ``linked`` is True only for a link (:data:`LINK_STEPS`). Only then may
    the caller run the key. The keys of ``ambiguous`` and ``near`` are for
    the caller to name, never to run. ``more`` counts the further fields of
    the deciding step past the keys, so a caller reads ``more > 0`` as
    "possibly more". ``money`` is a hint: True when each key is a field of
    :data:`MONEY_TYPES`. SEM-2b decides the money rule of :func:`close` from
    the measure types of the aggregate, without ``percent``."""

    keys: tuple[str, ...] = ()
    step: str = "none"
    money: bool = False
    linked: bool = False
    more: int = 0


def _keeps(ch: str) -> bool:
    """True for a character that says what a label holds, or what a filter
    asks, so :func:`_fold` keeps it. "Customer #" is not "Customer", "$" is
    not "₹", and "region !=" or "amount >" is no name of a field. ``+`` is
    left out: a word that holds it is a sum, which :func:`link_field` passes
    through, and a label may hold it."""
    if ch in "#!^*":
        return True
    category = unicodedata.category(ch)
    return category == "Sc" or (category == "Sm" and ch != SUM_KEY_JOIN)


#: The characters between two digits: "1.2", "1,5", "1/5" and "1 5" are not
#: the number "12" or "15".
_BETWEEN_DIGITS = re.compile(r"(?<=\d)[\W_]+(?=\d)")
#: A point before a number with no digit before it, and a sign before a
#: number: ".5" is not "5", and "-2" is not "2". A dash after a letter
#: ("Phase-2") is no sign.
_BEFORE_NUMBER = re.compile(r"(?<!\d)[.,](?=\d)|(?<![^\s(\[])[-\u2212\u2013\u2014\u00b1](?=[.,]?\d)")


def _number_mark(found: re.Match[str]) -> str:
    """The mark of the characters between two digits. A space and ``_`` read
    as one separator, and each other character keeps its own."""
    kept = "".join(f"{ord(ch):x}" for ch in found.group() if ch != "_" and not ch.isspace())
    return f" numsep{kept or 'sp'} "


def _fold(text: Any) -> str:
    """A label in one form: lower case in NFC, with each character that is not a
    letter, a digit or a combining mark dropped (the variation selectors
    U+FE00 to U+FE0F too). A combining vowel sign stays, so two words of an
    Indic script stay apart. ``%`` reads as :data:`PERCENT_WORD` first. A
    :func:`_keeps` character and a dash at either end stay too, and so do a
    sign or a point before a number and what stands between two digits. This
    module imports no route, so it keeps its own copy of the rule."""
    text = str(text or "").replace("%", f" {PERCENT_WORD} ")
    text = unicodedata.normalize("NFC", text.lower()).strip()
    # A dash at an end reads as "not" or as a sign: "-region" is not "region".
    ends = (text[:1], text[-1:])
    text = _BETWEEN_DIGITS.sub(_number_mark, text)
    text = _BEFORE_NUMBER.sub(lambda m: f" numpre{ord(m.group()):x} ", text)
    text = "".join(f" sym{ord(ch):x} " if _keeps(ch) else ch for ch in text)
    marks = ["" if not e or unicodedata.category(e) != "Pd" else "symdash" for e in ends]
    text = f"{marks[0]}{text}{marks[1]}"
    return "".join(ch for ch in text
                   if ch.isalnum()
                   or (unicodedata.category(ch).startswith("M") and not 0xFE00 <= ord(ch) <= 0xFE0F))


def _own_term(word: str) -> bool:
    """True when the term question of *word* belongs to *word* alone. Its
    slug must be shorter than :data:`SLUG_MAX`, because the slug is cut there,
    and two long words can share one cut slug. A word with ``%`` or a mark of
    punctuation that the fold keeps apart from the slug is refused, because
    "gst %" must not read the answer of "gst". :func:`words` must keep each
    letter and digit of it, because it drops a letter that is not ASCII, and
    then "<other script> fee" reads the answer of "fee"."""
    return len("-".join(words(word))) < SLUG_MAX and _plain_term(word)


def _plain_term(word: str) -> bool:
    """True when :func:`words` keeps all that tells *word* apart: each letter
    and digit, and each mark that :func:`_fold` keeps. So "gst %" and
    "<other script> fee" are not plain."""
    return (not any(ch.isalnum() and not ch.isascii() for ch in word)
            and _fold(word) == "".join(words(word)))


def term_answer(answers: Mapping[str, str] | None, module: str, word: str) -> str | None:
    """The field that an admin set for *word* in *module*, as the term step of
    :func:`link_field` reads it, or None. A word that :func:`_own_term`
    refuses reads no answer."""
    trimmed = word.strip()
    if not (module and answers and words(trimmed) and _own_term(trimmed)):
        return None
    return answers.get(term_id(module, trimmed))


def same_term(asked: str | None, word: str) -> bool:
    """True when *word* is the word that the admin was asked about. One term id
    holds many words ("gst" and "gst %", "slab 1.5" and "slab 1-5"), so an
    answer decides only the word of its question, after :func:`_fold`."""
    return bool(asked) and _fold(str(asked).strip()) == _fold(word.strip())


def _stored(fields: Iterable[Any]) -> list[tuple[str, str, str]]:
    """``(key, label, type)`` of each stored field, once for each key, in the
    order of *fields*. A key word (``@amount``) and a sum of keys are aliases
    of stored fields, so they are left out. A field with no label reads its
    key as its label."""
    out: dict[str, tuple[str, str, str]] = {}
    for f in fields:
        key = str(getattr(f, "key", "") or "")
        if not key or key in out or key.startswith(KEY_WORD_MARK) or SUM_KEY_JOIN in key:
            continue
        label = str(getattr(f, "label", "") or "") or key
        out[key] = (key, label, str(getattr(f, "type", "") or ""))
    return list(out.values())


def _link(found: Sequence[tuple[str, str, str]], step: str) -> Link:
    """The result of the fields that one step found. At a step of
    :data:`LINK_STEPS`, one field is the link, and two or more give
    ``ambiguous``. The ``near`` step never links. At most
    :data:`MAX_CANDIDATES` keys show, and ``more`` counts the rest."""
    if len(found) > 1 and step in LINK_STEPS:
        step = "ambiguous"
    shown = found[:MAX_CANDIDATES]
    return Link(keys=tuple(k for k, _label, _type in shown), step=step,
                money=all(t in MONEY_TYPES for _key, _label, t in shown),
                linked=step in LINK_STEPS, more=len(found) - len(shown))


def link_field(fields: Iterable[Any], word: str, *, module: str = "",
               answers: Mapping[str, str] | None = None,
               fills: Mapping[str, float] | None = None,
               evidence: Mapping[str, Sequence[str]] | None = None) -> Link:
    """The stored field that *word* names, or the fields it can mean.

    *fields* have ``key``, ``label`` and ``type``, as :func:`candidates`
    reads them. The caller passes only the fields that the member may use, so
    a hidden field is a target only when the caller passes it. This function
    reads no ``visible`` flag.

    A key word (it starts with ``@``) and a sum of keys (it holds ``+``) give
    ``passthrough``, and the caller keeps its old path. A word longer than
    :data:`TERM_MAX`, or with no letter and no digit, gives ``none``. Then the
    first step that finds a field decides:

    1. ``exact``: the stored key;
    2. ``term``: the admin's answer of the term question of *word* in
       *module*, first as in :func:`decide`: the answer counts only when its
       field is one of :func:`candidates` of *word* (*fills* is the fill of
       each key and *evidence* the arithmetic evidence of each key, as the
       caller read them, so a field that includes GST drops here as it does
       in :func:`candidates`). *answers* is
       ``term_state(...).answers``, which the caller read. With no *module*
       or no *answers*, or a word that :func:`_own_term` refuses, the step
       does not run;
    3. ``case``: the key in any case. A label that names a different field
       joins it, so the word is ``ambiguous``;
    4. ``label``: the label, folded by :func:`_fold`;
    5. ``near``: each word of *word* of :data:`NEAR_MIN` letters or more hits
       a word of the label or of the key (:func:`_hit`). A word that ends in
       "s" also hits by its form with no "s", so "fees" suggests "Fee". It
       suggests and never links.

    One field at steps 1 to 4 is the link (``linked``). Two or more give
    ``ambiguous`` and pick none. The result never holds *word*, and the
    function reads no database, no setting and no clock, and logs nothing."""
    fields = list(fields)
    asked = word if isinstance(word, str) else ""
    trimmed = asked.strip()
    if trimmed.startswith(KEY_WORD_MARK) or SUM_KEY_JOIN in trimmed:
        return Link(step="passthrough")
    if len(asked) > TERM_MAX or not any(ch.isalnum() for ch in asked):
        return Link()
    pool = _stored(fields)
    found = [f for f in pool if f[0] == trimmed]
    if found:
        return _link(found, "exact")
    picked = term_answer(answers, module, trimmed)
    if picked:
        allowed = {c.key for c in candidates(fields, fills, trimmed, evidence)}
        found = [f for f in pool if f[0] == picked and f[0] in allowed]
        if found:
            return _link(found, "term")
    case = trimmed.casefold()
    found = [f for f in pool if f[0].casefold() == case]
    folded = _fold(trimmed)
    by_label = [f for f in pool if folded and _fold(f[1]) == folded]
    if found:
        # A label that names another field with the same certainty makes
        # the word ambiguous: the function must not pick one in silence.
        found = found + [f for f in by_label if f not in found]
        return _link(found, "case")
    found = by_label
    if found:
        # A key that folds to the word is as certain as a label that does.
        found = found + [f for f in pool if f not in found and _fold(f[0]) == folded]
        return _link(found, "label")
    wanted = [w for w in dict.fromkeys(words(trimmed)) if len(w) >= NEAR_MIN]
    if wanted:
        found = [f for f in pool
                 if all(_near_hit(w, list(dict.fromkeys([*words(f[1]), *words(f[0])])))
                        for w in wanted)]
        if found:
            return _link(found, "near")
    return Link()


# ── The identifier term tax_id (SEM-22) ─────────────────────────────────────

#: The identifier term of a company's tax id, as the read names it.
TAX_ID_TERM = "tax_id"
#: The word of the term, as a question shows it.
TAX_ID_WORD = "tax id"
#: The one question id of the term in ``zoho:questions``. A Zoho API name
#: never starts with ``@``, so no money term of a module has this id.
TAX_ID_QUESTION = f"{TERM_PREFIX}@company:tax-id"
#: The field types that can hold an identifier. A money field, a number and
#: a pick list never can.
IDENTIFIER_TYPES: tuple[str, ...] = ("text",)
#: The words of a field name that hint at a tax id: a GST number, a GSTIN, a
#: VAT number, a PAN or a TIN. They rank a field and never decide it.
TAX_ID_HINTS = frozenset({"gst", "gstin", "tax", "vat", "pan", "tin"})


def identifier_fields(fields: Iterable[Any]) -> list[Candidate]:
    """Each field of *fields* that can hold an identifier, once for each key,
    in the order of *fields*. *fields* have ``key``, ``label`` and ``type``.
    The caller passes the custom fields of the companies only, so a field of
    another object is never one. A key word and a sum of keys are left out."""
    return [Candidate(key=key, label=label)
            for key, label, kind in _stored(fields) if kind in IDENTIFIER_TYPES]


def tax_id_hinted(candidate: Candidate) -> bool:
    """True when a word of the label or of the key of *candidate* is a word
    of :data:`TAX_ID_HINTS`. The whole word must match, so "company" is no
    hit of "pan"."""
    return bool(TAX_ID_HINTS & {*words(candidate.label), *words(candidate.key)})


def tax_id_candidates(fields: Iterable[Any]) -> list[Candidate]:
    """The text fields that look like a tax id, in the order of *fields*, at
    most :data:`MAX_CANDIDATES`. They are the choices of the question. Each
    other text field is an option of "Pick another", because the admin
    decides."""
    return [c for c in identifier_fields(fields) if tax_id_hinted(c)][:MAX_CANDIDATES]


def certified_tax_id(answers: Mapping[str, str] | None, fields: Iterable[Any]) -> str | None:
    """The key of the field that an admin certified as :data:`TAX_ID_TERM`,
    or None. *answers* is ``term_state(...).answers``. With no answer, or an
    answer that names no field of :func:`identifier_fields` (the field is
    gone, retired, or no longer text), it is None. A new label on the same API key
    keeps the answer: the answer stores the key and no label."""
    key = (answers or {}).get(TAX_ID_QUESTION)
    if not key:
        return None
    return key if key in {c.key for c in identifier_fields(fields)} else None


# ── The term family (WS-SEM SEM-20c, ``semantic_model.md`` §10.13.6) ───────


@dataclass(frozen=True)
class Family:
    """One term family: the entities that map to one type id.

    ``type`` is the type id, and it is also the name of the family.
    ``meaning`` comes from the ``TypeList``, never from a source. ``members``
    are ``(connection_id, entity)``, sorted. ``words`` are the entity forms of
    the member keys, deduplicated and sorted. A later slice can offer them
    as synonyms. SEM-20c offers none."""

    type: str
    meaning: str
    members: tuple[tuple[str, str], ...]
    words: tuple[str, ...]


@dataclass(frozen=True)
class Conflict:
    """Two or more entities with one entity form that map to two or more
    type ids. ``items`` are ``(connection_id, entity, type)``, sorted. Each
    entity stays in the family of its own type."""

    form: str
    items: tuple[tuple[str, str, str], ...]


def entity_form(key: str) -> str:
    """The entity form of *key*: its lower case, with each ``_`` removed and
    one final ``s`` removed. So ``Customers`` and ``customer`` have one
    form."""
    form = str(key).lower().replace("_", "")
    return form[:-1] if form.endswith("s") else form


def term_families(maps: Iterable[Any], types: Any) -> tuple[list[Family], list[Conflict]]:
    """The term families and the conflicts of the maps of an org (§10.13.6).

    *maps* is a list of ``(connection_id, model_types(body, ids))``, one for
    each source. *types* is the ``TypeList`` of the run. The families come
    in the order of ``types.types``, and a type with no member gives no
    family. An entity with the type ``unmapped``, or a type that is not in
    the list, joins no family and no conflict. The rule is code, and a
    family never joins two type ids. So a pack type and its core type form
    two families in v1 (the ``kind_of`` fix waits). It is pure."""
    listed = getattr(types, "types", None)
    if not isinstance(listed, Mapping):
        return [], []
    members: dict[str, set[tuple[str, str]]] = {}
    forms: dict[str, set[tuple[str, str, str]]] = {}
    for pair in maps:
        if not isinstance(pair, Sequence) or isinstance(pair, str) or len(pair) != 2:
            continue
        connection_id, mapped = pair
        if not isinstance(connection_id, str) or not isinstance(mapped, Mapping):
            continue
        for entity, kind in mapped.items():
            if (not isinstance(entity, str) or not isinstance(kind, str)
                    or kind == UNMAPPED or kind not in listed):
                continue
            members.setdefault(kind, set()).add((connection_id, entity))
            forms.setdefault(entity_form(entity), set()).add((connection_id, entity, kind))
    families = [
        Family(type=kind, meaning=str(listed[kind]), members=tuple(sorted(members[kind])),
               words=tuple(sorted({entity_form(e) for _, e in members[kind]})))
        for kind in listed if kind in members
    ]
    conflicts = [Conflict(form=form, items=tuple(sorted(items)))
                 for form, items in sorted(forms.items())
                 if len({kind for _, _, kind in items}) > 1]
    return families, conflicts


__all__ = [
    "ALIASES_BUCKET",
    "CLOSE_SHARE",
    "GENERAL_WORDS",
    "IDENTIFIER_TYPES",
    "KEY_WORD_MARK",
    "KIND_TERM",
    "LINK_STEPS",
    "MAX_CANDIDATES",
    "MEANING_MARKS",
    "MONEY_TYPES",
    "NEAR_MIN",
    "PERCENT_WORD",
    "TAX_ID_HINTS",
    "TAX_ID_QUESTION",
    "TAX_ID_TERM",
    "TAX_ID_WORD",
    "TAX_PART_WORDS",
    "TAX_WORDS",
    "TERMS_BUCKET",
    "TERM_ANSWERS_BUCKET",
    "TERM_MAX",
    "TERM_PREFIX",
    "WHY",
    "Candidate",
    "Conflict",
    "Family",
    "Link",
    "NameBinding",
    "Pick",
    "TermState",
    "ValueIndex",
    "alias_lines",
    "candidates",
    "certified_tax_id",
    "close",
    "decide",
    "entity_form",
    "identifier_fields",
    "link_field",
    "name_binding",
    "name_words",
    "rule_pick",
    "same_term",
    "slug",
    "stands_for",
    "tax_id_candidates",
    "tax_id_hinted",
    "term_answer",
    "term_families",
    "term_id",
    "term_state",
    "term_words",
    "value_index",
    "value_key",
    "value_matches",
    "words",
]
