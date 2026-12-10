"""The catalog ingest, the part that needs no database (WS-STU PUB-2a-4, task 5601).

Spec: ``project-docs/specs/app_store.md`` §6.1, §6.2 and §6.2a. Code:
``apps/services/customer_console/customer_console/app_releases.py`` and
``infra/customer_console/041_app_release_catalog.sql``. The rows, the lock
and the audit are ``test_app_release_ingest_r8.py`` (R8).

1. The Ed25519 check of the Console accepts the golden signature and
   refuses each changed byte, another key and a key of another length.
2. The migration replays: each CREATE has IF NOT EXISTS, with no
   CONCURRENTLY and no bare percent sign. It is operator data, so it has no
   ``organization_id``, no RLS and no GRANT. ``state`` admits ``staged`` only.
3. The module calls the one check module and holds no copy of a check. No
   route imports it yet.
4. The Console declares ``acb-common``, and ``uv.lock`` agrees.
5. The fake reader stops each read one byte after its cap.
6. Fix round 1: the order and the cap of the releases, the short
   transactions, the session lock, the reader deadline, the reasons that
   end a release early and the partial index of the audit dedup.
"""

from __future__ import annotations

import ast
import re
import tomllib
from pathlib import Path

import pytest

pytest.importorskip("cryptography")

from acb_common import app_release as ar
from customer_console import app_releases as cr

_ROOT = Path(__file__).resolve().parents[2]
_GOLDEN = _ROOT / "tests" / "fixtures" / "app_release"
_MIGRATION = _ROOT / "infra" / "customer_console" / "041_app_release_catalog.sql"
_MODULE = _ROOT / "apps" / "services" / "customer_console" / "customer_console" / "app_releases.py"
_CONSOLE = _ROOT / "apps" / "services" / "customer_console"


def _golden() -> tuple[bytes, bytes, bytes]:
    data = (_GOLDEN / "assets" / "release.json").read_bytes()
    sig = ar.decode_signature((_GOLDEN / "assets" / "release.json.sig").read_bytes())
    source = (_GOLDEN / "source.json").read_text(encoding="utf-8")
    key = ar.decode_public_key(re.search(r'"public_key": "([^"]+)"', source).group(1))
    return key, sig, data


# --- 1. the signature --------------------------------------------------------


def test_the_golden_signature_verifies() -> None:
    key, sig, data = _golden()
    assert cr.ed25519_verify(key, sig, data) is True


@pytest.mark.parametrize("part", ["key", "sig", "data"])
def test_each_changed_byte_fails_the_signature(part: str) -> None:
    key, sig, data = _golden()
    parts = {"key": bytearray(key), "sig": bytearray(sig), "data": bytearray(data)}
    parts[part][0] ^= 1
    assert cr.ed25519_verify(bytes(parts["key"]), bytes(parts["sig"]),
                             bytes(parts["data"])) is False


def test_a_key_of_another_length_fails_and_raises_nothing() -> None:
    _key, sig, data = _golden()
    assert cr.ed25519_verify(b"\x00" * 31, sig, data) is False


def test_a_newline_more_in_release_json_fails() -> None:
    """The check runs over the exact bytes. JSON that parses the same with
    one more newline is another text, and the signature fails."""
    key, sig, data = _golden()
    assert cr.ed25519_verify(key, sig, data + b"\n") is False


# --- 2. the migration --------------------------------------------------------


def _sql() -> str:
    return _MIGRATION.read_text(encoding="utf-8")


def _statements() -> list[str]:
    body = "\n".join(line.split("--", 1)[0] for line in _sql().splitlines())
    return [s.strip() for s in body.split(";") if s.strip()]


def test_the_migration_is_on_the_console_ladder() -> None:
    from tests.unit._customer_console_ladder import ladder

    assert str(_MIGRATION) in ladder()


def test_each_create_replays() -> None:
    creates = [s for s in _statements() if s.upper().startswith("CREATE")]
    assert len(creates) == 5
    for stmt in creates:
        assert re.match(r"CREATE (TABLE|INDEX) IF NOT EXISTS ", stmt), stmt[:60]


def test_the_migration_holds_no_concurrently_and_no_percent_sign() -> None:
    sql = _sql()
    assert "CONCURRENTLY" not in "\n".join(_statements()).upper()
    assert "%" not in sql


def test_the_catalog_is_operator_data() -> None:
    body = "\n".join(_statements()).lower()
    for word in ("organization_id", "row level security", "policy", "grant "):
        assert word not in body, word


def test_the_state_admits_staged_only() -> None:
    body = "\n".join(_statements())
    checks = re.findall(r"CHECK \(state IN \(([^)]*)\)\)", body)
    assert checks == ["'staged'"]


def test_the_keys_of_the_catalog() -> None:
    body = " ".join(" ".join(_statements()).split())
    assert "slug TEXT PRIMARY KEY" in body
    assert "UNIQUE (slug, version)" in body
    assert "UNIQUE (repository_id)" in body


# --- 3. the module -----------------------------------------------------------


def _tree() -> ast.Module:
    return ast.parse(_MODULE.read_text(encoding="utf-8"))


def test_the_module_holds_no_copy_of_a_check() -> None:
    """Each rule of a release lives in ``acb_common.app_release``. The
    module reads no zip, no base64 and no regex, and defines no ``check_``."""
    imports: set[str] = set()
    for node in ast.walk(_tree()):
        if isinstance(node, ast.Import):
            imports |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.add(node.module.split(".")[0])
    assert not imports & {"zipfile", "zlib", "base64", "binascii", "re", "struct"}
    names = [n.name for n in ast.walk(_tree()) if isinstance(n, ast.FunctionDef)]
    assert not [n for n in names if n.startswith("check_")]


def test_the_module_calls_each_check_of_the_ingest() -> None:
    text = _MODULE.read_text(encoding="utf-8")
    for name in ("parse_tag", "check_assets", "check_slug_owner", "parse_release_json",
                 "check_version", "check_source", "check_signature", "check_commit_place",
                 "check_release", "check_source_record"):
        assert f"ar.{name}(" in text, name


def test_the_order_of_the_checks() -> None:
    """The tag and the owner come before any read. The signature comes
    before the zip read. The whole ladder comes before the slug claim."""
    text = _MODULE.read_text(encoding="utf-8")
    body = text[text.index("def _stage("):text.index("def _ingest(")]
    order = ["ar.parse_tag(", "ar.check_slug_owner(", "ar.check_one_app(",
             "ar.RELEASE_FILE, ar.MAX_RELEASE_BYTES",
             "ar.check_source(", "ar.check_signature(", "ar.check_commit_place(",
             "ar.MAX_ZIP_BYTES", "ar.check_release(", "INSERT INTO app_release_slug",
             "INSERT INTO app_release_version"]
    at = [body.index(step) for step in order]
    assert at == sorted(at)


def test_no_route_imports_the_ingest_yet() -> None:
    main = (_CONSOLE / "customer_console" / "main.py").read_text(encoding="utf-8")
    assert "app_releases" not in main


def test_the_audit_names_of_the_spec() -> None:
    assert cr.ACTOR == "system:app-release-sync"
    assert cr.ACTION_STAGED == "app_release.staged"
    assert cr.ACTION_REFUSED == "app_release.ingest_refused"


def test_the_lock_key_is_one_for_each_source() -> None:
    assert cr.lock_key(1) != cr.lock_key(2)
    assert cr.lock_key(7) == cr.lock_key(7)


# --- 4. the dependency -------------------------------------------------------


def test_the_console_declares_acb_common() -> None:
    project = tomllib.loads((_CONSOLE / "pyproject.toml").read_text(encoding="utf-8"))
    assert "acb-common" in project["project"]["dependencies"]
    lock = (_ROOT / "uv.lock").read_text(encoding="utf-8")
    block = lock[lock.index('name = "customer-console"'):]
    block = block[:block.index("[[package]]")]
    assert '{ name = "acb-common" }' in block


# --- 5. the fake reader ------------------------------------------------------


def test_the_fake_reader_stops_one_byte_after_the_cap() -> None:
    reader = cr.InMemoryReleaseReader(repository_id=1, full_name="Owner/repo")
    ref = reader.add_release("a@1.0.0", {"a-1.0.0.zip": b"x" * 50}, commit="0" * 40)
    assert reader.read_asset(1, ref, "a-1.0.0.zip", 10) == b"x" * 11
    assert reader.calls == {"read_asset": 1}


def test_the_fake_reader_raises_what_it_is_told() -> None:
    reader = cr.InMemoryReleaseReader(repository_id=1, full_name="Owner/repo",
                                      fail={"tree": TimeoutError()})
    with pytest.raises(TimeoutError):
        reader.tree(1, "0" * 40)
    with pytest.raises(LookupError):
        reader.repository(2)


# --- 6. fix round 1 ----------------------------------------------------------


def _ref(tag: str, i: int) -> cr.ReleaseRef:
    return cr.ReleaseRef(release_id=i, tag=tag, assets=())


def test_the_order_is_ascending_by_version_with_each_bad_tag_last() -> None:
    """GitHub lists the newest first. The ingest reads the lowest first."""
    refs = [_ref("a@1.10.0", 1), _ref("Bad", 2), _ref("a@1.2.0", 3), _ref("b@0.9.0", 4)]
    chosen, skipped = cr._order(refs, 50)
    assert [r.tag for r in chosen] == ["b@0.9.0", "a@1.2.0", "a@1.10.0", "Bad"]
    assert skipped == 0


def test_the_order_keeps_the_newest_versions_under_the_cap() -> None:
    refs = [_ref(f"a@1.0.{i}", i) for i in reversed(range(6))] + [_ref("Bad", 99)]
    chosen, skipped = cr._order(refs, 4)
    assert [r.tag for r in chosen] == ["a@1.0.2", "a@1.0.3", "a@1.0.4", "a@1.0.5"]
    assert skipped == 3
    chosen, skipped = cr._order(refs, 7)
    assert chosen[-1].tag == "Bad" and skipped == 0


def test_the_caps_of_a_sync() -> None:
    assert cr.MAX_RELEASES_PER_SYNC == 50
    assert cr.MAX_REFUSALS_PER_SYNC == 20
    assert cr.ACTION_CAPPED == "app_release.refusals_capped"


def test_each_short_transaction_sets_its_timeouts() -> None:
    text = _MODULE.read_text(encoding="utf-8")
    body = text[text.index("def _tx("):text.index("def _sha256(")]
    for name in ("lock_timeout", "statement_timeout", "idle_in_transaction_session_timeout"):
        assert f"'{name}'" in body, name
    assert ", true)" in body, "each setting is local to its transaction"


def test_the_source_lock_is_a_session_lock_with_a_wait() -> None:
    """A transaction lock would hold one transaction over each network read."""
    text = _MODULE.read_text(encoding="utf-8")
    assert "pg_advisory_lock(" in text and "pg_advisory_unlock(" in text
    assert "pg_advisory_xact_lock" not in text
    body = text[text.index("def _give_back("):]
    assert "conn.invalidate()" in body


def test_the_reader_contract_states_a_deadline() -> None:
    assert 0 < cr.READER_TIMEOUT_SECONDS <= 60
    assert "READER_TIMEOUT_SECONDS" in (cr.ReleaseReader.__doc__ or "")


def test_the_final_reasons_follow_from_the_bytes_only() -> None:
    """A reason that the network, the date, the source row or the stored
    versions decide is never final, so the next sync reads it again."""
    assert set(ar.REASONS) >= cr.FINAL_REASONS
    for code in ("asset_missing", "sha256_mismatch", "zip_too_large", "signature_invalid",
                 "commit_not_default", "commit_mismatch", "kit_unsupported",
                 "version_changed", "slug_owned", "source_one_app"):
        assert code in ar.REASONS and code not in cr.FINAL_REASONS, code


def test_the_audit_dedup_has_a_partial_index() -> None:
    body = " ".join(" ".join(_statements()).split())
    assert ("CREATE INDEX IF NOT EXISTS control_audit_app_release_idx ON control_audit "
            "((detail->>'source_id'), (detail->>'release_sha256')) WHERE action IN "
            "('app_release.ingest_refused', 'app_release.refusals_capped')") in body


def test_the_version_row_keeps_the_signature_and_the_trust() -> None:
    body = " ".join(" ".join(_statements()).split())
    for column in ("signature BYTEA,", "publisher TEXT NOT NULL,", "tier TEXT NOT NULL,"):
        assert column in body, column
