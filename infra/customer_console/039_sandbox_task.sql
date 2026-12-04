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
-- **`sandbox_step` holds one row for each admitted step** (review of
-- 2026-12-04). The admit writes it in the transaction of the hold. The record
-- reads the org, the box, the member and the run from it, and never from its
-- own caller or body. So a key of another box, or another member, cannot
-- record the step. A suspend between the admit and the record cannot make the
-- step free. The table is global, as every Console table is, and each row
-- carries `organization_id`, as `usage_event` does.
--
-- R6: expand only. Two INSERT rows and one new table. Rename nothing. Drop
-- nothing. Idempotent: `ON CONFLICT (slug) DO NOTHING` on both rows and
-- `IF NOT EXISTS` on the table, so a replay changes nothing.
-- R1: 039 was free on main on 2026-12-04, and main holds 040. The applier
-- runs every file on each deploy, so 039 after 040 is safe: neither file
-- reads the other. Check again at merge.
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

CREATE TABLE IF NOT EXISTS sandbox_step (
    -- Minted by the admit as `sbx-<kind>-<uuid4>`. The primary key, so one id
    -- names one step in the whole Console.
    request_id      TEXT PRIMARY KEY
                    CHECK (request_id ~ '^sbx-(build|run|compute)-'),
    organization_id UUID NOT NULL REFERENCES organization (id) ON DELETE CASCADE,
    -- The box of the key that admitted the step. Only a key of this box may
    -- record it.
    deployment_id   UUID NOT NULL REFERENCES deployment (id),
    -- The proven member of the admit. Only this member may record it. CITEXT,
    -- as `user_identity.email`.
    member          CITEXT NOT NULL,
    run_id          TEXT,
    kind            TEXT NOT NULL CHECK (kind IN ('build', 'run', 'compute')),
    budget_s        INTEGER NOT NULL CHECK (budget_s > 0),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS sandbox_step_org_idx
    ON sandbox_step (organization_id, created_at);

COMMENT ON TABLE sandbox_step IS
    'One admitted sandbox step (SBX-7a). The record bills the org of this row, '
    'for its run, and only for the same box and the same member.';
