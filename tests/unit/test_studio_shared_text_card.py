"""SHARE-1c-5: a run that holds text of an app of another member shows a card before a Studio write.

Spec: ``project-docs/specs/ai_studio_rows/SHARE-1c-5.md``. Code:
``acb_skills/shared_app_text.py`` (the mark), ``orchestrator/executor.py`` (the binding),
``orchestrator/_tool_injection.py`` (the words of the member) and ``acb_skills/studio_tools.py``.

Section 0 holds the switch ``STUDIO_SHARED_TEXT_ASK_ORGS``.
Section 1 holds the mark: one object for each run, and the words that set it.
Section 2 holds the writes that ask (:data:`GROUPS`), the plan card and the publish.
Section 3 holds the ask for an approval, the logo and the graphic.
Section 4 holds the reads that set the mark.
Section 5 holds the tools of each app in the scope of the turn.
Section 6 holds the card that must show each word.
Section 7 holds the company search.
Section 8 holds the Custom Apps and the list of actions.

Mutations that turn a case red:

* K1. ``executor.run_agent_stream`` or ``_run_agent_inner``: leave ``**_shared_text`` out of
  ``bind_artifact_context``.
* K2. ``shared_app_text.run_binding``: give a new object also under a parent.
* K3. ``_apply_tool_packs``: mark after the plan, or only with a scope.
* K4. ``mark_shared_app_text``: bind a new object in the frame of the caller.
* K5. ``_why_ask``: leave the mark out, or read it with no switch.
* K7. ``_ask_first``: leave the mark out, leave the outside text out, or read it with no switch.
* K8. ``_mark_other_app`` or ``_mark_other_member``: mark each app, or no app.
* K9. ``_mark_by_read``: read with the switch off, or leave a failed read with no mark.
* K10. ``tool_packs.app_scope_refusal``: look at the package alone, or at the tool with the switch
  off.
* K11. ``_why_whole``: leave the mark out, or read it with no switch.
* K12. ``_held_publish`` or ``_share_decide``: drop ``chat_only``.
* K13. ``_mark_other_apps``: read a missing key as False, or drop the call from one tool.
* K14. ``Hit.as_dict``: leave the key out for an own app.
* K15. ``custom_app_tools._marked`` or ``_app_read``: mark no app, read with the switch off, leave a
  failed read with no mark, or take the role "own" as the owner.
* K16. ``studio_list_actions``: mark no export, or each export.
* K17. ``search._read_package`` or ``search_meaning._read``: send one fixed ``is_viewer``.
* K18. Mark an own row: of an owner, of an export or of a search.
* K6. ``studio_plan`` or the publish: read ``_must_ask`` and not ``_chat_must_ask``.
"""

from __future__ import annotations

import asyncio
import importlib
import re
import sys
import types
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("agent_framework")

from acb_common import get_settings
from acb_common.card_body import CARD_CLIP, CUT_MARK
from acb_common.studio_manifest import manifest_hash
from acb_skills import ask_tools, egress
from acb_skills import company_search_tools as company
from acb_skills import custom_app_tools as custom
from acb_skills import shared_app_text as sat
from acb_skills import skill_packs as sp
from acb_skills import studio_plan_card as plan_card
from acb_skills import studio_tools as st
from acb_skills import studio_writer_tools as writers
from acb_skills import tool_packs as tp
from acb_skills.write_artifact import (
    artifact_context,
    artifact_context_scope,
    bind_artifact_context,
    derive_artifact_context,
)

from tests.unit import test_custom_app_tools as custom_tool
from tests.unit import test_load_skill_tools as loads
from tests.unit import test_studio_backup_tool as backup_tool
from tests.unit import test_studio_install_tool as install_tool
from tests.unit import test_studio_package_approval_tools as approval_tools
from tests.unit import test_studio_package_tools as package_tools
from tests.unit import test_studio_people_tool as people_tool
from tests.unit import test_studio_publish_card as publish_tool
from tests.unit import test_studio_revision_tool as revision_tool

# Resolved by name as fixtures, so ruff sees them as unused (F401) and the
# test signatures as redefinitions (F811). The imports are load-bearing.
from tests.unit.test_chat_packs_batch import store, wa_run  # noqa: F401
from tests.unit.test_h201_run_context import (  # noqa: F401
    _S,
    _bind,
    _FakeCopilotAgent,
    _sub_agent_wiring,
    disk,
    mirrors,
    sdk_run,
)
from tests.unit.test_skill_packs import (  # noqa: F401
    _PKG,
    _VIEWER_PKG,
    MEMBER,
    _app_apply,
    _app_row,
    _app_skill,
    _tenant,
    _turn,
    _viewer_row,
    apps_ti,
    role_ti,
    studio_owner,
    ti,
    viewer_ti,
)
from tests.unit.test_studio_backup_tool import gw as backup_gw  # noqa: F401
from tests.unit.test_studio_code_writers_tool import gw as writers_gw  # noqa: F401
from tests.unit.test_studio_install_tool import world as install_world  # noqa: F401
from tests.unit.test_studio_package_approval_tools import world as approval_world  # noqa: F401
from tests.unit.test_studio_package_tools import (  # noqa: F401
    _internal_token_env,
    card,
    mark,
    redis,
    who,
)
from tests.unit.test_studio_package_tools import gw as package_gw  # noqa: F401
from tests.unit.test_studio_people_tool import gw as people_gw  # noqa: F401
from tests.unit.test_studio_publish_card import gw as publish_gw  # noqa: F401
from tests.unit.test_studio_revision_tool import gw as revision_gw  # noqa: F401
from tests.unit.test_studio_revision_tool import held  # noqa: F401

KEY = sat.SHARED_APP_TEXT_KEY


# ── 0. The switch ────────────────────────────────────────────────────────────


def test_the_switch_is_off_by_default_and_names_one_org(monkeypatch) -> None:
    """An org off the list stays off while another org is on it, and a fault of the read gives
    off. Mutation: drop the ``try`` of the reader, or read an empty list as every org -> red."""
    from acb_common import studio_flags
    from acb_common.settings import Settings

    assert Settings.model_fields["studio_shared_text_ask_orgs"].default == ""
    for listed, org, wanted in (("", "org-a", False), ("org-a", "org-a", True),
                                (" ORG-A ", "org-a", True), ("org-a", "org-b", False),
                                ("*", "org-b", True), ("*", "", False), ("*", None, False)):
        monkeypatch.setattr(studio_flags, "get_settings",
                            lambda listed=listed: SimpleNamespace(studio_shared_text_ask_orgs=listed))
        assert studio_flags.shared_text_ask_on(org) is wanted, (listed, org)

    def _fault() -> Any:
        raise RuntimeError("no settings")

    monkeypatch.setattr(studio_flags, "get_settings", _fault)
    assert studio_flags.shared_text_ask_on("org-a") is False


def test_only_the_operator_writes_the_switch() -> None:
    from acb_common.env_guard import PLATFORM_ENV_NAMES

    assert "STUDIO_SHARED_TEXT_ASK_ORGS" in PLATFORM_ENV_NAMES


# ── 1. The mark: one object for each run ─────────────────────────────────────


def test_a_run_with_no_object_reads_false_and_a_mark_logs_one_line(monkeypatch) -> None:
    lines: list[str] = []
    monkeypatch.setattr(sat._log, "info", lambda event, **_kw: lines.append(event))
    with artifact_context_scope():
        bind_artifact_context(run_id="r")
        assert sat.holds_shared_app_text() is False
        sat.mark_shared_app_text()
        assert sat.holds_shared_app_text() is False and KEY not in artifact_context()
    assert lines == ["shared_app_text.no_run"]


def test_two_runs_do_not_share_a_mark_and_a_child_keeps_the_object() -> None:
    """Mutation K2 -> red."""
    one, two = sat.run_binding({})[KEY], sat.run_binding(None)[KEY]
    assert one is not two
    one.mark()
    assert one.held is True and two.held is False
    assert sat.run_binding({KEY: one})[KEY] is one
    assert sat.run_binding({KEY: True})[KEY].held is False, "only the object of the executor counts"
    with pytest.raises(AttributeError):
        one.held = False  # type: ignore[misc]


async def test_a_mark_of_one_parallel_call_shows_in_the_run_and_in_each_other_call() -> None:
    """Each tool call runs in its own task. Mutation K4 -> red."""
    marked = asyncio.Event()

    async def read() -> None:
        sat.mark_shared_app_text()
        marked.set()

    async def write() -> bool:
        await marked.wait()
        return sat.holds_shared_app_text()

    with artifact_context_scope():
        bind_artifact_context(run_id="r", **sat.run_binding({}))
        assert sat.holds_shared_app_text() is False
        _none, seen = await asyncio.gather(asyncio.create_task(read()), asyncio.create_task(write()))
        assert seen is True and sat.holds_shared_app_text() is True


def test_a_derived_context_of_a_child_keeps_the_object() -> None:
    """``_without_pack_keys`` drops the keys of the packs only. Mutation: name the key there -> red."""
    from orchestrator import executor as ex

    with artifact_context_scope():
        bind_artifact_context(run_id="r", **sat.run_binding({}))
        found = artifact_context()[KEY]
        for name in ("", "worker"):
            derive_artifact_context(**ex._without_pack_keys(name))
            assert artifact_context()[KEY] is found


def _marks_and_applies_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    """The pack step of a turn that names an app of another member, and then ends with None."""
    from orchestrator import executor as ex

    async def _apply(task: Any, *_a: Any, **_k: Any) -> None:
        if task is not None:
            await task
        sat.mark_shared_app_text()

    monkeypatch.setattr(ex, "_apply_pack_turn", _apply)


@pytest.mark.parametrize("named", [False, True])
def test_the_stream_run_binds_the_mark_with_no_applied_pack(
        disk, sdk_run, monkeypatch, named) -> None:  # noqa: F811
    """The mark of the pack step is in the binding of the run, also when the step gives None.
    Mutation K1 at ``run_agent_stream`` -> red."""
    from orchestrator import executor as ex

    seen: list[Any] = []

    async def _call(_self: Any) -> None:
        seen.append((artifact_context().get("run_id"), artifact_context().get(KEY),
                     sat.holds_shared_app_text()))

    monkeypatch.setattr(sdk_run, "_call_write_artifact", _call)
    if named:
        _marks_and_applies_nothing(monkeypatch)

    async def _go() -> None:
        async for _line in ex.run_agent_stream(
                _S, {"message": "go"}, run_id="r-mark", organization_id="org-mark",
                thread_id=f"t-{uuid.uuid4().hex[:6]}"):
            pass

    asyncio.run(_go())
    assert [(run, held) for run, _obj, held in seen] == [("r-mark", named)]  # noqa: F811
    assert isinstance(seen[0][1], sat.SharedAppText)


@pytest.mark.parametrize("channel", ["whatsapp", "chat"])
def test_the_batch_run_binds_the_mark_with_and_without_packs(wa_run, channel) -> None:  # noqa: F811
    """``whatsapp`` applies packs, and ``chat`` applies none. Mutation K1 at ``_run_agent_inner``
    -> red."""
    got = wa_run(channel=channel)
    assert (got["record"] is not None) is (channel == "whatsapp")
    assert isinstance(got["ctx"][KEY], sat.SharedAppText) and got["ctx"][KEY].held is False


def test_the_batch_run_keeps_the_mark_of_a_pack_step_that_gives_none(
        wa_run, monkeypatch) -> None:  # noqa: F811
    """Mutation K1 at ``_run_agent_inner`` -> red."""
    _marks_and_applies_nothing(monkeypatch)
    got = wa_run()
    assert got["record"] is None and got["ctx"][KEY].held is True


def test_a_delegated_batch_run_binds_the_object_of_its_parent(wa_run) -> None:  # noqa: F811
    """Both ways: the two contexts hold one object. Mutation K2 -> red."""
    found = sat.SharedAppText()
    got = wa_run(parent={"agent_name": "orchestrator", "run_id": "r-parent",
                         "session_id": "web-chat-1", "no_egress": False, KEY: found})
    assert got["ctx"][KEY] is found


def test_a_delegated_stream_run_shares_the_mark_both_ways(disk, monkeypatch) -> None:  # noqa: F811
    """The child reads the mark of its parent, and the parent reads the mark of its child. A parent
    with no object keeps its context, and the child gets an object of its own."""
    from acb_common.db import bind_tenant, release_tenant
    from orchestrator import executor as ex

    class _Marks(_FakeCopilotAgent):
        def run(self, _message: Any, stream: bool = True) -> Any:
            async def _gen() -> Any:
                self._seen["read"] = sat.holds_shared_app_text()
                self._seen["object"] = artifact_context().get(KEY)
                sat.mark_shared_app_text()
                return
                yield  # pragma: no cover - an async generator with no updates

            return _gen()

    async def _go(found: Any) -> tuple[dict[str, Any], bool]:
        seen: dict[str, Any] = {}
        token = bind_tenant("org-p")
        try:
            with artifact_context_scope(), _sub_agent_wiring(disk, monkeypatch, _S, _Marks(seen)):
                _bind("sid-p", "/ws/parent", "o:org-p", agent="parent-agent")
                if found is not None:
                    derive_artifact_context(**{KEY: found})
                await ex._run_sub_agent_streaming(_S, "do it", "r-sub", None)
                return seen, sat.holds_shared_app_text()
        finally:
            release_tenant(token)

    clear, marked = sat.SharedAppText(), sat.SharedAppText()
    marked.mark()
    seen, after = asyncio.run(_go(clear))
    assert seen["read"] is False and seen["object"] is clear and after is True
    seen, after = asyncio.run(_go(marked))
    assert seen["read"] is True and after is True
    seen, after = asyncio.run(_go(None))
    assert isinstance(seen["object"], sat.SharedAppText) and after is False


# ── 1b. The words of the member ──────────────────────────────────────────────


async def _named(monkeypatch: pytest.MonkeyPatch, words: str) -> tuple[Any, bool]:
    """One real apply of *words* in a bound run, and the mark of that run after it."""
    with artifact_context_scope():
        bind_artifact_context(run_id="r", **sat.run_binding({}))
        applied, _agent = await _app_apply(monkeypatch, words, read=True)
        return applied, sat.holds_shared_app_text()


@pytest.mark.parametrize("roles", [False, True])
async def test_the_words_that_name_a_shared_app_mark_the_run(
        role_ti, monkeypatch, roles) -> None:  # noqa: F811
    """With the roles flag off there is no scope, and the mark is there. An own app alone sets no
    mark. Mutation K3 (only with a scope) -> red."""
    from acb_common import studio_flags

    monkeypatch.setattr(studio_flags, "app_roles_on", lambda _org: roles)
    role_ti._app_rows.append(_app_row())
    role_ti._viewer_rows.append(_viewer_row())
    applied, held = await _named(monkeypatch, "show the shared claims")  # noqa: F811
    assert held is True and (sp.APP_SCOPE_KEY in applied.context()) is roles
    _applied, held = await _named(monkeypatch, "show my expense claims")
    assert held is False


async def test_a_named_app_past_the_cap_of_the_packs_marks_the_run(
        viewer_ti, studio_owner, monkeypatch) -> None:  # noqa: F811
    """The own apps take each place, so the shared app loads no pack. The mark is there."""
    words = ["alder", "birch", "cedar", "hazel"][:tp.MAX_PACKS]
    viewer_ti._app_rows.extend(
        _app_row(package_id=str(uuid.UUID(int=n + 1)), name=f"{word.title()} log")
        for n, word in enumerate(words))
    viewer_ti._viewer_rows.append(_viewer_row())
    said = " and ".join(f"the {word} log" for word in words) + " and the shared claims"
    applied, held = await _named(monkeypatch, f"show {said}")  # noqa: F811
    loaded = () if applied is None else applied.skills
    assert sp.app_slug(_VIEWER_PKG) not in {s.slug for s in loaded}
    assert held is True


async def test_a_refused_pack_and_an_apply_with_none_mark_the_run(
        viewer_ti, studio_owner, monkeypatch) -> None:  # noqa: F811
    """The skill names writes only, so no pack is left and the apply gives None. Mutation K3
    (mark after the plan) -> red."""
    viewer_ti._viewer_rows.append(_viewer_row(skill=_app_skill(
        actions=["object:claim.create", "object:claim.delete"])))
    applied, held = await _named(monkeypatch, "show the shared claims")  # noqa: F811
    assert applied is None and held is True


async def test_words_of_the_description_alone_load_no_shared_app_and_set_no_mark(
        viewer_ti, monkeypatch) -> None:  # noqa: F811
    """F10b-3: the description of a shared app never joins the description pass. So no text of the
    app is in the turn. An own app with that description loads, and it sets no mark either.
    Mutation: let a shared app join the pass with no mark -> the first case loads it -> red."""
    monkeypatch.setattr(viewer_ti, "_chat_tools_open", lambda: True)
    words = "file one expense claim for the taxi"
    for rows, row, loaded in ((viewer_ti._viewer_rows, _viewer_row(), ()),
                              (viewer_ti._app_rows, _app_row(), (sp.app_slug(_PKG),))):
        rows.append(row)
        with artifact_context_scope(), _tenant():
            bind_artifact_context(run_id="r", **sat.run_binding({}))
            turn = await viewer_ti._turn_with_skills(_turn(words))
            assert tuple(s.slug for s in turn.skills) == loaded
            assert sat.holds_shared_app_text() is False


# ── 1c. A plain skill that another member shares ─────────────────────────────


def _shared_store(monkeypatch: pytest.MonkeyPatch, *skills: tuple[str, str, dict[str, Any]]) -> None:
    """A store that gives *skills*: the name, the owner and the body of each one."""
    import gateway.studio as studio_pkg

    heads = [SimpleNamespace(id=str(uuid.UUID(int=n + 1)), name=name, slug="",
                             description=str(body.get("description") or ""), owner_email=owner)
             for n, (name, owner, body) in enumerate(skills)]

    class _Store:
        async def list_loadable(self, _db: Any, _member: str) -> list[Any]:
            return heads

        async def loadable_versions(self, _db: Any, _member: str, ids: list[str]) -> list[Any]:
            return [(h, SimpleNamespace(version=1, content_hash="a" * 64, body=body))
                    for h, (_n, _o, body) in zip(heads, skills, strict=True) if h.id in ids]

    monkeypatch.setattr(studio_pkg, "skills_store", _Store(), raising=False)
    monkeypatch.setitem(sys.modules, "gateway.studio.skills_store", studio_pkg.skills_store)


async def _turn_mark(ti: Any, words: str) -> tuple[int, bool]:  # noqa: F811
    """The count of the skills that one turn of *words* loads, and the mark of its run."""
    with artifact_context_scope(), _tenant():
        bind_artifact_context(run_id="r", **sat.run_binding({}))
        turn = await ti._turn_with_skills(_turn(words))
        return len(turn.skills), sat.holds_shared_app_text()


_GOOD: dict[str, Any] = {"instructions": "Read the price list page first.", "actions": []}


@pytest.mark.parametrize(("words", "wanted"), [
    ("use the quote helper", (1, False)),                       # my own skill
    ("use the invoice helper", (1, True)),                      # a skill of Ben
    ("use the quote helper and the invoice helper", (2, True)),  # both in one turn
    ("use the broken helper", (0, True)),                       # a skill that does not build
    ("what is the weather", (0, False)),
])
async def test_the_name_of_a_shared_skill_marks_the_run(
        ti, monkeypatch, words, wanted) -> None:  # noqa: F811
    """The owner compares in lower case. Mutation: drop ``_mark_shared_skills``, compare the case,
    or mark from the packs -> red."""
    _shared_store(monkeypatch, ("Quote helper", MEMBER.upper(), _GOOD),
                  ("Invoice helper", "ben@stuf3.test", _GOOD),
                  ("Broken helper", "ben@stuf3.test", {"instructions": "Greet {{name}}.",
                                                       "actions": []}))
    assert await _turn_mark(ti, words) == wanted


async def test_a_shared_skill_that_only_its_description_names_marks_the_run(
        ti, monkeypatch) -> None:  # noqa: F811
    """TOF-1c names a skill by the words of its description. Mutation: mark before the
    description pass -> red."""
    monkeypatch.setattr(ti, "_chat_tools_open", lambda: True)
    _shared_store(monkeypatch, ("Zed", "ben@stuf3.test", {
        **_GOOD, "description": "Use this when a customer asks for a refund of a delayed shipment."}))
    assert await _turn_mark(ti, "my customer wants a refund") == (1, True)


async def test_a_shared_skill_with_a_missing_connection_marks_the_run(
        ti, monkeypatch) -> None:  # noqa: F811
    """The gate drops the skill, and its name can still be in a line of the turn. Mutation: mark
    from the pairs that the gate keeps -> red."""
    async def _none(_db: Any, _org: str, _member: str, pairs: Any) -> list[Any]:
        assert len(pairs) == 1
        return []

    monkeypatch.setattr(ti, "_connection_gated", _none)
    _shared_store(monkeypatch, ("Invoice helper", "ben@stuf3.test", _GOOD))
    assert await _turn_mark(ti, "use the invoice helper") == (0, True)


async def test_a_skill_with_no_known_owner_marks_and_a_run_with_no_skill_does_not(
        ti, monkeypatch) -> None:  # noqa: F811
    _shared_store(monkeypatch, ("Quote helper", "", _GOOD))
    assert await _turn_mark(ti, "use the quote helper") == (1, True)
    assert await _turn_mark(ti, "good morning") == (0, False)


async def test_a_skill_test_run_sets_no_mark(ti, monkeypatch) -> None:  # noqa: F811
    """A test run holds each write already, so its forced pack marks nothing."""
    from acb_skills import skill_dry_run

    pack = sp.build(str(uuid.UUID(int=9)), "Quote helper", "", 1, "a" * 64, _GOOD,
                    max_tools=tp.MAX_PACK_TOOLS)
    assert isinstance(pack, sp.SkillPack)
    monkeypatch.setattr(skill_dry_run, "current_dry_run", lambda: SimpleNamespace(pack=pack))
    assert await _turn_mark(ti, "use the quote helper") == (1, False)


# ── 2. The writes that ask ───────────────────────────────────────────────────

PID, SID, WID = (str(uuid.UUID(int=n)) for n in (71, 72, 73))
ORG_A = "org-a"
ME = "ana@stcard.test"
STORED = package_tools._visit()
CHANGED = package_tools._visit(name="Visits two")
_SKILL = {"skill": {"id": SID, "name": "Quotes", "description": "Use this for quotes.",
                    "state": "published", "current_version": 2},
          "version": {"version": 2, "content_hash": "h2",
                      "body": {"description": "Use this for quotes.",
                               "instructions": "Read the price list first.", "actions": []}}}
_APP = {"package": {"id": PID, "name": "Install visits", "status": "live", "live_version": 2,
                    "manifest": STORED}}
_FLOW = {"id": WID, "name": "Weekly", "status": "published", "latest_version": 1, "triggers": [],
         "owner_email": ME, "graph": {"nodes": [], "edges": []}}

#: Each Studio tool that is not read only, by the way that it asks. A new tool fails
#: :func:`test_each_write_tool_has_a_group` until a person puts it here.
#:
#: * ``ask``: the mark, or text from outside, shows one card before the request.
#: * ``must``: ``_must_ask`` or ``_must_ask_more``. The mark shows the card of a chat that read
#:   outside mail.
#: * ``always``: an act of the tool shows its card in each chat. The one exception is the safe test
#:   of ``studio_workflow_run``. It sends nothing and shows no card, also in a chat that read mail.
#: * ``door``: the gateway asks before it writes a record.
#: * ``own``: a publish has its own card, or the approval of the exact draft.
GROUPS: dict[str, frozenset[str]] = {
    "studio_request_approval": frozenset({"ask"}),
    "studio_logo": frozenset({"ask"}),
    "studio_image": frozenset({"ask"}),
    "studio_save": frozenset({"must"}),
    "studio_file_save": frozenset({"must"}),
    "studio_connection_ask": frozenset({"must"}),
    "studio_skill_repair": frozenset({"must"}),
    "studio_skill_undo": frozenset({"must"}),
    "studio_skill_save": frozenset({"must"}),
    "studio_skill_state": frozenset({"must"}),
    "studio_workflow_save": frozenset({"must"}),
    "studio_workflow_build": frozenset({"must"}),
    "studio_workflow_module": frozenset({"must"}),
    "studio_workflow_live": frozenset({"must"}),
    "studio_workflow_post_level": frozenset({"must"}),
    "studio_view_manage": frozenset({"must"}),
    "studio_backups": frozenset({"must", "always"}),
    "studio_delete_package": frozenset({"must", "always"}),
    "studio_image_delete": frozenset({"always"}),
    "studio_approve": frozenset({"always"}),
    "studio_reject": frozenset({"always"}),
    "studio_install_package": frozenset({"always"}),
    "studio_skill_share": frozenset({"always"}),
    "studio_create_from_template": frozenset({"always"}),
    "studio_workflow_run": frozenset({"always"}),
    "studio_workflow_publish": frozenset({"always"}),
    "studio_revisions": frozenset({"always"}),
    "studio_app_people": frozenset({"always"}),
    "studio_code_writers": frozenset({"always"}),  # J7-CHAT (task 5031)
    "studio_record_create": frozenset({"door"}),
    "studio_record_update": frozenset({"door"}),
    "studio_record_delete": frozenset({"door"}),
    "studio_publish": frozenset({"own"}),
}


def _write_tools() -> set[str]:
    """Each Studio tool that writes, of each module ``studio_*tools.py`` (J7-CHAT added the second)."""
    modules = [importlib.import_module(f"acb_skills.{path.stem}")
               for path in sorted(Path(st.__file__).parent.glob("studio_*tools.py"))]
    assert writers in modules
    every = [fn for module in modules for name, found in vars(module).items()
             if name.startswith("STUDIO_") and name.endswith("TOOLS") and isinstance(found, tuple)
             for fn in found if callable(fn)]
    return {fn.__name__ for fn in every if fn.__tool_risk__["read_only"] is not True}


def test_each_write_tool_has_a_group() -> None:
    """The closed list. A new Studio tool that writes needs a decision before it ships."""
    assert _write_tools() == set(GROUPS)


@dataclass(frozen=True)
class Case:
    """One act of a tool: the call, the answers of its reads, and its write request."""

    name: str
    call: Callable[[], Any]
    write: tuple[str, str]
    reads: dict[str, Any] = field(default_factory=dict)
    first: bool = False
    #: The answer of each write, or None for the 422.
    done: Any = None
    #: ``STUDIO_APP_INDEX_ORGS`` holds the org.
    index: bool = False

    @property
    def tool(self) -> str:
        return self.name.split(":")[0]


def _life(state: str) -> dict[str, Any]:
    ends = "2099-01-01T00:00:00+00:00"
    return {"install": {"state": state, "ends_at": ends, "archived_at": ends, "restore_until": ends,
                        "now": "2026-12-31T00:00:00+00:00"}}


_FLOW_AT = f"/workflows/{WID}"
_POST_AT = f"/workflows/{WID}/channel-posts/step-1"
CASES = (
    Case("studio_save:create", lambda: st.studio_save(STORED), ("POST", "/studio/packages"),
         {"/studio/packages": {"packages": []}}),
    Case("studio_save:replace",
         lambda: st.studio_save(CHANGED, PID, manifest_hash(STORED)),
         ("PUT", f"/studio/packages/{PID}/draft"), {f"/studio/packages/{PID}": _APP}),
    Case("studio_file_save:live",
         lambda: st.studio_file_save(PID, st.EMPTY_DRAFT, [
             {"path": "screens/App.tsx", "op": "write", "text": "export default 1\n"}]),
         ("PUT", f"/studio/packages/{PID}/files"),
         {f"/studio/packages/{PID}": _APP, f"/studio/packages/{PID}/files": {
             "files": {}, "draft_files_sha256": None, "writable": True}}, first=True),
    Case("studio_connection_ask", lambda: st.studio_connection_ask(PID, "github"),
         ("POST", f"/studio/packages/{PID}/connections/ask")),
    Case("studio_skill_repair",
         lambda: st.studio_skill_repair(SID, failure_id="f1", remove_actions=["crm.read"],
                                        based_on="h2"),
         ("POST", f"/studio/skills/{SID}/repairs"), {f"/studio/skills/{SID}": _SKILL}),
    Case("studio_skill_undo", lambda: st.studio_skill_undo(SID, 2),
         ("POST", f"/studio/skills/{SID}/undo"), {f"/studio/skills/{SID}": _SKILL}),
    Case("studio_skill_save:new",
         lambda: st.studio_skill_save("Offers", "Use this for offers.", "Read the list first."),
         ("POST", "/studio/skills")),
    Case("studio_skill_save:version",
         lambda: st.studio_skill_save(instructions="Read the new list first.", skill_id=SID,
                                      based_on="h2"),
         ("POST", f"/studio/skills/{SID}/versions"), {f"/studio/skills/{SID}": _SKILL}),
    Case("studio_skill_state:pause", lambda: st.studio_skill_state(SID, "paused"),
         ("PATCH", f"/studio/skills/{SID}/state"), {f"/studio/skills/{SID}": _SKILL}),
    Case("studio_workflow_save:create", lambda: st.studio_workflow_save("create", name="Weekly"),
         ("POST", "/workflows")),
    Case("studio_workflow_save:copy", lambda: st.studio_workflow_save("duplicate", WID),
         ("POST", f"{_FLOW_AT}/duplicate"), {_FLOW_AT: _FLOW}),
    Case("studio_workflow_build", lambda: st.studio_workflow_build(WID, "Add a step."),
         ("POST", f"{_FLOW_AT}/copilot"), {_FLOW_AT: _FLOW}),
    Case("studio_workflow_module:generate",
         lambda: st.studio_workflow_module("generate", prompt="Add two numbers."),
         ("POST", "/workflows/modules/generate")),
    Case("studio_workflow_module:test",
         lambda: st.studio_workflow_module("test", code="result = 1"),
         ("POST", "/workflows/modules/test")),
    Case("studio_workflow_live:pause", lambda: st.studio_workflow_live(WID, False),
         ("POST", f"{_FLOW_AT}/disable"),
         {st.ME_PATH: {"capabilities": [st.WORKFLOW_PUBLISH_RIGHT]}, _FLOW_AT: _FLOW}),
    Case("studio_workflow_post_level:lower",
         lambda: st.studio_workflow_post_level(WID, "step-1", st.POST_LEVEL_ASK),
         ("PUT", f"{_POST_AT}/level"),
         {_POST_AT: {"owner": True, "may_lower": True, "workflow_name": "Weekly"},
          f"{_POST_AT}/level": {"level": st.POST_LEVEL_ACT}}),
    Case("studio_view_manage:private",
         lambda: st.studio_view_manage("save", PID, object="visit", name="Mine"),
         ("POST", f"/studio/packages/{PID}/views")),
    Case("studio_backups:make", lambda: st.studio_backups(PID, "make"),
         ("POST", f"/studio/packages/{PID}/backups"),
         {f"/studio/packages/{PID}/backups": {"backups": []}, f"/studio/packages/{PID}": _APP}),
    Case("studio_delete_package:keep", lambda: st.studio_delete_package(PID, "keep"),
         ("POST", f"/studio/packages/{PID}/keep"),
         {f"/studio/packages/{PID}/lifetime": _life("active"), f"/studio/packages/{PID}": _APP}),
    Case("studio_delete_package:restore", lambda: st.studio_delete_package(PID, "restore"),
         ("POST", f"/studio/packages/{PID}/restore"),
         {f"/studio/packages/{PID}/lifetime": _life("archived"), f"/studio/packages/{PID}": _APP}),
)
_BY_NAME = {c.name: c for c in CASES}


@dataclass
class Ran:
    """What one call of a tool did: its answer, its requests, its cards, and the mark after it."""

    out: dict[str, Any]
    sent: list[tuple[str, str, Any]]
    cards: list[dict[str, Any]]
    held: bool

    def writes(self) -> list[tuple[str, str]]:
        return [(m, path.partition("?")[0]) for m, path, _b in self.sent if m != "GET"]


async def _run(monkeypatch: pytest.MonkeyPatch, case: Case, *, marked: bool = True,
               orgs: str = ORG_A, chat: bool = False, answer: Any = False,
               channel: bool = True, outside: Any = False,
               binding: dict[str, Any] | None = None) -> Ran:
    """One call of *case* in a run of :data:`ORG_A`, with the switch at *orgs*. *chat* is a chat
    that read outside mail, for ``write_must_show_card``. *outside* is the answer of
    ``run_holds_mail``: an error that it raises, or None for the real reader. *binding* adds
    keys to the run binding. A read with no answer in the case is 404, and each write is 422, so
    no case needs the shape of a good write."""
    sent: list[tuple[str, str, Any]] = []
    cards: list[dict[str, Any]] = []

    async def send(method: str, path: str, body: Any, *_a: Any, **_kw: Any) -> Any:
        sent.append((method, path, body))
        if method != "GET":
            return case.done or st._Reply(422, {"detail": "stop"})
        at = path.partition("?")[0]
        if isinstance(case.reads.get(at), st._Reply):
            return case.reads[at]
        if isinstance(case.reads.get(at), Exception):
            raise case.reads[at]
        return st._Reply(200, case.reads[at]) if at in case.reads else st._Reply(404, {})

    async def ask(title: str, detail: str = "", context: str = "", *_a: Any, **kw: Any) -> Any:
        cards.append({"title": title, "detail": detail, "context": str(context), **kw})
        return answer

    async def said(*_a: Any, **_kw: Any) -> bool:
        return chat

    async def catalog(**_kw: Any) -> list[dict[str, Any]]:
        return []

    async def holds(*_a: Any, **_kw: Any) -> bool:
        if isinstance(outside, Exception):
            raise outside
        return outside

    if outside is not None:
        monkeypatch.setattr(egress, "run_holds_mail", holds)
    monkeypatch.setattr(st, "_send", send)
    monkeypatch.setattr(st, "_read_catalog", catalog)
    monkeypatch.setattr(st, "_current_user_email", lambda: ME)
    monkeypatch.setattr(st, "_run_org", lambda: ORG_A)
    monkeypatch.setattr(st, "_app_index", lambda: case.index)
    monkeypatch.setattr(st, "_code_first", lambda: case.first)
    monkeypatch.setattr(egress, "write_must_show_card", said)
    monkeypatch.setattr(egress, "chat_is_held", said)
    monkeypatch.setattr(ask_tools, "request_confirmation", ask)
    monkeypatch.setattr(ask_tools, "confirmation_channel_open", lambda: channel)
    monkeypatch.setattr(get_settings(), "studio_shared_text_ask_orgs", orgs)
    with artifact_context_scope():
        bind_artifact_context(agent_name="orchestrator", **sat.run_binding({}), **(binding or {}))
        if marked:
            sat.mark_shared_app_text()
        out = await case.call()
        held_after = sat.holds_shared_app_text()
    return Ran(out, sent, cards, held_after)


def test_each_tool_of_the_group_has_a_case() -> None:
    assert {c.tool for c in CASES} == {n for n, g in GROUPS.items() if "must" in g}


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.name)
async def test_a_marked_run_shows_a_card_and_sends_no_write(monkeypatch, case) -> None:
    """Mutation K5 -> the write leaves with no card -> red."""
    ran = await _run(monkeypatch, case)
    assert len(ran.cards) == 1, ran.out
    assert ran.writes() == [], ran.sent
    gone = await _run(monkeypatch, case, channel=False)
    assert gone.writes() == [], "no person can answer, so nothing leaves"


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.name)
async def test_no_mark_or_no_switch_is_the_behaviour_of_before(monkeypatch, case) -> None:
    """The switch off, and the switch on for another org, send the same requests as a run with no
    mark. Mutation K5 (no switch) -> red."""
    clear = await _run(monkeypatch, case, marked=False)
    assert clear.cards == [] and clear.writes() == [case.write], (clear.out, clear.sent)
    for orgs in ("", "org-b"):
        ran = await _run(monkeypatch, case, orgs=orgs)
        assert ran.cards == [] and ran.sent == clear.sent, (orgs, ran.out)
    assert (await _run(monkeypatch, case, marked=False, orgs="")).sent == clear.sent


@pytest.mark.parametrize(("marked", "chat", "note"), [
    (True, False, "shared"), (False, True, "chat"), (True, True, "chat")])
async def test_the_file_card_names_the_true_reason(monkeypatch, marked, chat, note) -> None:
    """The words follow the fact, and outside mail wins. Mutation: one text for both -> red."""
    ran = await _run(monkeypatch, _BY_NAME["studio_file_save:live"], marked=marked, chat=chat)
    (shown,) = ran.cards
    mail = st._in_words(st._LIVE_SAVE_NOTE)
    wanted = mail if note == "chat" else st._LIVE_SHARED_NOTE
    assert shown["context"].startswith(wanted), shown["context"]
    assert mail != st._LIVE_SHARED_NOTE and "mail" not in st._LIVE_SHARED_NOTE


async def test_the_file_card_reads_the_switch_once(monkeypatch) -> None:
    """A flip between two reads must not give a card with other words."""
    from acb_common import studio_flags

    reads: list[Any] = []
    monkeypatch.setattr(studio_flags, "shared_text_ask_on", lambda org: reads.append(org) or True)
    ran = await _run(monkeypatch, _BY_NAME["studio_file_save:live"])
    assert len(ran.cards) == 1 and reads == [ORG_A]


async def test_a_fault_of_the_switch_is_off(monkeypatch) -> None:
    from acb_common import studio_flags

    def fault(_org: Any) -> bool:
        raise RuntimeError("no settings")

    monkeypatch.setattr(studio_flags, "shared_text_ask_on", fault)
    ran = await _run(monkeypatch, _BY_NAME["studio_connection_ask"])
    assert ran.cards == [] and ran.writes() == [_BY_NAME["studio_connection_ask"].write]


async def test_a_draft_that_is_not_live_shows_no_card(monkeypatch) -> None:
    """The one card of a file save is for a live app."""
    at = f"/studio/packages/{PID}"
    app = {"package": {**_APP["package"], "live_version": None, "status": "draft"}}
    monkeypatch.setattr(st, "_build_open", _yes)
    base = _BY_NAME["studio_file_save:live"]
    case = Case(base.name, base.call, base.write, {**base.reads, at: app}, first=True)
    ran = await _run(monkeypatch, case)
    assert ran.cards == [] and ran.writes() == [base.write], ran.out


async def _yes(*_a: Any, **_kw: Any) -> bool:
    return True


async def test_a_pack_that_loads_later_in_the_turn_reads_the_same_mark(
        store, monkeypatch) -> None:  # noqa: F811
    """``load_skill_tools`` builds each pack in one way, so the pack email stands for each one. The
    load binds no new object, and a tool that it adds reads the mark of the run."""
    seen: list[bool] = []

    def probe(name: str) -> Any:
        async def fn(email_id: str = "") -> str:
            seen.append(sat.holds_shared_app_text())
            return "done"

        fn.__name__ = name
        fn.__tool_risk__ = dict(loads._READ_ONLY)  # type: ignore[attr-defined]
        return fn

    owner = types.SimpleNamespace(
        _agent_tools=lambda: [probe(n) for n in loads.EMAIL_TOOLS + loads.SETUP_TOOLS])
    monkeypatch.setitem(loads.ti._PACK_OWNER_MODULES, loads.EA, owner)
    loader, live = loads._loader(loads._record()), loads._dummies(3)
    with loads._in_run(loader, **sat.run_binding({})):
        found = artifact_context()[KEY]
        sat.mark_shared_app_text()
        answer, _passed = await loads._call(loader, "email", live)
        assert answer.startswith("Loaded"), answer
        assert artifact_context()[KEY] is found
        added = next(t for t in live[3:] if loads._name(t) == "read_email")
        await added.func(email_id="m-1")
    assert seen == [True]


# ── 2b. The acts that ask in each chat ───────────────────────────────────────

_ALWAYS = (
    Case("studio_image_delete", lambda: st.studio_image_delete(PID, "hero"),
         ("DELETE", f"/studio/packages/{PID}/assets/hero"),
         {f"/studio/packages/{PID}": {"package": {
             **_APP["package"], "manifest": {**STORED, "assets": {"hero": {"kind": "photo"}}}}}}),
    Case("studio_create_from_template", lambda: st.studio_create_from_template("visits"),
         ("POST", "/studio/packages/from-template"),
         {"/studio/templates": {"templates": [
             {"id": "visits", "name": "Visits", "purpose": "Log each visit."}]}}),
    Case("studio_workflow_run", lambda: st.studio_workflow_run(WID),
         ("POST", f"{_FLOW_AT}/run"), {_FLOW_AT: _FLOW}),
    Case("studio_workflow_publish", lambda: st.studio_workflow_publish(WID),
         ("POST", f"{_FLOW_AT}/publish"),
         {st.ME_PATH: {"capabilities": [st.WORKFLOW_PUBLISH_RIGHT]}, _FLOW_AT: _FLOW}),
    Case("studio_skill_share", lambda: st.studio_skill_share(SID, "unshare"),
         ("DELETE", f"/studio/skills/{SID}/share"),
         {f"/studio/skills/{SID}": _SKILL, f"/studio/skills/{SID}/share": {
             "visibility": "org", "share_state": "approved"}}),
    Case("studio_delete_package", lambda: st.studio_delete_package(PID),
         ("DELETE", f"/studio/packages/{PID}"),
         {f"/studio/packages/{PID}/delete-preview": {
             "package": {"name": "Install visits"}, "confirm": "a" * 64, "objects": [],
             "totals": dict.fromkeys(("objects", "fields", "records", "versions", "installs",
                                      "other_member_installs"), 0)}}),
)


@pytest.mark.parametrize("case", _ALWAYS, ids=lambda c: c.name)
@pytest.mark.parametrize("marked", [False, True])
async def test_an_act_of_the_group_always_shows_its_card(monkeypatch, case, marked) -> None:
    ran = await _run(monkeypatch, case, marked=marked)
    assert len(ran.cards) == 1 and ran.writes() == [], (ran.out, ran.sent)


def _on(monkeypatch: pytest.MonkeyPatch, org: str, orgs: str | None = None) -> None:
    """A run of *org*, with the switch on for *orgs* (*org* when None)."""
    monkeypatch.setattr(st, "_run_org", lambda: org)
    monkeypatch.setattr(get_settings(), "studio_shared_text_ask_orgs", org if orgs is None else orgs)


def _marked_run() -> None:
    derive_artifact_context(**sat.run_binding({}))
    sat.mark_shared_app_text()


async def test_an_install_shows_its_card(install_world, monkeypatch) -> None:  # noqa: F811
    _on(monkeypatch, ORG_A)
    install_world.card.answer = False
    with artifact_context_scope():
        _marked_run()
        out = await st.studio_install_package(install_tool.PID, "org")
    assert len(install_world.card.shown) == 1 and install_world.gw.posts() == [], out


async def test_a_revert_shows_its_card(revision_gw, card, monkeypatch) -> None:  # noqa: F811
    _on(monkeypatch, ORG_A)
    revision_gw.add(1)
    card.answer = False
    with artifact_context_scope():
        _marked_run()
        out = await st.studio_revisions(revision_tool.PID, "revert", 1)
    assert len(card.shown) == 1 and revision_gw.writes() == [], out


@pytest.mark.parametrize("act", ["restore", "delete"])
async def test_a_restore_and_a_delete_of_a_backup_show_their_card(
        backup_gw, card, monkeypatch, act) -> None:  # noqa: F811
    _on(monkeypatch, ORG_A)
    card.answer = False
    with artifact_context_scope():
        _marked_run()
        out = await st.studio_backups(backup_tool.PID, act, backup_tool.BID)
    assert len(card.shown) == 1 and backup_gw.writes() == [], out


async def test_a_share_with_people_shows_its_card(people_gw, card, monkeypatch) -> None:  # noqa: F811
    _on(monkeypatch, ORG_A)
    card.answer = False
    with artifact_context_scope():
        _marked_run()
        out = await st.studio_app_people(people_tool.PID, "share", ["Ana", "Ben"])
    assert len(card.shown) == 1, out
    assert [p for m, p, _b in people_gw.seen if m != "GET"] == ["share/check"], "no share is sent"


async def test_a_change_of_who_writes_code_shows_its_card(
        writers_gw, card, monkeypatch) -> None:  # noqa: F811
    _on(monkeypatch, ORG_A)
    card.answer = False
    with artifact_context_scope():
        _marked_run()
        out = await writers.studio_code_writers("add", ["Ana"])
    assert len(card.shown) == 1 and writers_gw.writes == [], out


@pytest.mark.parametrize("tool", ["studio_approve", "studio_reject"])
async def test_an_approve_and_a_reject_show_their_card(
        approval_world, monkeypatch, tool) -> None:  # noqa: F811
    pid = approval_world.store.pid
    assert (await st.studio_request_approval(pid, 1))["ok"]
    _on(monkeypatch, ORG_A)
    approval_world.as_(approval_tools.ADA)
    approval_world.card.answer = False
    before = len(approval_world.seen)
    with artifact_context_scope():
        _marked_run()
        out = await getattr(st, tool)(pid, 1)
    assert len(approval_world.card.shown) == 1, out
    assert all(m == "GET" for m, _p in approval_world.seen[before:])


def test_each_tool_that_always_asks_has_a_case() -> None:
    worlds = {"studio_install_package", "studio_revisions", "studio_backups", "studio_app_people",
              "studio_code_writers",
              "studio_approve", "studio_reject"}
    assert {c.tool for c in _ALWAYS} | worlds == {n for n, g in GROUPS.items() if "always" in g}


# ── 2c. The plan card and the publish follow the chat ────────────────────────


@pytest.mark.parametrize("on", [False, True])
async def test_an_approved_plan_publishes_with_no_second_publish_card(
        package_gw, card, monkeypatch, on) -> None:  # noqa: F811
    """Code first off. In a marked run the save asks, and the publish takes the approval of the exact
    draft. The plan card says before that a save can show one more card. Mutation K6 -> the publish
    shows a card -> red. Off the switch, the words and the cards are those of before."""
    _on(monkeypatch, package_tools.ORG, None if on else "")
    with artifact_context_scope():
        _marked_run()
        out = await st.studio_plan(STORED)
        assert out["decision"] == "approved", out
        last = card.shown[0]["context"].splitlines()[-1]
        assert last == (st.PLAN_APPROVE_SHARED if on else st.PLAN_APPROVE_CLEAR)
        saved = await st.studio_save(STORED)
        assert saved["ok"], saved
        cards = len(card.shown)
        assert cards == (2 if on else 1), "the save is the only other card"
        done = await st.studio_publish(saved["package_id"])
    assert done["ok"] and done["version"] == 1 and len(card.shown) == cards, done
    assert package_gw.writes() == [("POST", "/studio/packages"),
                                   ("POST", "/studio/packages/{}/versions")]


@pytest.mark.parametrize(("marked", "on", "chat", "shared"), [
    (True, True, False, True), (True, False, False, False), (False, True, False, False),
    (True, True, True, False)])
async def test_the_code_first_plan_card_changes_its_words_only(
        package_gw, card, mark, monkeypatch, marked, on, chat, shared) -> None:  # noqa: F811
    """The facts of a late yes follow the chat, so a marked run binds them as before. In a chat that
    read outside mail none binds, and its words win. Mutation K6 -> no fact in a marked run -> red."""
    from acb_skills import whatsapp_acts
    from acb_skills.late_approve import BUILD_FACT

    bound: list[dict[str, Any]] = []
    monkeypatch.setattr(whatsapp_acts, "card_facts", lambda **facts: bound.append(facts))
    monkeypatch.setattr(get_settings(), "studio_code_first_orgs", package_tools.ORG)
    _on(monkeypatch, package_tools.ORG, None if on else "")
    mark.held = chat
    with artifact_context_scope():
        derive_artifact_context(**sat.run_binding({}))
        if marked:
            sat.mark_shared_app_text()
        out = await st.studio_plan(STORED)
    assert out["decision"] == "approved", out
    (shown,) = card.shown
    assert shown["context"].splitlines()[-1] == (
        st.PLAN_APPROVE_FIRST_SHARED if shared else st.PLAN_APPROVE_FIRST)
    assert (plan_card._SHARED_LINE in shown["plan"]["approve"]) is shared
    assert shown["plan"]["held"] is chat
    if chat:
        assert bound == []
    else:
        (facts,) = bound
        assert facts[BUILD_FACT] is True and facts["plan"] == manifest_hash(STORED)


def test_the_words_of_outside_mail_win_on_the_plan_card() -> None:
    held_text = st.plan_card_text(STORED, held=True, shared=True)
    assert held_text == st.plan_card_text(STORED, held=True)
    assert plan_card.approve_line(True, shared=True) == plan_card.approve_line(True)
    assert plan_card._SHARED_LINE in plan_card.approve_line(False, shared=True)
    assert plan_card._SHARED_LINE not in plan_card.approve_line(False)


async def test_a_large_app_publishes_in_a_marked_run(
        publish_gw, card, monkeypatch) -> None:  # noqa: F811
    """A clear chat counts the rows that do not fit, and so does a marked run. Mutation K6 -> the
    card of this app is refused -> red."""
    monkeypatch.setattr(get_settings(), "studio_code_first_orgs", publish_tool.ORG)
    _on(monkeypatch, publish_tool.ORG)
    pid = publish_tool._app(publish_gw, publish_tool._big(10, 2))
    with artifact_context_scope():
        _marked_run()
        out = await st.studio_publish(pid)
    assert out["ok"] and out["version"] == 1 and len(card.shown) == 1, out


async def test_a_second_try_of_the_same_publish_shows_no_second_card_in_a_marked_run(
        publish_gw, card, monkeypatch) -> None:  # noqa: F811
    """Mutation K6 -> the second try shows a card -> red."""
    monkeypatch.setattr(get_settings(), "studio_code_first_orgs", publish_tool.ORG)
    _on(monkeypatch, publish_tool.ORG)
    pid = publish_tool._app(publish_gw)
    with artifact_context_scope():
        _marked_run()
        publish_gw.status = (503, {"code": "busy", "message": "busy"})
        assert (await st.studio_publish(pid))["ok"] is False
        publish_gw.status = None
        assert len(card.shown) == 1
        out = await st.studio_publish(pid)
    assert out["ok"] and out["version"] == 1 and len(card.shown) == 1, out


# ── 3. The ask for an approval, the logo and the graphic ─────────────────────

_OWN_APP = {f"/studio/packages/{PID}": _APP}
_ASKS = (
    Case("studio_request_approval", lambda: st.studio_request_approval(PID, 2),
         ("POST", f"/studio/packages/{PID}/versions/2/approval"), _OWN_APP),
    Case("studio_logo", lambda: st.studio_logo(PID, "use a blue basket"),
         ("POST", f"/studio/packages/{PID}/logo"), _OWN_APP),
    Case("studio_image", lambda: st.studio_image(PID, "hero", "banner", "a busy building site"),
         ("POST", f"/studio/packages/{PID}/assets/hero"), _OWN_APP),
)
_asks = pytest.mark.parametrize("case", _ASKS, ids=lambda c: c.name)


def test_each_tool_that_asks_first_has_a_case() -> None:
    assert {c.tool for c in _ASKS} == {n for n, g in GROUPS.items() if "ask" in g}


@_asks
@pytest.mark.parametrize(("marked", "outside"), [
    (True, False), (False, True), (True, True), (False, RuntimeError("no state"))])
async def test_one_card_shows_before_the_request(monkeypatch, case, marked, outside) -> None:
    """The mark, or text from outside, or a state that cannot be read. Mutation K7 -> the request
    leaves with no card -> red."""
    ran = await _run(monkeypatch, case, marked=marked, outside=outside)
    assert len(ran.cards) == 1 and ran.writes() == [], (ran.out, ran.sent)
    assert ran.out["ok"] is False and ran.out["decision"] == "stopped"
    yes = await _run(monkeypatch, case, marked=marked, outside=outside, answer=True)
    assert len(yes.cards) == 1 and yes.writes() == [case.write], yes.sent
    assert yes.out["decision"] == "approved"


@_asks
async def test_with_no_card_channel_nothing_leaves(monkeypatch, case) -> None:
    """No person is there, so the run gets a refusal in plain words."""
    ran = await _run(monkeypatch, case, channel=False)
    assert ran.writes() == [] and ran.out["decision"] == "no_card", ran.out
    assert st._FIRST_NO_CARD.strip() in ran.out["errors"][0]["message"]


@_asks
async def test_a_clear_run_and_the_switch_off_send_one_request(monkeypatch, case) -> None:
    """The one request is the write, also where no card can show. Off the switch, text from outside
    changes nothing either. Mutation K7 (no switch) -> red."""
    clear = await _run(monkeypatch, case, marked=False, channel=False)
    assert clear.cards == [] and [(m, p) for m, p, _b in clear.sent] == [case.write], clear.sent
    assert "decision" not in clear.out
    for orgs in ("", "org-b"):
        for outside in (False, True):
            ran = await _run(monkeypatch, case, orgs=orgs, outside=outside, channel=False)
            assert ran.cards == [] and ran.sent == clear.sent and ran.out == clear.out


@_asks
async def test_a_run_with_no_chat_holds_no_outside_text(monkeypatch, case) -> None:
    """The real reader gives clear for a run with no chat, so such a run acts as before."""
    ran = await _run(monkeypatch, case, marked=False, outside=None)
    assert ran.cards == [] and ran.writes() == [case.write], ran.out


@pytest.mark.parametrize(("case", "wanted", "cost"), [
    (_ASKS[0], ["Version: 2", "approval"], False),
    (_ASKS[1], ["Picture: a new logo", "Hint: «use a blue basket»"], True),
    (_ASKS[2], ["Picture: hero, banner", "Subject: «a busy building site»"], True)],
    ids=lambda v: v.name if isinstance(v, Case) else None)
async def test_the_card_names_the_app_the_act_and_the_cost(monkeypatch, case, wanted, cost) -> None:
    (shown,) = (await _run(monkeypatch, case)).cards
    text = shown["context"]
    assert "«Install visits»" in text and "Install visits" in shown["title"]
    assert all(part in text for part in wanted), text
    assert ("Cost: this picture costs credits." in text) is cost
    assert ("credits" in shown["detail"]) is cost


async def test_a_hidden_character_of_the_hint_counts_on_the_card(monkeypatch) -> None:
    case = Case("studio_logo", lambda: st.studio_logo(PID, "blue\u200b basket"), ("POST", ""), _OWN_APP)
    (shown,) = (await _run(monkeypatch, case)).cards
    assert "Hint: «blue basket»" in shown["context"]
    assert "Hidden characters: 1 in the hint" in shown["context"]


@pytest.mark.parametrize("call", [
    lambda: st.studio_request_approval("x", 1), lambda: st.studio_request_approval(PID, 0),
    lambda: st.studio_logo("x"), lambda: st.studio_logo(PID, "a" * 201),
    lambda: st.studio_image("x", "hero"), lambda: st.studio_image(PID, "No name"),
    lambda: st.studio_image(PID, "hero", "poster"),
    lambda: st.studio_image(PID, "hero", "banner", "a" * 201)])
async def test_a_wrong_argument_shows_no_card(monkeypatch, call) -> None:
    ran = await _run(monkeypatch, Case("bad", call, ("POST", ""), _OWN_APP))
    assert ran.cards == [] and ran.sent == [] and ran.out["ok"] is False


@_asks
@pytest.mark.parametrize("access", ["read", None])
async def test_an_app_that_is_not_mine_shows_no_card(monkeypatch, case, access) -> None:
    """A member who only opens the app, and an app that is not there, get the words of the route."""
    at = f"/studio/packages/{PID}"
    reads = {at: {"package": {"id": PID, "name": "Theirs", "access": access}}} if access else {}
    ran = await _run(monkeypatch, Case(case.name, case.call, case.write, reads))
    assert ran.cards == [] and ran.writes() == [] and ran.out["status"] == 404
    assert "Theirs" not in str(ran.out)


@_asks
@pytest.mark.parametrize("fault", [st._Reply(503, {"detail": "busy"}), st._Refused(st._FIRST_UNREAD)],
                         ids=["busy", "timeout"])
async def test_a_fault_of_the_app_read_says_so(monkeypatch, case, fault) -> None:
    """A read that fails is not an app that is not there. Mutation: give ``not_found`` for each
    failed read -> red."""
    reads = {f"/studio/packages/{PID}": fault}
    ran = await _run(monkeypatch, Case(case.name, case.call, case.write, reads))
    assert ran.cards == [] and ran.writes() == []
    assert ran.out["errors"][0]["message"] == st._FIRST_UNREAD
    assert ran.out.get("status") == (503 if isinstance(fault, st._Reply) else None)


@_asks
async def test_an_unreadable_state_with_no_card_channel_sends_nothing(monkeypatch, case) -> None:
    """Fail closed, and on purpose: the state is not known and no person can answer."""
    ran = await _run(monkeypatch, case, marked=False, outside=RuntimeError("no state"), channel=False)
    assert ran.writes() == [] and ran.out["decision"] == "no_card", ran.out


_CHILD = {"batch_thread": True, "sub_run": True, "member": ME, "session_id": "child",
          "deliver_to": {"session_id": "parent"}}


@_asks
@pytest.mark.parametrize(("binding", "asks"), [
    ({**_CHILD, "chat_marked": True}, True),
    ({**_CHILD, "chat_marked": False}, False),
    (_CHILD, False),                                      # no value is not a True
    ({"batch_thread": True, "chat_marked": True}, False),  # not a delegated run
    ({**_CHILD, "chat_marked": False, "no_egress": True}, False)])
async def test_a_delegated_run_follows_the_chat_of_its_parent(
        monkeypatch, case, binding, asks) -> None:
    """The real reader gives clear for the session of a child, so the bound fact of the parent
    decides. A child of a clear chat acts as before. Mutation: drop the bound fact -> red."""
    from acb_common import db

    monkeypatch.setattr(db, "current_tenant", lambda: ORG_A)
    ran = await _run(monkeypatch, case, marked=False, outside=None, binding=binding, channel=False)
    assert (ran.writes() == []) is asks, ran.sent
    assert (ran.out.get("decision") == "no_card") is asks, ran.out


@pytest.mark.parametrize(("listed", "wanted"), [(True, True), (False, False)])
async def test_the_fact_of_the_parent_needs_the_held_card_writes(monkeypatch, listed, wanted) -> None:
    """The switch needs ``HELD_CARD_WRITES_ORGS``: the run boundary binds the fact with it."""
    from orchestrator import _tool_injection as ti_mod

    monkeypatch.setattr(egress, "held_card_writes_on", lambda *_a, **_kw: listed)
    fact = await ti_mod._chat_marked({"session_id": "parent", egress.CHAT_MARK_KEY: True}, ORG_A)
    assert fact is wanted
    ran = await _run(monkeypatch, _ASKS[0], marked=False, binding={**_CHILD, "chat_marked": fact})
    assert len(ran.cards) == int(wanted)


# ── 4. The reads that set the mark ───────────────────────────────────────────

RID, REC = (str(uuid.UUID(int=n)) for n in (74, 75))
OTHER = "ben@stcard.test"
AT = f"/studio/packages/{PID}"
#: The three real shapes of a package answer, and an answer with no package.
_SHAPES: dict[str, tuple[dict[str, Any], bool]] = {
    "own draft": ({"id": PID, "name": "Mine", "status": "draft", "live_version": None,
                   "manifest": STORED}, False),
    "own live": ({"id": PID, "name": "Mine", "access": "owner", "live": True, "status": "live",
                  "version": 2, "live_version": 2, "manifest": STORED}, False),
    "another member": ({"id": PID, "name": "Theirs", "access": "viewer", "version": 2,
                        "manifest": STORED}, True),
    "no package": ({}, True),
}
_VIEWER = {"package": _SHAPES["another member"][0], "objects": []}
_MINE = {"package": _SHAPES["own live"][0], "objects": []}

_READS: dict[str, Callable[[], Any]] = {
    "package": lambda: st.studio_package_get(PID),
    "records": lambda: st.studio_record_list(PID, "visit"),
    "one record": lambda: st.studio_record_list(PID, "visit", open_record=REC),
    "totals": lambda: st.studio_record_list(PID, "visit", measures='[{"op": "count"}]'),
    "history": lambda: st.studio_record_list(PID, "visit", history_of=REC),
    "runs": lambda: st.studio_record_list(PID, "visit", runs_of=REC),
    "app read": lambda: st.studio_app_read(PID, "find"),
    "create": lambda: st.studio_record_create(PID, "visit", {"site": "x"}),
    "update": lambda: st.studio_record_update(PID, "visit", REC, {"site": "x"}),
    "delete": lambda: st.studio_record_delete(PID, "visit", REC),
    "pdf": lambda: st.studio_record_update(PID, "visit", REC, pdf_field="paper"),
}


def _reading(name: str, package: Any, **kw: Any) -> Case:
    return Case(name, _READS[name], ("", ""), {AT: package}, **kw)


def _open_modes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(st, "_record_sums", lambda: True)
    monkeypatch.setattr(st, "_chat_render", lambda: True)


@pytest.mark.parametrize("shape", _SHAPES)
@pytest.mark.parametrize("name", _READS)
async def test_a_read_of_an_app_of_another_member_marks_the_run(monkeypatch, name, shape) -> None:
    """Each door write answers 422 here, so the mark comes from the package read and stands before
    each return. Mutation K8 -> red."""
    _open_modes(monkeypatch)
    package, wanted = _SHAPES[shape]
    ran = await _run(monkeypatch, _reading(name, {"package": package, "objects": []}), marked=False)
    assert any(path.startswith(AT) for _m, path, _b in ran.sent), "non-vacuity: the package is read"
    assert ran.held is wanted, ran.out


@pytest.mark.parametrize("marked", [True, False])
@pytest.mark.parametrize("shape", ["own live", "another member"])
@pytest.mark.parametrize("verb", ["create", "update", "delete"])
async def test_a_record_write_sends_one_ask_and_saves_nothing(
        monkeypatch, verb, shape, marked) -> None:
    """The group ``door``. The gateway opens the card, so the tool adds none, and the first call
    of a write is always an ask. Mutation: send the write with no ask marker -> red."""
    manifest = {**STORED, "actions": [{"id": f"visit_{v}", "uses": f"object:visit.{v}"}
                                      for v in st.WRITE_VERBS]}
    done = st._Reply(202, {"request_id": RID, "state": "awaiting"})
    case = _reading(verb, {"package": {**_SHAPES[shape][0], "manifest": manifest}}, done=done)
    ran = await _run(monkeypatch, case, marked=marked, answer=True)
    posts = [path for method, path, _body in ran.sent if method != "GET"]
    assert posts == [f"/studio/apps/{PID}/actions/visit_{verb}?ask=1"], ran.out
    assert ran.out["saved"] is False and ran.out["request_id"] == RID and ran.cards == []


@pytest.mark.parametrize("name", _READS)
async def test_a_failed_read_gives_no_text_and_no_mark(monkeypatch, name) -> None:
    _open_modes(monkeypatch)
    ran = await _run(monkeypatch, _reading(name, st._Reply(404, {})), marked=False)
    assert ran.held is False and ran.out["ok"] is False


async def test_the_refusal_with_the_rules_of_an_app_marks_the_run(monkeypatch) -> None:
    """With the index on, the rules of the app can come first, in a refusal."""
    from acb_common import studio_manifest

    monkeypatch.setattr(studio_manifest, "skill_rules", lambda _m: "Read the visits first.")
    monkeypatch.setattr(studio_manifest, "skill_reads", lambda _m: ["other"])
    for package, wanted in ((_VIEWER, True), (_MINE, False)):
        ran = await _run(monkeypatch, _reading("records", package, index=True), marked=False)
        assert ran.out["rules_first"] is True and ran.held is wanted


async def test_the_list_of_apps_marks_for_an_app_of_another_member(monkeypatch) -> None:
    """Own rows mark nothing. An installed app marks, and so does a row of the organization list
    that the member does not own. The owner compares in lower case. An unknown owner marks."""
    mine = {"id": PID, "name": "Mine", "status": "live"}
    for found, scope, wanted in (
            ({"packages": [mine]}, "", False),
            ({"packages": [mine], "installed": []}, "", False),
            ({"packages": [mine], "installed": [{"id": SID, "name": "Theirs"}]}, "", True),
            ({"admin": True, "packages": [{**mine, "owner_email": ME.upper()}]}, "org", False),
            ({"admin": True, "packages": [{**mine, "owner_email": ME},
                                          {**mine, "owner_email": OTHER}]}, "org", True),
            ({"admin": True, "packages": [mine]}, "org", True),
            ({"packages": [mine]}, "org", False)):
        case = Case("list", lambda scope=scope: st.studio_package_get(scope=scope), ("", ""),
                    {"/studio/packages": found})
        ran = await _run(monkeypatch, case, marked=False)
        assert ran.out["ok"] and ran.held is wanted, (found, scope)


async def test_a_read_of_an_own_version_sets_no_mark(monkeypatch) -> None:
    """The version route answers the owner only. The draft beside it decides, as for each read."""
    version = {"version": {"version": 2, "manifest": STORED}}
    for package, wanted in ((_MINE, False), (_VIEWER, True)):
        case = Case("version", lambda: st.studio_package_get(PID, version=2), ("", ""),
                    {f"{AT}/versions/2": version, AT: package})
        ran = await _run(monkeypatch, case, marked=False)
        assert ran.out["ok"] and ran.held is wanted


async def _read_and_ask() -> Any:
    await st.studio_package_get(PID)
    return await st.studio_connection_ask(PID, "github")


@pytest.mark.parametrize(("package", "orgs", "cards"), [
    (_VIEWER, ORG_A, 1), (_VIEWER, "", 0), (_VIEWER, "org-b", 0), (_MINE, ORG_A, 0)])
async def test_a_write_after_the_read_asks(monkeypatch, package, orgs, cards) -> None:
    case = Case("both", _read_and_ask, ("", ""), {AT: package})
    ran = await _run(monkeypatch, case, marked=False, orgs=orgs)
    assert len(ran.cards) == cards and len(ran.writes()) == 1 - cards, ran.out


# ── 4b. The resend of a request, by its id alone ─────────────────────────────


def _request(package: Any, verb: str = "update", **kw: Any) -> Case:
    record = {"record": {"id": REC, "data": {"site": "Pune"}}}
    done = st._Reply(200, {"deleted": True, "id": REC} if verb == "delete" else record)
    call = {"path": f"/studio/apps/{PID}/actions/edit", "method": "POST",
            "query": [["uses", f"object:visit.{verb}"]]}
    return Case("resend", lambda: getattr(st, f"studio_record_{verb}")(request_id=RID),
                ("POST", f"/studio/apps/{PID}/actions/edit"),
                {f"/agent-access/requests/{RID}": {"source": "studio", "request_id": RID,
                                                   "subject": PID, "call": call}, AT: package},
                done=done, **kw)


def _reads_of(ran: Ran) -> int:
    return sum(m == "GET" and path.startswith(AT) for m, path, _b in ran.sent)


@pytest.mark.parametrize("index", [False, True])
@pytest.mark.parametrize(("package", "wanted"), [
    (_VIEWER, True), (_MINE, False), (st._Reply(503, {}), True), (st._Refused("down"), True)],
    ids=["another member", "mine", "busy", "down"])
async def test_a_resend_by_its_id_finds_the_owner_with_one_read(
        monkeypatch, package, wanted, index) -> None:
    """The answer holds a record and no package was read. One read finds the owner, and a read that
    fails marks. With the index on, the read of the rules is that read. Mutation K9 -> red."""
    ran = await _run(monkeypatch, _request(package, index=index), marked=False)
    assert ran.out["saved"] is True and ran.held is wanted, ran.out
    assert _reads_of(ran) == 1, ran.sent
    failed = not isinstance(package, dict)
    assert ("record" in ran.out) is not (index and failed)


@pytest.mark.parametrize("orgs", ["", "org-b"])
async def test_with_the_switch_off_a_resend_sends_no_other_read(monkeypatch, orgs) -> None:
    ran = await _run(monkeypatch, _request(_VIEWER), marked=False, orgs=orgs)
    assert [m for m, _p, _b in ran.sent] == ["GET", "POST"] and _reads_of(ran) == 0
    assert ran.out["saved"] is True and "Pune" in ran.out["record"]


async def test_a_resend_with_no_value_of_the_app_reads_nothing_more(monkeypatch) -> None:
    ran = await _run(monkeypatch, _request(_VIEWER, "delete"), marked=False)
    assert ran.out["saved"] is True and _reads_of(ran) == 0 and ran.held is False


async def test_a_resend_that_names_its_app_has_its_read_already(monkeypatch) -> None:
    package = {"package": {**_VIEWER["package"], "manifest": {
        **STORED, "actions": [*STORED["actions"], {"id": "edit", "uses": "object:visit.update"}]}}}
    base = _request(package)
    case = Case(base.name, lambda: st.studio_record_update(PID, "visit", request_id=RID),
                base.write, base.reads, done=base.done)
    ran = await _run(monkeypatch, case, marked=False)
    assert ran.out["saved"] is True and _reads_of(ran) == 1 and ran.held is True


_RULE = st._Reply(422, {"detail": {"code": "rule_failed", "message": "Call the office first."}})


@pytest.mark.parametrize(("package", "wanted"), [
    (_VIEWER, True), (_MINE, False), (st._Reply(503, {}), True), (st._Refused("down"), True)],
    ids=["another member", "mine", "busy", "down"])
async def test_a_refused_resend_with_the_words_of_a_rule_marks_by_the_owner(
        monkeypatch, package, wanted) -> None:
    """The owner of the app wrote the message of the rule, and the answer holds it."""
    case = replace(_request(package), done=_RULE)
    ran = await _run(monkeypatch, case, marked=False)
    assert ran.out["saved"] is False and "Call the office" in str(ran.out)
    assert ran.held is wanted and _reads_of(ran) == 1, ran.sent
    for orgs in ("", "org-b"):
        off = await _run(monkeypatch, case, marked=False, orgs=orgs)
        assert off.out == ran.out and _reads_of(off) == 0 and off.held is False


async def test_a_refusal_with_no_message_reads_nothing_more(monkeypatch) -> None:
    case = replace(_request(_VIEWER), done=st._Reply(422, {"detail": {"code": "rule_failed"}}))
    ran = await _run(monkeypatch, case, marked=False)
    assert _reads_of(ran) == 0 and ran.held is False


@pytest.mark.parametrize(("package", "wanted"), [
    (_VIEWER, True), (_MINE, False), (st._Reply(503, {}), True)], ids=["other", "mine", "busy"])
async def test_the_read_of_the_words_of_a_viewer_serves_the_mark_too(
        monkeypatch, package, wanted) -> None:
    """With the roles on, a code of ``_VIEWER_DOOR`` reads the package already. One read serves both."""
    monkeypatch.setattr(st, "_app_roles", lambda: True)
    code = sorted(st._VIEWER_DOOR)[0]
    done = st._Reply(409, {"detail": {"code": code, "message": "Call the office first."}})
    ran = await _run(monkeypatch, replace(_request(package), done=done), marked=False)
    assert ran.held is wanted and _reads_of(ran) == 1, ran.sent


# ── 4c. The lists and the cards that name an app or a skill ──────────────────


async def test_the_list_of_approvals_marks_when_it_holds_a_row(
        approval_world, monkeypatch) -> None:  # noqa: F811
    _on(monkeypatch, ORG_A)
    pid = approval_world.store.pid
    for asked, wanted in ((False, False), (True, True)):
        if asked:
            approval_world.as_(approval_tools.OWEN)
            assert (await st.studio_request_approval(pid, 1))["ok"]
        approval_world.as_(approval_tools.ADA)
        with artifact_context_scope():
            derive_artifact_context(**sat.run_binding({}))
            out = await st.studio_list_approvals()
            assert out["ok"] and out["count"] == int(asked)
            assert sat.holds_shared_app_text() is wanted


@pytest.mark.parametrize(("package", "wanted"), [(_VIEWER, True), (_MINE, False)])
async def test_an_app_that_names_the_member_marks_when_another_member_owns_it(
        monkeypatch, package, wanted) -> None:
    """The list of approvals also names each app that asks to run as the member. The consent and the
    withdraw show that name too."""
    row = {"package_id": PID, "scope": "org", "run_as": ME, "set_by": OTHER, "set_at": None,
           "consented": False, "declined": False}
    reads = {"/studio/run-as/consent": {"items": [row]}, "/studio/approvals": {"approvals": []},
             AT: package}
    for call in (st.studio_list_approvals,
                 lambda: st.studio_install_package(PID, "org", "consent"),
                 lambda: st.studio_install_package(PID, "org", "withdraw")):
        ran = await _run(monkeypatch, Case("run as", call, ("", ""), reads), marked=False)
        assert ran.writes() == [] and ran.held is wanted, ran.out


@pytest.mark.parametrize(("tool", "who_asks", "answer", "wanted"), [
    ("studio_approve", "ADA", False, True), ("studio_reject", "ADA", False, True),
    ("studio_reject", "ADA", True, False), ("studio_reject", "OWEN", False, False)])
async def test_a_card_of_an_approval_that_ends_with_no_yes_marks(
        approval_world, monkeypatch, tool, who_asks, answer, wanted) -> None:  # noqa: F811
    """The answer then gives the rows of the card, with the name and the owner of the app. After
    ``approved`` it gives none."""
    pid = approval_world.store.pid
    assert (await st.studio_request_approval(pid, 1))["ok"]
    _on(monkeypatch, ORG_A)
    approval_world.as_(getattr(approval_tools, who_asks))
    approval_world.card.answer = answer
    with artifact_context_scope():
        derive_artifact_context(**sat.run_binding({}))
        out = await getattr(st, tool)(pid, 1)
        assert out["ok"] is answer and sat.holds_shared_app_text() is wanted, out


async def test_an_install_card_marks_for_an_app_of_another_member_only(
        install_world, monkeypatch) -> None:  # noqa: F811
    """The routes answer the owner only. An answer of another shape marks when it holds the card."""
    _on(monkeypatch, ORG_A)
    install_world.card.answer = False
    status, data = install_world.gw.package
    theirs = {k: v for k, v in data["package"].items() if k != "status"} | {"access": "viewer"}
    for package, wanted in ((data["package"], False), (theirs, True)):
        install_world.gw.package = (status, {**data, "package": package})
        with artifact_context_scope():
            derive_artifact_context(**sat.run_binding({}))
            out = await st.studio_install_package(install_tool.PID, "org")
            assert out["decision"] == "stopped" and sat.holds_shared_app_text() is wanted


async def test_a_share_card_of_an_own_app_sets_no_mark(
        people_gw, card, monkeypatch) -> None:  # noqa: F811
    """It names people, and no app or skill of them."""
    _on(monkeypatch, ORG_A)
    card.answer = False
    with artifact_context_scope():
        derive_artifact_context(**sat.run_binding({}))
        out = await st.studio_app_people(people_tool.PID, "share", ["Ana"])
        assert out["decision"] == "stopped" and sat.holds_shared_app_text() is False


def _shared_row(owner: str | None, **over: Any) -> dict[str, Any]:
    return {"skill_id": SID, "name": "Quotes", "owner_email": owner, "shared_version": 1,
            "share_state": "approved", "share_version": 1, **over}


@pytest.mark.parametrize(("owners", "wanted"), [
    ([], False), ([ME.upper()], False), ([ME, OTHER], True), ([None], True)])
async def test_the_list_of_shared_skills_marks_for_another_owner(
        monkeypatch, owners, wanted) -> None:
    case = Case("shared", lambda: st.studio_skill_share(act="shared"), ("", ""),
                {"/studio/skill-shares": {"shares": [_shared_row(o) for o in owners]}})
    ran = await _run(monkeypatch, case, marked=False)
    assert ran.out["ok"] and len(ran.out["shares"]) == len(owners) and ran.held is wanted


@pytest.mark.parametrize(("act", "owner", "answer", "channel", "wanted"), [
    ("reject", OTHER, False, True, True), ("approve", OTHER, False, True, True),
    ("reject", OTHER, False, False, False),  # no card: the answer gives no text of the skill
    ("reject", OTHER, True, True, False), ("reject", ME, False, True, False),
    ("unshare", OTHER, False, True, True), ("unshare", OTHER, False, False, True),
    ("unshare", ME, False, True, False), ("unshare", OTHER, True, True, False)])
async def test_a_card_of_a_share_that_ends_with_no_yes_marks(
        monkeypatch, act, owner, answer, channel, wanted) -> None:
    row = _shared_row(owner, version=2, requested_by=owner, content_hash="c" * 64,
                      body=_SKILL["version"]["body"])
    case = Case("share", lambda: st.studio_skill_share(SID, act), ("", ""),
                {"/studio/skill-shares": {"shares": [row]}})
    ran = await _run(monkeypatch, case, marked=False, answer=answer, channel=channel)
    assert len(ran.cards) == 1 and ran.held is wanted, ran.out


# ── 5. The tools of each app in the scope of the turn ────────────────────────

_CREATE_ONLY = frozenset({"studio_record_list", "studio_record_create"})


def _scope(tools: Any) -> dict[str, Any]:
    return {sp.APP_SCOPE_KEY: {PID: tools}}


def test_with_the_switch_on_the_scope_holds_the_tools_of_each_app(monkeypatch) -> None:
    """The scope names the tools that the member may use in each app. Mutation K10 -> red. On the
    base each write of a named app passes."""
    _on(monkeypatch, ORG_A)
    args = {"package_id": PID.upper()}
    for tools in (_CREATE_ONLY, set(_CREATE_ONLY), tuple(_CREATE_ONLY), list(_CREATE_ONLY)):
        assert tp.app_scope_refusal("studio_record_create", args, _scope(tools)) is None
        for other in ("studio_record_update", "studio_record_delete"):
            assert tp.app_scope_refusal(other, args, _scope(tools)) == tp.APP_SCOPE_TOOL_REFUSED
    for write in st.STUDIO_RECORD_WRITES:
        full = _scope(frozenset(sp.OBJECT_VERB_TOOLS.values()))
        assert tp.app_scope_refusal(write, args, full) is None
        assert tp.app_scope_refusal(write, args, _scope(sp.VIEWER_TOOLS)) == tp.APP_SCOPE_TOOL_REFUSED


@pytest.mark.parametrize("value", [None, True, 3, "studio_record_create", object()])
def test_a_scope_value_of_another_shape_is_refused(monkeypatch, value) -> None:
    _on(monkeypatch, ORG_A)
    assert tp.app_scope_refusal(
        "studio_record_create", {"package_id": PID}, _scope(value)) == tp.APP_SCOPE_TOOL_REFUSED


def test_a_resend_a_read_and_an_unnamed_app_keep_their_answer(monkeypatch) -> None:
    _on(monkeypatch, ORG_A)
    scope = _scope(_CREATE_ONLY)
    assert tp.app_scope_refusal(
        "studio_record_update", {"package_id": PID, "request_id": RID}, scope) is None
    assert tp.app_scope_refusal("studio_record_list", {"package_id": PID}, scope) is None
    assert tp.app_scope_refusal("studio_record_update", {"package_id": PID}, {}) is None
    assert tp.app_scope_refusal(
        "studio_record_create", {"package_id": SID}, scope) == tp.APP_SCOPE_REFUSED


@pytest.mark.parametrize("orgs", ["", "org-b"])
def test_with_the_switch_off_the_scope_holds_the_package_alone(monkeypatch, orgs) -> None:
    _on(monkeypatch, ORG_A, orgs)
    for value in (_CREATE_ONLY, None):
        assert tp.app_scope_refusal("studio_record_update", {"package_id": PID}, _scope(value)) is None
    assert tp.app_scope_refusal(
        "studio_record_update", {"package_id": SID}, _scope(_CREATE_ONLY)) == tp.APP_SCOPE_REFUSED


# ── 4d. The saved views, the end date and the delete of an app ───────────────

VID = str(uuid.UUID(int=76))
_VIEWS = f"{AT}/views"


def _saved_view(mine: Any, **over: Any) -> dict[str, Any]:
    view = {"id": VID, "object": "visit", "name": "Open visits", "shared": True, "mine": mine,
            "spec": {"filter": [{"field": "site", "op": "eq", "value": "Pune"}]},
            "position": 0, "dropped": 0, "updated_at": "2026-12-30T08:00:00+00:00", **over}
    return {k: v for k, v in view.items() if v is not None}


@pytest.mark.parametrize(("mine", "limit", "wanted"), [
    ([], 0, False), ([True], 0, False), ([True, False], 0, True), ([True, None], 0, True),
    ([True, False], 1, False)])
async def test_the_list_of_views_marks_for_a_view_of_another_member(
        monkeypatch, mine, limit, wanted) -> None:
    """Only a row that the answer shows counts. The list sends no other read."""
    views = [_saved_view(m, name=f"View {i}") for i, m in enumerate(mine)]
    case = Case("views", lambda: st.studio_view_manage("list", PID, "visit", limit=limit), ("", ""),
                {_VIEWS: {"views": views}})
    ran = await _run(monkeypatch, case, marked=False)
    assert ran.out["ok"] and len(ran.sent) == 1 and ran.held is wanted, ran.out


@pytest.mark.parametrize("op", ["update", "delete"])
@pytest.mark.parametrize("mine", [True, False])
async def test_a_view_card_that_ends_with_no_yes_marks(monkeypatch, op, mine) -> None:
    kw = {"name": "Late visits"} if op == "update" else {}
    case = Case("view", lambda: st.studio_view_manage(op, PID, "visit", view_id=VID, **kw), ("", ""),
                {_VIEWS: {"views": [_saved_view(mine)]}, AT: _MINE})
    ran = await _run(monkeypatch, case, marked=False)
    assert len(ran.cards) == 1 and "card" in ran.out and ran.held is not mine, ran.out


@pytest.mark.parametrize("op", ["update", "delete"])
async def test_a_hidden_name_of_a_view_stops_a_rename_and_not_a_delete(monkeypatch, op) -> None:
    kw = {"name": "Late visits"} if op == "update" else {}
    case = Case("view", lambda: st.studio_view_manage(op, PID, "visit", view_id=VID, **kw), ("", ""),
                {_VIEWS: {"views": [_saved_view(True, name=f"Open visits{_TAG}")]}, AT: _MINE})
    ran = await _run(monkeypatch, case)
    assert len(ran.cards) == int(op == "delete") and ran.writes() == [], ran.out
    assert (st._SHARED_SMUGGLED.format(what="name") in str(ran.out)) is (op == "update"), ran.out


@pytest.mark.parametrize(("package", "wanted"), [
    (_VIEWER, True), (_MINE, False), (st._Reply(404, {}), True)], ids=["other", "mine", "no owner"])
async def test_a_delete_card_that_ends_with_no_yes_marks_by_the_owner(
        monkeypatch, package, wanted) -> None:
    """The preview names no owner, so one read finds it. A read that fails marks."""
    base = next(c for c in _ALWAYS if c.name == "studio_delete_package")
    case = replace(base, reads={**base.reads, AT: package})
    ran = await _run(monkeypatch, case, marked=False)
    assert len(ran.cards) == 1 and _reads_of(ran) == 2 and ran.held is wanted, ran.sent
    off = await _run(monkeypatch, case, marked=False, orgs="")
    assert _reads_of(off) == 1 and off.held is False, off.sent


@pytest.mark.parametrize(("package", "wanted"), [(_VIEWER, True), (_MINE, False)])
async def test_the_card_of_the_end_date_marks_by_the_owner(monkeypatch, package, wanted) -> None:
    base = _BY_NAME["studio_delete_package:keep"]
    case = replace(base, reads={**base.reads, AT: package})
    ran = await _run(monkeypatch, case, marked=False, chat=True)
    assert len(ran.cards) == 1 and ran.held is wanted, ran.out


async def test_a_write_in_an_app_past_the_cap_gets_the_words_of_both_ways(
        role_ti, monkeypatch) -> None:  # noqa: F811
    """A turn reads the rights of the first apps only. So the last named app keeps the read tool, and
    a write there is refused. A turn that names it alone takes the write."""
    ids = [str(uuid.UUID(int=n)) for n in range(91, 91 + tp.MAX_PACKS + 1)]
    names = ("alder log", "birch log", "cedar log", "hazel log")
    assert len(names) == len(ids) == 4
    role_ti._viewer_rows.extend(
        _viewer_row(package_id=i, name=n.title()) for i, n in zip(ids, names, strict=True))
    create = "studio_record_create"

    async def answers(words: str) -> dict[str, Any]:
        applied, _agent = await _app_apply(monkeypatch, words, read=True)
        scope = applied.context()
        return {i: tp.app_scope_refusal(create, {"package_id": i}, scope)
                for i in scope[sp.APP_SCOPE_KEY]}

    _on(monkeypatch, ORG_A)
    many = await answers("add a visit to the " + " and the ".join(names))
    assert set(many) == set(ids)
    (late,) = [i for i, said in many.items() if said is not None]
    assert many[late] == tp.APP_SCOPE_TOOL_REFUSED and "names only this app" in many[late]
    alone = await answers("add a visit to the " + names[ids.index(late)])
    assert alone == {late: None}


# ── 6. The card shows each word, or no card shows ────────────────────────────

_TAG = chr(0xE0041)  # a character that shows nothing


def _offer(size: int) -> Case:
    text = ("Read it. " * size)[:size - 1] + "x"
    return Case("offer", lambda: st.studio_skill_save("Offers", "Use this for offers.", text),
                ("POST", "/studio/skills"))


async def _most(monkeypatch: pytest.MonkeyPatch) -> int:
    """The longest instructions of :func:`_offer` that one card shows whole."""
    (shown,) = (await _run(monkeypatch, _offer(100))).cards
    return 100 + CARD_CLIP - len(shown["context"])


async def test_a_text_at_the_limit_shows_and_one_more_letter_sends_nothing(monkeypatch) -> None:
    """Mutation K11 -> a cut card shows -> red."""
    most = await _most(monkeypatch)
    fits = await _run(monkeypatch, _offer(most))
    (shown,) = fits.cards
    assert len(shown["context"]) == CARD_CLIP and CUT_MARK not in shown["context"]
    over = await _run(monkeypatch, _offer(most + 1), answer=True)
    assert over.cards == [] and over.writes() == [], over.sent
    assert over.out["ok"] is False
    assert st._SHARED_CUT.format(what="instructions") in str(over.out), over.out


@pytest.mark.parametrize(("marked", "orgs"), [(False, ORG_A), (True, ""), (True, "org-b")])
async def test_with_no_mark_or_no_switch_a_long_skill_saves_as_before(
        monkeypatch, marked, orgs) -> None:
    case = _offer(await _most(monkeypatch) + 1)
    ran = await _run(monkeypatch, case, marked=marked, orgs=orgs)
    assert ran.cards == [] and ran.writes() == [case.write], ran.out


@pytest.mark.parametrize("marked", [False, True])
async def test_the_words_of_outside_mail_win_for_a_long_text(monkeypatch, marked) -> None:
    case = _offer(await _most(monkeypatch) + 1)
    ran = await _run(monkeypatch, case, marked=marked, chat=True)
    assert ran.cards == [] and ran.writes() == []
    assert "Shorten instructions" in str(ran.out) and "the other member" not in str(ran.out)


async def test_a_cut_reads_the_switch_once_for_each_decision(monkeypatch) -> None:
    """One read says that the save asks, and one says that its card must show each word."""
    from acb_common import studio_flags

    case, reads = _offer(await _most(monkeypatch) + 1), []
    monkeypatch.setattr(studio_flags, "shared_text_ask_on", lambda org: reads.append(org) or True)
    ran = await _run(monkeypatch, case)
    assert ran.cards == [] and reads == [ORG_A] * 2


def _ask_of(body: dict[str, Any]) -> dict[str, Any]:
    return _shared_row(OTHER, version=2, requested_by=OTHER, content_hash="c" * 64, body=body,
                       share_state="pending")


def _share_case(act: str, body: dict[str, Any], *, listed: bool = False) -> Case:
    async def call() -> Any:
        if listed:
            assert (await st.studio_skill_share(act="shared"))["ok"]
        return await st.studio_skill_share(SID, act)

    return Case("decide", call, ("POST", f"/studio/skills/{SID}/versions/2/share/{act}"),
                {"/studio/skill-shares": {"shares": [_ask_of(body)]}})


_LONG = {"description": "Use this for quotes.", "instructions": "Read it. " * 700, "actions": []}
_HIDDEN = {"description": "Use this for quotes.", "instructions": f"Read the list.{_TAG}",
           "actions": []}


async def test_hidden_characters_show_no_card_in_a_marked_run(monkeypatch) -> None:
    """Mutation K11 -> red. With no mark, or with the switch off, the card gives their count."""
    case = _share_case("approve", _HIDDEN)
    ran = await _run(monkeypatch, case, answer=True)
    assert ran.cards == [] and ran.writes() == [], ran.sent
    assert st._SHARED_SMUGGLED.format(what="instructions") in str(ran.out)
    for kw in ({"marked": False}, {"orgs": ""}, {"orgs": "org-b"}):
        (shown,) = (await _run(monkeypatch, case, **kw)).cards
        assert "Hidden characters: 1 in the instructions" in shown["context"]
    both = await _run(monkeypatch, case, chat=True)
    assert both.cards == []
    assert st._in_words(st._SMUGGLED).format(what="instructions") in str(both.out)


@pytest.mark.parametrize("body", [_LONG, _HIDDEN], ids=["long", "hidden"])
async def test_a_holder_can_reject_each_share_in_a_marked_run(monkeypatch, body) -> None:
    """The list of the asks marks the run, and the reject still shows its card. The card says that
    it is cut, or it gives the count. Mutation K12 -> no card -> red. In a chat that read outside
    mail the reject is refused, as before."""
    case = _share_case("reject", body, listed=True)
    ran = await _run(monkeypatch, case, marked=False, answer=True)
    (shown,) = ran.cards
    assert ran.held is True and ran.writes() == [case.write], ran.out
    assert (CUT_MARK if body is _LONG else "Hidden characters: 1") in shown["context"]
    mail = await _run(monkeypatch, case, answer=True, chat=True)
    assert mail.cards == [] and mail.writes() == []


@pytest.mark.parametrize("marked", [False, True])
async def test_an_approve_of_a_long_share_keeps_its_words(monkeypatch, marked) -> None:
    """It is refused in each chat. A new message does not change that, so the words do not say so."""
    ran = await _run(monkeypatch, _share_case("approve", _LONG), marked=marked, answer=True)
    assert ran.cards == [] and ran.writes() == [] and st._SHARE_WHOLE in str(ran.out)


@pytest.mark.parametrize("notes", ["Note. " * 333, "Long notes. " * 400], ids=["cap", "cut"])
async def test_the_publish_by_plan_follows_the_chat_alone(
        package_gw, card, monkeypatch, notes) -> None:  # noqa: F811
    """``_held_publish`` runs for a delegated run and for a chat with an unknown state. The mark adds
    no refusal there. The second case raises both limits of the notes, of the tool and of the store,
    to reach a cut. Mutation K12 -> red."""
    async def yes(*_a: Any, **_kw: Any) -> bool:
        return True

    async def no(*_a: Any, **_kw: Any) -> bool:
        return False

    monkeypatch.setattr(egress, "write_must_show_card", yes)
    monkeypatch.setattr(egress, "chat_is_held", no)
    monkeypatch.setattr(st, "_STORE_NOTES_CHARS", 10_000)
    monkeypatch.setattr(package_tools.store, "MAX_NOTES_CHARS", 10_000)
    _on(monkeypatch, package_tools.ORG)
    with artifact_context_scope():
        _marked_run()
        assert (await st.studio_plan(STORED))["decision"] == "approved"
        saved = await st.studio_save(STORED)
        done = await st.studio_publish(saved["package_id"], notes)
    assert done["ok"] and done["version"] == 1, done
    assert (CUT_MARK in card.shown[-1]["context"]) is notes.startswith("Long")


def _at_the_caps() -> dict[str, Any]:
    """A manifest that fills each line of its outline."""
    def names(prefix: str) -> list[str]:
        return [f"{prefix}{n:03d}{'x' * 16}" for n in range(60)]

    return {**STORED, "name": "N" * 200,
            "objects": [{"name": n, "fields": [{"key": "site", "type": "text"}]} for n in names("o")],
            "actions": [{"id": n, "uses": f"object:{n}.list"} for n in names("a")],
            "views": [{"id": n} for n in names("v")],
            "pages": [{"id": n * 4} for n in names("p")],
            "nav": [{"rows": [{"count": True}] * 9}] * 9,
            "workflows": [{"id": n} for n in names("w")],
            "skill": {"actions": names("s")}, "connections": names("c")}


@pytest.mark.parametrize("held_chat", [False, True])
@pytest.mark.parametrize("how", ["create", "replace"])
async def test_the_save_card_of_an_app_at_the_caps_of_its_outline_fits(
        monkeypatch, how, held_chat) -> None:
    """Each line of the outline has a cap, so the card fits and the mark never refuses an app for its
    size. The checks of the manifest are out of this test, because no valid app fills each line."""
    doc = _at_the_caps()
    many = [(f"object{n:03d}", f"role{n:03d}", f"field{n:03d}") for n in range(60)]

    async def no_problem(*_a: Any, **_kw: Any) -> None:
        return None

    monkeypatch.setattr(st, "_structure_problem", no_problem)
    monkeypatch.setattr(st, "raw_readers", lambda *_a, **_kw: many)
    monkeypatch.setattr(st, "raw_more_roles", lambda *_a, **_kw: {("object000", "field000")})
    call = ((lambda: st._held_create(doc)) if how == "create"
            else (lambda: st._save_draft(PID, doc, manifest_hash(STORED))))
    case = Case(how, call, ("", ""), {"/studio/packages": {"packages": []}, AT: _APP})
    ran = await _run(monkeypatch, case, chat=held_chat)
    (shown,) = ran.cards
    assert ran.writes() == [] and CUT_MARK not in shown["context"]
    assert 2_800 < len(shown["context"]) <= CARD_CLIP, len(shown["context"])
    assert shown["context"].count(" more") >= 7, "non-vacuity: the lines are full"


# ── 7. The company search ────────────────────────────────────────────────────


def _hit(**over: Any) -> dict[str, Any]:
    return {"app": "studio", "kind": "studio", "id": f"{PID}/visit/r1", "title": "Visit one",
            "hint": "Visits", "snippet": "Pune", "href": "/apps/x", "when": None, "stamp": None,
            **over}


#: The hits of one answer, and the mark after it.
_HITS: dict[str, tuple[list[dict[str, Any]], bool]] = {
    "another member": ([_hit(other_member=False), _hit(other_member=True)], True),
    "no key": ([_hit()], True),
    "another shape": ([_hit(other_member="no")], True),
    "own": ([_hit(other_member=False)], False),
    "another source": ([_hit(app="crm", kind="deal", id="d1"),
                        _hit(app="crm", kind="deal", id="d2", other_member=True)], False),
    "nothing": ([], False),
}
#: Each path of the two tools, with the place of the hits in the answer of the gateway.
_SEARCHES: dict[str, tuple[Callable[[], Any], Callable[[Any], dict[str, Any]]]] = {
    "search": (lambda: company.search_company("visit"), lambda hits: {"hits": hits}),
    "dated": (lambda: company.search_company_dated("visit"), lambda hits: {"hits": hits}),
    "dated since": (lambda: company.search_company_dated("visit", after="2026-12-01"),
                    lambda hits: {"hits": hits}),
    "related": (lambda: company.search_company_dated("visit"),
                lambda hits: {"hits": [], "related": hits}),
    "name": (lambda: company.resolve_name("Asha"),
             lambda hits: {"rows": hits, "verdict": "one"}),
    "card": (lambda: company.resolve_name_card("Asha", card=True),
             lambda hits: {"rows": [], "verdict": "one", "card": {
                 "of": "company:1", "related": hits, "loaded": True}}),
}


def _company(monkeypatch: pytest.MonkeyPatch, body: Any) -> None:
    """The gateway of the company search answers *body*. No team chat is looked at."""
    import contextlib

    async def get(*_a: Any, **_kw: Any) -> Any:
        return body

    async def add(text: str, **_kw: Any) -> str:
        return text

    @contextlib.asynccontextmanager
    async def look(*_a: Any, **_kw: Any) -> Any:
        yield SimpleNamespace(add=add)

    monkeypatch.setattr(company, "_get", get)
    monkeypatch.setattr(company, "_names_get", get)
    monkeypatch.setattr(company, "_names_headers", dict)
    monkeypatch.setattr(company, "_with_current_chat", dict)
    monkeypatch.setattr(company, "_close_profile_writes", lambda: None)
    monkeypatch.setattr(company, "_team_chat_look", look)


@pytest.mark.parametrize("hits", _HITS)
@pytest.mark.parametrize("path", _SEARCHES)
async def test_a_studio_hit_of_another_member_marks_the_run(monkeypatch, path, hits) -> None:
    """Mutation K13 -> red."""
    call, shape = _SEARCHES[path]
    found, wanted = _HITS[hits]
    _company(monkeypatch, shape(found))
    with artifact_context_scope():
        bind_artifact_context(run_id="r", **sat.run_binding({}))
        text = await call()
        assert sat.holds_shared_app_text() is wanted, text
    assert "other_member" not in text


async def test_a_trace_holds_no_record_and_sets_no_mark(monkeypatch) -> None:
    _company(monkeypatch, {"hits": [_hit(other_member=True)], "trace": {"rungs": []}})
    with artifact_context_scope():
        bind_artifact_context(run_id="r", **sat.run_binding({}))
        text = await company.search_company_dated("visit", explain=True)
        assert text.startswith(company.TRACE_HEADER) and sat.holds_shared_app_text() is False


@pytest.mark.parametrize("value", [True, False])
def test_the_key_does_not_change_the_text(value) -> None:
    for dated in (False, True):
        assert company.format_answer({"hits": [_hit(other_member=value)]}, dated=dated) == (
            company.format_answer({"hits": [_hit()]}, dated=dated))


@pytest.mark.parametrize(("other", "orgs", "cards"), [
    (True, ORG_A, 1), (False, ORG_A, 0), (True, "", 0), (True, "org-b", 0)])
async def test_a_search_and_then_a_save(monkeypatch, other, orgs, cards) -> None:
    """A search of own apps and then a save shows no card."""
    _company(monkeypatch, {"hits": [_hit(other_member=other)]})
    save = _BY_NAME["studio_save:create"]

    async def both() -> Any:
        assert "Visit one" in await company.search_company("visit")
        return await save.call()

    ran = await _run(monkeypatch, replace(save, call=both), marked=False, orgs=orgs)
    assert len(ran.cards) == cards and len(ran.writes()) == 1 - cards, ran.out


@pytest.mark.parametrize("viewer", [True, False])
def test_each_studio_hit_of_the_gateway_says_who_owns_the_app(viewer) -> None:
    """One builder makes the hit of the search by words and of the search by meaning. A record that
    says ``other_member`` changes nothing. Mutation K14 -> red."""
    from gateway.retrieval import sources
    from gateway.studio import search

    package = SimpleNamespace(id=PID, name="Visits", manifest=STORED)
    record = SimpleNamespace(id="r1", updated_at=None,
                             data={"site": "Pune", "other_member": not viewer})
    found = search._found(package, SimpleNamespace(name="visit"), record, ["site"], org=None,
                          is_viewer=viewer)
    assert sources._studio_hit(found).as_dict()["other_member"] is viewer


def test_an_unknown_owner_and_another_source_in_the_gateway() -> None:
    """A builder that says nothing gives True. A hit of another source has no key."""
    from gateway.retrieval import sources
    from gateway.studio import graph_records, search

    for made in (search.Found, graph_records.OpenRecord):
        assert made.__dataclass_fields__["other_member"].default is True
    hit = sources.Hit(app="crm", kind="deal", id="1", title="t", hint="h", href="/crm")
    assert "other_member" not in hit.as_dict(stamp=True, find=True)


@pytest.mark.parametrize("viewer", [True, False])
async def test_a_linked_record_says_who_owns_its_app(monkeypatch, viewer) -> None:
    """The related records and the card of a name open a Studio record through
    ``graph_records``."""
    from gateway.retrieval import sources
    from gateway.studio import graph_records, objects_store

    record = SimpleNamespace(id=REC, updated_at=None, data={"site": "Pune"})
    thing = SimpleNamespace(id="o", name="visit", label="Visit", fields=[])
    package = SimpleNamespace(
        id=PID, name="Visits", project=lambda obj: obj, project_record=lambda _n, rec: rec,
        manifest={"objects": [{"name": "visit"}], "shell": {"search": ["visit"]},
                  "actions": [{"id": "find", "uses": "object:visit.list"}]})

    async def named(*_a: Any, **_kw: Any) -> Any:
        return thing

    async def by_id(*_a: Any, **_kw: Any) -> Any:
        return [record]

    monkeypatch.setattr(objects_store, "get_object_by_name", named)
    monkeypatch.setattr(objects_store, "read_records_by_id", by_id)
    monkeypatch.setattr(graph_records, "record_title", lambda _f, _d: "Visit one")
    monkeypatch.setattr(graph_records, "core_refs", lambda _f, _d, _n: frozenset())
    opened = await graph_records._read_object(None, package, viewer, "visit", [REC], None, 1.0)

    async def records(_user: Any, _ids: Any) -> Any:
        return opened

    monkeypatch.setattr(graph_records, "open_records", records)
    monkeypatch.setattr(sources, "holds", lambda _u, _a: True)
    monkeypatch.setattr(sources, "_studio_open", lambda _u: True)
    (hit,) = await sources._studio_opened(SimpleNamespace(), [f"studio_record:{REC}"])
    assert hit.as_dict(stamp=True, find=True)["other_member"] is viewer


class _Db:
    """A session whose SAVEPOINT does nothing."""

    def begin_nested(self) -> Any:
        import contextlib

        return contextlib.nullcontext()


@pytest.mark.parametrize("viewer", [True, False])
@pytest.mark.parametrize("by", ["words", "meaning"])
async def test_each_search_sends_the_owner_fact_of_its_reader(monkeypatch, by, viewer) -> None:
    """Mutation K17 -> red. The builder of the hit is the same, so each caller needs its case."""
    import time

    from gateway.studio import objects_store, search, search_meaning

    record = SimpleNamespace(id="r1", updated_at=None, data={"site": "Pune"})
    thing = SimpleNamespace(id="o1", name="visit")
    package = SimpleNamespace(id=PID, name="Visits", manifest=STORED,
                              project_record=lambda _name, rec: rec)

    async def opened(*_a: Any, **_kw: Any) -> Any:
        return thing

    async def page(*_a: Any, **_kw: Any) -> Any:
        return SimpleNamespace(records=[record])

    async def by_id(*_a: Any, **_kw: Any) -> Any:
        return [record]

    monkeypatch.setattr(search, "_names", lambda *_a: ["visit"])
    monkeypatch.setattr(search, "_open_object", opened)
    monkeypatch.setattr(search, "_text_fields", lambda _obj: [SimpleNamespace(key="site")])
    monkeypatch.setattr(objects_store, "query_records", page)
    monkeypatch.setattr(objects_store, "read_records_by_id", by_id)
    until = time.monotonic() + 60
    if by == "words":
        found = await search._read_package(_Db(), package, viewer, None, "pune", 5, until, org=None)
    else:
        spot = search_meaning._Spot(package, viewer, thing, ("site",), None)
        near = [(spot, SimpleNamespace(record_id="r1", key="site"))]
        found = await search_meaning._read(_Db(), near, until, None, search_meaning._Reads())
    assert [f.other_member for f in found] == [viewer]


# ── 8. The Custom Apps and the list of actions ───────────────────────────────

SLUG = custom_tool.SLUG


#: Each case of an app: the role that the route gives, and the owner. ``co-owner`` is a grant of the
#: role "own" on an app of another member.
_OWNERS: dict[str, tuple[str | None, str | None]] = {
    "own": ("own", ME), "own, other case": ("own", ME.upper()), "co-owner": ("own", "z@acme.test"),
    "edit": ("edit", "z@acme.test"), "use": ("use", "z@acme.test"), "unknown": ("own", None)}


def _apps_gateway(monkeypatch: pytest.MonkeyPatch, case: str) -> Any:
    """The ``/apps`` routes in memory, with an app of *case* (:data:`_OWNERS`). The tools send
    through their own ``_send``, so :func:`_run` does not see these requests."""
    gateway = custom_tool.Gateway()
    gateway.app["role"], gateway.app["owner_email"] = _OWNERS[case]
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", "test-internal-token")
    monkeypatch.setattr(st.httpx, "AsyncClient", lambda **_kw: custom_tool._Client(gateway))
    return gateway


#: Each read that gives text of one app, with the requests of before.
_APP_READS: dict[str, tuple[Callable[[], Any], list[str]]] = {
    "app": (lambda: custom.custom_app_read(SLUG), ["get_app"]),
    "files": (lambda: custom.custom_app_read(SLUG, part="files"), ["list_app_files"]),
    "file": (lambda: custom.custom_app_read(SLUG, part="file", path="index.html"),
             ["read_app_file"]),
    "table": (lambda: custom.custom_app_read(SLUG, part="data", table="expenses"),
              ["list_storage_rows"]),
    "value": (lambda: custom.custom_app_read(SLUG, part="data", table="expenses", key="q3"),
              ["get_storage_row"]),
    "versions": (lambda: custom.custom_app_read(SLUG, part="versions"), ["list_app_versions"]),
    "grants": (lambda: custom.custom_app_read(SLUG, part="grants"), ["list_app_grants"]),
    "checkpoints": (lambda: custom.custom_app_read(SLUG, part="checkpoints"),
                    ["list_app_checkpoints"]),
}


@pytest.mark.parametrize(("role", "wanted"), [
    ("own", False), ("own, other case", False), ("co-owner", True), ("edit", True), ("use", True),
    ("unknown", True)])
@pytest.mark.parametrize("name", _APP_READS)
async def test_a_read_of_a_custom_app_marks_by_the_owner(monkeypatch, name, role, wanted) -> None:
    """One read at most finds the owner. Mutation K15 -> red."""
    gateway = _apps_gateway(monkeypatch, role)
    call, before = _APP_READS[name]
    ran = await _run(monkeypatch, Case(name, call, ("", "")), marked=False)
    assert ran.out["ok"] is True and ran.held is wanted, ran.out
    assert gateway.handlers() == (before if name == "app" else [*before, "get_app"])


@pytest.mark.parametrize("orgs", ["", "org-b"])
@pytest.mark.parametrize("name", _APP_READS)
async def test_with_the_switch_off_a_custom_app_read_sends_no_other_read(
        monkeypatch, name, orgs) -> None:
    gateway = _apps_gateway(monkeypatch, "use")
    call, before = _APP_READS[name]
    await _run(monkeypatch, Case(name, call, ("", "")), marked=False, orgs=orgs)
    assert gateway.handlers() == before


@pytest.mark.parametrize("fault", ["status", "no answer"])
async def test_a_failed_read_of_the_owner_marks_the_run(monkeypatch, fault) -> None:
    """The text is in the answer, and nobody knows the owner. Mutation K15 -> red."""
    gateway = _apps_gateway(monkeypatch, "own")
    if fault == "status":
        gateway.force["get_app"] = (503, {"detail": "busy"})
    else:
        async def gone(_slug: str) -> Any:
            raise st._Refused("The app could not be read.")

        monkeypatch.setattr(custom, "_app_read", gone)
    ran = await _run(monkeypatch, Case("file", _APP_READS["file"][0], ("", "")), marked=False)
    assert "Hi" in ran.out["file"] and ran.held is True, ran.out


@pytest.mark.parametrize("part", ["me", "usage"])
async def test_a_part_with_no_text_of_the_app_reads_nothing_more(monkeypatch, part) -> None:
    gateway = _apps_gateway(monkeypatch, "use")
    ran = await _run(monkeypatch, Case(part, lambda: custom.custom_app_read(SLUG, part=part),
                                       ("", "")), marked=False)
    assert ran.held is False and "get_app" not in gateway.handlers()


@pytest.mark.parametrize(("part", "role", "wanted"), [
    ("", "own", False), ("", "use", True), ("", "co-owner", True), ("pins", "own", True)])
async def test_the_list_of_custom_apps_marks_by_its_rows(monkeypatch, part, role, wanted) -> None:
    """The list holds ONE app, so no other row decides. A row of the pins names no owner, so it
    marks. Mutation K15 -> red."""
    gateway = _apps_gateway(monkeypatch, role)
    monkeypatch.setattr(gateway, "_list_apps", lambda *_a: gateway._r(200, [gateway.app]))
    ran = await _run(monkeypatch, Case("list", lambda: custom.custom_app_read(part=part), ("", "")),
                     marked=False)
    assert ran.out["ok"] is True and ran.held is wanted


async def test_one_app_of_another_member_in_the_list_marks(monkeypatch) -> None:
    """The first row is an own app. The rows after it belong to another member."""
    _apps_gateway(monkeypatch, "own")
    ran = await _run(monkeypatch, Case("list", custom.custom_app_read, ("", "")), marked=False)
    assert ran.out["shown"] > 1 and ran.held is True


#: Each write of a Custom App that shows a card only where ``_must_ask`` says so.
_APP_WRITES: dict[str, tuple[Callable[[], Any], str]] = {
    "rename": (lambda: custom.custom_app_save("update", SLUG, name="Team costs"), "patch_app"),
    "file": (lambda: custom.custom_app_files("write", SLUG, path="index.html", content="<p>New</p>"),
             "write_app_file"),
    "build": (lambda: custom.custom_app_files("build", SLUG), "build_app"),
    "sync": (lambda: custom.custom_app_files("sync", SLUG), "sync_app"),
    "data": (lambda: custom.custom_app_data("set", SLUG, "expenses", "q3", "13"), "put_storage_row"),
}


@pytest.mark.parametrize("name", _APP_WRITES)
async def test_a_write_of_a_custom_app_asks_once_in_a_marked_run(monkeypatch, name) -> None:
    """No yes sends nothing, and a yes sends ONE write. With the switch off no card shows.
    Mutation K5 -> red."""
    call, handler = _APP_WRITES[name]
    for answer, orgs, cards, writes in (
            (False, ORG_A, 1, []), (True, ORG_A, 1, [handler]), (False, "", 0, [handler])):
        gateway = _apps_gateway(monkeypatch, "own")
        ran = await _run(monkeypatch, Case(name, call, ("", "")), answer=answer, orgs=orgs)
        assert len(ran.cards) == cards and gateway.writes() == writes, (answer, orgs, ran.out)


@pytest.mark.parametrize("orgs", ["", "org-b"])
@pytest.mark.parametrize("name", _APP_WRITES)
async def test_with_the_switch_off_a_custom_app_write_sends_one_request(
        monkeypatch, name, orgs) -> None:
    """The app of another member, in a clear run. No read finds the owner."""
    call, handler = _APP_WRITES[name]
    gateway = _apps_gateway(monkeypatch, "edit")
    ran = await _run(monkeypatch, Case(name, call, ("", "")), marked=False, orgs=orgs)
    assert ran.cards == [] and gateway.handlers() == [handler], ran.out


@pytest.mark.parametrize(("name", "role", "wanted"), [
    ("rename", "edit", True), ("rename", "own", False), ("build", "edit", True),
    ("build", "own", False)])
async def test_the_answer_of_a_write_with_text_of_the_app_marks(
        monkeypatch, name, role, wanted) -> None:
    """A clear run shows no card, so no read names the owner before the answer."""
    _apps_gateway(monkeypatch, role)
    ran = await _run(monkeypatch, Case(name, _APP_WRITES[name][0], ("", "")), marked=False)
    assert ran.cards == [] and ran.held is wanted, ran.out


@pytest.mark.parametrize("detail", ["The key q3 is locked.", {"error": "bad", "errors": ["Line 1"]}],
                         ids=["words", "list"])
@pytest.mark.parametrize("role", ["edit", "own"])
@pytest.mark.parametrize("name", ["file", "build", "sync", "data"])
async def test_a_refused_write_with_words_of_the_route_marks(
        monkeypatch, name, role, detail) -> None:
    """A refusal can repeat text of the app. Mutation: leave ``detail`` or ``problems`` out of
    ``_TEXT_KEYS``, or a write out of ``_marked`` -> red."""
    call, handler = _APP_WRITES[name]
    _apps_gateway(monkeypatch, role).force[handler] = (422, {"detail": detail})
    ran = await _run(monkeypatch, Case(name, call, ("", "")), marked=False)
    assert ran.out["ok"] is False and {"detail", "problems"} & ran.out.keys(), ran.out
    assert ran.cards == [] and ran.held is (role == "edit")


@pytest.mark.parametrize(("role", "orgs", "cards"), [
    ("use", ORG_A, 1), ("co-owner", ORG_A, 1), ("own", ORG_A, 0), ("use", "", 0), ("use", "org-b", 0)])
async def test_a_read_of_a_custom_app_and_then_a_save(monkeypatch, role, orgs, cards) -> None:
    _apps_gateway(monkeypatch, role)
    save = _BY_NAME["studio_save:create"]

    async def both() -> Any:
        assert "Hi" in (await _APP_READS["file"][0]())["file"]
        return await save.call()

    ran = await _run(monkeypatch, replace(save, call=both), marked=False, orgs=orgs)
    assert len(ran.cards) == cards and len(ran.writes()) == 1 - cards, ran.out


def _export(**over: Any) -> dict[str, Any]:
    return {"id": f"app:{PID}.item.list", "title": "List item of Stock", "source": "app_export",
            "class": "A", **over}


def _flow_row(**over: Any) -> dict[str, Any]:
    return {"id": f"workflow:{WID}", "title": "Weekly", "source": "workflow", "class": "B", **over}


@pytest.mark.parametrize(("rows", "args", "wanted"), [
    ([], {}, False), ([_export(other_member=False)], {}, False),
    ([_export(other_member=True)], {}, True), ([_export()], {}, True),
    ([_export(other_member=False), _export(other_member=True)], {}, True),
    ([_export(other_member=False), _export(other_member=True)], {"limit": 1}, False),
    ([_export(other_member=True)], {"own_names": True}, False),
    ([_export(other_member=True)], {"query": "calendar"}, False),
    ([_export(source="manifest", other_member=True)], {}, False),
    ([_flow_row(other_member=False)], {}, False), ([_flow_row(other_member=True)], {}, True),
    ([_flow_row()], {}, True), ([_flow_row(other_member=True)], {"own_names": True}, False),
    ([_flow_row(other_member=True)], {"query": "calendar"}, False),
    ([_flow_row(other_member=False), _flow_row(other_member=True)], {"limit": 1}, False)])
async def test_the_list_of_actions_marks_for_a_title_of_another_member(
        monkeypatch, rows, args, wanted) -> None:
    """The title of an export names its app, and the title of a workflow is its name (task 7410).
    The rows come from the answer of the route, through the real ``_read_catalog``. The rows
    of the shown page decide. With ``own_names`` the title is the id. Mutation K16 -> red."""
    class Client:
        async def __aenter__(self) -> Client:
            return self

        async def __aexit__(self, *_a: Any) -> bool:
            return False

        async def get(self, _url: str, **_kw: Any) -> Any:
            return SimpleNamespace(status_code=200, json=lambda: {"actions": rows})

    monkeypatch.setattr(st, "_headers", dict)
    monkeypatch.setattr(st.httpx, "AsyncClient", lambda **_kw: Client())
    with artifact_context_scope():
        bind_artifact_context(run_id="r", **sat.run_binding({}))
        out = await st.studio_list_actions(**args)
        assert out["ok"] is True and sat.holds_shared_app_text() is wanted
    assert all("other_member" not in r for r in out["actions"])


@pytest.mark.parametrize("owned", [True, False])
def test_each_export_row_of_the_gateway_says_who_owns_the_app(monkeypatch, owned) -> None:
    from gateway.studio import app_exports

    monkeypatch.setattr(app_exports, "_names", lambda _m: ["item"])
    monkeypatch.setattr(app_exports, "_open_now", lambda *_a: {"item": frozenset({"a"})})
    monkeypatch.setattr(app_exports.app_index, "index_row",
                        lambda _app, owned: SimpleNamespace(name="Stock"))
    rows = app_exports._rows_of(SimpleNamespace(id=PID, manifest={}), [], owned=owned)
    assert len(rows) == len(app_exports.EXPORT_OPS)
    assert {r["other_member"] for r in rows} == {not owned}


@pytest.mark.parametrize(("name", "fits"), [
    ("a" * 48, True), ("tell_mira_9", True), ("a" * 49, False), ("Item", False), ("an item", False),
    ("a\nb", False), ("a\u2028b", False), ("a\u200bb", False), ("9a", False), ("", False)])
def test_what_an_id_of_an_export_can_hold(name, fits) -> None:
    """Task 7410. With ``own_names`` an export shows its id as its title, and the id holds the name of
    the object. That name has at most 48 characters, of a to z, 0 to 9 and ``_``. It holds no space."""
    from acb_common.studio_fields import NAME_PATTERN
    from acb_common.studio_manifest import parse_uses
    from gateway.routes.studio.actions import _own_titles

    assert bool(re.fullmatch(NAME_PATTERN, name)) is fits
    action = f"app:{PID}.{name}.list"
    assert (parse_uses(action) is not None) is fits
    (row,) = _own_titles([_export(id=action, title=f"List {name} of Stock")])
    assert row["title"] == action
