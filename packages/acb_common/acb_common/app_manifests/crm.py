"""The CRM manifest: every ``/crm`` route, and what each door does with it.

Spec: ``project-docs/specs/crm_conversational.md`` §8 (CRM-M2a) and
``external_agent_access.md`` §19.9 (the classes), §19.3 and D136.1. Board
row WS-CRM (CRM-M2a, task 2047).

**One manifest for the CRM.** CRM-M2a builds this table with the door off.
Each row is ``off_door``, so the MCP door serves no CRM op. MCP-P2a (task
866) sets the door op of each row, and it adds ``CRM`` to ``APPS``. It does
not build this table again.

**What a row says.** Each row of class A, B or C names the chat tool that
does it, or the slice of the CRM-M2 table that plans one (``planned``). A
row of class X carries the reason why no door reaches it. Class X is for a
route that no chat tool should ever send: a provider sign-in, a download, the
four admin acts of task 3959 (``_ADMIN_ACT``), and a page or an image of a web
form for the browser whose link a read tool gives (``_FORM_PAGE``, task 5352).
Each other setup write is
class B or C, because the owner rule of chat parity (2026-11-01) gives the
chat a tool for it.

**The fence.** ``tests/unit/test_crm_ui_actions.py`` walks the real CRM
router and fails on a route with no row, on a row with no route, on a client
request with no row, and on a tool that the table names but its source does
not send. It also holds the count of planned rows to a ceiling that only
goes down. ``acb_skills.chat_parity`` decides each ``/api/crm`` action from
these rows, as it does for Knowledge.
"""

from __future__ import annotations

from acb_common.app_manifests.base import App, Route

#: The door is off for every row (CRM-M2a). MCP-P2a replaces each reason.
_DOOR_READ = (
    "CRM-M2a builds this table with the door off. MCP-P2a sets the door op of "
    "this row."
)
_DOOR_WRITE = (
    "CRM-M2a builds this table with the door off. MCP-P2a sets the door op of "
    "this row, and a write waits for the approval of the member (AD-18)."
)

#: §19.9: the setup of the CRM is an admin act in CRM settings.
_SETUP = (
    "§19.9 and D134: an admin sets up the CRM in CRM settings. The door stays "
    "off until MCP-P2a decides this row."
)

#: D134.2: a person answers the questions and the suggestions of the AI.
_DECISION = (
    "D134.2: a person answers the questions and the suggestions of the AI in "
    "CRM. The door stays off until MCP-P2a decides this row."
)

#: AD-11: a route that runs a model stays off the door.
_AI_RUN = "AD-11: this route runs a model, so it stays off the door."

#: §19.9: a saved view is the member's own screen.
_VIEW = (
    "§19.9: a saved view is the screen of the member. The door stays off until "
    "MCP-P2a decides this row."
)

_FUNNEL_PIN = (
    "CRX 5e: a pin puts a saved funnel on the CRM Home of the member who looks at "
    "it. It is a choice of the screen, and it changes no CRM data."
)

#: §19.11: the connection to Zoho, the sync, the import, the cutover and the reset.
_CONNECTION = (
    "§19.11: connect, sync, import, cut over and reset are not for an outside "
    "agent. The door stays off."
)

#: P-3g (task 3957): the CSV file of a list is a download of the app's Export
#: menu, the exempt kind ``download``. The chat makes the same records as a
#: file with make_document (DOC-6), and the rows never pass through the model.
#: An outside agent reads the records through the door's own ops.
_CSV = (
    "The CSV file of a list is a download of the app's Export menu. The chat "
    "makes the same records as a file with make_document (format spreadsheet, "
    "chat_parity.md DOC-6), so no row passes through the model."
)

#: P-3h (task 3958, owner answer e060acd8, 2026-12-01): the stage import reads
#: Zoho with the global env credential of ``apps/services/ingestion/ingestion/sources/zoho/client.py``
#: (``ZOHO_REFRESH_TOKEN``), not with the tenant's own token. Its
#: ``?apply=true`` is an owner gate (``work_plan.md`` §6 (d)).
_STAGE_IMPORT = (
    "The Zoho stage import reads Zoho with the global env credential "
    "(apps/services/ingestion/ingestion/sources/zoho/client.py, "
    "ZOHO_REFRESH_TOKEN), not with the "
    "tenant's own token, and its apply=true is an owner gate (work_plan.md "
    "§6 (d)). Owner answer e060acd8 on task 3958."
)

#: DOC-6: the Excel file of a CRM query. No UI action sends it. The platform
#: tool make_document (format spreadsheet) calls it, and the door does not.
_SPREADSHEET = (
    "The Excel file of a CRM query is for make_document (format spreadsheet, "
    "chat_parity.md DOC-6), which calls it as the member. An outside agent "
    "reads the records through the door's own ops."
)

#: Task 4139: the Excel file of a list is a download of the Export menu. The
#: chat makes the same file with make_document (format spreadsheet).
_EXCEL = (
    "The Excel file of a list is a download of the app's Export menu. The chat "
    "makes Excel with make_document (format spreadsheet, chat_parity.md DOC-6)."
)

#: P-3i (task 3959, the recommended option of question 61a5bd20): the cutover
#: start spends Zoho API credits on a full final run. The switch to Native has
#: no way back and revokes the Zoho token. The reset deletes every CRM record
#: and disconnects Zoho. The settings PATCH writes the access rule, and its
#: mode reset deletes setup data.
_ADMIN_ACT = (
    "Destructive or an access write: an admin does it in CRM settings. The chat "
    "has no tool for it, and no door reaches it."
)

#: CRM-FORMS S13b (task 5349, S13 build notes B1 and B2): the approval of
#: the thank-you mail is the act of the mailbox owner in the form editor.
_MAIL_APPROVAL = (
    "S13 build notes B1 and B2: only the CRM admin who owns the mailbox "
    "approves the text of the thank-you mail, in the form editor. The chat has "
    "no tool for it, and no door reaches it."
)

#: CRM-M10 S10b (task 5352, owner answer a235d46f on task 4943, point 3): the
#: preview page and the QR image of a form stay in the app. The chat gives
#: their links, and no chat tool sends them.
_FORM_PAGE = (
    "A page or an image for the browser. crm_get_form and crm_form_embed give "
    "its link."
)

#: The preview of a form with edits that are not saved (WF-1a, task 5891).
_FORM_DRAFT = (
    "A page for the browser: the form as the member types it, before the save. "
    "The chat has no unsaved form. Its card shows each value before the write."
)

#: CRM-M10-UX-1b2 (task 5568): the try of an admin on one failed answer.
_FORM_AGAIN = (
    "A CRM admin runs one failed answer again, on that answer in the Results tab. "
    "The chat reads no answer of a visitor, so it cannot show which one it would run."
)

#: The discard of the draft of a live form (WF-3c, task 6092).
_FORM_VERSION = (
    "The History panel of the editor draws one old version of a form. The chat names "
    "the versions with crm_get_form, and crm_restore_form puts one in the draft."
)
_FORM_DISCARD = (
    "The editor button that drops the changes of a live form that nobody published. "
    "It loses work, so the person presses it. The chat changes a value back with "
    "crm_update_form."
)

#: The exempt kind ``download`` of the chat parity table.
_DOWNLOAD = (
    "The ZIP file of every CRM record is a download for the browser. The chat "
    "reads the records."
)

#: The exempt kind ``oauth`` of the chat parity table.
_OAUTH = (
    "The Zoho sign-in is an act of the member in the browser (§19.11). The "
    "chat does not sign in to a provider."
)

#: WS-PKG PKG-14a: the dark door of the extension values of a package.
_PACKAGE_FIELDS = (
    "WS-PKG PKG-14a: the dark door of the extension values of a package "
    "(package_host.md §8.3). No chat tool reaches it yet. PKG-14b adds the "
    "tool with the record sheet, and moves this row."
)

#: OI-6b-5a: the picture of a product, dark behind CRM_QUOTES_ORGS.
_PICTURES = (
    "OI-6b-5a: the picture of a product (organization_identity.md §4a). It is a file that a "
    "member picks on the Products tab, and the chat takes no file for it."
)
#: WS-OPS OPM-1b: the dark catalog product, behind CRM_PRODUCTS_ORGS.
_PRODUCTS = (
    "WS-OPS OPM-1b: the dark catalog product (operations_apps.md §5.1). CRX 10f-1 "
    "gives the list a screen (the Products tab) and the chat tool crm_list_products. "
    "No screen makes a product yet, so no chat tool does. The slice that adds that "
    "screen adds the tool, and moves this row."
)
#: CRX 10f-1 (task 6199): the price list file, dark behind CRM_PRICES_ORGS.
_PRICE_IMPORT = (
    "CRX 10f-1: an Excel price list is a file upload on the Products tab "
    "(crm_complete.md 10f). A chat tool sends no file, as for the CSV import. A "
    "member adds one price in the chat with crm_add_price."
)

#: CRX 10g-2 (task 7295): the lines of one quote, on the deal, behind CRM_QUOTES_ORGS.
_QUOTES = (
    "CRX 10g-2: a member changes the lines of a quote on the deal, where each price and "
    "each sum shows (crm_complete.md 10g). The chat makes a draft and lists the quotes "
    "of a deal (crm_make_quote and crm_deal_quotes). It changes and deletes no line of money."
)
#: CRX 10g-3 (task 7296): the PDF of one quote.
_QUOTE_PDF = (
    "CRX 10g-3: the download of a quote ends its changes, so a member reads the lines and "
    "the sums on the deal first (crm_complete.md 10g). The file has the bank account of the "
    "company, and a chat keeps its files. The chat gives the version and the id of a quote "
    "(crm_deal_quotes), and says that somebody downloaded it."
)
#: CRX 10g-5 (task 7298): the next version of a quote, and a copy to another deal.
_QUOTE_NEXT = (
    "CRX 10g-5: a member sees the old and the new price of each line side by side, and picks "
    "one of the two (crm_complete.md 10g). No chat card holds that table. The chat makes a "
    "new draft (crm_make_quote), says which version replaced another one (crm_deal_quotes), and "
    "ends the changes of no version."
)

#: CRX 10j-4 (task 7564): the quote templates.
_QUOTE_TEMPLATES = (
    "CRX 10j-4: an admin saves a quote that is on the screen as a template, and a member picks "
    "one on the deal, where each line and each price shows (crm_complete.md 10j). The chat makes "
    "a draft from the products that the member names (crm_make_quote)."
)

_PRICE_LISTS = (
    "CRX 10k-1: an admin sets the prices of a list on the screen, where each price, quantity "
    "and day shows together (crm_complete.md 10k). A chat that changes a dealer price by a "
    "misread number costs money, so no tool writes one."
)

#: CRX-1a (task 2734): the dark modules that a company makes, behind
#: CRM_MODULES_ORGS. A row with this reason has no chat tool yet.
_OWN_MODULES = (
    "CRX-1a: the dark modules that a company makes (crm_conversational.md "
    "CRM-M10). The create and the add have chat tools (CRX-1b). The change of the stages and "
    "the delete of a record have none yet, and the slice that adds one moves the row."
)

#: CRX 5c (task 6113): the dark flow charts, behind CRM_FLOW_ORGS.
_FLOW = (
    "CRX 5c: the dark flow chart and the cumulative flow, for the Reports tab (crm_complete.md "
    "§7a). The chat says the numbers of the same cohort through crm_funnel."
)
#: CRX 5d (task 6126): the records behind one number, behind CRM_COHORTS_ORGS.
_COHORTS = (
    "CRX 5d: the dark list of the records behind one number of Leads by month or of Which "
    "source pays (crm_complete.md §7a). The screen opens it. The chat tool crm_funnel says "
    "the numbers of the two reports and reads no record of them."
)
#: MAP-3 (task 5812): the sales stretch of the Company map, behind COMPANY_MAP_ORGS.
_COMPANY_MAP = (
    "MAP-3: the dark sales stretch of the Company map and the records behind one leak "
    "(proactive_agent.md §13.10). The Company map page reads it. It adds no chat tool: "
    "'Ask Mira about this' opens the chat with the leak named, and the chat reads the same "
    "deals and leads through crm_funnel and crm_aggregate."
)
#: CRX 2b (task 6056): the value groups of a field, behind CRM_VALUE_GROUPS_ORGS.
#: An approved group changes each count of the company, so an admin sets it up
#: on the screen. The chat reads the approved groups in ``crm_aggregate``,
#: ``crm_list_records`` and ``crm_list_fields``.
_VALUE_GROUPS = (
    "CRX 2b: a CRM admin makes, approves and deletes the value groups in CRM settings. A group "
    "changes each count of the company, so the chat has no tool for it. The chat counts an "
    "approved group through crm_aggregate, and no door reaches this route."
)
#: CRX 6a (task 2735): the import of a file, behind CRM_IMPORT_ORGS. It makes up to
#: 10,000 records at once, so an admin does it on the screen, where the duplicates show.
_IMPORTS = (
    "CRX 6a: a CRM admin imports a CSV or an Excel file in CRM settings. One import makes "
    "up to 10,000 records, so the chat has no tool for it, and no door reaches this route."
)
#: CRX 6c (task 6130): one change of many records, behind CRM_BULK_EDIT_ORGS.
_BULK = (
    "CRX 6c: a CRM admin ticks the rows of a list and changes one field of all of them. One "
    "run changes up to 10,000 records, so the chat has no tool for it, and no door reaches it."
)
#: CRX 10b (task 6195): the rules of a new lead's owner, behind CRM_LEAD_ASSIGN_ORGS.
_LEAD_ASSIGN = (
    "CRX 10b: a CRM admin sets the rules that give a new lead its owner, in CRM settings. "
    "The chat reads why a lead has its owner on the lead itself, and writes no rule. No "
    "door reaches this route."
)
#: CRX 11a (task 6240): the place lookup of the record form, behind CRM_PLACES_ORGS.
_PLACES = (
    "CRX 11a: the record form asks for the place of one PIN code, or for the cities that "
    "start with some letters, while a person types. The record write fills the same place "
    "from the same files, so a chat turn needs no lookup: create_lead and crm_update_record "
    "take a place (CRX 11a-c). No door reaches this route."
)
#: CRX 11d (task 6243): the points of the Map layout, behind CRM_MAP_ORGS.
_MAP = (
    "CRX 11d: the Map layout draws the places of the filtered list as pins and bubbles, and "
    "the screen needs the points of the view. These are the same records as the list with the "
    "same filters, and the chat reads the list. The chat counts by place with the place "
    "filters of search_crm (CRX 11a-c). No door reaches this route."
)
#: STU-MAPS MAPS-1b-i (task 6256): the points of the records that the chat names,
#: behind MAPS_ORGS and CRM_PLACES_ORGS. The chat tool ``show_map`` reads it.
_MAP_CHAT = (
    "STU-MAPS MAPS-1b-i: the chat card of a map needs the points of the records that the "
    "chat names. A screen reads the Map layout. No door reaches this route yet."
)
#: CRX 6e (task 6132): the tags of the records, behind CRM_TAGS_ORGS.
_TAGS = (
    "CRX 6e: a member tags a record on its page, and an admin renames a tag on the Settings "
    "screen. The chat filters a list and a total by a tag, with the custom filter `~tag` of "
    "the field list, and it writes none. No door reaches this route."
)
#: CRX 10c (task 6190): the points of a lead, behind CRM_LEAD_POINTS_ORGS. The list of the
#: chat reads the same sort through the Leads list, so these two routes are the screen's.
_LEAD_POINTS = (
    "CRX 10c: a CRM admin reads and sets the points of a lead on the screen. The act is of "
    "one person, so the chat has no tool for it, and no door reaches this route."
)
#: CRX 6d (task 6114): the Recycle bin, behind CRM_RECYCLE_BIN_ORGS. The chat deletes a
#: record on a card. A person puts one back, or removes it for good, on the screen.
_RECYCLE = (
    "CRX 6d: a CRM admin lists the deleted records, puts one back, or removes it for good in "
    "CRM settings. Each act is of one person on the screen, so the chat has no tool for it, "
    "and no door reaches this route."
)
#: CRX 9c (task 6151): the targets, behind CRM_TARGETS_ORGS. A CRM admin sets one in CRM
#: settings, and a member reads the line on the CRM Home and in the Owners report.
_TARGETS = (
    "CRX 9c: a CRM admin sets a target in CRM settings, and a member reads it on the CRM Home "
    "and in the Owners report. The slice builds no chat tool, so no door reaches this route."
)
#: CRX 6b (task 6131): duplicates and merge, behind CRM_MERGE_ORGS. An admin reads the
#: two records side by side first, so it is an act on the screen.
_MERGE = (
    "CRX 6b: a CRM admin compares two records in CRM settings and merges them. A merge moves "
    "each row of one record to the other, so the chat has no tool for it in this slice, and "
    "no door reaches this route."
)
#: BRAIN-8b-2: the columns that a table view of a Studio app may show of each list.
_LEAD_COLUMNS: tuple[tuple[str, str, str], ...] = (
    ("lead_name", "Lead", "text"),
    ("status_name", "Status", "text"),
    ("organization_name", "Organization", "text"),
    ("email", "Email", "text"),
    ("phone", "Phone", "text"),
    ("lead_source", "Source", "text"),
    ("owner_email", "Owner", "person"),
    ("last_activity_at", "Last activity", "datetime"),
    ("created_at", "Created", "datetime"),
)
_DEAL_COLUMNS: tuple[tuple[str, str, str], ...] = (
    ("name", "Deal", "text"),
    ("status_name", "Stage", "text"),
    ("organization_name", "Organization", "text"),
    ("amount", "Amount", "money"),
    ("probability", "Probability", "percent"),
    ("expected_close_date", "Expected close", "date"),
    ("next_step", "Next step", "text"),
    ("owner_email", "Owner", "person"),
    ("last_activity_at", "Last activity", "datetime"),
    ("created_at", "Created", "datetime"),
)
_CONTACT_COLUMNS: tuple[tuple[str, str, str], ...] = (
    ("first_name", "First name", "text"),
    ("last_name", "Last name", "text"),
    ("title", "Job title", "text"),
    ("email", "Email", "text"),
    ("phone", "Phone", "text"),
    ("owner_email", "Owner", "person"),
    ("last_activity_at", "Last activity", "datetime"),
    ("created_at", "Created", "datetime"),
)
_ORGANIZATION_COLUMNS: tuple[tuple[str, str, str], ...] = (
    ("name", "Organization", "text"),
    ("industry", "Industry", "text"),
    ("phone", "Phone", "text"),
    ("email", "Email", "text"),
    ("owner_email", "Owner", "person"),
    ("last_activity_at", "Last activity", "datetime"),
    ("created_at", "Created", "datetime"),
)
CRM = App(
    id="crm",
    name="CRM",
    reach="The leads, deals, contacts and organizations that the member can read.",
    pane="/crm",
    feature="crm",
    router="gateway.routes.crm",
    routes=(
        # ── records ──
        Route("GET", "/crm/leads", "search_crm", "A",
              also=("crm_list_records",), off_door=_DOOR_READ, sandbox=True,
              studio_op="list_leads", studio_title="List the CRM leads that you can read",
              studio_columns=_LEAD_COLUMNS),
        Route("GET", "/crm/leads/{record_id}", "get_record", "A",
              also=("crm_get_record",), off_door=_DOOR_READ, sandbox=True,
              studio_op="get_lead", studio_title="Read one CRM lead"),
        # SBX-2b-1 (task 6104): the member's own mail, counted at the door.
        Route("GET", "/crm/leads/{record_id}/timeline", "get_timeline", "A",
              off_door=_DOOR_READ, sandbox=True),
        # CRX 8a (task 6141): the chat reads the same tasks through get_timeline, whose
        # handler runs the one function ``tasks_of``. A script reads none of them.
        Route("GET", "/crm/leads/{record_id}/tasks", "get_timeline", "A",
              off_door=_DOOR_READ),
        # CRX 5f (task 6105 built the route): the chat reads the same journey
        # through get_timeline, whose handler runs the one function ``journey_of``.
        Route("GET", "/crm/leads/{record_id}/journey", "get_timeline", "A",
              off_door=_DOOR_READ, sandbox=True),
        Route("POST", "/crm/leads/{record_id}/activities", "log_activity", "B",
              off_door=_DOOR_WRITE, sandbox_write=True),
        Route("PATCH", "/crm/leads/{record_id}", "crm_update_record", "B", off_door=_DOOR_WRITE,
              sandbox_write=True),
        # P-3g (task 3957): the delete, on one card, on `_LISTED_WRITES`.
        Route("DELETE", "/crm/leads/{record_id}", "crm_delete_record", "C",
              off_door=_DOOR_WRITE),
        Route("POST", "/crm/leads", "create_lead", "B", off_door=_DOOR_WRITE, sandbox_write=True),
        Route("GET", "/crm/export/leads.csv", "", "X", reason=_CSV),
        Route("GET", "/crm/export/leads.xlsx", "", "X", reason=_EXCEL),
        Route("GET", "/crm/deals", "search_crm", "A",
              also=("crm_list_records",), off_door=_DOOR_READ, sandbox=True,
              studio_op="list_deals", studio_title="List the CRM deals that you can read",
              studio_columns=_DEAL_COLUMNS),
        Route("GET", "/crm/deals/{record_id}", "get_record", "A",
              also=("crm_get_record",), off_door=_DOOR_READ, sandbox=True,
              studio_op="get_deal", studio_title="Read one CRM deal"),
        # SBX-2b-1 (task 6104): the member's own mail, counted at the door.
        Route("GET", "/crm/deals/{record_id}/timeline", "get_timeline", "A",
              off_door=_DOOR_READ, sandbox=True),
        Route("GET", "/crm/deals/{record_id}/tasks", "get_timeline", "A",
              off_door=_DOOR_READ),
        Route("GET", "/crm/deals/{record_id}/journey", "get_timeline", "A",
              off_door=_DOOR_READ, sandbox=True),
        Route("POST", "/crm/deals/{record_id}/activities", "log_activity", "B",
              off_door=_DOOR_WRITE, sandbox_write=True),
        # BRAIN-8c: no owner, company, pipeline or custom field from a Studio app.
        Route("PATCH", "/crm/deals/{record_id}", "crm_update_record", "B", off_door=_DOOR_WRITE,
              sandbox_write=True, studio_write="update_deal", studio_write_title="Change a CRM deal",
              studio_write_keys=("name", "status_id", "amount", "currency", "probability",
                                 "expected_close_date", "lost_reason_id", "lost_note",
                                 "next_step", "description"),
              studio_write_notes=(
                  ("amount", "A number with at most two decimals."),
                  ("currency", "A code of three letters, for example INR."),
                  ("probability", "A whole number from 0 to 100."),
                  ("expected_close_date", "A date as YYYY-MM-DD."),
                  ("lost_reason_id", "A move to a lost stage needs a lost reason."))),
        # P-3g (task 3957): the delete, on one card, on `_LISTED_WRITES`.
        Route("DELETE", "/crm/deals/{record_id}", "crm_delete_record", "C",
              off_door=_DOOR_WRITE),
        Route("POST", "/crm/deals", "", "B", planned="CRM-M2c", off_door=_DOOR_WRITE,
              sandbox_write=True),
        Route("GET", "/crm/export/deals.csv", "", "X", reason=_CSV),
        Route("GET", "/crm/export/deals.xlsx", "", "X", reason=_EXCEL),
        Route("GET", "/crm/contacts", "search_crm", "A",
              also=("crm_list_records",), off_door=_DOOR_READ, sandbox=True,
              studio_op="list_contacts", studio_title="List the CRM contacts that you can read",
              studio_columns=_CONTACT_COLUMNS),
        Route("GET", "/crm/contacts/{record_id}", "get_record", "A",
              also=("crm_get_record",), off_door=_DOOR_READ, sandbox=True,
              studio_op="get_contact", studio_title="Read one CRM contact"),
        # SBX-2b-1 (task 6104): the member's own mail, counted at the door.
        Route("GET", "/crm/contacts/{record_id}/timeline", "get_timeline", "A",
              off_door=_DOOR_READ, sandbox=True),
        Route("GET", "/crm/contacts/{record_id}/tasks", "get_timeline", "A",
              off_door=_DOOR_READ),
        Route("POST", "/crm/contacts/{record_id}/activities", "log_activity", "B",
              off_door=_DOOR_WRITE, sandbox_write=True),
        Route("PATCH", "/crm/contacts/{record_id}", "crm_update_record", "B", off_door=_DOOR_WRITE,
              sandbox_write=True),
        # P-3g (task 3957): the delete, on one card, on `_LISTED_WRITES`.
        Route("DELETE", "/crm/contacts/{record_id}", "crm_delete_record", "C",
              off_door=_DOOR_WRITE),
        Route("POST", "/crm/contacts", "", "B", planned="CRM-M2c", off_door=_DOOR_WRITE,
              sandbox_write=True),
        Route("GET", "/crm/export/contacts.csv", "", "X", reason=_CSV),
        Route("GET", "/crm/export/contacts.xlsx", "", "X", reason=_EXCEL),
        Route("GET", "/crm/organizations", "search_crm", "A",
              also=("crm_list_records",), off_door=_DOOR_READ, sandbox=True,
              studio_op="list_organizations", studio_title="List the CRM organizations that you can read",
              studio_columns=_ORGANIZATION_COLUMNS),
        Route("GET", "/crm/organizations/{record_id}", "get_record", "A",
              also=("crm_get_record",), off_door=_DOOR_READ, sandbox=True,
              studio_op="get_organization", studio_title="Read one CRM organization"),
        # SBX-2b-1 (task 6104): the member's own mail, counted at the door.
        Route("GET", "/crm/organizations/{record_id}/timeline", "get_timeline", "A",
              off_door=_DOOR_READ, sandbox=True),
        Route("GET", "/crm/organizations/{record_id}/tasks", "get_timeline", "A",
              off_door=_DOOR_READ),
        Route("POST", "/crm/organizations/{record_id}/activities", "log_activity", "B",
              off_door=_DOOR_WRITE, sandbox_write=True),
        Route("PATCH", "/crm/organizations/{record_id}", "crm_update_record", "B",
              off_door=_DOOR_WRITE, sandbox_write=True),
        # P-3g (task 3957): the delete, on one card, on `_LISTED_WRITES`.
        Route("DELETE", "/crm/organizations/{record_id}", "crm_delete_record", "C",
              off_door=_DOOR_WRITE),
        Route("POST", "/crm/organizations", "", "B", planned="CRM-M2c", off_door=_DOOR_WRITE,
              sandbox_write=True),
        Route("GET", "/crm/export/organizations.csv", "", "X", reason=_CSV),
        Route("GET", "/crm/export/organizations.xlsx", "", "X", reason=_EXCEL),
        Route("GET", "/crm/export/all.zip", "", "X", reason=_DOWNLOAD),
        Route("GET", "/crm/export/workbook.xlsx", "", "X", reason=_SPREADSHEET),
        # ── package_fields.py (WS-PKG PKG-14a, dark behind PACKAGE_HOST_ORGS) ──
        Route("GET", "/crm/leads/{record_id}/package-fields", "", "X", reason=_PACKAGE_FIELDS),
        Route("PUT", "/crm/leads/{record_id}/package-fields/{install_id}/{field_key}", "",
              "X", reason=_PACKAGE_FIELDS),
        Route("GET", "/crm/deals/{record_id}/package-fields", "", "X", reason=_PACKAGE_FIELDS),
        Route("PUT", "/crm/deals/{record_id}/package-fields/{install_id}/{field_key}", "",
              "X", reason=_PACKAGE_FIELDS),
        Route("GET", "/crm/contacts/{record_id}/package-fields", "", "X", reason=_PACKAGE_FIELDS),
        Route("PUT", "/crm/contacts/{record_id}/package-fields/{install_id}/{field_key}", "",
              "X", reason=_PACKAGE_FIELDS),
        Route("GET", "/crm/organizations/{record_id}/package-fields", "", "X", reason=_PACKAGE_FIELDS),
        Route("PUT", "/crm/organizations/{record_id}/package-fields/{install_id}/{field_key}", "",
              "X", reason=_PACKAGE_FIELDS),
        # ── products.py (WS-OPS OPM-1b, dark behind CRM_PRODUCTS_ORGS) ──
        # CRX 10f-1: the Products tab reads the list, so crm_list_products reaches it.
        Route("GET", "/crm/products", "crm_list_products", "A", off_door=_DOOR_READ),
        Route("POST", "/crm/products", "", "X", reason=_PRODUCTS),
        # CRX 10f-3: dark behind CRM_QUOTES_ORGS, so its tool is in the pack crm-quotes.
        Route("PATCH", "/crm/products/{product_id}", "crm_set_product_tax", "B",
              off_door=_DOOR_WRITE),
        # ── product_pictures.py (OI-6b-5a, dark behind CRM_QUOTES_ORGS) ──
        Route("PUT", "/crm/products/{product_id}/picture", "", "X", reason=_PICTURES),
        Route("GET", "/crm/products/{product_id}/picture", "", "X", reason=_PICTURES),
        Route("DELETE", "/crm/products/{product_id}/picture", "", "X", reason=_PICTURES),
        # ── prices.py (CRX 10f-1, dark behind CRM_PRICES_ORGS, the pack crm-prices) ──
        Route("GET", "/crm/prices", "crm_list_prices", "A", off_door=_DOOR_READ),
        Route("POST", "/crm/prices", "crm_add_price", "B", off_door=_DOOR_WRITE),
        Route("PATCH", "/crm/prices/{price_id}", "crm_change_price", "B", off_door=_DOOR_WRITE),
        Route("POST", "/crm/prices/import", "", "X", reason=_PRICE_IMPORT),
        # ── price_lists.py (CRX 10k-1, dark behind CRM_PRICE_LISTS_ORGS) ──
        Route("GET", "/crm/price-lists", "", "X", reason=_PRICE_LISTS),
        Route("POST", "/crm/price-lists", "", "X", reason=_PRICE_LISTS),
        Route("PATCH", "/crm/price-lists/{list_id}", "", "X", reason=_PRICE_LISTS),
        Route("GET", "/crm/price-lists/{list_id}/rules", "", "X", reason=_PRICE_LISTS),
        Route("POST", "/crm/price-lists/{list_id}/rules", "", "X", reason=_PRICE_LISTS),
        Route("POST", "/crm/price-lists/{list_id}/import", "", "X", reason=_PRICE_IMPORT),
        Route("PATCH", "/crm/price-rules/{rule_id}", "", "X", reason=_PRICE_LISTS),
        Route("DELETE", "/crm/price-rules/{rule_id}", "", "X", reason=_PRICE_LISTS),
        Route("GET", "/crm/organizations/{record_id}/price-list", "", "X", reason=_PRICE_LISTS),
        Route("PUT", "/crm/organizations/{record_id}/price-list", "", "X", reason=_PRICE_LISTS),
        # ── quotes.py (CRX 10g-1, dark behind CRM_QUOTES_ORGS) ──
        # 10g-4 (task 7297): the pack crm-quotes reads the list and makes a draft.
        Route("GET", "/crm/deals/{deal_id}/quotes", "crm_deal_quotes", "A",
              also=("crm_make_quote",), off_door=_DOOR_READ),
        Route("POST", "/crm/deals/{deal_id}/quotes", "crm_make_quote", "B",
              off_door=_DOOR_WRITE),
        Route("GET", "/crm/quotes/{quote_id}", "", "X", reason=_QUOTES),
        Route("PUT", "/crm/quotes/{quote_id}", "", "X", reason=_QUOTES),
        Route("DELETE", "/crm/quotes/{quote_id}", "", "X", reason=_QUOTES),
        Route("POST", "/crm/quotes/{quote_id}/pdf", "", "X", reason=_QUOTE_PDF),
        Route("POST", "/crm/quotes/{quote_id}/next", "", "X", reason=_QUOTE_NEXT),
        Route("POST", "/crm/quotes/{quote_id}/copy", "", "X", reason=_QUOTE_NEXT),
        # ── quote_templates.py (CRX 10j-4, dark behind CRM_QUOTES_ORGS) ──
        Route("GET", "/crm/quote-templates", "", "X", reason=_QUOTE_TEMPLATES),
        Route("GET", "/crm/quote-templates/{template_id}", "", "X", reason=_QUOTE_TEMPLATES),
        Route("POST", "/crm/quote-templates", "", "X", reason=_QUOTE_TEMPLATES),
        Route("PATCH", "/crm/quote-templates/{template_id}", "", "X", reason=_QUOTE_TEMPLATES),
        Route("DELETE", "/crm/quote-templates/{template_id}", "", "X", reason=_QUOTE_TEMPLATES),
        # ── owners ──
        Route("GET", "/crm/owners", "crm_list_owners", "A", off_door=_DOOR_READ, sandbox=True),
        # ── activities ──
        Route("GET", "/crm/activities/{activity_id}", "", "A",
              planned="CRM-M2l", off_door=_DOOR_READ, sandbox=True),
        Route("PATCH", "/crm/activities/{activity_id}", "crm_update_task", "B",
              off_door=_DOOR_WRITE, sandbox_write=True),
        Route("DELETE", "/crm/activities/{activity_id}", "", "C",
              planned="CRM-M2c", off_door=_DOOR_WRITE),
        # ── change-history ──
        Route("GET", "/crm/change-history", "crm_change_history", "A", off_door=_DOOR_READ,
              sandbox=True),
        Route("POST", "/crm/change-history/{change_id}/undo", "", "B",
              planned="CRM-M2c", off_door=_DOOR_WRITE),
        # CRM-SET SET-1a (task 6263): the Undo of a whole setup, dark behind
        # CRM_SETUP_CHAT_ORGS. `crm_apply_setup` sends it with `undo_change_set`.
        Route("POST", "/crm/change-history/sets/{set_id}/undo", "crm_apply_setup", "B",
              off_door=_SETUP),
        # ── statuses ──
        Route("GET", "/crm/statuses/{kind}", "crm_aggregate", "A",
              also=("crm_list_records",), off_door=_DOOR_READ, sandbox=True),
        # CRM-M2e (task 3951): add, change and reset the order on one card.
        # Task 3994: the PUT of the order and the DELETE, each its own tool on
        # one card, on a path of `_LISTED_WRITES` (apps/AGENTS.md).
        Route("POST", "/crm/statuses/{kind}", "crm_edit_status", "B", off_door=_SETUP),
        Route("PUT", "/crm/statuses/{kind}/order", "crm_order_statuses", "B", off_door=_SETUP),
        Route("POST", "/crm/statuses/{kind}/order/reset", "crm_edit_status", "B",
              off_door=_SETUP),
        Route("PATCH", "/crm/statuses/{kind}/{status_id}", "crm_edit_status", "B",
              off_door=_SETUP),
        Route("DELETE", "/crm/statuses/{kind}/{status_id}", "crm_delete_status", "C",
              off_door=_SETUP),
        # ── lost-reasons ──
        Route("GET", "/crm/lost-reasons", "update_deal_status", "A", off_door=_DOOR_READ,
              sandbox=True),
        Route("POST", "/crm/lost-reasons", "crm_edit_lost_reason", "B", off_door=_SETUP),
        Route("PATCH", "/crm/lost-reasons/{reason_id}", "crm_edit_lost_reason", "B",
              off_door=_SETUP),
        Route("DELETE", "/crm/lost-reasons/{reason_id}", "crm_delete_lost_reason", "C",
              off_door=_SETUP),
        # ── fields ──
        Route("GET", "/crm/fields-search", "crm_list_fields", "A", off_door=_DOOR_READ,
              sandbox=True),
        Route("GET", "/crm/fields/{entity}", "crm_list_fields", "A", off_door=_DOOR_READ,
              sandbox=True),
        # Task 3952 (CRM-M2f): the Field studio, each write on one card. The
        # DELETE retires a field, on a path of `_LISTED_WRITES` (apps/AGENTS.md).
        Route("POST", "/crm/fields/{entity}", "crm_edit_field", "B", off_door=_SETUP),
        Route("PATCH", "/crm/fields/{entity}/{key}", "crm_edit_field", "B", off_door=_SETUP),
        Route("DELETE", "/crm/fields/{entity}/{key}", "crm_retire_field", "C", off_door=_SETUP),
        Route("POST", "/crm/fields/{entity}/{key}/restore", "", "B",
              planned="CRM-M2f", off_door=_SETUP),
        # ── field-sections ──
        Route("POST", "/crm/field-sections/{entity}", "crm_edit_field_section", "B",
              off_door=_SETUP),
        Route("PATCH", "/crm/field-sections/{entity}/{section_id}", "crm_edit_field_section", "B",
              off_door=_SETUP),
        Route("DELETE", "/crm/field-sections/{entity}/{section_id}", "crm_delete_field_section",
              "C", off_door=_SETUP),
        # ── field-layout ──
        Route("PUT", "/crm/field-layout/{entity}", "crm_order_fields", "B", off_door=_SETUP),
        # ── field-rules ──
        # CRM-M2f (task 3953): the Field map, and a rule made, approved or
        # rejected on one card.
        Route("GET", "/crm/field-rules", "crm_field_map", "A", off_door=_DOOR_READ),
        Route("POST", "/crm/field-rules", "crm_edit_field_rule", "B", off_door=_SETUP),
        Route("PATCH", "/crm/field-rules/{rule_id}", "crm_edit_field_rule", "B",
              off_door=_DECISION),
        # ── catalogue ──
        Route("GET", "/crm/catalogue", "crm_list_modules", "A", off_door=_DOOR_READ, sandbox=True),
        # P-3e (task 3955): the change of an answer in use, on one card, on a
        # path of `_LISTED_WRITES` (apps/AGENTS.md).
        Route("PUT", "/crm/catalogue/{module}", "crm_change_setup_answer", "B", off_door=_SETUP),
        # ── conversion-mapping ──
        # Task 3952 (CRM-M2i): the read, and one cell on one card. The PUT is
        # on `_LISTED_WRITES` (apps/AGENTS.md).
        Route("GET", "/crm/conversion-mapping", "crm_conversion_mapping", "A",
              off_door=_DOOR_READ),
        Route("PUT", "/crm/conversion-mapping", "crm_map_conversion_field", "B",
              off_door=_SETUP),
        # ── reports ──
        Route("GET", "/crm/reports/pipeline", "crm_report", "A", off_door=_DOOR_READ, sandbox=True),
        Route("GET", "/crm/reports/funnel", "crm_report", "A", off_door=_DOOR_READ, sandbox=True),
        Route("GET", "/crm/reports/win-loss", "crm_report", "A", off_door=_DOOR_READ, sandbox=True),
        Route("GET", "/crm/reports/owners", "crm_report", "A", off_door=_DOOR_READ, sandbox=True),
        # CRM-M3f (task 2046): the leads and conversions of each lead pipeline.
        # The chat reads it through the `lead-pipelines` kind of crm_report.
        Route("GET", "/crm/reports/lead-pipelines", "crm_report", "A",
              off_door=_DOOR_READ, sandbox=True),
        # CRX 4c (task 6059), dark behind CRM_FUNNEL_ORGS. 4f gives the first row a tool.
        # The list of the records of a drop reads the cohort of the first row, so the
        # chat says its numbers through crm_funnel. ⚠️ crm_funnel gives the numbers only:
        # no chat tool names the records of a drop. A script of 5f reads their names.
        Route("GET", "/crm/reports/funnel/v2", "crm_funnel", "A", off_door=_DOOR_READ,
              sandbox=True),
        Route("GET", "/crm/reports/funnel/v2/dropped", "crm_funnel", "A",
              off_door=_DOOR_READ, sandbox=True),
        # CRX 5c (task 6113), dark behind CRM_FLOW_ORGS.
        Route("GET", "/crm/reports/flow", "", "X", reason=_FLOW),
        Route("GET", "/crm/reports/flow/records", "", "X", reason=_FLOW),
        Route("GET", "/crm/reports/cumulative", "", "X", reason=_FLOW),
        Route("GET", "/crm/reports/cumulative/records", "", "X", reason=_FLOW),
        # CRX 5d (task 6126), dark behind CRM_COHORTS_ORGS too. The same chat tool.
        Route("GET", "/crm/reports/cohorts", "crm_funnel", "A", off_door=_DOOR_READ),
        Route("GET", "/crm/reports/cohorts/records", "", "X", reason=_COHORTS),
        Route("GET", "/crm/reports/sources", "crm_funnel", "A", off_door=_DOOR_READ),
        Route("GET", "/crm/reports/sources/records", "", "X", reason=_COHORTS),
        # MAP-3 (task 5812), dark behind COMPANY_MAP_ORGS. No chat tool.
        Route("GET", "/crm/reports/company-map", "", "X", reason=_COMPANY_MAP),
        Route("GET", "/crm/reports/company-map/records", "", "X", reason=_COMPANY_MAP),
        # AH-4 (task 5135, navigation_shell.md §4.6.9a rule 10): the CRM Home
        # read. The chat reads it through the `home` kind of crm_report.
        Route("GET", "/crm/home", "crm_report", "A", off_door=_DOOR_READ),
        # ── pipeline ──
        Route("GET", "/crm/pipeline", "get_pipeline", "A", off_door=_DOOR_READ, sandbox=True),
        # ── records ──
        Route("POST", "/crm/leads/{lead_id}/convert", "convert_lead", "C", off_door=_DOOR_WRITE,
              sandbox_write=True),
        # ── modules ──
        Route("GET", "/crm/modules", "crm_list_modules", "A", off_door=_DOOR_READ, sandbox=True),
        Route("GET", "/crm/modules/{module}/records", "crm_list_module_records", "A",
              off_door=_DOOR_READ, sandbox=True),
        Route("GET", "/crm/modules/{module}/records/{record_id}", "crm_get_module_record", "A",
              off_door=_DOOR_READ, sandbox=True),
        # ── value_groups.py (CRX 2b, dark behind CRM_VALUE_GROUPS_ORGS) ──
        Route("GET", "/crm/value-groups", "", "X", reason=_VALUE_GROUPS),
        Route("POST", "/crm/value-groups", "", "X", reason=_VALUE_GROUPS),
        Route("POST", "/crm/value-groups/suggest", "", "X", reason=_VALUE_GROUPS),
        Route("PATCH", "/crm/value-groups/{group_id}", "", "X", reason=_VALUE_GROUPS),
        Route("DELETE", "/crm/value-groups/{group_id}", "", "X", reason=_VALUE_GROUPS),
        Route("POST", "/crm/value-groups/{group_id}/restore", "", "X", reason=_VALUE_GROUPS),
        # ── bulk_edit.py (CRX 6c, dark behind CRM_BULK_EDIT_ORGS) ──
        Route("GET", "/crm/bulk/fields/{entity}", "", "X", reason=_BULK),
        Route("POST", "/crm/bulk", "", "X", reason=_BULK),
        Route("GET", "/crm/bulk/{run_id}", "", "X", reason=_BULK),
        Route("DELETE", "/crm/bulk/{run_id}", "", "X", reason=_BULK),
        Route("POST", "/crm/bulk/{run_id}/start", "", "X", reason=_BULK),
        Route("POST", "/crm/bulk/{run_id}/stop", "", "X", reason=_BULK),
        Route("POST", "/crm/bulk/{run_id}/undo", "", "X", reason=_BULK),
        # ── assign.py (CRX 10b, dark behind CRM_LEAD_ASSIGN_ORGS) ──
        Route("GET", "/crm/lead-assign", "", "X", reason=_LEAD_ASSIGN),
        Route("PUT", "/crm/lead-assign", "", "X", reason=_LEAD_ASSIGN),
        # ── places.py (CRX 11a, dark behind CRM_PLACES_ORGS) ──
        Route("GET", "/crm/places/lookup", "", "X", reason=_PLACES),
        # ── map_points.py (CRX 11d, dark behind CRM_MAP_ORGS) ──
        Route("GET", "/crm/map/leads", "", "X", reason=_MAP),
        Route("GET", "/crm/map/deals", "", "X", reason=_MAP),
        Route("GET", "/crm/map/contacts", "", "X", reason=_MAP),
        Route("GET", "/crm/map/organizations", "", "X", reason=_MAP),
        # STU-MAPS MAPS-1b-i (task 6256): the points of named records, for show_map.
        Route("GET", "/crm/map/points", "show_map", "A", off_door=_MAP_CHAT),
        # ── tags.py (CRX 6e, dark behind CRM_TAGS_ORGS) ──
        Route("GET", "/crm/tags", "", "X", reason=_TAGS),
        Route("POST", "/crm/tags", "", "X", reason=_TAGS),
        Route("PATCH", "/crm/tags/{tag_id}", "", "X", reason=_TAGS),
        Route("DELETE", "/crm/tags/{tag_id}", "", "X", reason=_TAGS),
        Route("GET", "/crm/tags/on/{entity}/{record_id}", "", "X", reason=_TAGS),
        Route("POST", "/crm/tags/on/{entity}/{record_id}", "", "X", reason=_TAGS),
        Route("DELETE", "/crm/tags/on/{entity}/{record_id}/{tag_id}", "", "X", reason=_TAGS),
        # ── imports.py (CRX 6a, dark behind CRM_IMPORT_ORGS) ──
        Route("POST", "/crm/imports", "", "X", reason=_IMPORTS),
        Route("GET", "/crm/imports", "", "X", reason=_IMPORTS),
        Route("GET", "/crm/imports/{import_id}", "", "X", reason=_IMPORTS),
        Route("PATCH", "/crm/imports/{import_id}", "", "X", reason=_IMPORTS),
        Route("DELETE", "/crm/imports/{import_id}", "", "X", reason=_IMPORTS),
        Route("POST", "/crm/imports/{import_id}/start", "", "X", reason=_IMPORTS),
        Route("POST", "/crm/imports/{import_id}/stop", "", "X", reason=_IMPORTS),
        Route("POST", "/crm/imports/{import_id}/undo", "", "X", reason=_IMPORTS),
        Route("GET", "/crm/imports/{import_id}/report.csv", "", "X", reason=_IMPORTS),
        # ── lead_points.py (CRX 10c, dark behind CRM_LEAD_POINTS_ORGS) ──
        Route("GET", "/crm/lead-points", "", "X", reason=_LEAD_POINTS),
        Route("PUT", "/crm/lead-points", "", "X", reason=_LEAD_POINTS),
        # ── recycle.py (CRX 6d, dark behind CRM_RECYCLE_BIN_ORGS) ──
        Route("GET", "/crm/recycle", "", "X", reason=_RECYCLE),
        Route("POST", "/crm/recycle/{entry_id}/restore", "", "X", reason=_RECYCLE),
        Route("DELETE", "/crm/recycle/{entry_id}", "", "X", reason=_RECYCLE),
        # ── targets.py (CRX 9c, dark behind CRM_TARGETS_ORGS) ──
        Route("GET", "/crm/targets", "", "X", reason=_TARGETS),
        Route("PUT", "/crm/targets", "", "X", reason=_TARGETS),
        Route("POST", "/crm/targets/{change_id}/undo", "", "X", reason=_TARGETS),
        # ── merge.py (CRX 6b, dark behind CRM_MERGE_ORGS) ──
        Route("GET", "/crm/duplicates/{entity}", "", "X", reason=_MERGE),
        Route("GET", "/crm/duplicates/{entity}/compare", "", "X", reason=_MERGE),
        Route("POST", "/crm/{entity}/{record_id}/merge", "", "X", reason=_MERGE),
        Route("POST", "/crm/merges/{change_id}/undo", "", "X", reason=_MERGE),
        # ── own_modules.py (CRX-1a, dark behind CRM_MODULES_ORGS) ──
        # CRX-1b (task 2734): the create and the add have a chat tool, on one card.
        Route("POST", "/crm/modules", "crm_create_module", "B", off_door=_DOOR_WRITE),
        Route("PATCH", "/crm/modules/{module}", "", "X", reason=_OWN_MODULES),
        Route("POST", "/crm/modules/{module}/records", "crm_add_module_record", "B",
              off_door=_DOOR_WRITE),
        Route("DELETE", "/crm/modules/{module}/records/{record_id}", "", "X",
              reason=_OWN_MODULES),
        # P-3g (task 3957): the timeline read, and the edit on one card.
        Route("GET", "/crm/modules/{module}/records/{record_id}/timeline",
              "crm_module_timeline", "A", off_door=_DOOR_READ, sandbox=True),
        Route("PATCH", "/crm/modules/{module}/records/{record_id}",
              "crm_update_module_record", "B", off_door=_DOOR_WRITE, sandbox_write=True),
        # ── aggregate ──
        # CRX 5f: a door call writes nothing (``aggregate.py``, ``_AT_THE_DOOR``).
        Route("GET", "/crm/aggregate", "crm_aggregate", "A", off_door=_DOOR_READ,
              sandbox=True),
        Route("GET", "/crm/aggregate/stage-dwell", "crm_stage_dwell", "A", off_door=_DOOR_READ,
              sandbox=True),
        # ── analysis ──
        # P-3 (task 3954): the chat reads the analysis and starts it on one card.
        Route("POST", "/crm/analysis/rerun", "crm_rerun_analysis", "B", off_door=_AI_RUN),
        Route("GET", "/crm/analysis/status", "crm_analysis_status", "A", off_door=_DOOR_READ),
        # ── connection ──
        # P-3h (task 3958): the chat reads the Zoho connection.
        Route("GET", "/crm/connection", "crm_zoho_connection", "A", off_door=_DOOR_READ),
        Route("POST", "/crm/connection/zoho/start", "", "X", reason=_OAUTH),
        # ── oauth ──
        Route("GET", "/crm/oauth/zoho/callback", "", "X", reason=_OAUTH),
        # ── connection ──
        # P-3h (task 3958, owner answer e060acd8): no CRM tool. The org-admin
        # tool disconnect_integration (PAR-6a, task 3109) disconnects the Zoho
        # row, and the integrations route reuses this CRM disconnect.
        Route("POST", "/crm/connection/disconnect", "disconnect_integration", "C",
              off_door=_CONNECTION),
        # ── cutover ──
        # P-3i (task 3959): the chat reads the preview and the status. The start
        # and the switch are class X: an admin does them in CRM settings.
        Route("GET", "/crm/cutover/preview", "crm_cutover_preview", "A", off_door=_DOOR_READ),
        Route("POST", "/crm/cutover/start", "", "X", reason=_ADMIN_ACT),
        Route("GET", "/crm/cutover/status", "crm_cutover_status", "A", off_door=_DOOR_READ),
        Route("POST", "/crm/cutover", "", "X", reason=_ADMIN_ACT),
        # ── deals ──
        Route("GET", "/crm/deals/{deal_id}/contacts", "crm_deal_contacts", "A",
              off_door=_DOOR_READ, sandbox=True),
        # P-3g (task 3957): the add and the removal, each on one card. The
        # DELETE is on `_LISTED_WRITES` (apps/AGENTS.md).
        Route("POST", "/crm/deals/{deal_id}/contacts", "crm_add_deal_contact", "B",
              off_door=_DOOR_WRITE, sandbox_write=True),
        Route("DELETE", "/crm/deals/{deal_id}/contacts/{contact_id}",
              "crm_remove_deal_contact", "B", off_door=_DOOR_WRITE),
        # ── digests ──
        # P-3f (task 3956): the chat reads the weekly digests.
        Route("GET", "/crm/digests", "crm_list_digests", "A", off_door=_DOOR_READ),
        # ── import ──
        Route("POST", "/crm/import/zoho", "", "C", planned="CRM-M2k", off_door=_CONNECTION),
        # ── mapping ──
        # CRM-M2i (task 3953): the versions of the plan, a draft, an approve
        # and a restore. Each write shows one card. Task 3954 built the preview.
        Route("GET", "/crm/mapping/plans", "crm_list_mapping_plans", "A", off_door=_DOOR_READ),
        Route("GET", "/crm/mapping/plans/{version}", "crm_list_mapping_plans", "A",
              off_door=_DOOR_READ),
        Route("POST", "/crm/mapping/plans", "crm_draft_mapping_plan", "B", off_door=_DECISION),
        Route("POST", "/crm/mapping/plans/{version}/approve", "crm_approve_mapping_plan", "C",
              off_door=_DECISION),
        Route("POST", "/crm/mapping/plans/{version}/restore", "crm_restore_mapping_plan", "B",
              off_door=_DECISION),
        # P-3 (task 3954): the chat previews the records of one suggestion.
        Route("POST", "/crm/mapping/preview", "crm_preview_suggestion", "A",
              off_door=_DOOR_READ),
        # ── notes ──
        Route("GET", "/crm/notes/search", "crm_search_notes", "A", off_door=_DOOR_READ),
        # ── pipelines ──
        Route("GET", "/crm/pipelines", "crm_list_pipelines", "A", off_door=_DOOR_READ,
              sandbox=True),
        Route("GET", "/crm/pipelines/preview", "crm_create_pipeline", "A", off_door=_DOOR_READ),
        Route("POST", "/crm/pipelines", "crm_create_pipeline", "B", off_door=_SETUP),
        # crm_create_pipeline sets what a lead pipeline feeds (CRM-M4b) and
        # renames a pipeline (CRM-M2j, task 6102).
        Route("PATCH", "/crm/pipelines/{pipeline_id}", "crm_create_pipeline", "B", off_door=_SETUP),
        # CRM-M3c (task 2042): the stages of one pipeline. The three stage
        # tools take a `pipeline`, so the chat gets no new tool.
        Route("POST", "/crm/pipelines/{pipeline_id}/stages", "crm_edit_status", "B",
              off_door=_SETUP),
        Route("PUT", "/crm/pipelines/{pipeline_id}/stages/order", "crm_order_statuses", "B",
              off_door=_SETUP),
        Route("DELETE", "/crm/pipelines/{pipeline_id}/stages/{status_id}",
              "crm_delete_status", "C", off_door=_SETUP),
        Route("PATCH", "/crm/pipelines/{pipeline_id}/stages/{status_id}", "crm_edit_status", "B",
              off_door=_SETUP),
        # ── setup (CRM-SET SET-1a, task 6263, dark behind CRM_SETUP_CHAT_ORGS) ──
        # The pipelines and stages of one plan, as one change set, on one card.
        # The dry run that feeds the card: it runs the apply and rolls it back.
        Route("GET", "/crm/setup/preview", "crm_apply_setup", "A", off_door=_SETUP),
        Route("POST", "/crm/setup/apply", "crm_apply_setup", "B", off_door=_SETUP),
        # ── forms ──
        # CRM-FORMS S2 (task 4936, crm_conversational.md CRM-M10): the web forms
        # ship dark behind CRM_FORMS_ORGS. S10 (task 4943) gives each route its
        # chat tool. The S2 build notes record the raise of the ceiling.
        # S10a (task 4943) gives the five reads their tools. No answer shows the
        # token of a form. S10b (task 5352) gives the seven writes their tools,
        # each on one card. WF-6a (task 5905): a create and a change of a draft
        # show no card in a clear chat, and they stay class B.
        Route("GET", "/crm/forms", "crm_list_forms", "A", off_door=_DOOR_READ),
        Route("GET", "/crm/forms/targets", "crm_form_targets", "A", off_door=_DOOR_READ),
        Route("POST", "/crm/forms", "crm_create_form", "B", off_door=_DOOR_WRITE),
        Route("GET", "/crm/forms/{form_id}", "crm_get_form", "A", off_door=_DOOR_READ),
        Route("PATCH", "/crm/forms/{form_id}", "crm_update_form", "B", off_door=_DOOR_WRITE),
        Route("POST", "/crm/forms/{form_id}/publish", "crm_publish_form", "C",
              off_door=_DOOR_WRITE),
        Route("POST", "/crm/forms/{form_id}/pause", "crm_pause_form", "B",
              off_door=_DOOR_WRITE),
        Route("POST", "/crm/forms/{form_id}/close", "crm_close_form", "C",
              off_door=_DOOR_WRITE),
        Route("POST", "/crm/forms/{form_id}/rotate-token", "crm_new_form_link", "C",
              off_door=_DOOR_WRITE),
        Route("DELETE", "/crm/forms/{form_id}", "crm_delete_form", "C", off_door=_DOOR_WRITE),
        Route("GET", "/crm/forms/{form_id}/submissions", "crm_form_submissions", "A",
              off_door=_DOOR_READ),
        # CRM-M10-UX-7b (task 5017): a CRM admin deletes one submission. The
        # owner answer D5 gives the chat a tool with a card, in a later slice of
        # the chat tools. The UX-7 build notes record the raise of the ceiling.
        Route("DELETE", "/crm/forms/{form_id}/submissions/{submission_id}", "", "C",
              planned="CRM-M10 S10", off_door=_DOOR_WRITE),
        # CRM-FORMS S3 (task 4937): the preview page of a form, from the renderer
        # of the hosted page. S10b (task 5352) makes it class X: crm_get_form
        # gives its link.
        Route("GET", "/crm/forms/{form_id}/preview", "", "X", reason=_FORM_PAGE),
        # CRM-FORMS WF-1a (task 5891): the same page for the edits that the
        # member did not save yet. It reads only, so it is class X too.
        Route("POST", "/crm/forms/preview", "", "X", reason=_FORM_DRAFT),
        # CRM-FORMS WF-4 LP-3 (task 5900): the picture of a landing page. The
        # chat sends a file that the member attached, in the write of the form.
        Route("POST", "/crm/forms/pictures", "crm_update_form", "B", off_door=_DOOR_WRITE),
        Route("GET", "/crm/forms/pictures", "crm_get_form", "A", off_door=_DOOR_READ),
        # CRM-FORMS S6 (task 4939): the codes, the links and the QR image of a
        # form. S10b (task 5352) makes the QR image class X: crm_form_embed
        # gives its address.
        Route("GET", "/crm/forms/{form_id}/embed", "crm_form_embed", "A", off_door=_DOOR_READ),
        Route("GET", "/crm/forms/{form_id}/qr.svg", "", "X", reason=_FORM_PAGE),
        # CRM-FORMS WF-2d (task 5897, dark behind CRM_MODULES_ORGS): a module from
        # the questions of a form, on one card.
        Route("POST", "/crm/forms/{form_id}/module", "crm_module_from_form", "B",
              off_door=_DOOR_WRITE),
        # CRM-FORMS WF-3c (task 6092, dark behind CRM_FORM_DRAFT_ORGS): the draft of a
        # live form, its Update and its old versions. The PUT is the write of
        # crm_update_form on a live form, and crm_get_form names the versions.
        Route("PUT", "/crm/forms/{form_id}/pending", "crm_update_form", "B",
              off_door=_DOOR_WRITE),
        Route("DELETE", "/crm/forms/{form_id}/pending", "", "X", reason=_FORM_DISCARD),
        Route("POST", "/crm/forms/{form_id}/update", "crm_publish_form_changes", "C",
              off_door=_DOOR_WRITE),
        Route("GET", "/crm/forms/{form_id}/versions", "crm_get_form", "A",
              off_door=_DOOR_READ),
        Route("GET", "/crm/forms/{form_id}/versions/{number}", "", "X", reason=_FORM_VERSION),
        Route("POST", "/crm/forms/{form_id}/versions/{number}/restore", "crm_restore_form", "B",
              off_door=_DOOR_WRITE),
        # CRM-M10-UX-4 (task 5014): the test submit of a CRM admin. It writes
        # nothing: the route rolls its savepoint back, so a held chat keeps it.
        Route("POST", "/crm/forms/{form_id}/test", "crm_test_form", "A", off_door=_DOOR_READ),
        # CRM-M10-UX-1b2 (task 5568, dark behind CRM_FORM_RETRY_ORGS).
        Route("POST", "/crm/forms/{form_id}/submissions/{submission_id}/retry", "", "X",
              reason=_FORM_AGAIN),
        # CRM-FORMS S13b (task 5349): the approval of the thank-you mail.
        Route("POST", "/crm/forms/{form_id}/confirmation-mail/approve", "", "X",
              reason=_MAIL_APPROVAL),
        # ── source-profile ──
        Route("GET", "/crm/source-profile", "", "A", planned="CRM-M2l", off_door=_DOOR_READ),
        # ── questions ──
        # CRM-M2h (task 3955): the chat reads, answers and dismisses a question.
        Route("GET", "/crm/questions", "crm_list_questions", "A", off_door=_DOOR_READ),
        Route("POST", "/crm/questions/{question_id}/answer", "crm_answer_setup_question", "B",
              off_door=_DECISION),
        Route("POST", "/crm/questions/{question_id}/dismiss", "crm_dismiss_question", "B",
              off_door=_DECISION),
        # P-3e (task 3955): the Undo of a dismissal, on a path of `_LISTED_WRITES`.
        Route("DELETE", "/crm/questions/{question_id}/dismiss", "crm_undo_dismissal", "B",
              off_door=_DECISION),
        Route("POST", "/crm/questions/accept-best", "crm_accept_best_guesses", "B",
              off_door=_DECISION),
        Route("GET", "/crm/questions/ask", "crm_aggregate", "A",
              also=("crm_answer_question",), off_door=_DOOR_READ),
        Route("POST", "/crm/questions/{question_id}/reply", "crm_answer_question", "B",
              off_door=_DECISION),
        Route("GET", "/crm/questions/mine", "crm_my_question_picks", "A", off_door=_DOOR_READ),
        # P-3e (task 3955): the clear of a member's own pick.
        Route("DELETE", "/crm/questions/{question_id}/mine", "crm_clear_my_question_pick", "B",
              off_door=_DECISION),
        Route("GET", "/crm/questions/{question_id}/sum-check", "crm_check_question_sum", "A",
              off_door=_DOOR_READ),
        # ── rules ──
        # P-3f (task 3956): the read, and an add, a change and a removal, each on
        # one card. The DELETE is on `_LISTED_WRITES` (apps/AGENTS.md).
        Route("GET", "/crm/rules", "crm_list_rules", "A", off_door=_DOOR_READ),
        Route("POST", "/crm/rules", "crm_edit_rule", "B", off_door=_SETUP),
        Route("PATCH", "/crm/rules/{rule_id}", "crm_edit_rule", "B", off_door=_SETUP),
        Route("DELETE", "/crm/rules/{rule_id}", "crm_delete_rule", "C", off_door=_SETUP),
        Route("POST", "/crm/rules/propose", "crm_propose_rule", "B", off_door=_AI_RUN),
        Route("POST", "/crm/rules/pending/{rule_id}", "crm_answer_question", "B",
              off_door=_DECISION),
        # ── settings ──
        # P-3i (task 3959): the chat reads the settings and the counts, and
        # renames the record types on one card. The PUT is on `_LISTED_WRITES`.
        # The PATCH and the reset are class X: an admin does them in CRM settings.
        Route("GET", "/crm/settings", "crm_settings", "A", off_door=_DOOR_READ),
        # ── mode ──
        Route("GET", "/crm/mode", "crm_list_records", "A", off_door=_DOOR_READ, sandbox=True),
        # ── settings ──
        Route("PUT", "/crm/settings/labels", "crm_rename_records", "B", off_door=_SETUP),
        Route("PATCH", "/crm/settings", "", "X", reason=_ADMIN_ACT),
        Route("GET", "/crm/settings/counts", "crm_record_counts", "A", off_door=_DOOR_READ),
        # ── reset ──
        Route("POST", "/crm/reset", "", "X", reason=_ADMIN_ACT),
        # ── import ──
        Route("POST", "/crm/import/zoho/stages", "", "X", reason=_STAGE_IMPORT),
        # ── mapping ──
        # P-3 (task 3954): the chat reads the suggestions, and uses, undoes and
        # dismisses one on one card.
        Route("GET", "/crm/mapping/suggestions", "crm_mapping_suggestions", "A",
              also=("crm_preview_suggestion", "crm_decide_suggestion"), off_door=_DOOR_READ),
        Route("POST", "/crm/mapping/suggestions/{slot}/approve", "crm_decide_suggestion", "B",
              off_door=_DECISION),
        Route("POST", "/crm/mapping/suggestions/{slot}/undo", "crm_decide_suggestion", "B",
              off_door=_DECISION),
        Route("POST", "/crm/mapping/suggestions/{slot}/dismiss", "crm_decide_suggestion", "B",
              off_door=_DECISION),
        # ── sync ──
        # P-3h (task 3958): the chat reads the sync, starts a run on one card,
        # and holds one module on one card. The PUT is on `_LISTED_WRITES`.
        Route("GET", "/crm/sync/status", "crm_sync_status", "A", off_door=_DOOR_READ),
        Route("GET", "/crm/sync/short-reads", "crm_list_modules", "A", off_door=_DOOR_READ),
        Route("GET", "/crm/sync/mirror-age", "crm_list_module_records", "A",
              also=("crm_list_records", "crm_aggregate"), off_door=_DOOR_READ),
        Route("GET", "/crm/sync/health", "crm_sync_health", "A", off_door=_DOOR_READ),
        Route("POST", "/crm/sync/zoho", "crm_sync_now", "C", off_door=_CONNECTION),
        Route("PUT", "/crm/sync/modules/{key}", "crm_set_module_sync", "B",
              off_door=_CONNECTION),
        # ── terms ──
        Route("GET", "/crm/terms/resolve", "crm_aggregate", "A", off_door=_DOOR_READ),
        # ── verified questions (WS-SEM SEM-8) ──
        Route("POST", "/crm/verified-queries/match", "org_facts", "A", off_door=_DOOR_READ),
        Route("GET", "/crm/verified-queries/{key}", "org_facts", "A", off_door=_DOOR_READ),
        # ── views ──
        # P-3f (task 3956): the read, and a save, a change and a delete, each on
        # one card. The DELETE is on `_LISTED_WRITES` (apps/AGENTS.md).
        Route("GET", "/crm/views", "crm_list_views", "A", off_door=_DOOR_READ, sandbox=True),
        Route("POST", "/crm/views", "crm_edit_view", "B", off_door=_VIEW),
        Route("PATCH", "/crm/views/{view_id}", "crm_edit_view", "B", off_door=_VIEW),
        Route("DELETE", "/crm/views/{view_id}", "crm_delete_view", "C", off_door=_VIEW),
        Route("PUT", "/crm/views/{view_id}/pin", "", "X", reason=_FUNNEL_PIN),
        Route("DELETE", "/crm/views/{view_id}/pin", "", "X", reason=_FUNNEL_PIN),
    ),
)

#: The rows, for the chat parity fence and the CRM tools.
MANIFEST: tuple[Route, ...] = CRM.routes

__all__ = ["CRM", "MANIFEST"]
