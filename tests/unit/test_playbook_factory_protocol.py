"""Fence: the kit page `kit/factory-protocol` and the prompt `factory_protocol`.

SF-11 (task 4319, ``software_factory.md`` §5.4). R7: this file is the fence.

The page states the five facts that a session sends so the agent map shows the
line of work. This test compares the page with the input schemas and the tuples
of ``agent_edge/tools.py``, in both directions:

* Each field table equals the properties of its schema object: the field names,
  the need and the values or limits.
* Each sentence that states a value or a tool is built from its source.
* Outside those two, the page holds no number and no unknown backticked name.
* Each line of the worked example passes the input check of the edge
  (``tools.check_input``), the one that a real call meets.

:func:`problems` returns each difference. ``TestTheFenceTurnsRed`` gives it a
changed page and a changed schema, and each change gives a difference.

Mutations (R7), each turns the named test red:

* F1. ``RUN_ROLES`` of ``tools.py`` loses or gains a value:
  ``test_the_page_agrees_with_the_tools``.
* F2. ``problems`` drops the table comparison:
  ``test_a_changed_schema_turns_the_fence_red``.
* F3. The page states another limit or another value:
  ``test_the_page_agrees_with_the_tools``.
* F4. Drop the page from the prompt topics:
  ``test_the_prompt_carries_the_page``.
"""

from __future__ import annotations

import inspect
import json
import re

import pytest
from acb_playbook import load_topic
from agent_edge import playbook_prompts, tools
from gateway.routes.projects.filters import AGENT_RUN_STALE_AFTER_S

PAGE = "kit/factory-protocol"


def _schema(name: str) -> dict:
    return tools.TOOLS[name].input_schema


def _props(name: str) -> dict:
    return _schema(name)["properties"]


def _objects() -> dict[str, tuple[dict, set[str] | None]]:
    """``{table header: (schema object, the fields the table covers)}``.

    None means that the table covers each property of the object.
    """
    waiting = _props("post_agent_activity")["waiting"]
    handoff = _props("release_task")["handoff"]
    plan = _schema("set_run_plan")
    return {
        "Field of `waiting`": (waiting, None),
        "Key of `waiting.ref`": (waiting["properties"]["ref"], None),
        "Field of `handoff`": (handoff, None),
        "Key of `handoff.to`": (handoff["properties"]["to"], None),
        "Field of `claim_task` and `start_agent_run`": (_schema("claim_task"), {"role"}),
        "Field of `report_job`": (_schema("report_job"), None),
        "Field of `set_run_plan`": (plan, None),
        "Field of one step in `steps`": (plan["properties"]["steps"]["items"], None),
    }


def _pattern_words(pattern: str) -> str:
    """The words of the page for one pattern. A new pattern raises, so a
    person must say it on the page."""
    # Literal keys: a changed pattern finds no words, so the fence turns red.
    return {
        r"^[A-Za-z0-9._:-]+$": "only `A-Z a-z 0-9 . _ : -`",
        "^[^\\x00-\\x1f\\x7f-\\x9f]+$": "no control characters",
        r"^https://[^\s]+$": "starts with `https://`",
        r"^[A-Za-z0-9._-]{1,100}/[A-Za-z0-9._-]{1,100}#[1-9][0-9]{0,9}$": "form `owner/repo#N`",
        # FLEET-9: the box of a switch and a masked name.
        tools._SWITCH_BOX_PATTERN: "no `@`, no control or format characters",
        tools._SWITCH_ACCOUNT_PATTERN: "a masked name, form `a***@example.com`",
    }[pattern]


def render(schema: dict) -> str:
    """The cell "Values and limits" that the page must hold for one field."""
    if "enum" in schema:
        return ", ".join(f"`{value}`" for value in schema["enum"])
    kind = schema["type"]
    if kind == "object":
        return "object"
    if kind == "integer":
        return f"{schema['minimum']} to {schema['maximum']}"
    if kind == "array":
        return f"at most {schema['maxItems']} steps"
    assert kind == "string", kind
    pattern = schema.get("pattern")
    if pattern == tools._UUID_PATTERN:
        return "uuid"
    low, high = schema.get("minLength"), schema["maxLength"]
    words = f"{'at most' if low is None else f'{low} to'} {high} characters"
    return words if pattern is None else f"{words}, {_pattern_words(pattern)}"


def expected_rows(schema: dict, covered: set[str] | None) -> list[tuple[str, str, str]]:
    one_key = schema.get("minProperties") == 1 and schema.get("maxProperties") == 1
    required = set(schema.get("required", ()))
    return [
        (
            f"`{name}`",
            "one key" if one_key else "required" if name in required else "optional",
            render(field),
        )
        for name, field in schema["properties"].items()
        if covered is None or name in covered
    ]


def tables(body: str) -> dict[str, list[tuple[str, ...]]]:
    """``{first header cell: rows}`` of each Markdown table of the page."""
    found: dict[str, list[tuple[str, ...]]] = {}
    current: list[tuple[str, ...]] | None = None
    for line in body.split("\n"):
        if not line.startswith("|"):
            current = None
            continue
        cells = tuple(cell.strip() for cell in line.strip().strip("|").split("|"))
        if current is None:
            assert cells[1:] == ("Need", "Values and limits"), cells
            assert cells[0] not in found, cells[0]
            current = found[cells[0]] = []
        elif not set(cells[0]) <= {"-", ":"}:
            current.append(cells)
    return found


def _joined(values: tuple[str, ...]) -> str:
    quoted = [f"`{value}`" for value in values]
    return ", ".join(quoted[:-1]) + " or " + quoted[-1]


def _takers(field: str) -> set[str]:
    """The tools whose input holds *field*."""
    return {n for n, t in tools.TOOLS.items() if field in t.input_schema.get("properties", {})}


def _role_takers() -> set[str]:
    """The tools whose ``role`` is the role of a session, not of a member."""
    return {
        n
        for n, t in tools.TOOLS.items()
        if t.input_schema.get("properties", {}).get("role", {}).get("enum") == list(tools.RUN_ROLES)
    }


def _names(named: tuple[str, ...], found: set[str]) -> str:
    """The page text of the tools *named*. Another set of tools gives a text that
    no page holds, and that names the tools."""
    if set(named) != found:
        return f"(the tools are {sorted(found)})"
    return " and ".join(f"`{name}`" for name in named)


def _job_cap() -> str:
    """The cap of open jobs, from the fixed refusal text of the edge."""
    found = re.search(r"already has ([0-9]+) open jobs", tools.TEXT_JOB_CAP)
    assert found is not None, tools.TEXT_JOB_CAP
    return found.group(1)


def pins() -> list[str]:
    """Each sentence of the page that states a value or a tool, from its source."""
    state = tools.REVIEW_STATE_DETAIL
    for word in (*tools.REVIEW_VERDICTS, *tools.JOB_STATES):
        state = re.sub(rf"\b{word}\b", f"`{word}`", state)
    passed, failed = tools.JOB_STATES[-2:]
    return [
        f"Only an activity of type {_joined(tools.WAITING_TYPES)} takes `waiting`.",
        f"with {_names(('post_agent_activity',), _takers('waiting'))}"
        " before a wait of more than 2 minutes",
        f"{_names(('release_task', 'finish_agent_run'), _takers('handoff'))} take `handoff`.",
        f"{_names(('claim_task', 'start_agent_run'), _role_takers())} take `role`.",
        f"send `topology` with {_names(('set_run_plan',), _takers('topology'))}",
        "A refused holder gets 422, and nothing changes.",
        "A refused taker gets 422. Then there is no release and no finish.",
        "for 24 hours. It reads only the newest handoff note of each task.",
        "A report under a run of another connection gets 403.",
        "A report under a run of another member gets 404.",
        "A link with a user name or a password gets 422.",
        "Post a `thought` at least once a minute, or the map shows your run as idle after"
        f" {AGENT_RUN_STALE_AFTER_S // 60} minutes.",
        f"at most {_job_cap()} open jobs. One more gets 429.",
        f"`{passed}` and `{failed}` are final.",
        "`verdict`, `round` and `pr` come together, only with kind `review` and a state of"
        f" `{passed}` or `{failed}`.",
        state,
    ]


def _vocabulary() -> set[str]:
    """The backticked names that the page can hold, beside tools and topics."""
    words = {"waiting", "waiting.ref", "handoff", "handoff.to", "steps", "[]", "owner/repo#N"}
    for schema, _covered in _objects().values():
        for name, field in schema["properties"].items():
            words.add(name)
            words.update(field.get("enum", ()))
    words.update(tools.WAITING_TYPES)
    words.update(_props("post_agent_activity")["type"]["enum"])
    # The id that a claim gives back: the page says where `run_id` comes from.
    words.update(tools.TOOLS["claim_task"].output_schema["properties"])
    words.update(tools.TOOLS["claim_task"].input_schema["properties"])
    words.update(tools.TOOLS["start_agent_run"].input_schema["properties"])
    return words


_BLOCK = re.compile(r"^```[a-z]*\n(.*?)^```\n", re.S | re.M)


def example_calls(body: str) -> list[tuple[str, dict]]:
    """``(tool, input)`` of each line of the worked example of the page."""
    found = []
    for block in _BLOCK.findall(body):
        for line in block.splitlines():
            name, _, raw = line.partition(" ")
            found.append((name, json.loads(raw)))
    return found


def example_problems(body: str) -> list[str]:
    """Each line of the example that the edge would refuse."""
    try:
        calls = example_calls(body)
    except ValueError as exc:
        return [f"an example line is not a tool name and one JSON object: {exc}"]
    if not calls:
        return ["the page holds no example"]
    found = []
    for name, args in calls:
        if name not in tools.TOOLS:
            found.append(f"an example calls no tool: {name}")
            continue
        try:
            tools.check_input(tools.TOOLS[name].input_schema, args)
        except tools.ToolError as exc:
            found.append(f"the edge refuses an example of {name}: {exc}")
    return found


def problems(body: str) -> list[str]:
    """Each difference between the page *body* and the tools."""
    found: list[str] = []
    objects = _objects()
    have = tables(body)
    if set(have) != set(objects):
        found.append(f"tables: {sorted(set(have) ^ set(objects))}")
    for header, (schema, covered) in objects.items():
        want = expected_rows(schema, covered)
        if have.get(header) != want:
            found.append(f"{header}: page {have.get(header)} and tools {want}")
    found.extend(example_problems(body))
    text_only = _BLOCK.sub("", body)
    prose = "\n".join(line for line in text_only.split("\n") if not line.startswith("|"))
    rest = prose
    for sentence in pins():
        if sentence not in prose:
            found.append(f"missing sentence: {sentence}")
        rest = rest.replace(sentence, " ")
    # A number outside a table belongs to a pinned sentence, which is gone now.
    for number in re.findall(r"(?<![\w-])\d+(?![\w-])", rest):
        found.append(f"a number with no source: {number}")
    for word in re.findall(r"`([^`\n]+)`", prose):
        if word in _vocabulary() or word in tools.TOOLS or load_topic(word) is not None:
            continue
        found.append(f"a name with no source: {word}")
    return found


def _body() -> str:
    topic = load_topic(PAGE)
    assert topic is not None
    return topic.body


def test_the_page_agrees_with_the_tools():
    assert problems(_body()) == []


def test_the_example_sends_the_five_facts_in_a_working_order():
    calls = example_calls(_body())
    assert [name for name, _ in calls] == [
        "claim_task",
        "set_run_plan",
        "report_job",
        "post_agent_activity",
        "report_job",
        "post_agent_activity",
        "report_job",
        "report_job",
        "report_job",
        "finish_agent_run",
    ]
    claim, plan, start, wait, end, back, review, queued, merged, finish = [a for _, a in calls]
    # The wait ends after its job: the next line is a plain thought.
    assert back["type"] == "thought" and "waiting" not in back
    assert claim["role"] in tools.RUN_ROLES
    assert plan["topology"] in tools.RUN_TOPOLOGIES
    # The wait names a job that is open at that moment, and it ends after.
    assert wait["waiting"]["ref"]["job"] == start["job_id"] == end["job_id"]
    assert (start["state"], end["state"]) == ("running", "passed")
    assert (review["kind"], review["verdict"], review["state"]) == ("review", "approve", "passed")
    # No job stays open at the finish, which would abandon it.
    assert queued["job_id"] == merged["job_id"] and merged["state"] == "passed"
    assert set(finish["handoff"]["to"]) == {"lane"} and finish["handoff"]["next"]


def test_the_two_tools_of_a_pair_take_one_schema():
    """One table covers two tools, so their schemas must be equal."""
    assert _props("release_task")["handoff"] == _props("finish_agent_run")["handoff"]
    assert _props("claim_task")["role"] == _props("start_agent_run")["role"]


def test_the_schemas_hold_each_tuple_of_the_five_facts():
    """The enum cells come from the schemas. This pins the schemas to the tuples."""
    waiting = _props("post_agent_activity")["waiting"]["properties"]
    assert waiting["on"]["enum"] == list(tools.WAITING_ON)
    assert waiting["until_minutes"]["maximum"] == tools.MAX_WAITING_MINUTES
    assert waiting["note"]["maxLength"] == tools.MAX_WAITING_NOTE
    to = _props("release_task")["handoff"]["properties"]["to"]
    assert tuple(to["properties"]) == tools.HANDOFF_TO_KEYS
    assert _props("claim_task")["role"]["enum"] == list(tools.RUN_ROLES)
    job = _props("report_job")
    assert job["kind"]["enum"] == list(tools.JOB_KINDS)
    assert job["state"]["enum"] == list(tools.JOB_STATES)
    assert job["verdict"]["enum"] == list(tools.REVIEW_VERDICTS)
    assert job["round"]["maximum"] == tools.REVIEW_ROUND_MAX
    plan = _props("set_run_plan")
    assert plan["topology"]["enum"] == list(tools.RUN_TOPOLOGIES)
    assert plan["steps"]["maxItems"] == tools.MAX_PLAN_STEPS
    step = plan["steps"]["items"]["properties"]
    assert step["content"]["maxLength"] == tools.MAX_PLAN_STEP
    assert step["status"]["enum"] == list(tools.PLAN_STATUSES)


def test_the_rules_with_no_schema_home_hold_in_the_code():
    """The rules of the page that only the server or a tool text states."""
    from gateway.routes.projects import agent_runs, agent_summary

    assert agent_runs._wait_ref_refused("run").status_code == 422
    assert agent_runs._handoff_to_refused("run").status_code == 422
    assert (403, tools.CHILD_OTHER_CONNECTION_DETAIL) in tools._JOB_DETAILS
    assert (429, tools.JOB_CAP_DETAIL) in tools._JOB_DETAILS
    assert int(_job_cap()) == agent_runs.MAX_OPEN_JOBS
    waiting = _props("post_agent_activity")["waiting"]["description"]
    assert "wait of more than 2 minutes" in waiting and "your next activity" in waiting
    assert "ends a wait" in tools.TOOLS["set_run_plan"].description
    assert "Send a shorter wait" in tools.WAITING_TEXTS["waiting_too_long"]
    to = _props("release_task")["handoff"]["properties"]["to"]["description"]
    assert "for 24 hours" in to
    assert "DISTINCT ON (a.task_id)" in agent_summary._MAP_HANDOFFS_SQL
    assert "role = COALESCE(CAST(:role AS text), role)" in agent_runs._SET_PLACE_SQL
    assert "role = NULL" in agent_runs._CLEAR_LABEL_SQL
    assert "topology = COALESCE(" in inspect.getsource(agent_runs.set_run_plan)
    assert agent_runs.JOB_PERSON_REFUSED.startswith("Only an agent reports a job")
    assert agent_runs.clean_job_link("https://ci.example/run/1?t=x#y") == (
        "https://ci.example/run/1"
    )
    record = agent_runs.review_record(
        agent_runs.JobIn(
            job_id="r1",
            kind="review",
            name="review",
            state="passed",
            verdict="approve",
            round=1,
            pr="Acme/App#12",
        )
    )
    assert record is not None and record["review_pr"] == "acme/app#12"
    assert "off for this organization" in tools.TEXT_JOB_RUN_NOT_FOUND


def test_the_page_names_no_flag_and_no_rule_of_one_repository():
    text = _body()
    assert not re.search(r"_ORGS|\bS[WF]-\d|\.sh\b|\.py\b|merge bot|hand_over|premerge", text)


@pytest.mark.parametrize("slug", ["kit/team-setup", "patterns/topologies", "index"])
def test_the_page_is_pointed_to(slug):
    topic = load_topic(slug)
    assert topic is not None and f"`{PAGE}`" in topic.body


def test_the_prompt_carries_the_page():
    prompt = playbook_prompts.PROMPTS["factory_protocol"]
    assert prompt.topics == (PAGE,)
    assert prompt.scope == "projects:read" and prompt.argument is None
    text = playbook_prompts.text(prompt, None)
    assert "--- Playbook: Kit: the factory protocol (version " in text
    assert _body() in text


class TestTheFenceTurnsRed:
    @pytest.mark.parametrize(
        ("old", "new"),
        [
            ("1 to 120", "1 to 90"),
            ("at most 200 characters", "at most 500 characters"),
            ("`ci`, `review`", "`ci`, `build`, `review`"),
            (", `merger`", ""),
            ("| `job` | one key |", "| `task` | one key |"),
            ("| `steps` | required |", "| `steps` | optional |"),
            ("1 to 1000 characters", "1 to 4000 characters"),
            ("`changes`, `block`", "`changes`, `reject`"),
            ("| `pr` | optional | 1 to 212 characters, form `owner/repo#N` |\n", ""),
            ("`approve` goes with state `passed`", "`approve` goes with state `failed`"),
            ("at most 20 open jobs", "at most 50 open jobs"),
            ("gets 403", "gets 404"),
            ("`thought`, `action` or `response`", "`thought` or `action`"),
            ("for 24 hours", "for 48 hours"),
            ("`release_task` and `finish_agent_run`", "`release_task`"),
            ("An empty list, `[]`, clears the plan.", "Send `plan_reset` after 7 days."),
            # The worked example: a value, a field and a call that the edge refuses.
            ('"state": "running"', '"state": "runing"'),
            ('"ref": {"job": "ci-42"}', '"ref": {"task": "ci-42"}'),
            ('finish_agent_run {"run_id"', 'finish_agent_run {"run"'),
        ],
    )
    def test_a_changed_page_turns_the_fence_red(self, old, new):
        body = _body()
        assert old in body, old
        assert problems(body.replace(old, new, 1)) != []

    @pytest.mark.parametrize(
        ("tool", "path", "key", "value"),
        [
            ("report_job", ("round",), "maximum", 999),
            ("report_job", ("kind",), "enum", ["github_action"]),
            ("report_job", ("name",), "maxLength", 41),
            ("claim_task", ("role",), "enum", [*tools.RUN_ROLES, "planner"]),
            ("post_agent_activity", ("waiting", "until_minutes"), "maximum", 240),
            ("release_task", ("handoff", "to", "lane"), "maxLength", 41),
            ("set_run_plan", ("steps",), "maxItems", 31),
            ("set_run_plan", ("topology",), "enum", ["pipeline"]),
        ],
    )
    def test_a_changed_schema_turns_the_fence_red(self, monkeypatch, tool, path, key, value):
        assert problems(_body()) == []
        node = _props(tool)[path[0]]
        for name in path[1:]:
            node = node["properties"][name]
        monkeypatch.setitem(node, key, value)
        assert problems(_body()) != []

    def test_a_new_field_turns_the_fence_red(self, monkeypatch):
        monkeypatch.setitem(
            _props("report_job"), "attempt", {"type": "integer", "minimum": 1, "maximum": 9}
        )
        assert problems(_body()) != []

    def test_a_new_required_field_turns_the_fence_red(self, monkeypatch):
        monkeypatch.setitem(_schema("set_run_plan"), "required", ["run_id", "steps", "topology"])
        assert problems(_body()) != []
