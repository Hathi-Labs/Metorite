# The Kaveri demo playground on the Aroh test stack (and production, §6)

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

## 6. Production

AROH-DEMO S11, task 6309. Production `aroh-prod-1` can hold the made-up
Kaveri company beside the real org Dewin. Production has its own path.
It shares no switch with the test stack.

Fence: `tests/unit/test_gcp_demo_playground.py` and
`tests/unit/test_aroh_mfg_foundation.py`.

### The gate

Step 8e and `render_env.sh` open the production path only when ALL of these hold:

| Check | Value |
|---|---|
| The seed mode | `none`. Kite and Northwind never go to production. |
| The metadata key `aroh-demo-playground-prod` | exactly `on`. A person sets it by hand. `infra.sh` never writes it. |
| The VM name | exactly `aroh-prod-1` |
| The project | exactly `aroh-prod` |
| `ACB_ENV` | `prod` |
| The metadata key `aroh-demo-prod-boxwide` | optional. Exactly `on` turns on the two box switches (see "The flags"). Only Ishaan sets it. |
| The metadata key `aroh-demo-prod-owner` | an address. `infra.sh configure` writes it from `AROH_DEMO_PROD_OWNER` of `gcp.prod.conf`, and only when that line is set. |

The production path never reads the test key `aroh-demo-playground`. The
test path never reads the production key. With no owner address, step 8e
stops the deploy with `8e: AROH_DEMO_PROD_OWNER is not set`. When the
production key is not exactly `on`, production renders as it does today.

To turn it on, a person does these steps:

1. Set `AROH_DEMO_PROD_OWNER` in `gcp.prod.conf`, merge, and run `infra.sh configure`.
2. Set the key: `gcloud compute instances add-metadata aroh-prod-1 --project aroh-prod --metadata aroh-demo-playground-prod=on`.
3. Redeploy.

The owner address must belong to no other org. The seed stops before any
write when another org holds it.

### The guard of the seed

`guard.py` opens the production path only with the pair
`AROH_DEMO_STACK=aroh-prod-1` and `AROH_DEMO_PROD=aroh-prod-1`. Only step 8e
sets the second name, and only on the production path.

| Check | Test path | Production pair | Half of the pair, or the pair with `--local` |
|---|---|---|---|
| 1. Database and gateway on loopback | required | required | refused |
| 2. The stack name | `aroh-app-test` | `aroh-prod-1` twice | refused |
| 3. The gateway env | not `prod` | may be `prod` | refused |
| 4. Kite and Northwind exist | required | skipped | refused |
| 5. Real domains | none | exactly one other org, domain `dewin.in` | refused |
| 6. No production host in the env | required | required | refused |
| 7. No proxy variable | required | required | refused |
| `AROH_DEMO_OWNER_EMAIL` | refused | required, an address | refused |

### The flags

The production path renders the same Kaveri lines as the test path.
`CRM_ORGS` and `KNOWLEDGE_ORGS` keep the Dewin id and add Kaveri once.
`TEAM_CHATS_ORGS`, `STUDIO_ORGS` and `COMPANY_MAP_ORGS` hold Kaveri only.

⚠️ `ARTIFACT_REGISTRY_ENABLED` and `CALENDAR_EVENTS` have no org list in
`settings.py`. So the production path keeps both as they are today (off).
A second metadata key, `aroh-demo-prod-boxwide`, turns them on. The render
reads it only inside the open production path, and only the exact value
`on` counts. `infra.sh` never writes it.

Without the boxwide key, the production demo shows no calendar meetings
and no Files page. With it, both switches change the live Dewin org too.
`ARTIFACT_REGISTRY_ENABLED` also changes what a chat delete does in Dewin.
The files and the uploads of the chat stay (`chat_keep.py`).
So only Ishaan sets that key:
`gcloud compute instances add-metadata aroh-prod-1 --project aroh-prod --metadata aroh-demo-prod-boxwide=on`.

The demo AI is never read on production. No AI list names Kaveri, and
Kaveri is never in `ASSISTANT_CHAT_SUMMARY_ORGS` or `EMAIL_INSIGHTS_ORGS`.

### No outbound

Each write of the seed, and what it can send for the Kaveri org:

| Slice | How it writes | What could send | Why nothing goes out |
|---|---|---|---|
| Foundation (members) | SQL | an invite mail | `MEMBER_INVITE_EMAIL_ENABLED=false`. No route runs. Each member address is `.example`. |
| people, approvals, chat, artifacts | SQL | none | No route runs, so no notifier fires. |
| email | SQL, into the mailbox `ishaan@kaveri.example` | a draft send, a sync | No route runs. The mailbox has no OAuth token, so a send fails. The seed connects no Gmail or Outlook. |
| whatsapp | SQL, into `wa_accounts` | a WhatsApp send | No route runs. The rows hold no credentials. `WHATSAPP_BRIDGE_ENABLED=0`, `WHATSAPP_ASSISTANT_ENABLED=false`, `REACH_ENABLED=false`. |
| team_chats | SQL | none | No route runs. The groups are imports. |
| work: tasks, assignees, comments | gateway `/projects/*` | the bell, web push, workflows on `pm.task.comment_added` | `notify()` writes a `pm_notifications` row only. Web push needs `WEB_PUSH_ENABLED` and `PUSH_INTERRUPTS_ORGS`, and production sets neither. The Kaveri org has no workflow, and `WORKFLOW_SCHEDULER_ENABLED=false`. |
| work: calendar events | gateway `/tasks/calendar/entries` | an invite | The body names no guests and no connection. No `CALENDAR_SYNC_*` line is set. |
| crm | gateway `/crm/*` | CRM events, form retries | `CORE_EVENTS_ORGS` is empty, so no event goes out. `JOB_QUEUE` is false on production. |
| knowledge | gateway `/knowledge/*` | an embed call | `KNOWLEDGE_EMBED` is empty. |
| studio | gateway `/studio/packages` | none | An install of a package sends nothing. |

### The reset and the recovery

A redeploy is the reset. Each run deletes the rows of the seed in the
Kaveri org only, then writes them again. The R8 case
`test_r8_kaveri_reset_and_foundation_leave_another_org_alone` gives a second
org rows with the same ids and markers as Kaveri's, in each table of a SQL
reset. It holds them unchanged through the foundation and every SQL reset.
Each reset of email, chat, team_chats and whatsapp names the bound org.

Two failures to know:

- The production key is `on` and the owner address is not set. The render
  still turns on the Kaveri-only lists. Then step 8e fails after step 7, so
  the deploy skips 8c, 8d and the `AROH-DEPLOYED` and `AROH-PROBE` lines.
  Production stays up on the new commit. To recover, set the owner address
  or set the key to `off`, then redeploy.
- A second real org exists on `aroh-prod`. The guard then refuses on every
  deploy, and each deploy stops at step 8e. A person must set the key to
  `off` before the next deploy.

To stop it, set the key to `off` and redeploy. The Kaveri rows stay, and
the Kaveri flags go off. To remove the rows, run the seed with
`--reset-only` on the production path. The org row and its members stay.
