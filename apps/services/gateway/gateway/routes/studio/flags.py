"""The switches of AI Studio (STU-B1 and STU-B2b-2b).

``STUDIO_ORGS`` is a comma list of organization ids. ``*`` opens every org.
Empty opens none. The default is OFF. The reader runs on each call, so a
reload of the settings (SIGHUP) takes effect with no restart.

``STUDIO_DOOR_OPS_ORGS`` (B2b-2b) has the same grammar and the same default.
It opens the door op of the action door: a class A ``<app>.<op>`` action of a
package runs the op of that app as the caller. :func:`door_ops_allowed` is
its one reader. A flip in production is the gate ``enforcement-flip``.

``STUDIO_SEARCH_ORGS`` (C5a) has the same grammar and the same default. It
opens the ``studio`` source of company search. :func:`search_allowed` is its
one reader.

``STUDIO_SEARCH_DEFAULT_ORGS`` (BRAIN-6) has the same grammar and the same
default. With it, that source also reads an app whose manifest has no
``shell.search`` key. :func:`search_default_allowed` is its one reader, and it
also needs ``STUDIO_SEARCH_ORGS`` and ``STUDIO_FIELD_SENSITIVITY_ORGS``.

``STUDIO_SEARCH_MEANING_ORGS`` (BRAIN-10a) has the same grammar and the same
default. It lets a publish opt an object in to the search by meaning.
:func:`search_meaning_allowed` asks its one reader.

``STUDIO_LOGIC_ORGS`` (B4a) has the same grammar and the same default. It
opens the logic module of the action door: a ``logic:<name>`` action runs a
first-party module. :func:`logic_allowed` is its one reader.

``STUDIO_DOCUMENTS_ORGS`` (D13c) has the same grammar and the same default.
It opens the render of the action door: an ``object:<name>.render`` action
makes a PDF of one record and puts it in a ``file`` field of that record.
With the org off the list, the catalog lists no render row.
:func:`documents_allowed` is its one reader. A flip in production is the
gate ``enforcement-flip``.

``STUDIO_RUN_AS_CONSENT_ORGS`` (STU-B6c-3b) has the same grammar and the
same default. It opens the list of the installs that name the session member
in ``run_as``, and the run-as rows of the Studio needs source.
:func:`run_as_consent_allowed` is its one reader. A flip in production is the
gate ``enforcement-flip``.

``STUDIO_CHAT_TOOLS_ORGS`` (TOF-1a) has the same grammar and the same
default. It opens the catalog source ``tool``: one ``tool:<name>`` row for
each chat tool of the CRM, Email, Projects and Calendar packs.
:func:`chat_tools_allowed` is its one reader. TOF-1b: it also gates the
skill load. ``orchestrator._tool_injection._chat_tools_open`` asks it once a
turn, and for an org that it leaves out, each skill with a ``tool:`` action
fails to load with ``chat_tools_off``.

``STUDIO_APP_SKILLS_ORGS`` (F10b-1) has the same grammar and the same
default. It opens the skill of a live Studio app in the chat of the member who
owns the app. :func:`app_skills_allowed` is its one reader.
``orchestrator._tool_injection._app_skills_open`` asks it once a turn, and
for an org that it leaves out, no turn reads an app skill.

``STUDIO_APP_SKILL_VIEWER_ORGS`` (F10b-3) has the same grammar and the same
default. It opens the skill of an approved org install in the chat of a member
who does not own the app, with reads only. :func:`app_skill_viewer_allowed` is
its one reader. ``orchestrator._tool_injection._app_skill_viewer_open`` asks
it once a turn, beside ``STUDIO_APP_SKILLS_ORGS`` and ``PACKAGE_HOST_ORGS``.

``STUDIO_SKILL_OFFER_ORGS`` (TOF-1d) has the same grammar and the same
default. It opens the card "Save this as a skill?" in the chat. The shell read
serves it to the client. :func:`skill_offer_allowed` is its one reader.

``STUDIO_SKILL_TESTS_ORGS`` (TOF-3b F4b) has the same grammar and the same
default. It opens the route that runs the tests of a skill. Each test is a
real model turn, so a flip spends credits and stays with the owner.
:func:`skill_tests_allowed` is its one reader.

``STUDIO_SKILL_REPAIR_ORGS`` (TOF-3a F12b) has the same grammar and the same
default. It opens the record of skill runs: the live writer of the chat run
and the test writer of the test run route. A writer also needs
``STUDIO_ORGS``. :func:`skill_repair_allowed` is its one reader. A flip is
OWNER-ONLY, because the repair of F12c spends credits. F12c: it also opens
the history read, the repair route and the approve route, and the two chat
tools of the pack ``studio-repair``. With it empty, each route answers 404.
The flag alone does not offer the tools: the owner pack list must name the pack too.

``STUDIO_CODE_APPROVAL_ORGS`` (CE-4a) has the same grammar and the same
default. It opens the request and the approve of a version whose files are
all module files. The approve then needs the ``files_sha256`` of the review
read. :func:`code_approval_allowed` is its one reader. The route passes the
answer to the store, and the store reads no flag. A flip in production is
the gate ``enforcement-flip``.

``STUDIO_CODE_SCREENS_ORGS`` (L1b) has the same grammar and the same
default. It opens the viewer read of the screen files of an approved
installed version, and the screen half of the approve: a version of screen
and module files then approves with ``STUDIO_CODE_APPROVAL_ORGS`` too.
:func:`code_screens_allowed` is its one reader. A flip in production is the
gate ``enforcement-flip``.

``STUDIO_SELF_INSTALL_ORGS`` (STU-CF-1a) has the same grammar and the same
default. It lets the owner of a package, with ``studio:publish``, approve
their own version in the org install, with the version and the
``files_sha256`` of the consent read. :func:`self_install_allowed` is its one
reader. The route passes the answer to the store as a choice, and the store
reads no flag. A code version still needs the two code flags. A flip in
production is the gate ``enforcement-flip``.

``STUDIO_MODULE_ACTIONS_ORGS`` (CE-4b) has the same grammar and the same
default. It opens ``GET /studio/actions?modules=true``: one row for each
module of an approved version that reaches the member. With the org off the
list, that answer is empty. No row runs. :func:`module_actions_allowed` is its
one reader. A flip in production is the gate ``enforcement-flip``.

``STUDIO_CORE_NAMES_ORGS`` (REL-R4a) has the same grammar and the same
default. It opens the CRM names of a relation in the action door: a relation
to ``crm.lead``, ``crm.contact``, ``crm.company`` or ``crm.deal`` gets the
title that the open reader of the CRM gives the caller.
:func:`core_names_allowed` is its one reader, and it also needs
``STUDIO_ORGS``.

``OPS_APPS_ORGS`` (WS-OPS OPM-1) has the same grammar and the same default.
It opens the listings of the Operations apps (``studio_templates.OPS_TEMPLATE_IDS``)
in the template list and the one-step install. An org off it does not see
them, and an install of one answers 422 ``unknown_template``. OPM-1c repair
round 1: the listings also need ``STUDIO_LOGIC_ORGS``, so a flip turns on both.
:func:`ops_apps_allowed` is its one reader.

OPM-1c: a logic module may name ``OPS_APPS_ORGS`` as its ``flag``. Then the
door and the catalog open the module only for an org on it, through
:func:`module_flag_allowed`.

``STUDIO_TIMER_BELL_ORGS`` (E9c-1) has the same grammar and the same default.
It opens the needs source ``studio_timers``: the shell bell names a record
whose timer ends soon to the member in the person field of the timer.
:func:`timer_bell_allowed` is its one reader, and it also needs
``STUDIO_ORGS``. A flip in production is the gate ``enforcement-flip``.

``STUDIO_PRESS_ORGS`` (E3-2a, ``ai_studio_rows/E3.md``) has the same grammar
and the same default. It opens the view check and the form event of the action
door: a form submit with a ``v2`` direct proof is checked against its view, and
a submit that commits emits ``studio.form.submitted``. With the org off the
list, the door ignores the view id, and the call stays a direct call as before.
:func:`press_allowed` is its one reader, and it also needs ``STUDIO_ORGS``. A
run of a workflow also needs ``WORKFLOW_UNATTENDED_ORGS``. A flip in
production is the gate ``enforcement-flip``.

``STUDIO_FOLDER_ORGS`` (ONE-3, ``ai_studio.md`` §6.5) has the same grammar and
the same default. It opens ``GET`` and ``PUT /studio/packages/{id}/tree``: the
draft as a folder, split and joined by ``acb_common.studio_folder``. With the
org off the list, both routes answer 404 and open no session.
:func:`folder_allowed` calls its one reader, ``agent_oauth.studio_folder_allowed``
(STU-ONE-5), and it also needs ``STUDIO_ORGS``. The reader also hides the three
Studio folder tools of the MCP edge. A flip in production is the gate
``enforcement-flip``.

``STUDIO_MCP_PUBLISH_ORGS`` (STU-MCP S1, task 6505, ``ai_studio.md`` §6.9) has
the same grammar and the same default. It lets an outside agent publish the
Studio app of its member, with ``studio_publish`` of the MCP edge. With the org
off the list, the edge hides the tool, and ``POST
/studio/packages/{id}/versions`` answers 404 to an outside agent. A person is
never behind this flag. :func:`mcp_publish_allowed` calls its one reader, and
it also needs ``STUDIO_FOLDER_ORGS``. A flip in production is the gate
``enforcement-flip``, and only the owner gives it.

``STUDIO_REVISIONS_ORGS`` (G17 routes, task 5293, ``ai_studio_rows/G17.md``)
has the same grammar and the same default. It opens the three routes of the
save history of a draft: the list, the read of one revision and the revert.
With the org off the list, each of the three answers 404.
:func:`revisions_allowed` is its one reader, and it also needs
``STUDIO_ORGS``. A flip in production is the gate ``enforcement-flip``.

``STUDIO_CODE_OPEN_ORGS`` (task 5540, D258, ``ai_studio_rows/J7.md``) has the
same grammar and the same default. For each listed org, each member who holds
``feature:studio`` may write code, until an admin restricts code to named
people. With the org off the list, the code right is as before: the list
decides, and an empty list is nobody. :func:`code_open_allowed` is its one
reader, and it also needs ``STUDIO_ORGS``. A flip in production is the gate
``enforcement-flip``.

``STUDIO_FILE_UPLOAD_ORGS`` (STU-FILE, ``ai_studio_rows/STU-FILE.md``) has the
same grammar and the same default. It opens the upload route of a ``file``
field, ``POST /studio/packages/{id}/objects/{name}/files``. With the org off
the list, the route answers 404 with no session and no body read.
:func:`file_upload_allowed` is its one reader, and it also needs
``STUDIO_ORGS``. A flip in production is the gate ``enforcement-flip``, after
MT-1g-2 (the bucket) and the sweep of removed files.

``STUDIO_ART_ORGS`` (STU-ART, task 6523) has the same grammar and the same
default. It opens the graphics of a Studio app: the asset routes and the pack
``studio-art``. Each make buys one picture, so a flip is OWNER-ONLY.
:func:`art_allowed` is its one reader, and it also needs ``STUDIO_ORGS``.

``STUDIO_LOGO_ORGS`` (STU-LOGO, task 5588, dark by STU-LAND, task 5554) has the
same grammar and the same default. It opens the logo routes of a Studio app:
the read, the make and the upload. Each make buys one picture. With the org off
the list, each route answers 404, and the run drops the ``studio-logo`` pack
and its tool. :func:`logo_allowed` is its one reader, and it also needs
``STUDIO_ORGS``. A flip in production is the gate ``enforcement-flip``.

``STUDIO_SCREEN_CLICK_WRITES_ORGS`` (STU-L1e, task 6191, ``ai_studio_rows/L1.md``)
has the same grammar and the same default. For each listed org, a real click
on Save in a custom screen stores a create or an update at once, with no card.
A delete still asks. With the org off the list, each screen write draws the
card of L1c, and the action door refuses a call with the ``click`` key.
:func:`screen_click_writes_allowed` is its one reader, and it also needs
``STUDIO_ORGS``. The shell read gives it to the parent as the fact
``studio_screen_click_writes``. A flip in production is the gate
``enforcement-flip``.

``STUDIO_SKILL_TESTS_CAP_CREDITS`` (TOF-3b F4b) is the credit cap of one test
run. It has no default value. :func:`skill_tests_cap` is its one reader, and
it answers None for an unset or a bad value. The runner then refuses with
``cap_unset``.
"""

from __future__ import annotations

import functools
from decimal import Decimal, InvalidOperation

from acb_auth import agent_oauth
from acb_common import get_settings
from acb_common.studio_flags import app_exports_on, field_sensitivity_on, search_meaning_on


@functools.lru_cache(maxsize=16)
def _parse_orgs(raw: str) -> frozenset[str]:
    """The entries of a comma list, trimmed and in lower case."""
    return frozenset(p.strip().lower() for p in raw.split(",") if p.strip())


def studio_orgs() -> frozenset[str]:
    """The organization ids in ``STUDIO_ORGS``. ``*`` stays in the set, and
    :func:`studio_allowed` reads it as every org."""
    return _parse_orgs(str(getattr(get_settings(), "studio_orgs", "") or ""))


def studio_allowed(organization_id: str | None) -> bool:
    """True when ``STUDIO_ORGS`` holds the org, or holds ``*``. Default OFF.
    The org comes from the session, never from request input (R5)."""
    if not organization_id:
        return False
    listed = studio_orgs()
    return "*" in listed or str(organization_id).strip().lower() in listed


def door_ops_allowed(organization_id: str | None) -> bool:
    """True when ``STUDIO_DOOR_OPS_ORGS`` holds the org, or holds ``*``
    (B2b-2b). Default OFF. The one reader of the setting. The org comes from
    the session, never from request input (R5)."""
    if not organization_id:
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "studio_door_ops_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


def core_reads_allowed(organization_id: str | None) -> bool:
    """True when ``STUDIO_CORE_READS_ORGS`` holds the org, or holds ``*``
    (BRAIN-8a). Default OFF. The one reader of the setting. The org comes from
    the session, never from request input (R5)."""
    if not organization_id:
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "studio_core_reads_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


def core_writes_allowed(organization_id: str | None) -> bool:
    """True when ``STUDIO_CORE_WRITES_ORGS`` holds the org, or holds ``*``
    (BRAIN-8c), and the three flags that a write needs hold it too: the core
    reads, the door ops and the approval cards. Default OFF. The one reader of
    the setting. The org comes from the session, never from request input
    (R5)."""
    from gateway.app_requests import requests_allowed

    if not organization_id or not (core_reads_allowed(organization_id)
                                   and door_ops_allowed(organization_id)
                                   and requests_allowed(organization_id)):
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "studio_core_writes_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


def app_exports_allowed(organization_id: str | None) -> bool:
    """True when ``STUDIO_APP_EXPORTS_ORGS`` holds the org, or holds ``*``
    (BRAIN-9a). Default OFF. ``acb_common.studio_flags.app_exports_on`` is the one
    reader of the setting. The org comes from the session, never from request input
    (R5)."""
    return app_exports_on(organization_id)


def logic_allowed(organization_id: str | None) -> bool:
    """True when ``STUDIO_LOGIC_ORGS`` holds the org, or holds ``*`` (B4a).
    Default OFF. The one reader of the setting. The org comes from the
    session, never from request input (R5)."""
    if not organization_id:
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "studio_logic_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


def documents_allowed(organization_id: str | None) -> bool:
    """True when ``STUDIO_DOCUMENTS_ORGS`` holds the org, or holds ``*``
    (D13c). Default OFF. The one reader of the setting. The org comes from the
    session, never from request input (R5)."""
    if not organization_id:
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "studio_documents_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


def file_upload_allowed(organization_id: str | None) -> bool:
    """True when ``STUDIO_FILE_UPLOAD_ORGS`` holds the org, or holds ``*``, and
    ``STUDIO_ORGS`` holds it too (STU-FILE). Default OFF. The one reader of
    the setting. The org comes from the session, never from request input
    (R5)."""
    if not organization_id or not studio_allowed(organization_id):
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "studio_file_upload_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


def run_as_consent_allowed(organization_id: str | None) -> bool:
    """True when ``STUDIO_RUN_AS_CONSENT_ORGS`` holds the org, or holds ``*``
    (STU-B6c-3b). Default OFF. The one reader of the setting. It opens the
    read ``GET /studio/run-as/consent`` and the run-as rows of the Studio
    needs source. The org comes from the session, never from request input
    (R5)."""
    if not organization_id:
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "studio_run_as_consent_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


def ops_apps_allowed(organization_id: str | None) -> bool:
    """True when ``OPS_APPS_ORGS`` holds the org, or holds ``*`` (WS-OPS
    OPM-1). Default OFF. The one reader of the setting. The org comes from the
    session, never from request input (R5)."""
    if not organization_id:
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "ops_apps_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


#: OPM-1c. The org settings that a logic module may name as its ``flag``, each
#: with its one reader. A name outside this table opens no org.
_MODULE_FLAGS = {"OPS_APPS_ORGS": ops_apps_allowed}


def module_flag_allowed(flag: str | None, organization_id: str | None) -> bool:
    """True when the logic module flag *flag* opens the org (OPM-1c). A module
    with no flag (None) is open. A name that :data:`_MODULE_FLAGS` does not hold
    opens no org, so a typo fails closed. The org comes from the session,
    never from request input (R5)."""
    if flag is None:
        return True
    reader = _MODULE_FLAGS.get(flag)
    return reader is not None and reader(organization_id)


def chat_tools_allowed(organization_id: str | None) -> bool:
    """True when ``STUDIO_CHAT_TOOLS_ORGS`` holds the org, or holds ``*``
    (TOF-1a). Default OFF. The one reader of the setting. The org comes from
    the session, never from request input (R5)."""
    if not organization_id:
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "studio_chat_tools_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


def app_skills_allowed(organization_id: str | None) -> bool:
    """True when ``STUDIO_APP_SKILLS_ORGS`` holds the org, or holds ``*``
    (F10b-1). Default OFF. The one reader of the setting. The org comes from
    the bound tenant of the run, never from request input (R5)."""
    if not organization_id:
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "studio_app_skills_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


def app_skill_viewer_allowed(organization_id: str | None) -> bool:
    """True when ``STUDIO_APP_SKILL_VIEWER_ORGS`` holds the org, or holds ``*``
    (F10b-3). Default OFF. The one reader of the setting. The org comes from
    the bound tenant of the run, never from request input (R5)."""
    if not organization_id:
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "studio_app_skill_viewer_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


def skill_offer_allowed(organization_id: str | None) -> bool:
    """True when ``STUDIO_SKILL_OFFER_ORGS`` holds the org, or holds ``*``
    (TOF-1d). Default OFF. The one reader of the setting. ``GET /auth/me/shell``
    serves it as ``skill_offer``. The org comes from the session, never from
    request input (R5)."""
    if not organization_id:
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "studio_skill_offer_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


def timer_bell_allowed(organization_id: str | None) -> bool:
    """True when ``STUDIO_TIMER_BELL_ORGS`` holds the org, or holds ``*``, and
    ``STUDIO_ORGS`` holds it too (E9c-1). Default OFF. The one reader of the
    setting. The org comes from the session, never from request input (R5)."""
    if not organization_id or not studio_allowed(organization_id):
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "studio_timer_bell_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


def press_allowed(organization_id: str | None) -> bool:
    """True when ``STUDIO_PRESS_ORGS`` holds the org, or holds ``*``, and
    ``STUDIO_ORGS`` holds it too (E3-2a). Default OFF. The one reader of the
    setting. The org comes from the session, never from request input (R5)."""
    if not organization_id or not studio_allowed(organization_id):
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "studio_press_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


def folder_allowed(organization_id: str | None) -> bool:
    """True when ``STUDIO_FOLDER_ORGS`` holds the org, or holds ``*``, and
    ``STUDIO_ORGS`` holds it too (ONE-3). Default OFF. STU-ONE-5 (§6.5 rule
    6): it calls ``agent_oauth.studio_folder_allowed``, the one reader of the
    setting, so the MCP edge and the four folder routes read one rule. The
    org comes from the session, never from request input (R5)."""
    return agent_oauth.studio_folder_allowed(organization_id)


def mcp_publish_allowed(organization_id: str | None) -> bool:
    """True when an outside agent may publish a Studio app of its member, and
    overwrite its draft (STU-MCP S1 and S2, ``ai_studio.md`` §6.9). Default OFF. It calls
    ``agent_oauth.studio_publish_allowed``, the one reader of
    ``STUDIO_MCP_PUBLISH_ORGS``, which also needs :func:`folder_allowed`. The
    org comes from the session, never from request input (R5)."""
    return agent_oauth.studio_publish_allowed(organization_id)


def data_handover_allowed(organization_id: str | None) -> bool:
    """True when the owner of a Studio app may back up its data and read the
    backup (STU-MCP S3a, ``ai_studio.md`` §6.9). Default OFF, for a person and
    for an agent. It calls ``agent_oauth.studio_handover_allowed``, the one
    reader of ``STUDIO_DATA_HANDOVER_ORGS``, which also needs
    :func:`mcp_publish_allowed`. The org comes from the session (R5)."""
    return agent_oauth.studio_handover_allowed(organization_id)


def data_migrate_allowed(organization_id: str | None) -> bool:
    """True when the owner of a Studio app may stage records and migrate the data
    of the app (STU-MCP S3b, ``ai_studio.md`` §6.9). Default OFF, for a person and
    for an agent. It calls ``agent_oauth.studio_migrate_allowed``, the one reader
    of ``STUDIO_DATA_MIGRATE_ORGS``, which also needs :func:`data_handover_allowed`.
    The org comes from the session (R5)."""
    return agent_oauth.studio_migrate_allowed(organization_id)


def revisions_allowed(organization_id: str | None) -> bool:
    """True when ``STUDIO_REVISIONS_ORGS`` holds the org, or holds ``*``, and
    ``STUDIO_ORGS`` holds it too (G17 routes, task 5293). Default OFF. The one
    reader of the setting. The org comes from the session, never from request
    input (R5)."""
    if not organization_id or not studio_allowed(organization_id):
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "studio_revisions_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


def code_open_allowed(organization_id: str | None) -> bool:
    """True when ``STUDIO_CODE_OPEN_ORGS`` holds the org, or holds ``*``, and
    ``STUDIO_ORGS`` holds it too (task 5540, D258). Default OFF. The one
    reader of the setting. The org comes from the session, never from request
    input (R5)."""
    if not organization_id or not studio_allowed(organization_id):
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "studio_code_open_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


def screen_click_writes_allowed(organization_id: str | None) -> bool:
    """True when ``STUDIO_SCREEN_CLICK_WRITES_ORGS`` holds the org, or holds
    ``*``, and ``STUDIO_ORGS`` holds it too (STU-L1e, task 6191). Default OFF.
    The one reader of the setting: the shell fact
    ``studio_screen_click_writes`` and the ``click`` key of the action door
    both ask it. The org comes from the session, never from request input
    (R5)."""
    if not organization_id or not studio_allowed(organization_id):
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "studio_screen_click_writes_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


def logo_allowed(organization_id: str | None) -> bool:
    """True when ``STUDIO_LOGO_ORGS`` holds the org, or holds ``*``, and
    ``STUDIO_ORGS`` holds it too (STU-LOGO, dark by STU-LAND). Default OFF. The
    one reader of the setting. The org comes from the session or the bound
    tenant, never from request input (R5)."""
    if not organization_id or not studio_allowed(organization_id):
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "studio_logo_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


def art_allowed(organization_id: str | None) -> bool:
    """True when ``STUDIO_ART_ORGS`` holds the org, or holds ``*``, and
    ``STUDIO_ORGS`` holds it too (STU-ART, task 6523). Default OFF. The one
    reader of the setting. The org comes from the session or the bound tenant,
    never from request input (R5)."""
    if not organization_id or not studio_allowed(organization_id):
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "studio_art_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


def skill_tests_allowed(organization_id: str | None) -> bool:
    """True when ``STUDIO_SKILL_TESTS_ORGS`` holds the org, or holds ``*``
    (TOF-3b F4b). Default OFF. The one reader of the setting. The org comes
    from the session, never from request input (R5)."""
    if not organization_id:
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "studio_skill_tests_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


def skill_repair_allowed(organization_id: str | None) -> bool:
    """True when ``STUDIO_SKILL_REPAIR_ORGS`` holds the org, or holds ``*``
    (TOF-3a F12b). Default OFF. The one reader of the setting. A writer of
    the skill runs asks :func:`studio_allowed` too. The org comes from
    the session or the bound tenant, never from request input (R5)."""
    if not organization_id:
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "studio_skill_repair_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


#: The highest credit cap that the reader takes. A larger value, such as
#: ``1E+30``, reads as unset, so the run ceiling text never overflows.
MAX_SKILL_TESTS_CAP = Decimal(1_000_000)


def skill_tests_cap() -> Decimal | None:
    """The credit cap of one run of a skill's tests (TOF-3b F4b), or None.

    The one reader of ``STUDIO_SKILL_TESTS_CAP_CREDITS``. The setting has no
    default value. Empty, text that is no number, ``NaN``, ``Infinity``, a
    value of 0 or less, and a value above :data:`MAX_SKILL_TESTS_CAP` all
    answer None, so the runner refuses the run."""
    raw = str(getattr(get_settings(), "studio_skill_tests_cap_credits", "") or "").strip()
    if not raw:
        return None
    try:
        value = Decimal(raw)
    except (InvalidOperation, ValueError):
        return None
    if not value.is_finite() or value <= 0 or value > MAX_SKILL_TESTS_CAP:
        return None
    return value


def code_approval_allowed(organization_id: str | None) -> bool:
    """True when ``STUDIO_CODE_APPROVAL_ORGS`` holds the org, or holds ``*``
    (CE-4a). Default OFF. The one reader of the setting. With it on, a holder
    of ``studio:publish`` approves a version of modules with its files hash.
    The org comes from the session, never from request input (R5)."""
    if not organization_id:
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "studio_code_approval_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


def code_screens_allowed(organization_id: str | None) -> bool:
    """True when ``STUDIO_CODE_SCREENS_ORGS`` holds the org, or holds ``*``
    (L1b). Default OFF. The one reader of the setting. With it on, a viewer
    reads the screen files of an approved installed version, and, with
    :func:`code_approval_allowed` too, a version of screen and module files
    may be approved. The org comes from the session, never from request
    input (R5)."""
    if not organization_id:
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "studio_code_screens_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


def self_install_allowed(organization_id: str | None) -> bool:
    """True when ``STUDIO_SELF_INSTALL_ORGS`` holds the org, or holds ``*``
    (STU-CF-1a). Default OFF. The one reader of the setting. With it on, the
    owner of a package with ``studio:publish`` approves their own version in
    the org install (``packages_store.self_approve_for_org``). The org comes
    from the session, never from request input (R5)."""
    if not organization_id:
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "studio_self_install_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


def module_actions_allowed(organization_id: str | None) -> bool:
    """True when ``STUDIO_MODULE_ACTIONS_ORGS`` holds the org, or holds ``*``
    (CE-4b). Default OFF. The one reader of the setting. With it on, the
    catalog lists the modules of approved versions on ``?modules=true``. The
    org comes from the session, never from request input (R5)."""
    if not organization_id:
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "studio_module_actions_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


def core_names_allowed(organization_id: str | None) -> bool:
    """True when ``STUDIO_CORE_NAMES_ORGS`` holds the org, or holds ``*``, and
    :func:`studio_allowed` holds it too (REL-R4a). Default OFF. The one reader
    of the setting. With it on, the action door names a relation to a CRM
    record through the open reader of the CRM. The org comes from the session,
    never from request input (R5)."""
    if not organization_id or not studio_allowed(organization_id):
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "studio_core_names_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


def search_allowed(organization_id: str | None) -> bool:
    """True when ``STUDIO_SEARCH_ORGS`` holds the org, or holds ``*`` (C5a).
    Default OFF. The one reader of the setting. The org comes from the
    session, never from request input (R5)."""
    if not organization_id:
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "studio_search_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


def search_default_allowed(organization_id: str | None) -> bool:
    """True when ``STUDIO_SEARCH_DEFAULT_ORGS`` holds the org, or holds ``*``
    (BRAIN-6, task 6539). Default OFF. The one reader of the setting. It also
    needs :func:`search_allowed` and ``STUDIO_FIELD_SENSITIVITY_ORGS``: with no
    sensitivity, an author has no way to keep one field out of the default. The
    org comes from the session, never from request input (R5)."""
    if not (search_allowed(organization_id) and field_sensitivity_on(organization_id)):
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "studio_search_default_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


def search_meaning_allowed(organization_id: str | None) -> bool:
    """True when ``STUDIO_SEARCH_MEANING_ORGS`` and the three flags that it needs hold the org
    (BRAIN-10a, task 6771). Default OFF. ``acb_common.studio_flags.search_meaning_on`` is the
    one reader of the setting, because the object store reads it too. The org comes from the
    session, never from request input (R5)."""
    return search_meaning_on(organization_id)
