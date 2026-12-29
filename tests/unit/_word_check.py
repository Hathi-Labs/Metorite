"""A text check that lets a source scan skip the parse of a file (CIV-17, task 1988).

``ast.parse`` of each Python file of the tree takes 10 to 40 s for one test. A
scan that looks for a NAME can skip a file that cannot hold it.
``test_service_identity_and_webhook_auth.py`` holds the samples of each spelling
that Python reads as the word (task 4037).

Use it only when each finding needs one of the words as a name, or inside ONE
string. Do not use it for a value that code builds at run time, or for a test that
must report each file that does not parse.
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

#: An escape that can stand for a letter, a digit, ``_`` or ``-``.
_LETTER_ESCAPE = re.compile(r"\\(?:x[2-7]|u00[2-7]|U0{6}[2-7]|N\{|[0-7]{2,3})")


def _in_parts(text: str, word: str) -> bool:
    """True when string literals of *text* can give *word* together.

    Python joins literals that stand side by side. Each part of the word then
    touches a quote: the first part before one, the last part after one, and a
    middle part on both sides. This looks for the parts alone, and not for what
    stands between them. So no comment, prefix or bracket can hide a split. It can
    say True for parts that are far apart, and then the caller parses the file.
    *text* has one kind of quote.
    """
    ends = [i for i in range(1, len(word)) if f'{word[:i]}"' in text]
    seen = set(ends)
    while ends:
        i = ends.pop()
        if f'"{word[i:]}' in text:
            return True
        more = [j for j in range(i + 1, len(word)) if j not in seen and f'"{word[i:j]}"' in text]
        seen.update(more)
        ends += more
    return False


def may_hold(text: str, words: Iterable[str], *, fold: bool = False) -> bool:
    """False when no name and no string of the Python *text* holds a word.

    A parse of each file took a minute (task 4037). The second look finds a word
    in two or more literals (``_in_parts``). It reads the letters as Python does,
    so a full-width letter hides nothing. An escape can hide a letter, so a text
    with one always gives True. With *fold*, the case of a letter does not count,
    and each word must be in lower case.
    """
    if any(word in text for word in words) or _LETTER_ESCAPE.search(text):
        return True
    plain = unicodedata.normalize("NFKC", text).replace("\\\n", "").replace("'", '"')
    if fold:
        plain = plain.casefold()
    return any(word in plain or _in_parts(plain, word) for word in words)
