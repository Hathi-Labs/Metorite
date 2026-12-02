"""Task 4367: the schema budget of the AI Router. The pure cases.

Spec: ``project-docs/specs/customer_console.md`` §4.2. The count is
``customer_console.schema_budget``. The route cases are in
``test_customer_console_router.py`` (R8), and the Vertex case is in
``test_router_vertex_identity.py``.

litellm's real ``unpack_defs`` is the oracle. It runs only on schemas that
it can expand fast. No test calls a provider.
"""
from __future__ import annotations

import copy
import json
import random
from typing import Any

import pytest
from customer_console import schema_budget
from customer_console.schema_budget import CAP_BYTES, RULE, budget_rule, expanded_size
from litellm.litellm_core_utils.prompt_templates.common_utils import unpack_defs

from tests.unit._linear_time import assert_linear_count

#: A limit far above every graph here, so the count is exact.
_BIG = 50_000_000


def _litellm_size(schema: dict[str, Any]) -> int:
    """The oracle: the Gemini, Vertex and Bedrock path of litellm 1.103.0."""
    work = copy.deepcopy(schema)
    defs = work.pop("$defs", {})
    unpack_defs(work, defs)
    return len(json.dumps(work))


def chain_bomb(n: int) -> dict[str, Any]:
    """``$defs`` where each D_i holds two ``$ref`` to D_{i+1}. It grows as 2^n."""
    defs: dict[str, Any] = {
        f"D{i}": {"type": "object", "properties": {
            "a": {"$ref": f"#/$defs/D{i + 1}"},
            "b": {"$ref": f"#/$defs/D{i + 1}"},
        }}
        for i in range(n)
    }
    defs[f"D{n}"] = {"type": "string"}
    return {"type": "object", "properties": {"x": {"$ref": "#/$defs/D0"}}, "$defs": defs}


def _tools(*schemas: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {"type": "function", "function": {"name": f"f{i}", "parameters": s}}
        for i, s in enumerate(schemas)
    ]


def count_steps(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """A spy on the count: one entry for each node or ``$ref`` it opens.

    The count of steps reads no clock, so load cannot move it. The
    ``test_no_new_clock_flakes.py`` fence refuses a wall-clock budget.
    """
    steps = [0]
    real = schema_budget._FastCount._enter

    def _spy(self: Any, *args: Any) -> Any:
        steps[0] += 1
        return real(self, *args)

    monkeypatch.setattr(schema_budget._FastCount, "_enter", _spy)
    return steps


class TestTheBomb:
    def test_the_n30_chain_is_refused_in_a_few_hundred_steps(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """2^30 copies, counted in steps in proportion to n. On a dev box the
        refusal takes under 1 ms, and the route answers in under 10 ms."""
        schema = chain_bomb(30)
        assert len(json.dumps(schema)) < 4_000
        steps = count_steps(monkeypatch)
        assert budget_rule(_tools(schema), None) == RULE
        assert 0 < steps[0] < 500, steps[0]

    def test_the_steps_grow_linearly_with_the_chain(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        steps = count_steps(monkeypatch)

        def _work(n: int) -> int:
            steps[0] = 0
            # A limit far above 2^n, so the count never stops early.
            assert expanded_size(chain_bomb(n), 10 ** 200) > 2 ** n
            return steps[0]

        assert_linear_count(_work, 400)

    def test_the_same_schema_as_a_response_format_is_refused(self) -> None:
        form = {"type": "json_schema", "json_schema": {"name": "r", "schema": chain_bomb(30)}}
        assert budget_rule(None, form) == RULE
        assert budget_rule(None, {"type": "json_object", "response_schema": chain_bomb(30)}) == RULE

    def test_a_small_chain_is_counted_exactly(self) -> None:
        for n in (1, 4, 10):
            assert expanded_size(chain_bomb(n), _BIG) == _litellm_size(chain_bomb(n))

    def test_the_cap_is_a_sum_over_the_request(self) -> None:
        # n=14 expands to about 1.08 MB, and n=13 to about half of that.
        assert expanded_size(chain_bomb(13), _BIG) < CAP_BYTES
        assert budget_rule(_tools(chain_bomb(13)), None) is None
        form = {"type": "json_schema", "json_schema": {"schema": chain_bomb(13)}}
        assert budget_rule(_tools(chain_bomb(13)), form) == RULE
        assert budget_rule(_tools(chain_bomb(13), chain_bomb(13)), None) == RULE

    def test_an_anthropic_shaped_tool_is_counted(self) -> None:
        assert budget_rule([{"name": "f", "input_schema": chain_bomb(30)}], None) == RULE

    def test_a_long_chain_does_not_meet_the_stack_limit(self) -> None:
        defs = {f"D{i}": {"properties": {"a": {"$ref": f"#/$defs/D{i + 1}"}}} for i in range(5000)}
        schema = {"$ref": "#/$defs/D0", "$defs": defs}
        assert expanded_size(schema) <= CAP_BYTES

    def test_the_count_stops_past_the_limit(self) -> None:
        assert expanded_size(chain_bomb(30)) == CAP_BYTES + 1
        assert expanded_size(chain_bomb(30), 500) == 501


#: The child of :class:`TestALongChainStaysSmall`. It caps its own address
#: space at 4 GB, so a regression fails the child and never the box.
_CHAIN_CHILD = r"""
import json, resource, sys, tracemalloc
resource.setrlimit(resource.RLIMIT_AS, (4 * 1024**3,) * 2)
from customer_console import schema_budget as sb

kind, n = sys.argv[1], int(sys.argv[2])
defs = {f"D{i}": {"type": "object", "properties": {"a": {"$ref": f"#/$defs/D{i + 1}"}}}
        for i in range(n)}
defs[f"D{n}"] = {"type": "string"}
if kind == "leaf":
    for i in range(n):
        defs[f"D{i}"]["properties"]["l"] = {"$ref": "#/$defs/Leaf"}
    defs["Leaf"] = {"type": "string"}
schema = {"$ref": "#/$defs/D0", "$defs": defs}
steps = [0]
real = sb._FastCount._enter
def spy(self, *args):
    steps[0] += 1
    return real(self, *args)
sb._FastCount._enter = spy
tracemalloc.start()
size = sb.expanded_size(schema)
peak = tracemalloc.get_traced_memory()[1]
print(json.dumps({"body": len(json.dumps(schema)), "size": size,
                  "steps": steps[0], "peak": peak}))
"""


class TestALongChainStaysSmall:
    """A chain of links with ONE ``$ref`` each and no cycle (review of
    12d1538096). Each frame once held its own copy of the path, so n links
    held n^2/2 names: 16,000 links (931 KB) met a 4 GB cap. The count now
    keeps one shared path set.

    Each case runs in its own process with a 4 GB address cap, not in the
    xdist worker. ``tracemalloc`` measures the peak, so the fence reads no
    clock."""

    @staticmethod
    def _run(kind: str, n: int) -> dict[str, int]:
        import os
        import subprocess
        import sys

        done = subprocess.run(
            [sys.executable, "-c", _CHAIN_CHILD, kind, str(n)],
            capture_output=True, text=True, timeout=300, env=os.environ.copy(), check=False,
        )
        assert done.returncode == 0, done.stderr[-2000:]
        result: dict[str, int] = json.loads(done.stdout.strip().splitlines()[-1])
        return result

    @pytest.mark.parametrize(("kind", "n"), [("linear", 16_000), ("linear", 30_000),
                                             ("leaf", 16_000)])
    def test_memory_and_steps_stay_in_proportion(self, kind: str, n: int) -> None:
        result = self._run(kind, n)
        # The bodies are 1.2 to 2.4 MB, so a body of under 1 MB is inside them.
        assert result["body"] > CAP_BYTES, result
        assert result["steps"] <= 5 * n, result
        assert result["peak"] < 64 * 2**20, result
        if (kind, n) == ("linear", 16_000):
            assert result["size"] <= CAP_BYTES, result


class TestALiveTable:
    """A ``definitions`` table in the tree grows while litellm reads it.

    litellm copies the entry as it is at that moment. Twelve ``$ref`` to the
    entry inside the entry grow to 1.7 MB, with no chain at all. No size per
    definition can bound that, so the count runs litellm on a copy.
    """

    @staticmethod
    def _self_feeding(k: int) -> dict[str, Any]:
        body = {f"p{i}": {"$ref": "#/definitions/A"} for i in range(k)}
        return {
            "type": "object",
            "definitions": {"A": {"type": "object", "properties": body}},
            "properties": {"x": {"$ref": "#/definitions/A"}},
        }

    def test_the_growth_is_counted(self) -> None:
        for k in (2, 4, 8):
            schema = self._self_feeding(k)
            assert expanded_size(schema, _BIG) == _litellm_size(schema)

    def test_the_large_growth_is_refused(self) -> None:
        # litellm's own byte budget stops the copy, so the work stays in
        # proportion to the cap. Plain litellm takes 37 MB and 4 s here.
        assert budget_rule(_tools(self._self_feeding(16)), None) == RULE

    def test_a_property_named_definitions_is_counted_exactly(self) -> None:
        schema = {"type": "object", "$defs": {"A": {"type": "string"}}, "properties": {
            "definitions": {"type": "array", "items": {"$ref": "#/$defs/A"}},
        }}
        assert expanded_size(schema) == _litellm_size(schema)

    def test_a_python_cycle_is_refused_and_never_walked(self) -> None:
        # JSON cannot hold one, and litellm would walk it forever.
        schema: dict[str, Any] = {"type": "object", "definitions": {"A": {}}}
        schema["properties"] = {"self": schema}
        assert expanded_size(schema) == CAP_BYTES + 1

    def test_a_schema_that_litellm_cannot_read_is_its_literal_size(self) -> None:
        # litellm fails on a `$defs` that is not an object, on the real path
        # too, so nothing is copied.
        schema = {"properties": {"a": {"$defs": ["x"], "$ref": "#/$defs/x"}}}
        assert expanded_size(schema) == len(json.dumps(schema))


class TestNormalSchemasPass:
    def test_a_diamond_under_the_cap(self) -> None:
        schema = {
            "type": "object",
            "properties": {"l": {"$ref": "#/$defs/L"}, "r": {"$ref": "#/$defs/R"}},
            "$defs": {
                "L": {"properties": {"c": {"$ref": "#/$defs/C"}}},
                "R": {"properties": {"c": {"$ref": "#/$defs/C"}}},
                "C": {"type": "string", "description": "shared"},
            },
        }
        assert expanded_size(schema) == _litellm_size(schema)
        assert budget_rule(_tools(schema), None) is None

    def test_a_cyclic_tree_type(self) -> None:
        schema = {
            "$ref": "#/$defs/Node",
            "$defs": {"Node": {"type": "object", "properties": {
                "children": {"type": "array", "items": {"$ref": "#/$defs/Node"}},
                "value": {"type": "string"},
            }}},
        }
        assert expanded_size(schema) == _litellm_size(schema)
        assert budget_rule(_tools(schema), None) is None

    def test_a_100kb_pydantic_schema(self) -> None:
        schema = pydantic_schema_100kb()
        assert len(json.dumps(schema)) > 100_000
        assert expanded_size(schema) == _litellm_size(schema) < CAP_BYTES
        assert budget_rule(_tools(schema), {"type": "json_schema",
                                            "json_schema": {"schema": schema}}) is None

    def test_no_schema_is_no_count(self) -> None:
        assert budget_rule(None, None) is None
        assert budget_rule([], {"type": "text"}) is None
        assert budget_rule([{"type": "function", "function": {"name": "f"}}], None) is None


def pydantic_schema_100kb() -> dict[str, Any]:
    """A real Pydantic v2 schema of over 100 KB: many models, nested and shared.

    Each model holds a shared leaf model, a list of it and one model of the
    level below. So the expansion is about three times the schema.
    """
    from typing import Literal

    import pydantic

    leaf = pydantic.create_model(
        "Leaf",
        name=(str, pydantic.Field(description="The name of the leaf item.")),
        kind=(Literal["a", "b", "c"], "a"),
        size=(int | None, None),
    )
    fields: dict[str, Any] = {}
    for i in range(80):
        model_fields: dict[str, Any] = {
            f"field_{j}": (str | None, pydantic.Field(None, description=f"Field {j} of model {i}."))
            for j in range(12)
        }
        model_fields["main"] = (leaf | None, None)
        model_fields["leaves"] = (list[leaf], pydantic.Field(default_factory=list))
        if i % 2:
            model_fields["below"] = (fields[f"m{i - 1}"][0] | None, None)
        fields[f"m{i}"] = (pydantic.create_model(f"Model{i}", **model_fields), None)
    root = pydantic.create_model(
        "Root", **{name: (model | None, None) for name, (model, _) in fields.items()})
    return root.model_json_schema()


# ── The count is never below litellm ─────────────────────────────────────────


def _random_graph(rng: random.Random) -> dict[str, Any]:
    """A small random ``$defs`` graph: fan-out, cycles, unknown names and
    siblings next to a ``$ref``. Some graphs hold a table inside the tree."""
    names = [f"N{i}" for i in range(rng.randint(2, 6))]

    def ref(pool: list[str]) -> dict[str, Any]:
        roll = rng.random()
        target = rng.choice(pool) if roll < 0.85 else "Missing"
        holder = rng.choice(["$defs", "$defs", "definitions"])
        node: dict[str, Any] = {"$ref": f"#/{holder}/{target}"}
        if rng.random() < 0.2:
            node["description"] = "x" * rng.randint(0, 30)
        return node

    def body(depth: int) -> dict[str, Any]:
        props: dict[str, Any] = {}
        for i in range(rng.randint(1, 3)):
            roll = rng.random()
            if roll < 0.45:
                props[f"p{i}"] = ref(names)
            elif roll < 0.6 and depth < 2:
                props[f"p{i}"] = body(depth + 1)
            elif roll < 0.75:
                props[f"p{i}"] = {"type": "array", "items": ref(names)}
            elif roll < 0.85:
                props[f"p{i}"] = {"anyOf": [ref(names), {"type": "null"}]}
            else:
                props[f"p{i}"] = {"type": rng.choice(["string", "integer"]), "enum": [1, 2.5, "é"]}
        return {"type": "object", "properties": props}

    defs = {n: body(0) for n in names}
    schema: dict[str, Any] = {"type": "object", "properties": {"root": ref(names)}}
    roll = rng.random()
    if roll < 0.55:
        schema["$defs"] = defs
    elif roll < 0.8:
        schema["definitions"] = defs
    else:
        half = len(names) // 2
        schema["$defs"] = {n: defs[n] for n in names[:half]}
        schema["properties"]["inner"] = {
            "type": "object", "$defs": {n: defs[n] for n in names[half:]},
            "properties": {"q": ref(names)},
        }
    return copy.deepcopy(schema)


@pytest.mark.parametrize("seed", range(20))
def test_the_count_is_never_below_litellm(seed: int) -> None:
    rng = random.Random(4367_000 + seed)
    tried = 0
    while True:
        tried += 1
        assert tried < 200, "no small graph in 200 tries"
        schema = _random_graph(rng)
        # The oracle copies every target, so it runs only on a graph that
        # the count finds small.
        if expanded_size(schema, 2_000_000) <= 2_000_000:
            break
    assert expanded_size(schema, _BIG) >= _litellm_size(schema)


def test_the_rule_quotes_nothing_from_a_request() -> None:
    secret = "SECRET-VALUE-4367"
    schema = chain_bomb(30)
    schema["$defs"]["D0"]["description"] = secret
    schema["$defs"][secret] = {"type": "string"}
    rule = budget_rule(_tools(schema), None)
    assert rule == RULE
    assert secret not in RULE
    for word in ("D0", "D29", "$defs/", "f0"):
        assert word not in RULE
    assert f"{CAP_BYTES:,}" in RULE


def test_the_count_never_changes_its_input() -> None:
    schema = chain_bomb(12)
    before = json.dumps(schema)
    schema_budget.request_size(_tools(schema), {"type": "json_schema",
                                                "json_schema": {"schema": schema}})
    assert json.dumps(schema) == before
