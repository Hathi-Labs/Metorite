# Waiting — one list of what waits on you, and of what you wait on (WS-AP)

**Product:** Metorite · **Feature:** one list of what waits on a member, and of what the member waits on · **Updated:** 2026-12-29 · **Owner:** vjvarada

**Status:** 🟡 **SPEC, ACCEPTED. AP-1a MERGED, dark** (task 1616, `bf0ece44b`, PR 1797): the read seam of §7.3 with four kinds, behind `WAITING_ORGS` (empty by default). **AP-8a MERGED, dark** (task 1858, `f9b7969e2`, PR 1829, migration 359): the person ask of §7.1 and §7.2, behind `WAITING_ORGS` and `DECISIONS_ORGS`. AP-8b is NO-GO until the spec answers §8 B4 to B6.

**AP-1b SPECIFIED 2026-12-01, not built** (task 1616): the kinds `agent_question` and `archive_request`. Its audience is the owner's answer of 2026-11-06 18:29 (§2.2 item 2a). Its row and its done-when points are in §8.

**AP-1c MERGED 2026-12-01** (task 1616, `7939b7de4f`, PR 3254): the kind `person_ask` of §7.3, for the addressee only, in "For you". It reads `WAITING_ORGS` and `DECISIONS_ORGS`. The waiter half is AP-1d (task 4659), NOT dispatchable until the spec answers the points of its row in §8.

**AP-9a and AP-10a MERGED, dark** (tasks 4370 and 4371, `547a2c2f1`, PR 1940). Task 4370 replaces task 1859. AP-9a holds the form "Wait on someone", the chip and the extended read of §7.2. Both `WAITING_ORGS` and `DECISIONS_ORGS` must hold the org. AP-9b (task 2225) is NO-GO until the spec answers §8 B7 to B9.

**AP-9c MERGED 2026-12-01, dark** (task 4658, `69f9dea900`, PR 3270). The owner named four P1 faults before the flip of `DECISIONS_ORGS`, and this slice fixes them. They are the empty reply, the choices of the chat card, the date of the person asked, and the focus of the form. No server change and no migration.

**AP-10a MERGED, dark** (task 4371, `547a2c2f1`, PR 1940, beside AP-9a). PR 1944 is closed as replaced. Task 4371 replaces task 1860. AP-10a holds the chat tools `ask_person` and `withdraw_ask`.

**AP-10b BUILT 2026-12-29, dark** (task 2227): the view `waiting` of `home_read`, behind `WAITING_CHAT_ORGS` (empty by default). It also needs `HOME_TOOLS_ORGS` and `WAITING_ORGS`. The tool `answer_wait` is dropped.

**AP-9d BUILT 2026-12-01, dark** (task 4690, branch `ap9d-mt-5b99513c`). The chat tool `answer_decision` sends the words of a reply to a person ask. A 422 of the route now shows the text of the server. `DECISIONS_ORGS` must hold the org. A person ask also needs `WAITING_ORGS` (§7.2).

**AP-2a MERGED, dark** (task 1617, `779a453f99`, PR 1844): the page `/waiting` and its `preview` pane. **AP-BUG-1 and AP-BUG-2 are merged** (AP-BUG-2 is task 1896, the admin gate of `/actions`, PR 1811). The other slices are not built, except the parts that §2 names. The `/approvals` part of AP-2a is not built. It waits on AP-Q12. AP-Q13, the rule of its agent rows, closed on 2026-12-01 (§13).

On 2026-11-06 the owner accepted the recommended answers to AP-Q1 to AP-Q8 (§13). On 2026-11-29 the owner superseded AP-Q5 (a). AP-Q9 has a working default.

**AP-16 MERGED** (Metorite task 4346). Slice 1 merged as `fc91ffb9d5` (PR 3109). On 2026-11-29 the owner widened AP-Q10 (D239): an agent may name a person of the circle, or an owner, admin or manager. The named person may answer.

**AP-16 ask-for BUILT 2026-12-05, not merged** (task 5270, owner ask, branch `askfor-mt-c974c826`, no migration). The `ask_on_task` text says to name the decider in `for`, and to name an org owner for an owner gate. With no `for`, the answer of the call holds an `audience` line that names who sees the question in For me. The "Send to me" act in the Questions UI moved to task 5284, which waits on the owner's choice of the write.

AP-16 ships on the lists of D-EA-14, before AP-15, with no migration. The read routes and the bell of the named person stay dark behind `AGENT_QUESTIONS_ORGS`. Slice 2 merged as `7cd65dff59` (PR 3141): the reason tag "The agent asked you" and a card line for the reader. Task 3911 adds the name of the addressee to the wire. The card line now reads "To <name>", or "To you" for the reader.

**AP-16 "Send to me" BUILT 2026-12-05, not merged, dark** (task 5284, migration 640, branch `sendtome-5284-r2`). On the Everyone tab, a question with no decider says "No one named" and offers "Send to me". The press writes an `addressed` activity for the session member, and the question then shows in that member's For me. `external_agent_access.md` §12.8 holds the rule.

On 2026-11-08 the owner answered AP-Q11: "Needs attention" folds into "For you", as one "Needs you" (§5.8). AP-17 and AP-18 are not built. AP-BUG-3 is merged (task 2241, `c922445a9`).

**AP-BUG-4 BUILT 2026-12-24, PR 4958** (task 6720, Rung 0, no flag, no migration). A handler that raises now leaves its row `failed`, and two approves of one action run it once. §8 holds F1 to F9 and the rules.

**Verified against code on 2026-11-06 at `97da742ae`.** Each path in §2 and §9 was read on that commit. The open branch `l6s-waiting-list` (task 1750) was read at its head on the same day.

**Board:** WS-AP in `work_plan.md` §2.1. **Decisions that bind it:** D12, D52 to D54, D87, D89, D99, D103, D124, D145, D171, and ALN-Q5 of `project_alignment.md` §14.

**Metorite:** project "Proactive Intelligence", epic 1615. This spec is task 1855 (AP-0). The slices are listed in §8 with their task numbers.

**Gate summary:** every slice is AGENT-SAFE to build dark. The owner accepted the new sidebar row (AP-Q1), so AP-2c adds the live pane to `launch_surface.md` §2 in its PR. Each production flag flip is named in its PR with the box and the evidence.

---

## 0. The ask, and the answer in one screen

The owner, 2026-11-06, in chat:

```text
"Currently I have to open every single project to see the agents that are waiting for me,
instead be able to see it all in one place."
"Should we show everybody all the agents waiting? Should it be dependent on whether you see
the agents only waiting on the persons whose task that is? Should the admin see all of the
agents that are waiting and be able to filter on the basis of the person?"
"Agents waiting for you could be one of the surfaces that we see on the left-hand side."
"It's not only agents, but other human beings are also waiting for our inputs. A human being
should be able to specify that one particular task that they are working on is waiting for
another person on Metorite."
```

Later the same day, in chat:

```text
"Even when a task is not assigned to anybody and an external agent is working on it, we need
to figure out a way for 'Awaiting Attention' to show up to the right persons, or all relevant
people."
```

**The answer.**

1. **One sidebar row, "Waiting", opens one page.** The page has two lists. "For you" holds every agent question, approval and person ask that waits on you, in every project. "On others" holds every person you wait on.
2. **A wait has one addressee.** Your list shows only the waits addressed to you. Other people see a wait on its task, as "Waiting for Priya", and never in their own list.
3. **An admin gets a Team lens, not a second app.** It shows every wait on the tasks that the admin can open, with a filter by one person. It shows no count for each person and no ranking (ALN-Q5).
4. **A person waits on a person with one verb: Ask.** On a task, the member picks "Wait on someone" and names the person. Then the member writes the need and picks an optional date. The person gets the ask in "For you" and answers it in place. The answer posts on the task.
5. **No new store for asks.** A person ask is a row of `pm_decisions` (migration 332) with the new source `person`. Agent questions stay in `pm_agent_runs`. The page reads each store through one read seam (AP-1).
6. **A wait that no person owns still reaches people.** The owner added this later the same day (§4.5). A ladder names the addressee. It tries the run's member first, then the assignees, the watchers, the project lead and the admins. The people near the task (the circle) see the wait at once. They also get it in their count when the member cannot act, or after 24 hours with no answer.

---

## 1. Scope and non-goals

### 1.1 In scope

1. The read seam AP-1, over every store where a wait lives (§7.3).
2. The sidebar row "Waiting", its count, and the page `/waiting` with "For you", "On others" and the Team lens (§5).
3. The person ask: create, answer, decline, withdraw, nudge and expire (§6, AP-8).
4. The entry points of the ask: the task card, the comment box and the chat (§6.5, §6.6).
5. The task card chip "Waiting for Priya", and the Projects filter "Waiting on me" for person asks (AP-9).
6. My Day: the top waits in "Needs you", with "See all" to the page (AP-3).
7. Reach: when an ask is loud enough to push (AP-5).
8. A wait that no person owns: the addressee ladder, the circle and the open wait (§4.5, AP-15 and AP-16).

### 1.2 Non-goals

1. **No score for any person.** No view counts, ranks or times a person's answers. ALN-Q5 binds this spec as it binds `pm_decisions`. The Team lens filters by one person. It never groups by person.
2. **No change of the task's status.** A wait is not a status. The status is the team's, and a wait is one person's need (`project_management_app.md` §9.12.9).
3. **No auto-share.** An ask never opens a task to a person who cannot open it. The member shares the project first (D12).
4. **No ask to a person outside the organization.** The private "Waiting for" of the overlay keeps that case (§3.3).
5. **No new approval stack.** A held write keeps its own store (`pending_actions`) and its own exact-payload card (D124.2).
6. **No ask from an agent to a new person in v1.** An agent asks its own member, as `ask_on_task` does today. AP-16 (AP-Q10, widened by D239) lets it name one person of the circle, or an owner, admin or manager. AP-14 lets the member forward a question, later (AP-Q7).

---

## 2. What exists today

Each fact was read on `97da742ae`.

### 2.1 The waits, by store

| Kind of wait | Store | Addressed to | Where it shows | Who else sees it |
|---|---|---|---|---|
| Agent question on a task | `pm_agent_runs`, state `awaiting` (`267_pm_agent_runs.sql:60`) | The run's member. `ask_on_task` has no recipient field (`agent_edge/tools.py:5748-5781`) | The task pill, the Projects filter "Waiting on me", the strip count, the bell `agent_question`, the chat tool `waiting_agent_requests` (`skill_projects/reads.py:1834`), the project panel "Waiting on people" | The bell goes to assignees and watchers too (`agent_runs.py:1256-1263`). Any person who opens the task can answer a free question (`agent_runs.py:1117-1118`) |
| Archive request | The same run, a typed question | The run's member | The task, the bell of the member only (`agent_runs.py:1230-1231`) | Only the member answers (`agent_runs.py:973-982`) |
| App request | `pm_agent_runs` with no task (migration 342) | The member | Integrations, AI agents, "Waiting for you" (`WaitingRequests.tsx`). Dark behind `APP_REQUESTS_ORGS` | Nobody |
| Held write | `pending_actions` | No approver column (`needs.py:46-47`) | `/approvals`. My Day for admins only (`needs.py:40-47`) | Only an org admin. AP-BUG-2 (task 1896) fixed the open read. The `/actions` router now demands `ADMIN_PERMISSION` too, so another member gets 403 on the list, on approve and on reject. `test_actions_pending_admin_r8.py` is the fence |
| Chat card | `chat_pending_ask` (migration 237) | `actor_email` | The open chat. My Day `agent_asks` and `AiWaitingCard`, both dark | Nobody |
| Decision | `pm_decisions` (migration 332) | The named `decider` | The bell `decision`, the task panel, My Day. Dark behind `DECISIONS_ORGS` | Others see `{decider, expires_at}` and the answer comment (`decisions.py:428-441`) |
| I wait on a person | `pm_task_personal.waiting_on` (migration 188) | Nobody. It is the waiter's private overlay | The waiter's "Waiting" chip in My work (`myTasks.ts:142`), `WaitingForView.tsx` (unreachable while `NEXT_PUBLIC_PROJECTS_MY_WORK` is on), the waiter's My Day `waiting_quiet` after 5 days (`feed.py:390-409`) | Nobody. The waited-on person has no list |

### 2.2 Facts that shape the design

1. **No list crosses projects for agent questions.** `GET /projects/agent-runs` is scoped to `member_email = :me`, newest first (`agent_runs.py:1835-1891`). The project panel lists one scope at a time (`analytics_waiting.py:341-349`).
2. **Task 1750 (PR 1741) merged as `c4c17132f`.** It adds `order=oldest` and `with_task=true` to that route. It draws "Waiting for you (N)" above the held writes on `/approvals`. Each question answers in place with `ElicitationCard`. It lists the caller's own runs only.
2a. **EA-18a merged as `4dfbe3b13`** (WS-55, D-EA-14, dark behind `AGENT_QUESTIONS_ORGS`). `routes/projects/agent_questions.py` serves `GET /projects/agent-questions`, a second list of agent questions. ⚠️ **It conflicts with AP-Q2.** D-EA-14 point 1 lists a question for the task creator, the assignees and the run's member. AP-Q2 lists it for the run's member only. **ANSWERED 2026-11-06 18:29 UTC** (task 1616, answer `3e4757b2`): `WAITING owns the list; audience is the run's member only (AP-Q2a)`. The choice text said: "AP-2/AP-3 own the list. EA-18c becomes a link to /waiting. Task creator and assignees see a chip only." AP-1b needs one part of this answer: the Waiting seam lists a question for the run's member only. ⚠️ Two other parts of the choice text did not happen. EA-18c (`4b00f346da`) merged with its own tab and not as a link, and EA-18e (`f839162ddf`) added an in-card answer. The lists of D-EA-14 still show a question to the creator and the assignees, not a chip only. D239 (2026-11-29) later adds the named person to those lists. No owner text retires either side. AP-Q14 (§13) holds this conflict, and AP-1b changes no list of Projects.
2b. **EA-18c merged as `4b00f346d`** (task 1808, PR 2130). With `AGENT_QUESTIONS_ORGS` on, `/approvals` draws the tabs "Actions" and "Agent questions". With the flag off, or after a failed first read, it draws the task 1750 section (`approvals/lib/approvalTabs.ts`).
3. **The Projects filter "Waiting on me"** keeps a task when a run is `awaiting`. The caller must be the run's member or an assignee (`agent_focus_clause`, `filters.py:1819`). It covers agent runs only.
4. **A person cannot mark "waiting on X" and keep the task.** Delegate replaces every assignee (`lens.ts:941-944`, `tasks.py:2221-2227`). The overlay route takes `waiting_on` alone (`personal.py:175-189`), but the read side names the current assignees minus me (D77, `personal.py:1180-1208`).
5. **The nudge** writes one bell row of kind `nudge` (`personal.py:3147-3276`). It has no rate limit, because nothing reads `last_nudged_at` before a send.
6. **BUILT (task 1857, AP-BUG-1).** Before the fix, the Projects bell drew every `nudge` as "{A} has gone quiet on {task}. Resume or release it." (`notifications.ts:79,97`). That text belongs to the stranded-run nudge of `agent_run_sweep.py:100-102`. So a person's nudge read wrong. `describe()` now tells the two apart by the actor. The sweep stamps an `mcp:` or `agent:` client. A person stamps their address. No producer changed.
7. **`pm_decisions` has no ask route on purpose** (`decisions.py:16-19`). An HTTP ask lets a member, or an agent with a member's connection, put a card on another member's bell. AP-8a adds the route, and §7.2 holds its guards.
8. **The no-score fence.** `tests/unit/test_decisions.py:180-200` refuses an index that names `decider`, `answered_by` or `asked_by`. It refuses `group by`, `count(`, `rank` and `score` in the service too.
9. **The sidebar has a count already.** The My Day row shows the feed total and the AI runs that wait (`Sidebar.tsx:1322-1381`). Since GL-12, "Needs you" is folded into that row (`navigation_shell.md:288-294`). `NavPane.badge` exists and no pane sets it (`nav.ts:89`).
10. **Roles.** `is_admin` is `admin:members:read` (`routes/admin/me.py:243`). The seeded `manager` role holds it too. The read-all right is `data:org:read`. A task in a personal space stays hidden from it (D-OP-15, `one_projects_app.md:395`).
11. **A team view is a filter**, `?scope=` on a page, that reads `reader_scope`. It shows nothing that the reader cannot open (`navigation_shell.md:789-808`, D87).

---

## 3. The model

### 3.1 One wait

A wait is one fact with seven parts.

| Part | Meaning |
|---|---|
| **Waiter** | Who cannot go on: an agent run, a chat run, a held write, or a member |
| **Addressee** | The ONE member who must act. The ladder of §4.5 names that member. An open wait has more than one (§4.5) |
| **Circle** | The people near the subject: the assignees, the watchers and the project lead. They see the wait, and they do not count it (§4.5) |
| **Subject** | The task, the chat or the held write. The row opens it |
| **The ask** | A question, an approval, or a short request. It is text that another person wrote, so it shows fenced as data |
| **Since** | When the wait started |
| **By when** | Optional. A person ask may carry a date. A decision carries `expires_at` |

A wait ends in one of five ways: **answered**, **declined** ("Not me"), **withdrawn** by the waiter, **expired**, or **closed** with its subject.

### 3.2 The kinds

| Kind | Store | Waiter | Addressee | The answer act | State |
|---|---|---|---|---|---|
| `agent_question` | `pm_agent_runs` | An external agent | The run's member, by the ladder of §4.5 | The options, or free text | Built |
| `archive_request` | `pm_agent_runs` | An external agent | The run's member only. The circle can nudge (§4.5) | Approve or Keep | Built |
| `app_request` | `pm_agent_runs`, no task | A Studio app | The member | Approve or Decline | Built, dark |
| `chat_ask` | `chat_pending_ask` | Mira, in a chat | The chat's member | Opens the chat at its card | Built, dark (WAIT-1) |
| `held_write` | `pending_actions` | A workflow or an agent | An admin, until AP-7 names an approver | "Review" opens the exact payload | Built |
| `decision` | `pm_decisions`, source `align` or `auto` | The alignment check, or an unattended run | The named decider | The options | Built, dark |
| `person_ask` | `pm_decisions`, source `person` | A member | Another member | Reply, a choice, or Not me | **New, AP-8** |
| `waiting_for` | `pm_task_personal.waiting_on` | The member | A person, private | Nudge, or Got it | Built, private |
| `stalled` | `pm_agent_run_strands`, an open recovery record (`filters.open_recovery_sql`) | An agent that went quiet | The run's member | Resume, or Close the run | Built in Needs attention. **AP-17** |
| `dangling` | `pm_agent_runs`, an open run of a closed task (`filters.task_closed_sql`) | An agent still open on a closed task | The run's member | Close the run | Built in Needs attention. **AP-17** |
| `blocked` | `links`, an open block by a parked task (`filters.open_block_sql`) | A task blocked by parked work | The assignees of the blocked task. **Never counted** | Open the blocker | Built in Needs attention. **AP-17** |

The first seven kinds fill "For you". `person_ask` (as the waiter) and `waiting_for` fill "On others". AP-Q11 adds `stalled`, `dangling` and `blocked` to "For you" (§5.8).

### 3.3 Two verbs for a person: Ask and Hand off

A member who needs another person has two different needs. The product keeps them apart.

| | **Ask** (new) | **Hand off** (exists: Delegate) |
|---|---|---|
| The need | "I keep the task. I need your input." | "You do the task now. I track it." |
| The assignee | Does not change | Becomes the other person |
| Who sees the wait | Both people, and the task's readers as a chip | The waiter only (private overlay) |
| The other person's act | Reply, a choice, or Not me | Work the task |
| Store | `pm_decisions`, source `person` | `pm_task_personal.waiting_on` |
| Can go outside the org | No | Yes, by a typed name |

AP-13 (AP-Q6) lets a hand-off to a member also send an ask "Tell me when it is done". The other person then sees it in "For you".

---

## 4. Who sees what — the owner's three questions

### 4.1 "Should we show everybody all the agents waiting?"

**Recommended: no.** A personal list shows only the waits addressed to you. A list of every wait in the company turns into noise, and nobody owns its rows.

A wait stays visible where it lives. Each person who can open the task sees its chip: "Needs you" for the addressee, and "Waiting for Priya" for everyone else. That is today's EA3-50 rule, and it stays.

### 4.2 "Only the persons whose task that is?"

**Recommended: the addressee, and only the addressee.** The addressee of an agent question is the run's member, the person the agent works for. The assignee is often a different person.

Today the Projects filter "Waiting on me" also matches the assignees (§2.2 item 3). The "For you" list does not, because its count must mean "only you can unblock these". The filter keeps its rule, because it answers a different question: which of my tasks are stuck. The owner accepted this (AP-Q2). §4.5 adds what happens when the run's member cannot act, or does not answer.

### 4.3 "Should the admin see all, and filter by person?"

**Recommended: yes, as a Team lens of the same page, with three limits.**

1. **It is a filter** (`/waiting?scope=team`), never a new app or route (D87, `navigation_shell.md:789-808`).
2. **It shows only what the reader can open.** It reads `reader_scope`. A task in a personal space never shows (D-OP-15).
3. **No count for each person, and no ranking.** The lens lists waits, oldest first. A filter shows one person's waits. It never draws "Priya: 9 waiting" or "slowest to answer" (ALN-Q5).

**Who gets the lens.** Members with `data:org:read`, and project leads for their own projects (`pm_projects.lead`, with the ancestor walk of `authority.py`). The owner accepted this (AP-Q3).

**What the lens can do.** It reads, and it nudges. It never answers for another person. The answer of a decision is that person's word (`pm_decisions_answered_by_decider`), and the same rule binds every kind on the lens.

### 4.4 The rules

| # | Rule | Fence |
|---|---|---|
| V1 | The count of "For you" holds a wait only when the caller is an addressee. The group "Near you" lists the circle's waits, with no count | AP-1 R8 test, two members, one org. AP-15 adds the circle cases |
| V2 | No list shows a wait on a task the reader cannot open | AP-1 R8 test, `deliverable` of `notifications.py` |
| V3 | No list shows a wait of another org | AP-1 R8 test, two orgs |
| V4 | An ask goes only to a member who can open the task. Else it is refused, with the next step | AP-8 R8 test, extends `test_a_decider_who_cannot_open_the_task_gets_no_row_and_no_bell` |
| V5 | Only the addressee answers. The lens never answers | `pm_decisions_answered_by_decider`, and an AP-12 test |
| V6 | No count, group or rank by person, in the seam or the lens | `test_decisions.py:181-203`, extended to `routes/shell/waiting.py` |
| V7 | A task in a personal space never shows on the Team lens | AP-12 R8 test |
| V8 | The text of an ask shows fenced as data, never as markup or an instruction | AP-4 test, the WAIT-2 rule |
| V9 | A wait on a task always has a person who can open the task in its addressees. The ladder of §4.5 ends at the `data:org:read` holders | AP-15 R8 test: the member left the org, and the task has no assignee, no watcher and no lead |
| V10 | The first answer closes an open wait for every addressee | AP-15 R8 test, two addressees |
| V11 | An agent can name an addressee only from the circle, or a member with the role owner, admin or manager. The person must be an active member of the org who can open the task. Else the tool refuses, and writes no row and no bell (D239) | `test_agent_ask_for_r8.py` |

### 4.5 A wait that no person owns

The owner asked this later on 2026-11-06 (§0). An external agent works on a task with no assignee. Its question must still reach the right people.

**The facts, read on `97da742ae`.**

1. An external agent always runs as one member, `pm_agent_runs.member_email`. A claim makes that member an assignee (`claim_task`). But `ask_on_task` and `start_agent_run` open a run with no claim. So a task can have a waiting run and no person assignee.
2. The bell of a question reaches more people than the list does. `notify` sends `agent_question` to the run's member and to `task_audience()` (`agent_runs.py:1256-1263`). The audience is the task watchers, the assignees and the watchers of the project chain (`notifications.py:348-399`). Migration 165 makes each task's author a watcher. With `AGENT_QUESTIONS_ORGS` on, SW-126 narrows the bell to the people that the list shows.
3. No list shows the circle's waits. A bell that a person missed is lost.
4. The member can stop being able to act. When they leave the org or lose the project's grant, `notify` drops them (`resolve_visibility_for`). Then nobody may hear. When they are away, `away_today` (`routes/people/absences.py:323`) knows it, and nothing reads it for a wait.
5. An author can be an agent or a workflow: `created_by` is `agent:<name>` or `system:workflow:<id>` (`analytics.py:1141`). Then the task can have no watcher who is a person.
6. Any person who opens the task can answer a free question. Only an agent is held to its own run (`agent_runs.py:1117`). A typed archive request takes an answer from the run's member only (`agent_runs.py:960-982`). An assignee or an org admin can release a run (`agent_runs.py:2163-2170`).

**The ladder: who is the addressee.** The read seam resolves it each time it reads, from these facts. It stores no new column. The first step that names a person wins. Each step keeps only the people who can open the task (V2), and drops each `agent:<name>`.

| Step | The addressee | It applies when |
|---|---|---|
| 0 | The member that the agent names in `ask_on_task` (AP-16) | The agent names a person of the circle, or an owner, admin or manager (D239) |
| 1 | The run's member | They can open the task, and `away_today` does not hold them |
| 2 | The person assignees of the task | Step 1 fails |
| 3 | The watchers of the task and of its project chain (`task_audience()`) | Steps 1 and 2 name nobody |
| 4 | The lead of the project, with the ancestor walk of `authority.py` | Steps 1 to 3 name nobody |
| 5 | The members with `data:org:read` | Steps 1 to 4 name nobody. So no wait lists for nobody (V9) |

**The circle** is the people of steps 1 to 4, minus the addressees. It is the audience that gets the bell today (fact 2), plus the project lead.

**Two states.**

- **Owned.** Step 0 or step 1 names one addressee. That person gets the row in "For you", the count and the bell. The circle sees the row in the group "Near you", with no count and no new bell.
- **Open.** Steps 2 to 5 name the addressees. Each one gets the row in "For you", with the count and the bell. The row reads "Open · any one of you". The first answer closes it for all of them (V10). Each row then reads "Answered by Priya" and leaves.

**An owned wait opens after 24 hours.** An owned wait with no answer after 24 hours also opens to its circle. The circle gets one bell: "Claude Code has waited 1 day on Firmware OTA". The first addressee keeps the row. The 24 hours is the working default of AP-Q9.

**What the circle can do on a row.**

| Kind | A person of the circle can |
|---|---|
| A free question, or one with options | Answer it. The answer is that person's word, and the timeline names them (fact 6) |
| A typed archive request | Nudge the member only. The row reads "Only Vijay can answer this". When the member can no longer open the task, an assignee or an admin sees "Stop the run" (the release rule of fact 6) |
| Any kind | Open the task, and nudge the addressee once in 24 hours (the AP-8 rate limit) |

**The other kinds.** The ladder binds `agent_question` and `archive_request`. A `decision` and a `person_ask` name their person, and §6.5 holds the case where that person leaves. A `chat_ask` and an `app_request` have no task, so they have no circle. A `held_write` goes to the admins until AP-7.

**The Team lens** gets the filter "Open". It lists the open waits, oldest first, with no count for each person (V6).

**The story.** Claude Code works on "Firmware OTA" for Vijay. The task has no assignee. Raj wrote the task, so Raj is a watcher. Priya leads the project.

| # | What happens | Vijay | Raj | Priya |
|---|---|---|---|---|
| 1 | The agent asks "Use the A/B partition?" | "For you", counted, bell | "Near you", bell (today's bell) | "Near you" |
| 2 | 24 hours pass with no answer | Still "For you" | "For you", counted, one bell "waited 1 day" | The same as Raj |
| 3 | Raj answers "Yes, A/B" | The row reads "Answered by Raj", and the agent goes on | The row leaves | The row leaves |

If Vijay had left the org at step 1, step 1 of the ladder fails. The task has no assignee, so step 3 names Raj, and the wait is open at once.

---

## 5. The surfaces

### 5.1 The sidebar row

A new row **"Waiting"** in Personal Center, right under My Day. Its count is the number of open waits in "For you". The count never shows 0, and it shows "99+" past 99, as the needs pill does.

**Where the row goes.** The row is a `NavPane` in `nav.ts`, with team `personal`. It is the first item of the Personal Center group, so it sits under My Day. It is not a row of the top block beside `MyDayRow`. Team `across` puts a pane in "Across teams" (`shellNav.ts` `byTeam`), so the pane does not use `across`.

**The count, until AP-1b lands.** The lead decided option (a). The count holds the AP-1a kinds only, and it equals `GET /shell/waiting/count`. The client never adds the agent-run total to the seam count (§7.3, one count path). AP-2c, the live flip, waits for AP-1e or an owner word.

**Dark.** The pane stays `preview` until AP-2c. `proactive_loop.md` §2.2 and its parts table record `WAITING_ORGS` as `*` in production. So only the `preview` pane keeps the page out of the sidebar. No second nav filter hides the row on a 404 (`launch_surface.md` §8.4). On a 404 the row shows no count. The pane has no gate, as `/integrations` has none.

```text
┌──────────────────────────┐
│  ◉ Metorite              │
│                          │
│  ☀ My Day            12  │   ← the feed total, minus the waits (AP-3)
│  PERSONAL                │
│  ⏳ Waiting           4  │   ← NEW. Open waits "For you". Amber pill
│  🗓 Calendar          2  │
│  ✉ My Email              │
│  …                       │
│  APPS                    │
│  ▦ Projects              │
│  …                       │
└──────────────────────────┘
```

**One count for one thing.** Today the My Day row counts the AI runs that wait. With the Waiting row on, the waits leave the My Day count. So no wait is counted twice (AP-3).

### 5.2 The page `/waiting`

```text
┌─────────────────────────────────────────────────────────────────────────────┐
│ Waiting                                                                     │
│ [ For you  4 ]  [ On others  3 ]  [ Team ]          Kind ▾   Project ▾      │
├─────────────────────────────────────────────────────────────────────────────┤
│ ▍ Claude Code asks · CIV-3 local CI lane · Developer Workflow       2 d     │
│ ▍ "Run the home lane first, or the PC lane?"                                │
│ ▍ ( Home lane ★ )  ( PC lane )  ( Answer in words… )        Open task →     │
├─────────────────────────────────────────────────────────────────────────────┤
│ ▍ Priya waits on you · Enclosure v2 · Hardware              by Fri · 5 h    │
│ ▍ "Can you confirm supplier X for the gasket?"                              │
│ ▍ [ Reply… ]  ( Not me )                                    Open task →     │
├─────────────────────────────────────────────────────────────────────────────┤
│ ▍ Workflow "Invoice reminders" holds a write · Admin               1 d     │
│ ▍ Send 14 reminder emails                                                   │
│ ▍ ( Review )                                                                │
├─────────────────────────────────────────────────────────────────────────────┤
│ ▍ Mira · An agent asked you a question in a chat                   3 h     │
│ ▍ ( Open chat )                                                             │
├─────────────────────────────────────────────────────────────────────────────┤
│ ▍ Open · any one of you · Claude Code asks · Firmware OTA          1 d     │
│ ▍ "Use the A/B partition?"            Nobody owns this task                 │
│ ▍ ( Yes, A/B ★ )  ( Single slot )  ( Answer in words… )     Open task →     │
├─────────────────────────────────────────────────────────────────────────────┤
│ NEAR YOU · not counted                                                      │
│   Claude Code asks Vijay · Gasket drawing · Hardware               3 h     │
│   "Rev C or rev D?"            You watch this task    ( Answer )  ( Nudge ) │
└─────────────────────────────────────────────────────────────────────────────┘
```

- **The order.** Overdue asks first, then oldest first. A wait that waits longest costs most.
- **The row.** Who waits, on what, in which project, how long, and the ask. The acts sit on the row.
- **The acts follow the kind.** A question with options shows its options. A person ask shows Reply and Not me. A held write shows only Review, because it needs its exact payload (D124.2). A chat card opens its chat.
- **A `chat_ask` row shows no question text.** A model wrote the text, so the row has the fixed title "An agent asked you a question in a chat" and names the agent. This is the rule of the My Day chat card (`feed._chat`). The chat shows the question when the member opens it.
- **An answered row** fades and leaves after 5 seconds, with Undo while a person ask is not yet read.
- **An open wait** (§4.5) reads "Open · any one of you", and says why, such as "Nobody owns this task". It counts like an owned wait.
- **Near you** lists, under the counted rows, the waits of the tasks where you are in the circle (§4.5). Each row says why it is there: "You watch this task", "You lead this project" or "You are an assignee". It draws no count. It folds by default when it holds more than 5 rows.
- **The empty state:** "Nothing waits on you." Under it, one line names the oldest wait in "On others", when one exists.
- **A source that fails** shows "Could not load agent questions. Try again." It never shows an empty list in its place (the `Found` and `Signal` rule of `needs.py`).

**On others:**

```text
├─────────────────────────────────────────────────────────────────────────────┤
│ You wait on Raj · Gasket drawing · Hardware              by Wed · overdue  │
│ "Send the rev C drawing"                       ( Nudge )  ( Withdraw )  ⋯   │
├─────────────────────────────────────────────────────────────────────────────┤
│ You wait on Contoso (outside) · Site visit · Sales             since 6 d   │
│ Handed off. Private to you                     ( Got it )  ⋯               │
└─────────────────────────────────────────────────────────────────────────────┘
```

- Person asks that you sent, and your private hand-offs.
- **Nudge** sends one bell row. It is off for 24 hours after a nudge, and the button says "Nudged 3 h ago".
- **Withdraw** ends the ask. The other person's row leaves with "Priya withdrew this".
- **Got it** ends a private hand-off wait.
- The menu holds "Change the person" and "Change the date".

**The Team lens** (AP-12):

```text
│ Waiting · Team                       Person: [ Anyone ▾ ]  Kind ▾  Project ▾ │
├─────────────────────────────────────────────────────────────────────────────┤
│ Waiting for Priya · Claude Code asks · Firmware OTA             4 d  Nudge  │
│ Waiting for Raj · Vijay waits · Gasket drawing        by Wed · overdue Nudge│
│ Waiting for Priya · Mira asks · Q4 plan chat                    1 d  Nudge  │
```

It shows no answer control. "Person" filters by one addressee. The lens draws no total for each person.

### 5.3 The task card and the board

```text
Task card (side panel)                     Board card
┌──────────────────────────────────┐       ┌────────────────────────────┐
│ Enclosure v2          In progress│       │ Enclosure v2               │
│ ⏳ Waiting for Priya · by Fri  ⋯ │       │ ⏳ Priya · 5 h      ◷ Fri  │
│ Assignee  Vijay                  │       └────────────────────────────┘
│ Due       Mon 10 Nov             │
│ …                                │
│ [ ⏳ Wait on someone ]           │   ← in the facts row, and in the ⋯ menu
└──────────────────────────────────┘
```

- The chip reads "Needs you" for the addressee, and "Waiting for Priya" for every other reader. Two asks read "Waiting for 2". An open wait (§4.5) reads "Needs one of you" for its addressees, and "Waiting · open" for the other readers. It uses the amber accent of `AGENT_STATES.awaiting` (`statusAccent.ts:498`), with no new colour.
- The chip opens the ask: its text (only to the two parties), its age, and the acts of the reader.
- Shortcut: `W` on a selected task opens "Wait on someone".
- **Focus (AP-9c).** The key `W`, the menu entry and the button each put the focus in "Who". Cancel and Send give the focus back to the control that opened the form. When that control is gone, out of view, or under the panel, the "Wait on someone" button gets it. The focus never falls to the page body. A second `W` while the form is open puts the focus in "Who" again and keeps the first opener. In this form only, Escape with the list of "Who" open closes that list and stops. Every other host of the person picker keeps its own Escape rule. The key stays a command of the shell (D89), so the slice adds no key listener.
- **One request, one form (AP-9c).** The page drops a request of `W` or the menu after the card takes it. So a switch between the side card and the full card does not open a closed form again.
- **The date (AP-9c).** The person asked reads "By <day>" under the question when the asker set a date. The asker reads the same words, through the same formatter.

### 5.4 My Day

"Needs you" keeps the top 5 waits of "For you", oldest first (D171.1). "See all 9" opens `/waiting`. The private `waiting_quiet` card stays, and its Nudge uses the AP-8 rate limit.

### 5.5 Projects

- The filter "Waiting on me" adds person asks addressed to the caller (AP-9).
- The panel "Waiting on people" adds a section "Asks with no answer" for the scope (AP-9). It lists, oldest first, with no count for each person.
- **AP-Q11 (§5.8).** One control, "Needs you", takes the place of the filter "Waiting on me", the agent strip chip "Waiting on you" and the view "Needs attention" (AP-18).

### 5.6 The chat

Every act on the page works in the chat (chat-first parity). AP-10a holds the tools to ask and to withdraw. AP-10b holds the read of the page. `answer_decision` answers a decision and a person ask.

```text
You:   what's waiting on me?
Mira:  4 things wait on you. The oldest is from Claude Code on CIV-3, 2 days ago:
       "Run the home lane first, or the PC lane?"   [Home lane] [PC lane]
You:   home lane. And ask Priya to confirm supplier X on the enclosure task by Friday
Mira:  ┌ Ask Priya · Enclosure v2 ─────────────────┐
       │ "Confirm supplier X for the gasket"       │
       │ By Fri 7 Nov                              │
       │              [ Send ]  [ Change ]         │
       └───────────────────────────────────────────┘
```

The ask shows a card, because it reaches another person (D124). It never sends from an unattended run.

### 5.7 The phone (390 px)

The row stacks: who and age on line 1, the ask on line 2, the acts as full-width buttons on line 3. The tabs become a segmented control. The Team lens filter becomes a sheet.

### 5.8 One "Needs you": Needs attention folds into "For you" (AP-Q11)

The owner, 2026-11-08, in chat:

```text
"does it not make sense to combine 'attention needed' and 'waiting on you' into the same field?
So, just so that, again, any task that needs attention, even agents that need your attention,
basically need your attention."
```

Then, on the recommendation below: "go ahead with your recomendation". This is AP-Q11 (§13).

**The problem.** One idea had four names. "Waiting on you" is the agent strip chip, and "Waiting on me" is the Projects filter. "Needs attention" is a Projects view (SW-11a), and "Needs you" is the My Day card. Each lists work that cannot move until a person acts.

**The answer.**

1. **One set, three groups.** "For you" holds every row that needs the caller. The page, My Day "Needs you", the sidebar count and the Projects control read it from the one seam (§7.3). No third list.

   | Group | Kinds | Counted | Why it is there |
   |---|---|---|---|
   | **Now** | The first seven kinds of §3.2 | Yes, when the caller is an addressee (V1) | A person or an agent is stopped on you now |
   | **Clean-up** | `stalled`, `dangling` | Yes, for the run's member | Your agent went quiet, or stays open on a closed task |
   | **Blocked** | `blocked` | **No** | Your task waits on parked work. Others may need to move it |

2. **The order.** Now, then Clean-up, then Blocked. Inside a group: overdue first, then oldest first (§5.2).
3. **One act on each row.** Answer (the act of its kind), Resume, Close the run, or Open the blocker. Each row says why it is there.
4. **A blocked row never counts.** The count means "only you can unblock these" (AP-Q2). A task blocked by parked work often waits on another person's call. So it lists at the bottom, with no count.
5. **Yours by default.** In a project, a switch reads "Mine | Everyone". "Everyone" shows the rows of each task in the project that the reader can open. A reader of a task already sees each of these facts on the task. They are the agent pill, the "Waiting for Priya" chip and the Needs attention rows of today. "Everyone" shows no count for each person and no filter by person (V6). The filter by person stays the Team lens (AP-12, AP-Q3).

**The surfaces.**

- **Projects (AP-18).** One control, "Needs you", with the count. It takes the place of the filter "Waiting on me" and the agent strip chip "Waiting on you". It also takes the place of the view "Needs attention", its My tasks lens tab and its header badge. On a board or a list, it narrows the cards to the tasks of the rows. In its own view, it lists the rows in their groups.
- **The page `/waiting` (AP-2).** "For you" draws the three groups. "Near you" (§4.5) stays under them, with no count.
- **My Day (AP-3).** "Needs you" keeps the top 5 rows of the Now and Clean-up groups. AP-3 reads the seam, so it needs no change of its own.
- **The sidebar count (AP-2).** The count of "For you", as AP-17 counts it.
- **The chat (AP-10).** The view `waiting` of `home_read` lists the three new kinds, when the seam serves them. Resume and Close the run already work in the chat, through the class A read `needs_attention` and the routes of `external_agent_access.md` §12.7.

**Until AP-17 is built.** AP-2a draws the rows of the group "Now" only: the kinds of AP-1a and AP-1c, and the member's own agent questions. It draws no group heading, because the seam sends no `group` field. Its sidebar count is the count of the server, with no rule of its own. The page reads "For you" from the seam, so AP-17 adds the groups with no second list.

**What stays.**

- `GET /projects/needs-attention` stays, with no change. The AP-17 providers read it with `mine=true`. Its rules stay in `filters.py`, one text each.
- With `WAITING_ORGS` off, Projects keeps "Waiting on me" and "Needs attention" as today. A later slice removes them once the flag holds for every org (R6: never in place).
- "Needs attention" sends no bell (§12.7, "no needs_attention storm"). The new kinds send no bell either. They change a list and a count.

---

## 6. The workflow: a person waits on a person

### 6.1 The story

Vijay works on "Enclosure v2". He needs Priya to confirm a supplier before he orders parts. He keeps the task.

| Step | Vijay (the waiter) | Priya (the addressee) | Everyone who opens the task |
|---|---|---|---|
| 1. Ask | Task card → "Wait on someone" → Priya → "Confirm supplier X for the gasket" → by Fri → Send | — | — |
| 2. Told | The chip reads "Waiting for Priya · by Fri". "On others" gains a row | The bell: "Vijay waits on you: Confirm supplier X". The Waiting row count +1. My Day "Needs you" | The chip "Waiting for Priya". The question stays with Vijay and Priya until she answers (AP-Q5) |
| 3. Quiet | After 2 days with no answer, or on the date, My Day "Needs you" shows "No answer from Priya" with Nudge | The row turns "overdue" on the date | — |
| 4. Nudge | Nudge, once in 24 h | One bell row: "Vijay nudged you about Enclosure v2" | — |
| 5. Answer | The bell: "Priya answered: Yes, supplier X." The task returns to his Next actions | Reply: "Yes, supplier X." The row leaves her list | The question and the answer post as one comment. The chip leaves |

### 6.2 The form "Wait on someone"

```text
┌ Wait on someone ─────────────────────────────────────────┐
│ Who      [ Priya Nair                       ▾ ]          │
│          ⓘ Priya is out until Mon 10 Nov                 │
│ Need     [ Confirm supplier X for the gasket       ]     │
│          140 characters. Only Priya reads it             │
│ Choices  + Add choices (optional, 2 or 3)                │
│ By when  ( None ) ( Today ) ( Tomorrow ) ( Fri ) ( 📅 )  │
│                                  [ Cancel ]  [ Send ]    │
└──────────────────────────────────────────────────────────┘
```

- **Who** lists only members who can open the task. A member who cannot open it shows greyed, with "Priya cannot open this task. Share the project with her first."
- **Absence.** When `people_absences` holds the person on that day, one line says so. The ask still sends.
- **Need** holds at most 140 characters, the `pm_decisions` limit. The comment carries the full text when the ask came from the comment box (§6.5).
- **Choices** are optional. With choices, Priya taps one. With none, she replies in words.
- **By when** sets `due_at`. With no date, the ask expires after 14 days (§7.1).

### 6.3 The answers of the addressee

| Act | What it writes | What the waiter sees |
|---|---|---|
| **Reply** (words, at most 500 characters) | `answer_key = 'reply'`, the text in `answer_reason`, one comment on the task. The box reads "Your reply", and Send stays off until it holds words (AP-9c). The reply and the reason of Not me are two texts, so a switch of the pick never sends the reply as a reason | "Priya answered: …" |
| **A choice** | `answer_key` = the choice, and an optional reason | "Priya chose: Supplier X" |
| **Not me** | `answer_key = 'not_me'`, an optional "Try Raj" | "Priya says not her: Try Raj", with one tap "Ask Raj" |

### 6.4 The states

```text
                ┌────────── Withdraw (waiter) ──────────► withdrawn
                │
  Send ──► open ┼────────── Reply / choice / Not me ────► answered
                │
                ├────────── the task is done or archived ► closed
                │
                └────────── the expiry passes ───────────► expired
   (overdue is not a state: it is open, and past due_at)
```

### 6.5 The edge cases

| Case | What happens |
|---|---|
| Priya cannot open the task | The form refuses her, and names the next step: share the project (V4) |
| The task is in Vijay's personal space | Nobody else can open it. The form says "Move it to a project to ask someone". It offers the move |
| A second ask to the same person on the same task | Refused: "You already wait on Priya here. Nudge her?" One open ask for each task, waiter and addressee |
| Asks to two people | Allowed. The chip reads "Waiting for 2" |
| The task closes with an open ask | The ask closes with the reason `task_closed`. Priya's row leaves with "The task is done" |
| Priya loses access, or leaves the org | Her answer is refused. Vijay's row reads "Priya can no longer open this task", with "Ask someone else" |
| Vijay asks himself | Refused |
| An agent connection calls the ask route | Refused. An ask is a person's act (§7.2) |
| An unattended run tries to ask | Refused by `no_person_present`, before any read |
| The ask expires | Vijay's row reads "No answer in 14 days", with "Ask again". Priya's row leaves |
| Nudge twice in 24 hours | The button is off, and the route answers 429 |

### 6.6 The comment box: the fastest way in

Most asks start as a comment today: "@Priya can you confirm supplier X?" AP-11 adds one control. When a comment names exactly one member, the box shows **"Wait for Priya's reply"**. With it on, Send writes the comment and a person ask in one step. The question is the first 140 characters of the comment. A reply in the thread from Priya answers the ask.

### 6.7 The chat

`ask_person` and `withdraw_ask` are built (AP-10a). The ask shows a card before it sends. The card shows the addressee, the question, each choice, the due date and the task. It says that only the addressee reads the question now, and that other readers of the task see the wait. When the addressee answers, the question and the answer go on the task as a comment. This is AP-Q5 as the owner answered it on 2026-11-29 (§13). A reply to a nudge, such as "tell her yes", answers the ask at its source (AP-6).

`home_read` with the view `waiting` reads "For you" (AP-10b, `my_waits`). It sends one `GET /shell/waiting` as the member of the run. Each row of the kind `decision` or `person_ask` names its decision id. A kind that failed or was cut is named in the answer. The view writes nothing, and it is dark behind `WAITING_CHAT_ORGS`. No tool `answer_wait` exists.

**The limit.** A `chat_ask` row has a fixed title and names no record. So the assistant can match an open item to a record only for the kinds `decision` and `person_ask`.

**The second limit.** The seam holds no agent question of a task until AP-1b. So the answer never says that nothing waits. It names the kinds that it read, and it sends the assistant to `waiting_agent_requests` for the other part. AP-1b removes this text. The tool text names the view also while its flag is off, as it does for `setup`.

The addressee answers in the chat with `answer_decision`. For the key `reply`, the argument `reply` holds the words. The card shows them before they go (AP-9d).

---

## 7. Data and seams

### 7.1 `pm_decisions` takes the source `person` (AP-8)

One migration, the next free number at build time (R1). Expand only (R6).

1. **Widen** `pm_decisions_source` to `('align', 'auto', 'person')`.
2. **Add** `due_at TIMESTAMPTZ NULL`, `closed_at TIMESTAMPTZ NULL` and `closed_reason TEXT NULL`, with a CHECK on `closed_reason IN ('withdrawn', 'task_closed')`. The pair is whole or absent.
3. **Change the guard trigger.** It lets `closed_at` and `closed_reason` be set once, while `answered_at IS NULL`. It refuses an answer when `closed_at IS NOT NULL`. `due_at` joins the fields that cannot change. One UPDATE does not both answer and close.
4. **The options of a person ask.** With no choices, the service writes `[{reply}, {not_me}]`. With 2 or 3 choices, it adds `not_me`. That stays inside the CHECK of 2 to 4 options.
5. **The expiry.** `due_at + 7 days`, or 14 days with no date. `MAX_LIFE` stays 30 days.
6. **No index that names a person** (V6). The open list for one person is a filter on a small table. If the table grows, AP-8b asks the owner for an index on `(organization_id, subject_id)` only.

**The read rule changes for `person` only.** The asker reads their own open asks: the id, the addressee, the due date and the age. Another reader of the task reads only the addressee, the expiry and the source of an open ask (`list_decisions`). The question stays with the two parties until an answer. The answer then puts the question and the answer on the task as a comment. This is AP-Q5 as the owner answered it on 2026-11-29 (§13). A decision of source `align` or `auto` keeps today's rule.

### 7.2 The ask route and its guards (AP-8)

`POST /projects/tasks/{task_id}/asks` with `{addressee, question, choices?, due_at?}`. It refuses:

1. A caller that is not a person: an agent connection, or `no_person_present`.
2. An addressee who cannot open the task (`deliverable`).
3. The caller as the addressee.
4. A second open ask for the same task, caller and addressee.
5. More than 30 asks from one caller in one day. The guard reads the row at offset 29 with `OFFSET 29 LIMIT 1`. It writes no `count(`, and it stores or shows no number (ALN-Q5, V6). A withdrawn ask still weighs.

Guard 1 refuses before any read. Guard 4 locks the task row with `SELECT ... FOR UPDATE`, so two concurrent asks end as one ask and one refusal. No partial unique index holds it, because that index names a person (V6).

**The flags.** Each route of the person ask needs `WAITING_ORGS` AND `DECISIONS_ORGS`. With either flag off for the org, each route answers 404. No new flag exists.

The author comes from the session, never from the body. The bell row goes through `notify`, the one bell writer, with the kind `decision`. Its text names the person: "Vijay waits on you".

Three more routes: `POST /asks/{id}/withdraw` (the asker), `POST /asks/{id}/nudge` (the asker or the Team lens, once in 24 hours), and the answer, which stays `answer_decision`. AP-8a builds the withdraw. AP-8b builds the nudge. The manifest lists the withdraw as class C with the planned tool `withdraw_ask`, which AP-10 builds. It is not class X (D-OP-9).

**The read (AP-9a).** `GET /projects/decisions?task_id=` stays the one read. It gains no new route. A reader who cannot open the task gets 404. The body holds `decisions` (unchanged: the caller as decider), and `waiting_on` and `asks`:

- `waiting_on[]`: `{decider, expires_at, source}` for each open ask of another decider. It never holds the question, the options or the answer (ALN-2b). With `WAITING_ORGS` off for the org, `source` is absent.
- `asks[]`: `{id, decider, due_at, created_at}` for each open person ask that the caller made. The asker needs the id to withdraw. The key `asks` is present only when both flags hold the org, and the client draws the form from that key.

The client chip reads `decisions` and `waiting_on`. It shows "Needs you" for an open row of `decisions`. It shows "Waiting for Priya" or "Waiting for 2" from `waiting_on`. It shows no chip for none, and no count for a person (V6).

**Why this route is safe now.** `decisions.py:16-19` refused an HTTP ask because a member's agent could put cards on bells. Guard 1 refuses every agent connection. A member can already @mention any reader of a task, and the mention reaches the bell. The ask adds one tracked state to that same act.

### 7.3 The read seam (AP-1)

`GET /shell/waiting?direction=for_you|on_others[&scope=team&member=<email>]` and `GET /shell/waiting/count`.

- One provider for each kind, in `routes/shell/waiting.py`. Each provider uses `Provider`, `Found`, `SourceAbsent` and `run_providers` of `routes/shell/needs.py`. ⚠️ **The waiting providers do NOT register in `needs.REGISTRY`.** A provider there changes the bell and My Day. AP-3 decides how My Day reads this seam.
- Each provider calls the owning app's own read. It writes no SQL and opens no session.
- A provider that fails returns `failed`, not empty. A refusal that is not a failure, such as a flag that is off, returns `absent`.
- `WAITING_ORGS` (empty by default) gates both routes. With the org off, each route answers 404. A signed agent connection also gets 404, because the list is a person's list. `waiting.waiting_allowed` is the one reader of the flag.
- `for_you`: the agent runs that wait on the caller. That is the person of step 0 or else the run's member (AP-1b D1 to D3, then AP-15). It also holds `pm_decisions` where `decider = :me`, `chat_pending_ask` where `actor_email = :me`, app requests of the member, and held writes for admins (until AP-7).

**The wire shape (AP-1a).** `GET /shell/waiting` answers `{direction, items, sources, totals, capped}`. `sources` maps each kind to `ok`, `absent` or `failed`. `GET /shell/waiting/count` answers `{count, capped, sources}`. Each row in `items` has these fields:

| Field | Value |
|---|---|
| `id` | `<kind>:<id of the source row>` |
| `kind` | `held_write`, `chat_ask`, `app_request`, `decision` or `person_ask` (AP-1c). A person ask is `person_ask` and never `decision` |
| `title` | Plain text, at most 200 characters. The client draws it as text, never as markup |
| `waiter` | Plain text: who waits, such as "the email assistant agent" or "Studio" |
| `href` | The in-app link that opens the subject |
| `since` | An ISO time with a zone, or null |
| `acts` | A list of links. Each act is `{id, label, class, way: "open", href}`, the shape of `needs.link`. AP-1a has no tap act and no act that writes |

The rows come oldest first. Each source gives 15 rows at most.
- AP-15 widens the agent run provider. It reads the waiting runs on the tasks that the caller can open, then applies the ladder of §4.5 to each one. Each row carries `role`: `addressee`, `open` or `circle`. The count reads `addressee` and `open` only. Few runs wait at one time, so the ladder runs in the service, with no index that names a person (V6).
- `on_others`: `pm_decisions` of source `person` where `asked_by = :me`, and the caller's overlay rows with `waiting_on`.
- `scope=team`: every open wait of the first five kinds, on a task inside `reader_scope`. `member` filters by the addressee. With no `data:org:read` and no lead role, the route answers 403.
- My Day "Needs you" and the sidebar count read the same providers. No second list exists.
- **AP-17 (AP-Q11, §5.8).** Three providers more in `for_you`: `stalled`, `dangling` and `blocked`. Each calls the read of `routes/projects/needs_attention.py` with `mine=true`, so the rules stay one text each in `filters.py`. Each row of the seam gets `group` (`now`, `cleanup` or `blocked`) and `counted`. `GET /shell/waiting/count` counts the `now` and `cleanup` rows where the caller is an addressee. A `blocked` row never counts.

### 7.4 What stays

- The agent run stores do not change. AP-16 adds one optional field, `for`, to `ask_on_task` (AP-Q10, D239). It goes in `content.for` of the question, so it needs no migration. AP-14 waits on AP-Q7, which the owner answered "not now".
- The bell of a question keeps today's audience. AP-15 adds one bell to the circle when an owned wait opens after 24 hours.
- `pending_actions` and `/approvals` stay the admin queue of held writes (D171.3).
- The private overlay `waiting_on` stays for a hand-off and for a person outside the org.

---

## 8. Slices

Each slice ships dark behind `WAITING_ORGS`, empty by default, unless the row says other. Each UI slice follows the D145 loop and the UI gate. ⚠️ `proactive_loop.md` records `WAITING_ORGS` as `*` in production. So a new kind of the seam is live by URL when it merges.

| Slice | Task | What | Done when | Tier |
|---|---|---|---|---|
| **AP-0** | 1855 | This spec | It is on `main`, in `INDEX.md` and in `work_plan.md` §2.1 | LOW |
| **AP-1a** | 1616 | The read seam of §7.3, with its count, for four kinds: `held_write` (admins only), `chat_ask`, `app_request` and `decision` | The 4 kinds come from one route, each with kind, title (as data), waiter, href, since and acts. Each act is a link. A failed source reads `failed`. R8 tests hold V1, V2, V3 and V6. **Merged, dark** (`bf0ece44b`, PR 1797) | HIGH (tenancy, identity) |
| **AP-1b** | 1616 | The kinds `agent_question` and `archive_request` in "For you". Server only: the page keeps dropping an unknown kind. The page move to these rows is AP-1e | D1: an open agent question on an `awaiting` run that names no person lists once, as `agent_question`, for the run's member only. The creator, an assignee, a watcher, and an owner, admin or manager who is not the member get no row and no count. This slice reads no `away_today` and builds no step 2 to 5 of §4.5, which are AP-15. D2: with `AGENT_QUESTIONS_ORGS` on for the org, a question whose newest open elicitation names a person in `content.for` lists for that person only (step 0 of §4.5, D239.3). The run's member then gets no row for it. Step 0 counts only when the named person is active and can open the task at the time of the read. Else the read falls back to the run's member, as §4.5 keeps only the people who can open the task (V2, V9). With the flag off, the read ignores `for`, and D1 applies. Until AP-1e, the page reads the runs by their member. So a named person can count a row that the page does not draw, and the run's member can see a row that their count leaves out. D3: a typed archive request lists as `archive_request` for the run's member only, also when the member created the task or is an assignee. D4 (V2): no row for a task that the addressee cannot open, and no row for a closed task (`listed_question_sql`). D5 (V3): two orgs with the same addresses, and no row crosses. D6: a run that leaves `awaiting` gives no row and no count. D7: `sources` holds each new kind. It reads `absent` when agent runs are off or the member lacks `feature:projects`. A read that raises reads `failed`, never empty. D8: `/shell/waiting/count` counts each run once. Below the cap of 15 rows for each source, it equals the rows. Above the cap, `totals` holds the true number and `capped` names the source. D9: a read function of the Projects app gives the addressee rule. `waiting.py` writes no SQL, and the providers stay out of `needs.REGISTRY`. The read applies `task_visibility_clause`, because `listed_question_sql` tests no visibility. The no-score fence of `test_decisions.py` passes. D10: the `id` is `agent_question:<run_id>` or `archive_request:<run_id>`. The `title` is the task title and never the question text, as for `chat_ask`. The `waiter` is the session label `agent_label`, else the client name that `client_label(client_via)` gives, else "An agent". `since` is the time of the newest open elicitation. The one act is the link "Answer" to the task. Fence: the class `TestTheAgentQuestion` of `tests/unit/test_waiting_seam_r8.py`, on R8 with two orgs and two members in one org, with one named mutation for each of D1 to D3, and one that removes the fall back of D2. No R8 test may skip. Rung 1. Demo: an agent asks the member on a task, and the Waiting count holds the question. ⚠️ Production records `WAITING_ORGS` as `*` (`proactive_loop.md`), so the routes change on the merge | HIGH (identity) |
| **AP-1c** | 1616 | The kind `person_ask`, the addressee half: an open person ask lists for its addressee in "For you". Before this slice, the `decision` kind listed a person ask too | D1: an open person ask whose decider is the caller lists once, as `person_ask`, never as `decision`. An `align` or `auto` decision stays `decision`. D2: the asker gets no `person_ask` row in "For you" and no count. Another member who can open the task gets no row and no question text. The addressee's count holds the ask once. D3: no row and no count for a task that the addressee cannot open, hidden or moved out of reach. D4: two orgs with the same addresses, and no row crosses. D5: an answered, withdrawn (`closed_at`) or expired ask gives no row and no count. D6: `WAITING_ORGS` off, both routes answer 404. `DECISIONS_ORGS` off, `sources.person_ask` and `sources.decision` read `absent`. A read that raises reads `failed`, never empty. D7: `sources` holds `person_ask`. D8: `test_decisions.py::test_the_table_keeps_no_score_for_any_person` passes. D9: a vitest keeps a `person_ask` row and drops an unknown kind. The fence is `TestThePersonAsk` in `test_waiting_seam_r8.py`, with mutations M6 to M9. Rung 1 of Proactive (`orchestration_playbook.md` §6d). The demo: a member asks Priya on a task, and Priya sees the question under "For you" on `/waiting`, with "Answer". **Merged 2026-12-01** (`7939b7de4f`, PR 3254), dark | HIGH (identity) |
| **AP-1d** | 4659 | The kind `person_ask`, the waiter half: the asker reads the asks that the asker sent (`direction=on_others`) | **NOT dispatchable until the spec answers:** the wire field of the addressee. `due_at` and the sort order. Expired asks. An addressee who loses access to the task. V2 for the asker. A task that closes before AP-8b. The acts. The counts. The read of the asker's asks. `direction=on_others` in the BFF. The owner of the `waiting_for` provider | HIGH (identity) |
| **AP-1e** | 4774 | The page `/waiting` reads the agent rows of the seam, and no longer its own read of the agent runs. After AP-1b. ⚠️ **NOT dispatchable** until the spec answers three points. (1) The seam row holds no question, no options and no question id (D10). The answer in place needs them. So name a read for each row, or a change of the wire, or no answer in place. (2) The seam draws 15 rows for each source, and the page's own read asks for 100. Say what the page shows above the cap. (3) The page shows the agent questions when the seam answers 404. Say what stays then | Written with the three answers | STANDARD (UI) |
| **AP-2a** | 1617 | The page `/waiting` ("For you" only) and the sidebar row, as a `preview` pane. `/approvals` does not change (AP-Q12) | `/waiting` lists the AP-1a kinds and the member's own awaiting agent runs, oldest first. A failed source reads failed. A 404 shows the off state. The row's count equals `/shell/waiting/count`. The pane is `preview`. Captures at 1440 and 390, light and dark, compact, a changed accent. **Merged, dark** (`779a453f99`, PR 1844). **Not met, held for AP-Q12:** "`/approvals` shows no agent question list and links to `/waiting`" | MEDIUM |
| **AP-2b** | 2000 | "On others" on the page | The list shows the person asks that the member sent, and the member's private hand-offs. Needs AP-1c, AP-8 and a `waiting_for` provider | MEDIUM |
| **AP-2c** | 2001 | The live flip: the pane goes `live` | `nav.test.ts` `LIVE_SET` holds the pane, and `launch_surface.md` §2 lists it. The `answer-wait` link job ships (§12). Waits for AP-1e, or for an owner word on the count (§5.1) | MEDIUM |
| **AP-3** | 1618 | My Day "Needs you" reads AP-1, top 5, "See all". The My Day row stops counting waits | No wait counts in two rows. A test reads both counts from one fixture | STANDARD |
| **AP-4** | 1623 | One `WaitCard` for every kind, with the acts of its kind | The card draws in My Day, on the page and in the chat. The text is fenced (V8) | MEDIUM |
| **AP-5** | 1624 | Reach for waits (= BUD-7). An agent question and a person ask that is due today or overdue are interrupts. Other person asks are brief | The class table of `reach/classes.py` holds `waiting_on_you`. The 3-a-day budget holds | HIGH |
| **AP-6** | 1625 | Answer in the chat: "approve the first two" answers at the source | Each answer goes through the source's own route. No new write path | STANDARD |
| **AP-7** | 1626 | Later: an approver on each held write | Unchanged | — |
| **AP-8a** | 1858 | The person ask: the migration of §7.1 (359), the ask route and the withdraw of §7.2, and the closed state on the answer and the reads | R8 tests (`test_person_asks_r8.py`): guards 1 to 5, one answer, two concurrent answers, withdraw, no answer after a withdraw, the trigger in SQL, each flag off, org isolation, V4 and V5. `test_decisions.py` still passes. **Merged, dark** (PR 1829) | HIGH (migration, identity) |
| **AP-8b** | 1994 | The bell of the asker on an answer, the nudge route (once in 24 h), and the close with the task (`task_closed`) | R8 tests: the nudge once in 24 h, the close with the task, the bell of the asker. **NO-GO until the spec answers B4 to B6 below** | HIGH (identity) |
| **AP-9a** | 4370 | "Wait on someone" on the task card (the form, the refusals of §6.5, "Withdraw", the key `W` and the menu entry), the chip "Needs you" or "Waiting for Priya", and the extended read of §7.2 | The chip reads right for the addressee ("Needs you"), for another reader ("Waiting for Priya") and for two asks ("Waiting for 2"). The wire never holds the question for a person who is not a party. Each refusal of §6.5 shows its text. A send writes one ask. A withdraw removes the chip. With either flag off, the form and the chip draw nothing. R8 tests of the read. UI gate. **Merged, dark** (PR 1940) | MEDIUM |
| **AP-9b** | 2225 | The board chip, the filter "Waiting on me" with person asks (`agent_focus_clause`), and the section "Asks with no answer" of the panel | Each needs a decision first: whether the count of the agent strip holds person asks, which field per row feeds the board chip, and the scope rule of the panel. The filter lists a person ask. UI gate. **NO-GO until the spec answers B7 to B9 below** | MEDIUM |
| **AP-9c** | 4658 | The four P1 faults of the AP-9a review, before the flag flip | (1) A reply to a person ask labels its box "Your reply", and Send stays off while the box is empty. A 422 of the answer shows the server's own text. (2) The chat card of `ask_person` draws each choice on its own line. Only a list of the `words` kind stacks. (3) The person asked reads "By <day>" from `due_at`, which the read already sends to the decider. (4) The form takes the focus in "Who", and Cancel and Send give it back to the opener (§5.3). Fences: `app/projects/lib/waitFaults.test.ts` and `components/cardFieldLines.test.ts`. UI gate. **Built, dark** | STANDARD |
| **AP-9d** | 4690 | The words of a reply in the chat: `answer_decision(decision_id, answer_key, reply?)` | For the key `reply` of a person ask, the tool sends the words of `reply` as `reason`. The card shows them as one fenced line, the same text that goes on the wire. A reply with no words, or with more than 500 characters, gets a refusal before any card, and the tool writes nothing. Words with another key get a refusal before any card. Another key sends no `reason`. A 422 of the route shows the text of the server, not a guess. The manifest maps `reason` to `answer_decision.reply`. Fence: `tests/unit/test_decisions_tool.py`. **BUILT 2026-12-01, dark** | HIGH (agent write tools) |
| **AP-10a** | 4371 | The chat tools `ask_person` and `withdraw_ask` | `ask_person(task_id, addressee, question, choices?, due_at?)` refuses a run with no person present before any read and before the card. An addressee with no "@" gives a refusal before any read, and the refusal names `people_for`. It raises one card that shows the addressee, the question, each choice, the due date and the task. The card says that only the addressee reads the question now, that other readers of the task see the wait, and that an answer goes on the task as a comment. A cancel writes nothing. A confirm posts one ask, and the body holds no author. Each refusal of §7.2 guards 2 to 5 gives one sentence and no number. `withdraw_ask(task_id, ask_id?)` reads the asks of the task. With no `ask_id` it takes the only open ask, or it lists them. It shows a card with the task and the addressee, which says that nothing goes on the task, and removes an open ask of the caller. Another member's ask or a closed ask gives a refusal and no change. With either flag off, both tools say that waits are off and write nothing. Both tools sit in the new pack `projects-waiting`, which follows `projects`, because the reminders pack was at its budget. A held chat does not hold them. The new-chat-tool fence set passes, and the Projects debt and its ceiling in `chat_parity.py` read 7, the P-0 baseline. The OA-8e work set measures `projects-waiting` with the turn `pm_ask` (task 4383). The member names a person and a task, and no word of the pack, so the model loads the pack. The fake work gateway serves the three routes that the two tools call. No measured turn withdraws an ask, so a test calls both tools against the fake. Fence: `tests/unit/test_one_assistant_measure_oa8e.py`. AGENT-SAFE. **Merged, dark** (PR 1940. PR 1944 is closed as replaced) | HIGH (agent write tools) |
| **AP-10b** | 2227 | `my_waits`, as the view `waiting` of `home_read`. `answer_wait` is dropped: `answer_decision` answers a decision and a person ask, and AP-6 owns the rest | Done when: (1) The view sends one `GET /shell/waiting` as the run's member. It gives id, kind, title, waiter, since and href, oldest first, framed as untrusted. (2) A failed source reads failed, never "nothing waits". A capped source says so. An absent source is not a failure. (3) A 404 gives one sentence: waits are not on. (4) A shared room or an unverified member sends no request. (5) A `person_ask` row names its decision id for `answer_decision`. (6) Two members and two orgs each read only their own rows (R8). (7) The new flag off: the view is refused, and the tool count does not move. (8) The two `/api/shell/waiting` rows move from DEBT to COVERED. (9) `GET /projects/decisions` as the addressee returns the ask with `reply` and `not_me` (R8), and `my_decisions` shows the ask id and both keys. The flag is `WAITING_CHAT_ORGS`. Fences: `test_home_tools.py`, `test_waiting_seam_r8.py`, `test_person_asks_r8.py` and `test_decisions_tool.py`. **BUILT 2026-12-29, dark** | STANDARD. AGENT-SAFE |
| **AP-11** | 1861 | "Wait for Priya's reply" in the comment box | One Send writes the comment and the ask. A reply from Priya in the thread answers it | STANDARD |
| **AP-12** | 1862 | The Team lens of §4.3 | R8 tests hold V7 and V6. The lens has no answer control. A reader without the right gets 403 | HIGH (visibility) |
| **AP-13** | 1863 | A hand-off to a member can also send an ask "Tell me when it is done" | The delegate form shows the choice and the line "Priya will see that you wait". The ask closes when the task closes | STANDARD |
| **AP-14** | 1864 | Forward an agent question to a person | The forward makes a person ask that quotes the question. The answer returns to the run as the member's answer | HIGH. Deferred: the owner answered AP-Q7 "not now" |
| **AP-15** | 1875 | A wait that no person owns: the ladder, the circle, the open wait, the opening after 24 hours, and the Team lens filter "Open" (§4.5) | R8 tests hold V9, V10 and V2 for the circle. A typed archive request stays the member's. The group "Near you" draws no count. UI gate for the open row and "Near you" | HIGH (visibility). Needs AP-1 |
| **AP-16** | 4346 (spec task 1876) | An agent names the person its question is for: the field `for` on `ask_on_task`. The person is in the circle, or holds the role owner, admin or manager (D239). The block below holds the detail | `test_agent_ask_for_r8.py` holds V11 and the answer rule. The MCP schema, `agent_edge/tools.py` and the route take the field. The answer still reaches the run's session. **Slice 1 merged** (`fc91ffb9d5`, PR 3109). **Slice 2 merged** (`7cd65dff59`, PR 3141): the card line, now "To <name>" or "To you" (task 3911) | HIGH (identity). Ships before AP-15 (D239, Q-C) |
| **AP-BUG-1** | 1857 | The Projects bell draws a person's `nudge` as "has gone quiet … Resume or release it" | A person's nudge reads "{A} nudged you about {task}". A stranded-run nudge keeps its text. A vitest holds both. **BUILT** | LOW |
| **AP-17** | 2302 | "Needs you", the server half (§5.8): the kinds `stalled`, `dangling` and `blocked`, the `group` and `counted` fields, and the count rule | R8 tests in `test_waiting_seam_r8.py`: each new kind comes with its group, V1 to V3 and V6 hold, a blocked row is listed and not counted, and a stalled row counts only for the run's member. The answer of `GET /projects/needs-attention` does not change | HIGH (visibility) |
| **AP-18** | 2303 | "Needs you" in Projects (§5.8): one control in the place of "Waiting on me", the strip chip and "Needs attention", with "Mine \| Everyone" in a project | A vitest: the control replaces the old ones only with the flag on, and the groups keep their order. D145 preview and the UI gate. Needs AP-17 | MEDIUM |
| **AP-BUG-3** | 2241 | ✅ MERGED (`c922445a9`). An answered agent question stayed in My Day: the answer never marked its bell row read | A run that leaves `awaiting` marks every recipient's `agent_question` row read (`agent_runs._close_question_bells`, in `_move_run` and `_take_over`). R8 tests in `test_mcp_edge_outside_decision.py` | STANDARD |
| **AP-BUG-2** | 1896 | ✅ BUILT. `GET /actions/pending` gave the whole tenant queue to any member (§2.1) | A member gets 403 on the list, on approve and on reject. An admin gets the whole queue of the org. Two orgs do not cross. `/approvals` shows a member no queue and no error. R8 tests hold each | HIGH (visibility) |
| **AP-BUG-4** | 6720 | Rung 0. AGENT-SAFE, no flag, no migration. An approved action whose handler raises stays `approved` for ever, and two approves can both run it. **BUILT** | F1 to F9 below the table | HIGH (outside effects) |

**AP-BUG-4: the acceptance.**

- **F1.** A handler that raises leaves the row `failed` on a real database, and `approve` returns `ok: false`, `status: failed`.
- **F2.** The row and the answer hold the fixed words "This action stopped with an error. It may have run. Check the result before you do it again." They hold no text of the exception. The log line holds its class and its code site, and no message.
- **F3.** An `HTTPException` from a handler gives the same result as F1 and F2. Its detail reaches nobody.
- **F4.** A handler that returns `ok: false` stays as today: `failed`, with the handler's own error.
- **F5.** Two approves that both read `pending` run the handler once. The loser gets the lost-claim words and does not change the row.
- **F6.** When the claim cannot be written, the handler does not run.
- **F7.** A cancel while the handler runs leaves the row `failed` with `cause: interrupted`, and the cancel reaches the caller.
- **F8.** A `failed` row and an `approved` row refuse a second approve, and the handler does not run.
- **F9.** `submit` and `execute` keep their behaviour: a raise still passes through them.

**AP-BUG-4: the rules.**

- **The claim comes first.** `approve` moves the row from `pending` to `approved` with one conditional UPDATE. When that UPDATE changes no row, `approve` runs nothing and writes nothing more. The lost-claim words are "This action is already decided, or it could not be saved. This request did nothing. Refresh and look again."
- **A raise never proves that nothing ran.** The outside act can come before the raise. So the row result is `{"ok": false, "error": <the fixed words>, "outcome": "unknown", "cause": "error"}`. A cancel writes `cause: interrupted`. No path puts the row back to `pending`.
- **The trace of a crash.** The route answers 200, so the gateway door sees no error. The broker writes the failure record itself, as site D3 of `tool_failure_log.md` §4.2. The line `action_broker.claim_lost` names an approve that did not get its row.
- **The words stay on the Approvals page (task 6736, BUILT 2026-12-24).** The page keeps a failed action on the screen, with its words and with no "Approve & run" button, until the person closes it. The row keeps its own place in the list, because nobody sees words above the screen. A row also stays while its action runs. The page holds it, so a reload of the browser loses it. When no whole answer comes, the words say that the action may still run. A row that the server still lists gets its buttons back. The rules are in `approvals/lib/approvalOutcome.ts`, and `approvalOutcome.test.ts` is the fence. No other screen lists a `failed` row.
- **The final status.** Each final UPDATE changes the row only while it is `approved`. A write that fails gets one more try. When it changes no row, the log line `action_broker.settle_failed` names the action. The answer to the person does not change.
- **A result that the database cannot store.** The action ran, so the row still says `applied`. The row then holds `result_not_stored: true` in place of the result. The log line `action_broker.result_not_stored` names the action. A refusal with such a text stays `failed` in the same way.
- **The rows that are stuck today.** A row that is stuck in `approved` stays there, and nobody can run it again. A SIGKILL can still make such a row. A claim that commits while its answer is lost can too. This slice repairs none of them. It adds no sweep at startup, because another process can still run such a row.
- **The flip of `ACTION_BROKER_ENFORCE`.** `work_plan.md` §6 holds the blocker that this slice found. A failed CRM create can make a duplicate in Zoho.

**AP-8b: the three open points.** Write each one before AP-8b starts.

- **B4. The bell of the asker on an answer.** Option (a): a `comment` row, because the answer writes a comment. Option (b): a new kind `ask_answered`, named in each place that a bell kind must be.
- **B5. Where the 24 h nudge state lives.** Option (a): `EXISTS` on `pm_notifications` of the kind `nudge` for the pair in the last 24 h. Option (b): a `nudged_at` column on `pm_decisions`. The bell text depends on AP-BUG-1 (PR 1812).
- **B6. How an ask closes with its task.** Option (a): a sweep, as `agent_run_sweep` reads `closed_task_run_ids`. Option (b): a hook on each status write. `task_closed_sql` reads `alias.task_id`, and `pm_decisions` has `subject_id`.

**AP-9b: the three open points.** Write each one before AP-9b starts.

- **B7. The agent strip count.** Option (a): the count of "Waiting on me" holds person asks too. Option (b): the strip keeps counting agent runs only, and person asks show on the chip and the filter.
- **B8. The field for the board chip.** Option (a): a per-row field in the board read, such as `waiting_on_count`. Option (b): one read of open asks for the visible tasks. Each option must keep the question out of the row (ALN-2b).
- **B9. The scope of "Asks with no answer".** Option (a): the asks that the caller made. Option (b): every ask in the scope that the caller can open. Option (b) lists a person for a reader who is not a party, so it needs the rule of V6 first.

**AP-16: the person that a question is for (D239).** Task 4346 builds it. Task 1876 is its spec task. The id EA-18e is task 2964, so this slice keeps the id AP-16.

- **The input.** `ask_on_task` takes one optional field, `for`: the email of a member. The edge sends it with the question only, and not with the start of the run. With no `for`, the body of the question is as it was.
- **The text of the tool.** The description tells the agent when to set `for`. Examples are the owner for a merge approval, a flip or money, and a reviewer for a review. `lane-rules.md` rule 4 holds the same rule for the box lanes.
- **The check (V11).** `agent_runs.ask_for_of` runs after the replay check and before any write. The named person must be an active member of the org of the session (R5), and must be able to open the task (`notifications.deliverable`). The person must also be in the circle, or hold the role owner, admin or manager. The circle is the run's member, the creator, `task_audience()` and the lead, with the walk of `authority.py`. `task_audience()` holds the assignees, the task watchers and the watchers of the project chain. Else the route answers 422 `ask_for_refused` with one fixed text. It writes no question, no comment and no bell. The edge then releases the run that it started.
- **The storage.** The address goes in `content.for` of the elicitation, in lower case. It does not go in `content_metadata`, because a question with `content_metadata` is a typed request that only the run's member answers (`typed_question`). So the slice adds no migration.
- **The answer set.** `answer_reason_sql` adds `asked_you` FIRST: the newest open question of the run names the reader in `for`. The named person is the one that the decision belongs to, so that reason is the truest one. `person_may_answer_sql` reads the same text, so "For me", `can_answer`, the write rule, "Waiting on me" and the My Day card all follow it. The name binds the open question only. A later question with no `for` drops it.
- **The refusal.** A person outside the set gets 403. When the question names a person, the text names that person first: "Only <named>, whom the agent asked, <member>, the creator of the task, …". With no `for`, the text is as it was.
- **The bell.** With `AGENT_QUESTIONS_ORGS` on, the named person joins the audience of the `agent_question` bell. So the bell is dark with the read routes. The run's member keeps the bell too, because the answer returns to the member's session. The field `for` and its check (V11) stay live with the flag off.
- **The epic roll-up.** `rollup._waits` reads `content.for` of the newest open question, the one that `asked_you_sql` reads. So `person` names the named person first.
- **The fence.** `tests/unit/test_agent_ask_for_r8.py` on R8, with seven named mutations (F1 to F7). The edge half is `TestTheForOfAnAsk` in `test_mcp_edge_agent_runs.py`. The roll-up case is in `test_epic_rollup_r8.py`.
- **Verify.** `uv run pytest tests/unit/test_agent_ask_for_r8.py tests/unit/test_agent_questions_r8.py tests/unit/test_mcp_edge_agent_runs.py tests/unit/test_mcp_edge_coverage.py -rs`, with the dev database exported. No R8 test may skip.
- **Rung and demo.** Rung 1. The demo: an agent sets `for` to the owner and asks for a merge approval. The question shows under "For me" for the owner, with a bell. The owner answers, and the agent goes on.
- **Slice 2 (merged, `7cd65dff59`, PR 3141).** The card line, and the reason tag: `agentQuestions.ts` reads `asked_you` and tags the row "The agent asked you". Task 3911 changed the card line to "To <name>", or "To you" for the reader.

**Build order.**

1. AP-BUG-1 at once (BUILT).
2. AP-1 and AP-8, in parallel.
3. AP-2a, AP-4 and AP-9. Then AP-2b after AP-1c and AP-8, and AP-2c after AP-1b and AP-1e.
4. AP-3, AP-10 and AP-11.
5. AP-15, then AP-12, AP-5 and AP-6.
6. AP-13. AP-16 does not wait for AP-15 (D239). It ships on the lists of D-EA-14. AP-15 and AP-1b read the same field later. AP-14 waits (AP-Q7).
7. AP-17 after AP-1a. AP-18 after AP-17. AP-17 can start now, because AP-1a is merged.

**Task 1750 and PR 1741.** The PR fixes the bug that the owner hit on 2026-11-05. It merged as `c4c17132f`. AP-2 moves its section to `/waiting` (AP-Q8). EA-18c (§2.2 item 2b) then made that section the fallback of the Approvals tabs. So the move waits on AP-Q12.

---

## 9. Current file paths

| Piece | Path |
|---|---|
| Agent runs, the list and the answer | `apps/services/gateway/gateway/routes/projects/agent_runs.py` (list `:1835`, answer `:1117`, notify `:1256`) |
| The ask of an agent | `apps/services/agent_edge/agent_edge/tools.py:5748` |
| Decisions | `apps/services/gateway/gateway/routes/projects/decisions.py`, `infra/postgres/332_pm_decisions.sql` |
| The needs providers | `apps/services/gateway/gateway/routes/shell/needs.py` (registry `:1173`, admin rule `:40`), `routes/shell/feed.py` (`agent_asks` `:957`, `waiting_quiet` `:390`) |
| Held writes | `apps/services/gateway/gateway/routes/actions.py:33`, `workbench/control_plane/src/app/approvals/page.tsx` |
| App requests | `apps/services/gateway/gateway/routes/agent_requests.py`, `workbench/control_plane/src/app/integrations/components/WaitingRequests.tsx` |
| Chat cards | `infra/postgres/237_chat_pending_ask.sql`, `orchestrator/pending_ask.py` |
| The overlay wait and the nudge | `apps/services/gateway/gateway/routes/projects/personal.py` (`set_personal` `:1009`, `nudge_task` `:3154`), `infra/postgres/188_projects_personal_overlay_fields.sql` |
| The filter and the panel | `routes/projects/filters.py:1819`, `routes/projects/analytics_waiting.py`, `workbench/control_plane/src/app/projects/lib/waiting.ts` |
| The bell | `routes/projects/notifications.py` (`NOTIFICATION_KINDS` `:75`, `notify`, `deliverable`), `workbench/control_plane/src/app/projects/lib/notifications.ts:79` |
| Agent runs, the list of the member | `apps/services/gateway/gateway/routes/projects/agent_runs.py` (`list_my_agent_runs`), read by `agentRunsApi.waiting()` in `workbench/control_plane/src/app/projects/lib/api.ts` |
| The read seam | `apps/services/gateway/gateway/routes/shell/waiting.py`. The BFF routes are `workbench/control_plane/src/app/api/shell/waiting/route.ts` and `waiting/count/route.ts` |
| The page | `workbench/control_plane/src/app/waiting/page.tsx`, with its rules in `src/app/waiting/lib/` |
| The sidebar | `workbench/control_plane/src/lib/nav.ts`, `nav.test.ts`, `src/components/Sidebar.tsx` (`MyDayRow`, `paneBadge`), `src/lib/shell/useNavNeeds.ts`, `src/lib/shell/navNeeds.ts`, `e2e/sidebar-row-counts.spec.ts` |
| The shell manifest | `packages/acb_common/acb_common/app_manifests/shell/waiting.json`, `scripts/gen_shell_manifests.py`, the `*.generated.ts` files of `workbench/control_plane/src/lib/shell/`, `src/lib/shell/registry.ts`, `apps/services/gateway/gateway/routes/shell/intent.py`, `tests/unit/test_shell_manifests.py`, `tests/unit/test_shell_intent.py` |
| The chat tools | `apps/skills/skill-projects/skill_projects/reads.py:1834`, `writes.py`, `guarded.py`, `manifest.py` |
| Reach classes | `apps/services/gateway/gateway/reach/classes.py` |

---

## 10. Verification commands

```bash
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
uv run pytest tests/unit/test_decisions.py tests/unit/test_waiting_seam_r8.py tests/unit/test_person_asks_r8.py -q
uv run pytest tests/unit/test_agent_runs_r8.py -q
uv run pytest tests/unit/test_shell_manifests.py tests/unit/test_shell_intent.py -q
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/nav.test.ts src/app/waiting src/app/approvals src/app/api/shell src/lib/shell
uv run python scripts/affected_tests.py --run
```

A run that SKIPS the R8 suites proves nothing (843 tests skip with no database).

---

## 11. Fences (R7)

| Rule | Fence | State |
|---|---|---|
| V1 to V3, V6 | `tests/unit/test_waiting_seam_r8.py` (AP-1a) | Binds now |
| V4, V5, the guards of §7.2 | `tests/unit/test_person_asks_r8.py` (AP-8a) and `tests/unit/test_decisions.py` | Binds when AP-8a merges |
| V6 in the new files | `test_decisions.py::test_the_table_keeps_no_score_for_any_person`, which scans `routes/shell/waiting.py` and `routes/projects/decisions.py` | Binds now |
| V7 | `tests/unit/test_waiting_seam_r8.py` (AP-12 cases) | Advisory until AP-12 |
| V8 | `src/app/waiting/lib/waitCard.test.ts` (new, AP-4) | Advisory until AP-4 |
| V9, V10, the circle half of V1 | `tests/unit/test_waiting_seam_r8.py` (AP-15 cases) | Advisory until AP-15 |
| V11 | `tests/unit/test_agent_ask_for_r8.py` (AP-16) | Binds when AP-16 merges |
| A blocked row never counts. Each AP-Q11 kind keeps V1 to V3 and V6 | `tests/unit/test_waiting_seam_r8.py` (AP-17 cases) | Advisory until AP-17 |
| One "Needs you" control, and the old controls only with the flag off | A vitest beside the control (AP-18) | Advisory until AP-18 |
| An approved action that raises is `failed`, and it runs once (AP-BUG-4) | `tests/unit/test_action_broker_tenancy_r8.py` and `tests/unit/test_action_broker.py` | Binds now |
| The pane stays `preview` | `src/lib/nav.test.ts` (AP-2a case) | Binds when AP-2a merges |
| The live pane | `src/lib/nav.test.ts` `LIVE_SET` | Binds when AP-2c merges |
| No app-local bell or palette | `src/lib/shell/seams.test.ts` | Binds now |

---

## 12. Shell manifest (R9)

| Field | Value |
|---|---|
| Team | `personal`. The pane is the first item of the Personal Center group (§5.1) |
| Purpose | "Everything that waits on you, and everyone you wait on." |
| Jobs | AP-2a declares none. AP-2c adds `answer-wait`: a link job, verb "Answer", that opens `/waiting`. AP-9 adds `ask-person`: verb "Ask", fields who, need and by when, a form on the task card |
| Search provider | None. ⌘K finds the task |
| Needs | The kinds of §3.2 that fill "For you". They come from the read seam of §7.3, which does not register in `needs.REGISTRY`. AP-3 decides how My Day reads them |
| Home cards | My Day "Needs you", altitude `me` |
| Agent | Mira, through the AP-10a tools (ask and withdraw) and the view `waiting` of `home_read` (AP-10b, dark) |

No palette, bell, assistant rail or ⌘K listener of its own.

---

## 13. Owner questions

**Answered.** On 2026-11-06 at 09:43 UTC, the owner chose "Accept all 8 recommendations" on task 1855 (run `ce35d443`). So AP-Q1 to AP-Q8 hold their recommended answers below. On 2026-11-29 the owner superseded AP-Q5 (a): the question stays private until an answer. AP-Q1 amends D171.1 (`work_plan.md` §3). Later the same day, in chat, the owner asked for §4.5. AP-Q9 and AP-Q10 come from it.

At 10:33 UTC the owner answered AP-Q10: "Yes, a person of the circle only". AP-Q9 keeps its working default.

On 2026-11-29 at 20:48 UTC the owner amended AP-Q10 on task 4346 (answer `d44d9e1d`): "Circle, plus the owner, admins and managers. The named person may answer." `work_plan.md` §3 records it as D239. The owner also chose Q-C: AP-16 ships now on the lists of D-EA-14 (For me, Waiting on me and My Day). The later Waiting seam (AP-15, AP-1b) reads the same field.

On 2026-11-08, in chat, the owner asked AP-Q11 and accepted its recommended answer: "go ahead with your recomendation" (task 2300).

Each open question has a recommended answer. The build uses it as a working default only where the row says so.

| # | Question | Options | Recommended | Working default? |
|---|---|---|---|---|
| **AP-Q1** | Where does the full list live? | (a) A new sidebar row "Waiting" and the page `/waiting`. My Day keeps the top 5. (b) The My Day row only, as D171.1 says. (c) The Approvals app for every member, as AP-2 was filed | **(a).** It is what the owner asked for. It amends D171.1: My Day shows the top waits, and "Waiting" holds the full list | No. It adds a live pane |
| **AP-Q2** | Whose list holds an agent question? | (a) The run's member only. (b) Also the task's assignees, as the filter "Waiting on me" does | **(a).** The count then means "only you can unblock these". Assignees see the chip | Yes |
| **AP-Q3** | Who gets the Team lens, and what does it show? | (a) `data:org:read` and project leads. A filter by one person. No count for each person, no ranking. Read and nudge only. (b) The same, with a count for each person. This reverses ALN-Q5. (c) No Team lens | **(a)** | No |
| **AP-Q4** | May a member ask another member directly? | (a) Yes, a person in the app or the chat, with a card in the chat. Agents may not. (b) Also an agent, with a card each time | **(a).** §7.2 holds the guards | No |
| **AP-Q5** | Who reads the text of a person ask? | (a) Each reader of the task, because the ask is also a comment. (b) The two people only | **(a) is SUPERSEDED by the owner on 2026-11-29** (run answer `9f8eb28b`): "Keep the question private until an answer". The question stays with the two parties until the person answers. The answer then puts the question and the answer on the task as a comment. AP-9a and the route do this | No. **ANSWERED 2026-11-29** |
| **AP-Q6** | A hand-off to a member: does that member see that you wait? | (a) Yes, by an opt-in ask, with the line "Priya will see that you wait". (b) No, it stays private | **(a)** | Yes, opt-in |
| **AP-Q7** | May a member forward an agent question to another person? | (a) Yes, AP-14. (b) Not now | **(b).** Forward needs the answer to go back to the run. Build it after AP-8 shows use | Yes |
| **AP-Q8** | PR 1741 (task 1750)? | (a) Merge it now, and AP-2 moves its section. (b) Hold it for AP-2 | **(a).** It fixes the bug that the owner hit today | Yes |
| **AP-Q9** | When does an owned wait with no answer open to its circle? | (a) After 24 hours. (b) Only when the member cannot act. (c) At once: the circle counts every wait | **(a).** The circle sees the wait at once in "Near you". The count and one bell come after a day, so the member gets the first chance | Yes |
| **AP-Q10** | May an agent name the person its question is for? | (a) Yes, one person of the circle only (AP-16). (b) No. The question stays with the run's member | **(a).** The circle gets the bell of each question already, so the field reaches nobody new. It changes part of AP-Q4, so the owner decided. **ANSWERED 2026-11-06 10:33 UTC: "Yes, a person of the circle only" (a). AMENDED 2026-11-29 20:48 UTC (task 4346, answer `d44d9e1d`, D239): "Circle, plus the owner, admins and managers. The named person may answer."** | No |
| **AP-Q11** | Do "Needs attention" and "Waiting on you" become one? | (a) One "Needs you" in three groups (Now, Clean-up, Blocked), built on this seam. Yours by default, "Everyone" in a project, blocked rows not counted. (b) Keep two lists | **(a)** (§5.8). **ANSWERED 2026-11-08, in chat (a).** | No |
| **AP-Q12** | When does the task 1750 section leave `/approvals`? EA-18c now draws it while `AGENT_QUESTIONS_ORGS` is off, or after a failed read | (a) At AP-2c, in the PR that makes `/waiting` live. A link to `/waiting` takes its place. The EA-18c tab "Agent questions" stays, as door 3 of D-EA-14. (b) In AP-2a, while `/waiting` is `preview`. A member then has no sidebar way to the list | **(a). OPEN.** | No. AP-2a leaves `/approvals` as it is |
| **AP-Q13** | With `AGENT_QUESTIONS_ORGS` on, which rule lists the agent rows of `/waiting`? | (a) D-EA-14: the page reads `GET /projects/agent-questions?scope=mine`, so the page and the Approvals tab list one set. This also answers §2.2 item 2a for AP-1b. (b) AP-Q2: the run's member only, as AP-2a is built | **(b). CLOSED 2026-12-01 on the record.** The owner had answered it on 2026-11-06 18:29 UTC (task 1616, answer `3e4757b2`): the run's member only. The recommendation (a) of this row did not cite that answer. D239.3 later adds the named person (AP-1b D2) | No. AP-2a keeps AP-Q2 |
| **AP-Q14** | Do the D-EA-14 lists stay beside Waiting, in Projects, My Day and Approvals? The answer of 2026-11-06 18:29 said that the creator and the assignees see a chip only, and that EA-18c becomes a link | (a) They stay as built. They are views of the questions, and only the Waiting count means "only you can unblock these". (b) They shrink to the run's member and the named person, and EA-18c becomes a link to `/waiting` | **(a). OPEN.** Ask before AP-2c | No |

---

## 14. Changelog

- 2026-11-06 — AP-0 written (task 1855). The research read `97da742ae` and the branch `l6s-waiting-list`. It found the store for person asks (`pm_decisions`), the nudge text defect (AP-BUG-1), and the open `/approvals` gateway read (§2.1).
- 2026-11-06 — AP-BUG-2 (task 1896) built. The `/actions` router demands `ADMIN_PERMISSION`, and `/approvals` shows a member no queue and no error.
- 2026-11-06 — The owner accepted AP-Q1 to AP-Q8 on task 1855. The owner then asked, in chat, that a wait on a task with no assignee reach the right people. Added §4.5 (the ladder, the circle and the open wait), V9 to V11, AP-15 (task 1875), AP-16 (task 1876), AP-Q9 and AP-Q10.
- 2026-12-01 — AP-9d built on branch `ap9d-mt-5b99513c` (task 4690). The tool `answer_decision` posted only `answer_key`. So the route refused each reply to a person ask with a 422. The tool then said "The answer is not one of the options", which was false. The tool now sends the words of a reply as `reason`, and it shows the text of the server for each 422. No route and no migration changes.
- 2026-11-06 — AP-1a built on branch `pro-ap1` (task 1616), dark behind `WAITING_ORGS`. Four kinds: `held_write`, `chat_ask`, `app_request` and `decision`. §7.3 now says that the providers stay in `waiting.py` and holds the wire shape. §8 splits AP-1 into AP-1a, AP-1b and AP-1c. §5.2 shows no question text for `chat_ask`. §2.2 records that PR 1741 and EA-18a merged, and the conflict of D-EA-14 with AP-Q2.
- 2026-11-07 — AP-8a built on branch `pro-ap8` (task 1858), dark behind `WAITING_ORGS` and `DECISIONS_ORGS`. Migration 359 widens the source CHECK and adds `due_at`, `closed_at` and `closed_reason`. §7.2 names both flags and the rule of guard 5. §8 splits AP-8 into AP-8a and AP-8b, and AP-8b holds B4 to B6. AP-1a merged as `bf0ece44b`.
- 2026-11-07 — AP-1a merged as `bf0ece44b`. AP-2a built on branch `pro-ap2` (task 1617). §8 splits AP-2 into AP-2a, AP-2b and AP-2c. §5.1 places the row in the Personal Center group, and it holds the lead's count rule (option (a)) and the dark rule. §9, §10 and §12 name the files of AP-2a.
- 2026-11-08 — AP-BUG-3 (task 2241) merged as `c922445a9`. A run that leaves `awaiting` marks every recipient's question bell row read. 170 stale rows were repaired on production by hand.
- 2026-11-08 — The owner answered AP-Q11 in chat (task 2300). Added §5.8, three kinds in §3.2, the AP-17 providers in §7.3, AP-17 (task 2302) and AP-18 (task 2303) in §8, and two fences in §11.
- 2026-11-29 — The owner amended AP-Q10 (D239, task 4346). AP-16 slice 1 built on branch `ea18e-mt-fddfa15d`: the field `for`, its check, `asked_you`, the bell and the fence `test_agent_ask_for_r8.py`. V11, §4.5 step 0, §7.4, §8 and §11 follow the answer. Task 4346 builds AP-16, and task 1876 stays its spec task.
- 2026-12-01 — AP-1c built (task 1616), dark: the kind `person_ask` for the addressee. Before it, the `decision` kind listed a person ask. Now `decisions.open_decisions` takes a source filter, and the `decision` kind leaves out source `person`. §8 splits AP-1c into AP-1c and AP-1d (task 4659). The header and §8 now say that AP-2a (`779a453f99`, PR 1844) and AP-16 (`fc91ffb9d5`, PR 3109, and `7cd65dff59`, PR 3141) are merged.
- 2026-11-27 — `main` merged into PR 1844. EA-18c had changed `/approvals`, so the merge keeps the page of `main`, and the pure rules of its older section now live in `app/waiting/lib/waitingForYou.ts`. §5.8 says what AP-2a draws until AP-17. §8 marks the `/approvals` part of AP-2a as not met. §13 adds AP-Q12 and AP-Q13, both open.
- 2026-11-08 — AP-9a built on branch `pro-ap9` (task 1859), dark behind `WAITING_ORGS` and `DECISIONS_ORGS`. AP-8a merged as `f9b7969e2`. §8 splits AP-9 into AP-9a and AP-9b (task 2225). §7.2 holds the wire shape of the extended read. The anchor of `agent_focus_clause` was `filters.py:1487`.
- 2026-11-08 — Fix round of AP-9a. The chip and the form draw only when `asks` is a list. A host with no form wiring (My Tasks) offers no form. Withdraw asks first. The flag probe reads the first loaded task once per page load, and stays advisory. B7 to B9 added for AP-9b.
- 2026-11-29 — `main` merged into PR 1940 (task 4370, which replaces task 1859). The anchor of `agent_focus_clause` is now `filters.py:1819`. The menu holds "Start focus" (CC-4) and "Wait on someone…" together. AP-9a stays built and dark.
- 2026-11-29 — AP-10a built in PR 1940 (task 4371, which replaces task 1860), beside AP-9a. PR 1944 is closed as replaced. It is dark behind `WAITING_ORGS` and `DECISIONS_ORGS`. The tools `ask_person` and `withdraw_ask` close gap G25 and pay the two Projects debt rows of AP-9a. §8 splits AP-10 into AP-10a and AP-10b (task 2227).
- 2026-11-29 — Review fixes of AP-10a (task 4371). The route writes no comment for an open ask. So six places now say what the code does: the ask card, the withdraw card, the tool text, §6.7, §7.1 and the AP-10a row. The ask card shows each choice and the due date. A name with no "@" is refused before any read.
- 2026-11-29 — The owner answered AP-Q5 (run answer `9f8eb28b`): "Keep the question private until an answer". This supersedes the accepted answer (a) of 2026-11-06. §6.1, §6.2, §6.7, §7.1 and §13 now say that the question stays with the two parties until the person answers. The answer then puts the question and the answer on the task as a comment.
- 2026-12-01 — AP-9c built on branch `ap9c-mt-e8750113` (task 4658), dark behind `DECISIONS_ORGS`. It fixes four P1 faults. They are the empty reply, the choices of the chat card, the date of the person asked, and the focus of the form. §5.3, §6.3 and §8 say how. The read of §7.2 already sends `due_at` to the decider, so the server does not change.
- 2026-12-01 — AP-9c repair round. Escape in "Who" of this form closes the list only. A panel that covers the opener gives the focus to the button. The reply and the reason are two texts. A second `W` keeps the first opener. The page takes each request once. F3 stays open: the chat tool `answer_decision` sends only `answer_key`, so a reply to a person ask from the chat gets a false refusal.
- 2026-12-01 — AP-1b specified (task 1616) after an Opus audit (NO-GO on the spec text only). The owner's answer of 2026-11-06 18:29 UTC was in no file. §2.2 item 2a and §13 AP-Q13 now record it, and the AP-1b row holds D1 to D10. The header and §8 now say that AP-1c is merged. A verify of this text then added the fall back of D2, the AP-1e row (task 4774, not dispatchable yet) and the open AP-Q14.
- 2026-12-05 — AP-16 ask-for built (task 5270, owner ask). On production, 123 of 477 questions in 5 days named nobody. The `ask_on_task` text now says to name the decider, and a question with no `for` gets an audience line in its answer. The kit core says it once. The "Send to me" act moved to task 5284.
- 2026-12-05 — AP-16 "Send to me" built (task 5284, owner answers `9be4c03b` and `d645ffb5`). A person takes a question with no decider. Migration 640 adds the activity type `addressed`. The newest `addressed` row decides whom the question is for.
- 2026-12-24 — AP-BUG-4 specified (task 6720) after an audit of `action_broker/broker.py` at `d0217251d6`. §8 holds F1 to F9 and the rules. The rows that are stuck in `approved` stay as they are. Built the same day: the claim, the two catches and the guarded final status in `approve`.
- 2026-12-29 — AP-10b built (task 2227), after an independent audit. `my_waits` is the view `waiting` of `home_read`, because `home_read` already reads the shell routes as the member. `answer_wait` is dropped. §6.7 and the row of §8 hold the contract. Flag `WAITING_CHAT_ORGS`, default empty.
