"""The names that count as a person are still the acts of a signed-in person.

USG-1 (task 7034). Spec: ``project-docs/specs/operator_usage_analytics.md`` §2.
This file reads all the Python code and no database. A scan stays out of an R8
file, so that a small change does not run the database tests (CIV-3d).
"""

from __future__ import annotations

import pathlib
import re

_ROOT = pathlib.Path(__file__).resolve().parents[2]

#: Where the code writes each name, and the words that prove a signed-in person.
_GW = "apps/services/gateway/gateway/"
PERSON_PROOF = {
    "chat.direct": ({_GW + "routes/chat_helper.py"},
                    r"feature=STREAM_FEATURE", r'"/helper-stream"\)\n.*?get_current_user'),
    "chat.voice": ({_GW + "routes/chat_transcribe.py"},
                   r'agent="chat\.voice"', r'post\("/transcribe".*?get_current_user'),
    "crm.value_groups": ({_GW + "routes/crm/value_groups.py", _GW + "decide_features.py"},
                         r"payer\(FEATURE", r'"/value-groups/suggest".*?get_current_user'),
    # Both doors of "Draft with AI", and one model step behind them.
    "email.compose_assist": ({_GW + "routes/email/automation/drafting.py"},
                             r"await _llm_compose_assist\(",
                             r'"/compose-assist"\)\n.*?get_current_user.*?"/compose-assist/stream"\)\n.*?get_current_user'),
    "projects.rules_propose": ({_GW + "routes/project_rules_propose.py"},
                               r"feature=FEATURE", r'/propose"\)\n.*?get_current_user.*?_refuse_agent'),
}


def test_a_person_feature_is_still_the_act_of_a_signed_in_person():
    """A name that is gone, that a second file writes, or that an agent tool or
    a job can reach, must leave ``PERSON_FEATURES``."""
    from customer_console.usage_keys import AUTOMATIC_AGENT, PERSON_FEATURES

    assert set(PERSON_PROOF) == PERSON_FEATURES
    code = {
        str(f.relative_to(_ROOT)): f.read_text(encoding="utf-8")
        for top in ("apps", "packages") for f in (_ROOT / top).rglob("*.py")
        if not {"tests", "node_modules", ".venv", "customer_console"} & set(f.parts)
    }
    for name, (files, call, door) in PERSON_PROOF.items():
        assert re.search(AUTOMATIC_AGENT, name), f"{name} needs no entry"
        assert {f for f, src in code.items() if f'"{name}"' in src} == files, name
        src = code[min(files, key=lambda f: "decide_features" in f)]
        assert len(re.findall(call, src)) == 1, f"{name} has another caller"
        assert re.search(door, src, re.S), f"{name} lost its signed-in door"
    # No agent tool and no job of ours calls the four doors.
    doors = ("/chat/helper-stream", "/chat/transcribe", "/value-groups/suggest", "/project-rules/projects")
    allowed = ("chat_parity.py", "app_manifests", "/routes/")
    for f, src in code.items():
        if not any(a in f for a in allowed):
            assert not [d for d in doors if f'"{d}' in src], f
