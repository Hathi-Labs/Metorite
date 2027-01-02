"""CP-2g's TENANT half — ``purge_tenant_organization`` destroys one org, only.

The Console owns the lifecycle and its own registry purge
(``test_org_purge_console.py``); this suite fences the tenant-plane
destruction: one ``DELETE FROM organization`` whose FK cascade removes every
tenant-scoped table's rows, the OTHER organization's rows surviving whole,
the global ``user_identity`` surviving (it becomes D51's org-less sign-in),
and the ``already_absent`` retry arm.

**R8** — real Postgres via the tenant ladder (``TENANT_LADDER_DATABASE_URL``):
the whole feature IS FK topology, which a hermetic fake cannot disagree with.
The suite's sharpest lesson is pinned in ``TestTheExclusionCannotGoStale``:
three ``crm_*`` tables had an ``organization_id`` that referenced the CRM
company record, NOT the tenant — discovered when this suite's first draft
seeded them as tenant rows and the FK refused. WS-53 CRM-T1 renamed that
column to ``company_id``, and all 13 ``crm_*`` tables now cascade from the
tenant (migration 241).

⚠️ Writes are COMMITTED (the function opens its own sessions); every test
seeds unique rows and cleans up in ``finally``.
"""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import create_engine, text

from tests.unit._projects_clone import clone_url, module_clone
from tests.unit._tenant_ladder import tenant_engine_scope

_URL = clone_url("org_purge")
_org_purge_clone = module_clone("org_purge")

pytestmark = pytest.mark.skipif(
    not _URL,
    reason=(
        "TENANT_LADDER_DATABASE_URL unset — R8 requires a REAL Postgres. "
        "A skip here is not a pass; CI must set it."
    ),
)


@pytest.fixture(scope="module")
def eng():
    engine = create_engine(_URL, future=True)
    yield engine
    engine.dispose()


def _seed_org(conn, *, slug: str) -> str:
    """One org with rows on three different cascade tables."""
    org = str(
        conn.execute(
            text(
                "INSERT INTO organization (slug, display_name) "
                "VALUES (:s, :s) RETURNING id"
            ),
            {"s": slug},
        ).scalar_one()
    )
    email = f"owner@{slug}.example"
    uid = str(
        conn.execute(
            text(
                "INSERT INTO user_identity (email, display_name) "
                "VALUES (:e, '') RETURNING id"
            ),
            {"e": email},
        ).scalar_one()
    )
    conn.execute(
        text(
            "INSERT INTO org_membership (organization_id, user_id, status) "
            "VALUES (CAST(:o AS uuid), CAST(:u AS uuid), 'active')"
        ),
        {"o": org, "u": uid},
    )
    conn.execute(
        text(
            "INSERT INTO app_user (email, status, organization_id) "
            "VALUES (:e, 'active', CAST(:o AS uuid))"
        ),
        {"e": email, "o": org},
    )
    return org


def _counts(conn, org: str) -> dict[str, int]:
    out = {}
    for table in ("organization", "org_membership", "app_user"):
        col = "id" if table == "organization" else "organization_id"
        out[table] = conn.execute(
            text(f"SELECT count(*) FROM {table} WHERE {col} = CAST(:o AS uuid)"),
            {"o": org},
        ).scalar_one()
    return out


_CRM_TABLES = (
    "crm_companies", "crm_contacts", "crm_lead_statuses", "crm_deal_statuses",
    "crm_leads", "crm_deals", "crm_activities",
)


def _seed_crm(conn, org: str) -> None:
    """One company, contact, lead, deal and activity, each lead and deal in a
    seeded stage of its own org (WS-53 CRM-T4).

    The stages are what make the purge hazard reachable: ``crm_leads.status_id``
    and ``crm_deals.status_id`` are ``ON DELETE RESTRICT``.
    """
    p = {"o": org}
    ids = {}
    for key, sql in (
        ("company", "INSERT INTO crm_companies (name, organization_id) "
                    "VALUES ('Acme', CAST(:o AS uuid)) RETURNING id"),
        ("lstage", "INSERT INTO crm_lead_statuses (name, position, type, "
                   "organization_id) VALUES ('New', 1, 'open', "
                   "CAST(:o AS uuid)) RETURNING id"),
        ("dstage", "INSERT INTO crm_deal_statuses (name, position, type, "
                   "organization_id) VALUES ('Proposal', 1, 'open', "
                   "CAST(:o AS uuid)) RETURNING id"),
    ):
        ids[key] = str(conn.execute(text(sql), p).scalar_one())
    ids["contact"] = str(conn.execute(text(
        "INSERT INTO crm_contacts (first_name, company_id, organization_id) "
        "VALUES ('Ada', CAST(:c AS uuid), CAST(:o AS uuid)) RETURNING id"),
        {**p, "c": ids["company"]}).scalar_one())
    conn.execute(text(
        "INSERT INTO crm_leads (lead_name, status_id, organization_id) "
        "VALUES ('Lead', CAST(:s AS uuid), CAST(:o AS uuid))"),
        {**p, "s": ids["lstage"]})
    ids["deal"] = str(conn.execute(text(
        "INSERT INTO crm_deals (name, company_id, status_id, organization_id) "
        "VALUES ('Deal', CAST(:c AS uuid), CAST(:s AS uuid), CAST(:o AS uuid)) "
        "RETURNING id"), {**p, "c": ids["company"], "s": ids["dstage"]}
    ).scalar_one())
    conn.execute(text(
        "INSERT INTO crm_activities (type, deal_id, created_by, "
        "organization_id) VALUES ('note', CAST(:d AS uuid), 'a@x.test', "
        "CAST(:o AS uuid))"), {**p, "d": ids["deal"]})


def _crm_counts(conn, org: str) -> dict[str, int]:
    return {
        t: conn.execute(
            text(f"SELECT count(*) FROM {t} WHERE organization_id = "
                 "CAST(:o AS uuid)"), {"o": org},
        ).scalar_one()
        for t in _CRM_TABLES
    }


def _cleanup(conn, *, slug: str, org: str):
    conn.execute(
        text("DELETE FROM organization WHERE id = CAST(:o AS uuid)"), {"o": org}
    )
    conn.execute(
        text("DELETE FROM user_identity WHERE email = :e"),
        {"e": f"owner@{slug}.example"},
    )
    conn.execute(
        text("DELETE FROM app_user WHERE email = :e"),
        {"e": f"owner@{slug}.example"},
    )


_FORM_TABLES = ("crm_forms", "crm_form_submissions", "crm_consents", "crm_form_mails")


def _seed_form(conn, org: str) -> None:
    """One draft form, one submission and its two consent rows (CRM-FORMS
    S4, migration 622). Both keys of a consent row are ON DELETE NO ACTION,
    and they hold the org purge only if NO ACTION checked before the
    cascade."""
    p = {"o": org}
    form = conn.execute(text(
        "INSERT INTO crm_forms (organization_id, name, owner_rule, thank_you, created_by) "
        "VALUES (CAST(:o AS uuid), 'Contact us', "
        "'{\"kind\": \"member\", \"email\": \"a@x.test\"}'::jsonb, "
        "'{\"kind\": \"message\", \"text\": \"Thanks\"}'::jsonb, 'a@x.test') "
        "RETURNING id"), p).scalar_one()
    sub = conn.execute(text(
        "INSERT INTO crm_form_submissions (organization_id, form_id, outcome) "
        "VALUES (CAST(:o AS uuid), :f, 'created') RETURNING id"), {**p, "f": form}).scalar_one()
    for purpose in ("enquiry_notice", "marketing_email"):
        conn.execute(text(
            "INSERT INTO crm_consents (organization_id, form_id, submission_id, purpose, "
            "wording_version, wording_text, email) VALUES (CAST(:o AS uuid), :f, :s, :p, "
            "'v1', 'The text', 'asha@shop.test')"), {**p, "f": form, "s": sub, "p": purpose})
    # CRM-FORMS S13b (migration 644): a queued thank-you mail. It names the
    # submission and the form with ON DELETE NO ACTION too.
    conn.execute(text(
        "INSERT INTO crm_form_mails (organization_id, form_id, submission_id, status, "
        "mailbox_account_id, to_address, address_hash) VALUES (CAST(:o AS uuid), :f, :s, "
        "'queued', gen_random_uuid(), 'asha@shop.test', repeat('c', 64))"),
        {**p, "f": form, "s": sub})


def _form_counts(conn, org: str) -> dict[str, int]:
    return {
        t: conn.execute(
            text(f"SELECT count(*) FROM {t} WHERE organization_id = "
                 "CAST(:o AS uuid)"), {"o": org},
        ).scalar_one()
        for t in _FORM_TABLES
    }


class TestThePurge:
    async def test_an_org_holding_form_consents_purges_whole(self, eng):
        """CRM-FORMS S4 (task 1439, migration 622). A consent row names its
        submission and its form with ON DELETE NO ACTION. The one cascading
        DELETE of the org still completes, and the neighbour keeps its rows."""
        from acb_auth.offboard import purge_tenant_organization

        victim = f"purge-{uuid.uuid4().hex[:8]}"
        bystander = f"stays-{uuid.uuid4().hex[:8]}"
        with eng.begin() as conn:
            v_org = _seed_org(conn, slug=victim)
            b_org = _seed_org(conn, slug=bystander)
            _seed_form(conn, v_org)
            _seed_form(conn, b_org)
        try:
            async with tenant_engine_scope(_URL):
                receipt = await purge_tenant_organization(slug=victim)
            assert receipt["already_absent"] is False
            with eng.begin() as conn:
                gone = _form_counts(conn, v_org)
                kept = _form_counts(conn, b_org)
            assert gone == dict.fromkeys(_FORM_TABLES, 0), gone
            assert kept == {"crm_forms": 1, "crm_form_submissions": 1, "crm_consents": 2,
                            "crm_form_mails": 1}, kept
        finally:
            with eng.begin() as conn:
                conn.execute(text(
                    "DELETE FROM crm_form_mails WHERE organization_id = CAST(:o AS uuid)"),
                    {"o": b_org})
                conn.execute(text("DELETE FROM crm_consents WHERE organization_id = CAST(:o AS uuid)"),
                             {"o": b_org})
                conn.execute(text(
                    "DELETE FROM crm_form_submissions WHERE organization_id = CAST(:o AS uuid)"),
                    {"o": b_org})
                _cleanup(conn, slug=victim, org=v_org)
                _cleanup(conn, slug=bystander, org=b_org)

    async def test_an_org_holding_suppressions_purges_whole(self, eng):
        """CRM-FORMS S13a (task 5348, migration 633). The suppression list and
        the opt-out links of an org go with the org by the cascade, and the
        neighbour keeps its rows. Only the org purge removes such a row."""
        from acb_auth.offboard import purge_tenant_organization

        tables = ("mail_suppressions", "mail_optout_links")
        victim = f"purge-{uuid.uuid4().hex[:8]}"
        bystander = f"stays-{uuid.uuid4().hex[:8]}"

        def counts(conn, org: str) -> dict[str, int]:
            return {t: conn.execute(text(
                f"SELECT count(*) FROM {t} WHERE organization_id = CAST(:o AS uuid)"),
                {"o": org}).scalar_one() for t in tables}

        with eng.begin() as conn:
            v_org = _seed_org(conn, slug=victim)
            b_org = _seed_org(conn, slug=bystander)
            for org in (v_org, b_org):
                conn.execute(text(
                    "INSERT INTO mail_suppressions (organization_id, address_hash, source) "
                    "VALUES (CAST(:o AS uuid), repeat('a', 64), 'unsubscribe')"), {"o": org})
                conn.execute(text(
                    "INSERT INTO mail_optout_links (organization_id, u_hash, address_hash) "
                    "VALUES (CAST(:o AS uuid), repeat('b', 64), repeat('a', 64))"), {"o": org})
        try:
            async with tenant_engine_scope(_URL):
                receipt = await purge_tenant_organization(slug=victim)
            assert receipt["already_absent"] is False
            with eng.begin() as conn:
                assert counts(conn, v_org) == dict.fromkeys(tables, 0)
                assert counts(conn, b_org) == dict.fromkeys(tables, 1)
        finally:
            with eng.begin() as conn:
                _cleanup(conn, slug=victim, org=v_org)
                _cleanup(conn, slug=bystander, org=b_org)

    async def test_an_org_holding_datasets_purges_whole(self, eng):
        """WS-DATA DATA-2a (task 5408, migration 646, ``datasets.md`` §5.4).
        The sets and the rows of an org go with the org by the cascade, and
        the neighbour keeps its own."""
        from acb_auth.offboard import purge_tenant_organization

        tables = ("data_sets", "data_set_rows")
        victim = f"purge-{uuid.uuid4().hex[:8]}"
        bystander = f"stays-{uuid.uuid4().hex[:8]}"

        def counts(conn, org: str) -> dict[str, int]:
            return {t: conn.execute(text(
                f"SELECT count(*) FROM {t} WHERE organization_id = CAST(:o AS uuid)"),
                {"o": org}).scalar_one() for t in tables}

        with eng.begin() as conn:
            v_org = _seed_org(conn, slug=victim)
            b_org = _seed_org(conn, slug=bystander)
            for org in (v_org, b_org):
                handle = "dset_" + uuid.uuid4().hex
                conn.execute(text(
                    "INSERT INTO data_sets (id, organization_id, member_email, source_kind, "
                    "expires_at) VALUES (:h, CAST(:o AS uuid), 'asha@data.test', 'file', "
                    "now() + interval '1 day')"), {"h": handle, "o": org})
                conn.execute(text(
                    "INSERT INTO data_set_rows (organization_id, data_set_id, ord, row) "
                    "VALUES (CAST(:o AS uuid), :h, 0, '{\"a\": 1}')"), {"h": handle, "o": org})
        try:
            async with tenant_engine_scope(_URL):
                receipt = await purge_tenant_organization(slug=victim)
            assert receipt["already_absent"] is False
            with eng.begin() as conn:
                assert counts(conn, v_org) == dict.fromkeys(tables, 0)
                assert counts(conn, b_org) == dict.fromkeys(tables, 1)
        finally:
            with eng.begin() as conn:
                conn.execute(text(
                    "DELETE FROM data_sets WHERE organization_id = CAST(:o AS uuid)"),
                    {"o": b_org})
                _cleanup(conn, slug=victim, org=v_org)
                _cleanup(conn, slug=bystander, org=b_org)

    async def test_one_org_dies_whole_and_its_neighbour_survives_whole(self, eng):
        """The headline: the victim's rows are gone from every seeded table via
        the cascade; the second org — same tables, same shapes — keeps all."""
        from acb_auth.offboard import purge_tenant_organization

        victim = f"purge-{uuid.uuid4().hex[:8]}"
        bystander = f"stays-{uuid.uuid4().hex[:8]}"
        with eng.begin() as conn:
            v_org = _seed_org(conn, slug=victim)
            b_org = _seed_org(conn, slug=bystander)
        try:
            async with tenant_engine_scope(_URL):
                receipt = await purge_tenant_organization(slug=victim)

            assert receipt["already_absent"] is False
            assert receipt["deleted"] == {"organization": 1}

            with eng.begin() as conn:
                gone = _counts(conn, v_org)
                kept = _counts(conn, b_org)
            assert gone == {k: 0 for k in gone}, gone
            assert kept == {
                "organization": 1, "org_membership": 1, "app_user": 1,
            }, kept
        finally:
            with eng.begin() as conn:
                _cleanup(conn, slug=victim, org=v_org)
                _cleanup(conn, slug=bystander, org=b_org)

    async def test_the_identity_survives_the_purge(self, eng):
        """``user_identity`` is global and email-keyed — after the purge the
        person is exactly the org-less sign-in D51's chooser exists for."""
        from acb_auth.offboard import purge_tenant_organization

        slug = f"purge-{uuid.uuid4().hex[:8]}"
        with eng.begin() as conn:
            org = _seed_org(conn, slug=slug)
        try:
            async with tenant_engine_scope(_URL):
                await purge_tenant_organization(slug=slug)
            with eng.begin() as conn:
                left = conn.execute(
                    text("SELECT count(*) FROM user_identity WHERE email = :e"),
                    {"e": f"owner@{slug}.example"},
                ).scalar_one()
            assert left == 1
        finally:
            with eng.begin() as conn:
                _cleanup(conn, slug=slug, org=org)

    async def test_a_mixed_case_slug_is_matched_byte_exactly(self, eng):
        """R7 for offboard's "never case-fold" rule (repair round 2): the
        tenant lookup must take the slug byte-identically. Round 1's `.lower()`
        made a mixed-case org an `already_absent` no-op that answered 200 —
        re-adding any normalisation turns this red."""
        from acb_auth.offboard import purge_tenant_organization

        slug = f"Purge-Mixed-{uuid.uuid4().hex[:8]}"
        with eng.begin() as conn:
            org = _seed_org(conn, slug=slug)
        try:
            async with tenant_engine_scope(_URL):
                receipt = await purge_tenant_organization(slug=slug)
            assert receipt["already_absent"] is False, receipt
            assert receipt["deleted"] == {"organization": 1}
        finally:
            with eng.begin() as conn:
                _cleanup(conn, slug=slug, org=org)

    async def test_an_absent_org_answers_already_absent(self, eng):
        """The retry arm: a half-failed two-plane purge is just run again."""
        from acb_auth.offboard import purge_tenant_organization

        async with tenant_engine_scope(_URL):
            receipt = await purge_tenant_organization(
                slug=f"never-{uuid.uuid4().hex[:8]}"
            )
        assert receipt == {
            "slug": receipt["slug"], "already_absent": True, "deleted": {},
        }

    async def test_a_blank_slug_is_refused_not_a_full_table_scan(self, eng):
        from acb_auth.offboard import purge_tenant_organization

        with pytest.raises(ValueError):
            await purge_tenant_organization(slug="   ")


class TestTheCrmPurge:
    async def test_an_org_holding_leads_and_deals_in_stages_purges_whole(self, eng):
        """WS-53 CRM-T4. ``crm_leads.status_id`` and ``crm_deals.status_id`` are
        ``ON DELETE RESTRICT``, so the one cascading DELETE can reach a stage
        before the lead or deal that sits in it.

        **Measured 2026-10-11 on Postgres 16: the hazard did NOT reproduce
        with the bare cascade.** Without the explicit deletes in
        ``purge_tenant_organization`` the org still purged whole, because the
        referential triggers fire after the statement and by then the
        cascade has removed the leads and deals too. The test stays, and
        the explicit deletes stay, so the purge does not depend on that
        trigger order.
        """
        from acb_auth.offboard import purge_tenant_organization

        victim = f"purge-{uuid.uuid4().hex[:8]}"
        bystander = f"stays-{uuid.uuid4().hex[:8]}"
        with eng.begin() as conn:
            v_org = _seed_org(conn, slug=victim)
            b_org = _seed_org(conn, slug=bystander)
            _seed_crm(conn, v_org)
            _seed_crm(conn, b_org)
            assert set(_crm_counts(conn, v_org).values()) == {1}
        try:
            async with tenant_engine_scope(_URL):
                receipt = await purge_tenant_organization(slug=victim)
            assert receipt["already_absent"] is False
            assert receipt["deleted"] == {
                "organization": 1, "crm_activities": 1, "crm_deals": 1,
                "crm_leads": 1,
            }, receipt["deleted"]
            with eng.begin() as conn:
                gone = _crm_counts(conn, v_org)
                kept = _crm_counts(conn, b_org)
            assert gone == {t: 0 for t in _CRM_TABLES}, gone
            assert kept == {t: 1 for t in _CRM_TABLES}, kept
        finally:
            with eng.begin() as conn:
                _cleanup(conn, slug=victim, org=v_org)
                _cleanup(conn, slug=bystander, org=b_org)


_TEAM_TABLES = ("team_channels", "team_channel_participants")


def _seed_team_channel(conn, org: str) -> None:
    """One WhatsApp group channel with one participant (CH-TEAM-1a, migration
    647). The provider id is unique for each call, because one provider id
    binds one org only, across tenants."""
    cid = str(conn.execute(text(
        "INSERT INTO team_channels (organization_id, kind, provider_id, title, "
        "created_by) VALUES (CAST(:o AS uuid), 'whatsapp_group', :g, 'Team', "
        "'a@x.test') RETURNING id"),
        {"o": org, "g": f"grp-{uuid.uuid4().hex}"}).scalar_one())
    conn.execute(text(
        "INSERT INTO team_channel_participants (organization_id, channel_id, "
        "address_kind, address, source) VALUES (CAST(:o AS uuid), "
        "CAST(:c AS uuid), 'wa_id', '919800000001', 'event')"),
        {"o": org, "c": cid})


def _team_counts(conn, org: str) -> dict[str, int]:
    return {
        t: conn.execute(
            text(f"SELECT count(*) FROM {t} WHERE organization_id = "
                 "CAST(:o AS uuid)"), {"o": org},
        ).scalar_one()
        for t in _TEAM_TABLES
    }


class TestTheTeamChannelPurge:
    async def test_an_org_with_a_team_channel_purges_whole(self, eng):
        """CH-TEAM-1a (task 2442). Both team tables cascade from the tenant,
        and the participant also cascades from its channel. The purge of one
        org takes its channel and participant. The neighbour keeps both."""
        from acb_auth.offboard import purge_tenant_organization

        victim = f"purge-{uuid.uuid4().hex[:8]}"
        bystander = f"stays-{uuid.uuid4().hex[:8]}"
        with eng.begin() as conn:
            v_org = _seed_org(conn, slug=victim)
            b_org = _seed_org(conn, slug=bystander)
            _seed_team_channel(conn, v_org)
            _seed_team_channel(conn, b_org)
        try:
            async with tenant_engine_scope(_URL):
                receipt = await purge_tenant_organization(slug=victim)
            assert receipt["already_absent"] is False
            with eng.begin() as conn:
                gone = _team_counts(conn, v_org)
                kept = _team_counts(conn, b_org)
            assert gone == {t: 0 for t in _TEAM_TABLES}, gone
            assert kept == {t: 1 for t in _TEAM_TABLES}, kept
        finally:
            with eng.begin() as conn:
                _cleanup(conn, slug=victim, org=v_org)
                _cleanup(conn, slug=bystander, org=b_org)


_POLICY_TABLES = ("team_channels", "team_channel_policies")


def _seed_team_channel_policy(conn, org: str) -> None:
    """One channel with its policy (FO-43b, migration 649). The policy names
    the channel by ``(organization_id, channel_id)``."""
    cid = str(conn.execute(text(
        "INSERT INTO team_channels (organization_id, kind, provider_id, title, "
        "created_by) VALUES (CAST(:o AS uuid), 'whatsapp_group', :g, 'Team', "
        "'a@x.test') RETURNING id"),
        {"o": org, "g": f"grp-{uuid.uuid4().hex}"}).scalar_one())
    conn.execute(text(
        "INSERT INTO team_channel_policies (organization_id, channel_id, "
        "group_subject, updated_by) VALUES (CAST(:o AS uuid), CAST(:c AS uuid), "
        "'group:sales', 'a@x.test')"),
        {"o": org, "c": cid})


def _policy_counts(conn, org: str) -> dict[str, int]:
    return {
        t: conn.execute(
            text(f"SELECT count(*) FROM {t} WHERE organization_id = "
                 "CAST(:o AS uuid)"), {"o": org},
        ).scalar_one()
        for t in _POLICY_TABLES
    }


class TestTheTeamChannelPolicyPurge:
    async def test_an_org_with_a_channel_policy_purges_whole(self, eng):
        """FO-43b (task 5512). The policy cascades from the tenant and from
        its channel. The purge of one org takes its channel and its policy.
        The neighbour keeps both."""
        from acb_auth.offboard import purge_tenant_organization

        victim = f"purge-{uuid.uuid4().hex[:8]}"
        bystander = f"stays-{uuid.uuid4().hex[:8]}"
        with eng.begin() as conn:
            v_org = _seed_org(conn, slug=victim)
            b_org = _seed_org(conn, slug=bystander)
            _seed_team_channel_policy(conn, v_org)
            _seed_team_channel_policy(conn, b_org)
        try:
            async with tenant_engine_scope(_URL):
                receipt = await purge_tenant_organization(slug=victim)
            assert receipt["already_absent"] is False
            with eng.begin() as conn:
                gone = _policy_counts(conn, v_org)
                kept = _policy_counts(conn, b_org)
            assert gone == {t: 0 for t in _POLICY_TABLES}, gone
            assert kept == {t: 1 for t in _POLICY_TABLES}, kept
        finally:
            with eng.begin() as conn:
                _cleanup(conn, slug=victim, org=v_org)
                _cleanup(conn, slug=bystander, org=b_org)


_CHAT_TABLES = ("team_channels", "team_channel_messages", "team_channel_readers",
                "team_channel_imports", "team_channel_insights",
                "team_channel_insight_marks", "team_channel_forgotten_senders",
                "team_chat_wa_devices", "team_chat_wa_links", "team_channel_gaps",
                "team_channel_files", "team_channel_file_drops",
                "team_channel_tags", "team_channel_answers",
                "team_channel_participants", "team_chat_member_matches")


def _seed_team_chat(conn, org: str) -> None:
    """One team chat with one message, one reader and one import (TC-2a). The
    reader is the owner whom ``_seed_org`` made."""
    cid = str(conn.execute(text(
        "INSERT INTO team_channels (organization_id, kind, provider_id, title, "
        "created_by, keep_days) VALUES (CAST(:o AS uuid), 'whatsapp_group', :g, 'Team', "
        "'a@x.test', 365) RETURNING id"),
        {"o": org, "g": f"import:{uuid.uuid4()}"}).scalar_one())
    conn.execute(text(
        "INSERT INTO team_channel_messages (organization_id, channel_id, source, "
        "source_key, sent_at, kind, body) VALUES (CAST(:o AS uuid), "
        "CAST(:c AS uuid), 'export', 'k1', now(), 'text', 'hello')"),
        {"o": org, "c": cid})
    conn.execute(text(
        "INSERT INTO team_channel_readers (organization_id, channel_id, user_id, "
        "added_by) SELECT CAST(:o AS uuid), CAST(:c AS uuid), id, 'a@x.test' "
        "FROM app_user WHERE organization_id = CAST(:o AS uuid)"),
        {"o": org, "c": cid})
    conn.execute(text(
        "INSERT INTO team_channel_imports (organization_id, channel_id, imported_by, "
        "tz) VALUES (CAST(:o AS uuid), CAST(:c AS uuid), 'a@x.test', 'UTC')"),
        {"o": org, "c": cid})
    # TC-5a (task 6077): one insight of the message, and one mark of the owner.
    conn.execute(text(
        "INSERT INTO team_channel_insights (organization_id, channel_id, message_id, kind, "
        "label) SELECT organization_id, channel_id, id, 'promise', 'x' "
        "FROM team_channel_messages WHERE channel_id = CAST(:c AS uuid)"), {"c": cid})
    conn.execute(text(
        "INSERT INTO team_channel_insight_marks (organization_id, insight_id, user_id, state) "
        "SELECT i.organization_id, i.id, r.user_id, 'not_needed' FROM team_channel_insights i "
        "JOIN team_channel_readers r ON r.channel_id = i.channel_id "
        "WHERE i.channel_id = CAST(:c AS uuid)"), {"c": cid})
    # FO-71b (task 6168): the message tags Mira.
    conn.execute(text(
        "INSERT INTO team_channel_tags (organization_id, channel_id, message_id, how) "
        "SELECT organization_id, channel_id, id, 'mention' FROM team_channel_messages "
        "WHERE channel_id = CAST(:c AS uuid)"), {"c": cid})
    # FO-71b part 3 (task 6751): Mira answered it.
    conn.execute(text(
        "INSERT INTO team_channel_answers (organization_id, channel_id, message_id, "
        "message_key, answer_key) SELECT organization_id, channel_id, id, source_key, "
        "'3EB00123456789ABCDEF01' FROM team_channel_messages "
        "WHERE channel_id = CAST(:c AS uuid) LIMIT 1"), {"c": cid})
    # FO-77 (task 5110): a person of the group, a guest that the owner approved,
    # and a person that the owner matched.
    conn.execute(text(
        "INSERT INTO team_channel_participants (organization_id, channel_id, address_kind, "
        "address, source, guest_at, guest_by) SELECT CAST(:o AS uuid), CAST(:c AS uuid), "
        "'wa_id', '919800000001', 'list', now(), id FROM app_user "
        "WHERE organization_id = CAST(:o AS uuid) LIMIT 1"), {"o": org, "c": cid})
    conn.execute(text(
        "INSERT INTO team_chat_member_matches (organization_id, lid, user_id, "
        "set_by) SELECT CAST(:o AS uuid), '300000000000002@lid', id, id FROM app_user "
        "WHERE organization_id = CAST(:o AS uuid) LIMIT 1"), {"o": org})
    # TC-L3 (task 6163): the hash of a person whose messages an admin removed.
    conn.execute(text(
        "INSERT INTO team_channel_forgotten_senders (organization_id, channel_id, sender_hash) "
        "VALUES (CAST(:o AS uuid), CAST(:c AS uuid), repeat('a', 64))"), {"o": org, "c": cid})
    # TC-WA-1 (task 4485): the device of the org, started by the owner, a link
    # of a group and a hole of the record.
    conn.execute(text(
        "INSERT INTO team_chat_wa_devices (organization_id, state, device_jid, started_by) "
        "SELECT CAST(:o AS uuid), 'connected', '15550000001:1@s.whatsapp.net', id "
        "FROM app_user WHERE organization_id = CAST(:o AS uuid) LIMIT 1"), {"o": org})
    conn.execute(text(
        "INSERT INTO team_chat_wa_links (organization_id, channel_id, group_jid, linked_by, "
        "notice_confirmed_at) SELECT CAST(:o AS uuid), CAST(:c AS uuid), "
        "'120363000000000001@g.us', id, now() FROM app_user "
        "WHERE organization_id = CAST(:o AS uuid) LIMIT 1"), {"o": org, "c": cid})
    conn.execute(text(
        "INSERT INTO team_channel_gaps (organization_id, channel_id, reason, from_at, to_at) "
        "VALUES (CAST(:o AS uuid), CAST(:c AS uuid), 'offline', now(), now())"),
        {"o": org, "c": cid})
    # FILES-1a (task 6748): a photo whose object the trigger would keep a key
    # of. A purge writes no key, because the org row is gone then.
    conn.execute(text(
        "INSERT INTO team_channel_files (organization_id, channel_id, message_id, state, kind, "
        "mime, size_bytes, sha256, object_key) SELECT organization_id, channel_id, id, 'stored', "
        "'image', 'image/png', 9, repeat('c', 64), "
        "organization_id || '/team-chats/' || repeat('d', 32) "
        "FROM team_channel_messages WHERE channel_id = CAST(:c AS uuid)"), {"c": cid})
    conn.execute(text(
        "INSERT INTO team_channel_file_drops (organization_id, object_key) "
        "VALUES (CAST(:o AS uuid), 'k')"), {"o": org})


def _chat_counts(conn, org: str) -> dict[str, int]:
    return {
        t: conn.execute(
            text(f"SELECT count(*) FROM {t} WHERE organization_id = "
                 "CAST(:o AS uuid)"), {"o": org},
        ).scalar_one()
        for t in _CHAT_TABLES
    }


class TestTheTeamChatPurge:
    async def test_an_org_with_a_team_chat_purges_whole(self, eng):
        """TC-2a (task 6036). The messages, the readers and the imports of a
        team chat cascade from the tenant and from the channel. The purge of
        one org takes them. The neighbour keeps its own."""
        from acb_auth.offboard import purge_tenant_organization

        victim = f"purge-{uuid.uuid4().hex[:8]}"
        bystander = f"stays-{uuid.uuid4().hex[:8]}"
        with eng.begin() as conn:
            v_org = _seed_org(conn, slug=victim)
            b_org = _seed_org(conn, slug=bystander)
            _seed_team_chat(conn, v_org)
            _seed_team_chat(conn, b_org)
        try:
            async with tenant_engine_scope(_URL):
                receipt = await purge_tenant_organization(slug=victim)
            assert receipt["already_absent"] is False
            with eng.begin() as conn:
                gone = _chat_counts(conn, v_org)
                kept = _chat_counts(conn, b_org)
            assert gone == {t: 0 for t in _CHAT_TABLES}, gone
            assert kept == {t: 1 for t in _CHAT_TABLES}, kept
        finally:
            with eng.begin() as conn:
                _cleanup(conn, slug=victim, org=v_org)
                _cleanup(conn, slug=bystander, org=b_org)


_GROUP_TABLES = ("crm_value_groups", "crm_value_group_members",
                 # CRX 6a (task 2735): an import and its rows.
                 "crm_import_runs", "crm_import_rows",
                 # CRX 6e (task 6132): a tag and one record with it.
                 "crm_tags", "crm_record_tags",
                 # CRX 6d (task 6114): the Recycle bin.
                 "crm_deleted_records",
                 # BRAIN-12b (task 7256): the ids of its old merges.
                 "crm_merged_ids",
                 # CRX 9c (task 6151): the targets.
                 "crm_targets",
                 # CRX 10b (task 6195): an owner rule of a lead list.
                 "crm_lead_assign_rules",
                 # CRX 10g-1 (task 7089): a quote and one line of it.
                 "crm_quotes", "crm_quote_lines",
                 # OI-6b-3 (task 7495): the number of a quote.
                 "crm_quote_numbers",
                 # CRX 10j-4 (task 7564): a quote template.
                 "crm_quote_templates")


def _seed_value_group(conn, org: str) -> None:
    """One value group with one value (CRX 2b), and one import with one row (6a)."""
    conn.execute(text(
        "WITH g AS (INSERT INTO crm_value_groups (organization_id, entity, field_key, "
        "label, label_norm, created_by) VALUES (CAST(:o AS uuid), 'leads', 'lead_source', "
        "'Online', 'online', 'a@x.test') RETURNING id) "
        "INSERT INTO crm_value_group_members (organization_id, entity, field_key, "
        "value_norm, group_id, value) SELECT CAST(:o AS uuid), 'leads', 'lead_source', "
        "'webform', id, 'Web form' FROM g"), {"o": org})
    conn.execute(text(
        "WITH r AS (INSERT INTO crm_import_runs (organization_id, entity, file_name, file_sha, "
        "headers, mapping, total, created_by) VALUES (CAST(:o AS uuid), 'leads', 'a.csv', 'x', "
        "'[]'::jsonb, '[]'::jsonb, 1, 'a@x.test') RETURNING id) "
        "INSERT INTO crm_import_rows (organization_id, run_id, n, cells) "
        "SELECT CAST(:o AS uuid), id, 1, '[]'::jsonb FROM r"), {"o": org})
    conn.execute(text(
        "WITH t AS (INSERT INTO crm_tags (organization_id, name, name_fold, created_by) VALUES "
        "(CAST(:o AS uuid), 'Expo', 'expo', 'a@x.test') RETURNING id) "
        "INSERT INTO crm_record_tags (organization_id, entity, tag_id, record_id) "
        "SELECT CAST(:o AS uuid), 'leads', id, gen_random_uuid() FROM t"), {"o": org})
    conn.execute(text(
        "INSERT INTO crm_deleted_records (organization_id, entity, record_id, title, deleted_by, "
        "record) VALUES (CAST(:o AS uuid), 'leads', gen_random_uuid(), 'A', 'a@x.test', "
        "'{}'::jsonb)"), {"o": org})
    conn.execute(text(
        "INSERT INTO crm_merged_ids (organization_id, entity, gone_id, kept_id, merged_at) VALUES "
        "(CAST(:o AS uuid), 'leads', gen_random_uuid(), gen_random_uuid(), now())"), {"o": org})
    conn.execute(text(
        "INSERT INTO crm_targets (organization_id, period_kind, period_start, amount, currency, "
        "created_by, updated_by) VALUES (CAST(:o AS uuid), 'quarter', DATE '2026-10-01', 900000, "
        "'INR', 'a@x.test', 'a@x.test')"), {"o": org})
    conn.execute(text(
        "INSERT INTO crm_lead_assign_rules (organization_id, kind, emails, created_by) VALUES "
        "(CAST(:o AS uuid), 'member', ARRAY['a@x.test'], 'a@x.test')"), {"o": org})
    conn.execute(text(
        "WITH q AS (INSERT INTO crm_quotes (organization_id, deal_id, idem_key, version, "
        "currency, quote_date, created_by, updated_by) VALUES (CAST(:o AS uuid), "
        "gen_random_uuid(), gen_random_uuid(), 1, 'INR', DATE '2026-12-30', 'a@x.test', "
        "'a@x.test') RETURNING id) INSERT INTO crm_quote_lines (organization_id, quote_id, "
        "position, kind, text) SELECT CAST(:o AS uuid), id, 0, 'note', 'Hello' FROM q"),
        {"o": org})
    conn.execute(text(
        "INSERT INTO crm_quote_numbers (organization_id, deal_id, seq, number) VALUES "
        "(CAST(:o AS uuid), gen_random_uuid(), 1, '0001')"), {"o": org})
    conn.execute(text(
        "INSERT INTO crm_quote_templates (organization_id, name, name_fold, lines, "
        "created_by, updated_by) VALUES (CAST(:o AS uuid), 'Usual', 'usual', '[]'::jsonb, "
        "'a@x.test', 'a@x.test')"), {"o": org})


class TestTheValueGroupPurge:
    async def test_an_org_with_a_value_group_purges_whole(self, eng):
        """CRX 2b (task 6056). A value group cascades from the tenant, and its
        values from the tenant and from the group. The purge of one org takes
        both, and the neighbour keeps its own."""
        from acb_auth.offboard import purge_tenant_organization

        victim = f"purge-{uuid.uuid4().hex[:8]}"
        bystander = f"stays-{uuid.uuid4().hex[:8]}"
        with eng.begin() as conn:
            v_org = _seed_org(conn, slug=victim)
            b_org = _seed_org(conn, slug=bystander)
            _seed_value_group(conn, v_org)
            _seed_value_group(conn, b_org)
        try:
            async with tenant_engine_scope(_URL):
                receipt = await purge_tenant_organization(slug=victim)
            assert receipt["already_absent"] is False
            with eng.begin() as conn:
                left = {
                    (t, name): conn.execute(
                        text(f"SELECT count(*) FROM {t} WHERE organization_id = "
                             "CAST(:o AS uuid)"), {"o": org}).scalar_one()
                    for t in _GROUP_TABLES for name, org in (("gone", v_org), ("kept", b_org))
                }
            assert left == {(t, name): n for t in _GROUP_TABLES
                            for name, n in (("gone", 0), ("kept", 1))}, left
        finally:
            with eng.begin() as conn:
                _cleanup(conn, slug=victim, org=v_org)
                _cleanup(conn, slug=bystander, org=b_org)


class TestTheExclusionCannotGoStale:
    def test_every_organization_id_cascades_to_the_tenant(self, eng):
        """Every column NAMED ``organization_id`` must cascade to the tenant
        ``organization`` table, so the purge's single DELETE reaches it, or be
        named in ``_NOT_TENANT_SCOPED``.

        That set is EMPTY since WS-53 CRM-T1 (2026-10-11). It held the three
        ``crm_*`` tables whose ``organization_id`` was the CRM company record.
        144_crm.sql renamed that column to ``company_id``, and migration 241
        gave all 13 ``crm_*`` tables a cascading tenant key.

        The red arm is deliberate: a NEW tenant table without the cascade FK
        would orphan rows the purge claims to destroy."""
        from acb_auth.offboard import _NOT_TENANT_SCOPED

        with eng.begin() as conn:
            not_cascading = {
                r[0]
                for r in conn.execute(text(
                    "SELECT col.table_name "
                    "FROM information_schema.columns col "
                    "WHERE col.column_name = 'organization_id' "
                    "  AND col.table_schema = 'public' "
                    "  AND col.table_name NOT IN ("
                    "    SELECT rel.relname FROM pg_constraint c "
                    "    JOIN pg_class rel ON rel.oid = c.conrelid "
                    "    JOIN pg_class ref ON ref.oid = c.confrelid "
                    "    JOIN pg_attribute a ON a.attrelid = c.conrelid "
                    "      AND a.attnum = ANY(c.conkey) "
                    "    WHERE c.contype = 'f' "
                    "      AND a.attname = 'organization_id' "
                    "      AND ref.relname = 'organization' "
                    "      AND c.confdeltype = 'c')"
                ))
            }
        assert not _NOT_TENANT_SCOPED
        assert not_cascading == set(_NOT_TENANT_SCOPED), (
            f"organization_id columns outside the cascade: "
            f"{sorted(not_cascading)} — a new tenant table must gain "
            "ON DELETE CASCADE to organization"
        )

    def test_every_crm_table_cascades_from_the_tenant(self, eng):
        """WS-53 CRM-T1: the positive half, so the empty set above is not
        vacuous for the CRM. Each of the 13 ``crm_*`` tables carries an
        ``organization_id`` that cascades from ``organization``. WS-53 CRM-T5
        adds the 14th, ``crm_settings`` (migration 243), whose primary key is
        that column."""
        with eng.begin() as conn:
            cascading = {
                r[0]
                for r in conn.execute(text(
                    "SELECT rel.relname FROM pg_constraint c "
                    "JOIN pg_class rel ON rel.oid = c.conrelid "
                    "JOIN pg_class ref ON ref.oid = c.confrelid "
                    "JOIN pg_attribute a ON a.attrelid = c.conrelid "
                    "  AND a.attnum = ANY(c.conkey) "
                    "WHERE c.contype = 'f' AND a.attname = 'organization_id' "
                    "  AND ref.relname = 'organization' "
                    "  AND c.confdeltype = 'c' "
                    "  AND starts_with(rel.relname, 'crm_')"
                ))
            }
        assert cascading == {
            "crm_activities", "crm_auto_lead_cursors", "crm_business_rules",
            "crm_change_log", "crm_companies",
            "crm_contacts", "crm_convert_mappings", "crm_deal_contacts", "crm_deal_statuses",
            "crm_deals", "crm_digests", "crm_field_defs", "crm_field_fill", "crm_field_rules",
            "crm_field_sections",
            # CRM-FORMS S2 (task 4936, migration 612): the web forms and their
            # submissions.
            "crm_form_submissions", "crm_forms",
            # CRM-FORMS WF-4 LP-3 (task 5900, migration 702): the pictures.
            "crm_form_pictures",
            # CRM-FORMS WF-3c (task 6092, migration 715): the old versions of a form.
            "crm_form_versions",
            # CRM-FORMS S4 (task 1439, migration 622): the consent records.
            "crm_consents",
            # CRM-FORMS S13b (task 5349, migration 644): the thank-you mail queue.
            "crm_form_mails",
            # CRX 6a (task 2735): the imports.
            "crm_import_rows", "crm_import_runs",
            # CRX 6d (task 6114): the Recycle bin.
            "crm_deleted_records",
            # BRAIN-12b (task 7256): the ids of its old merges.
            "crm_merged_ids",
            # CRX 9c (task 6151): the targets.
            "crm_targets",
            # CRX 10b (task 6195): the rules of a new lead's owner.
            "crm_lead_assign_rules",
            "crm_lead_pipeline_stages",
            "crm_lead_statuses",
            "crm_leads",
            "crm_lost_reasons", "crm_mapping_plans", "crm_module_records",
            "crm_note_labels", "crm_note_vectors", "crm_pipeline_stages",
            "crm_pipelines",
            # CRX 10g-1 (task 7089): the quotes of the deals.
            "crm_quote_lines", "crm_quotes", "crm_quote_numbers", "crm_quote_templates",
            # CRX 6e (task 6132): the tags of the records.
            "crm_record_tags", "crm_tags",
            "crm_settings", "crm_source_profiles", "crm_status_changes",
            "crm_sync_cursors", "crm_sync_runs",
            # CRX 2b (task 6056): the value groups of a field.
            "crm_value_group_members", "crm_value_groups",
            "crm_views", "crm_zoho_tombstones",
        }
