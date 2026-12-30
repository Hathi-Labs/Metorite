"""The link of one item in a Reach message (WN-4, ``proactive_reach.md`` §9.4).

``<app>/open?item=<key>&org=<organization id>``. The key is a digest of the
signal id, so the link holds no token and no private text. ⚠️ The signal id
itself never goes in a link: the thread id of an IMAP mailbox is the sender's
Message-ID, and it can hold an address or a name.

The key opens nothing by itself. ``POST /shell/feed/open-item``
(``routes/shell/open_item.py``) finds it among the messages of the signed-in
member (``outbox.signal_of_key``), then reads the item again as that member.
``org=`` names the organization, because the tap can land while another account
of the browser is active (MT-1k, "Org-aware links").

Pure. Fence: ``tests/unit/test_reach_open_link.py``.
"""

from __future__ import annotations

import hashlib
from urllib.parse import quote

#: The page of the app that opens an item from its key.
OPEN_PATH = "/open"
#: The shape of a key.
KEY_PATTERN = r"^[0-9a-f]{32}$"


def item_key(signal_id: str) -> str:
    """The key of one item. ``outbox._SIGNAL_OF_KEY_SQL`` computes the same."""
    return hashlib.sha256(signal_id.encode("utf-8")).hexdigest()[:32]


def item_url(app_url: str, org: str, signal_id: str) -> str:
    """The link of one item in a message to a member of *org*."""
    return (f"{app_url.rstrip('/')}{OPEN_PATH}?item={item_key(signal_id)}"
            f"&org={quote(org, safe='')}")
