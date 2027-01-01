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

:func:`mask_secrets` is the strict scrub of a text that an agent wrote. It adds
the pairs with a secret name, a secret that a line break cuts, and a token of
Metorite with no prefix (task 7391).

**Every pattern runs in linear time.** Each repeat has an upper bound. The
long segments use possessive quantifiers, so the engine never backtracks into
them. A hostile string of 20,000 characters costs a bounded number of steps.
"""

from __future__ import annotations

import re
from itertools import pairwise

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
    # The other tokens that Metorite makes and that have a prefix (task 7391): the
    # token of a machine or a seat (``mbt_``), the one-time code of a machine
    # (``mec_``, task 7469), a connector (``mlc_``), a download
    # link (``mdl_``) and an upload link (``mul_``). Each is random, so it has a
    # capital letter. Code such as ``mul_accumulate_and_saturate`` stays.
    re.compile(_NOT_WORD + r"m(?:bt|ec|lc|dl|ul)_(?=[a-z0-9_-]{0,512}+[A-Z])[A-Za-z0-9_-]{16,512}+"),
    re.compile(_NOT_WORD + r"(?:AKIA|ASIA)[0-9A-Z]{16}(?![0-9A-Z])"),
    re.compile(_NOT_WORD + r"AIza[0-9A-Za-z_-]{6,512}+"),
    re.compile(
        r"(?<![A-Za-z0-9_-])eyJ[\w-]{1,256}+\.[\w-]{1,2048}+\.[\w-]{1,1024}+"
    ),
    # A Zoho OAuth token: "1000." and two parts of 32 hex characters (task 3896).
    re.compile(_NOT_WORD + r"1000\.[0-9a-fA-F]{32}\.[0-9a-fA-F]{32}(?![0-9A-Za-z])"),
    # Task 7391: GitLab, npm, Hugging Face, a Stripe webhook, Supabase, a Google
    # OAuth client secret and a Google access token. They are in the scrub view
    # only. The views that refuse a save or a clone do not change. Each tail has a
    # key length, so ``npm_config_cache`` and ``hf_hub_download`` stay. A tail of
    # small letters alone is a word. A digit is no test for the first two: a real
    # Hugging Face token has letters only, and 1 of 550 npm tokens has no digit.
    # A Supabase tail is 40 hex characters, so it always has one.
    re.compile(_NOT_WORD + r"glpat-[A-Za-z0-9_-]{10,512}+(?:\.[A-Za-z0-9_-]{1,64}+){0,4}+"),
    re.compile(_NOT_WORD + r"(?:npm|hf)_(?=[a-z]{0,512}+[A-Z0-9])[A-Za-z0-9]{20,512}+"),
    re.compile(_NOT_WORD + r"whsec_[A-Za-z0-9+/=_-]{16,512}+"),
    re.compile(_NOT_WORD + r"sbp_(?:[a-z0-9]{1,8}_)?(?=[A-Za-z]{0,512}+[0-9])[A-Za-z0-9]{20,512}+"),
    re.compile(_NOT_WORD + r"GOCSPX-[A-Za-z0-9_-]{10,512}+"),
    re.compile(_NOT_WORD + r"ya29\.(?:[A-Za-z0-9_-]{1,8}\.){0,3}[A-Za-z0-9_-]{16,2048}+"),
    _PASSWORD_VALUE,
)
#: A bearer value of any length, for scrubbing (the strict shape needs 16 characters).
REDACTION_BEARER: re.Pattern[str] = re.compile(r"(?i)\bbearer[ \t\r\n]{1,8}+\S{1,512}+")

# ── The strict scrub of a text that an agent wrote (task 7391) ─────────────
#
# ``tool_refusals.scrub_text(..., strict=True)`` uses it for the work log of an
# agent session. It adds three rules to :data:`REDACTION_SHAPES`: a pair whose
# NAME is a secret name, a secret that a line break cuts, and
# :data:`_BARE_TOKEN`. The named row of
# :data:`SECRET_SHAPES` cannot do the first one: ``\b`` finds no start in
# ``client_secret`` or ``aws_secret_access_key``, and it takes ``token: soon``.

#: The name and the separator of a pair. The value is read only when the name is
#: a secret name, so a value that holds a pair is read too (``?a=1&token=x``).
_PAIR_HEAD = re.compile(
    r"(?<![A-Za-z0-9_])(?P<key>[A-Za-z_][A-Za-z0-9_.-]{0,127}+)(?:\\{0,8}+[\"'])?+"
    r"[ \t]{0,8}+(?P<sep>=>|[:=])[ \t]{0,8}+"
)
_PAIR_VALUE = re.compile(
    r"(?:(?i:basic|bearer|token)[ \t]{1,8}+(?=\S))?+"
    r"(?:(?P<quote>\"(?:[^\"\\\r\n]|\\.){0,1024}+\"?|'(?:[^'\\\r\n]|\\.){0,1024}+'?)"
    r"|(?P<bare>[^\s\"']\S{0,2047}+))"
)
_PAIR_MARKER = re.compile(_ANY_MARKER + _VALUE_END)
#: The last word of a secret name, also when it is glued (``accesstoken``).
_PAIR_WORDS = ("token", "secret", "password", "passwd", "passphrase", "apikey", "credential",
               "authorization", "pwd")
#: What stands before ``_key`` in a secret name. ``primary_key``, ``cache_key``
#: and ``public_key`` are no secrets, so a bare ``key`` is not in the rule.
_KEY_KINDS = frozenset((
    "encryption", "encrypt", "signing", "sign", "master", "cipher", "crypto", "hmac", "jwt", "auth",
    "service", "role", "session", "ssh", "deploy", "license", "account", "storage", "app"))
#: The end of a name that says where the secret is used (``TOKEN_PROD``). It
#: goes before the name is judged. ``token_count`` and ``token_type`` stay.
_PLACE = re.compile(
    r"(?:_(?:prod|production|dev|development|stage|staging|test|testing|live|qa|uat|sandbox|local"
    r"|old|new|current|previous|next|main|backup|primary|secondary|eu|us|v?\d{1,4})){1,3}$")
#: A value that is no secret: a name of a variable, a mask, or a call in code.
_NO_VALUE = re.compile(
    r"\$\{[A-Za-z_]\w{0,99}\}|\$[A-Z_][A-Z0-9_]{0,99}|\$env:\w{1,99}|\$\{\{.*|%\w{1,99}%|[*•.…]*|=.*"
    r"|[A-Za-z_][\w.]{0,99}[(\[].*[)\]]")
#: A count: ``41``, ``12,000``, ``1.2M`` or ``80%``.
_COUNT = re.compile(r"\d{1,5}[kKmM%]?|\d{1,3}(?:[,.]\d{1,3}){1,3}[kKmM%]?")
#: An ordinary value after a colon: a word, or words with a dash.
_PLAIN_VALUE = re.compile(r"[A-Za-z]{1,19}(?:[-/'][A-Za-z]{1,19}){0,5}")
#: A word of code that can stand after ``=`` before a call.
_CODE_WORDS = frozenset(("none", "null", "true", "false", "undefined", "await", "new"))
#: The value of a design token (``color-primary-500``). Only the words "design
#: token" before it open this rule.
_DESIGN_VALUE = re.compile(r"[a-z]{2,19}(?:-(?:[a-z]{2,19}|\d{1,4})){1,5}")
#: A token that Metorite makes with no prefix: the access, refresh and code tokens
#: of an MCP connection, a device code and an approve ticket. Each is
#: ``token_urlsafe(32)``, so it has exactly 43 characters. A random one has five
#: capital letters and a digit but for 1 of 1,000. A git id has 40 characters,
#: and a name of a branch or a test has fewer capital letters.
_BARE_TOKEN = re.compile(
    r"(?<![A-Za-z0-9_-])(?=(?:[a-z0-9_-]{0,43}+[A-Z]){5})(?=[A-Z0-9_-]{0,43}+[a-z])"
    r"(?=[A-Za-z_-]{0,43}+[0-9])[A-Za-z0-9_-]{43}(?![A-Za-z0-9_-])")
#: The least joined value over a line break, when its first line is ordinary.
_JOINED_MIN = 12
#: The most lines that one broken secret may take.
_JOINED_LINES = 8
_LINE = re.compile(r"[^\s](?:[^\r\n]*[^\s])?")
_RUN = re.compile(r"\S+")


def _is_pair_name(name: str) -> bool:
    full = _CAMEL_STEP.sub("_", name).lower().replace("-", "_").replace(".", "_").strip("_")
    full = _PLACE.sub("", full)
    if full.removesuffix("s").endswith(_PAIR_WORDS) or is_secret_field_key(name.replace(".", "_")):
        return True
    front, _, last = full.rpartition("_")
    return bool(front) and (
        last == "pass" or (last == "key" and front.rpartition("_")[2] in _KEY_KINDS))


def _is_plain(value: str, quoted: bool, sep: str, name: str, design: bool) -> bool:
    """True when the value of the secret name *name* is ordinary text. *design*
    says that the word "design" stands before the name."""
    if quoted:
        value = value[1:-1] if len(value) > 1 and value[-1] == value[0] else value[1:]
    core = value.strip("`\"'.,;:!?)]}")
    bare = value.rstrip(".,;")
    if not core or _NO_VALUE.fullmatch(bare) or (
            bare[0] == "$" and bare[1:].isalpha() and _is_pair_name(bare[1:])):
        return True
    if quoted:
        return False
    # ``tokens`` counts, so a long number after it is no code of a login.
    if _COUNT.fullmatch(core) or (name.lower().endswith("tokens") and core.isdigit()):
        return True
    if sep == ":":
        return bool(_PLAIN_VALUE.fullmatch(core) or (design and _DESIGN_VALUE.fullmatch(core)))
    return core.lower() in _CODE_WORDS


def _pairs(text: str, cut: int = 0) -> list[tuple[int, int]]:
    """The spans of the values of secret names in *text*. With *cut*, the place
    of a line break that was taken out, only a pair that goes over it."""
    found, at = [], 0
    while (head := _PAIR_HEAD.search(text, at)) is not None:
        at = head.end()
        if cut and head.start() >= cut:
            break
        if not _is_pair_name(head["key"]):
            continue
        value = _PAIR_VALUE.match(text, at)
        if value is None or _PAIR_MARKER.match(text, at):
            continue
        quoted, sep = value["quote"] is not None, head["sep"]
        start = value.start("quote" if quoted else "bare")
        design = "design" in text[max(0, head.start() - 8):head.end()].lower()
        if _is_plain(text[start:value.end()], quoted, sep, head["key"], design):
            continue
        if cut:
            first = text[start:cut]
            if value.end() <= cut or (first and _is_plain(first, quoted, sep, head["key"], design)
                                      and value.end() - start < _JOINED_MIN):
                continue
        found.append((value.start(), value.end()))
        at = value.end()
    return found


#: Each scrub shape but the PEM and SSH2 blocks, which read over lines already.
#: Glued lines have no end of a word at a break. So a shape of a fixed length loses
#: its test of the next character here, or the first word of the line after the key
#: would keep the key.
_BREAK_SHAPES = (
    *(re.compile(re.sub(r"\(\?!\[0-9A-Z(?:a-z)?\]\)$", "", rx.pattern))
      for rx in REDACTION_SHAPES if rx not in (_PEM_BLOCK, _SSH2_BLOCK, _PASSWORD_VALUE)),
    _PASSWORD_VALUE,
)
#: The start of a text that a shape of :data:`_BREAK_SHAPES` can match. With no
#: hint in the glued lines, no shape reads them. Fence:
#: ``test_each_shape_over_a_break_has_a_hint``.
_BREAK_HINT = re.compile(
    r"(?i)[spr]k[-_]|(?:gsk|xai|pplx|csk)[-_]|gh[pousr]_|_pat_|xox|cc_|msbx_"
    r"|m(?:bt|ec|lc|dl|ul)_|a[ks]ia|aiza|eyj|1000\.|glpat-|npm_|hf_|whsec_|sbp_|gocspx-|ya29\.|passw")


def _broken(text: str) -> list[tuple[int, int]]:
    """The spans of the secrets that a line break cuts. Each line is read once
    more with the first run of the next lines glued to it. A shape that goes
    over the break is a secret, and so are its parts. An empty line ends it.

    The shapes read the glued lines only when they hold a hint, and the pairs
    only when they hold a separator. So ordinary lines cost one short search."""
    lines = [m.span() for m in _LINE.finditer(text)]
    # The first run of each line, and True when the line before is one break away.
    runs = [_RUN.match(text, a, b).span() for a, b in lines]  # type: ignore[union-attr]
    near = [False, *(text[a[1]:b[0]].replace("\r\n", "\n").replace("\r", "\n").count("\n") == 1
                     for a, b in pairwise(lines))]
    found: list[tuple[int, int]] = []
    for i, (start, end) in enumerate(lines[:-1]):
        parts = [(start, end)]
        for j in range(i + 1, min(i + 1 + _JOINED_LINES, len(lines))):
            if not near[j]:
                break
            parts.append(runs[j])
            if runs[j] != lines[j]:
                break
        if len(parts) == 1:
            continue
        glued, cut = "".join([text[a:b] for a, b in parts]), end - start
        spans = [m.span() for rx in _BREAK_SHAPES for m in rx.finditer(glued)
                 ] if _BREAK_HINT.search(glued) else []
        for a, b in [s for s in spans if s[0] < cut < s[1]] + _pairs(glued, cut):
            done = 0
            for begin, stop in parts:
                if b <= done + stop - begin:
                    # A quoted or named value can start at the break itself.
                    found.append((min(start + a, end), begin + b - done))
                    break
                done += stop - begin
    return found


def mask_secrets(text: str, mask: str = "<secret removed>") -> str:
    """*text* with each secret of the strict scrub replaced by *mask*. Every
    rule reads the text as it came, and the spans join, so one rule never
    leaves the tail of what another one took."""
    spans = [m.span() for rx in (REDACTION_BEARER, *REDACTION_SHAPES, _BARE_TOKEN)
             for m in rx.finditer(text)]
    out, at = [], 0
    for start, end in sorted([*spans, *_pairs(text), *_broken(text)]):
        if start > at or not out:
            out += [text[at:start], mask]
        at = max(at, end)
    return "".join([*out, text[at:]])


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
