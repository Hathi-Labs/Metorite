"""CRM-SET SET-2 (task 6265): ``GET /crm/mode`` names the setup flag.

The CRM page learns ``CRM_SETUP_CHAT_ORGS`` from the ``setup_chat`` key of the
mode read, as it learns ``places``. An org off the flag gets no key, so the page
shows nothing new. The reader is ``flags.setup_chat_allowed``, the one reader.
"""

from __future__ import annotations

import re
from pathlib import Path

from gateway.routes.crm.settings import CrmModeModel

_SETTINGS = Path(__file__).resolve().parents[2] / "apps/services/gateway/gateway/routes/crm/settings.py"


def test_an_org_off_the_flag_gets_no_key() -> None:
    assert "setup_chat" not in CrmModeModel(mode="native").model_dump(exclude_none=False)
    assert CrmModeModel(mode="native", setup_chat=True).model_dump()["setup_chat"] is True


def test_the_key_comes_from_the_one_reader_and_needs_native_mode() -> None:
    src = _SETTINGS.read_text(encoding="utf-8")
    assert re.search(
        r'setup_chat=True if mode == "native" and setup_chat_allowed\(org\) else None', src)
    assert "from gateway.routes.crm.flags import" in src
    assert src.count("def setup_chat_allowed") == 0  # never a second reader here
