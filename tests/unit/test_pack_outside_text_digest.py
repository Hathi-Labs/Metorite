"""Task 4053: an edit to a tool that does not mark the chat fails until a
person classifies it again.

``tool_packs.PACK_OUTSIDE_TEXT`` says, for each tool of a pack whose owner
reads stranger text, if its answer can bring outside text into the chat. An
entry ``True`` marks each call. An entry ``False`` marks no call. A tuple of
argument names marks a call that passes one of them with a value, so a call
with none of them marks nothing. ``test_pack_outside_text.py`` holds each
tool to one entry, but not to what the tool answers. While PR 2518 was open,
three tools started to quote drafts or mail, and no test went red.

This fence pins a digest for each ``(owner, tool)`` whose entry is ``False``
or a tuple. The digest covers the tool and each helper that the walk of
``tests/unit/_source_digest.py`` reaches from it. The idiom is the digest
fence of ``test_tenant_request_binding.py`` (``_branch_zero_digest``): the
source is cut from the module FILE by the AST, it is normalised by
``ast.dump(ast.parse(source))``, and each name and its dump go into one
SHA-256 in sorted order. The pins are keyed by the Python minor version.

The helper rule. A helper is each name that the code loads and that a
top-level ``def``, ``async def``, ``class`` or bare-name assignment of the
SAME module binds: a call, a callback passed by name, a decorator, or a
constant. The walk repeats on each helper, up to ``WALK_DEPTH`` (8) hops. A
walk that still finds a new helper at that depth fails. Today each walk ends
at 5 hops.

What the walk does not follow, and why that is safe here:

* A name that the module imports, at the top or inside a function or a
  ``try`` (``_fenced``, ``request_confirmation``, ``_annotate_risk``). Each is
  a shared seam of another package, with its own fences. It frames text or
  asks a card, and it reads no mail by itself.
* An attribute call (``client.post``, ``_log.info``, ``_CARD_KINDS.get``).
  The object of a module constant is in the digest, because the walk loads
  its name.
* ``getattr``. Each call in the walk today reads a fixed attribute name of an
  exception or a card answer (``detail``, ``choice``, ``subject``,
  ``body``). None chooses a function.

The cross-module pins. Some imported helpers put the text of a stored draft
into the answer of ``send_email``. :data:`CROSS_MODULE_PINS` names each one
by its module FILE and its function. The fence digests each one with the
same walk, inside ITS OWN module, with the same depth rule. An edit fails
with the same words: classify the tool again.

The known limits. The walk covers the helpers of the same module and the
named cross-module pins. It does not cover the other imported seams, such as
``refusals_as_text``, ``ask_tools`` and ``UntrustedFrame``. It does not cover
the gateway routes either. A tool prints the JSON of a route, and the route
can change what that JSON holds. A change there does not fail this fence.

When this fence fails, read the answer of the tool again. Classify it in
``PACK_OUTSIDE_TEXT``. When it stays ``False`` or a tuple, put the new digest
in :data:`DIGESTS` in the same commit. A tool that now marks (``True``) leaves
:data:`DIGESTS`.

Run: ``uv run pytest tests/unit/test_pack_outside_text_digest.py -q``.
"""
from __future__ import annotations

import ast
import shutil
import sys
from collections.abc import Mapping
from pathlib import Path

from acb_skills import egress as eg
from acb_skills import skill_families as sf
from acb_skills import tool_packs as tp

from tests.unit import _source_digest as sd

REPO = Path(__file__).resolve().parents[2]
EA = "email-assistant"

#: The module FILE of each owner of :data:`egress.UNTRUSTED_INPUT_AGENTS`,
#: relative to the repository. The tools of its packs are its top-level
#: functions of the same name.
OWNER_FILES: dict[str, str] = {
    EA: "apps/agents/agent-email-assistant/agents.py",
}

#: SHA-256 of each tool that does not always mark, and of the helpers that
#: build its answer, keyed by the Python minor version and ``(owner, tool)``.
#: Task 4053 (2026-11-27): computed by ``_source_digest.digest`` under CPython
#: 3.12.16 and 3.13.18. Update an entry ONLY in the commit that classifies the
#: tool again.
#: P-2b (task 3918, 2026-11-29) classified ``update_account`` and
#: ``sync_account`` again. The removal and the load answer with counts, the
#: member's own mailbox and the server's words, so each stays ``False``.
#: Task 4406 (2026-11-30) shortened the descriptions of the two tools. No line
#: of code changed, so each answers as before and stays ``False``.
#: AROH-3d (task 4272, 2026-12-01) put the product name of the brand in the
#: fixed words of ``send_email``, ``update_account`` and ``sync_account``, and
#: of ``draft_choice.report``. No value of a stranger reaches the answer in a
#: new way, so each stays as it was classified.
#: Task 5383 (HIST-3b, 2026-12-06) added the extend, Stop and estimate of the
#: mail history to ``update_account``, and one sentence to the answer of the
#: older-mail load of ``sync_account``. The answers hold fixed words, a count,
#: a date and the mailbox label of the member, and the 409 and 422 words of the
#: gateway route (first-party text). So each stays ``False``.
#: Task 5225 (2026-12-05) added ``import_months`` to ``update_account``. The
#: new answers hold fixed words, the count of months and the mailbox name of
#: the member, as the other answers do. So it stays ``False``.
#: CAPS-3 (task 5430, 2026-12-06) raised ``_LOAD_PAGES_MAX`` from 3 to 50, so
#: ``sync_account`` may load up to 50 pages of 100 mails. Its answer still holds
#: fixed words, counts and the member's own mailbox name. So it stays ``False``.
#: Task 5536 (2026-12-07) changed the fixed words of ``_FORMATTED_NOTICE`` and
#: the card form of ``send_email`` (a ``held`` flag). The answer still holds
#: no outside text beyond what ``reply_to_email_id`` names, so the entry stays.
#: Task 6044 (TC-3a, 2026-12-11): in a chat that read a team chat, the fixed
#: refusals of ``sync_account``, ``update_account`` and
#: ``update_assistant_settings`` name a team chat in place of mail. The swap is
#: between fixed phrases, so no outside text reaches the answer, and each stays
#: as it was classified.
#: Task 6029 (2026-12-11) gave ``send_email`` two new answers. A send with no
#: clear end answers fixed words (``_SEND_UNCONFIRMED``). A held send names the
#: people that the mail server refused (``_refused_people_text``). Those are
#: addresses of the send itself, which the member ticked on the card. Neither
#: holds a word of a mail, so the entry stays ``("reply_to_email_id",)``.
#: Task 6226 (2026-12-12) gave ``send_email`` three helpers around its plain
#: card. ``_record_plain_card`` gives a card id and a thread, or None, and only
#: the card takes it. ``_card_shows_mail`` gives a bool. ``_spend_plain_card``
#: gives nothing. None of them puts a word into the answer, so the entry stays
#: ``("reply_to_email_id",)``. Review of 8967bc7b gave the record and the spend
#: a time limit (``_PLAIN_CARD_TIMEOUT_S``). A timeout gives None or nothing,
#: as a fault does, so the entry stays as it was.
#: Task 6919 (2026-12-27) turned Hard resync off in ``sync_account``, and
#: EM-T6h brought it back after a card. It answers fixed words with the name of
#: the member's own mailbox, as the removal does, or the reason of
#: the gateway, which is one of the fixed texts of ``hard_resync``. The card
#: takes the lines of ``hard_resync.confirm_lines``, which hold a date and no
#: word of a mail. So it stays ``False``. Its two routes take the id of the
#: mailbox through ``path_id``, which changes no answer.
#: Task 6941 (2026-12-27): ``_card_shows_mail`` reads the head of the card with
#: ``_send_card_shows``. Both give a bool, so the entry stays as it was.
#: Task 6954 (2026-12-27): ``update_assistant_settings`` and
#: ``apply_settings_to_mailboxes`` name the changed settings in the PUT body.
#: No answer changed, so both stay as they were classified. The review of that
#: task added fixed words for a save with no clear end: a line of
#: ``apply_settings_to_mailboxes`` that names the member's own mailbox, and the
#: detail of ``_patch_settings``. No outside text reaches either answer.
#:
#: Task 6997 (2026-12-28) gave ``create_rule`` the helper ``_notify_not_ready``.
#: It reads three booleans of the member's own channels and answers fixed words
#: with the name of the rule. ``_rule_acts`` gained one fixed phrase, which
#: ``delete_rule`` and ``install_default_rules`` reach. So each stays ``False``.
#: Task 7046 (2026-12-29): the shared mailbox sentence now also answers for
#: WhatsApp. The words are the same fixed words, so ``create_rule`` stays ``False``.
#: Task 7187 (2026-12-29) put ``gateway_path`` and ``path_id`` around the route
#: and the ids of 16 tools. A refusal is one fixed sentence and never holds the
#: value, so each stays as it was classified.
#: Task 7152 (2026-12-30): with no yes, ``create_rule`` answers one more fixed
#: sentence, "send START", chosen by a boolean. The brand name comes from the
#: deployment. No outside text reaches the answer, so it stays ``False``.
DIGESTS: dict[tuple[int, int], dict[tuple[str, str], str]] = {
    (3, 12): {
        (EA, "apply_settings_to_mailboxes"):
            "b1d34f5b655bc8a7997aee4ac373e03de504e90b854dd3e4d53a36fe27fe9b70",
        (EA, "bulk_manage_inbox"):
            "d4122ae8a95952554e7db932b96ac7788a22c2bc0d6a72a4cbee26b3682cfcd8",
        (EA, "cancel_scheduled_send"):
            "8c6f4100a59e4bf088a568c3d84e3a34c6dae5333fb721353096d2bce11e669e",
        (EA, "create_label"):
            "51183b6540a81a27e9ddf5a6feeb2d3c1a2fcb1a0117fddd62951fbf62b9703d",
        (EA, "create_rule"):
            "39a4077f43e5b4b69bfb4f39784fbaf0ef72a1204f37664d5edc937b491b7b7f",
        (EA, "delete_knowledge"):
            "5406c2dca05c197c03232d14ddd54c3010cec569cd272b567f8d78e2bde6a147",
        (EA, "delete_rule"):
            "20b64387425305055dfbfa22ec2bf2418945b6ddc4808aeb213150634bc9f788",
        (EA, "install_default_rules"):
            "2c2d28560fa3b59e88d807f0fc63ef539216acef4b515a21c4027cb383980c84",
        (EA, "list_accounts"):
            "8c15044e9c74e243119e78b8628d0922441671eadd2554f917b91ed685911e6f",
        (EA, "mark_thread_done"):
            "ea68e66979d2c8e3f8fd95fcf5574e151c9009dca67e72ae0ed79b4221435099",
        (EA, "reclassify_reply_zero"):
            "781fd1364053ff99c0a00af554d610f198c9767efdc7f5db6bb4e5a2433412cc",
        (EA, "save_knowledge"):
            "4839a72222a260fc7b16ce7e5e379a33052f8eddd0e306df6ea973094789fda5",
        (EA, "send_email"):
            "638008ad54689f5587d19c701f3897ad44be681d99c01219a4befa3bebadcb13",
        (EA, "sync_account"):
            "46e368e6151ca281c66721c885f7a42a153f3927aeb5cffe51f422c43d2e8cfc",
        (EA, "update_account"):
            "32ac3b4478827d800b34563420fd21ddac7cc175cf18a9ac1087e39f7e71c930",
        (EA, "update_assistant_settings"):
            "65be36c6efacd0331aa8dfef730107d1b65eed72f39c40683207ff070adb0c29",
    },
    (3, 13): {
        (EA, "apply_settings_to_mailboxes"):
            "50272c5ee42a3ff2c58e2f92231a731f2e1571e03c8f89551f222b9d54004d6f",
        (EA, "bulk_manage_inbox"):
            "365760cb8d6e872e009204a20a287669e7c418114405fb4fd7a3fb608198392b",
        (EA, "cancel_scheduled_send"):
            "2483c4990a2c9cadab906f9795977afb21f27e18758ae2b730f075f8af16c8f1",
        (EA, "create_label"):
            "528a95adc10a71b21a6b1cac198525480559a2a8e7dfb1aaaa10f006eef260d0",
        (EA, "create_rule"):
            "3ec54f658a1c6c40d6c0ae3863767ac3f47f51ec0279275316e635f125a80213",
        (EA, "delete_knowledge"):
            "dc0e59e22d577dae0e63069cd866d3c936b56ac11ffbdb8afd05bc1b0aa877af",
        (EA, "delete_rule"):
            "dd54607815009e8800d3c681d9f7da0582c5ff43c9b735be7d60317ee8c1e2c9",
        (EA, "install_default_rules"):
            "8cce9023d1fb8f352a1f212952925a115e10322885feae251d563c68ecef5018",
        (EA, "list_accounts"):
            "4be228564070ddf53f482a2ffcc825c96a603e292c3393a13dd3614cc381f9e8",
        (EA, "mark_thread_done"):
            "d44055a64441405f4e4a02232b580e1e80bce2f003a1ed2e300cb2ede061e6ed",
        (EA, "reclassify_reply_zero"):
            "d2f5a25d2af25c8c5d71306ae5a59aa965ede1bfe628292bd2d4e49d8bc47388",
        (EA, "save_knowledge"):
            "4c1f6227aae7475ffdfa21580acb3052ea094e251515a3d9c686dd3781b6677f",
        (EA, "send_email"):
            "e2a00978d2c7e26e660ffe2abeb6114cb993db2481cd12e68947bb1c011d6a49",
        (EA, "sync_account"):
            "c981e70474be63b9e14b5a6bfa61c2b4ac041075162da88f62f8ee81732c1d91",
        (EA, "update_account"):
            "030bcb65f8f86e3c597ac7439707d0c65bc8487098edd98de3084a44e1d6ec04",
        (EA, "update_assistant_settings"):
            "5c837f991496f2482923bf0b7e0d2114ba65c66c664241cea678a27a6112d302",
    },
}

#: The imported helpers that put the text of a stored draft into the answer
#: of ``send_email`` (task 4053, review follow-up). Each is a module FILE,
#: relative to the repository, and a top-level function of that FILE.
CROSS_MODULE_PINS: tuple[tuple[str, str], ...] = (
    ("packages/acb_skills/acb_skills/card_revise.py", "target_state"),
    ("packages/acb_skills/acb_skills/draft_choice.py", "describe"),
    ("packages/acb_skills/acb_skills/draft_choice.py", "report"),
)

#: SHA-256 of each entry of :data:`CROSS_MODULE_PINS` and of the helpers of
#: its own module that the walk reaches, keyed by the Python minor version.
#: Computed by ``_source_digest.digest`` under CPython 3.12.16 and 3.13.18
#: (2026-11-28). Update an entry ONLY in the commit that classifies
#: ``send_email`` again.
CROSS_DIGESTS: dict[tuple[int, int], dict[tuple[str, str], str]] = {
    (3, 12): {
        ("packages/acb_skills/acb_skills/card_revise.py", "target_state"):
            "7f17dc7c59048580ab9e9b2c94fe8d0c61b2f39e409e8a3b1baf4f167ed8c21f",
        ("packages/acb_skills/acb_skills/draft_choice.py", "describe"):
            "2d346145908be74d8e76e594d7421e32426cfef562450c6551c4cc5fabb403df",
        ("packages/acb_skills/acb_skills/draft_choice.py", "report"):
            "41043703e935db659ba4ea1e5ccac5bdb3a9f804a5fad91927d849a004d50678",
    },
    (3, 13): {
        ("packages/acb_skills/acb_skills/card_revise.py", "target_state"):
            "ed9fe1601f232a3108f44f023c1d9e11dda69386fa81ad8a6cbe03646b31d3f9",
        ("packages/acb_skills/acb_skills/draft_choice.py", "describe"):
            "fd415235f9cd52605ca34891b3a05c25ae1826549c8819a97964a6e1e8fbe651",
        ("packages/acb_skills/acb_skills/draft_choice.py", "report"):
            "70dbde7c0a3d097545fd0a7cc42e8171183d485d0d511b02fc96c6ab12fc8de4",
    },
}


def _cross_problems(entries: tuple[tuple[str, str], ...],
                    pins: Mapping[tuple[str, str], str], root: Path) -> list[str]:
    """Each way in which *pins* do not hold *entries*. *root* stands for the
    repository, so a red proof can pass a copy."""
    problems: list[str] = []
    texts: dict[str, str] = {}
    for rel, fn in entries:
        if (rel, fn) not in pins:
            problems.append(
                f"{rel}:{fn} has no digest. Read the answer of send_email, classify "
                "it in tool_packs.PACK_OUTSIDE_TEXT, and then add its digest to "
                "CROSS_DIGESTS.")
            continue
        text = texts.setdefault(rel, sd.module_text(str(root / rel)))
        try:
            got = sd.digest(text, fn)
        except KeyError:
            problems.append(f"{rel}:{fn} is no top-level function of {rel}.")
            continue
        except ValueError as exc:
            problems.append(f"{rel}:{fn}: {exc}. Raise WALK_DEPTH after a review.")
            continue
        if got != pins[(rel, fn)]:
            problems.append(
                f"{rel}:{fn} changed, or a helper that builds its answer changed. "
                "Read the answer of send_email again and classify it in "
                "tool_packs.PACK_OUTSIDE_TEXT. Then update its digest in "
                f"CROSS_DIGESTS in the same commit: {got}")
    for rel, fn in sorted(set(pins) - set(entries)):
        problems.append(
            f"{rel}:{fn} has a stale digest: CROSS_MODULE_PINS does not name it. "
            "Remove it from CROSS_DIGESTS.")
    return problems


def _covered(rules: Mapping[tuple[str, str], object]) -> set[tuple[str, str]]:
    """Each pair whose entry is ``False`` or a tuple of argument names."""
    return {key for key, rule in rules.items() if rule is False or isinstance(rule, tuple)}


def _problems(rules: Mapping[tuple[str, str], object],
              pins: Mapping[tuple[str, str], str],
              files: Mapping[str, str]) -> list[str]:
    """Each way in which *pins* do not hold the covered tools of *rules*.
    *files* gives the module FILE of each owner."""
    covered = _covered(rules)
    problems: list[str] = []
    texts: dict[str, str] = {}
    for owner, tool in sorted(covered):
        if owner not in files:
            problems.append(f"{owner}: no module FILE. Add it to OWNER_FILES.")
            continue
        if (owner, tool) not in pins:
            problems.append(
                f"{owner}:{tool} has no digest. Read its answer, classify it in "
                "tool_packs.PACK_OUTSIDE_TEXT, and then add its digest to DIGESTS.")
            continue
        text = texts.setdefault(owner, sd.module_text(files[owner]))
        try:
            got = sd.digest(text, tool)
        except KeyError:
            problems.append(f"{owner}:{tool} is no top-level function of {files[owner]}.")
            continue
        except ValueError as exc:
            problems.append(f"{owner}:{tool}: {exc}. Raise WALK_DEPTH after a review.")
            continue
        if got != pins[(owner, tool)]:
            problems.append(
                f"{owner}:{tool} changed, or a helper that builds its answer changed. "
                "Read its answer again and classify it in tool_packs.PACK_OUTSIDE_TEXT. "
                f"Then update its digest in DIGESTS in the same commit: {got}")
    for owner, tool in sorted(set(pins) - covered):
        problems.append(
            f"{owner}:{tool} has a stale digest: the map does not classify it as "
            "False or a tuple. Remove it from DIGESTS.")
    return problems


def _repo_files() -> dict[str, str]:
    return {owner: str(REPO / rel) for owner, rel in OWNER_FILES.items()}


def _pins(table: Mapping[tuple[int, int], dict[tuple[str, str], str]] = DIGESTS,
          ) -> dict[tuple[str, str], str]:
    version = sys.version_info[:2]
    assert version in table, (
        f"No digest is pinned for Python {version[0]}.{version[1]}. "
        "Add one after review.")
    return table[version]


# ── 1. The fence on the tree ────────────────────────────────────────────────


def test_each_tool_that_does_not_mark_is_pinned() -> None:
    """Mutation: edit a covered tool, or a helper that it reaches → red."""
    covered = _covered(tp.PACK_OUTSIDE_TEXT)
    assert len(covered) >= 10, "non-vacuity: the email packs hold the covered tools"
    assert (EA, "send_email") in covered, "non-vacuity: the tuple entry is covered"
    problems = _problems(tp.PACK_OUTSIDE_TEXT, _pins(), _repo_files())
    assert problems == [], "\n".join(problems)


def test_each_cross_module_pin_holds() -> None:
    """Mutation: edit ``draft_choice.describe``, ``draft_choice.report`` or
    ``card_revise.target_state``, or a helper of its module → red."""
    assert CROSS_MODULE_PINS, "non-vacuity"
    assert set(CROSS_DIGESTS) == set(DIGESTS), "pin the same Python versions"
    problems = _cross_problems(CROSS_MODULE_PINS, _pins(CROSS_DIGESTS), REPO)
    assert problems == [], "\n".join(problems)


def test_each_owner_that_reads_stranger_text_has_a_module_file() -> None:
    """A new owner of ``UNTRUSTED_INPUT_AGENTS`` fails until its FILE is
    named. Mutation: drop the entry of OWNER_FILES → red."""
    owners = {str(sf.SKILL_FAMILIES[slug].get("owner")) for slug in sf.pack_slugs()}
    for owner in owners & set(eg.UNTRUSTED_INPUT_AGENTS):
        assert owner in OWNER_FILES, owner
        assert (REPO / OWNER_FILES[owner]).is_file(), OWNER_FILES[owner]


def test_the_walk_reaches_helpers_and_ends() -> None:
    """The digest of a tool covers more than its own body, and each walk ends
    inside the bound. Mutation: walk zero hops → red."""
    text = sd.module_text(_repo_files()[EA])
    defs = sd.top_level(text)
    for _owner, tool in sorted(_covered(tp.PACK_OUTSIDE_TEXT)):
        assert len(sd.closure(defs, tool)) > 1, tool


# ── 2. The red proofs, on a copy of the owner package ───────────────────────


def _copy(tmp_path: Path) -> Path:
    """A copy of the email assistant package. Returns its ``agents.py``."""
    src = REPO / OWNER_FILES[EA]
    dst = tmp_path / src.parent.name
    shutil.copytree(src.parent, dst, ignore=shutil.ignore_patterns("__pycache__"))
    return dst / src.name


def _append_to_body(path: Path, name: str) -> None:
    """Add one statement at the end of the body of the top-level *name*."""
    text = path.read_text(encoding="utf-8-sig")
    node = next(n for n in ast.parse(text).body
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name)
    lines = text.splitlines(keepends=True)
    indent = " " * node.body[-1].col_offset
    lines.insert(node.end_lineno, f"{indent}_t4053_probe = 1\n")
    path.write_text("".join(lines), encoding="utf-8")


def _problems_of(path: Path, rules: Mapping[tuple[str, str], object] | None = None) -> list[str]:
    return _problems(tp.PACK_OUTSIDE_TEXT if rules is None else rules, _pins(), {EA: str(path)})


def _green_copy(tmp_path: Path) -> Path:
    """A fresh copy, held green BEFORE a red proof edits it. So a copy that
    is red already cannot make a red proof pass for the wrong reason."""
    path = _copy(tmp_path)
    assert _problems_of(path) == [], "the fresh copy must be green"
    return path


def test_an_edit_to_the_body_of_a_tool_goes_red(tmp_path: Path) -> None:
    path = _green_copy(tmp_path)
    _append_to_body(path, "create_label")
    problems = _problems_of(path)
    assert any(p.startswith(f"{EA}:create_label changed") for p in problems), problems


def test_an_edit_to_a_helper_goes_red(tmp_path: Path) -> None:
    """An edit to a helper that a covered tool calls, and that is no tool."""
    path = _green_copy(tmp_path)
    text = path.read_text(encoding="utf-8-sig")
    defs = sd.top_level(text)
    helper = sorted(
        name for name in sd.closure(defs, "sync_account")
        if name != "sync_account"
        and isinstance(defs[name][0], (ast.FunctionDef, ast.AsyncFunctionDef))
        and (EA, name) not in tp.PACK_OUTSIDE_TEXT)[0]
    _append_to_body(path, helper)
    problems = _problems_of(path)
    assert any(p.startswith(f"{EA}:sync_account changed") for p in problems), (helper, problems)


def test_a_new_tool_that_does_not_mark_and_has_no_digest_goes_red(tmp_path: Path) -> None:
    path = _green_copy(tmp_path)
    with path.open("a", encoding="utf-8") as fh:
        fh.write('\n\nasync def t4053_new_tool() -> str:\n    return "Done."\n')
    rules = {**tp.PACK_OUTSIDE_TEXT, (EA, "t4053_new_tool"): False}
    problems = _problems_of(path, rules)
    assert any(p.startswith(f"{EA}:t4053_new_tool has no digest") for p in problems), problems


def test_a_stale_digest_of_a_removed_tool_goes_red(tmp_path: Path) -> None:
    path = _green_copy(tmp_path)
    rules = {k: v for k, v in tp.PACK_OUTSIDE_TEXT.items() if k != (EA, "create_label")}
    problems = _problems_of(path, rules)
    assert any(p.startswith(f"{EA}:create_label has a stale digest") for p in problems), problems


def test_a_tool_that_now_marks_leaves_a_stale_digest(tmp_path: Path) -> None:
    """A tool classified True again keeps no pin. Mutation: cover True → red."""
    rules = {**tp.PACK_OUTSIDE_TEXT, (EA, "create_label"): True}
    problems = _problems_of(_green_copy(tmp_path), rules)
    assert any(p.startswith(f"{EA}:create_label has a stale digest") for p in problems), problems


def _green_skills_copy(tmp_path: Path) -> Path:
    """A copy of ``packages/acb_skills/acb_skills`` under a stand-in for the
    repository, held green before an edit. Returns the stand-in root."""
    src = REPO / "packages/acb_skills/acb_skills"
    shutil.copytree(src, tmp_path / "packages/acb_skills/acb_skills",
                    ignore=shutil.ignore_patterns("__pycache__"))
    assert _cross_problems(CROSS_MODULE_PINS, _pins(CROSS_DIGESTS), tmp_path) == [], (
        "the fresh copy must be green")
    return tmp_path


def test_an_edit_to_a_cross_module_pin_goes_red(tmp_path: Path) -> None:
    root = _green_skills_copy(tmp_path)
    rel = "packages/acb_skills/acb_skills/draft_choice.py"
    _append_to_body(root / rel, "describe")
    problems = _cross_problems(CROSS_MODULE_PINS, _pins(CROSS_DIGESTS), root)
    assert any(p.startswith(f"{rel}:describe changed") for p in problems), problems


def test_a_cross_module_pin_with_no_digest_and_a_stale_one_go_red(tmp_path: Path) -> None:
    root = _green_skills_copy(tmp_path)
    rel = "packages/acb_skills/acb_skills/draft_choice.py"
    pins = {k: v for k, v in _pins(CROSS_DIGESTS).items() if k != (rel, "report")}
    problems = _cross_problems(CROSS_MODULE_PINS, pins, root)
    assert any(p.startswith(f"{rel}:report has no digest") for p in problems), problems
    entries = tuple(e for e in CROSS_MODULE_PINS if e != (rel, "report"))
    problems = _cross_problems(entries, _pins(CROSS_DIGESTS), root)
    assert any(p.startswith(f"{rel}:report has a stale digest") for p in problems), problems


# ── 3. The key holds the owner ──────────────────────────────────────────────


def test_each_key_is_an_owner_and_a_tool() -> None:
    """Mutation: key an entry on the bare tool name again → red."""
    for key in tp.PACK_OUTSIDE_TEXT:
        assert isinstance(key, tuple) and len(key) == 2, key
        assert all(isinstance(part, str) and part for part in key), key


def test_two_packs_with_one_tool_name_do_not_collide(monkeypatch) -> None:
    """Two owners that each read stranger text hold a tool of one name. Each
    owner's entry decides for its own call. Mutation: key on the tool name
    alone → one entry wins for both → red."""
    other = "t4053-other-owner"
    rules = {(EA, "t4053_list"): False, (other, "t4053_list"): True}
    assert len(rules) == 2
    monkeypatch.setattr(tp, "PACK_OUTSIDE_TEXT", rules)
    monkeypatch.setattr(eg, "UNTRUSTED_INPUT_AGENTS", frozenset({EA, other}))
    assert tp.marks_chat(EA, "t4053_list", {}) is False
    assert tp.marks_chat(other, "t4053_list", {}) is True
    # A third owner that the map does not name still fails closed.
    monkeypatch.setattr(eg, "UNTRUSTED_INPUT_AGENTS", frozenset({EA, other, "t4053-third"}))
    assert tp.marks_chat("t4053-third", "t4053_list", {}) is True
