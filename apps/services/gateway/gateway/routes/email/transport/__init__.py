"""transport (subpackage).

Split from a single large layer module into focused submodules; every
submodule name is flattened here so the parent package's public surface is
unchanged.
"""
from __future__ import annotations

from gateway.routes.email.transport import (
    accounts,
    attachments,
    contacts,
    folders,
    forward,
    import_estimate,
    import_history,
    inline_images,
    messages,
    metorite_files,
    oauth,
    search,
    send,
    storage,
    sync,
)  # noqa: F401

# H-392: imported for its route only. Its names stay in its own module.
_ = metorite_files
# WS-17 HIST-1: the same, for the estimate route.
_ = import_estimate
# WS-17 HIST-2: the same, for the extend and stop routes.
_ = import_history

for _mod in (accounts, attachments, contacts, folders, forward, inline_images,
             messages, oauth, search, send, storage, sync):
    for _k, _v in vars(_mod).items():
        if not _k.startswith("__"):
            globals()[_k] = _v
del _mod, _k, _v
