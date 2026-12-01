#!/usr/bin/env python
"""Make the token table of the tool packs (WS-67 STL-2, D244 item 8).

    uv run python scripts/pack_tokens.py --check   # exit 1 when the table is stale
    uv run python scripts/pack_tokens.py --write   # write the table and the golden

For each pack of ``acb_skills.tool_packs.PACKS``, the cost is the schema tokens
of the tools that its owner module builds, plus the tokens of its rules block.
The script gets each tool FUNCTION through the one loader of a pack owner
(``orchestrator._tool_injection._pack_owner_module`` and ``_owner_pack_tools``),
and prices it with ``orchestrator._maf_mcp.schema_tokens``. It never prices a
tool NAME: ``SKILL_FAMILIES[slug]["tools"]`` holds names only, and a price of
names once gave a false 57,405 tokens.

``NARROWING_AGENTS`` decides whether an owner builds ``narrow_and_read``. The
script prices with each agent named, so the table holds each tool of the
family, and two machines give the same table.

``--write`` replaces the block between the markers ``# BEGIN PACK_TOKENS`` and
``# END PACK_TOKENS`` in ``tool_packs.py``, and writes
``tests/unit/golden/pack_tokens.json``. ``tests/unit/test_pack_tokens.py``
runs :func:`measure` in its own process and fails when either copy is stale.
Spec: ``project-docs/specs/one_assistant_context.md`` §11.5.2.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import re
import sys
from collections.abc import Iterator
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOL_PACKS = REPO_ROOT / "packages" / "acb_skills" / "acb_skills" / "tool_packs.py"
GOLDEN = REPO_ROOT / "tests" / "unit" / "golden" / "pack_tokens.json"
BEGIN = "# BEGIN PACK_TOKENS (uv run python scripts/pack_tokens.py --write)\n"
END = "# END PACK_TOKENS\n"
WRITE_HINT = "uv run python scripts/pack_tokens.py --write"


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


def render_block(table: dict[str, int]) -> str:
    """The text between the markers, markers included."""
    rows = "".join(f'    "{slug}": {tokens},\n' for slug, tokens in table.items())
    return f"{BEGIN}PACK_TOKENS: dict[str, int] = {{\n{rows}}}\n{END}"


def render_golden(table: dict[str, int]) -> str:
    return json.dumps(table, indent=2) + "\n"


_BLOCK = re.compile(re.escape(BEGIN) + r".*?" + re.escape(END), re.DOTALL)


def _source_block() -> str:
    found = _BLOCK.search(TOOL_PACKS.read_text(encoding="utf-8"))
    if found is None:
        raise RuntimeError(f"{TOOL_PACKS}: no PACK_TOKENS markers")
    return found.group(0)


def stale(table: dict[str, int]) -> list[str]:
    """The copies that differ from *table*: the block, the golden, or both."""
    out: list[str] = []
    if _source_block() != render_block(table):
        out.append(str(TOOL_PACKS.relative_to(REPO_ROOT)))
    golden = GOLDEN.read_text(encoding="utf-8") if GOLDEN.exists() else ""
    if golden != render_golden(table):
        out.append(str(GOLDEN.relative_to(REPO_ROOT)))
    return out


def write(table: dict[str, int]) -> None:
    text = TOOL_PACKS.read_text(encoding="utf-8")
    if _BLOCK.search(text) is None:
        raise RuntimeError(f"{TOOL_PACKS}: no PACK_TOKENS markers")
    TOOL_PACKS.write_text(_BLOCK.sub(lambda _m: render_block(table), text, count=1),
                          encoding="utf-8", newline="\n")
    GOLDEN.parent.mkdir(parents=True, exist_ok=True)
    GOLDEN.write_text(render_golden(table), encoding="utf-8", newline="\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true", help="write the table and the golden")
    mode.add_argument("--check", action="store_true", help="exit 1 when a copy is stale")
    args = parser.parse_args(argv)
    table = measure()
    if args.write:
        write(table)
        print(f"wrote {len(table)} packs, {sum(table.values())} tokens")
        return 0
    bad = stale(table)
    if bad:
        print(f"stale: {', '.join(bad)}. Run: {WRITE_HINT}", file=sys.stderr)
        return 1
    print(f"ok: {len(table)} packs, {sum(table.values())} tokens")
    return 0


if __name__ == "__main__":
    sys.exit(main())
