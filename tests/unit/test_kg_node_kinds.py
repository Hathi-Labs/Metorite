"""The five node kinds of CI-R1c, with no database (task 4172).

Spec: ``project-docs/specs/knowledge_graph.md`` §3.1a. The R8 half is
``tests/unit/test_kg_node_kinds_r8.py``. The CHECKs mirror ``NODE_KINDS``
through ``tests/unit/test_kg_links_writer.py``.

1. ``NODE_KINDS`` holds the five kinds of §3.1a, and the spec table names the
   same five.
2. Each new kind has one stored edge code (not live), so a stored edge of the
   kind reads in the one vocabulary (CI-R1a).
3. **A kind with no ``open`` reader never shows as a neighbour.** CI-R1b asks
   the stored edges only for a kind that some source of ``REGISTRY`` opens.
   The slice that gives one an ``open`` reader removes it from
   :data:`NOT_OPENED` here, on purpose. KG-20 gives ``connection_record`` the
   ``open`` of the ``connections`` source, with the grant of the connection.
   BRAIN-7 gives ``studio_record`` the ``open`` of the ``studio`` source. Its
   visibility test is ``test_kg_studio_records_r8.py``.
"""

from __future__ import annotations

import re
from pathlib import Path

from acb_common import edge_vocabulary as vocab

_ROOT = Path(__file__).resolve().parents[2]
_SPEC = _ROOT / "project-docs/specs/knowledge_graph.md"

NEW_KINDS = ("project", "calendar_event", "document", "studio_record", "connection_record")
#: The new kinds that no source opens yet (point 3 above).
NOT_OPENED = frozenset(NEW_KINDS) - {"connection_record", "studio_record"}


def test_node_kinds_hold_the_five_kinds_of_3_1a() -> None:
    assert set(NEW_KINDS) <= set(vocab.NODE_KINDS)
    assert len(vocab.NODE_KINDS) == len(set(vocab.NODE_KINDS))


def test_the_spec_table_names_the_same_kinds() -> None:
    body = _SPEC.read_text(encoding="utf-8")
    start = body.index("### 3.1a")
    section = body[start:body.index("### 3.2", start)]
    table = section[section.index("| New kind |"):section.index("Not now:")]
    named = set(re.findall(r"^\| `([a-z_]+)` \|", table, re.M))
    assert named == set(NEW_KINDS)


def test_each_new_kind_has_one_stored_code() -> None:
    for kind in NEW_KINDS:
        codes = [c for c in vocab.CODES if c.kind == kind and c.key is None]
        assert len(codes) == 1, kind
        assert codes[0].live is False, kind
        assert codes[0].words, kind
        assert vocab.record_code(kind) == codes[0].code


def test_no_source_opens_a_new_kind_yet() -> None:
    from gateway.retrieval.sources import REGISTRY

    opened = {kind for s in REGISTRY.values() if s.open is not None for kind in s.kinds}
    assert not (opened & NOT_OPENED), (
        f"a source now opens {sorted(opened & NOT_OPENED)}. Remove the kind from "
        "NOT_OPENED, and give its neighbours an R8 visibility test."
    )


def test_only_the_connections_source_opens_a_connection_record() -> None:
    """KG-20: one source opens the kind, it has no search, and its gate is
    the flag of the pass."""
    from gateway.retrieval.sources import REGISTRY

    openers = [s for s in REGISTRY.values()
               if s.open is not None and "connection_record" in s.kinds]
    assert [s.key for s in openers] == ["connections"]
    (source,) = openers
    assert source.searched is False and source.gate is not None
