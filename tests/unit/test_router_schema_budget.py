"""Task 4367: the schema budget of the AI Router. The pure cases.

Spec: ``project-docs/specs/customer_console.md`` §4.2. The count is
``acb_schema_budget`` (task 4949 moved it out of ``customer_console``). The
route cases are in
``test_customer_console_router.py`` (R8), and the Vertex case is in
``test_router_vertex_identity.py``.

litellm's real ``unpack_defs`` is the oracle. It runs only on schemas that
it can expand fast. No test calls a provider.
"""
from __future__ import annotations

import copy
import json
import random
from pathlib import Path
from typing import Any

import acb_schema_budget as schema_budget
import pytest
from acb_schema_budget import CAP_BYTES, RULE, budget_rule, expanded_size
from litellm.litellm_core_utils.prompt_templates.common_utils import unpack_defs

from tests.unit._linear_time import assert_linear_count

#: A limit far above every graph here, so the count is exact.
_BIG = 50_000_000


def _litellm_size(schema: dict[str, Any]) -> int:
    """The oracle: the Gemini, Vertex and Bedrock path of litellm 1.103.0."""
    work = copy.deepcopy(schema)
    defs = work.pop("$defs", {})
    # The plain litellm function, even when `main` has put the bound in place.
    getattr(unpack_defs, "original", unpack_defs)(work, defs)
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
import acb_schema_budget as sb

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
    definition can bound that, so the count runs a replica of litellm's
    ``unpack_defs`` on a copy, with a work budget of a quarter of the cap.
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
        # The work budget stops the replica. Plain litellm takes 37 MB and 4 s.
        assert budget_rule(_tools(self._self_feeding(16)), None) == RULE

    def test_an_acyclic_root_definitions_table_takes_the_fast_count(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Zod and Pydantic v1 put their tables in root ``definitions``. With
        no cycle in reach every ``$ref`` expands in full, so the fast count is
        exact and the replica never runs."""
        def _no_replica(*_a: Any) -> int:
            raise AssertionError("the replica ran")

        monkeypatch.setattr(schema_budget, "_replica_size", _no_replica)
        schema = anyof_chain(8)
        assert expanded_size(schema, _BIG) == _litellm_size(schema)
        assert budget_rule(_tools(anyof_chain(16)), None) == RULE

    def test_a_large_numeric_enum_is_not_refused_by_an_estimate(self) -> None:
        """litellm's estimate counts a number as 24 bytes. The replica counts
        its digits, so this 96 KB recursive schema (288 KB expanded) passes."""
        schema = numeric_enum_tree()
        assert expanded_size(schema) == _litellm_size(schema) < CAP_BYTES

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

    def test_a_failure_in_the_replica_refuses(self) -> None:
        """Fail CLOSED (review P0). litellm fails on this view, and another
        view of the same schema may not fail."""
        schema = {"properties": {"a": {"$defs": ["x"], "type": "object"}}}
        with pytest.raises(TypeError):
            _litellm_size(schema)
        assert expanded_size(schema) == CAP_BYTES + 1
        # A `$ref` that names nothing stays as written, and litellm never
        # reads the table beside it. That is no failure.
        quiet = {"properties": {"a": {"$defs": ["x"], "$ref": "#/$defs/x"}}}
        assert expanded_size(quiet) == _litellm_size(quiet) == len(json.dumps(quiet))


def strict_bomb() -> dict[str, Any]:
    """Review P0, exactly. The ``strict`` property points at ``S: true``, so
    the expansion fails on Bedrock. Gemini deletes each ``strict`` key first,
    and the 2^30 chain then expands past 20 MB."""
    defs: dict[str, Any] = {
        f"d{i}": {"type": "object", "properties": {
            "a": {"$ref": f"#/definitions/d{i + 1}"},
            "b": {"$ref": f"#/definitions/d{i + 1}"},
        }}
        for i in range(30)
    }
    defs["d30"] = {"type": "string"}
    defs["S"] = True
    return {"type": "object", "definitions": defs, "properties": {
        "strict": {"$ref": "#/definitions/S"}, "x": {"$ref": "#/definitions/d0"},
    }}


def anyof_chain(n: int) -> dict[str, Any]:
    """Review P1: a root ``definitions`` chain of ``anyOf: [ref, ref, {} x 10]``."""
    defs: dict[str, Any] = {
        f"d{i}": {"anyOf": [{"$ref": f"#/definitions/d{i + 1}"}] * 2 + [{}] * 10}
        for i in range(n)
    }
    defs[f"d{n}"] = {"type": "string"}
    return {"type": "object", "definitions": defs,
            "properties": {"x": {"$ref": "#/definitions/d0"}}}


def numeric_enum_tree() -> dict[str, Any]:
    return {"type": "object", "definitions": {"T": {"type": "object", "properties": {
        "n": {"type": "integer", "enum": list(range(100_000, 112_000))},
        "kid": {"$ref": "#/definitions/T"},
    }}}, "properties": {"t": {"$ref": "#/definitions/T"}}}


class TestTheGeminiView:
    def test_the_strict_bomb_is_refused(self) -> None:
        assert len(json.dumps(strict_bomb())) < 4_000
        assert budget_rule(_tools(strict_bomb()), None) == RULE
        form = {"type": "json_schema", "json_schema": {"schema": strict_bomb()}}
        assert budget_rule(None, form) == RULE

    def test_the_gemini_passes_are_copied_exactly(self) -> None:
        from litellm.utils import _remove_additional_properties, _remove_strict_from_schema

        schema = {"strict": True, "type": "object", "additionalProperties": False,
                  "properties": {"strict": {"type": "string"},
                                 "o": {"additionalProperties": True},
                                 "l": [{"strict": 1, "additionalProperties": False}]}}
        expected = _remove_strict_from_schema(_remove_additional_properties(copy.deepcopy(schema)))
        assert schema_budget._gemini_view(schema) == expected
        assert schema_budget._gemini_view({"type": "string"}) is None


#: The child of :class:`TestTheCostOfOneCount`. It caps its own address space
#: at 4 GB and reports the CPU seconds and the tracemalloc peak of one count.
_COST_CHILD = r"""
import json, resource, sys, tracemalloc
resource.setrlimit(resource.RLIMIT_AS, (4 * 1024**3,) * 2)
import acb_schema_budget as sb
from tests.unit import test_router_schema_budget as t

schema = {"anyof": lambda: t.anyof_chain(16),
          "self_feeding": lambda: t.TestALiveTable._self_feeding(40),
          "strict": t.strict_bomb}[sys.argv[1]]()
tools = [{"type": "function", "function": {"name": "f", "parameters": schema}}]
tracemalloc.start()
before = resource.getrusage(resource.RUSAGE_SELF)
rule = sb.budget_rule(tools, None)
after = resource.getrusage(resource.RUSAGE_SELF)
print(json.dumps({
    "body": len(json.dumps(schema)), "refused": rule is not None,
    "cpu": (after.ru_utime + after.ru_stime) - (before.ru_utime + before.ru_stime),
    "peak": tracemalloc.get_traced_memory()[1],
}))
"""


class TestTheCostOfOneCount:
    """Review P1: a 1.5 KB to 13 KB body once cost 3 to 4.6 s of CPU and
    +50 MB. Each case runs in a child with a 4 GB address cap. The bound is
    CPU seconds, not the wall clock, with a wide margin: 2 s against about
    0.2 s measured under tracemalloc."""

    @pytest.mark.parametrize("case", ["anyof", "self_feeding", "strict"])
    def test_a_small_body_costs_little(self, case: str) -> None:
        import os
        import subprocess
        import sys

        done = subprocess.run(
            [sys.executable, "-c", _COST_CHILD, case],
            capture_output=True, text=True, timeout=300, env=os.environ.copy(), check=False,
        )
        assert done.returncode == 0, done.stderr[-2000:]
        result = json.loads(done.stdout.strip().splitlines()[-1])
        assert result["body"] < 4_000, result
        assert result["refused"], result
        assert result["cpu"] < 2.0, result
        assert result["peak"] < 64 * 2**20, result


def null_shadow_bomb(inner: bool) -> dict[str, Any]:
    """Review of f7a2b122a9: a ``null`` entry shadows a 2^30 chain. litellm
    keeps the ``$ref`` as written, and the Vertex rebuild drops the shadow."""
    schema = chain_bomb(30)
    if inner:
        schema["properties"]["x"]["definitions"] = {"D0": None}
    else:
        schema["definitions"] = {"D0": None}
    return schema


@pytest.mark.parametrize("inner", [False, True])
def test_the_count_refuses_the_null_shadow_bomb(inner: bool) -> None:
    """Review of 24fd21d863: the early count refuses both ``null`` shapes, so
    the bound does not have to pay for them."""
    tools = [{"type": "function", "function": {"name": "f",
                                                "parameters": null_shadow_bomb(inner)}}]
    assert budget_rule(tools, None) == RULE


def wild_graph(rng: random.Random) -> dict[str, Any]:
    """A random graph with every shape the three reviews found: ``null`` and
    other non-object entries, shadowed names, ``strict`` and
    ``additionalProperties`` keys, and tables below the root."""
    schema = _random_graph(rng)
    tables = [n for n in _walk_dicts(schema) if any(k in n for k in ("$defs", "definitions"))]
    for node in tables:
        for key in ("$defs", "definitions"):
            table = node.get(key)
            if not isinstance(table, dict) or not table:
                continue
            name = rng.choice(sorted(table))
            roll = rng.random()
            if roll < 0.2:
                other = "definitions" if key == "$defs" else "$defs"
                node.setdefault(other, {})[name] = rng.choice([None, 7, "x", True, {}])
            elif roll < 0.35:
                table[name] = rng.choice([None, 7, "x", True])
    for node in _walk_dicts(schema):
        roll = rng.random()
        if roll < 0.1:
            node["strict"] = rng.choice([True, {"$ref": "#/$defs/N0"}])
        elif roll < 0.2:
            node["additionalProperties"] = rng.choice([False, {"$ref": "#/$defs/N1"}])
    _spoil_tables(schema, tables, rng)
    return schema


def _spoil_tables(schema: dict[str, Any], tables: list[dict[str, Any]],
                  rng: random.Random) -> None:
    """As the verifier's generator does (review of 79acef0981): about a third
    of the entries are not a schema, and a ``null`` N0 shadows the ``$defs``
    copy."""
    for node in tables:
        for key in ("$defs", "definitions"):
            table = node.get(key)
            if isinstance(table, dict):
                for name in sorted(table):
                    if rng.random() < 1 / 3:
                        table[name] = rng.choice([None, 5, "x", [1]])
    if isinstance(schema.get("$defs"), dict) and "N0" in schema["$defs"]:
        definitions = schema.get("definitions")
        if not isinstance(definitions, dict):
            definitions = schema["definitions"] = {}
        definitions["N0"] = None


def _walk_dicts(node: Any) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    stack = [node]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            found.append(item)
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
    return found


#: The child of :class:`TestTheOutboundBodyIsBounded`. It installs the bound
#: as ``main`` does, and runs the REAL litellm transforms with no provider
#: call: Gemini's ``_map_function`` on the raw tool and on the Vertex rebuild
#: (``vertex_identity._tool``), Gemini's response schema map, Bedrock's
#: ``_bedrock_tools_pt``, and OCI's generic and Cohere tool maps. Each line it
#: prints is one path: the size of the body it built, or the error it raised.
#: Small limits make a broken bound fail in seconds (review of 86abb4ea9f):
#: 1 GB of address space and CHILD_CPU seconds of CPU. A bounded case needs
#: about 250 MB, and 5 to 9 CPU seconds on the dev box (2026-12-22).
_OUTBOUND_CHILD = r"""
import copy, json, random, resource, sys
resource.setrlimit(resource.RLIMIT_AS, (1024**3,) * 2)
cpu = int(sys.argv[3])
resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu + 1))
import acb_schema_budget as sb
from customer_console import vertex_identity as vi
from litellm.litellm_core_utils.prompt_templates.factory import _bedrock_tools_pt
from litellm.llms.oci.chat import cohere, generic
from litellm.llms.vertex_ai.gemini.vertex_and_google_ai_studio_gemini import VertexGeminiConfig
from litellm.types.llms.oci import OCIVendors
from tests.unit import test_router_schema_budget as t

sb.install_litellm_bound()
kind = sys.argv[1]
if kind == "random":
    rng = random.Random(int(sys.argv[2]))
    schemas = [t.wild_graph(rng) for _ in range(12)]
    rng = random.Random(4367_000 + int(sys.argv[2]))
    schemas += [t._random_graph(rng) for _ in range(3)]
else:
    schemas = [{
        "chain": lambda: t.chain_bomb(30), "strict": t.strict_bomb,
        "null": lambda: t.null_shadow_bomb(False), "inner_null": lambda: t.null_shadow_bomb(True),
        "self_feeding": lambda: t.TestALiveTable._self_feeding(16),
        "anyof": lambda: t.anyof_chain(30),
    }[kind]()]

def tool(schema):
    return {"type": "function", "function": {"name": "f", "parameters": copy.deepcopy(schema)}}

def vertex(schema):
    try:
        return [vi._tool(tool(schema))]
    except vi.VertexRefused:
        return None

paths = {
    "gemini": lambda s: VertexGeminiConfig()._map_function([tool(s)], optional_params={}),
    "vertex": lambda s: (VertexGeminiConfig()._map_function(vertex(s), optional_params={})
                         if vertex(s) is not None else None),
    "response": lambda s: VertexGeminiConfig()._map_response_schema(copy.deepcopy(s)),
    "bedrock": lambda s: _bedrock_tools_pt([tool(s)]),
    "oci_generic": lambda s: generic.adapt_tool_definition_to_oci_standard(
        [tool(s)], OCIVendors.GENERIC),
    "oci_cohere": lambda s: cohere._resolved_oci_parameter_schema(copy.deepcopy(s)),
}
for index, schema in enumerate(schemas):
    for name, build in paths.items():
        try:
            body = build(schema)
        except MemoryError:
            print(json.dumps({"i": index, "path": name, "raised": "MemoryError"}), flush=True)
            sys.exit(3)
        except Exception as error:
            print(json.dumps({"i": index, "path": name, "raised": type(error).__name__}))
            continue
        print(json.dumps({"i": index, "path": name,
                          "size": len(json.dumps(body, default=str))}))
"""

#: The paths the child runs, one line each.
_OUTBOUND_PATHS = 6


class TestTheOutboundBodyIsBounded:
    """The guarantee (review of f7a2b122a9). Whatever the count predicts, the
    body that litellm builds for Gemini, Vertex, Bedrock or OCI never holds an
    expansion past the cap: the expansion raises first. Measured on the real
    transforms, each case in a child with small limits, so a broken bound
    fails in seconds and not at a long timeout."""

    #: litellm adds a few keys after the expansion (``type: object`` and
    #: ``propertyOrdering``), so the built body may pass the expanded size by
    #: a linear factor. The bound is two caps. The expansion itself holds one.
    BODY_LIMIT = 2 * CAP_BYTES

    #: The CPU seconds of one child, and the wall seconds before a kill. On
    #: 2026-12-22 the old limit of 15 killed a good child on a GitHub runner
    #: (exit -24, task 6471). The memory cap stops most broken bounds first.
    CHILD_CPU = 45
    CHILD_TIMEOUT = 120

    @classmethod
    def _run(cls, *args: str) -> list[dict[str, Any]]:
        import os
        import subprocess
        import sys

        try:
            done = subprocess.run(
                [sys.executable, "-c", _OUTBOUND_CHILD, *args, str(cls.CHILD_CPU)],
                capture_output=True, text=True, timeout=cls.CHILD_TIMEOUT,
                env=os.environ.copy(), check=False,
            )
        except subprocess.TimeoutExpired:
            pytest.fail(f"the child ran past {cls.CHILD_TIMEOUT} s: an expansion is unbounded")
        # A CPU kill (SIGXCPU), a MemoryError (exit 3) or any crash is a FAIL.
        assert done.returncode == 0, (done.returncode, done.stdout[-500:], done.stderr[-2000:])
        return [json.loads(line) for line in done.stdout.splitlines() if line.startswith("{")]

    @pytest.mark.parametrize("bomb", ["chain", "strict", "null", "inner_null",
                                      "self_feeding", "anyof"])
    def test_no_bomb_leaves_the_process(self, bomb: str) -> None:
        rows = self._run(bomb, "0")
        assert len(rows) == _OUTBOUND_PATHS
        for row in rows:
            assert row.get("size", 0) <= self.BODY_LIMIT, row
        # The bound refuses each bomb on this path. ``self_feeding`` costs much
        # CPU and builds a small body, so no size and no memory cap catches it.
        vertex = [row.get("raised") for row in rows if row["path"] == "vertex"]
        assert vertex == ["SchemaTooLarge"], rows

    @pytest.mark.parametrize("seed", [1, 2, 3, 4])
    def test_no_random_graph_leaves_the_process_too_large(self, seed: str) -> None:
        rows = self._run("random", str(seed))
        assert len(rows) == _OUTBOUND_PATHS * 15
        for row in rows:
            assert row.get("size", 0) <= self.BODY_LIMIT, row

    def test_each_binding_of_litellm_is_bounded(self) -> None:
        """Each resolver is bounded at each binding. A litellm upgrade that
        adds a binding, or a new file that reads ``$ref``, fails here."""
        import importlib
        import re

        import litellm
        from customer_console import main  # noqa: F401  (installs the bound)

        root = Path(litellm.__file__).parent
        texts = {
            str(p.relative_to(root)): p.read_text(encoding="utf-8", errors="replace")
            for p in root.rglob("*.py")
        }
        expected = {
            "unpack_defs": [
                "litellm_core_utils/prompt_templates/factory.py",
                "llms/anthropic/chat/transformation.py",
                "llms/vertex_ai/common_utils.py",
            ],
            "_convert_schema_types": [],
            "_build_vertex_schema": [
                "llms/gemini/google_genai/transformation.py",
                "llms/vertex_ai/gemini/vertex_and_google_ai_studio_gemini.py",
            ],
            "flatten_top_level_schema_combinators": [],
            "_bedrock_tools_pt": ["llms/bedrock/chat/converse_transformation.py"],
            "get_optional_params": ["batch_completion/main.py", "main.py"],
            "resolve_oci_schema_refs": [
                "llms/oci/chat/cohere.py",
                "llms/oci/chat/generic.py",
            ],
        }
        for name, bound, modules in schema_budget._LITELLM_RESOLVERS:
            for module in modules:
                assert getattr(importlib.import_module(module), name) is bound, module
            sites = sorted(
                path for path, text in texts.items()
                if re.search(rf"import[^\n]*\b{name}\b|^\s+{name},\s*$", text, re.M)
            )
            assert sites == expected[name], (name, sites)
        # The full sweep: every file outside the proxy that reads `$ref`.
        # A new one is a new resolver until a person proves it is not.
        readers = sorted(
            path for path, text in texts.items()
            if re.search(r"""["']\$ref["']""", text)
            and not path.startswith(("proxy/", "types/proxy/"))
        )
        assert readers == [
            "litellm_core_utils/prompt_templates/common_utils.py",  # unpack_defs, flatten
            "llms/base_llm/base_utils.py",  # rewrites a $ref string, inlines none
            "llms/oci/common_utils.py",  # resolve_oci_schema_refs
        ], readers


@pytest.mark.parametrize("seed", range(20))
def test_the_oci_copy_matches_litellm(seed: int) -> None:
    """The bounded OCI resolver gives litellm's output on the oracle graphs
    and on the wild graphs. litellm runs only when the copy passed, so it
    never runs a bomb."""
    from litellm.llms.oci.common_utils import resolve_oci_schema_refs

    plain = getattr(resolve_oci_schema_refs, "original", resolve_oci_schema_refs)
    for schema in (_random_graph(random.Random(4367_000 + seed)),
                   wild_graph(random.Random(seed))):
        try:
            bounded = schema_budget._bounded_resolve_oci_schema_refs(copy.deepcopy(schema))
        except schema_budget.SchemaTooLarge:
            continue
        assert bounded == plain(copy.deepcopy(schema))


@pytest.mark.parametrize("seed", range(60))
def test_our_expansion_matches_litellm(seed: int) -> None:
    """Task 7075: the bound runs our copy of ``unpack_defs``. The output is
    litellm's, on the oracle graphs and on the wild graphs. litellm runs only
    when our copy passed."""
    plain = getattr(unpack_defs, "original", unpack_defs)
    for schema in (_random_graph(random.Random(7075_000 + seed)),
                   wild_graph(random.Random(seed))):
        ours, theirs = copy.deepcopy(schema), copy.deepcopy(schema)
        try:
            schema_budget._bounded_unpack_defs(ours, ours.pop("$defs", {}))
        except schema_budget.SchemaTooLarge:
            continue
        except Exception as error:
            with pytest.raises(type(error)):
                plain(theirs, theirs.pop("$defs", {}))
            continue
        plain(theirs, theirs.pop("$defs", {}))
        assert ours == theirs


def _wide(count: int) -> dict[str, Any]:
    """A schema with *count* definitions."""
    return {"type": "object", "$defs": {f"d{i}": {"type": "string"} for i in range(count)},
            "properties": {f"p{i}": {"$ref": f"#/$defs/d{i}"} for i in range(count)}}


def test_a_wide_schema_takes_memory_in_proportion() -> None:
    """Task 7075: bounded memory for tool schemas."""
    import tracemalloc

    def peak(count: int) -> int:
        schema = _wide(count)
        defs = schema.pop("$defs")
        tracemalloc.start()
        try:
            schema_budget._bounded_unpack_defs(schema, defs)
            return tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()

    small, large = peak(500), peak(2000)
    assert large < 6 * small, (small, large)
    assert large < 5_000_000


def _typed(depth: int, kinds: list[Any]) -> dict[str, Any]:
    node: dict[str, Any] = {"type": "string"}
    for _ in range(depth):
        node = {"type": kinds, "properties": {"a": node}, "required": ["a"]}
    return node


@pytest.mark.parametrize("kinds", [["object", "null"], ["object", "array"], ["object"] * 3,
                                   ["object", "string", 5]])
@pytest.mark.parametrize("depth", [1, 3, 6])
def test_a_list_of_types_gives_litellms_output(kinds: list[Any], depth: int) -> None:
    schema_budget.install_litellm_bound()
    bound = schema_budget._bounded_convert_schema_types
    ours, theirs = _typed(depth, kinds), _typed(depth, kinds)
    with pytest.MonkeyPatch.context() as patch:
        bound(ours)
        patch.setattr("litellm.llms.vertex_ai.common_utils._convert_schema_types", bound.original)
        bound.original(theirs)
    assert ours == theirs


def test_a_large_schema_with_nullable_levels_passes() -> None:
    from litellm.llms.vertex_ai.common_utils import _build_vertex_schema

    schema_budget.install_litellm_bound()
    schema = _typed(12, ["object", "null"])
    schema["properties"]["a"]["properties"]["b"] = {"type": "string", "description": "x" * 300_000}
    assert len(json.dumps(_build_vertex_schema(schema))) > 300_000


@pytest.mark.parametrize("schema", [
    _typed(28, ["object", "array"]),
    {"type": ["array"] * 2000, "items": {"type": "string", "description": "x" * 2000}},
])
def test_a_schema_past_the_cap_is_refused_before_litellm(monkeypatch, schema) -> None:
    from litellm.llms.vertex_ai.common_utils import _build_vertex_schema

    schema_budget.install_litellm_bound()
    monkeypatch.setattr(schema_budget._bounded_convert_schema_types, "original",
                        lambda *a, **k: pytest.fail("litellm made the copies"))
    with pytest.raises(schema_budget.SchemaTooLarge):
        _build_vertex_schema(copy.deepcopy(schema))


def test_the_count_has_a_limit_of_its_own_steps() -> None:
    size = 400
    schema = {"$defs": {f"d{i}": {"$ref": f"#/$defs/d{(i + 1) % size}"} for i in range(size)},
              "properties": {f"p{i}": {"$ref": "#/$defs/d0"} for i in range(size)}}
    assert schema_budget.budget_rule([{"function": {"parameters": schema}}], None)
    few = {**schema, "properties": {"p": {"$ref": "#/$defs/d0"}}}
    assert schema_budget.budget_rule([{"function": {"parameters": few}}], None) is None


#: One model of each vendor family, for the net in ``get_optional_params``.
_VENDORS = [
    ("gemini", "gemini-2.5-flash"), ("vertex_ai", "gemini-2.5-flash"),
    ("gemini", "gemini-1.5-pro"), ("anthropic", "claude-sonnet-4-5"),
    ("bedrock", "anthropic.claude-3-5-sonnet-20240620-v1:0"),
    ("fireworks_ai", "accounts/fireworks/models/llama-v3p1-8b-instruct"),
    ("openai", "gpt-4o"), ("groq", "llama-3.3-70b-versatile"),
    ("mistral", "mistral-large-latest"), ("deepseek", "deepseek-chat"),
]


def _map(vendor: str, model: str, **asked: Any) -> dict[str, Any]:
    import litellm

    return litellm.utils.get_optional_params(
        model=model, custom_llm_provider=vendor, drop_params=True, **copy.deepcopy(asked))


def _tool(schema: Any, name: str = "t") -> dict[str, Any]:
    return {"type": "function", "function": {"name": name, "parameters": schema}}


@pytest.mark.parametrize(("vendor", "model"), _VENDORS)
def test_the_net_changes_no_real_request(monkeypatch, vendor: str, model: str) -> None:
    import importlib

    schema_budget.install_litellm_bound()
    schemas = _real_schemas()
    asked = [{"tools": [_tool(s, f"t{i}")]} for i, s in enumerate(schemas)]
    asked.append({"tools": [_tool(s, f"t{i}") for i, s in enumerate(schemas)]})
    asked += [{"response_format": {"type": "json_schema", "json_schema": {"name": "x", "schema": s}}}
              for s in schemas[:40]]

    def outcome(one: dict[str, Any]) -> str:
        try:
            return json.dumps(_map(vendor, model, **one), default=str)
        except schema_budget.SchemaTooLarge:
            raise
        except Exception as error:  # litellm's own refusal, the same on both sides
            return type(error).__name__

    ours = [outcome(one) for one in asked]
    for name, bound, modules in schema_budget._LITELLM_RESOLVERS:
        for module in modules:
            monkeypatch.setattr(importlib.import_module(module), name, bound.original)
    assert ours == [outcome(one) for one in asked]


_LONG = "x" * 9_000


@pytest.mark.parametrize("schema", [
    {"type": "object", "properties": {"a": {
        "description": _LONG, "anyOf": [{"type": "string"}] * 200}}},
    {"type": "object", "properties": {"a": {
        "description": _LONG, "type": ["string", "number"] * 100}}},
    {"type": "object", "properties": {"a": {"anyOf": [{"type": "null"}] * 2_001}}},
])
def test_the_result_for_gemini_has_a_limit(schema: Any) -> None:
    schema_budget.install_litellm_bound()
    with pytest.raises(schema_budget.SchemaTooLarge):
        _map("gemini", "gemini-2.5-flash", tools=[_tool(schema)])


def test_all_tools_of_one_request_share_one_limit(monkeypatch) -> None:
    schema_budget.install_litellm_bound()
    one = {"type": "object", "properties": {"a": {
        "description": "x" * 3_000, "anyOf": [{"type": "string"}] * 200}}}
    tools = [_tool(one, f"t{i}") for i in range(5)]
    assert schema_budget.budget_rule(tools, None) is None
    assert _map("gemini", "gemini-2.5-flash", tools=tools[:2])
    built: list[int] = []
    bound = schema_budget._bounded_build_vertex_schema
    monkeypatch.setattr(bound, "original",
                        lambda *a, real=bound.original: built.append(1) or real(*a))
    with pytest.raises(schema_budget.SchemaTooLarge):
        _map("gemini", "gemini-2.5-flash", tools=tools)
    assert len(built) == 4  # It stops at the tool that passes the limit.
    assert schema_budget._request.get() is None


@pytest.mark.parametrize("held", ["tools", "response_format"])
@pytest.mark.parametrize(("vendor", "model"), _VENDORS)
def test_a_second_try_maps_what_the_caller_sent(vendor: str, model: str, held: str) -> None:
    import litellm

    schema_budget.install_litellm_bound()
    fields = {f"p{i}": {"type": ["string", "integer", "null"], "description": "A field."}
              for i in range(5)}
    schema = {"type": "object", "$defs": {"A": {"type": "string"}},
              "properties": {**fields, "a": {"$ref": "#/$defs/A"}}}
    given: dict[str, Any] = {"tools": {"tools": [_tool(schema)]}, "response_format": {
        "response_format": {"type": "json_schema",
                            "json_schema": {"name": "x", "schema": schema}}}}[held]
    sent = copy.deepcopy(given)
    tries = [json.dumps(litellm.utils.get_optional_params(
        model=model, custom_llm_provider=vendor, drop_params=True, **given),
        default=str, sort_keys=True) for _ in range(3)]
    assert given == sent
    assert len(set(map(len, tries))) == 1


def test_a_value_that_does_not_copy_stays() -> None:
    held = [object(), (x for x in ())]
    assert schema_budget._own_copy(held) is held
    assert schema_budget._own_copy(dict) is dict


def test_a_step_that_nobody_listed_ends_in_an_error(monkeypatch) -> None:
    schema_budget.install_litellm_bound()
    grown = {"tools": [_tool({"description": "x" * (schema_budget._REQUEST_BYTES + 1)})]}
    monkeypatch.setattr(schema_budget._bounded_get_optional_params, "original",
                        lambda **asked: grown)
    with pytest.raises(schema_budget.SchemaTooLarge):
        _map("openai", "gpt-4o", tools=[_tool({"type": "object"})])


def _union(size: int, slash: str) -> dict[str, Any]:
    fields = {f"p{i}": {"type": "string"} for i in range(size)}
    return {"type": "object",
            "anyOf": [{"$ref": f"#/$defs/a{slash}{i}"} for i in range(size)],
            "$defs": {**{f"a{slash}{i}": {"type": "object", "allOf": [{"$ref": "#/$defs/all"}]}
                         for i in range(size)},
                      "all": {"type": "object", "properties": fields}}}


@pytest.mark.parametrize("slash", ["", "/"])
def test_the_merge_for_openai_has_a_limit(monkeypatch, slash: str) -> None:
    from litellm.litellm_core_utils.prompt_templates import common_utils

    schema_budget.install_litellm_bound()
    small = _union(20, slash)
    bound = schema_budget._bounded_flatten
    assert common_utils.flatten_top_level_schema_combinators(small) == bound.original(small)
    monkeypatch.setattr(bound, "original", lambda schema: pytest.fail("litellm merged it"))
    with pytest.raises(schema_budget.SchemaTooLarge):
        common_utils.flatten_top_level_schema_combinators(_union(400, slash))


def test_the_count_of_a_merge_has_a_limit_of_its_own() -> None:
    """The count reads each target once, and each step of it costs."""
    items = {"allOf": [None] * 2_000, "anyOf": [None] * 2_000}
    refs = [{"$ref": f"{'x' * i}#/$defs/a"} for i in range(1, 40)]
    schema_budget._merge_work({"type": "object", "anyOf": refs, "$defs": {"a": items}})
    many = {f"a{i}": items for i in range(80)}
    with pytest.raises(schema_budget._Over):
        schema_budget._merge_work({
            "type": "object", "$defs": many, "anyOf": [{"$ref": f"#/$defs/{n}"} for n in many]})


def test_each_reference_is_read_as_litellm_reads_it() -> None:
    from litellm.litellm_core_utils.prompt_templates import common_utils

    root = {"$defs": {"a": {"n": 1}, "b/c": {"n": 2}}, "definitions": {"a": {"n": 3}}, "x": {"a": {}}}
    seen: list[Any] = []
    own = schema_budget._own_entries
    for ref in ("#/$defs/a", "#/$defs/b/c", "#/definitions/a", "x#/$defs/a", "$defs/a",
                "#/x/a", "#/$defs", "#", "", "#/#/$defs/a"):
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(schema_budget, "_own_entries", lambda n: seen.append(n) or own(n))
            patch.setattr(schema_budget, "_objects", lambda value: iter(()))
            seen.clear()
            schema_budget._merge_work({**root, "anyOf": [{"$ref": ref}]})
        target = common_utils._resolve_local_schema_ref(root, ref)
        assert seen[1:-1] == [] and len(seen) == (1 if target is None else 2), ref
        assert target is None or target in seen, ref


def test_a_schema_that_holds_itself_ends() -> None:
    circle: dict[str, Any] = {"type": "object"}
    circle["properties"] = {"a": circle}
    assert schema_budget._too_many_branches(circle) is False


def _real_schemas() -> list[Any]:
    """Real schemas with ``$defs``: the models of the Console and of the MCP SDK,
    and the Studio manifest. Then the usual recursive shapes: a tree, a filter
    with two kinds that hold each other, and a linked list of an older writer."""
    from customer_console import main
    from mcp import types
    from pydantic import BaseModel

    found = [json.loads((Path(__import__("acb_common").__file__).parent
                         / "studio_manifest.schema.json").read_text(encoding="utf-8"))]
    for module in (main, types):
        for model in vars(module).values():
            if isinstance(model, type) and issubclass(model, BaseModel) and model is not BaseModel:
                try:
                    found.append(model.model_json_schema())
                except Exception:
                    continue
    text = {"type": "string"}
    found += [
        {"type": "object", "properties": {"root": {"$ref": "#/$defs/Node"}}, "$defs": {"Node": {
            "type": "object", "required": ["name"], "properties": {
                "name": text, "children": {"type": "array", "items": {"$ref": "#/$defs/Node"}}}}}},
        {"type": "object", "properties": {"filter": {"$ref": "#/$defs/Group"}}, "$defs": {
            "Group": {"type": "object", "properties": {
                "or": {"type": "array", "items": {"$ref": "#/$defs/Rule"}}}},
            "Rule": {"anyOf": [{"$ref": "#/$defs/Group"}, {
                "type": "object", "properties": {"field": text, "equals": text}}]}}},
        {"type": "object", "properties": {"first": {"$ref": "#/$defs/Item"}}, "$defs": {
            "Item": {"type": "object", "properties": {"value": text, "next": {
                "anyOf": [{"$ref": "#/$defs/Item"}, {"type": "null"}]}}}}},
    ]
    return [s for s in found if "$defs" in s]


def test_real_schemas_give_the_same_bytes_on_each_path(monkeypatch) -> None:
    """Task 7075: the vendor gets what it got before, byte for byte."""
    from litellm.litellm_core_utils.prompt_templates import common_utils, factory
    from litellm.llms.vertex_ai import common_utils as vertex

    schema_budget.install_litellm_bound()
    plain = getattr(unpack_defs, "original", unpack_defs)

    def built(schema: Any) -> list[str]:
        tool = {"type": "function", "function": {"name": "f", "parameters": schema}}
        return [json.dumps(vertex._build_vertex_schema(copy.deepcopy(schema))),
                json.dumps(factory._bedrock_tools_pt([copy.deepcopy(tool)]))]

    schemas = _real_schemas()
    assert len(schemas) > 40 and any(schema_budget._names_that_reach_a_cycle(s["$defs"])[0]
                                     for s in schemas)
    ours = [built(s) for s in schemas]
    for module in (common_utils, vertex):
        monkeypatch.setattr(module, "unpack_defs", plain)
    assert ours == [built(s) for s in schemas]


def test_a_real_gemini_call_uses_the_shared_table(monkeypatch) -> None:
    """The bound sits at the name that the Gemini path reads."""
    from litellm.llms.vertex_ai.common_utils import _build_vertex_schema

    schema_budget.install_litellm_bound()
    monkeypatch.setattr(schema_budget._bounded_unpack_defs, "original",
                        lambda *a, **k: pytest.fail("litellm's own function ran"))
    built = _build_vertex_schema(_wide(3))
    assert "$ref" not in json.dumps(built) and len(built["properties"]) == 3


class TestTheCountRunsOnce:
    """Review P1. The count runs ONCE, in ``main.chat_completions``. That
    route is a ``def``, so it runs on a worker thread, and the count comes
    after the gates and before any provider work. ``signed_call`` runs on the
    event loop for a stream, so it must not count."""

    #: The Console package. Task 4949 moved the count out of it, so the
    #: count's own file is not here, and ``main`` is its only caller.
    _PKG = Path(__import__("customer_console").__file__).parent

    def test_only_main_calls_the_count(self) -> None:
        callers = sorted(
            p.name for p in self._PKG.glob("*.py")
            if "schema_budget" in p.read_text(encoding="utf-8")
        )
        assert callers == ["main.py"]

    def test_the_count_sits_after_the_gates_in_a_sync_route(self) -> None:
        import ast
        import inspect

        from customer_console import main

        assert not inspect.iscoroutinefunction(main.chat_completions)
        source = inspect.getsource(main.chat_completions)
        calls = [n.func.id for n in ast.walk(ast.parse(source))
                 if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)]
        assert calls.count("_refuse_a_schema_past_the_budget") == 1
        gates = source.index("_preflight_gates(")
        count = source.index("_refuse_a_schema_past_the_budget(")
        assert gates < source.index("_raise_spend_refusal(") < count
        # Before the stream opens and before the buffered walk runs.
        assert count < source.index("_open_stream_or_release(")
        # Task 5675: the buffered walk runs through `_call_chain`, on the
        # serving loop, and never through `asyncio.run`.
        assert count < source.index("_call_chain(")
        assert "asyncio.run(" not in source

    def test_only_the_completion_request_carries_a_schema(self) -> None:
        """A new door with ``tools`` or an object ``response_format`` must
        call the count too. This lists the request models that carry one."""
        import typing

        import pydantic
        from customer_console import main

        carriers = sorted(
            name for name, model in vars(main).items()
            if isinstance(model, type) and issubclass(model, pydantic.BaseModel)
            and model.__module__ == main.__name__
            and ("tools" in model.model_fields or (
                "response_format" in model.model_fields
                and "dict" in str(typing.get_type_hints(model).get("response_format"))))
        )
        assert carriers == ["CompletionRequest"]


def _objects_after(schema: dict[str, Any]) -> int:
    """The objects and lists of *schema* after litellm's own ``unpack_defs``."""
    work = copy.deepcopy(schema)
    getattr(unpack_defs, "original", unpack_defs)(work, work.pop("$defs", {}))
    return schema_budget._json_size(work, _BIG, schema_budget._OBJECTS)


def _uses(definition: dict[str, Any], times: int) -> dict[str, Any]:
    return {"type": "object", "$defs": {"D": definition},
            "properties": {f"p{i}": {"$ref": "#/$defs/D"} for i in range(times)}}


#: 100 objects and lists for each use. The root of a schema has 2 more.
_HUNDRED: dict[str, Any] = {"anyOf": [{}] * 98}


class TestTheNumberOfObjects:
    """A schema has a limit for its objects too, below the limit of its bytes."""

    def test_one_use_more_is_refused(self):
        most = schema_budget._MOST_OBJECTS
        schema = _uses(_HUNDRED, most // 100)
        assert _objects_after(schema) == most + 2
        assert expanded_size(schema) < CAP_BYTES
        assert budget_rule([_tool(schema)], None) == RULE
        schema["properties"].popitem()
        assert budget_rule([_tool(schema)], None) is None

    def test_the_schemas_of_one_request_count_together(self):
        half = _tool(_uses(_HUNDRED, 260))
        assert budget_rule([half], None) is None
        assert budget_rule([half, half], None) == RULE
        answer = {"json_schema": {"schema": half["function"]["parameters"]}}
        assert budget_rule([half], answer) == RULE

    @pytest.mark.parametrize("seed", range(40))
    def test_the_count_is_that_of_litellm(self, seed):
        schema = _random_graph(random.Random(7080_000 + seed))
        if expanded_size(schema) > CAP_BYTES:
            return
        view = schema_budget._view_size(schema, _BIG, by=schema_budget._OBJECTS)
        assert view == _objects_after(schema)

    @pytest.mark.parametrize(("kinds", "objects"), [
        (["string"], 1), (["string", "null"], 1), (["string", "integer"], 3),
        (["string", "integer", "null"], 4)])
    def test_a_list_of_types_counts_as_what_it_becomes(self, kinds, objects):
        assert schema_budget._json_size({"type": kinds}, 99, schema_budget._OBJECTS) == objects + 1

    def test_a_list_of_types_has_the_limit_in_each_step(self):
        schema = _uses({"type": ["string"] * 1_000}, 60)
        assert expanded_size(schema) < CAP_BYTES
        assert budget_rule([_tool(schema)], None) == RULE
        wide = {"properties": {str(i): {"type": ["string"] * 1_000} for i in range(101)}}
        with pytest.raises(schema_budget._Over):
            schema_budget._convert_work(wide, CAP_BYTES)
        wide["properties"].popitem()
        wide["properties"].popitem()
        schema_budget._convert_work(wide, CAP_BYTES)

    @pytest.mark.parametrize(("name", "hidden"), [("additionalProperties", False), ("A", None)])
    def test_each_view_has_the_limit(self, name, hidden):
        """The first table hides an entry of the second one in the raw view only."""
        schema = {"$defs": {name: _HUNDRED}, "definitions": {name: hidden},
                  "properties": {str(i): {"$ref": f"#/$defs/{name}"} for i in range(500)}}
        assert schema_budget._view_size(schema, _BIG, by=schema_budget._OBJECTS) < 1_000
        assert expanded_size(schema) < CAP_BYTES
        assert budget_rule([_tool(schema)], None) == RULE

    def test_a_schema_that_is_a_list_has_the_limit(self):
        assert budget_rule([_tool([{}] * schema_budget._MOST_OBJECTS)], None) == RULE

    def test_a_recursive_table_still_passes(self):
        """The work of the replica is in bytes for both counts."""
        node = {"type": "object", "description": "x" * 2_000, "properties": {
            "next": {"$ref": "#/definitions/Node"}, "text": {"type": "string"}}}
        schema = {"definitions": {"Node": node}, "properties": {
            str(i): {"$ref": "#/definitions/Node"} for i in range(20)}, "type": "object"}
        assert 2 * schema_budget._MOST_OBJECTS < expanded_size(schema) * 5 < 5 * CAP_BYTES
        assert not schema_budget._too_many_objects([_tool(schema)], None)
        assert budget_rule([_tool(schema)], None) is None

    def test_the_steps_of_one_request_count_together(self):
        part = [{}] * (schema_budget._MOST_OBJECTS * 3 // 2)
        schema_budget._measure("unpack", part)
        with schema_budget._one_request():
            schema_budget._measure("unpack", part)
            schema_budget._measure("vertex", part)
            with pytest.raises(schema_budget.SchemaTooLarge):
                schema_budget._measure("unpack", part)

    def test_the_refusal_names_each_limit(self):
        for limit in (CAP_BYTES, schema_budget._MOST_OBJECTS, schema_budget._MOST_BRANCHES):
            assert f"{limit:,}" in RULE

    def test_the_copies_count_as_objects(self):
        """Each of the two types keeps its own copy of what is below it."""
        node = {"type": ["object", "array"], "properties": {
            str(i): {"properties": {}} for i in range(30_000)}}
        with pytest.raises(schema_budget._Over):
            schema_budget._convert_work(node, 100 * CAP_BYTES)
        del node["type"]
        schema_budget._convert_work(node, 100 * CAP_BYTES)

    @pytest.mark.parametrize("limit", ["bytes", "objects"])
    def test_the_schemas_of_one_request_share_the_work(self, limit):
        """Three schemas that each pass alone do not pass together."""
        kinds = ["object", "array"]
        node = ({"type": kinds, "additionalProperties": {"description": "x" * 400_000}}
                if limit == "bytes" else
                {"type": kinds, "additionalProperties": {"enum": [{}] * 20_000}})
        for _ in range(3):
            schema_budget._bounded_convert_schema_types(json.loads(json.dumps(node)))
        with schema_budget._one_request():
            for _ in range(2):
                schema_budget._bounded_convert_schema_types(json.loads(json.dumps(node)))
            with pytest.raises(schema_budget.SchemaTooLarge):
                schema_budget._bounded_convert_schema_types(json.loads(json.dumps(node)))

    @pytest.mark.parametrize("seed", range(40))
    def test_the_sum_is_near_the_number_of_objects_in_the_result(self, seed):
        """Nested copies count one time. The rule of ``_objects_of`` leaves out the list
        around the types, so the sum may be a little lower."""
        rng = random.Random(seed)

        def make(depth: int) -> dict[str, Any]:
            node: dict[str, Any] = {"type": rng.choice(
                ["object", "array", ["object", "array"], ["object", "string"],
                 ["array", "object", "string", "null"], ["string", "integer"]])}
            if depth:
                for key in rng.sample(["properties", "items", "additionalProperties", "enum",
                                       "anyOf"], 3):
                    if key == "properties":
                        node[key] = {str(i): make(depth - 1) for i in range(rng.randrange(1, 4))}
                    elif key in ("enum", "anyOf"):
                        node[key] = [{"title": "x"} for _ in range(rng.randrange(1, 5))]
                    else:
                        node[key] = make(depth - 1)
            return node

        schema = make(4)
        sums: dict[str, int] = {}
        schema_budget._convert_work(schema, 100 * CAP_BYTES, sums)
        schema_budget._bounded_convert_schema_types(schema)
        written = schema_budget._json_size(schema, 100 * CAP_BYTES, schema_budget._OBJECTS)
        assert 0.85 * written - 5 <= sums["convert objects"] <= 1.1 * written + 5, (written, sums)

    def test_many_usual_tools_share_the_work(self):
        fields = {f"f{i}": {"type": ["object", "array", "string", "null"], "description": "x" * 40,
                            "additionalProperties": {"type": "string"}} for i in range(20)}
        with schema_budget._one_request():
            for _ in range(200):
                schema_budget._bounded_convert_schema_types(
                    json.loads(json.dumps({"type": "object", "properties": fields})))

    def test_a_list_below_the_limit_passes(self):
        """A list as a schema counts its objects, not its bytes."""
        assert not schema_budget._too_many_objects([_tool([{}] * 20_000)], None)

    def test_the_expansion_has_the_limit_too(self):
        """For a caller that has no ``budget_rule`` in front."""
        schema = _uses(_HUNDRED, 2 * schema_budget._MOST_OBJECTS // 100 + 1)
        with pytest.raises(schema_budget.SchemaTooLarge):
            schema_budget._bounded_unpack_defs(schema, schema.pop("$defs"))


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


def test_a_null_target_is_counted_as_litellm_keeps_it() -> None:
    """Review of 406d719de1: on the raw path litellm keeps the ``$ref`` node of
    a ``null`` target, siblings included. The raw view must count it."""
    schema = {
        "properties": {"x": {"$ref": "#/definitions/T", "description": "d" * 1_500_000}},
        "$defs": {"T": {}},
        "definitions": {"T": None},
    }
    assert expanded_size(schema, _BIG) >= _litellm_size(schema)


#: The verifier's seed-21 graph (review of 406d719de1). litellm's raw and
#: Gemini views are 101 bytes each.
_SEED_21 = json.loads(
    '{"type":"object","properties":{"root":{"$ref":"#/definitions/N0"}},"$defs":'
    '{"N0":{"type":"string"},"N1":{"type":"object","properties":{"p0":{"$ref":'
    '"#/definitions/N1"}}},"N2":null,"N3":{"type":"object","properties":{"p0":'
    '{"type":"object","properties":{"p0":{"$ref":"#/$defs/N1"},"p1":{"$ref":'
    '"#/$defs/N3","description":"xxxxxxxxxxxx"}}},"p1":{"$ref":"#/$defs/N0"},'
    '"p2":{"type":"integer","enum":[1,2.5,"\u00e9"]}}}},"definitions":{"N0":null}}'
)


def test_the_count_is_never_below_litellm_on_the_seed_21_graph() -> None:
    raw = _litellm_size(_SEED_21)
    gemini = _litellm_size(schema_budget._gemini_view(_SEED_21) or _SEED_21)
    assert (raw, gemini) == (101, 101)
    assert expanded_size(_SEED_21, _BIG) >= max(raw, gemini)


@pytest.mark.parametrize("seed", range(40))
def test_the_count_is_never_below_litellm_on_wild_graphs(seed: int) -> None:
    """Review of 406d719de1: the wild graphs hold ``null`` entries and
    shadowed names, where one view read low."""
    schema = wild_graph(random.Random(seed))
    if expanded_size(schema, 2_000_000) > 2_000_000:
        return
    try:
        plain = _litellm_size(schema)
    except (AttributeError, TypeError):
        return  # litellm crashes on a bool or scalar target, so no body is sent
    assert expanded_size(schema, _BIG) >= plain


@pytest.mark.parametrize("seed", range(40))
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
