"""LNK-5: the signed update of the program (integrations_console.md §3.8.13).

``verify`` is pure: a pinned Ed25519 key, the exact manifest bytes, the version
rules and the sha256 of the installer. ``check`` is the once-a-day check, with
the clock, the HTTP client, the state and the install step behind seams.
``pinned`` holds the public key. It ships empty, and an empty key turns
updates off. This package imports nothing else of the program.
"""
