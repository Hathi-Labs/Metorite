"""The import check of the screens of a folder (STU-STORE-3, task 5574, ``ai_studio.md`` §6.5).

The Studio compile runs only in the browser of a member, over esbuild-wasm
(``workbench/control_plane/src/lib/studio/screenCompile.ts``). A coding agent
outside Metorite calls ``studio_check``, and the gateway has no compiler. So the
two check routes of a folder (``POST /studio/packages/{id}/tree/check`` and
``POST /studio/folder/check``) run this check over the joined file map: each
import of each file under ``screens/`` must resolve as the Studio compile
resolves it.

**One list.** The imports come from ``screen_imports.json`` of the outside kit.
``workbench/control_plane/scripts/build-studio-kit.mjs`` writes that file from
the constants of ``screenCompile.ts``, and ``acb_playbook.kit_zip.screen_imports``
reads it. This module holds no list of its own.

**One wording.** :func:`refusal` is a port of ``resolveScreenImport``, and its
text is the text of the browser. The JSON file holds the text that the browser
gives for each case of ``refusals``, and ``tests/unit/test_studio_screen_imports.py``
holds this port equal to each one.

**The contract of the org.** The curated libraries are for an org on
``STUDIO_CODE_FIRST_ORGS`` (PR 4172 review P1-2). The browser compile of any
other org refuses them with main's words (``resolveScreenImport`` with
``vendors`` false). So :func:`screen_import_problems` takes ``code_first``,
and the two check routes pass ``code_first_on`` of the org of the session.

**The maps of the org (STU-MAPS MAPS-4, task 6252).** A dark library sits in
``dark_vendors`` of the JSON file with its fact. The fact ``maps`` is
``maps_on`` of the org of the session. It opens ``maplibre-gl`` and
``@cc/ui/maps``, and only with ``code_first``, as the browser compile does.
Off, the words of a refusal do not name them.

**The compile map.** A folder screen ``screens/<name>/index.tsx`` compiles its
own folder. Each other file compiles in the map of each file outside
``modules/``, as ``draftScreens.ts`` builds it.

**What it is not.** It is no compiler. It reads the import sites with a small
lexer (:func:`import_sites`), so a syntax error is the compile's to find. It
checks each file under ``screens/``, also a file that no screen imports. A type
import (``import type``, ``export type``) is left out, because the compile
drops it before it resolves. A problem is ``{file, line, path, message}``: the
folder path, the 1-based line of the spec, no JSON path, and the text.

Pure: no I/O but the one read of the JSON file, and no database.
"""

from __future__ import annotations

import bisect
import functools
import itertools
import json
import re
from array import array
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from acb_common.studio_folder import folder_path
from acb_common.studio_paths import MAX_FILES_BYTES
from acb_playbook.kit_zip import screen_imports

#: The stored folder of a screen. The twin of ``packages_store.SCREENS_DIR``.
SCREENS_DIR = "screens"
#: The stored folder of a logic module. It never enters a compile map.
MODULES_DIR = "modules"
#: The entry of a folder screen (``SCREEN_ENTRY`` of ``screenCompile.ts``).
SCREEN_ENTRY = "index.tsx"
#: The files of a screen that the check reads.
CODE_FILE = re.compile(r"\.(?:tsx|ts|jsx|js)$")
#: The endings that a relative import tries, in the order of ``EXTENSIONS`` of ``screenCompile.ts``.
EXTENSIONS = ("", ".tsx", ".ts", ".jsx", ".js", "/index.tsx", "/index.ts")


@dataclass(frozen=True)
class ImportPolicy:
    """The imports of a screen: the runtime imports, the curated libraries,
    the libraries that the fact ``maps`` opens, and the text of a computed
    import."""

    runtime: tuple[str, ...]
    vendors: tuple[str, ...]
    map_vendors: tuple[str, ...]
    computed_text: str


@functools.lru_cache(maxsize=1)
def load_policy() -> ImportPolicy:
    """The policy of ``screen_imports.json``, read once."""
    data = screen_imports()
    return ImportPolicy(
        runtime=tuple(str(s) for s in data["runtime"]),
        vendors=tuple(str(v["spec"]) for v in data["vendors"]),
        map_vendors=tuple(str(v["spec"]) for v in data["dark_vendors"] if v["dark"] == "maps"),
        computed_text=str(data["computed_import_text"]),
    )


# --- the port of resolveScreenImport ------------------------------------------


def _join(importer: str, spec: str) -> str | None:
    """The posix ``dirname(importer) + spec``, or None when it leaves the root."""
    parts = importer.split("/")[:-1]
    for seg in spec.split("/"):
        if seg in ("", "."):
            continue
        if seg == "..":
            if not parts:
                return None
            parts.pop()
        else:
            parts.append(seg)
    return "/".join(parts)


def refusal(spec: str, importer: str, files: Mapping[str, Any], policy: ImportPolicy | None = None,
            *, vendors: bool = True, maps: bool = False) -> str | None:
    """The text of the refusal of the import *spec* in the file *importer* of
    the compile map *files*, or None when the import resolves. The words are
    the words of ``resolveScreenImport`` of ``screenCompile.ts``. With
    *vendors* false (an org off ``STUDIO_CODE_FIRST_ORGS``), a curated library
    is refused too, with main's words. *maps* opens the map libraries, and
    only with *vendors*."""
    policy = policy or load_policy()
    libraries = (*policy.vendors, *policy.map_vendors) if maps else policy.vendors
    if spec.startswith(("./", "../")):
        base = _join(importer, spec)
        if base is not None:
            if any(base + ext and (base + ext) in files for ext in EXTENSIONS):
                return None
            if base.split("/")[0].lower() == MODULES_DIR:
                return (f'A screen may not import "{spec}". A file under modules/ runs on the server, '
                        "and a screen runs in the browser.")
            # Task 5566 (P3): a name or a folder that starts with a dot never runs in a screen
            # (``is_screen_source``), so the import finds no file. Name the rule and the rename.
            dotted = [part for part in base.split("/") if part.startswith(".")]
            if dotted:
                parts = [part.lstrip(".") for part in base.split("/")]
                # A name of dots only has no rename to show (PR 4764 review nit).
                example = f', such as "{"/".join(parts)}"' if all(parts) else ""
                return (f'The file "{spec}" has a name that starts with a dot ("{dotted[0]}"). '
                        "A screen never runs such a file. "
                        f"Rename it without the dot{example}, and import the new name.")
        return f'The file "{spec}" is not a file of this screen.'
    if spec in policy.runtime or (vendors and spec in libraries):
        return None
    hint = " Draw icons with Icon from @cc/ui/blocks." if spec == "lucide-react" or spec.startswith(
        "lucide-react/") else ""
    if not vendors:
        *head, last = policy.runtime
        return f'A screen may not import "{spec}". A screen imports a file of its own, {", ".join(head)} or {last}.{hint}'
    return (f'A screen may not import "{spec}". A screen imports a file of its own, '
            f"{', '.join(policy.runtime)}, or a library of the list."
            f"{' The map imports are ' + ' and '.join(policy.map_vendors) + '.' if maps else ''} "
            f"Mira reads the list with studio_describe(part=\"libraries\"), and the outside kit has it in AGENTS.md.{hint}")


# --- the lexer ----------------------------------------------------------------
#
# PR 4172 review P1-1: the lexer reads the text of a member, so its time is
# linear in the length of the text. It reads each character a fixed number of
# times:
#
# * A line takes at most :data:`REGEX_TRIES_PER_LINE` failed scans of a
#   regular expression. Then the rest of the line is marked: each later ``/``
#   of it is punctuation, so no scan of the line starts again. Each failed scan
#   reads at most the rest of its line. The re-review (P2-A) showed that a
#   mark after the first failed scan is too soon: in ``x++ / a[s.split(/\//)]``
#   the division fails, and then the ``//`` of the real regex hid the rest of
#   the line as a comment.
# * Each ``{`` finds its ``}`` once, on a stack, while the lexer runs.
# * Each line finds its first character once (:class:`_Lines`).
# * P2-1: a template that does not close before the end of the file is a
#   stray backtick, such as one in the text of a JSX element. esbuild reads
#   the rest of the file as code, so the lexer does too. A scan from a later
#   backtick meets the same end, so each later backtick is punctuation, and no
#   scan to the end of the file starts again.
#
# The tokens are three lists, with no object for each token, and a run of
# punctuation goes into them in one step. So 1 MiB of ``;`` is quick and small.
# Fence: the timing cases of ``tests/unit/test_studio_screen_imports.py``.

#: The failed scans of a regular expression that one line takes before the
#: lexer marks the rest of it (P2-A). A fixed number, so the time stays linear.
REGEX_TRIES_PER_LINE = 4
#: The words that can start an import site.
_SITE_WORDS = frozenset({"import", "export", "require"})
#: The words after which a ``/`` starts a regular expression.
_BEFORE_EXPR = frozenset({"return", "typeof", "instanceof", "in", "of", "new", "delete", "void",
                          "throw", "case", "do", "else", "yield", "await"})
#: One step of the lexer: a run of space, a word, a number, a run of plain
#: punctuation, or one character that has a rule of its own: a quote, a
#: backtick, ``/``, ``{`` or ``}``.
_SPACE = r" \t\r\n\f\v\u00a0\ufeff\u2028\u2029"
_WORD_CHARS = r"A-Za-z0-9_$\u0080-\uffff"
_ONE = r"""(?P<open>\{)|(?P<close>\})|(?P<text>["'])|(?P<tick>`)|(?P<slash>/)"""
_STEP = re.compile(
    rf"(?P<sp>[{_SPACE}]+)"
    rf"|(?P<id>[A-Za-z_$\u0080-\uffff][{_WORD_CHARS}]*)"
    rf"|(?P<num>[0-9][0-9A-Za-z_.]*)"
    rf"""|(?P<run>[^{_SPACE}"'`/{{}}{_WORD_CHARS}]+)"""
    rf"|{_ONE}"
)
#: The step of the rest of a line with no regular expression: there a ``/``
#: that starts no comment is plain punctuation.
_STEP_NO_REGEX = re.compile(
    rf"(?P<sp>[{_SPACE}]+)"
    rf"|(?P<id>[A-Za-z_$\u0080-\uffff][{_WORD_CHARS}]*)"
    rf"|(?P<num>[0-9][0-9A-Za-z_.]*)"
    rf"""|(?P<run>(?:[^{_SPACE}"'`/{{}}{_WORD_CHARS}]|/(?![/*]))++)"""
    rf"|{_ONE}"
)
#: The flags after a regular expression.
_FLAGS = re.compile("[A-Za-z0-9_$\u0080-\uffff]*")
_NEWLINE = re.compile("\n")


def _scan_template(src: str, j: int) -> tuple[int, str, bool, bool]:
    """Scan a template from *j*, just after a backtick or a ``}``. Answers the
    index after the end, the text, True when a ``${`` ends the part, and True
    when a backtick or a ``${`` ends it before the end of the file."""
    buf: list[str] = []
    n = len(src)
    while j < n:
        ch = src[j]
        if ch == "\\":
            buf.append(src[j + 1:j + 2])
            j += 2
            continue
        if ch == "`":
            return j + 1, "".join(buf), False, True
        if src.startswith("${", j):
            return j + 2, "".join(buf), True, True
        buf.append(ch)
        j += 1
    return n, "".join(buf), False, False


def _scan_text(src: str, i: int) -> tuple[int, str]:
    """Scan the quoted text at *i*. It ends at its quote or at the end of the line."""
    quote, j, buf, n = src[i], i + 1, [], len(src)
    while j < n and src[j] not in (quote, "\n"):
        if src[j] == "\\":
            buf.append(src[j + 1:j + 2])
            j += 2
            continue
        buf.append(src[j])
        j += 1
    return (j + 1 if j < n and src[j] == quote else j), "".join(buf)


#: The plain characters of a regular expression, outside and inside a class:
#: each character that :func:`_scan_regex` only steps over.
_REGEX_PLAIN = re.compile(r"[^\\\[\]/\n]*")
_CLASS_PLAIN = re.compile(r"[^\\\]\n]*")


def _scan_regex(src: str, i: int) -> int | None:
    """The index after the regular expression at *i*, or None when no ``/`` on its line ends it.
    A run of plain characters goes in one step, so a line that a scan reads up
    to four times (:data:`REGEX_TRIES_PER_LINE`) stays quick."""
    j, in_class, n = i + 1, False, len(src)
    while True:
        j = (_CLASS_PLAIN if in_class else _REGEX_PLAIN).match(src, j).end()
        if j >= n or src[j] == "\n":
            return None
        ch = src[j]
        if ch == "\\":
            j += 2
            continue
        if ch == "[":
            in_class = True
        elif ch == "]":
            in_class = False
        else:  # a / outside a class: the class pattern steps over each / inside one
            return _FLAGS.match(src, j + 1).end()
        j += 1


@dataclass
class _Lexed:
    """The tokens of a source, with no comment. Token *k* is ``kinds[k]``
    ("id", "str", "tpl" for a template with no ``${}``, "tplx", "regex", "num"
    or "punct"), ``values[k]`` and ``starts[k]``. ``sites`` holds the token
    index and the brace depth of each word of :data:`_SITE_WORDS`. ``closes``
    maps the token index of each ``{`` to the index after its ``}``."""

    kinds: list[str]
    values: list[str]
    starts: array
    sites: list[tuple[int, int]]
    closes: dict[int, int]

    def add(self, kind: str, value: str, start: int) -> None:
        """Add one token."""
        self.kinds.append(kind)
        self.values.append(value)
        self.starts.append(start)

    def tok(self, k: int) -> tuple[str, str, int] | None:
        """Token *k*, or None after the end."""
        return (self.kinds[k], self.values[k], self.starts[k]) if 0 <= k < len(self.kinds) else None

    def is_(self, k: int, kind: str, value: str | None = None) -> bool:
        """True when token *k* exists, is of *kind* and, with *value*, has that value."""
        return (0 <= k < len(self.kinds) and self.kinds[k] == kind
                and (value is None or self.values[k] == value))

    def literal(self, k: int) -> str | None:
        """The text of token *k* when it is a quoted text or a template with no ``${}``."""
        return self.values[k] if 0 <= k < len(self.kinds) and self.kinds[k] in ("str", "tpl") else None


def _regex_ok(lx: _Lexed) -> bool:
    """True when a ``/`` after the last token starts a regular expression."""
    if not lx.kinds:
        return True
    kind, value = lx.kinds[-1], lx.values[-1]
    if kind == "punct":
        return value not in (")", "]", "}")
    return kind == "id" and value in _BEFORE_EXPR


def _lex(src: str) -> _Lexed:
    """The tokens of a TS or JS source, with no comment. A text or a regular
    expression ends at the end of its line, so a quote in the text of a JSX
    element hides at most the rest of one line. Linear in the length of *src*."""
    lx = _Lexed([], [], array("q"), [], {})
    kinds, values, starts = lx.kinds, lx.values, lx.starts
    add_kind, add_value, add_start = kinds.append, values.append, starts.append
    opens: list[int] = []  # the token index of each open {
    holes: list[int] = []  # the brace depth at each open ${ of a template
    depth = 0
    tries = _RegexTries()
    stray_tick = False  # a template ran to the end of the file: each later backtick is punctuation
    step, step_no_regex = _STEP.match, _STEP_NO_REGEX.match
    pos, n = 0, len(src)
    while pos < n:
        m = step(src, pos) if pos >= tries.before else step_no_regex(src, pos, tries.before)
        group = m.lastgroup
        if group == "sp":
            pos = m.end()
        elif group == "id":
            word = m.group()
            if word in _SITE_WORDS:
                lx.sites.append((len(kinds), depth))
            add_kind("id")
            add_value(word)
            add_start(pos)
            pos = m.end()
        elif group == "run":
            end = m.end()
            kinds.extend(itertools.repeat("punct", end - pos))
            values.extend(src[pos:end])
            starts.extend(range(pos, end))
            pos = end
        elif group == "open":
            opens.append(len(kinds))
            depth += 1
            add_kind("punct")
            add_value("{")
            add_start(pos)
            pos += 1
        elif group == "close" and not (holes and holes[-1] == depth):
            if opens:
                lx.closes[opens.pop()] = len(kinds) + 1
            depth -= 1
            add_kind("punct")
            add_value("}")
            add_start(pos)
            pos += 1
        elif group == "close" or group == "tick":
            # A template, or the part of a template after a ${} closes.
            pos, stray_tick = _template(src, pos, group == "tick", lx, holes, depth, stray_tick)
        elif group == "text":
            end, text = _scan_text(src, pos)
            add_kind("str")
            add_value(text)
            add_start(pos)
            pos = end
        elif group == "num":
            add_kind("num")
            add_value(m.group())
            add_start(pos)
            pos = m.end()
        else:
            pos = _slash(src, pos, lx, tries)
    return lx


class _RegexTries:
    """The failed scans of a regular expression on the line of the last one
    (P2-A). After :data:`REGEX_TRIES_PER_LINE` of them, a ``/`` before
    ``before`` is punctuation: the rest of the line is marked."""

    __slots__ = ("before", "fails", "line_end")

    def __init__(self) -> None:
        self.before, self.line_end, self.fails = -1, -1, 0

    def failed(self, src: str, pos: int) -> None:
        """Count a failed scan at *pos*. The last one that a line may take marks the rest of it."""
        line_end = src.find("\n", pos)
        line_end = len(src) if line_end < 0 else line_end
        if line_end != self.line_end:
            self.line_end, self.fails = line_end, 0
        self.fails += 1
        if self.fails >= REGEX_TRIES_PER_LINE:
            self.before = line_end


def _template(src: str, pos: int, tick: bool, lx: _Lexed, holes: list[int], depth: int,
              stray_tick: bool) -> tuple[int, bool]:
    """Read the template at the backtick at *pos* (*tick*), or the part of a
    template after the ``}`` at *pos* that closes a ``${``. Answers the index
    after it, and True once a backtick was stray (P2-1)."""
    if tick and stray_tick:  # a backtick after a stray one
        lx.add("punct", "`", pos)
        return pos + 1, True
    if not tick:
        holes.pop()
    end, text, hole, closed = _scan_template(src, pos + 1)
    if tick and not closed:  # a stray backtick
        lx.add("punct", "`", pos)
        return pos + 1, True
    if tick:
        lx.add("tplx" if hole else "tpl", text, pos)
    if hole:
        holes.append(depth)
    return end, stray_tick


def _slash(src: str, pos: int, lx: _Lexed, tries: _RegexTries) -> int:
    """Read the ``/`` at *pos*: a comment, a regular expression or punctuation.
    Answers the index after it. A scan that fails counts in *tries*, and the
    last one that a line may take marks the rest of the line (P1-1, P2-A)."""
    nxt = src[pos + 1:pos + 2]
    if nxt in ("/", "*"):  # a comment
        end = src.find("\n" if nxt == "/" else "*/", pos + 2)
        return len(src) if end < 0 else end + (0 if nxt == "/" else 2)
    if pos >= tries.before and _regex_ok(lx):
        end = _scan_regex(src, pos)
        if end is not None:
            lx.add("regex", src[pos:end], pos)
            return end
        tries.failed(src, pos)
    lx.add("punct", "/", pos)
    return pos + 1


class _Lines:
    """The lines of a source: the 1-based line of an offset, and whether a
    token is the first character of its line. Each line is read once."""

    def __init__(self, src: str) -> None:
        self.src = src
        self.starts = array("q", [0])
        self.starts.extend(m.end() for m in _NEWLINE.finditer(src))
        self.firsts: dict[int, int] = {}

    def line_of(self, offset: int) -> int:
        return bisect.bisect_right(self.starts, offset)

    def first_on_line(self, offset: int) -> bool:
        """True when only space comes before *offset* on its line."""
        row = self.line_of(offset) - 1
        first = self.firsts.get(row)
        if first is None:
            begin = self.starts[row]
            end = self.starts[row + 1] - 1 if row + 1 < len(self.starts) else len(self.src)
            line = self.src[begin:end]
            first = self.firsts[row] = begin + len(line) - len(line.lstrip())
        return first >= offset


# --- the import sites ---------------------------------------------------------


@dataclass(frozen=True)
class ImportSite:
    """One import of a file: its spec, or None for a computed name, and the
    1-based line of the spec."""

    spec: str | None
    line: int


def _from_clause(lx: _Lexed, k: int) -> int | None:
    """The token index of the spec of ``from "<spec>"`` at *k*, or None."""
    return k + 1 if lx.is_(k, "id", "from") and lx.literal(k + 1) is not None else None


def _static_spec(lx: _Lexed, k: int) -> tuple[int | None, bool]:
    """The token index of the spec of the ``import`` or ``export`` at *k*, and
    True for a type import. A statement with no source, such as ``export
    const``, gives None."""
    head = lx.values[k]
    j = k + 1
    if head == "import" and lx.literal(j) is not None:
        return j, False
    type_only = False
    if lx.is_(j, "id", "type") and not (lx.is_(j + 1, "id", "from") or lx.is_(j + 1, "punct", ",")
                                        or lx.is_(j + 1, "punct", "=")):
        type_only, j = True, j + 1
    if head == "import":
        if lx.is_(j, "id") and lx.values[j] != "from":
            j += 1
            if lx.is_(j, "punct", "="):
                return None, type_only  # import x = require("y"): the require reads it
            if lx.is_(j, "punct", ","):
                j += 1
        elif lx.is_(j, "id", "from") and lx.is_(j + 1, "id", "from"):
            j += 1  # import from from "x"
    if lx.is_(j, "punct", "{"):
        j = lx.closes.get(j, len(lx.kinds))
    elif lx.is_(j, "punct", "*"):
        j += 1
        if lx.is_(j, "id", "as") and lx.is_(j + 1, "id"):
            j += 2
    elif head == "export":
        return None, type_only
    return _from_clause(lx, j), type_only


def _call_spec(lx: _Lexed, k: int) -> tuple[bool, int | None, int]:
    """For ``import(`` or ``require(`` at *k*: True when it is a call, the
    token index of a literal name or None, and the token index to place the
    problem at."""
    if not lx.is_(k + 1, "punct", "("):
        return False, None, k
    if lx.literal(k + 2) is not None and (lx.is_(k + 3, "punct", ")") or lx.is_(k + 3, "punct", ",")):
        return True, k + 2, k + 2
    return True, None, k + 2 if k + 2 < len(lx.kinds) else k


def import_sites(src: str) -> list[ImportSite]:
    """Each import of the source *src* that the compile resolves: a static
    ``import``, an ``export ... from``, an ``import()`` and a ``require()``.
    A type import is left out. Linear in the length of *src*."""
    lx = _lex(src)
    if not lx.sites:
        return []
    lines = _Lines(src)
    out: list[ImportSite] = []
    for k, _depth in lx.sites:
        if lx.is_(k - 1, "punct", ".") or lx.is_(k - 1, "punct", "#"):
            continue
        word = lx.values[k]
        if word == "require" or (word == "import" and lx.is_(k + 1, "punct", "(")):
            call, spec, at = _call_spec(lx, k)
            if call:
                out.append(ImportSite(None if spec is None else lx.values[spec], lines.line_of(lx.starts[at])))
            continue
        if word == "import" and lx.is_(k + 1, "punct", "."):
            continue  # import.meta
        if not _starts_statement(lx, lines, k):
            continue  # a word of a text, such as the text of a JSX element
        spec, type_only = _static_spec(lx, k)
        if spec is not None and not type_only:
            out.append(ImportSite(lx.values[spec], lines.line_of(lx.starts[spec])))
    return out


def _starts_statement(lx: _Lexed, lines: _Lines, k: int) -> bool:
    """True when token *k* can start a statement: the first token of the file
    or of its line, or a token after ``;`` or ``}``."""
    if k == 0 or lx.is_(k - 1, "punct", ";") or lx.is_(k - 1, "punct", "}"):
        return True
    return lines.first_on_line(lx.starts[k])


# --- the check ----------------------------------------------------------------


def within_cap(files: Mapping[str, Any]) -> bool:
    """True when *files* hold at most :data:`MAX_FILES_BYTES` bytes of jsonb
    text, the cap of the files of a draft (``studio_paths.check_files_text``).
    PR 4172 review P1-1: the check reads no file map over the cap."""
    try:
        return len(json.dumps(dict(files), ensure_ascii=False).encode("utf-8")) <= MAX_FILES_BYTES
    except (TypeError, ValueError, UnicodeEncodeError):
        return False


class _CompileMaps:
    """The compile map of each file of a stored file map, each map made once.
    A file of a folder screen (a folder ``screens/<name>/`` with an
    ``index.tsx``) takes the files of that folder. Each other file takes each
    file outside ``modules/``, as ``draftScreens.ts`` builds the map."""

    def __init__(self, files: Mapping[str, str]) -> None:
        self.files = files
        self.folders: dict[str, dict[str, str]] = {}
        self.flat: dict[str, str] | None = None

    def of(self, stored: str) -> tuple[dict[str, str], str]:
        """The compile map of the file *stored* and its path in that map."""
        parts = stored.split("/")
        if len(parts) > 2:
            prefix = f"{parts[0]}/{parts[1]}/"
            if prefix + SCREEN_ENTRY in self.files:
                if prefix not in self.folders:
                    self.folders[prefix] = {p[len(prefix):]: t for p, t in self.files.items() if p.startswith(prefix)}
                return self.folders[prefix], stored[len(prefix):]
        if self.flat is None:
            self.flat = {p: t for p, t in self.files.items() if p.split("/")[0].lower() != MODULES_DIR}
        return self.flat, stored


def screen_import_problems(files: Mapping[str, str], *, code_first: bool, maps: bool = False,
                           policy: ImportPolicy | None = None) -> list[dict[str, Any]]:
    """A problem ``{file, line, path, message}`` for each import of a file
    under ``screens/`` of the stored file map *files* that the Studio compile
    refuses. ``file`` is the folder path, such as ``pages/visits/index.tsx``.
    *code_first* is ``code_first_on`` of the org: without it, the compile
    refuses each curated library too. It has no default, so each caller picks.
    *maps* is ``maps_on`` of the org. It is off by default, so a caller that
    does not ask it refuses each map import.

    A file map over the cap of a draft gives no problem, and the check reads
    none of it (:func:`within_cap`). The join of a folder refuses such a map
    first. CPU work: the routes run it in a thread (``asyncio.to_thread``)."""
    policy = policy or load_policy()
    if not within_cap(files):
        return []
    compile_maps = _CompileMaps(files)
    out: list[dict[str, Any]] = []
    for stored in sorted(files):
        text = files[stored]
        if not stored.startswith(f"{SCREENS_DIR}/") or not CODE_FILE.search(stored) or not isinstance(text, str):
            continue
        cmap, importer = compile_maps.of(stored)
        for site in import_sites(text):
            why = (policy.computed_text if site.spec is None
                   else refusal(site.spec, importer, cmap, policy, vendors=code_first, maps=maps))
            if why is not None:
                out.append({"file": folder_path(stored), "line": site.line, "path": None, "message": why})
    return out
