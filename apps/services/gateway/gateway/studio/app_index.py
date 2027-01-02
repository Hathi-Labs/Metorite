"""WS-STU BRAIN-1: the live Studio apps that one member can open.

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-1.md``. ``live_apps`` is the
ONE merge of the two kinds of app: the apps that the member owns, and the
installs that ``resolve.visible_installs`` shows them. Three callers use it:

* the ``studio`` search source (``studio/search.py``, C5a),
* the index block of a chat turn (``orchestrator/_app_index.py``),
* ``GET /studio/packages?scope=seen``.

The manifest is always the one of the live version or of the installed
version, never of the draft. A member of another team can write the name and
the purpose of an app. So :func:`index_row` checks both, and each caller that
shows them to the model puts them in a frame.

Flag: ``STUDIO_APP_INDEX_ORGS`` (``acb_common.studio_flags.app_index_on``).
Fences: ``tests/unit/test_studio_app_index.py`` and
``tests/unit/test_studio_app_index_r8.py``.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from acb_common.studio_manifest import parse_uses

from gateway.studio import packages_store

if TYPE_CHECKING:
    from gateway.package_host.resolve import InstallRow
    from gateway.package_host.viewer import InstalledApp

#: The most characters of a purpose. A longer one ends with an ellipsis.
MAX_PURPOSE = 140
#: Task 7410. The most characters of the name of an app that another member wrote, in the
#: short form of :func:`index_rows`. A longer one ends with an ellipsis.
MAX_OTHER_NAME = 60

#: The verb that ``studio_record_list`` needs. An object with no list action
#: gives a refusal there, so the index does not name it.
_READ_VERBS = frozenset({"list"})
_OBJECT_NAME = re.compile(r"^[a-z][a-z0-9_]{0,47}$")


@dataclass(frozen=True)
class IndexRow:
    """One app of the index. ``purpose`` is empty when it may not show.
    ``objects`` holds only the objects with a declared list action."""

    id: str
    name: str
    version: int
    purpose: str
    objects: tuple[str, ...]
    viewer: bool


async def live_apps(
    db: Any, member: str, *, host: bool, installs: Sequence[InstallRow] | None = None,
) -> tuple[list[Any], list[InstalledApp]]:
    """The live packages that *member* owns, and the installed apps that they
    see and do not own.

    *db* is the tenant session of the caller. *member* is the verified member,
    never request input. With *host* False (``PACKAGE_HOST_ORGS`` is off for
    the org), no install is read. *installs* are the rows of
    ``resolve.visible_installs`` when the caller holds them already, so one
    turn reads them once. A paused package gives no entry, and an install of a
    package of the member gives none, as in the door."""
    from gateway.package_host import resolve, viewer

    owned: list[Any] = []
    seen: set[str] = set()
    for pkg in await packages_store.list_live_packages(db, member):
        seen.add(str(pkg.id))
        if pkg.paused_at is None:
            owned.append(pkg)
    found: list[InstalledApp] = []
    if host:
        rows = installs if installs is not None else await resolve.visible_installs(
            db, viewer=member)
        for row in rows:
            if row.app_id in seen or resolve.owns(row, member):
                continue
            app = viewer.installed([row], row.app_id)
            if app is not None:
                found.append(app)
    return owned, found


def _readable_objects(manifest: Any) -> tuple[str, ...]:
    """The objects of *manifest* that a declared action lists, in the order of
    the manifest. An action that the door would refuse names no object."""
    if not isinstance(manifest, dict):
        return ()
    objects, actions = manifest.get("objects"), manifest.get("actions")
    read: set[str] = set()
    for entry in actions if isinstance(actions, list) else []:
        ref = parse_uses(entry.get("uses")) if isinstance(entry, dict) else None
        if ref is not None and ref.source == "object" and ref.op in _READ_VERBS:
            read.add(str(ref.object))
    names = [o.get("name") for o in (objects if isinstance(objects, list) else [])
             if isinstance(o, dict)]
    return tuple(dict.fromkeys(
        n for n in names if isinstance(n, str) and n in read and _OBJECT_NAME.match(n)))


def clean_purpose(raw: Any) -> str:
    """*raw* as one line of at most :data:`MAX_PURPOSE` characters, or an empty
    text when it holds a control or a hidden character."""
    from acb_skills.hidden_text import find_hidden

    text = " ".join(raw.split()) if isinstance(raw, str) else ""
    if not text or find_hidden(text) or any(
            unicodedata.category(ch) in ("Cc", "Zl", "Zp") for ch in text):
        return ""
    return text if len(text) <= MAX_PURPOSE else text[:MAX_PURPOSE - 1].rstrip() + "…"


def index_row(app: InstalledApp, *, owned: bool) -> IndexRow | None:
    """The row of *app*, or None when its name fails the check of a viewer
    name (``skill_packs.check_viewer_name``).

    The purpose shows for an app of the member, and for an org install of an
    approved version (``resolve.org_install_approved``). Text that no admin
    approved does not show."""
    from acb_skills import skill_packs

    from gateway.package_host import resolve

    try:
        skill_packs.check_viewer_name(app.name)
    except ValueError:
        return None
    if not app.name.strip():
        return None
    shows = owned or resolve.org_install_approved(app.scope_kind, app.review_status)
    return IndexRow(
        id=app.id, name=app.name.strip(), version=app.version,
        purpose=clean_purpose(app.description) if shows else "",
        objects=_readable_objects(app.manifest), viewer=not owned)


async def _shorter_others(
    db: Any, who: str, owned: list[IndexRow], seen: list[IndexRow],
) -> tuple[list[IndexRow], list[IndexRow]]:
    """Task 7410. The rows, with no purpose and a short name for each app of *seen*, and for each
    app of *owned* whose live version *who* did not publish. An unknown publisher counts as
    another member. The id stays whole."""
    by = await packages_store.version_publishers(db, [(r.id, r.version) for r in owned])

    def short(row: IndexRow) -> IndexRow:
        name = row.name if len(row.name) <= MAX_OTHER_NAME else (
            row.name[:MAX_OTHER_NAME - 1].rstrip() + "…")
        return replace(row, name=name, purpose="")

    return ([r if by.get((r.id, r.version)) == who else short(r) for r in owned],
            [short(r) for r in seen])


async def index_rows(
    db: Any, member: str, *, host: bool, installs: Sequence[InstallRow] | None = None,
    short_others: bool = False,
) -> tuple[list[IndexRow], list[IndexRow]]:
    """The rows of the apps of *member*, and of the apps installed for them.
    An archived package gives no row. A *member* that is not an address reads
    nothing and runs no statement.

    With *short_others*, the rows go through :func:`_shorter_others`. Only the index
    block of a chat turn sends it, for an org on ``STUDIO_SHARED_TEXT_ASK_ORGS``."""
    from gateway.package_host import viewer

    who = (member or "").strip().lower()
    if "@" not in who:
        return [], []
    packages, installed = await live_apps(db, who, host=host, installs=installs)
    own = [viewer.version_app(str(p.id), p.live_version, p.manifest)
           for p in packages if p.status != "archived"]
    rows = (
        [r for a in own if a is not None and (r := index_row(a, owned=True)) is not None],
        [r for a in installed if (r := index_row(a, owned=False)) is not None],
    )
    return await _shorter_others(db, who, *rows) if short_others else rows
