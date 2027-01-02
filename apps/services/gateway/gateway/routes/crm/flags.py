"""The CRM kill switch (WS-53 CRM-0).

Spec: ``project-docs/specs/crm_platform.md``, the CRM-0 row.

This module is the ONE reader of the two settings below. Nothing else in the
gateway reads them.

* ``CRM_ENABLED`` — the kill switch, default OFF.
* ``CRM_ORGS`` — the organization ids that may reach ``/crm``, with a comma
  between ids. ``*`` allows each organization with a bound tenant. An empty
  list allows no organization.
* ``CRM_MIRROR`` — the kill switch of the Zoho connection routes (WS-53
  CRM-Z2), default OFF. :func:`require_crm_mirror` is their dependency. It
  adds to ``CRM_ENABLED`` and never replaces it.
* ``CRM_MIRROR_ORGS`` — the organization ids that may use the Zoho mirror (WS-53
  CRM-L2). The grammar is the one of ``CRM_ORGS``: ids with a comma between
  them, or ``*``. An empty list allows no organization, so the mirror fails
  closed. Since the CRM is live for each organization, this list keeps the
  Zoho mirror to the organizations that the owner names.
* ``CRM_FIELD_STUDIO_ORGS`` — the organization ids that may use the field
  studio of a Native CRM (WS-53 CRM-C4a). The grammar is the one of
  ``CRM_ORGS``. An empty list allows no organization, so each studio route
  answers 404. :func:`require_field_studio` is their dependency.
* ``CRM_PIPELINES_ORGS`` — the organization ids whose admins may create a
  deal pipeline (WS-CRM CRM-M3a, ``crm_conversational.md`` §8 CRM-M3). The
  grammar is the one of ``CRM_ORGS``. An empty list allows no organization:
  ``POST /crm/pipelines`` and its preview answer 404, ``GET /crm/mode``
  leaves out ``pipeline_create``, and the chat run drops
  ``crm_create_pipeline``. :func:`pipelines_allowed` is the one check, and
  :func:`require_crm_pipelines` is the dependency. A name in the list spends
  nothing, so its flip is gate ``enforcement-flip``.
* ``CRM_STAGE_EDIT_ORGS`` — the organization ids whose admins edit the stages
  of each deal pipeline (WS-CRM CRM-M3c, task 2042,
  ``crm_conversational.md`` §8). The grammar is the one of ``CRM_ORGS``. An
  empty list allows no organization: ``GET /crm/mode`` leaves out
  ``stage_edit``, the order route answers 404, and the older stage routes
  answer as before. :func:`stage_edit_allowed` is the one check, and it needs
  :func:`pipelines_allowed` too. :func:`require_crm_stage_edit` is the
  dependency. A name in the list spends nothing, so its flip is gate
  ``enforcement-flip``. Fence: ``tests/unit/test_crm_stage_edit.py``.
* ``CRM_SETUP_CHAT_ORGS`` — the organization ids whose admins set up the CRM
  in a chat with Mira (CRM-SET SET-1a, task 6263, ``crm_conversational.md``
  §15). The grammar is the one of ``CRM_ORGS``. An empty list allows no
  organization: ``POST /crm/setup/apply`` and
  ``POST /crm/change-history/sets/{id}/undo`` answer 404, the read of a
  change set answers 404, and the chat run drops ``crm_apply_setup``.
  :func:`setup_chat_allowed` is the one check, and it needs
  :func:`stage_edit_allowed` too. :func:`require_crm_setup_chat` is the
  dependency. A name in the list spends nothing, so its flip is gate
  ``enforcement-flip``. Fence: ``tests/unit/test_crm_setup_change_set.py``.
* ``CRM_PRODUCTS_ORGS`` — the organization ids that get the catalog product
  (WS-OPS OPM-1b, task 4609, ``operations_apps.md`` §5.1). The grammar is
  the one of ``CRM_ORGS``. An empty list allows no organization:
  ``GET /crm/products`` and ``POST /crm/products`` answer 404, and no
  ``apps`` row of the system package ``crm`` is made. :func:`products_allowed`
  is the one check. A name in the list spends nothing, so its flip is gate
  ``enforcement-flip``. Fences: ``tests/unit/test_crm_product_owner.py``,
  ``tests/unit/test_crm_product_r8.py``.
* ``CRM_MODULES_ORGS`` — the organization ids that may make CRM modules of
  their own (CRX-1a, task 2734, ``crm_conversational.md`` CRM-M10). The
  grammar is the one of ``CRM_ORGS``. An empty list allows no organization:
  ``POST /crm/modules`` and each path of a module of the org answer 404, and
  ``GET /crm/modules`` lists the mirrored modules only. The stored modules
  stay. :func:`modules_allowed` is the one check. A name in the list spends
  nothing, so its flip is gate ``enforcement-flip``. Fence:
  ``tests/unit/test_crm_own_modules_r8.py``.
* ``CRM_JOURNEY_LOG_ORGS`` — the organization ids that write the journey log
  (CRX rung 4a, task 6058, ``crm_complete.md`` §7). The grammar is the one of
  ``CRM_ORGS``. An empty list allows no organization: a new lead or deal
  writes no ``entered`` row, and a move writes the columns of before. The
  readers need no flag. :func:`journey_log_allowed` is the one check. ⚠️ Flip
  it only after the release serves on every box (R6). A name in the list
  spends nothing, so its flip is gate ``enforcement-flip``. Fence:
  ``tests/unit/test_crm_journey_log_r8.py``.
* ``CRM_FUNNEL_ORGS`` — the organization ids that get the funnel of drop-offs
  (CRX rung 4c, task 6059, ``crm_complete.md`` §7). The grammar is the one of
  ``CRM_ORGS``. An empty list allows no organization:
  ``GET /crm/reports/funnel/v2`` and its ``/dropped`` answer 404, and
  ``GET /crm/mode`` leaves out ``funnel``. :func:`funnel_allowed` is the one
  check. A name in the list spends nothing, so its flip is gate
  ``enforcement-flip``. Fence: ``tests/unit/test_crm_funnel_v2_r8.py``.
* ``CRM_FLOW_ORGS`` — the organization ids that get the flow chart and the
  cumulative flow (CRX rung 5c, task 6113, ``crm_complete.md`` §7a). The grammar
  is the one of ``CRM_ORGS``. It acts only where ``CRM_FUNNEL_ORGS`` names the
  org too, because the charts stand under the funnel. An empty list allows no
  organization: ``GET /crm/reports/flow``, ``/crm/reports/cumulative`` and their
  ``/records`` answer 404, and ``GET /crm/mode`` leaves out ``flow``.
  :func:`flow_allowed` is the one check. A name in the list spends nothing, so
  its flip is gate ``enforcement-flip``. Fence:
  ``tests/unit/test_crm_flow_r8.py``.
* ``CRM_COHORTS_ORGS`` — the organization ids that get "Leads by month" and
  "Which source pays" (CRX rung 5d, task 6126, ``crm_complete.md`` §7a). The
  grammar is the one of ``CRM_ORGS``, and an org needs ``CRM_FUNNEL_ORGS`` too.
  An empty list allows no organization: ``GET /crm/reports/cohorts``,
  ``/sources`` and their ``/records`` answer 404, and ``GET /crm/mode`` leaves
  out ``cohorts``. :func:`cohorts_allowed` is the one check. A name in the list
  spends nothing, so its flip is gate ``enforcement-flip``. Fence:
  ``tests/unit/test_crm_cohorts_r8.py``.
* ``COMPANY_MAP_ORGS`` — the organization ids that get the sales stretch of the
  Company map (MAP-2 and MAP-3, tasks 5811 and 5812, ``proactive_agent.md``
  §13.10). The grammar is the one of ``CRM_ORGS``. It needs no other report
  flag, because the map reads its own records route. An empty list allows no
  organization: ``GET /crm/reports/company-map`` and its ``/records`` answer
  404, and the page says that the map is not on. :func:`company_map_allowed`
  is the one check. A name in the list spends nothing, so its flip is gate
  ``enforcement-flip``. Fence: ``tests/unit/test_crm_company_map_r8.py``.
* ``CRM_JOURNEY_STRIP_ORGS`` — the organization ids that get the journey strip
  of a lead and of a deal (CRX rung 5a, task 6105, ``crm_complete.md`` §7a). The
  grammar is the one of ``CRM_ORGS``. An empty list allows no organization:
  ``GET /crm/leads/{id}/journey`` and the one of a deal answer 404, a timeline
  holds no journey, and ``GET /crm/mode`` leaves out ``journey``.
  :func:`journey_strip_allowed` is the one check. A name in the list spends
  nothing, so its flip is gate ``enforcement-flip``. Fence:
  ``tests/unit/test_crm_journey_strip_r8.py``.
* ``CRM_MEETINGS_ORGS`` — the organization ids whose timeline of a deal and of a
  contact holds the meetings of the Calendar (CRX rung 8c, task 6175,
  ``crm_complete.md`` §14). The grammar is the one of ``CRM_ORGS``. An empty
  list allows no organization, and the answer of a timeline is then the one of
  before, byte for byte. :func:`meetings_allowed` is the one check. The read
  spends nothing, so its flip is gate ``enforcement-flip``. Fence:
  ``tests/unit/test_crm_meetings_r8.py``.
* ``CRM_STAGE_TIME_ORGS`` — the organization ids that get the time in a stage
  from recorded stays (CRX rung 5b, task 6112, ``crm_complete.md`` §7a). The
  grammar is the one of ``CRM_ORGS``. An empty list allows no organization:
  ``GET /crm/aggregate/stage-dwell`` with ``entity`` or ``pipeline_id`` answers
  404, a journey holds no usual time, and ``GET /crm/mode`` leaves out
  ``stage_time``. :func:`stage_time_allowed` is the one check. A name in the list
  spends nothing, so its flip is gate ``enforcement-flip``. Fence:
  ``tests/unit/test_crm_stage_time_r8.py``.
* ``CRM_VALUE_GROUPS_ORGS`` — the organization ids that group the values of a
  CRM field (CRX rung 2b, task 6056, ``crm_complete.md`` §5). The grammar is
  the one of ``CRM_ORGS``. An empty list allows no organization: each
  ``/crm/value-groups`` path answers 404, the stored groups stay, and no list,
  total or chat reads one. :func:`value_groups_allowed` is the one check. A
  name in the list spends nothing, so its flip is gate ``enforcement-flip``.
  Fence: ``tests/unit/test_crm_value_groups_r8.py``.
* ``CRM_BULK_EDIT_ORGS`` — the organization ids whose CRM admins may change many
  records at once (CRX rung 6c, task 6130, ``crm_complete.md`` §12). The grammar
  is the one of ``CRM_ORGS``. An empty list allows no organization: each
  ``/crm/bulk`` path answers 404, ``GET /crm/mode`` leaves out ``bulk``, no list
  shows a checkbox, and a run pauses. :func:`bulk_edit_allowed` is the one
  check. A name in the list spends nothing, so its flip is gate
  ``enforcement-flip``. Fence: ``tests/unit/test_crm_bulk_edit_r8.py``.
* ``CRM_TAGS_ORGS`` — the organization ids whose members may tag the records of
  their CRM (CRX rung 6e, task 6132, ``crm_complete.md`` §12). The grammar is
  the one of ``CRM_ORGS``. An empty list allows no organization: each
  ``/crm/tags`` path answers 404, ``GET /crm/mode`` leaves out ``tags``, and a
  list refuses a tag filter. :func:`tags_allowed` is the one check. A name in
  the list spends nothing, so its flip is gate ``enforcement-flip``. Fence:
  ``tests/unit/test_crm_tags_r8.py``.
* ``CRM_IMPORT_ORGS`` — the organization ids whose admins may import a CSV or an
  Excel file (CRX rung 6a, task 2735, ``crm_complete.md`` §12). The grammar is
  the one of ``CRM_ORGS``. An empty list allows no organization: each
  ``/crm/imports`` path answers 404, ``GET /crm/mode`` leaves out ``imports``,
  and an import that runs pauses. :func:`import_allowed` is the one check. A
  name in the list spends nothing, so its flip is gate ``enforcement-flip``.
  Fence: ``tests/unit/test_crm_imports_r8.py``.
* ``CRM_LEAD_POINTS_ORGS`` — the organization ids whose members sort the Leads list
  by "Best first" and read the points of each lead (CRX rung 10c, task 6190,
  ``crm_complete.md`` 10c). The grammar is the one of ``CRM_ORGS``. An empty list
  allows no organization: ``best_first`` is a 422 like any unknown sort key, a lead
  has no ``lead_points``, each ``/crm/lead-points`` path answers 404, and
  ``GET /crm/mode`` leaves out ``lead_points``. :func:`lead_points_allowed` is the
  one check. A name in the list spends nothing, so its flip is gate
  ``enforcement-flip``. Fence: ``tests/unit/test_crm_lead_points.py``.
* ``CRM_MAP_ORGS`` — the organization ids that get the Map layout of the four
  lists (CRX rung 11d, task 6243, ``crm_complete.md`` §18). The grammar is the one
  of ``CRM_ORGS``. It acts only where ``CRM_PLACES_ORGS`` names the org too,
  because a map needs places. An empty list allows no organization:
  ``GET /crm/map/{entity}`` answers 404, and ``GET /crm/mode`` leaves out
  ``map``. :func:`map_allowed` is the one check. A name in the list spends
  nothing, so its flip is gate ``enforcement-flip``. Fence:
  ``tests/unit/test_crm_map_points_r8.py``.
* ``CRM_PRICES_ORGS`` — the organization ids whose members read and change the
  prices of the catalog products (CRX rung 10f-1, task 6199, ``crm_complete.md``
  10f). The grammar is the one of ``CRM_ORGS``. An empty list allows no
  organization: each ``/crm/prices`` path answers 404, and ``GET /crm/mode``
  leaves out ``prices``. :func:`prices_allowed` is the one check. A name in the
  list spends nothing, so its flip is gate ``enforcement-flip``. Fence:
  ``tests/unit/test_crm_prices_r8.py``.
* ``CRM_PRICE_LISTS_ORGS`` — the organization ids with price lists: a price by
  list, product, quantity and dates (CRX rung 10k-1, task 7581, ``crm_complete.md``
  §16). The grammar is the one of ``CRM_ORGS``. It acts only where the quotes are on
  too. An empty list allows no organization: each ``/crm/price-lists`` and
  ``/crm/price-rules`` path answers 404, and ``GET /crm/mode`` leaves out
  ``price_lists``. The stored lists stay. :func:`price_lists_allowed` is the one
  check. Its flip is gate ``enforcement-flip``. Fence:
  ``tests/unit/test_crm_price_lists_r8.py``.
* ``CRM_QUOTES_ORGS`` — the organization ids whose members make a quote on a deal
  (CRX rung 10g-1, task 7089, ``crm_complete.md`` 10g). The grammar is the one of
  ``CRM_ORGS``. It acts only where the prices and the products are on too, because a
  line takes its price from there. An empty list allows no organization: each quote
  path answers 404, and ``GET /crm/mode`` leaves out ``quotes``. The stored rows
  stay. It also opens the GST rate and the HSN code of a product (10f-3, task 7511). :func:`quotes_allowed` is the one check. Its flip is gate
  ``enforcement-flip``. Fence: ``tests/unit/test_crm_quotes_r8.py``.
* ``CRM_RECYCLE_BIN_ORGS`` — the organization ids with a Recycle bin of the CRM
  (CRX rung 6d, task 6114, ``crm_complete.md`` §12). The grammar is the one of
  ``CRM_ORGS``. An empty list allows no organization: a delete keeps nothing, each
  ``/crm/recycle`` path answers 404, and ``GET /crm/mode`` leaves out ``recycle``.
  The daily clean-up still runs. :func:`recycle_bin_allowed` is the one check. A
  name in the list spends nothing, so its flip is gate ``enforcement-flip``.
  Fence: ``tests/unit/test_crm_recycle_r8.py``.
* ``CRM_TARGETS_ORGS`` — the organization ids whose CRM admins set a won amount
  for a month or a quarter (CRX rung 9c, task 6151, ``crm_complete.md`` §15). The
  grammar is the one of ``CRM_ORGS``. An empty list allows no organization: each
  ``/crm/targets`` path answers 404, ``GET /crm/mode`` leaves out ``targets``, and
  ``GET /crm/home`` leaves out ``targets`` and reads no target. The stored rows
  stay. :func:`targets_allowed` is the one check. A name in the list spends
  nothing, so its flip is gate ``enforcement-flip``. Fence:
  ``tests/unit/test_crm_targets_r8.py``.
* ``CRM_MERGE_ORGS`` — the organization ids whose admins find and merge duplicate
  records (CRX rung 6b, task 6131, ``crm_complete.md`` §12). The grammar is the one of
  ``CRM_ORGS``. An org needs a place on ``CRM_RECYCLE_BIN_ORGS`` too, because the
  record that goes is in the bin. An empty list allows no organization: the duplicates
  and the merge answer 404, and ``GET /crm/mode`` leaves out ``merge``. An Undo of an
  earlier merge still works. :func:`merge_allowed` is the one check. Its flip is gate
  ``enforcement-flip``. Fence: ``tests/unit/test_crm_merge_r8.py``.
* ``CRM_MERGE_APP_LINKS_ORGS`` — the organization ids where a merge also moves the links
  of the Studio apps to the record that stays (BRAIN-12a, task 6846,
  ``ai_studio_rows/BRAIN-12.md``). The grammar is the one of ``CRM_ORGS``. An org needs
  a place on ``CRM_MERGE_ORGS`` too. An empty list allows no organization: the merge
  reads and writes no table of an app. An Undo of an earlier merge still gives the links
  back. A save of an app record that names a merged record then saves the one that stayed
  too (12d). :func:`app_links_allowed` is the one check. Its flip is gate
  ``enforcement-flip``. Fence: ``tests/unit/test_crm_merge_studio_links_r8.py``.
* ``CRM_LEAD_ASSIGN_ORGS`` — the organization ids whose CRM admins set the rules
  that give a new lead its owner (CRX rung 10b, task 6195, ``crm_complete.md``
  §16). The grammar is the one of ``CRM_ORGS``. An empty list allows no
  organization: each ``/crm/lead-assign`` path answers 404, ``GET /crm/mode``
  leaves out ``lead_assign``, and a new lead gets its owner as before. The stored
  rules stay. :func:`lead_assign_allowed` is the one check. Its flip is gate
  ``enforcement-flip``. Fence: ``tests/unit/test_crm_assign_r8.py``.
* ``CRM_TASK_LINKS_ORGS`` — the organization ids whose tasks may name a CRM record
  (CRX rung 8a, task 6141, ``crm_complete.md`` §14). The grammar is the one of
  ``CRM_ORGS``. An empty list allows no organization: a CRM link on a task is the
  plain URL of before, each ``/crm/.../tasks`` path answers 404, and
  ``GET /crm/mode`` leaves out ``task_links``. :func:`task_links_allowed` is the one
  check. A name in the list spends nothing, so its flip is gate
  ``enforcement-flip``. Fence: ``tests/unit/test_crm_task_links_r8.py``.
* ``CRM_MIRROR_JOURNEY_ORGS`` — the organization ids whose Zoho mirror keeps the
  moves of its leads and deals (CRX rung 7a, task 6145, ``crm_complete.md``
  §13). The grammar is the one of ``CRM_ORGS``. An empty list allows no
  organization: the sync writes no move. :func:`mirror_journey_allowed` is the
  one check. A name in the list spends nothing, so its flip is gate
  ``enforcement-flip``. Fence: ``tests/unit/test_crm_mirror_journey_r8.py``.
  CRX 7b (task 6189): a listed Mirror org with 10 moves reads its funnel, flow
  and journey strip (``core.mirror_moves_since``). Fence:
  ``tests/unit/test_crm_mirror_funnel_r8.py``.
* ``CRM_MIRROR_HISTORY_ORGS`` — the Mirror organizations whose old Zoho history
  the owner lets us read (CRX 7a). ``*`` counts for nothing.
  :func:`mirror_history_allowed` is the one check. 🔴 A name in the list is
  OWNER-GATE, because the job spends the API credits of the customer.
* ``CRM_TOUCH_ORGS`` — the organization ids that keep where a lead came from
  (CRX rung 2a, task 6055, ``crm_complete.md`` §5). The grammar is the one of
  ``CRM_ORGS``. An empty list allows no organization: no write names a touch
  column, and no record read holds ``touch``. :func:`touch_allowed` is the one
  check. Its flip is gate ``enforcement-flip``. Fence:
  ``tests/unit/test_crm_touch_r8.py``.
* ``CRM_FILL_RANK_ORGS`` — the organization ids that get the fill rank and
  the source labels of the mirror (WS-53 CRM-Q17a-1, ``crm_platform.md``
  §18.9.3). The grammar is the one of ``CRM_ORGS``. An empty list allows no
  organization: the sync does no fill work, and the routes serve no fill
  numbers and no labels. :func:`fill_rank_allowed` is the one check.
* ``CRM_MODULE_FIND_ORGS`` — the organization ids whose module list and
  module total take ``q`` across the record name, each lookup name and each
  text value (WS-53 CRM-Q34-7, ``crm_platform.md`` §18.17). The grammar is
  the one of ``CRM_ORGS``. An empty list allows no organization: ``q`` on a
  module total is the 422 of CRM-Q34-2, and the module list matches the
  record name only, as before. :func:`module_find_allowed` is the one check.
  A name in the list spends nothing, so its flip is gate ``enforcement-flip``.
* ``CRM_NOTE_SEARCH_ORGS`` — the organization ids that get search of note
  text by meaning (WS-53 CRM-Q27, ``crm_platform.md`` §18.11.2). The grammar
  is the one of ``CRM_ORGS``. An empty list allows no organization: the sync
  starts no embed step, and ``GET /crm/notes/search`` answers ``degraded``
  with no embed call. :func:`note_search_allowed` is the one check. 🔴 A name
  in the list is OWNER-GATE, because each embed request costs vendor money
  that no credit row pays. The grant ``enforcement-flip`` does not cover it.
* ``CRM_CATALOGUE_ORGS`` — the organization ids that get the CRM catalogue
  for the AI (WS-53 CRM-Q31-1, ``crm_platform.md`` §18.13.4). The grammar is
  the one of ``CRM_ORGS``. An empty list allows no organization:
  ``GET /crm/catalogue`` answers 404 ``catalogue_off`` in each mode, and
  ``crm_list_modules`` answers as before. :func:`catalogue_allowed` is the one
  check. A name in the list spends nothing, so its flip is gate
  ``enforcement-flip``.
* ``CRM_QUESTIONS_ORGS`` — the organization ids that get the open questions
  of the CRM (WS-53 CRM-Q32-1, ``crm_platform.md`` §18.14.3). The grammar is
  the one of ``CRM_ORGS``. An empty list allows no organization:
  ``GET /crm/questions`` and ``PUT /crm/catalogue/{module}`` answer 404
  ``questions_off``, and no questions step, My Day card or CRM fact runs.
  :func:`questions_allowed` is the one check, and it needs
  :func:`catalogue_allowed` too. A name in the list spends nothing, so its
  flip is gate ``enforcement-flip``.
* ``CRM_ANSWER_FIRST_ORGS`` — the organization ids whose chat answers first
  and clarifies over time (WS-53 CRM-Q33, ``crm_platform.md`` §18.15). The
  grammar is the one of ``CRM_ORGS``. An empty list allows no organization:
  the chat asks before it answers (CRM-Q32-8), and the business rules answer
  404 ``rules_off``. :func:`answer_first_allowed` is the one check, and it
  needs :func:`questions_allowed` too. A name in the list spends nothing, so
  its flip is gate ``enforcement-flip``.
* ``CRM_RULE_FIELDS_ORGS`` — the organization ids whose business rules may name
  one field (WS-53 CRM-Q34-8, task 3702, ``crm_platform.md`` §18.17.3). The
  grammar is the one of ``CRM_ORGS``. An empty list allows no organization:
  a proposal takes no field, and the field list, the total and the refusal of
  a field show no rule. :func:`rule_fields_allowed` is the one check, and it
  needs :func:`answer_first_allowed` too. It is not ``crm_field_rules``, which
  is the table of the field rules of the sync. A name in the list spends
  nothing, so its flip is gate ``enforcement-flip``. Fence:
  ``tests/unit/test_crm_rule_fields_r8.py``.
* ``CRM_LONG_READ_ORGS`` — the organization ids whose CRM totals may take a
  long read of up to 180 s (WS-53 CRM-Q25e part 5, ``crm_platform.md``
  §18.11). The grammar is the one of ``CRM_ORGS``. An empty list allows no
  organization: a total past 10 s answers 503 ``aggregate_timeout`` as
  before, and the chat tool makes no second call. :func:`long_read_allowed`
  is the one check. A name in the list spends nothing, so its flip is gate
  ``enforcement-flip``.
* ``CRM_DIGEST_ORGS`` — the organization ids that get the weekly CRM digest
  on the powerful tier (WS-53 CRM-Q28, ``crm_platform.md`` §18.11.2). The
  grammar is the one of ``CRM_ORGS``. An empty list allows no organization:
  the sync starts no digest step, and no model call goes out.
  :func:`digest_allowed` is the one check. 🔴 A name in the list is
  OWNER-GATE, because each digest spends the org's credits. The grant
  ``enforcement-flip`` does not cover it.
* ``CRM_CUTOVER_ORGS`` — the organization ids that may switch from the Zoho
  mirror to Native mode (WS-53 CRM-Z10b, ``crm_platform.md`` §3.4). The
  grammar is the one of ``CRM_ORGS``. An empty list allows no organization:
  the three switch routes answer 404, and the preview says the switch is off.
  :func:`cutover_allowed` is the one check, and it needs
  :func:`crm_mirror_allowed` too. 🔴 A name in the list on a production box
  is the owner's production run (CRM-Z10-run).
* ``CRM_MODULE_FIND_ORGS`` — the organization ids whose chat may find a
  field by its words, in one module or in each mirrored module (WS-53
  CRM-Q34-6, task 3699). The grammar is the one of ``CRM_ORGS``. An empty
  list allows no organization: ``GET /crm/fields-search`` answers 404
  ``module_find_off`` and sends no SQL, and ``crm_list_fields`` ignores its
  ``query`` and answers as before. :func:`module_find_allowed` is the one
  check. A name in the list spends nothing, so its flip is gate
  ``enforcement-flip``. Fence: ``tests/unit/test_crm_fields_search.py``.
* ``CRM_MODULE_REREAD_ORGS`` — the organization ids whose Zoho mirror reads
  each generic module again in full once in 7 days, and queues one full read
  of a module whose stored pick-list values left the current options (WS-53
  task 3869, ``crm_platform.md`` §18.7). The grammar is the one of
  ``CRM_ORGS``. An empty list allows no organization: a generic module that
  a cursor reads takes its changes only, as before, and discovery runs no
  drift check. :func:`module_reread_allowed` is the one check. A full read
  spends Zoho API credits inside the budget of the sync run, so its flip is
  gate ``enforcement-flip``. Fence: ``tests/unit/test_crm_module_reread.py``.
  ⚠️ Task 3870: the same flag turns on the delete walk of that weekly read.
  A mirror row that two complete weekly reads missed is DELETED, with the
  guards of the core walk. It deletes mirror rows only, never a Zoho record.
  Fence: ``tests/unit/test_crm_module_delete_walk.py``.
* ``CRM_MIRROR_AGE_ORGS`` — the organization ids whose CRM read tools say
  how old the Zoho mirror of a module is (WS-53 CRM-Q30c, task 3868,
  ``crm_platform.md`` §18.11.2). The grammar is the one of ``CRM_ORGS``. An
  empty list allows no organization: ``GET /crm/sync/mirror-age`` answers an
  empty list and sends no SQL, and the tools send no request for it.
  :func:`mirror_age_allowed` is the one check, and the tools ask it through
  ``crm_tools.mirror_age_on``. A name in the list spends nothing, so its
  flip is gate ``enforcement-flip``. Fences:
  ``tests/unit/test_crm_mirror_age.py`` and
  ``tests/unit/test_crm_mirror_age_note.py``.
* ``SEMANTIC_MODEL_ORGS`` — the organization ids whose CRM plan takes the
  semantic kinds ``measure``, ``join`` and ``query`` (WS-SEM SEM-7, task
  3737, ``semantic_model.md`` §3.4). The grammar is the one of ``CRM_ORGS``.
  An empty list allows no organization: the plan keeps an item of these
  kinds as an unknown kind, no check runs on it, and ``org_facts`` serves
  none. :func:`semantic_model_allowed` is the one check. A name in the list
  spends nothing, so its flip is gate ``enforcement-flip``. Fence:
  ``tests/unit/test_crm_plan_kinds_semantic.py``.
* ``CRM_TAX_ID_TERM_ORGS`` — the organization ids whose CRM admin may
  certify one text field of the companies as the identifier term ``tax_id``
  (WS-SEM SEM-22, task 4247, ``semantic_model.md`` §10.2). The grammar is
  the one of ``CRM_ORGS``. An empty list allows no organization: the open
  questions offer no tax id question, and
  ``routes/crm/questions.certified_tax_id_field`` returns None with no SQL.
  :func:`tax_id_term_allowed` is the one check. The term also needs
  :func:`questions_allowed`, which its callers check. A name in the list
  spends nothing, so its flip is gate ``enforcement-flip``. Fences:
  ``tests/unit/test_crm_tax_id_term.py``,
  ``tests/unit/test_crm_tax_id_term_r8.py``.
* ``CRM_CORE_FILTER_WORDS_ORGS`` — the organization ids whose lists of
  leads, deals, contacts and organizations take the filter words
  ``custom.<key>.has``, ``.starts``, ``.not``, ``.empty``, ``.from`` and
  ``.to`` (WS-53 CRM-UI-1g, task 4622, ``crm_platform.md`` §21). The grammar
  is the one of ``CRM_ORGS``. An empty list allows no organization: a word
  is the 422 of before, every other filter builds the SQL of before, a
  saved view leaves out each word, and a save of a word is a 422.
  :func:`core_filter_words_allowed` is the
  one check. It is not ``CRM_MODULE_FIND_ORGS``. A name in the list spends
  nothing, so its flip is gate ``enforcement-flip``. Fences:
  ``tests/unit/test_crm_filter_words.py``,
  ``tests/unit/test_crm_filter_ops_r8.py``.
* ``CRM_FORMS_ORGS`` — the organization ids whose Native CRM has web forms
  (CRM-FORMS S2, task 4936, ``crm_conversational.md`` CRM-M10). The grammar
  is the one of ``CRM_ORGS``. An empty list allows no organization: each
  ``/crm/forms`` route answers 404 before any other check of the route, and
  ``GET /crm/mode`` leaves out ``forms``. :func:`forms_allowed` is the one
  check, and :func:`require_crm_forms` is the dependency. The flip is the
  owner's act (CRM-M10 "Gate"). Fence: ``tests/unit/test_crm_forms.py``.
* ``CRM_FORM_LANDING_ORGS`` — the organization ids whose web forms may be a
  landing page (CRM-FORMS WF-4 LP-1, task 5900, ``crm_conversational.md``
  "WF-4 build notes"). The grammar is the one of ``CRM_ORGS``. An empty list
  allows no organization: each public page is the plain form, a new landing
  page is 409 ``landing_off``, and ``GET /crm/mode`` leaves out
  ``form_landing``. :func:`form_landing_allowed` is the one check, and it
  needs :func:`forms_allowed` too. 🔴 The flip is the owner's act. Fence:
  ``tests/unit/test_crm_form_landing.py``.
* ``CRM_FORM_RESULTS_ORGS`` — the organization ids whose Results tab of a web
  form shows how many answers became deals (CRM-FORMS WF-5a, task 6091,
  ``crm_conversational.md`` CRM-M10). The grammar is the one of ``CRM_ORGS``.
  An empty list allows no organization: ``GET /crm/forms/{id}/submissions``
  answers as before, with no new query. :func:`form_results_allowed` is the one check, and it needs
  :func:`forms_allowed` too. The flag moves no money and reaches no person.
  Fences: ``tests/unit/test_crm_forms.py``, ``tests/unit/test_crm_forms_r8.py``.
* ``CRM_FORM_STUDIO_ORGS`` — the organization ids whose Forms tab shows the
  start box and the four steps (CRM-FORMS WF-3a, task 6089,
  ``crm_conversational.md`` CRM-M10). The grammar is the one of ``CRM_ORGS``.
  An empty list allows no organization: the Forms tab draws as before, and
  ``GET /crm/mode`` leaves out ``form_studio``. The flag changes the screen
  only. :func:`form_studio_allowed` is the one check, and it needs
  :func:`forms_allowed` too. 🔴 The flip is the owner's act. Fence:
  ``tests/unit/test_crm_forms.py``.
* ``CRM_FORM_RETRY_ORGS`` — the organization ids whose CRM admin may run a
  failed form answer again (CRM-FORMS UX-1b2, tasks 5568, 5567 and 6096,
  ``crm_conversational.md`` "UX-1b2"). The grammar is the one of ``CRM_ORGS``.
  An empty list allows no organization: the retry route answers 404, the bell
  and the editor draw as before, and the public page keeps its bytes.
  :func:`form_retry_allowed` is the one check, and it needs
  :func:`forms_allowed` too. 🔴 The flip is the owner's act. Fence:
  ``tests/unit/test_crm_form_again.py``.
* ``CRM_FORM_DRAFT_ORGS`` — the organization ids whose live web forms keep a
  draft and old versions (CRM-FORMS WF-3c, task 6092, ``crm_conversational.md``
  CRM-M10). The grammar is the one of ``CRM_ORGS``. An empty list allows no
  organization: each route of ``form_versions.py`` answers 404, a form answer
  has no ``pending``, no new statement runs, and ``GET /crm/mode`` leaves out
  ``form_draft``. :func:`form_draft_allowed` is the one check, and it needs
  :func:`forms_allowed` too. 🔴 The flip is the owner's act. Fences:
  ``tests/unit/test_crm_forms.py``, ``tests/unit/test_crm_form_versions_r8.py``.
* ``CRM_FORM_KIT_ORGS`` — the organization ids whose members may put a
  choose-many question, a rating, a "show only if" rule, the look ``picture``
  or a layout in a web form (CRM-FORMS WF-3d and WF-3e, tasks 6093 and 6094,
  ``crm_conversational.md`` CRM-M10). The grammar is the one of ``CRM_ORGS``.
  An empty list allows no organization: a save that adds one is 409 ``kit_off``, and ``GET /crm/mode`` leaves out ``form_kit``. A
  form that holds one already keeps its page. :func:`form_kit_allowed` is the
  one check, and it needs :func:`forms_allowed` too. 🔴 The flip is the owner's
  act, after the release is final, because an older gateway refuses a stored
  type. Fence: ``tests/unit/test_crm_form_kit.py``.
* ``CRM_FORMS_MAIL_ORGS`` — the organization ids whose web forms may queue
  the thank-you mail (CRM-FORMS S13b, task 5349, ``crm_conversational.md``
  CRM-M12 and "S13 build notes" B9). The grammar is the one of ``CRM_ORGS``.
  An empty list allows no organization: no submission queues a mail, and a
  change of the mail block of a form is 409 ``mail_off``.
  :func:`forms_mail_allowed` is the one check, and it needs
  :func:`forms_allowed` too. 🔴 A flip sends mail to a real person, so it is
  owner-only. The grant ``enforcement-flip`` does not cover it. Fence:
  ``tests/unit/test_crm_thank_you_queue.py``.

:func:`require_crm_enabled` is the router dependency in ``core.py``. It runs
BEFORE ``require_feature_router("crm")``, so an organization outside the list
gets 404 and never 403: a dark feature does not announce itself.

The organization comes from ``UserContext.organization_id``, which
``acb_auth`` resolves on the server from the authenticated member. It never
comes from a header, the query or the body (R5, R11).

This module is a leaf. It imports nothing from its siblings, so ``core`` can
import it and stay the leaf of the package.

🔴 A flip on a box is gate ``enforcement-flip``. The switch stays OFF for
every organization until CRM-T4 merges. Fence:
``tests/unit/test_crm_kill_switch.py``.
"""

from __future__ import annotations

import functools
from typing import Annotated

from acb_auth import UserContext, get_current_user
from acb_common import get_settings
from fastapi import Depends, HTTPException

#: The value in ``CRM_ORGS`` that allows each organization with a bound tenant.
ALL_ORGS = "*"


def crm_enabled() -> bool:
    """True when the kill switch is on. Default OFF."""
    return get_settings().crm_enabled is True


def crm_mirror_enabled() -> bool:
    """True when the mirror switch is on. Default OFF."""
    return get_settings().crm_mirror is True


def mirror_sync_enabled() -> bool:
    """True when the mirror sync loop may start: the CRM AND the mirror are on."""
    return crm_enabled() and crm_mirror_enabled()


@functools.lru_cache(maxsize=16)
def _parse_orgs(raw: str) -> frozenset[str]:
    """The ids in *raw*, trimmed and in lower case. Cached on the raw value."""
    return frozenset(p.strip().lower() for p in raw.split(",") if p.strip())


def crm_orgs() -> frozenset[str]:
    """The organization ids that may reach ``/crm``. Empty means none."""
    return _parse_orgs(str(get_settings().crm_orgs or ""))


def crm_org_allowed(organization_id: str | None) -> bool:
    """True when the switch is on AND the organization is on the list.

    No organization is false, also with ``*``. A caller with no bound tenant
    is not a member of an organization, so it has no CRM to reach.
    """
    if not crm_enabled() or not organization_id:
        return False
    org = str(organization_id).strip().lower()
    if not org:
        return False
    orgs = crm_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_mirror_orgs() -> frozenset[str]:
    """The organization ids that may use the mirror. Empty means none."""
    return _parse_orgs(str(get_settings().crm_mirror_orgs or ""))


def crm_mirror_allowed(organization_id: str | None) -> bool:
    """True when the mirror may serve this organization.

    It needs the mirror switch, the CRM switch with the CRM list
    (:func:`crm_org_allowed`) AND a place on ``CRM_MIRROR_ORGS``, or ``*``
    there. An empty list allows no organization.
    """
    if not crm_mirror_enabled() or not crm_org_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_mirror_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_field_studio_orgs() -> frozenset[str]:
    """The organization ids that may use the field studio. Empty means none."""
    return _parse_orgs(str(get_settings().crm_field_studio_orgs or ""))


def field_studio_allowed(organization_id: str | None) -> bool:
    """True when the field studio may serve this organization.

    It needs the CRM switch with the CRM list (:func:`crm_org_allowed`) AND a
    place on ``CRM_FIELD_STUDIO_ORGS``, or ``*`` there.
    """
    if not crm_org_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_field_studio_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_pipelines_orgs() -> frozenset[str]:
    """The organization ids that may create a pipeline (CRM-M3a). Empty means none."""
    return _parse_orgs(str(get_settings().crm_pipelines_orgs or ""))


def pipelines_allowed(organization_id: str | None) -> bool:
    """True when an admin of this org may create a deal pipeline.

    It needs the CRM switch with the CRM list (:func:`crm_org_allowed`) AND a
    place on ``CRM_PIPELINES_ORGS``, or ``*`` there (CRM-M3a). It reads the
    settings and nothing else, so the orchestrator may ask it for the org of
    a run before it builds the tools.
    """
    if not crm_org_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_pipelines_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_stage_edit_orgs() -> frozenset[str]:
    """The organization ids that edit the stages of each pipeline (CRM-M3c).
    Empty means none."""
    return _parse_orgs(str(get_settings().crm_stage_edit_orgs or ""))


def stage_edit_allowed(organization_id: str | None) -> bool:
    """True when an admin of this org may edit the stages of ONE deal pipeline
    (CRM-M3c, task 2042).

    It needs :func:`pipelines_allowed` AND a place on ``CRM_STAGE_EDIT_ORGS``,
    or ``*`` there. It reads the settings on each call, so a reload applies a
    flip (``docs/flag_reload.md``).
    """
    if not pipelines_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_stage_edit_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_setup_chat_orgs() -> frozenset[str]:
    """The organization ids that set up the CRM in a chat (CRM-SET). Empty means none."""
    return _parse_orgs(str(get_settings().crm_setup_chat_orgs or ""))


def setup_chat_allowed(organization_id: str | None) -> bool:
    """True when an admin of this org may apply a whole CRM setup and undo it as
    one change set (CRM-SET SET-1a, task 6263).

    It needs :func:`stage_edit_allowed` (and so :func:`pipelines_allowed`) AND a
    place on ``CRM_SETUP_CHAT_ORGS``, or ``*`` there. It reads the settings and
    nothing else, so the orchestrator may ask it for the org of a run, and a
    reload applies a flip (``docs/flag_reload.md``).
    """
    if not stage_edit_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_setup_chat_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_forms_orgs() -> frozenset[str]:
    """The organization ids that get web forms (CRM-FORMS S2). Empty means none."""
    return _parse_orgs(str(get_settings().crm_forms_orgs or ""))


def forms_allowed(organization_id: str | None) -> bool:
    """True when this org may use the web forms of CRM-M10 (task 4936).

    It needs the CRM switch with the CRM list (:func:`crm_org_allowed`) AND a
    place on ``CRM_FORMS_ORGS``, or ``*`` there. It reads the settings on
    each call, so a reload applies a flip (``docs/flag_reload.md``).
    """
    if not crm_org_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_forms_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_form_landing_orgs() -> frozenset[str]:
    """The organization ids whose forms may be a landing page (LP-1). Empty
    means none."""
    return _parse_orgs(str(get_settings().crm_form_landing_orgs or ""))


def form_landing_allowed(organization_id: str | None) -> bool:
    """True when the forms of this org may be a landing page (task 5900).

    It needs :func:`forms_allowed` AND a place on ``CRM_FORM_LANDING_ORGS``, or
    ``*`` there. It reads the settings on each call, so a reload applies a flip.
    """
    if not forms_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_form_landing_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_form_results_orgs() -> frozenset[str]:
    """The organization ids whose Results tab counts deals (WF-5a). Empty
    means none."""
    return _parse_orgs(str(get_settings().crm_form_results_orgs or ""))


def form_results_allowed(organization_id: str | None) -> bool:
    """True when the Results tab of this org counts the deals (task 6091).

    It needs :func:`forms_allowed` AND a place on ``CRM_FORM_RESULTS_ORGS``, or
    ``*`` there. It reads the settings on each call, so a reload applies a flip.
    """
    if not forms_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_form_results_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_form_studio_orgs() -> frozenset[str]:
    """The organization ids whose Forms tab shows the start box and the four
    steps (WF-3a). Empty means none."""
    return _parse_orgs(str(get_settings().crm_form_studio_orgs or ""))


def form_studio_allowed(organization_id: str | None) -> bool:
    """True when the Forms tab of this org shows the start box (task 6089).

    It needs :func:`forms_allowed` AND a place on ``CRM_FORM_STUDIO_ORGS``, or
    ``*`` there. It reads the settings on each call, so a reload applies a flip.
    """
    if not forms_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_form_studio_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_form_retry_orgs() -> frozenset[str]:
    """The organization ids whose CRM admin may run a failed form answer again
    (UX-1b2). Empty means none."""
    return _parse_orgs(str(get_settings().crm_form_retry_orgs or ""))


def form_retry_allowed(organization_id: str | None) -> bool:
    """True when a failed form answer of this org can run again (task 5568).

    It needs :func:`forms_allowed` AND a place on ``CRM_FORM_RETRY_ORGS``, or
    ``*`` there. It reads the settings on each call, so a reload applies a flip.
    """
    if not forms_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_form_retry_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_form_draft_orgs() -> frozenset[str]:
    """The organization ids whose live forms keep a draft (WF-3c). Empty means
    none."""
    return _parse_orgs(str(get_settings().crm_form_draft_orgs or ""))


def form_draft_allowed(organization_id: str | None) -> bool:
    """True when the live forms of this org keep a draft (task 6092).

    It needs :func:`forms_allowed` AND a place on ``CRM_FORM_DRAFT_ORGS``, or
    ``*`` there. It reads the settings on each call, so a reload applies a flip.
    """
    if not forms_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_form_draft_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_form_kit_orgs() -> frozenset[str]:
    """The organization ids whose forms take the question kit (WF-3d). Empty
    means none."""
    return _parse_orgs(str(get_settings().crm_form_kit_orgs or ""))


def form_kit_allowed(organization_id: str | None) -> bool:
    """True when a member of this org may save a choose-many question, a rating
    or a "show only if" rule (task 6093), or a layout (task 6094).

    It needs :func:`forms_allowed` AND a place on ``CRM_FORM_KIT_ORGS``, or ``*``
    there. It reads the settings on each call, so a reload applies a flip.
    """
    if not forms_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_form_kit_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_forms_mail_orgs() -> frozenset[str]:
    """The organization ids whose forms may queue the thank-you mail (S13b).
    Empty means none."""
    return _parse_orgs(str(get_settings().crm_forms_mail_orgs or ""))


def forms_mail_listed() -> bool:
    """True when ``CRM_FORMS_MAIL_ORGS`` names any org (S13c, task 5350).

    The send job reads it first in each tick, so a dark tick reads nothing.
    It never stands in for :func:`forms_mail_allowed`, which each org needs.
    """
    return bool(crm_forms_mail_orgs())


def forms_mail_allowed(organization_id: str | None) -> bool:
    """True when the forms of this org may queue the thank-you mail (task 5349).

    It needs :func:`forms_allowed` AND a place on ``CRM_FORMS_MAIL_ORGS``, or
    ``*`` there. The mail block of the form must be on too (B9). It reads the
    settings on each call, so a reload applies a flip. The opt-out door never
    calls it (B7).
    """
    if not forms_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_forms_mail_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_journey_log_orgs() -> frozenset[str]:
    """The organization ids that write the journey log (CRX 4a). Empty means none."""
    return _parse_orgs(str(get_settings().crm_journey_log_orgs or ""))


def journey_log_allowed(organization_id: str | None) -> bool:
    """True when the CRM of this org writes the journey log (CRX 4a, task 6058).

    It needs the CRM switch with the CRM list (:func:`crm_org_allowed`) AND a
    place on ``CRM_JOURNEY_LOG_ORGS``, or ``*`` there. It reads the settings
    and nothing else, and no module reads it at import, so a SIGHUP reload
    applies a flip (``docs/flag_reload.md``).
    """
    if not crm_org_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_journey_log_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_funnel_orgs() -> frozenset[str]:
    """The organization ids that get the funnel (CRX 4c). Empty means none."""
    return _parse_orgs(str(get_settings().crm_funnel_orgs or ""))


def funnel_allowed(organization_id: str | None) -> bool:
    """True when this org gets the funnel of drop-offs (CRX 4c, task 6059).

    It needs the CRM switch with the CRM list (:func:`crm_org_allowed`) AND a
    place on ``CRM_FUNNEL_ORGS``, or ``*`` there. It reads the settings on
    each call, so a SIGHUP reload applies a flip (``docs/flag_reload.md``).
    """
    if not crm_org_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_funnel_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_cohorts_orgs() -> frozenset[str]:
    """The organization ids that get the two reports (CRX 5d). Empty means none."""
    return _parse_orgs(str(get_settings().crm_cohorts_orgs or ""))


def cohorts_allowed(organization_id: str | None) -> bool:
    """True when this org gets "Leads by month" and "Which source pays" (CRX 5d).

    It needs the funnel (:func:`funnel_allowed`), whose records it counts, AND
    a place on ``CRM_COHORTS_ORGS``, or ``*`` there. It reads the settings on
    each call, so a SIGHUP reload applies a flip (``docs/flag_reload.md``).
    """
    if not funnel_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_cohorts_orgs()
    return ALL_ORGS in orgs or org in orgs


def company_map_orgs() -> frozenset[str]:
    """The organization ids that get the Company map (MAP-3). Empty means none."""
    return _parse_orgs(str(get_settings().company_map_orgs or ""))


def company_map_allowed(organization_id: str | None) -> bool:
    """True when this org gets the sales stretch of the Company map (MAP-2 and
    MAP-3, tasks 5811 and 5812).

    It needs the CRM switch with the CRM list (:func:`crm_org_allowed`) AND a
    place on ``COMPANY_MAP_ORGS``, or ``*`` there. It reads the settings on
    each call, so a SIGHUP reload applies a flip (``docs/flag_reload.md``).
    """
    if not crm_org_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = company_map_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_explore_orgs() -> frozenset[str]:
    """The organization ids that get the Explore screen (CRX 9a). Empty means none."""
    return _parse_orgs(str(get_settings().crm_explore_orgs or ""))


def explore_allowed(organization_id: str | None) -> bool:
    """True when this org gets the Explore screen under Reports (CRX 9a).

    It needs a place on ``CRM_EXPLORE_ORGS``, or ``*`` there. The screen adds
    no route: it reads ``GET /crm/aggregate``, so this flag only says whether
    ``GET /crm/mode`` shows it. It reads the settings on each call, so a SIGHUP
    reload applies a flip (``docs/flag_reload.md``).
    """
    if not organization_id:
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_explore_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_saved_funnels_orgs() -> frozenset[str]:
    """The organization ids that save a funnel (CRX 5e). Empty means none."""
    return _parse_orgs(str(get_settings().crm_saved_funnels_orgs or ""))


def saved_funnels_allowed(organization_id: str | None) -> bool:
    """True when this org saves a funnel and pins it to the CRM Home (CRX 5e).

    It needs the funnel (:func:`funnel_allowed`) AND a place on
    ``CRM_SAVED_FUNNELS_ORGS``, or ``*`` there. It reads the settings on each
    call, so a SIGHUP reload applies a flip (``docs/flag_reload.md``).
    """
    if not funnel_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_saved_funnels_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_touch_orgs() -> frozenset[str]:
    """The organization ids that keep a touch (CRX 2a). Empty means none."""
    return _parse_orgs(str(get_settings().crm_touch_orgs or ""))


def touch_allowed(organization_id: str | None) -> bool:
    """True when the CRM of this org keeps and shows a touch (CRX 2a, task 6055).

    It needs the CRM switch with the CRM list (:func:`crm_org_allowed`) AND a
    place on ``CRM_TOUCH_ORGS``, or ``*`` there. It reads the settings and
    nothing else, and no module reads it at import, so a SIGHUP reload applies
    a flip (``docs/flag_reload.md``).
    """
    if not crm_org_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_touch_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_flow_orgs() -> frozenset[str]:
    """The organization ids that get the flow charts (CRX 5c). Empty means none."""
    return _parse_orgs(str(get_settings().crm_flow_orgs or ""))


def flow_allowed(organization_id: str | None) -> bool:
    """True when this org gets the flow chart and the cumulative flow (CRX 5c,
    task 6113).

    It needs the funnel of drop-offs (:func:`funnel_allowed`) AND a place on
    ``CRM_FLOW_ORGS``, or ``*`` there. It reads the settings on each call, so a
    SIGHUP reload applies a flip (``docs/flag_reload.md``).
    """
    if not funnel_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_flow_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_journey_strip_orgs() -> frozenset[str]:
    """The organization ids that get the journey strip (CRX 5a). Empty means none."""
    return _parse_orgs(str(get_settings().crm_journey_strip_orgs or ""))


def journey_strip_allowed(organization_id: str | None) -> bool:
    """True when this org gets the journey strip (CRX 5a, task 6105).

    It needs the CRM switch with the CRM list (:func:`crm_org_allowed`) AND a
    place on ``CRM_JOURNEY_STRIP_ORGS``, or ``*`` there. It reads the settings
    on each call, so a SIGHUP reload applies a flip (``docs/flag_reload.md``).
    It is not :func:`journey_log_allowed`, which turns on the WRITER of the log.
    """
    if not crm_org_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_journey_strip_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_meetings_orgs() -> frozenset[str]:
    """The organization ids whose timeline holds meetings (CRX 8c). Empty means none."""
    return _parse_orgs(str(get_settings().crm_meetings_orgs or ""))


def meetings_allowed(organization_id: str | None) -> bool:
    """True when the timeline of this org holds the meetings of the Calendar (CRX 8c).

    It needs the CRM switch with the CRM list (:func:`crm_org_allowed`) AND a
    place on ``CRM_MEETINGS_ORGS``, or ``*`` there. It reads the settings on
    each call, so a SIGHUP reload applies a flip (``docs/flag_reload.md``).
    """
    if not crm_org_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_meetings_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_stage_time_orgs() -> frozenset[str]:
    """The organization ids that get the time in a stage (CRX 5b). Empty means none."""
    return _parse_orgs(str(get_settings().crm_stage_time_orgs or ""))


def stage_time_allowed(organization_id: str | None) -> bool:
    """True when this org gets the time in a stage from recorded stays (CRX 5b).

    It needs the CRM switch with the CRM list (:func:`crm_org_allowed`) AND a
    place on ``CRM_STAGE_TIME_ORGS``, or ``*`` there. It reads the settings on
    each call, so a SIGHUP reload applies a flip (``docs/flag_reload.md``).
    """
    if not crm_org_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_stage_time_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_stage_rules_orgs() -> frozenset[str]:
    """The organization ids that get the rules of a stage on the screen (CRX 9d).
    Empty means none."""
    return _parse_orgs(str(get_settings().crm_stage_rules_orgs or ""))


def stage_rules_allowed(organization_id: str | None) -> bool:
    """True when this org gets the rules of a stage of CRX 9d.

    On the list, a stage may need a field that the company made
    (``custom.<key>``), a lead status may need fields too, and a refused move
    names the fields in plain words. Off the list, the rule is the rule of
    before: a deal stage needs its plain deal columns only.

    It needs the CRM switch with the CRM list (:func:`crm_org_allowed`) AND a
    place on ``CRM_STAGE_RULES_ORGS``, or ``*`` there. It reads the settings on
    each call, so a SIGHUP reload applies a flip (``docs/flag_reload.md``).
    """
    if not crm_org_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_stage_rules_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_products_orgs() -> frozenset[str]:
    """The organization ids that get the catalog product (OPM-1b). Empty means none."""
    return _parse_orgs(str(get_settings().crm_products_orgs or ""))


def products_allowed(organization_id: str | None) -> bool:
    """True when this org gets the catalog product (OPM-1b, task 4609).

    It needs the CRM switch with the CRM list (:func:`crm_org_allowed`) AND a
    place on ``CRM_PRODUCTS_ORGS``, or ``*`` there. It reads the settings and
    nothing else, and no module reads it at import, so a SIGHUP reload
    applies a flip (``docs/flag_reload.md``)."""
    if not crm_org_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_products_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_modules_orgs() -> frozenset[str]:
    """The organization ids that may make CRM modules (CRX-1a). Empty means none."""
    return _parse_orgs(str(get_settings().crm_modules_orgs or ""))


def modules_allowed(organization_id: str | None) -> bool:
    """True when this org may make CRM modules of its own (CRX-1a, task 2734).

    It needs the CRM switch with the CRM list (:func:`crm_org_allowed`) AND a
    place on ``CRM_MODULES_ORGS``, or ``*`` there. It reads the settings and
    nothing else, and no module reads it at import, so a SIGHUP reload
    applies a flip (``docs/flag_reload.md``)."""
    if not crm_org_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_modules_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_value_groups_orgs() -> frozenset[str]:
    """The organization ids that group the values of a field (CRX 2b). Empty means none."""
    return _parse_orgs(str(get_settings().crm_value_groups_orgs or ""))


def crm_import_orgs() -> frozenset[str]:
    """The organization ids that may import a file (CRX 6a). Empty means none."""
    return _parse_orgs(str(get_settings().crm_import_orgs or ""))


def crm_lead_points_orgs() -> frozenset[str]:
    """The organization ids with the points of a lead (CRX 10c). Empty means none."""
    return _parse_orgs(str(get_settings().crm_lead_points_orgs or ""))


def lead_points_allowed(organization_id: str | None) -> bool:
    """True when this org sorts leads by "Best first" (CRX 10c, task 6190).

    It needs the CRM switch with the CRM list (:func:`crm_org_allowed`) AND a
    place on ``CRM_LEAD_POINTS_ORGS``, or ``*`` there. It reads the settings and
    nothing else, so a SIGHUP reload applies a flip (``docs/flag_reload.md``)."""
    if not crm_org_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_lead_points_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_places_orgs() -> frozenset[str]:
    """The organization ids that get a place on each record (CRX 11a). Empty
    means none."""
    return _parse_orgs(str(get_settings().crm_places_orgs or ""))


def places_allowed(organization_id: str | None) -> bool:
    """True when this org gets a place on each lead, contact and company (CRX
    11a, ``crm_complete.md`` §18).

    On the list, a write takes the place fields and fills them from a PIN, a
    city or a GSTIN, a read of a record holds ``place``, the lists take the
    place filters, and ``GET /crm/places/lookup`` answers. Off the list, each
    answer is the answer of before: a place field of a body and a place filter
    of a query are left out, as an unknown name was before.

    It needs the CRM switch with the CRM list (:func:`crm_org_allowed`) AND a
    place on ``CRM_PLACES_ORGS``, or ``*`` there. It reads the settings on
    each call, so a SIGHUP reload applies a flip (``docs/flag_reload.md``).
    """
    if not crm_org_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_places_orgs()
    return ALL_ORGS in orgs or org in orgs


def map_allowed(organization_id: str | None) -> bool:
    """True when this org gets the Map layout of the four lists (CRX 11d,
    ``crm_complete.md`` §18).

    It needs the places (:func:`places_allowed`, so the CRM switch with the CRM
    list too) AND a place on ``CRM_MAP_ORGS``, or ``*`` there. A map has nothing
    to draw with no place. ``acb_common.maps_flag.crm_map_on`` is the one
    reader of ``CRM_MAP_ORGS``, which the tile routes share (STU-MAPS MAPS-1a).
    It reads the settings on each call, so a SIGHUP reload applies a flip
    (``docs/flag_reload.md``).
    """
    from acb_common.maps_flag import crm_map_on

    if not places_allowed(organization_id):
        return False
    return crm_map_on(organization_id)


def crm_prices_orgs() -> frozenset[str]:
    """The organization ids with the prices of the products (CRX 10f-1). Empty means none."""
    return _parse_orgs(str(get_settings().crm_prices_orgs or ""))


def prices_allowed(organization_id: str | None) -> bool:
    """True when the members of this org read and change prices (CRX 10f-1, task 6199).

    It needs the CRM switch with the CRM list (:func:`crm_org_allowed`) AND a
    place on ``CRM_PRICES_ORGS``, or ``*`` there. It reads the settings and
    nothing else, so a SIGHUP reload applies a flip (``docs/flag_reload.md``).
    The routes of the prices need the products too (``require_crm_products``)."""
    if not crm_org_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_prices_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_quotes_orgs() -> frozenset[str]:
    """The organization ids with quotes on a deal (CRX 10g-1). Empty means none."""
    return _parse_orgs(str(get_settings().crm_quotes_orgs or ""))


def quotes_allowed(organization_id: str | None) -> bool:
    """True when the members of this org make quotes on a deal (CRX 10g-1, task 7089).

    It needs the prices and the products (:func:`prices_allowed` and
    :func:`products_allowed`, so the CRM switch with the CRM list too) AND a place on
    ``CRM_QUOTES_ORGS``, or ``*`` there. It reads the settings and nothing else, so a
    SIGHUP reload applies a flip (``docs/flag_reload.md``)."""
    if not prices_allowed(organization_id) or not products_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_quotes_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_price_lists_orgs() -> frozenset[str]:
    """The organization ids with price lists (CRX 10k-1). Empty means none."""
    return _parse_orgs(str(get_settings().crm_price_lists_orgs or ""))


def price_lists_allowed(organization_id: str | None) -> bool:
    """True when this org has price lists (CRX 10k-1, task 7581).

    It needs the quotes (:func:`quotes_allowed`, so the prices and the products too)
    AND a place on ``CRM_PRICE_LISTS_ORGS``, or ``*`` there. It reads the settings and
    nothing else, so a SIGHUP reload applies a flip (``docs/flag_reload.md``)."""
    if not quotes_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_price_lists_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_quote_tax_orgs() -> frozenset[str]:
    """The organization ids whose quotes keep their tax (CRX 10g-6c). Empty means none."""
    return _parse_orgs(str(get_settings().crm_quote_tax_orgs or ""))


def quote_tax_allowed(organization_id: str | None) -> bool:
    """True when a write of a quote of this org keeps the state that sells and the place of
    supply (CRX 10g-6c, task 7509).

    It needs the quotes (:func:`quotes_allowed`) AND a place on ``CRM_QUOTE_TAX_ORGS``, or
    ``*`` there. A write and a first download ask it. A quote that has a tax keeps it after
    a flip back, until the next save, and no first page prints that tax. It reads the settings and nothing else, so a SIGHUP reload applies
    a flip (``docs/flag_reload.md``)."""
    if not quotes_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_quote_tax_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_recycle_bin_orgs() -> frozenset[str]:
    """The organization ids with a Recycle bin (CRX 6d). Empty means none."""
    return _parse_orgs(str(get_settings().crm_recycle_bin_orgs or ""))


def recycle_bin_allowed(organization_id: str | None) -> bool:
    """True when a delete of this org goes to the Recycle bin (CRX 6d, task 6114).

    It needs the CRM switch with the CRM list (:func:`crm_org_allowed`) AND a
    place on ``CRM_RECYCLE_BIN_ORGS``, or ``*`` there. It reads the settings and
    nothing else, so a SIGHUP reload applies a flip (``docs/flag_reload.md``)."""
    if not crm_org_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_recycle_bin_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_targets_orgs() -> frozenset[str]:
    """The organization ids with the targets (CRX 9c). Empty means none."""
    return _parse_orgs(str(get_settings().crm_targets_orgs or ""))


def targets_allowed(organization_id: str | None) -> bool:
    """True when this org has the targets of the CRM (CRX 9c, task 6151).

    It needs the CRM switch with the CRM list (:func:`crm_org_allowed`) AND a
    place on ``CRM_TARGETS_ORGS``, or ``*`` there. It reads the settings and
    nothing else, so a SIGHUP reload applies a flip (``docs/flag_reload.md``)."""
    if not crm_org_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_targets_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_merge_orgs() -> frozenset[str]:
    """The organization ids that merge duplicates (CRX 6b). Empty means none."""
    return _parse_orgs(str(get_settings().crm_merge_orgs or ""))


def merge_allowed(organization_id: str | None) -> bool:
    """True when the admins of this org may merge two records (CRX 6b, task 6131).

    It needs the Recycle bin (:func:`recycle_bin_allowed`), where the record that goes
    waits for the Undo, AND a place on ``CRM_MERGE_ORGS``, or ``*`` there. It reads the
    settings and nothing else, so a SIGHUP reload applies a flip."""
    if not recycle_bin_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_merge_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_merge_app_links_orgs() -> frozenset[str]:
    """The organization ids whose merge moves the Studio links (BRAIN-12a). Empty means none."""
    return _parse_orgs(str(get_settings().crm_merge_app_links_orgs or ""))


def some_app_links() -> bool:
    """True when some org is on the list, so a save of an app record must ask (BRAIN-12d)."""
    return bool(crm_merge_app_links_orgs())


def app_links_allowed(organization_id: str | None) -> bool:
    """True when a merge of this org takes the links of the Studio apps with it
    (BRAIN-12a, task 6846).

    It needs the merge (:func:`merge_allowed`) AND a place on
    ``CRM_MERGE_APP_LINKS_ORGS``, or ``*`` there. The Undo does not ask it. It reads
    the settings and nothing else, so a SIGHUP reload applies a flip."""
    if not merge_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_merge_app_links_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_lead_assign_orgs() -> frozenset[str]:
    """The organization ids that set the rules of a new lead's owner (CRX 10b)."""
    return _parse_orgs(str(get_settings().crm_lead_assign_orgs or ""))


def lead_assign_allowed(organization_id: str | None) -> bool:
    """True when the rules of this org give a new lead its owner (CRX 10b, task 6195).

    It needs the CRM switch with the CRM list (:func:`crm_org_allowed`) AND a place
    on ``CRM_LEAD_ASSIGN_ORGS``, or ``*`` there. It reads the settings and nothing
    else, so a SIGHUP reload applies a flip (``docs/flag_reload.md``)."""
    if not crm_org_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_lead_assign_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_task_links_orgs() -> frozenset[str]:
    """The organization ids whose tasks may name a CRM record (CRX 8a). Empty means none."""
    return _parse_orgs(str(get_settings().crm_task_links_orgs or ""))


def task_links_allowed(organization_id: str | None) -> bool:
    """True when a task of this org may name a CRM record (CRX 8a, task 6141).

    It needs the CRM switch with the CRM list (:func:`crm_org_allowed`) AND a
    place on ``CRM_TASK_LINKS_ORGS``, or ``*`` there. It reads the settings and
    nothing else, so a SIGHUP reload applies a flip (``docs/flag_reload.md``)."""
    if not crm_org_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_task_links_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_mirror_journey_orgs() -> frozenset[str]:
    """The organization ids whose mirror keeps its moves (CRX 7a). Empty means none."""
    return _parse_orgs(str(get_settings().crm_mirror_journey_orgs or ""))


def mirror_journey_allowed(organization_id: str | None) -> bool:
    """True when the Zoho sync of this org writes the moves that it sees (CRX
    7a, task 6145).

    It needs the CRM switch with the CRM list (:func:`crm_org_allowed`) AND a
    place on ``CRM_MIRROR_JOURNEY_ORGS``, or ``*`` there. It reads the settings
    and nothing else, so a SIGHUP reload applies a flip (``docs/flag_reload.md``)."""
    if not crm_org_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_mirror_journey_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_mirror_history_orgs() -> frozenset[str]:
    """The organization ids whose old Zoho history we may read (CRX 7a)."""
    return _parse_orgs(str(get_settings().crm_mirror_history_orgs or ""))


def mirror_history_allowed(organization_id: str | None) -> bool:
    """True when the owner lets the history job read the Zoho account of this
    Mirror org (CRX 7a, task 6145). It spends the API credits of the customer.

    It needs :func:`mirror_journey_allowed`, :func:`crm_mirror_allowed` and the
    id of the org on ``CRM_MIRROR_HISTORY_ORGS``. ``*`` does not count there, so
    a yes is for one customer. It reads the settings and nothing else."""
    if not (mirror_journey_allowed(organization_id) and crm_mirror_allowed(organization_id)):
        return False
    return str(organization_id).strip().lower() in crm_mirror_history_orgs()


def import_listed() -> bool:
    """True when the list of the import names an org, so the job has work."""
    return bool(crm_import_orgs())


def import_allowed(organization_id: str | None) -> bool:
    """True when the admins of this org may import a file (CRX 6a, task 2735).

    It needs the CRM switch with the CRM list (:func:`crm_org_allowed`) AND a
    place on ``CRM_IMPORT_ORGS``, or ``*`` there. It reads the settings and
    nothing else, and no module reads it at import, so a SIGHUP reload
    applies a flip (``docs/flag_reload.md``)."""
    if not crm_org_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_import_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_bulk_edit_orgs() -> frozenset[str]:
    """The organizations that may change many records at once, lower-cased."""
    return _parse_orgs(str(get_settings().crm_bulk_edit_orgs or ""))


def bulk_edit_listed() -> bool:
    """True when the list of the bulk edit names an org, so the job has work."""
    return bool(crm_bulk_edit_orgs())


def bulk_edit_allowed(organization_id: str | None) -> bool:
    """True when the admins of this org may change many records at once (CRX 6c,
    task 6130). It needs the CRM switch with the CRM list
    (:func:`crm_org_allowed`) AND a place on ``CRM_BULK_EDIT_ORGS``, or ``*``
    there. It reads the settings and nothing else, so a SIGHUP reload applies a
    flip (``docs/flag_reload.md``)."""
    if not crm_org_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_bulk_edit_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_tags_orgs() -> frozenset[str]:
    """The organizations whose members may tag a record, lower-cased."""
    return _parse_orgs(str(get_settings().crm_tags_orgs or ""))


def tags_allowed(organization_id: str | None) -> bool:
    """True when the members of this org may tag records (CRX 6e, task 6132). It
    needs the CRM switch with the CRM list (:func:`crm_org_allowed`) AND a place
    on ``CRM_TAGS_ORGS``, or ``*`` there. It reads the settings and nothing else,
    so a SIGHUP reload applies a flip (``docs/flag_reload.md``)."""
    if not crm_org_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_tags_orgs()
    return ALL_ORGS in orgs or org in orgs


def value_groups_allowed(organization_id: str | None) -> bool:
    """True when this org groups the values of a CRM field (CRX 2b, task 6056).

    It needs the CRM switch with the CRM list (:func:`crm_org_allowed`) AND a
    place on ``CRM_VALUE_GROUPS_ORGS``, or ``*`` there. It reads the settings
    and nothing else, and no module reads it at import, so a SIGHUP reload
    applies a flip (``docs/flag_reload.md``)."""
    if not crm_org_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_value_groups_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_fill_rank_orgs() -> frozenset[str]:
    """The organization ids that get the fill rank. Empty means none."""
    return _parse_orgs(str(get_settings().crm_fill_rank_orgs or ""))


def fill_rank_allowed(organization_id: str | None) -> bool:
    """True when the fill rank and the source labels may serve this org.

    It needs the CRM switch with the CRM list (:func:`crm_org_allowed`) AND a
    place on ``CRM_FILL_RANK_ORGS``, or ``*`` there (CRM-Q17a-1).
    """
    if not crm_org_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_fill_rank_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_note_search_orgs() -> frozenset[str]:
    """The organization ids that get search by meaning. Empty means none."""
    return _parse_orgs(str(get_settings().crm_note_search_orgs or ""))


def note_search_allowed(organization_id: str | None) -> bool:
    """True when the embed step and the search by meaning may serve this org.

    It needs the CRM switch with the CRM list (:func:`crm_org_allowed`) AND a
    place on ``CRM_NOTE_SEARCH_ORGS``, or ``*`` there (CRM-Q27). It reads the
    settings and nothing else, so a dark box sends no SQL and no embed call.
    """
    if not crm_org_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_note_search_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_catalogue_orgs() -> frozenset[str]:
    """The organization ids that get the catalogue. Empty means none."""
    return _parse_orgs(str(get_settings().crm_catalogue_orgs or ""))


def catalogue_allowed(organization_id: str | None) -> bool:
    """True when the catalogue may serve this org, in any mode.

    It needs the CRM switch with the CRM list (:func:`crm_org_allowed`) AND a
    place on ``CRM_CATALOGUE_ORGS``, or ``*`` there (CRM-Q31-1). It reads the
    settings and nothing else.
    """
    if not crm_org_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_catalogue_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_questions_orgs() -> frozenset[str]:
    """The organization ids that get the open questions. Empty means none."""
    return _parse_orgs(str(get_settings().crm_questions_orgs or ""))


def questions_allowed(organization_id: str | None) -> bool:
    """True when the open questions may serve this org (CRM-Q32-1 item 10).

    It is :func:`catalogue_allowed` AND a place on ``CRM_QUESTIONS_ORGS``, or
    ``*`` there. The questions read the catalogue, so an org with no
    catalogue gets no question. It reads the settings and nothing else.
    """
    if not catalogue_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_questions_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_answer_first_orgs() -> frozenset[str]:
    """The organization ids whose chat answers first (CRM-Q33). Empty means none."""
    return _parse_orgs(str(get_settings().crm_answer_first_orgs or ""))


def answer_first_allowed(organization_id: str | None) -> bool:
    """True when the chat of this org answers first and clarifies over time
    (CRM-Q33, ``crm_platform.md`` §18.15).

    It is :func:`questions_allowed` AND a place on ``CRM_ANSWER_FIRST_ORGS``,
    or ``*`` there. The answer-first path reads the open questions, so an org
    with no questions gets none of it. It reads the settings and nothing else.
    """
    if not questions_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_answer_first_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_rule_fields_orgs() -> frozenset[str]:
    """The organization ids whose business rules may name a field (CRM-Q34-8).
    Empty means none."""
    return _parse_orgs(str(get_settings().crm_rule_fields_orgs or ""))


def rule_fields_allowed(organization_id: str | None) -> bool:
    """True when a business rule of this org may name one field (CRM-Q34-8,
    ``crm_platform.md`` §18.17.3).

    It is :func:`answer_first_allowed` AND a place on
    ``CRM_RULE_FIELDS_ORGS``, or ``*`` there, because an org with no business
    rules has none that names a field. It reads the settings only.
    """
    if not answer_first_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_rule_fields_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_long_read_orgs() -> frozenset[str]:
    """The organization ids whose totals may take a long read (CRM-Q25e
    part 5). Empty means none."""
    return _parse_orgs(str(get_settings().crm_long_read_orgs or ""))


def long_read_allowed(organization_id: str | None) -> bool:
    """True when a total of this org may run a long read of up to 180 s
    (CRM-Q25e part 5, task 2985 HRD-6, ``crm_platform.md`` §18.11).

    It needs the CRM switch with the CRM list (:func:`crm_org_allowed`) AND
    a place on ``CRM_LONG_READ_ORGS``, or ``*`` there. It reads the settings
    and nothing else, and no module reads it at import, so a SIGHUP reload
    applies a flip (``docs/flag_reload.md``)."""
    if not crm_org_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_long_read_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_digest_orgs() -> frozenset[str]:
    """The organization ids that get the weekly digest. Empty means none."""
    return _parse_orgs(str(get_settings().crm_digest_orgs or ""))


def digest_allowed(organization_id: str | None) -> bool:
    """True when the weekly digest step may run for this org.

    It needs the CRM switch with the CRM list (:func:`crm_org_allowed`) AND a
    place on ``CRM_DIGEST_ORGS``, or ``*`` there (CRM-Q28). It reads the
    settings and nothing else, so a dark box sends no SQL and no model call.
    """
    if not crm_org_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_digest_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_cutover_orgs() -> frozenset[str]:
    """The organization ids that may switch to Native (CRM-Z10b). Empty means none."""
    return _parse_orgs(str(get_settings().crm_cutover_orgs or ""))


def cutover_allowed(organization_id: str | None) -> bool:
    """True when this org may switch from the Zoho mirror to Native mode.

    It is :func:`crm_mirror_allowed` AND a place on ``CRM_CUTOVER_ORGS``, or
    ``*`` there (CRM-Z10b). It reads the settings and nothing else.
    """
    if not crm_mirror_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_cutover_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_module_find_orgs() -> frozenset[str]:
    """The organization ids that may find a field by its words (CRM-Q34-6).
    Empty means none."""
    return _parse_orgs(str(get_settings().crm_module_find_orgs or ""))


def module_find_allowed(organization_id: str | None) -> bool:
    """True when the field search may serve this org (CRM-Q34-6, task 3699).

    It needs the CRM switch with the CRM list (:func:`crm_org_allowed`) AND a
    place on ``CRM_MODULE_FIND_ORGS``, or ``*`` there. It reads the settings
    and nothing else, and no module reads it at import, so a SIGHUP reload
    applies a flip (``docs/flag_reload.md``)."""
    if not crm_org_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_module_find_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_module_reread_orgs() -> frozenset[str]:
    """The organization ids whose mirror reads each generic module in full
    once in 7 days (task 3869). Empty means none."""
    return _parse_orgs(str(get_settings().crm_module_reread_orgs or ""))


def module_reread_allowed(organization_id: str | None) -> bool:
    """True when the weekly full read and the pick-list drift check of the
    generic modules may run for this org (task 3869).

    It needs the CRM switch with the CRM list (:func:`crm_org_allowed`) AND a
    place on ``CRM_MODULE_REREAD_ORGS``, or ``*`` there. The sync runs only
    for an org that the mirror allows, so the mirror list holds too. It reads
    the settings and nothing else, and no module reads it at import, so a
    SIGHUP reload applies a flip (``docs/flag_reload.md``)."""
    if not crm_org_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_module_reread_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_mirror_age_orgs() -> frozenset[str]:
    """The organization ids whose read tools say how old the mirror is
    (CRM-Q30c). Empty means none."""
    return _parse_orgs(str(get_settings().crm_mirror_age_orgs or ""))


def mirror_age_allowed(organization_id: str | None) -> bool:
    """True when the age of the mirror may serve this org (CRM-Q30c, task 3868).

    It needs the CRM switch with the CRM list (:func:`crm_org_allowed`) AND a
    place on ``CRM_MIRROR_AGE_ORGS``, or ``*`` there. It reads the settings
    and nothing else, and no module reads it at import, so a SIGHUP reload
    applies a flip (``docs/flag_reload.md``)."""
    if not crm_org_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_mirror_age_orgs()
    return ALL_ORGS in orgs or org in orgs


def semantic_model_orgs() -> frozenset[str]:
    """The organization ids whose plan takes the semantic kinds (SEM-7).
    Empty means none."""
    return _parse_orgs(str(get_settings().semantic_model_orgs or ""))


def semantic_model_allowed(organization_id: str | None) -> bool:
    """True when the plan of this org checks and serves the kinds
    ``measure``, ``join`` and ``query`` (SEM-7, task 3737).

    It needs the CRM switch with the CRM list (:func:`crm_org_allowed`) AND a
    place on ``SEMANTIC_MODEL_ORGS``, or ``*`` there. It reads the settings
    and nothing else, and no module reads it at import, so a SIGHUP reload
    applies a flip (``docs/flag_reload.md``)."""
    if not crm_org_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = semantic_model_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_core_filter_words_orgs() -> frozenset[str]:
    """The organization ids whose core lists take the filter words
    (CRM-UI-1g). Empty means none."""
    return _parse_orgs(str(get_settings().crm_core_filter_words_orgs or ""))


def core_filter_words_allowed(organization_id: str | None) -> bool:
    """True when the lists of the four core records of this org take the
    filter words ``custom.<key><word>`` (CRM-UI-1g, task 4622).

    It needs the CRM switch with the CRM list (:func:`crm_org_allowed`) AND a
    place on ``CRM_CORE_FILTER_WORDS_ORGS``, or ``*`` there. It reads the
    settings and nothing else, and no module reads it at import, so a SIGHUP
    reload applies a flip (``docs/flag_reload.md``)."""
    if not crm_org_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_core_filter_words_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_followup_owner_orgs() -> frozenset[str]:
    """The organization ids whose "my follow-up" means the record owner
    (#1443 item 4). Empty means none."""
    return _parse_orgs(str(get_settings().crm_followup_owner_orgs or ""))


def followup_owner_allowed(organization_id: str | None) -> bool:
    """True when "my follow-up" of this org means the owner of the record and
    not the creator of the activity (#1443 item 4).

    It needs the CRM switch with the CRM list (:func:`crm_org_allowed`) AND a
    place on ``CRM_FOLLOWUP_OWNER_ORGS``, or ``*`` there. It reads the settings
    on each call, so a SIGHUP reload applies a flip (``docs/flag_reload.md``).
    Mirror mode needs no extra rule: the Zoho sync writes ``owner_email``."""
    if not organization_id or not crm_org_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_followup_owner_orgs()
    return ALL_ORGS in orgs or org in orgs


def crm_tax_id_term_orgs() -> frozenset[str]:
    """The organization ids whose admin may certify the tax id term
    (SEM-22). Empty means none."""
    return _parse_orgs(str(get_settings().crm_tax_id_term_orgs or ""))


def tax_id_term_allowed(organization_id: str | None) -> bool:
    """True when this org may certify and read the identifier term
    ``tax_id`` (SEM-22, task 4247).

    It needs the CRM switch with the CRM list (:func:`crm_org_allowed`) AND a
    place on ``CRM_TAX_ID_TERM_ORGS``, or ``*`` there. The term lives in the
    open questions, so each caller also checks :func:`questions_allowed`. It
    reads the settings and nothing else, and no module reads it at import,
    so a SIGHUP reload applies a flip (``docs/flag_reload.md``)."""
    if not crm_org_allowed(organization_id):
        return False
    org = str(organization_id).strip().lower()
    orgs = crm_tax_id_term_orgs()
    return ALL_ORGS in orgs or org in orgs


async def require_crm_enabled(
    user: Annotated[UserContext, Depends(get_current_user)],
) -> None:
    """404 unless the caller's organization may reach the CRM.

    It reads ``user.organization_id`` and nothing else from the request.
    """
    if not crm_org_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")


async def require_field_studio(
    user: Annotated[UserContext, Depends(get_current_user)],
) -> None:
    """404 unless the field studio may serve the caller's organization.

    It reads ``user.organization_id`` and nothing else from the request.
    """
    if not field_studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")


async def require_crm_pipelines(
    user: Annotated[UserContext, Depends(get_current_user)],
) -> None:
    """404 unless the caller's organization may create a pipeline (CRM-M3a).

    It runs before the admin floor, so a dark org gets 404 and never 403. It
    reads ``user.organization_id`` and nothing else from the request.
    """
    if not pipelines_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")


async def require_crm_stage_edit(
    user: Annotated[UserContext, Depends(get_current_user)],
) -> None:
    """404 unless the caller's organization edits the stages of one pipeline
    (CRM-M3c). It runs before the admin floor, so a dark org gets 404."""
    if not stage_edit_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")


async def require_crm_setup_chat(
    user: Annotated[UserContext, Depends(get_current_user)],
) -> None:
    """404 unless the caller's organization sets up the CRM in a chat (CRM-SET).
    It runs before the admin floor, so a dark org gets 404 and never 403."""
    if not setup_chat_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")


async def require_crm_forms(
    user: Annotated[UserContext, Depends(get_current_user)],
) -> None:
    """404 unless the caller's organization gets web forms (CRM-FORMS S2).

    It is a dependency of each ``/crm/forms`` route, so it runs before the
    admin check (403) and before FastAPI reads a query value or a body. A
    dark org gets 404 for any request. It reads ``user.organization_id`` and
    nothing else from the request.
    """
    if not forms_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")


async def require_crm_funnel(
    user: Annotated[UserContext, Depends(get_current_user)],
) -> None:
    """404 unless the caller's organization gets the funnel (CRX 4c).

    It is a dependency of each route, so it runs before FastAPI checks a
    query value. A dark org gets 404 for any request, also a bad one. It
    reads ``user.organization_id`` and nothing else from the request.
    """
    if not funnel_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")


async def require_crm_flow(
    user: Annotated[UserContext, Depends(get_current_user)],
) -> None:
    """404 unless the caller's organization gets the flow charts (CRX 5c).

    It is a dependency of each route, so it runs before FastAPI checks a query
    value. It reads ``user.organization_id`` and nothing else from the request.
    """
    if not flow_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")


async def require_crm_cohorts(
    user: Annotated[UserContext, Depends(get_current_user)],
) -> None:
    """404 unless the caller's organization gets the two reports (CRX 5d).

    It is a dependency of each route, so it runs before FastAPI checks a
    query value. It reads ``user.organization_id`` and nothing else.
    """
    if not cohorts_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")


async def require_company_map(
    user: Annotated[UserContext, Depends(get_current_user)],
) -> None:
    """404 unless the caller's organization gets the Company map (MAP-3).

    It is a dependency of each route, so it runs before FastAPI checks a
    query value. It reads ``user.organization_id`` and nothing else.
    """
    if not company_map_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")


async def require_saved_funnels(
    user: Annotated[UserContext, Depends(get_current_user)],
) -> None:
    """404 unless the caller's organization saves funnels (CRX 5e).

    It is a dependency of each pin route. It reads ``user.organization_id`` and
    nothing else from the request.
    """
    if not saved_funnels_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")


async def require_journey_strip(
    user: Annotated[UserContext, Depends(get_current_user)],
) -> None:
    """404 unless the caller's organization gets the journey strip (CRX 5a).

    It is a dependency of each route. It reads ``user.organization_id`` and
    nothing else from the request.
    """
    if not journey_strip_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")


async def require_form_landing(
    user: Annotated[UserContext, Depends(get_current_user)],
) -> None:
    """404 unless the forms of the caller's organization may be a landing page
    (CRM-FORMS WF-4). It is a dependency of the upload of a picture, after
    :func:`require_crm_forms`, so a dark org gets the same 404."""
    if not form_landing_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")


async def require_form_pictures(
    user: Annotated[UserContext, Depends(get_current_user)],
) -> None:
    """404 unless a form of the caller's organization may show a picture: on a
    landing page (WF-4), or in the look ``picture`` (WF-3e). A dark org gets the
    same 404 as with no forms."""
    if not (form_landing_allowed(user.organization_id) or form_kit_allowed(user.organization_id)):
        raise HTTPException(status_code=404, detail="Not Found")


async def require_form_retry(
    user: Annotated[UserContext, Depends(get_current_user)],
) -> None:
    """404 unless a failed form answer of the caller's organization can run
    again (CRM-FORMS UX-1b2). A dark org gets the same 404 as with no forms."""
    if not form_retry_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")


async def require_form_draft(
    user: Annotated[UserContext, Depends(get_current_user)],
) -> None:
    """404 unless the live forms of the caller's organization keep a draft
    (CRM-FORMS WF-3c). It runs after :func:`require_crm_forms`, before the admin
    check and before FastAPI reads a value, so a dark org gets the same 404."""
    if not form_draft_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")


async def require_crm_products(
    user: Annotated[UserContext, Depends(get_current_user)],
) -> None:
    """404 unless the caller's organization gets the catalog product (OPM-1b).

    It is a dependency of each route, so it runs before FastAPI checks a
    query value. A dark org gets 404 for any request, also a bad one. It
    reads ``user.organization_id`` and nothing else from the request.
    """
    if not products_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")


async def require_crm_modules(
    user: Annotated[UserContext, Depends(get_current_user)],
) -> None:
    """404 unless the caller's organization may make CRM modules (CRX-1a).

    It is a dependency of each POST, so it runs before the admin check (403)
    and before the handler reads the body. A dark org gets 404 for any
    request. It reads ``user.organization_id`` and nothing else from the
    request.
    """
    if not modules_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")


async def require_crm_value_groups(
    user: Annotated[UserContext, Depends(get_current_user)],
) -> None:
    """404 unless the caller's organization groups values (CRX 2b).

    It is a dependency of each route, so it runs before the admin check (403)
    and before the handler reads the body. A dark org gets 404 for any
    request. It reads ``user.organization_id`` and nothing else from the
    request.
    """
    if not value_groups_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")


async def require_crm_import(
    user: Annotated[UserContext, Depends(get_current_user)],
) -> None:
    """404 unless the caller's organization may import a file (CRX 6a).

    It is a dependency of each route, so it runs before the admin check (403)
    and before the handler reads the body. A dark org gets 404 for any
    request. It reads ``user.organization_id`` and nothing else from the
    request.
    """
    if not import_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")


async def require_crm_bulk_edit(
    user: Annotated[UserContext, Depends(get_current_user)],
) -> None:
    """404 unless the caller's organization may change many records at once (CRX
    6c). It runs before the admin check (403) and before the handler reads the
    body. It reads ``user.organization_id`` and nothing else from the request.
    """
    if not bulk_edit_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")


async def require_crm_tags(
    user: Annotated[UserContext, Depends(get_current_user)],
) -> None:
    """404 unless the caller's organization may tag records (CRX 6e). It runs
    before the admin check (403) and before the handler reads the body. It reads
    ``user.organization_id`` and nothing else from the request."""
    if not tags_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")


async def require_crm_lead_points(
    user: Annotated[UserContext, Depends(get_current_user)],
) -> None:
    """404 unless the caller's organization has the points of a lead (CRX 10c).
    It reads ``user.organization_id`` and nothing else from the request."""
    if not lead_points_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")


async def require_crm_prices(
    user: Annotated[UserContext, Depends(get_current_user)],
) -> None:
    """404 unless the caller's organization has the prices of the products (CRX
    10f-1). It runs before FastAPI checks a query value or reads a body. It reads
    ``user.organization_id`` and nothing else from the request."""
    if not prices_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")


async def require_crm_quotes(
    user: Annotated[UserContext, Depends(get_current_user)],
) -> None:
    """404 unless the caller's organization makes quotes on a deal (CRX 10g-1). It runs
    before the handler reads the body or a path id. It reads ``user.organization_id``
    and nothing else from the request."""
    if not quotes_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")


async def require_crm_price_lists(
    user: Annotated[UserContext, Depends(get_current_user)],
) -> None:
    """404 unless the caller's organization has price lists (CRX 10k-1). It runs before
    the handler reads the body or a path id. It reads ``user.organization_id`` and
    nothing else from the request."""
    if not price_lists_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")


async def require_crm_recycle_bin(
    user: Annotated[UserContext, Depends(get_current_user)],
) -> None:
    """404 unless the caller's organization has a Recycle bin (CRX 6d). It runs
    before the admin check. It reads ``user.organization_id`` and nothing else."""
    if not recycle_bin_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")


async def require_crm_targets(
    user: Annotated[UserContext, Depends(get_current_user)],
) -> None:
    """404 unless the caller's organization has the targets (CRX 9c). It runs
    before the admin check and before the handler reads the body. It reads
    ``user.organization_id`` and nothing else from the request."""
    if not targets_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")


async def require_crm_merge(
    user: Annotated[UserContext, Depends(get_current_user)],
) -> None:
    """404 unless the caller's organization merges records (CRX 6b). It runs before
    the admin check. It reads ``user.organization_id`` and nothing else."""
    if not merge_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")


async def require_crm_places(
    user: Annotated[UserContext, Depends(get_current_user)],
) -> None:
    """404 unless the caller's organization has a place on each record (CRX
    11a). It runs before FastAPI checks a query value. It reads
    ``user.organization_id`` and nothing else."""
    if not places_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")


async def require_crm_map(
    user: Annotated[UserContext, Depends(get_current_user)],
) -> None:
    """404 unless the caller's organization gets the Map layout (CRX 11d). It
    reads ``user.organization_id`` and nothing else."""
    if not map_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")


async def require_crm_lead_assign(
    user: Annotated[UserContext, Depends(get_current_user)],
) -> None:
    """404 unless the caller's organization sets the rules of a new lead's owner
    (CRX 10b). It runs before the admin check. It reads ``user.organization_id``
    and nothing else."""
    if not lead_assign_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")


async def require_crm_mirror(
    user: Annotated[UserContext, Depends(get_current_user)],
) -> None:
    """404 unless the mirror may serve the caller's organization.

    It reads ``user.organization_id`` and nothing else from the request.
    """
    if not crm_mirror_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")


async def require_crm_cutover(
    user: Annotated[UserContext, Depends(get_current_user)],
) -> None:
    """404 unless the caller's organization may switch to Native (CRM-Z10b).

    It reads ``user.organization_id`` and nothing else from the request.
    """
    if not cutover_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")
