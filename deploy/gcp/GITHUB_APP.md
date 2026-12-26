# The GitHub App of Aroh: the runbook (task 6868)

<!-- ste-tier: strict -->

"Connect GitHub" needs one GitHub App for `aroh.si`. The code and the
permissions are those of Metorite. `project-docs/specs/github_integration.md`
§13.2 and §14.1 own the facts, and this page owns the steps. The test stack has
no App, because an App has one webhook host.

## 1. The secrets and the keys

`infra.sh github-app` writes six secrets. Each name starts with `aroh-prod-`.
The six count only together. The render accepts the characters `A-Z`, `a-z`,
`0-9` and `. _ ~ -` in the first five.

| Secret | What it holds |
|---|---|
| `github-app-id` | The App id |
| `github-app-slug` | The URL name of the App, for the install link |
| `github-app-client-id` | The client id |
| `github-app-client-secret` | The client secret |
| `github-app-webhook-secret` | The HMAC key of each webhook delivery |
| `github-app-private-key` | The private key. The render writes it to `/etc/aroh/github-app.pem` (`root:acb`, 0640) and to no env file |

`infra.sh configure` always writes two metadata keys. None of them is a secret.

| Key | Default | Meaning |
|---|---|---|
| `aroh-github-app` | `off` | `on` renders `GITHUB_APP_ENABLED=true`, only when the six secrets are ready. The conf line is `AROH_GITHUB_APP` |
| `aroh-github-app-orgs` | `none` | The tenant org ids that may use the App, separated by `;`. `all` renders `*`, for every org. `*` and a typo are refused. The conf line is `AROH_GITHUB_APP_ORGS` |

⚠️ `aroh-github-app=on` with `none` turns every org off.

**What the render does with the six.**

- **All six are good.** It writes the settings and the key file, also with the flag off.
- **One is missing or bad.** It writes the settings blank and `GITHUB_APP_ENABLED=false`, and it removes the key file. The release goes on, and a line names the secret id.
- **Secret Manager gives no clear answer after three tries.** The feature is off in that release, and the key file stays. Release again.

## 2. Set it up, with the flag off

Do the steps in order. The person who owns the App does steps 1 to 4 on their own Mac.

1. Run `uv run python scripts/github_app_manifest.py --env aroh --owner <github org>`.
2. Click **Create GitHub App** on the GitHub page. If the name "Aroh" is taken,
   edit the name on that page. The slug comes from the answer of GitHub, so a new
   name needs no other change.
3. Run `AROH_CONF=gcp.prod.conf bash deploy/gcp/infra.sh github-app`. It checks
   the two files, then it writes the six secrets. It prints no value. It gives no
   role: the account of the VM reads each `aroh-prod-*` secret through its project role.
4. Save the private key in a password manager. Then delete
   `~/.metorite/secrets/github-app-aroh.env` and
   `~/.metorite/secrets/github-app-aroh.pem`.
5. Release a commit that has this page (`RELEASE.md` §9.2). The flag stays off.

**The evidence.**

- `AROH_CONF=gcp.prod.conf bash deploy/gcp/infra.sh flags` shows
  `GITHUB_APP_ENABLED off` and `GITHUB_APP_ORGS off`.
- The release output holds the line
  `the GitHub App settings are ready: GITHUB_APP_ENABLED=false`.
- This command prints `404`:
  `curl -s -o /dev/null -w '%{http_code}\n' -X POST https://api.aroh.si/webhooks/github`.

## 3. Turn it on

🔴 This is an owner gate (`enforcement-flip`). Get the yes first.

1. In `gcp.prod.conf`, set `AROH_GITHUB_APP=on` and `AROH_GITHUB_APP_ORGS`. The
   value is a list of tenant org ids with `;` between them, in quotes, or `all`.
   Merge it.
2. From a checkout of that merge, run
   `AROH_CONF=gcp.prod.conf bash deploy/gcp/infra.sh configure <live SHA>`. Give
   the full SHA that the VM runs now. This writes the metadata only.
3. Run `AROH_CONF=gcp.prod.conf bash deploy/gcp/infra.sh release <SHA of the merge>`.
4. Run `infra.sh flags` again. It must show `GITHUB_APP_ENABLED on`. It must also
   show `GITHUB_APP_ORGS n=<count>`, or `GITHUB_APP_ORGS all`.
5. Run the `curl` command of §2 again. An unsigned POST must now print `401`. A
   `503` means that the gateway holds no webhook secret.

## 4. Turn it off

1. Set `AROH_GITHUB_APP=off` in `gcp.prod.conf`, and merge it.
2. Do steps 2 to 4 of §3. `infra.sh flags` must show `GITHUB_APP_ENABLED off`.
3. Run the `curl` command of §2. It must print `404`.

The secrets and each connection stay. A rollback does no render, so it brings
back the flag of the older release.

## 5. Rotate a secret or the key

GitHub accepts the old and the new private key at the same time.

1. Make the new value on the settings page of the App on GitHub.
2. Put the two files of §2 in the drop folder again, with the new value.
3. Run `AROH_CONF=gcp.prod.conf bash deploy/gcp/infra.sh github-app replace`.
   Without `replace`, the command stops before it writes. It names each secret
   that differs.
4. Release a new commit. The gateway reads the key once for each process.
5. Delete the old value on GitHub, and the two local files.

⚠️ An App has one webhook secret. From its change until the end of the release,
the gateway answers `401` to each delivery. The reconcile poll repairs the pull
requests (`github_integration.md` §11).

Fence: `tests/unit/test_aroh_github_app.py`.
