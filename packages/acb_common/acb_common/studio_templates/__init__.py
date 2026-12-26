"""The Studio app templates: plain manifests in a code registry (STU-K1a).

Spec: ``project-docs/specs/ai_studio.md`` section 14, row K1. A template is a
Studio manifest (``studio_manifest.py``) in a ``<id>.json`` file beside this
module. It is NOT a table and NOT a second manifest shape (D205). The gateway
creates, publishes and installs a copy for a member in one step.

A template holds no colour, no size in px and no credential (D12, the manifest
conformance fence). ``tests/unit/test_studio_templates.py`` holds the registry.

MKT-1 grows this folder into the one first-party registry of the App Store
(``app_marketplace.md`` section 5). A template with a listing file in ``store/``
is a listing. ``bundles.py`` reads the store files, and
``tests/unit/test_studio_bundles.py`` holds them.

**A gated listing (WS-OPS OPM-1).** :data:`OPS_TEMPLATE_IDS` names the listings
that the per-org flag ``OPS_APPS_ORGS`` gates. The registry serves every id,
and the routes ``list_app_templates`` and ``create_from_template`` leave out a
gated id for an org off the flag. ``tests/unit/test_ops_listings.py`` holds it.

**A reference app (task 5554, STU-CF-EX).** :data:`CODE_TEMPLATE_IDS` names the
templates that carry code. The manifest stays ``<id>.json``. The folder
``<id with _>/`` beside it holds the draft files of the app, in the stored
shape of a draft: each screen under ``screens/<name>/``, and its tests in
``screens/<name>/tests/``. :func:`get_template_files` reads them. The install
route saves them as the draft files of the new package, then publishes, on the
one publish path. Only an org on ``STUDIO_CODE_FIRST_ORGS`` sees and installs a
reference app. ``acb_playbook.kit_zip.studio_examples`` reads the same files,
so Mira's example library holds no second copy.
``tests/unit/test_studio_templates.py`` holds the files to the draft rules.

**A replaced block template (task 6415, STU-CF-EX-3).** :data:`REPLACED_BY` maps
a block template to the reference app that replaces it. An org on
``STUDIO_CODE_FIRST_ORGS`` sees and installs the reference app only. Each other
org keeps the block template, unchanged. A package that a member made from the
block template stays as it is, and its owner may still publish it.
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

__all__ = [
    "CODE_TEMPLATE_IDS",
    "OPS_TEMPLATE_IDS",
    "REPLACED_BY",
    "TEMPLATE_IDS",
    "TemplateInfo",
    "get_template",
    "get_template_files",
    "list_listings",
    "list_templates",
]

_DIR = Path(__file__).resolve().parent

#: The ids of the templates, in the order of the gallery. A file with no id
#: here is not served. ``test_studio_templates`` holds the files equal to it.
#: The reference apps come first (task 5554). The block templates after them
#: stay until a later slice of task 5554 replaces each one.
TEMPLATE_IDS: tuple[str, ...] = (
    "quote-builder",
    "leave-planner",
    "purchasing",
    "expenses",
    "helpdesk",
    "recruiting",
    "spare-parts",
    "shipments",
    "visits",
    "surveys",
    "field-visits",
    "support-desk",
    "purchase-requests",
    "expense-claims",
    "hiring",
    "spares",
    "shipment-tracker",
    "site-survey",
    "operations",
)

#: The listings of the Operations apps (``operations_apps.md`` §11 and §13,
#: OPM-1). The flag ``OPS_APPS_ORGS`` gates each of them in the routes, and the
#: one reader is ``gateway.routes.studio.flags.ops_apps_allowed``.
OPS_TEMPLATE_IDS: frozenset[str] = frozenset({"operations"})

#: The reference apps (task 5554, STU-CF-EX): the templates whose folder holds
#: draft files. The flag ``STUDIO_CODE_FIRST_ORGS`` gates each of them in the
#: routes, and the one reader is ``acb_common.studio_flags.code_first_on``.
#: ``test_studio_templates`` holds this set equal to the folders on disk.
CODE_TEMPLATE_IDS: frozenset[str] = frozenset({
    "quote-builder", "leave-planner", "purchasing", "expenses", "helpdesk", "recruiting", "spare-parts", "shipments",
    "visits", "surveys",
})

#: The block templates that a reference app replaces (tasks 6415, 6419, 6422, 6445, 6678, 6713, 6730 and 6746): the
#: block id to the reference id. The routes leave the block id out of the gallery and the
#: install for an org on ``STUDIO_CODE_FIRST_ORGS``. Each other org keeps it.
#: ``test_studio_templates`` holds each side in the registry.
REPLACED_BY: dict[str, str] = {
    "purchase-requests": "purchasing", "expense-claims": "expenses", "support-desk": "helpdesk", "hiring": "recruiting",
    "spares": "spare-parts", "shipment-tracker": "shipments", "field-visits": "visits",
    "site-survey": "surveys",
}


class TemplateInfo(dict[str, Any]):
    """The gallery header of one template: ``id``, ``name`` and ``purpose``."""


def _stem(template_id: str) -> str:
    return template_id.replace("-", "_")


def _load(template_id: str) -> dict[str, Any]:
    from acb_common.studio_templates.bundles import read_json  # refuses a duplicate key

    return read_json(_DIR / f"{_stem(template_id)}.json")


def get_template_files(template_id: object) -> dict[str, str] | None:
    """The draft files of the reference app *template_id*: each path of its
    folder, relative and POSIX, to its UTF-8 text, in path order. None for an
    id that is not in :data:`CODE_TEMPLATE_IDS`. A CR LF line end reads as LF,
    so a checkout on Windows gives the same text and the same hash."""
    if not isinstance(template_id, str) or template_id not in CODE_TEMPLATE_IDS:
        return None
    root = _DIR / _stem(template_id)
    out: dict[str, str] = {}
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        out[path.relative_to(root).as_posix()] = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    return out


def get_template(template_id: object) -> dict[str, Any] | None:
    """A fresh copy of the manifest of *template_id*, or None when the registry
    has no such id. Any value that is not a string answers None."""
    if not isinstance(template_id, str) or template_id not in TEMPLATE_IDS:
        return None
    return copy.deepcopy(_load(template_id))


def list_templates() -> list[TemplateInfo]:
    """The gallery headers, in registry order."""
    out: list[TemplateInfo] = []
    for tid in TEMPLATE_IDS:
        doc = _load(tid)
        out.append(TemplateInfo(id=doc["id"], name=doc["name"], purpose=doc["purpose"]))
    return out


# Imported last: ``bundles`` reads ``TEMPLATE_IDS`` and ``get_template`` of this module.
from acb_common.studio_templates.bundles import list_listings  # noqa: E402
