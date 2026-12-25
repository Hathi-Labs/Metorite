-- 045 — was the member of this AI call proved, or only named?
--
-- Spec: seat_plans.md §4 rule 9 and §11.1 (slice PLN-6a). Metorite task 1285.
--
-- The gateway checks the signed proof of a member and sends the answer with
-- each call. The Console used it to pick the org and then dropped it. A seat
-- allowance must draw on a proven member only, so the usage row keeps it now.
--
-- TRUE: the holder of the API key said that it verified the proof. On a
-- deployment key the Console also asks for a membership row, of any status. On
-- an org key (cc_live) it asks for none, so there TRUE is only a claim of that
-- key holder. So PLN-7 must check for an active member with a live seat before
-- it reads the column.
-- FALSE: the call named nobody, or it named a member with no proof.
-- NULL: the row is older than this file, or its writer does not say. Read NULL
-- as "not proved".
--
-- Nothing reads the column yet. PLN-7 will.
--
-- R6: expand only. The column is nullable with no default, so the ALTER does
-- not rewrite the table. Old code writes no value. It replays safely.
-- R1: 044 is the highest number on disk at build time. Check again at merge.
--
-- This file contains no per-cent character, for the reason 003 gives.
--
-- Fences: tests/unit/test_customer_console_router.py::TestTheUsageRowKeepsTheProof
-- (R8) and tests/unit/test_member_paths_send_proof.py.

ALTER TABLE usage_event
    ADD COLUMN IF NOT EXISTS member_proven BOOLEAN;

COMMENT ON COLUMN usage_event.member_proven IS
    'TRUE when the holder of the API key says that it verified the signed proof '
    'of user_email. NULL means that the writer did not say. Only TRUE may draw a '
    'seat allowance, and only for an active member with a live seat.';
