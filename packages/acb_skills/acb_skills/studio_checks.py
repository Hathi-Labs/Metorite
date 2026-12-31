"""The pure checks of a whole Studio app (STU-ISO-1, task 7363).

``gateway/studio/packages_store.py`` owned this code. It reads a manifest, a file
map or two drafts, and it answers a text, a hash or a refusal. It opens no session
and no socket, and it reads no environment. The store still gives each name as
``packages_store.<name>``, because the routes and the tests read them there.

**Two callers run it.** A small app runs in a thread of the caller. An app above the
size of :mod:`acb_skills.studio_child` runs in a confined child process,
``studio_child_worker.py``. So this module must stay importable with no package
``__init__``: it imports the standard library, ``acb_common`` data modules and two
pure modules of this package. ``tests/unit/test_studio_child.py`` holds that.

Never call a check from an ``async def``. Use the gates of ``studio_child``. Fence:
``tests/unit/test_studio_checks_off_the_loop.py``.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Collection, Iterator, Mapping
from contextlib import contextmanager
from typing import Any

from acb_common.bounded_diff import Budget, TooFar, unified_diff
from acb_common.secret_shapes import CODE_KEY_SHAPES, holds_code_key_shape
from acb_common.studio_fields import RESTRICTED
from acb_common.studio_folder import (
    MAX_PLACED,
    FolderRefused,
    file_sha,
    is_manifest_file,
    join_folder,
    place_errors,
    stored_path,
)
from acb_common.studio_limits import (
    LIMIT_CODE,
    LIMIT_EXCEEDED,
    LIMIT_MANIFEST,
    LIMITS,
    check_source_size,
    source_limit_text,
)
from acb_common.studio_manifest import (
    MAX_LIST_ITEMS,
    ManifestError,
    core_read_problems,
    held_targets,
    validate_manifest,
)
from acb_common.studio_paths import (
    MAX_FILES_BYTES,
    MAX_MANIFEST_BYTES,
    StudioPathError,
    check_file_paths,
    check_files_text,
)
from acb_common.studio_sensitivity import field_reads, read_problems

from acb_skills.hidden_text import first_hidden, hidden_problem
from acb_skills.studio_record_actions import complete_record_actions

#: G8a. The kind of the limits of ``acb_common.studio_limits`` for a draft file.
FILES_LIMIT_KIND = "browser"

#: STU-ISO-1. The most files of a folder that a join reads. A folder that passes holds at
#: most 2,000 stored files, because :func:`check_draft_files` counts each file that is no
#: part of the manifest. The margin is the most parts that a valid manifest has: one file
#: for each object, page and workflow, where each list holds at most ``MAX_LIST_ITEMS``,
#: and the three single parts: the app itself and the two files of its skill. So no folder over this
#: number can pass, and :func:`_too_many_files` refuses it before the join walks it.
MAX_MANIFEST_FILES = 3 * MAX_LIST_ITEMS + 3
MAX_FOLDER_FILES = LIMITS[FILES_LIMIT_KIND]["source_files"] + MAX_MANIFEST_FILES

#: A float of this size or more is refused. See :func:`first_bad_value`.
MAX_FLOAT = 1e15


class PackageStoreError(ValueError):
    """A write or a read that the store refuses before it reaches the database.

    ``errors`` holds each refusal as a JSON path and one sentence, in the
    shape of A2's :class:`~acb_common.studio_manifest.ManifestError`.
    """

    def __init__(self, message: str, errors: list[ManifestError] | None = None) -> None:
        super().__init__(message)
        self.errors: list[ManifestError] = list(errors or [])

    @property
    def paths(self) -> list[str]:
        """The JSON path of each refusal."""
        return [e.path for e in self.errors]


def _refuse(path: str, message: str) -> PackageStoreError:
    return PackageStoreError(
        "The manifest is not valid.", [ManifestError(path=path, message=message)])


def _path(loc: list[Any]) -> str:
    """A JSON path in the form of A2: ``$``, ``.key`` and ``[index]``."""
    out = "$"
    for part in loc:
        out += f"[{part}]" if isinstance(part, int) else f".{part}"
    return out


def first_bad_value(doc: Any) -> ManifestError | None:
    """The first value, a key too, that jsonb refuses or writes longer.

    jsonb refuses the NUL character. A key that is not text is not JSON, and
    JSON would turn it into text. Postgres writes each jsonb number with all
    its digits, so a float in exponent form (1e308 becomes 309 digits) grows
    past the measured size. A lone surrogate has no UTF-8 form, and
    :func:`_manifest_text` refuses it when it encodes the text.

    Iterative. :func:`validate_manifest` runs first and bounds the depth.

    This is the ONE copy of the check. The install store of the package host
    (``package_host/store.py``) calls it for each contribution payload. That
    caller runs no :func:`validate_manifest`, so it bounds the depth first.
    """
    stack: list[tuple[Any, list[Any]]] = [(doc, [])]
    while stack:
        node, loc = stack.pop()
        if isinstance(node, str):
            if "\x00" in node:
                return ManifestError(
                    path=_path(loc), message="This text holds a NUL character. Remove it.")
        elif isinstance(node, bool) or node is None or isinstance(node, int):
            continue
        elif isinstance(node, float):
            if (not math.isfinite(node) or abs(node) >= MAX_FLOAT
                    or "e" in float.__repr__(node)):
                return ManifestError(
                    path=_path(loc),
                    message="A number must be finite and below 10^15, with no exponent.")
        elif isinstance(node, dict):
            for k, v in node.items():
                if not isinstance(k, str):
                    return ManifestError(path=_path(loc), message="Each key must be text.")
                if "\x00" in k:
                    return ManifestError(
                        path=_path(loc), message="A key holds a NUL character. Remove it.")
                stack.append((v, [*loc, k]))
        elif isinstance(node, list):
            stack.extend((v, [*loc, i]) for i, v in enumerate(node))
        else:
            return ManifestError(
                path=_path(loc), message="This value is not JSON. Use text, numbers, lists and objects.")
    return None


def _manifest_text(doc: dict[str, Any]) -> str:
    """The JSON text of a valid manifest, with the length of its jsonb text.

    The separators are those of the jsonb text form. With the value checks of
    :func:`first_bad_value`, the byte count is the count that the CHECK
    ``apps_manifest_package`` makes.
    """
    bad = first_bad_value(doc)
    if bad is not None:
        raise PackageStoreError("The manifest is not valid.", [bad])
    try:
        encoded = json.dumps(doc, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise _refuse("$", "The manifest must be plain JSON.") from exc
    try:
        size = len(encoded.encode("utf-8"))
    except UnicodeEncodeError as exc:
        raise _refuse("$", "The manifest holds a lone surrogate. Remove it.") from exc
    if size > MAX_MANIFEST_BYTES:
        raise _refuse(
            "$", f"The manifest is larger than {MAX_MANIFEST_BYTES // 1048576} MiB. Shorten it.")
    return encoded


def check_manifest(doc: object, *, held: Collection[tuple[str, str, str]] = (),
                   package_id: str | None = None) -> str:
    """Validate *doc* as a package manifest. Answers its JSON text.

    The order: an object, then :func:`validate_manifest` with no catalog
    (structure only), then the checks of the JSON text. Each refusal raises
    one :class:`PackageStoreError` with every path that A2 names. *held* is
    the held targets of the stored app (REL-R4a), as A2 reads them. *package_id*
    is the stored package of *doc*, so A2 refuses a read of its own exports (BRAIN-9a).
    """
    if not isinstance(doc, dict):
        raise _refuse("$", "A manifest is a JSON object.")
    errors = validate_manifest(doc, held=held, package_id=package_id)
    if errors:
        raise PackageStoreError("The manifest is not valid.", errors)
    return _manifest_text(doc)


def _view_refusals(doc: Mapping[str, Any]) -> set[tuple[str, str]]:
    """The path and the text of each refusal that a view of *doc* can get, because it reads a
    restricted field (SHARE-2c-2), or because it names a core read in a shape that the check
    took before BRAIN-8b-2. The page draws no row for such a view."""
    reads = field_reads(doc.get("views"), doc.get("actions"))
    levels: dict[str, dict[str, str]] = {}
    for r in reads:
        levels.setdefault(r.object, {})[r.field] = RESTRICTED
    return {(r.path, said) for r, said in read_problems(reads, levels)} | {
        (e.path, e.message) for e in core_read_problems(doc)}


def _check_publishable(doc: dict[str, Any], catalog: Mapping[str, str], package_id: str, *,
                       old_views: bool = False) -> str:
    """The JSON text of *doc* after :func:`check_manifest` and A2's checks WITH the catalog.

    *doc* is a stored manifest: the stored draft, or an old version for a
    rollback. So A2 takes each held target that *doc* holds (REL-R4a).

    *old_views* (STU-MCP S3c) takes a view that reads a restricted field. The field can be
    restricted since the version, and the view must not stop an undo. The door refuses that
    read, so no value opens. The next save or publish names each such view."""
    held = held_targets(doc)
    if not old_views:
        check_manifest(doc, held=held, package_id=package_id)
    errors = validate_manifest(doc, catalog=catalog, held=held, package_id=package_id)
    if errors and old_views:
        taken = _view_refusals(doc)
        errors = [e for e in errors if (e.path, e.message) not in taken]
    if errors:
        raise PackageStoreError("The manifest is not valid.", errors)
    return _manifest_text(doc)


def _sha256(encoded: str) -> str:
    """The SHA-256 of the manifest JSON text, as UTF-8 bytes."""
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _bad_files(path: str, message: str) -> PackageStoreError:
    return PackageStoreError(
        "The files are not valid.", [ManifestError(path=path, message=message)])


def files_text(files: Mapping[str, str]) -> str:
    """The canonical JSON of *files*: sorted keys, no whitespace, UTF-8 text
    as it is. ``files_sha256`` is the SHA-256 of this text. The caller
    checks *files* with :func:`check_files` first."""
    return json.dumps(dict(files), sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False)


def check_files(files: object) -> tuple[str, str]:
    """Validate the files of a tool version (SBX-5a). Answers the JSON text
    for the database and its SHA-256 (of :func:`files_text`).

    ``acb_common.studio_paths.check_files_text`` holds the rules: a map of
    path to text, no NUL character, no lone surrogate, and at most
    :data:`MAX_FILES_BYTES` bytes of jsonb text. Each refusal has the path
    ``$.files``. It names no file path and no file text.
    """
    with _path_refusal():
        encoded = check_files_text(files)
    if not isinstance(files, Mapping):  # pragma: no cover - check_files_text refused it
        raise _bad_files("$.files", "The files are a JSON object of path to text.")
    return encoded, _sha256(files_text(files))


@contextmanager
def _path_refusal() -> Iterator[None]:
    """Put a refusal of ``acb_common.studio_paths`` in a
    :class:`PackageStoreError` at ``$.files``, with the same sentence (PUB-2a)."""
    try:
        yield
    except StudioPathError as exc:
        raise _bad_files("$.files", exc.message) from exc

#: G8a. The shapes of a key in code: ``CODE_KEY_SHAPES`` of the one list
#: (``acb_common.secret_shapes``). The bearer rule and the ``password=`` rule
#: of ``looks_like_secret`` are left out on purpose, because ordinary
#: TypeScript such as ``{ token: string }`` matches them. The release ingest
#: (``acb_common.app_release``) reads the same tuple. ``routes/apps/_conformance.py``
#: and ``routes/workflows/engine/graph.py`` scan code the same way.
_CODE_KEY_SHAPES = CODE_KEY_SHAPES


def holds_key_shape(text: str) -> bool:
    """True when *text* holds a key shape of :data:`_CODE_KEY_SHAPES` (G8a)."""
    return holds_code_key_shape(text)


def _paths_hold_key_shape(files: Mapping[Any, Any]) -> bool:
    """True when a path holds a key shape (G8a). The scan reads the paths as
    sent, one path to a line."""
    return holds_key_shape("\n".join(str(p) for p in files))

#: The refusal of a file body or a path with the shape of a credential. It
#: names no path and no file text.
FILE_SECRET_TEXT = ("A file or its path holds text with the shape of a key or a token. Remove "
                    "it, and keep the secret in a connection.")

#: R2 of the G16a review. The refusal of a file body with a character that no
#: person sees: a bidi control, a zero-width character or a TAG character
#: ("Trojan Source"). The ONE rule is ``acb_skills.hidden_text``. It names no
#: path and no file text.
FILE_HIDDEN_TEXT = ("A file holds a character that no person sees, such as a bidi control, a "
                    "zero-width space or a tag character. Nothing was saved. Remove it.")


class FilesLimitExceeded(Exception):
    """The draft files pass a limit of ``acb_common.studio_limits``: more
    files, or more bytes of jsonb text, than the ``browser`` kind holds.
    Nothing was written. The route answers 422 ``limit_exceeded``. :attr:`size`
    is the counted bytes, and :attr:`count` is the number of files (STU-CAP-4)."""

    code = LIMIT_EXCEEDED

    def __init__(self, code: str = LIMIT_EXCEEDED, *, size: int = 0, count: int = 0) -> None:
        super().__init__(code)
        self.size = size
        self.count = count


def _bad_path(message: str) -> PackageStoreError:
    return _bad_files("$.files", message)


def _files_size(files: Mapping[Any, Any]) -> int | None:
    """The bytes of the jsonb text of *files*, or None when the text does not
    encode. Then :func:`check_files` gives the refusal."""
    try:
        return len(json.dumps(dict(files), ensure_ascii=False).encode("utf-8"))
    except (TypeError, ValueError, UnicodeEncodeError):
        return None


def manifest_size(manifest: Mapping[str, Any]) -> int:
    """The bytes of the jsonb text of *manifest*, or 0 when it does not encode
    (STU-CAP-4). It is the count of :func:`_manifest_text`."""
    try:
        return _files_size(manifest) or 0
    except RecursionError:
        return 0


def check_draft_files(files: object) -> tuple[str, str]:
    """The checks of the TS and TSX files of a draft, in their fixed order
    (G8a, and again at publish in G8b). The path rules
    (:func:`check_file_paths`), the limits (``check_source_size`` of the
    ``browser`` kind on the jsonb text, :class:`FilesLimitExceeded`),
    :func:`check_files`, and the key shapes (:func:`holds_key_shape`) on each
    file body and each path. Answers the JSON text and its SHA-256, as
    :func:`check_files` does. It reads no gate: the caller calls the gate
    first."""
    with _path_refusal():
        check_file_paths(files)
    if not isinstance(files, Mapping):  # pragma: no cover - check_file_paths refused it
        raise _bad_path("The files are a JSON object of path to text.")
    size = _files_size(files)
    if size is not None and check_source_size(size, len(files), FILES_LIMIT_KIND):
        raise FilesLimitExceeded(size=size, count=len(files))
    encoded, sha = check_files(files)
    if any(holds_key_shape(body) for body in files.values()) or _paths_hold_key_shape(files):
        raise _bad_files("$.files", FILE_SECRET_TEXT)
    # G16b decision F: code files take the strict mode, so a joiner next to an
    # ASCII character is refused too. The skill store keeps the plain rule.
    if any(hidden_problem(body, "$.files", strict=True) is not None for body in files.values()):
        raise _bad_files("$.files", FILE_HIDDEN_TEXT)
    return encoded, sha

#: The longest stored diff, in UTF-8 bytes. The CHECK of the migration holds the same number.
MAX_DIFF_BYTES = 262144

#: The diff text of a diff that is too large to store.
DIFF_TOO_LARGE = ("The diff is larger than 256 KiB, so it is not stored. Compare the two "
                  "revisions.")

#: The text of a file whose change has no line diff (task 5988).
DIFF_FILE_TOO_LARGE = "This change is too large to list here. Compare the two revisions."


def _file_diff(path: str, before: str | None, after: str | None, seq: int,
               budget: Budget | None = None) -> str:
    """The unified diff of one file of the draft (G17b). An added file comes
    from ``/dev/null``, and a removed file goes to it. A change of the line
    ends only, which the line diff cannot show, gives a short note."""
    old = f"revision {seq}/{path}" if before is not None else "/dev/null"
    new = f"revision {seq + 1}/{path}" if after is not None else "/dev/null"
    try:
        out = "\n".join(unified_diff(
            [] if before is None else before.splitlines(),
            [] if after is None else after.splitlines(),
            old, new, budget or Budget(), 3))
    except TooFar:  # task 5988: no line diff, and the text says so
        return f"--- {old}\n+++ {new}\n@@ {DIFF_FILE_TOO_LARGE} @@"
    return out or f"--- {old}\n+++ {new}\n@@ The line ends changed. @@"


def revision_diff(before: dict[str, Any] | None, after: dict[str, Any],
                  before_seq: int | None, *,
                  before_files: Mapping[str, str] | None = None,
                  after_files: Mapping[str, str] | None = None) -> str:
    """The unified diff of *before* to *after*, as text. "" when *before* is
    None (revision 1). Each side is the JSON of the manifest with sorted keys
    and an indent of 2, so a diff names lines that a person can read.

    G17b: then one unified diff for each draft file that changed, in the
    order of the paths. *before_files* of None (a revision from before G17b)
    reads as no files. The whole text has the one cap: a diff over
    :data:`MAX_DIFF_BYTES` gives :data:`DIFF_TOO_LARGE`. The two revisions
    still hold their whole manifests and files."""
    if before is None:
        return ""

    def lines(doc: dict[str, Any]) -> list[str]:
        return json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False).splitlines()

    seq = before_seq or 0
    parts: list[str] = []
    budget = Budget()  # task 5988: one stop for the manifest and every file
    try:
        # STU-ISO-1: a save of the files alone reads no line of the manifest.
        head = "" if _same_json(before, after) else "\n".join(unified_diff(
            lines(before), lines(after), f"revision {seq}", f"revision {seq + 1}", budget, 3))
    except TooFar:
        head = f"--- revision {seq}\n+++ revision {seq + 1}\n@@ {DIFF_FILE_TOO_LARGE} @@"
    if head:
        parts.append(head)
    size = len(head.encode("utf-8", "surrogatepass"))
    old_files, new_files = dict(before_files or {}), dict(after_files or {})
    for path in sorted(old_files.keys() | new_files.keys()):
        a, b = old_files.get(path), new_files.get(path)
        if a == b:
            continue
        part = _file_diff(path, a, b, seq, budget)
        size += len(part.encode("utf-8", "surrogatepass")) + 1
        if size > MAX_DIFF_BYTES:
            return DIFF_TOO_LARGE
        parts.append(part)
    out = "\n".join(parts)
    if len(out.encode("utf-8", "surrogatepass")) > MAX_DIFF_BYTES:
        return DIFF_TOO_LARGE
    return out


def _same_json(a: Any, b: Any) -> bool:
    """True when the two documents have the same JSON text. ``==`` does not say
    that: it takes 1, 1.0 and true as equal."""
    return a is b or (a == b and json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True))


def shas(files: Mapping[str, str]) -> dict[str, str]:
    """Each path of *files* with the hash of its text."""
    return {path: file_sha(text) for path, text in files.items()}


#: STU-CAP-4. How many of the largest files a refusal over a limit names.
LARGEST_NAMED = 3


def _limit_problem(folder: Mapping[str, str], part: str, size: int, max_bytes: int
                   ) -> dict[str, Any]:
    """The problem of a folder over a size limit (STU-CAP-4, task 7368): the code,
    the counted size, the limit, which files count, and the largest of them."""
    manifest = part == LIMIT_MANIFEST
    sizes = {p: len(t.encode("utf-8")) for p, t in folder.items()
             if is_manifest_file(p) == manifest}
    largest = sorted(sizes.items(), key=lambda kv: (-kv[1], kv[0]))[:LARGEST_NAMED]
    max_files = LIMITS[FILES_LIMIT_KIND]["source_files"]
    return {"file": None, "line": None, "path": "$", "code": LIMIT_EXCEEDED,
            "message": source_limit_text(part, size, max_bytes, len(sizes), max_files, largest),
            "limit": {"part": part, "bytes": size, "max_bytes": max_bytes,
                      "files": len(sizes), "max_files": max_files,
                      "largest": [{"file": p, "bytes": n} for p, n in largest]}}


def _manifest_over(folder: Mapping[str, str], manifest: Mapping[str, Any]
                   ) -> list[dict[str, Any]]:
    """The problem of a *manifest* over its size limit, or no problem (STU-CAP-4)."""
    size = manifest_size(manifest)
    return [] if size <= MAX_MANIFEST_BYTES else [
        _limit_problem(folder, LIMIT_MANIFEST, size, MAX_MANIFEST_BYTES)]


def _too_many_files(folder: Mapping[str, str]) -> list[dict[str, Any]]:
    """The one problem of a *folder* over :data:`MAX_FOLDER_FILES`, or no problem. The
    count decides, before any walk. Only then one pass reads the numbers of the refusal,
    which are those of :func:`check_draft_files` (STU-CAP-4)."""
    if len(folder) <= MAX_FOLDER_FILES:
        return []
    code: dict[str, str] = {}
    for path, text in folder.items():
        if not is_manifest_file(path):
            try:
                code[stored_path(path)] = text
            except FolderRefused:  # a path with no place counts as it is
                code[path] = text
    if len(code) > LIMITS[FILES_LIMIT_KIND]["source_files"]:
        return [_limit_problem(folder, LIMIT_CODE, _files_size(code) or 0, MAX_FILES_BYTES)]
    return [{"file": None, "line": None, "path": "$", "message":
             f"The folder holds {len(folder) - len(code):,} files for the parts of the manifest, "
             f"and an app has at most {MAX_MANIFEST_FILES:,}. Remove some of them."}]


#: STU-CAP-4. The code of a problem for a character that no person sees.
HIDDEN_CHARACTER = "hidden_character"


def _hidden_problems(folder: Mapping[str, str]) -> list[dict[str, Any]]:
    """Each code file of *folder* that ``check_draft_files`` refuses for a hidden
    character, with its file and the line of the first one (STU-CAP-4). It
    reads the ONE rule, ``acb_skills.hidden_text``, and it echoes no text. As the
    join, it gives at most :data:`MAX_PLACED` problems."""
    out: list[dict[str, Any]] = []
    for path in sorted(p for p in folder if not is_manifest_file(p)):
        if len(out) == MAX_PLACED:
            break
        hit = first_hidden(folder[path], strict=True)
        if hit is None:
            continue
        at, char = hit
        before = folder[path][:at - 1]
        out.append({"file": path, "line": before.count("\n") + 1, "path": "$",
                    "code": HIDDEN_CHARACTER,
                    "message": f"Column {at - 1 - before.rfind(chr(10))} of this line holds a "
                    f"character that no person sees (U+{ord(char):04X}). Remove it."})
    return out


def join_checked(folder: Mapping[str, str], *, name: str | None = None,
                 stored: Mapping[str, str] | None = None, keep_id: str | None = None,
                 ) -> tuple[dict[str, Any] | None, dict[str, str], list[dict[str, Any]],
                            dict[str, Any]]:
    """The ONE join and the checks of the four folder routes (ONE-3, STU-ONE-5,
    ``ai_studio.md`` §6.5 rule 1). ``PUT /tree``, ``POST /tree/check``,
    ``POST /studio/folder/check`` and ``POST /studio/packages/tree`` call it,
    through ``studio_child.join``.

    It joins *folder* with ``studio_folder.join_folder``, runs the record
    actions of ``PUT /draft`` (STU-BETA-2), and then the checks of the store
    that need no database: :func:`check_manifest` with the held targets of the
    manifest, and :func:`check_draft_files` for a file map that is not empty.
    *stored* is the stored file map of a draft as :func:`shas`: when the folder
    leaves it as it is, :func:`check_draft_files` does not run, as in
    ``packages_store.save_draft_tree``. So a stored file that a newer rule refuses
    does not block a save of the manifest. *name* (the create from a folder)
    replaces the name of ``app.json`` before the validator. *keep_id* (an
    overwrite, STU-MCP S2) replaces its id, and drops its ``logo`` and its
    ``assets``, so the store keeps the stored ones.

    Answers ``(manifest, files, problems, record)``. Each problem is ``{file,
    line, path, message}``, and the manifest is None when a problem exists. A
    folder over a size limit gives the problem of :func:`_limit_problem`, and a
    hidden character the problems of :func:`_hidden_problems` (STU-CAP-4). They
    read the whole folder, so they run here and never in a route. A folder over
    :data:`MAX_FOLDER_FILES` gives only the problem of :func:`_too_many_files`.
    *record* names the record actions that the join added and skipped. A path
    that no round trip keeps raises ``FolderRefused``. The checks of the store
    that read the database run in the save, under its row lock."""
    record: dict[str, Any] = {"added": [], "skipped": []}
    if too_many := _too_many_files(folder):
        return None, {}, too_many, record

    def complete(manifest: dict[str, Any]) -> dict[str, Any]:
        if name is not None:
            manifest = {**manifest, "name": name}
        if keep_id is not None:
            manifest = {k: v for k, v in manifest.items()
                        if k not in ("logo", "assets")} | {"id": keep_id}
        # The record actions of each object (STU-BETA-2), as ``PUT /draft`` adds them.
        done, added, skipped = complete_record_actions(manifest)
        record.update(added=[a["id"] for a in added], skipped=skipped)
        return done

    manifest, files, problems = join_folder(folder, finish=complete)
    if problems or manifest is None:
        over = [] if manifest is None else _manifest_over(folder, manifest)
        return None, files, [*over, *problems][:MAX_PLACED], record
    try:
        check_manifest(manifest, held=held_targets(manifest))
        if files and (stored is None or shas(files) != dict(stored)):
            check_draft_files(files)
    except FilesLimitExceeded as exc:
        return None, files, [_limit_problem(folder, LIMIT_CODE, exc.size, MAX_FILES_BYTES)], record
    except PackageStoreError as exc:
        if any(e.message == FILE_HIDDEN_TEXT for e in exc.errors):
            return None, files, _hidden_problems(folder), record
        return None, files, [*_manifest_over(folder, manifest),
                             *place_errors(folder, exc.errors, manifest)][:MAX_PLACED], record
    return manifest, files, [], record
