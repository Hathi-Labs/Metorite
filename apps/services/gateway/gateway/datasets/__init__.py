"""The dataset store (WS-DATA, ``project-docs/specs/datasets.md`` §5).

``store.py`` is the one writer of ``data_sets`` and ``data_set_rows``.
``bounds.py`` holds the numbers of §11.2. ``sweep.py`` deletes the expired
sets, one org at a time.
"""
