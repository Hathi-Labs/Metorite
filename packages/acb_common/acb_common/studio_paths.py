"""The path and size rules of the files of a Studio draft (WS-STU G8a, CE-3a, L1b-2, ONE-3).

Spec: ``project-docs/specs/app_store.md`` §6 (PUB-2a). These rules lived in
the gateway ``studio/packages_store.py``. PUB-2a moves them here, so the
gateway store and the release ingest of the Console read ONE rule. The
gateway imports each name from this module and defines none of them.

Each refusal raises :class:`StudioPathError`. Its :attr:`~StudioPathError.message`
is the exact sentence of the rule. The refusal names the rule, never a path
and never the text of a file. The gateway puts the sentence in a
``PackageStoreError`` at ``$.files``, so each answer stays byte-equal.

``checkFilePaths``, ``isSourceFile`` and ``isScreenSource`` of
``workbench/control_plane/src/lib/studio/filePaths.ts`` and ``draftScreens.ts``
are the client twins. ``tests/fixtures/studio_file_path_cases.json`` and
``tests/fixtures/studio_screen_source_cases.json`` pin both sides.

Pure: no I/O and no gateway import. The checks of a file body (the key shapes
and the hidden characters) stay in the gateway, because they read
``acb_skills``, and ``acb_common`` must not import it.

Fence: ``tests/unit/test_studio_paths_one_home.py`` fails on a second
``def check_file_paths`` or a second ``def is_module_path`` under ``apps/``
or ``packages/``.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping

__all__ = [
    "AGENTS_FILE",
    "FILE_EXTENSIONS",
    "LISTING_FILE",
    "MAX_FILES_BYTES",
    "MAX_FILE_PATH_CHARS",
    "MAX_FILE_PATH_DEPTH",
    "MAX_MANIFEST_BYTES",
    "MODULES_DIR",
    "MODULE_FILES",
    "MODULE_NAME",
    "MODULE_PATH_TEXT",
    "SCREENS_DIR",
    "WINDOWS_RESERVED",
    "StudioPathError",
    "check_file_paths",
    "check_files_text",
    "code_paths",
    "is_module_path",
    "is_screen_source",
    "is_source_file",
    "only_code_files",
    "only_module_files",
]

#: The bound of the CHECK ``apps_manifest_package``: the JSON text of a
#: manifest, in bytes (1 MiB). A2's ``MAX_DOC_BYTES`` is the same number.
MAX_MANIFEST_BYTES = 1048576
#: The bound of the CHECK ``app_versions_files`` (SBX-5a): the jsonb text of
#: the files of a version, in bytes (5 MiB, STU-CAP-1).
MAX_FILES_BYTES = 5242880
#: G8a. The longest path of one draft file, in characters.
MAX_FILE_PATH_CHARS = 200
#: G8a. The most segments in the path of one draft file.
MAX_FILE_PATH_DEPTH = 8
#: G8a. The extensions of a draft file. A module file of CE-3a has no
#: extension rule: :func:`is_module_path` names its shape.
FILE_EXTENSIONS = (".ts", ".tsx")
#: CE-3a. The first folder of a module path: ``modules/<name>/<file>``.
MODULES_DIR = "modules"
#: CE-3a. The five files of one module. They are a copy of ``PACKAGE_FILES``
#: in ``acb_skills/user_tool_build.py``, because ``acb_common`` does not
#: import ``acb_skills``. Fence:
#: ``test_studio_module_merge.py::test_the_module_files_are_the_package_files``.
MODULE_FILES = ("SKILL.md", "tool.json", "main.py", "requirements.lock", "smoke.json")
#: CE-3a. The name of one module: the second part of a module path.
MODULE_NAME = re.compile(r"[a-z][a-z0-9_]{0,39}", re.ASCII)
#: L1b D3. The first folder of a screen: ``screens/<Name>.tsx`` (L1b-2 D9),
#: or the old shape ``screens/<name>/index.tsx``. ``studio_folder`` shows it
#: as ``pages/``.
SCREENS_DIR = "screens"
#: ONE-3 (``ai_studio.md`` §6.5). The rules for a coding agent, at the top level
#: of the folder, in this exact case. It is not a ``.ts`` file, but the code
#: right and the approve rule count it as code (:func:`code_paths`).
AGENTS_FILE = "AGENTS.md"
#: PUB-2a (``app_store.md`` §4). The facts of a release, at the top level of the
#: folder, in this exact case. It runs nothing, so it is the one file that is
#: not code (:func:`code_paths`). :data:`AGENTS_FILE` stays code.
LISTING_FILE = "listing.json"
#: CE-3a. The refusal of a path under ``modules/`` that is not a module file,
#: and of a bad module name. ``filePaths.ts`` gives the same sentence.
MODULE_PATH_TEXT = ("Each path under modules/ is a module file, modules/<name>/<file>. The name "
                    "starts with a to z, and has only a to z, 0 to 9 and _, up to 40 "
                    "characters. The name is not a Windows name, such as con. The file is "
                    "SKILL.md, tool.json, main.py, requirements.lock or smoke.json.")
#: G8a. The reserved names of a Windows disk. A path segment whose stem (the
#: text before its first ``.``) is one of these, in any case, is refused.
WINDOWS_RESERVED = frozenset({"CON", "PRN", "AUX", "NUL",
                              *(f"COM{n}" for n in range(1, 10)),
                              *(f"LPT{n}" for n in range(1, 10))})

_FILE_SEGMENT = re.compile(r"[A-Za-z0-9._-]+", re.ASCII)


class StudioPathError(ValueError):
    """A path or the size of the draft files breaks a rule of this module.
    :attr:`message` is the exact sentence of the rule. It names no path and
    no file text. The gateway puts it in a ``PackageStoreError`` at
    ``$.files``."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def check_files_text(files: object) -> str:
    """The size half of the check of the files of a version (SBX-5a). Answers
    the jsonb text of *files* with the default separators, for the database.

    *files* is a map of path to text. A path is text that is not empty. No
    path or text holds a NUL character or a lone surrogate, because jsonb
    refuses the first and UTF-8 has no form for the second. The jsonb text
    holds at most :data:`MAX_FILES_BYTES` bytes. With text values only, the
    byte count of ``json.dumps`` with its default separators is the count of
    ``octet_length(files::text)`` that the CHECK makes. The gateway
    ``packages_store.check_files`` adds the SHA-256."""
    if not isinstance(files, Mapping):
        raise StudioPathError("The files are a JSON object of path to text.")
    for path, body in files.items():
        if not isinstance(path, str) or not path:
            raise StudioPathError("Each path must be text that is not empty.")
        if not isinstance(body, str):
            raise StudioPathError("The content of each file must be text.")
        if "\x00" in path or "\x00" in body:
            raise StudioPathError("A path or a file holds a NUL character. Remove it.")
    try:
        encoded = json.dumps(dict(files), ensure_ascii=False)
        size = len(encoded.encode("utf-8"))
    except UnicodeEncodeError as exc:
        raise StudioPathError("A path or a file holds a lone surrogate. Remove it.") from exc
    if size > MAX_FILES_BYTES:
        raise StudioPathError(
            f"The files are larger than {MAX_FILES_BYTES // 1048576} MiB. Shorten them.")
    return encoded


def _check_path_segment(segment: str) -> None:
    """Refuse one segment of a draft file path (G8a). See :func:`check_file_paths`."""
    if segment in ("", ".", ".."):
        raise StudioPathError("A path holds an empty, a . or a .. part.")
    if not _FILE_SEGMENT.fullmatch(segment):
        raise StudioPathError("Each part of a path uses only A to Z, a to z, 0 to 9, ., _ and -.")
    if segment.startswith("-") or segment.endswith((".", " ")):
        raise StudioPathError("A part of a path starts with - or ends with a . or a space.")
    if segment.split(".", 1)[0].upper() in WINDOWS_RESERVED:
        raise StudioPathError("A part of a path is a reserved Windows name, such as CON or "
                              "COM1. Rename it.")


def is_module_path(path: object) -> bool:
    """True when *path* is ``modules/<name>/<file>`` at depth 3 exactly (CE-3a).
    ``<name>`` matches :data:`MODULE_NAME`, and ``<file>`` is one of
    :data:`MODULE_FILES`. ``<name>`` is no Windows name either. The ONE
    predicate of a module file: the path rule,
    the member save and the merge all read it."""
    if not isinstance(path, str):
        return False
    parts = path.split("/")
    return (len(parts) == 3 and parts[0] == MODULES_DIR and _good_module_name(parts[1])
            and parts[2] in MODULE_FILES)


def _good_module_name(name: object) -> bool:
    """True when *name* matches :data:`MODULE_NAME` and is not a reserved
    Windows name (:data:`WINDOWS_RESERVED`). The name holds no ``.``, so the
    whole name is its stem."""
    return (isinstance(name, str) and MODULE_NAME.fullmatch(name) is not None
            and name.upper() not in WINDOWS_RESERVED)


def only_module_files(paths: object) -> bool:
    """True when *paths* hold one file or more, and each path is a module file
    (:func:`is_module_path`, CE-4a decision 1). A screen file, a tool file
    at the top level or an empty set gives False. The gateway
    ``holds_screen_files`` keeps its meaning for its other callers."""
    if paths is None or isinstance(paths, str | bytes):
        return False
    try:
        listed = list(paths)  # type: ignore[call-overload]
    except TypeError:
        return False
    return len(listed) > 0 and all(is_module_path(p) for p in listed)


def is_source_file(path: object) -> bool:
    """True when *path* alone passes each path rule of :func:`check_file_paths`
    (:func:`_check_one_path`), and it is a ``.ts`` or ``.tsx`` file outside
    ``modules/`` in any case (L1b-2 D9). A module file, :data:`AGENTS_FILE`
    and :data:`LISTING_FILE` are not. The approve takes such a file
    (:func:`only_code_files`), so the approver reads it and the hash covers
    it. ``isSourceFile`` of
    ``workbench/.../studio/filePaths.ts`` is its client twin, and
    ``tests/fixtures/studio_screen_source_cases.json`` pins both."""
    if not isinstance(path, str):
        return False
    try:
        _check_one_path(path)
    except StudioPathError:
        return False
    return (path.split("/")[0].lower() != MODULES_DIR
            and path not in (AGENTS_FILE, LISTING_FILE))


def code_paths(paths: object) -> list[object]:
    """The paths of *paths* that are code: each path but :data:`LISTING_FILE`
    (PUB-2a, ``app_store.md`` §4 items 5 and 6). *paths* is the files of a
    version as a map, or their paths as a list. None, text, bytes and a value
    that is not a collection give an empty list.

    The ONE predicate of the files that the code right, the approve rule and
    the screen file rule read. Only the exact top-level ``listing.json`` drops
    out. Each other value stays, a look-alike and a value that is not text
    too, so a check that reads this list fails closed. :data:`AGENTS_FILE`
    stays: it is code."""
    if paths is None or isinstance(paths, str | bytes):
        return []
    try:
        listed = list(paths)  # type: ignore[call-overload]
    except TypeError:
        return []
    return [p for p in listed if not (isinstance(p, str) and p == LISTING_FILE)]


def is_screen_source(path: object) -> bool:
    """True when *path* is a file that a screen compiles (L1b-2 D9): an
    :func:`is_source_file` with no segment that starts with ``.``. The
    compiler of the browser refuses such a segment (``PATH_RE`` of
    ``screenCompile.ts``), and one such file would fail the whole map. So a
    file such as ``lib/.helpers.ts`` is approved and hashed, and it never
    runs: no viewer read and no compile map holds it. ``screens/<Name>.tsx``
    is a screen, and each other such file is part of its compile map, as in
    G16 decision B. The old shape ``screens/<name>/index.tsx`` is such a file
    too. The viewer read reads it. ``isScreenSource`` of
    ``workbench/.../studio/draftScreens.ts`` is its client twin, and
    ``tests/fixtures/studio_screen_source_cases.json`` pins both."""
    return is_source_file(path) and not any(
        part.startswith(".") for part in str(path).split("/"))


def only_code_files(paths: object, *, screens: bool) -> bool:
    """True when the code paths of *paths* (:func:`code_paths`) are one file
    or more, and each is a module file, or, when *screens* is exactly True,
    :data:`AGENTS_FILE` or a source file (:func:`is_source_file`, L1b-2 D9).
    With *screens* False it is :func:`only_module_files` of the code paths,
    which takes no :data:`AGENTS_FILE` (CE-4a decision 1). PUB-2a:
    :data:`LISTING_FILE` beside the code changes no answer, and alone it
    gives False, because it is not code."""
    listed = code_paths(paths)
    if screens is not True:
        return only_module_files(listed)
    return len(listed) > 0 and all(
        is_module_path(p) or p == AGENTS_FILE or is_source_file(p) for p in listed)


def check_file_paths(files: object) -> None:
    """Refuse a draft file path that is not safe (G8a). Raises
    :class:`StudioPathError`. The refusal names the rule, never the path and
    never the text.

    A path is relative and POSIX. Each segment matches ``[A-Za-z0-9._-]+``,
    and no segment is empty, ``.`` or ``..``. No leading ``/``, no ``\\``, no
    ``:`` and no control character. At most :data:`MAX_FILE_PATH_CHARS`
    characters and :data:`MAX_FILE_PATH_DEPTH` segments. The last segment
    ends in one of :data:`FILE_EXTENSIONS`, with a name before it.

    A disk that folds case, or a Windows disk, must hold the files too. So no
    segment starts with ``-`` or ends with ``.`` or a space, and no segment
    has the stem of a reserved Windows name (:data:`WINDOWS_RESERVED`, in any
    case, with any extension). Two paths that differ only in case are
    refused. A file and a folder of one name are refused, and so are two
    folders whose names differ only in case.

    CE-3a adds one shape: a module file (:func:`is_module_path`) needs no
    extension. Each other path under ``modules/``, a TS file too, gets
    :data:`MODULE_PATH_TEXT`, after the depth rule and before the segment
    rules. So only module files live under ``modules/``. A ``tool.json`` at
    the top level stays refused, with the G8a sentence.

    CE-3c: the first segment matches ``modules`` in any case. The check does
    not normalise the path, and :func:`is_module_path` keeps
    :data:`MODULES_DIR` exact. So ``Modules/x.ts`` and ``Modules/x/main.py``
    get :data:`MODULE_PATH_TEXT`.

    ONE-3 adds one more shape: :data:`AGENTS_FILE` at the top level needs no
    ``.ts`` or ``.tsx`` extension. ``agents.md`` and ``docs/AGENTS.md`` stay
    refused, with the G8a sentence.

    PUB-2a adds the last shape: :data:`LISTING_FILE` at the top level, in this
    exact case. ``Listing.json``, ``docs/listing.json`` and
    ``screens/listing.json`` stay refused, with the G8a sentence. A
    ``modules/<name>/listing.json`` gets :data:`MODULE_PATH_TEXT`."""
    if not isinstance(files, Mapping):
        raise StudioPathError("The files are a JSON object of path to text.")
    folded_files: set[str] = set()
    folders: dict[str, str] = {}  # the case-folded folder prefix -> the prefix as sent
    for path in files:
        _check_one_path(path)
        segments = path.split("/")
        key = path.lower()  # ASCII only after the segment rule
        if key in folded_files:
            raise StudioPathError("Two paths differ only in case. Rename one of them.")
        folded_files.add(key)
        for depth in range(1, len(segments)):
            prefix = "/".join(segments[:depth])
            seen = folders.setdefault(prefix.lower(), prefix)
            if seen != prefix:
                raise StudioPathError("Two folders differ only in case. Rename one of them.")
    if folded_files & folders.keys():
        raise StudioPathError("A file and a folder have the same name. Rename one of them.")


def _check_one_path(path: object) -> None:
    """The rules of :func:`check_file_paths` that read one path alone, in
    their order. Raises :class:`StudioPathError` with the first refusal.
    The rules that compare two paths stay in :func:`check_file_paths`.
    :func:`is_source_file` reads it too, so the approve and the draft save
    keep one rule (L1b-2 D9)."""
    if not isinstance(path, str) or not path:
        raise StudioPathError("Each path must be text that is not empty.")
    if len(path) > MAX_FILE_PATH_CHARS:
        raise StudioPathError(f"A path is longer than {MAX_FILE_PATH_CHARS} characters.")
    if path.startswith("/"):
        raise StudioPathError("A path is relative. Remove the first /.")
    if any(ch in path for ch in "\\:") or any(ord(ch) < 32 or ord(ch) == 127 for ch in path):
        raise StudioPathError("A path holds a \\, a : or a control character. Use / only.")
    segments = path.split("/")
    if len(segments) > MAX_FILE_PATH_DEPTH:
        raise StudioPathError(f"A path has more than {MAX_FILE_PATH_DEPTH} folders and files.")
    if segments[0].lower() == MODULES_DIR and not is_module_path(path):
        raise StudioPathError(MODULE_PATH_TEXT)
    for segment in segments:
        _check_path_segment(segment)
    name = segments[-1]
    ext = next((e for e in FILE_EXTENSIONS if name.endswith(e)), None)
    if ((ext is None or len(name) == len(ext)) and not is_module_path(path)
            and path not in (AGENTS_FILE, LISTING_FILE)):
        raise StudioPathError("Each file is a .ts or a .tsx file with a name.")
