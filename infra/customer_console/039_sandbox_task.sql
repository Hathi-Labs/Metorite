-- 039 — the `sandbox` task, and the one hidden tier that prices it.
--
-- Spec: `agent_sandbox.md` §12.9 (SBX-7a, task 3806) decision 10, and §10.
--
-- 🔴 **Sandbox time is AI work, so it meters through the one usage ledger.**
-- A step is one container lease, in wall seconds. The two Console doors
-- `POST /sandbox/steps/admit` and `POST /sandbox/steps/record` price it from
-- the card `(tier-sandbox, sandbox)`. The gateway sends seconds and never
-- credits.
--
-- **The unit is `seconds`.** No backend measures CPU time yet, so the unit is
-- the wall time of one lease, rounded up. vCPU-seconds wait for SBX-7d.
--
-- **`tier-sandbox` is hidden.** A member never picks a sandbox tier. The app
-- picks the task, as 033 did for `tier-decide`.
--
-- ⚠️ **This migration seeds NO rate row, and no binding.** The price is the
-- owner's act (SBX-G6, O-a). With no card in effect, the admit door answers
-- 409 `sandbox_unpriced`, so a step fails closed. An absorbed card ("beta is
-- free") is a row the owner inserts, never an agent. No model serves the
-- task, so it takes no `model_capability` and no `tier_binding` row.
--
-- R6: expand only. Two INSERT rows. Rename nothing. Drop nothing.
-- Idempotent: `ON CONFLICT (slug) DO NOTHING` on both rows, so a replay
-- changes nothing.
-- R1: 038 is the highest number on main at build time. Check again at merge.
--
-- Fences: tests/unit/test_customer_console_sql.py::TestTheSandboxTask and
-- tests/unit/test_customer_console_sandbox_meter.py.

INSERT INTO task_catalog (slug, label, natural_unit, sort_order) VALUES
    ('sandbox', 'Sandbox time', 'seconds', 100)
ON CONFLICT (slug) DO NOTHING;

INSERT INTO tier_catalog (slug, label, blurb, sort_order, task, customer_visible)
VALUES (
    'tier-sandbox',
    'Sandbox',
    'Code that runs in a sandbox, priced by the second.',
    130,
    'sandbox',
    FALSE
)
ON CONFLICT (slug) DO NOTHING;
