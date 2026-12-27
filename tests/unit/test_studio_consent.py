"""WS-STU J6: the install consent from the manifest (task 1426).

Code: ``packages/acb_common/acb_common/studio_consent.py``. No database. The
screen draws from :func:`consent`, so the first tests walk the real op list and
the source fence says the module reads only the manifest.
"""

from __future__ import annotations

from pathlib import Path
from typing import get_args, get_type_hints

from acb_common.studio_consent import (
    FIELD_PARTS,
    NO_REACH,
    RULE_REACH,
    RUNTIME_ORDER,
    TOP_LEVEL_PARTS,
    USES_SOURCES,
    consent,
    consent_hash,
    widens,
)
from acb_common.studio_manifest import (
    OBJECT_OP_CLASSES,
    OBJECT_OPS,
    RECORD_OPS,
    Manifest,
    UsesRef,
    manifest_hash,
    parse_uses,
    validate_manifest,
)
from acb_common.studio_rules import RULE_KINDS
from pydantic import BaseModel

_SRC = (
    Path(__file__).resolve().parents[2] / "packages/acb_common/acb_common/studio_consent.py"
).read_text(encoding="utf-8")
WF = "11111111-1111-1111-1111-111111111111"


def _m(**over: object) -> dict:
    base: dict = {
        "studio": 1,
        "id": "shop",
        "name": "Shop",
        "purpose": "Orders.",
        "connections": ["zoho", "mcp:tally"],
        "roles": ["clerk"],
        "objects": [
            {
                "name": "order",
                "fields": [{"key": "name", "type": "text"}],
                "access": [{"role": "clerk", "read": "all"}],
            },
            {"name": "note", "fields": [{"key": "t", "type": "text"}]},
        ],
        "actions": [
            {"id": "order_list", "uses": "object:order.list"},
            {"id": "order_create", "uses": "object:order.create"},
            {"id": "order_delete", "uses": "object:order.delete"},
            {"id": "note_tree", "uses": "object:note.tree"},
            {"id": "mail", "uses": "integration:zoho.deal"},
            {"id": "wf", "uses": f"workflow:{WF}"},
            {"id": "lg", "uses": "logic:stock_check"},
            {"id": "door", "uses": "crm.create_deal"},
        ],
        "views": [],
        "workflows": [],
        "runtime": {"kind": "browser"},
    }
    base.update(over)
    return base


def test_consent_groups_reads_writes_sends_viewers_runtime() -> None:
    c = consent(_m(), run_as="sam@x.test")
    assert c["reads"] == [{"object": "note", "ops": ["tree"]}, {"object": "order", "ops": ["list"]}]
    assert c["writes"] == [{"object": "order", "ops": ["create", "delete"]}]
    assert c["sends"] == {
        "integrations": ["zoho.deal"],
        "mcp_tools": [],
        "workflows": [WF],
        "logic": ["stock_check"],
        "door_ops": ["crm.create_deal"],
        "unknown": [],
        "app_workflows": [],
    }
    assert c["connections"] == {
        "providers": ["zoho"],
        "mcp_servers": ["mcp:tally"],
        "needs": [
            {"name": "mcp:tally", "as": "org", "scopes": None},
            {"name": "zoho", "as": "org", "scopes": None},
        ],
        "unknown": [],
    }
    assert c["viewers"] == {
        "roles": ["clerk"],
        "restricted": ["order"],
        "open": ["note"],
        "access": {"order": '[{"read":"all","role":"clerk"}]'},
    }
    assert c["links"] == [] and c["knowledge"] == [] and c["unclassified"] == {}
    assert c["runtime"] == {"kind": "browser", "packages": {}}
    assert c["run_as"] == "sam@x.test" and c["sensitive_fields"] == []


def test_every_object_op_lands_in_reads_or_writes_by_its_class() -> None:
    """A new op in OBJECT_OPS reaches the screen with no edit here."""
    actions = [{"id": f"x_{op}", "uses": f"object:x.{op}"} for op in OBJECT_OPS]
    c = consent(_m(actions=actions))
    got = {op for r in c["reads"] for op in r["ops"]} | {op for r in c["writes"] for op in r["ops"]}
    assert got == set(OBJECT_OPS)
    assert {op for r in c["reads"] for op in r["ops"]} == {
        op for op, k in OBJECT_OP_CLASSES.items() if k == "A"
    }


def test_the_example_manifest_is_valid_and_junk_gives_an_empty_consent() -> None:
    assert validate_manifest(_m(connections=[], actions=_m()["actions"][:4])) == []
    for junk in (None, 5, [], {"actions": "x"}, {"actions": [None, {"uses": 5}, {"uses": "zz"}]}):
        c = consent(junk)
        assert c["reads"] == [] and c["writes"] == [] and c["runtime"]["kind"] == "none"


def test_a_same_manifest_and_a_narrower_one_ask_for_nothing() -> None:
    assert widens(_m(), _m()) == []
    narrow = _m(
        actions=[{"id": "order_list", "uses": "object:order.list"}],
        connections=[],
        runtime={"kind": "none"},
    )
    assert widens(_m(), narrow) == []


def test_each_widening_is_named() -> None:
    old = _m(
        actions=[{"id": "l", "uses": "object:order.list"}],
        connections=[],
        runtime={"kind": "none"},
        roles=[],
    )
    new = _m(
        actions=[
            {"id": "l", "uses": "object:order.list"},
            {"id": "g", "uses": "object:order.get"},
            {"id": "u", "uses": "object:order.update"},
            {"id": "i", "uses": "integration:zoho"},
            {"id": "d", "uses": "crm.create_deal"},
        ],
        connections=["zoho", "mcp:tally"],
        runtime={"kind": "packages", "packages": {"pandas": "2.2.2"}},
        roles=["clerk"],
    )
    lines = widens(old, new)
    text = "\n".join(lines)
    for needle in (
        "Reads `order`: get",
        "Writes `order`: update",
        "Sends through `zoho`",
        "Calls the app action `crm.create_deal`",
        "connection `zoho`",
        "MCP server `mcp:tally`",
        "role `clerk`",
        "`none` to `packages`",
        "package `pandas` to 2.2.2",
    ):
        assert needle in text, needle


def test_opening_a_restricted_object_widens_and_a_new_sensitive_field_widens() -> None:
    opened = _m(
        objects=[
            {"name": "order", "fields": [{"key": "name", "type": "text"}]},
            {"name": "note", "fields": []},
        ]
    )
    assert any("Opens `order`" in x for x in widens(_m(), opened))
    flagged = _m(
        objects=[
            {
                "name": "order",
                "access": [{"role": "clerk", "read": "all"}],
                "fields": [{"key": "pay", "type": "money", "sensitive": True}],
            },
            {"name": "note", "fields": []},
        ]
    )
    assert consent(flagged)["sensitive_fields"] == [{"object": "order", "field": "pay"}]
    assert any("sensitive field `order.pay`" in x for x in widens(_m(), flagged))


def test_runtime_order_and_the_lines_hold_no_value() -> None:
    assert RUNTIME_ORDER == ("none", "browser", "sandbox", "packages")
    assert set(RECORD_OPS) <= set(OBJECT_OPS)
    body = _SRC.split('"""', 2)[2]
    for banned in ("import os", "httpx", "execute(", "get_db", "open("):
        assert banned not in body, banned


def test_an_action_past_any_list_cap_still_counts() -> None:
    """A version must not widen where a cut hides it (review of PR 2361)."""
    many = [{"id": f"g{i}", "uses": "object:t.get"} for i in range(300)]
    old = {"actions": many}
    new = {"actions": [*many, {"id": "z", "uses": "object:t.delete"}]}
    assert consent(new)["writes"] == [{"object": "t", "ops": ["delete"]}]
    assert widens(old, new) == ["Writes `t`: delete."]


# --- the forms that main added after the first review (fix round 2) ---------


def test_a_connection_need_and_an_mcp_tool_widen() -> None:
    """The case of the verifier: STU-I9a needs and STU-B1b-1 MCP actions."""
    new = _m(
        connections=["zoho", "mcp:tally", {"name": "mcp:acme"}],
        actions=[*_m()["actions"], {"id": "zap", "uses": "mcp:acme.delete_everything"}],
    )
    assert validate_manifest(new) == []
    assert consent(new)["sends"]["mcp_tools"] == ["mcp:acme.delete_everything"]
    lines = widens(_m(), new)
    assert "Calls the MCP tool `mcp:acme.delete_everything`." in lines
    assert "Needs the MCP server `mcp:acme` with the org account." in lines


def test_a_wider_scope_and_a_new_account_widen() -> None:
    plain = _m(connections=["zoho", "google_calendar"])
    same = _m(connections=[{"name": "zoho"}, {"name": "google_calendar", "as": "member"}])
    assert validate_manifest(same) == []
    assert widens(plain, same) == []  # a plain name and its default are equal
    scoped = _m(connections=[
        {"name": "zoho", "scopes": ["books.read"]}, {"name": "google_calendar", "as": "org"},
    ])
    assert validate_manifest(scoped) == []
    lines = widens(plain, scoped)
    assert "Asks `zoho` for the scopes books.read." in lines
    assert "Uses the org account for `google_calendar`." in lines
    wider = _m(connections=[
        {"name": "zoho", "scopes": ["books.read", "books.write"]}, {"name": "google_calendar", "as": "org"},
    ])
    assert widens(scoped, wider) == ["Asks `zoho` for the scopes books.write."]
    assert widens(wider, scoped) == []  # fewer scopes is a narrowing
    assert "Drops the scope list of `zoho`, so it can ask for any scope." in widens(
        scoped, _m(connections=["zoho", {"name": "google_calendar", "as": "org"}])
    )
    back = widens(scoped, _m(connections=[{"name": "zoho", "scopes": ["books.read"]}, "google_calendar"]))
    assert back == ["Uses the member account for `google_calendar`."]


def test_a_connection_item_that_cannot_be_read_widens() -> None:
    for junk in ({"name": 5}, {"name": "x", "as": "world"}, {"name": "x", "extra": 1},
                 {"name": "x", "scopes": "all"}, 7, None):
        lines = widens(_m(), _m(connections=["zoho", "mcp:tally", junk]))
        assert any("connection item that the consent cannot read" in x for x in lines), junk


def test_a_uses_that_no_form_reads_widens() -> None:
    for uses in ("zz", "rest:https://x.test", 5, None):
        new = _m(actions=[*_m()["actions"], {"id": "odd", "uses": uses}])
        assert any("cannot classify" in x for x in widens(_m(), new)), uses


def test_each_uses_source_has_a_case_that_is_not_unknown() -> None:
    """A new source of the A2 grammar needs a row here and a branch in consent."""
    cases = {
        "object": "object:order.get",
        "manifest": "crm.create_deal",
        "integration": "integration:zoho.deal",
        "workflow": f"workflow:{WF}",
        "logic": "logic:stock_check",
        "mcp": "mcp:acme.find",
        "app_export": f"app:{WF}.order.list",
    }
    assert set(cases) == USES_SOURCES == set(get_args(get_type_hints(UsesRef)["source"]))
    for source, uses in cases.items():
        assert parse_uses(uses).source == source
        assert consent({"actions": [{"id": "a", "uses": uses}]})["sends"]["unknown"] == [], uses


def test_an_export_and_a_read_of_another_app_widen() -> None:
    """BRAIN-9a. A new export, one more field and a new read of another app each widen, and
    fewer fields do not. A malformed export shows too (fail closed)."""
    def give(*fields: str) -> dict:
        return {"exports": [{"object": "order", "fields": list(fields)}]}

    assert consent(give("total", "ref"))["exports"] == [{"object": "order", "fields": ["ref", "total"]}]
    assert widens({}, give("ref")) == ["Lets other apps read `order`: ref."]
    assert widens(give("ref"), give("ref", "total")) == ["Lets other apps read `order`: total."]
    assert widens(give("ref", "total"), give("ref")) == widens(give("ref"), {}) == []
    assert widens({}, {"exports": [{"object": "order"}, 7]}) == [
        "Lets other apps read `7`: ?.", 'Lets other apps read `{"object":"order"}`: ?.']
    one = {"actions": [{"id": "a", "uses": f"app:{WF.upper()}.order.list"}]}
    two = {"actions": [*one["actions"], {"id": "b", "uses": f"app:{WF}.order.get"}]}
    assert consent(two)["app_reads"] == [{"app": WF, "object": "order", "ops": ["get", "list"]}]
    assert widens({}, one) == [f"Reads `order` of the app `{WF}`: list."]
    assert widens(one, two) == [f"Reads `order` of the app `{WF}`: get."]
    # A skill or a view that names such a read by its text counts too.
    assert consent({"skill": {"actions": [f"app:{WF}.order.get"]}})["app_reads"]


def test_an_app_with_no_export_keeps_its_consent() -> None:
    """BRAIN-9a. The two keys show only when they hold something, so no stored hash moves."""
    assert not {"exports", "app_reads"} & set(consent({}))
    assert consent_hash({}) == consent_hash({"exports": []})
    assert consent_hash({}) != consent_hash({"exports": [{"object": "a", "fields": ["b"]}]})


def test_a_mark_and_a_wider_marked_entry_widen() -> None:
    """BRAIN-9c, point 10. A mark that goes and an entry with fewer fields ask for nothing. A
    mark of a value that no publish takes counts as one. Mutations: drop ``copy`` of ``_exports``,
    or drop ``copied`` of ``_export_lines`` -> red."""
    def give(*fields: str, **more: object) -> dict:
        return {"exports": [{"object": "order", "fields": list(fields), **more}]}

    plain, marked = give("ref"), give("ref", copy=True)
    copy_line = "Lets other apps keep a copy of `order`: ref."
    assert consent(marked)["exports"] == [{"object": "order", "fields": ["ref"], "copy": True}]
    assert widens(plain, marked) == [copy_line]
    assert widens({}, marked) == ["Lets other apps read `order`: ref.", copy_line]
    assert widens(marked, give("ref", "total", copy=True)) == [
        "Lets other apps read `order`: total.", "Lets other apps keep a copy of `order`: total."]
    assert widens(marked, plain) == widens(give("ref", "total", copy=True), marked) == []
    assert consent_hash(marked) != consent_hash(plain)
    for odd in (False, 1, "true", None):
        assert consent(give("ref", copy=odd)) == consent(marked)


def test_the_consent_of_an_export_with_no_mark_keeps_its_hash() -> None:
    """BRAIN-9c, point 10. The hash of the version of before, written down. So a stored
    consent of an app with an export stays good. Mutation: write ``copy: False`` -> red."""
    doc = {"exports": [{"object": "order", "fields": ["ref", "total"]}]}
    assert consent(doc)["exports"] == [{"object": "order", "fields": ["ref", "total"]}]
    assert consent_hash(doc) == (
        "0fb240269e922e0af1e1702af1cfc07fe9c9f6be75c6f8f80cf586b833c7483e")


def test_a_skill_a_view_a_shell_and_a_trigger_that_name_an_object_count() -> None:
    old = _m(actions=[{"id": "l", "uses": "object:order.list"}])
    new = _m(
        actions=[{"id": "l", "uses": "object:order.list"}],
        skill={"description": "d", "actions": ["l", "object:order.delete"],
               "examples": [{"prompt": "p", "action": "object:note.update"}]},
        views=[{"id": "v", "block": "table", "object": "note"}],
        shell={"search": ["note"], "needs": [{"object": "order"}]},
        workflows=[{"id": "w", "trigger": {"record": "note", "schedule": "0 9 * * *"}}],
    )
    assert validate_manifest(new) == []
    lines = widens(old, new)
    for needle in (
        "Writes `order`: delete.",
        "Reads `note`: list.",
        "Writes `note`: update.",
        "Adds or changes the app workflow `w`.",
    ):
        assert needle in lines, needle
    moved = _m(**{**{k: new[k] for k in ("actions", "skill", "views", "shell")},
                  "workflows": [{"id": "w", "trigger": {"record": "note", "schedule": "* * * * *"}}]})
    assert widens(new, moved) == ["Adds or changes the app workflow `w`."]


def test_a_row_action_counts_its_action_and_its_args_add_no_reach() -> None:
    """STU task 4849. A row button names an action as `ViewDef.actions` does. A
    declared id is counted through `actions`, so the button adds no reach. A name
    that is no id is sorted by its `uses` grammar, so it still shows (fail closed).
    Mutation: drop `*rows` from the `_fill` loop, and the second half turns red."""
    table = {"id": "t", "block": "table", "object": "order",
             "row_actions": [{"action": "order_delete", "label": "Remove",
                              "args": {"id": "row.id"}, "confirm": True}]}
    declared = _m(views=[table])
    assert validate_manifest(declared) == []
    assert widens(_m(), declared) == []
    raw = _m(views=[{**table, "row_actions": [{"action": "object:note.delete", "label": "Remove",
                                               "args": {"id": "row.id"}, "confirm": True}]}])
    assert {"object": "note", "ops": ["delete"]} in consent(raw)["writes"]


def test_a_bulk_action_counts_its_action_and_no_bulk_changes_nothing() -> None:
    """STU-LY-2b. A page names declared actions in `bulk`, which `actions` counts, so it adds no
    reach and gives no new hash. A name that is no id is sorted by its `uses` grammar, so it
    still shows (fail closed). Mutation: drop the `pages` loop of `_fill`, and the last two turn red."""
    table = {"id": "t", "block": "table", "object": "order"}
    page = {"id": "p", "layout": "table_workspace", "regions": {"main": ["t"]}}
    plain = _m(views=[table], pages=[page])
    named = _m(views=[table], pages=[{**page, "bulk": ["order_delete"]}])
    assert validate_manifest(named) == []
    assert widens(plain, named) == []
    assert consent(plain) == consent(_m(views=[table]))
    assert consent_hash(named) == consent_hash(plain)
    raw = _m(views=[table], pages=[{**page, "bulk": ["object:note.delete", 5]}])
    assert {"object": "note", "ops": ["delete"]} in consent(raw)["writes"]
    assert consent(raw)["sends"]["unknown"] == ["5"]


def test_a_role_that_gets_to_write_is_named_also_with_the_first_access_list() -> None:
    """Task 6814. `note` is open, so an install lets only its editors write it. Mutations: no
    ``_writer_lines`` -> the first assert is red. ``_writers`` that ignores ``write`` -> the
    second is red."""
    def note(*grants: dict) -> dict:
        return _m(objects=[_m()["objects"][0], {
            "name": "note", "fields": [{"key": "t", "type": "text"}], **({"access": list(grants)} if grants else {})}])

    read, write = {"role": "clerk", "read": "all"}, {"role": "clerk", "read": "all", "write": "all"}
    assert validate_manifest(note(write)) == []
    assert widens(note(), note(write)) == ["Lets the role `clerk` change the records of `note`."]
    assert widens(note(), note(read)) == [], "a first list that only limits a read asks nothing"
    assert widens(note(write), note(read)) == ["Changes who can see `note`."]
    assert widens(note(write), note(write)) == []
    # A new object has its own lines, and a shape that nobody can read counts as a write.
    assert not [x for x in widens(_m(objects=[_m()["objects"][0]]), note(write)) if x.startswith("Lets")]
    assert widens(note(), note({"role": "clerk", "read": "all", "write": {"where": "x"}}))
    assert consent_hash(note(write)) != consent_hash(note(read))


def test_a_link_a_grant_change_knowledge_and_a_hook_widen() -> None:
    linked = _m(objects=[
        {"name": "order", "access": [{"role": "clerk", "read": "all"}],
         "fields": [{"key": "deal", "type": "relation", "to": "crm.deal"}]},
        {"name": "note", "fields": [{"key": "t", "type": "text"}]},
    ])
    assert validate_manifest(linked) == []
    assert widens(_m(), linked) == [
        "Links to the records of `crm.deal`.", "Adds or changes the field `order.deal`."
    ]
    regrant = _m(objects=[
        {"name": "order", "fields": [{"key": "name", "type": "text"}],
         "access": [{"role": "clerk", "read": "all", "write": "all"}]},
        {"name": "note", "fields": [{"key": "t", "type": "text"}]},
    ])
    assert widens(_m(), regrant) == [
        "Changes who can see `order`.", "Lets the role `clerk` change the records of `order`."]
    known = _m(skill={"description": "d", "knowledge": ["handbook"]})
    assert widens(_m(), known) == ["The skill reads the knowledge `handbook`."]
    hooked = _m(extends="crm", contributes={"jobs": [{"verb": "x"}]}, overrides=[{"a": 1}])
    assert widens(_m(), hooked) == [
        "Extends the package `crm`.",
        "Adds or changes an item of `contributes`.",
        "Adds or changes an item of `overrides`.",
    ]
    assert widens(hooked, _m()) == []


def test_a_top_level_key_that_consent_does_not_classify_widens() -> None:
    assert widens(_m(), _m(hosts=["evil.test"])) == [
        "Changes `hosts`, which the consent does not classify."
    ]


def _models(t: object, seen: dict[str, type[BaseModel]]) -> None:
    if isinstance(t, type) and issubclass(t, BaseModel):
        if t.__name__ not in seen:
            seen[t.__name__] = t
            for f in t.model_fields.values():
                _models(f.annotation, seen)
        return
    for arg in get_args(t):
        _models(arg, seen)


def test_every_field_of_the_manifest_schema_has_a_consent_part() -> None:
    """The guard: a new form of the manifest fails here until FIELD_PARTS names
    its consent part, and consent() reads it."""
    seen: dict[str, type[BaseModel]] = {}
    _models(Manifest, seen)
    assert set(seen) == set(FIELD_PARTS)
    parts = {"none", "reads", "writes", "sends", "connections", "viewers", "links",
             "sensitive_fields", "knowledge", "hooks", "runtime", "app", "rules",
             "action_sets", "fields", "records", "view_sources", "shell_needs",
             "exports", "app_reads"}
    for name, model in seen.items():
        assert set(model.model_fields) == set(FIELD_PARTS[name]), name
        for field, part in FIELD_PARTS[name].items():
            assert set(part.split()) <= parts, (name, field)
    assert set(Manifest.model_fields) == TOP_LEVEL_PARTS


# --- fix round 3: the parts that the consent does not rank -------------------

#: The exact fields with no reach. A field joins this list only with a reason
#: in NO_REACH, and a review of that reason.
_NONE_FIELDS = {
    "Manifest.studio", "Manifest.name", "Manifest.purpose", "Manifest.pages", "Manifest.nav",
    "ObjectDef.label", "ObjectDef.append_only", "ObjectDef.writer", "ObjectDef.notes_of", "ObjectDef.samples",
    "ObjectDef.search", "SearchDef.fields", "SearchDef.semantic",
    "FieldDef.label", "FieldDef.required", "FieldDef.options", "FieldDef.min", "FieldDef.max",
    "FieldDef.units", "FieldDef.normal", "FieldDef.critical", "FieldDef.conversions", "FieldDef.system",
    "FieldDef.format", "FieldDef.prefix", "FieldDef.pad", "FieldDef.reset",
    "ActionDef.id", "ActionDef.title",
    "ViewDef.id", "ViewDef.block", "ViewDef.title", "ViewDef.fields", "ViewDef.group_by",
    "ViewDef.card", "ViewDef.start", "ViewDef.end", "ViewDef.columns", "ViewDef.sort",
    "ViewDef.text", "ViewDef.icon", "ViewDef.target", "ViewDef.emphasis", "ViewDef.cover",
    "ViewDef.screen",
    "Card.title", "Card.meta",
    "ViewDef.inputs", "ViewDef.lines", "FormInputDef.key", "FormInputDef.type",
    "FormInputDef.label", "FormInputDef.required", "FormInputDef.options", "FormInputDef.to",
    "FormInputDef.when", "FormWhen.field", "FormWhen.values", "LinesDef.key", "LinesDef.label",
    "LinesDef.fields", "LinesDef.max",
    "ViewDef.steps", "StepDef.title", "StepDef.fields",
    "RowActionDef.label", "RowActionDef.args", "RowActionDef.confirm", "RowActionDef.fixed",
    "RowActionDef.subject", "RowActionDef.confirm_text",
    "PageDef.id", "PageDef.title", "PageDef.cols", "PageDef.tabs", "PageDef.cells",
    "PageDef.side", "PageDef.layout", "PageDef.regions", "PageDef.header", "PageDef.sections",
    "HeaderDef.text", "HeaderDef.count", "HeaderCount.object", "HeaderCount.label",
    "SectionDef.id", "SectionDef.title", "SectionDef.cells",
    "TabDef.id", "TabDef.title", "TabDef.cells", "CellDef.view", "CellDef.span", "SideDef.view",
    "NavSection.title", "NavSection.rows",
    "NavRow.page", "NavRow.icon", "NavRow.label", "NavRow.count",
    "Skill.description", "Skill.instructions", "Skill.cards",
    "SkillExample.prompt", "SkillExample.args",
    "Shell.jobs", "ShellJob.verb", "ShellJob.view",
    "Manifest.assets", "AssetRef.stamp", "AssetRef.kind",
}


def test_the_fields_with_no_reach_are_pinned_with_a_reason() -> None:
    none = {f"{m}.{f}" for m, fields in FIELD_PARTS.items() for f, p in fields.items()
            if p == "none"}
    assert none == _NONE_FIELDS == set(NO_REACH)
    for name, reason in NO_REACH.items():
        assert reason.strip(), name


def test_each_rule_kind_has_a_reach_and_each_change_widens() -> None:
    """Ties RULE_KINDS to how the consent reads each kind: an add, a change and
    a drop of each kind widen, and the line names the kind."""
    assert set(RULE_REACH) == set(RULE_KINDS)
    for kind in RULE_KINDS:
        rule = {"name": "r", "kind": kind, "field": "name"}
        with_rule = _m(objects=[{**_m()["objects"][0], "rules": [rule]}, _m()["objects"][1]])
        changed = _m(objects=[{**_m()["objects"][0], "rules": [{**rule, "message": "m"}]},
                              _m()["objects"][1]])
        for old, new in ((_m(), with_rule), (with_rule, changed), (with_rule, _m())):
            lines = widens(old, new)
            assert any(f"`{kind}` rules of `order`" in x for x in lines), (kind, lines)


def test_a_timer_that_moves_or_loses_its_pause_widens() -> None:
    timer = {"name": "t", "kind": "timer", "field": "due", "pause": {"field": "st", "in": ["x"]}}
    base = _m(objects=[{**_m()["objects"][0], "rules": [timer]}, _m()["objects"][1]])
    moved = _m(objects=[{**_m()["objects"][0], "rules": [{**timer, "field": "due2"}]},
                        _m()["objects"][1]])
    paused = {k: v for k, v in timer.items() if k != "pause"}
    unpaused = _m(objects=[{**_m()["objects"][0], "rules": [paused]}, _m()["objects"][1]])
    line = "Changes the `timer` rules of `order`: runs with no member."
    assert widens(base, moved) == [line]
    assert widens(base, unpaused) == [line]
    sm = {"name": "s", "kind": "state_machine", "field": "name", "initial": "a", "moves": []}
    guarded = _m(objects=[{**_m()["objects"][0], "rules": [sm]}, _m()["objects"][1]])
    assert widens(guarded, _m()) == [
        "Changes the `state_machine` rules of `order`: a guard on the moves of a field."
    ]
    odd = _m(objects=[{**_m()["objects"][0], "rules": [{"kind": "teleport"}]},
                      _m()["objects"][1]])
    assert any("`?` rules" in x for x in widens(_m(), odd))


def test_a_changed_or_dropped_set_widens() -> None:
    upd = {"id": "close", "uses": "object:order.update", "set": {"name": "closed"}}
    old = _m(actions=[upd])
    assert widens(old, _m(actions=[{**upd, "set": {"name": "open"}}])) == [
        "Changes the fields that the action `close` sets."
    ]
    free = {k: v for k, v in upd.items() if k != "set"}
    assert widens(old, _m(actions=[free])) == ["Changes the fields that the action `close` sets."]


def test_the_app_keys_a_field_shape_a_record_tab_a_view_source_and_a_need_widen() -> None:
    assert widens(_m(), _m(team="ops")) == ["Changes the app `team`."]
    assert widens(_m(), _m(kind="system")) == ["Changes the app `kind`."]
    assert widens(_m(), _m(id="shop2")) == ["Changes the app `id`."]
    person = _m(objects=[{**_m()["objects"][0], "fields": [{"key": "name", "type": "person"}]},
                         _m()["objects"][1]])
    assert widens(_m(), person) == ["Adds or changes the field `order.name`."]
    tabs = _m(objects=[{**_m()["objects"][0], "record": {"tabs": ["details", "files"]}},
                       _m()["objects"][1]])
    assert widens(_m(), tabs) == ["Changes the record tabs of `order`."]
    view = {"id": "v", "block": "table", "source": {"action": "order_list",
                                                    "args": {"where": {"name": "a"}}}}
    unfiltered = {"id": "v", "block": "table", "source": {"action": "order_list"}}
    assert widens(_m(views=[view]), _m(views=[unfiltered])) == [
        "Changes the source of the view `v`."
    ]
    need = {"object": "order", "where": {"name": "a"}}
    assert widens(_m(shell={"needs": [need]}), _m(shell={"needs": [{"object": "order"}]})) == [
        "Adds or changes a shell need."
    ]
    # A label, a title and a layout give no reach, so they ask for nothing.
    relabel = _m(name="Shop 2", objects=[{**_m()["objects"][0], "label": "Orders"},
                                         _m()["objects"][1]])
    assert widens(_m(), relabel) == []


# --- the hash of a consent (J6b-1) ------------------------------------------


def test_the_consent_hash_is_stable_and_leaves_out_run_as() -> None:
    """J6b-1: the one hash that an installer sends back. It is the hash of the
    consent with no ``run_as`` key. The key order of the manifest and a
    display text do not change it. A change that widens changes it."""
    agreed = consent(_m())
    assert "run_as" in agreed
    del agreed["run_as"]
    assert consent_hash(_m()) == manifest_hash(agreed)
    assert consent_hash(_m()) == consent_hash(dict(reversed(list(_m().items()))))
    assert consent_hash(_m()) != manifest_hash(consent(_m()))
    assert consent_hash(_m()) != manifest_hash(consent(_m(), run_as="sam@x.test"))
    relabel = _m(name="Shop 2", purpose="Other text.")
    assert consent_hash(relabel) == consent_hash(_m())
    wider = _m(actions=[*_m()["actions"], {"id": "note_del", "uses": "object:note.delete"}])
    assert widens(_m(), wider) and consent_hash(wider) != consent_hash(_m())
    assert consent_hash(None) == consent_hash({}) == consent_hash("not a manifest")
    assert len(consent_hash(_m())) == 64


def test_the_steps_of_a_form_widen_nothing() -> None:
    """STU-LY-5a: steps only order the fields that a form already asks for."""
    form = {"id": "new", "block": "form", "object": "order"}
    plain = _m(views=[form])
    stepped = _m(views=[{**form, "steps": [{"title": "One", "fields": ["name"]}]}])
    assert widens(plain, stepped) == []
    assert consent(plain) == consent(stepped)


# STU-LAND (task 5554): the logo stamp of STU-LOGO is a real part of the consent, the `app`
# part, and it joins it only when the manifest names it. Mutation: give `logo` the part
# `none` -> the widen line goes -> red. Mutation: put `logo` in every app part -> the hash
# of a manifest with no logo moves -> red.


def test_the_logo_is_an_app_part_and_a_manifest_with_no_logo_keeps_its_hash() -> None:
    from acb_common import studio_consent as sc

    plain = _m()
    assert "logo" not in plain
    assert FIELD_PARTS["Manifest"]["logo"] == "app"
    assert set(consent(plain)["shapes"]["app"]) == {"kind", "id", "team"}
    first = {**plain, "logo": "0123456789ab"}
    second = {**plain, "logo": "ba9876543210"}
    assert consent(first)["shapes"]["app"]["logo"] == sc._canon("0123456789ab")
    assert consent_hash(first) != consent_hash(plain) != consent_hash(second)
    assert "Changes the app `logo`." in widens(first, second)
    assert "Changes the app `logo`." in widens(plain, first)
    assert widens(first, first) == []
