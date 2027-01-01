"""The format of an app release (WS-STU PUB-2a-3, task 5600, ``app_store.md`` §4, §5.1 to §5.3).

Code: ``packages/acb_common/acb_common/app_release.py``. The zip, the source,
the commit, the folder and the version are ``test_app_catalog_ingest.py``.

1. The tag, the asset names and the zip name of §5.1.
2. The strict JSON of §5.2: unknown, duplicate and missing keys, wrong
   types, ``true`` as a number, a fraction, NaN, a long number, deep nesting.
3. Each field rule of ``release.json`` and ``listing.json``.
4. The shape of the Ed25519 key and signature (G3), and ``proof_unsupported`` (G4).
5. The golden release in ``tests/fixtures/app_release/`` passes, and its
   assets are the output of its recipe.
6. The module stays pure and light, and each reason code has a test.

Each test names the reason code it pins. Mutation: remove the check of that
code in ``app_release.py`` -> red.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import re
from pathlib import Path
from typing import Any

import pytest
from acb_common import app_release as ar
from acb_common.app_release import ReleaseRefused

_ROOT = Path(__file__).resolve().parents[2]
_GOLDEN = _ROOT / "tests" / "fixtures" / "app_release"
_MODULE = _ROOT / "packages" / "acb_common" / "acb_common" / "app_release.py"


def _release_doc() -> dict[str, Any]:
    return json.loads((_GOLDEN / "assets" / "release.json").read_text(encoding="utf-8"))


def _listing_doc() -> dict[str, Any]:
    return json.loads((_GOLDEN / "folder" / "listing.json").read_text(encoding="utf-8"))


def _bytes(doc: Any) -> bytes:
    return json.dumps(doc).encode("utf-8")


def _refused(code: str, fn: Any, *args: Any, **kwargs: Any) -> ReleaseRefused:
    with pytest.raises(ReleaseRefused) as info:
        fn(*args, **kwargs)
    assert info.value.code == code, info.value.code
    assert info.value.message == ar.REASONS[code]
    return info.value


# ── 1. the tag and the assets ─────────────────────────────────────────────


def test_a_good_tag_gives_its_slug_and_version() -> None:
    assert ar.parse_tag("hello-visits@1.0.0") == ("hello-visits", "1.0.0")
    assert ar.zip_name("hello-visits", "1.0.0") == "hello-visits-1.0.0.zip"


@pytest.mark.parametrize("tag", ["hello-visits", "hello@1.0", "hello@1.0.0@2", "Hello@1.0.0",
                                 "hello@01.0.0", "hello@1.0.0\n", "@1.0.0", "hello@v1.0.0",
                                 "hello@\u0661.0.0", None, 7])
def test_tag_invalid(tag: Any) -> None:
    _refused("tag_invalid", ar.parse_tag, tag)


def test_asset_missing() -> None:
    _refused("asset_missing", ar.check_assets, "a", "1.0.0", ["release.json"])
    _refused("asset_missing", ar.check_assets, "a", "1.0.0", ["a-1.0.0.zip"])
    _refused("asset_missing", ar.check_assets, "a", "1.0.0", ["a-1.0.0.zip", "release.json"],
             proof_type="publisher_key")


def test_asset_unexpected() -> None:
    _refused("asset_unexpected", ar.check_assets, "a", "1.0.0",
             ["a-1.0.0.zip", "release.json", "README.md"])
    _refused("asset_unexpected", ar.check_assets, "a", "1.0.0",
             ["a-1.0.0.zip", "release.json", "release.json.sig"], proof_type="none")


def test_the_signature_is_optional_before_the_proof_is_read() -> None:
    ar.check_assets("a", "1.0.0", ["a-1.0.0.zip", "release.json"])
    ar.check_assets("a", "1.0.0", ["a-1.0.0.zip", "release.json", "release.json.sig"])
    ar.check_assets("a", "1.0.0", ["a-1.0.0.zip", "release.json", "release.json.sig"],
                    proof_type="publisher_key")
    ar.check_assets("a", "1.0.0", ["a-1.0.0.zip", "release.json"], proof_type="none")


# ── 2. the strict JSON ─────────────────────────────────────────────────────


def test_json_not_utf8() -> None:
    _refused("json_not_utf8", ar.loads_strict, b'{"a": "\xff"}')


@pytest.mark.parametrize("text", [b"{", b"{'a': 1}", b'{"a": 1,}', b"\xef\xbb\xbf{}", b""])
def test_json_syntax(text: bytes) -> None:
    _refused("json_syntax", ar.loads_strict, text)


def test_json_duplicate_key() -> None:
    _refused("json_duplicate_key", ar.loads_strict, b'{"a": 1, "a": 1}')
    _refused("json_duplicate_key", ar.loads_strict, b'{"o": {"k": 1, "k": 2}}')


def test_json_too_deep() -> None:
    deep = b"[" * 33 + b"]" * 33
    _refused("json_too_deep", ar.loads_strict, deep)
    ar.loads_strict(b"[" * 32 + b"]" * 32)
    # A bracket in a string does not count.
    ar.loads_strict(json.dumps({"a": "[" * 100}).encode())
    # A very deep text gives the code, never a RecursionError.
    _refused("json_too_deep", ar.loads_strict, b"[" * 100000 + b"]" * 100000)


@pytest.mark.parametrize("text", [b'{"a": NaN}', b'{"a": Infinity}', b'{"a": -Infinity}',
                                  b'{"a": 1234567890123456}', b'{"a": 1.5}', b'{"a": 1e3}'])
def test_json_bad_number(text: bytes) -> None:
    _refused("json_bad_number", ar.loads_strict, text)


def test_a_folder_file_may_hold_a_fraction_but_no_huge_number() -> None:
    assert ar.loads_strict(b'{"a": 1.5}', floats=True) == {"a": 1.5}
    assert ar.loads_strict(b'{"a": 123456789012345}') == {"a": 123456789012345}
    _refused("json_bad_number", ar.loads_strict, b'{"a": 1e999}', floats=True)
    _refused("json_bad_number", ar.loads_strict, b'{"a": NaN}', floats=True)


@pytest.mark.parametrize("text", [b"[]", b"1", b'"x"', b"null"])
def test_json_not_object(text: bytes) -> None:
    _refused("json_not_object", ar.parse_release_json, text)
    _refused("json_not_object", ar.parse_listing_json, text)


def test_release_too_large() -> None:
    doc = _release_doc()
    doc["changelog"] = "x" * (ar.MAX_RELEASE_BYTES + 1)
    _refused("release_too_large", ar.parse_release_json, _bytes(doc))


# ── 3. release.json ────────────────────────────────────────────────────────


def test_the_golden_release_json_parses() -> None:
    release = ar.parse_release_json((_GOLDEN / "assets" / "release.json").read_bytes())
    assert (release.slug, release.version, release.proof_type) == (
        "hello-visits", "1.0.0", "publisher_key")
    assert release.kit == ("1", "1") and release.key_id == "c8523a29cbcd641f"


def test_release_field_unknown() -> None:
    doc = _release_doc()
    doc["extra"] = 1
    _refused("field_unknown", ar.parse_release_json, _bytes(doc))
    doc = _release_doc()
    doc["proof"]["attestation_url"] = "https://example.com"
    _refused("field_unknown", ar.parse_release_json, _bytes(doc))
    doc = _release_doc()
    doc["kit"]["mid"] = "1"
    _refused("field_unknown", ar.parse_release_json, _bytes(doc))


@pytest.mark.parametrize("key", sorted(ar.RELEASE_KEYS))
def test_release_field_missing(key: str) -> None:
    doc = _release_doc()
    del doc[key]
    _refused("field_missing", ar.parse_release_json, _bytes(doc))


def test_release_proof_field_missing() -> None:
    doc = _release_doc()
    del doc["proof"]["key_id"]
    _refused("field_missing", ar.parse_release_json, _bytes(doc))
    doc["proof"] = {}
    _refused("field_missing", ar.parse_release_json, _bytes(doc))
    doc = _release_doc()
    doc["kit"] = {"min": "1"}
    _refused("field_missing", ar.parse_release_json, _bytes(doc))


@pytest.mark.parametrize(("key", "value"), [
    ("format", True), ("format", "1"), ("size", True), ("size", "1652"), ("slug", 1),
    ("version", 1), ("zip", None), ("sha256", 1), ("repository", []), ("commit", 1),
    ("kit", ["1", "1"]), ("kit", {"min": 1, "max": 1}), ("changelog", 1), ("licence", 1),
    ("publisher", 1), ("proof", "publisher_key"), ("proof", {"type": 1}),
    ("proof", {"type": "publisher_key", "key_id": 1}),
])
def test_release_field_type(key: str, value: Any) -> None:
    doc = _release_doc()
    doc[key] = value
    _refused("field_type", ar.parse_release_json, _bytes(doc))


@pytest.mark.parametrize(("key", "value"), [
    ("slug", "Hello"), ("slug", "1hello"), ("slug", "h" * 49), ("version", "1.0"),
    ("version", "01.0.0"), ("size", 0), ("size", ar.MAX_ZIP_BYTES + 1), ("sha256", "A" * 64),
    ("sha256", "a" * 63), ("commit", "g" * 40), ("commit", "A" * 40),
    ("repository", "owner"), ("repository", "-owner/name"), ("repository", "owner/.."),
    ("repository", "owner/na me"), ("kit", {"min": "2", "max": "1"}),
    ("kit", {"min": "a", "max": "1"}), ("changelog", ""), ("changelog", "x" * 4001),
    ("licence", "MIT OR Apache-2.0"), ("licence", ""),
    ("publisher", "Aroh"), ("publisher", "a"), ("zip", "x" * 201),
    ("proof", {"type": "publisher_key", "key_id": "C8523A29CBCD641F"}),
    ("proof", {"type": "publisher_key", "key_id": "c8523a29"}),
    ("proof", {"type": "sigstore"}),
])
def test_release_field_value(key: str, value: Any) -> None:
    doc = _release_doc()
    doc[key] = value
    _refused("field_value", ar.parse_release_json, _bytes(doc))


@pytest.mark.parametrize("version", ["1.0." + "1" * 5000, "1" * 5000 + ".0.0", "1.0.1234567890"],
                         ids=["long-patch", "long-major", "ten-digits"])
def test_a_huge_version_number_is_a_refusal_and_never_a_value_error(version: str) -> None:
    """P1-1: ``int()`` of more than 4300 digits raises ``ValueError``. Each
    path that reads a version gives a reason code instead."""
    _refused("tag_invalid", ar.parse_tag, f"hello@{version}")
    doc = _release_doc()
    doc["version"] = version
    _refused("field_value", ar.parse_release_json, _bytes(doc))
    listing = _listing_doc()
    listing["version"] = version
    _refused("field_value", ar.parse_listing_json, _bytes(listing))


def test_a_version_keeps_nine_digits_in_each_number() -> None:
    from acb_common.studio_templates.bundles import parse_version

    assert parse_version("123456789.0.10") == (123456789, 0, 10)
    assert parse_version("1.10.0") > parse_version("1.9.0")  # type: ignore[operator]
    assert parse_version("1.0.0" + "0" * 30) is None


@pytest.mark.parametrize("text", [b'{"a": "x\\u0000y"}', b'{"a": "\\ud800"}',
                                  b'{"a": ["\\udfff"]}', b'{"\\ud800": 1}',
                                  b'{"a": {"b": "\\u0000"}}'])
def test_json_bad_text(text: bytes) -> None:
    """P2-3: a NUL or a lone half of a UTF-16 pair fails a later database
    write, so the parse refuses it in each key and each text value."""
    _refused("json_bad_text", ar.loads_strict, text)


def test_json_bad_text_in_release_and_listing_fields() -> None:
    doc = _release_doc()
    doc["changelog"] = "a\x00b"
    _refused("json_bad_text", ar.parse_release_json, _bytes(doc))
    doc["changelog"] = "a\ud800b"
    _refused("json_bad_text", ar.parse_release_json, json.dumps(doc).encode())
    listing = _listing_doc()
    listing["description"] = "visits \udc00"
    _refused("json_bad_text", ar.parse_listing_json, json.dumps(listing).encode())
    # A full pair is one character, and it passes.
    listing["description"] = "visits \U0001f600"
    assert ar.parse_listing_json(json.dumps(listing).encode()).description.endswith("\U0001f600")


_ESCAPED_KEY = "sk-" + "a" * 40


def test_an_escaped_key_in_listing_or_release_is_a_key_shape() -> None:
    """P2-2: ``json.dumps`` writes each character as ``\\uXXXX``, so the raw
    text holds no key. The scan of the decoded text finds it."""
    listing = _listing_doc()
    listing["description"] = f"Use {_ESCAPED_KEY} to sign in."
    raw = json.dumps(listing).replace("sk-", "\\u0073k-").encode()
    assert b"sk-" not in raw
    _refused("key_shape", ar.parse_listing_json, raw)
    doc = _release_doc()
    doc["changelog"] = f"Key {_ESCAPED_KEY}."
    raw = json.dumps(doc).replace("sk-", "\\u0073k-").encode()
    _refused("key_shape", ar.parse_release_json, raw)


@pytest.mark.parametrize("support", ["help me", "http://aroh.example", "javascript:alert(1)",
                                     "https://", "https://a b", "ftp://aroh.example"])
def test_support_is_an_https_or_mailto_link(support: str) -> None:
    """P3-2: ``app_store.md`` §4 item 12."""
    listing = _listing_doc()
    listing["support"] = support
    _refused("field_value", ar.parse_listing_json, _bytes(listing))
    listing["support"] = "mailto:help@aroh.example"
    assert ar.parse_listing_json(_bytes(listing)).support == "mailto:help@aroh.example"


@pytest.mark.parametrize("support", ["https://aroh.example/\u202esupport",
                                     "https://\u0430roh.example", "mailto:h\u00e9lp@aroh.example"],
                         ids=["bidi", "cyrillic", "latin-accent"])
def test_support_is_printable_ascii_after_the_scheme(support: str) -> None:
    """Fix round 2, P3-c: a bidi mark or a look-alike letter refuses the link."""
    listing = _listing_doc()
    listing["support"] = support
    _refused("field_value", ar.parse_listing_json, json.dumps(listing).encode())


def test_the_depth_scan_is_linear_on_a_string_with_no_end() -> None:
    """P1-2: a string of 1 MiB that never ends. The old scan took about an
    hour on this text. The size is fixed and does not follow the cap, because
    the limit of 5 s is fixed too. A linear scan takes 0.2 s for each MiB."""
    import time

    text = b'"' + b'\\"' * (512 * 1024 - 1)
    assert len(text) < ar.MAX_UNPACKED_BYTES
    started = time.perf_counter()
    _refused("json_syntax", ar.loads_strict, text)
    _refused("json_syntax", ar.loads_strict, text, floats=True)
    assert time.perf_counter() - started < 5.0
    # A bracket after an escaped quote is still in the string.
    assert ar.loads_strict(b'{"a": "\\"[[[["}') == {"a": '"[[[['}
    _refused("json_too_deep", ar.loads_strict, b'{"a": "\\\\"' + b"[" * 40 + b"]" * 40 + b"}")


def test_format_unsupported() -> None:
    doc = _release_doc()
    doc["format"] = 2
    _refused("format_unsupported", ar.parse_release_json, _bytes(doc))


def test_a_release_with_an_attestation_is_proof_unsupported() -> None:
    doc = _release_doc()
    doc["proof"] = {"type": "github_attestation", "attestation_url": "https://example.com"}
    _refused("proof_unsupported", ar.parse_release_json, _bytes(doc))


def test_the_proof_none_has_no_key_id() -> None:
    doc = _release_doc()
    doc["proof"] = {"type": "none"}
    assert ar.parse_release_json(_bytes(doc)).key_id is None
    doc["proof"] = {"type": "none", "key_id": "c8523a29cbcd641f"}
    _refused("field_unknown", ar.parse_release_json, _bytes(doc))


# ── 3b. listing.json ───────────────────────────────────────────────────────


def test_the_golden_listing_parses() -> None:
    listing = ar.parse_listing_json((_GOLDEN / "folder" / "listing.json").read_bytes())
    assert listing.publisher == "aroh" and listing.locked == ("object:visit",)


def test_the_listing_keys_are_the_repository_keys_with_three_more() -> None:
    from acb_common.studio_templates.bundles import LISTING_KEYS

    want = (LISTING_KEYS - {"standard"}) | {"icon", "kit", "changelog"}
    assert want == ar.RELEASE_LISTING_KEYS
    assert set(_listing_doc()) == ar.RELEASE_LISTING_KEYS


def test_listing_field_unknown() -> None:
    doc = _listing_doc()
    doc["standard"] = True
    _refused("field_unknown", ar.parse_listing_json, _bytes(doc))


@pytest.mark.parametrize("key", sorted(ar.RELEASE_LISTING_KEYS))
def test_listing_field_missing(key: str) -> None:
    doc = _listing_doc()
    del doc[key]
    _refused("field_missing", ar.parse_listing_json, _bytes(doc))


@pytest.mark.parametrize(("key", "value"), [
    ("icon", 1), ("category", True), ("description", None), ("support", 1),
    ("data_statement", []), ("deprecated", "object:visit"), ("locked", [1]),
])
def test_listing_field_type(key: str, value: Any) -> None:
    doc = _listing_doc()
    doc[key] = value
    _refused("field_type", ar.parse_listing_json, _bytes(doc))


@pytest.mark.parametrize(("key", "value"), [
    ("icon", "Rocket"), ("category", " "), ("description", "x" * 2001),
    ("locked", ["object:visit", "object:visit"]), ("deprecated", [""]),
])
def test_listing_field_value(key: str, value: Any) -> None:
    doc = _listing_doc()
    doc[key] = value
    _refused("field_value", ar.parse_listing_json, _bytes(doc))


def test_a_huge_listing_is_refused() -> None:
    doc = _listing_doc()
    doc["description"] = "x" * (ar.MAX_UNPACKED_BYTES + 1)
    _refused("zip_unpacked_too_large", ar.parse_listing_json, _bytes(doc))


# ── 4. the key and the signature (G3, G4) ──────────────────────────────────


def _source() -> dict[str, Any]:
    return json.loads((_GOLDEN / "source.json").read_text(encoding="utf-8"))["source"]


def test_the_key_id_is_the_first_16_hex_of_the_sha256_of_the_raw_key() -> None:
    public = _source()["public_key"]
    raw = base64.b64decode(public)
    assert len(raw) == 32
    assert ar.key_id(public) == hashlib.sha256(raw).hexdigest()[:16] == _release_doc()[
        "proof"]["key_id"]


@pytest.mark.parametrize("bad", ["", "not base64!", base64.b64encode(b"x" * 31).decode(),
                                 base64.b64encode(b"x" * 33).decode(), None, 5,
                                 base64.b64encode(b"x" * 32).decode().rstrip("=") + "\n"])
def test_a_bad_public_key_is_source_invalid(bad: Any) -> None:
    _refused("source_invalid", ar.decode_public_key, bad)


def test_the_golden_signature_decodes_to_64_bytes() -> None:
    sig = (_GOLDEN / "assets" / "release.json.sig").read_bytes()
    assert sig.endswith(b"\n") and len(ar.decode_signature(sig)) == 64
    assert ar.decode_signature(sig.rstrip(b"\n")) == ar.decode_signature(sig)


@pytest.mark.parametrize("bad", [
    b"", b"\n", base64.b64encode(b"s" * 63), base64.b64encode(b"s" * 65),
    base64.b64encode(b"s" * 64) + b"\n\n", base64.b64encode(b"s" * 64) + b"\r\n",
    b" " + base64.b64encode(b"s" * 64), base64.b64encode(b"s" * 64).replace(b"=", b""),
    base64.urlsafe_b64encode(b"\xff" * 64), b"A" * 300, b"\xff" * 88,
])
def test_signature_malformed(bad: bytes) -> None:
    _refused("signature_malformed", ar.decode_signature, bad)


def test_a_signature_with_bits_after_the_end_is_malformed() -> None:
    good = base64.b64encode(b"s" * 64).decode()
    # The last character before "==" carries 4 unused bits. A strict decode
    # refuses the text that sets them, because two texts would give one signature.
    loose = good[:-3] + chr(ord(good[-3]) + 1) + "=="
    assert base64.b64decode(loose) == base64.b64decode(good)
    _refused("signature_malformed", ar.decode_signature, loose.encode())


# ── 5. the golden release ──────────────────────────────────────────────────


def test_the_golden_assets_are_the_output_of_the_recipe() -> None:
    """The committed zip and release.json are what ``make_golden.py`` builds
    from the committed folder. So the golden never drifts from its source."""
    import importlib.util
    import zipfile

    spec = importlib.util.spec_from_file_location("make_golden", _GOLDEN / "make_golden.py")
    assert spec is not None and spec.loader is not None
    make = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(make)
    data = (_GOLDEN / "assets" / "hello-visits-1.0.0.zip").read_bytes()
    folder = {p.relative_to(_GOLDEN / "folder").as_posix(): p.read_bytes()
              for p in (_GOLDEN / "folder").rglob("*") if p.is_file()}
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        assert {i.filename: zf.read(i) for i in zf.infolist()} == folder
    assert ar.read_zip(data) == folder
    release = _release_doc()
    assert release["size"] == len(data)
    assert release["sha256"] == hashlib.sha256(data).hexdigest()
    # The bytes of deflate can differ with the zlib version, so the rebuild
    # compares the files, and the committed zip pins the bytes.
    assert ar.read_zip(make.build_zip(_GOLDEN / "folder")) == folder
    tree = json.loads((_GOLDEN / "source.json").read_text(encoding="utf-8"))["tree"]
    for path, body in folder.items():
        assert tree[f"apps/hello-visits/{path}"] == ar.blob_sha1(body)


def test_the_golden_field_names_are_the_format() -> None:
    """``aroh-apps`` copies these names. A rename here breaks the producer."""
    assert list(_release_doc()) == ["format", "slug", "version", "zip", "size", "sha256", "kit",
                                    "changelog", "licence", "publisher", "repository", "commit",
                                    "proof"]
    assert set(_release_doc()) == ar.RELEASE_KEYS
    assert list(_release_doc()["proof"]) == ["type", "key_id"]


def test_the_blob_sha1_is_the_git_blob_id() -> None:
    # ``git hash-object`` of an empty file and of "hello\n".
    assert ar.blob_sha1(b"") == "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391"
    assert ar.blob_sha1(b"hello\n") == "ce013625030ba8dba906f756967f9e9ca394464a"


# ── 6. purity, and a test for each reason ──────────────────────────────────


def test_the_slug_shape_is_the_shape_of_the_app_id() -> None:
    from acb_common import studio_manifest

    assert ar.SLUG_RE.pattern == studio_manifest._DASHED


def test_the_module_is_pure_and_light() -> None:
    """No network, no database, no ``cryptography`` (slice D checks the
    signature), no gateway and no ``acb_skills``. The Console imports it."""
    text = _MODULE.read_text(encoding="utf-8")
    imports = re.findall(r"^(?:from|import)\s+([\w.]+)", text, flags=re.M)
    banned = ("cryptography", "gateway", "acb_skills", "sqlalchemy", "httpx", "requests",
              "redis", "socket", "urllib", "os", "pathlib", "subprocess", "asyncio",
              "tempfile", "shutil")
    assert [m for m in imports if m.split(".")[0] in banned] == []
    assert re.search(r"(?<![.\w])open\(", text) is None
    assert ".extract" not in text and "write_bytes" not in text and "write_text" not in text


def test_each_reason_code_has_a_test() -> None:
    """Each code of ``REASONS`` shows in a test of this file or of
    ``test_app_catalog_ingest.py`` as a quoted string. A new code needs a test."""
    text = Path(__file__).read_text(encoding="utf-8") + (
        _ROOT / "tests" / "unit" / "test_app_catalog_ingest.py").read_text(encoding="utf-8")
    missing = [code for code in ar.REASONS if f'"{code}"' not in text]
    assert missing == []


def test_each_raise_names_a_known_code() -> None:
    text = _MODULE.read_text(encoding="utf-8")
    raised = set(re.findall(r'ReleaseRefused\(\s*"([a-z0-9_]+)"', text))
    assert raised <= set(ar.REASONS)
    assert set(ar.REASONS) <= raised, "a code that no check raises"
