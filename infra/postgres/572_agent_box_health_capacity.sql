-- ============================================================================
-- 572_agent_box_health_capacity.sql — the capacity fields of the machine
-- record (MCAP-1, Metorite task 4489, epic 4487, agent_coordination.md
-- §3.12.19).
--
-- What: ten nullable columns on the machine record of SW-77a (migration 539):
--       the total memory, the lowest free memory of the last 15 minutes, the
--       logical CPU count, the CPU use of the last minute and its peak of the
--       last 15 minutes, the total disk, the busiest disk, the operating
--       system, the display label of the machine and the version of the
--       reporter. Three CHECKs hold the ranges, the closed OS list and the
--       text rule.
-- Why:  the record cannot show "% used" or "room for N" without a total and
--       a CPU figure (§3.12.19, gap 2). The reporter of MCAP-1
--       (scripts/machine_health_report.py) sends them through the MCP tool
--       report_box_health, the one channel of SW-77a.
-- Depends on: 539_agent_box_health.sql (the table).
--
-- Expand only (R6): ADD COLUMN IF NOT EXISTS with no default and no backfill.
-- Old code does not name the new columns, so they stay NULL until the new
-- code writes them. No rename, no drop, no new table, no policy change. Each CHECK goes in NOT
-- VALID inside a guard on pg_constraint, and then the file validates it. A
-- second run adds nothing, and VALIDATE of a valid CHECK does nothing.
-- Tenant-scoped (R5): the table keeps its organization_id, FORCE row level
-- security and its policy from 539. The writer still takes the org from the
-- bound tenant and the connection from the token row.
--
-- Untrusted values: each column is display data of the box. The CHECKs hold
-- the same rules as acb_auth/agent_oauth.py (`BOX_*`), which the route and the
-- edge check first (422). The label and the version refuse each control
-- character (Cc) and each format character (Cf), such as a bidi override:
-- the class is `agent_oauth.box_text_refused` in Postgres escapes, and the
-- file holds no raw format character. The class leaves out NUL, which a
-- text value cannot hold. The percent columns are NUMERIC(5, 2), as load_1m is
-- NUMERIC: a REAL column reads 12.3 back as 12.300000190734863.
--
-- The number (R1): the branch took 551 when main's top was 541. Main then
-- took 550 to 554, and open branches held 555 and 557, so the fix round
-- renumbered it to 558. Main then took 558 and PR 3171 held 560, so it
-- moved to 561, and then to 567 on the box ledger (scripts/renumber_migration.sh). Re-check it at
-- merge. Pinned by
-- tests/unit/test_agent_box_health_r8.py, which finds this file by CONTENT,
-- never by number.
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE agent_box_health
    ADD COLUMN IF NOT EXISTS mem_total_mb        INTEGER,
    ADD COLUMN IF NOT EXISTS mem_free_min_15m_mb INTEGER,
    ADD COLUMN IF NOT EXISTS cpu_count           INTEGER,
    ADD COLUMN IF NOT EXISTS cpu_pct             NUMERIC(5, 2),
    ADD COLUMN IF NOT EXISTS cpu_pct_peak_15m    NUMERIC(5, 2),
    ADD COLUMN IF NOT EXISTS disk_total_mb       INTEGER,
    ADD COLUMN IF NOT EXISTS disk_busy_pct       NUMERIC(5, 2),
    ADD COLUMN IF NOT EXISTS os                  TEXT,
    ADD COLUMN IF NOT EXISTS host_label          TEXT,
    ADD COLUMN IF NOT EXISTS reporter_version    TEXT;

DO $checks$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = to_regclass('agent_box_health')
           AND conname = 'agent_box_health_capacity'
    ) THEN
        ALTER TABLE agent_box_health ADD CONSTRAINT agent_box_health_capacity CHECK (
            (mem_total_mb IS NULL OR mem_total_mb BETWEEN 0 AND 10000000)
            AND (mem_free_min_15m_mb IS NULL OR mem_free_min_15m_mb BETWEEN 0 AND 10000000)
            AND (cpu_count IS NULL OR cpu_count BETWEEN 1 AND 1024)
            AND (cpu_pct IS NULL OR cpu_pct BETWEEN 0 AND 100)
            AND (cpu_pct_peak_15m IS NULL OR cpu_pct_peak_15m BETWEEN 0 AND 100)
            AND (disk_total_mb IS NULL OR disk_total_mb BETWEEN 0 AND 10000000)
            AND (disk_busy_pct IS NULL OR disk_busy_pct BETWEEN 0 AND 100)
        ) NOT VALID;
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = to_regclass('agent_box_health')
           AND conname = 'agent_box_health_os'
    ) THEN
        ALTER TABLE agent_box_health ADD CONSTRAINT agent_box_health_os CHECK (
            os IS NULL OR os IN ('linux', 'windows', 'macos')
        ) NOT VALID;
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = to_regclass('agent_box_health')
           AND conname = 'agent_box_health_labels'
    ) THEN
        ALTER TABLE agent_box_health ADD CONSTRAINT agent_box_health_labels CHECK (
            (host_label IS NULL
             OR (char_length(host_label) BETWEEN 1 AND 60
                 AND host_label !~ '[\x01-\x1f\x7f-\x9f\xad\u0600-\u0605\u061c\u06dd\u070f\u0890-\u0891\u08e2\u180e\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u206f\ufeff\ufff9-\ufffb\U000110bd\U000110cd\U00013430-\U0001343f\U0001bca0-\U0001bca3\U0001d173-\U0001d17a\U000e0001\U000e0020-\U000e007f]'))
            AND (reporter_version IS NULL
                 OR (char_length(reporter_version) BETWEEN 1 AND 20
                     AND reporter_version !~ '[\x01-\x1f\x7f-\x9f\xad\u0600-\u0605\u061c\u06dd\u070f\u0890-\u0891\u08e2\u180e\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u206f\ufeff\ufff9-\ufffb\U000110bd\U000110cd\U00013430-\U0001343f\U0001bca0-\U0001bca3\U0001d173-\U0001d17a\U000e0001\U000e0020-\U000e007f]'))
        ) NOT VALID;
    END IF;
END
$checks$;

ALTER TABLE agent_box_health VALIDATE CONSTRAINT agent_box_health_capacity;
ALTER TABLE agent_box_health VALIDATE CONSTRAINT agent_box_health_os;
ALTER TABLE agent_box_health VALIDATE CONSTRAINT agent_box_health_labels;

COMMIT;
