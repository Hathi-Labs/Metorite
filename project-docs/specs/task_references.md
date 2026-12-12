# Task references — links, pull requests, commits, pasted images and `#123` pills

**Status:** ✅ BUILT. TR-1, TR-2 and TR-3 are live since 2026-10-13 (PR #956, migration 255 applied in production). TR-4 is live since 2026-10-13 (PR #955). TR-5 is built on branch `task-pills-v2`, with no migration, and ships in its own PR. Proposed 2026-10-13 by owner directive, and verified against code on 2026-10-13 at `origin/main` 68e26cad.

**TR-5b status:** ✅ BUILT on branch `wordform-mt-1a140b5b`, with no flag and no migration (task 1595). The word form `task 3596` links in the chat reply ONLY (owner answer 7dbf65d9). It links a task that the reply used, or by the title after it (owner choice, 2026-11-30). The card and the saved links keep the bare `#N`.

**Board row:** WS-57 (`work_plan.md` §2).

**Owner of the table:** this spec builds `pm_task_refs`, which `external_agent_access.md` §11 proposed. That spec keeps the MCP tool (EA-6). This spec keeps the table, the route, the task card and the in-product chat tools.

## 1. What the owner asked for

The owner asked for five things on 2026-10-13:

1. A task card takes docs, links and images.
2. A task links to GitHub pull requests, issues, commits and comments. Plane and Paca are the references.
3. The in-product agent links them. Later an outside agent links them through MCP.
4. Ctrl+V of an image in the description adds it as an attachment.
5. `#123` in the title, the description or a comment draws as a pill, and adds a linked task. A project link draws as a pill too, but links nothing.

## 2. How other tools do it (research, 2026-10-13)

- **Plane.** A work item has a Links list (a URL and a title) and Attachments. Its GitHub integration links a PR whose title holds `[WEB-344]`, and moves the work item's state with the PR. A key with no brackets links and does not move the state.
- **Linear.** A branch name or "Fixes ENG-123" in a PR links the issue. The issue shows the PR and its state. An automation moves the issue when the PR merges.
- **OpenProject.** A work package has a GitHub tab. It lists each PR with its state (open, merged) and its check runs. `OP#87` in a PR description links it. A PR and a work package are many-to-many.

**What we take.** A list of typed references on the card, with the PR state shown. Many-to-many. A reference added by a person, by the chat agent or by an outside agent. **What we leave for later.** Webhook linking and a status move on merge. Both are now planned in `github_integration.md` (§8).

## 3. Scope and non-goals

**In scope:** TR-1 to TR-5 (§6).

**Not in scope:**
- A GitHub App or a webhook. `github_integration.md` (WS-54) owns both since 2026-10-18. Its GH-0 is the OWNER-GATE registration.
- A status change when a PR merges. `github_integration.md` §12 owns it.
- A preview of any URL that is not GitHub. A server fetch of an arbitrary URL is a request-forgery risk, so a generic link shows its host and the title the member typed.
- A rich-text editor. WS-27ao (`project_management_app.md` §9.4.2) owns it. TR-4 keeps the plain field for editing and renders the saved text.
- The MCP tool `add_task_reference`. EA-6 owns it, and it calls the TR-1 route.

## 4. The seams this uses

| Seam | Where | Use |
|---|---|---|
| Task-to-task links | `pm_task_links`, `routes/projects/tasks.py` POST `/tasks/{id}/links` | TR-5 adds `relates_to` through it |
| Attachments | `routes/projects/attachments.py`, `attachmentsApi` in `projects/lib/api.ts` | TR-4 uploads a pasted image through it |
| The org's GitHub token | `gateway/connections/github.py` `token_or_none` | TR-1 reads a PR's title and state |
| The pill | `components/ui/EntityPill.tsx` | TR-2 and TR-5 draw with it |
| The MCP write tool | `external_agent_access.md` EA-6 | `add_task_reference` calls the TR-1 route. EA-6 builds no table and no UI |
| `#123` parsing | `src/lib/taskRefs.ts` (`findTaskRefs`, `splitTaskRefs`, `TaskPill`, `TaskRefPill`), merged with #944. `components/ChatTaskRef.tsx` is the chat's wiring | TR-5 imports them. The gateway's copy of the finder is held to it by one case file |
| Markdown | `MarkdownBody` in `components/MarkdownMessage.tsx`, which draws an image through `MarkdownImage` and `lib/markdownMedia.ts` | TR-4 renders the description |
| Activity | `pm_activities`, column `type`, value `link` (CHECK in `210_projects_task_merge.sql`, `ACTIVITY_TYPES` in `routes/projects/core.py`) | Each add or remove writes one row |

## 5. The table

`pm_task_refs`, as `external_agent_access.md` §11 proposed, with two more kinds and three more columns.

| Column | Type | Note |
|---|---|---|
| `id` | uuid | |
| `organization_id` | uuid | Tenant scope. Under the generated RLS policy (R5) |
| `task_id` | uuid | Foreign key to `pm_tasks`, on delete cascade |
| `kind` | text | `pull_request`, `issue`, `commit`, `branch`, `comment`, `doc`, `url`, and `crm_record` since migration 730 (§5.1) |
| `provider` | text | `github`, `gitlab`, `bitbucket`, `google`, `figma`, `notion`, `other` |
| `ref` | text | `owner/repo#12`, `owner/repo@sha`, `owner/repo:branch`, or the canonical URL |
| `url` | text | The URL as given, canonicalised |
| `title`, `state` | text | `state` is `open`, `draft`, `merged` or `closed`, or null |
| `fetched_at` | timestamptz | When TR-1 last read the title and state from the provider |
| `via` | text | `ui`, `chat`, `mcp:<client>` or `text`. `text` means TR-5 found the URL in the task's text |
| `created_by`, `created_at`, `updated_at` | | |

- A unique key on `(organization_id, task_id, kind, provider, ref)` makes an add idempotent.
- The migration is expand-only (R6). Take the number at build time and check it again at merge (R1). On 2026-10-13 the highest on `main` was 252, and two open branches each claimed 253.
- **R5.** The migration carries a guarded RLS block, as `251_crm_module_records.sql` does. Then `uv run python scripts/gen_tenant_migration.py` adds the table to `generated/04_policies.sql`. `gen_tenant_migration.EXEMPT` is full at 15, so the table must be scoped.

### 5.1 A CRM record (`crm_record`)

`crm_complete.md` §14 8a owns this kind. It is dark behind `CRM_TASK_LINKS_ORGS`, on branch `crm-task-links`.

- `provider` is `other`, `ref` is `crm.deal:<id>`, and `url` is `/crm?tab=deals&deal=<id>`. `title` stays null, because no row holds the name of a customer.
- `POST /projects/tasks/{id}/refs` reads such a URL as a record. `GET` gives the name to a member with the CRM, and its answer then says `crm: true`.
- An outside agent never sees this kind.

## 6. The slices

### TR-1 — the table, the classifier and the route (AGENT-SAFE)

- **The classifier** is a pure function in the gateway. It takes a URL and returns `kind`, `provider`, `ref` and a short label. It knows these GitHub shapes: `/pull/N`, `/issues/N`, `/commit/SHA`, `/tree/BRANCH`, and an issue or PR comment `#issuecomment-N`. It also knows GitLab merge requests and Google Docs, Sheets and Slides. Every other `http(s)` URL is `url`. Any other scheme is refused with 422.
- **The route.** `GET /projects/tasks/{id}/refs`, `POST /projects/tasks/{id}/refs` with `{url, title?}`, and `DELETE /projects/tasks/{id}/refs/{ref_id}`. Both need the task to be visible to the caller, through the same check the links routes use (`routes/projects/tasks.py`, the POST and DELETE `/links`). A task that is not visible answers 404.
- **The GitHub read.** The route reads the title and state through the org's GitHub token. It does this on an add, and on a read when `fetched_at` is older than 15 minutes. It reads at most 10 references per call, with a 3-second timeout each. With no token, or on any failure, the reference keeps what it has and the route still answers. The token never reaches the client.
- **The read runs outside the database transaction.** The route reads the rows, closes the session, calls GitHub, then opens a new session to write the titles. Ten slow reads must not hold a connection.
- **The host is fixed.** The read calls `api.github.com` only, with owner and repo limited to `[A-Za-z0-9._-]`. It does not use `outbound_guard`, which is for URLs a caller chooses.
- **Disclosure.** The read uses the organization's token. So every member who can see the task sees the title and state of a private repository that the token can reach. A member can also learn such a title by pasting its URL. That is the reach the organization chose when it connected GitHub (WS-54 IN-7). A member never sees the token, and never sees a repository the token cannot reach.
- **Done when:** the classifier passes a table test of at least 20 URLs. The route adds, lists and removes a reference, and a second add of the same URL returns the first row. A read for another org's task returns 404 against a real database (R8). Each add and remove writes one `link` activity row.
- **Built 2026-10-13.** Migration `255_pm_task_refs.sql` creates the table, and the four generated phase files carry it. The classifier is `routes/projects/refs_classify.py`, and the routes and the GitHub read are `routes/projects/refs.py`. A new row answers 201. A second add answers 200 with the first row and writes no activity, because it changes nothing. A GitHub title replaces a typed title. Only a pull request or an issue is read. Each try to read stamps `fetched_at`, a failed one too. A failed row keeps its title and state, and it waits 15 minutes for the next try. So a refused row cannot hold a read slot. `GET …/refs?refresh=false` returns the stored rows, and `POST …/refs?refresh=false` stores the row. Neither calls GitHub. A known code shape (GitHub, GitLab, Bitbucket) stores its canonical URL, and its `ref` holds the owner and the repository in lower case. A dot segment and an IP host are refused. Fences: `test_task_refs_classifier.py` and `test_task_refs_route.py` (R8 on a private database). ⚠️ Check the migration number again at merge (R1).

### TR-2 — the Links section on the card (AGENT-SAFE)

- A **Links** section in `TaskBody`, beside Files. A field takes a pasted URL, and Enter adds it.
- Each reference is one row. It shows the provider icon and the label (`metorite#927`, or the title when known). A PR or an issue also shows a state chip. Merged is the done colour and closed is the muted one. The row opens the URL in a new tab. A remove button sits at the end of the row.
- The section shows in both hosts, Projects' `TaskPanel` and My Tasks' `ItemDetail`, because `TaskBody` is shared.
- **Done when:** a pasted GitHub PR URL shows as `repo#N` with its state. A Google Doc shows its icon. A remove takes the row away. The visual rig shows the section in dark, light and compact, and at 390 px.
- **Built 2026-10-13.** `components/TaskLinks.tsx` draws the section, and `lib/taskLinks.ts` holds the rules for the icon, the state chip and the names (fence: `taskLinks.test.ts`). A paste of one link into the empty field adds it at once. The section's fold id is `refs`. The section that holds other tasks was named "Links & subtasks". It is now "Subtasks & related", so the word "Links" means one thing on the card. Its fold id stays `links`.

### TR-3 — the chat tools (AGENT-SAFE)

- `add_task_ref(task, url, title?)` and `remove_task_ref(task, url)` in `skill_projects/writes.py`. The names stay clear of `link_tasks`, which links two tasks. Both call the TR-1 route, so the chat agent and a person write one path.
- `task_detail` in `reads.py` lists the references.
- **Done when:** `tests/unit/test_projects_task_refs_tools.py` shows that `add_task_ref` posts `{url, title}` to the TR-1 route for the resolved task, and that `remove_task_ref` deletes the matching row. The manifest and parity fences pass (`test_projects_agent_writes.py`, `test_projects_chat_coverage.py`, `test_projects_field_parity.py`).
- **Built 2026-10-13.** The argument is `task_id`, as in every other tool of the family. Both tools are class B, with one card each. `remove_task_ref` matches the URL, the stored ref or the ref id. All three send `refresh=false`, so no chat tool calls GitHub and each stays `open_world=False`, as every Projects chat tool must (`test_projects_agent_refusals.py`). A no-egress run keeps them. The card's next read fetches a title and a state. The agent's `own_tool_scope`, `chatPlacement.ts` and the receipt labels in `ProjectToolCards.tsx` carry both tools.

### TR-4 — the description renders, and a pasted image attaches (AGENT-SAFE)

- **View.** The saved description renders through `MarkdownBody`: paragraphs, lists, links, code and images. A click on it, or the edit button, opens the plain field as today.
- **Images from attachments draw inline.** `lib/markdownMedia.ts` treats every `/api/` path except the workspace proxy as remote, and draws it as a click-to-load placeholder. TR-4 adds one more safe path, matched by an exact pattern: `^/api/projects/attachments/<uuid>/[^/?#%\\]+$`. `markdownMedia.test.ts` fences it, with near misses that stay remote. `TaskBody` passes no `sessionId`, so `resolveMediaSrc` does not rewrite the path into the workspace proxy. Any other image URL keeps today's placeholder, because a chat tool can write a description too.
- **Paste and drop.** An image pasted or dropped into the description field or the comment composer uploads through the attachment route. While it uploads, the field holds `![Uploading name…]()`. When the upload ends, that becomes `![name](<attachment url>)`. A failed upload removes the placeholder and says so in a toast.
- A file that is not an image, dropped on the card, uploads as an attachment and inserts nothing.
- **Done when:** a pasted PNG shows in the Files list and inline in the rendered description. A dropped PDF shows in Files only. A file over the size limit shows the route's refusal.

### TR-5 — `#123` pills and links from the text (AGENT-SAFE, after `taskRefs.ts` lands)

- **Pills.** The title, the rendered description and each comment draw `#123` through `TaskPill`, found by `findTaskRefs`. Use the exports as they are when `task-ref-autolink` merges, and re-read them first. A link to a project (`/projects?project=<id>`) draws as a project pill.
- **Links from text.** When a person or an agent saves a title, a description or a comment, the gateway finds each `#N`. For each one that names a visible task in the same organization, other than this task, it adds a `relates_to` link. A GitHub or doc URL in the same text adds a TR-1 reference with `via = text`.
- **Never removed by an edit.** Deleting `#123` from the text keeps the link. A person removes a link from the Links section.
- **One grammar, two languages.** The gateway's `#N` finder is Python, and the client's is `findTaskRefs`. One JSON file of cases, `tests/fixtures/task_ref_cases.json`, drives both tests, so the two cannot drift.
- **Projects.** A project pill links nothing. A task belongs to one project already, so a task-to-project link adds little. A project pill opens the project.
- **Done when:** `#12` in a description draws as a pill with the task's title, and the task shows "relates to #12". `#9999` that names no task stays text. The shared case file passes in vitest and in pytest.
- **Built 2026-10-13** (branch `task-pills`, no migration). Review round 1 changed four rules. These are the rules as built:
  - **The task's own root, and nothing else.** `GET /projects/search/refs` takes an optional `root`. With it, the read answers from that root only. A number that root cannot resolve stays text and links nothing. There is no fallback to another root. A root never gives a number out again, so a #12 that moved roots, was deleted or is hidden leaves a hole for good. A fallback would fill that hole with the wrong task, and write a lasting link. The card sends its task's root (`taskRefResolverFor`). The chat sends none, so its answer does not change. A `root` that is not a uuid answers no rows.
  - **One read for the pill and the link.** `search.lookup_task_refs` serves the route and the save path. A number with two candidates gives no pill and no link.
  - **Only what is new in this edit.** A number or a URL links only when the field's old value did not hold it. A PATCH compares each field with its old value, and a comment edit with the old body. A new task, a new comment and a new step have no old value. So a link that a member removed stays removed, until somebody types the `#N` again.
  - **The card.** `MarkdownBody` with `taskRefs` alone runs the plugin in a `names: false` mode. Only the `#123`s change. A «mark», an email and a bullet stay as written. `markdownChatGolden.test.ts` holds the chat's output byte for byte. The title draws its words in a span and keeps the edit on a pencil button, because a link may not sit inside a button. A link to `/projects?project=<id>` draws as the project pill (`ProjectLinkPill.tsx`). The My Tasks title reads its task's root (`MyTask.rootProjectId`), as the body below it does.
  - **One Markdown layer.** `prose_of` in the gateway follows what the card draws as words. It skips a code block: a fence at any indent, or an indented block past the list's content indent. It also skips a code span (also across a line), a reference definition and a link's words. The card draws no pill for `\#12`, `&#35;12` or `_#12_`, because the finder refuses them in the source. The `markdown_cases` of `tests/fixtures/task_ref_cases.json` hold the two sides together. Where they cannot agree, the rule is no pill and no link.
  - **The text path.** `routes/projects/text_links.py` runs after the save commits, in its own transaction. A database failure logs `projects.text_links.failed` and the save stands. Any other exception raises, because it is a defect.
  - **The caps.** At most 20 numbers and 20 URLs for each task, and at most 25 tasks in one save. A larger bulk edit links nothing and logs one `projects.text_links.capped` line. This was chosen over set-based inserts because a bulk edit of text across many tasks is rare, and the budget keeps the awaited work short.
  - **Which URLs.** A GitHub pull request, issue, commit, branch or comment, and a document (Google, Figma, Notion). A plain link and a GitLab or Bitbucket link stay text. A URL in code adds nothing.
  - **No second link.** A pair with a link of any type, in either direction, gets no `relates_to`. A reference is idempotent through its unique key.
  - **The write paths.** `POST /tasks`, `PATCH /tasks/{id}`, `POST /tasks/{id}/comments`, `PATCH /comments/{id}`, `POST /tasks/bulk`, `POST /my/tasks`, `POST /my/tasks/batch`, `POST /my/tasks/{id}/subtasks` and the steps of `POST /my/tasks/{id}/organize`. The chat tools and the MCP tools reach the same routes. `test_task_refs_text_links.py::HOOKED` names them.
  - **Not hooked, on purpose.** The import writer, because a number there names the source system's task. Recurrence and merge, because they copy text that was read already. A revert, a workflow automation, intake, and the email or WhatsApp capture (`item_lens.insert_capture`), because no member typed the text.
  - **One copy of each insert.** `refs.insert_ref` and `relations.insert_task_link` serve the routes and the text path. Each writes the `link` activity its route writes.
  - Fences: `test_task_refs_text_links.py` (R8 on a private database) and `taskRefs.test.ts`, both over `tests/fixtures/task_ref_cases.json`.

### TR-5b — the word form `task 3596`, in the chat reply only (task 1595, built 2026-11-22, changed 2026-11-30)

A chat answer often writes "task 3596" and not "#3596", and that number stayed text. The owner chose the narrow slice on 2026-11-22 (answer 209e4bcb). Later that day the owner limited it to the chat reply render (answer 7dbf65d9).

**The owner's choice, 2026-11-30, on task 1595: "Link only a task that the reply really used."** The words `task N` link when the assistant read or made task N in that reply, or when the task's title follows the number. Ordinary counts and amounts stay text. So does a mention of a task that the assistant did not look up.

**When it links.** `TaskWordRef` (`ChatTaskRef.tsx`) holds these steps, in order.

1. While the block streams (it holds the caret), the words stay as written. There is no lookup. A finished block of the same turn can link.
2. **The reply used the task.** Exactly one used task has the number, and a written «title», if any, is its title. The pill draws from the tool result, with no request.
3. Two used tasks fit: the words stay, with no lookup. A written «title» can pick one of two tasks that share a number.
4. No «title» follows: the words stay. **A word-form number is never looked up on its own.** A «name» of a person or a status is no title, and it keeps its own pill. So does a tag or a project.
5. A «title» follows: the lookup (`GET /projects/search/refs`) links only when one visible task has that number AND that title. A title that disagrees leaves plain words, also for a used task. This is the rule of `#N «Title»`.

**What "used in that reply" means** (`lib/turnTasks.ts`):

- The result is part of THIS message: a tool of the turn, or a step of a sub-run that the turn asked (`subAgentTools`). The words of a sub-run's answer do not count.
- The tool is a Projects tool, by its exact name (`PROJECT_CARD_TOOLS` and `OTHER_PROJECT_TOOLS`). An email, a CRM record and a connected MCP server count for nothing.
- The call finished, and `entityIndex.ts` reads the number, the title and the id from its result.
- The turn is by an agent that owns tasks (`taskRefModeForTurn`). Any other turn links no word form.

**History.** A saved turn keeps its tool events, so it links the same tasks after a reload. A turn saved with no tool events links only by a title.

**Forms for a used task only** (rule 9, `findUsedWordRefs`). The reply read or made the task, so these name it too. For a task that the reply did not use, they link nothing, and they ask nothing.

- A colon: `Created task 12: Fix the login.` and `Task 12: done.`
- The word priority: `Raised task 12 priority to High.`
- `task number 12` and `task no. 12`.
- A list after the plural: `Tasks 12 and 235` and `tasks 12, 34 and 235`. Each number links only when the reply used it. One number after `tasks` is a count.
- A «title» after one of these joins it when it is the title of that used task, also past a colon (`task 12: «Fix the login»`). Another title leaves the words as written.

The guards of a count, an amount and a range still hold. They are `%`, `of N`, a range, a decimal, a time (`task 10:30`) and the card line `task 1: #7`. A `%` or `of N` after a list refuses the whole list. A URL, another kind of number and the other rank words of rule 7 refuse a number too.

**What a written title is.** "The task title follows" means the «title» form: the «name» that follows the number, with only white space between them. Code cannot know that other words are a title without a lookup. So `task 235 Spec the tool` stays words when the reply did not use task 235.

A «name» is not a title when it resolves to a person, a status, a tag or a project, and no task carries it. The index of the reply decides this, so a status that the turn never printed reads as a title.

**One pill.** `task 235 «Title»` is one node of the Markdown plugin, so it draws one pill and one link, as `#235 «Title»` does. `task ` stays words before it.

**Where it holds.** `findTaskRefs` takes the option `{ wordForm: true }`, and it is off by default. `remarkEntityPills.ts` reads it only in a mode with names. `MarkdownBody` and `MarkdownMessage` take the prop `wordForm`, whose value is the used tasks. Only `MessageBubble` sets it, on the two renders of the reply.

**Where it does not hold.** The task card's title, description and comments (`TaskRefText`, `TaskBody`) keep rules 1 to 7. So do a generative-UI card, `ProjectUpdateLine` and every other caller. The gateway's `text_links.py` saves links from a `#N` only, as before task 1595. A task number counts inside its root, so `task 3` in ordinary text is often a count or a heading.

**A `#N` does not change.** Its rules, its lookup and its pill are those of TR-5.

**The finder.** The word `task`, in any case, then spaces, tabs or no-break spaces on the same line, then a number that obeys rule 1. Examples: `task 3596`, `Task 12` and `(task 3596)`. `task #12` uses the old `#` rule.

- **No candidate of rule 8:** `tasks 3`, `multitask 5`, `subtask 6`, `my-task 4`, `task12`, `task-12`, `task: 12` and a line break after `task`. A `/` or a dash with a digit after the number makes none too (`task 3/4`, `task 5-7`, and the same with an en dash). A `%` after the number makes it an amount (`task 80%`). A number or a word `task` that is part of a URL makes none. The old guards still apply from the number.
- **A position is none.** The Projects tools write `task 5 of 7` (`forms.py`) and the card line `task 1: #7 «Fix the extruder»` (`guarded.py`). So `of` and a digit after the number make none (`task 5 of7` too). A colon after the number makes none, and so `task 10:30` is none. The `#7` in that card line still links.

**Known limits.**

- A count whose number equals a used task still links: "do the task 3 times" in a reply that read task 3. So does a plan step ("Task 3: set up the box").
- After a colon, other words are not read as a title. `task 12: Buy milk` links the used task 12.
- The My Tasks tools (`my_tasks_*`) print no task number, so their tasks are never used tasks.
- The stream cuts a tool result at 2000 characters. A task after the cut is not a used task.
- `**task 235** «Title»` has the title outside the run of the number, so it draws as the number and the name apart.

**Fences.** `taskRefs.test.ts` runs the `cases` and `used_cases` of `src/lib/taskRefWordForm.cases.json`. Its source fence fails when a file other than `MessageBubble.tsx` sets `wordForm`. `chatTaskPills.test.ts` runs the `turn_cases` of that file and holds the chat reply from end to end. `turnTasks.test.ts` holds the used tasks.

`TaskPanelHeader.test.ts` and `taskRefs.test.ts` hold the card. `tests/fixtures/task_ref_cases.json` and `test_task_refs_text_links.py` do not change.

## 7. Verification commands

```
uv run pytest tests/unit/test_task_refs_classifier.py tests/unit/test_task_refs_route.py tests/unit/test_tenant_coverage.py -q
uv run pytest tests/unit/test_projects_task_refs_tools.py tests/unit/test_projects_agent_writes.py tests/unit/test_projects_chat_coverage.py -q
uv run pytest tests/unit/test_task_refs_text_links.py -q
uv run ruff check <touched files> && uv run mypy <touched files>
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/app/projects src/lib/markdownMedia.test.ts src/lib/taskRefs.test.ts
cd workbench/control_plane && npx playwright test e2e/visual/task-refs.visual.ts --project=visual
```

The rig file `e2e/visual/task-refs.visual.ts` is written for the review and not committed (`.claude/skills/visual-review`).

R8: run the route test against a private database (`bash scripts/dev_db.sh`), never the shared scratch one.

## 8. Later work, named so it is not built by accident

- **A GitHub App with a webhook.** Planned since 2026-10-18 in `github_integration.md`. That spec owns the App, the webhook, the auto-link, the checks columns of `pm_task_refs` and the merge-to-Done rule. This spec keeps the table, the route and the Links section, and adds nothing to that design.
- **The task key.** `github_integration.md` §10.2 defines a short form for a branch name, `mt-<8 hex>`. A per-project key (`MET-123`) stays later work, because `task_prefix` has no unique constraint.
- **Unfurl for other providers,** through an allow-list of hosts, after a request-forgery review.

## 9. Change log

- 2026-10-13 — Written. Research of Plane, Linear and OpenProject in §2. The table follows `external_agent_access.md` §11, with `issue`, `comment` and `doc` added, and `fetched_at` and `via` as columns.
- 2026-10-13 — The spec audit (GO-NARROWED) changed six things. The activity table is `pm_activities`. EA-6 keeps only the MCP tool. TR-1 states the disclosure rule and reads GitHub outside the transaction. The chat tools are `add_task_ref` and `remove_task_ref`, with a named test. TR-4 adds one safe image path. TR-5 names the real exports.
- 2026-10-13 — TR-1 and TR-3 built. Migration 255 holds the table. The status header, §6 and the WS-57 row say so.
- 2026-10-13 — TR-5 built on branch `task-pills`. §4 names the merged exports. §6 TR-5 records the root rule, the caps and the write paths.
- 2026-10-13 — TR-5 review round 1. A root resolves a number alone, with no fallback. Only a number that is new in the edit links. The two Markdown layers share one case file. One save links at most 25 tasks. The My Tasks title and the organize steps join.
- 2026-10-18 — §2, §3 and §8 point to `github_integration.md`, which now plans the GitHub App, the webhook and the merge rule.
- 2026-11-22 — TR-5b built (task 1595). By owner answer 7dbf65d9, the word form `task 3596` links in the chat reply only. The card and the saved links keep the bare `#N`. The status header and §6 TR-5b say so.
- 2026-11-30 — TR-5b ported onto current `main` (task 1595). A percent and a dash range after the word form make no reference.
- 2026-11-30 — TR-5b changed by the owner's choice on task 1595. The word form links only a task that the reply used, or by the «title» after it. It never looks a number up on its own.
- 2026-11-30 — Review round: a used task links past a colon and `priority`, in a plural list and as `task number N`. A «name» of a person, a status, a tag or a project keeps its pill.
