"""Business Central on-premises, one more connector kind (BC-OP, task 5603).

Spec: ``integrations_console.md`` §3.8.15. BC-D7 keeps the parts apart:

- ``reader/``: reads Business Central over HTTP. It imports only ``settings``.
- ``tools/``: the ``bc_`` read tools (BC-OP-3). They import only
  ``reader/``, ``settings`` and ``tools/base.py`` (BC-D8).
- ``credentials.py``: the stores of the BC user name and its key or password.

BC-OP-4b adds the BC entry of the plug-in registry (``plugins/factories.py``)
and the BC routes of the setup page (``setup/bc_routes.py``). The setting
``bc_enabled`` is off by default, so the setup page offers no BC kind and
``Settings.validate`` refuses it.
"""
