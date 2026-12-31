"""The one join and split of a Studio app folder (WS-STU ONE-3, ``ai_studio.md`` §6.5, D255).

An app is a folder. Studio, the MCP tools and the CLI read and write this one
layout, and the server joins and splits it HERE, beside the one validator
(``studio_manifest.validate_manifest``):

=========================  ===================================================
``app.json``               the app, its ``order`` key, and each view and action
                           that reads no single object
``data/<object>.json``     one object, with the views and actions of that object
``pages/<id>.page.json``   one page of ready blocks
``workflows/<id>.json``    one workflow
``skill/SKILL.md``         the skill: front matter, then ``instructions``
``skill/skill.json``       the other fields of the skill
``pages/<rest>``           a stored ``screens/<rest>`` file (a custom screen)
``logic/<rest>``           a stored ``modules/<rest>`` file (a logic module)
each other path            a stored file at its own path, such as ``AGENTS.md``
                           or ``listing.json``
=========================  ===================================================

:func:`split_folder` takes the stored draft (one manifest and one file map)
and gives the folder. :func:`join_folder` is its exact inverse: a split and
then a join give the same :func:`~acb_common.studio_manifest.manifest_hash`
and the same file map. The six format rules of §6.5 hold here:

1. ``app.json`` holds ``order``: for each list of :data:`ORDERED`, the names in
   their stored order. A name that ``order`` does not list goes after the
   listed names, in path order. A listed name with no item is a problem.
2. A view goes to ``data/<o>.json`` when its ``object`` or its
   ``source.object`` names the object ``o`` (and no other object). An action
   goes there when its ``uses`` is ``object:<o>.<op>``. The join gives a record
   view of that file that names no object the object ``o`` (S3e, task 6739).
3. ``skill/SKILL.md`` has front matter with ``name`` and ``description``, each
   a JSON string. ``name`` is the name of the app, and the join ignores it.
4. The stored paths ``screens/`` and ``modules/`` show as ``pages/`` and
   ``logic/``. A stored path under ``pages/`` or ``logic/``, and a folder path
   under ``screens/`` or ``modules/``, raise :class:`FolderRefused`
   (``path_collision``), because no round trip keeps them.
5. (The store) one save, one revision: ``packages_store.save_draft_tree``.
6. The sha of a file is the SHA-256 of its UTF-8 text, and the base of a
   folder is :func:`tree_sha`. The split writes only the keys that exist, and
   the join adds no default value. The one exception is the object of rule 2,
   and no split writes a view that needs it.

Pure: no I/O, no gateway import. Fence: ``tests/unit/test_studio_folder.py``
(the round trip, and no second join in the tree).
"""

from __future__ import annotations

import hashlib
import json
import re
from bisect import bisect_left
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass, field
from itertools import islice
from json.decoder import scanstring
from typing import Any

from acb_common.app_manifests import STUDIO_LIST_COLUMNS
from acb_common.studio_manifest import (
    ManifestError,
    held_targets,
    parse_uses,
    validate_manifest,
)
from acb_common.studio_paths import AGENTS_FILE, LISTING_FILE, MODULES_DIR, SCREENS_DIR

__all__ = [
    "AGENTS_FILE",
    "APP_FILE",
    "FOLDER_PATH_COLLISION",
    "ORDERED",
    "ORDER_KEY",
    "FolderRefused",
    "file_sha",
    "folder_path",
    "is_manifest_file",
    "join_folder",
    "other_paths",
    "place_errors",
    "split_folder",
    "stored_path",
    "tree_sha",
    "unbound_views",
]

APP_FILE = "app.json"
ORDER_KEY = "order"
DATA_DIR = "data"
PAGES_DIR = "pages"
LOGIC_DIR = "logic"
WORKFLOWS_DIR = "workflows"
SKILL_FILE = "skill/SKILL.md"
SKILL_JSON = "skill/skill.json"
PAGE_SUFFIX = ".page.json"
JSON_SUFFIX = ".json"
#: The stored folders of a custom screen (G16) and a logic module (CE-3) are
#: ``SCREENS_DIR`` and ``MODULES_DIR`` of ``acb_common.studio_paths``. ONE-3
#: renames no stored key (R6).
#: The fixed indent of each JSON file of the folder, so a line locator works.
JSON_INDENT = 2
#: The lists of a manifest whose order ``app.json`` keeps (rule 1).
ORDERED = ("objects", "views", "actions", "pages", "workflows")
#: The code of :class:`FolderRefused`. The route answers 409 with it.
FOLDER_PATH_COLLISION = "path_collision"

_FRONT = "---"
_SKILL_BODY = "instructions"
_SKILL_FRONT = "description"
#: A stored name that is safe as one segment of a folder path.
_STEM = re.compile(r"[a-z][a-z0-9_-]{0,47}", re.ASCII)
#: One step of a JSON path of A2: ``.key`` or ``[index]``.
_PATH_STEP = re.compile(r"\.([^.\[\]]+)|\[(\d+)\]")
_WS = " \t\n\r"
#: The blocks that draw the records of one object (STU-MCP S3e, task 6739). A chart and a
#: stat read an aggregate through their source, and a recordPdf has its own refusal in A2.
_RECORD_BLOCKS = frozenset({"table", "form", "detail", "board", "calendar", "tree"})
#: The keys of a data file that are not keys of the object.
_OBJECT_LISTS = ("views", "actions")
#: The kind of a part of the folder that holds its own items, by its folder.
_FILE_KINDS = {"objects": DATA_DIR, "pages": PAGES_DIR, "workflows": WORKFLOWS_DIR}
_ID_KEY = {"objects": "name", "views": "id", "actions": "id", "pages": "id", "workflows": "id"}

_COLLISION_TEXT = ("The path {path} has no place in the folder of an app, so the folder and "
                   "the draft cannot match. Nothing was written. Rename or remove the file.")


class FolderRefused(Exception):
    """The draft or the folder holds a path that no round trip keeps (rule 4).
    Nothing was written. :attr:`path` names the path. The route answers 409
    :data:`FOLDER_PATH_COLLISION`."""

    code = FOLDER_PATH_COLLISION

    def __init__(self, path: str) -> None:
        super().__init__(_COLLISION_TEXT.format(path=path))
        self.path = path


# --- the tokens (rule 6) ----------------------------------------------------


def file_sha(text: str) -> str:
    """The sha of one file of the folder: the SHA-256 of its UTF-8 text."""
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()


def tree_sha(manifest_hash: str, files_sha: str | None) -> str:
    """The base of a folder: ``sha256(manifest_hash + "\\n" + (files_sha or ""))``.

    *manifest_hash* is ``studio_manifest.manifest_hash`` of the stored draft,
    the one hash of a draft. *files_sha* is ``apps.draft_files_sha256``, None
    for a draft with no files. A save that names a stale base gets 409."""
    return hashlib.sha256(f"{manifest_hash}\n{files_sha or ''}".encode()).hexdigest()


# --- the paths (rule 4) -----------------------------------------------------

_MAPPED = ((f"{SCREENS_DIR}/", f"{PAGES_DIR}/"), (f"{MODULES_DIR}/", f"{LOGIC_DIR}/"))


def folder_path(stored: str) -> str:
    """The folder path of the stored file path *stored*. ``screens/<rest>``
    shows as ``pages/<rest>`` and ``modules/<rest>`` as ``logic/<rest>``.
    Each other path shows at its own path. A stored path under ``pages/`` or
    ``logic/`` raises :class:`FolderRefused`."""
    for store_dir, shown in _MAPPED:
        if stored.startswith(store_dir):
            return shown + stored[len(store_dir):]
    for _, shown in _MAPPED:
        if stored.startswith(shown):
            raise FolderRefused(stored)
    return stored


def stored_path(path: str) -> str:
    """The stored file path of the folder path *path*, the inverse of
    :func:`folder_path`. A folder path under ``screens/`` or ``modules/``
    raises :class:`FolderRefused`, because the split would show it under
    ``pages/`` or ``logic/``."""
    for store_dir, shown in _MAPPED:
        if path.startswith(shown):
            return store_dir + path[len(shown):]
    for store_dir, _ in _MAPPED:
        if path.startswith(store_dir):
            raise FolderRefused(path)
    return path


def _part(path: str) -> tuple[str, str] | None:
    """The kind and the stem of a path that holds a part of the manifest, or
    None for a code file. The kinds are ``app``, ``skill_md``, ``skill_json``
    and the keys of :data:`_FILE_KINDS`."""
    if path == APP_FILE:
        return "app", ""
    if path == SKILL_FILE:
        return "skill_md", ""
    if path == SKILL_JSON:
        return "skill_json", ""
    head, sep, name = path.partition("/")
    if not sep or "/" in name:
        return None
    if head == DATA_DIR and name.endswith(JSON_SUFFIX) and len(name) > len(JSON_SUFFIX):
        return "objects", name[: -len(JSON_SUFFIX)]
    if head == PAGES_DIR and name.endswith(PAGE_SUFFIX) and len(name) > len(PAGE_SUFFIX):
        return "pages", name[: -len(PAGE_SUFFIX)]
    if head == WORKFLOWS_DIR and name.endswith(JSON_SUFFIX) and len(name) > len(JSON_SUFFIX):
        return "workflows", name[: -len(JSON_SUFFIX)]
    return None


def is_manifest_file(path: str) -> bool:
    """True when *path* holds a part of the manifest (§6.5). Each other path is
    a stored file, and the size limit of the code files counts it (STU-CAP-4)."""
    return _part(path) is not None


def _item_path(kind: str, stem: str) -> str:
    suffix = PAGE_SUFFIX if kind == "pages" else JSON_SUFFIX
    return f"{_FILE_KINDS[kind]}/{stem}{suffix}"


# --- the split --------------------------------------------------------------


def _json_text(doc: Any) -> str:
    return json.dumps(doc, indent=JSON_INDENT, ensure_ascii=False) + "\n"


def _owner(kind: str, item: Any, names: Collection[str]) -> str | None:
    """The object whose data file holds the view or the action *item*, or None
    for ``app.json`` (rule 2)."""
    if not isinstance(item, Mapping):
        return None
    if kind == "actions":
        ref = parse_uses(item.get("uses"))
        if ref is not None and ref.source == "object" and ref.object in names:
            return ref.object
        return None
    named = set()
    if isinstance(item.get("object"), str):
        named.add(item["object"])
    source = item.get("source")
    if isinstance(source, Mapping) and isinstance(source.get("object"), str):
        named.add(source["object"])
    if len(named) == 1:
        (only,) = named
        if only in names:
            return only
    return None


def _skill_md(manifest: Mapping[str, Any], skill: Mapping[str, Any]) -> str:
    lines = [_FRONT]
    if "name" in manifest:
        lines.append("name: " + json.dumps(manifest["name"], ensure_ascii=False))
    if _SKILL_FRONT in skill:
        lines.append(f"{_SKILL_FRONT}: " + json.dumps(skill[_SKILL_FRONT], ensure_ascii=False))
    lines.append(_FRONT)
    text = "\n".join(lines)
    body = skill.get(_SKILL_BODY)
    if isinstance(body, str):
        text += "\n" + body
    return text


class _Folder(dict):  # type: ignore[type-arg]
    """The folder that a split writes. A path that two parts take raises."""

    def put(self, path: str, text: str) -> None:
        if path in self:
            raise FolderRefused(path)
        self[path] = text


def _deal(lists: Mapping[str, list[Any]], app: dict[str, Any]) -> dict[str, dict[str, list[Any]]]:
    """Deal each view and each action to the object that holds it (rule 2).
    The rest go to *app*. Answers the lists of each object by its name."""
    names = {o["name"] for o in lists.get("objects", [])
             if isinstance(o, Mapping) and isinstance(o.get("name"), str)}
    owned: dict[str, dict[str, list[Any]]] = {n: {"views": [], "actions": []} for n in names}
    for kind in _OBJECT_LISTS:
        loose = []
        for item in lists.get(kind, ()):
            owner = _owner(kind, item, names)
            (loose if owner is None else owned[owner][kind]).append(item)
        if loose:
            app[kind] = loose
    return owned


def _split_items(out: _Folder, lists: Mapping[str, list[Any]],
                 owned: Mapping[str, Mapping[str, list[Any]]]) -> None:
    """One file for each object, page and workflow."""
    for kind in _FILE_KINDS:
        for item in lists.get(kind, ()):
            stem = item.get(_ID_KEY[kind]) if isinstance(item, Mapping) else None
            if not isinstance(stem, str) or not _STEM.fullmatch(stem):
                raise FolderRefused(f"{_FILE_KINDS[kind]}/{str(stem)[:48]}")
            doc = dict(item)
            if kind == "objects":
                for sub in _OBJECT_LISTS:
                    if sub in doc:
                        raise FolderRefused(_item_path(kind, stem))
                    if owned[stem][sub]:
                        doc[sub] = owned[stem][sub]
            out.put(_item_path(kind, stem), _json_text(doc))


def _split_skill(out: _Folder, manifest: Mapping[str, Any], skill: Mapping[str, Any]) -> None:
    """``skill/SKILL.md``, and ``skill/skill.json`` when another field exists (rule 3)."""
    out.put(SKILL_FILE, _skill_md(manifest, skill))
    rest = {k: v for k, v in skill.items()
            if k != _SKILL_FRONT and not (k == _SKILL_BODY and isinstance(v, str))}
    if rest:
        out.put(SKILL_JSON, _json_text(rest))


def split_folder(manifest: Mapping[str, Any], files: Mapping[str, str]) -> dict[str, str]:
    """The folder of a stored draft: a map of folder path to text.

    *manifest* is the draft manifest, and *files* the draft file map (G8a),
    both as the store keeps them. The split writes only the keys that exist.
    A path that two parts would take, a name that is not a safe file name,
    and a stored path under ``pages/`` or ``logic/`` raise
    :class:`FolderRefused`."""
    out = _Folder()
    lists = {k: manifest[k] for k in ORDERED if isinstance(manifest.get(k), list)}
    app: dict[str, Any] = {k: v for k, v in manifest.items()
                           if k not in lists and not (k == "skill" and isinstance(v, Mapping))}
    _split_items(out, lists, _deal(lists, app))
    skill = manifest.get("skill")
    if isinstance(skill, Mapping):
        _split_skill(out, manifest, skill)
    if lists:
        if ORDER_KEY in app:
            raise FolderRefused(APP_FILE)
        app[ORDER_KEY] = {k: [it.get(_ID_KEY[k]) if isinstance(it, Mapping) else None
                              for it in v] for k, v in lists.items()}
    out.put(APP_FILE, _json_text(app))
    for stored, text in files.items():
        shown = folder_path(stored)
        if _part(shown) is not None:
            raise FolderRefused(stored)
        out.put(shown, text)
    return dict(out)


# --- the join ---------------------------------------------------------------


@dataclass
class _Joined:
    """What the join read: the manifest (None when a part cannot be read), the
    stored files, the problems of the folder, and the place of each item."""

    manifest: dict[str, Any] | None
    files: dict[str, str]
    problems: list[dict[str, Any]]
    #: (list key, index in the joined list) -> (file, the JSON path in that file).
    places: dict[tuple[str, int], tuple[str, list[str | int]]] = field(default_factory=dict)
    #: Where the skill came from: ``app.json``, the skill files, or None.
    skill_from: str | None = None


#: STU-ISO-1. The most problems that one join places. A route shows fewer.
MAX_PLACED = 500


class _Texts(dict):  # type: ignore[type-arg]
    """The folder of one join, with the place of each JSON value of a file. The scan of a
    file runs once, at its first problem. So the work does not grow with the number of
    problems times the size of the file (STU-ISO-1)."""

    def __init__(self, folder: Mapping[str, Any]) -> None:
        super().__init__(folder)
        self._read: dict[str, tuple[_Node | None, list[int]]] = {}

    def line(self, file: str, inner: list[str | int]) -> int:
        text = self.get(file)
        if not isinstance(text, str):
            return 1
        if inner and inner[0] in (_SKILL_FRONT, _SKILL_BODY) and text.startswith(_FRONT):
            return _skill_line(text, str(inner[0]))
        if file not in self._read:
            self._read[file] = _places(text), [m.start() for m in re.finditer("\n", text)]
        node, ends = self._read[file]
        return 1 if node is None else bisect_left(ends, _deepest(node, inner)) + 1


def _problem(folder: Mapping[str, Any], file: str | None, inner: list[str | int],
             path: str, message: str, *, line: int | None = None) -> dict[str, Any]:
    if line is None and file is not None:
        texts = folder if isinstance(folder, _Texts) else _Texts(folder)
        line = texts.line(file, inner)
    return {"file": file, "line": line, "path": path, "message": message}


def _json_path(inner: Iterable[str | int]) -> str:
    out = "$"
    for step in inner:
        out += f"[{step}]" if isinstance(step, int) else f".{step}"
    return out


def _load(folder: Mapping[str, Any], path: str, problems: list[dict[str, Any]]
          ) -> dict[str, Any] | None:
    try:
        doc = json.loads(folder[path])
    except json.JSONDecodeError as exc:
        problems.append(_problem(folder, path, [], "$",
                                 f"This file is not valid JSON: {exc.msg}.", line=exc.lineno))
        return None
    except RecursionError:
        problems.append(_problem(folder, path, [], "$",
                                 "This file nests too deep to read. Flatten it.", line=1))
        return None
    except ValueError:
        # A plain ValueError of the parser: an integer past the digit limit of Python.
        problems.append(_problem(folder, path, [], "$",
                                 "This file holds a number that is too long. Shorten it.",
                                 line=1))
        return None
    if not isinstance(doc, dict):
        problems.append(_problem(folder, path, [], "$", "This file holds one JSON object."))
        return None
    return doc


def _read_skill_md(folder: Mapping[str, Any], problems: list[dict[str, Any]]
                   ) -> dict[str, Any] | None:
    """The ``description`` and the ``instructions`` of ``skill/SKILL.md``
    (rule 3), or None with a problem. Each front matter value is a JSON
    string, so the join needs no YAML parser. The ``name`` is ignored."""
    text = folder[SKILL_FILE]
    lines = text.split("\n")

    def bad(line: int, message: str) -> None:
        problems.append(_problem(folder, SKILL_FILE, [], "$", message, line=line))

    if lines[0].rstrip("\r") != _FRONT:
        bad(1, "SKILL.md starts with a line of three dashes, then name and description, "
               "then a line of three dashes.")
        return None
    out: dict[str, Any] = {}
    end = None
    for k in range(1, len(lines)):
        line = lines[k].rstrip("\r")
        if line == _FRONT:
            end = k
            break
        if not line.strip():
            continue
        key, sep, raw = line.partition(":")
        key = key.strip()
        if not sep or key not in ("name", _SKILL_FRONT):
            bad(k + 1, "The front matter holds name and description only. Put each other "
                       "field of the skill in skill/skill.json.")
            continue
        try:
            value = json.loads(raw)
        except (ValueError, RecursionError):
            bad(k + 1, f"The value of {key} is a JSON string, such as \"Track visits\".")
            continue
        if key == _SKILL_FRONT:
            out[_SKILL_FRONT] = value
    if end is None:
        bad(len(lines), "The front matter has no closing line of three dashes.")
        return None
    rest = text[len("\n".join(lines[: end + 1])):]
    if rest:
        out[_SKILL_BODY] = rest[1:]
    return out


def _check_stem(folder: Mapping[str, Any], path: str, kind: str, stem: str, doc: Mapping[str, Any],
                problems: list[dict[str, Any]]) -> None:
    key = _ID_KEY[kind]
    if isinstance(doc.get(key), str) and doc[key] != stem:
        problems.append(_problem(folder, path, [key], f"$.{key}",
                                 f"The {key} must be the file name: {_item_path(kind, '<' + key + '>')}. "
                                 "Rename the file or change the value."))


def _ordered(folder: Mapping[str, Any], kind: str,
             items: list[tuple[Any, Any, tuple[str, list[str | int]]]],
             listed: list[Any] | None, problems: list[dict[str, Any]]
             ) -> list[tuple[Any, tuple[str, list[str | int]]]]:
    """The items of one list in the order of ``order`` (rule 1). *items* are
    ``(name, item, place)`` in path order."""
    if listed is None:
        return [(item, place) for _, item, place in items]
    by_name: dict[str, list[tuple[Any, tuple[str, list[str | int]]]]] = {}
    for name, item, place in items:
        if isinstance(name, str):  # an item with no text name is never listed
            by_name.setdefault(name, []).append((item, place))
    out: list[tuple[Any, tuple[str, list[str | int]]]] = []
    seen: set[str] = set()
    for k, name in enumerate(listed):
        inner: list[str | int] = [ORDER_KEY, kind, k]
        if name in seen:
            problems.append(_problem(folder, APP_FILE, inner, _json_path(inner),
                                     "The order lists this name twice. Remove one."))
            continue
        seen.add(name)
        got = by_name.get(name)
        if not got:
            problems.append(_problem(folder, APP_FILE, inner, _json_path(inner),
                                     f"The order lists {name}, and no file of the folder "
                                     "holds it. Add it, or remove the name from the order."))
            continue
        out.extend(got)
    out.extend((item, place) for name, item, place in items
               if not isinstance(name, str) or name not in seen)
    return out


_Place = tuple[str, list[str | int]]
_Gathered = dict[str, list[tuple[Any, Any, _Place]]]


def _read_files(folder: Mapping[str, Any], problems: list[dict[str, Any]]
                ) -> tuple[dict[str, str], dict[str, dict[str, Any]]]:
    """The stored file map, and the JSON object of each part of the manifest."""
    files: dict[str, str] = {}
    docs: dict[str, dict[str, Any]] = {}
    for path in sorted(folder):
        text = folder[path]
        if not isinstance(text, str):
            problems.append(_problem(folder, path, [], "$", "Each file is text.", line=1))
            continue
        part = _part(path)
        if part is None:
            files[stored_path(path)] = text
        elif part[0] != "skill_md":
            doc = _load(folder, path, problems)
            if doc is not None:
                docs[path] = doc
    if APP_FILE not in folder:
        problems.append(_problem(folder, APP_FILE, [], "$", "The folder has no app.json. Add it, "
                                 "with the id, the name and the purpose of the app.", line=1))
    return files, docs


def _order_names(folder: Mapping[str, Any], kind: str, names: list[Any],
                 problems: list[dict[str, Any]]) -> list[str]:
    """The text names of one list of ``order``. Each other value is a problem
    at its place, and the join leaves it out."""
    for k, name in enumerate(names):
        if not isinstance(name, str):
            inner: list[str | int] = [ORDER_KEY, kind, k]
            problems.append(_problem(folder, APP_FILE, inner, _json_path(inner),
                                     "Each name of the order is text."))
    return [n for n in names if isinstance(n, str)]


def _read_order(folder: Mapping[str, Any], app: dict[str, Any],
                problems: list[dict[str, Any]]) -> dict[str, list[Any]]:
    """Take ``order`` out of *app* (rule 1), and check the keys that app.json
    must not hold."""
    order_raw = app.pop(ORDER_KEY, None)
    order: dict[str, list[Any]] = {}
    if order_raw is not None:
        if (not isinstance(order_raw, dict) or not set(order_raw) <= set(ORDERED)
                or not all(isinstance(v, list) for v in order_raw.values())):
            problems.append(_problem(folder, APP_FILE, [ORDER_KEY], f"$.{ORDER_KEY}",
                                     "The order maps objects, views, actions, pages and "
                                     "workflows to lists of names."))
        else:
            order = {kind: _order_names(folder, kind, names, problems)
                     for kind, names in order_raw.items()}
    for kind, folder_dir in _FILE_KINDS.items():
        if kind in app:
            problems.append(_problem(folder, APP_FILE, [kind], f"$.{kind}",
                                     f"Put each item of {kind} in its own file under "
                                     f"{folder_dir}/, not in app.json."))
    if (SKILL_FILE in folder or SKILL_JSON in folder) and "skill" in app:
        problems.append(_problem(folder, APP_FILE, ["skill"], "$.skill",
                                 "The skill is in skill/ and in app.json. Keep it in skill/ only."))
    return order


def _gather_list(folder: Mapping[str, Any], gathered: _Gathered, path: str, kind: str,
                 items: Any, problems: list[dict[str, Any]]) -> None:
    """Add the views or the actions of one file to *gathered*, in file order."""
    if not isinstance(items, list):
        problems.append(_problem(folder, path, [kind], f"$.{kind}", f"{kind} is a list."))
        return
    gathered[kind].extend((_text_id(it), it, (path, [kind, j])) for j, it in enumerate(items))


def _text_id(item: Any) -> str | None:
    """The ``id`` of a view or an action when it is text. Each other value
    gives None, so the item is never listed, and the validator names the id."""
    found = item.get("id") if isinstance(item, dict) else None
    return found if isinstance(found, str) else None


def _unbound(view: Any, uses: Mapping[str, Any]) -> bool:
    """True for a view that draws records and names nothing that gives their object, so the
    page shows none. It reads what ``viewObjectName`` of ``pageModel.ts`` reads: ``object``,
    ``source.object``, and the ``object:<name>.<op>`` of ``source.action`` or ``submit``.
    *uses* gives the ``uses`` of each action id. An action that is not in it counts as a
    name, because A2 refuses it. A form of a logic action reads no object."""
    if not isinstance(view, Mapping) or view.get("object"):
        return False
    block, source = view.get("block"), view.get("source") or {}
    if not isinstance(block, str) or block not in _RECORD_BLOCKS:
        return False
    if not isinstance(source, Mapping) or source.get("object"):
        return False
    for key, action in (("source", source.get("action")), ("submit", view.get("submit"))):
        if not action:
            continue
        if not isinstance(action, str) or action not in uses:
            return False
        ref = parse_uses(uses[action])
        if ref is None or ref.source == "object":
            return False
        # BRAIN-8b-2: a table of a core list has its records from the CRM or from Projects.
        if key == "source" and block == "table" and uses[action] in STUDIO_LIST_COLUMNS:
            return False
        if ref.source == "logic" and key == "submit" and block == "form":
            return False
    return True


def _no_source(view: Any) -> bool:
    """True for a chart or a stat with no ``source.object`` and no ``source.action``."""
    if not isinstance(view, Mapping) or view.get("block") not in ("chart", "stat"):
        return False
    source = view.get("source") or {}
    return isinstance(source, Mapping) and not (source.get("object") or source.get("action"))


def unbound_views(manifest: Mapping[str, Any]) -> list[ManifestError]:
    """One problem for each view that shows nothing, because it names no object (S3e). A
    save takes such a view, because a member can add the object later. Only
    ``studio_check`` names it."""
    actions, views = manifest.get("actions"), manifest.get("views")
    uses = {a["id"]: a.get("uses") for a in (actions if isinstance(actions, list) else [])
            if isinstance(a, Mapping) and isinstance(a.get("id"), str)}
    out = []
    for i, view in enumerate(views if isinstance(views, list) else []):
        if _unbound(view, uses):
            out.append(ManifestError(
                path=f"$.views[{i}].object",
                message="This view names no object, so it shows no records. Add `object` with"
                        " the name of an object."))
        elif _no_source(view):
            out.append(ManifestError(
                path=f"$.views[{i}].source",
                message="This view has no source, so it shows nothing. Add `source` with"
                        " `action`, an action that uses object:<name>.aggregate."))
    return out


def _of_object(items: Any, name: str) -> Any:
    """The views of ``data/<name>.json``, each record view with its object (S3e). A
    split writes a view to a data file only when it names the object, so the round trip
    stays exact. A view that names an action stays as it is."""
    if not isinstance(items, list):
        return items
    return [{**v, "object": name} if _unbound(v, {}) else v for v in items]


def _gather(folder: Mapping[str, Any], app: dict[str, Any], docs: Mapping[str, dict[str, Any]],
            problems: list[dict[str, Any]]) -> _Gathered:
    """Each item of each list of :data:`ORDERED`, as ``(name, item, place)``,
    in path order. The views and the actions of app.json leave *app*."""
    gathered: _Gathered = {k: [] for k in ORDERED}
    for kind in _OBJECT_LISTS:
        if kind in app:
            _gather_list(folder, gathered, APP_FILE, kind, app.pop(kind), problems)
    for path in sorted(docs):
        part = _part(path)
        if part is None or part[0] not in _FILE_KINDS:
            continue
        kind, stem = part
        doc = dict(docs[path])
        _check_stem(folder, path, kind, stem, doc, problems)
        if kind == "objects":
            for sub in _OBJECT_LISTS:
                if sub in doc:
                    items = doc.pop(sub)
                    if sub == "views":
                        items = _of_object(items, stem)
                    _gather_list(folder, gathered, path, sub, items, problems)
        gathered[kind].append((stem, doc, (path, [])))
    return gathered


def _join_skill(folder: Mapping[str, Any], docs: Mapping[str, dict[str, Any]],
                skill_md: dict[str, Any] | None, problems: list[dict[str, Any]]
                ) -> dict[str, Any] | None:
    """The skill of ``skill/SKILL.md`` and ``skill/skill.json``, or None when
    the folder holds neither (rule 3)."""
    if SKILL_FILE not in folder and SKILL_JSON not in folder:
        return None
    skill = dict(skill_md or {})
    for key, value in docs.get(SKILL_JSON, {}).items():
        if key in skill:
            problems.append(_problem(folder, SKILL_JSON, [key], f"$.{key}",
                                     f"SKILL.md holds {key}. Keep it in one file only."))
        skill[key] = value
    return skill


def _assemble(folder: Mapping[str, Any]) -> _Joined:
    """Read the folder into one manifest and one stored file map, with the
    problems of the folder itself and the place of each item. It runs no
    validator."""
    problems: list[dict[str, Any]] = []
    files, docs = _read_files(folder, problems)
    skill_md = None
    if isinstance(folder.get(SKILL_FILE), str):
        skill_md = _read_skill_md(folder, problems)
    if problems or APP_FILE not in docs:
        return _Joined(None, files, problems)
    manifest = dict(docs[APP_FILE])
    order = _read_order(folder, manifest, problems)
    skill_from = APP_FILE if "skill" in manifest else None
    gathered = _gather(folder, manifest, docs, problems)
    skill = _join_skill(folder, docs, skill_md, problems)
    places: dict[tuple[str, int], _Place] = {}
    for kind in ORDERED:
        listed = order.get(kind)
        items = _ordered(folder, kind, gathered[kind], listed, problems)
        if listed is None and not items:
            continue
        manifest[kind] = [item for item, _ in items]
        places.update(((kind, i), place) for i, (_, place) in enumerate(items))
    if skill is not None:
        manifest["skill"] = skill
        skill_from = SKILL_FILE
    return _Joined(manifest, files, problems, places, skill_from)


def join_folder(folder: Mapping[str, str], *,
                finish: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
                held: Collection[tuple[str, str, str]] | None = None,
                ) -> tuple[dict[str, Any] | None, dict[str, str], list[dict[str, Any]]]:
    """Join the folder *folder* (folder path to text) into one manifest and
    one stored file map. Answers ``(manifest, files, problems)``.

    Each problem is ``{file, line, path, message}``. A JSON syntax error takes
    its line from the parser. A problem of ``validate_manifest`` keeps its
    path, such as ``$.objects[2].fields``, and names the file of that item,
    with the line that a locator finds in the member's own text. A problem
    of the folder itself names the JSON path in its file. The manifest is
    None when a part cannot be read.

    *finish* runs on the joined manifest before the validator, as the
    route of ``PUT /draft`` runs ``complete_record_actions`` before its save.
    *held* is the held targets of A2 (REL-R4a). None takes the targets of
    the joined manifest, so a dotted target passes here, as at the start of
    ``packages_store.update_manifest``, and the store checks each one against
    the stored app. A folder path that no round trip keeps raises
    :class:`FolderRefused`."""
    folder = _Texts(folder)
    joined = _assemble(folder)
    if joined.manifest is None or joined.problems:
        return joined.manifest, joined.files, joined.problems[:MAX_PLACED]
    manifest = joined.manifest if finish is None else finish(joined.manifest)
    errors = validate_manifest(manifest, held=held_targets(manifest) if held is None else held)
    return manifest, joined.files, _placed(folder, joined, errors, manifest)


#: STU-ONE-5. The guide of a coding agent, a code file of the table of §6.5,
#: is ``AGENTS_FILE`` of ``acb_common.studio_paths``.
_TSX_SUFFIX = ".tsx"
#: PUB-2a (``app_store.md`` §4). The named files of the folder that are not
#: code: the listing file of a release. :func:`_named_code` does not hold it,
#: because it runs nothing.
_NAMED_FILES = frozenset({LISTING_FILE})


def other_paths(folder: Mapping[str, Any]) -> list[str]:
    """Each path of *folder* that the table of ``ai_studio.md`` §6.5 does not
    name, in path order (STU-ONE-5). The join reads no such path. It keeps
    the file in the stored draft as it is, and ``studio_check`` names each
    one in ``other_paths``, so the agent sees it. A part of the manifest,
    ``pages/*.tsx``, ``logic/*``, ``AGENTS.md`` and ``listing.json`` are not
    other paths."""
    return sorted(p for p in folder if isinstance(p, str) and _part(p) is None
                  and not _named_code(p) and p not in _NAMED_FILES)


def _named_code(path: str) -> bool:
    return (path == AGENTS_FILE or path.startswith(f"{LOGIC_DIR}/")
            or (path.startswith(f"{PAGES_DIR}/") and path.endswith(_TSX_SUFFIX)))


def place_errors(folder: Mapping[str, str], errors: Iterable[Any],
                 manifest: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    """The refusals *errors* (each with ``path`` and ``message``) of the
    manifest that *folder* joins to, as problems ``{file, line, path,
    message}``. The store refuses after the join (a held target, the id, a
    file path), and the route places those refusals with this call. A
    refusal at ``$.files`` names no file and no line. *manifest* is the
    manifest that the store got, for an item that the join did not read,
    such as a record action that ``finish`` added."""
    folder = _Texts(folder)
    return _placed(folder, _assemble(folder), errors, manifest)


def _steps(path: str) -> list[str | int]:
    out: list[str | int] = []
    pos = 1 if path.startswith("$") else 0
    while pos < len(path):
        m = _PATH_STEP.match(path, pos)
        if m is None:
            break
        out.append(m.group(1) if m.group(1) is not None else int(m.group(2)))
        pos = m.end()
    return out


def _placed(folder: Mapping[str, Any], joined: _Joined, errors: Iterable[Any],
            manifest: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    out = []
    for e in islice(errors, MAX_PLACED):
        path, message = str(getattr(e, "path", "$")), str(getattr(e, "message", ""))
        if path == "$.files" or path.startswith(("$.files.", "$.files[")):
            out.append({"file": None, "line": None, "path": path, "message": message})
            continue
        file, inner = _where(folder, joined, _steps(path), manifest)
        out.append(_problem(folder, file, inner, path, message))
    return out


def _where(folder: Mapping[str, Any], joined: _Joined, steps: list[str | int],
           manifest: Mapping[str, Any] | None) -> tuple[str, list[str | int]]:
    """The file and the JSON path in it of the manifest path *steps*."""
    if not steps:
        return APP_FILE, []
    head = steps[0]
    if head in ORDERED:
        if len(steps) == 1 or not isinstance(steps[1], int):
            return APP_FILE, [ORDER_KEY, head]
        place = joined.places.get((str(head), steps[1]))
        if place is not None:
            return place[0], [*place[1], *steps[2:]]
        return _added_place(folder, str(head), steps[1], manifest)
    if head == "skill" and joined.skill_from == SKILL_FILE:
        key = steps[1] if len(steps) > 1 else None
        if key in (_SKILL_FRONT, _SKILL_BODY) and _skill_md_holds(folder, str(key)):
            return SKILL_FILE, [str(key)]
        if key is not None and SKILL_JSON in folder:
            return SKILL_JSON, steps[1:]
        return SKILL_FILE, []
    return APP_FILE, steps


def _skill_md_holds(folder: Mapping[str, Any], key: str) -> bool:
    text = folder.get(SKILL_FILE)
    return isinstance(text, str) and (key == _SKILL_BODY or f"\n{key}:" in text)


def _added_place(folder: Mapping[str, Any], kind: str, index: int,
                 manifest: Mapping[str, Any] | None) -> tuple[str, list[str | int]]:
    """The place of an item that the join did not read, such as a record action
    that ``finish`` added: the list in the file of its owner (rule 2)."""
    items = manifest.get(kind) if isinstance(manifest, Mapping) else None
    item = items[index] if isinstance(items, list) and 0 <= index < len(items) else None
    if kind in _OBJECT_LISTS:
        objects = manifest.get("objects") if isinstance(manifest, Mapping) else None
        names = {o["name"] for o in (objects if isinstance(objects, list) else [])
                 if isinstance(o, Mapping) and isinstance(o.get("name"), str)}
        owner = _owner(kind, item, names)
        if owner is not None and _item_path("objects", owner) in folder:
            return _item_path("objects", owner), [kind]
        return APP_FILE, [kind]
    return APP_FILE, [ORDER_KEY, kind]


# --- the line locator -------------------------------------------------------


@dataclass(slots=True)
class _Node:
    """One value of a JSON text: its offset, and the values in it by key or by index. The
    offset of a member of an object is that of its key."""

    at: int
    inside: dict[str | int, _Node] | None = None


def _deepest(node: _Node, inner: Iterable[str | int]) -> int:
    """The offset of the JSON path *inner*, or of its deepest part that the text holds."""
    for step in inner:
        found = None if node.inside is None else node.inside.get(step)
        if found is None:
            break
        node = found
    return node.at


def _places(text: str) -> _Node | None:
    """The tree of *text*, or None when it does not read as JSON. The line is then 1."""
    try:
        return _scan(text)
    except (ValueError, IndexError, RecursionError):
        return None


def _skill_line(text: str, key: str) -> int:
    lines = text.split("\n")
    for k in range(1, len(lines)):
        line = lines[k].rstrip("\r")
        if line == _FRONT:
            return k + 2 if key == _SKILL_BODY else 1
        if key == _SKILL_FRONT and line.startswith(f"{key}:"):
            return k + 1
    return 1


def _scan(text: str) -> _Node:
    """The place of each value of the JSON text *text*. The text has passed
    ``json.loads``, so the scan trusts its shape."""
    n = len(text)

    def skip(i: int) -> int:
        while i < n and text[i] in _WS:
            i += 1
        return i

    def value(i: int, at: int | None) -> tuple[_Node, int]:
        i = skip(i)
        node = _Node(i if at is None else at)
        c = text[i]
        if c == "{":
            node.inside = {}
            i = skip(i + 1)
            if text[i] == "}":
                return node, i + 1
            while True:
                key_at = skip(i)
                key, i = scanstring(text, key_at + 1)
                i = skip(i) + 1  # the colon
                node.inside[key], i = value(i, key_at)
                i = skip(i)
                if text[i] == ",":
                    i += 1
                    continue
                return node, i + 1
        if c == "[":
            node.inside = {}
            i = skip(i + 1)
            if text[i] == "]":
                return node, i + 1
            while True:
                node.inside[len(node.inside)], i = value(i, None)
                i = skip(i)
                if text[i] == ",":
                    i += 1
                    continue
                return node, i + 1
        if c == '"':
            return node, scanstring(text, i + 1)[1]
        while i < n and text[i] not in ",]}" + _WS:
            i += 1
        return node, i

    return value(0, None)[0]
