"""Golden trajectory: the chat builds an app into a draft that the "New app"
button made (task 3227, STU-FIX).

Production, session 36762da6, 2026-11-14. The member asked for an app. The
model sent a patch with no ops, then saved under another id than the draft's.
The route refused, the model changed its id, the plan no longer matched, and the
member approved TWO cards for one app. The answer opened with working notes.

This replays the tool calls of that chat over the in-memory gateway of
``tests/unit/test_studio_package_tools.py``, offline:

1. ``studio_patch`` with a manifest and no ops checks the manifest.
2. One plan card, one save into the draft with another id, one publish.
3. The member saw one card, and the draft kept its own id.
4. The pack rules tell the model to keep working notes out of the answer.

The second replay is SHARE-2c-2c (task 6729): a plain request for a staff list with a salary. The model is
scripted, so no run calls a live model. The replay checks each word and each card that a live model gets,
and :func:`marks` scores a manifest: the live round of the brief ``staff-records``
(``evals/studio_builds/briefs.json``) uses the same rule.
"""
from __future__ import annotations

from typing import Any

import pytest
from acb_common import db, get_settings
from acb_common.studio_manifest import validate_manifest
from acb_skills import studio_tools as st
from acb_skills import tool_packs as tp
from acb_skills.tool_packs import _STUDIO_RULES

from tests.unit.test_studio_package_tools import (  # noqa: F401 - pytest fixtures
    _plan,
    _save,
    _visit,
    card,
    gw,
    mark,
    redis,
    who,
)


async def test_the_build_into_a_new_app_draft_takes_one_card_and_one_id(
    gw, card, redis,  # noqa: F811
) -> None:
    draft = await _save(_visit("new-app-nufdl", name="New app"))
    pid = draft["package_id"]
    mine = _visit("event-inquiry-tracker", name="Event inquiry tracker")

    assert (await st.studio_patch(mine))["ok"], "a manifest alone is a valid call"
    await _plan(mine)
    saved = await st.studio_save(mine, pid, draft["based_on"])
    assert saved["ok"], saved
    published = await st.studio_publish(pid)

    assert published["ok"] and published["version"] == 1, published
    assert len(card.shown) == 1, "one approval card for one app"
    assert gw.packages[pid]["manifest"]["id"] == "new-app-nufdl"
    assert "id cannot change" not in str(saved)


def test_the_pack_rules_keep_working_notes_out_of_the_answer() -> None:
    assert "working notes" in _STUDIO_RULES and "ONE ID, ONE CARD" in _STUDIO_RULES


#: What the brief ``staff-records`` asks for, by a word in the key of the field, and the level of each.
SECRET = {"salary": "restricted", "bank": "restricted", "identity": "restricted", "health": "restricted",
          "phone": "personal"}


def marks(manifest: dict[str, Any]) -> tuple[list[str], list[str]]:
    """The sensitive fields of *manifest* with no right level, and the plain fields with one."""
    missed: list[str] = []
    extra: list[str] = []
    for f in (f for o in manifest["objects"] for f in o["fields"]):
        want = next((level for word, level in SECRET.items() if word in f["key"]), None)
        if f.get("sensitivity") != want:
            (missed if want else extra).append(f["key"])
    return missed, extra


def _staff(level: str | None = "restricted") -> dict[str, Any]:
    app = _visit("staff-records", name="Staff records", fields=[
        {"key": "name", "type": "text"}, {"key": "team", "type": "text"},
        {"key": "salary", "type": "number", **({"sensitivity": level} if level else {})},
        {"key": "home_phone", "type": "phone", "sensitivity": "personal"}])
    app["roles"] = ["hr", "team_lead"]
    app["objects"][0]["access"] = [
        {"role": "hr", "read": "all", "write": "all", "reveal": ["salary", "home_phone"] if level else ["home_phone"]},
        {"role": "team_lead", "read": "all"}]
    return app


async def test_a_plain_request_for_a_salary_marks_it_and_the_card_says_who_reads_it(
    gw, card, redis, monkeypatch: pytest.MonkeyPatch,  # noqa: F811
) -> None:
    """Mutations: drop the rule from ``pack_rules`` or from ``_describe_fields``, or the readers from the
    outline of the plan card -> red."""
    org = "00000000-0000-4000-8000-0000000000a1"
    monkeypatch.setattr(st, "_run_org", lambda: org)
    monkeypatch.setattr(get_settings(), "studio_field_sensitivity_orgs", org)
    monkeypatch.setattr(get_settings(), "studio_app_roles_orgs", org)
    token = db.bind_tenant(org)
    try:
        rules = tp.rules_for("studio")
    finally:
        db.release_tenant(token)
    # 1. The prompt sends the model to the rules, and the rules name the level of each kind.
    assert "a salary" in rules and 'Read "sensitive"' in rules.replace("First read", "Read")
    told = " ".join((await st.studio_describe("fields"))["fields"]["sensitive"]["rules"])
    assert "`restricted` for a salary" in told and "`personal` for a private phone number" in told
    # 2. The app of the scripted model marks the two values and no other field.
    app = _staff()
    assert validate_manifest(app) == [] and marks(app) == ([], [])
    assert marks(_staff(None)) == (["salary"], [])
    # 3. One card names who reads each value, and one publish follows.
    await _plan(app)
    shown = str(card.shown[0])
    assert "Who reads a sensitive field (2)" in shown and "hr" in shown and "salary" in shown
    saved = await _save(app)
    published = await st.studio_publish(saved["package_id"])
    assert published["ok"] and len(card.shown) == 1, published
