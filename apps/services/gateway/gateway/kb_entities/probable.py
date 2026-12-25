"""The scorer of KG-22a: one pick, or no pick, for one AMBIGUOUS set.

Spec: ``project-docs/specs/knowledge_graph.md`` §9 (rows KG-22a to KG-22c)
and ``project-docs/specs/semantic_model.md`` §15.6 to §15.8 (KG-V1).

**What a set is.** The candidates of one address of one mail: 2 to
:data:`MAX_CANDIDATES` people and CRM contacts that hold that address
(``graph.py``, KG-5). The scorer compares what the mail shows (the display
name of the address and its domain) with what each candidate holds (its
name, its company and the website host of the company).

**Fixed weights, no model.** The method is Fellegi-Sunter. Each comparison
has levels, and each level has a fixed ``m`` (how often it holds for the
right record) and ``u`` (how often it holds for a wrong record). Its weight
is ``log2(m / u)``. The weights of one candidate add up to ``W``. The
posterior of each candidate is ``2^W / (sum of 2^W over the set + 2^NONE)``.
The last term is a "none of them" arm, so at most one candidate can reach
:data:`PICK_THRESHOLD`, and a tie gives no pick. Nothing here calls a model,
the network or a database, and the same input gives the same output.

**The name.** Each name becomes its words through ``acb_common.name_match``
(the one matcher, HRD-18a), one token of the text at a time. A token with
a letter that does not fold to ``a`` to ``z``, such as "Гюнтер", gives a
placeholder that equals no word. "Łukasz" folds to ``lukasz`` (task 5427). Two words are equal when
``name_match.word_score`` gives 1.0 in either direction, so a fold variant
and an initial are equal. Two words are near at ``name_match.NEAR_SCORE``.

* ``full``: two words or more on each side, every word on each side equal
  to a word of the other side, and one equal pair of two letters or more.
* ``near``: two words or more on each side, and every word on each side
  near a word of the other side.
* ``first``: one equal pair of two letters or more, and no more. A side
  of one word is ``first`` at most, so one word never makes a pick.
* ``none``: else.
* null, weight 0: an empty name, a name that holds an address or no letter,
  or a :data:`ROLE_WORDS` word. A role name is a shared box, not a person.

A title of :data:`TITLES` is no word of a name. A company name at the start
or at the end of the display name ("Amit Kumar - Lumen") is a second form of
the display name with that company taken out, and the best form counts.

**The domain.** The domain of the address against the website host of the
company of a contact. A person, a contact with no host and a free-mail
domain give no evidence. **The company.** A contact whose company name
starts or ends the display name agrees. It counts only with a name that is
not null on both sides, and not when the company words are in the name of
the candidate.

It imports the standard library and ``acb_common.name_match`` only. Fence:
``tests/unit/test_kg_match_probabilistic.py``.
"""

from __future__ import annotations

import math
import unicodedata
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from acb_common import name_match


@dataclass(frozen=True)
class Level:
    """One level of a comparison: its ``m`` and ``u`` probabilities."""

    name: str
    m: float
    u: float

    @property
    def weight(self) -> float:
        return math.log2(self.m / self.u)


# ── The constants (spec audit of 2026-12-05, Q6) ────────────────────────────

NAME_FULL = Level("full", 0.80, 0.002)
NAME_NEAR = Level("near", 0.10, 0.005)
NAME_FIRST = Level("first", 0.06, 0.03)
NAME_NONE = Level("none", 0.04, 0.963)
DOMAIN_AGREE = Level("agree", 0.70, 0.10)
DOMAIN_DISAGREE = Level("disagree", 0.10, 0.60)
COMPANY_AGREE = Level("agree", 0.20, 0.001)

#: The weight of the "none of them" arm of each set.
NONE_WEIGHT = 0.0
#: A candidate with this posterior or more is the pick. It stays over 0.5,
#: so a set has one pick at most.
PICK_THRESHOLD = 0.95
#: The decimal places of a score, as the row stores it.
SCORE_PLACES = 4
#: The least and the most candidates of a set that the scorer reads. Five
#: records on one key link nothing (``graph.SHARED_KEY_MIN``).
MIN_CANDIDATES = 2
MAX_CANDIDATES = 4

#: A word of a title. It is no word of the name.
TITLES: frozenset[str] = frozenset({
    "dr", "mr", "mrs", "ms", "miss", "prof", "sir", "shri", "smt",
})

#: A word of a role or a shared box. A name that holds one is no person.
ROLE_WORDS: frozenset[str] = frozenset({
    "sales", "team", "support", "info", "admin", "accounts", "account", "billing",
    "office", "hr", "careers", "contact", "enquiry", "enquiries", "help", "noreply",
    "reply", "service", "services", "marketing", "finance", "operations", "desk",
    "hello", "mail", "care", "customer", "purchase", "purchasing", "procurement",
    "department", "dept",
})


@dataclass(frozen=True)
class Candidate:
    """One candidate of a set. ``kind`` is ``person`` or ``contact``. A
    person has no company. ``company_host`` is the website host of the
    company of a contact, or empty."""

    id: str
    kind: str
    name: str | None
    company: str | None = None
    company_host: str | None = None


# ── Words and levels ────────────────────────────────────────────────────────

Words = tuple[str, ...]


def _words(text: str | None) -> Words:
    """The words of *text*, with no title. :func:`_tokens` gives them."""
    return tuple(w for w in _tokens(text) if w not in TITLES)


def _folds(ch: str) -> bool:
    """True when *ch* folds to ``a`` to ``z`` or ``0`` to ``9``."""
    return bool(name_match.words(ch))


#: The first character of a placeholder word. No fold gives it.
_HOLE = "\x00"


def _is_hole(word: str) -> bool:
    return word.startswith(_HOLE)


def _tokens(text: str | None) -> Words:
    """The words of *text*, titles kept. The company of a candidate splits
    by the same rule, so its run can cut the name (KG-22a-2).

    A token is a run of letters and digits, each with its combining marks,
    so an NFD "Müller" is one token. A token gives its one word when each of
    its letters folds to ``a`` to ``z`` or ``0`` to ``9``. Otherwise it gives
    a placeholder: :data:`_HOLE` and the token in lower case. As a name word,
    a placeholder equals no word and no placeholder (:func:`_score`). Only
    the company run compares it as text, so the same company still cuts
    the name.

    ``name_match.words`` splits a token at a letter with no fold, such as "ð"
    or "ħ", and keeps the pieces: "Ħasan" gives ``asan``. Those pieces are
    false initials. A letter of ``name_match.LETTERS`` (the dotless i, ø, ł,
    đ, æ, œ, þ) folds, so it makes no placeholder (task 5427). The placeholder makes no initial, and it
    keeps its place in the name. So "Jan Miħal Kowalski" never reads as
    the whole name "Jan Kowalski".
    """
    out: list[str] = []
    token: list[str] = []
    for ch in [*str(text or ""), " "]:
        if ch.isalnum() or (token and unicodedata.category(ch).startswith("M")):
            token.append(ch)
            continue
        if token:
            got = name_match.words("".join(token))
            if len(got) == 1 and all(unicodedata.category(c).startswith("M") or _folds(c)
                                     for c in token):
                out.extend(got)
            else:
                raw = unicodedata.normalize("NFC", "".join(token)).casefold()
                out.append(_HOLE + raw)
        token = []
    return tuple(out)


def _usable(text: str | None, words: Words) -> bool:
    """True when *words* can be a name: some letter, no address."""
    if "@" in str(text or ""):
        return False
    return any(ch.isalpha() for w in words for ch in w)


def _is_role(words: Words) -> bool:
    return any(w in ROLE_WORDS for w in words)


def _score(a: str, b: str) -> float:
    if _is_hole(a) or _is_hole(b):
        return 0.0
    return max(name_match.word_score(a, b), name_match.word_score(b, a))


def _equal(a: str, b: str) -> bool:
    return _score(a, b) >= 1.0


def name_level(shown: Words, name: Words) -> Level:
    """The level of the display words *shown* against the words *name* of
    one candidate. Both are usable names, so neither is empty."""
    def covered(left: Words, right: Words, test: Callable[[str, str], bool]) -> bool:
        return all(any(test(a, b) for b in right) for a in left)

    strong = any(len(a) > 1 and len(b) > 1 and _equal(a, b) for a in shown for b in name)
    if (strong and len(shown) >= 2 and len(name) >= 2
            and covered(shown, name, _equal) and covered(name, shown, _equal)):
        return NAME_FULL

    # One word on either side never tells two people apart, so it is
    # ``first`` at most (verifier round of 2026-12-05).
    if len(shown) < 2 or len(name) < 2:
        return NAME_FIRST if strong else NAME_NONE

    def near(a: str, b: str) -> bool:
        return _score(a, b) >= name_match.NEAR_SCORE

    near_long = any(len(a) > 1 and len(b) > 1 and near(a, b) for a in shown for b in name)
    if near_long and covered(shown, name, near) and covered(name, shown, near):
        return NAME_NEAR
    if strong:
        return NAME_FIRST
    return NAME_NONE


def _run_at_edge(shown: Words, run: Words) -> Words | None:
    """*shown* without *run* when *run* starts or ends it and at least one
    word stays. None otherwise. Words compare by their fold."""
    n = len(run)
    if not n or n >= len(shown) or sum(ch.isalpha() for w in run for ch in w) < 2:
        return None
    folded = tuple(name_match.fold(w) for w in run)
    if tuple(name_match.fold(w) for w in shown[-n:]) == folded:
        return shown[:-n]
    if tuple(name_match.fold(w) for w in shown[:n]) == folded:
        return shown[n:]
    return None


def _company_words(c: Candidate) -> Words:
    if c.kind != "contact":
        return ()
    return _tokens(c.company)


def _candidate_words(c: Candidate) -> Words | None:
    """The name words of *c*, or None for a null name."""
    words = _words(c.name)
    if not _usable(c.name, words) or _is_role(words):
        return None
    return words


def candidate_weights(display_name: str | None, identifier_domain: str | None,
                      candidates: Iterable[Candidate]) -> dict[str, float]:
    """The weight ``W`` of each candidate, by id."""
    cands = sorted(candidates, key=lambda c: c.id)
    shown = _words(display_name)
    forms: set[Words] = set()
    if _usable(display_name, shown):
        forms.add(shown)
        for c in cands:
            cut = _run_at_edge(shown, _company_words(c))
            if cut is not None:
                forms.add(cut)
    # A form with a role word, or with no letter, is no name.
    forms = {f for f in forms if not _is_role(f) and _usable("", f)}
    domain = str(identifier_domain or "").strip().lower()
    out: dict[str, float] = {}
    for c in cands:
        w = 0.0
        name = _candidate_words(c)
        if forms and name is not None:
            w += max(name_level(f, name).weight for f in sorted(forms))
            run = _company_words(c)
            folded_name = {name_match.fold(x) for x in name}
            if (_run_at_edge(shown, run) is not None
                    and not any(name_match.fold(x) in folded_name for x in run)):
                w += COMPANY_AGREE.weight
        host = str(c.company_host or "").strip().lower()
        if c.kind == "contact" and host and domain:
            w += DOMAIN_AGREE.weight if host == domain else DOMAIN_DISAGREE.weight
        out[c.id] = w
    return out


def score_set(display_name: str | None, identifier_domain: str | None,
              candidates: Iterable[Candidate]) -> tuple[str | None, dict[str, float]]:
    """The pick of one set and the score of each candidate.

    Answers ``(pick id or None, {candidate id: score})``. A score is the
    posterior, rounded to :data:`SCORE_PLACES`. The pick is the candidate at
    :data:`PICK_THRESHOLD` or more. A set of fewer than
    :data:`MIN_CANDIDATES` or more than :data:`MAX_CANDIDATES` gives no pick
    and no score. The order of *candidates* does not change the answer.
    Raises ``ValueError`` when two candidates share an id.
    """
    cands = sorted(candidates, key=lambda c: c.id)
    ids = [c.id for c in cands]
    if len(set(ids)) != len(ids):
        raise ValueError("two candidates share an id")
    if not MIN_CANDIDATES <= len(cands) <= MAX_CANDIDATES:
        return None, {}
    weights = candidate_weights(display_name, identifier_domain, cands)
    top = max([NONE_WEIGHT, *weights.values()])
    total = math.fsum(2.0 ** (w - top) for w in weights.values()) + 2.0 ** (NONE_WEIGHT - top)
    scores = {cid: round(2.0 ** (w - top) / total, SCORE_PLACES) for cid, w in weights.items()}
    picks = [cid for cid, s in scores.items() if s >= PICK_THRESHOLD]
    return (picks[0] if len(picks) == 1 else None), scores


__all__ = [
    "COMPANY_AGREE",
    "DOMAIN_AGREE",
    "DOMAIN_DISAGREE",
    "MAX_CANDIDATES",
    "MIN_CANDIDATES",
    "NAME_FIRST",
    "NAME_FULL",
    "NAME_NEAR",
    "NAME_NONE",
    "NONE_WEIGHT",
    "PICK_THRESHOLD",
    "ROLE_WORDS",
    "SCORE_PLACES",
    "TITLES",
    "Candidate",
    "Level",
    "candidate_weights",
    "name_level",
    "score_set",
]
