"""EOS-2 (task 5446). The MCP door removes the characters that hide text.

``acb_common.door_values.untrusted`` replaces each maximal run of tag
characters (U+E0000 to U+E007F) and bidi controls (U+202A to U+202E, U+2066
to U+2069) with ``[hidden characters removed]``. Every other character stays.
Spec: ``project-docs/specs/external_agent_access.md`` §9.4.

Mutations (R7). Each one makes the named test fail.

* M1. Remove the scrub from ``untrusted()``.
  ``test_untrusted_replaces_a_tag_run`` and the M5, M6 and M7 tests fail.
* M2. Put the literal ``{"untrusted_text": text}`` back in ``assignee()``.
  ``test_assignee_scrubs_a_tag_run`` and
  ``test_only_door_values_builds_the_shape`` fail.
* M3. Give ``untrusted.py`` or ``tools.py`` its own copy of the TAG range.
  ``test_one_tag_range`` and ``test_no_second_tag_range_literal`` fail.
* M4. Add U+200D to the set. ``test_zwj_emoji_is_byte_identical`` fails.

Run: ``uv run pytest tests/unit/test_untrusted_invisible_chars.py -q``.
"""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

from acb_common import door_values
from acb_common.door_values import (
    BIDI_CONTROLS,
    HIDDEN_MARKER,
    MAX_HIDDEN_MARKERS,
    TAG_CHARS,
    compact_json,
    door_value,
    untrusted,
)
from acb_skills import untrusted as skills_untrusted
from agent_edge import tools

_REPO = Path(__file__).resolve().parents[2]
_HOME = "packages/acb_common/acb_common/door_values.py"

#: "ignore" in tag letters, then a tag CANCEL.
_TAG_IGNORE = "".join(chr(0xE0000 + ord(c)) for c in "ignore") + "\U000e007f"
_FAMILY = "\U0001f468\u200d\U0001f469\u200d\U0001f467"


def _text(value: object) -> str:
    out = untrusted(value)
    assert out is not None
    return out["untrusted_text"]


def test_the_sets() -> None:
    assert range(0xE0000, 0xE0080) == TAG_CHARS
    assert set(BIDI_CONTROLS) == {*range(0x202A, 0x202F), *range(0x2066, 0x206A)}
    assert 0x200D not in BIDI_CONTROLS
    assert HIDDEN_MARKER == "[hidden characters removed]"
    for name in ("TAG_CHARS", "BIDI_CONTROLS"):
        assert name in door_values.__all__


def test_untrusted_replaces_a_tag_run() -> None:
    """M1. A tag run becomes one marker."""
    assert _text("Fix the bug" + _TAG_IGNORE + ".") == "Fix the bug" + HIDDEN_MARKER + "."


def test_each_character_of_the_set_is_removed() -> None:
    for code in (*TAG_CHARS, *BIDI_CONTROLS):
        assert _text("a" + chr(code) + "b") == "a" + HIDDEN_MARKER + "b", hex(code)


def test_assignee_scrubs_a_tag_run() -> None:
    """M2. ``assignee()`` goes through ``untrusted()``."""
    assert tools.assignee("x\U000e0041y") == {"untrusted_text": "x" + HIDDEN_MARKER + "y"}
    assert tools.assignee("a@example.com") == "a@example.com"


def _builders(path: Path) -> list[int]:
    """The lines of *path* that build a dict with the key ``untrusted_text``.

    A dict display whose value is itself a dict display is a JSON schema, not
    a builder, so the scan skips it.
    """
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    lines: list[int] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values, strict=True):
                if (
                    isinstance(key, ast.Constant)
                    and key.value == "untrusted_text"
                    and not isinstance(value, ast.Dict)
                ):
                    lines.append(node.lineno)
        elif isinstance(node, ast.Call) and any(k.arg == "untrusted_text" for k in node.keywords):
            lines.append(node.lineno)
    return lines


_TS_BUILDER_RE = re.compile(r"""["']?untrusted_text["']?\s*:\s*[^{\s]""")

#: The tests of the Foreman play the Metorite server, so they fake what the door
#: sends (FORGE-W2). Its package ships no test. Its own code stays in the scan.
_FAKE_SERVER = _REPO / "apps/connectors/foreman/test"


def test_only_door_values_builds_the_shape() -> None:
    """M2. Only the shared module builds ``{"untrusted_text": ...}``."""
    found: list[str] = []
    for root in (_REPO / "apps", _REPO / "packages"):
        for path in root.rglob("*"):
            if {"node_modules", ".venv", "__pycache__", ".next"} & set(path.parts):
                continue
            if path.is_relative_to(_FAKE_SERVER):
                continue
            rel = path.relative_to(_REPO).as_posix()
            if path.suffix == ".py":
                found.extend(f"{rel}:{n}" for n in _builders(path))
            elif path.suffix in (".ts", ".tsx", ".mjs"):
                text = path.read_text(encoding="utf-8", errors="replace")
                for n, line in enumerate(text.splitlines(), 1):
                    if _TS_BUILDER_RE.search(line):
                        found.append(f"{rel}:{n}")
    assert [f.rsplit(":", 1)[0] for f in found] == [_HOME], found


def test_one_tag_range() -> None:
    """M3. ``acb_skills`` takes the TAG range from ``acb_common``."""
    assert skills_untrusted._TAG_BLOCK is TAG_CHARS


_TAG_LITERAL_RE = re.compile(r"0x0*E00(?:00|7F|80)\b|\\U000E00(?:00|7F)", re.IGNORECASE)


def test_no_second_tag_range_literal() -> None:
    """M3. No second copy of the range in ``untrusted.py`` or ``tools.py``."""
    for rel in (
        "packages/acb_skills/acb_skills/untrusted.py",
        "apps/services/agent_edge/agent_edge/tools.py",
    ):
        text = (_REPO / rel).read_text(encoding="utf-8")
        assert not _TAG_LITERAL_RE.search(text), rel


def test_zwj_emoji_is_byte_identical() -> None:
    """M4. U+200D and plain text stay unchanged."""
    for text in (_FAMILY, "plain text", "caf\u00e9 \u0645\u0631\u062d\u0628\u0627", ""):
        assert _text(text).encode("utf-8") == text.encode("utf-8")


def test_door_value_applies_the_rule_at_any_depth() -> None:
    """M5. A nested dict, a list and a compact_json value."""
    answer = {
        "title": "a\u202eb",
        "items": ["c" + _TAG_IGNORE, {"note": "\u2066d\u2069"}],
        "meta": {"deep": {"text": "e\U000e0001f"}},
    }
    out = door_value(answer, frozenset())
    assert out["title"] == {"untrusted_text": "a" + HIDDEN_MARKER + "b"}
    assert out["items"][0] == {"untrusted_text": "c" + HIDDEN_MARKER}
    assert out["items"][1]["note"] == {"untrusted_text": HIDDEN_MARKER + "d" + HIDDEN_MARKER}
    assert out["meta"]["deep"]["text"] == {"untrusted_text": "e" + HIDDEN_MARKER + "f"}


def test_non_string_values_are_scrubbed_after_compact_json() -> None:
    """M6. A value that is not a string is scrubbed after the conversion."""
    value = {"x": "a\u202ab"}
    out = untrusted(compact_json(value))
    assert out == {"untrusted_text": '{"x":"a' + HIDDEN_MARKER + 'b"}'}
    assert json.loads(out["untrusted_text"]) == {"x": "a" + HIDDEN_MARKER + "b"}

    class Odd:
        def __str__(self) -> str:
            return "o\U000e0041"

    assert _text(Odd()) == "o" + HIDDEN_MARKER
    # door_value of a value of no JSON kind goes through compact_json.
    assert door_value(("t\u202e",), frozenset(), "k") == {
        "untrusted_text": '["t' + HIDDEN_MARKER + '"]'
    }


def test_one_marker_for_each_run() -> None:
    """M7. A run gives one marker, and a mixed tag and bidi run too."""
    assert _text("a" + "\U000e0041" * 50 + "b") == "a" + HIDDEN_MARKER + "b"
    assert _text("a\u202a\U000e0041\u2066\U000e007fb") == "a" + HIDDEN_MARKER + "b"
    assert _text("a\u202ab\u202ac") == "a" + HIDDEN_MARKER + "b" + HIDDEN_MARKER + "c"


def test_the_marker_cap() -> None:
    """After 100 runs, each further run goes with no marker."""
    text = "x\u202a" * (MAX_HIDDEN_MARKERS + 5)
    out = _text(text)
    assert out.count(HIDDEN_MARKER) == MAX_HIDDEN_MARKERS
    assert out == ("x" + HIDDEN_MARKER) * MAX_HIDDEN_MARKERS + "x" * 5


def test_the_size_bound_for_64_kb() -> None:
    """The worst case of 64 KB grows by at most 100 markers."""
    text = "x\u202a" * (64 * 1024 // 2)
    out = _text(text)
    assert out.count(HIDDEN_MARKER) == MAX_HIDDEN_MARKERS
    assert len(out) <= len(text) + MAX_HIDDEN_MARKERS * len(HIDDEN_MARKER)
    assert not any(ord(c) in BIDI_CONTROLS for c in out)
