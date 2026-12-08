"""The macOS side of the program (CONN-3a, spec section 3.8.16).

Each part sits behind a seam that the rest of the program already has, so
the reader, the tools and the transport do not change:

* ``keychain``: a ``Protector`` that encrypts each store file with
  AES-256-GCM. The key lives in the login Keychain of the person, never in a
  file and never on a command line (CONN-D7).
* ``stores``: the data folder in ``~/Library/Application Support``, with mode
  700, and the store classes of ``tally_bridge.protected`` with the Keychain
  protector. ``protected`` stays the one home of the file formats.
* ``launchagent``: the LaunchAgent that starts the program at login, as the
  person, and its removal (CONN-D6).

Every macOS call goes through a small seam (a Keychain back end, a command
runner), so each test runs on Linux with a fake. This module imports the
protected stores and the brand. It imports nothing of the reader, the tools,
the transport, the setup page or ``tally_bridge.windows``. The fence is
``tests/unit/test_connector_macos.py``.
"""

from tally_bridge import brand as _brand


def macos_brand(brand: str | None = None) -> str:
    """The brand of the macOS paths, the Keychain service and the launchd label.

    It is the brand of the BUILD only: the packed ``brand_default.txt``, or
    ``metorite``. The ``BRAND`` setting lives in the data folder, so it cannot
    choose that folder. ``launchd`` does not pass the environment of the shell
    that ran ``apply-macos``, so ``BRAND`` of the environment cannot choose it
    either. Otherwise a settings load in the middle of a run moves the
    folder, the Keychain item and the label. A test passes *brand*."""
    raw = (brand if brand is not None else _brand._build_default()).strip().lower()
    return raw if raw in _brand.PRODUCT_NAMES else _brand.DEFAULT_BRAND


def macos_product_name(brand: str | None = None) -> str:
    """The product name of :func:`macos_brand`: "Metorite" or "Aroh"."""
    return _brand.PRODUCT_NAMES[macos_brand(brand)]
