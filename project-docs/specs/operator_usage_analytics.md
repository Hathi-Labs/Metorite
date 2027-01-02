# Aroh Usage: how each customer uses the platform, for our staff

<!-- ste-tier: strict -->

**Status: ACTIVE, 2026-12-28. Verified against code on 2026-12-28, at `main`
`32b2d9c487`.** Epic task **7032**, spec task 7033. Decision **D279**. Ishaan
approved the plan and the build on 2026-12-28. USG-1, USG-2, USG-3, the cards of
USG-3 (task 7063) and the Console half of USG-6 (task 7054) are built and dark. The
board holds the state of each slice.

**This file owns** the record of module use, its daily totals, the push to the
Console, and the Usage pages of the operator console.

**Other owners.**

| Topic | Owner |
|---|---|
| Reports of AI use, credits and cost | `ai_metering_and_analytics.md` |
| The report that a customer admin reads | `launch_surface.md` §12 (D273) |
| Staff roles and assigned customers | `operator_signin_and_record.md` §11 (D277) |
| The look of the console | `operator_console_redesign.md` |
| The look of the Usage tab | The lane opglass, task 7053. This file owns the data |

**Intent page:** `../research/aroh_usage_2026-12/README.md`.

**Short paths.** `cc/` is `apps/services/customer_console/customer_console/`.
`oc/` is `workbench/operator_console/src/`. `gw/` is
`apps/services/gateway/gateway/`. `cp/` is `workbench/control_plane/src/`.

---

## 1. What Ishaan asked

```text
we are moving to more detailed analytics system on the aroh operator console to
understand user behaviour and how each user on an org is using the platform
not literally what they are searching or what they are doing, just what modules
they are using
People will have access control over who can see what organisation
```

On 2026-12-29 he added:

```text
Don't add literally what they are searching for. Don't put top searches, related
question, and AI score for each. Let's just build what is required only to
improve the product and does not infringe on too much privacy.
```


### 1.1 In scope

- Which modules a person opens, on which days, and for about how many minutes.
- Counts of a closed list of acts, such as "app made" and "person invited".
- Totals for each customer, department and role.
- Four alerts and a follow-up note for each customer.

### 1.2 Not in scope

- The content of any work. §3 holds the hard rule.
- **Dropped by Ishaan on 2026-12-29:** groups made from searches or chat text, top
  searches, questions that a person repeats, and an AI score of an answer.
- Chat with the usage data, and the effect on revenue. Neither is planned.
- A score or a rank of a person (D192.5 stands).
- Work that a person does outside the platform. No page may imply it.
- A new view for the customer. D273 keeps its own report, with no unit below a
  day. The minutes of this spec show only to our staff.
- The reset of all customers to trial. Ishaan has not approved it.
- Credits and cost. The AI pages own them.

## 2. Definitions

| Word | Meaning |
|---|---|
| Day | A calendar day in India (`store.RANGE_TZ`) |
| Active person | A person with one or more presence rows or human acts in the day |
| Week, month | The last 7 days and the last 30 days, today included |
| Minutes | Clock minutes with the platform on the screen and a key, pointer or scroll act in the last 60 s. An **estimate**, and the page says so |
| Visit | A presence row of a module with no row of that module in the 30 minutes before it |
| Share | The minutes of one module, as a part of all minutes on the platform |
| Unknown | A group with its own row. The page never guesses |

**Who does not count.** A background job, an agent, a sandbox call, and our own
staff. Staff are the addresses in the Console table `operator`, in any state.

An act of an outside agent holds `via` in its audit row. The totals leave it out.

**AI use is not proof of an active person.** `usage_event.member_proven` is TRUE
when the caller verified the member (migration 045). A background job can work
for a proved member: `job_member_scope` binds the owner of a mailbox or a workflow
as proved. So a page from AI rows says "Used AI", never "Active".

**A person used AI only when the person started it.** The Console reads that from
the name in `usage_event.agent`. `cc/usage_keys.py` is the one place of the rule.
A proved member counts as a person in these cases:

1. The call is of a custom app (`app:<slug>`).
2. The name is in `PERSON_FEATURES`. A signed-in person causes these names:
   `chat.direct`, `chat.voice`, `crm.value_groups`, `email.compose_assist` and
   `projects.rules_propose`. A test reads the code of each one.
3. The name is set, it is not blank, and it is not the name of automatic work.

The name of automatic work is `<word>.<word>`, such as `email.automation`, or
`<module>.automation` for a real module, such as `team-chats.automation`. So a
member's agent `sales-team.automation` is a person. Automatic work counts in the
calls, and never as a person.

**The number is an estimate until USG-3, and the page says so.** Some buttons
share a name with an agent tool or a job, so those people do not count. An example
is the discovery of a new connection. An agent step of a workflow, and a task that a person
gives to an agent, count the owner as a person.

**A day with no proof is not known.** Rows from before migration 045 have no
`member_proven`. `knownFrom` is the first full day in India after the last such
day, so the day of the release is not known. Each figure, the chart and the table
of the modules start at `knownFrom`, when it is inside the period. The titles then
say "since" and the day. A period with no known day says "Not known", and never 0.
`POST /usage/record` still writes no proof. So a row with no proof from after the
day of the first row with one does not move `knownFrom`.

**Each percentage has its count beside it.**

## 3. The hard rule: no tenant text

The record holds keys from a closed list, ids, counts and minutes. It never
holds a URL, a page title, a search text, a chat text, a prompt, a file name or
a record name. No code reads a chat or a search to put it in a group, and no AI
model reads one for this purpose.

**One exception, for slice USG-4 only: the department name.** Ishaan approved
it in the plan. It is the `people.department` value, cut to 60 characters. The
job title never leaves the box. The box maps the title to one of five role
labels and sends the label.

A custom app sends its id. Its name does not go to the Console.

## 4. The shared shapes (fixed here, before the fan-out)

### 4.1 Module keys

The list is the ids of `packages/acb_common/acb_common/app_manifests/shell/*.json`,
plus `custom-app`. On 2026-12-28 the ids are:

`agents`, `appearance`, `approvals`, `artifacts`, `calendar`, `chat`,
`company-map`, `crm`, `dashboard`, `email`, `home`, `integrations`, `knowledge`,
`memory`, `notes`, `observability`, `organization`, `people`, `projects`,
`studio`, `tasks`, `team-chats`, `waiting`, `whatsapp`, `workflows`.

- `packages/acb_common/acb_common/usage_keys.py` holds `MODULE_KEYS`,
  `ACT_KEYS` and `ROLE_LABELS`. A test compares `MODULE_KEYS` with the files.
- The server refuses an unknown key.
- The Console holds a copy in `cc/usage_keys.py`, because it does not import
  tenant code. `test_usage_days_door.py` compares the two.

**From a path to a key.** The longest prefix wins, on a whole path part, as
`featureForPath` in `cp/lib/access.ts` does. `/` is an exact match only.

| Path | Key |
|---|---|
| `/` exactly | `home` |
| `/studio/package-preview?pkg=<uuid>` | `custom-app`, with the id |
| `/build/apps/<slug>` exactly | `custom-app`, with no id. The slug is never sent |
| `/build/apps/<slug>/edit` | `studio` |
| `/studio/workflows`, `/workflows` | `workflows` |
| `/studio`, each other `/build` path | `studio` |
| `/settings/appearance` | `appearance` |
| Each other `/settings` path | `organization` |
| `/<id>`, for each other module id of the list | That id |
| `/inbox`, `/foreman`, `/centers`, `/access`, `/connect`, `/machine-health`, and each path not named here | No key. Nothing is sent |

`/apps/<id>` redirects on the server, so the hook never sees it. A `pkg` value
that is not a UUID sends `custom-app` with no id.

**From an AI row to a key (USG-1).** `usage_event.module_slug` is free text, and
`app:<slug>` holds the name of a customer's app. So the Console maps it before
it answers: `app:` and what follows is `custom-app`, a word of the list is
itself, and each other value is Unknown. The answer never holds the raw value.

### 4.2 Act keys, and their sources

Each act is counted from a table that exists. The builder of USG-2 checks each
row again, on a real database.

| Act key | Source | The person | The time |
|---|---|---|---|
| `app_made` | `apps`, with no `via` in the `package.create` row of `app_audit` | `owner_email` | `created_at` |
| `app_published` | `app_audit`, kind `publish`, with no `op`, no `repair_of` and no `via` in `detail` | `user_email` | `at` |
| `app_shared` | `app_audit`, kind `action`, `detail.action` = `grant_upsert` or `detail.op` = `package.share`, with no `via` | `user_email` | `at` |
| `person_invited` | `app_user` | `invited_by` | `invited_at` |
| `tool_connected` | `integration_connections` | `connected_by` | `created_at` |
| `assistant_connected` | `agent_connection` | `member_email` | `created_at` |
| `workflow_made` | `workflows` | `owner_email` | `created_at` |
| `workflow_run` | `workflow_runs`, `trigger_kind` = `manual`, and `run_mode` is not `safe` | `started_by` | `started_at` |

**Only acts of this membership.** An act counts only when its time is not before
`app_user.created_at` of the person. A purge keeps `app_audit`, `apps` and
`workflows`. So without this rule, the acts from before a purge come back when
the same address is invited again.

**No act from before the flag.** An act counts only from the first India day with
a presence row of the organization. A day before it gets no row, and an
organization with no presence row gets no act.

**An outside agent.** Over MCP it can make an app and publish one, and both write
`via`. It reaches no route of the other six acts. A test holds that list of
routes closed.

**An agent of Projects.** A run that a person gives to an agent reaches no route
of an act. The run gate (`gw/routes/projects/run_gate.py`) answers 404 there, and
a test holds its list closed. A workflow that an agent starts has the
`trigger_kind` `api`, so it does not count. The audit row of a new app also names
such a run, as `dispatch:<agent>` in `via`.

**Two acts have no key.** An app that a person opens is a visit of `custom-app`,
because no table records the open of a Studio app. A shared file has no key,
because no code writes `artifact_shares`.

**Known limits.** The page shows a count as "about", and these are the causes.

- A row that a person deletes before the totals run is not counted.
- An app from before USG-2 has no `via`, so it counts as made by a person.
- The floor is a day. An act of the first day counts, also from before the flag.
- `app_shared` also counts a change of a role. It misses an install for everyone.
- `app_published` counts a press of Publish, also when a review waits.
- `person_invited` also counts a yes on a sign-in request. A second invitation
  of a removed person does not count.
- `tool_connected` misses a mailbox and a WhatsApp number. A reconnect can move
  the act to another person.
- `workflow_run` misses a run that starts from the API. It counts a test of a
  draft, because no column marks one.
- An address that matches no `app_user` row of the org is not a person.

### 4.3 The totals row

One row for each customer, person, day, kind and key.

| Field | Type | Rule |
|---|---|---|
| `day` | date | India day |
| `kind` | `module` or `act` | Closed |
| `key` | text | From §4.1 or §4.2 |
| `app_id` | uuid or null | Only for `custom-app`, `app_made`, `app_published`, `app_shared` |
| `count` | integer, 0 or more | Visits for a module, acts for an act |
| `minutes` | integer, 0 to 1440 | 0 for an act |
| `department` | text or null, 60 characters | From USG-4. Null before it |
| `role` | `owner`, `head`, `manager`, `member`, `unknown` | From USG-4. `unknown` before it |

### 4.4 The health totals (USG-6)

One row for each customer, India day, kind, key, module and department. No row
holds a person. The box counts, and only the count leaves it. `cc/usage_health.py`
is the one writer on the Console (migration 057).

| Kind | Closed keys | Source on the box | Split |
|---|---|---|---|
| `answer` | `ok`, `failed` | `agent_run.status` | Module |
| `error` | The values of `failure_events.surface` | `failure_events` | None |
| `vote` | `up`, `down` | `audit_event`, action `message_feedback`, `payload.vote`. The last vote of one person on one message counts | None: chat only |
| `input` | `typed`, `whatsapp` | `chat_message.member_typed` is true, `whatsapp_bot_messages.direction` = `in` | None |
| `voice` | `voice_clips` | `usage_event` on the Console, with the agent `chat.voice` | None |
| `record` | `task`, `crm_activity`, `app_record` | `created_by` and `created_at` of `pm_tasks`, `crm_activities` and `studio_records` | Department |
| Not built | `crm_lead`, `crm_deal`, `crm_contact`, `crm_company` | No column names the maker. So nobody can say that 5 people are behind the count | None |
| Not built: `fill` | The same four CRM kinds | `crm_field_fill.filled` and `total`, as the two sums | None |

**The rules.**

- **The module of an answer.** `agent_run` has no module. A closed list maps each
  built-in agent to a key of §4.1. Each other agent is Unknown, and its name
  never leaves the box.
- **A total of votes, input, voice or records holds only the days with 5 people or
  more.** The read leaves each other day out and says `partial`. When only small days
  are there, the count is null, and the page says "too few people". So a small
  customer has no such total. The box sends the number of people with each row, as
  `makers`. No answer holds that number, and nobody adds up the makers of days.
- **A window ends yesterday,** so a total holds full days only.
- **A department cell with fewer than 5 makers never leaves the box.** The box adds
  it to the row with no department. Until USG-4, `department` is null in each row.
- **Answers and errors show for each customer.** They measure the product.
- **What the box could not count is not 0.** The push names the kinds that it
  measured. Each other kind has null in the read.
- **`completed` is `ok`, `error` is `failed`, and `cancelled` counts nowhere.** A run
  that stopped for lack of credits counts as failed. A run that a restart ended
  counts as ok. So the page says "about".
- **`slow` is not built.** `duration_ms` includes the wait for a person who must
  approve a step. It needs a column that holds the time without that wait.
- **The errors are a minimum.** The writer keeps 20 rows for each error and hour. The
  page says "at least".
- **A vote that the person cleared still counts,** because the screen sends no clear.
- **The input kinds are counts, and never a share.** One message can hold many clips.
- **A record counts only when a person made it by hand.** An import, a sync, a form,
  a restore and an agent do not count.
- **Work of our own staff on the box counts,** because a row names nobody. The page
  says so. The voice clips leave our staff out.
- **No code selects** `chat_message.content`, `error_message`, `trace`,
  `tool_name`, `crm_field_fill.key` or the name of an app object.
- **`fill` is not built.** Only the sync of a CRM computes it, so a CRM of our own has
  none. It is a state of today, and it counts imported records too.
- **`failure_events` is behind the flag `TOOL_FAILURE_LOG_ORGS`.** With the flag off,
  the box leaves `error` out of `measured`. It never names a kind for a day from
  before the flag went on.
- **`voice` is counted on the Console,** because `usage_event` is there. It needs no
  push. The switch of the microphone is on the box. So the measured days start at the
  first clip of the last 90 days, and with none the voice is "not measured".
- **Mobile is left out.** No table says if a person works on a phone.
- **The cost.** The builder runs `EXPLAIN` on a real Postgres with one large
  customer. A count that reads the whole of `audit_event` or `agent_run` needs an
  index first, in its own migration.

## 5. The path

```text
app shell -> gateway -> usage_minute (tenant, 30 days)
                          |  one job for each org
acts that exist --------> usage_day (tenant, 60 days)
                          |  the box calls the Console
                          v
              Console usage_person_day (13 months)
                          |
              Console usage_company_day (kept)
```

### 5.1 Capture (USG-2)

**The hook.** `cp/lib/shell/usePresence.ts` runs in `AppShell`, beside
`usePinOpenCount`. It does not run on a chromeless route.

- It sends at a module change, and then once a minute. The send of a new minute
  needs an act after the last send, so one act gives one send.
- It sends only while the tab is visible and the person acted in the last 60 s.
- It reads that an act occurred. It never reads the key, the target or the text.
- After a skip for no act or a hidden tab, the next act sends at once.
- A custom app runs in a frame, and nothing reads the frame. The move of the
  focus into the frame is one act. An open app is not a person at work, so the
  focus alone gives no more minutes. **The minutes of a custom app are low.**
- A send has a limit of 3 s and no retry. The hook drops each error.
- The answer `{"on": false}` stops the hook until the next page load.

**The route.** `POST /usage/presence`, through `cp/app/api/usage/presence/route.ts`.

- The body is `{module, app_id?}`, with `extra: forbid`. No other field is legal.
  A refused body gives 422, and the answer and the log hold no value of it.
- The answer is `{"on": false}` when `JOB_QUEUE` is off, because no prune runs.
- The org and the person come from the session. The server sets the minute.
- A signed agent call, a sandbox call and a dispatched run write nothing. The
  rule is the rule of `_stamp_visit` in `gw/routes/admin/me.py`.
- An `app_id` that names no app of the org is dropped.
- The write runs under a statement limit of 1 s. A failure answers
  `{"on": true}` and logs the class of the error only, with no address.

**The table `usage_minute`:** `organization_id`, `user_id`, `minute`, `module`,
`app_id`, `at`. One row for each person, minute, module and app. A second send
in the same minute changes nothing. FORCE RLS, in the shape of migration 866.
`user_id` has `ON DELETE CASCADE` to `app_user`.

### 5.2 Daily totals (USG-2)

A job kind `usage_totals` runs from `worker.seed_hooks`, once an hour for each
listed org. The hooks run each 15 minutes, and a dedupe key holds a live job
only. So the hook asks `queue.seen_key` first. The box needs `JOB_QUEUE` on. It computes the last 3 India days again and replaces those rows of
`usage_day` in one transaction.

**Each minute counts once.** Two tabs can write two modules in one minute. The
job gives the minute to the module with the earliest `at`. The other module
keeps its visit.

**The cost of the acts.** `app_audit` has no index on the organization and the
time, on purpose. It was measured on 2026-12-28 with 300,000 rows of 20
organizations. With the index on the organization that production has, each of
the two reads takes 3 ms. With the new index, each takes 0.2 ms. The new index
holds 12 MB, and each action of each app pays for it. The job runs once an hour,
so 6 ms is cheap. Measure again when one organization holds 1 million rows.

A prune hook deletes `usage_minute` rows after 30 days and `usage_day` rows
after 60 days. `gw/failures/sync.py` is the pattern for the three parts. It is
not a push to the Console.

**A purge of a person.** Both tables go in `_PURGE_DELETES`
(`gw/routes/admin/members.py`) too. That list names a cascaded table on purpose.

### 5.3 The push (USG-3)

The box calls the Console, and the Console never calls the box. One job kind,
`usage_push`, does the forgets and then the pushes of one org. It holds one
advisory lock for each org, so the two never run at the same time. The lock is in
a transaction that does nothing else, because the pooler allows no session lock.

**The job.** The seed hook makes one job for each org and hour, 2 minutes after
the totals. The job has one try, so a Console that is down costs one call. The
marks hold what is left, and the next hour goes on.

**The time.** A whole call has 10 s, also when the Console drips bytes. No new
call starts 30 s after the start of the run, and no batch after 20 s. So the calls of one job end within
40 s, the forgets included. Our own database statements add to this, and the
worker cancels a job at 240 s.

**The turns.** No answer is a network error or the end of the 10 s. An HTTP
status is an answer.

- An org whose call got no answer waits alone for the next UTC hour. The other
  orgs go on.
- When two different orgs in a row get no answer, the box makes no usage call for
  any org for 10 minutes. So a dead Console costs the worker about 20 s in 10
  minutes, whatever the number of orgs.
- For 2 minutes after the pause, the org that waited longest goes first. So no
  org starves behind orgs that never get an answer.
- A job that must wait calls nothing. It queues one job for that time, and only
  one such job for each org is live. A forget waits in the same way.
- The turns are in the memory of the process, so a restart forgets them.

**The report.** An accepted push says that its own day is measured, and no other
day. So a run sends one push for today (India) with `people: []` when all of these
are true. It names nobody.

- The push flag is on, and the capture is on (`USAGE_PRESENCE_ORGS`).
- The run had no accepted push for today.
- The Console knows of each refusal of today (see below).

With the capture off, a report would make the Console show 0 people for a day that
nobody measured. After a refusal that the Console knows, a report changes nothing. A
pause and a failed forget send none.

**A refused day.** Somebody was active, and the Console refused the content. So the
day must never read 0. The body has one optional field, `not_measured`, which is false
by default.

- The box writes the day in `usage_push_refused` (`organization_id`, `day`, `told`)
  when a part stays refused after the split. It does so also when the run ends with a
  half that it did not send, or when a purge took a person of a half before the send.
  The row names nobody.
- It sends `{org_slug, day, people: [], not_measured: true}` for each day that is not
  told. After a 200 it sets `told`. Until then each later run tries again.
- The row stays, and nothing ends a refusal. It goes when the day leaves the 34 days.
- The Console keeps the day in `usage_refused_day`. Only the Console knows whom it
  stored. A person with no membership, our staff and an empty push store nobody, and
  each gets a 200. §5.4 holds the rule.
- With `not_measured` and people the Console answers 422.

**How long a false 0 can stay.** After a completed run, a day can read 0 for a person
whom the box did not send again yet:

- A person who joins on the Console after a drop: until the next India day.
- A person who is invited again after a purge: 1 to 2 hours, until the forget ends.

**What changed.** The table `usage_push_mark` holds `organization_id`,
`user_id`, `day`, `digest` and
`refused_on`. The digest is the SHA-256 of the sorted rows that
the Console accepted or refused.

- The job looks at the last 34 India days only. It deletes each older mark.
- It sends a person and day when the digest differs. A person with a mark and no
  rows now is sent with `rows: []`, and that clears the day in the Console.
- A mark holds the last content that the Console took or refused. There is none for
  a person that the Console dropped. The column `usage_push_member.dropped_on` holds
  the India day of the drop, and no address. The job tries that person again on the
  next India day.
- **413 and 422 refuse the content.** The job sends the two halves of the batch, down
  to one person, so one bad person holds back only that person. It goes level by level,
  so a run that ends early keeps each half that was accepted. A run makes 40
  halvings at most, with two calls each. Each day gets an equal part of what the
  newer days left, and one at least, so the bad people of one day stop no other day.
- **Known limit:** a run marks nobody when its time ends before a half is accepted.
  Each later run then starts the same split again. Example: 500 people, one bad person
  in each quarter, and 3 s for each call. In a test, 8 runs marked nobody. The day
  reads as null, and a faster Console or a repair of the bad content ends it.
- **Accepted limit:** the box can stop after a refused batch and before its halves, or
  between the two halves. The day then shows a number that is too low until the next run. It
  stays only when a purge takes a refused person before that run. That needs both within
  about 1 hour.
- The content that stays refused gets the India day in `usage_push_mark.refused_on`.
  The same content goes again once on each later India day, while the day is in the
  34 days. So a repair of the Console heals the days. New content goes at once.
- The other batches and days go on. The job writes one log line for each part that
  stays refused, with the org, the number of people and the status. The run fails at
  the end, with the count.
- **408 and 503 say "later".** They stop the run of this org, and the next run sends
  the same content. They pause no other org. Each other failure stops the run too.

**Who was ever sent.** The table `usage_push_member` holds `organization_id` and
`user_id`, and `dropped_on` from above. The job writes and commits the row before
the first send of that person. The row stays until the person goes. It is the
evidence for a forget.

**The door:** `POST /registry/usage/days`, on the deployment key, capability
`serve`. The operator arm is refused.

- The body is `{org_slug, day, people, not_measured?}`, 500 people at most. Each person is
  `{email, department, role, rows}`. A row is `{kind, key, app_id, count, minutes}`.
  Each level has `extra: forbid`. Until USG-4, `department` is null and `role` is
  `unknown`.
- A refused body gets 422 with the kind and the place of each error. No answer, no
  log line and no error holds a value of the body.
- **Placement is the boundary.** The Console takes `org_slug` only when
  the deployment of the key serves that org. A box with `deployment.app` reads
  `org_app`, enabled. Each other box reads `org_placement`. This is the rule of
  sign-in (`cc/auth.py`). An unknown slug and a slug of another box get the same
  404, `no such organization`.
- **A body has 10 MiB at most, and a person 500 rows.** The Console checks the key
  first. Then it counts the bytes while they arrive, and stops before the parse. The
  parse runs in a thread, because the process also carries the AI streams.
  An object with more than 20 fields stops the parse. Such a body of 9 MB stops the
  other calls of the process for about 0.3 s. It needs the key of a box, so we
  accept that.
- **A refusal of the size is a 413 or a 422, and a box reads both in the same way.** A
  push above 10 MiB gets the 422 of the door. The limits of the Console itself
  (`body_limit.py`) give a 413. No correct report comes near them.
- **A 408 means that the body came too slowly.** The box sends it again.
- **A call waits 8 s at most for a lock.** Then it gets 503. The box gives up at 10 s.
- **`not_measured`: true or false, and false when absent.** The box sends it with
  `people: []` after a 413 or a 422 for a batch of that day. The Console then removes
  the mark of the day. The mark stays when the day has a total, because somebody was accepted.
  With people it gets 422.
- The box finds the Console slug by the server map `org_aliases`. It never takes
  a slug from a request. An org whose own slug is the alias of another org sends
  nothing (`console_slug_for_org`).
- **No text of an address gives 422.** An address that names nobody goes in
  `dropped`, also an empty one and one that Postgres cannot hold. A forget of it
  answers 200. If not, one bad address stops the pushes of that customer. A second
  spelling of one person goes in `dropped` too.
- **A call commits within 60 s of its arrival, or never.** The Console takes the
  time before the read of the body, and checks it as the last act before the
  commit. A later call rolls back and gets 503. So the second forget of a person
  comes after each push that was in flight.
- `day` is not in the future, and not more than 35 days ago.
- Each person must have a membership in that org: `active`, or `suspended` after
  the person joined. An open invitation and a removed member do not count. The
  Console drops the others and answers their positions in the list, as
  `{"dropped": [int]}`, and never their addresses.
- A person of our own staff is accepted and not stored. So the box sends nothing
  again, and it does not learn who is staff.
- The Console replaces the rows of each person and day in one transaction. So
  the same push twice changes nothing.

**The forget of a person.** When `usage_push_member` holds the person, the purge
writes one row in `usage_forget` (`organization_id`, `email`, `created_at`). It
does so in the transaction of the purge, before the deletes. So a purge that
rolls back leaves no forget. The purge first locks the `app_user` row with `FOR
UPDATE`, and then it reads `usage_push_member`. So the job cannot add the person
between the read and the delete. A person who was never sent
gets no row, so no address stays for nothing. The purge takes the lock of the
totals job before the person row. If not, the two could wait for each other. So
the order is the totals lock, then `app_user`, then the usage rows.

- The job sends it to `POST /registry/usage/forget`, also when the push flag is
  off. The seed hook makes the job when a row waits.
- The body is `{org_slug, emails}`, 100 at most, with `extra: forbid`. The rule
  of placement is the rule of the push.
- The Console deletes each `usage_person_day` row of that person in that org,
  and answers `{"forgotten": true}`, also when there is none. Company totals stay.
  Each other body with a 200 is a failure.
- The Console asks no flag for a forget. It also works for a customer that is
  suspended, cancelled or deleted, and while its app is switched off. The push of
  an app that is off gets the 404.
- **What remains.** When a customer moves to another box, or its placement is gone,
  the old box gets 404. The named rows then stay until 13 months, or until the purge
  of the customer.
- **The job sends each forget two times or more.** A push that ended with no
  answer on the box can still commit in the Console, after the first forget. So
  each run sends each row that waits. The job deletes the row only after a 200 to
  a send at least 1 hour after `created_at`, on the database clock. The delete
  checks the hour again, because a new purge can come during the call.
- A row that waits stops each push of that ADDRESS. So a person who is invited
  again waits for the second forget. The other people of the org go on.
- **A forget that fails stops the pushes of that org.** It goes again in
  the next run after each status, also after a 413 or a 422. If not, a later forget
  would delete new rows of a person who was invited again.
- A row that waits more than 1 day gives an error log line each day, with the
  org and the age, and no address. The row goes after 13 months at the latest,
  because the Console holds no named row by then.

**The four tenant tables of the push** have FORCE RLS. `usage_push_mark` and
`usage_push_member` cascade from `app_user` and go in `_PURGE_DELETES`.
`usage_forget` has no key to `app_user`, because it outlives the person. It and
`usage_push_refused` go with the organization.

**An organization purge.** `_ORG_PURGE_DELETES` in `cc/main.py` gains
`usage_person_day`, `usage_report` and `usage_refused_day`. `_ORG_PURGE_KEEPS_TABLES` gains `usage_company_day` and `usage_company_active`.
The two doors and the purge take one advisory lock for each customer. So a push
that comes after a purge gets 404, and no two wait for each other. The two company
tables name nobody. They stay as long as the row of the purged customer, with no end
date.

### 5.4 The Console tables (USG-3)

| Table | Key | Life |
|---|---|---|
| `usage_person_day` | org, `user_identity_id`, day, kind, key, app | 13 months |
| `usage_company_day` | org, day, kind, key: people, count, minutes | Kept |
| `usage_company_active` | org, day: active in 1, 7 and 30 days | Kept |
| `usage_report` | org, day: the last moment of a report | Until the purge of the customer. The sweep leaves it |
| `usage_refused_day` | org, day: the Console refused somebody | Until the purge of the customer |

Our own staff are out of each count, also a person who becomes staff later. The
stored totals still count that person until the next push of the customer. When the
customer sends no more pushes, they keep that person.

**A push moves the totals by the change of its people.** It does not count the day
again from the named rows. If it did, the next push after a forget would take the
person out of the totals. The Console keeps no trace of a forgotten person. So a
person who comes back counts as a new one. That person counts twice in the totals of
the same day, and in the figures of 7 and 30 days for up to 30 days.

`usage_company_active` also holds the 29 days after the last use, because that use
counts in their windows. So a day with no push has its counts.

**The size of a push.** Measured on 2026-12-29 on a real Postgres, with 500 people
of 42 rows each. A push takes 0.6 to 1.7 s, also on a new table and also with
2,268,000 named rows. The box waits 10 s. The read of the tab for 90 days
of 500 such people takes 2.8 s, and of 50 people 0.4 s.

**A push never slows an AI call.** Each AI call takes the row of the customer `FOR
UPDATE`. So a push holds no lock on that row, and the five tables have no foreign
key to `organization`. New code that deletes or moves a customer must delete or move
their rows too. The daily sweep also deletes the rows of a customer that is gone.

**A day is measured when the box reported on it.** Each accepted push writes a row
of `usage_report` for its own day, and for no other day. A push with `people: []` is
legal, and it touches no total. The box sends one for today each hour while its
capture is on. So a customer with nobody active and a customer with tracking off do
not look alike. With the capture off and the push on, `tracking` is `stopped` after
26 hours. 
**A refused day never reads 0.** `not_measured` writes the day in `usage_refused_day`.
At the end of each push and each `not_measured`, a day of that table with no total has
no row in `usage_report`. So it reads as null, and a day with a total reads its number.
The rule covers all days of the customer, because a person who becomes our staff can
empty an old day. A repaired person with no rows also leaves the day null.

**The read for the tab.** `GET /admin/usage/active?org_slug=` answers counts only:

| Field | Meaning |
|---|---|
| `tracking` | `never`: no day is measured. `on`: the newest measured day is today or yesterday, with a report in the last 26 hours. `stopped`: each other case |
| `since`, `lastDay` | The first and the last measured day |
| `unmeasuredDays` | The days of the period, from `since` to today, that are not measured |
| `active` | The people of 1, 7 and 30 days up to today, and of the window before |
| `days` | The active people of each day of the period. Null when the day is not measured |
| `minutes`, `modules` | All minutes. For each module: people, minutes, visits, share |
| `acts` | For each act: people and count |
| `at_least` | On each entry of `active`, `modules` and `acts`. True when `people` can be too low, for one of two reasons. A person was deleted: the stored totals have more people than the named rows, our staff included. That leaves a whole window of `active` exact. Or the days hold one of `usage_refused_day`: somebody was active and not counted. That one stays, also after a repair. False when `people` is null. It never says who or how many |

A count is null when its window has no measured day, and never 0. With some days
missing it stays a number, and `unmeasuredDays` says how many. The window before is
null unless each day of both windows is measured. The people of a module are never fewer than on
its busiest day, because a forgotten person is in the totals only. The three
active counts keep the same rule when the start date cuts their window. After a
person is deleted, such a count is a minimum and not the exact number.

The read counts from the start date of the customer (`organization.counts_from`), and
`older=true` counts the days before it too.

Each entry of `active` has `unmeasured`: the days of that window from `since` to today
with no report. Today counts as one until its first report.

**The 13 months do not depend on a push.** The Console deletes the older rows of
`usage_person_day` for all organizations, on its own schedule, once a day. A push
that stopped or a flag that is off changes nothing. It is one more sweeper
in `_lifespan` (`cc/main.py`), beside `_tier_change_sweeper`.

### 5.5 The push of the health totals (USG-6)

**The door:** `POST /registry/usage/health`. The key, the placement, the lock, the
deadline and the 35 days are those of §5.3. A body has 1 MiB at most, the default of
`body_limit.py`, and a longer one gets a 413.

- The body is `{org_slug, day, measured, rows}`. A row is `{kind, key, module,
  department, count, makers}`. Each level has `extra: forbid`.
- `measured` lists the kinds that the box could count that day. A row of another kind
  gets 422.
- `makers` is absent for an answer and an error, and required for each other kind.
- The call replaces the kinds of `measured` for that day. Another kind keeps its rows.
- The rows go with the purge of the customer, and after 13 months.

**The read:** `GET /admin/usage/health?org_slug=&days=`. `days` is 7, 30 or 90, with no
free dates.

## 6. Access

**One system.** Tasks 7017 and 7018 build it (D277). This spec adds one right.

| Reader | Company totals | Named people |
|---|---|---|
| A staff person | Each assigned customer | No |
| A staff person with the right `named_usage` | Each assigned customer | Each assigned customer |
| `admin`, `super_admin` | By scope | By scope |
| The shared passphrase | Yes, until 7018 ends it | **Never: 403** |

- `operator.named_usage` is a boolean, default false. Task 7018 adds it. Only
  the person who may write a staff row may set it.
- The server checks the right on each read. A hidden button is not the control.
- Each route has a row in `MATRIX` (`cc/operator_roles.py`) and a scope class.
- A customer outside the scope answers 404 on each surface: the list, the
  totals, search, Activity, an export and Usage.
- Each opening of a named page writes one `control_audit` row: the act
  `usage.person.view`, the staff person, the customer and the target.
- No Usage page shows a name before 7018 is on `main`. USG-1 shows counts only.
- **A table that exists today shows names.** "AI by person" on the Overview tab
  shows addresses to each role. It is a report of AI cost, and USG-1 does not
  change it. USG-4 puts it behind the same right.
- No list sorts people by use (D192.5). A list of people is in the order of the
  name.

## 7. The screens

All words and parts come from `operator_console_redesign.md`. The four menu
entries stay. Metorite and Aroh use one code path.

1. **Customer page, tab Usage.** USG-1: people who used AI, by day, and AI use
   by module, with all calls beside the people. USG-3: active people for a day,
   a week and a month, modules, minutes, acts. USG-4: departments, roles, people.
   "Real use" stands over "AI use". A day with no report is a gap in the
   chart, and never a 0. A figure says how many of its days are not measured.
2. **Person drawer (USG-4).** Modules, days, minutes, last seen.
3. **Customers, tab Usage (USG-5).** One row for each customer in the scope.
4. **Alerts (USG-5).** The words go in the Alert column that exists
   (`attentionFlags`, `oc/lib/roster.ts`). No second column.

| Alert | Rule |
|---|---|
| Use fell | Active people of the last 7 days are under 60% of the mean of the 4 weeks before. The mean is 3 or more |
| Stopped building apps | No `app_made` or `app_published` in 28 days, and 2 or more in the 28 days before |
| May need seats | Active people in 30 days are 90% or more of the seats that are paid |
| Invited, never joined | An invitation is more than 7 days old, with no sign-in |

A customer with less than 5 weeks of totals shows no "Use fell". An empty table
says "None". A read that failed says so. The two never look alike.

**The follow-up note (USG-5).** A staff person picks a reason from a closed list
and can type a note. The act goes in Activity.

### 7.1 The wider list of 2026-12-29

Ishaan's rule: keep an item only when it helps to improve the product. When in
doubt, show the total of a company or a department, and not a person. Each number
is a count of a closed list. None of it needs a chat, a search or a field value.

| Item | How it shows | Slice |
|---|---|---|
| Apps made | Company total, the act `app_made` | USG-3 |
| Apps that somebody opened in the 30 days after | Not built. See the text under this table | None |
| Habit: people with 20 or more active days in the last 30 | Count and share, by department | USG-4 |
| Adoption: people who used the platform, of people with a seat | Count and share, company only. The Console knows no department of a person who never used it | USG-4 |
| Days from the invitation to the first use | Median of the company, of people invited after the first measured day. Under 5 people shows nothing | USG-4 |
| People who stopped: active in the 30 days before, and not in the last 30 | Count, by department | USG-4 |
| Errors and failed answers | Company total. Failed answers by module, errors by surface | USG-6 |
| Thumbs up and thumbs down | Company total, chat only | USG-6 |
| How people give input: typing, voice, WhatsApp | Company total. The list is closed | USG-6 |
| Records made by hand, by kind of record | Company total. Departments after USG-4 | USG-6 |
| Fields filled, such as 6 of 6 | Not built. See §4.4 | None |
| AI credits and tokens | By department and app. `ai_metering_and_analytics.md` owns the numbers | USG-6 |

**Apps opened after they were made: the stored rows cannot give it.** An app of the
older kind opens at `/build/apps/<slug>`, and §4.1 sends no id for that path. The
row of the app has an id and no kind. So such an app looks like one that nobody
opened. The box must send the id of that app first.

**Left out, because each one measures a person and not the product:** errors for
each person, records for each person, records of each sales person before and after
a date, and an estimate of saved time. Ishaan can put one back.

**A small department.** A department with fewer than 5 people shows in the row
"Small departments". If not, its total is the record of one person. A reader with
the right `named_usage` sees each department.

**The row "Small departments" has 5 people too.** When it has fewer, the next
smallest department folds in, until it has 5. The same holds for Unknown and for
the roles. A customer with fewer than 5 people has no split at all.

**Fixed windows only.** A split and a named read take 7, 30 or 90 days, and no
free dates. Two free ranges give one person by subtraction. No page shows a
department by module.

## 8. Flags

Each one is off by default. Task 7039 is the dated flip task, 2027-01-29.

**Each flag stays off for every live customer** (Ishaan, 2026-12-29). Shaurrya
stays off too. Ishaan gives a yes for each switch, one at a time. The code is
shared, so it ships on Metorite too, with each flag off.

⚠️ **No switch for a customer on two boxes** (advisory, task 7039). One customer can
have an `org_placement` on a Metorite box and an `org_app` on the Aroh box. The
report of a day has no box in it. So the second box replaces the rows of the first
one, and it can turn a day that is not measured into 0. Look for such a customer
before each switch, and before a customer with the switch on gets a second box. A switch there needs
a box in the four tables of 051 and the two of 057 first.

⚠️ **The two planes must mean one company** (advisory, task 7039). The box trusts equal
slugs. Before `USAGE_PUSH_ORGS` takes an org, it must have a `console_mirrored_at` or an
alias in `GATEWAY_OPERATOR_ORG_ALIASES`. With neither, a person compares the company on
the box with the customer of that slug on the Console.

- Never use `*` in this flag. It also takes each later company, which nobody compared.
- After a purge or a new use of a slug, take the org out of the flag and compare again.
  The stamp does not expire.

| Flag | Where | What it opens |
|---|---|---|
| `OPERATOR_USAGE` | Console | The Usage reads and the push door. Off, they answer 404 `usage_off`, the tab is absent and the Console stores nothing. The forget door and the 13 months work also when it is off |
| `USAGE_PRESENCE_ORGS` | Box, a list of orgs | Capture and daily totals |
| `USAGE_PUSH_ORGS` | Box, a list of orgs | The push |

## 9. What the privacy page must say (for a lawyer and Ishaan)

No agent publishes this text. Counsel writes it.

1. We record which modules each named person opens, and an estimate of the time.
2. We count some acts, such as an app made or a person invited.
3. We do not record what a person types, searches, reads or asks.
4. Our staff can see totals. Some named staff can see a named person.
5. We keep named totals for 13 months, and then totals of the company only.
6. We keep the minute records for 30 days.
7. We hold the department name and a role label.
8. Why we do it, the legal basis, and how a person objects or asks for deletion.
9. Who answers: us or the customer. Is the employer the controller of this data?
10. Whether the customer must tell its employees first.

## 10. The slices

| Slice | Task | Tier | Rung and demo | Needs |
|---|---|---|---|---|
| USG-0 this spec | 7033 | LOW | 1 | None |
| USG-1 the tab, from AI use | 7034 | STANDARD | 1. The tab of a made-up customer on the test stack | USG-0 |
| USG-2 capture and daily totals | 7035 | HIGH | 1. Two tabs, one count for each minute | USG-0 |
| USG-3 the push and the full tab | 7036 | HIGH | 1. Active people of a test customer | USG-2 |
| USG-4 departments, roles, person drawer | 7037 | HIGH | 2. Open a person, then see it in Activity | USG-3, 7018 |
| USG-5 all customers, alerts, notes | 7038 | STANDARD | 3. The customers to call today | USG-3, 7018 |
| USG-6 how well each module works, in totals | 7054 | HIGH | 3. The module with the most failed answers | USG-4 |

All of them are AGENT-SAFE up to the merge, dark. Each flip is OWNER-GATE.

### USG-1

**Files.** `cc/usage_keys.py` (new), `cc/store.py` (one read), `cc/main.py`
(`GET /admin/usage/people?org_slug=`), `cc/operator_roles.py` (one row),
`oc/lib/console.ts` and `oc/app/customers/[slug]/load.ts` (one read each),
`oc/lib/lifecycle.ts` (`TabKey`, `TABS`),
`oc/app/customers/[slug]/page.tsx`, a new `Usage.tsx` beside it.

**Done when.**

1. The read answers, for each day, the distinct people who started a served AI
   call (§2). Automatic work adds to the calls only. Each count, and the calls,
   start at `knownFrom`. A period with no known day answers `null`, and never 0.
2. It answers no address and no name. A test reads the whole answer.
3. Staff addresses are out of the counts.
4. A row of `app:acme-payroll` shows as `custom-app`, and an unknown word shows
   as Unknown. A test reads the whole answer for the raw words.
5. Off, the two routes answer 404 and the page has no Usage tab. The page asks
   `GET /admin/usage/status` for the tab. That route runs no SQL, and only the
   Usage tab runs the full read.
6. The captures pass in both brands, light and dark, at 1440 and 390 px.

### USG-2

**Files.** `packages/acb_common/acb_common/usage_keys.py`, one migration in
`infra/postgres/`, `gw/usage_presence.py`, `gw/usage_totals.py`,
`cp/lib/shell/usePresence.ts`, `cp/app/api/usage/presence/route.ts`,
`cp/components/AppShell.tsx` (one line),
`gw/routes/admin/members.py` (`_PURGE_DELETES`),
`packages/acb_common/acb_common/flag_registry.py`, `docs/flag_reload.md`.

**Done when.** Each fence of §11 with the mark USG-2 passes on a real Postgres.

### USG-3

**Files.** `infra/customer_console/051_usage_days.sql`, one migration in `infra/postgres/`
(`usage_push_mark`, `usage_push_member`, `usage_forget`, `usage_push_refused`),
`cc/usage_days.py` (new), `cc/main.py` (two doors, one read and the sweeper),
`cc/operator_roles.py` (one row), `oc/lib/activeUse.ts` (the types and the words of
the read), `gw/usage_push.py`,
`packages/acb_auth/acb_auth/console_resolve.py` (two client functions),
`gw/routes/admin/members.py` (the forget row), `Usage.tsx`.

**Done when.** Each fence of §11 with the mark USG-3 passes. On the test stack,
the tab equals a count by SQL of the tenant rows.

### USG-4

**Two parts, and the Console part deploys first.** Its door refuses a department
and a role until then, and each batch of the box would fail.

- **4a, Console:** a migration for the staff correction of a role,
  `cc/usage_days.py`, `cc/operator_roles.py`, `cc/main.py`, and a new
  `oc/lib/departmentUse.ts`.
- **4b, box:** a new `gw/usage_roles.py`, `gw/usage_totals.py` and
  `gw/usage_push.py`. The department is `people.department`. The role comes from
  `people.title` by a closed word list, and an empty title is `unknown`.

**A named read is a POST,** so a prefetch by the browser writes no record. In one
transaction it checks the flag, the scope and the right, writes the record, and
then reads the names. With no record, it gives no names.

**Done when.** The named fences of §11 pass. A staff correction of a role stays
after the next push. The job title is in no request to the Console. Departments of
4 and 6, of 1 and 9, and of 1, 1 and 8 people never show one person.

### USG-5

**Files.** One read in `cc/usage_days.py` and `cc/main.py`, and a new
`oc/lib/usageAlerts.ts`. No migration: a note is a row of the audit with the act
`usage.followup` and a reason from a closed list. The page takes the path
`/usage`, because a customer can have the slug `usage`. It starts after 4a.

**Done when.** Each alert has a test at its limit, one row under and one row
over. A person with 1 customer reads 1 row. A day that was not measured gives no
alert.

**Before the first edit,** tell the lane opconsole. It owns `roster.ts` and
`nav.ts`.

### USG-6

**Two parts.** 6a is the AI credits and tokens by department and app, on the
Console only, after USG-5. 6b is §4.4: one door and one table on the Console
first, then the counts on the box. The counts wait for `gw/usage_push.py` of USG-3.

**Files, Console half:** `infra/customer_console/057_usage_health.sql`,
`cc/usage_health.py`, `cc/usage_keys.py`, `cc/main.py`, `cc/operator_roles.py`.
**Files, box half:** `gw/usage_health.py`, `gw/usage_push.py`,
`packages/acb_auth/acb_auth/console_resolve.py`,
`packages/acb_common/acb_common/usage_keys.py` with a copy of `HEALTH_KEYS` and
`PEOPLE_KINDS` (add both to the test of the two copies), and an index on `agent_run` and on
`audit_event`, in `infra/postgres/`.

**Done when.** Each number equals a count by SQL on a real Postgres. A test shows
that no answer holds a person, a field value or a text. Two votes on one message
count once.

### The look

The lane opglass owns the look of the tab (task 7053). Agree with it before an
edit of `Usage.tsx`, `ui/BarChart` or `oc/app/ui/`.

## 11. The fences (R7)

Each rule is advisory until its slice builds the test.

| Rule | Test | Slice |
|---|---|---|
| A field outside the closed list is refused, on the route of the box | `tests/unit/test_usage_closed_keys.py` | USG-2 |
| The door of the Console refuses each field and key outside the list, and repeats no value | `tests/unit/test_usage_days_door.py` | USG-3 |
| The health door refuses each word outside the list, and repeats no value | `tests/unit/test_usage_health_door.py` | USG-6 |
| A day with fewer than 5 people is in no total | `tests/unit/test_usage_health_r8.py` | USG-6 |
| A kind that nobody measured is null and never 0 | the same file | USG-6 |
| A purge and the sweep take the health totals | the same file | USG-6 |
| `MODULE_KEYS` equals the shell manifests | `tests/unit/test_usage_closed_keys.py` | USG-2 |
| The two copies of the keys are equal | `tests/unit/test_usage_days_door.py` | USG-3 |
| Each path of §4.1 gives its key, and no slug is sent | `cp/lib/shell/usageKey.test.ts` | USG-2 |
| A raw `module_slug` never leaves the Console | `tests/unit/test_operator_usage_people.py` | USG-1 |
| An org or a person in the body gets 422 | `tests/unit/test_usage_presence.py` | USG-2 |
| Another tenant reads no row and writes no row | `tests/unit/test_usage_rls_r8.py` | USG-2 |
| Two tabs in one minute give one minute | `tests/unit/test_usage_totals_r8.py` | USG-2 |
| A slow or failed capture changes no page | `cp/lib/shell/usePresence.test.ts` | USG-2 |
| The same push twice changes nothing in the Console | `tests/unit/test_usage_days_r8.py` | USG-3 |
| A box cannot write an org that is not placed on it, for both kinds of placement | the same file | USG-3 |
| The company totals equal a count of the named rows, and a forget leaves them | the same file | USG-3 |
| A call that waits more than 60 s commits nothing | the same file | USG-3 |
| No text of an address gives 422 | the same file | USG-3 |
| A body over the limit stops before the parse, and after the key | `test_usage_days_door.py` | USG-3 |
| The parse of the largest push stops no other call for 100 ms | the same file | USG-3 |
| No code deletes a row of `organization` | the same file | USG-3 |
| A push marks only its own day | `test_usage_days_r8.py` | USG-3 |
| A day whose batch was refused reads as null and never 0 | the same file | USG-3 |
| A new report of an old day does not make `tracking` say `on` | the same file | USG-3 |
| An AI call and a sign-in never wait for a push | the same file | USG-3 |
| A forget works for a customer that is suspended, cancelled, deleted or switched off | the same file | USG-3 |
| Tracking that is on with nobody active, off, and off for some days look different | the same file | USG-3 |
| Our own staff is stored for nobody | the same file | USG-3 |
| A purge, a push, a forget and the sweep never lock each other | the same file | USG-3 |
| Named rows go after 13 months, also for an org with no push and with the flag off | the same file | USG-3 |
| The read of the tab holds no person, and "not known" is never 0 | the same file, and `oc/lib/activeUse.test.ts` | USG-3 |
| An act from before the membership does not count | `tests/unit/test_usage_totals_r8.py` | USG-2 |
| A person whose rows fall to none is cleared | `tests/unit/test_usage_push_r8.py` | USG-3 |
| A dropped person has no mark, and is sent again once a day | the same file | USG-3 |
| Refused content (413, 422) stops no other person, and goes again once a day | the same file | USG-3 |
| A forget that fails stops the pushes of the org | the same file | USG-3 |
| A forget that waits stops the pushes of its address only | the same file | USG-3 |
| A push that the Console ends late does not outlive the forget | the same file | USG-3 |
| A job in the pause comes back at its end, and nothing is lost | the same file | USG-3 |
| Seven dead orgs do not starve a healthy one, in any order | the same file, and `tests/unit/test_usage_push.py` | USG-3 |
| A dead Console costs the worker at most 30 s in 10 minutes | `tests/unit/test_usage_push.py` | USG-3 |
| A refused day never reads 0. It reads null until somebody is counted | `tests/unit/test_usage_push_r8.py`, `tests/unit/test_usage_days_r8.py` | USG-3 |
| A run with no push of today reports in, but not with the capture off | `tests/unit/test_usage_push_r8.py` | USG-3 |
| A Console that drips bytes holds one call for 10 s at most | `tests/unit/test_usage_push.py` | USG-3 |
| Only `{"forgotten": true}` says that a person is forgotten | the same file | USG-3 |
| A person who was never sent leaves no address | `tests/unit/test_usage_push_r8.py` | USG-3 |
| A purged person has no named row in the Console, also after a push in flight | the same file | USG-3 |
| A purge and a first send at the same time leave a forget row | the same file | USG-3 |
| A purge that rolls back leaves no forget row | the same file | USG-3 |
| Each usage route is in `MATRIX`, with a scope class | `tests/unit/test_operator_scope_matrix.py` | 7018, USG-3 to USG-5 |
| The shared passphrase gets 403 on each named read | `tests/unit/test_usage_named.py` | USG-4 |
| Each opening of a named page is in Activity | the same file | USG-4 |

**The commands.**

```bash
eval "$(bash scripts/dev_db.sh --export)"
UV_PYTHON=3.12 uv run pytest -n 2 tests/unit/test_usage_closed_keys.py \
  tests/unit/test_usage_presence.py tests/unit/test_usage_rls_r8.py \
  tests/unit/test_usage_totals_r8.py tests/unit/test_usage_push_r8.py \
  tests/unit/test_usage_days_door.py tests/unit/test_usage_days_r8.py \
  tests/unit/test_usage_health_door.py tests/unit/test_usage_health_r8.py
cd workbench/control_plane && node scripts/typecheck.mjs && npx vitest run src/lib/shell
cd workbench/operator_console && npm run typecheck && npm test && npm run build
```

## 12. Before production

1. Named sign-in (7027 to 7031) and the scope (7018) are live on that console.
2. A lawyer and Ishaan approved the notice of §9, and it is public. Ishaan postponed
   the check by the lawyer on 2026-12-29. It stays a step before each live switch.
3. Ishaan says yes for each switch and each Aroh customer.
4. The Metorite release goes through Vijay.
