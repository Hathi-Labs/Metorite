"""The pure checks of an app release (WS-STU PUB-2a-3, ``app_store.md`` §4, §5 and §6.2).

An app reaches the catalog as a GitHub release: one tag ``<slug>@<version>``,
one zip of the Studio folder, one ``release.json`` and, with a publisher key,
``release.json.sig``. The Console ingest (``customer_console/app_releases.py``) and the
"Load from GitHub" path of the gateway (§7.5) call THIS module, so both read
one rule.

Pure: no I/O, no network, no database, no ``cryptography``. The caller reads
the assets and the git tree at ``commit``, and passes them in as bytes and a
map. The Console gives the Ed25519 check to :func:`check_signature`. This
module checks only the shape of the key and of the signature (G3).

Each refusal raises :class:`ReleaseRefused`. Its :attr:`~ReleaseRefused.code`
is a stable reason code of :data:`REASONS`, and its
:attr:`~ReleaseRefused.message` is one plain sentence. A refusal names no
value of the release, so the audit row and the log hold no text of an
outside author.

The folder join and the validator are the ONE join
(``acb_common.studio_folder.join_folder``) and the ONE validator
(``studio_manifest.validate_manifest``, with ``catalog=None``). The path and
size rules are those of the draft store (``acb_common.studio_paths``).

Fences: ``tests/unit/test_app_release_format.py`` (the tag, the assets and
the strict JSON) and ``tests/unit/test_app_catalog_ingest.py`` (the zip, the
source, the commit, the folder and the version).
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import re
import stat
import struct
import zipfile
import zlib
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from acb_common.secret_shapes import holds_code_key_shape
from acb_common.studio_contract import CONTRACT_VERSIONS, check_contract
from acb_common.studio_folder import (
    FolderRefused,
    join_folder,
    other_paths,
    stored_path,
)
from acb_common.studio_limits import LIMITS, MIB, check_source_size
from acb_common.studio_manifest import NAV_ICONS
from acb_common.studio_paths import (
    LISTING_FILE,
    MAX_FILE_PATH_CHARS,
    MAX_FILE_PATH_DEPTH,
    MAX_MANIFEST_BYTES,
    StudioPathError,
    check_file_paths,
    check_files_text,
    is_screen_source,
)
from acb_common.studio_templates.bundles import (
    LISTING_KEYS,
    component_keys,
    parse_version,
    undeclared_removals,
)

__all__ = [
    "APP_ROOT_MONOREPO",
    "FORMAT",
    "MAX_ENTRIES",
    "MAX_JSON_DEPTH",
    "MAX_RELEASE_BYTES",
    "MAX_SIGNATURE_BYTES",
    "MAX_UNPACKED_BYTES",
    "MAX_ZIP_BYTES",
    "PROOF_TYPES",
    "REASONS",
    "RELEASE_FILE",
    "RELEASE_LISTING_KEYS",
    "SIGNATURE_FILE",
    "TIERS",
    "CheckedFolder",
    "CheckedRelease",
    "Listing",
    "PriorVersion",
    "Release",
    "ReleaseRefused",
    "ReleaseSource",
    "app_root",
    "blob_sha1",
    "check_assets",
    "check_commit_place",
    "check_commit_tree",
    "check_folder",
    "check_kit",
    "check_one_app",
    "check_release",
    "check_signature",
    "check_slug_owner",
    "check_source",
    "check_source_record",
    "check_version",
    "check_zip_bytes",
    "decode_public_key",
    "decode_signature",
    "key_id",
    "loads_strict",
    "parse_listing_json",
    "parse_release_json",
    "parse_tag",
    "read_zip",
    "zip_name",
]

# --- the constants ----------------------------------------------------------

#: The one value of ``release.json`` ``format`` (§5.2).
FORMAT = 1
#: The asset names of §5.1.
RELEASE_FILE = "release.json"
SIGNATURE_FILE = "release.json.sig"
#: The caps of §5.1a (G7). An app at both caps of the draft store fits
#: when the files of its manifest hold 2 MiB at most (STU-CAP-2, task 7360). The
#: manifest cap counts compact JSON, and Studio writes the files with an indent
#: of 2, so they are larger. The bytes are the code cap plus two times the manifest cap. The
#: entries are the code file cap plus 600, for ``app.json``, 50 objects, 8 pages,
#: 500 workflows and 2 skill files. ``folderUpload.ts`` holds the same numbers.
#: Fence: ``tests/unit/test_app_release_size.py``.
MAX_UNPACKED_BYTES = LIMITS["browser"]["source_bytes"] + 2 * MAX_MANIFEST_BYTES
MAX_ZIP_BYTES = MAX_UNPACKED_BYTES
MAX_ENTRIES = LIMITS["browser"]["source_files"] + 600
MAX_RELEASE_BYTES = 16 * 1024
MAX_SIGNATURE_BYTES = 256
MAX_JSON_DEPTH = 32
#: The most digits of a whole number in a JSON file of a release.
MAX_INT_DIGITS = 15
#: The most characters of a text field of ``listing.json`` (§4 item 9).
MAX_TEXT_CHARS = 2000
#: The most characters of ``changelog`` (§4).
MAX_CHANGELOG_CHARS = 4000
#: The proof types of §5.3. ``github_attestation`` is a later slice (G4).
PROOF_TYPES = ("publisher_key", "github_attestation", "none")
PROOF_PUBLISHER_KEY = "publisher_key"
PROOF_ATTESTATION = "github_attestation"
PROOF_NONE = "none"
#: The tiers of a catalog source (§3). From GitHub has no source row.
TIERS = ("aroh", "community")
#: The publisher of an Aroh app. A Community source never takes it.
AROH_PUBLISHER = "aroh"
#: The publishers that no Community source takes (§6.1 item 8). ``metorite``
#: is the publisher of a repository bundle.
RESERVED_PUBLISHERS = frozenset({AROH_PUBLISHER, "metorite"})
#: The ``app_root`` of a source for ``aroh-apps`` (G5). The empty value is a
#: repository of one app.
APP_ROOT_MONOREPO = "apps/{slug}"

#: The keys of ``listing.json`` (§4): the keys of a repository listing
#: (``bundles.LISTING_KEYS``) with no ``standard``, and three more.
RELEASE_LISTING_KEYS: frozenset[str] = (LISTING_KEYS - {"standard"}) | {"icon", "kit", "changelog"}
#: The keys of ``release.json`` (§5.2).
RELEASE_KEYS: frozenset[str] = frozenset({
    "format", "slug", "version", "zip", "size", "sha256", "kit", "changelog", "licence",
    "publisher", "repository", "commit", "proof",
})
#: The fields that ``release.json`` copies from ``listing.json`` (§5.2).
COPIED_KEYS = ("version", "kit", "changelog", "licence", "publisher")

#: The shape of the ``id`` of ``app.json`` (``studio_manifest._DASHED``).
#: ``test_app_release_format.py`` holds the two equal.
SLUG_RE = re.compile(r"[a-z][a-z0-9_-]{0,47}", re.ASCII)
_PUBLISHER_RE = re.compile(r"[a-z][a-z0-9-]{1,39}", re.ASCII)
_HEX40 = re.compile(r"[0-9a-f]{40}", re.ASCII)
_HEX64 = re.compile(r"[0-9a-f]{64}", re.ASCII)
_HEX16 = re.compile(r"[0-9a-f]{16}", re.ASCII)
_REPOSITORY_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}", re.ASCII)
_SPDX_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9.+-]{0,63}", re.ASCII)
_KIT_RE = re.compile(r"[0-9]{1,6}", re.ASCII)
_SEGMENT_RE = re.compile(r"[A-Za-z0-9._-]+", re.ASCII)
#: The characters that the depth scan reads. The regex engine skips each
#: other character, so the scan is linear in the length of the text.
_DEPTH_TOKENS_RE = re.compile(r'[\[\]{}"\\]')
#: A lone half of a UTF-16 pair, or a NUL. No JSON string of a release holds one.
_BAD_TEXT_RE = re.compile("[\x00\ud800-\udfff]")
#: ``support`` is a link: an https address or a mailto address, in printable
#: ASCII with no space. So no bidi mark and no look-alike letter hides in it.
_SUPPORT_RE = re.compile(r"(?:https://|mailto:)[\x21-\x7e]{3,}", re.ASCII)
#: The extra fields that give an entry a second name: the Info-ZIP Unicode
#: Path (0x7075) and Unicode Comment (0x6375). Another tool reads that name.
_NAME_EXTRAS = frozenset({0x7075, 0x6375})
#: The ZIP64 extra field. No release is large enough to need a ZIP64 record.
_ZIP64_EXTRA = 0x0001

#: The extensions and the first bytes of an archive. A release holds none (§6.2 step 4).
_ARCHIVE_SUFFIXES = (".zip", ".jar", ".gz", ".tgz", ".tar", ".7z", ".rar", ".xz", ".bz2",
                     ".zst", ".whl", ".apk")
_ARCHIVE_MAGIC = (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08", b"\x1f\x8b", b"BZh",
                  b"\xfd7zXZ\x00", b"7z\xbc\xaf\x27\x1c", b"Rar!\x1a\x07", b"\x28\xb5\x2f\xfd")
#: The zip flag bits of an encrypted entry: bit 0, and bit 6 (strong encryption).
_ENCRYPTED_BITS = 0x0041
#: The general-purpose flag bits that a release may set: the two bits of the
#: deflate level (0x2, 0x4), a data descriptor (0x8) and a UTF-8 name (0x800).
_ALLOWED_FLAGS = 0x0002 | 0x0004 | 0x0008 | 0x0800
#: The zip flag bit of a data descriptor. Then the local header has no sizes.
_DESCRIPTOR_BIT = 0x0008
#: The zip flag bit of a UTF-8 name.
_UTF8_BIT = 0x0800
_LOCAL_HEADER = struct.Struct("<4sHHHHHIIIHH")
_CENTRAL_HEADER = struct.Struct("<4sHHHHHHIIIHHHHHII")
_END_RECORD = struct.Struct("<4sHHHHIIH")
_ZIP64_LOCATOR_SIZE = 20
_ZIP64_END_SIZE = 56
_READ_CHUNK = 64 * 1024

# --- the reasons ------------------------------------------------------------

#: Each reason code, with its one plain sentence. A code never changes: the
#: audit row (§6.2a) and the Console screen read it.
REASONS: Mapping[str, str] = {
    "tag_invalid": "The tag is not <slug>@<version>, with a semantic version such as 1.0.0.",
    "asset_missing": "The release lacks an asset of section 5.1. Add it.",
    "asset_unexpected": "The release holds an asset that section 5.1 does not name. Remove it.",
    "release_too_large": "The file release.json is larger than 16 KiB.",
    "json_not_utf8": "A JSON file is not UTF-8 text.",
    "json_syntax": "A JSON file is not valid JSON.",
    "json_duplicate_key": "A JSON object holds one key two times. Keep one.",
    "json_too_deep": "A JSON file nests deeper than 32 levels.",
    "json_bad_number": "A JSON file holds a number that a release cannot hold, such as NaN, "
                       "a fraction or a number of more than 15 digits.",
    "json_not_object": "A JSON file does not hold one JSON object.",
    "json_bad_text": "A JSON text holds a NUL character or half of a UTF-16 pair.",
    "field_missing": "A required field is missing.",
    "field_unknown": "A field is not part of the format. Remove it.",
    "field_type": "A field has the wrong type. True and false are not numbers.",
    "field_value": "A field has a value that the format does not accept.",
    "format_unsupported": "The format of release.json is not 1.",
    "tag_mismatch": "The slug or the version of release.json is not the slug or the version "
                    "of the tag.",
    "zip_name_mismatch": "The zip of release.json is not <slug>-<version>.zip.",
    "zip_too_large": f"The zip is larger than {MAX_ZIP_BYTES // MIB} MiB.",
    "size_mismatch": "The size of the zip is not the size in release.json.",
    "sha256_mismatch": "The SHA-256 of the zip is not the sha256 in release.json.",
    "source_invalid": "The source row breaks a rule of section 6.1. An operator must repair it.",
    "publisher_mismatch": "The publisher of the release is not the publisher of the source.",
    "repository_mismatch": "The repository of release.json is not the repository of the source.",
    "proof_mismatch": "The proof of the release is not the proof of the source.",
    "proof_unsupported": "The ingest does not check a GitHub attestation yet.",
    "signature_malformed": "The file release.json.sig is not the base64 of a 64-byte signature.",
    "signature_invalid": "The file release.json.sig is not a valid signature of release.json by "
                         "the key of the source.",
    "tag_moved": "The tag does not name the commit of release.json.",
    "commit_not_default": "The default branch of the repository does not hold the commit.",
    "slug_owned": "Another source owns this slug. Only the first source that stages a slug "
                  "releases it.",
    "source_one_app": "The source is a repository of one app, and it owns another slug "
                      "already.",
    "zip_invalid": "The zip cannot be read.",
    "zip_too_many_entries": f"The zip holds more than {MAX_ENTRIES:,} entries.",
    "zip_unpacked_too_large": f"The zip unpacks to more than {MAX_UNPACKED_BYTES // MIB} MiB.",
    "zip_path_unsafe": "A path in the zip is not safe: it is absolute, holds .. or \\, a "
                       "drive letter, a control character or a part that starts with a dot.",
    "zip_link": "The zip holds a link. A release holds files only.",
    "zip_special_file": "The zip holds a directory entry or a special file. A release holds "
                        "files only.",
    "zip_nested_archive": "The zip holds an archive. A release holds no archive.",
    "zip_duplicate_name": "Two paths in the zip are equal, or differ only in case.",
    "zip_encrypted": "The zip holds an encrypted entry.",
    "zip_method": "An entry of the zip is not stored or deflate.",
    "zip_header_mismatch": "The local header of an entry does not agree with the central "
                           "directory of the zip.",
    "zip_not_text": "A file of the zip is not UTF-8 text, or it holds a NUL character.",
    "zip_layout": "The zip has bytes outside its entries: a gap, bytes before or after, "
                  "a comment, or a compressed stream that ends before its size.",
    "zip_zip64": "The zip holds a ZIP64 record. No release needs one.",
    "zip_flag_unknown": "An entry sets a flag bit that a release does not use.",
    "zip_name_ambiguous": "An entry gives its path in two ways, so another tool can read "
                          "another path.",
    "commit_mismatch": "A file of the zip is not the file of the app folder at the commit.",
    "path_not_allowed": "The zip holds a path that section 5.1 does not allow.",
    "path_refused": "A path breaks a path rule of the draft store.",
    "key_shape": "A file or a path holds text with the shape of a key or a token.",
    "files_too_large": "The code files are larger than the draft store holds.",
    "manifest_too_large": "The manifest is larger than the draft store holds.",
    "listing_missing": "The zip has no listing.json.",
    "listing_mismatch": "A field that release.json copies from listing.json differs.",
    "listing_key_unknown": "deprecated or locked names a component key that the manifest "
                           "does not hold.",
    "folder_invalid": "The join or the validator refused the app folder.",
    "app_id_mismatch": "The id of app.json is not the slug of the release.",
    "assets_unsupported": "app.json names graphics in assets, and a release carries no "
                          "picture bytes. Remove the assets key.",
    "kit_unsupported": "The kit range holds no contract version that this server serves.",
    "version_changed": "This version exists with another SHA-256. A version never changes.",
    "version_not_higher": "The version is not higher than each version of the slug.",
    "component_removed": "The version removes a component that the version before did not "
                         "deprecate.",
}


class ReleaseRefused(ValueError):
    """The release breaks a rule. Nothing may be written but one audit row.

    :attr:`code` is a key of :data:`REASONS`, and :attr:`message` is its
    sentence. :attr:`where` is a JSON path of the format, such as
    ``$.proof.key_id``, or None. It never holds a value of the release.
    :attr:`problems` holds the problems of the join for ``folder_invalid``.
    :attr:`entry` is the path of the refused zip entry, and :func:`read_zip`
    sets it with ``skip_folders`` only. So a refusal of a release never holds it."""

    entry: str | None = None

    def __init__(self, code: str, *, where: str | None = None,
                 problems: Sequence[Mapping[str, Any]] = ()) -> None:
        if code not in REASONS:  # pragma: no cover - a programming error
            raise KeyError(code)
        super().__init__(REASONS[code])
        self.code = code
        self.message = REASONS[code]
        self.where = where
        self.problems = list(problems)


# --- the records ------------------------------------------------------------


@dataclass(frozen=True)
class ReleaseSource:
    """One source row of the catalog (§6.1), as plain data.

    ``repository`` is the current full name of ``repository_id`` on GitHub.
    ``public_key`` is the base64 of the raw 32-byte Ed25519 key, for the proof
    ``publisher_key`` only. ``app_root`` is :data:`APP_ROOT_MONOREPO` or empty."""

    repository_id: int
    repository: str
    tier: str
    publisher: str
    proof_type: str
    public_key: str | None = None
    app_root: str = ""


@dataclass(frozen=True)
class Release:
    """The fields of a ``release.json`` that passed :func:`parse_release_json`."""

    format: int
    slug: str
    version: str
    zip: str
    size: int
    sha256: str
    kit: tuple[str, str]
    changelog: str
    licence: str
    publisher: str
    repository: str
    commit: str
    proof_type: str
    key_id: str | None


@dataclass(frozen=True)
class Listing:
    """The fields of a ``listing.json`` that passed :func:`parse_listing_json`."""

    version: str
    publisher: str
    icon: str
    category: str
    description: str
    support: str
    data_statement: str
    licence: str
    kit: tuple[str, str]
    changelog: str
    deprecated: tuple[str, ...]
    locked: tuple[str, ...]


@dataclass(frozen=True)
class PriorVersion:
    """One stored version of the slug, for :func:`check_version`."""

    version: str
    sha256: str
    components: tuple[str, ...]
    deprecated: tuple[str, ...]


@dataclass(frozen=True)
class CheckedFolder:
    """The app folder of a release that passed :func:`check_folder`.

    ``manifest`` and ``files`` are the joined draft, as the store keeps it.
    ``kit_version`` is the served contract version that the kit range holds."""

    listing: Listing
    manifest: dict[str, Any]
    files: dict[str, str]
    components: tuple[str, ...]
    kit_version: str


@dataclass(frozen=True)
class CheckedRelease:
    """A release that passed :func:`check_release`.

    ``new`` is False when the slug already holds this version with this
    SHA-256 (G2): the ingest writes no row and no audit row. ``signature`` is
    the 64 raw bytes for the proof ``publisher_key``, which the Console
    checks with :func:`check_signature`."""

    release: Release
    folder: CheckedFolder
    signature: bytes | None
    new: bool
    files_sha1: dict[str, str] = field(default_factory=dict)


# --- the strict JSON --------------------------------------------------------


class _Duplicate(Exception):
    pass


class _BadNumber(Exception):
    pass


def _pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise _Duplicate
        out[key] = value
    return out


def _int(text: str) -> int:
    if len(text.lstrip("-")) > MAX_INT_DIGITS:
        raise _BadNumber
    return int(text)


def _no_float(_text: str) -> float:
    raise _BadNumber


def _float(text: str) -> float:
    value = float(text)
    if value in (float("inf"), float("-inf")):
        raise _BadNumber
    return value


def _no_constant(_text: str) -> Any:
    raise _BadNumber


def _depth(text: str) -> int:
    """The deepest nesting of *text*. A bracket in a JSON string does not
    count. One pass reads only the brackets, the quotes and the backslashes,
    so the time is linear, also for a string with no end."""
    depth = deepest = 0
    in_string = False
    skip_to = -1
    for m in _DEPTH_TOKENS_RE.finditer(text):
        pos = m.start()
        if pos < skip_to:
            continue
        ch = m.group()
        if in_string:
            if ch == "\\":
                skip_to = pos + 2
            elif ch == '"':
                in_string = False
        elif ch == '"':
            in_string = True
        elif ch in "[{":
            depth += 1
            deepest = max(deepest, depth)
        elif ch in "]}":
            depth -= 1
    return deepest


def _strings(doc: Any) -> Iterator[str]:
    """Each key and each text value of the parsed JSON *doc*."""
    stack = [doc]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            yield item
        elif isinstance(item, dict):
            stack.extend(item.keys())
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)


def _check_bad_text(doc: Any) -> None:
    """Refuse a NUL or a lone half of a UTF-16 pair in a key or a text value
    of *doc*. A JSON escape such as ``\\ud800`` makes one, and a database
    write of it fails later."""
    if any(_BAD_TEXT_RE.search(t) for t in _strings(doc)):
        raise ReleaseRefused("json_bad_text")


def _check_key_shapes(doc: Any) -> None:
    """Refuse a key shape (G9) in the decoded text of *doc*. A JSON escape
    such as ``\\u0041`` hides a key from a scan of the raw file."""
    if any(holds_code_key_shape(t) for t in _strings(doc)):
        raise ReleaseRefused("key_shape")


def loads_strict(data: bytes | str, *, floats: bool = False,
                 max_depth: int = MAX_JSON_DEPTH) -> Any:
    """Parse the JSON *data* with the strict rules of §5.2.

    UTF-8 only, with no byte order mark. A duplicate key, ``NaN`` and
    ``Infinity``, a whole number of more than :data:`MAX_INT_DIGITS` digits
    and a nesting deeper than *max_depth* raise :class:`ReleaseRefused`.
    With *floats* False, a fraction or an exponent is refused too. A NUL or
    a lone half of a UTF-16 pair in a key or a text value raises
    ``json_bad_text``. The parse never raises a ``RecursionError``: the
    depth check runs first."""
    if isinstance(data, bytes):
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ReleaseRefused("json_not_utf8") from exc
    else:
        text = data
    if _depth(text) > max_depth:
        raise ReleaseRefused("json_too_deep")
    try:
        doc = json.loads(text, object_pairs_hook=_pairs, parse_int=_int,
                         parse_float=_float if floats else _no_float,
                         parse_constant=_no_constant)
    except _Duplicate as exc:
        raise ReleaseRefused("json_duplicate_key") from exc
    except _BadNumber as exc:
        raise ReleaseRefused("json_bad_number") from exc
    except RecursionError as exc:  # pragma: no cover - the depth check runs first
        raise ReleaseRefused("json_too_deep") from exc
    except ValueError as exc:
        raise ReleaseRefused("json_syntax") from exc
    _check_bad_text(doc)
    return doc


# --- the field rules --------------------------------------------------------


def _is_text(value: object) -> bool:
    return isinstance(value, str)


def _is_int(value: object) -> bool:
    return type(value) is int  # bool is not a number


def _need(ok: bool, where: str) -> None:
    if not ok:
        raise ReleaseRefused("field_value", where=where)


def _keys(doc: Mapping[str, Any], keys: Iterable[str], where: str) -> None:
    """Refuse a key that *keys* does not name, then a key that *doc* lacks."""
    wanted = set(keys)
    if set(doc) - wanted:
        raise ReleaseRefused("field_unknown", where=where)
    if wanted - set(doc):
        raise ReleaseRefused("field_missing", where=where)


def _text(doc: Mapping[str, Any], key: str, *, limit: int = MAX_TEXT_CHARS) -> str:
    value = doc[key]
    where = f"$.{key}"
    if not _is_text(value):
        raise ReleaseRefused("field_type", where=where)
    _need(bool(value.strip()) and len(value) <= limit and "\x00" not in value, where)
    return value


def _version(doc: Mapping[str, Any]) -> str:
    value = doc["version"]
    if not _is_text(value):
        raise ReleaseRefused("field_type", where="$.version")
    _need(parse_version(value) is not None, "$.version")
    return value


def _publisher(doc: Mapping[str, Any]) -> str:
    value = doc["publisher"]
    if not _is_text(value):
        raise ReleaseRefused("field_type", where="$.publisher")
    _need(_PUBLISHER_RE.fullmatch(value) is not None, "$.publisher")
    return value


def _licence(doc: Mapping[str, Any]) -> str:
    value = doc["licence"]
    if not _is_text(value):
        raise ReleaseRefused("field_type", where="$.licence")
    _need(_SPDX_RE.fullmatch(value) is not None, "$.licence")
    return value


def _kit(doc: Mapping[str, Any]) -> tuple[str, str]:
    value = doc["kit"]
    if not isinstance(value, dict):
        raise ReleaseRefused("field_type", where="$.kit")
    _keys(value, ("min", "max"), "$.kit")
    low, high = value["min"], value["max"]
    if not (_is_text(low) and _is_text(high)):
        raise ReleaseRefused("field_type", where="$.kit")
    _need(bool(_KIT_RE.fullmatch(low) and _KIT_RE.fullmatch(high)) and int(low) <= int(high),
          "$.kit")
    return low, high


def _key_list(doc: Mapping[str, Any], key: str) -> tuple[str, ...]:
    value = doc[key]
    where = f"$.{key}"
    if not isinstance(value, list) or not all(_is_text(k) for k in value):
        raise ReleaseRefused("field_type", where=where)
    _need(len(set(value)) == len(value) and all(k and len(k) <= 200 for k in value), where)
    return tuple(value)


def _object(data: bytes) -> dict[str, Any]:
    doc = loads_strict(data)
    if not isinstance(doc, dict):
        raise ReleaseRefused("json_not_object")
    return doc


# --- the tag and the assets -------------------------------------------------


def parse_tag(tag: object) -> tuple[str, str]:
    """The slug and the version of the tag ``<slug>@<version>`` (§5.1)."""
    if not isinstance(tag, str) or tag.count("@") != 1:
        raise ReleaseRefused("tag_invalid")
    slug, version = tag.split("@")
    if SLUG_RE.fullmatch(slug) is None or parse_version(version) is None:
        raise ReleaseRefused("tag_invalid")
    return slug, version


def zip_name(slug: str, version: str) -> str:
    """The asset name of the zip: ``<slug>-<version>.zip`` (§5.1)."""
    return f"{slug}-{version}.zip"


def check_assets(slug: str, version: str, names: Iterable[str], *,
                 proof_type: str | None = None) -> None:
    """Refuse a release whose assets are not those of §5.1.

    The zip and ``release.json`` are required. ``release.json.sig`` is
    required for the proof ``publisher_key`` and refused for each other
    proof. With *proof_type* None (before ``release.json`` is read), the
    signature may be there or not."""
    got = set(names)
    need = {zip_name(slug, version), RELEASE_FILE}
    if proof_type == PROOF_PUBLISHER_KEY:
        need.add(SIGNATURE_FILE)
    allowed = need | ({SIGNATURE_FILE} if proof_type is None else set())
    if need - got:
        raise ReleaseRefused("asset_missing")
    if got - allowed:
        raise ReleaseRefused("asset_unexpected")


# --- release.json and listing.json -----------------------------------------


def _proof(doc: Mapping[str, Any]) -> tuple[str, str | None]:
    value = doc["proof"]
    if not isinstance(value, dict):
        raise ReleaseRefused("field_type", where="$.proof")
    kind = value.get("type")
    if kind is None:
        raise ReleaseRefused("field_missing", where="$.proof")
    if not _is_text(kind):
        raise ReleaseRefused("field_type", where="$.proof.type")
    if kind == PROOF_ATTESTATION:
        raise ReleaseRefused("proof_unsupported", where="$.proof.type")
    if kind == PROOF_PUBLISHER_KEY:
        _keys(value, ("type", "key_id"), "$.proof")
        kid = value["key_id"]
        if not _is_text(kid):
            raise ReleaseRefused("field_type", where="$.proof.key_id")
        _need(_HEX16.fullmatch(kid) is not None, "$.proof.key_id")
        return kind, kid
    if kind == PROOF_NONE:
        _keys(value, ("type",), "$.proof")
        return kind, None
    raise ReleaseRefused("field_value", where="$.proof.type")


def parse_release_json(data: bytes) -> Release:
    """Read ``release.json`` with the strict rules of §5.2. At most
    :data:`MAX_RELEASE_BYTES` bytes."""
    if len(data) > MAX_RELEASE_BYTES:
        raise ReleaseRefused("release_too_large")
    doc = _object(data)
    _keys(doc, RELEASE_KEYS, "$")
    if not _is_int(doc["format"]):
        raise ReleaseRefused("field_type", where="$.format")
    if doc["format"] != FORMAT:
        raise ReleaseRefused("format_unsupported", where="$.format")
    for key in ("slug", "zip", "sha256", "repository", "commit"):
        if not _is_text(doc[key]):
            raise ReleaseRefused("field_type", where=f"$.{key}")
    if not _is_int(doc["size"]):
        raise ReleaseRefused("field_type", where="$.size")
    _need(SLUG_RE.fullmatch(doc["slug"]) is not None, "$.slug")
    version = _version(doc)
    _need(0 < doc["size"] <= MAX_ZIP_BYTES, "$.size")
    _need(_HEX64.fullmatch(doc["sha256"]) is not None, "$.sha256")
    _need(_HEX40.fullmatch(doc["commit"]) is not None, "$.commit")
    _need(_REPOSITORY_RE.fullmatch(doc["repository"]) is not None
          and not doc["repository"].endswith(("/.", "/..")), "$.repository")
    _need(len(doc["zip"]) <= 200, "$.zip")
    proof_type, kid = _proof(doc)
    release = Release(
        format=FORMAT, slug=doc["slug"], version=version, zip=doc["zip"], size=doc["size"],
        sha256=doc["sha256"], kit=_kit(doc),
        changelog=_text(doc, "changelog", limit=MAX_CHANGELOG_CHARS),
        licence=_licence(doc), publisher=_publisher(doc), repository=doc["repository"],
        commit=doc["commit"], proof_type=proof_type, key_id=kid)
    _check_key_shapes(doc)
    return release


def parse_listing_json(data: bytes) -> Listing:
    """Read ``listing.json`` with the strict rules of §4 and §5.2. The
    unpacked cap of the zip bounds its size."""
    if len(data) > MAX_UNPACKED_BYTES:
        raise ReleaseRefused("zip_unpacked_too_large")
    doc = _object(data)
    _keys(doc, RELEASE_LISTING_KEYS, "$")
    icon = doc["icon"]
    if not _is_text(icon):
        raise ReleaseRefused("field_type", where="$.icon")
    _need(icon in NAV_ICONS, "$.icon")
    support = _text(doc, "support")
    _need(_SUPPORT_RE.fullmatch(support) is not None, "$.support")
    listing = Listing(
        version=_version(doc), publisher=_publisher(doc), icon=icon,
        category=_text(doc, "category"), description=_text(doc, "description"),
        support=support, data_statement=_text(doc, "data_statement"),
        licence=_licence(doc), kit=_kit(doc),
        changelog=_text(doc, "changelog", limit=MAX_CHANGELOG_CHARS),
        deprecated=_key_list(doc, "deprecated"), locked=_key_list(doc, "locked"))
    _check_key_shapes(doc)
    return listing


def _check_tag(release: Release, slug: str, version: str) -> None:
    if (release.slug, release.version) != (slug, version):
        raise ReleaseRefused("tag_mismatch")
    if release.zip != zip_name(slug, version):
        raise ReleaseRefused("zip_name_mismatch", where="$.zip")


# --- the source and the proof ----------------------------------------------


def _strict_b64(text: object, length: int) -> bytes | None:
    """The bytes of the canonical base64 *text*, when they are *length*
    bytes. Each other value gives None."""
    if not isinstance(text, str) or not text.isascii():
        return None
    try:
        raw = base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError):
        return None
    if len(raw) != length or base64.b64encode(raw).decode("ascii") != text:
        return None
    return raw


def decode_public_key(text: object) -> bytes:
    """The raw 32 bytes of the Ed25519 public key *text* of a source row (G3)."""
    raw = _strict_b64(text, 32)
    if raw is None:
        raise ReleaseRefused("source_invalid")
    return raw


def key_id(public_key: object) -> str:
    """The ``key_id`` of the public key *public_key*: the first 16 hex
    characters of the SHA-256 of its raw 32 bytes (G3)."""
    return hashlib.sha256(decode_public_key(public_key)).hexdigest()[:16]


def decode_signature(data: bytes) -> bytes:
    """The raw 64 bytes of ``release.json.sig`` (G3). The asset is base64,
    with one newline at the end or none. The decode is strict."""
    if not isinstance(data, bytes) or len(data) > MAX_SIGNATURE_BYTES:
        raise ReleaseRefused("signature_malformed")
    body = data[:-1] if data.endswith(b"\n") else data
    try:
        text = body.decode("ascii")
    except UnicodeDecodeError as exc:
        raise ReleaseRefused("signature_malformed") from exc
    raw = _strict_b64(text, 64)
    if raw is None:
        raise ReleaseRefused("signature_malformed")
    return raw


def app_root(source: ReleaseSource, slug: str) -> str:
    """The folder of the app in the repository: ``apps/<slug>`` or empty (G5)."""
    if source.app_root == APP_ROOT_MONOREPO:
        return APP_ROOT_MONOREPO.format(slug=slug)
    if source.app_root == "":
        return ""
    raise ReleaseRefused("source_invalid")


def check_source_record(source: ReleaseSource) -> None:
    """Refuse a source row that breaks §6.1: the tier, the publisher, the
    proof, the key, the repository and ``app_root``. A source that declares
    an attestation gets ``proof_unsupported`` (G4)."""
    ok = (isinstance(source, ReleaseSource)
          and _is_int(source.repository_id) and source.repository_id > 0
          and _is_text(source.repository)
          and _REPOSITORY_RE.fullmatch(source.repository) is not None
          and source.tier in TIERS
          and _is_text(source.publisher)
          and _PUBLISHER_RE.fullmatch(source.publisher) is not None
          and source.app_root in ("", APP_ROOT_MONOREPO))
    if not ok:
        raise ReleaseRefused("source_invalid")
    if source.tier == "community" and source.publisher in RESERVED_PUBLISHERS:
        raise ReleaseRefused("source_invalid")
    if source.tier == "aroh" and source.publisher != AROH_PUBLISHER:
        raise ReleaseRefused("source_invalid")
    if source.proof_type == PROOF_ATTESTATION:
        raise ReleaseRefused("proof_unsupported")
    if source.proof_type == PROOF_PUBLISHER_KEY:
        decode_public_key(source.public_key)
    elif source.proof_type != PROOF_NONE or source.public_key is not None:
        raise ReleaseRefused("source_invalid")


def check_source(release: Release, listing_publisher: str | None, source: ReleaseSource) -> None:
    """Refuse a release that does not fit its source (§6.2): the publisher
    of ``release.json`` and of ``listing.json``, the repository and the
    proof. The repository compares with no case, as GitHub does. Trust
    follows ``repository_id``, so the name is the current name of that id."""
    check_source_record(source)
    if release.publisher != source.publisher or (
            listing_publisher is not None and listing_publisher != source.publisher):
        raise ReleaseRefused("publisher_mismatch")
    if release.repository.lower() != source.repository.lower():
        raise ReleaseRefused("repository_mismatch")
    if release.proof_type != source.proof_type:
        raise ReleaseRefused("proof_mismatch")
    if release.proof_type == PROOF_PUBLISHER_KEY and release.key_id != key_id(source.public_key):
        raise ReleaseRefused("proof_mismatch")


def check_signature(data: bytes, signature_asset: bytes, source: ReleaseSource,
                    verify: Callable[[bytes, bytes, bytes], bool]) -> None:
    """Refuse a release whose signature is not valid (§5.3, G3).

    *data* is the exact bytes of ``release.json`` that the caller parsed.
    *signature_asset* is ``release.json.sig``. For the proof
    ``publisher_key`` of *source*, this decodes the key and the signature
    with the strict rules, then calls ``verify(public_key, signature, data)``
    with the raw bytes. The Console gives the Ed25519 check, so this module
    imports no ``cryptography``. For each other proof, the check does nothing."""
    if source.proof_type != PROOF_PUBLISHER_KEY:
        return
    public = decode_public_key(source.public_key)
    signature = decode_signature(signature_asset)
    if verify(public, signature, data) is not True:
        raise ReleaseRefused("signature_invalid")


def check_commit_place(release: Release, tag_commit: object, on_default_branch: object) -> None:
    """Refuse a release whose commit the tag does not name, or that the
    default branch does not hold (§6.2 step 3). The caller reads the commit
    of the tag and the branch from GitHub, and passes them in."""
    if not isinstance(tag_commit, str) or tag_commit != release.commit:
        raise ReleaseRefused("tag_moved")
    if on_default_branch is not True:
        raise ReleaseRefused("commit_not_default")


def check_slug_owner(owner: int | None, source_id: int) -> None:
    """Refuse a release of a slug that another source owns (§6.1 item 4).
    *owner* is the source id of the slug owner row, or None for a new slug."""
    if owner is not None and owner != source_id:
        raise ReleaseRefused("slug_owned")


def check_one_app(source: ReleaseSource, slug: str, owned: Iterable[str]) -> None:
    """Refuse a second slug from a repository of one app (§6.1 item 7, G5).
    A source with an empty ``app_root`` owns at most one slug. *owned* holds
    the slugs that the source owns now."""
    if source.app_root == "" and any(s != slug for s in owned):
        raise ReleaseRefused("source_one_app")


def check_zip_bytes(release: Release, data: bytes) -> None:
    """Refuse a zip whose size or SHA-256 is not that of ``release.json``."""
    if len(data) > MAX_ZIP_BYTES:
        raise ReleaseRefused("zip_too_large")
    if len(data) != release.size:
        raise ReleaseRefused("size_mismatch")
    if hashlib.sha256(data).hexdigest() != release.sha256:
        raise ReleaseRefused("sha256_mismatch")


# --- the safe unzip ---------------------------------------------------------


def _check_entry_name(name: str) -> None:
    """Refuse a zip path that is not safe (§5.1 items 5 and 6)."""
    if (not name or len(name) > MAX_FILE_PATH_CHARS or name.startswith("/")
            or any(ch in name for ch in "\\:")
            or any(ord(ch) < 32 or ord(ch) == 127 for ch in name)):
        raise ReleaseRefused("zip_path_unsafe")
    segments = name.split("/")
    if len(segments) > MAX_FILE_PATH_DEPTH:
        raise ReleaseRefused("zip_path_unsafe")
    for segment in segments:
        if (segment in ("", ".", "..") or segment.startswith(".")
                or _SEGMENT_RE.fullmatch(segment) is None):
            raise ReleaseRefused("zip_path_unsafe")


def _is_folder(info: zipfile.ZipInfo) -> bool:
    """True for an entry that is a plain folder and holds nothing: its name
    ends in one ``/``, its mode is absent or a directory, and both sizes and
    the CRC are zero. Any other entry with a ``/`` at its end is no folder, so
    :func:`_check_entry_kind` refuses it."""
    name = info.orig_filename
    return (name.endswith("/") and not name.endswith("//")
            and stat.S_IFMT(info.external_attr >> 16) in (0, stat.S_IFDIR)
            and (info.compress_size, info.file_size, info.CRC) == (0, 0, 0))


def _check_entry_kind(info: zipfile.ZipInfo) -> None:
    """Refuse a directory entry, a link and a special file (§5.1 item 2).
    The type of an entry is in the high 16 bits of ``external_attr``."""
    mode = info.external_attr >> 16
    if stat.S_ISLNK(mode):
        raise ReleaseRefused("zip_link")
    kind = stat.S_IFMT(mode)
    if info.orig_filename.endswith("/") or info.external_attr & 0x10 or (
            kind and kind != stat.S_IFREG):
        raise ReleaseRefused("zip_special_file")


def _extra_ids(extra: bytes) -> list[int]:
    """The header ids of the extra field *extra*. A block that runs past the
    end of the field is a zip that two tools read in two ways."""
    ids: list[int] = []
    pos = 0
    while pos + 4 <= len(extra):
        hid, size = struct.unpack_from("<HH", extra, pos)
        ids.append(hid)
        pos += 4 + size
    if pos != len(extra):
        raise ReleaseRefused("zip_layout")
    return ids


def _check_names(info: zipfile.ZipInfo, local_extra: bytes = b"") -> None:
    """Refuse an entry that gives its path in two ways: a name that the
    reader changed (``filename`` is not ``orig_filename``), or a Unicode
    Path or Unicode Comment extra field in the central or the local header.
    A ZIP64 extra field gives ``zip_zip64``."""
    if info.filename != info.orig_filename:
        raise ReleaseRefused("zip_name_ambiguous")
    ids = {*_extra_ids(info.extra), *_extra_ids(local_extra)}
    if _NAME_EXTRAS & ids:
        raise ReleaseRefused("zip_name_ambiguous")
    if _ZIP64_EXTRA in ids:
        raise ReleaseRefused("zip_zip64")


def _check_local_header(data: bytes, info: zipfile.ZipInfo) -> tuple[int, int]:
    """Refuse an entry whose local header does not agree with the central
    directory: the name, each flag bit, the method, and the CRC and sizes. With a data descriptor, the local
    header holds zero for the CRC and sizes, and the descriptor after the
    data holds them. Answers the offset of the data and the end of the entry."""
    offset = info.header_offset
    if offset < 0 or offset + _LOCAL_HEADER.size > len(data):
        raise ReleaseRefused("zip_header_mismatch")
    (sig, _ver, flags, method, _time, _date, crc, csize, usize, name_len,
     extra_len) = _LOCAL_HEADER.unpack_from(data, offset)
    start = offset + _LOCAL_HEADER.size
    name = data[start:start + name_len]
    local_extra = data[start + name_len:start + name_len + extra_len]
    encoding = "utf-8" if info.flag_bits & _UTF8_BIT else "cp437"
    try:
        central = info.orig_filename.encode(encoding)
    except UnicodeEncodeError as exc:  # pragma: no cover - the name was decoded so
        raise ReleaseRefused("zip_header_mismatch") from exc
    if (sig != b"PK\x03\x04" or name != central or method != info.compress_type
            or flags != info.flag_bits):
        raise ReleaseRefused("zip_header_mismatch")
    _check_names(info, local_extra)
    data_start = start + name_len + extra_len
    end = data_start + info.compress_size
    if flags & _DESCRIPTOR_BIT:
        if (crc, csize, usize) != (0, 0, 0):
            raise ReleaseRefused("zip_header_mismatch")
        return data_start, end + _descriptor_size(data, end, info)
    if (crc, csize, usize) != (info.CRC, info.compress_size, info.file_size):
        raise ReleaseRefused("zip_header_mismatch")
    return data_start, end


def _descriptor_size(data: bytes, pos: int, info: zipfile.ZipInfo) -> int:
    """The size of the data descriptor at *pos*: 16 bytes with its
    signature, or 12 bytes with none. It must repeat the CRC and the sizes
    of the central directory. A ZIP64 descriptor is refused."""
    want = (info.CRC, info.compress_size, info.file_size)
    if data[pos:pos + 4] == b"PK\x07\x08" and pos + 16 <= len(data) and struct.unpack_from(
            "<III", data, pos + 4) == want:
        return 16
    if pos + 12 <= len(data) and struct.unpack_from("<III", data, pos) == want:
        return 12
    raise ReleaseRefused("zip_header_mismatch")


def _central_entries(data: bytes) -> tuple[list[zipfile.ZipInfo], int]:
    """The entries of the zip *data*, read by THIS parser only: the classic
    end record at the last 22 bytes, then its central records.

    ``zipfile.ZipFile`` is not used. It follows a ZIP64 end record, and so
    it can read a second central directory that a classic reader does not
    see. Here a ZIP64 locator or end record is refused, the end record has
    no comment, one disk and equal counts, and the central records end
    where the end record starts. Answers the entries and the offset of the
    central directory."""
    end_at = len(data) - _END_RECORD.size
    if end_at < 0 or data[end_at:end_at + 4] != b"PK\x05\x06":
        # An end record that is not at the end is a layout that hides bytes.
        raise ReleaseRefused("zip_layout" if b"PK\x05\x06" in data else "zip_invalid")
    (_sig, disk, disk_cd, on_disk, total, size_cd, offset_cd,
     comment_len) = _END_RECORD.unpack_from(data, end_at)
    locator_at = end_at - _ZIP64_LOCATOR_SIZE
    record_at = locator_at - _ZIP64_END_SIZE
    if (locator_at >= 0 and data[locator_at:locator_at + 4] == b"PK\x06\x07") or (
            record_at >= 0 and data[record_at:record_at + 4] == b"PK\x06\x06"):
        raise ReleaseRefused("zip_zip64")
    # 0xFFFF and 0xFFFFFFFF tell a reader to take the value from a ZIP64 record.
    if 0xFFFF in (on_disk, total) or 0xFFFFFFFF in (size_cd, offset_cd):
        raise ReleaseRefused("zip_zip64")
    if disk or disk_cd or comment_len or on_disk != total or offset_cd + size_cd != end_at:
        raise ReleaseRefused("zip_layout")
    if total > MAX_ENTRIES:
        raise ReleaseRefused("zip_too_many_entries")
    infos: list[zipfile.ZipInfo] = []
    pos = offset_cd
    for _ in range(total):
        if pos + _CENTRAL_HEADER.size > end_at:
            raise ReleaseRefused("zip_layout")
        (sig, made_by, _need, flags, method, _time, _date, crc, csize, usize, name_len,
         extra_len, comment, disk_start, internal, external,
         offset) = _CENTRAL_HEADER.unpack_from(data, pos)
        if sig != b"PK\x01\x02" or comment or disk_start:
            raise ReleaseRefused("zip_layout")
        start = pos + _CENTRAL_HEADER.size
        pos = start + name_len + extra_len
        if pos > end_at:
            raise ReleaseRefused("zip_layout")
        try:
            name = data[start:start + name_len].decode(
                "utf-8" if flags & _UTF8_BIT else "cp437")
        except UnicodeDecodeError as exc:
            raise ReleaseRefused("zip_path_unsafe") from exc
        info = zipfile.ZipInfo(name)
        info.orig_filename = name
        info.flag_bits = flags
        info.compress_type = method
        info.CRC = crc
        info.compress_size = csize
        info.file_size = usize
        info.extra = data[start + name_len:pos]
        info.create_system = made_by >> 8
        info.internal_attr = internal
        info.external_attr = external
        info.header_offset = offset
        infos.append(info)
    if pos != end_at:
        raise ReleaseRefused("zip_layout")
    return infos, offset_cd


def _inflate(raw: bytes, room: int, code: str) -> bytes:
    """Inflate the raw deflate stream *raw*. The read counts the bytes and
    stops one byte past *room* with *code*, so a header that lies or a zip
    bomb ends at the cap. The stream must end at the last byte of *raw*:
    another tool could read the bytes after an early end."""
    d = zlib.decompressobj(-zlib.MAX_WBITS)
    chunks: list[bytes] = []
    got = 0
    buf = raw
    try:
        while not d.eof:
            out = d.decompress(buf, min(_READ_CHUNK, room - got + 1))
            buf = d.unconsumed_tail
            if out:
                got += len(out)
                if got > room:
                    raise ReleaseRefused(code)
                chunks.append(out)
            elif not buf:
                break
    except zlib.error as exc:
        raise ReleaseRefused("zip_invalid") from exc
    if not d.eof:
        raise ReleaseRefused("zip_invalid")
    if d.unused_data or buf:
        raise ReleaseRefused("zip_layout")
    return b"".join(chunks)


def _read_entry(data: bytes, info: zipfile.ZipInfo, start: int, room: int) -> bytes:
    """The bytes of one entry, read from *data* at *start*. A stored entry
    has equal sizes. The CRC of the bytes must be the CRC of the header."""
    raw = data[start:start + info.compress_size]
    if len(raw) != info.compress_size:
        raise ReleaseRefused("zip_invalid")
    if info.compress_type == zipfile.ZIP_STORED:
        if info.compress_size != info.file_size:
            raise ReleaseRefused("zip_header_mismatch")
        if len(raw) > room:
            raise ReleaseRefused("zip_unpacked_too_large")
        body = raw
    elif info.file_size < room:
        # The header names fewer bytes than the cap: more bytes is a header
        # that lies, and the read stops one byte past its size.
        body = _inflate(raw, info.file_size, "zip_header_mismatch")
    else:
        body = _inflate(raw, room, "zip_unpacked_too_large")
    if len(body) != info.file_size:
        raise ReleaseRefused("zip_header_mismatch")
    if zlib.crc32(body) != info.CRC:
        raise ReleaseRefused("zip_invalid")
    return body


def _check_body(name: str, body: bytes) -> None:
    if name.lower().endswith(_ARCHIVE_SUFFIXES) or body.startswith(_ARCHIVE_MAGIC) or (
            body[257:262] == b"ustar"):
        raise ReleaseRefused("zip_nested_archive")
    if b"\x00" in body:
        raise ReleaseRefused("zip_not_text")
    try:
        body.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ReleaseRefused("zip_not_text") from exc


def _checked_entry(data: bytes, info: zipfile.ZipInfo, seen: set[str], folders: set[str], *,
                   skip_folders: bool) -> tuple[int, int, int]:
    """The checks of :func:`read_zip` that read one entry. It adds the name to
    *seen*, and a plain folder to *folders*. Answers the header offset, the end
    of the entry and the offset of its data."""
    name = info.orig_filename
    if skip_folders and _is_folder(info):
        folders.add(name)
        name = name[:-1]
    else:
        _check_entry_kind(info)
    _check_entry_name(name)
    if info.flag_bits & _ENCRYPTED_BITS:
        raise ReleaseRefused("zip_encrypted")
    if info.flag_bits & ~_ALLOWED_FLAGS:
        raise ReleaseRefused("zip_flag_unknown")
    if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
        raise ReleaseRefused("zip_method")
    folded = name.lower()
    if folded in seen:
        raise ReleaseRefused("zip_duplicate_name")
    seen.add(folded)
    data_start, end = _check_local_header(data, info)
    return info.header_offset, end, data_start


def read_zip(data: bytes, *, skip_folders: bool = False) -> dict[str, bytes]:
    """The files of the zip *data*, as a map of path to bytes, read in
    memory only. Nothing touches a disk.

    One parser of this module reads the end record and the central
    directory (:func:`_central_entries`). ``zipfile.ZipFile`` builds no
    second view of the entries.

    The checks, in order: the cap of the zip, the end record, the entry
    count and the central directory, then for each entry the path, the
    kind (no link, no directory entry, no special file), the encryption,
    the flag bits, the method (stored or deflate), a duplicate or case-colliding name, the
    local header and a second name. The entries and the central directory
    must cover each byte of the zip, with no gap. Then the read counts the
    unpacked bytes against :data:`MAX_UNPACKED_BYTES`. Each file is UTF-8
    text with no NUL, and no file is an archive.

    A data descriptor is allowed: a writer to a stream (``zip -``, Node
    ``archiver``) makes one. A ZIP64 record is refused: no release needs one.

    *skip_folders* is for the zip of an outside agent (STU-CAP-2 slice B1). A
    plain folder entry (:func:`_is_folder`) is then no refusal, and the answer
    leaves it out. Each check of the path, the flags, the duplicate names, the
    local header and the span still reads it, so it can hide no byte. The
    default refuses each folder entry, because a release holds files only. With
    *skip_folders*, a refusal of one entry also names its path in ``entry``. The
    text of a refusal never holds it, and a release gets no ``entry``."""
    if not isinstance(data, bytes) or len(data) > MAX_ZIP_BYTES:
        raise ReleaseRefused("zip_too_large")
    if not data.startswith(b"PK\x03\x04"):
        raise ReleaseRefused("zip_invalid")
    infos, offset_cd = _central_entries(data)
    seen: set[str] = set()
    spans: list[tuple[int, int, int]] = []
    folders: set[str] = set()
    for info in infos:
        try:
            spans.append(_checked_entry(data, info, seen, folders, skip_folders=skip_folders))
        except ReleaseRefused as exc:
            exc.entry = info.orig_filename if skip_folders else None
            raise
    pos = 0
    for begin, end, _start in sorted(spans):
        if begin != pos:
            raise ReleaseRefused("zip_layout")
        pos = end
    if pos != offset_cd:
        raise ReleaseRefused("zip_layout")
    out: dict[str, bytes] = {}
    total = 0
    for info, (_begin, _end, start) in zip(infos, spans, strict=True):
        if info.orig_filename in folders:
            continue
        body = _read_entry(data, info, start, MAX_UNPACKED_BYTES - total)
        total += len(body)
        try:
            _check_body(info.orig_filename, body)
        except ReleaseRefused as exc:
            exc.entry = info.orig_filename if skip_folders else None
            raise
        out[info.orig_filename] = body
    return out


# --- the commit -------------------------------------------------------------


def blob_sha1(data: bytes) -> str:
    """The git blob SHA-1 of *data*: ``sha1("blob <size>\\0" + data)``. Git
    names each file of a tree with it (G6)."""
    return hashlib.sha1(b"blob %d\x00" % len(data) + data, usedforsecurity=False).hexdigest()


def check_commit_tree(files: Mapping[str, bytes], tree: Mapping[str, str], root: str) -> dict[str, str]:
    """Refuse a zip whose files are not the files of the app folder at the
    commit (G6). *tree* maps each path of the repository tree at ``commit``
    to its blob SHA-1. *root* is :func:`app_root`. Each zip file must be in
    the tree at ``<root>/<path>``, with an equal blob SHA-1. The check goes
    one way: a tree file that the zip does not hold is no refusal. Answers
    the blob SHA-1 of each zip file."""
    out: dict[str, str] = {}
    for path, body in files.items():
        sha = blob_sha1(body)
        repo_path = f"{root}/{path}" if root else path
        if tree.get(repo_path) != sha:
            raise ReleaseRefused("commit_mismatch")
        out[path] = sha
    return out


# --- the folder -------------------------------------------------------------


def _path_allowed(path: str) -> bool:
    """True when §5.1 allows the zip path *path*: a path that the folder
    table of ``ai_studio.md`` §6.5 names, or a path that the draft store
    keeps as screen source (G8)."""
    if not other_paths({path: ""}):
        return True
    try:
        stored = stored_path(path)
    except FolderRefused:
        return False
    return is_screen_source(stored)


def check_kit(kit: tuple[str, str], today: date) -> str:
    """The highest contract version in the range *kit* that this server
    serves on *today* (``studio_contract.check_contract``)."""
    low, high = int(kit[0]), int(kit[1])
    served = [row.version for row in CONTRACT_VERSIONS
              if low <= int(row.version) <= high
              and check_contract(row.version, today).status != "refused"]
    if not served:
        raise ReleaseRefused("kit_unsupported")
    return max(served, key=int)


def _texts(files: Mapping[str, bytes]) -> dict[str, str]:
    out: dict[str, str] = {}
    for path, body in files.items():
        try:
            out[path] = body.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ReleaseRefused("zip_not_text") from exc
    return out


def _check_listing(release: Release, listing: Listing) -> None:
    for key in COPIED_KEYS:
        if getattr(release, key) != getattr(listing, key):
            raise ReleaseRefused("listing_mismatch", where=f"$.{key}")


def _manifest_size(manifest: Mapping[str, Any]) -> None:
    try:
        size = len(json.dumps(manifest, ensure_ascii=False, allow_nan=False).encode("utf-8"))
    except (TypeError, ValueError, UnicodeEncodeError) as exc:
        raise ReleaseRefused("folder_invalid") from exc
    if size > MAX_MANIFEST_BYTES:
        raise ReleaseRefused("manifest_too_large")


def _check_stored_files(files: Mapping[str, str]) -> None:
    """The path and size rules of the draft store, on the stored files."""
    try:
        check_file_paths(files)
    except StudioPathError as exc:
        raise ReleaseRefused("path_refused") from exc
    try:
        encoded = check_files_text(files)
    except StudioPathError as exc:
        raise ReleaseRefused("files_too_large") from exc
    if check_source_size(len(encoded.encode("utf-8")), len(files), "browser"):
        raise ReleaseRefused("files_too_large")


def check_folder(release: Release, files: Mapping[str, bytes], today: date) -> CheckedFolder:
    """Check the app folder *files* of the zip (§6.2 steps 4 and 6 to 8).

    The order: the paths of §5.1, the key shapes on each file and path (G9),
    the strict JSON of each ``.json`` file with the key shapes of its decoded
    text, ``listing.json`` and its copy in ``release.json``, the one join and
    the one validator with ``catalog=None`` (with the manifest cap first),
    the text rules on the decoded manifest, the ``id`` of ``app.json``, the
    path and size rules of the draft store, the keys of ``deprecated`` and
    ``locked``, and the kit range."""
    if not all(_path_allowed(p) for p in files):
        raise ReleaseRefused("path_not_allowed")
    texts = _texts(files)
    if holds_code_key_shape("\n".join(texts)) or any(holds_code_key_shape(t)
                                                     for t in texts.values()):
        raise ReleaseRefused("key_shape")
    for path, text in texts.items():
        if path.endswith(".json") and path != LISTING_FILE:
            _check_key_shapes(loads_strict(text, floats=True))
    if LISTING_FILE not in files:
        raise ReleaseRefused("listing_missing")
    listing = parse_listing_json(files[LISTING_FILE])
    _check_listing(release, listing)
    try:
        manifest, stored, problems = join_folder(texts)
    except FolderRefused as exc:
        raise ReleaseRefused("folder_invalid") from exc
    if manifest is not None:
        # Before the problems: the validator refuses a large manifest too,
        # and this code names the cause.
        _manifest_size(manifest)
    if manifest is None or problems:
        raise ReleaseRefused("folder_invalid", problems=problems)
    # The join decodes skill/SKILL.md too. So the decoded manifest gets the
    # text rules of a JSON file before a later slice stores it.
    _check_bad_text(manifest)
    _check_key_shapes(manifest)
    if manifest.get("id") != release.slug:
        raise ReleaseRefused("app_id_mismatch")
    if manifest.get("assets"):
        # STU-ART (task 6523): a release holds text files only, so the pictures would be lost.
        raise ReleaseRefused("assets_unsupported")
    _check_stored_files(stored)
    components = tuple(component_keys(manifest))
    if set(listing.deprecated) - set(components) or set(listing.locked) - set(components):
        raise ReleaseRefused("listing_key_unknown")
    kit_version = check_kit(listing.kit, today)
    return CheckedFolder(listing=listing, manifest=manifest, files=stored,
                         components=components, kit_version=kit_version)


# --- the version ------------------------------------------------------------


def check_version(version: str, sha256: str, components: Iterable[str],
                  prior: Iterable[PriorVersion]) -> bool:
    """Check the version against each stored version of the slug (§6.2 step 9).

    Answers False when the slug holds this version with this SHA-256: the
    version is already staged, so the ingest writes nothing (G2). The same
    version with another SHA-256 gets ``version_changed``. A version that is
    not higher than each stored version gets ``version_not_higher``. A
    component that the highest stored version holds, and that this version
    drops, must be in ``deprecated`` of that stored version
    (``bundles.undeclared_removals``)."""
    stored = [p for p in prior if parse_version(p.version) is not None]
    for p in stored:
        if p.version == version:
            if p.sha256 == sha256:
                return False
            raise ReleaseRefused("version_changed")
    if not stored:
        return True
    current = parse_version(version)
    highest = max(stored, key=lambda p: parse_version(p.version) or (0, 0, 0))
    if current is None or current <= (parse_version(highest.version) or (0, 0, 0)):
        raise ReleaseRefused("version_not_higher")
    if undeclared_removals(highest.components, highest.deprecated, components):
        raise ReleaseRefused("component_removed")
    return True


# --- the whole check --------------------------------------------------------


def check_release(*, tag: str, assets: Mapping[str, bytes], source: ReleaseSource,
                  tree: Mapping[str, str], prior: Iterable[PriorVersion],
                  today: date) -> CheckedRelease:
    """Run each pure check of §6.2 on one release, in order.

    *assets* maps each asset name of the GitHub release to its bytes.
    *tree* maps each path of the repository tree at ``commit`` to its blob
    SHA-1. *prior* holds the stored versions of the slug. The caller reads
    each of them. This module does no I/O.

    The order: the tag, the asset names, ``release.json``, the tag against
    it, the assets against its proof, the source, the shape of the
    signature, the size and SHA-256 of the zip, the safe unzip, the commit,
    the folder, and the version. The network checks of step 3 (the tag
    names ``commit``, the default branch holds it), the signature check and
    the slug owner are the caller's (``customer_console/app_releases.py``),
    with :func:`check_commit_place`, :func:`check_signature` and
    :func:`check_slug_owner`."""
    slug, version = parse_tag(tag)
    check_assets(slug, version, assets)
    release = parse_release_json(assets[RELEASE_FILE])
    _check_tag(release, slug, version)
    check_assets(slug, version, assets, proof_type=release.proof_type)
    check_source(release, None, source)
    signature = None
    if release.proof_type == PROOF_PUBLISHER_KEY:
        signature = decode_signature(assets[SIGNATURE_FILE])
    data = assets[zip_name(slug, version)]
    check_zip_bytes(release, data)
    files = read_zip(data)
    files_sha1 = check_commit_tree(files, tree, app_root(source, slug))
    folder = check_folder(release, files, today)
    check_source(release, folder.listing.publisher, source)
    new = check_version(release.version, release.sha256, folder.components, prior)
    return CheckedRelease(release=release, folder=folder, signature=signature, new=new,
                          files_sha1=files_sha1)
