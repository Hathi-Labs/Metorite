-- 046 — a caller who left before the provider sent its usage.
--
-- Spec: `project-docs/specs/credit_pricing.md` section 3.2a (task 3638).
--
-- ⚠️ Do not write a bare percent sign in this file. Migration 023 says why.
--
-- A provider sends the usage counts last. When the caller stops a stream
-- before that frame, the Router has no counts. The owner's rule of 2026-09-05
-- then applies: bill zero, never estimate, and record the fault so that it is
-- countable. Until this file the row said `usage_unreadable`, which is the code
-- for a provider that we cannot read. So each stopped draft looked like a
-- broken provider, and a real broken provider was hidden among them.
--
-- `client_left` is the code for that case. It is mostly normal traffic, so it is
-- never an alarm. The operator report counts it apart (`store.unbilled_fleet_total`).
--
-- R6: expand only. A wider CHECK admits each old row and each row that the old
-- code writes. The deploy applies this file before it restarts the service.
--
-- ⚠️ GUARDED, because the ladder replays each file on each deploy. An unguarded
-- drop and add scans `usage_event` under ACCESS EXCLUSIVE at each release.
--
-- ⚠️ Only roll forward. An older commit cannot run the ladder after the first
-- `client_left` row, because its file 026 has no guard.
--
-- ⚠️ A later migration that widens this CHECK must keep all three codes, and it
-- must have the same guard. `store.METERING_FAULTS` names the same codes.
--
-- R1: 045 was the highest number on disk at build time. Check again at merge.
--
-- Fence (R7): `tests/unit/test_customer_console_stream_left.py` (R8).

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'usage_event_metering_fault_known'
          AND strpos(pg_get_constraintdef(oid), 'client_left') > 0
    ) THEN
        ALTER TABLE usage_event
            DROP CONSTRAINT IF EXISTS usage_event_metering_fault_known;
        ALTER TABLE usage_event ADD CONSTRAINT usage_event_metering_fault_known
            CHECK (
                metering_fault IS NULL
                OR metering_fault IN (
                    'usage_partition',
                    'usage_unreadable',
                    'client_left'
                )
            );
    END IF;
END $$;

COMMENT ON COLUMN usage_event.metering_fault IS
    'Why this call could not be metered, from a closed vocabulary. NULL means '
    'the meter worked. "usage_partition" means the counts contradicted each '
    'other. "usage_unreadable" means the provider reported nothing we '
    'recognise. "client_left" means the caller stopped the stream before the '
    'provider sent its usage: mostly normal traffic, and never an alarm. ⚠️ This is '
    'NOT refusal_reason: the call SERVED, so every read that COUNTS calls must '
    'keep counting this row. Only its billed_credits are zero, and that zero '
    'is money we chose to absorb rather than money the customer owed.';
