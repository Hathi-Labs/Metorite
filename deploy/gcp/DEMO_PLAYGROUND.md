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

Then the person runs `infra.sh redeploy`. `infra.sh configure` keeps the key,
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
- Kaveri never goes in `ASSISTANT_CHAT_SUMMARY_ORGS`, because that list
  spends model credits.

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

3. Run `infra.sh redeploy`. Step 8e then prints `state=skipped`, and the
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

## 5. The AI model

The playground runs with no AI Router, because `aroh-router-serving` stays
`off` on the test stack. The line `# AROH_ROUTER_SERVING=on` in `gcp.conf` is
ready, and it stays a comment. It waits on the decision of the stack owner on
the model key, because each call with that key costs money. To turn it on,
remove the `#` and add the secret `aroh-test-cc-org-key`. Then run
`infra.sh configure` and redeploy.
