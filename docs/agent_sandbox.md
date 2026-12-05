# Agent sandbox: the operator runbook

<!-- ste-tier: strict -->

This file is the runbook of the user tool of the agent sandbox. The spec is
`project-docs/specs/agent_sandbox.md`, and §9.3 asks for this file. It says
only what the code does today. Each switch of this file ships dark.

A user tool is an AI Studio package whose version holds files (§7.1). The
chat builds it with `build_tool`, and runs it with `run_tool`. The `tools`
target of the sandbox broker runs each step.

## 1. Turn one organization off

The off switch is the setting `USER_TOOL_DISABLED_ORGS` (§12.7 decisions 1,
2 and 10). It is a deny list of organization ids, and it opens nothing.

- An empty value disables no organization. That is the default.
- A list of ids disables those organizations.
- `*` disables every organization.

The one reader is `orchestrator.sandbox_broker.tools_enabled`. It reads the
setting on each call, so a SIGHUP reload applies a change with no restart.

What happens for a listed organization:

1. `build_tool` and `run_tool` refuse each new step. `build_tool` answers
   "tool builds are not on for this chat. Nothing started."
2. A step that runs now finishes. The switch does not kill a container.
3. The reaper stops an idle `tools` container of the organization at its
   next tick. A container that holds a lease or a lock stays until it is free.

⚠️ A change on a box is an enforcement flip. The flip needs the gate
`enforcement-flip` (`project-docs/work_plan.md` §6), or a dated line in
`.claude/OWNER_GRANTS.md` that covers it.

### The procedure

1. Find the organization id. Do not use the name or the slug.
2. On the box, as `acb`, from `/opt/acb/app`, run the flip tool:

   ```bash
   bash scripts/flag_flip.sh USER_TOOL_DISABLED_ORGS --add <org id> --task <n>
   ```

   The tool writes `.env`, sends SIGHUP to the gateway, and reads the log.
   `docs/flag_reload.md` owns the tool and the manual procedure.
3. Check the log line of the reload. It names the key, never the value:

   ```bash
   sudo journalctl -u acb-gateway -n 50 -o cat | grep flags.reload
   ```

   `flags.reloaded applied=[...]` must name `USER_TOOL_DISABLED_ORGS`. The
   line names each key in upper case, as the env file does.
4. Check the result. The next `build_tool` of a member of that organization
   answers "tool builds are not on for this chat". No new
   `sandbox.tool.build` line shows for the organization.

To turn the organization on again, remove its id:

```bash
bash scripts/flag_flip.sh USER_TOOL_DISABLED_ORGS --remove <org id> --task <n>
```

### Stop every organization

Set the value to `*` with the same tool. `tools_enabled` then answers off for
each organization. This is the hot form of the switch. A second switch,
`user_tool_runs_enabled`, does not exist (§12.7 decision 10).

The cold form is to remove each `tools:` entry from `MAF_CODING_SCOPE`. That
key is not a `*_ORGS` key, so it needs a restart of the gateway.

### Stop one tool

The kill switch of one package is the pause of J3 (`pause_package` in
`gateway/studio/packages_store.py`). A pause moves each install of the package
to `paused`, and the run read then refuses the tool with `paused`. No route
pauses a package yet: J3 builds it.

A holder of `studio:publish` can remove an org install or a group install of
the package now, through `DELETE /studio/packages/{id}/install`. The owner of
the package keeps the private install.

## 2. Read the log lines

Each step writes one JSON line through `acb_common.get_logger`. No line holds
input data, output data, the text of a need or a token. Search the gateway log
by the event name:

```bash
sudo journalctl -u acb-gateway --since "1 hour ago" -o cat | grep '"sandbox.tool.run"'
```

| Event | Fields | What it tells you |
|---|---|---|
| `sandbox.tool.gap` | `org`, `member`, `run`, `category`, `answer`, `outcome` | `find_tools` found no tool for a need. `outcome` is the answer of the no-match path, such as `no_match` |
| `sandbox.tool.build` | `org`, `run`, `gap` or `package`, `outcome`, `wall_ms`, `rounds` | One build ended. `rounds` counts the smoke rounds. A Studio build names `package` and not `gap` |
| `sandbox.tool.run` | `org`, `run`, `tool`, `version`, `backend`, `outcome`, `wall_ms` | One run of a stored tool ended. `tool` is the package id |
| `sandbox.door.call` | `org`, `run`, `phase`, `method`, `template`, `status`, `code`, `call_n`, `bytes` | The code of the tool called the API through the door. `template` is the route template, never the path with its values |
| `sandbox.door.write` | `act`, `org`, `run`, `phase`, `held`, `rows_b`, `rows_c`, `ran` | A write of the tool waited for the card of the member, or ran after it. `ran` counts the answers by status |
| `sandbox.capability` | `act`, `org`, `run`, `thread`, `phase`, `expires_at`, `read_scopes` | A capability of a step was `minted`, `revoked`, `revoked_step` or `swept` |

How to follow one step:

1. Find the `run` of the step in a `sandbox.tool.build` or `sandbox.tool.run`
   line.
2. Search the log for that `run`. The `sandbox.capability` line `minted`
   comes first, then each `sandbox.door.call`, then `revoked`.
3. A `status` of 403 or 409 on `sandbox.door.call` is a refusal of the door.
   Its `code` names the reason.

A `sandbox.door.call` line is a warning, not an info line, in two cases. The
door was unavailable (503 `unavailable`), or the step went over its cap of
calls (429).

## 3. Read the audit of a tool package

Each act on a tool package writes exactly one `app_audit` row, in the
transaction of the act (§12.7 decision 12). The row names the actor
(`user_email`), the package (`app_id`), the version (`app_version`) and the
op (`detail.op`).

| Act | `detail.op` |
|---|---|
| Ask for the approval, approve, reject | `package.review`, with `detail.review` = `pending`, `approved` or `rejected` |
| Install for the org or a group | `package.install` |
| Remove an install | `package.uninstall` |
| Share with people, take a share back | `package.share`, `package.unshare` |
| Pause, resume | `package.pause`, `package.resume` |

The fence is `tests/unit/test_user_tool_audit.py` (SBX-F14). It runs on a
real database (R8).

## 4. Where the approver reads a tool

A holder of `studio:publish` opens `/studio/approvals`. A version that holds
files shows its files, the scopes of `tool.json`, the pinned packages and the
last 5 runs of the package. Approve stays off until the page has read them.
When the read fails, "Try again" beside the reason reads them again.

The files of a version cannot change. No statement updates the files of an
`app_versions` row, so the files on screen are the files that the approve
approves. The approve also sends the `files_sha256` of the files on screen.
The store compares that hash only for a version of screen or module files
(CE-4a). It ignores the hash for a tool version.

The page sits behind the Studio feature, `STUDIO_ORGS` and
`PACKAGE_HOST_ORGS`. The list and the read answer 403 to a member with no
`studio:publish`, so that member sees no version.
