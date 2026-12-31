"""The shapes of a credential in a string, in one shared list (STU-A2 fix round).

This file is the ONE list of credential patterns (task 1272). The older copies
(``tool_refusals.py``, the gateway app conformance scan, the workflow graph
check, the upstream error scrub, the MCP card mask, the git clone check) import
from here. ``tests/unit/test_secret_shapes_one_list.py`` fails when a new list
appears elsewhere.

Three views of the one list:

* ``SECRET_SHAPES`` finds a whole credential in a string (strict lengths).
* ``KEY_SHAPES`` is the subset of vendor key shapes, with no bearer, no
  ``password=`` pair and no PEM block.
* ``REDACTION_SHAPES`` scrubs text where a vendor echoes part of a key back, so
  its minimum lengths are shorter. Use it to remove, never to decide.

**Every pattern runs in linear time.** Each repeat has an upper bound. The
long segments use possessive quantifiers, so the engine never backtracks into
them. A hostile string of 20,000 characters costs a bounded number of steps.
"""

from __future__ import annotations

import re

#: ``(label, pattern)``. The label is for a human log line. The scan needs the pattern only.
#: The vendor key shapes. ``KEY_SHAPES`` is this tuple, with the labels dropped.
_KEY_ROWS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("OpenAI or Anthropic key", re.compile(r"\bsk-[A-Za-z0-9_-]{16,512}+")),
    ("Stripe key", re.compile(r"\b[spr]k_(?:live|test)_[A-Za-z0-9]{8,256}+")),
    ("AWS access key id", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}")),
    ("GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,512}+")),
    ("GitHub fine-grained token", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,512}+")),
    ("Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{6,512}+")),
    ("Metorite console key", re.compile(r"\bcc_(?:live|depl)_[A-Za-z0-9_-]{6,512}+")),
    (
        "Other AI vendor key",
        re.compile(r"\b(?:gsk|xai|pplx|csk)[-_][A-Za-z0-9_-]{16,512}+"),
    ),
)
_JWT = re.compile(r"\beyJ[A-Za-z0-9_-]{5,256}+\.[A-Za-z0-9_-]{8,2048}+\.[A-Za-z0-9_-]{8,1024}+")
_PEM = re.compile(r"-----BEGIN [A-Z ]{0,40}PRIVATE KEY-----")
#: The exact scrub markers that start with ``<``: the words of a consumer of
#: this list (``tool_refusals``, ``agent_registry_tools``, ``orch_watch``).
#: A value that IS one of them is not a secret. Any other value that starts
#: with ``<`` can be one (task 5381).
_MARKER = r"<(?:(?:secret|link|address|path) removed|redacted|secret)>"
#: Each scrub marker of a consumer: the ``<`` markers, ``(secret)``
#: (``sandbox_broker``), ``[redacted]`` (``_maf_mcp``, ``v1_compat``) and
#: ``{secret}`` (``chat_cant_sweep``).
_ANY_MARKER = r"(?:" + _MARKER + r"|\(secret\)|\[redacted\]|\{secret\})"
#: The end of an unquoted value: the end of the text, white space, ``&``,
#: ``,`` or ``;``. A bare marker is the WHOLE value only when this follows
#: it. A key row can run first and leave a marker with the rest of the value
#: after it (``password=(secret)!tail9``). So a marker that a value only
#: starts with protects nothing, and the tail must go (task 5381 round 4).
#: A quote is not an end here (round 5). A bare value opened no quote, so a
#: quote after its marker closes nothing, as in ``(secret)"tail9``. A
#: quoted marker is whole only before the same quote that opened it, with
#: the same count of backslashes. Each caller checks that with a
#: backreference. This is the smaller change: one class, and no new rule
#: for a bare value.
_VALUE_END = r"(?![^\s&,;])"

SECRET_SHAPES: tuple[tuple[str, re.Pattern[str]], ...] = (
    *_KEY_ROWS,
    ("JSON web token", _JWT),
    ("private key block", _PEM),
    ("bearer value", re.compile(r"(?i)\bbearer[ \t]{1,8}[A-Za-z0-9._~+/-]{16,512}+")),
    (
        # A value that is a whole "<" marker is not a secret (task 5381). The
        # marker may stand in quotes, and then the same quote must close it.
        # A marker with text after it is a secret, so the first form takes
        # the marker and its tail as one unit, with an opening quote too.
        "named secret with a value",
        re.compile(
            r"(?i)\b(?:password|passwd|secret|token|api[_-]?key)[ \t]{0,8}[:=][ \t]{0,8}"
            + rf"(?!(?P<wq>[\"']?){_MARKER}(?P=wq){_VALUE_END})"
            + rf"(?:[\"']?{_MARKER}\S{{0,512}}+|(?![\"']?{_MARKER})\S{{6,512}}+)"
        ),
    ),
)

#: The vendor key patterns alone. Use them to flag a key in code or config.
KEY_SHAPES: tuple[re.Pattern[str], ...] = tuple(rx for _, rx in _KEY_ROWS)
#: The PEM private key header.
PRIVATE_KEY_SHAPE: re.Pattern[str] = _PEM
#: The JWT shape.
JWT_SHAPE: re.Pattern[str] = _JWT
#: The key shapes of a code file (G8a): the vendor keys, a JWT and a PEM
#: private key block. The bearer rule and the ``password=`` rule are left
#: out, because ordinary TypeScript such as ``{ token: string }`` matches
#: them. The draft store (``packages_store.holds_key_shape``) and the release
#: ingest (``acb_common.app_release``, PUB-2a G9) read this one tuple.
CODE_KEY_SHAPES: tuple[re.Pattern[str], ...] = (*KEY_SHAPES, JWT_SHAPE, PRIVATE_KEY_SHAPE)


#: STU-CAP-1. The texts that a match of each pattern of :data:`CODE_KEY_SHAPES`
#: can start with, in the same order. Fence:
#: ``test_secret_shapes_one_list.py::test_the_fast_scan_finds_what_the_patterns_find``.
_CODE_KEY_STARTS: tuple[tuple[str, ...], ...] = (
    ("sk-",),
    ("sk_live_", "sk_test_", "pk_live_", "pk_test_", "rk_live_", "rk_test_"),
    ("AKIA", "ASIA"),
    ("AIza",),
    ("ghp_", "gho_", "ghu_", "ghs_", "ghr_"),
    ("github_pat_",),
    ("xoxa-", "xoxb-", "xoxp-", "xoxr-", "xoxs-"),
    ("cc_live_", "cc_depl_"),
    ("gsk-", "gsk_", "xai-", "xai_", "pplx-", "pplx_", "csk-", "csk_"),
    ("eyJ",),
    ("-----BEGIN ",),
)


def holds_code_key_shape(text: str) -> bool:
    """True when *text* holds a shape of :data:`CODE_KEY_SHAPES`.

    A search of 11 patterns reads the text 11 times, one character at a time.
    That took 4 seconds for the 5 MiB of a Studio app (STU-CAP-1), and it holds
    the interpreter. So the scan finds each start with ``str.find``, and it
    tries the pattern only there."""
    for rx, starts in zip(CODE_KEY_SHAPES, _CODE_KEY_STARTS, strict=True):
        for start in starts:
            at = text.find(start)
            while at >= 0:
                if rx.match(text, at):
                    return True
                at = text.find(start, at + 1)
    return False


_NOT_WORD = r"(?<![A-Za-z0-9_])"

#: The label of a PEM private key line: "PRIVATE KEY", or up to four words
#: before it, as in ``RSA``, ``EC``, ``OPENSSH``, ``ENCRYPTED``, ``DSA`` or
#: ``PGP``. The PGP form ends with ``BLOCK``.
_PEM_LABEL = r"(?:(?!PRIVATE )[A-Z0-9]{1,20}+ ){0,4}+PRIVATE KEY(?: BLOCK)?-----"
#: Up to 8 armor header lines after a BEGIN line, as ``Comment: Alice
#: <a@x.com>`` or ``Proc-Type: 4,ENCRYPTED``. A header line can hold any
#: character, so a character outside the body class does not stop the block
#: in a header. The name holds letters, digits, ``_`` and ``-``, and zero or
#: one space follows the colon. A line ends with a new line, or with the
#: JSON escape ``\n`` or ``\r\n``. So the header text stops at a backslash
#: before ``r`` or ``n``.
_EOL = r"(?:\r?\n|(?:\\r)?\\n)"
_ARMOR = (
    r"(?:" + _EOL + r"(?:[A-Za-z0-9_-]{1,40}+: ?(?:[^\r\n\\]|\\(?![rn])){0,512}+"
    + _EOL + r"){0,8}+)?+"
)
#: A whole PEM private key block, for the scrub (task 5381). The match is the
#: BEGIN line, the armor headers, the body, and the END line when it is
#: there. The body is
#: base64, white space, ``\`` (a JSON ``\n``), and the characters of the
#: ``Proc-Type``, ``DEK-Info`` and PGP ``Version`` lines. A dash is body only
#: when no four dashes follow it, so the body stops at the END line, and the
#: match never takes text after the END line. A block with no END line (a cap
#: cut) runs to the first character that is not body, or to the end of the
#: text. The body has a bound of 16384 characters. An 8192-bit RSA key is
#: near 6400.
_PEM_BLOCK = re.compile(
    r"-----BEGIN " + _PEM_LABEL + _ARMOR
    + r"(?:[A-Za-z0-9+/=\s\\:,.]|-(?!----)){0,16384}+"
    + r"(?:-----END " + _PEM_LABEL + r")?"
)
#: The SSH2 private key block of ssh.com (``---- BEGIN SSH2 ENCRYPTED PRIVATE
#: KEY ----``). Its lines have four dashes and a space on each side. Its
#: ``Comment:`` header can hold a quote, so a quote is body too. A dash is
#: body only when no three dashes follow it. The rest is as for the PEM block.
_SSH2_LABEL = r"SSH2 (?:ENCRYPTED )?PRIVATE KEY ----"
_SSH2_BLOCK = re.compile(
    r"---- BEGIN " + _SSH2_LABEL + _ARMOR
    + r"(?:[A-Za-z0-9+/=\s\\:,.\"]|-(?!---)){0,16384}+"
    + r"(?:---- END " + _SSH2_LABEL + r")?"
)
#: The value of a ``password`` or ``passwd`` pair, when it is a literal value
#: (task 5381). The match is the value alone, so the key stays readable:
#: ``DB_PASSWORD=hunter2`` becomes ``DB_PASSWORD=(secret)``. The rule:
#:
#: * The key ends with the word ``password`` or ``passwd``, in any case. Any
#:   text may stand before it, so ``PGPASSWORD``, ``adminPassword`` and
#:   ``mypassword`` count. The separator must follow the key, so
#:   ``password_hash`` and ``passwords`` do not count. A quote or an escaped
#:   quote may stand between, as in JSON ``"password": "x"``. One space or
#:   one tab at most may stand before the separator.
#: * The separator is ``=``, ``=>`` or ``:``. It stays out of the match.
#: * After ``=`` or ``=>``, each value counts, except code: a name or a
#:   dotted name followed by ``(`` or ``[`` (``os.environ[...]``, ``getpass()``).
#: * After ``:``, a quoted value counts. An unquoted value counts only when
#:   it holds a digit or a symbol. So ``password: required`` and
#:   ``Enter your password:`` stay. A word of letters alone stays, as in
#:   YAML ``password: letmein``. That is a known gap of the rule.
#: * A value that is a whole scrub marker of :data:`_ANY_MARKER` stays, so a
#:   second pass changes nothing. A marker with text after it goes whole,
#:   with its tail. A value that starts with ``$``, ``%``, ``*``, ``=``,
#:   ``>`` or ``|`` stays. That keeps a placeholder (``${DB_PASS}``), a mask
#:   (``****``) and ``==``. An unquoted value that starts with ``(``, ``[``
#:   or ``{`` and is not a marker stays too, as in ``password: (required)``.
#:   Any other value that starts with ``<`` goes. A YAML block
#:   (``password: >-`` or ``|``) stays, and its lines stay too. That is a
#:   known gap of the rule.
#: * A quoted value runs to its closing quote, or to the end of the line. It
#:   skips an escaped quote. A triple quote runs to its triple quote. A value
#:   that was encoded more than once (``\"x\"``, ``\\\"x\\\"``, up to 32
#:   backslashes) runs to a quote with the same count of backslashes. An
#:   unquoted value does not start with a quote. It stops at white space,
#:   ``&``, ``,`` or ``;``.
#:
#: Python's ``re`` takes only a fixed-width lookbehind, so each form of the
#: key is its own lookbehind. One space after the separator stays out of the
#: match. More spaces go with the value.
def _password_after(*seps: str) -> str:
    heads = [key + quote + space + sep for key in ("password", "passwd")
             for quote in ("", '"', "'", '\\"', "\\'", '\\\\\\"')
             for space in ("", " ", "\t")
             for sep in seps]  # fmt: skip
    bare = "|".join(rf"(?<={re.escape(h)})" for h in heads)
    spaced = "|".join(rf"(?<={re.escape(h)} )" for h in heads)
    return rf"(?:{spaced}|(?:{bare})(?! [^ \t]))[ \t]{{0,8}}+"


#: A value that stays: a whole marker (bare, or in quotes), a placeholder, a
#: mask, ``==``, a YAML block, or bare text in brackets that is no marker.
#: A quoted marker is whole only when the same quote, with the same count
#: of backslashes, closes it. The pattern uses this twice, so each use
#: takes its own group name.
_QUOTE = r"(?:\\{0,32}+[\"'])"


def _kept_start(tag: str) -> str:
    return (
        r"(?!" + _QUOTE + r"?[$%*=>|]"
        + rf"|(?P<kq{tag}>\\{{0,32}}+[\"'])" + _ANY_MARKER + rf"(?P=kq{tag})"
        + r"|" + _ANY_MARKER + _VALUE_END
        + r"|(?!" + _ANY_MARKER + r")[(\[{])"
    )



#: A value. In order: a triple quote, a quote after 1 to 32 backslashes (a
#: value that was encoded more than once), a quote, a marker with a tail, and
#: an unquoted value. The second form ends at a quote with the same count of
#: backslashes as its start. A longer run of backslashes is an inner escaped
#: quote, so the value goes on. A marker with a tail goes whole, though
#: ``<secret removed>`` holds a space. An unquoted value can hold a quote
#: after its first character, so a quote in it does not leave the rest of it.
_PASSWORD_TEXT = (
    r'(?:"""(?:[^"\\]|\\[\s\S]|"(?!"")){1,1024}+(?:""")?'
    r"|'''(?:[^'\\]|\\[\s\S]|'(?!'')){1,1024}+(?:''')?"
    r"|(?P<esc>\\{1,32}+)(?P<q>[\"'])"
    r"(?:(?!(?P=esc)(?P=q))(?:\\{1,64}+(?P=q)?|(?!(?P=q))[^\\\r\n])){1,512}+"
    r"(?:(?P=esc)(?P=q))?"
    r"|\"(?:[^\"\\\r\n]|\\.){1,512}+\"?"
    r"|'(?:[^'\\\r\n]|\\.){1,512}+'?"
    r"|" + _ANY_MARKER + r"[^\s&,;]{0,512}+"
    r"|[^\s\"'&,;][^\s&,;]{0,511}+)"
)
_PASSWORD_VALUE = re.compile(
    r"(?i)(?:(?<=[=:>])|(?<=[=:>] ))(?:"
    + _password_after("=", "=>") + _kept_start("e") + r"(?![\w.]{1,200}+[(\[])"
    + "|" + _password_after(":") + _kept_start("c")
    + r"(?=\\{0,32}+[\"']|[A-Za-z.,;:!?]{0,512}+[^\sA-Za-z.,;:!?]))"
    + _PASSWORD_TEXT
)

#: Shapes for scrubbing text that echoes part of a key. The minimum lengths are
#: short on purpose, so ``sk-abc123`` goes too. Every repeat is bounded and
#: possessive, so the scan is linear. The PEM block comes before each key shape
#: that can match inside base64 (``AKIA``, ``AIza``). Such a match would split
#: the body, and part of it would stay. The ``sk-`` row needs a ``-`` or a
#: ``_``, which base64 does not hold, so it keeps its first place.
REDACTION_SHAPES: tuple[re.Pattern[str], ...] = (
    # sk-, pk-, rk- and sk_<anything>_x: the old tool_refusals coverage.
    re.compile(_NOT_WORD + r"[spr]k[-_][A-Za-z0-9_-]{6,512}+"),
    _PEM_BLOCK,
    _SSH2_BLOCK,
    # Other vendor prefixes read like plain words ("gsk_summary"), so they need a key-length tail.
    re.compile(_NOT_WORD + r"(?:gsk|xai|pplx|csk)[-_][A-Za-z0-9_-]{16,512}+"),
    re.compile(_NOT_WORD + r"gh[pousr]_[A-Za-z0-9]{20,512}+"),
    re.compile(_NOT_WORD + r"github_pat_[A-Za-z0-9_]{20,512}+"),
    re.compile(_NOT_WORD + r"xox[abprs]-[A-Za-z0-9-]{6,512}+"),
    re.compile(_NOT_WORD + r"cc_(?:live|depl)_[A-Za-z0-9_-]{6,512}+"),
    # A sandbox capability: "msbx_" and URL-safe characters
    # (``acb_auth.sandbox_capabilities.TOKEN_PREFIX``, task 4890).
    re.compile(_NOT_WORD + r"msbx_[A-Za-z0-9_-]{6,512}+"),
    re.compile(_NOT_WORD + r"(?:AKIA|ASIA)[0-9A-Z]{16}(?![0-9A-Z])"),
    re.compile(_NOT_WORD + r"AIza[0-9A-Za-z_-]{6,512}+"),
    re.compile(
        r"(?<![A-Za-z0-9_-])eyJ[\w-]{1,256}+\.[\w-]{1,2048}+\.[\w-]{1,1024}+"
    ),
    # A Zoho OAuth token: "1000." and two parts of 32 hex characters (task 3896).
    re.compile(_NOT_WORD + r"1000\.[0-9a-fA-F]{32}\.[0-9a-fA-F]{32}(?![0-9A-Za-z])"),
    _PASSWORD_VALUE,
)
#: A bearer value of any length, for scrubbing (the strict shape needs 16 characters).
REDACTION_BEARER: re.Pattern[str] = re.compile(r"(?i)\bbearer[ \t\r\n]{1,8}+\S{1,512}+")

#: A key whose name holds one of these words carries a secret value.
SECRET_KEY_WORDS: tuple[str, ...] = (
    "api_key", "apikey", "token", "secret", "password", "passwd", "credential", "private_key",
)  # fmt: skip


def looks_like_secret(text: str) -> bool:
    """True when ``text`` has the shape of a credential."""
    return any(rx.search(text) for _, rx in SECRET_SHAPES)


def is_secret_key(name: object) -> bool:
    """True when the key ``name`` says its value is a secret. ``api-key`` and ``apiKey`` count."""
    lowered = str(name).lower().replace("-", "_")
    return any(w in lowered for w in SECRET_KEY_WORDS)


#: The names of a field that holds a secret (WS-STU I1a). A field key matches
#: when one of these names is a run of whole segments of it, as in
#: ``zoho_api_key``. It is narrower than :data:`SECRET_KEY_WORDS` on purpose:
#: a field such as ``token_number``, ``secretary`` or ``credential_expiry``
#: holds member data.
SECRET_FIELD_NAMES: tuple[str, ...] = (
    "api_key", "apikey", "password", "passwd", "client_secret", "access_token",
    "refresh_token", "private_key", "secret_key", "auth_token", "bearer_token",
    "api_secret", "app_secret", "webhook_secret", "signing_secret", "consumer_secret",
    "access_key", "api_token",
)  # fmt: skip

_CAMEL_STEP = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


def is_secret_field_key(name: object) -> bool:
    """True when the field key ``name`` names a secret (WS-STU I1a).

    The key splits into segments at ``_``, ``-`` and a camel-case step. It
    matches when a name of :data:`SECRET_FIELD_NAMES` is a run of whole
    segments. So ``db_password`` and ``apiKey`` match, and ``token_number``
    does not. :func:`is_secret_key` keeps its wider rule for its own callers."""
    text = _CAMEL_STEP.sub("_", str(name)).lower().replace("-", "_")
    joined = "_" + "_".join(s for s in text.split("_") if s) + "_"
    return any(f"_{n}_" in joined for n in SECRET_FIELD_NAMES)
