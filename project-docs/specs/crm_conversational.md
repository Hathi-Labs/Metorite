# CRM-M — The CRM you talk to: say it, see it, keep it

**Status: ACTIVE, 2026-11-02. CRM-M1 PR 1 is merged (2026-11-04, migration 341). CRM-M2a is built (2026-11-08, in review): the CRM route manifest and its ratchet. CRM-M2b is built (2026-11-07, in review): the chat edits a record field, completes a task and sets a due date. CRM-M3a is built and ships dark behind `CRM_PIPELINES_ORGS` (2026-11-07, no migration). CRM-M4a is built and ships dark behind the same flag (2026-11-08, migration 386). Task 1570 is built (2026-11-21, in review, no migration, no flag). A member purge deletes the member's private CRM saved views, and a shared view stays (D175.5). CRM-M2e is partly built (2026-11-25, task 3951, in review, no migration, no flag): the chat adds and changes a stage, a lead status and a lost reason, and resets the Zoho order. Task 3994 builds the rest of CRM-M2e (2026-11-27, in review, no migration, no flag). The chat deletes a stage, a lead status and a lost reason, and sets the stage order. Each shows one card first. The owner allowed a DELETE and a PUT on a fixed list of paths only (answer 47891971, 2026-11-26). These three routes log no Change history row. Task 3952 is built (2026-11-29, in review, no migration, no flag). In a CRM in Native mode, the chat adds, changes and retires a field. It adds, renames and deletes a section, and sets the order of a form. It reads the lead conversion map and changes one cell of it. Each write shows one card first. These routes log no Change history row. Task 3956 (P-3f) is built (2026-11-30, in review, no migration, no flag). The chat reads, adds, changes and removes a business rule. It reads, saves, changes and deletes a saved view, and reads the weekly digests. Each write shows one card first, and a held chat drops the four writes. A rule comes only from the member's own words (the CRM-Q33 guard). Task 3957 (P-3g) is built (2026-11-30, in review, no migration, no flag). The chat deletes a record, reads and changes a record of a custom module, and adds and removes a contact of a deal. Each write shows one card first, and a held chat drops the four writes. The delete card names the activities and links that go. It says that a Zoho twin stays in Zoho, because no engine sends a delete to Zoho now. These routes log no Change history row. Task 3958 (P-3h) is built (2026-12-01, in review, no migration, no flag). The chat reads the Zoho connection, the sync status and the sync health. It starts a sync and holds one module of the sync, each on one card. A held chat drops both writes. By the owner answer e060acd8, the org-admin tool `disconnect_integration` disconnects Zoho, and the Zoho stage import is class X. Task 3959 (P-3i) is built (2026-12-01, in review, no migration, no flag). The chat reads the cutover preview, the cutover status, the settings and the record counts. It renames one record type of a Native CRM on one card, and a held chat drops the rename. The cutover start, the switch, the reset and the settings change are class X: an admin does them in CRM settings, and the CRM chat debt is 0. Task 3954 (P-3) is built (2026-11-25, in review, no migration, no flag): the chat reads, previews, uses, dismisses and undoes a field map suggestion, and reads and starts the AI analysis. That pays the suggestion rows of CRM-M2i, the re-run of CRM-M2k and the analysis read of CRM-M2l. CRM-M4b is built (2026-12-11, task 2045, in review, no migration). CRM-M3b is built and ships dark behind `CRM_PIPELINES_ORGS` (2026-11-09, migration 513, task 2041, repair round 3 in review). Task 3971 is built (2026-11-29, in review, no migration, no flag): those four writes log a Change history row. CRM-M3c (task 2042) is built and ships dark behind `CRM_STAGE_EDIT_ORGS` (2026-12-11, in review, no migration). An admin edits the stages of each pipeline in Settings and in the chat. Task 4102 is built with it (no flag).**

**Task 5568 (CRM-M10-UX-1b2, built 2026-12-11, in review, no migration, dark behind `CRM_FORM_RETRY_ORGS`).** A CRM admin runs a failed form answer again from the Results tab. The same flag holds task 5567 (the words of the bell and the banners of FX-7 to FX-11) and part 1 of task 6096 (the public page sends a post again after a 503). **OWNER-GATE:** the owner flips the flag after a preview. See "UX-1b2" under CRM-M10.

**Task 5900 (CRM-M10 WF-4, slice LP-1, built 2026-12-10, in review, migration 690, dark behind `CRM_FORM_LANDING_ORGS`).** A form can be a landing page, and a person makes one by talking to Mira. The draft saves with no card, and the open editor shows it. **LP-2 is built (2026-12-11, client only, no migration):** the Page card of the editor adds, edits, moves and removes the parts of a page. **LP-3 is built (2026-12-11, migration 702, dark behind the same flag):** a page shows up to three pictures, from the Page card or from a photo in the chat. See "WF-4 build notes".

**Task 6090 (CRM-M10 WF-3b, built 2026-12-11, in review, HIGH, no migration, dark behind `CRM_FORM_STUDIO_ORGS`).** A click on the page of the form editor opens the settings of that part. The frame of the editor gets `allow-same-origin` and no other right. With the flag off, the frame has no right, as before. See "WF-3b build notes" under CRM-M10.

**Task 5906 (CRM-M10 WF-6b, built 2026-12-11, in review, no migration, dark behind `CRM_FORM_STUDIO_ORGS`).** A form that Mira makes shows in the chat as a picture of its page, with Open. The card `formPreview` holds the form id only. It draws the preview page in the `PageFrame` of the editor, with `sandbox=""`. With the flag off, the tool draws no card and answers the same bytes. See "WF-6b build notes" under CRM-M10.

**Task 6092 (CRM-M10 WF-3c, the server, the chat and the screen built 2026-12-11, in review, migration 715, dark behind `CRM_FORM_DRAFT_ORGS`).** A live form keeps a draft that no visitor sees. Update makes it live, and "Go back" brings an old version back as a draft. **OWNER-GATE:** the merge adds the eighteenth listed write of the CRM agent, and the owner flips the flag. See "WF-3c build notes" under CRM-M10.

**Task 6093 (CRM-M10 WF-3d, built 2026-12-11, in review, HIGH, no migration, dark behind `CRM_FORM_KIT_ORGS`).** A form can ask a choose-many question and a rating, and it can show a question only for one earlier answer. The server decides which question shows. **OWNER-GATE:** the owner flips the flag, after the release is final. See "WF-3d build notes" under CRM-M10.

**Task 6094 (CRM-M10 WF-3e, both parts built 2026-12-11, in review, HIGH, no migration, dark behind `CRM_FORM_KIT_ORGS`).** A form can show a picture beside its questions, in the sixth look. Its questions can stand in one line, or show one at a time. On a website, a form can open from a button or from a side tab. **OWNER-GATE:** the owner flips the flag, after the release is final. See "WF-3e build notes" under CRM-M10.

**Task 6089 (CRM-M10 WF-3a, built 2026-12-11, in review, no migration, dark behind `CRM_FORM_STUDIO_ORGS`).** The Forms tab has a start box: one sentence for Mira, six templates and a copy of a form. The editor has four steps, Design, Answers, Publish and Results, and one Publish button. With the flag off, the tab draws as before. **OWNER-GATE:** the owner flips the flag after a preview. See "WF-3, WF-5 and WF-6b: the slices" and "WF-3a build notes" under CRM-M10.

**Task 5905 (CRM-M10 WF-6a, built 2026-12-10, in review, no migration, dark behind `CRM_FORMS_ORGS`).** A person builds a web form by talking to Mira. The `crm-forms` tool pack gives the normal chat the 13 form tools. The chat makes and changes a DRAFT form with no card, except for five things that can steer the public. The publish card shows all that goes live. The open editor follows the chat, and the chat knows which form is open. **OWNER-GATE:** the merge turns the pack on in production. See "WF-6a build notes" under CRM-M10.

**Tasks 5012, 5015 (text half) and 5892 (CRM-M10-UX-2, UX-5 text half, WF-1b) are built (2026-12-10, in review, no migration, dark behind `CRM_FORMS_ORGS`).** The editor has a Results tab, and a Share tab (the old Embed tab). Share gives install steps for eight site builders and a "Send a test" dialog. The editor also has a lead pipeline picker. `GET /crm/forms/{id}/submissions?detail=1` adds the answers, the page and the counts. See "UX-2, UX-5 text half and WF-1b build notes" under CRM-M10.

**Task 5352 (CRM-M10 S10b, built 2026-12-05, in review, no migration, dark behind `CRM_FORMS_ORGS`).** The chat makes, changes, publishes, pauses, closes and deletes a web form, and gives it a new link. Each write shows one card first. The owner approves the merge of the one new `_LISTED_WRITES` entry. See "S10b build notes" under CRM-M10.

**Task 4934 (2026-12-02, built, no migration, dark behind `CRM_FORMS_ORGS`).** It built the Forms section of CRM-M10 in the CRM app: a list, an editor with a live preview, and the Embed tab. It is client only. See "The builder (UI)" under CRM-M10.

**Task 4939 (CRM-M10 S6, built 2026-12-05, in review, no migration, dark behind `CRM_FORMS_ORGS`).** It serves `/f/embed.js`, the resize of the hosted page, `GET /crm/forms/{id}/embed` and `GET /crm/forms/{id}/qr.svg`. The Embed tab shows the codes again, with "Make new code". See "S6 build notes" under CRM-M10.

**Task 4942 (CRM-M10 S9, built, dark behind `CRM_FORMS_ORGS`).** The builder now speaks the CRM-M10 contract. S2 (task 4936) serves its member routes. A browser walk on the local stack passed on 2026-12-04. The server preview waits for S3, and the embed code and QR code wait for S6.
**Task 5201 (CRM-M10 S9b, built, in review, no migration, dark behind `CRM_FORMS_ORGS`).** The builder now handles 422 `privacy_contact_required` and shows `consent_wording`. It is client only. The builder does not yet call the server preview of S3.

**Task 3953 (2026-11-25, in review, no migration, no flag).** It built the field rules of CRM-M2f and the mapping plans of CRM-M2i. The chat reads the Field map and the plan, one page at a time. It makes, approves, rejects, drafts and restores on one card.

A chat that read outside mail does not keep the approve of a plan. The member then approves the plan in the Field mapping section of the CRM settings. The preview of a plan waits.

**Task 3955 (2026-11-27, in review, no migration, no flag).** It built the open questions of CRM-M2h. The chat reads the questions, the member's own picks and the check of a sum. A CRM admin answers, dismisses or accepts a batch of best guesses on one card each. The card of a batch shows what the route applies, from its own dry run. A chat that read outside mail drops the batch. P-3e builds the last three question rows (2026-11-29, in review, no migration, no flag). The chat undoes a dismissal, clears the member's own pick and changes an answer in use, on one card each. Each path is an entry of `_LISTED_WRITES` (owner answer 47891971 on task 3994). A chat that read outside mail drops all three.

**Task 1506 (STU-O1, CRM-FORMS slice S1) is built (2026-12-02, in review, migration 607, dark behind `PUBLIC_DOOR_ORGS`).** It builds the one public door of CRM-M10, with the token table `public_doors` and the SECURITY DEFINER lookup `public_door_for_token`. The shared limiter is `acb_common.door_limiter`. The Origin check, the 16 KiB cap, the flat 404 and the rule of no cookie are in `gateway/public_door.py`. `GET /f/{token}` and `POST /f/{token}/submit` answer the flat 404 until a surface registers a handler. No CRM form uses the door yet: S2 and S3 add the form.

**Task 4936 (CRM-FORMS slice S2) is built (2026-12-04, in review, migration 612, dark behind `CRM_FORMS_ORGS`).** It builds the form store: the tables `crm_forms` and `crm_form_submissions`, and the source `form` on the four record tables. The registry of form targets is `gateway/form_targets.py`, with `lead` and `deal`. The member routes are in `routes/crm/forms.py`, and `GET /crm/mode` carries `forms`. A publish opens the form's row of `public_doors`. No post reaches a form until S3 registers the handler.

**Task 4937 (CRM-FORMS slice S3) merged (2026-12-04, PR #3609, no migration, dark behind `CRM_FORMS_ORGS` and `PUBLIC_DOOR_ORGS`).** It builds the hosted page `GET /f/{token}`, the submit route and the lead `create` of the target registry. The handler is `routes/crm/public_form.py`. The one renderer is `routes/crm/form_page.py`, and it also draws the member preview `GET /crm/forms/{id}/preview`. The lead `create` is `routes/crm/form_lead.py`.

**Task 1439 (CRM-FORMS slice S4) merged (2026-12-05, PR #3680, migration 622, dark behind `CRM_FORMS_ORGS` and `PUBLIC_DOOR_ORGS`).** It builds the consent record and the table `crm_consents`. Wording v1 is in `routes/crm/form_consent.py`, with the note "Not read by a lawyer". The page shows the notice and the box, and a form needs a `privacy_contact` to go live. It builds items 1, 2 and 6 of CRM-M11. No real person submits a form before the lawyer reads v1 (D175.4).

**Task 5348 (CRM-FORMS slice S13a) is merged (2026-12-05, PR 3865, migration 633, sends no mail).** It builds the suppression list `mail_suppressions`, the opt-out links `mail_optout_links` and the gate `gateway/mail_suppression.py`. It also builds the door kind `mail_optout` in `gateway/mail_optout.py`.

The door kind skips `PUBLIC_DOOR_ORGS` and the `CRM_FORMS_*` flags (B7). `flag_registry.py` holds `crm_forms_mail_orgs` as an owner-only flag. S13b adds its reader. See "S13 build notes".

**Task 5349 (CRM-FORMS slice S13b) is merged (2026-12-06, PR 3882, migration 644, renumbered from 636 at merge, dark behind `CRM_FORMS_MAIL_ORGS`, sends no mail).** A form has the block `confirmation_mail` with B1, B2, B8 and B9, and `POST /crm/forms/{id}/confirmation-mail/approve`. The queue table is `crm_form_mails`. `routes/crm/form_mail.py` queues one mail or one skipped row inside the savepoint of a submission, under the caps of B3 and the suppression gate. See "S13 build notes".

**Task 5350 (CRM-FORMS slice S13c) is built (2026-12-06, in review, no migration, dark behind `CRM_FORMS_MAIL_ORGS`).** The job `routes/crm/form_mail_job.py` sends each queued thank-you mail from the private mailbox of the approver, through `routes/email/transport/send.py::send_plain_as_owner`. It sends nothing while the owner's flag is empty. See "S13c build notes".

**Tasks 5891 and 5016 (CRM-FORMS slices WF-1a and CRM-M10-UX-6) are built in part (2026-12-10, in review, migration 679). It follows `CRM_FORMS_ORGS`, which is on for each organization (D266).** A form has a look and its own words for a visitor. The editor shows the page of the server for edits that are not saved. See "WF-1a and UX-6 build notes" under CRM-M10.

**Task 5897 (CRM-FORMS slice WF-2d) is built (2026-12-11, in review, no migration, dark behind `CRM_MODULES_ORGS`).** A CRM admin makes a module from the questions of a web form. See "WF-2d build notes" under CRM-M10.

**Task 5896 (CRM-FORMS slice WF-2c) is built (2026-12-11, in review, no migration, dark behind `CRM_MODULES_ORGS`).** A web form can send its answers to a module of the company. See "WF-2c build notes" under CRM-M10.

**Task 2734 (CRM-FORMS slice CRX-1b) is built (2026-12-11, in review, no migration, dark behind `CRM_MODULES_ORGS`).** A CRM admin makes a module with a dialog or from the chat. Each member adds a record, opens it, edits it and drags it on a board. The chat adds a record too. See "CRX-1b build notes" under CRM-M10.

**Task 2734 (CRM-FORMS slice CRX-1a) is merged (PR 4329, no migration, dark behind `CRM_MODULES_ORGS`).** A CRM admin makes a module of the company, and each CRM member reads and writes its records. It is server only. See "Modules, the build rows" and "CRX-1a build notes" under CRM-M10.

**Tasks 5894 and 5895 (CRM-FORMS slices WF-2a and WF-2b) are merged (2026-12-10, PR 4272, migration 685). They follow `CRM_FORMS_ORGS`, which is on for each organization (D266).** A CRM admin changes where the answers of a live form go. One dropdown question of a form can pick the pipeline, the stage and the owner of each answer. See "WF-2a and WF-2b build notes" under CRM-M10.

**Task 5015 (CRM-FORMS slice CRM-M10-UX-5, the "Connected" mark) is built (2026-12-10, in review, migration 686). It follows `CRM_FORMS_ORGS`, which is on for each organization (D266).** The Share tab says which website loaded a live form, with no new route and no beacon. It also says why a form does not show. See "UX-5 build notes" under CRM-M10.

**Task 5351 (CRM-FORMS slice S13d) is built (2026-12-10, in review, no migration, no route).** The form editor has the card "Thank-you mail": the switch, the mailbox, the text, the preview and the approval. The "No mail" note on a result row stays open. See "S13d build notes".

**Task 5014 (CRM-FORMS slice CRM-M10-UX-4) is built (2026-12-08, in review, no migration, dark behind `CRM_FORMS_ORGS`).** A CRM admin tests a saved form with `POST /crm/forms/{id}/test`, and the chat tool `crm_test_form` reaches it. The route runs the one write of a post in a savepoint, answers what it did, and rolls it back, so nothing stays. The door has no test mode. The editor button waits for CRM-M10-UX-3. See "UX-4 build notes" under CRM-M10.

**Task 5018 (CRM-FORMS slice CRM-M10-UX-8) is built (2026-12-08, in review, no migration, dark behind `CRM_FORMS_ORGS` and `CRM_FORMS_MAIL_ORGS`).** The owner of a private mailbox gets one bell row when thank-you mails wait for a reconnect (FX-47). A static fence keeps the form path free of credit, plan and lifecycle reads (FX-22, decision 5). The suspended-org rule of FX-21 and the plan banner of FX-22 wait for WS-CM and WS-PLN. See "UX-8 build notes" under CRM-M10.

**Task 5558 (CRM-FORMS slice CRM-M10-UX-1c) is built (2026-12-07, in review, no migration, dark behind `CRM_FORMS_ORGS`).** A form lead or deal gets a fallback owner when the rule members and the maker left. A CRM admin sees a bell row for a failed submission and for a form that is full today. The banners are a UI gap. See "UX-1c build notes" under CRM-M10.

**Task 5670 (CRM-FORMS slice CRM-M10-UX-7a, the server half) is built (2026-12-08, in review, no migration, dark behind `CRM_FORMS_ORGS`).** Each of the 8 form write routes writes one Change history row in the area `form`, and `GET /crm/change-history` takes `entity`. The History list of the form is task 5671, BUILT 2026-12-11 (branch `crm-form-history`, in review, dark behind `CRM_FORM_STUDIO_ORGS`). See "UX-7 build notes" under CRM-M10.

**Task 5017 (CRM-FORMS slice CRM-M10-UX-7b, the server half) is built (2026-12-10, in review, no migration, dark behind `CRM_FORMS_ORGS`).** A CRM admin deletes one submission with `DELETE /crm/forms/{id}/submissions/{id}`. The delete also takes its consent rows and its mail row (D1), and the record stays. One Change history row records it. The chat tool (D5) and the Submissions tab delete (UX-7d) wait. See "UX-7b build notes" under CRM-M10.

**Task 5569 is built (2026-12-08, in review, no migration, dark behind `CRM_FORMS_ORGS`).** When the full write of a form lead or deal fails, the minimal write now makes no second record for a twin. See "The twin of a minimal write" under the UX-1b build notes.

**Task 5557 (CRM-FORMS slice CRM-M10-UX-1b) is built (2026-12-08, in review, migration 651, dark behind `CRM_FORMS_ORGS` and `JOB_QUEUE`).** A lead or deal write that fails at the door gets the outcome `retrying` and one `crm.form_retry` job on the shared queue. The job tries the write 5 times, then sets `failed`. The admin Retry is UX-1b2 (task 5568). See "UX-1b build notes" under CRM-M10.

**Task 5011 (CRM-FORMS slice CRM-M10-UX-1a) is built (2026-12-07, in review, migration 650, dark behind `CRM_FORMS_ORGS` and `PUBLIC_DOOR_ORGS`).** For each page load, the page of a form sends one retry key, `idem`. A post whose key is already stored for its form gets the thank-you and writes nothing. So a retry never makes a second lead. See "UX-1a build notes" under CRM-M10. UX-1b, UX-1c and UX-1d keep the rest of UX-1.

**Task 5009 (CRM-FORMS slice S3b) is built (2026-12-05, in review, no migration, dark behind `CORE_EVENTS_ORGS`).** A stored post that makes or links a record emits `crm.form.submitted` after the commit, on the one workflow bus. The Trigger panel offers "CRM forms" when the org takes forms. See "S3b build notes".

The door gives one static HTML 404 page to a page read. The CRM agent fences the text of a form record, a note and a task (FX-62). Do not flip `CRM_FORMS_ORGS` for a real site before S4 and S5 merge.

**Task 4938 (CRM-FORMS slice S5 part A) is built (2026-12-04, in review, no migration, no flag).** It adds `forms_host` to the brand table, the setting `FORMS_PUBLIC_BASE_URL` and the one reader `brand.forms_base_url()`. The local stack serves the forms on its gateway port with a local session secret. Part B, the Caddy sites, is built (2026-12-04, task 4938, no migration). It cannot merge until the owner adds its `CADDY-AUTH-APPROVED` line. See "S5 build notes".

Verified against code on 2026-11-02 at `main` `930839f2e`. The research notes are the comment "Research notes, 2026-11-02" on Metorite epic #477. They were made at `fc1b5edb6`.

**CRM-SIG, customer signals (§14), is specified, and nothing is built (2026-11-09, epic task 2430).**

Every anchor below was re-read at `930839f2e`. §13 lists the few that moved.

Owner directive, 2026-11-02, in chat. Board row: **WS-CRM** (`work_plan.md` §2). Metorite: sub-epic #1429 under epic #477. This spec is slice CRM-M0 (#1430). It records **D164**, **D165** and **D166**.

D164 amends D133. D165 replaces D-CRM-3 and the owner's answer of 2026-10-12 that "everyone sees all". D166 closes D-CRM-11 for Native mode.

Where this spec and `work_plan.md` §2 disagree, the board wins. Where this spec and `crm_platform.md` or `crm_app.md` disagree on a topic named here, this spec wins. Those two specs keep their other text.

---

## 0. One paragraph

A person says what the CRM must do. The CRM shows the result. One card applies it, and one click undoes it. Most parts exist in Metorite today. They do not join up.

Chat reads nearly all of the CRM. It changes four acts on records and two of 17 setting groups. No log of settings changes exists.

This spec joins the parts in six steps. The steps are a Change history, chat parity, many pipelines with shared Phases, scopes, campaigns with forms, and a CRM that notices. The first two steps come first.

## 1. Scope and non-goals

**In scope.**

- A Change history for every CRM settings change, with Undo (CRM-M1).
- A chat tool for every CRM UI action, and a test that blocks new gaps (CRM-M2).
- Many deal pipelines and many lead pipelines, with shared Phases and an All deals board (CRM-M3 to CRM-M5).
- Scopes: Mine, My team and Everyone (CRM-M6).
- Stuck-deal cards (CRM-M7).
- Campaigns, the Apollo connection, public forms, consent and a thank-you mail (CRM-M8 to CRM-M12).
- Proposals from the AI, and automations on the one workflow engine (CRM-M13, CRM-M14).
- Customer signals: one customer card, a pre-call brief, deal risk, a renewal watch, battle cards, customer requests and repeated questions (CRM-SIG-1 to CRM-SIG-7, §14).

**Non-goals.**

- **No email sequence engine.** The non-goal at `crm_platform.md:195` stays. Apollo runs sequences. Adding a person to one asks on a card (CRM-M9).
- **No Mirror-mode creation.** A Mirror org cannot create a pipeline, a campaign or a form until it switches to Native. Phases, scopes and stuck-deal cards work in Mirror too. A Mirror org already refuses a new lead (409 `mirror_mode_create`, `routes/crm/core.py:2013`). The switch stays the owner's call for each org (D133).
- **No multi-touch attribution.** A deal keeps one source campaign.
- **No per-object permission matrix** on day one.
- **No second team list, no role tree and no third visibility mechanism** (D12).
- **No rep-editable forecast category** on a deal.
- **No cost or conversion figure from a vendor.** The vendor figures carry no method.
- **No external research** covered quoting and price books, territory rules, lead scoring or phone dialers.

## 2. What the owner decided

The owner answered in chat on 2026-11-02, after the design page. The answers are binding.

| # | Decision | Recorded as |
|---|---|---|
| 1 | The trust ladder. Own space acts at once with Undo. Larger changes climb to a lead, then an admin. | **D164**, amends D133 |
| 2 | Scopes: per org, default Everyone, companies and contacts stay open. | **D165**, replaces D-CRM-3 |
| 3 | Build order: Wave 1 (CRM-M1, CRM-M2), then Wave 2 (CRM-M3, CRM-M4, CRM-M5). | §7 of this spec |
| 4 | Many pipelines. A stage name shares one row. Win chance and warn limit move to the pipeline membership. Phase is the shared group. | **D166**, closes D-CRM-11 for Native mode |
| 5 | Defaults. Deal phases Qualify, Propose, Close, Won, Lost, On hold. Lead phases New, Contacted, Qualified, Converted, Dropped. The word is Campaign. The thank-you mail goes first from the form owner's mailbox. | §3, §8 |
| 6 | Forms (answered 2026-11-04). A public form writes through the one public door and never reads. Its submitter is "named" for one thank-you mail. Consent wording v1 waits on a lawyer before a real event. | **D174**, **D175**, §12 |

**Order of work.** Waves 3 to 6 follow in the order of §7. The owner may move Wave 3 earlier if reps get access soon, or Wave 5 earlier if an event date is close. The owner did not choose either.

## 3. The six nouns

A new sales person must learn six words in five minutes. Each word has one home. Each works the same in chat and on screen. A concept never appears under two words.

| Noun | Meaning |
|---|---|
| **Records** | Leads, contacts, companies, deals and the org's own modules. |
| **Pipelines** | The stages that one product, or one kind of campaign, moves through. |
| **Phases** | The shared groups. Every stage rolls up into one. Deals: Qualify, Propose, Close, Won, Lost, On hold. Leads: New, Contacted, Qualified, Converted, Dropped. |
| **Campaigns** | One named effort. It holds people, forms, dates, cost and results. An event is a campaign with a date and a place. |
| **Automations** | When this happens, do that. |
| **Scopes** | Mine, My team or Everyone. |

**Seven design rules.** Each slice follows them.

1. Say it, see it, keep it. Each change shows a preview before it applies.
2. Safe to try. Each change has an Undo, so people experiment.
3. Show the result. Edit a pipeline on the board and skip the settings list.
4. Power appears when needed. One pipeline shows no switcher. A second one adds it.
5. The CRM does the typing. A rep talks, and the fields fill.
6. No locked doors. A person sees what they can use. A rep sees no scope switch.
7. One home, one name.

## 4. The trust ladder (D164)

D133 says an admin approves each change that the AI proposes. D164 keeps that rule. It adds a ladder, so the size of a change sets who approves it.

| Level | Examples | What happens |
|---|---|---|
| **Own space** | My view, my board columns, my card fields, my reminders | The change acts at once, with Undo. No card. |
| **Team** | A new stage, a picklist value, a field in one pipeline | A rep's request goes to the sales lead, on one card. |
| **Company** | A new pipeline or module, a scope change, a bulk owner change | An admin or a named sales lead approves, on one card with a preview. |
| **Always asks** | A delete, a send to outside people, money, member roles | One card, each time. No rule turns this off. |

Four rules hold at every level.

1. **Every change lands in Change history** (CRM-M1), with who, when, through what, before and after. The approve, dismiss and undo of a field map suggestion, and the re-run of the AI analysis, log a row since task 3971 (2026-11-29). No Undo of the history reverses those rows. Some routes still log no row. The field rule and mapping plan writes of task 3953 log no row either. Nor do the two deletes and the stage order of task 3994, or the three question writes of P-3e. The Field studio and map writes of task 3952 log no row either. The rule and view writes of task 3956 log a row, and a chat write logs `chat` through `change_log.via_of`. The removal of a rule logs no row. The record writes of task 3957 log no row.
2. **An AI proposal never applies by itself.** It is a card in "Needs your input" (§20.17 of `crm_platform.md`, D134).
3. **A named sales lead** is a member who holds the `lead` role in an `org_group` of the sales team (`infra/postgres/138_groups_and_session_participants.sql:55`).
4. **D131 stays.** D131 governs automations that Mira runs. The ladder governs changes to the CRM's own set-up. A bulk change and a delete ask in both.

**Working default, not an owner decision.** A lead or admin who asks for a team-level change is also the approver. They confirm on one card.

### 4.1 The three routes of change

| Route | What starts it | Rule |
|---|---|---|
| **Asked** | A person says it in chat or on WhatsApp: "Add a Material picklist to deals." | The ladder in §4 sets the approver. |
| **Noticed** | The AI sees a habit and proposes to pave it (CRM-M13). | Always a card. It never applies by itself. |
| **Expires** | A change carries an end date. A campaign board and its form close when the show ends. The data stays. | The end date is part of the change. It is in Change history. |

## 5. Measured state

The code audits of 2026-11-02 found this. Each row names a slice that closes it.

| Ability | State | Evidence | Slice |
|---|---|---|---|
| Chat reads the CRM | Built. | Records, reports, notes, modules and stage age. | |
| Chat changes records | Four acts only: `create_lead`, `update_deal_status`, `log_activity`, `convert_lead`. | `apps/agents/agent-crm/agents.py` | M2 |
| Chat changes settings | 2 of 17 groups: `crm_propose_rule`, `crm_answer_question`. | `apps/agents/agent-crm/agents.py` | M2 |
| Undo of a settings change | Missing. Only the Field map keeps versions. | `infra/postgres/277_crm_mapping_plans.sql` | M1 |
| Many deal pipelines | The store holds them. Native cannot create or delete one. | `routes/crm/pipelines.py` | M3 |
| Lead pipelines | Missing. One flat list of lead statuses. | `crm_lead_statuses` | M4 |
| Rollup across pipelines | Missing. | `routes/crm/reports.py:445` reads each pipeline's own order. | M5 |
| Apollo in chat | The MCP client is built. A delegated `crm-assistant` run gets no MCP tools. | `apps/services/orchestrator/orchestrator/executor.py:5203` | M9 |
| Campaigns and lists | Missing. | | M8 |
| Public forms | Missing. No public route writes a record. | `routes/` `PUBLIC_ROUTES` in `apps/services/gateway/gateway/main.py:877` | M10 |
| Stuck deals | `max_dwell_days` colours text. `deal_quiet` is built and off. | `routes/shell/feed.py:675` | M7 |
| Who sees what | One gate: may this person open the CRM. | | M6 |

Two facts are not in the repo. The production flag values are not in the repo. So "off" in this spec means off by default. No test ran Apollo against our MCP client.

## 6. Prerequisites

Two Metorite tasks come before the slices that name them. Neither is a slice of this spec.

- **#1443, nine small defects from the 2026-11-02 audit.** Risk tier STANDARD. Item 1 comes first. The items are in §6.1. CRM-M3 and CRM-M5 wait for items 1, 5, 6 and 7. CRM-M7 waits for items 2, 3 and 4.
- **#1444, an outside MCP result carries no untrusted mark before it reaches a write.** Risk tier HIGH, "Verify first". **CRM-M9 cannot start until #1444 is closed.** The audit found no untrusted mark in `apps/services/orchestrator/orchestrator/_maf_mcp.py`. With packs off, a result reaches `crm-assistant` as text. The confirm card is then the only guard between third-party text and a CRM write. Its fence is a test that an instruction inside an MCP result cannot cause a write without its card. **BUILT, 2026-11-21:** each MCP result of a native MAF run (`_maf_mcp.py`) reaches the model inside the one untrusted frame (`chat_connected_systems.md` §3.5). Fence: `test_mcp_result_untrusted_frame.py`, which holds the write-card test.

### 6.1 The nine defects

1. A deal with no pipeline shows on no board once an org has two pipelines (`workbench/control_plane/src/app/crm/page.tsx:829`, `lib/pipelines.ts:38`).
2. A Mirror org gets no stuck-deal card (`routes/crm/aggregate.py:1152`). CRM-U14 made the stage clock known.
3. A chat task has no due date. `log_activity` sends no `due_at` (`apps/agents/agent-crm/agents.py:944`). No chat tool completes a task.
4. "My follow-up" means the creator and not the deal owner (`routes/crm/activities.py`, `_MY_DUE_SQL` at line 687).
   **BUILT, 2026-12-12 (task 6198, no migration, dark behind `CRM_FOLLOWUP_OWNER_ORGS`).** For a listed org, "my follow-up" means the owner of its record: the deal, lead, contact or organization that the row shows. `crm_activities` has no assignee column, so the record owner is the only owner. A record with no owner keeps the creator. My Day, the feed kind `crm_followup_due` and the overdue count of the CRM Home all read it. A Mirror org uses the same rule, because the Zoho sync writes `owner_email`. With the flag off, the SQL is the same as before. Fence: `test_crm_followup_owner_r8.py`. **OWNER-GATE:** the flag flip.
5. A deal in a second pipeline can start outside it (`routes/crm/records.py:338`, `routes/crm/core.py:2878`).
6. The record stage menu lists every stage (`components/StatusPill.tsx:57`). A wrong pick gets a 422.
7. New deal and lead convert ignore the pipeline (`components/QuickCreateModal.tsx`, `routes/crm/pipeline.py:678`).
8. The "No next step" chip reads `next_activity` and ignores `next_step` (`lib/nextActivity.ts:69`). Someone must decide which field the chip means.
9. Stale comments say the pipeline routes do not exist (`components/PipelineSettings.tsx:34`, `components/SettingsCards.tsx:116`, `routes/crm/stage_metadata.py:608`).

All paths under `workbench/control_plane/src/app/crm/` or `apps/services/gateway/gateway/`. Re-read each anchor at dispatch.

## 7. Build order and gates

Each slice follows the D145 loop. A preview on the PC, the owner's approval, the local gate, the merge, and the daily release. A new UI action needs a chat tool (owner rule, 2026-11-01).

| Wave | Slices | Ships | Tier |
|---|---|---|---|
| 0 | CRM-U17a, CRM-U17b, #1443 | Finish what is open. | STANDARD |
| **1** | **CRM-M1, CRM-M2** | **Say it.** Change history with Undo. Chat parity. | HIGH, then STANDARD |
| **2** | **CRM-M3, CRM-M4, CRM-M5** | **See it all.** Pipelines, lead pipelines, Phases, All deals. | HIGH |
| 3 | CRM-M6, CRM-M7 | The right people. Scopes. Stuck-deal cards. | HIGH |
| 4 | CRM-M8, CRM-M9 | Bring people in. Campaigns and Apollo. | HIGH |
| 5 | CRM-M10, CRM-M11, CRM-M12 | Capture. Forms, consent, thank-you mail. | HIGH. The flag flip, the forms host and the thank-you mail are OWNER-GATE |
| 6 | CRM-M13, CRM-M14 | It learns. | STANDARD, HIGH |

**Gate labels.** AGENT-SAFE work may go to an agent. OWNER-GATE work, an agent must refuse by name (`work_plan.md` §6). HIGH is the review tier of `next-ticket.md` step 1b. HIGH keeps the full loop, even in build.

**Dependencies.** CRM-M2 waits for CRM-M1. CRM-M5 waits for CRM-M3 and CRM-M4. CRM-M9 waits for CRM-M8 and #1444. CRM-M12 waits for CRM-M10 and CRM-M11. CRM-M10 no longer waits for CRM-M8 (D246). CRM-M13 waits for CRM-M1 and CRM-M2.

**Verification commands, for every slice.**

```text
uv run python scripts/affected_tests.py --run
cd workbench/control_plane && npx tsc --noEmit && npx vitest run
bash scripts/dev_db.sh
eval "$(bash scripts/dev_db.sh --export)"
bash scripts/ci_local.sh
```

R8 binds each slice with SQL. Run the SQL against a real database. Name the exact test files in the slice's own PR. Six vitest failures are known CRLF failures. Any other failure is real.

**Fences.** A fence name below that ends in "(planned)" does not exist yet. The slice creates it. R7 binds: a rule with no fence is labelled advisory.

---

## 8. The slices

### CRM-M1. Change history (#1431) — Wave 1

**Gate.** AGENT-SAFE to build. **HIGH tier** (a migration). R5 and R6 bind. **Depends on** nothing. It comes first, because each later change needs a safe way back.

**Evidence.** Only the mapping plan keeps versions (`infra/postgres/277_crm_mapping_plans.sql`). Stages, lost reasons, fields, views and the conversion map keep no history and write no audit event.

**Build.**

- A tenant-scoped log. Each row holds who, when, through what (UI, chat, WhatsApp or AI proposal), the before value and the after value.
- Each config write goes through one seam. A second write path is a defect.
- "Change history" in CRM settings, and a chat read: "What changed last Tuesday?"
- Undo restores the earlier value and logs a new row.
- A change that cannot reverse says so before it applies.
- The trust ladder (§4) decides who approves. The approval is part of the row.

**Done when.**

1. Every config write in `routes/crm/` that the audit lists writes one log row. A test lists each such route and fails on a miss.
2. A stage rename, a lost-reason edit and a saved-view edit each appear in Change history with before and after.
3. Undo of a stage rename restores the name and adds a row. A second Undo is refused.
4. A change that cannot reverse shows "This cannot be undone" on its card before it applies.
5. The log table has FORCE row level security. A test reads it as a second org and gets zero rows (R5, R8).
6. The migration is expand/contract and takes the next free number at build time (R1, R6).

**Status.** PR 1 is merged (2026-11-04, migration 341). PR 2 is not built. Done when 1 holds for the PR 1 routes, and done when 2, 3, 5 and 6 hold. Done when 4 waits for PR 2 and the cards of CRM-M2.

**Fence.** Two test files hold this slice.

- `tests/unit/test_crm_change_history.py`. Its static part lists each write route of `routes/crm/` in one list: logged, the Undo, pending for PR 2, or out. A new route in no list fails, and so does a logged route that does not reach `change_log.log_change`. Its R8 part has `_DB_GATE` and runs the real router as the app role.
- `workbench/control_plane/src/app/crm/components/crmM1.test.ts`. It holds the section, the words of a row and the three notices.

#### The routes of CRM-M1

The table is the list of record. `test_crm_change_history.py` holds the same lists. "Undo" says whether an Undo can reverse the logged row.

| Route | PR | Area | Ladder | Undo |
|---|---|---|---|---|
| `PATCH /crm/settings`, the access rule | 1 | `access` | company | Yes. It writes the old rule. |
| `PATCH /crm/settings`, the mode | 1 | `setup` | company | No. A switch seeds or deletes the pipeline. |
| `PUT /crm/settings/labels` | 1 | `record_names` | company | Yes. It writes the old names. |
| `POST /crm/statuses/{kind}` | 1 | `deal_stage`, `lead_status` | team | Yes. It removes the stage, and refuses while records sit in it. |
| `PATCH /crm/statuses/{kind}/{id}` | 1 | `deal_stage`, `lead_status` | team | Yes. In Mirror mode only the overlay columns write. The route logs nothing when it refuses a write. |
| `POST /crm/lost-reasons` | 1 | `lost_reason` | team | Yes. It removes the reason, and refuses while a record names it. |
| `PATCH /crm/lost-reasons/{id}` | 1 | `lost_reason` | team | Yes |
| `PATCH /crm/pipelines/{id}` | 1 | `pipeline` | company | Yes. It writes the old name. |
| `POST /crm/pipelines/{id}/stages` | 1 | `pipeline_stage` | team | Yes. It takes the stage out, and refuses while a deal of the pipeline sits in it. |
| `DELETE /crm/pipelines/{id}/stages/{status_id}` | 1 | `pipeline_stage` | team | Yes. It puts the stage back at its old place. |
| `POST`, `PATCH`, `DELETE /crm/views[/{id}]` | 1 | `view` | own | Yes. A deleted view comes back with its id and its owner. |
| `POST /crm/rules`, `PATCH /crm/rules/{id}` | 1 | `rule` | team, or own for a member's rule | Yes |
| `POST /crm/rules/pending/{id}` | 1 | `rule` | team, or own | Yes. The row says `chat` or `whatsapp`. |
| Field rules, the conversion map, the field studio, the catalogue, the sync holds, the mapping plans and suggestions, the open questions | 2 | | | Pending. The row of a plan names the plan version. |
| `DELETE` of a status, a lost reason or a rule, `PUT .../order`, `POST .../order/reset` | 2 | | | Pending. A delete card says "This cannot be undone". |
| `POST /crm/import/zoho/stages` (the Zoho stage import) and `POST /crm/import/zoho` (the legacy import) | 2 | | | Pending. With `apply=true`, the import of the stages writes their names, places and win chances. The legacy import makes stages through `import_zoho.ensure_status`. PR 2 decides how each one logs. |
| The cutover (`cutover.py`) and the start over (`POST /crm/reset`) | Out | | | No. Each is one-way and keeps its own audit line. |
| Connect, disconnect, Sync now, the analysis rerun, the mapping preview, the rule hold | Out | | | They change no set-up value, or they write nothing. |
| Each record write: records, activities, deal contacts, module records, lead convert | Out | | | A record is not the set-up. |

**What no Undo reverses.** The route logs a change of the mode, and no Undo reverses it. The cutover and the start over keep their own audit lines and write no Change history row. An Undo row cannot be undone either. A person makes the change again.

#### Built as (PR 1)

- **The seam.** `routes/crm/change_log.py::log_change` is the one writer of `crm_change_log`. Each logged route calls it with the session of its own write. So a write that rolls back leaves no row. It is not `acb_audit.record`, which writes outside the transaction.
- **The table.** `crm_change_log` has the tenant `organization_id` and FORCE row level security. An index allows one Undo for each row. A trigger keeps a row fixed. Only `undone_by` changes, and only once. The CRM start over keeps the rows.
- **Undo.** `POST /crm/change-history/{id}/undo` writes the stored "before" through the write helper of the route. Each module registers the Undo of its own areas. The Undo refuses with a plain reason in six cases. The change cannot be undone, or it is undone already. The CRM mode changed since. The thing changed again since. The thing is gone or holds records. Another stage, lead status or lost reason holds the old name now (`name_taken`, fix round 2).
- **The check before an Undo.** Each Undo reads its thing `FOR UPDATE` first. Then it compares the current values with the "after" of the row, for a create too. So the Undo of a create refuses with `changed_since` when the thing changed after the create. An Undo of an admin area needs an admin now, even for the member who made the change.
- **Who reads.** An admin reads each row that is not private to another member. A member who is not an admin reads only their own changes. A private view and a member's own rule are private to that member. An Undo row has the same readers as the row it undoes, because `log_change` copies the `private_to` of that row (fix round 2).
- **A member purge.** The purge deletes the rows that are private to the member (`crm_private_changes` in `routes/admin/members._PURGE_DELETES`). So a row and its Undo go together, and the count is the number of rows that go. The org's rows that the member made stay with the address, as the audit log does. The purge also deletes the member's private saved views in the bound org (`crm_private_views`, task 1570, D175.5). A shared view stays with the address. Fences: `tests/unit/test_admin_member_purge.py` and the purge tests (R8) in `tests/unit/test_crm_change_history.py`.
- **Through what.** Each PR 1 route writes `ui`. The confirm of a rule writes `chat` or `whatsapp`. CRM-M2 passes `chat` from its tools.
- **The ladder.** `approved_by` is the actor in PR 1. A member's own rule is at the `own` level, and an org rule at the `team` level. The approval card is CRM-M2.
- **The chat read.** `crm_change_history` reads `GET /crm/change-history` as the member. The CRM assistant holds it, and the `crm-records` pack holds it for the one assistant. The orchestrator's base does not hold it. The base was at the 110-tool cap beside the email pack and the Projects core pack. One more tool there dropped the Projects pack from a mixed turn (`tests/unit/test_projects_packs.py`). A turn that names the CRM, or that runs on the CRM page, loads the pack. Fence: `tests/unit/test_tool_packs_choice.py::test_a_crm_history_question_loads_the_pack_that_holds_the_read`.
- **The section.** Settings → Change history is last in the rail, for an admin, in both modes. ⚠️ It shows no Undo button in PR 1. A new UI action needs a chat tool (owner rule, 2026-11-01, `tests/unit/test_chat_parity.py`), and the chat Undo is CRM-M2. So the button lands with CRM-M2.

### CRM-M2. Chat parity (#1432) — Wave 1

**Gate.** AGENT-SAFE. **Tier** STANDARD, HIGH for the owner-change and delete tools. **Depends on** CRM-M1.

**Evidence.** The CRM has 139 routes and no parity fence. Chat writes four record acts and 2 of 17 setting groups. `packages/acb_skills/acb_skills/whatsapp_acts.py` names no CRM write.

**Build.**

- A manifest of CRM routes (CRM-M2a, built), and a ratchet. New gaps fail. Old gaps burn down. `tests/unit/test_projects_ui_actions.py` is the model.
- Record tools: edit any field, change owner, and change owner in bulk.
- Task tools: complete a task and set a due date. A delete asks on a card.
- Config tools: stages, lost reasons, fields, record names, saved views, board card fields, rules (change and delete).
- One change card with a before and after preview. It uses `request_confirmation`. A reversible own-space write acts at once with Undo (D109 item 5, D164).
- CRM writes on WhatsApp.
- Check reachability. A tool that chat cannot load is not parity (Metorite task 1228). OA-8e left the pack path short of target. Settle the pack or the specialist agent first.

**Done when.**

1. The manifest lists every CRM route. Each row names a chat tool, or a reason in a written exemption list.
2. A new CRM route with no manifest row fails the fence.
3. "Move Arjun's open deals to Sana" gives one card with the count, and Undo (a company-level change, D164).
4. A delete asks on a card every time.
5. A voice note on WhatsApp can update a deal and log the note, with one card.
6. A chat turn on the live path loads each new tool. A test proves it.

**Fence.** `tests/unit/test_crm_ui_actions.py` (built in CRM-M2a), a ratchet like `test_projects_ui_actions.py`.

**A trap from CRM-M1.** The views code logs each view change at the `own` level, a delete and an edit of a shared view too. D164 puts a delete at "always asks". So CRM-M2 must not take the ladder level of a card from these rows.

### CRM-M2a. The route manifest and its ratchet (task 2047) — Wave 1

**Gate.** AGENT-SAFE. **Tier** STANDARD. **Depends on** nothing. **Status.** Built 2026-11-08, in review.

**One owner.** `packages/acb_common/acb_common/app_manifests/crm.py` is the one route manifest of the CRM (D136.1). CRM-M2a builds it. It holds one row for each route of `gateway.routes.crm`, and every row is `off_door`. A row has a class. It names a chat tool, a planned slice of the table below, or a reason.

MCP-P2a (`external_agent_access.md` §19.13, task 866) later sets the door op of each row. It adds `crm` to `APPS`, builds `email.py` and adds the door fences. MCP-P2a does not build `crm.py` again.

**The fence.** `tests/unit/test_crm_ui_actions.py` walks the live router and the CRM client files. It fails on a route with no row and on a row with no route. It fails on a client request with no row, and on a tool claim that the source of the tool does not bear out. The count of planned rows has a ceiling that only goes down.

`chat_parity.py` holds no CRM row. It sends `/api/crm` to this manifest, as it does for Knowledge.

**The door fences are a second test.** The Knowledge precedent holds: the router walk is `test_knowledge_chat_coverage.py`, and the door half is `test_app_door_coverage.py`. So the CRM door fences stay a second test, `test_crm_door_coverage.py` of MCP-P2a, on the same manifest. They do not merge into `test_crm_ui_actions.py`.

**The planned slices.** A `planned` value in `crm.py` names one row of this table. The M2b row is built. A slice that ships moves its rows to a tool and lowers the ceiling in the same change.

| Slice | The chat gets |
|---|---|
| CRM-M2b | Edit a record field, complete a task and set a due date. Built |
| CRM-M2c | Create a deal, a contact and an organization. Delete a record and an activity. Undo a change from the change history. The record delete is built (task 3957): `crm_delete_record`, on the fixed list `_LISTED_WRITES` (`apps/AGENTS.md`) |
| CRM-M2d | Add and remove a contact of a deal. Edit a record of a custom module. Built (task 3957): `crm_add_deal_contact`, `crm_remove_deal_contact` and `crm_update_module_record`. The removal is on the fixed list `_LISTED_WRITES` |
| CRM-M2e | Stages and lost reasons: add, rename, order, reset and delete. Built. Add, change and reset (task 3951): `crm_edit_status` and `crm_edit_lost_reason`. The two deletes and the order (task 3994): `crm_delete_status`, `crm_delete_lost_reason` and `crm_order_statuses`, on the fixed list `_LISTED_WRITES` (`apps/AGENTS.md`) |
| CRM-M2f | Fields, sections, layout, field rules and the module catalogue. The field rules are built (task 3953): `crm_field_map` and `crm_edit_field_rule`. The fields, the sections and the layout are built (task 3952): `crm_field_layout`, `crm_edit_field`, `crm_retire_field`, `crm_edit_field_section`, `crm_delete_field_section` and `crm_order_fields`. The restore of a field, a type change and the PUT of the catalogue wait |
| CRM-M2g | Saved views, record names, labels, access and the settings. The saved views are built (task 3956): `crm_list_views`, `crm_edit_view` and `crm_delete_view`. The delete is on the fixed list `_LISTED_WRITES` (`apps/AGENTS.md`). The rename of a record type is built (task 3959): `crm_rename_records`, on the fixed list `_LISTED_WRITES`. The change of the mode and the access rule (`PATCH /crm/settings`) is class X: an admin does it in CRM settings (question 61a5bd20, task 3959) |
| CRM-M2h | Business rules and the open questions of the AI. The questions are built (task 3955): `crm_list_questions`, `crm_my_question_picks`, `crm_check_question_sum`, `crm_answer_setup_question`, `crm_dismiss_question` and `crm_accept_best_guesses`. P-3e (task 3955) builds the Undo of a dismissal, the clear of a member's own pick and the PUT of the catalogue: `crm_undo_dismissal`, `crm_clear_my_question_pick` and `crm_change_setup_answer`, on the fixed list `_LISTED_WRITES` (`apps/AGENTS.md`). The business rules are built (task 3956): `crm_list_rules`, `crm_edit_rule` and `crm_delete_rule`. The delete is on the fixed list `_LISTED_WRITES` |
| CRM-M2i | Mapping plans, field suggestions and the conversion mapping. The suggestions and the preview are built (task 3954): `crm_mapping_suggestions`, `crm_preview_suggestion` and `crm_decide_suggestion`. The approve, dismiss and undo each log one `mapping_suggestion` row (task 3971). The mapping plans are built (task 3953): `crm_list_mapping_plans`, `crm_draft_mapping_plan`, `crm_approve_mapping_plan` and `crm_restore_mapping_plan`. A held chat drops the approve of a plan. The conversion mapping is built (task 3952): `crm_conversion_mapping` and `crm_map_conversion_field` |
| CRM-M2j | Rename a pipeline: built (task 6102, 2026-12-21). `crm_create_pipeline` takes `new_name`, for a deal or a lead pipeline, with one card. `PATCH /crm/pipelines/{id}` renames a lead pipeline too, behind `CRM_PIPELINES_ORGS`. CRM-M3c built the rest (2026-12-11, in review): add a stage and remove a stage. Set the win chance and the warning days of a stage in one pipeline (CRM-M3b). |
| CRM-M2k | Connect, sync, import, cut over, reset and run the analysis again. The re-run is built (task 3954): `crm_rerun_analysis`. A re-run that starts an analysis logs one `analysis` row (task 3971). A held chat drops the re-run, because it spends AI credits (task 4001). Sync now and the hold of a module are built (task 3958): `crm_sync_now` and `crm_set_module_sync`. The hold is on the fixed list `_LISTED_WRITES`. The disconnect is paid by the org-admin tool `disconnect_integration`, and the stage import is class X (owner answer e060acd8, task 3958). The cutover start, the switch and the reset are class X: an admin does them in CRM settings (question 61a5bd20, task 3959) |
| CRM-M2l | The reads of the setup screens, the digests and the exports. The analysis read is built (task 3954): `crm_analysis_status`. It is a read, so it logs no Change history row. The digests read is built (task 3956): `crm_list_digests`. The timeline of a module record is built (task 3957): `crm_module_timeline`. The CSV export is class X (task 3957): the chat makes the file with `make_document` (DOC-6). The reads of the Zoho connection and the sync are built (task 3958): `crm_zoho_connection`, `crm_sync_status` and `crm_sync_health`. The reads of the cutover, the settings and the counts are built (task 3959): `crm_cutover_preview`, `crm_cutover_status`, `crm_settings` and `crm_record_counts` |

### CRM-M3. Many deal pipelines (#1097) — Wave 2

**Gate.** AGENT-SAFE. **HIGH tier** (a migration, and it changes tenant data). **Depends on** #1443 items 1, 5, 6 and 7, and an org in Native mode (the switch, #804). Closes D-CRM-11 for Native mode (D166).

**Evidence.** `crm_pipelines` and `crm_pipeline_stages` hold many pipelines (`routes/crm/pipelines.py`). A stage is one org-wide row. Native can only rename a pipeline, add a stage and remove a stage. The Native settings screen serves one pipeline or none (`components/PipelineSettings.tsx`). Native ignores the stage order inside a pipeline (`orderLanes`, `lib/board.ts`).

**Build.**

1. **Create a pipeline.** A name, and its stages in order. It starts from a copy of an existing pipeline or from an empty list. An admin or a named sales lead creates it, on one card with a preview (company level, D164).
   - **Working default, not an owner decision.** A new pipeline holds at least one open stage (type `open` or `ongoing`). When its list holds no won stage or no lost stage, the create adds the org's own. So a deal in the new pipeline can close, because the stage menu shows only the stages of its pipeline. The owner may change this rule.
2. **Delete a pipeline.** Move its deals to another pipeline first. Refuse while it holds deals. A delete always asks.
3. **Win chance and warn limit move onto the membership.** The stage name is one shared row. `probability` and `max_dwell_days` sit on the pipeline-stage row (D166). The clamp of D-CRM-10 (won 100, lost 0) moves with them (`_validate_status`, `routes/crm/admin.py`).
4. **Settings.** CRM settings, Stages, lists each pipeline with its own column order.
5. **A new deal picks its pipeline.** The org default comes first.
6. **Move a deal to another pipeline.** Map its stage to a stage of the new pipeline.
7. **The board, reports and forecast** work per pipeline and for all pipelines.
8. Keep each Zoho pipeline that the switch (Z10b) already brings across.

**Done when.**

1. A Native admin creates "AMC contracts" in chat. A card shows the stages, and Apply makes it. The Deals board shows the pipeline switcher.
2. Two pipelines can each hold a stage named "Proposal". Both point at one stage row.
3. Win chance edited in one pipeline does not change the other.
4. A delete of a pipeline with deals is refused, and says how many deals.
5. A deal moved between pipelines lands in a mapped stage, and the move is in Change history.
6. A Mirror org gets a 409 on create and delete. A test covers it.
7. A migration test copies a Zoho-shaped org (stages with probabilities) and the board reads the same after (R8).
8. A stage has a membership check. A deal cannot start outside its pipeline.

**Fence.** `tests/unit/test_crm_pipelines_native.py` (R8) and `workbench/control_plane/src/app/crm/components/crmM3.test.ts`.

**The order of the slices.** CRM-M3a (create) ships dark behind `CRM_PIPELINES_ORGS`. D166 (CRM-M3b, win chance and warn limit on the membership) lands before the stage editor of each pipeline (CRM-M3c). ⚠️ CRM-M3c must not ship before the CRM-M2j chat tool of `PATCH /crm/pipelines/{id}/stages/{status_id}`. CRM-M3b raised `PLANNED_CEILING` from 78 to 79 for that dark route, and no fence lowers it again. A Settings editor with no chat tool breaks the chat-parity rule. The flag flips for an org only after CRM-M3b AND CRM-M3c land. CRM-M3c paid that: its three stage tools take a `pipeline`, and the ceiling went from 12 to 9. While `CRM_STAGE_EDIT_ORGS` is off, the Native Deal stages card reads only with two or more pipelines, the default pipeline too.

#### Built as (CRM-M3a)

- **The route.** `POST /crm/pipelines` in `routes/crm/pipelines.py` takes a name and one start: `copy_from` (a pipeline id) or `stages` (an ordered list of `{name, type}`). An admin only. It answers 201 with the pipeline.
- **One stage row for one name** (D166 item 2). A name that matches one deal stage reuses it. Two matches give 409 `stage_ambiguous`. A new name makes its stage through `admin.create_status_in`, the helper of `POST /crm/statuses/{kind}`. That stage joins the new pipeline only.
- **The preview.** `GET /crm/pipelines/preview` runs the same plan with each refusal, and it reads only. The settings dialog and the chat card show it.
- **The refusals.** An org off the flag gets 404, before the admin floor (403). Mirror mode gives 409 `mirror_mode_settings`, and a name that a pipeline holds gives 409 `name_taken`. A list with no open stage gives 422. Each refusal says what to do next.
- **Change history.** One `pipeline` row at the `company` level, with the name and the ordered stages in "after". Each new stage logs its own `deal_stage` row. The Undo deletes the pipeline, and refuses with the count while a deal names it. It also deletes each stage that the create made, through `admin.delete_status_in`, and logs one row for each stage. A stage that another pipeline holds stays. A new stage that holds a record refuses the Undo, and the refusal names the stage and the count.
- **The stages of a plan.** A list that names a hidden stage, or a stage that Zoho no longer lists, gets a plain refusal (409 `stage_hidden` or `stage_gone`). A copy keeps such a stage of its source, and the plan marks it hidden. Only a visible stage counts as the open, won or lost stage. A new stage with no type is `won` or `lost` when its whole name is "Won", "Closed Won", "Lost" or "Closed Lost". The dialog row takes that type as the member types the name. A member who sets it back to Open sends `open`. A row with the name of a CRM stage shows the type of that stage. It sends no type, because that stage keeps its own. The dialog and the chat card show the type of each stage.
- **The plan that the member saw.** The chat card sends the planned stage ids with the create. When the plan of the create differs, the create refuses with 409 `plan_changed`, and nothing is made.
- **Through what.** The row says `chat` only when the request carries `X-Actor-Via: chat:crm-assistant` beside the internal bearer (`change_log.via_of`). The BFF forwards no header of the browser, so a browser cannot claim `chat`. A CRM-M2 tool reuses this helper. The four routes of the suggestions and the analysis that the chat calls (task 3954) use it too (task 3971). Their rows cannot be undone.
- **The chat tool.** `crm_create_pipeline(name, stages, copy_from)` takes names, reads the preview, and asks on one card before the create. The `crm-records` pack holds it. A run of an org off the flag drops it (`_tool_injection.PIPELINE_WRITES`).
- **Settings.** "New pipeline" on the Native Deal stages card, for an admin, while `GET /crm/mode` says `pipeline_create`.

#### Built as (CRM-M3b)

Task 2041. Backend only. It closes done-when 3 and 7. The Settings UI is CRM-M3c, and CRM-M3c waits for the CRM-M2j chat tool of this route (see "The order of the slices").

- **The migration.** Migration 513 adds `probability` and `max_dwell_days` (SMALLINT, nullable) to `crm_pipeline_stages`. Each CHECK goes in NOT VALID, and a guarded block validates it. The stage row keeps both columns.
- **No backfill (repair 2).** The file writes no row, so each membership that old code made stays NULL. The deploy applies the migration before it restarts the services, so old code runs for a time on the new schema. Its status PATCH writes the stage row only. A copied value in a membership would hide that edit for ever, because each reader takes the membership first. A NULL membership reads the stage row, so each reader sees what it saw before.
- **NULL means "follow the stage row".** It is the normal state of a membership. Only new code writes a value there: the route of one pipeline, the old route, a new membership, the sync and the fold.
- **One read rule.** Each reader takes `COALESCE(ps.<column>, s.<column>)`, so NULL on a membership reads the stage row. The Mirror overlay `ui_probability` wins over both. `core.PIPELINE_STAGE_COLUMNS` holds the SELECT list. The board of one pipeline, `GET /crm/pipelines`, a new deal, a moved deal, a convert and the overdue reads use it. The weighted aggregate reads the lanes of the pipeline of its filter through `core.read_deal_stages`, as the board does (repair 4). The board of all pipelines, the weighted aggregate with no pipeline, and the reports read the default deal pipeline. `GET /crm/statuses/deal` still serves the stage row. **One change reaches an org with the flag off:** the weighted aggregate now applies `ui_probability`, as the reports already do. Before CRM-M3b it read the raw stage value, so the two gave two numbers. `test_no_deal_reader_reads_the_stage_row_value_alone` (`tests/unit/test_crm_stage_row_reads.py`) fails when a deal reader reads the stage-row value alone. It parses each module of `routes/crm/` (round 2), and its docstring names the forms out of its reach. Round 3: it reads each alias that a statement gives to `crm_deal_statuses`, and the table name.
- **The edit route.** `PATCH /crm/pipelines/{id}/stages/{status_id}` takes `probability` and `max_dwell_days`, as whole numbers. It is Native only and admin only, behind `CRM_PIPELINES_ORGS`. Mirror mode gives 409 `mirror_mode_settings`. A lead pipeline, or a stage that the pipeline does not list, gives 404 with words. The clamp of D-CRM-10 binds: a `won` stage is 100 and a `lost` stage is 0, in each pipeline.
- **No "never" in one pipeline yet.** NULL on a membership reads the stage row. So the route refuses `max_dwell_days: null` while the stage row has a limit. The words say how to turn the warning off for the whole stage.
- **The old route sets every pipeline.** `PATCH /crm/statuses/deal/{id}` writes the stage row and each membership (`core.fan_out_stage_values`). Its row keeps the old value of each membership in `pipelines`, so its Undo puts back the value of each pipeline.
- **An Undo never fans out (round 2).** A status change that names `probability` or `max_dwell_days` always logs `pipelines`. When it wrote no membership, `pipelines` is an empty object. Its Undo writes only the memberships that `pipelines` names. A change row that main wrote before CRM-M3b has no `pipelines` key. Its Undo writes the stage row only, and no membership.
- **The type rule of the old route.** The route refuses a `type` change while a pipeline gives the stage another win chance. The words name that pipeline. The Mirror edit of `max_dwell_days` (UX-Q5) reaches every membership in the same way.
- **Each new membership copies the values.** A pipeline create copies the membership of the copied pipeline, else the stage row. A stage add, the default pipeline of a new stage, and the seed copy the stage row. A take-out keeps both values in "before", and its Undo puts them back. ⚠️ `core.set_pipeline_stages_from_source` (the sync of a Zoho pipeline) inserts NULL on purpose, so a synced membership follows the stage row, which the sync writes.
- **The clamp of a copied or restored value (repair 1).** A write that copies a value into a membership, or puts a stored value back, checks it against the rules of the stage NOW. The rules are the CHECKs of migration 513, and D-CRM-10 for the current type. A value that fails goes in as NULL, and NULL reads the stage row, which the old route keeps clamped. `core.fitted_value_sql` holds the rule. The take-out Undo, the stage add, a create copy, the seed, the status Undo and the edit Undo (`core.fit_member_values`) and the cutover fold use it. So the take-out Undo of a stage that became `won` puts it back at 100. The stage add reads the stage row `FOR SHARE`, so a type change waits for it, or the add reads the new type.
- **A type change clamps each membership (round 2).** Each write that changes the type of a stage gives NULL to each membership value that fails the rule for the new type (`core.clamp_stage_memberships`). A stage add, or the Undo of a take-out, can copy a value while the stage has the other type. So the status Undo and the stage repair (`stage_metadata.apply_repair`) need the sweep. The row of the status Undo logs each NULL in `pipelines`.
- **The forward status PATCH keeps its 422.** It runs the sweep too, but there the sweep changes no row. The route refuses a type change while a pipeline breaks the clamp, and a `probability` in the same request goes to every pipeline. D-CRM-10 asks for a 422 with words, not a silent rewrite.
- **No Undo refuses for the clamp (round 2).** The Undo of an edit and the Undo of a stage add count a NULL that the clamp wrote as their own value (`pipelines._still_holds`). That is a membership at NULL where the logged value fails the rule of the stage now. When the pipeline shows already what the edit Undo puts back, the Undo writes nothing and logs its row. A value that changed for another reason still answers 409 `changed_since`.
- **Undo newest first.** An Undo out of order can meet a value that the clamp replaced. Then it answers 409 `changed_since`, because no Undo of an Undo exists. When the type came back since, no newer change is open (repair 3). Then the words say that the type change replaced the win chance, and that the member can set it again in that pipeline (`pipelines._clamp_replaced`).
- **The sync and the switch.** A Zoho win chance goes to the stage row and to each membership of that stage, so Mirror keeps one value for each stage. The switch folds `ui_probability` into each membership before it clears the overlay. A Mirror merge of two stages gives each moved membership NULL, so it reads the kept stage.
- **The edit row and the holder rule.** The edit logs one `pipeline_stage` row with the action `change`. "before" holds the STORED values, so its Undo puts NULL back where the pipeline followed the stage row (repair 3). A value that the pipeline shows already logs nothing. An edit Undo that writes nothing logs a row with no value, so Change history shows no "None → None" line (round 3). "after" holds only `status_id` and the changed values, so Change history shows no "Stage" line (repair 8). "before" keeps the stage name for the words of the Undo. The row does not join `core.pipelines_holding`, because it changes no membership: no other Undo needs it. Its Undo answers 409 `gone` with words while the membership is gone. The Undo of the take-out puts the stage back with its values, and then this Undo works. When a status delete removed the stage, the words say that a delete removed it and the change cannot come back (repair 7). A refusal of the route inside the Undo answers 409 `changed_since`. `test_no_order_leaves_the_undo_of_a_pipeline_stuck` drains five orders with this edit. One of them holds the old route and its Undo (round 2).
- **One lock order.** The pipeline create lock, then the change-log row, then a stage row, then its memberships. The route takes the create lock and then the membership. A deadlock, a serialization failure or a lock timeout gives 409 `try_again` (`test_the_value_route_answers_try_again_on_a_lock_failure`).
- **The status PATCH takes the create lock first (round 3).** A deal stage PATCH locks the memberships after the stage row. A pipeline copy locks them in the other order. So `admin.patch_status_in` takes the create lock first, and the copy waits. The route maps 40P01, 40001 and 55P03 to 409 `try_again`. `test_a_status_patch_and_a_pipeline_copy_at_one_moment_never_deadlock` runs the two at one moment. The status DELETE took the lock first already, and no status DELETE has an Undo.
- **The stage repair takes the create lock first (merge of 2026-11-27).** The stage repair of the Zoho import (`stage_metadata.apply_repair`) locks the stage row and then its memberships, as the status PATCH does. So it takes the create lock before its first row write. `test_a_stage_repair_and_a_pipeline_copy_at_one_moment_never_deadlock` runs the repair and a copy at one moment.
- **The chat.** The route is a planned CRM-M2j row of the CRM manifest. The ceiling of planned rows in `test_crm_ui_actions.py` went up by one for this one dark route (78 to 79 at the merge of 2026-11-27). The chat tool `crm_edit_status` (CRM-M2e) sends `PATCH /crm/statuses/deal/{id}`, so its win chance goes to each pipeline. Task 4102 (2026-12-11): it reads the pipelines too, and sends the win chance when a pipeline holds another value than the stage row. The card names each pipeline that it overwrites. CRM-M3c lowered the ceiling again.
- **A known note, not fixed here.** `stage_metadata.apply_repair` writes the repaired value into every membership (`core.fan_out_stage_values`) and logs no change row, as it logs none for the stage row. The Zoho sync changes a type too (`_STAGE_TYPE_SQL`), with no sweep. Mirror keeps one value for each stage, because the sync writes the Zoho value into each membership.
- **Lead statuses.** A lead win chance stays on the status row (`crm_lead_statuses.probability`). Lead pipelines get no value of their own in CRM-M3b.
- **Fence.** `tests/unit/test_crm_pipelines_native.py` (static and R8) and `tests/unit/test_crm_lead_pipelines.py`. Round 2 adds an R8 test for each order of the second review, with the flag on and off.

#### Built as (CRM-M3c)

Task 2042. No migration. Dark behind `CRM_STAGE_EDIT_ORGS`, which needs `CRM_PIPELINES_ORGS` too. Off, each screen, route and tool answers as before. `GET /crm/mode` says `stage_edit` in Native mode only.

- **Add.** `POST /crm/pipelines/{id}/stages` takes a `status_id` or a `name`, and the win chance and the warning days. A name of the CRM is that same stage, and a new name makes a stage of this pipeline only. With no stated place it goes before the first won or lost stage (D137 rule 4).
- **Remove.** The stage leaves one pipeline, and no deal ever moves. 409 `stage_in_use` names the count, and a deal with no pipeline counts on the default pipeline. 409 `last_stage` keeps the last open, won or lost stage that a picker offers. 409 `stage_in_form` names the live or paused web form that starts a deal there, now or after its next Update. Each write that puts a deal in a stage holds the stage row and the membership row (`core.hold_deal_place`), and the removal locks the stage row before the count. So no deal lands on a stage that leaves.
- **The order.** `PUT /crm/pipelines/{id}/stages/order` takes each stage once (`ids`), and the order that the admin saw (`seen`). Another order or another set now is 409 `stages_changed`, so two admins never overwrite each other.
- **The default pipeline keeps the lane order.** Its own places were never kept, so its order IS the lane order of the CRM. So the flip of the flag changes no default board. An order of it writes the lanes too, and each stage outside it keeps its slot.
- **The board.** `placesOf(..., own)` marks the places of a pipeline that has its own order. `orderLanes` then sorts a Native board by them. The stage menu and the chips follow. With one pipeline, nothing changes. The two funnels and the forecast of a pipeline that is not the default follow its own order. The other reports keep the lane order.
- **Change history.** Each change has an Undo. An add logs one `pipeline_stage` row with the places, so one Undo takes out the stage, puts the order back and deletes a stage that the add made. A stage that something needs stays. An order row keeps the names in `order`, which the screen shows, and the places.
- **Settings.** `PipelineStages.tsx` replaces the read-only sections: a picker, the rows, "Add stage", and an Edit dialog. A move and a removal offer Undo beside "Saved". A refusal that stays offers no "Try again". The name, the type and the colour stay the same in every pipeline, so the dialog does not edit them.
- **The chat.** No new tool. `crm_edit_status`, `crm_delete_status` and `crm_order_statuses` take a `pipeline`, and the first takes `warn_days`. Each shows its one card. `_LISTED_WRITES` holds two more entries.
- **Later.** The status editor of a lead pipeline.
- **Fence.** `tests/unit/test_crm_stage_edit.py` (R8), `tests/unit/test_crm_stage_edit_chat.py` and `crmM3c.test.ts`.

### CRM-M4. Lead pipelines (#1098) — Wave 2

**Gate.** AGENT-SAFE. **HIGH tier** (a migration). **Depends on** CRM-M3, because both use one seam. Prefer one shared pipeline seam with a kind (deal or lead) to a second copy.

**Evidence.** Leads have one list (`crm_lead_statuses`) and one Leads board. No table or route holds a lead pipeline.

**Build.**

1. A lead pipeline is a name and an ordered list of lead statuses. It reuses the shape of the deal pipeline.
   - **Working default, not an owner decision.** A new lead pipeline holds at least one open status (type `open` or `ongoing`). When its list holds no won status or no lost status, the create adds the org's own. That is the first status of that type in lane order, because a lead has no default pipeline.
   - For a lead, `won` means that the lead converted. Convert moves a lead to the first `won` status. `lost` means that the lead is lost or junk.
   - A new status with no type is `won` when its whole name is "Won" or "Converted". It is `lost` when its whole name is "Lost" or "Junk". The owner may change this rule.
2. Create, rename, reorder and delete a lead pipeline, in CRM settings, Stages.
3. A lead picks its pipeline when it is made. A campaign or the lead source may choose it (E-41, #740).
4. The Leads board shows one pipeline at a time, or all of them.
5. Each lead pipeline names the deal pipeline it feeds. Convert uses it.
6. Reports count leads and conversions for each lead pipeline.
7. Check how the Zoho Campaigns module maps. A Mirror org may want its Zoho campaigns as lead pipelines after the switch. This item is research only. It adds no code.

**Done when.**

1. An admin makes Trade show, Web and Outbound lead pipelines. Each has its own statuses.
2. A converted lead opens a deal in the pipeline that its lead pipeline feeds.
3. The Leads board shows one pipeline or all pipelines.
4. The new tables are tenant-scoped with FORCE RLS, and a second-org read sees zero rows (R5, R8).
5. The migration is expand/contract (R6). A lead with no pipeline stays on the default pipeline.
6. Build item 4: the Leads board has a pipeline picker. It shows the leads of one lead pipeline, or the leads of all of them. A lead with no pipeline shows under the default list.
7. Build item 6: the lead reports count the leads and the conversions of each lead pipeline. The leads with no pipeline count as one more row, the default list.
8. Build item 7: a note on Metorite epic #477 maps each field of a Zoho campaign to a lead pipeline. It names each field with no home. No code changes.

**Fence.** `tests/unit/test_crm_lead_pipelines.py` (R8) and `workbench/control_plane/src/app/crm/components/crmM4.test.ts`.

**The order of the slices.** CRM-M4a (create) ships dark behind `CRM_PIPELINES_ORGS`, the flag of CRM-M3a. It closes done-when 1, 4 and 5. CRM-M4b (task 2045) adds the Leads board picker, a new lead that picks its pipeline, and a convert that reads the feed. It closes done-when 2, 3 and 6. Done-when 7 and 8 have no slice yet.

CRM-M4b must give convert and the create one rule for the `won` status. Today convert takes the first `won` status in lane order, a hidden one too. The create adds the first visible one.

#### Built as (CRM-M4b)

Task 2045, 2026-12-11, in review, no migration. It closes done-when 2, 3 and 6.

- **The feed.** `PATCH /crm/pipelines/{id}` with `feeds_pipeline_id` sets what a lead pipeline feeds, and NULL clears it. It is for an admin of a Native CRM, behind `CRM_PIPELINES_ORGS`. It logs one `pipeline` change with an Undo. The Undo of the create of that lead pipeline waits for the Undo of the feed.
- **Convert.** A convert that names no pipeline opens the deal in the fed pipeline, in its first open stage. With no feed, or a feed that is gone, it takes the default. The app names no pipeline for a lead in a lead pipeline. For each other lead it names the pipeline on screen, as before.
- **One won rule.** `core.lead_closing_status` serves the convert and the create. It takes a visible status before a hidden one, then one of the lead's own pipeline, then the lane order. A convert takes a hidden status only when the org has no visible one.
- **A new lead.** The body takes `pipeline_id`, and the lead starts in the first open status of that pipeline. A PATCH that changes it gives 422 `lead_pipeline_fixed`, because no rule says which status the lead takes there.
- **The Leads tab.** With a lead pipeline, a picker shows all pipelines, the default list or one pipeline. The board, the list, the export and a saved view follow it. A view cannot hold the default list, so it offers no save there. `GET /crm/leads?pipeline_id=` takes the id, or `none` for the default list.
- **Chat.** `crm_create_pipeline` takes `change_feed`. The convert card names where the deal opens, and `crm_list_pipelines` says what each lead pipeline feeds.

#### Built as (CRM-M4a)

- **The migration.** Migration 386 adds `crm_pipelines.kind` (`deal` or `lead`, default `deal`) and `crm_pipelines.feeds_pipeline_id`. It adds the table `crm_lead_pipeline_stages` and the nullable `crm_leads.pipeline_id`. Each CHECK goes in NOT VALID, and a guarded block validates it. Three triggers keep each link inside its org and of the right kind. A fourth trigger refuses each change of `kind` after the INSERT. It writes no row.
- **One seam.** `POST /crm/pipelines` and its preview take `kind` and, for a lead pipeline, `feeds`. `feeds` is the name of a deal pipeline, and it resolves under row level security. A deal pipeline that names `feeds` gets 422. `PipelineKind` in `routes/crm/pipelines.py` holds the tables and the words of each kind.
- **The feed rule.** No pick stores NULL, and NULL follows the org's default deal pipeline of that moment. A pick stores the id of that deal pipeline. The read-only list and the chat card say "the default deal pipeline (now <name>)" for NULL. The picker of the Settings dialog says "The default deal pipeline", so it reads whole on a phone. The line under the picker names that pipeline now. The chat card sends the id of the feed that it showed, so a rename before Apply gives 409 `plan_changed`. That refusal says if the feed or the statuses changed.
- **The same rules.** A lead pipeline reuses a lead status by its name, and it refuses a hidden or gone status. It checks the plan, logs one `pipeline` row with the kind in "after", and has an Undo. The Undo removes each lead status that the create made, while no lead holds it.
- **A status that a pipeline holds stays.** The Undo of a status create and `DELETE /crm/statuses/{kind}/{id}` refuse with 409 `in_use` while a pipeline of that kind holds the status. A pipeline holds it when the pipeline exists and an open change of that pipeline names the status. That change is its create (new or reused), a stage add or a take-out. A pipeline with no open change holds nothing, as on main. That covers a Zoho pipeline after the switch, and the default deal pipeline that a new stage joins. The refusal names each pipeline by its name now. It says "Undo the changes to the deal pipeline "X", newest first, and then undo this." This rule binds deal pipelines too.
- **One lock order.** The pipeline create lock comes first, then a change-log row, then a status or pipeline row. Each Undo, each status delete, and each route that puts a stage in a pipeline or takes it out follow this order.
- **A name for each kind.** A deal pipeline and a lead pipeline may share a name, so "Trade show" leads can feed "Trade show" deals. Two pipelines of one kind may not.
- **The deal readers.** Each reader that means a deal pipeline names `core.DEAL_PIPELINE_SQL`. That covers the deal list, the board, a new or moved deal, a convert, the default, the reports, the switch and the sync. The Undo of a deal pipeline that a lead pipeline feeds refuses, and names that lead pipeline.
- **Chat.** `crm_create_pipeline` takes `kind` and `feeds`. Its card says "lead pipeline" or "deal pipeline", lists each status with its type, and names the deal pipeline that it feeds. `crm_list_pipelines` lists the lead pipelines too.
- **Settings.** The Native Lead statuses card has "New pipeline" for an admin, behind the same flag. It opens the one dialog in lead mode, with "Feeds deals into". With a lead pipeline, the card lists the default list and each lead pipeline to read. The default list counts as the first lead pipeline, as the default deal pipeline does. Status editing for each pipeline is a later slice.
- **A lead with no pipeline.** `pipeline_id` stays NULL, and nothing writes it in CRM-M4a. The lead reads, moves and converts as before. The Leads board still shows every lead status, the new ones too, until CRM-M4b. A Mirror merge of two lead statuses keeps the place of the kept status in each lead pipeline.

### CRM-M5. Phases and All deals (#1433) — Wave 2

**Gate.** AGENT-SAFE. **HIGH tier**. **Depends on** CRM-M3 and CRM-M4. Implements D166.

**Pattern to copy.** `pm_task_statuses.category` (`infra/postgres/164_projects_intake.sql:150`), D79 "stages group, statuses write", `landingLane` and `needsChoice`, and `GET /projects/nodes/{id}/summary`.

**Build.**

1. Each stage carries one phase. Deals: Qualify, Propose, Close, Won, Lost, On hold. Leads: New, Contacted, Qualified, Converted, Dropped.
2. An "All deals" choice on the pipeline switcher. The lanes are phases. A card keeps its stage as a pill. Lost and On hold fold away, so the rollup fits on one screen.
3. A drag to a phase picks the matching stage of that deal's pipeline. If the phase holds two stages, the card asks which one. Tasks does the same.
4. Reports and `crm_report` take a pipeline and a phase. The funnel reads each pipeline's own order (`routes/crm/reports.py:445`).
5. `crm_status_changes` gains `pipeline_id` going forward.
6. For a Mirror org, the AI proposes a phase for each stage. An admin confirms. Phases work in Mirror too.

**Working default, not an owner decision.** The CRM `type` (open, won, lost) keeps its job and drives the math (D-CRM-10). A stage in the Won phase must have type won. A stage in the Lost phase must have type lost. Every other phase has an open type.

`crm_deal_statuses.forecast_category` (`infra/postgres/247_crm_source_profiles_pipelines.sql:119`) stays unread. D-CRM-10 allows no parallel forecast enum. The slice audit confirms this before the build.

**Done when.**

1. "How much is in Close across all products?" gives an amount from the phases, and opens All deals.
2. A drag to Close picks the one matching stage, or asks when two match.
3. A stage in two pipelines shows one phase.
4. A stage in Won with type open is refused with a 422.
5. A Mirror org with stages that have no phase shows a "Needs your input" card with the AI's proposal. Nothing applies by itself.
6. `crm_status_changes.pipeline_id` is filled for each new change.
7. The four `visual-review` captures of All deals (light mode, compact density, a changed accent, 390 px).

**Fence.** `tests/unit/test_crm_phases.py` (planned) and a vitest file for the drag rule.

### CRM-M6. Scopes (#1434) — Wave 3

**Gate.** **HIGH tier with a full review.** AGENT-SAFE to build dark. Turning scopes on for a live org needs that org's own word, then the flag rules of `CLAUDE.md` §3a. **Depends on** D165, which the owner answered. It is the highest-risk slice, because one missed read leaks data.

**Fit with D12.** No third mechanism. Use the owner column and `reader_scope` (`routes/projects/report_scope.py:155`). No member-keyed RLS policy. No `crm_teams` table. No walk of `manager_id` as an ACL (D-PC-11).

**Build.**

- An org setting. The default stays Everyone.
- Deals and leads follow `owner_email`. Contacts and companies stay open to sales. A hidden deal shows as "<name> holds a deal here", with no detail.
- A record with no owner goes to the lead's queue.
- One clause at about fifteen read seams. The seams are lists, board, aggregate, four reports, dwell, search and note search. They also include export, owners, deal contacts, modules, timeline, the weekly digest and a record fetch as a 404.
- Chat, search, notes, exports, reports and the digest follow the same scope.
- A fence that lists each CRM read and fails on a miss.
- "Team and access" in CRM settings reads the same `org_group` rows.
- A narrow `crm:` permission. `admin:access:manage` also allows escalation (`routes/admin/members.py:1419`), so do not reuse it.
- A Mine and My team switch on the board. A rep sees no switch.
- A scope only widens what a person sees.

**Open (working defaults).** A `manager` role reads as everyone through `reader_scope`. Flat groups mean a VP leads each team. Agents do not write live membership (`work_plan.md` §6).

**Done when.**

1. With scopes off, no read changes. The existing CRM tests pass unchanged.
2. With scopes on, a rep sees only the deals and leads that they own. A lead sees Mine and My team. An admin sees Everyone.
3. A rep sees "Priya holds a deal here" for a hidden deal at an open company. The rep sees no amount or stage.
4. A direct fetch of a hidden deal returns 404.
5. The fence lists every CRM read seam and fails on one with no scope clause.
6. A second-org member sees zero rows (R5, R8).
7. A lead can set scopes with the narrow `crm:` permission and holds no admin rights.
8. A scope change is a company-level change (D164). It appears in Change history.

**Fence.** `tests/unit/test_crm_scope_reads.py` (planned), R8, with a second org.

### CRM-M7. Stuck deals ask for action (#1435) — Wave 3

**Gate.** AGENT-SAFE. **Tier** STANDARD, with a flag flip under `CLAUDE.md` §3a. **Depends on** #1443 items 2, 3 and 4, and on E-39 (#663, follow-ups in the task store).

**Today.** `max_dwell_days` colours text. `deal_quiet` is built and off (`MY_DAY_PROVIDERS` default empty, `routes/shell/feed.py`).

**Build, smallest first.**

1. Lift the Mirror guard on `my_overdue_deals` (`routes/crm/aggregate.py:1152`). CRM-U14 gives a real stage clock.
2. Turn on the `crm` My Day provider after the p95 check (`project-docs/specs/my_day_feed.md:846`).
3. CRM rows in the bell and in Needs you (CRM-I1, CRM-S11).
4. A reader-side card in the lead's own feed, under `reader_scope` (MD-12). Reach sends no message to anyone but the member.
5. "Key deal": an amount limit or a star. New column.
6. Card actions: review a drafted follow-up, set next step, remind me later. A new next step clears the card.
7. Chat words: "Remind me if this deal sits past Friday." Reminders need a deal `subject_kind` (`infra/postgres/307_reminders.sql`).
8. Web push beyond reminders (UX-Q4).

**The order of an alert.** The owner gets the card when the deal passes its stage limit. Three days later the sales lead sees it too. A new next step clears it at once. The 3-day gap is a working default.

**Done when.**

1. A deal past its limit gives its owner one card with the next action. A Mirror org gets it too.
2. The lead sees the team's stuck deals with a count and a total.
3. Setting a next step clears the card.
4. "Remind me if this deal sits past Friday" makes a reminder on that deal.
5. The card sends no message to anyone but the member.

**Fence.** `tests/unit/test_crm_stuck_cards.py`.

**Build notes: items 2 and 3 (task 6194, built 2026-12-12, no migration, dark behind `MY_DAY_PROVIDERS`).** The `crm` provider gives one more row, the kind `deals_waiting`. It reads "2 deals wait too long" in My Day. It shows when two or more of my open deals pass their stage limit.

Its one act opens the oldest deal through `sources.crm_href`. It ranks at 34, above `deal_quiet`. It sits in Needs you, and its reach class is `brief`. A Mirror org gets none, because the Mirror guard of `my_overdue_deals` stays (item 1 waits for 7a).

The p95 check is `TestTheP95OfTheProvider` in `test_feed_crm_kinds_r8.py`. It uses 2,000 deals, 300 mine and 50 stuck, with a budget of 0.5 s. Before the flip, a person runs `METORITE_CRM_P95_RUNS=50 uv run pytest -q tests/unit/test_feed_crm_kinds_r8.py -k TheP95`.

**Not done.** The bell half of item 3 stays open. The `crm` provider is feed-only, so the row never reaches the bell. A needs path would change the needs contract of `navigation_shell.md`, so the owner decides it.

#1443 item 4 ("My follow-up" means the creator, `activities._MY_OPEN_FOLLOWUPS`) also stays open. It needs its own slice, because it matters for "setting a next step clears the card". Items 1 and 4 to 8 wait. The flip of `MY_DAY_PROVIDERS` is an owner act.

### CRM-M8. Campaigns (#1436) — Wave 4

**Gate.** AGENT-SAFE. **HIGH tier** (a migration). **Native only** for creating. **Depends on** CRM-M4.

**Build.**

- `crm_campaigns`: name, owner, kind, start, end, cost, goal, lead pipeline, status.
- A membership table. One person can sit in many campaigns. A member is an ordinary lead or contact, so no second stage system exists.
- A deal keeps its source campaign on convert.
- A rail item with People, Board, Forms and Results.
- Results: Found, Contacted, Replied, Qualified, Deals, Won, and cost for each qualified lead.
- A campaign from any list, including a CRM question.
- A campaign with an end date closes itself. The data stays.
- Chat tools from day one.

**Also fix.** `create_lead` cannot set `lead_source`, and filters read the provenance `source`. Zoho Campaigns stay a read-only module in Mirror. Map them at the switch.

**Done when.**

1. A campaign holds 40 leads and links 6 existing people. No lead is duplicated.
2. One person sits in two campaigns.
3. A campaign's board is its lead pipeline, filtered to its people.
4. A deal made from a converted lead shows its source campaign.
5. A campaign past its end date closes and keeps its data.
6. A Mirror org cannot create a campaign (409).
7. Tenant scoping is proved with a second org (R5, R8).

**Fence.** `tests/unit/test_crm_campaigns.py` (planned).

### CRM-M9. Apollo into a campaign (#1437) — Wave 4

**Gate.** **HIGH tier. OWNER-GATE:** a real Apollo account and the OAuth test. Refuse the live connection by name. Build and write up the rest. **Depends on** CRM-M8 and **#1444**.

**Blocks, in order (audit 2026-11-02).**

1. No gallery row for `https://mcp.apollo.io/mcp`. An admin must add it. The Apollo tile is a REST key and is a different thing.
2. Apollo signs in by OAuth. `MCP_OAUTH_ENABLED` waits for the owner's consent test.
3. Confirm `MAF_MCP_ORGS` on production.
4. A delegated `crm-assistant` run gets no MCP tools (`apps/services/orchestrator/orchestrator/executor.py:5203`). A run with the email pack gets none.
5. The MCP result needs an untrusted mark (#1444).

**Build.**

- A one-click Apollo connection.
- A result card with rows, duplicates marked, and the credit use stated.
- Dedupe, part of CRM-S5 (#739). `create_lead` has only a prompt rule today.
- `request_confirmation(rows=...)` with `_ask_batch` (`apps/skills/skill-projects/skill_projects/writes.py:2316`, `MAX_BATCH = 50` at line 111). Decide how a list over 50 pages.
- An Apollo connection acts as the admin who connected it (D98). Decide if a rep's search uses the admin's Apollo seat and credits.
- Adding people to an Apollo sequence always asks. It can start real mail.

**Done when.**

1. A search in chat gives a card with every person, duplicates marked, and the credit use stated.
2. One Save gives a campaign with the new leads, and links to the people already held. Nothing is sent.
3. Text from Apollo is marked as outside data in the card and in the prompt.
4. A list of 120 people saves in pages, with a card for each page or a stated rule.
5. Adding to an Apollo sequence shows a card each time.

**Fence.** `tests/unit/test_crm_apollo_untrusted.py` (planned), with the fence of #1444.

### CRM-M10. Forms (#1438, epic task 4933 CRM-FORMS) — Wave 5

**Gate.** **HIGH tier with a full review.** The owner allowed the write with no sign-in on 2026-11-04 (D174.1). The door only writes (D175.1).

The first real submission from an outside person waits for the lawyer's read of the consent wording (D175.4). The flag flip, the DNS record and the live forms host are owner acts. Owns CRM-S8 (`crm_platform.md:810`) and the capture half of E-41 (#740).

**Amendments of 2026-12-02 (owner, D246).** Two rules change.

1. **A form stands alone.** A campaign is optional. CRM-M10 no longer waits for CRM-M8 (task 4470). The form row holds `campaign_id` with no foreign key until CRM-M8 lands.
2. **The target is a Lead or a Deal.** A Lead is the default. A Deal finds or makes the contact and the company, then makes the deal in a chosen pipeline and stage.

A form with no campaign has no end date to close it. It carries its own `closes_at`, and a CRM admin can close it at any time. This amends D175.1 ("closes when the campaign ends").

**Second amendment of 2026-12-02 (metorite-78, UX delegated by the owner, task 4933).** Four rules join the section. It also fixes the shapes that the builder of task 4934 uses.

1. **A form target registry.** A module registers each target as `{target_id, fields, dedupe_keys, owner_rule, create}`. `fields` use the `studio_fields` types. The CRM registers `lead` and `deal`. One submit pipeline does the bot limits, the consent record, the submission row and the mail. Only "find or make the record" is code of a target. A later target needs no migration.
2. **The confirmation mail moves to rung 2** (CRM-M12, task 1440). It is built dark. The send switch stays an owner act.
3. **A Studio target** follows S7 (S12, task 5010). An app declares the target in its manifest, beside `surfaces`, and names one action. The action runs as the install's service identity. An admin turns the surface on, for the org scope only.
4. **A "form submitted" workflow trigger** ships with S3 (S3b, task 5009). The event `crm.form.submitted` holds the record id, the target and the source tag.

**The door (owned by STU-O1, task 1506).**

- The one public door is O1. CRM-M10 is a CRM form on that door (`ai_studio_rows/O1.md`, `building_blocks.md:72`). The door code sits in a shared module. It never sits under `routes/crm/`.
- An opaque token, a SECURITY DEFINER lookup, then `tenant_session(org)` (R5(e), R11). A slug alone is refused. The browser never names the org.
- A `PUBLIC_ROUTES` entry that authenticates itself (`apps/services/gateway/gateway/main.py:1150`).
- Its own host with no cookies. The workbench sends no app-wide CSP. The hosted page sets its own CSP, and its `frame-ancestors` comes from the form's allowed origins (any origin when the list is empty).
- The token in a snippet is public. It is not a secret. The limits are the real guard. A shared limiter in `acb_common` counts over `tenant_redis` (never a raw client). It looks up the token first, binds the org, then counts by form and hashed address. A flood of forged tokens costs one indexed lookup for each post. The spec accepts that cost.
- A form goes live only when `PUBLIC_DOOR_ORGS` and `CRM_FORMS_ORGS` both hold the org. `PUBLIC_DOOR_ORGS` is the door flag, and only the owner flips it.
- The door answers 503 `{"error":"unavailable"}` when Redis does not answer. It never counts in process memory.
- The submit limit is 10 posts a minute and 200 posts a day, for each address on each door. The limiter counts an IPv6 address by its /64.
- The lookup returns `door_id` with the org, the kind, the surface id, the allowed origins and the status.

**The form.**

- A CRM admin publishes, closes and rotates the token. A member with CRM access drafts.
- Each field passes `studio_fields.validate_field_spec`. Its `maps_to` is `{target_id, field_key}`, or null. A null answer stays on the submission only.
- A source tag for each link, so one form serves a stall, a poster and a website.
- An owner by rule: one member, or round robin with its cursor on the form row under `FOR UPDATE`.
- A first task for the owner (a `crm_activities` task due today, shown in My Day). The bell notice is a later slice (S8), through the shell needs feed, never a CRM bell (D89).
- Dedupe by email (`lower(email)`) and by phone (digits only, the last 10 digits when the number has 10 or more).
- A consent record: a notice and an unticked marketing box (CRM-M11).
- `thank_you` is `{kind:"message",text}` or `{kind:"redirect",url}` with an https URL. The confirmation mail is CRM-M12.
- Bot limits: a honeypot, a minimum fill time of 2 seconds, a per-minute limit and a daily cap for each form. A honeypot hit gets the same 200 answer and writes nothing. A fast fill writes nothing and gets an honest message (Forms UX, Decision 2). The log line names the reason.
- A duplicate and a new submission get the same answer, byte for byte. The answer never says who is a contact.
- Submitted text is outside data for Mira (an untrusted marker on every field).

**Four ways to place a form.** Each has a Copy button in the Embed tab.

1. A one-line `<script>` (`/f/embed.js`). It only makes the iframe. It passes `page_url`, `referrer` and the five `utm_*` keys. The iframe posts its height to the parent. The parent script accepts a message only from the forms host.
2. The plain `<iframe>` code.
3. A link.
4. A QR code (SVG) for each source tag.

A tablet mode (kiosk) clears the form after each visitor and needs no CRM seat. It is a later slice (S11).

A `form` value needs a migration on the `source` CHECK of four tables (`crm_companies`, `crm_contacts`, `crm_leads`, `crm_deals`). Use `NOT VALID`, then `VALIDATE` (R6). A Mirror org refuses a new lead (`assert_writable`, `routes/crm/core.py:2885`, the raise at `:2943`), so v1 is Native only.

**Routes.** Every route gives 404 while the org is off `CRM_FORMS_ORGS`. Every write gives 409 `mirror_mode_create` in Mirror mode. Publish, close and rotate give 403 `not_crm_admin` to a non-admin.

| Route | Answer |
|---|---|
| `GET /crm/forms?status=&cursor=` | 200 `{items:[FormSummary], next_cursor}` |
| `GET /crm/forms/targets` | 200 `{items:[{target_id,label,fields:[{field_key,label,types,required}]}]}` |
| `POST /crm/forms` (`FormIn`) | 201 `Form` |
| `GET /crm/forms/{id}` | 200 `Form` |
| `PATCH /crm/forms/{id}` (`FormIn` fields and `version`) | 200 `Form`, 409 `version_conflict`, 409 `form_closed` for a change of target, pipeline, stage or rules on a closed form (WF-2a) |
| `POST /crm/forms/{id}/publish` | 200 `Form`. It also resumes a paused form. An optional body `{version}` publishes that version only, else 409 `version_conflict` (WF-6a) |
| `POST /crm/forms/{id}/module` (`version`, `name`, `stages`, `fields`, `changes`) | 201 `{form, target}`. It makes a module from the questions, and the form feeds it (WF-2d). A CRM admin only |
| `POST /crm/forms/{id}/pause` | 200 `Form` with status `paused`, 409 `form_closed` |
| `POST /crm/forms/{id}/close` | 200 `Form`, 409 `form_closed` |
| `POST /crm/forms/{id}/rotate-token` | 200 `{token}`. The old token gives a flat 404 at once |
| `DELETE /crm/forms/{id}` | 204 for a draft or a closed form, 409 `form_live` for a live or paused form |
| `GET /crm/forms/{id}/embed` | 200 `{hosted_url, script_snippet, iframe_snippet, links:[{tag,url}], qr:[{tag,svg_url}]}`, 409 `form_not_live` for a draft |
| `GET /crm/forms/{id}/qr.svg?tag=` | `image/svg+xml` |
| `GET /crm/forms/{id}/preview` | `text/html` from the same renderer, submit off |
| `POST /crm/forms/preview` (`FormIn` fields) | `text/html`, the same page for edits that are not saved. It stores nothing (WF-1a) |
| `GET /crm/forms/{id}/submissions?cursor=` | 200 `{items:[{id,created_at,outcome,tag,utm,record:{kind,id}}], next_cursor}` |

`FormSummary` is `{id, name, target, status, submissions_7d, updated_at}`, with `submissions_total` and `seen_host` (UX-5). `status` is `draft`, `live`, `paused` or `closed` (Forms UX, Decision 4).

`FormIn` holds these keys:

- `name`, `target` (a registered `target_id`), `lead_pipeline_id`, `deal_pipeline_id` and `deal_stage_id`.
- `fields`: `[{key,label,type,required,placeholder,options,maps_to}]`. `type` is `text`, `email`, `phone`, `textarea`, `select`, `checkbox`, `number` or `date`. The server stores `textarea` as the `studio_fields` type `longText`. `maps_to` is `{target_id, field_key}`, and a question of a module form may add `also` (see "WF-2d build notes").
- `owner_rule`: `{"kind":"member","email":"a@b.example"}` or `{"kind":"round_robin","emails":[...]}` with two members or more.
- `allowed_origins`: https origins with no path and no wildcard. Example: `https://www.shop.example`.
- `thank_you`, `show_marketing_box` (default true), `source_tags`, `daily_cap` (default 500), `privacy_contact`, `campaign_id` (null for now) and `closes_at`.
- `design`: the words and the look of the page (see "WF-1a and UX-6 build notes").
- `landing`: the parts of a landing page, or null for a plain form (see "WF-4 build notes").
- `routing`: the rules that pick the pipeline of an answer, or null for one place (see "WF-2a and WF-2b build notes").

A `field_key` of the `lead` target is a lead column, for example `email`, or `custom.<key>` for a `crm_field_defs` field. A `field_key` of the `deal` target names the record first: `contact.email`, `company.name`, `deal.amount`, `deal.custom.<key>`.

`Form` is `FormIn` plus `{id, status, version, token (live only), submissions_total, created_by, created_at, updated_at}`. A save gives 422 with a code: `invalid_field_spec` (with `problems`), `unknown_target`, `unknown_field_key`, `pipeline_not_found`, `stage_not_in_pipeline`, `bad_origin`, `bad_redirect` or `owner_not_member`. The owner list comes from the existing CRM owners list. `GET /crm/mode` carries `forms: true` while the org is on `CRM_FORMS_ORGS`, and `form_landing: true` while the org is on `CRM_FORM_LANDING_ORGS` too.

**The built client.** S9 (task 4942) moved the client to these shapes. See "The builder (UI)" below. S6 (task 4939) serves `/f/embed.js` from `public/embed/form.js`.

Public routes, on the forms host:

| Route | Answer |
|---|---|
| `GET /f/{token}?tag=&embed=1&origin=&page_url=&referrer=&utm_*=` | `text/html`, `Cache-Control: no-store`, the per-form CSP, no `Set-Cookie`. It carries a signed issue time for the fill time. |
| `GET /f/embed.js` | `application/javascript`, cacheable |
| `POST /f/{token}/submit` | body `{fields, tag, consent:{marketing,notice_version}, context:{page_url,referrer,utm}, hp, ft}` |

Answers of the submit route:

- 200 `{ok:true, message}` or `{ok:true, redirect_url}`, from `thank_you`. A new person, a duplicate and a honeypot hit get the same body. A fast fill gets the honest message of Forms UX Decision 2.
- 400 `{error:"invalid", fields}`.
- 403 `{error:"origin"}`.
- 404 `{error:"not_found"}` for every bad, closed, flag-off or Mirror token, flat and the same each time.
- 413 `{error:"too_large"}` over 16 KiB.
- 429 `{error:"rate_limited"}` with `Retry-After`.
- 429 `{error:"form_full"}` at the daily cap.

**Edge cases the backend owns** (CRM-FORMS-UX, task 4963).

- A page load keeps the parent origin as an install check. It sets no cookie and stores the origin only, in a bounded list. This moved from S6 to CRM-M10-UX-5 (task 5015), with the load beacon.
- A target write that fails keeps the submission with the outcome `failed`. S3 replaced the task: a `failed` row gets none (S3 build notes). UX-1 (task 5011) owns its notice.
- A mapping whose field no longer exists never loses the submission. The answer stays on the row, and the form owner gets a CRM task to check it (S3).
- A disconnected mailbox leaves the mail in the queue (S13).
- `GET /f/{token}` for a deleted or unknown token answers 404 with one plain page, "This form is not available" (S3). Each of these two cases gets the same bytes. A closed or paused form shows its own page text (Forms UX, Decisions 1 and 4).

#### S2 build notes (task 4936, 2026-12-04, after the Opus audit)

These rules close the open points of slice S2. They win over the route table where they differ.

**Routes of S2.** S2 builds the member routes of the table, except three. `/preview` moves to S3, because it needs the renderer. `/embed` and `/qr.svg` move to S6, because they need the forms host and a QR library.

**Token and door.**

- `crm_forms.token` stores the token in clear text. The token is public. The door keeps only the hash.
- Pause and close change `crm_forms.status` only. The door row stays `live`, so S3 can show the paused or closed page.
- A delete closes the door row. A rotate writes a new hash on the door row, so the old token gives a flat 404 at once.
- S2 adds `rotate_door`, `close_door` and `set_door_origins` to `gateway/public_door.py`. A change of `allowed_origins` writes the form row and the door row in one transaction.

**States.**

| Action | From | Answer from another state |
|---|---|---|
| publish | `draft`, `paused` | `closed`: 409 `form_closed`. `live`: 200 with no change |
| pause | `live` | `closed`: 409 `form_closed`. `draft`: 409 `form_not_live`. `paused`: 200 with no change |
| close | `live`, `paused` | `closed`: 409 `form_closed`. `draft`: 409 `form_not_live` |
| rotate-token | `live`, `paused` | `closed`: 409 `form_closed`. `draft`: 409 `form_not_live` |

Publish, pause, close and rotate need the permission `admin:access:manage`. Others get 403 `not_crm_admin`.

**Admin rule of a form that is not a draft.** A PATCH or a delete of a `live`, `paused` or `closed` form needs `admin:access:manage` too. Others get 403 `not_crm_admin`, and nothing changes. A member with CRM access edits and deletes a draft.

**Publish checks on an edit.** A PATCH of a `live` or `paused` form runs the checks of a publish: `target_not_ready`, each save code and `required_unmapped`. A resume from `paused` runs the same checks. A refusal has the code of a publish, and nothing changes.

**A door row that is gone.** When the door row of a form is not in the org, or a rotate finds it closed, the route gives 409 `door_missing`. The transaction rolls back, so the form row does not change.

**Target changes.** WF-2a replaced the first rule, which refused each change on a live form. See "WF-2a and WF-2b build notes".

**Delete.** A delete is soft. It sets `deleted_at`, and the form leaves each list and read. The submissions stay. The foreign key from a submission to its form is `NO ACTION`, so an org purge can still cascade.

**Save codes.** The 422 list also holds `duplicate_mapping` (two fields write one CRM field). Publish gives 422 `required_unmapped` when a required CRM field has no required form field.

**Targets.** S2 registers `fields` and `dedupe_keys` for `lead` and `deal`, and no `create`. S3 adds the lead `create`, and S7 adds the deal `create`. S2 saves a deal draft and checks its pipeline and stage. Until S7, publish of a deal form gives 422 `target_not_ready`.

**Outcomes.** `crm_form_submissions.outcome` is `created`, `linked`, `duplicate`, `failed` or `needs_fix`.

**Route ledger.** The new routes have no chat tool until S10. `tests/unit/test_crm_ui_actions.py` accepts `CRM-M10 S10` as a planned owner, and its ceiling rises by the number of new routes. A read route without a tool needs a planned row too, so S2 adds 11 rows (13 to 24). S10 brings the ceiling down again. This is a recorded exception to "the ceiling only goes down".

**Demo of S2.** On the local stack, an admin makes a form through the API, publishes it, and reads it back with its token.

**Verification.** Run `tests/unit/test_crm_forms.py`, `test_crm_forms_r8.py`, `test_public_door.py`, `test_public_door_r8.py`, `test_crm_ui_actions.py`, `test_tenant_coverage.py`, `test_db_engine_seam.py`, `test_flag_reload.py` and `test_studio_fields.py`. The R8 suite uses a second org and a forged token, and it must not skip. Then run `scripts/affected_tests.py --run`.

#### S3 build notes (task 4937, 2026-12-04, after the Opus audit)

These rules close the open points of slice S3. They win over the text above where they differ.

**Scope of S3.** `GET /f/{token}`, `POST /f/{token}/submit`, the renderer, the member `/preview` route, and the lead `create` of the target registry. S3 adds no migration. Consent is S4. The script embed, resize and QR are S6. The deal is S7. The notice is S8. The trigger is S3b. UX-1 to UX-8 keep their own rows.

**UX-1 boundary.** S3 takes only these from UX-1. It takes the plain pages (FX-19, FX-20, FX-21, FX-63), the fallback owner and the kept answer of a broken mapping (FX-7, no banner). It also takes the 2000-letter cap (FX-36), the date as typed (FX-37) and the honeypot rule of FX-38. The idempotency key, the retry job, banners and new outcomes stay in UX-1.

**Plain pages.**

- Each page view that the door answers with 404 gives one static HTML page with the same bytes: "This page is not available". An origin refusal, a rate limit and a server fault keep their JSON answers. It names no org and no form. S3 changes `gateway/public_door.py` for this. A failed submit keeps the flat JSON 404.
- A token of an org off the flag, an org in Mirror mode and a deleted form get the same bytes.
- A closed form, and a form past `closes_at`, show "This form is closed" with status 200. A paused form shows its own text with status 200. Their submit returns the flat 404. A handler returns it and never raises.

**Publish rule.** Publish, resume and an edit of a live or paused form give 422 `required_unmapped` unless a required field maps to `first_name`, `last_name`, `email`, `phone` or `mobile`. A post with a phone only uses the phone as the lead name. S3 sets `lead_name` to the phone, because `compute_lead_name` has no phone fallback.

**Dedupe.** Match the lower-case email first, then the phone key against `phone` and `mobile`. Search leads that are not converted, then contacts, newest first. The phone key is the last 10 digits (a recorded risk, FX-80).

| Case | Result | Outcome |
|---|---|---|
| No match | One new lead and its first task | `created` |
| A match | No new record. A note and a task on the match. No field of the match changes | `linked` |
| The same answers from the same match within 10 minutes | The submission row only | `duplicate` |

Two posts at the same time take `pg_advisory_xact_lock` on the org plus the email key, then the phone key, in that order.

**Failed write.** S3 writes the lead inside a savepoint. On failure it writes a minimal lead (name, email, phone, all answers in `description`) with its task, outcome `needs_fix`. A twin of the post gives `duplicate` instead (task 5569, under the UX-1b build notes). If that fails too, it stores the submission as `failed`, logs it and still answers with the thank-you. A `failed` row gets no task in S3, because an activity needs a record. This replaces the S3 task in "Edge cases the backend owns". A failed submission insert answers 503.

**Owner and first task.** The task is `type='task'`, `created_by` is the owner, and `due_at` is today at 00:00 UTC. Round robin skips members who are not active, and moves `rr_cursor` under a row lock for new leads only. With no active member of the rule, the owner is the member who made the form. If that member left too, the owner is the fallback owner of UX-1c (see "UX-1c build notes"). With no active admin, the lead has no owner and no task.

A match gives its task to its active owner first.

**Lead write.** Use `insert_row` with `source='form'`, `compute_lead_name` and `custom_for_create(system=True)`. The lead takes the pipeline of the form and its first open status by position from `crm_lead_pipeline_stages`. A deleted or empty pipeline gives no pipeline and the default status.

**Bot limits.**

- `ft` is an HMAC of the door id and the issue time, from the gateway session secret with its own domain. The public default secret is refused. A missing or false value counts as a fast fill. After 24 hours the page asks for a reload.
- The honeypot is `hp`, with an input name that no field key can take and autofill does not use. A hit answers 200 and writes nothing.
- A fast fill answers 429 `{"error":"too_fast"}` with the text of Decision 2. The contact is `privacy_contact`. With none, the page leaves that part out.
- The daily cap counts the stored submissions of one UTC day under the form lock. The limit for one minute is 60 stored posts for each form. Past that limit the answer is 429 `{"error":"too_many"}`. An `ft` older than 24 hours gets 422 `{"error":"reload"}`.

**Values.** Refuse a NUL byte. Check email, number, date and select option. A phone has 7 to 15 digits. Keep at most 60 unknown keys of 2000 letters, on the submission only.

**Origin and embed (FX-30 corrected).** A post from an embedded page carries the origin of the forms host. So `frame-ancestors` is the only control of the embedding site, and an empty list gives `frame-ancestors *`. With a list that is not empty, the door refuses a post from a browser origin that is not on the list and is not its own. With an empty list, it takes any origin. S3 builds no install check. S6 and UX-5 own it. Its value is for display only, because anyone with the public token can send it.

**Page and preview.** The page has one script with a nonce, `default-src 'none'`, `connect-src 'self'`, `base-uri 'none'`, no product name, a `lang` and a viewport tag. Each value is escaped. An answer that is not 200 keeps what the visitor typed. A redirect inside a frame moves the top window and shows a plain link. `/preview` uses the same renderer with submit off, needs CRM access, and adds a CSP `sandbox` with no script. The route ledger ceiling rises by one.

**Text for Mira (FX-62).** The CRM tools `get_record`, `search_crm` and `get_timeline` wrap the values of form records, notes and tasks with `tool_refusals.data()`. S3 adds the test. The flip waits for a check of the other read paths.

**Flip order.** Do not flip `CRM_FORMS_ORGS` for a real site before S4 and S5 merge.

**Demo of S3.** On the local stack, a visitor fills the page of a published form, and the lead shows in the CRM with its owner and task.

**Verification.** The S2 list, plus `tests/unit/test_crm_public_form.py` and `test_crm_public_form_r8.py` (both new, both in `tests/fences.json`), `test_default_deny_auth.py` and the CRM agent test of the markers. The R8 suites must not skip.

#### S3b build notes (task 5009, 2026-12-05)

These rules close the open points of slice S3b, the "form submitted" workflow trigger. They win over the text above where they differ. The parent pattern is STU-E12a (task 2379, `people.person.updated`). S3b adds no migration and no route, and it does not change a Studio source.

**B1. Emit only after the commit.** `public_form._store` puts a `BackgroundTask` on the thank-you answer. `public_door.finish` keeps it. The door commits `tenant_session` before it returns the answer, so the task runs after the commit. A failed commit gives the flat 404 with no task, so no event goes out.

**B2. The tenant of the task.** `serve` releases the tenant before the task runs. The emit function takes `req.door.organization_id`, binds it with `bind_tenant`, emits, and releases it in `finally`. The org never comes from the body.

**B3. The emit never fails the post.** It never raises, and its log line names the error class only. The bytes of the answer do not change. The event goes out at most once, with no retry.

**B4. The outcomes.** Only `created`, `linked` and `needs_fix` emit. A `duplicate`, a `failed` row, a honeypot hit, each refusal and the member preview emit nothing.

**B5. The event.** The source is `crm` and the type is `crm.form.submitted`. The payload keys are exactly `form_id`, `target`, `record_kind`, `record_id`, `outcome`, `tag` and `organization_id`. `tag` comes only from the checked `_tag()`. The payload holds no text that the visitor typed.

**B6. No actor.** The payload has no `actor` key, because no member acts.

**B7. One seam.** The emit function is in `gateway/core_events.py`, behind `CORE_EVENTS_ORGS`. It joins `EMIT_SITES`, and `catalog.EVENT_TOPICS` gets `{"source": "crm", "event_type": "crm.form.submitted", "label": "Form submitted"}`. `test_core_app_events.py` holds the two lists equal.

**B8. The Trigger panel.** `eventTriggers.ts` adds the source "CRM forms" with its one type. `TriggerPanel.tsx` shows one help line for it, and `setSource` clears an event type of another source. The option shows only when `GET /crm/mode` answers `forms: true`. A stored `crm` row always shows, and never as retired.

**B9. No event filter.** S3b adds no filter. A condition step tests `trigger.form_id` or `trigger.tag`.

**B10. No author check.** The dispatcher runs no author check for `crm`, because the payload holds ids only. An open question for the owner: a workflow author with no CRM access gets these ids in the run.

**Done when.** A post that makes or links a record starts each published workflow of the org with a `crm.form.submitted` trigger. A post with any other outcome starts nothing. With `CORE_EVENTS_ORGS` off, nothing goes out. A run also needs the org on `WORKFLOW_UNATTENDED_ORGS`. With only the first flag, the event goes out and no workflow starts.

**Demo of S3b.** On the local stack, a workflow has the trigger "CRM forms" and "Form submitted". A visitor posts the live form, and one run of the workflow shows with the form id, the record id and the tag.

**Verification.** `tests/unit/test_crm_public_form.py`, `test_crm_public_form_r8.py`, `test_core_app_events.py`, `test_people_events_r8.py`, `test_workflows_triggers_r8.py`, `test_public_door.py`, `test_public_door_r8.py`, `test_flag_reload.py` and `test_workflows_start_run_org_fence.py`. Also the `tests/unit/*_scan.py` files, `test_doc_names_resolve.py`, `scripts/sort_fence_lists.py --check` and vitest for `src/app/workflows`. The R8 suites must not skip. The R8 test proves that the record is visible when the event goes out.

#### S4 build notes (task 1439, 2026-12-04, after the Opus audit)

These rules close the open points of slice S4, the consent record. They win over the text above and over CRM-M11 where they differ. S4 builds items 1, 2 and 6 of CRM-M11 "Done when". It adds no route.

**Scope of S4.** S4 builds the table `crm_consents` and the wording module. It adds the notice and the box to the page and the preview. It adds the version check of a post and the `privacy_contact` rule.

S4 sends no mail. It adds no read route, no chat tool and no builder UI. Suppression, unsubscribe and the Zoho opt-out map are not S4.

**B1. The table.** `crm_consents` holds one consent fact of one submission. The columns are these:

- `id`, `organization_id`, `form_id`, `submission_id` and `created_at`.
- `purpose`, with a CHECK for `enquiry_notice` and `marketing_email`.
- `wording_version` and `wording_text`. The text is the rendered text that the visitor saw.
- `email` (lower case, or null) and `phone_key` (the dedupe key of S3, or null).
- `record_kind` and `record_id`, with no foreign key, because a record delete must not touch a consent row.
- `confirmed_at`, null.

Each submission that the gateway stores gets one `enquiry_notice` row. It gets a `marketing_email` row only for a valid tick (B6). The table has no `address_hash` column, and no column has the name of a member column.

**B2. Append only.** Only `routes/crm/public_form.py` inserts a consent row. Only a merge of two records (`routes/crm/merge.py`) updates one, and it moves the record id only. Only the cascade of an org purge and `routes/crm/form_erase.py` (UX-7b, task 5017, D1) delete one.

The fence is a static scan and an R8 test. S4 adds no trigger.

- The key to the submission is `(organization_id, submission_id)`, and the key to the form is `(organization_id, form_id)`. Both are ON DELETE NO ACTION.
- The submission key needs a unique index on `crm_form_submissions (organization_id, id)`. The migration adds it.
- The purge of an org still completes: NO ACTION checks at the end of the statement, after the cascade removes the three tables.

**B3. The wording.** One server module, `routes/crm/form_consent.py`, holds wording v1 word for word, with the note "Not read by a lawyer". A test pins the hash of each version.

- `{org}` is the `display_name` of the organization of the door. `{contact}` is `privacy_contact` of the form.
- The page sends `consent.notice_version` as `v1:<short hash of the rendered texts>`. The rendered texts are the notice and the box, with `{org}` and `{contact}` filled in.
- A post with no version, or with a version that does not match the texts now, gets 422 `{"error":"reload"}` and writes nothing.
- The server never stores a text or a version from the client. It stores its own rendered text and its own version.

**Where the version check sits.** A post runs the checks in this order:

1. The JSON body, then the form and its state.
2. The honeypot, then the fill time `ft`.
3. The notice version, then the values.
4. The store, with the limits.

The honeypot stays first, so a bot hit still gets the thank-you. The fill time comes before the version, so a fast fill keeps its honest message. The version comes before the values, so a stale page reloads before the visitor corrects a field. The limits count stored rows only, so a refused post never counts.

**B4. The privacy contact.** Publish, resume and an edit of a live or paused form give 422 `privacy_contact_required` when the form has no `privacy_contact`. A value that is not an email address gives the same code on every save.

- A live form with no `privacy_contact` shows the paused page with status 200. Its submit gives the flat 404.
- The server never uses the address of a member in place of the contact.
- The builder of S9 (task 4942) has the `privacy_contact` field. Task 5201 (S9b) adds the words for this refusal and the wording view. See "The builder (UI)".

**B5. The page.** The notice shows on each live form and on `/preview`. It does not show on a closed or a paused page.

- The box shows only when `show_marketing_box` is true and the form has a field of type `email`. The box is never ticked at the start.
- The box input has a reserved name that no field key can take, as the honeypot has.
- The page escapes each value of the notice and the box.
- A visitor never sees "Not read by a lawyer". A member gets it in `consent_wording` `{version, note, notice, box}` on the `Form` object. `notice` is null while the form has no contact. S4 adds no route for it.

**B6. The record of a post.** `consent.marketing` counts only when three things are true. The value is the JSON `true`, the box showed, and the post holds a valid email. Any other value stores no marketing consent, and it is not an error.

- The consent rows go in the savepoint of the submission row. A failed insert answers 503, and nothing stays.
- The outcomes `created`, `linked`, `duplicate`, `needs_fix` and `failed` each get their rows.
- A honeypot hit, a fast fill, a cap, a limit and each refusal write nothing.
- The bytes of the answer do not change with the tick or with a match.

**B7. A tick is a record, not a permission to send.** `confirmed_at` stays null. No send path may treat a null `confirmed_at` as a permission to send. S13 or a double opt-in of v2 owns the confirmation. S4 sends nothing.

**B8. Keep, erase and law.**

- A member purge, a record delete and the CRM start over keep the consent rows. `crm_consents` joins `core.RESET_KEEPS`.
- UX-7 (task 5017) owns the erasure of a person. It also decides if a delete of a submission deletes its consent rows.
- No real person submits a form before the lawyer reads wording v1 (D175.4). The retention period is not set.
- Suppression and unsubscribe are S13. The Zoho `Email_Opt_Out` map has its own row in CRM-M11, and stays open.

**Demo of S4.** On the local stack, a visitor posts a live form with the box ticked, and two consent rows show. A post with the box unticked gives one row. A capture shows the page with the notice and the box.

**Verification.** The S3 list, plus `tests/unit/test_crm_consent.py` and `test_crm_consent_r8.py` (both new, the R8 suite in `tests/fences.json`). Also run `test_tenant_coverage.py`, `test_org_purge_tenant.py`, `test_crm_reset_r8.py`, `test_admin_member_purge.py`, `test_tenant_policy_nullif.py` and `test_tenant_policy_empty_setting_r8.py`. The R8 suites must not skip.

#### S5 build notes (task 4938, 2026-12-04)

These rules split slice S5 into two pull requests. They win over the text above where they differ.

**Why two parts.** The name `forms.metorite.com` already resolves. So a merge of a Caddy site for it makes the host live at the next release. The Caddy part waits for the owner.

**S5 A (this pull request).** It adds the names, the helper and the local host. It touches no file under `deploy/`.

- `forms_host` is a field of `Brand` in `acb_common/brand.py`. Metorite has `forms.metorite.com` and Aroh has `forms.aroh.si`. The owner must confirm the Aroh name before an Aroh site goes live. Both `brand.ts` copies hold the same table.
- The setting `forms_public_base_url` (env `FORMS_PUBLIC_BASE_URL`, default `""`) overrides the host. It is not `PUBLIC_API_BASE_URL`, because the API host and the forms host are different hosts.
- `brand.forms_base_url()` is the one reader. It gives the override with no final slash. With no override, it gives `https://<forms_host>`. With no host, it gives `""`.
- `scripts/dev_up.sh` sets `FORMS_PUBLIC_BASE_URL=http://localhost:<gateway port>` on the local gateway. The local gateway serves `/f/*` itself.
- Without `GATEWAY_SESSION_SECRET`, the local gateway reads the public default secret. The fill token `ft` then has no key, and each local post answers `too_fast`. So `dev_up.sh` sets a local secret, made from the random token of the stack. The repo holds no value of it.

**S5 B (a later pull request).** It adds the Caddy sites under `deploy/`. It waits for the owner's `CADDY-AUTH-APPROVED` line in `.claude/OWNER_GRANTS.md`. These rules bind it:

1. The site sends only the door forms to `127.0.0.1:8080`: `GET` or `HEAD /f/<token>`, `POST /f/<token>/submit` and `GET` or `HEAD /f/embed.js`. The match reads the raw request target. Each other request gets 404.
2. The site removes `Cookie`, `Authorization`, `X-User-Email`, `X-User-Role` and `X-Actor-Via` before it sends a request upstream. It removes `Set-Cookie` from each answer.
3. The site sets `X-Real-IP` to `{remote_host}`.
4. The GCP test VM sets `FORMS_PUBLIC_BASE_URL` to its own forms address.

**B5. Member routes.** S5 changes no member route. S6 serves `GET /crm/forms/{id}/embed`. S6 makes `hosted_url` as `forms_base_url() + "/f/" + token`.

**Done when (S5 A).** `brand.py` and both `brand.ts` copies hold `forms_host` for both brands. `forms_base_url()` gives the override, the brand host or `""`. A local post of a published form through the gateway makes a lead, and does not answer `too_fast`. `tests/unit/test_forms_host.py` passes and is in `tests/fences.json`.

**S5 B as built (2026-12-04, fixed 2026-12-05).** The forms site is `forms.metorite.com` in `deploy/hostinger/caddy/Caddyfile` and `forms.{{BASE}}` in `deploy/gcp/caddy/Caddyfile.template`. Each site has one allowlist line, `@notform expression ...`, and `respond @notform 404`. The line reads `{http.request.orig_uri}`, the target as the client sent it, with its query. Three forms pass: `GET` or `HEAD /f/<token>`, `POST /f/<token>/submit`, and `GET` or `HEAD /f/embed.js`. `<token>` is the 43 characters of `public_door.TOKEN_RE`.

**Why the raw target (review P1, 2026-12-05).** The first rule, `not path_regexp ^/f/[^/]`, read the cleaned, decoded path. Caddy sends the raw target upstream. So `DELETE /settings/llm/enabled-models/../../../../f/abc` passed the rule and reached the stub with its dot segments. The token set has no `.` and no `%`, so a dot segment or an escape never passes the new line.

**The live check (2026-12-05).** A live check with Caddy 2.11.4, a stub upstream on loopback and `curl --path-as-is` gave 404 for 40 requests, and the stub saw none of them. They include `/x/../f/abc`, `/internal/../f/abc`, `/a/%2e%2e/f/abc`, `/a/..%2ff/abc`, that `DELETE`, `OPTIONS` and `POST /f/<token>`. The page, the page with `?tag=`, the submit and `embed.js` reached the stub with no cookie, no `Authorization` and no identity header. `tests/unit/test_forms_host.py` holds each request.

**The GCP site.** The GCP render sets `FORMS_PUBLIC_BASE_URL` to `https://forms.<base>`. On aroh-prod that is `forms.aroh.si`, and it needs a DNS record before it serves. `Caddyfile.staging` has no forms site.

**Owner steps for S5 B.** (1) Add the `CADDY-AUTH-APPROVED` line that `tests/unit/test_caddy_auth_gate.py` prints. (2) Merge, and the next release installs the site. `forms.metorite.com` resolves already, so the release gets its certificate. (3) For Aroh, confirm the name `forms.aroh.si`, then add its DNS record to the static IP.

**Done when (S5 B).** The owner's line covers the new Caddyfile. Each request to the forms host that is not a door form gets 404. A dot segment or an escape in the raw target also gets 404. A request to `/f/<token>` reaches the gateway with no cookie, no `Authorization` and no identity header.

**Demo of S5 A.** On the local stack, a visitor opens `http://localhost:<gateway port>/f/<token>`, sends the form, and the lead shows in the CRM.

#### S6 build notes (task 4939, 2026-12-05)

These rules close the open points of slice S6, the script embed, the links and the QR code. They win over the text above where they differ. S6 adds no migration and no flag. It touches no file under `deploy/`.

**Scope of S6.**

1. `GET` and `HEAD /f/embed.js` serve `public/embed/form.js`. The route sits in `routes/public_door.py`, before `/f/{token}`, and it is in both `PUBLIC_ROUTES` sets.
2. The hosted page posts its height to the parent page (B1).
3. `GET /crm/forms/{id}/embed` gives the codes, the links and the QR addresses.
4. `GET /crm/forms/{id}/qr.svg?tag=` gives one QR image.
5. The Embed tab of the builder comes back, with "Make new code". The port is by hand from commit `aa0021d995`.
6. The two new member routes get planned rows `CRM-M10 S10`. Task 4943 pays them.

**B1. Resize.** The script of the live page posts only when the query holds `embed=1` and `window.parent !== window`.

- The server picks the target origin. With an allowed list, it takes the `origin` query value only when the list holds it. Else the page posts nothing. A page with a list never posts to `*`.
- With an empty list, the target is the `origin` value when it is a valid origin, else `*`.
- The payload is `{type, token, height}` and nothing more. The token comes from `location.pathname`. The script measures the content element with a `ResizeObserver`.
- A 200 answer with `ok:true` posts `form:done` by the same rule.
- The closed, the paused and the 404 pages run no script. The bytes of the 404 page do not change. The CSP does not change, because the code sits in the one script with the nonce.
- `form.js` takes a message only when `event.origin` is the forms host and `event.source` is its own frame.
- The plain iframe code has a fixed height.

**B2. FX-30.** `frame-ancestors` holds exactly the allowed list. An empty list gives `*`. A test holds it.

**B3. Context.** Both sides strip the context. `form.js` sends `page_url` as the origin and the path plus the `utm_*` keys only. It sends `referrer` as the origin and the path.

`public_form._context` does the same again. It takes `http` and `https` only, drops a user part, and caps a URL at 2048 letters and a utm value at 200. `form.js` stays under 3072 bytes.

**B4. The script route.** `/f/embed.js` reads the file once from the checkout and keeps the bytes. It reads no database, no flag and no cookie. The answer is `application/javascript`, `nosniff` and `Cache-Control: public, max-age=300`.

The gateway and the workbench run from one checkout (`/opt/acb/app`), so the file is there. A missing file gives a plain 404 and a log line, and the next request tries again.

**B5. Bad characters.** `_context` drops each value with a NUL, a C0 control character or a lone surrogate. It does this on the page read and on the store. So a link with `utm_source=%00` does not block a submit.

The encoded context has a byte bound, so it cannot push a long form past the 16 KiB cap. The answers keep their 400.

**B6. The QR library.** The gateway uses `segno`. The browser draws no QR code and builds no snippet.

**Member routes.** Each route has the CRM gate, `CRM_FORMS_ORGS` and the tenant seam of the other reads.

| State | `/embed` and `/qr.svg` |
|---|---|
| `live`, `paused` | 200. The stored token, so a paused form keeps its code |
| `draft` | 409 `form_not_live` |
| `closed` | 409 `form_closed` |
| Flag off, deleted, another org | 404 |
| `forms_base_url()` is empty | 503 `forms_host_missing`. A link is never relative |

- The base is `forms_base_url()`. `hosted_url` is the base plus `/f/` plus the token.
- `links` holds one link with no tag, and one link for each source tag (`?tag=`). `qr` holds the same tags.
- The script code is `<script src="{base}/f/embed.js" data-form="{token}" async></script>`. The server escapes each attribute value.
- `/qr.svg` gives 422 `unknown_tag` for a tag that the form does not hold. The answer is `image/svg+xml`, `nosniff` and `Content-Security-Policy: default-src 'none'`.

**Done when.** A live form gives its codes, its links and a QR image for each tag. A draft, a closed form, a dark org and another org get the codes of the table. A listed parent gets resize messages, and an unlisted parent gets none. The script stores `page_url` and `referrer` as an origin and a path, and five utm keys.

**Demo of S6.** On the local stack, an admin opens the Embed tab of a live form. The tab shows the script, the iframe code, a link and a QR code for each tag. "Make new code" replaces the token.

**Verification.** `tests/unit/test_crm_form_embed.py` (new, in `tests/fences.json`), `test_public_door.py`, `test_public_door_r8.py`, `test_crm_forms.py`, `test_crm_forms_r8.py`, `test_crm_public_form.py`, `test_crm_public_form_r8.py`, `test_default_deny_auth.py`, `test_crm_ui_actions.py`, `test_chat_parity.py`, `test_forms_host.py` and `test_doc_names_resolve.py`. Also the `tests/unit/*_scan.py` files, `scripts/sort_fence_lists.py --check`, and vitest for `src/app/crm` and `src/lib`. The R8 suites must not skip.

#### S7 build notes (task 4940, 2026-12-05)

These rules close the open points of slice S7, the Deal target. They win over the text above where they differ. S7 adds no migration and no flag. It ships dark behind `CRM_FORMS_ORGS`.

**Scope of S7.** The `create` of the `deal` target, in the new module `routes/crm/form_deal.py`. The publish checks of a deal form. The words of the new code in the builder. S7 does not call `create_record`, because that function opens its own session.

**B1. The form row.** `public_form._FORM_COLUMNS` reads `deal_pipeline_id` and `deal_stage_id`. `SubmitContext` carries both.

**B2. Publish of a deal form.** Publish, resume and a PATCH of a live or paused deal form need a pipeline and a stage.

- No pipeline, or a pipeline that is not in the org, gives 422 `pipeline_not_found`.
- No stage, or a stage of another pipeline, gives 422 `stage_not_in_pipeline`.
- A stage of the type `won` or `lost` gives 422 `stage_closed`. The builder shows words for it.
- A draft save keeps the S2 checks only.

**B3. The publish rule of a deal.** `name_keys` of `DEAL` is `contact.email`, `contact.phone` and `contact.mobile`. A deal form needs a required form field mapped to one of them. `contact.first_name` stays a required field of the target.

**B4. A stage or a pipeline that is gone at post time.** A post is never lost.

- A stage that is gone or closed: the deal starts in the start stage of the form's pipeline.
- A pipeline that is gone: the deal starts in the start stage of the default deal pipeline.
- Each of these gives the outcome `needs_fix`.

**B5. The rule of a live form.** When B4 applies, the first task names the missing stage and tells the owner to change the form. WF-2a lets a CRM admin change the stage of a live form.

**B6. The contact and the company.**

- The contact locks are the locks of the lead target: the email key, then the phone key. So a lead post and a deal post for one person run one after the other.
- The match is the email first, then the phone key, on contacts only, newest first.
- A matched contact never changes. A lead is never converted or changed, and `deals.lead_id` stays empty. When an open lead matches the person, the task body names it.
- The company is the one with the same `lower(btrim(name))`, oldest first. An advisory lock on the org and the name keeps two posts from making two companies.
- With no company text, the deal takes the company of the matched contact, or none.
- `core.link_deal_contact(is_primary=True)` links the contact to the deal.

**B7. A duplicate.** For a matched contact, `recent("deal", d)` runs over each deal linked to the contact. A hit is `duplicate`, and the post writes nothing.

Else a new deal goes in, with `record_kind` `deal`. The outcome is `linked` when the contact existed, `created` when it is new, or `needs_fix` (B4 or a broken mapping).

**B8. The owner and the first task.**

- `form_lead.add_activity` takes `deal` as a record kind. There is one helper.
- The deal owner comes from the form rule. A round robin moves once for each new deal.
- A matched contact keeps its owner. A new contact and a new company take the deal owner.
- The first task goes on the deal, due today at 00:00 UTC, with the summary as its body.

**B9. The values.**

- The deal name is `deal.name`, else the company name, else the contact name, else the phone or the email.
- The win chance is `entry_probability()` of the stage in the pipeline.
- The source of each new record is `form`.
- The currency is `currency.DEFAULT_CURRENCY`, because the app holds no org currency.
- `custom_for_create(system=True)` runs for the deal, the contact and the company.

**B10. A failed write.** The full write runs in a savepoint. When it fails, a minimal write runs in a new savepoint. It writes the contact, the deal and the task. The deal holds every answer in `description`, at most 8000 letters.

The minimal write makes no company, and its outcome is `needs_fix`. When that fails too, the pipeline stores `failed`, as for a lead. S7 builds no retry job. A twin of the post gives `duplicate` before the minimal write (task 5569, under the UX-1b build notes).

**Tenancy (R5).** Each statement runs in the session of the door, bound to the org of the token row. No body key names an org. The thank-you bytes are the same for each outcome. A Mirror org keeps the flat 404. The consent rows and the event `crm.form.submitted` carry `record_kind` `deal`.

**Done when (S7).** Done-when 12 holds. A post that is not a duplicate makes one deal. A second post of the same person reuses the contact. Two posts at the same time make one contact and one company. Company B matches nothing under the app role.

**Demo of S7.** On the local stack, an admin publishes a deal form. A visitor posts it, and the deal shows in the chosen stage with its contact, its company and its task.

**Verification.** `tests/unit/test_crm_public_form_deal.py` (new, R8, in `tests/fences.json`), `test_crm_public_form.py`, `test_crm_public_form_r8.py`, `test_crm_forms.py`, `test_crm_forms_r8.py`, `test_crm_consent.py`, `test_crm_consent_r8.py`, `test_core_app_events.py`, `test_crm_ui_actions.py`, `test_chat_parity.py`, `test_db_engine_seam.py`, `test_tenant_coverage.py` and `test_doc_names_resolve.py`. Also the `tests/unit/*_scan.py` files, `scripts/sort_fence_lists.py --check`, and vitest for `src/app/crm`. The R8 suites must not skip.

**Later (v2).** Popup and slide-in embeds. Show and hide rules, and URL prefill of visible fields. A view counter with no cookie. File upload with a scan, and double opt-in for a ticked marketing box. After v2: more than one step, and progressive profiling. Profiling needs a visitor cookie, and D246.4 forbids it.

**Slice ladder (D211).** Each slice ships dark behind `CRM_FORMS_ORGS` (read in `routes/crm/flags.py`). Each slice has one task under task 4933. The slice tasks are in the table.

| Slice | Task | Rung | Tier | Scope |
|---|---|---|---|---|
| S1. The public door (O1) | 1506 | 1 | HIGH | Token table, definer lookup, shared limiter, Origin check, 16 KiB cap, flat 404, no cookie |
| S2. Form store and member routes | 4936 | 1 | HIGH | `crm_forms`, `crm_form_submissions`, the widened source CHECK, the target registry, the member routes (see S2 build notes). BUILT 2026-12-04, in review, migration 612 |
| S3. Hosted page and submit, Lead target | 4937 | 1 | HIGH | `GET /f/{token}`, the submit route, the target registry pipeline, dedupe, owner rule, first task, bot limits (see S3 build notes). MERGED 2026-12-04 (PR #3609), no migration |
| S3b. "Form submitted" trigger | 5009 | 1 | STANDARD | The event `crm.form.submitted` on the one workflow engine (see S3b build notes). BUILT 2026-12-05, in review, no migration, dark behind `CORE_EVENTS_ORGS` |
| S4. Consent record | 1439 | 1 | HIGH | `crm_consents`, wording v1 "Not read by a lawyer" (CRM-M11 items 1, 2 and 6, see S4 build notes). MERGED 2026-12-05 (PR #3680), migration 622 |
| S5. Forms host | 4938 | 1 | STANDARD | `forms_host` in `brand.py` and `brand.ts`, the Caddy sites, a local dev host. DNS is an owner act (see S5 build notes). Part A MERGED 2026-12-05 (#3714), no migration. Part B MERGED 2026-12-10 (PR #3739). The public host answers, and `/f/embed.js` gives 200 there |
| S6. Script embed, link and QR | 4939 | 2 | HIGH | `embed.js`, resize, `page_url`, `referrer`, utm, QR SVG (see S6 build notes). MERGED 2026-12-05 (#3776), no migration, dark behind `CRM_FORMS_ORGS` |
| S7. Deal target | 4940 | 2 | HIGH | Contact, company and deal in one tenant session, stage checked against the pipeline (see S7 build notes). MERGED 2026-12-05 (#3809), no migration, dark behind `CRM_FORMS_ORGS` |
| S8. Notice in the bell | 4941 | 2 | STANDARD | A CRM provider in the shell needs feed (hand-off to WS-44, see S8 build notes). MERGED 2026-12-05 (#3835), no migration, dark behind `CRM_FORMS_ORGS` |
| S9. Builder UI and Embed tab | 4942 | 3 | STANDARD UI | Built by gcp-amr from this section. It raises the CRM chat debt from 0 to 9 until S10. The owner previews it. S9b (task 5201) adds the privacy contact refusal and the consent wording view, built, in review |
| S10. Chat tools | 4943 | 3 | HIGH | One tool for each route. It clears the chat debt in `test_chat_parity.py`. S10a: the five reads, MERGED 2026-12-05 (#3847), no migration, dark behind `CRM_FORMS_ORGS`. S10b (task 5352): the seven writes, BUILT 2026-12-05, in review, no migration, dark behind `CRM_FORMS_ORGS`. The owner approves the merge of its `_LISTED_WRITES` entry. See S10b build notes |
| WF-6a. Build a form by talking | 5905 | 1 | HIGH | A draft saves from the chat with no card, the open editor follows the chat, and the chat knows the open form (see WF-6a build notes). BUILT 2026-12-10, in review, no migration, dark behind `CRM_FORMS_ORGS` |
| S11. Tablet mode | 4944 | later | STANDARD | The form clears after each visitor |
| S12. Studio target | 5010 | later | HIGH | A manifest target with one action, after S7 |
| S13. Confirmation mail (CRM-M12) | 1440 | 2 | HIGH | `confirmation_mail {enabled,subject,body}` on a form, the queue, the checks, and items 3 and 4 of CRM-M11. Dark: it needs `CRM_FORMS_ORGS` and `CRM_FORMS_MAIL_ORGS`. Sub-slices: S13a 5348, S13b 5349, S13c 5350, S13d 5351 ("S13 build notes") |

**Done when (S1 to S7).**

1. A valid token reaches one org. A forged token, or the token of another org, gives a flat 404 and writes nothing.
2. The gateway refuses the 11th post in a minute from one address, across two processes. The number is a working default.
3. The public routes set no cookie and read none.
4. A post with a valid token makes one lead in the right org and pipeline. The lead has its owner from the rule, one first task and one submission row.
5. A second post with the same email or phone links to the same person. The answer is the same byte for byte.
6. A honeypot hit and a fill under 2 seconds write nothing. The honeypot hit answers 200. The fast fill answers with the honest message.
7. A post from an Origin that is not on the list gives 403. A form with `allowed_origins` sets `frame-ancestors` to that list.
8. The daily cap gives 429 `form_full`. A closed form, and a form past `closes_at`, give a flat 404 on submit. The page answers 200 with "This form is closed".
9. A Mirror org gives 409 on a form write. The flag off gives 404.
10. A second org reads no form (R8). A non-admin publish gives 403.
11. The script embed stores `page_url`, `referrer` and five utm keys. A parent origin that is not on the list gets no resize message.
12. The Deal target makes one contact, at most one company and one deal in the chosen stage. "One deal" means one deal for each post that is not a duplicate. A second post reuses the contact. A stage of another pipeline gives 422 at save time.

**Fence.** `tests/unit/test_public_door.py` and `tests/unit/test_public_door_r8.py` (S1), `tests/unit/test_crm_forms.py` and `tests/unit/test_crm_forms_r8.py` (S2), `tests/unit/test_crm_public_form.py` and `tests/unit/test_crm_public_form_r8.py` (S3), `tests/unit/test_crm_form_embed.py` (S6), `tests/unit/test_crm_public_form_deal.py` (S7). All are planned. The R8 suites use a second org and a forged token.

**Owner and board points.** None blocks the dark build.

- The owner flips `CRM_FORMS_ORGS` after the preview (D218). `PUBLIC_DOOR_ORGS` must hold the org too. `CRM_FORMS_MAIL_ORGS` turns the mail on, and only the owner flips it. The owner adds the DNS record and the Caddy block of the forms host. The host name comes from the brand (S5, task 4938). A customer of the Aroh build reads Aroh.
- D175.4 binds: the lawyer reads wording v1 before the first real submission. No form goes live for a real person with wording that a lawyer did not read. The note "Not read by a lawyer" marks v1 until then.
- The board links S1 to task 1506 and S4 to task 1439.

#### S8 build notes (task 4941, 2026-12-05, after the Opus audit)

**Status: BUILT 2026-12-05, in review, no migration, dark behind `CRM_FORMS_ORGS`.** The read is `activities.my_form_records`, and the provider is `needs._crm_forms`. Fences: `TestTheFormBell` in `tests/unit/test_shell_needs.py`, and `tests/unit/test_crm_form_bell_r8.py` (R8).

**Scope.** A needs provider for CRM in `routes/shell/needs.py`, and the UI lists that draw the new kind. No migration, no new route, no new flag, no CRM bell.

- **Item.** One row for each lead, contact or deal that has an open form task of this member. The read takes `crm_activities` of the organization where `lower(created_by)` is the member, `completed_at` is null, `type` is `task` and `meta->>'source'` is `form`. It gives one row for each record, newest first, and at most one more than the cap.
- **No date filter.** The row clears when the member completes or deletes the task. There is no read state and `act` is null.
- **Outcomes.** `created`, `linked` and `needs_fix` make a task, so they show. `duplicate` makes none. A `failed` submission has no record and no task. UX-1c (task 5558) gives its row to a CRM admin.
- **Names.** Source `crm_forms`, app `crm`, feature `crm`, kind `form_record`, id `crm_forms:<record kind>:<record id>`. The title is the task subject and the detail is the record name.
- **Gates.** The forms flag with the CRM switch, then CRM access. A refusal reads `absent` and sends no SQL, and never reads `failed`. The read lives in `routes/crm`, so the provider writes no SQL.
- **No feed card.** The provider emits no signal.
- **Defaults the owner can change.** A repeat post by a known person rings the bell. Only the task owner gets the row.

**Done when.** A post gives its task owner one row that opens the record, and another member gets none. Completing the task removes it. Two open form tasks on one record give one row. A second organization sees none. The bell and the Needs you card draw it.

#### S10 build notes (task 4943, 2026-12-05, after the Opus audit)

**Tier.** HIGH, with a full review. A chat tool can make a public write door live, and a delete tool is HIGH (CRM-M2).

**S10a, the reads.** Five tools in `apps/agents/agent-crm/agents.py`:

- `crm_list_forms` sends `GET /crm/forms`.
- `crm_form_targets` sends `GET /crm/forms/targets`.
- `crm_get_form` sends `GET /crm/forms/{id}`.
- `crm_form_submissions` sends `GET /crm/forms/{id}/submissions`, newest first. "Show today's form leads" pages back and stops before today.
- `crm_form_embed` sends `GET /crm/forms/{id}/embed`.

Rules for S10a:

- The tool fences each form name, label, option, `tag`, `utm` and `page_url` with the fence of `acb_common.tool_refusals.data` (FX-62). A visitor writes `utm`, `tag` and `page_url`.
- The answer never shows the token of a live form.
- With the flag off, the tool relays the 404 in words, as the tools of `CRM_FIELD_STUDIO_ORGS` do. S10a adds no filter seam.
- Each manifest row names its tool. The CRM chat debt drops by 3, and the planned ceiling drops by 5.
- A test proves that a live chat turn loads each new tool (CRM-M2 done-when 6).

**Built as (S10a, 2026-12-05).** The five tools are in `apps/agents/agent-crm/agents.py` and in `own_tool_scope`. The `crm-records` pack does not hold them. Three points differ from the notes above:

- The CRM chat debt dropped by 4, from 12 to 8. The Embed tab sends `GET /crm/forms/{id}/embed`, so `crm_form_embed` paid a UI action too. The planned ceiling dropped by 5, from 27 to 22.
- Each code and each share link of `/embed` holds the token. So `crm_form_embed` gives no code and no share link. It gives the link of the Embed tab, and the address of each QR image of the member route. `crm_get_form` gives the link of the editor and of the preview page.
- A tool takes the id of a form or its exact name. A name reads the list first, and two forms of one name get a question.

Fences: `tests/unit/test_crm_form_tools.py` and `tests/unit/test_crm_form_tools_r8.py`.

**S10b, the writes.** The owner said yes (answer a235d46f on task 4943). Proposal: create, update and pause on a card. Publish, close, rotate and delete always ask (D164), and a held chat drops them (D169). Each tool sends the body as the UI does, and relays each 422 code. It checks no field or target itself. The preview page and `qr.svg` are class X, because `crm_get_form` and `crm_form_embed` give their links.

#### S10b build notes (task 5352, 2026-12-05, after the Opus audit)

The owner said yes to the S10b proposal (answer a235d46f on task 4943). Point 3 of that answer keeps the preview page and the QR image in the app, so they become class X. Tier: HIGH, with a full review. No migration and no route change. The tools ship dark behind `CRM_FORMS_ORGS`.

**The tools.** Seven writes in `apps/agents/agent-crm/agents.py`, after the S10a block. Each one is in `_TOOLS`, `config.json` and `instructions.md`. No pack held them until WF-6a.

| Tool | Route | Ladder (D164) |
|---|---|---|
| `crm_create_form` | `POST /crm/forms` | card. Since WF-6a, none for a draft, but for the owner rule of its build notes |
| `crm_update_form` | `PATCH /crm/forms/{id}` | card. Since WF-6a, none for a draft, but for the same rule |
| `crm_pause_form` | `POST /crm/forms/{id}/pause` | card |
| `crm_publish_form` | `POST /crm/forms/{id}/publish` | always asks |
| `crm_close_form` | `POST /crm/forms/{id}/close` | always asks |
| `crm_new_form_link` | `POST /crm/forms/{id}/rotate-token` | always asks |
| `crm_delete_form` | `DELETE /crm/forms/{id}` | always asks |

**Rules for each tool.**

- Copy `crm_rename_records` for the shape: read first, show one card, and write only on Approve. Copy `crm_delete_view` for the delete.
- Each tool calls `request_confirmation` with no `non_interactive_default`. So a run with no card writes nothing.
- Each tool uses `@_annotate_risk(destructive=True, idempotent=False, open_world=True)` with no `card_write`. So a held chat drops all seven (D169). A later slice can add create, update or pause to `egress.HELD_CARD_WRITE_TOOLS` only on an owner answer.
- An "always asks" card names its effect in plain words:
  - Publish: "The public link takes posts from now on."
  - Close: "Visitors see 'This form is closed'. It cannot open again."
  - New link: "Each pasted code and each printed QR stops at once."
  - Delete: "The submissions stay. Old links show 'This form is not available'."
- A tool takes the id or the exact name of a form, through `_form_pick`.
- Before the card, the tool reads `GET /crm/forms/{id}`. A 404 gets the S10a words and shows no card. `_is_mirror()` refuses Mirror mode in words before the card.
- `crm_update_form` sends only the keys that change, and the `version` of that read. The card shows the value before and after for each key.
- `crm_create_form` sends a `FormIn` body. The card shows each field whole, through `_held_fields_block`. A card that is cut refuses.
- The tool checks no field, target, origin or role itself. The route is the one gate. The tool relays each refusal in words, with its code: the 403 `not_crm_admin` ("Ask a CRM admin."), each 422 code of `forms.py`, and each 409 code (`version_conflict`, `form_live`, `form_closed`, `form_not_live`, `door_missing`). A `mirror_mode_create` goes through `_mirror_message`.
- No answer shows a token. The publish answer and the rotate answer hold one. The tool prints only the fields that `_form_lines` names, and the link of the Embed tab.
- `crm_delete_form` calls `_request("DELETE", path)` and reads no JSON, because the route answers 204 with no body.
- `crm_delete_form` adds one `_LISTED_WRITES` entry for `DELETE /crm/forms/<canonical UUID>`, and its line in `apps/AGENTS.md`. **OWNER-GATE:** the owner approves the merge of this entry (`apps/AGENTS.md`, the listed writes).

**Class X.** `GET /crm/forms/{id}/preview` and `GET /crm/forms/{id}/qr.svg` become class X, with a new reason constant: "A page or an image for the browser. `crm_get_form` and `crm_form_embed` give its link." The manifest header names this kind.

**Ledger.** The CRM chat debt drops from 8 to 0. The planned ceiling drops from 22 to 13: seven tool rows and two class X rows. The comment of each number names task 5352.

**Done when (S10b).**

1. Each of the seven tools shows one card before any write. A decline writes nothing. A run with no card writes nothing.
2. A held chat that read outside mail holds none of the seven tools.
3. A member who is not a CRM admin gets the words of `not_crm_admin` from publish, pause, close and new link. Nothing changes. The tool makes no role check of its own.
4. Each 422 code and each 409 code of `forms.py` reaches the member in words, with its code.
5. No answer of any tool holds the token of a form, also after a publish or a new link.
6. The delete answers in words after the 204. Its `_LISTED_WRITES` entry matches only `DELETE /crm/forms/{id}` on the real CRM router.
7. With R8 on a real database: an admin makes, publishes, pauses, closes and deletes a form through the tools. The old token gives the flat 404 after a new link. A second org reads no form, and its form id gets words and no write. The flag off gives words on each tool.
8. A live chat turn loads each of the seven tools (CRM-M2 done-when 6).
9. The CRM chat debt is 0, and the planned ceiling is 13.

**Built as (S10b, 2026-12-05).** The seven tools are in `apps/agents/agent-crm/agents.py`, in `_TOOLS`, `config.json` and `instructions.md`. Four points differ from the notes above:

- One read of `GET /crm/mode` refuses Mirror mode and the flag off before the card (`_forms_write_gate`). It reads the mode as `_is_mirror()` does, and the route leaves out `forms` when the flag is off. So `crm_create_form` also refuses the flag off before its card.
- `crm_delete_form` is the second `_request("DELETE", ...)` site beside `_delete`. The structural fence of `test_crm_agent.py` names both, and the card-order fence of `test_crm_agent_write.py` counts `_request` as a write.
- The listed-writes fence is `test_the_listed_writes_are_exactly_the_nineteen_entries` now.
- The update drops a `version` key of the model, and sends the `version` of its own read.

**Demo (rung 3).** On the local stack, an admin says "make a demo request form" in chat and approves the card. Then the admin asks to publish it and approves that card. The form shows as live in the Forms tab.

**Fences.** `tests/unit/test_crm_form_write_tools.py` (new), the R8 cases in `tests/unit/test_crm_form_tools_r8.py`, and the shared lists in `test_crm_agent.py`, `test_tool_packs_registry.py`, `test_crm_agent_write.py`, `test_held_card_writes.py`, `test_no_egress_tool_audit.py`, `test_delegation_no_egress.py`, `test_crm_ui_actions.py` and `test_chat_parity.py`.

#### WF-6a build notes (task 5905, 2026-12-10)

The owner asked on 2026-12-10, in these words:

```text
ensure that we can do all of this creation from the chat as well, where we can
use the chat interface to build whatever we want, similar to how we do the AI studio
```

Before this slice, each change of a draft showed a card. Tier: HIGH, because it changes the write gate of chat tools. No migration. One route change: a publish may name a `version`.

**A draft is free.** `crm_create_form`, and `crm_update_form` of a form with the status `draft`, write at once. The precedent is `studio_save`, which saves the draft of an app with no card. A draft takes no public post, so the change reaches no outside person. The publish is the gate, and it keeps its card. The manifest class of each route stays B.

**The owner rule.** Review round 3 set it on 2026-12-10:

```text
a draft never asks, except for where visitors are sent, who may show the form, who
answers privacy mail, who owns the leads, and the removal of a question
```

A page or a form answer that the chat read marks no chat, so it can steer a free write. A member then publishes what it planted. So these five ask on a short card, which names only what needs a yes and the keys that save:

- A redirect, the sites, the privacy contact or the owner rule, with a value that differs from the stored one.
- On a new form: a redirect, any site, and a privacy contact or an owner that is not the member.
- A rule of `routing` (WF-2b) that names an owner other than the member, for a choice that does not name that owner already.
- Each question that the change removes. An addition or an edit of a question is free.

A thank-you message, the words, the look, the pipeline, the other rules of `routing`, the tags and the cap stay free. One more case asks: a change with no undo (see "Undo").

**The version of the read.** When the chat gives the `version` that it read, and the form has another one, the tool answers `version_conflict` and writes nothing. A change of `fields` needs that `version` when the form has questions. So an old list of fields drops no question, and it puts back no old label.

**The gate.** `_draft_form_acts_at_once` in `apps/agents/agent-crm/agents.py` is the one gate, and only these two tools call it. It reads two functions of `acb_skills/egress.py`, and a fault shows the card:

- `write_must_show_card`: a chat that read outside text, a delegated run and a run whose mark is not known show the card.
- `member_watches_run`: a run with no person, a WhatsApp run and a member that the run did not verify show the card.

A held chat does not change. The tools say no `card_write`, so the run assembly drops all seven (D169).

**The pack.** Production runs with tool packs on for each organization. In that setting the run drops the `crm_assistant` tool and refuses a hand-off to it. No pack held a form tool, so the normal chat could not build a form. The new pack `crm-forms` holds all 13 form tools, with the owner `crm-assistant`.

- **On.** It follows `crm-records` (`tool_packs.FOLLOWS`), so the production list needs no new line. A dark second pack would do harm: the loader reaches an owner only when each of its packs is allowed. Then each CRM turn would get the hand-off back.
- **Loads by words.** "Make a form", "web form", "landing page form", "lead capture", "embed a form", "add a question to the form" and their like. A bare "form" loads nothing. The pack stays for the next turns, as each used pack does.
- **Loads by the page.** The Forms tab sends the surface `crm-forms`, and that turn loads this pack. Each other tab of the CRM sends `crm`, as before.
- **Stays in its turn.** Most forms ask for an email, and that word loads the mail pack. On production the base holds 71 tools, so the two packs pass the cap of 110. `tool_packs.TURN_KEEPS` then moves the mail pack out, not this one. It acts when "make a form" names the pack. The page, or a use in the last turn, does the same.
- **The words of the turn win.** "Reply to the email from Ravi" on the Forms tab names the mail pack, and it changes no part of a form. Then this pack leaves first, and the next form turn loads it again. "Make the work email question required" keeps it. "Reply to Ravi's email and set the meeting as optional" asks for mail first, so the mail pack stays.
- **One CRM pack closes the hand-off.** The CRM assistant holds the tools of both packs, so a hand-off could log the same call again. While the run holds `crm-records` or `crm-forms`, it refuses a hand-off to `crm-assistant` (`tool_packs.CLOSES_WITH_ONE_PACK`). A load is the way to the other pack.
- **Not in the Studio.** There, a form is a form of an app. `Pack.quiet_on` stops the words on that surface.
- **The gate holds.** A pack call runs in the chat of the member, so `write_must_show_card` reads that chat. `egress.py` does not change.

**OWNER-GATE.** `TOOL_PACKS` is owner-only (`work_plan.md` §6 D4). The `FOLLOWS` entry gives the same effect with no flag, so the owner approves the merge.

**The publish card.** It is the one look of a person at a form before visitors see it. The redirect comes first, with its host alone on a line and then the full address. Then come the sites, the owner, the privacy contact and the rules of `routing`. A rule shows the names of its pipeline and its stage, and its owner. No size cuts these. Then come what an answer becomes, with the names of the pipeline and the stage, the daily cap, the marketing box and the thank-you mail. Each other key with a value shows too, so a new key is never hidden. A resume shows the same card.

Each question is one short line: its label, its type, and whether it is required. The first three choices show, with a count of the rest. The CRM field shows when the words of the question do not say it, as a custom field, or "Your bank PIN" that fills the description. One line names the questions that fill no CRM field. The hint of a question shows while the card has room. So a form of 50 questions fits. When words are cut or left out, the card says so. A form that still does not fit is not published from the chat.

**What a card can hide.** Each value on a form card is one line. A character that a person cannot see, such as U+202E, shows as its escape (`card_body.unseen_escaped`).

**The version of the card.** A draft saves with no card, so a change can land while the publish card waits. The tool sends the version that the card showed. The route refuses another version under its row lock.

**The confirm of the Forms tab.** A publish and a resume from the list or the editor do the same (`lib/forms/publishWords.ts`). The confirm names the host and the address of a redirect, the owner, the owner of each rule, and the privacy contact. The publish sends the version that the confirm showed. A 409 in the editor offers the reload of a save conflict. In the list it asks again, with what the form holds now. The one-click publish still asks when the form has a redirect.

**The race.** The tool reads the status and the version in one call, and the PATCH sends that version. A publish adds one to the version. So the route refuses a form that went live in between with 409 `version_conflict`. The tool does not try again.

**Undo.** The answer of a free change gives each value before and after. A field that goes shows whole, with its place. "Undo" is one more `crm_update_form` with the values before. The look shows key by key, and `null` is a key that was not set. A null key of `design` clears that key, and an empty `design` clears the whole look. A change whose line is over 4,000 characters has no Undo, so it asks first. No table and no route hold the old values.

**The open editor follows the chat.** A reload of the Forms tab reads the open form again. `lib/forms/followServer.ts` decides what the editor does, by the version:

- No unsaved edits: the new version shows at once, in the same tab and place.
- Unsaved edits, and a change of the form: one line offers "Show the new version" and "Keep mine". "Keep mine" takes the new version number, so the next save goes through.
- Unsaved edits, and a change of the status only: the editor takes the status and keeps the edits.

**A form that the chat made opens.** `crm_create_form` sends the browser event `crm.open_form` (`acb_skills/frontend_tools.py`). The Forms tab registers the handler. It does not move a page with unsaved edits. On each other page, the link of the answer is the way there.

**"This form".** The Forms tab publishes the name, the id and the status of the open form through `useAssistantFacts`. The id is a hint. `_form_pick` checks it, and the route reads it with the rights of the member.

**Hostile text.** A CRM read marks no chat, and `crm_form_submissions` gives text of a visitor. So a visitor can try to steer a draft. Four things stop it. The free tools take the closed list of form keys only, so a status or a token is refused. The five things of the owner rule ask. No path makes a form live with no card. The publish card, and the confirm of the Forms tab, show what the draft holds.

**Open points.**

1. **No switch of its own.** The change is live where `CRM_FORMS_ORGS` is on.
2. **With the packs off, or in a delegated run, a draft keeps its card.**

**Fences.** Sections 9 to 14 of `tests/unit/test_crm_form_write_tools.py`, `tests/unit/test_crm_forms_pack.py`, the WF-6a cases in `tests/unit/test_crm_form_tools_r8.py` (R8), and `followServer.test.ts` and `publishWords.test.ts` of `src/app/crm/lib/forms`. The hand-off: `test_tool_packs_choice.py::test_one_crm_pack_closes_the_hand_off_whatever_else_is_held`, and the CRM case of `test_pack_no_double_write.py`. A browser walk on the local stack passed on 2026-12-10. It covered the open editor, the two choices, the open of a new form and the page facts.

**A real model.** On 2026-12-10, `gemini-4-hydrogen` ran the chat of Mira on the local stack, with the pack list of production. On the Forms tab and on `/chat`, "Make a quote form with name, work email and what do you need to print" made the draft with no card. "Add an optional phone question" then changed it with no card. On the Forms tab, the new form opened in the editor, and "publish it" showed the card. A Reject kept the draft. The 18 model calls cost about USD 0.34.

#### The builder (UI), tasks 4934 and 4942

Tasks 4934 and 4942 built the Forms section of the CRM. It is client only and dark behind `CRM_FORMS_ORGS`. It calls the member routes of this section through the BFF. S2 (task 4936) serves them. The unit tests answer them with a contract stub.

**Tab and URL.** The tab is `?tab=forms`. It shows the list. `&form=<id>` opens the editor of one form, and `&form=new` opens a new form, and it always opens on Edit. `&ftab=edit` or `&ftab=embed` picks the tab inside the editor, and an unknown value opens Edit.

**Rail row and gates.** The rail row "Forms" shows only for a Native org with the flag on (`forms: true` of `GET /crm/mode`). A Mirror org and an org with the flag off get one plain line in the shared empty state.

**List.** Each row shows the name, the status, the target, `submissions_7d` and the last change. "Show more" follows `next_cursor`. The row menu offers only what the status allows:

| Status | Moves | Delete |
|---|---|---|
| `draft` | Publish | Yes |
| `live` | Pause, Close | No |
| `paused` | Resume (the publish route), Close | No |
| `closed` | None. It cannot open again | Yes |

**Status.** It changes only through the publish, pause and close routes. A form never goes back to draft. In the editor the buttons are off while there are unsaved edits. Close asks first. The first publish from the editor asks once, and each publish from the list asks.

**Editor sections, in order.** The Look card comes first (see "WF-1a and UX-6 build notes").

1. Name, required, 80 letters at most.
2. Where do submissions go. A Lead is the default. A Deal adds a Pipeline and a Stage. Deal is off while `GET /crm/forms/targets` has no `deal`.
3. Fields. Each field has a label, a type, Required, a placeholder and "Saves to (CRM field)". The CRM fields come from the targets route. A dropdown list also has options. The buttons move a field up or down.
4. Owner of new submissions. One member, or Take turns with two members or more.
5. Where the form may show up. Chips of https origins. A typed host becomes `https://<host>`. A path is dropped. The editor refuses `http` and `*`. An empty list means any website, and the editor warns.
6. Source tags. Chips of 1 to 40 small letters, digits, `_` and `-`. A tag starts with a letter or a digit.
7. After the visitor sends it. A message of 300 letters at most, or an `https://` address of 500 letters at most.
8. Consent and limits. The marketing box switch (on by default), the daily cap (500 by default, 1 to 10000) and the privacy contact email. The field says that publish needs it.

**The consent wording view** (task 5201). When the `Form` object has `consent_wording`, section 8 shows its version, note, notice and box. The box text shows only with the switch on and an Email field (S4 build notes, B5). A null notice gets a line that asks for a privacy contact. A new form that has no save shows no wording.

The editor keeps `lead_pipeline_id`, `campaign_id` and `closes_at` as the server sent them, and has no control for them. A closes-on date is CRM-M10-UX-3.

**Rules the editor enforces** (`lib/forms/editorState.ts`). A form has at least one field, and every field has a label. A Lead needs a mapped name, email or phone. A Deal needs a mapped contact name or email. Two fields may not save to one CRM field. A required CRM field that a form field saves to needs a required form field. A mapping fits the type and the target. A change of type or target clears a mapping that no longer fits. The check of a required CRM field with no form field (FX-1) is not built.

**Refusals.** `lib/forms/formsErrors.ts` holds one plain line for `not_crm_admin`, `version_conflict`, `form_live`, `form_closed`, `form_not_live`, `mirror_mode_create` and each 422 code, with `duplicate_mapping`, `required_unmapped` and `target_not_ready`. `privacy_contact_required` also has a line. A save, a publish or a resume that gets it opens Edit, marks the privacy contact field and moves the focus there. A publish from the list opens the editor at that field. `serverParity.test.ts` reads the codes of `forms.py` and fails for a code with no line. A save that gets `version_conflict` opens a Reload dialog. Reload reads the form again and drops the edits.

**The preview rule.** Each form shows the page that the server draws for the edits of this moment (WF-1a, task 5891). When the page does not load, the old local drawing of `lib/forms/previewModel.ts` shows, and a line says so. The drawing uses the box text of `consent_wording`. It uses the notice only when the typed contact is the saved one. "Preview the thank-you" is local and follows no address.

**The Embed tab.** A new form cannot open it. A draft and a closed form show their status and one line, and no code. S6 (task 4939) restored the finished tab from commit `aa0021d995`.

A live and a paused form show the script, the iframe code, and a link and a QR code for each source tag. Each comes from `GET /crm/forms/{id}/embed`. Each code has a Copy button, and each QR code has "Download SVG". "Make new code" replaces the token after a confirm. The browser builds no code.

**The script.** `public/embed/form.js` is the source of `/f/embed.js` (S6 serves it). It sends `page_url`, `referrer`, `origin`, `tag` (from `data-tag`), `embed=1` and the `utm_*` keys. The iframe has a title. The script is under 3072 bytes.

**Seams.**

- `lib/forms/formsApi.ts` `getFormsApi()` is the one gateway client. It has no mock and no environment switch.
- `lib/forms/__fixtures__/formsStub.ts` is the contract stub, for tests and the browser rig only. It reads a target type `longText` as the client does: `textarea`.
- `lib/forms/formsFlag.ts` reads `forms: true` from `GET /crm/mode`.

**What S2 and S3 must hold to,** because the client assumes it. A refusal sends its code as `detail.code` or as a string `detail`. `invalid_field_spec` puts `problems` in `detail`. `PATCH` takes the full `FormIn` with `version`.

Fences: `lib/forms/*.test.ts` and `components/forms/forms.test.tsx`. A test fails when a forms source file names the product or imports the stub.

#### Forms UX: the three flows and the edge cases (task 4963)

**Status 2026-12-04. Docs only. It adds slices and cases.** metorite-78 decided the open points on 2026-12-02 (task 4963, UX is delegated). Those decisions are in "Decisions" and "Settled points" below. The owner asked for a proper path from "build a form" to "see the lead in the app", with every edge case named.

**Legend.** **BUILT** means code exists on `main`. S2 serves the member routes of the builder. "BUILT (UI)" still does not mean that the public door takes an answer. **PLANNED** names a slice or task. **GAP** has no slice yet.

**S2 (task 4936) serves the member routes and holds the forms tables.** S3 (task 4937) builds the public page. S5 A (task 4938) adds `forms_host` to `brand.py` and `brand.ts`, and `forms_base_url()`. The Caddy site of the forms host waits for S5 B.

`W` is `workbench/control_plane/src/app/crm`. The word "form host" below means the host that S5 takes from the brand. A customer reads Aroh and never reads another product name. No file in this section fixes a domain.

##### Flow 1. Build a form

| Step | What the person does | Status | Evidence or slice |
|---|---|---|---|
| 1.1 | Starts from a template: contact us, demo request, quote request, event sign-up | GAP | Only `blankModel` exists (`W/lib/forms/editorState.ts`). Slice CRM-M10-UX-3 |
| 1.2 | Starts from blank | BUILT (UI) | `FormsList.tsx` "Create form", `FormEditor.tsx` |
| 1.3 | Starts from chat ("make a demo request form") | PLANNED | S10, task 4943. One card shows the form first |
| 1.4 | Adds fields. The list of CRM fields comes from the target | BUILT (UI) | `FieldRow.tsx`, `GET /crm/forms/targets`. The route is BUILT (S2) |
| 1.5 | Sees the mapping on each field ("Saves to") and what it does not map | BUILT (UI) | `FieldRow.tsx`, `lib/forms/editorState.ts` |
| 1.6 | Sees a live preview that matches the embed | BUILT 2026-12-10, in review | `FormPreview.tsx` shows the page of the server for edits that are not saved (WF-1a) |
| 1.7 | Sends a test submit that makes no real record | BUILT 2026-12-10 (UI), dark, in review | CRM-M10-UX-4. `TestDialog.tsx` on the Share tab. It shows in words what a real answer would do. Nothing is saved |
| 1.8 | Publishes. The first go-live asks once | BUILT (UI) | `FormEditor.tsx` Publish button. The route is BUILT (S2) |
| 1.9 | Pauses a form for a while | BUILT | `FormsList.tsx`, `FormEditor.tsx`. The route is BUILT (S2, Decision 4) |
| 1.10 | Closes a form on a date | PLANNED in the API (`closes_at`). UI GAP | `FormIn.closes_at`. The editor has no date field (CRM-M10-UX-3) |
| 1.11 | Clones a form | GAP | CRM-M10-UX-3 |
| 1.12 | Deletes a form | BUILT (UI) | Only a draft or a closed form (Decision 3) |

##### Flow 2. Connect it to a website

| Step | What the person does | Status | Evidence or slice |
|---|---|---|---|
| 2.1 | Opens the Embed tab. It shows script, iframe, link and QR | BUILT (S6) | `EmbedTab.tsx` reads `GET /crm/forms/{id}/embed` and `GET /crm/forms/{id}/qr.svg` |
| 2.2 | Reads install steps for the site builder | BUILT (text) 2026-12-10, dark, in review | CRM-M10-UX-5. `SharePicker.tsx` and `lib/forms/platforms.ts`. The "Test it" button is "Send a test" |
| 2.3 | Sets the allowed websites | BUILT (UI) | `ChipsInput.tsx`. The save check is BUILT (S2). The check at the public door is PLANNED (S3) |
| 2.4 | Sees "Connected" after the first load on a real site | BUILT 2026-12-10, in review | CRM-M10-UX-5. `ConnectedMark.tsx` and `form_seen.py`. The page load is the signal, so there is no beacon |
| 2.5 | Sees why the form does not load | BUILT 2026-12-10, in review | CRM-M10-UX-5. "It does not show up?" holds FX-30 to FX-34 and FX-41 |
| 2.6 | Sets style: light, dark, auto, accent, corners, transparent background, width, auto height | BUILT in part 2026-12-10, in review: five looks, accent, corners, columns and a transparent background. Auto dark is a GAP | `LookCard.tsx`, `form_design.py`, `public/embed/form.js` `form:resize` |
| 2.7 | Copies the code | BUILT (S6) | `EmbedTab.tsx`, the Copy button of each code |

**Install steps for the Embed tab.** Each platform gets four short steps. Each step is one sentence. The tab shows the one for the chosen platform and a "Test it" button.

| Platform | Where the code goes | Which code | Known limit |
|---|---|---|---|
| Plain HTML | Paste in the page where the form shows | Script | None |
| WordPress | Block editor, add a "Custom HTML" block, paste | Script. The iframe if a security plugin strips scripts | Some plans strip `<script>` for authors |
| Webflow | Add an "Embed" element, paste, then publish the site | Script | The Designer preview does not run it. Publish first |
| Wix | Add "Embed code", then "Embed HTML", paste | iframe | Wix blocks external scripts on some plans |
| Squarespace | Add a "Code" block, untick "Display Source", paste | Script | The Code block needs a paid plan |
| Shopify | Online Store, Customize, add a "Custom Liquid" section, paste | Script | Checkout pages take no custom code |
| Framer | Add an "Embed" component, choose "HTML", paste | Script | The canvas preview may stay blank. Use Preview |
| Google Sites | Insert, "Embed", "By URL", paste the link | Link in an iframe only | Google Sites runs no script |

##### Flow 3. In the app

| Step | What the person sees | Status | Evidence or slice |
|---|---|---|---|
| 3.1 | A new lead or deal with source "Form: {name} / {tag}", linked to the person when found | PLANNED | S3 (4937), S7 (4940). The `source` CHECK change is in S2 |
| 3.2 | A Submissions tab for each form, with a status on each row | BUILT 2026-12-10, dark, in review | CRM-M10-UX-2. `ResultsTab.tsx`, the Results tab (`?ftab=results`) |
| 3.3 | A task for the owner, due today, in My Day | PLANNED | S3 |
| 3.4 | A bell notice | BUILT 2026-12-05, dark, in review | S8, task 4941. `tests/unit/test_crm_form_bell_r8.py` |
| 3.5 | Counts for each source tag | BUILT 2026-12-10, dark, in review | CRM-M10-UX-2. `GET /crm/forms/{id}/submissions?detail=1` gives `counts` for the whole form |
| 3.6 | "Show today's form leads" in chat | BUILT, dark | S10a, task 4943. `crm_form_submissions` with `since` |

**Submission statuses** (Flow 3.2). Each row shows one: **Created**, **Linked to existing**, **Duplicate**, **Blocked as spam**, **Retrying**, **Needs a fix** (the mapping broke). A test makes no submission row, so no row shows **Test** (UX-4). The `outcome` field of the route must carry these values (CRM-M10-UX-1).

##### Edge-case catalogue

Copy is the exact short text. "Fence" names a plausible test. Where a test file exists in the CRM-M10 fence list, the row reuses it.

**Mapping**

| ID | Trigger | The person sees | The system does | Fence | Status |
|---|---|---|---|---|---|
| FX-1 | A required CRM field has no form field | "Add a field for Last name. Your CRM needs it." The Publish button stays off | Refuses publish with 422 `required_unmapped` | `forms/editorState.test.ts`, `test_crm_forms.py` | GAP (UI, S9). Server BUILT (S2) |
| FX-2 | Two form fields map to one CRM field | "Two fields save to Email. Pick one." | Refuses the save with 422 | `forms/editorState.test.ts` | BUILT (UI). Server BUILT (S2) |
| FX-3 | A field has no CRM mapping | The choice "No CRM field (keep on the submission only)" | Stores the answer on the submission. It goes to no CRM field | `test_crm_public_form.py` | BUILT (UI). Server BUILT (S3) |
| FX-4 | The type does not fit the CRM field (a phone into a date) | The mapping list shows only fields that fit | Clears a mapping when the type changes. The server re-checks | `forms/editorState.test.ts` | BUILT (UI). Server BUILT (S2) |
| FX-5 | A visitor types a bad phone, date or number | Under the field: "Enter a phone number with 10 digits." | Checks on the page and again on the server. 400 `invalid` with the field | `test_crm_public_form.py` | BUILT (S3) |
| FX-6 | A dropdown value is not a CRM picklist value | "Choice 'Gold' is not in the CRM list. Add it or remove it." | Refuses the save. Never writes a value the CRM lacks | `test_crm_forms_r8.py` | BUILT (UX-1d): 422 `choice_not_in_list`, and the editor shows the server message |
| FX-7 | A CRM field is deleted or renamed after publish | Banner on the form: "The question <name> saves to a CRM field that is gone. Pick another field for it." Row status "Needs a fix" | Keeps the form live. Stores the submission. Puts the answer on the submission only. Tells the owner | `test_crm_public_form_r8.py` (server half) | Server half BUILT (S3): the post stores, the answer stays on the submission, and the outcome is `needs_fix`. The banner is BUILT (task 5567, dark behind `CRM_FORM_RETRY_ORGS`, `forms/again.test.tsx`). The owner notice is a GAP |
| FX-8 | A CRM field becomes required after publish | Banner: "The CRM now needs <field>, and no required question asks for it. Add one." | Makes the lead with no value when the CRM allows it. Else stores and flags it | same file | The banner is BUILT (task 5567, dark behind `CRM_FORM_RETRY_ORGS`). The server half is a GAP (CRM-M10-UX-1) |
| FX-9 | The Deal stage or pipeline is deleted (for a rule of a form, see the WF-2b build notes) | Banner: "The stage for new deals is gone. Pick one." | Stores the submission. Makes a lead in its place. Tells the owner | `test_crm_public_form_deal.py` | Server half BUILT (S7, B4): the post stores, the deal starts in the start stage of the pipeline or of the default pipeline, and the outcome is `needs_fix`. S7 makes a deal, not a lead. The banner is BUILT (task 5567, dark behind `CRM_FORM_RETRY_ORGS`). The owner notice is a GAP |

**Owner rule**

| ID | Trigger | The person sees | The system does | Fence | Status |
|---|---|---|---|---|---|
| FX-10 | The owner member is deactivated | Banner: "The owner of this form left. New leads go to {fallback}." | Uses the fallback owner. Writes no lead with no owner | `test_crm_public_form_r8.py` | Server half BUILT (UX-1c). With no active admin, the lead has no owner. The banner is BUILT (task 5567, dark behind `CRM_FORM_RETRY_ORGS`) |
| FX-11 | Round robin has no member available (all away or removed) | Same banner | Uses the fallback owner, derived at the post. The cursor does not move | same file | Server half BUILT (UX-1c). The banner is BUILT (task 5567, dark behind `CRM_FORM_RETRY_ORGS`) |
| FX-12 | Round robin with two posts at the same time | Nothing | Takes the cursor under `FOR UPDATE`. The two leads get two owners | `test_crm_public_form_r8.py` | BUILT (S3) |

**Editing a live form**

| ID | Trigger | The person sees | The system does | Fence | Status |
|---|---|---|---|---|---|
| FX-13 | An admin saves a live form | "Changes go live at once. Visitors see them on the next load." With `CRM_FORM_DRAFT_ORGS` (WF-3c), the screen saves to the draft, and "Update" makes it live | Saves with `version`. An Update uses `version` too, and it runs the same checks. The live embed keeps working. A second editor gets 409 `version_conflict`. A member who is not a CRM admin gets 403 `not_crm_admin`. A change that publish refuses gets the publish code | `test_crm_forms.py`, `test_crm_forms_r8.py`, `test_crm_form_versions_r8.py` | BUILT (S2). The warning is a GAP (CRM-M10-UX-3). The draft is built on the server (WF-3c) |
| FX-14 | An admin removes a field from a live form | "Old submissions keep this answer." | Keeps the stored answers on old submissions. Shows the field as "Removed" in the Submissions tab | `test_crm_forms_r8.py` | BUILT 2026-12-10 (CRM-M10-UX-2): the Results tab shows the answer as "Removed" |
| FX-15 | An admin changes the target, the pipeline, the stage or the rules of a form that is in use | "New answers go to {place}. The {n} answers you have stay where they are." The editor asks once before the save | A CRM admin saves it, in each state but closed. The token and each record stay. A closed form gives 409 `form_closed` | `test_crm_form_routing_r8.py` | BUILT (WF-2a). It replaces the rule of S2 |
| FX-16 | A page still serves an older version of the form from a cache | Nothing | The hosted page is `no-store`. A post for a removed field is kept on the submission only | `test_crm_public_form.py` | BUILT (S3) |

**Limits and state**

| ID | Trigger | The person sees | The system does | Fence | Status |
|---|---|---|---|---|---|
| FX-17 | The daily cap is reached | Visitor: "This form is full today. Please try again tomorrow." | 429 `form_full`. Tells a CRM admin once per day | `test_crm_public_form.py`, `test_crm_form_bell_r8.py` | BUILT (S3). The bell row is BUILT (UX-1c) |
| FX-18 | One address posts too fast | Visitor: "We could not send this. Please try again in a minute, or write to {contact}." | 429 `rate_limited` with `Retry-After`. Keeps the typed answers on the page | `test_public_door.py` | PLANNED (S1) |
| FX-19 | The form is closed or past `closes_at` | The page shows "This form is closed." | The page answers 200 with that text. The submit route stays a flat 404 | `test_crm_public_form.py` | BUILT (S3) |
| FX-63 | The form is paused | The page shows "This form is not taking answers right now." The owner sets it back at once | The page answers 200 with that text. The submit route stays a flat 404. S2 adds the `paused` status | `test_crm_public_form.py` | BUILT (S3) |
| FX-20 | The form is deleted, or the token was rotated | The page shows "This form is not available." Never a broken frame | The same page for both. The page runs no script and posts no height, so the frame keeps the fixed start height of the script | `test_crm_public_form.py`, `test_crm_form_embed.py` | BUILT (S3), with the page text of the S3 build notes. The iframe height is S6 |
| FX-21 | The org is suspended or off `CRM_FORMS_ORGS` | The page shows "This form is not available." | Flat 404 on submit. Stores nothing | `test_public_door_r8.py` | BUILT (S1) for an org off `CRM_FORMS_ORGS` or `PUBLIC_DOOR_ORGS`. The page text is BUILT (S3). The "suspended" half is NOT BUILT: no gateway code reads the org lifecycle. It waits for WS-CM and WS-PLN (see "Rules for a suspended org") |
| FX-22 | The org is over its plan limit (seats or credits) | Owner banner: "Your plan is at its limit. Forms keep taking leads." | A form never drops a lead for a credit limit. The submission is stored and the owner is told. The thank-you mail waits | `test_crm_forms_plan.py` | The server rule is BUILT by construction, and UX-8 fences it (`test_crm_forms_plan.py`). The banner waits for WS-PLN. UX-8 drops "The mail waits" (UX-8 build notes) |

**Visitor side**

| ID | Trigger | The person sees | The system does | Fence | Status |
|---|---|---|---|---|---|
| FX-23 | A required field is empty | Under the field: "Enter your email." Focus moves to the first error | Checks on the page and on the server | `forms.test.tsx`, `test_crm_public_form.py` | BUILT (S3, server and page) |
| FX-24 | A keyboard or screen reader visitor | Labels tied to inputs. Errors read out. A visible focus ring | Uses the shared inputs. No placeholder as a label | `test_crm_form_a11y.py` (axe on the hosted page) | GAP (CRM-M10-UX-6) |
| FX-25 | A phone width of 320 px | One column. Buttons 44 px high. No sideways scroll | The hosted page has a viewport meta and fluid width | Browser test at 320 px | BUILT in part (WF-1a). The browser test is a GAP |
| FX-26 | The network fails or is slow on send | "No connection. We keep your answers. Try again." The Send button shows "Sending" | Retries with one idempotency key. A retry never makes a second lead | `test_crm_public_form_idem_r8.py` | BUILT (UX-1a). The page does not retry by itself. The visitor presses Send again, and the page sends the same key |
| FX-27 | The visitor presses Send twice | Nothing extra | Disables the button. The idempotency key of FX-26 covers the rest | same file | BUILT (S3 disables the button, UX-1a adds the key) |
| FX-28 | The visitor uses Back after sending | The thank-you shows again. The form does not refill | The page sets `no-store`. The thank-you state sits in the page | Browser test | GAP (CRM-M10-UX-6) |
| FX-29 | A spam rule blocks a real person (fast fill or rate limit) | "We could not send this. Please try again in a minute, or write to {contact}." A honeypot hit gets a silent 200 | The fast fill gets an honest answer and writes nothing. `{contact}` is the org contact address | `test_crm_public_form.py` | BUILT (S3 and S4). `{contact}` is the `privacy_contact` of the form. The page shows the same text for the 429 `rate_limited` of the door |
| FX-35 | Right-to-left text (Arabic, Urdu) | The form and the labels mirror | Sets `dir="auto"` on inputs and `lang` on the page | Browser test | GAP (CRM-M10-UX-6) |
| FX-36 | A very long answer | "Keep this under 2000 letters." A counter shows | 413 over 16 KiB. A field cap of 2000 letters | `test_public_door.py` | BUILT (S1). The field cap is BUILT (S3). The counter is a GAP |
| FX-37 | A date field in another time zone | Nothing | Stores the date as typed (`YYYY-MM-DD`). It never converts a time zone | `test_crm_public_form.py` | BUILT (S3) |
| FX-38 | Browser autofill fills the honeypot or the phone with a country code | Nothing | The honeypot name is not a common autofill name. A phone keeps `+91` and digits | `test_crm_public_form.py` | BUILT (S3) |
| FX-39 | A file upload field | Not offered in v1 | The door caps the body at 16 KiB, so no file goes through. A later design is needed | none | Not in v1 (Decision 5) |

**Embed and website**

| ID | Trigger | The person sees | The system does | Fence | Status |
|---|---|---|---|---|---|
| FX-30 | The site is not on the allowed list | The form shows "This website may not show this form." Embed tab: "Add {site} to Where the form may show up." | The page sets `frame-ancestors` to exactly the list, and `*` for an empty list. The submit route gives 403. The page posts no height to a parent that is not on the list | `test_crm_form_embed.py` | BUILT (S3, S6). The hint names the allowed list, and never the refused site (UX-5) |
| FX-31 | The site's CSP blocks the frame | Embed tab: "Your site blocks frames. Add this to `frame-src`: `{form host}`" | The install check sees no load. The tab shows the exact line for `frame-src` | `forms/embedDiagnose.test.ts` | BUILT (UX-5) |
| FX-32 | The site's CSP blocks the script | Embed tab: "Your site blocks scripts. Add `{form host}` to `script-src`, or use the iframe." | Same check. The tab shows the line for `script-src` | same file | BUILT (UX-5) |
| FX-33 | An ad blocker blocks the script | Visitor sees nothing from the script | The iframe code still works. The Embed tab says: "Use the iframe if visitors use ad blockers." | `forms/embedDiagnose.test.ts` | BUILT (UX-5) |
| FX-34 | The page builder shows a preview mode | The Embed tab says: "The preview may stay blank. Publish the page." | The form host does not count a load from a builder preview host as "Connected" | `test_crm_form_seen.py` | BUILT (UX-5) |
| FX-40 | The form shows on two sites | Embed tab lists "Seen on: a.example, b.example" | Stores `page_url` (the origin and the path) on each submission (S6). The form row keeps a list of 10 websites (`seen_on`) | `test_crm_form_seen.py` | BUILT (UX-5) |
| FX-41 | A cookie-consent banner hides the form or blocks it until accepted | Embed tab: "Your cookie banner may hide the form." | The forms host sets no cookie and needs no consent. The tab says so | `forms/embedDiagnose.test.ts` | BUILT (UX-5) |
| FX-42 | The embed token rotates | Embed tab: "Old snippets stopped. Paste the new code." | The old token gives FX-20 at once | `test_crm_forms.py` | BUILT (S2) |
| FX-43 | The same snippet is pasted twice on one page | One form shows | The script skips a second frame for the same token | `forms/embedScript.test.ts` | BUILT (`public/embed/form.js`) |
| FX-44 | The parent page is not on the list and asks for a resize | Nothing | The script accepts a message only from the form host and the frame | `forms/embedScript.test.ts` | BUILT |

**Confirmation mail**

| ID | Trigger | The person sees | The system does | Fence | Status |
|---|---|---|---|---|---|
| FX-45 | The visitor's address is bad or bounces | Owner sees "Mail not delivered" on the row | Marks the address. Sends no retry after a hard bounce | `test_crm_thank_you_queue.py` | PLANNED (CRM-M12) |
| FX-46 | The address is on the suppression list | Row note "No mail: opted out" | Sends nothing | `test_crm_suppression.py` | PLANNED (CRM-M11) |
| FX-47 | The form owner's mailbox is disconnected | Owner notice: "Reconnect your mailbox. {n} thank-you mails wait." | Queues the mails. Sends them after the reconnect. Drops a mail older than 7 days | `test_crm_thank_you_queue.py` | The queue, the back-off and the 7-day drop are BUILT (S13c). The notice is BUILT (UX-8) |
| FX-48 | The org's outbound switch is off | The form says "Thank-you mail is off" | Sends nothing. The submission still saves | `test_crm_thank_you_queue.py` | PLANNED (CRM-M12) |
| FX-49 | The visitor types no email | No mail field shows. The form owner sees "No email on this form" | Sends nothing | same file | PLANNED (CRM-M12) |

**The org and its people**

| ID | Trigger | The person sees | The system does | Fence | Status |
|---|---|---|---|---|---|
| FX-50 | The CRM is in Mirror mode | "Forms are not available while your CRM is synced from Zoho." It then offers "Set up Native mode" and nothing else | The rail hides Forms. Every write gives 409 `mirror_mode_create` | `forms.test.tsx`, `test_crm_forms.py` | BUILT (UI). Server BUILT (S2). The offer is a GAP |
| FX-51 | A member without CRM admin publishes | The Publish button is off with "Ask a CRM admin." | 403 `not_crm_admin` | `test_crm_forms_r8.py` | BUILT (S2). The off state is a GAP |
| FX-52 | Who sees submissions | Members with CRM access see the Submissions tab. Others see nothing | The CRM router holds three gates for each of its routes: the CRM switch, `feature:crm` and `require_crm_access` (`core.py`). So a member with no CRM access gets 403. No private lead exists until CRM-M6 | `tests/unit/test_crm_access.py` | BUILT (UX-2). CRM-M6 must add its scope to this read |
| FX-53 | A person asks to delete their data (DPDP) | Owner finds the person, uses "Delete this person" | The delete removes the submission rows and the consent rows of that person. Writes an audit line | `test_crm_forms_erasure_r8.py` | GAP (CRM-M10-UX-7) |
| FX-54 | An admin deletes one submission | "Delete this submission? The lead stays." | Deletes the row. Keeps the lead and the audit line | same file | Server BUILT 2026-12-10 (UX-7b, task 5017, in review). The delete in the Submissions tab waits (UX-7d) |
| FX-55 | The audit trail | A "History" list on the form: who published, paused, closed, changed the mapping | Writes a Change history row for each form write | `test_crm_forms_audit_r8.py` | Server BUILT 2026-12-08 (UX-7a, task 5670, in review). History list BUILT 2026-12-11 (task 5671, in review) |
| FX-56 | A member is removed who made a form | The form stays. The owner rule of FX-10 applies | Keeps `created_by` as text | `test_crm_forms_r8.py` | BUILT (S2) |

**A write to the CRM fails**

| ID | Trigger | The person sees | The system does | Fence | Status |
|---|---|---|---|---|---|
| FX-57 | The lead or deal write fails (database, lock, a rule) | Visitor sees the thank-you. Owner sees row "Retrying" and a notice | Stores the submission first. Retries 5 times with back-off. Then marks "Failed" with a "Retry" button. Nothing is lost | `test_crm_public_form_retry_r8.py` | The bell row for a CRM admin is BUILT (UX-1c). Store first is BUILT (S3: the submission and its consent rows go in when the write fails). The retry is BUILT (UX-1b: 5 tries on the job queue, about 8.5 minutes). The admin Retry is BUILT (UX-1b2, `test_crm_form_again_r8.py`, dark behind `CRM_FORM_RETRY_ORGS`) |
| FX-58 | The Deal write makes the contact but fails on the deal | Row "Needs a fix" with the contact link | Runs the three writes in one transaction. A failure rolls all back and stores the submission | `test_crm_public_form_deal.py` | BUILT (S7, B10: a failed full write makes a minimal contact and deal) |
| FX-59 | The same person sends the form twice | One person, two submissions. Row 2 shows "Linked to existing" | Dedupes by email and phone. Adds a note and a task. Makes no second lead | `test_crm_public_form_r8.py` | BUILT (S3). The row text is a GAP |
| FX-60 | A bot burst of 500 posts | Owner notice once: "Spam burst blocked on {form}." | The limiter counts by form and by address. The daily cap stops the rest | `test_public_door_r8.py` | PLANNED (S1). The notice is a GAP |
| FX-61 | A visitor types an email of a member of the org | Nothing different | The answer is the same byte for byte as for a new person | `test_crm_public_form.py` | BUILT (S3) |
| FX-62 | A visitor writes an instruction for Mira in a field | Nothing | The text carries the untrusted marker on every read by Mira | `test_crm_public_form.py` | BUILT (S3) for `get_record`, `search_crm` and `get_timeline`. The other read paths wait for a check |

##### Cases from the missing-case review (proposed, 2026-12-04)

An Opus reviewer added these. Nobody has decided them. "Must" marks a case to settle before the door opens to a real site.

| ID | Trigger | Proposed behaviour | Weight |
|---|---|---|---|
| FX-64 | The embedded page posts from the forms host | The `Origin` header never names the customer site. `frame-ancestors` is the one control. The website of "Seen on" is a claim that a member reads, and nothing trusts it | settled by UX-5 |
| FX-65 | The spec body and Decision 2 differ on a fast fill | Repaired in this change | done |
| FX-66 | An attacker types the address of a stranger | Cap thank-you mails for each address. An unconfirmed address is never marketing consent | must |
| FX-67 | A post uses the email of a real contact | A public post never overwrites a contact, company or deal field. It adds a note | must |
| FX-68 | Two posts with one new email arrive together | A lock or a unique key for each org and email stops two leads | must |
| FX-69 | Text or a label holds HTML, or an export cell starts with `=` | Escape on every render. Neutralise formulas on export | must |
| FX-70 | A DPDP erasure removes the suppression row | Keep a hashed suppression entry. Erase notes, activities, Mira memory and the search index too | must |
| FX-71 | A bot fills the daily cap just after the reset | Add a challenge step before the cap. Name the reset time zone | must |
| FX-72 | The submission store itself fails | Answer 503 and keep the typed answers. Never show the thank-you | must |
| FX-73 | A site builder wraps the embed in its own frame | `frame-ancestors` sees the builder domain. "Seen on" shows that domain (UX-5). Name those domains, or tell the person | should |
| FX-74 | The site uses `www.` or `http://` | "It does not show up?" says both (UX-5) | done by UX-5 |
| FX-75 | A single-page site re-renders or changes route | Give a mount call, and remove old message listeners | should |
| FX-76 | `page_url` holds personal data in its query | Keep only `utm_*` from the query. Drop the fragment | should |
| FX-77 | Old submissions stay for ever | Set a retention period and purge after it | should |
| FX-78 | The visitor is in the EU, or is a child | A notice for that law. Parental consent for a child | should |
| FX-79 | The form is in Hindi or Arabic | Set a form language. Translate the system text and the notice | should |
| FX-80 | An international phone number | Check the country code. Match on the full number, not the last 10 digits | should |
| FX-81 | A person has one name only | One name field is enough for Last name | should |
| FX-82 | The form changes while a visitor fills it | Check against the version that the page showed. Keep the answers and say what happened | should |
| FX-83 | A page stays open for hours | Set an age limit for the signed issue time, and refuse a replay | should |
| FX-84 | A redirect address as the thank-you, inside a frame | Move the top window or tell the parent. Put no answer in the address | should |
| FX-85 | A lead pipeline is deleted, or the fallback owner leaves too | Fall back to the default pipeline and to a CRM admin. Tell the admin | should |
| FX-86 | A test submit uses a real address | A test keeps no row, so it moves no turn order, gives no task and needs no purge (UX-4) | done by UX-4 |
| FX-87 | An event form takes hundreds of sign-ups | Above a set rate, send one digest in place of many tasks | should |
| FX-88 | The status words have no rule | Define each status. A honeypot hit writes nothing, so "Blocked as spam" needs a counter. Send the retry key in the submit body | should |

##### Gaps and proposed slices

metorite-78 accepted these slices on 2026-12-02. Task 4933 holds the epic. Each slice has its task. UX slices ship dark behind `CRM_FORMS_ORGS`.

| Slice | What it builds | Tier | Closes | Layer |
|---|---|---|---|---|
| CRM-M10-UX-1 (task 5011) | Server rules that keep a lead safe: submission-first write, retry with back-off, idempotency key, broken-mapping check, fallback owner, "closed" and "not available" page text, owner notices | HIGH (public door, tenancy, migration for `outcome` values) | FX-6 to FX-11, FX-17, FX-19 to FX-21, FX-26, FX-27, FX-37, FX-38, FX-57 | Gateway, with a small UI banner |
| CRM-M10-UX-1a (task 5011) | The retry key: one key for each page load, and a replay that writes nothing (see UX-1a build notes) | HIGH (public door, migration 650) | FX-26, FX-27 | Gateway. BUILT 2026-12-07, in review, migration 650 |
| CRM-M10-UX-1b (task 5557) | Retry only: a job on the shared queue tries a failed lead or deal write again, 5 times. The submission already goes in first (S3). See UX-1b build notes | HIGH (public door, a job, a migration for the outcome `retrying`) | FX-57 | Gateway. BUILT 2026-12-08, in review, migration 651 |
| CRM-M10-UX-1b2 (task 5568) | The admin Retry route of a failed submission (see "UX-1b2" under the UX-1b build notes). It also holds task 5567 and part 1 of task 6096 | HIGH (an admin write, the public page) | FX-7 to FX-11 (banners), FX-57 | Both. BUILT 2026-12-11, in review, no migration, dark behind `CRM_FORM_RETRY_ORGS` |
| CRM-M10-UX-1c (task 5558) | The fallback owner and the bell rows for a failed submission and a full form (see UX-1c build notes). The banners of FX-7 to FX-11 are not in it | HIGH (public door owner pick, grants) | FX-10, FX-11 server half, FX-17 notice, FX-57 notice | Gateway. BUILT 2026-12-07, in review, no migration |
| CRM-M10-UX-1d (task 5559) | The picklist check at save: a dropdown value that the CRM list does not hold refuses the save (see UX-1d build notes) | STANDARD | FX-6 | Gateway. BUILT 2026-12-07, in review, no migration |
| CRM-M10-UX-2 (task 5012) | Submissions tab, status for each row, counts for each source tag, removed-field display, who may see | STANDARD (UI over the route of S2) | FX-14, FX-52, Flow 3.2, 3.5 | UI |
| CRM-M10-UX-3 (task 5013) | Templates, clone, test mode switch in the editor, "closes on" date, "changes go live" warning | STANDARD | FX-13, Flow 1.1, 1.7 (UI half), 1.10, 1.11 | UI |
| CRM-M10-UX-4 (task 5014) | Test submit: an admin sends test answers from the editor. The server runs the write of a real post, answers what it did, and keeps nothing (see UX-4 build notes) | HIGH (it shares the write path of the public door) | Flow 1.7, FX-86 | Gateway and the chat tool. The editor button is UI (CRM-M10-UX-3). BUILT 2026-12-08, in review, no migration |
| CRM-M10-UX-5 (task 5015) | Install steps for eight platforms, "Connected" state, diagnostics for CSP and ad blockers, "Seen on" list | HIGH (a public-door write) for the state. STANDARD for the text | FX-30 to FX-34, FX-40, FX-41, FX-64, Flow 2.2, 2.4, 2.5 | Both. BUILT 2026-12-10, in review, migration 686 (see "UX-5 build notes") |
| CRM-M10-UX-6 (task 5016) | Style panel (light, dark, auto, accent, corners, transparent, width), accessibility, 320 px, right-to-left, Back button | STANDARD | FX-24, FX-25, FX-28, FX-35, Flow 2.6 | Both (the hosted page is gateway). BUILT in part 2026-12-10, in review, migration 679 (see "WF-1a and UX-6 build notes") |
| CRM-M10-UX-7 (task 5017) | Delete a submission, DPDP erasure of a person, form audit history (see UX-7 build notes) | HIGH (personal data, deletes) | FX-53 to FX-55 | Both. UX-7a server BUILT 2026-12-08 (task 5670, in review, no migration). The History list BUILT 2026-12-11 (task 5671, in review). UX-7b server BUILT 2026-12-10 (task 5017, in review, no migration). UX-7c waits |
| CRM-M10-UX-8 (task 5018) | Plan and suspended-org rules for forms, and the owner notice for a mail that waits | HIGH (plan, mail to real people) | FX-22, FX-47 notice | Gateway. BUILT 2026-12-08, in review, no migration: the FX-47 notice and the FX-22 fence. The suspended-org rule and the plan banner wait for WS-CM and WS-PLN (see UX-8 build notes) |

#### UX-1a build notes (task 5011, 2026-12-07, after the Opus audit)

**Scope.** UX-1a builds only the retry key of FX-26 and FX-27. Store first and retry is UX-1b. The notices and the fallback owner are UX-1c. The picklist check is UX-1d.

**The page.** On each page load, the script of `form_page.py` makes one key with `crypto.getRandomValues`. The key is 24 url-safe letters. Each post of that page sends it as `idem`. A retry after a network failure sends the same key again. A page with no `crypto` sends no key.

**The key.** Only a value that matches `^[A-Za-z0-9_-]{22,64}$` counts. Any other value, and no value, is no key. That post works as before and stores NULL in `idem_key`. So an old cached page never fails.

**The replay.** `public_form._store` looks for the key under the `FOR UPDATE` lock of the form, before the counts. The lookup reads the org of the door row and the form only. A stored key gets the thank-you of the form and writes nothing. It writes no submission row, no consent row, no mail row, no `submissions_total` bump and no event. It does not count against the daily cap or the minute limit.

**The same bytes.** A replay gets the thank-you of the form, also with other answers. So the answer never shows what the first post did, or who is a contact. The answers of a replay are not stored.

**The backstop.** Migration 650 adds the nullable column `crm_form_submissions.idem_key`, a CHECK of its shape, and the partial unique index `crm_form_submissions_idem_uniq` on `(organization_id, form_id, idem_key)`. A clash on that index at the INSERT rolls the savepoint back and answers the thank-you, never 503. Another INSERT error is still 503 (FX-72).

**Limits.** The door counts the address before the surface runs, so a replay still counts against the address limit. No log line holds the key or an answer.

**Known.** A replay after the form closes, pauses or passes `closes_at` gets the flat 404, as each post to such a form does. The lookup runs after the state check, so the first post stays stored and the visitor sees "This form is not available."

**Accepted trades.** UX-1a accepts two trades.

- **An edited resend keeps the first values.** The answer of a post can get lost after the server stored the post. Then the visitor can change the answers and press Send again with the same key. That post gets the thank-you, and the CRM keeps the values of the first post.
- **A check before the lookup can refuse a replay.** The checks of the fill time, the consent version and the values run before the key lookup. So a replay of an old page can get 422 `reload`, for example after a change of the consent texts. The reload makes a new key. So a lost answer plus a change of the form can give a second submission.

**Fence.** `tests/unit/test_crm_public_form_idem_r8.py` (R8, two orgs), `tests/unit/test_crm_public_form.py` (the key shape, the replay path, the backstop and the page script in node) and `tests/unit/test_crm_public_form_deal.py` (the replay of a deal form).

#### UX-1d build notes (task 5559, 2026-12-07)

**The check.** `forms.check_mappings` refuses a dropdown choice that the picklist of its CRM field does not hold. The answer is 422 `choice_not_in_list`, with the words of FX-6 and the list `choices`. A choice that names two options is 422 `choice_ambiguous`. A create, a PATCH, a publish and a resume run it. So a PATCH of a live or paused form gets the same code (FX-13).

**In the list.** A choice names an active option by its `value` or by its `label`, with an exact match. A retired option is not in the list. The field studio makes the value `gold` for the label "Gold", so a check of the value only refuses each normal choice.

**Two options.** A text can name two different active options: two options with one label, or the value of one option that is also the label of another. No record takes such a text. The admin renames an option in the CRM, or changes the form choice. A text that is the value and the label of one option is fine.

**The post.** `public_form._create` gives the record the `value` of the option. The submission and the note keep the text that the visitor saw.

**A picklist.** Only a custom field of the type `select` has a picklist. No fixed column of a lead or a deal form has one, so `industry` and `lead_source` take any text. A field with a Zoho source keeps its options after a cutover, so the check covers it. A Mirror org gets 409 `mirror_mode_create` before the check runs. No read reaches a Salesforce field.

**A live form.** A list can change after the publish. No post runs the check, so the form keeps taking posts. The next PATCH of the form needs the fix, and pause and close still work.

- **A choice that left the list, new person.** The full write fails. The minimal lead keeps only the name, the email, the phone, the mobile and the `description`. The other answers stay in the `description` and in the submission. The outcome is `needs_fix`.
- **A choice that left the list, a person who exists.** A lead form adds a note and a task, and the outcome is `linked`. A deal form makes the minimal deal, and the outcome is `needs_fix`.
- **A choice that names two options.** The post does not write that answer, and it writes the other answers. The outcome of a new record is `needs_fix`.

**The editor.** `formsErrorMessage` shows the server message for `choice_not_in_list` and `choice_ambiguous`, because it names the choice. The words in `FORM_ERROR_WORDS` stand in for a refusal with no message.

**Fence.** `tests/unit/test_crm_forms.py`, `tests/unit/test_crm_forms_r8.py` (R8, two orgs), `tests/unit/test_crm_public_form_r8.py` (the post) and `formsApi.test.ts` (the editor words).

#### UX-1c build notes (task 5558, 2026-12-07)

**The fallback owner.** The rule members come first, then the maker of the form, as before. When none of them is active, the owner is the earliest active member of the org with `admin:access:manage`. "Earliest" is `joined_at`, or `created_at` with no join date.

**What the fallback changes.** The lead or the deal gets that owner, and the first task goes to that member. The round-robin cursor does not move. A match still gives its task to its active owner first. With no active admin, the record has no owner and no task. A failed read of the fallback gives no owner, and the post still stores.

**Decision: derived at the post, not stored.** FX-11 said "set at publish". UX-1c stores nothing, because a stored fallback member can leave too, and a column needs a migration. So the answer always follows the members of today.

**One session.** `public_form._first_admin` reads on the session of the door. `resolve_access_in_org` opens a second session, and a burst of posts under the form lock can then empty the pool. The grant read and the matcher are those of `projects.core.resolve_visibility_for`.

**The bell rows.** The needs source `crm_forms` gives them, with the kind `form_record`, so the client does not change. `forms.my_form_notices` reads them. They are derived on each read, so the public door does no more work.

**Limits.** The source gives 5 notice rows at most. A failed or slow notice read keeps the record rows.

| Row | Id | Shows when | Leaves when |
|---|---|---|---|
| Failed answers, one for each form | `crm_forms:failed:<form id>` | The form has a `failed` submission of the last 7 days | The 7 days end, or an admin deletes the form |
| Full today, one for each form and UTC day | `crm_forms:full:<form id>:<day>` | The stored posts of a live form reached `daily_cap` today | The day ends, or the cap goes up, or the form is not live, or `closes_at` passes |

**Who.** Only a CRM admin (`admin:access:manage`) of the org gets these rows, because only an admin can change a live form (FX-13). The forms flag and the CRM access rule of S8 apply first. A row holds the form name and a count. It holds no answer of a visitor. It opens the form (`/crm?tab=forms&form=<id>`).

**The cache.** As in S8, the public door bumps no feed version, so `MY_DAY_CACHE` can show a new row late. The admin grant is part of the cache key (`hash_permission`).

**Not built.** The rows have no dismiss. UX-1b2 builds the Retry and the banners.

**Before the `CRM_FORMS_ORGS` flip.** These gaps block it.

- `CRM_FORM_RETRY_ORGS` must be on for the same org. Without it, the bell labels these rows "New from a form", and the failed row opens an editor that shows no failed answer (UX-1b2).
- `JOB_QUEUE` must be on, or a failed write never tries again (UX-1b).

**Fence.** `tests/unit/test_crm_public_form_r8.py` and `test_crm_public_form_deal.py` (the fallback, two orgs), `tests/unit/test_crm_form_bell_r8.py` (the rows, two orgs) and `TestTheFormBell` in `tests/unit/test_shell_needs.py`.

#### UX-1b build notes (task 5557)

**Scope.** UX-1b retries a failed lead or deal write with the shared job queue. It adds the outcome `retrying`. The admin Retry route is UX-1b2, and it ships with UX-2. The banner and the status words in the UI are UX-2.

**Store first.** The door already stores the submission when the write fails. `_create` runs in its own savepoint. A failed write gives the row `failed`, with its answers and its consent rows. UX-1b does not change this order and adds no `pending` state.

**The states.**

| Outcome | Meaning |
|---|---|
| `retrying` | The write failed, and a job `crm.form_retry` waits for the next try |
| `failed` | The write failed, and no job will try again |
| `created`, `linked`, `duplicate`, `needs_fix` | As at the door. A retry can end in each of them |

A `retrying` row older than 1 hour (`public_form.RETRY_STUCK`) reads as `failed`. The bell and the submissions list apply this rule, through `forms.STUCK_FAILED_SQL`. The age counts from `created_at`, the time of the post. A lost lease on the last try leaves such a row. Any other failure of the last try outside the write leaves one too, for example a failed commit or a database error in the handler. That try raises, the job ends `failed`, and the row stays `retrying` until it reads as `failed`.

**The queue.** At the door, `_store` inserts the row as `failed`. When `worker.worker_enabled()` is true and the target has a `create`, `public_form._queue_retry` opens one more savepoint. In it, the door calls `queue.enqueue(db, "crm.form_retry", {"submission_id": id}, run_at=now + 60 s, dedupe_key="form_retry:<id>", max_attempts=5)`. Then it sets the outcome to `retrying`.

A failure of that savepoint keeps `failed`, and the visitor still gets the thank-you. The payload holds the id only. It holds no answer and no org.

**The tries.** The queue runs 5 tries, with its own backoff of 30 s times 2 to the power n minus 1. The last try runs about 8.5 minutes after the post. A database outage uses no try.

**The handler.** `routes/crm/form_retry.py` registers `crm.form_retry` as a detached kind, with `idempotent=True`, `effect="write"` and a `POLICY`. It needs the detached mode for `claim.attempts`, and it calls no provider. The handler binds the org for the try and opens one `tenant_session(org)`. The org comes from the worker, never from the payload. The bind is needed because `core.insert_row` reads the Mirror guard of the bound org. In that session, the handler does these steps in this order:
1. It runs `queue.hold`. When `hold` gives False, the handler writes nothing.
2. It calls `public_form.retry_one`, which holds all the SQL of a try. That function reads the form id of the submission with no lock. Then it reads the mode of the org `FOR SHARE`, as the door does. Then it locks the form row `FOR UPDATE`, and it reads deleted forms too.
3. It locks the submission row `FOR UPDATE`. When the row is gone, or its outcome is not `retrying`, the job completes and nothing is written.
4. It runs `_create` with the form of now and the stored answers, in its own savepoint.
5. On a success, it sets the outcome, `record_kind` and `record_id` of the row, and calls `form_mail.enqueue`. Then the handler calls `queue.complete`.
6. After the session commits, the handler awaits `core_events.emit_form_submitted` once.

Built as: the code splits the steps between two modules. So `forms.py` and `public_form.py` stay the only modules that run SQL on `crm_forms` and `crm_form_submissions`. The mode read before the form lock keeps the lock order of the door. That order is `crm_settings`, then the form, then the submission, then the advisory locks of the target.

**A failed try.** Before the last try, the handler raises `RetryFailed("create_failed")`. The session rolls back, and the queue takes the next try. The error text never holds the SQL error, because that text can hold an answer of the visitor. Any other error of a try becomes `RetryFailed(<error class>)`, and the try rolls back. On the last try, a failed write sets the outcome to `failed`, and the job completes as `done`.

**Two workers.** The queue claim, the fence token and the dedupe key give one live job for each submission. The handler locks the form, then the submission, and acts only on `retrying`. The record and the new outcome commit in one transaction. So a second worker sees the new outcome and writes nothing. No retry makes a second lead.

**Tenancy (R5).** The worker binds the org of the job row, the handler binds it again, and RLS binds each statement. Each statement of the handler also names the org. An id of another org reads no row, and the job completes with no write.

**The twin window of a retry.** The door counts the 10 minutes of a twin from now. A try can run many minutes after the post, so a window from now can miss the twin that the door saw. So a try counts the window from the `created_at` of its row. Another submission with the same answers to the same record, made from 10 minutes before the row up to now, gives `duplicate` (`public_form._RECENT_SINCE_SQL`). The row itself never counts. The deal target reads its candidate deals from the same anchor (`SubmitContext.window_since`, `form_deal._LINKED_DEALS_SQL`). The door passes no anchor, so its window does not change.

**Each window of now on the write path, for a late try:**

| Window | Where | A late try |
|---|---|---|
| The twin answers, 10 minutes | `public_form._RECENT_SQL` | Counts from the post of the row (`_RECENT_SINCE_SQL`) |
| The candidate deals, 10 minutes | `form_deal._LINKED_DEALS_SQL` | Counts from the post of the row |
| The lead and contact match | `form_lead`, `form_deal` | No window. The newest match wins, at any age |
| The mail caps, 24 hours | `form_mail._COUNTS_SQL` | Counts from now. That is right, because the cap limits the sends of now |
| The due date of the first task | `form_lead.today_utc` | Today of the try. A try runs within 1 hour, so the day moves only at midnight UTC |
| `last_activity_at`, `occurred_at`, `closed_at` | `core.py`, `form_deal` | The time of the write. That is right, because the try makes the row now |

**The dedupe.** The retry uses `target.create` as the door does. So a person who already exists gets `linked`, with a note and a task, and no field of the match changes (FX-67). The same answers to the same record within 10 minutes give `duplicate`.

A lead that another post made in the meantime is a match, so the full write makes no second lead. When the match of the full write fails, the minimal write matches no lead. It stops only a twin (see below). So a person who exists can then get a second record, marked `needs_fix`.

**The twin of a minimal write (task 5569).** A twin is a submission of the same form with the same answers that names a record, inside the 10-minute window. The window counts from now at the door, and from the post of the row in a retry. The row of the try never counts (`public_form._TWINS_SQL`, `SubmitContext.twins`).

The check needs no match of the person. It runs before the minimal write (`form_lead.minimal_twin`). A twin gives `duplicate`, with no new record, note, task, mail or event.

The record of the twin must still count:
- A lead form takes a lead that is not converted, or a contact.
- A deal form takes a form deal that is as new as the full write asks.

The minimal record still goes in, marked `needs_fix`, in each of these cases:
- The check fails. It runs in its own savepoint, so the write goes on.
- The post has no email and no phone. The full write never calls such a post a twin.
- The first post stored no record, for example a `failed` or `retrying` row.
- The record of the twin is gone, or the lead is converted.

Fence: `TestTheMinimalTwin` and `TestTheMinimalTwinOfALead` in `tests/unit/test_crm_public_form_retry_r8.py`.

**The form of now.** The retry uses the fields, the mappings and the owner rule of the form now. It does not check the stored answers again.
- An answer whose form field is gone stays on the submission only (FX-16).
- A broken mapping gives `needs_fix` (FX-7).
- The owner rule and the fallback owner of UX-1c apply. A round robin moves `rr_cursor` under the form lock.

**The form state.**
- A paused or closed form, or a form past `closes_at`, still gets the record. The door took the post while the form was live.
- A deleted form gives `failed` with no write.
- An org off `CRM_FORMS_ORGS`, or an org in Mirror mode, gives `failed` with no write.
- A submission older than 1 hour (`RETRY_STUCK`) gives `failed` with no write. This is the one age of the retry. The bell shows such a row as failed, and an admin can then type the person in by hand. So no try may make the record after that point. The rule also stops a late lead after the queue was off.

**Mail, event and consent.** Each happens at most once.
- The thank-you mail goes through `form_mail.enqueue` in the success transaction. The unique index `crm_form_mails_submission_key` keeps one mail row for each submission. The rules of S13b apply, including `CRM_FORMS_MAIL_ORGS`.
- The event goes out once after the commit. A failed commit gives no event, and nothing sends it again.
- The consent rows of the door stay as they are, with no record. The record links through the submission. No code updates `crm_consents`, so `public_form.py` stays its one writer, and only with INSERT.

**The retry key (UX-1a).** A replay of a `retrying` or `failed` post gets the thank-you and writes nothing. It does not start a second job.

**The daily cap.** A retry adds no submission row, no `submissions_total` count and no count against the daily cap or the minute limit. The cap and the minute limit do not refuse a retry.

**Retention.** The answers stay on the submission, as before. UX-7 owns their erasure. The job row holds only the submission id, and `jobs.prune` deletes it after 30 days. When UX-7 deletes a submission, its job finds no row and writes nothing. No log line holds an answer or a retry key.

**Built later.** UX-1b2 is the admin Retry. UX-2 is the status words "Retrying" and "Failed".

**Before the `CRM_FORMS_ORGS` flip.** `JOB_QUEUE` must be on, or a failed write never tries again.

**Fence.** `tests/unit/test_crm_public_form_retry_r8.py` is the R8 suite. It runs with two orgs, as the app role with no BYPASSRLS, through the real `worker.run_one` under `no_person_scope`. `tests/unit/test_crm_public_form.py` holds the queue off. `tests/unit/test_crm_form_bell_r8.py` holds the stuck row. `tests/unit/test_job_effects_fence.py` holds the effect and the policy.

#### UX-1b2 build notes: a failed answer runs again (tasks 5568, 5567 and 6096, 2026-12-11)

**Status: BUILT 2026-12-11, in review, no migration, dark behind `CRM_FORM_RETRY_ORGS`.** The flag is empty by default and is in `OWNER_ONLY_FLAGS`. It acts only where `CRM_FORMS_ORGS` names the org too. `GET /crm/mode` gives `form_retry`.

**The route.** `POST /crm/forms/{form_id}/submissions/{submission_id}/retry` in `form_again.py`. It has no body. The answer is `{id, outcome, record}`.

| Case | Answer |
|---|---|
| A CRM admin, and the answer reads as failed | 200. `outcome` is the new outcome, or `failed` when the write failed again |
| Anyone else | 403 `not_crm_admin` |
| An org off the flag, another org, another form, a deleted form | 404 |
| A Mirror org | 409 `mirror_mode_create` |
| A paused form, a closed form, or one that our staff took down | 200. The answer came in while the form was live |
| The answer worked, or a job tries it now | 409 `not_failed` |

"Reads as failed" is the rule of the list: a `failed` row, or a `retrying` row older than `RETRY_STUCK`.

**Decision: the route does the write, and it queues no job.** The first text of this section queued `crm.form_retry`. That plan needed `JOB_QUEUE` on, and a column for the time of the press. The route calls `public_form.retry_one` in the session of the request. So it works with `JOB_QUEUE` off, it needs no migration, and the admin reads the result at once. The tries of the queue are for an answer that no person waits for.

**One lead.** The route takes the locks of the door and of the job, in their order: the mode of the org, the form, the submission. It reads the outcome under those locks.
- Two presses at one time: the second waits, reads the outcome of the first, and answers 409.
- A job that still tries: the row is `retrying`, so the route answers 409.
- A job that comes late: it finds no `retrying` row and writes nothing.

**Age.** A person asked, so the try has no age limit. The twin window counts from the post of the row, as in UX-1b. A row older than 24 hours queues no thank-you mail and sends no event, so no automation calls it new. On a Deal form, the tab asks first for such a row: "This makes a new deal. Check that nobody made one by hand." For a newer row the event goes out once, after the commit.

**The Results tab.** A failed answer shows "Try again", for a member with `can_retry` in the answer of `?detail=1`. The row takes its new status in place. A refusal shows under the button.

**The failed answers only.** `GET .../submissions?failed=1` gives the failed answers. With the flag off, the route ignores the key. The tab says how many of the answers they are. The address `/crm?tab=forms&form=<id>&ftab=results&answers=failed` opens them, and the newest one is open.

**The bell and My Day (task 5567).** The server adds `group` to a form row that is no new record (`_FORM_GROUPS` in `needs.py`). The client gives each group its words (`FORM_GROUP_LABELS`). The kind stays `form_record`, so no other list changes.

| Row | Group | Words |
|---|---|---|
| A failed answer | `form_failed` | Failed form answers. It opens the failed answers |
| A full form | `form_full` | Form full today |
| A waiting thank-you mail | `form_mail_wait` | Thank-you mail waiting |
| A form that our staff closed | `form_taken` | Form taken down |

`lib/shell/feed.ts` keeps its label. The source gives no feed signal, so no card draws a form row.

**The banners (FX-7 to FX-11).** `lib/forms/formBanners.ts` reads the saved form and the lists of the editor. A live or a paused form shows them. Each one names the question or the choice. A CRM admin gets a link to the part of the editor that fixes it. In a narrow pane only the first one shows, with a link to the others. Each other member reads "Ask a CRM admin.", because only an admin changes a form in use. A won or lost stage and a rule of WF-2b that does not work have a banner too. FX-10 and FX-11 name the maker of the form, when that member is active. Else they say "a CRM admin", because the client does not know which admin is first.

**The page sends again (task 6096, part 1).** The page sends a post again after a 503 `unavailable`, twice at most. It waits 1 to 3 seconds before the first and 3 to 8 before the second, at random. A 429 to one of these posts says "We could not send this. Try again.", unless the form is full. The body and the retry key are the same, so an answer that was stored after all makes no second lead. The button says "Sending" for the whole time. A page with no key, a network fault and each other answer send nothing again. For each other org the page keeps its bytes, so the golden `crm_form_plain_pages.json` does not change.

**Not built.** The chat has no tool for the retry. The route is class X of the manifest, with the reason. The owner notice of FX-7 and FX-9 is not in it. Nor are the other parts of task 6096.

**Fence.** `tests/unit/test_crm_form_again_r8.py` (R8, two orgs), `tests/unit/test_crm_form_again.py` (the flag, the gates and the page in node), `forms/again.test.tsx` and `lib/shell/myDay.test.ts`.

#### WF-1a and UX-6 build notes (tasks 5891 and 5016, 2026-12-10)

**The column.** Migration 679 adds `crm_forms.design`, a JSONB object that is `{}` by default. `gateway/routes/crm/form_design.py` is its one reader and writer. A save keeps only the keys that change the page.

**The keys.** Each key is optional, and any other key is 422.

| Key | Value | With no key |
|---|---|---|
| `headline` | 80 letters at most | The form name, as before |
| `intro` | 240 letters at most | No line under the headline |
| `button` | 30 letters at most | "Send" |
| `look` | `clean`, `soft`, `bold`, `quiet` or `night` | `clean` |
| `columns` | 1 or 2. Two become one below 520 px | 1 |
| `corners` | `square`, `soft` or `round` | The corners of the look |
| `color` | `#rrggbb` | A near black, and a near white on `night` |
| `background` | `auto` or `clear` | `auto` |
| `logo` | true or false | No logo |

**The name never leaks.** A form with a headline shows only the headline to a visitor. This covers the page, the tab title, the closed page, the paused page and the title of the iframe code.

**The plain page.** A form with no design is the look `clean`. It has no headline of its own, so it shows the form name. Production held no form on 2026-12-10, so the new plain page changes no live form.

**The card.** The hosted page is a card on a ground, from 640 px. An embed has no card and no ground, so it fits the website. Both embed codes send `embed=1`. With that key, the page also tells its frame its height when `resize_target` allows it. A see-through form has no card either. The plain iframe code gets a height from its fields, because no script sizes it.

**Security.** No stored value reaches the CSS as it is. A look, a corner and a background pick constants of the module. A colour must match `#` and six hex digits. The save checks it, and each read checks it again. `esc` escapes the three texts. The button word also goes through `script_json`, because the script puts it back after a refused post.

**Contrast.** The server picks black or white words for the button, whichever reaches 4.5:1. A button that does not stand out from the page gets a border. So no choice makes a page that a person cannot read.

A see-through page shows the website of the customer. The server cannot see that colour, so it draws for a light website. A member must ask for it with `clear`, and no look gives it alone. `night` keeps its dark page with `clear`, because a hosted link opens on white.

**The logo.** It is the logo of the company settings, read in the bound tenant session, in a savepoint. Only a PNG, JPEG or WebP `data:` URL shows, and its bytes must say the same type. The CSP gains `img-src data:` only for a page that draws a logo.

**The preview.** `routes/crm/form_preview.py` holds `POST /crm/forms/preview`. It has the gates, the CSP and the headers of the preview of a saved form. It draws each part that is valid and leaves out the others. The app shows it in a frame with an empty `sandbox`. That frame has no response header, so the preview page says its CSP in a tag too. The editor loads it again 0.4 seconds after the last key.

**Two columns.** The page script hides the form after a post. A plain `display:grid` would show it again, so the rule names `form:not([hidden])`.

**The chat.** `crm_create_form` and `crm_update_form` take `design`, and the card shows it in words. A change holds only the keys that change. The tool keeps the rest, because the route replaces the whole design.

**Not built.** Automatic dark, the width, FX-28 (Back) and FX-35 (labels from right to left) stay with UX-6. So does the accessibility test of FX-24. The `{form}` word of the thank-you mail still prints the form name.

**Fence.** `tests/unit/test_crm_form_design.py`, `tests/unit/test_crm_forms_r8.py` (R8, `TestTheDesign`), `tests/unit/test_crm_form_write_tools.py`, `lib/forms/design.test.ts`, `lib/forms/livePreview.test.ts` and `components/forms/forms.test.tsx`.

#### Modules, the build rows (audit of 2026-12-10, tasks 2734, 5896 and 5897)

**The shape.** A module that a company makes is a Studio object of the system package `crm` (D205.5). It is the store of the catalog product. It needs no migration and no second table.

**The order.** CRX-1a goes first. Then CRX-1b and WF-2c go beside each other. WF-2d goes last. Each slice ships dark behind `CRM_MODULES_ORGS`.

| Slice | Task | Tier | Builds | Done when |
|---|---|---|---|---|
| CRX-1a, the store | 2734 | HIGH | `packages_store.add_org_object`, `POST /crm/modules`, `POST /crm/modules/{m}/records`, and the two GET paths and the PATCH path for a name that starts with `m_`. No screen | Two creates at once give two modules. A changed `crm_objects.MANIFEST` keeps them. `/crm/products` still answers. Company B reads none. Flag off gives 404. A member who is not a CRM admin gets 403. The newest record is first. Fence: `test_crm_own_modules_r8.py` |
| CRX-1b, the screen and the chat | 2734 | STANDARD | The rail row, the list, the record sheet, the edit row and a "New record" dialog. The board is the Studio board with a small adapter, and a drag PATCHes `stage`. The chat tools `crm_create_module` (one card) and `crm_add_module_record` join the pack `crm-forms`. It stacks on PR 4256 | A member adds a record, edits it and drags it. Mira makes a module |
| WF-2c, a form feeds a module | 5896 | HIGH | `resolve_target(db, id)` at each `target_for` site: `forms.py`, `public_form.py` and `form_test.py`. The new file is `form_module.py`. The editor shows a list in place of the Lead and Deal tabs. It stacks on PR 4256. **BUILT 2026-12-11, in review** | A post makes one module record that links to one contact. The same post again is `duplicate`. A module id of company B resolves to nothing. With the module gone, the row stays `needs_fix`. R8 proves each one |
| WF-2d, a module from a form | 5897 | HIGH | `POST /crm/forms/{id}/module`. Each question becomes a field, and then the form maps to them, in one transaction. An admin gets a "New module" button, and the chat gets `crm_module_from_form` (one card). It reuses the move check of WF-2a. **BUILT 2026-12-11, in review** | "Event sign-up" gives a list, a board and a mapped draft. A stale version gives 409 and no module |

**Out of these slices.** A rename or a delete of a module, the delete of a field, the association table, tags, segments, totals and the export stay out. An imported Zoho module is not a destination, because its records come from Zoho.

#### CRX-1a build notes (task 2734, 2026-12-10)

**Status: MERGED (PR 4329), no migration, dark behind `CRM_MODULES_ORGS`.** It is server only. The code is `routes/crm/own_modules.py` and `packages_store.add_org_object`.

| Route | Who | Answer |
|---|---|---|
| `POST /crm/modules` (`name`, `fields` as a list of `{label, type}`, `stages`) | A CRM admin | 201, the module. `api_name` is its id |
| `PATCH /crm/modules/{m}` (`stages`) | A CRM admin | 200, the module. It adds stages and changes their order |
| `POST /crm/modules/{m}/records` (`name`, `owner_email`, `fields`) | Each CRM member | 201, the record page |
| `DELETE /crm/modules/{m}/records/{id}` | Each CRM member | 204. The record history of the Studio store keeps the old values |
| `GET /crm/modules` | Each CRM member | The imported modules, and then the modules of the company with `own: true` |
| `GET /crm/modules/{m}/records`, `GET .../{id}`, `GET .../{id}/timeline` | Each CRM member | The shapes of an imported module. The timeline is empty |
| `PATCH /crm/modules/{m}/records/{id}` (`name`, `owner_email`, `fields`) | Each CRM member | 200, the record page |

| Refusal | Answer |
|---|---|
| The flag is off, or the module is of another company | 404 |
| A member who is not a CRM admin makes a module | 403 |
| A Mirror org writes | 409 `mirror_mode_module` |
| The CRM has a list with this name | 409 `module_name_taken` |
| The company has 20 modules, or a cap of the Studio store is full | 409 `module_no_room` |
| A bad name, stage or field | 422 `name_invalid`, `stage_invalid` or `field_invalid` |
| A list of stages leaves a stage out | 422 `stage_in_use` |
| Another admin changed the stages at the same time | 409 `stages_changed` |
| A bad record | 422 `field_unknown`, `field_invalid`, `contact_not_found` or `owner_not_member` |

1. **The repair.** `ensure_system_package` gives the sync the objects of the code and then the objects of the company. Its fast path hashes the part of the code only. So a new release keeps each module, and `/crm/products` still answers. The store never checks a stored module again (`keep`), so a stricter rule of a later release refuses a new module only.
2. **The lock order** is the one of a publish: the `apps` row, and then the org lock. The cap and the name are read under the row lock.
3. **The id.** The server makes `m_` and 12 hex digits. An object of the code never starts with `m_`.
4. **A name is used once.** Two modules cannot have one name, in any case. Nothing deletes a module yet, so a copy would stay. A name takes no hidden character. A joiner of an emoji is legal, and the comparison of two names leaves it out.
5. **Six fields.** Each module has `name`, `stage`, `added_at`, `owner`, `contact` and `answers`. The first three are hot. A field of the company is never hot.
6. **The field types** are `text`, `longText`, `number`, `money`, `date`, `datetime`, `checkbox`, `email`, `phone`, `url`, `person` and `rating`. A dropdown is refused, because only the stages have a route that changes choices.
7. **The server checks the owner and the contact.** The Studio store checks only their shape. `added_at` is the time of the server.
8. **The order** is `added_at`, the newest first. The list also sorts by `name` and `stage`, and it filters by text, email, person and stage.
9. **No Undo.** The Change history keeps one row of each new module, in the area `module`.
10. **No way back.** A release from before CRX-1a answers 503 on `/crm/products` for a company with a module. So do not flip the flag before that release is final.
11. **The type words.** `field_defs` uses the words of the CRM screens. `longText` reads as `textarea`, `checkbox` as `boolean`, `relation` as `lookup`, `person` as `text` and `rating` as `number`. A money value stays `{minor, currency}`, and its word is `money`.
12. **What CRX-1b must handle.** With the flag on, the rail of today shows the modules. Its sorts "Owner" and "Modified" give 422 on a module of the company. The totals, the field list and the company search do not read such a module yet.
13. **The limits of a list.** The owner filter works up to 5,000 records, because `owner` is not hot. The list reaches 10,000 records. Past that count the answer says `total_at_least: true`.
14. **A contact that is gone.** A delete of the contact, or a start over of the CRM, leaves the id on the record. The record then shows no link.
15. **The other names.** A module cannot take the name of a record type or of an imported module.
16. **The stages.** A stage never goes, even when no record holds it. `packages_store.set_org_object_options` changes the stored field and the stored manifest in one savepoint. The first stage is the one of a new record.
17. **A delete is final.** The route has no Undo, as each other write of a module.

Fences: `test_crm_own_modules.py` and `test_crm_own_modules_r8.py` (R8).

#### WF-2c build notes (task 5896, 2026-12-11)

**Status: BUILT 2026-12-11, in review, no migration, dark behind `CRM_MODULES_ORGS`.** A member opens a form and picks a module in "Send each answer to". The chat does the same with `crm_update_form` or `crm_create_form`. The code is `routes/crm/form_module.py` and `form_targets.TargetSource`.

| A post | Outcome | What it makes |
|---|---|---|
| A new person | `created` | One contact, and one record of the module that links to it |
| A person that the CRM knows | `linked` | One record. The contact does not change |
| The same answers of this form again, in 10 minutes | `duplicate` | Nothing |
| A question maps to a field that is gone | `needs_fix` | The record, with each answer in `Answers` |
| The module is gone, or the org left the flag | `needs_fix` | The contact only. The note on it says why |
| The Studio store has no room for one more record | `needs_fix` | The contact only. The note on it says why |
| The read of the module failed, or the store is busy | `failed` | Nothing yet. The retry job makes the record |

1. **The tenant** comes from the row of the token only. The target id comes from the stored form under its lock. No key of the body names a place.
2. **The resolver** is `form_targets.post_target`. It reads in its own savepoint, it writes nothing, and it never raises. It takes no lock and makes no anchor row.
3. **Who makes the record.** The actor is `system:form`, and the Studio viewer is an address that no member has. The owner comes from the owner rule of the form.
4. **The lock order.** A post takes the person locks first, the email and then the phone. The org lock of the Studio store is last. Each wait has a bound, because a post holds a connection of the gateway: 1 second for the form row and for a person, and 100 ms for the org lock. Past the bound of the form row, the visitor gets 503 and sends again. Past the other two, the retry job makes the record.
5. **The duplicate check** needs an email or a phone. Two visitors of a poll may send the same answers, and each one makes a record.
6. **The note and the task** go on the contact, as a module record has no timeline yet. A post with no email and no phone makes no contact, no note and no task.
7. **The fields.** A question maps to `module.<key>` or to `contact.<key>`. Money, date with time, and person take no form answer. `Answers` always holds every answer.
8. **A value that a field refuses** stays in `Answers`. An example is a phone with no country code.
9. **The picker.** An org with no module sees the two buttons of before. With a module, it is one list: Lead, Deal, and then "Your modules". A pick maps each question that it can.
10. **A module has no pipeline**, so the pipeline lists and "Depends on an answer" hide.
11. **The link.** Results opens the record at `/crm?tab=module&module=<m>&mrec=<m>:<id>`.
12. **The text of a visitor.** A visitor types the values of a record that a form makes. So the chat reads each value of a module of the company inside « », as data (FX-62).

Fences: `test_crm_form_module.py`, `test_crm_form_module_r8.py` (R8), `test_crm_form_module_tools.py` and `components/forms/place.test.tsx`.

#### CRX-1b build notes (task 2734, 2026-12-11)

**Status: BUILT 2026-12-11, in review, no migration, dark behind `CRM_MODULES_ORGS`.** With the flag off, nothing shows: the rail has no "New module" row, and the route answers 404.

**What a person does.**

1. **Makes a module.** A CRM admin of a Native CRM sees "New module" in the rail, in the group "More modules". The group opens by itself while the company has no module. The dialog asks for a name. It asks for the stages as chips (New, In progress and Done to start). It asks for the fields as rows, with a name and a type in plain words. Before Create, it says that stages and fields stay for good. The sentence is one constant: `NO_TAKING_AWAY` in `lib/ownModules.ts`, and `MODULE_NO_TAKING_AWAY` in `agents.py` for the card. A refusal of the server shows beside the part that it names.
2. **Uses the list.** The list sorts by name, stage and added date, and it searches by name. Its filters are the stage and the owner. The sorts "Owner" and "Modified" give 422 on this module, and so does the date range. So the list does not offer them. The New button (also in the app bar) opens a dialog. The dialog asks for the name, the stage, the owner and each field. A record opens in the side card. Each field edits there, with the owner and the contact (`ModuleEditRow`).
3. **Sees the board.** The layout switch of the list view bar has a Board. The lanes are the stages. It is the Studio Board (`StudioBoard`) with a small door adapter (`moveDoor`). A drop sends one `PATCH` of `fields.stage`. The keyboard (Space and the arrows) and the "Move to" menu of a phone make the same move. A refusal puts the card back and shows its words. The board reads at most 100 cards, and says so when the module holds more.
4. **Reads an empty state that helps.** "No records yet. Add one, or let a web form fill this in." A search with no hit offers "Clear filters".
5. **Uses the chat.** "Make a module for event sign-ups with company size and city" calls `crm_create_module`. Its card names the module, each stage and each field. The card has the sentence of item 1. "Add Asha to Event sign-ups" calls `crm_add_module_record`. Its card names the module, the stage and each value. Both are in the dark pack `crm-modules`. `crm_list_modules` names the company's own modules as its own. It gives them a block of their own, and it never calls them Zoho modules. A company with no module of its own gets the old answer, byte for byte.

**Server changes.** `GET /crm/mode` gets the key `modules`, true for a Native org on `CRM_MODULES_ORGS`. The screen reads it for "New module". Each module route checks the flag again.

**The place of Delete.** The record card has a menu (`OwnRecordMenu`). It draws nothing until `onDelete` is passed to the record sheet. The slice that adds the DELETE of a record passes it.

**Types.** The dialog offers Text, Long text, Number, Date, Yes or no, Email, Phone and Web link. Money, Date and time, Person and Rating are left out, because the shared editor does not round-trip them yet. A dropdown stays out, as `own_modules.py` says.

**The pack is dark.** `crm-modules` is not in `FOLLOWS`. `packs_on` adds it only for an org on `CRM_MODULES_ORGS` that holds `crm-records`, and `_tool_injection.MODULE_WRITES` takes both tools from the run of any other org. So with the flag off, each tool list, each persona and each golden is the one of main. Its words and its references load it by a request such as "make a module" or "add Asha to the Event sign-ups module". Fence: `test_crm_modules_pack_dark.py`.

**A held chat drops both writes** (no owner decision keeps them), as it drops the seven form writes.

**Two people drag one card.** The last write wins, and the board shows the stage that the server holds after the next read.

Fences: `crmModules.test.ts`, `test_crm_own_module_tools.py`, `test_crm_modules_pack_dark.py` and `test_crm_own_modules_ui.py`.

#### WF-2d build notes (task 5897, 2026-12-11)

**Status: BUILT 2026-12-11, in review, no migration, dark behind `CRM_MODULES_ORGS`.** A CRM admin makes a module from the questions of a form, and the form then sends its answers there. The route is `routes/crm/form_new_module.py`. The rules of the proposal are `acb_common/form_module_plan.py`.

**What a person does.**

1. A CRM admin opens a form and opens "Send each answer to". The list ends with "New module". Nobody else sees that row. A company with no module gets the list in place of the two buttons, for such an admin only.
2. A dialog opens. It proposes a name, the stages New, In progress and Done, and one field for each question. The person takes a field out or gives it another name. The type follows the question.
3. The person presses "Make module". The form now feeds the module, and the editor shows it.

**The route.** `POST /crm/forms/{id}/module` takes `{version, name, stages, fields, changes}` and answers 201 `{form, target}`. `fields` is a list of `{question, label}`. The server gives each field its type. `changes` holds the edits of the form that are not saved.

| Refusal | Answer |
|---|---|
| The org is off `CRM_FORMS_ORGS` or off `CRM_MODULES_ORGS`, or the form is of another company | 404 |
| A member who is not a CRM admin | 403 `not_crm_admin` |
| A stale version | 409 `version_conflict` |
| A closed form | 409 `form_closed` |
| A name that the CRM has already, or no room | 409 `module_name_taken` or `module_no_room` |
| A form with no question | 422 `form_no_questions` |
| A question that the form does not have, or two fields for one question | 422 `question_unknown` or `question_twice` |
| The Studio store is busy | 503 `store_busy` |

1. **One transaction.** The order is the mode, the form row `FOR UPDATE`, and then the locks of the Studio store, as a post takes them. Each refusal and each fault leaves the session, so no module and no change of the form stays. `own_modules.make_module` is the one path of a new module. `forms.save_change` is the one write of a change of a form, and the PATCH calls it too.
2. **A form in use.** The route runs the checks of WF-2a: a move, and the checks of a publish for a live or paused form. The dialog shows the words of the move above its button, so one click confirms both.
3. **The types.** A dropdown becomes a text field, because a module takes no dropdown. The dialog and the card say so. The marketing box is no question, so it makes no field.
4. **The name.** Each module has a Name already. So a text question "Name" fills the name of the record, and it makes no field of its own.
5. **One answer, two places.** `maps_to` gets an optional key `also`. The first email, the first phone and the name questions fill a field of the module. They also fill the person in the contacts (`contact.email` and others). So the record links to a contact, as in WF-2c. Only a field of a module takes `also`, and a form with none stores the two keys of before.
6. **The module is gone later.** The answer still makes the contact, because the second place stands alone.
7. **A question that the person takes out** gets no field. An email, a phone or a name still finds the person. Each other answer stays in "Answers".
8. **A form that nobody saved.** The editor saves the draft first, in the same click. A form with no name takes the name of the module. When the module is refused, the draft stays, and the dialog keeps what the person typed.
9. **No Undo.** No route removes a module. So the dialog and the card say: "The module, its stages and its fields cannot be taken away later." The person can send the answers to another place.
10. **No way back.** A release from before WF-2d refuses a save of a form whose `maps_to` has `also`. So do not flip the flag before that release is final.
11. **The chat.** "Make a module from this form" calls `crm_module_from_form`. One card names the module, its stages, its fields and the form. The tool is in the dark pack `crm-modules`. A held chat drops it.
12. **The keyboard.** The open list holds the focus when it ends with "New module" (`SelectButton` `containFocus`). Before, Tab left the list for the page behind it.

Fences: `test_crm_module_from_form.py`, `test_crm_module_from_form_r8.py` (R8), `test_form_module_plan.py`, `lib/forms/moduleFromForm.test.ts` and `components/forms/moduleDialog.test.tsx`. Both sides read the cases of `tests/fixtures/form_module_plan.json`.

#### WF-2a and WF-2b build notes (tasks 5894 and 5895, 2026-12-10)

**The move (WF-2a).** A CRM admin changes the target, the pipeline, the stage or the rules of a form in each state but closed. The token stays, and each old record stays as it is. The next answer goes to the new place.

| Who, and what state | Answer of the PATCH |
|---|---|
| A CRM admin: draft, live or paused | 200, after the checks of the state |
| A member: a draft with no answer | 200 |
| A member: a draft with an answer | 409 `form_live` |
| A member: live, paused or closed | 403 `not_crm_admin`, as before |
| Each person: closed | 409 `form_closed` |

**The checks.** A live or paused form takes the checks of a publish. So a change from Lead to Deal needs a Deal field for each question that saves to a Lead field. The refusal is 422 `unknown_field_key`, and its message names the question.

**The history.** A move writes one Change history row (UX-7a). The row holds `routing` too, so a change of the rules alone also shows.

**The race.** The PATCH and a post both lock the form row. The post takes the target, the questions and the rules from the row under the lock. So an answer goes to the old place or to the new one, and never to a part of each. When the questions changed while the post waited, the door checks the answers again. A miss is 422 `reload`, and nothing is stored.

**A waiting answer.** An answer that waits for a retry (UX-1b) finishes in the new place. It made no record yet, so it has no old place. Often the move is the repair of the place that failed. When the form now needs an answer that the visitor never gave, the outcome is `needs_fix`.

**A known person.** FX-67 holds across a move and across rules. One person is one lead, and the form changes no field of it. So a known lead stays in its old pipeline, with a note and a task. A Deal form makes a new deal in the new pipeline. The same answers inside 10 minutes stay a duplicate.

**The rules (WF-2b).** Migration 685 adds `crm_forms.routing`, a nullable JSONB column. `gateway/routes/crm/form_routing.py` reads it, checks it and picks with it. The shape is `{"field_key", "rules": [{"choice", "pipeline_id", "stage_id", "owner_rule"}]}`, with 1 to 20 rules. Null is one place.

**"Anything else" is the form's own place.** It is the pipeline, the stage and the owner rule that the form has already. The column holds no second copy. So a form needs no new key to have it, and old code during a deploy sends each answer there.

**The owner of a rule** is one member, or none. With none, the owner rule of the form decides. A rule has no round robin in this slice, so the form keeps its one `rr_cursor` under the form lock. A rule with an owner moves no cursor. When that member left, the owner rule of the form decides.

**The pick.** The server reads the stored rules and the checked answer only. No other key of the body and no query names a place. These answers go to "Anything else":

- an empty answer, and a choice with no rule
- a choice that the question does not offer
- an answer to a question that is gone, or that is no dropdown

**A choice that the question does not offer.** The door takes such a text for the switch question only, and only on a form with rules. A page can be 24 hours old, and a member can change the choices in that time. Before, that visitor got an error, and the company got no lead. The answer stays on the submission and in the task. No CRM field takes it. When the question saves to a CRM field, the outcome is `needs_fix`. Every other dropdown refuses such a value with 400, as before.

**A place that is gone.** A rule whose pipeline or stage is gone, closed or empty goes to "Anything else". The outcome is `needs_fix`, and the first task says why. When "Anything else" is gone too, the fallback of S3 and S7 holds.

**The codes of a save.** 422 `routing_question` is a switch question that is gone or is no dropdown. 422 `routing_choice` is a choice that the question does not offer, or one that two rules name. `pipeline_not_found`, `stage_not_in_pipeline`, `stage_closed` (publish only) and `owner_not_member` keep their meaning. A pipeline of another org reads as not found (RLS).

**The test.** `POST /crm/forms/{id}/test` answers `place`, so a member sees where a test answer lands.

**The editor.** "Where do submissions go?" has "One place" and "Depends on an answer". The second has the question, one row for each choice, and "Anything else". `RoutingRules.tsx` draws it, and `lib/forms/routing.ts` holds the rules.

- A rename of one choice takes its rule along. A choice that goes away shows one plain line on its rule.
- With no dropdown question, one button adds one.
- A company with one pipeline gets a link to the CRM settings.
- A save that moves a form in use asks once, with the words of FX-15.

**The chat.** `crm_create_form` and `crm_update_form` take `routing`, and the card says the rules with the names of the pipelines. The card of a move says the sentence of FX-15. `crm_test_form` says where the answer lands.

**Not built.** A round robin for one rule. A second lead in another pipeline for a person who is known. An automatic new mapping when the target changes.

**Fence.** `tests/unit/test_crm_form_routing.py`, `tests/unit/test_crm_form_routing_r8.py` (R8, two orgs), `tests/unit/test_crm_form_routing_tools.py`, `lib/forms/routing.test.ts` and `components/forms/routing.test.tsx`.

#### UX-8 build notes (task 5018, audit of 2026-12-08)

**Scope.** UX-8 builds two things. The bell row of FX-47 tells the owner of a
mailbox how many thank-you mails wait for a reconnect. A static fence keeps
the form path free of credit, plan and lifecycle reads (decision 5). UX-8
adds no migration and no flag. It ships dark behind `CRM_FORMS_ORGS` and
`CRM_FORMS_MAIL_ORGS`.

**Not in UX-8.** These depend on billing work that is not built.
- The suspended-org rule of FX-21. The gateway has no reader of the org
  lifecycle for a feature gate. `organization.registry_status` and
  `registry_capabilities` are display data, and no code may gate on them
  (`console_resolve.py`, `admin/me.py`). The rule waits for the Console to
  send a feature capability to the deployment (WS-CM, WS-PLN).
- The owner banner of FX-22. No gateway read says "the plan is at its
  limit". The banner waits for WS-PLN. It is UI, and UX-8 is gateway only.
- UX-8 drops "The thank-you mail waits" of FX-22. The mail spends no credit
  and no seat. A mail that waits for a state that no code holds never sends.
  A later plan slice that sets a mail quota adds its own rule.

**The rule of decision 5.** A form never drops a lead for a credit, seat or
plan limit. No module of the form path reads a credit balance, calls the
Router or reads the org lifecycle. The fence is
`tests/unit/test_crm_forms_plan.py`.

**The waiting-mail row (FX-47).**
- Who: the member who owns the private mailbox of the mail. The match uses
  `private_predicate` of the mailbox seam. The member needs no admin right,
  because only the owner can reconnect a private mailbox. An admin who does
  not own the mailbox gets no row. A shared mailbox gives no row.
- When: the org is on `CRM_FORMS_MAIL_ORGS`, and so on `CRM_FORMS_ORGS`.
  The CRM access rule passes for the member. The member holds
  `feature:email`, because the row opens the Email page.
- The mailbox needs a reconnect. The rule is
  `email_ingestion.auth_failure.needs_reconnect`, the same rule that sets
  `needs_reconnect` for the reconnect banner of the Email page. The code
  `sign_in_failed` alone is not enough: the send job also writes it for a
  timeout, a 429 or a 5xx, and `attempts` counts each claim, a pause too.
  So a healthy mailbox gives no row.
- What counts: rows of `crm_form_mails` in the bound org with status
  `queued`, `error_code = 'sign_in_failed'`, `attempts >= 2`, and
  `created_at` in the last 7 days (`form_mail.EXPIRE_DAYS`).
- One row for each mailbox. The id is `crm_forms:mail_wait:<mailbox id>`.
  The kind is `form_record`, so the client does not change.
- The title is "Reconnect your mailbox. {n} thank-you mails wait." For 1
  mail, it is "Reconnect your mailbox. 1 thank-you mail waits."
- The detail is the address of the mailbox. It is the member's own text. The
  row holds no visitor address, no answer and no form text.
- The link is `/email?account=<mailbox id>`. The Email page shows its
  reconnect banner for that mailbox.
- The row leaves when the mailbox no longer needs a reconnect, or when no
  row counts: a send passes, the 7 days end, or the row fails.
- The SQL lives in `form_mail.py`, the one module that runs SQL on
  `crm_form_mails` (`waiting_for_reconnect`). Each table of the statement
  names the org. The index `crm_form_mails_mailbox_idx` serves it.
  `form_mail.my_waiting_mails` opens the one tenant session.
- The read runs in the `crm_forms` needs source, in its own time limit, as
  the UX-1c notices do. The two notice reads run at the same time. A failed
  or slow read drops only its own rows, and keeps the other rows. It logs
  the error type only.
- The notice rows keep their cap of 5 (`FORM_NOTICE_MAX`), and the
  waiting-mail rows come first.

**A reconnect.** The reconnect in `email/transport/oauth.py` sets
`sync_status = 'idle'` and clears `sync_error`. So the bell row leaves at
the next read of `GET /shell/needs`, which has no cache. The My Day feed can
show it for one more cache life (see "The cache").

Decision of 2026-12-08 (task 5018): a reconnect does not wake a waiting
mail. The mail sends at its next try, at the normal back-off of N3, at most
6 hours after the reconnect. No code in `email/transport/oauth.py` changes.
A row older than 7 days drops, as N3 says.

**The cache.** The answer key of `MY_DAY_CACHE` holds the member, so one
member never sees the row of another. UX-8 adds no part to the hash. The
send job bumps no feed version, so the row can show or leave late by one
cache life.

**Fence.** `TestTheWaitingMail` in `tests/unit/test_crm_thank_you_queue.py`
(R8, two orgs, two members, a shared mailbox, the count and the row through
the real needs read). `TestTheFormBell` in `tests/unit/test_shell_needs.py`
(the row, the flag, the faults and the cap).
`tests/unit/test_crm_forms_plan.py` (static, decision 5). That fence reads
direct imports and literal names only. It covers `forms.py` too.

#### Rules for a suspended org (deferred, waits for WS-CM and WS-PLN)

⚠️ **The owner has not decided these rules.** The UX-8 audit wrote them so
that the builder of the later slice does not choose alone. The owner must
confirm them before that slice starts. The open point is decision 5 against
FX-21: does the form of a suspended org stop, or keep taking leads? This
text keeps FX-21, so the form stops.

**The source.** The door never calls the Console. It reads one org fact that
the Console sends to the deployment, from the one lifecycle machine
(`customer_console/lifecycle.py`). No code reads `registry_status` for it.

**The states.** `trial`, `active` and `past_due` take posts. `past_due` is
grace, so it shows nothing to the visitor. `suspended`, `cancelled` and
`deleted` take no posts.

**The visitor.** A form of an org that takes no posts shows "This form is not
available." The page and the post use the bytes of FX-20 and FX-21. No answer
names the plan, the bill or the state.

**The cache.** The handler reads the fact in its own `tenant_session`, one
row by key, on each request. No process cache. A suspend then applies at the
next request.

**A failed read.** The door fails OPEN. It serves the form and stores the
post. A fault must not drop a lead of a paying org (decision 5). The cost of
fail open is a few posts of a suspended org, data that the org owns, with no
AI and no money spent.

**The retry job.** A retry of a post that the door took still writes the
record. The door took the post while it served the org (the rule of a
paused form in UX-1b).

**Queued mail.** The send job pauses a mail of an org that takes no posts.
The row stays `queued` with the code `org_suspended`, and it drops at 7
days (N2, N3).

**The admin.** A suspended org's admin sees the billing banner of the
Console. The forms list shows "Your forms are off until the account is
active." No forms notice names an amount.

#### UX-7 build notes (task 5017, audit of 2026-12-08)

**Scope.** UX-7 has four parts. Each ships dark behind `CRM_FORMS_ORGS`. No part adds a migration.

| Part | Builds | Rung | Gate | Status |
|---|---|---|---|---|
| UX-7a | FX-55: a Change history row for each form write. The server is task 5670. The History tab on the form is task 5671 | 3 | AGENT-SAFE | Server BUILT 2026-12-08 (task 5670), in review. History list BUILT 2026-12-11 (task 5671), in review |
| UX-7b | FX-54: an admin deletes one submission | 3 | AGENT-SAFE. The owner took D1 and D5 | Server BUILT 2026-12-10 (task 5017), in review, no migration. The chat tool of D5 waits for a slice of the chat tools (S10) |
| UX-7c | FX-53, FX-70: an admin erases the form data of one person | 3 | AGENT-SAFE. The owner took D2 and D3 | Cleared 2026-12-08 (task 5017). Not built |
| UX-7d | The delete in the Submissions tab, and the Erase dialog | 3 | Waits for UX-2 (task 5012) | Waits for UX-7b, UX-7c and UX-2 |

**Non-goals.** UX-7 does not erase chat messages, chat summaries, Mira memory, a mail in a member's mailbox, workflow run output, proxy logs or backups. WS-37 owns erasure across the product. UX-7 adds no retention purge (FX-77).

**UX-7a. The form history.**

- Each of the 8 form write routes calls `change_log.log_change` in its own transaction. The area is `form`, and `entity_id` is the form id.
- The 8 routes are the POST, the PATCH and the DELETE of a form, and its `publish`, `pause`, `close`, `rotate-token` and `confirmation-mail/approve` routes.
- The area is not an admin area, because a member drafts a form. It has no Undo, so each row has `reversible: false`.
- The action is `create` for the POST, `delete` for the DELETE, and `change` for each other route.
- The ladder is `company` for create, PATCH and pause, and `always_ask` for publish, close, rotate, delete and approve.
- `before` and `after` hold the keys of the form config only. These are `name`, `status`, `target`, the pipeline and stage ids, and `fields` (key, label, type, required, placeholder, options, maps_to).
- They also hold `owner_rule`, `allowed_origins`, `thank_you`, `show_marketing_box`, `source_tags`, `daily_cap`, `privacy_contact`, `campaign_id`, `closes_at`, and `confirmation_mail` with no approval hash.
- A PATCH stores the changed keys only. A create stores the config in `after`, and a delete stores it in `before`.
- No row holds a token. A rotate stores `{"token": "old"}` and `{"token": "new"}`.
- When `before` or `after` passes 60 KiB, both store `{"changed_keys": [...]}` (`change_log.bounded`). So the write never fails on the 64 KiB CHECK of migration 341.
- A chat write logs `via='chat'`, and a UI write logs `via='ui'` (`change_log.via_of`).
- A publish of a live form, a pause of a paused form and a PATCH that changes no value log nothing. A refused write (403, 404, 409, 422) logs nothing.
- `GET /crm/change-history` takes the key `entity`. The History tab reads `area=form&entity=<id>`.
- The reader rule of the route binds. An admin reads every row, a member reads only their own rows, and a second org reads none.
- **Who can read a name.** The config can hold member addresses: the owner rule, the privacy contact and the approver of the mail. It holds no visitor value. The chat tool `crm_change_history` has the same readers as the route.

**Done when (UX-7a).** Each point above has a test in `tests/unit/test_crm_forms_audit_r8.py` (R8, two orgs). `tests/unit/test_crm_change_history.py` lists the 8 routes as logged, and `form` in `NO_UNDO_AREAS`. The History list and its test are task 5671.

**The History list (task 5671).** It is in the History dialog of the form editor, beside the versions of WF-3c. An Update is in the versions only, so no change shows twice. Only a CRM admin of an org on `CRM_FORM_STUDIO_ORGS` sees the list. The list is `ChangesOfOne` of `ChangeHistory.tsx`. Fence: `forms/history.test.tsx`.

**UX-7b and UX-7c: the owner answers.** On 2026-12-08 the owner took all five defaults (the question on task 5017):

- D1. A delete of one submission also deletes its consent rows and its mail row.
- D2. An erasure always keeps the hash of the address on the do-not-mail list.
- D3. An erasure lists the matching CRM records first. A record that a form made is ticked for delete. It never deletes a deal.
- D4. Before the `CRM_FORMS_MAIL_ORGS` flip, the do-not-mail hash takes a secret key.
- D5. The chat can delete one submission, with a card each time. An erasure is on screen only.
- CRX 2a (task 6055) adds to UX-7c: an erasure also sets `crm_deals.first_touch` to NULL on each deal of the person, because D3 keeps the deal. The delete of a lead already clears it on the deals of that lead.

Only a CRM admin does either act. A lawyer still reads D2, D4, the identity check of a request and the backup rule. The build notes of each part land with its pull request.

**Fence.** `tests/unit/test_crm_forms_audit_r8.py` (UX-7a). UX-7b and UX-7c add `tests/unit/test_crm_forms_erasure_r8.py`. Both are R8, with two orgs, and both are in `tests/fences.json`.

#### UX-7b build notes (task 5017, 2026-12-10)

**The route.** `DELETE /crm/forms/{form_id}/submissions/{submission_id}` answers 204. It is in `routes/crm/form_erase.py`, which registers on the CRM router. The flag gate `flags.require_crm_forms` runs first (404).

- Only a CRM admin deletes (`admin:access:manage`), else 403 `not_crm_admin` (D5). The check runs before the route opens a session.
- A form that is not in the org, a deleted form, a bad id, and a submission of another form are 404. So a second org gets 404 and loses nothing.
- The delete runs in Mirror mode too. It touches no record and no table of the sync.

**One transaction.** The route reads the form `FOR UPDATE`, then the submission `FOR UPDATE`. That is the lock order of the door and of the retry job. Then it deletes in this order, because each key to the submission is ON DELETE NO ACTION:

1. The mail row, in any status, through `form_mail.delete_for_submission`. `form_mail.py` stays the one module that runs SQL on `crm_form_mails`.
2. Each consent row of the submission (D1).
3. The submission row, with its answers, its retry key and its address hash.
4. One Change history row: the area `form`, `entity_id` the form id, the action `delete`, the ladder `always_ask` and `reversible: false`.

A failure at any step rolls back all four. `before` holds the submission id, its time, its outcome, its record kind and id, and the counts of the consent and mail rows. It holds no answer, no page, no tag and no address hash. `after` is null.

**Each row that names a submission, and what the delete does.**

| Row | The delete |
|---|---|
| `crm_form_submissions` | Deletes the row |
| `crm_consents` (`submission_id`) | Deletes each row (D1). B2 of the S4 build notes now names `form_erase.py` as the one module that deletes a consent row. Only a merge (`merge.py`) updates one, and it moves the record id only |
| `crm_form_mails` (`submission_id`) | Deletes the row, also in `sending`. Then `form_mail.finish` finds no row, so the send job writes no status and no audit row. A mail that the provider has already taken still goes out |
| `jobs` of `crm.form_retry` (payload `submission_id`) | Keeps the row. Its next try finds no submission, writes nothing and completes. `jobs.prune` deletes it after 30 days |
| The lead, deal, contact, notes and tasks that the post made | Keeps them. They have no key to the submission |
| `crm_forms.submissions_total` | Keeps the count. It counts posts and holds no personal data |
| The daily cap and the minute limit | They count stored rows, so a delete frees one place |
| `crm_form_submissions.idem_key` | Goes with the row. A replay of the same post after the delete stores a new submission |
| `mail_optout_links` of a sent mail | Keeps the row. It holds a hash only, and no key to the submission, so the person can still opt out |
| The `crm.form.submitted` event and workflow runs | Not touched. The non-goals of UX-7 hold |
| `crm_deleted_records.merged` (741) of a merge | Keeps the bare submission id in the list of moved rows. It holds no answer. The Undo of that merge finds no row with that id and moves nothing |
| `crm_leads.first_touch` and `latest_touch` (714), `crm_deals.first_touch` | Keeps them. They are on the record, which stays (D1). The delete of the record takes them |

**Grants and migration.** The app role has DELETE on the three tables by the default privileges of the role scripts. No migration revokes it, so UX-7b adds no migration.

**Route ledger.** The route is a planned row `CRM-M10 S10` in the CRM manifest. D5 gives the chat a tool with a card, and that tool is not in UX-7b. So the ceiling of `tests/unit/test_crm_ui_actions.py` rises by one. At the merge with main of 2026-12-12 it went from 9 to 10. This is a recorded exception to "the ceiling only goes down". The slice of the chat tool pays it.

`test_crm_form_write_tools.py` names this row as the one planned form row. `tests/unit/test_crm_change_history.py` lists the route as logged.

**Not in UX-7b.** The chat tool and its `_LISTED_WRITES` entry (D5). The delete in the Submissions tab (UX-7d). The erasure of a person (UX-7c).

**Verification.** `tests/unit/test_crm_forms_erasure_r8.py` (R8, two orgs), `test_crm_forms.py`, `test_crm_consent.py`, `test_crm_change_history_scan.py`, `test_crm_ui_actions.py`, `test_crm_form_write_tools.py`, `test_crm_thank_you_queue.py` and `test_crm_public_form_retry_r8.py`.


#### UX-2, UX-5 text half and WF-1b build notes (tasks 5012, 5015, 5892, 2026-12-10)

**Status: BUILT 2026-12-10, in review, no migration, dark behind `CRM_FORMS_ORGS`.** The slice is UI plus one read change in the gateway.

**Tabs.** The editor has three tabs: Edit, Share and Results. Share keeps the url key `embed`, so old links work. Results is `?ftab=results`.

**Results tab.** It lists the stored answers, newest first. "Load more" reads the next cursor. Each row shows the time, the sender, the status, the source tag and the page. It also links to the lead, deal or contact.

**Rows.** A row opens to show each answer with its question. An answer whose question left the form shows "Removed" (FX-14).

**Empty.** The empty state has one action, "Go to Share". The record link opens in a new tab, so unsaved edits stay.

**Statuses.** The stored outcomes are `created`, `linked`, `duplicate`, `retrying`, `failed` and `needs_fix`. The table has no `spam` outcome, so no row says "Blocked as spam" yet. The words are ready for it. An unknown outcome reads "Other".

**The route.** `GET /crm/forms/{id}/submissions` takes `detail=1`. With it, each item adds `page_url` and `answers`. The answer adds `counts`: the `total` and one count for each source tag, for the whole form.

**The chat.** With no `detail`, the answer is as before. So the chat tool `crm_form_submissions` never reads visitor answers. The route adds no path, so the route ledger and `PLANNED_CEILING` stay as they are. R8: `test_crm_forms_r8.py`.

**Outside data.** Answers and the page address are visitor text. The UI draws them as text. It makes no HTML and no link from them. A test holds this.

**Share tab.** "Where is your website made?" offers eight builders and "I do not know". A choice shows the one code that builder takes, four steps and its known limit. The words come from the install table of Flow 2.

**Copy.** "Copy these steps" copies the code and the steps for a web person. It copies only and sends no mail. The script, iframe, link and QR cards stay under "Other ways". "Make new code" stays.

**Send a test.** A dialog with the questions of the saved form posts to `POST /crm/forms/{id}/test`. It says what a real answer would do, and that nothing was saved. The button is off while the editor has unsaved changes. The test reads the saved form. A member who is not a CRM admin sees the plain 403 line.

**Lead pipeline.** When the form makes Leads, "Where do submissions go?" shows the lead pipelines of the org and "No pipeline". It saves `lead_pipeline_id`. An org with no lead pipeline sees one muted line and a link to the lead statuses in the CRM settings. A closed form has the Lead and Deal switch and the pickers off, with the reason (WF-2a).

**Not built.** The "Blocked as spam" row. A clone button. UX-5 built the "Connected" state and the diagnostics (see "UX-5 build notes").

#### UX-5 build notes (task 5015, 2026-12-10)

**Status: BUILT 2026-12-10, in review, migration 686.** It follows `CRM_FORMS_ORGS`.

**No beacon and no route.** The load of the page already says which website shows the form. The forms host passes three requests only, so a beacon would need an owner approval. `FormSurface.view` calls `form_seen.record` as its last act, for a live form only.

**The two signals.** The script code sends `origin` and `page_url`. The iframe code sends neither, so the `Referer` names the website.

**What counts.** The load is in a frame. The website is `https`, with a public host name and no port. Our own hosts and the hosts of site editors do not count (FX-34). A form with allowed sites counts only those. A link that a person opens never counts.

**FX-64 is settled.** Anybody can send any `origin`, so a website on the list is a claim. The claim adds a line for a member, and nothing trusts it. No screen makes a link of it. `frame-ancestors` stays the one control.

**The column.** `crm_forms.seen_on` is a JSONB list of 10 websites at most, newest first. One entry is `{host, via, first_at, last_at}`.

**The host only.** The list never holds a path, a query or a fragment. A form can sit in the footer of each page, and a path can hold the secret of a visitor. Members and the chat read the list.

**The rule of 10 minutes.** The form writes a host at most once in 10 minutes. A full list gives up only a host that is older than that. So a flood of false sites makes at most 10 writes in 10 minutes. It takes no place of a site that the last minutes saw.

**It never hurts the page.** A fresh host costs no statement. A write takes the form row with `SKIP LOCKED`, so no visitor waits for a save. It changes no `version` and no `updated_at`, so an editor gets no conflict. A failure rolls back its own savepoint and leaves a log line.

**The answers.** Each `Form` answer carries `seen_on`. It is no key of `FormIn`, and it is not in the history. A list row carries `seen_host`. Both leave out a website that is not an allowed site now. A new link clears the list, because the old code stops at once.

**The Share tab.** "Waiting for your website" reads again every 15 seconds while the tab is in view. "Connected" shows the website and the time, and it reads once a minute. After 10 minutes in view the reads end, and "Check again" shows. The reads never touch unsaved edits.

**The other two states.** After 14 days with no load, the tab says "Not seen for a while". A read that fails says "We could not check".

**The help.** "It does not show up?" gives the likely reasons. It holds the exact policy line for a web person, with the real forms host. It names the allowed sites, and never the refused site, because the server keeps no record of it. It also says that a preview can count, and that the form loads at the scroll.

**The list of forms.** A live form shows its website. A live form with no website and no answer shows "Not connected yet".

**The chat.** `crm_get_form` says where the form was seen, in one line. The website is fenced as outside data.

**Known limits.** A website with `http://` never counts. A site that hides its address never counts. A builder that puts the code in a `srcdoc` frame does not count.

**A false green.** A preview on the host of the website itself looks like the website. So it can turn the mark green before the person publishes. The help says so.

**Fence.** `tests/unit/test_crm_form_seen.py`, `tests/unit/test_crm_form_seen_r8.py` (R8, two orgs), `lib/forms/embedDiagnose.test.ts` and `components/forms/connected.test.tsx`.

#### UX-4 build notes (task 5014)

**Status: BUILT 2026-12-08, in review, no migration, dark behind `CRM_FORMS_ORGS`.** The build follows the two recommendations of the audit of 2026-12-08: a result card in place of a "Test" lead, and a CRM admin only. The owner confirms both at the preview of the flag flip.

**Scope.** UX-4 builds the server half of the test submit, and its chat tool. The
editor button is the UI half (CRM-M10-UX-3). No migration. Dark behind `CRM_FORMS_ORGS`.

**Not in scope.** No test on the public door. No `is_test` key, column or tag. No
purge. No test of unsaved editor changes: the test reads the saved form. No send of
mail, not even to the tester.

**Why not the door.** The door is anonymous, and its token is public. A test flag on
the door is a flag that any outsider can set. It could stop the thank-you mail, skip
a limit, or mark a real enquiry for the purge. So the door has no test mode. The door
reads no `is_test` key, and a post that sends one is a normal post.

**Why no kept test record.** A kept test lead is a real row that each reader of the
CRM must filter. The dedupe makes it worse. A real post can link to a test lead, or
read a test submission as its twin, and a purge then deletes the real enquiry. A
rollback leaves no row for a later post to find.

**The route.** `POST /crm/forms/{form_id}/test`, body `{fields, tag, marketing}`.
`fields` is the same object as the `fields` of a public post. `tag` is optional.
`marketing` is the JSON `true` or absent.

**The gates, in order.** The CRM router gates. `flags.require_crm_forms` (404 off
the flag). `admin:access:manage`, else 403 `not_crm_admin`.

A Mirror org is 409 `mirror_mode_create`. An unknown or deleted form is 404. A
closed form, and a form past `closes_at`, is 409 `form_closed`, as at the door.

A draft has never passed a publish, so the checks of a publish
(`forms.check_publish`) run next for a draft only. A refusal is their 422 code. A
live or paused form gets no such check, so the test does what the door does. A
mapping that broke gives `needs_fix`, and an owner who left gives the fallback
owner. Then `public_form.check_values`: 400 `invalid` with `fields`, the same
texts as the door.

**The run.** In one savepoint, in the lock order of the door: the mode `FOR
SHARE`, the form `FOR UPDATE`, then the write of a post. The write is ONE helper of
`public_form.py`, which the door also calls. It holds the `create` of the target,
the submission row, the consent rows and `form_mail.enqueue`. The route reads what the
post wrote. Then it rolls the savepoint back.

The test skips the honeypot, the fill time, the consent version and the retry key.
It also skips the daily cap, the minute limit, the retry job and the event.

**The answer.** `{outcome, record_kind, record, place, task_to, consent, mail, mail_on, door}`.

- `outcome`: `created`, `linked`, `duplicate`, `needs_fix` or `failed`.
- `record_kind`: `lead`, `contact`, `deal` or null.
- `record`: for a NEW lead or deal. That is `created`, `needs_fix`, and a `linked`
  deal post, which makes a new deal for a known contact. It holds the values that
  the post wrote on that record, and its `owner_email`. For a `linked` lead post and
  for `duplicate` it is null. The answer names no id, no owner and no value of the
  match.
- `place` (WF-2b): where the new record lands, `{pipeline, stage, choice, other, gone}`,
  or null for no new record. The first two are names, and the answer holds no id.
- `task_to`: the address of the task owner. For a new record, that is its owner.
  It is `match_owner` only when the task goes to the owner of a matched lead or
  contact. `form_lead` gives the task to the owner of the form when the owner of the
  match is not active, and then `task_to` names the owner of the form. Null for no
  task.
- `consent`: the purposes of the consent rows that the post wrote.
- `mail`: the value of `form_mail.enqueue`: `queued`, a skip reason, or null.
- `mail_on`: true when the thank-you mail of the form is on (`CRM_FORMS_MAIL_ORGS`
  and the stored block). The chat says "off" only when it is false.
- `door`: what the door does with a real post now. `open` takes it. `draft`,
  `paused`, `full_today` (the day count reached `daily_cap`) and `door_off`
  (`public_door.door_allowed` is false) take none. The chat says so in its first
  line.

**What stays.** Nothing. No lead, contact, company, deal, link, note, task, submission,
consent row, mail row, job or event. `rr_cursor`, `submissions_total` and `version`
of the form do not change. The daily count does not change. So a later real post
finds no twin and no match from a test.

**The log.** One line `crm.forms.tested` with the form id, the outcome and the door
state. No answer. With the mail on, the write also logs `crm.form_mail.enqueued`
with the form id and the result, as a real post does. That line holds no address.

**The chat.** The tool `crm_test_form` (class A) reaches the route. Its manifest row
names it. A held chat keeps it, because it writes nothing.

**Known limits.** The test reads the saved form, so the editor saves first. A live
form save goes live at once (FX-13). The test holds the form lock for one write, so
a real post to that form waits that long.

**Built as (2026-12-08).** These points are additions of the build. The audit did
not record them.

- **One test at a time for each org.** Before the savepoint, the route takes
  `pg_try_advisory_xact_lock` on `crm-form-test:<org>`. A second test of the org
  while one runs gets 429 `test_busy` at once. A member who presses Test again and
  again holds the form lock for one write at a time. So a real post waits for one
  test at most. The lock needs no Redis and no new table.
- **The body shape.** Three bodies are 422 before the session opens. They are
  a body that is not an object, a key other than `fields`, `tag` and
  `marketing`, and a `marketing` other than `true`. A NUL or a lone surrogate in an answer is 400 `invalid` with
  `fields: {}`, as at the door.
- **The answer.** `record` is `{values, owner_email}`. `values` holds only the
  keys that a form can fill, and the lead name or deal name, never an id. The
  route reads the task of the post by `created_at = now()`, so a task of an
  earlier post never counts.
- **A fault.** A raise in the run rolls the savepoint back and answers 503
  `unavailable`. A refusal in the run also rolls it back. When the rollback itself
  raises (a dead connection), the answer is 503 `unavailable`, never 500. The raise
  leaves the session, so the session commits nothing.
- **No audit row.** The test keeps no row, so it writes no Change history row
  and no audit row. The log line is its record.
- **The advisory locks.** The rollback of the savepoint frees the form row lock,
  the email, phone and company locks of the write and the lock of the mail caps at
  once. Postgres frees each lock that a savepoint took when it rolls back. Only the
  mode `FOR SHARE` and the test lock of the org stay, to the end of the request.
- **The chat words.** `apps/agents/agent-crm/agents.py` holds the words of each
  code of the route. A 400 `invalid` names the field keys. The mail skips
  `suppressed`, `cap_address_form` and `cap_address_org` get one sentence, so the
  chat tells nothing about the address. The `needs_fix` words name each cause: a
  broken mapping, a pipeline or stage that is gone, or a failed full write that
  keeps every answer in the description. `chatPlacement.ts` draws the answer as evidence, because the
  tool is a read.

**Fence.** `tests/unit/test_crm_form_test.py`, `tests/unit/test_crm_form_test_r8.py`
(R8, two orgs), `tests/unit/test_crm_public_form.py` (the door reads no test key)
and `tests/unit/test_crm_form_write_tools.py` (the manifest row).

**Verify with.**

```
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
timeout 900 uv run pytest -q tests/unit/test_crm_form_test.py tests/unit/test_crm_form_test_r8.py \
  tests/unit/test_crm_public_form.py tests/unit/test_crm_public_form_r8.py \
  tests/unit/test_crm_public_form_deal.py tests/unit/test_crm_public_form_idem_r8.py \
  tests/unit/test_crm_public_form_retry_r8.py tests/unit/test_crm_consent.py tests/unit/test_crm_consent_r8.py \
  tests/unit/test_crm_forms.py tests/unit/test_crm_forms_r8.py \
  tests/unit/test_crm_form_write_tools.py tests/unit/test_crm_ui_actions.py
```

The R8 files must report PASSED, not SKIPPED.

**Rung (R10).** UX-4 is rung 3 of CRM-M10 (the form builder). Demo: on the local
stack, an admin presses Test in the editor of a draft lead form. The card says "A
new lead, owner Asha, a task for Asha, thank-you mail: off". The Leads list shows
no new row. The demo needs the button of CRM-M10-UX-3.

##### Decisions (metorite-78, 2026-12-02, task 4963)

| # | Question | Decision |
|---|---|---|
| 1 | A closed or past-date form | The page shows "This form is closed". The submit route stays a flat 404 |
| 2 | A spam rule fires | A honeypot hit gets a silent 200. A fast fill and a rate limit get an honest message with the org contact address |
| 3 | Delete a live form | Blocked with 409 `form_live`. The owner closes the form first. The client confirm follows this |
| 4 | Pause and Close | Two states. Pause is temporary ("This form is not taking answers right now"). Close is final and can have a date. S2 adds the `paused` status |
| 5 | Files and plan limits in v1 | No file upload. The 16 KiB cap stays. A lead is never dropped for a credit or plan limit |

##### Settled points: older text and the winner

| # | Point | What wins | Who changes |
|---|---|---|---|
| 1 | Query keys | The spec names `page_url` and `referrer` | `public/embed/form.js` |
| 2 | Allowed sites | The spec's `allowed_origins` (https with the scheme). The UI takes a host and stores `https://<host>` | The client |
| 3 | Script path | The spec's `/f/embed.js` | The client |
| 4 | Preview | The server preview route from the one renderer. The client preview calls it | The client, so "matches the embed" becomes testable |
| 5 | Domain | The forms host comes from the brand. A customer reads Aroh | S5 and this spec |
| 6 | Failed write | FX-57: store the submission first, then write, and retry | The server |
| 7 | Delete, pause, spam, closed | Decisions 1 to 4 above | Client and server |

Slices CRM-M10-UX-1 to 8 are accepted. UX-1 goes with the gateway work of task 4933. UX-2 and UX-3 go to the builder UI lane after the walkthrough. UX-4, UX-5, UX-7 and UX-8 are HIGH and keep the full review loop.

#### Web forms, the plan of 2026-12-10 (owner, in chat)

**Intent page:** `project-docs/research/web_forms_2026-12/index.html`. Read it first. It holds the user stories and a drawing of each screen. This section holds only the rules and the slices.

**What is new.** The owner asked for four things. A form can feed any pipeline. A form can feed any module. A person can design a form. A person can make a landing page.

**The rules.**

1. **Every module is a destination.** A module that a member may create records in shows up in the picker by itself. The registry of `gateway/form_targets.py` gets one resolver for the bound org. It serves a CRM module (CRX-1, task 2734) and a Studio target (S12, task 5010).
2. **A form names its pipeline, and one form may split.** One dropdown question can choose the pipeline, the stage and the owner. The server picks the rule. "Anything else" is required.
3. **A live form may move.** New answers go to the new place, and old answers stay. The token stays, so no website needs new code. This replaces FX-15.
4. **Each answer links to one person.** A record in any module links to the CRM contact, when the form has an email or a phone.
5. **The editor is the real page.** The builder shows the server's own page, and not a local drawing.
6. **A landing page is a form with parts around it.** It is one object with one list of answers. It is not a second app. It holds no customer script.
7. **One brand.** The look of a form reads the brand kit of the org (CON-3, task 3043). Do not make a second one.
8. **An address is for ever.** A printed QR code cannot change. A change of brand or of host keeps each old address working.
9. **The chat can do what a click can do** (owner, 2026-12-10: "similar to how we do the AI studio"). A slice that adds a control ships its chat tool in the same pull request. A write of a draft shows no card, and the member can undo it. A draft takes no post, so no outside person sees it. Publish, a change of a live form, a new link and a delete keep their card. A held chat keeps its rule.

**The slices.** Each one ships dark behind `CRM_FORMS_ORGS` or a new flag. The intent page names the step of each rung.

| Slice | Task | Rung | Tier | Scope |
|---|---|---|---|---|
| S5 B | 4938 | 0 | HIGH | The forms address. It goes first, because no public form works without it |
| WF-1a | 5891 | 1 | HIGH | The headline, the intro line and the button words of a visitor |
| WF-1b | 5892 | 1 | STANDARD | The lead pipeline picker |
| UX-2, UX-5, UX-6, S13d | 5012, 5015, 5016, 5351 | 1 | As listed above | The list of answers, the connect steps, the look, the thank-you mail |
| WF-6a | 5905 | 1 | HIGH | Build a form by talking: the open form follows the chat, and a draft needs no card |
| WF-2a | 5894 | 2 | HIGH | A live form changes where answers go. MERGED 2026-12-10 (PR 4272) |
| WF-2b | 5895 | 2 | HIGH | "Depends on an answer". MERGED 2026-12-10 (PR 4272) |
| CRX-1a | 2734 | 2 | HIGH | The module store. MERGED (PR 4329). See "Modules, the build rows" |
| CRX-1b | 2734 | 2 | STANDARD | Modules on the screen and in the chat. BUILT 2026-12-11, in review. See "CRX-1b build notes" |
| WF-2c | 5896 | 2 | HIGH | Every module is a destination. BUILT 2026-12-11, in review. See "WF-2c build notes" |
| WF-2d | 5897 | 2 | HIGH | A new module from a form. BUILT 2026-12-11, in review. See "WF-2d build notes" |
| WF-3 | 5899 | 3 | HIGH | The start box, the editor on the page, the looks, the draft. To be cut after the Rung 1 demo |
| WF-6b | 5906 | 3 | STANDARD | A form that the chat makes draws in the chat, and opens beside it |
| WF-4 | 5900 | 4 | HIGH | Landing pages, in the slices LP-1 to LP-3 (see "WF-4 build notes"). The page draws the logo of the org and up to three pictures. A readable address needs an owner decision |
| WF-5 | 5901 | 5 | HIGH | The results of each form |

WF-5a BUILT 2026-12-11. Its range of dates (task 6103) BUILT 2026-12-11, branch `crm-form-range`, behind the same `CRM_FORM_RESULTS_ORGS`

The demo tasks are 5893 (rung 1) and 5898 (rung 2).

**The flags on production (2026-12-10).** `PUBLIC_DOOR_ORGS`, `CRM_FORMS_ORGS` and `CRM_FORMS_MAIL_ORGS` are `*` (D266). A form can be published, and its public link works, because S5 B is merged. The thank-you mail has no screen until S13d ships.

#### WF-4 build notes (task 5900, 2026-12-10)

The audit of 2026-12-10 cut landing pages into three slices. A landing page is a form with parts around it. It is one `crm_forms` row with one list of answers, and the door, the token and the submit route do not change.

**The slices.**

| Slice | Tier | Scope |
|---|---|---|
| LP-1 | HIGH | BUILT 2026-12-10, in review. The column `crm_forms.landing`, the renderer, the flag and the chat. "Make me a landing page for the launch" saves a draft, and the preview of the editor shows it. One migration |
| LP-2 | STANDARD, client only | BUILT 2026-12-11, in review. The Page card of the editor: add, edit, move and remove a part. The desktop frame grows to 1,040 px for a page. The publish confirm names the parts |
| LP-3 | HIGH | BUILT 2026-12-11, in review. Pictures: the table `crm_form_pictures` (migration 702), the upload route, the part `picture`, the boxes in the Page card, and a photo of the chat |

**The data shape.** `crm_forms.landing` is a JSONB object, or NULL. NULL is a plain form. It is not a key of `design`: that CHECK stops at 4,096 characters, and a save of old code deletes a key that it does not know. The CHECK of `landing` stops at 16,384 characters.

`{"parts": [...]}` holds 1 to 8 parts, in the order of the page. Exactly one has the kind `form`.

| `kind` | Keys, with the most characters |
|---|---|
| `form` | `title` 80. The questions and the button of the form |
| `points` | `title` 80, and `items`: 2 to 6 of `title` 60 and `text` 200 |
| `text` | `title` 80, and `text` 1,200. A blank line makes a paragraph |
| `quote` | `text` 300, `name` 80, `role` 80 |
| `questions` | `title` 80, and `items`: 1 to 8 of `question` 120 and `answer` 600 |
| `picture` | LP-3: the `id` of a picture, a required `alt` 160 and a `caption` 160. A page holds 3 at most |

A `title`, a `role` and the `text` of a point may be empty. Each other text is required.

The top of the page takes `design.headline`, `design.intro` and `design.button`. Its button goes to `#form`. A page that starts with the part `form` shows it beside the headline on a wide screen. A page that starts with a `picture` shows the picture there.

**The rules.**

1. **No part takes an address.** No part takes HTML, CSS or a script. So the five asks of WF-6a stay five. The CSP changes in one way: a page with a picture gains `img-src data:` (LP-3).
2. **Each text is escaped,** and the marks U+202A to U+202E and U+2066 to U+2069 go out of it, so no text reads in another order. `form_landing.py` is the one reader, writer and renderer of `landing`. `landing_of` never raises, because a public page calls it.
3. **The foot is fixed.** The server writes the name of the organization, and "Never type a password or a card number here."
4. **The plain page stays.** With the flag off, with `embed=1`, or with a closed or paused form, the page and its CSP are the bytes of before.
5. **The version of the read.** A change of a stored page from the chat needs the `version` of the read, as `fields` does.
6. **With the flag off, a form reads as a plain form.** No answer of a route holds the key `landing`, and no check reads the page. So the preview, the editor, the chat and its publish card show a plain form. A save that does not name the key keeps the stored page, because the member cannot see it. Null removes it, and a new page is 409 `landing_off`.
7. **No made-up facts.** The tool tells the model to write from what the member said. A `quote` part holds only words that the member gave.

**The flag.** `CRM_FORM_LANDING_ORGS`, empty, in `OWNER_ONLY_FLAGS`. `GET /crm/mode` gives `form_landing`. OWNER-GATE: the owner flips it after a preview, and for named organizations only.

**What a flip back does.** It shows the stored page of each live form at once, with no new approval. That holds also for a form that went live, or changed, while the flag was off. The label check did not run then. So the owner reads this list before a flip back. A form that must not show its page is paused first, or its page is cleared with null.

```sql
SELECT o.display_name, f.name, f.status, f.landing FROM crm_forms f
  JOIN organization o ON o.id = f.organization_id
 WHERE f.landing IS NOT NULL AND f.deleted_at IS NULL AND f.status IN ('live', 'paused');
```

**LP-1 is done when:**

1. A NULL `landing`, or the flag off, gives the HTML and the CSP of before, byte for byte.
2. A hostile text in each part is escaped, and `#form` is the only new link.
3. R8: a PATCH with no `landing` keeps it, and org B never reads it.
4. "Make me a landing page for the launch" loads the pack `crm-forms`, and the draft saves with no card.
5. The publish card names each part.
6. A publish of a landing page is 422 `asks_for_secret` when a label asks for a password, an OTP, a CVV, a bank PIN or a card number. "PIN code", "PAN card number" and "Loyalty card number" pass.

**LP-2 is done when:** `serverParity.test.ts` holds the limits equal, the flag off hides the card, and a browser walk passes at 360 px.

**LP-3.** The table has the tenant `organization_id`, FORCE RLS, a unique SHA-256 and at most 100 rows for each organization. `POST /crm/forms/pictures` takes base64 JSON of at most 5 MiB. The confined child draws each picture again, so EXIF and GPS data leave. A page holds at most 3 pictures, and it stays under 750 KB. The picture goes into the page as a `data:` value, as the logo does. Two ways are refused: a new public path needs an owner decision, and the signature-image route goes around the gate. **LP-3 is done when:** R8 proves that an id of org B is 422, a missing picture never breaks the page, and the CSP gains `img-src data:` only with a picture.

**LP-1 as built.**

- **The page.** `form_landing.py` draws it, and `form_page.py` draws the form in it. The page has a bar with the logo or the name, the headline, the parts and the foot. Each look of the form has its own page. An ink reaches 4.5:1 on its ground, for each colour that a member can pick.
- **The button at the top** says the button words of the form, or "Go to the form". In a preview it is no link, because a link there opens the app in the frame.
- **After a post** the form hides. The CSS then hides each other part, so the thank-you is on the screen.
- **A stored value** is checked again on each read. A part that is not valid is left out, and a page with no form gets one. So a public page never fails for its parts.
- **The label check** reads the labels and the hints of the questions. It runs for a publish, a resume and a PATCH of a live form that is a landing page. A plain form is not checked, as before. The number of an identity card, a loyalty card or a job card is no secret. "UPI PIN", "MPIN", "O.T.P." and "Passw0rd" are. The refusal says to change the words, to remove the question, or to make the form a plain form.
- **The chat.** The key `landing` of `crm_create_form` and `crm_update_form`. A list is the parts, and `{}` or null is a plain form. An answer says that the member must read each fact, price and quote on the page.
- **The undo** goes part by part. A change of one text shows that text before and after. A change whose line is over 4,000 characters asks on a card, as each other change does.
- **The publish card** has one line for each part, "Page part 1" and so on. It never cuts a word of a page: each part, and the look with the headline. A page that does not fit has no card, and the chat sends the member to the editor.
- **The confirm of the Forms tab** says "This is a landing page with N parts. Read it in the preview first." A publish of a landing page asks each time.
- **On a phone,** a number in a text is no link. The tag `format-detection` stops it.
- **The editor** only carries the key. It draws the page through `POST /crm/forms/preview`.
- **The fences.** `test_crm_form_landing.py` (safety) and `test_crm_form_landing_r8.py` (R8), section 15 of `test_crm_form_write_tools.py`, and the landing cases of `test_crm_forms_pack.py`, `followServer.test.ts` and `livePreview.test.ts`. The golden `tests/unit/golden/crm_form_plain_pages.json` holds the page of each other form.
- **No real model** ran the chat. The tests use the fake paths.

**LP-3 as built (2026-12-11).** `form_pictures.py` is the one reader and writer of `crm_form_pictures`.

- **In the editor.** A member adds the part "A picture", and chooses a file or drops one. The preview shows it at once. The words for a person who cannot see it are required before a save. "Put it beside the headline" moves the picture to the top. A remove has Undo, as each other part does.
- **In the chat.** "Add this photo to the landing page", with a file attached to the chat. The model names the file, and `attachment_tools.read_attachment_bytes` reads it with the rights of the member. The file goes to the server only after the gate of the write. So a no on the card of a live form sends nothing. A draft shows no card.
- **The card of a public picture.** A publish, and a change of a form that is not a draft, name each new picture. The card says the file name, what the page says of it, and whether the company holds it already. A card cannot show a picture, so it also says how to look first. A draft stays instant. Its answer names each file that went on the draft.
- **The file name.** The picture keeps the name of the file that the member uploaded, in a nullable column. It is outside data: one line, 120 characters at most, with no path and no unseen character. Members read it in the cards, the chat and the Page card. The public page never holds it. `GET /crm/forms/pictures?ids=` reads it.
- **The upload.** `POST /crm/forms/pictures` takes `{"data": base64, "name": file name}`. Only a PNG or a JPEG passes, and the bytes decide that. The confined child reads the size from the header first, and refuses more than 40 million pixels. It writes a new picture of at most 1,280 pixels and 180 KB, with no EXIF and no GPS. No database session is open while it runs. Pictures take all child processes but one, so a signature or a profile photo always finds one. The companies take turns, so the uploads of one never stop another.
- **The refusals.** `picture_too_large` (413), `picture_invalid` (422), `picture_busy` (503), `pictures_full` (409) and `unknown_picture` (422). Each one has words in the chat and in the editor.
- **What cleans up a picture that no form uses.** A remove of a part never deletes the row, because Undo brings the part back. An upload into a full shelf of 100 deletes each picture that no form names and that nobody uploaded for 12 hours. A purge of the organization deletes the rest. The CRM start over keeps the table, as it keeps the forms. There is no timer.
- **A full shelf** says so: each of the 100 pictures is on a form, or is younger than 12 hours. Nothing is deleted.
- **A late picture.** A member can save, or open another tab, while a picture goes up. The picture then lands in the part where it belongs. With no such part any more, the editor says that the picture was not added.
- **A view** reads the hash of each picture under RLS, in a savepoint. The bytes of a hash come from a cache of the process, of at most 24 MiB. The key holds the organization. So a deleted row draws nothing at the next view, and no organization reads the bytes of another.
- **The size of a page.** It stays under 750 KB. The logo leaves first, and the name of the organization stands for it. Then the last picture leaves.
- **A missing picture** never breaks a page. The save checks only a picture that is new on the page. So a row that is gone never stops another change of the form.
- **A part of a later release.** A read now gives a member each stored part, also one of a kind that the release does not know. A save keeps that part when the client sends it back unchanged. So an old browser never deletes a part that it cannot show. LP-1 dropped such a part.
- **The fences.** `test_crm_form_pictures.py` (safety), `test_crm_form_pictures_r8.py` (R8), section 16 of `test_crm_form_write_tools.py`, `landing.test.ts`, `landingCard.test.tsx` and `serverParity.test.ts`.

**The cost of a view (measured 2026-12-11, three pictures of 180 KB, a local Postgres).** The read takes 1.0 ms with the cache and 5.6 ms without it. The draw takes 1.4 ms. A whole view on a new connection takes 48 ms with the cache, 51 ms without it, and 37 ms with no picture. The page is 753,352 bytes, and 15,600 bytes with no picture. The edge compresses it. The door lets one address see one form 60 times in a minute.

**Not in version one.** No `og:image`, no search index, and no dark mode of the visitor. The look `night` is the dark look.

**Verify.**

```bash
uv run pytest tests/unit/test_crm_form_landing.py tests/unit/test_crm_form_landing_r8.py \
  tests/unit/test_crm_form_pictures.py tests/unit/test_crm_form_pictures_r8.py \
  tests/unit/test_crm_form_design.py tests/unit/test_crm_forms.py tests/unit/test_crm_forms_r8.py \
  tests/unit/test_crm_form_write_tools.py tests/unit/test_crm_forms_pack.py
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/app/crm
```

**For the owner, before the flip.** A CRM admin publishes, each text is escaped, and no password input exists. Nothing stops a label that says "Password" on a plain form, or a copied logo. A picture can show any words, and no check reads them. All organizations share one public host, so one bad page can block each QR code. Staff can now take one form down (see "The takedown"). Nothing finds a bad page by itself, and no visitor can report one yet. So flip the flag for named organizations first.

**The takedown (built 2026-12-11, in review).** Our staff take ONE public form off the host, and the other forms stay up.

1. An operator opens the page "Public forms" of the operator console. They paste the public link, and they see the company and the form.
2. They write why, and they close the form. It needs an admin, as the suspend of a company does, because nothing opens the form again.
3. The link, the frame and a post answer the flat "This page is not available" of the host at once. The page "This form is closed" is not enough, because it shows the headline that the company wrote.
4. Nothing opens the form again. The company can make a new form.
5. The CRM admins of the company read "Metorite closed a web form", with the reason, in their bell for 30 days. They read it also when the company is off `CRM_FORMS_ORGS`. The Change history of the form keeps it.
6. The Activity page of the operator console holds who, when and why. The console writes who asks for it BEFORE the act, and then what came of it. A repeat that changes nothing writes no row.
7. The company reads the name of the product, and never the name of the person. Our own records hold the person.
8. A thank-you mail of the form that waits in the queue does not go.
9. When the answer of the gateway is lost, the page reads the form again. It says "We could not confirm it" when nobody can read it, and never "not done".

The gateway half is in `routes/operator.py`: `POST /internal/operator/forms/find`, and the read and the `close` of `/internal/operator/organizations/{slug}/forms/{form_id}`. The one writer of `crm_forms` closes the form and the door (`forms.take_down`). The Console half is `POST /orgs/forms/takedown`. A repeat changes nothing, so a retry is safe. It reads no flag, so it also works on a company that is off `CRM_FORMS_ORGS`. Fences: `test_operator_form_takedown_r8.py` (R8), `test_crm_thank_you_send_r8.py` (R8), `test_operator_door.py`, `test_operator_roles.py`, `test_shell_needs.py`, `forms/close/route.test.ts` and `formClose.test.ts`.

**Not built.** A link "Report this page" for a visitor, and a scan that finds a bad page. A company that does it again needs a suspension, or its name off `CRM_FORMS_ORGS`.

#### WF-3, WF-5 and WF-6b: the slices (cut 2026-12-11)

The slices below finish the screens of the intent page `project-docs/research/web_forms_2026-12/index.html`, "The screens, as a story". Each slice has a task. WF-3a is built (see "WF-3a build notes").

**Built already. Do not plan it again.**

- Five looks, corners, colour, logo and two columns (WF-1a).
- The server preview of unsaved edits, `POST /crm/forms/preview`.
- The chat draft, the editor that follows it, and `crm.open_form` (WF-6a).
- The tabs Edit, Share and Results, the test and "Connected".
- Landing parts and pictures (WF-4).
- The history rows in the area `form` (UX-7a).
- The total and the count for each source tag (UX-2).

**Three facts that bind the cut.**

1. `CRM_FORMS_ORGS` is `*` on production. A slice behind that flag alone is live when it ships. So each screen slice has a new flag, default off.
2. Publish needs `privacy_contact`, and a new form has none. This breaks the two minutes. WF-3a fills it with the address of the member. The publish confirm already names it.
3. `FormEditor.tsx` (about 1,000 lines) is the point where slices collide. WF-3a, 3b, 3c, 3d and 3e go one after the other there.

**Short paths.** `G` is `apps/services/gateway/gateway/routes/crm`. `W` is `workbench/control_plane/src/app/crm`. `A` is `apps/agents/agent-crm/agents.py`.

| Order | Slice | Task | Tier | Migration | Flag | Depends on |
|---|---|---|---|---|---|---|
| 1 | WF-3a Start box and four steps | 6089 | STANDARD | No | New `CRM_FORM_STUDIO_ORGS` | PR 4365 merged |
| 2 | WF-3b Click the page | 6090 | HIGH (frame rights) | No | The same | 3a |
| 3 | WF-5a Answers to deals | 6091 | STANDARD, R8 | No | New `CRM_FORM_RESULTS_ORGS` | None |
| 4 | WF-3c A live form keeps a draft. SERVER, CHAT AND SCREEN BUILT 2026-12-11, in review, migration 715 | 6092 | HIGH | Yes | New `CRM_FORM_DRAFT_ORGS` | 3a |
| 5 | WF-6b The form in the chat (built, in review) | 5906 | STANDARD | No | `CRM_FORM_STUDIO_ORGS` | None |
| 6 | WF-3d Choose many, rating, "show only if". BUILT 2026-12-11, in review | 6093 | HIGH (public page) | No | New `CRM_FORM_KIT_ORGS` | 3b |
| 7 | WF-3e The sixth look and the layouts. BUILT 2026-12-11, both parts, in review | 6094 | HIGH (public page) | No | `CRM_FORM_KIT_ORGS` | 3d |
| 8 | WF-5b Saw and started | 6095 | HIGH (public door) | Yes | New `CRM_FORM_STATS_ORGS` | 5a. OWNER |
| 9 | WF-3f The file question | 6095 | HIGH (public upload) | Yes | New `CRM_FORM_FILES_ORGS` | 3d. OWNER |

Each new flag needs these places: `flag_registry.py`, `flags.py`, `docs/flag_reload.md` and `tests/fences.json`. It also needs one key of `GET /crm/mode`, which `W/lib/forms/formsFlag.ts` reads. Take each migration number when you build the slice (R1).

##### WF-3a. Start box and four steps (task 6089)

- **Value.** A person types one sentence, or picks a template, and gets a draft to publish.
- **Files.** New: `W/lib/forms/templates.ts` and `W/components/forms/StartBox.tsx`. Changed: `FormsSection.tsx`, `FormsList.tsx` (empty state, "New form" and the row action "Duplicate"), `FormEditor.tsx`, `W/lib/urlState.ts`, `lib/forms/listModel.ts` and `lib/forms/editorState.ts`. Server: the flag and its `GET /crm/mode` key only.
- **The sentence.** It takes the existing chat path, with no new model call: `openAssistant({ text, fresh: true })` of `src/lib/shell/assistant.ts`, as "Build it" of Studio does. The Forms surface `crm-forms` loads the pack. Mira calls `crm_create_form`, and `crm.open_form` opens the draft. The ask is "Make a web form: " and the words. It has no `typed` mark, because the member did not type all of them.
- **A template or a copy.** No model runs. The code calls `getFormsApi().create()`. A template is pure data on `commonField` and the targets route. The six are contact, quote, event, brochure, service and dealer. A copy takes `toInput(modelOf(form))`, adds "(copy)" and drops `confirmation_mail`. The chat can copy today with `crm_get_form` and `crm_create_form`.
- **The steps.** The URL keys `edit`, `embed` and `results` stay, and `answers` is new. Answers takes "Where do submissions go", the owner, "After the visitor sends it", the mail and the limits. Publish takes the sites, the tags, Share and a closes-on date (`closes_at`). With the flag off, the three tabs stay.
- **One Publish button.** It saves, then shows the present confirm. `PRIVACY_CODE` and each `IssueLines` section must open the step that holds the field.
- **Fences.** New: `templates.test.ts` and `startBox.test.tsx`. Cases in `forms.test.tsx`, `editorState.test.ts`, `place.test.tsx`, `routing.test.tsx` and the `urlState` tests. `test_crm_forms.py` holds the mode key.
- **Done when.** Each template saves and publishes with two changes. A stub test sees one `openAssistant` call with the sentence. A refused publish lands on the right step. With the flag off, the editor draws as before. Captures: light, compact, 320 px and the docked chat at 400 px. A timed walk takes under two minutes.
- **Not in parallel with** any change of `FormEditor.tsx` or `FormsSection.tsx`.

##### WF-3b. Click the page (task 6090)

- **Value.** A person clicks a question on the real page, and only its settings show.
- **Seam.** The frame is `srcDoc` with `sandbox=""`, so no click comes out today. Use `sandbox="allow-same-origin"` with no `allow-scripts`. The page still runs no script, and its CSP tag stays. The editor then listens on `contentDocument`. No server byte changes.
- **The map.** The page already has `f_<key>`, `e_<key>`, `#form`, `h1`, `.intro` and `.logo`. A click on a landing part opens the Page card. The preview drops unfinished parts, so a part number would be wrong.
- **Files.** `FormPreview.tsx` (`PageFrame`), new `W/lib/forms/pagePick.ts` and `W/components/forms/PartSettings.tsx`, `FormEditor.tsx`, `FieldRow.tsx`, `LookCard.tsx` and `LandingCard.tsx`.
- **Watch.** A disabled send button may give no click, so read the point of the pointer. Stop each link. Keep the scroll and the pick when the frame loads again. Keep a list of the questions, because a keyboard user cannot pick in the frame.
- **Fences.** New `pagePick.test.ts`. `forms.test.tsx:210` asserts `sandbox=""` now. It must assert `allow-same-origin` alone, and fail on `allow-scripts`. The golden `crm_form_plain_pages.json` must not change.
- **Done when.** A click on each kind of part opens its settings, and Escape shows the list. A hostile label runs nothing in a real browser. Captures as for 3a.
- **Not in parallel with** 3a or 3d.

##### WF-5a. Answers to deals (task 6091)

- **Value.** Each form and each source shows how many answers became deals.
- **Files.** `G/forms.py`: the submissions route with `detail=1`, beside `_SUBMISSION_COUNTS_SQL`, adds `deals` and `won` for each tag and a date range. `W/components/forms/ResultsTab.tsx`, `W/lib/forms/resultsModel.ts` and `types.ts`. `A`: `crm_form_submissions` says the counts in one line, and no answer text.
- **The count.** It counts distinct deals: `record_kind = 'deal'`, or the `converted_deal_id` of the lead. A module record and a linked contact are no deal.
- **Fences.** `test_crm_forms_r8.py` (two orgs, a converted lead, a deleted deal, two answers with one deal), `test_crm_form_tools.py` and `results.test.tsx`.
- **Done when.** Sent, deals and won show for each source, and the chat gives the same numbers. No path is new, so the route ledger does not change.
- **The range (task 6103).** The submissions route takes `since`: a date, or a time with its offset. The list, the total, each source and the deals then take the answers from that instant on. The Results tab offers 7, 30 and 90 days and all time, and `?fdays=` keeps the choice in the link. `crm_form_submissions` takes "7 days" in its `since`. A range of 7 days is today and the 6 days before it. A day is a day in UTC, as for the daily cap and the bell. One cohort: a deal counts by its answer, whenever it was won.
- **Parallel with** 3a. Not with PR 4259, which deletes a submission. `crm-funnel-screen` also edits `A`.

##### WF-3c. A live form keeps a draft (task 6092)

- **Value.** A person edits a live form in safety, presses Update, and can go back.
- **Data.** `crm_forms.pending` is JSONB NULL. A new table `crm_form_versions` holds organization, form, number, values, actor and time. It has FORCE RLS and keeps the newest 50 for each form. No backfill: the first Update also stores the version before it.
- **Routes.** `PUT` and `DELETE /crm/forms/{id}/pending`, `POST .../update`, `GET .../versions` and `POST .../versions/{n}/restore`. Update calls the one write, `forms.save_change`, with the stored keys and the version. So `check_publish` and `_check_move` still run. Restore fills `pending` only, and it never changes the live page.
- **Safe by shape.** The door reads live columns only. `_FORM_COLUMNS` of `public_form.py` does not change. `PATCH` stays as it is.
- **Files.** New `G/form_versions.py`. `G/forms.py`, `G/__init__.py`, `change_log.py` and the manifest `acb_common/app_manifests/crm.py`. `FormEditor.tsx`, new `HistoryPanel.tsx`, `formsApi.ts`, `followServer.ts` and `publishWords.ts`. `A`: one tool to update and one to go back, each with its card.
- **Watch.** `form_new_module.py` also calls `save_change`, so it refuses with 409 while `pending` holds a value. A version holds no token. A restore of a page with a deleted picture says so. A bump of `version` by a pending save must keep the 409 of a second editor. Update the text of FX-13.
- **Fences.** New `test_crm_form_versions_r8.py`. Also `test_crm_change_history_scan.py`, `test_tenant_coverage.py`, `test_org_purge_tenant.py`, `test_crm_forms_audit_r8.py` and `followServer.test.ts`. A door test: a pending save leaves the public bytes equal.
- **Done when.** The public page does not move before Update. "Go back" then Update brings the old page back. A second org reads no version.
- **OWNER (one answer, not a block).** May the chat save to `pending` with no card, as it does for a draft? Default: yes for the free keys. The five asks of WF-6a stay. Update always shows its card.

##### WF-6b. The form in the chat (task 5906)

- **Value.** A form that Mira makes shows in the chat as a picture of itself, with Open.
- **Files.** A generative UI template `formPreview` whose data is the form id only: `src/components/genUITemplates.tsx` and `GENUI_TEMPLATE_SHAPES` in `acb_skills/write_artifact.py`, with the docstring. `A`: `_show_form_in_page` also emits it after a create, and never fails the write. The template reads `GET /crm/forms/{id}/preview` and draws it with a shared `PageFrame`. The BFF must pass HTML for this GET. Open goes to `?tab=forms&form=<id>`.
- **Fences.** `test_genui_catalog_lockstep.py`, `test_crm_form_write_tools.py` and `serverParity.test.ts`. The card never holds a token or a visitor answer.
- **Done when.** One card shows for a new form, with no second one when the Forms tab is open. A deleted form shows "This form is not here.". The frame has no right.
- **Parallel with** 3a and 5a, after the lead names one owner for `A`.

##### WF-3d. Choose many, rating, "show only if" (task 6093)

- **Value.** A form asks better questions, and hides the ones that do not apply.
- **Files.** `gateway/form_targets.py` (`FORM_TYPES`), `G/forms.py` (`FormFieldIn`, `check_mappings`, `HISTORY_FIELD_KEYS`), `G/form_page.py` (`_input`, `_field`, `_SCRIPT`), `G/public_form.py` (`check_values`, `summary`, the view config), `G/form_test.py`, and `G/form_new_module.py` with `form_module_plan.py`. `W`: `FieldRow.tsx`, `editorState.ts`, `previewModel.ts` and `ResultsTab.tsx`. `A`: the field schema.
- **Rules.** `show_if` is `{key, is}` on one earlier dropdown or choose-many question. The server decides. The server drops a hidden answer. It is never required and never stored. The switch question of `routing` may not be hidden. Choose many saves as the text of its choices. A rating saves as a number from 1 to 5.
- **Watch.** An old gateway refuses a stored new type. So the flag flips only after the release is final, as in WF-2d point 10.
- **Fences.** `test_crm_public_form.py`, `test_crm_public_form_r8.py`, `test_crm_form_test.py`, `test_crm_form_routing.py`, `test_form_module_plan.py` and `editorState.test.ts`. The golden plain pages stay equal for a form with no new key.
- **Built 2026-12-11.** See "WF-3d build notes".
- **Done when.** A hidden required question does not block a post. A post that forces a hidden key stores nothing for it. Keyboard and 320 px pass. With no script, each question shows.
- **Not in parallel with** 3e, 5b, or `crm-events`, which edits `public_form.py`.

##### WF-3e. The sixth look and the layouts (task 6094)

- **Value.** A form fits the place where it goes.
- **Cut.** Two PRs. First: the look `picture`, one line, one question at a time. Then: popup and side tab.
- **Files.** `G/form_design.py` (`LOOKS`, a new key `layout`) and `G/form_page.py`. Then `public/embed/form.js` and `G/form_embed.py`. `W`: `LookCard.tsx`, `lib/forms/design.ts` and `EmbedTab.tsx`. `A`: the `design` schema.
- **Watch.** The embed script stays under 3,072 bytes. An old pasted line keeps its result. The picture is a `form_pictures` id, and it goes into the page as `data:`.
- **Fences.** `test_crm_form_design.py`, `test_crm_form_pictures.py`, `test_crm_form_embed.py`, `embedScript.test.ts` and `design.test.ts`.
- **Done when.** Each layout passes at 320 px, by keyboard and in an iframe. Focus goes into the popup and back out.
- **Both parts built 2026-12-11.** See "WF-3e build notes".

##### WF-5b. Saw and started (task 6095). OWNER first

- **Value.** A person sees where visitors stop.
- **Data.** `crm_form_daily` holds organization, form, day, tag, event and count. It has FORCE RLS. It holds no address, no page and no visitor.
- **Saw.** `FormSurface.view` adds one, in its own savepoint, beside `form_seen.record`. A failure never hurts the page.
- **Started.** Caddy passes three requests only. One way needs no new path: a post to `/f/<token>/submit` with `{"event": "started"}`. But it takes one of the 10 posts a minute of an address, so a stall tablet would lose half. It needs its own limiter action in `gateway/public_door.py`.
- **Files.** `G/public_form.py`, `G/form_page.py`, `gateway/public_door.py`, new `G/form_stats.py`, `G/forms.py`, `ResultsTab.tsx` and `A`.
- **Fences.** New `test_crm_form_stats_r8.py`. Also `test_crm_public_form_r8.py`, `test_tenant_coverage.py` and `test_org_purge_tenant.py`. A start makes no submission, event, lead or daily-cap count.
- **Done when.** Saw, started, sent and deals show for each source. A closed form and a preview add nothing.
- **OWNER.** (1) `crm_complete.md` says "No visitor tracking before a form". Is a count with no person allowed? (2) May the page send "started"? If not, ship Saw only.

##### WF-3f. The file question (task 6095). OWNER first

- **Value.** A visitor sends a photo or a drawing with the answer.
- **OWNER.** An open upload for the internet needs answers first. Which types, which size, how long, and who reads it? The door stops at 16 KiB, so it needs a new limit and perhaps a new Caddy path. Reuse the confined child of `form_pictures.py`. Do not build before the answers.

##### Order of work

- **Wave 1, in parallel:** WF-3a and WF-5a. WF-6b joins when the funnel screen frees `A`.
- **Wave 2:** WF-3b, then WF-3c. **Wave 3:** WF-3d, then WF-3e. The owner's slices go last.
- **WF-3 is done when** a person types one sentence, changes two things and publishes in under two minutes. No test calls a real model: a stub answers `crm_create_form`. The one real timed run needs a yes of the owner, because it costs money.
- **OWNER also:** flip each flag after a preview.

#### WF-6b build notes (task 5906, 2026-12-11)

**Status: BUILT 2026-12-11, in review, no migration, dark behind `CRM_FORM_STUDIO_ORGS`.**

- **The card.** `formPreview` is a template of `genUITemplates.tsx`, and its file is `src/components/FormPreviewCard.tsx`. Its data is `{ form_id }`, so it never holds a token or an answer of a visitor. `GENUI_TEMPLATE_SHAPES` and `GENUI_TEMPLATES` in `write_artifact.py` name it, and the docstring lists one more name.
- **The emit.** `_show_form_card` in `agent-crm/agents.py` runs after `_show_form_in_page` in `crm_create_form`. It reads `form_studio` of `GET /crm/mode`. With the flag off it draws nothing. It never fails the write.
- **One card.** `FormsSection` tells `setShownForm` (`lib/forms/formCard.ts`) which form it shows. The card of that form draws nothing while the tab shows it.
- **The frame.** It is `PageFrame`, with `sandbox=""` and no script. A phone frame that is wider than its room takes a left offset. It then centres in a 400 px dock. The picture is `inert`, and the card reads when it comes into view. A failed read keeps Open and offers Try again.
- **Fences.** `formCard.test.ts`, `crm-form-chat.spec.ts` (browser, with a stub), and the tests at the end of `test_crm_form_write_tools.py`. `test_genui_catalog_lockstep.py` and the golden `specialists_retired_off.json` took the new name.

#### WF-3a build notes (task 6089, 2026-12-11)

**Status: BUILT 2026-12-11, in review, no migration, dark behind `CRM_FORM_STUDIO_ORGS`.** With the flag on, the Forms tab shows a start box and the editor has four steps. With the flag off, the tab draws as before.

- **The flag.** `CRM_FORM_STUDIO_ORGS`, empty, in `OWNER_ONLY_FLAGS`. `GET /crm/mode` gives `form_studio`. It acts only where `CRM_FORMS_ORGS` names the org too. It changes the screen only, so it gives no new route and no new right. OWNER-GATE: the owner flips it after a preview.
- **The start box.** It sits over the list, or in place of the empty state. The member types one sentence and presses "Make it", or picks a template. "Blank" opens an empty form.
- **The sentence** goes to the chat with `openAssistant({ text: "Make a web form: …", fresh: true })`. It makes one call and no model call of its own. The `crm-forms` pack and `crm.open_form` do the rest.
- **A template** saves a draft with `getFormsApi().create()`. The six are Contact us, Request a quote, Event sign-up, Brochure download, Service request and Dealer application. Each one is pure data in `lib/forms/templates.ts`.
- **A copy** is the row action "Duplicate". It adds "(copy)" and drops the thank-you mail. It saves a draft.
- **The privacy contact.** A new form, a template and a copy take the address of the member when they have no contact. The Publish button fills it for a draft that has none, and the publish confirm names it.
- **The steps.** Design (`edit`), Answers (`answers`), Share (`embed`) and Results (`results`). Only the button says Publish. After "Go live" the editor opens Share, with the link and the code first. Design shows the questions before the look. `STEP_OF` in `editorState.ts` says the step of each section. A refused save opens the step of its first problem. A publish that the server refuses for the privacy contact opens Answers.
- **One Publish button.** It saves what changed and then shows the publish confirm. For a new form, the section shows the confirm, because the first save opens another editor.
- **A closing day.** Publish has "Close on a day". It writes `closes_at` as the end of that day in UTC.
- **A new form** has no Share and no Results step until the first save.
- **The fences.** `templates.test.ts`, `startBox.test.tsx`, and the new cases in `forms.test.tsx`, `forms.test.ts`, `editorState.test.ts`, `place.test.tsx` and `routing.test.tsx`. `test_crm_forms.py` holds the mode key. A one-off check showed the editor and the list as the same bytes with the flag off.
- **Not built here.** The timed walk of under two minutes with a real model needs a yes of the owner.

#### WF-3b build notes (task 6090, 2026-12-11)

**Status: BUILT 2026-12-11, in review, no migration, dark behind `CRM_FORM_STUDIO_ORGS`.** A person clicks a part of the page on Design, and only the settings of that part show. Escape shows the list of the questions again.

- **The right of the frame.** `PageFrame` takes `sandbox=""`, and the editor alone gives it the prop `pick`. Then the value is `allow-same-origin` (`PICK_SANDBOX`). Nobody may add `allow-scripts`: with both, the page could act as the member.
- **What the app does with it.** The frame is `inert`, so no pointer and no key reaches the page and no link can be followed. A layer of the app over it takes the pointer. `elementFromPoint` on the document of the frame finds the part. The app puts no listener on that document, because WebKit runs none in a frame with no script (bug 218086). The layer scrolls, and the page follows it. The app reads ids and class names. It writes the scroll place and the open state of a question, and nothing else.
- **The map.** `lib/forms/pagePick.ts` holds it. A question opens its settings. The headline, the line under it and the button open the words. The logo and the ground open the look. The notice and the marketing box open the consent. A part of a landing page opens the Page card.
- **The list.** With the steps on, Design shows one short row for each question. A click on a row opens that question. The list is the way of the keyboard.
- **Room.** From 768 px of pane, the Phone page shows at true size beside the settings. With the flag off the rule stays 896 px.
- **Share** shows the link and Copy first, above "Send a test".
- **The fences.** `pagePick.test.ts`, `forms.test.tsx`, and in a real browser `e2e/crm-form-pick.spec.ts`. That spec draws a page of hostile markup with no CSP tag, and it proves that nothing runs.

#### WF-3c build notes (task 6092, 2026-12-11)

**Status: the server, the chat and the screen are BUILT 2026-12-11, in review, migration 715, dark behind `CRM_FORM_DRAFT_ORGS`.** Do not flip the flag before the screen is on production. The chat would keep drafts that the editor does not show.

- **The flag.** `CRM_FORM_DRAFT_ORGS`, empty, in `OWNER_ONLY_FLAGS`. It acts only where `CRM_FORMS_ORGS` names the org too. `GET /crm/mode` gives `form_draft`. With the flag off, each new route is 404, no new SQL runs, and the answers are the answers of before.
- **The data.** Migration 715 adds `crm_forms.pending` and the table `crm_form_versions`. `pending` holds only the keys that differ from the live form. `pending_base` holds the live value of each of those keys, from when it went in. `pending_by` and `pending_at` name the last save of the draft.
- **The routes** are in `form_versions.py`. Each write needs a CRM admin, names the `version` of the form and bumps it. A stale version is 409 `version_conflict`.

| Route | Body | Answer |
|---|---|---|
| `PUT /crm/forms/{id}/pending` | `version` and each key that changes. It replaces the whole draft. `rebase` names the keys that stay after `live_changed` | The form, with `pending` |
| `DELETE /crm/forms/{id}/pending?version=` | None | The form, with `pending` null |
| `POST /crm/forms/{id}/update` | `version` | The form. 409 `nothing_pending` |
| `GET /crm/forms/{id}/versions` | None | `items`, each with `number`, `by`, `at`, `live` and `changed` |
| `GET /crm/forms/{id}/versions/{number}` | None | One of those rows, with `content` and `missing_pictures` |
| `POST /crm/forms/{id}/versions/{number}/restore` | `version` | The form, `missing_pictures` and `left_out`. 409 `version_gone` |
| `POST /crm/forms/{id}/test` | `draft: true` beside the keys of today | The test of the draft. It keeps nothing. 409 `nothing_pending` |
| `GET /crm/forms` | None | Each row gains `has_pending` |

- **The states.** Only a live or a paused form keeps a draft. Else the answer is 409 `form_not_live` or `form_closed`. A discard works in each state.
- **The checks.** A PUT runs the checks of a save. Update calls `forms.save_change`. So it runs the checks of a publish, of a move and of a mailbox.
- **The versions.** An Update keeps the version that it made. It also keeps the one that was live before it, when no version holds it. The newest 50 stay. A version holds no token, no approval and no answer of a visitor.
- **Go back** fills `pending` only, and it replaces the draft of before. A picture that is gone comes back in `missing_pictures`, and the Update is then 422 `unknown_picture`. The sweep of the shelf keeps a picture that a draft names. It does not keep a picture that only an old version names. A closing time that is past does not come back, and `left_out` names it.
- **A draft never takes a newer live change back.** While the flag is on, a PATCH of a key that waits is 409 `draft_pending`. A PATCH of another key changes the live form at once. When a live value changed with the flag off, and the draft holds another value, Update is 409 `live_changed` and names the keys. The person discards the draft or takes the key out of it.
- **The module.** The module of WF-2d is 409 `draft_pending` while a draft waits.
- **The privacy notice.** A draft moves no notice. After an Update, a post that holds the old notice gets 422 `reload`, as after a PATCH.
- **The chat.** `crm_update_form` saves a change of a live form to the draft. A free key needs no card, and the five asks of WF-6a stay. The owner has not answered this point, so the default of the slice stands. `crm_publish_form_changes` always shows its card. `crm_restore_form` shows one too. Both are in the dark pack `crm-form-drafts`, and the Forms tab loads it. The owner's "no" is one constant, `_FORM_WAITS_ACTS_AT_ONCE`. `crm_get_form` shows the form with its draft on top. `crm_publish_form` refuses a live form with a draft and names the other tool.
- **The thank-you mail.** The chat does not publish a draft that holds it, because the card has no words for it. The editor does.
- **The screen.** `form_draft` of the mode turns it on. With the flag off, the editor and the list draw what they drew before. The editor of a live or a paused form shows the draft over the live values, and each save is a PUT.
  - `DraftBar.tsx` says "Live, with changes not published", who saved and when, what changes, and Discard. The list says "With changes not published".
  - Update saves the edits first. Then its question lists each change in plain words. It says that a new mail text needs a new approval.
  - `HistoryPanel.tsx` shows the versions. A member sees the page of one before "Go back to this".
  - After `live_changed`, each part offers "Keep the live value" and "Use my change". Each choice is one PUT.
  - A member who is not a CRM admin sees the state, and no Update, Discard or "Go back".
  - The card of WF-6b reads `GET /crm/forms/{id}/preview`, which shows the draft.
- **The fences.** `test_crm_form_versions_r8.py` (R8) and `test_crm_form_draft_tools.py`. For the screen, `drafts.test.ts`, `draft.test.tsx` and `e2e/crm-form-draft.spec.ts`.

### CRM-M11. Consent and suppression (#1439) — Wave 5

**Gate.** **HIGH tier.** Wording v1 is below (D175.4). A lawyer reads it before the first real event. **Build this with CRM-M10, never after it.**

**Today.** No consent field, no suppression list and no outbound unsubscribe. `project-docs/specs/saas_operations_doctrine.md:225` says consent is per purpose, versioned, timestamped and withdrawable. WS-37 has no spec.

**Build.**

- A separate marketing box, unticked by default.
- A consent record: purpose, wording version, time, source form.
- An unsubscribe link, a suppression list, and a check on every send path.
- Zoho `Email_Opt_Out` maps across at the switch.

**Consent wording v1** (2026-11-04, D175.4). A lawyer reads it before the first real event. `{org}` is the org's name. `{contact}` is the address that the form names for privacy requests.

- The notice under each form, always shown: "{org} uses your name, email and phone to answer this request. We keep them in our customer records. To see, correct or delete them, write to {contact}. You can also complain to the Data Protection Board of India."
- The marketing box, separate and unticked: "[ ] Send me news and offers from {org} by email. I can stop them at any time with the link in each email."

**Done when.**

1. A submission with the box unticked stores no marketing consent.
2. A ticked box stores purpose, wording version, time and the source form.
3. A person on the suppression list receives nothing from any send path. A test covers every path.
4. An unsubscribe link adds the person to the list at once.
5. The switch maps `Email_Opt_Out` to the list.
6. The wording is a version with a note: "Not read by a lawyer".

| Item | Owner | State |
|---|---|---|
| 1, 2 and 6 | S4 (task 1439) | See the S4 build notes |
| 3 and 4, suppression and unsubscribe | S13 (task 1440) | S13a built (task 5348): the list, the gate and the link. S13b built (task 5349): the enqueue asks the gate. S13c built (task 5350, in review): the job asks the gate again at send time, and puts the link in each mail |
| 5, the Zoho `Email_Opt_Out` map | No slice yet. It needs a task under epic 4933 | Open |

**Fence.** `tests/unit/test_crm_consent.py` and `tests/unit/test_crm_consent_r8.py` (S4, items 1, 2 and 6). `tests/unit/test_crm_suppression.py` (S13a, items 3 and 4).

### CRM-M12. Thank-you mail and "connect it to our email" (#1440) — Wave 5

**Gate.** **OWNER-GATE.** It sends mail to a person outside the org. A third-party flip is owner-only (`CLAUDE.md` §3a rule 3). The submitter is "named" for this one mail (D174.2, D175.2), so each send needs no card. Every other send still asks (D175.3). **Depends on** CRM-M10 and CRM-M11.

**Today.** No path sends an unattended mail to an outside person. Rule actions make drafts only.

**Moved to rung 2, 2026-12-02** (slice S13 of CRM-M10). The code ships dark behind `CRM_FORMS_MAIL_ORGS`.

**Build.** One template for each form, with merge fields. The first send comes from the form owner's mailbox, through a queue that claims each row. `routes/email/automation/send_later.py` is the model. Meeting follow-ups are the precedent.

A send never uses a platform address (D205.2). Sending from sales@ waits for the shared mailbox work (SM-3 to SM-9).

Before each send, the queue checks the org switch, the suppression list and a named privacy contact. An address that is already a contact gets the same mail as a new address, so the mail shows nothing about contacts. One address gets at most one confirmation from one form in 24 hours (a working default). The limit counts sends only. It never reads whether the address is a contact. This limit stops a person who uses a form to flood the mailbox of another person.

"Connect it to our email" has three meanings.

1. A thank-you mail to the visitor. This is the first send above.
2. A mail from sales@. This waits for SM-3 to SM-9.
3. A mail into a lead. `routes/crm/auto_lead.py` exists, is off, and is an owner gate.

**Done when.**

1. A submission queues one thank-you mail from the form owner's mailbox. The queue claims each row once. A second submission of the same address in 24 hours queues none.
2. A suppressed address gets no mail.
3. The mail names the org, and the campaign when the form has one. It carries an unsubscribe link.
4. No mail goes out while the org's switch is off.

**Fence.** `tests/unit/test_crm_thank_you_queue.py` (S13b, R8). `tests/unit/test_crm_thank_you_send.py` and `tests/unit/test_crm_thank_you_send_r8.py` (S13c, R8).

#### WF-3d build notes (task 6093, 2026-12-11)

1. **The types.** `multiselect` is stored as the Studio type `multiSelect`, and `rating` as `rating`. `G/form_kit.py` holds each rule, with no SQL and no flag.
2. **The rule.** `show_if` is `{key, is}` on the stored question, and only when there is one. So a form with no rule keeps its stored bytes. A save refuses a rule that cannot work with 422 `show_if_invalid`. A stored rule that cannot work hides nothing.
3. **The server decides.** `public_form.check_values` drops the answer of a hidden question, and never asks for it. A question whose source is hidden is hidden too. The page reads the same list as `C.rules`. A retry of a failed answer follows the rules too.
4. **What a publish counts.** A question with a rule can hide. So it fills no required CRM field and it names no person.
5. **Where an answer goes.** Choose many fits long text only: a description, a custom `textarea` and a module `longText`. A custom `text` holds 255 letters, so it does not fit. A rating fits a custom `number` or `decimal`, and a module `number` or `rating`. The submission keeps the choices as a list, because a choice may hold a comma.
6. **The flag.** `CRM_FORM_KIT_ORGS` gates a save (409 `kit_off`), the types of `GET /crm/forms/targets` and the editor. A form that holds the kit keeps its page and its saves after a flip back. ⚠️ A waiting change of a live form is different: the check reads the live form. So a change that adds a kit question gets 409 `kit_off` on a save and on Update. The way out is Discard, or the flag on again.
7. **The page.** Only a form of the kit gets the CSS and the script of the kit. `form_page.kit_script` makes that script from the plain one, and an import fails when the plain one moves. Each choice is a native tick box or radio button in a `fieldset`. A rating draws as five numbered boxes, with the radio button over each box. When a page is older than its form, the server can mark a question that the page hides. The page then shows it and drops its rule, so the visitor can answer.
8. **⚠️ No script.** Each question shows with no script. But no visitor can SEND a form with no script, and that was so before this slice. The CSP has `form-action 'none'`, and the door takes JSON only. The script also adds the fill-time token and the consent version. To change that is a change of the public door, so it needs a decision of the owner.
9. **The chat.** `crm_create_form` and `crm_update_form` take the new keys. Each card and `crm_get_form` say the rule in words, with the words of the question and not its key.
10. **Not built.** A CRM field of the type `multiselect` is not a place for an answer yet. An optional rating cannot be cleared after a pick.

Fences: `test_crm_form_kit.py`, `test_crm_form_kit_r8.py` (R8), `kit.test.ts`, `kit.test.tsx` and `e2e/crm-form-kit.spec.ts`. The browser test draws `tests/fixtures/crm_form_kit_page.html`, and `test_crm_form_kit.py` fails when the page differs.

#### WF-3e build notes (task 6094, 2026-12-11)

1. **The keys.** The design takes `layout` (`line` or `steps`), `picture` and `picture_alt`, and the look `picture`. A whole form stores no `layout`. `G/form_layout.py` holds the CSS and the script. `embed.js` does not change.
2. **The picture.** `picture` is the id of a row of `crm_form_pictures`. A save refuses an id that the org does not hold (422 `unknown_picture`), when the page draws it. It goes into the page as `data:`. Only such a page gets `img-src data:`. A picture that is gone draws the plain form. Another look keeps the id and draws no picture.
3. **Where no picture shows.** A closed or paused page, and a landing page, because it holds pictures of its own. A landing form inside an iframe shows it.
4. **One line.** A wide screen draws the marketing box and the notice under the row. The HTML keeps them before Send. So Tab, a screen reader and a phone meet them first.
5. **One at a time.** The HTML is the whole form, and the script of the page makes the steps. So the page with no script shows each question. Next checks the required rule only. Send, the marketing box and the notice show on the last question. A refused post goes to the first question that the server marks. A form with a rule shows the bar and no number, because an answer changes the count. Focus does not move at the start, so the website around an iframe does not scroll.
6. **The preview.** It runs no script, so it shows each question with its number.
7. **The flag.** A save that adds a layout or the look `picture` without `CRM_FORM_KIT_ORGS` gets 409 `kit_off`. A stored one keeps its page and its saves, as in WF-3d. The routes of `crm/forms/pictures` open for `CRM_FORM_KIT_ORGS` or `CRM_FORM_LANDING_ORGS`.
8. **⚠️ After a roll-back of the release.** An older gateway drops the new keys on its next save of the design. That is why the flip waits until the release is final.
9. **The chat.** `crm_create_form` and `crm_update_form` take the keys. `picture` takes the workspace path of a photo in the chat. A card says the layout in words.

Fences: `test_crm_form_layout.py`, `test_crm_form_kit_r8.py` (R8), `test_crm_form_design.py`, `test_crm_form_pictures.py`, `design.test.ts`, `forms.test.tsx` and `e2e/crm-form-layouts.spec.ts`.

**Part 2, the popup and the side tab.**

1. **The line.** `data-show="popup"` or `data-show="tab"` joins the one line of the script, with `data-title`, `data-color` and `data-ink`. `GET /crm/forms/{id}/embed` gives `popup_snippet` and `tab_snippet` for an org on `CRM_FORM_KIT_ORGS`. The flag gates the codes only, so a line on a website still works after a flip back. The script has no new route.
2. **The size.** `workbench/control_plane/embed/form.js` is the source. `node scripts/build-embed.mjs` makes it small, as `public/embed/form.js`, with 3,071 bytes. The served file must stay under 3,072. A test compares it with the source, and another compares an old line with the first script.
3. **The dialog.** It is a native `<dialog>` in a shadow root, opened with `showModal`. So the browser traps the focus and hides the page from a screen reader. Escape closes it, and the focus goes back. The page behind gets `overflow: hidden` while the dialog has a size. So a router that takes the popup away unlocks the page too. Back closes the dialog. A browser with no `<dialog>` shows the form where the line stands.
4. **Escape in the form.** A key in the frame does not reach the website. So the script sends `popup=1`, and the form then posts `form:close` to the same origin as its height. A closed or paused form has no script, so there Escape works on Close only.
5. **A strict CSP.** The website must allow the forms host in `script-src` and `frame-src`, as for the inline form. Nothing else: each style goes through the style object of an element, and there is no eval.
6. **What loads.** The script alone. The form loads on the first click, so "Connected" waits for a click. Closing keeps the answers. Only a person opens it or closes it.
7. **Limits.** An iframe code and a link always show the form in the page. A website with `overflow` set as `!important` in its own style attribute can lose that mark after a close. Three side tabs fit on one page. A side tab stays when a router moves with no `popstate`, so the person closes it. No test ran in Safari, because the box lacks the libraries of WebKit.

Fences: `embedScript.test.ts`, `test_crm_form_embed.py`, `test_crm_form_layout.py` and `e2e/crm-form-popup.spec.ts`.

#### S13 build notes (tasks 5348 to 5351, 2026-12-05, after the Opus audit)

**Owner answers, 2026-12-05.** The owner answered "Yes to all six" on task 4933 (answer `c21c5cdd`). Items B1, B3, B5, B7 and the order below record those answers.

**Gate.** The code ships dark. The `CRM_FORMS_MAIL_ORGS` flip and the first real send are owner acts (§3a rule 3). The `enforcement-flip` grant does not open them. A lawyer reads the mail footer and the opt-out words with the consent wording (D175.4) before the first real send. PR 3739 (the forms host) must merge before the flip, not before the build.

**B1. Sender.** `confirmation_mail` stores `mailbox_account_id`. Only the member who owns that mailbox can set it, and that member is a CRM admin. At send time the job checks again that the member owns the mailbox and is active, as `send_later._member` does. A send never uses a platform address (D205.2), and never calls `provider_session` with no user.

**B2. Approval.** The row stores the approver, the time and a hash of the subject and body. The job sends only when the hash still matches. A change to the mail block needs the approval again.

**B3. Abuse.** The mail holds no visitor text. Only `{org}` and `{form}` fill in. It is plain text with no attachment.

The caps are 1 mail for each address and form in 24 hours, and 3 for each address and org. A mailbox sends at most 100 in a day. The count runs under an advisory lock. The answer to the visitor never changes.

**B4. Consent.** The permission for this one mail is D175.2. The send never reads `crm_consents` or `confirmed_at`. The mail holds no marketing text, and a ticked box changes nothing (D175.3).

**B5. Suppression.** One gate module outside `routes/crm`, which STU-O9 reuses later. It blocks every unattended or bulk send to an outside person. Today that is only this queue.

A member's own reply is not blocked. A static fence lists the callers. The list keeps a hash of the address for each org (FX-70), and the hash survives a CRM reset and a member purge. This narrows CRM-M11 item 3 to unattended and bulk sends.

**B6. Unsubscribe link.** One door for each org, of a new kind `mail_optout`, with `ref_id` the org id. It is never rotated or closed.

The link is `GET /f/<43>?u=<random>`, and the act is `POST /f/<43>/submit?u=<random>`. Both pass the PR 3739 allowlist with no Caddy change. Each queue row keeps a hash of `u`.

GET only shows a button, because mail scanners follow links. POST suppresses at once. The handler takes a body that is not JSON.

**B7. Flags.** The opt-out door kind is exempt from `PUBLIC_DOOR_ORGS` and from the `CRM_FORMS_*` flags, so the link keeps working when forms are off. This changes the shared door seam, with its own test.

**B8. Mailbox states.** With no mailbox, enabling the mail answers 422 `mailbox_required`. A sign-in failure before the send call leaves the row queued, with back-off. 

A row older than 7 days drops (FX-47). A deleted mailbox fails the row. A result that is not known after the send call never retries. A row stuck in `sending` fails.

**B9. The switch.** The switch is `CRM_FORMS_MAIL_ORGS` plus `confirmation_mail.enabled`, with no third control. `campaign_id` is null until CRM-M8, so the mail names no campaign. At send time the job also checks `privacy_contact`, that the form is not deleted, `CRM_FORMS_ORGS` and native mode. A closed form still sends mail that is already queued.

**The slices, all HIGH and dark, in this order.**

- **S13a (5348).** The suppression table, the gate module, the `mail_optout` door kind and its flag exemption. `crm_forms_mail_orgs` in `flag_registry.py` and in `OWNER_ONLY_FLAGS`, a §6 entry in `work_plan.md`, and `MAIL` in the held list of `scripts/dev_up.sh`. No send. Demo: on the local stack a minted link suppresses the address. **Merged 2026-12-05 (PR 3865, migration 633).**
  - The link row is the table `mail_optout_links`. It keeps the SHA-256 of `u` and the address hash. S13b and S13c reuse it: the job calls `mail_suppression.mint_optout_link` for each mail, and the queue row keeps the id of the link row. This replaces "each queue row keeps a hash of `u`" in B6.
  - The door token of the org is kept in plain text in `public_doors.public_token`. A CHECK allows it for the kind `mail_optout` only. Each mail prints the token again, so it is not a secret, and `u` is the secret.
  - The door now runs the token lookup while `PUBLIC_DOOR_ORGS` is empty, because only the row names the kind. So each anonymous request of a good token shape costs one indexed database query, and B7 accepts that cost. The door limiter does not guard it, because the limiter counts only after the lookup finds a live row.
  - The done page shows only when the link row exists. A missing, cut or unknown `u` shows "This link is not complete. Open the link in the email again." A refusal of the door (403, 429, 503, or a fault) shows a plain HTML page of the kind, never JSON.
  - For S13c: the `List-Unsubscribe` URL, when a later slice adds the header, must be the `/f/<token>/submit?u=<u>` URL. A one-click POST (RFC 8058) goes to that URL, and the link in the body stays the GET URL.
  - A rotate and a close never touch a `mail_optout` door.
- **S13b (5349).** The flag, `confirmation_mail` with B1 and B2, the queue table, and the enqueue inside the submission savepoint for `created`, `linked` and `needs_fix`. The caps. No send. **Merged 2026-12-06 (PR 3882, migration 644).**
  - The reader of the flag is `flags.forms_mail_allowed`, and it needs `CRM_FORMS_ORGS` too. With the flag off, a change of the block is 409 `mail_off`. A change that only stops the mail passes.
  - The block stores the member keys `enabled`, `subject`, `body` and `mailbox_account_id`, and the approval keys `approved_by`, `approved_at` and `approved_hash`. The `Form` answer carries `confirmation_mail` and `confirmation_mail_approval`. Any change of a member key clears the approval, the switch `enabled` too.
  - B1: a new mailbox needs a CRM admin who owns that private mailbox, else 403 `not_mailbox_owner`. A shared mailbox never passes. Only that owner approves, through `POST /crm/forms/{id}/confirmation-mail/approve` with the `version`.
  - B3: the subject is one line. Only `{org}` and `{form}` fill in, and any other brace is a 422.
  - The enqueue writes nothing while the flag or the block is off. Otherwise it writes one row: `queued`, or `skipped` with a reason (`not_approved`, `no_mailbox`, `no_email`, `suppressed`, `cap_address_form`, `cap_address_org` or `cap_mailbox`). A skipped row keeps no address. The caps count the rows that are not skipped, in the last 24 hours, under `pg_advisory_xact_lock` on the org.
  - The enqueue mints no opt-out link, because a mint needs the forms host and a submission must never fail on it. The job of S13c mints the link and sets `optout_link_id`.
  - The CRM start over keeps `crm_form_mails` (`core.RESET_KEEPS`). It names no member, so the member purge keeps it too.
- **S13c (5350).** The job: claim, the checks, the send through a helper in `routes/email/transport`, the retry and expiry rules. Tests use a fake provider only. Demo: a captured mail with its link. The decisions N1 to N8 below bind the slice (audit of 2026-12-06). **Built 2026-12-06, in review (no migration, dark: it sends nothing without the owner's flag).**

**S13c build notes (task 5350).** Eight decisions, each pinned, so the builder does not choose.

- **N1. The mechanism.** The job is a loop on the pattern of `routes/email/automation/send_later.py`. It is one `asyncio` task with its own `_stopping` event. `main.py` starts it in the lifespan and stops it at shutdown. It starts with no condition. The flag check sits inside the tick (`gateway/AGENTS.md` rule 1). So a tick sends nothing unless `flags.forms_mail_allowed(org)` is true. A thank-you mail must not wait for the 15-minute bucket of the seed hook (`docs/job_queue.md` §5c). The worker also needs `JOB_QUEUE`, which is an owner flip. This is a recorded exemption from the one-recurring-seam rule of §5c, and `send_later` is the precedent. The reviewer checks it first.
- **N2. A check fails at send time.** Some failures only pause the mail. The flag is off. The block is off. The hash no longer matches. The org is in Mirror mode. The form has no `privacy_contact`. The row stays `queued`, because the switch is a pause (B9), and it drops at 7 days (N3). Other failures end the mail. The form is deleted. The address is suppressed. The mailbox is deleted. The owner is not active, or is not `approved_by`. The row is `failed` with an `error_code`, and it never retries. A closed form still sends (B9). The job never reads `crm_consents` or `confirmed_at` (B4).
- **N3. Back-off and expiry.** A sign-in failure adds 1 to `attempts`. So does a read failure before the send call. Then `next_attempt_at` is now plus the smaller of 2 to the power `attempts` minutes and 6 hours. A row older than 7 days from `created_at` is `dropped`. A row in `sending` for more than 15 minutes is `failed` with `send_unknown`. An error after the send call starts is also `failed` with `send_unknown`, and it never retries (B8).
- **N4. The body.** Plain text only. No HTML, no signature and no attachment. `{org}` and `{form}` are the only fill-ins (B3). The footer names the org and holds the opt-out link. The send does not use `transport/send.py::send_email`, which adds a signature and an HTML part. A narrow helper in `routes/email/transport/` loads the mailbox with the owner, and then calls `provider.send_message` with no HTML. It never loads a mailbox with no user (B1). It holds no session while the provider works (EM-T4a-4 slice 4a).
- **N5. The owner.** The owner is `email_accounts.user_id` of the mailbox. It must equal `approved_by`, it must be an active member, and its home org must be the org. The job reuses the `_member` logic of `send_later`, and does not copy it.
- **N6. The opt-out link.** The job mints the link in the claim transaction, before the send, and sets `optout_link_id`. A retry mints a new link, and the old link rows stay valid. `mint_optout_link` keeps only the hash, so a retry cannot rebuild a URL. With no forms host, the row stays `queued` with back-off and the code `forms_host_missing`.
- **N7. The audit.** One `acb_audit` row for each row that ends `sent` or `failed`. It holds the row id, the status and the `error_code`. It holds no address and no text.
- **N8. The demo.** The R8 test captures the call of the fake provider and shows the subject, the body and the link. The provider factory gets no capture provider and no fake provider.

**The send claim.** The job takes one due row at a time, in its own `tenant_session(org)`. That session commits before any provider call: `UPDATE crm_form_mails SET status = 'sending', claimed_at = now(), attempts = attempts + 1 WHERE id IN (SELECT id FROM crm_form_mails WHERE status = 'queued' AND next_attempt_at <= now() ORDER BY next_attempt_at LIMIT 1 FOR UPDATE SKIP LOCKED)`. Migration 644 already holds the index `crm_form_mails_due_idx`, the columns `attempts`, `next_attempt_at`, `claimed_at`, `sent_at`, `error_code` and `optout_link_id`, and the status values. S13c adds no migration.

**The org list and the session.** The org list comes from the one unbound read, `email_ingestion.scheduler._list_organizations()`. Then `bind_tenant(org)` and `tenant_session(org)` serve each step, as `send_later.run_tick` does. The slice adds no `get_db()` site.

**The guard that keeps a mail from a real person.** No code refuses a send to a real person while outbound is off. The flag check in the tick is that guard. A test proves that the flag off gives zero provider calls. `CRM_FORMS_MAIL_ORGS` stays empty and owner-only. The first real send and the lawyer read of the footer stay with the owner (`work_plan.md` §6.1).
- **S13d (5351).** The builder UI: the mail block, its preview and approval, and "No mail" notes on a row. **The card is built (2026-12-10, in review, no migration, no route). The "No mail" note on a row is a later slice.** See "S13d build notes".

**S13d build notes (task 5351).** The card "Thank-you mail" sits in the Edit tab of the form editor, after "After the visitor sends it". The chat never writes this mail, by design (B1, B2). The member does it in the card, and the approval stays a click of the mailbox owner.

- **Files.** `components/forms/ThankYouMailCard.tsx` draws the card. `lib/forms/mailModel.ts` holds each rule. `serverParity.test.ts` reads `form_mail.py` for the limits, the merge fields and the footer.
- **The switch.** The card shows a switch, a mailbox picker, the subject, the message, a preview and the approval line. The preview ends with the footer that `render_mail` adds. The opt-out link shows as a note, because the job mints one link for each mail.
- **The mailboxes.** The picker lists the mailboxes of the member. It uses `listEmailAccounts` of the Email app, the same read that Calendar uses. That read cannot tell a shared mailbox from a private one. A shared mailbox gets 403 `not_mailbox_owner` on save, with a plain line.
- **The save keeps the approval.** The editor sends `confirmation_mail` only when a block exists. A null would clear the stored block (`new_block`). A save that does not touch the mail keeps the approval.
- **The approval states.** The server sends `approved`, `approved_by` and `approved_at`. It sends no "changed" state, because a change clears the approval. The card shows "Changed since it was approved" only while the edit is unsaved. After the save it reads "Not approved yet".
- **Who sees the button.** The button shows when the chosen mailbox is one of my mailboxes. It is off, with "Save first", while the form has unsaved edits. The confirm says: "Each person who fills in this form gets this mail, from <mailbox>, once a day at most."
- **The refusals.** `mail_off`, `mailbox_required` and `not_mailbox_owner` have plain words in `formsErrors.ts`. A 403 `not_crm_admin` on the approval says "Only a CRM admin can approve this mail."
- **No gateway key.** `GET /crm/mode` has no key for the mail switch of the org (`CRM_FORMS_MAIL_ORGS`). So the card shows for each form. A save or an approval can answer 409 `mail_off`. The card then shows one plain line. The mail goes back to the saved text, so the rest of the form still saves. A `forms_mail` key on the mode body would show the line before the first save. That change is a later slice.
- **Not built.** The "No mail" note on a result row. The org name in the preview (the card shows "Your company"). A key on the mode body for the mail switch.

**Not S13.** Bounces (FX-45), the bell notice for a mail that waits, `List-Unsubscribe` headers, the Zoho opt-out map (CRM-M11 item 5) and erasure (UX-7).

**Migrations.** Expand only: a nullable `confirmation_mail` column, and the queue and suppression tables with FORCE RLS. Book the number at build time (R1).

**Verify with.** `bash scripts/dev_db.sh`, then `eval "$(bash scripts/dev_db.sh --export)"`, then run `uv run pytest` on the files below.

The new R8 files are `tests/unit/test_crm_thank_you_queue.py` and `tests/unit/test_crm_suppression.py` in `tests/fences.json`. The other files are `test_public_door.py`, `test_public_door_r8.py`, `test_crm_public_form_r8.py`, `test_crm_forms_r8.py`, `test_crm_consent_r8.py`, `test_default_deny_auth.py`, `test_forms_host.py`, `test_tenant_coverage.py`, `test_org_purge_tenant.py`, `test_crm_reset_r8.py`, `test_admin_member_purge.py`, `test_db_engine_seam.py` and `test_flag_reload.py`. R8 must not skip.

### CRM-M13. The CRM notices (#1441) — Wave 6

**Gate.** AGENT-SAFE. **Tier** STANDARD. An eval over USD 0.50 needs the owner's OK. **Depends on** CRM-M1 and CRM-M2.

People walk a path, and the CRM proposes to pave it.

**Examples.** Notes name a competitor, so propose a Competitor field and fill it from the notes. Deals skip a stage 8 times in 10, so propose hiding it. A rep repeats one filter, so propose a saved view. Two stages hold deals for one day, so propose a merge.

**Rules.** Each proposal is one card in "Needs your input" (§20.17 of `crm_platform.md`, D134). The card states the question, why, and what it changes. Org-owned terms only. Nothing customer-specific goes in code. One sweep at most each day, off-peak.

**Done when.**

1. A sweep with 14 notes that name a competitor makes one card. It proposes a field and shows the notes.
2. Nothing applies until a person presses the button. The ladder of §4 sets who may.
3. "Not now" stops the same proposal for 30 days (a working default).
4. The sweep runs at most once a day, with a credit cap.

**Fence.** `tests/unit/test_crm_notice_cards.py` (planned).

### CRM-M14. Automations and modules from chat (#1442) — Wave 6

**Gate.** **HIGH tier.** Blocked by H-328 for any second org (`project-docs/specs/ai_studio.md:186`). D131 governs trust.

**Automations.** Use the one workflow engine and add no second one. Emit `crm.*` events, because `routes/crm` emits none today. Add CRM write nodes. Give chat a plain sentence form of a rule. Assignment rules (round robin, by region) come here.

**Modules from chat.** "Track demo units: which printer is with which customer, until when." Native has no module create route (`routes/crm/modules.py:29`). Build one, with links to deals and date reminders. PKG-10 `ends_at` and PKG-14 are the named future shapes.

**Done when.**

1. A CRM event reaches the workflow engine. A test lists the events.
2. A plain sentence makes a rule, shown on a card.
3. A new module made from chat shows a card with its fields, and appears in the rail.
4. A rule starts at Ask each run (D131.4).

**Fence.** `tests/unit/test_crm_events.py` (planned).

---

## 9. Stuck deals, forms and scopes in one line each

These lines come from the design page. They are not extra scope.

- A stuck deal is a card with the next action prepared. Four signals feed it: stuck, quiet, no next step, close date passed.
- A form stands alone. A campaign may hold it. An event is a campaign with a date and a place (D246).
- A scope only widens. Deals and leads follow their owner. Companies stay open.

## 10. What other apps do

The research ran on 2026-11-02. It used vendor pages where they loaded. Each "Not verified" line is a gap in the evidence.

### 10.1 Apollo.io MCP (vendor)

Official remote server `https://mcp.apollo.io/mcp`. Streamable HTTP. OAuth with the member's Apollo account. It searches people and companies, enriches, writes contacts and adds contacts to sequences. Enrichment costs Apollo credits. `apollo_emailer_campaigns_add_contact_ids` can start outbound mail.

- **We take:** the MCP connection, and search and enrich into a campaign (CRM-M9).
- **We do not take:** an own sequence engine.
- **Not verified:** the credit cost of each tool. Whether an API key works in place of OAuth. A test against our MCP client.
- Sources: https://www.apollo.io/product/mcp and https://github.com/apolloio/apollo-mcp-plugin

### 10.2 HubSpot forecast categories (vendor docs)

Each deal stage in each pipeline maps to one forecast category. The default set is Pipeline, Best case, Commit, Closed won and Not forecasted.

- **We take:** a stage maps to one shared group across pipelines (CRM-M5, called Phase).
- **We do not take:** a rep-editable category on a deal.
- **Not verified:** Salesforce's own forecast-category docs. Only a third-party glossary came back.
- Source: https://knowledge.hubspot.com/forecast/set-up-the-forecast-tool

### 10.3 HubSpot record access (vendor and third party)

Owned only, Team only or Everything, for each object and each action. The default is everything. Parent teams see child teams on Enterprise.

- **We take:** the three plain words (CRM-M6).
- **We do not take:** a matrix for each object on day one.
- **Not verified:** how far team inheritance reaches. The sources disagree.
- Sources: https://knowledge.hubspot.com/records/assign-access-to-records and https://knowledge.hubspot.com/user-management/create-and-manage-teams

### 10.4 Salesforce sharing (vendor)

Org-wide defaults set the floor. The role hierarchy and sharing rules only widen access.

- **We take:** "a scope only widens" (CRM-M6).
- **We do not take:** a separate role tree. Teams and the `lead` flag already exist.
- Sources: https://help.salesforce.com/s/articleView?language=en_US&id=platform.security_sharing_owd_about.htm&type=5 and https://help.salesforce.com/s/articleView?id=platform.security_controlling_access_using_hierarchies.htm&language=en_US

### 10.5 Zoho CRM (vendor)

Pipelines are layout specific and use one Stage picklist. Access is private to the owner and the manager by default. Peers see each other only with "Share Data with Peers".

- **We take:** pipelines as ordered subsets of shared stages, so a switch from Zoho stays safe (CRM-M3, D166).
- Sources: https://help.zoho.com/portal/en/kb/crm/customize-crm-account/pipelines/articles/multiple-sales-pipeline and https://www.zoho.com/crm/help/security/data-sharing-rules.html

### 10.6 Pipedrive rotting (vendor)

A rotting period for each stage turns a deal red. A new activity restores it. It ignores the next activity date. A community thread says rotting cannot trigger an automation.

- **We take:** a limit for each stage, and "schedule the next step clears it" (CRM-M7).
- **We do not take:** a colour with no action. Our card acts.
- **Not verified:** the community thread is old.
- Sources: https://support.pipedrive.com/en/article/the-rotting-feature and https://community.pipedrive.com/discussion/1098/rotting-as-an-automation-trigger

### 10.7 Attio, Lightfield and Day AI (vendor and reviews)

Ask Attio launched on 2026-02-04 and took actions on records from April. The Attio changelog index names no change to objects, attributes or workflows from chat. No source says that Lightfield or Day AI do so.

- **We take:** the gap. A CRM whose structure changes from chat, with a preview and Undo, is open ground as far as this search shows.
- **Not verified:** the full changelog entries. The Attio index shows titles only. Several sources are competitors. Finding no source is not proof that none exists.
- Sources: https://attio.com/changelog , https://tldv.io/ja/blog/attio-crm/ and https://lightfield.app/blog/day-ai-review

### 10.8 Campaigns (third party, Salesforce docs)

A campaign holds members with a status such as Sent or Responded. Members come from lists, reports, imports or by hand. Influence links opportunities to campaigns.

- **We take:** Campaign and members, with members from any source, and a deal that keeps its source campaign (CRM-M8).
- **We do not take:** multi-touch attribution.
- Sources: https://massmailer.io/?p=21230 and https://www.salesforceben.com/salesforce-campaign-influence-marketers-guide/

### 10.9 Event lead capture (vendor and partner marketing)

One campaign for each event bundles a form, a landing page, mails and a follow-up. A tablet on the public form needs no CRM seat. A QR code opens the same form, with a hidden value for the show. Connect capture to the CRM before the show.

- **We take:** a form inside a campaign, kiosk mode, and one form with a source value for each link (CRM-M10).
- **Not verified:** the Zoho CRM web form steps. Conversion figures. Vendor numbers carry no method, so we use none.
- Sources: https://vantagepoint.io/blog/hs/trade-show-lead-capture-hubspot and https://community.hubspot.com/t5/CRM/Tracking-Tradeshow-Leads-using-QR-codes-landing-pages-forms-CTA/m-p/780602

### 10.10 DPDP Act, India (law firms and vendors)

Marketing consent needs a clear act, separate from the core service. The business carries the burden of proof. The rules were notified on 2025-11-13. Sources date the consent-manager duties to November 2026 and the substantive duties to May 2027. They conflict on detail.

- **We take:** an unticked, separate marketing box. A stored consent record with purpose, version and time. Withdrawal. A suppression list (CRM-M11).
- **Not verified:** the main Gazette text, and the penalty figure of ₹250 crore. **A lawyer must read this before a form goes to a real event.**
- Sources: https://chambers.com/articles/s-r-data-india-s-digital-personal-data-protection-regime-takes-effect and https://www.mondaq.com/india/data-protection/1727550/faqs-on-the-digital-personal-data-protection-act-and-rules

## 11. Single owner

This spec owns CRM-M. Other documents link here and add nothing. `crm_platform.md` and `crm_app.md` keep their other text. `crm_app.md` D-CRM-3 and D-CRM-11 carry a one-line pointer to D165 and D166.

The names and numbers in the design page screens (Priya, Northwind Castings, IMTEX, 46 people) are sample data. They are not facts.

## 12. Open questions

The owner answered the three questions on 2026-11-04. D174 decides OPEN-1 and OPEN-2 for every public surface. D175 applies them to CRM forms and answers OPEN-3. A real event still waits on a lawyer's read of the consent wording.

| ID | Question | Blocks |
|---|---|---|
| **OPEN-1** | Does an anonymous form write get through? Three specs decline anonymous links for reads. A public form writes a record with no sign-in. | ✅ **Decided, D174.1** (STU-Q16). The door only writes (D175.1). CRM-M10 |
| **OPEN-2** | Does a person who submits a form count as "named" for a send (`project-docs/specs/ai_studio.md:438`, D131.7)? | ✅ **Decided, D174.2** (STU-Q17). The one send is the thank-you mail (D175.2). CRM-M12 |
| **OPEN-3** | The consent wording. A lawyer reads it. | ✅ **Wording v1 is in CRM-M11** (D175.4). A lawyer reads it before the first real event. CRM-M11 |

Working defaults. These are not owner decisions. The slice audit may change them.

| ID | Default |
|---|---|
| W-1 | The undo window is 30 days. The design page shows 30 days as sample data. |
| W-2 | Phase relates to `type` as in CRM-M5. `forecast_category` stays unread. |
| W-3 | A lead or admin who asks for a team-level change approves their own card. |
| W-4 | The lead sees a stuck deal 3 days after its owner. |
| W-5 | A rep's Apollo search uses the admin's seat until the owner says otherwise (D98). |
| W-6 | #1443 item 8: the "No next step" chip means `next_step` if set, else `next_activity`. |

## 13. Anchors that moved

The tasks and notes gave these anchors. They differ at `930839f2e`.

- `aggregate.py:1146` is the docstring of `my_overdue_deals`. The Mirror guard is at `aggregate.py:1152`.
- `members.py:1366` is `get_member_access`, which holds no escalation rule. The `admin:access:manage` dependency that allows escalation is at `members.py:1419`.
- `MAX_BATCH = 50` is in `apps/skills/skill-projects/skill_projects/writes.py:111`. `_ask_batch` is at line 2316.
- `crm_platform.md` has no §20.21. Its last section is §20.20.

---

## 14. Customer signals (CRM-SIG, 2026-11-09)

**Status: SPEC, nothing built.** The owner chose this theme on 2026-11-08 on task 2348: "Plan 4 and 2 first, then 6 and 8". It is theme 4 of the coverage check of the user stories under task 2258. Metorite: epic task 2430 in the CRM project. Verified against code on 2026-11-09 at `main` `0c5118d4c`.

**Stories.** 1756 is deal risk, 1757 is the renewal and churn watch, and 1759 is the competitor watch. 1760 is customer health before a call. 1776 is a repeated support question, and 1777 is feedback to the roadmap.

### 14.1 The answer

The CRM holds the customer record. Other apps hold the rest: Email holds the mail, the task store holds tickets and tasks, and Calendar holds the calls. CRM-SIG joins them on one customer card, and adds rules that read the card. It adds no signal store, no second feed and no second judge.

- One read, `customer_card`, joins a CRM company with its mail, tickets and tasks, as the viewer (CRM-SIG-1).
- A Calendar entry with a customer guest gets a pre-call brief on My Day (CRM-SIG-2).
- Code rules find a deal with no sponsor, a silent contact and a stalled deal. Each one is a reason on the one card of its deal (CRM-SIG-3).
- The same rules, with unanswered mail and open tickets, watch each renewal in the next 90 days (CRM-SIG-4).
- A competitor named in calls or mail gets a draft battle card in Knowledge (CRM-SIG-5).
- A request from a call or a ticket becomes a customer request. A Goal or a decision not to build answers it (CRM-SIG-6).
- A question that comes back becomes a draft help article or a fix task (CRM-SIG-7).

### 14.2 Scope and non-goals

**In scope.** The seven slices of §14.4.

**Non-goals.**

- **No score for a person.** A risk level belongs to a deal or an account, never to a rep. The rule of `project_alignment.md` holds here too.
- **No message to a customer.** Every card goes to a member. A send to a customer stays an Action Broker act with its own card (D131.7, `ai_studio.md` O9).
- **No second feed, judge or outbound seam.** My Day keeps the cards and `decide`, and Reach keeps delivery (D103).
- **No copy of mail, tickets or tasks in a CRM table.** The card reads each one through its owning app (D105).
- **No usage connector in v1.** Q-SIG-2 decides where usage comes from.
- **No agent publish.** A battle card and a help article stay drafts until a member publishes them (D104).
- **No web research for battle cards in v1.** WEB-3 of `web_research.md` comes later.

### 14.3 The seams it reuses

| Need | Seam | Where |
|---|---|---|
| Records, contacts and roles | The CRM reads, `crm_activities`, and the `role` column of `crm_deal_contacts` | `infra/postgres/144_crm.sql:370`. Zoho contact roles sync into it (migration 249) |
| Mail | The Email app's own reads, as the viewer. A private mailbox stays private (D-EM-4). A shared mailbox counts only with a `read` grant | `email_app_master_plan.md`, `shared_mailbox.md` §4.4 |
| Tickets and tasks | The one task store (D52 to D54). A ticket is a task in a queue project (E21, task 2202) | `pm_tasks` |
| A link from a task to a CRM record | **Not built.** `pm_task_refs` allows only the kinds `pull_request`, `issue`, `commit`, `branch`, `comment`, `doc` and `url` (`infra/postgres/255_pm_task_refs.sql:46`). No table links `pm_tasks` to `crm_companies`. E21 builds the link, or a new `pm_task_refs` kind does. Either one is a migration (R1: the number is taken at build time) | None yet |
| Doors for chat and agents | The app manifests of D136. CRM-M2a builds `app_manifests/crm.py` | `external_agent_access.md` §19 |
| Cards | The My Day providers and the card catalogue. One entity gives one card | `my_day_feed.md` §4.5 and §5.5 |
| Delivery | Reach classes, in `REACH_CLASS` of `reach/classes.py`. `proactive_reach.md` §4.4 names `meeting_prep_ready` as `interrupt`, and no code holds it yet | `proactive_reach.md` §4.2 and §4.4 |
| Judge and sort | `decide` on `tier-decide` (D93, D100). Decide picks, templates speak, code acts | `packages/acb_llm/acb_llm/decide.py`, `my_day_feed.md` §10.2 |
| Calendar | `calendar_entries` and `calendar_entry_attendees` (CE-4, migration 331). Google and Outlook entries come with CE-10 | `calendar_events_reminders.md` §3.3 and §8 |
| Meeting brief | The live copilot's brief, `copilot_brief` (migration 127) | `routes/notes/copilot_context.py` |
| Drafts in Knowledge | `propose_page` (KB-5a). The entity registry `kb_entities`, with aliases | `knowledge_base.md` §8.1, `knowledge_curation.md` §6.2 |
| A decision not to build | `pm_decisions` (migration 332) | `project_alignment.md` §3.2 |
| Proposals | "Needs your input" (D134), and the CRM sweep of CRM-M13 | `crm_platform.md` §20.17, §8 above |

**E21 has no spec.** A slice that needs a ticket does not dispatch until E21 has one. A slice that needs the task-to-CRM link above shows its tickets and tasks as "Not connected" until the link exists.

### 14.4 The slices

Each slice follows the D145 loop and ships dark behind `CRM_SIGNALS_ORGS`, off by default. The name of the flag is a working default. The verification commands of §7 bind each slice.

| Id | Task | What | Tier | Gate | Depends on | Fence |
|---|---|---|---|---|---|---|
| **CRM-SIG-1** | 2435 | One customer card | HIGH | AGENT-SAFE. May need a migration (R1) | CRM-M2a. Tickets and tasks wait on the task-to-CRM link (§14.3) and E21 (task 2202). Shared mail after task 733 | `tests/unit/test_crm_customer_card.py` (planned) |
| **CRM-SIG-2** | 2436 | The pre-call brief | STANDARD | AGENT-SAFE. CE-10 has owner gates | CRM-SIG-1, CE-4 on for the org, CE-10 for Google and Outlook | `tests/unit/test_crm_precall_brief.py` (planned) |
| **CRM-SIG-3** | 2437 | Deal risk: no sponsor, silent contact, stalled | STANDARD | AGENT-SAFE | CRM-M7 (task 1435), CRM-SIG-1 | `tests/unit/test_crm_deal_risk.py` (planned) |
| **CRM-SIG-4** | 2438 | Renewal and churn watch | STANDARD | AGENT-SAFE. Unblocked by the answer to Q-SIG-1 (2026-11-08). May need a migration (R1) | CRM-SIG-3, CRM-M3, Q-SIG-1. The ticket reason waits on the task-to-CRM link and E21. Usage waits on Q-SIG-2 | `tests/unit/test_crm_churn_watch.py` (planned) |
| **CRM-SIG-5** | 2439 | Competitor mentions and battle cards | HIGH | AGENT-SAFE. Unblocked by the answer to Q-SIG-4 (2026-11-08) | CRM-SIG-1, KB-5a, the entity registry, Q-SIG-4 | `tests/unit/test_crm_battle_cards.py` (planned) |
| **CRM-SIG-6** | 2440 | Customer requests linked to the roadmap | HIGH | AGENT-SAFE. Unblocked by the answer to Q-SIG-3 (2026-11-08). May need a migration (R1) | CRM-SIG-1, the task-to-CRM link (§14.3), E21 (task 2202), Goals (D199), Q-SIG-3 | `tests/unit/test_crm_feedback_requests.py` (planned) |
| **CRM-SIG-7** | 2441 | Repeated questions to an article or a fix task | STANDARD | AGENT-SAFE | CRM-SIG-6, KB-5a, task 733. Tickets wait on E21 (task 2202) | `tests/unit/test_support_question_clusters.py` (planned) |

#### CRM-SIG-1. One customer card (task 2435)

**Gate.** AGENT-SAFE. **HIGH tier**, because the read crosses apps and must keep the privacy of each one. It may need a migration for the task-to-CRM link of §14.3 (R1: the number is taken at build time).

**Build.**

- One gateway read, `customer_card`, in `routes/crm/`. For a company, it returns these sections:
  - The company and its open deals, with stage, amount, close date and owner.
  - Its contacts, with the role of each one on each deal.
  - The last 5 activities.
  - The mail threads of the last 30 days with the addresses of its contacts.
  - Open tickets: the tasks of a queue project (E21) that link to the company or a contact.
  - Open tasks that link to the company, its deals or its contacts.
  - The next Calendar entry with a guest from the company.
- **Not connected.** No task links to a CRM record today (§14.3). Until the link exists, the tickets and tasks sections say "Not connected". The deal, contact, activity, mail and Calendar sections ship first.
- Each section calls the owning app's own read with the viewer's `UserContext`. A section shows only what the viewer can open. It never shows a count of what it hides.
- A section that fails shows its reason, and the other sections still show.
- A contact or a deal opens the card of its company. A contact with no company gets a card of that contact alone.
- One read serves three places. They are the Overview tab of the one record card (`one_record_card.md`), a `recordCard` in chat (`chat_first_surface.md` §4) and a WhatsApp view (`whatsapp_assistant_channel.md` §13).
- A chat tool `customer_card`, for chat parity, and a class A read op on the CRM manifest.
- The context join of `proactive_reach.md` §4.5 calls this read for a CRM company. It builds no second join.

**Done when.**

1. A test company has 2 deals, 3 contacts and 4 threads. It gives one card with those sections. With no task-to-CRM link, the tickets and tasks sections say "Not connected".
2. After the link exists, 2 linked tickets and 3 linked tasks show in their sections.
3. A second member who cannot open the first member's private mailbox sees no thread line, and no count of threads.
4. A member with a `read` grant on a shared mailbox sees its threads. A member without the grant does not.
5. The card never shows a private task of a personal project.
6. A member of a second org gets 404 (R5, R8).
7. A section that raises still returns the other sections, with the reason.
8. The slice adds no table and no column that holds mail, ticket or task text.

**Fence.** `tests/unit/test_crm_customer_card.py` (planned), R8, with two members and a second org.

#### CRM-SIG-2. The pre-call brief (task 2436)

**Gate.** AGENT-SAFE. **Tier** STANDARD. The card goes to the member only. Google and Outlook entries wait on CE-10, whose live flips are owner gates (`calendar_events_reminders.md` §8.3).

**The trigger.** A Calendar entry of the member starts in the next 60 minutes, and it matches a customer in one of two ways:

1. The entry holds a `crm_deal_id` or a `crm_contact_id`.
2. A guest address in `calendar_entry_attendees` equals the email of a CRM contact.

**Build.**

- **A new kind.** No code holds `meeting_prep_ready` today. Only `proactive_reach.md` §4.4 names it. This slice adds it to `REACH_CLASS` in `reach/classes.py` as `interrupt`. It also adds its row to the card catalogue of `my_day_feed.md` §5.1, which owns the catalogue.
- A My Day provider of the kind `meeting_prep_ready`. One entry gives one card. The why line is a template, for example "Call with Northwind at 15:00. 2 open deals, 1 open ticket."
- The body is the customer card of CRM-SIG-1, cut to the brief. It shows open deals, the last contact, open tickets, mail that waits for an answer, open tasks and the last meeting note.
- One short paragraph from a model is a text composition (`my_day_feed.md` MD-6c). It cites a source for each claim. It runs at most once for each entry, and it spends credits. With no credits, the card shows the template body only.
- When a Notes meeting links to the entry, the same paragraph goes into its `copilot_brief` through `set_brief` (`routes/notes/copilot_context.py`). So the live copilot reads the same brief.

**Done when.**

1. An entry at 15:00 has a guest who is a CRM contact. It gives one card at 14:00, and no card before 14:00.
2. An entry with no customer match gives no card.
3. The card holds only what the member can open, by the rules of CRM-SIG-1.
4. A cancelled entry clears its card.
5. The model paragraph runs once for each entry. A refresh reads the stored paragraph.
6. With no credits, the card shows the template body and no error.
7. `tests/unit/test_reach_plan.py` passes with the new kind in `REACH_CLASS`.

**Fence.** `tests/unit/test_crm_precall_brief.py` (planned), R8 for the guest match.

#### CRM-SIG-3. Deal risk: no sponsor, silent contact, stalled (task 2437)

**Gate.** AGENT-SAFE. **Tier** STANDARD. No migration. The sponsor roles are one CRM setting.

**The rules.** Code finds each reason, and no model does.

| Reason | It fires when |
|---|---|
| **Stalled** | The deal passed its stage limit (`deal_quiet`) or its close date (`deal_close_passed`). Both are built (MD-3e). CRM-M7 builds their actions |
| **No sponsor** | An open deal past the first stage of its pipeline has no linked contact with a sponsor role |
| **Silent contact** | The main contact (`is_primary`) or a sponsor contact of an open deal sent no mail, and the deal logged no call, meeting or note with that contact, for 14 days |

- **The sponsor roles.** The org names them in CRM settings. The working default is a role that holds "sponsor", "champion" or "decision maker", in any case.
- **The level.** One reason is Low, two reasons are Medium, and three reasons are High. A passed close date with one more reason is High too. These are working defaults.
- **The suggested step.** Each reason has one step from a fixed list. The steps are "Ask for an introduction to a sponsor", "Call the contact", "Set the next step" and "Move the close date". When a card has two reasons or more, `decide` picks the step to show first (a typed question on `tier-decide`). With `decide` off, the order of the list wins.
- **One card.** A new kind, `deal_at_risk`, folds `deal_quiet` and `deal_close_passed` into its reasons when they fire on one deal (`my_day_feed.md` §4.5). This slice adds its row to `my_day_feed.md` §5.5, which owns the catalogue. The lead sees it on the CRM-M7 delay.
- **The Reach class.** `deal_at_risk` goes into `REACH_CLASS` as `brief`. `deal_quiet` is `interrupt` there (`reach/classes.py:37`), so the fold could lower a class. It does not, because `reach_class` takes the strongest of the main kind and the folded kinds. A card that folds `deal_quiet` stays `interrupt`. A card with no folded `deal_quiet` is `brief`.
- **Mail that the reader cannot see.** The rule reads only the mailboxes that the reader may open. So a "silent" reason can be wrong for that reader, and the card says "in the mail you can see".
- **On the record.** The deal shows a risk chip with its reasons.

**Done when.**

1. A deal past its first stage with no sponsor contact gives one card. The reason is "No sponsor", and the step is "Ask for an introduction to a sponsor".
2. A sponsor contact with no activity for 15 days adds the reason "Sponsor silent for 15 days". A new inbound mail from that contact clears it at the next refresh.
3. A deal with three reasons shows the level High on one card, not three cards.
4. A reason never quotes or counts mail from a mailbox that the reader cannot open.
5. In a Mirror org, the rules read the roles that the sync wrote.
6. No read, card or chat answer gives a risk level for a person.
7. A test over `reach/classes.py` holds two facts. A `deal_at_risk` card that folds `deal_quiet` has the class `interrupt`. A `deal_at_risk` card with no fold has the class `brief`.

**Fence.** `tests/unit/test_crm_deal_risk.py` (planned), R8.

#### CRM-SIG-4. Renewal and churn watch (task 2438)

**Gate.** AGENT-SAFE. **Tier** STANDARD. The owner's answer to Q-SIG-1 **unblocks** it: where a renewal date lives (2026-11-08). Its ticket reason needs the task-to-CRM link of §14.3, which may need a migration (R1: the number is taken at build time).

**Build.**

- **A renewal.** With the recommendation of Q-SIG-1, a renewal is an open deal in a pipeline that the org marks as a renewal pipeline (CRM-M3, D166). Its close date is the renewal date.
- **The watch list.** Each renewal in the next 90 days, with its owner, its level and its reasons. It is a saved view of All deals (CRM-M5), and a chat question: "Which renewals are at risk?"
- **The reasons.** Code finds each one:
  - A thread with a contact of the company waits for our answer, or our mail waits for theirs. These are the facts of `needs_reply` and `no_answer`, through the Email read.
  - A ticket is open for more than 7 days. This reason needs E21 and the task-to-CRM link. Until then, the list says "Tickets: not connected".
  - A contact is silent (CRM-SIG-3).
  - No meeting with the company took place in 60 days.
  - Usage dropped. This reason counts only when the org names a usage source (Q-SIG-2).
- **The card.** `renewal_at_risk` goes to the owner 90, 60 and 30 days before the renewal, when the level is Medium or higher. Its Reach class is `brief`.

**Done when.**

1. A renewal in 80 days with a 10-day-old open ticket and an unanswered thread shows on the list. It has the level Medium, its owner and both reasons.
2. A renewal in 120 days is not on the list.
3. A renewal with no reason shows the level Low and gives no card.
4. With no usage source, the list says "Usage: not connected" and computes the other reasons.
5. With no task-to-CRM link, the list says "Tickets: not connected" and computes the other reasons.
6. A member of another org sees nothing (R5, R8).

**Fence.** `tests/unit/test_crm_churn_watch.py` (planned).

#### CRM-SIG-5. Competitor mentions and battle cards (task 2439)

**Gate.** AGENT-SAFE. **HIGH tier**, because a Knowledge page can quote mail, and mail is private (D-EM-4). **Unblocked** by the answer to Q-SIG-4, who reads a battle card (owner, 2026-11-08).

**Build.**

- **The competitors.** Each competitor is an entity in `kb_entities`, with its aliases. An admin adds the page type `competitor`, which `knowledge_curation.md` §6.1 allows. The CRM sweep of CRM-M13 may propose the list from notes.
- **The sweep.** One run for each org each night, off-peak, with a credit cap. It reads new call and meeting notes (`crm_activities`, and Notes summaries when Notes is live). It also reads new mail threads with CRM contacts. Code matches the aliases first. `decide` reads only a matched sentence, and confirms that it names the competitor. The sweep treats all text as untrusted data (#1444).
- **A mention.** Each confirmed mention becomes a fact on the competitor's entity, with its source, its deal and its date (`knowledge_curation.md` §10).
- **The battle card.** It is the Knowledge page of the competitor. Mira drafts or updates it through `propose_page` (KB-5a): what customers say, the objections, the deals won and lost against it, and the sources. A member publishes it.
- **The privacy rule.** A battle card quotes only a source that every reader of its space can open. A mention from a private mailbox is not on the page, and the page counts it nowhere. So the page shows no word, sender, subject or count from that mail. The owner of the mailbox sees a count of their own mentions on their own card, and can add a quote with one act.

**Done when.**

1. A test org has the competitor "Acme", and 6 call notes name it. After one sweep, the org has one draft page with 6 sources.
2. A mention from a private mailbox changes nothing on the page: no word, no source and no count. Its owner sees it in the count of their own mentions.
3. The page stays a draft until a member publishes it. No sweep publishes.
4. A note where `decide` rejects the match adds no mention.
5. The sweep runs at most once each day, and stops at its credit cap.

**Fence.** `tests/unit/test_crm_battle_cards.py` (planned), with a private-mailbox case.

#### CRM-SIG-6. Customer requests linked to the roadmap (task 2440)

**Gate.** AGENT-SAFE. **HIGH tier.** It may need a migration for a new ref kind and for the task-to-CRM link of §14.3 (R1: the number is taken at build time). It quotes customers across apps. The owner's answer to Q-SIG-3 **unblocks** it: what a request is (2026-11-08).

**Build.**

- **A request.** With the recommendation of Q-SIG-3, a request is a task of the type "Request" in one org project, "Customer requests". That is the queue shape of E21, on the one task store.
- **The classify step.** The nightly sweep reads new call notes and new tickets. `decide` puts each item into one class: question, feature request, defect or other (one typed question on `tier-decide`, D93). CRM-SIG-7 reuses this step.
- **The match.** A feature request matches an open request through the one search seam (D105), over the requests project. A match adds a mention. No match proposes a new request.
- **The card.** Each proposal is one card in "Needs your input" for the product lead. Nothing writes until the lead presses Add.
- **A mention.** It names its source (a call note or a ticket), its CRM company and a quote of 200 characters at most. The quote comes only from a source that every member of the requests project can open. The audit picks the store: a new kind of `pm_task_refs` (next free migration number at build time, R1), or the existing `url` kind. Today no task links to a CRM company (§14.3), so the company of a mention needs that link.
- **The answer.** The lead links a request to a Goal (D199) with a task link. Or the lead closes it as "Will not build", and a `pm_decisions` row keeps the reason.
- **The views.** "Requests by Goal" and "Requests with no answer". The lead's Home shows the count of requests with no Goal and no decision.
- **The loop back.** When a linked Goal closes, the owner of each company with a mention gets one card: "Northwind asked for this. It shipped." No message goes to the customer.

**Done when.**

1. 3 notes and 2 tickets ask for an export to Excel. One sweep proposes one request with 5 mentions, on one card.
2. Nothing writes before the lead presses Add.
3. A request linked to a Goal shows under that Goal. A request closed as "Will not build" has a `pm_decisions` row with the reason.
4. "Requests with no answer" lists each request with no Goal link and no decision.
5. No quote comes from a source that a member of the requests project cannot open.
6. A member of another org sees nothing (R5, R8).

**Fence.** `tests/unit/test_crm_feedback_requests.py` (planned), R8.

#### CRM-SIG-7. Repeated questions to an article or a fix task (task 2441)

**Gate.** AGENT-SAFE. **Tier** STANDARD.

**Build.**

- **The sources.** Tickets (E21) and the threads of a support shared mailbox with a `read` grant (task 733). Later, the team inbox joins (O20, task 2424, in the open PR 1999). Until E21 has a spec, the slice reads the support mailbox only, and the card names the sources that it read. The slice needs no task-to-CRM link and no migration. The classify step of CRM-SIG-6 marks the questions.
- **The cluster.** Questions of the last 30 days group through the one search seam. `decide` confirms that two questions ask the same thing. A group of 5 or more is a repeated question. Both numbers are working defaults.
- **Knowledge first.** When a published page answers the question, the card offers "Link the article in replies". When no page answers it, Mira drafts one through `propose_page` (KB-5a), from the replies that staff sent, and the card offers "Review the draft".
- **A defect.** When `decide` finds that the question comes from a product defect, the card also offers "Make a fix task". The task opens as a draft in a project that the lead picks.
- **The card.** One card for each cluster, to the support lead: a member with `manage` on the support mailbox, or the owner of the queue project. Its Reach class is `brief`. "Not now" stops the same cluster for 30 days.

**Done when.**

1. 6 threads of the support mailbox in 20 days ask how to reset a printer. They give one card, with a draft article from the staff replies. After E21, 6 such tickets give the same card.
2. 4 such threads give no card.
3. A cluster that a published page answers offers the link, and drafts nothing.
4. The draft stays a draft. A fix task writes only after the lead presses the button.
5. A ticket from a queue project that the lead cannot open never joins a cluster for that lead.

**Fence.** `tests/unit/test_support_question_clusters.py` (planned).

### 14.5 Order

CRM-SIG-1 comes first. Then CRM-SIG-2 and CRM-SIG-3 can go in parallel. CRM-SIG-4 follows CRM-SIG-3 and the answer to Q-SIG-1. CRM-SIG-5 follows CRM-SIG-1. CRM-SIG-6 and CRM-SIG-7 wait on E21 (task 2202). CRM-SIG-6 comes before CRM-SIG-7, because it builds the classify step.

### 14.6 Questions for the owner

The owner answered all four on 2026-11-08 and accepted each recommendation. The Recommendation column now holds the chosen answer.

| ID | Question | Recommendation | Blocks |
|---|---|---|---|
| **Q-SIG-1** | Where does a renewal date live? | **ANSWERED** (owner, 2026-11-08, accepted the recommendation). A deal in a renewal pipeline, with the close date as the renewal date (CRM-M3, D166). It needs no new column | CRM-SIG-4 |
| **Q-SIG-2** | Where does customer usage come from? The CRM holds no usage data today | **ANSWERED** (owner, 2026-11-08, accepted the recommendation). Ship v1 with no usage. Later, read one number for each company each month from a connection (`ai_studio.md` O12, O13) or a Studio aggregate (C2b) | The usage reason of CRM-SIG-4 |
| **Q-SIG-3** | Is a customer request a task in a "Customer requests" project? | **ANSWERED** (owner, 2026-11-08, accepted the recommendation). Yes. A request is a task in "Customer requests". It keeps the one task store, the E21 queue shape, and the words Goal, Epic and Task (D199) | CRM-SIG-6 |
| **Q-SIG-4** | Who reads a battle card? | **ANSWERED** (owner, 2026-11-08, accepted the recommendation). A "Sales" space that the sales group can read. Quotes come only from sources that every reader can open | CRM-SIG-5 |

**Working defaults.** These are not owner decisions. The slice audit may change them.

| ID | Default |
|---|---|
| W-SIG-1 | A pre-call card shows 60 minutes before the start. |
| W-SIG-2 | A contact is silent after 14 days. |
| W-SIG-3 | A sponsor role holds "sponsor", "champion" or "decision maker". |
| W-SIG-4 | One reason is Low, two are Medium, three are High. |
| W-SIG-5 | A repeated question is 5 or more in 30 days. |
| W-SIG-6 | A renewal card shows 90, 60 and 30 days before the renewal. |

### 14.7 Single owner

This section owns CRM-SIG. `my_day_feed.md` keeps the card frame and the judge, and `proactive_reach.md` keeps delivery. `knowledge_base.md` keeps `propose_page`, and E21 (task 2202) keeps the ticket queue. Those documents link here and add nothing.

## 15. Set up the CRM in a chat with Mira (CRM-SET, 2026-12-12)

The owner asked in chat on 2026-12-12 (task 6248). The owner approved this shape on the task on 2026-12-12: "Approve: spec it and start S1". The clickable sample and its captures are on task 6248.

### 15.1 The answer

A new member finds the CRM hard to start. So Mira sets it up in a conversation, in the one assistant dock. Mira asks one thing at a time and shows three cards. The member edits each card in place. One press creates the setup, and one press undoes it for 7 days.

The setup is not a wizard. It is a chat, so it reuses the one assistant (rule 10 of `workbench/control_plane/AGENTS.md`) and the CRM chat tools (CRM-M2). The CRM works without it. A member can always choose "I'll set it up myself".

### 15.2 The flow

1. **Mira asks one thing.** "What does your business sell, and to whom?" A link "New to CRMs? What a CRM does for you" explains the nouns of §3.
2. **Card "What I understood".** Each line is one fact, with its source: "from your message", or a file and a page (SET-3). A pencil edits a line. "That's right" goes on.
3. **Card "Your sales path".** It shows one or more pipelines. Each pipeline is a row of stage chips with a win chance. The member adds, removes or renames a chip. Mira asks a question only when she is unsure, such as "One path, or two?".
4. **Card "Ready to create".** It lists the pipelines, stages and fields that it will make. "Create my CRM" applies them as one change set (§15.4).
5. **The result.** The CRM page beside the dock shows the new board. The card shows "Undo this setup" and the date when Undo ends. Mira offers next steps: "Add my first lead", "Bring in my old customers" and "Add my products".

Later, the same chat does one thing at a time, such as "add a pipeline for AMC renewals". "Improve my setup" shows a change as before and after. Each change uses the same change set and the same Undo.

**Words.** Nothing is final. Every step can be undone. Nothing is red, and no score shows.

### 15.3 The seams it reuses

| Need | Seam | Gap that CRM-SET fills |
|---|---|---|
| Make a pipeline, stages, fields | `crm_create_pipeline`, `crm_edit_status` and `crm_edit_field` in `apps/agents/agent-crm/agents.py` | Each tool makes one change on its own card. SET-1a adds one tool that applies a whole plan on one card |
| A write waits for the member | `request_confirmation` (`acb_skills.ask_tools`) | None |
| Cards in the chat | `emit_generative_ui`, `genUITemplates.tsx` and `write_artifact.py` | SET-1b adds two templates |
| Undo | `crm_change_log` (migration 341), `log_change` and `@undoes` in `gateway/routes/crm/change_log.py` | No group Undo and no time limit. SET-1a adds a change set. The field studio writes no Change history row and has no Undo (`test_crm_change_history.py` lists its create route as PENDING). SET-1c adds a `field` area |
| Open the dock with a first message | `openAssistant` in `src/lib/shell/assistant.ts` | SET-2 adds the entry points |
| Files and Knowledge | Chat attachments (H-229, `read_attachment`) and `company_context.md` §16 | SET-3 cites a file and its page. Filing is not built (see the SET-3 build note) |
| Presets by industry | `building_blocks.md` §4.2, spec only | None in v1. Mira gets the stages from the chat. A preset file is a later slice |

CRM-SET adds no second assistant, no second Undo and no second card system.

### 15.4 The change set

- **The column.** Migration 783 (booked 2026-12-13, because main took 777) adds `crm_change_log.change_set_id uuid NULL`, with a partial index on `(organization_id, change_set_id)`. The migration is expand-only (R6). It also replaces `crm_change_log_guard_update`, so that an UPDATE cannot change `change_set_id`.
- **The apply.** A new route `POST /crm/setup/apply` in `routes/crm/setup.py` checks the whole plan first. Then it calls the `*_in` helpers (`create_pipeline_in`, `add_stage_in`, `set_stage_values_in`, `admin.create_status_in`) on one session. A context variable carries the set id to `log_change`, so each row carries the same `change_set_id`. A failure writes nothing. The chat tool `crm_apply_setup` shows one `request_confirmation` card, then calls the route.
- **The Undo.** `POST /crm/change-history/sets/{id}/undo` takes `lock_pipeline_creates`, locks the rows of the set, and calls the `@undoes` function of each area, newest first, in one transaction. One refusal undoes nothing, and the answer names the row. The route skips a row that is already undone. When every row is undone, it answers 409 `already_undone`. After 7 days it answers 410 `expired`. A test replaces its clock function, because the guard trigger refuses a change of `at`. When an open row outside the set names an entity of the set after the set time, it answers 409 `changed_since`.
- **The scope.** A change set belongs to one organization. FORCE ROW LEVEL SECURITY binds it at `get_db()` (R5). The tool and the routes need `CRM_SETUP_CHAT_ORGS`, `CRM_PIPELINES_ORGS`, `CRM_STAGE_EDIT_ORGS` and an admin. The orchestrator drops the tool for an org that is off the flag (`_tool_injection.py`).
- **Fields.** SET-1c adds them. It factors `create_field_in` out of `field_studio.create_field` and adds a `field` area. Its Undo deletes the definition when no record has a value in the field, and otherwise answers 409 `in_use`. A value group, a line of the conversion map or a web form question that names the field also gives 409 `in_use`. A plan with fields needs `CRM_FIELD_STUDIO_ORGS` too, because only the field studio edits a field later. A label that a field of the same record type has already is a 422.

### 15.5 The slices

| Slice | Task | Tier | What | Done when |
|---|---|---|---|---|
| **SET-1a** | 6263 | HIGH (migration 783) | The change set, `POST /crm/setup/apply`, `crm_apply_setup`, the set Undo and the flag. Pipelines and stages only | 1. One plan of 2 pipelines and 11 stages applies after one card. 2. Every row has one `change_set_id`. 3. A forced failure at the 10th change leaves no row and no stage. 4. The set Undo removes all of it, and a second Undo gives 409. 5. Day 8 gives 410 `expired`, and a later rename of a new stage gives 409 `changed_since`. 6. Another org gets 404 on the read and on the Undo (R5, R8). 7. With the flag off, the route gives 404 and no run offers the tool |
| **SET-1c** | 6267 | HIGH | Fields in a setup: `create_field_in`, a `field` area and its Undo | 1. A plan with 3 fields applies in the same set. 2. The set Undo deletes a field with no values. 3. A field with a value gives 409 `in_use`, and the set Undo changes nothing. 4. The field-create route leaves `PENDING` in `test_crm_change_history.py` |
| **SET-1b** | 6264 | STANDARD | The setup conversation and the cards `crm_setup_understood` and `crm_setup_path` | 1. A description gives the two cards. 2. An edit on a card changes the plan. 3. "Create my CRM" calls `crm_apply_setup` once. 4. The board beside the dock shows the result with no reload. 5. The result card shows "Undo this setup" and the end date |
| **SET-2** | 6265 | STANDARD | The start panel, the entry points and Next steps on CRM Home | 1. An empty CRM shows the panel, and "I'll set it up myself" closes it for good. 2. Each entry point opens the same setup thread. 3. Next steps cards are optional and show no score |
| **SET-3** | 6266 | STANDARD | Read an upload, cite its pages, and file it to Knowledge on a press | 1. A brochure line cites its page. 2. Nothing files before "Save it to Knowledge". 3. Mira never reads a file of the thread of another member |

**Fences.** `tests/unit/test_crm_setup_change_set.py` (SET-1a, R8), `tests/unit/test_genui_catalog_lockstep.py` (SET-1b) and `src/app/crm/__tests__/setupStart.test.tsx` (SET-2). SET-1a and SET-2 add their own test. The lockstep test exists today.

**Verify SET-1a and SET-1c with.**

```
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
timeout 900 uv run pytest tests/unit/test_crm_setup_change_set.py tests/unit/test_crm_change_history.py tests/unit/test_crm_ui_actions.py tests/unit/test_crm_agent.py tests/unit/test_crm_agent_write.py tests/unit/test_crm_pipelines_native.py tests/unit/test_crm_stage_edit.py tests/unit/test_pack_guards.py tests/unit/test_held_card_writes.py tests/unit/test_chat_parity.py -q
uv run ruff check apps/services/gateway/gateway/routes/crm apps/agents/agent-crm apps/services/orchestrator/orchestrator/_tool_injection.py
uv run python scripts/affected_tests.py --run
```

**SET-3 build, part 1 (task 6266, AGENT-SAFE build, OWNER-GATE flip).** Mira cites the file and the page of each fact. The change is in `apps/agents/agent-crm/instructions.md`. A Word file has no pages, so its source is the file name.

**Not built: "Save it to Knowledge" (done-when 2 holds, because nothing files).** Only the orchestrator holds `propose_page`, so the CRM assistant cannot file a page. The offer needs one of two things. CON-1 builds the filing card (`company_context.md` §16.3). Or a slice gives the CRM assistant `propose_page`, after KB-5b ships the Review view and `KNOWLEDGE_PROPOSALS` is on.

```
timeout 900 uv run pytest tests/unit/test_crm_setup_chat_cards.py tests/unit/test_read_attachment.py tests/unit/test_h227_thread_scope.py -q
cd workbench/control_plane && npx vitest run src/lib/crmSetupCards.test.ts src/components/genui/crmSetupCards.render.test.ts
```

**Status (2026-12-21).** SET-1a, SET-1b, SET-1c and SET-2 are merged (PRs 4572, 4588, 4589, 4594). `CRM_SETUP_CHAT_ORGS` is off.

**Rung.** CRM-SET is one rung. Its demo is SET-1b on production for one org: a member describes a business, and gets a CRM with Undo.

**Flag.** `CRM_SETUP_CHAT_ORGS`, default OFF. The flip waits until the owner sees the captures (D218). A dated flip task follows SET-1b (D265).

### 15.6 Order

SET-1a comes first, then SET-1b and SET-1c in parallel. Then SET-2 and SET-3 can go in parallel. Products from a price list and presets by industry are later slices.

### 15.7 Single owner

This section owns CRM-SET. CRM-M keeps the pipelines and the Change history. `navigation_shell.md` keeps the dock. `company_context.md` §16 keeps the filing of company content. `personalization.md` §18 keeps setup health, and it may later list the CRM setup as one setup item.
