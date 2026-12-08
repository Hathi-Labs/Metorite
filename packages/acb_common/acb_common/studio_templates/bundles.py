"""The first-party bundle registry of the App Store (MKT-1).

Spec: ``project-docs/specs/app_marketplace.md`` section 5. A listed app is a
template of this registry with a listing file. The listing files sit in the
folder ``store`` beside the templates:

* ``store/<id with _>.json``: the listing of one template (section 5.1).
* ``store/presets.json``: the preset registry of ``building_blocks.md`` 4.2.
* ``store/versions.lock.json``: for each listing and each released version,
  the ``manifest_hash``, the component keys (section 9.2) and the deprecated keys.

This is NOT a second registry (D205). The manifest stays the template file, and
the store adds the version and the listing facts. The module reads no file at
import, so a bad store file makes the test red and never stops a service.

Fence (R7): ``tests/unit/test_studio_bundles.py`` holds rules 1, 2, 3 and 5 of
section 5.3 and the dependency cycle of section 6.6 through :func:`registry_errors`.
"""

from __future__ import annotations

import copy
import json
import re
from collections.abc import Iterable, Mapping
from itertools import pairwise
from pathlib import Path
from typing import Any

from acb_common.studio_manifest import manifest_hash

__all__ = [
    "LISTING_KEYS",
    "LOCK_FILE",
    "PRESETS_FILE",
    "STORE_DIR",
    "check_registry",
    "component_keys",
    "list_listings",
    "list_presets",
    "load_lock",
    "lock_entry",
    "parse_version",
    "read_json",
    "registry_errors",
    "undeclared_removals",
]

_DIR = Path(__file__).resolve().parent
STORE_DIR = _DIR / "store"
PRESETS_FILE = "presets.json"
LOCK_FILE = "versions.lock.json"

#: The keys of a listing file, and no other (section 5.1).
LISTING_KEYS: frozenset[str] = frozenset({
    "version", "publisher", "category", "description", "support", "data_statement",
    "licence", "locked", "deprecated", "standard",
})
#: The text keys of a listing file. Each one holds plain text that is not empty.
_TEXT_KEYS = ("publisher", "category", "description", "support", "data_statement", "licence")
#: Stage 1 lists first-party apps only (D207.3).
STAGE_1_PUBLISHER = "metorite"

#: ASCII digits only: ``\d`` also takes other scripts, and ``$`` takes an end of line.
#: Each number has at most 9 digits. A longer number is no version, so
#: ``int()`` never meets a text past its digit limit (PUB-2a-3).
_VERSION_RE = re.compile(r"(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})")
#: The longest text of a version: three numbers of 9 digits and two dots.
MAX_VERSION_CHARS = 29

#: The top-level keys that have their own component keys (section 9.2). Each
#: other top-level key of a manifest is one component, ``top:<key>``.
_LISTED_KEYS = frozenset({"objects", "actions", "views", "pages", "workflows", "nav", "skill"})


def _file_name(listing_id: str) -> str:
    return f"{listing_id.replace('-', '_')}.json"


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise ValueError(f"duplicate key {key!r}")
        out[key] = value
    return out


def read_json(path: Path) -> Any:
    """The JSON of a registry file. A duplicate key raises ``ValueError``.

    Plain ``json.loads`` keeps the last value of a duplicate key. So a second
    ``"1.0.0"`` entry in the lock file could hide the released hash."""
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_no_duplicate_keys)


_read = read_json


def parse_version(version: object) -> tuple[int, int, int] | None:
    """The three numbers of a semantic version such as ``1.0.0``, or None."""
    if not isinstance(version, str) or len(version) > MAX_VERSION_CHARS:
        return None
    m = _VERSION_RE.fullmatch(version)
    return (int(m[1]), int(m[2]), int(m[3])) if m else None


def undeclared_removals(before: Iterable[str], deprecated: Iterable[str],
                        after: Iterable[str]) -> list[str]:
    """The sorted component keys that the version after removes, and that the
    version before does not list in ``deprecated`` (rule 3 of section 5.3).
    The bundle lock and the release ingest (``acb_common.app_release``) read
    this one rule."""
    return sorted(set(before) - set(after) - set(deprecated))


def component_keys(manifest: Mapping[str, Any]) -> list[str]:
    """The sorted component keys of *manifest* (section 9.2).

    It reads the raw JSON dict, never a model dump. A model default would add a
    key that the file does not hold, and a later model field would then change
    each locked list. An empty ``rules`` list, ``nav`` or ``skill`` is no component.
    """
    keys: set[str] = set()
    for obj in manifest.get("objects") or []:
        name = obj.get("name")
        keys.add(f"object:{name}")
        for field in obj.get("fields") or []:
            keys.add(f"field:{name}.{field.get('key')}")
        if obj.get("rules"):
            keys.add(f"rules:{name}")
    for top, kind in (("actions", "action"), ("views", "view"), ("pages", "page"),
                      ("workflows", "workflow")):
        for item in manifest.get(top) or []:
            keys.add(f"{kind}:{item.get('id')}")
    if manifest.get("nav"):
        keys.add("nav")
    if manifest.get("skill"):
        keys.add("skill")
    keys |= {f"top:{k}" for k in manifest if k not in _LISTED_KEYS}
    return sorted(keys)


def _needed_listings(manifest: Mapping[str, Any], listing_ids: set[str]) -> list[str]:
    """The listings that *manifest* needs: ``needs: [{"package": <id>}]`` (section 6.6).

    ``extends`` names a host, and the host is one more package need
    (``package_host.md`` 8.2). A need of a package that is not a listing, such as
    a system package, is no edge."""
    out: list[str] = []
    host = manifest.get("extends")
    if isinstance(host, str) and host in listing_ids:
        out.append(host)
    for need in manifest.get("needs") or []:
        pkg = need.get("package") if isinstance(need, dict) else None
        if isinstance(pkg, str) and pkg in listing_ids and pkg not in out:
            out.append(pkg)
    return out


def _cycle(edges: Mapping[str, list[str]]) -> list[str] | None:
    """One dependency cycle as a path that starts and ends on the same id, or None."""
    state: dict[str, int] = {}  # 1 = on the path, 2 = done
    path: list[str] = []

    def visit(node: str) -> list[str] | None:
        state[node] = 1
        path.append(node)
        for nxt in edges.get(node, []):
            if state.get(nxt) == 1:
                return [*path[path.index(nxt):], nxt]
            if nxt not in state:
                found = visit(nxt)
                if found:
                    return found
        path.pop()
        state[node] = 2
        return None

    for node in sorted(edges):
        if node not in state:
            found = visit(node)
            if found:
                return found
    return None


def check_registry(
    listings: Mapping[str, Mapping[str, Any]],
    manifests: Mapping[str, Mapping[str, Any] | None],
    lock: Mapping[str, Any],
    presets: Any,
) -> list[str]:
    """Each error of the store registry, as one line of text. Pure: it reads no file.

    *listings* maps a listing id to its listing file. *manifests* maps a listing
    id to its template manifest, or None when the registry has no template.
    The rules are those of section 5.3 (1, 2 and 3) and of section 6.6 (a cycle).
    Rule 5 (the validator and the scan) is in the test, beside the template test.
    """
    errors: list[str] = []
    ids = set(listings)
    edges: dict[str, list[str]] = {}
    for lid in sorted(listings):
        listing = listings[lid]
        manifest = manifests.get(lid)
        if manifest is None:
            errors.append(f"{lid}: the listing has no template in the registry.")
            continue
        if not isinstance(listing, Mapping):
            errors.append(f"{lid}: the listing file is not an object.")
            continue
        extra, missing = set(listing) - LISTING_KEYS, LISTING_KEYS - set(listing)
        if extra or missing:
            errors.append(f"{lid}: the listing keys differ. Extra {sorted(extra)}, missing {sorted(missing)}.")
            continue
        for key in _TEXT_KEYS:
            if not isinstance(listing[key], str) or not listing[key].strip():
                errors.append(f"{lid}: `{key}` must be text that is not empty.")
        if listing["publisher"] != STAGE_1_PUBLISHER:
            errors.append(f"{lid}: stage 1 lists the publisher `{STAGE_1_PUBLISHER}` only.")
        if not isinstance(listing["standard"], bool):
            errors.append(f"{lid}: `standard` must be true or false.")
        keys = component_keys(manifest)
        for key in ("locked", "deprecated"):
            named = listing[key]
            if not isinstance(named, list) or not all(isinstance(k, str) for k in named):
                errors.append(f"{lid}: `{key}` must be a list of component keys.")
                continue
            unknown = sorted(set(named) - set(keys))
            if unknown:
                errors.append(f"{lid}: `{key}` names a key that the manifest does not hold: {unknown}.")
        edges[lid] = _needed_listings(manifest, ids)
        errors += _version_errors(lid, listing, manifest, keys, lock.get(lid))
    extra_lock = sorted(set(lock) - ids)
    if extra_lock:
        errors.append(f"The lock file names a listing with no listing file: {extra_lock}.")
    cycle = _cycle(edges)
    if cycle:
        errors.append(f"A dependency cycle: {' -> '.join(cycle)}.")
    errors += _preset_errors(presets, ids, edges)
    return errors


def _version_errors(
    lid: str, listing: Mapping[str, Any], manifest: Mapping[str, Any],
    keys: list[str], released: Any,
) -> list[str]:
    """Rules 1, 2 and 3 of section 5.3 for one listing."""
    version = listing["version"]
    current = parse_version(version)
    if current is None:
        return [f"{lid}: the version `{version}` is not a semantic version such as 1.0.0."]
    if not isinstance(released, Mapping) or version not in released:
        return [f"{lid}: the lock file holds no entry for version {version}. Add one."]
    errors: list[str] = []
    order: list[tuple[tuple[int, int, int], str]] = []
    for v in released:
        parsed = parse_version(v)
        if parsed is None:
            errors.append(f"{lid}: the lock version `{v}` is not a semantic version.")
        else:
            order.append((parsed, v))
    order.sort()
    # Rule 2: a version rises. The listing serves its highest released version.
    if order and order[-1][1] != version:
        errors.append(f"{lid}: the version {version} is lower than the released {order[-1][1]}.")
    entry = released[version]
    # Rule 1: a released version never changes.
    got = manifest_hash(manifest)
    if entry.get("manifest_hash") != got:
        errors.append(
            f"{lid}: the manifest changed, but the version {version} is released. "
            f"Raise the version and add a lock entry (the new hash is {got})."
        )
    if entry.get("components") != keys:
        errors.append(f"{lid}: the lock components of {version} differ from the manifest.")
    if sorted(entry.get("deprecated") or []) != sorted(listing["deprecated"]):
        errors.append(f"{lid}: the lock deprecated keys of {version} differ from the listing.")
    # Rule 3: deprecate before removal.
    for (_, old), (_, new) in pairwise(order):
        before, after = released[old], released[new]
        undeclared = undeclared_removals(before.get("components") or [],
                                         before.get("deprecated") or [],
                                         after.get("components") or [])
        if undeclared:
            errors.append(
                f"{lid}: version {new} removes {undeclared}, "
                f"but version {old} does not list them in `deprecated`."
            )
    return errors


def _preset_errors(presets: Any, ids: set[str], edges: Mapping[str, list[str]]) -> list[str]:
    """A preset names known listings once each, and a needed listing comes first."""
    if not isinstance(presets, list):
        return [f"{PRESETS_FILE} must hold a list of presets."]
    errors: list[str] = []
    seen: set[str] = set()
    for i, preset in enumerate(presets):
        if not isinstance(preset, Mapping):
            errors.append(f"Preset {i} is not an object.")
            continue
        pid = preset.get("id")
        if not isinstance(pid, str) or not pid or pid in seen:
            errors.append(f"Preset {i}: the id is missing or not unique.")
        seen.add(str(pid))
        for key in ("name", "purpose"):
            if not isinstance(preset.get(key), str) or not preset[key].strip():
                errors.append(f"Preset {pid}: `{key}` must be text that is not empty.")
        members = preset.get("listings")
        if not isinstance(members, list) or not members:
            errors.append(f"Preset {pid}: `listings` must name one listing or more.")
            continue
        if not all(isinstance(m, str) for m in members):
            errors.append(f"Preset {pid}: `listings` must be listing ids.")
            continue
        if len(members) != len(set(members)):
            errors.append(f"Preset {pid}: a listing shows more than once.")
        unknown = [m for m in members if m not in ids]
        if unknown:
            errors.append(f"Preset {pid}: unknown listings {unknown}.")
        for at, member in enumerate(members):
            later = [d for d in edges.get(member, []) if d in members[at + 1:]]
            if later:
                errors.append(f"Preset {pid}: {member} needs {later}, so they come first.")
    return errors


# --- the files ------------------------------------------------------------


def _listing_files(errors: list[str] | None = None) -> dict[str, dict[str, Any]]:
    """The listing files by id. A file whose name is not ``_file_name(id)``, such
    as ``field-visits.json``, is no listing. It goes to *errors*, so it never
    hides the real file."""
    out: dict[str, dict[str, Any]] = {}
    for path in sorted(STORE_DIR.glob("*.json")):
        if path.name in (PRESETS_FILE, LOCK_FILE):
            continue
        lid = path.stem.replace("_", "-")
        if path.name != _file_name(lid):
            if errors is not None:
                errors.append(f"The store file {path.name} must be named {_file_name(lid)}.")
            continue
        out[lid] = _read(path)
    return out


def load_lock() -> dict[str, Any]:
    """The lock file: listing id, then version, then the released facts."""
    return _read(STORE_DIR / LOCK_FILE)


def lock_entry(listing_id: object, version: object) -> dict[str, Any] | None:
    """The released facts of one listing at one version, or None."""
    if not isinstance(listing_id, str) or not isinstance(version, str):
        return None
    entry = (load_lock().get(listing_id) or {}).get(version)
    return copy.deepcopy(entry) if isinstance(entry, dict) else None


def list_presets() -> list[dict[str, Any]]:
    """The presets, in file order."""
    return _read(STORE_DIR / PRESETS_FILE)


def list_listings() -> list[dict[str, Any]]:
    """The listings, in the gallery order of the templates (section 5.2).

    Each one holds the id, the name and the summary of the manifest, and the
    facts of the listing file. A template with no listing file is not listed."""
    from acb_common.studio_templates import TEMPLATE_IDS, get_template

    files = _listing_files()
    out: list[dict[str, Any]] = []
    for tid in TEMPLATE_IDS:
        listing = files.get(tid)
        doc = get_template(tid)
        if listing is None or doc is None:
            continue
        out.append({"id": tid, "name": doc["name"], "summary": doc["purpose"], **copy.deepcopy(listing)})
    return out


def registry_errors() -> list[str]:
    """Each error of the store files on disk. The test holds it empty."""
    from acb_common.studio_templates import get_template

    errors: list[str] = []
    listings = _listing_files(errors)
    manifests = {lid: get_template(lid) for lid in listings}
    return errors + check_registry(listings, manifests, load_lock(), list_presets())
