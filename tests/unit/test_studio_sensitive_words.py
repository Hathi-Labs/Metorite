"""SHARE-2c-2c (task 6729): the words that teach a builder to mark a sensitive field.

One text (``acb_common.studio_sensitive_rules``) has two readers: the guide for an outside coding
agent, and Mira. Mira gets it only for an org on ``STUDIO_FIELD_SENSITIVITY_ORGS`` and on
``STUDIO_APP_ROLES_ORGS``. With no roles, no grant gives a value to a person, so her words are false. The golden holds the whole text that the flag adds. Mutations, one at a time:

* drop one of the two flags from ``studio_flags.sensitive_words_on`` -> ``test_one_flag_alone`` is red;
* drop the flags from ``_describe_fields`` or from ``pack_rules`` -> the flag-off tests are red;
* read the flag of another org -> ``test_another_org_on_the_flag_opens_nothing`` is red;
* change one word of the rules -> the golden is red;
* give the example no ``access`` -> ``test_the_example_is_a_valid_object`` is red.

Write the golden again after an approved change of the words:
``uv run python -m tests.unit.test_studio_sensitive_words --write``.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

import pytest
from acb_common import db, get_settings
from acb_common.studio_access import Grant
from acb_common.studio_fields import FieldSpec
from acb_common.studio_manifest import validate_manifest
from acb_common.studio_rules import RULE_KINDS, Rule
from acb_common.studio_sensitive_rules import (
    MIRA_SENSITIVE_RULES,
    SENSITIVE_EXAMPLE,
    SENSITIVE_MARKER,
    SENSITIVE_RULES,
)
from acb_common.studio_sensitivity import LevelObject, level_problems, raw_readers
from acb_playbook import load_topic
from acb_playbook.kit_zip import studio_agents_md
from acb_skills import studio_tools as st
from acb_skills import tool_packs as tp

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = Path(__file__).parent / "golden/studio_sensitive_words.txt"
ORG, OTHER = "00000000-0000-4000-8000-0000000000a1", "00000000-0000-4000-8000-0000000000b2"
CODE_FIRST = pytest.mark.parametrize("code_first", ["", ORG], ids=["plan-first", "code-first"])


@pytest.fixture
def run(monkeypatch: pytest.MonkeyPatch) -> Any:
    """What Mira reads in a run of ORG: her Studio rules, and each part of ``studio_describe``."""
    token = db.bind_tenant(ORG)
    monkeypatch.setattr(st, "_run_org", lambda: ORG)

    def read(orgs: str, code_first: str = "", roles: str | None = None) -> tuple[dict[str, str], dict[str, Any]]:
        monkeypatch.setattr(get_settings(), "studio_field_sensitivity_orgs", orgs)
        monkeypatch.setattr(get_settings(), "studio_app_roles_orgs", orgs if roles is None else roles)
        monkeypatch.setattr(get_settings(), "studio_code_first_orgs", code_first)
        return ({slug: tp.rules_for(slug) for slug in tp.PACKS},
                {p: asyncio.run(st.studio_describe(p, "a table")) for p in st.DESCRIBE_PARTS})
    yield read
    db.release_tenant(token)


@CODE_FIRST
def test_off_the_flag_not_one_character_changes(run: Any, code_first: str) -> None:
    """The text off the flag is the constant of before, and the answer of on without its one key."""
    rules, parts = run("", code_first)
    assert rules["studio"] == (tp._STUDIO_FIRST_RULES if code_first else tp._STUDIO_RULES)
    assert "sensitive" not in rules["studio"].lower() and "sensitive" not in parts["fields"]["fields"]
    on_rules, on_parts = run(ORG, code_first)
    assert on_rules == {**rules, "studio": rules["studio"] + MIRA_SENSITIVE_RULES}
    assert on_parts["fields"]["fields"].pop("sensitive")
    assert json.dumps(on_parts) == json.dumps(parts)


@CODE_FIRST
def test_another_org_on_the_flag_opens_nothing(run: Any, code_first: str) -> None:
    assert json.dumps(run(OTHER, code_first)) == json.dumps(run("", code_first))


@CODE_FIRST
def test_one_flag_alone_changes_nothing(run: Any, code_first: str) -> None:
    """Round 2, P1-C. With no roles only the owner reads a closed value, so Mira says nothing of a level."""
    off = json.dumps(run("", code_first, roles=""))
    for orgs, roles in ((ORG, ""), (ORG, OTHER), ("", ORG), (OTHER, ORG)):
        assert json.dumps(run(orgs, code_first, roles=roles)) == off


def test_on_the_flag_the_tool_gives_the_shared_text(run: Any) -> None:
    for orgs in (ORG, "*", f"{OTHER}, {ORG}"):
        found = run(orgs)[1]["fields"]["fields"]["sensitive"]
        assert found == {"rules": list(SENSITIVE_RULES), "example": json.loads(SENSITIVE_EXAMPLE)}


def _golden() -> str:
    return "\n".join([MIRA_SENSITIVE_RULES.rstrip(), "", *SENSITIVE_RULES, "", SENSITIVE_EXAMPLE, ""])


def test_the_words_equal_the_golden() -> None:
    assert _golden() == GOLDEN.read_text(encoding="utf-8")


def test_mira_marks_each_kind_with_no_question_and_says_who_reads_it() -> None:
    line, first = " ".join(MIRA_SENSITIVE_RULES.split()), SENSITIVE_RULES[0]
    for kind in ("salary", "bank account", "identity number", "health note", "private phone number"):
        assert kind in line and kind in first, kind
    for words in ("Ask no question about a key or JSON", "Mark no other field", "plain words who can read",
                  "which step is left", "Give HR its role in the sharing of the app"):
        assert words in line, words
    assert "never each field" in first and len(line.split()) <= 95
    # The names of the keys are in the part of the tool, so the prompt holds no second rule of one.
    assert not any(key in line for key in ("`", "reveal", "access", "restricted", "personal"))


def test_mira_never_closes_an_open_list_in_silence() -> None:
    at = next(n for n, r in enumerate(SENSITIVE_RULES) if r.startswith("Never add `access` to an open object"))
    ask, new, held = SENSITIVE_RULES[at:at + 3]
    for rule, said in (
            (ask, ("published app before you ask", "one plain question with two ways", "loses its records",
                   "no part of the interview", "A new app needs no question")),
            (new, ("For a new field, recommend the separate object", "keeps the list open",
                   "a new object with its own `access`", "`unique` rule on that relation")),
            # Round 3, P1: the values of a field that the list already holds stay there.
            (held, ("already holds keeps its values", "each member still reads them",
                    "A new object does not hide them", "Only the closed list does, so say that before you ask",
                    "never say that only a role reads the field", "copy from before the close keeps the old"))):
        for words in said:
            assert words in rule, words
    # Each way is proved at the door: ``test_studio_readers_r8.py``, the two tests of the separate object.
    assert any("no role there then reads no record" in r and "in the sharing of the app" in r for r in SENSITIVE_RULES)
    # The guide has no flag, so it names no window that a later release gives.
    assert "Who can use this app" not in _golden()


def test_each_limit_that_the_rules_name_is_a_refusal_of_the_validator() -> None:
    """The rule on ``hot``, ``unique``, ``group_sum_min``, the tree, the timer and the ``file`` field."""
    [rule] = [r for r in SENSITIVE_RULES if "cannot be `hot`" in r]
    assert all(x in rule for x in ("`unique`", "`group_sum_min`", "tree", "timer", "`file`"))
    def problems(field: dict[str, Any], *rules: Any) -> str:
        spec = FieldSpec(key="x", type="text", sensitivity=field["sensitivity"], hot=field.get("hot", False))
        found = level_problems([LevelObject("pay", [spec], rules, [Grant("hr")])])
        return " ".join(p.message for p in found)
    keyed = {kind: Rule(name="r", kind=kind, keys=("x",), field="x", target="x") for kind in RULE_KINDS}
    assert "cannot be hot" in problems({"sensitivity": "restricted", "hot": True})
    for level, kinds in (("restricted", ("unique", "group_sum_min", "hierarchy", "timer")),
                         ("personal", ("hierarchy", "timer"))):
        for kind in ("unique", "group_sum_min", "hierarchy", "timer"):
            refused = "reads it. Remove the rule or the level" in problems({"sensitivity": level}, keyed[kind])
            assert refused is (kind in kinds), (level, kind)
    doc = {"studio": 1, "id": "staff", "name": "Staff", "purpose": "Keep the staff list.", "objects": [
        {"name": "staff", "fields": [{"key": "scan", "type": "file", "sensitivity": "personal"}]}]}
    assert any("A file field takes no `sensitivity`" in e.message for e in validate_manifest(doc))


def test_the_guide_holds_the_same_text_and_no_file_holds_a_copy() -> None:
    for body in (load_topic("studio-app").body, studio_agents_md()):
        assert SENSITIVE_MARKER not in body and body.count(SENSITIVE_EXAMPLE) == 1
        assert all(body.count(f"{n}. {rule}\n") == 1 for n, rule in enumerate(SENSITIVE_RULES, 1))
    words = SENSITIVE_RULES[0][:60]
    held = [p.name for part in ("packages", "apps/agents", "apps/services")
            for kind in ("*.py", "*.md") for p in (ROOT / part).rglob(kind)
            if ".venv" not in p.parts and words in p.read_text(encoding="utf-8", errors="ignore")]
    assert held == ["studio_sensitive_rules.py"]


def test_the_example_is_a_valid_object_and_only_the_named_role_reads_the_values() -> None:
    staff = {"name": "staff", **json.loads(SENSITIVE_EXAMPLE)}
    doc = {"studio": 1, "id": "staff", "name": "Staff", "purpose": "Keep the staff list.",
           "roles": ["hr", "team_lead"], "objects": [staff]}
    assert validate_manifest(doc) == []
    assert raw_readers(doc) == [("staff", "hr", "home_phone"), ("staff", "hr", "salary")]
    del staff["access"]
    assert any("access" in e.message for e in validate_manifest(doc))


if __name__ == "__main__" and "--write" in sys.argv:
    GOLDEN.write_text(_golden(), encoding="utf-8")
