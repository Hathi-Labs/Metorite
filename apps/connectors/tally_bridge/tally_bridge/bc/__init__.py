"""Business Central on-premises, one more connector kind (BC-OP, task 5603).

Spec: ``integrations_console.md`` §3.8.15. BC-D7 keeps the parts apart:

- ``reader/``: reads Business Central over HTTP. It imports only ``settings``.
- ``credentials.py``: the stores of the BC user name and its key or password.

The BC tools (BC-OP-3) and the BC setup routes (BC-OP-4b) come later. The
setting ``bc_enabled`` is off by default, so the program serves no BC kind.
"""
