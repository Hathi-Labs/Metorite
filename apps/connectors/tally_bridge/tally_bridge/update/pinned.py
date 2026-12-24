"""The pinned public key of the update file.

The value is the 32 raw bytes of an Ed25519 public key, written as 64 hex
characters. It ships EMPTY, and an empty key turns updates off with one log
line. The build of a signed release (LNK-Q3) sets it. This file never holds a
private key. Fence: ``tests/unit/test_tally_bridge_update.py``.
"""

PUBLIC_KEY_HEX = ""
