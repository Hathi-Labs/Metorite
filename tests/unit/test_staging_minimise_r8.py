"""The staging copy holds the allowlisted organizations, and nothing else.

WS-38 T-9, ``project-docs/specs/staging_and_daily_release.md`` §3 and §5.10.
``infra/staging/minimise.sql`` runs on a restore of the production dump, on the
production box, before the copy travels to the staging box.

R8: this runs the real file with ``psql`` against a production-SHAPED database:
the whole ladder plus the four H3 phases, which is where the
``organization_id`` columns of production come from. Each test works on its
own clone (``CREATE DATABASE … TEMPLATE``), because the file deletes.

What it fences:

1. A customer that is not on the list leaves no row in any org-scoped table.
2. The kept organization keeps its rows.
3. An identity survives only for a member of a kept organization.
4. It refuses, and changes nothing, on an unknown or empty slug list.
5. It refuses a new table that has no ``organization_id`` and no rule.
6. It refuses a credential-shaped column that still holds a value.
7. It leaves no web push subscription, no plugin auth and no hash of a
   WhatsApp link or reply code, and it closes each open WhatsApp act
   (LD-8c). Step 6 also matches ``p256dh``, ``auth`` (the whole name only),
   ``code_hash``, ``encryption_key`` and ``token`` (a part of a name).
8. It leaves no message, no import and no reader of a team chat (TC-2a).
9. It leaves no company details, which hold a bank account (OI-6a).
10. It leaves no change log of the projects, so a token in the text of a project
    does not stop the export (LOG-3).
11. Each credential-shaped column of the whole schema has a rule, so a new one
    fails here and not on the production box at night (task 7111).
12. It leaves no web address of a workflow, and the workflow still opens
    (task 7502).
"""

from __future__ import annotations

import itertools
import json
import pathlib
import re
import subprocess
import uuid

import pytest
from sqlalchemy import create_engine, text

from tests.unit.test_h3_rls_promotion_rehearsal import _DB_GATE, promoted  # noqa: F401

pytestmark = _DB_GATE

_ROOT = pathlib.Path(__file__).resolve().parents[2]
_SQL = _ROOT / "infra/staging/minimise.sql"
_n = itertools.count()


@pytest.fixture
def clone(promoted):  # noqa: F811
    """A throwaway copy of the promoted database, as a superuser engine."""
    base = promoted.admin_engine.url
    name = f"{base.database}_mz{next(_n)}"
    promoted.admin_engine.dispose()
    maint = create_engine(base.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with maint.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))
        # A template must have no session. The fixture's own pool is disposed
        # above, and a straggler (a previous clone's engine) is ended here.
        c.execute(text(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = :d AND pid <> pg_backend_pid()"), {"d": base.database})
        c.execute(text(f'CREATE DATABASE "{name}" TEMPLATE "{base.database}"'))
    eng = create_engine(base.set(database=name))
    eng.dsn = base.set(database=name).render_as_string(hide_password=False).replace("+psycopg", "")
    eng.org_a, eng.org_b = promoted.org_a, promoted.org_b
    try:
        _skip_without_replica_mode(eng)
        yield eng
    finally:
        eng.dispose()
        with maint.connect() as c:
            c.execute(text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = :d AND pid <> pg_backend_pid()"), {"d": name})
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))
        maint.dispose()


def _skip_without_replica_mode(eng) -> None:
    """minimise.sql runs as a superuser on the production box, and it sets
    ``session_replication_role``. A platform with no superuser (Cloud SQL)
    refuses that, so the file cannot run there. A superuser always may, so CI
    never skips here. The same check as ``test_triggers_off_r8.py``."""
    with eng.connect() as c:
        may_set = c.execute(text(
            "SELECT has_parameter_privilege(current_user, 'session_replication_role', "
            "'SET')")).scalar_one()
    if not may_set:
        pytest.skip(
            "the admin lacks the SET privilege on session_replication_role (no superuser, "
            "as on Cloud SQL), and minimise.sql needs it"
        )


def _run(eng, slugs: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["psql", eng.dsn, "-X", "-q", "-v", "ON_ERROR_STOP=1", "-v", f"keep_slugs={slugs}",
         "-f", str(_SQL)],
        capture_output=True, text=True, timeout=300,
    )


def _org_rows(eng, org: str) -> int:
    """Rows of ``org`` across every org-scoped public table."""
    with eng.connect() as c:
        tables = c.execute(text(
            "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = 'public' AND c.relkind IN ('r','p') AND NOT c.relispartition "
            "AND EXISTS (SELECT 1 FROM pg_attribute a WHERE a.attrelid = c.oid "
            "AND a.attname = 'organization_id' AND NOT a.attisdropped)")).scalars().all()
        return sum(
            c.execute(text(f'SELECT count(*) FROM public."{t}" WHERE organization_id = :o'),
                      {"o": org}).scalar_one()
            for t in tables
        )


def _orgs(eng) -> set[str]:
    with eng.connect() as c:
        return set(c.execute(text("SELECT slug FROM organization")).scalars())


def test_only_the_kept_organization_remains(clone) -> None:
    before_a, before_b = _org_rows(clone, clone.org_a), _org_rows(clone, clone.org_b)
    assert before_a > 0 and before_b > 0, "the fixture seeds rows for both organizations"
    res = _run(clone, "h3rls-a")
    assert res.returncode == 0, res.stdout + res.stderr
    assert _orgs(clone) == {"h3rls-a"}
    assert _org_rows(clone, clone.org_b) == 0, "a customer not on the list left rows behind"
    assert _org_rows(clone, clone.org_a) == before_a, "a kept organization lost rows"
    assert "kept h3rls-a" in res.stdout


def test_an_identity_survives_only_for_a_kept_member(clone) -> None:
    keep_id, drop_id = str(uuid.uuid4()), str(uuid.uuid4())
    with clone.begin() as c:
        c.execute(text("INSERT INTO user_identity (id, email) VALUES (:k, :ke), (:d, :de)"),
                  {"k": keep_id, "ke": "owner@h3rls.test", "d": drop_id, "de": "gone@other.test"})
    res = _run(clone, "h3rls-a")
    assert res.returncode == 0, res.stdout + res.stderr
    with clone.connect() as c:
        left = set(c.execute(text("SELECT email FROM user_identity")).scalars())
    assert "owner@h3rls.test" in left, "the kept organization's member lost the identity"
    assert "gone@other.test" not in left


@pytest.mark.parametrize("slugs", ["h3rls-a,no-such-org", "", "nope"],
                         ids=["one-unknown", "empty", "all-unknown"])
def test_a_bad_slug_list_refuses_and_changes_nothing(clone, slugs: str) -> None:
    before, orgs = _org_rows(clone, clone.org_b), _orgs(clone)
    res = _run(clone, slugs)
    assert res.returncode != 0
    assert _orgs(clone) == orgs
    assert _org_rows(clone, clone.org_b) == before


def test_an_unclassified_table_refuses(clone) -> None:
    with clone.begin() as c:
        c.execute(text("CREATE TABLE public.zz_new_global (id int, note text)"))
    orgs = _orgs(clone)
    res = _run(clone, "h3rls-a")
    assert res.returncode != 0
    assert "zz_new_global" in res.stderr
    assert _orgs(clone) == orgs, "the refusal must roll everything back"


def test_a_credential_left_behind_refuses(clone) -> None:
    with clone.begin() as c:
        c.execute(text("CREATE TABLE public.zz_cred (organization_id uuid, api_key text)"))
        c.execute(text("INSERT INTO public.zz_cred VALUES (:o, 'sk-live-x')"), {"o": clone.org_a})
    orgs = _orgs(clone)
    res = _run(clone, "h3rls-a")
    assert res.returncode != 0
    assert "zz_cred.api_key" in res.stderr
    assert _orgs(clone) == orgs


def test_the_named_credentials_are_blanked(clone) -> None:
    """Every credential column the file names exists on the production shape.
    A rename would turn its UPDATE into an error, so this also catches drift."""
    res = _run(clone, "h3rls-a")
    assert res.returncode == 0, res.stdout + res.stderr
    with clone.connect() as c:
        for table in ("agent_token", "provider_keys", "agent_client", "auth_email_otp_token",
                      "email_detached_purges", "failure_fingerprints", "failure_daily",
                      "failure_config", "sandbox_capabilities", "connector_pairing",
                      "connector_link_credential"):
            assert c.execute(text(f"SELECT count(*) FROM public.{table}")).scalar_one() == 0, table


def test_the_assistant_profile_is_blanked(clone) -> None:
    """WS-63 PZ-9 (``personalization.md`` §7 point 5): the member's profile
    is their own words, and no copy holds it. The row and its other columns
    stay. Mutation: drop the UPDATE in ``minimise.sql``."""
    with clone.begin() as c:
        c.execute(text(
            "INSERT INTO user_settings (organization_id, user_id, assistant_profile, "
            "number_system) VALUES (:o, 'pz9@h3rls.test', "
            "CAST(:p AS jsonb), 'international')"),
            {"o": clone.org_a, "p": '{"v": 1, "facts": [{"id": "f1", "text": "x"}]}'})
    res = _run(clone, "h3rls-a")
    assert res.returncode == 0, res.stdout + res.stderr
    with clone.connect() as c:
        row = c.execute(text(
            "SELECT assistant_profile, number_system FROM user_settings "
            "WHERE user_id = 'pz9@h3rls.test'")).one()
    assert row == (None, "international")


def test_the_company_details_are_deleted(clone) -> None:
    """OI-6a (task 7092): the details hold a bank account, and no copy holds it.
    Each other setting of the organization stays. Mutation: drop the DELETE in
    ``minimise.sql``."""
    account = "99887766554433"
    with clone.begin() as c:
        for key, value in (("document_details", {"payment": {"account_number": account}}),
                           ("oi6a-other", {"a": 1})):
            c.execute(text(
                "INSERT INTO org_settings (organization_id, key, value, updated_by) "
                "VALUES (:o, :k, CAST(:v AS jsonb), 'a@h3rls.test')"),
                {"o": clone.org_a, "k": key, "v": json.dumps(value)})
    res = _run(clone, "h3rls-a")
    assert res.returncode == 0, res.stdout + res.stderr
    with clone.connect() as c:
        left = dict(c.execute(text("SELECT key, value::text FROM org_settings")).all())
    assert "oi6a-other" in left, "the organization lost another setting"
    assert "document_details" not in left
    assert not any(account in value for value in left.values())


def test_a_chat_summary_is_blanked(clone) -> None:
    """WS-63 PZ-35 (``personalization.md`` §15.5): the summary of a chat is
    the member's own words, shortened, and no copy holds it. The chat row
    and its other columns stay. Mutation: drop the UPDATE in ``minimise.sql``."""
    with clone.begin() as c:
        c.execute(text(
            "INSERT INTO chat_session (id, user_id, agent_name, title, last_preview, "
            "message_count, created_at, updated_at, visibility, organization_id, member_summary) "
            "VALUES ('pz35-keep', 'pz35@h3rls.test', 'orchestrator', 'Q3 deck', 'Sure.', 7, now(), now(), "
            "'private', :o, CAST(:s AS jsonb))"),
            {"o": clone.org_a, "s": '{"v": 1, "text": "Planned the Q3 deck."}'})
    res = _run(clone, "h3rls-a")
    assert res.returncode == 0, res.stdout + res.stderr
    with clone.connect() as c:
        row = c.execute(text(
            "SELECT member_summary, title FROM chat_session WHERE id = 'pz35-keep'")).one()
    assert row == (None, "Q3 deck")


def test_a_varchar_credential_refuses(clone) -> None:
    """format_type prints `character varying(255)`, so a type-name match missed it."""
    with clone.begin() as c:
        c.execute(text("CREATE TABLE public.zz_v (organization_id uuid, foo_secret varchar(255))"))
        c.execute(text("INSERT INTO public.zz_v VALUES (:o, 's3cr3t')"), {"o": clone.org_a})
    res = _run(clone, "h3rls-a")
    assert res.returncode != 0
    assert "zz_v.foo_secret" in res.stderr


def test_the_legacy_mcp_auth_is_blanked(clone) -> None:
    """mcp_servers.headers and env_vars hold PLAINTEXT auth until a server moves
    to the encrypted registry. A verifier proved they left production."""
    with clone.begin() as c:
        c.execute(text(
            "INSERT INTO mcp_servers (name, label, organization_id, url, headers, env_vars) "
            "VALUES ('zz', 'zz', :o, 'https://mcp.example.test', '{\"Authorization\": \"Bearer sk-live-abcdefghijklmnop\"}', "
            "'{\"API\": \"k\"}')"), {"o": clone.org_a})
    res = _run(clone, "h3rls-a")
    assert res.returncode == 0, res.stdout + res.stderr
    with clone.connect() as c:
        row = c.execute(text("SELECT headers::text, env_vars::text FROM mcp_servers "
                             "WHERE name = 'zz'")).one()
    assert row == ("{}", "{}")


def test_the_mcp_server_urls_are_blanked(clone) -> None:
    """INT-SEC-1 release 2 (task 5356). An MCP server URL can hold a key, such
    as a Zoho key in the path. So no URL of an MCP row leaves: not
    ``provider_meta.url``, not the OAuth ``resource`` and not the old
    ``mcp_servers.url``. A row of another provider keeps its ``url`` key.
    Mutation: drop either UPDATE in ``minimise.sql``, and the asserts go red."""
    key = "SENTINELmz5356pathkeyABCDEF0123456"
    url = f"https://zz.zohomcp.test/mcp/{key}/message"
    with clone.begin() as c:
        c.execute(text(
            "INSERT INTO mcp_servers (name, label, organization_id, url) "
            "VALUES ('zz5356', 'zz', :o, :u)"), {"o": clone.org_a, "u": url})
        for provider in ("mcp:zz5356", "other:zz5356"):
            c.execute(text(
                "INSERT INTO integration_connections (organization_id, provider, "
                "owning_app, scope_kind, status, provider_meta) VALUES (:o, :p, "
                "'integrations', 'org', 'connected', CAST(:m AS jsonb))"),
                {"o": clone.org_a, "p": provider,
                 "m": json.dumps({"url": url, "resource": url, "label": "zz"})})
    res = _run(clone, "h3rls-a")
    assert res.returncode == 0, res.stdout + res.stderr
    with clone.connect() as c:
        assert c.execute(text(
            "SELECT url FROM mcp_servers WHERE name = 'zz5356'")).scalar_one() == ""
        metas = dict(c.execute(text(
            "SELECT provider, provider_meta::text FROM integration_connections "
            "WHERE provider IN ('mcp:zz5356', 'other:zz5356')")).all())
    assert key not in metas["mcp:zz5356"]
    assert json.loads(metas["mcp:zz5356"]) == {"label": "zz"}
    assert key in metas["other:zz5356"], "a row of another provider lost its meta"


def test_the_push_subscriptions_are_emptied(clone) -> None:
    """LD-8c. A subscription holds the endpoint of a real device and its two
    keys. No row may leave, in a kept organization too. Mutation: drop the
    TRUNCATE in ``minimise.sql``, and step 6 refuses on ``p256dh``."""
    with clone.begin() as c:
        c.execute(text(
            "INSERT INTO push_subscriptions (organization_id, member_email, endpoint, "
            "p256dh, auth) VALUES (:o, 'push@h3rls.test', "
            "'https://push.example.test/ld8c-1', 'BLd8cPublicKey', 'ld8cAuthSecret')"),
            {"o": clone.org_a})
    res = _run(clone, "h3rls-a")
    assert res.returncode == 0, res.stdout + res.stderr
    with clone.connect() as c:
        assert c.execute(text("SELECT count(*) FROM push_subscriptions")).scalar_one() == 0


def test_the_team_chats_are_emptied(clone) -> None:
    """TC-2a (task 6036) and TC-WA-1 (task 4485). The copy goes to a
    developer's PC, and only the people whom an admin named may read a group. So no message leaves, in a
    kept organization too. The channel row stays. Mutation: drop one DELETE
    in ``minimise.sql``, and its count reads 1."""
    tables = ("team_channel_messages", "team_channel_imports", "team_channel_readers",
              "team_channel_insights", "team_channel_insight_marks",
              "team_channel_forgotten_senders", "team_channel_gaps", "team_chat_wa_links",
              "team_chat_wa_devices", "team_channel_files", "team_channel_file_drops",
              "team_channel_tags", "team_channel_answers",
              "team_channel_participants", "team_chat_member_matches")
    with clone.begin() as c:
        cid = c.execute(text(
            "INSERT INTO team_channels (organization_id, kind, provider_id, title, created_by) "
            "VALUES (:o, 'whatsapp_group', 'import:tc2a', 'Sales', 'a@h3rls.test') RETURNING id"),
            {"o": clone.org_a}).scalar_one()
        seed = {"o": clone.org_a, "c": cid}
        c.execute(text(
            "INSERT INTO team_channel_messages (organization_id, channel_id, source, "
            "source_key, sent_at, kind, body) VALUES (:o, :c, 'export', 'k1', now(), 'text', "
            "'a private word')"), seed)
        c.execute(text(
            "INSERT INTO team_channel_imports (organization_id, channel_id, imported_by, tz) "
            "VALUES (:o, :c, 'a@h3rls.test', 'UTC')"), seed)
        c.execute(text(
            "INSERT INTO team_channel_readers (organization_id, channel_id, user_id, added_by) "
            "SELECT :o, :c, id, 'a@h3rls.test' FROM app_user WHERE organization_id = :o LIMIT 1"),
            seed)
        c.execute(text(
            "INSERT INTO team_channel_insights (organization_id, channel_id, message_id, kind, "
            "label) SELECT organization_id, channel_id, id, 'promise', 'a private label' "
            "FROM team_channel_messages WHERE channel_id = :c"), seed)
        c.execute(text(
            "INSERT INTO team_channel_insight_marks (organization_id, insight_id, user_id, "
            "state) SELECT i.organization_id, i.id, r.user_id, 'not_needed' "
            "FROM team_channel_insights i JOIN team_channel_readers r "
            "ON r.channel_id = i.channel_id WHERE i.channel_id = :c"), seed)
        # FO-71b (task 6168): the message tags Mira.
        c.execute(text(
            "INSERT INTO team_channel_tags (organization_id, channel_id, message_id, how) "
            "SELECT organization_id, channel_id, id, 'mention' FROM team_channel_messages "
            "WHERE channel_id = :c"), seed)
        # FO-71b part 3 (task 6751): Mira answered it.
        c.execute(text(
            "INSERT INTO team_channel_answers (organization_id, channel_id, message_id, "
            "message_key, answer_key) SELECT organization_id, channel_id, id, source_key, "
            "'3EB00123456789ABCDEF01' FROM team_channel_messages "
            "WHERE channel_id = :c LIMIT 1"), seed)
        # FO-77 (task 5110): a person of the group, and one that an admin matched.
        c.execute(text(
            "INSERT INTO team_channel_participants (organization_id, channel_id, address_kind, "
            "address, source) VALUES (:o, :c, 'wa_id', '919800000001', 'list')"), seed)
        c.execute(text(
            "INSERT INTO team_chat_member_matches (organization_id, lid, "
            "user_id) SELECT :o, '300000000000002@lid', id FROM app_user "
            "WHERE organization_id = :o LIMIT 1"), seed)
        # TC-L3 (task 6163): the hash of a person whose messages an admin removed.
        c.execute(text(
            "INSERT INTO team_channel_forgotten_senders (organization_id, channel_id, "
            "sender_hash) VALUES (:o, :c, repeat('b', 64))"), seed)
        # TC-WA-1 (task 4485): the device of the org, a link and a hole.
        c.execute(text(
            "INSERT INTO team_chat_wa_devices (organization_id, state, device_jid) "
            "VALUES (:o, 'connected', '15550000001:1@s.whatsapp.net')"), seed)
        c.execute(text(
            "INSERT INTO team_chat_wa_links (organization_id, channel_id, group_jid, "
            "notice_confirmed_at) VALUES (:o, :c, '120363000000000001@g.us', now())"), seed)
        c.execute(text(
            "INSERT INTO team_channel_gaps (organization_id, channel_id, reason, from_at, "
            "to_at) VALUES (:o, :c, 'offline', now(), now())"), seed)
        # FILES-1a (task 6748): a photo in the object store, and the key of one that went.
        c.execute(text(
            "INSERT INTO team_channel_files (organization_id, channel_id, message_id, state, "
            "kind, mime, size_bytes, sha256, object_key) SELECT organization_id, channel_id, id, "
            "'stored', 'image', 'image/png', 9, repeat('c', 64), "
            "organization_id || '/team-chats/' || repeat('d', 32) "
            "FROM team_channel_messages WHERE channel_id = :c"), seed)
        c.execute(text(
            "INSERT INTO team_channel_file_drops (organization_id, object_key) "
            "VALUES (:o, 'k')"), seed)
        for table in tables:
            assert c.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 1, table
    res = _run(clone, "h3rls-a")
    assert res.returncode == 0, res.stdout + res.stderr
    with clone.connect() as c:
        left = {t: c.execute(text(f"SELECT count(*) FROM {t}")).scalar_one() for t in tables}
        assert left == dict.fromkeys(tables, 0), left
        assert c.execute(text("SELECT count(*) FROM team_channels")).scalar_one() == 1


def test_the_plugin_auth_and_the_code_hashes_are_blanked(clone) -> None:
    """LD-8c. ``plugins.auth_config`` is NOT NULL, so it becomes ``{}``. The
    install route (``gateway/routes/integrations.py``) writes manifest.auth
    to ``auth_config`` and the whole manifest to ``manifest``, so the seed
    puts the same auth object in both, and the ``auth`` key must go from
    ``manifest`` too. ``whatsapp_member_links.code_hash`` becomes ``''``,
    because a pending row must hold a hash.
    ``whatsapp_pending_acts.confirm_code_hash`` becomes NULL, because its
    CHECK takes NULL or 64 hex characters only. Each row stays. Mutation:
    drop one SET. A plugin assertion fails, or step 6 refuses on a code
    hash."""
    code_hash = "a" * 64
    auth = {"type": "service_http", "authorization_type": "bearer",
            "verification_tokens": {"openai": "plain-plugin-key"}}
    manifest = {"schema_version": "v1", "name_for_model": "ld8c", "auth": auth,
                "api": {"type": "openapi", "url": "https://plugin.example.test/openapi.yaml"}}
    with clone.begin() as c:
        c.execute(text(
            "INSERT INTO plugins (organization_id, name, label, manifest_url, auth_type, "
            "auth_config, manifest) VALUES (:o, 'ld8c-plugin', 'LD-8c', "
            "'https://plugin.example.test/ai-plugin.json', 'service_http', "
            "CAST(:a AS jsonb), CAST(:m AS jsonb))"),
            {"o": clone.org_a, "a": json.dumps(auth), "m": json.dumps(manifest)})
        link = c.execute(text(
            "INSERT INTO whatsapp_member_links (organization_id, member_email, status, "
            "code_hash, code_expires_at) VALUES (:o, 'wa@h3rls.test', 'pending', :h, "
            "now() + interval '15 minutes') RETURNING id"),
            {"o": clone.org_a, "h": code_hash}).scalar_one()
        c.execute(text("INSERT INTO chat_session (id, organization_id) VALUES ('ld8c-chat', :o)"),
                  {"o": clone.org_a})
        c.execute(text(
            "INSERT INTO whatsapp_pending_acts (organization_id, member_email, wa_id, "
            "chat_session_id, link_id, tool_name, arguments, card_text, expires_at, "
            "confirm_code_hash) VALUES (:o, 'wa@h3rls.test', '919900000001', 'ld8c-chat', "
            ":l, 'send_email', CAST('{}' AS jsonb), 'Send it?', now() + interval '1 hour', :h)"),
            {"o": clone.org_a, "l": link, "h": code_hash})
    res = _run(clone, "h3rls-a")
    assert res.returncode == 0, res.stdout + res.stderr
    with clone.connect() as c:
        plugin = c.execute(text(
            "SELECT auth_config::text, manifest FROM plugins WHERE name = 'ld8c-plugin'")).one()
        link_row = c.execute(text(
            "SELECT code_hash, status FROM whatsapp_member_links WHERE id = :l"),
            {"l": link}).one()
        act_hash = c.execute(text(
            "SELECT confirm_code_hash FROM whatsapp_pending_acts WHERE link_id = :l"),
            {"l": link}).scalar_one()
    assert plugin[0] == "{}", plugin[0]
    assert "auth" not in plugin[1], plugin[1]
    assert "plain-plugin-key" not in json.dumps(plugin[1]), plugin[1]
    # The rest of the manifest stays: only the auth goes.
    assert plugin[1] == {k: v for k, v in manifest.items() if k != "auth"}, plugin[1]
    assert tuple(link_row) == ("", "pending"), link_row
    assert act_hash is None, act_hash


def test_each_open_whatsapp_act_closes(clone) -> None:
    """LD-8c, review finding 3. A NULL ``confirm_code_hash`` turns an email
    act into one that a plain Confirm answers. So a ``pending`` or
    ``running`` act becomes ``expired``, a closed state of 242, and a closed
    act keeps its state. Mutation: drop the ``state`` SET, and the pending
    act stays open."""
    code_hash = "b" * 64
    with clone.begin() as c:
        link = c.execute(text(
            "INSERT INTO whatsapp_member_links (organization_id, member_email, status, "
            "code_hash, code_expires_at) VALUES (:o, 'acts@h3rls.test', 'pending', :h, "
            "now() + interval '15 minutes') RETURNING id"),
            {"o": clone.org_a, "h": code_hash}).scalar_one()
        c.execute(text("INSERT INTO chat_session (id, organization_id) VALUES ('ld8c-acts', :o)"),
                  {"o": clone.org_a})
        for state in ("pending", "running", "done", "cancelled"):
            c.execute(text(
                "INSERT INTO whatsapp_pending_acts (organization_id, member_email, wa_id, "
                "chat_session_id, link_id, tool_name, arguments, card_text, state, "
                "offered_at, offered_wamid, expires_at, confirm_code_hash) VALUES (:o, "
                "'acts@h3rls.test', '919900000002', 'ld8c-acts', :l, 'send_email', "
                "CAST('{}' AS jsonb), :card, :s, now(), :w, now() + interval '1 hour', :h)"),
                {"o": clone.org_a, "l": link, "card": f"act {state}", "s": state,
                 "w": f"wamid.ld8c.{state}", "h": code_hash})
    res = _run(clone, "h3rls-a")
    assert res.returncode == 0, res.stdout + res.stderr
    with clone.connect() as c:
        rows = dict(c.execute(text(
            "SELECT card_text, state FROM whatsapp_pending_acts WHERE link_id = :l"),
            {"l": link}).all())
        hashes = c.execute(text(
            "SELECT count(*) FROM whatsapp_pending_acts WHERE confirm_code_hash IS NOT NULL")
        ).scalar_one()
    assert rows == {"act pending": "expired", "act running": "expired",
                    "act done": "done", "act cancelled": "cancelled"}, rows
    assert hashes == 0


def test_the_file_of_a_message_to_the_bot_is_blanked(clone) -> None:
    """FILES-5a. The name of a file and the media id never leave. The row stays."""
    with clone.begin() as c:
        c.execute(text(
            "INSERT INTO whatsapp_bot_messages (organization_id, member_email, wa_id, wamid, "
            "media) VALUES (:o, 'f@h3rls.test', '919900000003', 'wamid.files5a', "
            "CAST('{\"id\": \"1\", \"name\": \"pay.pdf\"}' AS jsonb))"), {"o": clone.org_a})
    res = _run(clone, "h3rls-a")
    assert res.returncode == 0, res.stdout + res.stderr
    with clone.connect() as c:
        assert c.execute(text("SELECT media FROM whatsapp_bot_messages "
                              "WHERE wamid = 'wamid.files5a'")).all() == [(None,)]


@pytest.mark.parametrize("column", ["p256dh", "auth", "reset_code_hash"])
def test_a_push_key_or_a_code_hash_left_behind_refuses(clone, column: str) -> None:
    """LD-8c: step 6 matches the three new names. A new column of that name
    fails the export until it is blanked above."""
    with clone.begin() as c:
        c.execute(text(f"CREATE TABLE public.zz_k (organization_id uuid, {column} text)"))
        c.execute(text("INSERT INTO public.zz_k VALUES (:o, 'held')"), {"o": clone.org_a})
    res = _run(clone, "h3rls-a")
    assert res.returncode != 0
    assert f"zz_k.{column}" in res.stderr


@pytest.mark.parametrize("column", [
    "access_token", "auth_token", "id_token", "bot_token", "encryption_key"])
def test_a_token_or_a_key_left_behind_refuses(clone, column: str) -> None:
    """LD-8c, review finding 4. Step 6 matches ``token`` as a part of a name,
    and ``encryption_key``. Before, only four token names matched, so an
    ``access_token`` with a value left in the copy. Mutation: put the four
    token names back in place of ``token``, and the token cases fail."""
    with clone.begin() as c:
        c.execute(text(f"CREATE TABLE public.zz_t (organization_id uuid, {column} text)"))
        c.execute(text("INSERT INTO public.zz_t VALUES (:o, 'ya29.held-value')"),
                  {"o": clone.org_a})
    res = _run(clone, "h3rls-a")
    assert res.returncode != 0
    assert f"zz_t.{column}" in res.stderr


def test_a_name_that_only_starts_with_auth_passes(clone) -> None:
    """``^auth$`` is a whole name. ``author`` and ``auth_type`` hold no key,
    so a value in them must not stop the export."""
    with clone.begin() as c:
        c.execute(text(
            "CREATE TABLE public.zz_a (organization_id uuid, author text, auth_type text)"))
        c.execute(text("INSERT INTO public.zz_a VALUES (:o, 'Ada', 'oauth2')"),
                  {"o": clone.org_a})
    res = _run(clone, "h3rls-a")
    assert res.returncode == 0, res.stdout + res.stderr


@pytest.mark.parametrize("value", [
    '{"auth": "Bearer abcdefghijklmnopqrstu"}', '{"k": "sk-ABCDEFGHIJKLMNOPQRSTUVWX"}',
    '{"k": "ghp_ABCDEFGHIJKLMNOPQRSTUV"}', '{"k": "AKIAABCDEFGHIJKLMNOP"}',
    '{"k": "-----BEGIN RSA PRIVATE KEY-----"}'],
    ids=["bearer", "sk", "github", "aws", "pem"])
def test_a_token_shaped_json_value_refuses(clone, value: str) -> None:
    with clone.begin() as c:
        c.execute(text("CREATE TABLE public.zz_j (organization_id uuid, meta jsonb)"))
        c.execute(text("INSERT INTO public.zz_j VALUES (:o, CAST(:v AS jsonb))"),
                  {"o": clone.org_a, "v": value})
    res = _run(clone, "h3rls-a")
    assert res.returncode != 0
    assert "zz_j.meta" in res.stderr


@pytest.mark.parametrize("body,refused", [
    ("const key = 'ghp_ABCDEFGHIJKLMNOPQRSTUV'", True), ("const key = process.env.KEY", False)],
    ids=["token", "plain"])
def test_a_token_in_a_studio_file_text_refuses(clone, body: str, refused: bool) -> None:
    """STU-CAP-3 (task 7361). The code of a full revision is JSON, so step 7 reads it. The
    texts of a reference row are in a TEXT column, and step 7 must read that one too.
    Mutation: take ``studio_draft_blobs`` out of step 7 -> "token" is red."""
    with clone.begin() as c:
        app = c.execute(text(
            "INSERT INTO apps (organization_id, slug, name, owner_email, workspace_path, format,"
            " manifest) VALUES (CAST(:o AS uuid), 'blobs', 'X', 'x@h3rls.test', '', 'manifest',"
            " CAST(:m AS jsonb)) RETURNING id"),
            {"o": clone.org_a, "m": '{"studio": 1}'}).scalar_one()
        c.execute(text(
            "INSERT INTO studio_draft_blobs (organization_id, app_id, sha256, body)"
            " VALUES (CAST(:o AS uuid), :a, :s, :b)"),
            {"o": clone.org_a, "a": app, "s": "a" * 64, "b": body})
    orgs = _orgs(clone)
    res = _run(clone, "h3rls-a")
    assert (res.returncode != 0) is refused, res.stdout + res.stderr
    if refused:
        assert "studio_draft_blobs.body" in res.stderr and "ghp_" not in res.stderr
        assert _orgs(clone) == orgs


def test_the_change_log_is_empty_and_its_token_does_not_stop_the_export(clone) -> None:
    """LOG-3 (``project_management_app.md`` §3.8a.6). The text of a project is not
    JSON, so step 7 lets it pass. The log holds the same text as JSON. Mutation:
    remove both TRUNCATE lines -> step 7 names ``pm_change_log.after`` -> red."""
    token = "ghp_" + "A1b2C3d4E5" * 3
    with clone.begin() as c:
        c.execute(text(
            "INSERT INTO pm_projects (name, description, created_by, owns_statuses,"
            " organization_id) VALUES ('Keys', :d, 'x', true, CAST(:o AS uuid))"),
            {"d": f"use {token}", "o": clone.org_a})
        assert c.execute(text(
            "SELECT count(*) FROM pm_change_log WHERE after::text LIKE :t"),
            {"t": f"%{token}%"}).scalar_one() == 1
    res = _run(clone, "h3rls-a")
    assert res.returncode == 0, res.stdout + res.stderr
    with clone.connect() as c:
        assert c.execute(text("SELECT count(*) FROM pm_change_log")).scalar_one() == 0


def _unruled(eng) -> list[str]:
    """Each credential-shaped column that step 5 does not empty or blank, and
    that the ``reviewed`` list does not name. The names come from step 6.

    Only a whole DELETE, a TRUNCATE, or a blank value for each row counts. A
    column in a WHERE, a comment or a partial change is no rule."""
    sql = _SQL.read_text(encoding="utf-8")
    head, step6 = sql.split("-- 6. Nothing credential-shaped is left.", 1)
    names = step6.split("a.attname ~* '", 1)[1].split("'", 1)[0]
    reviewed = set(re.findall(r"^\s+'(\w+\.\w+)', \$q\$", head, re.M))
    code = re.sub(r"/\*.*?\*/", "", re.sub(r"--[^\n]*", "", head), flags=re.S)
    emptied = set(re.findall(r"DELETE FROM public\.(\w+);", code))
    for stmt in re.findall(r"TRUNCATE ([^;]+);", code):
        emptied |= set(re.findall(r"public\.(\w+)", stmt))
    blanked = set()
    for table, rest in re.findall(r"UPDATE public\.(\w+)\s+SET ([^;]+);", code):
        sets, _, where = rest.partition("WHERE")
        for col in re.findall(r"(\w+) = (?:NULL|''|'\{\}'::jsonb|'\[\]'::jsonb)\s*(?:,|$)", sets):
            if not where or where.strip() == f"{col} IS NOT NULL":
                blanked.add(f"{table}.{col}")
    with eng.connect() as c:
        rows = c.execute(text(
            "SELECT c.relname, a.attname FROM pg_attribute a"
            " JOIN pg_class c ON c.oid = a.attrelid"
            " JOIN pg_namespace n ON n.oid = c.relnamespace"
            " WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p') AND NOT c.relispartition"
            " AND a.attnum > 0 AND NOT a.attisdropped AND a.attname ~* :names"
            " AND a.atttypid IN ('text'::regtype, 'bytea'::regtype, 'jsonb'::regtype,"
            " 'json'::regtype, 'varchar'::regtype, 'bpchar'::regtype)"), {"names": names}).all()
    assert len(rows) > 20, "the query finds the known columns"
    return sorted(f"{t}.{a}" for t, a in rows
                  if t not in emptied and f"{t}.{a}" not in blanked | reviewed)


def test_each_credential_column_of_the_schema_has_a_rule(clone) -> None:
    """Task 7111: six columns had no rule, and the nightly export stopped. Step 6
    finds such a column only when it holds a value, and the test database holds
    none. So this test reads the schema. Mutation: remove the rule of
    ``crm_forms.token``, or narrow it with a WHERE -> the column is named here."""
    assert _unruled(clone) == [], (
        "give each column a rule in step 5 of infra/staging/minimise.sql")
    with clone.begin() as c:
        c.execute(text("CREATE TABLE public.zz_new (organization_id uuid, api_key text)"))
    assert _unruled(clone) == ["zz_new.api_key"]


def _seed_public_surfaces(c, org: str) -> dict[str, str]:
    """A live form with its door, an unsubscribe door, a signature image, an
    import, an agent connection and a mail rule, each with a value."""
    tok, hashed = "T" * 43, "ab" * 32
    door = c.execute(text(
        "INSERT INTO public_doors (organization_id, kind, ref_id, token_hash, status)"
        " VALUES (:o, 'crm_form', gen_random_uuid(), :h, 'live') RETURNING id"),
        {"o": org, "h": hashed}).scalar_one()
    c.execute(text(
        "INSERT INTO public_doors (organization_id, kind, ref_id, token_hash, status, public_token)"
        " VALUES (:o, 'mail_optout', gen_random_uuid(), :h, 'live', :t)"),
        {"o": org, "h": "cd" * 32, "t": tok})
    c.execute(text(
        "INSERT INTO crm_forms (organization_id, name, target, status, door_id, token, created_by,"
        " owner_rule, thank_you) VALUES (:o, 'Ask us', 'lead', 'live', :d, :t, 'a@h3rls.test',"
        " CAST(:r AS jsonb), CAST(:y AS jsonb))"),
        {"o": org, "d": door, "t": tok, "r": '{"kind": "member"}', "y": '{"kind": "message"}'})
    c.execute(text(
        "INSERT INTO email_signature_images (organization_id, created_by, kind, content_type,"
        " width, height, bytes, sha256, public_token) VALUES (:o, 'a@h3rls.test', 'logo',"
        " 'image/png', 10, 10, '\\x01', :h, :t)"), {"o": org, "h": hashed, "t": tok})
    c.execute(text(
        "INSERT INTO crm_import_runs (organization_id, entity, file_name, file_sha, headers,"
        " mapping, total, created_by) VALUES (:o, 'leads', 'a.csv', 'x', CAST('[\"Name\"]' AS jsonb),"
        " CAST('[null]' AS jsonb), 1, 'a@h3rls.test')"), {"o": org})
    c.execute(text(
        "INSERT INTO agent_connection (organization_id, member_email, client_id, client_name,"
        " client_origin, scopes, credential, expires_at) VALUES (:o, 'a@h3rls.test', 'c', 'Box',"
        " 'https://x.test', '{}', 'box', now())"), {"o": org})
    account = c.execute(text(
        "INSERT INTO email_accounts (organization_id, user_id, provider, email_address,"
        " credentials_encrypted) VALUES (:o, 'a@h3rls.test', 'google', 'a7111@h3rls.test', '')"
        " RETURNING id"), {"o": org}).scalar_one()
    c.execute(text(
        "WITH r AS (INSERT INTO email_rules (organization_id, account_id, name)"
        " VALUES (:o, :a, 'Call us') RETURNING id)"
        " INSERT INTO email_actions (organization_id, rule_id, type, url)"
        " SELECT :o, id, 'CALL_WEBHOOK', 'https://hooks.x.test/key' FROM r"),
        {"o": org, "a": account})
    return {"token": tok, "hash": hashed}


def test_the_public_forms_and_pages_keep_no_token(clone) -> None:
    """Task 7111. The token of a live form opens it on production. The form
    stays with its door, because a form that is not a draft must name one. The
    unsubscribe door, the signature image and the address of a mail rule go.
    Mutation: remove one of the five statements -> red."""
    with clone.begin() as c:
        old = _seed_public_surfaces(c, clone.org_a)
    res = _run(clone, "h3rls-a")
    assert res.returncode == 0, res.stdout + res.stderr
    with clone.connect() as c:
        form = c.execute(text(
            "SELECT f.status, f.token, d.token_hash FROM crm_forms f"
            " JOIN public_doors d ON d.id = f.door_id")).one()
        doors = c.execute(text("SELECT token_hash, public_token FROM public_doors")).all()
        assert (form.status, form.token) == ("live", None)
        assert len(doors) == 1, "only the door of the form stays"
        assert doors[0].token_hash != old["hash"]
        assert doors[0].public_token is None
        assert c.execute(text("SELECT url FROM email_actions")).scalars().all() == [None]
        assert c.execute(text("SELECT count(*) FROM email_signature_images")).scalar_one() == 0
        assert c.execute(text("SELECT headers FROM crm_import_runs")).scalar_one() == ["Name"]
        assert c.execute(text("SELECT credential FROM agent_connection")).scalar_one() == "box"


def _node(nid: str, kind: str, config: dict, **data) -> dict:
    return {"id": nid, "type": kind, "data": {"label": nid, "config": config, **data}}


def _web_graph(key: str) -> dict:
    """A workflow that a member can publish, with *key* in each place where a
    step or a variable takes one."""
    return {
        "variables": {"door": f"hooks.x.test/{key}", "times": 3, "who": "{{start.who}}", "pin": "1"},
        "nodes": [
            _node("start", "trigger", {"kind": "manual"}),
            _node("keep", "set", {"assignments": {"pass": key}}),
            _node("make", "module", {"module_id": "m1", "inputs": {
                "api_key": key, "from": "{{ keep.pass }}", "deep": [f"{{{{keep.pass}}}}{key}"]}}),
            _node("call", "tool", {"action": "\t\nhttp.request\u00a0", "args": {
                "url": f"{{{{vars.door}}}}/{key}", "method": "POST", "auth": key,
                "headers": {"X-Api-Key": key}, "body": {"password": key}}},
                pin={"body": {"access_token": key}}),
            _node("odd", "tool", {"action": "http.request", "args": key}),
            _node("say", "output", {
                "value": f"Sent.\nSee HTTPS://x.test/{{{{ vars.door }}}}/{key}\n{key}"}),
        ],
        "edges": [{"id": f"e-{a}", "source": a, "target": b} for a, b in (
            ("start", "keep"), ("keep", "make"), ("make", "call"), ("call", "odd"),
            ("odd", "say"))],
    }


def test_no_web_address_of_a_workflow_leaves(clone) -> None:
    """Task 7502. The address of a web step often holds its key. Nothing of it
    leaves in the workflow, a version, a module, a run or a pause, and the
    workflow still opens: each step, edge and name is there, and the graph is
    still valid. The copy goes on with no run.

    Each rule of ``no_web_address`` and each column of the four UPDATE lines of
    the workflow tables has its own mutation, and each one goes red here."""
    from gateway.routes.workflows.engine.graph import compile_graph, validate_graph

    key, gone, as_json = "SENTINELwf7502pathkey", "https://removed.invalid", json.dumps
    graph = _web_graph(key)
    assert validate_graph(graph) == []
    url = f"HTTPS://x.test/{key}"
    # The HTTP library puts a header that it refuses in the text of its error.
    told = f"HTTP request failed: Illegal header value b'Bearer {key} '"
    state = {"vars": {"door": key}, "call": {"body": {"token": key}}}
    schema = {"type": "object", "properties": {
        "inputs": {"type": "string", "description": f"See {url}/\"{key}\" now"},
        "b": {"type": "string", "description": f"Or {url}"},
        "pin": {"type": "string"}}}
    with clone.begin() as c:
        ids = {"o": clone.org_a, "g": as_json(graph), "s": as_json(state), "k": as_json({"x": key}),
               "e": told, "d": f"Calls {url} daily\n{key}", "name": f"Call {url} {key}", "m": as_json(schema),
               "n": as_json({"call": {"status": "error", "error": told}, "odd": None,
                             "say": {"status": "ok", "output": {"branch": key}}})}
        ids["w"] = c.execute(text(
            "INSERT INTO workflows (organization_id, name, owner_email, description, graph,"
            " variables) VALUES (:o, :name, 'a@h3rls.test', :d, CAST(:g AS jsonb),"
            " CAST(:k AS jsonb)) RETURNING id"), ids).scalar_one()
        c.execute(text(
            "INSERT INTO workflow_versions (organization_id, workflow_id, version, serialized,"
            " graph, published_by) VALUES (:o, :w, 1, CAST(:g AS jsonb), CAST(:g AS jsonb), 'a')"),
            ids)
        c.execute(text(
            "INSERT INTO workflow_triggers (organization_id, workflow_id, kind, config)"
            " VALUES (:o, :w, 'webhook', CAST(:c AS jsonb))"), {**ids, "c": as_json({
                "source": "webhook", "secret": key, "filter": {"k": key}})})
        c.execute(text(
            "INSERT INTO workflow_modules (organization_id, name, description, code, input_schema,"
            " output_schema, provenance, created_by) VALUES (:o, :name, :d, :code,"
            " CAST(:m AS jsonb), CAST(:m AS jsonb), CAST(:m AS jsonb), 'a'),"
            " (:o, 'Plain', NULL, 'def run(inputs): return inputs', '{}', '{}', '{}', 'a')"),
            {**ids, "code": "def run(inputs):\n    return {'url': f\"HTTPS://x.test/"
                            f"{{inputs['a']}}&key={key}\"}}\n"})
        for status in ("queued", "running", "paused", "failed"):
            ids["r"] = c.execute(text(
                "INSERT INTO workflow_runs (organization_id, workflow_id, version, status,"
                " workflow_name, variables, trigger_payload, node_results, output, error)"
                " VALUES (:o, :w, 1, :st, :name,"
                " CAST(:s AS jsonb), CAST(:k AS jsonb), CAST(:n AS jsonb), CAST(:k AS jsonb), :e)"
                " RETURNING id"), {**ids, "st": status}).scalar_one()
            c.execute(text(
                "INSERT INTO workflow_run_pauses (organization_id, run_id, node_id, snapshot,"
                " status) VALUES (:o, :r, 'call', CAST(:s AS jsonb), :st)"),
                {**ids, "st": "pending" if status == "paused" else "resolved"})
    res = _run(clone, "h3rls-a")
    assert res.returncode == 0, res.stdout + res.stderr
    with clone.connect() as c:
        rows = {t: c.execute(text(f"SELECT to_jsonb(x) FROM {t} x"
                                  " ORDER BY to_jsonb(x) ->> 'status' COLLATE \"C\","
                                  " to_jsonb(x) ->> 'name'")).scalars().all()
                for t in ("workflows", "workflow_versions", "workflow_triggers",
                          "workflow_modules", "workflow_runs", "workflow_run_pauses")}
    for table, found in rows.items():
        for row in found:
            for column, value in row.items():
                assert key not in as_json(value), f"{table}.{column}: {value}"
    got = rows["workflows"][0]["graph"]
    assert validate_graph(got) == []
    assert compile_graph(got)["blocks"]
    assert got["edges"] == graph["edges"]
    assert [(n["id"], n["type"]) for n in got["nodes"]] == [
        (n["id"], n["type"]) for n in graph["nodes"]]
    data = {n["id"]: n["data"] for n in got["nodes"]}
    assert data["keep"]["config"] == {"assignments": {"pass": ""}}
    assert data["make"]["config"] == {"module_id": "m1", "inputs": {
        "api_key": "", "from": "{{ keep.pass }}", "deep": [""]}}
    assert data["call"] == {"label": "call", "config": {
        "action": "\t\nhttp.request\u00a0", "args": {"url": gone, "method": "POST"}}}
    assert data["odd"]["config"]["args"] == {"url": gone, "method": "GET"}
    assert data["say"]["config"]["value"] == f"Sent.\nSee {gone}"
    assert got["variables"] == {"door": "", "times": 3, "who": "{{start.who}}", "pin": ""}
    assert rows["workflows"][0]["variables"] == {"x": ""}
    assert rows["workflows"][0]["description"] == f"Calls {gone}"
    assert rows["workflows"][0]["name"] == f"Call {gone}"
    assert rows["workflow_versions"][0]["serialized"] == got
    assert rows["workflow_triggers"][0]["config"] == {
        "source": "webhook", "secret": "", "filter": {"k": ""}}
    plain, module = sorted(rows["workflow_modules"], key=lambda m: m["name"])
    assert (plain["name"], plain["code"]) == ("Plain", "def run(inputs): return inputs")
    assert module["name"] == f"removed {module['id']}"
    assert module["code"] == "def run(inputs):\n    return {}\n"
    assert module["description"] == f"Calls {gone}"
    for column in ("input_schema", "output_schema", "provenance"):
        assert module[column] == {"type": "object", "properties": {
            "inputs": {"type": "string", "description": f"See {gone}"},
            "b": {"type": "string", "description": f"Or {gone}"}, "pin": {"type": "string"}}}
    runs, pauses = rows["workflow_runs"], rows["workflow_run_pauses"]
    steps = {"call": {"status": "error"}, "odd": {"status": None}, "say": {"status": "ok"}}
    assert [r["status"] for r in runs] == ["cancelled"] * 3 + ["failed"]
    for run in runs:
        assert (run["error"], run["variables"], run["node_results"]) == ("removed", {}, steps)
        assert run["workflow_name"] == f"Call {gone}"
    assert [p["status"] for p in pauses] == ["rejected"] + ["resolved"] * 3
    assert all(p["resolved_at"] for p in pauses)


def test_a_workflow_with_no_address_keeps_its_json(clone) -> None:
    """Empty lists, empty objects and plain text stay as they are."""
    graph = {"nodes": [{"id": "a", "type": "output", "config": {"value": "Ünï \"x\"", "o": {}}}],
             "edges": [], "n": None}
    with clone.begin() as c:
        c.execute(text("INSERT INTO workflows (organization_id, name, owner_email, graph)"
                       " VALUES (:o, 'Plain', 'a@h3rls.test', CAST(:g AS jsonb))"),
                  {"o": clone.org_a, "g": json.dumps(graph)})
    res = _run(clone, "h3rls-a")
    assert res.returncode == 0, res.stdout + res.stderr
    with clone.connect() as c:
        assert c.execute(text("SELECT graph, variables FROM workflows")).one() == (graph, {})


def test_a_draft_step_keeps_no_argument_and_no_unknown_setting(clone) -> None:
    """A web step that got another action keeps its old arguments in the draft,
    where nobody sees them. A condition compares with a value that can be a key.
    Mutation: put ``args``, ``right`` or ``newer`` in ``known``, or remove the test of the
    name (``secret|passw|...``) -> red."""
    key = "SENTINELdraft"
    left = {"url": f"{{{{vars.d}}}}/{key}", "headers": {"X-Api-Key": key}, "body": [key], "n": 3}
    graph = {"nodes": [
        _node("a", "tool", {"action": "notify.activity", "args": left}),
        _node("b", "tool", {"action": "", "args": left}),
        _node("c", "condition", {"left": "{{trigger.x}}", "op": "equals", "right": key}),
        _node("d", "output", {"value": {"deep": key}, "newer": {"deep": [key]}}),
        _node("f", "condition", {"left": key, "op": "equals", "right": "{{trigger.x}}"}, args=[key]),
        _node("g", "trigger", {"connections": [{"name": "mcp:x", "my_token": key}]}),
        _node("h", "trigger", [key]),
        _node("e", "agent", {"agent": "mira", "message": "Say hello", "api_key": key})]}
    with clone.begin() as c:
        c.execute(text("INSERT INTO workflows (organization_id, name, owner_email, graph)"
                       " VALUES (:o, 'Draft', 'a@h3rls.test', CAST(:g AS jsonb))"),
                  {"o": clone.org_a, "g": json.dumps(graph)})
    res = _run(clone, "h3rls-a")
    assert res.returncode == 0, res.stdout + res.stderr
    with clone.connect() as c:
        got = c.execute(text("SELECT graph FROM workflows")).scalar_one()
    empty = {"url": "", "headers": {"X-Api-Key": ""}, "body": [""], "n": 3}
    assert [n["data"]["config"] for n in got["nodes"]] == [
        {"action": "notify.activity", "args": empty}, {"action": "", "args": empty},
        {"left": "{{trigger.x}}", "op": "equals", "right": ""},
        {"value": {"deep": ""}, "newer": {"deep": [""]}},
        {"left": "", "op": "equals", "right": "{{trigger.x}}"},
        {"connections": [{"name": "mcp:x", "my_token": ""}]}, [""],
        {"agent": "mira", "message": "Say hello", "api_key": ""}]
    assert key not in json.dumps(got)


def test_a_workflow_nested_too_deep_does_not_stop_the_export(clone) -> None:
    """Its JSON goes as a whole, and each other workflow stays. The sample of a
    step with no name and no settings goes too.
    Mutations: remove the EXCEPTION of ``safe_workflow_json``, or the ``data``
    rule of ``no_web_address`` -> red."""
    deep = '{"a":' * 3000 + '"https://x.test/SENTINELdeep"' + "}" * 3000
    bare = {"nodes": [{"type": "tool", "data": {"pin": {"token": "SENTINELpin"}}}]}
    with clone.begin() as c:
        for name, graph in (("Deep", deep), ("Flat", json.dumps(bare))):
            c.execute(text("INSERT INTO workflows (organization_id, name, owner_email, graph)"
                           " VALUES (:o, :n, 'a@h3rls.test', CAST(:g AS jsonb))"),
                      {"o": clone.org_a, "n": name, "g": graph})
    res = _run(clone, "h3rls-a")
    assert res.returncode == 0, res.stdout + res.stderr
    with clone.connect() as c:
        rows = c.execute(text("SELECT name, graph FROM workflows ORDER BY name")).all()
    assert [tuple(r) for r in rows] == [
        ("Deep", {}), ("Flat", {"nodes": [{"type": "tool", "data": {}}]})]


@pytest.mark.parametrize("column, statement", [
    ("agent_connection.credential", "UPDATE agent_connection SET credential = 'a-real-secret'"),
    # A trigger that always runs puts the old hash back after step 5.
    ("public_doors.token_hash",
     "CREATE FUNCTION zz_keep() RETURNS trigger LANGUAGE plpgsql AS "
     "$$ BEGIN NEW.token_hash := OLD.token_hash; RETURN NEW; END $$;"
     "CREATE TRIGGER zz_keep BEFORE UPDATE ON public_doors FOR EACH ROW EXECUTE FUNCTION zz_keep();"
     "ALTER TABLE public_doors ENABLE ALWAYS TRIGGER zz_keep"),
    ("crm_import_runs.headers",
     "UPDATE crm_import_runs SET headers = CAST('{\"X-Key\": \"abc\"}' AS jsonb)"),
], ids=["label", "door_hash", "headers"])
def test_a_reviewed_column_with_another_value_refuses(clone, column: str, statement: str) -> None:
    """The exemption is for the safe value, and not for the column.
    Mutation: make the ``reviewed`` test of the column ``true`` -> red."""
    with clone.begin() as c:
        _seed_public_surfaces(c, clone.org_a)
        c.execute(text("ALTER TABLE agent_connection DROP CONSTRAINT agent_connection_credential"))
        c.exec_driver_sql(statement)
    res = _run(clone, "h3rls-a")
    assert res.returncode != 0
    assert column in res.stderr
