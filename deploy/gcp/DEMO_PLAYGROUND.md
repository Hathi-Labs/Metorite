# The Kaveri demo playground on the Aroh test stack

AROH-DEMO S7, task 6286. This page tells how the test VM `aroh-app-test`
seeds the made-up company Kaveri Precision Industries, and which flags it
turns on for that company. `scripts/demo_seed/aroh_mfg` holds the seed. All
data of the seed is made up.

Fence: `tests/unit/test_gcp_demo_playground.py`.

## 1. The switch

One instance metadata key turns the playground on.

| Key | Default | Meaning |
|---|---|---|
| `aroh-demo-playground` | not set (off) | Exactly `on` turns the playground on, on a stack with `aroh-seed=demo`. Any other value is off, and that includes `ON`, ` on` and `on` with a newline. A stack with `aroh-seed=none` never reads the key |

`infra.sh` does not write this key. A person sets it on the test VM:

    gcloud compute instances add-metadata aroh-app-test --project metorite-513907 --metadata aroh-demo-playground=on

Then the person runs `infra.sh redeploy <commit SHA>`. `infra.sh configure` keeps the key,
because it adds keys and removes none. To turn the playground off, set the
key to `off` and redeploy. The Kaveri rows stay in the database until a
person removes them.

## 2. The flags

With the key `on`, `render_env.sh` writes these lines in the env file of the
gateway. With the key off, each list is blank and each switch is `false`.
These are the defaults of the gateway, so production renders as before.

- `CRM_ORGS` and `KNOWLEDGE_ORGS` get the Kaveri org id once, after the ids
  of `aroh-crm-orgs` and `aroh-knowledge-orgs`. The render keeps those ids.
- `TEAM_CHATS_ORGS`, `STUDIO_ORGS` and `COMPANY_MAP_ORGS` hold the Kaveri org
  id alone.
- `ARTIFACT_REGISTRY_ENABLED=true` and `CALENDAR_EVENTS=true`. These two
  apply to every org of the box.
- `NEXT_PUBLIC_CALENDAR_EVENTS=1` is in `workbench.env.local.template`
  already, on both stacks.
- Kaveri goes in `ASSISTANT_CHAT_SUMMARY_ORGS` only when the demo AI is on
  (§5), because that list spends model credits.

The org id is `AROH_DEMO_ORG_ID` in `gcp.conf`. It must equal `ORG_ID` of
`scripts/demo_seed/aroh_mfg/world.py`, and the fence checks that they are equal.
`gcp.prod.conf` has no such line.

## 3. Step 8e of `deploy.sh`

**Where it sits.** The code of step 8e comes right after step 8, and before
steps 8c and 8d. Step 8 seeds the orgs Kite and Northwind, and the guard of
the Kaveri seed needs both. The services are up by then. Steps 8c and 8d
stay together, so the tests of step 8d read the same text as before.

**The gates.** The step runs the seed only when all of these hold.

1. `aroh-seed` is `demo`. `seed_mode` allows `demo` in `metorite-513907`
   only.
2. `aroh-demo-playground` is exactly `on`.
3. The VM is `aroh-app-test`, the `AROH_VM` of `gcp.conf`, in the project
   `metorite-513907`. `aroh-acb-env` is not `prod`. The app URL and the API
   URL name no production host.

If gate 1 or gate 2 fails, the step reads no secret, starts no forward and
runs no seed. If gate 3 fails while the key is `on`, the step stops the
deploy.

**The cleared environment.** The seed runs as `acb`. The acb shell reads the
database password and the gateway token from the env file into plain shell
variables. Then it unsets every exported name, the names of `sudo` too. Then
it exports only these names, and it starts uv with `exec`:

- `PATH`, `HOME`, `LANG=C.UTF-8`, `PYTHONUTF8` and `PYTHONIOENCODING`,
- `AROH_DEMO_STACK=aroh-app-test`,
- `DEMO_DATABASE_URL`, `DEMO_GATEWAY_URL` and `DEMO_GATEWAY_TOKEN`.

Each value goes in with `export`, a builtin, so no secret is on a command
line. No `PGHOST`, no proxy variable and no production URL reaches the seed.
The seed guard (`aroh_mfg/guard.py`) refuses each of them. `deploy.sh` holds
no `env -i`, because that puts each value on a command line.

**The database.** The seed reaches Cloud SQL through a loopback forward on
`127.0.0.1:15433`, as step 8 does. TLS goes end to end. The CA file goes in
the database URL as `sslrootcert`. The forward stops by its PID after the
seed.

**The state lines.** The step prints one of these lines:

- `AROH-DEMO org=none state=skipped` when a gate is off,
- `AROH-DEMO org=<id> state=seeded` after a good run,
- `AROH-DEMO org=<id> state=failed rc=<n>` after a failed run.

**The failure.** A failed seed stops the deploy, as a failed seed does in
step 8. The log masks the password of each database URL. A seed that runs
for more than 30 minutes stops with exit 124.

**The recovery.** A line `AROH-DEMO ... state=failed` means that the deploy
stopped in step 8e. Steps 8c, 8d and 9 did not run, so the release prints
no `AROH-DEPLOYED` line. To get a clean deploy again:

1. Read the seed lines above the `state=failed` line for the cause.
2. Set the key to off:

       gcloud compute instances add-metadata aroh-app-test --project metorite-513907 --metadata aroh-demo-playground=off

3. Run `infra.sh redeploy <commit SHA>`. Step 8e then prints `state=skipped`, and the
   deploy goes on.
4. Repair the cause, set the key to `on` again, and redeploy.

The common cause: the owner of the Kaveri seed already holds an active
membership in another org of the test stack. The seed never moves a person
out of an org, so it stops. A person removes that membership in the app, or
the seed takes another owner.

The render also turns the playground off on a VM that is not
`aroh-app-test`. A second VM in the test project with both keys set gets
blank lists and false switches, and the render prints a note.

## 4. The reset

Each run resets the rows that the seed owns, then writes them again. All
dates move with the day of the run. So a redeploy is the reset.

## 5. The demo AI

AROH-DEMO S10, task 6305. One line in `gcp.conf` turns on the AI of Kaveri:
the ten prompts of `scripts/demo_seed/aroh_mfg/check_ai.py`, the chat
summaries, and the read route of the email insights. Fence:
`tests/unit/test_aroh_demo_ai_wiring.py`.

| `AROH_DEMO_AI` | Meaning |
|---|---|
| `off` | The default. The render writes the same values as before |
| `vendor` | The Console calls a vendor with a key that a person connects in the operator console |
| `vertex` | The Console calls Gemini on Vertex, signed with the identity of the VM. It needs the change of the metadata guard first (below) |

Any other value stops the render. The VM reads the line from its own clone
at each boot, and only inside the playground gate of §1. So a change needs a
merge and then `infra.sh redeploy <commit SHA>`. It needs no `configure`. The
production VM never passes the gate, so it reads nothing new. `gcp.prod.conf`
has no such line.

### The approval

🔴 `settings.py` marks `EMAIL_INSIGHTS` as owner only, and `env_guard.py`
marks `ASSISTANT_CHAT_SUMMARY_ORGS` the same way. Both cost money. So a
change from `off` to `vendor` or `vertex` needs a named approver first.
Record the name and the date on task 6305 before anyone makes the change.

### What the render writes

With `vendor` or `vertex`, the env file of the gateway gets these lines:

| Name | Value | Off value | Reach |
|---|---|---|---|
| `ROUTER_SERVING_ENABLED` | `true` | the value of `aroh-router-serving` | every org of the box |
| `JOB_QUEUE` | `true` | `false` | every org of the box |
| `ASSISTANT_PROFILE_ENABLED` | `true` | `false` | Kaveri, through the list below |
| `ASSISTANT_PROFILE_ORGS` | the Kaveri org id | blank | Kaveri |
| `ASSISTANT_CHAT_SUMMARY_ORGS` | the Kaveri org id | blank | Kaveri |
| `EMAIL_INSIGHTS` | `true` | `false` | Kaveri, through the list below |
| `EMAIL_INSIGHTS_ORGS` | the Kaveri org id | blank | Kaveri |

The chat summaries need the profile switch and the job worker, so the render
turns both on.

`EMAIL_INSIGHTS` opens the read route only. Kaveri sees the insight cards
that the seed wrote. No email model call runs for Kaveri: the seed mailbox
has `sync_enabled=false`, and the Insights job runs only after a sync. The
render does not change `EMAIL_LLM_DAILY_CALLS`. That cap binds every org of
the box, and the demo does not need it.

With `vertex`, the env file of the Console also gets
`CUSTOMER_CONSOLE_VERTEX_PROJECT=metorite-513907` and
`CUSTOMER_CONSOLE_VERTEX_LOCATION=global` (docs/gcp_aroh.md §7a). Else both
are blank, and blank is Vertex off.

`env_guard.py` does not refuse these values. It judges a write by a tenant
route, and the render is not such a route.

### The reach of the box switches

⚠️ `ROUTER_SERVING_ENABLED` and `JOB_QUEUE` are switches of the whole test
box, not of Kaveri. The metadata key `aroh-router-serving=on` had the same
reach (task 5952).

- Each org on `aroh-app-test` can chat through the Router, at a cost. All of
  them use the one org key of the box (`aroh-test-cc-org-key`).
- A mailbox that another org connected runs its model hooks after each sync.
- The job worker runs for every org. That includes the retry of the CRM
  public forms.

### What spends money

With the switch on, these calls go to the model and cost money:

- the chat of Kaveri, and the ten prompts of `check_ai.py`,
- the chat summaries of Kaveri,
- the team chat insights of Kaveri, because Kaveri is in `TEAM_CHATS_ORGS`,
- the Studio apps of Kaveri,
- the chat of any other org on the box, and the model hooks of its mailbox
  (the reach above).

### The org key

Each AI call goes through the Router of the Console with the org key
(`cc_live_`) of the secret `aroh-test-cc-org-key`. The template reads it as
`{{secret?:cc-org-key}}`. With no key, each AI call fails as it does with the
hop off, and the render prints a note. The deploy mints no key (step 8d).
A person makes it once.

### The prices

The render sets no price. A tier with no rate bills zero, and the Console
logs `router.unpriced_tier` for each such call. To price a tier is an act of
the operator on `/tiers`, never a step of this deploy.

### The steps for `vendor`

1. On `operator.<base host>`, press **New customer** on the deployment
   `aroh-test`. Copy the org key. The console shows it once.
2. Save the key as the secret `aroh-test-cc-org-key` in `metorite-513907`.
   `infra.sh secrets` lists it as a secret that a person adds. The admin
   gives `sa-aroh-app-test` the accessor role on it.
3. On **Providers**, connect the vendor key. The Console checks the key live
   and keeps it encrypted in its own database. No copy goes in Secret
   Manager, because no reader takes the key from there.
4. On `/tiers`, bind the `chat` task of `tier-fast`, `tier-balanced` and
   `tier-powerful` to models of that vendor. The ladder binds all three to
   DeepSeek models, so for DeepSeek check the health view only.
5. Record the approver on task 6305 (see the approval). Then set
   `AROH_DEMO_AI=vendor` in `gcp.conf`, and merge the change.
6. Make sure that `aroh-demo-playground` is `on` (§1). Then run
   `bash deploy/gcp/infra.sh redeploy <commit SHA>`, with the merge commit
   of step 5. The command needs a git ref.
7. Run `check_ai.py` against the test stack. Each of the ten prompts must
   pass.

### The steps for `vertex`

1. ⚠️ Change the metadata guard first. The Console runs as the user `acb`,
   and `units/aroh-metadata-guard.service` refuses each packet of `acb` to
   the metadata server. So the Console gets no token, and each Vertex step
   fails. The guard keeps the token of the VM away from the agent children
   of the gateway. A change of it is a security decision, with a review.
2. The admin gives `sa-aroh-app-test` the role `roles/aiplatform.user`.
3. Do steps 1 and 2 of `vendor`.
4. On `/tiers`, bind the `chat` task of the three tiers to Vertex models.
   `vertex_ai/gemini-3.8-flash` and `vertex_ai/gemini-4-argon` worked on
   2026-11-19 (docs/gcp_aroh.md §7).
5. Record the approver on task 6305. Then set `AROH_DEMO_AI=vertex` in
   `gcp.conf`, and merge the change. Then do steps 6 and 7 of `vendor`.

### Turn it off

Set `AROH_DEMO_AI=off` and merge. Then run
`bash deploy/gcp/infra.sh redeploy <commit SHA>`, with the merge commit. The
line
`# AROH_ROUTER_SERVING=on` in `gcp.conf` stays a comment. The demo AI turns
the hop on by itself.
