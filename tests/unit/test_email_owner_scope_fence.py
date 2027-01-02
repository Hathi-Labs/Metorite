"""EM-T2c — the owner-scope fence (D-EM-4: a mailbox is private to its member).

Spec: ``project-docs/specs/email_app_master_plan.md`` §10.4.5, subsection
EM-T2c, items 3 to 7.

Two lists, two scans, both AST-parsed and never grepped:

1. **Every ``@router`` handler in ``gateway/routes/email/``** shows an owner
   proof in its own body, or has an entry in :data:`OWNER_SCOPE_EXEMPT` with a
   reason. An owner proof is a SQL string literal with a predicate on
   ``user_id`` (``user_id = :uid``), or a call to ``_account_scope``,
   ``_assert_account_owner``, ``provider_session`` or another name of
   :data:`OWNER_HELPERS`.
2. **Every module outside ``routes/email``** that names an email child table in
   a SQL string literal has an entry in :data:`OUTSIDE_EMAIL_READERS` with a
   reason. The child tables come from ``infra/postgres/``: each ``email_*``
   table except ``email_accounts``.

An entry that no longer matches anything is stale and fails. An entry with no
reason fails. Synthetic sources prove that each scan can still go red.

⚠️ **Limit (stated, R7).** The fence reads one function at a time. It does not
follow data, and it does not read helpers that a handler calls. A handler that
reads ``email_accounts WHERE user_id = :uid`` and then uses a body-supplied id
anyway passes it. The one leak of that shape that was measured on 2026-10-02
was in the email chat route, which WS-17 EM-G11f3 deleted.
``test_email_chat_context_owner.py`` (R8) still covers the task-close hop.

Run::

    uv run pytest tests/unit/test_email_owner_scope_fence.py -q
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_EMAIL = _ROOT / "apps/services/gateway/gateway/routes/email"
_MIGRATIONS = _ROOT / "infra/postgres"
#: Where a module outside ``routes/email`` can read an email table.
_OUTSIDE_ROOTS = (_ROOT / "apps", _ROOT / "packages")

#: The owner helpers: three of ``routes/email/core.py``, and the one owned
#: attachment fetch of ``transport/attachments.py`` (WS-17 EM-T11), which the
#: download route and the text route call. That helper carries its own SQL
#: owner predicate, and ``test_the_attachment_fetch_proves_ownership_itself``
#: checks it, because this fence does not read the helpers that it trusts.
#: WS-65 SM-2 adds the builders of ``routes/email/mailbox_access.py``, the one
#: mailbox access seam. Each returns the owner predicate (with the flag off,
#: the text ``user_id = :uid``), and ``test_email_owner_predicate_seam.py``
#: and ``test_email_shared_mailbox_r8.py`` check it.
OWNER_HELPERS = frozenset({
    "_account_scope", "_assert_account_owner", "provider_session",
    "_fetch_owned_attachment", "_provider_for_account",
    "mailbox_predicate", "mailbox_ids_sql", "private_predicate",
    "assert_mailbox_access", "may_access", "_owned_accounts_sql",
})
#: A SQL owner predicate on ``user_id``: ``user_id = :uid``, ``ea.user_id =
#: :user_id``, ``LOWER(user_id) = LOWER(:uid)``.
_OWNER_PREDICATE = re.compile(
    r"\buser_id\s*\)?\s*=\s*(?:LOWER\(\s*)?:\w+", re.IGNORECASE)

# ── List 1: the handlers that carry no owner proof of their own ─────────────

#: Each handler in ``routes/email`` with no owner proof in its own body, and
#: why that is safe. The first 13 entries are the measurement of 2026-10-02.
#: EM-T3d added the fourteenth, and EM-G7 added ``oauth_providers``. A new
#: entry needs a reason that a reviewer can check against the code.
OWNER_SCOPE_EXEMPT: dict[str, str] = {
    "preview_markdown": (
        "Task 5536. Reads no table and no mailbox. It converts the body that "
        "the request carries with markdown_mail.mail_bodies and answers the two "
        "parts to the same member, so it shows nobody else's data. The router "
        "keeps the member and the email feature gate. Fence: "
        "test_email_markdown_preview.py."
    ),
    "mark_done_state": (
        "Task 3995 (§6.6). Reads no table and no mailbox, and takes no value "
        "from the request. It answers whether EMAIL_MARK_DONE_ORGS names the "
        "bound tenant."
    ),
    "resolve_metorite_files_route": (
        "H-392 (owner, 2026-10-24). Reads no email table and no mailbox. It "
        "resolves Metorite files through their own stores, as the member: an "
        "Artifacts file through _member_agent_workspace and _safe_resolve, or "
        "a chat file of a shared agent through _chat_thread_file, which needs "
        "can_send in the room of that chat (task 3598, "
        "test_email_attach_shared_agent.py), a "
        "Knowledge page through load_page and visible_pages_clause, a task "
        "attachment through visible_task_attachment (test_email_metorite_files.py)."
    ),
    "held_card": (
        "§21. Dispatches by kind. DRAFT_ROW_SQL and FORWARD_MAIL_SQL join "
        "ea.user_id = :uid, _stored_target and _new_card call "
        "_assert_account_owner, and OWNED_FILES_SQL and MAIL_FILES_SQL join "
        "acc.user_id = :uid (R8: test_held_send_files_r8.py)."
    ),
    "held_card_act": (
        "§21. Takes the caller's own answer and card record (take_record "
        "checks the owner of the record). Each act then calls a route that "
        "proves the owner again: send_draft_endpoint, schedule_draft, "
        "unsubscribe_sender and upsert_newsletter call _assert_account_owner, "
        "forward_email joins user_id, and a file comes through "
        "_fetch_owned_attachment."
    ),
    "revise_new_mail_card": (
        "§18.11. Reads no email table and no mailbox. It peeks and then spends "
        "the caller's own card record of one thread (peek_record and "
        "take_record check the owner of the record), and its own snapshot and "
        "link in tenant Redis. It sends and saves nothing "
        "(test_email_redraft_snapshot.py)."
    ),
    "cleanup_status": (
        "Reads the in-process _SWEEP_JOBS registry, and answers idle unless "
        "the job's owner is the caller. No table read."
    ),
    "reply_card": (
        "A thin wrapper. _load_mail reads the mail with REPLY_ROW_SQL, whose "
        "join holds ea.user_id = :uid. That read is the proof when the chat "
        "passes an agreed draft and no drafter runs. Else draft_reply_smart "
        "also calls _assert_account_owner (EM-CR)."
    ),
    "list_scheduled": (
        "Send later (H-375). Each read names owner_email = the session's own "
        "email, and only schedule_draft writes a row, after "
        "_assert_account_owner. A row of another member is never read."
    ),
    "cancel_scheduled": (
        "Send later (H-375). The row is read FOR UPDATE with owner_email = the "
        "session's own email, so a row of another member is a 404."
    ),
    "reply_recipients_route": (
        "A thin wrapper. reply_recipients calls _load_mail, which reads the "
        "mail with REPLY_ROW_SQL, whose join holds ea.user_id = :uid. A mail "
        "of another member is a 404. It writes nothing."
    ),
    "reply_card_bcc": (
        "A thin wrapper (§21.15). It reads the record of the card only when "
        "its owner is the caller, and _load_mail reads the mail with "
        "REPLY_ROW_SQL, whose join holds ea.user_id = :uid. It writes the "
        "caller's own card record and sends nothing."
    ),
    "reply_card_act": (
        "A thin wrapper. _load_mail reads the mail with REPLY_ROW_SQL, whose "
        "join holds ea.user_id = :uid, and _save_draft opens provider_session "
        "for the caller (EM-CR)."
    ),
    "new_mail_card_act": (
        "A thin wrapper (task 5642). act_new_mail, the one act of the card, "
        "calls _assert_account_owner with level send before any send or save. "
        "The late Send of a parked card calls the same act."
    ),
    "spend_plain_mail_card": (
        "Task 6226. Reads no email table and no mailbox, and sends nothing. "
        "It reads the card record first (peek_plain, through peek_record), "
        "and acts only on a PLAIN record whose owner is the session's member "
        "and whose thread is the request's. Only then does it write the live "
        "mark and spend the record with take_record. The record of another "
        "member and a §18.10 form record stay as they are. The record route "
        "plain_mail_card calls _assert_account_owner (test_late_plain_card_send.py)."
    ),
    "spend_send_card": (
        "Task 5668. Reads no email table and no mailbox, and sends nothing. It "
        "acts as spend_plain_mail_card does, on the records of send_card: it "
        "reads the record first (peek_send_card, through peek_record), and "
        "acts only on a record whose owner is the session's member and whose "
        "thread is the request's. The record routes hold the mailbox check: "
        "forward_card joins mailbox_predicate, and draft_card calls "
        "_assert_account_owner (test_late_forward_draft_send.py)."
    ),
    "reply_card_discard": (
        "A thin wrapper. _reply_row reads the mail with REPLY_ROW_SQL, whose "
        "WHERE holds ea.user_id = :uid. trash_chat_draft then loads the mailbox "
        "of the caller and takes a draft of that mailbox only "
        "(R8: test_email_card_no_session_r8.py)."
    ),
    "reply_card_draft_state": (
        "A thin wrapper (task 1526, 2026-11-03). draft_in_drafts reads the one "
        "draft row with _DRAFT_STATE_SQL, whose join holds mailbox_predicate("
        "'ea', level='read') for the session's own email. A draft of another "
        "member reads as not in Drafts. It writes nothing and calls no "
        "provider (R8: test_reply_card_left_drafts_r8.py)."
    ),
    "undo_execution": (
        "_applied_execution reads the run with mailbox_predicate('ea', "
        "level='manage') for the session's own email, before the sign-in and "
        "again after it (R8: test_email_rule_routes_no_session_r8.py)."
    ),
    "draft_reply_smart": (
        "_draft_reply_context calls _assert_account_owner at the send level "
        "before it reads the mail (R8: test_email_draft_reply_no_session_r8.py)."
    ),
    "compose_assist": (
        "A thin wrapper. _compose_assist_run calls _assert_account_owner "
        "before it reads the account."
    ),
    "compose_assist_stream": (
        "A thin wrapper. _compose_assist_run calls _assert_account_owner "
        "before it reads the account."
    ),
    "process_past_status": (
        "Reads the in-process _PAST_JOBS registry, and answers idle unless "
        "the job's owner is the caller. No table read."
    ),
    "voice_profile_status": (
        "Reads the in-process _VOICE_JOBS registry, and answers idle unless "
        "the job's owner is the caller. No table read."
    ),
    "image_proxy": (
        "Fetches a remote image URL for an authenticated caller, behind the "
        "SSRF checks. It reads no mailbox and no table."
    ),
    "oauth_authorize": (
        "Starts the connect flow. It signs a state that names the session's "
        "own member and organization, and reads no mailbox."
    ),
    "oauth_app_info": (
        "Returns the client ID and redirect URI of the Microsoft or the Gmail "
        "app (EM-G7 item 9), never the secret. It reads no mailbox."
    ),
    "oauth_providers": (
        "EM-G7 item 8, D-EM-35. The capability read: one boolean per mail "
        "provider, true when its app is configured (and, for Gmail, when "
        "EMAIL_GMAIL_CONNECT is on). No client ID, no secret, no URL, and it "
        "reads no mailbox and no table. Fence: test_email_gmail_connect.py."
    ),
    "oauth_callback": (
        "Writes the caller's OWN mailbox row. It checks that the session's "
        "member is the member in the signed state before any write."
    ),
    "import_artifact": (
        "Copies a file between the caller's own agent workspaces through "
        "_member_agent_workspace. It reads no mailbox and no table."
    ),
    "microsoft_webhook": (
        "Machine-called by Microsoft Graph with no member. It matches a "
        "subscription id and its clientState inside the tenant of a signed "
        "org, and only schedules a sync of that mailbox."
    ),
    "org_connection_counts": (
        "EM-T3d. For admins only: require_permission('admin:members:read') "
        "on the route. It reads across members on purpose, and returns "
        "seven integer counts: no address, no member and no account id. "
        "R8: test_email_org_connection_counts.py."
    ),
    "retire_signature_image": (
        "WS-17 SG-1. A signature image belongs to the org, not to a mailbox. "
        "The retire binds 'created_by = :me OR :admin' into its UPDATE, with "
        "the session member and admin:settings:manage, and a miss is 404. It "
        "sets retired_at only (test_email_signature_images.py)."
    ),
    "signature_image_file": (
        "WS-17 SG-1, D-EM-68. The public image of a sent signature, with no "
        "member. It reads one email_signature_images row by its 256-bit "
        "token under tenant_session(org) and RLS, and reads no mailbox "
        "(test_email_signature_images_r8.py)."
    ),
    "signature_image_head": (
        "WS-17 SG-1 fix round 1. The HEAD of signature_image_file: the same "
        "read through _public_image, the same headers, and no body "
        "(test_email_signature_images_r8.py)."
    ),
    "notify_channels": (
        "Task 6997. Reads no mail. It answers booleans about the channels of "
        "the session member: WhatsApp and web push. The org and the member "
        "come from the session only. With an account_id it says only if that "
        "mailbox is the member's own (mail_push.own_mailbox, "
        "test_mail_push.py and test_mail_push_r8.py)."
    ),
    "preview_signature": (
        "WS-17 SG-2, D-EM-65. Reads no email table and no mailbox, and writes "
        "nothing. It renders the layout and the fields of the request body "
        "with signature_render.render, and answers 404 while "
        "EMAIL_SIGNATURE_TEMPLATES_ORGS does not hold the org of the session "
        "(test_email_signature_resolver.py)."
    ),
}

# ── List 2: the modules outside routes/email that read an email child table ─

#: Each module outside ``routes/email`` whose SQL names an email child table,
#: and why its read is scoped. A key that ends in ``/`` is a package. Paths
#: are relative to the repository root.
OUTSIDE_EMAIL_READERS: dict[str, str] = {
    "apps/services/gateway/gateway/mail_health.py": (
        "The hourly mail health check (DIG-2, D254), behind MAIL_HEALTH_ORGS. "
        "A system job with no member: it reads every mailbox of ONE org on "
        "purpose, inside tenant_session(org), so RLS binds each statement. "
        "It reads counts, ids and the folder name only, and no mail field "
        "leaves it: the task text holds the class, the provider, the count "
        "and a hash ref. Fence: test_mail_health_r8.py."
    ),
    "apps/services/gateway/gateway/calendar_sync/invites.py": (
        "The mail invite writer (CE-16a), behind CALENDAR_INVITES_ORGS. It "
        "asks only whether the sender of one invite is known to the OWNER of "
        "the mailbox that carried it: a contact that a person added, or an "
        "address in sent mail. Each read names the organization and "
        "user_id = that owner, skips shared mailboxes, and returns one "
        "boolean. The owner comes from the email_accounts row, never from "
        "the mail. Fence: test_calendar_mail_invites.py."
    ),
    "apps/services/gateway/gateway/reach/mail_push.py": (
        "The web push of an email rule (task 6997). It reads the sender, the "
        "subject and the time of ONE mail for the push to the owner of its "
        "mailbox. The read runs inside tenant_session(org) under RLS, names "
        "the organization and user_id = that owner, and skips shared "
        "mailboxes. The send reads it again before the push goes. Fence: "
        "test_mail_push_r8.py."
    ),
    "apps/services/gateway/gateway/kb_entities/graph.py": (
        "The WS-KG graph sweep (KG-5) runs as the graph.sweep job inside "
        "tenant_session(org) with FORCE RLS, behind GRAPH_SWEEP_ORGS. It reads "
        "email senders and recipients only to write kb_links rows of ids and "
        "a relation, and it has no viewer: it builds no name, snippet or "
        "output. The neighbour read of KG-6 never opens an email through this "
        "module. It opens the mail through the email app, with the account "
        "and folder scope of Email search. Fences: test_kg_resolve_r8.py and "
        "test_kg_links_writer.py."
    ),
    "apps/services/gateway/gateway/routes/admin/members.py": (
        "An admin removes or purges a member (H-375). It cancels or deletes "
        "only the scheduled sends whose owner_email is that member, inside "
        "the admin's own tenant session, after the admin permission check."
    ),
    "apps/services/gateway/gateway/routes/crm/activities.py": (
        "The CRM timeline reads email through _email_account_scope, a copy "
        "of _account_scope bound to the caller (WS-26d-email). Mutation "
        "fence: test_crm_email_timeline.py."
    ),
    "apps/services/gateway/gateway/routes/crm/lead_points.py": (
        "Best first (CRX 10c), behind CRM_LEAD_POINTS_ORGS. The mail fact "
        "reads only the viewer's own mailboxes through _email_account_scope "
        "(user_id = the caller), and returns one boolean for each lead. No "
        "mail field leaves it. Fence: test_crm_lead_points_r8.py (a mail of "
        "another member does not count)."
    ),
    "apps/services/gateway/gateway/routes/crm/auto_lead.py": (
        "Runs inside process_new_mail for ONE mailbox, after its own sync. It "
        "reads that mailbox only and files leads for its owner."
    ),
    "apps/services/gateway/gateway/routes/tasks/capture_email.py": (
        "Captures a task from a message. _load_email joins email_accounts on "
        "user_id = the caller, and _account_owner checks id AND user_id, each "
        "a 404 first. _fetch_thread then reads that same owned mailbox. "
        "_sent_mail and _thread_in_mailbox (task 4015) join email_accounts on "
        "user_id = the caller too. Fence: test_capture_reply_thread_r8.py."
    ),
    "apps/services/gateway/gateway/routes/tasks/email_link.py": (
        "The task-close hop. _closer_owns_mailbox checks that the member who "
        "closes the task owns the mailbox before any write (EM-T2c item 8)."
    ),
    "apps/services/gateway/gateway/routes/chat.py": (
        "WT-1b (one_assistant_context.md §9.3 item 9). One function, "
        "_member_mail_bodies, reads the caller's own mail to frame a pasted "
        "carry of the continue route. Its _MAIL_BODIES_SQL binds "
        "lower(user_id) = the caller, a private mailbox only (shared_since IS "
        "NULL), and the bound tenant. It returns no body, only the frame "
        "decision. test_continue_stranger_frame.py (R8) counts one read."
    ),
    "apps/services/gateway/gateway/write_check_reader.py": (
        "The write check (LOOP-18, proactive_loop.md 4.9) reads the sent mail of "
        "the member and the newer messages of one thread. It joins email_accounts "
        "and applies private_predicate (own mailboxes) or mailbox_predicate (the "
        "one mailbox access seam, level read), including the exclusion subquery. "
        "Fence: test_write_check_r8.py (a colleague, another org and a shared "
        "mailbox read nothing)."
    ),
    "apps/services/email_ingestion/email_ingestion/": (
        "The sync engine. It reads and writes the mailbox it syncs, by "
        "account id, with no member request. Since EM-T6c one route passes a "
        "member's mailbox id into storage.py: transport/storage.py, after its "
        "own owner check (user_id = :uid, or _assert_account_owner)."
    ),
}


# ── The scans ───────────────────────────────────────────────────────────────


def _is_router_handler(fn: ast.AST) -> bool:
    if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return False
    for dec in fn.decorator_list:
        if (isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute)
                and isinstance(dec.func.value, ast.Name)
                and dec.func.value.id == "router"):
            return True
    return False


def _strings(node: ast.AST) -> list[str]:
    """Every string literal under ``node``, f-string parts included."""
    return [n.value for n in ast.walk(node)
            if isinstance(n, ast.Constant) and isinstance(n.value, str)]


def _called_names(node: ast.AST) -> set[str]:
    names: set[str] = set()
    for n in ast.walk(node):
        if isinstance(n, ast.Call):
            if isinstance(n.func, ast.Name):
                names.add(n.func.id)
            elif isinstance(n.func, ast.Attribute):
                names.add(n.func.attr)
    return names


def has_owner_proof(fn: ast.AST) -> bool:
    """True when the handler body carries an owner predicate or calls an
    owner helper. Docstrings count as strings, so a docstring that quotes
    ``user_id = :uid`` would pass. That is an accepted gap of a text rule."""
    if _called_names(fn) & OWNER_HELPERS:
        return True
    return any(_OWNER_PREDICATE.search(s) for s in _strings(fn))


def handlers_of(source: str) -> list[tuple[str, bool]]:
    """``(name, has_owner_proof)`` for each ``@router`` handler in ``source``."""
    tree = ast.parse(source)
    return [(fn.name, has_owner_proof(fn))
            for fn in ast.walk(tree) if _is_router_handler(fn)]


def scan_email_handlers() -> dict[str, list[tuple[str, bool]]]:
    out: dict[str, list[tuple[str, bool]]] = {}
    for path in sorted(_EMAIL.rglob("*.py")):
        found = handlers_of(path.read_text(encoding="utf-8-sig"))
        if found:
            out[path.relative_to(_ROOT).as_posix()] = found
    return out


def unproven_violations(
    handlers: list[tuple[str, bool]], exempt: dict[str, str],
) -> list[str]:
    return sorted(n for n, proof in handlers if not proof and n not in exempt)


def stale_exemptions(
    handlers: list[tuple[str, bool]], exempt: dict[str, str],
) -> list[str]:
    """An entry is stale when no handler has its name, or when the handler
    now carries its own proof and needs no entry."""
    unproven = {n for n, proof in handlers if not proof}
    return sorted(n for n in exempt if n not in unproven)


def reasonless(entries: dict[str, str]) -> list[str]:
    return sorted(k for k, v in entries.items()
                  if not isinstance(v, str) or len(v.strip()) < 20)


def email_child_tables() -> frozenset[str]:
    """Every ``email_*`` table the migrations create, minus ``email_accounts``."""
    create = re.compile(
        r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(email_\w+)", re.IGNORECASE)
    tables: set[str] = set()
    for sql in _MIGRATIONS.rglob("*.sql"):
        tables.update(m.lower() for m in
                      create.findall(sql.read_text(encoding="utf-8-sig")))
    tables.discard("email_accounts")
    return frozenset(tables)


def reads_child_table(source: str, tables: frozenset[str]) -> set[str]:
    """The email child tables that a SQL string literal in ``source`` names."""
    sql = re.compile(
        r"\b(?:FROM|JOIN|UPDATE|INTO)\s+(email_\w+)\b", re.IGNORECASE)
    hits: set[str] = set()
    for s in _strings(ast.parse(source)):
        hits.update(m.lower() for m in sql.findall(s) if m.lower() in tables)
    return hits


def _covered(rel: str, entries: dict[str, str]) -> str | None:
    for key in entries:
        if rel == key or (key.endswith("/") and rel.startswith(key)):
            return key
    return None


def scan_outside_readers(tables: frozenset[str]) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    email_prefix = _EMAIL.relative_to(_ROOT).as_posix() + "/"
    for base in _OUTSIDE_ROOTS:
        for path in sorted(base.rglob("*.py")):
            rel = path.relative_to(_ROOT).as_posix()
            if (rel.startswith(email_prefix) or "/tests/" in rel
                    or "/.venv/" in rel or "/node_modules/" in rel):
                continue
            hits = reads_child_table(path.read_text(encoding="utf-8-sig"), tables)
            if hits:
                out[rel] = hits
    return out


def uncovered_readers(
    readers: dict[str, set[str]], entries: dict[str, str],
) -> list[str]:
    return sorted(r for r in readers if _covered(r, entries) is None)


def stale_readers(
    readers: dict[str, set[str]], entries: dict[str, str],
) -> list[str]:
    used = {_covered(r, entries) for r in readers}
    return sorted(k for k in entries if k not in used)


# ── Fixtures ────────────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def handlers() -> list[tuple[str, bool]]:
    return [h for found in scan_email_handlers().values() for h in found]


@pytest.fixture(scope="module")
def tables() -> frozenset[str]:
    return email_child_tables()


@pytest.fixture(scope="module")
def readers(tables) -> dict[str, set[str]]:
    return scan_outside_readers(tables)


# ── List 1 ──────────────────────────────────────────────────────────────────


class TestEveryEmailHandlerProvesOwnership:

    def test_the_scan_sees_the_handlers(self, handlers):
        """A scan that finds nothing passes everything. 107 handlers were
        measured on 2026-10-02."""
        assert len(handlers) >= 100, len(handlers)
        assert sum(1 for _, proof in handlers if proof) >= 90

    def test_handler_names_are_unique(self, handlers):
        """The exempt list is keyed by name, so two handlers with one name
        would share one entry."""
        names = [n for n, _ in handlers]
        assert len(names) == len(set(names)), sorted(
            n for n in set(names) if names.count(n) > 1)

    def test_every_handler_has_a_proof_or_an_exemption(self, handlers):
        missing = unproven_violations(handlers, OWNER_SCOPE_EXEMPT)
        assert not missing, (
            "these @router handlers in routes/email show no owner proof "
            "(a user_id predicate, _account_scope, _assert_account_owner or "
            f"provider_session) and have no OWNER_SCOPE_EXEMPT entry: {missing}"
        )

    def test_no_exemption_is_stale(self, handlers):
        stale = stale_exemptions(handlers, OWNER_SCOPE_EXEMPT)
        assert not stale, (
            "these OWNER_SCOPE_EXEMPT entries name no handler, or a handler "
            f"that now proves ownership itself. Delete them: {stale}"
        )

    def test_every_exemption_has_a_reason(self):
        assert not reasonless(OWNER_SCOPE_EXEMPT)

    def test_the_attachment_fetch_proves_ownership_itself(self):
        """EM-T11. The fence trusts ``_fetch_owned_attachment`` by name, so
        that helper must carry the SQL owner predicate in its own body. The
        download route and the text route lean on it, and neither carries a
        proof of its own."""
        path = _EMAIL / "transport" / "attachments.py"
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        [helper] = [fn for fn in ast.walk(tree)
                    if isinstance(fn, ast.AsyncFunctionDef)
                    and fn.name == "_fetch_owned_attachment"]
        # Since WS-65 SM-2 the predicate comes from the one seam, so the
        # body calls ``mailbox_predicate`` and holds no ``user_id`` literal.
        assert (any(_OWNER_PREDICATE.search(s) for s in _strings(helper))
                or "mailbox_predicate" in _called_names(helper)), (
            "_fetch_owned_attachment lost its owner predicate, and two "
            "routes trust it as an owner proof"
        )
        routes = {name: proof for name, proof in handlers_of(
            path.read_text(encoding="utf-8-sig"))}
        assert routes.get("download_attachment") is True
        assert routes.get("attachment_text") is True

    def test_the_first_block_of_each_drafter_proves_ownership_itself(self):
        """``draft_reply_smart`` and ``compose_assist`` are exempt above, because
        the first block of each one holds the proof. So it must stay there."""
        tree = ast.parse((_EMAIL / "automation" / "drafting.py").read_text(
            encoding="utf-8-sig"))
        blocks = {fn.name: _called_names(fn) for fn in ast.walk(tree)
                  if isinstance(fn, ast.AsyncFunctionDef)
                  and fn.name in ("_draft_reply_context", "block_1")}
        assert len(blocks) == 2
        for name, called in blocks.items():
            assert "_assert_account_owner" in called, name

    def test_the_read_of_an_undo_proves_ownership_itself(self):
        """``undo_execution`` is exempt above, because this read holds the
        proof, and the route reads the run with nothing else."""
        tree = ast.parse((_EMAIL / "automation" / "runner.py").read_text(
            encoding="utf-8-sig"))
        found = {fn.name: _called_names(fn) for fn in ast.walk(tree)
                 if isinstance(fn, ast.AsyncFunctionDef)}
        assert "mailbox_predicate" in found["_applied_execution"]
        assert "_applied_execution" in found["undo_execution"]
        assert "execute" not in found["undo_execution"]

    def test_the_signature_writer_proves_mailbox_access_itself(self):
        """WS-17 SG-3a (§23.4, §23.3.10). The read and the write of the
        signature row of one mailbox each call ``_assert_account_owner`` in
        their own body. They are NOT exempt: the row is keyed by the mailbox.
        Only a member who may send from it may read it, and only a member who
        may manage it may change it (``shared_mailbox.md`` §4.3)."""
        path = _EMAIL / "signature_settings.py"
        routes = dict(handlers_of(path.read_text(encoding="utf-8-sig")))
        assert routes == {"get_signature_settings": True,
                          "put_signature_settings": True,
                          "fix_signature_images": True}
        assert not set(routes) & set(OWNER_SCOPE_EXEMPT)


class TestTheHandlerScanCanFail:
    """Synthetic sources. Each proves that a check still goes red."""

    _LEAK = (
        "@router.get('/leak')\n"
        "async def leak(account_id: str, user=None):\n"
        "    return await db.execute(text(\n"
        "        'SELECT subject FROM email_messages WHERE account_id = :aid'),\n"
        "        {'aid': account_id})\n"
    )

    def test_a_handler_that_reads_email_messages_with_no_proof_fails(self):
        found = handlers_of(self._LEAK)
        assert found == [("leak", False)]
        assert unproven_violations(found, OWNER_SCOPE_EXEMPT) == ["leak"]

    @pytest.mark.parametrize("proof", [
        "    q = 'SELECT 1 FROM email_accounts WHERE id = :a AND user_id = :uid'\n",
        "    frag = _account_scope(None, params)\n",
        "    await _assert_account_owner(db, account_id, user.email)\n",
        "    async with provider_session(db, user.email, account_id=a) as s:\n"
        "        pass\n",
        "    p, s, _ = await _provider_for_account(db, account_id, user.email)\n",
    ])
    def test_each_kind_of_proof_passes(self, proof):
        src = self._LEAK.replace("    return", proof + "    return", 1)
        assert handlers_of(src) == [("leak", True)]

    def test_the_loader_of_a_background_job_is_not_a_proof(self):
        """``_provider_for_account_any`` has no owner predicate."""
        src = self._LEAK.replace(
            "    return", "    p = await _provider_for_account_any(db, account_id)\n    return", 1)
        assert handlers_of(src) == [("leak", False)]

    def test_a_comment_is_not_a_proof(self):
        src = self._LEAK.replace(
            "    return", "    # _assert_account_owner(db, a, u)\n    return", 1)
        assert handlers_of(src) == [("leak", False)]

    def test_a_stale_entry_fails(self):
        found = [("real", True)]
        assert stale_exemptions(found, {"gone": "x" * 30, "real": "y" * 30}) \
            == ["gone", "real"]

    def test_an_entry_with_no_reason_fails(self):
        assert reasonless({"a": "", "b": "   ", "c": "too short"}) == ["a", "b", "c"]


# ── List 2 ──────────────────────────────────────────────────────────────────


class TestEveryOutsideReaderIsListed:

    def test_the_child_tables_come_from_the_migrations(self, tables):
        assert {"email_messages", "email_thread_status", "email_senders",
                "email_attachments"} <= tables
        assert "email_accounts" not in tables

    def test_every_outside_reader_has_an_entry(self, readers):
        missing = uncovered_readers(readers, OUTSIDE_EMAIL_READERS)
        assert not missing, (
            "these modules outside routes/email read an email child table "
            f"and have no OUTSIDE_EMAIL_READERS entry: "
            f"{ {m: sorted(readers[m]) for m in missing} }"
        )

    def test_no_reader_entry_is_stale(self, readers):
        stale = stale_readers(readers, OUTSIDE_EMAIL_READERS)
        assert not stale, (
            f"these OUTSIDE_EMAIL_READERS entries match no module. Delete them: "
            f"{stale}"
        )

    def test_every_reader_entry_has_a_reason(self):
        assert not reasonless(OUTSIDE_EMAIL_READERS)


class TestTheReaderScanCanFail:

    def test_a_new_module_that_reads_a_child_table_fails(self, tables, readers):
        src = ("from sqlalchemy import text\n"
               "Q = text('SELECT count(*) FROM email_thread_status "
               "WHERE account_id = :aid')\n")
        assert reads_child_table(src, tables) == {"email_thread_status"}
        synthetic = {**readers,
                     "apps/services/gateway/gateway/routes/new/leak.py":
                     {"email_thread_status"}}
        assert uncovered_readers(synthetic, OUTSIDE_EMAIL_READERS) == [
            "apps/services/gateway/gateway/routes/new/leak.py"]

    def test_a_package_entry_covers_its_modules_only(self):
        entries = {"apps/x/pkg/": "a reason that is long enough"}
        assert uncovered_readers(
            {"apps/x/pkg/a.py": {"email_messages"},
             "apps/x/pkgother/b.py": {"email_messages"}}, entries,
        ) == ["apps/x/pkgother/b.py"]

    def test_a_module_that_names_no_table_is_not_a_reader(self, tables):
        assert reads_child_table(
            "from email_ingestion.inbound import start\n"
            "X = 'SELECT 1 FROM email_accounts'\n", tables) == set()
