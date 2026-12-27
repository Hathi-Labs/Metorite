"""SGN-3 (task 6616): the copied list of public mail domains does not get old.

A file of its own, in the ``process`` list of ``tests/fences.json``. So an old
list warns, and it never stops a repair or a release.
Spec: ``project-docs/specs/signin_and_joining.md`` §3.7 and §10 risk 5.
"""
from __future__ import annotations

import datetime

from acb_auth.public_mail import COPIED_ON

MAX_AGE_DAYS = 180


def test_the_copy_is_not_older_than_180_days() -> None:
    age = (datetime.datetime.now(datetime.UTC).date() - COPIED_ON).days
    assert 0 <= age <= MAX_AGE_DAYS, (
        f"public_mail_domains.txt is {age} days old. Copy the list again: the steps are in "
        "scripts/refresh_public_mail_domains.py. A new free mail domain is open to a claim.")
