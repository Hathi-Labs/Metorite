#!/usr/bin/env python
"""Print the token cost of each tool pack (WS-67 STL-2, D244 item 8).

    uv run python scripts/pack_tokens.py

A report only. STL-2b (task 4906, owner answer eb8f620d) dropped the stored
table and its golden. The budget measures each pack at run time
(``orchestrator._tool_injection.measure_pack``, kept by
``tool_packs.pack_cost``), so no file can go stale.

For each pack of ``acb_skills.tool_packs.PACKS``, the cost is the schema tokens
of the tools that its owner module builds, plus the tokens of its rules block.
The script names each agent in ``NARROWING_AGENTS``, so it prints the cost of
each tool of the family: the most that a pack can cost. It never prices a tool
NAME: ``SKILL_FAMILIES[slug]["tools"]`` holds names only, and a price of names
once gave a false 57,405 tokens.
Spec: ``project-docs/specs/one_assistant_context.md`` §11.5.2.
"""
from __future__ import annotations

import argparse
import contextlib
import sys
from collections.abc import Iterator


@contextlib.contextmanager
def _every_narrow_tool() -> Iterator[None]:
    """Name each agent in ``NARROWING_AGENTS`` for the block, then put the
    value back. The owner reads the flag when it builds its tools."""
    from acb_common import get_settings

    settings = get_settings()
    before = getattr(settings, "narrowing_agents", "")
    object.__setattr__(settings, "narrowing_agents", "*")
    try:
        yield
    finally:
        object.__setattr__(settings, "narrowing_agents", before)


def measure() -> dict[str, int]:
    """The schema and rules tokens of each pack, in the order of ``PACKS``.

    Raises ``RuntimeError`` when an owner does not load, or when its build
    misses a tool name of the family. A table of part of a pack would let the
    budget pass a request that it must refuse."""
    from acb_llm.context import count_message_tokens
    from acb_skills import tool_packs
    from acb_skills.skill_families import SKILL_FAMILIES
    from acb_skills.tool_guard import tool_name
    from orchestrator._maf_mcp import schema_tokens
    from orchestrator._tool_injection import _owner_pack_tools, _pack_owner_module

    out: dict[str, int] = {}
    with _every_narrow_tool():
        for slug in tool_packs.PACKS:
            if not tool_packs.is_pack(slug):
                continue
            owner = str(SKILL_FAMILIES[slug]["owner"])
            module = _pack_owner_module(owner)
            if module is None:
                raise RuntimeError(f"pack {slug}: the owner {owner} did not load")
            functions = list(_owner_pack_tools(slug, owner, module))
            names = list(SKILL_FAMILIES[slug]["tools"])
            missing = sorted(set(names) - {tool_name(fn) for fn in functions})
            if missing:
                raise RuntimeError(f"pack {slug}: the owner built no tool for {missing}")
            rules = tool_packs.rules_for(slug)
            rule_tokens = (count_message_tokens([{"role": "system", "content": rules}])
                           if rules else 0)
            out[slug] = int(schema_tokens(functions)) + int(rule_tokens)
    return out


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__.splitlines()[0]).parse_args(argv)
    table = measure()
    for slug, tokens in table.items():
        print(f"{slug:24} {tokens:>7}")
    print(f"{len(table)} packs, {sum(table.values())} tokens")
    return 0


if __name__ == "__main__":
    sys.exit(main())
