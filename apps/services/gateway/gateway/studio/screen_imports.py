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
gives for six specs (``refusals``), and ``tests/unit/test_studio_screen_imports.py``
holds this port equal to each one.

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

import functools
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from acb_common.studio_folder import folder_path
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
    and the text of a computed import."""

    runtime: tuple[str, ...]
    vendors: tuple[str, ...]
    computed_text: str


@functools.lru_cache(maxsize=1)
def load_policy() -> ImportPolicy:
    """The policy of ``screen_imports.json``, read once."""
    data = screen_imports()
    return ImportPolicy(
        runtime=tuple(str(s) for s in data["runtime"]),
        vendors=tuple(str(v["spec"]) for v in data["vendors"]),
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


def refusal(spec: str, importer: str, files: Mapping[str, Any], policy: ImportPolicy | None = None) -> str | None:
    """The text of the refusal of the import *spec* in the file *importer* of
    the compile map *files*, or None when the import resolves. The words are
    the words of ``resolveScreenImport`` of ``screenCompile.ts``."""
    policy = policy or load_policy()
    if spec.startswith(("./", "../")):
        base = _join(importer, spec)
        if base is not None:
            if any(base + ext and (base + ext) in files for ext in EXTENSIONS):
                return None
            if base.split("/")[0].lower() == MODULES_DIR:
                return (f'A screen may not import "{spec}". A file under modules/ runs on the server, '
                        "and a screen runs in the browser.")
        return f'The file "{spec}" is not a file of this screen.'
    if spec in policy.runtime or spec in policy.vendors:
        return None
    hint = " Draw icons with Icon from @cc/ui/blocks." if spec == "lucide-react" or spec.startswith(
        "lucide-react/") else ""
    return (f'A screen may not import "{spec}". A screen imports a file of its own, '
            f"{', '.join(policy.runtime)}, or one of these libraries: {', '.join(policy.vendors)}.{hint}")


# --- the lexer ----------------------------------------------------------------


@dataclass(frozen=True)
class _Tok:
    kind: str  # "id", "str", "tpl" (a template with no ${}), "tplx", "regex", "num", "punct"
    value: str
    start: int


#: The words after which a ``/`` starts a regular expression.
_BEFORE_EXPR = frozenset({"return", "typeof", "instanceof", "in", "of", "new", "delete", "void",
                          "throw", "case", "do", "else", "yield", "await"})
_IDENT_START = re.compile(r"[A-Za-z_$\u0080-￿]")
_IDENT = re.compile(r"[A-Za-z0-9_$\u0080-￿]*")
_NUMBER = re.compile(r"[0-9][0-9A-Za-z_.]*")
_SPACE = " \t\r\n\f\v\u00a0\ufeff\u2028\u2029"


def _regex_ok(last: _Tok | None) -> bool:
    if last is None:
        return True
    if last.kind == "punct":
        return last.value not in (")", "]", "}")
    return last.kind == "id" and last.value in _BEFORE_EXPR


def _scan_template(src: str, j: int) -> tuple[int, str, bool]:
    """Scan a template from *j*, just after a backtick or a ``}``. Answers the
    index after the end, the text, and True when a ``${`` ends the part."""
    buf: list[str] = []
    n = len(src)
    while j < n:
        ch = src[j]
        if ch == "\\":
            buf.append(src[j + 1:j + 2])
            j += 2
            continue
        if ch == "`":
            return j + 1, "".join(buf), False
        if src.startswith("${", j):
            return j + 2, "".join(buf), True
        buf.append(ch)
        j += 1
    return n, "".join(buf), False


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


def _scan_regex(src: str, i: int) -> int | None:
    """The index after the regular expression at *i*, or None when no ``/`` on its line ends it."""
    j, in_class, n = i + 1, False, len(src)
    while j < n and src[j] != "\n":
        if src[j] == "\\":
            j += 2
            continue
        if src[j] == "[":
            in_class = True
        elif src[j] == "]":
            in_class = False
        elif src[j] == "/" and not in_class:
            return j + 1 + len(_IDENT.match(src, j + 1).group(0))
        j += 1
    return None


def _skip(src: str, i: int) -> int | None:
    """The index after the space or the comment at *i*, or None when none is there."""
    if src[i] in _SPACE:
        return i + 1
    if src.startswith("//", i):
        end = src.find("\n", i)
        return len(src) if end < 0 else end
    if src.startswith("/*", i):
        end = src.find("*/", i + 2)
        return len(src) if end < 0 else end + 2
    return None


def _tokens(src: str) -> list[_Tok]:
    """The tokens of a TS or JS source, with no comment. A text or a regular
    expression ends at the end of its line, so a quote in the text of a JSX
    element hides at most the rest of one line."""
    toks: list[_Tok] = []
    holes: list[int] = []  # the brace depth at each open ${ of a template
    depth = 0
    i, n = 0, len(src)
    while i < n:
        ch = src[i]
        after = _skip(src, i)
        if after is not None:
            i = after
        elif ch in "\"'":
            end, text = _scan_text(src, i)
            toks.append(_Tok("str", text, i))
            i = end
        elif ch == "`" or (ch == "}" and holes and holes[-1] == depth):
            if ch == "}":
                holes.pop()
            j, text, hole = _scan_template(src, i + 1)
            if ch == "`":
                toks.append(_Tok("tplx" if hole else "tpl", text, i))
            if hole:
                holes.append(depth)
            i = j
        elif ch == "/" and _regex_ok(toks[-1] if toks else None) and (end := _scan_regex(src, i)) is not None:
            toks.append(_Tok("regex", src[i:end], i))
            i = end
        elif _IDENT_START.match(ch):
            m = _IDENT.match(src, i + 1)
            toks.append(_Tok("id", src[i:m.end()], i))
            i = m.end()
        elif ch.isdigit():
            m = _NUMBER.match(src, i)
            toks.append(_Tok("num", m.group(0), i))
            i = m.end()
        else:
            depth += {"{": 1, "}": -1}.get(ch, 0)
            toks.append(_Tok("punct", ch, i))
            i += 1
    return toks


# --- the import sites ---------------------------------------------------------


@dataclass(frozen=True)
class ImportSite:
    """One import of a file: its spec, or None for a computed name, and the
    1-based line of the spec."""

    spec: str | None
    line: int


def _literal(tok: _Tok | None) -> str | None:
    return tok.value if tok is not None and tok.kind in ("str", "tpl") else None


def _is(tok: _Tok | None, kind: str, value: str | None = None) -> bool:
    return tok is not None and tok.kind == kind and (value is None or tok.value == value)


def _after_braces(toks: list[_Tok], k: int) -> int:
    """The index after the ``}`` that closes the ``{`` at *k*."""
    level = 0
    while k < len(toks):
        if _is(toks[k], "punct", "{"):
            level += 1
        elif _is(toks[k], "punct", "}"):
            level -= 1
            if level == 0:
                return k + 1
        k += 1
    return k


def _from_clause(toks: list[_Tok], k: int) -> _Tok | None:
    """The spec token of ``from "<spec>"`` at *k*, or None."""
    at = toks[k] if k < len(toks) else None
    nxt = toks[k + 1] if k + 1 < len(toks) else None
    return nxt if _is(at, "id", "from") and _literal(nxt) is not None else None


def _static_spec(toks: list[_Tok], k: int) -> tuple[_Tok | None, bool]:
    """The spec of the ``import`` or ``export`` at *k*, and True for a type
    import. A statement with no source, such as ``export const``, gives None."""
    get = lambda at: toks[at] if at < len(toks) else None  # noqa: E731
    head = toks[k].value
    j = k + 1
    if head == "import" and _literal(get(j)) is not None:
        return get(j), False
    type_only = False
    if _is(get(j), "id", "type") and not (_is(get(j + 1), "id", "from") or _is(get(j + 1), "punct", ",")
                                         or _is(get(j + 1), "punct", "=")):
        type_only, j = True, j + 1
    if head == "import":
        if _is(get(j), "id") and get(j).value != "from":
            j += 1
            if _is(get(j), "punct", "="):
                return None, type_only  # import x = require("y"): the require reads it
            if _is(get(j), "punct", ","):
                j += 1
        elif _is(get(j), "id", "from") and _is(get(j + 1), "id", "from"):
            j += 1  # import from from "x"
    if _is(get(j), "punct", "{"):
        j = _after_braces(toks, j)
    elif _is(get(j), "punct", "*"):
        j += 1
        if _is(get(j), "id", "as") and _is(get(j + 1), "id"):
            j += 2
    elif head == "export":
        return None, type_only
    return _from_clause(toks, j), type_only


def _call_spec(toks: list[_Tok], k: int) -> tuple[bool, _Tok | None, _Tok]:
    """For ``import(`` or ``require(`` at *k*: True when it is a call, the spec
    token of a literal name or None, and the token to place the problem at."""
    paren = toks[k + 1] if k + 1 < len(toks) else None
    if not _is(paren, "punct", "("):
        return False, None, toks[k]
    arg = toks[k + 2] if k + 2 < len(toks) else None
    after = toks[k + 3] if k + 3 < len(toks) else None
    if _literal(arg) is not None and (_is(after, "punct", ")") or _is(after, "punct", ",")):
        return True, arg, arg
    return True, None, arg if arg is not None else toks[k]


def import_sites(src: str) -> list[ImportSite]:
    """Each import of the source *src* that the compile resolves: a static
    ``import``, an ``export ... from``, an ``import()`` and a ``require()``.
    A type import is left out."""
    toks = _tokens(src)
    lines = _line_starts(src)
    out: list[ImportSite] = []
    for k, tok in enumerate(toks):
        if tok.kind != "id" or tok.value not in ("import", "export", "require"):
            continue
        prev = toks[k - 1] if k else None
        if _is(prev, "punct", ".") or _is(prev, "punct", "#"):
            continue
        if tok.value == "require" or (tok.value == "import" and _is(toks[k + 1] if k + 1 < len(toks) else None,
                                                                    "punct", "(")):
            call, spec, at = _call_spec(toks, k)
            if call:
                out.append(ImportSite(None if spec is None else spec.value, _line_of(lines, at.start)))
            continue
        if tok.value == "import" and _is(toks[k + 1] if k + 1 < len(toks) else None, "punct", "."):
            continue  # import.meta
        if not _starts_statement(src, prev, tok):
            continue  # a word of a text, such as the text of a JSX element
        spec, type_only = _static_spec(toks, k)
        if spec is not None and not type_only:
            out.append(ImportSite(spec.value, _line_of(lines, spec.start)))
    return out


def _starts_statement(src: str, prev: _Tok | None, tok: _Tok) -> bool:
    """True when *tok* can start a statement: the first token of the file or of
    its line, or a token after ``;`` or ``}``."""
    if prev is None or _is(prev, "punct", ";") or _is(prev, "punct", "}"):
        return True
    line_start = src.rfind("\n", 0, tok.start) + 1
    return not src[line_start:tok.start].strip()


def _line_starts(src: str) -> list[int]:
    return [0] + [m.end() for m in re.finditer("\n", src)]


def _line_of(starts: list[int], offset: int) -> int:
    lo, hi = 0, len(starts) - 1
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if starts[mid] <= offset:
            lo = mid
        else:
            hi = mid - 1
    return lo + 1


# --- the check ----------------------------------------------------------------


def _compile_map(files: Mapping[str, str], stored: str) -> tuple[dict[str, str], str]:
    """The compile map of the file *stored* and its path in that map. A file
    of a folder screen (a folder ``screens/<name>/`` with an ``index.tsx``)
    takes the files of that folder. Each other file takes each file outside
    ``modules/``, as ``draftScreens.ts`` builds the map."""
    parts = stored.split("/")
    if len(parts) > 2:
        prefix = f"{parts[0]}/{parts[1]}/"
        if prefix + SCREEN_ENTRY in files:
            return {p[len(prefix):]: t for p, t in files.items() if p.startswith(prefix)}, stored[len(prefix):]
    flat = {p: t for p, t in files.items() if p.split("/")[0].lower() != MODULES_DIR}
    return flat, stored


def screen_import_problems(files: Mapping[str, str], policy: ImportPolicy | None = None) -> list[dict[str, Any]]:
    """A problem ``{file, line, path, message}`` for each import of a file
    under ``screens/`` of the stored file map *files* that the Studio compile
    refuses. ``file`` is the folder path, such as ``pages/visits/index.tsx``."""
    policy = policy or load_policy()
    out: list[dict[str, Any]] = []
    for stored in sorted(files):
        text = files[stored]
        if not stored.startswith(f"{SCREENS_DIR}/") or not CODE_FILE.search(stored) or not isinstance(text, str):
            continue
        cmap, importer = _compile_map(files, stored)
        for site in import_sites(text):
            why = policy.computed_text if site.spec is None else refusal(site.spec, importer, cmap, policy)
            if why is not None:
                out.append({"file": folder_path(stored), "line": site.line, "path": None, "message": why})
    return out
