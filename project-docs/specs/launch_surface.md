# Launch Surface — what a customer sees on day one

**Status: ACTIVE · owning spec of WS-34 · written 2026-08-24 · verified against
code on 2026-08-24 · §2's `/calendar` GATE CORRECTED 2026-08-25** (anchors below
were read from the tree that day; re-verify every path at dispatch, R4/§1.4).

**2026-12-13, ORG-USAGE: §12 is the usage report of the Organisation app (task
6237, owner decision D273).** ORG-USAGE-1 is on `main`, and its flag is on for
each org. ORG-USAGE-3a is built on a branch. The §12 header holds the state of
each slice.

**2026-11-30, task 4535 (QW-4): My WhatsApp is `preview` again.** The live set of
§2 held fourteen panes then. It held fifteen from 2026-12-11. It holds sixteen since 2026-12-12, when the Company map went live. Owner decision D241.18.

⚠️ **Correction, 2026-08-25 (WS-39 PR #91 repair round 1).** §2's `/calendar` row
claimed the gate `feature:calendar`. **It is `feature:tasks`** — D54.1, and the
code has always said so (`nav.ts`, `access.ts`'s `["/calendar", "tasks"]`, and
`nav.test.ts`, which is §9 LS-1's fence). This table declares itself "the
authority", so the error was live: acting on it means minting a slug nobody
holds and shipping a live app dark to every existing Tasks holder. The stale
"lifted out of `/tasks/calendar`" phrase is corrected in the same pass — D54.5
measured that no such route ever existed; the calendar was a *view* inside
`/tasks`, which makes D54 an extraction rather than a rename.

**BUILT 2026-08-24 on `claude/app-visibility-seat-management-jlvnhl`:**
LS-1 · LS-2 · LS-3 · LS-4 · LS-5 · LS-6 · LS-7 · LS-8 (withdrawn 2026-12-01) · LS-9 · LS-10.
**Open:** LS-11 (OWNER-GATE), and the theme-switch check §10 cannot automate —
CLAUDE.md §4 / `workbench/control_plane/AGENTS.md`: switch the org to Fluent,
then Material, then Graphite, and look at Organisation → Seat assignments **and**
at the neighbouring app, because cross-app continuity is what nothing in this
repo tests. Evidence for the built items: `npx tsc --noEmit` clean and
118 files / 2497 tests green in `workbench/control_plane`; 50 in
`workbench/operator_console`; `next build` compiles both; 7325 in `tests/unit`;
and 494 Console tests against a real PostgreSQL 16, 289 of them re-run on a
freshly created database (R8).

**Owner directive, 2026-08-24.** Verbatim, because everything here derives from
it and a paraphrase is how a directive drifts:

> - an Admin customer should be able to assign seats from the app by inviting
>   users to join the organisation.
> - an Admin customer should be able to free up seats as well from the app. the
>   users without seats should still show up as unassigned in the admin member
>   section so that they can be reassigned.
> - the operator console (us) can also do this for the customers.
> - for the time being remove the concept of "Centers" from the application.
>   even in terms of our pricing plan, the customer will actually have access to
>   everything. customers have a flat pricing structure of 500rs/user/month + AI
>   credits. Personal Center however will still exist as a category. everything
>   else will just come under "Apps"
> - Hide all apps other than: [the table in §2]
> - All the apps that are not currently being displayed should still remain in
>   the application and make a note of the app that actually go live.
> - ensure that the entire UI UX is properly responsive to the permissions and
>   access that every user actually has and works without problems.

Recorded as **D49** in `work_plan.md` §3. Where this spec and D49 disagree, D49
wins and this file is the bug.

---

## 1. Scope and non-goals

### In scope

1. **The launch surface** — the exact set of apps a customer sees, as one
   registry, with everything else marked `preview` and hidden (§2, §3).
2. **Retiring Centers from the product surface** — the nav section, the Center
   landing pages as a destination, and Center packages as a pricing object
   (§4, §5).
3. **Flat pricing** — ₹500/user/month + AI credits, one sellable seat, access to
   everything that is live (§4).
4. **The seat lifecycle a customer admin can drive from the app** — invite →
   seat → release → *unassigned* → reassign (§6).
5. **Operator parity** — the same four moves available to us, per customer (§7).
6. **A nav that never lies** — one resolution contract shared by the sidebar,
   the mobile drawer and the home grid, with a defined answer for *unresolved*
   and for *transiently unreachable* (§8).
7. **The usage report** — a Usage tab of Organisation with counts for each
   member, for admins only (§12, D273).

### Non-goals — named so nobody builds them from this file

- **Deleting Center code.** `lib/centers.ts`, `/centers/[slug]`, the `center.*`
  feature rows and the `center` plan rows all stay exactly where they are. The
  directive is *remove the concept from the application*, i.e. from what a
  customer meets — not *delete the work*. §5 says precisely what changes.
- **Deleting or gating hidden app code.** A `preview` app keeps its routes, its
  API, its tests and its board row. It loses its nav entry and its home tile,
  nothing else (§3).
- **Repricing anything already sold.** D49 sets the price for the flat plan; what
  happens to an organization holding Center-package seats is an **OWNER-GATE**
  migration decision, not this spec's (§4.4).
- **A billing surface in the sidebar.** `/settings/billing` stays URL-only until
  the Console has somewhere to run (`nav.ts`'s standing note, CLAUDE.md §4).
- **Changing the authorization model.** Features, permissions, groups and the
  `require_permission()` boundary are untouched. This spec changes what is
  *offered*, never what is *enforced*.

---

## 2. The launch surface of record

**This table is the authority.** The registry in code (`src/lib/nav.ts`) must
match it exactly, and `nav.test.ts` is the fence that says so (§9 LS-1).

### Live — shipped to customers

| Section | App | Route | Gate | Note |
|---|---|---|---|---|
| **Personal Center** | Calendar | `/calendar` | `feature:tasks` | 🆕 **Added 2026-08-24 by D54**, extracted from a *view* inside `/tasks` (there was never a `/tasks/calendar` route — D54.5, measured). ⚠️ The gate is **`feature:tasks`, not a new `feature:calendar`** (D54.1): the calendar lived inside Tasks, so every `feature:tasks` holder already had it, and minting a new slug would ship the app dark to all of them until an admin granted it. Code + fence agree — `nav.ts:142`, `access.ts:94` (`["/calendar", "tasks"]`), `nav.test.ts:43`. `live` and not `preview` deliberately: it is reachable inside a live app today, so holding it back would *withdraw* a shipped capability (`calendar_focus_os.md` §10) |
| **Personal Center** | My Profile | `/people/me` | ungated | Your own record is never the directory (D-PC-15) |
| **Personal Center** | My Email | `/email` | `feature:email` | Named "My Email" since 2026-10-08 (owner), apart from a later shared team inbox. 🆕 **Live on 2026-10-02**, by owner decision of 2026-10-01 (H-21). WS-17 EM-T3b gave the app a connect flow with no setup step. A member connects Microsoft 365 from inside Email. Gmail shows as "Coming soon" (`email_app_master_plan.md` §10.4.3) |
| **Personal Center** | Artifacts | `/artifacts` | `feature:artifacts` | 🆕 **Live on 2026-10-13**, by owner direction (D99, `navigation_shell.md` NS-6 slice 6c: "do whatever it takes to go live"). It opens on the member's chats and the files each one made. The agents' own workspaces are its second tab. `feature:artifacts` reaches every role (migration 207) |
| **Apps** | Projects | `/projects` | `feature:projects` | |
| **Apps** | CRM | `/crm` | `feature:crm` | 🆕 **Live on 2026-10-11**, by owner decision in chat ("Promote CRM to live now"). `CRM_ENABLED` is on for each org. The Zoho mirror stays on for Fracktal only (`CRM_MIRROR_ORGS`). ⚠️ A member sees the CRM only when an admin opens it in CRM settings. Until then the member sees "The CRM is not open to you yet" |
| **Apps** | People | `/people` | `feature:people` | 🆕 **Live on 2026-09-20**, by owner decision. Held back before because the directory could not load and had no rows. PR #306 repaired the BFF proxy and gave each new member a `people` row. H-124's roster sync seeds the members who predate it. ⚠️ `feature:people` is `is_default false`. A live pane is still dark to a member without the grant |
| **Apps** | Knowledge | `/knowledge` | `feature:knowledge` | 🆕 **Live on 2026-10-18**, by owner decision in chat (H-21, WS-61 KB-12). The owner asked for Knowledge to be on for all orgs. `feature:knowledge` is `is_default true` and reaches every role except guest (migrations 207 and 270). ⚠️ The gateway answers only for an org on `KNOWLEDGE_ORGS`, which is `*` on production. For any other org the app shows its off state |
| **Apps** | Team chats | `/team-chats` | `feature:chat` | 🆕 **Live on 2026-12-11**, by owner decision (task 6039, TC-L1, task 6161). The gateway answers only for an org on `TEAM_CHATS_ORGS`, which is `*` on production. A member who reads no group sees one sentence that says what Team chats is and who to ask |
| **Apps** | Company map | `/company-map` | `feature:crm` | 🆕 **Live on 2026-12-12**, by owner decision (task 5811, MAP-2, answer 03d0981d: "add it to the menu and turn it on for everyone"). The entry sits in the team "Across teams". The gateway answers only for an org on `COMPANY_MAP_ORGS`, which is `*` on production. Only a member who can open the CRM sees the entry. The pane has no job yet (`NO_JOB_YET` in `nav.test.ts`) |
| **AI Studio** | Chat | `/chat` | `feature:chat` | Section renamed from "Studio" |
| **AI Studio** | Studio | `/studio` | `feature:studio` | 🆕 **Live on 2026-11-05**, by owner decision in chat (D179, task 1795): "You can build this for everybody. Let all my beta customers be able to try it out and bleed it out, and continue to build features onto it." The pane is the one library of apps, workflows and skills (`ai_studio.md` §14 A1). ⚠️ The routes under it answer only for an org on `STUDIO_ORGS`. For any other org the pane says that Studio is not open for the organization yet. Slice J1-1 moves the gate to `feature:studio` |
| **Admin** | Approvals | `/approvals` | `feature:approvals` | |
| **Admin** | Organisation | `/settings/organization` | admin | Tabs: Members & roles · Seat assignments · Branding · **Requests** · **Email** (§6.2) |
| **Admin** | Appearance | `/settings/appearance` | ungated | Personal preference; the org-wide default on the same page is gateway-authorized |
| **Admin** | Integrations | `/integrations` | none (each view gates itself) | 🆕 **Live on 2026-10-13**, by owner decision in chat ("I still don't see the integrations app on my sidebar ... turn it on"). WS-54 built the org connections (IN-0 to IN-4, IN-7, IN-8a). ⚠️ **Open to every member since 2026-10-14 (D-EA-9, WS-55 EA-4b).** The pane has no `feature`, and `/integrations` is an exact entry of `ALWAYS_ALLOWED`. Each member sees the AI agents view. The org views still need `feature:integrations`, which is `is_default false`. The pane stays in Admin |

**Sixteen** entries, four sections, in that order. The set held eight until 2026-08-24,
nine until 2026-09-20, ten until 2026-10-02, eleven until 2026-10-05, ten until
2026-10-08, eleven until 2026-10-11, twelve until 2026-10-13, thirteen until later on
2026-10-13, fourteen until 2026-10-18, fifteen until 2026-10-25, fourteen until 2026-11-05,
fifteen until 2026-11-30, fourteen until 2026-12-11, and fifteen until 2026-12-12. D54 added Calendar. The owner then promoted
People, Email, WhatsApp, the CRM, Integrations, Artifacts, Knowledge, Team chats and the Company map. `nav.test.ts`'s
count fence moved 8 → 9 → 10 → 11 → 10 → 11 → 12 → 13 → 14 → 15 → 14 → 15 → 14 → 15 → 16 in the same
pull request as each pane. That is what the fence is for.

**My WhatsApp left the sidebar on 2026-11-30** (D241.18, which answers QW-4 of the
front office plan of task 4414). By D241.14, no app connects the WhatsApp of a
person, and the WhatsApp numbers of the organization stay. The pane is
`preview` in `nav.ts`, so its routes, its API, its tests and the `whatsapp`
feature stay (§3). It was live from 2026-10-08 (WA-C6). Five things moved with it:

- The chat opens no `/whatsapp` page (`in_app_path.PANES`, `chat_parity.APP_PAGE`).
- The command bar draws no "Reply on WhatsApp" row, from its own list or from the
  coordinator (`offersJob`, `registry.test.ts`).
- The WhatsApp tile of Integrations, API keys, offers no new connection. It draws
  only while a number is connected, and its panel disconnects (`tileDrawn`).
- The catalog text of the tile holds no connect steps and no setup link.
- Integrations, Connections, sends no member into the app. The owner of a number
  gets "Disconnect in API keys". Another member sees who manages the number, with
  no link (`connections.test.ts`, `test_integrations_connections_r8.py`).

The WhatsApp bot channel and its setup (`whatsapp_assistant_channel.md`) did not
change. The ingest of a connected number did not change.

**My Tasks left the sidebar on 2026-10-25** (owner: "go ahead and turn on all the
flags"). WS-64 OP-4 made it the My work section of Projects
(`one_projects_app.md` D-OP-1, D-OP-5), and `/tasks` redirects there while
`NEXT_PUBLIC_PROJECTS_MY_WORK` is on. The route, the `feature:tasks` grant and the
Calendar's gate stay. The pane is `preview` in `nav.ts`.

**My Access left the sidebar on 2026-10-05** (owner directive: "remove my access from
the sidebar and fold it into the People's app"). It is the "My access" tab of the
People app, at `/people/access`, beside My profile.

It is still ungated, because it is the page that explains a missing pane.
`lib/access.ts` lists it in `ALWAYS_ALLOWED` by name, and the People layout shows the
two personal tabs to a member without `feature:people`. `/access` redirects there.
This is not a promotion and not a withdrawal. The page did not change what it shows,
only where it lives.

**"Personal Center" survives as a
section label and nothing else.** It is a category of apps mapped one-to-one to
the signed-in person. It is not a projection of a department. The directive
keeps it by name.

**Amended 2026-10-05 by D87.** "Personal" is also the first altitude of Home, My Day (`navigation_shell.md` §4.1). It is still not a destination, and it is still not a grant.

### Preview — in the application, absent from the surface

Every other pane. Listed here so "which apps did we hold back" has one written
answer rather than a diff:

| Section it will return to | App | Route | Held back because |
|---|---|---|---|
| Personal Center | Dashboard | `/dashboard` | Company-view-only today; the personal view is WS-15 |
| Personal Center | Notes | `/notes` | WS-19 incomplete |
| Personal Center | Memories | `/memory` | WS-9 — operator-grade surface, not customer-grade |
| Personal Center | My WhatsApp | `/whatsapp` | **Withdrawn by D241.18 (QW-4), 2026-11-30.** No app connects the WhatsApp of a person. The numbers of the organization stay |
| Apps | Centers (six panes) | `/centers/<slug>` | **Withdrawn by D49**, not merely incomplete (§5) |
| AI Studio | Workflows | `/workflows` | WS-11 incomplete |
| AI Studio | App Workshop | `/build/apps` | Incomplete |
| AI Studio | Agent Workshop | `/build/agents` | Incomplete |
| Admin | Models | ~~`/settings/models`~~ | ✅ **GONE — deleted 2026-08-28 (CP-5).** The route, the page, `TierCard`, `ProviderCard`, `model-types` and five BFF routes are all removed, and the operator console's `/models` is where this lives now. The history below is kept because it explains WHY. 🗑️ **LEFT THE PRODUCT ENTIRELY — D56, 2026-08-26.** Not "held back": it is a **three-tab model-operations console in the customer's app** (providers + API keys, per-model enable, tier assignment). D32.7 ruled the customer never chooses a model. D56 relocated this surface to the **operator** console. **CP-10 slice 4 deletes the pane**, and must move `nav.test.ts`'s preview count in the same PR — the D54 precedent |
| Admin | Agent Registry | `/agents` | Operator concern |
| Admin | Live Activity | `/observability` | Operator concern |

**The count is the fence.** `nav.test.ts` asserts that exactly the **sixteen** rows
of the live table are `live`. A pane added without a launch status fails the suite.
Promoting one is a deliberate edit that also updates the test.

*(It worked three times. The Calendar pane, the People pane and the Email pane
could not land until somebody edited this table and that assertion on purpose.)*

---

> 🗑️ **One pane is not `preview` — it is leaving (D56, 2026-08-26).**
> `/settings/models` is the only entry in the table above whose destination is
> **deletion from this product rather than promotion into it.** It is an operator
> capability that was built on the customer's side of the tenancy boundary, and
> `preview` currently hides that fact rather than fixing it. `customer_console.md`
> **CP-10** relocates it; **CP-5** (its slice 4) deletes it here. Until then it stays
> `preview` and unreachable, which is the correct interim state.
>
> ⚠️ **Do not read this as a precedent for hiding an app instead of deciding it.**
> Every other row above is a finished-enough judgement (§11 item 4, **H-21**). This
> one is a boundary error with a ticket.

## 3. What `preview` means, precisely

A pane's launch status is a field on the pane, not a fork of the registry:

```ts
launch: "live" | "preview"   // src/lib/nav.ts, NavPane
```

1. **`preview` panes never render in navigation** — not in the sidebar, not in
   the mobile drawer, not on the home grid. One filter, applied in
   `visibleSections()`, so the three surfaces cannot disagree (§8).
2. **Their routes still work.** Typing `/email` still reaches the Email app,
   still subject to `feature:email` at the gateway. This is deliberate: the
   directive says the apps *remain in the application*, and a route that 404s is
   a deleted app with extra steps.
3. **One escape hatch for us:** `NEXT_PUBLIC_SHOW_PREVIEW_APPS=1` restores every
   `preview` pane to the navigation. Default unset, i.e. OFF — CLAUDE.md §4's
   ship-dark rule. It is a *build-time* variable on the Next tier, so flipping it
   is a redeploy of the control plane, and it changes **nothing** about
   authorization: a preview pane restored to the nav is still refused by the
   gateway to a member without the grant.
4. **`preview` is not a permission.** A member who holds `feature:email` still
   cannot see the Email pane at launch, because the pane is not offered. Access
   answers *may you*; launch status answers *are we selling it yet*. Conflating
   them would mean revoking grants to hide an app, and then re-granting them at
   promotion — a migration per launch decision.
5. **`/access` tells the truth about it.** The "My Access" report distinguishes
   *not granted* from *not launched yet*, so a customer admin who reads
   "Email — not available yet" is not left hunting for a grant that would not
   help (§9 LS-3).

---

## 4. Pricing — flat, per user, plus AI credits (D49)

> **The direction changed (owner, 2026-11-10, D204 point 9 and D190.3).** The D152 seat tiers with base pricing replace the flat seat. The code sells the flat seat until PLN-0 merges. This section stays the record of what the code does today.


### 4.1 The shape

**One sellable seat: ₹500 per user per month, and it carries everything that is
live.** AI usage is metered separately in credits, unchanged — D19.2's credit
unit, the rate card and the metering path are untouched by this decision.

There is no Core layer, no Center package, no add-on and no bundle in what a
customer is offered. A seat is a seat.

### 4.2 What this supersedes

- **`saas_multitenancy.md` §2.4b** (Center packages, D23/D24: ₹600 Core + ₹600 /
  ₹300 Center packages + ₹500/₹300 add-ons + ₹1,800 all-Centers + ₹3,000
  Complete). **Superseded as the pricing shape of record.** The section keeps its
  banner and its reasoning as the decision record; it prices nothing now.
- **`saas_multitenancy.md` §2.4a**'s surviving `complete` row — same status.
- **`subscription_console.md`** SC-1/SC-2's "Centers & add-ons panel" and
  "users × Centers seat grid". The grid collapses to one column, which is §6.2's
  Seat assignments tab.

### 4.3 What it does **not** supersede

- **D19.3 — the hard cap.** Assignment still refuses past `purchased` with a 409
  carrying `buy_more`, and never auto-upgrades. One plan does not mean unlimited
  seats; it means one *kind* of seat.
- **D32.5 — the three counts.** `purchased` / `assigned` / `available`, computed
  once in `customer_console/seats.py`, clamped and flagged there, rendered
  verbatim everywhere. Nothing in this change recomputes a seat count.
- **The entitlement seam and the 402-vs-403 partition** (`saas_multitenancy.md`
  §2.3). A flat plan makes the *module intersect* trivially total for a seated
  member; it does not remove the seam. Removing it would be a one-way door the
  moment we sell a tier again.
- **The credit ledger, the rate card, and its unpriced-until-measured fence.**

### 4.4 Migration posture — **OWNER-GATE**

The Console catalog is DATA (`infra/customer_console/002_seed_catalog.sql`'s own
rule). D49's consequences for it:

- **AGENT-SAFE:** add the flat plan as a new, active catalog row, and mark the
  Center packages / bundles `active = FALSE` so the checkout cannot sell what we
  no longer offer. Expand-only, no renames, no deletes (R6).
- **OWNER-GATE:** anything touching an organization that already holds seats on a
  retired plan — repricing, converting, refunding, proration. `work_plan.md` §6
  (money on a live system). An agent records the situation and stops.

`core` is the plan every existing seat sits on (membership IS the Core seat,
D19.3, and `seats.py`'s `CORE_PLAN_SLUG`). **It stays active and stays the seat
sign-in allocates** — the flat plan is a *price* change to the thing already
being assigned, not a second seat vocabulary. Introducing a parallel slug and
then having to decide which one a member "really" holds is exactly the
second-implementation defect CLAUDE.md §5 forbids.

So concretely: **`core` is repriced to ₹500 and renamed for display to
"Metorite" ; every `center` / `addon` / `bundle` row is deactivated.** One
sellable row, one seat slug, no new vocabulary.

---

## 5. Centers — withdrawn from the surface, kept in the tree

| Thing | Fate under D49 |
|---|---|
| The **"Centers" nav section** | **Deleted.** Its two non-Center panes (Projects, CRM) move to **Apps** |
| `/centers/<slug>` **landing pages** | Kept, routable, unlinked. `preview` |
| `lib/centers.ts` **registry** | Kept verbatim. Still feeds the Center landing pages and `HREF_FEATURES` |
| `center.*` **feature rows** (migration 140) | Kept, granted as before. Nothing is revoked |
| **Center packages** in the Console catalog | Deactivated (§4.4) |
| `department_centers.md` | Stays ACTIVE as the *design* record; gains a banner saying the surface is withdrawn. WS-13/14/15/16 are **parked**, not cancelled |
| `?center=<slug>` **scoping** on `/projects` | Kept. It is a filter, not a Center — the directive removes the concept as a *destination*, and a URL parameter nobody navigates to costs nothing |

**Why kept rather than deleted.** D22 put the Center roster on the record and
D12's slice grants are built on `group:<slug>` — the same slugs. Deleting the
registry would take the group vocabulary with it and break the Projects grant
model, which is live. The concept leaves the *surface*; it stays the *scoping
primitive*. That distinction is the whole of this section.

---

## 6. Seats a customer admin can actually drive

### 6.1 The four moves, and what already exists

| Move | Today | Gap |
|---|---|---|
| **Invite** a person into the org | `POST /admin/members` → `invited` row (`routes/admin/members.py:147`) | Does not touch seats |
| **Assign** a seat | `POST /seats/assign` → Console `seat_admin` door (`routes/seats.py`) | Built; reachable only from `/settings/billing`, which is not in the nav |
| **Release** a seat | `POST /seats/release` | Same |
| **See who is unseated** | — | **Missing.** `GET /me/members` returns `{email, role, status}` and its docstring records the per-member seat summary as DEFERRED |

So the directive's first three bullets are mostly *wiring*, and the fourth is a
real read that does not exist.

### 6.2 The surface: Organisation, five tabs

WS-17 EM-T3d added the fifth tab, **Email**, on 2026-10-02. The correction note below dates
from the four-tab surface, and it stays as a record.

⚠️ **Corrected 2026-08-26.** This section said *three* tabs and named three. The shipped surface has **four** — `OrganizationAdmin.tsx`'s own header reads *"Four tabs, one surface"* and the strip renders **Members & roles · Seat assignments · Branding · Requests**. The Requests tab (people who signed in and found no account — `colleague_onboarding.md` §6) landed with LS-6 and was never written back here, which is R4's failure mode exactly: the spec that calls itself the authority describing three quarters of what exists.

`/settings/organization` becomes the one admin destination for the org, with
tabs:

1. **Members & roles** — today's `/settings/members`, unchanged in behaviour.
   Since task 7049 (2026-12-29) a roster row holds no danger act. Suspend, Remove, Revoke
   invite and Delete permanently are in the closed "Danger zone", the last section of the
   person page (`MemberDangerZone.tsx`). Delete permanently shows only after a removal.
   Fence: `memberDangerZone.live.test.tsx`.
   `/settings/members` redirects here so existing links and the member-detail
   route `/settings/members/[email]` keep working.
2. **Seat assignments** — new. One row per org member, each showing
   **Seated** or **Unassigned**, with Assign / Release. Above the rows, the three
   counts from `GET /me/seats`, rendered verbatim.
3. **Branding** — today's `/settings/organization` page (logo, display name).
4. **Requests** — people who signed in and found no account. The badge is the
   point: an admin is supposed to learn that a colleague is locked out without
   being told. Until it existed this screen only showed people an admin had
   already thought of.
5. **Email** — the Microsoft 365 pre-approval link, and seven counts of the
   connected mailboxes. An admin sees the counts and never the mail (D-EM-4).
   `email_app_master_plan.md` §10.4.3, subsection EM-T3d, owns this tab.

A sixth tab, **Usage**, is SPEC ONLY. §12 owns it (D273, task 6237).

**Unassigned is a first-class state, not an absence.** A member whose seat was
released stays on the roster, stays `active`, and shows as *Unassigned* with an
enabled Assign control. That is the directive's second bullet and the reason the
seat tab reads the **gateway's** member roster (every member of the org) rather
than only the Console's seat rows (only members who have ever held one).

### 6.3 Invite assigns no seat

**Changed 2026-12-01 (task 4255).** The invite dialog has no seat checkbox and
sends no seat assign. Membership holds the Core seat, and the Console refuses an
assign or a release of it with 400. The Console gives the Core seat at the first
sign-in of the member. The Billing page also offers no assign and no release for
the Core plan. It keeps both for each other plan.

Fences: `inviteSeat.test.ts` and `billing/lib/coreSeatOffers.test.ts`.

### 6.4 The read that has to exist

`GET /me/members` grows `seats: string[]` per member — the live seat plan slugs
that member holds, from one additional store read over `seat_assignment` with
`released_at IS NULL`, joined in memory rather than as an N+1 per member.

Empty array = **Unassigned**. That is the whole of the new vocabulary.

---

## 7. Operator parity

`workbench/operator_console` already assigns and releases by email
(`/api/operator/seats`, `/api/operator/seats/release`, driving the Console's
operator door). What it cannot do is *see who is unseated* — the same gap as
§6.4, one door up.

So: the operator customer page gains the same roster, from the operator-side
read, with the same Seated / Unassigned vocabulary and the same two controls.
An operator can then do for a customer exactly what the customer's own admin
can, which is the directive's third bullet.

**Inviting a member into a customer's org stays customer-side.** An operator
seating somebody who is not a member is refused Console-side already (no
identity, no membership); we are not adding a door that creates people inside a
customer's organization. That would be an outward write into a customer's
directory with no customer in the loop.

---

## 8. A navigation that never lies

Three defects, all of them the same shape — *the UI answering a question before
it has the answer*:

### 8.1 The full-then-shrink flash

`visibleSections(null)` returns **every** pane while access is unresolved
(`nav.ts`), and both the sidebar and the mobile drawer pass `null` while
`accessLoading`. So the first paint after every sign-in shows the complete
application and then removes most of it. That is the reported "sometimes all the
apps appear, sometimes they don't": it is not intermittent, it is a race — you
see the full list exactly as long as `/api/auth/me` takes to answer.

**The rule:** an unresolved viewer gets a **skeleton**, never a guess. Nav is
rendered from a resolved answer or from placeholder rows of the right shape; it
is never rendered from "assume everything".

### 8.2 A transient failure reads as signed out

`fetchAccess()` maps *every* failure — a 502, an abort, a dropped connection, a
gateway restart — to `NO_ACCESS`, and `AccessProvider` re-fetches every 120 s.
So one blip on a long-lived tab empties the sidebar and the member concludes
they were signed out. They were not.

**The rule:** distinguish **authoritative** from **transient**. A 401/403 is the
server saying *no*, and clears the access. Anything else — network error, 5xx,
timeout — **keeps the last good answer** and marks the access stale. The sidebar
does not change; a quiet indicator can, later.

### 8.3 The home grid ignores access entirely

`src/app/page.tsx` maps `NAV_SECTIONS` with no filter at all, so the landing page
lists every pane to every member regardless of grants. Same registry, same
filter, or it is a second answer to one question.

### 8.4 The contract

> Every navigation surface renders `visibleSections(features, isAdmin)` over the
> one registry. There is exactly one filter, it takes launch status and access
> together, and its answer for an unresolved viewer is "not yet", never
> "everything".

Fence: `nav.test.ts` + `accessProvider.test.ts` (§9 LS-4/LS-5).

**Extended 2026-10-05 by WS-44 (D89).** The shell adds four surfaces that read this one filter: the launcher, the command bar, My Day and the avatar menu. `navigation_shell.md` §5 owns them. They change WHERE a live pane renders, and never WHETHER it is live. The count in §2 stays the fence.

---

## 9. Tickets

Every ticket is **AGENT-SAFE** unless marked otherwise.

### LS-1 · The launch registry — **AGENT-SAFE** · ✅ BUILT 2026-08-24

Add `launch: "live" | "preview"` to `NavPane`. Restructure `NAV_SECTIONS` into
Personal Center / Apps / AI Studio / Admin per §2. Delete the `centers` section;
move Projects and CRM into Apps. Rename "Your access" → "My Access" and the
"Studio" section → "AI Studio".

**Done when:** `nav.test.ts` asserts all four of these.

- (a) The live set is exactly §2's **sixteen** `(section, href)` pairs (2026-12-12,
  after the Company map went live).
- (b) Every pane carries an explicit `launch`.
- (c) No section is named "Centers".
- (d) `visibleSections` drops `preview` panes when the preview flag is off, and
  restores them when it is on.

⚠️ **This clause has been wrong twice, both times by one number.** It read
"eight" until 2026-08-26. D54 added the Calendar pane on the day LS-1 was
written. Somebody updated §2's table to nine and left this line alone. Change
the count here, in §2's table, and in `nav.test.ts` together.

### LS-2 · One filter, three surfaces — **AGENT-SAFE** · ✅ BUILT 2026-08-24

`Sidebar`, `AppShell`'s mobile drawer and `app/page.tsx` all render
`visibleSections(...)`; the home page stops mapping `NAV_SECTIONS` directly.

**Done when:** a grep for `NAV_SECTIONS` outside `nav.ts`, `accessReport.ts` and
tests returns nothing, and a test asserts the home page and the sidebar produce
the same pane set for one access payload.

### LS-3 · Launch status in the access report — **AGENT-SAFE** · ✅ BUILT 2026-08-24

`paneReport()` gains a `not-launched` status so `/access` distinguishes it from
`denied`.

**Done when:** `accessReport.test.ts` covers a preview pane held by a member who
*does* hold its feature, and the reason sentence says it is not available yet.

### LS-4 · No full-then-shrink flash — **AGENT-SAFE** · ✅ BUILT 2026-08-24

`visibleSections(null, …)` returns `[]`. The sidebar and drawer render skeleton
rows while unresolved.

**Done when:** `nav.test.ts` pins `visibleSections(null).length === 0`, and a
component test asserts the sidebar renders no real nav links before access
resolves.

### LS-5 · Transient failure keeps the last good access — **AGENT-SAFE** · ✅ BUILT 2026-08-24

`fetchAccess` returns a discriminated result (`ok` / `unauthorized` /
`unavailable`). `AccessProvider` clears on `unauthorized` and keeps the previous
value on `unavailable`.

**Done when:** `accessProvider.test.ts` asserts a 503 after a successful resolve
leaves `access.features` unchanged, and a 401 empties it.

### LS-6 · Organisation tabs — **AGENT-SAFE** · ✅ BUILT 2026-08-24

§6.2. Extract the members admin into a component, add the tab strip, move
branding to its own tab, redirect `/settings/members`.

**Done when:** `/settings/organization` renders three tabs; `/settings/members`
redirects; `/settings/members/[email]` still resolves.

### LS-7 · Per-member seat state — **AGENT-SAFE** · ✅ BUILT 2026-08-24

§6.4: `MemberView.seats: list[str]`, one extra store read, no N+1. The BFF and
the seat tab render Seated / Unassigned from it.

**Done when:** a Console test asserts a released member comes back with `seats:
[]` and a seated one with `["core"]`, both from one roster call; `R8` — run
against a real Postgres.

### LS-8 · Invite assigns a seat — **WITHDRAWN 2026-12-01** (task 4255)

Built 2026-08-24, then withdrawn. §6.3 now says that the invite assigns no seat.

**Done when:** `inviteSeat.test.ts` shows that a good invite names the member
and that a failed invite claims no member.

### LS-9 · Operator roster — **AGENT-SAFE** · ✅ BUILT 2026-08-24

§7.

**Done when:** the operator customer page lists members with seat state and both
controls act on the Console's operator door.

### LS-10 · Flat plan in the catalog — **AGENT-SAFE** (the data half) · ✅ BUILT 2026-08-24

§4.4's expand-only half: reprice `core` to ₹500, retitle it for display,
deactivate every `center` / `addon` / `bundle` row.

**Done when:** the migration replays clean twice, `GET /billing/catalog` returns
exactly one active row, and a test pins that the checkout refuses a deactivated
slug.

### LS-11 · Existing seats on retired plans — **OWNER-GATE**

§4.4. An agent reports what is held and stops.

### ORG-USAGE-1 to ORG-USAGE-4 · The usage report — **AGENT-SAFE** · 📐 SPEC ONLY

§12.8 holds the four slices, with their done-when items and fences.

---

## 10. Verification commands

```bash
# Frontend — the whole gate
cd workbench/control_plane && npx tsc --noEmit && npx vitest run

# The fences this spec introduces, by name
cd workbench/control_plane && npx vitest run src/lib/nav.test.ts \
    src/lib/accessReport.test.ts src/components/accessProvider.test.ts

# Console-side seat + catalog work (R8 — needs a real Postgres)
uv run pytest tests/unit/test_customer_console_sql.py \
              tests/unit/test_customer_console_seats.py -q

# The gateway seat proxy's posture fence
uv run pytest tests/unit/test_seat_admin_proxy_route.py -q

# Operator console
cd workbench/operator_console && npx tsc --noEmit && npx vitest run
```

⚠️ Never run `tests/unit/` as a bare directory (CLAUDE.md §6) — name the files.

The commands of the usage report are in §12.10.

---

## 11. Owner gates, restated so they are refused by name

1. **LS-11** — anything touching an organization that already holds seats on a
   plan D49 retires: repricing, converting, refunding, proration.
2. **Setting a live price on a live system** — `work_plan.md` §6, unchanged by
   this spec. Seeding an *inactive* catalog row is data; charging somebody is not.
3. **Flipping `NEXT_PUBLIC_SHOW_PREVIEW_APPS` on a deployed box** — a release
   act (CLAUDE.md §4).
4. **Promoting a `preview` app to `live`** — it is the decision "this is finished
   enough to sell", which is the owner's, and the registry edit is trivial once
   it is taken. ⚠️ **Two things hold before an agent proposes a promotion
   (D89).** The app's spec carries its "Shell manifest" section (R9).
   `src/lib/shell/seams.test.ts` names no debt for the app. An app that still
   mounts its own palette, bell, rail or ⌘K listener is not ready to sell.
5. **Each flip of `MEMBER_USAGE_ORGS`** — §12.7 and §12.11. Q-USAGE-4 asks the
   owner about the order of the flips.

---

## 12. The usage report — ORG-USAGE (D273)

**Status: 🟢 ORG-USAGE-1 is on `main`, and `MEMBER_USAGE_ORGS` is `*` since
2026-12-13 16:12 UTC (owner answer 9de972db). 🟢 ORG-USAGE-3a is on `main`
(PR 4598, task 6261): the own read, the page, the link and the notice line.
🔵 ORG-USAGE-3b is on `main` (PR 4696, task 6313): the visit stamp.**

**🟢 ORG-USAGE-2a is on `main` (PR 4710, task 6260):
migration 790, the index. 🟢 ORG-USAGE-2b is on `main` (PR 4752, task 6260):
the range. 🟢 ORG-USAGE-2c is on `main` (PR 4755, task 6260): the CSV route and
its BFF route. 🟡 ORG-USAGE-2d is BUILT on branch `usage-2d-picker` (task
6260): the two date inputs and Download CSV on the tab.**

**🔵 ORG-USAGE-4a is on `main` (PR 4783, task 6262): the weekly card in My Day,
dark until a box lists `org_usage`. 🟡 4b BUILT on branch
`usage-4b-url-range` (task 6262): the tab reads the week of the link. 🟡 4c
BUILT on branch `usage-4c-card-wrap` (task 6262): the row wraps its why line in
full and shows no time (owner option B, 2026-12-23).**

Written on 2026-12-12 and verified against code on 2026-12-12, at `origin/main`
`b29e18ae20`. Metorite task 6237. Owner decision **D273**. The slices are
board tasks 6259 to 6262 and 6313 (§12.8). Re-verify each anchor at dispatch.

⚠️ **The owner turned the flag on before the notice existed.** Q-USAGE-4
recommended that the flip for a customer waits until ORG-USAGE-3 is live. The owner set
`*` for each org on 2026-12-13, so admins read the counts before members could
read the notice. ORG-USAGE-3a closes that gap. Because the flag is `*`, the page
and the link go live with the release that takes the merge.

### 12.1 The owner's words

```text
"In the organization app, I want to be able to generate a report of how many queries and how much AI everybody in a particular organization is using. This is so that admins can understand the usage levels of all the people within their organization for an entire day or week and be able to know how many people are actually using the app at what level. They can reprimand people who are not using the platform."
"yes, build the usage report with your recommendations"
```

The owner accepted six recommendations on the same day. D273 records them. In
short:

1. Company admins see the report. Managers do not.
2. The report shows numbers only, for each person: days active, questions asked,
   AI used, apps used and last active.
3. An admin can sort by any column, and one filter shows the members who were
   not active this week. The report gives no score and no league table.
4. Each person sees their own numbers, with the line "Admins can see your usage
   counts, never your messages."
5. AI shows in credits. The rupee value shows only on the company total.
6. D273 amends D192.5 (ALN-Q5) for usage counts only. It builds on D66(b).

### 12.2 Scope and non-goals

**In scope:**

1. A sixth tab of Organisation, **Usage**. It shows one row for each member, with
   five counts over a window (ORG-USAGE-1).
2. Any date range, and a CSV file of the same table (ORG-USAGE-2).
3. The member's own numbers, the notice line, and a record of the last visit
   (ORG-USAGE-3).
4. A weekly summary card for admins on My Day (ORG-USAGE-4).

**Non-goals.** Nobody builds these from this section.

- **No content.** The report never shows a message text, a chat title, a tool
  text, a task title or a file name.
- **No score and no rank.** No overall score, no rank number, no rank column,
  no league table, and no colour or badge for a low or a high person. A
  sortable table is the only order. The report has one filter: "Not active this
  week" shows the members with 0 days active, in the order of the table. The
  owner accepted that filter on 2026-12-12, in the recommendation of D273
  ("It has a company total and a 'not active this week' filter").
- **No member-to-member view.** A member sees only their own row (D12).
- **No manager view** (D273 point 1).
- **No unit below a day.** No hour, no minute, no time online and no idle time.
- **No new grant word.** §12.4 uses a capability that exists.
- **No control.** The report blocks nothing and caps nothing. A cap rests on an
  identity that H-73 has not fixed.
- **No message to a member** about their usage. Reach (D103) is not used.
- **No change to the Billing page.** Q-USAGE-1 holds the question about its
  table of spend for each person.

### 12.3 What each column counts

**The window.** A day is a calendar day in India (`store.RANGE_TZ`,
`customer_console/store.py:1798`). The operator ranges use the same rule, and
`test_customer_console_usage_range.py` fences it. The start day and the end day
are both inside. ORG-USAGE-1 reads the last 7 days, today included. ORG-USAGE-2
adds any range up to `USAGE_MAX_DAYS` (365, `store.py:1793`). A longer range
gets 422. The gateway never clamps it.

**The rows.** The rows are the roster that the Members tab reads
(`routes/admin/members.py:202`), with each status but `removed`. So a member
with no activity gets a row of zeros, and that row is the reason for the
report. An `invited` or a `suspended` member gets a row with the status beside
the name, under the rows of the `active` members. The company line, the filter
and the empty notice count only the `active` members (one set of people on one
screen). The two tabs always list the same people.

| Column | What it counts | Source |
|---|---|---|
| Questions asked | Member turns in the window: `role = 'user'`, the member as `author_email` in any case, `created_at` in the window, and `member_typed IS NOT FALSE` | `chat_message`, under FORCE RLS (`generated/04_policies.sql:200`) |
| Days active | The India days in the window with one or more questions asked, or with one or more tasks that the member made by hand (`pm_tasks.created_by`, `source = 'manual'`). A copy of a recurring task is no hand act: `pm_tasks.recurrence_copy` marks it, and the read leaves it out | `chat_message`, `pm_tasks` |
| AI used | The credits that the Console attributed to the member in the window. Refusal rows do not count (`refusal_reason IS NULL`). It includes AI work that runs for the member in the background, such as the sorting of their mail (`decide_features.ask`, its `member` argument). So a member can show credits with 0 days active, and the footnote says so | `usage_event`, through `store.usage_by_member` (`store.py:1533`) |
| Apps used | The number of distinct apps in which the member acted: `chat` for a question, `projects` for a task made by hand, and `studio` for a `build` step of a user tool (`user_tool_runs.member_email`, `phase = 'build'`). The names show on hover | `chat_message`, `pm_tasks`, `user_tool_runs` (FORCE RLS, `506_user_tool_runs.sql`) |
| Last active | The India day (`YYYY-MM-DD`, never a time) of the latest question or task made by hand in the last 90 days. The 90-day bound keeps the read bounded by the org and a window. From ORG-USAGE-3, also `app_user.last_active_at`. "Not in 90 days" when there is none | `chat_message`, `pm_tasks`, `app_user` |

**The company line.** One line above the table gives the totals: "N of M
members used the app this week", the questions of those M members, and the
credits of the whole company with their rupee value. M counts the `active`
members of the roster. N counts the `active` members with one or more days
active in the window. The line does not say "active", so it never reads like
the status count of the Members tab. The rupee value uses `RUPEES_PER_CREDIT`
(`settings/billing/lib/billing.ts:30`). It shows only on this line (D273
point 5).

**The rest line.** Credits with no member (`store.UNATTRIBUTED_ACTIVITY`) and
credits of a person who is not on the roster show as one line under the table.
So the AI column adds up to the company total.

#### Why each rule is what it is

- **`member_typed IS NOT FALSE`, and not `IS TRUE`.** Migration 337 says that
  only TRUE counts, for the member's words (D-PZ-37). The report counts turns,
  and that is a different question. A WhatsApp turn arrives through
  `_write_turn` (`whatsapp_channel/bot_run.py:822`). It saves through
  `_upsert_messages` with no mark, so each WhatsApp turn is NULL. Each row from
  before migration 337 is NULL too. FALSE marks a tap, such as a pill, a choice
  or a card action. A tap is not a question.
- **No `whatsapp_bot_messages` on top.** The WhatsApp turns of a member are in
  `chat_message` already. A second source would count them twice.
- **`created_at`, and not `timestamp_ms`.** The server writes `created_at`
  (`02_chat_history.sql:34`). The client can send `timestamp_ms`. The index of
  ORG-USAGE-2 keys on `created_at` for the same reason.
- **No `agent_run` in days active.** `agent_run.user_id` names the member that a
  run acts for. A watch or a bot run (`run_as`) acts on a day when the member did
  nothing.
- **No `agent_run.agent_name` in apps used.** An agent is not an app, and this
  spec adds no map from one to the other.
- **No `usage_event.module_slug` in apps used.** Background AI work names the
  member too (`align/verdict.py:716`, `crm_sync/note_labels.py:657`). So a
  `module_slug` can name an app that the member never opened. Apps used counts
  only an act of the member.
- **Only a `build` step of a user tool.** A build starts from the chat of the
  member. A `run` step can be part of a run that acts for the member, as with
  `agent_run` above.
- **No visits in days active.** ORG-USAGE-3 keeps only the latest visit, and not
  one for each day. So a visit can never feed a count of days. Days active means
  the same thing before and after ORG-USAGE-3.

**Measured by the planner on 2026-12-12, not read from the tree.** 612 member
rows of `chat_message` in production have `member_typed` NULL.
`app_user.last_login_at` and `app_user.last_active_at` are NULL for all 58
members of production. ORG-USAGE-1 measures both facts again before it ships.
The tree agrees on one point: no code writes either column (grep on 2026-12-12).
`members.py:224` only reads `last_login_at`.

**A deleted chat removes its rows.** `chat_message` cascades from
`chat_session` (`02_chat_history.sql:25`). So a past count can go down. The tab
says so in a footnote.

### 12.4 Who may read it: `admin:audit:read`

The report is for admins only. The gate is the capability `admin:audit:read`,
which exists today.

- **It exists.** It is in the closed list `CAPABILITIES`
  (`packages/acb_auth/acb_auth/permissions.py:167`). So the report mints no grant word
  (`user_management_contract.md` §3).
- **Admins hold it, and managers do not.** Migration 130 gives it to `admin`
  (`130_org_access_control.sql:202`). So does `provision_org_roles`
  (`200_provision_org_roles_tenancy.sql:101`), and each later rewrite keeps it
  (413 anchors on it). `owner` holds `*`. The `manager` role lists
  `admin:members:read` and not this one (`130_org_access_control.sql:221`,
  `200_provision_org_roles_tenancy.sql:121`).
- **Its meaning fits.** It is the right to read the record of what members did.
  A usage count is that record.
- **It widens nothing.** No route checks it today (grep on 2026-12-12).

**Rejected.** `admin:members:read` is the floor of the admin package
(`require_admin_user`, `routes/admin/_common.py:132`) and the `is_admin` of
`/auth/me` (`routes/admin/me.py:388`). Managers hold it. `admin:settings:manage`
and `admin:members:manage` are write verbs.

**What follows from the choice:**

- The tab reads `access.capabilities` (`me.py:384`), and not `access.is_admin`.
  A manager still opens Organisation, and sees no Usage tab.
- The gateway route declares `require_admin_user` and
  `require_permission("admin:audit:read")`. It refuses before it calls the
  Console.
- The 403 fences use a manager, and not only a plain member.

### 12.5 Privacy rules

1. **Counts only.** The read SQL selects counts, sums and the latest time. It
   never selects `content`, `reasoning`, `tool_events`, `custom_events`,
   `agent_state` or `progress_lines` of `chat_message`. It never selects a title,
   a description or a body of any table. It never selects `usage_event.model` or
   `usage_event.tier` (D66).
2. **The tenant comes from the session.** The gateway reads through the
   `get_db()` seam under FORCE RLS. No parameter names an org. The Console takes
   the org from the acting member, as `_billing_member_context` does today.
3. **The member's own read names no person.** It takes the member from the
   session (`user_management_contract.md` R3 and R11). A parameter that names
   another email changes nothing.
4. **No mark on a person.** No colour, badge or label marks a person as low or
   high. The table opens sorted by name.
5. **The CSV holds the table and nothing more.**
6. **The AI number is as recorded.** The Console attributes a call by
   `X-CC-Member`, which the caller names (`store.py:1446`, H-73). The report
   shows the number and decides nothing with it.

### 12.6 Where each part lives

| Part | Home | Anchor |
|---|---|---|
| The admin read | A new module of the admin package, `GET /admin/usage/members` | `apps/services/gateway/gateway/routes/admin/` |
| The AI numbers | `store.usage_by_member`, extended. It gets no twin | `customer_console/store.py:1533` |
| The Console door | `/registry/usage/members`, with an optional window | `customer_console/main.py:13758` |
| The browser read | The admin BFF catch-all, with no new route file | `workbench/control_plane/src/app/api/admin/[...path]/route.ts` |
| The tab | `UsageTab.tsx` beside `SeatsTab.tsx`. `ORG_TABS` gains `usage` | `settings/organization/lib/orgTab.ts:12`, `OrganizationAdmin.tsx:614` |
| The member's own view | `/settings/usage`, a link in the You group of the account menu | `lib/shell/shellNav.ts` (`USAGE_LINK`), `lib/useMyUsage.ts` |
| The weekly card | A feed-only provider of My Day, `gated`, with `permission = "admin:audit:read"` | `routes/shell/feed.py` (`register` of `org_usage`), and the `Provider` dataclass in `routes/shell/needs.py` |

The member's view adds no sidebar entry. So the live set of §2 does not change,
and `nav.test.ts` keeps its count. The card joins the shell through the feed
registry. It adds no bell and no palette (R9, D89).

### 12.7 The flag

`MEMBER_USAGE_ORGS` is a `*_ORGS` field of `Settings`, as `AGENTS_VIEW_ORGS`
is (`routes/projects/agent_summary.py:303`). It holds the org ids where the
report is on. It is empty by default, and `*` means each org. A reload applies
a change with no restart (`docs/flag_reload.md`). Every slice reads it. When the
flag does not hold the org:

- Each read of the gateway answers 404. That includes
  `GET /admin/usage/status`, the check that the tab asks on load. The check
  has the gates of the report and runs no SQL. The report read runs only when
  an admin opens the tab, or on Refresh.
- The tab, the account link and the card do not draw. The web app draws each
  part only on a 200 answer of its read. A 404 or a fault draws nothing, so the
  web app fails closed.
- The visit writer of ORG-USAGE-3 writes nothing.

The flip is **OWNER-GATE** (`enforcement-flip`). Q-USAGE-4 asks the owner about
the order of the flips.

### 12.8 Slices

Every slice builds **AGENT-SAFE**, and each one ships dark. Each UI slice
follows `DESIGN_SYSTEM.md` §9 to §11: one read, one stated interaction, and a
look at each state. Take each migration number at build time (R1). Never write
it here.

| Slice | Rung | Tier | Demo | Task |
|---|---|---|---|---|
| ORG-USAGE-1 | 1 | HIGH: it reads the tenant data of every member under an admin grant | An admin opens Organisation, then Usage, and sorts by Questions to find the least active member this week | 6259 |
| ORG-USAGE-2 | 2 | HIGH: a migration on `chat_message`, and the range rules of the Console door | An admin picks 1 to 30 November, downloads the CSV and opens it in Excel | 6260 |
| ORG-USAGE-3a | 3 | HIGH: a member read under FORCE RLS, and a window on a Console door | A member opens Your usage and sees their own counts and the notice line | 6261 |
| ORG-USAGE-3b | 3 | HIGH: a tenancy write | Two loads on one India day give one write of the visit stamp | 6313 |
| ORG-USAGE-4 | 4 | STANDARD | On Monday the My Day of an admin shows the totals of last week, with a link to the tab | 6262 |

#### ORG-USAGE-1 · The Usage tab, one week — **AGENT-SAFE** · 🟢 LIVE, flag `*` since 2026-12-13

**As built (2026-12-13, branch `org-usage-1`, task 6259).** The gateway read is
`routes/admin/usage.py`. The flag reader is `_common.member_usage_allowed`. The
Console door takes `UsageMembersRequest`, and `usage_by_member` takes
`every_member`. `console_resolve.billing_read_on_console` sends a `window` to
that door, and from ORG-USAGE-3a to the activity door too.

The tab is `UsageTab.tsx`, with `lib/usageTable.ts` and
`lib/useUsageReport.ts`. The browser reads through `/api/admin/[...path]`, so
the slice adds no BFF file. The choices that the text below did not record:

- The last-active read looks back 90 days (fix round 1, §12.3), so the org and
  that window bound it too. Item (l) reads the plan of both statements.
- On load, the page asks `GET /admin/usage/status`, a check with the gates of
  the report and no SQL. The tab draws on its 200. The report read runs when
  the tab opens, and on Refresh (fix round 1). Chat parity exempts the check
  as a `health` probe.
- One set of people (fix round 1): the company line, the filter and the empty
  notice count the members with status `active`. Invited and suspended rows
  show under them, muted, and in no count. The line says "used the app".
- On a phone, each member is one stacked row, with the sort as pills that a
  screen reader names "Sort by".
- A copy of a recurring task is no hand act (fix round 2).
  `recurrence.spawn_successor` keeps the series creator as `created_by` and
  stamps `now()`. So it marks each copy with `pm_tasks.recurrence_copy`, and
  the read leaves a marked row out (task 6272, migration 794). The mark
  survives "Stop repeating" and a delete of the first row. The read also
  leaves out a task that is newer than its live rule, for a copy that the
  old gateway made with no mark. The migration marked each old copy that its
  rule or its `successor_id` activity still names. An old copy with neither
  trace still counts.
- A task that no person made by hand is no hand act (task 6270). A
  dispatched run (`run_agent`) and a sandbox call stamp `agent`, through
  `core.acting_task_source`. So the report does not count these tasks.
  These writers call it:
  - POST /projects/tasks, the intake, and the My Tasks capture and steps.
  - The reminder promote, the My Day task and the plan apply.
  - The WhatsApp capture, and the notes approve, approve-all and dispatch.
- Known limit: a workflow agent node, `POST /agent/run/async` and a Studio
  run with no viewer send no run marker. The gateway reads their call as the
  member's call, so their tasks still stamp `manual`. Task 6423 adds a
  trusted run marker for them.
- A meeting action item that `auto_dispatch` files stamps `automation`. A
  member who approves or dispatches an item makes a `manual` task. An
  automation, an import and a server capture stamp their own source. The
  fence `tests/unit/test_task_source_writers.py` lists each writer of
  `pm_tasks`. Old rows keep `manual`, because no backfill ran.
- Not excluded, and why: a task that the chat makes in a member's own turn is
  the member's request, so it still counts.
- A first read can fail with a fault other than 401, 403 or 404. Then the
  tab stays, with the words of the fault and Try again (fix round 2).
- The chip "Members" counts the rows of the set (M). The invited and suspended
  rows sit apart under their own count.
- A failed refresh over a report on screen keeps the report, with the error
  above it. A 401, a 403 or a 404 takes the tab away. The error state of item
  (j) is this failed refresh, or the failed first read above.
- The usage report is the 17th caller of `console_resolve`
  (`test_console_dependency_boundary.py`), with three names only.

**The interaction.** An admin opens Organisation and picks Usage. They see the
counts of each member for the last 7 days. A click on a column header sorts by
that column, and a second click turns the order round.

What it builds:

1. **The Console.** The door `/registry/usage/members` takes an optional `start`
   and `end`, as India days. With no window, it answers as before, over 30 days.
   `BillingReadRequest` refuses each extra field (`main.py:9023`), so the door
   gets its own request model. `usage_by_member` gets a keyword that reads every
   member, with no `SPEND_PAGE_SIZE` cut. The Billing page keeps its page of 100.
2. **The gateway.** `GET /admin/usage/members` reads the roster and the counts of
   §12.3 in one tenant session. Then it calls the Console door and joins the two
   answers by email. It answers the rows, the company line and the rest line.
3. **The web app.** The BFF route, the Usage tab, the sortable table, the company
   line and the footnote. The page asks the read once on load, and draws the tab
   only on a 200 answer (§12.7).
4. **Chat parity.** The new browser read gets its decision in
   `acb_skills/chat_parity.py`. That is a DEBT row in wave P-8 with the `admin`
   ceiling raised by one, or a read tool that covers it.

**Done when:**

- (a) An admin of org A gets one row for each roster member, zeros included, for
  the last 7 India days.
- (b) A manager gets 403, and so does a plain member. The Console gets no call.
- (c) An org that `MEMBER_USAGE_ORGS` does not hold gets 404.
- (d) A TRUE row and a NULL row count as questions. A FALSE row does not. A row of
  org B never counts.
- (e) No SQL of the read selects a column that §12.5 rule 1 names.
- (f) The Console door keeps a call of day 8 out of the window. It returns all 101
  members of a test org. With no window, it answers as before.
- (g) The credits of the rows plus the rest line equal the company total. The
  rupee value shows only on the company line.
- (h) The tab draws only for a holder of `admin:audit:read`, in an org that the
  flag holds. `ORG_TABS` holds `usage`, so `?tab=usage` opens the tab.
- (i) If the Console does not answer, the AI column reads "Not available". The
  counts of the gateway still show.
- (j) The captures show the tab in light and dark mode, at compact density, under
  a changed accent, and beside the Seats tab. They show four states: loading,
  error, Console out, and an org with no activity.
- (k) The `owner` role gets 200. The owner holds `*`
  (`130_org_access_control.sql:189`), so the test proves that `has()` honours the
  wildcard. A read of org A never shows a row or a count of org B. The test runs
  as the app role under FORCE RLS.
- (l) A test reads the plan of the `chat_message` window read with `EXPLAIN`, as
  the app role. The scan of `chat_message` carries the `created_at` window and
  the org. ORG-USAGE-2a (migration 790) adds the index on `organization_id` and
  `created_at`, and `test_org_usage_index_r8.py` reads that plan. So the cost
  is bounded by the org and the `created_at` window. `MEMBER_USAGE_ORGS` is `*`
  since 2026-12-13 (owner answer 9de972db).
- (m) The join on email is lower-cased. A test proves that a mixed-case
  `author_email` matches the roster row.
- (n) The Console door takes the org from the session and the acting member, as
  `_billing_member_context` does. A body that names `org_slug` gets 400 or 422.
- (o) Advisory. Before the flip, a person measures again on production the
  member rows of `chat_message` with `member_typed` NULL, and the NULL
  `app_user.last_active_at`.

**Fences (R7):**

- `tests/unit/test_org_usage_r8.py` (new, R8). It runs as the app role under
  FORCE RLS and seeds two orgs. It pins (a), (b), (d), (g), (k), (l) and (m).
  The 403 cases use a manager and a member.
- `tests/unit/test_org_usage_sql.py` (new). It reads the SQL of the read module
  and fails on each column that §12.5 rule 1 names, in the shape of
  `TestNoModelReachesTheCustomer`. It pins (e).
- `tests/unit/test_customer_console_usage_range.py` (extended, R8),
  `TestTheMemberDoorWindow`. It pins (f) and (n) on the door, under a deployment
  key. `tests/unit/test_customer_console_spend_reads.py` (extended, hermetic)
  pins the body of the door and the page cut. The check of the `model` column
  stays green. `tests/unit/test_customer_console_billing_reads.py` (R8) still
  pins that the door with no window answers what its twin answers.
- (o) has no fence. It is advisory (R7).
- `src/app/settings/organization/lib/orgTab.test.ts` (extended) and a new
  `usageTable.test.ts`. They pin (h), the sort, the absence of a rank column,
  and the rupee value on the company line only.
- `tests/unit/test_chat_parity.py`. It pins point 4.

#### ORG-USAGE-2 · Any date range, and a CSV — **AGENT-SAFE** · 🟢 2a LIVE, 🔵 2b and 2c MERGED (on `main`), 🟡 2d BUILT

**The interaction.** An admin picks a start day and an end day on the Usage tab.
The table reads that range. Download gives a CSV file of the same table.

What it builds:

1. **The range.** Two dates on the tab. A range longer than `USAGE_MAX_DAYS`
   gets 422 with the reason, and so does an end before the start. The gateway
   never clamps a range.
2. **The CSV.** A BFF route streams the file, so the browser never goes to the
   gateway (`user_management_contract.md` R1). The file holds the columns of the
   table and the company line, and nothing more. The file name holds the two
   dates. Its chat parity decision is EXEMPT, kind `download`.
3. **The index.** One migration, with its number taken at build time. It adds an
   index on `chat_message` for the read of §12.3, keyed on `organization_id` and
   `created_at`. It follows `684_pm_notifications_task_idx.sql`: CONCURRENTLY,
   no BEGIN, the repair of an INVALID index, and expand only (R6). Its
   conditions stay leakproof, so the app role can use it under FORCE RLS
   (`docs/rls_and_indexes.md`).

**Done when:**

- (a) A range of 1 to 30 November returns the counts of those 30 days only. A call
  at 23:30 India time on 30 November is inside. A call at 00:10 on 1 December is
  outside.
- (b) A range of 366 days gets 422. An end before the start gets 422.
- (c) The CSV holds the same rows and numbers as the table, and no column outside
  §12.3.
- (d) The plan of the report query, read as the app role, uses the new index.
- (e) The migration runs twice with no error.

**Fences (R7):**

- `tests/unit/test_org_usage_r8.py` (extended). It pins (a), (b) and (c).
- `tests/unit/test_org_usage_index_r8.py` (new, R8). It reads the plan as the
  app role, and pins (d) and (e). It finds the migration by its content, never
  by its number.
- `tests/unit/test_customer_console_usage_range.py` (extended). It pins the
  India edges on the Console door.
- `bash scripts/premerge.sh`. It checks the migration number at merge (R1).

**As built: ORG-USAGE-2b (2026-12-22, branch `usage-2b-range`, task 6260).**
`GET /admin/usage/members` takes the optional query parameters `start` and
`end`. They are ISO dates, India days, and both are inside. With neither, the
route reads the last 7 days, as before. `requested_window` in `usage.py` holds
the rules of the Console's `_usage_window`:

- Only one of the two dates gets 422. The Console reads a start with no end as
  "to today", but the report always names both days.
- An end before the start gets 422, and so does a span over `USAGE_MAX_DAYS`
  (365). The gateway never clamps a range.
- An end after today is allowed, as the Console door allows it. Those days
  count zero.
- A start before 2000-01-01 gets 422 (`RANGE_FIRST_DAY`), and so does an end
  more than `USAGE_MAX_DAYS` after today. Without these bounds, `9999-12-31`
  overflows the cut and `0001-01-01` makes a time that Postgres refuses. So
  each was a 500. The Console door has no bound, so it takes each range that
  passes here.

Each refusal comes after the gates and before any session or Console call.
`range_window` makes the one India cut, and the 7-day default uses it too. The
answer's `window.days` is the real span. The credits check compares the
Console's `windowDays` with the real span, so an answer of another span shows
no credits.

`GET /auth/me/usage` and both status checks do not change.
`last_active` keeps its own 90-day read. The chat parity row of the route is a
DEBT row by verb and path, so the new parameters need no parity change.
Fences: `test_org_usage_r8.py` pins (a) and (b), and `test_org_usage_sql.py`
pins the helper, its edges and `USAGE_MAX_DAYS` equal to the Console's.

**As built: ORG-USAGE-2c (the CSV) (2026-12-22, branch `usage-2c-csv`, task
6260).** `GET /admin/usage/members.csv` is the CSV form of the report. It
follows the `.csv` path of the Projects and CRM exports. The JSON route and
the CSV route both call `_report` in `usage.py`, so they read the same rows.
They have the same gates, the same `start` and `end`, and the same 422s.

- The columns are `CSV_HEADINGS`: the six headings of `USAGE_COLUMNS`, in the
  order of the tab. A hermetic test holds the two equal.
- Member is the name, else the email. An invited or a suspended member has
  the status after the name. In an English locale, the lines come in the
  default order of the tab for Latin letters with accents. The same is true
  for Ŀ and for the letters of `_LETTER_FOLD` (Ł, Ø, Đ, Ð, Ħ, Æ, Œ and the
  dotless ı). The dotless ı sorts after each i, as ICU sorts it.
- A non-Latin script, digits, punctuation, or a browser in another locale can
  sort in another order. For example, Danish and Swedish sort Ø and Æ after z.
- Apps used is the count. Last active is the ISO India day, or "Not in 90
  days". AI used is the credits as the JSON gives them.
- A credit that the Console did not give is an empty cell, never 0.
- The rest line comes under the rows, only when the tab shows one. The
  company line comes last, so the AI column adds up to it. Its first cell
  holds "N of M members used the app" and the rupee value. No other line
  holds a rupee value. The rupee value rounds as the tab rounds it, with no
  grouping commas (task 6482). `RUPEES_PER_CREDIT` in `usage.py` equals the web
  app's rate, and a hermetic test holds the two equal.
- The file goes through `gateway.csv_export`, the one CSV writer. It is
  UTF-8 with a BOM, as the two exports are. A cell that starts with `=`, `+`,
  `-`, `@`, a tab or a CR gets a leading `'`.
- The file name is `usage-<start>-to-<end>.csv`. `csv_export.attachment_headers`
  builds the header. It reads the whole name with `fullmatch`, and it refuses
  any other character, a final newline too.

The BFF route is `src/app/api/admin/usage/members.csv/route.ts`. The
catch-all decodes the body as text, so it would lose the BOM and the file
name. The route forwards `start` and `end` only. It relays the status, the
type, the file name and the bytes, and it sets `Cache-Control: no-store`.

`usageTable.ts` names the path as `USAGE_CSV_URL`. Its chat parity decision
is EXEMPT, kind `download`. The tab gets no Download button in this slice,
because a new control waits for the owner's preview.

Fences: `test_org_usage_r8.py` pins (c), and `test_org_usage_sql.py` pins
the render. The BFF fences are `route.test.ts` beside the route and
`src/lib/export.test.ts`.

**As built: ORG-USAGE-2d, the tab (2026-12-22, branch `usage-2d-picker`,
task 6260).** The tab gets a Start day and an End day, the shared `Input`
with `type="date"`. It gets "Last 7 days" and Download CSV. The catch-all
`/api/admin/[...path]` already forwards the query string, so the JSON read
needs no BFF change. The audit asked for these decisions. The owner approves
or changes them at the preview.

- **The default range.** The tab opens on the last 7 India days, today
  included, and that first read sends no dates.
- **The heading.** The default keeps "Usage this week". A chosen range shows
  its two days and its length, for example "1 Nov 2025 to 30 Nov 2025 · 30 days".
- **The other words.** For a chosen range, "this week" in the line, the filter
  and the notices becomes "in these N days".
- **An end in the future.** Each input has a max of today in India, and the
  client check refuses a later end.
- **Both dates or neither.** The tab sends both dates or none. "Last 7 days"
  goes back to the default, and it shows only away from the default.
- **Invalid input.** The client checks first, with the rules of
  `requested_window`. The reason shows under the inputs in `text-destructive`,
  no request goes out, and the last good table stays.
- **A 422 of the server.** The hook keeps the table on screen and shows the
  `detail` of the answer under the inputs.
- **Download.** It saves the range in the inputs through `saveCsv`, with the
  name that the server chose. The tab turns it off while the range is invalid.
- **Fix round 1.** Refresh and Try again read the range of the last request.
  So a retry after a fault brings all parts of the tab back to one range. The
  tab reads today at each use, so a tab open past midnight takes the new day.
- **Fix round 2.** A day that is still being typed, such as the year `0002`,
  shows no reason. A good range reads after 500 ms of quiet, or on blur.
- **Fix round 3.** The reason of a bad range waits for the same quiet time,
  a blur or Download. A good value clears it at once.

The rules live in `lib/usageTable.ts`: `usageReportUrl`, `checkUsageRange`,
`editRange` and `downloadUsageCsv`. Chat parity: the JSON read keeps its DEBT
row, and Download is the sender of the EXEMPT row of `members.csv`. Fences:
`usageTable.test.ts`, `usageTab.test.tsx`, `lib/useUsageReport.test.ts` and
`lib/rangeSender.test.ts`, with the mutations recorded in each test header. The own page `/settings/usage` shares no part of the tab, so
it gets no picker.

#### ORG-USAGE-3 · Each member's own numbers, and the notice — **AGENT-SAFE** · 🟢 3a LIVE, 🟡 3b BUILT

**As built: ORG-USAGE-3a (2026-12-13, branch `org-usage-3-mt-6df5e526`, task
6261).** It builds items 1 and 2 below, and done-when items (a), (c) and (d).
Items 3 and 4, and done-when items (b) and (e), are ORG-USAGE-3b (task 6313).
Nothing in 3a writes. The choices that the text below did not record:

- The own read is `GET /auth/me/usage`, on `me_router`, in
  `routes/admin/usage.py`. The other self reads of the gateway live under
  `/auth/me`. The browser reads it through `src/app/api/me/usage/route.ts`.
- One reader serves both routes. `_read_counts` runs the four statements of
  ORG-USAGE-1, and each statement takes `:member`. NULL reads every member for
  the report. The session email reads only that member for the own read.
- The `self` scope of the Console answered 30 days only. So the activity door
  (`/registry/usage/activity`) takes an optional `start` and `end`
  (`UsageActivityRequest`), as the per-member door does. The own read sends
  `scope = self` and the 7 days. With no window, the door answers as before.
- The AI number reads "Not available" for a fault, another window, an answer
  that echoes another member, or a full page of 100 rows.
- A caller whose access is not active gets 403 and no Console call, as in
  `my_integrations`. A removed or a suspended member gets that 403.
- The link is in the You group, after My access. The retired Settings area
  (`useSettingsArea.ts`, AROH-11c) lists nothing.
- **The menu asks a check, not the own read** (fix round 1). Item 2 below
  says the link shows on a 200 of the own read. The link shows on a 200 of
  `GET /auth/me/usage/status` instead. The check has the gates of the own
  read: the flag and active access. It runs no SQL and makes no Console
  call, as `GET /admin/usage/status` does. The own read runs only when the
  member opens the page. `lib/useMyUsage.ts` holds both reads, and the menu
  keeps the answer of the check fresh for 5 minutes in each tab.
- The page gives a 401 and a 403 of the own read their own words. "Not on
  for your company" is the words of a 404 only.
- Chat parity: `GET /api/me/usage` is a DEBT row of wave P-8, in the app
  `admin`, beside the admin read of the same counts. The `admin` ceiling goes
  from 13 to 14, and no task pays it yet. It is not in `settings`, because
  three fences pin the `settings` ceiling at 0. The check
  `GET /api/me/usage/status` is EXEMPT as a `health` probe.
- **Cost.** A load of the shell costs the check only, with no SQL. An open of
  the page runs the four statements, the build count and one Console call.
  The member is fixed in the SQL. But `chat_message` has an index on
  `organization_id` only, until the index of ORG-USAGE-2. So each of the two
  statements on `chat_message` reads each row of the org, and then filters
  the member and the window.

**Fences of 3a:** `test_org_usage_self_r8.py` (R8) pins (a) and (c).
`test_org_usage_sql.py` pins the one reader, the gates and the `self` scope.
`test_customer_console_usage_range.py` (`TestTheSelfDoorWindow`, R8) pins the
window of the activity door. `shellNav.test.ts` pins the link and its
condition. `src/app/settings/usage/myUsage.test.tsx` pins (d).
`test_chat_parity.py` pins the DEBT row.

`test_org_usage_sql.py` and `test_org_usage_self_r8.py` pin that the check
runs no SQL.

**As built: ORG-USAGE-3b (2026-12-21, branch `usage-3b-last-active`, task
6313).** It builds items 3 and 4 below, and done-when items (b) and (e). No
migration. The choices that the text below did not record:

- `me._stamp_visit` runs the write last in `get_me`, inside the one
  `_tenant_session()` block, in a savepoint. A fault gives the log line
  `auth.me.visit_stamp_failed` and never changes the answer of `/auth/me`.
- The write also needs active access and `status = 'active'` on the row. A
  suspended member reads `/auth/me` and gets no stamp.
- An agent path gets no stamp, because the member did not visit (§12.3). The
  three paths are a signed agent call (`user.agent`), a sandbox call
  (`user.sandbox`) and a dispatched Projects run (`user.run_agent`).
- ⚠️ **A known limit.** A workflow agent node and a WhatsApp bot run carry no
  marker at the gateway. Their read of `/auth/me` looks the same as a page
  load of the member. So a scheduled workflow whose agent checks rights can
  still stamp the member it runs for, once each day. A fix needs a visit
  marker that only the browser path sends. That is a follow-up for the owner
  to order.
- The India day of the guard is `me.VISIT_TZ`, and a fence holds it equal to
  `usage.REPORT_TZ`.
- `LAST_ACTIVE_SQL` gets a third half, the stamp, with the org bound, the
  member key and the 90-day bound. The stamp never counts as a day active.

**Fences of 3b:** `test_org_usage_self_r8.py` (R8) pins (b), (e) and the
flag and the agent skips. Mutations M6 (no day guard), M7 (no `agent` skip)
and M8 (no `run_agent` skip) each turn a test red.
`test_org_usage_sql.py` pins the shape of the write, the one call site and
the flag check before the statement.


**The interaction.** A member opens the account menu and picks Your usage. They
see their own counts for the last 7 days, and the line "Admins can see your
usage counts, never your messages."

What it builds:

1. **The own read.** `GET /me/usage` answers the row of the member, or 404 when
   the flag does not hold the org. It takes the member from the session. The AI number comes from the `self`
   scope of the Console (`UsageReadRequest`, `main.py:9033`), so no door can name
   a colleague.
2. **The page.** `/settings/usage` shows the five counts and the notice line. The
   account menu shows the link "Your usage" only on a 200 answer of the own read.
   The new browser read gets its chat parity decision, as in ORG-USAGE-1.
3. **The visit writer.** On the authenticated `/auth/me` read, one guarded
   `UPDATE` sets `app_user.last_active_at`. Its `WHERE` clause matches no row
   when the stamp falls on today in India already. So a member gets one write
   each day at most. The write goes through the tenant session seam. It adds no
   connection site and no Redis key. `org_membership.last_active_at`
   (`159_control_plane.sql:91`) stays as it is, because the identity cutover
   (D120) owns that table.
4. **Last active.** The admin report takes the later of the last act and
   `app_user.last_active_at`.

**Done when:**

- (a) A member gets only their own row. A query parameter or a body that names
  another email changes nothing.
- (b) Two loads on one India day give one write. A load on the next day gives a
  second write. A write in org A never touches a row of org B.
- (c) An org that the flag does not hold gets no link, a 404 on the read, and no
  write.
- (d) A test pins the exact text of the notice line.
- (e) The admin report shows the stamp as last active when the stamp is the
  latest.

**Fences (R7):**

- `tests/unit/test_org_usage_self_r8.py` (new, R8). It runs as the app role under
  FORCE RLS, with two orgs. It pins (a), (b), (c) and (e).
- `src/lib/shell/shellNav.test.ts` (extended). It pins the link and its
  condition.
- A page test of `/settings/usage`. It pins (d).
- `tests/unit/test_chat_parity.py`. It pins the decision of item 2.
- `tests/unit/test_tenant_coverage.py`. It stays green, because the slice adds
  no table.

#### ORG-USAGE-4 · A weekly summary card for admins — **AGENT-SAFE** · 🔵 4a MERGED (on `main`), 🟡 4b BUILT on branch usage-4b-url-range, 🟡 4c BUILT on branch usage-4c-card-wrap

**The interaction.** On Monday an admin opens My Day and sees one card with the
totals of last week. A tap opens the Usage tab on that week.

What it builds:

1. A feed-only provider of My Day. It is `gated`, with
   `permission = "admin:audit:read"`, and `MY_DAY_PROVIDERS` names its source id.
2. The card covers Monday to Sunday of last week. It shows "N of M members
   used the app", the questions, and the credits with their rupee value. It
   names no member.
3. The tap opens `/settings/organization?tab=usage` on that week.

**The parts of the card (ORG-USAGE-4a, task 6262):**

| Part | Value |
|---|---|
| Source id | `org_usage`, in `MY_DAY_PROVIDERS` |
| Kind | `usage_week`. `BASE` is 23, and the group is For your information |
| Features | `("chat",)`, the feature that each member of the shell holds |
| `admin` | `True`, so the card needs the admin floor `admin:members:read` too |
| `permission` | `admin:audit:read` |
| `app` | `organization`. The card draws as Organisation, with its icon |
| `REACH_CLASS` | `none`, so the card sends no mail and no push. The group `fyi` keeps it out of the brief, because `plan.brief_items` takes only Now and Needs you |
| Signal id | `org:usage:<Monday of last week>`, so a dismiss holds for that week |
| Link | `/settings/organization?tab=usage&start=<Monday>&end=<Sunday>` |
| Expires | 00:00 on Tuesday, India time |

The provider reads the report through `usage.company_report`, which calls
`_report`. It reads only the company line: the members, the members who
used the app, the questions and the credits. The `rupees` fact is the exact
value of the credits times `RUPEES_PER_CREDIT`, with no cut. With no credits
from the Console, the card shows no rupees. The clock is the feed's one
clock, `needs._now`.

**The text (fix rounds 1 and 2, and ORG-USAGE-4c).** The title is "N of M
members used the app last week". The why line puts the credits first. An
example is "12.8 credits (₹127.50) · 12 questions · 14 to 20 Dec". With no
credits, the line is "12 questions · 14 to 20 Dec. No credit total from
billing".

The owner chose option B on 2026-12-23 (task 6262): two lines, and the full
line always shows. A clamp at two lines still cut the date on a phone, so the
row wraps the meta line in full, with no clamp (fix round 1). The line has a
fixed template of about 100 letters, so a row takes 3 lines at 360 to 390 px.
The row shows no time, because the signal time is 00:00 on Monday and tells an
admin nothing. Every other kind keeps its one-line cut and its time.

**As built: ORG-USAGE-4c (2026-12-23, branch `usage-4c-card-wrap`, task 6262).**
The client kind registry `FEED_KIND_ROWS` (`lib/shell/feed.ts`) holds the row
hints, beside `FEED_KIND_LABELS`. It marks `usage_week` with `whyLines: "all"`
and `showTime: false`. `feedKindRow` gives the defaults for each other kind.
`cardTime` gives no time for `showTime: false`, so the card and the row both
draw none. The row of `FeedCard` draws `whitespace-normal break-words` for
`whyLines: "all"`, with no clamp, and `truncate` for each other kind. The feed
contract and the gateway do not change. Fence: `lib/shell/feedKindRow.test.ts`.

The numbers of the line are those of the Usage tab. `usage.usage_credits_text`
writes `formatCredits(Number(credits))` of `billing.ts`. `usage.usage_rupees_text`
writes `formatRupees(credits * 10)`, on the product of two doubles, as the
browser computes it. Both cut the shortest text of the double, with a tie
away from zero, as ICU does. The whole part takes `number_system.group`.

A negative total reads "-₹15.00", as Intl writes it. A Console value of NaN
or infinity gives no credit total (task 6482). That holds for the card, the
tab, the CSV and the member's own page.

The card waits 1.0 s at most for the Console (`USAGE_CONSOLE_LIMIT_S`). Past
it, the line has no credit total, and the source still reads `ok`. The tab
and the CSV keep the 5.0 s of the door.

`cache.features_hash` holds the `MEMBER_USAGE_ORGS` gate of the org while
`org_usage` is listed. So an org that leaves the flag drops a stored card.

The card ships dark. `org_usage` joins `MY_DAY_PROVIDERS` only by a flip
(`enforcement-flip`), after the measure of `my_day_feed.md` §5.9 item 7.

**The link carries the week, and the tab reads it later.** The card writes
`start` and `end` into the link. Slice ORG-USAGE-4b reads them, so the tap
opens the Usage tab on that week.

**As built: ORG-USAGE-4b (2026-12-23, branch `usage-4b-url-range`, task 6262).**

- `usageRangeFromSearch` (`lib/usageTable.ts`) gives a range only for two real
  days, with `start` on or before `end`. Each other query gives the default 7
  days, with no error text.
- The first report read takes that range. No read of the default goes first.
- A new range in the query reads again while the page is open. It also drops
  the dates that the admin typed.
- A query with no good range does not change a report that was read.
- "Last 7 days" reads the default, and the URL stays as it is.
- The server can refuse the range of a link with a 422. With no report on
  screen, the tab then reads the default 7 days and shows the reason. Try
  again after a failed first read does the same (task 6574).
- A linked range can end after today. The date inputs still take no day after
  today in India (task 6574).
- A query that drops its range keeps the sort and the filter (task 6574).
- Each read of a link drops the typed dates, also of the same link (task 6574).
- A clock behind the server takes the end day of the last default report as
  today (task 6574).
- Fence: `lib/usageRangeFromSearch.test.ts`.

**Done when:**

- (a) A holder of `admin:audit:read` gets the card on Monday, in India time. A
  manager and a member never get it.
- (b) The text of the card holds no member name and no email.
- (c) An org that the flag does not hold gets no card.
- (d) The link holds Monday to Sunday of last week, and the report reads that
  same week.
- (e) Tuesday to Sunday, in India time, give no card, and the source reads
  `ok`. Sunday 19:00 UTC is Monday 00:30 in India, so the card shows.

**Fences (R7):**

- `tests/unit/test_shell_feed.py` and `tests/unit/test_shell_feed_r8.py`
  (extended). They pin (a), (c) and the one registry.
- `tests/unit/test_org_usage_card.py` (new). It pins (a) to (e).

### 12.9 Open questions for the owner

| Id | Question | Recommended |
|---|---|---|
| Q-USAGE-1 | The Billing page shows the credits of each person to a holder of `admin:members:read` (`routes/billing.py:240`), and managers hold it. Keep it, or move it to `admin:audit:read`? | Move it, so one rule decides who sees the numbers of each person |
| Q-USAGE-2 | For an org with staff in the EU or in Germany, does the flip wait for a staff notice and a works agreement, as `people_intelligence.md` §7 asks for tiers B and S? | Yes. The first customers are in India. In India, the DPDP Act binds the FLIP and not the build: the org states the purpose, and gives each member the notice, before the flip |
| Q-USAGE-3 | A day is a day in India, so an org outside India sees India days. Keep that? | Keep it until an org setting for the time zone exists |
| Q-USAGE-4 | For a customer org, does the flip wait until ORG-USAGE-3 is live, so each member can read the notice before an admin reads the counts? | Yes. Our own org can turn on at ORG-USAGE-1, for the demo |

None of the four blocks the build of ORG-USAGE-1.

### 12.10 Verification commands

```bash
# R8 needs a database. Without one, the R8 files SKIP and the run reads green.
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"

# ORG-USAGE-1
uv run pytest tests/unit/test_org_usage_r8.py tests/unit/test_org_usage_sql.py \
    tests/unit/test_customer_console_spend_reads.py \
    tests/unit/test_customer_console_usage_range.py \
    tests/unit/test_customer_console_billing_reads.py tests/unit/test_chat_parity.py -q
cd workbench/control_plane && npx tsc --noEmit && npx vitest run \
    src/app/settings/organization/lib/orgTab.test.ts \
    src/app/settings/organization/lib/usageTable.test.ts \
    src/lib/shell/seams.test.ts

# ORG-USAGE-2
uv run pytest tests/unit/test_org_usage_index_r8.py \
    tests/unit/test_customer_console_usage_range.py -q
bash scripts/premerge.sh

# ORG-USAGE-3
uv run pytest tests/unit/test_org_usage_self_r8.py tests/unit/test_org_usage_sql.py \
    tests/unit/test_customer_console_usage_range.py tests/unit/test_chat_parity.py \
    tests/unit/test_tenant_coverage.py -q
cd workbench/control_plane && npx vitest run src/lib/shell/shellNav.test.ts \
    src/lib/useMyUsage.test.ts src/app/settings/usage/myUsage.test.tsx \
    src/app/api/me/usage/route.test.ts

# ORG-USAGE-4
uv run pytest tests/unit/test_shell_feed.py tests/unit/test_shell_feed_r8.py \
    tests/unit/test_org_usage_card.py tests/unit/test_reach_plan.py \
    tests/unit/test_my_day_prefs.py tests/unit/test_feed_fold_fingerprint.py \
    tests/unit/test_brief_run.py -q
cd workbench/control_plane && npx vitest run src/lib/shell/feed.test.ts \
    src/lib/shell/feedApps.test.ts

# Each slice
uv run ruff check . && uv run python scripts/affected_tests.py --run
```

### 12.11 Gates

- **AGENT-SAFE:** the build of each slice, its tests and its migration file.
- **OWNER-GATE:** each flip of `MEMBER_USAGE_ORGS` (`enforcement-flip`). Read
  `.claude/OWNER_GRANTS.md` first (CLAUDE.md §3a). Q-USAGE-2 and Q-USAGE-4 can
  add a condition to a flip.
