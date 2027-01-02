"""CRM route package — the gateway `/crm` API (native CRM, Zoho's successor).

Spec: ``project-docs/specs/crm_app.md`` (WS-26a builds §3 + §4).

Same layout as ``routes/tasks`` and ``routes/notes``: ``core`` is the leaf and
the feature modules register their routes on the shared ``router`` as an import
side effect.

Unlike ``routes/workflows``, **import order here is NOT load-bearing**: every
path in this package is a literal per entity (``/crm/leads/{id}``, never
``/crm/{entity}/{id}``), so no route can shadow another and alphabetising this
list can never change which handler answers a request. ``records`` imports
``pipeline`` for the status-transition semantics, which is why Python loads
``pipeline`` first either way.

``import_zoho`` (the Zoho backfill + the shared Zoho→native mapping) and
``sync_zoho`` (the two-way sync engine and its ``POST /crm/sync/zoho``) are
WS-26b. ``broker_handlers`` is deliberately NOT imported here: it registers no
routes, and ``main.py`` calls its ``register_crm_broker_handlers()`` directly
at startup exactly the way it calls the tasks app's.

``deal_contacts.py`` is WS-26c's API addendum — the read/write surface for
``crm_deal_contacts``, which 26a created and only the convert path ever wrote
to.

``stage_metadata.py`` is WS-26f — ``POST /crm/import/zoho/stages``, the
pipeline repair that reads the tenant's real lane order out of Zoho's settings
API. It is a sibling of ``import_zoho`` rather than part of it because it
imports records nowhere: it rewrites native config, and its one deal-row write
(the ``closed_at`` proxy) deliberately bypasses ``core.update_row``.

``export.py`` is WS-26i-export — ``GET /crm/export/{entity}.csv``, the
filtered-list CSV export. Read-only, no migration, and the one WS-26i item that
touches the live Zoho tenant not at all. Its ``export/`` segment comes FIRST for
the shadowing reason above: ``/crm/leads/export.csv`` would sit under
``/crm/leads/{record_id}``.

``spreadsheet.py`` is DOC-6 (``chat_parity.md`` §DOC) — ``GET
/crm/export/workbook.xlsx``, the Excel file of one or more queries, in the
columns, groups and totals that the caller asks. It reads through the export
and module list reads, writes nothing, and the chat's ``make_document`` (spreadsheet)
calls it as the member.

``fields.py`` is WS-53 CRM-Q4 — ``GET /crm/fields/{entity}``, the field
definitions that the sync and the field studio write. Read only. Since CRM-C4a,
``?layout=1`` returns the sections, the system fields and the custom fields.

``field_studio.py`` is WS-53 CRM-C4a — the field studio of a Native CRM:
``POST``, ``PATCH`` and ``DELETE`` on ``/crm/fields/{entity}[/{key}]``, the
restore, ``PUT /crm/field-layout/{entity}`` and ``/crm/field-sections/{entity}``.
Admin only, behind ``CRM_FIELD_STUDIO_ORGS``, and 409 in Mirror mode. It also
holds the rules of the ``custom`` write path, which ``records.py`` calls.

``modules.py`` is WS-53 CRM-Q6b — ``GET /crm/modules`` and the read-only
record routes of each mirrored generic Zoho module (``crm_module_records``).
Its paths start with the literal ``modules/`` segment, so no route shadows it.
For an org on ``CRM_MODULE_FIND_ORGS`` (CRM-Q34-7), ``q`` on the record list
and on a module total finds across the module, through the one predicate of
``field_sql.find_where``.

``field_rules.py`` is WS-53 CRM-Q7a — ``GET``, ``POST`` and ``PATCH`` on
``/crm/field-rules``, the Field map of the mirror. Admin only, behind
``CRM_MIRROR``, and Mirror mode only. It writes ``crm_field_rules`` and never a
CRM record. The sync applies an approved rule.

``mapping_plans.py`` is WS-53 CRM-Q18-1 — ``GET`` and ``POST
/crm/mapping/plans`` and the approve and restore of a version (table
``crm_mapping_plans``). It has the guards of the Field map. Its ``commit`` is
the one approve, and ``field_rules.py`` calls it too.

``suggestions.py`` is WS-53 CRM-Q20-2 — ``GET /crm/mapping/suggestions`` and
the approve, the Undo and the dismiss of one slot. It has the guards of the
Field map, and it approves through ``mapping_plans.commit``.

``analysis.py`` is WS-53 CRM-Q32-10 — ``POST /crm/analysis/rerun`` and
``GET /crm/analysis/status``. An admin runs the steps of the end of a sync
run now, through ``crm_sync/scheduler.start_analysis``. It has the guards of
the Field map.

``reports.py`` is WS-26g — the four read-only ``/crm/reports/*`` blocks
(forecast by stage, funnel, win/loss, owner leaderboard) over
``crm_status_changes`` and ``crm_deals``. It writes nothing and adds no
migration; the weighted-₹ expression it shares with ``pipeline`` lives in
``core.WEIGHTED_SQL`` so there is exactly one copy of the formula.

``funnel.py`` is CRX rung 4c (task 6059, ``crm_complete.md`` §7) — ``GET
/crm/reports/funnel/v2`` and its ``/dropped``: how far the records of one
pipeline came, and where they dropped off. Read only. Its module docstring
holds the rules of the numbers. An org outside ``CRM_FUNNEL_ORGS`` gets 404.

``flow.py`` is CRX rung 5c (task 6113, ``crm_complete.md`` §7a) — ``GET
/crm/reports/flow`` and ``/crm/reports/cumulative``, with their ``/records``: the
flow chart and the cumulative flow. Read only. Its module docstring holds the
rules of the numbers. An org outside ``CRM_FLOW_ORGS`` gets 404.

``cohorts.py`` is CRX rung 5d (task 6126, ``crm_complete.md`` §7a) — ``GET
/crm/reports/cohorts`` and ``/crm/reports/sources``, each with its ``/records``:
the leads of each month, and the won money of each source. Read only. It counts
the records of ``funnel.py``. An org outside ``CRM_COHORTS_ORGS`` gets 404.

``company_map.py`` is MAP-3 (task 5812, ``proactive_agent.md`` §13.10) — ``GET
/crm/reports/company-map`` and its ``/records``: the sales stretch of the
Company map, from an enquiry to an order won, with its leaks and one split.
Read only. It counts the records of ``cohorts.py``. An org outside
``COMPANY_MAP_ORGS`` gets 404.

``saved_funnels.py`` is CRX rung 5e (``crm_complete.md`` §7a) — the rules of a
saved view of ``funnel``, for ``views.py``. It has no route. An org outside
``CRM_SAVED_FUNNELS_ORGS`` has no saved funnel.

``journey.py`` is CRX rung 5a (task 6105, ``crm_complete.md`` §7a) — ``GET
/crm/leads/{id}/journey`` and the one of a deal: the stages that one record went
through, with the time in each. Read only. Its module docstring holds the rules.
An org outside ``CRM_JOURNEY_STRIP_ORGS`` gets 404.

``settings.py`` is WS-53 CRM-T5 — ``GET`` and ``PATCH /crm/settings``, the
organization's CRM mode and its access rule, admin only. Its two helpers
register no routes: ``access.py`` holds the router dependency that ``core``
runs third, and ``seed.py`` holds the starting pipeline that the change to
Native mode writes.

``connection.py`` is WS-53 CRM-Z2 — ``GET /crm/connection``, the Zoho
connect (``POST /crm/connection/zoho/start`` and the callback
``GET /crm/oauth/zoho/callback``) and ``POST /crm/connection/disconnect``. Each
route is behind ``CRM_MIRROR``, default OFF. The credential lives in
``gateway/connections/store.py``, the only reader of the blob.

``pipelines.py`` is WS-53 CRM-Q1 and CRM-Q2 — ``GET /crm/pipelines``, the three
Native-mode writes on a pipeline and its stages, and ``GET /crm/source-profile``
(behind ``CRM_MIRROR``).

``sync.py`` is WS-53 CRM-Z5 — ``GET /crm/sync/status`` and ``POST /crm/sync/zoho``
(Sync now). Both are behind ``CRM_MIRROR``. The engine they start lives in
``gateway/crm_sync/``, which imports ``routes.crm.core``, so ``sync.py`` imports
it inside its handlers.

``views.py`` is WS-53 CRM-Q8 — ``GET``, ``POST``, ``PATCH`` and ``DELETE`` on
``/crm/views``, the saved views of the lists and boards (table ``crm_views``).
A view is not a CRM record, so the routes work in Mirror mode as well.

``aggregate.py`` is WS-53 CRM-C7 — ``GET /crm/aggregate`` and
``GET /crm/aggregate/stage-dwell``, the totals that an agent reads. Read only.
It builds its filters with ``records.list_query``, the one list builder.
``settings.py`` also holds ``GET /crm/mode``, the mode for any admitted member,
and ``PUT /crm/settings/labels`` (CRM-Z10g), the names of the core records in
a Native CRM, admin only.

``convert_mapping.py`` is WS-53 CRM-C6a — ``GET`` and ``PUT
/crm/conversion-mapping``, the lead-conversion mapping of a Native CRM (table
``crm_convert_mappings``). Admin only, behind ``CRM_FIELD_STUDIO_ORGS``, and
409 in Mirror mode. ``pipeline.convert_lead`` applies the map.

``cutover.py`` is WS-53 CRM-Z10a — ``GET /crm/cutover/preview``, what moves to
Metorite when the org leaves Zoho and what does not. Read only, with no source
call. Admin only, behind ``CRM_MIRROR``, and Mirror mode only. CRM-Z10b adds
the switch: ``POST /crm/cutover/start``, ``GET /crm/cutover/status`` and
``POST /crm/cutover``. Admin only, behind ``CRM_CUTOVER_ORGS``, and the admin
types ``SWITCH``.

``note_search.py`` is WS-53 CRM-Q27 — ``GET /crm/notes/search``, the notes
nearest to a query by meaning (table ``crm_note_vectors``). Read only. An org
outside ``CRM_NOTE_SEARCH_ORGS`` gets ``degraded`` with no embed call. Its
``notes/`` segment is a literal, and no other route uses it.

``catalogue.py`` is WS-53 CRM-Q31-1 — ``GET /crm/catalogue``, what each core
entity and each mirrored module is for, with its key fields and links. Read
only. The code rules live in ``crm_sync/catalogue.py``. An org outside
``CRM_CATALOGUE_ORGS`` gets 404 ``catalogue_off`` in each mode.

``questions.py`` is WS-53 CRM-Q32 — ``GET /crm/questions``, the open
questions of the CRM, and their answers. The guards of the Field map, and an
org outside ``CRM_QUESTIONS_ORGS`` gets 404 ``questions_off``. The kinds and
the order live in ``crm_sync/questions.py``, as pure functions.

``digests.py`` is WS-53 CRM-Q28 — ``GET /crm/digests``, the weekly digests
of the org. Read only. ``crm_sync/digest.py`` writes
the table, and only for an org on ``CRM_DIGEST_ORGS``.

``rules.py`` is WS-53 CRM-Q33 — ``/crm/rules``, the business rules of the org
and of each member (table ``crm_business_rules``), and the hold and the
confirm of a rule from the chat. An org outside ``CRM_ANSWER_FIRST_ORGS``
gets 404 ``rules_off``.

``products.py`` is WS-OPS OPM-1b — ``GET`` and ``POST /crm/products``, and the
``PATCH`` of the GST rate and the HSN code of one (``CRM_QUOTES_ORGS``), the
catalog product. The product is a Studio object of the system package
``crm``, read and written through ``gateway/studio``. An org outside
``CRM_PRODUCTS_ORGS`` gets 404.

``product_pictures.py`` is OI-6b-5a (task 7496) — ``PUT``, ``GET`` and ``DELETE
/crm/products/{id}/picture``, one small picture of a product (``CRM_QUOTES_ORGS``).

``prices.py`` is CRX rung 10f-1 (task 6199) — ``/crm/prices``, the price of a
catalog product in a currency from a day, and the import of a price list. A
price is a Studio object of the system package ``crm``. A started price is never
written. An org outside ``CRM_PRODUCTS_ORGS`` or ``CRM_PRICES_ORGS`` gets 404.

``quotes.py`` is CRX rung 10g-1 (task 7089) — ``/crm/deals/{id}/quotes`` and
``/crm/quotes/{id}``, the quotes of a deal (migration 905, ``crm_quotes`` and
``crm_quote_lines``). ``quote_money.py`` is its money rule. ``quote_document.py`` makes
the page of ``POST /crm/quotes/{id}/pdf`` (10g-3, migration 916). An org outside
``CRM_QUOTES_ORGS``, ``CRM_PRICES_ORGS`` or ``CRM_PRODUCTS_ORGS`` gets 404.

``quote_templates.py`` is CRX rung 10j-4 (task 7564) — ``/crm/quote-templates``, the lines and
the terms that a company uses again (migration 943). It has the gates of the quotes.

``price_lists.py`` is CRX rung 10k-1 (task 7581) — ``/crm/price-lists`` and
``/crm/price-rules``, a price by list, product, quantity and dates. ``price_pick.py`` is its
pure rule. An org outside ``CRM_PRICE_LISTS_ORGS``, or with the quotes off, gets 404.

``own_modules.py`` is CRX-1a (task 2734) — ``POST /crm/modules`` and ``POST
/crm/modules/{module}/records``, the modules that a company makes. A module is
a Studio object of the system package ``crm``. ``modules.py`` asks it first for
a name that starts with ``m_``. An org outside ``CRM_MODULES_ORGS`` gets 404.

``value_groups.py`` is CRX rung 2b (task 6056) — ``/crm/value-groups``, the
groups of the values of a field, and the readers that count them (tables
``crm_value_groups`` and ``crm_value_group_members``). An org outside
``CRM_VALUE_GROUPS_ORGS`` gets 404.

``imports.py`` is CRX rung 6a (task 2735) — ``/crm/imports``, the import of a CSV
or an Excel file, with Undo (migration 716, ``crm_import_runs`` and
``crm_import_rows``). ``import_plan.py`` is its pure half. An org outside
``CRM_IMPORT_ORGS`` gets 404.

``bulk_edit.py`` is CRX rung 6c (task 6130) — ``/crm/bulk``, one change of many
records, with Undo. It uses the runs, the job and the Undo of ``imports.py``. An
org outside ``CRM_BULK_EDIT_ORGS`` gets 404.

``tags.py`` is CRX rung 6e (task 6132) — ``/crm/tags``, the tags of the records
(migration 740). An org outside ``CRM_TAGS_ORGS`` gets 404.

``lead_points.py`` is CRX rung 10c (task 6190) — ``/crm/lead-points``, and the sort
``best_first`` of the Leads list: points by code from five facts of a lead. An org
outside ``CRM_LEAD_POINTS_ORGS`` gets 404, and ``best_first`` is a 422 as before.

``recycle.py`` is CRX rung 6d (task 6114) — ``/crm/recycle``, the Recycle bin: each
deleted record for 30 days (migration 727, ``crm_deleted_records``). An org outside
``CRM_RECYCLE_BIN_ORGS`` gets 404, and its deletes keep nothing. After the 30 days, a
merge leaves its two ids in one more table (migration 914, BRAIN-12b).

``targets.py`` is CRX rung 9c (task 6151) — ``/crm/targets``, a won amount for a
month or a quarter, for the company or one owner (migration 774, ``crm_targets``).
A CRM admin sets one, and each member reads the company line and their own. An
org outside ``CRM_TARGETS_ORGS`` gets 404.

``merge.py`` is CRX rung 6b (task 6131) — ``/crm/duplicates/{entity}`` and
``/crm/{entity}/{id}/merge``: the likely duplicates, and the merge of two, with Undo.
The record that goes is in the Recycle bin. An org outside ``CRM_MERGE_ORGS`` gets 404.
``task_links.py`` is CRX rung 8a (task 6141) — ``GET /crm/{entity}/{id}/tasks``, the
tasks that name a record. The link itself is a row of ``pm_task_refs``, and
``routes/projects/refs.py`` writes it. An org outside ``CRM_TASK_LINKS_ORGS`` gets
404.

``form_module.py`` is WF-2c (task 5896): a module of the company as the place
of a form's answers. It adds no route. It is one ``TargetSource`` of
``gateway/form_targets.py``.

``forms.py`` is CRM-FORMS S2 (task 4936, ``crm_conversational.md`` CRM-M10)
— the web forms of a Native CRM: the list, the targets, the draft and its
PATCH, publish, pause, close, the token rotate, the soft delete and the
submissions (tables ``crm_forms`` and ``crm_form_submissions``).
``form_targets.py`` registers the ``lead`` and ``deal`` targets in
``gateway/form_targets.py``. An org outside ``CRM_FORMS_ORGS`` gets 404.

``public_form.py`` is CRM-FORMS S3 (task 4937): the handler of the door kind
``crm_form`` in ``gateway/public_door.py``, for the hosted page and its
submit. It registers on import and adds no ``/crm`` route. ``form_page.py``
is the one renderer, for the page and the member preview. ``form_lead.py``
is the ``create`` of the ``lead`` target.

``form_embed.py`` is CRM-FORMS S6 (task 4939): ``GET /crm/forms/{id}/embed``
and ``GET /crm/forms/{id}/qr.svg``, the codes, the links and the QR images
of a live or paused form. It loads the form through ``forms._load`` and runs
no SQL of its own.

``home.py`` is AH-4 (task 5135, ``navigation_shell.md`` §4.6.9a) — ``GET
/crm/home``, the one read of the CRM Home. Read only. It answers 404 while
``APP_HOME_ORGS`` does not hold the org. It reuses the pipeline report, the
board lanes, the list builder and the My Day reads, so each number equals the
page that it links to.

``form_preview.py`` is CRM-FORMS S3 and WF-1a (tasks 4937 and 5891): ``GET
/crm/forms/{id}/preview`` and ``POST /crm/forms/preview``, the page of a saved
form and of edits that are not saved. Both only read.

``form_routing.py`` is CRM-FORMS WF-2b (task 5895): the rules that pick the
pipeline, the stage and the owner of an answer. It has no route.

``form_test.py`` is CRM-M10-UX-4 (task 5014): ``POST /crm/forms/{id}/test``,
the test submit of a CRM admin. It runs the one write of a post in a
savepoint, answers what it did, and rolls the savepoint back.

``form_again.py`` is CRM-M10-UX-1b2 (task 5568): ``POST
/crm/forms/{id}/submissions/{submission_id}/retry``, the try of a CRM admin on a
failed form answer.

``form_new_module.py`` is CRM-FORMS WF-2d (task 5897): ``POST
/crm/forms/{id}/module``. It makes a module from the questions of a form and
sends the answers of the form to it, in one transaction.

``form_pictures.py`` is CRM-FORMS WF-4 LP-3 (task 5900): ``POST
/crm/forms/pictures``, and the one reader and writer of ``crm_form_pictures``.

``form_versions.py`` is CRM-FORMS WF-3c (task 6092): the draft of a live form,
its Update and its old versions (``crm_forms.pending`` and the table
``crm_form_versions``). An org outside ``CRM_FORM_DRAFT_ORGS`` gets 404.

``assign.py`` is CRX rung 10b (task 6195) — ``/crm/lead-assign``, the rules that
give a new lead its owner, and ``pick_owner``, the one pick of a typed, chat, mail
and form lead (migration 760). An org outside ``CRM_LEAD_ASSIGN_ORGS`` gets 404.

``form_consent.py`` is CRM-FORMS S4 (task 1439): the one home of the consent
wording, each version word for word. ``public_form.py`` makes each row of
``crm_consents``. A merge of two records (``merge.py``) points a row at the one that stays.

``places.py`` is CRX rung 11a (task 6240) — ``GET /crm/places/lookup``, and
the one writer, reader and filter of the place of a lead, a contact and a
company (migration 782). The lookup files are ``gateway/places_data``. An org
outside ``CRM_PLACES_ORGS`` gets 404, and each other answer is as before.

``map_points.py`` is CRX rung 11d (task 6243) — ``GET /crm/map/{leads,deals,contacts,
organizations}``. It gives the points of the filtered list, from ``records.list_query``,
or bubbles past 20,000 points. An org outside ``CRM_MAP_ORGS`` (and ``CRM_PLACES_ORGS``)
gets 404.

``form_erase.py`` is CRM-M10-UX-7b (task 5017): ``DELETE
/crm/forms/{id}/submissions/{id}``. A CRM admin deletes one submission, with
its consent rows and its mail row, and one Change history row records it.
It is the one module that deletes a consent row.

``change_log.py`` is WS-CRM CRM-M1 — ``GET /crm/change-history`` and
``POST /crm/change-history/{id}/undo`` (table ``crm_change_log``), and
``log_change``, the one writer of a Change history row. Each feature module
registers the Undo of its own areas there. CRM-SET SET-1a (task 6263) adds the
change set (migration 783) and ``POST /crm/change-history/sets/{id}/undo``.

``setup.py`` is CRM-SET SET-1a (task 6263): ``POST /crm/setup/apply``. It makes
the pipelines and stages of one plan as one change set, through the helpers of
``pipelines.py``. An org outside ``CRM_SETUP_CHAT_ORGS`` gets 404.
"""

from gateway.routes.crm import activities as _activities  # noqa: F401
from gateway.routes.crm import admin as _admin  # noqa: F401
from gateway.routes.crm import aggregate as _aggregate  # noqa: F401
from gateway.routes.crm import analysis as _analysis  # noqa: F401
from gateway.routes.crm import assign as _assign  # noqa: F401
from gateway.routes.crm import bulk_edit as _bulk_edit  # noqa: F401
from gateway.routes.crm import catalogue as _catalogue  # noqa: F401
from gateway.routes.crm import change_log as _change_log  # noqa: F401
from gateway.routes.crm import cohorts as _cohorts  # noqa: F401
from gateway.routes.crm import company_map as _company_map  # noqa: F401
from gateway.routes.crm import connection as _connection  # noqa: F401
from gateway.routes.crm import convert_mapping as _convert_mapping  # noqa: F401
from gateway.routes.crm import cutover as _cutover  # noqa: F401
from gateway.routes.crm import deal_contacts as _deal_contacts  # noqa: F401
from gateway.routes.crm import digests as _digests  # noqa: F401
from gateway.routes.crm import export as _export  # noqa: F401
from gateway.routes.crm import field_rules as _field_rules  # noqa: F401
from gateway.routes.crm import field_studio as _field_studio  # noqa: F401
from gateway.routes.crm import fields as _fields  # noqa: F401
from gateway.routes.crm import flow as _flow  # noqa: F401
from gateway.routes.crm import form_again as _form_again  # noqa: F401
from gateway.routes.crm import form_embed as _form_embed  # noqa: F401
from gateway.routes.crm import form_erase as _form_erase  # noqa: F401
from gateway.routes.crm import form_new_module as _form_new_module  # noqa: F401
from gateway.routes.crm import form_pictures as _form_pictures  # noqa: F401
from gateway.routes.crm import form_preview as _form_preview  # noqa: F401
from gateway.routes.crm import form_test as _form_test  # noqa: F401
from gateway.routes.crm import form_versions as _form_versions  # noqa: F401
from gateway.routes.crm import forms as _forms  # noqa: F401
from gateway.routes.crm import funnel as _funnel  # noqa: F401
from gateway.routes.crm import home as _home  # noqa: F401
from gateway.routes.crm import import_zoho as _import_zoho  # noqa: F401
from gateway.routes.crm import imports as _imports  # noqa: F401
from gateway.routes.crm import journey as _journey  # noqa: F401
from gateway.routes.crm import lead_points as _lead_points  # noqa: F401
from gateway.routes.crm import map_points as _map_points  # noqa: F401
from gateway.routes.crm import mapping_plans as _mapping_plans  # noqa: F401
from gateway.routes.crm import merge as _merge  # noqa: F401
from gateway.routes.crm import modules as _modules  # noqa: F401
from gateway.routes.crm import note_search as _note_search  # noqa: F401
from gateway.routes.crm import own_modules as _own_modules  # noqa: F401
from gateway.routes.crm import package_fields as _package_fields  # noqa: F401
from gateway.routes.crm import pipeline as _pipeline  # noqa: F401
from gateway.routes.crm import pipelines as _pipelines  # noqa: F401
from gateway.routes.crm import places as _places  # noqa: F401
from gateway.routes.crm import price_lists as _price_lists  # noqa: F401
from gateway.routes.crm import prices as _prices  # noqa: F401
from gateway.routes.crm import product_pictures as _product_pictures  # noqa: F401
from gateway.routes.crm import products as _products  # noqa: F401
from gateway.routes.crm import public_form as _public_form  # noqa: F401
from gateway.routes.crm import questions as _questions  # noqa: F401
from gateway.routes.crm import quote_templates as _quote_templates  # noqa: F401
from gateway.routes.crm import quotes as _quotes  # noqa: F401
from gateway.routes.crm import records as _records  # noqa: F401
from gateway.routes.crm import recycle as _recycle  # noqa: F401
from gateway.routes.crm import reports as _reports  # noqa: F401
from gateway.routes.crm import rules as _rules  # noqa: F401
from gateway.routes.crm import settings as _settings  # noqa: F401
from gateway.routes.crm import setup as _setup  # noqa: F401
from gateway.routes.crm import spreadsheet as _spreadsheet  # noqa: F401
from gateway.routes.crm import stage_metadata as _stage_metadata  # noqa: F401
from gateway.routes.crm import suggestions as _suggestions  # noqa: F401
from gateway.routes.crm import sync as _sync  # noqa: F401
from gateway.routes.crm import sync_zoho as _sync_zoho  # noqa: F401
from gateway.routes.crm import tags as _tags  # noqa: F401
from gateway.routes.crm import targets as _targets  # noqa: F401
from gateway.routes.crm import task_links as _task_links  # noqa: F401
from gateway.routes.crm import terms as _terms  # noqa: F401
from gateway.routes.crm import value_groups as _value_groups  # noqa: F401
from gateway.routes.crm import verified_queries as _verified_queries  # noqa: F401
from gateway.routes.crm import views as _views  # noqa: F401
from gateway.routes.crm.core import router

__all__ = ["router"]
