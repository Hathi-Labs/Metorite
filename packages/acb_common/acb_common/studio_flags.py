"""The org-list flags that the Studio STORE reads (WS-STU).

The store (``gateway/studio/objects_store.py``) holds no import of the routes
layer, so a flag that it reads lives here. The grammar is the one of the
sibling ``*_ORGS`` flags: a comma list of organization ids, ``*`` for every
org, and empty for none. The reader runs on each call, so a SIGHUP reload
takes effect with no restart (``docs/flag_reload.md``).

``STUDIO_RECORD_SUMS_ORGS`` (BRAIN-2, task 6534) opens the aggregate mode and
the one-record mode of ``studio_record_list``: :func:`record_sums_on`.
``acb_skills.studio_tools`` reads it, and so does the action door of the
gateway (BRAIN-2b). Default OFF, and off means that a call with a new argument
reads nothing.

``STUDIO_CHAT_RENDER_ORGS`` (BRAIN-3, task 6535) lets Mira make the PDF of one
record from the chat, after one approval card: :func:`chat_render_on`. The
action door and ``acb_skills.studio_tools`` read it. Default OFF.

``STUDIO_DRAFT_BLOBS_ORGS`` (STU-CAP-3, task 7361) makes a save of a Studio draft store
each file text one time: :func:`draft_blobs_now`. ``gateway/studio/packages_store.py``
reads it. Default OFF, and off means that a save writes a full copy of the files. It
opens the writer only. The reader takes both forms, whatever the flag says.

``STUDIO_NUM_F8_ORGS`` (C2c) adds the float8 test to a number filter of the
object query. Default OFF.

``STUDIO_CONNECTION_GATE_ORGS`` (I1a) makes the ``connections`` of a manifest
bind: the resolve of the package host and the action door both ask
:func:`connection_gate_on`. Default OFF, and off means that ``connections``
changes nothing. It lives here because ``gateway/package_host`` imports no
routes layer.

``STUDIO_CONNECTION_READS_ORGS`` (CONN-1, task 7421) lets an installed app read a
class A ``mcp:`` action live, with the org account that an admin approved:
:func:`connection_reads_on`. Default OFF, and off means that each ``mcp:``
action of a published app stays ``source_not_open``. CONN-3 (task 7440): with
``API_CONNECTIONS_ORGS`` too, the app also reads one operation of an "Add API"
connection: :func:`api_reads_on`.

``STUDIO_LIVE_PREVIEW_ORGS`` (I11a) lets a preview of the action door read a
class A ``mcp:`` action live: :func:`live_preview_on`. Default OFF, and off
means that each ``mcp:`` action of a preview stays ``source_not_open``.

``STUDIO_CODE_FIRST_ORGS`` (STU-CF-R2, task 5548, dark by STU-LAND, task
5554) makes Mira build code first: :func:`code_first_on`. The tool packs
(``acb_skills.tool_packs``) and the file save (``acb_skills.studio_tools``)
read it, and neither may import the routes layer. Default OFF, and off means
that the ``studio-code`` pack has no surface and follows no pack, and each
file save of a draft shows its card.

``STUDIO_INSTALL_WORDS_ORGS`` (STU-UX-1, task 5592, dark by STU-LAND, task
5554) makes the install card of Mira say the terms in six plain rows, as the
install dialog of ``NEXT_PUBLIC_STUDIO_INSTALL_WORDS`` does:
:func:`install_words_on`. ``acb_skills.studio_tools`` reads it. Default OFF,
and off means that the card lists the raw terms, as before.

``STUDIO_APP_INDEX_ORGS`` (BRAIN-1, task 6533) puts the index of the member's
Studio apps in each chat turn of Mira, and the installed apps in the package
list: :func:`app_index_on`. The orchestrator, the route and
``acb_skills.studio_tools`` read it. Default OFF.

``STUDIO_APP_ROLES_ORGS`` (SHARE-1a, task 6550) gives a member the roles that
the role map of an install names: :func:`app_roles_on`. The package host
(``gateway/package_host/viewer.py``) reads it, and it imports no routes layer.
Default OFF, and off means that a member who does not own an app only reads it.

``STUDIO_APP_EXPORTS_ORGS`` (BRAIN-9a, task 6542) lets a Studio app read what another
Studio app exports: :func:`app_exports_on`. The package host reads it too (BRAIN-9c,
``viewer.core_app``), and it imports no routes layer. Default OFF, and off means that a
member who does not own an app with such a read saves nothing in it.

``STUDIO_FIELD_SENSITIVITY_ORGS`` (SHARE-2a, task 6585) lets a publish give a
field a new ``sensitivity``, or a grant a new ``reveal``:
:func:`field_sensitivity_on`. The object store reads it. A stored level binds
with the flag on or off. Default OFF, and no org gets it before SHARE-2c-1 and
SHARE-2c-2a, 2b and 2c (``docs/flag_reload.md``).

``STUDIO_SEARCH_MEANING_ORGS`` (BRAIN-10a, task 6771) lets a publish opt an object in to the
search by meaning: :func:`search_meaning_on`. The object store reads it. Default OFF, and
off means that a publish with ``objects[].search`` is refused.

``STUDIO_SHARED_TEXT_ASK_ORGS`` (SHARE-1c-5, task 7316) shows a card before a Studio write in a
run that holds text of an app or a skill of another member: :func:`shared_text_ask_on`.
``acb_skills`` reads it. Default OFF, and off means that each tool acts as it did before.
"""

from __future__ import annotations

import functools

from acb_common import get_settings
from acb_common.db import current_tenant


@functools.lru_cache(maxsize=16)
def _parse_orgs(raw: str) -> frozenset[str]:
    """The entries of a comma list, trimmed and in lower case."""
    return frozenset(p.strip().lower() for p in raw.split(",") if p.strip())


def num_f8_allowed(organization_id: str | None) -> bool:
    """True when ``STUDIO_NUM_F8_ORGS`` holds the org, or holds ``*``. Default
    OFF. The one reader of the setting. The org comes from the bound tenant,
    never from request input (R5)."""
    if not organization_id:
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "studio_num_f8_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


def draft_blobs_on(organization_id: str | None) -> bool:
    """True when ``STUDIO_DRAFT_BLOBS_ORGS`` holds the org, or holds ``*`` (STU-CAP-3, task
    7361). Default OFF. The one reader of the setting. The org is the bound tenant, never
    request input (R5). It fails closed: after a fault a save writes a full row."""
    if not organization_id:
        return False
    try:
        listed = _parse_orgs(str(getattr(get_settings(), "studio_draft_blobs_orgs", "") or ""))
    except Exception:  # a full row is always right
        return False
    return "*" in listed or str(organization_id).strip().lower() in listed


def draft_blobs_now() -> bool:
    """:func:`draft_blobs_on` for the tenant bound to this context. The Studio store asks
    this, because it may import no ``db`` module."""
    return draft_blobs_on(current_tenant())


def record_sums_on(organization_id: str | None) -> bool:
    """True when ``STUDIO_RECORD_SUMS_ORGS`` holds the org, or holds ``*``
    (BRAIN-2, task 6534). Default OFF. The one reader of the setting. The
    caller passes the bound tenant of the run, never a value from request
    input (R5). It fails closed."""
    if not organization_id:
        return False
    try:
        listed = _parse_orgs(str(getattr(get_settings(), "studio_record_sums_orgs", "") or ""))
    except Exception:  # no new mode after a fault
        return False
    return "*" in listed or str(organization_id).strip().lower() in listed


def chat_render_on(organization_id: str | None) -> bool:
    """True when ``STUDIO_CHAT_RENDER_ORGS`` holds the org, or holds ``*``
    (BRAIN-3, task 6535). Default OFF. The one reader of the setting. The door
    also needs ``STUDIO_DOCUMENTS_ORGS`` and ``APP_REQUESTS_ORGS``, and it reads
    them itself. The caller passes the org of the session or the bound tenant of
    the run, never a value from request input (R5). It fails closed."""
    if not organization_id:
        return False
    try:
        listed = _parse_orgs(str(getattr(get_settings(), "studio_chat_render_orgs", "") or ""))
    except Exception:  # no render from the chat after a fault
        return False
    return "*" in listed or str(organization_id).strip().lower() in listed


def connection_gate_on(organization_id: str | None) -> bool:
    """True when ``STUDIO_CONNECTION_GATE_ORGS`` holds the org, or holds ``*``
    (WS-STU I1a). Default OFF: no org, and an org off the list, keep the
    behaviour before I1a. The one reader of the setting. The org comes from the session or the bound tenant,
    never from request input (R5)."""
    if not organization_id:
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "studio_connection_gate_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


def connection_reads_on(organization_id: str | None) -> bool:
    """True when ``STUDIO_CONNECTION_READS_ORGS`` holds the org, or holds ``*``
    (WS-STU CONN-1, task 7421). Default OFF: no org, and an org off the list,
    read no ``mcp:`` action of a published app. The one reader of the setting.
    The org comes from the session or the bound tenant, never from request
    input (R5). It fails closed."""
    if not organization_id:
        return False
    try:
        listed = _parse_orgs(
            str(getattr(get_settings(), "studio_connection_reads_orgs", "") or ""))
    except Exception:  # no outside read after a fault
        return False
    return "*" in listed or str(organization_id).strip().lower() in listed


def api_reads_on(organization_id: str | None) -> bool:
    """True when a published app of the org may read from an "Add API" connection
    (WS-STU CONN-3, task 7440). It needs :func:`connection_reads_on` AND
    ``API_CONNECTIONS_ORGS``. The read seam of the API checks neither, so the
    door asks this. An org template needs ``API_DISCOVERY_ORGS`` too, and its
    loader checks that. The org comes from the session (R5). It fails closed."""
    from acb_common.api_connections_flag import api_connections_allowed

    return connection_reads_on(organization_id) and api_connections_allowed(organization_id)


def live_preview_on(organization_id: str | None) -> bool:
    """True when ``STUDIO_LIVE_PREVIEW_ORGS`` holds the org, or holds ``*``
    (WS-STU I11a). Default OFF: no org, and an org off the list, read no
    ``mcp:`` action live. The one reader of the setting. The org comes from
    the session, never from request input (R5)."""
    if not organization_id:
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "studio_live_preview_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


def num_f8_org() -> str | None:
    """The tenant bound to this context, when it is on ``STUDIO_NUM_F8_ORGS``,
    else None. The store asks this, because it may import no ``db`` module."""
    org = current_tenant()
    return str(org).strip().lower() if num_f8_allowed(org) and org else None


def field_sensitivity_on(organization_id: str | None) -> bool:
    """True when ``STUDIO_FIELD_SENSITIVITY_ORGS`` holds the org, or holds ``*``
    (SHARE-2a, task 6585). Default OFF. The one reader of the setting. The org
    is the bound tenant, never request input (R5)."""
    if not organization_id:
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "studio_field_sensitivity_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


def code_first_on(organization_id: str | None) -> bool:
    """True when ``STUDIO_CODE_FIRST_ORGS`` holds the org, or holds ``*``
    (STU-CF-R2, dark by STU-LAND). Default OFF. The one reader of the setting.
    The caller passes the bound tenant of the run, never a value from request
    input (R5). It fails closed: no org, an org off the list and a fault of
    the settings read each give False."""
    if not organization_id:
        return False
    try:
        listed = _parse_orgs(str(getattr(get_settings(), "studio_code_first_orgs", "") or ""))
    except Exception:  # never open code first after a fault
        return False
    return "*" in listed or str(organization_id).strip().lower() in listed


def file_upload_on(organization_id: str | None) -> bool:
    """True when ``STUDIO_FILE_UPLOAD_ORGS`` holds the org, or holds ``*``
    (STU-FILE Q10). Default OFF. The shell fact ``studio_file_upload`` and
    the rules of Mira ask it. Slice 2 (the upload route) registers the setting
    ``studio_file_upload_orgs``. Until then the read finds none, so it is off.
    It also needs :func:`code_first_on`, because only a code-first screen has
    the file parts. The caller passes the bound tenant, never a value from request
    input (R5). It fails closed, as :func:`code_first_on` does."""
    if not code_first_on(organization_id):
        return False
    try:
        listed = _parse_orgs(str(getattr(get_settings(), "studio_file_upload_orgs", "") or ""))
    except Exception:  # never open the file parts after a fault
        return False
    return "*" in listed or str(organization_id).strip().lower() in listed


def install_words_on(organization_id: str | None) -> bool:
    """True when ``STUDIO_INSTALL_WORDS_ORGS`` holds the org, or holds ``*``
    (STU-UX-1, dark by STU-LAND). Default OFF. The one reader of the setting.
    The caller passes the bound tenant of the run, never a value from request
    input (R5). It fails closed: no org, an org off the list and a fault of
    the settings read each give False."""
    if not organization_id:
        return False
    try:
        listed = _parse_orgs(str(getattr(get_settings(), "studio_install_words_orgs", "") or ""))
    except Exception:  # never change the card after a fault
        return False
    return "*" in listed or str(organization_id).strip().lower() in listed


def app_index_on(organization_id: str | None) -> bool:
    """True when ``STUDIO_APP_INDEX_ORGS`` holds the org, or holds ``*``
    (BRAIN-1, task 6533). Default OFF. The one reader of the setting. The
    caller passes the bound tenant or the org of the session, never a value
    from request input (R5). It fails closed."""
    if not organization_id:
        return False
    try:
        listed = _parse_orgs(str(getattr(get_settings(), "studio_app_index_orgs", "") or ""))
    except Exception:  # no index after a fault
        return False
    return "*" in listed or str(organization_id).strip().lower() in listed


def app_roles_on(organization_id: str | None) -> bool:
    """True when ``STUDIO_APP_ROLES_ORGS`` holds the org, or holds ``*``
    (SHARE-1a, task 6550). Default OFF: no org, and an org off the list, give
    no member a role, so a member who does not own an app only reads it. The
    one reader of the setting. The org comes from the session, never from
    request input (R5)."""
    if not organization_id:
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "studio_app_roles_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


def shared_text_ask_on(organization_id: str | None) -> bool:
    """True when ``STUDIO_SHARED_TEXT_ASK_ORGS`` holds the org, or holds ``*``
    (SHARE-1c-5, task 7316). Default OFF. The one reader of the setting. The
    caller passes the bound tenant of the run, never a value from request
    input (R5). No org, an org off the list and a fault of the settings read
    each give False, so a tool acts as it did before."""
    if not organization_id:
        return False
    try:
        listed = _parse_orgs(str(getattr(get_settings(), "studio_shared_text_ask_orgs", "") or ""))
    except Exception:  # the behaviour of before after a fault
        return False
    return "*" in listed or str(organization_id).strip().lower() in listed


def app_exports_on(organization_id: object) -> bool:
    """True when ``STUDIO_APP_EXPORTS_ORGS`` holds the org, or holds ``*`` (BRAIN-9a).
    Default OFF. The one reader of the setting: ``routes/studio/flags.app_exports_allowed``
    calls it. The org comes from the session or the bound tenant, never from request
    input (R5)."""
    org = str(organization_id or "").strip().lower()
    listed = _parse_orgs(str(getattr(get_settings(), "studio_app_exports_orgs", "") or ""))
    return bool(org) and ("*" in listed or org in listed)


def search_meaning_on(organization_id: object) -> bool:
    """True when ``STUDIO_SEARCH_MEANING_ORGS`` holds the org, or holds ``*`` (BRAIN-10a, task
    6771), and so do the three flags that it needs: ``STUDIO_ORGS``, ``STUDIO_SEARCH_ORGS`` and
    ``STUDIO_FIELD_SENSITIVITY_ORGS``. With no sensitivity, an author cannot keep a field from
    the vendor. Default OFF. The one reader of the setting. The org is the bound tenant or the
    org of the session, never request input (R5)."""
    org = str(organization_id or "").strip().lower()
    settings = get_settings()
    return bool(org) and all(
        {"*", org} & _parse_orgs(str(getattr(settings, name, "") or ""))
        for name in ("studio_search_meaning_orgs", "studio_orgs", "studio_search_orgs",
                     "studio_field_sensitivity_orgs"))


def sensitive_words_on(organization_id: str | None) -> bool:
    """True when Mira may teach the level of a field (SHARE-2c-2c, task 6729). It needs both
    :func:`field_sensitivity_on` and :func:`app_roles_on`. With no roles, no grant gives a value to a person,
    so only the owner reads a closed one, and "HR can read the salary" is false. The org is the bound
    tenant, never request input (R5)."""
    return field_sensitivity_on(organization_id) and app_roles_on(organization_id)
