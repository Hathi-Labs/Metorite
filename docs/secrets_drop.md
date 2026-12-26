# The secrets drop

**Status:** BUILT 2026-10-08, for the dev phase. The owner asked for it on
2026-10-08, and fix round 1 landed the same day. §6, the startup check of the
secrets (task 574, WS-2d), is BUILT 2026-11-22 and runs in shadow.
**Script:** `scripts/secrets.sh`. **Manifest:** `deploy/secrets/manifest.json`.
**Fence:** `tests/unit/test_secrets_drop.py`.

The secrets drop puts a secret on the box with one command. You write each
value in a file on your own PC. The script checks the file, makes a backup of
the old file on the box, writes the new file and verifies it. Then it restarts
the units and proves that they stay healthy. It never shows a value.

## 1. The drop folder

The drop folder is `$HOME/.metorite/secrets`. In Git Bash on Windows, that is
`%USERPROFILE%\.metorite\secrets`. It is outside every git checkout. The
script refuses to use a folder inside a checkout.

| File | Entry | What it holds |
|---|---|---|
| `README.txt` | none | What each file is for |
| `backup-gpg-public.asc` | `backup-gpg-public` | The PUBLIC key of the backup |
| `backup-offbox.env` | `backup-offbox` | The seven `BACKUP_S3_*` and `BACKUP_GPG_*` keys |
| `app.env` | `app-env` | Keys for the app env file, as `allowed_keys` of `app-env` lists them in `deploy/secrets/manifest.json`. They include the web push keys `VAPID_*` and `WEB_PUSH_ENABLED`, and `MAPS_ORS_API_KEY`, the key of the road route (STU-MAPS MAPS-2) |
| `github-app-staging.pem` | `github-app-staging-key` | The private key of the staging GitHub App. Push it to the staging box only |
| `github-app-staging.env` | `github-app-staging` | The eight settings of the staging GitHub App. Push it to the staging box only |
| `github-app.pem` | `github-app-key` | The private key of the production GitHub App |
| `github-app.env` | `github-app` | The eight settings of the production GitHub App |
| `github-app-aroh.pem` and `github-app-aroh.env` | none | The GitHub App of Aroh. `scripts/secrets.sh` never pushes them. `deploy/gcp/infra.sh github-app` puts them into Secret Manager (`deploy/gcp/GITHUB_APP.md`). Then delete both |
| `backup-gpg-PRIVATE.asc` | local only | The private backup key. It never goes to the box |
| `backup-gpg-passphrase.txt` | local only | The passphrase of the private key |
| `push.log` | none | One line for each push: time, name, host, hash prefix, result |

Write each env line as `KEY=value`, with no quotes and no spaces. A `#` line
is a comment. A file that a Windows editor saves with CRLF reads the same.

⚠️ **The manifest pins each GitHub App entry to its box.** `scripts/github_app_manifest.py`
writes their files (`github_integration.md` §15). The manifest gives each
entry a `host`. The two staging entries go to `metorite-dev`, and the two
production entries go to `metorite`. The two env entries write the same app
env file, so the pin is what keeps the production key off the staging box.

- `push <name>` to another host fails before any probe. Set
  `METORITE_SSH_HOST=metorite-dev` for the two staging entries.
- `push --all` skips an entry with a pin to another host, and names it.
- Push the key entry first, then the env entry.

Fence: `tests/unit/test_secrets_drop.py` (`test_a_pinned_entry_refuses_another_host`
and `test_push_all_skips_a_pinned_entry_of_another_host`).

## 2. The commands

Run each command from the root of the repository.

| Command | What it does |
|---|---|
| `scripts/secrets.sh init` | Makes the folder (mode 700), `README.txt` and one template for each env entry. It never writes over a file. |
| `scripts/secrets.sh status [name]` | Shows one state for each entry, with short hash prefixes. |
| `scripts/secrets.sh diff <name>` | Shows the key names that a push adds (`+`), changes (`~`) or removes (`-`). |
| `scripts/secrets.sh push <name> [--yes]` | Checks the file, makes the backup, writes, verifies, restarts and, on a failure, rolls back. |
| `scripts/secrets.sh push --all [--yes]` | Pushes each entry that has its values, in manifest order. |
| `scripts/secrets.sh push ... --verify` | Also runs the post-push check of the entry, when it has one. |
| `scripts/secrets.sh gen backup-gpg [--force]` | Makes the backup key pair with your local gpg. |
| `scripts/secrets.sh forget <key> [--yes]` | Shreds local files, their `.old-*` copies and any leftover `.gnupg-gen.*` folder. |

### The states that `status` shows

| State | Meaning |
|---|---|
| `missing-local` | The local file has no value, and the box has no file. |
| `local-only` | The local file has values, and the box has no file. |
| `in-sync` | The box holds the same values. |
| `differs` | The box holds other values. Run `diff` to see the key names. |
| `remote-only` | The box has the file, and the local file has no value. |
| `unreachable` | The probe failed. The command exits with 1. |

For an env entry, `status` compares a sha256 of each value. It does not
compare comments or the order of the lines. For a `file` entry, it compares a
sha256 of the bytes. The box hashes only the keys in `allowed_keys`. So a
probe of the env file of the app never hashes a value that the manifest does
not manage.

### What `push` does

1. It reads the local file and checks it against the manifest.
2. It refuses a key that is not in `allowed_keys`, so a typo fails.
3. It refuses an empty or missing key from `required_keys`.
4. It refuses a value that fails a validator, or that the shell reads as code.
5. It refuses a key that the file sets two times.
6. On Linux and macOS, it refuses a local file that the group or others can read. On Windows, it shows a warning.
7. It shows the diff. Without `--yes`, it asks you to type `yes`.
8. It sends the new content to the box on ssh STDIN.
9. On the box, it refuses a symbolic link at the target, at its folder or at the backup name.
10. It copies the old file to `<path>.bak-<UTC stamp>`, and keeps the owner and the mode. It keeps the newest 3 backups and deletes the older ones.
11. It writes a temp file in the target folder, sets the owner and the mode, and renames it into place.
12. It compares the hash on the box with the hash of what it sent.
13. It restarts each unit in `restart`, in order. Each unit must pass three checks:
    - `is-active` after 10 seconds.
    - `NRestarts` must not grow after the restart. A unit with `Restart=always` reads active between two crashes, so `is-active` alone proves nothing.
    - The `health` URL of the unit, when it has one, must answer 200.
14. If a unit fails a check, the script puts the backup back and verifies it by hash. Then it restarts the units again. It exits with 2 and the words `ROLLED BACK`.

If the hash check fails, the script restarts nothing. It shows the path of the
backup, and it writes `result=verify-failed` to `push.log`.

### `push --all`

`push --all` goes through the entries in manifest order. It skips an entry
with a pin to another host. It skips an entry with no local file. It skips an env entry whose template still has an empty
required key, and it names those keys. It skips an entry with no value to
push. It stops at the first entry that fails, and pushes nothing after it.

### The post-push check

An entry can name a `post_push` check. `backup-offbox` has one. It starts
`acb-backup.service` and waits for it to finish. Then it reads the journal of
the unit since the start, and it looks for `off-box copy ok (offbox:`.

The check runs a full backup, so it takes 15 to 25 minutes. It runs only with
`--verify`. Without the flag, the script shows the command to run it. The
check shows the last 5 lines that hold the match, `error`, `warn` or `fail`.
The box replaces each value of the env file with `[REDACTED:<key>]` first. The
PC does the same again with its own values.

### The off-box backup, from zero

Do these steps one time, after a deploy that holds the off-box code (H-123).

```bash
scripts/secrets.sh init
scripts/secrets.sh gen backup-gpg
# Copy backup-gpg-PRIVATE.asc and backup-gpg-passphrase.txt into your password manager.
scripts/secrets.sh forget backup-gpg-private
# Put the S3 key ID and secret in backup-offbox.env. Check BACKUP_S3_REGION in the dashboard.
scripts/secrets.sh push --all --verify
```

`push --all` puts the public key on the box first, then the key file. Then
`--verify` runs one full backup and looks for the off-box line. Then do the
check in H-123.

`gen --force` makes a new key pair. It keeps the old public key as
`backup-gpg-public.asc.old-<stamp>`. It SHREDS the old private key and the
old passphrase. A backup that the old key encrypted needs that private key.
So put it in your password manager first.

## 3. The manifest

`deploy/secrets/manifest.json` holds names, paths and public settings only. It
never holds a value. `.gitignore` keeps every other file in `deploy/secrets/`
out of git. The order of the entries is the order of `push --all`.

| Field | Meaning |
|---|---|
| `name` | The name that you give to `status`, `diff` and `push`. |
| `local_file` | The file name in the drop folder. |
| `kind` | `env-file` writes the whole file. `env-merge` changes only the listed keys in a file that exists, and keeps every other line byte for byte. `file` copies the file as it is. |
| `remote_path` | The absolute path on the box. |
| `owner`, `group`, `mode` | The owner, the group and the octal mode on the box. |
| `allowed_keys` | The only keys that an env file may hold. |
| `required_keys` | The keys that must have a value. |
| `validators` | The checks for each key. A `file` entry puts its checks under `"file"`. |
| `prefill` | Values that `init` writes in the template. Use it for public settings only. |
| `key_notes` | A comment that `init` writes above a key. |
| `restart` | A list of systemd units to restart after the write. Use `[]` for none. |
| `health` | A health URL for a unit in `restart`. It must be `http://127.0.0.1` or `localhost`. |
| `post_push` | `start_unit`, `journal_match`, `timeout_secs` and `about_minutes` of a check that runs with `--verify`. |
| `notes` | Text for the template and `README.txt`. |
| `local_only` | Groups of local files that `forget` can delete. They never go to the box. |

The validators are `non_empty`, `https_url`, `gpg_fingerprint`,
`absolute_path`, `s3_bucket_name` and `gpg_public_key_only`.
`gpg_fingerprint` takes 40 or 64 hex digits, as `backup_offbox.sh` does.
Every env value also gets the rule of `value_problem()` in
`acb_common/env_guard.py`. A test gives the same values to both and fails if
they disagree.

For an `env-merge`, the first line of a managed key gets the new value. A
later line of the same key goes, because the last line wins in systemd and in
bash. A key that the file does not hold goes at the end. A merge never removes
a key.

### How to add an entry

1. Add the entry to `deploy/secrets/manifest.json` in a reviewed change.
2. Use `env-merge` for a file that other tools also write, such as the app env file.
3. Put each key in `allowed_keys`. Put each key that must have a value in `required_keys`.
4. List each unit that loads the file in `restart`. Add a `health` URL where the unit has one.
5. Run `uv run pytest tests/unit/test_secrets_drop.py`.
6. Run `scripts/secrets.sh init`. It adds the new template, and it keeps your other files.

To let the app env take a key, add its name to `allowed_keys` of `app-env`.
⚠️ Never add a `BACKUP_` key to `app-env`. The gateway loads that file (H-270),
and `backup_offbox.sh` refuses it. A test refuses it too.

## 4. The ssh target

The script connects to `metorite`, the ssh alias of the box. Set
`METORITE_SSH_HOST` to use a different host or alias. The user on the box must
have passwordless `sudo`, because the script runs `sudo -n`.

The remote half is a bash script that the command carries in base64. That
script holds no value. Each argument is a path, a name, a mode or a key name
from the manifest.

`plan-guard.mjs` reads the command that an agent types, not the commands that
the script runs. So the guard does not see the ssh of a push, and it does not
guard the drop folder. H-272 holds the three guard arms that close that gap.

## 5. The threat model

**What it stops.**

- A value never goes to stdout, stderr, an argv or `push.log`. A message names the key and never the value.
- A value never goes on argv on the box. It goes on ssh STDIN. `printf` is a bash builtin, so it makes no argv.
- The box gets the value only in a temp file in the target folder, with mode 0600, and in the target and its backups.
- The box sends back hashes of the allowed keys only, and log lines with each value redacted.
- `set +x` runs first, here and on the box, so an inherited xtrace shows no value.
- A symbolic link at the target, its folder or the backup name stops the push. A root write cannot go to a path that a link points to.
- A typo in a key name fails. It does not add a dead line.
- A private key cannot go to the box as the public backup key.
- A unit that does not stay healthy gets the old file back.

The canary test runs every command with one unique value in every secret. It
fails if that value shows in the output, in an argv or in a log. It also fails
if the value is in what the box sends back. And it fails if the value is in a
file on the box other than the target and its backups.

**What it does not stop.**

- The values sit in plain text on the dev PC. Only your user profile protects them. That is acceptable for the dev phase.
- The newest 3 `.bak-<stamp>` files on the box keep old values, with the same owner and mode.
- On an SSD or on NTFS, `shred` cannot promise that the old bytes are gone.
- Anyone who is root on the box, or who is `acb`, can read every value. H-271 holds that risk.
- `plan-guard` does not see the script's own ssh, and it does not guard the drop folder. H-272 holds the fix.

**The follow-up.** Keep the values in the OS keychain, or in files that `age`
encrypts. Then the drop folder holds no plain text.

## 6. What a service needs at start

**Status:** BUILT 2026-11-22 (task 574, WS-2d, BO-8). It ships dark, in
shadow. **Code:** `packages/acb_auth/acb_auth/secret_check.py`. **Flag:**
`SECRET_STARTUP_CHECK`. **Fence:** `tests/unit/test_secret_startup_check.py`.

A box that never set a secret runs on the default of `Settings`. That default
is empty or public, so the secret proves nothing. Each service now checks the
secrets that it needs when it starts. `check_startup_secrets` is the one check.

- `ACB_ENV=dev` checks nothing. A laptop runs on the public defaults.
- `SECRET_STARTUP_CHECK=shadow` is the default. The service logs one `secrets.unusable` warning for each bad secret, and then it starts.
- `SECRET_STARTUP_CHECK=enforce` makes the service refuse to start. The error names each setting.
- Any other value reads as `shadow`. A bug of the check never stops a unit in shadow. In enforce, it stops the unit.
- Each start logs one `secrets.startup_check` line with `mode` and `unusable`. So a box with no warning shows that the check ran.
- A line and an error name the setting only. They never hold a value.

A secret is unusable when it is empty, or when it is on
`PUBLIC_DEFAULT_SECRETS` in `acb_auth/member_proof.py`. That is the one list
of public values. Each non-empty default of `Settings` and each placeholder
of `.env.example` must be on it, and the fence fails if one is not. For
`DATABASE_URL`, the check reads the password only.

Two secrets have a reader with its own rule. The check calls that reader,
and it never copies the rule or the value.

- `GATEWAY_INTERNAL_TOKEN`: the check calls `internal_service_token` in `acb_common/settings.py`. It reads the env first and the settings second, like the gateway verifier.
- `AGENT_EDGE_SIGNING_KEY`: the check calls `agent_signing.signing_key`. That reader also refuses a key of fewer than 32 bytes, and a key that equals `GATEWAY_INTERNAL_TOKEN` or `LITELLM_MASTER_KEY`.

### The flip to enforce

A refusal at start stops the unit, and a release cannot roll back. The flip
needs three grants in `.claude/OWNER_GRANTS.md`:

- `deploy`: ssh to the box, read the journal and restart a unit.
- `env-write`: write the env file of a unit.
- `enforcement-flip`: set `SECRET_STARTUP_CHECK=enforce`.

Follow these steps for each unit.

1. Let one release run in shadow.
2. Read the lines of the last start of the unit only. Do the same for `acb-agent-edge`.

   ```bash
   since="$(systemctl show -p InactiveExitTimestamp --value acb-gateway)"
   sudo journalctl -u acb-gateway --since "$since" -o cat | grep -F 'secrets.' | tail -n 20
   ```

3. Read the summary line. The console form writes `unusable=0`, and it can put colour codes in the line. Add `| sed 's/\x1b\[[0-9;]*m//g'` to remove them.
4. Under `LOG_FORMAT=json` the gateway line holds `"unusable": 0`. The edge does not call `configure_logging`, so its line is always the console form.
5. Set each named secret in the env file of the unit. Then restart the unit, and read its line again.
6. If you set `LITELLM_MASTER_KEY`, copy the same value to `/opt/acb/app/workbench/control_plane/.env.local`. Then restart `acb-workbench`.
   The workbench reads the key from that file only, and `scripts/vps_apply.sh` does not copy it. If you do not copy it, each call from the workbench to `/v1` gets 401.
7. When the line reads `unusable=0`, set `SECRET_STARTUP_CHECK=enforce` in the env file of that unit.
8. Restart the unit. The flag does not reload (`docs/flag_reload.md`).
9. Read the line of the new start again, as in step 2. Make sure that it reads `mode=enforce` and `unusable=0`.
   Under `LOG_FORMAT=json` the gateway line holds `"mode": "enforce"`. A line with `mode=shadow` shows a bad value, because the check reads each unknown value as `shadow`. Correct the value, and restart the unit again.

Each unit has its own env file. `acb-gateway` reads `/opt/acb/app/.env`.
`acb-agent-edge` reads `/opt/acb/app/apps/services/agent_edge/.env`.

Obey these rules when you write a value in an env file:

- Keep the inode of `/opt/acb/app/.env`. Do not use `sed -i`, and do not move a file onto it. `deploy/AGENTS.md` gives the rule, and its fence is `tests/unit/test_env_inode.py`.
- Set `AGENT_EDGE_SIGNING_KEY` to the same value in the two env files. The edge signs with it, and the gateway checks the signature with it.
- The signing key must have 32 bytes or more. It must not equal `GATEWAY_INTERNAL_TOKEN` or `LITELLM_MASTER_KEY`.
- On an enforce box, set `AGENT_EDGE_SIGNING_KEY` before you turn on `AGENT_ACCESS_ENABLED`. If you do not, the next restart stops the whole gateway.
- `scripts/vps_apply.sh` copies `GATEWAY_INTERNAL_TOKEN` to `/opt/acb/app/workbench/control_plane/.env.local` at each deploy only. If you set the token by hand, copy it to that file too, and restart `acb-workbench`. If you do not, each call from the workbench to the gateway gets 401.

⚠️ `scripts/secrets.sh` pushes only the keys that `allowed_keys` lists in
`deploy/secrets/manifest.json`. The six required names and
`SECRET_STARTUP_CHECK` are not on that list today. A write of one of them
to a box env file is the grant `env-write`. A holder of that grant does the
write by hand.

### The services

| Service | Unit | The check |
|---|---|---|
| Gateway | `acb-gateway` | `lifespan` in `gateway/main.py`, outside every `try`, before the first await |
| Agent edge | `acb-agent-edge` | `_lifespan` in `agent_edge/app.py` |
| Orchestrator | none | It runs in the gateway process, so the gateway check covers it |
| Customer Console | `acb-customer-console` | Not wired. It imports no `acb_*` package by design (CP-9 §9.4) |
| Web worker | its own container | Its own start refuses an empty `WEB_WORKER_TOKEN` |
| Meeting bot | its own container | Not wired. It imports no `acb_*` package and reads `MEETING_BOT_TOKEN` itself |
| Mutation runner | the sandbox container | Not wired. It imports no `acb_*` package and keeps its own env allowlist |
| Reconciler, ingestion scheduler, Zoho webhook `standalone` app | none | Not wired. No unit on the box runs them |
| Operator Console | `acb-operator-console` | Not wired. It is a Next.js app with no Python. It reads `workbench/operator_console/.env.local` |
| Workbench | `acb-workbench` | Not wired. It is a Next.js app with no Python. It reads `workbench/control_plane/.env.local`, and that file holds a copy of `GATEWAY_INTERNAL_TOKEN` |
| Pull, backup, health watchdog, chat smoke, `acb` | `acb-pull`, `acb-backup`, `acb-health-watchdog`, `acb-smoke-chat`, `acb` | Not wired. Each is a one-shot unit that runs a shell script or `docker compose` |

### The required secrets

| Setting | Default today | Service | Does a reader refuse the default? |
|---|---|---|---|
| `gateway_session_secret` | `change-me-dev-only`, public | gateway | Partly. `member_proof._usable` signs nothing. The OAuth state of `routes/oauth.py` still signs under it |
| `gateway_internal_token` | empty | gateway | Yes. `require_internal_auth` answers 401 outside dev |
| `acb_master_key` | empty | gateway | At first use. `acb_llm.key_store` raises |
| `litellm_master_key` | `sk-local`, public | gateway | No. `/v1` accepts the bearer `sk-local` on a box that never set the key |
| `database_url` | password `acb_dev_change_me`, public | gateway, agent edge | No. The default points at `localhost` |
| `agent_edge_signing_key` | empty | gateway, agent edge, when `AGENT_ACCESS_ENABLED` is on | Yes. Branch 0 refuses each request with no usable key |

### The optional secrets

Each other secret-like setting of `Settings` is optional. `OPTIONAL` in
`secret_check.py` gives the reason for each. All of them default to empty.

| Settings | Why no service needs it at start |
|---|---|
| `gemini_api_key`, `openai_api_key`, `anthropic_api_key`, `openrouter_api_key`, `deepseek_api_key`, `groq_api_key`, `mistral_api_key`, `together_api_key` | Old bootstrap keys. The key store holds the provider keys |
| `zoho_client_secret`, `zoho_refresh_token`, `zoho_access_token`, `apollo_api_key`, `google_maps_api_key`, `instantly_api_key`, `smtp_password`, `serpapi_api_key`, `apify_api_token`, `anymailfinder_api_key`, `github_token`, `github_read_token`, `whatsapp_assistant_access_token` | Integration credentials. Empty means that the integration is not set up |
| `zoho_webhook_secret`, `gmail_pubsub_token` | The webhook answers 401 when the value is empty |
| `github_app_webhook_secret` | The GitHub webhook answers 503 when the value is empty |
| `gmail_oauth_client_secret`, `msft_oauth_client_secret` | Empty reads as "not configured" |
| `crm_zoho_client_secret` | The CRM connect answers 503 when the value is empty |
| `github_app_client_secret` | Empty means that the GitHub App is not set up |
| `mutation_pr_token` | It falls back to `github_token`, and an owner gate holds the push |
| `object_store_secret_access_key`, `object_store_auth_password` | A call fails at use. No start check |
| `vapid_private_key` | Empty sends no web push |
| `customer_console_deployment_key`, `customer_console_org_key` | Each box sets one of the two only |
| `customer_console_sandbox_key` | With `SANDBOX_METER_MODE=on`, the sandbox meter admits no step when the value is empty (SBX-7b). The modes `off` and `included` do not read it |
| `web_worker_token` | The web worker refuses to start when the value is empty |
| `neo4j_password` | Graphiti does not connect when the value is empty |
| `agent_edge_signing_key_previous` | It is set only during a key rotation |
| `studio_direct_key` | `acb_auth.direct_proof` makes no write direct with no usable key |
| `maps_ors_api_key` | `POST /maps/route` answers 503 when the value is empty (STU-MAPS MAPS-2, task 6250) |
| `release_record_secret` | `POST /releases` answers 404 when the value is empty (SW-72, §7) |
| `wa_group_trial_secret` | `/internal/team-chats/*` answers 404, and the control client of the WhatsApp link service calls nothing, when the value is empty (TC-WA-1) |
| `vapid_public_key`, `object_store_access_key_id`, `zoho_token_expiry`, `github_app_private_key_path`, `secret_startup_check` | Not secrets. The name matches, and the value is public |

### Secrets that the check does not see

These names are read with `os.getenv`, outside `Settings`, so the check does
not see them. Nobody traced their defaults yet.

- Gateway and the workers: `MEETING_BOT_TOKEN`, `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_APP_SECRET`, `AGENT_WEBHOOK_SECRET`, `GATEWAY_OPERATOR_TOKEN`, `GATEWAY_API_KEY`, `COPILOT_GITHUB_TOKEN`, `GITHUB_COPILOT_TOKEN`, `AUTH_MICROSOFT_ENTRA_ID_SECRET`, `ASSEMBLYAI_API_KEY`, `DEEPGRAM_API_KEY`, `RECALL_API_KEY`, `PIXELLAB_API_KEY`, `MEET_GOOGLE_PASSWORD`.
- Customer Console: `CUSTOMER_CONSOLE_OPERATOR_TOKEN`, `CUSTOMER_CONSOLE_INTERNAL_TOKEN`, `CUSTOMER_CONSOLE_ENCRYPTION_KEY`.
- The workbench (Next.js) reads its own, such as `AUTH_SECRET`.

## 7. The release record key (SW-72)

The deploy job `release-record` signs each release record with one key. The
gateway checks the record with the same key. So the key goes in two places:
the GitHub repository and the `app-env` drop file. Until both hold it, the job
posts nothing and the release stays green. `agent_coordination.md` row SW-72
owns the record.

The owner does these steps once, after the PR of SW-72 merges. Do not paste
the key into a chat.

```bash
key=$(openssl rand -hex 32)
printf '%s' "$key" | gh secret set METORITE_RELEASE_KEY --repo Hathi-Labs/Metorite
gh variable set METORITE_RELEASE_ORG --repo Hathi-Labs/Metorite --body <HathiLabs org uuid>
# Add two lines to $HOME/.metorite/secrets/app.env, as KEY=value with no quotes:
#   RELEASE_RECORD_SECRET=<the same key>
#   RELEASE_RECORD_ORG=<the same org uuid>
unset key
bash scripts/secrets.sh diff app-env
bash scripts/secrets.sh push app-env
```

The push restarts `acb-gateway` (§2). To check the box, send
`curl -s -o /dev/null -w '%{http_code}' -X POST https://api.metorite.com/releases`.
The answer is 401 when the box holds the key, and 404 when it does not.
