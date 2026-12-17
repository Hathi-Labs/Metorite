"""Read the text of a shell script for a text fence (AROH-WA, task 6398).

``shell_code`` takes out the comments of a shell script in ONE pass from left
to right, so the token that starts first wins. An apostrophe in a trailing
comment does not open a string, and a ``#`` in a string is not a comment. The
pass follows ``$( )`` inside a double-quoted string, so the quotes of a
command in it do not end the string. Each result has the same line count as
its input, so a line number of the result is a line number of the file.

ADVISORY: this is a small scanner, not a shell parser. It does not read a
``<<\\X`` heredoc or a ``$'...'`` string with an escaped quote. It does not
read a quoted tag that is not an identifier, such as ``<<'END-OF'``. It does
not read a quoted ``}`` in ``${x:-"}"}``. It can read ``$(( 1 <<y ))`` as the
start of a heredoc.
"""

from __future__ import annotations

import re

#: The start of a heredoc: ``<<X``, ``<<-X``, ``<<'X'`` or ``<<"X"``.
_HEREDOC = re.compile(r"<<(-?)[ \t]*(['\"]?)([A-Za-z_]\w*)\2")
#: The characters after which a ``#`` starts a comment.
_WORD_BREAK = " \t\n;&|()<>"


class _Scan:
    """One pass over the text. Each method reads one token from ``i`` and
    returns the index after it."""

    def __init__(self, text: str, strings: bool, heredocs: bool) -> None:
        self.text, self.n = text, len(text)
        self.strings, self.heredocs = strings, heredocs
        self.out: list[str] = []
        self.pending: list[tuple[str, bool]] = []

    def lines_of(self, start: int, end: int) -> str:
        return "\n" * self.text.count("\n", start, end)

    def word_start(self, i: int) -> bool:
        return i == 0 or self.text[i - 1] in _WORD_BREAK

    def keyword(self, i: int, word: str) -> bool:
        end = i + len(word)
        return (
            self.word_start(i)
            and self.text.startswith(word, i)
            and (end == self.n or self.text[end] in _WORD_BREAK)
        )

    def bodies(self, i: int) -> int:
        """The body of each heredoc that waits, from ``i``."""
        text = self.text
        for tag, dash in self.pending:
            start = i
            while i < self.n:
                nl = text.find("\n", i)
                stop = self.n if nl < 0 else nl + 1
                line = text[i:stop].rstrip("\n")
                i = stop
                if (line.lstrip("\t") if dash else line) == tag:
                    break
            self.out.append(text[start:i] if self.heredocs else self.lines_of(start, i))
        self.pending.clear()
        return i

    def single(self, i: int) -> int:
        end = self.text.find("'", i + 1)
        end = self.n if end < 0 else end + 1
        self.out.append(self.text[i:end] if self.strings else "''" + self.lines_of(i, end))
        return end

    def backtick(self, i: int) -> int:
        end = i + 1
        while end < self.n and self.text[end] != "`":
            end += 2 if self.text[end] == "\\" else 1
        end = min(end + 1, self.n)
        self.out.append(self.text[i:end])
        return end

    def param(self, i: int) -> int:
        """A ``${...}``: braces may nest, and a ``}`` in it closes no group."""
        depth, end = 0, i + 2
        while end < self.n:
            c = self.text[end]
            if c == "\\":
                end += 1
            elif c == "{":
                depth += 1
            elif c == "}":
                if depth == 0:
                    break
                depth -= 1
            end += 1
        end = min(end + 1, self.n)
        self.out.append(self.text[i:end] if self.strings else "${}" + self.lines_of(i, end))
        return end

    def escape(self, i: int) -> int:
        self.out.append(self.text[i : i + 2])
        return i + 2

    def subst(self, i: int) -> int:
        self.out.append("$(")
        return self.code(i + 2, inner=True)

    def nested(self, i: int) -> int | None:
        """A token that may stand in code and in a double-quoted string."""
        text = self.text
        if text[i] == "\\":
            return self.escape(i)
        if text.startswith("$(", i):
            return self.subst(i)
        if text.startswith("${", i):
            return self.param(i)
        if text[i] == "`":
            return self.backtick(i)
        return None

    def double(self, i: int) -> int:
        mark, i = len(self.out), i + 1
        self.out.append('"')
        while i < self.n:
            nxt = self.nested(i)
            if nxt is not None:
                i = nxt
                continue
            self.out.append(self.text[i])
            i += 1
            if self.text[i - 1] == '"':
                break
        if not self.strings:
            # The whole string goes, with each command in it. Its line breaks
            # stay.
            raw = "".join(self.out[mark:])
            self.out[mark:] = ["''" + "\n" * raw.count("\n")]
        return i

    def token(self, i: int) -> int | None:
        """A token of code that is not a plain character, or None."""
        text, c = self.text, self.text[i]
        nxt = self.nested(i)
        if nxt is not None:
            return nxt
        if c == "'":
            return self.single(i)
        if c == '"':
            return self.double(i)
        if c == "#" and self.word_start(i):
            nl = text.find("\n", i)
            return self.n if nl < 0 else nl
        if text.startswith("<<<", i):
            self.out.append("<<<")
            return i + 3
        m = _HEREDOC.match(text, i)
        if m is not None:
            self.pending.append((m.group(3), m.group(1) == "-"))
            self.out.append(m.group(0))
            return m.end()
        if c == "\n" and self.pending:
            self.out.append(c)
            return self.bodies(i + 1)
        return None

    def code(self, i: int, inner: bool) -> int:
        """Code up to the end, or up to the ``)`` that ends a ``$(``. A case
        arm in it has a ``)`` that ends nothing."""
        depth = cases = 0
        while i < self.n:
            nxt = self.token(i)
            if nxt is not None:
                i = nxt
                continue
            c = self.text[i]
            if inner:
                cases += self.keyword(i, "case") - self.keyword(i, "esac")
                depth += c == "("
                if c == ")" and depth == 0 and cases <= 0:
                    self.out.append(c)
                    return i + 1
                depth = max(depth - (c == ")"), 0)
            self.out.append(c)
            i += 1
        return i


def shell_code(text: str, *, strings: bool = True, heredocs: bool = True) -> str:
    """The shell ``text`` with no comment.

    ``strings=False`` puts ``''`` in place of each quoted string, and ``${}``
    in place of each ``${...}``. ``heredocs=False`` takes out the body of each
    heredoc and its last line. With ``heredocs=True`` a body stays as it is,
    comments too, because it is data and not code. A line break of a string
    or a body stays, so the line count does not change."""
    scan = _Scan(text, strings, heredocs)
    scan.code(0, inner=False)
    return "".join(scan.out)
