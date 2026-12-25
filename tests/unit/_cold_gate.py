"""The cold check over ONE database double or session, for the tests of its rules.

Production runs it in the rules job, and there each step has a block of its own
(EM-T4a-3 item 9). ``test_email_job_tail_split.py`` fences that. The tests that
use this helper look at the reads, the model question and the writes.
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from gateway.routes.email.automation import senders
from gateway.routes.email.automation.rule_run import OneBlock


class _InOneBlock(OneBlock):
    async def still_there(self, check: Any) -> Any:
        return await check(self._db)


async def cold_gate(
    db: Any, provider: Any, account_id: str, message_id: str, pmid: str,
    email: dict[str, str], blocker: str,
) -> None:
    cold = await senders.read_cold_check(
        db, account_id, message_id, email, blocker)
    if cold is None:
        return
    run = _InOneBlock(db, message_id, pmid)
    run.account_id, run.cold = account_id, cold
    row = SimpleNamespace(id=message_id, thread_id=None,
                          subject=email.get("subject", ""))
    await senders._maybe_block_cold(run, provider, row, email)
