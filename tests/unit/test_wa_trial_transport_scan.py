"""FO-71b part 3 (task 6751): the source scans of ``test_wa_trial_transport.py``.

These fences read the files of the gateway, so ``affected_tests`` runs this file
on every Python change. They live apart from the R8 file, so that one runs only
when its own imports change (CIV-33d). They need no database.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

_GATEWAY = Path(__file__).resolve().parents[2] / "apps" / "services" / "gateway" / "gateway"


def _calls(name: str) -> dict[str, int]:
    """How often each module of the gateway calls ``<anything>.<name>``."""
    found: dict[str, int] = {}
    for path in sorted(_GATEWAY.rglob("*.py")):
        source = path.read_text(encoding="utf-8-sig")
        if name not in source:
            continue
        n = sum(isinstance(c, ast.Call) and ast.unparse(c.func) == name
                for c in ast.walk(ast.parse(source)))
        if n:
            found[path.relative_to(_GATEWAY).as_posix()] = n
    return found


def test_one_path_reaches_the_send() -> None:
    """Done-when 3. Each step has ONE caller."""
    assert _calls("wa_control.answer") == {"team_channels/wa_answer.py": 1}
    assert _calls("wa_answer.deliver_checked") == {"team_channels/adapters.py": 1}
    assert _calls("answers.claim") == {"routes/team_chats/answer.py": 1}
    # Nobody takes one of them under another name.
    for path in _GATEWAY.rglob("*.py"):
        source = path.read_text(encoding="utf-8-sig")
        if "team_channels" in source or "team_channels" in path.parts:
            taken = {(n.module or "").rsplit(".", 1)[-1] + "." + a.name
                     for n in ast.walk(ast.parse(source)) if isinstance(n, ast.ImportFrom)
                     for a in n.names}
            assert not taken & {"wa_control.answer", "wa_answer.deliver_checked",
                                "answers.claim"}, path.name
            assert not [a for n in ast.walk(ast.parse(source)) if isinstance(n, ast.ImportFrom)
                        for a in n.names if a.name in ("wa_control", "wa_answer") and a.asname
                        ], path.name
    # No other module names the path of the wire.
    named = {p.relative_to(_GATEWAY).as_posix() for p in _GATEWAY.rglob("*.py")
             if '"/v2/answer"' in p.read_text(encoding="utf-8-sig")}
    assert named == {"team_channels/wa_control.py"}


def test_the_send_shares_nothing_with_the_meta_code() -> None:
    """TR3. Neither half names the other."""
    for name in ("team_channels/wa_answer.py", "team_channels/answers.py",
                 "routes/team_chats/answer.py"):
        source = (_GATEWAY / name).read_text(encoding="utf-8")
        assert not re.search(r"whatsapp_ingestion|routes\.whatsapp|whatsapp_channel|cloud_api",
                             source.split('"""', 2)[2]), name
