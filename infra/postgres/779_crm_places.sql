-- ============================================================================
-- 779_crm_places.sql — a place on each lead, contact and company (CRX rung
-- 11a, task 6240, epic 2732).
--
-- What: ten columns on `crm_leads`, `crm_contacts` and `crm_companies`:
--   * `country_code`  ISO 3166-1 alpha-2, such as IN.
--   * `state_code`    ISO 3166-2 code of the state, such as KA (India only).
--   * `state_name`    the state, by the names of the DataMeet state map.
--   * `district`      the district of a PIN code.
--   * `city`, `pin`   as a person typed them, or as a PIN filled them.
--   * `lat`, `lng`    the point: the middle of a PIN code or of a city.
--   * `place_precision`  pin, district, city, state or country: the finest part
--                        known. A placeholder PIN with no city is `district`.
--   * `place_source`     typed, pin, gstin, form or import: where it came from.
--   Two indexes per table: the state of an org, case-free (the place filter and the
--   regions of the map), and the records that have a point (the map, 11d).
-- Why:  `crm_complete.md` §18, slice 11a. No record had a place column, so the
--       CRM could not filter by place or draw a map. Only
--       `gateway/routes/crm/places.py` fills the columns, from the lookup files
--       of `gateway/places_data`, for an org on `CRM_PLACES_ORGS`. A deal
--       reads the place of its company at query time, so `crm_deals` gets no
--       column.
-- Depends on: 144_crm.sql (the three tables), 241_crm_tenancy.sql (their
--             `organization_id` and FORCE RLS policy).
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * The deploy applies this file before it restarts the services. The old
--     gateway names none of the columns, and each one is nullable with no
--     default, so its INSERT and its UPDATE work as before. Its `SELECT *`
--     reads ten more columns, and the row mapper reads only the fields of its
--     models. Postgres rewrites no row.
--   * No backfill. Slice 11b fills the places of the records that exist, as a
--     preview first. It renames nothing and drops nothing.
--
-- ── The locks ──────────────────────────────────────────────────────────────
--
-- Each table is its own transaction. The ALTER holds ACCESS EXCLUSIVE for the
-- catalog change only, and each CHECK goes in NOT VALID, with no scan. After
-- the COMMIT, the VALIDATE takes SHARE UPDATE EXCLUSIVE, which lets each read
-- and write go on. The index builds take SHARE: a read goes on, and a write
-- waits for the build. The largest CRM holds 2,047 leads (2026-12-12), so a
-- build takes milliseconds. CONCURRENTLY is not used: a failed one leaves an
-- invalid index, which IF NOT EXISTS keeps. The file sets `lock_timeout`
-- first, and the runner tries the whole file again on a lock timeout.
--
-- Idempotent: ADD COLUMN IF NOT EXISTS, CREATE INDEX IF NOT EXISTS, and each
--   CHECK guarded on pg_constraint. A second run changes nothing.
-- Tenant-scoped (R5): no new table. The policies of 241 cover the columns.
-- Personal data (DPDP): a place is on the row of its record, so the delete of
--   the record takes it.
-- The number was booked for this branch (crm-laptop 6240, R1). Check it again
--   at merge.
-- Fence: tests/unit/test_crm_places_r8.py (R8, finds this file by CONTENT,
--   never by number).
-- ============================================================================

SET lock_timeout = '5s';

-- ── The columns and the CHECKs, one table at a time ────────────────────────

BEGIN;

ALTER TABLE crm_leads
    ADD COLUMN IF NOT EXISTS country_code TEXT NULL,
    ADD COLUMN IF NOT EXISTS state_code TEXT NULL,
    ADD COLUMN IF NOT EXISTS state_name TEXT NULL,
    ADD COLUMN IF NOT EXISTS district TEXT NULL,
    ADD COLUMN IF NOT EXISTS city TEXT NULL,
    ADD COLUMN IF NOT EXISTS pin TEXT NULL,
    ADD COLUMN IF NOT EXISTS lat DOUBLE PRECISION NULL,
    ADD COLUMN IF NOT EXISTS lng DOUBLE PRECISION NULL,
    ADD COLUMN IF NOT EXISTS place_precision TEXT NULL,
    ADD COLUMN IF NOT EXISTS place_source TEXT NULL;

DO $check$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'crm_leads_place_precision'
                   AND conrelid = 'crm_leads'::regclass) THEN
        ALTER TABLE crm_leads ADD CONSTRAINT crm_leads_place_precision CHECK (
            place_precision IS NULL
            OR place_precision IN ('pin', 'district', 'city', 'state', 'country')) NOT VALID;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'crm_leads_place_source'
                   AND conrelid = 'crm_leads'::regclass) THEN
        ALTER TABLE crm_leads ADD CONSTRAINT crm_leads_place_source CHECK (
            place_source IS NULL
            OR place_source IN ('typed', 'pin', 'gstin', 'form', 'import')) NOT VALID;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'crm_leads_place_point'
                   AND conrelid = 'crm_leads'::regclass) THEN
        ALTER TABLE crm_leads ADD CONSTRAINT crm_leads_place_point CHECK (
            (lat IS NULL) = (lng IS NULL)
            AND (lat IS NULL OR (lat BETWEEN -90 AND 90 AND lng BETWEEN -180 AND 180)))
            NOT VALID;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'crm_leads_place_country'
                   AND conrelid = 'crm_leads'::regclass) THEN
        ALTER TABLE crm_leads ADD CONSTRAINT crm_leads_place_country CHECK (
            country_code IS NULL OR country_code ~ '^[A-Z]{2}$') NOT VALID;
    END IF;
END
$check$;

COMMIT;

BEGIN;

ALTER TABLE crm_contacts
    ADD COLUMN IF NOT EXISTS country_code TEXT NULL,
    ADD COLUMN IF NOT EXISTS state_code TEXT NULL,
    ADD COLUMN IF NOT EXISTS state_name TEXT NULL,
    ADD COLUMN IF NOT EXISTS district TEXT NULL,
    ADD COLUMN IF NOT EXISTS city TEXT NULL,
    ADD COLUMN IF NOT EXISTS pin TEXT NULL,
    ADD COLUMN IF NOT EXISTS lat DOUBLE PRECISION NULL,
    ADD COLUMN IF NOT EXISTS lng DOUBLE PRECISION NULL,
    ADD COLUMN IF NOT EXISTS place_precision TEXT NULL,
    ADD COLUMN IF NOT EXISTS place_source TEXT NULL;

DO $check$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'crm_contacts_place_precision'
                   AND conrelid = 'crm_contacts'::regclass) THEN
        ALTER TABLE crm_contacts ADD CONSTRAINT crm_contacts_place_precision CHECK (
            place_precision IS NULL
            OR place_precision IN ('pin', 'district', 'city', 'state', 'country')) NOT VALID;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'crm_contacts_place_source'
                   AND conrelid = 'crm_contacts'::regclass) THEN
        ALTER TABLE crm_contacts ADD CONSTRAINT crm_contacts_place_source CHECK (
            place_source IS NULL
            OR place_source IN ('typed', 'pin', 'gstin', 'form', 'import')) NOT VALID;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'crm_contacts_place_point'
                   AND conrelid = 'crm_contacts'::regclass) THEN
        ALTER TABLE crm_contacts ADD CONSTRAINT crm_contacts_place_point CHECK (
            (lat IS NULL) = (lng IS NULL)
            AND (lat IS NULL OR (lat BETWEEN -90 AND 90 AND lng BETWEEN -180 AND 180)))
            NOT VALID;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'crm_contacts_place_country'
                   AND conrelid = 'crm_contacts'::regclass) THEN
        ALTER TABLE crm_contacts ADD CONSTRAINT crm_contacts_place_country CHECK (
            country_code IS NULL OR country_code ~ '^[A-Z]{2}$') NOT VALID;
    END IF;
END
$check$;

COMMIT;

BEGIN;

ALTER TABLE crm_companies
    ADD COLUMN IF NOT EXISTS country_code TEXT NULL,
    ADD COLUMN IF NOT EXISTS state_code TEXT NULL,
    ADD COLUMN IF NOT EXISTS state_name TEXT NULL,
    ADD COLUMN IF NOT EXISTS district TEXT NULL,
    ADD COLUMN IF NOT EXISTS city TEXT NULL,
    ADD COLUMN IF NOT EXISTS pin TEXT NULL,
    ADD COLUMN IF NOT EXISTS lat DOUBLE PRECISION NULL,
    ADD COLUMN IF NOT EXISTS lng DOUBLE PRECISION NULL,
    ADD COLUMN IF NOT EXISTS place_precision TEXT NULL,
    ADD COLUMN IF NOT EXISTS place_source TEXT NULL;

DO $check$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'crm_companies_place_precision'
                   AND conrelid = 'crm_companies'::regclass) THEN
        ALTER TABLE crm_companies ADD CONSTRAINT crm_companies_place_precision CHECK (
            place_precision IS NULL
            OR place_precision IN ('pin', 'district', 'city', 'state', 'country')) NOT VALID;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'crm_companies_place_source'
                   AND conrelid = 'crm_companies'::regclass) THEN
        ALTER TABLE crm_companies ADD CONSTRAINT crm_companies_place_source CHECK (
            place_source IS NULL
            OR place_source IN ('typed', 'pin', 'gstin', 'form', 'import')) NOT VALID;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'crm_companies_place_point'
                   AND conrelid = 'crm_companies'::regclass) THEN
        ALTER TABLE crm_companies ADD CONSTRAINT crm_companies_place_point CHECK (
            (lat IS NULL) = (lng IS NULL)
            AND (lat IS NULL OR (lat BETWEEN -90 AND 90 AND lng BETWEEN -180 AND 180)))
            NOT VALID;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'crm_companies_place_country'
                   AND conrelid = 'crm_companies'::regclass) THEN
        ALTER TABLE crm_companies ADD CONSTRAINT crm_companies_place_country CHECK (
            country_code IS NULL OR country_code ~ '^[A-Z]{2}$') NOT VALID;
    END IF;
END
$check$;

COMMIT;

COMMENT ON COLUMN crm_leads.place_precision IS
    'CRX 11a (task 6240): pin, city, state or country, the finest part of the '
    'place. Only gateway/routes/crm/places.py writes the place columns. '
    'crm_complete.md 18.';
COMMENT ON COLUMN crm_contacts.place_precision IS
    'CRX 11a (task 6240): pin, city, state or country, the finest part of the '
    'place. Only gateway/routes/crm/places.py writes the place columns. '
    'crm_complete.md 18.';
COMMENT ON COLUMN crm_companies.place_precision IS
    'CRX 11a (task 6240): pin, city, state or country, the finest part of the '
    'place. Only gateway/routes/crm/places.py writes the place columns. '
    'crm_complete.md 18.';

-- ── The VALIDATE, after the catalog change committed ───────────────────────

DO $validate$
DECLARE
    c RECORD;
BEGIN
    FOR c IN
        SELECT conrelid::regclass::text AS tbl, conname
          FROM pg_constraint
         WHERE conrelid IN ('crm_leads'::regclass, 'crm_contacts'::regclass,
                            'crm_companies'::regclass)
           AND conname IN (
               'crm_leads_place_precision', 'crm_leads_place_source',
               'crm_leads_place_point', 'crm_leads_place_country',
               'crm_contacts_place_precision', 'crm_contacts_place_source',
               'crm_contacts_place_point', 'crm_contacts_place_country',
               'crm_companies_place_precision', 'crm_companies_place_source',
               'crm_companies_place_point', 'crm_companies_place_country')
           AND NOT convalidated
    LOOP
        EXECUTE format('ALTER TABLE %s VALIDATE CONSTRAINT %I', c.tbl, c.conname);
    END LOOP;
END
$validate$;

-- ── The indexes ────────────────────────────────────────────────────────────

-- The place filter by state (it reads case-free), and the regions of the map.
CREATE INDEX IF NOT EXISTS idx_crm_leads_place_state
    ON crm_leads (organization_id, lower(state_name));
CREATE INDEX IF NOT EXISTS idx_crm_contacts_place_state
    ON crm_contacts (organization_id, lower(state_name));
CREATE INDEX IF NOT EXISTS idx_crm_companies_place_state
    ON crm_companies (organization_id, lower(state_name));

-- The records that have a point: the points of the map (11d).
CREATE INDEX IF NOT EXISTS idx_crm_leads_place_point
    ON crm_leads (organization_id, lat, lng) WHERE lat IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_crm_contacts_place_point
    ON crm_contacts (organization_id, lat, lng) WHERE lat IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_crm_companies_place_point
    ON crm_companies (organization_id, lat, lng) WHERE lat IS NOT NULL;
