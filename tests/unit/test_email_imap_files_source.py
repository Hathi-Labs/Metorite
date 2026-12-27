"""Task 6029: each caller of the owned fetch reads the file that is due.

A scan of the source, so it has a file of its own. ``test_email_imap_files.py``
holds a test on a real database, and such a file must not scan the source
(``test_affected_tests.py``).

Run: ``uv run pytest tests/unit/test_email_imap_files_source.py -q``
"""
from __future__ import annotations

import re
from pathlib import Path

from gateway.routes.email.transport import attachments as m


def test_each_caller_of_the_owned_fetch_reads_what_is_due() -> None:
    """A file comes back ``pending``, of IMAP (task 6029) and of Gmail or Outlook
    (EM-T4a-4). A module that forgets ``read_pending`` reads it as a file with no
    bytes."""
    root = Path(m.__file__).parents[1]
    sources = {p.name: p.read_text(encoding="utf-8") for p in root.rglob("*.py")}
    callers = {name for name, src in sources.items() if re.search(
        r"await (_fetch_owned_attachment|fetch_attachment_for_account)\(", src)}
    assert callers == {"attachments.py", "draft_files.py", "forward.py",
                       "held_card.py", "insights_job.py"}
    for name in callers:
        assert "read_pending(" in sources[name], name
    # One owned fetch, one read: each call of the routes, of the send and of the
    # stored file text (WS-MIQ MIQ-2, `fetch_file_for_account`).
    assert sources["attachments.py"].count("read_pending(") == 5
    # The forward has two paths: the files of an IMAP mail, and the others.
    assert sources["forward.py"].count("read_pending(") == 2
