"""Task 1272 - the credential patterns live in ONE list.

Fence (R7): ``test_no_second_credential_list`` fails when a regex literal that
holds a known credential prefix appears outside ``secret_shapes.py`` and
outside ``_ALLOWED`` below. Each allow-list row carries its reason.
"""

from __future__ import annotations

import random
import re
import time
from pathlib import Path

import pytest
from acb_common.secret_shapes import (
    CODE_KEY_SHAPES,
    KEY_SHAPES,
    REDACTION_BEARER,
    REDACTION_SHAPES,
    SECRET_SHAPES,
    holds_code_key_shape,
    looks_like_secret,
)

_REPO = Path(__file__).resolve().parents[2]
_ONE_LIST = "packages/acb_common/acb_common/secret_shapes.py"

#: Files that may keep a credential-prefix regex. One reason per file.
_ALLOWED: dict[str, str] = {
    "apps/services/customer_console/customer_console/main.py": (
        "The Customer Console is a separate deployable. Its pyproject lists no "
        "acb_common, and test_console_dependency_boundary keeps the two apart. "
        "Its _KEY_SHAPE scrubs a vendor error and needs 6-character fragments."
    ),
    "apps/connectors/tally_bridge/tally_bridge/diagnostics.py": (
        "The Tally Bridge is a program on the customer's computer. Its pyproject "
        "lists no acb_common and the program never ships it. Its _JWT scrubs one "
        "log line of the diagnostics block, with no length floor (task 5878)."
    ),
    "scripts/reaper.py": (
        "A stdlib-only operations script. It runs outside the workspace venv, so "
        "it cannot import acb_common."
    ),
}

#: A regex literal that names a credential prefix: the prefix, then a class or alternation.
_SHAPE_LITERAL = re.compile(
    r"sk-\\?\[|gh\\?\[pous|AKIA\\?[\[|]|AIza\\?\[|xox\\?\[|cc_(?:live|depl)[-_]?\\?\["
    r"|github_pat_\\?\[|\\?\[spr\\?\]k_|\b[spr]k_(?:live|test)_|\b(?:sk|rk|pk)\)?_(?:live|test)_|\(\?:[spr|]*k\)?_(?:live|test)|\(\?:[a-z|]*(?:gsk|xai|pplx)\b|eyJ\\?\["
)
_SCAN_ROOTS = ("apps", "packages", "scripts", "evals")


def test_no_second_credential_list() -> None:
    found: list[str] = []
    for root in _SCAN_ROOTS:
        for path in (_REPO / root).rglob("*.py"):
            rel = path.relative_to(_REPO).as_posix()
            parts = rel.split("/")
            if rel == _ONE_LIST or rel in _ALLOWED or "tests" in parts or "node_modules" in parts:
                continue
            if ".venv" in parts or "site-packages" in parts:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            for n, line in enumerate(text.splitlines(), 1):
                if _SHAPE_LITERAL.search(line):
                    found.append(f"{rel}:{n}: {line.strip()[:90]}")
    assert not found, (
        "A credential pattern list appeared outside secret_shapes.py. Import it from "
        "acb_common.secret_shapes, or add the file to _ALLOWED with a reason:\n"
        + "\n".join(found)
    )


def test_allow_list_rows_still_hit() -> None:
    """A stale allow-list row hides a gap. Each row must still match a literal."""
    for rel, reason in _ALLOWED.items():
        text = (_REPO / rel).read_text(encoding="utf-8")
        assert reason.strip()
        assert _SHAPE_LITERAL.search(text), f"{rel} no longer needs its allow-list row"


@pytest.mark.parametrize(
    "sample",
    [
        "sk-" + "a" * 20,
        "sk_live_" + "A1b2C3d4E5",
        "rk_test_" + "A1b2C3d4E5",
        "AKIA" + "A" * 16,
        "ASIA" + "B" * 16,
        "AIza" + "x" * 35,
        "ghp_" + "a" * 24,
        "github_pat_" + "a" * 24,
        "xoxb-" + "1" * 12,
        "cc_live_abcdef_" + "z" * 10,
        "cc_depl_abcdef_" + "z" * 10,
        "gsk_" + "a" * 20,
    ],
)
def test_each_shape_is_found_and_scrubbed(sample: str) -> None:
    assert looks_like_secret(f"x {sample} y")
    scrubbed = f"x {sample} y"
    for rx in REDACTION_SHAPES:
        scrubbed = rx.sub("#", scrubbed)
    assert sample[6:] not in scrubbed


def test_a_sandbox_capability_is_scrubbed() -> None:
    """Task 4890: a sandbox capability (``msbx_`` and 43 URL-safe
    characters) and a fragment of one go. The bare prefix stays. Mutation:
    drop the ``msbx_`` row of ``REDACTION_SHAPES`` -> red."""
    for sample in ("msbx_" + "aB3-_" * 8 + "xyz", "msbx_abc123"):
        out = f"x {sample} y"
        for rx in REDACTION_SHAPES:
            out = rx.sub("#", out)
        assert out == "x # y", sample
    text = "the prefix msbx_ and amsbx_abcdef stay"
    for rx in REDACTION_SHAPES:
        assert rx.sub("#", text) == text


@pytest.mark.parametrize("head", ["gl" + "pat-", "np" + "m_", "h" + "f_", "whs" + "ec_",
                                  "sb" + "p_", "GOC" + "SPX-", "ya" + "29."])
def test_a_form_of_the_scrub_view_only(head: str) -> None:
    """Task 7391. Each form goes from a scrubbed text. No view that refuses a
    save, a clone or a run holds it, so those callers do not change."""
    key = head + "0f1e2d3c4b5a69788796a5b4c3d2e1f00f1e2d3c"
    out = f"x {key} y"
    for rx in REDACTION_SHAPES:
        out = rx.sub("#", out)
    assert out == "x # y"
    assert not looks_like_secret(key) and not holds_code_key_shape(key)
    assert not any(rx.search(key) for rx in KEY_SHAPES)
    plain = "npm_config_cache, hf_hub_download, whsec_ and sbp_ stay"
    assert not any(rx.search(plain) for rx in REDACTION_SHAPES)


def test_the_one_time_code_of_a_machine_is_scrubbed() -> None:
    """SRV-2a (task 7469): a code (``mec_`` and 43 URL-safe characters) goes
    from a scrubbed text, and a name with that prefix stays. Mutation: drop
    ``ec`` from the ``m(?:...)_`` row of ``REDACTION_SHAPES`` -> red."""
    from acb_auth.foreman_enroll import new_code, well_formed

    for _ in range(50):
        code = new_code()
        out = f"x {code} y"
        for rx in REDACTION_SHAPES:
            out = rx.sub("#", out)
        assert well_formed(code) and out == "x # y"
    plain = "mec_ and mec_registration_handle stay"
    assert not any(rx.search(plain) for rx in REDACTION_SHAPES)


def test_cc_live_and_aiza_are_in_the_key_view() -> None:
    assert any(rx.search("cc_live_abcdef_secret") for rx in KEY_SHAPES)
    assert any(rx.search("AIza" + "q" * 35) for rx in KEY_SHAPES)
    assert not any(rx.search("task-123 and ask-me") for rx in KEY_SHAPES)


def test_short_fragments_scrub_but_do_not_flag() -> None:
    assert not looks_like_secret("sk-abc123")
    assert REDACTION_SHAPES[0].sub("#", "err sk-abc123 end") == "err # end"
    assert REDACTION_BEARER.sub("#", "Authorization: Bearer abc") == "Authorization: #"


def test_every_pattern_is_linear() -> None:
    """A 20,000 character hostile string costs well under a second per pattern."""
    hostile = [
        "sk-" + "a" * 20000 + "!",
        "eyJ" + "a" * 20000 + "." + "b" * 20000,
        "eyJaaaaa." + "a." * 10000,
        "bearer " + "a" * 20000,
        "password" + " " * 20000 + "x",
        "-----BEGIN " + "A " * 10000,
        "xox" + "b-" * 10000,
        "github_pat_" + "_" * 20000,
        "AKIA" + "A" * 20000,
        "AIza" + "-" * 20000,
        "cc_live_" + "_" * 20000,
        "msbx_" + "-" * 20000,
    ]
    patterns = [rx for _, rx in SECRET_SHAPES] + list(REDACTION_SHAPES) + [REDACTION_BEARER]
    start = time.perf_counter()
    for rx in patterns:
        for text in hostile:
            rx.search(text)
            rx.sub("#", text)
    assert time.perf_counter() - start < 10.0


@pytest.mark.parametrize(
    "benign", ["fw-config-update", "gsk_summary", "csk_total_rows", "xai_grok_thing"]
)
def test_plain_words_are_not_scrubbed(benign: str) -> None:
    text = f"see {benign} here"
    for rx in REDACTION_SHAPES:
        assert rx.sub("#", text) == text


def test_real_shaped_vendor_keys_are_scrubbed() -> None:
    for key in ("gsk_" + "a1B2" * 6, "xai-" + "q" * 20, "pplx-" + "z9" * 10):
        out = f"k {key} e"
        for rx in REDACTION_SHAPES:
            out = rx.sub("#", out)
        assert out == "k # e"


@pytest.mark.parametrize(
    "old", ["pk-abcdef12", "rk-abcdef12", "sk_other_abc123", "eyJh.b.c", "eyJhb_c.d-e.f9"]
)
def test_old_tool_refusals_coverage_is_kept(old: str) -> None:
    out = f"x {old} y"
    for rx in REDACTION_SHAPES:
        out = rx.sub("#", out)
    assert out == "x # y"


# ── task 5381: a PEM private key body and a password pair ───────────────────

_PEM_BODY = (
    "MIIEowIBAAKCAQEA1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8S9t0U1v2W3x4Y5z6\n"
    "AbCdEfGhIjKlMnOpQrStUvWxYz0123456789+/AbCdEfGhIjKlMnOpQrStUvWx==\n"
)
_PEM_LINES = [line for line in _PEM_BODY.splitlines() if line]


def _scrubbed(text: str) -> str:
    """*text* through the one list, in the order of the model scrub."""
    for rx in (REDACTION_BEARER, *REDACTION_SHAPES):
        text = rx.sub("(secret)", text)
    return text


@pytest.mark.parametrize("label", ["RSA ", "OPENSSH ", "EC ", "ENCRYPTED ", ""])
def test_a_whole_pem_block_is_scrubbed(label: str) -> None:
    """Task 5381. The BEGIN line, the body and the END line all go. The text
    before and after the block stays. Mutation: drop the PEM row -> red."""
    block = f"-----BEGIN {label}PRIVATE KEY-----\n{_PEM_BODY}-----END {label}PRIVATE KEY-----"
    out = _scrubbed(f"before the key\n{block}\nafter the key.")
    assert out == "before the key\n(secret)\nafter the key."


def test_a_pem_block_with_no_end_line_is_scrubbed_to_the_end() -> None:
    """Task 5381. The cap cut the block, so no END line follows. The match
    runs to the end of the text, and no body line stays."""
    out = _scrubbed(f"total 3\n-----BEGIN RSA PRIVATE KEY-----\n{_PEM_BODY}{_PEM_LINES[0][:20]}")
    assert out == "total 3\n(secret)"


def test_a_pem_block_keeps_the_text_after_its_end_line() -> None:
    """Task 5381. The body stops at the END line. The encrypted headers go
    with the body. The text after the END line, and a second block, stay apart."""
    block = (
        "-----BEGIN RSA PRIVATE KEY-----\nProc-Type: 4,ENCRYPTED\n"
        f"DEK-Info: AES-128-CBC,ABCDEF0123456789\n\n{_PEM_BODY}-----END RSA PRIVATE KEY-----"
    )
    assert _scrubbed(f"{block}\nrow 2 ok\n{block}") == "(secret)\nrow 2 ok\n(secret)"
    escaped = block.replace("\n", "\\n")
    assert _scrubbed(f'{{"key": "{escaped}\\n", "n": 1}}') == '{"key": "(secret)\\n", "n": 1}'


def test_a_key_shape_inside_the_body_does_not_split_the_block() -> None:
    """Task 5381. A body line can start with ``AKIA`` or ``AIza``. The PEM
    row runs before those rows, so no body line stays. Mutation: move the
    PEM row to the end of the list -> red."""
    body = "AKIA" + "QWERTYUIOPASDFGH" + "+abc\nAIza" + "x9" * 20 + "\n"
    block = f"-----BEGIN PRIVATE KEY-----\n{body}-----END PRIVATE KEY-----"
    assert _scrubbed(f"a\n{block}\nb") == "a\n(secret)\nb"


def test_a_public_key_and_a_pem_word_stay() -> None:
    """Task 5381. Only a private key block goes."""
    for text in ("-----BEGIN PUBLIC KEY-----\nMIIBIjAN\n-----END PUBLIC KEY-----",
                 "a PEM file starts with BEGIN."):
        assert _scrubbed(text) == text


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("password=hunter2", "password=(secret)"),
        ('password: "hunter2"', "password: (secret)"),
        ('{"password": "hunter2", "n": 1}', '{"password": (secret), "n": 1}'),
        ("passwd=abc12345", "passwd=(secret)"),
        ("DB_PASSWORD=letmein\nX=1", "DB_PASSWORD=(secret)\nX=1"),
        ("--password=s3cr3t -v", "--password=(secret) -v"),
        ("https://h/?password=abc&user=x", "https://h/?password=(secret)&user=x"),
        ("Password: Hunter2!", "Password: (secret)"),
        ("password = 'correct horse'", "password = (secret)"),
        ("password:\t\thunter2", "password:(secret)"),
    ],
)
def test_a_password_pair_with_a_literal_value_is_scrubbed(text: str, want: str) -> None:
    """Task 5381. The value goes, and the key stays readable. Mutation: drop
    the password row -> red."""
    assert _scrubbed(text) == want


@pytest.mark.parametrize(
    "text",
    [
        "password: required",
        "password: required.",
        "Enter your password:\nthen press Enter",
        "password_hash",
        "password_hash=abc123",
        "password_reset_url=https://x/y",
        "passwords=3",
        "password: >-\n  the block lines stay",
        "password: |\n  the block lines stay",
        "password=(secret)",
        '"password": "(secret)"',
        "password=<secret removed>",
        "password=<redacted>",
        "password=<link removed> and password: <path removed>",
        "password=[redacted] password={secret} password: (required)",
        "password = os.environ['DB_PASSWORD']",
        "password=getpass()",
        "password=${DB_PASS}",
        "Password: ******",
        "if password == 'x':",
        '"password": ""',
    ],
)
def test_a_password_word_with_no_literal_value_stays(text: str) -> None:
    """Task 5381. The rule keeps prose, a column name, code and a value that
    a scrub took already. A word of letters alone after ``:`` stays too."""
    assert _scrubbed(text) == text


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("PGPASSWORD=hunter2 psql", "PGPASSWORD=(secret) psql"),
        ("DBPASSWORD=x9", "DBPASSWORD=(secret)"),
        ("adminPassword=x", "adminPassword=(secret)"),
        ('{"newPassword": "hunter2"}', '{"newPassword": (secret)}'),
        ('dbPassword: "s3cret"', "dbPassword: (secret)"),
        ("mypassword=x1", "mypassword=(secret)"),
        ("root_passwd=x1", "root_passwd=(secret)"),
    ],
)
def test_a_key_with_letters_before_password_is_scrubbed(text: str, want: str) -> None:
    """Task 5381 fix round. Letters, digits and ``_`` may stand before the
    key word. So ``mypassword=x1`` goes now. A suffix still stops the match,
    so ``password_hash`` and ``passwords=3`` stay (the test above)."""
    assert _scrubbed(text) == want


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ('password: "hun\\"ter2" ok', "password: (secret) ok"),
        ('{"password": "a\\"b c d", "n": 1}', '{"password": (secret), "n": 1}'),
        ("password='o\\'brien1' ok", "password=(secret) ok"),
        ('{\\"password\\": \\"hunter2\\", \\"n\\": 1}',
         '{\\"password\\": (secret), \\"n\\": 1}'),
        ('password=\\"hunter2\\" ok', "password=(secret) ok"),
        ('password=\\"a\\\\\\"b\\" ok', "password=(secret) ok"),
    ],
)
def test_a_quoted_value_runs_to_its_closing_quote(text: str, want: str) -> None:
    """Task 5381 fix round. A quoted value skips an escaped quote, and a
    value in JSON that was encoded twice goes whole. No part of the secret
    stays after the marker."""
    assert _scrubbed(text) == want


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("password => 'hunter2'", "password => (secret)"),
        ("'password' => 'hunter2',", "'password' => (secret),"),
        ("password\t= hunter2", "password\t= (secret)"),
        ("password\t: s3cret", "password\t: (secret)"),
    ],
)
def test_the_separator_stays_and_the_value_goes(text: str, want: str) -> None:
    """Task 5381 fix round. ``=>`` is one separator, so the value goes and
    the operator stays. A tab before the separator counts as a space."""
    assert _scrubbed(text) == want


def test_a_pgp_and_an_ssh2_private_key_block_are_scrubbed() -> None:
    """Task 5381 fix round. The PGP form ends its label with ``BLOCK``. The
    SSH2 form has four dashes and a space on each side of its label."""
    pgp = (
        "-----BEGIN PGP PRIVATE KEY BLOCK-----\nVersion: GnuPG v1.4.11\n\n"
        f"{_PEM_BODY}=AbCd\n-----END PGP PRIVATE KEY BLOCK-----"
    )
    assert _scrubbed(f"a\n{pgp}\nb.") == "a\n(secret)\nb."
    ssh2 = (
        '---- BEGIN SSH2 ENCRYPTED PRIVATE KEY ----\nComment: "rsa-key-20200101"\n'
        f"{_PEM_BODY}---- END SSH2 ENCRYPTED PRIVATE KEY ----"
    )
    assert _scrubbed(f"a\n{ssh2}\nafter the key") == "a\n(secret)\nafter the key"
    assert _scrubbed(f"a\n{ssh2[:120]}") == "a\n(secret)"


@pytest.mark.parametrize(
    ("text", "flagged"),
    [
        ("password=<hunter2>", True),
        ("token=<abc123def>", True),
        ("api_key=<sk-live-abc>", True),
        ("password=<Xy9!kq2abc", True),
        ("password=<secret removed>", False),
        ("password= <secret removed>", False),
        ("password=<redacted>", False),
    ],
)
def test_a_value_that_starts_with_a_bracket_is_still_a_secret(text: str, flagged: bool) -> None:
    """Task 5381 round 3. Only an exact scrub marker is not a secret. A real
    value that starts with ``<`` is one, and four detection gates read
    ``looks_like_secret``. A fail before the fix: the four values were False."""
    assert looks_like_secret(text) is flagged


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("password=<hunter2>", "password=(secret)"),
        ("password=<Xy9!kq2abc ok", "password=(secret) ok"),
    ],
)
def test_a_password_value_that_starts_with_a_bracket_is_scrubbed(text: str, want: str) -> None:
    """Task 5381 round 3. Only an exact marker stays. A second pass changes
    nothing."""
    assert _scrubbed(text) == want
    assert _scrubbed(want) == want


_PGP_BODY = (
    "lQOYBF0abcdEFGHijklMNOPqrstUVWX0123456789+/abcdEFGHijkl\n"
    "ZYXWvutsRQPonmlkJIHGfedcBA9876543210==\n"
)


@pytest.mark.parametrize(
    ("begin", "header", "end"),
    [
        (
            "-----BEGIN PGP PRIVATE KEY BLOCK-----",
            "Comment: Alice <a@x.com>",
            "-----END PGP PRIVATE KEY BLOCK-----",
        ),
        (
            "-----BEGIN PGP PRIVATE KEY BLOCK-----",
            "Comment: Alice's key (work)",
            "-----END PGP PRIVATE KEY BLOCK-----",
        ),
        (
            "---- BEGIN SSH2 ENCRYPTED PRIVATE KEY ----",
            'Comment: "2048-bit rsa, root@host, Mon Jan 01 2024 [x]"',
            "---- END SSH2 ENCRYPTED PRIVATE KEY ----",
        ),
    ],
    ids=["pgp-email-comment", "pgp-apostrophe-comment", "ssh2-quoted-comment"],
)
def test_a_header_line_does_not_stop_the_block(begin: str, header: str, end: str) -> None:
    """Task 5381 round 3. An armor header can hold ``'``, ``(``, ``<``, ``@``
    or ``[``. The row takes up to 8 header lines before the body. No body
    line stays, with the END line and after a cap cut. A fail before the
    fix: the body stayed beside the marker."""
    block = f"{begin}\n{header}\nVersion: GnuPG v2\n\n{_PGP_BODY}{end}"
    assert _scrubbed(f"a\n{block}\nafter the key") == "a\n(secret)\nafter the key"
    out = _scrubbed(f"a\n{begin}\n{header}\n\n{_PGP_BODY}{_PGP_BODY[:30]}")
    assert out == "a\n(secret)", out
    for line in _PGP_BODY.splitlines():
        assert line[:12] not in out


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("cmd = 'psql password=\\'hunter2\\' host=x'", "cmd = 'psql password=(secret) host=x'"),
        ('password = """triple1secret""" ok', "password = (secret) ok"),
        ("password = '''x1''' ok", "password = (secret) ok"),
        ('{\\\\\\"password\\\\\\": \\\\\\"hunter2\\\\\\"}', '{\\\\\\"password\\\\\\": (secret)}'),
        ('password=\\\\\\"hunter2\\\\\\" ok', "password=(secret) ok"),
        ('password=\\\\\\"a\\\\\\\\\\\\\\"b\\\\\\" ok', "password=(secret) ok"),
        ("password=" + "\\" * 15 + '"hunter2' + "\\" * 15 + '" ok', "password=(secret) ok"),
        ('password=ab"cd\'ef ok', "password=(secret) ok"),
    ],
)
def test_every_quote_form_takes_the_whole_value(text: str, want: str) -> None:
    """Task 5381 round 3. ``\\'`` works as ``\\"`` does. A triple quote and a
    value in JSON that was encoded three times go whole. A fail before the
    fix: part of the value stayed beside the marker."""
    assert _scrubbed(text) == want


def test_the_new_rows_are_linear() -> None:
    """Task 5381. The work near each new row grows linearly with the input.
    ``_linear_time.assert_linear`` compares two blocks of equal work, so the
    load of the runner does not decide the result."""
    from tests.unit._linear_time import assert_linear

    hostile = [
        lambda n: ("-----BEGIN RSA PRIVATE KEY-----\n" + "A" * 900) * (n // 932),
        lambda n: "-----BEGIN RSA PRIVATE KEY-----" + "-" * n,
        lambda n: ("-----BEGIN " + "RSA " * 10) * (n // 50),
        lambda n: ("-----BEGIN PRIVATE KEY-----" + "a-" * 450) * (n // 927),
        lambda n: ("---- BEGIN SSH2 PRIVATE KEY ----" + '"a-' * 30) * (n // 120),
        lambda n: "password=" * (n // 9),
        lambda n: "password: " + "a" * n,
        lambda n: "password:" * (n // 9),
        lambda n: "Password=" + "a." * (n // 2),
        lambda n: '"password": "' + "\\x" * (n // 2),
        lambda n: 'password=\\"' + "\\\\\\x" * (n // 4),
        lambda n: "xpassword =>" * (n // 12),
        lambda n: 'password=\\\\\\"' + "\\\\\\\\\\\\" * (n // 6),
        lambda n: 'password="""' + '""x' * (n // 3),
        lambda n: ("password=a" + "\"'" * 300 + " ") * (n // 611),
        lambda n: ("password=" + "\\" * 40 + '"x') * (n // 51),
        lambda n: ("-----BEGIN PRIVATE KEY-----\n" + "Ab-c: " + "x" * 600 + "\n") * (n // 640),
        lambda n: ("-----BEGIN PRIVATE KEY-----\\n" + "X_1:" + "x\\" * 300 + "\\n") * (n // 640),
        lambda n: ("password=<secret>" + "x" * 600 + " ") * (n // 620),
        lambda n: ("password=(secret)" + "!" * 600 + " ") * (n // 620),
        lambda n: "token=<redacted>" * (n // 16),
        lambda n: "ya29." + "a." * (n // 2),
        lambda n: "ya29.a" * (n // 6),
        lambda n: "glpat-" + "a" * 10 + ".a" * (n // 2),
        lambda n: "sbp_a_" * (n // 6),
    ]
    every = (REDACTION_BEARER, *REDACTION_SHAPES, *(rx for _, rx in SECRET_SHAPES))

    def _every(text: str) -> None:
        for rx in every:
            rx.sub("#", text)

    for make in hostile:
        assert_linear(lambda size, make=make: (lambda text=make(size): _every(text)), 160_000)


_JSON_BODY = "lQOYBF0abcdEFGHijklMNOP\nZYXWvutsRQPonmlk0123==\n"


@pytest.mark.parametrize(
    ("begin", "header", "end"),
    [
        (
            "-----BEGIN PGP PRIVATE KEY BLOCK-----",
            "Comment: Alice <a@x.com>",
            "-----END PGP PRIVATE KEY BLOCK-----",
        ),
        (
            "-----BEGIN PGP PRIVATE KEY BLOCK-----",
            "X_Comment1: Alice <a@x.com>",
            "-----END PGP PRIVATE KEY BLOCK-----",
        ),
        (
            "-----BEGIN PGP PRIVATE KEY BLOCK-----",
            "Comment:Alice's key (work)",
            "-----END PGP PRIVATE KEY BLOCK-----",
        ),
        (
            "---- BEGIN SSH2 ENCRYPTED PRIVATE KEY ----",
            'Comment: "root@host [x]"',
            "---- END SSH2 ENCRYPTED PRIVATE KEY ----",
        ),
    ],
    ids=["pgp-email-comment", "pgp-digit-name", "pgp-no-space", "ssh2-quoted-comment"],
)
@pytest.mark.parametrize("as_json", [False, True], ids=["text", "json"])
def test_an_armor_header_in_any_form_does_not_stop_the_block(
    begin: str, header: str, end: str, as_json: bool
) -> None:
    """Task 5381 round 4. A header name can hold a digit or ``_``, and no
    space need follow its colon. In JSON each line end is the escape ``\\n``.
    No body line and no END line stay, with the END line and after a cap
    cut. The text after the END line stays. A fail before the fix: the body
    stayed."""
    import json

    block = f"{begin}\n{header}\n\n{_JSON_BODY}{end}"
    text = json.dumps({"k": block, "n": 1}) if as_json else f"a\n{block}\nafter the key"
    out = _scrubbed(text)
    for line in [*_JSON_BODY.splitlines(), end]:
        assert line[:12] not in out, out
    assert out.endswith('"n": 1}' if as_json else "\nafter the key"), out
    cut_block = f"{begin}\n{header}\n\n{_JSON_BODY}{_JSON_BODY[:15]}"
    cut = json.dumps({"k": cut_block})[:-2] if as_json else f"a\n{cut_block}"
    out = _scrubbed(cut)
    for line in _JSON_BODY.splitlines():
        assert line[:12] not in out, out


@pytest.mark.parametrize(
    ("text", "tail"),
    [
        ("password=sk-abcdef!tail9", "tail9"),
        ("password=ghp_" + "a1B2c3D4e5F6g7H8i9J0" + "!tail9", "tail9"),
        ("password=<secret>realpass", "realpass"),
        ("password=<redacted>hunter2", "hunter2"),
        ("password: <secret removed>x9", "x9"),
        ("password='<redacted> abc9'", "abc9"),
        ("password=(secret)tail9", "tail9"),
    ],
)
def test_a_marker_with_a_tail_loses_the_tail(text: str, tail: str) -> None:
    """Task 5381 round 4. A marker keeps a value only when the marker is the
    whole value. A key row that ran first can leave a marker with the rest
    of the value after it. The tail goes too, in the model scrub and in the
    Agent Registry scrub. A second pass changes nothing. A fail before the
    fix: the tail stayed."""
    from acb_skills import agent_registry_tools as ar

    model = _scrubbed(text)
    assert tail not in model and model.endswith("(secret)"), model
    assert _scrubbed(model) == model
    registry = ar._scrub(text)
    assert tail not in registry and registry.endswith("<secret removed>"), registry
    assert ar._scrub(registry) == registry


@pytest.mark.parametrize(
    ("text", "flagged"),
    [
        ("password=<secret>realpass", True),
        ("password=<redacted>hunter2", True),
        ("token=<secret removed>x9abc", True),
        ("password=<secret>", False),
        ("password=<redacted>", False),
        ("token=<secret removed>", False),
    ],
)
def test_detection_skips_only_a_whole_marker(text: str, flagged: bool) -> None:
    """Task 5381 round 4. ``looks_like_secret`` skips a value only when it is
    a whole marker. A marker with text after it is a secret, as on main.
    A fail before the fix: the values with a tail were False."""
    assert looks_like_secret(text) is flagged


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ('password=sk-abcdef"tail9', "password=(secret)"),
        ('{"password":"sk-abcdef\\"tail9"}', '{"password":(secret)}'),
    ],
)
def test_a_quote_after_a_marker_ends_the_value_only_when_it_closes_it(
    text: str, want: str
) -> None:
    """Task 5381 round 5. A marker is whole before a quote only when that
    quote closes a value that opened with the same quote. A fail before the
    fix: ``"tail9`` stayed beside the marker. A second pass of the JSON
    form takes the ``}`` after the bare marker. The spec names that limit."""
    assert _scrubbed(text) == want
    assert _scrubbed(_scrubbed(text)).startswith(want.rstrip("}"))


@pytest.mark.parametrize(
    "text",
    ['token = "sk-abcdef!tail9"', 'export API_KEY="sk-abcdef!tail9"',
     'secret: "ghp_' + "a1B2c3D4e5F6g7H8i9J0" + '!tail9"'],
)
def test_the_named_row_takes_a_quoted_value_as_one_unit(text: str) -> None:
    """Task 5381 round 5. The guard of the "named secret" row reads past an
    opening quote. A quoted value goes as one unit, and a quoted whole
    marker stays. A fail before the fix: ``<secret removed> removed>``."""
    from acb_skills import agent_registry_tools as ar

    assert looks_like_secret(text)
    out = ar._scrub(text)
    assert "tail9" not in out and "removed> removed>" not in out, out
    assert out.endswith("<secret removed>"), out
    line = ar._scrub_line(text)
    assert "tail9" not in line and "removed> removed>" not in line, line


def test_a_quoted_whole_marker_stays_in_the_named_row() -> None:
    """Task 5381 round 5. A fail before the fix: the marker became
    ``<secret removed> removed>"``."""
    from acb_skills import agent_registry_tools as ar

    text = 'api_key="<secret removed>" next'
    assert not looks_like_secret(text)
    assert ar._scrub(text) == text


def test_the_fast_scan_finds_what_the_patterns_find() -> None:
    """STU-CAP-1. ``holds_code_key_shape`` tries a pattern only where one of its starts stands.
    It must give the answer of a full search. Mutation: drop one start -> red."""
    tail = "A1B2C3D4E5F6G7H8J9K0L1M2N3P4Q5R6S7T8U9V0"
    heads = ["sk-", *(f"{a}k_{b}_" for a in "spr" for b in ("live", "test")), "AKIA", "ASIA", "AIza",
             *(f"gh{c}_" for c in "pousr"), "github_pat_", *(f"xox{c}-" for c in "abprs"),
             "cc_live_", "cc_depl_", *(f"{v}{s}" for v in ("gsk", "xai", "pplx", "csk") for s in "-_")]
    keys = [h + tail[:16 if h in ("AKIA", "ASIA") else 35] for h in heads]
    keys += ["eyJ" + tail + "." + tail + "." + tail, "-----BEGIN " + "RSA PRIVATE KEY-----"]
    for key in keys:
        assert any(rx.search(key) for rx in CODE_KEY_SHAPES), key[:8]
        assert holds_code_key_shape(f"const k = '{key}'"), key[:8]
    rng = random.Random(7349)
    parts = [*heads, *keys, "eyJ", ".", "-", "_", " ", "a", "Z9", "-----BEGIN ", "PRIVATE KEY-----", "\n", "x" * 9]
    seen = set()
    for _ in range(20_000):
        text = "".join(rng.choices(parts, k=rng.randint(1, 5)))
        want = any(rx.search(text) for rx in CODE_KEY_SHAPES)
        assert holds_code_key_shape(text) is want, text
        seen.add(want)
    assert seen == {True, False}


def test_the_code_scan_of_5_mib_is_quick() -> None:
    """STU-CAP-1. 11 full searches took 4 seconds for 5 MiB, and no other request ran meanwhile."""
    text = "export const total = rows.map((row) => row.amount * 2);\n" * (5 * 1024 * 1024 // 57)
    before = time.thread_time()
    assert not holds_code_key_shape(text)
    assert time.thread_time() - before < 1.5
